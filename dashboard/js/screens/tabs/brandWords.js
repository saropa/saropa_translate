/*
 * Setup > Languages > Brand words: which words stay as written in every translation, for a developer who does not read
 * the target language (plan Phase 7, Decision 8). Drawn by languages.js as a section of the Tone and wording fold; the controller is
 * extension/src/screens/tabs/brandWords.ts and the view it sends is `state.brands`.
 *
 * Parts of the fold, top to bottom:
 *   1. One plain sentence: these words are kept as written in every language, with how many apply to this project.
 *   2. Suggested words: a spinner and a status while the project's texts are read (a read-only check that runs when
 *      the page opens, no button), then one row per word with how many texts use it and example texts. Accept and
 *      Not a Brand apply at once, with no question; the row then says what happened and offers Undo in the same row.
 *   3. Add Word: a field and a button for a word of the developer's own; its line offers Undo.
 *   4. Words kept as written: the words added here (each with its remove x), the project's own names kept in English
 *      (read only here, edited in the part above), the words set for every project in the tool's settings (read only),
 *      and, behind one toggle, the built-in words, each with Switch Off for this project only.
 *
 * Warnings here and their fix, in the same part (style guide 7.11):
 *   - the words could not be read: the failed line with Check Again and Open Log, also on the closed header;
 *   - a change could not be saved: the row's line says what failed, why and what to do, with Open Log;
 *   - nothing else is a warning: a suggestion is a choice, a switched-off word is a choice.
 *
 * Nothing is hidden: the long lists sit behind labelled toggles, the explanation behind an (i) tooltip.
 */
