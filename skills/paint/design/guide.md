# Creative visuals

Use the owner's request and the session to identify the subject, audience and destination. Ground factual claims in the supplied material or cite their sources. Ask only if a missing detail prevents a useful first result.

- If the owner names a work folder that contains `goal.md`, resume the design there. See **The work folder** below.
- Start at **The work folder**, then follow **Rounds** for `--explore` or requests to choose by eye, such as "show three logo options" or "let's try a few layouts."
- Otherwise use **Direct**. A request for a logo, an animation or a page on its own calls for one finished visual.

For copy, load the voice skill via the Skill tool as `monet:voice` and pass `--no-ste` before writing. Credit each outside asset, record its source and license, and keep any required license text. Never publish, upload, or post anything without the owner's explicit request. Choosing a design approves only the design.

## Direct

Skip rounds and the exploration work folder. Honor the requested format, dimensions, style and output path. Otherwise save a new file in the current directory with a descriptive name. Avoid overwriting unrelated files.

- **Logo, mark or figure.** Draw an editable SVG with a tight `viewBox` and an accessible title. Check the silhouette and gaps at the smallest intended size, on the backgrounds where it will appear.
- **HTML page.** Build a responsive, self-contained page with inline styles and scripts. Give the main idea the most space. Check desktop and 375 px widths, keyboard focus and contrast in the intended themes.
- **Animation.** Sketch the starting pose, change and end pose. Animate the parts that explain the action. For the web, use inline SVG, CSS or canvas in standalone HTML. Supply a still state for reduced motion. Watch a full cycle, including the loop boundary, and try any controls.

Inspect the result at its real size. Follow **A real browser** in `${CLAUDE_SKILL_DIR}/design/reference/verify-and-ship.md` for browser checks. A screenshot alone cannot verify movement or input. Return the absolute path, what you checked and anything you could not verify. Stop here.

## The work folder

For rounds, use the folder the owner names. Otherwise use `.planning/tmp/visual-design/<topic>/` in the current repo after `git check-ignore` confirms it is ignored. If there is no ignored default, ask for a folder.

If `goal.md` exists, resume in place. Read the goal, the Decisions in `brief.md` and the open round at the top of `iterate.html`, where available. Keep the existing files, option IDs, picks and history. Continue at the first unfinished step. If a pick is pending, show that round and ask for the pick before generating more options. If the owner supplied a pick with the folder, record it and continue.

| File | Holds |
|---|---|
| `goal.md` | The original ask in the owner's words |
| `brief.md` | Sourced facts, real contexts, principles, constraints, open questions and a **Decisions** table with the date, decision and owner's words |
| `research/` | Numbered notes, sources and asset provenance |
| `iterate.html` | Every round's options by ID, built from one data file |
| `tools/` | The harness that renders and measures each option, then the generator for the pick |
| `history/` | Every build of the options page and final artifact |
| `learnings.md` | What each round taught, updated after each round and after shipping |

## Rounds

**The owner's eye decides.** Measurements and panels inform the pick. Keep scores and rankings off the page.

1. **Write down the ask.** For a new design, copy the owner's request into `goal.md`. In `brief.md`, name the actual sizes, backgrounds, themes and viewing contexts. Turn each open choice about format, scope or style into an option or a question.
2. **Research and build the harness.** Source each fact and flag unsupported claims. Render and measure each option in its real contexts before anyone judges it, following `${CLAUDE_SKILL_DIR}/design/reference/verify-and-ship.md`.
3. **Run a round.** Follow `${CLAUDE_SKILL_DIR}/design/reference/rounds.md`. Before starting, estimate the time and offer a lighter round. Three or more designers work independently from the same brief, each with a different perspective. A skeptic tries to refute each concept.
4. **Show the options.** Follow `${CLAUDE_SKILL_DIR}/design/reference/options-page.md`. Give each option an ID and a card on `iterate.html` with its real renders, idea, values, reasons and flags. Keep earlier rounds visible.
5. **Stop for the pick.** Show the round's IDs and give the owner the absolute path to `iterate.html`. Ask "Which one, or which parts of which?" Record the answer in Decisions in the owner's words and update `learnings.md`.
6. **Refine.** Follow **Converge** in `${CLAUDE_SKILL_DIR}/design/reference/rounds.md`. Reproduce the pick with a generator. Vary one parameter at a time and give every variant a new ID. Repeat steps 4 to 6 until the owner calls it final.
7. **Build and verify.** Follow `${CLAUDE_SKILL_DIR}/design/reference/verify-and-ship.md`. Build the final locally from the generator, keep every build in `history/` and check it in a real browser. Ship code only on request, through `/monet:ship`. Update `learnings.md` after shipping. Across sessions, `monet:handoff` can carry the state.

## Report

For rounds, give the work folder, round number, option IDs and the one question for the owner. At completion give the final path, checks and any unverified behavior.
