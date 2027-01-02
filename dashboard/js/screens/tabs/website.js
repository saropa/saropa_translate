/*
 * Translate > Website: a website project's page texts, localized pages, sitemap, generated pages, translation scope and the
 * German test run, as seven folded cards. The view model is built by extension/src/screens/tabs/website.ts (WebsiteState,
 * over websiteModel.ts); every number, sentence of a result and file name comes from the `site` command's documents.
 *
 * Cards, in order (each a native fold: the healthy default shows closed headers, plus Languages, which is the answer):
 *   1. Page texts       Preview Page Texts / Update Page Texts, the per-file plan (texts, added, removed), the files written.
 *   2. Languages        per language the percent, the publish bar, ships or not, the gate sentence and, below the bar, the
 *                       next step as a button (Translate {language}). A language below the bar is never shown without it.
 *   3. Build pages      Preview Pages / Build Pages, the checkbox that also adds the language links to the English pages.
 *   4. Sitemap          Preview Sitemap / Write Sitemap.
 *   5. Generators       emergency, articles, carousel and feed, each with its own preview and write.
 *   6. Scope            a switch per translation file: skip it in translation runs (saved to the project's settings).
 *   7. German test      plan, command to copy, Run German Test behind its own question, Check Result.
 *
 * Rules this page keeps (style guide 7.11, 7.14, 7.15): a preview says "Preview, nothing written"; a write is blocked with its
 * reason until changes are allowed; every refusal shows the tool's sentence (what failed, why, what to do) in the card where the
 * click was, with its paths as links; every warning shows its fix sentence; a click always leaves a visible answer.
 */
