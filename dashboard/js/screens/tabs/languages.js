/*
 * Setup > Languages (UI plan 4.3a, work item 6a): the one page for the open project's own setup.
 *
 * Density limit (owner: screens are too dense): the default state shows one main button and at most six controls,
 * the Add pick list and button counting as two, and no information is removed; everything that left the surface
 * is one click away in a labeled fold or behind an (i) tooltip. Fold nesting is one level: a fold holds flat
 * sections (a small title, never another fold), so the shared builders' inner folds are flattened by flattenFolds.
 *
 * Parts, in order:
 *   1. Headline: "{project}: translated into {k} languages", with Translate {n} Texts (opens Translate).
 *   2. Fold "Selected Languages" (closed): one row per language (flag, name, code, share translated, plural checks
 *      as one icon, remove x). Removing runs on its click and the row offers Undo (plan 9.8).
 *      Fold "Add New Languages" (closed): the pick list, Add, Add Top 10 / 20, their results and the Language lists.
 *      The Save to Project bar, outside every fold, so an unsaved change is never hidden.
 *      Fold "Fixes Needed" (closed; absent with nothing to fix): the project check cards that have a fix button.
 *      Fold "Model for each language".
 *      A fold the person opened or clicked inside stays open; a question or a result inside opens it.
 *   3. Fold "Files, changes, commits and old project data" (closed; opens by itself while a warning inside needs a click). Sections:
 *      - Translation files: Choose File, the found candidates, the files left out of the settings, and (Flutter)
 *        the text list's folder and English file with Change. For saropa.com, "Page texts: N pages, N texts".
 *      - Notes this page cannot fix, as a neutral line with Open Issues.
 *      - Changes to this project's files: a native switch, Allowed / Not allowed.
 *      - Git: "After review, commit the translation files" and "Push after committing", both Off by default
 *        (UI plan 9.1; moved from Translate > Finish, which shows them read-only).
 *      - After translating: the count of the project's steps and a link to Setup > After Translating.
 *   4. Fold "Tone and wording" (closed). Sections: How this project is translated (tone, app description, examples,
 *      reuse, online services, the project's languages in background runs; whether the project is in background
 *      runs at all is read-only here, owner ruling: set on the tool-wide Projects page), Regional English and
 *      varieties, and Names kept in English (one row per name with its remove x, a field and Add Name; a removal's
 *      line offers Undo; no warning: it is a choice), and Brand words (brandWords.js): the words kept as written in
 *      every language, the suggested words to Accept or refuse with Undo in the row, Add Word, and the built-in words
 *      each project may switch off. Its read runs by itself when the page opens; the closed header shows its spinner,
 *      or a failed read with its fix, Check Again.
 *   Explanations that used to be paragraphs (what a section is for, that every change keeps a backup) are the
 *   tooltip of the section's (i) icon, with the same words.
 *
 * The add pick list, the file choice, the save bar and the regional choices are Overview's builders
 * (root.SaropaOverviewParts); the run choices are Translate's (root.SaropaTranslateParts). Their ops reach
 * the same actions through the Languages controller (extension/src/screens/tabs/languages.ts).
 *
 * Warnings on this page and their fix, in the same part (style guide 7.11):
 *   - no languages yet: Add a Language on the Add New Languages header, which opens it (the blue Add is inside);
 *   - no language list file chosen: Choose List File on that same header, or the check's own sentence;
 *   - extension texts or literal text: Add to Settings, Add All or Fix Literal Text in Fixes Needed (header and card);
 *   - the last check failed: Try Again (and Open Log) in the failure card at the top;
 *   - the list is the default languages, not yet the project's own: neutral info with Keep This List (UI plan 9.5);
 *   - changes not allowed: the switch itself, with the sentence saying to turn it on;
 *   - no translation file found: Choose English File… (the fold opens by itself);
 *   - two English file sets: Use This File; a file left out: Add to Settings;
 *   - unsaved list changes: Save to Project, or Allow Changes inside the bar (Overview's save bar);
 *   - Python or the tool missing: the card's own button (Open Folder or Open Settings);
 *   - a Git choice that could not be saved in this window: neutral, said in the Git card (nothing here clears it);
 *   - steps after translation: only a count and a navigation link here; their warnings and fixes are on After Translating.
 */
