"""Tests for hooks/relay-lib.mjs, the helpers that the handoff relay tools share.

Each test runs `node --input-type=module -e` with a script that imports the lib
and prints one JSON value. The job dir, the state dir, and the config dir are
temp dirs, so no test reads the state of a real session, and no test starts a
`claude` session: spawnCommand only builds the command. The suite skips when
node is not on PATH.
"""

import json
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
LIB = ROOT / "hooks" / "relay-lib.mjs"
NODE = shutil.which("node")
ENV_KEYS = ("CLAUDE_CODE_SESSION_ID", "CLAUDE_CONFIG_DIR", "CLAUDE_JOB_DIR", "CLAUDE_EFFORT",
            "CLAUDE_RELAY_STATE_DIR")

# spawnCommand with a kickoff that names the session it came from. The script
# prints the result, or the code and the message of the error.
SPAWN = """
const args = JSON.parse(process.env.SPAWN_ARGS);
let called = 0;
try {
  const out = await lib.spawnCommand({ ...args, kickoff: ({ name, sid }) => {
    called++;
    return `go on, from session ${name} (${sid}).`;
  } });
  console.log(JSON.stringify({ ...out, called }));
} catch (e) {
  console.log(JSON.stringify({ code: e.code, message: e.message, relayError: e instanceof lib.RelayError, called }));
}
"""


