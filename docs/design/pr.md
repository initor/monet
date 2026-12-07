# Design: pr 0.8.0, a review that follows the PR to approval

Date: 2026-12-05. Status: approved by the owner on 2026-12-05. Section 3 cites monet 0.7.1 at 9978545, with the hook rows checked again on `main` at c1636c7.

## 1. Intent

The owner used `/monet:pr` for about half a year. Three things no longer fit how the owner works.

- **The HTML report is made each time.** Most reviews do not need it. The owner wants it only on request.
- **A review is one round.** After the post, the owner reads each reply, checks each fix, and approves by hand. The owner wants the skill to do that: "once we reviewed a PR, we should always post to the PR even if there's no comment", approve when nothing is open, and "keep watching the PR" until it is ready to approve.
- **A review can last days.** One session cannot hold it, so the owner hands off by hand. The owner wants the relay hook on for each review.

## 2. Goals, non-goals, and anti-goals

Goals:

1. No HTML report by default. `--html` makes one.
2. After round 1 the skill always posts, with no question to the owner. It approves with a short encouraging line when nothing holds approval. It posts one `COMMENT` review when something does.
3. `--confirm` puts the gate back: in each round, nothing reaches GitHub before the owner says "post all".
4. After the post, the skill watches the PR. When the author replies or pushes, it evaluates again, and it approves when the PR is ready.
5. A review outlives its session. The state is on disk, and `/monet:pr <url>` in any new session resumes it.
6. Each review session has the relay armed from its first step, in any folder, with no change to a project's relay config.

Non-goals:

- `REQUEST_CHANGES`, a merge, a push to the PR branch, or the resolution of a thread.
- A watch with no live session (no daemon, no cloud schedule). When the session dies, the owner runs the command again.
- More than one PR in one session.
- A move of gang or source to the per-session relay config.

Anti-goals, which are failures even when the code works:

- An approval of a diff that was not read whole.
- Two sessions that post for one PR, or one review or reply that is posted twice.
- More than one pushback on a thread. The skill never argues under the owner's name.
- After round 1: a new nit, or a new comment on a line that did not change since the last reviewed head (a confirmed blocker is the only exception).
- In the default mode, a question to the owner that a default can answer.
- An empty or failed fetch that is read as "nothing is open".
- A write to `<project>/.claude/handoff-relay.json`.

## 3. Facts from 0.7.1

