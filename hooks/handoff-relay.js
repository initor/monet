#!/usr/bin/env node
// Handoff relay: a PostToolUse hook that monet ships. It acts only for a
// session that opts in, by a per-session config or by a project config. When
// the session's context reaches a threshold, the hook tells the session to
// hand its work to a new background session, by the procedure that the
// opted-in config names.
//
// Opt-in, in one of two places. A config in either place has the keys
// threshold_pct, window_tokens, and procedure.
//
// Per session: <state dir>/monet-relay-<session_id>.config.json (the state dir
// is CLAUDE_RELAY_STATE_DIR, else /tmp) arms the relay for that one session,
// in any folder, with no project file and no project dir. Its procedure is
// required and must be an absolute path. For example
//   { "threshold_pct": 80, "window_tokens": 334000,
//     "procedure": "/abs/path/relay.md" }
// The hook reads it only when it is a regular file that the user owns, never a
// link or another user's file. When this file exists, it decides alone: the
// hook does not read the project file, and a broken or refused session config
// (invalid JSON, a missing or relative procedure) keeps the hook silent. The
// notice says "for this session".
//
// Per project: <project>/.claude/handoff-relay.json, where the project is
// CLAUDE_PROJECT_DIR, else the cwd of the hook input, for example
//   { "threshold_pct": 80, "window_tokens": 334000,
//     "procedure": ".planning/handoff-relay.md" }
// /monet:gang run writes this file for its coordinator. A relative procedure
// is relative to the project. The notice says "for this project".
//
// window_tokens is the size that the relay counts against, not the context
// window of the model. The threshold must lie below the point where Claude
// Code compacts the session by itself: near 400K tokens on most current 1M
// models since Claude Code 2.1.334, and /autocompact changes that point.
// 1000000 is right only when the user set the auto-compact window to 1M.
//
// Usage is the input side of the newest main-chain request in the session's
// transcript (transcript_path): input + cache-write + cache-read tokens. A
// tool use by a subagent or a workflow agent runs this hook too, with the
// session's transcript, and its input carries an agent_id. So the hook skips
// every input that has an agent_id.
//
// Fires once when usage reaches the threshold, then again every REMIND_CALLS
// tool uses while it stays there. Each call records its reading and the
// session's permission mode in <state dir>/monet-relay-<session_id>.json,
// where the state dir is CLAUDE_RELAY_STATE_DIR, else /tmp. That file shows
// whether the hook runs, and gang's relay.mjs reads the mode from it. A state
// with "muted": true keeps the hook silent for that session, for example once
// the session has handed off. The file name differs from the one of older
// copies of this hook, so that two copies never share one state.
//
// Stale window check: Claude Code writes a compact_boundary line into the
// transcript when it compacts a session. When the newest one in the tail was
// automatic and came below the threshold share of window_tokens, the relay
// cannot fire with this window. The hook then says so, once for each such
// boundary, and suggests a window that puts the threshold HANDOFF_ROOM tokens
// below that compaction point. A compaction that the user asked for, or one at
// or above the threshold, gives no warning.

const fs = require('fs');
const path = require('path');

const REMIND_CALLS = 15;
const TAIL_STEPS = [2, 8, 32].map(mb => mb * 1024 * 1024);
const HANDOFF_ROOM = 100000; // tokens between the threshold and a compaction
const MIN_SUGGESTED_WINDOW = 50000;

// boundaryOf returns { id, trigger, preTokens } for the session's own
// compact_boundary entry, else null.
function boundaryOf(e) {
  const m = e && e.type === 'system' && e.subtype === 'compact_boundary' && !e.isSidechain && e.compactMetadata;
  const preTokens = m ? Number(m.preTokens) : NaN;
  if (!(preTokens > 0)) return null;
  return { id: String(e.uuid || e.timestamp || `pre-${preTokens}`), trigger: m.trigger, preTokens };
}

