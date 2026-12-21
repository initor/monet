"""Build real Paint diagrams from JSON in a directory outside the plugin."""
import json
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest
import xml.etree.ElementTree as ET

DIAGRAM = Path(__file__).resolve().parents[1] / 'diagram'
NODE = shutil.which('node')
SVG = '{http://www.w3.org/2000/svg}'


@unittest.skipUnless(NODE, 'node is required')
class DiagramTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)

    def build(self, name, ext='svg', expected=0):
        out = self.root / f'output file.{ext}'
        if isinstance(name, dict):
            source = self.root / 'input.json'
            source.write_text(json.dumps(name))
        else:
            source = DIAGRAM / 'examples' / f'{name}.json'
        run = subprocess.run([NODE, str(DIAGRAM / 'build.mjs'), str(source), str(out)],
                             cwd=self.root, capture_output=True, text=True, timeout=10)
        self.assertEqual(run.returncode, expected, run.stderr)
        if expected:
            self.assertFalse(out.exists())
            return run.stderr
        return out.read_text()

    def test_architecture_renders_both_directions_and_escapes_plain_text(self):
        data = json.loads((DIAGRAM / 'examples/architecture.json').read_text())
        data['title'] = 'Read <script> & "write"'
        data['nodes'][0]['label'] = '<Editor>'
        data['edges'][0]['label'] = 'GET /?a&b'
        svg = ET.fromstring(self.build(data))
        self.assertEqual(svg.get('role'), 'img')
        self.assertEqual(svg.findtext(SVG + 'title'), data['title'])
        self.assertIn('<Editor>', svg.findtext(SVG + 'desc'))
        self.assertFalse(svg.findall('.//' + SVG + 'script'))
        edges = svg.findall('.//*[@class="edge"]')
        labels = svg.findall('.//*[@class="edge-label"]')
        self.assertEqual(len(edges), len(data['edges']))
        self.assertEqual(len(labels), len(edges))
        for path, label, edge in zip(edges, labels, data['edges']):
            self.assertEqual(label.text, edge['label'])
            for attr in ('data-from', 'data-to'):
                self.assertEqual(label.get(attr), path.get(attr))
            self.assertEqual(path.get('marker-end'),
                             'url(#' + edge.get('kind', 'request') + ')')
        self.assertNotEqual(edges[0].get('d'), edges[4].get('d'))

    def test_parallel_edges_and_self_calls_get_distinct_routes(self):
        data = dict(title='Retries', kind='architecture',
                    nodes=[dict(id='a', label='Sender'), dict(id='b', label='Receiver')],
                    edges=[{'from': 'a', 'to': 'a', 'label': 'prepare'},
                           {'from': 'a', 'to': 'b', 'label': 'send'},
                           {'from': 'a', 'to': 'b', 'label': 'retry'},
                           {'from': 'b', 'to': 'a', 'label': 'update'}])
        svg = ET.fromstring(self.build(data))
        paths = svg.findall('.//*[@class="edge"]')
        labels = svg.findall('.//*[@class="edge-label"]')
        self.assertEqual(len({p.get('d') for p in paths}), 4)
        self.assertEqual(len({label.get('y') for label in labels[1:]}), 3)

    def test_self_call_label_sits_above_every_stem(self):
        data = dict(title='Routing', kind='architecture',
                    nodes=[dict(id='a', label='Router'), dict(id='b', label='Backend')],
                    edges=[{'from': 'a', 'to': 'a', 'label': 'Prepare request'},
                           {'from': 'a', 'to': 'b', 'label': 'Call 0'}])
        svg = ET.fromstring(self.build(data))
        elements = list(svg.iter())
        label = next(t for t in svg.iter(SVG + 'text') if t.text == 'Prepare request')
        self.assertTrue(all(elements.index(path) < elements.index(label)
                            for path in svg.findall('.//*[@marker-end]')))
        self.assertIn('paint-order:stroke', svg.findtext(SVG + 'style'))

    def test_long_self_call_labels_fit_both_edges_of_the_canvas(self):
        label = 'Resolve the requested host'
        links = [{'from': n, 'to': n, 'label': label} for n in ('a', 'b')]
        links.extend({'from': 'a', 'to': 'b', 'label': f'Call {i}'} for i in range(7))
        data = dict(title='Routing', kind='architecture',
                    nodes=[dict(id='a', label='Router'), dict(id='b', label='Backend')],
                    edges=links)
        svg = ET.fromstring(self.build(data))
        left, _, width, _ = map(float, svg.get('viewBox').split())
        xs = [float(t.get('x')) for t in svg.iter(SVG + 'text') if t.text == label]
        self.assertEqual(len(xs), 2)
        for x in xs:
            self.assertGreater(min(x - left, left + width - x), len(label) * 4.5)

    def test_sequence_orders_repeated_messages_and_self_calls_by_time(self):
        svg = ET.fromstring(self.build('sequence'))
        edges = svg.findall('.//*[@class="edge"]')
        labels = svg.findall('.//*[@class="edge-label"]')
        expected = json.loads((DIAGRAM / 'examples/sequence.json').read_text())
        self.assertEqual([t.text for t in labels], [e['label'] for e in expected['edges']])
        rows = [float(t.get('y')) for t in labels]
        self.assertEqual(rows, sorted(set(rows)))
        self.assertEqual(edges[4].get('data-from'), edges[4].get('data-to'))
        self.assertIn('503 Unavailable', svg.findtext(SVG + 'desc'))

    def test_html_contains_a_complete_script_free_svg_before_enhancement(self):
        html = self.build('sequence', 'html')
        self.assertIn(self.build('sequence'), html)
        self.assertLess(html.index('</svg>'), html.index('<script>'))
        self.assertIn('aria-pressed', html)
        self.assertNotRegex(html, r'(?i)<(?:link|script|image)\b[^>]*(?:href|src)=')

    def test_refuses_existing_artifact_and_symlink_without_overwriting(self):
        source = DIAGRAM / 'examples/architecture.json'
        artifact = self.root / 'existing.svg'
        link = self.root / 'linked.html'
        artifact.write_text('preserve me')
        link.symlink_to(artifact)
        for out in (artifact, link):
            with self.subTest(output=out.name):
                run = subprocess.run([NODE, str(DIAGRAM / 'build.mjs'), str(source), str(out)],
                                     cwd=self.root, capture_output=True, text=True, timeout=10)
                self.assertEqual(run.returncode, 1)
                self.assertIn('EEXIST', run.stderr)
                self.assertTrue(link.is_symlink())
                self.assertEqual(artifact.read_text(), 'preserve me')

    def test_bad_data_fails_before_writing(self):
        for change, detail in [
            ({'kind': 'flow'}, 'kind'),
            ({'title': 'line\nbreak'}, 'title'),
            ({'edges': []}, 'edges'),
            ({'nodes': [{'id': 'a', 'label': 'A'}] * 2}, 'duplicate'),
            ({'edges': [{'from': 'a', 'to': 'missing', 'label': 'ask'}]}, 'missing'),
            ({'edges': [{'from': 'a', 'to': 'a', 'label': '  '}]}, 'label'),
            ({'edges': [{'from': 'a', 'to': 'a', 'label': 'ask', 'kind': 'oops'}]}, 'kind'),
        ]:
            with self.subTest(change=change):
                data = dict(title='Test', kind='architecture', nodes=[dict(id='a', label='A')],
                            edges=[{'from': 'a', 'to': 'a', 'label': 'ask'}])
                self.assertIn(detail, self.build({**data, **change}, expected=1))
