/*
 * Overview's parts (UI plan 4.6, work item 10; W9 of the translate-first redesign). Overview is no tab any more: its
 * parts are drawn by the screens they moved to (extension/src/screens/tabs/overview.ts builds their state):
 *   - the language table (Translate home, root.SaropaOverviewParts.languageTable): the change since the last check,
 *     the status filter, the sort, the collapsed language rows (flag, name, completeness bar, one status icon and word, ONE fix button
 *     and a "..." menu) and Progress over time, closed, below the rows;
 *   - the Repairs needed card (Problems, makeCard);
 *   - the settings notes with their fixes (Setup > Languages, notesPart), and the add pick list, the file choices,
 *     the Save to Project bar and the project choices that page already drew.
 *
 * Why the parts are kept and updated rather than rebuilt: a count that rolls, a bar that grows and a row that moves
 * only show change when the node stays (style guide 6.1). A question sits in the part that asked for it.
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
  // Change Languages, always there, is the link to that page. W9: Translate Missing became the row's Translate Only
  // button, and the repair and cleanup items moved to Problems (its Repairs needed card and Remove Bad Translations).
  const MENU_ITEMS = ["review_waiting", "show_problems", "export_open", "export", "change_languages"];
  /** Menu items whose work Finish does (one language: the row's Finish button), so the menu no longer draws them. */
  const MENU_FINISH = ["repair", "retranslate_broken", "cleanup_bad"];
  const MENU_ICONS = { translate_missing: "globe", repair: "wrench", retranslate_broken: "refresh", cleanup_bad: "trash",
    review_waiting: "checklist", show_problems: "warning", export_open: "export", export: "export", change_languages: "go-to-file" };
  // Menu items that open another place and write nothing: a run under way on this screen never holds them.
  const MENU_NAVIGATION = ["review_waiting", "show_problems", "export_open", "change_languages"];
  // The status filter's choices: All, then the two statuses a person works through. Each id but "all" is a
  // rowStatus() value, so a filter shows exactly the rows that carry that status word.
  const FILTERS = ["all", "problem", "untranslated"];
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

  /**
   * One change since the last check as a plain phrase: "2 new problems", "4 missing texts filled".
   * kind is "problems" or "missing"; up (more) and down (fewer) have their own words. Zero is unused
   * (the caller picks the template without that part).
   */
  function changePhrase(kind, n) {
    return tp("overview.change." + kind + (n > 0 ? "_up" : "_down"), Math.abs(n), { count: kit.number(Math.abs(n)) });
  }

  /**
   * A result line (green or red word, text, Open Log, close): the outcome of one action, beside it. `onClose`: for
   * a line whose close is not the tab's "dismiss" op (the Repairs needed card's Run Update result).
   */
  function resultLine(result, target, ctx, onClose) {
    if (!result) { return null; }
    const box = el("div", { class: "ov-result", role: "status" }, [
      kit.status({ level: result.level, compact: true }).node,
      el("span", { class: "ov-result-text", text: result.line }),
      // The button that clears the line's cause (Start Ollama, Open Review) sits on the line itself.
      kit.fixButton(result.action, ctx),
      result.ref ? kit.button({ copyPath: true, label: t("overview.result.open"), kind: "secondary", icon: "go-to-file", busyOnClick: false,
        onClick: function () { ctx.openRef(result.ref); } }) : null,
      // The language file the line is about (a file left with git conflict markers): its own link, beside its fix.
      result.fileRef ? kit.button({ copyPath: true, label: t("overview.result.open_file"), kind: "secondary", icon: "go-to-file", busyOnClick: false,
        onClick: function () { ctx.openRef(result.fileRef); } }) : null,
      kit.iconButton("close", t("overview.result.dismiss"), function () {
        // The line fades at once, so the click is seen before the extension answers.
        box.classList.add("is-leaving");
        if (onClose) { onClose(); return; }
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
    return kit.withWhy(kit.allowButton({ state: state.approval, primary: false, disabled: Boolean(state.busy),
      switch: state.approvalSwitch || null, onSwitch: function (token) { ctx.confirm(token); },
      onAllow: function () { ctx.op("approveProject", null); } }), state.busy);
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
    kit.listen(pick, "change", "overview addLanguage: pick change", function () {
      const text = button.querySelectorAll(".btn-label")[0];
      if (text) { text.textContent = label(); }
    });
    return el("div", { class: "ov-add" }, [pick, button]);
  }

  /**
   * The change since the last check as a list of whole phrases ("German: 2 new problems since 3:05 PM"), worse red
   * and better green, each with an icon and a word too. W9: drawn by the home's language table (it was the headline's).
   */
  function drawChange(list, change) {
    list.replaceChildren();
    (change ? change.items : []).forEach(function (item) {
      // Plain wording (coordinator review): "problems +2, missing -4" read as math. Each change is a
      // whole phrase from the catalog ("2 new problems", "4 missing texts filled"), with plurals.
      const params = { language: item.name, time: kit.relativeTime(change.at),
        problems: changePhrase("problems", item.problems), missing: changePhrase("missing", item.missing) };
      const key = item.problems && item.missing ? "both" : item.problems ? "problems" : "missing";
      const worse = item.problems > 0 || item.missing > 0;
      list.appendChild(el("li", { class: "ov-change-item" }, [
        kit.icon(worse ? "arrow-up" : "arrow-down", { tone: worse ? "bad" : "ok" }),
        el("span", { text: t("overview.change." + key, params) })]));
    });
    list.hidden = !change || !change.items.length;
  }

  /**
   * The Repairs needed card's broken texts by what can fix them, summed over the languages it shows; null while not
   * counted. `missing` names the languages the preview has no count for (a file it could not read).
   */
  function repairCounts(data) {
    if (!data.split) { return null; }
    const sum = { fix: 0, check: 0, retranslate: 0, missing: [] };
    // The tool could not list the texts a retranslation would send: that group has no number at all.
    let uncounted = false;
    data.languages.forEach(function (l) {
      const s = data.split[l.locale];
      if (!s) { sum.missing.push(l.name); return; }
      sum.fix += s.fix;
      sum.check += s.check;
      if (s.retranslate === null) { uncounted = true; } else { sum.retranslate += s.retranslate; }
    });
    // Broken texts but nothing counted among them is not "0 can be fixed": it is not known.
    if (!uncounted) { return sum.fix + sum.check + sum.retranslate ? sum : null; }
    sum.retranslate = null;
    return sum;
  }

  /** One count of the Repairs needed card with the button that clears it, on one line. */
  function splitLine(id, text, button) {
    return el("div", { class: "ov-split-line", dataset: { line: id } }, [el("span", { text: text }), button || null]);
  }

  /**
   * The counts and their buttons: what a rule can fix now, what needs a new translation, and suggestions to read.
   * A card held by the approval (data.blocked) keeps its counts and offers no write button (it has Allow Changes).
   */
  function repairLines(data, state, ctx) {
    const button = function (label, icon, onClick, writes) {
      if (writes && data.blocked) { return null; }
      const node = kit.button({ label: label, icon: icon, busyOnClick: Boolean(writes), onClick: onClick });
      // While any run of this screen is under way a second start would be refused, so it waits.
      if (writes) { node.disabled = Boolean(state.busy || data.busy); }
      // A write that waits on the running job says so beside the button.
      return writes ? kit.withWhy(node, state.busy) : node;
    };
    // Finish does both the safe fixes and the new translations, so the card has one link and no write of its own.
    const finish = function () {
      // A card held by the approval or a read-only project offers no write of any kind: its fix is Allow Changes.
      if (data.blocked) { return null; }
      const only = data.only && (data.languages || [])[0];
      return el("div", { class: "kit-actions" }, kit.finishLink(ctx, data.only, only && only.name));
    };
    const counts = repairCounts(data);
    // Not counted yet: said plainly, with the same link (Finish looks at the files before it writes).
    if (!counts) {
      return [splitLine("unknown", t("overview.split.unknown"), null), finish()];
    }
    const lines = [splitLine("fix", tp("overview.split.fix", counts.fix, { count: kit.number(counts.fix) }), null)];
    // Null is "not counted yet" (the run picks the texts itself); zero needs no line.
    if (counts.retranslate === null) {
      lines.push(splitLine("retranslate", t("overview.split.retranslate_unknown"), null));
    } else if (counts.retranslate) {
      lines.push(splitLine("retranslate", tp("overview.split.retranslate", counts.retranslate, { count: kit.number(counts.retranslate) }), null));
    }
    if (counts.fix || counts.retranslate !== 0) { lines.push(finish()); }
    if (counts.check) {
      lines.push(splitLine("check", tp("overview.split.check", counts.check, { count: kit.number(counts.check) }),
        state.onSuggestions ? button(t("overview.split.check_button"), "eye", state.onSuggestions, false) : null));
    }
    if (counts.missing.length) {
      lines.push(el("p", { class: "kit-muted", text: t("overview.split.uncounted", { languages: counts.missing.join(", ") }) }));
    }
    return lines;
  }

  /**
   * One language of the texts not in the app's files: name, code and count, then Show Texts, which opens that
   * language's first texts in place (each: its ID, the translation, and what the app's file holds). Closed by default,
   * so the card never shows a raw list.
   */
  function appLanguage(l) {
    const texts = el("ul", { class: "ov-app-texts", hidden: true }, l.texts.map(function (x) {
      return el("li", { class: "ov-app-text" }, [
        el("code", { class: "kit-muted", text: x.key }),
        el("span", { text: x.translation }),
        el("span", { class: "kit-muted", text: x.app === null ? t("overview.app.text_missing") : t("overview.app.text_was", { value: x.app }) })]);
    }).concat(l.more ? [el("li", { class: "kit-muted", text: tp("overview.app.more", l.more, { count: kit.number(l.more) }) })] : []));
    const toggle = kit.button({ label: t("overview.app.show"), kind: "link", busyOnClick: false, onClick: function () {
      // Local to the page: opening a list changes nothing in the project and asks the extension for nothing.
      texts.hidden = !texts.hidden;
      toggle.textContent = t(texts.hidden ? "overview.app.show" : "overview.app.hide");
    } });
    return el("li", { class: "ov-app-lang" }, [
      el("div", { class: "ov-app-lang-head" }, [
        el("span", { text: l.name }), el("code", { class: "kit-muted", text: l.locale }),
        el("span", { text: tp("overview.app.count", l.pending, { count: kit.number(l.pending) }) }),
        l.appMissing ? el("span", { class: "kit-muted", text: t("overview.app.no_file") }) : null,
        l.texts.length ? toggle : null]),
      texts]);
  }

  /** The languages part: one closed section with every language that has texts not in the app's files. */
  function appLanguages(texts) {
    const fold = kit.fold({ id: "repairs.app.languages", title: t("overview.app.languages"), count: texts.languages.length,
      class: "ov-app-fold", children: [el("ul", { class: "ov-app-langs" }, texts.languages.map(appLanguage))] });
    return fold.node;
  }

  /**
   * What was not compared because a file could not be read: each with the button that opens that file, or, when the
   * tool could not name one, the way to the settings that list the files.
   */
  function appUnreadable(texts, ctx) {
    return ((texts && texts.unreadable) || []).map(function (u) {
      return el("div", { class: "ov-app-stale ov-app-unreadable" }, [
        el("span", { text: u.file ? t("overview.app.file_unreadable", { name: u.name, file: u.file })
          : t("overview.app.set_unreadable", { name: u.name }) }),
        u.ref ? kit.button({ copyPath: true, label: t("overview.app.open_file"), kind: "secondary", icon: "go-to-file", busyOnClick: false,
          onClick: function () { ctx.openRef(u.ref); } }) : kit.fixButton({ label: t("overview.app.open"), tab: "languages", section: "files" }, ctx)]);
    });
  }

  /**
   * Whether the app's own copy of the translation files holds every translated text, by content: how many do not,
   * where, Run Update (or the place that clears it), and that run's outcome. With no known copy, a repair earns only a
   * neutral line that closes.
   */
  function appLines(app, state, ctx) {
    if (!app) { return []; }
    const close = function () { ctx.op("dismissUpdate"); };
    // Why the files could not be compared is said in the files section of Setup > Languages.
    const languages = function () { return kit.fixButton({ label: t("overview.app.open"), tab: "languages", section: "files" }, ctx); };
    // A step is allowed and added on Setup > After Translating.
    const steps = function () { return kit.fixButton({ label: t("finish.auto.open_steps"), tab: "after" }, ctx); };
    const u = app.update;
    const out = [];
    // The count and the folders, said once on the warning line.
    const behind = function (texts) {
      return tp("overview.app.behind", texts.pending, { count: kit.number(texts.pending), folder: texts.folders.join(", ") });
    };
    if (u && u.state === "needed") {
      let run = null;
      if (u.allowed) {
        // A step that can be undone runs on its one click (the token, a person's click only); others ask first.
        run = kit.button({ label: t("overview.app.run"), icon: "run", title: t("overview.app.runs", { step: u.step }), onClick: function (event) {
          if (u.token) { kit.tokenClick(event, u.token, ctx.confirm); } else { ctx.op("runUpdate"); }
        } });
        run.disabled = Boolean(state.busy);
        // The reason it waits sits beside it (the wrapper replaces the bare button in the row).
        run = kit.withWhy(run, state.busy);
      }
      out.push(el("div", { class: "ov-app-stale" }, [
        el("strong", { text: t("overview.app.stale") }),
        el("span", { text: behind(u.texts) }),
        // A step not allowed on this PC yet cannot run from here: the line says so and the button goes where it is allowed.
        u.allowed ? null : el("span", { text: t("overview.app.allow", { step: u.step }) }),
        u.allowed ? run : steps()]));
      out.push(appLanguages(u.texts));
    } else if (u && u.state === "no_step") {
      // Texts differ and nothing updates the app: the fix is adding the project's step on Setup > After Translating.
      out.push(el("div", { class: "ov-app-stale" }, [
        el("strong", { text: t("overview.app.stale") }),
        el("span", { text: behind(u.texts) }),
        el("span", { text: t("overview.app.add_step") }),
        steps()]));
      out.push(appLanguages(u.texts));
    } else if (u && u.state === "no_copy") {
      out.push(el("div", { class: "ov-app-note" }, [el("span", { class: "kit-muted", text: t("overview.app.no_copy") }), languages(),
        kit.iconButton("close", t("overview.result.dismiss"), close)]));
    } else if (u && u.state !== "unreadable") {
      // Not read yet, or not readable: neutral, with the count when the comparison is known but the step list is not.
      out.push(el("div", { class: "ov-app-note" }, [
        u.texts ? el("span", { text: behind(u.texts) }) : null,
        el("span", { class: "kit-muted", text: t(u.failed ? "overview.app.unreadable" : "overview.app.reading") }),
        u.failed ? languages() : null]));
    }
    // Under whatever the count says: those files are missing from it.
    out.push.apply(out, appUnreadable(u && u.texts, ctx));
    if (app.result) {
      out.push(resultLine({ level: app.result.level, line: app.result.line, ref: app.result.logRef }, "appUpdate", ctx, close));
    }
    return out;
  }

  /** One suggestion card: title, why, the languages and counts, its button, then progress or result. */
  function makeCard(id, ctx) {
    const c = { id: id };
    c.list = el("ul", { class: "ov-card-langs" });
    c.more = el("p", { class: "kit-muted", text: t("overview.card.more") });
    c.off = el("p", { class: "kit-muted" });
    // Said when the project is read-only: the card's write cannot run and nothing here can change that.
    c.readOnly = el("p", { class: "kit-muted", text: t("overview.card.read_only") });
    c.actions = el("div", { class: "kit-actions" });
    // The Repairs needed card's counts with their buttons, and its lines about the app's own files.
    c.split = el("div", { class: "ov-split" });
    c.app = el("div", { class: "ov-app" });
    c.slot = el("div", { class: "ov-slot" });
    // Where this card's run bar (progress, failure) appears, under its button.
    c.runSlot = kit.runSlot("card:" + id);
    c.status = kit.status({});
    c.title = el("span", { text: t("overview.card." + id + ".title") });
    c.node = el("article", { class: "kit-card ov-card", dataset: { card: id } }, [
      el("h3", { class: "kit-headline-title" }, [c.status.node, c.title]),
      // The repairs card's own lines say what it does, so it has no sentence of its own above them.
      id === "repairs" ? null : el("p", { class: "ov-card-detail", text: t("overview.card." + id + ".detail") }),
      c.list, c.more, c.split, c.off, c.readOnly, c.actions, c.app, c.slot]);
    c.key = null;
    /** Redraw from the card's state. */
    c.update = function (data, state) {
      // Cleanup is something to tidy; repairs are broken texts; finishing is a few missing ones.
      // Fix (UI guide 7.11): a card whose button cannot be offered and cannot be cleared here (translation
      // runs off in this build, or a read-only project) is a plain fact, not a warning, so it is neutral.
      // A card held back only by Allow Changes keeps its level because the Allow button is drawn inside it.
      const readOnly = Boolean(data.blocked) && state.approval === "read_only";
      const app = id === "repairs" ? state.app || null : null;
      const counts = id === "repairs" ? repairCounts(data) : null;
      // The last repair fixed everything: the card stays only for its result and the app's files.
      const done = id === "repairs" && !data.total;
      // Translation runs off holds the repairs card only when nothing in it can be fixed or read without a model.
      const held = data.off && !(id === "repairs" && (!counts || counts.fix || counts.check));
      const stale = Boolean(app && app.update && (app.update.state === "needed" || app.update.state === "unreadable"));
      const level = done ? (stale ? "attention" : "neutral")
        : held || readOnly ? "neutral" : id === "repairs" ? "problem" : "attention";
      // `unchecked`: no finished check says nothing is broken, so the title claims neither a repair need nor its end.
      if (id === "repairs") {
        c.title.textContent = t(!done ? "overview.card.repairs.title"
          : data.unchecked ? "overview.card.repairs.unchecked_title" : "overview.card.repairs.done_title");
      }
      // A neutral mark with no word of its own reads "Not tested", which is untrue of a card held back or done.
      c.status.update({ level: level, compact: true, word: level === "neutral" ? t("overview.card.info_word") : undefined });
      c.readOnly.hidden = !readOnly;
      // One signal per status: the icon in the title; no colored border on top of it.
      c.list.replaceChildren.apply(c.list, data.languages.map(function (l) {
        // The count names its unit: "German: 12" alone did not say 12 of what.
        return el("li", { class: "ov-card-lang" }, [kit.flag(l.locale, { name: l.name }), el("span", { text: tp("overview.card.language",
          l.count, { language: l.name, count: kit.number(l.count) }) })]);
      }));
      c.list.hidden = !data.languages.length;
      c.more.hidden = !data.more;
      c.off.hidden = !data.off;
      c.off.textContent = data.off ? t("overview.off." + data.off) : "";
      // Activity plan surface 10: no spinner of its own while the card's run goes; the run's one line in this card's
      // slot says it runs, with Show in Activity.
      c.node.setAttribute("aria-busy", String(Boolean(data.busy)));
      // The approval is part of the key: the Allow button inside a held card must follow the approval.
      // `only` (W10, Problems with one language chosen) is in the key too, so the button never acts on a language
      // the card no longer shows.
      const key = [data.total, data.only || "", data.busy, Boolean(data.off), state.busy, Boolean(data.blocked), state.approval,
        // The one-click token and its busy flag too, so the button never sends an outdated token.
        JSON.stringify(state.approvalSwitch || null),
        // The counts, the app-files lines and whether a result line already offers this run's log.
        JSON.stringify([data.split || null, data.languages, app, Boolean(data.result && data.result.ref)])].join(":");
      if (key !== c.key) {
        c.key = key;
        const buttons = [];
        if (id === "repairs") {
          c.split.replaceChildren.apply(c.split, done ? [] : repairLines(Object.assign({ id: id }, data), state, ctx).filter(Boolean));
          c.app.replaceChildren.apply(c.app, appLines(app, state, ctx));
          // The newest repair log, also after a restart; hidden while a result line offers this run's own log.
          if (!(data.result && data.result.ref)) {
            buttons.push(kit.button({ copyPath: true, label: t("overview.card.repairs.last_log"), kind: "secondary", icon: "output", busyOnClick: false,
              onClick: function () { ctx.command("saropaTranslate.openLastRepairLog"); } }));
          }
        } else {
          const button = kit.button({ label: tp("overview.card." + id + ".action", data.total), icon: id === "cleanup" ? "trash" : "globe",
            // A card narrowed to one language (W10) names it, so the extension acts on that language alone.
            onClick: function () { ctx.op("card", data.only ? { id: id, locale: data.only } : { id: id }); } });
          // While any run of this screen is under way a second start would be refused, so it waits.
          button.disabled = Boolean(data.off) || Boolean(state.busy || data.busy);
          // Waiting on the running job (not the card's own "off" reason, which has its own line): say why beside it.
          buttons.push(data.off ? button : kit.withWhy(button, state.busy));
        }
        // A write the tool would refuse is not offered; the card keeps its languages and counts.
        if (data.blocked) {
          // Fix (UI guide 7.11): the card kept its yellow or red status but lost its button, so nothing
          // in it cleared the state. The card now carries Allow Changes (null for a read-only project,
          // where the card is neutral and says why).
          const allow = allowButton(state, ctx);
          c.actions.replaceChildren.apply(c.actions, allow ? [allow] : []);
        } else {
          c.actions.replaceChildren.apply(c.actions, buttons);
        }
      }
      // Fix (owner report): the card's own button stayed beside its open confirmation bar, so the same
      // action showed twice. While this card's question is open, the bar's button is the only one.
      c.actions.hidden = Boolean(state.confirm) && state.confirmFor === "card:" + id;
      c.split.hidden = c.actions.hidden;
      c.app.hidden = c.actions.hidden;
      c.slot.replaceChildren();
      // The persistent run slot is re-appended, so a run bar inside it survives the redraw of the line. On a screen
      // that places its question by anchor itself (state.placed, W9: Problems) the question is not drawn twice.
      kit.append(c.slot, [state.placed ? null : confirmFor(state, "card:" + id, ctx), resultLine(data.result, "card:" + id, ctx), c.runSlot]);
      // Several waiting buttons in this card shared one reason line each; keep one, point the rest at it.
      kit.settleWhy(c.node);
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
   * Which status a language row shows, as the id of its word. One function decides both the word and the
   * status filter, so the filter's counts always agree with what the rows say.
   */
  function rowStatus(row, state) {
    // A rule-made language with nothing wrong: what the rules still owe is its whole status.
    if (row.madeBy === "rules" && row.broken === 0 && row.warnings === 0 && row.listed !== "disk_only") {
      if (!row.rulesPending) { return "current"; }
      if (row.running) { return "updating"; }
      if (state && state.approval === "needed") { return "needs_allow"; }
      return state && state.approval === "read_only" ? "neutral" : "waiting";
    }
    // A read-only project's rows are neutral (nothing can be pressed to fix them) but still say what is wrong;
    // the neutral word alone ("Not translated") would be false for a row with wrong or doubtful texts.
    if (row.level === "neutral" && row.broken > 0) { return "problem"; }
    if (row.level === "neutral" && row.warnings > 0) { return "review"; }
    if (row.level !== "attention") { return row.level; }
    if (row.listed === "disk_only") { return "unlisted"; }
    if (row.warnings > 0) { return "review"; }
    return row.missing > 0 ? "untranslated" : "attention";
  }

  /**
   * The status word of a language row. It names the next act, not the damage: the lines under the row
   * say what is wrong and how many, so the word never repeats them ("Broken texts" said nothing).
   */
  function rowWord(row, state) {
    return t("overview.row.word." + rowStatus(row, state));
  }

  /**
   * The causes of one severity as plain text links, "Placeholder changed: 210" (UI plan 4.6: not bordered
   * buttons, so the row's one fix button stands out): each opens Problems on this language and cause,
   * which lists the texts. The names are the Problems tab's own group titles.
   */
  function causeButtons(row, severity, ctx) {
    return (row.reasons || []).filter(function (c) { return c.severity === severity; }).map(function (c) {
      // Fix (style guide 5.2 rule 4): the causes of one line sat side by side as text links that read as one phrase
      // ("Placeholder changed: 2 Damaged text: 2"). Each is a quiet row button now (the .ov-row rule in buttons.css) with the
      // arrow-right that says it opens Problems; nothing runs from the click.
      return kit.button({ busyOnClick: false, icon: "arrow-right",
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

  /**
   * W9: the home's Translate Only {language} (UX redesign 7.2): starts a run of that language alone. With a one-click
   * token the click starts it (sent as a confirm, only from a person's click); without one the op asks inline first.
   * Null where the home offers none (not that home, or the language cannot start alone now).
   */
  function onlyButton(row, state, ctx) {
    const only = state.only && state.only[row.locale];
    if (!only) { return null; }
    // Owner report: "Translate Only German" was too long for a table column and the row already names the
    // language, so the label is "Translate"; the tooltip and accessible name keep "Translate Only German",
    // so hover and a screen reader still say which language it runs.
    const named = t("overview.row.translate_only", { language: row.name });
    const button = kit.button({ label: t("overview.row.translate_only_short"), title: named, ariaLabel: named, icon: "globe",
      onClick: function (event) {
        if (only.token) { kit.tokenClick(event, only.token, ctx.confirm); } else { ctx.op("translateOnly", { locale: row.locale }); }
      } });
    // The click's run is starting: a second click cannot start it again.
    if (only.busy) { button.disabled = true; }
    return button;
  }

  /** True when translation runs cannot fill this row's untranslated texts (off in this build). */
  function translationOff(row, state) {
    return state.translation === false || Boolean(row.off.translate_missing);
  }

  /** True when the row offers Translate {n} Texts: untranslated texts and translation runs on. */
  function translateOffered(row, state) {
    return row.missing > 0 && row.menu.indexOf("translate_missing") >= 0 && !translationOff(row, state);
  }

  /**
   * The row's Translate {n}: opens Translate with only this language as the run's scope (plan 4.6). Shortened
   * from "Translate {n} Texts" with the other row links (owner report); the tooltip and accessible name
   * keep the count, the unit and the language.
   */
  function translateButton(row, ctx) {
    const named = tp("overview.row.translate_aria", row.missing, { count: kit.number(row.missing), language: row.name });
    return kit.button({ label: tp("overview.row.translate_short", row.missing, { count: kit.number(row.missing) }), icon: "globe",
      title: named, ariaLabel: named,
      onClick: function () { ctx.op("translateLanguage", { locale: row.locale }); } });
  }

  /** True when the row's status word is "Not in project": rowWord ranks it above doubtful and untranslated texts. */
  function saysUnlisted(row) {
    return row.level === "attention" && row.listed === "disk_only";
  }

  /**
   * True when Check {n} is on the closed row (the opened line then does not repeat it): doubtful texts and no
   * wrong ones, whether or not there are texts to translate too. With wrong texts the closed row has Fix {n}
   * instead, and a "Not in project" row has Change Languages, so Check {n} stays in the opened line.
   */
  function fixIsDoubtful(row) {
    return row.broken === 0 && row.warnings > 0 && !saysUnlisted(row);
  }

  /**
   * Check {n}: opens Problems on this language's warnings. "Review" belongs to the Review tab. Shortened from
   * "Show {n} Doubtful Texts" with the other row links (owner report); the row's status word ("May be wrong")
   * says what is checked, and the tooltip and accessible name keep the whole act with the language.
   */
  function doubtfulButton(row, ctx) {
    const named = tp("overview.row.doubtful_aria", row.warnings, { count: kit.number(row.warnings), language: row.name });
    return kit.button({ label: tp("overview.row.doubtful_short", row.warnings, { count: kit.number(row.warnings) }), icon: "checklist",
      title: named, ariaLabel: named, busyOnClick: false,
      onClick: function () { ctx.op("showProblems", { locale: row.locale, severity: "warning" }); } });
  }

  /**
   * The closed row's buttons (plan 4.6, 5.3: a warning and its fix sit on the closed row). The first one clears
   * what the status word says; the translate button follows it when there are texts to translate too:
   *   - wrong translations ("Needs repair"): Fix {n}, which opens them on Problems (W9, UX redesign 7.2: the
   *     repairs moved there), then Translate where the home offers it for this language alone;
   *   - a language only on disk ("Not in project"): Change Languages, which opens Setup > Languages where it
   *     is added, then the translate button; doubtful texts keep Check {n} in the opened lines;
   *   - doubtful texts and no wrong ones ("May be wrong"): Check {n}, which opens them on Problems, then
   *     Translate (the home's, for this language alone) or Translate {n} when translation is offered;
   *   - only texts to translate ("Needs translation"): Translate or Translate {n}.
   * A neutral disk-only row with nothing else to press also gets Change Languages.
   * Returns one button, a list of two, or null when the row has nothing to press.
   */
  function rowFix(row, state, ctx) {
    const only = onlyButton(row, state, ctx);
    // Translate Only {language} where the home offers it, else Translate {n} where the row can be translated.
    const translate = only || (translateOffered(row, state) ? translateButton(row, ctx) : null);
    if (row.broken > 0) {
      // Finish for this language is the row's fix; a read-only row says why instead. The texts themselves open from
      // the row's lines.
      const fix = state.approval === "read_only" ? null : kit.finishLink(ctx, row.locale, row.name);
      // Owner report (contacts: "i can't individually translate!"): a row with wrong translations showed only Fix in
      // Problems, so its untranslated texts had no translate action on the closed row. Translate Only {language}
      // stands beside it; the opened row then does not repeat it (rowLines).
      return only ? [fix, only].filter(Boolean) : fix;
    }
    const changeLanguages = function () {
      return kit.button({ label: t("overview.row.change_languages"), icon: "go-to-file", busyOnClick: false,
        onClick: function () { ctx.op("openLanguages"); } });
    };
    // Fix (review): a "Not in project" row with doubtful or untranslated texts showed Check or Translate and no
    // Change Languages, so nothing on the closed row cleared its status word.
    if (saysUnlisted(row)) { return translate ? [changeLanguages(), translate] : changeLanguages(); }
    // Fix (UI guide 7.11): a "May be wrong" row with untranslated texts offered only Translate, which does not
    // clear its warning. Check {n} comes first, as the status word's fix; Translate stays beside it.
    if (fixIsDoubtful(row)) {
      const check = doubtfulButton(row, ctx);
      return translate ? [check, translate] : check;
    }
    if (translate) { return translate; }
    // A neutral disk-only row (nothing to translate or check) still offers the way to add the language.
    if (row.listed === "disk_only") { return changeLanguages(); }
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
        causeButtons(row, "warning", ctx), fixIsDoubtful(row) ? null : doubtfulButton(row, ctx)));
    }
    const off = translationOff(row, state);
    if (row.missing > 0) {
      // With translation runs off, untranslated texts have no write that could fill them: the line says so.
      // With wrong translations too, the closed row's fix is Repair, so Translate sits in this line.
      // W9: with broken texts the closed row's fix is Fix in Problems, so Translate Only sits in this line.
      // Translate Only {language} sits on the closed row now, also beside Fix in Problems (rowFix), so it is not drawn
      // a second time here; Overview's own Translate {n} Texts (no Translate Only there) stays in this line.
      const action = off ? el("span", { class: "kit-muted", text: t("overview.off.translation_off") })
        : row.broken > 0 && !onlyButton(row, state, ctx) && translateOffered(row, state) ? translateButton(row, ctx) : null;
      lines.push(countLine("missing", tp("overview.row.missing", row.missing, { count: kit.number(row.missing) }),
        [show("missing", t("overview.row.show_texts"), "checklist")], action));
    }
    const note = function (text) { lines.push(el("li", { class: "ov-row-line kit-muted", text: text })); };
    // Part of the lines above, not more texts: why Translate's number can be smaller than what is left.
    if (row.byHand > 0) {
      lines.push(countLine("by_hand", tp("overview.row.by_hand", row.byHand, { count: kit.number(row.byHand) }), [
        kit.button({ label: t("overview.row.show_texts"), icon: "checklist", busyOnClick: false,
          onClick: function () { ctx.op("showProblems", { locale: row.locale, next: "by_hand" }); } })], null));
    }
    if (overlaps) { note(t("overview.row.overlap")); }
    // Only Repair writes from a row now; untranslated texts are handed over to Translate.
    if (row.running) {
      // The counts come from the last check, so they are named as such while the run changes the files.
      note(t("overview.row.running"));
    } else if (row.broken > 0 && state.busy && !state.only) {
      note(t("overview.row.waiting"));
    } else if (row.broken > 0 && !held && state.outdated && !state.only) {
      // Why Repair is off, and where its fix is (the header's Reload Window). W9: the home has no Repair (state.only
      // marks the home's table), so neither line is said there.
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
    // W9: what the next run would translate in this language ("134 to translate"), from the home's run plan.
    r.plan = el("span", { class: "ov-row-plan kit-muted", hidden: true });
    r.status = kit.status({});
    r.slot = el("div", { class: "ov-slot" });
    // Where this language's run bar (progress, failure) appears, under its row.
    r.runSlot = kit.runSlot("lang:" + locale);
    // Change Languages opens Setup > Languages; every other item is this row's own action.
    r.menu = kit.menu({ label: "", items: [], onSelect: function (item) {
      if (item === "change_languages") { ctx.op("openLanguages"); } else { ctx.op("menu", { locale: locale, item: item }); }
    } });
    r.fix = el("span", { class: "ov-row-fix" });
    // Density (owner ruling): the "..." menu moved from the closed row's line into the opened part, so a closed row
    // shows its name and its one fix only. The menu is unchanged, and a right-click on the row still opens it.
    r.sub = el("div", { class: "ov-row-sub" }, [r.counts, r.note, r.menu.button]);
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
    kit.listen(r.toggle, "click", "overview makeRow: r.toggle click", function () {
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
        el("span", { class: "ov-row-progress" }, [r.meter.node, r.pct]), r.plan,
        r.status.node, r.fix]),
      r.readOnly,
      r.sub,
      r.slot]);
    // The header's Expand All (kit.closedSections) opens a row like a click on its toggle.
    // A row the status filter hides does not count as closed: Expand All must not offer or open what is not shown.
    r.node.saropaSection = { head: r.toggle,
      closed: function () { return !r.node.hidden && r.toggle.getAttribute("aria-expanded") !== "true"; },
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
      const countsKey = JSON.stringify([row.broken, row.warnings, row.missing, row.byHand, row.reasons, row.running, row.menu, row.off,
        row.listed, row.name, state.busy, state.approval, state.approvalSwitch || null, state.outdated || null, state.translation,
        Boolean(state.confirm) && state.confirmFor === "lang:" + row.locale, (state.only || {})[row.locale] || null]);
      if (countsKey !== r.countsKey) {
        r.countsKey = countsKey;
        // Only non-zero counts make a line; a complete row says nothing more (the percent and badge do).
        const lines = rowLines(row, state, ctx);
        r.counts.replaceChildren.apply(r.counts, lines);
        r.counts.hidden = !lines.length;
        // The closed row's one fix follows the same inputs, so it is rebuilt with the lines (focus stays otherwise).
        const fix = rowFix(row, state, ctx);
        // rowFix may give two buttons (Fix {n} or Check {n}, then Translate) for a row with both.
        r.fix.replaceChildren.apply(r.fix, !fix ? [] : Array.isArray(fix) ? fix : [fix]);
      }
      // W9: the home's run plan: the texts the next run would translate here (new and changed ones).
      const plan = state.plan && state.plan[row.locale];
      const planned = plan ? Number(plan.texts) || 0 : 0;
      // The language's own model is named after the count only when the languages use different ones (translate.js).
      // Fix: the row showed the run's number, which leaves out texts no run takes and adds ones whose English changed,
      // so the rows never added up to the project's total. It shows what is left; the opened row has the parts.
      const left = row.left === undefined ? row.broken + row.missing + (row.rulesPending || 0) : row.left;
      const words = left ? tp("overview.row.left", left, { count: kit.number(left) }) : "";
      // Owner rule: a number on a summary opens exactly what it counts. The next: "left" list is the same texts; a row
      // with regional English alone has none there, so its number opens the regional card. Kept while it says the same.
      const counted = JSON.stringify([words, planned && plan.modelLabel, row.locale, row.broken + row.missing > 0]);
      if (r.planKey !== counted) {
        r.planKey = counted;
        r.plan.replaceChildren.apply(r.plan, !left ? [] : [kit.button({ label: words, kind: "link", icon: "arrow-right", busyOnClick: false,
          ariaLabel: t("overview.row.left_show", { left: words, language: row.name }),
          onClick: function () {
            if (row.broken + row.missing > 0) { ctx.op("showProblems", { locale: row.locale, next: "left" }); }
            else { ctx.command("saropaTranslate.openScreen", ["translate", { section: "regional" }]); }
          } }), planned && plan.modelLabel ? el("span", { text: " · " + plan.modelLabel }) : null].filter(Boolean));
      }
      // The count sits in a fixed column that never wraps (overview.css), so a long model name is cut with an
      // ellipsis; the tooltip carries the whole text so nothing is lost.
      r.plan.setAttribute("title", r.plan.textContent);
      // A variant says who fills it, in the column a model run would name its texts.
      if (row.madeBy) {
        r.planKey = null;
        r.plan.textContent = [r.plan.textContent, row.madeBy === "rules" ? t("overview.row.by_rules") : t("overview.row.by_model")].filter(Boolean).join(" · ");
        r.plan.setAttribute("title", r.plan.textContent);
      }
      r.plan.hidden = !r.plan.textContent;
      r.note.textContent = row.listed === "both" ? "" : t("overview.row." + row.listed);
      r.note.hidden = row.listed === "both";
      // Fix: a read-only row stayed red with nothing to press, and its one way out was hidden in the closed row.
      r.readOnly.hidden = !(state.approval === "read_only" && row.broken + row.warnings + row.missing > 0);
      r.status.update({ level: row.level, word: rowWord(row, state) });
      // One signal per status: the badge above; no colored border around the row.
      // Activity plan surface 10: no row spinner; aria-busy says it, and the run's line sits in the row's slot.
      r.node.setAttribute("aria-busy", String(Boolean(row.busy)));
      r.node.setAttribute("aria-label", row.name + ", " + r.pct.textContent + ", " + rowWord(row, state));
      // The toggle names the row it opens, for a screen reader that lands on it alone.
      r.toggle.setAttribute("aria-label", t("overview.row.toggle", { language: row.name }));
      // The menu is rebuilt only when what applies changed, so an open menu is not closed for nothing.
      // The name is part of the key: the items say it, and a settings change can alter it.
      const items = JSON.stringify([row.name, row.menu, row.off, state.busy, state.outdated || null]);
      if (items !== r.items) {
        r.items = items;
        r.menu.button.setAttribute("aria-label", t("overview.row.menu", { language: row.name }));
        r.menu.button.setAttribute("title", t("overview.row.menu", { language: row.name }));
        r.menu.update(MENU_ITEMS.map(function (id) {
          // Change Languages applies to every row; the rest only where the controller says so.
          // Each label names its object, the row's language: "Export Report" alone did not say of what.
          return { id: id, label: t("overview.menu." + id, { language: row.name }), icon: MENU_ICONS[id], hidden:
            // Repair, Retranslate and Remove Bad Translations of a language are Finish's work: the row's own button.
            (MENU_FINISH.indexOf(id) >= 0 || (id !== "change_languages" && row.menu.indexOf(id) < 0)),
            // A run under way on this screen would refuse a second one; the item waits instead. Write Safe
            // Fixes runs repair --apply, which an outdated window may not (item 28).
            disabled: (Boolean(state.busy) && MENU_NAVIGATION.indexOf(id) < 0) || (id === "repair" && Boolean(state.outdated)) };
        }));
      }
      r.slot.replaceChildren();
      const only = state.only && state.only[row.locale];
      // The persistent run slot is re-appended, so a run bar inside it survives the redraw of the line. On the home
      // (state.placed) the screen's own placer puts the question into that slot, so it is not drawn twice; the shared
      // line of an out-of-date Translate Only click sits here too, beside its button.
      kit.append(r.slot, [state.placed ? null : confirmFor(state, "lang:" + row.locale, ctx),
        only && only.note ? el("p", { class: "kit-muted", role: "status", text: only.note }) : null,
        resultLine(row.result, "lang:" + row.locale, ctx), r.runSlot]);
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
    // Fix (owner report): the bar only counted changes, so a change nobody made could not be told from a real
    // one. Each change is said in plain words: languages by name ("Arabic will be added."), other settings by
    // the part that changes. An older state without items keeps the count alone.
    const changeLines = [];
    (save.items || []).forEach(function (item) {
      if (item.field === "locales") {
        if (item.added.length) { changeLines.push(t("overview.save.added", { names: item.added.join(", ") })); }
        if (item.removed.length) { changeLines.push(t("overview.save.removed", { names: item.removed.join(", ") })); }
        return;
      }
      const known = ["source", "register", "language_names", "dnt_terms", "after_run", "context", "file"];
      changeLines.push(t("overview.save.field." + (known.indexOf(item.field) >= 0 ? item.field : "other")));
    });
    return kit.statusFrame(el("div", { class: "ov-save", role: "region", "aria-label": t("overview.save.button") }, [
      el("p", { class: "ov-save-text" }, [kit.icon("save"), el("span", { text: tp("overview.save.text", save.changes) })]),
      changeLines.length ? el("ul", { class: "ov-save-changes" }, changeLines.map(function (line) { return el("li", { text: line }); })) : null,
      save.refused && save.refused.length ? el("p", { class: "kit-muted", text: t("overview.save.refused", { reason: save.refused[0] }) }) : null,
      blocked || asking ? null
        : el("div", { class: "kit-actions" }, kit.button({ label: t("overview.save.button"), icon: "save", onClick: function () { ctx.op("save"); } })),
      allow ? el("div", { class: "kit-actions" }, allow) : null,
      readOnly ? el("p", { class: "kit-muted", text: t("overview.save.read_only") }) : null,
      confirmFor(state, "save", ctx),
      // Why a save did not start or failed, and how an Undo ended (plan 9.8). Fix: a failed save left the bar with
      // unsaved changes and its error line was not drawn, so the click seemed to do nothing.
      resultLine(state.saveResult, "save", ctx),
      // Progress or failure of Save to Project appears under its button.
      kit.runSlot("save")
    ]), readOnly ? "neutral" : "attention");
  }

  /** True when every candidate is a VS Code extension's English file, so the card can say so plainly. */
  function extensionEnglish(candidates) {
    // Decided by the file names VS Code fixes; a Flutter or web set among them keeps the generic words.
    return candidates.every(function (c) { return /(^|\/)(bundle\.l10n|package\.nls)\.json$/.test(c.file); });
  }

  /**
   * True when there is more than one English file and the project settings name none of them: the only case
   * that is a warning (guide 7.11). A named file is a settled choice, so it is neutral information.
   */
  function sourceUnnamed(state) {
    const candidates = (state.config && state.config.candidates) || [];
    return candidates.length > 1 && !candidates.some(function (c) { return c.likely && c.reason === "settings"; });
  }

  /** One candidate file: its path, why it is in use, and Use This File where that click changes something. */
  function sourceRow(c, offer, ctx) {
    return el("li", { class: "ov-source-item" }, [el("code", { class: "kit-path", text: c.file }),
      // Fix: "In use" was a pill (style guide 5.4 allows none); it is muted text. The row states why, never guesses.
      c.likely ? el("span", { class: "kit-muted", text: t(c.reason === "settings" ? "overview.source.in_use_settings"
        : c.reason === "languages" ? "overview.source.in_use_languages" : "overview.source.in_use") }) : null,
      offer ? kit.button({ label: t("overview.source.use"), onClick: function () { ctx.op("useSource", { file: c.file }); } }) : null]);
  }

  /**
   * More than one English file found. Named by the settings: the file in use, with the others behind an expander
   * (nothing hidden, no warning). Named by nothing: a warning listing every file, each with Use This File.
   */
  function sourceChoice(state, ctx) {
    const candidates = (state.config && state.config.candidates) || [];
    if (candidates.length < 2) { return null; }
    const vscode = extensionEnglish(candidates);
    const unnamed = sourceUnnamed(state);
    const list = function (items, offer) {
      return el("ul", { class: "ov-source-list" }, items.map(function (c) { return sourceRow(c, offer(c), ctx); }));
    };
    // Its own title, so these files are never read as part of the Flutter rows that may follow.
    const title = el("h3", { class: "lang-sub" }, [
      unnamed ? kit.status({ level: "attention", compact: true }).node : null,
      el("span", { text: t(unnamed ? (vscode ? "overview.source.title_vscode" : "overview.source.title")
        : (vscode ? "overview.source.named_vscode" : "overview.source.named")) })]);
    if (unnamed) {
      // Every row has the button, the one in use too: it is the only way to settle on that file and end the warning.
      return kit.statusFrame(el("div", { class: "kit-card ov-source" }, [title,
        el("p", { class: "kit-muted", text: t("overview.source.choose") }),
        list(candidates, function () { return true; })]), "attention");
    }
    const inUse = candidates.filter(function (c) { return c.likely; });
    const others = candidates.filter(function (c) { return !c.likely; });
    // The switch stays one click away; the pill counts the files inside (guide 7.17).
    const more = kit.fold({ id: "languages.source", title: t("overview.source.switch"), count: others.length,
      countLabel: tp("overview.source.others", others.length, { count: kit.number(others.length) }),
      children: [list(others, function () { return true; })] });
    return el("div", { class: "kit-card ov-source" }, [title, list(inUse, function () { return false; }), more.node]);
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
   * The settings notes as cards, one per kind. No fold of its own: Setup > Languages puts them in its Fixes Needed
   * section, whose header carries the count, the status and the fix. Returns null when the notes are hidden.
   */
  function notesBlock(state, ctx) {
    const notes = state.notes;
    if (!notes) {
      // The tool's own folder has no settings check: say so in the card's place instead of letting it
      // vanish unexplained (null notes also mean "hidden by the gear option", which stays silent).
      return state.hubRepo ? hubRepoNotice(ctx) : null;
    }
    const groups = noteGroups(notes);
    // The card of the left-out files is gone once its last file is added; its outcome then shows under the
    // list, so an Add to Settings click never ends with nothing on screen.
    const orphaned = !groups.some(function (g) { return g.key === MANIFEST_NOT_LISTED; });
    // The same for the literal-text card: a written fix removes its note, and its outcome must stay.
    const written = !groups.some(function (g) { return g.key === MANIFEST_LITERAL; }) && state.manifestText
      ? state.manifestText.result : null;
    return el("div", { class: "ov-notes" }, [
      groups.length ? el("ul", { class: "ov-notes-list" }, groups.map(function (g) { return noteGroupCard(g, ctx, state); }))
        : el("p", { class: "kit-muted", text: t("overview.notes.none") }),
      // No "click refresh" line: each card carries its own fix button, and checks run by themselves (style guide 7.20).
      // The record of these notes (Open, Fixed, Ignored) lives on Problems, History: one place for fixes and history.
      notes.length ? el("div", { class: "kit-actions" }, kit.button({ label: t("problems.link.show"), kind: "link", icon: "arrow-right", busyOnClick: false,
        onClick: function () { ctx.command("saropaTranslate.openScreen", "issues"); } })) : null,
      orphaned ? resultLine(state.notesResult, NOTES_TARGET, ctx) : null,
      // The run slot is one node: it is placed here only while no card holds it and an outcome is kept here.
      orphaned && state.notesResult ? notesSlot() : null,
      written ? resultLine(written, MANIFEST_TEXT_TARGET, ctx) : null]);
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
      // The buttons come first (owner): the fix is at the top of the card, the preview below it.
      const allow = allowButton(state, ctx);
      parts.push(el("div", { class: "kit-actions" }, [
        // Allow Changes replaces the write button while the project may not be written; read-only has neither.
        allow || (readOnly ? null : kit.button({ label: t("overview.manifest_text.write"), icon: "save",
          onClick: function () { ctx.op("writeManifestText", null); } })),
        kit.button({ label: t("overview.manifest_text.cancel"), kind: "secondary", busyOnClick: false,
          onClick: function () { ctx.op("cancelManifestText", null); } })]));
      parts.push(el("p", { class: "ov-mt-summary", text: tp("overview.manifest_text.summary", plan.keys.length,
        { count: kit.number(plan.keys.length) }) }));
      // The changed lines are one closed part with their count, so the card stays short.
      parts.push(kit.fold({ id: "fold.overview.manifest_text", title: t("overview.manifest_text.show_all"),
        // The number of changed lines is the pill; the title only says what opens.
        count: rows.length, countLabel: tp("overview.manifest_text.lines", rows.length),
        class: "ov-mt-changes", children: el("ul", { class: "ov-mt-list" }, rows) }).node);
      if (plan.skipped.length) {
        // Texts the tool could not place exactly are left as they are; each says why, and the places below name them.
        parts.push(el("p", { class: "kit-muted", text: tp("overview.manifest_text.skipped", plan.skipped.length,
          { count: kit.number(plan.skipped.length) }) }));
      }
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
      // The evidence opens at its line when the tool named a file that is on disk (findings surfacing item 4);
      // an older tool's note stays plain text, and a file that is gone says so instead of a dead link.
      const label = n.ref
        // Fix (style guide 5.2 rules 4 and 5): the opener, its Copy Path twin and Add were three adjacent controls and the
        // opener was a link; it opens a file in the editor, so it is the default button with go-to-file.
        ? kit.button({ copyPath: true, label: n.evidence, icon: "go-to-file", busyOnClick: false,
          ariaLabel: t("overview.notes.open_aria", { place: n.evidence }), onClick: function () { ctx.openRef(n.ref); } })
        : el("code", { class: "kit-path", text: n.evidence, title: n.detail });
      return el("li", { class: "ov-source-item" }, [label,
        n.gone ? el("span", { class: "kit-muted", text: t("overview.notes.file_gone") }) : null,
        // Adding is the existing, approval-gated change of the tool's copy; the save bar asks before writing.
        // Fix: the outcome went to the "general" slot, which a failed first check does not draw, so the click
        // showed nothing. The target sends the run bar and result to this card.
        canAdd ? kit.button({ label: t("overview.unlisted.add"), onClick: function () { ctx.op("addResource", { file: n.evidence, target: NOTES_TARGET }); } }) : null]);
    });
    // Without Add All, the per-file Add buttons ARE the fix, so those rows stay at the top of the card. Otherwise
    // the list of places is closed by default (owner): the fix button is above it, and nothing is removed.
    const inline = canAdd && !addAll;
    const placesNode = !places.length ? null
      : inline ? el("ul", { class: "ov-source-list" }, places)
        : kit.fold({ id: "fold.overview.notes." + g.key, title: t("overview.notes.places"),
          // The place count is the pill, so the title carries no number.
          count: places.length, countLabel: tp("overview.notes.places_count", places.length), class: "ov-note-places",
          children: el("ul", { class: "ov-source-list" }, places) }).node;
    return kit.statusFrame(el("li", { class: "ov-note ov-note-group" }, [
      el("div", { class: "ov-note-head" }, [kit.status({ level: g.level, compact: true }).node,
        el("strong", { text: g.title }), many ? kit.pill(el("span", { class: "kit-count", text: String(g.items.length) }), g.items.length) : null]),
      // The fix comes first: the button, then what it reports.
      addAll ? el("div", { class: "kit-actions" }, addAll) : null,
      inline ? placesNode : null,
      // The question, the outcome and the run bar of Add All open in this card, next to the button
      // that asked (a result must not sit elsewhere on the screen).
      canAdd ? confirmFor(state, NOTES_TARGET, ctx) : null,
      canAdd ? resultLine(state.notesResult, NOTES_TARGET, ctx) : null,
      canAdd ? notesSlot() : null,
      // The literal-text kind: one-click fix with its diff closed below the buttons.
      g.key === MANIFEST_LITERAL ? manifestTextBlock(state, ctx) : null,
      // A single note says its own specifics; a group says only the kind (its notes differ in a number or a file).
      many ? null : el("p", { class: "kit-muted", text: g.items[0].detail }),
      // Fix: the fallback pointed at "the file named on this card" even for a note that names no file.
      el("p", { class: "ov-note-fix", text: g.fix || t(places.length ? "overview.notes.fix_generic" : "overview.notes.fix_no_file") }),
      inline ? null : placesNode]), g.level);
  }

  /** The settings notes in a holder that is kept between updates (the result view). */
  function notesPart(state, holder, ctx) {
    holder.replaceChildren();
    // The user's open or closed choice is kept by the shared part, not read back from the old node.
    kit.append(holder, [notesBlock(state, ctx)]);
  }

  // ---------------------------------------------------------------- project choices (settings UI plan 4.5)

  /**
   * A setting's name with its Explain toggle (kit.explain), which opens the catalog's explanation inline
   * under it (settings UI plan 4.7 item 2).
   */
  function settingName(s) {
    const aboutId = "ov-about-" + s.id.replace(/[^A-Za-z0-9_-]/g, "_");
    const label = el("span", { class: "set-setting-label", text: s.label });
    const parts = kit.explain({ id: aboutId, text: s.about, about: label });
    return { head: el("span", { class: "set-setting-name" }, [label, parts.button]), about: parts.about };
  }

  /** A save's outcome in its row: saving, saved, or the tool's refusal with Open Log. */
  function settingOutcome(o, ctx) {
    // One shared borderless note (kit.saveNote): icon plus words, no box, fades when it is a plain success.
    return kit.saveNote(o, { saving: t("overview.settings.saving"), openLog: t("kit.run.open_log"),
      onOpenLog: function (ref) { ctx.openRef(ref); } });
  }

  /**
   * One setting row with its Explain toggle: built from one settingName call so the button opens its own text.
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
    kit.listen(node, "click", "overview settingSwitch: node click", function () {
      const next = !s.on;
      node.setAttribute("aria-checked", String(next));
      node.disabled = true;
      // Fix: a refusal (or a change that did nothing) sends a state whose section is unchanged, so nothing redrew this
      // switch and it stayed flipped and disabled. The revert puts the saved value back, enables it for a retry and
      // says in the card that nothing changed.
      kit.optimisticUnchanged(node, function () {
        node.setAttribute("aria-checked", String(Boolean(s.on)));
        node.disabled = false;
      });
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
    kit.listen(box, "input", "overview wordList: box input", function () { ui.draft = box.value; });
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
    kit.listen(box, "keydown", "overview wordList: box keydown", function (event) { if (event.key === "Enter" && (event.ctrlKey || event.metaKey)) { send(box.value, false); } });
    const add = kit.button({ label: t("overview.settings.add"), icon: "add", busyOnClick: false, onClick: function () { send(box.value, false); } });
    add.disabled = saving;
    // A hidden file picker behind the Import button; the file's text goes through the same add path.
    const note = el("p", { class: "kit-muted", role: "status", hidden: true });
    const file = el("input", { type: "file", accept: ".txt,.csv,text/plain,text/csv", hidden: true, tabindex: "-1",
      "aria-label": t("overview.settings.import_label") });
    kit.listen(file, "change", "overview wordList: file change", function () {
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
      kit.listen(filter, "input", "overview wordList: filter input", function () { ui.filter = filter.value; ui.shown = LIST_PAGE; draw(); });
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
          kit.listen(tick, "change", "overview varietyPicks: tick change", function () {
            // Fix: the browser had already flipped the tick; a refusal sent no redraw, so it stayed ticked against the saved value.
            const saved = item.chosen.indexOf(name) >= 0;
            kit.optimisticUnchanged(tick, function () { tick.checked = saved; });
            ctx.op("projectSetting", { id: s.id, locale: item.locale, value: name, on: tick.checked });
          });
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
      kit.listen(node, "click", "overview regionalRow: node click", function () {
        node.setAttribute("aria-checked", String(!on));
        node.disabled = true;
        // Fix: a refused or unchanged answer left the switch flipped and disabled; the revert restores it for a retry.
        kit.optimisticUnchanged(node, function () {
          node.setAttribute("aria-checked", String(Boolean(on)));
          node.disabled = false;
        });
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
        // Every radio of this language, so a revert can move the dot back whichever one was clicked.
        const radios = [];
        parts.push(el("div", { class: "ov-setting-ticks", role: "radiogroup", "aria-label": t("overview.regional.base") },
          [el("span", { class: "kit-muted", text: t("overview.regional.base") })].concat(item.bases.map(function (b) {
            const radio = el("input", { type: "radio", name: group, value: b.tag, dataset: { focus: "ov-base-" + item.locale + "-" + b.tag } });
            radio.checked = b.tag === item.base;
            radio.disabled = saving || locked;
            radios.push(radio);
            kit.listen(radio, "change", "overview regionalRow: radio change", function () {
              if (!radio.checked) { return; }
              // Fix: the browser moved the dot to the new base; a refusal sent no redraw, so the dot stayed on the wrong base.
              kit.optimisticUnchanged(radio, function () { radios.forEach(function (r) { r.checked = r.value === item.base; }); });
              send({ act: "base", locale: item.locale, tag: b.tag });
            });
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
            kit.listen(box, "change", "overview regionalRow: box change", function () {
              // Fix: a refusal left the region ticked or unticked against the saved value; the revert restores it.
              kit.optimisticUnchanged(box, function () { box.checked = Boolean(r.on); });
              send({ act: "region", locale: item.locale, tag: r.tag, on: box.checked });
            });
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
          kit.listen(select, "change", "overview regionalRow: select change", function () {
            // Fix: a refusal kept the list on the new choice; the revert selects the saved one again.
            kit.optimisticUnchanged(select, function () { select.value = w.value || ""; });
            send({ act: "writtenIn", locale: item.locale, tag: select.value });
          });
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
      kit.listen(select, "change", "overview regionalRow: select change", function () {
        // Fix: same as the written-in list: a refusal must not leave the list on a value the project does not hold.
        kit.optimisticUnchanged(select, function () { select.value = f.value; });
        send({ act: "fallback", resource: f.resource, value: select.value });
      });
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
        kit.listen(box, "change", "overview runTicks: box change", function () {
          // Fix: a refusal left the tick against the saved value; the revert restores it.
          kit.optimisticUnchanged(box, function () { box.checked = Boolean(item.on); });
          ctx.op("projectSetting", { id: s.id, locale: item.locale, on: box.checked });
        });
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
    // Another project: unsent list text is dropped, so the next project's lists never show this one's draft. W9: called
    // here since Overview's own tab, which did it on every state, is gone; this page draws the lists.
    useProject(state);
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

  /**
   * W9 (UX redesign 7.2): the home's language table, Overview's list moved under the Translate button. The change
   * since the last check, the head with the status filter and the sort, the collapsed rows, then Progress over
   * time, closed. Built once and updated, so rows keep their nodes (and focus) and move when the sort changes.
   * update(table, confirm) takes the home's HomeTable (translate.ts) and the screen's open question.
   */
  function languageTable(ctx) {
    const v = {};
    v.sortItems = [{ id: "name", label: t("overview.sort.name") }, { id: "complete", label: t("overview.sort.complete") }];
    v.sort = kit.chips({ label: t("overview.sort.label"), items: v.sortItems, selected: "name", onSelect: function (id) {
      // Remembered in the panel (survives hide and show) and in the extension (survives reopening).
      ctx.ui.set(Object.assign({}, ctx.ui.get() || {}, { sort: id }));
      v.sort.update(v.sortItems, id);
      ctx.op("sort", { by: id });
    } });
    v.sortSynced = false;
    v.filterId = "all";
    v.filterSynced = false;
    // The rows of the last update, so a click on a filter redraws at once, before the extension answers.
    v.languageRows = [];
    /** Show one status filter and remember it the way the sort is remembered (panel and extension). */
    const choose = function (id) {
      ctx.ui.set(Object.assign({}, ctx.ui.get() || {}, { filter: id }));
      v.filterId = id;
      applyFilter();
      ctx.op("statusFilter", { by: id });
    };
    v.filter = kit.chips({ label: t("overview.filter.label"), items: [], selected: "all", onSelect: choose });
    v.filter.node.classList.add("ov-filter");
    // A filter with no rows says so and offers the way back. Plain information, never a warning: nothing is wrong.
    v.emptyText = el("span", {});
    v.empty = el("p", { class: "ov-filter-empty kit-muted", role: "status", hidden: true }, [v.emptyText,
      kit.button({ label: t("overview.filter.show_all"), kind: "link", busyOnClick: false, onClick: function () { choose("all"); } })]);
    v.change = el("ul", { class: "ov-change", "aria-label": t("overview.change.aria"), hidden: true });
    v.rows = el("ul", { class: "ov-rows", "aria-label": t("overview.section.languages") });
    v.rowParts = {};
    // The screen's state of the last update, for what a row is saying now (question, shared line).
    v.state = {};
    /** True while a row shows a result (with its Undo), an open question or a run. */
    function rowBusy(row) {
      const only = v.state.only && v.state.only[row.locale];
      const part = v.rowParts[row.locale];
      return Boolean(row.result || row.busy || row.running || (only && (only.busy || only.note))
        || (v.state.confirm && v.state.confirmFor === "lang:" + row.locale)
        // An ended run's bar (a failure with its fix) stays in the row's slot until it is closed.
        || (part && part.runSlot.children.length));
    }
    /**
     * Hide the rows the filter leaves out (hidden, not removed, so each keeps its open state and run slot),
     * redraw the three counts, and show the empty sentence when the chosen status has no row (also after a
     * run moved the last one to another status).
     */
    function applyFilter() {
      const counts = { all: v.languageRows.length, problem: 0, untranslated: 0 };
      let shown = 0;
      v.languageRows.forEach(function (row) {
        const status = rowStatus(row);
        // Other statuses ("May be wrong", "Not in project", OK) have no filter of their own: All only.
        if (status === "problem" || status === "untranslated") { counts[status] += 1; }
        // A row still saying something about its own action stays, even after that action changed its status.
        // Fix: it was hidden with its result line, Undo and run bar.
        const hide = v.filterId !== "all" && status !== v.filterId && !rowBusy(row);
        if (!hide) { shown += 1; }
        if (v.rowParts[row.locale]) { v.rowParts[row.locale].node.hidden = hide; }
      });
      v.filter.update(FILTERS.map(function (id) {
        // The two status chips reuse the rows' own words, so chip and row can never be worded differently.
        return { id: id, label: t(id === "all" ? "overview.filter.all" : "overview.row.word." + id), count: counts[id] };
      }), v.filterId);
      const empty = v.filterId !== "all" && !shown;
      v.empty.hidden = !empty;
      // An empty list would still draw its top hairline, so it goes too.
      v.rows.hidden = empty;
      v.emptyText.textContent = empty ? t("overview.filter.none." + v.filterId) : "";
    }
    // The section's own act, beside its title: the home's separate "Languages:" line (a repeat of these rows)
    // held it before.
    v.changeLanguages = el("span", { class: "ov-change-languages" });
    // The title is hidden where the table sits in a section of the same name (each text once per card).
    v.title = el("h3", { class: "ov-section-title", text: t("overview.section.languages") });
    v.languages = el("section", { class: "ov-languages", "aria-label": t("overview.section.languages") }, [
      // No count beside the title: the All chip carries it (each fact once).
      el("div", { class: "ov-languages-head" }, [
        v.title,
        v.filter.node,
        // Fix: "A to Z" and "Completeness" stood alone, with nothing saying they sort the list.
        el("span", { class: "ov-sort" }, [el("span", { class: "kit-muted", text: t("overview.sort.shown") }), v.sort.node]),
        v.changeLanguages]),
      v.change,
      v.rows,
      v.empty]);
    // No box around the two: the list is the section, the chart a closed part below it (one level, plan 5.3).
    // The texts behind each language's counts are listed and fixed on Problems: one link there, not a second list here.
    v.node = el("div", { class: "ov ov-table" }, [v.languages, el("div", { class: "kit-actions" }, kit.button({ label: t("problems.link.show"), kind: "link", icon: "arrow-right", busyOnClick: false,
          onClick: function () { ctx.command("saropaTranslate.openScreen", "problems"); } }))]);
    /** Redraw from the home's table and the screen's open question. */
    v.update = function (table, confirm) {
      // The remembered sort (this panel's memory) is told to the extension once, on the first table.
      const remembered = (ctx.ui.get() || {}).sort;
      if (!v.sortSynced) {
        v.sortSynced = true;
        if ((remembered === "name" || remembered === "complete") && remembered !== table.sort) {
          ctx.op("sort", { by: remembered });
        }
      }
      // The filter follows the sort: the panel's remembered choice is told to the extension once.
      let filter = table.filter || "all";
      if (!v.filterSynced) {
        v.filterSynced = true;
        const kept = (ctx.ui.get() || {}).filter;
        if (FILTERS.indexOf(kept) >= 0 && kept !== filter) {
          // Drawn at once with the remembered choice, so the unfiltered list does not flash first.
          filter = kept;
          ctx.op("statusFilter", { by: kept });
        }
      }
      v.filterId = filter;
      // The rows read the question as their own while it is anchored on them ("lang:de"), so their buttons wait.
      const state = Object.assign({}, table, { confirm: confirm || null, placed: true,
        confirmFor: confirm && confirm.anchor ? confirm.anchor : table.confirmFor });
      v.sort.update(v.sortItems, table.sort);
      v.title.hidden = Boolean(table.noTitle);
      // Left out while the home's numbered steps (or the home's This run section) offer the same button.
      v.changeLanguages.replaceChildren.apply(v.changeLanguages, table.noChange ? []
        : [kit.button({ label: t("overview.row.change_languages"), busyOnClick: false, onClick: function () { ctx.op("openLanguages"); } })]);
      drawChange(v.change, table.change);
      const seen = {};
      table.languages.forEach(function (row) {
        seen[row.locale] = true;
        const part = v.rowParts[row.locale] || (v.rowParts[row.locale] = makeRow(row.locale, ctx));
        part.update(row, state);
        v.rows.appendChild(part.node);
      });
      Object.keys(v.rowParts).forEach(function (locale) {
        if (!seen[locale]) { v.rowParts[locale].menu.destroy(); v.rowParts[locale].node.remove(); delete v.rowParts[locale]; }
      });
      v.languageRows = table.languages;
      v.state = state;
      applyFilter();
    };
    /** The rows of one language, for a hand-over that lands on it (Translate's focus). */
    v.rowOf = function (locale) {
      const part = v.rowParts[locale];
      // A hand-over to a row the filter hides would scroll to nothing, so the filter goes back to All.
      if (part && part.node.hidden) { choose("all"); }
      return part ? part.node : null;
    };
    /** The tab is going away: the menus let go of their listeners. */
    v.destroy = function () {
      Object.keys(v.rowParts).forEach(function (locale) { v.rowParts[locale].menu.destroy(); });
    };
    return v;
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

  /**
   * Progress over time as one closed section (Translate > Status): {node, update(state), destroy()}.
   * state: {history: {name, progress} or null, languages: [{locale, name, cleanPct}]}.
   */
  function progressSection(title) {
    const v = { progressKey: null, progress: null, progressHolder: el("div", { class: "ov-progress" }) };
    // The pill counts the languages the chart draws; updateProgress sets it (0 until there is a history).
    v.progressFold = kit.fold({ id: "fold.overview.progress", title: title, titleClass: "ov-section-title",
      count: 0, countLabel: tp("overview.progress.charted", 0), class: "ov-progress-section", children: v.progressHolder });
    return {
      node: v.progressFold.node,
      update: function (state) {
        try {
          updateProgress(v, state);
        } catch (err) {
          // A chart that cannot draw must not hide the rows above it, and is reported in its own holder.
          v.progressKey = null;
          v.progressHolder.replaceChildren(el("p", { class: "kit-muted", text: t("overview.progress.empty") }));
          kit.showError(v.progressHolder, kit.reportError("overview: draw the progress chart", err), { into: v.progressHolder });
        }
      },
      destroy: function () { if (v.progress) { v.progress.destroy(); } }
    };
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
    // The header pill: how many languages the chart opens on (none without a history to draw).
    const charted = history ? worstLanguages(state.languages, CHART_WORST).length : 0;
    v.progressFold.update({ count: charted, countLabel: tp("overview.progress.charted", charted) });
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

  /**
   * W9: the parts other screens draw. The home draws the language table, Problems the Repairs needed card (makeCard),
   * Setup > Languages the settings notes (notesPart) besides the add pick list, the file choices, the save bar and the
   * project choices (UI plan 4.3a). Each takes (state, ctx) and sends Overview's ops, which each tab's controller hands
   * to Overview's actions with its own context.
   */
  root.SaropaOverviewParts = { addLanguage: addLanguage, saveBar: saveBar, sourceChoice: sourceChoice, sourceUnnamed: sourceUnnamed, extensionEnglish: extensionEnglish,
    unlistedBlock: unlistedBlock, resultLine: resultLine, confirmFor: confirmFor, allowButton: allowButton,
    projectSettingsContent: projectSettingsContent, languageTable: languageTable, progressSection: progressSection, makeCard: makeCard, notesPart: notesPart };
})(typeof window !== "undefined" ? window : globalThis);