(function (root) {
  "use strict";

  const kit = root.SaropaKit;
  const i18n = root.SaropaI18n;
  const t = i18n.t;
  const el = kit.el;
  const tp = kit.tp;

  // Which toggles are open, kept here because the page is redrawn whole on every state change.
  const opened = {};

  /**
   * The state of one show/hide toggle (a link-look button, each built where it is used so its label key is a literal):
   * the choice is kept by `key` because the page is redrawn whole on every state change, `target` is hidden unless the
   * choice is open, and `flip` is the button's click: it shows or hides `target` with no round trip to the extension,
   * swaps the label to the other wording and keeps aria-expanded true to what is shown.
   */
  function toggleState(key, target) {
    target.hidden = !opened[key];
    return {
      open: function () { return Boolean(opened[key]); },
      flip: function (node, showText, hideText) {
        opened[key] = !opened[key];
        target.hidden = !opened[key];
        // The button's own label span (kit.button), found without a selector.
        const label = Array.prototype.filter.call(node.children, function (c) { return String(c.className || "").indexOf("btn-label") >= 0; })[0];
        if (label) { label.textContent = opened[key] ? hideText : showText; }
        node.setAttribute("aria-expanded", String(opened[key]));
      }
    };
  }

  /** An (i) icon whose tooltip is `text`: focusable and named by the same words, not a control. */
  function infoTip(text) {
    return el("span", { class: "lang-info", title: text, tabindex: "0", role: "img", "aria-label": text }, kit.icon("info"));
  }

  /** A small title for a part of the fold, with an optional (i) tooltip. */
  function part(titleKey, tip, children) {
    return el("div", { class: "lang-section" }, [
      el("h3", { class: "lang-sub" }, [el("span", { text: t(titleKey) }), tip ? infoTip(tip) : null])
    ].concat(children));
  }

  /** The Open Log button of a failed change, or null. */
  function logButton(ref, ctx) {
    return ref ? kit.button({ copyPath: true, label: t("kit.run.open_log"), kind: "secondary", icon: "go-to-file", busyOnClick: false,
      onClick: function () { ctx.openRef(ref); } }) : null;
  }

  /**
   * A result line in its row: the level's one marker, the sentence, Undo when the controller offers one, the log of a
   * failure, and a close x. Undo and close both send the row's key.
   */
  function resultLine(line, key, ctx, busy) {
    if (!line) { return null; }
    return el("p", { class: "lang-note brand-line", role: "status" }, [
      kit.status({ level: line.level === "ok" ? "ok" : line.level === "problem" ? "problem" : "neutral", compact: true }).node,
      el("span", { text: line.text }),
      line.undo ? kit.button({ label: t("languages.brands.undo"), kind: "secondary", busyOnClick: false, disabled: Boolean(busy),
        onClick: function () { ctx.op("brandUndo", { key: key }); } }) : null,
      logButton(line.logRef, ctx),
      kit.iconButton("close", t("languages.brands.close"), function () { ctx.op("brandClose", { key: key }); })]);
  }

  /** One example text of a suggestion, quoted so a short one reads as text and not as a label. */
  function exampleLine(text) {
    return el("li", { class: "brand-example kit-muted", text: "“" + text + "”" });
  }

  /** One suggested word: the word, how many texts use it, example texts, Accept and Not a Brand. */
  function suggestionRow(s, b, ctx) {
    const busy = b.busy === s.key;
    const decided = Boolean(s.decided);
    const examples = s.examples || [];
    const head = el("div", { class: "lang-row-main" }, [
      el("code", { class: "lang-name brand-term", text: s.term }),
      el("span", { class: "kit-muted", text: tp("languages.brands.uses", s.count, { count: kit.number(s.count) }) }),
      decided ? null : [
        kit.button({ label: t("languages.brands.accept"), kind: "secondary", busyOnClick: false, disabled: Boolean(b.busy),
          title: t("languages.brands.accept_tip", { term: s.term }), onClick: function () { ctx.op("brandAccept", { term: s.term }); } }),
        kit.button({ label: t("languages.brands.reject"), kind: "secondary", busyOnClick: false, disabled: Boolean(b.busy),
          title: t("languages.brands.reject_tip", { term: s.term }), onClick: function () { ctx.op("brandReject", { term: s.term }); } })],
      busy ? kit.spinner(t("languages.brands.saving")) : null
    ].reduce(function (all, x) { return all.concat(x); }, []));
    // The first example is always shown (a developer decides from a real sentence); the others are one click away.
    const list = examples.length ? el("ul", { class: "lang-list brand-examples" }, [exampleLine(examples[0])]) : null;
    const rest = examples.length > 1 ? el("ul", { class: "lang-list brand-examples" }, examples.slice(1).map(exampleLine)) : null;
    const view = rest ? toggleState(s.key, rest) : null;
    const showMore = t("languages.brands.more", { count: kit.number(examples.length - 1) });
    const more = rest ? kit.button({ label: view.open() ? t("languages.brands.fewer") : t("languages.brands.more", { count: kit.number(examples.length - 1) }),
      kind: "link", busyOnClick: false, onClick: function () { view.flip(more, showMore, t("languages.brands.fewer")); } }) : null;
    if (more) { more.setAttribute("aria-expanded", String(view.open())); }
    return el("li", { class: "lang-row brand-row", dataset: { brand: s.term } }, [head, decided ? null : list, decided ? null : rest,
      decided ? null : more,
      resultLine(s.line, s.key, ctx, b.busy)]);
  }

  /** The suggested words: a spinner and status while reading, the rows, or the plain "none" sentence. */
  function suggestions(b, ctx) {
    const checking = b.status === "checking";
    const rows = b.suggestions || [];
    const body = [];
    if (checking) {
      // A read-only check that started by itself: the spinner and its status say so, no button is needed.
      body.push(el("p", { class: "lang-note", role: "status" }, [kit.status({ level: "checking", compact: true }).node,
        el("span", { text: t("languages.brands.reading") })]));
    }
    if (rows.length) {
      body.push(el("ul", { class: "lang-list brand-suggestions" }, rows.map(function (s) { return suggestionRow(s, b, ctx); })));
    } else if (!checking && b.strings !== null) {
      body.push(el("p", { class: "kit-muted", text: tp("languages.brands.none", b.strings, { count: kit.number(b.strings) }) }));
    }
    return part("languages.brands.suggested", t("languages.brands.suggested_about"), body);
  }

  /** The Add Word field and its line. */
  function addPart(b, ctx) {
    const input = el("input", { type: "text", class: "lang-input", maxlength: "100" });
    input.setAttribute("aria-label", t("languages.brands.field"));
    input.setAttribute("placeholder", t("languages.brands.placeholder"));
    const add = function () { ctx.op("brandAdd", { term: input.value }); };
    // Enter in the field adds, as a form would.
    kit.listen(input, "keydown", "brandWords addPart: input keydown", function (e) { if (e.key === "Enter") { e.preventDefault(); add(); } });
    return part("languages.brands.add_title", t("languages.brands.add_about"), [
      el("div", { class: "kit-actions" }, [input, kit.button({ label: t("languages.brands.add"), kind: "secondary", busyOnClick: false,
        disabled: Boolean(b.busy), onClick: add })]),
      resultLine(b.addLine, "new", ctx, b.busy)]);
  }

  /** A read-only list of words with its sentence saying where it is edited. */
  function readOnlyList(titleKey, words, whereKey) {
    if (!words || !words.length) { return null; }
    return el("div", { class: "brand-layer" }, [
      el("p", { class: "lang-sub" }, [el("span", { text: tp(titleKey, words.length, { count: kit.number(words.length) }) })]),
      el("ul", { class: "brand-chips" }, words.map(function (w) { return el("li", {}, el("code", { text: w })); })),
      el("p", { class: "kit-muted", text: t(whereKey) })]);
  }

  /** The words added here, each with its remove x and its own line. */
  function addedList(b, ctx) {
    const rows = b.added || [];
    if (!rows.length) { return null; }
    return el("div", { class: "brand-layer" }, [
      el("p", { class: "lang-sub" }, [el("span", { text: tp("languages.brands.added", rows.length, { count: kit.number(rows.length) }) })]),
      el("ul", { class: "lang-list" }, rows.map(function (r) {
        return el("li", { class: "lang-row" }, [
          el("div", { class: "lang-row-main" }, [el("code", { class: "lang-name", text: r.term }),
            // A word already taken out only keeps its line (with Undo); the x is for a word still on the list.
            r.listed ? kit.iconButton("close", t("languages.brands.remove", { term: r.term }), function () { ctx.op("brandRemove", { term: r.term }); }) : null]),
          resultLine(r.line, r.key, ctx, b.busy)]);
      }))]);
  }

  /** The built-in words behind one toggle; each can be switched off for this project, never for the others. */
  function builtIn(b, ctx) {
    const words = b.shipped || [];
    if (!words.length) { return null; }
    const offCount = words.filter(function (w) { return Boolean(w.off); }).length;
    const list = el("ul", { class: "lang-list brand-shipped" }, words.map(function (w) {
      const off = Boolean(w.off);
      return el("li", { class: "lang-row" }, [
        el("div", { class: "lang-row-main" }, [
          el("code", { class: "lang-name", text: w.term }),
          off ? el("span", { class: "kit-muted", text: t(w.off === "all" ? "languages.brands.off_all" : "languages.brands.off_project") }) : null,
          // Switched off for every project is set outside this fold: it is shown as a fact, never as a button that cannot work.
          w.off === "all" ? null : kit.button({ label: t(off ? "languages.brands.switch_on" : "languages.brands.switch_off"),
            kind: "secondary", busyOnClick: false, disabled: Boolean(b.busy),
            title: t(off ? "languages.brands.switch_on_tip" : "languages.brands.switch_off_tip", { term: w.term }),
            onClick: function () { ctx.op("brandSwitch", { term: w.term, off: !off }); } })]),
        resultLine(w.line, w.key, ctx, b.busy)]);
    }));
    const view = toggleState("shipped", list);
    const showText = t("languages.brands.shipped_show", { count: kit.number(words.length - offCount) });
    const toggler = kit.button({ label: view.open() ? t("languages.brands.shipped_hide") : t("languages.brands.shipped_show", { count: kit.number(words.length - offCount) }),
      kind: "link", busyOnClick: false, onClick: function () { view.flip(toggler, showText, t("languages.brands.shipped_hide")); } });
    toggler.setAttribute("aria-expanded", String(view.open()));
    return el("div", { class: "brand-layer" }, [
      el("p", { class: "lang-sub" }, [el("span", { text: t("languages.brands.shipped_title") }), infoTip(t("languages.brands.shipped_about"))]),
      toggler, list]);
  }

  /** The failed read: what failed, why, what to do, with Check Again and the log. */
  function failedPart(b, ctx) {
    if (!b.error) { return null; }
    return el("div", { class: "lang-note brand-failed", role: "status" }, [
      kit.status({ level: "problem", compact: true }).node,
      el("span", { text: t("languages.brands.failed", { reason: b.error.line }) + (b.stale ? " " + t("languages.brands.stale") : "") }),
      kit.button({ label: t("languages.brands.check_again"), kind: "secondary", busyOnClick: false, onClick: function () { ctx.op("brandRecheck"); } }),
      logButton(b.error.logRef, ctx)]);
  }

  /**
   * The Brand words section of the Tone and wording fold (a flat section, never a fold of its own: the page keeps
   * two fold headers). Returns {node, reveal, level, word, fixes}: `reveal` is true when a result line or a failure
   * must open the fold around it, and `level`, `word` and `fixes` are what the closed fold's header says for this
   * section (a spinner while the words are read, a failure with its Check Again button). Null with no project.
   */
  function section(b, ctx) {
    if (!b) { return null; }
    // A line inside the built-in list (a Switch Off result) must be visible: that list opens with it.
    if ((b.shipped || []).some(function (w) { return Boolean(w.line); })) { opened.shipped = true; }
    const waiting = (b.suggestions || []).filter(function (s) { return !s.decided; }).length;
    const checking = b.status === "checking";
    const failed = b.status === "failed";
    const node = el("div", { class: "lang-section brand-section", dataset: { section: "brands" } }, [
      el("h3", { class: "lang-sub" }, [el("span", { text: t("languages.brands.title") }),
        // The pill counts the words waiting for a decision, named by its unit for a screen reader.
        kit.pill(el("span", { class: "kit-count", text: kit.number(waiting) }), waiting,
          tp("languages.brands.waiting", waiting, { count: kit.number(waiting) })),
        infoTip(t("languages.brands.about"))]),
      el("p", { class: "kit-muted", text: tp("languages.brands.intro", b.effective, { count: kit.number(b.effective) }) }),
      failedPart(b, ctx),
      suggestions(b, ctx),
      addPart(b, ctx),
      // The target of "[the list below](here:brands-kept)" in a failed read's stale note.
      el("div", { dataset: { anchor: "brands-kept" } }, part("languages.brands.kept_title", t("languages.brands.kept_about"), [
        addedList(b, ctx),
        readOnlyList("languages.brands.project_terms", b.projectTerms, "languages.brands.project_where"),
        readOnlyList("languages.brands.tool_wide", b.toolWide, "languages.brands.tool_where"),
        builtIn(b, ctx)])),
      kit.runSlot("brands")
    ]);
    const lines = [b.addLine].concat((b.suggestions || []).map(function (s) { return s.line; }),
      (b.added || []).map(function (a) { return a.line; }), (b.shipped || []).map(function (w) { return w.line; }));
    return {
      node: node,
      // A result line or a failure must not sit in a closed fold.
      reveal: failed || lines.some(Boolean),
      level: checking ? "checking" : failed ? "problem" : null,
      word: checking ? t("languages.brands.reading_word") : failed ? t("languages.brands.failed_word") : null,
      // A failed read says so on the closed header, with its fix, so nobody has to open the fold to find it.
      fixes: failed ? [{ text: t("languages.brands.failed_header"), label: t("languages.brands.check_again"),
        onClick: function () { ctx.op("brandRecheck"); } }] : []
    };
  }

  root.SaropaBrandWords = { section: section };
})(typeof window !== "undefined" ? window : globalThis);
