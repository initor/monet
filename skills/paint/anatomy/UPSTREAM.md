# Anatomy source

The source is [wheresryan22/anatomy](https://github.com/wheresryan22/anatomy/tree/1482e8469b0a9e0d8cc18ea2740a01423d29ae80) at commit
1482e8469b0a9e0d8cc18ea2740a01423d29ae80, as recorded in the installed skill’s lock file.
Ryan’s MIT notice is in `LICENSE`. Keep it with copies of the code.

## Included files and local changes

- `kit/` is unchanged upstream source. The selected examples retain the upstream code, with one trailing blank line removed from `test-rig/view.ts`. The SHA-256 digest of `kit/` is
  `4ddf5bb9c296d277419565819f0cfc5b4381bd6da83473afc20f6713044beb7a`.
- `guide.md` is the Paint entry point. The technical references point to the bundled examples and local browser checks. The standalone command, gallery, session tools, generated outputs and stress scene are outside this integration.
- `scripts/` contains the inliner, browser checks, geometry verification helpers and print tools. The inliner adds the MIT notice to each standalone runtime. `chrome.mjs` shares browser discovery and launch settings across capture, drive, turn checks and printing. The checks take local file paths, use a fresh browser profile, keep the browser sandbox and default GPU settings, and block network URL loads through DevTools. The print and line-check help reflects the available formats and inputs.
- The print script renders all requested sheets in a temporary directory next to the output files. It checks Chrome’s exit status, the PDF header, trailer and page count, and the optional PNG signature and end marker. It replaces existing exports only after every render succeeds.

## Updating

1. Compare a clean checkout of the selected upstream commit against the pin above. Review the license, changes in dependencies, filesystem writes, browser flags and network behavior.
2. Copy `LICENSE`, `kit/`, the source files listed by this folder’s `examples/` tree and matching verification scripts and references. Keep the local guide and integrations above and trim trailing whitespace. Check each import and any new prerequisites. Leave generated HTML, PDFs, screenshots and installer files out.
3. Update the pin and the kit digest. The test hashes each file’s bytes and sorts records of `relative/path`, a NUL, lowercase hexadecimal SHA-256 and a newline. Hash the concatenated records with SHA-256. Paths include `kit/` and use forward slashes.
4. Run `make check` from the repo root. Set `CHROME_PATH` to include the browser checks for the example in `test_anatomy.py`. Follow `guide.md` in a fresh working directory to inspect both themes, interaction, a geometry audit, a 3D or shader scene and a print preview before accepting the update.
