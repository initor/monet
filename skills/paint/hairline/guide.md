# Draw one Hairline figure

Make an isometric line drawing that responds to the pointer. A standalone figure runs in one
self-contained HTML file. For a picture explainer, use the same figure and checks here, then
return to `${CLAUDE_SKILL_DIR}/reference/explainer.md` to link the figure to the steps.

The bundled files below live in `${CLAUDE_SKILL_DIR}/hairline/`. This is also the `<skill folder>`
in `look.md`. Run the commands from Paint's output directory. Quote paths that contain spaces.
Keep `kernel.js` and `bench.html` intact. Use the helpers the kernel already provides.

## 1. Concept

Read `${CLAUDE_SKILL_DIR}/hairline/concepts.md`, including the relevant section for an empty state
or a figure drawn from a mark. Use the object and gesture the user gave you. Choose any missing
details yourself. Pick the concept with the clearest silhouette at rest and proceed directly.
Describe the object, what the pointer does and what the read-out says in one line.

## 2. Build

1. Read `${CLAUDE_SKILL_DIR}/hairline/rules.md`. Apply all ten rules.
2. Read the index of `${CLAUDE_SKILL_DIR}/hairline/kernel.js` from the hash line down to `var HL`.
   It lists everything you may call.
3. Read the closer example, `examples/terrain.js` for a continuous field or `examples/riffle.js`
   for discrete items.
4. Write `<name>.js` following that example. Take what you need from `HL`, define
   `mount({ stage, svg, read }, value)` returning `{ set, destroy }` and end with
   `hairline({ name, means, rules, range, mount })`. Keep it within 200 lines.
   - Use a lowercase word or hyphenated slug for `name`. For new work, choose an unused name
     for both the source and the `hairline-<name>` outputs so the tools leave earlier work intact.
   - Set `means` to one sentence of at most 140 characters. It appears below the stage.
   - List the numbers of the most relevant rules in `rules`.
   - Give `range` three values in increasing or decreasing order for slider positions 0, 0.5 and 1.
     The middle value is the default. Both `mount` and `set(value)` receive the mapped value.
5. Run `node ${CLAUDE_SKILL_DIR}/hairline/build.mjs <name>.js` to write `hairline-<name>.html`.
   Without Node, copy `bench.html` and substitute the contents of `kernel.js` for `/*KERNEL*/`
   and the figure source for `/*FIGURE*/` by file operation. Immediately after `<script id="hl-bench">`,
   insert a newline, `/*!`, the complete `LICENSE` text and `*/` on separate lines, as `build.mjs`
   does. Leave everything else intact.

## 3. Check

Read `${CLAUDE_SKILL_DIR}/hairline/look.md` and choose world points on a visible part and at the edge.
Run `node ${CLAUDE_SKILL_DIR}/hairline/look.mjs <name>.js --answer x,y,z --edge x,y,z`.
It rebuilds the page, validates it and checks the frame, read-out and console in a browser.
Inspect all eight poses on `hairline-<name>-look.png`. Check the silhouette on the `-blind.png`
thumbnail and the transitions on the `-motion.png` strip. Answer the questions in `look.md`.
Fix failures in `<name>.js` and repeat until the script exits 0 and the visual checks pass.

The first run caches `playwright-core` outside the plugin. If browser verification is unavailable,
run `node ${CLAUDE_SKILL_DIR}/hairline/validate.mjs hairline-<name>.html` after each build and follow
"Without a browser" in `look.md`. Without Node, also answer each check at the top of `validate.mjs`
from the code. Never deliver a page the validator rejects. Report any checks you could not run.

## 4. Deliver or revise

For a standalone figure, return the local path to `hairline-<name>.html`. Keep `<name>.js` for
edits. Describe the interaction and the rules that shaped it. Keep the files local unless the
user explicitly requests publication. For an explainer, continue with its page and export checks.
On revisions, edit only the figure source for drawing changes, repeat the checks and refill
any explainer that uses it.

## Common fixes

| Problem | Fix |
| --- | --- |
| Labels, numbers or letters on the drawing | Show the idea with geometry and put names in `read.textContent` (rule 10). |
| A colour, fill or glow | Move one stroke from `sil` to `hi` (rule 04). |
| A timer, `requestAnimationFrame` or CSS animation | Use `register(stage, tick)` with springs or tweens (rules 07 and 08). |
| A moving hit target | Test against the rest or target pose (rule 01). |
| A box with twelve edges | Use `prism` on two rounded rings for a silhouette and one crease (rule 09). |
| An unrecognisable block | Draw the features named in the concept. |
| A flat or empty rest pose | Compose the thumbnail at rest (rule 05). |
| A mark stamped on a box | Build the mark as the object or leave it out. |
