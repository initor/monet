"""Tests for hooks/relay-ctl.mjs, the control script that arms the handoff relay.

`arm` writes the per-session config that hooks/handoff-relay.js reads, `disarm`
removes it, and `mute` marks the session's hook state as muted. The state dir is
always a temp dir (CLAUDE_RELAY_STATE_DIR). The suite skips when node is not on
PATH.
"""

import json
import os
import shutil
import stat
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
CTL = ROOT / "hooks" / "relay-ctl.mjs"
HOOK = ROOT / "hooks" / "handoff-relay.js"
NODE = shutil.which("node")


@unittest.skipUnless(NODE, "node is not on PATH")
class RelayCtl(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)
        self.state_dir = self.tmp / "state"
        self.state_dir.mkdir()
        self.procedure = self.tmp / "relay.md"
        self.procedure.write_text("# Relay\n", encoding="utf-8")
        self.config = self.state_dir / "monet-relay-sess-1.config.json"

    def run_ctl(self, *args, code=0, drop=()):
        env = {k: v for k, v in os.environ.items()
               if k not in ("CLAUDE_CODE_SESSION_ID", "CLAUDE_RELAY_STATE_DIR")}
        env.update({"CLAUDE_CODE_SESSION_ID": "sess-1", "CLAUDE_RELAY_STATE_DIR": str(self.state_dir)})
        for name in drop:
            env.pop(name, None)
        proc = subprocess.run([NODE, str(CTL), *args], capture_output=True, text=True, env=env,
                              timeout=30, check=False)
        self.assertEqual(proc.returncode, code, proc.stdout + proc.stderr)
        return proc

    def read_config(self):
        return json.loads(self.config.read_text(encoding="utf-8"))

    def test_arm_writes_only_the_given_keys(self):
        proc = self.run_ctl("arm", "--procedure", str(self.procedure))
        self.assertEqual(proc.stdout, f"relay: armed {self.config}\n")
        self.assertEqual(self.read_config(), {"procedure": str(self.procedure)})
        # The default state dir is /tmp, so the file is for its owner alone.
        self.assertEqual(stat.S_IMODE(self.config.stat().st_mode) & 0o077, 0)
        self.run_ctl("arm", "--procedure", str(self.procedure), "--threshold-pct", "75",
                     "--window-tokens", "334000")
        self.assertEqual(self.read_config(), {"procedure": str(self.procedure), "threshold_pct": 75,
                                              "window_tokens": 334000})
        self.assertEqual(sorted(p.name for p in self.state_dir.iterdir()), [self.config.name])

    def test_arm_refuses_bad_input(self):
        cases = [
            ("no session id", ["arm", "--procedure", str(self.procedure)], {"drop": ("CLAUDE_CODE_SESSION_ID",)}),
            ("a relative path", ["arm", "--procedure", "relay.md"], {}),
            ("a missing file", ["arm", "--procedure", str(self.tmp / "none.md")], {}),
            ("no procedure", ["arm"], {}),
            ("a bad number", ["arm", "--procedure", str(self.procedure), "--threshold-pct", "x"], {}),
        ]
        for name, args, extra in cases:
            with self.subTest(case=name):
                self.run_ctl(*args, code=2, **extra)
                self.assertEqual(list(self.state_dir.iterdir()), [])

    def test_disarm_removes_the_file_and_is_idempotent(self):
        self.run_ctl("arm", "--procedure", str(self.procedure))
        self.assertEqual(self.run_ctl("disarm").stdout, f"relay: disarmed {self.config}\n")
        self.assertFalse(self.config.exists())
        self.assertEqual(self.run_ctl("disarm").stdout, f"relay: disarmed {self.config}\n")

    def test_mute_keeps_the_other_state_fields(self):
        state = self.state_dir / "monet-relay-sess-1.json"
        state.write_text(json.dumps({"fired": True, "pct": 81}), encoding="utf-8")
        self.assertEqual(self.run_ctl("mute").stdout, f"relay: muted {state}\n")
        self.assertEqual(json.loads(state.read_text(encoding="utf-8")), {"fired": True, "pct": 81, "muted": True})

    def test_armed_session_gets_the_notice(self):
        self.run_ctl("arm", "--procedure", str(self.procedure), "--window-tokens", "1000")
        transcript = self.tmp / "session.jsonl"
        usage = {"input_tokens": 450, "cache_creation_input_tokens": 449, "cache_read_input_tokens": 1}
        transcript.write_text(json.dumps({"type": "assistant", "isSidechain": False,
                                          "message": {"id": "msg", "content": [], "usage": usage}}) + "\n",
                              encoding="utf-8")
        data = {"session_id": "sess-1", "transcript_path": str(transcript), "cwd": str(self.tmp),
                "hook_event_name": "PostToolUse"}
        env = {k: v for k, v in os.environ.items() if k not in ("CLAUDE_PROJECT_DIR", "CLAUDE_RELAY_STATE_DIR")}
        env["CLAUDE_RELAY_STATE_DIR"] = str(self.state_dir)
        proc = subprocess.run([NODE, str(HOOK)], input=json.dumps(data), capture_output=True, text=True,
                              env=env, timeout=30, check=False)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        notice = json.loads(proc.stdout)["hookSpecificOutput"]["additionalContext"]
        self.assertIn("for this session", notice)
        self.assertIn(str(self.procedure), notice)

    def test_usage_errors(self):
        for args in ((), ("nope",), ("disarm", "--bogus"), ("mute", "extra"), ("arm", "--procedure")):
            with self.subTest(args=args):
                self.assertIn("usage:", self.run_ctl(*args, code=2).stderr)


if __name__ == "__main__":
    unittest.main()
