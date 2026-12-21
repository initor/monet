# Upstream

Paint bundles `skills/hairline-create` from [Hairline](https://github.com/lucasmarkes/hairline) at commit
bc782244216620434b14736df1d74daed2d05046 (2026-10-05). `LICENSE` holds Lucas Marques's MIT notice.

Keep all files outside the list below unchanged. The standalone validator
checks the embedded kernel against `kernel.js`. Paint's explainer checks its hash before inlining it.

## Local changes

- `build.mjs` reads `LICENSE` and embeds the complete MIT notice in the bench script. Paint's explainer uses the same `licenseNotice()` helper in its host script. Both keep the hashed kernel intact.
- `guide.md` adapts the upstream `SKILL.md` for Paint. It drops the command frontmatter, resolves files under `${CLAUDE_SKILL_DIR}/hairline/`, chooses a concept directly and delivers local files. It covers both standalone figures and explainers, including the license step for manual builds.
- `UPSTREAM.md` records the pin and update procedure. Monet keeps its tests outside this copy in `skills/paint/tests/`.

## Update

From a newer upstream commit, re-copy the bundled files and save the upstream `SKILL.md` as
`guide.md`. Keep this file, update the commit and date here and the pin in
`skills/paint/tests/test_paint_hairline.py`, then reapply the local changes above.
Run `make check` at the repo root. Verify a standalone figure and an explainer export in a browser.
