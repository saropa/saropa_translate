/*
 * Audit > Issues tab: the tool's own record of the open project's issues (plans/history/2026.12/2026.12.01/issues_page_per_project.md).
 * The view model is built by extension/src/screens/tabs/issues.ts (issuesModel.ts IssuesState); this file
 * draws it and sends back what the user did. Filtering and searching happen here, so they answer at once;
 * every change to the record goes to the extension as an op.
 *
 * Layout, top to bottom: the state (first check, not available, failure with the last good list), the
 * summary card (one status: green none open, yellow warnings, red broken; the Update Issue List fix when
 * the record missed a check), the list card (status segment, language, kind, search, Clear Filters, then
 * the issues grouped by kind), the detail card of the picked issue (examples, history, note, one next-step
 * sentence and its button, Mark Fixed for hand-made issues, Ignore with its reason field, or Stop Ignoring
 * for an ignored issue), the Report an Issue form, and for developers the reported bugs card.
 *
 * Rules kept: text only through textContent (kit.el); colors only through css classes; one status marker
 * per card (the rows inside a group are plain); questions, progress and results appear in the card whose
 * button asked (run slots); typed text survives redraws (the form and the note keep their own nodes).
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
    empty: "attention", gone: "neutral", failed: "problem" };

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

  /** An issue's title in the screen's language; the tool's own title when the key is not known here. */
  function titleOf(row) {
    const p = row.titleParams || {};
    const language = row.language || row.locale || "";
    switch (row.titleKey) {
      case "issues.title.texts": return t("issues.row.texts", { kind: kindWord(row.rule), language: language });
      case "issues.title.settings": return t("issues.row.settings", { rule: p.rule || row.rule });
      case "issues.title.unused": return t("issues.row.unused", { file: p.resource || row.resource || "" });
      case "issues.title.extra": return t("issues.row.extra", { language: language });
      case "issues.title.saved": return tp("issues.row.saved", Number(p.count || 0));
      case "issues.title.manual": return p.text || row.title;
      default: return row.title;
    }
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

  /** The line under a click's card: a status badge and one sentence (the tool's own words when it gave some). */
  function noteLine(n, words) {
    if (!n) { return null; }
    const text = (words && words[n.code]) || n.text || t("issues.result.failed");
    // A failed change always says how to clear it: press the same button again (its card shows the button).
    return el("p", { class: "is-note", role: "status" }, [
      kit.status({ level: NOTE_LEVELS[n.code] || "attention", compact: true }).node, el("span", { text: text }),
      n.code === "failed" ? el("span", { text: t("issues.result.failed_fix") }) : null]);
  }

  function create() {
    let ctx = null;
    let state = null;
    let holder = null;
    let first = null;
    let slots = null;
    let placeConfirm = null;
    let lastFocusSeq = 0;
    // The list's choices; status, language and kind outlive the panel (ctx.ui), the search does not.
    const view = { segment: "open", locale: "", source: "", search: "" };
    // Typed text kept across redraws: the note draft per issue number.
    const drafts = {};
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
        if (!inSegment(row, view.segment)) { return false; }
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

    // ------------------------------------------------------------ mounting

    /** Called once: skeleton rows until the first state arrives. */
    function mount(node, tabCtx) {
      ctx = tabCtx;
      holder = el("div", { class: "kit-tab is-tab" });
      node.appendChild(holder);
      first = kit.firstCheck("list", ctx.frame() && ctx.frame().rechecking);
      holder.appendChild(first.node);
      slots = null;
      restore();
    }

    /** Make the tab's parts once; later states only redraw the parts whose data changed. */
    function build() {
      slots = { state: slot("is-slot"), summary: slot("is-slot"), list: slot("is-slot"), detail: slot("is-slot"),
        formNote: slot("is-slot"), dev: slot("is-slot") };
      slots.stale = el("p", { class: "is-stale kit-last-good-label", hidden: true });
      slots.chips = kit.chips({ label: t("issues.filter.label"), items: [], onSelect: function (id) {
        view.segment = id;
        remember();
        draw();
      } });
      slots.locale = el("select", { class: "is-input", "aria-label": t("issues.filter.language") });
      slots.locale.addEventListener("change", function () { view.locale = slots.locale.value; remember(); draw(); });
      slots.source = el("select", { class: "is-input", "aria-label": t("issues.filter.kind") });
      slots.source.addEventListener("change", function () { view.source = slots.source.value; remember(); draw(); });
      slots.search = el("input", { type: "search", class: "is-input is-search", placeholder: t("issues.filter.search"),
        "aria-label": t("issues.filter.search") });
      slots.search.addEventListener("input", function () { view.search = slots.search.value; draw(); });
      slots.clear = kit.button({ label: t("issues.filter.clear"), kind: "secondary", busyOnClick: false, onClick: clearFilters });
      const tools = el("div", { class: "is-tools" }, [slots.locale, slots.source, slots.search, slots.clear]);
      slots.listCard = el("section", { class: "is-card", "aria-label": t("issues.list.title") }, [
        el("h3", { class: "is-title", text: t("issues.list.title") }), slots.chips.node, tools, slots.list.node]);
      slots.summaryCard = el("section", { class: "is-card", "aria-label": t("issues.summary.title") }, slots.summary.node);
      slots.detailCard = el("section", { class: "is-card", dataset: { anchor: "detail-card" }, "aria-live": "polite" }, slots.detail.node);
      slots.formCard = buildForm();
      holder.replaceChildren(slots.state.node, slots.stale, slots.summaryCard, slots.listCard, slots.detailCard, slots.formCard,
        slots.dev.node);
      // The open question goes into the slot of the card that asked; the summary card is the fallback.
      slots.confirmTop = el("div", { class: "is-confirm-top", hidden: true });
      slots.summaryCard.appendChild(slots.confirmTop);
      placeConfirm = kit.confirmPlacer(function () { return holder; }, function () { return slots.confirmTop; }, confirmWith);
    }

    /** The question's bar; Close Fixed Reports lists the reports it would change under it. */
    function confirmWith(c) {
      const bar = ctx.confirmBar({ id: c.id, text: c.text, label: c.action });
      const preview = state.pending === "qaClose" && state.qaPreview && state.qaPreview.length
        ? el("ul", { class: "is-list is-qa-preview" }, state.qaPreview.map(function (p) {
          return el("li", { class: "is-qa-change" }, [kit.status({ level: p.to === "closed" ? "ok" : "problem",
            word: t("issues.dev.to." + (p.to === "closed" ? "closed" : "reopened")) }).node, el("span", { text: p.title })]);
        })) : null;
      return preview ? el("div", { class: "is-confirm-box" }, [bar, preview]) : bar;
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

    /** Apply a new focus (Problems' issue link) once per sequence number: show the segment the issue is in. */
    function applyFocus() {
      const focus = state.focus;
      if (!focus || !focus.seq || focus.seq <= lastFocusSeq) { return; }
      lastFocusSeq = focus.seq;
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
      [slots.summaryCard, slots.listCard, slots.detailCard, slots.formCard, slots.dev.node].forEach(function (n) { n.hidden = off; });
      // Under a failure the parts below are the last good list: said once, above them.
      slots.stale.hidden = !(status === "failed" && state.stale);
      slots.stale.textContent = t("issues.stale");
      if (off) { return; }
      // A failure with nothing good before it has no list to show.
      const none = status === "failed" && !state.stale;
      slots.summaryCard.hidden = none;
      slots.listCard.hidden = none;
      slots.detailCard.hidden = none || !(state.issues || []).length;
      slots.summary.draw([status, state.summary, state.level, state.syncError, state.notes && state.notes.sync, state.checkedAt,
        state.busy, (state.issues || []).length, state.trend || null], drawSummary);
      drawFilters();
      const rows = filtered();
      slots.list.draw([rows, state.selected, filtering()], function () { return drawList(rows); });
      slots.detail.draw([state.detail, state.notes && state.notes.detail, state.busy, Boolean(state.confirm) && state.pending,
        ignoring], drawDetail);
      drawForm();
      slots.dev.draw([state.dev, state.qa, state.qaNote, Boolean(state.confirm) && state.pending], drawDev);
      // The slots exist now: the question goes into its own card.
      placeConfirm(ctx, state.confirm || null);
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
          if (action.tab) { ctx.send({ type: "switchTab", tab: action.tab }); } else { ctx.command(action.command); }
        } } : null });
      }
      if (status === "failed") {
        const e = state.error || {};
        // The fix is inline: the button reads the record again through the tool.
        return [kit.failure({ line: e.line, fix: e.fix, log: e.log,
          onOpenLog: e.logRef ? function () { ctx.openRef(e.logRef); } : null }),
        el("div", { class: "kit-actions" }, kit.button({ label: t("issues.failed.button"), icon: "refresh",
          onClick: function () { ctx.op("sync"); } })),
        kit.runSlot("summary")];
      }
      return null;
    }

    /** The summary card: one status, one line, and the fix when the record missed a check. */
    function drawSummary() {
      const s = state.summary || {};
      const empty = !(state.issues || []).length;
      const tone = state.level === "problem" ? "bad" : state.level === "attention" ? "warn" : "ok";
      const title = state.level === "problem" ? tp("issues.summary.broken", s.broken)
        : state.level === "attention" ? tp("issues.summary.warnings", s.warning) : t("issues.summary.none");
      const detail = empty ? t("issues.summary.empty_detail")
        : state.level === "ok" ? t("issues.summary.ok_detail") : t("issues.summary.attention_detail");
      const busy = (state.busy || []).indexOf("sync") >= 0;
      // The record missed the last check: the line and its fix, inside this card (every warning has a fix).
      const sync = state.syncError ? el("div", { class: "is-sync" }, [
        el("p", { class: "is-note" }, [kit.status({ level: "attention", compact: true }).node, el("span", { text: t("issues.sync.line") })]),
        el("div", { class: "kit-actions" }, kit.button({ label: t("issues.sync.button"), icon: "refresh", disabled: busy,
          onClick: function () { ctx.op("sync"); } }))]) : null;
      return [
        kit.headline({ tone: state.status === "failed" ? "info" : tone, title: title, detail: detail, checkedAt: state.checkedAt }),
        drawTrend(state.trend),
        sync,
        // Update Issue List's progress and failure appear here, under its button.
        state.status === "failed" ? null : kit.runSlot("summary"),
        noteLine(state.notes && state.notes.sync, { synced: t("issues.sync.done") })
      ];
    }

    /**
     * The trend strip inside the summary card (no box of its own, no status color): per check that changed
     * the list, a bar up for the issues it opened or brought back and a bar down for the ones the tool
     * fixed, on one shared scale. Up and down tell the two apart without color; the sentence under it says
     * the totals in words and is also the chart's accessible name. Fewer than two checks: one plain line.
     */
    function drawTrend(trend) {
      if (!trend || !(trend.points || []).length) {
        return el("p", { class: "is-trend-none", text: t("issues.trend.none") });
      }
      const points = trend.points;
      const words = tp("issues.trend.summary", points.length, { opened: kit.number(trend.opened), fixed: kit.number(trend.fixed) });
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

    /** The issues grouped by kind; each group carries the one status marker of its rows. */
    function drawList(rows) {
      if (!(state.issues || []).length) {
        return el("p", { class: "kit-muted", text: t("issues.empty.none") });
      }
      if (!rows.length) {
        return kit.empty(t("issues.empty.filtered"), { label: t("issues.filter.clear"), onClick: clearFilters });
      }
      const groups = SOURCES.concat(["other"]).map(function (src) {
        return { src: src, rows: rows.filter(function (r) { return sourceOf(r) === src; }) };
      }).filter(function (g) { return g.rows.length; });
      // Rows and group markers warn; the fix lives in the detail card, so one sentence says where (7.11).
      const warns = rows.some(function (r) { return levelOf(r) === "attention" || levelOf(r) === "problem"; });
      const hint = warns ? el("p", { class: "kit-muted is-hint", text: t("issues.list.fix_hint") }) : null;
      const grouped = el("div", { class: "is-groups", role: "region", "aria-label": t("issues.list.label") }, groups.map(function (g) {
        // One marker per group, only when a row warns (a group of fixed issues stays plain).
        const worst = kit.worstWarning(g.rows.map(levelOf));
        return el("div", { class: "is-group" }, [
          el("h4", { class: "is-group-title" }, [el("span", { text: t("issues.source." + g.src) }),
            el("span", { class: "kit-count", text: kit.number(g.rows.length) }), kit.status({ level: worst }).node]),
          el("ul", { class: "is-list", role: "list" }, g.rows.map(rowNode))
        ]);
      }));
      return [hint, grouped];
    }

    /** One issue row: a button that picks it; number, title, language, count, and the plain status icon. */
    function rowNode(row) {
      const picked = row.number === state.selected;
      const title = titleOf(row);
      const button = el("button", { type: "button", class: kit.names("list-btn", "is-row", picked && "is-picked"),
        "aria-current": picked ? "true" : null, "aria-label": t("issues.row.aria", { number: kit.number(row.number), title: title }),
        dataset: { number: String(row.number) } }, [
        rowIcon(row),
        el("span", { class: "is-num kit-muted", text: t("issues.row.number", { number: kit.number(row.number) }) }),
        el("span", { class: "is-row-title", text: title }),
        row.status === "reopened" ? el("span", { class: "is-tag", text: t("issues.row.back") }) : null,
        row.status === "ignored" ? el("span", { class: "is-tag", text: t("issues.row.ignored") }) : null,
        el("span", { class: "is-row-meta kit-muted", text: tp("issues.row.count", row.count) })
      ]);
      button.addEventListener("click", function () {
        // The pick shows at once; the extension then reads the issue's full history.
        holder.querySelectorAll("button.is-row.is-picked").forEach(function (b) { b.classList.remove("is-picked"); b.removeAttribute("aria-current"); });
        button.classList.add("is-picked");
        button.setAttribute("aria-current", "true");
        ctx.op("select", { number: row.number });
      });
      return el("li", { class: "is-item" }, button);
    }

    /** The next-step sentence of the picked issue. */
    function nextWords(d) {
      if (d.next.kind === "none") { return t("issues.next.none"); }
      if (d.next.kind === "ignored") { return t("issues.next.ignored"); }
      if (d.next.kind === "settings") { return t("issues.next.settings"); }
      if (d.next.kind === "example") { return t("issues.next.extra"); }
      if (d.source === "unused") { return t("issues.next.unused"); }
      if (d.source === "saved") { return t("issues.next.saved"); }
      if (d.source === "manual") { return t("issues.next.manual"); }
      return d.rule === "missing" ? t("issues.next.missing") : t("issues.next.problems");
    }

    /** The picked issue's one primary button, by its next step; null when fixed. */
    function nextButton(d, asking) {
      const kind = asking ? "secondary" : "primary";
      if (d.next.kind === "problems") {
        return kit.button({ label: t("issues.action.problems"), icon: "wrench", kind: kind, busyOnClick: false,
          onClick: function () { ctx.op("fix", { number: d.number }); } });
      }
      if (d.next.kind === "settings") {
        return kit.button({ label: t("issues.action.settings"), icon: "settings-gear", kind: kind, busyOnClick: false,
          onClick: function () { ctx.op("fix", { number: d.number }); } });
      }
      if (d.next.kind === "example" && d.next.ref) {
        return kit.button({ label: t("issues.action.example"), icon: "go-to-file", kind: kind, busyOnClick: false,
          onClick: function () { ctx.openRef(d.next.ref); } });
      }
      return null;
    }

    /** The detail card of the picked issue. */
    function drawDetail() {
      const d = state.detail;
      const n = state.notes && state.notes.detail;
      if (!d) {
        // No issue picked: the card has no status of its own.
        kit.statusFrame(slots.detailCard, null);
        return [el("p", { class: "kit-muted", text: t("issues.detail.pick") }), noteLine(n, { gone: t("issues.result.gone") })];
      }
      const level = levelOf(d);
      // Any open question of this card (Mark Fixed or Ignore) takes the place of the buttons it came from.
      const asking = Boolean(state.confirm) && (state.pending === "close" || state.pending === "ignore");
      const busy = (state.busy || []).indexOf("detail") >= 0;
      kit.statusFrame(slots.detailCard, level);
      const when = d.status === "closed" ? kit.relTime(d.closedAt, "issues.detail.fixed_at")
        : d.status === "ignored" ? kit.relTime(d.ignoredAt, "issues.detail.ignored_at")
          : d.status === "reopened" ? kit.relTime(d.openedAt, "issues.detail.back_since") : kit.relTime(d.openedAt, "issues.detail.since");
      const close = d.canClose && !asking ? kit.button({ label: t("issues.action.close"), icon: "pass", disabled: busy, busyOnClick: false,
        onClick: function () { ctx.op("close", { number: d.number }); } }) : null;
      // The reason field belongs to one issue; picking another closes it.
      if (ignoring !== d.number) { ignoring = null; }
      // Fix: once the issue is ignored (or closed) the field and its draft are done with. Before, the marker
      // stayed set, so after Stop Ignoring the field reopened by itself with the old reason in it.
      if (!d.canIgnore) {
        if (ignoring === d.number) { ignoring = null; }
        delete reasons[d.number];
      }
      const ignore = d.canIgnore && !asking && ignoring === null ? kit.button({ label: t("issues.action.ignore"), icon: "circle-slash",
        kind: "secondary", disabled: busy, busyOnClick: false, onClick: function () { ignoring = d.number; draw(); } }) : null;
      const unignore = d.canUnignore ? kit.button({ label: t("issues.action.unignore"), icon: "debug-restart", disabled: busy,
        onClick: function () { ctx.op("unignore", { number: d.number }); } }) : null;
      return [
        el("h3", { class: "is-title" }, [el("span", { text: t("issues.detail.title", { number: kit.number(d.number) }) }),
          kit.status({ level: level, word: levelWord(d) }).node]),
        el("p", { class: "is-detail-title", text: titleOf(d) }),
        el("p", { class: "kit-muted is-when" }, [when, d.language ? " · " + d.language : null]),
        el("p", { class: "is-next", text: nextWords(d) }),
        ignoredLine(d),
        el("div", { class: "kit-actions" }, [nextButton(d, asking), close, unignore, ignore]),
        ignoreForm(d, busy, asking),
        // The question, progress and result of this card's buttons appear here.
        kit.runSlot("detail"),
        noteLine(n, { noted: t("issues.result.noted"), closed: t("issues.result.closed", { number: kit.number(d.number) }),
          ignored: t("issues.result.ignored", { number: kit.number(d.number) }),
          unignored: t("issues.result.unignored", { number: kit.number(d.number) }),
          gone: t("issues.result.gone"), empty: t("issues.note.empty") }),
        examples(d),
        noteForm(d, busy),
        history(d)
      ];
    }

    /** Why and by whom an ignored issue is ignored (plain text: the card's neutral frame is its one status). */
    function ignoredLine(d) {
      if (d.status !== "ignored") { return null; }
      return el("p", { class: "is-ignored" }, [
        el("span", { class: "is-event-what", text: t("issues.ignored.reason") }),
        el("span", { text: d.ignoreReason || t("issues.ignored.no_reason") }),
        d.ignoredBy ? el("span", { class: "kit-muted", text: d.ignoredBy === "tool" ? t("issues.actor.tool") : t("issues.actor.person", { name: d.ignoredBy }) }) : null]);
    }

    /**
     * Ignore's inline reason field: one line and Ignore Issue (which asks first, in this card), and Cancel.
     * Shown only after Ignore is clicked, so the card stays calm; the typed reason survives redraws.
     */
    function ignoreForm(d, busy, asking) {
      if (ignoring !== d.number || !d.canIgnore || asking) { return null; }
      const input = el("input", { type: "text", class: "is-input is-reason", maxlength: "300", placeholder: t("issues.ignore.hint"),
        "aria-label": t("issues.ignore.label") });
      input.value = reasons[d.number] || "";
      input.addEventListener("input", function () { reasons[d.number] = input.value; });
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

    /** The examples of the picked issue, each with Open where it has a place. */
    function examples(d) {
      const list = d.samples.length ? el("ul", { class: "is-list" }, d.samples.map(function (s) {
        return el("li", { class: "is-sample" }, [el("code", { class: "is-path", text: s.label }),
          s.id ? el("code", { class: "kit-muted is-id", text: s.id }) : null,
          s.ref ? kit.button({ label: t("issues.examples.open"), kind: "secondary", icon: "go-to-file", busyOnClick: false,
            ariaLabel: t("issues.examples.open_aria", { place: s.label }), onClick: function () { ctx.openRef(s.ref); } }) : null]);
      })) : el("p", { class: "kit-muted", text: t("issues.examples.none") });
      const more = d.count > d.samples.length && d.samples.length ? el("p", { class: "kit-muted",
        text: tp("issues.examples.more", d.count - d.samples.length) }) : null;
      return el("div", { class: "is-part" }, [el("h4", { class: "is-subtitle", text: t("issues.examples.title") }), list, more]);
    }

    /** The note: the saved text as the field's value, and Save Note. The draft survives redraws. */
    function noteForm(d, busy) {
      const area = el("textarea", { class: "is-input is-area", rows: "2", "aria-label": t("issues.note.label") });
      area.value = drafts[d.number] !== undefined ? drafts[d.number] : d.note || "";
      area.addEventListener("input", function () { drafts[d.number] = area.value; });
      const save = kit.button({ label: t("issues.note.save"), icon: "save", disabled: busy, onClick: function () {
        // The draft is sent; it is forgotten once the saved note comes back as the issue's own.
        ctx.op("note", { number: d.number, text: area.value });
        delete drafts[d.number];
      } });
      return el("div", { class: "is-part" }, [el("h4", { class: "is-subtitle", text: t("issues.note.title") }), area,
        el("div", { class: "kit-actions" }, save)]);
    }

    /** The history: the tool's events, or the dates alone until the full history is read. */
    function history(d) {
      const rows = d.events.map(function (e) {
        const words = ["opened", "closed", "reopened", "note", "ignored", "unignored"].indexOf(e.action) >= 0 ? t("issues.event." + e.action) : t("issues.event.other");
        const reason = e.reason && i18n.has("issues.reason." + e.reason) ? t("issues.reason." + e.reason) : null;
        const actor = e.actor === "tool" ? t("issues.actor.tool") : e.actor ? t("issues.actor.person", { name: e.actor }) : null;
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
      form.file.addEventListener("input", function () { form.fileTyped = Boolean(form.file.value.trim()); });
      form.language.addEventListener("change", function () { if (!form.fileTyped) { form.file.value = fileFor(form.language.value); } });
      form.send = kit.button({ label: t("issues.form.send"), icon: "report", onClick: function () {
        ctx.op("add", { locale: form.language.value, file: form.file.value, key: form.text.value, title: form.what.value,
          note: form.note.value });
      } });
      form.none = el("p", { class: "kit-muted", text: t("issues.form.no_languages"), hidden: true });
      const field = function (label, input) { return el("label", { class: "is-field" }, [el("span", { text: label }), input]); };
      form.fields = el("div", { class: "is-fields" }, [field(t("issues.form.language"), form.language), field(t("issues.form.file"), form.file),
        field(t("issues.form.text"), form.text), field(t("issues.form.what"), form.what), field(t("issues.form.note"), form.note),
        el("div", { class: "kit-actions" }, form.send)]);
      const fold = kit.fold({ id: "issues.form", title: t("issues.form.title"), titleClass: "is-title", class: "is-card is-form",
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
        return noteLine(n, { added: t("issues.result.added", { number: kit.number(n && n.number || 0) }) });
      });
    }

    // ------------------------------------------------------------ developer card

    /** The tool's own reported bugs (developer only): their state, Open Report and Close Fixed Reports. */
    function drawDev() {
      const qa = state.qa;
      if (!state.dev || !qa) { return null; }
      const levelOfReport = function (r) { return REPORT_LEVELS[r.tool] || "attention"; };
      const worst = kit.worstWarning(qa.rows.map(levelOfReport));
      const reopen = qa.rows.filter(function (r) { return r.qa === "closed" && r.tool === "detected"; }).length;
      const asking = Boolean(state.confirm) && state.pending === "qaClose";
      let action = null;
      if (asking) {
        action = null;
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
          kit.button({ label: t("issues.dev.open"), kind: "secondary", icon: "go-to-file", busyOnClick: false,
            onClick: function () { ctx.openRef(r.ref); } })]);
      }));
      return kit.fold({ id: "issues.dev", title: qa.scope === "all" ? t("issues.dev.title_all") : t("issues.dev.title"),
        titleClass: "is-title", class: "is-card", level: worst, count: qa.rows.length,
        children: [el("p", { class: "kit-muted", text: t("issues.dev.meaning") }), el("div", { class: "kit-actions" }, action),
          // Close Fixed Reports' question, progress and result appear here, under its button.
          kit.runSlot("dev"), noteLine(state.qaNote, null), list] }).node;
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
      first = null;
    }

    return { mount: mount, update: update, frame: frame, destroy: destroy,
      // For tests: the list choices and the rows shown.
      _view: view, _shown: function () { return state ? filtered().map(function (r) { return r.number; }) : []; } };
  }

  root.SaropaScreen.register("issues", create());
})(typeof window !== "undefined" ? window : globalThis);
