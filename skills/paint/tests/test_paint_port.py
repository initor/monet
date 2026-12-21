"""Contract tests for the paint port to the plugin layout (LAB-1)."""
import os
import re
import subprocess
import unittest
from pathlib import Path

import skillkit

SKILL = Path(__file__).resolve().parents[1]
REPO = SKILL.parent.parent
SKILL_MD = SKILL / 'SKILL.md'
EXPLAINER = SKILL / 'reference/explainer.md'
ROOT = '${CLAUDE_PLUGIN_ROOT}'
OWN = '${CLAUDE_SKILL_DIR}'
HAIRLINE = OWN + '/hairline'
EM_DASH = chr(0x2014)
TEXT_SUFFIXES = {'.md', '.py', '.js', '.mjs'}
# The acceptance grep, with each literal split by a char class so this file does not match it.
PRIVATE = re.compile(r'W[a]yne|w[a]wen|~/[.]claude|~/[.]config|[.][.]/voice|[.][.]/hairline-create')


def git(*args):
    env = {k: v for k, v in os.environ.items() if not k.startswith('GIT_')}
    return subprocess.run(['git', '-C', str(REPO), *args], check=True, capture_output=True,
                          text=True, env=env, timeout=30).stdout


def docs():
    """SKILL.md and every .md file under reference/."""
    return [SKILL_MD, *sorted((SKILL / 'reference').rglob('*.md'))]


def flat(text):
    return ' '.join(text.split())


def section(body, heading):
    """The body of the `## heading` section, joined onto one line."""
    return flat(body.split(f'\n## {heading}\n', 1)[1].split('\n## ', 1)[0])


class PaintPort(unittest.TestCase):
    def setUp(self):
        self.skill = skillkit.read_skill(SKILL_MD)
        self.text = SKILL_MD.read_text(encoding='utf-8')
        self.explainer = EXPLAINER.read_text(encoding='utf-8')

    def test_command_folded(self):
        meta = self.skill.frontmatter
        self.assertEqual(meta['name'], 'paint')
        for intent in ('architecture', 'sequence', 'Hairline', 'Anatomy', 'logo', 'report'):
            self.assertIn(intent, meta['description'])
        for flag in ('--flavor', '--sheet', '--explainer', '--explore'):
            self.assertIn(flag, meta['argument-hint'])
            self.assertIn(flag, self.skill.body)
        self.assertIn('Arguments: $ARGUMENTS', section(self.skill.body, 'Arguments'))
        self.assertEqual(set(meta['allowed-tools']),
                         {'Read', 'Write', 'Edit', 'Glob', 'Grep', 'Bash', 'AskUserQuestion', 'Agent', 'Skill'})
        self.assertEqual(git('ls-files', 'import/skills/paint', 'import/commands/monet/paint.md',
                             'import/bin/test-paint-explainer.py'), '')
        for gone in ('import/skills/paint', 'import/commands/monet/paint.md',
                     'import/bin/test-paint-explainer.py', 'commands'):
            self.assertFalse((REPO / gone).exists(), gone)

    def test_paint_is_the_only_visual_entry(self):
        self.assertEqual(list(SKILL.rglob('SKILL.md')), [SKILL_MD])
        for name in ('visual-design', 'hairline-create', 'anatomy', 'visualize'):
            self.assertFalse((SKILL.parent / name / 'SKILL.md').exists(), name)
            self.assertNotIn('monet:' + name, self.skill.body)
        for file in ('diagram/guide.md', 'design/guide.md', 'anatomy/guide.md',
                     'hairline/guide.md', 'reference/report.md'):
            with self.subTest(guide=file):
                self.assertIn(OWN + '/' + file, self.skill.body)
                self.assertTrue((SKILL / file).is_file())

    def test_report_layouts_stay_reachable(self):
        report = (SKILL / 'reference/report.md').read_text(encoding='utf-8')
        for name in ('reference/base.md', 'reference/sheet.md', 'reference/explainer.md',
                     'reference/flavors/<flavor>.md', 'scripts/explainer.mjs'):
            self.assertIn(OWN + '/' + name, report)
        for flavor in ('minimal', 'technical', 'showcase'):
            self.assertTrue((SKILL / 'reference/flavors' / (flavor + '.md')).is_file())
        for flag in ('--sheet', '--explainer', '--flavor'):
            self.assertIn(flag, report)

    def test_voice_and_hairline_by_plugin_path(self):
        text = flat(self.explainer)
        for ref in (HAIRLINE + '/guide.md', HAIRLINE + '/concepts.md', HAIRLINE + '/rules.md',
                    ROOT + '/skills/voice/reference/ste-lite.md',
                    'python3 ' + ROOT + '/skills/voice/scripts/ste_check.py',
                    OWN + '/scripts/explainer.mjs'):
            self.assertIn(ref, text)
        self.assertNotIn('monet:hairline-create', text)
        for path in docs():
            self.assertNotIn('../', path.read_text(encoding='utf-8'), path)
        # One line names both tokens next to their values, for files read with a plain Read.
        names = [line for line in self.text.splitlines()
                 if re.search(r'(?<!\{)CLAUDE_PLUGIN_ROOT\b', line) and f'`{ROOT}`' in line
                 and re.search(r'(?<!\{)CLAUDE_SKILL_DIR\b', line) and f'`{OWN}`' in line]
        self.assertEqual(len(names), 1, names)

    def test_no_dotfiles_paths_or_name(self):
        self.assertIn("under the user's name", flat(self.text))
        for path in docs():
            text = path.read_text(encoding='utf-8')
            for n, line in enumerate(text.splitlines(), 1):
                self.assertIsNone(PRIVATE.search(line), f'{path}:{n}')
            self.assertEqual(skillkit.dotfiles_paths(text), [], path)
        for path in sorted(SKILL.rglob('*')):
            if path.is_file() and path.suffix in TEXT_SUFFIXES:
                self.assertNotIn(EM_DASH, path.read_text(encoding='utf-8'), path)

    def test_voice_is_still_a_sibling(self):
        self.assertIn('Skill tool as `monet:voice`', flat(self.skill.body))
        self.assertIn('`--no-ste`', self.skill.body)

    def test_no_skill_placeholders_left(self):
        for path in sorted(SKILL.rglob('*.md')):
            text = path.read_text(encoding='utf-8')
            # Each needle is split so a whole-dir grep for the placeholder does not match this file.
            for placeholder in ('<this' + ' skill>', '<voice' + ' skill>'):
                self.assertNotIn(placeholder, text, path)

    def test_no_other_skill_md_by_path(self):
        for path in docs():
            self.assertEqual(skillkit.skill_md_refs(path.read_text(encoding='utf-8'), 'paint'), [], path)


if __name__ == '__main__':
    unittest.main()
