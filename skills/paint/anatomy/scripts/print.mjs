import { chromeArgs, chromePath } from "./chrome.mjs";
import { spawnSync } from "node:child_process";
import { closeSync, existsSync, mkdtempSync, openSync, readFileSync, renameSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { basename, dirname, join, resolve } from "node:path";
import { fileURLToPath, pathToFileURL } from "node:url";
import { FORMATS, PAPER, pagesOf, sheetHtml } from "./print-sheet.mjs";

const HERE = dirname(fileURLToPath(import.meta.url));
const DRIVE = join(HERE, "drive.mjs");

function usage() {
  console.log(`Print an Anatomy figure as HTML and PDF on A4 or US Letter.

  node print.mjs <sheet.mjs> [--format poster|drawing|detailed|all] [--letter] [--png] [--out name]

  sheet.mjs     a module whose default export names the built page, the poses to capture, the parts and the text
                (see references/print.md and examples/raptor-engine/sheet.mjs)
  --format f    poster (one page, big title, numbers and a legend; the default), drawing (one page, parts list,
                specification and a strip of steps), detailed (2-4 pages with all the parts, steps,
                close-ups and the why), or all
  --letter      US Letter instead of A4
  --png         also write a preview PNG of the sheet
  --out name    output base name (default: the spec's out, else the page name)

Writes <name>-<format>-a4.html and .pdf next to the spec. --letter changes the suffix to -letter.`);
}

export { chromePath };

export function captureScript(spec) {
  const config = {
    layers: spec.layers ?? ".iso-stage svg.iso-svg, .iso-plate svg.iso-svg",
    strip: spec.strip ?? [],
    parts: (spec.parts ?? []).filter((part) => part.select).map(({ id, select }) => ({ id, select })),
    frame: spec.rasterSelector ?? ".iso-stage",
  };
  return `(() => {
  const C = ${JSON.stringify(config)};
  const TONES = ["hi", "mid", "lo", "dot"];
  const layers = [...document.querySelectorAll(C.layers)].filter((svg) => svg.viewBox && svg.viewBox.baseVal && svg.viewBox.baseVal.width);
  if (!layers.length) return { __print: true, error: "no layers match " + C.layers };
  const base = layers[0];
  const vbox = base.viewBox.baseVal;
  const rect = base.getBoundingClientRect();
  const k = vbox.width / rect.width;
  const toVb = (b) => [vbox.x + (b.left - rect.left) * k, vbox.y + (b.top - rect.top) * k, vbox.x + (b.right - rect.left) * k, vbox.y + (b.bottom - rect.top) * k];
  const sets = C.parts.map((part) => ({ id: part.id, els: layers.map((svg) => [...svg.querySelectorAll(part.select)]) }));
  const boxes = {};
  const anchors = {};
  for (const set of sets) {
    let box = null;
    let best = null;
    for (const el of set.els.flat()) {
      const b = el.getBoundingClientRect();
      if (!b.width && !b.height) continue;
      const v = toVb(b);
      box = box ? [Math.min(box[0], v[0]), Math.min(box[1], v[1]), Math.max(box[2], v[2]), Math.max(box[3], v[3])] : v;
      for (const shape of el.matches("path,circle,ellipse,rect,polygon") ? [el] : el.querySelectorAll("path,circle,ellipse,rect,polygon")) {
        if (shape.closest(".iso-halo, [class*=halo]")) continue;
        const s = shape.getBoundingClientRect();
        const area = s.width * s.height;
        if (!best || area > best.area) best = { area, at: [(toVb(s)[0] + toVb(s)[2]) / 2, (toVb(s)[1] + toVb(s)[3]) / 2] };
      }
    }
    if (box) boxes[set.id] = box.map((n) => Math.round(n * 10) / 10);
    if (best) anchors[set.id] = best.at.map((n) => Math.round(n * 10) / 10);
  }
  const html = layers.map((svg, index) => {
    const live = new Map();
    for (const set of sets) for (const el of set.els[index]) live.set(el, set.id);
    const clone = svg.cloneNode(true);
    const walkLive = [...svg.querySelectorAll("*")];
    const walkClone = [...clone.querySelectorAll("*")];
    walkLive.forEach((el, at) => {
      const id = live.get(el);
      if (!id) return;
      const cs = getComputedStyle(el);
      const tokens = TONES.map((tone) => "--anatomy-" + tone + ":var(--on-" + id + "-" + tone + ",var(--part-" + tone + "," + (cs.getPropertyValue("--anatomy-" + tone).trim() || "currentColor") + "))").join(";");
      const target = walkClone[at];
      const own = target.getAttribute("style");
      target.setAttribute("style", (own ? own.replace(/;?\\s*$/, ";") : "") + tokens + ";display:var(--show-" + id + "," + (cs.display === "none" ? "none" : "inline") + ")");
      target.setAttribute("data-print-part", id);
    });
    for (const sel of C.strip) clone.querySelectorAll(sel).forEach((el) => el.remove());
    clone.querySelectorAll("title,desc").forEach((el) => el.remove());
    clone.querySelectorAll("[id]").forEach((el) => el.setAttribute("id", "ps" + index + "-" + el.id));
    let inner = clone.innerHTML;
    clone.querySelectorAll("[id]").forEach((el) => {
      const old = el.id.slice(("ps" + index + "-").length);
      inner = inner.split("url(#" + old + ")").join("url(#" + el.id + ")").split('href="#' + old + '"').join('href="#' + el.id + '"');
    });
    return inner;
  });
  let content = null;
  for (const svg of layers) for (const el of svg.children) {
    if (el.tagName === "defs" || el.tagName === "title" || el.tagName === "desc") continue;
    const b = el.getBoundingClientRect();
    if (!b.width || !b.height) continue;
    const v = toVb(b);
    content = content ? [Math.min(content[0], v[0]), Math.min(content[1], v[1]), Math.max(content[2], v[2]), Math.max(content[3], v[3])] : v;
  }
  const css = [...document.querySelectorAll("style")].map((s) => s.textContent).join("\\n");
  const r = (document.querySelector(C.frame) || base.parentElement).getBoundingClientRect();
  return { __print: true, vb: [vbox.x, vbox.y, vbox.width, vbox.height], content: content && [content[0], content[1], content[2] - content[0], content[3] - content[1]].map((n) => Math.round(n * 10) / 10), k, offset: [(rect.left - r.left), (rect.top - r.top)], layers: html, boxes, anchors, css, readout: (document.querySelector("[data-readout]") || {}).textContent || "" };
})()`;
}

function drive(page, actions, { reduced, width, height }) {
  const profile = mkdtempSync(join(tmpdir(), "iso-print-"));
  const file = join(profile, "actions.json");
  writeFileSync(file, JSON.stringify(actions));
  const args = [DRIVE, page, "--actions", file, "--width", String(width), "--height", String(height)];
  if (reduced) args.push("--reduced");
  const log = join(profile, "out.txt");
  const fd = openSync(log, "w");
  const run = spawnSync(process.execPath, args, { stdio: ["ignore", fd, "pipe"], encoding: "utf8", maxBuffer: 1 << 26 });
  closeSync(fd);
  const stdout = readFileSync(log, "utf8");
  rmSync(profile, { recursive: true, force: true });
  if (run.status !== 0) throw new Error(`drive.mjs failed:\n${(run.stderr || stdout || "").slice(-2000)}`);
  return stdout
    .split("\n")
    .filter((line) => line.startsWith("eval: "))
    .map((line) => JSON.parse(line.slice(6)));
}

export async function capture(spec, pagePath) {
  const options = { reduced: spec.reduced ?? true, width: spec.width ?? 1200, height: spec.height ?? 1200 };
  const views = Object.entries(spec.views ?? { rest: {} });
  const script = captureScript(spec);
  const actions = [["wait", spec.settle ?? 1200]];
  for (const [, view] of views) actions.push(...(view.actions ?? []), ["eval", script], ...(view.reset ?? []));
  const results = drive(pagePath, actions, options).filter((result) => result && result.__print);
  if (results.length !== views.length) throw new Error(`expected ${views.length} captures, got ${results.length}`);
  const out = { views: {}, css: "" };
  results.forEach((result, index) => {
    if (result.error) throw new Error(result.error);
    out.css = result.css;
    const [name, view] = views[index];
    out.views[name] = { vb: result.vb, content: result.content, layers: result.layers, boxes: result.boxes, anchors: result.anchors, k: result.k, offset: result.offset, readout: result.readout, raster: view.raster ? true : undefined };
  });
  const rasters = views.filter(([, view]) => view.raster);
  if (rasters.length) {
    const dir = mkdtempSync(join(tmpdir(), "iso-print-shots-"));
    const shots = [["wait", spec.settle ?? 1200]];
    for (const [name, view] of views) {
      shots.push(...(view.actions ?? []));
      if (view.raster) {
        const captured = out.views[name];
        const region = view.raster.region ?? captured.vb;
        const [vx, vy] = captured.vb;
        const box = [(region[0] - vx) / captured.k + captured.offset[0], (region[1] - vy) / captured.k + captured.offset[1], region[2] / captured.k, region[3] / captured.k].map((n) => Math.round(n));
        shots.push(["shot", join(dir, `${name}.png`), view.raster.selector ?? spec.rasterSelector ?? ".iso-stage", view.raster.scale ?? 2, box]);
        out.views[name].raster = { region, file: join(dir, `${name}.png`) };
      }
      shots.push(...(view.reset ?? []));
    }
    drive(pagePath, shots, options);
    for (const [name] of rasters) {
      const raster = out.views[name].raster;
      if (!existsSync(raster.file)) throw new Error(`raster shot for ${name} was not written`);
      raster.href = `data:image/png;base64,${readFileSync(raster.file).toString("base64")}`;
      delete raster.file;
    }
    rmSync(dir, { recursive: true, force: true });
  }
  return out;
}

// Keep all formats beside their destinations until every Chrome run succeeds.
function renderSheets(sheets) {
  const binary = chromePath();
  if (!binary) throw new Error("No Chrome found. Set CHROME_PATH to a Chrome or Chromium binary.");
  const work = mkdtempSync(join(dirname(resolve(sheets[0].pdfFile)), ".iso-print-"));
  const common = [...chromeArgs(join(work, "profile")), "--disable-gpu", "--mute-audio"];
  const outputs = [];
  const stage = (file) => {
    const path = join(work, basename(file));
    outputs.push([path, file]);
    return path;
  };
  const render = (file, args) => {
    const run = spawnSync(binary, [...common, ...args], { stdio: "ignore", timeout: 120000 });
    if (run.error) throw run.error;
    if (run.status !== 0) throw new Error(`Chrome failed rendering ${basename(file)} (exit ${run.signal ?? run.status})`);
    if (!existsSync(file)) throw new Error(`Chrome did not write ${basename(file)}`);
    return readFileSync(file);
  };

  try {
    const results = sheets.map(({ html, htmlFile, pdfFile, png, paper, pages: expected = 1 }) => {
      const source = html === undefined ? htmlFile : stage(htmlFile);
      if (html !== undefined) writeFileSync(source, html);
      const url = pathToFileURL(source).href;
      const pdf = stage(pdfFile);
      const data = render(pdf, ["--no-pdf-header-footer", `--print-to-pdf=${pdf}`, url]).toString("latin1");
      if (!data.startsWith("%PDF-") || !data.trimEnd().endsWith("%%EOF")) throw new Error(`Invalid PDF: ${pdfFile}`);
      const pages = (data.match(/\/Type\s*\/Page(?![s\w])/g) ?? []).length;
      if (pages !== expected) throw new Error(`${pdfFile} should print on ${expected} page(s) but runs to ${pages}. Shorten the text or the steps until it fits.`);
      if (png) {
        const preview = stage(png);
        const image = render(preview, ["--force-device-scale-factor=2", `--window-size=${paper.px[0]},${paper.px[1] * expected}`, `--screenshot=${preview}`, `${url}?print`]);
        if (image.subarray(0, 8).toString("hex") !== "89504e470d0a1a0a" || image.subarray(-8, -4).toString() !== "IEND") {
          throw new Error(`Invalid PNG: ${png}`);
        }
      }
      return { pages, bytes: data.length };
    });
    for (const [from, to] of outputs) renameSync(from, to);
    return results;
  } finally {
    rmSync(work, { recursive: true, force: true });
  }
}

export function printPdf(htmlFile, pdfFile, { png, paper, pages } = {}) {
  return renderSheets([{ htmlFile, pdfFile, png, paper, pages }])[0];
}

async function main() {
  const argv = process.argv.slice(2);
  if (!argv.length || argv.includes("--help") || argv.includes("-h")) {
    usage();
    process.exit(argv.length ? 0 : 1);
  }
  const rest = [];
  const options = { letter: false, png: false, out: null, format: null };
  for (let index = 0; index < argv.length; index++) {
    const arg = argv[index];
    if (arg === "--letter") options.letter = true;
    else if (arg === "--png") options.png = true;
    else if (arg === "--out") options.out = argv[++index];
    else if (arg === "--format") options.format = argv[++index];
    else rest.push(arg);
  }
  const specFile = resolve(rest[0]);
  const spec = (await import(pathToFileURL(specFile).href)).default;
  const dir = dirname(specFile);
  const pagePath = resolve(dir, spec.page);
  if (!existsSync(pagePath)) throw new Error(`no built page at ${pagePath}; build the figure with --light first`);
  const paper = options.letter ? PAPER.letter : PAPER.a4;
  const formats = options.format === "all" ? FORMATS : [options.format ?? spec.format ?? "poster"];
  for (const format of formats) if (!FORMATS.includes(format)) throw new Error(`unknown format "${format}"; use one of ${FORMATS.join(", ")} or all`);
  const base = options.out ?? spec.out ?? spec.page.replace(/(-light)?\.html$/, "");
  const captured = await capture(spec, pagePath);
  for (const part of spec.parts ?? []) {
    if (part.select && !captured.views[spec.main.view].boxes[part.id]) console.warn(`warning: part ${part.id} matched nothing in view ${spec.main.view}`);
  }
  const sheets = formats.map((format) => {
    const name = `${base}-${format}-${options.letter ? "letter" : "a4"}`;
    const html = sheetHtml(captured, spec, paper, format);
    const htmlFile = join(dir, `${name}.html`);
    const pdfFile = join(dir, `${name}.pdf`);
    const png = options.png ? join(dir, `${name}.png`) : null;
    return { name, html, htmlFile, pdfFile, png, paper, pages: pagesOf(format, spec) };
  });
  renderSheets(sheets).forEach(({ pages, bytes }, index) => {
    const { name, html, png } = sheets[index];
    console.log(`wrote ${name}.html (${(html.length / 1024).toFixed(0)} KB) and ${name}.pdf (${(bytes / 1024).toFixed(0)} KB, ${pages} page${pages === 1 ? "" : "s"})${png ? ` and ${name}.png` : ""}`);
  });
}

if (process.argv[1] && resolve(process.argv[1]) === fileURLToPath(import.meta.url)) await main();
