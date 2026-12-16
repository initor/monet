"""Contract tests for reference/relay.md, the procedure that hands a review to a new session."""
import re
import unittest
from pathlib import Path

SKILL = Path(__file__).resolve().parent.parent
REPO = SKILL.parent.parent
RELAY = SKILL / 'reference' / 'relay.md'
PR_MJS = SKILL / 'scripts' / 'pr.mjs'
RELAY_CTL = REPO / 'hooks' / 'relay-ctl.mjs'
HEADINGS = ['Hand off', 'If the relay fails', 'After the handoff']


def raw_section(text, heading):
    """Return the text under `## heading`, up to the next `## ` heading, as written."""
    return text.split(f'\n## {heading}\n', 1)[1].split('\n## ', 1)[0]


def pr_flags():
    """Map each verb of pr.mjs to the flags it takes, read from its FLAGS table."""
    source = PR_MJS.read_text(encoding='utf-8')
    table = source.split('const FLAGS = {', 1)[1].split('\n};', 1)[0]
    flags = {}
    for verb, values, switches in re.findall(
            r"^\s*'?([a-z -]+?)'?: \{ values: \[([^\]]*)\], switches: \[([^\]]*)\] \},$", table, re.M):
        flags[verb] = set(re.findall(r"'([a-z-]+)'", values + switches))
    return flags


def relay_ctl_verbs():
    """The verbs of relay-ctl.mjs, read from its usage text."""
    source = RELAY_CTL.read_text(encoding='utf-8')
    usage = source.split('const USAGE =', 1)[1].split(';\n', 1)[0]
    return set(re.findall(r'relay-ctl\.mjs ([a-z]+)', usage))


def pr_commands(text):
    """Each `<pr> ...` command in a code span, as (verb, set of flags)."""
    found = []
    for span in re.findall(r'`(<pr> [^`]*)`', text):
        words = span.split()[1:]
        verb = ' '.join(words[:2]) if words[0] in ('driver', 'thread') else words[0]
        found.append((verb, set(re.findall(r'--([a-z-]+)', span))))
    return found


