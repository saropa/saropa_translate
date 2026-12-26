/*
 * Audit > Problems (plan 5.2, 7.5 and step 5): see and fix what is wrong, row by row or in bulk.
 *
 * The screen side. The extension (extension/src/screens/tabs/problems.ts) sends the whole view model
 * (problemsModel.ts ProblemsState); this file draws it and sends back what the user did. Filtering,
 * grouping, searching and selecting happen here, so they answer at once; every change to a file goes
 * to the extension as an op, which asks the inline confirmation bar before it writes.
 *
 * Layout, top to bottom: the state (first check, not available, failure), the headline, the notice
 * line (last result, with Undo), the confirmation bar, the action bar (the tab's one primary button,
 * or the bulk actions for a selection), the chips (Broken, Warnings, Missing, Unused) with search and
 * grouping, the active filters, the list, then the bad-saved-translations card. A row that belongs to an
 * open issue of the tool's record links to it on the Issues tab (the reported bugs moved there too).
 *
 * The suspicious short labels are one group in either grouping, closed until opened, with a Dismiss All
 * button in its header (every language; the extension asks first).
 *
 * Rules kept: text only through textContent (kit.el); colors only through css classes; a row that
 * stays keeps its checkbox, focus and place (kit.groupedList); a row in an edit keeps its text field
 * across redraws; one result never hides another (the notice, the confirm bar and the list are
 * separate places); every click shows a change at once (kit buttons turn busy).
 */
