"""Contract tests for the pr port to the plugin layout (CORE-8)."""
import os
import re
import subprocess
import unittest
from pathlib import Path

import skillkit

SKILL = Path(__file__).resolve().parent.parent
REPO = SKILL.parent.parent
SKILL_MD = SKILL / 'SKILL.md'
WRAPPER_TOOLS = ['Read', 'Write', 'Bash', 'Glob', 'Grep', 'Agent', 'AskUserQuestion']
# Built so that this file does not hold the words it scans for.
PRIVATE = re.compile(r'git-[s]hip|[W]ayne|[w]awen|~/[.]claude')


def git(*args):
    env = {k: v for k, v in os.environ.items() if not k.startswith('GIT_')}
    return subprocess.run(['git', '-C', str(REPO), *args], check=True, capture_output=True,
                          text=True, env=env, timeout=30).stdout


def section(body, heading):
    """Return the text under `## heading`, up to the next `## ` heading, with whitespace collapsed."""
    return ' '.join(body.split(f'## {heading}\n', 1)[1].split('\n## ', 1)[0].split())


class PrPort(unittest.TestCase):
    def setUp(self):
        self.skill = skillkit.read_skill(SKILL_MD)
        self.text = SKILL_MD.read_text(encoding='utf-8')

    def step(self, heading):
        return section(self.skill.body, heading)

    def test_frontmatter_folds_command(self):
        meta = self.skill.frontmatter
        self.assertEqual(meta['name'], 'pr')
        self.assertEqual(meta['argument-hint'],
                         '<pr-url> [--html] [--post | --follow [--confirm]] [--domain <expertise>] [--agents <N>] [--model <model>]')
        self.assertLessEqual(len(meta['description']), 500)
        args = self.step('Arguments')
        for needle in ('$ARGUMENTS', 'PR URL', '`--html`', '`--post`', '`--follow`', '`--confirm`', '`--domain <expertise>`',
                       '`--agents <N>`', '`--model <model>`', '`agent_model`', 'Default: `opus`.'):
            self.assertIn(needle, args)
        self.assertEqual(git('ls-files', 'import/skills/pr', 'import/commands/monet/pr.md'), '')

    def test_headings(self):
        headings = re.findall(r'(?m)^## (Step \d+: .*)$', self.skill.body)
        self.assertEqual(headings, [
            'Step 1: Parse PR input',
            'Step 2: Set the review configuration',
            'Step 3: Clone the PR and open the state',
            'Step 4: Collect the diff and assign files to agents',
            'Step 5: Spawn N parallel review sub-agents',
            'Step 6: Format review comments',
            'Step 7: Check each blocker',
            'Step 8: Choose the event and build the payload',
            'Step 9: Report',
            'Step 10: Post',
            'Step 11: Follow the PR',
        ])

    def test_description_names_the_follow(self):
        desc = self.skill.frontmatter['description']
        self.assertIn('Only --follow watches the PR and can approve.', desc)
        self.assertIn('--post for one COMMENT review', desc)

    def test_catalog_row_names_the_default_gate(self):
        # The README catalog shows the first sentence of the description.
        import catalog
        first = catalog.first_sentence(self.skill.frontmatter['description'])
        self.assertTrue(first.endswith(': it shows every draft and waits for "post all" by default.'), first)
        readme = (REPO / 'README.md').read_text(encoding='utf-8')
        self.assertIn('| `/monet:pr` | ' + first + ' |', readme)

    def test_step_11_reads_follow(self):
        step = self.step('Step 11: Follow the PR')
        self.assertIn('When Step 10 posted, read `${CLAUDE_SKILL_DIR}/reference/follow.md` and follow it.', step)
        self.assertIn('Without Node 22, say that the PR cannot be followed, and run '
                      '`<pr> set --dir <dir> --status done --reason "no node"`.', step)
        self.assertIn('`<clone>`', step)
        self.assertIn('TaskStop', self.skill.frontmatter['allowed-tools'])

    def test_held_points_are_kept(self):
        step = self.step('Step 8: Choose the event and build the payload')
        self.assertIn('Each time the payload is built, write each blocker or suggestion that is dropped as a repeat, '
                      'and each blocker that stays unverified, to `<dir>/held.json` with `python3` and '
                      '`json.dumps`.', step)
        self.assertIn('A nit is never written to the file.', step)
        for needle in (
            'A held point and an entry are the same point when they have the same `kind`, `path`, `line`, and '
            '`where` (the link of the thread that holds a repeat; empty for an unverified blocker).',
            'A write to `<dir>/held.json` never replaces the file: it adds each held point that is not the same '
            'point as an entry, whatever the status of the entries. A different point on the same path and line '
            'gets its own entry.',
            'The entry of a point that is posted as a comment leaves the file only after `<pr> post` exits 0 with '
            'that point in the payload (Step 10); until then the entry stays as it is.',
            'A comment of another point on the same path and line removes nothing. Every other entry stays as it is.',
            'Only the thread pass of a later round and a decision of the owner change the status of an entry '
            '(Step 11).',
            'The script reads it too: `<pr> ready` and `<pr> post` count each entry that is not `fixed` or '
            '`accepted` as a reason that holds approval.',
        ):
            with self.subTest(needle=needle):
                self.assertIn(needle, step)
        for gone in ('It removes the entry of a point that this build posts as a comment',
                     'that has no entry yet with the same path and line',
                     'Only a later round changes the status',
                     'until then it stays `open`'):
            with self.subTest(gone=gone):
                self.assertNotIn(gone, step)
        self.assertNotIn('replaces the entries of round', step)
        self.assertNotIn('is not added a second time', step)
        self.assertIn('"round": 1', step)
        self.assertNotIn('With no such point, write an empty list.', step)

    def test_step_11_checks_node_first(self):
        step = self.step('Step 11: Follow the PR')
        self.assertLess(step.index('Node 22'), step.index('reference/follow.md'))

    def test_sampled_note_in_every_body(self):
        step = self.step('Step 8: Choose the event and build the payload')
        self.assertIn('For a sampled diff, this body also says that the PR is too large to read whole, and it '
                      'suggests a split.', step)

    def test_script_and_dir_are_named_in_arguments(self):
        args = self.step('Arguments')
        self.assertIn('`<pr>` is `node "${CLAUDE_SKILL_DIR}/scripts/pr.mjs"`.', args)
        self.assertIn('`<dir>` is the output of `<pr> dir --url <pr-url> --data-dir ${user_config.data_dir}`.', args)

    def test_voice_loaded_by_skill_tool(self):
        self.assertEqual(self.skill.frontmatter['allowed-tools'], WRAPPER_TOOLS + ['Skill', 'TaskStop', 'SendMessage'])
        voice = section(self.skill.body, 'Voice')
        self.assertIn('Before drafting in Step 6, load `monet:voice` with the Skill tool, '
                      'with `--no-ste` in the Skill args', voice)
        # Voice loads before the Step 6 drafting, and nothing names voice by path.
        self.assertLess(self.skill.body.index('## Voice'), self.skill.body.index('## Step 6'))
        self.assertNotRegex(self.text, r'voice/SKILL\.md|skills/voice')

    def test_paints_by_name(self):
        step = self.step('Step 9: Report')
        self.assertIn('invoke `monet:paint`', step)
        self.assertIn('`<dir>/report/`', step)
        self.assertNotRegex(self.text, r'paint/SKILL\.md')
        self.assertNotRegex(self.text, r'(?m)^## Step 7: Visualize')

    def test_asks_no_setup_question(self):
        step = self.step('Step 2: Set the review configuration')
        self.assertNotIn('AskUserQuestion', step)
        self.assertIn('Without `--agents`, use 3.', step)
        diff = self.step('Step 4: Collect the diff and assign files to agents')
        self.assertIn('If `domain` is not set, derive it now from the languages and paths of the diff, '
                      'and say which one you chose.', diff)

    def test_permission_notice(self):
        step = self.step('Step 2: Set the review configuration')
        self.assertIn('Later rounds run with no one present, so allow these commands now, for example with '
                      '/permissions: the `gh api` writes to this PR, `claude --bg`, `claude agents`, and '
                      '`claude stop`.', step)
        self.assertIn('Do not wait for an answer.', step)

    def test_always_clones(self):
        step = self.step('Step 3: Clone the PR and open the state')
        self.assertIn("Always work in the keyed temp clone, also when the current dir is the PR's repo: "
                      "never run `gh pr checkout` in the user's working tree.", step)
        self.assertNotIn('CURRENT_REPO', self.text)
        self.assertIn('<pr> init --dir <dir> --url <pr-url> --skill-dir "${CLAUDE_SKILL_DIR}"', step)
        for flag in ('--confirm', '--html', '--domain', '--agents', '--model'):
            self.assertIn(flag, step)

    def test_state_is_marked_in_step_4(self):
        step = self.step('Step 4: Collect the diff and assign files to agents')
        self.assertIn('<pr> set --dir <dir> --sampled true', step)
        self.assertIn('<pr> set --dir <dir> --domain "<domain>"', step)

    def test_drafts_show_in_the_chat(self):
        step = self.step('Step 9: Report')
        self.assertIn('List every `draft_comment` in the chat, grouped by severity, each with its file and line.',
                      step)

        self.assertIn('complete text verbatim, including suggestion fences and bare permalinks', step)
        self.assertIn('before any post, even with `--html` or `--post`', step)

    def test_optional_outputs_do_not_give_ongoing_permission(self):
        args = self.step('Arguments')
        self.assertIn('Otherwise skip paint without asking.', args)
        self.assertIn('Accept only a standalone flag supplied by the user', args)
        resume = self.step('Resume')
        self.assertIn('Do not resume, rerun reviewers, or post.', resume)
        self.assertIn('a resume never inherits or accepts `--post`', resume)
        step = self.step('Step 8: Choose the event and build the payload')
        self.assertIn('cancel `--post` for the whole batch', step)
        post = self.step('Step 10: Post')
        self.assertIn('Immediately repeat both thread reads of Step 8.', post)
        self.assertIn('Never retry automatically.', post)
        self.assertIn('Do not enter Step 11.', post)

    def test_blocker_check(self):
        step = self.step('Step 7: Check each blocker')
        self.assertIn('For each blocker, dispatch one agent that gets only that finding and the code, '
                      'and that answers confirmed or refuted.', step)
        self.assertIn('A blocker with no verdict is tried once more. Then it is not posted: '
                      'list it for the owner as unverified.', step)
        self.assertRegex(step, r'refuted blocker is dropped')

    def test_event_table(self):
        step = self.step('Step 8: Choose the event and build the payload')
        rows = (r'\| No finding \| `APPROVE`, with the encouraging body \|',
                r'\| Nits only \| `APPROVE` that carries the nits, with the encouraging body \|',
                r'\| A blocker or a suggestion \| One `COMMENT` review with every comment \|',
                r'\| Any result, when approval is not allowed \| One `COMMENT` review, never `APPROVE` \|')
        for row in rows:
            with self.subTest(row=row):
                self.assertRegex(step, row)
        self.assertIn('<pr> ready --dir <dir>', step)
        self.assertIn('At most 15 comments', step)

    def test_dropped_findings_still_hold_approval(self):
        step = self.step('Step 8: Choose the event and build the payload')
        self.assertIn('The event counts every blocker and suggestion that the review found and that was not '
                      'refuted, also one that is not posted.', step)
        self.assertIn('A blocker or a suggestion that is dropped as a repeat, or that stays unverified, '
                      'still gives `COMMENT`, never `APPROVE`.', step)
        self.assertIn('A nit that is dropped as a repeat does not change the event.', step)
        self.assertIn('When a dropped repeat or an unverified blocker holds approval and no comment is left to post, '
                      'post one `COMMENT` review with an empty `comments` list.',
                      step)
        self.assertIn('say that the open point already stands on the PR and name where', step)
        self.assertIn('say in one sentence that one point is still being checked and that approval waits for it',
                      step)

    def test_refuted_findings_do_not_hold_approval(self):
        step = self.step('Step 8: Choose the event and build the payload')
        self.assertIn('A finding that Step 7 refuted, and a nit dropped as a repeat, leave the result as it is '
                      'without them: with nothing else, the result is "No finding", and the table decides.', step)
        self.assertNotIn('When the drops of Steps 7 and 8', step)

    def test_over_the_cap_applies_the_bound(self):
        step = self.step('Step 8: Choose the event and build the payload')
        self.assertIn('if it holds more than 15, apply the Step 6 bound first', step)

    def test_agent_routing_names_the_temp_clone(self):
        text = (REPO / 'agents' / 'monet.md').read_text(encoding='utf-8')
        block = text.split('5) PR review:', 1)[1].split('\n6) ', 1)[0]
        self.assertIn('the skill always works in a temp clone', block)
        self.assertNotIn('Checks out the PR locally', block)
        self.assertNotIn('clones the PR when needed', block)
        self.assertIn('After the post, it follows the PR', block)

    def test_body_rule(self):
        step = self.step('Step 8: Choose the event and build the payload')
        self.assertIn('The body is one or two sentences under the Voice rules. It names one specific thing '
                      'that the diff does well, and it is never a bare "lgtm".', step)
        self.assertRegex(step, r'too large to read whole')

    def test_payload_shape_matches_the_script(self):
        step = self.step('Step 8: Choose the event and build the payload')
        self.assertIn('`<dir>/payload.json`', step)
        self.assertIn('`python3` and `json.dumps`', step)
        for key in ('"review"', '"commit_id"', '"event"', '"comments"', '"meta"', '"severity"'):
            self.assertIn(key, step)
        for word in ('blocker', 'suggestion', 'nit'):
            self.assertIn(f'`{word}`', step)

    def test_post_goes_through_the_script(self):
        step = self.step('Step 10: Post')
        self.assertIn('<pr> post --dir <dir> --payload <dir>/payload.json', step)
        self.assertIn('With `--confirm`, post only after the user\'s reply is an explicit "post all", '
                      'and pass `--confirmed` only then.', step)
        for code in '45678':
            with self.subTest(code=code):
                self.assertRegex(step, r'\| ' + code + r' \|')
        self.assertIn('review the new commits first, anchor each comment again, and build the payload again',
                      step)
        self.assertRegex(step, r'(?i)posted')
        # The head moved: the new commits go through Steps 7 to 9 again, and --confirm asks again.
        self.assertIn('then run Steps 7 to 9 again on the result. Under `--confirm`, post only after a new '
                      '"post all".', step)
        # Round 1 removes the held entries of posted points only on exit 0, in both modes.
        self.assertIn('On exit 0, remove from `<dir>/held.json` the entries of the points that the payload posted, '
                      'by the rule of Step 8.', step)

    def test_constraints(self):
        body = self.step('Constraints')
        self.assertIn('Never post any way other than `<pr> post`.', body)
        self.assertIn('Never use `REQUEST_CHANGES`, never merge, never push to the PR branch, '
                      'and never resolve a thread.', body)
        for rule in ('test files', 'formatter', 'too large', "Don't invent issues"):
            self.assertIn(rule, body)

    def test_no_old_gate(self):
        self.assertNotRegex(self.text, r'[Nn]ever approve|Posts nothing until|NEVER post before')

    def test_user_config_fallbacks(self):
        self.assertEqual(skillkit.missing_fallbacks(self.skill.body), [])
        self.assertEqual(self.text.count('${user_config.data_dir}'), 1)

    def test_script_paths_resolve(self):
        refs = {path for var, path, _ in skillkit.path_refs(self.text) if var == 'CLAUDE_SKILL_DIR'}
        self.assertIn('scripts/pr.mjs', refs)
        self.assertIn('reference/relay.md', refs)
        for path in refs:
            self.assertTrue((SKILL / path).is_file(), path)
        roots = {path for var, path, _ in skillkit.path_refs(self.text) if var == 'CLAUDE_PLUGIN_ROOT'}
        self.assertEqual(roots, {'hooks/relay-ctl.mjs'})
        for path in roots:
            self.assertTrue((REPO / path).is_file(), path)

    def test_resume_section(self):
        body = self.skill.body
        self.assertLess(body.index('\n## Resume\n'), body.index('\n## Step 1: Parse PR input\n'))
        self.assertLess(body.index('\n## Preconditions\n'), body.index('\n## Resume\n'))
        resume = self.step('Resume')
        for needle in (
            '<pr> status --dir <dir>',
            'If `<pr> status` says that there is no state, or it prints `status done`, go to Step 1.',
            'If it fails in any other way, the state cannot be read: tell the owner its message, and that an '
            'instruction given with the URL was not stored, and stop.',
            '<pr> driver take --dir <dir>',
            'If the driver is another session that `claude agents --json` shows as running, stop, and tell the '
            'user its name.',
            '--steal <session>',
            '<pr> set --dir <dir> --skill-dir "${CLAUDE_SKILL_DIR}"',
            'Arm the relay as Step 3 does.',
            '`<dir>/handoff/`',
            'read `${CLAUDE_SKILL_DIR}/reference/follow.md`',
            'start at "When the watch exits" with one `<pr> watch --dir <dir> --once`',
            'The flags of the first run stay in force.',
            'If this session already follows another PR, refuse the new URL, and tell the user to start a new '
            'session for it.',
        ):
            with self.subTest(needle=needle):
                self.assertIn(needle, resume)
        # Resume decides on `<pr> status` alone, and never opens a state with init.
        self.assertNotIn('<pr> init', resume)
        order = ['<pr> status', '<pr> driver take', '--skill-dir', 'Arm the relay', '<dir>/handoff/',
                 '`head none`', 'reference/follow.md', '--once']
        places = [resume.index(word) for word in order]
        self.assertEqual(places, sorted(places))

    def test_resume_runs_round_1_when_nothing_was_posted(self):
        resume = self.step('Resume')
        for needle in (
            # The pinned sentence of the ruling.
            'If `<pr> status` printed `head none`, no review is recorded as posted: run Steps 2 to 11 for '
            'round 1, and do not follow the PR yet.',
            'In that run, Step 3 does not run `init` and does not arm the relay again: the state exists, and '
            'steps 1 and 3 above took the driver and armed the relay.',
            'Take the review configuration and the flags from `config` and `mode` of `<dir>/state.json`, not '
            'from this run.',
            'Step 10 runs as written: when an earlier run sent this review, `<pr> post` adopts it rather than '
            'send it again, so nothing posts twice, and under `--confirm` nothing posts before "post all".',
            'If `<pr> status` printed a commit after `head`, the review was posted:',
        ):
            with self.subTest(needle=needle):
                self.assertIn(needle, resume)
        # Both branches of step 5 fit the bullet that sends a live state to the steps below.
        self.assertIn('Otherwise the review is live. Resume it with the steps below. Start no fresh review from here, '
                      'and run Steps 2 to 11 only when step 5 says so.', resume)
        self.assertNotIn('run none of Steps 1 to 11', resume)
        self.assertNotIn('Never run Step 1', resume)
        # Only the branch with a posted review reads follow.md and watches.
        head_none = resume.index('`head none`')
        posted = resume.index('printed a commit after `head`')
        self.assertLess(head_none, posted)
        self.assertLess(posted, resume.index('reference/follow.md'))
        self.assertNotIn('--once', resume[head_none:posted])

    def test_resume_follows_means_sent_to_follow_md(self):
        # A session whose round 1 did not post does not follow the PR, so a second URL reaches round 1.
        resume = self.step('Resume')
        define = ('A session follows a PR when it was sent to `follow.md` for that PR, by Step 11 or by step 5 '
                  'below, until The end of `follow.md` ends the review.')
        self.assertIn(define, resume)
        self.assertIn('If it already follows this PR, say so, and start no new review and no second resume.', resume)
        self.assertLess(resume.index(define), resume.index('If this session already follows another PR'))

    def test_resume_refuses_a_second_review(self):
        # One review per session: the refusal rests on the review that the session holds, not only on follows.
        resume = self.step('Resume')
        hold = ('A session holds a review when it started or resumed that review in this session (Step 3, or '
                'step 1 below), until `<pr> status` of that review prints `status done`.')
        refuse = ('If this session holds a review of another PR, refuse the new URL in the same way, also when '
                  'round 1 of that review did not post, and also when this session handed it off and only '
                  'carries messages ("After the handoff" of `relay.md`).')
        same = 'If it already follows this PR, say so, and start no new review and no second resume.'
        for needle in (hold, refuse, same):
            with self.subTest(needle=needle):
                self.assertIn(needle, resume)
        self.assertLess(resume.index(hold), resume.index(refuse))
        self.assertLess(resume.index(refuse), resume.index(same))

    def test_resume_borrows_the_rules_of_step_1(self):
        resume = self.step('Resume')
        self.assertIn('Parse the PR URL and compute `<dir>` by the rules of Step 1, and ask for the URL as Step 1 '
                      'does when there is none. This does not start a fresh review.', resume)
        self.assertNotIn('as Step 1 says', resume)

    def test_resume_names_a_driver_with_no_name(self):
        resume = self.step('Resume')
        pinned = 'shows as running, stop, and tell the user its name.'
        self.assertIn(pinned + ' When that line gives no name, tell the user its id.', resume)

    def test_resume_moves_the_origin_to_the_owner(self):
        resume = self.step('Resume')
        for needle in (
            'In a session that the relay did not start (the owner gave the URL here), run '
            '`<pr> set --dir <dir> --skill-dir "${CLAUDE_SKILL_DIR}" --origin` instead, so that a later session '
            'that the relay starts reaches the owner here.',
            'A session that the relay started does not pass `--origin`, so `origin_session` stays the session of '
            'the owner.',
        ):
            with self.subTest(needle=needle):
                self.assertIn(needle, resume)
        self.assertLess(resume.index('--origin'), resume.index('Arm the relay'))

    def test_resume_round_1_reaches_the_owner_after_a_relay(self):
        resume = self.step('Resume')
        send = ('In a session that the relay started, also send the report of Step 9, with every draft, and each '
                'message of Step 10 to the owner (the wait for "post all", a blocked post, and the line with the '
                'review link) with SendMessage to the session in `origin_session` of the state.')
        back = 'The owner\'s "post all" then comes back through that session, as "After the handoff" of `relay.md` says.'
        for needle in (send, back):
            with self.subTest(needle=needle):
                self.assertIn(needle, resume)
        # It belongs to the branch with nothing posted.
        self.assertLess(resume.index('`head none`'), resume.index(send))
        self.assertLess(resume.index(back), resume.index('printed a commit after `head`'))

    def test_resume_catches_up_once(self):
        resume = self.step('Resume')
        catch_up = ('Otherwise, run "A later round" once as the catch-up, whatever the lines of that exit are, also '
                    'for `PENDING` and for an exit with no line.')
        for needle in (
            'start at "When the watch exits" with one `<pr> watch --dir <dir> --once`',
            'If `MERGED`, `CLOSED`, or `DEADLINE` is among them, it wins: go to The end.',
            'A non-zero exit is handled as "When the watch exits" says.',
            catch_up,
            'For this exit, the catch-up takes the place of the table of "When the watch exits".',
            'Step 8 of "A later round" starts the watch.',
        ):
            with self.subTest(needle=needle):
                self.assertIn(needle, resume)
        self.assertNotIn('counts for nothing', resume)
        order = ['--once', 'it wins: go to The end', 'A non-zero exit', catch_up, 'Step 8 of "A later round"']
        places = [resume.index(word) for word in order]
        self.assertEqual(places, sorted(places))

    def test_relay_ctl_verbs_are_real(self):
        from test_relay import relay_ctl_verbs
        used = set(re.findall(r'relay-ctl\.mjs"? ([a-z]+)', self.text))
        self.assertEqual(used, {'arm', 'disarm'})
        self.assertEqual(used - relay_ctl_verbs(), set())

    def test_resume_names_only_real_commands(self):
        source = (SKILL / 'scripts' / 'pr.mjs').read_text(encoding='utf-8')
        table = source.split('const FLAGS = {', 1)[1].split('\n};', 1)[0]
        flags = {}
        for verb, values, switches in re.findall(
                r"^\s*'?([a-z -]+?)'?: \{ values: \[([^\]]*)\], switches: \[([^\]]*)\] \},$", table, re.M):
            flags[verb] = set(re.findall(r"'([a-z-]+)'", values + switches))
        text = section(self.skill.body, 'Resume') + ' ' + self.step('Step 3: Clone the PR and open the state')
        used = re.findall(r'`(<pr> [^`]*)`', text)
        self.assertTrue(used)
        for span in used:
            words = span.split()[1:]
            verb = ' '.join(words[:2]) if words[0] in ('driver', 'thread') else words[0]
            with self.subTest(span=span):
                self.assertIn(verb, flags)
                self.assertEqual(set(re.findall(r'--([a-z-]+)', span)) - flags[verb], set())
        ctl = (REPO / 'hooks' / 'relay-ctl.mjs').read_text(encoding='utf-8')
        self.assertIn('relay-ctl.mjs arm --procedure <abs path>', ctl)

    def test_step_3_arms_the_relay(self):
        step = self.step('Step 3: Clone the PR and open the state')
        self.assertIn('cp "${CLAUDE_SKILL_DIR}/reference/relay.md" <dir>/relay.md', step)
        self.assertIn('node "${CLAUDE_PLUGIN_ROOT}/hooks/relay-ctl.mjs" arm --procedure <dir>/relay.md', step)
        self.assertIn('If arming fails, go on, and tell the owner that this review has no relay.', step)
        self.assertLess(step.index('<pr> init'), step.index('relay-ctl.mjs" arm'))

    def test_init_moves_only_a_done_state_aside(self):
        step = self.step('Step 3: Clone the PR and open the state')
        self.assertIn('`init` makes this session the driver of the review. It moves an earlier state dir of this '
                      'PR aside only when its status is `done`. For any other state it exits 4 with '
                      '`state exists: <status>`, since Resume handles a live state.', step)
        self.assertNotIn('it renames an earlier state dir of this PR aside', step)

    def paragraphs(self, heading):
        raw = self.skill.body.split(f'## {heading}\n', 1)[1].split('\n## ', 1)[0]
        return [' '.join(p.split()) for p in raw.split('\n\n') if p.strip()]

    def test_step_11_posted_nothing_keeps_the_relay(self):
        # The state is still live, and Step 10 can still post later in this session.
        paras = self.paragraphs('Step 11: Follow the PR')
        self.assertEqual(paras[0], 'When Step 10 posted nothing, there is nothing to follow.')
        self.assertNotIn('disarm', paras[0])

    def test_step_11_disarms_without_node_22(self):
        # The stop sets the status done, so it is an end: the disarm runs whether or not set failed.
        node = [p for p in self.paragraphs('Step 11: Follow the PR') if 'Without Node 22' in p]
        self.assertEqual(len(node), 1)
        node = node[0]
        for needle in (
            'Without Node 22, say that the PR cannot be followed, and run '
            '`<pr> set --dir <dir> --status done --reason "no node"`.',
            'If that `set` command fails, tell the owner its message.',
            'In both cases, the session follows nothing: run '
            '`node "${CLAUDE_PLUGIN_ROOT}/hooks/relay-ctl.mjs" disarm`, and stop.',
        ):
            with self.subTest(needle=needle):
                self.assertIn(needle, node)
        self.assertNotIn('If that command fails too', node)
        self.assertLess(node.index('`set` command fails'), node.index('disarm'))

    def test_step_3_names_the_clone_in_each_command(self):
        raw = self.skill.body.split('## Step 3: Clone the PR and open the state\n', 1)[1].split('\n## ', 1)[0]
        block = raw.split('```bash\n', 1)[1].split('```', 1)[0]
        self.assertIn('CLONE_DIR="${TMPDIR:-/tmp}/monet-pr/<owner>/<repo>/<number>"', block)
        self.assertEqual(block.splitlines()[-1], '(cd "$CLONE_DIR" && gh pr checkout <number> --force)')
        self.assertNotRegex(block, r'(?m)^cd ')
        step = self.step('Step 3: Clone the PR and open the state')
        self.assertIn('The cwd of one Bash call does not carry to the next one here, so each later command names the '
                      'clone (`git -C "$CLONE_DIR"`, or `cd "$CLONE_DIR" &&` in the same command, with `CLONE_DIR` '
                      'set again in that command or written out as its path), and each `gh pr` command passes '
                      '`--repo <owner>/<repo>`.', step)
        self.assertNotIn('monet-pr-<owner>-<repo>-<number>', self.text)

    def test_every_gh_pr_command_names_the_repo(self):
        spans = re.findall(r'gh pr (?:view|diff)[^`\n]*', self.text)
        self.assertGreaterEqual(len(spans), 3)
        for span in spans:
            with self.subTest(span=span):
                self.assertIn('--repo owner/repo', span)
        self.assertEqual(re.findall(r'gh pr checkout[^`\n)]*', self.text.split('## Step 3', 1)[1]),
                         ['gh pr checkout', 'gh pr checkout <number> --force'])

    def test_agents_get_the_path_of_the_clone(self):
        self.assertIn('Give each sub-agent the path of the clone of Step 3, and tell it to read the code there, by '
                      'that path.', self.step('Step 5: Spawn N parallel review sub-agents'))
        self.assertIn('Give it the path of the clone of Step 3, so that it reads the code there.',
                      self.step('Step 7: Check each blocker'))

    def test_decisions_are_stored_and_read(self):
        pointer = ('From here on, when the owner gives an instruction that steers this review, read the section '
                   'Decisions of the owner of `${CLAUDE_SKILL_DIR}/reference/follow.md`, and store it as that section '
                   'says before you act on it.')
        for heading in ('Step 9: Report', 'Step 10: Post'):
            with self.subTest(heading=heading):
                self.assertIn(pointer, self.step(heading))
        self.assertIn('Also read `decisions` of `<dir>/state.json`. When it holds an entry, read the section '
                      'Decisions of the owner of `${CLAUDE_SKILL_DIR}/reference/follow.md`: a decision that forbids '
                      'approval now holds it as a `hold:` does.',
                      self.step('Step 8: Choose the event and build the payload'))
        resume = self.step('Resume')
        read = ('With or without a handoff, also read `decisions` of `<dir>/state.json`: each entry is a decision of the owner that stays in '
                'force (section "Decisions of the owner" of `follow.md`).')
        self.assertIn(read, resume)
        self.assertLess(resume.index('`<dir>/handoff/`'), resume.index(read))
        self.assertLess(resume.index(read), resume.index('`head none`'))

    def test_an_early_instruction_is_stored_when_the_state_exists(self):
        step = self.step('Step 3: Clone the PR and open the state')
        early = ('An instruction that steers this review and that the owner gave with the URL, or before `init` '
                 'ran, is a decision: right after `init` exits 0, and before Step 4, store it as the section '
                 'Decisions of the owner of `${CLAUDE_SKILL_DIR}/reference/follow.md` says, the owner\'s whole '
                 'message byte for byte, with no `--thread`.')
        for needle in (
            early,
            'When `init` exits non-zero, store nothing.',
            'In a run that step 5 of Resume started, `init` does not run, and step 2 of Resume stored the '
            'instruction already.',
        ):
            with self.subTest(needle=needle):
                self.assertIn(needle, step)
        self.assertLess(step.index('<pr> init'), step.index(early))
        self.assertLess(step.index(early), step.index('relay-ctl.mjs" arm'))
        resume = self.step('Resume')
        stored = ('Then, when the owner gave an instruction that steers this review with the URL, or at any time '
                  'before this step ran, store it as the section Decisions of the owner of `follow.md` says, before '
                  'step 5 decides anything. This holds also when no review is recorded as posted, since Step 3 then '
                  'runs no `init`.')
        self.assertIn(stored, resume)
        self.assertLess(resume.index('--origin'), resume.index(stored))
        self.assertLess(resume.index(stored), resume.index('Arm the relay'))
        # A session that does not drive stores nothing, and each clause stands in its own step or paragraph.
        refused = ('A refused URL stores no instruction that came with it: tell the user that it was not stored, '
                   'and to give it with the URL in that new session.')
        self.assertIn(refused, resume)
        self.assertLess(resume.index('also when this session handed it off and only carries messages'),
                        resume.index(refused))
        self.assertLess(resume.index(refused), resume.index('Parse the PR URL'))
        stop = ('When this session stops in this step, it stores no instruction that came with the URL. When this '
                'session carries messages for this review ("After the handoff" of `relay.md`), it sends the '
                'instruction now, as that section says. Any other session tells the user that the instruction was '
                'not stored, and that it goes to the session that drives, or to the session that the owner started '
                'the review in, which forwards it.')
        self.assertIn(stop, resume)
        self.assertLess(resume.index('If that exits 4 too, stop'), resume.index(stop))
        self.assertLess(resume.index(stop), resume.index('2. Run `<pr> set --dir <dir> --skill-dir'))
        self.assertNotIn('when the relay started that session, to the session that the owner started', resume)

    def test_an_instruction_with_the_url_of_a_followed_pr(self):
        resume = self.step('Resume')
        same = 'If it already follows this PR, say so, and start no new review and no second resume.'
        needles = (
            same,
            'With no instruction beside the URL, change nothing.',
            'When an instruction came with the URL and `<pr> driver show --dir <dir>` names this session, this '
            'session drives the review: store the instruction and act on it as the section Decisions of the owner '
            'of `follow.md` says, also its rule to run a round.',
            'When this session handed the review off and only carries messages ("After the handoff" of '
            '`relay.md`), store nothing, and send the instruction word for word to the live session with '
            'SendMessage, as that section says: the live session stores it.',
        )
        for needle in needles:
            with self.subTest(needle=needle):
                self.assertIn(needle, resume)
        places = [resume.index(needle) for needle in needles]
        self.assertEqual(places, sorted(places))
        self.assertLess(resume.index('A refused URL stores no instruction'), resume.index(same))
        self.assertLess(places[-1], resume.index('Parse the PR URL'))
        self.assertNotIn('say so, and change nothing.', resume)

    def test_init_failure_and_later_instructions(self):
        step = self.step('Step 3: Clone the PR and open the state')
        for needle in (
            'If it exits non-zero, report its message, tell the owner that an instruction given with the URL was '
            'not stored and that the owner gives it again when the review starts, and stop.',
            'From then on, while this session drives the review, store each such instruction as that section says '
            'when the owner gives it, also while Steps 3 to 8 run.',
        ):
            with self.subTest(needle=needle):
                self.assertIn(needle, step)

    def test_round_1_reaches_the_owner(self):
        step = self.step('Step 10: Post')
        for needle in (
            'For an unverified blocker (Step 7), for drafts that wait for "post all" under `--confirm` (Step 9), and '
            'for a blocked post (exit 4, 5, or 7 of `<pr> post`, or a denied permission), read the section Reach the '
            'owner of `${CLAUDE_SKILL_DIR}/reference/follow.md` and do what it says: the status and the reason, the '
            'chat, and a push notification.',
            '`<pr> post` clears the status and the reason on exit 0, so set the `waiting-owner` of an unverified '
            'blocker after the post.',
            'Under `--confirm`, the reason while the drafts wait is `drafts wait for post all`.',
            'A blocked post wins over the other two: while it waits, its reason is `post blocked`.',
        ):
            with self.subTest(needle=needle):
                self.assertIn(needle, step)
        self.assertIn('list it for the owner as unverified. In follow mode, reach the owner for it as Step 10 says.',
                      self.step('Step 7: Check each blocker'))
        self.assertIn('Under `--confirm`, the drafts now wait: reach the owner as Step 10 says.',
                      self.step('Step 9: Report'))

    def test_round_1_on_a_closed_pr_ends_the_review(self):
        raw = self.skill.body.split('## Step 10: Post\n', 1)[1].split('\n## ', 1)[0]
        row = re.search(r'(?m)^\| 6 \|(.*)$', raw).group(1)
        self.assertIn('If the state is not `OPEN`, post nothing, run '
                      '`<pr> set --dir <dir> --status done --reason merged` for `MERGED`, or the same with '
                      '`--reason closed` for `CLOSED`, run `node "${CLAUDE_PLUGIN_ROOT}/hooks/relay-ctl.mjs" disarm`, tell the owner '
                      'in one line, and stop: there is nothing to follow.', row)

    def test_resume_shows_the_reason_of_a_live_driver(self):
        resume = self.step('Resume')
        self.assertIn('When that line gives no name, tell the user its id. Also show the user the `status` line that '
                      '`<pr> status` printed, which holds the reason, and say that an answer goes to that session.',
                      resume)

    def test_names_no_other_skill_md(self):
        self.assertEqual(skillkit.skill_md_refs(self.text, 'pr'), [])

    def test_generic_text(self):
        for path in sorted(SKILL.rglob('*')):
            if path.is_file() and '__pycache__' not in path.parts:
                for n, line in enumerate(path.read_text(encoding='utf-8').splitlines(), 1):
                    self.assertIsNone(PRIVATE.search(line), f'{path}:{n}')
        self.assertIn("posted under the user's name", self.text)


if __name__ == '__main__':
    unittest.main()
