#!/usr/bin/env node
// pr.mjs: owns the review state of one PR on disk, for the pr skill.
//
//   node pr.mjs dir --url <pr-url> --data-dir <path>
//   node pr.mjs init --dir <d> --url <u> --skill-dir <path> [--confirm] [--html]
//                    [--domain <t>] [--agents <n>] [--model <m>]
//   node pr.mjs status --dir <d>
//   node pr.mjs set --dir <d> [--status <s> [--reason <text>]] [--sampled <true|false>]
//                   [--domain <t>] [--skill-dir <path>]
//   node pr.mjs thread set --dir <d> --thread <id> --status <s> [--seen <comment id>]
//   node pr.mjs decide --dir <d> --text-file <file> [--thread <id>]
//
// The state is <d>/state.json (version 1). Each write is a rename of a temp file
// in the same dir. init reads the login of this account and the author of the
// PR with gh, and makes this session the driver. MONET_PR_NOW (an ISO time)
// replaces the system clock, and CLAUDE_CODE_SESSION_ID names this session.
//
// Exit codes: 0 done. 2 usage error or a missing input (also: no session id).
// 3 any other failure.

import { execFileSync } from 'node:child_process';
import fs from 'node:fs';
import path from 'node:path';
import { RelayError, readJSON, sessionId, writeJSONAtomic } from '../../../hooks/relay-lib.mjs';

const USAGE = [
  'usage: pr.mjs dir --url <pr-url> --data-dir <path>',
  '       pr.mjs init --dir <d> --url <u> --skill-dir <path> [--confirm] [--html] [--domain <t>] [--agents <n>] [--model <m>]',
  '       pr.mjs status --dir <d>',
  '       pr.mjs set --dir <d> [--status <s> [--reason <text>]] [--sampled <true|false>] [--domain <t>] [--skill-dir <path>]',
  '       pr.mjs thread set --dir <d> --thread <id> --status <s> [--seen <comment id>]',
  '       pr.mjs decide --dir <d> --text-file <file> [--thread <id>]',
].join('\n');
const PR_URL = /github\.com\/([^/]+)\/([^/]+)\/pull\/(\d+)/;
const STATUSES = ['reviewing', 'watching', 'waiting-owner', 'approved', 'done'];
const THREAD_STATUSES = ['open', 'fixed', 'accepted', 'pushed-back', 'escalated'];
const ARRAYS = ['rounds', 'threads', 'replies', 'decisions'];

// FLAGS maps each verb to the value flags it takes, and to the switches that
// take no value.
const FLAGS = {
  dir: { values: ['url', 'data-dir'], switches: [] },
  init: { values: ['dir', 'url', 'skill-dir', 'domain', 'agents', 'model'], switches: ['confirm', 'html'] },
  status: { values: ['dir'], switches: [] },
  set: { values: ['dir', 'status', 'reason', 'sampled', 'domain', 'skill-dir'], switches: [] },
  'thread set': { values: ['dir', 'thread', 'status', 'seen'], switches: [] },
  decide: { values: ['dir', 'text-file', 'thread'], switches: [] },
};

function usageError(message) {
  return new RelayError(2, message ? `pr: ${message}` : USAGE);
}

// parseArgs returns the verb and its flags. A switch is true, and a value flag
// is the next argument, whatever it holds.
function parseArgs(argv) {
  let verb = argv[0];
  let rest = argv.slice(1);
  if (verb === 'thread') {
    verb = `thread ${rest[0]}`;
    rest = rest.slice(1);
  }
  const spec = FLAGS[verb];
  if (!spec) throw usageError();
  const flags = {};
  for (let i = 0; i < rest.length; i++) {
    const name = rest[i].startsWith('--') ? rest[i].slice(2) : '';
    if (spec.switches.includes(name)) flags[name] = true;
    else if (spec.values.includes(name) && i + 1 < rest.length) flags[name] = rest[++i];
    else throw usageError();
  }
  return { verb, flags };
}

function need(flags, ...names) {
  for (const name of names) {
    if (flags[name] === undefined) throw usageError(`--${name} is required`);
  }
}

// now is MONET_PR_NOW when set, else the system clock, as an ISO string.
function now() {
  const fixed = process.env.MONET_PR_NOW;
  if (fixed === undefined) return new Date().toISOString();
  if (Number.isNaN(Date.parse(fixed))) throw usageError(`MONET_PR_NOW is not a time: ${fixed}`);
  return fixed;
}

