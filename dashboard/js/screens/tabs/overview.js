/*
 * Check > Overview: the tool's dashboard (UI plan 4.6, work item 10; owner rulings). It draws exactly the
 * view model extension/src/screens/tabs/overview.ts sends, and sends back only ops of this tab.
 *
 * Parts, top to bottom:
 *   - a card in place of the result when something is missing (Python, tool files, folder, files);
 *   - the headline: with broken texts, the critical fact ("9 broken texts in 3 languages", plan 5.7) and
 *     what it costs; else the languages and texts. The language count is a link to Setup > Languages. The
 *     counts, the change since the last check, and the tab's ONE primary button, named with its destination;
 *   - the language list as collapsed rows (plan 5.3): flag, name, completeness bar, one status icon and
 *     word, ONE fix button ("Repair 131 Texts", "Translate 11,730 Texts") and a "..." menu (also
 *     right-click and Shift+F10), sorted A to Z or by completeness (remembered). An opened row shows its
 *     wrong, doubtful and untranslated texts, each cause as a plain text link that opens those texts;
 *   - the Save to Project bar, only after a change (the notes' Add to Settings makes one);
 *   - the chart of progress over time (js/progress.js), closed, below the list, the 3 least complete
 *     languages drawn by default;
 *   - suggestion cards that execute (Few texts left, Repairs needed, Cleanup needed), the settings notes
 *     and the developer part, each closed.
 *
 * Moved to Setup > Languages (UI plan 4.3a): adding and removing languages, the approval, the translation
 * file choices and the project choices. Their builders stay in this file (root.SaropaOverviewParts),
 * because that page draws them.
 *
 * Why the parts are kept and updated rather than rebuilt: a count that rolls, a bar that grows and a
 * row that moves only show change when the node stays (style guide 6.1). The inline confirm bar sits
 * in the part that asked for it (a card, a row, the save bar), so the question is next to its cause.
 */