(function (root) {
  "use strict";

  const kit = root.SaropaKit;
  const i18n = root.SaropaI18n;
  const t = i18n.t;
  const el = kit.el;

  // The severities in their fixed order and the tone each one draws with.
  const SEVERITIES = ["broken", "warning", "missing", "unused"];
  const SEVERITY_TONES = { broken: "bad", warning: "warn", missing: "missing", unused: "warn" };
  // Why Accept as Is is not offered on a held row (hub parking ACCEPT_* codes) -> the sentence naming its fix.
  // Fix (third review round, item 5): it sat between ROW_BUTTONS and the comment that explains ROW_BUTTONS.
  // Every hub code must have an entry here (test_held_reasons AcceptRefusalStringTests checks it), so no blocked row goes without words.
  const HELD_BLOCKED_KEYS = {
    text_changed: "problems.row.held_blocked.text_changed",
    text_unknown: "problems.row.held_blocked.text_unknown",
    english_changed: "problems.row.held_blocked.english_changed",
    no_answer: "problems.row.held_blocked.no_answer",
    two_repeats: "problems.row.held_blocked.two_repeats",
  };
  // Which actions show as buttons on a row (the rest are in its menu), in this order.
  // Allow This Difference is a button: on a placeholder or same-as-English row it is often the answer.
  // Translate Again is a button: with Edit it is one of the two fixes of a held text, so neither hides in a menu.
  // Write by Hand sits next to Edit on a held row with a kept answer: the same field, started from that answer.
  // Accept as Is follows it on a row held for using the same words for one as for many: one click writes that answer.
  // A suggestion flagged for review (plan 4.7a R-P14) shows Accept, Edit and Reject in place of Fix: it is read on
  // its row and written only from its own Accept, never with a fix by rule.
  const ROW_BUTTONS = ["fix", "accept", "edit", "reject", "handEdit", "acceptHeld", "fine", "allowDiff", "removeUnused", "retranslate", "retry"];
  // The reason key the extension gives a row whose suggestion was turned down (problemsModel.ts REJECTED).
  const REJECTED = "rejected";
  // How long the "problem is gone" line stays: it asks for nothing, so it clears itself.
  const FOCUS_NOTE_MS = 6000;
  // Kind of an uncertain text from the unused scan (problemsModel.ts MAYBE_USED): never offered for removal.
  const MAYBE_USED = "maybe_used";
  // Kind of a text the translation run holds back (problemsModel.ts HELD): its row says why and offers its fixes.
  const HELD = "plural_held";
  // The reasons "It's Fine" offers (ids the extension maps to the stored reason), the first is the default.
  const FINE_REASONS = ["correct", "name", "same", "unit"];

  // The group id of the short-label warnings (severity and kind, as the check counts them).
  const LABEL_GROUP = "warning:short_label";
  // The kinds Keep All covers (the extension's KEEP_ALL_KINDS): english_left_untranslated, unreadable_text, short_label_suspicious.
  const KEEP_KINDS = ["english_left", "garbage", "short_label"];
  // Texts listed per step in one language of the Missing view. Fix: the Missing kind drew every listed
  // text (up to 500) as a full card inside one list group, so a project with thousands of untranslated
  // texts built tens of thousands of nodes and closing the group froze the screen. Now a language's
  // texts are built only when it is opened, this many at a time.
  const MISSING_PAGE = 50;
  // What the walk-through's buttons do, per step (broken path) or for every warning step: said under the buttons.
  // The export's choices, by id: the scope (shown or all) and who wrote the answers (an AI or a person).
  const EXPORT_WORDS = { shown: "problems.export.scope_shown", all: "problems.export.scope_all", ai: "problems.export.origin_ai",
    person: "problems.export.origin_person" };
  const WALK_NOTES = { check: "problems.walk.note_check", hand: "problems.walk.note_hand", warning: "problems.walk.note_warning" };
  // Kind of a text Saropa Lints found written in code (problemsModel.ts NOT_IN_CATALOG): it has no translation by
  // nature, so its card never says "Not translated yet", and its one action opens the place in code.
  const IN_CODE = "not_in_catalog";
  // The compact line's own action for a suggestion to check (R-P14): it opens the row's card, where the before and
  // after are shown beside Accept. It is no row action of the extension, so it never reaches rowAction.
  const READ = "read";

  /** A plural string of this tab ("problems.x" + one/other). */
  function tp(base, count, params) {
    return kit.tp(base, count, params);
  }

  /** The text with marked ranges ([start, end) in JavaScript string positions, as repair.v1 gives). */
  function marked(text, ranges) {
    const node = el("span", { class: "pr-text" });
    let at = 0;
    (ranges || []).slice().sort(function (a, b) { return a[0] - b[0]; }).forEach(function (range) {
      const start = Math.max(at, Math.min(text.length, range[0]));
      const end = Math.max(start, Math.min(text.length, range[1]));
      // Ranges that overlap an earlier one are clipped, never drawn twice.
      if (start > at) { node.appendChild(root.document.createTextNode(text.slice(at, start))); }
      if (end > start) { node.appendChild(el("mark", { class: "pr-mark", text: text.slice(start, end) })); }
      at = end;
    });
    if (at < text.length) { node.appendChild(root.document.createTextNode(text.slice(at))); }
    return node;
  }

  /**
   * One side of a held card's comparison, drawn by fillHeld with the ranges the row model found; pr-held-diff drops
   * the mark's side padding, which would break cursive joining. The direction is set by the caller from the row's
   * language (heldDirection).
   * Fix (review): a mark holding only a line break drew nothing visible. It gets pr-mark-break, whose CSS draws a
   * return symbol as generated content: not part of the text, so copying the text copies it unchanged, and with
   * empty alternative text, so a screen reader does not read the symbol.
   */
  function heldMarked(text, ranges, folds) {
    return fillHeld(el("span", { class: "pr-text pr-held-diff" }), text, ranges, folds);
  }

  /**
   * Draws a held text into node (its old content replaced), so "Show Changes Only" redraws both texts in place
   * without rebuilding the card (focus stays on the toggle). Like marked(): changed ranges become marks, the rest
   * text nodes, all clipped to the text, so no text is read as markup and bad ranges never draw twice. `folds`
   * (empty unless changes only are shown) are the unchanged stretches the row model chose: each is drawn as a muted
   * "..." sign (generated content, so never copied) beside its own text kept in the page but out of sight (sr-only),
   * so copying a selection and a screen reader still get the whole text, and the saved text is never touched.
   */
  function fillHeld(node, text, ranges, folds) {
    node.replaceChildren();
    const cuts = (ranges || []).map(function (r) { return { start: r[0], end: r[1], fold: false }; })
      .concat((folds || []).map(function (r) { return { start: r[0], end: r[1], fold: true }; }))
      .sort(function (a, b) { return a.start - b.start; });
    let at = 0;
    cuts.forEach(function (cut) {
      const start = Math.max(at, Math.min(text.length, cut.start));
      const end = Math.max(start, Math.min(text.length, cut.end));
      // The text before this cut, plain.
      if (start > at) { node.appendChild(root.document.createTextNode(text.slice(at, start))); }
      // A fold hides its stretch from sight only; a mark shows a change. A cut clipped to nothing draws nothing.
      if (end > start) {
        node.appendChild(cut.fold
          ? el("span", { class: "pr-fold" }, [el("span", { class: "pr-fold-sign", "aria-hidden": "true" }),
            el("span", { class: "sr-only", text: text.slice(start, end) })])
          : el("mark", { class: "pr-mark", text: text.slice(start, end) }));
      }
      at = end;
    });
    // The text after the last cut, plain.
    if (at < text.length) { node.appendChild(root.document.createTextNode(text.slice(at))); }
    // node.children holds the marks (a real DOM lists only elements; the test DOM also text nodes, skipped here).
    Array.prototype.forEach.call(node.children || [], function (child) {
      // Only a mark whose whole text is whitespace with a line break in it is otherwise invisible.
      if (child.tagName && child.tagName.toLowerCase() === "mark" && /^\s+$/.test(child.textContent) && /[\r\n\u2028\u2029]/.test(child.textContent)) {
        child.classList.add("pr-mark-break");
      }
    });
    return node;
  }

  /**
   * Sets a held text's language and writing direction from its row. Fix (review): dir="auto" took the direction from
   * the first strong letter, the Latin "n" of "{n, plural, ...}", so Arabic or Hebrew was laid out left to right; the
   * row model now gives the language's own direction (textDir), set on both texts, marked or not.
   */
  function heldDirection(node, row) {
    node.setAttribute("lang", row.locale);
    // An older host sends no textDir; the text's own first letter is then the best guess left.
    node.setAttribute("dir", row.textDir || "auto");
    return node;
  }

  /**
   * True for a bare internal code (a rule ID such as "avoid_hardcoded_strings"): one word joined by _ or . with no
   * space. The "Found" line shows the tool's sentences only; a code tells the reader nothing.
   */
  function isCode(detail) {
    return /^[a-z0-9]+([_.:-][a-z0-9]+)+$/i.test(String(detail));
  }

  /**
   * The hub's plural finding (hub icu checks; the row carries its English detail, not the check id) -> the string of
   * its plain sentence. Tried in order; the first pattern found in the detail is said.
   */
  const PLURAL_FOUND = [
    [/ needs \[/, "problems.plural.needs"],
    [/ is also shown for /, "problems.plural.exact_shared"],
    [/ are one form in Flutter/, "problems.plural.overlap"],
    [/explicit selectors/, "problems.plural.skeleton"],
    [/ does not use \[/, "problems.plural.extra"],
  ];
  /** Plural form name -> its plain word. */
  const PLURAL_FORM_WORDS = { zero: "problems.plural.form.zero", one: "problems.plural.form.one", two: "problems.plural.form.two",
    few: "problems.plural.form.few", many: "problems.plural.form.many", other: "problems.plural.form.other" };

  /** The tab implementation registered with the host. */
  function create() {
    let ctx = null;
    let state = null;
    let holder = null;
    // Per-tab view choices; groupBy and showKnown are remembered across reloads (ctx.ui).
    // fix: null, or "none" (broken texts without a safe fix, from the "Show N Without a Fix" link, plan 4.7a R-P15)
    // or "check" (plural suggestions to read, flagged for review, R-P14).
    // step: null, or one step of the guided path shown as a ticked list ({level, id, ids}, from Show as List).
    const view = { severity: null, locale: null, kind: null, search: "", showKnown: false, groupBy: "kind", fix: null, step: null,
      // The one History toggle: closed, the screen is a sentence, one Fix button and the collapsed groups. Open, it adds the
      // record of earlier problems (Open, Back Again, Fixed, Ignored) and the tools (filters, export, repair cards).
      history: false };
    // The embedded record (issues.js, built once) and the newest "history" request already applied.
    let historyPart = null;
    // Where the step-by-step top is drawn now (the top, or the History panel), and whether the Fix button already leads.
    let headHost = null;
    let simpleLead = false;
    let lastHistorySeq = 0;
    let selection = [];
    let lastFocusSeq = 0;
    // A cause asked for from Overview ({locale, kind, severity}) whose known problems may arrive later, or null.
    let causeFocus = null;
    // The language and check whose own list was last asked for, so a redraw does not ask again.
    let askedLanguage = "";
    // The check whose uncut list was last asked for (item 31), so a redraw does not ask again.
    let askedAll = "";
    let focusNote = null;
    let firstNode = null;
    let placeConfirm = null;
    // The notice line's nodes and where they sit: moved into the card of the action that made them.
    let noticeLines = [];
    // The folds holding a card's earlier Undo lines, made anew at each placing.
    let undoFolds = [];
    // Rows to select once the list is drawn (a focus request names them before they exist).
    let pendingSelect = null;
    // Row parts kept across redraws: an open editor, an open picker, the row's menu.
    const editors = {};
    const pickers = {};
    // Open inline bars of Allow This Difference and Add to Glossary, by row id (kept across redraws).
    const bars = {};
    // Held cards showing changes only, by row id: true while folded. Kept across redraws (a check or refresh redraws
    // the list), so the choice stays until the toggle is pressed again; a row that leaves the list just stops reading it.
    const heldFolded = {};
    const menus = {};
    const parts = {};
    // The Missing view, per language: open or closed, and how many of its texts are listed (paging).
    // Kept across redraws so a new state never closes what the reader opened.
    const missingOpen = {};
    const missingShown = {};
    // A missing text asked for by a focus request: its language opens at the page that holds it.
    let missingFocus = null;
    // The guided path's walk-through (plan 4.7b): {level, step, index} while one text at a time is shown in the top
    // block, else null. Kept across redraws: a text written away brings the next one to the same place.
    let walk = null;
    // The rows of the text the walk-through shows. They leave the list meanwhile, so the row's card (and an editor
    // open in it) is in one place only.
    let walkIds = [];
    // True while the top block holds the tab's one primary button: the action bar, the bulk bar and the Missing view
    // then add none (style guide: one primary per tab).
    let blockPrimary = false;
    // The broken-file cards' last drawn data (JSON), so they are rebuilt only when that changes (drawBrokenFiles).
    let brokenShown = null;
    // The Failed translations card's last drawn data (JSON), so it is rebuilt only when that changes (drawFailed).
    let failedShown = null;
    // The Brief for AI Tool card's last drawn data (JSON), so it is rebuilt only when that changes (drawHandover).
    let handoverShown = null;
    // Fix This Language: the card's last drawn data (JSON), and the timer that counts a running flow's elapsed time up.
    let guidedShown = null;
    // Fix All: the card's last drawn data (JSON), so it is rebuilt only when that changes (drawEverything).
    let everythingShown = null;
    let guidedTimer = null;
    // Languages drawn in plain sight in Fix This Language; the others sit in a closed section.
    const GUIDED_OPEN_ROWS = 3;
    // The kind the top block states ("broken", "warning", "missing", "unused"), so the totals under it do not say
    // the same fact again; null without a block.
    let blockKind = null;
    // Export for AI (plan 4.7a R-P2): "shown" or "all" as the reader chose, or null for the default (shown while a
    // filter is on, else all). Answers written by (R-P10): "ai" by default, since the export is made for an AI.
    let exportScope = null;
    let exportOrigin = "ai";

    /** Remember the view choices that should outlive the panel (never the selection or search). */
    function remember() {
      ctx.ui.set({ groupBy: view.groupBy, showKnown: view.showKnown });
    }

    /** The name of a language from the state ("German"), or its code when unknown. */
    function languageName(locale) {
      const found = (state && state.languages || []).find(function (l) { return l.locale === locale; });
      return found ? found.name : locale;
    }

    // ------------------------------------------------------------ filtering

    /** True when a row passes every filter in force. */
    function passes(row) {
      if (view.severity && row.severity !== view.severity) { return false; }
      if (view.locale && row.locale !== view.locale && row.severity !== "unused") { return false; }
      if (view.kind && row.kind !== view.kind) { return false; }
      if (!view.showKnown && row.known) { return false; }
      // The fix filters: broken texts with no safe fix, or the suggestions that wait for a person's check.
      if (view.fix === "none" && !(row.severity === "broken" && !row.repair)) { return false; }
      if (view.fix === "check" && !needsCheck(row)) { return false; }
      // A step of the guided path shown as a list: only that step's rows (the ids it had when it was opened).
      if (view.step && !view.step.ids[row.id]) { return false; }
      if (view.search) {
        const q = view.search.toLowerCase();
        const hay = [row.key, row.english, row.value || ""].join("\n").toLowerCase();
        if (hay.indexOf(q) < 0) { return false; }
      }
      return true;
    }

    /** True when any filter is in force (counts then come from the rows shown, not the check). */
    function filtered() {
      return Boolean(view.severity || view.locale || view.kind || view.search || view.fix || view.step);
    }

    /** True for a row whose suggested fix a person must read first (a plural suggestion, R-P14). */
    function needsCheck(row) {
      return Boolean(row.repair && row.repair.needsReview);
    }

    /** True for a row whose fix needs no checking: Fix by rule writes it at once (R-P11). */
    function byRule(row) {
      return Boolean(row.repair && !row.repair.needsReview);
    }

    /**
     * How many texts some rows are: one text in one language file and language counts once, even with two problems
     * (two rows). Button labels say "Texts", so they count texts, not rows (plan 4.7b: numbers in their own unit).
     */
    function textCount(rows) {
      const seen = {};
      rows.forEach(function (r) { seen[[r.resource, r.key, r.locale].join("\u001f")] = true; });
      return Object.keys(seen).length;
    }

    /** The rows shown now. */
    function shownRows() {
      return (state.rows || []).filter(passes);
    }

    /** True for a text with no translation yet: it lives in the Missing view, never in the grouped list. */
    function isMissing(row) {
      return row.severity === "missing";
    }

    /**
     * The rows of the grouped list: every shown row except the missing ones (they have their own view) and the text
     * the walk-through shows in the top block (one card per row on screen).
     */
    function listRows() {
      return shownRows().filter(function (r) { return !isMissing(r) && walkIds.indexOf(r.id) < 0; });
    }

    /** The shown missing rows of one language, in the check's order. */
    function missingRowsOf(locale) {
      return shownRows().filter(function (r) { return isMissing(r) && r.locale === locale; });
    }

    // ------------------------------------------------------------ building the parts once

    /** Build the tab's fixed shell; every part is filled in place by update(). */
    function mount(node, tabCtx) {
      ctx = tabCtx;
      const saved = ctx.ui.get() || {};
      // Only the two known choices are taken back, each checked, so an old stored value cannot break the tab.
      if (saved.groupBy === "language" || saved.groupBy === "kind") { view.groupBy = saved.groupBy; }
      view.showKnown = Boolean(saved.showKnown);
      holder = el("div", { class: "kit-tab pr-tab" });
      node.appendChild(holder);
      parts.state = el("div", { class: "pr-state" });
      // The out-of-date window line (item 28) when no top block holds it: first, above every state of the tab.
      parts.outdated = el("div", { class: "pr-outdated-slot" });
      // The headline, or the critical block with the guided path (plan 4.7b, 5.7).
      parts.head = el("div", { class: "pr-head" });
      // Fix All: one button for every language, its progress and its outcome, right under the headline.
      parts.everything = el("div", { class: "pr-everything-slot" });
      // The neutral "checker was updated" info note (no button), in the card where the results appear.
      parts.checker = el("div", { class: "pr-checker-slot" });
      // Plan 4.7b requirement 1: one line per kind of problem in its own unit, for the whole project (never the chip).
      parts.totals = el("div", { class: "pr-totals" });
      // What the list below shows, in its own words, and why its group counts may add up to more (4.7b).
      parts.listHead = el("div", { class: "pr-list-head" });
      parts.notice = el("div", { class: "pr-notice-slot" });
      parts.confirm = el("div", { class: "pr-confirm-slot" });
      parts.bad = el("div", { class: "pr-bad-slot" });
      // C12 points 1-2: every removed translation counted, the texts that keep breaking with their help.
      parts.removals = el("div", { class: "pr-removals-slot" });
      // Language files that are not valid JSON (git conflict markers or a grammar error): each card holds its own fix.
      parts.broken = el("div", { class: "pr-broken-slot" });
      brokenShown = null;
      // The Failed translations card (owner, 2026-12-13): the report for an AI, made after every check.
      parts.failed = el("div", { class: "pr-failed-slot" });
      failedShown = null;
      // The Brief for AI Tool card: the texts for the developer's AI coding tool, their briefs and checked results.
      parts.handover = el("div", { class: "pr-handover-slot" });
      handoverShown = null;
      // Fix This Language: one guided button per language (rule fixes, then briefs, then the developer's Check Result).
      parts.guided = el("div", { class: "pr-guided-slot" });
      guidedShown = null;
      parts.plurals = el("div", { class: "pr-plurals-slot" });
      // The Long texts card: translations over the length limit, each with Accept This Text.
      parts.long = el("div", { class: "pr-long-slot" });
      // W9: Overview's Repairs needed card, drawn by its builder (root.SaropaOverviewParts.makeCard), kept per card id.
      parts.repairs = el("div", { class: "pr-repairs-slot" });
      parts.repairCards = {};
      // The Missing view: one line per language with Translate These, texts folded under each.
      parts.missing = el("section", { class: "pr-missing", "aria-label": t("problems.kind.missing"), hidden: true });
      parts.chips = kit.chips({ label: t("problems.chips.label"), items: [], onSelect: chipSelected });
      // The target of "[the totals above](here:pr-chips)" in the overlap line.
      kit.anchor(parts.chips.node, "pr-chips");
      parts.search = el("input", { type: "search", class: "pr-search", placeholder: t("problems.search.placeholder"),
        "aria-label": t("problems.search.label") });
      kit.listen(parts.search, "input", "problems mount: parts.search input", function () {
        view.search = parts.search.value.trim();
        draw();
      });
      parts.groupBy = el("select", { class: "pr-group-by", "aria-label": t("problems.group_by.label") }, [
        el("option", { value: "kind", text: t("problems.group_by.kind") }),
        el("option", { value: "language", text: t("problems.group_by.language") })
      ]);
      kit.listen(parts.groupBy, "change", "problems mount: parts.groupBy change", function () {
        view.groupBy = parts.groupBy.value === "language" ? "language" : "kind";
        remember();
        // Group ids change with the grouping, so the list starts again (the selection is kept).
        rebuildList();
        draw();
      });
      parts.tools = el("div", { class: "pr-tools" }, [parts.search, el("label", { class: "pr-group-label" }, [
        el("span", { text: t("problems.group_by.prefix") }), parts.groupBy])]);
      parts.toolbar = el("div", { class: "pr-toolbar" }, [parts.chips.node, parts.tools]);
      parts.filters = kit.filterChips({ items: [], onRemove: removeFilter });
      parts.lines = el("div", { class: "pr-lines" });
      parts.actions = el("div", { class: "pr-actions-bar kit-actions" });
      // Fix: the action buttons, chips and search floated between the cards with no title saying what they act
      // on. This heading starts the section they belong to.
      parts.listTitle = el("h3", { class: "pr-section-title", text: t("problems.list.title"), hidden: true });
      // Owner: the list of causes is "too detailed for a dashboard. Should expand for that level of detail". The causes,
      // their buttons and rows sit in one fold, closed by default, whose header says the totals in one line.
      parts.causes = kit.fold({ id: "fold.problems.causes", title: t("problems.list.title"), count: 0, class: "pr-causes" }); // 0 until the causes are counted: the header never exists without its pill
      // The known problems' own show or hide link (drawKnown), under the filters.
      parts.known = el("div", { class: "pr-known", hidden: true });
      // The action bar's run bar, question and result line (export, import, fix many, remove many, hide known) appear
      // here. Fix: this slot used to move into the top block, so Export for AI's progress and errors showed at the top
      // of the screen. It now stays directly under the action bar (style guide 7.14).
      parts.actionsSlot = kit.runSlot("actions");
      // The same for the top block's own buttons (drawHead keeps it in the block, or in its place without one) and
      // for the totals line's Remove, each under the button that started the run.
      parts.blockSlot = kit.runSlot("block");
      parts.totalsSlot = kit.runSlot("totals");
      // Keeps the open question and the notice line inside the card that owns them across redraws.
      placeConfirm = kit.confirmPlacer(function () { return holder; }, function () { return parts.confirm; });
      parts.stale = el("p", { class: "pr-stale kit-last-good-label", hidden: true });
      // The primary button sits under the headline, so it is in view without scrolling; the card about
      // the tool's own saved copies is secondary and comes after the list. "Last good check" leads.
      // Everything that is not the sentence, the Fix button and the groups lives behind the one History toggle (owner:
      // fewer controls at once). `more` holds the tools; `historyHost` holds the record of earlier problems.
      parts.historyBar = el("div", { class: "kit-actions pr-history-bar" });
      parts.historyHost = el("div", { class: "pr-history", hidden: true });
      parts.steps = el("div", { class: "pr-steps-host", role: "region", "aria-label": t("problems.history.steps_title") });
      parts.more = el("div", { class: "pr-more", hidden: true }, [
        // What is inside, in plain words, so nothing behind the toggle is a surprise.
        el("p", { class: "kit-muted pr-inside", text: t("problems.history.inside") }), parts.steps, parts.totals, parts.totalsSlot, parts.plurals, parts.long, parts.repairs, parts.toolbar,
        parts.filters.node, parts.known, parts.listHead, parts.bad, parts.missing]);
      parts.body = el("div", { class: "pr-body" }, [parts.stale, parts.head, parts.everything, parts.checker, parts.notice, parts.confirm, parts.broken, parts.guided, parts.handover, parts.failed, parts.removals, parts.historyBar, parts.more, parts.historyHost,
        parts.causes.node]);
      kit.append(parts.causes.body, [parts.actions, parts.actionsSlot, parts.lines]);
      parts.list = null;
      rebuildList();
      kit.append(holder, [parts.outdated, parts.state, parts.body]);
      firstNode = kit.firstCheck("list", ctx.frame() && ctx.frame().rechecking);
      parts.state.appendChild(firstNode.node);
      parts.body.hidden = true;
    }

    /** Make the grouped list (again, when the grouping changes); rows are keyed by id. */
    function rebuildList() {
      if (parts.list) { parts.list.node.remove(); }
      Object.keys(menus).forEach(function (id) { menus[id].destroy(); delete menus[id]; });
      parts.empty = kit.empty(t("problems.empty.filtered"), { label: t("problems.empty.clear"), onClick: clearFilters });
      parts.list = kit.groupedList({ label: t("problems.list.label"), selectable: true, groups: [], empty: parts.empty,
        // The maybe-used group is information with nothing to fix on this screen, so it starts closed.
        collapsed: [LABEL_GROUP, "unused:" + MAYBE_USED, "lang:" + MAYBE_USED], foldId: "problems",
        // Plan 5.3 (item 11): every group starts closed as a summary row with its count, spread and one gray action;
        // the reader's open or closed choice per group is remembered (foldId). Nothing opens by itself on a warning.
        closed: true,
        // Item 31: an open group shows 50 rows a page ("Showing 1-50 of N", Show More, Previous and Next), so
        // thousands of rows cost one page of nodes.
        paged: true,
        onSelect: function (ids) {
          selection = ids;
          openTickedSuggestions(ids);
          drawActions();
        } });
      // Fix: Missing moved behind the History toggle (parts.more), and inserting before it in parts.body threw in every
      // real browser, so the whole Problems screen stayed blank. The groups stay in view, last in the body, under the
      // action bar and its lines.
      parts.causes.body.appendChild(parts.list.node);
      // Anything that shows a row (a filter, a step, Edit from the top, a ticked suggestion) opens the fold first.
      const list = parts.list;
      ["reveal", "openRow"].forEach(function (name) {
        const inner = list[name];
        list[name] = function () { parts.causes.reveal(); return inner.apply(list, arguments); };
      });
    }

    /**
     * Open the card of every ticked suggestion to check (R-P14). Fix: Show as List and Select All ticked closed compact
     * rows, whose line shows only the kind, and "Accept {n} Ticked" then wrote suggestions nobody saw. A ticked
     * suggestion now shows its card (current text, suggestion, the line saying what to check); a row on a later page
     * opens as soon as that page is drawn, so the bulk Accept never writes a suggestion drawn closed.
     */
    function openTickedSuggestions(ids) {
      if (!parts.list || !state) { return; }
      ids.forEach(function (id) {
        const row = currentRow(id);
        // Only suggestions need reading before Accept; other ticked rows stay as compact as the reader left them.
        if (row && needsCheck(row)) { parts.list.openRow(id); }
      });
    }

    // ------------------------------------------------------------ user choices

    /** A chip click: one severity at a time, a second click on it shows everything again. */
    function chipSelected(id) {
      view.severity = view.severity === id ? null : id;
      draw();
    }

    /** A removed filter chip. */
    function removeFilter(id) {
      if (id === "locale") { view.locale = null; }
      if (id === "kind") { view.kind = null; }
      if (id === "severity") { view.severity = null; }
      if (id === "search") { view.search = ""; parts.search.value = ""; }
      if (id === "fix") { view.fix = null; }
      if (id === "step") { view.step = null; }
      draw();
    }

    /**
     * "Clear Filters": everything shows again. Fix: when only the known filter hid the rows, the button reset filters
     * that were not on and the list stayed empty (a dead button). With nothing else left to show, the known problems
     * are shown too, as their own link would.
     */
    function clearFilters() {
      view.severity = null;
      view.locale = null;
      view.kind = null;
      view.fix = null;
      view.step = null;
      view.search = "";
      parts.search.value = "";
      // Still nothing to list after clearing, but known problems are hidden: those are what the reader asked for.
      if (!shownRows().length && state && state.known && !view.showKnown) {
        view.showKnown = true;
        remember();
      }
      draw();
    }

    // ------------------------------------------------------------ drawing

    /** A new view model from the extension. */
    function update(next, tabCtx) {
      ctx = tabCtx || ctx;
      state = next || {};
      // An old link to the Issues screen asks for the History view once per sequence number.
      if (state.historyFocus && state.historyFocus.seq > lastHistorySeq) {
        lastHistorySeq = state.historyFocus.seq;
        view.history = true;
      }
      applyFocus();
      // A newer state can carry the asked-for language's own rows: check its known problems again.
      applyCauseFocus();
      draw();
    }

    /** The frame changed: only the first-check words follow it. */
    function frame(frameState) {
      if (firstNode && (!state || state.status === "not_checked")) {
        firstNode.update(frameState && frameState.rechecking);
      }
    }

    /** Apply a new focus request (a row to select, a filter) once per sequence number. */
    function applyFocus() {
      const focus = state.focus;
      if (!focus || !focus.seq || focus.seq <= lastFocusSeq) { return; }
      lastFocusSeq = focus.seq;
      // A row or filter asked for by name is in the list, not in the record.
      view.history = false;
      view.locale = focus.locale || null;
      view.kind = focus.kind || null;
      view.severity = focus.severity || null;
      // A row asked for by name must not stay hidden behind a fix or step filter set earlier.
      view.fix = null;
      view.step = null;
      view.search = "";
      parts.search.value = "";
      focusNote = null;
      const rows = (state.rows || []).filter(function (r) {
        if (focus.problemId) { return r.id === focus.problemId; }
        return focus.key ? r.key === focus.key && (!focus.locale || r.locale === focus.locale) : false;
      });
      // A known problem asked for by name is shown, not left hidden by the known filter.
      if (rows.some(function (r) { return r.known; })) { view.showKnown = true; }
      // The same for one language's cause (a count on Overview): that count includes known problems. Kept
      // until that language's own rows are here (applyCauseFocus), since a cut list may not hold them yet.
      causeFocus = focus.locale && focus.kind ? { locale: focus.locale, kind: focus.kind, severity: focus.severity || null } : null;
      applyCauseFocus();
      if ((focus.problemId || focus.key) && !rows.length) {
        focusNote = t("problems.focus.gone");
      }
      // A missing text is not in the grouped list: the Missing view opens its language at its page instead.
      const missingRow = rows.filter(isMissing)[0];
      missingFocus = missingRow ? missingRow.id : null;
      pendingSelect = rows.filter(function (r) { return !isMissing(r); }).map(function (r) { return r.id; });
    }

    /**
     * Show known problems when the asked-for cause has them. Fix (review): with the shared list cut short, the
     * first check of the cause focus saw none of that language's rows, so a cause made only of known problems
     * read "No problems match"; the check now runs again when the language's own rows arrive (loadLanguage).
     */
    function applyCauseFocus() {
      if (!causeFocus) { return; }
      // The person moved on to another language (or cleared the filter): the old request no longer applies.
      if (view.locale !== causeFocus.locale) { causeFocus = null; return; }
      const f = causeFocus;
      if ((state.rows || []).some(function (r) {
        return r.known && r.locale === f.locale && r.kind === f.kind && (!f.severity || r.severity === f.severity);
      })) { view.showKnown = true; }
      // The rows are complete for this language (an uncut list, or its own list arrived): nothing more to wait for.
      // Fix (review): rowsLocale is set while the language's list is still being read, which ended the wait
      // before the rows came; only a finished read (rowsCut known) counts now. A failed read ends the wait too:
      // no rows are coming, and the failure shows inline with Try Again (drawLines).
      const arrived = state.rowsLocale === f.locale && typeof state.rowsCut === "boolean";
      const failed = Boolean(state.rowsFailed && state.rowsFailed.locale === f.locale);
      if (!state.truncated || arrived || failed) { causeFocus = null; }
    }

    /** Draw everything from state and the view choices. */
    function draw() {
      if (!state || !holder) { return; }
      const status = state.status || "not_checked";
      drawState(status);
      blockPrimary = false;
      blockKind = null;
      parts.outdated.replaceChildren();
      if (status === "not_checked" || status === "unavailable") {
        drawOutdatedAlone();
        return;
      }
      drawHead(status);
      drawChecker();
      // No block took the out-of-date line: it stands alone at the top, so it is never lost on this tab.
      drawOutdatedAlone();
      drawHistoryBar();
      drawTotals(status);
      // The broken-file cards first: nothing below them can be trusted while a language file cannot be read.
      drawBrokenFiles();
      // Before the notice: an import or paste line names this card's slot, which must exist when the line is placed.
      drawEverything(status);
      drawGuided();
      drawHandover();
      drawFailed();
      drawNotice();
      drawPlurals();
      drawLong();
      drawRepairs();
      drawBad();
      drawRemovals();
      drawChips();
      drawFilters();
      drawKnown();
      drawListHead(status);
      drawLines();
      loadEverything();
      loadLanguage();
      // Nothing to list: the green headline says so; the chips, search and list step aside. Fix (item 9): a failed
      // check with no earlier list drew zero chips and "No problems match. Clear Filters" under the failure, as if
      // the filters hid something; with no rows to show, the list's parts step aside too.
      const clean = status === "success" || (status === "failed" && !state.stale);
      parts.toolbar.hidden = clean;
      parts.tools.hidden = clean;
      parts.filters.node.hidden = clean || parts.filters.node.hidden;
      parts.list.node.hidden = clean;
      // The section's title and the known link leave with the list they belong to.
      parts.listTitle.hidden = clean;
      parts.causes.node.hidden = clean;
      parts.known.hidden = clean || !state.known;
      // A clean result has no missing texts either; drawList() shows the Missing view again when needed.
      parts.missing.hidden = true;
      if (!clean) {
        drawList();
      }
      drawActions();
      drawHistory();
      // The slots of the cards exist now: the question and the notice go into their own card.
      placeNotice(state.notice || null);
      drawConfirm();
    }

    /** The whole-tab states: first check, not available, failed (with the last good list below). */
    function drawState(status) {
      parts.state.replaceChildren();
      firstNode = null;
      if (status === "not_checked") {
        firstNode = kit.firstCheck("list", ctx.frame() && ctx.frame().rechecking);
        parts.state.appendChild(firstNode.node);
        parts.body.hidden = true;
        return;
      }
      if (status === "unavailable") {
        const u = state.unavailable || {};
        parts.state.appendChild(kit.unavailable({ title: u.title, why: u.why,
          // W9: the action may name its command's argument (openScreen's tab: Translate or Languages).
          action: u.action ? { label: u.action.label, onClick: function () { ctx.command(u.action.command, u.action.arg); } } : null }));
        parts.body.hidden = true;
        return;
      }
      parts.body.hidden = false;
      if (status === "failed") {
        const e = state.error || {};
        // Fix (item 9): the failure card had no way to try again in it (style guide 4, Failed: "Try Again"); it now
        // runs the check again, the same request as the header's Refresh, shown at once by the header's spinner.
        parts.state.appendChild(kit.failure(Object.assign(kit.causeProps(e, ctx, { line: e.line, fix: e.fix }),
          { log: e.log, onOpenLog: e.logRef ? function () { ctx.openRef(e.logRef); } : null,
            retry: { label: t("problems.line.try_again"), onClick: function () { ctx.send({ type: "refresh" }); } } })));
      }
      // Under a failure the rows are the last good check: said above them, so they are not taken as new.
      parts.stale.hidden = !(status === "failed" && state.stale);
      parts.stale.replaceChildren();
      if (status === "failed" && state.stale) {
        parts.stale.appendChild(kit.relTime(state.checkedAt, "kit.state.last_good"));
      }
    }

    // ------------------------------------------------------------ the top block (plan 4.7b, 5.7)

    /**
     * The reason repair writes are off, or null: this window is older than the installed version (item 28), or the
     * last check failed. Fix: under a failed check the rows are the last good list, and a blue Fix wrote repairs from
     * those stale rows; Fix and Accept now stay off, with this reason as their tip, until a check finishes.
     */
    function writeOff() {
      if (isOutdated()) { return state.outdated.text; }
      if (state.status === "failed") { return t("problems.failed.writes_off"); }
      return null;
    }

    /** True when this window is older than the installed version (item 28): Reload Window is then the one blue button. */
    function isOutdated() {
      return Boolean(state.outdated && state.outdated.text);
    }

    /**
     * True when a block's or headline's own button may be the tab's blue primary. Not in an out-of-date window (Reload
     * Window leads). An open question no longer demotes it: a button never changes look because another prompt is
     * open (owner rule); its click simply replaces the open question with its own.
     */
    function mayLead() {
      // The simple top's Fix N Problems is the one blue button, so a step button inside History stays gray.
      return !writeOff() && !simpleLead;
    }

    /**
     * True when an open confirmation asks exactly what a button would do (the same label): the bar owns that act, so
     * the button is left out rather than shown twice (Remove Unused drew its label in both places).
     */
    function confirmOwns(label) {
      return Boolean(state.confirm && state.confirm.action === label);
    }

    /**
     * The out-of-date sentence with Reload Window, the tab's only blue button while it holds (item 28). Inside the
     * block it is a plain line (the block has the marker); alone it carries its own warning marker.
     */
    function outdatedLine(alone) {
      const node = el("div", { class: "pr-outdated", role: "alert" }, [
        alone ? kit.icon("warning", { tone: "warn" }) : null,
        el("span", { class: "pr-outdated-text", text: state.outdated.text }),
        kit.primary(t("problems.outdated.reload"), function () { ctx.command("workbench.action.reloadWindow"); }, { icon: "refresh" })]);
      return alone ? kit.statusFrame(node, "attention") : node;
    }

    /**
     * The checker-updated note (owner request): the checker was updated since the last check, and this check judged every
     * text again, so the list may differ although no file changed. Neutral info with no button: the automatic check
     * already does the re-judging, so there is nothing to fix. It is drawn only while the result says the checker
     * changed (state.checkerUpdated); a newer check clears it.
     */
    function drawChecker() {
      parts.checker.replaceChildren();
      if (!state.checkerUpdated) { return; }
      // Neutral info (UI_STYLE_GUIDE 7.11): nothing here needs a fix, because the automatic check already judged every
      // text again. So no warning marker, no attention state and no button; one neutral frame is the one status signal.
      parts.checker.appendChild(kit.statusFrame(el("section", { class: "pr-block", "aria-label": t("problems.checker.note") }, [
        el("p", { class: "pr-explain", text: t("problems.checker.note") })]), "neutral"));
    }

    /** The out-of-date line on its own, when no block holds it (the screen header hides its copy on this tab). */
    function drawOutdatedAlone() {
      if (!state.outdated || blockKind) { return; }
      parts.outdated.appendChild(outdatedLine(true));
      blockPrimary = true;
    }

    /** One text's identity: language file, text ID and language. */
    function textKey(r) {
      return [r.resource, r.key, r.locale].join("\u001f");
    }

    /** The rows of some ids, in the state's order. */
    function rowsOfIds(ids) {
      const wanted = {};
      ids.forEach(function (id) { wanted[id] = true; });
      return (state.rows || []).filter(function (r) { return wanted[r.id]; });
    }

    /** Rows grouped by text, in the order each text first appears. */
    function textsOf(rows) {
      const order = [];
      const by = {};
      rows.forEach(function (r) {
        const k = textKey(r);
        // A text seen first opens its list; later rows of the same text join it.
        if (!by[k]) { by[k] = []; order.push(k); }
        by[k].push(r);
      });
      return order.map(function (k) { return by[k]; });
    }

    /** Every row id of a row's text (Accept writes the whole text, so it leaves the path at once). */
    function textIds(row) {
      const k = textKey(row);
      return (state.rows || []).filter(function (r) { return textKey(r) === k; }).map(function (r) { return r.id; });
    }

    /** A step of the path by id, or null. */
    function stepOf(id) {
      return state.path ? state.path.steps.find(function (s) { return s.id === id; }) || null : null;
    }

    /** A step's name: the broken path's own three, else the warning kind's name ("other" for the rest). */
    function stepName(level, id) {
      if (level === "broken") { return t("problems.step." + id); }
      return id === "other" ? t("problems.step.other") : t("problems.kind." + id);
    }

    /**
     * The button that hands a row to a person who reads the language: it opens For Translators, where the row's hand tools
     * (Edit, It's Fine, Allow This Difference, Add to Glossary, Check Meaning) are. Null for a row with none. It is the
     * fix of a row that has no rule fix and no other button: a row never says "no fix" without a way on.
     */
    function translatorsButton(row) {
      if (!row.translatorActions || !row.translatorActions.length) { return null; }
      const button = kit.button({ label: t("problems.translators.open"), kind: "secondary", icon: "account", busyOnClick: false,
        ariaLabel: t("problems.button.aria", { action: t("problems.translators.open"), row: rowLabel(row) }), onClick: openTranslators });
      button.dataset.row = row.id;
      button.dataset.act = "translators";
      return button;
    }

    /** Opens the For Translators tab: the manual tools for a person who reads the language (a click, never automatic). */
    function openTranslators() {
      ctx.send({ type: "switchTab", tab: "translators" });
    }

    /** The row of a text the walk-through shows: the suggestion to check, the row without a fix, else the first. */
    function leadRow(stepId, rows) {
      if (stepId === "check") { return rows.find(needsCheck) || rows[0]; }
      if (stepId === "hand") { return rows.find(function (r) { return !r.repair; }) || rows[0]; }
      return rows[0];
    }

    /**
     * A step's button. The current step's is the tab's one primary (gray while the window is out of date, since Reload
     * Window is then the only blue button); other steps get a gray Start. Fix by rule writes at once (backup and Undo);
     * the other steps open the walk-through. Writes are off, with the reason as their tip, in an out-of-date window.
     */
    function stepButton(path, step, lead) {
      const off = writeOff();
      const n = step.texts;
      if (step.id === "rule") {
        // "from" keeps the run bar and result in the block that holds this button (style guide 7.14).
        const run = function () { ctx.op("fix", { ids: step.ids, from: "block" }); };
        // While rows are being written the button is off: the run bar says why and offers Stop.
        const opts = { icon: "wrench", disabled: Boolean(off) || Boolean((state.busy || []).length), title: off || t("problems.button.fix_tip") };
        const label = lead ? tp("problems.primary.fix_rule", n) : startLabel(path, step);
        // An open confirmation owns the primary (item 8): the step button turns gray meanwhile.
        return lead && mayLead() ? kit.primary(label, run, opts) : kit.button(Object.assign({ label: label, onClick: run }, opts));
      }
      // The hand step's Edit moved to For Translators; only held rows keep an Edit here. A step with none of them has
      // nothing to walk through, so its button opens that tab, the one place the hand tools are.
      if (step.id === "hand" && !rowsOfIds(step.ids).some(function (r) { return r.actions.indexOf("edit") >= 0; })) {
        const label = lead ? t("problems.translators.open") : startLabel(path, step);
        const opts = { icon: "account", busyOnClick: false,
          ariaLabel: lead ? null : t("problems.step.start_aria", { step: stepName(path.level, step.id) }) };
        return lead && mayLead() ? kit.primary(label, openTranslators, opts) : kit.button(Object.assign({ label: label, onClick: openTranslators }, opts));
      }
      const open = function () {
        // anchors: the rows last acted on from inside this walk (noteWalkClick), so a line from one of them stays in
        // the block after the row was written away; a fresh walk starts with none.
        walk = { level: path.level, step: step.id, index: 0, anchors: [] };
        draw();
      };
      const label = !lead ? startLabel(path, step) : step.id === "check" ? tp("problems.primary.check_plurals", n)
        : step.id === "hand" ? tp("problems.step.hand_first", n) : tp("problems.step.check_texts", n);
      const opts = { icon: lead ? "eye" : null, busyOnClick: false,
        // Many Start buttons: each names its step to a screen reader.
        ariaLabel: lead ? null : t("problems.step.start_aria", { step: stepName(path.level, step.id) }) };
      // Gray in an out-of-date window or while a confirmation bar holds the primary (item 8).
      return lead && mayLead() ? kit.primary(label, open, opts) : kit.button(Object.assign({ label: label, onClick: open }, opts));
    }

    /** A later step's button: "Start Step 2". Fix: a bare "Start" did not say what it starts. */
    function startLabel(path, step) {
      return t("problems.step.start", { step: kit.number(path.steps.indexOf(step) + 1) });
    }

    /** One line of the step list: number, name, count, and Now, Done or its gray Start Step button. */
    function stepLine(path, step, index, current) {
      const hint = path.level === "broken" ? t("problems.step." + step.id + "_hint") : "";
      const tail = step.texts === 0
        // A finished step: a plain check icon and Done (no color: nothing is wrong).
        ? [kit.icon("check"), el("span", { class: "pr-step-done", text: t("problems.step.done") })]
        : current ? [el("span", { class: "pr-step-now", text: t("problems.step.now") })]
        : [hint ? el("span", { class: "kit-muted pr-step-hint", text: hint }) : null, stepButton(path, step, false)];
      return el("li", { class: "pr-step" + (current ? " is-current" : "") }, [
        el("span", { class: "pr-step-num", text: kit.number(index + 1) }),
        el("span", { class: "pr-step-name", text: stepName(path.level, step.id) }),
        el("span", { class: "pr-step-count", text: kit.number(step.texts) })].concat(tail));
    }

    /** "After step 1: 90 left (57 to check, 33 by hand)." for the current step. */
    function afterLine(path, current, position) {
      const rest = path.left - current.texts;
      if (rest <= 0) { return t("problems.path.after_none", { step: kit.number(position) }); }
      const bits = [];
      // The broken path names what each later step holds; the warnings path says the number only.
      if (path.level === "broken") {
        path.steps.forEach(function (s, i) {
          if (i + 1 > position && s.texts && s.id !== "rule") { bits.push(t("problems.path.part." + s.id, { count: kit.number(s.texts) })); }
        });
        if (path.unlisted) { bits.push(t("problems.path.part.unlisted", { count: kit.number(path.unlisted) })); }
      }
      return bits.length ? t("problems.path.after", { step: kit.number(position), left: kit.number(rest), parts: bits.join(", ") })
        : t("problems.path.after_plain", { step: kit.number(position), left: kit.number(rest) });
    }

    /**
     * Show a step as a ticked list (plan 4.7b "Show as List"): the list keeps only that step's rows, all ticked, so
     * the bulk bar names the number ("Accept 57 Ticked"). This is the route for many texts at once. The ticking opens
     * the card of every suggestion (openTickedSuggestions), so each before and after is on screen before Accept.
     */
    function showAsList(path, step) {
      const ids = {};
      step.ids.forEach(function (id) { ids[id] = true; });
      view.step = { level: path.level, id: step.id, ids: ids };
      walk = null;
      pendingSelect = rowsOfIds(step.ids).filter(function (r) { return !isMissing(r); }).map(function (r) { return r.id; });
      draw();
    }

    /**
     * The walk-through (plan 4.7b): one text at a time, "3 of 57", the row's full card with its buttons (the step's
     * own action blue: Accept on step 2, Edit on step 3, It's Fine on a warning), Previous and Next, Show as List and
     * Close. Returns null when the step has no text left, which ends the walk.
     */
    function walkView(path) {
      const step = stepOf(walk.step);
      const texts = step ? textsOf(rowsOfIds(step.ids)) : [];
      if (!texts.length) {
        walk = null;
        return null;
      }
      // A text written away leaves the list; the index stays, so the next text takes its place.
      walk.index = Math.max(0, Math.min(walk.index, texts.length - 1));
      const rows = texts[walk.index];
      walkIds = rows.map(function (r) { return r.id; });
      // In an out-of-date window Reload Window is the only blue button, and an open confirmation bar owns the primary,
      // so no row button leads then.
      const lead = !mayLead() ? null : walk.step === "check" ? "accept" : walk.step === "hand" ? "edit" : "fine";
      const main = leadRow(walk.step, rows);
      const move = function (by) {
        return function () {
          walk.index += by;
          draw();
        };
      };
      const nav = el("div", { class: "pr-walk-nav kit-actions" }, [
        kit.button({ label: t("problems.walk.previous"), icon: "arrow-left", disabled: walk.index === 0, busyOnClick: false, onClick: move(-1) }),
        kit.button({ label: t("problems.walk.next"), icon: "arrow-right", disabled: walk.index >= texts.length - 1, busyOnClick: false, onClick: move(1) }),
        kit.button({ label: t("problems.walk.list"), icon: "list-flat", busyOnClick: false, onClick: function () { showAsList(path, step); } }),
        kit.button({ label: t("problems.walk.close"), busyOnClick: false, onClick: function () { walk = null; draw(); } })]);
      return el("div", { class: "pr-walk" }, [
        el("p", { class: "pr-walk-title", text: t("problems.walk.position", { step: stepName(path.level, walk.step),
          index: kit.number(walk.index + 1), count: kit.number(texts.length) }) }),
        // Fix: every row of the text left the list (walkIds) but only the lead row was drawn here, so the text's other
        // problems vanished from the screen. Each row is drawn; only the lead row's step action is blue.
        el("div", { class: "pr-walk-rows" }, rows.map(function (r) { return rowContent(r, { lead: r === main ? lead : null }); })),
        nav,
        el("p", { class: "kit-muted pr-walk-note", text: walkNote(path, main) })]);
    }

    /**
     * The walk-through's note under its buttons, chosen from the buttons the shown row really has. Fix: the hand and
     * warning notes named It's Fine, which held rows and rows of some checks do not offer, so the note pointed at a
     * button that was not there.
     */
    function walkNote(path, row) {
      if (path.level === "broken" && walk.step === "check") { return t(WALK_NOTES.check); }
      const fine = rowOffers(row, "fine");
      const edit = rowOffers(row, "edit");
      // Both buttons: the step's own note (Edit first on step 3, It's Fine first on a warning).
      if (fine && edit) { return t(WALK_NOTES[path.level === "broken" ? walk.step : "warning"]); }
      if (edit) { return t("problems.walk.note_edit"); }
      if (fine) { return t("problems.walk.note_fine"); }
      // Neither: a text written in code opens its place; any other text has its hand tools on For Translators.
      return row.kind === IN_CODE ? t("problems.walk.note_open") : t("problems.walk.note_translators");
    }

    /**
     * The critical block with the guided path (plan 4.7b, 5.7): first under the tab strip, one marker (its edge and one
     * icon; the title in the normal color), the title with its number and unit, the current step's button beside it,
     * progress, the steps, what is left after this step, and the Undo line. Another chip shrinks it to one line; the
     * walk-through replaces the step list. Null without a path.
     */
    function pathBlock() {
      const path = state.path;
      if (!path) { return null; }
      const broken = path.level === "broken";
      const steps = path.steps;
      const current = steps.find(function (s) { return s.texts > 0; }) || null;
      const position = current ? steps.indexOf(current) + 1 : steps.length;
      // A walk on a step that is gone (or of the other level) ends.
      if (walk && (walk.level !== path.level || !stepOf(walk.step) || !stepOf(walk.step).texts)) { walk = null; }
      const title = tp(broken ? "problems.block.broken" : "problems.block.warning", path.left, { count: kit.number(path.left) });
      const progress = t(broken ? "problems.block.fixed" : "problems.block.checked",
        { done: kit.number(path.done), total: kit.number(path.total), left: kit.number(path.left) });
      // Another chip chosen: the block stays (the whole project), as one line keeping its button (screenshot 7).
      const compact = Boolean(view.severity && view.severity !== path.level);
      const walking = walk && !compact ? walkView(path) : null;
      const meta = compact || walking
        // The separator leads the line, since it follows the title on the same line.
        ? el("span", { class: "pr-block-meta kit-muted", text: " · " + t("problems.block.position", { step: kit.number(position), steps: kit.number(steps.length) }) + " · " + progress })
        : null;
      const children = [el("div", { class: "pr-block-head" }, [
        kit.icon(broken ? "error" : "warning", { tone: broken ? "bad" : "warn" }),
        el("h2", { class: "pr-block-title" }, [el("span", { text: title }), meta]),
        // In the walk-through the step's own row button leads; the step button gives way to it.
        current && !walking ? stepButton(path, current, true) : null])];
      // Only the out-of-date window has its sentence here (the failed check never draws this block).
      if (isOutdated()) { children.push(outdatedLine(false)); }
      if (!compact) {
        if (walking) {
          children.push(walking);
        } else {
          children.push(el("p", { class: "pr-block-cost" }, [el("span", { text: t(broken ? "problems.block.broken_cost" : "problems.block.warning_cost") }),
            el("span", { class: "pr-block-progress kit-muted", text: progress })]));
          children.push(el("ol", { class: "pr-steps" }, steps.map(function (s, i) { return stepLine(path, s, i, s === current); })));
          if (current) { children.push(el("p", { class: "pr-block-after", text: afterLine(path, current, position) })); }
          // Texts the check counted but did not list are in no step yet; the line says how they are reached.
          if (path.unlisted) { children.push(el("p", { class: "kit-muted", text: tp("problems.block.unlisted", path.unlisted, { count: kit.number(path.unlisted) }) })); }
          // What Fix is, before the click (R-P11), beside the button it explains.
          if (current && current.id === "rule") { children.push(el("p", { class: "kit-muted pr-explain", text: t("problems.primary.explain") })); }
        }
        // The fix's run bar, result line and Undo appear here, in the block that started them.
        children.push(parts.blockSlot);
      }
      blockKind = path.level;
      blockPrimary = true;
      return kit.statusFrame(el("section", { class: "pr-block", "aria-label": title }, children), broken ? "problem" : "attention");
    }

    /**
     * Nothing broken or doubtful left, but missing or unused texts: the block has one step (plan 4.7b), Translate
     * (opens the Translate tab) or Remove (asks inline, keeps a backup). Null when neither applies.
     */
    function oneStepBlock() {
      const totals = state.totals || {};
      const unused = (state.rows || []).filter(function (r) { return r.actions.indexOf("removeUnused") >= 0; });
      let title = null;
      let button = null;
      // Gray in an out-of-date window, and while a confirmation bar holds the tab's primary (item 8).
      const off = !mayLead();
      if (totals.missing) {
        title = tp("problems.totals.missing", totals.missing, { count: kit.number(totals.missing) });
        const go = function () { ctx.command("saropaTranslate.openScreen", "translate"); };
        const label = tp("problems.block.translate", totals.missing, { count: kit.number(totals.missing) });
        // W10 (UX redesign 7.5): this only opens the Translate home, where the run starts, so it is a text link and
        // never this tab's blue button (each tab's blue button acts on its own list).
        button = kit.button({ label: label, kind: "link", icon: "arrow-right", busyOnClick: false, onClick: go });
        blockKind = "missing";
      } else if (totals.unused && unused.length) {
        title = tp("problems.totals.unused", totals.unused, { count: kit.number(totals.unused) });
        const remove = function () { removeUnused(unused.map(function (r) { return r.id; }), "block"); };
        const label = tp("problems.primary.remove_unused", unused.length);
        // The open question asks this very removal: its bar owns the button, so the label is not drawn twice.
        button = confirmOwns(label) ? null : off ? kit.button({ label: label, icon: "trash", onClick: remove }) : kit.primary(label, remove, { icon: "trash" });
        blockKind = "unused";
      } else {
        return null;
      }
      blockPrimary = true;
      const children = [el("div", { class: "pr-block-head" }, [kit.icon("warning", { tone: "warn" }),
        el("h2", { class: "pr-block-title" }, [el("span", { text: title })]), button])];
      // Only the out-of-date window has its sentence here (a failed check never draws this block).
      if (isOutdated()) { children.push(outdatedLine(false)); }
      children.push(parts.blockSlot);
      return kit.statusFrame(el("section", { class: "pr-block", "aria-label": title }, children), "attention");
    }

    /**
     * The top of the tab: the critical block when something is left to do (it keeps an open editor's focus across
     * the redraw), else the headline. The block's run slot stays in the top part when no block holds it, so a result
     * or Undo of a block button is never lost.
     */
    function drawHead(status) {
      walkIds = [];
      headHost = parts.head;
      simpleLead = false;
      parts.steps.replaceChildren();
      // The default top: one sentence and the one Fix button. The step list, progress, walk-through and held-text headlines
      // are not dropped: with History open they are drawn in its panel, under "Steps and counts" (owner: hide nothing).
      if (status === "attention" && state.fixAll !== undefined && drawSimpleHead()) {
        if (view.history) {
          headHost = parts.steps;
          drawOldHead(status);
        } else {
          walk = null;
        }
        return;
      }
      drawOldHead(status);
    }

    /** The step-by-step top (guided path, one-step block, headline) drawn into headHost: the top itself, or History's panel. */
    function drawOldHead(status) {
      if (status === "attention") {
        const active = root.document.activeElement;
        const editing = active && headHost.contains(active) && active.classList
          && (active.classList.contains("pr-edit-input") || active.classList.contains("pr-bar-input")) ? active : null;
        const caret = editing && typeof editing.selectionStart === "number" ? [editing.selectionStart, editing.selectionEnd] : null;
        const block = pathBlock() || oneStepBlock();
        if (block) {
          headHost.replaceChildren(block);
          // A one-line block holds no run slot: the slot goes under it, so a result is never lost.
          if (!headHost.contains(parts.blockSlot)) { headHost.appendChild(parts.blockSlot); }
          // The editor node is kept across redraws; moving it drops focus, so it is given back.
          if (editing && holder.contains(editing) && editing.focus) {
            editing.focus();
            if (caret && editing.setSelectionRange) { editing.setSelectionRange(caret[0], caret[1]); }
          }
          return;
        }
      }
      walk = null;
      drawHeadline(status);
      // No block: what its buttons started (a fix that cleared the last broken text) stays where the block was.
      headHost.appendChild(parts.blockSlot);
    }

    /**
     * The simple top (owner: "N problems, M can be fixed now" and the one Fix button). The sentence counts the texts the list
     * shows; the button is the tab's one blue button and does only rule-based work (no model). What it will change is on its
     * tooltip and in the line under it, before the click. With nothing a rule can fix, the sentence says what is left to do
     * by hand and offers Retranslate on the rows that need it. Returns false while the model has no counts to say.
     */
    function drawSimpleHead() {
      const view_ = state.fixAll || null;
      // Texts not translated yet are the Translate screen's job, said once as a link below; they are no "problem" here.
      const shown = (state.rows || []).filter(function (r) { return !r.known && r.kind !== MAYBE_USED && !isMissing(r); });
      // Fix: with the list cut short (truncated) or trimmed for the screen, this counted only the rows sent, so
      // a project with 7,354 broken texts read "1,500 problems". The check's own totals are exact.
      const totals = state.totals || {};
      const total = state.truncated || state.rowsTrimmed ? (totals.broken || 0) + (totals.warnings || 0) : textCount(shown);
      if (!total && !view_) { return false; }
      const fixable = view_ ? view_.count : 0;
      const line = fixable
        ? tp("problems.simple.line", total, { count: kit.number(total), fixable: kit.number(fixable) })
        : tp("problems.simple.line_none", total, { count: kit.number(total) });
      const children = [kit.headline({ tone: state.totals && state.totals.broken ? "bad" : "warn", title: line })];
      if (fixable) {
        const off = writeOff();
        const label = tp("problems.fixall.button", fixable, { count: kit.number(fixable) });
        const preview = fixPreview(view_);
        const run = function () {
          // The click is the tool's yes for the removals where the host issues a token; otherwise the question asks first.
          if (view_.token) {
            ctx.confirm(view_.token);
            return;
          }
          ctx.op("fixAll");
        };
        // A running flow would collide with this write: the button waits and the sentence under it says so.
        const waits = state.flowRunning || null;
        // Fix All, when offered, is the tab's one blue button (style guide 5.2); this one is then gray.
        const second = Boolean(state.everything && state.everything.offer);
        const button = confirmOwns(label) ? null
          : mayLead() && !second ? kit.primary(label, run, { icon: "wrench", title: off || waits || preview,
            disabled: Boolean(off) || Boolean(waits) || Boolean((state.busy || []).length) })
            : kit.button({ label: label, icon: "wrench", onClick: run, title: off || waits || preview, disabled: Boolean(waits) });
        if (button) { children.push(el("div", { class: "kit-actions" }, [button])); }
        children.push(el("p", { class: "kit-muted pr-explain", text: preview }));
        if (state.flowRunning) { children.push(el("p", { class: "kit-muted", text: state.flowRunning })); }
        blockPrimary = true;
        simpleLead = true;
      }
      children.push(kit.runSlot("fixall-problems"));
      const missing = (state.totals && state.totals.missing) || 0;
      if (missing) {
        // Only opens Translate, where the owner starts a run: a text link, never a second blue button.
        children.push(el("div", { class: "kit-actions" }, kit.button({ label: tp("problems.block.translate", missing, { count: kit.number(missing) }),
          kind: "link", icon: "arrow-right", busyOnClick: false, onClick: function () { ctx.command("saropaTranslate.openScreen", "translate"); } })));
      }
      if (isOutdated()) { children.push(outdatedLine(false)); }
      parts.head.replaceChildren(kit.statusFrame(el("section", { class: "pr-block", "aria-label": line }, children),
        state.totals && state.totals.broken ? "problem" : "attention"));
      if (!parts.head.contains(parts.blockSlot)) { parts.head.appendChild(parts.blockSlot); }
      blockKind = null;
      return true;
    }

    /**
     * What Fix N Problems changes, naming only the parts it has. Fix: the line listed every part with its count, so
     * it read "removes 0 unused texts and 0 bad saved translations, and makes 0 project file fixes".
     */
    function fixPreview(v) {
      const parts = [["rules", "problems.fixall.part.rules"], ["reverts", "problems.fixall.part.reverts"], ["unused", "problems.fixall.part.unused"],
        ["bad", "problems.fixall.part.bad"], ["files", "problems.fixall.part.files"]].filter(function (p) { return v[p[0]]; })
        .map(function (p) { return tp(p[1], v[p[0]], { count: kit.number(v[p[0]]) }); });
      return t("problems.fixall.preview_parts", { parts: parts.join(" ") });
    }

    /** The one History toggle under the top: it opens the record of earlier problems and the tools (filters, export). */
    function drawHistoryBar() {
      parts.historyBar.replaceChildren(kit.button({ label: view.history ? t("problems.history.hide") : t("problems.history.show"),
        kind: "link", icon: view.history ? "chevron-down" : "chevron-right", busyOnClick: false, title: t("problems.history.inside"),
        onClick: function () { view.history = !view.history; draw(); } }));
      parts.more.hidden = !view.history;
    }

    /**
     * The record of earlier problems (Open, Back Again, Fixed, Ignored) drawn by the Issues screen's own code, built once
     * and fed the embedded state. Its buttons send their ops with a "history:" prefix, which the extension routes to it.
     */
    function drawHistory() {
      parts.historyHost.hidden = !view.history;
      if (!view.history || !state.history || !root.SaropaIssuesPart) { return; }
      const hctx = Object.assign(Object.create(ctx), {
        op: function (name, args) { return ctx.op("history:" + name, args); },
        // The embedded record keeps its own view choices in memory only: this tab's stored choices are its own.
        ui: { get: function () { return null; }, set: function () {} }
      });
      if (!historyPart) {
        historyPart = root.SaropaIssuesPart.create({ embedded: true });
        historyPart.mount(parts.historyHost, hctx);
      }
      historyPart.update(state.history, hctx);
    }

    /** The headline: the clean verdict, or the worst kind's verdict when no block applies; nothing under a failure. */
    function drawHeadline(status) {
      headHost.replaceChildren();
      if (status === "failed") { return; }
      const totals = state.totals || {};
      // Green only when nothing is left, or nothing is left in the one language filtered to; a search or
      // a chip that matches nothing is "No problems match" in the list, never "Nothing broken".
      const onlyLanguage = view.locale && !view.severity && !view.kind && !view.search;
      if (status === "success" || (onlyLanguage && !shownCountTotal())) {
        const title = view.locale ? t("problems.head.clean_in", { language: languageName(view.locale) }) : t("problems.head.clean");
        // The clean detail carries no language count: the language list below already says how many there are.
        headHost.appendChild(kit.headline({ tone: "ok", title: title,
          detail: tp("problems.head.clean_detail", totals.languages || 0) }));
        // "Nothing broken in German" links to the other languages (plan 7.5).
        if (view.locale) {
          headHost.appendChild(kit.button({ label: t("problems.head.other_languages"), kind: "secondary", busyOnClick: false, onClick: function () {
            view.locale = null;
            draw();
          } }));
        }
        return;
      }
      // Fix (item 4): with only held, code-only or maybe-used rows left every total is 0, and the fallback below said
      // a yellow "Some texts are unused" with "No safe fixes here" under it. Those rows get their own headline.
      if (!totals.broken && !totals.warnings && !totals.missing && !totals.unused && outsideHeadline(totals)) { return; }
      const worst = totals.broken ? ["broken", totals.broken] : totals.warnings ? ["warning", totals.warnings]
        : totals.missing ? ["missing", totals.missing] : ["unused", totals.unused || 0];
      headHost.appendChild(kit.headline({
        // The title is the verdict only: every count lives on the chips just below, so none is repeated here.
        tone: SEVERITY_TONES[worst[0]], title: tp("problems.head." + worst[0], worst[1])
      }));
    }

    /**
     * The headline when only rows outside the chips' totals are left (item 4), branched on their kind, worst first:
     * held texts (yellow, named, with Edit on the first one), texts written in code (yellow, named, with Open in Code
     * on the first one), else uncertain unused texts (neutral: nothing on this tab can clear them). Each button is
     * the tab's one primary, so the action bar adds none. Returns false when no such row is left.
     */
    function outsideHeadline() {
      const rows = (state.rows || []).filter(function (r) { return view.showKnown || !r.known; });
      const held = rows.filter(function (r) { return r.kind === HELD; });
      const code = rows.filter(function (r) { return r.kind === IN_CODE; });
      const maybe = rows.filter(function (r) { return r.kind === MAYBE_USED; });
      if (held.length) {
        const n = textCount(held);
        const first = held[0];
        const label = tp("problems.step.hand_first", n, { count: kit.number(n) });
        // Edit opens the first held text's field in its card; its group starts closed, so the row is revealed too.
        const edit = function () {
          const row = currentRow(first.id) || first;
          rowAction(row, "edit");
          parts.list.reveal(row.id);
          focusForm(row.id);
        };
        appendOutside(tp("problems.head.held", n, { count: kit.number(n) }), "warn",
          mayLead() ? kit.primary(label, edit, { icon: "edit", busyOnClick: false }) : kit.button({ label: label, icon: "edit", busyOnClick: false, onClick: edit }));
        return true;
      }
      if (code.length) {
        const first = code[0];
        const label = tp("problems.head.code_first", code.length, { count: kit.number(code.length) });
        // The row's one action: its place in code, where the text is moved into the English translation file.
        const open = function () { if (first.where[0]) { ctx.openRef(first.where[0].ref); } };
        appendOutside(tp("problems.head.code", code.length, { count: kit.number(code.length) }), "warn",
          mayLead() ? kit.primary(label, open, { icon: "go-to-file", busyOnClick: false }) : kit.button({ label: label, icon: "go-to-file", busyOnClick: false, onClick: open }));
        return true;
      }
      if (maybe.length) {
        // Neutral information (style guide 7.11): nothing here can clear it, so no warning icon and no button.
        appendOutside(t("problems.head.maybe_used"), "info", null);
        return true;
      }
      return false;
    }

    /** One outside-the-totals headline, and its button beside it (the tab's one primary when blue). */
    function appendOutside(title, tone, button) {
      headHost.appendChild(kit.headline({ tone: tone, title: title }));
      if (button) {
        headHost.appendChild(el("div", { class: "kit-actions" }, [button]));
        blockPrimary = true;
      }
    }

    /** The count of one group kind the check lists outside the chips' totals (texts in code, held texts), or 0. */
    function outsideCount(kind) {
      const g = (state.groups || []).find(function (x) { return x.kind === kind; });
      return g ? g.count : 0;
    }

    /**
     * The totals (plan 4.7b requirement 1): one line per kind in its own unit, the same names as the chips, and the
     * note on how texts are counted. No grand total: unused counts English texts, the others texts in a language,
     * so a sum would mean nothing. They describe the whole project and never change with the chips.
     */
    function drawTotals(status) {
      parts.totals.replaceChildren();
      // Nothing to count (clean), or the failure card leads: the totals stay out of the way.
      if (status === "success" || status === "failed") { return; }
      const totals = state.totals || {};
      const lines = [];
      // The kind the top block states is not said again here (one fact once per screen).
      if (totals.broken && blockKind !== "broken") { lines.push(el("p", { class: "pr-total", text: tp("problems.totals.broken", totals.broken, { count: kit.number(totals.broken) }) })); }
      if (totals.warnings && blockKind !== "warning") { lines.push(el("p", { class: "pr-total", text: tp("problems.totals.warning", totals.warnings, { count: kit.number(totals.warnings) }) })); }
      if (totals.missing && blockKind !== "missing") {
        // The line's next step: Translate opens the Translate tab, where the owner picks languages and runs.
        lines.push(el("p", { class: "pr-total" }, [el("span", { text: tp("problems.totals.missing", totals.missing, { count: kit.number(totals.missing) }) }),
          // Fix: a boxed button with a play icon, as if a run started here. It only opens the Translate page.
          kit.button({ label: t("problems.missing.translate"), icon: "arrow-right", kind: "link", busyOnClick: false,
            onClick: function () { ctx.command("saropaTranslate.openScreen", "translate"); } })]));
      }
      if (totals.unused && blockKind !== "unused") {
        // Remove runs on its click with a backup, and the result line offers Undo (removeUnused below).
        const unused = (state.rows || []).filter(function (r) { return r.actions.indexOf("removeUnused") >= 0; });
        lines.push(el("p", { class: "pr-total" }, [el("span", { text: tp("problems.totals.unused", totals.unused, { count: kit.number(totals.unused) }) }),
          // When the list shows only unused texts the action bar offers the same Remove (onlyUnusedShown); one button
          // for one act.
          unused.length && !onlyUnusedShown() ? kit.button({ label: tp("problems.primary.remove_unused", unused.length), icon: "trash",
            onClick: function () { removeUnused(unused.map(function (r) { return r.id; }), "totals"); } }) : null]));
      }
      // Kinds the check's warning total does not hold (found in code by Saropa Lints, held back by runs): listed with
      // May Be Wrong, so each is named here with its own count and said to be outside the line above.
      const code = outsideCount("not_in_catalog");
      const held = outsideCount(HELD);
      if (code) { lines.push(el("p", { class: "pr-total kit-muted", text: tp("problems.totals.not_in_catalog", code, { count: kit.number(code) }) })); }
      if (held) { lines.push(el("p", { class: "pr-total kit-muted", text: tp("problems.totals.held", held, { count: kit.number(held) }) })); }
      if (!lines.length) { return; }
      lines.push(el("p", { class: "pr-total-note kit-muted", text: t("problems.totals.note") }));
      kit.append(parts.totals, lines);
    }

    /**
     * The list header (plan 4.7b): when the groups of a kind add up to more than its total (a text with two problems
     * is in two groups), one line saying so. Fix: it also said "Showing: May be wrong · 4 texts", the very words and
     * number of the pressed chip just above.
     */
    function drawListHead(status) {
      parts.listHead.replaceChildren();
      if (status === "success") { return; }
      const totals = state.totals || {};
      const chip = { broken: totals.broken, warning: totals.warnings, missing: totals.missing, unused: totals.unused };
      const lines = [];
      // The groups of each severity, without the kinds the total does not hold, against that severity's total.
      const over = ["broken", "warning"].filter(function (sev) {
        if (view.severity && view.severity !== sev) { return false; }
        const sum = (state.groups || []).filter(function (g) {
          return g.severity === sev && g.kind !== "not_in_catalog" && g.kind !== HELD;
        }).reduce(function (n, g) { return n + g.count; }, 0);
        return sum > (chip[sev] || 0);
      });
      if (over.length) {
        lines.push(el("p", { class: "pr-list-line kit-muted", text: view.severity
          ? t("problems.list_head.overlap", { count: kit.number(chip[view.severity]) }) : t("problems.list_head.overlap_all") }));
      }
      // Lines about the filtered view sit here, never in the top block (plan 4.7b). With the block holding the path's
      // button, the action bar no longer carries them.
      if (blockPrimary && status === "attention") {
        const shown = listRows();
        const noFix = shown.filter(function (r) { return r.severity === "broken" && !r.repair; }).length;
        // R-P15: the broken texts without a safe fix, one click away, each with its Why line and next step.
        if (noFix > 0 && view.fix !== "none") {
          lines.push(el("p", { class: "pr-list-line" }, [kit.button({ label: tp("problems.primary.show_no_fix", noFix), kind: "link", busyOnClick: false,
            onClick: function () { view.fix = "none"; draw(); } })]));
        }
        // A chosen view with nothing a fix by rule or a suggestion can clear says what to do instead. Fix: under the
        // Unused chip the line told to edit each text, though unused rows have no Edit (their Remove is in the action
        // bar); the line now shows only where the rows really offer Edit and It's Fine.
        if (view.severity && shown.length && !shown.some(function (r) { return r.repair; }) && handFixable(shown)) {
          // Nothing here is a rule fix: the way out is named in the same line, with the button that opens it.
          lines.push(el("p", { class: "pr-list-line kit-muted" }, [el("span", { text: t("problems.primary.none") + " " }),
            kit.button({ label: t("problems.translators.open"), kind: "secondary", icon: "account", busyOnClick: false,
              onClick: openTranslators })]));
        }
      }
      kit.append(parts.listHead, lines);
    }

    /**
     * True when the grouped list shows rows and every one is an unused text: the action bar then carries the Remove
     * of the shown unused texts, so the totals line does not offer it again.
     */
    function onlyUnusedShown() {
      const shown = listRows();
      return shown.length > 0 && shown.every(function (r) { return r.severity === "unused"; });
    }

    /**
     * True when some of the rows can be sent to a person who reads the language: the rows that carry hand tools on
     * the For Translators tab (a problem row of a text in a language). Held, code-only, unused and maybe-used rows have
     * none, so the line is not drawn under them (items 2 and 4).
     */
    function handFixable(rows) {
      return rows.some(function (r) { return r.actions.indexOf("remove") >= 0 || r.actions.indexOf("revertEnglish") >= 0; });
    }

    /** Rows left to show under the filters (0 means the filtered view is clean). */
    function shownCountTotal() {
      return shownRows().length;
    }

    /** The last action's result, with Undo when it can be undone; a focus that found nothing says so too. */
    function drawNotice() {
      // The last draw's lines may sit in a card's slot, not in the box: take them out wherever they are.
      noticeLines.forEach(function (node) { node.remove(); });
      undoFolds.forEach(function (node) { node.remove(); });
      parts.notice.replaceChildren();
      const n = state.notice;
      const lines = [];
      if (n) {
        lines.push(kit.statusFrame(el("div", { class: "pr-notice", role: "status" }, [
          kit.status({ level: kit.level(n.tone), compact: true }).node,
          el("span", { class: "pr-notice-text", text: n.text }),
          // Changes to the project are not allowed yet: the same Allow Changes control as Review's approval line,
          // so the notice is never a dead end. One click allows (owner ruling): the click sends the button's
          // one-click token, and only a real click (event.isTrusted) sends it. The busy look shows at once.
          // Fix (UX redesign 5.2): gray always; as the blue "action" kind it competed with the headline's primary.
          n.approve && n.approveToken ? kit.button({ label: t("problems.notice.approve"), kind: "secondary", icon: "check", busyOnClick: true,
            onClick: function (event) {
              if (event && event.isTrusted === false) { kit.clearBusy(parts.notice); return; }
              ctx.confirm(n.approveToken);
            } }) : null,
          // The button that clears the line (UX redesign W6: Show It opens the model run this action waits for).
          n.fix ? kit.fixButton(n.fix, ctx) : null,
          // A failed approval change keeps its log reachable (the run bar is gone by now).
          n.logRef ? kit.button({ copyPath: true, label: t("kit.run.open_log"), kind: "secondary", icon: "go-to-file", busyOnClick: false,
            onClick: function () { ctx.openRef(n.logRef); } }) : null,
          kit.iconButton("close", t("problems.notice.dismiss"), function () { ctx.op("dismiss"); })
        ]), n.tone));
      }
      if (focusNote) {
        // Information with nothing to fix: a plain line (no warning frame or icon) that clears itself, and can
        // still be dismissed by hand sooner.
        lines.push(el("div", { class: "pr-notice", role: "status" }, [
          el("span", { class: "pr-notice-text kit-muted", text: focusNote }),
          kit.iconButton("close", t("problems.notice.dismiss"), function () { focusNote = null; drawNotice(); })
        ]));
        const shownNote = focusNote;
        // The note clears itself; a failed redraw is reported and drawn in the notice slot (the tab's own card).
        root.setTimeout(kit.guard("problems: clear the focus note", function () {
          if (focusNote === shownNote) { focusNote = null; drawNotice(); }
        }, function (report) { kit.showError(parts.notice, report, { into: parts.notice }); }), FOCUS_NOTE_MS);
      }
      noticeLines = lines;
      parts.notice.replaceChildren();
      placeNotice(n);
    }

    /**
     * One reversible action's result with its own Undo and close button. It stands until that Undo went through or
     * it is closed, whatever else the tab says meanwhile.
     */
    function undoNode(u) {
      return kit.statusFrame(el("div", { class: "pr-notice pr-undo", role: "status" }, [
        kit.status({ level: kit.level(u.tone), compact: true }).node,
        u.subject ? el("bdi", { class: "pr-undo-subject kit-muted", text: u.subject }) : null,
        el("span", { class: "pr-notice-text", text: u.text }),
        kit.button({ label: u.busy ? t("kit.undo.undoing") : t("problems.notice.undo"), kind: "secondary", icon: "discard", busyOnClick: false,
          disabled: Boolean(u.busy), onClick: function () { ctx.op("undo", { id: u.id }); } }),
        // A failed Undo keeps its log one click away.
        u.logRef ? kit.button({ copyPath: true, label: t("kit.run.open_log"), kind: "secondary", icon: "go-to-file", busyOnClick: false,
          onClick: function () { ctx.openRef(u.logRef); } }) : null,
        kit.iconButton("close", t("problems.notice.dismiss"), function () { ctx.op("dismiss", { id: u.id }); })
      ]), u.tone);
    }

    /** True when a node can be seen inside the tab: neither it nor a parent is hidden (a closed group, a clean list). */
    function inView(node) {
      for (let at = node; at && at !== holder; at = at.parentNode) {
        if (at.hidden) { return false; }
      }
      return true;
    }

    /**
     * The slot a line goes to: the card of its action. A card that is gone or out of sight (the row was written
     * and left the list) hands the line to the walk-through's block when the click came from the walk, else to the action
     * bar's card (style guide 7.14: the nearest list of actions).
     */
    function slotOf(anchor) {
      const slots = Array.prototype.slice.call(holder.querySelectorAll(".run-slot"));
      const own = slots.filter(function (node) { return node.dataset.anchor === anchor && inView(node); })[0];
      // A text written from the walk-through leaves its card; its line stays in the block being worked in.
      // Fix: every orphaned line went to the block while a walk was open, also a row clicked in the list below that
      // the walk never showed; only rows last clicked from inside the walk (walk.anchors, noteWalkClick) go there now.
      const fromWalk = Boolean(walk && walk.anchors && walk.anchors.indexOf(anchor) >= 0);
      return own || (fromWalk && inView(parts.blockSlot) ? parts.blockSlot : parts.actionsSlot);
    }

    /**
     * Put each card's Undo lines into it: the newest in sight, earlier ones in a closed section under it, so a
     * long session of fixes does not push the list away.
     */
    function placeUndos() {
      undoFolds.forEach(function (node) { node.remove(); });
      undoFolds = [];
      const cards = [];
      (state && state.undos || []).forEach(function (u) {
        const slot = slotOf(u.anchor);
        let card = cards.filter(function (c) { return c.slot === slot; })[0];
        if (!card) {
          card = { slot: slot, anchor: slot.dataset.anchor, lines: [] };
          cards.push(card);
        }
        card.lines.push(undoNode(u));
      });
      cards.forEach(function (card) {
        const nodes = [card.lines[0]];
        if (card.lines.length > 1) {
          nodes.push(kit.fold({ id: "fold.problems.undos." + card.anchor, title: t("problems.undo.earlier"), count: card.lines.length - 1,
            class: "pr-undos", children: card.lines.slice(1) }).node);
        }
        nodes.forEach(function (node) { card.slot.appendChild(node); undoFolds.push(node); });
      });
    }

    /**
     * Put the notice line in the card of the action that made it (a row, the action bar, a card): the
     * result of a click far down the list was shown at the top, out of view. Called after every redraw
     * of the cards too, since a redraw replaces the slots. A line made by no card stays under the headline. The
     * Undo lines are placed with it.
     */
    function placeNotice(n) {
      const target = n && n.anchor ? slotOf(n.anchor) : parts.notice;
      noticeLines.forEach(function (node) { if (node.parentNode !== target) { target.appendChild(node); } });
      placeUndos();
    }

    /**
     * The inline confirmation bar, inside the card of the button that asked (the row, the action bar or the
     * saved-translations card); the box under the headline is the fallback for a
     * question with no card. Rebuilt only when the question changes, so focus stays on its button.
     */
    function drawConfirm() {
      placeConfirm(ctx, state.confirm || null);
    }

    /**
     * One text the fix changes: its key, then the text as it is and as it will be. The texts are in the
     * target language, so they go in <bdi> with dir auto, and long ones wrap (css .pr-plural-text).
     */
    function pluralChange(change, locale) {
      /** One side of the change: its plain label and the text. */
      function side(cls, label, text) {
        return el("div", { class: "pr-plural-side " + cls }, [
          el("span", { class: "pr-plural-label kit-muted", text: label }),
          el("bdi", { class: "pr-plural-text", dir: "auto", lang: locale || null, text: text })
        ]);
      }
      return el("li", { class: "pr-plural-change" }, [
        el("code", { class: "pr-plural-key", text: change.key }),
        side("is-before", t("problems.plurals.before"), change.before),
        side("is-after", t("problems.plurals.after"), change.after)
      ]);
    }

    /**
     * One language file in the card: a collapsed section (its count on the header) holding each change
     * before and after. Collapsed so a file with hundreds of changes does not push the problem list away;
     * the tool lists a bounded number, and the rest of the file's count is said in one line.
     */
    function pluralFile(f) {
      // An older tool lists no changes: the file and its count alone, with nothing to open.
      if (!f.changes.length && !f.more) {
        return el("p", { class: "pr-plurals-count", text: tp("problems.plurals.file", f.texts, { file: f.file }) });
      }
      const rows = f.changes.map(function (c) { return pluralChange(c, f.locale ? String(f.locale).replace(/_/g, "-") : null); });
      const children = [el("ul", { class: "pr-plural-changes" }, rows)];
      // Only when the tool listed fewer changes than the file has: the count of the rest, never a guess.
      if (f.more > 0) {
        children.push(el("p", { class: "kit-muted", text: tp("problems.plurals.more", f.more) }));
      }
      return kit.fold({ id: "fold.problems.plurals." + f.file, title: f.file, count: Number(f.texts) || 0, class: "pr-plurals-file",
        children: children }).node;
    }

    /**
     * W9 (UX redesign section 8): the Repairs needed card, moved here from Overview: the languages with wrong
     * translations, its one button (write the safe fixes, then retranslate the rest) or Allow Changes while changes
     * are not allowed, its result line and run bar. The screen's placer puts its question into the card's run slot.
     */
    function drawRepairs() {
      /**
       * The card as it applies to the chosen language: only that language's line, its count as the total, and `only`
       * naming it so the button's click acts on it alone (overview.ts card). Null when that language has nothing here.
       * Without a chosen language the card is drawn as it came.
       */
      function languageCard(data) {
        if (!view.locale) { return data; }
        // The card kept after the last repair lists no language: it is about the whole project's app files.
        if (!(data.languages || []).length) { return data; }
        const mine = (data.languages || []).filter(function (l) { return l.locale === view.locale; });
        if (!mine.length) {
          // That language's last broken text may just have been fixed: the card stays, listing no language, while it
          // holds the repair's result (with Undo) or something about the app's files. Fix: all of it vanished.
          const app = (state.repairs && state.repairs.app) || {};
          return data.result || app.update || app.result ? Object.assign({}, data, { languages: [], total: 0, more: false }) : null;
        }
        return Object.assign({}, data, { languages: mine, total: mine[0].count, more: false, only: view.locale });
      }
      // Named `repairs`, not `view`: languageCard reads the screen's own view choices (view.locale), which a local
      // `view` would hide.
      const repairs = state.repairs || { cards: [] };
      const builder = root.SaropaOverviewParts;
      const seen = {};
      if (builder) {
        // The card reads the approval, the busy flag and the open question the way Overview's cards did.
        const cardState = { approval: repairs.approval, approvalSwitch: repairs.approvalSwitch || null, busy: repairs.busy,
          confirm: state.confirm || null, confirmFor: state.confirm && state.confirm.anchor ? state.confirm.anchor : repairs.confirmFor,
          placed: true, app: repairs.app || null,
          // "View Suggestions" shows exactly the rows with a suggestion to read, as the action bar's button does.
          onSuggestions: function () { view.fix = "check"; draw(); } };
        (repairs.cards || []).forEach(function (raw) {
          // Fix (W10): the home's per-language Write Safe Fixes and Retranslate were folded into this card (W9), which
          // always acted on every language. With one language chosen ("Fix {n} in Problems" from the home sets it), the
          // card lists and acts on that language alone; a card with nothing in it is not drawn.
          const data = languageCard(raw);
          if (!data) { return; }
          seen[data.id] = true;
          const part = parts.repairCards[data.id] || (parts.repairCards[data.id] = builder.makeCard(data.id, ctx));
          part.update(data, cardState);
          parts.repairs.appendChild(part.node);
        });
      }
      Object.keys(parts.repairCards).forEach(function (id) {
        if (!seen[id]) { parts.repairCards[id].node.remove(); delete parts.repairCards[id]; }
      });
      parts.repairs.hidden = !Object.keys(seen).length;
    }

    /**
     * Flutter plural forms that replace each other: the count, each file's changes before and after (in a
     * collapsed section per file), then the one button. Texts the fix leaves for a hand edit get one plain
     * sentence saying what to do. The card stays after the fix while it holds the result line, so the
     * result shows where the click was.
     */
    function drawPlurals() {
      parts.plurals.replaceChildren();
      const found = state.plurals;
      const holdsResult = Boolean(state.notice && state.notice.anchor === "plurals");
      if (!found && !holdsResult) { return; }
      const children = [el("h3", { class: "pr-plurals-title", text: t("problems.plurals.title") })];
      const fixable = Boolean(found && found.texts);
      if (fixable) {
        children.push(el("p", { text: tp("problems.plurals.text", found.texts) }));
        children.push(el("div", { class: "pr-plurals-files" }, found.files.map(pluralFile)));
        // A project the tool never writes gets the way to fix it by hand instead of a button.
        children.push(found.readOnly
          ? el("p", { class: "kit-muted", text: t("problems.plurals.read_only") })
          // Fix (UX redesign 5.2): gray always; as the blue "action" kind it competed with the headline's primary.
          : el("div", { class: "kit-actions" }, kit.button({ label: tp("problems.plurals.action", found.texts), kind: "secondary",
            onClick: function () { ctx.op("fixPlurals"); } })));
      }
      // Texts no button can fix: what to do and where, as plain information (they are rows in the list too).
      if (found && found.left) {
        children.push(el("p", { class: "kit-muted pr-plurals-left", text: tp("problems.plurals.left", found.left) }));
      }
      // Files the scan gave up on: each names its file (clickable), the text it stopped in and what to do, so the
      // warning below always carries its fix (open the file, then Try Again) in this same card.
      const skipped = found && Array.isArray(found.skipped) ? found.skipped : [];
      if (skipped.length) {
        children.push(el("p", { class: "kit-muted pr-plurals-skipped", text: tp("problems.plurals.skipped", skipped.length, { seconds: skipped[0].seconds }) }));
        skipped.forEach(function (row) {
          const line = [el("code", { class: "kit-path", text: row.file })];
          if (row.ref) {
            line.push(kit.button({ copyPath: true, label: t("problems.brief.open_file"), kind: "secondary", icon: "go-to-file", busyOnClick: false,
              ariaLabel: t("problems.brief.open_file_aria", { file: row.file }), onClick: function () { ctx.openRef(row.ref); } }));
          }
          // The key may be empty when the time ran out before any text started: then only the time is said.
          // A file never started (earlier stuck files hit the cap) says so; its fix is the same: open it, then Try Again.
          line.push(el("span", { class: "kit-muted", text: row.notStarted
            ? t("problems.plurals.skipped_row_not_started")
            : row.key
              ? t("problems.plurals.skipped_row", { key: row.key, seconds: row.seconds })
              : t("problems.plurals.skipped_row_none", { seconds: row.seconds }) }));
          children.push(el("div", { class: "pr-plurals-skipped-row" }, line));
        });
        children.push(el("div", { class: "kit-actions" }, retryButton()));
      }
      // The question, the run bar and the result line appear here, under the button.
      children.push(kit.runSlot("plurals"));
      const card = el("section", { class: "kit-card pr-plurals" }, children);
      // Attention only while there is something this card's button or its Open File and Try Again clear.
      parts.plurals.appendChild((fixable && !found.readOnly) || skipped.length ? kit.statusFrame(card, "warn") : card);
    }

    /** The note typed beside each long text, kept by row so a redraw (a result arriving) does not empty a box. */
    const longNotes = {};
    /** How many long texts the card lists before it says how many more the list below holds. */
    const LONG_LIMIT = 20;

    /**
     * One long text: its English and its translation side by side in reading order, the limit it went over in
     * plain words (both numbers are the tool's own, never worked out here), a one-line note and the one button.
     */
    function longRow(row) {
      const busy = (state.busy || []).indexOf(row.id) >= 0;
      const input = el("input", { type: "text", class: "pr-bar-input pr-long-note", maxlength: "300",
        placeholder: t("problems.long.note_hint"), "aria-label": t("problems.long.note_label"), value: longNotes[row.id] || "" });
      input.value = longNotes[row.id] || "";
      kit.listen(input, "input", "problems longRow: input input", function () { longNotes[row.id] = input.value; });
      const english = el("span", { class: "pr-long-text", lang: "en", text: row.english });
      const translation = el("span", { class: "pr-long-text", lang: row.locale, text: row.value || "" });
      english.setAttribute("dir", "auto");
      translation.setAttribute("dir", "auto");
      const error = (state.errors || {})[row.id];
      return el("li", { class: "pr-long-row", dataset: { id: row.id } }, [
        el("div", { class: "pr-long-head" }, [el("code", { class: "pr-id kit-muted", text: row.key }),
          el("span", { class: "kit-muted", text: languageName(row.locale) })]),
        el("div", { class: "pr-plural-side" }, [el("span", { class: "kit-muted", text: t("problems.long.english") }), english]),
        el("div", { class: "pr-plural-side" }, [el("span", { class: "kit-muted", text: t("problems.long.translation") }), translation]),
        // The limit and the length as the tool measured them; the sentence says what the limit is for.
        el("p", { class: "pr-long-limit", text: t("problems.long.limit", { length: kit.number(row.blowup.length), limit: kit.number(row.blowup.limit) }) }),
        el("div", { class: "pr-long-act" }, [input, kit.button({ label: t("problems.long.accept"), kind: "secondary", icon: "check",
          disabled: busy || Boolean((state.busy || []).length),
          onClick: function () { ctx.op("acceptLong", { id: row.id, note: input.value }); } })]),
        // A refused acceptance says why in this row, and the same card's run slot shows progress and Undo.
        error ? el("p", { class: "pr-miss-error", role: "status", text: error }) : null]);
    }

    /**
     * The Long texts card: every translation more than four times as long as its English plus ten characters (the
     * tool's check "length.blowup"). Each row's fix is its own Accept This Text button, or Edit in the list below for a
     * value that really is too long; the card says both, so its warning never stands without a fix (style guide 7.11).
     */
    function drawLong() {
      parts.long.replaceChildren();
      const all = (state.rows || []).filter(function (r) { return r.blowup && r.value !== null && !r.known; });
      const holdsResult = Boolean(state.notice && state.notice.anchor === "long")
        || (state.undos || []).some(function (u) { return u.anchor === "long"; });
      if (!all.length && !holdsResult) { return; }
      const shown = all.slice(0, LONG_LIMIT);
      const children = [];
      if (all.length) {
        children.push(el("p", { text: tp("problems.long.text", all.length) }));
        children.push(kit.anchor(el("ul", { class: "pr-long-list" }, shown.map(longRow)), "pr-long-list"));
        if (all.length > shown.length) {
          children.push(el("p", { class: "kit-muted", text: tp("problems.long.more", all.length - shown.length) }));
        }
      }
      // The run bar, a refusal's line and the result with its Undo appear here, under the rows.
      children.push(kit.runSlot("long"));
      const spec = { id: "fold.problems.long", title: t("problems.long.title"), open: true, class: "pr-long", children: children };
      // The header's warning only while a text is left to accept; the emptied card holding the result line has none.
      // The pill is always there (style guide 7.17): "0" while the card only holds a result line, the number of texts otherwise.
      spec.count = all.length;
      if (all.length) {
        spec.level = "attention";
      }
      parts.long.appendChild(kit.fold(spec).node);
    }

    /** The old tool's saved translations that fail the checks: count first, then the one button. */
    function drawBad() {
      parts.bad.replaceChildren();
      const bad = state.bad;
      if (!bad || !bad.found) { return; }
      // Secondary to the problem list: closed, with its count and warning on the header.
      parts.bad.appendChild(kit.fold({ id: "fold.problems.bad", title: t("problems.bad.title"), count: bad.found, level: "attention",
        class: "pr-bad", children: [
          el("p", { text: tp("problems.bad.text", bad.found, { checked: kit.number(bad.checked) }) }),
          el("div", { class: "kit-actions" }, kit.button({ label: tp("problems.bad.action", bad.found), icon: "trash",
            onClick: function () { ctx.op("forgetBad"); } })),
          // The cleanup's run bar, question and result line appear here, under its button.
          kit.runSlot("bad")
        ] }).node);
    }

    /**
     * Try Again for a card whose read failed: the same request as the header's Refresh (a new check reads every record again),
     * so a warning about an unreadable record or a missing report carries its own fix (UI guide 7.11 and 7.20).
     */
    function retryButton() {
      return kit.button({ label: t("problems.line.try_again"), kind: "secondary", icon: "refresh",
        onClick: function () { ctx.send({ type: "refresh" }); } });
    }

    /**
     * One failure line of a card: the reason sentence, then Open Log, Copy Path and Try Again as ONE wrapping group.
     * Fix: the line was a 3-column grid with four children, so the Open Log pair wrapped onto its own row; here the
     * actions share a flex-wrap cell and move together. `reason` is the check's own sentence (what, why, what to do);
     * `unknownKey` words a failure that gave none. A failure with no log says so and what to do, never a bare gap.
     */
    function failureLine(reason, unknownKey, logRef, withStatus) {
      const actions = [];
      if (logRef) {
        actions.push(kit.button({ copyPath: true, label: t("kit.run.open_log"), kind: "secondary", icon: "go-to-file", busyOnClick: false,
          onClick: function () { ctx.openRef(logRef); } }));
      }
      actions.push(retryButton());
      const body = [el("span", { class: "pr-text", text: reason || t(unknownKey) })];
      // No log was written: the line says where the next failure's log appears, instead of leaving the reader to look.
      if (!logRef) {
        body.push(el("span", { class: "pr-text kit-muted", text: t("problems.failed.no_log") }));
      }
      return el("div", { class: "pr-line pr-line-failure", role: "status" }, [
        withStatus ? kit.status({ level: "problem", compact: true }).node : null,
        el("div", { class: "pr-line-reason" }, body),
        el("div", { class: "pr-line-actions" }, actions)]);
    }

    /**
     * Failed translations (owner, 2026-12-13: "an easy way ... to see reports (automatically created) that I can give to
     * an AI (etc) for manual translation & fixing"). The report is made by itself after every check; the card says how
     * many texts failed, shows the first few, and hands the report over: Copy for AI (the blue step when texts failed and
     * a gray button: the tab's blue one is the broken rows' fix), Open Report, Paste Fixes (the AI's answer from the clipboard) and Import Fixes...
     * (from a file). The answers go through Problems' own import: checked first, then written with a backup and Undo,
     * whose lines open in this card. Drawn only when something failed or a past report exists; redrawn only when its
     * data changes, so a button keeps the focus (style guide 7.16).
     */
    function drawFailed() {
      const f = state.failed;
      const show = Boolean(f) && (f.items > 0 || f.latest || f.state === "failed" || f.past.length > 0);
      const key = show ? JSON.stringify(f) : "";
      if (key === failedShown) { return; }
      failedShown = key;
      parts.failed.replaceChildren();
      if (!show) { return; }
      const children = [];
      if (f.state === "failed") {
        // Fix: the reason is the check's own sentence (what, why, what to do) and stands alone; it used to sit inside
        // "could not be made: {reason}", which said the same thing twice.
        children.push(failureLine(f.error, "problems.failed.reason_unknown", f.logRef, true));
      }
      if (f.items > 0) {
        children.push(el("p", { text: tp("problems.failed.text", f.items, { languages: kit.number(f.languages) }) }));
        if (f.repeats) {
          children.push(el("p", { class: "kit-muted", text: tp("problems.failed.repeats", f.repeats) }));
        }
      } else if (f.state !== "failed") {
        children.push(el("p", { class: "kit-muted", text: t("problems.failed.none") }));
      }
      f.unread.forEach(function (part) {
        // Fix: a record that could not be read had no way on; reading it again is what clears it.
        children.push(el("div", { class: "pr-line" }, [el("span", { class: "pr-text kit-muted", text: t("problems.failed.unread." + part) }), retryButton()]));
      });
      if (f.latest && f.items > 0) {
        children.push(el("p", { class: "kit-muted" }, [kit.relTime(f.latest.at, "problems.failed.latest")]));
        if (!f.current) {
          // Fix: the sentence told the person to refresh; the button makes the new report (a check, which then writes it).
          children.push(el("div", { class: "pr-line" }, [el("span", { class: "pr-text kit-muted", text: t("problems.failed.old") }),
            kit.button({ label: t("problems.failed.renew"), kind: "secondary", icon: "refresh", onClick: function () { ctx.send({ type: "refresh" }); } })]));
        }
        // Gray, not blue: failed texts are broken rows, so the tab's one blue button is already its fix (style guide 5.2).
        children.push(el("div", { class: "kit-actions" }, [
          kit.button({ label: t("problems.failed.copy"), icon: "copy", onClick: function () { ctx.op("copyFailed"); } }),
          kit.button({ copyPath: true, label: t("problems.failed.open"), icon: "go-to-file", busyOnClick: false,
            onClick: function () { ctx.openRef(f.latest.mdRef); } }),
          kit.button({ label: t("problems.failed.paste"), icon: "clippy", onClick: function () { ctx.op("pasteFixes"); } }),
          kit.button({ label: t("problems.failed.import"), icon: "cloud-download", title: t("problems.failed.import_tip"),
            onClick: function () { ctx.op("importCorrections", { origin: "ai", from: "failed" }); } })]));
        children.push(el("p", { class: "kit-muted", text: t("problems.failed.how") }));
        // Owner rule: a report is handed to an AI by its file path, so the whole path is shown with Copy Path.
        if (f.latest.mdPath) {
          children.push(el("div", { class: "pr-line pr-path" }, [
            el("span", { class: "kit-muted", text: t("problems.failed.file") }),
            el("code", { class: "kit-path", text: f.latest.mdPath }),
            kit.fixButton({ /* icon-only Copy Path: its name is the title and aria-label (kit.copyPathButton) */ isPath: true, copy: f.latest.mdPath }, {})]));
        }
      }
      if (f.note) {
        children.push(kit.statusFrame(el("div", { class: "pr-notice", role: "status" }, [
          kit.status({ level: kit.level(f.note.tone), compact: true }).node,
          el("span", { class: "pr-notice-text", text: f.note.text }),
          kit.iconButton("close", t("problems.notice.dismiss"), function () { ctx.op("dismissFailed"); })]), f.note.tone));
      }
      // The run bar, the import's question, its result and Undo open here, under the buttons (style guide 7.14).
      children.push(kit.runSlot("failed"));
      if (f.preview.length && f.items > 0) {
        children.push(el("p", { class: "pr-check-line", text: t("problems.failed.preview") }));
        f.preview.forEach(function (p) {
          children.push(el("div", { class: "pr-line pr-failed-row" }, [
            el("span", { class: "pr-text", text: t("problems.failed.row", { language: p.language, id: p.key }) +
              (p.repeat ? " (" + t("problems.failed.repeat") + ")" : "") }),
            el("span", { class: "kit-muted pr-text", text: p.why })]));
        });
      }
      if (f.past.length) {
        const rows = f.past.map(function (r) {
          return el("div", { class: "pr-line" }, [kit.relTime(r.at), " ",
            el("span", { class: "kit-muted", text: tp("problems.failed.past_row", r.items) }),
            kit.button({ copyPath: true, label: t("problems.failed.open_past"), kind: "secondary", icon: "go-to-file", busyOnClick: false,
              ariaLabel: t("problems.failed.open_past_aria", { time: r.at }),
              onClick: function () { ctx.openRef(r.mdRef); } })]);
        });
        children.push(kit.fold({ id: "fold.problems.failed.past", title: t("problems.failed.past"), count: f.past.length,
          class: "engines-more", children: rows }).node);
      }
      // Open while texts failed (it holds the step to fix them); a quiet closed header otherwise.
      const card = kit.fold({ id: "fold.problems.failed", title: t("problems.failed.title"), count: Number(f.items) || 0,
        level: f.state === "failed" ? "problem" : f.items ? "attention" : null, open: f.items > 0, class: "pr-failed",
        children: children });
      parts.failed.appendChild(card.node);
    }

    /**
     * Brief for AI Tool (plans/non_native_fix_flow.md Decisions 5 and 6): the texts no rule can fix, for a developer who
     * does not read the language. One block per brief of the hub's plan (one language, one group, at most 40 texts):
     * what it is in plain words, Brief for AI Tool (backup first, then the brief), the brief with Copy Brief, Open Brief
     * File and its clickable path, and one sentence saying to paste it into the AI coding tool. Check Result then reads
     * the project again: the verdict, fixed and still open, the reasons, a next step per text, the warnings each with its
     * button, and the buttons the hub names (a brief for the texts left, Queue for Next Run, Undo AI Edits, Open File,
     * Check Meaning with Model). Every error and refusal appears in the block of the click, with its path and fix.
     * Information is never hidden: each list sits in a closed section with its count. The outer section carries the
     * one status signal (the worst block); the blocks themselves are plain. Redrawn only when its data changes, so a
     * button keeps the focus (style guide 7.16).
     */
    function drawHandover() {
      const h = state.handover;
      // Briefs that live inside a Fix This Language card are drawn there once, never twice (hide nothing: a line says so).
      const claimed = new Set((state.guided && state.guided.claimed) || []);
      // A language whose flow is running makes its briefs itself: a hand-made brief of the same key would run twice.
      const busy = (state.guided && state.guided.busyLocales) || [];
      const cards = h ? h.cards.filter(function (c) { return !claimed.has(c.key); }) : [];
      const moved = h ? h.cards.length - cards.length : 0;
      const show = Boolean(h) && (h.state === "failed" || cards.length > 0 || moved > 0);
      const key = show ? JSON.stringify([h, moved, busy, state.flowRunning || null]) : "";
      if (key === handoverShown) { return; }
      handoverShown = key;
      parts.handover.replaceChildren();
      if (!show) { return; }
      const children = [];
      if (h.state === "failed" || h.error) {
        // Fix: the reason stands alone (see drawFailed); Try Again is the same refresh as before, named like the other cards.
        children.push(failureLine(h.error, "problems.brief.reason_unknown", h.logRef, false));
      }
      if (moved) {
        children.push(el("p", { class: "kit-muted", text: tp("problems.guided.moved", moved) }));
      }
      if (cards.length) {
        children.push(el("p", { text: t("problems.brief.intro") }));
        // Progress: briefs whose texts are all fixed, of the briefs drawn here (the ones moved into a flow's card are counted
        // there, so this line never counts a brief it does not show).
        const fixedHere = cards.filter(function (c) { return c.result && (c.result.verdict === "all_fixed" || c.result.verdict === "undone"); }).length;
        children.push(el("p", { class: "kit-muted", text: t("problems.brief.progress", { done: kit.number(fixedHere), total: kit.number(cards.length) }) }));
        if (h.fixable) {
          children.push(el("p", { class: "kit-muted", text: tp("problems.brief.fixable", h.fixable) }));
        }
      }
      let worst = null;
      const blocks = [];
      cards.forEach(function (card) {
        blocks.push(briefCard(card, false, busy.indexOf(card.locale) >= 0));
        const level = cardLevel(card);
        if (level === "attention" || (level === "ok" && !worst)) { worst = level; }
      });
      // Owner: 31 buttons in plain sight were too many. One block per group stays, inside an expander with its count; it
      // starts open only while a block holds a line about its last click (style guide 5.3).
      if (blocks.length) {
        children.push(kit.fold({ id: "fold.problems.brief.groups", title: t("problems.brief.groups"), count: blocks.length,
          class: "engines-more", open: cards.some(function (c) { return c.note || c.result; }), children: blocks }).node);
      }
      parts.handover.appendChild(kit.fold({ id: "fold.problems.brief", title: t("problems.brief.title"), count: cards.length,
        level: h.state === "failed" ? "problem" : worst === "attention" ? "attention" : null, open: true, class: "pr-brief-fold",
        children: children }).node);
    }

    /**
     * Fix All (owner: "i want to fix EVERYTHING"): one button for every language. The click is the go-ahead for one local
     * model run, so the label says a model runs. Its card shows the four steps, the progress (done of total, percent,
     * time elapsed), Stop, the outcome, the one brief file with Copy Brief, and Check Result. Redrawn only when its
     * data changes, so a button keeps the focus.
     */
    function drawEverything(status) {
      const e = state.everything;
      const show = Boolean(e) && Boolean(e.flow || e.undos.length || (e.offer && (status === "attention" || e.offer.missing)));
      const off = writeOff();
      const key = show ? JSON.stringify([e, off]) : "";
      if (key === everythingShown) { return; }
      everythingShown = key;
      parts.everything.replaceChildren();
      if (!show) { return; }
      const children = [];
      const o = e.offer;
      if (o) {
        const label = t(o.model ? "problems.everything.button" : "problems.everything.button_no_model");
        const tip = t(o.model ? "problems.everything.explain" : "problems.everything.explain_no_model");
        const run = function () { ctx.confirm(o.token); };
        const opts = { icon: "wrench", title: off || tip, disabled: Boolean(off) };
        children.push(el("div", { class: "kit-actions" }, [off ? kit.button(Object.assign({ label: label, onClick: run }, opts))
          : kit.primary(label, run, opts)]));
        children.push(el("p", { class: "kit-muted pr-explain", text: t(o.atLeast ? "problems.everything.scope_least" : "problems.everything.scope",
          { problems: kit.number(o.problems), missing: kit.number(o.missing), unused: kit.number(o.unused) }) + " " + tip }));
        if (off) { children.push(guidedOffLine(off)); }
      }
      // The run bar, the Allow Changes line and the Undo line of the flow open here, above its outcome.
      children.push(kit.runSlot("fixeverything"));
      if (e.flow) { everythingFlow(e.flow).forEach(function (node) { children.push(node); }); }
      // Each model step's Undo stays here, also after the block above is closed.
      e.undos.forEach(function (line) { const node = kit.undoLine(line, ctx); if (node) { children.push(node); } });
      parts.everything.appendChild(el("section", { class: "pr-everything", "aria-label": t("problems.everything.title") },
        [el("h3", { class: "pr-section-title", text: t("problems.everything.title") })].concat(children)));
      tickGuided();
    }

    /** The flow's steps, progress, outcome, brief file, lines and buttons. */
    function everythingFlow(f) {
      const tone = { done: "ok", running: "neutral", waiting: "neutral", none: "neutral", stopped: "neutral", failed: "bad" };
      const names = ["rules", "model", "translate", "brief", "check"];
      const out = [el("ol", { class: "pr-guided-steps", "aria-label": t("problems.guided.steps") }, names.map(function (id) {
        const st = f[id];
        const mark = st === "running" ? kit.spinner(t("problems.guided.state.running")) : kit.status({ level: kit.level(tone[st]), compact: true }).node;
        return el("li", { class: "pr-guided-step" }, [mark, el("span", { text: t("problems.everything.step." + id) + ": " }),
          el("span", { class: "kit-muted", text: t("problems.guided.state." + st) })]);
      }))];
      // Progress: the model's texts while it runs, else the steps finished; done of total and percent either way.
      const finished = names.filter(function (id) { return f[id] === "done" || f[id] === "none"; }).length;
      const done = f.progress ? Math.min(f.progress.done, f.progress.total) : finished;
      const total = f.progress ? f.progress.total : names.length;
      const words = { done: kit.number(done), total: kit.number(total), percent: kit.pct(total ? done / total * 100 : 0, done >= total) };
      out.push(el("div", { class: "pr-guided-progress" }, [
        el("progress", { class: "pr-guided-meter", max: String(Math.max(1, total)), value: String(done), "aria-label": t("problems.guided.bar_label") }),
        el("span", { text: t(f.progress ? "problems.everything.progress_texts" : "problems.everything.progress_steps", words) }),
        el("span", { class: "pr-guided-elapsed", dataset: { since: f.runningSince || "", work: String(f.workMs) }, text: guidedElapsed(f.workMs, f.runningSince) })]));
      f.results.forEach(function (line) { out.push(el("p", { text: line })); });
      if (f.combined) {
        out.push(el("p", { class: "kit-muted", text: t("problems.everything.how") }));
        out.push(el("div", { class: "kit-actions" }, [
          kit.button({ label: t("problems.brief.copy"), icon: "copy", onClick: function () { ctx.op("fixEverythingCopy"); } }),
          kit.button({ copyPath: true, label: t("problems.brief.open"), icon: "go-to-file", busyOnClick: false,
            onClick: function () { ctx.openRef(f.combined.ref); } })]));
        out.push(el("div", { class: "pr-line pr-path" }, [el("span", { class: "kit-muted", text: t("problems.brief.file") }),
          el("code", { class: "kit-path", text: f.combined.path }),
          kit.fixButton({ /* icon-only Copy Path: its name is the title and aria-label (kit.copyPathButton) */ isPath: true, copy: f.combined.path }, {})]));
      }
      f.notes.forEach(function (n) { const node = briefNote({ note: n, payload: {} }); if (node) { out.push(node); } });
      const buttons = [];
      if (f.stage === "running") {
        buttons.push(kit.button({ label: f.stopping ? t("problems.everything.stopping") : t("problems.everything.stop"), icon: "debug-stop",
          kind: "secondary", disabled: f.stopping, onClick: function () { ctx.op("fixEverythingStop"); } }));
      }
      if (f.canCheck) {
        buttons.push(kit.button({ label: t("problems.brief.check"), icon: "checklist", kind: "secondary", title: t("problems.guided.check_tip"),
          disabled: Boolean(state.flowRunning), onClick: function () { ctx.op("fixEverythingCheck"); } }));
      }
      if (f.stage !== "running") {
        buttons.push(kit.iconButton("close", t("problems.guided.close"), function () { ctx.op("fixEverythingClose"); }));
      }
      if (buttons.length) { out.push(el("div", { class: "kit-actions" }, buttons)); }
      return out;
    }

    /**
     * Fix This Language (owner request; plans/non_native_fix_flow.md): one button per language for a developer who does
     * not read it. It runs the rule fixes (backup, Undo line in this card), makes the briefs for what is left (backup
     * first), shows each brief with Copy Brief and Open Brief File, then waits for the developer's Check Result and says
     * the combined result. Each step reports in the same card; progress is problems fixed of problems found, with the time
     * the automatic steps took (a running step counts up). Nothing runs a model or translates. Redrawn only when its data
     * changes, so a button keeps the focus (style guide 7.16).
     */
    function drawGuided() {
      const g = state.guided;
      const show = Boolean(g) && (g.offers.length > 0 || g.flows.length > 0);
      const owned = new Set((g && g.claimed) || []);
      const off = writeOff();
      const key = show ? JSON.stringify([g, off, state.flowRunning || null, (state.handover && state.handover.cards || []).filter(function (c) { return owned.has(c.key); })]) : "";
      if (key === guidedShown) { return; }
      guidedShown = key;
      parts.guided.replaceChildren();
      if (!show) { return; }
      // One row per language: the languages with a flow first, then the ones with the most problems. Only the first few
      // rows are in plain sight (the tab keeps its few controls); the rest wait in a closed section with their count.
      const locales = g.flows.map(function (f) { return f.locale; });
      g.offers.forEach(function (o) { if (locales.indexOf(o.locale) < 0) { locales.push(o.locale); } });
      const children = [el("p", { class: "kit-muted", text: t("problems.guided.intro") })];
      const rest = [];
      locales.forEach(function (locale, index) {
        const offer = g.offers.filter(function (o) { return o.locale === locale; })[0] || null;
        const flow = g.flows.filter(function (f) { return f.locale === locale; })[0] || null;
        const running = Boolean(flow && flow.stage === "running");
        const name = offer ? offer.language : flow.language;
        const head = [el("strong", { text: name })];
        if (offer) {
          // A cut list undercounts: the counts are then floors and say "at least" (never a number that is too small).
          head.push(el("span", { class: "kit-muted", text: tp(offer.atLeast ? "problems.guided.texts_least" : "problems.guided.texts", offer.texts) }));
          if (offer.fixable) { head.push(el("span", { class: "kit-muted", text: tp(offer.atLeast ? "problems.guided.fixable_least" : "problems.guided.fixable", offer.fixable) })); }
        }
        // The button is off while the flow runs and while writes are off; the reason is a line in this card with its button
        // (style guide 7.11), and the tooltip says what the button does.
        head.push(kit.button({ label: flow ? t("problems.guided.again") : t("problems.guided.start"), icon: "wrench",
          title: t("problems.guided.start_tip"), disabled: running || Boolean(off) || Boolean(state.flowRunning), ariaLabel: t("problems.guided.start") + ": " + name,
          onClick: function () { ctx.op("guidedStart", { locale: locale }); } }));
        const row = [el("div", { class: "pr-guided-head" }, head)];
        if (off) { row.push(guidedOffLine(off)); }
        // Said once, on the first language, for every button that waits.
        if (state.flowRunning && !running && index === 0) { row.push(el("p", { class: "kit-muted", text: state.flowRunning })); }
        // The click's run bar, Allow Changes line and Undo line come first, so every flow line that says "the line above"
        // is true: the flow's block (and its own notes) is drawn below them.
        row.push(kit.runSlot("guided:" + locale));
        if (flow) {
          row.push(guidedFlow(flow, owned));
        }
        (index < GUIDED_OPEN_ROWS ? children : rest).push(el("div", { class: "pr-guided-lang" }, row));
      });
      if (rest.length) {
        children.push(kit.fold({ id: "fold.problems.guided.more", title: t("problems.guided.more"), count: rest.length, class: "engines-more", children: rest }).node);
      }
      parts.guided.appendChild(kit.fold({ id: "fold.problems.guided", title: t("problems.guided.title"), count: locales.length,
        level: null, open: true, class: "pr-guided-fold", children: children }).node);
      tickGuided();
    }

    /**
     * Why Fix This Language is off, in the card with the button that clears it: Reload Window for an out-of-date window,
     * Refresh for a failed check (the rows then may be out of date). Never only a tooltip (style guide 7.11).
     */
    function guidedOffLine(why) {
      const reload = isOutdated();
      return kit.statusFrame(el("div", { class: "pr-notice", role: "status" }, [
        kit.status({ level: kit.level("warn"), compact: true }).node,
        el("span", { class: "pr-notice-text", text: why }),
        reload
          ? kit.button({ label: t("problems.outdated.reload"), kind: "secondary", icon: "refresh", busyOnClick: false,
            onClick: function () { ctx.command("workbench.action.reloadWindow"); } })
          : kit.button({ label: t("problems.brief.refresh"), kind: "secondary", icon: "refresh", onClick: function () { ctx.send({ type: "refresh" }); } })]), "warn");
    }

    /** The status level of a flow: an error is a problem; texts waiting on the developer or left for the AI tool ask attention. */
    function guidedLevel(f) {
      // A failed step's line carries its own signal (briefNote), so the block is not marked a second time for it.
      if (f.stage === "running" || f.stage === "halted") { return null; }
      if (f.stage === "waiting" || f.needAi > 0) { return "attention"; }
      return f.forTranslator === null || f.forTranslator > 0 ? null : "ok";
    }

    /** "2:03 elapsed": the automatic steps' time, plus the running step's (the timer rewrites it each second). */
    function guidedElapsed(workMs, since) {
      const live = since ? Math.max(0, Date.now() - Date.parse(since)) : 0;
      return t("problems.guided.elapsed", { time: kit.duration(Number(workMs || 0) + live) });
    }

    /** Count a running step's elapsed time up once a second; the timer ends when nothing is running or the tab is gone. */
    function tickGuided() {
      const nodes = Array.prototype.slice.call(holder.querySelectorAll(".pr-guided-elapsed")).filter(function (n) { return n.dataset.since; });
      if (!nodes.length || !holder.isConnected) {
        if (guidedTimer) { root.clearInterval(guidedTimer); guidedTimer = null; }
        return;
      }
      if (guidedTimer) { return; }
      guidedTimer = root.setInterval(function () {
        const live = Array.prototype.slice.call(holder.querySelectorAll(".pr-guided-elapsed")).filter(function (n) { return n.dataset.since; });
        if (!live.length || !holder.isConnected) {
          root.clearInterval(guidedTimer);
          guidedTimer = null;
          return;
        }
        live.forEach(function (n) { n.textContent = guidedElapsed(n.dataset.work, n.dataset.since); });
      }, 1000);
    }

    /** One flow's block: the three steps, the progress, the verdict, the briefs, the next action and its buttons. */
    function guidedFlow(f, owned) {
      const tone = { done: "ok", running: "neutral", waiting: "neutral", none: "neutral", stopped: "neutral", failed: "bad" };
      const steps = ["rules", "briefs", "check"].map(function (id) {
        const st = f[id];
        const mark = st === "running" ? kit.spinner(t("problems.guided.state.running")) : kit.status({ level: kit.level(tone[st]), compact: true }).node;
        return el("li", { class: "pr-guided-step" }, [mark, el("span", { text: t("problems.guided.step." + id) + ": " }),
          el("span", { class: "kit-muted", text: t("problems.guided.state." + st) })]);
      });
      const out = [el("ol", { class: "pr-guided-steps", "aria-label": t("problems.guided.steps") }, steps)];
      // Progress: problems fixed of problems found, with the time the automatic steps took.
      // (A plain progress element and its words: the run progress bar belongs to Activity alone, style guide 2.6.)
      const done = Math.min(f.fixed, f.total);
      // A floor total ("at least") shows no percent: a percent of a number that may be too small would be false.
      out.push(el("div", { class: "pr-guided-progress" }, [el("span", { class: "kit-muted", text: t("problems.guided.bar_label") }),
        el("progress", { class: "pr-guided-meter", max: String(Math.max(1, f.total)), value: String(done), "aria-label": t("problems.guided.bar_label") }),
        el("span", { text: f.atLeast
          ? t("problems.guided.progress_least", { done: kit.number(done), total: kit.number(f.total) })
          : t("problems.guided.progress", { done: kit.number(done), total: kit.number(f.total), percent: kit.pct(f.total ? done / f.total * 100 : 0, done >= f.total) }) })]));
      out.push(el("p", { class: "kit-muted" }, [t("problems.guided.started", { time: kit.clock(f.startedAt) }), " ",
        el("span", { class: "pr-guided-elapsed", dataset: { since: f.runningSince || "", work: String(f.workMs) }, text: guidedElapsed(f.workMs, f.runningSince) })]));
      if (f.verdict) { out.push(el("p", { class: "pr-brief-verdict", text: f.verdict })); }
      // The briefs: the same blocks as the Brief for AI Tool card, with Copy Brief and Open Brief File.
      const cards = ((state.handover && state.handover.cards) || []).filter(function (c) { return f.briefKeys.indexOf(c.key) >= 0; });
      if (cards.length) {
        out.push(el("p", { class: "kit-muted", text: t("problems.guided.briefs") }));
        cards.forEach(function (card) { out.push(briefCard(card, true)); });
      }
      if (f.note) { const n = briefNote({ note: f.note, payload: { locale: f.locale } }); if (n) { out.push(n); } }
      // A halted flow has no next sentence: its own note above carries the step's word and Try Again.
      if (f.next) { out.push(el("p", { class: "pr-guided-next" }, [el("strong", { text: t("problems.guided.next") }), " ", f.next])); }
      const buttons = [];
      if (f.briefKeys.length) {
        // The developer's step: after the AI tool edited the files, one press checks every brief of this language.
        buttons.push(kit.button({ label: t("problems.brief.check"), icon: "checklist", kind: "secondary",
          title: t("problems.guided.check_tip"), disabled: f.stage === "running", onClick: function () { ctx.op("guidedCheck", { locale: f.locale }); } }));
      }
      if (f.canUndoAi) {
        buttons.push(kit.button({ label: t("problems.brief.undo"), icon: "discard", title: t("problems.guided.undo_tip"),
          onClick: function () { ctx.op("guidedUndoAi", { locale: f.locale }); } }));
      }
      if (f.toTranslators) {
        // Only opens a screen: the texts left need a person who reads the language (never a second blue button).
        // Fix (style guide 5.2 rule 4): it was a text link beside the gray Check and Undo buttons of the same bar, one
        // link among boxed buttons; it is the default gray button with the arrow now, so the bar is one kind of control.
        buttons.push(kit.button({ label: t("problems.guided.translators"), icon: "arrow-right", busyOnClick: false,
          onClick: function () { ctx.command("saropaTranslate.openScreen", "translators"); } }));
      }
      // A halted flow can be closed too (its briefs, if any, go back to the Brief card).
      if (f.stage === "done" || f.stage === "halted") {
        buttons.push(kit.iconButton("close", t("problems.guided.close"), function () { ctx.op("guidedDismiss", { locale: f.locale }); }));
      }
      if (buttons.length) { out.push(el("div", { class: "kit-actions" }, buttons)); }
      return kit.statusFrame(el("div", { class: "pr-guided-flow" }, out), guidedLevel(f));
    }

    /** The status level of one brief block: only a checked brief with texts left needs attention. */
    function cardLevel(card) {
      if (!card.result) { return null; }
      return card.result.verdict === "all_fixed" ? "ok" : card.result.verdict === "undone" ? null : "attention";
    }

    /** One line of the block: text, optional path and button; the run bar and results of the click open in the block's slot. */
    function briefNote(card) {
      const n = card.note;
      if (!n) { return null; }
      const kids = [kit.status({ level: kit.level(n.tone), compact: true }).node,
        el("span", { class: "pr-notice-text", text: n.text })];
      if (n.path) {
        kids.push(el("code", { class: "kit-path", text: n.path }));
        if (n.ref) {
          kids.push(kit.button({ copyPath: true, label: t("problems.brief.open_file"), kind: "secondary", icon: "go-to-file", busyOnClick: false,
            ariaLabel: t("problems.brief.open_file_aria", { file: n.path }), onClick: function () { ctx.openRef(n.ref); } }));
        }
        kids.push(kit.fixButton({ /* icon-only Copy Path: its name is the title and aria-label (kit.copyPathButton) */ isPath: true, copy: n.path }, {}));
      }
      if (n.logRef) {
        kids.push(kit.button({ copyPath: true, label: t("kit.run.open_log"), kind: "secondary", icon: "go-to-file", busyOnClick: false, onClick: function () { ctx.openRef(n.logRef); } }));
      }
      // Every warning and error has its fix in the same line (style guide 7.11).
      // A flow's own line (Fix This Language) sends its language instead of a brief's key and has no close button.
      const payload = card.payload || { card: card.key };
      if (n.fix) {
        kids.push(kit.button({ label: n.fix.label, kind: "secondary", onClick: function () { ctx.op(n.fix.op, payload); } }));
      }
      if (!card.payload) {
        kids.push(kit.iconButton("close", t("problems.notice.dismiss"), function () { ctx.op("dismissBrief", payload); }));
      }
      return kit.statusFrame(el("div", { class: "pr-notice", role: "status" }, kids), n.tone);
    }

    /** The brief's own lines: its path (clickable, with Copy Path), its files, and the sentence to paste it. */
    function briefMade(card, guided) {
      const b = card.brief;
      const out = [];
      out.push(el("p", { class: "kit-muted" }, [kit.relTime(b.madeAt, "problems.brief.made")]));
      out.push(el("div", { class: "kit-actions" }, [
        kit.button({ label: t("problems.brief.copy"), icon: "copy", onClick: function () { ctx.op("copyBrief", { card: card.key }); } }),
        kit.button({ copyPath: true, label: t("problems.brief.open"), icon: "go-to-file", busyOnClick: false, onClick: function () { ctx.openRef(b.mdRef); } }),
        // Inside Fix This Language the flow's own Check Result checks every brief and says the sentence once.
        guided ? null : kit.button({ label: t("problems.brief.check"), icon: "checklist", title: t("problems.brief.check_tip"),
          onClick: function () { ctx.op("checkBrief", { card: card.key }); } })]));
      // One plain sentence: where the brief goes and what happens next.
      if (!guided) { out.push(el("p", { class: "kit-muted", text: t("problems.brief.how") })); }
      out.push(el("div", { class: "pr-line pr-path" }, [el("span", { class: "kit-muted", text: t("problems.brief.file") }),
        el("code", { class: "kit-path", text: b.mdPath }), kit.fixButton({ /* icon-only Copy Path: its name is the title and aria-label (kit.copyPathButton) */ isPath: true, copy: b.mdPath }, {})]));
      if (b.files.length) {
        const rows = b.files.map(function (f) {
          return el("div", { class: "pr-line pr-path" }, [el("code", { class: "kit-path", text: f.path }),
            el("span", { class: "kit-muted", text: tp("problems.brief.files_row", f.items) }),
            kit.button({ copyPath: true, label: t("problems.brief.open_file"), kind: "secondary", icon: "go-to-file", busyOnClick: false,
              ariaLabel: t("problems.brief.open_file_aria", { file: f.file }), onClick: function () { ctx.openRef(f.ref); } })]);
        });
        out.push(kit.fold({ id: "fold.problems.brief.files." + card.key, title: t("problems.brief.files"), count: b.files.length,
          class: "engines-more", children: rows }).node);
      }
      if (card.earlier && !card.result) {
        out.push(el("p", { class: "kit-muted" }, [t("problems.brief.earlier", { summary: card.earlier.summary }), " ",
          kit.relTime(card.earlier.at)]));
      }
      return out;
    }

    /** The button of a hub action (next_actions id) for a block, or null for one that has no button here. */
    function briefAction(card, action, left) {
      const r = card.result;
      if (action.id === "followup_brief") {
        return kit.button({ label: tp("problems.brief.followup", left), icon: "copy", onClick: function () { ctx.op("followupBrief", { card: card.key }); } });
      }
      if (action.id === "queue_for_next_run") {
        return kit.button({ label: t("problems.brief.queue"), title: t("problems.brief.queue_tip"), onClick: function () { ctx.op("queueBrief", { card: card.key }); } });
      }
      if (action.id === "undo") {
        return kit.button({ label: t("problems.brief.undo"), icon: "discard", title: t("problems.brief.undo_tip"), onClick: function () { ctx.op("undoBrief", { card: card.key }); } });
      }
      if (action.id === "open_file" && action.ref) {
        return kit.button({ copyPath: true, label: t("problems.brief.open_file"), kind: "secondary", icon: "go-to-file", busyOnClick: false,
          ariaLabel: t("problems.brief.open_file_aria", { file: action.path || "" }), onClick: function () { ctx.openRef(action.ref); } });
      }
      // open_folder: the fix of a warning about a deleted file (its path is the nearest folder that still exists). The
      // same open-by-token path as Open File; the extension shows a folder in the system file manager.
      if (action.id === "open_folder" && action.ref) {
        return kit.button({ copyPath: true, label: t("problems.brief.open_folder"), kind: "secondary", icon: "folder-opened", busyOnClick: false,
          ariaLabel: t("problems.brief.open_folder_aria", { folder: action.path || "" }), onClick: function () { ctx.openRef(action.ref); } });
      }
      if (action.id === "check_meaning" && r && r.counts.fixed) {
        return kit.button({ label: t("problems.brief.meaning"), title: t("problems.brief.meaning_tip"), onClick: function () { ctx.op("meaningBrief", { card: card.key }); } });
      }
      return null;
    }

    /** The checked result: verdict, counts, reasons, warnings with their fixes, per-text next steps and the hub's buttons. */
    function briefResult(card, guided) {
      const r = card.result;
      const out = [];
      const left = r.counts.total - r.counts.fixed;
      out.push(el("p", { class: "pr-brief-verdict", text: r.summary }));
      out.push(el("p", { class: "kit-muted", text: t("problems.brief.counts", { fixed: kit.number(r.counts.fixed), total: kit.number(r.counts.total), open: kit.number(left) }) }));
      r.reasons.forEach(function (reason) {
        out.push(el("p", { class: "kit-muted", text: tp("problems.brief.reason", reason.count, { text: reason.text }) }));
      });
      // Each warning is its sentence and the button that clears it, in this block (style guide 7.11).
      r.warnings.forEach(function (w) {
        // open_file and open_folder buttons belong to one path, so they match on it; the others match on the id alone.
        const byPath = w.fix === "open_file" || w.fix === "open_folder";
        const fix = r.actions.filter(function (a) { return a.id === w.fix && (!byPath || a.path === w.path); })[0]
          || (byPath && w.ref ? { id: w.fix, ref: w.ref, path: w.path } : null);
        const kids = [el("span", { class: "pr-text", text: w.text })];
        if (w.path) { kids.push(el("code", { class: "kit-path", text: w.path })); }
        const b = fix ? briefAction(card, fix, left) : null;
        if (b) {
          kids.push(b);
        } else {
          // Fix: a warning whose fix id this screen has no button for (an id from a newer hub, or an action the hub did not
          // list) was drawn as a bare sentence, so the person saw a problem and no way out (style guide 7.11). It now
          // says what to do in plain words.
          kids.push(el("span", { class: "kit-muted pr-text", text: t("problems.brief.warning_manual") }));
        }
        out.push(el("div", { class: "pr-line", role: "status" }, kids));
      });
      if (r.items.length) {
        const rows = r.items.map(function (i) {
          return el("div", { class: "pr-line pr-failed-row" }, [
            el("span", { class: "pr-text", text: t("problems.brief.item", { key: i.key, language: i.locale, state: t("problems.brief.state." + i.state) }) }),
            el("span", { class: "kit-muted pr-text", text: [i.whyNow, i.next].filter(Boolean).join(" ") })]);
        });
        out.push(kit.fold({ id: "fold.problems.brief.items." + card.key, title: t("problems.brief.items"), count: r.items.length,
          class: "engines-more", children: rows }).node);
      }
      // Inside Fix This Language the flow has the one Undo AI Edits; a warning keeps its own fix button above.
      // A warning that already draws its own Open File / Open Folder button does not get the same button again below.
      const buttons = r.actions.filter(function (a) { return !(guided && a.id === "undo") && !((a.id === "open_file" || a.id === "open_folder") && r.warnings.some(function (w) { return w.path === a.path && w.fix === a.id; })); })
        .map(function (a) { return briefAction(card, a, left); }).filter(Boolean);
      if (buttons.length) { out.push(el("div", { class: "kit-actions" }, buttons)); }
      // Hide nothing: why Undo is not offered, and what the checks cannot tell.
      // Fix (style guide 7.11): the reason is a sentence about a state the person cannot change by reading. Check Result is its
      // fix only when reading the edits again can clear it (nothing changed yet, or the Undo of another brief). Fix: it was
      // drawn for every reason, including a file edited since the check, a first backup that is gone and a first brief never
      // checked, which a new read cannot clear: the button did nothing and the real fix was missing. Those reasons come with
      // warnings that carry their own Open File / Open Folder button just above, so that button is the fix and this line stays a
      // plain sentence (a second button here would repeat it).
      if (!r.undo.available && !r.undo.undone && r.undo.reason) {
        const warnedWithFix = r.warnings.some(function (w) { return w.fix === "open_file" || w.fix === "open_folder"; });
        const line = [el("span", { class: "kit-muted pr-text", text: r.undo.reason })];
        // Fix: for "chain_unchecked" (nothing was checked after an edit yet) the hub's backup-folder warning made
        // warnedWithFix true and so hid Check Result, yet a new check is exactly what clears that reason: it records what
        // the AI tool left and offers Undo. The folder fix stays on its own warning line; Check Result sits beside this
        // reason. Every other reason keeps the rule above (a read cannot clear it).
        const checkClears = r.undo.reasonCode === "chain_unchecked";
        if (!warnedWithFix || checkClears) {
          line.push(kit.button({ label: t("problems.brief.check"), icon: "checklist", kind: "secondary", title: t("problems.brief.check_tip"),
            onClick: function () { ctx.op("checkBrief", { card: card.key }); } }));
        }
        out.push(el("div", { class: "pr-line" }, line));
      }
      if (r.meaningNote) { out.push(el("p", { class: "kit-muted", text: r.meaningNote })); }
      return out;
    }

    /** One brief's block. */
    function briefCard(card, guided, owned) {
      const kids = [el("p", { class: "pr-brief-head" }, [el("strong", { text: card.title }), " ",
        el("span", { class: "kit-muted", text: tp("problems.brief.head", card.items, { language: card.language }) +
          (card.parts > 1 ? " " + t("problems.brief.part", { part: kit.number(card.part), parts: kit.number(card.parts) }) : "") })])];
      if (card.stage === "plan") {
        kids.push(el("p", { class: "kit-muted", text: t("problems.brief.what", { language: card.language }) }));
        // While Fix This Language makes this language's briefs the button is off and the reason is shown beside it.
        kids.push(el("div", { class: "kit-actions" }, [
          kit.button({ label: t("problems.brief.make"), icon: "sparkle", title: t("problems.brief.make_tip"), disabled: Boolean(owned) || Boolean(state.flowRunning),
            onClick: function () { ctx.op("makeBrief", { card: card.key }); } })]));
        if (owned) { kids.push(el("p", { class: "kit-muted", text: t("problems.guided.owns", { language: card.language }) })); }
        else if (state.flowRunning) { kids.push(el("p", { class: "kit-muted", text: state.flowRunning })); }
      } else {
        briefMade(card, guided).forEach(function (node) { kids.push(node); });
        if (card.result) { briefResult(card, guided).forEach(function (node) { kids.push(node); }); }
      }
      const note = briefNote(card);
      if (note) { kids.push(note); }
      // The run bar, the question and the result of this block's clicks open here, under its buttons (style guide 7.14).
      kids.push(kit.runSlot("handover:" + card.key));
      return el("div", { class: "pr-brief" }, kids);
    }

    /**
     * Language files that cannot be read (owner bug report, contacts' app_bn.arb): one card per file, never counted as
     * clean or missing. A file with git conflict markers shows what Resolve Conflict will do (conflicts, the texts a
     * person must choose with both versions) and its button in the same card (style guide 7.11); any other invalid JSON
     * says where the reader gave up and that no automatic fix exists. The run bar, result and Undo open in the card's
     * slot (7.14). Information is never hidden: every text left for a person is in the closed section under the button.
     */
    function drawBrokenFiles() {
      const files = state.brokenFiles || [];
      const key = JSON.stringify(files);
      if (key === brokenShown) { return; }
      brokenShown = key;
      parts.broken.replaceChildren();
      if (!files.length) { return; }
      const cards = files.map(function (f) {
        const where = f.line ? { line: kit.number(f.line), column: f.column ? kit.number(f.column) : "" } : null;
        const kids = [];
        if (f.kind === "conflict") {
          kids.push(el("p", { text: tp("problems.broken.conflict", f.blocks || 1, { language: f.language, line: where ? where.line : "" }) }));
        } else {
          kids.push(el("p", { text: t(f.column ? "problems.broken.json_column" : "problems.broken.json",
            { language: f.language, line: where ? where.line : "", column: where ? where.column : "" }) }));
        }
        kids.push(el("div", { class: "pr-line pr-path" }, [el("code", { class: "kit-path", text: f.file }),
          f.ref ? kit.button({ copyPath: true, label: t("problems.broken.open"), kind: "secondary", icon: "go-to-file", busyOnClick: false,
            ariaLabel: t("problems.broken.open_aria", { file: f.file }), onClick: function () { ctx.openRef(f.ref); } }) : null]));
        if (f.kind !== "conflict") {
          // No fix exists for a grammar error: the card says so and where to look (style guide 7.11, a sentence instead).
          kids.push(el("p", { class: "kit-muted", text: t("problems.broken.json_fix") }));
        } else if (f.refused) {
          kids.push(el("p", { text: t("problems.broken.refused", { reason: f.refused }) }));
          kids.push(el("p", { class: "kit-muted", text: t("problems.broken.refused_fix") }));
        } else {
          // Nothing left for a person: one sentence; else the count of texts to choose, in its plural form.
          kids.push(el("p", { class: "kit-muted", text: f.needsPersonCount
            ? tp("problems.broken.preview", f.needsPersonCount, { decided: kit.number(f.decided) })
            : t("problems.broken.preview_clear", { decided: kit.number(f.decided) }) }));
          if (f.token) {
            kids.push(el("div", { class: "kit-actions" }, [
              kit.button({ label: t("problems.broken.resolve"), icon: "git-merge",
                ariaLabel: t("problems.broken.resolve_aria", { file: f.file }),
                onClick: function () { ctx.confirm(f.token); } })]));
          }
          // The next step stays with the person: the tool edits the file only, git's merge is theirs to finish.
          kids.push(el("p", { class: "kit-muted", text: t("problems.broken.after") }));
          if (f.needsPersonCount) {
            // Both versions of every undecided text, one row each; nothing is cut except past the tool's list limit.
            const rows = f.needsPerson.map(function (p) {
              return el("div", { class: "pr-broken-person" }, [
                // Static key per reason (tie / neither / notes, from conflict_markers.py): the strings-key guard
                // rejects keys built by concatenation, so each reason names its key in full. An unknown reason
                // falls back to the tie wording so the row is never left without an explanation.
                el("div", {}, [el("code", { class: "kit-path", text: p.key }), " ", el("span", { class: "kit-muted", text:
                  p.reason === "neither" ? t("problems.broken.person_neither")
                    : p.reason === "notes" ? t("problems.broken.person_notes")
                      : t("problems.broken.person_tie") })]),
                p.english ? el("div", { class: "kit-muted", text: t("problems.broken.person_english", { text: p.english }) }) : null,
                el("div", { text: t("problems.broken.person_kept", { text: p.ours }) }),
                el("div", { text: t("problems.broken.person_other", { text: p.theirs }) })]);
            });
            if (f.truncated) { rows.push(el("p", { class: "kit-muted", text: tp("problems.broken.person_more", f.needsPersonCount - f.needsPerson.length) })); }
            kids.push(kit.fold({ id: "fold.problems.broken.person." + f.file, title: t("problems.broken.person_title"),
              count: Number(f.needsPersonCount) || 0, level: "attention", class: "engines-more", children: rows }).node);
          }
        }
        // The run bar, the result and Undo open here, under the button (style guide 7.14).
        kids.push(kit.runSlot("broken:" + f.file));
        return el("div", { class: "pr-broken" }, kids);
      });
      parts.broken.appendChild(kit.fold({ id: "fold.problems.broken", title: t("problems.broken.title"), count: files.length,
        level: "problem", open: true, class: "pr-failed", children: cards }).node);
    }

    /**
     * Removed translations (C12 points 1-2): how many texts were removed, by a click or by the setting "Always remove
     * broken translations", and the texts that keep breaking, each with its help in the same card (style guide 7.11):
     * Show Text (its row offers Edit, which writes it by hand, and Add to Glossary) and Choose Another Model.
     * Closed by default; it asks for attention only while a text keeps breaking.
     */
    function drawRemovals() {
      parts.removals.replaceChildren();
      const r = state.removals;
      if (!r) { return; }
      const children = [];
      if (r.unreadable) {
        // Fix: "Use Refresh" was a sentence; the card carries the button that reads the record again.
        children.push(el("div", { class: "pr-line" }, [el("span", { class: "pr-text", text: t("problems.removals.unreadable") }), retryButton()]));
      } else if (r.texts) {
        children.push(el("p", { text: tp("problems.removals.text", r.texts, { removals: kit.number(r.removals) }) }));
        if (r.bySetting) {
          children.push(el("p", { class: "kit-muted", text: tp("problems.removals.by_setting", r.bySetting) }));
        }
      } else {
        children.push(el("p", { class: "kit-muted", text: t("problems.removals.none") }));
      }
      // Where the setting is changed, with its state, so the card says why texts left by themselves.
      children.push(el("div", { class: "pr-line" }, [
        el("span", { class: "pr-text kit-muted", text: t(r.alwaysRemove ? "problems.removals.setting_on" : "problems.removals.setting_off") }),
        kit.button({ label: t("problems.removals.settings"), kind: "link", icon: "arrow-right", busyOnClick: false,
          onClick: function () { ctx.command("saropaTranslate.openScreen", "settings"); } })]));
      if (r.repeats) {
        children.push(el("p", { class: "pr-check-line", text: tp("problems.removals.repeats", r.repeats) }));
        (r.top || []).forEach(function (line) {
          const words = { id: line.key, language: line.language, count: kit.number(line.count) };
          children.push(el("div", { class: "pr-line pr-removal" }, [
            el("span", { class: "pr-text", text: t("problems.removals.line", words) + (line.rejected
              ? " " + tp("problems.removals.line_rejected", line.rejected) : "") }),
            kit.button({ label: t("problems.removals.show"), kind: "secondary", busyOnClick: false,
              ariaLabel: t("problems.button.aria", { action: t("problems.removals.show"), row: line.key }),
              onClick: function () { ctx.op("showRemoved", { key: line.key, locale: line.locale }); } }),
            kit.button({ label: t("problems.removals.model"), kind: "secondary", icon: "arrow-right", busyOnClick: false,
              ariaLabel: t("problems.button.aria", { action: t("problems.removals.model"), row: line.key }),
              onClick: function () { ctx.command("saropaTranslate.openScreen", "engines"); } })]));
        });
      }
      parts.removals.appendChild(kit.fold({ id: "fold.problems.removals", title: t("problems.removals.title"), count: Number(r.texts) || 0,
        level: r.repeats || r.unreadable ? "attention" : null, class: "pr-removals", children: children }).node);
    }

    /** The severity chips with the check's exact counts. */
    function drawChips() {
      const totals = state.totals || {};
      const items = [
        // No red icon on the Must Fix chip (plan 4.7b): the top block is the one marker of broken texts.
        { id: "broken", label: t("problems.chip.broken"), count: totals.broken || 0, tone: null },
        { id: "warning", label: t("problems.chip.warning"), count: totals.warnings || 0, tone: "warn" },
        { id: "missing", label: t("problems.chip.missing"), count: totals.missing || 0, tone: "missing" },
        { id: "unused", label: t("problems.chip.unused"), count: totals.unused === null || totals.unused === undefined ? null : totals.unused,
          tone: totals.unused ? "warn" : null }
      ];
      // A zero count is not a status: it keeps its number but gets no color, border or icon.
      items.forEach(function (item) { if (item.count === 0) { item.tone = null; } });
      parts.chips.update(items, view.severity);
    }

    /** The active filters as removable chips (plan 7.5: "German x"). */
    function drawFilters() {
      const items = [];
      if (view.locale) { items.push({ id: "locale", label: languageName(view.locale) }); }
      if (view.kind) { items.push({ id: "kind", label: t("problems.kind." + view.kind) }); }
      if (view.search) { items.push({ id: "search", label: t("problems.filter.search", { text: view.search }) }); }
      // The fix filter set from the action bar's link or button, removable like every other filter.
      if (view.fix) { items.push({ id: "fix", label: t(view.fix === "none" ? "problems.filter.no_fix" : "problems.filter.check") }); }
      // The step shown as a list (Show as List), removable like every other filter.
      if (view.step) { items.push({ id: "step", label: t("problems.filter.step", { step: stepName(view.step.level, view.step.id) }) }); }
      parts.filters.update(items);
    }

    /**
     * The problems marked as known, left out of the list or shown in it: one link that says what the click does.
     * Fix: they were a filter chip ("3 known problems hidden") whose x was the way to SHOW them, which read as
     * "remove", and a state that hides rows looked like a filter the reader had set.
     */
    function drawKnown() {
      parts.known.replaceChildren();
      parts.known.hidden = !state.known;
      if (!state.known) { return; }
      parts.known.appendChild(kit.button({ label: tp(view.showKnown ? "problems.known.leave_out" : "problems.known.show", state.known,
        { count: kit.number(state.known) }), kind: "link", icon: view.showKnown ? "eye-closed" : "eye", busyOnClick: false,
        onClick: function () {
          view.showKnown = !view.showKnown;
          remember();
          draw();
        } }));
    }

    /**
     * One language shown while the shared list was cut short: its own list is asked for by itself, so
     * the texts behind its counts are all reachable (read only; the extension reads it once per check).
     */
    function loadLanguage() {
      if (state.status !== "attention" || !view.locale || !state.truncated || state.rowsLocale === view.locale) { return; }
      const asked = view.locale + "|" + state.checkedAt;
      if (asked === askedLanguage) { return; }
      askedLanguage = asked;
      ctx.op("loadLanguage", { locale: view.locale });
    }

    /**
     * The check's list was cut (500 rows per kind): the uncut list is asked for once per check (item 31), so every
     * text can be reached and no "not every text is listed" line is needed. Read only.
     */
    function loadEverything() {
      if (state.status !== "attention" || !state.truncated || state.snapshot === "failed") { return; }
      const asked = "all|" + state.checkedAt;
      if (asked === askedAll) { return; }
      askedAll = asked;
      ctx.op("loadAll");
    }

    /** One-line facts under the filters: the uncut list being read or failed, the unused search still running. */
    function drawLines() {
      parts.lines.replaceChildren();
      // Item 31: "Not every text is listed" is gone; the uncut list is read instead, and this line says so meanwhile.
      if (state.snapshot === "loading") {
        parts.lines.appendChild(el("p", { class: "kit-muted pr-pending" }, [kit.spinner(), el("span", { text: t("problems.line.listing_all") })]));
      }
      // The uncut list could not be read: the warning with its fix in the same line (style guide 7.11).
      const all = state.snapshot === "failed" ? state.snapshotFailed || {} : null;
      if (all) {
        parts.lines.appendChild(kit.statusFrame(el("div", { class: "pr-notice", role: "status" }, [
          kit.status({ level: "attention", compact: true }).node,
          el("span", { class: "pr-notice-text", text: all.reason ? t("problems.line.all_failed") + " " + all.reason : t("problems.line.all_failed") }),
          // Fix (UX redesign 5.2): gray, not the blue "action" kind; the tab keeps one blue button.
          kit.button({ label: t("problems.line.try_again"), kind: "secondary", icon: "refresh",
            onClick: function () { ctx.op("loadAll", { retry: true }); } }),
          all.logRef ? kit.button({ copyPath: true, label: t("kit.run.open_log"), kind: "secondary", icon: "go-to-file", busyOnClick: false,
            onClick: function () { ctx.openRef(all.logRef); } }) : null
        ]), "attention"));
      }
      // The shown language's own list could not be read: the warning sits where its rows would be, with its
      // fix in the same line (style guide 7.11): Try Again reads it once more; Open Log when a log was written.
      const failed = state.rowsFailed;
      if (failed && view.locale === failed.locale) {
        parts.lines.appendChild(kit.statusFrame(el("div", { class: "pr-notice", role: "status" }, [
          kit.status({ level: "attention", compact: true }).node,
          // A read refused before it started adds the refusal's own sentence (what to do), after the fact.
          el("span", { class: "pr-notice-text", text: failed.reason
            ? t("problems.line.language_failed", { language: failed.name }) + " " + failed.reason
            : t("problems.line.language_failed", { language: failed.name }) }),
          // Fix (UX redesign 5.2): gray, not the blue "action" kind; the tab keeps one blue button.
          kit.button({ label: t("problems.line.try_again"), kind: "secondary", icon: "refresh",
            onClick: function () { ctx.op("loadLanguage", { locale: failed.locale, retry: true }); } }),
          failed.logRef ? kit.button({ copyPath: true, label: t("kit.run.open_log"), kind: "secondary", icon: "go-to-file", busyOnClick: false,
            onClick: function () { ctx.openRef(failed.logRef); } }) : null
        ]), "attention"));
      }
      if (state.unusedPending) {
        parts.lines.appendChild(el("p", { class: "kit-muted pr-pending" }, [kit.spinner(), el("span", { text: t("problems.line.unused_pending") })]));
      }
    }

    // ------------------------------------------------------------ the list

    /**
     * The body of a group the check counted but whose texts are not listed yet (the check cuts a long list): it opened
     * empty. It now says the texts are being read, or that the read failed, with its Try Again.
     */
    function unlistedNote() {
      if (state.snapshot === "failed") {
        return el("div", { class: "pr-line" }, [el("span", { class: "pr-text", text: t("problems.line.all_failed") }),
          kit.button({ label: t("problems.line.try_again"), kind: "secondary", icon: "refresh",
            onClick: function () { ctx.op("loadAll", { retry: true }); } })]);
      }
      // With the whole list read, a counted group with no rows holds only rows hidden as known or shown above: nothing
      // is being listed, so the note would stay forever.
      if (filtered() || !state.truncated) { return null; }
      return el("p", { class: "kit-muted", text: t(state.flowRunning ? "problems.line.listing_after" : "problems.line.listing_group") });
    }

    /** The list groups for the current filters and grouping (the missing texts are drawn by drawMissing). */
    function listGroups() {
      const rows = listRows();
      const errors = state.errors || {};
      const busy = state.busy || [];
      const toRow = function (row) {
        // Item 31: one compact line per row (flag, language, ID, a short problem and the first action); a click opens
        // the full card, which is built only then, so a page of 50 rows costs 50 lines.
        return { id: row.id, label: rowLabel(row), compact: compactLine(row), action: firstAction(row),
          content: function () { return rowContent(row, { skip: firstActionId(row) }); }, busy: busy.indexOf(row.id) >= 0, error: errors[row.id] || null,
          // Maybe-used rows are neutral information (nothing here is wrong): no status border and no badge, so the
          // group is not a pile of warnings the person cannot clear.
          // Broken rows carry no marker either (plan 4.7b, 5.4): the top block is the one marker for broken texts.
          level: row.kind === MAYBE_USED || row.severity === "broken" ? null : kit.level(SEVERITY_TONES[row.severity]),
          word: row.kind === MAYBE_USED || row.severity === "broken" ? "" : t("problems.severity." + row.severity) };
      };
      if (view.groupBy === "language") {
        const order = (state.languages || []).map(function (l) { return l.locale; });
        const groups = order.map(function (locale) {
          const mine = rows.filter(function (r) { return r.locale === locale && r.severity !== "unused" && r.kind !== "short_label"; });
          const worst = SEVERITIES.find(function (s) { return mine.some(function (r) { return r.severity === s; }); });
          // A language whose worst is broken gets no red group marker: the top block carries that one fact.
          return { id: "lang:" + locale, title: languageName(locale), tone: worst && worst !== "broken" ? SEVERITY_TONES[worst] : null, count: mine.length,
            countLabel: countUnit(textCount(mine)), fix: groupFix(mine), rows: mine.map(toRow) };
        });
        // Fix: uncertain texts were listed and counted with the unused ones; they are their own group now.
        const unused = rows.filter(function (r) { return r.severity === "unused" && r.kind !== MAYBE_USED; });
        groups.push({ id: "lang:unused", title: t("problems.kind.unused"), detail: t("problems.meaning.unused"), tone: "warn",
          count: unused.length, rows: unused.map(toRow) });
        const maybe = rows.filter(function (r) { return r.kind === MAYBE_USED; });
        groups.push({ id: "lang:" + MAYBE_USED, title: t("problems.kind.maybe_used"), detail: t("problems.meaning.maybe_used"),
          tone: null, count: maybe.length, rows: maybe.map(toRow) });
        // Thousands of these would bury every language, so they stay one group here too.
        const labels = rows.filter(function (r) { return r.kind === "short_label"; });
        const whole = (state.groups || []).find(function (g) { return g.id === LABEL_GROUP; });
        if (whole) { groups.push(labelGroup(whole, labels, toRow)); }
        return groups.filter(function (g) { return g.rows.length; });
      }
      // The Missing kind has its own view, grouped by language, so it is no group of this list.
      return (state.groups || []).filter(function (g) { return g.severity !== "missing"; }).map(function (g) {
        const mine = rows.filter(function (r) { return r.group === g.id; });
        if (g.id === LABEL_GROUP) { return labelGroup(g, mine, toRow); }
        // Unfiltered, the check's exact count is shown (rows may have been cut short); filtered, the rows shown.
        const exact = !filtered() && (view.showKnown || !state.known);
        const count = exact ? g.count : mine.length;
        // Broken groups get no red edge or title marker (plan 4.7b): the block above is the one marker.
        return { id: g.id, title: t("problems.kind." + g.kind), detail: groupDetail(g, mine),
          tone: g.kind === MAYBE_USED || g.severity === "broken" ? null : SEVERITY_TONES[g.severity],
          count: count, countLabel: g.kind === MAYBE_USED ? null : countUnit(count),
          // History open keeps the per-row Fix of a filtered view; otherwise each cause carries its own one button.
          fix: view.history ? groupFix(mine) : null, action: view.history ? null : [causeButton(g), keepButton(g)],
          note: mine.length || !g.count ? null : unlistedNote(), rows: mine.map(toRow) };
        // Fix: a cause the check counted but whose texts were not listed yet (a big project's list is cut) vanished, so
        // 3,847 broken texts were not on the screen at all. A group with a count stays, also while its rows load.
      }).filter(function (g) { return g.rows.length || g.count; });
    }

    /**
     * One cause's one gray action on its summary row (plan 5.3; owner: fix what the tool can, hand over what it cannot).
     * Fix N writes the cause's rule fixes, for every text of the cause and not only those on screen (the extension acts
     * on the group). A cause with no rule fix gets Hand Over: every text of the cause in one file for an AI or a person,
     * whose answers come back through Import Fixes. Null for maybe used and unused (nothing to fix or hand over).
     */
    function causeButton(g) {
      if (g.kind === MAYBE_USED || g.severity === "unused" || g.severity === "missing") { return null; }
      if (g.ruleFix && !writeOff()) {
        return kit.button({ label: tp("problems.group.fix", g.ruleFix, { count: kit.number(g.ruleFix) }), kind: "secondary", icon: "wrench",
          title: t("problems.cause.fix_tip"), onClick: function () { ctx.op("fix", { group: g.id }); } });
      }
      return kit.button({ label: t("problems.cause.hand_over"), kind: "secondary", icon: "export", title: t("problems.cause.hand_over_tip"),
        onClick: function () { ctx.op("export", { filters: { severity: g.severity, kind: g.kind } }); } });
    }

    /**
     * Keep All for a rule code (english_left_untranslated, unreadable_text, short_label_suspicious): keeps every text of the
     * group as it is, or with a language chosen only that language's, through the same "It's Fine" records as the row button.
     * It runs on the click and the result line offers Undo (no question). Null when changes are off, for another kind, or
     * while a search narrows the list (the action covers the whole kind, not the matches).
     */
    function keepButton(g) {
      if (writeOff() || view.search || KEEP_KINDS.indexOf(g.kind) < 0) { return null; }
      const label = view.locale ? t("problems.keep.language", { language: languageName(view.locale) })
        : tp("problems.keep.group", g.count, { count: kit.number(g.count) });
      return kit.button({ label: label, kind: "secondary", icon: "check", title: t("problems.keep.tip"),
        onClick: function () { ctx.op("keepKind", { kind: g.kind, locale: view.locale || null }); } });
    }

    /**
     * The closed fold's one line: broken and warning texts with how many causes each, from the check's exact totals.
     * A filter or search opens the fold, so its matches are on screen.
     */
    function paintCauses(groups) {
      const causes = function (sev) { return groups.filter(function (g) { return g.id.indexOf(sev + ":") === 0; }).length; };
      const totals = state.totals || {};
      const parts_ = [];
      if (totals.broken) { parts_.push(tp("problems.causes.broken", totals.broken, { count: kit.number(totals.broken), causes: kit.number(causes("broken")) })); }
      if (totals.warnings) { parts_.push(tp("problems.causes.warnings", totals.warnings, { count: kit.number(totals.warnings), causes: kit.number(causes("warning")) })); }
      parts.causes.update({ note: parts_.join(" ") || null, count: causes("broken") + causes("warning") });
      if (filtered()) { parts.causes.reveal(); }
    }

    /** The unit of a group's count, as its tooltip (plan 4.7b: a bare number does not say what it counts). */
    function countUnit(count) {
      return tp("problems.group.count", count, { count: kit.number(count) });
    }

    /**
     * A kind group's detail on its closed summary row (plan 4.7b): how many texts in how many languages, then what to
     * do. The spread is left out of the maybe-used and unused groups, whose rows are patterns or English texts.
     */
    function groupDetail(g, mine) {
      const meaning = t(groupMeaning(g.kind));
      if (g.kind === MAYBE_USED || g.severity === "unused" || !mine.length) { return meaning; }
      const languages = {};
      mine.forEach(function (r) { languages[r.locale] = true; });
      // Unfiltered, the extension's count over every row: the screen holds only part of a big group.
      const n = !filtered() && g.languages ? g.languages : Object.keys(languages).length;
      const spread = tp("problems.group.spread", n, { count: kit.number(n) });
      return spread + " " + meaning;
    }

    /**
     * The one gray action on a closed group's summary row (plan 5.3), naming its number: write the group's fixes by rule,
     * or show its suggestions to check. None in an out-of-date window (the block says why) or for a group with neither.
     */
    function groupFix(mine) {
      if (writeOff()) { return null; }
      const rule = mine.filter(byRule);
      if (rule.length) {
        return { label: tp("problems.group.fix", textCount(rule), { count: kit.number(textCount(rule)) }), kind: "secondary",
          title: t("problems.button.fix_tip"), onClick: function () { ctx.op("fix", { ids: rule.map(function (r) { return r.id; }) }); } };
      }
      const check = mine.filter(needsCheck);
      if (check.length) {
        return { label: tp("problems.group.check", textCount(check), { count: kit.number(textCount(check)) }), kind: "secondary",
          onClick: function () { view.fix = "check"; draw(); } };
      }
      return null;
    }

    /**
     * The string id of a group's "what to do" sentence. Held texts name Translate Again only when the rows offer it
     * (model runs allowed); otherwise the sentence names Edit alone, so it never points at a button that is not there.
     */
    function groupMeaning(kind) {
      if (kind === HELD && !state.translation) { return "problems.meaning.plural_held_edit"; }
      return "problems.meaning." + kind;
    }

    /** The one entry for the short labels: its count, its rows and the button for all of them. */
    function labelGroup(group, mine, toRow) {
      const wide = !view.locale && !view.search;
      const count = wide && (view.showKnown || !state.known) ? group.count : mine.length;
      // The button covers every language, so it is not offered while the list shows a part of them.
      // Fix: the button was left out while any question was open; it stays now (a click replaces the question).
      const action = wide ? kit.button({ label: tp("problems.labels.dismiss", group.count), icon: "check",
        onClick: function () { ctx.op("dismissLabels"); } }) : null;
      // Narrowed to one language, Keep All offers that language's labels (the all-languages button above is not shown).
      return { id: group.id, title: t("problems.kind.short_label"), detail: t("problems.meaning.short_label"), tone: "warn",
        count: count, action: [action, wide ? null : keepButton(group)], rows: mine.map(toRow) };
    }

    /**
     * True when a row shows the button of an action. A suggestion to check (R-P14) swaps Fix for Accept and Reject:
     * one click never writes a suggestion a person has not read, and the row's own Accept is that reading.
     */
    function rowOffers(row, action) {
      if (action === "accept" || action === "reject") { return needsCheck(row); }
      if (action === "fix") { return byRule(row) && row.actions.indexOf("fix") >= 0; }
      return row.actions.indexOf(action) >= 0;
    }

    /**
     * Why a row has no safe fix, in plain words: the repair tool's own sentence, else the screen's words for a
     * suggestion turned down here, else a general line that still names the next step.
     */
    function whyText(row) {
      if (row.skip.reasonKey === REJECTED) { return t("problems.why.rejected"); }
      return row.skip.reason || t("problems.why.none");
    }

    /** A row's one line (item 31): flag and language, the text ID, and its problem in a few words. */
    function compactLine(row) {
      const lang = languageName(row.locale);
      // Fix (item 5): rows without a fix showed the check's raw detail here (codes such as "plural_number_outside" or
      // rule IDs). The line now says the kind in plain words, a held text why it is held, and a row without a safe
      // fix the tool's plain reason; the raw detail stays in the open card ("Found").
      // A row with no button says why in its one line (owner: every row has a button or a why-no-fix sentence).
      const what = row.kind === HELD ? heldWhy(row) : row.skip ? whyText(row)
        : row.kind === MAYBE_USED ? t("problems.why.maybe_used")
        // A row with hand tools has a button (Open For Translators), so only a row with neither says it has no button.
        : !firstActionId(row) && !(row.translatorActions && row.translatorActions.length) ? t("problems.why.no_button") : t("problems.kind." + row.kind);
      // An unused text or a name pattern has no translation to compare: its one line is all there is to say.
      if (row.severity === "unused" || row.kind === MAYBE_USED) {
        return el("span", { class: "pr-compact" }, [el("code", { class: "pr-id kit-muted", text: row.key }),
          el("span", { class: "pr-compact-what kit-muted", text: what })]);
      }
      // Owner: the rows of a group showed an ID and a few words, so opening a group told nothing. Each row now shows the
      // English, the text the file holds now, and what is wrong, without another click.
      const value = row.value === null || row.value === undefined
        ? el("span", { class: "kit-muted", text: t("problems.row.not_translated") })
        : el("bdi", { dir: "auto", lang: row.locale, text: row.value });
      // A row whose line is only the kind's name also gets the kind's sentence, which says what is wrong.
      const more = what === t("problems.kind." + row.kind) ? t(groupMeaning(row.kind)) : "";
      return el("span", { class: "pr-compact pr-compact-texts" }, [
        el("span", { class: "pr-compact-head" }, [kit.flag(row.locale, { label: lang, name: lang }),
          el("span", { class: "pr-lang", text: lang }), el("code", { class: "pr-id kit-muted", text: row.key })]),
        el("span", { class: "pr-compact-line" }, [el("span", { class: "kit-muted", text: t("problems.row.english") + " " }),
          el("bdi", { lang: "en", text: row.english })]),
        el("span", { class: "pr-compact-line" }, [el("span", { class: "kit-muted", text: t("problems.row.translation") + " " }), value]),
        el("span", { class: "pr-compact-line" }, [el("span", { class: "kit-muted", text: t("problems.row.wrong") + " " }),
          el("span", { class: "pr-compact-what", text: what }), more ? el("span", { class: "kit-muted", text: " " + more }) : null])]);
    }

    /**
     * The first action a row offers, as a small button on its one line (item 31). Writes off in an out-of-date window,
     * as on the card. Null when the row offers no button.
     */
    function firstAction(row) {
      const action = firstActionId(row);
      // No button of its own: the hand tools are the way on, so the line offers the tab that holds them.
      if (!action) { return translatorsButton(row); }
      const off = writeOff();
      const blocked = Boolean(off) && (action === "fix" || action === "accept");
      // Fix (item 7): the compact Fix had a generic name and no tooltip; it now says what Fix is (fixed rules, no new
      // translation, a backup), as the card's Fix does.
      const fixTip = action === "fix" ? t("problems.button.fix_tip") : null;
      const button = kit.button({ label: t("problems.button." + action), disabled: blocked, title: blocked ? off : fixTip,
        ariaLabel: t("problems.button.aria", { action: fixTip || t("problems.button." + action), row: rowLabel(row) }),
        // Accept as Is writes on its click too, so it shows its busy look at once like the other writes.
        busyOnClick: action === "fix" || action === "accept" || action === "removeUnused" || action === "acceptHeld",
        // Read Suggestion only opens the card (its Accept is there); every other action runs as on the card.
        onClick: function () { if (action === READ) { openCard(row.id); return; } rowAction(currentRow(row.id) || row, action); } });
      button.dataset.row = row.id;
      button.dataset.act = action;
      return button;
    }

    /**
     * True for a garbage row whose finding is a word said twice in a row (hub loop.adjacent; the row carries the
     * English detail "the word 'X' is said twice in a row", not the check id).
     */
    function adjacentFound(row) {
      return row.kind === "garbage" && /^the word .+ is said twice in a row$/.test(String(row.detail || ""));
    }

    /**
     * A plural check's finding in plain words, or null for any other row. Fix (owner: "something about plural" that
     * could not be understood): the card showed the check's own line, such as "restCount: de does not use ['few']".
     */
    function pluralFound(row) {
      if (row.kind !== "plural_broken") { return null; }
      const detail = String(row.detail || "");
      const pick = PLURAL_FOUND.filter(function (p) { return p[0].test(detail); })[0];
      if (!pick) { return null; }
      const listed = /\[([^\]]*)\]/.exec(detail);
      const forms = listed ? listed[1].split(",").map(function (f) { return f.replace(/['"\s]/g, ""); }).filter(Boolean)
        .map(function (f) { return PLURAL_FORM_WORDS[f] ? t(PLURAL_FORM_WORDS[f]) : f; }).join(", ") : "";
      return t(pick[1], { language: languageName(row.locale), forms: forms });
    }

    /**
     * The id of the first action a row offers as a button, or undefined. Fix (item 1, R-P14): a suggestion to check
     * led with Accept on its closed line, which showed only the kind, so it could be written unseen. Its line now
     * leads with Read Suggestion, which opens the card with the before, the after and Accept.
     */
    function firstActionId(row) {
      if (needsCheck(row)) { return READ; }
      return ROW_BUTTONS.filter(function (a) { return rowOffers(row, a); })[0];
    }

    /**
     * Hold code (hub parking.HOLD_CODES) -> the string key of its sentence; "<key>_unnamed" is the same sentence when
     * the model is not known. One entry per code: a hub test (test_held_reasons.py) reads this table and fails when a
     * hold code has no entry or its strings are missing from problems.en.json.
     */
    const HELD_WHY_KEYS = {
      plural_number_outside: "problems.held.why",
      plural_singular_kept: "problems.held.why_singular",
      repeated_words: "problems.held.why_repeat",
    };
    /** The sentence for a hold code without its own entry: neutral, and it still says what to do. */
    const HELD_WHY_OTHER = "problems.held.why_other";

    /** Why a held text is held, in the screen's own words (its detail is the tool's stable code, not a sentence). */
    function heldWhy(row) {
      // Fix (review): every code but the singular one read as the fixed-number hold, so a new hold code was shown
      // with another hold's reason. Each code now has its own sentence, and an unknown one the neutral sentence.
      const key = Object.prototype.hasOwnProperty.call(HELD_WHY_KEYS, row.detail) ? HELD_WHY_KEYS[row.detail] : HELD_WHY_OTHER;
      // A known model is named in the sentence; without one the "_unnamed" wording says "The model".
      return row.model ? t(key, { model: row.model }) : t(key + "_unnamed");
    }

    /**
     * Open a compact row's card (its form lives there). Fix: this clicked the row's toggle found in the page, a
     * workaround that missed rows not on screen; the list's own openRow opens it wherever it is. A row of the Missing
     * view or the walk-through is not in the list: its form is drawn in place, so nothing needs opening.
     */
    function openCard(id) {
      if (parts.list) { parts.list.openRow(id); }
    }

    /**
     * The look of "Save on Overview" beside a project-list change. Fix (item 8): it was always blue, a second primary
     * beside the top block's; it is gray while the block holds the tab's primary. Its label says where the save
     * happens (item 12): the click only opens Overview, whose Save to Project bar writes.
     */
    function saveKind() {
      return blockPrimary ? "secondary" : "action";
    }

    /** The row's name for its checkbox ("German: appTitleCount"). */
    function rowLabel(row) {
      return row.severity === "unused" ? row.key : t("problems.row.label", { language: languageName(row.locale), id: row.key });
    }

    /** Draw the list, keeping an edit field's focus and caret across the redraw. */
    function drawList() {
      const active = root.document.activeElement;
      // The inline bars' boxes keep focus and caret the same way as the edit field.
      const editing = active && active.classList && (active.classList.contains("pr-edit-input") || active.classList.contains("pr-bar-input"))
        ? active : null;
      const caret = editing && typeof editing.selectionStart === "number" ? [editing.selectionStart, editing.selectionEnd] : null;
      // A redraw rebuilds each row's buttons, so the focused one is named now and found again after.
      const held = !editing && active && active.dataset && active.dataset.act ? { row: active.dataset.row, act: active.dataset.act } : null;
      const groups = listGroups();
      parts.list.update(groups);
      paintCauses(groups);
      // Only missing texts left (or the Missing chip chosen): the empty list would say "No problems
      // match" above them, so it steps aside and the Missing view stands alone.
      const missingShownNow = drawMissing();
      if (!groups.length && missingShownNow) { parts.list.node.hidden = true; }
      // A filter or a search asks to see the matches, so their groups open (not remembered as a choice).
      // The short labels stay closed until opened, as before.
      if (filtered()) {
        groups.forEach(function (g) {
          if (g.id !== LABEL_GROUP && g.rows.length) { parts.list.reveal(g.rows[0].id); }
        });
      }
      forgetGoneRows();
      attachMenus();
      if (editing && editing.focus) {
        editing.focus();
        if (caret && editing.setSelectionRange) { editing.setSelectionRange(caret[0], caret[1]); }
      }
      if (held) { focusRowButton(held.row, held.act); }
      if (pendingSelect) {
        const ids = pendingSelect;
        pendingSelect = null;
        ids.forEach(function (id) { parts.list.reveal(id); });
        parts.list.select(ids);
        revealSelected();
      }
    }

    /**
     * Redraw the cards of rows after a row's form opened or closed: the walk-through's card in the top block and the
     * list. Both, since the row may be the one the walk-through shows.
     */
    function redrawRows() {
      if (walk) { drawHead(state.status || "not_checked"); }
      drawList();
    }

    /** Put the keyboard on one row's button (after a redraw, or when its small form closes); the walk-through's too. */
    function focusRowButton(id, act) {
      const found = Array.prototype.slice.call(holder.querySelectorAll("button"))
        .find(function (b) { return b.dataset.row === id && b.dataset.act === act; });
      if (found && found.focus) { found.focus(); }
    }

    /** Bring the first selected row into view and put the keyboard on its checkbox. */
    function revealSelected() {
      // A NodeList has no find(); copy it first.
      const first = Array.prototype.slice.call(parts.list.node.querySelectorAll("li.kit-row"))
        .find(function (li) { return li.classList.contains("is-selected"); });
      if (!first) { return; }
      if (typeof first.scrollIntoView === "function") { first.scrollIntoView({ block: "center", behavior: kit.reducedMotion() ? "auto" : "smooth" }); }
      const box = first.querySelectorAll("input.kit-row-box")[0];
      if (box) { box.focus(); }
    }

    /** Drop editors, pickers and menus of rows that left the state. */
    function forgetGoneRows() {
      const ids = {};
      (state.rows || []).forEach(function (r) { ids[r.id] = true; });
      [editors, pickers, bars].forEach(function (store) {
        Object.keys(store).forEach(function (id) {
          if (!ids[id]) {
            if (store[id].preview) { store[id].preview.destroy(); }
            delete store[id];
          }
        });
      });
      Object.keys(menus).forEach(function (id) {
        if (!ids[id]) { menus[id].destroy(); delete menus[id]; }
      });
    }

    /** Right-click and the menu keys on each row open its menu (attached once per row node). */
    function attachMenus() {
      parts.list.node.querySelectorAll("li.kit-row").forEach(function (li) {
        const id = li.dataset.id;
        // Item 31: a compact row's card (where its menu was made) is built only when opened, so the menu of a row on
        // the page is made here; only built rows (one page per open group) get one.
        const data = currentRow(id);
        if (!menus[id] && data) {
          menus[id] = kit.menu({ label: t("problems.menu.label", { row: rowLabel(data) }), items: menuItems(data),
            onSelect: function (choice) { rowAction(currentRow(id) || data, choice); } });
        }
        const menu = menus[id];
        if (menu && li.dataset.menu !== "on") {
          menu.attach(li);
          li.dataset.menu = "on";
        }
      });
    }

    /** The menu entries of a row: every action that applies, with each place of use. */
    function menuItems(row) {
      const items = [];
      const add = function (id, icon, label) { items.push({ id: id, icon: icon, label: label }); };
      row.actions.forEach(function (action) {
        // An action with its own button on the row is not listed again here (the same words twice per row).
        if (ROW_BUTTONS.indexOf(action) >= 0) { return; }
        if (action === "fix") { add("fix", "wrench", t("problems.action.fix")); }
        if (action === "edit") { add("edit", "edit", t("problems.action.edit")); }
        if (action === "fine") { add("fine", "check", t("problems.action.fine")); }
        // The items below that only this menu offers use menu strings, which name what they act on.
        if (action === "keepText") { add("keepText", "lock", t("problems.menu.keep_text")); }
        if (action === "keepWord") { add("keepWord", "lock", t("problems.menu.keep_word")); }
        if (action === "allowDiff") { add("allowDiff", "pass", t("problems.action.allow_diff")); }
        if (action === "glossary") { add("glossary", "book", t("problems.menu.glossary")); }
        if (action === "remove") { add("remove", "trash", t("problems.menu.remove")); }
        // Wrong-script text: one run takes it back to English, with a backup and Undo (no model).
        if (action === "revertEnglish") { add("revertEnglish", "history", t("problems.menu.revert")); }
        if (action === "removeUnused") { add("removeUnused", "trash", t("problems.action.remove_unused")); }
        if (action === "meaning") { add("meaning", "beaker", t("problems.menu.meaning")); }
        if (action === "where") {
          // The first place is the link on the row; only the further places are listed in the menu.
          row.where.forEach(function (w, i) { if (i > 0) { add("where:" + i, "go-to-file", t("problems.action.open_place", { place: w.label })); } });
        }
      });
      return items;
    }

    /**
     * Remove the named unused texts. With the extension's one-click token (plan 9.8: one click, backup, Undo) the
     * button first names its rows, then sends the token, which the tool takes as its "yes"; a plain op is not a
     * click, so without a token the extension asks first.
     */
    function removeUnused(ids, from) {
      // "from" names a button outside the rows and the action bar (the block, the totals line), so the run shows there.
      const where = from ? { ids: ids, from: from } : { ids: ids };
      if (state.removeUnusedClick) {
        ctx.op("removeUnusedAt", where);
        ctx.confirm(state.removeUnusedClick);
        return;
      }
      ctx.op("removeUnused", where);
    }

    /**
     * Remember where a row's click came from while a walk-through is open, so its result line goes to the right card
     * once the row has left (slotOf). A row the walk shows now (walkIds) is not in the list below, so a click on it
     * came from the walk; any other row was clicked in the list. Fix (review): every row the walk had ever shown
     * counted as the walk's, so after Next a click on an earlier row, back in the list, put its line in the block.
     */
    function noteWalkClick(id) {
      // Without a walk every line goes by its card alone (slotOf), so there is nothing to remember.
      if (!walk || !walk.anchors) { return; }
      const anchor = "row:" + id;
      const at = walk.anchors.indexOf(anchor);
      // A row the walk shows now: the click came from the walk.
      if (walkIds.indexOf(id) >= 0) {
        // Once only, so a second click on the same row does not add it twice.
        if (at < 0) { walk.anchors.push(anchor); }
      } else if (at >= 0) {
        // The same row clicked again from the list: its newest line belongs under the list, not the block.
        walk.anchors.splice(at, 1);
      }
    }

    /** Run one row action (a button or a menu entry). */
    function rowAction(row, action) {
      // Before the op goes, so the line of its result is placed by where this click came from.
      noteWalkClick(row.id);
      if (action === "fix") { ctx.op("fix", { ids: [row.id] }); return; }
      // Accept writes the suggestion the person just read; Reject sets it aside (nothing is written).
      // Every row of the text goes along, so the text's fixes by rule are written with it (it leaves the path whole).
      // "row" names the card of the click: a text with two problems sends two ids, and its run still shows there.
      if (action === "accept") { ctx.op("accept", { ids: textIds(row), row: row.id }); return; }
      if (action === "reject") { ctx.op("reject", { id: row.id }); return; }
      if (action === "remove") { ctx.op("remove", { ids: [row.id] }); return; }
      if (action === "revertEnglish") { ctx.op("revertEnglish", { ids: [row.id] }); return; }
      if (action === "removeUnused") { removeUnused([row.id]); return; }
      if (action === "keepText") { ctx.op("keepText", { id: row.id }); return; }
      if (action === "meaning") { ctx.op("meaning", { ids: [row.id] }); return; }
      // The extension asks first (inline): it runs a model, and only the confirm click starts it.
      if (action === "retry") { ctx.op("retry", { id: row.id }); return; }
      // Retranslate only marks the text for the next run (levels queue); it starts no model and uses no go-ahead.
      if (action === "retranslate") { ctx.op("retranslate", { ids: [row.id] }); return; }
      // Accept as Is: one click writes the held answer as it is (a backup and Undo, so no question first).
      if (action === "acceptHeld") { ctx.op("acceptHeld", { id: row.id }); return; }
      if (action === "where" && row.where[0]) { ctx.openRef(row.where[0].ref); return; }
      if (action === "file" && row.file) { ctx.openRef(row.file.ref); return; }
      if (action.indexOf("where:") === 0) {
        const place = row.where[Number(action.slice(6))];
        if (place) { ctx.openRef(place.ref); }
        return;
      }
      // Edit, It's Fine and Keep a Word open their own small form inside the row.
      if (action === "edit") { editors[row.id] = editors[row.id] || { value: row.value || "", from: "edit" }; }
      // Write by Hand: the same field, started from the held answer without its fixed number. A field already open
      // keeps what was typed in it (opening again never throws work away); only Save Text and its confirm write.
      if (action === "handEdit") {
        editors[row.id] = editors[row.id] || (row.draft ? { value: row.draft, from: "handEdit", draft: true } : { value: row.value || "", from: "edit" });
      }
      if (action === "fine" || action === "keepWord") { pickers[row.id] = { kind: action, reason: FINE_REASONS[0] }; }
      // The two project-list bars start from the row's own texts: the English as the term, the translation as is.
      if (action === "allowDiff") { bars[row.id] = { kind: "allowDiff", reason: "" }; }
      if (action === "glossary") { bars[row.id] = { kind: "glossary", term: row.english, translation: row.value || "" }; }
      redrawRows();
      // A form opened from a compact line lives in the row's card: the card opens with it.
      openCard(row.id);
      focusForm(row.id);
    }

    /** Put the keyboard in a row's newly opened form. */
    function focusForm(id) {
      const editor = editors[id];
      if (editor && editor.input) { editor.input.focus(); return; }
      const picker = pickers[id];
      if (picker && picker.first) { picker.first.focus(); return; }
      const bar = bars[id];
      if (bar && bar.first) { bar.first.focus(); }
    }

    /** The stretches to fold on one side of a held card ("before" or "after"): none unless its toggle is on. */
    function heldFoldsOf(row, side) {
      return heldFolded[row.id] && row.heldFolds ? row.heldFolds[side] || [] : [];
    }

    /** The answer a held card shows, which Accept as Is writes: a repeat row's own answer, else the draft. */
    function heldAnswerOf(row) {
      return row.heldAnswer || row.draft;
    }

    /**
     * "Show Changes Only" on a held card: one text link (a row never carries a boxed button) that folds the unchanged
     * stretches of both texts and, pressed again ("Show Full Text"), shows them whole. It redraws the two texts in
     * place, so focus stays on it. Nothing is sent or written: the saved text and what Accept as Is saves come from
     * the tool, never from what is drawn.
     */
    function foldToggle(row, value, answer) {
      const button = kit.button({ label: t("problems.row.show_changes_only"), kind: "link", busyOnClick: false,
        onClick: function () {
          heldFolded[row.id] = !heldFolded[row.id];
          fillHeld(value, row.value, row.heldMarks.before, heldFoldsOf(row, "before"));
          fillHeld(answer, heldAnswerOf(row), row.heldMarks.after, heldFoldsOf(row, "after"));
          setFoldLabel(button, row);
        } });
      setFoldLabel(button, row);
      return button;
    }

    /**
     * The toggle's label and accessible name for the row's current choice (also after a redraw, which reads
     * heldFolded). Fix (review): every held card's toggle had the same name, so a screen reader's list of buttons
     * could not tell them apart; the name now carries the row, as the row's other buttons do (problems.button.aria).
     * Fix (review): aria-expanded said "collapsed" while a screen reader still read the whole text (the folded
     * stretches stay as sr-only text), so it is not set: the label alone says what the press does.
     */
    function setFoldLabel(button, row) {
      const label = t(Boolean(heldFolded[row.id]) ? "problems.row.show_full_text" : "problems.row.show_changes_only");
      button.querySelectorAll(".btn-label")[0].textContent = label;
      button.setAttribute("aria-label", t("problems.button.aria", { action: label, row: rowLabel(row) }));
    }

    /**
     * The content of one row: language, English, translation, the safe fix, actions and open forms. `opts.lead` names
     * the action drawn blue (the walk-through's step action); in the list no row button leads.
     */
    function rowContent(row, opts) {
      const lead = opts && opts.lead ? opts.lead : null;
      const off = writeOff();
      const lang = languageName(row.locale);
      // The row and action ids let focusRowButton find a button again after a redraw.
      const mark = function (button, action) {
        button.dataset.row = row.id;
        button.dataset.act = action;
        return button;
      };
      const head = row.kind === MAYBE_USED
        // One summary row per blocking pattern: the pattern, how many texts it holds and the file they are in.
        ? el("div", { class: "pr-row-head" }, [kit.icon("symbol-string"), el("code", { class: "pr-id", text: row.key }),
          el("span", { class: "pr-tag", text: tp("problems.maybe.count", row.count || 1) }),
          el("span", { class: "pr-file kit-muted", text: t("problems.unused.file", { file: row.resource }) })])
        : row.severity === "unused"
        ? el("div", { class: "pr-row-head" }, [kit.icon("symbol-string"), el("code", { class: "pr-id", text: row.key }),
          el("span", { class: "pr-file kit-muted", text: t("problems.unused.file", { file: row.resource }) })])
        // Grouped by language, the group title already names the language, so the row shows only the text ID;
        // grouped by kind the language name stays (no code: the flag and name say it once).
        : el("div", { class: "pr-row-head" }, [
          view.groupBy === "language" ? null : kit.flag(row.locale, { label: lang, name: lang }),
          view.groupBy === "language" ? null : el("span", { class: "pr-lang", text: lang }),
          el("code", { class: "pr-id kit-muted", text: row.key }),
          row.known ? el("span", { class: "pr-tag", text: t("problems.row.known") }) : null]);
      // The open issue this row belongs to in the tool's record: one link, so the history is one click away.
      if (row.issue) {
        head.appendChild(mark(kit.button({ label: t("problems.row.issue", { number: kit.number(row.issue) }), kind: "secondary", icon: "issues",
          ariaLabel: t("problems.row.issue_aria", { number: kit.number(row.issue), row: rowLabel(row) }), busyOnClick: false,
          onClick: function () { ctx.op("openIssue", { id: row.id }); } }), "issue"));
      }
      const lines = [];
      if (row.severity !== "unused") {
        lines.push(el("div", { class: "pr-line" }, [el("span", { class: "pr-label", text: t("problems.row.english") }),
          el("span", { class: "pr-text", lang: "en", text: row.english })]));
        // Fix (item 14): a text written in code has no translation by nature (it is not in a translation file yet),
        // so its card said "Not translated yet" wrongly; that line is left out for it.
        if (row.kind !== IN_CODE) {
          // A held row whose card compares its two texts marks where the file's text differs from the held answer
          // (heldMarks, from the row model), so the reader sees what Accept as Is would change without reading both.
          const value = row.value === null ? el("span", { class: "pr-text kit-muted", text: t("problems.row.not_translated") })
            : row.repair ? marked(row.value, row.repair.highlight.before)
            : row.heldMarks ? heldMarked(row.value, row.heldMarks.before, heldFoldsOf(row, "before"))
            : el("span", { class: "pr-text", text: row.value });
          // The translation is marked with its language, so a screen reader reads it in that language.
          if (row.value !== null) { value.setAttribute("lang", row.locale); }
          // A held row's text also takes its language's direction, marked or not (heldDirection).
          if (row.kind === HELD && row.value !== null) { heldDirection(value, row); }
          // Fix (review): a held row said "Not translated yet" over the text its file holds. That text is now on the
          // row, named "Kept text" (the run kept it and did not write its answer); the language name labels the rest.
          // Fix (second harden pass): a text changed after the park (or one the tool cannot vouch for) is not the text
          // the run kept, so only a row the tool marks kept says "Kept text"; any other says "Text in the file".
          const valueLabel = row.kind === HELD && row.value !== null
            ? t(row.kept ? "problems.row.kept_text" : "problems.row.file_text") : lang;
          lines.push(el("div", { class: "pr-line" }, [el("span", { class: "pr-label", text: valueLabel }), value]));
          // Fix (review): Accept as Is wrote an answer the card never showed (it was drawn only in Edit's field). The
          // answer it writes is shown here, beside the text it replaces, so the click saves what was read.
          // A row whose Accept as Is the tool would refuse (heldBlocked) shows the answer too, so the two texts the
          // sentence below asks to compare are both on the card.
          if ((rowOffers(row, "acceptHeld") || row.heldBlocked) && row.draft) {
            // The answer's side of the comparison: its own changed words marked, the rest plain.
            const answer = heldDirection(row.heldMarks ? heldMarked(heldAnswerOf(row), row.heldMarks.after, heldFoldsOf(row, "after"))
              : el("span", { class: "pr-text", text: heldAnswerOf(row) }), row);
            lines.push(el("div", { class: "pr-line pr-held-answer" }, [el("span", { class: "pr-label", text: t("problems.row.held_answer") }), answer]));
            // "Show Changes Only", offered only when the row model found a stretch long enough to fold (heldFolds
            // implies marks on both texts). Fix (review): in the answer line's third column it narrowed the answer
            // beside the file's text; it now has its own line, under the texts in their column (an empty label cell
            // keeps the column), so both texts are equally wide.
            if (row.heldMarks && row.heldFolds && row.value !== null) {
              lines.push(el("div", { class: "pr-line pr-held-fold" }, [el("span", { class: "pr-label" }),
                mark(foldToggle(row, value, answer), "foldHeld")]));
            }
          }
          // Fix (second harden pass, item 2): Accept as Is was offered where the tool would always refuse. Without the
          // button the card says why, naming the fix on this same card (Write by Hand or Edit; style guide 7.11).
          if (row.heldBlocked) {
            lines.push(el("p", { class: "kit-muted pr-held-blocked", text: t(HELD_BLOCKED_KEYS[row.heldBlocked] || HELD_BLOCKED_KEYS.text_unknown) }));
          }
        }
        if (row.repair) {
          const fix = marked(row.repair.after, row.repair.highlight.after);
          fix.setAttribute("lang", row.locale);
          lines.push(el("div", { class: "pr-line pr-fix" }, [el("span", { class: "pr-label", text: t("problems.row.fix") }), fix]));
          // Item 7: the compact line carries this row's Fix, so the card has no Fix button; it says what Fix is here,
          // as the button's tooltip does.
          if (opts && opts.skip === "fix") {
            lines.push(el("p", { class: "kit-muted pr-explain", text: t("problems.button.fix_tip") }));
          }
          // Fix (owner feedback, plan 4.7b): the tag "Read before writing" gave no instruction and no action. A
          // suggestion to check now says what to check, and its row offers Accept, Edit and Reject (R-P14).
          if (needsCheck(row)) {
            lines.push(el("p", { class: "pr-check-line", text: t("problems.row.check_plural") }));
          }
        }
        // A broken row with no safe fix says why, with its next step as the row's buttons (Edit; Translate Again for
        // a plural form that needs new words, D8). R-P15: the reason used to be a count in the action bar only.
        if (row.skip) {
          lines.push(el("div", { class: "pr-line pr-why" }, [el("span", { class: "pr-label", text: t("problems.row.why") }),
            el("span", { class: "pr-text", text: whyText(row) })]));
        }
      } else if (row.dynamic) {
        // Fix: every row repeated the same instruction and a "Why" disclosure. The group header now says what to do
        // once; a row says only its own fact (why this pattern blocks the proof) and a few example IDs.
        lines.push(el("p", { class: "kit-muted", text: t("problems.unused.reason." + (row.detail || "dynamic_prefix")) }));
        if (row.examples && row.examples.length) {
          lines.push(el("p", { class: "kit-muted pr-examples" }, [el("code", { text: row.examples.join(", ") +
            ((row.count || 0) > row.examples.length ? ", ..." : "") })]));
        }
      } else if (row.detail === "english_only") {
        // English-only project: no Remove button (nothing but the English file holds the text), so say the next step.
        lines.push(el("p", { class: "kit-muted", text: t("problems.unused.english_only") }));
      }
      // Each button names its row to a screen reader: many rows carry the same visible words.
      const named = function (action) {
        return t("problems.button.aria", { action: t("problems.button." + action), row: rowLabel(row) });
      };
      // Where the text sits: "Plural forms broken" alone did not say where. Fix: the place was dead text, with an
      // Open File button further down; the place itself opens the file now.
      // Fix (style guide 5.2 rules 2 and 5): it sits inside a list row's card and opens a file in the editor, so it is a
      // quiet row button with the go-to-file icon (the row rule in buttons.css draws it), not a link.
      if (row.file) {
        lines.push(el("div", { class: "pr-line" }, [el("span", { class: "pr-label", text: t("problems.row.file") }),
          mark(kit.button({ label: row.file.label, ariaLabel: named("file"), icon: "go-to-file", busyOnClick: false,
            onClick: function () { ctx.openRef(row.file.ref); } }), "file")]));
      }
      // A row known only from the full problem list has no places of use, so no Open in Code: the card says where to
      // look instead (plain information, not a warning; Open File below still opens its translation file).
      if (row.placesUnknown) {
        lines.push(el("p", { class: "kit-muted pr-places-unknown", text: t("problems.row.places_unknown", { id: row.key }) }));
      }
      // C12 points 1-2: this text was removed before. Removed twice or more, it keeps breaking: the line says how to help,
      // with the help in the row (Edit writes it by hand, Add to Glossary in the menu) and Choose Another Model here.
      if (row.removed) {
        const again = row.removed.repeat;
        lines.push(el("div", { class: "pr-line pr-removed" }, [el("span", { class: "pr-label", text: t("problems.row.removed") }),
          el("span", { class: "pr-text" + (again ? " pr-check-line" : " kit-muted"), text: tp(again ? "problems.row.removed_again" : "problems.row.removed_once",
            row.removed.count, { setting: kit.number(row.removed.bySetting) }) }),
          // Fix (style guide 5.2 rule 2): a row-card action that opens a tab is a quiet row button (arrow-right), not a link.
          again ? mark(kit.button({ label: t("problems.removals.model"), icon: "arrow-right", busyOnClick: false,
            ariaLabel: named("model"), onClick: function () { ctx.command("saropaTranslate.openScreen", "engines"); } }), "model") : null]));
      }
      if (row.kind === HELD) {
        // Why this text is held, in the screen's own words (detail is the tool's stable code, not a sentence).
        lines.push(el("div", { class: "pr-line" }, [el("span", { class: "pr-label", text: t("problems.row.why") }),
          el("span", { class: "pr-text kit-muted", text: heldWhy(row) })]));
      } else if (row.file && row.detail && !isCode(row.detail)) {
        // A word said twice in a row (loop.adjacent): the hub's raw sentence names the word in English only, so the card
        // says it in the screen's own words and adds what to do (same wording as the tool's check list).
        const adjacent = adjacentFound(row);
        lines.push(el("div", { class: "pr-line" }, [el("span", { class: "pr-label", text: t("problems.row.found") }),
          // The screen's own sentence follows the screen's language; the tool's raw English detail stays marked "en".
          el("span", adjacent ? { class: "pr-text kit-muted", text: t("problems.loop.adjacent.what") }
            : { class: "pr-text kit-muted", lang: "en", text: pluralFound(row) || row.detail })]));
        if (adjacent) {
          lines.push(el("div", { class: "pr-line" }, [el("span", { class: "pr-label", text: t("problems.row.todo") }),
            el("span", { class: "pr-text", text: t("problems.loop.adjacent.fix") })]));
        }
      }
      // The compact line already carries the first action (item 31): its card does not repeat that button.
      const buttons = ROW_BUTTONS.filter(function (a) { return rowOffers(row, a) && a !== (opts && opts.skip); }).map(function (action) {
        // Fix says what it is before the click (R-P11): by fixed rules, no new translation, a backup and Undo.
        const fixTip = action === "fix" ? t("problems.button.fix_tip") : null;
        // An out-of-date window keeps Fix and Accept off, with the reason as their tip (item 28).
        const blocked = Boolean(off) && (action === "fix" || action === "accept");
        return mark(kit.button({ label: t("problems.button." + action), title: blocked ? off : fixTip, disabled: blocked,
          kind: action === lead && !blocked ? "action" : null,
          ariaLabel: fixTip ? t("problems.button.aria", { action: fixTip, row: rowLabel(row) }) : named(action),
          // Writes show their busy look at once (Accept as Is included); Reject only redraws the row.
          busyOnClick: action === "fix" || action === "accept" || action === "removeUnused" || action === "acceptHeld", onClick: function () { rowAction(row, action); } }), action);
      });
      // The first place of use is a link on the row; further places are in the menu.
      if (row.actions.indexOf("where") >= 0) {
        buttons.push(mark(kit.button({ label: t("problems.button.where"), ariaLabel: named("where"), kind: "secondary", icon: "go-to-file",
          busyOnClick: false, onClick: function () { rowAction(row, "where"); } }), "where"));
      }
      const items = menuItems(row);
      const menu = menus[row.id] || (menus[row.id] = kit.menu({ label: t("problems.menu.label", { row: rowLabel(row) }), items: items,
        onSelect: function (id) { rowAction(currentRow(row.id) || row, id); } }));
      menu.update(items);
      // With every action already a button there is nothing left for the menu, so it shows no button.
      if (items.length) { buttons.push(mark(menu.button, "menu")); }
      // A text with no rule fix is for a person who reads the language: the card says where its hand tools are.
      if (!row.repair && row.kind !== HELD && row.severity !== "missing") {
        const handOff = translatorsButton(row);
        if (handOff) { buttons.push(handOff); }
      }
      // A bar whose change went through closes; its green line takes its place in the row.
      const note = (state.notes || {})[row.id] || null;
      if (note && bars[row.id] && bars[row.id].sent) { delete bars[row.id]; }
      return el("div", { class: "pr-row" }, [head, el("div", { class: "pr-lines-box" }, lines),
        el("div", { class: "pr-row-actions" }, buttons), editorFor(row), pickerFor(row), barFor(row),
        // The change is only in the tool's copy of the project until saved: the button that saves sits in the line.
        note ? kit.statusFrame(el("p", { class: "pr-note", role: "status" }, [kit.icon("pass", { tone: "ok" }), el("span", { text: note }),
          kit.button({ label: t("problems.note.save"), kind: saveKind(), busyOnClick: false,
            // W9: the Save to Project bar is on Setup > Languages (Overview's place is gone), on another screen.
            onClick: function () { ctx.command("saropaTranslate.openScreen", "languages"); } })]), "ok")
          : null,
        // This row's run bar, question and result line appear here, under the button that was clicked.
        kit.runSlot("row:" + row.id)]);
    }

    // ------------------------------------------------------------ the Missing view

    /**
     * The languages the Missing view lists, each with the count its line says. Unsearched, the count is
     * the check's exact one per language (the rows may be cut short at 500), less known texts hidden by
     * the known filter; a search counts the texts that match. A language with nothing left is left out.
     */
    function missingLanguages() {
      // Another chip or another kind chosen: the Missing view has nothing to show.
      if (view.severity && view.severity !== "missing") { return []; }
      // The check's own total is the authority: none missing means no language line at all.
      if (!(state.totals && state.totals.missing)) { return []; }
      if (view.kind && view.kind !== "missing") { return []; }
      return (state.languages || []).filter(function (l) { return !view.locale || l.locale === view.locale; })
        .map(function (l) {
          const rows = missingRowsOf(l.locale);
          const hiddenKnown = view.showKnown ? 0 : (state.rows || []).filter(function (r) {
            return isMissing(r) && r.known && r.locale === l.locale;
          }).length;
          const count = view.search ? rows.length : Math.max(0, (l.missing || 0) - hiddenKnown);
          return { locale: l.locale, name: l.name, count: count, rows: rows };
        })
        .filter(function (l) { return l.count > 0; });
    }

    /**
     * Draw the Missing view: a next-step line, then one line per language ("French: 4,660 not
     * translated") with Translate These and a Show Texts toggle. Rows are built only for open languages,
     * a page at a time, so a project with thousands of untranslated texts stays light. Returns true when
     * the view is shown.
     */
    function drawMissing() {
      const node = parts.missing;
      node.replaceChildren();
      const langs = missingLanguages();
      node.hidden = !langs.length;
      if (!langs.length) { return false; }
      // A focus request for one missing text: open its language at the page that holds it.
      if (missingFocus) {
        langs.forEach(function (l) {
          const at = l.rows.map(function (r) { return r.id; }).indexOf(missingFocus);
          if (at >= 0) {
            missingOpen[l.locale] = true;
            missingShown[l.locale] = Math.max(missingShown[l.locale] || MISSING_PAGE, Math.ceil((at + 1) / MISSING_PAGE) * MISSING_PAGE);
          }
        });
      }
      const next = el("p", { class: "pr-miss-next" }, [
        el("span", { text: t("problems.missing.next") }),
        // The recheck shows in the screen header (spinner and step); the button turns busy at once. Fix (item 8): it
        // was blue beside the tab's primary; it is a gray secondary step now, named without "Check" (style guide 7.1).
        kit.button({ label: t("problems.missing.check_again"), kind: "secondary", icon: "refresh", busyOnClick: true,
          onClick: function () { ctx.send({ type: "refresh" }); } })
      ]);
      const list = el("ul", { class: "pr-miss-langs", role: "list" }, langs.map(function (l) {
        // W10: each language's Translate These is a text link (it opens the Translate home), so none is primary.
        return missingLanguage(l);
      }));
      kit.append(node, [el("h3", { class: "pr-miss-title", text: t("problems.kind.missing") }), next, list,
        // The run bar and the result line of Translate These (a refused open) appear here.
        kit.runSlot("missing")]);
      if (missingFocus) {
        // A NodeList has no find(); copy it first.
        const target = Array.prototype.slice.call(node.querySelectorAll("li.pr-miss-row"))
          .find(function (li) { return li.dataset.id === missingFocus; });
        missingFocus = null;
        if (target) {
          target.classList.add("is-selected");
          if (typeof target.scrollIntoView === "function") { target.scrollIntoView({ block: "center", behavior: kit.reducedMotion() ? "auto" : "smooth" }); }
        }
      }
      return true;
    }

    /**
     * One language of the Missing view: the count line (with the gray not-translated icon),
     * Translate These, the Show Texts toggle and, when open, its listed texts.
     */
    function missingLanguage(lang) {
      const id = "pr-miss-" + String(lang.locale).replace(/[^A-Za-z0-9_-]/g, "_");
      const area = el("div", { class: "pr-miss-area", id: id, hidden: true });
      // W10 (UX redesign 7.5): Translate These only opens the Translate home with this language (its Translate Only
      // {language} starts the run), so it is never the tab's blue button.
      // Fix (style guide 5.2 rule 4): it was a text link right beside the Show Texts link in the language row, two adjacent
      // links that read as one phrase. It is a quiet row button now (.pr-miss-head is in the quiet-row selector in
      // buttons.css); Show Texts stays the one link, a disclosure toggle.
      const translate = kit.button({ label: t("problems.missing.translate"), icon: "arrow-right", busyOnClick: false,
        ariaLabel: t("problems.missing.translate_aria", { language: lang.name }),
        // Opens Run > Translate; nothing runs from here.
        onClick: function () { ctx.op("translateMissing", { locale: lang.locale }); } });
      const toggle = kit.button({ label: t("problems.missing.show"), kind: "link", icon: "chevron-right", busyOnClick: false,
        ariaLabel: t("problems.missing.show_aria", { language: lang.name }),
        onClick: function () { setLanguageOpen(lang, area, toggle, !missingOpen[lang.locale]); } });
      toggle.setAttribute("aria-controls", id);
      const item = el("li", { class: "pr-miss-lang", dataset: { locale: lang.locale } }, [
        el("div", { class: "pr-miss-head" }, [
          kit.flag(lang.locale, { name: lang.name }),
          el("span", { class: "pr-miss-count", text: tp("problems.missing.language", lang.count, { language: lang.name, count: kit.number(lang.count) }) }),
          // Fix (item 20): the line drew the yellow "Needs attention" status and frame; not translated is the gray
          // missing look (style guide 5.1), one plain icon, with Translate These beside it as its next step.
          kit.icon("circle-outline", { tone: "missing" }),
          translate, toggle]),
        area]);
      setLanguageOpen(lang, area, toggle, Boolean(missingOpen[lang.locale]));
      return item;
    }

    /**
     * Open or close one language's texts. Fix: closing used to hide a list group holding every listed
     * text as a full card, which froze the screen. Closing now only sets "hidden" on this language's
     * small area; opening builds its first page of compact rows once, without redrawing the tab.
     */
    function setLanguageOpen(lang, area, toggle, open) {
      missingOpen[lang.locale] = open;
      toggle.setAttribute("aria-expanded", String(open));
      toggle.querySelectorAll(".btn-label")[0].textContent = t(open ? "problems.missing.hide" : "problems.missing.show");
      toggle.classList.toggle("is-open", open);
      // Built on the first opening only; a later close and open reuse the same rows.
      if (open && !area.dataset.built) { fillLanguage(lang, area); }
      area.hidden = !open;
    }

    /** Fill one language's area: the cap line when the check listed fewer than it counted, a page of rows, Show More. */
    function fillLanguage(lang, area) {
      area.dataset.built = "1";
      area.replaceChildren();
      const shown = Math.min(lang.rows.length, missingShown[lang.locale] || MISSING_PAGE);
      // The check lists at most 500 texts of a kind; the line says plainly that the button covers the rest.
      if (lang.rows.length < lang.count) {
        area.appendChild(el("p", { class: "kit-muted pr-miss-cap", text: t("problems.missing.capped",
          { listed: kit.number(lang.rows.length), count: kit.number(lang.count) }) }));
      }
      const rows = el("ul", { class: "pr-miss-rows", role: "list", "aria-label": t("problems.missing.list_label", { language: lang.name }) },
        lang.rows.slice(0, shown).map(missingRow));
      area.appendChild(rows);
      const rest = lang.rows.length - shown;
      // More listed texts than one page: the next page is one click, never a dead end.
      if (rest > 0) {
        const step = Math.min(MISSING_PAGE, rest);
        area.appendChild(el("div", { class: "pr-miss-more" }, [
          el("span", { class: "kit-muted", text: t("problems.missing.shown", { shown: kit.number(shown), listed: kit.number(lang.rows.length) }) }),
          kit.button({ label: tp("problems.missing.more", step), kind: "link", busyOnClick: false, onClick: function () {
            missingShown[lang.locale] = shown + step;
            fillLanguage(lang, area);
            // The keyboard goes to the first new text, so the reader carries on where the list grew.
            const added = lang.rows[shown];
            if (added) { focusRowButton(added.id, "edit"); }
          } })]));
      }
    }

    /** The menu entries of a compact missing row: the first place of use (no link on the row) and the rest. */
    function missingMenuItems(row) {
      const items = menuItems(row);
      // A compact missing row has no room for a button: its translation file is in the menu.
      if (row.file) { items.unshift({ id: "file", icon: "file", label: t("problems.action.open_place", { place: row.file.label }) }); }
      if (row.actions.indexOf("where") >= 0 && row.where[0]) {
        items.unshift({ id: "where", icon: "go-to-file", label: t("problems.menu.where") });
      }
      return items;
    }

    /**
     * One missing text as a one-line row: its ID, its English and its menu; the hand tools are on For Translators. The language is said once by the line above, so the row never repeats it.
     */
    function missingRow(row) {
      // Edit moved to the For Translators tab with the other hand tools: a missing text is filled by the next translation
      // run (Translate Missing above), and a person who reads the language can write it by hand there.
      const items = missingMenuItems(row);
      const menu = menus[row.id] || (menus[row.id] = kit.menu({ label: t("problems.menu.label", { row: rowLabel(row) }), items: items,
        onSelect: function (id) { rowAction(currentRow(row.id) || row, id); } }));
      menu.update(items);
      if (menu.button && menu.button.dataset) {
        menu.button.dataset.row = row.id;
        menu.button.dataset.act = "menu";
      }
      const note = (state.notes || {})[row.id] || null;
      const li = el("li", { class: "pr-miss-row", dataset: { id: row.id } }, [
        el("div", { class: "pr-miss-line" }, [
          el("code", { class: "pr-id kit-muted", text: row.key }),
          el("span", { class: "pr-miss-en", lang: "en", title: row.english, text: row.english }),
          row.known ? el("span", { class: "pr-tag", text: t("problems.row.known") }) : null,
          items.length ? menu.button : null]),
        editorFor(row), pickerFor(row), barFor(row),
        // A project-list change went through: its green line, with the button that saves it.
        note ? kit.statusFrame(el("p", { class: "pr-note", role: "status" }, [kit.icon("pass", { tone: "ok" }), el("span", { text: note }),
          kit.button({ label: t("problems.note.save"), kind: saveKind(), busyOnClick: false,
            // W9: the Save to Project bar is on Setup > Languages (Overview's place is gone), on another screen.
            onClick: function () { ctx.command("saropaTranslate.openScreen", "languages"); } })]), "ok") : null,
        // A refused write says why in the row that asked.
        (state.errors || {})[row.id] ? el("p", { class: "pr-miss-error", role: "status", text: state.errors[row.id] }) : null,
        kit.runSlot("row:" + row.id)]);
      // Right-click and the menu keys open the row's menu, as on the cards of the grouped list.
      menu.attach(li);
      return li;
    }

    /** The newest copy of a row (a menu chosen after a redraw acts on current data). */
    function currentRow(id) {
      return (state.rows || []).find(function (r) { return r.id === id; }) || null;
    }

    /** The open edit field of a row, kept across redraws, with the live plural preview under it. */
    function editorFor(row) {
      const editor = editors[row.id];
      if (!editor) { return null; }
      if (!editor.node) {
        editor.input = el("textarea", { class: "pr-edit-input", rows: "2", lang: row.locale,
          "aria-label": t("problems.edit.label", { language: languageName(row.locale) }) });
        editor.input.value = editor.value;
        editor.input.textContent = editor.value;
        const preview = root.SaropaPluralPreview && root.SaropaPluralPreview.ready && typeof root.SaropaPluralPreview.create === "function"
          ? root.SaropaPluralPreview.create(ctx, { locale: row.locale, english: row.english, value: editor.value }) : null;
        editor.preview = preview;
        kit.listen(editor.input, "input", "problems editorFor: editor.input input", function () {
          editor.value = editor.input.value;
          // The preview checks the text as it is typed (W2-11 debounces the requests).
          if (preview) { preview.update({ value: editor.value }); }
        });
        const save = kit.button({ label: t("problems.edit.save"), icon: "save", onClick: function () {
          ctx.op("edit", { id: row.id, value: editor.input.value });
        } });
        const cancel = kit.button({ label: t("problems.edit.cancel"), kind: "secondary", busyOnClick: false, onClick: function () {
          if (preview) { preview.destroy(); }
          delete editors[row.id];
          redrawRows();
          // The keyboard goes back to the button that opened the field (Edit or Write by Hand).
          focusRowButton(row.id, editor.from || "edit");
        } });
        kit.listen(editor.input, "keydown", "problems editorFor: editor.input keydown", function (event) {
          // Escape leaves the field the way Cancel does; Ctrl+Enter saves, as in VS Code's own inputs.
          if (event.key === "Escape") { cancel.click(); }
          if (event.key === "Enter" && event.ctrlKey) { save.click(); }
        });
        // A field started from the held answer says so once, so the user knows only the words need fixing (neutral info).
        // A repeated-words draft had a repeat taken out, not a number, so it has its own sentence.
        const hintKey = row.detail === "repeated_words" ? "problems.edit.draft_hint_repeat" : "problems.edit.draft_hint";
        const hint = editor.draft ? el("p", { class: "kit-muted pr-edit-hint", text: t(hintKey) }) : null;
        editor.node = el("div", { class: "pr-edit" }, [hint, editor.input, preview ? preview.node : null, el("div", { class: "kit-actions" }, [save, cancel])]);
      }
      return editor.node;
    }

    /** The open It's Fine reasons or Keep-a-Word choices of a row (pick lists, never a typed field). */
    function pickerFor(row) {
      const picker = pickers[row.id];
      if (!picker) { return null; }
      const close = kit.button({ label: t("problems.edit.cancel"), kind: "secondary", busyOnClick: false, onClick: function () {
        delete pickers[row.id];
        redrawRows();
        // Keep a Word is opened from the menu, It's Fine from its own button.
        focusRowButton(row.id, picker.kind === "fine" ? "fine" : "menu");
      } });
      // Escape leaves the choices the way Cancel does, as in the edit field.
      const escapes = function (node) {
        kit.listen(node, "keydown", "problems pickerFor: node keydown", function (event) {
          if (event.key === "Escape") { close.click(); }
        });
        return node;
      };
      if (picker.kind === "keepWord") {
        const words = row.words.map(function (word) {
          return kit.button({ label: t("problems.keep.word", { word: word }), icon: "lock", onClick: function () {
            ctx.op("keepWord", { id: row.id, word: word });
          } });
        });
        picker.first = words[0] || null;
        return escapes(el("div", { class: "pr-picker", role: "group", "aria-label": t("problems.keep.title") }, [
          el("p", { class: "pr-picker-title", text: t("problems.keep.title") }), el("div", { class: "kit-actions" }, words.concat(close))]));
      }
      const name = "pr-reason-" + row.id;
      const choices = FINE_REASONS.map(function (reason) {
        const input = el("input", { type: "radio", name: name, value: reason, checked: picker.reason === reason });
        input.checked = picker.reason === reason;
        kit.listen(input, "change", "problems pickerFor: input change", function () { picker.reason = reason; });
        return el("label", { class: "pr-reason" }, [input, el("span", { text: t("problems.fine.reason." + reason) })]);
      });
      picker.first = choices[0].children ? choices[0].children[0] : null;
      return escapes(el("div", { class: "pr-picker", role: "radiogroup", "aria-label": t("problems.fine.title") }, [
        el("p", { class: "pr-picker-title", text: t("problems.fine.title") }), el("div", { class: "pr-reasons" }, choices),
        el("div", { class: "kit-actions" }, [kit.button({ label: t("problems.fine.save"), icon: "check", onClick: function () {
          ctx.op("fine", { ids: [row.id], reason: picker.reason });
          delete pickers[row.id];
        } }), close])]));
    }

    /**
     * A setting's name with its Explain toggle (kit.explain), which opens the catalog's explanation inline
     * under it (settings UI plan 4.7 item 2). Without a catalog text (the settings were not read yet) the
     * bar's plain title stands alone.
     */
    function settingTitle(rowId, setting, fallback) {
      const label = setting ? setting.label : fallback;
      const title = el("span", { class: "pr-picker-title", text: label });
      if (!setting || !setting.about) {
        return { head: el("div", { class: "pr-bar-head" }, [title]), about: null };
      }
      const aboutId = "pr-about-" + String(rowId).replace(/[^A-Za-z0-9_-]/g, "_") + "-" + setting.id;
      const parts = kit.explain({ id: aboutId, text: setting.about, about: title });
      return { head: el("div", { class: "pr-bar-head set-setting-name" }, [title, parts.button]), about: parts.about };
    }

    /** A one-line box of a bar that keeps its typed text in the bar (redraws reuse the node). */
    function barInput(bar, field, label, lang) {
      const input = el("input", { type: "text", class: "pr-bar-input", maxlength: "300", "aria-label": label, lang: lang || null });
      input.value = bar[field] || "";
      kit.listen(input, "input", "problems barInput: input input", function () { bar[field] = input.value; });
      return el("label", { class: "pr-bar-field" }, [el("span", { class: "pr-label", text: label }), input]);
    }

    /**
     * The inline bar of Allow This Difference (a reason for a placeholder or link difference; none for a
     * text that may match English) or Add to Glossary (the English term and this language's translation).
     * Its button names the action and sends it; the outcome comes back into the row (never a modal).
     */
    function barFor(row) {
      const bar = bars[row.id];
      if (!bar) { return null; }
      // Built once per opening, so typed text, focus and caret survive every redraw.
      if (bar.node) { return bar.node; }
      const settings = state.settings || {};
      const lang = languageName(row.locale);
      const close = kit.button({ label: t("problems.edit.cancel"), kind: "secondary", busyOnClick: false, onClick: function () {
        delete bars[row.id];
        redrawRows();
        // Allow This Difference has its own button; Add to Glossary is opened from the menu.
        focusRowButton(row.id, bar.kind === "allowDiff" ? "allowDiff" : "menu");
      } });
      let parts;
      let send;
      if (bar.kind === "allowDiff") {
        const parity = row.allow === "parity";
        const title = settingTitle(row.id, parity ? settings.parity : settings.identical,
          t(parity ? "problems.allow.title_parity" : "problems.allow.title_identical"));
        // Only a placeholder or link difference records why (catalog D4); a same-as-English text needs none (D5).
        const field = parity ? barInput(bar, "reason", t("problems.allow.reason"), null) : null;
        send = function () {
          bar.sent = true;
          ctx.op("allowDiff", parity ? { id: row.id, reason: bar.reason || "" } : { id: row.id });
        };
        parts = [title.head, title.about,
          el("p", { class: "kit-muted", text: t(parity ? "problems.allow.what_parity" : "problems.allow.what_identical", { language: lang, id: row.key }) }),
          field];
        bar.save = kit.button({ label: t("problems.allow.save"), icon: "pass", onClick: send });
        bar.first = field ? field.querySelectorAll("input")[0] : bar.save;
      } else {
        const title = settingTitle(row.id, settings.glossary, t("problems.glossary.title"));
        const term = barInput(bar, "term", t("problems.glossary.term"), "en");
        const translation = barInput(bar, "translation", t("problems.glossary.translation", { language: lang }), row.locale);
        send = function () {
          bar.sent = true;
          ctx.op("glossary", { id: row.id, term: bar.term || "", translation: bar.translation || "" });
        };
        parts = [title.head, title.about, term, translation];
        bar.save = kit.button({ label: t("problems.glossary.save"), icon: "book", onClick: send });
        bar.first = term.querySelectorAll("input")[0];
      }
      // Where the change lands: the tool keeps it until Save to Project writes it into the project.
      parts.push(el("p", { class: "kit-muted", text: t("problems.bar.copy") }));
      parts.push(el("div", { class: "kit-actions" }, [bar.save, close]));
      bar.node = el("div", { class: "pr-picker pr-bar", role: "group", "aria-label": bar.kind === "allowDiff"
        ? t("problems.action.allow_diff") : t("problems.action.glossary") }, parts);
      kit.listen(bar.node, "keydown", "problems barFor: bar.node keydown", function (event) {
        // Escape leaves the bar the way Cancel does; Enter in a box sends, as in a one-line form.
        if (event.key === "Escape") { close.click(); }
        if (event.key === "Enter" && event.target && String(event.target.tagName).toLowerCase() === "input") { send(); }
      });
      return bar.node;
    }

    // ------------------------------------------------------------ actions bar

    /** The tab's one primary button, or the bulk actions for a selection. */
    function drawActions() {
      parts.actions.replaceChildren();
      if (!state || state.status === "not_checked" || state.status === "unavailable") { return; }
      // Fix: the bar was emptied while a question was open, hiding Fix and the bulk buttons. They stay now: a click
      // asks its own question, which replaces the open one, so nothing is lost and no button is hidden.
      // A clean result says there is no next step (style guide 4, Success).
      if (state.status === "success") {
        parts.actions.appendChild(el("p", { class: "kit-muted", text: t("kit.state.nothing") }));
        // With nothing left there is no Repairs needed card, and the last repair's log must stay reachable.
        if (!((state.repairs && state.repairs.cards) || []).length) {
          parts.actions.appendChild(kit.button({ copyPath: true, label: t("overview.card.repairs.last_log"), kind: "secondary", icon: "output",
            busyOnClick: false, onClick: function () { ctx.command("saropaTranslate.openLastRepairLog"); } }));
        }
        return;
      }
      // A failed check with no earlier list has nothing to act on or export: the failure card holds Try Again (item 9).
      if (state.status === "failed" && !state.stale) { return; }
      const rows = state.rows || [];
      const chosen = rows.filter(function (r) { return selection.indexOf(r.id) >= 0; });
      if (chosen.length) {
        drawBulk(chosen);
        return;
      }
      // Closed History: no bulk, export or hide buttons up here (the simple screen has the one Fix button and the groups).
      if (!view.history) { return; }
      // Plan 4.7a R-P11 and R-P14: the primary writes only the fixes that need no checking; suggestions to check
      // get their own button, and a fix by rule never carries one along.
      const fixable = shownRows().filter(byRule);
      const toCheck = shownRows().filter(needsCheck);
      const unused = shownRows().filter(function (r) { return r.actions.indexOf("removeUnused") >= 0; });
      const items = [];
      const off = writeOff();
      // Item 9: under a failed check the rows are the last good list; the bar says why Fix is off, in plain words.
      if (state.status === "failed" && fixable.length) {
        items.push(el("p", { class: "kit-muted", text: t("problems.failed.writes_off") }));
      }
      const removeLabel = tp("problems.primary.remove_unused", unused.length);
      if (blockPrimary) {
        // The top block holds the path's button (plan 4.7b). A filtered view's own fixes by rule keep a gray button
        // here, naming their number, so a chosen chip or step still has its fix.
        if (filtered() && fixable.length) {
          items.push(kit.button({ label: tp("problems.bulk.fix", textCount(fixable)), icon: "wrench", title: off || t("problems.button.fix_tip"),
            disabled: Boolean(off) || Boolean((state.busy || []).length),
            onClick: function () { ctx.op("fix", { ids: fixable.map(function (r) { return r.id; }) }); } }));
        }
        // Fix (item 2): under the Unused chip, with broken or doubtful texts holding the block, the totals line left out
        // its Remove (the bar was to offer it) and the bar offered none, so the shown unused texts had no way out. A
        // gray Remove names their number here; the one-step Unused block already holds it as its primary.
        if (unused.length && onlyUnusedShown() && blockKind !== "unused" && !confirmOwns(removeLabel)) {
          items.push(kit.button({ label: removeLabel, icon: "trash",
            onClick: function () { removeUnused(unused.map(function (r) { return r.id; })); } }));
        }
      } else if (fixable.length || toCheck.length) {
        if (fixable.length) {
          // No confirm (6b): the line under the button says what Fix does, and its result line offers Undo.
          items.push(kit.primary(tp("problems.primary.fix_rule", textCount(fixable)), function () {
            ctx.op("fix", { ids: fixable.map(function (r) { return r.id; }) });
          // While rows are being written the button is off: the run bar above says why and offers Stop.
          // Off in an out-of-date window too, with the reason as its tip (item 28).
          }, { icon: "wrench", disabled: Boolean(off) || Boolean((state.busy || []).length), title: off || null }));
        } else if (view.fix !== "check") {
          // Only suggestions to check are left: the next step is to read them, so the list shows just those.
          items.push(kit.primary(tp("problems.primary.check_plurals", textCount(toCheck)), function () {
            view.fix = "check";
            draw();
          }, { icon: "eye", busyOnClick: false }));
        }
        // What Fix is, before the click (R-P11): fixed rules, no new translation, a backup and Undo here.
        if (fixable.length) { items.push(el("p", { class: "kit-muted pr-explain", text: t("problems.primary.explain") })); }
        // R-P15: the texts without a safe fix used to be a count with no way to them. The link shows exactly those
        // rows, each with its Why line and next step.
        const noFix = shownRows().filter(function (r) { return r.severity === "broken" && !r.repair; }).length;
        if (noFix > 0 && view.fix !== "none") {
          items.push(kit.button({ label: tp("problems.primary.show_no_fix", noFix), kind: "link", busyOnClick: false,
            onClick: function () { view.fix = "none"; draw(); } }));
        }
      // Fix: with only unused texts left the headline asked attention but the bar said "No safe fixes here";
      // the Remove button now shows whenever every listed text is an unused one, not only under the Unused chip.
      } else if ((view.severity === "unused" || listRows().every(function (r) { return r.severity === "unused"; })) && unused.length) {
        items.push(kit.primary(removeLabel, function () {
          removeUnused(unused.map(function (r) { return r.id; }));
        }, { icon: "trash" }));
      } else if (handFixable(listRows())) {
        // Only for the grouped list: the Missing view has its own next step (Translate These), so a
        // screen of missing texts alone is not told "No safe fixes here". Fix (item 4): held, code-only and maybe-used
        // rows have no Edit and It's Fine pair, so the line shows only where the rows offer what it names.
        items.push(el("p", { class: "kit-muted", text: t("problems.primary.none") }));
      }
      // Hiding today's problems is a quiet secondary choice beside the primary (plan 7.5). Fix: it was named "Hide
      // Known Problems" while nothing was known yet; the label names what it hides and the tooltip what follows.
      if (state.canHideKnown) {
        items.push(kit.button({ label: t("problems.action.hide_known"), title: t("problems.action.hide_known_tip"), icon: "eye-closed",
          onClick: function () { ctx.op("hideKnown"); } }));
      }
      // Item 31: a filtered view selects every row on every page in one click; the bulk buttons then name that number.
      if (filtered() && parts.list.total() > 0) {
        items.push(kit.button({ label: tp("problems.bulk.select_all", parts.list.total(), { count: kit.number(parts.list.total()) }), icon: "check-all",
          busyOnClick: false, onClick: function () { parts.list.selectAll(true); } }));
      }
      items.push(exportControls());
      kit.append(parts.actions, items.concat(exportResult()));
    }

    /**
     * What the shown view sends to the export: its filters, or the ids of the shown rows when a filter the tool does
     * not know is on (a fix or step filter), so the file holds exactly the rows on screen.
     */
    function shownExport() {
      if (view.fix || view.step) {
        return { ids: shownRows().map(function (r) { return r.id; }) };
      }
      return { filters: { severity: view.severity || null, locale: view.locale || null, kind: view.kind || null,
        search: view.search || null, includeKnown: view.showKnown } };
    }

    /**
     * Export for AI (plan 4.7a R-P1, R-P2): a gray button, and while a filter is on a choice of Shown problems or All
     * problems (shown by default). The file is written by the tool; nothing in the project changes.
     */
    function exportControls() {
      const scope = filtered() ? (exportScope || "shown") : "all";
      const choice = filtered() ? el("span", { class: "pr-export-scope", role: "radiogroup", "aria-label": t("problems.export.scope") },
        ["shown", "all"].map(function (id) {
          const input = el("input", { type: "radio", name: "pr-export-scope", value: id, checked: scope === id });
          input.checked = scope === id;
          kit.listen(input, "change", "problems exportControls: input change", function () { exportScope = id; drawActions(); });
          return el("label", { class: "pr-reason" }, [input, el("span", { text: t(EXPORT_WORDS[id]) })]);
        })) : null;
      const button = kit.button({ label: t("problems.export.button"), icon: "export", onClick: function () {
        ctx.op("export", scope === "shown" ? shownExport() : {});
      } });
      return el("span", { class: "pr-export" }, [button, choice]);
    }

    /**
     * The export's result line (R-P3): the sentence, Open File, who wrote the answers (AI or a person, AI by default)
     * and Import Corrections; then the rows the last import left out, each with its reason (R-P10).
     */
    function exportResult() {
      const out = [];
      const done = state.exported;
      if (done) {
        const origins = el("span", { class: "pr-export-origin", role: "radiogroup", "aria-label": t("problems.export.origin") },
          [el("span", { class: "kit-muted", text: t("problems.export.origin") })].concat(["ai", "person"].map(function (id) {
            const input = el("input", { type: "radio", name: "pr-export-origin", value: id, checked: exportOrigin === id });
            input.checked = exportOrigin === id;
            kit.listen(input, "change", "problems exportResult: input change", function () { exportOrigin = id; });
            return el("label", { class: "pr-reason" }, [input, el("span", { text: t(EXPORT_WORDS[id]) })]);
          })));
        out.push(el("div", { class: "pr-export-result", role: "status" }, [
          el("span", { class: "pr-notice-text", text: done.text }),
          kit.button({ copyPath: true, label: t("problems.export.open"), icon: "go-to-file", busyOnClick: false, onClick: function () { ctx.openRef(done.ref); } }),
          done.path ? kit.fixButton({ /* icon-only Copy Path: its name is the title and aria-label (kit.copyPathButton) */ isPath: true, copy: done.path }, {}) : null,
          origins,
          kit.button({ label: t("problems.export.import"), icon: "cloud-download", onClick: function () { ctx.op("importCorrections", { origin: exportOrigin }); } }),
          kit.iconButton("close", t("problems.notice.dismiss"), function () { ctx.op("dismissExport"); })]));
      }
      const refused = state.importRefused || [];
      if (refused.length) {
        // Each left-out row with the tool's reason: the reason says what to change before importing it again.
        // R-P10 (item 10): a refused row that is on the problem list gets Edit, which opens that text's field.
        // Owner ruling: a row refused only for matching the English gets Accept as Translated, its fix in place.
        out.push(el("ul", { class: "pr-import-refused", "aria-label": t("problems.export.refused") }, refused.map(function (r) {
          const row = r.id ? currentRow(r.id) : null;
          return el("li", {}, [el("code", { text: r.label }), el("span", { text: " " + r.reason }),
            r.accept ? kit.button({ label: t("problems.export.accept"), icon: "check",
              ariaLabel: t("problems.export.accept_aria", { row: r.label }),
              onClick: function () { ctx.op("acceptEnglish", { row: r.accept }); } }) : null,
            row ? kit.button({ label: t("problems.button.edit"), icon: "edit", busyOnClick: false,
              ariaLabel: t("problems.button.aria", { action: t("problems.button.edit"), row: rowLabel(row) }),
              onClick: function () { editRefused(row.id); } }) : null]);
        })));
        const same = refused.filter(function (r) { return !!r.accept; }).length;
        // Two or more such rows: one click keeps them all (a single row already has its own button).
        if (same > 1) {
          out.push(kit.button({ label: t("problems.export.accept_all"), icon: "check-all",
            onClick: function () { ctx.op("acceptEnglish", {}); } }));
        }
      }
      return out;
    }

    /**
     * Edit on a row an import left out (R-P10): every filter that could hide the row is cleared, its field opens in
     * its card, and its group opens at the page that holds it, so the reader writes the text where it is listed.
     */
    function editRefused(id) {
      const row = currentRow(id);
      if (!row) { return; }
      view.severity = null;
      view.locale = null;
      view.kind = null;
      view.fix = null;
      view.step = null;
      view.search = "";
      parts.search.value = "";
      // A known problem stays hidden behind the known filter unless it is shown.
      if (row.known && !view.showKnown) { view.showKnown = true; remember(); }
      // A missing text lives in the Missing view: its language opens at the page that holds it.
      if (isMissing(row)) { missingFocus = row.id; }
      rowAction(row, "edit");
      // The cleared filters change the chips, the header and the list: the whole tab is drawn again.
      draw();
      if (!isMissing(row)) { parts.list.reveal(row.id); }
      focusForm(row.id);
    }

    /** Actions for the selected rows: the first one that applies is the primary. */
    function drawBulk(chosen) {
      const ids = function (list) { return list.map(function (r) { return r.id; }); };
      const has = function (action) { return chosen.filter(function (r) { return r.actions.indexOf(action) >= 0; }); };
      const specs = [];
      // A fix by rule and an accepted suggestion are separate buttons (R-P14). Fix of the comment: ticked rows used to
      // be closed compact lines showing only the kind, so this was not true; ticking a suggestion now opens its card
      // (openTickedSuggestions), so every ticked suggestion's before and after is drawn when Accept is pressed.
      const fix = has("fix").filter(byRule);
      const accept = chosen.filter(needsCheck);
      const fine = has("fine");
      const remove = has("remove");
      const revert = has("revertEnglish");
      const unused = has("removeUnused");
      // Named, so the out-of-date gate below can tell the two repair writes from the other bulk actions.
      const writeFix = function () { ctx.op("fix", { ids: ids(fix) }); };
      const writeAccept = function () { ctx.op("accept", { ids: ids(accept) }); };
      // Fix: these counted rows, while the labels and the list speak of texts (a text with two problems is two rows).
      // They count texts now (textCount), the unit the group headers and the path use.
      if (fix.length) { specs.push([tp("problems.bulk.fix", textCount(fix)), "wrench", writeFix]); }
      if (accept.length) { specs.push([tp("problems.bulk.accept", textCount(accept)), "check", writeAccept]); }
      if (fine.length) { specs.push([tp("problems.bulk.fine", fine.length), "check", function () { ctx.op("fine", { ids: ids(fine), reason: FINE_REASONS[0] }); }]); }
      // One translation per text and language: the removal count is a text count too.
      if (remove.length) { specs.push([tp("problems.bulk.remove", textCount(remove)), "trash", function () { ctx.op("remove", { ids: ids(remove) }); }]); }
      // Hundreds of wrong-script texts in one click: one run, one backup, Undo on the result line.
      if (revert.length) { specs.push([tp("problems.bulk.revert", textCount(revert)), "history", function () { ctx.op("revertEnglish", { ids: ids(revert) }); }]); }
      if (unused.length) { specs.push([tp("problems.bulk.remove_unused", unused.length), "trash", function () { removeUnused(ids(unused)); }]); }
      const off = writeOff();
      const buttons = specs.map(function (spec, i) {
        // Bulk Fix and Accept are repair writes: off in an out-of-date window, with the reason as their tip (item 28).
        const blocked = Boolean(off) && (spec[2] === writeFix || spec[2] === writeAccept);
        // The block above may hold the tab's one primary; then every bulk button is gray.
        return i === 0 && !blockPrimary && !blocked ? kit.primary(spec[0], spec[2], { icon: spec[1] })
          : kit.button({ label: spec[0], icon: spec[1], onClick: spec[2], disabled: blocked, title: blocked ? off : null });
      });
      // The ticked rows in one file for an AI (R-P2), named with their number; read only, so never blocked.
      buttons.push(kit.button({ label: tp("problems.bulk.export", chosen.length), icon: "export", onClick: function () { ctx.op("export", { ids: ids(chosen) }); } }));
      kit.append(parts.actions, [el("span", { class: "pr-selected", text: tp("problems.bulk.selected", chosen.length) })].concat(buttons, [
        kit.button({ label: t("problems.bulk.clear"), kind: "secondary", icon: "clear-all", busyOnClick: false, onClick: function () { parts.list.clear(); } })],
        // The last export's result line stays in view while rows are ticked.
        exportResult()));
    }

    /** The tab is going away: close menus and previews. */
    function destroy() {
      Object.keys(menus).forEach(function (id) { menus[id].destroy(); });
      Object.keys(editors).forEach(function (id) { if (editors[id].preview) { editors[id].preview.destroy(); } });
      if (holder) { holder.remove(); }
    }

    return { mount: mount, update: update, frame: frame, destroy: destroy,
      // For tests: the view choices and the rows shown.
      _view: view, _shown: function () { return state ? shownRows() : []; } };
  }

  root.SaropaScreen.register("problems", create());
})(typeof window !== "undefined" ? window : globalThis);