// utcStamp turns an ISO time into 20261205T100000Z.
function utcStamp(iso) {
  return new Date(iso).toISOString().replace(/[-:]/g, '').replace(/\.\d+/, '');
}

function parseUrl(url) {
  const m = PR_URL.exec(url || '');
  if (!m) throw usageError(`not a GitHub PR URL: ${url}`);
  return { owner: m[1], repo: m[2], number: Number(m[3]) };
}

// intFlag parses a whole number of at least `min`.
function intFlag(flags, name, min) {
  const text = flags[name];
  if (!/^\d+$/.test(text) || Number(text) < min) throw usageError(`--${name} must be a whole number of ${min} or more`);
  return Number(text);
}

function gh(args) {
  try {
    return execFileSync('gh', args, { encoding: 'utf8', stdio: ['ignore', 'pipe', 'pipe'], timeout: 60000 });
  } catch (e) {
    const why = (e.stderr && String(e.stderr).trim()) || e.message;
    throw new RelayError(3, `pr: gh ${args.join(' ')} failed: ${why}`);
  }
}

function stateFile(dir) {
  return path.join(path.resolve(dir), 'state.json');
}

// loadState returns the state in <dir>, or throws: exit 2 when there is no
// state file, exit 3 when it is not a version 1 state.
function loadState(dir) {
  const file = stateFile(dir);
  if (!fs.existsSync(file)) throw usageError(`no state at ${file}`);
  const state = readJSON(file);
  const plain = state && typeof state === 'object' && !Array.isArray(state);
  if (!plain || state.version !== 1 || ARRAYS.some((k) => !Array.isArray(state[k]))) {
    throw new RelayError(3, `pr: ${file} is not a version 1 state`);
  }
  return state;
}

function saveState(dir, state) {
  writeJSONAtomic(stateFile(dir), state);
}

function findThread(state, id) {
  const thread = state.threads.find((t) => t.id === id);
  if (!thread) throw usageError(`no thread ${id} in the state`);
  return thread;
}

function oneOf(value, allowed, what) {
  if (!allowed.includes(value)) throw usageError(`${what} must be one of ${allowed.join(', ')}`);
  return value;
}

function cmdDir(flags) {
  need(flags, 'url', 'data-dir');
  const { owner, repo, number } = parseUrl(flags.url);
  return path.join(flags['data-dir'], 'pr', `${owner}-${repo}-${number}`);
}

// moveAside renames an existing state dir to <dir>.<UTC stamp>, with -1, -2,
// and so on when that name is taken.
function moveAside(dir, iso) {
  if (!fs.existsSync(dir)) return;
  const base = `${dir}.${utcStamp(iso)}`;
  let target = base;
  for (let n = 1; fs.existsSync(target); n++) target = `${base}-${n}`;
  fs.renameSync(dir, target);
}

function cmdInit(flags) {
  need(flags, 'dir', 'url', 'skill-dir');
  const sid = sessionId();
  if (!sid) throw usageError('CLAUDE_CODE_SESSION_ID is not set, so this session cannot drive a review');
  const { owner, repo, number } = parseUrl(flags.url);
  const agents = flags.agents === undefined ? 3 : intFlag(flags, 'agents', 1);
  if (flags.model === '') throw usageError('--model is empty');
  const at = now();
  const me = gh(['api', 'user', '--jq', '.login']).trim();
  if (!me) throw new RelayError(3, 'pr: gh returned no login for this account');
  const view = gh(['pr', 'view', String(number), '--repo', `${owner}/${repo}`, '--json', 'author']);
  let author = '';
  try { author = JSON.parse(view).author.login; } catch (e) { author = ''; }
  if (typeof author !== 'string' || !author) throw new RelayError(3, `pr: gh returned no author for ${owner}/${repo}#${number}`);
  const dir = path.resolve(flags.dir);
  moveAside(dir, at);
  fs.mkdirSync(dir, { recursive: true, mode: 0o700 });
  saveState(dir, {
    version: 1,
    pr: { owner, repo, number, url: `https://github.com/${owner}/${repo}/pull/${number}`, author },
    me,
    mode: { confirm: flags.confirm === true, html: flags.html === true },
    config: { domain: flags.domain || '', agents, model: flags.model || 'opus' },
    skill_dir: flags['skill-dir'],
    driver: { session: sid, name: '', at },
    origin_session: sid,
    status: 'reviewing',
    reason: '',
    sampled: false,
    reviewed_head: '',
    last_event_at: at,
    rounds: [],
    threads: [],
    replies: [],
    decisions: [],
  });
  return `state ${stateFile(dir)}`;
}

