#!/usr/bin/env node
import { readFileSync, writeFileSync } from 'node:fs';

// One input model. Only validated kinds and numeric positions enter attributes.
const kinds = { request: 'none', response: '8 5', async: '1 5', failure: '9 4 1 4' };
const esc = s => s.replaceAll('&', '&amp;').replaceAll('<', '&lt;').replaceAll('>', '&gt;');

function text(s, field) {
  if (typeof s !== 'string' || !s.trim() || /[\p{Cc}\p{Cs}\ufffe\uffff]/u.test(s))
    throw new Error(`${field} needs a single line of text`);
  return s;
}

function parse({ title, kind, nodes, edges }) {
  text(title, 'title');
  if (!['architecture', 'sequence'].includes(kind))
    throw new Error('kind must be architecture or sequence');
  for (const [name, items] of Object.entries({ nodes, edges })) {
    if (!Array.isArray(items) || !items.length) throw new Error(`${name} needs a nonempty array`);
  }
  const index = new Map();
  nodes.forEach((n, i) => {
    const id = text(n?.id, `nodes[${i}].id`);
    if (index.has(id)) throw new Error(`duplicate node id ${id}`);
    index.set(id, i);
    text(n.label, `nodes[${i}].label`);
    if (n.role !== undefined) text(n.role, `nodes[${i}].role`);
  });
  const links = edges.map((e, i) => {
    const endpoint = key => {
      const id = text(e?.[key], `edges[${i}].${key}`);
      if (!index.has(id)) throw new Error(`edges[${i}].${key} names unknown node ${id}`);
      return index.get(id);
    };
    const type = e?.kind === undefined ? 'request' : e.kind;
    if (typeof type !== 'string' || !Object.hasOwn(kinds, type))
      throw new Error(`edges[${i}].kind must be one of ${Object.keys(kinds).join(', ')}`);
    return { from: endpoint('from'), to: endpoint('to'), kind: type, label: text(e.label, `edges[${i}].label`) };
  });
  return { title, kind, nodes, edges: links };
}

// The cards are one row. Use distinct ports on each card, with short links
// nearest the neighboring card. Nested links can then pass around them.
function routes(nodes, links, center) {
  const ports = nodes.map(() => ({ left: [], self: [], right: [] }));
  const span = e => Math.abs(e.to - e.from);
  links.sort((a, b) => span(a) - span(b));
  for (const e of links) {
    const start = x => e.x1 = x, end = x => e.x2 = x;
    if (e.from === e.to) {
      ports[e.from].self.unshift(start);
      ports[e.from].self.push(end);
    } else {
      ports[Math.min(e.from, e.to)].right.unshift(e.from < e.to ? start : end);
      ports[Math.max(e.from, e.to)].left.push(e.from < e.to ? end : start);
    }
  }
  ports.forEach(({ left, self, right }, i) => {
    const all = [...left, ...self, ...right];
    all.forEach((place, j) => place(center(i) + (j - (all.length - 1) / 2) * 24));
  });
  // Reuse the same height only when both routes and their labels fit.
  const lanes = [];
  for (const e of links) {
    e.x = (e.x1 + e.x2) / 2;
    const radius = Math.max(Math.abs(e.x1 - e.x2) / 2, labelRadius(e) + 10);
    const a = e.x - radius, b = e.x + radius;
    let lane = 0;
    while (lanes[lane]?.some(([l, r]) => a < r && b > l)) lane++;
    (lanes[lane] ??= []).push([a, b]);
    e.lane = lane;
  }
  return lanes.length * 56;
}

function architecture(nodes, edges, center) {
  const above = e => e.kind === 'request' || e.kind === 'async';
  const top = 24 + routes(nodes, edges.filter(above), center);
  const bottom = top + 72 + routes(nodes, edges.filter(e => !above(e)), center);
  for (const e of edges) {
    const sign = above(e) ? -1 : 1;
    const y = above(e) ? top : top + 72;
    const turn = y + sign * (32 + 56 * e.lane);
    const r = Math.sign(e.x2 - e.x1) * 10, v = turn - sign * 10;
    e.path = `M${e.x1} ${y} V${v} Q${e.x1} ${turn} ${e.x1 + r} ${turn} H${e.x2 - r} Q${e.x2} ${turn} ${e.x2} ${v} V${y + sign * 2}`;
    e.y = turn + sign * 16 + 5;
  }
  return { top, bottom, guides: '' };
}

function sequence(nodes, edges, center) {
  const top = 24, bottom = top + 72 + edges.length * 60 + 28;
  let guides = nodes.map((_, i) =>
    `<path d="M${center(i)} ${top + 72} V${bottom}" stroke="var(--line)" stroke-dasharray="4 4"/>`).join('');
  edges.forEach((e, i) => {
    const a = center(e.from), b = center(e.to), y = top + 72 + 46 + i * 60;
    e.path = a === b ? `M${a} ${y} h46 v20 h-46` : `M${a} ${y} H${b}`;
    e.x = (a + b) / 2;
    e.y = y - 10;
    guides += `<text class="note" x="24" y="${y + 4}">${i + 1}</text>`;
  });
  return { top, bottom, guides };
}

