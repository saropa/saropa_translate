/*
 * Check > For Translators: the manual tools that need someone who reads the language (plans/non_native_fix_flow.md
 * section c). The view model is extension/src/screens/tabs/translators.ts (TranslatorsState): the same project check the
 * Problems tab reads, cut to the rows that offer a hand tool, so nothing is scanned twice.
 *
 * What it draws: one line saying who the page is for, the problem rows grouped by language, and on each row only the
 * hand tools: Edit, It's Fine, Allow This Difference, Add to Glossary and Check Meaning with Model, plus the bulk
 * "Mark N as Fine" for ticked rows. Every click is an op the extension forwards to the Problems handlers, so a write
 * keeps its backup and its Undo line, and a result, error or question appears in the card where the click was made
 * (the row's own run slot, or the tab's action slot for a bulk click).
 *
 * It is opened only by a click on its tab or sidebar entry: no badge, no count, no status color, never a warning.
 * Warnings that can show here and their fixes (each in the same card): changes not allowed (Allow Changes), window
 * out of date (Reload Window), a check that did not finish (Try Again), a refused write (the row's error line, with
 * the row's tools still on it).
 */
(function (root) {
  "use strict";

  const kit = root.SaropaKit;
  const el = kit.el;
  const t = root.SaropaI18n.t;

  // The reasons "It's Fine" offers, by id (the extension maps each to the stored reason); the first is the default.
  const FINE_REASONS = ["correct", "name", "same", "unit"];
  // Texts built per language before "Show More": a project with thousands of problems must not build thousands of cards.
  const PAGE = 50;

  /** A plural string of this tab. */
  function tp(base, count, params) {
    return kit.tp(base, count, params);
  }

  /** One instance of the tab (the host mounts it once and sends every new state to update). */
  function create() {
    let ctx = null;
    let state = null;
    let holder = null;
    // The tab's parts: they exist from mount on, and each draw fills them.
    const parts = {};
    // Per row: the open edit field, the open reasons list, the open Allow/Glossary bar. Each keeps its node, so typed
    // text, focus and caret survive a redraw (the same rule as the Problems tab).
    const editors = {};
    const pickers = {};
    const bars = {};
    // Ticked row ids (for the bulk Mark as Fine) and how many rows of each language are built.
    const ticked = {};
    const shown = {};
    // Each language's section as last drawn (drawList), read by openGroups.
    let folds = {};
    // Per row: the tool whose op was sent last, so a failed write's button reopens that tool and no other.
    const lastOp = {};
    let placeConfirm = null;
    let noticeLines = [];
    let undoLines = [];

    /** The language's name from the state, else its code. */
    function languageName(locale) {
      const found = (state && state.languages || []).find(function (l) { return l.locale === locale; });
      return found ? found.name : locale;
    }

    /** The newest copy of a row by id (an action chosen after a redraw acts on current data). */
    function currentRow(id) {
      return (state && state.rows || []).find(function (r) { return r.id === id; }) || null;
    }

    /** True when a row offers a hand tool. */
    function offers(row, action) {
      return (row.translatorActions || []).indexOf(action) >= 0;
    }

    /** True while a write on the row is under way: its buttons wait, the run bar says why. */
    function isBusy(row) {
      return (state.busy || []).indexOf(row.id) >= 0;
    }

    // ------------------------------------------------------------ opening the forms

    /** Opens the form of a tool on a row, or sends the tool's op at once (Check Meaning needs no form). */
    function rowAction(row, action) {
      lastOp[row.id] = action;
      if (action === "meaning") { ctx.op("meaning", { ids: [row.id] }); return; }
      if (action === "edit") { editors[row.id] = editors[row.id] || { value: row.value || "" }; }
      if (action === "fine") { pickers[row.id] = { reason: FINE_REASONS[0] }; }
      if (action === "allowDiff") { bars[row.id] = { kind: "allowDiff", reason: "" }; }
      if (action === "glossary") { bars[row.id] = { kind: "glossary", term: row.english, translation: row.value || "" }; }
      drawList();
      focusForm(row.id);
    }

    /** Moves the keyboard into the form that just opened on a row. */
    function focusForm(id) {
      const editor = editors[id];
      const picker = pickers[id];
      const bar = bars[id];
      const target = (editor && editor.input) || (picker && picker.first) || (bar && bar.first) || null;
      if (target && typeof target.focus === "function") { target.focus(); }
    }

    /** Closes every form of a row (its write went through or it left the list). */
    function closeForms(id) {
      delete editors[id];
      delete pickers[id];
      delete bars[id];
    }

    // ------------------------------------------------------------ the forms

    /** The open edit field of a row: a textarea in the row's language with Save Text and Cancel. */
    function editorFor(row) {
      const editor = editors[row.id];
      if (!editor) { return null; }
      if (!editor.node) {
        editor.input = el("textarea", { class: "pr-edit-input", rows: "2", lang: row.locale,
          "aria-label": t("problems.edit.label", { language: languageName(row.locale) }) });
        editor.input.value = editor.value;
        editor.input.textContent = editor.value;
        editor.input.addEventListener("input", function () { editor.value = editor.input.value; });
        const save = kit.button({ label: t("problems.edit.save"), icon: "save", onClick: function () {
          ctx.op("edit", { id: row.id, value: editor.input.value });
        } });
        const cancel = kit.button({ label: t("problems.edit.cancel"), kind: "secondary", busyOnClick: false, onClick: function () {
          delete editors[row.id];
          drawList();
        } });
        editor.input.addEventListener("keydown", function (event) {
          // Escape leaves the field the way Cancel does; Ctrl+Enter saves, as in VS Code's own inputs.
          if (event.key === "Escape") { cancel.click(); }
          if (event.key === "Enter" && event.ctrlKey) { save.click(); }
        });
        editor.node = el("div", { class: "pr-edit" }, [editor.input, el("div", { class: "kit-actions" }, [save, cancel])]);
      }
      return editor.node;
    }

    /** The open It's Fine reasons list of a row (a pick list, never a typed field). */
    function pickerFor(row) {
      const picker = pickers[row.id];
      if (!picker) { return null; }
      if (picker.node) { return picker.node; }
      const close = kit.button({ label: t("problems.edit.cancel"), kind: "secondary", busyOnClick: false, onClick: function () {
        delete pickers[row.id];
        drawList();
      } });
      const name = "tr-reason-" + row.id;
      const choices = FINE_REASONS.map(function (reason) {
        const input = el("input", { type: "radio", name: name, value: reason, checked: picker.reason === reason });
        input.checked = picker.reason === reason;
        input.addEventListener("change", function () { picker.reason = reason; });
        return el("label", { class: "pr-reason" }, [input, el("span", { text: t("problems.fine.reason." + reason) })]);
      });
      picker.first = choices[0].children ? choices[0].children[0] : null;
      picker.node = el("div", { class: "pr-picker", role: "radiogroup", "aria-label": t("problems.fine.title") }, [
        el("p", { class: "pr-picker-title", text: t("problems.fine.title") }), el("div", { class: "pr-reasons" }, choices),
        el("div", { class: "kit-actions" }, [kit.button({ label: t("problems.fine.save"), icon: "check", onClick: function () {
          ctx.op("fine", { ids: [row.id], reason: picker.reason });
          delete pickers[row.id];
        } }), close])]);
      picker.node.addEventListener("keydown", function (event) {
        // Escape leaves the choices the way Cancel does.
        if (event.key === "Escape") { close.click(); }
      });
      return picker.node;
    }

    /** A one-line box of a bar that keeps its typed text in the bar. */
    function barInput(bar, field, label, lang) {
      const input = el("input", { type: "text", class: "pr-bar-input", maxlength: "300", "aria-label": label, lang: lang || null });
      input.value = bar[field] || "";
      input.addEventListener("input", function () { bar[field] = input.value; });
      return el("label", { class: "pr-bar-field" }, [el("span", { class: "pr-label", text: label }), input]);
    }

    /**
     * The inline bar of Allow This Difference (a reason for a placeholder or link difference; none for a text that may
     * match English) or Add to Glossary (the English term and this language's translation). Its button names the
     * action and sends it; the outcome comes back into the row.
     */
    function barFor(row) {
      const bar = bars[row.id];
      if (!bar) { return null; }
      if (bar.node) { return bar.node; }
      const lang = languageName(row.locale);
      const close = kit.button({ label: t("problems.edit.cancel"), kind: "secondary", busyOnClick: false, onClick: function () {
        delete bars[row.id];
        drawList();
      } });
      let fields;
      let send;
      if (bar.kind === "allowDiff") {
        const parity = row.allow === "parity";
        // Only a placeholder or link difference records why; a same-as-English text needs no reason.
        const field = parity ? barInput(bar, "reason", t("problems.allow.reason"), null) : null;
        send = function () {
          bar.sent = true;
          ctx.op("allowDiff", parity ? { id: row.id, reason: bar.reason || "" } : { id: row.id });
        };
        fields = [el("p", { class: "pr-picker-title", text: t(parity ? "problems.allow.title_parity" : "problems.allow.title_identical") }),
          el("p", { class: "kit-muted", text: t(parity ? "problems.allow.what_parity" : "problems.allow.what_identical", { language: lang, id: row.key }) }),
          field];
        bar.save = kit.button({ label: t("problems.allow.save"), icon: "pass", onClick: send });
        bar.first = field ? field.querySelectorAll("input")[0] : bar.save;
      } else {
        const term = barInput(bar, "term", t("problems.glossary.term"), "en");
        const translation = barInput(bar, "translation", t("problems.glossary.translation", { language: lang }), row.locale);
        send = function () {
          bar.sent = true;
          ctx.op("glossary", { id: row.id, term: bar.term || "", translation: bar.translation || "" });
        };
        fields = [el("p", { class: "pr-picker-title", text: t("problems.glossary.title") }), term, translation];
        bar.save = kit.button({ label: t("problems.glossary.save"), icon: "book", onClick: send });
        bar.first = term.querySelectorAll("input")[0];
      }
      // Where the change lands: the tool keeps it until Save to Project writes it into the project.
      fields.push(el("p", { class: "kit-muted", text: t("problems.bar.copy") }));
      fields.push(el("div", { class: "kit-actions" }, [bar.save, close]));
      bar.node = el("div", { class: "pr-picker pr-bar", role: "group", "aria-label": t(bar.kind === "allowDiff"
        ? "problems.action.allow_diff" : "problems.action.glossary") }, fields);
      bar.node.addEventListener("keydown", function (event) {
        // Escape leaves the bar the way Cancel does; Enter in a box sends, as in a one-line form.
        if (event.key === "Escape") { close.click(); }
        if (event.key === "Enter" && event.target && String(event.target.tagName).toLowerCase() === "input") { send(); }
      });
      return bar.node;
    }

    // ------------------------------------------------------------ rows

    /** One tool's button on a row; it names the row for a screen reader. */
    function toolButton(row, action, label, icon, kind) {
      const button = kit.button({ label: label, kind: kind || "secondary", icon: icon, busyOnClick: action === "meaning",
        disabled: isBusy(row), ariaLabel: t("problems.button.aria", { action: label, row: row.key + " " + languageName(row.locale) }),
        onClick: function () { rowAction(currentRow(row.id) || row, action); } });
      button.dataset.row = row.id;
      button.dataset.act = action;
      return button;
    }

    /**
     * A refused write in the row that asked. The tool's text alone said only why (rule 7.11 gap: no what-to-do, no
     * button), so the card now says what failed, the tool's reason, what to do, and offers Try Again, which reopens the
     * row's first form tool (or re-runs Check Meaning) so the person can correct the input and send it again.
     */
    function errorNode(row, error) {
      const order = ["edit", "fine", "allowDiff", "glossary", "meaning"];
      // The tool that failed is the one to reopen (a failed It's Fine must not open Edit). Only when the failing op is
      // unknown (the window was reloaded) or no longer offered does the first offered tool stand in.
      const failed = lastOp[row.id] && offers(row, lastOp[row.id]) ? lastOp[row.id] : null;
      const tool = failed || order.filter(function (a) { return offers(row, a); })[0] || null;
      const toolLabel = { edit: "problems.action.edit", fine: "problems.action.fine", allowDiff: "problems.action.allow_diff",
        glossary: "problems.action.glossary" };
      // Check Meaning runs again by itself, so it is a real retry; a form tool is only reopened for the person to send
      // again, so its button says "Reopen <tool>" and never claims to retry the write.
      const retry = tool ? kit.button({
        label: tool === "meaning" ? t("problems.line.try_again") : t("translators.error.reopen", { tool: t(toolLabel[tool]) }),
        kind: "secondary", icon: "refresh", busyOnClick: false,
        disabled: isBusy(row), onClick: function () { rowAction(currentRow(row.id) || row, tool); } }) : null;
      return kit.statusFrame(el("div", { class: "pr-miss-error", role: "status" }, [
        el("p", { text: t("translators.error.what") }),
        el("p", { class: "kit-muted", text: error }),
        // With no tool offered there is no button, so the sentence says what to do and where.
        el("p", { text: t(tool ? (tool === "meaning" ? "translators.error.todo_meaning" : "translators.error.todo") : "translators.error.no_tool") }),
        retry]), "problem");
    }

    /** One problem row: its texts, why it is listed, the hand tools, the open forms and the lines of its last click. */
    function rowNode(row) {
      const tick = el("input", { type: "checkbox", class: "tr-tick", "aria-label": t("translators.row.tick", { row: row.key }) });
      tick.checked = Boolean(ticked[row.id]);
      tick.addEventListener("change", function () {
        if (tick.checked) { ticked[row.id] = true; } else { delete ticked[row.id]; }
        drawBulk();
      });
      // The row's first tool stands on it; the others are in its "..." menu (screen density: five buttons on every row).
      const tools = [["edit", "problems.action.edit", "edit"], ["fine", "problems.action.fine", "check"],
        ["allowDiff", "problems.action.allow_diff", "pass"], ["glossary", "problems.action.glossary", "book"],
        ["meaning", "translators.action.meaning", "beaker"]].filter(function (tool) { return offers(row, tool[0]); });
      const buttons = tools.slice(0, 1).map(function (tool) { return toolButton(row, tool[0], t(tool[1]), tool[2]); });
      if (tools.length > 1) {
        buttons.push(kit.menu({ label: t("problems.menu.label", { row: row.key + " " + languageName(row.locale) }),
          items: tools.slice(1).map(function (tool) { return { id: tool[0], label: t(tool[1]), icon: tool[2], disabled: isBusy(row) }; }),
          onSelect: function (id) { rowAction(currentRow(row.id) || row, id); } }).button);
      }
      const note = (state.notes || {})[row.id] || null;
      // The change went through (its green line shows): the bar has done its job and closes, as on Problems.
      if (note && bars[row.id] && bars[row.id].sent) { delete bars[row.id]; }
      const error = (state.errors || {})[row.id] || null;
      return el("li", { class: "tr-row", dataset: { id: row.id } }, [
        el("div", { class: "tr-row-head" }, [tick, el("code", { class: "pr-id", text: row.key }),
          row.file ? kit.button({ copyPath: true, label: row.file.label, kind: "secondary", icon: "go-to-file", busyOnClick: false,
            onClick: function () { ctx.openRef(row.file.ref); } }) : null]),
        el("p", { class: "tr-line" }, [el("span", { class: "kit-muted", text: t("problems.row.english") + " " }),
          el("bdi", { lang: "en", text: row.english })]),
        el("p", { class: "tr-line" }, [el("span", { class: "kit-muted", text: t("translators.row.translation") + " " }),
          row.value === null || row.value === undefined
            ? el("span", { class: "kit-muted", text: t("problems.row.not_translated") })
            : el("bdi", { dir: "auto", lang: row.locale, text: row.value })]),
        row.detail ? el("p", { class: "kit-muted tr-detail", text: row.detail }) : null,
        el("div", { class: "pr-row-actions kit-actions" }, buttons),
        editorFor(row), pickerFor(row), barFor(row),
        // A project-list change went through: its green line, with the button that saves it (on Setup > Languages).
        note ? kit.statusFrame(el("p", { class: "pr-note", role: "status" }, [kit.icon("pass", { tone: "ok" }), el("span", { text: note }),
          kit.button({ label: t("problems.note.save"), kind: "secondary", busyOnClick: false,
            onClick: function () { ctx.command("saropaTranslate.openScreen", "languages"); } })]), "ok") : null,
        // A refused write says why in the row that asked; the row keeps its tools, so the line has its way out beside it.
        error ? errorNode(row, error) : null,
        kit.runSlot("row:" + row.id)]);
    }

    /** The rows of the state, grouped by language in the project's order. */
    function groups() {
      const order = (state.languages || []).map(function (l) { return l.locale; });
      const byLocale = {};
      (state.rows || []).forEach(function (r) { (byLocale[r.locale] = byLocale[r.locale] || []).push(r); });
      const locales = order.filter(function (l) { return byLocale[l]; })
        .concat(Object.keys(byLocale).filter(function (l) { return order.indexOf(l) < 0; }));
      return locales.map(function (locale) { return { locale: locale, rows: byLocale[locale] }; });
    }

    /** Draws the grouped list, or the one neutral sentence when no text needs a person who reads the language. */
    function drawList() {
      parts.list.replaceChildren();
      // Forms of rows that left the list (written, removed) close with them.
      const ids = {};
      (state.rows || []).forEach(function (r) { ids[r.id] = true; });
      [editors, pickers, bars, ticked].forEach(function (map) {
        Object.keys(map).forEach(function (id) { if (!ids[id]) { delete map[id]; } });
      });
      const all = groups();
      if (!all.length) {
        // Neutral information: nothing is wrong, so no warning icon and no button (style guide 7.11).
        parts.list.appendChild(el("p", { class: "kit-muted tr-empty", text: t("translators.empty") }));
        placeLines();
        return;
      }
      folds = {};
      all.forEach(function (g) {
        const limit = shown[g.locale] || PAGE;
        const items = g.rows.slice(0, limit).map(rowNode);
        const more = g.rows.length > limit
          ? kit.button({ label: tp("translators.more", g.rows.length - limit, { count: kit.number(g.rows.length - limit) }), kind: "secondary",
            busyOnClick: false, onClick: function () { shown[g.locale] = limit + PAGE; drawList(); } }) : null;
        // Screen density: every language's texts stood open under each other, 50 rows of six buttons per language. One
        // closed section per language; a click's answer inside one opens it again (its rows are built anew here).
        const fold = kit.fold({ id: "translators.lang." + g.locale, title: languageName(g.locale), count: g.rows.length, class: "tr-group",
          countLabel: tp("problems.group.count", g.rows.length, { count: kit.number(g.rows.length) }),
          // The only language there is starts open. Select All Shown covers open languages, so it follows every open and close.
          open: all.length === 1, onToggle: drawBulk, children: [el("ul", { class: "tr-rows" }, items), more] });
        folds[g.locale] = fold;
        parts.list.appendChild(fold.node);
        const speaks = g.rows.some(function (r) { return (state.errors || {})[r.id] || (state.notes || {})[r.id] || editors[r.id] || pickers[r.id] || bars[r.id]; });
        if (speaks) { fold.reveal(); }
      });
      placeLines();
    }

    // ------------------------------------------------------------ the bulk bar

    /** The languages whose section is open: only their rows are on the page for Select All Shown to tick. */
    function openGroups() {
      return groups().filter(function (g) { return folds[g.locale] && folds[g.locale].isOpen(); });
    }

    /** The bulk bar: Mark N as Fine for the ticked rows that offer it, Tick All Shown and Clear Ticks. */
    function drawBulk() {
      parts.bulk.replaceChildren();
      // The bulk click's run bar, result and question stay in this card (the extension anchors them on "actions"); the
      // slot is always here, so a line for a click on an emptied list still has its card.
      parts.bulk.appendChild(parts.actionsSlot);
      const rows = (state && state.rows) || [];
      if (!rows.length) { return; }
      const chosen = rows.filter(function (r) { return ticked[r.id] && offers(r, "fine"); });
      const buttons = [];
      if (chosen.length) {
        buttons.push(el("span", { class: "pr-selected", text: tp("problems.bulk.selected", chosen.length) }));
        buttons.push(kit.button({ label: tp("problems.bulk.fine", chosen.length), icon: "check", disabled: Boolean(writeOff()),
          title: writeOff() || null,
          onClick: function () {
            // A failed bulk write names It's Fine as the tool to reopen on every row it covered.
            chosen.forEach(function (r) { lastOp[r.id] = "fine"; });
            ctx.op("fine", { ids: chosen.map(function (r) { return r.id; }), reason: FINE_REASONS[0] });
          } }));
        buttons.push(kit.button({ label: t("problems.bulk.clear"), kind: "secondary", busyOnClick: false, onClick: function () {
          Object.keys(ticked).forEach(function (id) { delete ticked[id]; });
          drawList();
          drawBulk();
        } }));
      } else if (openGroups().length) {
        buttons.push(kit.button({ label: t("translators.tick_all"), kind: "secondary", icon: "check-all", busyOnClick: false, onClick: function () {
          // Only the rows drawn (the first PAGE or "Show More" count per language) are ticked: a click on Select All
          // Shown must never mark rows the person cannot see (400 rows with 50 shown ticked all 400 before).
          openGroups().forEach(function (g) {
            g.rows.slice(0, shown[g.locale] || PAGE).forEach(function (r) { if (offers(r, "fine")) { ticked[r.id] = true; } });
          });
          drawList();
          drawBulk();
        } }));
      }
      if (buttons.length) { parts.bulk.insertBefore(el("div", { class: "kit-actions tr-bulk" }, buttons), parts.actionsSlot); }
    }

    // ------------------------------------------------------------ notices, undo lines, states

    /** The reason writes are off, or null: this window is older than the installed version, or the last check failed. */
    function writeOff() {
      if (state.outdated && state.outdated.text) { return state.outdated.text; }
      if (state.status === "failed") { return t("problems.failed.writes_off"); }
      return null;
    }

    /** The slot of a card by its anchor, else the tab's own action slot. */
    function slotOf(anchor) {
      const slots = Array.prototype.slice.call(holder.querySelectorAll(".run-slot"));
      return slots.filter(function (node) { return node.dataset.anchor === anchor; })[0] || parts.actionsSlot;
    }

    /** One reversible action's result with its own Undo and close button. */
    function undoNode(u) {
      return kit.statusFrame(el("div", { class: "pr-notice pr-undo", role: "status" }, [
        kit.status({ level: kit.level(u.tone), compact: true }).node,
        u.subject ? el("bdi", { class: "pr-undo-subject kit-muted", text: u.subject }) : null,
        el("span", { class: "pr-notice-text", text: u.text }),
        kit.button({ label: u.busy ? t("kit.undo.undoing") : t("problems.notice.undo"), kind: "secondary", busyOnClick: false,
          disabled: Boolean(u.busy), onClick: function () { ctx.op("undo", { id: u.id }); } }),
        u.logRef ? kit.button({ copyPath: true, label: t("kit.run.open_log"), kind: "secondary", busyOnClick: false,
          onClick: function () { ctx.openRef(u.logRef); } }) : null,
        kit.iconButton("close", t("problems.notice.dismiss"), function () { ctx.op("dismiss", { id: u.id }); })]), u.tone);
    }

    /** The notice line of the last click, with the button that clears it (Allow Changes, or the notice's own fix). */
    function noticeNode(n) {
      return kit.statusFrame(el("div", { class: "pr-notice", role: "status" }, [
        kit.status({ level: kit.level(n.tone), compact: true }).node,
        el("span", { class: "pr-notice-text", text: n.text }),
        // Changes to the project are not allowed yet: one click allows; only a real click sends the token.
        n.approve && n.approveToken ? kit.button({ label: t("problems.notice.approve"), kind: "secondary", busyOnClick: true,
          onClick: function (event) {
            if (event && event.isTrusted === false) { kit.clearBusy(parts.notice); return; }
            ctx.confirm(n.approveToken);
          } }) : null,
        n.fix ? kit.fixButton(n.fix, ctx) : null,
        n.logRef ? kit.button({ copyPath: true, label: t("kit.run.open_log"), kind: "secondary", busyOnClick: false,
          onClick: function () { ctx.openRef(n.logRef); } }) : null,
        kit.iconButton("close", t("problems.notice.dismiss"), function () { ctx.op("dismiss"); })]), n.tone);
    }

    /** Puts the notice and the Undo lines into the card of the action that made them (a row, or the bulk bar). */
    function placeLines() {
      noticeLines.forEach(function (node) { node.remove(); });
      undoLines.forEach(function (node) { node.remove(); });
      noticeLines = [];
      undoLines = [];
      const n = state.notice;
      if (n) {
        const node = noticeNode(n);
        noticeLines.push(node);
        slotOf(n.anchor).appendChild(node);
      }
      (state.undos || []).forEach(function (u) {
        const node = undoNode(u);
        undoLines.push(node);
        slotOf(u.anchor).appendChild(node);
      });
    }

    /** The out-of-date window line: Reload Window is its fix, in the same card. */
    function drawOutdated() {
      parts.outdated.replaceChildren();
      if (!state.outdated || !state.outdated.text) { return; }
      parts.outdated.appendChild(kit.statusFrame(el("div", { class: "pr-outdated", role: "alert" }, [
        kit.icon("warning", { tone: "warn" }), el("span", { class: "pr-outdated-text", text: state.outdated.text }),
        kit.primary(t("problems.outdated.reload"), function () { ctx.command("workbench.action.reloadWindow"); }, { icon: "refresh" })]),
      "attention"));
    }

    /** The whole-tab states: first check, not available, failed (with the last good list below). Returns false to stop. */
    function drawState() {
      parts.state.replaceChildren();
      const status = state.status;
      if (status === "not_checked") {
        parts.state.appendChild(kit.firstCheck("list", ctx.frame() && ctx.frame().rechecking).node);
        return false;
      }
      if (status === "unavailable") {
        const u = state.unavailable || {};
        parts.state.appendChild(kit.unavailable({ title: u.title, why: u.why,
          action: u.action ? { label: u.action.label, onClick: function () { ctx.command(u.action.command, u.action.arg); } } : null }));
        return false;
      }
      if (status === "failed") {
        const e = state.error || {};
        // The failure card holds Try Again: the same request as the header's Refresh.
        parts.state.appendChild(kit.failure(Object.assign(kit.causeProps(e, ctx, { line: e.line, fix: e.fix }),
          { log: e.log, onOpenLog: e.logRef ? function () { ctx.openRef(e.logRef); } : null,
            retry: { label: t("problems.line.try_again"), onClick: function () { ctx.send({ type: "refresh" }); } } })));
        if (state.stale) { parts.state.appendChild(kit.relTime(state.checkedAt, "kit.state.last_good")); }
      }
      return true;
    }

    // ------------------------------------------------------------ the tab

    /** Called once: the tab's parts, with the sentence that says who the page is for. */
    function mount(node, tabCtx) {
      ctx = tabCtx;
      holder = el("div", { class: "kit-tab tr-tab" });
      node.appendChild(holder);
      parts.intro = el("p", { class: "kit-muted tr-intro", text: t("translators.intro") });
      parts.outdated = el("div", { class: "pr-outdated-slot" });
      parts.state = el("div", { class: "pr-state" });
      parts.notice = el("div", { class: "pr-notice-slot" });
      parts.bulk = el("div", { class: "tr-bulk-slot" });
      parts.actionsSlot = kit.runSlot("actions");
      parts.confirm = el("div", { class: "pr-confirm-slot" });
      parts.list = el("div", { class: "tr-list" });
      placeConfirm = kit.confirmPlacer(function () { return holder; }, function () { return parts.confirm; });
      holder.replaceChildren(parts.intro, parts.outdated, parts.state, parts.notice, parts.confirm, parts.bulk, parts.list);
    }

    /** A new view model: draw the states, the bulk bar, the list, then the lines and the open question. */
    function update(next) {
      state = next;
      drawOutdated();
      const go = drawState();
      parts.bulk.hidden = !go;
      parts.list.hidden = !go;
      if (go) {
        drawList();
        drawBulk();
      }
      placeConfirm(ctx, state.confirm || null);
    }

    /** The tab is going away. */
    function destroy() {
      if (holder) { holder.remove(); }
      holder = null;
    }

    return { mount: mount, update: update, destroy: destroy,
      // For tests: the rows drawn and the open forms.
      _rows: function () { return state ? state.rows : []; } };
  }

  root.SaropaScreen.register("translators", create());
})(typeof window !== "undefined" ? window : globalThis);
