/*
 * The HTML of one sidebar page (pure). Plain markup on purpose: no style attributes, no classes for
 * looks and no stylesheet. Another workstream owns the web views' colors and animation, so this file
 * only lays out headings, labels, inputs, buttons and result text in document order.
 *
 * Safety in the page itself:
 *   - every text is HTML-escaped;
 *   - a strict Content-Security-Policy: no network, scripts only with this load's nonce;
 *   - an apply button is disabled until its preview ran on the current values (the panel re-checks);
 *   - an unwired function is plain text in a list, never a button.
 */
import { Card, Page, Values, functionName, unwiredOn } from "./pageSpecs";
import { Translate } from "./types";

/** What one card shows besides its fields. */
export interface CardState {
  values: Values;
  /** Action id now running, if any. */
  running?: string;
  /** The last result: which action, its outcome line and its output text. */
  result?: { action: string; line: string; output: string; ok: boolean };
  /** Preview action ids that ran on the current values (they unlock their applies). */
  previewed: string[];
}

/** The page state the panel renders. */
export interface PageState {
  /** The project header: a line of text and optional buttons (VS Code commands). */
  header: { line: string; buttons: { label: string; command: string }[] };
  cards: Record<string, CardState>;
  /** Hide buttons that need translation features (features.ts). */
  translationFeatures: boolean;
}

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
      return `<p><label><input type="checkbox" id="${esc(id)}" data-card="${esc(card.id)}" data-field="${esc(f.id)}"${value === true ? " checked" : ""}> ${esc(f.label)}</label></p>`;
    }
    if (f.kind === "select") {
      const options = (f.options || []).map((o) =>
        `<option value="${esc(o.value)}"${o.value === value ? " selected" : ""}>${esc(o.label)}</option>`).join("");
      return `<p><label for="${esc(id)}">${esc(f.label)}</label><br><select id="${esc(id)}" data-card="${esc(card.id)}" data-field="${esc(f.id)}">${options}</select></p>`;
    }
    return `<p><label for="${esc(id)}">${esc(f.label)}</label><br><input type="text" id="${esc(id)}" data-card="${esc(card.id)}" data-field="${esc(f.id)}" value="${esc(value)}" placeholder="${esc(f.hint || "")}"></p>`;
  }).join("\n");
}

/** The buttons of one card. */
function buttons(card: Card, state: CardState, features: boolean): string {
  return card.actions
    // A translation-only button is not shown at all in a build without translation features.
    .filter((a) => features || !a.translationOnly)
    .map((a) => {
      const waiting = !!a.needs && !state.previewed.includes(a.needs);
      const off = waiting || !!state.running;
      const attrs = a.gate === "command"
        ? `data-command="${esc(a.command)}"`
        : `data-card="${esc(card.id)}" data-action="${esc(a.id)}"`;
      return `<button type="button" ${attrs}${off ? " disabled" : ""}>${esc(a.label)}</button>`;
    }).join(" ");
}

/** The result area of one card: the running line, else the last outcome and its output. */
function result(card: Card, state: CardState, t: Translate): string {
  if (state.running) {
    const label = card.actions.find((a) => a.id === state.running)?.label || "";
    return `<p role="status">${esc(t("Running: {action}", { action: label }))}</p>`;
  }
  if (!state.result) {
    return "";
  }
  const output = state.result.output ? `<pre>${esc(state.result.output)}</pre>` : "";
  return `<p role="status">${esc(state.result.line)}</p>${output}`;
}

/** The whole page document. */
export function renderPage(page: Page, state: PageState, t: Translate, nonce: string, cspSource: string): string {
  const header = `<p>${esc(state.header.line)}</p>` + (state.header.buttons.length
    ? `<p>${state.header.buttons.map((b) => `<button type="button" data-command="${esc(b.command)}">${esc(b.label)}</button>`).join(" ")}</p>` : "");
  const cards = page.cards.map((card) => {
    const cs = state.cards[card.id] || { values: {}, previewed: [] };
    return `<section aria-labelledby="h-${esc(card.id)}">\n<h2 id="h-${esc(card.id)}">${esc(card.title)}</h2>\n${fields(card, cs)}\n<p>${buttons(card, cs, state.translationFeatures)}</p>\n${result(card, cs, t)}\n</section>`;
  }).join("\n<hr>\n");
  const unwired = unwiredOn(page.id);
  // Functions not offered yet are named in plain text so the gap is visible, never clickable.
  const later = unwired.length ? `<hr>\n<section aria-labelledby="h-later">\n<h2 id="h-later">${esc(t("Not in this version"))}</h2>\n<ul>${
    unwired.map((f) => `<li>${esc(functionName(t, f.id))}</li>`).join("")}</ul>\n</section>` : "";
  return `<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; img-src ${esc(cspSource)}; script-src 'nonce-${esc(nonce)}';">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>${esc(page.title)}</title>
</head>
<body>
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
    var el = e.target.closest('button');
    if (!el || el.disabled) { return; }
    // A VS Code command button (choose a folder, open a view).
    if (el.hasAttribute('data-command')) {
      vscode.postMessage({ type: 'command', command: el.getAttribute('data-command') });
      return;
    }
    var card = el.getAttribute('data-card');
    vscode.postMessage({ type: 'run', card: card, action: el.getAttribute('data-action'), values: values(card) });
  });
  // Any edit makes earlier previews of that card stale; the panel re-renders with applies disabled.
  document.addEventListener('change', function (e) {
    var card = e.target.getAttribute && e.target.getAttribute('data-card');
    if (card) { vscode.postMessage({ type: 'change', card: card, values: values(card) }); }
  });
})();`;
