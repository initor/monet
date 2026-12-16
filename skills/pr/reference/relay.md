# Relay

Read this file when the handoff relay hook says that this session's context is at the relay threshold. The hook names the copy of this file that `SKILL.md` makes in the state dir of the review. `<dir>` is the folder that holds this copy. `<skill_dir>` is the `skill_dir` value of `<dir>/state.json`, `<pr>` is `node <skill_dir>/scripts/pr.mjs`, and `<plugin_root>` is two folders above `<skill_dir>`. `<file>` is the handoff file of step 3.

The relay moves this review to a new background session. That session invokes `monet:pr` with the same URL, takes the driver, and resumes the review from the state. The owner pastes no prompt.

Check two things before you hand off. If `<pr> status --dir <dir>` prints `status done`, the review has ended: run `node <plugin_root>/hooks/relay-ctl.mjs disarm`, tell the owner that the context is high, and hand nothing off. Then run `<pr> driver show --dir <dir>`. It prints `driver <session> <name>`, or `driver none`. The id of this session is the output of `echo "$CLAUDE_CODE_SESSION_ID"`. If `<pr> driver show` does not name this session, follow "After the handoff" only. Otherwise follow "Hand off". If `<pr> status` or `<pr> driver show` fails, tell the owner its message, and hand nothing off. A reminder notice that comes while this session is in these steps changes nothing: go on from where you are.

## Hand off

1. Finish the step in progress. A round in flight completes, with its post. Start no new work.
2. Stop the watch command with TaskStop. Start no new watch.
3. Write the handoff to `<dir>/handoff/<stamp>.md`, where `<stamp>` is the output of `date -u +%Y%m%dT%H%M%SZ`. Give it the sections Done, Next, and Open escalations. Under Next, list each event line of the last watch exit that no round handled yet, and the drafts that wait for "post all". Copy no transcript: the decisions of the owner are in `<dir>/state.json` already.
4. Release the driver with `<pr> driver release --dir <dir>`. If it exits 4, another session drives: tell the owner, and follow "After the handoff" only.
5. Run `<pr> kickoff --dir <dir> --handoff <file>`. Exit 2 with "no permission mode" means that it found no mode for this session: run it again with `--mode <mode>`, the mode that this session runs in. It prints a command. Run that command. Note the session id that it prints.
6. Every 30 seconds, for 10 minutes at most, run `<pr> driver show` until it names another session. The full command is `<pr> driver show --dir <dir>`.
7. If step 5 fails, or no other session shows in step 6 within 10 minutes, the relay failed: follow "If the relay fails".
8. When another session drives, the relay worked. Run `node <plugin_root>/hooks/relay-ctl.mjs mute`, so that the hook gives this session no more notices. Tell the owner in one line, with the name and the id of the new session. Then follow "After the handoff".

## If the relay fails

Do these in order:

1. Take the driver back with `<pr> driver take --dir <dir>`. Exit 4 means that the new session has it: go on as a success, with step 8 of "Hand off", and skip the steps below.
2. If a session started in step 5 of "Hand off", run `claude stop <id>` with its id, so that no stray session drives the review.
3. Run `node <plugin_root>/hooks/relay-ctl.mjs mute`.
4. If step 2 of "Hand off" stopped a watch, start the watch again: run `<pr> watch --dir <dir>` as a background command, as "Start the watch" of `follow.md` says, and keep following the PR. If it stopped none, start no watch, and go on from where the review stood: drafts that wait for "post all", or a blocked post.
5. Reach the owner as "Reach the owner" of `follow.md` says, with the reason `relay failed`, and say what failed. `follow.md` is in `<skill_dir>/reference/`. Do not try a relay again in this session.

## After the handoff

From now on, this session only carries messages between the owner and the live session. The live session is the one that `<pr> driver show --dir <dir>` names.

- Act on no event: not a watch exit, not a relay notice, and not a hand-back. Start no watch, and post nothing.
- When the owner writes to this session, send the owner's words, word for word, to the live session with SendMessage.
- Show the owner each message that the live session sends here.
- When `claude agents --json` shows no live session that runs, tell the owner, and tell the owner to run `/monet:pr <url> --follow` in a new session, where `<url>` is the `url` of `pr` in `<dir>/state.json`. Do nothing else.
