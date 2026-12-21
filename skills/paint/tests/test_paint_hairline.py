"""Keep Paint's bundled Hairline source pinned, licensed and usable from a working directory."""
import hashlib
import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

import skillkit

PAINT = Path(__file__).resolve().parents[1]
HAIRLINE = PAINT / "hairline"
NODE = shutil.which("node")
PIN = "bc782244216620434b14736df1d74daed2d05046"


def read(name):
    return (HAIRLINE / name).read_text(encoding="utf-8")


def section(text, heading):
    """The lines under the `## <heading>` line, up to the next `## ` line."""
    match = re.search(r"^## " + re.escape(heading) + r"[ \t]*\n(.*?)(?=^## |\Z)", text, re.M | re.S)
    return match.group(1) if match else None


class PaintHairline(unittest.TestCase):
    def test_license_and_pin_kept(self):
        license_text = read("LICENSE")
        self.assertIn("MIT License", license_text)
        self.assertIn("Lucas Marques", license_text)
        self.assertRegex(read("UPSTREAM.md"), r"at commit\s+" + PIN)

    def test_upstream_lists_local_changes(self):
        upstream = read("UPSTREAM.md")
        changes = section(upstream, "Local changes")
        self.assertIsNotNone(changes, "UPSTREAM.md has no `## Local changes` section")
        lines = [line for line in changes.splitlines() if line.startswith("- ")]
        for name in ("guide.md", "build.mjs", "UPSTREAM.md"):
            named = [line for line in lines if line.startswith(f"- `{name}`")]
            self.assertEqual(len(named), 1, f"Local changes needs one line for {name}")
        update = section(upstream, "Update")
        self.assertIsNotNone(update, "UPSTREAM.md has no `## Update` section")
        for phrase in ("re-copy", "reapply the local changes", "`make check`"):
            self.assertIn(phrase, update)

    def test_guide_uses_bundled_files(self):
        guide = read("guide.md")
        self.assertFalse((HAIRLINE / "SKILL.md").exists())
        self.assertFalse(guide.startswith("---"))
        self.assertEqual(skillkit.skill_md_refs(guide, "paint"), [])
        for script in ("build.mjs", "validate.mjs", "look.mjs"):
            self.assertIn("node ${CLAUDE_SKILL_DIR}/hairline/" + script, guide)
        self.assertNotIn("monet:hairline-create", guide)
        self.assertIn("Keep the files local", guide)
        for text in (guide, (PAINT / "reference/explainer.md").read_text(encoding="utf-8")):
            self.assertIn("proceed directly", text.lower())
            self.assertNotRegex(text, r"(?i)wait for (the person to pick|the pick)")

    def test_kernel_matches_its_hash_line(self):
        # The same check as validate.mjs: the hash on line 1 covers the rest.
        kernel = read("kernel.js").replace("\r\n", "\n").rstrip()
        first, _, rest = kernel.partition("\n")
        match = re.search(r"sha256:([0-9a-f]{64})", first)
        self.assertIsNotNone(match, "kernel.js has no sha256 hash line")
        self.assertEqual(hashlib.sha256((rest + "\n").encode("utf-8")).hexdigest(), match.group(1))

    @unittest.skipUnless(NODE, "node is required")
    def test_build_and_validate_in_output_directory(self):
        examples = [HAIRLINE / "examples/terrain.js", HAIRLINE / "examples/riffle.js",
                    PAINT / "reference/explainer-layers.js"]
        for source in examples:
            with self.subTest(source=source.name), tempfile.TemporaryDirectory() as tmp:
                build = subprocess.run([NODE, HAIRLINE / "build.mjs", source], cwd=tmp,
                                       capture_output=True, text=True)
                self.assertEqual(build.returncode, 0, build.stderr)
                html = Path(tmp) / ("hairline-" + source.stem.removeprefix("explainer-") + ".html")
                self.assertTrue(html.is_file(), html)
                page = html.read_text(encoding="utf-8")
                self.assertEqual(page.count(read("LICENSE")), 1)
                embedded = page.split('<script id="hl-kernel">', 1)[1].split("</script>", 1)[0]
                self.assertEqual(embedded, "\n" + read("kernel.js"))
                check = subprocess.run([NODE, HAIRLINE / "validate.mjs", html], cwd=tmp,
                                       capture_output=True, text=True)
                self.assertEqual(check.returncode, 0, check.stdout + check.stderr)
                self.assertTrue(check.stdout.startswith("ok "), check.stdout)


if __name__ == "__main__":
    unittest.main()
