/*
 * Setup > Languages (UI plan 4.3a, work item 6a): the one page for the open project's own setup.
 *
 * Parts, in order:
 *   1. Headline: "{project}: translated into {k} languages", with Translate {n} Texts (opens Translate).
 *   2. Languages: one row per language (flag, name, code, share translated, plural checks, remove x), Add a Language,
 *      and the Save to Project bar. Removing runs on its click and the row offers Undo (plan 9.8).
 *   3. Changes to this project's files: a native switch, Allowed / Not allowed, "Every change keeps a backup."
 *   4. Translation files: a fold, open only when no file was found. Choose File, the found candidates, the
 *      files left out of the settings, and (Flutter) the text list's folder and English file with Change.
 *      For saropa.com, "Page texts: N pages, N texts" with the folder of the English page files (plain info).
 *   4b. Names kept in English: a fold, closed, with the count. One row per name with its remove x, a field and
 *      Add Name (owner decision 3, saropa.com support). A removal's line offers Undo. No warning: it is a choice.
 *   5. Regional English and varieties: a fold, closed.
 *   6. How this project is translated: a fold, closed, no status marker. Its languages in background runs
 *      are editable; whether the project is in background runs at all is read-only here (owner ruling: set
 *      on the tool-wide Projects page).
 *   7. Git: "After review, commit the translation files" and "Push after committing", both Off by default
 *      (UI plan 9.1; moved from Translate > Finish, which shows them read-only).
 *   8. After translating: one line with the count of the project's steps and a link to Setup > After Translating, where
 *      the steps are (they were the last closed card of this page, and nobody found them).
 *
 * The add pick list, the file choice, the save bar and the regional choices are Overview's builders
 * (root.SaropaOverviewParts); the run choices are Translate's (root.SaropaTranslateParts). Their ops reach
 * the same actions through the Languages controller (extension/src/screens/tabs/languages.ts).
 *
 * Warnings on this page and their fix, in the same part (style guide 7.11):
 *   - no languages yet: Add a Language (the list's blue button);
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

  /** A fixed card with a title; `level` gives its one status marker, none when null. */
  function card(title, level, children) {
    const node = el("div", { class: "kit-card lang-card" }, [
      el("h2", { class: "kit-headline-title" }, [el("span", { text: title }), level ? kit.status({ level: level, compact: true }).node : null])
    ].concat(children));
    return level ? kit.statusFrame(node, level) : node;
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

  /** A subsection's title inside a section: smaller than the section's own, so it reads as part of it. */
  function subheading(key) {
    return el("h3", { class: "lang-sub", text: t(key) });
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
   * checks gets one green check icon, its words in the tooltip and for screen readers. A missing check is
   * spelled out in muted text with no warning icon: no button can add a rule for a language, so it is neutral
   * info (style guide 7.11). Nothing is drawn when the tool did not say (an older tool).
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
    return el("span", { class: "kit-muted lang-checks", title: t("languages.row.checks.why"), text: t(key) });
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
      ? kit.button({ label: t("languages.row.add_to_list"), disabled: row.busy || state.busy,
        onClick: function () { ctx.op("addToList", { locale: row.locale }); } })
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
      state.fromDefaults ? el("div", { class: "kit-actions" }, kit.button({ label: t("languages.defaults.keep"), kind: "secondary",
        disabled: Boolean(state.busy), onClick: function () { ctx.op("keepDefaults"); } })) : null,
      n ? el("p", { class: "lang-note", role: "status" }, [kit.status({ level: n.level, compact: true }).node, el("span", { text: n.line })]) : null
    ]);
  }

  /** The Languages part: the rows, Add a Language, and the Save to Project bar. */
  function languagesPart(state, ctx) {
    const p = parts();
    const rows = state.languages;
    // With no language yet, Add is the next step and the tab's one primary (the headline has none then).
    // Not while an inline question is open: its bar's action is the primary then (one blue button per tab).
    const add = state.config ? p.addLanguage(state, ctx, rows.length === 0 && !state.confirm) : null;
    // Fix (7.11): before the settings were read the card warned "No language is chosen" with no Add button.
    // It warns only when Add is there to clear it; until then it says the list is not read, as plain text.
    const empty = state.config ? t("languages.list.none") : t("languages.list.unread");
    return card(t("languages.list.title"), rows.length || !add ? null : "attention", [
      rows.length ? el("ul", { class: "lang-list" }, rows.map(function (r) { return languageRow(r, state, ctx); }))
        : el("p", { text: empty }),
      defaultsLine(state, ctx),
      add,
      state.resultAt === "list" ? p.resultLine(state.result, "general", ctx) : null,
      kit.runSlot("list"),
      p.saveBar(state, ctx)
    ]);
  }

  /**
   * Changes to this project's files: a native switch, one click each way (the one-click token; without
   * one the op makes the extension say why nothing changed). Read-only projects show a plain sentence.
   */
  function changesPart(state, ctx) {
    const p = parts();
    const sw = state.approvalSwitch;
    const readOnly = state.approval === "read_only";
    const allowed = sw ? sw.allowed : state.approval === "ok_or_unknown";
    const node = el("button", { type: "button", class: "set-switch", role: "switch", "aria-checked": String(allowed),
      "aria-label": t("languages.changes.title") },
      el("span", { class: "set-switch-track", "aria-hidden": "true" }, el("span", { class: "set-switch-thumb" })));
    // Waiting while the click is acted on, so a second click cannot race it.
    node.disabled = readOnly || Boolean(state.busy) || Boolean(sw && sw.busy);
    node.addEventListener("click", function () {
      node.disabled = true;
      if (sw && sw.token) { ctx.confirm(sw.token); } else { ctx.op("approveProject", null); }
    });
    // Not allowed is a warning whose fix is this switch; read-only cannot be changed, so it is plain info.
    const level = state.approval === "needed" ? "attention" : null;
    return card(t("languages.changes.title"), level, [
      el("div", { class: "set-setting-head" }, [
        el("span", { text: readOnly ? t("languages.changes.read_only") : allowed ? t("languages.changes.on") : t("languages.changes.off") }),
        readOnly ? null : el("span", { class: "set-setting-control" }, node)]),
      el("p", { class: "kit-muted", text: t("languages.changes.backup") }),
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
      el("code", { class: "kit-path", text: value || t("languages.files.not_found") }),
      // Said only for a path the tool found itself, so a chosen path never reads as automatic.
      !chosen && found ? el("span", { class: "kit-muted", text: t("languages.files.found") }) : null,
      // Two buttons both reading "Change…" did not say what each changes.
      state.place.canPick ? kit.button({ label: t(change), disabled: Boolean(state.busy),
        onClick: function () { ctx.op(op); } }) : null]);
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
    input.addEventListener("keydown", function (e) { if (e.key === "Enter") { e.preventDefault(); add(); } });
    const n = d.note;
    const fold = kit.fold({ id: "languages.dnt", title: t("languages.dnt.title"), class: "kit-card lang-fold",
      count: d.terms.length,
      children: [
        el("p", { class: "kit-muted", text: t("languages.dnt.about") }),
        d.terms.length ? el("ul", { class: "lang-list" }, d.terms.map(function (term) {
          return el("li", { class: "lang-row" }, el("div", { class: "lang-row-main" }, [
            el("span", { class: "lang-name", text: term }),
            kit.iconButton("close", t("languages.dnt.remove", { name: term }), function () { ctx.op("removeDnt", { term: term }); })]));
        })) : el("p", { text: t("languages.dnt.none") }),
        el("div", { class: "kit-actions" }, [input, kit.button({ label: t("languages.dnt.add"), kind: "secondary",
          disabled: Boolean(d.busy || state.busy), onClick: add })]),
        n ? el("p", { class: "lang-note", role: "status" }, [kit.status({ level: n.level, compact: true }).node, el("span", { text: n.line }),
          n.undo ? kit.button({ label: t("languages.dnt.undo"), kind: "secondary", onClick: function () { ctx.op("addDnt", { term: n.undo }); } }) : null]) : null,
        kit.runSlot("dnt")
      ] });
    // A result inside must not sit in a closed part.
    if (n) { fold.reveal(); }
    return fold.node;
  }

  /** The Translation files part: open only when no file was found, so a working setup stays out of the way. */
  function filesPart(state, ctx) {
    const p = parts();
    const pl = state.place;
    const chosen = Boolean(pl.chosen.folder || pl.chosen.template);
    const none = state.view === "no_files";
    const fold = kit.fold({ id: "languages.files", title: t("languages.files.title"), class: "kit-card lang-fold",
      // No file found is a warning; Choose File… inside clears it.
      level: none ? "attention" : null, open: none,
      children: [
        el("p", { class: "kit-muted", text: none ? t("languages.files.none") : t("languages.files.about") }),
        el("div", { class: "kit-actions" }, kit.button({ label: t("languages.files.pick"), icon: "folder-opened",
          disabled: Boolean(state.busy), onClick: function () { ctx.op("pickSource"); } })),
        pageTextsLine(state),
        p.sourceChoice(state, ctx),
        p.unlistedBlock(state, ctx),
        // The Flutter text list's place (UI plan 4.4c): shown with its path, found or chosen.
        pl.flutter ? el("div", { class: "lang-places" }, [
          subheading("languages.files.list_title"),
          el("p", { class: "kit-muted", text: t("languages.files.list_about") }),
          placeRow(t("languages.files.folder"), pl.chosen.folder, pl.found.folder, "manifestFolder", "languages.files.change_folder", state, ctx),
          placeRow(t("languages.files.template"), pl.chosen.template, pl.found.template, "manifestTemplate", "languages.files.change_file", state, ctx),
          chosen ? el("div", { class: "kit-actions" }, kit.button({ label: t("languages.files.auto"), disabled: Boolean(state.busy),
            onClick: function () { ctx.op("manifestReset"); } })) : null,
          state.placeNote ? el("p", { role: "status", text: state.placeNote }) : null
        ]) : null,
        state.resultAt === "files" ? p.resultLine(state.result, "general", ctx) : null,
        kit.runSlot("files")
      ] });
    // A result inside must not sit in a closed part.
    if (state.placeNote || (state.resultAt === "files" && state.result)) { fold.reveal(); }
    return fold.node;
  }

  /**
   * W9: the project settings notes, moved here from Overview: the notes about this project's settings and files with
   * their fixes (Add to Settings, Add All, Fix Literal Text), or the neutral line on the tool's own folder. Drawn by
   * Overview's builder; null when there are none to show (the gear option can hide them).
   */
  function notesPart(state, ctx) {
    // Nothing to draw without notes and off the tool's own folder (the builder would draw nothing either).
    if (!state.notes && !state.hubRepo) { return null; }
    const holder = el("div", { class: "lang-notes" });
    parts().notesPart(state, holder, ctx);
    return holder;
  }

  /** The Regional English part: Overview's regional rows only; null when the project has none. */
  function regionalPart(state, ctx) {
    const ps = state.projectSettings;
    if (!ps || !REGIONAL_ROWS.some(function (k) { return ps[k]; })) { return null; }
    const fold = kit.fold({ id: "languages.regional", title: t("languages.regional.title"), class: "kit-card lang-fold",
      children: parts().projectSettingsContent(ps, ctx, state, REGIONAL_ROWS).concat([kit.runSlot("regional")]) });
    const rows = REGIONAL_ROWS.map(function (k) { return ps[k]; }).filter(Boolean);
    // A click's outcome must not sit in a closed part.
    if (rows.some(function (r) { return r.outcome; })) { fold.reveal(); }
    return fold.node;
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

  /** How this project is translated: Translate's choices with this page's ctx; no status marker (4.3a). */
  function runPart(state, ctx) {
    const s = state.runSettings;
    const ps = state.projectSettings;
    const locales = ps && ps.runLocales ? ps : null;
    if (!s && !state.background && !locales) { return null; }
    // Translate's builders read state.settings and state.confirm; this page names them runSettings.
    const choices = s ? root.SaropaTranslateParts.makeChoices(runCtx(ctx), { settings: s, confirm: state.confirm }) : null;
    const fold = kit.fold({ id: "languages.run", title: t("languages.run.title"), class: "kit-card lang-fold",
      children: (choices ? choices.content(s) : []).concat([backgroundLine(state, ctx)],
        // Languages in background runs (E3): Overview's ticks, sent as Overview's op (this project's own setup).
        // Only the row itself (the last part): the group text and held-copy note belong to the regional part.
        locales ? parts().projectSettingsContent(locales, ctx, state, RUN_ROWS).slice(-1) : [], [kit.runSlot("settings")]) });
    const rows = (s ? [s.tone, s.app, s.nearby, s.cloud, s.reuse, s.reuseLocales] : []).concat(locales ? [locales.runLocales] : []).filter(Boolean);
    // An inline question or a click's outcome must not sit in a closed part.
    if ((choices && choices.asks()) || rows.some(function (r) { return r.outcome; })) { fold.reveal(); }
    return fold.node;
  }

  /**
   * One Git choice as a native switch that saves on one click. It flips and says Saving at once; the redraw shows
   * the saved value. Disabled when this window cannot save (the card says so).
   */
  function gitSwitch(key, on, label, about, disabled, ctx) {
    const sw = el("button", { type: "button", class: "set-switch", role: "switch", "aria-checked": String(Boolean(on)), "aria-label": label },
      el("span", { class: "set-switch-track", "aria-hidden": "true" }, el("span", { class: "set-switch-thumb" })));
    sw.disabled = Boolean(disabled);
    const words = el("span", { class: "kit-muted", role: "status" });
    sw.addEventListener("click", function () {
      sw.setAttribute("aria-checked", String(!on));
      sw.disabled = true;
      words.textContent = t("languages.git.saving");
      ctx.op("gitSetting", { key: key, on: !on });
    });
    return el("div", { class: "set-setting-head lang-git-row" }, [
      el("span", { class: "lang-git-text" }, [el("span", { text: label }), el("span", { class: "kit-muted", text: about })]),
      el("span", { class: "set-setting-control" }, [words, sw])
    ]);
  }

  /** The Git card: the two choices the automatic commit after review reads. Off is the default, not a warning. */
  function gitPart(state, ctx) {
    const g = state.git;
    if (!g) { return null; }
    return card(t("languages.git.title"), null, [
      gitSwitch("commitAfterReview", g.commitAfterReview, t("languages.git.commit"), t("languages.git.commit_about"), !g.canSave, ctx),
      gitSwitch("pushAfterCommit", g.pushAfterCommit, t("languages.git.push"),
        g.commitAfterReview ? t("languages.git.push_about") : t("languages.git.push_needs_commit"), !g.canSave, ctx),
      el("p", { class: "kit-muted", text: t("languages.git.history") }),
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
  function afterPointer(state, ctx) {
    const a = state.afterSteps;
    if (!a) { return null; }
    return card(t("languages.after_line.title"), null, [
      el("p", { class: "kit-muted", text: a.total
        ? tp("languages.after_line.count", a.total, { count: kit.number(a.total), auto: kit.number(a.auto) })
        : t("languages.after_line.none") }),
      el("div", { class: "kit-actions" }, kit.button({ label: t("languages.after_line.open"), kind: "link", icon: "arrow-right",
        busyOnClick: false, onClick: function () { ctx.op("openAfter"); } }))
    ]);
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
      unread ? null : languagesPart(state, ctx),
      changesPart(state, ctx),
      filesPart(state, ctx),
      dntPart(state, ctx),
      notesPart(state, ctx),
      regionalPart(state, ctx),
      runPart(state, ctx),
      gitPart(state, ctx),
      afterPointer(state, ctx)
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
    },

    /** The tab is going away. */
    destroy: function () {
      if (holder) { holder.remove(); }
      holder = body = null;
      lastKey = null;
    }
  });
})(typeof window !== "undefined" ? window : globalThis);
