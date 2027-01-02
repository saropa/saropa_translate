/*
 * Audit > Issues tab: the tool's own record of the open project's issues (plans/history/2026.12/2026.12.01/issues_page_per_project.md).
 * The view model is built by extension/src/screens/tabs/issues.ts (issuesModel.ts IssuesState); this file
 * draws it and sends back what the user did. Filtering and searching happen here, so they answer at once;
 * every change to the record goes to the extension as an op.
 *
 * Layout, top to bottom: the state (first check, not available, failure with the last good list), the
 * top block (plan 5.7: one status, the fact with its number, and beside it the one blue button, the fix of
 * the first open issue; also the Update Issue List fix when the record missed a check), the list card
 * (filter chips, language, kind, search, Clear Filters, then the issues in kind groups that start closed,
 * plan 5.3), the Report an Issue form, and for developers the reported bugs card.
 *
 * Every issue is one expander holding all of itself: what is wrong, where, its fix button (or exactly
 * what to change, with links to file and line), examples, note, history and Ignore. Opening one never
 * changes anything elsewhere on the screen (owner ruling).
 *
 * Rules kept: text only through textContent (kit.el); colors only through css classes; the top block is the
 * one worded warning (rows show their severity icon only); one blue button per issue card, the rest gray;
 * questions, progress and results appear in the card whose button asked (run slots); typed text survives
 * redraws.
 */