const style = `
:root {
  --paper:#fff; --ink:#16243b; --muted:#506079; --line:#a1afbf; --card:#f4f7fb;
  --request:#1e5cba; --response:#15705b; --async:#7044ae; --failure:#b62739;
  --mono:ui-monospace,Menlo,Consolas,monospace; --sans:system-ui,sans-serif;
}
@media (prefers-color-scheme:dark) {
  :root {
    --paper:#111827; --ink:#eff5ff; --muted:#b4c2d7; --line:#60738c; --card:#1e2b41;
    --request:#8bbcff; --response:#62d5b2; --async:#c2a0ff; --failure:#ff96a4;
  }
}
svg { background:var(--paper); font:14px var(--mono); text-anchor:middle }
.node rect { fill:var(--card); stroke:var(--line) }
.name { font:650 16px var(--sans); fill:var(--ink) }
.note { font:13px var(--mono); fill:var(--muted) }
.edge-label { paint-order:stroke; stroke:var(--paper); stroke-width:6; stroke-linejoin:round }
`;
// Reserve two cells for non-ASCII glyphs and extra width for broad letters in the sans-serif names.
const units = s => [...s].reduce((n, c) => n + (c.codePointAt(0) < 128 ? 1 : 2), 0);
const labelRadius = e => units(e.label) * 4.5;
const nameWidth = s => units(s) * 12 + (s.match(/[MW@%]/g) || []).length * 5;
const describe = ({ from, to, kind, label }, nodes) =>
  `“${label}” from ${nodes[from].label} to ${nodes[to].label} (${kind})`;

function render({ kind, title, nodes, edges }) {
  const types = Object.keys(kinds).filter(k => edges.some(e => e.kind === k));
  const degree = nodes.map(() => 0);
  if (kind === 'architecture') {
    for (const e of edges) { degree[e.from]++; degree[e.to]++; }
  }
  const card = Math.max(156, ...nodes.map((n, i) =>
    32 + Math.max(nameWidth(n.label), units(n.role || '') * 9, degree[i] * 24)));
  const step = Math.max(card + 48, ...edges.map(e => units(e.label) * 9 + 72));
  const span = Math.max(nodes.length * step + 48, types.length * 128 + 32);
  const center = i => span / 2 + (i - (nodes.length - 1) / 2) * step;
  const layout = kind === 'sequence' ? sequence : architecture;
  const { top, bottom, guides } = layout(nodes, edges, center);
  // Ports can push self-call labels past the outside cards. Check their
  // final positions before choosing the viewport, keeping the row centered.
  const pad = Math.max(0, ...edges.map(e => labelRadius(e) + 24 - Math.min(e.x, span - e.x)));
  const width = span + 2 * pad, height = bottom + 68;
  const markers = types.map(k => `<marker id="${k}" orient="auto" markerUnits="userSpaceOnUse" markerWidth="10" markerHeight="10" refX="10" refY="5"><path d="M0 0 L10 5 L0 10 Z" fill="var(--${k})"/></marker>`);
  const legend = types.map((k, i) => {
    const x = span / 2 + (i - (types.length - 1) / 2) * 128;
    return `<g transform="translate(${x},${bottom + 36})"><path d="M-51 0 h28" stroke="var(--${k})" stroke-width="2" stroke-linecap="round" stroke-dasharray="${kinds[k]}"/><text class="note" x="17" y="4">${k}</text></g>`;
  });
  const cards = nodes.map((n, i) => `<g class="node" data-node="${i}" transform="translate(${center(i)},${top})">
<rect x="${-card / 2}" width="${card}" height="72" rx="10"/>
<text class="name" y="${n.role ? 31 : 42}">${esc(n.label)}</text>
${n.role ? `<text class="note" y="53">${esc(n.role)}</text>` : ''}</g>`);
  // Paint every label after every path so its halo clears crossing stems.
  const endpoints = e => `data-from="${e.from}" data-to="${e.to}"`;
  const arrows = edges.map(e => `<path class="edge" ${endpoints(e)} d="${e.path}" fill="none" stroke="var(--${e.kind})" stroke-width="2" stroke-linecap="round" stroke-dasharray="${kinds[e.kind]}" marker-end="url(#${e.kind})"/>`);
  const labels = edges.map(e => `<text class="edge-label" ${endpoints(e)} x="${e.x}" y="${e.y}" fill="var(--${e.kind})">${esc(e.label)}</text>`);
  const participants = nodes.map(n => n.role ? `${n.label} (${n.role})` : n.label);
  const lines = edges.map(e => esc(describe(e, nodes)));
  return `<svg xmlns="http://www.w3.org/2000/svg" style="--min-width:${Math.round(width * 0.85)}px" role="img" aria-labelledby="title" aria-describedby="desc" width="${width}" height="${height}" viewBox="${-pad} 0 ${width} ${height}">
<title id="title">${esc(title)}</title>
<desc id="desc">${kind}. ${esc(participants.join(', '))}. ${lines.join('. ')}.</desc>
<style>${style}</style>
<defs>${markers.join('')}</defs>
${guides}
${cards.join('\n')}
${arrows.join('\n')}
${labels.join('\n')}
${legend.join('\n')}
</svg>`;
}

