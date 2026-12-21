# Changelog

This file lists the notable changes to monet in each release. The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and versions follow [Semantic Versioning](https://semver.org/). The version lives in `.claude-plugin/plugin.json` only.

## [Unreleased]

## [0.9.0] - 2026-12-21

### Changed

- `/monet:paint` replaces the `visual-design` and `hairline-create` commands. It draws architecture, topology, and sequence diagrams directly and makes interactive figures with Hairline or Anatomy. For design rounds, ask for options or use `--explore`. Pass an existing design folder to resume. Reports still support `--sheet`, `--explainer`, and `--flavor`.

## [0.8.0] - 2026-12-16

### Added

- `/monet:inflight` shows work in progress and its estimated completion times.
- `/monet:pr <url> --follow` follows the PR after its review. When the author replies or pushes, it checks each of its threads and the new commits, and it approves when nothing holds approval. It pushes back once per thread at most, and then it gives the thread to the user. The watch ends when the PR is merged or closed, or 7 days after the last event. It needs Node 22.
- A `/monet:pr` review with `--follow` outlives its session. `/monet:pr <url> --follow` in a new session resumes the saved review, and the relay hook is armed for each review session, so a full context hands the review to a new background session.
- The relay hook takes a per-session config. `hooks/relay-ctl.mjs arm --procedure <file>` arms the relay for one session in any folder, with no `.claude/handoff-relay.json`.
- The handoff relay hook warns once when Claude Code compacts a session by itself below the relay threshold. The warning gives the numbers, names the config file that is in force (`.claude/handoff-relay.json`, or the session config of a review session), and suggests a `window_tokens` value. Before, a `window_tokens` larger than the point where Claude Code compacts kept the relay silent, with no sign.

### Changed

- `/monet:pr` shows every draft in chat and only renders HTML on request (`--html` or an explicit request in words). It no longer asks for the domain or the agent count: it derives the domain from the diff and uses 3 agents.
- `/monet:pr` waits for "post all". The explicit `--post` flag sends a single nonempty `COMMENT` review without waiting. Only `--follow` enables automatic follow-up and approval. In that mode it approves, with a short encouraging line, when the review finds nothing or only nits, and it posts one `COMMENT` review otherwise. `--confirm` brings back the wait for "post all". It never approves a diff that it sampled, a draft, or the user's own PR. A second agent checks each blocker before the post.
- `/monet:pr` always works in a temp clone, and it keeps its state under `<data dir>/pr/`.
- A session holds one `/monet:pr` review. A second PR URL in that session is refused until the first review is done: start a new session for it.

### Fixed

- The developer session of `/monet:source` reads and edits the files of the project where the run started, with no permission prompt. Before, it started in `<run>/dev` with only that folder as its workspace, so each file of the same repo needed an approval, and a run with no one stopped there. `monet-source dev start` and the developer relay now write `<run>/dev-settings.json`, and the start command names it with `--settings`. The file gives the working directories of the project, and it carries the deny and ask rules of `.claude/settings.json` and `.claude/settings.local.json` of that project, so its restrictions hold in the developer session. A path outside these folders needs approval as before. A settings file that is not readable as rules stops `dev start` with exit 2.
- The handoff relay fires again in a session on a 1M model. The default `window_tokens` is now 334000 in place of 1000000, in the hook, in `monet-source context`, and in the config that the coordinator of `/monet:gang run` writes, so the 80% threshold is 267200 tokens. Before, the threshold was 800000 tokens, and Claude Code 2.1.334 and later compact a session near 400K tokens, so the relay never fired. A project whose `.claude/handoff-relay.json` holds `window_tokens` 1000000 must lower it, unless its auto-compact window is set to 1M.

## [0.7.1] - 2026-11-09

### Fixed

- `monet-source charter seal` and `charter amend` refuse owner words that the user typed before `charter.md` was rendered, with exit 2. Before, a kickoff that took the yes from a question dialog sealed the charter with an earlier message. The cause: `relay words` copies only typed messages. The kickoff and amend steps now ask the user to type the yes in the chat, and the Brain reads the entry before the seal.

## [0.7.0] - 2026-11-07

### Added

- `/monet:source kickoff [<file>] [--slug <slug>]` starts a long research, design, or report run, with a panel of evaluator personas that the user gives and a private Notion page as the channel. It is typed only, and its engine `monet-source` needs Go 1.24, Node 22, `git`, `claude`, and `gh`.

## [0.6.0] - 2026-11-04

### Added

- A gang task gets a test-only scope: the `*_test.go` files of each Go package in its `scope.write`, plus the globs in the new optional field `scope.test_only`. Gang computes the first part each time it reads a plan and never saves it, so it follows `scope.write` when a task changes. A test-only file takes test edits only: new tests, the call sites and fakes that the change needs, and updates to the expectations that pin behavior that the task changes. No edit may remove an assertion, and a file that `scope.write` or `scope.shared` also matches keeps the rules of that field. The brief prints this rule under the list, `plan.md` lists the globs, and lint rule 1 fails a `scope.test_only` glob that does not end in `_test.go` (#84).
- A plan that sets `scope.test_only` needs this version of `<gang>`. A plan that does not set it still loads in an older build.

### Changed

- Each tip of a gang task gets one reviewer. A risk-high task no longer gets the normal review beside the adversarial review: the adversarial reviewer also maps each requirement and acceptance line to a test, checks the task commit and its `Task:` line, and checks how a sync resolved a conflict, which the merge review checked before. Its CLEAN verdict alone lets the tip merge. A risk-low task keeps the normal review (#82).
- The gang agent that implements a new task, and each fix agent, runs a self mutant pass before the gate: about 5 one-line mutants on the lines that it changed, and a new or a stronger test for each mutant that survives. It undoes each mutant by hand, because its work is not committed yet. The aim is fewer review rounds that start from a surviving mutant (#83).
- A run picks up these changes after it builds `<gang>` again.

## [0.5.1] - 2026-11-01

### Fixed

- The PR queue no longer skips trunk landings after `gang pr fix` puts a fix task from the trunk tip on an earlier task's PR. The queue had counted every landing up to that fix task as shipped, so a later PR could fail on code from a skipped landing (#77).
- A fix task that ships on its own PR counts again as the last shipped landing, so an earlier fix that a hand squash left without its `Task:` line does not come back (#78).
- A run picks up both fixes after it builds `<gang>` again.

## [0.5.0] - 2026-10-31

### Added

- `/monet:gang run` ships each trunk task as its own small PR, one at a time, in trunk order. A PR holds at most 100 changed lines by default. A plan may lower that limit with `limits.task_lines`. A task that cannot be split may go above it, up to `limits.split_lines` (300 by default), when its `size.reason` says why.
- `gang pr open <id>` pushes the branch `gang/<slug>/<id>` and opens the PR of that task. `gang pr gate <id> <job>` posts the result of a gate job as the commit status `gang/gate`, for a repo with no CI (`repo.checks: gate`). `gang pr fix <id> <fix id>` pushes a CI fix onto the PR as a new commit, and a PR takes at most 2 fix commits. `gang pr merge <id>` squash-merges the PR and keeps each `Task:` line of its commits. Each of these commands takes the driver lease with `--holder <session>`.
- `gang watch` prints `PR_NEXT <id>` for the next task to open, and `PR_GREEN` and `PR_RED` for the open PR. `PR_RED` names `no-checks` when the CI of the repo gives no check within `limits.checks_grace_min` minutes (10 by default). In gate mode, a PR is green only when `gang/gate` has passed.
- `gang size <id>` prints how many lines a task would change on the base. Each implementer runs it on its commit, and reports a split when the commit is over the budget.

### Changed

- `plan/plan.json` gains `repo.checks`, which is `github` (the default) or `gate`, and the size limits `limits.task_lines`, `limits.split_lines` and `limits.checks_grace_min`.
- Wave PRs are no longer how a run ships. The wave commands stay for a run that still has an open wave PR.
- A run that 0.4.0 started switches to the queue with the steps under "Switch a 0.4.0 run to the queue" in `skills/gang/reference/coordinator.md`. Build `<gang>` again first, because a 0.4.0 binary refuses the new `checks` field.

### Known issues

- A branch that `gang pr open` pushed before it failed stays on origin. Once the base moves, it blocks a retry with `exists at ... with another change or base`. Delete that branch on GitHub, then run the command again.
- A task id must not repeat a `Task:` id that is already on the base from an earlier run. The queue counts such a task as shipped.
- A failed push is always exit 2 with `push rejected`, even when the cause is the network. Retry the command.
- The wave commands still count any green check as green in gate mode. Use them only to finish a wave PR that is already open.

## [0.4.0] - 2026-10-29

### Added

- `/monet:gang run` keeps a run going across sessions. When the context of the coordinator reaches 80% of its window, it writes a handoff and starts a new background session with `claude --bg`. The new session takes the driver lease and resumes from git and the run files, with no prompt from the user. Each kickoff prompt carries the standing orders and the words of the user, copied by `skills/gang/scripts/relay.mjs`.
- A plugin hook, `hooks/handoff-relay.js`, gives the relay notice. It acts only in a project that has `.claude/handoff-relay.json`, and only on tool calls of the session itself, not of its subagents.
- `/monet:gang run` can keep a private Notion page as the tracker of the run, with an executive summary on top and a dated log below it. The coordinator reads the comments of the user on that page and acts on them.

## [0.3.0] - 2026-10-16

### Added

- `/monet:think [--higher | --deeper | --wider] <task>` rewrites a task into a more ambitious prompt, after Felix Rieseberg's [How to be more ambitious](https://felixrieseberg.com/how-to-be-more-ambitious-a-tutorial-for-humans-with-models/). It checks which raw data, tools, and judges the session can reach, and the prompt it writes carries its own check and guardrails. With `--wider`, it can run a small crew and a red team as subagents. It runs only when typed.

### Changed

- The README intro names the work monet takes over and the first command to type, `/monet:review-local`. It no longer promises prose that reads like you, since that needs a voice persona.

## [0.2.0] - 2026-10-14

This release breaks one thing: the interview-prep commands, such as `/monet:prep`, are gone.

### Changed

- The README's How it works diagram is now an animated isometric figure, in a light and a dark version. `tools/how-it-works.mjs` builds it from `docs/assets/how-it-works.json`. It goes still for readers who turn on reduced motion.

### Removed

- The interview-prep skills: `prep`, `sd-mock`, `bq-mock`, `code-mock`, `sd-explainer`, `sd-playground`, `bq-playground`, `code-playground`, `interview-tracker`, and `interview-progress`. They were personal tools, not engineering workflow. The monet agent no longer routes interview requests. Session records that they wrote stay in `<data dir>/interview-prep/` until you remove them.

### Fixed

- `review-local` lists the Skill tool in `allowed-tools`, so the call that draws its report through `paint` no longer depends on the session's permission rules.
- `visual-design` loads `voice` in plain mode, like every other caller. Its page copy no longer gets the STE-lite rules by default.

## [0.1.0] - 2026-10-13

The first release of monet as a Claude Code plugin.

### Added

- The `monet` plugin and its `monet` marketplace, so you install it with `/plugin marketplace add initor/monet` and `/plugin install monet@monet`.
- The monet skills, the `monet` agent, and the `ste-lite` output style. The old wrappers are commands folded into skills, so every old `/monet:<name>` keeps its name.
- The rename of `git-ship` to `ship`, so `/monet:ship` keeps its name.
- The `branch_prefix` and `data_dir` userConfig keys. Set them with `/plugin configure monet@monet`.
- Personas and interview-prep data in the data dir, which defaults to `~/.config/monet`. Nothing writes inside the plugin dir.
- A synthetic sample persona for `voice`, which `--persona sample` applies.
- Rewritten `distill-voice` scripts, with unit tests. They write personas to the data dir.
- The docs: the README, `docs/development.md`, `docs/authoring.md`, `docs/architecture.md`, and the gang and roadmap-handoff design specs in `docs/design/`.
- The `make check` gate (manifests, catalog, unit tests, scans, and the skill lint) and `make test`, which adds the gang tests.
- CI that runs `make test` on each pull request and each push to `main`, with a pinned claude CLI.
