# Anatomy

Use this Paint guide for an isometric instrument, a cutaway, an exploded view or a working model. Build the requested figure directly. Use Paint’s exploration workflow only when the user requested options or resumed a design.

## Choose a mechanism

Describe what moves and what the movement teaches. For example, a gauge measures the block under its probe. Moving the three blocks changes the plunger height, the needle angle and the displayed reading together.

- Identify the input, units, limits, states and transitions. Use one model for the geometry, controls, caption and live readout. Label illustrative values and distinguish them from measured data. Example values belong to their own scenes.
- Sketch the base, supports, moving assembly, stops, controls and point of interest. Give each part a physical job. Read `${CLAUDE_SKILL_DIR}/anatomy/references/craft.md` for the recipes. `${CLAUDE_SKILL_DIR}/anatomy/references/walkthrough.md` follows a spring-loaded test rig from the first idea to the drawing.
- Choose one source example below. Read only the references needed for that mechanism. The names in those references are relative to the Anatomy directory. Run their commands from the **working copy** unless they start inside an example directory.

| Need | Copy from `examples/` | Read under `references/` |
|---|---|---|
| Standalone SVG and HTML with pointer and keyboard input | `dial-indicator` | `kit.md`, `motion.md` |
| Button with a spring, electrical contacts and a printable handout | `push-button` | `print.md` |
| Pipes, curved solids, clearance checks and moving assemblies | `raptor-engine` | `craft.md` sections 8 and 9, `kit.md` section 12 |
| Water or light on a plane with a no-WebGL drawing | `ripple-tank` | `webgl.md` |
| A dial, hinges and a detachable moving part in 3D | `turning-dial` | `3d.md` |
| A React or Next.js project that already uses TypeScript | `test-rig` | `react.md` |

## Start a working copy

Use Node.js 20.10 or later. The standalone examples need no package install. Headless Chrome or Chromium handles screenshots, interaction checks and PDFs. Set `CHROME_PATH` if discovery fails. WebGL checks require a browser with WebGL available.

Start in the requested output directory, outside the plugin. Resolve the Paint path below before running the block. It creates a fresh editable folder and builds the dial in both themes. Substitute one of the other standalone example names as needed.

```sh
set -e
engine="${CLAUDE_SKILL_DIR}/anatomy"
work=$(mktemp -d "$PWD/figure.XXXXXX")
cp -R "$engine/kit" "$engine/scripts" "$engine/LICENSE" "$work/"
mkdir "$work/examples"
scene=dial-indicator
cp -R "$engine/examples/$scene" "$work/examples/"
cd "$work"
printf 'Working copy %s\n' "$work"
node "examples/$scene/build.mjs"
node "examples/$scene/build.mjs" --light
```

The builds write `examples/dial-indicator/dial-indicator.html` and `dial-indicator-light.html` next to the source. Adapt the copy for the requested subject, including its file names, title, caption, accessible name and hint. Rebuild after changes. Preserve the two-level scene directory so its imports still resolve. Only run trusted local code and pages. Keep session content as escaped text or safely encoded data, outside executable strings.

For React, use the project’s build and test commands. Copy the needed `kit/` modules and `LICENSE`, import `kit/iso.css` once, render static geometry on the server and update moving elements by ref on the client. Use `examples/test-rig/figure.tsx` as the starting point. It has no standalone build script.

## Build the drawing

1. Use `kit/iso-kit.mjs` or its TypeScript source. Put x and y on the floor and z up. Fit all resting and moving extremes with `fitProjection`, starting at 45° azimuth and 30° elevation. Keep the working surfaces visible.
2. Build static solids once. Use `slabOf`, `cylinder` and `extrude` for four-tone sides and lighter tops. Place fasteners, rulers, ticks and seams on the parts they describe. Give the base a low tone and the mechanism a single lit accent. Sort back to front with `depthOf`. Split a wraparound spring or frame at the part it surrounds.
3. For turned surfaces and routed lines use `kit/lathe.mjs` and `kit/tube.mjs`. Record the actual shapes with `kit/audit.mjs`. Use `A.recorder`, `A.settle`, then `A.auditOrExit`. Supply the same spring and assembly order as the live animation. Check each state for collisions and reversed depth.
4. Wrap the paths in `figureSvg`, the card in `plateHtml` and the page in `pageHtml`. Use `scripts/inline-kit.mjs` to embed only the required runtimes and their MIT notice. For a static file, write `figureSvg({ width, height, label, body, standalone: "light" })` or the dark equivalent with the notice from `LICENSE` in an XML comment.
5. Move rigid parts with `translateAlong` and recompute only paths that change shape. Use elapsed time, eased motion, visible keyboard focus, pointer and keyboard controls and an accessible readout. Pause offscreen. Under reduced motion keep a useful still pose and respond directly to input.
6. Use WebGL for fields such as light or water. Match the SVG camera with `glCamera(P)`, put the canvas between the SVG layers, crossfade transitions and supply a readable SVG fallback. Use the beta 3D runtime for motion in depth. Keep fixed surroundings static and measure rendering cost.

## Check the actual output

From the working copy, check the adapted page in both themes. For the dial these commands capture desktop and phone states, exercise the keyboard under reduced motion and check line ends. The End key should move the carriage to the third block and settle at 10.0 px. Replace the key and expected state for other models.

```sh
page=examples/dial-indicator/dial-indicator
node scripts/capture.mjs "$page.html" --out shots/desktop.png
node scripts/capture.mjs "$page-light.html" --width 390 --out shots/phone.png --reduced
node scripts/drive.mjs "$page-light.html" '[["key","End"],["until","document.querySelector(\"[data-readout]\").textContent.includes(\"reads 10.0 px\")"],["shot","shots/end.png"],["lines"]]' --reduced
node scripts/lines.mjs "$page.html" --reduced
node scripts/lines.mjs "$page-light.html" --reduced
```

Read `${CLAUDE_SKILL_DIR}/anatomy/references/verify.md` for the rest of the checks. Open the PNGs. Check the motion, hover and a 4× crop of each joint or crossing. Inspect the console and horizontal overflow report even when the command succeeds. Fix detached line ends until the report shows zero. Run additional checks for the features used.

- **Audit geometry** when the build uses the recorder. Run `node examples/raptor-engine/build.mjs --audit` with the actual scene name. Require `audit passed`. The small dial has no audit hook. A successful build alone cannot verify its geometry.
- **Compare WebGL and SVG** by checking a normal run against `node scripts/drive.mjs examples/ripple-tank/ripple-tank-light.html '[["shot","shots/fallback.png"]]' --no-webgl`. Check transitions in slow motion, light and dark. Verify the expected shader actually rendered.
- **Check 3D motion** with `node examples/turning-dial/build.mjs --audit`. Look for `turn audit passed`. Build again with `--light --verify` for depth-order checks. Use `scripts/turn-check.mjs` for fidelity, order, frame differences, line ends and performance. Use `scripts/turn-bench.mjs` for CPU timing. Quick or partial audits only cover a sample.
- **Print a PDF** when requested. Define poses, labels and part selectors in `sheet.mjs` next to the build. Build the light theme first. Run `node scripts/print.mjs examples/push-button/sheet.mjs --format poster --png` with the chosen scene and format. Use `drawing` or `detailed` for a technical drawing or multi-page guide. A4 is the default. Use `--letter` for US Letter. Inspect every page, pin and crop.

Deliver the requested local artifact and keep the editable source and license. Link a PDF from HTML only when both files travel together. Report the interaction checked and any missing verification. Keep screenshots and verification builds separate from the deliverable.
