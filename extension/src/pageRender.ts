/*
 * The HTML of one sidebar page (pure): headings, labels, inputs, buttons and result text in
 * document order. Looks come only from pageStyle.ts (VS Code theme variables), through classes;
 * there are no style attributes.
 *
 * Safety in the page itself:
 *   - every text is HTML-escaped;
 *   - a strict Content-Security-Policy: no network, scripts and styles only with this load's nonce;
 *   - an apply button is disabled until its preview ran on the current values (the panel re-checks);
 *   - an unwired function is plain text in a list, never a button.
 */
import { Card, Page, PageId, Values, functionName, unwiredOn } from "./pageSpecs";
import { PAGE_CSS } from "./pageStyle";
import { Progress, Summary, elapsedText } from "./runReport";
import { Translate } from "./types";

/** What one card shows besides its fields. */
export interface CardState {
  values: Values;
  /** The run now going, if any. */
  running?: { action: string; started: number; progress: Progress };
  /** A confirmation waiting for its click. */
  confirm?: { action: string; text: string; key: string };
  /** The plain summary of the last finished run. */
  summary?: Summary;
  /** The last result: which action, its outcome line, and the log file with a note about it. */
  result?: { action: string; line: string; ok: boolean; log?: string; logNote?: string; command?: string };
  /** Preview action ids that ran on the current values (they unlock their applies). */
  previewed: string[];
}

/** The page state the panel renders. */
export interface PageState {
  /** The project header: a line of text and optional buttons (VS Code commands). */
  header: { line: string; details?: string[]; buttons: { label: string; command: string }[] };
  cards: Record<string, CardState>;
  /** Hide buttons that need translation features (features.ts). */
  translationFeatures: boolean;
}

/**
 * The one primary button of each page (VS Code guideline: one primary action per view); every other
 * button is secondary. A header button (nothing works until it is used) takes the primary instead.
 */
export const PRIMARY_ACTION: Record<PageId, string> = {
  projects: "projects.list", tool: "build.full", project: "build.full", engines: "table.show", settings: "setup.check", overview: "audit.run",
  problems: "findings.list", reports: "report.create", translate: "variants.preview",
  review: "levels.list", benchmark: "bench.preview",
};

/** HTML-escape one text. */
export function esc(value: unknown): string {
  return String(value ?? "").replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;").replace(/'/g, "&#39;");
}

/** The fields of one card. */
function fields(card: Card, state: CardState): string {
  return card.fields.map((f) => {
    const id = `${card.id}--${f.id}`;
    const value = state.values[f.id];
    if (f.kind === "check") {
      return `<div class="field check"><label><input type="checkbox" id="${esc(id)}" data-card="${esc(card.id)}" data-field="${esc(f.id)}"${value === true ? " checked" : ""}> ${esc(f.label)}</label></div>`;
    }
    if (f.kind === "select") {
      const options = (f.options || []).map((o) =>
        `<option value="${esc(o.value)}"${o.value === value ? " selected" : ""}>${esc(o.label)}</option>`).join("");
      return `<div class="field"><label for="${esc(id)}">${esc(f.label)}</label><select id="${esc(id)}" data-card="${esc(card.id)}" data-field="${esc(f.id)}">${options}</select></div>`;
    }
    return `<div class="field"><label for="${esc(id)}">${esc(f.label)}</label><input type="text" id="${esc(id)}" data-card="${esc(card.id)}" data-field="${esc(f.id)}" value="${esc(value)}" placeholder="${esc(f.hint || "")}"></div>`;
  }).join("\n");
}

/** The buttons of one card. */
function buttons(card: Card, state: CardState, features: boolean, primary: string): string {
  return card.actions
    // A translation-only button is not shown at all in a build without translation features.
    .filter((a) => features || !a.translationOnly)
    .map((a) => {
      const waiting = !!a.needs && !state.previewed.includes(a.needs);
      const off = waiting || !!state.running;
      const attrs = a.gate === "command"
        ? `data-command="${esc(a.command)}"`
        : `data-card="${esc(card.id)}" data-action="${esc(a.id)}"`;
      const look = a.id === primary ? ' class="primary"' : "";
      return `<button type="button"${look} ${attrs}${off ? " disabled" : ""}>${esc(a.label)}</button>`;
    }).join(" ");
}

/** The progress line of a running action: done of total and percent only when the output tells. */
function progressText(p: Progress, t: Translate): string {
  const parts = [p.step];
  if (p.total !== undefined) {
    parts.push(t("{done} of {total} done", { done: p.done ?? 0, total: p.total }));
  }
  if (p.percent !== undefined) {
    parts.push(`${p.percent}%`);
  }
  if (p.tests) {
    parts.push(t("{count} tests run", { count: p.tests }));
  }
  return parts.join(" - ");
}