// readTail returns the newest main-chain usage in the tail of the transcript,
// and the newest compact_boundary in the buffer that held that usage. It
// never reads further back for a boundary.
function readTail(transcriptPath) {
  const fd = fs.openSync(transcriptPath, 'r');
  try {
    const size = fs.fstatSync(fd).size;
    for (const step of [...TAIL_STEPS, size]) {
      const len = Math.min(step, size);
      const buf = Buffer.alloc(len);
      fs.readSync(fd, buf, 0, len, size - len);
      const lines = buf.toString('utf8').split('\n');
      if (len < size) lines.shift(); // the first line may be cut
      let tokens = null;
      let boundary = null;
      for (let i = lines.length - 1; i >= 0 && !(tokens !== null && boundary); i--) {
        if (!lines[i]) continue;
        // Behind the newest usage, parse only a line that can be a boundary.
        if (tokens !== null && !lines[i].includes('compact_boundary')) continue;
        let e;
        try { e = JSON.parse(lines[i]); } catch (err) { continue; }
        if (!boundary) boundary = boundaryOf(e);
        const u = tokens === null && e && e.type === 'assistant' && !e.isSidechain && e.message && e.message.usage;
        if (u) {
          tokens = (u.input_tokens || 0) + (u.cache_creation_input_tokens || 0) + (u.cache_read_input_tokens || 0);
        }
      }
      if (tokens !== null) return { tokens, boundary };
      if (len === size) break;
    }
  } finally {
    fs.closeSync(fd);
  }
  return { tokens: null, boundary: null };
}

// staleWindowOutput is the hook output for an automatic compaction that came
// below the relay threshold: the numbers, the config file, and a window that
// would let the relay fire, unless that window is under MIN_SUGGESTED_WINDOW.
function staleWindowOutput(boundary, windowTokens, threshold, configFile) {
  const at = boundary.preTokens;
  const share = Math.round((at / windowTokens) * 1000) / 10;
  const suggested = Math.floor(((at - HANDOFF_ROOM) * 100 / threshold) / 1000) * 1000;
  const hasValue = suggested >= MIN_SUGGESTED_WINDOW;
  const message = `HANDOFF RELAY WARNING: Claude Code compacted this session by itself at ${at} tokens. ` +
    `That is ${share}% of window_tokens ${windowTokens}, below the relay threshold of ${threshold}%, ` +
    `so the relay cannot fire with this window. The config is ${configFile}. ` +
    (hasValue ? `A window_tokens of ${suggested} puts the relay threshold ${HANDOFF_ROOM} tokens below ` +
      'that compaction point, which leaves room for the handoff. ' : '') +
    'Tell the user this now. Do not change the file yourself.';
  return {
    systemMessage: `Handoff relay: Claude Code compacted this session by itself at ${at} tokens, ` +
      `${share}% of window_tokens ${windowTokens} and below the relay threshold of ${threshold}%. ` +
      'The relay cannot fire with this window. ' +
      (hasValue ? `Suggested window_tokens: ${suggested}, in ${configFile}.` : `See window_tokens in ${configFile}.`),
    hookSpecificOutput: {
      hookEventName: 'PostToolUse',
      additionalContext: message
    }
  };
}

// sessionConfigStatus is 'absent' when nothing is at the path, 'own' when it is
// a regular file (not a link) that this user owns, else 'refused'. The state
// dir can be a shared /tmp, where another user can create a file of any name,
// and this file decides what the session is told to do.
function sessionConfigStatus(file) {
  let st;
  try {
    st = fs.lstatSync(file);
  } catch (e) {
    return e.code === 'ENOENT' || e.code === 'ENOTDIR' ? 'absent' : 'refused';
  }
  const ownedByUser = typeof process.getuid !== 'function' || st.uid === process.getuid();
  return st.isFile() && ownedByUser ? 'own' : 'refused';
}

// writeState replaces the state file with one rename, so that a parallel
// call never reads a half-written file.
function writeState(statePath, state) {
  const tmp = `${statePath}.${process.pid}.tmp`;
  fs.writeFileSync(tmp, JSON.stringify(state));
  fs.renameSync(tmp, statePath);
}