(function (root) {
  "use strict";

  const kit = root.SaropaKit;
  const t = root.SaropaI18n.t;
  const el = kit.el;
  const tp = kit.tp;

  let holder = null;
  let body = null;
  // The last drawn state, so an update that changes nothing (a frame refresh) does not wipe a value being typed.
  let lastKey = null;
  // The test card's own picks, kept across a redraw so an unrelated refresh never resets what is being typed.
  let pickStem = null;
  let pickCount = null;

  /** The anchor (card slot) a run bar, question and error open in; the same words as websiteModel.cardAnchor. */
  function anchor(name) {
    return "web:" + name;
  }

  /**
   * A card as a native fold: title, a short note on its header and its children. `open` opens it by itself while it holds a
   * result or a question (the person's own close is then overridden, as everywhere on these screens: an expander starts open
   * while its content holds a question); `soft` makes `open` only the default, for the Languages card that is the answer.
   */
  function card(id, title, note, open, children, soft, pill) {
    // Style guide 7.17: every card header carries a pill. `pill` is {count, countLabel} for what the card lists, or {fact} for
    // a card whose content is buttons and a result (its state in words); the screen never draws the pill itself, kit.fold does.
    const p = pill || {};
    const fold = kit.fold({ id: "website." + id, title: title, note: note || null, open: Boolean(open), class: "web-card", children: children,
      count: p.count, countLabel: p.countLabel, fact: p.fact });
    if (open && !soft) { fold.setOpen(true); }
    return fold;
  }

  /**
   * The one key fact of a preview-and-write card or generator, as the header pill's words: an open question first (it needs
   * the person), then the last result (refused, preview or written), else that nothing ran yet.
   */
  function runFact(state, name, r) {
    if (asking(state, name)) { return t("website.fact.asking"); }
    // A read-only refusal (`neutral`) ran nothing and nothing failed, so the pill does not say "not done".
    if (!r || r.neutral) { return t("website.fact.not_run"); }
    return t(r.refused ? "website.fact.failed" : r.preview ? "website.fact.preview" : "website.fact.written");
  }

  /** One sentence of plain text. */
  function sentence(text, muted) {
    return el("p", { class: muted ? "kit-muted" : "web-sentence", text: text });
  }

  /** A line with one status marker and its words; level "neutral" draws no marker (information, not a warning). */
  function noteLine(level, text, extra) {
    return el("p", { class: "lang-note", role: "status" }, [level && level !== "neutral" ? kit.status({ level: level, compact: true }).node : null,
      el("span", { text: text }), extra || null]);
  }

  /** Open Log, when a failure left one. */
  function logButton(ref, ctx) {
    return ref ? kit.button({ copyPath: true, label: t("kit.run.open_log"), kind: "secondary", busyOnClick: false, onClick: function () { ctx.openRef(ref); } }) : null;
  }

  /** The open question's bar, in the card that asked it (the confirm names its card in `anchor`). */
  function barFor(state, name, ctx) {
    const c = state.confirm;
    return c && c.anchor === anchor(name) ? ctx.confirmBar({ id: c.id, text: c.text, label: c.action }) : null;
  }

  /**
   * True while a question is open in the card *name*: only that card's own buttons wait for its answer. Owner
   * ruling: a question open in another card never greys these sibling buttons.
   */
  function asking(state, name) {
    return Boolean(state.confirm && state.confirm.anchor === anchor(name));
  }

  /** A file name as plain code (the host turns an existing path into a link). */
  function pathLine(path) {
    return el("li", { class: "web-file" }, el("code", { class: "kit-path", text: path }));
  }

  /** The written (or would-be-written) files, behind one fold so a long list never fills the card. */
  function filesFold(id, files, preview) {
    if (!files.length) { return null; }
    return kit.fold({ id: "website." + id + ".files", title: t(preview ? "website.files_would" : "website.files_written"), count: files.length,
      class: "web-files", children: [el("ul", { class: "web-file-list" }, files.map(pathLine))] }).node;
  }

  /** The warnings of a result, each with its fix sentence beside its marker (style guide 7.11). */
  function warningList(items) {
    if (!items.length) { return null; }
    return el("ul", { class: "lang-list web-notes" }, items.map(function (w) {
      return el("li", { class: "web-note" }, [noteLine("attention", w.text), w.fix ? el("p", { class: "kit-muted web-fix", text: w.fix }) : null,
        w.path ? el("code", { class: "kit-path", text: w.path }) : null]);
    }));
  }

  /** The problems of a result: what failed, why and what to do are in the sentence; its file is the link. */
  function problemList(items) {
    if (!items.length) { return null; }
    return el("ul", { class: "lang-list web-notes" }, items.map(function (p) {
      return el("li", { class: "web-note" }, [noteLine("problem", p.text), p.path ? el("code", { class: "kit-path", text: p.path }) : null]);
    }));
  }

  /** The words above a result: whether it is a preview, and when. A preview always says nothing was written. */
  function resultHead(r) {
    // Fix: the read-only sentence stood under a red mark and "Not done", though nothing can clear it. It stands alone.
    if (r.neutral) { return null; }
    return el("p", { class: "lang-note", role: "status" }, [
      kit.status({ level: r.refused ? "problem" : "ok", compact: true }).node,
      el("span", { text: r.refused ? t("website.result.failed") : t(r.preview ? "website.result.preview" : "website.result.written") }),
      " ", kit.relTime(r.at)]);
  }

  /** A refused or failed result: the tool's own sentence, then its log. The card's button is the way to try again. */
  function refusedBlock(r, ctx) {
    // `neutral` marks the read-only sentence (websiteModel ResultView): a fact nothing can clear.
    return el("div", { class: "web-refused" }, [noteLine(r.neutral ? "neutral" : "problem", r.refused), el("div", { class: "kit-actions" }, logButton(r.logRef, ctx))]);
  }

  /** Per-language counts of a build or a generator, as one line each. */
  function languageRows(rows, generator) {
    if (!rows.length) { return null; }
    return el("ul", { class: "lang-list web-langs" }, rows.map(function (l) {
      const parts = [tp(generator ? "website.lang.pages" : "website.lang.written", l.written)];
      if (l.unchanged) { parts.push(tp("website.lang.unchanged", l.unchanged)); }
      if (l.keptEnglish) { parts.push(tp("website.lang.kept", l.keptEnglish)); }
      if (l.missing) { parts.push(tp("website.lang.missing", l.missing)); }
      return el("li", { class: "lang-row-main" }, [el("span", { class: "lang-name", text: l.name }), el("span", { class: "kit-muted", text: l.locale }),
        el("span", { text: parts.join(", ") })]);
    }));
  }

  /** The next step of a language below the bar: translate it, on Translate with that language chosen. */
  function translateLink(row, ctx) {
    // Fix (style guide 5.2 rule 2): it sits in a language row (.web-gate-row, in the quiet-row selector in buttons.css), so it
    // is a quiet row button with the arrow (it only opens Translate), not a text link.
    return kit.button({ label: t("website.gate.translate", { language: row.name }), icon: "arrow-right", busyOnClick: false,
      onClick: function () { ctx.op("openTranslate", { locale: row.locale }); } });
  }

  /** The languages a build did not make because they are below the bar: the sentence and the step, as in the gate card. */
  function heldRows(rows, ctx) {
    if (!rows.length) { return null; }
    return el("div", { class: "web-held" }, [sentence(t("website.build.held"), true), el("ul", { class: "lang-list" }, rows.map(function (g) {
      return el("li", { class: "web-gate-row" }, [noteLine("attention", g.name + ": " + g.message), translateLink(g, ctx)]);
    }))]);
  }

  /** The sitemap's own summary line. */
  function sitemapLine(r) {
    if (!r.sitemap) { return null; }
    const s = r.sitemap;
    const key = s.status === "written" ? "website.sitemap.written" : s.status === "unchanged" ? "website.sitemap.unchanged"
      : s.status === "would_write" ? "website.sitemap.would" : "website.sitemap.not_built";
    return sentence(t(key, { blocks: s.blocks, languages: s.languages.join(", ") || t("website.none") }), true);
  }

  /** The per-file plan of the page texts: texts, added and removed, one row per translation file. */
  function catalogRows(r) {
    if (!r.catalogs.length) { return null; }
    return el("ul", { class: "lang-list web-langs" }, r.catalogs.map(function (c) {
      const detail = c.skippedEmpty ? t("website.texts.skipped_empty")
        : t("website.texts.row", { texts: kit.number(c.texts), added: kit.number(c.added), removed: kit.number(c.removed) });
      return el("li", { class: "lang-row-main" }, [el("span", { class: "lang-name", text: c.stem }), el("span", { text: detail }),
        c.written ? el("span", { class: "kit-muted", text: t("website.texts.written") }) : null]);
    }));
  }

  /** One action's result (a preview or a write) inside its card. */
  function resultBlock(r, ctx, id, generator) {
    if (!r) { return null; }
    if (r.refused && !r.catalogs.length && !r.files.length) { return [resultHead(r), refusedBlock(r, ctx)]; }
    return [resultHead(r), catalogRows(r), languageRows(r.languages, generator), heldRows(r.held, ctx), sitemapLine(r),
      r.published.length ? sentence(t("website.build.published", { languages: r.published.join(", ") }), true) : null,
      r.unchanged ? sentence(tp("website.unchanged", r.unchanged), true) : null,
      filesFold(id, r.files, r.preview), warningList(r.warnings), problemList(r.problems)];
  }

  /** The line under a write button while changes are not allowed: neutral, and it names where the fix is. */
  function waitsLine(state) {
    return state.approval.state === "ok_or_unknown" ? null : sentence(t(state.approval.state === "read_only" ? "website.waits_read_only" : "website.waits"), true);
  }

  /**
   * One action's two buttons: the preview (reads, writes nothing) and the write (asks first). Both are secondary: the tab has
   * no single forward step to make blue. The write is disabled while changes are not allowed, with the reason on the line above.
   */
  function actions(state, name, labels, ctx) {
    const wait = asking(state, name);
    const writable = state.approval.state === "ok_or_unknown";
    return el("div", { class: "kit-actions" }, [
      kit.button({ label: t(labels.preview), kind: "secondary", disabled: wait, title: t("website.preview_tip"),
        onClick: function () { ctx.op("preview", { card: name }); } }),
      kit.button({ label: t(labels.write), kind: "secondary", disabled: wait || !writable,
        onClick: function () { ctx.op("write", { card: name }); } })]);
  }

  /** The tab's first card: what the page is for, the read's failure, and Allow Changes beside the writes it holds back. */
  function introCard(state, ctx) {
    const a = state.approval;
    const name = state.project || t("website.project_unknown");
    const failed = state.read.state === "failed" ? kit.failure({ line: state.read.line, fix: t(state.read.logRef ? "website.failed_fix" : "website.failed_fix_no_log"),
      retry: { label: t("website.recheck"), onClick: function () { ctx.op("recheck"); } },
      onOpenLog: state.read.logRef ? function () { ctx.openRef(state.read.logRef); } : null }) : null;
    // No website in this project: neutral information (no marker), with the sentence saying what to add and where.
    // Nothing can be written, so Allow Changes is not offered.
    const none = state.read.state === "not_applicable" ? noteLine("neutral", state.read.line) : null;
    const allow = none ? null : a.state === "needed" ? kit.approvalLine({ state: "needed", text: t("website.approval"), primary: false, switch: a.switch || null,
      onSwitch: function (token) { ctx.confirm(token); }, onAllow: function () { ctx.op("approveProject"); } })
      : a.state === "read_only" ? kit.approvalLine({ state: "read_only" }) : null;
    // Anchored: Remove protection draws its outcome back into this card.
    return el("div", { class: "kit-card lang-card web-intro", dataset: { anchor: "web-intro" } }, [
      el("h2", { class: "kit-headline-title" }, el("span", { text: t("website.title", { project: name }) })),
      none ? null : sentence(t("website.about"), true), none, failed, state.read.state === "loading" ? kit.skeleton("list", 2) : null, allow,
      // On a read-only project the note is the plain read-only sentence, so it carries no failure mark.
      a.note ? noteLine(a.state === "read_only" ? "neutral" : "problem", a.note.text, logButton(a.note.logRef, ctx)) : null, kit.runSlot(anchor("intro"))]);
  }

  /** Card 1: the page texts. */
  function textsCard(state, ctx) {
    const r = state.results.texts || null;
    const open = Boolean(r) || (state.confirm && state.confirm.anchor === anchor("texts"));
    return card("texts", t("website.texts.title"), null, open, [
      sentence(t("website.texts.about")), waitsLine(state),
      actions(state, "texts", { preview: "website.texts.preview", write: "website.texts.write" }, ctx),
      barFor(state, "texts", ctx), kit.runSlot(anchor("texts")), resultBlock(r, ctx, "texts", false)], false, { fact: runFact(state, "texts", r) });
  }

  /** The bar of one language: its share, with the publish bar marked on the track. Drawn here (a run's bar is Activity's alone). */
  function meter(row) {
    const fill = el("span", { class: "web-meter-fill" + (row.ships ? " is-ok" : "") });
    fill.style.setProperty("width", Math.max(0, Math.min(100, row.percent)) + "%");
    const mark = el("span", { class: "web-meter-mark", title: t("website.gate.bar", { bar: row.barPercent }) });
    mark.style.setProperty("left", Math.max(0, Math.min(100, row.barPercent)) + "%");
    return el("span", { class: "web-meter", role: "img", "aria-label": t("website.gate.percent", { language: row.name, percent: row.percent, bar: row.barPercent }) },
      [fill, mark]);
  }

  /** One language of the gate: name, bar, percent, ships or not, the gate sentence and (below the bar) the step that clears it. */
  function gateRow(row, ctx) {
    return el("li", { class: "web-gate-row", dataset: { locale: row.locale } }, [
      el("div", { class: "lang-row-main" }, [kit.status({ level: row.ships ? "ok" : "attention", compact: true, word: t(row.ships ? "website.gate.ships" : "website.gate.holds") }).node,
        el("span", { class: "lang-name", text: row.name }), el("span", { class: "kit-muted", text: row.locale }), meter(row),
        el("span", { class: "web-percent", text: t("kit.fmt.pct", { value: kit.number(row.percent) }) })]),
      el("p", { class: "web-gate-message", text: row.message }),
      row.ships ? null : translateLink(row, ctx)]);
  }

  /** Card 2: the languages and the publish gate. */
  function gateCard(state, ctx) {
    const g = state.gate;
    const rows = g.rows;
    const noneYet = state.read.state === "ready" && !rows.length;
    // The count that used to ride the note ("2 of 3 ship") is the header pill now: files that ship, named by its "of total" words.
    const shipping = rows.filter(function (r) { return r.ships; }).length;
    return card("gate", t("website.gate.title"), null,
      true, [
        sentence(t("website.gate.about", { bar: g.bar })),
        state.read.state === "loading" ? kit.skeleton("list", 2) : null,
        rows.length ? el("ul", { class: "lang-list web-gate" }, rows.map(function (r) { return gateRow(r, ctx); })) : null,
        // Nothing started: neutral information with its way on (Translate), not a warning.
        noneYet ? el("div", { class: "web-empty" }, [sentence(t("website.gate.none"), true), kit.button({ label: t("website.gate.open_translate"), kind: "link",
          icon: "arrow-right", busyOnClick: false, onClick: function () { ctx.op("openTranslate", {}); } })]) : null,
        g.problems.length ? [problemList(g.problems), el("div", { class: "kit-actions" }, kit.button({ label: t("website.recheck"), kind: "secondary",
          onClick: function () { ctx.op("recheck"); } }))] : null,
        kit.runSlot(anchor("gate"))], true,
      { count: shipping, countLabel: tp("website.gate.count", shipping, { total: rows.length }) });
  }

  /** Card 3: build the localized pages. */
  function buildCard(state, ctx) {
    const r = state.results.build || null;
    const box = el("input", { type: "checkbox", id: "website-update-source" });
    box.checked = Boolean(state.updateSource);
    box.disabled = asking(state, "build");
    kit.listen(box, "change", "website buildCard: box change", function () {
      box.disabled = true;
      // Fix: the tick had flipped and disabled itself; a refusal or unchanged answer redrew nothing, so it stayed
      // against the saved value and disabled. The revert restores both for a retry and says nothing changed.
      kit.optimisticUnchanged(box, function () { box.checked = Boolean(state.updateSource); box.disabled = asking(state, "build"); });
      ctx.op("updateSource", { on: box.checked });
    });
    // The checkbox's explanation is the tooltip and the muted sentence under it: nothing is hidden, nothing is repeated.
    const option = el("label", { class: "lang-tick web-option", title: t("website.build.update_tip") }, [box, el("span", { text: t("website.build.update") })]);
    const open = Boolean(r) || (state.confirm && state.confirm.anchor === anchor("build"));
    return card("build", t("website.build.title"), null, open, [
      sentence(t("website.build.about")), option, sentence(t("website.build.update_tip"), true), waitsLine(state),
      actions(state, "build", { preview: "website.build.preview", write: "website.build.write" }, ctx),
      barFor(state, "build", ctx), kit.runSlot(anchor("build")), resultBlock(r, ctx, "build", false)], false, { fact: runFact(state, "build", r) });
  }

  /** Card 4: the sitemap. */
  function sitemapCard(state, ctx) {
    const r = state.results.sitemap || null;
    const open = Boolean(r) || (state.confirm && state.confirm.anchor === anchor("sitemap"));
    return card("sitemap", t("website.sitemap.title"), null, open, [
      sentence(t("website.sitemap.about")), waitsLine(state),
      actions(state, "sitemap", { preview: "website.sitemap.preview", write: "website.sitemap.write" }, ctx),
      barFor(state, "sitemap", ctx), kit.runSlot(anchor("sitemap")), resultBlock(r, ctx, "sitemap", false)], false, { fact: runFact(state, "sitemap", r) });
  }

  /** One generator: its own small fold with a preview and a write, open while it holds a result or a question. */
  function generatorBlock(state, name, ctx) {
    const r = state.results[name] || null;
    const open = Boolean(r) || (state.confirm && state.confirm.anchor === anchor(name));
    // The generator's content is buttons and a result, so its pill is the state in words (style guide 7.17).
    const fold = kit.fold({ id: "website.gen." + name, title: t("website.gen." + name + ".title"), open: Boolean(open), class: "web-gen",
      fact: runFact(state, name, r), children: [
      sentence(t("website.gen." + name + ".about"), true),
      actions(state, name, { preview: "website.gen." + name + ".preview", write: "website.gen." + name + ".write" }, ctx),
      barFor(state, name, ctx), kit.runSlot(anchor(name)), resultBlock(r, ctx, name, true)] });
    if (open) { fold.setOpen(true); }
    return fold.node;
  }

  /** Card 5: the generators. */
  function generatorsCard(state, ctx) {
    const any = ["emergency", "articles", "carousel", "feed"].some(function (n) { return Boolean(state.results[n]) || (state.confirm && state.confirm.anchor === anchor(n)); });
    // The pill counts the generators inside.
    return card("generators", t("website.gen.title"), null, any, [sentence(t("website.gen.about")), waitsLine(state),
      ["emergency", "articles", "carousel", "feed"].map(function (n) { return generatorBlock(state, n, ctx); })], false,
    { count: 4, countLabel: tp("website.gen.count", 4) });
  }

  /** The switch of one translation file (the same switch as every setting: role switch, one click, answers in the card). */
  function scopeSwitch(file, state, ctx) {
    const blocked = state.approval.state !== "ok_or_unknown";
    const name = t("website.scope.switch", { file: file.stem });
    const sw = el("button", { type: "button", class: "set-switch", role: "switch", "aria-checked": String(file.skipped), "aria-label": name, title: name },
      el("span", { class: "set-switch-track", "aria-hidden": "true" }, el("span", { class: "set-switch-thumb" })));
    // The scope switch has no question of its own, so no open question greys it.
    sw.disabled = blocked;
    kit.listen(sw, "click", "website scopeSwitch: sw click", function () {
      // The pressed state is the 100 ms answer; the redraw after the saved choice shows the real value.
      sw.disabled = true;
      // Fix: a refusal (or an unchanged answer) redrew nothing, so the switch stayed disabled for good; the revert
      // enables it again and says in the card that nothing changed.
      kit.optimisticUnchanged(sw, function () { sw.disabled = blocked; });
      ctx.op("scopeSet", { stem: file.stem, skip: !file.skipped });
    });
    return sw;
  }

  /** One file of the scope card: name, size, the switch, and what the file is when the site skips it by default. */
  function scopeRow(file, state, ctx) {
    return el("li", { class: "web-scope-row" }, [
      el("div", { class: "set-setting-head lang-git-row" }, [
        el("span", { class: "lang-git-text" }, [el("span", { class: "lang-name", text: file.stem }),
          el("span", { class: "kit-muted", text: file.texts === null ? t("website.scope.not_extracted") : tp("website.scope.texts", file.texts) }),
          el("span", { class: "kit-muted", text: t(file.skipped ? "website.scope.skipped" : "website.scope.covered") })]),
        el("span", { class: "set-setting-control" }, scopeSwitch(file, state, ctx))]),
      // What it is and why the site skips it: said once, under its row, never behind a tooltip alone.
      file.isDefault ? sentence(t("website.scope.default_about", { count: file.texts === null ? 0 : kit.number(file.texts) }), true) : null]);
  }

  /** Card 6: which translation files a translation run skips. */
  function scopeCard(state, ctx) {
    const s = state.scope;
    const n = s.note;
    const open = Boolean(n) || s.state === "unavailable";
    // The count that used to ride the note ("1 of 3 files skipped") is the header pill now; 0 of 0 while the files are not read yet.
    const skipped = s.files.filter(function (f) { return f.skipped; }).length;
    return card("scope", t("website.scope.title"), null, open, [
      sentence(t("website.scope.about")), s.state === "ready" ? waitsLine(state) : null,
      s.state === "loading" ? kit.skeleton("list", 2) : null,
      // Not readable: the sentence the tool gave (or the generic one) and its fix, in this card.
      s.state === "unavailable" ? [noteLine("attention", s.refused || t("website.scope.unavailable")), sentence(t("website.scope.unavailable_fix"), true),
        el("div", { class: "kit-actions" }, kit.button({ label: t("website.recheck"), kind: "secondary", onClick: function () { ctx.op("recheck"); } }))] : null,
      s.files.length ? el("ul", { class: "lang-list web-scope" }, s.files.map(function (f) { return scopeRow(f, state, ctx); })) : null,
      // Read-only refuses the save as a plain fact, so it is neutral rather than a failure.
      n ? noteLine(n.ok ? "ok" : state.approval.state === "read_only" ? "neutral" : "problem", n.line, logButton(n.logRef, ctx)) : null, kit.runSlot(anchor("scope"))], false,
    { count: skipped, countLabel: tp("website.scope.count", skipped, { total: s.files.length }) });
  }

  /** One text of the plan: its English, and its id small and gray. */
  function sampleRow(s) {
    return el("li", { class: "web-sample" }, [el("span", { text: s.english }), " ", el("span", { class: "kit-muted web-id", text: s.id })]);
  }

  /** One text of the verdict: pass or fail, the English, the German, and for a failure the reason and the step. */
  function checkRow(c, language, ctx, locale) {
    return el("li", { class: "web-check" }, [
      noteLine(c.passed ? "ok" : "problem", c.english, c.passed ? null : kit.button({ label: t("website.test.open_review"), kind: "link", icon: "arrow-right",
        busyOnClick: false, onClick: function () { ctx.op("openReview", { locale: locale }); } })),
      c.value ? el("p", { class: "web-value", text: c.value }) : null,
      c.passed ? null : el("p", { class: "kit-muted web-fix", text: c.reason || t("website.test.no_reason", { language: language }) })]);
  }

  /** The verdict after Check Result: one headline, then each text. */
  function verdictBlock(test, ctx) {
    if (test.verdictFailed) { return [noteLine("problem", test.verdictFailed.line, logButton(test.verdictFailed.logRef, ctx))]; }
    const v = test.verdict;
    if (!v) { return null; }
    const bad = v.checks.filter(function (c) { return !c.passed; }).length;
    const language = test.plan ? test.plan.name : "";
    return [noteLine(v.passed ? "ok" : "problem", v.passed ? tp("website.test.passed", v.checks.length, { language: language })
      : tp("website.test.failed", bad, { total: v.checks.length, language: language })),
    el("ul", { class: "lang-list web-checks" }, v.checks.map(function (c) { return checkRow(c, language, ctx, test.plan ? test.plan.locale : ""); }))];
  }

  /** The plan: the texts, how many remain, the command to copy and the plain statement that the tool never starts it. */
  function planBlock(state, ctx) {
    const test = state.test;
    const plan = test.plan;
    if (!plan) { return null; }
    const run = test.canRun ? kit.button({ label: t("website.test.run", { language: plan.name }), kind: "secondary", disabled: asking(state, "test"),
      onClick: function () { ctx.op("runTest"); } }) : null;
    const ended = test.ended;
    return el("div", { class: "web-plan" }, [
      sentence(tp("website.test.plan", plan.samples.length, { language: plan.name, page: plan.stem, total: kit.number(plan.missingTotal) }), true),
      el("ul", { class: "lang-list web-samples" }, plan.samples.map(sampleRow)),
      // The command stays selectable text with a Copy button: for someone who prefers to run it by hand.
      sentence(t("website.test.never"), true),
      el("code", { class: "kit-path lang-command web-command", text: plan.command }),
      el("div", { class: "kit-actions" }, [kit.fixButton({ label: t("website.test.copy"), copy: plan.command }, ctx), run,
        kit.button({ label: t("website.test.check"), kind: "secondary", disabled: asking(state, "test"), onClick: function () { ctx.op("verifyTest"); } })]),
      test.waiting ? sentence(test.waiting, true) : null,
      barFor(state, "test", ctx), kit.runSlot(anchor("test")),
      ended ? noteLine(ended.ok ? "ok" : state.approval.state === "read_only" ? "neutral" : "problem", ended.line, logButton(ended.logRef, ctx)) : null,
      verdictBlock(test, ctx)]);
  }

  /** Card 7: the German test run. */
  function testCard(state, ctx) {
    const test = state.test;
    const pick = el("select", { class: "lang-select", "aria-label": t("website.test.page") }, test.stems.map(function (s) { return el("option", { value: s, text: s }); }));
    pick.value = pickStem && test.stems.indexOf(pickStem) >= 0 ? pickStem : test.stem;
    kit.listen(pick, "change", "website testCard: pick change", function () { pickStem = pick.value; });
    const count = el("input", { type: "number", class: "lang-input web-count", min: String(test.min), max: String(test.max), "aria-label": t("website.test.count") });
    count.value = String(pickCount === null ? test.count : pickCount);
    kit.listen(count, "change", "website testCard: count change", function () { pickCount = Number(count.value); });
    const open = Boolean(test.plan || test.planFailed || test.ended || (state.confirm && state.confirm.anchor === anchor("test")));
    // The test card holds a form and a plan, so its pill is its state in words.
    const testFact = asking(state, "test") ? t("website.fact.asking") : test.planFailed ? t("website.fact.plan_failed")
      : test.plan ? t("website.fact.plan_ready") : test.ended ? t("website.fact.finished") : t("website.fact.not_run");
    return card("test", t("website.test.title"), null, open, [
      sentence(t("website.test.about")),
      el("div", { class: "lang-field-row" }, [el("label", { class: "lang-field" }, [el("span", { text: t("website.test.page") }), pick]),
        el("label", { class: "lang-field" }, [el("span", { text: t("website.test.count") }), count]),
        kit.button({ label: t("website.test.plan_button"), kind: "secondary", disabled: asking(state, "test") || !test.stems.length,
          onClick: function () { ctx.op("planTest", { stem: pick.value, count: Number(count.value) }); } })]),
      test.planFailed ? noteLine("problem", test.planFailed.line, logButton(test.planFailed.logRef, ctx)) : null,
      planBlock(state, ctx), test.plan ? null : [barFor(state, "test", ctx), kit.runSlot(anchor("test"))]], false, { fact: testFact });
  }

  /** Python or the tool is missing: the same unavailable card as every tab, with its one fix button. */
  function unavailableCard(state, ctx) {
    const p = state.prereq || {};
    const params = { minimum: p.minimum || "3.11", version: p.version || t("kit.unknown"), path: p.path || t("kit.unknown") };
    const kind = p.state === "no_python" || p.state === "old_python" || p.state === "no_folder" ? p.state : "no_tool";
    const action = kind === "no_folder"
      ? { label: t("overview.prereq.open_folder"), onClick: function () { ctx.command("vscode.openFolder"); } }
      : { label: t("overview.prereq.open_settings"), onClick: function () { ctx.command("workbench.action.openSettings"); } };
    return kit.unavailable({ title: t("overview.prereq." + kind + ".title", params), why: t("overview.prereq." + kind + ".why", params), action: action });
  }

  /** The cards, in order. A failed read shows its failure and nothing that would only fail the same way. */
  function cards(state, ctx) {
    // A failed read, or a project with no website, shows the intro alone: the other cards would have nothing to act on.
    if (state.read.state === "failed" || state.read.state === "not_applicable") { return [introCard(state, ctx)]; }
    // The languages, the page texts and the build are every visit's work; the rest is set up once or used now and then.
    return [introCard(state, ctx), gateCard(state, ctx).node, textsCard(state, ctx).node, buildCard(state, ctx).node,
      kit.more({ id: "website.more", children: [sitemapCard(state, ctx).node, generatorsCard(state, ctx).node, scopeCard(state, ctx).node,
        testCard(state, ctx).node] }).node];
  }

  root.SaropaScreen.register("website", {
    /** Called once: the tab's region. */
    mount: function (node) {
      holder = el("div", { class: "kit-tab lang web-tab", role: "region", "aria-label": t("website.aria") });
      body = el("div", { class: "lang-body" });
      holder.appendChild(body);
      node.appendChild(holder);
    },

    /** A new state: redrawn whole, but only when it changed, so an unrelated refresh never wipes a value being typed. */
    update: function (state, ctx) {
      if (!body) { return; }
      const key = JSON.stringify(state);
      if (key === lastKey) { return; }
      lastKey = key;
      body.replaceChildren();
      kit.append(body, state.view === "unavailable" ? [unavailableCard(state, ctx)] : cards(state, ctx));
    },

    /** The tab is going away. */
    destroy: function () {
      if (holder) { holder.remove(); }
      holder = body = null;
      lastKey = null;
      pickStem = null;
      pickCount = null;
    }
  });
})(typeof window !== "undefined" ? window : globalThis);