| Area | Fact |
|---|---|
| Flow | `skills/pr/SKILL.md` has 9 steps: parse, configure, checkout, diff, fan-out review, format, paint, summary, post. |
| Gate | Step 8 posts nothing before an explicit "post all". Step 9 posts one `COMMENT` review. "Never approve" is stated in the Overview, Common mistakes, Step 9, and Constraints, and in `agents/monet.md` line 82. The description says "Posts nothing until the user says 'post all'". |
| Invocation | The skill has no `disable-model-invocation`, so the model and the monet agent can start it from a phrase such as "check PR" (`agents/monet.md` line 79). This stays (5.1). |
| Checkout | When the cwd is already the PR's repo, Step 3 skips the clone and runs `gh pr checkout` in that working tree. |
| HTML | Step 7 always invokes `monet:paint`. Step 9 writes its payload to `$OUT`, the directory that Step 7 makes. |
| Questions | Step 2 asks for the domain and the agent count when the flags are absent. |
| Size | Step 4 samples a diff above 2000 lines. |
| Tests | `skills/pr/tests/test_port.py` pins the `argument-hint`, the `allowed-tools` list, and the heading `Step 7: Visualize with monet:paint`. It also fails on any `CLAUDE_SKILL_DIR` and on any `${user_config` in `SKILL.md`. `tools/tests/test_doc_architecture.py` pins the sentences of `docs/architecture.md` that say that pr calls `monet:paint` and writes under `.planning/`. |
| Hook | `hooks/handoff-relay.js` acts only when `<project>/.claude/handoff-relay.json` exists, where the project is `CLAUDE_PROJECT_DIR`, else the cwd. That file names one `procedure`. Defaults: 80 percent of 334,000 tokens (1,000,000 before #187). Since #188 the hook also warns once when Claude Code compacts the session by itself below the threshold, and the warning names the config file. |
| Hook state | `<state dir>/monet-relay-<session_id>.json`, state dir `CLAUDE_RELAY_STATE_DIR`, else `/tmp`. The hook replaces the file on each call, and `"muted": true` silences it. |
| Relay users | gang and source each write the project file and ship their own `reference/relay.md`. `skills/gang/scripts/relay.mjs` has `words`, `prompt`, and `mute`. `prompt` and `words` are specific to gang: `words` skips only a kickoff that starts with gang's marker. The file exports nothing and runs its main at load. source has its own parser in Go, and its `context` command reads the context percent from the transcript with no hook. |
| Watch precedent | The gang coordinator runs a watch command under the Monitor tool, whose deadline is capped at 30 minutes. It arms the Monitor again at each deadline and keeps a 45 minute ScheduleWakeup heartbeat. So a quiet run still costs a turn about each 30 minutes. |
| Permissions | A relay runs `claude --bg` and `claude agents` with no one present, and auto mode can block them. Gang asks the owner at launch to allow them (`skills/gang/reference/coordinator.md` step 14). |
| Routing | `agents/monet.md` line 23 says that pr "posts only on 'post all'". |

## 4. Approaches

**The gate.** Three ways were on the table.

- A. Fully automatic: post and approve with no confirmation in any round.
- B. One confirmation in round 1, automatic after that.
- C. A confirmation for each post.

The owner picked A as the default, with a flag that requires the owner's go. This design names the flag `--confirm` and gives it the meaning of C, so the skill has two clean modes and no hybrid. "Approval" is not in the flag name, because the skill now also approves PRs and the word would mean two things.

**How the relay is armed.**

- Write the project file. Rejected: the file holds one procedure per project, and 11 of the owner's projects already point it at a gang run. A pr session there would overwrite the gang entry, or would be told to follow the gang procedure.
- A per-session config in the hook's state dir. Picked: it works in any folder and touches no project.
- No hook: the skill reads its own context from the transcript at the start of each round, as source's `context` command does. Rejected as the only trigger: it sees nothing while a round with many agents runs, and the owner asked for the hook.

**How the watch runs.**

- The model polls with ScheduleWakeup or `/loop`. Rejected: each wake costs a turn and context even when nothing changed.
- The gang pattern: a script under the Monitor tool, armed again each 30 minutes, with a 45 minute heartbeat. Rejected: a quiet PR over 7 days costs about 560 turns.
- One background command that stays silent and exits only on a settled event. Picked: a quiet PR costs no turn (5.4).

## 5. Design

### 5.1 Command

```
/monet:pr <pr-url> [--html] [--confirm] [--domain <expertise>] [--agents <N>] [--model <model>]
```

- The model may start the skill, as today, and such a start runs in the default mode with no `--confirm`. The owner decided this on 2026-12-05. So the description and the pr rows of `agents/monet.md` say plainly that the skill posts, and can approve, with no confirmation.
- `--html`: also make the report with `monet:paint`, for round 1 only. The post does not wait for it.
- `--confirm`: see 5.6.
- No questions. Without `--domain`, the skill derives the domain from the languages and paths of the diff, and says which it chose. Without `--agents`, it uses 3.
- The same command on a PR with saved state resumes that review (5.7). The flags of the first run stay in force.
- One review per session. A second PR URL in a session that follows a PR is refused, with the hint to start a new session.

### 5.2 State on disk

The state dir is `${user_config.data_dir}/pr/<owner>/<repo>/<number>/`, with the standard fallback sentence. The owner, the repo, and the number are three folders, so that two PRs never share one. It holds:

- `state.json`: the PR (owner, repo, number, author), `me` (the login from `gh api user`), the mode and flags, the driver (`session`, `name`, `at`, or null), the session that the owner started (`origin_session`), a status (`reviewing`, `watching`, `waiting-owner`, `approved`, `done`), the last reviewed head, whether the diff was sampled, the deadline, the rounds (head, review id, event, time), and the threads. A thread has the id of its root comment, path, line, severity, a status (`open`, `fixed`, `accepted`, `pushed-back`, `escalated`), the last reply seen, and the pushback count.
- `round-<n>.json`: the payload of each review posted, and `round-<n>.review.json`: the review that the round sends to GitHub.
- `payload.json`: the payload that the skill builds for the next post.
- `held.json`: the points that hold approval and are not posted (a repeat of a point that the PR already holds, or an unverified blocker).
- `watch.json`: the baseline and the pending event lines of the watch.
- the reply files: the text that each reply sends, and whether it was a pushback.
- `events.log`: each event line that the watch printed.
- the decisions of the owner, each stored in `state.json` in the owner's own words at the moment it is made (for example, a ruling on an escalated thread, or "do not approve before Friday"). The session that drives stores an instruction given with the command as soon as it drives the review and the state exists. A message that says only "post all" is not a decision. The decisions are read at a resume and before each approval, and a decision that forbids approval holds it.
- `handoff/` and `relay.md` for the relay.

Each write of a JSON state file by the script is a rename of a temp file. `events.log` is appended. The skill writes `held.json` and `payload.json` itself, and a `held.json` that cannot be read holds approval.

**The checkout.** Every round works in the keyed temp clone of Step 3, and clones again when it is gone. The skill never runs `gh pr checkout` in the owner's working tree, also when the cwd is the PR's repo. A session that watches for days must not switch branches in a checkout that the owner uses.

### 5.3 Round 1

Steps 1 to 6 stay, without the questions and with the checkout rule of 5.2.

**Permission notice.** Before the review starts, while the owner is still present, the skill names the commands that later rounds run with no one present: the `gh api` writes to this PR, `claude --bg`, `claude agents`, and `claude stop`. It tells the owner to allow them (for example with `/permissions`), as gang does at launch. It does not wait for an answer. If a later post or the relay is blocked, the session sets `waiting-owner` and reaches the owner as 5.9 says.

Two additions before the post:

1. **Blocker check.** A second agent gets each blocker and the code, and no other finding. A refuted blocker is dropped. A blocker with no verdict is tried once more, and then it is not posted: it goes to the owner in the chat as "unverified". This check takes the place of the owner's read in the default mode.
2. **Identity check.** Before each post in any round, `gh api user --jq .login` must equal `me` in the state. If not, post nothing and tell the owner.

The re-checks of today's Step 9 stay, with new outcomes in the default mode. If the head moved, review the new commits first and anchor again, rather than stop. If a draft repeats a point that the thread already holds, drop the draft and say so in the chat.

What the skill posts:

| Round 1 result | Post |
|---|---|
| No finding | `APPROVE`, with the encouraging body |
| Nits only | `APPROVE` that carries the nits, with the encouraging body |
| A blocker or a suggestion | One `COMMENT` review with every comment |
| Any result, when approval is not allowed (below) | One `COMMENT` review, never `APPROVE` |

A blocker or a suggestion that is not posted because the PR already holds it, and an unverified blocker, still give `COMMENT`, never `APPROVE`.

Approval is not allowed when the diff was sampled, when the PR is a draft, or when the PR author is `me`. For a sampled diff, the review body says that the PR is too large to read whole and suggests a split, as the Constraints say today. A draft can be approved in a later round, once it is marked ready.

The encouraging body is one or two sentences under the Voice rules. It names one specific thing that the diff does well, never a bare "lgtm".

After the post, the skill writes the state, tells the owner in one line with the review link, and starts the watch.

### 5.4 Watch

A script in `skills/pr/scripts/` polls the PR and stays silent while nothing changes. It runs as one background command of the session, which wakes the session only when the command exits. The script exits when an event has settled (below) or the review ends, and it prints the events then. So a quiet PR costs no turn.

The script keeps its baseline and its quiet timer in the state dir, so a restart loses nothing. It polls each 2 minutes on the first day and each 10 minutes after that. If the harness limits the life of a background command, the script exits with an "expired" line before the limit, and the session starts it again: that restart is then the only idle cost. The builder measures this limit first, before the rest of PR 4. There is no heartbeat: the session is always told when the command exits, and a session that dies is covered by resume (5.7).

Events:

- the head changed;
- a reply by another user on one of my threads;
- one of my threads was resolved or reopened;
- a review from me was requested again;
- my approval was dismissed;
- the PR left or entered draft;
- the PR was merged or closed.

Rules:

- A fetch that fails or returns no data prints nothing and is tried again at the next poll. Only a fetch that returned the PR itself can report a change.
- An event has settled when the PR was quiet for 10 minutes after it, so a burst of pushes and replies is one round. A new review request skips the wait.
- Merged or closed ends the review (`done`). So does a deadline of 7 days after the last event. At the end, the session disarms the relay and tells the owner.

### 5.5 A later round

When the events settle:

1. Check out the new head. The delta is the diff from the last reviewed head. After a force-push that removed that head, the delta is the whole diff. A delta of more than 2000 lines is sampled, and from then on the review does not approve.
2. **Thread pass.** For each open thread: `fixed` when the new code handles it, checked on the new head; `accepted` when the author gave a reason that holds; otherwise it stays open. For a blocker thread, a second agent checks a `fixed` or `accepted` verdict with only the thread and the code. If it disagrees or gives no verdict, the thread stays open. A wrong "fixed" on a blocker leads to a wrong approval, which is worse than a wrong comment.
3. **Delta pass.** Review the delta on the same three dimensions, with one agent per about 400 changed lines, at most the agent count. Keep only blockers and suggestions on lines in the delta. A new blocker gets the blocker check of 5.3.
4. Decide and post (below). Update the state. Tell the owner in one line.

The skill approves when all of these hold:

- each blocker thread and each suggestion thread is `fixed` or `accepted`;
- the delta has no confirmed blocker;
- the delta was read whole, the PR is open and not a draft, and its author is not `me`;
- no thread is `escalated`.

Nits never hold approval. A new suggestion on the delta does not hold approval either: it rides in the `APPROVE` review as a comment, so the review converges. CI status is not a condition.

When approval does not hold, the skill posts what is new: one `COMMENT` review with the new findings, if any, and a reply on a thread only for a pushback or to answer a direct question from the author. A fixed thread gets no reply.

**Pushback.** When the author's reason does not hold, the skill replies once on that thread with the specific concern that remains. If the author disagrees again, the thread becomes `escalated`: the skill posts nothing more there, and gives the owner the thread link and both positions. The owner then says accept, hold, or the words to post. After the owner accepts an escalated thread, a whole later round runs before any approval.

**After approval.** The watch goes on until the PR is merged or closed, or the deadline passes. New commits get a delta pass. If they are clean and the approval still stands, the skill posts nothing. If the approval was dismissed and they are clean, it approves again. A confirmed blocker gets a `COMMENT` review.

### 5.6 `--confirm`

Nothing reaches GitHub before the owner says "post all", in round 1 and in each later round.

- Round 1 is today's Step 8: the drafts and the planned event (approve or comment) are shown in the chat, and the owner can edit or drop comments first.
- In a later round, the session prepares the replies and the review, shows them, sets the status to `waiting-owner`, and waits. The watch keeps running, and newer events fold into the pending drafts.
- The blocker check and the identity check still run.

### 5.7 Resume and the driver

`state.json` names the driver, the one session that may post for this PR. Each post checks first that this session is the driver.

`/monet:pr <url>` with saved state:

- status `done`: start a fresh review, and keep the old state dir under a dated name;
- the driver is a live session other than this one (`claude agents --json`): refuse, and name it;
- otherwise: take the driver, arm the relay, read the state and the newest handoff, catch up on what GitHub shows since the last event, and start the watch.

"Catch up" is one later round after one `watch --once`. A state with no review recorded as posted runs round 1 again, and the post adopts a review that an earlier run sent.

**No double post.** A round records its payload before the post and the review id after it. On resume, a round with a payload and no id first looks on GitHub for a review by `me` at that commit, submitted after the round began, and adopts its id rather than post again. Replies use the same rule.

### 5.8 Relay

**Hook.** `hooks/handoff-relay.js` reads a per-session config first: `<state dir>/monet-relay-<session_id>.config.json`, with the keys of the project file and an absolute `procedure`. When it exists, it wins, and the hook needs no project file and no project dir. When it does not, the hook works as today. The notice says "for this session" in that case. A small control script beside the hook writes and removes this file (`arm`, `disarm`).

**The pr skill.** On a fresh start and on a resume, the skill copies `${CLAUDE_SKILL_DIR}/reference/relay.md` to the state dir and arms the relay with that copy, at the hook's default threshold and window (80 percent of 334,000 tokens). If arming fails, the review goes on and the owner is told that it has no relay.

**The procedure**, in the shape of gang's:

1. Finish the step in progress. A round in flight completes, with its post.
2. Stop the watch command.
3. Write a short handoff: Done, Next, open escalations. The decisions of the owner are in `state.json` already (5.2), so the relay copies no transcript.
4. Set the driver to null.
5. Start the new background session with a kickoff that tells it to invoke `monet:pr` with the same URL and to read the handoff first. The command carries the model, the effort, the permission mode, and the respawn flags, as gang's does.
6. Wait until the state names another driver: every 30 seconds, 10 minutes at most.
7. On failure: take the driver back, stop the stray session if one started, mute the hook, start the watch again, keep working, and tell the owner. Do not try again in this session.
8. On success: mute the hook, and tell the owner the name and id of the new session. From then on, this session only carries messages between the owner and the live session, as gang's does.

### 5.9 Reaching the owner

The session must reach the owner for an escalated thread, an unverified blocker, drafts that wait under `--confirm`, a blocked post, and the end of the review. After a relay, the live session runs in the background, and the owner may not look at it. So each of these does three things:

1. It sets `waiting-owner` (or `done`) in the state, with the reason, so `/monet:pr <url>` in any session shows it.
2. It writes the message in its own chat, and after a relay it also sends it to the session that the owner started, which shows it to the owner (5.8 step 8).
3. It sends a push notification when the harness has that tool. When it does not, steps 1 and 2 are the channel.

`origin_session` is the session that the owner started. `set --origin` sets it when the owner resumes a review in a session. Round 1 and a failed relay reach the owner the same way.

### 5.10 Files

- `skills/pr/SKILL.md`: the command, round 1, the post, and the start of the watch. Its frontmatter, Overview, Common mistakes, Step 3, and Constraints change to match.
- `skills/pr/reference/follow.md`: the watch, a later round, `--confirm` in a later round, resume. A resumed session reads this file and not the round 1 steps, except when no review is recorded as posted: then it runs round 1 again (5.7).
- `skills/pr/reference/relay.md`: the procedure of 5.8.
- `skills/pr/scripts/`: the watch, the state and driver commands, and the kickoff command. Node 22, with `gh`.
- `skills/pr/tests/test_port.py`: the pins of section 3 change with the text.
- `hooks/handoff-relay.js`, its control script, and `tools/tests/test_handoff_relay.py`.
- `docs/architecture.md`: the hook section, the sentence that says pr calls `monet:paint`, the sentence on `.planning/`, and the data dir listing, with `tools/tests/test_doc_architecture.py`.
- `agents/monet.md` (lines 23, 79, and 82), the README catalog, `CHANGELOG.md`.

Node 22 becomes a precondition for the watch. Without it, the skill posts round 1, says that it cannot follow the PR, and stops.

## 6. Delivery

One change per PR, each from a fresh `main`, each with tests and a green `make check`, and a `CHANGELOG.md` line when users see the change.

1. `feat(pr)`: `--html`, and no questions.
2. `feat(hooks)`: the per-session relay config.
3. `feat(pr)`: post with no confirmation, approve, `--confirm`, the blocker check, the state dir.
4. `feat(pr)`: the watch and the later rounds.
5. `feat(pr)`: resume, the driver, and the relay.
6. Release 0.8.0.

PR 5 needs PRs 2 and 4. PR 4 needs PR 3.

**Live test (open, see section 9).** A fake `gh` in the unit tests cannot show that an approval, a reply, the watch, and a relay work on GitHub. Before the release, PRs 3 to 5 each run once on a scratch PR that the owner names, never on a real PR. An approval needs a PR whose author is not the owner's account.

## 7. Left to the builder

- The names of the scripts, their verbs, the event lines, and the JSON fields.
- How the kickoff command of pr shares code with gang's `prompt` (the respawn flags, the model alias, the permission mode). A module that both import is the likely shape. Two limits: the behavior of gang's CLI and its tests do not change, and pr gets no transcript parser of its own.
- How the domain is derived from the diff.
- How the tests fake `gh`.

## 8. Risks

| Risk | Answer |
|---|---|
| An automatic approval merges a PR on a repo with auto-merge | Approval needs a whole read, a non-draft PR, no open blocker or suggestion thread, and no escalation. `--confirm` exists for the repos where the owner wants the last word. |
| A false blocker is posted under the owner's name | The blocker check. No verdict means no post. |
| The session dies while it watches | The state is on disk, and the command resumes. The relay covers a full context only. |
| The relay window does not fit the session | The hook default is 334,000 tokens, below the point where Claude Code compacts by itself, and the hook warns when a compaction comes below the threshold. For a session config, that warning names the session config file. The control script takes a window value, and pr passes none. |
| `gh` acts as another account | The identity check before each post. |
| A blocker is marked fixed when it is not, and the PR is approved | The second check on each blocker thread verdict (5.5). |
| Auto mode blocks a post or the relay with no one present | The permission notice in round 1. A blocked action sets `waiting-owner` and reaches the owner (5.9). |
| The owner never sees an escalation from a background session | The three channels of 5.9. |
| The harness ends a long background command | The builder measures the limit first. The script exits before it and is started again (5.4). |

## 9. Open with the owner

1. **The scratch PR** for the live test of section 6: which repo, and a PR from an account other than the owner's. The answer is needed before PR 3 merges, not before the plan.

## 10. Calls made in this design, for the owner to check

1. `--confirm` gates every round, not only round 1.
2. A review with nits only is an `APPROVE` that carries the nits.
3. No question about the domain or the agent count.
4. One pushback per thread, then the thread goes to the owner.
5. After round 1, no new nit, and a new suggestion does not hold approval.
6. No automatic approval for a sampled diff, a draft, or the owner's own PR.
7. CI status is not a condition for approval.
8. The watch ends 7 days after the last event, and it goes on after an approval, to approve again when a push dismissed it.
9. One PR per session.
10. Every round uses the temp clone, never the owner's working tree.
11. The watch is one silent background command, not the Monitor pattern of gang.
12. The relay copies no transcript. Each decision of the owner is stored when it is made.
