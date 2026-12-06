// relay-lib.mjs: the paths and the file helpers that the handoff relay tools
// share. It computes the session id, the state dir, and the file names by the
// same rules as hooks/handoff-relay.js, so that a tool and the hook always
// name one file.

import crypto from 'node:crypto';
import fs from 'node:fs';
import path from 'node:path';

// RelayError carries the exit code of the tool: 2 for a bad input, 3 for any
// other failure.
export class RelayError extends Error {
  constructor(code, message) {
    super(message);
    this.code = code;
  }
}

// sessionId is CLAUDE_CODE_SESSION_ID, or '' when it is unset or could name a
// file outside the state dir.
export function sessionId() {
  const sid = process.env.CLAUDE_CODE_SESSION_ID || '';
  return sid && !/[/\\]|\.\./.test(sid) ? sid : '';
}

// stateDir is CLAUDE_RELAY_STATE_DIR, else /tmp.
export function stateDir() {
  return process.env.CLAUDE_RELAY_STATE_DIR || '/tmp';
}

// statePath is the hook state file of this session, or '' with no session id.
export function statePath() {
  const sid = sessionId();
  return sid ? path.join(stateDir(), `monet-relay-${sid}.json`) : '';
}

// sessionConfigPath is the per-session config file of this session, or ''
// with no session id.
export function sessionConfigPath() {
  const sid = sessionId();
  return sid ? path.join(stateDir(), `monet-relay-${sid}.config.json`) : '';
}

// readJSON returns the object in a file, or {} when it is missing or broken.
export function readJSON(file) {
  try { return JSON.parse(fs.readFileSync(file, 'utf8')) || {}; } catch (e) { return {}; }
}

// writeJSONAtomic writes a new file in the dir of `file`, with mode 0600, and
// renames it over `file`. The result is a regular file that only its owner can
// read or write, and a reader never sees half of it.
export function writeJSONAtomic(file, value) {
  const tmp = `${file}.${process.pid}.${crypto.randomBytes(4).toString('hex')}.tmp`;
  try {
    fs.writeFileSync(tmp, JSON.stringify(value), { mode: 0o600, flag: 'wx' });
    fs.renameSync(tmp, file);
  } catch (e) {
    fs.rmSync(tmp, { force: true });
    throw e;
  }
}

// mute marks the hook state of this session as muted, keeps its other
// fields, and returns the state path.
export function mute() {
  const file = statePath();
  if (!file) throw new RelayError(2, 'relay: CLAUDE_CODE_SESSION_ID is not set, so this session has no hook state to mute');
  const state = readJSON(file);
  state.muted = true;
  writeJSONAtomic(file, state);
  return file;
}
