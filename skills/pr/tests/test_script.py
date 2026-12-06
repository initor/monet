"""Tests for skills/pr/scripts/pr.mjs, the script that owns the review state of a PR.

Every test puts the fake gh (fakegh.py) first on PATH and works in temp dirs, so no test reaches the
real gh or a real PR. The suite skips when node is not on PATH.
"""
import json
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

import fakegh

SKILL = Path(__file__).resolve().parent.parent
SCRIPT = SKILL / 'scripts' / 'pr.mjs'
NODE = shutil.which('node')
URL = 'https://github.com/o/r/pull/12'
NOW = '2026-12-05T10:00:00Z'
STAMP = '20261205T100000Z'
GH_ROUTES = [
    {'match': 'api user', 'stdout': 'reviewer\n'},
    {'match': 'pr view 12', 'stdout': json.dumps({'author': {'login': 'builder'}})},
]


@unittest.skipUnless(NODE, 'node is not on PATH')
class StateCommands(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)
        self.dir = self.tmp / 'state'
        self.state_file = self.dir / 'state.json'
        self.gh_env = fakegh.install(self.tmp, GH_ROUTES)

    def run_pr(self, *args, code=0, now=NOW, drop=()):
        env = {k: v for k, v in os.environ.items() if k not in ('CLAUDE_CODE_SESSION_ID', 'MONET_PR_NOW')}
        env.update(self.gh_env)
        env.update({'CLAUDE_CODE_SESSION_ID': 'sess-1', 'MONET_PR_NOW': now})
        for name in drop:
            env.pop(name, None)
        proc = subprocess.run([NODE, str(SCRIPT), *args], capture_output=True, text=True, env=env,
                              timeout=30, check=False)
        self.assertEqual(proc.returncode, code, proc.stdout + proc.stderr)
        return proc

    def init(self, *extra, now=NOW):
        return self.run_pr('init', '--dir', str(self.dir), '--url', URL, '--skill-dir', '/skills/pr',
                           *extra, now=now)

    def state(self):
        return json.loads(self.state_file.read_text(encoding='utf-8'))

    def write_state(self, state):
        self.state_file.write_text(json.dumps(state), encoding='utf-8')

    def with_threads(self):
        self.init()
        state = self.state()
        state['threads'] = [
            {'id': 101, 'path': 'a.go', 'line': 7, 'severity': 'blocker', 'round': 1, 'status': 'open',
             'last_reply_seen': 0, 'pushbacks': 0},
            {'id': 102, 'path': 'b.go', 'line': 9, 'severity': 'nit', 'round': 1, 'status': 'fixed',
             'last_reply_seen': 0, 'pushbacks': 0},
        ]
        self.write_state(state)

    def test_dir_from_url(self):
        for url in (URL, URL + '/files', 'http://github.com/o/r/pull/12#issuecomment-5'):
            with self.subTest(url=url):
                proc = self.run_pr('dir', '--url', url, '--data-dir', '/x/data')
                self.assertEqual(proc.stdout, '/x/data/pr/o-r-12\n')

    def test_dir_rejects_a_non_pr_url(self):
        for url in ('https://github.com/o/r/issues/12', 'https://github.com/o/r/pull/x', 'o/r#12', ''):
            with self.subTest(url=url):
                proc = self.run_pr('dir', '--url', url, '--data-dir', '/x/data', code=2)
                self.assertEqual(proc.stdout, '')
        self.run_pr('dir', '--url', URL, code=2)
        self.run_pr('dir', '--data-dir', '/x/data', code=2)

    def test_init_writes_the_state(self):
        proc = self.init()
        self.assertEqual(proc.stdout, f'state {self.state_file}\n')
        driver = {'session': 'sess-1', 'name': '', 'at': NOW}
        self.assertEqual(self.state(), {
            'version': 1,
            'pr': {'owner': 'o', 'repo': 'r', 'number': 12, 'url': URL, 'author': 'builder'},
            'me': 'reviewer',
            'mode': {'confirm': False, 'html': False},
            'config': {'domain': '', 'agents': 3, 'model': 'opus'},
            'skill_dir': '/skills/pr',
            'driver': driver,
            'origin_session': 'sess-1',
            'status': 'reviewing',
            'reason': '',
            'sampled': False,
            'reviewed_head': '',
            'last_event_at': NOW,
            'rounds': [],
            'threads': [],
            'replies': [],
            'decisions': [],
        })
        self.assertEqual(fakegh.calls(self.tmp), [
            ['api', 'user', '--jq', '.login'],
            ['pr', 'view', '12', '--repo', 'o/r', '--json', 'author'],
        ])
        self.assertEqual(self.state_file.stat().st_mode & 0o077, 0)
        # The flags set the mode and the config.
        self.init('--confirm', '--html', '--domain', 'go services', '--agents', '5', '--model', 'sonnet',
                  now='2026-12-05T11:00:00Z')
        state = self.state()
        self.assertEqual(state['mode'], {'confirm': True, 'html': True})
        self.assertEqual(state['config'], {'domain': 'go services', 'agents': 5, 'model': 'sonnet'})
        self.assertEqual(state['driver']['at'], '2026-12-05T11:00:00Z')

    def test_init_moves_an_old_state_aside(self):
        self.init()
        first = self.state()
        self.init(now='2026-12-05T10:00:05Z')
        aside = Path(f'{self.dir}.20261205T100005Z')
        self.assertEqual(json.loads((aside / 'state.json').read_text(encoding='utf-8')), first)
        self.assertEqual(self.state()['driver']['at'], '2026-12-05T10:00:05Z')
        # A second move in the same second does not overwrite the first.
        self.init(now='2026-12-05T10:00:05Z')
        self.assertTrue(aside.is_dir())
        self.assertTrue(Path(f'{aside}-1').is_dir())
        self.assertEqual(sorted(p.name for p in self.tmp.glob('state*')),
                         ['state', 'state.20261205T100005Z', 'state.20261205T100005Z-1'])

    def test_init_needs_a_session_id(self):
        self.run_pr('init', '--dir', str(self.dir), '--url', URL, '--skill-dir', '/skills/pr',
                    code=2, drop=('CLAUDE_CODE_SESSION_ID',))
        self.assertFalse(self.dir.exists())
        self.assertEqual(fakegh.calls(self.tmp), [])
        # A bad input also stops before the state is written.
        self.run_pr('init', '--dir', str(self.dir), '--url', 'nope', '--skill-dir', '/skills/pr', code=2)
        self.run_pr('init', '--dir', str(self.dir), '--url', URL, code=2)
        self.run_pr('init', '--dir', str(self.dir), '--url', URL, '--skill-dir', '/s', '--agents', '0', code=2)
        self.assertFalse(self.dir.exists())

    def test_init_fails_when_gh_fails(self):
        self.gh_env = fakegh.install(self.tmp, [{'match': 'api user', 'stdout': '', 'code': 1}])
        self.run_pr('init', '--dir', str(self.dir), '--url', URL, '--skill-dir', '/skills/pr', code=3)
        self.assertFalse(self.dir.exists())

    def test_status_lines(self):
        self.init()
        self.assertEqual(self.run_pr('status', '--dir', str(self.dir)).stdout, '\n'.join([
            f'pr o/r#12 {URL}',
            'status reviewing',
            'driver sess-1',
            'mode confirm=false html=false',
            'head none',
            'rounds 0',
            'threads open=0 fixed=0 accepted=0 pushed-back=0 escalated=0',
        ]) + '\n')
        self.with_threads()
        state = self.state()
        state['status'] = 'waiting-owner'
        state['reason'] = 'escalated thread'
        state['reviewed_head'] = 'abc123'
        state['driver'] = {'session': 'sess-2', 'name': 'second', 'at': NOW}
        state['mode'] = {'confirm': True, 'html': True}
        state['rounds'] = [{'n': 1}, {'n': 2}]
        state['threads'][0]['status'] = 'escalated'
        self.write_state(state)
        self.assertEqual(self.run_pr('status', '--dir', str(self.dir)).stdout, '\n'.join([
            f'pr o/r#12 {URL}',
            'status waiting-owner (escalated thread)',
            'driver sess-2 second',
            'mode confirm=true html=true',
            'head abc123',
            'rounds 2',
            'threads open=0 fixed=1 accepted=0 pushed-back=0 escalated=1',
        ]) + '\n')
        state['driver'] = None
        self.write_state(state)
        self.assertIn('\ndriver none\n', self.run_pr('status', '--dir', str(self.dir)).stdout)

    def test_status_refuses_a_missing_or_broken_state(self):
        self.run_pr('status', '--dir', str(self.dir), code=2)
        self.dir.mkdir()
        for text in ('[]', '5', 'null', '"x"', '{}', '{not json', '{"version": 2}'):
            with self.subTest(text=text):
                self.state_file.write_text(text, encoding='utf-8')
                self.run_pr('status', '--dir', str(self.dir), code=3)

    def test_set_status_and_reason(self):
        self.init()
        self.run_pr('set', '--dir', str(self.dir), '--status', 'watching', '--reason', 'waiting for CI')
        state = self.state()
        self.assertEqual((state['status'], state['reason']), ('watching', 'waiting for CI'))
        self.assertIn('\nstatus watching (waiting for CI)\n',
                      self.run_pr('status', '--dir', str(self.dir)).stdout)
        # A new status without a reason clears the old reason.
        self.run_pr('set', '--dir', str(self.dir), '--status', 'reviewing')
        state = self.state()
        self.assertEqual((state['status'], state['reason']), ('reviewing', ''))
        self.run_pr('set', '--dir', str(self.dir), '--sampled', 'true', '--domain', 'sql',
                    '--skill-dir', '/other')
        state = self.state()
        self.assertEqual((state['sampled'], state['config']['domain'], state['skill_dir']),
                         (True, 'sql', '/other'))
        self.assertEqual(state['status'], 'reviewing')
        self.run_pr('set', '--dir', str(self.dir), '--sampled', 'false')
        self.assertFalse(self.state()['sampled'])
        before = self.state()
        for args in (['--status', 'bogus'], ['--sampled', 'yes'], ['--reason', 'x'], []):
            with self.subTest(args=args):
                self.run_pr('set', '--dir', str(self.dir), *args, code=2)
                self.assertEqual(self.state(), before)

    def test_thread_set_and_seen(self):
        self.with_threads()
        self.run_pr('thread', 'set', '--dir', str(self.dir), '--thread', '101', '--status', 'pushed-back')
        thread = self.state()['threads'][0]
        self.assertEqual((thread['status'], thread['last_reply_seen']), ('pushed-back', 0))
        self.run_pr('thread', 'set', '--dir', str(self.dir), '--thread', '101', '--status', 'accepted',
                    '--seen', '555')
        threads = self.state()['threads']
        self.assertEqual((threads[0]['status'], threads[0]['last_reply_seen']), ('accepted', 555))
        self.assertEqual((threads[1]['status'], threads[1]['last_reply_seen']), ('fixed', 0))
        self.assertIn('threads open=0 fixed=1 accepted=1 pushed-back=0 escalated=0',
                      self.run_pr('status', '--dir', str(self.dir)).stdout)

    def test_thread_set_rejects_unknowns(self):
        self.with_threads()
        before = self.state()
        base = ['thread', 'set', '--dir', str(self.dir)]
        cases = [
            ['--thread', '999', '--status', 'fixed'],
            ['--thread', '101', '--status', 'done'],
            ['--thread', 'x', '--status', 'fixed'],
            ['--thread', '101'],
            ['--thread', '101', '--status', 'fixed', '--seen', 'x'],
            ['--status', 'fixed'],
        ]
        for args in cases:
            with self.subTest(args=args):
                self.run_pr(*base, *args, code=2)
                self.assertEqual(self.state(), before)
        self.run_pr('thread', 'bogus', '--dir', str(self.dir), code=2)
        self.run_pr('bogus', '--dir', str(self.dir), code=2)
        self.run_pr(code=2)

    def test_decide_keeps_the_bytes(self):
        self.with_threads()
        # Built from code points, so that this file stays ASCII.
        text = ('Do not approve before Friday.\n\n`code` ' + chr(0xe9) + chr(0x4e2d) + chr(0x1f600)
                + ' \t\n')
        text_file = self.tmp / 'decision.txt'
        text_file.write_bytes(text.encode('utf-8'))
        self.run_pr('decide', '--dir', str(self.dir), '--text-file', str(text_file))
        self.run_pr('decide', '--dir', str(self.dir), '--text-file', str(text_file), '--thread', '101',
                    now='2026-12-05T12:00:00Z')
        decisions = self.state()['decisions']
        self.assertEqual(decisions, [
            {'at': NOW, 'thread': None, 'text': text},
            {'at': '2026-12-05T12:00:00Z', 'thread': 101, 'text': text},
        ])
        before = self.state()
        self.run_pr('decide', '--dir', str(self.dir), '--text-file', str(text_file), '--thread', '999', code=2)
        self.run_pr('decide', '--dir', str(self.dir), '--text-file', str(self.tmp / 'none.txt'), code=2)
        self.run_pr('decide', '--dir', str(self.dir), code=2)
        bad = self.tmp / 'bad.txt'
        bad.write_bytes(b'\xff\xfe')
        self.run_pr('decide', '--dir', str(self.dir), '--text-file', str(bad), code=2)
        self.assertEqual(self.state(), before)

    def test_writes_are_renames(self):
        text_file = self.tmp / 'decision.txt'
        text_file.write_text('ok', encoding='utf-8')
        d = str(self.dir)
        self.init()
        self.assertEqual(sorted(p.name for p in self.dir.iterdir()), ['state.json'])
        self.with_threads()
        steps = [
            ['set', '--dir', d, '--status', 'watching'],
            ['thread', 'set', '--dir', d, '--thread', '101', '--status', 'fixed', '--seen', '3'],
            ['decide', '--dir', d, '--text-file', str(text_file)],
            ['status', '--dir', d],
        ]
        for args in steps:
            with self.subTest(args=args):
                self.run_pr(*args)
                self.assertEqual(sorted(p.name for p in self.dir.iterdir()), ['state.json'])
        self.assertEqual([p for p in self.tmp.rglob('*.tmp')], [])


if __name__ == '__main__':
    unittest.main()
