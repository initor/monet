# Follow the PR

Step 11 of `SKILL.md` sends you here after Step 10 posted. This file follows the PR from the post to the end of the review. `<pr>` is the script and `<dir>` is the state dir, as the Arguments section of `SKILL.md` names them. `<clone>` is the keyed temp clone of Step 3, and `<number>` is the PR number. Each later round works in `<clone>`, and clones it again as Step 3 does when it is gone. It never runs `gh pr checkout` in the owner's working tree.

## Start the watch

Run `<pr> watch --dir <dir>` as a background command, and end the turn. Start no Monitor and no heartbeat: the session is told when the command exits. Run one watch at a time. When a watch still runs, do not start another one: "start the watch again" then means let it run.

## When the watch exits

The watch prints only when it exits: one line per event, and the first word of a line names the event. Read every line of the exit first. If `MERGED`, `CLOSED`, or `DEADLINE` is among them, it wins: go to The end, and run no later round. Otherwise all the lines of one exit make one later round.

| First word | Action |
|---|---|
| `HEAD` | A later round (the head changed). |
| `REPLY` | A later round (a reply by another user on one of the review's threads). |
| `RESOLVED` | A later round (a thread was resolved). |
| `REOPENED` | A later round (a thread was reopened). |
| `REVIEW_REQUESTED` | A later round (a review was requested again). |
| `DISMISSED` | A later round (the approval was dismissed). |
| `DRAFT` | A later round (the PR left or entered draft). |
| `MERGED` | The end, with `merged`. |
| `CLOSED` | The end, with `closed`. |
| `DEADLINE` | The end, with `expired`. Start no new watch: a later watch could print the same lines again. |
| `EXPIRED` | Start the watch again, and do nothing else. |
| `PENDING` | Start the watch again, and do nothing else. Only `--once` prints it. |

An exit with no line, or with a non-zero code, also starts a new watch, three times in a row at most. When the watch exits that way a fourth time in a row, start no new watch: Reach the owner. A restart after `EXPIRED` or `PENDING` does not count toward the three, and a watch that exits with an event line sets the count back to zero.

## A later round

Run these steps in order. Steps 5 and 6 of `SKILL.md` apply to new findings (the sub-agents, the comment format, and `voice`), and Step 7 applies to new blockers. `<round>` is the number of this round (the newest round in `<dir>/state.json` plus 1); a held entry keeps it as information only.

1. **The delta.** In `<clone>`, run `gh pr checkout <number> --force`, then `<pr> delta-base --dir <dir> --clone <clone>`. It prints a commit or `WHOLE`. The head of the round is `git -C <clone> rev-parse HEAD`.
   - For a commit, limit the delta to the PR, so that a merge of the base branch adds no line to it. `<files>` are the names that `gh pr diff <number> --name-only` prints, and the delta is `git -C <clone> diff <commit> HEAD -- <files>`. It is empty when the head did not change.
   - For `WHOLE` (a force-push removed the reviewed head, or nothing was reviewed yet), the delta is the whole diff, from `gh pr diff <number>`, and every rule below stays the same.
   - Count the lines of this limited delta for the agent count and for the sample limit. Keep a finding only when its line is also in the PR diff (`gh pr diff <number>`).
   - When the delta has more than 2000 lines, sample it as Step 4 does: run `<pr> set --dir <dir> --sampled true`, and pass `--delta-sampled` to `<pr> ready` and `<pr> post` in this round. A sampled delta is lasting: from then on the review does not approve, as after a sampled diff in round 1.
2. **The thread pass.** For each blocker thread and each suggestion thread of the state whose status is `open` or `pushed-back`, read the thread on GitHub (`gh api repos/<owner>/<repo>/pulls/<number>/comments --paginate`, the comments whose `in_reply_to_id` is the thread id) and the code on the new head. The verdict is `fixed` when the new code handles the point, checked on the new head, and `accepted` when the author gave a reason that holds. Otherwise the thread keeps its status, and a new reply of the author that disagrees goes to Pushback and escalation. For a blocker thread, a second agent checks a fixed or accepted verdict with only the thread and the code. If it disagrees or gives no verdict, the thread stays open. Record each verdict with `<pr> thread set`, with `--seen` set to the newest comment id of the thread. The full command is `<pr> thread set --dir <dir> --thread <id> --status <status> --seen <comment id>`; a thread that keeps its status gets the same status again. An `escalated` thread is not in this pass: it waits for the owner. For a `REPLY` line on a nit thread, or on a `fixed` or `accepted` thread, read the reply, and answer a direct question from the author as step 7 says.
3. **The held points.** The thread pass also covers each entry of `<dir>/held.json` whose status is `open`, with the verdict rules of a thread of its severity. Read a `repeat` entry on the new head and on the thread in `where`. For an `unverified` entry, run the blocker check of Step 7 again on the new head. Write the new status, `fixed` or `accepted`, back to the file with `python3` and `json.dumps`, and change no other entry. An `unverified` blocker that the check now confirms becomes a comment of this round's `COMMENT` review, and its entry leaves the file by the remove rule of step 4. One that the check refutes leaves the file in this pass. An open entry of `<dir>/held.json` holds approval: while one is open, post no `APPROVE`, also when `<pr> ready` prints `ready`.
4. **The delta pass.** Review the delta on the three dimensions of Step 5, with one agent per about 400 changed lines, at most the agent count (round up, and use one agent for a small delta). Skip this step when the delta is empty. Keep only blockers and suggestions on lines in the delta. After round 1, post no new nit, and no comment on a line outside the delta, unless it is a confirmed blocker. Each new blocker gets the blocker check of Step 7. Drop a draft that repeats a point already on the PR, as Step 8 does. Write each blocker or suggestion dropped as a repeat, and each new blocker that stays unverified, to `<dir>/held.json` as Step 8 says, with `"round": <round>`, and Reach the owner for an unverified blocker. A held point and an entry are the same point when they have the same `kind`, `path`, `line`, and `where` (the link of the thread that holds a repeat; empty for an unverified blocker). A write to `<dir>/held.json` never replaces the file: it adds each held point that is not the same point as an entry, whatever the status of the entries. A different point on the same path and line gets its own entry. The entry of a point that is posted as a comment leaves the file only after `<pr> post` exits 0 with that point in the payload; until then the entry stays as it is. A comment of another point on the same path and line removes nothing. Every other entry stays as it is.
5. **Decide.** Let `<n>` be the number of new blockers that the check did not refute (confirmed or unverified), with the held blockers that the check now confirms. Run `<pr> ready --dir <dir> --delta-blockers <n>`, with `--delta-sampled` for a sampled delta. When it prints `ready` and no entry of `<dir>/held.json` is open, the payload is an `APPROVE` with the encouraging body and the new suggestions, if any. The exception is After an approval: while the approval stands, a round with no new finding posts nothing. Otherwise approval does not hold: the payload is one `COMMENT` review with the new findings, and when there is no new finding, post no review. The body of a `COMMENT` review is one or two sentences under the Voice rules, and once the review is sampled it also says that the change is too large to read whole.
6. **Post.** In a later round, a point that is only held is not a new finding: a round whose only new points are held posts no review, as step 5 says. The empty `COMMENT` of Step 8 belongs to round 1 only. When a round ends with nothing to post, record its head with `<pr> set --dir <dir> --reviewed-head <head>`, so that the next delta starts there. When there is a review to post, build the payload as Step 8 says, with the head of this round as `commit_id`, add to `<dir>/held.json` by the rule of step 4, and run `<pr> post --dir <dir> --payload <dir>/payload.json --delta-blockers <n>`, with `--delta-sampled` for a sampled delta. When it exits 0, remove from `<dir>/held.json` the entries of the points that the payload posted, by the remove rule of step 4. Read the exit as the table of Step 10 says, with two changes. On exit 6 with the state `OPEN`, run the round again from step 1 on the new head. On exit 4, 5, or 7, Reach the owner. Under `--confirm`, With --confirm decides instead of this step.
7. **Replies.** Reply on a thread only for a pushback or to answer a direct question from the author. A fixed thread gets no reply. That means no thanks and no note that it is fixed; a direct question from the author on it still gets an answer. Write the text under the Voice rules to a file in `<dir>`, and run `<pr> reply --dir <dir> --thread <id> --body-file <file>`. Read its exit as the table of Step 10 says, and Reach the owner on exit 4, 5, or 7, except the pushback limit, which Pushback and escalation decides. A pushback follows Pushback and escalation.
8. **Close the round.** Tell the owner in one line what the round did, with the review link when it posted. A post sets the status to `watching` or `approved` and clears the reason, so while something still waits for the owner, set `waiting-owner` with its reason again. When the status is `waiting-owner` and nothing waits for the owner any more, run `<pr> set --dir <dir> --status watching`. Then start the watch again.

## Pushback and escalation

When the author gives a reason on a thread of status `open`, and the reason does not hold, push back. Reply once, with `<pr> reply --pushback`, and name the specific concern that remains. The full command is `<pr> reply --dir <dir> --thread <id> --body-file <file> --pushback`, and the script sets the thread to `pushed-back`. Exit 7 with `refused: pushback limit` means that the thread already has its pushback: escalate as the next paragraph says. It is not a blocked post. This holds also when an earlier run sent that pushback.

If the author disagrees again, run `<pr> thread set --status escalated`, post nothing more on that thread, and give the owner the thread link and both positions. The full command is `<pr> thread set --dir <dir> --thread <id> --status escalated --seen <comment id>`, and the thread link is `<pr-url>#discussion_r<id>`. Then Reach the owner. An escalated thread holds approval.

The owner then says accept, hold, or the words to post. The owner's answer goes to `<pr> decide`, word for word, before it is acted on: write the answer to a file in `<dir>` byte for byte, and run `<pr> decide --dir <dir> --text-file <file> --thread <id>`. Then:

- **Accept**: run `<pr> thread set --dir <dir> --thread <id> --status accepted`, then run steps 5 to 8 of A later round on the current head, so that the review approves when nothing else holds approval.
- **Hold**: the thread stays `escalated`, and it holds approval until the owner says otherwise. Post nothing.
- **Words to post**: post the owner's words byte for byte with `<pr> reply --dir <dir> --thread <id> --body-file <file>`, with no `--pushback`. Then run `<pr> thread set --dir <dir> --thread <id> --status pushed-back`, so that a new disagreement escalates again.

When nothing else waits for the owner, run `<pr> set --dir <dir> --status watching`, and keep the watch running.

## After an approval

The watch goes on. It ends only when the PR is merged or closed, or when the deadline passes. The approval stands when the newest round in `<dir>/state.json` with a `review_id` has the event `APPROVE`, and no `DISMISSED` line in `<dir>/events.log` names that review id. New commits get a delta pass. Step 5 of A later round then decides, as in any round. An `APPROVE` is posted only when `<pr> ready` prints `ready` and no entry of `<dir>/held.json` is open; when it prints `hold:`, the rule of step 5 decides. If they are clean and the approval stands, post nothing. A new suggestion goes in an `APPROVE` that carries it under that rule, else in a `COMMENT` review. After `DISMISSED`, when they are clean, approve again. A confirmed blocker gets a `COMMENT` review.

## With --confirm

When `<pr> status` prints `mode confirm=true`, nothing reaches GitHub before the owner says "post all", in each later round too. The blocker check and the identity check still run. A later round builds the payload and the replies, but sends nothing: not the review of step 6, not a reply of step 7, not a pushback, and not the owner's words on an escalated thread. Show the drafts in the chat as Step 9 does, run `<pr> set --dir <dir> --status waiting-owner --reason "drafts wait for post all"`, start the watch again, and end the turn. When the watch exits before "post all", run a later round on the new events and fold its results into the pending drafts: rebuild the payload on the newest head, and show the drafts again. Pass `--confirmed` only after "post all", to `<pr> post` and to each `<pr> reply`. Anything else posts nothing. A request to drop some drafts means building the payload again, showing it, and waiting for "post all". When a round ends with nothing to post and no draft waits for "post all", record its head with `<pr> set --dir <dir> --reviewed-head <head>`. After "post all", when `<pr> post` exits 0, remove from `<dir>/held.json` the entries of the points that the payload posted, by the remove rule of step 4 of A later round. On exit 6 after "post all", run the round again and wait for a new "post all". On exit 4, 5, or 7 after "post all", Reach the owner.

## Reach the owner

Do all of these: set the status and the reason in the state, write the message in the chat, and send a push notification when that tool is available. Set the status with `<pr> set --dir <dir> --status waiting-owner --reason "<reason>"`, except for The end. In a session that the relay started, also send the message with SendMessage to the session in `origin_session` of the state. That is the session that the owner started, and it shows the message to the owner.

| Case | Reason | Message | The watch |
|---|---|---|---|
| An escalated thread | `thread <id> escalated` | The thread link and both positions. | Goes on. |
| An unverified blocker | `unverified blocker` | Where the blocker is, that the check gave no verdict, and that approval waits for it. | Goes on. |
| Drafts that wait | `drafts wait for post all` | The drafts, as With --confirm says. | Goes on. |
| A blocked post: exit 4, 5, or 7 of `<pr> post` or `<pr> reply` (not the pushback limit, which escalates), or a denied permission | `post blocked` | The command, the exit code, and the message it printed. | Not started again until the owner answers. |
| The watch failed three times in a row | `watch failed` | The exit code and the message of the last watch. | Not started again until the owner answers. |
| The end | (as The end says) | One line. | Stopped. |

## The end

Run `<pr> set --dir <dir> --status done --reason <merged|closed|expired>`, with the reason that the watch line gave, stop the watch if one runs (with TaskStop), run `node <plugin_root>/hooks/relay-ctl.mjs disarm`, and tell the owner in one line, with a push notification when that tool is available. Start no new watch. `<skill_dir>` is the `skill_dir` value of `<dir>/state.json`, and `<plugin_root>` is two folders above `<skill_dir>`.