(function (root) {
  "use strict";

  const kit = root.SaropaKit;
  const i18n = root.SaropaI18n;
  const t = i18n.t;
  const el = kit.el;
  const tp = kit.tp;

  // The status segment's choices: Open is everything still to fix (open and back again); Ignored is
  // what a person accepted on purpose, kept apart so it neither hides nor nags.
  const SEGMENTS = ["open", "back", "fixed", "ignored", "all"];
  // The kinds in their fixed order (issues.v1 sources); an unknown one is grouped under "other".
  const SOURCES = ["texts", "settings", "unused", "extra", "saved", "manual"];
  // The tool's own words for a reported bug's check state, as a status level (developer card).
  // not_audited and no_check are neutral facts: no control on this card can run a check for them, so a warning
  // marker there would have no fix (UI_STYLE_GUIDE 7.11). "detected" keeps red; the card's sentence and Open Report are its fix.
  const REPORT_LEVELS = { resolved: "ok", checks_clear: "ok", detected: "problem", not_audited: "neutral", no_check: "neutral" };
  // Trend strip geometry in drawing units (the svg scales to the card): one step per check, a gap between
  // bars, and the height of each half (opened above the line, fixed below it).
  const TREND_STEP = 10;
  const TREND_GAP = 3;
  const TREND_HALF = 16;
  // Screen pixels per check: 14 checks are 224 px, inside a 380 px card with its padding.
  const TREND_PX = 16;
  // refused and gone are neutral facts (the tool declined, or the issue left the list): nothing on the card clears
  // them, so no warning marker (7.11). invalid and empty name the field to correct; failed adds its retry sentence.
  const NOTE_LEVELS = { added: "ok", noted: "ok", closed: "ok", ignored: "ok", unignored: "ok", synced: "ok", refused: "neutral", invalid: "attention",
    empty: "attention", gone: "neutral", failed: "problem", history: "problem", fixed: "ok", unsaved: "attention", partial: "attention" };
  // The status of one issue after Fix All; unsaved has its button, partial and failed say what to do.
  const ALL_LEVELS = { fixed: "ok", unsaved: "attention", partial: "attention", failed: "problem", skipped: "neutral", planned: "neutral" };
  // The retry sentence of each failure: a change is retried with its button, a history read by opening again.
  const RETRY = { failed: "issues.result.failed_fix", history: "issues.result.history_fix" };
  // The setup rule of a language that has no file yet: a translation run creates it, so its card has no where-line.
  const NO_FILE_RULE = "setup.language_file_missing";
  // The file fixes the tool offers, by rule: the button names the act.
  const FIX_LABELS = { "packaging.l10n_tmp_not_ignored": "issues.action.fix_tmp",
    "requirements.translation_package_undeclared": "issues.action.fix_requirements", "locales.pt_without_variant": "issues.action.fix_pt",
    "arb.crlf_line_endings": "issues.action.fix_arb_crlf" };

  /** A holder that redraws only when the data it shows changes, so buttons keep focus between states. */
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

  /**
   * The status level of one issue: fixed is green, broken red, a warning yellow. Ignored is neutral: it is
   * neither fixed (no green) nor something to do (no warning), so it never colors its group or card.
   */
  function levelOf(row) {
    if (row.status === "closed") { return "ok"; }
    if (row.status === "ignored") { return "neutral"; }
    return row.severity === "broken" ? "problem" : "attention";
  }

  /** The status word of one issue. */
  function levelWord(row) {
    if (row.status === "closed") { return t("issues.level.fixed"); }
    if (row.status === "ignored") { return t("issues.level.ignored"); }
    return t(row.severity === "broken" ? "issues.level.broken" : "issues.level.warning");
  }

  /** The row icon of one issue: the level's tone icon, or an untoned "slash" for an ignored one (not a warning mark). */
  function rowIcon(row) {
    if (row.status === "ignored") { return kit.icon("circle-slash", { label: levelWord(row) }); }
    // The tone is written out in the icon call (not a variable) so the marker guard test can read its names.
    const tone = levelOf(row) === "problem" ? "bad" : levelOf(row) === "attention" ? "warn" : "ok";
    return kit.icon(kit.toneIcon(levelOf(row) === "problem" ? "bad" : levelOf(row) === "attention" ? "warn" : "ok"),
      { tone: tone, label: levelWord(row) });
  }

  /** The words of a problem kind, from the Problems strings (one name per kind across the screens). */
  function kindWord(rule) {
    return i18n.has("problems.kind." + rule) ? t("problems.kind." + rule) : rule;
  }

  /** How many an issue covers: a project file problem is found in places, everything else in texts. */
  function countWords(row) {
    return tp(row.source === "settings" ? "issues.row.places" : "issues.row.count", row.count);
  }

  /** An issue's title in the screen's language; the tool's own title when the key is not known here. */
  function titleOf(row) {
    const p = row.titleParams || {};
    const language = row.language || row.locale || "";
    switch (row.titleKey) {
      case "issues.title.texts": return t("issues.row.texts", { kind: kindWord(row.rule), language: language });
      // The tool words each rule's problem (one place for 50 rules); never the raw rule id here.
      case "issues.title.settings": return row.title || t("issues.row.settings");
      case "issues.title.unused": return t("issues.row.unused", { file: p.resource || row.resource || "" });
      case "issues.title.extra": return t("issues.row.extra", { language: language });
      case "issues.title.saved": return tp("issues.row.saved", Number(p.count || 0));
      case "issues.title.manual": return p.text || row.title;
      default: return row.title;
    }
  }

  /**
   * Turn every blue button under node gray and return node: used where another button of the same card is
   * already the blue one (one blue per card, plan 5.1 and 6). Link buttons keep their own look.
   */
  function quiet(node) {
    if (Array.isArray(node)) { node.forEach(quiet); return node; }
    if (!node || !node.querySelectorAll) { return node; }
    const found = node.classList && node.classList.contains("btn") ? [node] : [];
    found.concat(Array.prototype.slice.call(node.querySelectorAll("button.btn"))).forEach(function (b) {
      if (b.classList.contains("btn-link")) { return; }
      b.classList.remove("btn-primary");
      b.classList.add("btn-secondary");
    });
    return node;
  }

  /** The kind group an issue belongs to. */
  function sourceOf(row) {
    return SOURCES.indexOf(row.source) >= 0 ? row.source : "other";
  }

  /** True when a row is in the chosen status segment. */
  function inSegment(row, segment) {
    if (segment === "all") { return true; }
    if (segment === "fixed") { return row.status === "closed"; }
    if (segment === "back") { return row.status === "reopened"; }
    if (segment === "ignored") { return row.status === "ignored"; }
    // Open: still to fix. Ignored issues are left out on purpose; they have their own segment.
    return row.status === "open" || row.status === "reopened";
  }

  /**
   * The line under a click's card: a status badge and one sentence (the tool's own words when it gave some).
   * *label* names the issue where the line stands outside its card. *ctx* opens a failure's log.
   */
  function noteLine(ctx, n, words, action, label) {
    if (!n) { return null; }
    // A finished fix that worded its own result (count and next step) shows that sentence, not the generic one.
    const text = (n.code === "fixed" && n.text) || (words && words[n.code]) || n.text || t("issues.result.failed");
    // Fix: a failed change said "The log says why" with no way to the log (the run bar hides when the run
    // ends). The note carries the log's token: with one, Open Log is drawn; without one, no log is mentioned.
    const retry = n.code === "failed" && !n.logRef ? "issues.result.failed_fix_nolog" : RETRY[n.code];
    const log = n.logRef ? kit.button({ copyPath: true, label: t("kit.run.open_log"), kind: "secondary", icon: "go-to-file", busyOnClick: false,
      onClick: function () { ctx.openRef(n.logRef); } }) : null;
    // A failure always says how to clear it (RETRY).
    return el("p", { class: "is-note", role: "status" }, [
      kit.status({ level: NOTE_LEVELS[n.code] || "attention", compact: true }).node,
      label ? el("span", { class: "is-num kit-muted", text: label }) : null, el("span", { text: text }),
      retry ? el("span", { text: t(retry) }) : null, log, action || null].concat(changedFiles(ctx, n)));
  }

  /** Where a planned change lands: "file:line", or the file alone for a whole-file change (line null), which has no single line. */
  function changeWhere(change) {
    return change.line === null || change.line === undefined ? change.file : change.file + ":" + change.line;
  }

  /** One link per file a finished fix changed (each opens the file); nothing for a note without any. */
  function changedFiles(ctx, n) {
    // The ref token is the extension's; the label is the project-relative path the person recognizes.
    return (n.refs || []).map(function (r) {
      return kit.button({ copyPath: true, label: r.label, kind: "secondary", icon: "go-to-file", busyOnClick: false,
        onClick: function () { ctx.openRef(r.ref); } });
    });
  }

  /** Who did a history step. "user" is the tool's word for an unnamed person, never shown as a name. */
  function actorWords(name) {
    if (name === "tool") { return t("issues.actor.tool"); }
    // Fix: the default actor read "by user"; it is worded as a person.
    return name === "user" ? t("issues.actor.someone") : t("issues.actor.person", { name: name });
  }

  /** The words of each outcome of one issue's card; used in the card and, once it left the view, above the list. */
  function noteWords(number) {
    const named = { number: kit.number(number || 0) };
    return { noted: t("issues.result.noted"), closed: t("issues.result.closed", named), ignored: t("issues.result.ignored", named),
      unignored: t("issues.result.unignored", named), fixed: t("issues.result.fixed"), unsaved: t("issues.result.unsaved"),
      gone: t("issues.result.gone"), empty: t("issues.note.empty") };
  }

  function create(options) {
    // Embedded in Problems (its History filter): no top block, no Fix All, no form of its own beside the list.
    const embedded = Boolean(options && options.embedded);
    let ctx = null;
    let state = null;
    let holder = null;
    let first = null;
    let slots = null;
    let placeConfirm = null;
    let lastFocusSeq = 0;
    // The list's choices; status, language and kind outlive the panel (ctx.ui), the search does not.
    const view = { segment: "open", locale: "", source: "", search: "" };
    // Issues expanded while they still needed work: these alone stay under Open after they stop needing it.
    let held = {};
    // Typed text kept across redraws: the note draft per issue number.
    const drafts = {};
    // The note text each Save Note sent, per issue number, until the saved note matches it.
    const sentNotes = {};
    // The picked variant of a fix that offers a choice, per issue number.
    const picks = {};
    // One expander per issue, made once and reused, so a redraw keeps focus and place.
    let items = {};
    // The linked issue still to be scrolled into view, or null.
    let reveal = null;
    // The grouped list, made once so its groups keep their open or closed state over redraws.
    let list = null;
    // The last question, added issue and card result whose group was already opened for it (once each).
    let seenAsk = null;
    let seenAdd = null;
    let seenNote = null;
    // Ignore: the issue whose reason field is open, and the typed reason per issue number.
    let ignoring = null;
    const reasons = {};
    // The form's fields are made once, so typing survives every redraw.
    const form = {};

    /** Remember the list choices that should outlive the panel. */
    function remember() {
      if (ctx && ctx.ui) { ctx.ui.set({ segment: view.segment, locale: view.locale, source: view.source }); }
    }

    /** Restore the remembered list choices. */
    function restore() {
      const saved = ctx && ctx.ui ? ctx.ui.get() : null;
      if (!saved) { return; }
      // Only values this file wrote are taken back; anything else keeps the default.
      if (SEGMENTS.indexOf(saved.segment) >= 0) { view.segment = saved.segment; }
      if (typeof saved.locale === "string") { view.locale = saved.locale; }
      if (typeof saved.source === "string") { view.source = saved.source; }
    }

    /** The rows that pass every filter. */
    function filtered() {
      const words = view.search.trim().toLowerCase();
      return (state.issues || []).filter(function (row) {
        // A card opened while its issue needed work stays under Open after the issue closes, so the
        // result of its fix is seen in place. An old fixed or ignored issue opened elsewhere does not.
        const expanded = (state.open || []).indexOf(row.number) >= 0;
        if (!expanded) { delete held[row.number]; } else if (inSegment(row, "open")) { held[row.number] = true; }
        const kept = view.segment === "open" && Boolean(held[row.number]);
        if (!kept && !inSegment(row, view.segment)) { return false; }
        if (view.locale && row.locale !== view.locale) { return false; }
        if (view.source && sourceOf(row) !== view.source) { return false; }
        if (!words) { return true; }
        // The search reads what the row shows: number, title, language, file and text name.
        const hay = ["#" + row.number, titleOf(row), row.language || "", row.resource || "", row.key || ""].join(" ").toLowerCase();
        return hay.indexOf(words) >= 0;
      });
    }

    /** True when any filter differs from the default (Clear Filters is offered then). */
    function filtering() {
      return view.segment !== "open" || Boolean(view.locale) || Boolean(view.source) || Boolean(view.search.trim());
    }

    /** "Clear Filters": the open issues of every language and kind show again. */
    function clearFilters() {
      view.segment = "open";
      view.locale = "";
      view.source = "";
      view.search = "";
      if (slots) { slots.search.value = ""; }
      remember();
      draw();
    }

    /** "Show All Issues": the way out when nothing is open but fixed or ignored issues exist. */
    function showAll() {
      view.segment = "all";
      held = {};
      remember();
      draw();
    }

    // ------------------------------------------------------------ mounting

    /** Called once: skeleton rows until the first state arrives. */
    function mount(node, tabCtx) {
      ctx = tabCtx;
      holder = el("div", { class: "kit-tab is-tab" });
      items = {};
      list = null;
      node.appendChild(holder);
      first = kit.firstCheck("list", ctx.frame() && ctx.frame().rechecking);
      holder.appendChild(first.node);
      slots = null;
      restore();
    }

    /** Make the tab's parts once; later states only redraw the parts whose data changed. */
    function build() {
      slots = { state: slot("is-slot"), summary: slot("is-slot"), list: slot("is-slot"), listNote: slot("is-slot"),
        formNote: slot("is-slot"), dev: slot("is-slot") };
      slots.stale = el("p", { class: "is-stale kit-last-good-label", hidden: true });
      slots.chips = kit.chips({ label: t("issues.filter.label"), items: [], onSelect: function (id) {
        view.segment = id;
        // A new choice of segment starts fresh: nothing closed or ignored follows into Open.
        held = {};
        remember();
        draw();
      } });
      slots.locale = el("select", { class: "is-input", "aria-label": t("issues.filter.language") });
      kit.listen(slots.locale, "change", "issues build: slots.locale change", function () { view.locale = slots.locale.value; remember(); draw(); });
      slots.source = el("select", { class: "is-input", "aria-label": t("issues.filter.kind") });
      kit.listen(slots.source, "change", "issues build: slots.source change", function () { view.source = slots.source.value; remember(); draw(); });
      slots.search = el("input", { type: "search", class: "is-input is-search", placeholder: t("issues.filter.search"),
        "aria-label": t("issues.filter.search") });
      kit.listen(slots.search, "input", "issues build: slots.search input", function () { view.search = slots.search.value; draw(); });
      slots.clear = kit.button({ label: t("issues.filter.clear"), kind: "secondary", icon: "clear-all", busyOnClick: false, onClick: clearFilters });
      const tools = el("div", { class: "is-tools" }, [slots.chips.node, slots.locale, slots.source, slots.search, slots.clear]);
      // One holder for the filter controls, so they leave together when there is nothing to filter.
      // The pickers and the search are one closed section: with the chips they were eight controls above a list.
      slots.narrow = kit.fold({ id: "issues.narrow", title: t("issues.filter.title"), fact: t("issues.filter.none"), class: "is-narrow", children: [tools] });
      slots.filters = el("div", { class: "is-filters" }, [slots.narrow.node]);
      slots.listCard = el("section", { class: "is-card", "aria-label": t("issues.list.title") }, [
        el("h3", { class: "is-title", text: t("issues.list.title") }),
        // Says what an issue is: without it an issue count beside Problems' text count reads as a mismatch.
        el("p", { class: "kit-muted is-meaning", text: t("issues.list.meaning") }),
        slots.filters, slots.listNote.node, slots.list.node]);
      slots.summaryCard = el("section", { class: "is-card", "aria-label": t("issues.summary.title") }, slots.summary.node);
      slots.formCard = buildForm();
      holder.replaceChildren(slots.state.node, slots.stale, slots.summaryCard, slots.listCard, slots.formCard, slots.dev.node);
      // The open question goes into the slot of the card that asked; the summary card is the fallback.
      slots.confirmTop = el("div", { class: "is-confirm-top", hidden: true });
      // Embedded, the summary card is hidden, so the fallback place of a question is the holder itself.
      (embedded ? holder : slots.summaryCard).appendChild(slots.confirmTop);
      placeConfirm = kit.confirmPlacer(function () { return holder; }, function () { return slots.confirmTop; }, confirmWith);
    }

    /** The question's bar; a file fix lists the lines it would write, Close Fixed Reports its reports. */
    function confirmWith(c) {
      const bar = ctx.confirmBar({ id: c.id, text: c.text, label: c.action });
      const preview = state.pending === "qaClose" && state.qaPreview && state.qaPreview.length
        ? el("ul", { class: "is-list is-qa-preview" }, state.qaPreview.map(function (p) {
          return el("li", { class: "is-qa-change" }, [kit.status({ level: p.to === "closed" ? "ok" : "problem",
            word: t("issues.dev.to." + (p.to === "closed" ? "closed" : "reopened")) }).node, el("span", { text: p.title })]);
        })) : null;
      const lines = state.pending === "fix" && state.fixPreview ? el("ul", { class: "is-list is-fix-preview" },
        state.fixPreview.changes.map(function (change) {
          return el("li", { class: "is-sample" }, [el("code", { class: "is-path", text: changeWhere(change) }),
            el("code", { class: "is-line", text: change.after })]);
        })) : null;
      const all = state.pending === "fixAll" && state.allPreview ? allPreviewList() : null;
      return preview || lines || all ? el("div", { class: "is-confirm-box" }, [bar, preview, lines, all]) : bar;
    }

    // ------------------------------------------------------------ drawing

    /** A new view model from the extension. */
    function update(next, tabCtx) {
      ctx = tabCtx || ctx;
      state = next || {};
      first = null;
      if (!slots) { build(); }
      applyFocus();
      draw();
    }

    /** Apply a new focus (Problems' issue link) once per sequence number: show its segment, then scroll to it. */
    function applyFocus() {
      const focus = state.focus;
      if (!focus || !focus.seq || focus.seq <= lastFocusSeq) { return; }
      lastFocusSeq = focus.seq;
      reveal = focus.number;
      const row = (state.issues || []).find(function (r) { return r.number === focus.number; });
      // The segment that shows the issue: fixed, ignored, or open.
      view.segment = row && row.status === "closed" ? "fixed" : row && row.status === "ignored" ? "ignored" : "open";
      view.locale = "";
      view.source = "";
      view.search = "";
      if (slots) { slots.search.value = ""; }
    }

    /** Draw everything from the state and the list choices. */
    function draw() {
      if (!state || !holder || !slots) { return; }
      const status = state.status || "not_checked";
      slots.state.draw([status, state.unavailable || null, state.error || null], function () { return drawState(status); });
      const off = status === "not_checked" || status === "unavailable";
      [slots.summaryCard, slots.listCard, slots.formCard, slots.dev.node].forEach(function (n) { n.hidden = off; });
      // Under a failure the parts below are the last good list: said once, above them.
      slots.stale.hidden = !(status === "failed" && state.stale);
      // With its time when known: the header shows the failure, so the list's age is said only here.
      slots.stale.replaceChildren(state.checkedAt ? kit.relTime(state.checkedAt, "kit.state.last_good")
        : el("span", { text: t("issues.stale") }));
      if (off) { return; }
      // A failure with nothing good before it has no list to show.
      const none = status === "failed" && !state.stale;
      // Embedded, the summary (count, trend, sync line) stays; only its two fix buttons are Problems' own Fix N Problems.
      slots.summaryCard.hidden = none;
      slots.listCard.hidden = none;
      slots.summary.draw([status, state.summary, state.level, state.syncError, state.notes && state.notes.sync, state.checkedAt,
        state.busy, (state.issues || []).length, state.trend || null, state.fixAll, state.allResult, state.allNote,
        askingAll(), state.approval, state.approvalSwitch, state.approvalError, state.approvalAt, leadKey(), Boolean(state.confirm),
        state.translation, allUndo()], drawSummary);
      drawFilters();
      const rows = filtered();
      // The list's shape (which rows, in which order, which still need work) redraws it; each expander
      // redraws itself below, so typing and focus inside a card are not lost.
      slots.list.draw([rows.map(function (r) { return [r.number, sourceOf(r), needsWork(r)]; }), (state.issues || []).length > 0, filtering()],
        function () { return drawList(rows); });
      rows.forEach(drawItem);
      openGroups(rows);
      // A result about an issue that is no longer listed has no card of its own.
      const note = state.notes && state.notes.detail;
      const lost = note && !rows.some(function (r) { return r.number === note.number; }) ? note : null;
      slots.listNote.draw(lost, function () {
        if (!lost) { return null; }
        return noteLine(ctx, lost, noteWords(lost.number), noteAction(lost),
          lost.number ? t("issues.row.number", { number: kit.number(lost.number) }) : null);
      });
      drawForm();
      slots.dev.draw([state.dev, state.qa, state.qaNote, Boolean(state.confirm) && state.pending], drawDev);
      // The slots exist now: the question goes into its own card.
      placeConfirm(ctx, state.confirm || null);
    }

    /**
     * The button that clears an outcome which still needs a step: unsaved settings are saved on Setup > Languages
     * (W9: Overview, which had the save bar, is gone). That page is on another screen, so it opens by the command.
     */
    function noteAction(n) {
      if (n.code !== "unsaved") { return null; }
      // Fix (UX redesign 5.2): gray, not the blue "action" kind; the tab keeps one blue button.
      return kit.button({ label: t("issues.note.open_languages"), icon: "go-to-file", kind: "secondary", busyOnClick: false,
        onClick: function () { ctx.command("saropaTranslate.openScreen", "languages"); } });
    }

    /** The whole-tab states: first check, not available, failed. */
    function drawState(status) {
      if (status === "not_checked") {
        first = kit.firstCheck("list", ctx.frame() && ctx.frame().rechecking);
        return first.node;
      }
      if (status === "unavailable") {
        const u = state.unavailable || {};
        const action = u.action || null;
        return kit.unavailable({ title: u.title, why: u.why, action: action ? { label: action.label, onClick: function () {
          // A tab of this screen opens by a switch; anything else is an allowed VS Code command.
          // W9: a command may carry its one argument (openScreen's tab).
          if (action.tab) { ctx.send({ type: "switchTab", tab: action.tab }); } else { ctx.command(action.command, action.arg); }
        } } : null });
      }
      if (status === "failed") {
        const e = state.error || {};
        // The fix is inline: the button reads the record again through the tool.
        const props = Object.assign(kit.causeProps(e, ctx, { line: e.line, fix: e.fix }),
          { log: e.log, onOpenLog: e.logRef ? function () { ctx.openRef(e.logRef); } : null });
        const again = function () { ctx.op("sync"); };
        // The same block as every failure, with one blue button inside it (plan 5.7): a known cause brings its
        // own, and reading the list again is then the gray one.
        if (props.fixButton) {
          props.retry = { label: t("issues.failed.button"), onClick: again };
        } else {
          props.fixButton = kit.button({ label: t("issues.failed.button"), icon: "refresh", kind: "primary", onClick: again });
        }
        return [kit.failure(props), kit.runSlot("summary")];
      }
      return null;
    }

    /**
     * Open the group of an issue the person's own click is about: a link from Problems or the top block
     * (also scrolled to), a question or a result in its card, a newly reported issue. A warning alone
     * never opens a group (plan 5.3).
     */
    function openGroups(rows) {
      if (!list) { return; }
      const listed = function (number) { return rows.some(function (r) { return r.number === number; }); };
      const asked = /^issue-(\d+)$/.exec((state.confirm && state.confirm.anchor) || "");
      const ask = asked ? Number(asked[1]) : null;
      if (ask !== seenAsk) {
        seenAsk = ask;
        if (ask !== null && listed(ask)) { list.reveal(String(ask)); }
      }
      const note = state.notes && state.notes.detail;
      const noteKey = note && note.number ? note.code + ":" + note.number : null;
      if (noteKey !== seenNote) {
        seenNote = noteKey;
        if (noteKey && listed(note.number)) { list.reveal(String(note.number)); }
      }
      const added = state.form && state.form.note;
      // The list may not carry the new issue yet: it is revealed on the first draw that has it.
      if (added && added.code === "added" && added.number !== seenAdd && listed(added.number)) {
        seenAdd = added.number;
        list.reveal(String(added.number));
      }
      // The issue another tab linked to may be far down the list: bring its (open) card into view, once.
      if (reveal !== null && listed(reveal) && items[reveal]) {
        list.reveal(String(reveal));
        if (items[reveal].node.scrollIntoView) { items[reveal].node.scrollIntoView({ block: "nearest" }); }
        reveal = null;
      }
    }

    /** What of the lead issue the top block shows, so the block redraws only when that changes. */
    function leadKey() {
      const d = state.lead;
      return d ? [d.number, titleOf(d), d.rule, d.count, d.translatable, d.next] : null;
    }

    /** The lead issue while the top block offers its fix (an open issue on a list that is current), else null. */
    function leadOf() {
      return state.status !== "failed" && state.lead ? state.lead : null;
    }

    /** True when the lead's fix writes into a project that still waits for Allow Changes. */
    function leadBlocked() {
      const d = leadOf();
      return Boolean(d) && writes(d) && state.approval === "needed";
    }

    /**
     * The top block's one button: the fix of the first open issue, labeled by what it does and where it
     * goes. A blocked write offers Allow Changes instead; where no fix can run from here it opens the issue.
     * Fix: it was left out while a question was open; it stays (a click replaces the open question).
     */
    function leadButton(d) {
      if (leadBlocked()) {
        // Number 0 is the top block's own slot, so the click's run and any refusal show here.
        return kit.allowButton({ state: state.approval, primary: true, switch: state.approvalSwitch || null,
          onSwitch: function (token) { ctx.op("approvalAt", { number: 0 }); ctx.confirm(token); },
          onAllow: function () { ctx.op("approveProject", { number: 0 }); } });
      }
      const busy = (state.busy || []).indexOf("detail") >= 0;
      const make = function (label, icon, onClick) {
        return kit.button({ label: label, icon: icon, kind: "primary", disabled: busy, busyOnClick: false, onClick: onClick });
      };
      // W10 (UX redesign 7.5): a lead that only opens another tab (Problems, Translate) is a text link, not the blue
      // button: this tab's blue buttons act on its own list.
      const link = function (label, onClick) {
        return kit.button({ label: label, icon: "arrow-right", kind: "link", disabled: busy, busyOnClick: false, onClick: onClick });
      };
      const op = function (name) { return function () { ctx.op(name, { number: d.number }); }; };
      const next = d.next;
      const allowed = state.approval === "ok_or_unknown";
      // Missing texts a run would take none of are only listed on Problems, so no "Fix" is promised there.
      if (next.kind === "problems" && !(d.rule === "missing" && d.translatable === 0)) {
        // "fix" opens Problems at the issue's texts (issues.ts goFix): navigation only.
        return link(tp("issues.lead.problems", d.count), op("fix"));
      }
      if (next.kind === "translate" && state.translation && allowed) {
        // "translate" opens the Translate home (issues.ts goTranslate): navigation only.
        return link(tp("issues.action.translate", typeof d.translatable === "number" ? d.translatable : d.count), op("translate"));
      }
      if (next.kind === "manifest") { return make(t("issues.action.add_manifest"), "add", op("lead")); }
      // A setup card (Point Resource at {folder}, Add {languages} to This Project): the tool's own words for its button.
      if (next.kind === "setup") { return make(next.label, "wrench", op("lead")); }
      // One choice is the tool's fix as it is; with more, the card's picker has to be seen first.
      if (next.kind === "settings" && next.choices.length === 1 && allowed) {
        return make(FIX_LABELS[d.rule] ? t(FIX_LABELS[d.rule]) : t("issues.lead.fix", { number: kit.number(d.number) }), "wrench", op("lead"));
      }
      if (((next.kind === "settings" && !next.choices.length) || next.kind === "example") && next.ref) {
        return make(t(next.kind === "example" ? "issues.action.example" : "issues.action.settings"), "go-to-file",
          function () { ctx.openRef(next.ref); });
      }
      return make(t("issues.lead.show", { number: kit.number(d.number) }), "arrow-down", op("lead"));
    }

    /**
     * The top block (plan 5.7): the one status with its number, one sentence naming the next issue, and its
     * fix beside the title. Under it the trend, the Update Issue List fix and Fix All.
     */
    function drawSummary() {
      const s = state.summary || {};
      const empty = !(state.issues || []).length;
      const tone = state.level === "problem" ? "bad" : state.level === "attention" ? "warn" : "ok";
      const title = state.level === "problem" ? tp("issues.summary.broken", s.broken)
        : state.level === "attention" ? tp("issues.summary.warnings", s.warning) : t("issues.summary.none");
      const lead = leadOf();
      // What it costs, then which issue the button beside the title is about (UI guide 7.11).
      let detail = empty ? t("issues.summary.empty_detail") : state.level === "ok" ? t("issues.summary.ok_detail") : null;
      if (lead) {
        detail = t(state.level === "problem" ? "issues.summary.broken_detail" : "issues.summary.warning_detail",
          { number: kit.number(lead.number), title: titleOf(lead) });
      }
      // Embedded in Problems, the one Fix button of that screen does this work; the sentence naming the issue stays.
      const button = lead && !embedded ? leadButton(lead) : null;
      const busy = (state.busy || []).indexOf("sync") >= 0;
      // The record missed the last check: the line and its fix, inside this card (every warning has a fix).
      // Not after a failed read: the failure block above already offers Update Issue List.
      const sync = state.syncError && state.status !== "failed" ? el("div", { class: "is-sync" }, [
        el("p", { class: "is-note" }, [kit.status({ level: "attention", compact: true }).node, el("span", { text: t("issues.sync.line") })]),
        // The safe fix of this warning (plan 5.1). Fix (UX redesign 5.2): gray, not the blue "action" kind; the tab
        // keeps one blue button.
        el("div", { class: "kit-actions" }, kit.button({ label: t("issues.sync.button"), icon: "refresh", kind: "secondary", disabled: busy,
          onClick: function () { ctx.op("sync"); } }))]) : null;
      return [
        el("div", { class: "is-critical" }, [
          kit.headline({ tone: state.status === "failed" ? "info" : tone, title: title, detail: detail }),
          button ? el("div", { class: "kit-actions is-lead" }, button) : null]),
        // Why Allow Changes is the button here, and why the last click on it changed nothing.
        leadBlocked() ? el("p", { class: "is-note", text: t("issues.approval.needed") }) : null,
        leadBlocked() && state.approvalError && state.approvalAt === 0
          ? el("p", { class: "is-note", role: "status", text: state.approvalError }) : null,
        drawTrend(state.trend),
        sync,
        // Update Issue List's progress and failure appear here, under its button.
        state.status === "failed" ? null : kit.runSlot("summary"),
        noteLine(ctx, state.notes && state.notes.sync, { synced: t("issues.sync.done") }),
        state.status === "failed" || embedded ? null : fixAllPart()
      ];
    }

    /** Fix All's Undo line (plan 9.8): the tab's one Undo when it belongs to the summary card (number 0), else null. */
    function allUndo() {
      return state.undo && state.undo.number === 0 ? state.undo.line : null;
    }

    /** True while Fix All's question is open. */
    function askingAll() {
      return Boolean(state.confirm) && state.confirm.anchor === "fixall";
    }

    /**
     * "Fix {n} Issues Automatically" (Fix All), inside the summary card: offered for two or more tool fixes (one has its
     * own button in its card). A fix with a choice gets a picker with the default selected. The question,
     * progress and each issue's result appear here.
     */
    function fixAllPart() {
      const all = state.fixAll || { count: 0, picks: [] };
      const offered = all.count >= 2;
      const lead = leadOf();
      const busy = (state.busy || []).indexOf("all") >= 0 || (state.busy || []).indexOf("detail") >= 0;
      let offer = null;
      // Fix: the offer was left out while its own question was open; it stays now (a click re-asks).
      if (offered) {
        if (state.approval !== "ok_or_unknown") {
          // The top block already asks to allow changes when its own fix is blocked: asked once, not twice.
          // Otherwise this line's button is gray beside the block's blue one.
          offer = leadBlocked() ? null : lead ? el("div", { class: "is-part" }, approvalLineFor(0)) : approvalLineFor(0);
          if (lead) { quiet(offer); }
        } else {
          // Fix: the card's own picker could change the remembered pick without redrawing this one, so
          // another variant than the one shown here was sent. The selects drawn here are what is read.
          const shownPicks = {};
          const pickers = all.picks.map(function (p) {
            shownPicks[p.number] = picker(p.number, p.choices);
            return el("label", { class: "is-field" }, [
              el("span", { text: t("issues.all.pick", { number: kit.number(p.number), title: p.title }) }), shownPicks[p.number]]);
          });
          // Gray beside the top block's blue button: one blue per card (plan 5.1).
          // Fix: "Fix All Mechanical Issues" used a word that said nothing and no number; it names both now.
          offer = [pickers, el("div", { class: "kit-actions" }, kit.button({ label: tp("issues.all.fix", all.count), icon: "wrench",
            // Gray always (UX redesign 5.2): the tab keeps one blue button.
            kind: "secondary",
            disabled: busy, busyOnClick: false, onClick: function () {
              const choices = {};
              all.picks.forEach(function (p) { choices[p.number] = shownPicks[p.number].value || p.choices[0]; });
              ctx.op("fixAll", { choices: choices });
            } }))];
        }
      }
      const note = state.allNote;
      const results = state.allResult ? el("ul", { class: "is-list is-all-result", role: "list" }, state.allResult.map(allRow)) : null;
      // The slot is always there: Fix All's run and the top block's Allow Changes both report in it.
      const undo = allUndo();
      return el("div", { class: "is-part is-all" }, [offer, kit.runSlot("fixall"),
        note ? noteLine(ctx, note, null) : null,
        // A result row's own button stays gray while the top block holds the blue one.
        lead ? quiet(results) : results,
        // The batch's one Undo, under its results (it takes back every file and setting the batch changed).
        undo ? kit.undoLine(undo, ctx) : null]);
    }

    /** True while the Fix All button itself can be drawn: two or more fixes and a project that allows them. */
    function fixAllDrawn() {
      return Boolean(state.fixAll) && state.fixAll.count >= 2 && state.approval === "ok_or_unknown";
    }

    /** One issue's result after Fix All: its status, what happened and, where a step is left, how to take it. */
    function allRow(item) {
      const status = ALL_LEVELS[item.status] ? item.status : "failed";
      return el("li", { class: "is-sample" }, [kit.status({ level: ALL_LEVELS[status], compact: true }).node,
        el("span", { class: "is-num kit-muted", text: t("issues.row.number", { number: kit.number(item.number) }) }),
        el("span", { class: "is-row-title", text: item.title }), el("span", { class: "is-tag", text: t("issues.all.status." + status) }),
        item.reason ? el("span", { text: item.reason }) : null,
        // Fix: the retry named Fix All even when fewer than two fixes left that button undrawn.
        status === "failed" ? el("span", { text: t(fixAllDrawn() ? "issues.all.retry" : "issues.all.retry_one") }) : null,
        status === "unsaved" ? noteAction({ code: "unsaved" }) : null]);
    }

    /** The select of a fix that offers a choice; the first choice is the default and the pick is remembered. */
    function picker(number, choices) {
      const select = el("select", { class: "is-input", "aria-label": t("issues.pick.label") },
        choices.map(function (c) { return el("option", { value: c, text: t("issues.pick." + c) }); }));
      select.value = choices.indexOf(picks[number]) >= 0 ? picks[number] : choices[0];
      kit.listen(select, "change", "issues picker: select change", function () { picks[number] = select.value; });
      return select;
    }

    /** The lines of Fix All's question: each issue with what it would change. */
    function allPreviewList() {
      return el("ul", { class: "is-list is-fix-preview" }, state.allPreview.map(function (item) {
        return el("li", { class: "is-sample" }, [
          el("span", { class: "is-num kit-muted", text: t("issues.row.number", { number: kit.number(item.number) }) }),
          el("span", { class: "is-row-title", text: item.title }),
          item.status === "planned" ? null : el("span", { class: "is-tag", text: t("issues.all.status.skipped") }),
          item.changes.map(function (change) {
            return [el("code", { class: "is-path", text: changeWhere(change) }), el("code", { class: "is-line", text: change.after })];
          }),
          item.settings_files.map(function (file) { return el("span", { text: t("issues.all.settings_file", { file: file }) }); }),
          item.reason ? el("span", { text: item.reason }) : null]);
      }));
    }

    /**
     * The trend strip inside the summary card (no box of its own, no status color): per check that changed
     * the list, a bar up for the issues it opened or brought back and a bar down for the ones the tool
     * fixed, on one shared scale. Up and down tell the two apart without color; the sentence under it says
     * the totals in words and is also the chart's accessible name.
     */
    function drawTrend(trend) {
      // Fix: with no history a line explained a chart that was not there. Nothing to chart draws nothing.
      if (!trend || !(trend.points || []).length) { return null; }
      const points = trend.points;
      // Each count has its own plural form: one sentence with one count read "1 openings" and "1 fixes".
      const words = tp("issues.trend.summary", points.length,
        { opened: tp("issues.trend.openings", trend.opened), fixed: tp("issues.trend.fixes", trend.fixed) });
      // Drawn at a fixed size per check (TREND_PX), so two checks are two narrow bars, not two wide blocks;
      // the css caps the width at the card's (preserveAspectRatio none squeezes it), so 380 px never scrolls sideways.
      const width = points.length * TREND_STEP;
      const box = kit.svg("svg", { class: "is-trend-svg", viewBox: "0 0 " + width + " " + (TREND_HALF * 2), preserveAspectRatio: "none",
        width: points.length * TREND_PX, height: TREND_HALF * 2, role: "img", "aria-label": words, focusable: "false" });
      const scale = function (n) { return n > 0 ? Math.max(1, Math.round((n / (trend.max || 1)) * TREND_HALF)) : 0; };
      points.forEach(function (p, i) {
        const x = i * TREND_STEP + TREND_GAP / 2;
        const up = scale(p.opened);
        const down = scale(p.fixed);
        // Each bar names its own check and count on hover (the title is not read twice: the svg has one name).
        const tip = t("issues.trend.point", { at: kit.relativeTime(p.at), opened: kit.number(p.opened), fixed: kit.number(p.fixed),
          open: kit.number(p.openTotal) });
        const group = kit.svg("g", {});
        const title = kit.svg("title", {});
        title.textContent = tip;
        group.appendChild(title);
        // A check with nothing opened (or fixed) draws no bar on that side; the baseline still marks the check.
        if (up) { group.appendChild(kit.svg("rect", { class: "is-trend-opened", x: x, y: TREND_HALF - up, width: TREND_STEP - TREND_GAP, height: up })); }
        if (down) { group.appendChild(kit.svg("rect", { class: "is-trend-fixed", x: x, y: TREND_HALF, width: TREND_STEP - TREND_GAP, height: down })); }
        box.appendChild(group);
      });
      box.appendChild(kit.svg("line", { class: "is-trend-base", x1: 0, y1: TREND_HALF, x2: width, y2: TREND_HALF }));
      return el("div", { class: "is-trend" }, [box, el("p", { class: "is-trend-words", text: words })]);
    }

    /** The segment counts, the language and kind choices, and Clear Filters. */
    function drawFilters() {
      const rows = state.issues || [];
      // Fix: with no issue ever recorded, five filters reading 0, two drop-downs and a search box were drawn.
      slots.filters.hidden = !rows.length;
      const count = function (segment) { return rows.filter(function (r) { return inSegment(r, segment); }).length; };
      slots.chips.update(SEGMENTS.map(function (id) {
        return { id: id, label: t("issues.filter." + id), count: count(id) };
      }), view.segment);
      fillSelect(slots.locale, [["", t("issues.filter.language_all")]].concat((state.languages || []).map(function (l) {
        return [l.locale, l.name];
      })), view.locale);
      const present = SOURCES.concat(["other"]).filter(function (src) { return rows.some(function (r) { return sourceOf(r) === src; }); });
      fillSelect(slots.source, [["", t("issues.filter.kind_all")]].concat(present.map(function (src) {
        return [src, t("issues.source." + src)];
      })), view.source);
      // A choice that no longer exists falls back to "all", so the list never hides everything silently.
      view.locale = slots.locale.value;
      view.source = slots.source.value;
      slots.clear.hidden = !filtering();
      // A narrowed list says so on the closed header.
      // It names the group shown with its number too, since the groups are inside.
      slots.narrow.update({ fact: t("issues.filter.shown", { group: t("issues.filter." + view.segment), count: kit.number(count(view.segment)) }),
        note: filtering() ? t("issues.filter.on") : null });
    }

    /**
     * Rewrite a select's options only when they change, so an open choice is not reset. A value that is
     * no longer offered falls back to the first option ("all" for the filters, the first language in the form).
     */
    function fillSelect(select, options, value) {
      const key = JSON.stringify(options);
      if (select.dataset.options !== key) {
        select.dataset.options = key;
        select.replaceChildren();
        options.forEach(function (o) { select.appendChild(el("option", { value: o[0], text: o[1] })); });
      }
      select.value = options.some(function (o) { return o[0] === value; }) ? value : (options[0] ? options[0][0] : "");
    }

    /** True for an issue that still needs work (open or back again). */
    function needsWork(row) {
      return inSegment(row, "open");
    }

    /**
     * The issues grouped by kind, each group a summary row that starts closed (plan 5.3): its name, count,
     * how many need work (words, so the top block stays the one warning marker) and one gray button that
     * opens its first such issue. The person's own open or close is remembered per group.
     */
    function drawList(rows) {
      list = list || kit.groupedList({ label: t("issues.list.label"), closed: true, foldId: "issues.group", groups: [] });
      list.node.classList.add("is-groups");
      // Updated even when nothing passes the filters, so rows that left do not come back with the list.
      list.update(SOURCES.concat(["other"]).map(function (src) {
        return { src: src, rows: rows.filter(function (r) { return sourceOf(r) === src; }) };
      }).filter(function (g) { return g.rows.length; }).map(function (g) {
        const open = g.rows.filter(needsWork);
        const first = open[0];
        return { id: g.src, title: t("issues.source." + g.src), count: g.rows.length,
          countLabel: tp("issues.group.count", g.rows.length),
          detail: open.length ? tp("issues.group.open", open.length) : "",
          fix: first ? { label: t("issues.group.fix", { number: kit.number(first.number) }), kind: "secondary", busyOnClick: false,
            onClick: function () { openIssue(first.number); } } : null,
          rows: g.rows.map(function (r) { return { id: String(r.number), label: titleOf(r), content: itemOf(r.number).node }; }) };
      }));
      if (!(state.issues || []).length) {
        return el("p", { class: "kit-muted", text: t("issues.empty.none") });
      }
      // Fix: with only fixed or ignored issues and the default filters, "No issues match these filters"
      // offered a Clear Filters that changed nothing. Nothing is filtered then, so the way out is all issues.
      if (!rows.length && !filtering()) {
        return kit.empty(t("issues.empty.no_open"), { label: t("issues.empty.show_all"), onClick: showAll });
      }
      if (!rows.length) {
        return kit.empty(t("issues.empty.filtered"), { label: t("issues.filter.clear"), onClick: clearFilters });
      }
      return list.node;
    }

    /** A group's button: open the group and that issue's card, and bring it into view. */
    function openIssue(number) {
      list.reveal(String(number));
      const item = itemOf(number);
      // Fix (review): the open state is the fold's alone (kit.fold's isOpen/setOpen); the attribute was also set here by hand.
      if (!item.fold.isOpen()) {
        item.fold.setOpen(true);
        ctx.op("select", { number: number });
      }
      if (item.node.scrollIntoView) { item.node.scrollIntoView({ block: "nearest" }); }
    }

    /** The expander of one issue, made once: a native details whose open state the extension holds. */
    function itemOf(number) {
      if (items[number]) { return items[number]; }
      const head = slot("is-head");
      const body = slot("is-body");
      // Style guide 7.17: every collapsible header shows a pill, so the expander is the shared kit.fold. The row's own header
      // content (icon, number, title, tags, count) is placed in the fold's title span, and the pill carries the status word
      // (an issue's content is not a countable list). The fold's own click opens or closes it; onToggle tells the extension, which
      // keeps the open state (the earlier hand-written click handler did the same two steps).
      const fold = kit.fold({ id: "issues.item." + number, title: "", class: "is-issue", children: [body.node],
        // A placeholder fact until drawItem sets the real status word (the row is built before its data is known).
        fact: t("issues.row.fact_initial"),
        onToggle: function (opening) { ctx.op(opening ? "select" : "collapse", { number: number }); } });
      const details = fold.node;
      // The row number stays on the node: the list, the tests and Open Issue find an issue by it.
      details.setAttribute("data-number", String(number));
      const summary = details.children[0];
      // The old row look (full-width flat button) still applies to the header.
      summary.className = summary.className + " list-btn is-row";
      summary.children[1].appendChild(head.node);
      // The outcome of a click, shown under the header while the card is collapsed.
      const after = slot("is-after");
      // A div, since the grouped list's row is already the list item.
      items[number] = { node: el("div", { class: "is-item" }, [details, after.node]), details: details, fold: fold, summary: summary, head: head,
        body: body, after: after };
      return items[number];
    }

    /** Bring one expander up to date: its header, whether it is open, and its body. */
    function drawItem(row) {
      const item = itemOf(row.number);
      const open = (state.open || []).indexOf(row.number) >= 0;
      // The fold holds the open state (single source); the extension's list of open issues only tells it what to show.
      item.fold.setOpen(open);
      const title = titleOf(row);
      // The header's pill: the issue's status word (what is inside is one issue's card, not a list to count).
      item.fold.update({ fact: levelWord(row) });
      item.summary.setAttribute("aria-label", t("issues.row.aria", { number: kit.number(row.number), title: title }));
      item.head.draw([row.status, row.severity, title, row.count], function () {
        return [rowIcon(row),
          el("span", { class: "is-num kit-muted", text: t("issues.row.number", { number: kit.number(row.number) }) }),
          el("span", { class: "is-row-title", text: title }),
          row.status === "reopened" ? el("span", { class: "is-tag", text: t("issues.row.back") }) : null,
          // No "Ignored" tag: the header's pill already says it (one signal per status).
          el("span", { class: "is-row-meta kit-muted", text: countWords(row) })];
      });
      const d = (state.details || []).find(function (x) { return x.number === row.number; });
      const n = state.notes && state.notes.detail && state.notes.detail.number === row.number ? state.notes.detail : null;
      const asking = Boolean(state.confirm) && state.confirm.anchor === "issue-" + row.number;
      // A result that arrives after the card was collapsed is seen without opening it again.
      const unseen = open ? null : n;
      item.after.draw(unseen, function () { return unseen ? noteLine(ctx, unseen, noteWords(row.number), noteAction(unseen)) : null; });
      // Fix: the Undo line was not in the redraw key, so "Undoing...", its result or the removal of an older
      // card's line showed only when something else changed.
      const undo = state.undo && state.undo.number === row.number ? state.undo.line : null;
      item.body.draw(d ? [d, n, state.busy, asking && state.pending, ignoring === row.number, state.approval,
        state.approvalSwitch, state.approvalError, state.approvalAt, state.translation, undo] : null,
        function () { return d ? drawBody(d, n) : null; });
    }

    /** What is wrong, in order: the explanation, where it is set, and what to change. */
    function explain(d) {
      if (d.next.kind === "none") { return [el("p", { class: "is-next", text: t("issues.next.none") })]; }
      if (d.next.kind === "ignored") { return [el("p", { class: "is-next", text: t("issues.next.ignored") })]; }
      if (d.next.kind === "settings" || d.next.kind === "manifest" || d.next.kind === "setup") {
        // The settings the tool keeps itself (the manifest, the setup cards) say so; a project file says that. A language
        // with no file yet is neither: a translation run creates it, so no "where it is set" line is drawn for it.
        const where = d.next.kind === "settings" ? (d.rule === NO_FILE_RULE ? null : "issues.where.files") : "issues.where.app";
        return [d.about ? el("p", { class: "is-next", text: d.about }) : null,
          where ? el("p", { class: "kit-muted is-next", text: t(where) }) : null,
          // The rule's own sentence from the tool; the general one covers a tool too old to send it.
          el("p", { class: "is-next", text: d.fix || t("issues.next.settings", { ref: d.number }) }),
          d.codes ? el("p", { class: "is-next" }, [el("span", { text: t("issues.codes") }), el("code", { class: "is-line", text: d.codes })]) : null];
      }
      let words = "issues.next.problems";
      if (d.next.kind === "translate") {
        // Fix: "The button opens Translate" was said while approval left the card without that button.
        words = !state.translation ? "issues.next.translate_off"
          : state.approval === "ok_or_unknown" ? "issues.next.translate" : "issues.next.translate_blocked";
      }
      else if (d.next.kind === "example") { words = "issues.next.extra"; }
      else if (d.source === "unused") { words = "issues.next.unused"; }
      else if (d.source === "saved") { words = "issues.next.saved"; }
      else if (d.source === "manual") { words = "issues.next.manual"; }
      // Fewer texts than the issue counts are taken by a run: said, so the button's number is understood.
      const some = d.next.kind === "translate" && typeof d.translatable === "number" && d.translatable < d.count;
      // None at all: the card offers Problems instead of a run that would do nothing.
      if (heldAll(d)) { words = "issues.next.held_all"; }
      return [el("p", { class: "is-next", text: t(words) }),
        some ? el("p", { class: "kit-muted is-next", text: tp("issues.next.held_some", d.count - d.translatable) }) : null];
    }

    /** True for missing texts a run would take none of: Problems only lists them. */
    function heldAll(d) {
      return d.next.kind === "problems" && d.rule === "missing" && d.translatable === 0;
    }

    /** True when this issue's fix writes into the project. */
    function writes(d) {
      return (d.next.kind === "settings" && d.next.choices.length > 0) || (d.next.kind === "translate" && state.translation);
    }

    /** The approval line of a card whose fix writes into a project that does not allow it yet. */
    function approvalOf(d) {
      if (!writes(d) || state.approval === "ok_or_unknown") { return null; }
      return approvalLineFor(d.number);
    }

    /** Allow Changes for the card of issue *number*; 0 is Fix All in the summary card. */
    function approvalLineFor(number) {
      return [kit.approvalLine({ state: state.approval, text: t("issues.approval.needed"), primary: false,
        switch: state.approvalSwitch || null,
        // The card is named first, so the click's run bar and any refusal show in this card.
        onSwitch: function (token) { ctx.op("approvalAt", { number: number }); ctx.confirm(token); },
        onAllow: function () { ctx.op("approveProject", { number: number }); } }),
      state.approvalError && state.approvalAt === number
        ? el("p", { class: "is-note", role: "status", text: state.approvalError }) : null];
    }

    /**
     * The fix buttons of one issue, all gray. Fix (UX redesign 5.2, one blue button per tab): the fix itself was the
     * blue "action" kind, a second blue button beside the top block's primary while an issue was open.
     */
    function fixButtons(d, busy) {
      const next = d.next;
      const open = function (ref, label, kind) {
        return kit.button({ copyPath: true, label: t(label), icon: "go-to-file", kind: kind, busyOnClick: false, onClick: function () { ctx.openRef(ref); } });
      };
      const act = function (label, icon, op, args) {
        return kit.button({ label: label, icon: icon, kind: "secondary", disabled: busy, busyOnClick: false,
          onClick: function () { ctx.op(op, args()); } });
      };
      // A step that only opens another tab: a link with an arrow, as in the top block (style guide 5.2).
      // Fix: these were boxed buttons with a wrench or play icon, as if the click changed or ran something.
      // Fix (style guide 5.2 rule 4): beside Open Languages (held texts only) it was a text link next to a gray button, so
      // `beside` makes it the default gray button with the arrow; alone on its line it stays a link.
      const goTo = function (label, op, beside) {
        return kit.button({ label: label, icon: "arrow-right", kind: beside ? "secondary" : "link", disabled: busy, busyOnClick: false,
          onClick: function () { ctx.op(op, { number: d.number }); } });
      };
      if (next.kind === "problems") {
        const only = heldAll(d);
        // Nothing is fixed there for held texts, so the link promises only to show them.
        const go = goTo(t(only ? "issues.action.show_problems" : "issues.action.problems"), "fix", only);
        // Their sentence names Setup > Languages, so that page is one click away.
        return only ? [go, languagesButton()] : [go];
      }
      if (next.kind === "example") { return next.ref ? [open(next.ref, "issues.action.example", "secondary")] : []; }
      if (next.kind === "manifest") { return [act(t("issues.action.add_manifest"), "add", "manifest", function () { return { number: d.number }; })]; }
      // The setup change the tool named for this issue; the controller reads it from the list, not from here.
      if (next.kind === "setup") { return [act(next.label, "wrench", "setup", function () { return { number: d.number }; })]; }
      if (next.kind === "translate") {
        if (!state.translation) {
          // Fix: "Add the texts to the language file by hand" offered nothing to open.
          const sample = (d.samples || []).find(function (s) { return s.ref; });
          return sample ? [open(sample.ref, "issues.action.language_file", "secondary")] : [];
        }
        if (state.approval !== "ok_or_unknown") { return []; }
        const count = typeof d.translatable === "number" ? d.translatable : d.count;
        return [goTo(tp("issues.action.translate", count), "translate")];
      }
      if (next.kind !== "settings") { return []; }
      const own = next.choices.length > 0 && state.approval === "ok_or_unknown";
      let picker = null;
      // A fix with a choice: a picker with the first (default) choice selected, then one button.
      if (own && next.choices.length > 1) {
        picker = el("select", { class: "is-input", "aria-label": t("issues.pick.label") },
          next.choices.map(function (c) { return el("option", { value: c, text: t("issues.pick." + c) }); }));
        picker.value = next.choices.indexOf(picks[d.number]) >= 0 ? picks[d.number] : next.choices[0];
        kit.listen(picker, "change", "issues fixButtons: picker change", function () { picks[d.number] = picker.value; });
      }
      const fix = own ? act(t(FIX_LABELS[d.rule] || "issues.action.fix"), "wrench", "applyFix",
        function () { return { number: d.number, choice: picker ? picker.value : next.choices[0] }; }) : null;
      // Without a fix of the tool's own, opening the file at its line is the way forward; gray like every fix here.
      return [picker, fix, next.ref ? open(next.ref, "issues.action.settings", "secondary") : null];
    }

    /** "Open Languages": Setup > Languages, the one page where a project's languages are added. */
    function languagesButton() {
      return kit.button({ label: t("issues.action.languages"), icon: "go-to-file", kind: "secondary", busyOnClick: false,
        onClick: function () { ctx.command("saropaTranslate.openScreen", ["languages", { section: "languages" }]); } });
    }

    /**
     * Allow Changes beside an Undo the project's approval refused (the line says to allow changes first),
     * unless the card already draws the button for its own fix.
     */
    function undoApproval(d, undo, asking) {
      if (!undo || undo.tone !== "bad" || state.approval !== "needed" || (!asking && writes(d))) { return null; }
      const allow = kit.allowButton({ state: state.approval, primary: false, switch: state.approvalSwitch || null,
        onSwitch: function (token) { ctx.op("approvalAt", { number: d.number }); ctx.confirm(token); },
        onAllow: function () { ctx.op("approveProject", { number: d.number }); } });
      if (!allow) { return null; }
      // A refused Allow Changes click says why here, under its button.
      return [el("div", { class: "kit-actions" }, allow), state.approvalError && state.approvalAt === d.number
        ? el("p", { class: "is-note", role: "status", text: state.approvalError }) : null];
    }

    /** The body of one open issue. */
    function drawBody(d, n) {
      const busy = (state.busy || []).indexOf("detail") >= 0;
      // A result with its own button ("Open Overview" after an unsaved change) is the next step: the fix goes gray.
      // Fix: the fix buttons, Allow Changes and the Ignore form were left out while this card's question was open; all
      // stay now (a click replaces the question), so `asking` no longer hides anything in the body.
      const fixes = el("div", { class: "is-fixes kit-actions" }, fixButtons(d, busy));
      // The shared Undo of this issue's newest fix (plan 6b and 9.8).
      const undo = state.undo && state.undo.number === d.number ? state.undo.line : null;
      const allowUndo = undoApproval(d, undo, false);
      // One blue button per card: a result's own button or Undo's Allow Changes is the next step then.
      if ((n && noteAction(n)) || allowUndo) { quiet(fixes); }
      // Fix: "Change made" and the Undo line's "Changed N lines" said one result twice; the Undo line is it.
      const said = n && n.code === "fixed" && undo && undo.token ? null : n;
      const when = d.status === "closed" ? kit.relTime(d.closedAt, "issues.detail.fixed_at")
        : d.status === "ignored" ? kit.relTime(d.ignoredAt, "issues.detail.ignored_at")
          : d.status === "reopened" ? kit.relTime(d.openedAt, "issues.detail.back_since") : kit.relTime(d.openedAt, "issues.detail.since");
      // Fix: an open question of this card used to take the place of Close and Ignore; both stay (a click replaces it).
      const close = d.canClose ? kit.button({ label: t("issues.action.close"), icon: "pass", disabled: busy, busyOnClick: false,
        onClick: function () { ctx.op("close", { number: d.number }); } }) : null;
      // Once the issue is ignored (or closed) the reason field and its draft are done with.
      if (!d.canIgnore) {
        if (ignoring === d.number) { ignoring = null; }
        delete reasons[d.number];
      }
      const ignore = d.canIgnore && ignoring !== d.number ? kit.button({ label: t("issues.action.ignore"), icon: "circle-slash",
        kind: "secondary", disabled: busy, busyOnClick: false, onClick: function () { ignoring = d.number; draw(); } }) : null;
      const unignore = d.canUnignore ? kit.button({ label: t("issues.action.unignore"), icon: "debug-restart", disabled: busy,
        onClick: function () { ctx.op("unignore", { number: d.number }); } }) : null;
      return [
        el("p", { class: "kit-muted is-when" }, [when, d.language ? " · " + d.language : null]),
        explain(d),
        ignoredLine(d),
        approvalOf(d),
        // The target of "[the file listed below](here:issue-fix-N)" in this issue's explanation.
        el("div", { class: "kit-actions", dataset: { anchor: "issue-fix-" + d.number } }, [fixes, unignore,
          kit.rowMenu({ label: t("issues.row.menu", { number: kit.number(d.number) }), buttons: [close, ignore] })]),
        ignoreForm(d, busy),
        // The question, progress and result of this card's buttons appear here.
        kit.runSlot("issue-" + d.number),
        said ? noteLine(ctx, said, noteWords(d.number), noteAction(said)) : null,
        // Gray Undo, or how the Undo ended; below it Allow Changes where that is what refused it.
        undo ? kit.undoLine(undo, ctx) : null,
        allowUndo,
        examples(d),
        noteForm(d, busy),
        history(d)
      ];
    }

    /** Why and by whom an ignored issue is ignored. */
    function ignoredLine(d) {
      if (d.status !== "ignored") { return null; }
      return el("p", { class: "is-ignored" }, [
        el("span", { class: "is-event-what", text: t("issues.ignored.reason") }),
        el("span", { text: d.ignoreReason || t("issues.ignored.no_reason") }),
        d.ignoredBy ? el("span", { class: "kit-muted", text: actorWords(d.ignoredBy) }) : null]);
    }

    /**
     * Ignore's inline reason field: one line and Ignore Issue (which asks first, in this card), and Cancel.
     * Shown only after Ignore is clicked, so the card stays calm; the typed reason survives redraws.
     */
    function ignoreForm(d, busy) {
      if (ignoring !== d.number || !d.canIgnore) { return null; }
      const input = el("input", { type: "text", class: "is-input is-reason", maxlength: "300", placeholder: t("issues.ignore.hint"),
        "aria-label": t("issues.ignore.label") });
      input.value = reasons[d.number] || "";
      kit.listen(input, "input", "issues ignoreForm: input input", function () { reasons[d.number] = input.value; });
      const send = kit.button({ label: t("issues.ignore.send"), icon: "circle-slash", kind: "secondary", disabled: busy, onClick: function () {
        ctx.op("ignore", { number: d.number, reason: input.value });
      } });
      const cancel = kit.button({ label: t("issues.ignore.cancel"), kind: "secondary", busyOnClick: false, onClick: function () {
        // Cancel closes the field and forgets what was typed; nothing was sent.
        ignoring = null;
        delete reasons[d.number];
        draw();
      } });
      return el("div", { class: "is-part is-ignore" }, [el("label", { class: "is-field" }, [el("span", { text: t("issues.ignore.label") }), input]),
        el("div", { class: "kit-actions" }, [send, cancel])]);
    }

    /** The places of an issue: file and line, the line as it is now where known, and Open. */
    function examples(d) {
      const files = d.source === "settings";
      const list = d.samples.length ? el("ul", { class: "is-list" }, d.samples.map(function (s) {
        // Fix: the place was dead text beside a bare "Open" button. The place itself opens the file now; one
        // without a token (nothing to open) stays plain text.
        // Fix (style guide 5.2 rules 4 and 5): the opener and its Copy Path twin were two adjacent links in a list row, and
        // it opens a file in the editor; it is the default button with go-to-file now.
        const place = s.ref ? kit.button({ copyPath: true, label: s.label, icon: "go-to-file", busyOnClick: false,
          ariaLabel: t("issues.examples.open_aria", { place: s.label }), onClick: function () { ctx.openRef(s.ref); } })
          : el("code", { class: "is-path", text: s.label });
        return el("li", { class: "is-sample" }, [place,
          s.id ? el("code", { class: "kit-muted is-id", text: s.id }) : null,
          s.text ? el("code", { class: "is-line", text: s.text }) : null]);
      })) : el("p", { class: "kit-muted", text: t("issues.examples.none") });
      const more = d.count > d.samples.length && d.samples.length ? el("p", { class: "kit-muted",
        text: tp(files ? "issues.examples.more_places" : "issues.examples.more", d.count - d.samples.length) }) : null;
      return el("div", { class: "is-part" }, [el("h4", { class: "is-subtitle",
        text: t(files ? "issues.examples.places" : "issues.examples.title") }), list, more]);
    }

    /** The note: the saved text as the field's value, and Save Note. The draft survives redraws. */
    function noteForm(d, busy) {
      const area = el("textarea", { class: "is-input is-area", rows: "2", "aria-label": t("issues.note.label") });
      // The sent draft is dropped only once the saved note is what was sent: dropping it on send showed
      // the old note after a refused or failed save. Text typed since the send is kept.
      const sent = sentNotes[d.number];
      if (sent !== undefined && sent.replace(/\r\n/g, "\n").trim() === (d.note || "")) {
        if (drafts[d.number] === sent) { delete drafts[d.number]; }
        delete sentNotes[d.number];
      }
      area.value = drafts[d.number] !== undefined ? drafts[d.number] : d.note || "";
      kit.listen(area, "input", "issues noteForm: area input", function () { drafts[d.number] = area.value; });
      const save = kit.button({ label: t("issues.note.save"), icon: "save", kind: "secondary", disabled: busy, onClick: function () {
        // The draft stays until the saved note comes back as the issue's own (above).
        drafts[d.number] = area.value;
        sentNotes[d.number] = area.value;
        ctx.op("note", { number: d.number, text: area.value });
      } });
      return el("div", { class: "is-part" }, [el("h4", { class: "is-subtitle", text: t("issues.note.title") }), area,
        el("div", { class: "kit-actions" }, save)]);
    }

    /** The history: the tool's events, or the dates alone until the full history is read. */
    function history(d) {
      const rows = d.events.map(function (e) {
        const words = ["opened", "closed", "reopened", "note", "ignored", "unignored"].indexOf(e.action) >= 0 ? t("issues.event." + e.action) : t("issues.event.other");
        const reason = e.reason && i18n.has("issues.reason." + e.reason) ? t("issues.reason." + e.reason) : null;
        const actor = e.actor ? actorWords(e.actor) : null;
        return el("li", { class: "is-event" }, [el("span", { class: "is-event-what", text: words }), kit.relTime(e.at),
          reason ? el("span", { class: "kit-muted", text: reason }) : null, actor ? el("span", { class: "kit-muted", text: actor }) : null,
          // The reason a person gave for ignoring, also kept on the closing of an ignored issue.
          e.ignoreReason ? el("span", { class: "kit-muted", text: t("issues.event.ignore_reason", { reason: e.ignoreReason }) }) : null]);
      });
      return el("div", { class: "is-part" }, [el("h4", { class: "is-subtitle", text: t("issues.history.title") }),
        el("ol", { class: "is-list" }, rows),
        d.fullHistory ? null : el("p", { class: "kit-muted", text: t("issues.history.partial") })]);
    }

    // ------------------------------------------------------------ Report an Issue

    /** The form card, made once: its fields keep what was typed across every redraw. */
    function buildForm() {
      form.language = el("select", { class: "is-input", "aria-label": t("issues.form.language") });
      form.file = el("input", { type: "text", class: "is-input", placeholder: t("issues.form.file_hint"), "aria-label": t("issues.form.file") });
      form.text = el("input", { type: "text", class: "is-input", placeholder: t("issues.form.text_hint"), "aria-label": t("issues.form.text") });
      form.what = el("input", { type: "text", class: "is-input", "aria-label": t("issues.form.what") });
      form.note = el("textarea", { class: "is-input is-area", rows: "2", "aria-label": t("issues.form.note") });
      // The file follows the language until the user types one of their own.
      form.fileTyped = false;
      kit.listen(form.file, "input", "issues buildForm: form.file input", function () { form.fileTyped = Boolean(form.file.value.trim()); });
      kit.listen(form.language, "change", "issues buildForm: form.language change", function () { if (!form.fileTyped) { form.file.value = fileFor(form.language.value); } });
      form.send = kit.button({ label: t("issues.form.send"), icon: "report", onClick: function () {
        ctx.op("add", { locale: form.language.value, file: form.file.value, key: form.text.value, title: form.what.value,
          note: form.note.value });
      } });
      // Without a language there is nothing to report against: the sentence and the page that adds one.
      form.none = el("div", { class: "is-part", hidden: true }, [el("p", { class: "kit-muted", text: t("issues.form.no_languages") }),
        el("div", { class: "kit-actions" }, languagesButton())]);
      const field = function (label, input) { return el("label", { class: "is-field" }, [el("span", { text: label }), input]); };
      form.fields = el("div", { class: "is-fields" }, [field(t("issues.form.language"), form.language), field(t("issues.form.file"), form.file),
        field(t("issues.form.text"), form.text), field(t("issues.form.what"), form.what), field(t("issues.form.note"), form.note),
        el("div", { class: "kit-actions" }, form.send)]);
      const fold = kit.fold({ id: "issues.form", title: t("issues.form.title"), titleClass: "is-title", class: "is-card is-form",
        // A form has nothing to count: the pill says what the section starts: a new report.
        fact: t("issues.form.fact"),
        children: [el("p", { class: "kit-muted", text: t("issues.form.about") }), form.none, form.fields,
          // Adding's progress, failure and result appear under its button.
          kit.runSlot("form"), slots.formNote.node] });
      form.fold = fold;
      return fold.node;
    }

    /** The file the form fills in for a language. */
    function fileFor(locale) {
      const found = ((state && state.form && state.form.languages) || []).find(function (l) { return l.locale === locale; });
      return found ? found.file : "";
    }

    /** Refresh the form's choices and its result line; typed values are left alone. */
    function drawForm() {
      const languages = (state.form && state.form.languages) || [];
      const before = form.language.value;
      fillSelect(form.language, languages.map(function (l) { return [l.locale, l.name]; }), before);
      if (!form.fileTyped) { form.file.value = fileFor(form.language.value); }
      form.none.hidden = languages.length > 0;
      form.fields.hidden = !languages.length;
      form.send.disabled = (state.busy || []).indexOf("form") >= 0;
      const n = state.form && state.form.note;
      // A result or refusal opens the form, so the line is seen next to the button that made it.
      if (n) { form.fold.reveal(); }
      // A successful add empties the fields for the next report.
      if (n && n.code === "added" && form.lastAdded !== n.number) {
        form.lastAdded = n.number;
        [form.text, form.what, form.note].forEach(function (x) { x.value = ""; });
      }
      slots.formNote.draw(n, function () {
        return noteLine(ctx, n, { added: t("issues.result.added", { number: kit.number(n && n.number || 0) }) });
      });
    }

    // ------------------------------------------------------------ developer card

    /** The tool's own reported bugs (developer only): their state, Open Report and Close Fixed Reports. */
    function drawDev() {
      const qa = state.qa;
      if (!state.dev || !qa) { return null; }
      // A word the tool does not list reads "No automatic check", which nothing here clears: neutral (7.11).
      const levelOfReport = function (r) { return REPORT_LEVELS[r.tool] || "neutral"; };
      const worst = kit.worstWarning(qa.rows.map(levelOfReport));
      const reopen = qa.rows.filter(function (r) { return r.qa === "closed" && r.tool === "detected"; }).length;
      let action = null;
      // Fix: the update button was left out while its question was open; it stays (a click re-asks).
      if (qa.closable && reopen) {
        // Both moves at once: named as the question names it ("Update N Reports"), not as closing alone.
        action = kit.button({ label: tp("issues.dev.update", qa.closable + reopen), icon: "sync",
          onClick: function () { ctx.op("qaClose"); } });
      } else if (qa.closable) {
        action = kit.button({ label: tp("issues.dev.close", qa.closable), icon: "pass", onClick: function () { ctx.op("qaClose"); } });
      } else if (reopen) {
        action = kit.button({ label: tp("issues.dev.reopen", reopen), icon: "issue-reopened", onClick: function () { ctx.op("qaClose"); } });
      } else {
        action = el("p", { class: "kit-muted", text: t("issues.dev.nothing") });
      }
      const list = el("ul", { class: "is-list" }, qa.rows.map(function (r) {
        return el("li", { class: "is-sample" }, [el("span", { class: "is-row-title", text: r.title }),
          qa.scope === "all" ? el("span", { class: "kit-muted", text: r.project }) : null,
          el("span", { class: "is-tag", text: t("issues.dev.state." + (r.qa === "closed" || r.qa === "reopened" ? r.qa : "open")) }),
          kit.status({ level: levelOfReport(r), compact: true, word: t("issues.dev.tool." + (REPORT_LEVELS[r.tool] ? r.tool : "no_check")) }).node,
          kit.button({ copyPath: true, label: t("issues.dev.open"), kind: "secondary", icon: "go-to-file", busyOnClick: false,
            onClick: function () { ctx.openRef(r.ref); } })]);
      }));
      return kit.fold({ id: "issues.dev", title: qa.scope === "all" ? t("issues.dev.title_all") : t("issues.dev.title"),
        titleClass: "is-title", class: "is-card", level: worst, count: qa.rows.length,
        children: [el("p", { class: "kit-muted", text: t("issues.dev.meaning") }), el("div", { class: "kit-actions" }, action),
          // Close Fixed Reports' question, progress and result appear here, under its button.
          kit.runSlot("dev"), noteLine(ctx, state.qaNote, null), list] }).node;
    }

    /** The frame changed: only the first-check words follow it. */
    function frame(frameState) {
      if (first) { first.update(frameState && frameState.rechecking); }
    }

    /** The tab is going away. */
    function destroy() {
      if (holder) { holder.remove(); }
      holder = null;
      slots = null;
      list = null;
      first = null;
    }

    return { mount: mount, update: update, frame: frame, destroy: destroy,
      // For tests: the list choices and the rows shown.
      _view: view, _shown: function () { return state ? filtered().map(function (r) { return r.number; }) : []; } };
  }

  // Problems draws this record in its History filter (root.SaropaIssuesPart.create({ embedded: true })).
  root.SaropaIssuesPart = { create: create };
  root.SaropaScreen.register("issues", create());
})(typeof window !== "undefined" ? window : globalThis);
