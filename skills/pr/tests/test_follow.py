"""Contract tests for reference/follow.md, the text that follows the PR after the review."""
import re
import unittest
from pathlib import Path

SKILL = Path(__file__).resolve().parent.parent
FOLLOW = SKILL / 'reference' / 'follow.md'
HEADINGS = ['Start the watch', 'When the watch exits', 'A later round', 'Pushback and escalation',
            'After an approval', 'With --confirm', 'Reach the owner', 'The end']
# The verbs of pr.mjs: dir, init, status, set, and thread set (Task 4), decide,
# ready, and post (Task 5), watch (Task 9), reply and delta-base (Task 10).
VERBS = {'dir', 'init', 'status', 'set', 'thread set', 'decide', 'ready', 'post', 'watch', 'reply', 'delta-base'}
LATER_ROUND = ['HEAD', 'REPLY', 'RESOLVED', 'REOPENED', 'REVIEW_REQUESTED', 'DISMISSED', 'DRAFT']
# The rule for held.json, as SKILL.md Step 8 and step 4 of A later round both state it.
HELD_RULE = (
    'A held point and an entry are the same point when they have the same `kind`, `path`, `line`, and `where` '
    '(the link of the thread that holds a repeat; empty for an unverified blocker).',
    'A write to `<dir>/held.json` never replaces the file: it adds each held point that is not the same point as '
    'an entry, whatever the status of the entries. A different point on the same path and line gets its own entry.',
    'The entry of a point that is posted as a comment leaves the file only after `<pr> post` exits 0 with that '
    'point in the payload',
    'point in the payload; until then the entry stays as it is.',
    'A comment of another point on the same path and line removes nothing. Every other entry stays as it is.',
)
HELD_RULE_GONE = (
    'It removes the entry of a point that this build posts as a comment',
    'that has no entry yet with the same path and line',
    'and leaves the file, and one that the check refutes leaves the file too',
    'until then it stays `open`',
)


def raw_section(text, heading):
    """Return the text under `## heading`, up to the next `## ` heading, as written."""
    return text.split(f'\n## {heading}\n', 1)[1].split('\n## ', 1)[0]