@unittest.skipUnless(NODE, "node is not on PATH")
class RelayLib(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)
        self.state_dir = self.tmp / "state"
        self.state_dir.mkdir()
        self.config_dir = self.tmp / "config"
        self.job_dir = self.tmp / "job"
        self.job_dir.mkdir()

    def node(self, body, env=None):
        script = f"import * as lib from {json.dumps(LIB.as_uri())};\n{body}"
        base = {k: v for k, v in os.environ.items() if k not in ENV_KEYS}
        base.update({"CLAUDE_CODE_SESSION_ID": "sess-1", "CLAUDE_CONFIG_DIR": str(self.config_dir),
                     "CLAUDE_RELAY_STATE_DIR": str(self.state_dir)})
        base.update(env or {})
        proc = subprocess.run([NODE, "--input-type=module", "-e", script], capture_output=True, text=True,
                              env=base, timeout=30, check=False)
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        return json.loads(proc.stdout)

    def spawn(self, env=None, **args):
        return self.node(SPAWN, env={"SPAWN_ARGS": json.dumps(args), **(env or {})})

    def job(self, name, flags):
        (self.job_dir / "state.json").write_text(json.dumps({"name": name, "respawnFlags": flags,
                                                             "sessionId": "job-sess"}), encoding="utf-8")
        return {"CLAUDE_JOB_DIR": str(self.job_dir)}

    def hook_state(self, value):
        (self.state_dir / "monet-relay-sess-1.json").write_text(json.dumps(value), encoding="utf-8")

    def transcript(self, mode):
        path = self.config_dir / "projects" / "-demo" / "sess-1.jsonl"
        path.parent.mkdir(parents=True, exist_ok=True)
        rows = [{"type": "agent-name", "agentName": "from transcript"},
                {"type": "user", "isSidechain": False, "permissionMode": mode, "message": {"content": "hi"}},
                {"type": "assistant", "isSidechain": False, "message": {"model": "claude-sonnet-5-5"}}]
        path.write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")
        return path

    def test_spawn_command_from_a_job(self):
        env = self.job("relay demo 4", ["--name", "relay demo 4", "--permission-mode", "auto",
                                        "--plugin-dir", "/opt/my plugins", "--model", "opus",
                                        "--session-id", "old", "--continue", "--resume=old", "--effort=max"])
        self.hook_state({"permissionMode": "acceptEdits"})
        out = self.spawn(env={**env, "CLAUDE_EFFORT": "low"}, fallbackName="unused")
        self.assertEqual(out, {
            "command": "claude --bg --name 'relay demo 5' --plugin-dir '/opt/my plugins' --model opus "
                       "--effort=max --permission-mode acceptEdits "
                       "'go on, from session relay demo 4 (sess-1).'",
            "name": "relay demo 4", "sid": "sess-1", "called": 1})

    def test_spawn_command_without_a_job(self):
        # No job and no transcript: the fallback name, and the effort of the environment.
        out = self.spawn(env={"CLAUDE_EFFORT": "high"}, fallbackName="pr it's", mode="plan")
        self.assertEqual(out["command"], "claude --bg --name 'pr it'\\''s 2' --effort high --permission-mode plan "
                                         "'go on, from session pr it'\\''s (sess-1).'")
        self.assertEqual((out["name"], out["sid"]), ("pr it's", "sess-1"))
        # With no session id, the sid comes from the job.
        out = self.spawn(env={**self.job("j", []), "CLAUDE_CODE_SESSION_ID": ""}, fallbackName="f", mode="plan")
        self.assertEqual((out["name"], out["sid"]), ("j", "job-sess"))

    def test_spawn_command_mode_order(self):
        transcript = self.transcript("manual")
        env = self.job("demo", ["--permission-mode", "plan"])
        self.hook_state({"permissionMode": "auto"})
        mode = lambda out: out["command"].split(" --permission-mode ")[1].split(" ")[0]
        self.assertEqual(mode(self.spawn(env=env, fallbackName="f", mode="dontAsk")), "dontAsk")
        self.assertEqual(mode(self.spawn(env=env, fallbackName="f")), "auto")
        self.hook_state({"permissionMode": ""})
        self.assertEqual(mode(self.spawn(env=env, fallbackName="f")), "plan")
        out = self.spawn(fallbackName="f")
        self.assertEqual(mode(out), "manual")
        # The transcript also gives the name and the model, as an alias.
        self.assertTrue(out["command"].startswith("claude --bg --name 'from transcript 2' --model sonnet "),
                        out["command"])
        # An explicit transcript path wins over the one of the session id.
        other = self.tmp / "other.jsonl"
        other.write_text(json.dumps({"type": "user", "permissionMode": "bypassPermissions"}) + "\n",
                         encoding="utf-8")
        self.assertEqual(mode(self.spawn(fallbackName="f", transcript=str(other))), "bypassPermissions")
        self.assertTrue(transcript.exists())

    def test_spawn_command_without_a_mode(self):
        out = self.spawn(env=self.job("demo", ["--model", "opus"]), fallbackName="f")
        self.assertEqual(out, {"code": 2, "message": "relay: no permission mode found for this session, "
                                                     "so pass --mode <mode>", "relayError": True, "called": 0})

    def test_read_json_of_no_object_is_empty(self):
        cases = {"five": "5", "text": '"x"', "list": "[1]", "null": "null", "broken": "{", "obj": '{"a": 1}'}
        for name, text in cases.items():
            (self.tmp / f"{name}.json").write_text(text, encoding="utf-8")
        out = self.node(f"const dir = {json.dumps(str(self.tmp))};\n"
                        f"console.log(JSON.stringify(Object.fromEntries({json.dumps(list(cases))}"
                        ".map(n => [n, lib.readJSON(`${dir}/${n}.json`)]))));")
        self.assertEqual(out, {"five": {}, "text": {}, "list": {}, "null": {}, "broken": {}, "obj": {"a": 1}})
        # mute of a state file that holds a list writes a state that is muted.
        self.hook_state([1])
        self.node("lib.mute(); console.log('null');")
        state = json.loads((self.state_dir / "monet-relay-sess-1.json").read_text(encoding="utf-8"))
        self.assertEqual(state, {"muted": True})

    def test_next_name(self):
        out = self.node("console.log(JSON.stringify(['gang demo', 'gang demo 2', 'v 9', 'x  10', '7', 'a 0']"
                        ".map(lib.nextName)));")
        self.assertEqual(out, ["gang demo 2", "gang demo 3", "v 10", "x  10 2", "7 2", "a 1"])


if __name__ == "__main__":
    unittest.main()
