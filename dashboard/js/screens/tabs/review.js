/*
 * Run > Review (plan 5.4, 5.5, 7.8; WOW 4): every translation that needs a person's eye, in one list
 * that fills itself. The extension side is extension/src/screens/tabs/review.ts; this file only draws
 * its view model and sends back what the user did.
 *
 * Layout, top to bottom (one primary button, style guide 2; density limit: at most six controls in the
 * default state, not counting the list's own rows, and nothing removed, only moved behind a labeled place):
 *   the "Projects" picker (developers only; this project is the default);
 *   for developers, a warning when the project's old generator would undo texts;
 *   the headline (what waits, when it was checked, and the tab's one primary button beside it: Redo
 *   {n} Texts for a group that waits, plan 4.5 and 5.7) or the first-check skeleton, the failure card or
 *   the not-available card; the approval line when writes to the project are not approved; a notice
 *   line; the inline confirmation bar; ONE group picker (every group with its count, empty ones too, and an
 *   (i) tip saying what the group on screen holds); the bulk buttons for ticked rows; the list grouped by
 *   language, every group a closed summary row with its own fix ("Redo 54 French Texts", "Approve 54 French
 *   Texts", plan 5.3). In a group a check stopped, a language opens to one closed line per reason (what is
 *   wrong, the count, Redo); texts show only inside an opened reason, a page at a time with Show More. Then two closed sections:
 *     "Filter the list" (the language picker and the list's filters), and
 *     "More tools" (steps by group, redo options, import and export, restore from backup, earlier redos;
 *     its header names what is inside and carries the worst mark of anything inside).
 *
 * One marker per fact (plan 5.4, 5.7): the only level is the headline's, and listed texts raise none. Chips, groups and
 * rows carry no color, pill or status word, and a text whose maker is unknown says nothing about it.
 *
 * Nothing is redrawn whole: the parts are made once in mount() and moved in update(), and row content
 * is reused while a row is unchanged, so a text being edited keeps its caret and the kit's rows slide
 * out when an action removes them.
 */
