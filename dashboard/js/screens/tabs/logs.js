/*
 * Check > Logs tab: every dated run log, newest first, read in place (owner: "when translations fail there's nothing
 * for me to inspect ... those logs should be surfaced in the web views"). The view model is built by
 * extension/src/screens/tabs/logs.ts (LogsView).
 *
 * A row sends its listed id ("select"), never a path. The chosen log's text goes into a <pre> with textContent only:
 * a log holds whatever a program printed. While the chosen log runs the tab asks for its new lines every 2 seconds
 * ("tail"); otherwise it asks every 5 seconds, so a run that starts or ends shows in the list. The timer stops on
 * destroy.
 */
(function (root) {
  "use strict";

  const kit = root.SaropaKit;
  const el = kit.el;
  const t = root.SaropaI18n.t;

  // How often a running log's new lines are read, and how often the list is read again otherwise.
  const TAIL_MS = 2000;
  const LIST_MS = 5000;
  // Outcome to status level: done green, failed red, running a spinner; ended, stopped and unknown neutral (nothing
  // to fix). Fix: "ended" was yellow, but the Ollama server and engine events logs never get an end line, so once
  // their starter closed they warned forever with nothing that could clear it (style guide 7.11). The browser
  // dashboard's Logs page (pages.js LOG_TONES) shows the same neutral.
  const LEVELS = { done: "ok", failed: "problem", running: "checking", ended: "neutral", stopped: "neutral", unknown: "neutral" };

  /** A holder that redraws only when the data it shows changes (as reports.js). */
  function slot(className) {
    const node = el("div", { class: className });
    let shown = null;
    return {
      node: node,
      draw: function (data, build) {
        const key = JSON.stringify(data);
        if (key === shown) { return; }
        shown = key;
        node.replaceChildren();
        kit.append(node, build());
      }
    };
  }

  /** "12 KB": a file size in the reader's number format. */
  function size(bytes) {
    const n = Number(bytes) || 0;
    // Under a kilobyte the bytes themselves; then kilobytes; from a megabyte one decimal of megabytes.
    if (n < 1024) { return t("logs.tab.size.bytes", { n: kit.number(n) }); }
    if (n < 1024 * 1024) { return t("logs.tab.size.kb", { n: kit.number(Math.round(n / 1024)) }); }
    return t("logs.tab.size.mb", { n: (n / (1024 * 1024)).toFixed(1) });
  }

  /** The status mark of an outcome, with its word: one icon per fact (style guide 5.4). */
  function mark(outcome) {
    const level = LEVELS[outcome] || "neutral";
    return kit.status({ level: level, word: t("logs.tab.outcome." + (LEVELS[outcome] ? outcome : "unknown")), compact: true }).node;
  }

  /**
   * The second line of a failed row: its cause and where to read more. A failed run without a recorded cause still
   * says what to do (style guide 7.11: no warning without its fix). An ended row is neutral and has no second line.
   */
  function rowHelp(row) {
    if (row.outcome !== "failed") { return null; }
    const text = row.cause ? t("logs.tab.row_cause", { cause: row.cause }) : t("logs.tab.row_no_cause");
    return el("span", { class: "logs-row-help kit-muted", text: text });
  }

  /** One row: a list item that selects its log; the open row is marked selected. */
  function row(r, selectedId, ctx) {
    const pick = el("button", { type: "button", class: "list-btn logs-row-btn", "aria-pressed": r.id === selectedId ? "true" : "false" }, [
      mark(r.outcome),
      el("span", { class: "logs-row-main" }, [
        el("span", { class: "logs-row-line" }, [
          el("span", { class: "logs-what", text: r.what }),
          r.project ? el("span", { class: "kit-muted", text: r.project }) : null,
          el("span", { class: "kit-muted logs-time", text: t("logs.tab.started", { time: kit.clock(r.at) }) }),
          kit.relTime(r.at),
          el("span", { class: "kit-muted", text: size(r.size) })
        ]),
        rowHelp(r)
      ])
    ]);
    // The click looks pressed at once (style guide 7.9); the next state ends it.
    pick.addEventListener("click", function () {
      kit.setBusy(pick, true);
      ctx.op("select", { id: r.id });
    });
    return el("li", { class: kit.names("kit-row", "logs-row", r.id === selectedId && "is-selected") }, pick);
  }

  /** The list, or the empty state naming where logs will appear (neutral information, nothing to fix). */
  function list(state, ctx) {
    if (!state.rows.length) {
      const folders = state.folders || [];
      return kit.empty(folders.length ? t("logs.tab.none", { folders: folders.join(", ") }) : t("logs.tab.none_anywhere"));
    }
    const selectedId = state.selected ? state.selected.id : null;
    return el("ul", { class: "kit-rows logs-rows" }, state.rows.map(function (r) { return row(r, selectedId, ctx); }));
  }

  /** The note of the last click that changed less than asked, with what to do in its own sentence. */
  function note(n) {
    if (!n) { return null; }
    return el("p", { class: "logs-note", role: "status" }, [
      kit.status({ level: "attention", compact: true }).node,
      el("span", { text: t("logs.tab." + (n.code === "folder_failed" ? "folder_failed" : "gone")) })
    ]);
  }

  /**
   * The chosen log's head: what ran with its outcome, the cause and fix of a failure (or, for a log with no end line,
   * the plain fact), the file and its buttons.
   */
  function viewerHead(s, ctx) {
    const fix = s.outcome === "failed" ? t("logs.tab.failed_fix") : s.outcome === "ended" ? t("logs.tab.ended_note") : null;
    return [
      el("div", { class: "logs-viewer-title" }, [mark(s.outcome), el("h3", { class: "logs-title", text: s.what })]),
      // A failure's cause and its fix are one line, so the warning and what clears it sit together. An ended log's
      // line is information only.
      fix ? el("p", { class: "logs-help", text: (s.cause ? t("logs.tab.row_cause", { cause: s.cause }) + " " : "") + fix }) : null,
      el("p", { class: "kit-muted logs-path", text: t("logs.tab.path", { path: s.path }) }),
      el("div", { class: "kit-actions" }, [
        // Opens the whole file in an editor tab through its token; the screen never sends the path.
        kit.button({ label: t("logs.tab.open_editor"), kind: "secondary", busyOnClick: false, onClick: function () { ctx.openRef(s.ref); } }),
        s.canOpenFolder ? kit.button({ label: t("logs.tab.open_folder"), kind: "secondary", onClick: function () { ctx.op("openFolder"); } }) : null,
        kit.button({ label: t("logs.tab.close"), kind: "secondary", onClick: function () { ctx.op("close"); } })
      ]),
      s.cut ? el("p", { class: "kit-muted", text: t("logs.tab.cut") }) : null,
      s.outcome === "running" ? el("p", { class: "kit-muted", role: "status", text: t("logs.tab.following") }) : null
    ];
  }

  let holder = null;
  let slots = null;
  let text = null;
  let timer = null;
  let timerMs = 0;
  let shownText = null;

  /** Start or change the read-again timer: fast while the chosen log runs, slow otherwise. */
  function schedule(ms, ctx) {
    // The same pace already runs: nothing to change. A page without timers (a test DOM) reads only on clicks.
    if ((timer && timerMs === ms) || typeof root.setInterval !== "function") { return; }
    stop();
    timerMs = ms;
    timer = root.setInterval(function () { ctx.op("tail"); }, ms);
  }

  /** Stop the read-again timer (destroy, or a new pace). */
  function stop() {
    if (timer) { root.clearInterval(timer); }
    timer = null;
    timerMs = 0;
  }

  /** Put the chosen log's text in the <pre>, keeping the reader at the end when they were there. */
  function drawText(s) {
    if (!s) {
      text.hidden = true;
      text.textContent = "";
      shownText = null;
      return;
    }
    text.hidden = false;
    text.setAttribute("aria-label", t("logs.tab.text_label", { name: s.name }));
    const body = s.text || t("logs.tab.empty_file");
    // The same text again: nothing moves, so a reader scrolled up keeps the place.
    if (body === shownText) { return; }
    const atEnd = shownText === null || text.scrollTop + text.clientHeight >= text.scrollHeight - 4;
    text.textContent = body;
    shownText = body;
    // A new log, or a reader at the end of a growing one, follows the newest line.
    if (atEnd) { text.scrollTop = text.scrollHeight; }
  }

  root.SaropaScreen.register("logs", {
    /** Called once: the intro and the parts' holders; the list fills from the first state. */
    mount: function (node, ctx) {
      holder = el("div", { class: "kit-tab logs-tab" });
      node.appendChild(holder);
      slots = { note: slot("logs-slot"), head: slot("logs-slot"), list: slot("logs-slot") };
      text = el("pre", { class: "logs-text", tabindex: "0" });
      text.hidden = true;
      shownText = null;
      const viewer = el("section", { class: "logs-card logs-viewer" },[slots.note.node, slots.head.node, text]);
      const listCard = el("section", { class: "logs-card", "aria-label": t("logs.tab.list_title") },
        [el("h3", { class: "logs-title", text: t("logs.tab.list_title") }), slots.list.node]);
      holder.replaceChildren(el("p", { class: "kit-muted", text: t("logs.tab.intro") }), viewer, listCard);
      slots.viewer = viewer;
    },
    /** A new view model: redraw only the parts that changed, then set the read-again pace. */
    update: function (state, ctx) {
      if (!slots) { return; }
      const s = state.selected;
      slots.viewer.hidden = !s && !state.note;
      slots.note.draw(state.note, function () { return note(state.note); });
      // The text is left out of the head's key: a growing log redraws only the <pre>, never the buttons.
      const head = s ? { id: s.id, what: s.what, outcome: s.outcome, cause: s.cause, path: s.path, cut: s.cut, ref: s.ref,
        folder: s.canOpenFolder } : null;
      slots.head.draw(head, function () { return s ? viewerHead(s, ctx) : null; });
      drawText(s);
      slots.list.draw({ rows: state.rows, folders: state.folders, selected: s ? s.id : null },
        function () { return list(state, ctx); });
      schedule(s && s.outcome === "running" ? TAIL_MS : LIST_MS, ctx);
    },
    destroy: function () {
      stop();
      if (holder) { holder.remove(); }
      holder = null;
      slots = null;
      text = null;
      shownText = null;
    }
  });
})(typeof window !== "undefined" ? window : globalThis);
