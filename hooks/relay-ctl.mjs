#!/usr/bin/env node
// relay-ctl.mjs: arms, disarms, and mutes the handoff relay for this session.
//
//   node relay-ctl.mjs arm --procedure <abs path> [--threshold-pct <n>] [--window-tokens <n>]
//   node relay-ctl.mjs disarm
//   node relay-ctl.mjs mute
//
// arm writes the per-session config that hooks/handoff-relay.js reads, in the
// state dir, with only the keys it was given. The hook then relays this
// session in any folder, with no .claude/handoff-relay.json. disarm removes
// that file, and succeeds when it is absent. mute marks the hook state of this
// session as muted. Each verb prints "relay: <armed|disarmed|muted> <file>".
//
// CLAUDE_CODE_SESSION_ID names the session. The state dir is
// CLAUDE_RELAY_STATE_DIR, else /tmp. Exit 2 means a usage error, no session
// id, a relative procedure, or a procedure file that does not exist. Exit 3
// means any other failure.

import fs from 'node:fs';
import path from 'node:path';
import { RelayError, mute, sessionConfigPath, writeJSONAtomic } from './relay-lib.mjs';

const USAGE = 'usage: relay-ctl.mjs arm --procedure <abs path> [--threshold-pct <n>] [--window-tokens <n>]\n' +
  '       relay-ctl.mjs disarm\n' +
  '       relay-ctl.mjs mute';
const ARM_FLAGS = { '--procedure': 'procedure', '--threshold-pct': 'threshold_pct', '--window-tokens': 'window_tokens' };
const NUMBERS = ['threshold_pct', 'window_tokens'];

// parseArgs returns the verb and the flags of `arm`, as config keys. Only
// `arm` takes flags.
function parseArgs(argv) {
  const [verb, ...rest] = argv;
  const flags = {};
  for (let i = 0; i < rest.length; i++) {
    const key = verb === 'arm' ? ARM_FLAGS[rest[i]] : undefined;
    if (!key || i + 1 >= rest.length) throw new RelayError(2, USAGE);
    flags[key] = rest[++i];
  }
  for (const key of NUMBERS) {
    if (key in flags) {
      const n = Number(flags[key]);
      if (!flags[key].trim() || !Number.isFinite(n) || n <= 0) throw new RelayError(2, USAGE);
      flags[key] = n;
    }
  }
  return { verb, flags };
}

function sessionConfigOrFail() {
  const file = sessionConfigPath();
  if (!file) throw new RelayError(2, 'relay: CLAUDE_CODE_SESSION_ID is not set, so this session has no relay config');
  return file;
}

function arm(flags) {
  if (!flags.procedure) throw new RelayError(2, USAGE);
  const file = sessionConfigOrFail();
  if (!path.isAbsolute(flags.procedure)) {
    throw new RelayError(2, `relay: the procedure must be an absolute path, not ${flags.procedure}`);
  }
  let isFile = false;
  try { isFile = fs.statSync(flags.procedure).isFile(); } catch (e) { isFile = false; }
  if (!isFile) throw new RelayError(2, `relay: no procedure file at ${flags.procedure}`);
  writeJSONAtomic(file, flags);
  return `relay: armed ${file}`;
}

function disarm() {
  const file = sessionConfigOrFail();
  fs.rmSync(file, { force: true });
  return `relay: disarmed ${file}`;
}

try {
  const { verb, flags } = parseArgs(process.argv.slice(2));
  let out;
  if (verb === 'arm') out = arm(flags);
  else if (verb === 'disarm') out = disarm();
  else if (verb === 'mute') out = `relay: muted ${mute()}`;
  else throw new RelayError(2, USAGE);
  console.log(out);
} catch (e) {
  if (e instanceof RelayError) {
    process.stderr.write(`${e.message}\n`);
    process.exit(e.code);
  }
  process.stderr.write(`relay: ${e && e.message ? e.message : e}\n`);
  process.exit(3);
}
