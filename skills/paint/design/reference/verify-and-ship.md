# Verify and ship

Direct work uses the browser checks below. The harness, generator and build history apply to rounds.

## The harness

Build it before the first option is judged. Designers may start while it is built. Render each option in the contexts from the brief. Measure contrast at each size and theme, color separation for color-blind viewers and the smallest gap at the smallest size. Check for likeness to stock icons. Report these observations as flags on each card.

## A real browser

- Use a browser such as Chromium driven by Playwright. If a server is necessary, serve only the preview files on `127.0.0.1`. Give the process a timeout and a temporary profile. Stop the server and remove the temporary profile when done.
- Check the intended themes, keyboard focus and console errors. For pages, test desktop and a 375 px viewport. Confirm that `document.documentElement.scrollWidth` equals its `clientWidth` at 375 px. If the browser window cannot shrink that far, use a 375 px iframe.
- For motion, observe frames over real time. Check that the drawing changes while visible, stops offscreen, responds to its controls and holds still under reduced motion. Exercise hover, focus, touch or other input the design supports.
- Use screenshots for layout only. If browser checks are unavailable, list motion and input as unverified. Report any other limits, such as no test on a physical phone.

## Integrity

- A generator builds the final from sources in the folder. Never hand-edit the built file. Keep every build in `history/`.
- Before shipping a change to something already live, diff the new build against the live copy. The diff holds only the intended changes, and nothing outside them moved.
- Credit every vendored asset and keep its license text with it.

## Ship

- Before writing copy, load the voice skill with the Skill tool as `monet:voice`, with `--no-ste` in its args.
- Ship code only on the owner's explicit request, through `/monet:ship`. Keep the work folder private. Never publish, upload, or post an artifact unless the owner requests it.
- After shipping, update `learnings.md`. Across sessions, `monet:handoff` can point to the folder and the pending decision.