function enhance() {
  const buttons = document.querySelectorAll('button');
  const cards = document.querySelectorAll('.node');
  const pane = document.querySelector('section');
  const hint = document.querySelector('small');
  new ResizeObserver(() => hint.hidden = pane.clientWidth >= pane.scrollWidth).observe(pane);
  function focus(index) {
    if (index >= 0) {
      const rect = cards[index].getBoundingClientRect();
      pane.scrollLeft += rect.left + rect.width / 2 - pane.getBoundingClientRect().left - pane.clientWidth / 2;
    } else pane.scrollLeft = 0;
    buttons.forEach((b, i) => b.setAttribute('aria-pressed', i === index + 1));
    cards.forEach((c, i) => c.classList.toggle('chosen', i === index));
    document.querySelectorAll('[data-from]').forEach(el => {
      el.classList.toggle('dim', index >= 0 && +el.dataset.from !== index && +el.dataset.to !== index);
    });
  }
  buttons.forEach((b, i) => b.onclick = () => focus(i - 1));
  cards.forEach((c, i) => c.onclick = () => focus(i));
  document.addEventListener('keydown', e => { if (e.key === 'Escape') focus(-1); });
  document.querySelector('fieldset').hidden = false;
  focus(-1);
}

function page({ kind, title, nodes, edges }, svg) {
  const item = kind === 'sequence' ? 'message' : 'connection';
  return `<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>${esc(title)}</title>
<style>
body { background:var(--paper); color:var(--ink); font:16px/1.5 var(--sans); margin:0 }
main { max-width:1160px; margin:5vh auto; padding:0 18px; overflow-wrap:anywhere }
p,legend { font:13px var(--mono); color:var(--muted) }
p { text-transform:uppercase; letter-spacing:.1em }
h1 { font-size:clamp(24px,4vw,34px); line-height:1.2; margin:0 0 24px }
section { overflow:auto; border:1px solid var(--line); border-radius:14px }
section svg { display:block; max-width:100%; min-width:var(--min-width); height:auto; margin:auto }
small { color:var(--muted) }
fieldset { padding:0; margin:0 0 16px; border:none; min-width:0 }
legend { padding:0; margin:0 0 6px }
button { background:var(--card); color:var(--ink); border:1px solid var(--line); border-radius:7px; padding:7px 14px; margin:0 4px 6px 0; font:inherit }
button[aria-pressed=true] { background:var(--request); color:var(--paper); border-color:var(--request) }
button,summary,fieldset:not([hidden]) + section .node { cursor:pointer }
.node.chosen rect { stroke:var(--request); stroke-width:3 }
@media screen { .edge.dim { opacity:.18 } .edge-label.dim { fill-opacity:.18 } }
details { margin:16px 0; color:var(--muted) }
@media print { fieldset { display:none } section svg { min-width:0 } }
</style></head><body><main>
<p>${kind} &middot; ${edges.length} ${item}${edges.length === 1 ? '' : 's'}</p>
<h1>${esc(title)}</h1>
<fieldset hidden><legend>Highlight connections</legend><button>All</button>
${nodes.map(n => `<button>${esc(n.label)}</button>`).join('\n')}</fieldset>
<section aria-label="Diagram" tabindex="0">${svg}</section>
<small hidden>Scroll sideways to see the full diagram.</small>
<details><summary>Read as text</summary><ol>
${edges.map(e => `<li>${esc(describe(e, nodes))}</li>`).join('\n')}
</ol></details></main>
<script>(${enhance.toString()})()</script>
</body></html>`;
}

const [input, output, ...extra] = process.argv.slice(2);
const usage = 'usage: node build.mjs <input.json> <output.html|output.svg>';
if (input === '--help') console.log(usage);
else if (!input?.endsWith('.json') || !/\.(html|svg)$/.test(output) || extra.length) {
  console.error(usage);
  process.exitCode = 2;
} else {
  try {
    const model = parse(JSON.parse(readFileSync(input, 'utf8')));
    const svg = render(model);
    writeFileSync(output, output.endsWith('.svg') ? svg : page(model, svg), { flag: 'wx' });
    console.log(output);
  } catch (err) {
    console.error('diagram:', err.message);
    process.exitCode = 1;
  }
}
