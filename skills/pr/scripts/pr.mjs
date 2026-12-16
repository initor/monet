#!/usr/bin/env node
// pr.mjs: owns the review state of one PR on disk, for the pr skill.
//
//   node pr.mjs dir --url <pr-url> --data-dir <path>
//   node pr.mjs init --dir <d> --url <u> --skill-dir <path> [--follow] [--confirm] [--html]
//                    [--domain <t>] [--agents <n>] [--model <m>]
//   node pr.mjs status --dir <d>
//   node pr.mjs set --dir <d> [--status <s> [--reason <text>]] [--sampled <true|false>]
//                   [--domain <t>] [--skill-dir <path>] [--reviewed-head <sha>] [--origin]
//   node pr.mjs thread set --dir <d> --thread <id> --status <s> [--seen <comment id>]
//   node pr.mjs decide --dir <d> --text-file <file> [--thread <id>]
//   node pr.mjs ready --dir <d> [--delta-blockers <n>] [--delta-sampled]
//   node pr.mjs post --dir <d> --payload <file> [--delta-blockers <n>] [--delta-sampled] [--confirmed | --post]
//   node pr.mjs reply --dir <d> --thread <id> --body-file <file> [--pushback] [--confirmed]
//   node pr.mjs delta-base --dir <d> --clone <path>
//   node pr.mjs watch --dir <d> [--once] [--quiet <s>] [--max-seconds <s>]
//   node pr.mjs driver show --dir <d>
//   node pr.mjs driver release --dir <d>
//   node pr.mjs driver take --dir <d> [--steal <session id>]
//   node pr.mjs kickoff --dir <d> --handoff <file> [--mode <m>]
//
// The state is <d>/state.json (version 1). Each write is a rename of a temp file
// in the same dir. init reads the login of this account and the author of the
// PR with gh, and makes this session the driver. MONET_PR_NOW (an ISO time)
// replaces the system clock, and CLAUDE_CODE_SESSION_ID names this session.
// post and reply are the only verbs that write to GitHub. init refuses a
// state that is not done (exit 4, `state exists: <status>`).
//
// The driver is the one session that may post. driver take makes this session
// the driver when no session is, or when --steal names the session that is;
// driver release frees it. When another session drives, both exit 4 and print
// `driver <session> <name>` on stderr. kickoff prints the claude --bg command
// that starts the next session of a relay, with a kickoff text that names the
// handoff file.
//
// watch polls the PR, keeps its baseline and pending event lines in
// <d>/watch.json, and appends each line it prints to <d>/events.log. It prints
// only when it exits: the event lines once they settled, DEADLINE, EXPIRED,
// or with --once PENDING. When gh cannot poll 7 days after the last event, it
// prints the pending lines and DEADLINE. For tests only, MONET_PR_POLL_SECONDS
// replaces the sleep between polls, and MONET_PR_TRACE_SLEEP (when set) makes
// watch write `sleep <seconds>` to stderr before each sleep.
//
// Exit codes: 0 done. 2 usage error or a missing input (also: no session id).
// 3 any other failure. 4 this session is not the driver, or the state
// conflicts with the request. 5 gh acts as another account than `me`.
// 6 the PR moved (prints `moved <state> <head>`). 7 a guard
// refused (prints `refused: <reason>`). 8 GitHub rejected the post (prints the
// response body), and nothing was recorded as posted.

import { execFileSync } from 'node:child_process';
import { createHash } from 'node:crypto';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import {
  RelayError, newestFields, readJSON, sessionId, spawnCommand, transcriptPath, writeJSONAtomic,
} from '../../../hooks/relay-lib.mjs';

const USAGE = [
  'usage: pr.mjs dir --url <pr-url> --data-dir <path>',
  '       pr.mjs init --dir <d> --url <u> --skill-dir <path> [--follow] [--confirm] [--html] [--domain <t>] [--agents <n>] [--model <m>]',
  '       pr.mjs status --dir <d>',
  '       pr.mjs set --dir <d> [--status <s> [--reason <text>]] [--sampled <true|false>] [--domain <t>] [--skill-dir <path>] [--reviewed-head <sha>] [--origin]',
  '       pr.mjs thread set --dir <d> --thread <id> --status <s> [--seen <comment id>]',
  '       pr.mjs decide --dir <d> --text-file <file> [--thread <id>]',
  '       pr.mjs ready --dir <d> [--delta-blockers <n>] [--delta-sampled]',
  '       pr.mjs post --dir <d> --payload <file> [--delta-blockers <n>] [--delta-sampled] [--confirmed | --post]',
  '       pr.mjs reply --dir <d> --thread <id> --body-file <file> [--pushback] [--confirmed]',
  '       pr.mjs delta-base --dir <d> --clone <path>',
  '       pr.mjs watch --dir <d> [--once] [--quiet <s>] [--max-seconds <s>]',
  '       pr.mjs driver show --dir <d>',
  '       pr.mjs driver release --dir <d>',
  '       pr.mjs driver take --dir <d> [--steal <session id>]',
  '       pr.mjs kickoff --dir <d> --handoff <file> [--mode <m>]',
].join('\n');
const PR_URL = /github\.com\/([^/]+)\/([^/]+)\/pull\/(\d+)/;
// SAFE_NAME is the form of an owner or a repo that names a folder of the state dir.
const SAFE_NAME = /^[A-Za-z0-9._-]+$/;
const STATUSES = ['reviewing', 'watching', 'waiting-owner', 'approved', 'done'];
const THREAD_STATUSES = ['open', 'fixed', 'accepted', 'pushed-back', 'escalated'];
const ARRAYS = ['rounds', 'threads', 'replies', 'decisions'];

// FLAGS maps each verb to the value flags it takes, and to the switches that
// take no value.
const FLAGS = {
  dir: { values: ['url', 'data-dir'], switches: [] },
  init: { values: ['dir', 'url', 'skill-dir', 'domain', 'agents', 'model'], switches: ['follow', 'confirm', 'html'] },
  status: { values: ['dir'], switches: [] },
  set: { values: ['dir', 'status', 'reason', 'sampled', 'domain', 'skill-dir', 'reviewed-head'], switches: ['origin'] },
  'thread set': { values: ['dir', 'thread', 'status', 'seen'], switches: [] },
  decide: { values: ['dir', 'text-file', 'thread'], switches: [] },
  ready: { values: ['dir', 'delta-blockers'], switches: ['delta-sampled'] },
  post: { values: ['dir', 'payload', 'delta-blockers'], switches: ['delta-sampled', 'confirmed', 'post'] },
  reply: { values: ['dir', 'thread', 'body-file'], switches: ['pushback', 'confirmed'] },
  'delta-base': { values: ['dir', 'clone'], switches: [] },
  watch: { values: ['dir', 'quiet', 'max-seconds'], switches: ['once'] },
  'driver show': { values: ['dir'], switches: [] },
  'driver release': { values: ['dir'], switches: [] },
  'driver take': { values: ['dir', 'steal'], switches: [] },
  kickoff: { values: ['dir', 'handoff', 'mode'], switches: [] },
};
// TWO_WORD_VERBS take a second word, as in `thread set`.
const TWO_WORD_VERBS = ['thread', 'driver'];
const VIEW_FIELDS = 'state,isDraft,headRefOid,author';
const EVENTS = ['APPROVE', 'COMMENT'];
// SEVERITIES are the severity words that SKILL.md gives a draft comment.
const SEVERITIES = ['blocker', 'suggestion', 'nit'];
// SKEW_MS is how far GitHub's clock may lag ours when a crashed round looks for its review.
const SKEW_MS = 5 * 60 * 1000;
// REVIEW_STATES maps each event that post sends to the state GitHub gives the review.
const REVIEW_STATES = { APPROVE: 'APPROVED', COMMENT: 'COMMENTED' };
// MAX_PUSHBACKS is the most replies with --pushback on one thread.
const MAX_PUSHBACKS = 1;
// COMMIT_ID is the form of a reviewed head that delta-base hands to git.
const COMMIT_ID = /^[0-9a-f]{7,64}$/;
// FULL_SHA is the form of a head that set --reviewed-head records.
const FULL_SHA = /^[0-9a-f]{40}$/;