class Follow(unittest.TestCase):
    def setUp(self):
        self.text = FOLLOW.read_text(encoding='utf-8')

    def section(self, heading):
        return ' '.join(raw_section(self.text, heading).split())

    def test_headings_in_order(self):
        self.assertEqual(re.findall(r'(?m)^## (.*)$', self.text), HEADINGS)

    def test_start_the_watch(self):
        body = self.section('Start the watch')
        self.assertIn('Run `<pr> watch --dir <dir>` as a background command, and end the turn.', body)
        self.assertIn('Start no Monitor and no heartbeat: the session is told when the command exits.', body)
        self.assertIn('Run one watch at a time.', body)

    def test_when_the_watch_exits(self):
        raw = raw_section(self.text, 'When the watch exits')
        row = lambda word: re.search(r'(?m)^\| `' + word + r'` \|(.*)\|$', raw).group(1)
        for word in LATER_ROUND:
            with self.subTest(word=word):
                self.assertIn('A later round', row(word))
        self.assertIn('The end, with `merged`', row('MERGED'))
        self.assertIn('The end, with `closed`', row('CLOSED'))
        self.assertIn('The end, with `expired`', row('DEADLINE'))
        self.assertIn('Start no new watch', row('DEADLINE'))
        for word in ('EXPIRED', 'PENDING'):
            with self.subTest(word=word):
                self.assertIn('Start the watch again, and do nothing else.', row(word))
        self.assertIn('Only `--once` prints it.', row('PENDING'))
        body = self.section('When the watch exits')
        self.assertIn('If `MERGED`, `CLOSED`, or `DEADLINE` is among them, it wins: go to The end, and run no '
                      'later round.', body)
        self.assertIn('An exit with no line, or with a non-zero code, also starts a new watch, three times in a row '
                      'at most. When the watch exits that way a fourth time in a row, start no new watch: Reach the '
                      'owner.', body)
        self.assertIn('A restart after `EXPIRED` or `PENDING` does not count toward the three', body)

    def test_event_table_covers_every_event(self):
        raw = raw_section(self.text, 'When the watch exits')
        words = re.findall(r'(?m)^\| `([A-Z_]+)` \|', raw)
        self.assertEqual(sorted(words), sorted(LATER_ROUND + ['MERGED', 'CLOSED', 'DEADLINE', 'EXPIRED', 'PENDING']))

    def test_a_later_round(self):
        body = self.section('A later round')
        for needle in (
            '<pr> delta-base --dir <dir> --clone <clone>',
            '`WHOLE`',
            'one agent per about 400 changed lines, at most the agent count',
            'Keep only blockers and suggestions on lines in the delta.',
            'Each new blocker gets the blocker check of Step 7.',
            'For a blocker thread, a second agent checks a fixed or accepted verdict with only the thread and the '
            'code. If it disagrees or gives no verdict, the thread stays open.',
            'Record each verdict with `<pr> thread set`, with `--seen` set to the newest comment id of the thread.',
            '<pr> thread set --dir <dir> --thread <id> --status <status> --seen <comment id>',
            'After round 1, post no new nit, and no comment on a line outside the delta, unless it is a confirmed '
            'blocker.',
            'Reply on a thread only for a pushback or to answer a direct question from the author.',
            'A fixed thread gets no reply.',
            '<pr> ready --dir <dir> --delta-blockers <n>',
            '<pr> post --dir <dir> --payload <dir>/payload.json --delta-blockers <n>',
            'the payload is an `APPROVE` with the encouraging body and the new suggestions, if any.',
            'Then start the watch again.',
            'When a round ends with nothing to post, record its head with '
            '`<pr> set --dir <dir> --reviewed-head <head>`, so that the next delta starts there.',
        ):
            with self.subTest(needle=needle):
                self.assertIn(needle, body)

    def test_held_points_hold_approval(self):
        body = self.section('A later round')
        self.assertIn('An open entry of `<dir>/held.json` holds approval: while one is open, post no `APPROVE`, '
                      'also when `<pr> ready` prints `ready`.', body)
        self.assertIn('The thread pass also covers each entry of `<dir>/held.json` whose status is `open`', body)

    def test_head_moved_runs_the_round_again(self):
        body = self.section('A later round')
        self.assertIn('On exit 6 with the state `OPEN`, run the round again from step 1 on the new head.', body)

    def test_pushback_and_escalation(self):
        body = self.section('Pushback and escalation')
        self.assertIn('Reply once, with `<pr> reply --pushback`, and name the specific concern that remains.', body)
        self.assertIn('If the author disagrees again, run `<pr> thread set --status escalated`, post nothing more on '
                      'that thread, and give the owner the thread link and both positions.', body)
        self.assertIn('<pr> reply --dir <dir> --thread <id> --body-file <file> --pushback', body)
        self.assertIn('<pr> decide --dir <dir> --text-file <file> --thread <id>', body)
        self.assertIn('word for word, before it is acted on', body)
        for answer in ('accept', 'hold', 'words to post'):
            with self.subTest(answer=answer):
                self.assertIn(f'**{answer.capitalize()}**', body)

    def test_after_an_approval(self):
        body = self.section('After an approval')
        self.assertIn('The watch goes on.', body)
        self.assertIn('New commits get a delta pass.', body)
        self.assertIn('If they are clean and the approval stands, post nothing.', body)
        self.assertIn('After `DISMISSED`, when they are clean, approve again.', body)
        self.assertIn('A confirmed blocker gets a `COMMENT` review.', body)
        self.assertIn('An `APPROVE` is posted only when `<pr> ready` prints `ready` and no entry of '
                      '`<dir>/held.json` is open; when it prints `hold:`, the rule of step 5 decides.', body)
        self.assertNotIn('rides in a new `APPROVE` review.', body)

    def test_with_confirm(self):
        body = self.section('With --confirm')
        self.assertIn('Show the drafts in the chat as Step 9 does, run '
                      '`<pr> set --dir <dir> --status waiting-owner --reason "drafts wait for post all"`, '
                      'start the watch again, and end the turn.', body)
        self.assertIn('fold its results into the pending drafts', body)
        self.assertIn('Pass `--confirmed` only after "post all"', body)
        self.assertIn('After "post all", when `<pr> post` exits 0, remove from `<dir>/held.json` the entries of the '
                      'points that the payload posted, by the remove rule of step 4 of A later round.', body)
        self.assertIn('On exit 4, 5, or 7 after "post all", Reach the owner.', body)
        self.assertIn('When a round ends with nothing to post and no draft waits for "post all", record its head '
                      'with `<pr> set --dir <dir> --reviewed-head <head>`.', body)

    def test_reach_the_owner(self):
        body = self.section('Reach the owner')
        self.assertIn('Do all of these: set the status and the reason in the state, write the message in the chat, '
                      'and send a push notification when that tool is available.', body)
        for case in ('An escalated thread', 'An unverified blocker', 'Drafts that wait', 'A blocked post',
                     'The end'):
            with self.subTest(case=case):
                self.assertIn(case, body)
        self.assertRegex(body, r'exit 4, 5, or 7')
        self.assertIn('a denied permission', body)

    def test_reach_the_owner_after_a_relay(self):
        body = self.section('Reach the owner')
        self.assertIn('In a session that the relay started, also send the message with SendMessage to the session '
                      'in `origin_session` of the state.', body)

    def test_the_end(self):
        body = self.section('The end')
        self.assertIn('<pr> set --dir <dir> --status done --reason <merged|closed|expired>', body)
        self.assertIn('stop the watch if one runs', body)
        self.assertIn('tell the owner in one line', body)

    def test_the_end_disarms_the_relay(self):
        body = self.section('The end')
        self.assertIn('run `node <plugin_root>/hooks/relay-ctl.mjs disarm`', body)
        self.assertIn('`<plugin_root>` is two folders above `<skill_dir>`', body)
        self.assertIn('`<skill_dir>` is the `skill_dir` value of `<dir>/state.json`', body)

    def test_held_entries_are_added_and_removed(self):
        body = self.section('A later round')
        for needle in HELD_RULE:
            with self.subTest(needle=needle):
                self.assertIn(needle, body)
        for gone in HELD_RULE_GONE:
            with self.subTest(gone=gone):
                self.assertNotIn(gone, ' '.join(self.text.split()))
        self.assertIn('When it exits 0, remove from `<dir>/held.json` the entries of the points that the payload '
                      'posted, by the remove rule of step 4.', body)
        self.assertIn('its entry leaves the file by the remove rule of step 4. One that the check refutes leaves the '
                      'file in this pass.', body)
        self.assertNotIn('replaces the entries of round', body)
        self.assertNotIn('is not added a second time', body)

    def test_sampled_delta_is_lasting(self):
        body = self.section('A later round')
        self.assertIn('<pr> set --dir <dir> --sampled true', body)
        self.assertIn('A sampled delta is lasting: from then on the review does not approve, as after a sampled '
                      'diff in round 1.', body)

    def test_delta_is_limited_to_the_pr(self):
        body = self.section('A later round')
        self.assertIn('gh pr diff <number> --name-only', body)
        self.assertIn('git -C <clone> diff <commit> HEAD -- <files>', body)
        self.assertIn('Count the lines of this limited delta for the agent count and for the sample limit.', body)
        self.assertIn('Keep a finding only when its line is also in the PR diff (`gh pr diff <number>`).', body)

    def test_held_only_round_posts_no_review(self):
        body = self.section('A later round')
        self.assertIn('In a later round, a point that is only held is not a new finding: a round whose only new '
                      'points are held posts no review, as step 5 says. The empty `COMMENT` of Step 8 belongs to '
                      'round 1 only.', body)

    def test_pushback_limit_escalates(self):
        body = self.section('Pushback and escalation')
        self.assertIn('Exit 7 with `refused: pushback limit` means that the thread already has its pushback: '
                      'escalate as the next paragraph says. It is not a blocked post.', body)
        self.assertIn('except the pushback limit', self.section('A later round'))

    def test_waiting_owner_after_a_post(self):
        body = self.section('A later round')
        self.assertIn('A post sets the status to `watching` or `approved` and clears the reason, so while something '
                      'still waits for the owner, set `waiting-owner` with its reason again.', body)

    def test_reply_on_a_thread_outside_the_pass(self):
        body = self.section('A later round')
        self.assertIn('For a `REPLY` line on a nit thread, or on a `fixed` or `accepted` thread, read the reply, and '
                      'answer a direct question from the author as step 7 says.', body)

    def test_relay_ctl_verbs_are_real(self):
        from test_relay import relay_ctl_verbs
        used = set(re.findall(r'relay-ctl\.mjs ([a-z]+)', self.text))
        self.assertEqual(used, {'disarm'})
        self.assertEqual(used - relay_ctl_verbs(), set())

    def test_no_variable_in_a_reference_file(self):
        self.assertNotIn('${', self.text)

    def test_names_only_real_commands(self):
        used = set(re.findall(r'<pr> (thread [a-z-]+|[a-z-]+)', self.text))
        self.assertTrue(used)
        self.assertEqual(used - VERBS, set())

    def test_ascii(self):
        self.assertTrue(self.text.isascii())


if __name__ == '__main__':
    unittest.main()
