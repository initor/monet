# Architecture

This page shows how the monet plugin is wired: the skills, the monet agent, the `ste-lite` output style, the relay hook, the `userConfig` values, and the data dir. For the list of skills, see the [skill catalog in the README](../README.md).

```mermaid
flowchart LR
  user(["User in Claude Code"])
  subgraph plugin["Plugin dir, replaced on each update"]
    manifest[".claude-plugin/plugin.json userConfig"]
    agent["agents/monet.md, runs as monet:monet"]
    skills["skills/, each typed as /monet:name"]
    style["output-styles/ste-lite.md, monet:ste-lite"]
    card["skills/voice/reference/ste-lite.md"]
  end
  data[("data dir: personas/")]
  planning[("target repo: .planning/")]
  user -->|"/monet:name"| skills
  user -->|"claude --agent monet:monet"| agent
  agent -->|"routes to monet:name"| skills
  skills -->|"Skill tool, monet:name"| skills
  style -.->|"relative symlink"| card
  manifest -->|"user_config values"| skills
  manifest -->|"user_config values"| agent
  skills -->|"read and write user data"| data
  skills -->|"run scratch"| planning
```

## Skills

Each `skills/<name>/SKILL.md` is one skill, and a user types it as `/monet:<name>`. The old command wrappers folded into their skills when monet became a plugin. The plugin ships no `commands/` dir.

A skill names its own files as `${CLAUDE_SKILL_DIR}/<path>`. `${CLAUDE_SKILL_DIR}` expands to the skill's dir in the installed plugin. A skill names a plain file of another skill as `${CLAUDE_PLUGIN_ROOT}/skills/<other>/<path>`. `${CLAUDE_PLUGIN_ROOT}` expands to the root of the installed plugin.

One skill calls another as `monet:<name>` through the Skill tool. For example, `review-local` calls `monet:paint` to draw its report, and `pr` does so only with `--html`. A skill never reads another skill's `SKILL.md` by path, because a raw read does not expand the placeholders in it.

`/monet:paint` reads an internal guide under `skills/paint/` based on the request.

- `reference/report.md` covers report pages, sheets, and guided explainers.
- `diagram/guide.md` renders architecture, topology, and sequence diagrams. It saves HTML and editable JSON by default and can also produce SVG for a README or report.
- `hairline/guide.md` builds lightweight isometric figures that respond to the pointer.
- `anatomy/guide.md` models how the parts of a mechanism move together.
- `design/guide.md` produces one logo, animation, or page by default. The user can ask for options or pass `--explore` to compare designs in rounds.

## The agent

`agents/monet.md` runs as `monet:monet`. Start it with `claude --agent monet:monet`. It matches the request to a row of its routing table, and then it follows the numbered dispatch step for that skill. Each route names its skill as `monet:<name>`.

The agent sets no `permissionMode`, because plugins ignore `permissionMode`.

## The output style

The plugin ships one output style, `monet:ste-lite`. The file `output-styles/ste-lite.md` is a relative symlink to `../skills/voice/reference/ste-lite.md`. So the STE-lite card lives in one place. The `voice` skill and the output style read the same file. Edit the card in `skills/voice/reference/ste-lite.md` only.

## The hook

The plugin ships one hook. `hooks/hooks.json` runs `hooks/handoff-relay.js` after each tool use, through the `hooks/run-node.sh` shim that finds `node`. The hook acts in a project that has `.claude/handoff-relay.json` (the project file), or in a session that has a session config (the next paragraph). When the context of the session reaches the threshold in the config that is in force, the hook tells the session to follow the procedure that this config names. `/monet:gang run` writes the project file, so that its coordinator hands the run to a new background session. `/monet:source` writes the project file in the folder of its Brain session and in `<run>/dev`, so that each session of a run relays itself.

A session can also arm the relay for itself: `hooks/relay-ctl.mjs arm` writes a config for that one session in the hook's state dir, and that config wins over the project file. `/monet:pr` arms the relay for its own session at the start of each `--follow` review, so a review that lasts for days hands itself to a new background session.

The hook also checks that the relay can fire. When Claude Code compacts the session by itself below the threshold, the `window_tokens` value in the config that is in force (the project file or the session config) is too large, and the relay stays silent. The hook then warns once for that compaction, and suggests a smaller value.

## userConfig

`.claude-plugin/plugin.json` declares two string values:

| Key | Default | What it sets |
|---|---|---|
| `branch_prefix` | empty | The text in front of each branch name that monet makes, so a branch is `<prefix><slug>`. |
| `data_dir` | `~/.config/monet` | The dir that holds the user's own data. |

A skill or the agent reads a value as `${user_config.<key>}`. Set the values in one of these ways:

```
/plugin configure monet@monet
claude plugin configure monet@monet
claude plugin install monet@monet --config data_dir=<path>
```

An unset key stays as the literal placeholder text, even though `plugin.json` gives it a `default`. So each skill that uses a key falls back to the default itself. When the value is empty or still starts with `${user_config`, a skill uses no prefix for `branch_prefix`, and it uses `~/.config/monet` for `data_dir`. The defaults stay in `plugin.json` because `/plugin configure` shows them.

## The data dir

The data dir holds only the user's own data:

```
<data dir>/
  personas/          voice personas and the surface map personas.md
  handoffs/          handoff notes, only when the current dir is not writable
  pr/                reviews that follow a PR: state, payloads, and reports
```

- `personas/`: `distill-voice` writes a persona and its row in the roster of `personas.md`. It never writes the surface map, which the user edits by hand. `voice` reads them first, and it falls back to the copies that it bundles.
- `handoffs/`: `handoff` writes here only as a fallback.
- `pr/`: `pr` writes one dir per PR, and it reads the dir to resume a review.

User data is not in the plugin dir, because Claude Code replaces the plugin cache on each update. It is not in `${CLAUDE_PLUGIN_DATA}` either, because Claude Code deletes that dir when the user uninstalls the plugin. A dir that the user owns keeps personas through an update, an uninstall, and a reinstall.

## Run scratch

`gang`, `handoff`, `paint`, `review-local`, and `teach` write scratch files under `.planning/` in the repo where the user works. The `source` skill writes each run to `.planning/source/<slug>/` in the folder where the owner starts the kickoff.

For design rounds, `paint` uses the user's work folder or, when Git ignores it, `.planning/tmp/visual-design/<topic>/`. Pass a folder containing `goal.md` to `/monet:paint` to resume. Other output, such as a `paint` report or the `reviews.md` of `review-code`, goes where the user or the skill names it. Only user data goes to the data dir, and nothing writes inside the plugin dir.