function usageError(message) {
  return new RelayError(2, message ? `pr: ${message}` : USAGE);
}

// Outcome is a stop whose message is the answer on stdout (exit 6, 7, 8).
class Outcome extends RelayError {}

// parseArgs returns the verb and its flags. A switch is true, and a value flag
// is the next argument, whatever it holds.
function parseArgs(argv) {
  let verb = argv[0];
  let rest = argv.slice(1);
  if (TWO_WORD_VERBS.includes(verb)) {
    verb = `${verb} ${rest[0]}`;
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

// parseUrl refuses an owner or a repo that is `.` or `..`, or that holds a
// character outside A-Z a-z 0-9 . _ -, so that no URL leads out of the pr/ folder.
function parseUrl(url) {
  const m = PR_URL.exec(url || '');
  if (!m) throw usageError(`not a GitHub PR URL: ${url}`);
  for (const name of [m[1], m[2]]) {
    if (!SAFE_NAME.test(name) || name === '.' || name === '..') throw usageError(`not a GitHub PR URL: ${url}`);
  }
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

// ghRun runs gh and returns its exit code and output, without throwing.
function ghRun(args) {
  try {
    const stdout = execFileSync('gh', args, { encoding: 'utf8', stdio: ['ignore', 'pipe', 'pipe'], timeout: 60000 });
    return { code: 0, stdout, stderr: '' };
  } catch (e) {
    return { code: typeof e.status === 'number' ? e.status : 1, stdout: String(e.stdout || ''), stderr: String(e.stderr || e.message) };
  }
}

// parsePages parses the output of `gh api --paginate`: one JSON array, or
// several arrays back to back, one per page. It returns one flat array.
function parsePages(text, what) {
  const items = [];
  let depth = 0;
  let start = -1;
  let inString = false;
  for (let i = 0; i < text.length; i++) {
    const ch = text[i];
    if (inString) {
      if (ch === '\\') i++;
      else if (ch === '"') inString = false;
    } else if (ch === '"') inString = true;
    else if (ch === '[' || ch === '{') {
      if (depth++ === 0) start = i;
    } else if (ch === ']' || ch === '}') {
      if (--depth === 0) {
        let page;
        try { page = JSON.parse(text.slice(start, i + 1)); } catch (e) { page = null; }
        if (!Array.isArray(page)) throw new RelayError(3, `pr: gh returned no list of ${what}`);
        items.push(...page);
      }
    } else if (depth === 0 && !/\s/.test(ch)) throw new RelayError(3, `pr: gh returned no list of ${what}`);
  }
  if (depth !== 0) throw new RelayError(3, `pr: gh returned no list of ${what}`);
  return items;
}

function stateFile(dir) {
  return path.join(path.resolve(dir), 'state.json');
}

// loadState returns the state in <dir>, or throws: exit 2 when there is no
// state file, exit 3 when it is not a version 1 state or names no PR (an
// object with a string owner and repo, and a whole number of 1 or more).
function loadState(dir) {
  const file = stateFile(dir);
  if (!fs.existsSync(file)) throw usageError(`no state at ${file}`);
  const state = readJSON(file);
  const plain = state && typeof state === 'object' && !Array.isArray(state);
  if (!plain || state.version !== 1 || ARRAYS.some((k) => !Array.isArray(state[k]))) {
    throw new RelayError(3, `pr: ${file} is not a version 1 state`);
  }
  const { pr } = state;
  const named = pr && typeof pr === 'object' && !Array.isArray(pr) && typeof pr.owner === 'string'
    && typeof pr.repo === 'string' && Number.isSafeInteger(pr.number) && pr.number > 0;
  if (!named) throw new RelayError(3, `pr: ${file} has no valid pr`);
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

// needSession returns the id of this session, or throws exit 2 when it is not set.
function needSession() {
  const sid = sessionId();
  if (!sid) throw usageError('CLAUDE_CODE_SESSION_ID is not set, so this session cannot drive a review');
  return sid;
}

// cmdDir prints <data dir>/pr/<owner>/<repo>/<number> as an absolute path. A
// leading `~` or `~/` of the data dir is the home dir.
function cmdDir(flags) {
  need(flags, 'url', 'data-dir');
  const { owner, repo, number } = parseUrl(flags.url);
  let data = flags['data-dir'];
  if (data === '~' || data.startsWith('~/')) data = path.join(os.homedir(), data.slice(1));
  return path.resolve(data, 'pr', owner, repo, String(number));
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

// oldStatus returns the status of the state in <dir>, 'unreadable' when its
// state file is not a version 1 state with a known status, or null when there
// is no state file.
function oldStatus(dir) {
  if (!fs.existsSync(stateFile(dir))) return null;
  try {
    const { status } = loadState(dir);
    return STATUSES.includes(status) ? status : 'unreadable';
  } catch (e) {
    if (e instanceof RelayError) return 'unreadable';
    throw e;
  }
}

// cmdInit writes a fresh state. A done state is moved aside first; any other
// state, also one that cannot be read, is exit 4. A dir with no state file is
// used as it is.
function cmdInit(flags) {
  need(flags, 'dir', 'url', 'skill-dir');
  const sid = needSession();
  const { owner, repo, number } = parseUrl(flags.url);
  const agents = flags.agents === undefined ? 3 : intFlag(flags, 'agents', 1);
  if (flags.model === '') throw usageError('--model is empty');
  const at = now();
  const dir = path.resolve(flags.dir);
  const old = oldStatus(dir);
  if (old !== null && old !== 'done') throw new RelayError(4, `state exists: ${old}`);
  const me = gh(['api', 'user', '--jq', '.login']).trim();
  if (!me) throw new RelayError(3, 'pr: gh returned no login for this account');
  const view = gh(['pr', 'view', String(number), '--repo', `${owner}/${repo}`, '--json', 'author']);
  let author = '';
  try { author = JSON.parse(view).author.login; } catch (e) { author = ''; }
  if (typeof author !== 'string' || !author) throw new RelayError(3, `pr: gh returned no author for ${owner}/${repo}#${number}`);
  if (old === 'done') moveAside(dir, at);
  fs.mkdirSync(dir, { recursive: true, mode: 0o700 });
  saveState(dir, {
    version: 1,
    pr: { owner, repo, number, url: `https://github.com/${owner}/${repo}/pull/${number}`, author },
    me,
    mode: { follow: flags.follow === true, confirm: flags.confirm === true, html: flags.html === true },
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
  return [
    `pr ${s.pr.owner}/${s.pr.repo}#${s.pr.number} ${s.pr.url}`,
    `status ${s.status}${s.reason ? ` (${s.reason})` : ''}`,
    driverLine(s.driver),
    `mode confirm=${s.mode.confirm} html=${s.mode.html} follow=${s.mode.follow ?? true}`,
    `head ${s.reviewed_head || 'none'}`,
    `rounds ${s.rounds.length}`,
    `threads ${THREAD_STATUSES.map((k) => `${k}=${count(k)}`).join(' ')}`,
  ].join('\n');
}

// driverLine is `driver <session> <name>`, `driver <session>` when the name
// is empty, or `driver none`.
function driverLine(driver) {
  if (!driver) return 'driver none';
  return `driver ${driver.session}${driver.name ? ` ${driver.name}` : ''}`;
}

// cmdSet applies every given flag, or none of them when one is bad. A new
// status replaces the reason, so that a stale reason never stays. --origin
// makes this session the origin_session, the session of the owner.
function cmdSet(flags) {
  need(flags, 'dir');
  if (flags.status === undefined && flags.reason !== undefined) throw usageError('--reason needs --status');
  const names = ['status', 'sampled', 'domain', 'skill-dir', 'reviewed-head', 'origin'];
  if (!names.some((n) => flags[n] !== undefined)) throw usageError('nothing to set');
  const state = loadState(flags.dir);
  if (flags.status !== undefined) {
    state.status = oneOf(flags.status, STATUSES, '--status');
    state.reason = flags.reason || '';
  }
  if (flags.sampled !== undefined) state.sampled = oneOf(flags.sampled, ['true', 'false'], '--sampled') === 'true';
  if (flags.domain !== undefined) state.config.domain = flags.domain;
  if (flags['skill-dir'] !== undefined) state.skill_dir = flags['skill-dir'];
  if (flags['reviewed-head'] !== undefined) {
    if (!FULL_SHA.test(flags['reviewed-head'])) throw usageError('--reviewed-head must be 40 lowercase hex characters');
    state.reviewed_head = flags['reviewed-head'];
  }
  if (flags.origin === true) state.origin_session = needSession();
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

// readText returns the text of a UTF-8 file, as read. A file that cannot be
// read, or is not UTF-8, is a usage error.
function readText(file) {
  let bytes;
  try { bytes = fs.readFileSync(file); } catch (e) { throw usageError(`cannot read ${file}`); }
  try { return new TextDecoder('utf-8', { fatal: true, ignoreBOM: true }).decode(bytes); } catch (e) {
    throw usageError(`${file} is not UTF-8`);
  }
}

// cmdDecide appends the bytes of the file as the text of a decision, as read.
function cmdDecide(flags) {
  need(flags, 'dir', 'text-file');
  const thread = flags.thread === undefined ? null : intFlag(flags, 'thread', 0);
  const text = readText(flags['text-file']);
  const state = loadState(flags.dir);
  if (thread !== null) findThread(state, thread);
  state.decisions.push({ at: now(), thread, text });
  saveState(flags.dir, state);
  return '';
}

// viewPr reads the live state, draft flag, head, and author of the PR.
function viewPr(state) {
  const { owner, repo, number } = state.pr;
  const text = gh(['pr', 'view', String(number), '--repo', `${owner}/${repo}`, '--json', VIEW_FIELDS]);
  let view;
  try { view = JSON.parse(text); } catch (e) { view = null; }
  if (!view || typeof view.state !== 'string' || typeof view.headRefOid !== 'string') {
    throw new RelayError(3, `pr: gh returned no PR view for ${owner}/${repo}#${number}`);
  }
  return view;
}

// heldReasons lists one reason per entry of <dir>/held.json that holds, in
// file order. The skill writes that file; the script only reads it. No file
// (lstat fails with ENOENT) is no reason; anything else there that is not a
// JSON list, a dangling link too, is one reason. An entry holds unless it is
// an object whose status is `fixed` or `accepted`. A kind, path, or line that
// is not a string or a number prints as `?`, and so does each control
// character in it, so that a reason stays one line.
function heldReasons(dir) {
  const file = path.join(path.resolve(dir), 'held.json');
  try { fs.lstatSync(file); } catch (e) { if (e.code === 'ENOENT') return []; }
  let entries;
  try { entries = JSON.parse(fs.readFileSync(file, 'utf8')); } catch (e) { entries = null; }
  if (!Array.isArray(entries)) return ['held.json unreadable'];
  const show = (v) => (typeof v === 'string' || typeof v === 'number' ? String(v).replace(/[\x00-\x1f\x7f]/g, '?') : '?');
  const reasons = [];
  entries.forEach((e, i) => {
    if (!e || typeof e !== 'object' || Array.isArray(e)) reasons.push(`held entry ${i + 1} unreadable`);
    else if (!['fixed', 'accepted'].includes(e.status)) {
      reasons.push(`held ${show(e.kind)} ${show(e.path)}:${show(e.line)}`);
    }
  });
  return reasons;
}

// holdReasons lists each reason that holds approval, in a fixed order. An
// empty list means the review may approve. An open or pushed-back suggestion
// thread of a round that posted an APPROVE rode in that approval, so it holds
// no later one. An open or pushed-back thread whose severity is not one of
// SEVERITIES holds, as a blocker would.
function holdReasons(state, view, flags) {
  const deltaBlockers = flags['delta-blockers'] === undefined ? 0 : intFlag(flags, 'delta-blockers', 0);
  const reasons = [];
  if (state.sampled) reasons.push('diff sampled');
  if (flags['delta-sampled']) reasons.push('delta sampled');
  if (deltaBlockers > 0) reasons.push(`delta blockers ${deltaBlockers}`);
  if (view.isDraft) reasons.push('draft');
  if (view.author && view.author.login === state.me) reasons.push('author is me');
  const approved = (t) => state.rounds.some((r) => r.n === t.round && r.event === 'APPROVE');
  for (const t of state.threads) {
    if (!['open', 'pushed-back'].includes(t.status)) continue;
    if (!SEVERITIES.includes(t.severity)) reasons.push(`thread ${t.id} unknown severity`);
    else if (t.severity === 'suggestion' && approved(t)) continue;
    else if (['blocker', 'suggestion'].includes(t.severity)) reasons.push(`thread ${t.id} ${t.severity} ${t.status}`);
  }
  for (const t of state.threads) {
    if (t.status === 'escalated') reasons.push(`thread ${t.id} escalated`);
  }
  reasons.push(...heldReasons(flags.dir));
  return reasons;
}

function cmdReady(flags) {
  need(flags, 'dir');
  if (flags['delta-blockers'] !== undefined) intFlag(flags, 'delta-blockers', 0);
  const state = loadState(flags.dir);
  const reasons = holdReasons(state, viewPr(state), flags);
  return reasons.length ? `hold: ${reasons.join('; ')}` : 'ready';
}

// loadPayload reads the payload file: a review body for GitHub and one meta
// entry per comment. Any other shape is a usage error.
function loadPayload(file) {
  let payload;
  try { payload = JSON.parse(fs.readFileSync(file, 'utf8')); } catch (e) { throw usageError(`cannot read the payload ${file}`); }
  const review = payload && payload.review;
  const ok = review && typeof review === 'object' && typeof review.commit_id === 'string' && review.commit_id
    && typeof review.event === 'string' && typeof review.body === 'string' && Array.isArray(review.comments)
    && Array.isArray(payload.meta);
  if (!ok) throw usageError('the payload needs review.commit_id, event, body, comments, and meta');
  if (payload.meta.length !== review.comments.length) {
    throw usageError(`the payload has ${review.comments.length} comments and ${payload.meta.length} meta entries`);
  }
  if (!payload.meta.every((m) => m && typeof m === 'object' && SEVERITIES.includes(m.severity))) {
    throw usageError(`each meta entry needs a severity of ${SEVERITIES.join(', ')}`);
  }
  return payload;
}

// findPosted returns the review of this round that GitHub already holds: by
// `me`, at the commit, with the body and event of `review`, submitted after the
// round began, and not recorded by any round. The start is cut to whole seconds,
// less SKEW_MS, as GitHub keeps seconds.
function findPosted(state, round, review) {
  const { owner, repo, number } = state.pr;
  const text = gh(['api', `repos/${owner}/${repo}/pulls/${number}/reviews`, '--paginate']);
  const since = Math.floor(Date.parse(round.started_at) / 1000) * 1000 - SKEW_MS;
  const recorded = new Set(state.rounds.map((x) => x.review_id).filter((id) => id !== null && id !== undefined));
  return parsePages(text, 'reviews').find((r) => r && r.user && r.user.login === state.me
    && !recorded.has(r.id) && r.state === REVIEW_STATES[review.event]
    && r.commit_id === review.commit_id && typeof r.body === 'string' && sameText(r.body, review.body)
    && typeof r.submitted_at === 'string' && Date.parse(r.submitted_at) >= since) || null;
}

// readSent returns the payload that a round already wrote (and may have
// posted), or null when the round has no review file. A broken file is exit 3.
function readSent(dir, n) {
  const reviewFile = path.join(dir, `round-${n}.review.json`);
  if (!fs.existsSync(reviewFile)) return null;
  try {
    const review = JSON.parse(fs.readFileSync(reviewFile, 'utf8'));
    const { meta } = loadPayload(path.join(dir, `round-${n}.json`));
    if (!review || !Array.isArray(review.comments) || meta.length !== review.comments.length) throw new Error('mismatch');
    return { review, meta };
  } catch (e) {
    throw new RelayError(3, `pr: the files of round ${n} in ${dir} are broken`);
  }
}

// fetchThreads returns one thread per comment of the posted review, with the
// severity of the payload comment that has the same path, line, and body (by
// sameText).
function fetchThreads(state, payload, reviewId, n) {
  const { owner, repo, number } = state.pr;
  const text = gh(['api', `repos/${owner}/${repo}/pulls/${number}/reviews/${reviewId}/comments`, '--paginate']);
  const used = new Set();
  const threads = [];
  for (const c of parsePages(text, 'review comments')) {
    const line = c.line ?? c.original_line ?? null;
    const i = payload.review.comments.findIndex((p, k) => !used.has(k)
      && p.path === c.path && p.line === line && typeof c.body === 'string' && typeof p.body === 'string'
      && sameText(p.body, c.body));
    if (i >= 0) used.add(i);
    threads.push({ id: c.id, path: c.path, line, severity: i >= 0 ? payload.meta[i].severity : null,
      round: n, status: 'open', last_reply_seen: 0, pushbacks: 0 });
  }
  return threads;
}

// guardWrite runs the checks that come before each write to GitHub, in order:
// this session is the driver (exit 4), --confirmed is given under --confirm
// (exit 7), and gh acts as `me` (exit 5).
function guardWrite(state, flags) {
  const sid = sessionId();
  if (!state.driver || !sid || state.driver.session !== sid) {
    throw new RelayError(4, `pr: this session is not the driver of ${state.pr.url}`);
  }
  if (state.mode.confirm && !flags.confirmed) throw new Outcome(7, 'refused: --confirmed is missing under --confirm');
  const login = gh(['api', 'user', '--jq', '.login']).trim();
  if (login !== state.me) throw new RelayError(5, `pr: gh acts as ${login || 'no account'}, not ${state.me}`);
}

// cmdPost posts the payload as one review, after the guards: the driver,
// --confirmed under --confirm, the gh account, the PR head, and the approval
// rules. A round whose post may have reached GitHub adopts that review.
function cmdPost(flags) {
  need(flags, 'dir', 'payload');
  if (flags['delta-blockers'] !== undefined) intFlag(flags, 'delta-blockers', 0);
  const payload = loadPayload(flags.payload);
  const { review } = payload;
  const dir = path.resolve(flags.dir);
  const state = loadState(dir);
  // Reviews saved before the follow flag were all ongoing. A single
  // review never persists permission to post, even across a failed send.
  const single = state.mode.follow === false;
  if (flags.post && (!single || flags.confirmed || state.mode.confirm)) {
    throw new Outcome(7, 'refused: --post conflicts with follow or confirmation');
  }
  if (single) {
    if (!flags.post && !flags.confirmed) throw new Outcome(7, 'refused: need --post or --confirmed');
    if (state.status === 'done' || state.rounds.length) throw new Outcome(7, 'refused: single review already attempted');
    if (review.event !== 'COMMENT' || !review.comments.length || review.comments.length > 15) {
      throw new Outcome(7, 'refused: single review needs a COMMENT with 1 to 15 comments');
    }
  }
  guardWrite(state, flags);
  const view = viewPr(state);
  if (view.state !== 'OPEN' || view.headRefOid !== review.commit_id) {
    throw new Outcome(6, `moved ${view.state} ${view.headRefOid}`);
  }
  const last = state.rounds[state.rounds.length - 1];
  const resume = last !== undefined && (last.review_id === null || last.review_id === undefined);
  const n = resume ? last.n : (last ? last.n + 1 : 1);
  if (review.event === 'APPROVE') {
    const reasons = holdReasons(state, view, flags);
    if (payload.meta.some((m) => m.severity === 'blocker')) reasons.push('a blocker in the review');
    if (n === 1 && payload.meta.some((m) => m.severity === 'suggestion')) reasons.push('a suggestion in round 1');
    if (reasons.length) throw new Outcome(7, `refused: approval held by ${reasons.join('; ')}`);
  }
  if (!EVENTS.includes(review.event)) throw usageError(`the event must be one of ${EVENTS.join(', ')}`);
  const at = now();
  const round = resume ? last : { n, head: review.commit_id, started_at: at, review_id: null, event: null, posted_at: null };
  // A resumed round looks for the review it may have sent: the bytes of its
  // review file when there is one, else the current payload.
  let sent = payload;
  let posted = null;
  if (resume) {
    const saved = readSent(dir, n);
    posted = findPosted(state, last, saved ? saved.review : review);
    if (posted && saved) sent = saved;
  }
  const adopted = posted !== null;
  Object.assign(round, {
    head: sent.review.commit_id,
    delta_blockers: flags['delta-blockers'] === undefined ? 0 : Number(flags['delta-blockers']),
    delta_sampled: flags['delta-sampled'] === true,
  });
  if (!resume) state.rounds.push(round);
  if (!adopted) {
    const reviewFile = path.join(dir, `round-${n}.review.json`);
    writeJSONAtomic(path.join(dir, `round-${n}.json`), payload);
    writeJSONAtomic(reviewFile, review);
    saveState(dir, state);
    const { owner, repo, number } = state.pr;
    const res = ghRun(['api', '--method', 'POST', `repos/${owner}/${repo}/pulls/${number}/reviews`, '--input', reviewFile]);
    if (res.code !== 0) throw new Outcome(8, (res.stdout.trim() || res.stderr.trim() || `gh exited ${res.code}`));
    try { posted = JSON.parse(res.stdout); } catch (e) { posted = null; }
  }
  if (!posted || !Number.isSafeInteger(posted.id) || posted.id <= 0) {
    throw new RelayError(3, `pr: GitHub gave no valid review id: ${JSON.stringify(posted)}`);
  }
  // Only a follow needs thread IDs. A stale read leaves that round open
  // for adoption, but must never prompt another send for a single review.
  if (!single) {
    const threads = fetchThreads(state, sent, posted.id, n);
    if (threads.length !== sent.review.comments.length) {
      throw new RelayError(3, `pr: GitHub gave ${threads.length} comments of review ${posted.id}, and the payload `
        + `has ${sent.review.comments.length}; run post again to read them again`);
    }
    state.threads.push(...threads);
  }
  const { event } = sent.review;
  Object.assign(round, { review_id: posted.id, event, posted_at: adopted ? posted.submitted_at : at });
  state.reviewed_head = sent.review.commit_id;
  state.status = single ? 'done' : (event === 'APPROVE' ? 'approved' : 'watching');
  state.reason = '';
  state.last_event_at = at;
  saveState(dir, state);
  const url = typeof posted.html_url === 'string' && posted.html_url ? posted.html_url : `${state.pr.url}#pullrequestreview-${posted.id}`;
  return `posted ${url} ${posted.id} ${event} ${sent.review.comments.length}`;
}

// sameText is true when two bodies differ at most in CRLF against LF line ends
// and in whitespace at the end, which is how GitHub may give a body back.
function sameText(a, b) {
  const norm = (s) => s.replace(/\r\n/g, '\n').trimEnd();
  return norm(a) === norm(b);
}

function sha256(text) {
  return createHash('sha256').update(text, 'utf8').digest('hex');
}

function isPending(entry) {
  return entry.id === null || entry.id === undefined;
}

// replyInput is the JSON file that gh sends for a reply: one per thread and text.
function replyInput(dir, thread, sha) {
  return path.join(dir, `reply-${thread}-${sha.slice(0, 16)}.json`);
}

// replyMeta is the sidecar of the input file: {"pushback": bool}, what the
// send was beside its text, as the state holds no field for it.
function replyMeta(dir, thread, sha) {
  return path.join(dir, `reply-${thread}-${sha.slice(0, 16)}.meta.json`);
}

// sentPushback is true when the send of an entry was a pushback. A missing or
// broken sidecar (an entry from before the sidecar) reads as no pushback.
function sentPushback(dir, entry) {
  try { return JSON.parse(fs.readFileSync(replyMeta(dir, entry.thread, entry.sha256), 'utf8')).pushback === true; } catch (e) {
    return false;
  }
}

// countPushback records one pushback on the thread.
function countPushback(thread) {
  thread.pushbacks = (Number(thread.pushbacks) || 0) + 1;
  thread.status = 'pushed-back';
}

// sentText returns the text that a pending entry sent, from its input file, or
// null when that file is gone or holds another text.
function sentText(dir, entry) {
  try {
    const sent = JSON.parse(fs.readFileSync(replyInput(dir, entry.thread, entry.sha256), 'utf8'));
    if (sent && typeof sent.body === 'string' && sha256(sent.body) === entry.sha256) return sent.body;
  } catch (e) { /* no file: the hash alone is compared */ }
  return null;
}

// resolvePending looks on GitHub, with one read of the comments, for the reply
// that each pending entry of the thread sent: by `me`, on the thread, with the
// text of the entry, created after the entry was written (the time rule of
// findPosted), and not recorded by any entry. A found entry gets the id of
// its comment, and its pushback (from its sidecar) counts on the thread. An
// entry that is not found never reached GitHub and is removed with its files,
// except the one with the text of this run, which this run sends again.
// It returns the entry whose comment answers this run (the one with the same
// text, else the newest comment of the thread when it is ours), and the entry
// to send again; both null when there is nothing of the kind.
function resolvePending(dir, state, threadState, body, sha) {
  const thread = threadState.id;
  const pending = state.replies.filter((r) => r && r.thread === thread && isPending(r));
  if (!pending.length) return { adopted: null, resend: null };
  for (const entry of pending) {
    if (Number.isNaN(Date.parse(entry.pending_at))) {
      throw new RelayError(3, `pr: a reply on thread ${thread} has a bad pending_at`);
    }
  }
  const { owner, repo, number } = state.pr;
  const comments = parsePages(gh(['api', `repos/${owner}/${repo}/pulls/${number}/comments`, '--paginate']),
    'review comments').filter((c) => c && c.in_reply_to_id === thread && Number.isSafeInteger(c.id));
  const newest = comments.reduce((top, c) => Math.max(top, c.id), 0);
  const recorded = new Set(state.replies.map((r) => r && r.id).filter((id) => id !== null && id !== undefined));
  let same = null;
  let last = null;
  let resend = null;
  for (const entry of pending) {
    const text = entry.sha256 === sha ? body : sentText(dir, entry);
    const since = Math.floor(Date.parse(entry.pending_at) / 1000) * 1000 - SKEW_MS;
    const found = comments.find((c) => c.user && c.user.login === state.me && !recorded.has(c.id)
      && typeof c.body === 'string' && (text === null ? sha256(c.body) === entry.sha256 : sameText(c.body, text))
      && typeof c.created_at === 'string' && Date.parse(c.created_at) >= since);
    if (found) {
      entry.id = found.id;
      recorded.add(found.id);
      if (sentPushback(dir, entry)) countPushback(threadState);
      const hit = { entry, comment: found };
      if (entry.sha256 === sha) same = hit;
      if (!last || found.id > last.comment.id) last = hit;
    } else if (entry.sha256 === sha && !resend) {
      resend = entry;
    } else {
      state.replies.splice(state.replies.indexOf(entry), 1);
      // The files stay while another entry has the same thread and text: they
      // are the record of what that entry sent.
      if (!state.replies.some((r) => r && r.thread === thread && r.sha256 === entry.sha256)) {
        for (const file of [replyInput(dir, thread, entry.sha256), replyMeta(dir, thread, entry.sha256)]) {
          try { fs.rmSync(file, { force: true }); } catch (e) { /* best effort */ }
        }
      }
    }
  }
  const adopted = same || (last && last.comment.id === newest ? last : null);
  return { adopted, resend: adopted ? null : resend };
}

// cmdReply posts the text of the body file as a reply on a thread of the
// state, after the guards of post and, with --pushback, the pushback limit. An
// entry in `replies` is written before the post and gets the comment id after
// it. Before a send, each pending entry of the thread is resolved against
// GitHub, so that a reply which reached GitHub is adopted, and is not followed
// by a second answer to the same state of the thread.
function cmdReply(flags) {
  need(flags, 'dir', 'thread', 'body-file');
  const id = intFlag(flags, 'thread', 0);
  const body = readText(flags['body-file']);
  if (!body.trim()) throw usageError(`${flags['body-file']} holds no text`);
  const dir = path.resolve(flags.dir);
  const state = loadState(dir);
  if (state.mode.follow === false) throw new Outcome(7, 'refused: replies require --follow');
  const thread = findThread(state, id);
  guardWrite(state, flags);
  const limited = () => flags.pushback && (Number(thread.pushbacks) || 0) >= MAX_PUSHBACKS;
  if (limited()) throw new Outcome(7, `refused: pushback limit on thread ${id}`);
  const sha = sha256(body);
  const { adopted, resend } = resolvePending(dir, state, thread, body, sha);
  // A pushback that the resolution found counts too: a new one would pass the
  // limit. Keep what the resolution learned from GitHub, and send nothing.
  if (!adopted && limited()) {
    saveState(dir, state);
    throw new Outcome(7, `refused: pushback limit on thread ${id}`);
  }
  let entry;
  let posted;
  if (adopted) {
    ({ entry, comment: posted } = adopted);
  } else {
    entry = resend;
    if (!entry) {
      entry = { thread: id, sha256: sha, pending_at: now(), id: null };
      state.replies.push(entry);
    }
    // gh sends the JSON file as is, so no shell and no gh field rule (such as
    // a leading @) can change the text.
    const input = replyInput(dir, id, sha);
    writeJSONAtomic(input, { body });
    writeJSONAtomic(replyMeta(dir, id, sha), { pushback: flags.pushback === true });
    saveState(dir, state);
    const { owner, repo, number } = state.pr;
    const res = ghRun(['api', '--method', 'POST', `repos/${owner}/${repo}/pulls/${number}/comments/${id}/replies`,
      '--input', input]);
    if (res.code !== 0) throw new Outcome(8, (res.stdout.trim() || res.stderr.trim() || `gh exited ${res.code}`));
    try { posted = JSON.parse(res.stdout); } catch (e) { posted = null; }
  }
  if (!posted || !Number.isSafeInteger(posted.id) || posted.id <= 0) {
    throw new RelayError(3, `pr: GitHub gave no valid comment id: ${JSON.stringify(posted)}`);
  }
  // One write records the id, and the pushback of this run's own send with it.
  // An adopted entry counted its own pushback in the resolution.
  entry.id = posted.id;
  if (!adopted && flags.pushback) countPushback(thread);
  saveState(dir, state);
  const url = typeof posted.html_url === 'string' && posted.html_url ? posted.html_url : `${state.pr.url}#discussion_r${posted.id}`;
  return `replied ${url} ${posted.id}`;
}

// cmdDeltaBase prints the commit that a later round diffs from: the reviewed
// head when, after a fetch, the clone has it and it is an ancestor of the
// current head of the PR (the ref refs/pull/<n>/head of origin), else WHOLE
// (nothing was reviewed yet, or a force-push removed the reviewed head). The
// PR head comes from the remote, not from the checkout of the clone: it is
// fetched into the private ref refs/monet/pr-<n> and read from there, as a
// second fetch in the clone can overwrite the shared FETCH_HEAD. An empty
// reviewed head prints WHOLE with no fetch.
function cmdDeltaBase(flags) {
  need(flags, 'dir', 'clone');
  const state = loadState(flags.dir);
  const head = state.reviewed_head;
  if (head === '') return 'WHOLE';
  if (typeof head !== 'string' || !COMMIT_ID.test(head)) {
    throw new RelayError(3, `pr: the reviewed head in the state is not a commit id: ${JSON.stringify(head)}`);
  }
  const env = { ...process.env, GIT_TERMINAL_PROMPT: '0' };
  const git = (args) => execFileSync('git', ['-C', flags.clone, ...args],
    { encoding: 'utf8', stdio: ['ignore', 'pipe', 'pipe'], timeout: 120000, env });
  const failed = (what, e) => {
    const why = (e.stderr && String(e.stderr).trim()) || e.message;
    return new RelayError(3, `pr: git -C ${flags.clone} ${what} failed: ${why}`);
  };
  const prRef = `refs/pull/${state.pr.number}/head`;
  const localRef = `refs/monet/pr-${state.pr.number}`;
  let prHead;
  try {
    git(['fetch', 'origin']);
    git(['fetch', 'origin', `+${prRef}:${localRef}`]);
    prHead = git(['rev-parse', '--verify', `${localRef}^{commit}`]).trim();
  } catch (e) { throw failed(`fetch origin ${prRef}`, e); }
  try { git(['cat-file', '-e', `${head}^{commit}`]); } catch (e) { return 'WHOLE'; }
  try { git(['merge-base', '--is-ancestor', head, prHead]); } catch (e) {
    if (e.status === 1) return 'WHOLE';
    throw failed('merge-base --is-ancestor', e);
  }
  return head;
}

// WATCH_MAX_SECONDS is the default of --max-seconds; 0 means no limit. A measurement of the harness limit may change it.
const WATCH_MAX_SECONDS = 0;
const QUIET_SECONDS = 600;
const POLL_FIRST_DAY_SECONDS = 120;
const POLL_LATER_SECONDS = 600;
const DAY_MS = 24 * 3600 * 1000;
const DEADLINE_MS = 7 * DAY_MS;
// SETTLE_AT_ONCE are the events that end the wait for the quiet time.
const SETTLE_AT_ONCE = ['REVIEW_REQUESTED', 'MERGED', 'CLOSED'];
const WATCH_QUERY = `query($owner: String!, $repo: String!, $number: Int!, $me: String!, $after: String) {
  repository(owner: $owner, name: $repo) {
    pullRequest(number: $number) {
      state isDraft headRefOid
      reviewRequests(first: 100) { nodes { requestedReviewer { ... on User { login } } } }
      reviews(first: 100, author: $me) { nodes { databaseId state } }
      reviewThreads(first: 100, after: $after) {
        pageInfo { hasNextPage endCursor }
        nodes {
          isResolved
          root: comments(first: 1) { nodes { databaseId } }
          comments(last: 100) { nodes { databaseId author { login } } }
        }
      }
    }
  }
}`;

// secondsFlag parses a number of seconds of 0 or more, with an optional fraction.
function secondsFlag(text, name) {
  if (!/^\d+(\.\d+)?$/.test(text)) throw usageError(`${name} must be a number of seconds`);
  return Number(text);
}

function sleep(ms) {
  Atomics.wait(new Int32Array(new SharedArrayBuffer(4)), 0, 0, ms);
}

// fetchPr reads the PR with one graphql call per page of review threads. It
// returns null when a call fails, or when an answer holds errors or no head.
function fetchPr(state) {
  const { owner, repo, number } = state.pr;
  const threads = [];
  let pr = null;
  let after = null;
  do {
    const args = ['api', 'graphql', '-f', `query=${WATCH_QUERY}`, '-f', `owner=${owner}`, '-f', `repo=${repo}`,
      '-F', `number=${number}`, '-f', `me=${state.me}`];
    if (after !== null) args.push('-f', `after=${after}`);
    const res = ghRun(args);
    if (res.code !== 0) return null;
    let body;
    try { body = JSON.parse(res.stdout); } catch (e) { return null; }
    const page = body && !body.errors && body.data && body.data.repository && body.data.repository.pullRequest;
    if (!page || typeof page.headRefOid !== 'string' || !page.headRefOid) return null;
    const conn = page.reviewThreads;
    if (!conn || !Array.isArray(conn.nodes) || !conn.pageInfo) return null;
    if (pr === null) pr = page;
    threads.push(...conn.nodes);
    after = conn.pageInfo.hasNextPage && typeof conn.pageInfo.endCursor === 'string' ? conn.pageInfo.endCursor : null;
  } while (after !== null);
  const nodes = (conn) => (conn && Array.isArray(conn.nodes) ? conn.nodes.filter(Boolean) : []);
  return {
    state: pr.state,
    isDraft: pr.isDraft === true,
    head: pr.headRefOid,
    requested: nodes(pr.reviewRequests).some((r) => r.requestedReviewer && r.requestedReviewer.login === state.me),
    reviews: nodes(pr.reviews),
    // A thread is known by its first comment. Its comments are the newest 100,
    // where the new replies are.
    threads: threads.filter(Boolean).map((t) => ({
      root: (nodes(t.root)[0] || {}).databaseId,
      resolved: t.isResolved === true,
      comments: nodes(t.comments),
    })),
  };
}

// loadWatch reads <dir>/watch.json. Anything that is not a watch file counts
// as no file: no baseline and nothing pending.
function loadWatch(file) {
  const fresh = { baseline: null, pending: [], last_change_at: null };
  if (!fs.existsSync(file)) return fresh;
  let w;
  try { w = JSON.parse(fs.readFileSync(file, 'utf8')); } catch (e) { return fresh; }
  const plain = (v) => v !== null && typeof v === 'object' && !Array.isArray(v);
  if (!plain(w) || !plain(w.baseline) || !Array.isArray(w.pending) || !w.pending.every((l) => typeof l === 'string')) {
    return fresh;
  }
  return { baseline: w.baseline, pending: w.pending, last_change_at: typeof w.last_change_at === 'string' ? w.last_change_at : null };
}

// diffPr returns the event lines from the baseline to the PR, and the new
// baseline. With no baseline, the first poll compares against what the state
// knows: the reviewed head, an open PR with no request, the approvals of its
// rounds, and the last reply seen on each thread.
function diffPr(state, base, pr) {
  const b = base || {};
  const lines = [];
  const head = b.head !== undefined ? b.head : (state.reviewed_head || pr.head);
  if (head !== pr.head) lines.push(`HEAD ${head} ${pr.head}`);
  if (b.isDraft !== undefined && b.isDraft !== pr.isDraft) lines.push(`DRAFT ${pr.isDraft}`);
  if (pr.requested && b.requested !== true) lines.push('REVIEW_REQUESTED');
  const approved = new Set(state.rounds.filter((r) => r.event === 'APPROVE').map((r) => r.review_id));
  const reviews = {};
  for (const r of pr.reviews) {
    const before = (b.reviews || {})[r.databaseId] ?? (approved.has(r.databaseId) ? 'APPROVED' : undefined);
    if (before === 'APPROVED' && r.state === 'DISMISSED') lines.push(`DISMISSED ${r.databaseId}`);
    reviews[r.databaseId] = r.state;
  }
  const byRoot = new Map();
  for (const t of pr.threads) {
    if (Number.isSafeInteger(t.root)) byRoot.set(t.root, t);
  }
  const threads = {};
  for (const mine of state.threads) {
    const t = byRoot.get(mine.id);
    if (!t) continue;
    const before = (b.threads || {})[mine.id];
    if (before && before.resolved !== t.resolved) lines.push(`${t.resolved ? 'RESOLVED' : 'REOPENED'} ${mine.id}`);
    const seen = Math.max(Number(mine.last_reply_seen) || 0, before ? before.seen : 0);
    let top = seen;
    const ids = t.comments.filter((c) => Number.isSafeInteger(c.databaseId)).sort((x, y) => x.databaseId - y.databaseId);
    for (const c of ids) {
      const login = (c.author && c.author.login) || 'ghost';
      if (c.databaseId > seen && login !== state.me) lines.push(`REPLY ${mine.id} ${c.databaseId} ${login}`);
      top = Math.max(top, c.databaseId);
    }
    threads[mine.id] = { resolved: t.resolved, seen: top };
  }
  const prState = b.state !== undefined ? b.state : 'OPEN';
  if (prState !== pr.state && (pr.state === 'MERGED' || pr.state === 'CLOSED')) lines.push(pr.state);
  const baseline = { state: pr.state, isDraft: pr.isDraft, head: pr.head, requested: pr.requested, reviews, threads };
  return { lines, baseline };
}

// eventTime is last_event_at of the state in ms, or NaN when it is no time.
function eventTime(state) {
  return typeof state.last_event_at === 'string' ? Date.parse(state.last_event_at) : NaN;
}

// pastDeadline is true when 7 days passed since the last event.
function pastDeadline(state, at) {
  return Date.parse(at) - eventTime(state) >= DEADLINE_MS;
}

// logLines appends each line to <dir>/events.log, after the time `at`.
function logLines(dir, at, lines) {
  fs.appendFileSync(path.join(dir, 'events.log'), lines.map((l) => `${at} ${l}\n`).join(''), { mode: 0o600 });
}

// pollOnce runs one poll at `at`, and records what changed. It returns the
// output that ends the watch, or null to go on. A poll that did not count
// changes nothing, but the deadline still holds: past it, the watch ends with
// the pending lines, as they can no longer settle.
function pollOnce(dir, at, quiet) {
  const watchFile = path.join(dir, 'watch.json');
  const state = loadState(dir);
  const watch = loadWatch(watchFile);
  const pr = fetchPr(state);
  if (pr === null) {
    if (!pastDeadline(state, at)) return null;
    if (watch.pending.length) logLines(dir, at, watch.pending);
    return [...watch.pending, 'DEADLINE'].join('\n');
  }
  const before = JSON.stringify(watch);
  const { lines, baseline } = diffPr(state, watch.baseline, pr);
  watch.baseline = baseline;
  if (lines.length) {
    watch.pending.push(...lines);
    watch.last_change_at = at;
    // Read the state again after the fetch, and change only last_event_at, so
    // that a write by the session during the fetch is kept.
    const fresh = loadState(dir);
    fresh.last_event_at = at;
    saveState(dir, fresh);
    state.last_event_at = at;
  }
  const quietFor = watch.last_change_at === null ? Infinity : (Date.parse(at) - Date.parse(watch.last_change_at)) / 1000;
  let out = null;
  if (watch.pending.length && (quietFor >= quiet || watch.pending.some((l) => SETTLE_AT_ONCE.includes(l)))) {
    out = watch.pending.join('\n');
    logLines(dir, at, watch.pending);
    watch.pending = [];
    watch.last_change_at = null;
  } else if (!watch.pending.length && pastDeadline(state, at)) {
    out = 'DEADLINE';
  }
  if (JSON.stringify(watch) !== before) writeJSONAtomic(watchFile, watch);
  return out;
}

// pollSeconds is the sleep between polls: MONET_PR_POLL_SECONDS when set (for
// tests), else by the age of the last event.
function pollSeconds(dir, at) {
  const fixed = process.env.MONET_PR_POLL_SECONDS;
  if (fixed !== undefined) return Number(fixed);
  const age = Date.parse(at) - eventTime(loadState(dir));
  return age < DAY_MS ? POLL_FIRST_DAY_SECONDS : POLL_LATER_SECONDS;
}

// cmdWatch polls the PR until its events settle, the deadline passes, or
// --max-seconds would pass during the next sleep. It prints only then.
function cmdWatch(flags) {
  need(flags, 'dir');
  const dir = path.resolve(flags.dir);
  const quiet = flags.quiet === undefined ? QUIET_SECONDS : secondsFlag(flags.quiet, '--quiet');
  const maxSeconds = flags['max-seconds'] === undefined ? WATCH_MAX_SECONDS : secondsFlag(flags['max-seconds'], '--max-seconds');
  const fixed = process.env.MONET_PR_POLL_SECONDS;
  if (fixed !== undefined && !(secondsFlag(fixed, 'MONET_PR_POLL_SECONDS') > 0)) {
    throw usageError('MONET_PR_POLL_SECONDS must be more than 0');
  }
  now();
  // A last_event_at that is no time would hold the deadline off for ever.
  const state = loadState(dir);
  if (state.mode.follow === false) throw new Outcome(7, 'refused: watch requires --follow');
  if (Number.isNaN(eventTime(state))) {
    throw new RelayError(3, `pr: last_event_at in ${stateFile(dir)} is not a time: ${JSON.stringify(state.last_event_at)}`);
  }
  const start = Date.now();
  for (;;) {
    const at = now();
    const out = pollOnce(dir, at, quiet);
    if (out !== null) return out;
    if (flags.once) return 'PENDING';
    const wait = pollSeconds(dir, at);
    if (maxSeconds > 0 && (Date.now() - start) / 1000 + wait >= maxSeconds) return 'EXPIRED';
    // A sync write, as the sleep blocks the event loop that would flush stderr.
    if (process.env.MONET_PR_TRACE_SLEEP) fs.writeSync(2, `sleep ${wait}\n`);
    sleep(wait * 1000);
  }
}

function cmdDriverShow(flags) {
  need(flags, 'dir');
  return driverLine(loadState(flags.dir).driver);
}

// cmdDriverRelease frees the driver when this session holds it. A free driver
// stays free.
function cmdDriverRelease(flags) {
  need(flags, 'dir');
  const sid = needSession();
  const state = loadState(flags.dir);
  if (!state.driver) return '';
  if (state.driver.session !== sid) throw new RelayError(4, driverLine(state.driver));
  state.driver = null;
  saveState(flags.dir, state);
  return '';
}

// sessionName is the name of this session: that of the job, else of the
// transcript, else ''. spawnCommand names a session by the same order.
async function sessionName() {
  const job = process.env.CLAUDE_JOB_DIR ? readJSON(path.join(process.env.CLAUDE_JOB_DIR, 'state.json')) : {};
  if (typeof job.name === 'string' && job.name) return job.name;
  let file = '';
  try { file = transcriptPath(); } catch (e) { if (!(e instanceof RelayError)) throw e; }
  const seen = await newestFields(file);
  return seen.agentName || seen.customTitle || '';
}

// cmdDriverTake makes this session the driver when the driver is free, is this
// session, or is the session that --steal names. The name is read before the
// state, so that the check and the write stay close together.
async function cmdDriverTake(flags) {
  need(flags, 'dir');
  const sid = needSession();
  const name = await sessionName();
  const state = loadState(flags.dir);
  const held = state.driver;
  if (held && held.session !== sid && held.session !== flags.steal) throw new RelayError(4, driverLine(held));
  state.driver = { session: sid, name, at: now() };
  saveState(flags.dir, state);
  return '';
}

// cmdKickoff prints the command that starts the next session of a relay. The
// relay releases the driver before it starts that session, so a free driver
// is allowed; while another session drives, it is exit 4.
async function cmdKickoff(flags) {
  need(flags, 'dir', 'handoff');
  const sid = needSession();
  if (flags.mode === '') throw usageError('--mode is empty');
  const handoff = path.resolve(flags.handoff);
  if (!fs.existsSync(handoff)) throw usageError(`no handoff at ${handoff}`);
  const state = loadState(flags.dir);
  if (state.driver && state.driver.session !== sid) throw new RelayError(4, driverLine(state.driver));
  const { owner, repo, number } = state.pr;
  const url = `https://github.com/${owner}/${repo}/pull/${number}`;
  const { command } = await spawnCommand({
    fallbackName: `pr ${owner}/${repo}#${number}`,
    mode: flags.mode,
    kickoff: ({ name, sid }) => `pr relay kickoff: ${url}, from session ${name} (${sid}).\n\n`
      + 'The handoff relay started this session, and the session named above has stopped working. '
      + `Invoke the monet:pr skill with the arguments \`${url}\`. It finds the saved state and resumes the review. `
      + `First read the handoff at ${handoff}.`,
  });
  return command;
}

const VERBS = {
  dir: cmdDir,
  init: cmdInit,
  status: cmdStatus,
  set: cmdSet,
  'thread set': cmdThreadSet,
  decide: cmdDecide,
  ready: cmdReady,
  post: cmdPost,
  reply: cmdReply,
  'delta-base': cmdDeltaBase,
  watch: cmdWatch,
  'driver show': cmdDriverShow,
  'driver release': cmdDriverRelease,
  'driver take': cmdDriverTake,
  kickoff: cmdKickoff,
};

try {
  const { verb, flags } = parseArgs(process.argv.slice(2));
  const out = await VERBS[verb](flags);
  if (out) console.log(out);
} catch (e) {
  if (e instanceof Outcome) {
    process.stdout.write(`${e.message}\n`);
    process.exit(e.code);
  }
  if (e instanceof RelayError) {
    process.stderr.write(`${e.message}\n`);
    process.exit(e.code);
  }
  process.stderr.write(`pr: ${e && e.message ? e.message : e}\n`);
  process.exit(3);
}