/** Spinner, current step, bar, ticking elapsed time and Cancel. No raw output. */
function running(card: Card, run: NonNullable<CardState["running"]>, t: Translate): string {
  const label = card.actions.find((a) => a.id === run.action)?.label || "";
  const bar = run.progress.percent === undefined ? "<progress></progress>"
    : `<progress max="100" value="${run.progress.percent}"></progress>`;
  return `<div id="run-${esc(card.id)}"><p role="status"><span class="spin" aria-hidden="true"></span> ${esc(t("Running: {action}", { action: label }))}</p>`
    + `<p data-part="step">${esc(progressText(run.progress, t))}</p><p>${bar}</p>`
    + `<p>${esc(t("Time elapsed:"))} <span data-started="${run.started}">${esc(elapsedText(Date.now() - run.started))}</span></p>`
    + `<p><button type="button" data-card="${esc(card.id)}" data-cancel="1">${esc(t("Cancel"))}</button></p>`
    + `</div>`;
}

/** A button under a result. */
function next(card: Card, what: string, label: string): string {
  return `<button type="button" data-card="${esc(card.id)}" data-next="${what}">${esc(label)}</button>`;
}

/** The path of the run's log file as a link that opens it. */
function logLink(card: Card, state: CardState, t: Translate): string {
  const r = state.result;
  if (!r?.log) {
    return "";
  }
  return `<p>${esc(t("Full log:"))} <a href="#" data-card="${esc(card.id)}" data-next="log">${esc(r.log)}</a>${
    r.logNote ? ` ${esc(r.logNote)}` : ""}</p>`;
}

/** The verdict first and large, a line per step, what failed and the next buttons. */
function summary(card: Card, s: Summary, t: Translate): string {
  const mark = { ok: "\u2713", warn: "!", bad: "\u2715", muted: "-" };
  const items = (lines: string[]) => lines.length ? `<ul>${lines.map((l) => `<li>${esc(l)}</li>`).join("")}</ul>` : "";
  const steps = s.steps.map((step) => `<li class="${step.tone}">${mark[step.tone]} ${esc(step.name)}: ${esc(step.outcome)}${
    step.elapsed ? ` (${esc(step.elapsed)})` : ""}</li>`).join("");
  const buttons = [
    s.tone === "bad" ? next(card, "retry", t("Retry")) : "",
    s.file ? next(card, "file", t("Open File")) : "",
    s.problems ? next(card, "problems", t("Open Problems")) : "",
  ].join(" ").trim();
  return `<p role="status" class="verdict ${s.tone}">${mark[s.tone]} ${esc(s.headline)}</p><ul class="steps">${steps}</ul>`
    + items(s.failures) + items(s.lines) + (s.note ? `<p>${esc(s.note)}</p>` : "") + (buttons ? `<p>${buttons}</p>` : "");
}

/** The result area of one card: the live run, else the summary or outcome line with the log link. */
function result(card: Card, state: CardState, t: Translate): string {
  if (state.running) {
    return running(card, state.running, t);
  }
  // Inline confirmation: names what will run; only this click runs it.
  if (state.confirm) {
    const label = card.actions.find((a) => a.id === state.confirm!.action)?.label || "";
    return `<div class="confirm" role="alert"><p>${esc(state.confirm.text)}</p><div class="actions">`
      + `<button type="button" data-card="${esc(card.id)}" data-confirm="confirm">${esc(label)}</button>`
      + `<button type="button" data-card="${esc(card.id)}" data-confirm="decline">${esc(t("Cancel"))}</button></div></div>`;
  }
  if (!state.result) {
    return "";
  }
  const body = state.summary ? summary(card, state.summary, t) : `<p role="status">${esc(state.result.line)}</p>`;
  const command = state.result.command
    ? `<p><code>${esc(state.result.command)}</code></p><div class="actions">${next(card, "copy", t("Copy Command"))}</div>` : "";
  return body + command + logLink(card, state, t);
}