(function (root) {
  "use strict";

  const kit = root.SaropaKit;
  const i18n = root.SaropaI18n;
  const t = i18n.t;
  const el = kit.el;
  const tp = kit.tp;

  // The four parts of a language's bar, in the ring's fixed order (style guide 6.3).
  const PARTS = [["clean", "ok"], ["warnings", "warn"], ["broken", "bad"], ["missing", "missing"]];
  // The row menu. Add to Project Languages and Remove Language moved to Setup > Languages (UI plan 4.3a);
  // Change Languages, always there, is the link to that page.
  const MENU_ITEMS = ["translate_missing", "repair", "retranslate_broken", "cleanup_bad", "review_waiting",
    "show_problems", "export", "change_languages"];
  const MENU_ICONS = { translate_missing: "globe", repair: "wrench", retranslate_broken: "refresh", cleanup_bad: "trash",
    review_waiting: "checklist", show_problems: "warning", export: "export", change_languages: "go-to-file" };
  // Menu items that open another place and write nothing: a run under way on this screen never holds them.
  const MENU_NAVIGATION = ["translate_missing", "review_waiting", "show_problems", "change_languages"];
  // The kept open or closed choice of a language row lives under this id plus the language (kit.foldChoice).
  const ROW_FOLD = "fold.overview.lang:";
  // How many languages the chart draws before the reader picks (UI plan 4.6): the least complete ones.
  const CHART_WORST = 3;
  // The US spelling lists (D10, D11) draw one page of chips; Show more adds another. The filter box
  // appears once a list is longer than LIST_FILTER_FROM.
  const LIST_PAGE = 50;
  const LIST_FILTER_FROM = 20;
  // Filter text, page size and unsent paste of each list, by project and row id; kept here (not in the
  // node) so the redraw after a save does not reset them. The project is part of the key (and the whole
  // map is cleared on a project switch) so an unsent paste never follows the user into another project.
  let listUi = {};
  // The project the lists above belong to; set from each state (a state without a project leaves it).
  let listProject = "";
  function listKey(id) { return listProject + "\n" + id; }
  /** Note the state's project; a different one drops every list's unsent text. Returns true on a switch. */
  function useProject(state) {
    const name = state && state.project && state.project.name ? String(state.project.name) : null;
    if (name === null || name === listProject) { return false; }
    listProject = name;
    listUi = {};
    return true;
  }
  /**
   * The text a picked file sends. A .csv for the US spelling texts (D10) is split on commas as well as
   * lines (a row like "colour,color" is two entries; surrounding quotes are dropped). Phrases (D11) keep
   * commas inside a line, so a .csv phrase file is one phrase per line, like a .txt. Pure, so it is tested.
   */
  function importText(id, fileName, text) {
    const body = String(text || "");
    if (id !== "D10" || !/\.csv$/i.test(String(fileName || ""))) { return body; }
    const out = [];
    body.split(/\r\n|\r|\n/).forEach(function (line) {
      line.split(",").forEach(function (cell) {
        // A quoted CSV cell keeps its text without the quotes.
        const entry = cell.trim().replace(/^"(.*)"$/, "$1").trim();
        if (entry) { out.push(entry); }
      });
    });
    return out.join("\n");
  }
  // Exposed for the unit tests only.
  root.SaropaOverviewImport = importText;
  // The note kind (rule id from the tool) for manifest files left out of the settings: its card holds the
  // per-file Add to Settings buttons and the one Add All button; the Files block never repeats it.
  const MANIFEST_NOT_LISTED = "settings.manifest_not_listed";
  // The result target of the notes card's own actions (its confirm bar, run bar and result line).
  const NOTES_TARGET = "notes";
  // The notes card's run slot (progress or failure of Add All). One node for the whole screen: the notes are
  // redrawn on every update and in every view (result, no files, only English, failed); the slot is not.
  let notesSlotNode = null;
  function notesSlot() {
    if (!notesSlotNode) { notesSlotNode = kit.runSlot(NOTES_TARGET); }
    return notesSlotNode;
  }
  // The note kind (rule id from the tool) for literal text in an extension's package.json: its card holds the
  // Fix Literal Text button, the diff of the fix and the button that writes it.
  const MANIFEST_LITERAL = "manifest.literal_string";
  // The result target of that card's own actions (its run bar, failure and result line).
  const MANIFEST_TEXT_TARGET = "manifestText";
  // The card's run slot, one node for the whole screen like the notes slot (the notes are redrawn on every update).
  let manifestSlotNode = null;
  function manifestSlot() {
    if (!manifestSlotNode) { manifestSlotNode = kit.runSlot(MANIFEST_TEXT_TARGET); }
    return manifestSlotNode;
  }
  // More changed lines than this go behind a closed part with their count, so a long fix does not push the screen away.
  const MANIFEST_ROWS_OPEN = 6;
  // The page that downloads Python; a link opens in the browser (VS Code hands http links to it).
  const PYTHON_URL = "https://www.python.org/downloads/";

  /**
   * One change since the last check as a plain phrase: "2 new problems", "4 missing texts filled".
   * kind is "problems" or "missing"; up (more) and down (fewer) have their own words. Zero is unused
   * (the caller picks the template without that part).
   */
  function changePhrase(kind, n) {
    return tp("overview.change." + kind + (n > 0 ? "_up" : "_down"), Math.abs(n), { count: kit.number(Math.abs(n)) });
  }

  /** A result line (green or red word, text, Open Log, close): the outcome of one action, beside it. */
  function resultLine(result, target, ctx) {
    if (!result) { return null; }
    const box = el("div", { class: "ov-result", role: "status" }, [
      kit.status({ level: result.level, compact: true }).node,
      el("span", { class: "ov-result-text", text: result.line }),
      // The button that clears the line's cause (Start Ollama, Open Review) sits on the line itself.
      kit.fixButton(result.action, ctx),
      result.ref ? kit.button({ label: t("overview.result.open"), kind: "secondary", icon: "go-to-file", busyOnClick: false,
        onClick: function () { ctx.openRef(result.ref); } }) : null,
      kit.iconButton("close", t("overview.result.dismiss"), function () {
        // The line fades at once, so the click is seen before the extension answers.
        box.classList.add("is-leaving");
        ctx.op("dismiss", { target: target });
      })
    ]);
    const framed = kit.statusFrame(box, result.level);
    // The shared Undo of the write this line reports (plan 6b and 9.8), under the line in the same card.
    const undo = result.undo ? kit.undoLine(result.undo, ctx) : null;
    return undo ? el("div", { class: "ov-result-wrap" }, [framed, undo]) : framed;
  }

  /** The inline confirmation bar when it belongs to target, else null. */
  function confirmFor(state, target, ctx) {
    const c = state.confirm;
    if (!c || state.confirmFor !== target) { return null; }
    return ctx.confirmBar({ id: c.id, text: c.text, label: c.action });
  }

  /**
   * The Allow Changes button alone, for a card that is held back by the approval (UI guide 7.11: a
   * warning carries its fix in its own card). kit.allowButton keeps the label, the one-click token and
   * the trusted-click check in one place. Null when the project is read-only (nothing can be allowed),
   * already allowed, or the approval is not known.
   */
  function allowButton(state, ctx) {
    // Blue without the primary marker (primary: false): the safe fix of the card's warning, while the
    // headline's button stays the tab's one primary action (plan 5.1).
    return kit.allowButton({ state: state.approval, primary: false, disabled: Boolean(state.busy),
      switch: state.approvalSwitch || null, onSwitch: function (token) { ctx.confirm(token); },
      onAllow: function () { ctx.op("approveProject", null); } });
  }

  // ---------------------------------------------------------------- cards that replace the result

  /** A card with a status, title, one line why, and its buttons (plan 4.2). */
  function card(level, title, why, actions, extra) {
    return kit.statusFrame(el("div", { class: "kit-card ov-card-state" }, [
      el("h2", { class: "kit-headline-title" }, [kit.status({ level: level, compact: true }).node, el("span", { text: title })]),
      why ? el("p", { text: why }) : null,
      extra || null,
      actions && actions.length ? el("div", { class: "kit-actions" }, actions) : null
    ]), level);
  }

  /** The prerequisite card: Python, tool files or folder (plan 4.2 rows 1 to 4). */
  function prereqCard(state, ctx) {
    const p = state.prereq || {};
    const params = { minimum: p.minimum || "3.11", version: p.version || t("kit.unknown"), path: p.path || t("kit.unknown") };
    if (p.state === "no_python" || p.state === "old_python") {
      // A link, not a button: VS Code opens it in the browser, and nothing runs in the extension.
      const get = el("a", { class: "btn btn-primary ov-link-button", href: PYTHON_URL }, [kit.icon("link-external"),
        el("span", { class: "btn-label", text: t("overview.prereq.get_python") })]);
      // Named for the act; the card's sentence names the setting, since the button can only open Settings.
      const other = kit.button({ label: t("overview.prereq.other_python"), busyOnClick: false,
        onClick: function () { ctx.command("workbench.action.openSettings"); } });
      return card("problem", t("overview.prereq." + p.state + ".title", params), t("overview.prereq." + p.state + ".why", params), [get, other]);
    }
    if (p.state === "no_folder") {
      return card("attention", t("overview.prereq.no_folder.title"), t("overview.prereq.no_folder.why"),
        [kit.primary(t("overview.prereq.open_folder"), function () { ctx.command("vscode.openFolder"); })]);
    }
    return card("problem", t("overview.prereq.no_tool.title"), t("overview.prereq.no_tool.why"),
      [kit.primary(t("overview.prereq.open_settings"), function () { ctx.command("workbench.action.openSettings"); })]);
  }

  /** No translation files: what was searched, the formats read, and the file picker (only here). */
  function noFilesCard(state, ctx) {
    // Background for the one step above it (pick the file): closed until asked for.
    const formats = kit.fold({ id: "fold.overview.formats", title: t("overview.formats.title"), class: "ov-formats",
      children: el("ul", null, ["flutter", "vscode", "web"].map(function (k) { return el("li", { text: t("overview.formats." + k) }); })) }).node;
    return el("div", { class: "ov-stack" }, [
      card("attention", t("overview.no_files.title"), t("overview.no_files.why"),
        [kit.primary(t("overview.no_files.pick"), function () { ctx.op("pickSource"); }, { icon: "folder-opened" })], formats),
      resultLine(state.result, "general", ctx),
      // Progress or failure of Choose Translation File appears here, under its button.
      kit.runSlot("general"),
      // Fix: the notes below can add a file to the settings, and this screen had no Save to Project to keep it.
      saveBar(state, ctx),
      // The settings check runs without translation files too (a .resx project has notes).
      notesBlock(state, ctx)
    ]);
  }

  /** The Add Language pick list and its button; `isPrimary` on the Only English card. */
  function addLanguage(state, ctx, isPrimary) {
    const available = (state.config && state.config.available) || [];
    if (!available.length) {
      return el("p", { class: "kit-muted", text: t("overview.add.none") });
    }
    const pick = el("select", { class: "ov-select", "aria-label": t("overview.add.label") },
      available.map(function (a) { return el("option", { value: a.locale, text: a.name + " (" + a.locale + ")" }); }));
    // The first language is the default choice, so the button always names a real language.
    pick.value = available[0].locale;
    const label = function () {
      const chosen = available.find(function (a) { return a.locale === pick.value; }) || available[0];
      return t("overview.add.button", { language: chosen.name });
    };
    const go = function () { ctx.op("addLanguage", { locale: pick.value }); };
    const button = isPrimary ? kit.primary(label(), go, { icon: "add" }) : kit.button({ label: label(), icon: "add", onClick: go });
    pick.addEventListener("change", function () {
      const text = button.querySelectorAll(".btn-label")[0];
      if (text) { text.textContent = label(); }
    });
    return el("div", { class: "ov-add" }, [pick, button]);
  }

  /**
   * The unused texts of an English-only project: the count, the uncertain ones apart, and a link to them on
   * Problems. Null when the scan found nothing; "not counted" when it could not run (never shown as none).
   */
  function englishUnused(state, ctx) {
    const totals = state.totals || {};
    const counted = totals.unused !== null && totals.unused !== undefined;
    const unused = counted ? totals.unused : 0;
    const uncertain = state.uncertain || 0;
    // Nothing found and nothing uncertain: no line, the card already says what to do next.
    if (counted && !unused && !uncertain) { return null; }
    const lines = [el("p", { class: "ov-head-unused", text: counted ? tp("overview.only_english.unused", unused)
      : t("overview.only_english.unused_not_counted") })];
    if (uncertain) {
      lines.push(el("p", { class: "kit-muted", text: tp("overview.only_english.uncertain", uncertain) }));
    }
    // The way to the texts themselves: Problems, filtered to unused, where each opens in its English file.
    if (unused || uncertain) {
      lines.push(el("div", { class: "kit-actions" }, [kit.button({ label: t("overview.only_english.show_unused"), icon: "checklist", busyOnClick: false,
        onClick: function () { ctx.op("showProblems", { severity: "unused" }); } })]));
    }
    return el("div", { class: "ov-english-unused" }, lines);
  }

  /**
   * Only English: the count and Choose Languages as the one action, plus any unused texts. Languages are
   * added on Setup > Languages (UI plan 4.3a), so the card's fix opens that page; adding needs no approval
   * (it changes the tool's copy), so the approval is not this card's business any more.
   */
  function onlyEnglishCard(state, ctx) {
    const texts = state.totals ? state.totals.texts : 0;
    // Fix (UI guide 7.11): with every known language already added, no control can clear this card, so it
    // is a plain fact (neutral), not a warning, and has no button.
    const canAdd = ((state.config && state.config.available) || []).length > 0;
    const choose = canAdd ? kit.primary(t("overview.only_english.choose"), function () { ctx.op("openLanguages"); }, { icon: "add" }) : null;
    return el("div", { class: "ov-stack" }, [
      card(canAdd ? "attention" : "neutral", t("overview.only_english.title"), tp("overview.only_english.why", texts), choose ? [choose] : [],
        englishUnused(state, ctx)),
      confirmFor(state, "general", ctx),
      resultLine(state.result, "general", ctx),
      // Progress or failure of Add Language appears here, under its button.
      kit.runSlot("general"),
      saveBar(state, ctx),
      // An English-only project's settings notes (an l10n.yaml without a missing-texts file).
      notesBlock(state, ctx)
    ]);
  }

  // ---------------------------------------------------------------- the result

  /**
   * The headline's totals, "Translated wrongly: 3 · Not translated yet: 4": only the counts above zero, because zero counts
   * said nothing but "none" (UI audit, Overview 1). Language rows draw their own lines (rowLines).
   */
  function countsLine(c, skipBroken) {
    // With broken texts the title already states their number (plan 5.7: each fact once).
    const parts = ["broken", "warnings", "missing"].filter(function (k) { return Number(c[k]) > 0 && !(skipBroken && k === "broken"); })
      .map(function (k) { return t("overview.count." + k, { count: kit.number(c[k]) }); });
    return parts.join(" · ");
  }

  /**
   * "8 languages · 1,380 texts each": the language count is a text link to Setup > Languages, where the
   * list is changed (UI plan 4.3a: other screens show the selection and link there).
   */
  function scopeParts(totals, ctx) {
    const n = totals.languages || 0;
    return [kit.button({ label: tp("overview.headline.lang_link", n, { count: kit.number(n) }), kind: "link", busyOnClick: false,
      title: t("overview.headline.lang_link_title"), onClick: function () { ctx.op("openLanguages"); } }),
    el("span", { class: "ov-head-dot", "aria-hidden": "true", text: "·" }),
    el("span", { text: t("overview.headline.texts_each", { texts: kit.number(totals.texts || 0) }) })];
  }

  /** The headline: status, title, counts, change note and the primary button. Kept and updated. */
  function makeHeadline(ctx) {
    const h = {};
    h.status = kit.status({});
    h.title = el("span", { class: "ov-head-title" });
    // What the broken texts cost the user (plan 5.7), only while there are some.
    h.cost = el("p", { class: "ov-head-cost" });
    // The languages and texts when the title says something else (broken, or all clean).
    h.scope = el("p", { class: "ov-head-scope" });
    h.counts = el("p", { class: "ov-head-counts" });
    h.unused = el("p", { class: "ov-head-unused kit-muted" });
    h.change = el("ul", { class: "ov-change", "aria-label": t("overview.change.aria") });
    h.action = el("div", { class: "kit-actions ov-head-action" });
    h.approval = el("div", { class: "ov-approval" });
    // Fix (visual pass 1): the counts, the unused line and the button each took a row, so the headline
    // pushed the language list and the chart below the fold. The counts and unused texts now share one
    // line, and the button sits to the right of the words (the plan's wireframe) on wide screens.
    h.node = el("section", { class: "kit-headline ov-head" }, [
      el("h2", { class: "kit-headline-title" }, [h.status.node, h.title]), h.cost, h.scope,
      el("div", { class: "ov-head-line" }, [h.counts, h.unused]), h.change, h.action, h.approval]);
    h.primaryKey = null;
    /** Redraw from the state; the primary button is rebuilt only when what it does changes. */
    h.update = function (state) {
      const totals = state.totals || {};
      const clean = state.level === "ok";
      h.status.update({ level: state.level });
      kit.statusFrame(h.node, state.level);
      const broken = Number(totals.broken) > 0;
      // Plan 5.7: with broken texts the title is the critical fact, with its number and unit; one sentence
      // says what it costs. The marker stays the headline's one edge and icon.
      if (broken) {
        const where = (state.languages || []).filter(function (r) { return r.broken > 0; }).length;
        // "in 3 languages" has its own plural, apart from the count of texts.
        h.title.textContent = tp("overview.headline.broken", totals.broken, { count: kit.number(totals.broken),
          where: tp("overview.headline.in_languages", where, { count: kit.number(where) }) });
      } else if (clean) {
        h.title.textContent = t("overview.headline.clean_all");
      } else {
        // The languages and texts are the title; the language count is the link to Setup > Languages.
        h.title.replaceChildren.apply(h.title, scopeParts(totals, ctx));
      }
      h.cost.textContent = broken ? t("overview.headline.broken_cost") : "";
      h.cost.hidden = !broken;
      // Broken or clean: the languages and texts get their own line, with the same link.
      h.scope.replaceChildren.apply(h.scope, broken || clean ? scopeParts(totals, ctx) : []);
      h.scope.hidden = !(broken || clean);
      h.counts.textContent = countsLine(totals, broken);
      h.counts.hidden = clean || !h.counts.textContent;
      // Unused texts: a number, or "still counting" while the slowest part has not finished (plan 4A.5).
      const unusedKnown = totals.unused !== null && totals.unused !== undefined;
      // Plain wording (coordinator review): "Texts no code uses: 2" read oddly; now a sentence with plurals.
      h.unused.textContent = totals.unused_pending ? t("overview.headline.unused_pending")
        : tp("overview.headline.unused", totals.unused || 0);
      h.unused.hidden = !totals.unused_pending && (!unusedKnown || totals.unused === 0);
      h.change.replaceChildren();
      const change = state.change;
      (change ? change.items : []).forEach(function (item) {
        // Plain wording (coordinator review): "problems +2, missing -4" read as math. Each change is a
        // whole phrase from the catalog ("2 new problems", "4 missing texts filled"), with plurals.
        const params = { language: item.name, time: kit.relativeTime(change.at),
          problems: changePhrase("problems", item.problems), missing: changePhrase("missing", item.missing) };
        const key = item.problems && item.missing ? "both" : item.problems ? "problems" : "missing";
        // Worse is red, better is green: the note says which way it went with an icon and a word too.
        const worse = item.problems > 0 || item.missing > 0;
        h.change.appendChild(el("li", { class: "ov-change-item" }, [
          kit.icon(worse ? "arrow-up" : "arrow-down", { tone: worse ? "bad" : "ok" }),
          el("span", { text: t("overview.change." + key, params) })]));
      });
      h.change.hidden = !change;
      const p = state.primary;
      // Fix: the button was dropped whenever the "Few texts left" card existed, but that card sits in a
      // closed part and covers only the nearly complete languages, so missing texts had no primary at all.
      // While a question is open its own button is the one blue button (one primary per tab), so the
      // headline's is drawn gray; the open question is therefore part of the key.
      const asking = Boolean(state.confirm);
      const key = p ? p.kind + ":" + p.count + ":" + asking : "";
      if (key !== h.primaryKey) {
        h.primaryKey = key;
        h.action.replaceChildren();
        if (p) {
          // Each label names where it goes when it leaves the tab (plan 5.5): "Fix 9 Wrong Translations in Problems".
          const label = p.kind === "commit_check" ? t("overview.primary.commit_check") : tp("overview.primary." + p.kind, p.count);
          const go = function () { ctx.op("primary"); };
          h.action.appendChild(asking ? kit.button({ label: label, kind: "secondary", onClick: go }) : kit.primary(label, go));
        }
      }
      // Plan 5.1 and 7 (style rules, item 4): the approval line left the headline. The headline's button only
      // opens a tab, so the approval never holds it back and it stays the tab's one blue primary. Allow
      // Changes is drawn only in the cards whose write it blocks (allowButton). The headline keeps the last
      // approval click's result line and its run slot, so a click made in a card still reports here.
      h.approval.replaceChildren();
      kit.append(h.approval, [resultLine(state.approvalResult, "approval", ctx), kit.runSlot("approval")]);
    };
    return h;
  }

  /** One suggestion card: title, why, the languages and counts, its button, then progress or result. */
  function makeCard(id, ctx) {
    const c = { id: id };
    c.list = el("ul", { class: "ov-card-langs" });
    c.more = el("p", { class: "kit-muted", text: t("overview.card.more") });
    c.off = el("p", { class: "kit-muted" });
    // Said when the project is read-only: the card's write cannot run and nothing here can change that.
    c.readOnly = el("p", { class: "kit-muted", text: t("overview.card.read_only") });
    // The run bar with progress and Stop sits in this card's own slot (below); this line only shows
    // that the card's run is under way, without sending the reader to another place.
    c.running = el("p", { class: "ov-card-running" }, [kit.spinner(), el("span", { text: t("overview.card.running") })]);
    c.actions = el("div", { class: "kit-actions" });
    c.slot = el("div", { class: "ov-slot" });
    // Where this card's run bar (progress, failure) appears, under its button.
    c.runSlot = kit.runSlot("card:" + id);
    c.status = kit.status({});
    c.node = el("article", { class: "kit-card ov-card", dataset: { card: id } }, [
      el("h3", { class: "kit-headline-title" }, [c.status.node, el("span", { text: t("overview.card." + id + ".title") })]),
      el("p", { class: "ov-card-detail", text: t("overview.card." + id + ".detail") }),
      c.list, c.more, c.off, c.readOnly, c.actions, c.running, c.slot]);
    c.key = null;
    /** Redraw from the card's state. */
    c.update = function (data, state) {
      // Cleanup is something to tidy; repairs are broken texts; finishing is a few missing ones.
      // Fix (UI guide 7.11): a card whose button cannot be offered and cannot be cleared here (translation
      // runs off in this build, or a read-only project) is a plain fact, not a warning, so it is neutral.
      // A card held back only by Allow Changes keeps its level because the Allow button is drawn inside it.
      const readOnly = Boolean(data.blocked) && state.approval === "read_only";
      const level = data.off || readOnly ? "neutral" : id === "repairs" ? "problem" : "attention";
      c.status.update({ level: level, compact: true });
      c.readOnly.hidden = !readOnly;
      // One signal per status: the icon in the title; no colored border on top of it.
      c.list.replaceChildren.apply(c.list, data.languages.map(function (l) {
        return el("li", { class: "ov-card-lang" }, [kit.flag(l.locale, { name: l.name }), el("span", { text: t("overview.card.language",
          { language: l.name, count: kit.number(l.count) }) })]);
      }));
      c.more.hidden = !data.more;
      c.off.hidden = !data.off;
      c.off.textContent = data.off ? t("overview.off." + data.off) : "";
      c.running.hidden = !data.busy;
      // The approval is part of the key: the Allow button inside a held card must follow the approval.
      const key = [data.total, data.busy, Boolean(data.off), state.busy, Boolean(data.blocked), state.approval,
        // The one-click token and its busy flag too, so the button never sends an outdated token.
        JSON.stringify(state.approvalSwitch || null)].join(":");
      if (key !== c.key) {
        c.key = key;
        const button = kit.button({ label: tp("overview.card." + id + ".action", data.total), icon: id === "cleanup" ? "trash" : id === "repairs" ? "wrench" : "globe",
          onClick: function () { ctx.op("card", { id: id }); } });
        // While any run of this screen is under way a second start would be refused, so it waits.
        button.disabled = Boolean(data.off) || Boolean(state.busy);
        // A write the tool would refuse is not offered; the card keeps its languages and counts.
        if (data.blocked) {
          // Fix (UI guide 7.11): the card kept its yellow or red status but lost its button, so nothing
          // in it cleared the state. The card now carries Allow Changes (null for a read-only project,
          // where the card is neutral and says why).
          const allow = allowButton(state, ctx);
          c.actions.replaceChildren.apply(c.actions, allow ? [allow] : []);
        } else {
          c.actions.replaceChildren(button);
        }
      }
      // Fix (owner report): the card's own button stayed beside its open confirmation bar, so the same
      // action showed twice. While this card's question is open, the bar's button is the only one.
      c.actions.hidden = Boolean(state.confirm) && state.confirmFor === "card:" + id;
      c.slot.replaceChildren();
      // The persistent run slot is re-appended, so a run bar inside it survives the redraw of the line.
      kit.append(c.slot, [confirmFor(state, "card:" + id, ctx), resultLine(data.result, "card:" + id, ctx), c.runSlot]);
    };
    return c;
  }

  /** The bar of one language: four parts sized by count; the widths move with a css transition. */
  function makeMeter() {
    const parts = {};
    const node = el("span", { class: "ov-meter", "aria-hidden": "true" }, PARTS.map(function (p) {
      parts[p[0]] = el("span", { class: "ov-meter-part tone-" + p[1] });
      return parts[p[0]];
    }));
    return {
      node: node,
      update: function (row) {
        const total = PARTS.reduce(function (sum, p) { return sum + Math.max(0, Number(row[p[0]]) || 0); }, 0);
        PARTS.forEach(function (p) {
          const share = total ? Math.max(0, Number(row[p[0]]) || 0) / total * 100 : 0;
          // The style object, not a style attribute: the webview's policy allows only this.
          parts[p[0]].style.setProperty("width", share + "%");
        });
      }
    };
  }

  /**
   * The status word of a language row. It names the next act, not the damage: the lines under the row
   * say what is wrong and how many, so the word never repeats them ("Broken texts" said nothing).
   */
  function rowWord(row) {
    // A read-only project's rows are neutral (nothing can be pressed to fix them) but still say what is wrong;
    // the neutral word alone ("Not translated") would be false for a row with wrong or doubtful texts.
    if (row.level === "neutral" && row.broken > 0) { return t("overview.row.word.problem"); }
    if (row.level === "neutral" && row.warnings > 0) { return t("overview.row.word.review"); }
    if (row.level !== "attention") { return t("overview.row.word." + row.level); }
    if (row.listed === "disk_only") { return t("overview.row.word.unlisted"); }
    if (row.warnings > 0) { return t("overview.row.word.review"); }
    return t(row.missing > 0 ? "overview.row.word.untranslated" : "overview.row.word.attention");
  }

  /**
   * The causes of one severity as plain text links, "Placeholder changed: 210" (UI plan 4.6: not bordered
   * buttons, so the row's one fix button stands out): each opens Problems on this language and cause,
   * which lists the texts. The names are the Problems tab's own group titles.
   */
  function causeButtons(row, severity, ctx) {
    return (row.reasons || []).filter(function (c) { return c.severity === severity; }).map(function (c) {
      return kit.button({ busyOnClick: false, kind: "link",
        label: t("overview.row.cause", { cause: t("problems.kind." + c.kind), count: kit.number(c.count) }),
        ariaLabel: t("overview.row.cause_aria", { cause: t("problems.kind." + c.kind), count: kit.number(c.count), language: row.name }),
        onClick: function () { ctx.op("showProblems", { locale: row.locale, severity: severity, kind: c.kind }); } });
    });
  }

  /** One line under a language row: what is wrong with how many texts, its causes, then the way to fix it. */
  function countLine(id, text, causes, action) {
    return el("li", { class: "ov-row-line", dataset: { line: id } }, [
      el("span", { class: "ov-row-line-text", text: text }),
      causes.length ? el("span", { class: "ov-row-causes" }, causes) : null,
      action || null]);
  }

  /** True while the row's buttons that write must wait: a run on it or on this screen, or its own question. */
  function rowWaits(row, state) {
    return Boolean(row.running) || Boolean(state.busy) || (Boolean(state.confirm) && state.confirmFor === "lang:" + row.locale);
  }

  /** True when translation runs cannot fill this row's untranslated texts (off in this build). */
  function translationOff(row, state) {
    return state.translation === false || Boolean(row.off.translate_missing);
  }

  /** True when the row offers Translate {n} Texts: untranslated texts and translation runs on. */
  function translateOffered(row, state) {
    return row.missing > 0 && row.menu.indexOf("translate_missing") >= 0 && !translationOff(row, state);
  }

  /** The row's Translate {n} Texts: opens Translate with only this language as the run's scope (plan 4.6). */
  function translateButton(row, ctx) {
    return kit.button({ label: tp("overview.row.translate", row.missing, { count: kit.number(row.missing) }), icon: "globe",
      onClick: function () { ctx.op("translateLanguage", { locale: row.locale }); } });
  }

  /** True when the closed row's one fix is Show {n} Doubtful Texts (the opened line then does not repeat it). */
  function fixIsDoubtful(row, state) {
    return row.broken === 0 && row.warnings > 0 && !translateOffered(row, state);
  }

  /** Show {n} Doubtful Texts: opens Problems on this language's warnings. "Review" belongs to the Review tab. */
  function doubtfulButton(row, ctx) {
    return kit.button({ label: tp("overview.row.doubtful", row.warnings, { count: kit.number(row.warnings) }), icon: "checklist", busyOnClick: false,
      onClick: function () { ctx.op("showProblems", { locale: row.locale, severity: "warning" }); } });
  }

  /**
   * The ONE fix button on the closed row (plan 4.6, 5.3: a warning and its fix sit on the closed row):
   *   - wrong translations: Repair {n} Texts, or Allow Changes while writes are held (none when read-only;
   *     the opened row says why). Off, with the reason, while this window is outdated (item 28);
   *   - untranslated texts only: Translate {n} Texts, which opens Translate (writes nothing, so neither the
   *     approval nor a run holds it);
   *   - doubtful texts with nothing to translate: Show {n} Doubtful Texts, which opens Problems;
   *   - a language only on disk: Change Languages, which opens Setup > Languages where it is added.
   * Null during a run on the row or the screen, or while its own question is open (the bar's button is the one).
   */
  function rowFix(row, state, ctx) {
    if (row.broken > 0) {
      if (rowWaits(row, state)) { return null; }
      if (state.approval === "needed" || state.approval === "read_only") { return allowButton(state, ctx); }
      const repair = kit.button({ label: tp("overview.row.repair", row.broken, { count: kit.number(row.broken) }), icon: "wrench",
        onClick: function () { ctx.op("repairLanguage", { locale: row.locale }); } });
      if (state.outdated) {
        // The host refuses repair --apply in an outdated window; the button says why it is off, and the
        // header's Reload Window clears it.
        repair.disabled = true;
        repair.setAttribute("title", state.outdated.text);
      }
      return repair;
    }
    if (translateOffered(row, state)) { return translateButton(row, ctx); }
    // Fix (UI guide 7.11): a row with only doubtful texts had a warning and no fix while closed.
    if (row.warnings > 0) { return doubtfulButton(row, ctx); }
    if (row.listed === "disk_only") {
      return kit.button({ label: t("overview.row.change_languages"), icon: "go-to-file", busyOnClick: false,
        onClick: function () { ctx.op("openLanguages"); } });
    }
    return null;
  }

  /**
   * The lines of an opened language row: wrong translations, doubtful ones (Show {n} Doubtful Texts) and
   * untranslated ones, each with its causes as text links. The row's fix sits on the closed row (rowFix),
   * so it is not drawn again here; Translate is drawn in its line only when Repair took the row's fix.
   * While a run works on the language, or another run holds this screen, a sentence says when the writing
   * button returns; reading stays open.
   */
  function rowLines(row, state, ctx) {
    const lines = [];
    const held = state.approval === "needed" || state.approval === "read_only";
    const show = function (severity, label, icon) {
      return kit.button({ label: label, icon: icon, busyOnClick: false,
        onClick: function () { ctx.op("showProblems", { locale: row.locale, severity: severity }); } });
    };
    // Counts that can add up to more than the total are explained once, beside the causes.
    const overlaps = ["broken", "warning"].some(function (s) {
      const sum = (row.reasons || []).filter(function (c) { return c.severity === s; }).reduce(function (n, c) { return n + c.count; }, 0);
      return sum > (s === "broken" ? row.broken : row.warnings);
    });
    if (row.broken > 0) {
      const causes = causeButtons(row, "broken", ctx);
      // A tool that sends no causes still gets a way to the texts.
      if (!causes.length) { causes.push(show("broken", t("overview.row.show_texts"), "checklist")); }
      lines.push(countLine("broken", tp("overview.row.broken", row.broken, { count: kit.number(row.broken) }), causes, null));
    }
    if (row.warnings > 0) {
      // "Review" belongs to the Review tab; this opens Problems, so it says what it shows (plan 4.6).
      lines.push(countLine("warnings", tp("overview.row.warnings", row.warnings, { count: kit.number(row.warnings) }),
        // The button is drawn once: on the closed row when it is that row's fix, else here.
        causeButtons(row, "warning", ctx), fixIsDoubtful(row, state) ? null : doubtfulButton(row, ctx)));
    }
    const off = translationOff(row, state);
    if (row.missing > 0) {
      // With translation runs off, untranslated texts have no write that could fill them: the line says so.
      // With wrong translations too, the closed row's fix is Repair, so Translate sits in this line.
      const action = off ? el("span", { class: "kit-muted", text: t("overview.off.translation_off") })
        : row.broken > 0 && translateOffered(row, state) ? translateButton(row, ctx) : null;
      lines.push(countLine("missing", tp("overview.row.missing", row.missing, { count: kit.number(row.missing) }),
        [show("missing", t("overview.row.show_texts"), "checklist")], action));
    }
    const note = function (text) { lines.push(el("li", { class: "ov-row-line kit-muted", text: text })); };
    if (overlaps) { note(t("overview.row.overlap")); }
    // Only Repair writes from a row now; untranslated texts are handed over to Translate.
    if (row.running) {
      // The counts come from the last check, so they are named as such while the run changes the files.
      note(t("overview.row.running"));
    } else if (row.broken > 0 && state.busy) {
      note(t("overview.row.waiting"));
    } else if (row.broken > 0 && !held && state.outdated) {
      // Why Repair is off, and where its fix is (the header's Reload Window).
      note(t("overview.row.repair_outdated", { sentence: state.outdated.text }));
    }
    return lines;
  }

  /**
   * One language row (plan 5.3: a collapsed summary row): the toggle with flag, name and code, completeness,
   * status, its one fix button and the "..." menu; opened, its count lines. The row's question, result line
   * and run bar sit outside the folding part, so they are never hidden in a closed row. All rows start
   * closed; the reader's open or closed choice is kept per language (kit.rememberFold).
   */
  function makeRow(locale, ctx) {
    const r = { locale: locale };
    r.foldId = ROW_FOLD + locale;
    r.flag = el("span", { class: "ov-row-flag" });
    r.name = el("span", { class: "ov-row-name" });
    r.code = el("span", { class: "ov-row-code", text: locale });
    r.meter = makeMeter();
    r.pct = el("span", { class: "ov-row-pct" });
    r.counts = el("ul", { class: "ov-row-counts" });
    r.countsKey = null;
    r.note = el("span", { class: "ov-row-note kit-muted" });
    r.status = kit.status({});
    r.busy = el("span", { class: "ov-row-busy", hidden: true }, kit.spinner());
    r.slot = el("div", { class: "ov-slot" });
    // Where this language's run bar (progress, failure) appears, under its row.
    r.runSlot = kit.runSlot("lang:" + locale);
    // Change Languages opens Setup > Languages; every other item is this row's own action.
    r.menu = kit.menu({ label: "", items: [], onSelect: function (item) {
      if (item === "change_languages") { ctx.op("openLanguages"); } else { ctx.op("menu", { locale: locale, item: item }); }
    } });
    r.fix = el("span", { class: "ov-row-fix" });
    r.sub = el("div", { class: "ov-row-sub" }, [r.counts, r.note]);
    // What to do on a read-only project; outside the folding part, so a closed row shows it too.
    r.readOnly = el("p", { class: "ov-row-readonly kit-muted", text: t("overview.row.read_only"), hidden: true });
    // The disclosure: a native list button (style guide 5.2), with the language as its label.
    r.toggle = el("button", { type: "button", class: "list-btn ov-row-toggle", "aria-expanded": "false" }, [
      kit.icon("chevron-right", { class: "ov-row-chevron" }), r.flag, el("span", { class: "ov-row-label" }, [r.name, r.code])]);
    /** Open or close the row's lines; the attribute drives the chevron and the hidden part. */
    r.setOpen = function (open) {
      r.toggle.setAttribute("aria-expanded", String(Boolean(open)));
      r.sub.hidden = !open;
    };
    r.toggle.addEventListener("click", function () {
      const open = r.toggle.getAttribute("aria-expanded") !== "true";
      r.setOpen(open);
      // The reader's own choice outlives the redraw and the panel (the same store as the folds).
      kit.rememberFold(r.foldId, open);
    });
    // Every row starts closed (plan 5.3) unless the reader opened it before.
    r.setOpen(kit.foldChoice(r.foldId) === true);
    r.node = el("li", { class: "ov-row", tabindex: "0", dataset: { locale: locale } }, [
      el("div", { class: "ov-row-main" }, [
        r.toggle,
        el("span", { class: "ov-row-progress" }, [r.meter.node, r.pct]),
        r.status.node, r.busy, r.fix, r.menu.button]),
      r.readOnly,
      r.sub,
      r.slot]);
    // The header's Expand All (kit.closedSections) opens a row like a click on its toggle.
    r.node.saropaSection = { head: r.toggle, closed: function () { return r.toggle.getAttribute("aria-expanded") !== "true"; },
      open: function () { r.setOpen(true); kit.rememberFold(r.foldId, true); } };
    r.menu.attach(r.node);
    r.items = null;
    /** Redraw from the row's state. */
    r.update = function (row, state) {
      // Redrawn on a rename too: the flag follows the shown name, which a settings change can alter.
      const flagKey = row.locale + "|" + row.name;
      if (r.flagKey !== flagKey) {
        r.flagKey = flagKey;
        r.flag.replaceChildren(kit.flag(row.locale, { name: row.name }));
      }
      r.name.textContent = row.name;
      r.meter.update(row);
      const complete = row.broken === 0 && row.warnings === 0 && row.missing === 0 && row.total > 0;
      r.pct.textContent = row.total ? t("overview.row.complete", { pct: kit.pct(row.cleanPct, complete) }) : t("overview.row.no_texts");
      // The lines are rebuilt only when what they show changes, so keyboard focus stays on its button.
      const countsKey = JSON.stringify([row.broken, row.warnings, row.missing, row.reasons, row.running, row.menu, row.off,
        row.listed, row.name, state.busy, state.approval, state.approvalSwitch || null, state.outdated || null, state.translation,
        Boolean(state.confirm) && state.confirmFor === "lang:" + row.locale]);
      if (countsKey !== r.countsKey) {
        r.countsKey = countsKey;
        // Only non-zero counts make a line; a complete row says nothing more (the percent and badge do).
        const lines = rowLines(row, state, ctx);
        r.counts.replaceChildren.apply(r.counts, lines);
        r.counts.hidden = !lines.length;
        // The closed row's one fix follows the same inputs, so it is rebuilt with the lines (focus stays otherwise).
        const fix = rowFix(row, state, ctx);
        r.fix.replaceChildren.apply(r.fix, fix ? [fix] : []);
      }
      r.note.textContent = row.listed === "both" ? "" : t("overview.row." + row.listed);
      r.note.hidden = row.listed === "both";
      // Fix: a read-only row stayed red with nothing to press, and its one way out was hidden in the closed row.
      r.readOnly.hidden = !(state.approval === "read_only" && row.broken + row.warnings + row.missing > 0);
      r.status.update({ level: row.level, word: rowWord(row) });
      // One signal per status: the badge above; no colored border around the row.
      r.busy.hidden = !row.busy;
      r.node.setAttribute("aria-busy", String(Boolean(row.busy)));
      r.node.setAttribute("aria-label", row.name + ", " + r.pct.textContent + ", " + rowWord(row));
      // The toggle names the row it opens, for a screen reader that lands on it alone.
      r.toggle.setAttribute("aria-label", t("overview.row.toggle", { language: row.name }));
      // The menu is rebuilt only when what applies changed, so an open menu is not closed for nothing.
      const items = JSON.stringify([row.menu, row.off, state.busy, state.outdated || null]);
      if (items !== r.items) {
        r.items = items;
        r.menu.button.setAttribute("aria-label", t("overview.row.menu", { language: row.name }));
        r.menu.button.setAttribute("title", t("overview.row.menu", { language: row.name }));
        r.menu.update(MENU_ITEMS.map(function (id) {
          // Change Languages applies to every row; the rest only where the controller says so.
          return { id: id, label: t("overview.menu." + id), icon: MENU_ICONS[id], hidden: id !== "change_languages" && row.menu.indexOf(id) < 0,
            // A run under way on this screen would refuse a second one; the item waits instead. Write Safe
            // Fixes runs repair --apply, which an outdated window may not (item 28).
            disabled: (Boolean(state.busy) && MENU_NAVIGATION.indexOf(id) < 0) || (id === "repair" && Boolean(state.outdated)) };
        }));
      }
      r.slot.replaceChildren();
      // The persistent run slot is re-appended, so a run bar inside it survives the redraw of the line.
      kit.append(r.slot, [confirmFor(state, "lang:" + row.locale, ctx), resultLine(row.result, "lang:" + row.locale, ctx), r.runSlot]);
    };
    return r;
  }

  /** The Save to Project bar: only after a change (owner ruling), with the reason when it would be refused. */
  function saveBar(state, ctx) {
    const save = state.config && state.config.save;
    if (!save) {
      return el("div", { class: "ov-save-holder" }, [confirmFor(state, "save", ctx), resultLine(state.saveResult, "save", ctx), kit.runSlot("save")]);
    }
    // While the project may not be written the bar keeps saying what is unsaved, without its button.
    const blocked = state.approval === "needed" || state.approval === "read_only";
    // Fix (UI guide 7.11): a blocked bar was yellow with no button, so nothing in it cleared the state.
    // Needed: Allow Changes sits in the bar. Read-only: nothing can be allowed, so the bar is neutral and says so.
    const readOnly = state.approval === "read_only";
    const allow = allowButton(state, ctx);
    // Fix (owner report): Save to Project stayed beside its own open confirmation bar, offering the
    // same action twice; while the save question is open only the bar's button is shown.
    const asking = Boolean(state.confirm) && state.confirmFor === "save";
    return kit.statusFrame(el("div", { class: "ov-save", role: "region", "aria-label": t("overview.save.button") }, [
      el("p", { class: "ov-save-text" }, [kit.icon("save"), el("span", { text: tp("overview.save.text", save.changes) })]),
      save.refused && save.refused.length ? el("p", { class: "kit-muted", text: t("overview.save.refused", { reason: save.refused[0] }) }) : null,
      blocked || asking ? null
        : el("div", { class: "kit-actions" }, kit.button({ label: t("overview.save.button"), icon: "save", onClick: function () { ctx.op("save"); } })),
      allow ? el("div", { class: "kit-actions" }, allow) : null,
      readOnly ? el("p", { class: "kit-muted", text: t("overview.save.read_only") }) : null,
      confirmFor(state, "save", ctx),
      // With no button, the reason a stale Save click did not start shows here. A line with Undo shows too
      // (plan 9.8): after an Undo the changes are unsaved again, so the bar is back with how the Undo ended.
      blocked || (state.saveResult && state.saveResult.undo) ? resultLine(state.saveResult, "save", ctx) : null,
      // Progress or failure of Save to Project appears under its button.
      kit.runSlot("save")
    ]), readOnly ? "neutral" : "attention");
  }

  /** Two English file sets found: a pick list of the candidates with the likely one in use. */
  function sourceChoice(state, ctx) {
    const candidates = (state.config && state.config.candidates) || [];
    if (candidates.length < 2) { return null; }
    return kit.statusFrame(el("div", { class: "kit-card ov-source" }, [
      el("h3", { class: "kit-headline-title" }, [kit.status({ level: "attention", compact: true }).node, el("span", { text: t("overview.source.title") })]),
      el("p", { class: "kit-muted", text: t("overview.source.detail") }),
      el("ul", { class: "ov-source-list" }, candidates.map(function (c) {
        return el("li", { class: "ov-source-item" }, [el("code", { class: "kit-path", text: c.file }),
          // Fix: "In use" was a pill (style guide 5.4 allows none); it is muted text now.
          c.likely ? el("span", { class: "kit-muted", text: t("overview.source.in_use") }) : null,
          // Both rows carry the button (plan section 6): on the row in use it saves that choice in the settings.
          kit.button({ label: t("overview.source.use"), onClick: function () { ctx.op("useSource", { file: c.file }); } })]);
      }))
    ]), "attention");
  }

  /**
   * The manifest files left out of the settings that the notes card does NOT already list (one container,
   * one signal). Fix: the same file showed twice on Overview, once as this red Files block and once as the
   * "manifest strings not in the settings" note group, each with its own Add to Settings button. The note
   * group is the one place that holds the list and the buttons while the notes are shown; this block keeps
   * only what the notes cannot show (notes hidden by the gear option, or a file the notes did not name),
   * so a file left out is never invisible and never drawn twice.
   */
  function leftOutFiles(state) {
    const files = (state.config && state.config.unlisted) || [];
    // Hidden notes (null) cover nothing: every left-out file stays in this block.
    const covered = {};
    (state.notes || []).forEach(function (n) { if (n.ruleId === MANIFEST_NOT_LISTED && n.evidence) { covered[n.evidence] = true; } });
    return files.filter(function (file) { return !covered[file]; });
  }

  /**
   * Manifest files the settings leave out: their missing language files are never reported or created
   * (an extension build that fails), so each one gets a red row and the button that adds it. Adding
   * changes the tool's copy only; the save bar then asks before the project is written.
   */
  function unlistedBlock(state, ctx) {
    const files = leftOutFiles(state);
    // Nothing left out: no card at all.
    if (!files.length) { return null; }
    return kit.statusFrame(el("div", { class: "kit-card ov-source ov-unlisted" }, [
      el("h3", { class: "kit-headline-title" }, [kit.status({ level: "problem", compact: true }).node, el("span", { text: t("overview.unlisted.title") })]),
      el("p", { class: "kit-muted", text: t("overview.unlisted.detail") }),
      el("ul", { class: "ov-source-list" }, files.map(function (file) {
        return el("li", { class: "ov-source-item" }, [el("code", { class: "kit-path", text: file }),
          kit.button({ label: t("overview.unlisted.add"), onClick: function () { ctx.op("addResource", { file: file }); } })]);
      }))
    ]), "problem");
  }

  /**
   * The neutral line shown where the notes card would be when the project is the tool's own folder.
   * Neutral (UI guide 7.11): nothing is wrong, so no warning marker; the one button names the act that
   * moves on, opening VS Code's folder picker (the same command the no-folder card uses).
   */
  function hubRepoNotice(ctx) {
    return card("neutral", t("overview.notes.hub_repo"), null,
      [kit.button({ label: t("overview.notes.choose_project"), icon: "folder-opened", busyOnClick: false,
        onClick: function () { ctx.command("vscode.openFolder"); } })]);
  }

  /**
   * The settings notes: a collapsible part that is already filled (no Show button; plan 7.4). Its
   * header carries the count and the worst note's color, border and icon (green when there are none),
   * so the part reads closed. Returns null when the notes are hidden (the gear option).
   */
  function notesBlock(state, ctx) {
    const notes = state.notes;
    if (!notes) {
      // The tool's own folder has no settings check: say so in the card's place instead of letting it
      // vanish unexplained (null notes also mean "hidden by the gear option", which stays silent).
      return state.hubRepo ? hubRepoNotice(ctx) : null;
    }
    // The worst note sets the part's level: one red note makes it red, else yellow, else green.
    const level = notes.some(function (n) { return n.level === "problem"; }) ? "problem"
      : notes.length ? "attention" : "ok";
    const groups = noteGroups(notes);
    // The card of the left-out files is gone once its last file is added; its outcome then shows under the
    // list, so an Add to Settings click never ends with nothing on screen.
    const orphaned = !groups.some(function (g) { return g.key === MANIFEST_NOT_LISTED; });
    return kit.fold({ id: "fold.overview.notes", title: tp("overview.notes.title", notes.length), level: level, class: "ov-notes",
      // The header pill carries its fix too (no warning without its fix): one line, visible while the part is closed.
      note: notes.length ? t("overview.notes.next") : "",
      children: [
        groups.length ? el("ul", { class: "ov-notes-list" }, groups.map(function (g) { return noteGroupCard(g, ctx, state); }))
          : el("p", { class: "kit-muted", text: t("overview.notes.none") }),
        orphaned ? resultLine(state.notesResult, NOTES_TARGET, ctx) : null,
        // The run slot is one node: it is placed here only while no card holds it and an outcome is kept here.
        orphaned && state.notesResult ? notesSlot() : null] }).node;
  }

  /**
   * One group per kind of note (rule id), worst level first: 64 near-identical notes become one card
   * with one fix, not 64 rows. Order inside a group is the order the tool sent.
   */
  function noteGroups(notes) {
    const byRule = {};
    const order = [];
    notes.forEach(function (n) {
      const key = n.ruleId || n.title || n.detail;
      if (!byRule[key]) { byRule[key] = { key: key, title: n.title || n.detail, fix: n.fix, level: n.level, items: [] }; order.push(key); }
      const g = byRule[key];
      // The group takes the worst level of its notes (one red note makes the card red).
      if (n.level === "problem") { g.level = "problem"; }
      g.items.push(n);
    });
    // Red groups first so the worst kind is on top; a stable sort keeps the tool's order otherwise.
    return order.map(function (k) { return byRule[k]; }).sort(function (a, b) {
      return (a.level === "problem" ? 0 : 1) - (b.level === "problem" ? 0 : 1);
    });
  }

  /** The changed lines whose full text the person asked to see, kept so a redraw does not fold them again. */
  const manifestFullOpen = {};

  /**
   * One changed line of the fix: the file and line, then the line before (struck out) and after, as the tool
   * computed them. A line the tool had to cut carries its complete text (full_before, full_after); the row then
   * has one link-styled button that swaps the cut text for the complete text in place (no pop-up, no tooltip),
   * so the person approving the write can read everything that is replaced. The tool decides what is cut; this
   * only chooses between the two texts it sent.
   */
  function manifestChangeRow(c) {
    const row = el("li", { class: "ov-mt-row" });
    const id = c.file + ":" + c.line;
    const hasFull = typeof c.full_after === "string";
    function draw() {
      const open = hasFull && Boolean(manifestFullOpen[id]);
      const before = open ? c.full_before : c.before;
      const after = open ? c.full_after : c.after;
      // Null parts are dropped first: replaceChildren would draw them as the text "null".
      row.replaceChildren.apply(row, [
        el("code", { class: "kit-path", text: t("overview.manifest_text.where", { file: c.file, line: kit.number(c.line) }) }),
        before ? el("code", { class: "ov-mt-before", text: before }) : null,
        el("code", { class: "ov-mt-after", text: after }),
        hasFull ? el("div", { class: "kit-actions" }, kit.button({
          label: t(open ? "overview.manifest_text.hide_full" : "overview.manifest_text.show_full"), kind: "link", busyOnClick: false,
          onClick: function () { manifestFullOpen[id] = !open; draw(); } })) : null].filter(Boolean));
    }
    draw();
    return row;
  }

  /**
   * The Fix Literal Text part of the literal-text note card (no warning without its fix): before the preview the
   * one button names the act; after it the card shows the lines of package.json and package.nls.json that would
   * change, right here, and the button that writes them. That button is the inline confirmation (no pop-up). While
   * the project may not be written, the card holds Allow Changes in its place (the same one-click button as the
   * Save bar); a read-only project gets a plain sentence, because nothing can be allowed.
   */
  function manifestTextBlock(state, ctx) {
    const mt = state.manifestText || { plan: null, result: null };
    const plan = mt.plan;
    const readOnly = state.approval === "read_only";
    const parts = [];
    if (!plan) {
      // Read-only: the fix sentence above already says what to edit by hand; the button would only lead to a refusal.
      parts.push(readOnly ? el("p", { class: "kit-muted", text: t("overview.manifest_text.read_only") })
        // A stale or digest-less plan was dropped: the same button, named Preview Again, previews the files as they are now.
        : el("div", { class: "kit-actions" }, kit.button({ label: t(mt.stale ? "overview.manifest_text.preview_again" : "overview.manifest_text.fix"), icon: "wand",
          onClick: function () { ctx.op("previewManifestText", null); } })));
    } else {
      const rows = plan.changes.map(manifestChangeRow);
      parts.push(el("p", { class: "ov-mt-summary", text: tp("overview.manifest_text.summary", plan.keys.length,
        { count: kit.number(plan.keys.length) }) }));
      // A long list is one closed part with its count, so the card stays short.
      parts.push(rows.length > MANIFEST_ROWS_OPEN
        ? kit.fold({ id: "fold.overview.manifest_text", title: t("overview.manifest_text.show_all", { count: kit.number(rows.length) }),
          class: "ov-mt-changes", children: el("ul", { class: "ov-mt-list" }, rows) }).node
        : el("ul", { class: "ov-mt-list" }, rows));
      if (plan.skipped.length) {
        // Texts the tool could not place exactly are left as they are; each says why, and the places below name them.
        parts.push(el("p", { class: "kit-muted", text: tp("overview.manifest_text.skipped", plan.skipped.length,
          { count: kit.number(plan.skipped.length) }) }));
      }
      const allow = allowButton(state, ctx);
      parts.push(el("div", { class: "kit-actions" }, [
        // Allow Changes replaces the write button while the project may not be written; read-only has neither.
        allow || (readOnly ? null : kit.button({ label: t("overview.manifest_text.write"), icon: "save",
          onClick: function () { ctx.op("writeManifestText", null); } })),
        kit.button({ label: t("overview.manifest_text.cancel"), kind: "secondary", busyOnClick: false,
          onClick: function () { ctx.op("cancelManifestText", null); } })]));
      if (readOnly) { parts.push(el("p", { class: "kit-muted", text: t("overview.manifest_text.read_only") })); }
    }
    // The outcome and the run bar open in this card, next to the button that asked.
    parts.push(resultLine(mt.result, MANIFEST_TEXT_TARGET, ctx), manifestSlot());
    return parts;
  }

  /**
   * One kind's card: the kind's name with its count, what to do (always present: the tool's sentence,
   * else the generic one), the button when the tool can do it (manifest files left out of the settings),
   * and the places the kind was found. One note shows its own detail; many show only the places, so the
   * same sentence is never repeated per row (owner rules: no repeated text, one container one signal).
   */
  function noteGroupCard(g, ctx, state) {
    const many = g.items.length > 1;
    const canAdd = g.key === MANIFEST_NOT_LISTED;
    // "Add All": only for the kind with a deterministic, safe edit (adding a file to the tool's own copy of the
    // settings; Save to Project still asks before the project is written), and only when it saves clicks, that
    // is when at least two of its files can be added. The extension rebuilds the list from the tool's own
    // detection, so this button never names files itself.
    const addable = canAdd ? g.items.filter(function (n) {
      return n.evidence && ((state.config && state.config.unlisted) || []).indexOf(n.evidence) >= 0;
    }).length : 0;
    const addAll = addable > 1 ? kit.button({ label: t("overview.notes.add_all", { count: kit.number(addable) }), icon: "add",
      onClick: function () { ctx.op("addAllResources", null); } }) : null;
    const places = g.items.filter(function (n) { return n.evidence; }).map(function (n) {
      return el("li", { class: "ov-source-item" }, [el("code", { class: "kit-path", text: n.evidence, title: n.detail }),
        // Adding is the existing, approval-gated change of the tool's copy; the save bar asks before writing.
        // Fix: the outcome went to the "general" slot, which a failed first check does not draw, so the click
        // showed nothing. The target sends the run bar and result to this card.
        canAdd ? kit.button({ label: t("overview.unlisted.add"), onClick: function () { ctx.op("addResource", { file: n.evidence, target: NOTES_TARGET }); } }) : null]);
    });
    // Few places are listed in the card; many go behind a closed part with their count.
    const placesNode = !places.length ? null
      : (many && !canAdd && places.length > 3)
        ? kit.fold({ id: "fold.overview.notes." + g.key, title: tp("overview.notes.places", places.length), class: "ov-note-places",
          children: el("ul", { class: "ov-source-list" }, places) }).node
        : el("ul", { class: "ov-source-list" }, places);
    return kit.statusFrame(el("li", { class: "ov-note ov-note-group" }, [
      el("div", { class: "ov-note-head" }, [kit.status({ level: g.level, compact: true }).node,
        el("strong", { text: g.title }), many ? el("span", { class: "kit-count", text: String(g.items.length) }) : null]),
      // A single note says its own specifics; a group says only the kind (its notes differ in a number or a file).
      many ? null : el("p", { class: "kit-muted", text: g.items[0].detail }),
      // Fix: the fallback pointed at "the file named on this card" even for a note that names no file.
      el("p", { class: "ov-note-fix", text: g.fix || t(places.length ? "overview.notes.fix_generic" : "overview.notes.fix_no_file") }),
      addAll ? el("div", { class: "kit-actions" }, addAll) : null,
      // The question, the outcome and the run bar of Add All open in this card, next to the button
      // that asked (a result must not sit elsewhere on the screen).
      canAdd ? confirmFor(state, NOTES_TARGET, ctx) : null,
      canAdd ? resultLine(state.notesResult, NOTES_TARGET, ctx) : null,
      canAdd ? notesSlot() : null,
      // The literal-text kind: one-click fix with its diff inline.
      g.key === MANIFEST_LITERAL ? manifestTextBlock(state, ctx) : null,
      placesNode]), g.level);
  }

  /** The settings notes in a holder that is kept between updates (the result view). */
  function notesPart(state, holder, ctx) {
    holder.replaceChildren();
    // The user's open or closed choice is kept by the shared part, not read back from the old node.
    kit.append(holder, [notesBlock(state, ctx)]);
  }

  // ---------------------------------------------------------------- project choices (settings UI plan 4.5)

  /**
   * A setting's name with its (i) button, which opens the catalog's explanation inline under it (settings
   * UI plan 4.7 item 2): a real button (Enter and Space), aria-expanded set, focus kept on the button.
   */
  function settingName(s) {
    const aboutId = "ov-about-" + s.id.replace(/[^A-Za-z0-9_-]/g, "_");
    const about = el("p", { class: "set-about", id: aboutId, hidden: true, text: s.about });
    const button = kit.iconButton("info", t("overview.settings.info", { name: s.label }), function () {
      about.hidden = !about.hidden;
      button.setAttribute("aria-expanded", String(!about.hidden));
    }, { class: "set-info" });
    button.setAttribute("aria-expanded", "false");
    button.setAttribute("aria-controls", aboutId);
    return { head: el("span", { class: "set-setting-name" }, [el("span", { class: "set-setting-label", text: s.label }), button]), about: about };
  }

  /** A save's outcome in its row: saving, saved, or the tool's refusal with Open Log. */
  function settingOutcome(o, ctx) {
    // One shared borderless note (kit.saveNote): icon plus words, no box, fades when it is a plain success.
    return kit.saveNote(o, { saving: t("overview.settings.saving"), openLog: t("kit.run.open_log"),
      onOpenLog: function (ref) { ctx.openRef(ref); } });
  }

  /**
   * One setting row with its (i): built from one settingName call so the button opens its own text.
   * control sits in the head (a switch); body sits under it (picks, lists, ticks).
   */
  function choiceRow(s, control, body, ctx) {
    const name = settingName(s);
    return el("div", { class: "set-setting ov-setting", dataset: { row: s.id } }, [
      // The save note stands beside the control (small, borderless), not in a line of its own below.
      el("div", { class: "set-setting-head" }, [name.head, el("span", { class: "set-setting-control" },
        [el("span", { class: "set-row-status", role: "status" }, settingOutcome(s.outcome, ctx)), control || null])]),
      name.about, body || null]);
  }

  /**
   * An on/off setting as a switch that saves on one click (settings UI plan 4.7 item 4): it flips and
   * says Saving at once, so the click is seen before the tool answers.
   */
  function settingSwitch(s, ctx) {
    const node = el("button", { type: "button", class: "set-switch", role: "switch", "aria-checked": String(Boolean(s.on)), "aria-label": s.label },
      el("span", { class: "set-switch-track", "aria-hidden": "true" }, el("span", { class: "set-switch-thumb" })));
    // A second click while the first saves would race it.
    node.disabled = Boolean(s.outcome && s.outcome.phase === "saving");
    node.addEventListener("click", function () {
      const next = !s.on;
      node.setAttribute("aria-checked", String(next));
      node.disabled = true;
      ctx.op("projectSetting", { id: s.id, on: next });
    });
    return node;
  }

  // The import preview keeps only this many examples of each kind, however long the paste is, so a file
  // of thousands of entries costs counts and a short list, never thousands of rows.
  const PREVIEW_SAMPLES = 50;
  // Examples shown before the person expands a kind.
  const PREVIEW_FEW = 3;
  // An example longer than this is cut for display (the entry itself is untouched).
  const PREVIEW_CLIP = 60;

  /**
   * What a pasted or imported list would do, before anything is written. It mirrors the tool's own rules
   * (projconf.py _split_entries and _add_many): a text with a line break is split on lines only, else on
   * commas; entries are trimmed and blank ones dropped; one with a control character or longer than
   * maxEntry (the tool's limit, sent with the row) is refused; one already listed or seen earlier in the
   * same text adds nothing. Returns counts of every kind and the first PREVIEW_SAMPLES examples of each.
   */
  function importPreview(text, items, maxEntry) {
    const body = String(text || "");
    // Same split as the tool, so the preview and the add never disagree on what an entry is.
    const parts = /[\r\n]/.test(body) ? body.split(/\r\n|\r|\n/) : body.split(",");
    // A set keeps thousands of membership tests cheap.
    const listed = new Set(items || []);
    const seen = new Set();
    const out = { fresh: 0, already: 0, repeated: 0, rejected: 0,
      samples: { fresh: [], already: [], repeated: [], rejected: [] } };
    const note = function (kind, value) {
      out[kind] += 1;
      if (out.samples[kind].length < PREVIEW_SAMPLES) { out.samples[kind].push(value); }
    };
    parts.forEach(function (raw) {
      const entry = raw.trim();
      // Blank entries (a trailing line break, "a,,b") are dropped by the tool without a count.
      if (!entry) { return; }
      // Python's str.isprintable allows a plain space but no other separator or control character; the
      // length is in characters (code points), like the tool's.
      if (/[\p{C}\p{Z}]/u.test(entry.replace(/ /g, ""))) { note("rejected", { text: entry, reason: "control" }); return; }
      if (Array.from(entry).length > maxEntry) { note("rejected", { text: entry, reason: "long" }); return; }
      if (listed.has(entry)) { note("already", entry); return; }
      if (seen.has(entry)) { note("repeated", entry); return; }
      seen.add(entry);
      note("fresh", entry);
    });
    return out;
  }
  // The pure part is shared with the unit tests (and nothing else) through one named global.
  root.SaropaImportPreview = importPreview;

  /**
   * A list of free words (US spelling keys or phrases): chips with Remove, and a short text box with
   * Add, like the words kept in English on Setup > Settings. The words are the user's own, so nothing
   * can offer them as a pick.
   */
  function wordList(s, ctx) {
    // Each list says what it takes (text names or patterns, or phrases) and that many may be pasted.
    // WS27: a regional language's lists carry their own kind ("keep" or "phrase"); D10 and D11 are the English ones.
    const kind = s.kind || (s.id === "D10" ? "keep" : "phrase");
    const hint = s.kind ? (kind === "keep" ? t("overview.settings.new_keep_base") : t("overview.settings.new_variety_phrase"))
      : kind === "keep" ? t("overview.settings.new_keep") : t("overview.settings.new_phrase");
    // The filter, the page and the unsent paste of this list survive the redraw that follows a save
    // (the whole section is rebuilt when its data changes), so a filtered view is not lost by an add.
    const ui = listUi[listKey(s.id)] || (listUi[listKey(s.id)] = { filter: "", shown: LIST_PAGE, draft: "", sent: false, previewText: "", previewOpen: {} });
    // The paste went in and the tool took it: the box starts empty again. A refusal keeps the draft,
    // so thousands of pasted lines are never lost to one failed save.
    // Any settled outcome ends the pending send: a refusal must not leave `sent` set, or a later unrelated
    // save in this row (removing a chip) would wipe a draft that was never accepted.
    if (ui.sent && s.outcome && s.outcome.phase !== "saving") {
      if (s.outcome.phase === "saved") { ui.draft = ""; }
      ui.sent = false;
    }
    const saving = Boolean(s.outcome && s.outcome.phase === "saving");
    // The preview of a pasted or imported list, drawn in this card in place of the paste row while open.
    const previewBox = el("div", { class: "ov-import-preview", role: "group", "aria-label": t("overview.settings.preview.title") });
    const pasteRow = el("div", { class: "set-row set-paste-row" });
    const clip = function (text) { return text.length > PREVIEW_CLIP ? text.slice(0, PREVIEW_CLIP) + "…" : text; };
    // One example as plain text; a refused one says why, in words, next to it.
    const sampleText = function (kind, item) {
      if (kind !== "rejected") { return clip(item); }
      return clip(item.text) + " (" + (item.reason === "long"
        ? t("overview.settings.preview.why_long", { max: kit.number(s.maxEntry) }) : t("overview.settings.preview.why_control")) + ")";
    };
    const renderPreview = function () {
      previewBox.replaceChildren();
      const open = Boolean(ui.previewText);
      previewBox.hidden = !open;
      pasteRow.hidden = open;
      if (!open) { return; }
      const result = importPreview(ui.previewText, s.items, s.maxEntry);
      previewBox.appendChild(el("p", { class: "set-label", text: t("overview.settings.preview.title") }));
      [["fresh", "overview.settings.preview.new"], ["already", "overview.settings.preview.already"],
        ["repeated", "overview.settings.preview.repeated"], ["rejected", "overview.settings.preview.rejected"]].forEach(function (pair) {
        const kind = pair[0];
        const total = result[kind];
        const samples = result.samples[kind];
        const expanded = Boolean(ui.previewOpen[kind]);
        const part = el("div", { class: "ov-import-part" }, [el("div", { class: "ov-import-kind" },
          [el("strong", { text: t(pair[1]) }), el("span", { class: "kit-count", text: kit.number(total) })])]);
        if (total) {
          // A few examples inline; Show more opens up to PREVIEW_SAMPLES of them, never every row.
          const shown = samples.slice(0, expanded ? PREVIEW_SAMPLES : PREVIEW_FEW);
          part.appendChild(expanded
            ? el("ul", { class: "set-chips" }, shown.map(function (item) { return el("li", { class: "set-chip", text: sampleText(kind, item) }); }))
            : el("p", { class: "kit-muted", text: shown.map(function (item) { return sampleText(kind, item); }).join(", ") }));
          if (total > PREVIEW_FEW) {
            if (expanded && total > PREVIEW_SAMPLES) {
              part.appendChild(el("span", { class: "kit-muted", text: t("overview.settings.showing", { shown: kit.number(PREVIEW_SAMPLES), total: kit.number(total) }) }));
            }
            part.appendChild(kit.button({ label: expanded ? t("overview.settings.preview.fewer") : t("overview.settings.more"), kind: "link", busyOnClick: false,
              onClick: function () { ui.previewOpen[kind] = !expanded; renderPreview(); } }));
          }
        }
        previewBox.appendChild(part);
      });
      // Refused entries are neutral information: the plain sentence says what to change, and Cancel
      // returns to the paste to change it (no warning state without its fix).
      if (result.rejected) {
        previewBox.appendChild(el("p", { class: "kit-muted", text: t("overview.settings.preview.fix", { max: kit.number(s.maxEntry) }) }));
      }
      const go = kit.button({ label: tp("overview.settings.preview.add", result.fresh), icon: "add", busyOnClick: false, onClick: function () {
        // The one write: the original text goes through the same add path as before.
        const text = ui.previewText;
        ui.previewText = "";
        ui.sent = true;
        renderPreview();
        ctx.op("projectSetting", { id: s.id, addMany: text });
      } });
      // Nothing new means nothing to write; the counts above say why.
      go.disabled = saving || result.fresh === 0;
      const cancel = kit.button({ label: t("overview.settings.preview.cancel"), kind: "secondary", busyOnClick: false, onClick: function () {
        // The draft in the paste box is kept so it can be edited; an imported file is simply dropped.
        ui.previewText = "";
        renderPreview();
      } });
      previewBox.appendChild(el("div", { class: "set-row" }, [go, cancel]));
    };
    const box = el("textarea", { class: "set-input set-paste", rows: "2", dataset: { focus: "ov-word-" + s.id },
      "aria-label": hint, placeholder: hint, spellcheck: "false" });
    box.value = ui.draft;
    box.addEventListener("input", function () { ui.draft = box.value; });
    /**
     * Send text to the tool. A paste that holds line breaks or commas (or any imported file) is a list
     * and goes as one call; a single entry keeps the one-word path.
     */
    const send = function (text, asList) {
      const body = String(text || "");
      if (!body.trim()) { return; }
      // Phrases (D11) may hold a comma ("Dear Sir, thank you"), so only a line break makes a phrase list;
      // keys and patterns (D10) never do, so a comma also separates them.
      // Tested on the trimmed text: a trailing line break alone does not make a one-entry paste a list.
      const listLike = kind === "phrase" ? /[\r\n]/.test(body.trim()) : /[\r\n,]/.test(body.trim());
      if (asList || listLike) {
        // A list is shown first, in this card; nothing is written until Add on the preview.
        ui.previewText = body;
        ui.previewOpen = {};
        renderPreview();
        return;
      }
      ui.sent = true;
      ctx.op("projectSetting", { id: s.id, add: body.trim() });
    };
    // Ctrl+Enter adds from the keyboard; plain Enter stays a line break so a list can be typed.
    box.addEventListener("keydown", function (event) { if (event.key === "Enter" && (event.ctrlKey || event.metaKey)) { send(box.value, false); } });
    const add = kit.button({ label: t("overview.settings.add"), icon: "add", busyOnClick: false, onClick: function () { send(box.value, false); } });
    add.disabled = saving;
    // A hidden file picker behind the Import button; the file's text goes through the same add path.
    const note = el("p", { class: "kit-muted", role: "status", hidden: true });
    const file = el("input", { type: "file", accept: ".txt,.csv,text/plain,text/csv", hidden: true, tabindex: "-1",
      "aria-label": t("overview.settings.import_label") });
    file.addEventListener("change", function () {
      const picked = file.files && file.files[0];
      if (!picked) { return; }
      note.hidden = true;
      const reader = new root.FileReader();
      const fileName = picked.name;
      reader.onload = function () {
        file.value = "";
        // A keep list (English D10 or a regional one) reads CSV cells; a phrase list keeps its lines whole.
        const text = importText(kind === "keep" ? "D10" : "D11", fileName, String(reader.result || ""));
        // A phrase file with no line break is one phrase even with a comma in it ("Dear Sir, thank you"):
        // sending it as a list would split it on that comma, as the tool does for a break-less list.
        send(text, kind === "phrase" ? /[\r\n]/.test(text.trim()) : true);
      };
      // A file that cannot be read says so in the row; nothing is sent.
      reader.onerror = function () { file.value = ""; note.textContent = t("overview.settings.import_failed"); note.hidden = false; };
      reader.readAsText(picked);
    });
    const importer = kit.button({ label: t("overview.settings.import"), icon: "go-to-file", busyOnClick: false, onClick: function () { file.click(); } });
    importer.disabled = saving;
    // The list: a count, a filter once it is long, and one page of chips with Show more. Thousands of
    // rows are never drawn at once.
    const chips = el("ul", { class: "set-chips" });
    const more = el("div", { class: "set-row" });
    const draw = function () {
      const needle = ui.filter.trim().toLowerCase();
      const hits = needle ? s.items.filter(function (w) { return w.toLowerCase().indexOf(needle) >= 0; }) : s.items;
      chips.replaceChildren();
      hits.slice(0, ui.shown).forEach(function (word) {
        chips.appendChild(el("li", { class: "set-chip" }, [el("span", { text: word }),
          kit.iconButton("close", t("overview.settings.remove", { name: word }), function () {
            ctx.op("projectSetting", { id: s.id, remove: word });
          }, { class: "set-chip-remove" })]));
      });
      more.replaceChildren();
      if (needle && !hits.length) { more.appendChild(el("span", { class: "kit-muted", text: t("overview.settings.no_match") })); }
      if (hits.length > ui.shown) {
        more.appendChild(el("span", { class: "kit-muted", text: t("overview.settings.showing", { shown: kit.number(ui.shown), total: kit.number(hits.length) }) }));
        more.appendChild(kit.button({ label: t("overview.settings.more"), kind: "link", busyOnClick: false,
          onClick: function () { ui.shown += LIST_PAGE; draw(); } }));
      }
    };
    draw();
    const filter = s.items.length > LIST_FILTER_FROM ? el("input", { type: "text", class: "set-input", maxlength: "100",
      dataset: { focus: "ov-filter-" + s.id }, "aria-label": t("overview.settings.filter"), placeholder: t("overview.settings.filter"), value: ui.filter }) : null;
    if (filter) {
      filter.value = ui.filter;
      filter.addEventListener("input", function () { ui.filter = filter.value; ui.shown = LIST_PAGE; draw(); });
    }
    [box, add, importer, file].forEach(function (node) { pasteRow.appendChild(node); });
    renderPreview();
    return el("div", { class: "ov-setting-body" }, [
      s.items.length ? el("p", { class: "kit-muted", text: t("overview.settings.count", { count: kit.number(s.items.length) }) })
        : el("p", { class: "kit-muted", text: t("overview.settings.none") }),
      filter, s.items.length ? chips : null, s.items.length ? more : null,
      previewBox, pasteRow, note]);
  }

  /**
   * Which varieties per language that has several (D9): a tick box for each offered name, so a project
   * that ships both European and Canadian French ticks both. Nothing ticked means the tool's default.
   */
  function varietyPicks(s, ctx) {
    const saving = Boolean(s.outcome && s.outcome.phase === "saving");
    // A second click while the first saves would race it, so the ticks wait for the answer.
    const none = s.items.some(function (item) { return !item.chosen.length; });
    return el("div", { class: "ov-setting-body" }, [
      el("div", { class: "ov-setting-picks" }, s.items.map(function (item) {
        const ticks = item.choices.map(function (name) {
          const tick = el("input", { type: "checkbox", dataset: { focus: "ov-variety-" + item.locale + "-" + name.replace(/[^A-Za-z0-9]/g, "_") } });
          tick.checked = item.chosen.indexOf(name) >= 0;
          // Disabled while saving (no race) and while a hand-edited name stands (a tick would overwrite it).
          tick.disabled = saving || Boolean(item.custom);
          tick.addEventListener("change", function () { ctx.op("projectSetting", { id: s.id, locale: item.locale, value: name, on: tick.checked }); });
          return el("label", { class: "ov-setting-tick" }, [tick, el("span", { text: name })]);
        });
        // A hand-edited name the ticks cannot show: it is shown as it is, read-only, with its one fix
        // beside it (UI guide 7.11). No tick can overwrite it; only Replace with ticks clears it.
        const custom = item.custom ? el("div", { class: "set-row ov-variety-custom" }, [
          el("span", { class: "kit-muted", text: t("overview.settings.custom_value", { value: item.custom }) }),
          kit.button({ label: t("overview.settings.custom_replace"), busyOnClick: false, kind: "secondary",
            onClick: function () { ctx.op("projectSetting", { id: s.id, locale: item.locale, replace: true }); } })]) : null;
        return el("div", { class: "ov-variety", role: "group", "aria-label": item.name }, [
          el("span", { class: "set-label ov-variety-name" }, [kit.flag(item.locale, { name: item.name }), el("span", { text: item.name })]),
          custom, el("div", { class: "ov-setting-ticks" }, ticks)]);
      })),
      // The rule in plain words, so no ticks never reads as a missing choice (not for a custom name, which says its own).
      none && !s.items.every(function (item) { return item.custom; }) ? el("p", { class: "kit-muted", text: t("overview.settings.varieties_default") }) : null]);
  }

  /**
   * WS27 Design 9: the regional varieties of each language with several (D9). Per language: the base pick
   * (radio, default marked), the inline Switch Base / Keep question, region ticks, the two switches, the
   * written-in choice with its evidence, the old-name fix, and the two word lists; then the Regional files
   * choice per translation file. Every warning drawn here carries its fix in the same block (UI guide 7.11).
   */
  function regionalRow(s, ctx) {
    const saving = Boolean(s.outcome && s.outcome.phase === "saving");
    // Base, written-in, on switch and Convert need Allow Changes; they are drawn off with the row's line.
    const locked = Boolean(s.allow);
    const send = function (extra) { ctx.op("projectSetting", Object.assign({ id: s.id }, extra)); };
    // An on/off switch of one language (on switch, adapt): flips at once and says Saving through the row note.
    const langSwitch = function (label, on, act, item, off) {
      const node = el("button", { type: "button", class: "set-switch", role: "switch", "aria-checked": String(Boolean(on)), "aria-label": label },
        el("span", { class: "set-switch-track", "aria-hidden": "true" }, el("span", { class: "set-switch-thumb" })));
      node.disabled = saving || Boolean(off);
      node.addEventListener("click", function () {
        node.setAttribute("aria-checked", String(!on));
        node.disabled = true;
        send({ act: act, locale: item.locale, on: !on });
      });
      return el("label", { class: "ov-setting-tick" }, [node, el("span", { text: label })]);
    };
    const blocks = s.languages.map(function (item) {
      const parts = [el("span", { class: "set-label ov-variety-name" }, [kit.flag(item.locale, { name: item.name }), el("span", { text: item.name })])];
      // An old name on the language (Design 10): Convert for a name the tool can read, Remove Name for a
      // hand-written one, which prompts no longer read. Each note has its button beside it.
      if (item.oldName) {
        const convert = item.oldName.kind !== "custom";
        let text;
        if (convert) {
          text = t("overview.regional.old_name", { name: item.oldName.text, base: item.oldName.base ? item.oldName.base.name : "" });
          if (item.oldName.writtenIn) { text += " " + t("overview.regional.old_name_written", { variety: item.oldName.writtenIn.name }); }
          if (item.oldName.adds.length) { text += " " + t("overview.regional.old_name_adds", { names: item.oldName.adds.map(function (a) { return a.name; }).join(", ") }); }
        } else {
          text = t("overview.regional.custom_name", { name: item.oldName.text, language: item.name });
        }
        const fix = kit.button({ label: convert ? t("overview.regional.convert") : t("overview.regional.remove_name"), kind: "secondary",
          busyOnClick: false, onClick: function () { send({ act: convert ? "convert" : "removeName", locale: item.locale }); } });
        fix.disabled = saving || (convert && locked);
        // A read-only project can never change it: plain information, no warning icon (UI guide 7.11).
        parts.push(el("div", { class: "set-row ov-setting-note" }, [s.allow === "read_only" ? null : kit.icon("warning", { tone: "attention" }),
          el("span", { text: text }), s.allow === "read_only" ? null : fix]));
      }
      // Not made yet: the base pick below is the default; one button puts it in force (neutral, not a warning).
      if (!item.explicit) {
        const def = item.bases.filter(function (b) { return b.isDefault; })[0] || item.bases[0];
        const use = def ? kit.button({ label: t("overview.regional.use_base", { name: def.name }), kind: "secondary", busyOnClick: false,
          onClick: function () { send({ act: "base", locale: item.locale, tag: def.tag }); } }) : null;
        if (use) { use.disabled = saving || locked; }
        parts.push(el("div", { class: "set-row" }, [el("span", { class: "kit-muted", text: t("overview.regional.not_made", { language: item.name }) }), use]));
      }
      // The base pick: one radio per allowed base, the tool's default labeled.
      if (item.bases.length > 1) {
        const group = "ov-base-" + item.locale;
        parts.push(el("div", { class: "ov-setting-ticks", role: "radiogroup", "aria-label": t("overview.regional.base") },
          [el("span", { class: "kit-muted", text: t("overview.regional.base") })].concat(item.bases.map(function (b) {
            const radio = el("input", { type: "radio", name: group, value: b.tag, dataset: { focus: "ov-base-" + item.locale + "-" + b.tag } });
            radio.checked = b.tag === item.base;
            radio.disabled = saving || locked;
            radio.addEventListener("change", function () { if (radio.checked) { send({ act: "base", locale: item.locale, tag: b.tag }); } });
            return el("label", { class: "ov-setting-tick" }, [radio, el("span", { text: b.isDefault ? t("overview.regional.default_name", { name: b.name }) : b.name })]);
          }))));
      }
      // The base switch question, inline in this block: what happens, then Switch Base or Keep.
      if (s.confirm && s.confirm.locale === item.locale) {
        parts.push(el("div", { class: "set-row ov-setting-note", role: "group" }, [
          el("span", { text: t("overview.regional.switch_question", { language: s.confirm.language, from: s.confirm.from }) }),
          kit.button({ label: t("overview.regional.switch_base"), busyOnClick: false, onClick: function () { send({ act: "switchBase", locale: item.locale }); } }),
          kit.button({ label: t("overview.regional.keep"), kind: "secondary", busyOnClick: false, onClick: function () { send({ act: "keepBase", locale: item.locale }); } })]));
      }
      // The region varieties the project ships: a tick adds or removes the language.
      if (item.regions.length) {
        parts.push(el("div", { class: "ov-setting-ticks", role: "group", "aria-label": t("overview.regional.regions") },
          [el("span", { class: "kit-muted", text: t("overview.regional.regions") })].concat(item.regions.map(function (r) {
            const box = el("input", { type: "checkbox", dataset: { focus: "ov-region-" + r.tag } });
            box.checked = Boolean(r.on);
            box.disabled = saving;
            box.addEventListener("change", function () { send({ act: "region", locale: item.locale, tag: r.tag, on: box.checked }); });
            return el("label", { class: "ov-setting-tick" }, [box, kit.flag(r.tag, { name: r.name }), el("span", { text: r.name })]);
          }))));
      }
      parts.push(el("div", { class: "ov-setting-ticks" }, [
        langSwitch(t("overview.regional.enabled"), item.enabled, "enabled", item, locked),
        langSwitch(t("overview.regional.adapt"), item.adapt, "adapt", item, false)]));
      // What the existing texts were written in (Design 6b).
      const w = item.writtenIn;
      if (w) {
        const evidence = w.evidence.length ? w.evidence.map(function (e) { return t("overview.regional.evidence_one", { name: e.name, count: kit.number(e.count) }); }).join(", ")
          : t("overview.regional.no_evidence");
        if (w.warn) {
          // other or mixed with nothing chosen: the texts wait until the person says which; the two buttons are the fix.
          // A read-only project can never answer it: plain information without the icon or the buttons.
          const readOnly = s.allow === "read_only";
          parts.push(el("div", { class: "set-row ov-setting-note" }, [readOnly ? null : kit.icon("warning", { tone: "attention" }),
            el("span", { text: t("overview.regional.written_unsure", { language: item.name, evidence: evidence }) })].concat(readOnly ? [] : w.buttons.map(function (b) {
            const btn = kit.button({ label: t("overview.regional.written_in", { name: b.name }), kind: "secondary", busyOnClick: false,
              onClick: function () { send({ act: "writtenIn", locale: item.locale, tag: b.tag }); } });
            btn.disabled = saving || locked;
            return btn;
          }))));
        } else {
          // match or none: neutral, the detected variety pre-selected and the evidence beside it.
          const select = el("select", { class: "set-input", "aria-label": t("overview.regional.written_label"), dataset: { focus: "ov-written-" + item.locale } },
            (w.configured ? [el("option", { value: "", text: t("overview.regional.written_detect") })] : []).concat(w.choices.map(function (c) {
              return el("option", { value: c.tag, text: c.name });
            })));
          select.value = w.value || "";
          select.disabled = saving || locked;
          select.addEventListener("change", function () { send({ act: "writtenIn", locale: item.locale, tag: select.value }); });
          parts.push(el("div", { class: "set-row" }, [el("span", { class: "kit-muted", text: t("overview.regional.written_label") }), select,
            el("span", { class: "kit-muted", text: evidence })]));
        }
      }
      // The two word lists, each with its own save note (their outcome is kept under their own id).
      [item.keepBase, item.phrases].forEach(function (list) {
        parts.push(el("div", { class: "ov-setting-body", dataset: { row: list.id } }, [
          el("div", { class: "set-setting-head" }, [el("span", { class: "set-label", text: list.kind === "keep" ? t("overview.regional.keep_label") : t("overview.regional.phrase_label") }),
            el("span", { class: "set-row-status", role: "status" }, settingOutcome(list.outcome, ctx))]),
          wordList(list, ctx)]));
      });
      return el("div", { class: "ov-variety", role: "group", "aria-label": item.name }, parts);
    });
    // Regional files: a choice per translation file, the default marked; never a warning.
    const files = s.files.length ? el("div", { class: "ov-setting-body" }, [
      el("span", { class: "set-label", text: t("overview.regional.files") }),
      el("p", { class: "kit-muted", text: t("overview.regional.files_about") })].concat(s.files.map(function (f) {
      const label = function (v) {
        const word = v === "full" ? t("overview.regional.files_full") : t("overview.regional.files_base");
        return v === f.defaultValue ? t("overview.regional.default_name", { name: word }) : word;
      };
      const select = el("select", { class: "set-input", "aria-label": t("overview.regional.files_for", { file: f.resource }) },
        ["full", "base"].map(function (v) { return el("option", { value: v, text: label(v) }); }));
      select.value = f.value;
      select.disabled = saving;
      select.addEventListener("change", function () { send({ act: "fallback", resource: f.resource, value: select.value }); });
      return el("div", { class: "set-row" }, [el("span", { text: f.resource }), select]);
    }))) : null;
    return el("div", { class: "ov-setting-body" }, [
      // Why some controls are off: where Allow Changes is (in this section), or that the project is never changed.
      s.allow ? el("p", { class: "kit-muted", text: s.allowLine }) : null,
      el("div", { class: "ov-setting-picks" }, blocks), files]);
  }

  /** Languages in background runs (E3): a tick under each language; none ticked means every language. */
  function runTicks(s, ctx) {
    const none = !s.items.some(function (i) { return i.on; });
    return el("div", { class: "ov-setting-body" }, [
      el("div", { class: "ov-setting-ticks" }, s.items.map(function (item) {
        const box = el("input", { type: "checkbox", dataset: { focus: "ov-run-" + item.locale } });
        box.checked = Boolean(item.on);
        box.disabled = Boolean(s.outcome && s.outcome.phase === "saving");
        box.addEventListener("change", function () { ctx.op("projectSetting", { id: s.id, locale: item.locale, on: box.checked }); });
        return el("label", { class: "ov-setting-tick" }, [box, kit.flag(item.locale, { name: item.name }), el("span", { text: item.name })]);
      })),
      // The rule in plain words, so no ticks never reads as no languages.
      none ? el("p", { class: "kit-muted", text: t("overview.settings.all_languages") }) : null]);
  }

  /**
   * The project choices section's content, from state.projectSettings. `only` (optional) names the rows to
   * draw ("regional", "varieties", "variants", "keepKeys", "phrases", "runLocales"): Setup > Languages
   * splits them over two of its parts (UI plan 4.3a); Overview passes nothing and draws them all.
   */
  function projectSettingsContent(ps, ctx, state, only) {
    // A row is drawn when its data is there and, with `only`, when it is named.
    const want = function (name) { return Boolean(ps[name]) && (!only || only.indexOf(name) >= 0); };
    // Fix (UI guide 7.11): the section header turned yellow while the copy was held, but its only fix
    // (Allow Changes) was in the headline, outside this section. The button is now inside it.
    // WS27: the regional row's base, written-in, on switch and Convert also need it, so it is drawn for them too.
    const allow = ps.copyHeld || (ps.regional && ps.regional.allow === "needed") ? allowButton(state, ctx) : null;
    return [
      el("p", { class: "kit-muted", text: ps.about }),
      // Ruling O-S2: while changes are not allowed the tool keeps the choices, and the screen says so.
      ps.copyHeld ? el("p", { class: "ov-setting-note" }, [kit.icon("info"), el("span", { text: t("overview.settings.copy_held") })]) : null,
      allow ? el("div", { class: "kit-actions" }, allow) : null,
      want("regional") ? choiceRow(ps.regional, null, regionalRow(ps.regional, ctx), ctx) : null,
      want("varieties") ? choiceRow(ps.varieties, null, varietyPicks(ps.varieties, ctx), ctx) : null,
      want("variants") ? choiceRow(ps.variants, settingSwitch(ps.variants, ctx), null, ctx) : null,
      want("keepKeys") ? choiceRow(ps.keepKeys, null, wordList(ps.keepKeys, ctx), ctx) : null,
      want("phrases") ? choiceRow(ps.phrases, null, wordList(ps.phrases, ctx), ctx) : null,
      want("runLocales") ? choiceRow(ps.runLocales, null, runTicks(ps.runLocales, ctx), ctx) : null
    ];
  }

  /** The whole result: headline, cards, languages, save bar, chart, notes. Built once, then updated. */
  function makeResult(ctx) {
    const v = {};
    v.headline = makeHeadline(ctx);
    v.general = el("div", { class: "ov-slot" });
    // Where the run bar of the language and file changes (Add Language, Check Every Project) appears.
    v.generalSlot = kit.runSlot("general");
    v.cards = el("div", { class: "ov-cards" });
    // Suggestions are extra steps beside the headline's one, so they start closed.
    v.cardsFold = kit.fold({ id: "fold.overview.suggestions", title: t("overview.section.suggestions"), titleClass: "ov-section-title",
      children: v.cards });
    v.cardParts = {};
    v.sort = kit.chips({ label: t("overview.sort.label"), items: [
      { id: "name", label: t("overview.sort.name") }, { id: "complete", label: t("overview.sort.complete") }],
      selected: "name", onSelect: function (id) {
        // Remembered in the panel (survives hide and show) and in the extension (survives reopening).
        ctx.ui.set(Object.assign({}, ctx.ui.get() || {}, { sort: id }));
        v.sort.update(v.sortItems, id);
        ctx.op("sort", { by: id });
      } });
    v.sortItems = [{ id: "name", label: t("overview.sort.name") }, { id: "complete", label: t("overview.sort.complete") }];
    v.rows = el("ul", { class: "ov-rows", "aria-label": t("overview.section.languages") });
    v.rowParts = {};
    v.save = el("div", { class: "ov-save-slot" });
    v.progressHolder = el("div", { class: "ov-progress" });
    v.progressKey = null;
    v.notes = el("div", { class: "ov-notes-holder" });
    v.dev = el("div", { class: "ov-dev" });
    // One node kept across redraws, where Check Every Project's run bar appears.
    v.devSlot = kit.runSlot("dev");
    // UI plan 4.6: the headline, then the languages as a fixed section of collapsed rows (no fold around
    // them: one level of nesting only, plan 5.3), then the chart, closed, below the list (not beside it),
    // then the suggestions, notes and developer folds, closed. Adding languages, the file choices and the
    // project choices moved to Setup > Languages (UI plan 4.3a). The save bar stays: the notes' Add to
    // Settings still makes a change to save.
    v.languagesCount = kit.count(null);
    v.languages = el("section", { class: "ov-languages", "aria-label": t("overview.section.languages") }, [
      el("div", { class: "ov-languages-head" }, [
        el("h3", { class: "ov-section-title" }, [el("span", { text: t("overview.section.languages") }), v.languagesCount.node]),
        v.sort.node]),
      v.rows]);
    v.progressFold = kit.fold({ id: "fold.overview.progress", title: t("overview.section.progress"), titleClass: "ov-section-title",
      class: "ov-progress-section", children: v.progressHolder });
    v.devFold = kit.fold({ id: "fold.overview.dev", title: t("overview.dev.title"), children: v.dev });
    v.node = el("div", { class: "ov-result-view" }, [
      v.headline.node, v.general, v.save, v.languages, v.progressFold.node, v.cardsFold.node, v.notes, v.devFold.node]);
    return v;
  }

  /** The headers of the result's sections: count and worst status; a question or result opens its own. */
  function updateFolds(v, state) {
    // The list is a fixed section with its count; each row carries its own status (one marker per fact).
    v.languagesCount.set(state.languages.length);
    const target = state.confirm ? String(state.confirmFor || "") : "";
    v.cardsFold.node.hidden = !state.cards.length;
    // Broken texts (repairs) turn the header red; the other suggestions are warnings.
    // Fix (UI guide 7.11): cards that are only facts (translation off, read-only project) are neutral, so
    // they must not turn the header yellow or red; only cards that carry a fix count.
    const live = state.cards.filter(function (c) { return !c.off && !(c.blocked && state.approval === "read_only"); });
    v.cardsFold.update({ count: state.cards.length,
      level: !live.length ? "neutral" : live.some(function (c) { return c.id === "repairs"; }) ? "problem" : "attention" });
    if (target.indexOf("card:") === 0 || state.cards.some(function (c) { return c.result || c.busy; })) { v.cardsFold.reveal(); }
    v.devFold.node.hidden = !state.dev;
  }

  /** Update the result parts from the state. */
  function updateResult(v, state, ctx) {
    v.headline.update(state);
    v.general.replaceChildren();
    kit.append(v.general, [confirmFor(state, "general", ctx), resultLine(state.result, "general", ctx), v.generalSlot]);
    // Cards keyed by id: a card that stays keeps its node; one that no longer applies leaves.
    const seenCards = {};
    state.cards.forEach(function (data) {
      seenCards[data.id] = true;
      const part = v.cardParts[data.id] || (v.cardParts[data.id] = makeCard(data.id, ctx));
      part.update(data, state);
      v.cards.appendChild(part.node);
    });
    Object.keys(v.cardParts).forEach(function (id) {
      if (!seenCards[id]) { v.cardParts[id].node.remove(); delete v.cardParts[id]; }
    });

    v.sort.update(v.sortItems, state.sort);
    // Rows keyed by language; appending in the new order moves them without rebuilding.
    const seenRows = {};
    state.languages.forEach(function (row) {
      seenRows[row.locale] = true;
      const part = v.rowParts[row.locale] || (v.rowParts[row.locale] = makeRow(row.locale, ctx));
      part.update(row, state);
      v.rows.appendChild(part.node);
    });
    Object.keys(v.rowParts).forEach(function (locale) {
      if (!seenRows[locale]) { v.rowParts[locale].menu.destroy(); v.rowParts[locale].node.remove(); delete v.rowParts[locale]; }
    });
    v.save.replaceChildren(saveBar(state, ctx));
    try {
      updateProgress(v, state);
    } catch (err) {
      // A chart that cannot draw must not hide the notes and buttons below it (one part never hides another).
      v.progressKey = null;
      v.progressHolder.replaceChildren(el("p", { class: "kit-muted", text: t("overview.progress.empty") }));
    }
    notesPart(state, v.notes, ctx);
    updateFolds(v, state);
    v.dev.replaceChildren();
    if (state.dev) {
      v.dev.appendChild(kit.button({ label: t("overview.dev.check_all"), icon: "checklist", onClick: function () { ctx.op("checkAll"); } }));
      // The outcome and its fix stay in the section that holds the button, never at the top of the screen.
      kit.append(v.dev, [resultLine(state.devResult, "dev", ctx), v.devSlot]);
      // A section closed while the check ran opens again, so the result is never hidden.
      if (state.devResult) { v.devFold.reveal(); }
    }
  }

  /**
   * The n least complete languages (lowest clean share first; a row with nothing to count last), so the
   * chart starts on the languages that need the work. Ties keep the A to Z order.
   */
  function worstLanguages(rows, n) {
    const share = function (r) { return r.cleanPct === null || r.cleanPct === undefined ? Infinity : Number(r.cleanPct); };
    return (rows || []).slice().sort(function (a, b) { return share(a) - share(b) || String(a.name).localeCompare(String(b.name)); })
      .slice(0, n).map(function (r) { return r.locale; });
  }

  /** The chart: drawn once, redrawn only when the history changed (so the line draws in once per change). */
  function updateProgress(v, state) {
    const history = state.history;
    // The languages drawn first follow the rows too, so a check that changes which are worst redraws it.
    const key = history ? JSON.stringify([history, worstLanguages(state.languages, CHART_WORST)]) : "";
    if (key === v.progressKey) { return; }
    v.progressKey = key;
    const names = {};
    state.languages.forEach(function (row) { names[row.locale] = row.name; });
    if (!root.SaropaProgress) {
      // Without the chart script the section says there is no history to show, never a blank box.
      v.progressHolder.replaceChildren(el("p", { class: "kit-muted", text: t("overview.progress.empty") }));
      return;
    }
    const data = history ? history.progress : { schema: "progress-view.v1", projects: [] };
    // UI plan 4.6: the chart opens on the least complete languages; the reader adds others from its legend.
    const options = { project: history ? history.name : undefined, lineOnly: true, title: false, prefix: "overview.", names: names,
      initial: worstLanguages(state.languages, CHART_WORST) };
    if (v.progress) {
      v.progress.destroy();
    }
    v.progress = root.SaropaProgress.render(v.progressHolder, data, options);
    showProblemsMeasure(v.progressHolder);
  }

  /**
   * Open the chart on "Problems" instead of "Clean share". Why (coordinator review): shares sit near the
   * top of the fixed 0 to 100% axis, so every language drew as one flat line over the others; problem
   * counts use an axis sized to the data and each language's line is apart. The chart has no option for
   * its first measure, so its own Measure pick list is set and told it changed, as a click would.
   */
  function showProblemsMeasure(holder) {
    const pick = holder.querySelectorAll("select")[0];
    // No pick list (no history yet) or no "problems" choice: the chart stays as drawn.
    if (!pick || !Array.prototype.some.call(pick.options || [], function (o) { return o.value === "problems"; })) {
      return;
    }
    pick.value = "problems";
    if (typeof pick.dispatchEvent === "function" && typeof root.Event === "function") {
      pick.dispatchEvent(new root.Event("change"));
    }
  }

  // ---------------------------------------------------------------- not checked yet

  /** One gray, pulsing skeleton bar (the kit's kit-skel look); `cls` sets its size. */
  function skel(cls) {
    return el("span", { class: "kit-skel " + cls });
  }

  /**
   * Skeleton in the page's own shape: the headline block, then the language rows (the chart is a closed
   * part below them, UI plan 4.6, so it has no placeholder).
   * Why not the kit's "rings" skeleton: the page has no rings, so the placeholder did not show what
   * was coming (visual pass 1), and its fill matched the editor background in Dark Modern. Hidden from
   * screen readers; the first-check line above it carries the words.
   */
  function pageSkeleton() {
    const rows = [];
    for (let i = 0; i < 6; i += 1) {
      rows.push(el("div", { class: "ov-skel-row" }, [skel("ov-skel-flag"), skel("ov-skel-name"), skel("ov-skel-bar"), skel("ov-skel-pill")]));
    }
    return el("div", { class: "kit-skeleton ov-skel", "aria-hidden": "true" }, [
      el("div", { class: "ov-skel-block ov-skel-head" }, [skel("ov-skel-title"), skel("ov-skel-line"), skel("ov-skel-button")]),
      el("div", { class: "ov-skel-rows" }, [skel("ov-skel-heading")].concat(rows))]);
  }

  /** The kit's first-check line ("Checking for the first time: ...") over the page-shaped skeleton. */
  function firstCheckPage(ctx) {
    const part = kit.firstCheck("list", ctx.frame() && ctx.frame().rechecking);
    // The kit's own skeleton is removed and the page's shape added after the words, which stay the kit's.
    part.node.querySelectorAll(".kit-skeleton").forEach(function (generic) { generic.remove(); });
    part.node.appendChild(pageSkeleton());
    return part;
  }

  // ---------------------------------------------------------------- the tab

  let holder = null;
  let first = null;
  let result = null;
  let body = null;
  let failedSlot = null;
  let lastView = null;
  let sortSynced = false;

  /** Show one of the full-tab bodies, replacing the result parts. */
  function showBody(node) {
    if (result) {
      result.node.remove();
    }
    // A failure card belongs to the result view; a full-tab card replaces it.
    if (failedSlot) { failedSlot.replaceChildren(); }
    if (body) { body.remove(); }
    body = node;
    holder.appendChild(node);
  }

  /**
   * The parts Setup > Languages draws (UI plan 4.3a, item 6a). Item 10 took the add pick list, the file
   * choice and the project choices off Overview; the builders stay here because that page draws them (and
   * Overview still draws the save bar and the Allow Changes button). Each takes (state, ctx) and sends Overview's ops, which the Languages
   * controller hands to the same actions.
   */
  root.SaropaOverviewParts = { addLanguage: addLanguage, saveBar: saveBar, sourceChoice: sourceChoice,
    unlistedBlock: unlistedBlock, resultLine: resultLine, confirmFor: confirmFor, allowButton: allowButton,
    projectSettingsContent: projectSettingsContent };

  root.SaropaScreen.register("overview", {
    /** Called once: the page-shaped skeleton with "Checking for the first time..." until the first state. */
    mount: function (node, ctx) {
      holder = el("div", { class: "kit-tab ov", role: "region", "aria-label": t("overview.aria") });
      node.appendChild(holder);
      first = firstCheckPage(ctx);
      holder.appendChild(first.node);
    },

    /** A new state: draw the view it names; the result parts are kept between updates. */
    update: function (state, ctx) {
      if (!state) { return; }
      // Another project: unsent list text is dropped and the settings section is rebuilt, so an identical
      // settings view of the next project does not keep the previous project's draft in its box.
      useProject(state);
      // The remembered sort (this panel's memory) is told to the extension once, on the first state.
      const remembered = (ctx.ui.get() || {}).sort;
      if (!sortSynced) {
        sortSynced = true;
        if ((remembered === "name" || remembered === "complete") && remembered !== state.sort) {
          ctx.op("sort", { by: remembered });
        }
      }
      if (state.view === "first_check") {
        if (!first) {
          showBody(el("div"));
          first = firstCheckPage(ctx);
          body.appendChild(first.node);
        }
        lastView = state.view;
        return;
      }
      if (first) {
        first.node.remove();
        first = null;
      }
      if (state.view === "unavailable") {
        showBody(prereqCard(state, ctx));
      } else if (state.view === "no_files") {
        showBody(noFilesCard(state, ctx));
      } else if (state.view === "only_english") {
        showBody(onlyEnglishCard(state, ctx));
      } else {
        // The result, and in the failed view the failure card above the last good result (plan 4A.3).
        if (body) { body.remove(); body = null; }
        if (!failedSlot) {
          failedSlot = el("div", { class: "ov-failed-slot" });
          holder.appendChild(failedSlot);
        }
        failedSlot.replaceChildren();
        if (state.view === "failed") {
          failedSlot.appendChild(kit.failure(Object.assign(kit.causeProps(state.error, ctx,
            { line: state.error && state.error.line ? state.error.line : t("overview.failed.line"), fix: t("overview.failed.fix") }),
          { log: state.error && state.error.log,
            // Fix: the card that failed had no retry of its own. This sends the header's Refresh.
            retry: { label: t("overview.failed.retry"), onClick: function () { ctx.send({ type: "refresh" }); } },
            onOpenLog: state.error && state.error.logRef ? function () { ctx.openRef(state.error.logRef); } : null })));
        }
        const hasData = Boolean(state.totals) && state.languages && (state.languages.length || state.view === "result");
        if (hasData) {
          if (!result) {
            result = makeResult(ctx);
          }
          if (state.view === "failed" && state.checkedAt) {
            // The last good result is marked as such, with its time (style guide 4).
            failedSlot.appendChild(el("p", { class: "kit-last-good-label" }, kit.relTime(state.checkedAt, "kit.state.last_good")));
          }
          holder.appendChild(result.node);
          updateResult(result, state, ctx);
        } else if (result) {
          result.node.remove();
        }
        // A failure with no good result before it: the settings notes the failed run made sit under
        // the failure card, so a file that does not load hides no settings note.
        if (state.view === "failed" && !hasData) {
          // The notes can add a file to the settings, so Save to Project goes with them.
          kit.append(failedSlot, [saveBar(state, ctx), notesBlock(state, ctx)]);
        }
      }
      lastView = state.view;
    },

    /** The frame changed: the first-check words follow the step being read. */
    frame: function (frameState) {
      if (first && lastView !== "result") {
        first.update(frameState && frameState.rechecking);
      }
    },

    /** The tab is going away. */
    destroy: function () {
      if (result && result.progress) { result.progress.destroy(); }
      if (result) {
        Object.keys(result.rowParts).forEach(function (locale) { result.rowParts[locale].menu.destroy(); });
      }
      if (holder) { holder.remove(); }
      holder = first = result = body = failedSlot = null;
      lastView = null;
      sortSynced = false;
    }
  });
})(typeof window !== "undefined" ? window : globalThis);