function cmdStatus(flags) {
  need(flags, 'dir');
  const s = loadState(flags.dir);
  const count = (status) => s.threads.filter((t) => t.status === status).length;
  const driver = s.driver ? `${s.driver.session}${s.driver.name ? ` ${s.driver.name}` : ''}` : 'none';
  return [
    `pr ${s.pr.owner}/${s.pr.repo}#${s.pr.number} ${s.pr.url}`,
    `status ${s.status}${s.reason ? ` (${s.reason})` : ''}`,
    `driver ${driver}`,
    `mode confirm=${s.mode.confirm} html=${s.mode.html}`,
    `head ${s.reviewed_head || 'none'}`,
    `rounds ${s.rounds.length}`,
    `threads ${THREAD_STATUSES.map((k) => `${k}=${count(k)}`).join(' ')}`,
  ].join('\n');
}

// cmdSet applies every given flag, or none of them when one is bad. A new
// status replaces the reason, so that a stale reason never stays.
function cmdSet(flags) {
  need(flags, 'dir');
  if (flags.status === undefined && flags.reason !== undefined) throw usageError('--reason needs --status');
  const names = ['status', 'sampled', 'domain', 'skill-dir'];
  if (!names.some((n) => flags[n] !== undefined)) throw usageError('nothing to set');
  const state = loadState(flags.dir);
  if (flags.status !== undefined) {
    state.status = oneOf(flags.status, STATUSES, '--status');
    state.reason = flags.reason || '';
  }
  if (flags.sampled !== undefined) state.sampled = oneOf(flags.sampled, ['true', 'false'], '--sampled') === 'true';
  if (flags.domain !== undefined) state.config.domain = flags.domain;
  if (flags['skill-dir'] !== undefined) state.skill_dir = flags['skill-dir'];
  saveState(flags.dir, state);
  return '';
}

function cmdThreadSet(flags) {
  need(flags, 'dir', 'thread', 'status');
  const id = intFlag(flags, 'thread', 0);
  const status = oneOf(flags.status, THREAD_STATUSES, '--status');
  const seen = flags.seen === undefined ? undefined : intFlag(flags, 'seen', 0);
  const state = loadState(flags.dir);
  const thread = findThread(state, id);
  thread.status = status;
  if (seen !== undefined) thread.last_reply_seen = seen;
  saveState(flags.dir, state);
  return '';
}

// cmdDecide appends the bytes of the file as the text of a decision, as read.
function cmdDecide(flags) {
  need(flags, 'dir', 'text-file');
  const thread = flags.thread === undefined ? null : intFlag(flags, 'thread', 0);
  let bytes;
  try { bytes = fs.readFileSync(flags['text-file']); } catch (e) { throw usageError(`cannot read ${flags['text-file']}`); }
  let text;
  try { text = new TextDecoder('utf-8', { fatal: true, ignoreBOM: true }).decode(bytes); } catch (e) {
    throw usageError(`${flags['text-file']} is not UTF-8`);
  }
  const state = loadState(flags.dir);
  if (thread !== null) findThread(state, thread);
  state.decisions.push({ at: now(), thread, text });
  saveState(flags.dir, state);
  return '';
}

const VERBS = {
  dir: cmdDir,
  init: cmdInit,
  status: cmdStatus,
  set: cmdSet,
  'thread set': cmdThreadSet,
  decide: cmdDecide,
};

try {
  const { verb, flags } = parseArgs(process.argv.slice(2));
  const out = VERBS[verb](flags);
  if (out) console.log(out);
} catch (e) {
  if (e instanceof RelayError) {
    process.stderr.write(`${e.message}\n`);
    process.exit(e.code);
  }
  process.stderr.write(`pr: ${e && e.message ? e.message : e}\n`);
  process.exit(3);
}