/** The whole page document. */
export function renderPage(page: Page, state: PageState, t: Translate, nonce: string, cspSource: string): string {
  // Details are facts about the current project (Project page only).
  const details = state.header.details?.length ? `<ul>${state.header.details.map((d) => `<li>${esc(d)}</li>`).join("")}</ul>` : "";
  const header = `<p>${esc(state.header.line)}</p>` + details + (state.header.buttons.length
    ? `<div class="actions">${state.header.buttons.map((b, i) =>
      `<button type="button"${i === 0 ? ' class="primary"' : ""} data-command="${esc(b.command)}">${esc(b.label)}</button>`).join(" ")}</div>` : "");
  // With a header button on the page, no card button is primary as well.
  const primary = state.header.buttons.length ? "" : PRIMARY_ACTION[page.id];
  const cards = page.cards.map((card) => {
    const cs = state.cards[card.id] || { values: {}, previewed: [] };
    return `<section aria-labelledby="h-${esc(card.id)}">\n<h2 id="h-${esc(card.id)}">${esc(card.title)}</h2>\n${fields(card, cs)}\n<div class="actions">${buttons(card, cs, state.translationFeatures, primary)}</div>\n${result(card, cs, t)}\n</section>`;
  }).join("\n");
  const unwired = unwiredOn(page.id);
  // Functions not offered yet are named in plain text so the gap is visible, never clickable.
  const later = unwired.length ? `<section class="note" aria-labelledby="h-later">\n<h2 id="h-later">${esc(t("Not in this version"))}</h2>\n<ul>${
    unwired.map((f) => `<li>${esc(functionName(t, f.id))}</li>`).join("")}</ul>\n</section>` : "";
  return `<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; img-src ${esc(cspSource)}; script-src 'nonce-${esc(nonce)}'; style-src 'nonce-${esc(nonce)}';">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>${esc(t("Saropa: {page}", { page: page.title }))}</title>
<style nonce="${esc(nonce)}">${PAGE_CSS}</style>
</head>
<body>
<p class="brand">${esc(t("Saropa Translate"))}</p>
<h1>${esc(page.title)}</h1>
${header}
${cards}
${later}
<script nonce="${esc(nonce)}">${PAGE_SCRIPT}</script>
</body>
</html>`;
}

/**
 * The page's only script: it sends the card's field values with each click, and every field change
 * (so the panel drops a stale preview). It holds no logic of its own; the panel decides everything.
 */
const PAGE_SCRIPT = `
(function () {
  var vscode = acquireVsCodeApi();
  // All field values of one card, read from the inputs that name it.
  function values(card) {
    var out = {};
    document.querySelectorAll('[data-card="' + card + '"][data-field]').forEach(function (el) {
      out[el.getAttribute('data-field')] = el.type === 'checkbox' ? el.checked : el.value;
    });
    return out;
  }
  document.addEventListener('click', function (e) {
    var el = e.target.closest('button, a[data-next]');
    if (!el || el.disabled) { return; }
    // A VS Code command button (choose a folder, open a view).
    if (el.hasAttribute('data-command')) {
      vscode.postMessage({ type: 'command', command: el.getAttribute('data-command') });
      return;
    }
    var card = el.getAttribute('data-card');
    if (el.hasAttribute('data-cancel')) { vscode.postMessage({ type: 'cancel', card: card }); el.disabled = true; return; }
    if (el.hasAttribute('data-confirm')) { el.disabled = true; vscode.postMessage({ type: el.getAttribute('data-confirm'), card: card }); return; }
    if (el.hasAttribute('data-next')) { vscode.postMessage({ type: 'next', card: card, action: el.getAttribute('data-next') }); return; }
    vscode.postMessage({ type: 'run', card: card, action: el.getAttribute('data-action'), values: values(card) });
  });
  // Any edit makes earlier previews of that card stale; the panel re-renders with applies disabled.
  document.addEventListener('change', function (e) {
    var card = e.target.getAttribute && e.target.getAttribute('data-card');
    if (card) { vscode.postMessage({ type: 'change', card: card, values: values(card) }); }
  });
  // Elapsed time ticks here, so it moves even while the run prints nothing.
  setInterval(function () {
    document.querySelectorAll('[data-started]').forEach(function (el) {
      var s = Math.max(0, Math.floor((Date.now() - Number(el.getAttribute('data-started'))) / 1000));
      el.textContent = s < 60 ? s + ' s' : Math.floor(s / 60) + ' min ' + ('0' + (s % 60)).slice(-2) + ' s';
    });
  }, 1000);
  // Live progress replaces only the step and bar, so typed fields are left alone.
  window.addEventListener('message', function (e) {
    var m = e.data;
    if (!m || m.type !== 'progress') { return; }
    var box = document.getElementById('run-' + m.card);
    if (!box) { return; }
    var p = m.running.progress;
    var parts = [p.step];
    if (p.total !== undefined) { parts.push((p.done || 0) + ' / ' + p.total); }
    if (p.percent !== undefined) {
      parts.push(p.percent + '%');
      var bar = box.querySelector('progress');
      bar.max = 100;
      bar.value = p.percent;
    }
    if (p.tests) { parts.push('tests: ' + p.tests); }
    box.querySelector('[data-part="step"]').textContent = parts.join(' - ');
  });
})();`;
