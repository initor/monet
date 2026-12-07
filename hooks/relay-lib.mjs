// relay-lib.mjs: the paths, the file helpers, and the command builder that the
// handoff relay tools share. It computes the session id, the state dir, and
// the file names by the same rules as hooks/handoff-relay.js, so that a tool
// and the hook always name one file.

import crypto from 'node:crypto';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import readline from 'node:readline';

// Respawn flags that the next session must not reuse: the relay sets its own
// name and mode, and the next session is a new one, not a resumed one.
const DROPPED_WITH_VALUE = ['--name', '-n', '--permission-mode', '--session-id', '--resume', '-r'];
const DROPPED_ALONE = ['--continue', '-c', '--fork-session', '--inherit-permission-mode'];
const MODEL_ALIASES = ['opus', 'sonnet', 'haiku', 'fable'];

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

// readJSON returns the object in a file, or {} when it is missing, broken, or
// holds no plain object (a number, a string, null, or an array).
export function readJSON(file) {
  let value;
  try { value = JSON.parse(fs.readFileSync(file, 'utf8')); } catch (e) { return {}; }
  return value && typeof value === 'object' && !Array.isArray(value) ? value : {};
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

// transcriptPath returns `transcript` when it is given, else the transcript of
// this session under <config dir>/projects/*/, where the config dir is
// CLAUDE_CONFIG_DIR, else .claude in the home dir. It throws a RelayError with
// code 2 when there is no such file.
export function transcriptPath({ transcript } = {}) {
  if (transcript) {
    if (!fs.existsSync(transcript)) throw new RelayError(2, `relay: no transcript at ${transcript}`);
    return transcript;
  }
  const sid = sessionId();
  const projects = path.join(process.env.CLAUDE_CONFIG_DIR || path.join(os.homedir(), '.claude'), 'projects');
  if (sid && fs.existsSync(projects)) {
    for (const dir of fs.readdirSync(projects)) {
      const file = path.join(projects, dir, `${sid}.jsonl`);
      if (fs.existsSync(file)) return file;
    }
  }
  throw new RelayError(2, `relay: no transcript for session ${sid || '(CLAUDE_CODE_SESSION_ID is not set)'} under ${projects}`);
}

// entries streams the parsed lines of a transcript, so that a large one
// never sits in memory as a whole.
export async function* entries(file) {
  const lines = readline.createInterface({ input: fs.createReadStream(file, { encoding: 'utf8' }), crlfDelay: Infinity });
  for await (const line of lines) {
    if (!line) continue;
    let e;
    try { e = JSON.parse(line); } catch (err) { continue; }
    if (e && typeof e === 'object') yield e;
  }
}

// newestFields returns the newest agentName, customTitle, permissionMode, and
// main-chain model of a transcript, or {} with no file.
export async function newestFields(file) {
  const out = {};
  if (!file) return out;
  for await (const e of entries(file)) {
    for (const k of ['agentName', 'customTitle', 'permissionMode']) {
      if (typeof e[k] === 'string' && e[k]) out[k] = e[k];
    }
    const model = e.type === 'assistant' && !e.isSidechain && e.message && e.message.model;
    if (typeof model === 'string' && model && !model.startsWith('<')) out.model = model;
  }
  return out;
}

export function shellQuote(s) {
  return `'${String(s).replace(/'/g, "'\\''")}'`;
}

// token quotes a shell word only when it needs quotes.
export function token(s) {
  return /^[A-Za-z0-9._=-]+$/.test(s) ? s : shellQuote(s);
}

// nextName raises a trailing number by one, or adds " 2".
export function nextName(name) {
  const m = /^(.*\S) (\d+)$/.exec(name);
  return m ? `${m[1]} ${Number(m[2]) + 1}` : `${name} 2`;
}

// flagValue returns the value of a flag, given as `name value` or
// `name=value`, or ''.
export function flagValue(flags, name) {
  const i = flags.indexOf(name);
  if (i >= 0 && i + 1 < flags.length) return flags[i + 1];
  const joined = flags.find(f => f.startsWith(`${name}=`));
  return joined ? joined.slice(name.length + 1) : '';
}

// carriedFlags keeps the respawn flags of the job that the next session
// needs, such as --model and --plugin-dir.
export function carriedFlags(flags) {
  const kept = [];
  for (let i = 0; i < flags.length; i++) {
    if (DROPPED_WITH_VALUE.includes(flags[i])) { i++; continue; }
    if (DROPPED_ALONE.includes(flags[i])) continue;
    if ([...DROPPED_WITH_VALUE, ...DROPPED_ALONE].some(f => flags[i].startsWith(`${f}=`))) continue;
    kept.push(flags[i]);
  }
  return kept;
}

// modelAlias turns a model id such as claude-opus-5-5 into its alias.
export function modelAlias(id) {
  return MODEL_ALIASES.find(a => id.includes(`-${a}-`) || id === a) || id;
}

// spawnCommand builds the claude --bg command that starts the next session of
// this one, from CLAUDE_JOB_DIR/state.json, the hook state, and the transcript.
// The permission mode is `mode`, else that of the hook state, else that of the
// respawn flags of the job, else that of the transcript, and it throws a
// RelayError with code 2 when no source has one. `name` is the name of this
// session (that of the job, else of the transcript, else `fallbackName`), and
// the command names the next session nextName(name). `sid` is the id of this
// session. `kickoff({name, sid})` returns the prompt of the next session; it
// is called only when a mode is found.
export async function spawnCommand({ kickoff, fallbackName, mode, transcript }) {
  const job = process.env.CLAUDE_JOB_DIR ? readJSON(path.join(process.env.CLAUDE_JOB_DIR, 'state.json')) : {};
  let file = '';
  try { file = transcriptPath({ transcript }); } catch (e) { if (!(e instanceof RelayError)) throw e; }
  const seen = await newestFields(file);
  const state = statePath() ? readJSON(statePath()) : {};
  const flags = Array.isArray(job.respawnFlags) ? job.respawnFlags.map(String) : [];
  const chosen = mode || (typeof state.permissionMode === 'string' && state.permissionMode) ||
    flagValue(flags, '--permission-mode') || seen.permissionMode || '';
  if (!chosen) throw new RelayError(2, 'relay: no permission mode found for this session, so pass --mode <mode>');

  const name = (typeof job.name === 'string' && job.name) || seen.agentName || seen.customTitle || fallbackName;
  const sid = sessionId() || (typeof job.sessionId === 'string' && job.sessionId) || 'unknown';
  const text = kickoff({ name, sid });
  const parts = ['claude', '--bg', '--name', shellQuote(nextName(name)), ...carriedFlags(flags).map(token)];
  if (!flagValue(flags, '--effort') && process.env.CLAUDE_EFFORT) parts.push('--effort', token(process.env.CLAUDE_EFFORT));
  if (!flagValue(flags, '--model') && seen.model) parts.push('--model', token(modelAlias(seen.model)));
  parts.push('--permission-mode', token(chosen));
  parts.push(shellQuote(text));
  return { command: parts.join(' '), name, sid };
}