class Relay(unittest.TestCase):
    def setUp(self):
        self.text = RELAY.read_text(encoding='utf-8')

    def section(self, heading):
        return ' '.join(raw_section(self.text, heading).split())

    def intro(self):
        return ' '.join(self.text.split('\n## ', 1)[0].split())

    def test_headings_in_order(self):
        self.assertEqual(re.findall(r'(?m)^## (.*)$', self.text), HEADINGS)

    def test_intro_defines_the_names(self):
        first = ' '.join(self.text.split('\n\n')[1].split())
        self.assertIn('`<dir>` is the folder that holds this copy', first)
        self.assertIn('`<pr>` is `node <skill_dir>/scripts/pr.mjs`', first)
        self.assertIn('`<skill_dir>` is the `skill_dir` value of `<dir>/state.json`', first)
        self.assertIn('`<plugin_root>` is two folders above `<skill_dir>`', first)
        body = self.intro()
        self.assertIn('If `<pr> driver show` does not name this session, follow "After the handoff" only.', body)
        self.assertIn('echo "$CLAUDE_CODE_SESSION_ID"', body)
        self.assertIn('If `<pr> status --dir <dir>` prints `status done`', body)

    def test_hand_off(self):
        body = self.section('Hand off')
        for needle in (
            'Finish the step in progress. A round in flight completes, with its post.',
            'Stop the watch command with TaskStop.',
            '`<dir>/handoff/<stamp>.md`',
            'date -u +%Y%m%dT%H%M%SZ',
            'Done, Next, and Open escalations',
            '<pr> driver release --dir <dir>',
            '<pr> kickoff --dir <dir> --handoff <file>',
            'Note the session id that it prints.',
            'Every 30 seconds, for 10 minutes at most, run `<pr> driver show` until it names another session.',
            '<pr> driver show --dir <dir>',
            'node <plugin_root>/hooks/relay-ctl.mjs mute',
        ):
            with self.subTest(needle=needle):
                self.assertIn(needle, body)

    def test_hand_off_order(self):
        body = self.section('Hand off')
        order = ['TaskStop', '<dir>/handoff/<stamp>.md', '<pr> driver release', '<pr> kickoff',
                 'Every 30 seconds', 'If the relay fails', 'relay-ctl.mjs mute']
        places = [body.index(word) for word in order]
        self.assertEqual(places, sorted(places))

    def test_hand_off_has_eight_steps(self):
        raw = raw_section(self.text, 'Hand off')
        self.assertEqual(re.findall(r'(?m)^(\d+)\. ', raw), [str(n) for n in range(1, 9)])

    def test_if_the_relay_fails(self):
        body = self.section('If the relay fails')
        for needle in (
            '<pr> driver take --dir <dir>',
            'Exit 4 means that the new session has it: go on as a success',
            'claude stop <id>',
            'node <plugin_root>/hooks/relay-ctl.mjs mute',
            '<pr> watch --dir <dir>',
            'Do not try a relay again in this session.',
        ):
            with self.subTest(needle=needle):
                self.assertIn(needle, body)
        self.assertLess(body.index('<pr> driver take'), body.index('claude stop <id>'))

    def test_relay_fails_starts_a_watch_only_when_one_was_stopped(self):
        body = self.section('If the relay fails')
        for needle in (
            'If step 2 of "Hand off" stopped a watch, start the watch again: run `<pr> watch --dir <dir>`',
            'If it stopped none, start no watch, and go on from where the review stood: drafts that wait for '
            '"post all", or a blocked post.',
        ):
            with self.subTest(needle=needle):
                self.assertIn(needle, body)
        self.assertNotIn('4. Start the watch again', raw_section(self.text, 'If the relay fails'))

    def test_intro_hands_nothing_off_when_a_check_fails(self):
        intro = self.intro()
        failed = 'If `<pr> status` or `<pr> driver show` fails, tell the owner its message, and hand nothing off.'
        self.assertIn(failed, intro)
        self.assertLess(intro.index('`<pr> driver show --dir <dir>`'), intro.index(failed))

    def test_after_the_handoff(self):
        body = self.section('After the handoff')
        self.assertIn('Act on no event', body)
        self.assertIn('SendMessage', body)
        self.assertIn("the owner's words", body)
        self.assertIn('Show the owner each message that the live session sends here.', body)

    def test_a_failed_relay_reaches_the_owner(self):
        raw = raw_section(self.text, 'If the relay fails')
        step = ' '.join(re.search(r'(?ms)^5\. (.*)', raw).group(1).split())
        self.assertIn('Reach the owner as "Reach the owner" of `follow.md` says, with the reason `relay failed`, and '
                      'say what failed. `follow.md` is in `<skill_dir>/reference/`.', step)
        self.assertNotIn('Tell the owner what failed.', step)
        self.assertIn('Do not try a relay again in this session.', step)

    def test_no_live_session_names_the_next_step(self):
        body = self.section('After the handoff')
        self.assertIn('When `claude agents --json` shows no live session that runs, tell the owner, and tell the '
                      'owner to run `/monet:pr <url> --follow` in a new session, where `<url>` is the `url` of `pr` in '
                      '`<dir>/state.json`. Do nothing else.', body)

    def test_no_variable_in_a_reference_file(self):
        self.assertNotIn('${', self.text)

    def test_names_only_real_commands(self):
        flags = pr_flags()
        self.assertIn('driver show', flags)
        used = pr_commands(self.text)
        self.assertTrue(used)
        for verb, given in used:
            with self.subTest(verb=verb):
                self.assertIn(verb, flags)
                self.assertEqual(given - flags[verb], set())
        ctl = set(re.findall(r'relay-ctl\.mjs ([a-z]+)', self.text))
        self.assertTrue(ctl)
        self.assertEqual(ctl - relay_ctl_verbs(), set())
        self.assertEqual(set(re.findall(r'`claude ([a-z]+)', self.text)) - {'stop', 'agents'}, set())

    def test_points_only_to_real_headings(self):
        follow = (SKILL / 'reference' / 'follow.md').read_text(encoding='utf-8')
        follow_headings = set(re.findall(r'(?m)^## (.*)$', follow))
        for name in re.findall(r'"([A-Z][a-z][^"]*)" of `follow\.md`', self.text):
            with self.subTest(name=name):
                self.assertIn(name, follow_headings)
        for name in re.findall(r'follow "([^"]+)"', self.text):
            with self.subTest(name=name):
                self.assertIn(name, HEADINGS)

    def test_ascii(self):
        self.assertTrue(self.text.isascii())


if __name__ == '__main__':
    unittest.main()