let input = '';
const stdinTimeout = setTimeout(() => process.exit(0), 10000);
process.stdin.setEncoding('utf8');
process.stdin.on('data', chunk => input += chunk);
process.stdin.on('end', () => {
  clearTimeout(stdinTimeout);
  try {
    const data = JSON.parse(input);
    const sessionId = data.session_id;
    if (!sessionId || typeof sessionId !== 'string' || /[/\\]|\.\./.test(sessionId) || !data.transcript_path) {
      process.exit(0);
    }

    if (typeof data.agent_id === 'string' && data.agent_id) {
      process.exit(0); // a tool use of a subagent or a workflow agent
    }

    const stateDir = process.env.CLAUDE_RELAY_STATE_DIR || '/tmp';
    const statePath = path.join(stateDir, `monet-relay-${sessionId}.json`);

    // The session config decides alone when it exists: a broken one ends the
    // hook and never falls back to the project config.
    const sessionConfigPath = path.join(stateDir, `monet-relay-${sessionId}.config.json`);
    const sessionConfig = sessionConfigStatus(sessionConfigPath);
    if (sessionConfig === 'refused') {
      process.exit(0);
    }
    const forSession = sessionConfig === 'own';
    const projectDir = forSession ? '' : process.env.CLAUDE_PROJECT_DIR || data.cwd || '';
    const configPath = forSession ? sessionConfigPath : path.join(projectDir, '.claude', 'handoff-relay.json');
    if (!forSession && (!projectDir || !fs.existsSync(configPath))) {
      process.exit(0);
    }
    const config = JSON.parse(fs.readFileSync(configPath, 'utf8'));
    const threshold = Number(config.threshold_pct) || 80;
    const windowTokens = Number(config.window_tokens) || 334000;
    if (forSession && (typeof config.procedure !== 'string' || !path.isAbsolute(config.procedure))) {
      process.exit(0); // the session config needs an absolute procedure
    }
    const procedure = config.procedure || '.planning/handoff-relay.md';

    let state = {};
    try { state = JSON.parse(fs.readFileSync(statePath, 'utf8')) || {}; } catch (e) { state = {}; }
    if (state.muted) {
      process.exit(0);
    }

    const { tokens, boundary } = readTail(data.transcript_path);
    if (tokens === null) {
      process.exit(0);
    }
    const pct = Math.round((tokens / windowTokens) * 1000) / 10;
    const mode = typeof data.permission_mode === 'string' && data.permission_mode ? data.permission_mode : state.permissionMode;
    // Each write replaces the whole state, so each one carries warnedBoundary.
    const reading = { pct, tokens, at: new Date().toISOString(), permissionMode: mode,
      warnedBoundary: state.warnedBoundary };

    if (pct < threshold) {
      // Below the threshold (again, after a compaction): stay armed.
      const stale = boundary && boundary.trigger === 'auto' && boundary.id !== state.warnedBoundary &&
        (boundary.preTokens / windowTokens) * 100 < threshold;
      if (stale) reading.warnedBoundary = boundary.id;
      writeState(statePath, { fired: false, callsSinceFire: 0, ...reading });
      if (!stale) {
        process.exit(0);
      }
      process.stdout.write(JSON.stringify(
        staleWindowOutput(boundary, windowTokens, threshold, path.resolve(configPath))));
      return;
    }
    const calls = (Number(state.callsSinceFire) || 0) + 1;
    if (state.fired && calls < REMIND_CALLS) {
      writeState(statePath, { fired: true, callsSinceFire: calls, ...reading });
      process.exit(0);
    }
    const reminder = !!state.fired;
    writeState(statePath, { fired: true, callsSinceFire: 0, ...reading });

    const message = `HANDOFF RELAY${reminder ? ' (reminder)' : ''}: this session's context is at ${pct}% ` +
      `of ${windowTokens} tokens (relay threshold ${threshold}%). The user chose an automatic handoff ` +
      `for this ${forSession ? 'session' : 'project'}. Finish the step in progress and start no new work. Then follow ` +
      `${path.resolve(projectDir, procedure)} step by step. It hands the work to a new background ` +
      'session and ends the work in this one.';

    process.stdout.write(JSON.stringify({
      systemMessage: `Context at ${pct}%: handing off to a new background session.`,
      hookSpecificOutput: {
        hookEventName: 'PostToolUse',
        additionalContext: message
      }
    }));
  } catch (e) {
    // Fail silent: never block a tool use.
    process.exit(0);
  }
});
