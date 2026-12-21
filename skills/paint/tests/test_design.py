"""Contracts for direct creative work and resumable design rounds in Paint."""
import re
import unittest
from pathlib import Path

import skillkit

PAINT = Path(__file__).resolve().parents[1]
DESIGN = PAINT / 'design'
GUIDE = DESIGN / 'guide.md'
REFERENCE = DESIGN / 'reference'
OWN = '${CLAUDE_SKILL_DIR}'
PRIVATE = re.compile(r'W[a]yne|w[a]wen|~/[.]claude|~/[.]config|git-s[h]ip')
FIRST_PERSON = re.compile(r'\bI\b|\b(?i:me|my)\b')


def section(body, heading):
    """The body of a second-level heading, joined onto one line."""
    return ' '.join(body.split(f'\n## {heading}\n', 1)[1].split('\n## ', 1)[0].split())


class PaintDesign(unittest.TestCase):
    def setUp(self):
        self.guide = GUIDE.read_text(encoding='utf-8')

    def test_paint_is_the_entry_point(self):
        paint = skillkit.read_skill(PAINT / 'SKILL.md')
        self.assertIn(f'{OWN}/design/guide.md', paint.body)
        self.assertIn('--explore', paint.body)
        self.assertIn('Agent', paint.frontmatter['allowed-tools'])
        self.assertFalse((PAINT.parent / 'visual-design/SKILL.md').exists())
        self.assertEqual(list(DESIGN.rglob('SKILL.md')), [])
        self.assertFalse(self.guide.startswith('---'))
        self.assertNotIn('$ARGUMENTS', self.guide)

    def test_direct_output_and_opt_in_rounds(self):
        start = self.guide.split('\n## ', 1)[0]
        for needle in ('--explore', 'options', 'work folder', 'goal.md', 'resume',
                       'Never publish, upload, or post', 'explicit'):
            self.assertIn(needle, start)
        direct = section(self.guide, 'Direct')
        for needle in ('Logo', 'SVG', 'HTML', 'Animation', 'reduced motion',
                       'Skip rounds', 'absolute path'):
            self.assertIn(needle, direct)
        self.assertNotIn('iterate.html', direct)

    def test_resume_existing_rounds_in_place(self):
        folder = section(self.guide, 'The work folder')
        for needle in ('.planning/tmp/visual-design/<topic>/', 'git check-ignore',
                       'Decisions', 'resume in place', 'pending', 'supplied a pick'):
            self.assertIn(needle, folder)
        for item in ('goal.md', 'brief.md', 'research/', 'iterate.html',
                     'tools/', 'history/', 'learnings.md'):
            self.assertIn(f'| `{item}` |', folder)
        steps = section(self.guide, 'Rounds')
        for needle in ('Three or more designers', 'skeptic', 'lighter', 'Stop for the pick',
                       "owner's words", 'new ID', 'real browser'):
            self.assertIn(needle, steps)
        options = (REFERENCE / 'options-page.md').read_text(encoding='utf-8')
        for needle in ('never reused', 'Earlier rounds stay', 'never on the page'):
            self.assertIn(needle, options)
        report = section(self.guide, 'Report')
        for needle in ('work folder', 'round', 'option IDs', 'owner'):
            self.assertIn(needle, report)

    def test_design_and_page_references_resolve_inside_paint(self):
        for name in ('options-page.md', 'rounds.md', 'verify-and-ship.md'):
            self.assertIn(f'{OWN}/design/reference/{name}', self.guide)
        options = (REFERENCE / 'options-page.md').read_text(encoding='utf-8')
        for name in ('base.md', 'flavors/minimal.md'):
            self.assertIn(f'{OWN}/reference/{name}', options)
        for path in DESIGN.rglob('*.md'):
            text = path.read_text(encoding='utf-8')
            self.assertNotIn('../', text, path)
            self.assertNotRegex(text, r'[`(]reference/')
            for var, ref, line in skillkit.path_refs(text):
                self.assertEqual(var, 'CLAUDE_SKILL_DIR', path)
                self.assertTrue((PAINT / ref).is_file(), f'{path}:{line}: {ref}')

    def test_generic_text_and_no_dotfiles_paths(self):
        for path in DESIGN.rglob('*.md'):
            text = path.read_text(encoding='utf-8')
            self.assertNotIn(chr(0x2014), text, path)
            self.assertNotRegex(text, PRIVATE, path)
            self.assertEqual(skillkit.dotfiles_paths(text), [], path)
            self.assertNotRegex(re.sub(r'"[^"\n]*"', '""', text), FIRST_PERSON, path)
            self.assertEqual(skillkit.skill_md_refs(text, 'paint'), [], path)

    def test_hands_off_by_monet_name(self):
        verify = (REFERENCE / 'verify-and-ship.md').read_text(encoding='utf-8')
        for text in (self.guide, section(verify, 'Ship')):
            self.assertIn('Skill tool as `monet:voice`', text)
            self.assertIn('`--no-ste`', text)
            self.assertIn('`monet:handoff`', text)
            self.assertIn('through `/monet:ship`', text)
            self.assertNotRegex(text, r'(?<![:\w-])`(voice|handoff)`')


if __name__ == '__main__':
    unittest.main()