(function (root) {
  "use strict";

  const kit = root.SaropaKit;
  const i18n = root.SaropaI18n;
  const t = i18n.t;
  const tp = kit.tp;
  const el = kit.el;

  // The chips that need action: their primary button redoes (or keeps, for redone texts).
  const REDO_CHIPS = ["held_back", "english_changed", "old_engine", "stricter"];
  const ACTION_CHIPS = REDO_CHIPS.concat(["redone"]);

  /** The page language for language names. */
  function lang() {
    return root.document.documentElement.getAttribute("lang") || "en";
  }

  /** A language's name in the reader's language ("German"); the code when the runtime has none. */
  function languageName(code) {
    try {
      return new Intl.DisplayNames([lang()], { type: "language" }).of(code) || code;
    } catch (_err) {
      // An odd tag ("x-pseudo") has no name; its code is still a useful label.
      return code;
    }
  }

  /** A model's plain name with its version and size ("Qwen 3.5, 9B"), from the parts the extension sends. */
  function modelName(p) {
    if (!p) {
      return t("review.made.unknown");
    }
    if (p.version && p.size) {
      return t("review.model.name_version_size", { name: p.name, version: p.version, size: p.size });
    }
    if (p.version) {
      return t("review.model.name_version", { name: p.name, version: p.version });
    }
    return p.size ? t("review.model.name_size", { name: p.name, size: p.size }) : p.name;
  }

  /**
   * "Made by ..." for a row (old records that only say "qwen" read "Qwen, version unknown"); "" when no
   * maker is known anywhere. UI plan 9.9: the maker also comes from the language's history file.
   */
  function madeByText(m) {
    // Fix (plan 4.5, 6): "Maker not recorded" stood on every group of a project whose records lack the
    // engine. Nobody can fix that from the screen, so an unknown maker shows nothing at all.
    if (!m) {
      return "";
    }
    // Fix: a text left in English read "Made by nobody (left in English)"; nobody made it, so it says only that.
    if (m.engine === "english") {
      return t("review.made.english");
    }
    if (m.kind === "qwen_unknown") {
      return t("review.made.by", { who: t("review.made.qwen_unknown") });
    }
    if (m.kind === "model") {
      // Name and version only: the size is the model picker's fact, not every row's.
      return t("review.made.by", { who: modelName(m.model && m.model.size ? Object.assign({}, m.model, { size: "" }) : m.model) });
    }
    const key = "review.engine." + m.engine;
    // An engine the record calls "unknown", or one this catalog has no name for, is not a known maker.
    return m.engine !== "unknown" && i18n.has(key) ? t("review.made.by", { who: t(key) }) : "";
  }

  /**
   * The placeholder names of a text ("{count}", and the name of "{count, plural, ...}"), top level
   * only. The same reading as reviewModel.placeholders, so the warning while typing matches the check.
   */
  function placeholders(text) {
    const names = [];
    let depth = 0;
    for (let i = 0; i < text.length; i += 1) {
      if (text[i] === "{") {
        if (depth === 0) {
          const m = /^\{\s*([A-Za-z_][A-Za-z0-9_]*)\s*[,}]/.exec(text.slice(i));
          if (m && names.indexOf(m[1]) < 0) { names.push(m[1]); }
        }
        depth += 1;
      } else if (text[i] === "}" && depth > 0) {
        depth -= 1;
      }
    }
    return names;
  }

  // Fix (plan 1 step 7, 5.7): the chip's level was drawn on the headline, its badge, the tab badge, the
  // chip, and each group's edge, name and pill: red stamped seven times for one fact. The headline now
  // carries the level alone, so the per-chip tone and per-row status word helpers (chipTone, rowLevel)
  // are gone.

  // The chips whose texts a check stops: a group of them is fixed by a redo, never by approving it as is.
  const STOPPED_CHIPS = ["held_back", "stricter"];
  // Rows one Show More adds; the extension sends the same page (reviewModel.GROUP_PAGE).
  const GROUP_PAGE = 50;

  /** The tab, made once per mount. */
  function create() {
    let ctx = null;
    let state = null;
    let chip = null;
    // The last focus request applied (state.focusChip.seq), so each request switches the group once.
    let focusSeq = 0;
    let model = null;
    // Row ids whose maker is shown once on their group instead of on the row (rebuilt on every list draw).
    let madeShared = {};
    // The redo's optional filters: the old model that made the texts ("" for any) and where their old
    // text was found ("" for anywhere). Both only narrow the texts already chosen.
    let oldModel = "";
    let source = "";
    let editing = null;
    // The open Add to Glossary bar (one row at a time, like the editor): its row id, typed texts and node.
    let glossing = null;
    // Keeps the open question inside the card that asked it across redraws (kit.confirmPlacer).
    let placeConfirm = null;
    // Ticked texts of the backup preview, and whether a person's texts may be put back too (off by default).
    let restoreTicked = {};
    let restoreProtected = false;
    // The backup whose preview was last asked for, so an open section asks once and not on every state.
    let restoreAsked = null;
    // The earlier redos: the filters last sent, so a redraw does not ask again for the same read.
    let pastAsked = null;
    const contents = {};
    // groupSlots: the run slot of each group line, kept by name for the mount.
    const p = { groupSlots: {} };
    // The marks of the two read-only previews inside "More tools" ("problem", "attention" or null): the fold's
    // header shows the worst, so a failed read or a refused restore is never hidden by the closed fold.
    let restoreMark = null;
    let pastMark = null;
    // The open question's opener (the button that gets the focus back when it closes), or null.
    let question = null;
    // True from a click on the primary until a question opens: a redo reads a preview first, and by the time its
    // question arrives the primary may no longer hold the focus.
    let askedByPrimary = false;

    /** Remember the chip on screen, so the tab opens on it next time. */
    function remember() {
      ctx.ui.set({ chip: chip });
    }

    /** True while the list covers every project. */
    function every() {
      return Boolean(state && state.scope === "every");
    }

    /**
     * True when the list is the open project's and the tool never writes it. state.readOnly describes the open
     * folder only, so over every project (writable ones included) it must not quiet the screen or remove actions.
     */
    function readOnly() {
      return Boolean(state && state.readOnly) && !every();
    }

    /** The rows of the chip on screen. */
    function chipRows() {
      return (state && state.rows || []).filter(function (r) { return r.chips.indexOf(chip) >= 0; });
    }

    /** The count of the chip on screen (the whole count, rows not sent included). */
    function chipCount() {
      const c = (state && state.chips || []).find(function (x) { return x.id === chip; });
      return c ? c.count : 0;
    }

    /** The ticked row ids, or none (an action then covers every row of the chip). */
    function picked() {
      return p.list ? p.list.selected() : [];
    }

    /** How many texts an action covers: the ticked rows, or the whole chip. */
    function coverCount() {
      const ids = picked();
      return ids.length || chipCount();
    }

    /** Send one op for the chip, the ticked rows (or one row), and the model when it is a redo. */
    function act(op, ids, extra) {
      ctx.op(op, Object.assign({ chip: chip, ids: ids || picked() }, extra || {}));
    }

    /**
     * One titled part of the "More tools" fold: a semibold title, an optional count beside it, then its
     * content. Why not a fold each: five closed folds were five controls in the default state, and a fold
     * inside a fold is banned (style guide 5.3), so the parts are plain sections inside the one fold.
     * Returns {node, count(n)}; count(null) hides the number.
     */
    function toolSection(cls, title, children) {
      const count = el("span", { class: "kit-count review-tool-count", hidden: true });
      const head = el("p", { class: "review-tool-title" }, [el("span", { text: title }), count]);
      return {
        node: el("section", { class: "review-tool " + cls, dataset: { more: title } }, [head].concat(children)),
        title: title,
        // Only a number is written here; the visible words around it come from the string bundle.
        count: function (n) {
          count.hidden = n === null || n === undefined;
          count.textContent = count.hidden ? "" : kit.number(n);
          // A pill named "N items", so the number beside the part's title never reads as part of the title.
          if (!count.hidden) { kit.pill(count, n); }
        }
      };
    }

    /**
     * The "More tools" header: hidden when every part inside is hidden; its note names the parts that are
     * on offer (so a closed fold says what is inside); its mark is the worst of the previews inside, so a
     * failed backup read or a refused restore still shows while the fold is closed (style guide 7.11).
     */
    function drawTools() {
      const parts = [p.stepsSection, p.redoSection, p.actionsSection, p.restoreSection, p.pastSection]
        .filter(function (part) { return !part.node.hidden; });
      const filters = !p.narrow.node.hidden && p.narrow.node.parentNode === p.moreFold.body;
      p.moreFold.node.saropaMore.none = !(parts.length || filters) || state.status !== "ready";
      kit.settleMore(p.body);
      const names = (filters ? [t("review.narrow.title")] : []).concat(parts.map(function (part) { return part.title; }));
      let note = names.join(", ");
      try {
        // The reader's own list words ("A, B and C") where the runtime has them.
        note = new Intl.ListFormat(lang(), { style: "long", type: "conjunction" }).format(names);
      } catch (_err) {
        // An old runtime keeps the plain comma list.
      }
      // One mark per fact: a failed read outranks a refusal.
      const level = restoreMark === "problem" || pastMark === "problem" ? "problem" : restoreMark || pastMark || null;
      // The header mark is the signal; the fold is not forced open (a failed read is asked again by the user's own opening).
      // The pill counts the tool sections actually drawn (hidden ones are not counted), so it matches the note's list.
      p.moreFold.update({ note: note, level: level, count: names.length, countLabel: kit.tp("review.tools.count", names.length) });
    }

    // ---------------------------------------------------------------- parts made once

    /** Build every part of the tab, empty; update() fills them. */
    function build(node) {
      p.holder = el("div", { class: "kit-tab review-tab" });
      // Anchored: Remove protection draws its outcome back here, and the headline inside is rebuilt.
      p.top = el("div", { class: "review-top", dataset: { anchor: "review-top" } });
      // Whose texts: a picker with this project selected (never a typed field).
      p.scope = el("select", { class: "review-pick-select review-scope-select" }, [
        el("option", { value: "this", text: t("review.scope.this") }),
        el("option", { value: "every", text: t("review.scope.every") })]);
      kit.listen(p.scope, "change", "review build: p.scope change", function () { editing = null; chip = null; ctx.op("scope", { scope: p.scope.value }); });
      p.scopeBox = el("label", { class: "review-pick review-scope", hidden: true },
        [el("span", { class: "review-model-label", text: t("review.scope.label") }), p.scope]);
      // Which language's texts: every language by default, or one (Overview's Review Waiting Texts on a
      // language row chooses it). The extension narrows the counts, the list and every action to it.
      p.language = el("select", { class: "review-pick-select review-language-select" });
      kit.listen(p.language, "change", "review build: p.language change", function () { editing = null; ctx.op("language", { language: p.language.value }); });
      p.languageBox = el("label", { class: "review-pick review-language", hidden: true },
        [el("span", { class: "review-model-label", text: t("review.language.label") }), p.language]);
      // True while the language picker is on offer; the Filter section opens and shows with it (drawScope).
      p.languageOn = false;
      p.generator = el("div", { class: "review-notice review-generator", role: "status", hidden: true });
      p.loading = el("div", { class: "review-loading", role: "status", hidden: true });
      // Fix: the sentence told the reader to press Refresh at the top; the Try Again button beside it does that itself.
      p.stricterUnknown = el("p", { class: "kit-muted review-stricter-unknown", hidden: true }, [
        el("span", { text: t("review.stricter.unknown") }),
        kit.button({ label: t("kit.failure.retry"), icon: "refresh", kind: "secondary", onClick: function () { ctx.send({ type: "refresh" }); } })]);
      buildRestore();
      buildPast();
      // Density limit: the sections that used to be five folds are plain titled parts of ONE closed
      // "More tools" fold, so the default state shows a single header for all of them.
      p.approval = el("div", { class: "review-approval", hidden: true });
      p.notice = el("div", { class: "review-notice", role: "status", hidden: true });
      // The shared Undo of the newest write (Save Text, Import Corrections; plan 6b and 9.8), kept as one node
      // and moved into the card of that write like the notice.
      p.undo = el("div", { class: "review-undo", hidden: true });
      p.confirm = el("div", { class: "review-confirm" });
      placeConfirm = kit.confirmPlacer(function () { return p.holder; }, function () { return p.confirm; }, null);
      // The action bar's, the more-actions section's, the backup section's and the approval line's slots:
      // each holds the run bar, question and notice of the buttons beside it.
      p.actionsSlot = kit.runSlot("actions");
      p.moreSlot = kit.runSlot("more");
      p.restoreSlot = kit.runSlot("restore");
      p.approvalSlot = kit.runSlot("approval");
      p.body = el("div", { class: "review-body", hidden: true });
      // Density limit: the seven group chips and their "Show Empty Groups" toggle were up to eight controls.
      // One picker lists every group with its count (the empty ones too, so nothing waits behind a toggle);
      // the group on screen is the selected option, so it can never go missing from view.
      p.groupSelect = el("select", { class: "review-pick-select review-group-select", "aria-label": t("review.chips.label") });
      kit.listen(p.groupSelect, "change", "review build: p.groupSelect change", function () {
        chip = p.groupSelect.value;
        remember();
        editing = null;
        drawList(true);
        drawActions();
      });
      // What the group on screen holds, as an (i) tip: a plain-text tooltip that a keyboard user can reach
      // too (it takes the focus and names itself for a screen reader). It replaced a line of text under the
      // chips, so the sentence is not lost, only tucked behind the icon.
      p.groupTip = el("span", { class: "review-info-tip review-chip-hint", tabindex: "0", role: "img" }, kit.icon("info"));
      p.chipRow = el("div", { class: "review-chip-row" }, [
        el("label", { class: "review-pick review-group" }, [el("span", { class: "review-model-label", text: t("review.chips.label") }), p.groupSelect]),
        p.groupTip]);
      // The model a redo uses, read-only (UI plan 4.8, item 16): the one model setting of Setup > Engine, with
      // Change Model beside it. Fix: Review had its own picker, a second place to choose the model.
      p.modelBox = el("p", { class: "review-model", hidden: true });
      p.modelName = el("span", { class: "review-model-name" });
      kit.append(p.modelBox, [el("span", { class: "review-model-label", text: t("review.model.label") }), p.modelName,
        kit.button({ label: t("review.model.change"), kind: "secondary", busyOnClick: false, onClick: function () {
          ctx.send({ type: "command", command: "saropaTranslate.openScreen", args: "engines" }); } })]);
      // Made by / Found in: narrow a redo to the texts one old model made, or found in one place.
      p.oldSelect = el("select", { class: "review-model-select review-old-select" });
      kit.listen(p.oldSelect, "change", "review build: p.oldSelect change", function () { oldModel = p.oldSelect.value; });
      p.sourceSelect = el("select", { class: "review-model-select review-source-select" });
      kit.listen(p.sourceSelect, "change", "review build: p.sourceSelect change", function () { source = p.sourceSelect.value; });
      p.narrowBox = el("div", { class: "review-narrow-row", hidden: true }, [
        el("label", { class: "review-model" }, [el("span", { class: "review-model-label", text: t("review.narrow.made_by") }), p.oldSelect]),
        el("label", { class: "review-model" }, [el("span", { class: "review-model-label", text: t("review.narrow.found_in") }), p.sourceSelect])]);
      // Fix: the model and the two redo filters sat inside "Narrow the list", although none of them narrows the
      // list: they only change what the Redo button does. They have their own titled section now.
      p.redoSection = toolSection("review-redo", t("review.redo_options.title"), [
        el("p", { class: "kit-muted", text: t("review.redo_options.hint") }), p.modelBox, p.narrowBox]);
      p.redoSection.node.hidden = true;
      buildNarrow();
      p.primary = kit.primary("", function () { primaryClick(); });
      // The headline's own row for the primary button, and the slot its run bar and question appear in,
      // so a redo asked from the headline answers in the headline (anchor "head", review.ts).
      p.headActions = el("div", { class: "kit-actions review-head-actions", hidden: true });
      p.headSlot = kit.runSlot("head");
      // UI plan 4.6 table ("steps by group when groups differ in their fix"): an ordered list in the headline,
      // one step per waiting group, shown only when two or more groups wait. Made once and kept, like the
      // primary, so a redraw does not move it and drop the keyboard focus of a step's Show link.
      p.steps = el("ol", { class: "review-steps", "aria-label": t("review.steps.label") });
      // Density limit: the list lived in the headline and repeated the group counts the picker now shows.
      // It keeps every word, as the first section of "More tools" (shown only when two or more groups wait).
      p.stepsSection = toolSection("review-steps-section", t("review.steps.label"), [p.steps]);
      p.stepsSection.node.hidden = true;
      // One Show link per group, kept for the whole mount: a list that is rewritten moves the same button, so
      // the focus can go back to it and the host does not see the focused control vanish.
      p.stepLinks = {};
      p.bulk = el("div", { class: "review-bulk", role: "group", "aria-label": t("review.bulk.label") });
      // The primary sits here only for Approved and Locked, which are not a to-do (drawActions).
      p.actions = el("div", { class: "kit-actions review-actions" }, [p.primary, p.bulk]);
      p.emptyText = el("p");
      p.emptyLink = kit.button({ label: "", kind: "secondary", busyOnClick: false, onClick: function () {
        const next = state && state.defaultChip;
        if (next) {
          chip = next;
          remember();
          drawList(true);
          drawActions();
        }
      } });
      p.empty = el("div", { class: "kit-empty", role: "status" }, [p.emptyText, p.emptyLink]);
      // Plan 5.3: every language group starts closed; its summary row shows the count and its own fix, so
      // nothing needs opening to act. The user's open or closed choice is remembered per group (foldId).
      p.list = kit.groupedList({ label: t("review.list.label"), selectable: true, closed: true, groups: [], empty: p.empty,
        foldId: "review", onSelect: function () { drawActions(); } });
      p.more = el("div", { class: "review-more" });
      // Every project: the whole group at once, for the changes that are not the primary button.
      p.allEnglish = kit.button({ label: "", kind: "secondary", busyOnClick: false, icon: "discard", onClick: function () { act("useEnglish", [], { from: "more" }); } });
      p.allApprove = kit.button({ label: "", kind: "secondary", busyOnClick: false, icon: "check", onClick: function () { act("approve", [], { from: "more" }); } });
      p.mark = kit.button({ label: "", kind: "secondary", busyOnClick: false, icon: "history", onClick: function () { ctx.op("markChanged", null); } });
      p.importBtn = kit.button({ label: t("review.more.import"), kind: "secondary", busyOnClick: false, icon: "cloud-download",
        onClick: function () { ctx.op("import", null); } });
      p.exportBtn = kit.button({ label: t("review.more.export"), kind: "secondary", busyOnClick: false, icon: "export",
        onClick: function () { act("export"); } });
      kit.append(p.more, [p.mark, p.allApprove, p.allEnglish, p.importBtn, p.exportBtn]);
      // What the two file buttons do, since "Import" and "Export" alone do not say what goes where.
      p.moreHint = el("p", { class: "kit-muted", text: t("review.more.hint") });
      // The rarer actions (mark, approve all, import, export) are one titled part of "More tools".
      p.actionsSection = toolSection("review-actions-section", t("review.more.title"), [p.moreHint, p.more, p.moreSlot]);
      // The one closed fold that holds every rarely used part. Its header lists what is inside and shows
      // the worst mark of anything inside (drawTools), so a closed fold never hides a failure.
      p.moreFold = kit.fold({ id: "review.tools", title: t("review.tools.title"), class: "review-tools",
        // Starts at 0 tools; drawTools sets the real number before the fold is shown.
        count: 0, countLabel: kit.tp("review.tools.count", 0), children: [
        // The filters first: they narrow the list right above. An active filter opens this fold (drawNarrow).
        p.narrow.node, p.stepsSection.node, p.redoSection.node, p.actionsSection.node, p.restore, p.past],
        onToggle: function (open) {
          // Opening asks again for the two previews that load by themselves (they were folds of their own).
          if (open) { restoreAsked = null; readPreview(true); pastAsked = null; askPast(false); }
        } });
      p.moreFold.node.classList.add("kit-more");
      // Closed, its tools are in the screen's menu (kit.screenMenu). drawTools writes this header itself.
      p.moreFold.node.saropaMore = { id: "review.tools", fold: p.moreFold, ownHeader: true, none: true, asked: null };
      p.moreFold.node.hidden = true;
      // Screen density: 24 languages were 24 rows with a tick box, a toggle and a button each. The list sits in one
      // closed section whose header carries the count; the button above acts on the whole group without opening it.
      p.listFold = kit.fold({ id: "review.list", title: t("review.list.label"), count: 0, class: "review-list-fold", children: [p.list.node] });
      kit.append(p.body, [p.chipRow, p.stricterUnknown, p.actions, p.actionsSlot, p.listFold.node, p.moreFold.node]);
      kit.append(p.holder, [p.top, p.generator, p.notice, p.undo, p.confirm, p.loading, p.body]);
      node.appendChild(p.holder);
    }

    // ---------------------------------------------------------------- restore from backup

    /** The collapsed section; opening it reads the preview of the newest backup by itself. */
    function buildRestore() {
      p.restoreRun = el("select", { class: "review-pick-select review-restore-run" });
      kit.listen(p.restoreRun, "change", "review buildRestore: p.restoreRun change", function () {
        restoreTicked = {};
        ctx.op("restoreOpen", { run: p.restoreRun.value });
      });
      p.restoreStatus = el("div", { class: "review-restore-status", role: "status" });
      p.restoreList = el("ul", { class: "review-restore-list" });
      const personal = el("input", { type: "checkbox", class: "review-restore-protected" });
      kit.listen(personal, "change", "review buildRestore: personal change", function () {
        restoreProtected = Boolean(personal.checked);
        drawRestore();
      });
      p.restoreProtected = personal;
      p.restoreButton = kit.button({ label: "", icon: "history", onClick: function () {
        ctx.op("restoreBackup", { ids: Object.keys(restoreTicked), includeProtected: restoreProtected });
      } });
      // Restore Dropped Singular Wording: drawn only when the tool's preview found something (drawSingular).
      p.singularHint = el("p", { class: "kit-muted" });
      p.singularList = el("ul", { class: "review-restore-list" });
      p.singularStatus = el("div", { class: "review-restore-status", role: "status" });
      p.singularNeeds = el("div", { class: "review-restore-status", role: "status" });
      p.singularButton = kit.button({ label: t("review.singular.button"), icon: "history", onClick: function () {
        ctx.op("restoreSingular", null);
      } });
      p.singular = el("div", { class: "review-singular", hidden: true }, [
        el("p", { class: "review-restore-title", text: t("review.singular.title") }),
        p.singularHint, p.singularList, p.singularNeeds, p.singularStatus,
        el("div", { class: "kit-actions" }, [p.singularButton])]);
      // A titled part of "More tools" (opening that fold reads the newest backup's preview by itself).
      // Kept by name: drawRestore changes the sentence and hides the option on a read-only project.
      p.restoreHint = el("p", { class: "kit-muted", text: t("review.restore.hint") });
      p.restoreOption = el("label", { class: "review-restore-option" }, [personal, el("span", { text: t("review.restore.personal") })]);
      p.restoreSection = toolSection("review-restore", t("review.restore.title"), [
        p.restoreHint,
        el("label", { class: "review-pick" }, [el("span", { class: "review-model-label", text: t("review.restore.run") }), p.restoreRun]),
        p.restoreStatus, p.restoreList,
        p.restoreOption,
        el("div", { class: "kit-actions" }, [p.restoreButton]), p.singular, p.restoreSlot]);
      p.restore = p.restoreSection.node;
      p.restore.hidden = true;
    }

    // ---------------------------------------------------------------- earlier redos

    /** The collapsed card of earlier redos; opening it, or changing a filter, reads them by itself. */
    function buildPast() {
      p.pastRun = el("select", { class: "review-pick-select review-past-run" });
      kit.listen(p.pastRun, "change", "review buildPast: p.pastRun change", function () { askPast(true); });
      p.pastDecision = el("select", { class: "review-pick-select review-past-decision" });
      kit.listen(p.pastDecision, "change", "review buildPast: p.pastDecision change", function () { askPast(true); });
      p.pastStatus = el("div", { class: "review-restore-status", role: "status" });
      p.pastList = el("ul", { class: "review-restore-list" });
      p.pastSlot = kit.runSlot("past");
      // A titled part of "More tools" (opening that fold reads the list again, so it is never older than the click).
      p.pastSection = toolSection("review-past", t("review.past.title"), [
        el("p", { class: "kit-muted", text: t("review.past.hint") }),
        el("label", { class: "review-pick" }, [el("span", { class: "review-model-label", text: t("review.past.run") }), p.pastRun]),
        el("label", { class: "review-pick" }, [el("span", { class: "review-model-label", text: t("review.past.decision") }), p.pastDecision]),
        p.pastStatus, p.pastList, p.pastSlot]);
      p.past = p.pastSection.node;
      p.past.hidden = true;
    }

    /** Ask for the earlier redos with the filters as they stand; `changed` is true when a filter was touched. */
    function askPast(changed) {
      const key = JSON.stringify([p.pastRun.value, p.pastDecision.value]);
      if (!changed && pastAsked === key) { return; }
      pastAsked = key;
      ctx.op("pastOpen", { run: p.pastRun.value, decision: p.pastDecision.value });
    }

    /** Open Log beside a failed read, so the reason can be seen in full. */
    function logButton(ref) {
      return kit.button({ copyPath: true, label: t("review.notice.log"), kind: "secondary", icon: "go-to-file", busyOnClick: false,
        onClick: function () { ctx.openRef(ref); } });
    }

    /** The earlier redos with their filters, drawn from the view model. */
    function drawPast() {
      const r = state && state.status === "ready" ? state.past : null;
      p.past.hidden = !r;
      if (!r) { pastMark = null; return; }
      p.pastRun.replaceChildren(el("option", { value: "", text: t("review.past.every_run") }));
      r.runs.forEach(function (run) {
        p.pastRun.appendChild(el("option", { value: run.run, text: run.at ? when(run.at) : run.run }));
      });
      p.pastRun.value = r.run;
      p.pastDecision.replaceChildren(el("option", { value: "", text: t("review.past.any") }));
      ["pending", "kept", "restored"].forEach(function (id) {
        p.pastDecision.appendChild(el("option", { value: id, text: t("review.past.decision." + id) }));
      });
      p.pastDecision.value = r.decision;
      p.pastStatus.replaceChildren();
      const say = function (level, text) {
        kit.append(p.pastStatus, [kit.status({ level: level }).node, el("span", { text: text })]);
      };
      if (r.loading) { say("checking", t("review.past.loading")); }
      else if (r.error) {
        say("problem", r.error);
        // Style guide 7.11: a red read failure carries the act that clears it. `true` forces the read
        // even though the filters are unchanged (askPast skips a repeat of the same question otherwise).
        // Fix (UX redesign 5.2): gray, not the blue "action" kind; the tab keeps one blue button.
        p.pastStatus.appendChild(kit.button({ label: t("review.past.retry"), kind: "secondary", icon: "refresh", busyOnClick: false, onClick: function () { askPast(true); } }));
        if (r.logRef) { p.pastStatus.appendChild(logButton(r.logRef)); }
      }
      // An empty answer is a plain fact, not a green success.
      else if (r.entries && !r.entries.length) { say("neutral", t("review.past.empty")); }
      p.pastList.replaceChildren();
      (r.entries || []).forEach(function (e) {
        const where = t("review.restore.where", { language: languageName(e.locale), key: e.key });
        p.pastList.appendChild(el("li", { class: "review-restore-item" }, [
          el("div", { class: "review-restore-text" }, [
            el("p", { class: "review-id", text: where }),
            el("p", { class: "review-value" }, [el("span", { class: "review-tag", text: t("review.past.was") }),
              el("span", { class: "review-text", dir: "auto", text: e.oldValue })]),
            el("p", { class: "review-value" }, [el("span", { class: "review-tag", text: t("review.past.became") }),
              el("span", { class: "review-text", dir: "auto", text: e.newValue })])]),
          // "Not decided" is a fact about a past redo: no control in this card decides it (the texts are
          // decided from the "Redone, not accepted" group above), so it is gray info, not a yellow warning.
          kit.status({ level: e.decision === "pending" ? "neutral" : "ok", word: t("review.past.decision." + e.decision) }).node]));
      });
      // The section's title carries the count; the mark goes on the "More tools" header (drawTools).
      p.pastSection.count(r.entries ? r.entries.length : null);
      pastMark = r.error ? "problem" : null;
    }

    /**
     * Read the newest backup's preview by itself while the section is open: after a click, and also
     * when the section comes back already open (the user left it that way). Asked once per backup.
     * `retry` is true for the user's own opening: a preview that failed (for example refused because
     * another run was under way) is then asked for again; a redraw never retries by itself.
     */
    function readPreview(retry) {
      const r = state && state.restore;
      if (p.moreFold.isOpen() && r && !r.items && !r.loading && (retry || !r.error) && restoreAsked !== r.run) {
        restoreAsked = r.run;
        ctx.op("restoreOpen", { run: r.run });
      }
    }

    /** A backup's time in the reader's own 12-hour clock. */
    function when(iso) {
      const date = new Date(iso);
      if (isNaN(date.getTime())) {
        return iso;
      }
      return date.toLocaleString(lang(), { month: "short", day: "numeric", hour: "numeric", minute: "2-digit", hour12: true });
    }

    /** True when restoring would write this text. */
    function restorable(item) {
      return item.status === "ready" || (restoreProtected && item.status === "protected");
    }

    /**
     * One backup text's mark: green when it already matches, else gray. Fix: "Can restore" and "A person's
     * text" were yellow warnings, so an untouched backup looked like something had gone wrong. Putting a text
     * back is a choice, not a problem to clear (style guide 7.11: nothing to fix means no warning).
     */
    function restoreLevel(item) {
      return item.status === "same" ? "ok" : "neutral";
    }

    /** The backup's file names for its menu entry: base names only (full paths filled the picker), two at most. */
    function backupFiles(list) {
      const names = String(list || "").split(", ").map(function (f) { return f.split(/[\\/]/).pop(); });
      return names.length > 2 ? t("review.restore.more_files", { first: names[0], count: kit.number(names.length - 1) }) : names.join(", ");
    }

    /** The backups, the preview of the picked one and the button naming how many texts it puts back. */
    function drawRestore() {
      const r = state && state.status === "ready" ? state.restore : null;
      p.restore.hidden = !r;
      if (!r) {
        restoreMark = null;
        return;
      }
      // The header is marked only when the preview failed or the project refuses the write, so a closed
      // section never hides either.
      p.restoreSection.count(r.runs.length);
      p.restoreHint.textContent = t(readOnly() ? "review.restore.hint_read_only" : "review.restore.hint");
      p.restoreOption.hidden = readOnly();
      // A read-only project's refusal is no warning (7.11): no button can clear it, so the header stays unmarked.
      restoreMark = r.error ? "problem" : r.refused && !readOnly() ? "attention" : null;
      readPreview();
      p.restoreRun.replaceChildren();
      r.runs.forEach(function (run) {
        p.restoreRun.appendChild(el("option", { value: run.run, selected: run.run === r.run,
          text: t("review.restore.option", { when: when(run.savedAt), files: backupFiles(run.files) }) }));
      });
      p.restoreRun.value = r.run;
      p.restoreProtected.checked = restoreProtected;
      p.restoreStatus.replaceChildren();
      const say = function (level, text) {
        kit.append(p.restoreStatus, [kit.status({ level: level }).node, el("span", { text: text })]);
      };
      if (r.loading) {
        say("checking", t("review.restore.loading"));
      } else if (r.error) {
        say("problem", r.error);
        // The red failure carries its fix: read the same backup again (7.11).
        // Fix (UX redesign 5.2): gray, not the blue "action" kind; the tab keeps one blue button.
        p.restoreStatus.appendChild(kit.button({ label: t("review.restore.retry"), kind: "secondary", icon: "refresh", busyOnClick: false, onClick: function () {
          restoreAsked = r.run;
          ctx.op("restoreOpen", { run: r.run });
        } }));
        if (r.logRef) { p.restoreStatus.appendChild(logButton(r.logRef)); }
      } else if (r.items && !r.items.length) {
        say("neutral", t("review.restore.empty"));
      } else if (r.refused && readOnly()) {
        // Fix: a read-only project can never be allowed, so this is a plain fact with no button.
        say("neutral", t("kit.approval.read_only"));
      } else if (r.refused) {
        say("attention", t("review.restore.refused"));
        // Plan 6 (style guide 7.11): the refusal carries its fix in this card, Allow Changes, blue without
        // the tab's primary marker. Where the button cannot show (an allowed switch, an older host), the
        // sentence says where the control is instead.
        const allow = kit.allowButton({ state: "needed", primary: false, switch: state.approvalSwitch || null,
          onSwitch: function (token) { ctx.confirm(token); }, onAllow: function () { ctx.op("approveProject", null); } });
        if (allow) {
          p.restoreStatus.appendChild(allow);
        } else {
          p.restoreStatus.appendChild(el("span", { text: t("review.restore.refused_where") }));
        }
      }
      // The list is made again on each state; the keyboard goes back to the same box afterwards.
      const active = root.document.activeElement;
      const heldId = active && active.dataset ? active.dataset.restore : null;
      p.restoreList.replaceChildren();
      const items = r.items || [];
      const shown = function (value) { return value === null ? t("review.row.none") : value; };
      items.forEach(function (item) {
        const can = restorable(item);
        if (!can) {
          delete restoreTicked[item.id];
        }
        // The box's name carries the language too: one text ID can be listed once per language.
        const where = t("review.restore.where", { language: languageName(item.locale), key: item.key });
        const box = el("input", { type: "checkbox", disabled: !can, "aria-label": where, dataset: { restore: item.id } });
        box.checked = Boolean(restoreTicked[item.id]);
        kit.listen(box, "change", "review drawRestore: box change", function () {
          if (box.checked) { restoreTicked[item.id] = true; } else { delete restoreTicked[item.id]; }
          drawRestoreButton(items, r);
        });
        const level = restoreLevel(item);
        const entry = el("li", { class: "review-restore-item" }, [box,
          el("div", { class: "review-restore-text" }, [
            el("p", { class: "review-id", text: where }),
            el("p", { class: "review-value" }, [el("span", { class: "review-tag", text: t("review.restore.now") }),
              el("span", { class: "review-text", dir: "auto", text: shown(item.current) })]),
            el("p", { class: "review-value" }, [el("span", { class: "review-tag", text: t("review.restore.before") }),
              el("span", { class: "review-text", dir: "auto", text: shown(item.before) })])]),
          kit.status({ level: level, word: t("review.restore.status." + item.status) }).node]);
        // The badge is the row's one status signal; no colored border on top of it.
        p.restoreList.appendChild(entry);
        if (item.id === heldId && can) { box.focus(); }
      });
      drawRestoreButton(items, r);
      drawSingular(r);
    }

    /**
     * The dropped singular wording of the picked backup: the texts the button would write (now and after), the
     * texts a person must write, or why the read failed. Nothing is drawn when the tool found nothing, so the
     * button never shows beside nothing; it is also hidden while the project refuses writes, where the
     * refusal above carries its own Allow Changes fix.
     */
    function drawSingular(r) {
      const sing = r.singular || null;
      p.singular.hidden = !sing;
      if (!sing) { return; }
      p.singularList.replaceChildren();
      p.singularStatus.replaceChildren();
      p.singularNeeds.replaceChildren();
      p.singularHint.hidden = !sing.items.length;
      if (sing.items.length) {
        p.singularHint.textContent = tp("review.singular.hint", sing.items.length);
      }
      const shown = function (value) { return value === null ? t("review.row.none") : value; };
      sing.items.forEach(function (item) {
        const where = t("review.restore.where", { language: languageName(item.locale), key: item.key });
        p.singularList.appendChild(el("li", { class: "review-restore-item" }, [
          el("div", { class: "review-restore-text" }, [
            el("p", { class: "review-id", text: where }),
            el("p", { class: "review-value" }, [el("span", { class: "review-tag", text: t("review.restore.now") }),
              el("span", { class: "review-text", dir: "auto", text: shown(item.current) })]),
            el("p", { class: "review-value" }, [el("span", { class: "review-tag", text: t("review.singular.after") }),
              el("span", { class: "review-text", dir: "auto", text: item.after })])])]));
      });
      if (sing.needs.length) {
        // Neutral information with its action in words: no button can write these texts for a person.
        kit.append(p.singularNeeds, [kit.status({ level: "neutral" }).node,
          el("span", { text: tp("review.singular.needs", sing.needs.length) })]);
        sing.needs.forEach(function (need) {
          const where = t("review.restore.where", { language: languageName(need.locale), key: need.key });
          p.singularList.appendChild(el("li", { class: "review-restore-item" }, [
            el("span", { class: "review-id", text: where }),
            // Fix (style guide 5.2 rules 4 and 5): an opener with its Copy Path twin was two adjacent links, and it opens a
            // file in the editor; it is the default button with go-to-file now (a link opens nothing but a toggle or tab).
            need.file ? kit.button({ copyPath: true, label: need.fileName, icon: "go-to-file", busyOnClick: false,
              onClick: function () { ctx.openRef(need.file); } }) : el("span", { class: "kit-muted", text: need.fileName })]));
        });
      }
      if (sing.error) {
        kit.append(p.singularStatus, [kit.status({ level: "problem" }).node, el("span", { text: sing.error })]);
        // The failure carries its fix: read the same backup again, and the log for the full reason (7.11).
        p.singularStatus.appendChild(kit.button({ label: t("review.restore.retry"), kind: "secondary", icon: "refresh", busyOnClick: false,
          onClick: function () { restoreAsked = r.run; ctx.op("restoreOpen", { run: r.run }); } }));
        if (sing.logRef) { p.singularStatus.appendChild(logButton(sing.logRef)); }
      }
      // Fix (code review): while the project refuses writes the button is hidden, which left this card showing texts
      // it cannot put back with no fix of its own (rule 7.11: no warning state without its fix in the same card). The
      // card now carries the same Allow Changes button, or a sentence saying where the control is.
      // Not on a read-only project: the line above already says it is never changed, and no button could help.
      if (sing.items.length && r.refused && !r.loading && !readOnly()) {
        const allow = kit.allowButton({ state: "needed", primary: false, switch: state.approvalSwitch || null,
          onSwitch: function (token) { ctx.confirm(token); }, onAllow: function () { ctx.op("approveProject", null); } });
        kit.append(p.singularStatus, [kit.status({ level: "attention" }).node,
          el("span", { text: t(allow ? "review.restore.refused" : "review.restore.refused_where") }), allow]);
      }
      // Fix: the button was hidden while any question was open; it stays (a click replaces the open question).
      p.singularButton.hidden = !sing.items.length || Boolean(r.refused) || r.loading;
    }

    /** The restore button: the ticked texts, or every one that can be put back. */
    function drawRestoreButton(items, r) {
      const ticked = Object.keys(restoreTicked).length;
      const n = ticked || items.filter(restorable).length;
      // Refused (changes not allowed) or nothing to write: no button rather than one that fails.
      // Fix: it stayed hidden while any question was open; a click now replaces the open question instead.
      p.restoreButton.hidden = !n || Boolean(r.refused) || r.loading;
      if (n) {
        p.restoreButton.querySelectorAll(".btn-label")[0].textContent = tp("review.restore.button", n);
      }
    }

    // ---------------------------------------------------------------- the top: the seven states

    /**
     * Put nodes in parent, in order, touching the page only when they differ from what it holds. The
     * headline now carries the primary button: replacing it on every state took the keyboard focus off
     * that button after each click.
     */
    function setChildren(parent, nodes) {
      const want = nodes.filter(Boolean);
      const have = Array.prototype.slice.call(parent.children || []);
      const same = have.length === want.length && want.every(function (node, i) { return have[i] === node; });
      if (!same) {
        parent.replaceChildren.apply(parent, want);
      }
    }

    /** Append node to parent unless it is already there (moving it again would drop its focus). */
    function ensureIn(parent, node) {
      if (node.parentNode !== parent) {
        parent.appendChild(node);
      }
    }

    /** The top area for the state: skeleton, not available, failure, or the headline. */
    function drawTop() {
      if (state.status === "not_checked") {
        p.first = kit.firstCheck("list", ctx.frame() && ctx.frame().rechecking);
        p.top.replaceChildren(p.first.node);
        p.headline = null;
        return;
      }
      p.first = null;
      if (state.status === "unavailable") {
        const noFolder = state.prereq === "no_folder";
        p.headline = null;
        p.top.replaceChildren(kit.unavailable({
          title: t("review.unavailable.title"),
          why: t(noFolder ? "review.unavailable.no_folder" : "review.unavailable.prereq"),
          action: { label: t(noFolder ? "review.unavailable.open_folder" : "review.unavailable.open_overview"),
            // W9: the missing prerequisite's card and fix are on the Translate home (Overview's place).
            onClick: function () { if (noFolder) { ctx.command("vscode.openFolder"); } else { ctx.command("saropaTranslate.openScreen", "translate"); } } }
        }));
        return;
      }
      const nodes = [];
      if (state.failure) {
        // The card only says what to do: the "Last good check" line under it already says the list is old.
        nodes.push(kit.failure(Object.assign(kit.causeProps(state.failure, ctx, { line: state.failure.line,
          fix: t("review.failed.fix") }), { log: state.failure.log,
          // The check can be run again from the card itself, not only from the header's refresh icon.
          retry: { label: t("kit.failure.retry"), onClick: function () { ctx.send({ type: "refresh" }); } },
          onOpenLog: state.failure.logRef ? function () { ctx.openRef(state.failure.logRef); } : null })));
      }
      if (state.status !== "ready") {
        p.headline = null;
        setChildren(p.top, nodes);
        return;
      }
      if (state.lastGood) {
        nodes.push(el("p", { class: "kit-last-good-label review-last-good" },
          kit.relTime(state.checkedAt, "kit.state.last_good")));
      }
      const heldBack = (state.chips.find(function (c) { return c.id === "held_back"; }) || {}).count || 0;
      // Fix: review is optional, so waiting or held texts are never a warning or a problem here (style guide 3.5):
      // the headline is plain. Only an empty list is marked done.
      const tone = state.lastGood || state.total ? "info" : "ok";
      // Plan 5.7: held-back texts are the critical fact, so the headline says how many a check stopped,
      // once, in plain words; the chips and groups below stay uncolored.
      const spec = state.total
        ? { tone: tone, title: tp("review.head.waiting", state.total),
          // "Redo them, or edit them yourself" is not offered where the tool would refuse both.
          detail: heldBack ? t(readOnly() ? "review.head.held_back_read_only" : "review.head.held_back",
            { count: kit.number(heldBack) }) : null }
        : { tone: tone, title: t("review.head.nothing"), detail: t("review.head.nothing_detail") };
      // The same headline is kept while it says the same, so the primary button inside it keeps its focus.
      const key = JSON.stringify(spec);
      if (!p.headline || p.headKey !== key) {
        p.headline = kit.headline(spec);
        p.headKey = key;
      }
      // Plan 4.5: the tab-wide Redo sits in the headline with its run bar and question, not in a row of
      // its own above the list.
      ensureIn(p.headline, p.headActions);
      ensureIn(p.headline, p.headSlot);
      nodes.push(p.headline);
      // Texts a check stopped are also Problems rows: their rule fixes and history live there, so this only links.
      if (state.total) {
        nodes.push(kit.tuck(kit.button({ label: t("review.link.problems"), kind: "link", icon: "arrow-right", busyOnClick: false,
          onClick: function () { ctx.command("saropaTranslate.openScreen", "problems"); } })));
      }
      setChildren(p.top, nodes);
    }

    /**
     * The approval line (plan 7.8): Allow Changes while writes to this project are not approved. Every
     * Review action writes, so a not-approved project blocks the whole action bar and the line stays in
     * the headline beside it. Once allowed there is no line (plan 5.1, item 4): Disallow Changes moved
     * to Setup > Settings > This project. One click (owner ruling).
     */
    function drawApproval() {
      const sw = state.approvalSwitch || null;
      const allowed = Boolean(sw && sw.allowed);
      // Over every project the command itself leaves unapproved projects alone and says so. An allowed
      // project blocks nothing, so it shows nothing (fix: the green line with a blue Disallow Changes
      // used to sit in the headline above every real action).
      const show = state.status === "ready" && state.approved === false && !allowed && !every();
      p.approval.hidden = !show;
      if (!show) {
        return;
      }
      // Fix (owner report): a read-only project drew the "not allowed yet" line with Allow Changes. It has no
      // token, so every click answered "the screen was out of date". It says the fact and offers no button.
      if (readOnly()) {
        p.approval.replaceChildren(kit.approvalLine({ state: "read_only" }), p.approvalSlot);
        ensureIn(p.headline, p.approval);
        return;
      }
      // Until writes are allowed every change is refused, so its button is the tab's one primary action.
      // The switch's click sends its one-click token as a confirm.
      p.approval.replaceChildren(kit.approvalLine({ state: allowed ? "ok" : "needed", text: t("review.approval.text"),
        primary: true, switch: sw, onSwitch: function (token) { ctx.confirm(token); },
        onAllow: function () { ctx.op("approveProject", null); } }), p.approvalSlot);
      // Inside the headline card, so the approval does not add a fourth card above the fold. Appended only
      // once per headline: the headline is kept over redraws now, and moving the line would drop its focus.
      ensureIn(p.headline, p.approval);
    }

    /**
     * Narrow the list (levels --since, --check, --has-finding, --source-changed): one closed part above the
     * chips. Each choice is sent at once; the lists are read again under it.
     */
    function buildNarrow() {
      const send = function (field, value) { ctx.op("narrow", { field: field, value: value }); };
      const tick = function (field, label) {
        const box = el("input", { type: "checkbox" });
        kit.listen(box, "change", "review buildNarrow: box change", function () { send(field, box.checked); });
        return { box: box, node: el("label", { class: "review-narrow-tick" }, [box, el("span", { text: label })]) };
      };
      p.nFinding = tick("hasFinding", t("review.narrow.has_finding"));
      p.nChanged = tick("sourceChanged", t("review.narrow.source_changed"));
      p.nSince = el("input", { type: "text", inputmode: "numeric", class: "review-narrow-since", "aria-label": t("review.narrow.since") });
      kit.listen(p.nSince, "change", "review buildNarrow: p.nSince change", function () { send("since", p.nSince.value); });
      p.nCheck = el("select", { class: "review-narrow-select", "aria-label": t("review.narrow.check") });
      kit.listen(p.nCheck, "change", "review buildNarrow: p.nCheck change", function () { send("check", p.nCheck.value); });
      p.nClear = kit.button({ label: t("review.narrow.clear"), kind: "secondary", icon: "clear-all", busyOnClick: false, onClick: function () { send("clear", true); } });
      // Each row of filters is captioned with the groups it acts on. Fix: one sentence ("Approved and locked
      // texts follow the first two. The newer-check group follows the last two.") made the reader count
      // controls to understand it.
      const filters = el("div", { class: "review-narrow-filters" }, [
        el("p", { class: "kit-muted", text: t("review.narrow.accepted_caption") }),
        el("div", { class: "review-narrow-row" }, [p.nFinding.node, p.nChanged.node]),
        el("p", { class: "kit-muted", text: t("review.narrow.stricter_caption") }),
        el("div", { class: "review-narrow-row" }, [
          el("label", { class: "review-narrow-tick" }, [el("span", { text: t("review.narrow.since") }), p.nSince]),
          el("label", { class: "review-narrow-tick" }, [el("span", { text: t("review.narrow.check") }), p.nCheck])]),
        p.nClear]);
      p.narrowFilters = filters;
      // Density limit: "Filter the list" also holds the Projects picker (every project, shown to everyone) and the
      // Language picker (a filter too), so the default state shows one header instead of pickers and a fold. The note says what is inside while it is closed.
      p.narrow = kit.fold({ id: "review.narrow", title: t("review.narrow.title"), note: t("review.narrow.note"), class: "review-narrow",
        // A filter group has nothing to count as items: its pill is how many filters narrow the list (drawNarrow).
        fact: t("review.narrow.filters_none"),
        children: [p.scopeBox, p.languageBox, filters] });
      p.narrow.node.hidden = true;
    }

    /** A check's name for the picker: what it looks for, then its ID so two checks of one kind stay apart. */
    function checkLabel(id) {
      const preview = root.SaropaPluralPreview;
      const key = preview ? preview.problemKey({ check_id: id }) : null;
      // Only a check with its own plain line is named; the two catch-all lines would say nothing.
      return key && key.indexOf("pluralPreview.problem.other_") !== 0 && i18n.has(key)
        ? t("review.narrow.check.named", { problem: t(key), id: id }) : id;
    }

    /** Show the choices made; hidden for every project (it lists by level only). */
    function drawNarrow() {
      const n = state.narrow;
      const narrowOn = Boolean(state.status === "ready" && n && state.scope !== "every");
      // The fold shows while the filters, the Language picker or the Projects picker is on offer; the Projects
      // picker must stay reachable in the every-project view, where the filters themselves are hidden.
      p.narrow.node.hidden = !narrowOn && !p.languageOn && p.scopeBox.hidden;
      // Fix (code review): the part moves only when the language or the filters change, never on a progress refresh,
      // so what the person opened or closed in it stays.
      const narrowKey = JSON.stringify([state.language || "", Boolean(n && n.on), state.scope === "every"]);
      const changed = p.narrowKey !== narrowKey;
      p.narrowKey = narrowKey;
      // An active filter stands right above the list: its header says how many filters narrow it, and opens them. With
      // none the filters wait in "More tools". Moved only when that changes, so focus is kept.
      const active = Boolean(state.language || state.scope === "every" || (n && n.on));
      if (changed) {
        if (active) { p.body.insertBefore(p.narrow.node, p.listFold.node); } else { p.moreFold.body.insertBefore(p.narrow.node, p.stepsSection.node); }
      }
      // Without filters (every project) the filter rows are hidden and only the picker remains.
      p.narrowFilters.hidden = !narrowOn;
      // The header's pill names how many filters narrow the list now, so a closed fold never hides an active one.
      // The chosen language and the every-project view count too (they narrow the list as the checks do).
      const activeFilters = [state.language, state.scope === "every", narrowOn && n.hasFinding, narrowOn && n.sourceChanged,
        narrowOn && n.since, narrowOn && n.check].filter(Boolean).length;
      p.narrow.update({ fact: activeFilters ? kit.tp("review.narrow.filters", activeFilters) : t("review.narrow.filters_none") });
      if (!narrowOn) { return; }
      p.nFinding.box.checked = Boolean(n.hasFinding);
      p.nChanged.box.checked = Boolean(n.sourceChanged);
      // A box being typed in keeps its text; the change event sends it.
      if (root.document.activeElement !== p.nSince) { p.nSince.value = n.since; }
      p.nCheck.replaceChildren.apply(p.nCheck, [el("option", { value: "", text: t("review.narrow.check.any") })].concat(
        n.checks.map(function (id) { return el("option", { value: id, text: checkLabel(id) }); })));
      p.nCheck.value = n.check;
      p.nClear.hidden = !n.on;
    }

    /** The picker, the old generator warning and the spinner while every project is read. */
    function drawScope() {
      const ready = state.status === "ready";
      // The picker is on offer to everyone once the tab is ready (gap 18); it sits inside the Filter fold.
      p.scopeBox.hidden = !ready || !state.scopePicker;
      p.scope.value = state.scope || "this";
      drawLanguage(ready);
      drawNarrow();
      const files = ready ? state.oldGenerator : null;
      p.generator.hidden = !files;
      p.generator.replaceChildren();
      if (files) {
        // Developer information, not a warning: a plain muted line. Each file it names opens on click
        // (fix: the paths were plain text, so the reader had to go and find them).
        const refs = state.oldGeneratorRefs || [];
        kit.append(p.generator, [el("span", { class: "review-notice-text kit-muted", text: t("review.generator") })].concat(
          files.map(function (file, i) {
            // Fix (style guide 5.2 rules 4 and 5): several file openers (each with a Copy Path twin) side by side were adjacent
            // links; each is the default button with go-to-file now.
            return refs[i] ? kit.button({ copyPath: true, label: file, icon: "go-to-file", busyOnClick: false,
              onClick: function () { ctx.openRef(refs[i]); } })
              : el("code", { class: "kit-path", text: file });
          })));
      }
      p.loading.hidden = !(ready && state.everyLoading);
      p.loading.replaceChildren();
      if (!p.loading.hidden) {
        kit.append(p.loading, [kit.status({ level: "checking" }).node, el("span", { text: t("review.scope.loading") })]);
      }
    }

    /**
     * The Language picker: "Every language" and each language that has texts listed, by its name. Shown only
     * when there is a choice (two or more languages), or while one is chosen so it can be put back.
     */
    function drawLanguage(ready) {
      const codes = state.languages || [];
      const chosen = state.language || "";
      p.languageBox.hidden = !ready || Boolean(state.everyLoading) || !(codes.length > 1 || chosen);
      // The Filter section reads this to decide whether it has anything to show (drawNarrow).
      p.languageOn = !p.languageBox.hidden;
      if (p.languageBox.hidden) { return; }
      // Rebuilt only when the offer changes: rebuilding the options under an open or focused picker would close
      // it or drop its focus on every new state.
      const key = JSON.stringify([codes, lang()]);
      if (p.languageKey !== key) {
        p.languageKey = key;
        p.language.replaceChildren.apply(p.language, [el("option", { value: "", text: t("review.language.every") })].concat(
          codes.slice().sort(function (a, b) { return languageName(a).localeCompare(languageName(b), lang()); })
            .map(function (code) { return el("option", { value: code, text: languageName(code) }); })));
      }
      p.language.value = chosen;
    }

    /** A line that is not a run: a refused start, a saved export, nothing to do. */
    function drawNotice() {
      const n = state.notice;
      p.notice.hidden = !n;
      p.notice.replaceChildren();
      if (!n) {
        return;
      }
      kit.statusFrame(p.notice, n.tone);
      kit.append(p.notice, [kit.status({ level: n.tone }).node, el("span", { class: "review-notice-text", text: n.text }),
        // The button that clears the line (UX redesign W6: Show It opens the model run a Redo waits for).
        n.fix ? kit.fixButton(n.fix, ctx) : null,
        n.ref ? kit.button({ copyPath: true, label: n.refLabel || t("review.notice.open"), kind: "secondary", busyOnClick: false, icon: "go-to-file",
          onClick: function () { ctx.openRef(n.ref); } }) : null,
        kit.iconButton("close", t("review.notice.dismiss"), function () { ctx.op("dismissNotice", null); })]);
    }

    /** The Undo line of the newest write (kit.undoLine), or nothing when there is none. */
    function drawUndo() {
      const view = state.undo || null;
      p.undo.replaceChildren();
      const line = view ? kit.undoLine(view.line, ctx) : null;
      p.undo.hidden = !line;
      if (line) { p.undo.appendChild(line); }
    }

    /**
     * Move the Undo line into the card of its write (state.undo.anchor). A card not drawn now (a row in
     * another group) falls back to the action bar's slot, then to under the headline, so Undo stays reachable.
     */
    function placeUndo() {
      const anchor = state.undo ? state.undo.anchor : null;
      const slots = Array.prototype.slice.call(p.holder.querySelectorAll(".run-slot"));
      const find = function (name) { return slots.filter(function (node) { return node.dataset.anchor === name; })[0] || null; };
      const slot = anchor ? find(anchor) || find("actions") : null;
      if (slot) {
        if (p.undo.parentNode !== slot) { slot.appendChild(p.undo); }
      } else if (p.undo.parentNode !== p.holder) {
        p.holder.insertBefore(p.undo, p.confirm);
      }
    }

    /**
     * The inline confirmation bar, inside the card of the button that asked (a row, the action bar, the
     * more-actions or backup section); the box under the headline is the fallback. Made again only when
     * the question changes or its slot was replaced, so focus stays on its button.
     */
    function drawConfirm() {
      placeConfirm(ctx, state.confirm || null);
    }

    /**
     * Move the notice line into the card of the action that made it (state.notice.anchor), or back under
     * the headline. The notice is one kept node, so moving it costs nothing.
     */
    function placeNotice() {
      const anchor = state.notice && state.notice.anchor ? state.notice.anchor : null;
      const slots = Array.prototype.slice.call(p.holder.querySelectorAll(".run-slot"));
      const find = function (name) { return slots.filter(function (node) { return node.dataset.anchor === name; })[0] || null; };
      // A group that left the list (all its texts decided) hands its line to the slot above the list.
      const slot = anchor ? find(anchor) || (anchor.indexOf("group:") === 0 ? find("actions") : null) : null;
      if (slot) {
        if (p.notice.parentNode !== slot) { slot.appendChild(p.notice); }
      } else if (p.notice.parentNode !== p.holder) {
        p.holder.insertBefore(p.notice, p.confirm);
      }
    }

    // ---------------------------------------------------------------- chips, actions, list

    /**
     * The group picker: every group with its count, the one on screen selected. Plan 4.5 and 5.7: a group is
     * a filter, not a status, so it has no color. Density limit: this replaced seven chips and a "Show Empty
     * Groups" toggle; empty groups are listed too (with 0) so nothing waits behind a toggle, and the group
     * on screen is always an option, so it can never go missing.
     */
    function drawChips() {
      p.groupSelect.replaceChildren.apply(p.groupSelect, state.chips.map(function (c) {
        return el("option", { value: c.id, text: t("review.group.option", { name: t("review.chip." + c.id), count: kit.number(c.count) }) });
      }));
      p.groupSelect.value = chip;
    }

    /** What the primary button does for the chip on screen, or null when it has no rows. */
    function primarySpec() {
      const n = coverCount();
      if (!n) {
        return null;
      }
      if (REDO_CHIPS.indexOf(chip) >= 0) {
        // Over every project a redo only marks: no model runs from that view.
        return state.translation && !every()
          ? { label: tp("review.primary.redo", n), op: "redo" }
          : { label: tp("review.primary.queue", n), op: "redo" };
      }
      if (chip === "redone") { return { label: tp("review.primary.keep_new", n), op: "keepNew" }; }
      if (chip === "approved") { return { label: tp("review.primary.lock", n), op: "lock" }; }
      return { label: tp("review.primary.unlock", n), op: "unlock" };
    }

    /** What a redo sends besides the texts: the model and the two filters (checked again by the extension). */
    function redoExtra() {
      return { model: model, oldModel: oldModel, source: source };
    }

    /** True when the primary button sits in the headline: the chip on screen is a group that waits. */
    function primaryInHead() {
      return ACTION_CHIPS.indexOf(chip) >= 0;
    }

    /** The primary click: the op of the chip, with the model for a redo. */
    function primaryClick() {
      const spec = primarySpec();
      if (!spec) {
        return;
      }
      // Remembered so the focus can come back here after the question this click asks for.
      askedByPrimary = true;
      // From the headline the run bar and question answer in the headline's slot (anchor "head").
      const from = primaryInHead() ? { from: "head" } : null;
      act(spec.op, null, Object.assign({}, from, spec.op === "redo" ? redoExtra() : null));
    }

    /** The model line: the default model of the one setting, read-only, with Change Model (UI plan 4.8). */
    function drawModels() {
      // Only a redo loads a model, so the line shows only where the primary button redoes.
      const show = !every() && state.translation && state.approved !== false && REDO_CHIPS.indexOf(chip) >= 0 && coverCount() > 0;
      p.modelBox.hidden = !show;
      const m = state.models || { choices: [], defaultTag: null };
      const def = m.choices.filter(function (c) { return c.tag && c.tag === m.defaultTag; })[0];
      // Named with its size when the engine reports it; a default the engine does not list shows its tag.
      p.modelName.textContent = def ? (def.sizeText ? t("review.model.option", { name: modelName(def), size: def.sizeText }) : modelName(def))
        : m.defaultTag || t("review.model.default_unknown");
      // Nothing to choose here: a redo always uses the one model setting, so no model is sent.
      model = null;
      drawRedoFilters(show);
      // The section exists only where the primary button redoes.
      p.redoSection.node.hidden = !show;
    }

    /**
     * The "Made by" and "Found in" filters; shown where the model picker is, with "Any" first.
     * Fix: this was a second function named drawNarrow, which replaced the list filters' drawNarrow, so
     * "Narrow the list" was never drawn and stayed hidden. It has its own name now.
     */
    function drawRedoFilters(show) {
      p.narrowBox.hidden = !show;
      const makers = state.oldModels || [];
      // A maker that left the list is no longer chosen.
      if (!makers.some(function (m) { return m.tag === oldModel; })) { oldModel = ""; }
      p.oldSelect.replaceChildren(el("option", { value: "", text: t("review.narrow.any") }));
      makers.forEach(function (m) { p.oldSelect.appendChild(el("option", { value: m.tag, text: modelName(m) })); });
      p.oldSelect.value = oldModel;
      p.sourceSelect.replaceChildren(el("option", { value: "", text: t("review.narrow.anywhere") }));
      ["hub", "old_cache", "none"].forEach(function (id) {
        p.sourceSelect.appendChild(el("option", { value: id, text: t("review.narrow.source." + id) }));
      });
      p.sourceSelect.value = source;
      // With only one maker listed there is nothing to choose between.
      p.oldSelect.parentNode.hidden = makers.length < 2;
    }

    /** The primary button, the bulk buttons for ticked rows, and the links below the list. */
    function drawActions() {
      const spec = primarySpec();
      // Fix: the primary was hidden while a question was open. It stays (a button never vanishes because another
      // prompt is open); its click asks its own question, which replaces the open one.
      // The approval button takes over while writes are not allowed.
      // Keep New is the exception on a read-only project: it writes only the tool's journal, which the tool accepts there.
      p.primary.hidden = !spec || (state.approved === false && !every() && !(readOnly() && spec.op === "keepNew"));
      // With nothing waiting, locking or unlocking is optional: the button must not look like a to-do.
      p.primary.classList.toggle("btn-primary", Boolean(state.total));
      p.primary.classList.toggle("btn-secondary", !state.total);
      // Plan 4.5: for a group that waits, the primary moves up into the headline beside the count it
      // clears. Approved and Locked are looking back, not a to-do, so their button stays above the list.
      const inHead = primaryInHead();
      if (inHead) {
        ensureIn(p.headActions, p.primary);
      } else if (p.primary.parentNode !== p.actions) {
        p.actions.insertBefore(p.primary, p.bulk);
      }
      p.headActions.hidden = !inHead || p.primary.hidden;
      // What the group holds, now an (i) tip beside the picker (title for the mouse, aria-label for a reader).
      // It repeats nothing on screen, since the tip is hidden until asked for, so the headline-repeat fix that
      // hid this line on Held back is no longer needed.
      // Fix: on a read-only project the sentence named Redo, Lock and putting old text back, none of which is drawn there.
      const hint = t((readOnly() ? "review.hint_read_only." : "review.hint.") + chip);
      p.groupTip.setAttribute("title", hint);
      p.groupTip.setAttribute("aria-label", hint);
      p.stricterUnknown.hidden = !(chip === "stricter" && state.stricterUnknown);
      if (spec) {
        p.primary.querySelectorAll(".btn-label")[0].textContent = spec.label;
      }
      drawModels();
      const n = picked().length;
      p.bulk.replaceChildren();
      if (n) {
        const add = function (key, op, show) {
          if (show) {
            p.bulk.appendChild(kit.button({ label: tp(key, n), onClick: function () { act(op); } }));
          }
        };
        add("review.bulk.keep", "keep", !every() && REDO_CHIPS.indexOf(chip) >= 0);
        add("review.bulk.restore", "restore", chip === "redone" && !readOnly());
        // A text a check stops cannot be approved, so those two groups do not offer it.
        add("review.bulk.approve", "approve", ACTION_CHIPS.indexOf(chip) >= 0 && !readOnly() && !(every() && (chip === "held_back" || chip === "stricter")));
        add("review.bulk.lock", "lock", ACTION_CHIPS.indexOf(chip) >= 0 && !readOnly());
        add("review.bulk.english", "useEnglish", every() && (chip === "held_back" || chip === "stricter"));
      }
      // Fix: on a read-only Approved or Locked list the ticked rows have no button here (Export is under More
      // actions), and the empty row still took room.
      p.bulk.hidden = !n || !p.bulk.children.length;
      // The row above the list holds only the bulk buttons now (and the primary of Approved and Locked):
      // with neither, it takes no room.
      p.actions.hidden = p.bulk.hidden && (inHead || p.primary.hidden);
      // Marking and importing write the project, so neither is offered where the tool would refuse them.
      p.mark.hidden = !state.markChanged || readOnly();
      p.mark.querySelectorAll(".btn-label")[0].textContent = tp("review.more.mark", state.markChanged || 0);
      p.exportBtn.hidden = !chipCount() || every();
      p.importBtn.hidden = every() || readOnly();
      // With every button hidden there is no section to open (set again below after the bulk links).
      const whole = chipCount();
      p.allEnglish.hidden = !(every() && chip === "held_back" && whole && !n);
      p.allApprove.hidden = !(every() && chip === "english_changed" && whole && !n);
      p.allEnglish.querySelectorAll(".btn-label")[0].textContent = tp("review.more.all_english", whole || 0);
      p.allApprove.querySelectorAll(".btn-label")[0].textContent = tp("review.more.all_approve", whole || 0);
      const offered = [p.mark, p.allApprove, p.allEnglish, p.importBtn, p.exportBtn].filter(function (b) { return !b.hidden; }).length;
      // No count on the title: "More actions 2" read as two texts waiting, not two buttons.
      p.actionsSection.node.hidden = !offered;
      // The file sentence is only true where the file buttons are offered.
      p.moreHint.hidden = p.importBtn.hidden;
      // Every change of the group on screen comes through here (chip click, Show link, new state), so the
      // headline's steps follow it from one place.
      drawSteps();
      // The list's header says how many texts the section holds; one chosen language opens it, since it was asked for.
      const listed = chipCount();
      p.listFold.update({ count: listed, countLabel: tp("review.head.waiting", listed) });
      p.listFold.defaultOpen(Boolean(state.language));
      // The "More tools" header follows what its parts offer now (steps, redo options, file buttons).
      drawTools();
    }

    /** The fix of a whole waiting group, in the primary button's own words ("Redo 54 Texts", "Keep 3 New Texts"). */
    function groupAction(id, n) {
      if (id === "redone") { return tp("review.primary.keep_new", n); }
      return state.translation && !every() ? tp("review.primary.redo", n) : tp("review.primary.queue", n);
    }

    /**
     * Steps by group (UI plan, critical-state table, Review row): when two or more groups wait, "More tools"
     * lists them in order, each with its fix, the group on screen marked, the others with Show. Before, the
     * headline named one total and one button, so a user who redid the held-back texts did not learn that
     * "Redone, not accepted" was the next step. One group alone needs no list: the headline button says it all.
     */
    function drawSteps() {
      const waiting = ACTION_CHIPS.map(function (id) {
        return (state.chips.find(function (c) { return c.id === id; }) || null);
      }).filter(function (c) { return c && c.count > 0; });
      // Each step names a fix ("Redo 54 Texts"), and a read-only project has none to offer.
      const show = Boolean(p.headline) && waiting.length > 1 && !readOnly();
      p.stepsSection.node.hidden = !show;
      if (!show) { return; }
      // The list is the first part of "More tools" (it was in the headline, repeating the picker's counts).
      // Rebuilt only when what it says changes, so a focused Show link keeps its focus across redraws.
      const key = JSON.stringify([waiting, chip, state.translation, every()]);
      if (p.stepsKey === key) { return; }
      p.stepsKey = key;
      p.steps.replaceChildren.apply(p.steps, waiting.map(function (c) {
        const current = c.id === chip;
        const words = t("review.steps.item", { group: t("review.chip." + c.id), action: groupAction(c.id, c.count) });
        // The group on screen needs no link: its fix is the headline button below. The others switch the list.
        const go = current ? el("span", { class: "kit-muted", text: t("review.steps.current") }) : stepLink(c.id);
        return el("li", { class: "review-step" + (current ? " is-current" : ""), "aria-current": current ? "step" : null },
          [el("span", { text: words }), go]);
      }));
    }

    /** The Show link of one group's step, made once per mount (see p.stepLinks). */
    function stepLink(id) {
      if (p.stepLinks[id]) { return p.stepLinks[id]; }
      const link = kit.button({ label: t("review.steps.show"), kind: "link", busyOnClick: false,
        ariaLabel: t("review.steps.show_name", { group: t("review.chip." + id) }), onClick: function () {
          const focused = root.document.activeElement === link;
          chip = id;
          remember();
          editing = null;
          drawList(true);
          // drawActions redraws this list too, with the new group marked.
          drawActions();
          // The pressed link is gone (its group is now on screen), which left a keyboard user on the page body:
          // the focus goes to that group's fix.
          if (focused) { giveBack(null); }
        } });
      link.dataset.step = id;
      p.stepLinks[id] = link;
      return link;
    }

    // ---------------------------------------------------------------- keyboard focus

    /** True when node is a control of this tab that can take the focus now: drawn, enabled, nothing hiding it. */
    function usable(node) {
      if (!node || !p.holder.contains(node) || node.disabled) { return false; }
      for (let at = node; at && at !== p.holder; at = at.parentNode) {
        if (at.hidden) { return false; }
      }
      return true;
    }

    /**
     * Put a lost focus on `target`, or on the primary when the target cannot take it. Runs at once, inside
     * the redraw: the host only moves the focus to the tab panel when the redraw left it nowhere in the panel
     * (host.js deliver), so a focus given back here wins without waiting a frame. A focus the user holds
     * somewhere else is never taken.
     */
    function giveBack(target) {
      // An open question focuses its own action, which must win.
      if (state && state.confirm) { return; }
      const at = root.document.activeElement;
      // Lost: on the page body, on the tab panel, outside the page, or on a control of this tab that is gone
      // or hidden now. A focus anywhere else was put there by the user and stays.
      const lost = !at || at === root.document.body || at === p.holder.parentNode || !root.document.body.contains(at)
        || (p.holder.contains(at) && !usable(at));
      if (!lost) { return; }
      const to = usable(target) ? target : usable(p.primary) ? p.primary : null;
      if (to) { to.focus(); }
    }

    /** What has the focus before a new state redraws the tab. */
    function focusNow() {
      const active = root.document.activeElement;
      const step = active && p.steps.contains(active) ? active.dataset.step : null;
      return { active: active, primary: active === p.primary, step: step || null };
    }

    /** The button that opened the question now appearing: the focused one, else the clicked primary. */
    function openerOf(active) {
      const pressed = active && p.holder.contains(active) && String(active.tagName).toLowerCase() === "button";
      return pressed ? active : askedByPrimary ? p.primary : null;
    }

    /** After a redraw: give the focus back where the redraw, or a question that closed, took it from. */
    function keepFocus(before) {
      if (state.confirm) {
        // The question focuses its own action, which must win; only its opener is remembered.
        if (!question) {
          question = { opener: openerOf(before.active) };
          askedByPrimary = false;
        }
        return;
      }
      if (question) {
        // The question closed: its buttons are gone, so without this the focus ends on the tab panel.
        const opener = question.opener;
        question = null;
        if (opener) { giveBack(opener); }
        return;
      }
      // Fix (headline button focus): when the counts change the headline is made anew and the kept primary is
      // moved into it; moving a focused node drops its focus, so a keyboard user landed on the page body.
      if (before.primary && root.document.activeElement !== p.primary && usable(p.primary)) { p.primary.focus(); }
      if (before.step) {
        // The same loss for a step's Show link; when its group no longer has a link, the primary takes over.
        const link = p.stepLinks[before.step];
        if (usable(link)) { link.focus(); } else { giveBack(null); }
      }
    }

    /** One row's buttons: the common ones inline, every one in its menu. */
    function rowActions(row, holder) {
      const one = function (op, extra) { return function () { act(op, [row.id], extra); }; };
      const redoChip = REDO_CHIPS.indexOf(chip) >= 0;
      const inline = [];
      if (every()) {
        // Level changes only: editing, keeping and redoing belong to the open project.
        if (chip === "approved") {
          inline.push(kit.button({ label: t("review.row.lock"), onClick: one("lock") }));
        } else if (chip === "locked") {
          inline.push(kit.button({ label: t("review.row.unlock"), onClick: one("unlock") }));
        } else {
          inline.push(kit.button({ label: t("review.row.queue"), onClick: one("redo") }));
        }
      } else if (row.redone) {
        inline.push(kit.button({ label: t("review.row.keep_new"), onClick: one("keepNew") }));
        if (!readOnly()) { inline.push(kit.button({ label: t("review.row.restore"), onClick: one("restore") })); }
      } else if (readOnly()) {
        // Keep writes only the tool's journal; every other row action writes the project and would be refused.
        if (chip !== "approved" && chip !== "locked") { inline.push(kit.button({ label: t("review.row.keep"), onClick: one("keep") })); }
      } else if (chip === "approved") {
        inline.push(kit.button({ label: t("review.row.lock"), onClick: one("lock") }));
      } else if (chip === "locked") {
        inline.push(kit.button({ label: t("review.row.unlock"), onClick: one("unlock") }));
      } else {
        inline.push(kit.button({ label: t("review.row.keep"), onClick: one("keep") }));
        // Density limit: Edit moved into the row's "..." menu (it is listed there as "Edit This Translation"),
        // so a row shows two buttons and the menu instead of three.
        inline.push(kit.button({ label: state.translation ? t("review.row.redo") : t("review.row.queue"),
          onClick: one("redo", redoExtra()) }));
      }
      const locked = row.chips.indexOf("locked") >= 0;
      // Every row carries the same words, so each button's spoken name adds the row's English, and its
      // tooltip says what the one word does ("Keep" and "Approve" are not the same act).
      inline.forEach(function (button) {
        const word = button.querySelectorAll(".btn-label")[0].textContent;
        button.setAttribute("aria-label", t("review.row.aria", { action: word, text: row.english }));
        const name = ["keep", "edit", "redo", "queue", "keep_new", "restore", "lock", "unlock"].filter(function (key) {
          return t("review.row." + key) === word;
        })[0];
        if (name) { button.setAttribute("title", t("review.tip." + name)); }
      });
      // An action with its own inline button is not listed in the menu again (the same words twice per row).
      const inlineWords = inline.map(function (button) { return button.querySelectorAll(".btn-label")[0].textContent; });
      // Each item has two strings: *word*, the short one a row button would show (to find repeats), and *label*,
      // the menu's own, which names what it acts on ("Lock" alone did not say what).
      const redoNow = state.translation && !every();
      const allItems = [
        { id: "keep", word: t("review.row.keep"), label: t("review.menu.keep"), hidden: every() || row.redone || !redoChip },
        { id: "edit", word: t("review.row.edit"), label: t("review.menu.edit"), hidden: every() || locked },
        // WS27: an outdated text (its English or its base changed) can be kept as it is; it asks first.
        { id: "keepAsIs", word: t("review.row.keep_as_is"), label: t("review.menu.keep_as_is"),
          hidden: every() || locked || chip !== "english_changed" || row.value === null },
        { id: "redo", word: redoNow ? t("review.row.redo") : t("review.row.queue"), label: redoNow ? t("review.menu.redo") : t("review.menu.queue"),
          hidden: row.redone || locked || row.chips.indexOf("approved") >= 0 },
        { id: "keepNew", word: t("review.row.keep_new"), label: t("review.menu.keep_new"), hidden: !row.redone },
        { id: "restore", word: t("review.row.restore"), label: t("review.menu.restore"), hidden: !row.redone },
        { id: "approve", word: t("review.row.approve"), label: t("review.menu.approve"), hidden: locked || row.chips.indexOf("approved") >= 0 },
        { id: "lock", word: t("review.row.lock"), label: t("review.menu.lock"), hidden: locked },
        { id: "unlock", word: t("review.row.unlock"), label: t("review.menu.unlock"), hidden: !locked },
        { id: "useEnglish", word: t("review.row.use_english"), label: t("review.menu.use_english"), hidden: locked || row.value === null },
        // C12 point 3: the meaning is wrong (not damaged); removed, recorded as rejected, translated again. Asks first.
        { id: "rejectMeaning", word: t("review.row.reject_meaning"), label: t("review.menu.reject_meaning"), hidden: every() || locked || row.value === null },
        // A glossary entry belongs to the open project (settings UI plan 4.5), so not over every project.
        { id: "glossary", word: t("review.row.glossary"), label: t("review.menu.glossary"), hidden: every() || !row.english }
      ];
      // Read-only: the menu keeps only what writes the tool's own files (Keep, Keep New, Add to Glossary).
      const toolOnly = ["keep", "keepNew", "glossary"];
      allItems.forEach(function (item) {
        if (inlineWords.indexOf(item.word) >= 0 || (readOnly() && toolOnly.indexOf(item.id) < 0)) { item.hidden = true; }
      });
      // "More actions" means more than the buttons shown; a row with no button (read-only) has only "Actions".
      const menu = kit.menu({ label: t(inline.length ? "review.row.menu" : "review.row.menu_only", { text: row.english }), items: allItems, onSelect: function (id) {
        if (id === "edit") { startEdit(row); return; }
        if (id === "glossary") { startGlossary(row); return; }
        act(id, [row.id], id === "redo" ? redoExtra() : null);
      } });
      menu.attach(holder);
      // With every action inline there is nothing in the menu, so its button is left out.
      const anyMenu = allItems.some(function (item) { return !item.hidden; });
      return el("div", { class: "review-row-actions" }, anyMenu ? inline.concat([menu.button]) : inline);
    }

    /** Open the inline editor of a row (plan 5.5 Edit: in the row, checked as the user types). */
    function startEdit(row) {
      editing = { id: row.id, value: row.value || "" };
      delete contents[row.id];
      drawList(false);
    }

    /** Open the Add to Glossary bar of a row, prefilled with its English and its translation. */
    function startGlossary(row) {
      glossing = { id: row.id, term: row.english, translation: row.value || "", sent: false, node: null };
      delete contents[row.id];
      drawList(false);
      kit.nextFrame(function () { if (glossing && glossing.first) { glossing.first.focus(); } });
    }

    /**
     * A setting's name with its Explain toggle (kit.explain), which opens the catalog's explanation inline
     * under it (settings UI plan 4.7 item 2). Without a catalog text (the settings were not read yet) the
     * plain title stands alone.
     */
    function settingTitle(rowId, setting, fallback) {
      const label = setting ? setting.label : fallback;
      const title = el("span", { class: "review-bar-title", text: label });
      if (!setting || !setting.about) {
        return { head: el("div", { class: "review-bar-head" }, [title]), about: null };
      }
      const aboutId = "review-about-" + String(rowId).replace(/[^A-Za-z0-9_-]/g, "_") + "-" + setting.id;
      const parts = kit.explain({ id: aboutId, text: setting.about, about: title });
      return { head: el("div", { class: "review-bar-head set-setting-name" }, [title, parts.button]), about: parts.about };
    }

    /**
     * The Add to Glossary bar in the row: the English term and this language's translation, each one line
     * and editable, a button that names the action, and Cancel. Built once per opening so typed text
     * survives redraws; the outcome comes back into the row (green line, or red with the tool's reason).
     */
    function glossaryBar(row) {
      if (glossing.node) { return glossing.node; }
      const bar = glossing;
      const box = function (field, label, lang) {
        const input = el("input", { type: "text", class: "review-edit-box review-bar-input", maxlength: "300", "aria-label": label, lang: lang });
        input.value = bar[field] || "";
        kit.listen(input, "input", "review glossaryBar: input input", function () { bar[field] = input.value; });
        return { input: input, node: el("label", { class: "review-bar-field" }, [el("span", { class: "review-tag", text: label }), input]) };
      };
      const title = settingTitle(row.id, state.glossary, t("review.glossary.title"));
      const term = box("term", t("review.glossary.term"), "en");
      const translation = box("translation", t("review.glossary.translation", { language: languageName(row.locale) }), row.locale);
      const send = function () {
        bar.sent = true;
        ctx.op("glossary", { id: row.id, term: bar.term || "", translation: bar.translation || "" });
      };
      const cancel = function () {
        glossing = null;
        delete contents[row.id];
        drawList(false);
      };
      bar.first = term.input;
      bar.node = el("div", { class: "review-edit review-bar", role: "group", "aria-label": t("review.row.glossary") }, [
        title.head, title.about, term.node, translation.node,
        // Where the change lands: the tool keeps it until Save to Project writes it into the project.
        el("p", { class: "kit-muted", text: t("review.bar.copy") }),
        el("div", { class: "kit-actions" }, [kit.button({ label: t("review.glossary.save"), icon: "book", onClick: send }),
          kit.button({ label: t("review.edit.cancel"), kind: "secondary", busyOnClick: false, onClick: cancel })])]);
      kit.listen(bar.node, "keydown", "review glossaryBar: bar.node keydown", function (event) {
        // Escape leaves the bar without saving; Enter in a box sends, as in a one-line form.
        if (event.key === "Escape") { cancel(); }
        if (event.key === "Enter" && event.target && String(event.target.tagName).toLowerCase() === "input") { send(); }
      });
      return bar.node;
    }

    /** The inline editor: a text box, a placeholder warning while typing, Save Text and Cancel. */
    function editor(row) {
      const box = el("textarea", { class: "review-edit-box", rows: "3", "aria-label": t("review.edit.label", { text: row.english }) });
      box.value = editing.value;
      const warn = el("p", { class: "review-edit-warn", role: "status", hidden: true });
      /** Say which placeholders of the English the text lost, as the user types. */
      const check = function () {
        editing.value = box.value;
        const kept = placeholders(box.value);
        const lost = placeholders(row.english).filter(function (n) { return kept.indexOf(n) < 0; });
        warn.hidden = !lost.length;
        warn.replaceChildren();
        if (lost.length) {
          kit.append(warn, [kit.icon("warning", { tone: "warn" }),
            el("span", { text: t("review.edit.lost", { names: lost.map(function (n) { return "{" + n + "}"; }).join(", ") }) })]);
        }
      };
      kit.listen(box, "input", "review editor: box input check", check);
      kit.listen(box, "keydown", "review editor: box keydown", function (event) {
        // Escape leaves the editor without saving; the keyboard's Cancel.
        if (event.key === "Escape") { cancel(); }
      });
      const cancel = function () {
        editing = null;
        delete contents[row.id];
        drawList(false);
      };
      const save = kit.button({ label: t("review.edit.save"), onClick: function () {
        const value = box.value;
        editing = null;
        delete contents[row.id];
        ctx.op("edit", { id: row.id, value: value });
      } });
      check();
      kit.nextFrame(function () { box.focus(); });
      return el("div", { class: "review-edit" }, [box, warn,
        el("div", { class: "kit-actions" }, [save, kit.button({ label: t("review.edit.cancel"), kind: "secondary", busyOnClick: false, onClick: cancel })])]);
    }

    /** One row's content: flag, made by, English, the translation (old and new when redone), the ID. */
    function rowContent(row) {
      const holder = el("div", { class: "review-row" });
      // The key opens its translation file (with Copy Path beside it); without a file it is plain text.
      const key = row.file ? kit.button({ copyPath: true, label: row.key, icon: "go-to-file", kind: "secondary", busyOnClick: false,
        onClick: function () { ctx.openRef(row.file); } }) : el("span", { class: "review-id", text: row.key });
      // When every row of the group has the same maker, the group header says it once instead.
      // No maker known: nothing at all (plan 4.5, UI plan 9.9).
      const meta = el("div", { class: "review-row-meta" }, [key,
        madeShared[row.id] || !madeByText(row.madeBy) ? null : el("span", { class: "review-made", text: madeByText(row.madeBy) })]);
      const english = el("p", { class: "review-english" }, [el("span", { class: "review-tag", text: t("review.row.english") }),
        el("span", { class: "review-text", dir: "auto", text: row.english })]);
      let texts;
      if (editing && editing.id === row.id) {
        texts = editor(row);
      } else if (row.redone) {
        texts = el("div", { class: "review-compare" }, [
          el("p", { class: "review-old" }, [el("span", { class: "review-tag", text: t("review.row.old") }),
            el("span", { class: "review-text", dir: "auto", text: row.oldValue === null ? t("review.row.none") : row.oldValue })]),
          el("p", { class: "review-new" }, [el("span", { class: "review-tag", text: t("review.row.new") }),
            el("span", { class: "review-text", dir: "auto", text: row.value === null ? t("review.row.none") : row.value })])
        ]);
      } else {
        texts = el("p", { class: "review-value" }, [el("span", { class: "review-tag", text: t("review.row.translation") }),
          row.value === null ? el("span", { class: "review-text kit-muted", text: t("review.row.none") })
            : el("span", { class: "review-text", dir: "auto", text: row.value })]);
      }
      // A glossary bar whose change went through closes; the green line takes its place.
      const note = (state.notes || {})[row.id] || null;
      if (note && glossing && glossing.id === row.id && glossing.sent) { glossing = null; }
      const bar = glossing && glossing.id === row.id ? glossaryBar(row) : null;
      kit.append(holder, [english, texts, meta,
        editing && editing.id === row.id ? null : rowActions(row, holder), bar,
        note ? kit.statusFrame(el("p", { class: "review-note", role: "status" }, [kit.icon("pass", { tone: "ok" }), el("span", { text: note }),
          // The change waits in the tool's copy until saved. This button only opens the screen that saves, so its
          // label says that (fix: it was labeled "Save to Project" and saved nothing).
          // Fix (UX redesign 5.2): gray, not the blue "action" kind; the tab keeps one blue button.
          kit.button({ label: t("review.note.save"), kind: "secondary", busyOnClick: false,
            // W9: the Save to Project bar is on Setup > Languages (Overview's place is gone), on another screen.
            onClick: function () { ctx.command("saropaTranslate.openScreen", "languages"); } })]), "ok")
          : null,
        // This row's run bar, question and notice appear here, under the button that was clicked.
        kit.runSlot("row:" + row.id)]);
      return holder;
    }

    /** The content of a row, made again only when the row or its editing state changed. */
    function contentOf(row) {
      // The glossary bar and the row's green line are part of what the content shows.
      const sig = JSON.stringify([row, chip, madeShared[row.id] || false, state.translation, editing && editing.id === row.id, glossing && glossing.id === row.id,
        (state.notes || {})[row.id] || null]);
      const known = contents[row.id];
      if (known && known.sig === sig) {
        return known.node;
      }
      const node = rowContent(row);
      contents[row.id] = { sig: sig, node: node };
      return node;
    }

    /** The run slot name of one group's line; review.ts groupAnchor builds the same string. */
    function groupAnchor(locale, project, reason) {
      return "group:" + JSON.stringify([locale, project, reason]);
    }

    /** The kept run slot of one group's line, made once, so a run bar in it survives redraws. */
    function groupSlot(anchor) {
      p.groupSlots[anchor] = p.groupSlots[anchor] || kit.runSlot(anchor);
      return p.groupSlots[anchor];
    }

    /**
     * A language group's own fix on its summary row (plan 4.5, 5.3), or one reason's inside it, or null when the
     * group needs none: texts a check stopped are redone ("Redo 54 French Texts"; "Mark ... for Redo" where no
     * model runs from this view); redone texts are kept; the other waiting groups are approved as they are, which
     * is the clear Approve the tab lacked. Approved and Locked are looking back, not a to-do: no fix. While
     * writes to the project are not allowed, the headline's Allow Changes is the fix, so groups offer none.
     * The op names the group, not ids, so it covers the texts not sent to the screen yet. No Keep All: keeping a
     * held text has no undo in the tool, so only the single-row Keep is offered.
     */
    function groupFix(n, locale, project, reason) {
      // A read-only project keeps one group fix, Keep New: it writes only the tool's journal.
      const blocked = state.approved === false && !every() && !(readOnly() && chip === "redone");
      if (ACTION_CHIPS.indexOf(chip) < 0 || blocked) {
        return null;
      }
      const params = { language: languageName(locale) };
      // "group": the run bar, question and notice answer on the group's own line (review.ts anchor).
      const send = function (op, extra) {
        return function () {
          act(op, [], Object.assign({ from: "group", locale: locale, project: project, reason: reason }, extra));
        };
      };
      if (STOPPED_CHIPS.indexOf(chip) >= 0) {
        // Over every project, or without the translation feature, a redo only marks the texts.
        const runs = state.translation && !every();
        // Inside a language the line above already names it, so a reason's button is just "Redo 5 Texts".
        const label = reason ? tp(runs ? "review.primary.redo" : "review.primary.queue", n)
          : tp(runs ? "review.group.redo" : "review.group.queue", n, params);
        // Fix: a blue button on every reason line would be a column of primaries; the reason's is the plain kind.
        return { label: label, kind: reason ? "secondary" : null, onClick: send("redo", redoExtra()) };
      }
      if (chip === "redone") {
        return { label: tp("review.group.keep_new", n, params), onClick: send("keepNew") };
      }
      return { label: tp("review.group.approve", n, params), onClick: send("approve") };
    }

    /** Show More for the rows of a group the extension has not sent, or null when all are on screen. */
    function moreOf(total, shown, locale, project, reason) {
      const left = total - shown;
      if (left <= 0) { return null; }
      return { label: tp("review.list.more", Math.min(left, GROUP_PAGE)),
        onClick: function () { ctx.op("more", { chip: chip, locale: locale, project: project, reason: reason }); } };
    }

    /**
     * The list of the chip on screen: one closed line per language (name, count, its fix). A language of a chip
     * a check stops opens to one closed line per reason; its texts show only inside an opened reason.
     */
    function drawList(chipChanged) {
      const rows = chipRows();
      const busy = state.busy || [];
      const errors = state.errors || {};
      // Over every project a group is one project's language, so two projects never mix.
      const groupKey = function (locale, project) { return project ? locale + "|" + project : locale; };
      const byLang = {};
      // The maker of each group's rows: one shared text is shown once on the group, not on every row.
      const makers = {};
      rows.forEach(function (row) {
        const k = groupKey(row.locale, row.project);
        const text = madeByText(row.madeBy);
        makers[k] = makers[k] === undefined || makers[k] === text ? text : null;
        (byLang[k] = byLang[k] || []).push(row);
      });
      madeShared = {};
      rows.forEach(function (row) {
        const k = groupKey(row.locale, row.project);
        // A single row has nothing to share with, so it keeps its own line.
        if (byLang[k].length > 1 && makers[k]) { madeShared[row.id] = true; }
      });
      /** One row for the kit list; its content is built only when its group is open. */
      const item = function (row) {
        // No level or word on the row (plan 5.4, 5.7): the group lines already say what the rows are.
        return { id: row.id, label: row.english, content: function () { return contentOf(row); }, level: null,
          busy: busy.indexOf(row.id) >= 0, error: errors[row.id] || null };
      };
      // Counted by the extension over every row, so a line says the true number even before Show More.
      const counted = ((state.groups || {})[chip] || []).slice().sort(function (a, b) {
        return languageName(a.locale).localeCompare(languageName(b.locale), lang()) || a.project.localeCompare(b.project);
      });
      // Every group is a closed summary row (plan 5.3): name, count with its unit, and its own fix. No
      // tone, so no red edge, name or pill (plan 4.5); the headline is the one marker.
      p.list.update(counted.map(function (g) {
        const k = groupKey(g.locale, g.project);
        const mine = byLang[k] || [];
        const made = mine.length > 1 ? makers[k] : null;
        const sections = g.reasons.map(function (reason) {
          const own = mine.filter(function (r) { return (r.why || {})[chip] === reason.code; });
          return { id: chip + "/" + k + "/" + reason.code, title: t("review.reason." + reason.code), lazy: true, tone: null,
            count: reason.count, countLabel: tp("review.group.count", reason.count),
            fix: groupFix(reason.count, g.locale, g.project, reason.code),
            slot: groupSlot(groupAnchor(g.locale, g.project, reason.code)),
            more: moreOf(reason.count, own.length, g.locale, g.project, reason.code), rows: own.map(item) };
        });
        return { id: k, title: languageName(g.locale), detail: (g.project || g.locale) + (made ? " · " + made : ""), tone: null,
          count: g.count, countLabel: tp("review.group.count", g.count), fix: groupFix(g.count, g.locale, g.project, ""),
          slot: groupSlot(groupAnchor(g.locale, g.project, "")), lazy: true, sections: sections,
          more: sections.length ? null : moreOf(g.count, mine.length, g.locale, g.project, ""),
          rows: sections.length ? [] : mine.map(item) };
      }));
      // A new chip starts with nothing ticked: a selection of another chip's rows must not carry over.
      if (chipChanged) {
        p.list.clear();
      }
      p.emptyText.textContent = t(ACTION_CHIPS.indexOf(chip) >= 0 ? "review.empty.done" : "review.empty.none");
      const next = state.defaultChip && state.defaultChip !== chip ? state.defaultChip : null;
      p.emptyLink.hidden = !next;
      if (next) {
        p.emptyLink.querySelectorAll(".btn-label")[0].textContent = t("review.empty.go", { chip: t("review.chip." + next) });
      }
      drawChips();
    }

    /** Pick the chip to show: the remembered one while it has rows, else the largest group that needs action. */
    function chooseChip() {
      const counts = {};
      state.chips.forEach(function (c) { counts[c.id] = c.count; });
      const saved = ctx.ui.get();
      if (!chip && saved && saved.chip && counts[saved.chip]) {
        chip = saved.chip;
      }
      // A group another tab asked for (Translate's regional Review fix) wins once per request.
      const focus = state.focusChip;
      if (focus && focus.seq !== focusSeq && counts[focus.chip] !== undefined) {
        focusSeq = focus.seq;
        chip = focus.chip;
      }
      // A chip the current view does not have (old engine over every project) gives way to the default.
      if (!chip || counts[chip] === undefined) {
        chip = state.defaultChip || (counts.approved ? "approved" : counts.locked ? "locked" : "held_back");
      }
    }

    /** Draw every part of the tab from the state. */
    function render() {
      drawTop();
      const ready = state.status === "ready";
      // While every project is still being read there is no list to show, only the spinner.
      p.body.hidden = !ready || Boolean(state.everyLoading);
      drawApproval();
      drawScope();
      drawNotice();
      drawUndo();
      drawRestore();
      drawPast();
      if (!ready || state.everyLoading) {
        p.moreFold.node.saropaMore.none = true;
        kit.settleMore(p.body);
        placeNotice();
        placeUndo();
        drawConfirm();
        return;
      }
      chooseChip();
      drawList(false);
      drawActions();
      // Earlier redos read themselves while "More tools" stays open (once per filter set).
      if (p.moreFold.isOpen()) { askPast(false); }
      // The cards' slots exist now: the notice and the question go to the card that owns them.
      placeNotice();
      placeUndo();
      drawConfirm();
    }

    /**
     * Forget everything tied to the nodes of an earlier mount (a second "init" mounts the tab again on this
     * same object). Fix: the kept headline of the old page was reused, so the new page drew two primary
     * buttons and no steps list.
     */
    function resetMount() {
      state = null;
      p.headline = null;
      p.headKey = null;
      p.stepsKey = null;
      // The new page's Language picker starts with no options, so its offer must be drawn again.
      p.languageKey = null;
      // Group slots belong to the old page's list.
      p.groupSlots = {};
      question = null;
      askedByPrimary = false;
      // Row nodes and "already asked" marks belong to the old page and its old reads.
      Object.keys(contents).forEach(function (id) { delete contents[id]; });
      // An open editor or glossary bar holds nodes of the old page (glossing.node), so they close too.
      editing = null;
      glossing = null;
      restoreAsked = null;
      pastAsked = null;
    }

    return {
      /** Called each time the tab is first shown on a page (again after a new "init"). */
      mount: function (node, context) {
        ctx = context;
        resetMount();
        build(node);
        p.first = kit.firstCheck("list", ctx.frame() && ctx.frame().rechecking);
        p.top.appendChild(p.first.node);
      },
      /** A new view model: move every part to it, keeping the keyboard focus where the user had it. */
      update: function (next, context) {
        ctx = context;
        state = next || {};
        state.chips = state.chips || [];
        const before = focusNow();
        render();
        keepFocus(before);
      },
      /** The frame changed: only the first-check words follow it. */
      frame: function (frameState) {
        // Before the first state arrives, and while none is checked, the skeleton names the step.
        if (p.first && (!state || state.status === "not_checked")) {
          p.first.update(frameState && frameState.rechecking);
        }
      },
      /** The tab is going away. */
      destroy: function () {
        if (p.holder) { p.holder.remove(); }
      }
    };
  }

  root.SaropaScreen.register("review", create());
})(typeof window !== "undefined" ? window : globalThis);
