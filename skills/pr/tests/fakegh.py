"""A fake `gh` for the tests of skills/pr/scripts/pr.mjs. It is a helper, not a test module.

install() writes an executable `gh` into <tmp>/bin. The tests put that dir first on PATH, so no test
reaches the real gh or a real PR. Each call is matched against the routes, and its argv (without the
program name) is appended to <FAKE_GH_DIR>/calls.jsonl.
"""
import json
import os
import stat
from pathlib import Path

SCRIPT = '''#!/usr/bin/env python3
import json
import os
import sys

home = os.environ["FAKE_GH_DIR"]
argv = sys.argv[1:]
with open(os.path.join(home, "calls.jsonl"), "a", encoding="utf-8") as fh:
    fh.write(json.dumps(argv) + "\\n")
joined = " ".join(argv)
routes_file = os.path.join(home, "routes.json")
with open(routes_file, encoding="utf-8") as fh:
    routes = json.load(fh)
for route in routes:
    if route["match"] in joined and not route.get("used"):
        if route.get("once"):
            route["used"] = True
            with open(routes_file, "w", encoding="utf-8") as fh:
                json.dump(routes, fh)
        sys.stdout.write(route.get("stdout", ""))
        sys.exit(route.get("code", 0))
sys.stderr.write("fake gh: no route for: " + joined + "\\n")
sys.exit(97)
'''


def install(tmp, routes):
    """Write the fake gh under `tmp`, and return the env additions (PATH, FAKE_GH_DIR).

    A route is {"match": <substring of the joined argv>, "stdout": <text>, "code": <exit code>}.
    The first match wins, and a route with "once": true is used one time. A call that no route
    matches exits 97 with its argv on stderr.
    """
    tmp = Path(tmp)
    bin_dir = tmp / 'bin'
    home = tmp / 'fakegh'
    bin_dir.mkdir(parents=True, exist_ok=True)
    home.mkdir(parents=True, exist_ok=True)
    (home / 'routes.json').write_text(json.dumps(routes), encoding='utf-8')
    (home / 'calls.jsonl').write_text('', encoding='utf-8')
    gh = bin_dir / 'gh'
    gh.write_text(SCRIPT, encoding='utf-8')
    gh.chmod(gh.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return {'PATH': str(bin_dir) + os.pathsep + os.environ.get('PATH', ''), 'FAKE_GH_DIR': str(home)}


def calls(tmp):
    """Return the argv lists (without the program name) of every call so far, oldest first."""
    text = (Path(tmp) / 'fakegh' / 'calls.jsonl').read_text(encoding='utf-8')
    return [json.loads(line) for line in text.splitlines() if line]
