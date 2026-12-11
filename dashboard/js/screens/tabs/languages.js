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
 *   8. After translation finishes (UI plan 9.6): the project's own steps, each with its command, Allow Step,
 *      "Run automatically after a run: Off / On" (Off by default), Run Now, its last result and Open Log; Add a
 *      preset (Saropa Contacts' upload) or a step by name and command; Remove asks first. Project scripts (18b):
 *      a step may be a Python file in the project with its inputs, a working folder, the Python version it needs and
 *      when it runs (after, before, as a check, only when clicked); each has a Python list (installs found with
 *      their versions, the default, Browse…). Edit fills the form with a step.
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
 *   - steps after translation: a failed read or a list problem has Check Again; a step changed since it was allowed
 *     has Allow Step; the last automatic run failed: Run Now on the step (or Open Finish for a failed Git step);
 *     a step change waiting for Save to Project is neutral and names the save bar above; a script's Python that is
 *     gone or does not meet its version need: the script's Python list beside the line (choose another, or Browse…).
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

  /** One result line with its marker, and Open Log when the act left one. */
  function afterNote(n, ctx) {
    if (!n) { return null; }
    return el("p", { class: "lang-note", role: "status" }, [kit.status({ level: n.level, compact: true }).node, el("span", { text: n.line }),
      n.logRef ? kit.button({ label: t("kit.run.open_log"), kind: "secondary", busyOnClick: false,
        onClick: function () { ctx.openRef(n.logRef); } }) : null]);
  }

  /** The open question's bar, in the card that asked it. */
  function afterBar(state, asking, ctx) {
    const c = state.confirm;
    return asking && c ? ctx.confirmBar({ id: c.id, text: c.text, label: c.action }) : null;
  }

  /**
   * One step's switch "Run automatically after a run". On -> Off needs no click consent (an op). Off -> On uses the
   * step's one-click token when it can be undone, else asks first (the controller shows the note).
   */
  function autoSwitch(step, state, ctx) {
    const sw = el("button", { type: "button", class: "set-switch", role: "switch", "aria-checked": String(step.auto),
      "aria-label": t("languages.after.auto_name", { step: step.name }) },
      el("span", { class: "set-switch-track", "aria-hidden": "true" }, el("span", { class: "set-switch-thumb" })));
    sw.disabled = Boolean(state.busy);
    sw.addEventListener("click", function () {
      sw.disabled = true;
      if (step.auto) { ctx.op("afterAuto", { name: step.name, on: false }); }
      else if (step.autoToken) { ctx.confirm(step.autoToken); }
      else { ctx.op("afterAuto", { name: step.name, on: true }); }
    });
    // 18b: a step set to run before a translation run says before; after and check steps both run after one.
    const before = step.when === "before";
    sw.setAttribute("aria-label", t(before ? "languages.after.auto_before_name" : "languages.after.auto_name", { step: step.name }));
    return el("div", { class: "set-setting-head lang-git-row" }, [
      el("span", { class: "lang-git-text" }, [el("span", { text: t(before ? "languages.after.auto_before" : "languages.after.auto") }),
        el("span", { class: "kit-muted", text: t(step.auto ? "languages.after.auto_on" : "languages.after.auto_off") })]),
      el("span", { class: "set-setting-control" }, sw)]);
  }

  /**
   * A project script's Python (18b): a native list of the installs found (version and path), the default and
   * Browse…, then the version problem with its fix, which is this same list. Picking a path asks first in the card.
   */
  function pythonRow(step, state, ctx) {
    if (step.kind !== "script" || !step.python) { return null; }
    const pick = el("select", { class: "lang-select", "aria-label": t("languages.after.python_name", { step: step.name }) },
      step.pythons.map(function (o) { return el("option", { value: o.value, text: o.label }); }));
    const chosen = step.pythons.filter(function (o) { return o.selected; })[0];
    pick.value = chosen ? chosen.value : "default";
    pick.disabled = Boolean(state.busy) || (step.asking && Boolean(state.confirm));
    pick.addEventListener("change", function () {
      const value = pick.value;
      pick.disabled = true;
      ctx.op("afterPython", { name: step.name, choice: value });
    });
    const p = step.python;
    return [
      el("label", { class: "lang-field" }, [el("span", { text: t("languages.after.python") }), pick]),
      // Only a problem is marked; its fix is the list just above (choose another Python).
      !p.ok ? el("p", { class: "lang-note", role: "status" }, [kit.status({ level: "attention", compact: true }).node,
        el("span", { text: p.problem_text || t("languages.after.python_problem") })]) : null,
      step.requiresPython ? el("p", { class: "kit-muted", text: t("languages.after.python_needs", { requires: step.requiresPython }) }) : null
    ];
  }

  /** When the step runs by itself, and in which folder, as plain text (they are edited with Edit Step). */
  function whenLine(step) {
    const where = step.cwd ? t("languages.after.in_folder", { folder: step.cwd }) : null;
    return el("p", { class: "kit-muted" }, [t("languages.after.when." + (step.when || "after")), where ? " " + where : null]);
  }

  /** One step: its command, whether it may run here, its automatic switch, Run Now, the last result and Remove. */
  function stepCard(step, state, ctx) {
    const a = state.afterRun;
    const asking = step.asking && Boolean(state.confirm);
    // Not allowed (or changed since): the one fix is Allow Step, in this card.
    // Fix (UX redesign 5.2): gray, not the blue "action" kind; the tab keeps one blue button.
    const allow = !step.enabled ? kit.button({ label: t("languages.after.allow"), kind: "secondary", disabled: asking,
      onClick: function () { ctx.op("afterAllow", { name: step.name }); } }) : null;
    const runNow = step.enabled ? kit.button({ label: t("languages.after.run"), icon: "play", kind: "secondary", disabled: asking,
      onClick: function () { if (step.runToken) { ctx.confirm(step.runToken); } else { ctx.op("afterRun", { name: step.name }); } } }) : null;
    const stop = step.enabled ? kit.button({ label: t("languages.after.disallow"), kind: "secondary", disabled: asking,
      onClick: function () { ctx.op("afterDisallow", { name: step.name }); } }) : null;
    const last = step.last;
    const node = el("li", { class: "lang-step", dataset: { step: step.name } }, [
      el("div", { class: "lang-row-main" }, [el("span", { class: "lang-name", text: step.name }),
        step.irreversible ? el("span", { class: "kit-muted", text: t("languages.after.irreversible") }) : null,
        kit.iconButton("edit", t("languages.after.edit", { step: step.name }), function () { ctx.op("afterEdit", { name: step.name }); }),
        kit.iconButton("close", t("languages.after.remove", { step: step.name }), function () { ctx.op("afterRemove", { name: step.name }); })]),
      el("code", { class: "kit-path lang-command", text: step.command }),
      whenLine(step),
      pythonRow(step, state, ctx),
      step.irreversible && step.note ? el("p", { class: "kit-muted", text: step.note }) : null,
      !step.enabled ? el("p", { class: "lang-note" }, [step.changed ? kit.status({ level: "attention", compact: true }).node : null,
        el("span", { text: t(step.changed ? "languages.after.changed" : "languages.after.not_allowed") })]) : null,
      // A step that runs only when clicked has no automatic switch; the line above already says so.
      step.enabled && step.when !== "manual" ? autoSwitch(step, state, ctx) : null,
      last ? el("p", { class: "kit-muted lang-note" }, [
        el("span", { text: t("languages.after.last", { result: last.result, seconds: Math.round(last.seconds * 10) / 10 }) }), " ",
        kit.relTime(last.finished),
        kit.button({ label: t("kit.run.open_log"), kind: "secondary", busyOnClick: false, onClick: function () { ctx.openRef(last.logRef); } })]) : null,
      el("div", { class: "kit-actions" }, [allow, runNow, stop]),
      afterBar(state, asking, ctx),
      kit.runSlot("after:" + step.name),
      afterNote(step.result, ctx),
      // The output of a Run Now, closed: the whole output is in the log.
      step.result && step.result.tail && step.result.tail.length ? kit.fold({ id: "languages.after.output", title: t("languages.after.output"),
        class: "lang-output", children: [el("pre", { class: "lang-pre", tabindex: "0", text: step.result.tail.join("\n") })] }).node : null
    ]);
    return a ? node : null;
  }

  /** The automatic run: waiting for the Git step, or how the last one went, each with what to do. */
  function autoLines(a, ctx) {
    const openFinish = function () {
      return kit.button({ label: t("languages.after.open_finish"), kind: "secondary", busyOnClick: false,
        onClick: function () { ctx.send({ type: "switchTab", tab: "finish" }); } });
    };
    if (a.auto.waiting && a.auto.forRun) {
      // Plain information: the steps start by themselves when the work under way ends, so there is nothing to click.
      return el("p", { class: "lang-note", role: "status" }, [el("span", { text: t("languages.after.waiting_run") })]);
    }
    if (a.auto.waiting) {
      // Not a warning: the steps run once the automatic commit after review is done; Finish shows where it stands.
      return el("p", { class: "lang-note", role: "status" }, [el("span", { text: t("languages.after.waiting") }), openFinish()]);
    }
    const l = a.auto.last;
    if (!l) { return null; }
    const log = l.logRef ? kit.button({ label: t("kit.run.open_log"), kind: "secondary", busyOnClick: false,
      onClick: function () { ctx.openRef(l.logRef); } }) : null;
    const head = l.outcome === "done" ? tp("languages.after.auto_done", l.runs.length)
      : l.outcome === "git_failed" ? t("languages.after.auto_git_failed")
        : l.outcome === "refused" ? t("languages.after.auto_refused")
          : l.outcome === "not_started" ? t("languages.after.auto_not_started") : t("languages.after.auto_failed");
    // Each failure names its fix: Finish for the Git step; Run Now on the step (below) for the rest.
    const fix = l.outcome === "git_failed" ? openFinish() : null;
    // Fix: the sentence said "Open the log" when there was no log, and a refused run had no fix at all.
    const next = l.outcome === "failed" || l.outcome === "not_started" ? (log ? "languages.after.auto_fix" : "languages.after.auto_fix_no_log")
      : l.outcome === "refused" ? "languages.after.auto_refused_fix" : null;
    return el("div", { class: "lang-defaults" }, [
      el("p", { class: "lang-note", role: "status" }, [kit.status({ level: l.outcome === "done" ? "ok" : "attention", compact: true }).node,
        el("span", { text: head }), " ", kit.relTime(l.at), fix, log]),
      l.lines.map(function (line) { return el("p", { class: "kit-muted", text: line }); }),
      next ? el("p", { class: "kit-muted", text: t(next) }) : null
    ]);
  }

  /** One labelled field of the step form (the label is the field's accessible name too). */
  function field(label, control) {
    control.setAttribute("aria-label", label);
    return el("label", { class: "lang-field" }, [el("span", { text: label }), control]);
  }

  /**
   * The Add or Edit Step form, closed until opened (open while editing or holding typed values). A step is a command
   * line, or (18b) a Python script in the project with its inputs one per line, the Python version it needs, a working
   * folder and when it runs. Choose File… picks the script inside the project; what was typed is sent along so it
   * stays. Edit fills it from a step, and saving replaces that step in place.
   */
  function addForm(state, ctx) {
    const a = state.afterRun;
    const d = a.draft || { kind: "command", name: "", command: "", script: "", args: "", cwd: "", requires: "", when: "after",
      irreversible: false, editing: null };
    const input = function (value, max) {
      const node = el("input", { type: "text", class: "lang-input", maxlength: String(max) });
      node.value = value || "";
      return node;
    };
    const kind = el("select", { class: "lang-select" }, ["command", "script"].map(function (k) {
      return el("option", { value: k, text: t("languages.after.kind." + k) });
    }));
    kind.value = d.kind;
    const name = input(d.name, 80);
    const command = input(d.command, 2000);
    const script = input(d.script, 500);
    const args = el("textarea", { class: "lang-input lang-area", rows: "3" });
    args.value = d.args || "";
    const requires = input(d.requires, 40);
    requires.setAttribute("placeholder", t("languages.after.requires_hint"));
    const cwd = input(d.cwd, 500);
    const when = el("select", { class: "lang-select" }, ["after", "before_commit", "before", "check", "manual"].map(function (w) {
      return el("option", { value: w, text: t("languages.after.when_pick." + w) });
    }));
    when.value = d.when || "after";
    const box = el("input", { type: "checkbox" });
    box.checked = Boolean(d.irreversible);
    // Everything typed, as the controller keeps it (a pick or a refusal never loses it).
    const values = function () {
      return { kind: kind.value, name: name.value, command: command.value, script: script.value, args: args.value, cwd: cwd.value,
        requires: requires.value, when: when.value, irreversible: box.checked, editing: d.editing };
    };
    const commandPart = el("div", { class: "lang-form-part" }, field(t("languages.after.add_command"), command));
    const pickScript = a.canPick ? kit.button({ label: t("languages.after.choose_script"), kind: "secondary", busyOnClick: false,
      onClick: function () { ctx.op("afterPickScript", { draft: values() }); } }) : null;
    const scriptPart = el("div", { class: "lang-form-part" }, [
      el("div", { class: "lang-field-row" }, [field(t("languages.after.script"), script), pickScript]),
      field(t("languages.after.inputs"), args),
      field(t("languages.after.requires"), requires),
      el("p", { class: "kit-muted", text: t("languages.after.script_about") })]);
    // Only the fields of the chosen kind are shown; switching keeps what was typed in the other.
    const showKind = function () {
      commandPart.hidden = kind.value !== "command";
      scriptPart.hidden = kind.value !== "script";
    };
    kind.addEventListener("change", showKind);
    showKind();
    const editing = Boolean(d.editing);
    const typed = Boolean(a.draft);
    const form = kit.fold({ id: "languages.after.add", title: t(editing ? "languages.after.edit_title" : "languages.after.add_title"),
      class: "lang-add", open: typed, children: [
        el("p", { class: "kit-muted", text: t("languages.after.add_about") }),
        field(t("languages.after.add_name"), name),
        field(t("languages.after.kind"), kind),
        commandPart, scriptPart,
        field(t("languages.after.cwd"), cwd),
        field(t("languages.after.when"), when),
        el("label", { class: "lang-tick" }, [box, el("span", { text: t("languages.after.add_irreversible") })]),
        el("div", { class: "kit-actions" }, [
          kit.button({ label: t(editing ? "languages.after.save" : "languages.after.add"), kind: "secondary", disabled: Boolean(state.busy),
            onClick: function () { ctx.op("afterAdd", values()); } }),
          // Cancel an Edit, or clear a half-typed step; nothing is written either way.
          typed ? kit.button({ label: t(editing ? "languages.after.cancel_edit" : "languages.after.clear"), kind: "secondary", busyOnClick: false,
            onClick: function () { ctx.op("afterEditCancel"); } }) : null])
      ] });
    // Edit, a pick or a refusal keeps values in the form: it is opened even if it was closed by hand before.
    if (typed) { form.setOpen(true); }
    return form.node;
  }

  /**
   * Where the app's own copy of the translation files is (owner report, contacts: the app reads assets/l10n, which
   * the update step merges from lib/l10n). Found by the tool; a list per set offers the folders found, None and Find
   * Again, and Choose File… names one the tool did not find. Problems' Repairs card compares the texts with it.
   */
  function appFilesPart(state, ctx) {
    const a = state.afterRun;
    const v = a && a.appFiles;
    if (!v) { return null; }
    const how = { found: "languages.app.found", chosen: "languages.app.chosen", "default": "languages.app.default" };
    const rows = v.choices.map(function (c) {
      const pick = el("select", { class: "lang-select", "aria-label": t("languages.app.pick", { folder: c.translation }) },
        c.options.map(function (o) { return el("option", { value: o.value, text: o.label }); }).concat([
          el("option", { value: "none", text: t("languages.app.none_option") }),
          el("option", { value: "auto", text: t("languages.app.auto_option") })]));
      // The list shows what is used now: the copy's pattern, or None when the owner said the app has no copy.
      pick.value = c.app === null ? "none" : (c.options[0] ? c.options[0].value : "none");
      pick.disabled = Boolean(state.busy);
      pick.addEventListener("change", function () {
        const value = pick.value;
        pick.disabled = true;
        ctx.op("afterAppFiles", { resource: c.resource, value: value });
      });
      // Fix: with several folders found, the one shown could not be confirmed: picking the already selected entry
      // sends no change event, so it stayed a default for good. This button keeps the folder shown.
      const keep = c.how === "default" && c.app !== null && c.options[0] ? kit.button({ label: t("languages.app.keep"), kind: "secondary",
        disabled: Boolean(state.busy), onClick: function () { ctx.op("afterAppFiles", { resource: c.resource, value: pick.value }); } }) : null;
      return el("div", { class: "lang-app-row" }, [
        el("label", { class: "lang-field" }, [el("span", { text: t("languages.app.label", { folder: c.translation }) }), pick]),
        // How the folder was decided, in muted text: the best of several is a default the list can change.
        el("span", { class: "kit-muted", text: t(how[c.how] || "languages.app.found") }),
        keep]);
    });
    // A picked file that fits several sets of translation files: one button per set, in place (no pop-up).
    const which = v.ask ? el("div", { class: "lang-app-ask" }, [
      el("p", { text: t("languages.app.which", { folder: v.ask.folder }) }),
      el("div", { class: "kit-actions" }, v.ask.sets.map(function (s) {
        return kit.button({ label: t("languages.app.which_set", { folder: s.translation }), kind: "secondary",
          disabled: Boolean(state.busy), onClick: function () { ctx.op("afterAppFilesSet", { resource: s.resource }); } });
      }).concat([kit.button({ label: t("languages.app.which_cancel"), kind: "secondary", busyOnClick: false,
        onClick: function () { ctx.op("afterAppFilesSetCancel"); } })]))]) : null;
    return el("div", { class: "lang-app" }, [
      // Its own subheading: these lists are about the app's files, not about the steps below.
      subheading("languages.app.title"),
      v.none ? el("p", { class: "kit-muted", text: t("languages.app.none") }) : null,
      rows,
      which,
      // A standalone choice is a secondary button (style guide 5.2): link-kind is only for show/hide and navigation.
      state.place && state.place.canPick || a.canPick ? el("div", { class: "kit-actions" }, kit.button({ label: t("languages.app.choose"),
        kind: "secondary", icon: "folder-opened", disabled: Boolean(state.busy), onClick: function () { ctx.op("afterAppFilesPick"); } })) : null]);
  }

  /**
   * After translation finishes (UI plan 4.3a section 8, 9.6): the project's own steps. A failed read carries Check
   * Again; the list's own problem says what to do with Check Again; nothing here runs a step without a click.
   */
  function afterRunPart(state, ctx) {
    const a = state.afterRun;
    if (!a) { return null; }
    if (a.state === "loading") { return card(t("languages.after.title"), null, [kit.skeleton("list", 1)]); }
    // Fix (UX redesign 5.2): gray, not the blue "action" kind; the tab keeps one blue button.
    const recheck = el("div", { class: "kit-actions" }, kit.button({ label: t("languages.after.recheck"), kind: "secondary",
      onClick: function () { ctx.op("afterRecheck"); } }));
    const failed = a.state === "failed" || a.error ? kit.failure({ line: (a.error && a.error.line) || t("languages.after.failed"),
      // No log to open when the read left none, so the sentence must not point at one.
      fix: t(a.error && a.error.logRef ? "languages.after.failed_fix" : "languages.after.failed_fix_no_log"), retry: { label: t("languages.after.recheck"), onClick: function () { ctx.op("afterRecheck"); } },
      onOpenLog: a.error && a.error.logRef ? function () { ctx.openRef(a.error.logRef); } : null }) : null;
    const warn = Boolean(failed) || Boolean(a.listError) || Boolean(a.auto.last && ["failed", "refused", "git_failed", "not_started"].indexOf(a.auto.last.outcome) >= 0)
      || a.steps.some(function (s) { return s.changed || (s.python && !s.python.ok); });
    const presets = a.presets.filter(function (p) { return !p.added; });
    return card(t("languages.after.title"), warn ? "attention" : null, [
      el("p", { class: "kit-muted", text: t("languages.after.about") }),
      appFilesPart(state, ctx),
      // Fix: the step list, the "Add" buttons and the app's files ran together with no titles.
      subheading("languages.after.steps_title"),
      failed,
      a.listError ? [afterNote({ level: "attention", line: a.listError.reason }, ctx),
        a.listError.detail ? el("p", { class: "kit-muted", text: a.listError.detail }) : null, recheck] : null,
      autoLines(a, ctx),
      a.steps.length ? el("ul", { class: "lang-list lang-steps" }, a.steps.map(function (s) { return stepCard(s, state, ctx); }))
        : a.state === "ready" && !a.listError ? el("p", { text: t("languages.after.none") }) : null,
      // Neutral: Save to Project (the save bar in Languages above) puts a step change into the project's own settings.
      a.unsaved ? el("p", { class: "kit-muted", text: t("languages.after.unsaved") }) : null,
      a.logFolder ? el("p", { class: "kit-muted" }, [t(a.approved ? "languages.after.logs" : "languages.after.logs_tool"), " ",
        el("code", { class: "kit-path", text: a.logFolder }),
        // Fix: the folder was text only; this opens it where this window can.
        a.canOpenLogs ? [" ", kit.button({ label: t("languages.after.open_logs"), kind: "secondary", icon: "folder-opened", busyOnClick: false,
          onClick: function () { ctx.op("afterOpenLogs"); } })] : null]) : null,
      presets.length ? el("div", { class: "kit-actions" }, presets.map(function (p) {
        return kit.button({ label: t("languages.after.add_preset", { name: p.name }), kind: "secondary",
          title: p.suggested ? t("languages.after.suggested") : undefined, onClick: function () { ctx.op("afterAddPreset", { id: p.id }); } });
      })) : null,
      presets.some(function (p) { return p.suggested; }) ? el("p", { class: "kit-muted", text: t("languages.after.suggested") }) : null,
      addForm(state, ctx),
      afterBar(state, a.asking, ctx),
      kit.runSlot("afterRun"),
      afterNote(a.result, ctx)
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
      afterRunPart(state, ctx)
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