(function (root) {
  "use strict";

  const kit = root.SaropaKit;
  const i18n = root.SaropaI18n;
  const t = i18n.t;
  const el = kit.el;
  const tp = kit.tp;

  // The regional choices (Overview's rows) drawn in the Regional English part; runLocales (E3) goes in the run part.
  const REGIONAL_ROWS = ["regional", "varieties", "variants", "keepKeys", "phrases"];
  const RUN_ROWS = ["runLocales"];

  let holder = null;
  let body = null;
  // The last "go to" request acted on (state.focus.n), so a later redraw does not reopen what the person closed.
  let focusSeen = null;
  // The last drawn state, so an update that changes nothing (a frame refresh) does not wipe a word being typed.
  let lastKey = null;

  /** Overview's shared builders; loaded before this file (screens.html order). */
  function parts() { return root.SaropaOverviewParts; }

  /**
   * A ctx whose project-choice op is renamed, so Translate's choices reach the run handler and never
   * Overview's (both send "projectSetting" on their own pages).
   */
  function runCtx(ctx) {
    return Object.assign({}, ctx, {
      op: function (op, args) { return ctx.op(op === "projectSetting" ? "runSetting" : op, args); }
    });
  }

  /** Python, the tool files or the folder is missing: the same card and buttons as Overview's. */
  function unavailableCard(state, ctx) {
    const p = state.prereq || {};
    const params = { minimum: p.minimum || "3.11", version: p.version || t("kit.unknown"), path: p.path || t("kit.unknown") };
    const kind = p.state === "no_python" || p.state === "old_python" || p.state === "no_folder" ? p.state : "no_tool";
    // No folder: the fix opens one. Anything else is fixed in VS Code's settings (a Python or tool path).
    const action = kind === "no_folder"
      ? { label: t("overview.prereq.open_folder"), onClick: function () { ctx.command("vscode.openFolder"); } }
      : { label: t("overview.prereq.open_settings"), onClick: function () { ctx.command("workbench.action.openSettings"); } };
    return kit.unavailable({ title: t("overview.prereq." + kind + ".title", params), why: t("overview.prereq." + kind + ".why", params),
      action: action });
  }

  /**
   * True when changes to the project's files are allowed: the switch's own value when the tool sent one, else the
   * approval state. One reader for the switch and for the fold header's warning, so they never disagree.
   */
  function approvalAllowed(state) {
    const sw = state.approvalSwitch;
    return sw ? sw.allowed : state.approval === "ok_or_unknown";
  }

  /**
   * An (i) icon whose tooltip is `text` (owner rule: nothing is removed, an explanation that took a paragraph
   * moves behind this). Focusable and named by the same words, so a keyboard or screen reader user reads it too.
   * It is not a control: it runs nothing, so it does not count toward the density limit.
   */
  function infoTip(text) {
    return el("span", { class: "lang-info", title: text, tabindex: "0", role: "img", "aria-label": text }, kit.icon("info"));
  }

  /**
   * A flat section inside a fold: a small title (with an optional count and an (i) tooltip) over its content.
   * It is a heading, not a box, so a fold holds sections without a second level of containers (style guide 5.3).
   * `count` is shown as the kit's count badge, so a number the old fold header carried is not lost.
   */
  function section(titleKey, tip, children, count) {
    return el("div", { class: "lang-section" }, [
      el("h3", { class: "lang-sub" }, [el("span", { text: t(titleKey) }),
        // The count is the kit's pill, named "N items" for a screen reader, not a bare number.
        count === null || count === undefined ? null : kit.pill(el("span", { class: "kit-count", text: kit.number(count) }), count),
        tip ? infoTip(tip) : null])
    ].concat(children));
  }

  /**
   * Replace every fold inside `root` (kit.fold: a <details>) by its content under a small title. The shared
   * builders (Translate's choices, Overview's notes) draw closed folds of their own; inside this page's fold they
   * would be a second level. The title keeps the old header's parts (name, count, status icon, note), so no fact
   * or warning the header carried is lost; the body is moved, not copied, so every button keeps its handler.
   * Deepest folds first, so a fold inside a fold flattens completely.
   */
  function flattenFolds(root) {
    Array.prototype.slice.call(root.children).forEach(function (child) {
      // Text nodes have no tag and nothing to flatten.
      if (!child.tagName) { return; }
      flattenFolds(child);
      if (child.tagName.toLowerCase() !== "details") { return; }
      const kids = Array.prototype.slice.call(child.children);
      const summary = kids.filter(function (k) { return k.tagName && k.tagName.toLowerCase() === "summary"; })[0];
      const body = kids.filter(function (k) { return k !== summary; })[0];
      // The chevron only means "opens and closes"; with nothing to open it is dropped, the rest stays.
      const head = summary ? Array.prototype.slice.call(summary.children).filter(function (n) {
        return !(n.classList && n.classList.contains("kit-fold-chevron"));
      }) : [];
      const flat = el("div", { class: "lang-flat" }, [el("h3", { class: "lang-sub" }, head)]
        .concat(body ? Array.prototype.slice.call(body.children) : []));
      root.insertBefore(flat, child);
      child.remove();
    });
    return root;
  }

  /** A plain holder for nodes another builder drew, flattened (see flattenFolds). */
  function flatHolder(nodes) {
    return flattenFolds(el("div", { class: "lang-flat-holder" }, nodes));
  }

  /** The headline: the project and its language count; Translate {n} Texts when texts wait. */
  function headline(state, ctx) {
    const count = state.languages.length;
    const name = (state.project && state.project.name) || t("languages.project_unknown");
    // The one primary of the tab: Translate while texts wait; with no language the list's Add is primary.
    // Fix: while an inline question is open (the online services switch, a removal) its bar holds the tab's
    // one primary, so Translate steps down to secondary; before, the page showed two blue buttons at once.
    const asking = Boolean(state.confirm);
    const label = tp("languages.translate", state.missing, { count: kit.number(state.missing) });
    const open = function () { ctx.op("openTranslate"); };
    const go = count && state.missing > 0
      ? (asking ? kit.button({ label: label, kind: "secondary", icon: "globe", onClick: open })
        : kit.primary(label, open, { icon: "globe" })) : null;
    return el("div", { class: "kit-card lang-headline" }, [
      // Fix: with no language the headline read "translated into 0 languages"; it says none is chosen instead.
      el("h2", { class: "kit-headline-title" }, [el("span", { text: count
        ? tp("languages.headline", count, { project: name, count: kit.number(count) }) : t("languages.headline_none", { project: name }) })]),
      go ? el("div", { class: "kit-actions" }, go) : null
    ]);
  }

  /**
   * The row's plural checks, compact (owner ruling: no sentence repeated on every row). A language with both
   * checks gets one green check icon, its words in the tooltip and for screen readers. A missing check is an
   * (i) icon whose tooltip spells it out, with no warning icon: no button can add a rule for a language, so it is
   * neutral info (style guide 7.11). Nothing is drawn when the tool did not say (an older tool).
   */
  function checksMark(row) {
    const c = row.checks;
    if (!c) { return null; }
    if (c.plural && c.ordinal) {
      return kit.status({ level: "ok", word: t("languages.row.checks.all"), compact: true }).node;
    }
    // One sentence per case, so no line is built from fragments (style guide 3.4).
    const key = !c.plural && !c.ordinal ? "languages.row.checks.none"
      : !c.plural ? "languages.row.checks.no_plural" : "languages.row.checks.no_ordinal";
    // Density: the sentence used to be a line on the row; it is now the tooltip of an (i) icon, with its reason.
    return infoTip(t(key) + " " + t("languages.row.checks.why"));
  }

  /** One language row: flag, name, code, the share translated or the row's state, the checks, and its action. */
  function languageRow(row, state, ctx) {
    const p = parts();
    const target = "lang:" + row.locale;
    const what = row.listed === "disk_only" ? t("languages.row.not_listed")
      : row.listed === "list_only" ? t("languages.row.no_file")
        : row.complete === null ? t("languages.row.empty") : t("languages.row.complete", { pct: row.complete });
    // A file the list leaves out is added (its fix); a listed language can be removed (asked first).
    const action = row.listed === "disk_only"
      ? kit.withWhy(kit.button({ label: t("languages.row.add_to_list"), disabled: row.busy || state.busy,
        onClick: function () { ctx.op("addToList", { locale: row.locale }); } }), state.busy)
      : kit.iconButton("close", t("languages.row.remove", { language: row.name }), function () {
        ctx.op("removeLanguage", { locale: row.locale });
      });
    if (row.busy && action) { action.disabled = true; }
    return el("li", { class: "lang-row", dataset: { locale: row.locale } }, [
      el("div", { class: "lang-row-main" }, [kit.flag(row.locale, { name: row.name }), el("span", { class: "lang-name", text: row.name }),
        el("code", { class: "lang-code", text: row.locale }), el("span", { class: "kit-muted lang-share", text: what }), checksMark(row), action]),
      p.confirmFor(state, target, ctx),
      p.resultLine(row.result, target, ctx),
      // A removal's progress or failure shows on its own row.
      kit.runSlot(target)
    ]);
  }

  /**
   * Open Log on a failed result line. The run bar steps aside once such a run ends (resultInTab), so the line
   * is where the log it named stays reachable.
   */
  function logButton(ref, ctx) {
    return ref ? kit.button({ copyPath: true, label: t("kit.run.open_log"), kind: "secondary", icon: "go-to-file", busyOnClick: false,
      onClick: function () { ctx.openRef(ref); } }) : null;
  }

  /**
   * "From your default languages" with Keep (UI plan 9.5): shown while the project has no list of its own and
   * starts from the defaults. Neutral info: the list works as it is; Keep makes it the project's own.
   */
  function defaultsLine(state, ctx) {
    if (!state.fromDefaults && !state.defaultsNote) { return null; }
    const n = state.defaultsNote;
    return el("div", { class: "lang-defaults" }, [
      // Fix: "From your default languages" and a second paragraph said the same fact twice, and "Keep" named
      // nothing. One sentence, and the button names what it keeps.
      state.fromDefaults ? el("p", { class: "kit-muted", text: t("languages.defaults.line") }) : null,
      state.fromDefaults ? el("div", { class: "kit-actions" }, kit.withWhy(kit.button({ label: t("languages.defaults.keep"), kind: "secondary",
        disabled: Boolean(state.busy), onClick: function () { ctx.op("keepDefaults"); } }), state.busy)) : null,
      n ? el("p", { class: "lang-note", role: "status" }, [kit.status({ level: n.level, compact: true }).node, el("span", { text: n.line }),
        logButton(n.logRef, ctx)]) : null
    ]);
  }

  /**
   * The Add Top 10 / Top 20 Languages buttons. The host decides what each adds (state.topLanguages: `add` is what a
   * click would add, `included` is what the project already has), so the page never keeps its own copy of the lists.
   * With nothing left to add the button is disabled and its tooltip names the languages already included: that is
   * neutral information (nothing is wrong, nothing to fix), so it carries no warning marker. Null before the settings
   * were read, when Add a Language is missing too.
   */
  function topButtons(state, ctx) {
    if (!state.topLanguages || !state.config) { return null; }
    return el("div", { class: "kit-actions lang-top" }, state.topLanguages.map(function (choice) {
      const nothing = choice.add.length === 0;
      // The tooltip of a disabled button says why: the languages of the list the project already has, by name and code.
      const why = nothing
        ? (choice.included.length
          ? t("languages.top.included", { languages: choice.included.map(function (i) { return i.name + " (" + i.locale + ")"; }).join(", ") })
          : t("languages.top.none"))
        : null;
      const button = kit.button({ label: t("languages.top.button", { count: choice.count }), icon: "add", kind: "secondary",
        disabled: nothing || Boolean(state.busy), title: why,
        onClick: function () { ctx.op("addTopLanguages", { count: choice.count }); } });
      // A disabled button may not show its own tooltip in every webview, so the wrapper carries the same words.
      return el("span", { class: "lang-top-item", title: why }, button);
    }));
  }

  /**
   * Keep a section open once the person works inside it: a click or a pick in its body counts as their choice to
   * have it open. Why: a section opened by a result (not by its header) closed again on the redraw after a button
   * inside it cleared that result.
   */
  function keepOpen(fold, id) {
    ["click", "change"].forEach(function (type) {
      kit.listen(fold.body, type, "languages keepOpen: body " + type, function () { kit.rememberFold(id, true); });
    });
  }

  /** Open a section and remember it, as a click on its header would (header fix buttons and "go to" requests). */
  function openSection(fold, id) {
    fold.reveal();
    kit.rememberFold(id, true);
  }

  /**
   * One collapsible section of the page, closed by default. spec: kit.fold's, plus `reveal` (a question or a result
   * inside must be seen) and `focus` (another screen asked to go here). Header fixes show only while it is closed.
   */
  function sectionFold(spec) {
    const shown = Boolean(spec.reveal || spec.focus || kit.foldChoice(spec.id));
    // The count is named again here so the collapsible source check sees every section gives its pill.
    const fold = kit.fold(Object.assign({}, spec, { count: spec.count, class: "kit-card lang-fold " + (spec.class || ""),
      // An open section holds its fixes inside, so the header does not repeat them.
      fixes: shown || (spec.open && kit.foldChoice(spec.id) === undefined) ? [] : spec.fixes,
      // Fix: a section drawn open got no header fixes, and closing it by hand redraws nothing, so it showed its
      // warning with no button. The header's fixes follow each open and close.
      onToggle: function (open) { fold.update({ fixes: open ? [] : spec.fixes || [] }); } }));
    keepOpen(fold, spec.id);
    if (spec.focus) { openSection(fold, spec.id); } else if (spec.reveal) { fold.reveal(); }
    return fold;
  }

  /** True when the newest "go to" request (state.focus) names `section` and was not acted on yet. */
  function focused(state, section) {
    const f = state.focus;
    return Boolean(f && f.n !== focusSeen && f.section === section);
  }

  /**
   * The "go to" request is used up: the person's own open or close wins from here on. Only once the part it names
   * was drawn (a first-check or unavailable page has none, so the request waits for the real one). The host is
   * told, so a panel closed and opened again does not replay it over what the person closed since.
   */
  function useFocus(state, ctx) {
    const f = state.focus;
    if (!f || f.n === focusSeen || state.view === "first_check" || state.view === "unavailable") { return; }
    // A failed check with no list draws the files part but not the language sections.
    if (f.section === "languages" && state.view === "failed" && state.error && !state.languages.length) { return; }
    focusSeen = f.n;
    ctx.op("focusDone", { n: f.n });
  }

  /** The Selected Languages section: one row per language, with the number chosen on its header. */
  function selectedFold(state, ctx) {
    const rows = state.languages;
    const empty = state.config ? t("languages.list.none") : t("languages.list.unread");
    // A row's question, progress or outcome (a removal and its Undo) must not sit in a closed section.
    const asks = Boolean(state.confirm) && String(state.confirmFor || "").indexOf("lang:") === 0;
    const reveal = asks || Boolean(state.defaultsNote) || rows.some(function (r) { return r.result || r.busy; });
    return sectionFold({ id: "languages.selected", title: t("languages.list.title"), count: rows.length,
      countLabel: tp("languages.selected.count", rows.length, { count: kit.number(rows.length) }),
      reveal: reveal, focus: focused(state, "languages"),
      children: [
        rows.length ? el("ul", { class: "lang-list" }, rows.map(function (r) { return languageRow(r, state, ctx); }))
          : el("p", { text: empty }),
        defaultsLine(state, ctx),
        // Keep This List runs here, so its progress or failure opens here.
        kit.runSlot("selected")
      ] }).node;
  }

  /** The Add New Languages section: the pick list, the Top buttons, their outcome and the project's language lists. */
  function addFold(state, ctx) {
    const p = parts();
    const none = state.languages.length === 0;
    // With no language yet, Add is the next step and the tab's one primary (the headline has none then).
    // Not while an inline question is open: its bar's action is the primary then (one blue button per tab).
    const add = state.config ? p.addLanguage(state, ctx, none && !state.confirm) : null;
    // The target of "[Add](here:lang-add)" in the empty-list line.
    if (add && add.setAttribute) { add.setAttribute("data-anchor", "lang-add"); }
    const l = state.lists;
    const unclear = Boolean(l && l.state === "unclear");
    const available = ((state.config && state.config.available) || []).length;
    const result = state.resultAt === "list" ? state.result : null;
    let fold = null;
    const open = function () { openSection(fold, "languages.add"); };
    const fixes = [];
    // Each warning of this section, with its fix for the closed header (style guide 7.22).
    if (none && add) { fixes.push({ text: t("languages.add.none_chosen"), label: t("languages.add.open"), busyOnClick: false, onClick: open }); }
    if (unclear) {
      // Competing files: the button opens the picker. A list the tool cannot read: the check's sentence says what to do.
      fixes.push((l.choices || []).length
        ? { text: t("languages.add.no_list"), label: t("languages.add.choose_list"), busyOnClick: false, onClick: open }
        : { text: l.text });
    }
    fold = sectionFold({ id: "languages.add", title: t("languages.add.title"), count: available,
      countLabel: tp("languages.add.count", available, { count: kit.number(available) }),
      // One marker for the whole section; the lists part inside draws none of its own.
      level: fixes.length ? "attention" : null, fixes: fixes,
      reveal: Boolean(result || (l && (l.note || l.busy))), focus: focused(state, "languages"),
      children: [add, topButtons(state, ctx), result ? p.resultLine(result, "general", ctx) : null, kit.runSlot("list"),
        listsPart(state, ctx)] });
    return fold.node;
  }

  /**
   * One group of competing files (one ambiguity): a radio per file, the suggested one checked. The chosen file is kept
   * in `picks` (not read back from the DOM), so the button sends exactly what the radios show. The file names are plain
   * text inside the label: the host links every path it finds in text (style guide 7.15), so each opens on click.
   */
  function listChoice(choice, index, picks, disabled) {
    const name = "lang-lists-" + index;
    picks[index] = choice.best;
    return el("fieldset", { class: "lang-lists-group" }, [
      el("legend", { class: "kit-muted", text: t(choice.kind === "dart" ? "languages.lists.dart" : "languages.lists.python") }),
      el("ul", { class: "lang-list" }, choice.files.map(function (file) {
        const radio = el("input", { type: "radio", name: name, value: file, checked: file === choice.best, disabled: disabled });
        kit.listen(radio, "change", "languages lists pick", function () { picks[index] = file; });
        return el("li", { class: "lang-row" }, el("label", { class: "lang-lists-file" }, [radio, el("span", { class: "kit-path", text: file }),
          // The tool's own best candidate says so, so the default is never a silent guess.
          file === choice.best ? el("span", { class: "kit-muted", text: t("languages.lists.suggested") }) : null]));
      }))
    ]);
  }

  /**
   * The project's own language lists (project check `language_lists`, contract project-check.v1). The check's sentence is
   * shown once, as it is: found and none are plain facts (no status, nothing to fix). Unclear is a warning (marked on the
   * Add New Languages header) whose fix is in this part: with competing files, a picker (the tool's best candidate checked) and Use This File; with no
   * competition (a list the tool cannot read) the check's own sentence names the file and says to add the language there,
   * and the host makes that file clickable. The pick's outcome (stored, or why not and which file to edit) is its line.
   * A titled part, not a box: it sits inside Add New Languages.
   */
  function listsPart(state, ctx) {
    const l = state.lists;
    if (!l) { return null; }
    const unclear = l.state === "unclear";
    const choices = l.choices || [];
    const picks = [];
    const body = [];
    if (unclear && choices.length) {
      // One sentence says what is wrong and what the buttons do; the check's own text would repeat the file.
      body.push(el("p", { text: t("languages.lists.pick") }));
      choices.forEach(function (c, i) { body.push(listChoice(c, i, picks, Boolean(state.busy || l.busy))); });
      const use = kit.button({ label: t(choices.length > 1 ? "languages.lists.use_many" : "languages.lists.use_one"), kind: "secondary",
        disabled: Boolean(state.busy || l.busy), onClick: function () { ctx.op("chooseLists", { files: picks.filter(Boolean) }); } });
      body.push(el("div", { class: "kit-actions" }, kit.withWhy(use, state.busy)));
    } else {
      body.push(el("p", { class: unclear ? "" : "kit-muted", text: l.text }));
    }
    const n = l.note;
    if (n) {
      body.push(el("p", { class: "lang-note", role: "status" }, [kit.status({ level: n.level, compact: true }).node, el("span", { text: n.line }),
        logButton(n.logRef, ctx)]));
    }
    body.push(kit.runSlot("lists"));
    return section("languages.lists.title", null, body);
  }

  /**
   * W11: the model each language uses (moved from the Models row menu, language first): one row per project language with
   * a flag and name and one select: the first option is the default (named), then the downloaded models. A pick is applied
   * at once and shows an Undo line in this card. With no model downloaded the card says so and links to Models; before the engine check was read it
   * says the list is not read yet (plain information, no warning).
   */
  function modelCard(state, ctx) {
    const m = state.localeModels;
    if (!state.languages.length) { return null; }
    const body = [el("p", { class: "kit-muted", text: t("languages.model.about") })];
    if (!m) {
      body.push(el("p", { class: "kit-muted", text: t("languages.model.unread") }));
    } else if (!m.models.length) {
      body.push(el("p", { class: "kit-muted", text: t("languages.model.none") }),
        el("div", { class: "kit-actions" }, [kit.button({ label: t("languages.model.open_models"), kind: "secondary", icon: "pulse",
          busyOnClick: false, onClick: function () { ctx.op("openModels"); } })]));
    } else {
      body.push(el("ul", { class: "lang-list" }, state.languages.map(function (r) {
        const key = String(r.locale).toLowerCase();
        const ownTag = m.currentTags && m.currentTags[key];
        // The first option is the default and says which model that is, so the user never has to look it up elsewhere.
        // It is selected when the language has no model of its own; choosing it clears the override.
        const defaultText = m.defaultName ? t("languages.model.default_option", { version: m.defaultName }) : t("languages.model.default_unknown");
        const known = ownTag && m.models.some(function (x) { return x.tag === ownTag; });
        const options = [el("option", { value: "", text: defaultText, selected: !ownTag })].concat(
          m.models.map(function (x) { return el("option", { value: x.tag, text: x.version, selected: x.tag === ownTag }); }));
        // A language whose own model is no longer downloaded still shows it selected, so the row never claims "Default" falsely.
        if (ownTag && !known) { options.push(el("option", { value: ownTag, text: (m.current && m.current[key]) || ownTag, selected: true })); }
        const select = el("select", { class: "lang-model-select", "aria-label": t("languages.model.pick", { language: r.name }),
          dataset: { focus: "model-" + r.locale, current: ownTag ? "own" : "default" } }, options);
        select.disabled = Boolean(state.busy);
        // Choosing applies at once (no separate button): a model sets this language's override, the Default option clears
        // it. The host answers with an Undo line in this card; if the page is not redrawn the pick is put back with a reason.
        kit.listen(select, "change", "languages model pick", function () {
          const picked = select.value;
          select.disabled = true;
          kit.optimisticUnchanged(select, function () {
            select.value = ownTag || "";
            select.disabled = Boolean(state.busy);
          });
          if (picked) { ctx.op("useModel", { locale: r.locale, tag: picked }); } else { ctx.op("defaultModel", { locale: r.locale }); }
        });
        return el("li", { class: "lang-row", dataset: { locale: r.locale } }, [
          el("div", { class: "lang-row-main" }, [kit.flag(r.locale, { name: r.name }), el("strong", { class: "lang-name", text: r.name })]), select]);
      })));
    }
    // The newest change and its Undo, right under the rows it changed (the run bar and failures open here too).
    body.push(m && m.undo ? kit.undoLine(m.undo, ctx) : null, kit.runSlot("models"));
    // A collapsible section on the shared fold, open by default; the pill counts the languages it holds. A fresh
    // Undo opens it so the outcome of a change is never hidden in a closed section.
    const fold = kit.fold({ id: "languages.model", title: t("languages.model.title"), class: "kit-card lang-fold", open: true,
      count: state.languages.length, countLabel: tp("languages.model.count", state.languages.length, { count: kit.number(state.languages.length) }),
      children: body });
    if (m && m.undo) { fold.reveal(); }
    keepOpen(fold, "languages.model");
    return fold.node;
  }

  /**
   * Changes to this project's files: a native switch, one click each way (the one-click token; without
   * one the op makes the extension say why nothing changed). Read-only projects show a plain sentence.
   * A section of the "Files, changes, commits and old project data" fold; "Every change keeps a backup." is its (i) tooltip.
   */
  function changesPart(state, ctx) {
    const p = parts();
    const sw = state.approvalSwitch;
    const readOnly = state.approval === "read_only";
    const allowed = approvalAllowed(state);
    const node = el("button", { type: "button", class: "set-switch", role: "switch", "aria-checked": String(allowed),
      "aria-label": t("languages.changes.title") },
      el("span", { class: "set-switch-track", "aria-hidden": "true" }, el("span", { class: "set-switch-thumb" })));
    // Waiting while the click is acted on, so a second click cannot race it.
    node.disabled = readOnly || Boolean(state.busy) || Boolean(sw && sw.busy);
    kit.listen(node, "click", "languages changesPart: node click", function () {
      node.disabled = true;
      // Fix: a click the host refused (or answered with a question that is then declined) sent no state that redrew
      // the switch, so it stayed disabled for good. The revert enables it again for a retry; the switch has no
      // optimistic flip (the saved state decides the thumb), so only the disabled look is undone.
      kit.optimisticUnchanged(node, function () { node.disabled = readOnly || Boolean(state.busy) || Boolean(sw && sw.busy); });
      if (sw && sw.token) { ctx.confirm(sw.token); } else { ctx.op("approveProject", null); }
    });
    // Not allowed is a warning whose fix is this switch (the fold around it shows the warning and opens by itself);
    // read-only cannot be changed, so it is plain info.
    return section("languages.changes.title", t("languages.changes.backup"), [
      el("div", { class: "set-setting-head" }, [
        el("span", { text: readOnly ? t("languages.changes.read_only") : allowed ? t("languages.changes.on") : t("languages.changes.off") }),
        readOnly ? null : el("span", { class: "set-setting-control" }, node)]),
      // The warning's fix in words beside its switch (7.11): "Not allowed" alone did not say what to do.
      state.approval === "needed" && !allowed ? el("p", { text: t("languages.changes.turn_on") }) : null,
      p.resultLine(state.approvalResult, "approval", ctx),
      kit.runSlot("approval")
    ]);
  }

  /** One text list place row: the path chosen or found, and its Change button (VS Code's picker), named by `change`. */
  function placeRow(label, chosen, found, op, change, state, ctx) {
    const value = chosen || found;
    return el("p", { class: "set-row lang-place" }, [el("span", { text: label }),
      el("code", { class: "kit-path", text: value || t("languages.files.from_project") }),
      // Said only for a path the tool found itself, so a chosen path never reads as automatic.
      !chosen && found ? el("span", { class: "kit-muted", text: t("languages.files.found") }) : null,
      // Two buttons both reading "Change…" did not say what each changes.
      state.place.canPick ? kit.withWhy(kit.button({ label: t(change), disabled: Boolean(state.busy),
        onClick: function () { ctx.op(op); } }), state.busy) : null]);
  }

  /**
   * saropa.com's page texts: "Page texts: 42 pages, 19,535 texts" and the folder of the English page files, so the
   * owner sees that the whole site was read. Plain info, no status; null for every other project.
   */
  function pageTextsLine(state) {
    const pt = state.pageTexts;
    if (!pt) { return null; }
    // One sentence per plural form of each number (style guide 3.4: no text built from fragments).
    const pages = tp("languages.pages.count", pt.pages, { count: kit.number(pt.pages) });
    const texts = tp("languages.pages.texts", pt.texts, { count: kit.number(pt.texts) });
    return el("p", { class: "set-row lang-place" }, [
      el("span", { text: t("languages.pages.line", { pages: pages, texts: texts }) }),
      el("code", { class: "kit-path", text: pt.folder })]);
  }

  /**
   * Names kept in English (owner decision 3, saropa.com support): the project's do-not-translate list. Each row has
   * its remove x; the field adds one name. A change writes the tool's copy of the settings and the Save to Project bar
   * (Languages, above) offers the write. No warning: the list is a choice, never a problem.
   */
  function dntPart(state, ctx) {
    const d = state.dnt;
    if (!d) { return null; }
    const input = el("input", { type: "text", class: "lang-input", maxlength: "200" });
    input.setAttribute("aria-label", t("languages.dnt.field"));
    input.setAttribute("placeholder", t("languages.dnt.placeholder"));
    const add = function () { ctx.op("addDnt", { term: input.value }); };
    // Enter in the field adds, as a form would.
    kit.listen(input, "keydown", "languages dntPart: input keydown", function (e) { if (e.key === "Enter") { e.preventDefault(); add(); } });
    const n = d.note;
    // A section of the "Tone and wording" fold (it was a fold of its own); the count is on its title, the
    // explanation is the (i) tooltip. `reveal` is true when a result inside must open the fold around it.
    return { reveal: Boolean(n), node: section("languages.dnt.title", t("languages.dnt.about"), [
        d.terms.length ? el("ul", { class: "lang-list" }, d.terms.map(function (term) {
          return el("li", { class: "lang-row" }, el("div", { class: "lang-row-main" }, [
            el("span", { class: "lang-name", text: term }),
            kit.iconButton("close", t("languages.dnt.remove", { name: term }), function () { ctx.op("removeDnt", { term: term }); })]));
        })) : el("p", { text: t("languages.dnt.none") }),
        el("div", { class: "kit-actions" }, [input, kit.withWhy(kit.button({ label: t("languages.dnt.add"), kind: "secondary",
          disabled: Boolean(d.busy || state.busy), onClick: add }), state.busy)]),
        n ? el("p", { class: "lang-note", role: "status" }, [kit.status({ level: n.level, compact: true }).node, el("span", { text: n.line }),
          n.undo ? kit.button({ label: t("languages.dnt.undo"), kind: "secondary", onClick: function () { ctx.op("addDnt", { term: n.undo }); } }) : null,
          logButton(n.logRef, ctx)]) : null,
        kit.runSlot("dnt")
      ], d.terms.length) };
  }

  /**
   * Format Files (translation files part): the check and format pass of the JSON language files by hand. One button (a
   * plain verb), then in the same part the verdict (what was checked, how many formatted), the next action in words, each
   * failing file with its reason and Open File, Allow Changes when the pass could only check, and the Undo line. Progress
   * is the run bar's (kit.runSlot "files"). The words come with the state, so nothing repeats here.
   */
  function formatPart(state, ctx) {
    const f = state.formatFiles;
    // No translation file found: there is nothing to check or format, and the Choose English File button is the one fix.
    if (!f || state.view === "no_files") { return null; }
    // Changes not allowed (or a read-only project): the pass cannot write, and the Allow Changes switch in the same fold is the
    // fix, so no button is drawn that could only check. The result of an earlier click stays visible with its own button.
    if (!f.result && (state.approval === "needed" || state.approval === "read_only")) { return null; }
    const r = f.result;
    const sw = state.approvalSwitch;
    const mark = r && r.level !== "neutral" ? kit.status({ level: r.level, compact: true }).node : null;
    return el("div", { class: "lang-format" }, [
      el("div", { class: "kit-actions" }, kit.withWhy(kit.button({ label: f.button, kind: "secondary", icon: "check",
        disabled: Boolean(state.busy || f.running),
        onClick: function () { ctx.op("formatFiles"); } }), state.busy)),
      r && !f.running ? el("div", { class: "lang-format-result", role: "status" }, [
        el("p", { class: "lang-note" }, [mark, el("span", { text: r.line }), logButton(r.logRef, ctx)]),
        r.next ? el("p", { class: "kit-muted", text: r.next }) : null,
        r.needsAllow ? el("div", { class: "kit-actions" }, kit.button({ label: t("kit.approval.button"), kind: "secondary",
          onClick: function () { if (sw && sw.token) { ctx.confirm(sw.token); } else { ctx.op("approveProject", null); } } })) : null,
        // The open-file button only opens the file in the editor (nothing runs), with its Copy Path twin beside it.
        r.invalid.length ? el("ul", { class: "lang-list" }, r.invalid.map(function (bad) {
          // Fix (style guide 5.2 rules 4 and 5): the opener and its Copy Path twin were two adjacent links, and it opens a
          // file in the editor; it is the default button with go-to-file now.
          return el("li", {}, [el("span", { text: bad.why }), kit.button({ copyPath: true, label: t("languages.format.open_file"), icon: "go-to-file",
            busyOnClick: false, onClick: function () { ctx.openRef(bad.ref); } })]);
        })) : null,
        r.more ? el("p", { class: "kit-muted", text: t("languages.format.more", { count: kit.number(r.more) }) }) : null,
        r.notes.map(function (n) { return el("p", { class: "kit-muted", text: n }); })
      ]) : null,
      f.undo ? kit.undoLine(f.undo, ctx) : null
    ]);
  }

  /**
   * The Translation files section: Choose File, the found candidates, the files left out of the settings and (Flutter)
   * the text list's place. Returns the node with the level of the worst warning inside it (the fold around it shows
   * that level while closed) and whether a result inside must open the fold. What the section is for is its (i)
   * tooltip; "No translation file was found" stays a visible sentence, because it is the warning's own words.
   */
  function filesSection(state, ctx) {
    const p = parts();
    const pl = state.place;
    const chosen = Boolean(pl.chosen.folder || pl.chosen.template);
    const none = state.view === "no_files";
    const source = p.sourceChoice(state, ctx);
    // Only English files the settings do not name are a warning; a named one is information (guide 7.11).
    const unnamed = p.sourceUnnamed(state);
    const unlisted = p.unlistedBlock(state, ctx);
    const node = section("languages.files.title", t("languages.files.about"), [
      none ? el("p", { class: "kit-muted", text: t("languages.files.none") }) : null,
      el("div", { class: "kit-actions" }, kit.withWhy(kit.button({ label: t("languages.files.pick"), icon: "folder-opened",
        disabled: Boolean(state.busy), onClick: function () { ctx.op("pickSource"); } }), state.busy)),
      pageTextsLine(state),
      source,
      unlisted,
      // The Flutter text list's place (UI plan 4.4c): shown with its path, found or chosen. Its explanation is the
      // (i) tooltip of its own small title.
      pl.flutter ? el("div", { class: "lang-places" }, [
        el("h3", { class: "lang-sub" }, [el("span", { text: t("languages.files.list_title") }), infoTip(t("languages.files.list_about"))]),
        placeRow(t("languages.files.folder"), pl.chosen.folder, pl.found.folder, "manifestFolder", "languages.files.change_folder", state, ctx),
        placeRow(t("languages.files.template"), pl.chosen.template, pl.found.template, "manifestTemplate", "languages.files.change_file", state, ctx),
        chosen ? el("div", { class: "kit-actions" }, kit.withWhy(kit.button({ label: t("languages.files.auto"), disabled: Boolean(state.busy),
          onClick: function () { ctx.op("manifestReset"); } }), state.busy)) : null,
        state.placeNote ? el("p", { role: "status", text: state.placeNote }) : null
      ]) : null,
      state.resultAt === "files" ? p.resultLine(state.result, "general", ctx) : null,
      formatPart(state, ctx),
      kit.runSlot("files")
    ]);
    return {
      node: node,
      // No file found, a left-out file (red) and English files nothing names are warnings; each has its button inside.
      level: none ? "attention" : unlisted ? "problem" : unnamed ? "attention" : null,
      // A Format Files result (or its Undo) must not sit in a closed fold.
      reveal: Boolean(state.placeNote || (state.resultAt === "files" && state.result) || (state.formatFiles && (state.formatFiles.result || state.formatFiles.undo)))
    };
  }

  /**
   * The tool's own folder has no settings check: Overview's neutral line and Choose Project, as a titled part of the
   * files fold (nothing to fix, so it is not in Fixes Needed). Null for every other project.
   */
  function hubSection(state, ctx) {
    if (!state.hubRepo || state.notes) { return null; }
    const holder = el("div", { class: "lang-notes" });
    parts().notesPart(state, holder, ctx);
    return flattenFolds(holder);
  }

  /**
   * The Fixes Needed section: the project check cards whose fix is a button on this page (extension texts left out of
   * the settings, literal text in package.json), drawn by Overview's builder. Absent with nothing to fix. It stays
   * while an outcome or a preview of one of its buttons is showing, so the last fix never vanishes without a word.
   */
  function fixesFold(state, ctx) {
    const notes = state.notes || [];
    const mt = state.manifestText || {};
    const shows = Boolean(state.notesResult || mt.plan || mt.result);
    if (!notes.length && !shows) { return null; }
    const holder = el("div", { class: "lang-notes" });
    parts().notesPart(state, holder, ctx);
    // Each warning with its button, for the closed header (style guide 7.22).
    const fixes = [];
    // Fix: a header button's run bar sits inside the closed section, so the click showed nothing while it ran.
    // Every header button opens the section first.
    let fold = null;
    const run = function (op, args) { openSection(fold, "languages.fixes"); ctx.op(op, args); };
    const literal = notes.filter(function (n) { return n.ruleId === "manifest.literal_string"; })[0];
    if (literal) {
      // A read-only project has no button: the sentence says to edit by hand.
      fixes.push(state.approval === "read_only" ? { text: t("overview.manifest_text.read_only") }
        : { text: literal.title || literal.detail, label: t("overview.manifest_text.fix"), busyOnClick: false,
          onClick: function () { run("previewManifestText", null); } });
    }
    const files = notes.filter(function (n) { return n.ruleId === "settings.manifest_not_listed" && n.evidence; })
      .map(function (n) { return n.evidence; });
    if (files.length > 1) {
      fixes.push({ text: t("languages.more.unlisted_many", { count: kit.number(files.length) }),
        label: t("overview.notes.add_all", { count: kit.number(files.length) }), onClick: function () { run("addAllResources", null); } });
    } else if (files.length) {
      fixes.push({ text: t("languages.more.unlisted", { file: files[0] }), label: t("overview.unlisted.add"),
        onClick: function () { run("addResource", { file: files[0], target: "notes" }); } });
    }
    const level = notes.some(function (n) { return n.level === "problem"; }) ? "problem" : notes.length ? "attention" : null;
    // A question, a preview or an outcome inside must be seen.
    const asks = Boolean(state.confirm) && state.confirmFor === "notes";
    fold = sectionFold({ id: "languages.fixes", title: t("languages.fixes.title"), level: level, fixes: fixes, count: notes.length,
      countLabel: tp("languages.more.count", notes.length, { count: kit.number(notes.length) }),
      reveal: asks || shows, children: [holder] });
    return fold.node;
  }

  /** The Regional English section: Overview's regional rows only; null when the project has none. */
  function regionalSection(state, ctx) {
    const ps = state.projectSettings;
    if (!ps || !REGIONAL_ROWS.some(function (k) { return ps[k]; })) { return null; }
    const rows = REGIONAL_ROWS.map(function (k) { return ps[k]; }).filter(Boolean);
    return {
      // A click's outcome must not sit in a closed part.
      reveal: rows.some(function (r) { return r.outcome; }),
      node: section("languages.regional.title", null,
        [flatHolder(parts().projectSettingsContent(ps, ctx, state, REGIONAL_ROWS).concat([kit.runSlot("regional")]))])
    };
  }

  /** The background runs line, read-only, with the link to the Projects page once it exists. */
  function backgroundLine(state, ctx) {
    const b = state.background;
    if (!b) { return null; }
    const words = b.included ? t("languages.background.on") : t("languages.background.off");
    return el("p", { class: "set-row lang-background" }, [el("span", { text: words }),
      b.projectsPage ? kit.button({ label: t("languages.background.change"), busyOnClick: false, onClick: function () { ctx.op("openProjects"); } })
        : el("span", { class: "kit-muted", text: t("languages.background.where") })]);
  }

  /** How this project is translated: Translate's choices with this page's ctx, as a section of the wording fold. */
  function runSection(state, ctx) {
    const s = state.runSettings;
    const ps = state.projectSettings;
    const locales = ps && ps.runLocales ? ps : null;
    if (!s && !state.background && !locales) { return null; }
    // Translate's builders read state.settings and state.confirm; this page names them runSettings.
    const choices = s ? root.SaropaTranslateParts.makeChoices(runCtx(ctx), { settings: s, confirm: state.confirm }) : null;
    // Translate's per-language reuse choice is a fold of its own there; flatHolder makes it a titled part of this section.
    const content = flatHolder((choices ? choices.content(s) : []).concat([backgroundLine(state, ctx)],
      // Languages in background runs (E3): Overview's ticks, sent as Overview's op (this project's own setup).
      // Only the row itself (the last part): the group text and held-copy note belong to the regional part.
      locales ? parts().projectSettingsContent(locales, ctx, state, RUN_ROWS).slice(-1) : [], [kit.runSlot("settings")]));
    const rows = (s ? [s.tone, s.app, s.nearby, s.format, s.cloud, s.reuse, s.reuseLocales] : []).concat(locales ? [locales.runLocales] : []).filter(Boolean);
    return {
      // An inline question or a click's outcome must not sit in a closed part.
      reveal: Boolean((choices && choices.asks()) || rows.some(function (r) { return r.outcome; })),
      node: section("languages.run.title", null, [content])
    };
  }

  /**
   * The Tone and wording fold: how the project is translated, regional English and the names kept in English. These
   * were three cards or folds; they are one closed fold with a titled section each. Null when the project has none.
   */
  function wordingFold(state, ctx) {
    // Brand words (brandWords.js, loaded before this file) follow the names kept in English they extend.
    const brands = root.SaropaBrandWords ? root.SaropaBrandWords.section(state.brands, ctx) : null;
    const parts3 = [runSection(state, ctx), regionalSection(state, ctx), dntPart(state, ctx), brands].filter(Boolean);
    if (!parts3.length) { return null; }
    const fold = kit.fold({ id: "languages.wording", title: t("languages.wording.title"), class: "kit-card lang-fold",
      // The count pill beside the title, named by its unit for a screen reader ("3 groups of choices").
      count: parts3.length, countLabel: tp("languages.wording.count", parts3.length, { count: kit.number(parts3.length) }),
      children: parts3.map(function (x) { return x.node; }) });
    // A question or an outcome inside must not sit in a closed fold.
    if (parts3.some(function (x) { return x.reveal; })) { fold.reveal(); }
    // The brand words' own status (reading, or a failed read with Check Again) shows on the closed header too.
    if (brands && brands.level) { fold.update({ level: brands.level, word: brands.word, fixes: brands.fixes }); }
    keepOpen(fold, "languages.wording");
    return fold.node;
  }

  /**
   * One Git choice as a native switch that saves on one click. It flips and says Saving at once; the redraw shows
   * the saved value. Disabled when this window cannot save (the card says so). `tip` is the choice's explanation as
   * the (i) tooltip beside its name; `note` is a state sentence that stays visible (a dependency on another choice).
   */
  function gitSwitch(key, on, label, tip, note, disabled, ctx) {
    const sw = el("button", { type: "button", class: "set-switch", role: "switch", "aria-checked": String(Boolean(on)), "aria-label": label },
      el("span", { class: "set-switch-track", "aria-hidden": "true" }, el("span", { class: "set-switch-thumb" })));
    sw.disabled = Boolean(disabled);
    const words = el("span", { class: "kit-muted", role: "status" });
    kit.listen(sw, "click", "languages gitSwitch: sw click", function () {
      sw.setAttribute("aria-checked", String(!on));
      sw.disabled = true;
      words.textContent = t("languages.git.saving");
      // Fix: a refused or unchanged save left the switch flipped and disabled with "Saving" stuck beside it; the
      // revert restores the saved value, the enabled look and the empty status, and says in the card that nothing changed.
      kit.optimisticUnchanged(sw, function () {
        sw.setAttribute("aria-checked", String(Boolean(on)));
        sw.disabled = Boolean(disabled);
        words.textContent = "";
      });
      ctx.op("gitSetting", { key: key, on: !on });
    });
    return el("div", { class: "set-setting-head lang-git-row" }, [
      el("span", { class: "lang-git-text" }, [el("span", {}, [el("span", { text: label }), tip ? infoTip(tip) : null]),
        note ? el("span", { class: "kit-muted", text: note }) : null]),
      el("span", { class: "set-setting-control" }, [words, sw])
    ]);
  }

  /** The Git section: the two choices the automatic commit after review reads. Off is the default, not a warning. */
  function gitSection(state, ctx) {
    const g = state.git;
    if (!g) { return null; }
    return section("languages.git.title", t("languages.git.history"), [
      gitSwitch("commitAfterReview", g.commitAfterReview, t("languages.git.commit"), t("languages.git.commit_about"), null, !g.canSave, ctx),
      // With the automatic commit off, push has nothing to push: that stays a visible sentence, the rest is a tooltip.
      gitSwitch("pushAfterCommit", g.pushAfterCommit, t("languages.git.push"), g.commitAfterReview ? t("languages.git.push_about") : null,
        g.commitAfterReview ? null : t("languages.git.push_needs_commit"), !g.canSave, ctx),
      // Neutral: nothing on screen can make this window save; the values are shown as they are.
      !g.canSave || g.saveFailed ? el("p", { class: "kit-muted", role: "status", text: t("languages.git.values_only") }) : null,
      kit.runSlot("git")
    ]);
  }

  /**
   * The steps after translation moved to Setup > After Translating (owner: they were never found here, in the last closed
   * card of a long page). This is one line with their count and the way there; the way there is a navigation link, so
   * it runs nothing. Not drawn while the list has not been read (nothing is known to say).
   */
  function afterSection(state, ctx) {
    const a = state.afterSteps;
    if (!a) { return null; }
    return section("languages.after_line.title", null, [
      el("p", { class: "kit-muted", text: a.total
        ? tp("languages.after_line.count", a.total, { count: kit.number(a.total), auto: kit.number(a.auto) })
        : t("languages.after_line.none") }),
      el("div", { class: "kit-actions" }, kit.button({ label: t("languages.after_line.open"), kind: "link", icon: "arrow-right",
        busyOnClick: false, onClick: function () { ctx.op("openAfter"); } }))
    ]);
  }

  /**
   * The Files, changes, commits and old project data fold: translation files, the notes about the project's settings, the
   * switch for changes to the project's files, Git, the line to After Translating and Bring In Old Project Data. It is closed in a healthy project. A warning
   * inside (no file found, a file left out, two English file sets, changes not allowed, a settings note) puts its level
   * on the closed header with a line saying to open it, and the fold opens by itself when its fix is a button here
   * (style guide 7.11: the fix is in the same section as the warning, never hidden behind a click the user must guess).
   */
  function elsewhereSection(state, ctx) {
    const n = state.notesElsewhere;
    if (!n) { return null; }
    // Neutral information (7.11): nothing on this page clears these notes, so no warning mark and no count in badges.
    // The one button goes to the page that lists them, each with its file and line.
    return section("languages.more.elsewhere_title", null, [
      el("p", { class: "kit-muted", text: tp("languages.more.elsewhere", n, { count: kit.number(n) }) }),
      el("div", { class: "kit-actions" }, kit.button({ label: t("languages.more.elsewhere_open"), kind: "link", icon: "arrow-right",
        busyOnClick: false, onClick: function () { ctx.command("saropaTranslate.openScreen", "issues"); } }))
    ]);
  }

  /**
   * The warnings of the files fold with the button that clears each, for its closed header (owner report: the closed
   * header said "Open this section for the fix", which hid the fix). Each is {text, label, onClick}; a warning that no
   * button can clear says what to do and where in its text.
   */
  function foldFixes(state, ctx, files, needsAllow, legacy) {
    const out = [];
    const pick = function () { ctx.op("pickSource"); };
    if (state.view === "no_files") {
      out.push({ text: t("languages.files.none"), label: t("languages.files.pick"), onClick: pick });
    }
    // A file that Fixes Needed already lists is that section's warning, not this one's (one fact, marked once).
    const covered = (state.notes || []).map(function (n) { return n.ruleId === "settings.manifest_not_listed" ? n.evidence : null; });
    const left = ((state.config && state.config.unlisted) || []).filter(function (f) { return covered.indexOf(f) < 0; });
    if (left.length && left.length <= 3) {
      left.forEach(function (file) {
        out.push({ text: t("languages.more.unlisted", { file: file }), label: t("overview.unlisted.add"),
          onClick: function () { ctx.op("addResource", { file: file }); } });
      });
    } else if (left.length) {
      out.push({ text: t("languages.more.unlisted_many", { count: kit.number(left.length) }) });
    }
    // Same rule as the card: the header warns only when the settings name none of the English files.
    if (parts().sourceUnnamed(state)) {
      const vscode = parts().extensionEnglish(state.config.candidates);
      out.push({ text: t(vscode ? "languages.more.source_vscode" : "languages.more.source"), label: t("languages.files.pick"), onClick: pick });
    }
    if (needsAllow) {
      const sw = state.approvalSwitch;
      out.push({ text: t("languages.changes.turn_on"), label: t("kit.approval.button"),
        onClick: function () { if (sw && sw.token) { ctx.confirm(sw.token); } else { ctx.op("approveProject", null); } } });
    }
    if (legacy && legacy.level) {
      out.push({ text: t("languages.more.legacy"), label: t("languages.legacy.pick"),
        onClick: function () { ctx.op("legacyPick"); } });
    }
    return out;
  }

  function filesFold(state, ctx) {
    const files = filesSection(state, ctx);
    // Not allowed (and not read-only) is a warning; its fix is the switch in the changes section.
    const needsAllow = state.approval === "needed" && !approvalAllowed(state);
    // Old project data is a section here, so its warning rides this fold's header like every other section's.
    const legacy = legacySection(state, ctx, Boolean(files.level || needsAllow));
    const levels = [files.level, needsAllow ? "attention" : null, legacy ? legacy.level : null];
    const level = levels.indexOf("problem") >= 0 ? "problem" : levels.indexOf("attention") >= 0 ? "attention" : null;
    // Opens by itself while a fix button here is waiting for a click.
    const wantOpen = Boolean(files.level || needsAllow);
    // Fix (owner report): a closed header said "Open this section for the fix", which hid the fix. A closed section now
    // shows each warning's reason and its button on the header; an open one has them inside (the CSS hides these).
    const chosen = kit.foldChoice("languages.files");
    const fixes = level ? foldFixes(state, ctx, files, needsAllow, legacy) : [];
    const todo = fixes.length;
    const fold = kit.fold({ id: "languages.files", title: t("languages.more.title"), class: "kit-card lang-fold",
      level: level, fixes: (chosen === undefined ? wantOpen : chosen) ? [] : fixes,
      // The count pill (style guide 7.17): how many things the section holds to fix; 0 is shown as "0 things to fix", never hidden,
      // so a healthy project's closed header still carries its pill.
      count: todo, countLabel: tp("languages.more.count", todo, { count: kit.number(todo) }),
      open: wantOpen,
      // Closing it by hand redraws nothing, so the header's fixes follow each open and close (as in sectionFold).
      onToggle: function (open) { fold.update({ fixes: open ? [] : fixes }); },
      children: [files.node, hubSection(state, ctx), elsewhereSection(state, ctx), changesPart(state, ctx), gitSection(state, ctx),
        afterSection(state, ctx), legacy ? legacy.node : null] });
    // A result or a question inside must not sit in a closed part.
    if (files.reveal || (legacy && legacy.reveal)) { fold.reveal(); }
    keepOpen(fold, "languages.files");
    // "Change these on Setup > Languages" for the Git choices lands here.
    if (focused(state, "git")) { openSection(fold, "languages.files"); }
    return fold.node;
  }

  /**
   * A failed check, with what failed, Open Log and Try Again. `kept` says whether an older list is shown under it.
   * Fix: it was one muted line with no reason, no log and nothing to click.
   */
  function failedCard(state, ctx, kept) {
    const error = state.error || {};
    const words = kit.causeProps(error, ctx, { line: t(kept ? "languages.failed" : "languages.failed_none"), fix: t("languages.failed_fix") });
    // The tool's own reason, when no known cause already words the failure.
    return kit.failure(Object.assign(words, { reason: words.reason || (error.cause ? null : error.line || null), log: error.log,
      onOpenLog: error.logRef ? function () { ctx.openRef(error.logRef); } : null,
      retry: { label: t("languages.try_again"), onClick: function () { ctx.send({ type: "refresh" }); } } }));
  }

  // Which groups of skipped entries show their examples ("kind|status|reason"): kept here so a redraw does not close them.
  const shownExamples = {};

  /** One sentence made of the tool's what, why and do (each already a whole plain sentence). */
  function threeSentences(w) {
    return [w.what, w.why, w.do].filter(Boolean).join(" ");
  }

  /** A line with its marker and optional buttons; no marker for plain information. */
  function legacyLine(level, text, actions) {
    return el("p", { class: "lang-note", role: "status" }, [level ? kit.status({ level: level, compact: true }).node : null,
      el("span", { text: text }), actions || null]);
  }

  /** One file of a kind: its path (a link), and for a file that is not usable the tool's what, why and do beside it. */
  function legacyFile(f) {
    return el("li", {}, [el("span", { text: f.path }),
      f.words ? el("span", { class: "kit-muted", text: " " + threeSentences(f.words) }) : null]);
  }

  /** One group of skipped or unreadable entries: the three sentences, and its examples behind a toggle. */
  function legacyGroup(kindId, g, ctx) {
    const key = kindId + "|" + g.status + "|" + g.what;
    // `let`: the toggle flips it, so a click can show the examples again after hiding them without a redraw.
    let open = Boolean(shownExamples[key]);
    const list = g.examples.length ? el("ul", { class: "lang-legacy-examples", hidden: !open },
      g.examples.map(function (x) { return el("li", { text: x }); })) : null;
    const toggle = list ? kit.button({ label: t(open ? "languages.legacy.hide_examples" : "languages.legacy.show_examples"),
      kind: "link", busyOnClick: false, onClick: function () {
        // Kept by group, so a redraw of the page (any new state) leaves the examples as the person left them.
        shownExamples[key] = !open;
        list.hidden = open;
        // The button's own label span (kit.button), found without a selector.
        const label = Array.prototype.filter.call(toggle.children, function (c) { return String(c.className || "").indexOf("btn-label") >= 0; })[0];
        if (label) { label.textContent = t(open ? "languages.legacy.show_examples" : "languages.legacy.hide_examples"); }
        open = !open;
        toggle.setAttribute("aria-expanded", String(open));
      } }) : null;
    if (toggle) { toggle.setAttribute("aria-expanded", String(open)); }
    return el("li", {}, [el("span", { text: tp("languages.legacy.group", g.count, { count: kit.number(g.count) }) + " " + threeSentences(g) }),
      toggle, list]);
  }

  /** The marker level of a kind's row: only a file the kind needs and cannot use is a warning. */
  function legacyLevel(k) {
    if (k.blocked || k.state === "unreadable") { return "problem"; }
    if (k.state === "partial" && k.files.some(function (f) { return f.state !== "found" && f.required; })) { return "attention"; }
    if (k.state === "missing" || k.state === "empty") { return "neutral"; }
    return "ok";
  }

  /** One kind of the old project: what it brings in, where it goes, its files, its counts and its own buttons. */
  function legacyRow(k, L, ctx) {
    const busy = Boolean(L.busy);
    const counts = k.counts ? t("languages.legacy.counts", { add: kit.number(k.counts.add), already: kit.number(k.counts.already),
      skipped: kit.number(k.counts.skipped), unreadable: kit.number(k.counts.unreadable) }) : null;
    const blocked = k.applyBlocked;
    return el("li", { class: "lang-legacy-row" }, [
      el("p", { class: "lang-legacy-head" }, [kit.status({ level: legacyLevel(k), compact: true }).node,
        el("span", { class: "lang-name", text: k.title }),
        el("span", { class: "kit-muted", text: " " + t("languages.legacy.state." + k.state) })]),
      // Two lines of their own: the tool's texts carry no closing punctuation this screen could rely on.
      el("p", { text: t("languages.legacy.brings", { brings: k.brings }) }),
      el("p", { text: t("languages.legacy.goes", { destination: k.destination }) }),
      el("p", { class: "kit-muted", text: k.summary }),
      k.files.length ? el("ul", { class: "lang-legacy-files" }, k.files.map(legacyFile)) : null,
      // A kind that cannot run: the tool's what, why and do, which says what to do (the fix is that sentence).
      k.blocked ? legacyLine("problem", threeSentences(k.blocked)) : null,
      counts ? el("p", { text: counts }) : null,
      k.groups.length ? el("ul", { class: "lang-legacy-groups" }, k.groups.map(function (g) { return legacyGroup(k.id, g, ctx); })) : null,
      // Preview works but writing would not: not approved is cleared by Allow Changes in this fold; the others by the sentence.
      blocked ? legacyLine(blocked.approval ? "attention" : "problem", threeSentences(blocked)) : null,
      k.applied ? legacyLine("ok", tp("languages.legacy.applied", k.written, { count: kit.number(k.written) })) : null,
      k.corrections && !L.needsApproval ? legacyLine(null, t("languages.legacy.corrections", { file: k.corrections.file }),
        kit.button({ label: t("languages.legacy.import_corrections"), kind: "secondary", busyOnClick: false, disabled: busy,
          onClick: function () { ctx.op("legacyCorrections"); } })) : null,
      el("div", { class: "kit-actions" }, [
        k.canPreview ? kit.button({ label: t("languages.legacy.preview"), kind: "secondary", busyOnClick: false, disabled: busy,
          onClick: function () { ctx.op("legacyPreview", { kind: k.id }); } }) : null,
        k.canApply ? kit.button({ label: t("languages.legacy.apply"), kind: "secondary", busyOnClick: false, disabled: busy,
          onClick: function () { ctx.op("legacyApply", { kind: k.id }); } }) : null])
    ]);
  }

  /**
   * Bring In Old Project Data (legacy-import.v1): a flat section of the "Files, changes, commits and old project data"
   * fold (it was a fold of its own; one more closed header broke the page's control budget). Choose the old project's
   * folder, read what each kind of its data would bring in, preview, then bring it in after an inline question, with an
   * Undo per backup run. Returns the node with the level of its warning (the fold around it shows that level while
   * closed) and whether a question or result inside must open the fold. Every warning has its fix in the same row or
   * line (style guide 7.11). Null when the project has no legacy state.
   */
  function legacySection(state, ctx, defer) {
    const L = state.legacy;
    if (!L) { return null; }
    // The fold is open on its own for a fix (no file, changes not allowed, a note): the page's control budget has no room
    // for one more button beside that fix, so the import waits as one plain line (no warning) until the fix is done.
    // Nothing is lost: once the fix clears, the fold is closed again and the full section is back. A picked folder, a
    // question, a note or an Undo line in progress always shows in full, so work already started is never hidden.
    if (defer && !L.source && !L.undos.length && !L.note && !(state.confirm && L.pending !== null)) {
      return { node: section("languages.legacy.title", null, [el("p", { class: "kit-muted", text: t("languages.legacy.wait") })]),
        level: null, reveal: false };
    }
    const busy = Boolean(L.busy);
    const asking = Boolean(state.confirm) && L.pending !== null;
    const pick = kit.button({ label: t("languages.legacy.pick"), kind: "secondary", icon: "folder-opened", busyOnClick: false,
      disabled: busy || !L.canPick, onClick: function () { ctx.op("legacyPick"); } });
    const previewAll = L.canPreviewAll ? kit.button({ label: t("languages.legacy.preview_all"), kind: "secondary", busyOnClick: false,
      disabled: busy, onClick: function () { ctx.op("legacyPreview"); } }) : null;
    const applyAll = L.canApplyAll ? kit.button({ label: t("languages.legacy.apply_all"), kind: "secondary", busyOnClick: false,
      disabled: busy, onClick: function () { ctx.op("legacyApply"); } }) : null;
    const n = L.note;
    const level = L.busy ? "checking" : L.attention ? "attention" : null;
    const node = section("languages.legacy.title", null, [
        el("p", { class: "kit-muted", text: t("languages.legacy.about") }),
        L.source ? el("p", {}, [el("span", { class: "kit-muted", text: t("languages.legacy.source") + " " }), el("span", { text: L.source })]) : null,
        L.kinds.length ? el("ul", { class: "lang-legacy-list" }, L.kinds.map(function (k) { return legacyRow(k, L, ctx); })) : null,
        L.summary ? el("p", { text: L.summary }) : null,
        // The settings kinds change only the tool's copy: the existing Save to Project bar writes the project's file.
        L.needsSave ? el("p", { class: "kit-muted", text: t("languages.legacy.needs_save") }) : null,
        L.needsApproval ? [kit.approvalLine({ state: "needed", text: t("languages.legacy.approve"), primary: false,
          switch: L.approvalSwitch || null, onSwitch: function (token) { ctx.confirm(token); }, onAllow: function () { ctx.op("legacyApprove"); } }),
        L.approvalNote ? legacyLine("attention", L.approvalNote.text, logButton(L.approvalNote.logRef, ctx)) : null] : null,
        // A failed read or write: what failed and why is the tool's sentence; what to do is the next sentence and its buttons.
        n ? legacyLine(n.tone === "problem" ? "problem" : null, n.tone === "problem"
          ? n.line + " " + t(n.logRef ? "languages.legacy.failed_log_fix" : "languages.legacy.failed_fix") : n.line,
          n.tone === "problem" ? [logButton(n.logRef, ctx), L.source ? kit.button({ label: t("languages.legacy.again"), kind: "secondary",
            busyOnClick: false, onClick: function () { ctx.op("legacyList"); } }) : null] : null) : null,
        asking ? ctx.confirmBar({ id: state.confirm.id, text: state.confirm.text, label: state.confirm.action }) : null,
        el("div", { class: "kit-actions" }, [pick, previewAll, applyAll]),
        L.undos.map(function (u) { return kit.undoLine(u.line, ctx); }),
        kit.runSlot("legacy")
    ]);
    // A question, a result or a warning inside must not sit in a closed fold (the caller opens the fold around it).
    return { node: node, level: L.attention && !L.busy ? "attention" : null,
      reveal: Boolean(asking || n || L.undos.length || L.needsApproval) };
  }

  /** The whole page for one state. */
  function draw(state, ctx) {
    if (state.view === "first_check") {
      return [kit.firstCheck("list", null).node];
    }
    if (state.view === "unavailable") {
      return [unavailableCard(state, ctx)];
    }
    const failed = state.view === "failed" && Boolean(state.error);
    // A first check that failed has no list: a headline or card saying "no language" would be false.
    const unread = failed && !state.languages.length;
    return [
      unread ? null : headline(state, ctx),
      // A failed check keeps the last good list under its card, which says the list may be old.
      failed ? failedCard(state, ctx, !unread) : null,
      unread ? null : selectedFold(state, ctx),
      unread ? null : addFold(state, ctx),
      // Outside every section: it covers each unsaved change on the page (languages, English file, list, tone, names).
      unread ? null : parts().saveBar(state, ctx),
      // Drawn even with no list after a failed check: these fixes come from the settings, not from the check, and
      // the section is absent by itself when there is nothing to fix.
      fixesFold(state, ctx),
      // W11: the model each language uses.
      unread ? null : modelCard(state, ctx),
      // Two more closed folds hold everything else (old project data is a section of the first) (density limit); each
      // says on its own header when a fix waits inside.
      filesFold(state, ctx),
      wordingFold(state, ctx)
    ];
  }

  root.SaropaScreen.register("languages", {
    /** Called once: the tab's region. */
    mount: function (node) {
      holder = el("div", { class: "kit-tab lang", role: "region", "aria-label": t("languages.aria") });
      body = el("div", { class: "lang-body" });
      holder.appendChild(body);
      node.appendChild(holder);
    },

    /**
     * A new state: the page is redrawn whole, but only when the state changed, so an unrelated refresh does
     * not close an open pick list or wipe a word being typed in a regional list.
     */
    update: function (state, ctx) {
      if (!body) { return; }
      const key = JSON.stringify(state);
      if (key === lastKey) { return; }
      lastKey = key;
      body.replaceChildren();
      kit.append(body, draw(state, ctx));
      useFocus(state, ctx);
      // One "waits for the run" line per card, however many controls wait (the host pass does the same later).
      kit.settleWhy(body);
    },

    /** The tab is going away. */
    destroy: function () {
      if (holder) { holder.remove(); }
      holder = body = null;
      lastKey = null;
      focusSeen = null;
    }
  });
})(typeof window !== "undefined" ? window : globalThis);
