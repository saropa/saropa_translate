/*
 * Parts shared by Setup > Compare Models (tabs/benchmark.js) and the Speed test section of Setup > Engine
 * (tabs/engines.js): a language's name, a date, the labeled checkbox and pick list, and the speed test itself
 * (extension side: screens/tabs/benchmarkSpeed.ts). Kept once, so both screens spell and behave the same.
 *
 * Text goes in with textContent only (kit.el). Loaded after kit.js and before the two tabs.
 */
(function (root) {
  "use strict";

  const kit = root.SaropaKit;
  const el = kit.el;

  /** The reader's language, for names, dates and numbers. */
  function readerLanguage() {
    return root.document.documentElement.getAttribute("lang") || "en";
  }

  /** A language's name in the reader's language; the code when the platform has none. */
  function languageName(code) {
    try {
      const names = new Intl.DisplayNames([readerLanguage()], { type: "language" });
      return names.of(code) || code;
    } catch (_err) {
      return code;
    }
  }

  /** A date ("2026-11-29" or a start time) for a list or a line. */
  function day(value, ctx) {
    if (!value) { return ctx.t("kit.unknown"); }
    // A bare date is read as local noon, so no time zone moves it to the day before.
    const ms = Date.parse(String(value).length === 10 ? value + "T12:00:00" : value);
    if (Number.isNaN(ms)) { return ctx.t("kit.unknown"); }
    return new Date(ms).toLocaleDateString(readerLanguage(), { month: "short", day: "numeric", year: "numeric" });
  }

  /** A labeled checkbox or radio button that reports its new value. `key` lets a redraw keep the keyboard on it. */
  function choice(type, name, key, checked, locked, label, onChange) {
    const input = el("input", { type: type, name: name, dataset: { key: key } });
    input.checked = checked;
    input.disabled = locked;
    // A choice whose handler throws is reported and drawn in its card (the control itself stays as the person set it).
    input.addEventListener("change", kit.guard("bench choice " + key, function () { onChange(input.checked); },
      function (report) { kit.showError(input, report); }));
    return el("label", { class: "bench-choice" }, [input, label]);
  }

  /** A labeled pick list. options: [[value, text]]. */
  function pick(key, label, options, chosen, locked, onChange) {
    const select = el("select", { class: "bench-select", dataset: { key: key }, "aria-label": label },
      options.map(function (o) { return el("option", { value: o[0], selected: o[0] === chosen, text: o[1] }); }));
    select.value = chosen;
    select.disabled = locked;
    // Same trap as choice(): the failure is drawn beside the list and the reported error leaves the list usable.
    select.addEventListener("change", kit.guard("bench pick " + key, function () { onChange(select.value); },
      function (report) { kit.showError(select, report); }));
    return el("label", { class: "bench-pick" }, [el("span", { text: label }), select]);
  }

  /** One setting's result per row. */
  function speedTable(result, ctx) {
    const t = ctx.t;
    const head = ["slots", "batch", "rate", "failed", "changed", "wrong"].map(function (k) {
      return el("th", { scope: "col", text: t("benchmark.speed.col." + k) });
    });
    const rows = result.rows.map(function (r) {
      return el("tr", { class: r.setting === result.best ? "bench-best" : null }, [
        kit.number(r.slots), kit.number(r.batch),
        r.strings_per_min === null ? t("kit.not_tested") : kit.number(Math.round(r.strings_per_min)),
        kit.number(r.parked + r.hard + r.transient),
        t("benchmark.speed.of", { part: kit.number(r.changed), total: kit.number(r.compared) }),
        r.wrong === null ? t("benchmark.speed.unrated") : t("benchmark.speed.of", { part: kit.number(r.wrong), total: kit.number(r.judged) })
      ].map(function (v) { return el("td", { text: String(v) }); }));
    });
    return el("div", { class: "bench-table-box" },
      el("table", { class: "bench-table" }, [el("thead", {}, el("tr", {}, head)), el("tbody", {}, rows)]));
  }

  /** The verdict and the next action of the newest speed test. */
  function speedResult(result, ctx, locked) {
    const t = ctx.t;
    // Its numbers could not be read: the sentence names the button that makes new ones, and the log is one click away.
    if (result.error) {
      return [kit.failure({ line: t("benchmark.speed.unreadable"), fix: t("benchmark.speed.unreadable_fix"),
        log: result.errorLog, onOpenLog: result.errorRef ? function () { ctx.openRef(result.errorRef); } : null })];
    }
    const best = result.rows.filter(function (r) { return r.setting === result.best; })[0];
    let verdict = t("benchmark.speed.best.none");
    if (best) {
      verdict = best.slots === 1 && best.batch === 1 ? t("benchmark.speed.best.same")
        : t("benchmark.speed.best.other", { slots: kit.number(best.slots), batch: kit.number(best.batch),
          // Two decimals: a gain of 1.4 times must not read as 1.
          times: new Intl.NumberFormat(readerLanguage(), { maximumFractionDigits: 2 }).format(best.speedup || 0) });
    }
    const act = function (op) {
      const button = kit.button({ label: t("benchmark.speed.action." + op), kind: "secondary", disabled: locked,
        onClick: function () { ctx.op(op); } });
      button.dataset.key = op;
      return button;
    };
    const open = function (ref, key) {
      return ref ? kit.button({ copyPath: true, label: t(key), kind: "secondary", busyOnClick: false, onClick: function () { ctx.openRef(ref); } }) : null;
    };
    const rated = result.rows.some(function (r) { return r.wrong !== null; });
    // Density limit: the table and the judging-sheet and report buttons sit in one labeled expander, so a finished
    // test shows its date, verdict and next step, and everything else is one click away. Nothing was removed.
    // Style guide 7.17: the pill counts the table's rows (one per model measured), 0 included.
    const details = kit.fold({ id: "engines.speed.details", title: t("benchmark.speed.details"), note: t("benchmark.speed.details_note"),
      count: result.rows.length, countLabel: kit.tp("benchmark.count.rows", result.rows.length), class: "bench-details", children: [speedTable(result, ctx),
        el("div", { class: "kit-actions bench-tools" }, [act("speedSheets"), open(result.sheetRef, "benchmark.open.sheet"),
          act("speedReport"), open(result.reportRef, "benchmark.open.report")])] });
    return [
      el("h3", { class: "bench-heading", text: t("benchmark.speed.results",
        { date: day(result.started, ctx), language: languageName(result.locale), count: kit.number(result.strings) }) }),
      el("p", { class: "bench-count", text: verdict }),
      result.complete ? null : el("p", { class: "kit-muted", text: t("benchmark.speed.partial") }),
      el("p", { class: "kit-muted", text: t(rated ? "benchmark.speed.next.rated" : "benchmark.speed.next.rate") }),
      details.node
    ];
  }

  /** The line a click leaves in the section, with its fix button where one clears it. */
  function speedNote(note, ctx, locked) {
    const params = Object.assign({}, note.params || {});
    if (typeof params.count === "number") { params.count = kit.number(params.count); }
    // A neutral note is plain text: no icon and no frame (style guide 7.11).
    const mark = note.level === "neutral" ? null : note.level;
    return el("div", { class: "bench-line", role: "status" }, [
      mark ? kit.status({ level: mark, compact: true }).node : null,
      el("span", { text: ctx.t(note.key, params) }),
      note.fix ? kit.button({ label: ctx.t("benchmark.speed.action." + note.fix), kind: "secondary", disabled: locked,
        busyOnClick: false, onClick: function () { ctx.op(note.fix); } }) : null]);
  }

  /**
   * The body of the Speed test section. `section` is the extension's speedSection: still reading, unreadable (with
   * Try Again), or the choices, the two buttons, the note, the run bar's place and the last result.
   */
  function speed(section, ctx, locked) {
    const t = ctx.t;
    // What the last click led to, also while there is nothing else to draw.
    const left = section.note ? speedNote(section.note, ctx, false) : null;
    if (section.state === "checking") {
      return [left, el("p", { class: "kit-muted", text: t("benchmark.speed.checking") })];
    }
    if (section.state === "failed") {
      return [left, kit.failure({ line: t("benchmark.speed.not_read"), fix: t("benchmark.speed.not_read_fix"),
        onOpenLog: section.logRef ? function () { ctx.openRef(section.logRef); } : null,
        retry: { label: t("benchmark.speed.action.speedCheck"), onClick: function () { ctx.op("speedCheck"); } } })];
    }
    const view = section.view;
    const group = function (key) {
      return el("fieldset", { class: "bench-set bench-set-row" }, [el("legend", { text: t("benchmark.speed." + key) }),
        view.lists[key].values.map(function (v) {
          return choice("checkbox", "bench-speed-" + key, "speed-" + key + "-" + v, view.lists[key].chosen.indexOf(v) >= 0,
            locked, el("span", { text: v }), function (on) { ctx.op("speedList", { key: key, value: v, on: on }); });
        })]);
    };
    const select = function (key, label, list, text) {
      return pick("speed-" + key, t(label), list.values.map(function (v) { return [v, text(v)]; }), list.chosen, locked,
        function (value) { ctx.op("speedPick", { key: key, value: value }); });
    };
    // Gray: the Engine page's one blue button belongs to its setup steps (style guide 5.1).
    const run = kit.button({ label: t("benchmark.speed.action.speedRun"), kind: "secondary", busyOnClick: false,
      disabled: locked || !section.translation || !view.ready, onClick: function () { ctx.op("speedRun"); } });
    run.dataset.key = "speed-run";
    const preview = kit.button({ label: t("benchmark.speed.action.speedPreview"), kind: "secondary", busyOnClick: false,
      disabled: locked || !view.ready, onClick: function () { ctx.op("speedPreview"); } });
    preview.dataset.key = "speed-preview";
    // Density limit: the five choices are one labeled expander. It opens by itself while nothing is chosen
    // (view.ready is false), since the note under the buttons then asks for a choice inside it; otherwise it is
    // closed and the Run and Preview buttons stand beside the intro.
    // The pill counts the choices inside: the slots and batches groups plus the language, size and repeats pickers (5).
    const choiceCount = 5;
    const choices = kit.fold({ id: "engines.speed.choices", title: t("benchmark.speed.choices"), note: t("benchmark.speed.choices_note"),
      count: choiceCount, countLabel: kit.tp("benchmark.count.choices", choiceCount), class: "bench-choices", open: !view.ready, children: [group("slots"), group("batches"),
        el("div", { class: "bench-picks" }, [
          select("locale", "benchmark.speed.locale", view.languages, languageName),
          select("size", "benchmark.speed.size", view.picks.size, function (v) { return t("benchmark.speed.size." + v); }),
          select("repeats", "benchmark.speed.repeats", view.picks.repeats, function (v) { return v; })
        ])] });
    return [el("div", { class: "bench-stack" }, [
      el("p", { class: "kit-muted", text: t("benchmark.speed.intro") }),
      choices.node,
      view.ready ? null : el("p", { class: "kit-muted", text: t("benchmark.speed.note.pick") }),
      // A build flag nothing here can change, so it is plain information.
      section.translation ? null : el("p", { class: "kit-muted", text: t("benchmark.off") }),
      el("div", { class: "kit-actions" }, [run, preview]),
      // The note sits under the buttons that caused it; its fix button is in the same place.
      view.note ? speedNote(view.note, ctx, locked) : null,
      kit.runSlot("speed"),
      view.result ? speedResult(view.result, ctx, locked) : el("p", { class: "kit-muted", text: t("benchmark.speed.none") })
    ])];
  }

  // ------------------------------------------------------------------ the rating out of 10

  /** A rating with one decimal in the reader's number format ("9.6"). */
  function ratingNumber(value) {
    return new Intl.NumberFormat(readerLanguage(), { minimumFractionDigits: 1, maximumFractionDigits: 1 }).format(value);
  }

  /**
   * A rating as words for a screen: "9.6/10", or the gray "not tested" (style guide 4: never 0) when the rating is
   * absent or under the minimum of strings. `untested` tells the caller to class the node gray.
   */
  function ratingWords(ctx, value) {
    if (typeof value !== "number" || !isFinite(value)) { return { text: ctx.t("kit.not_tested"), untested: true }; }
    return { text: ctx.t("benchmark.rating.value", { value: ratingNumber(value) }), untested: false };
  }

  /**
   * The (i) mark: an icon whose tooltip is one sentence and which opens nothing (style guide 5.2). Focusable and named
   * by the same words, so a keyboard or screen reader user reads it too.
   */
  function infoMark(text) {
    return el("span", { class: "bench-info", title: text, tabindex: "0", role: "img", "aria-label": text }, kit.icon("info"));
  }

  /** One language's line inside the details: flag and name, its rating or the gray words, the strings behind it, then its notes. */
  function ratingLanguage(ctx, lang) {
    const words = ratingWords(ctx, lang.value);
    const counts = typeof lang.tested === "number" && typeof lang.passed === "number"
      ? ctx.t("benchmark.rating.counts", { passed: kit.number(lang.passed), tested: kit.number(lang.tested) }) : null;
    return el("li", { class: "bench-rating-lang" }, [
      el("div", { class: "bench-line" }, [
        el("span", { class: "bench-lang" }, [kit.flag(lang.locale), el("span", { text: languageName(lang.locale) })]),
        el("span", { class: words.untested ? "is-untested" : null, text: words.text }),
        counts ? el("span", { class: "engines-small kit-muted", text: counts }) : null]),
      lang.notes.length ? el("ul", { class: "bench-rating-notes" }, lang.notes.map(function (n) { return el("li", { text: n }); })) : null]);
  }

  /**
   * The details of a rating, in one fold of the same card (owner ruling: the (i) holds one sentence; the per-language
   * ratings and the finding sentences go here, nothing is hidden). A language's sentences are listed under that
   * language only: the overall note repeats them, so it is drawn only when no language is listed (each fact once).
   * The pill counts the languages inside, 0 included (style guide 7.17).
   */
  function ratingDetails(ctx, view, id) {
    const languages = view.languages || [];
    const body = [
      // An overall figure that pooled no language (tested 0) has no basis line: the languages below say why.
      view.tested > 0 && typeof view.passed === "number"
        ? el("p", { class: "kit-muted", text: ctx.t("benchmark.rating.basis",
          { passed: kit.number(view.passed), tested: kit.number(view.tested) }) }) : null,
      languages.length ? el("ul", { class: "bench-rating-langs" }, languages.map(function (l) { return ratingLanguage(ctx, l); }))
        : (view.notes || []).length ? el("ul", { class: "bench-rating-notes" }, view.notes.map(function (n) { return el("li", { text: n }); })) : null,
      view.date ? el("p", { class: "engines-small kit-muted", text: ctx.t("benchmark.rating.measured", { date: day(view.date, ctx) }) }) : null
    ];
    return kit.fold({ id: id, title: ctx.t("benchmark.rating.details"), count: languages.length,
      countLabel: kit.tp("benchmark.rating.languages", languages.length), class: "bench-rating-fold", children: body });
  }

  /**
   * One model's rating: the label, "9.6/10" (or the gray "not tested"), the (i) with the one fixed sentence, and the
   * details fold. `view` is the extension's RatingView (screens/ratingView.ts) or null (nothing measured).
   * opts: {id: the fold's remembered id, after: a node drawn under it (the way to get a rating when there is none)}.
   * Vendor figures never come here: the extension builds the view from measured records only.
   */
  function rating(ctx, view, opts) {
    const o = opts || {};
    const words = ratingWords(ctx, view ? view.value : null);
    // No view at all means nothing was ever rated: the (i) says so; a view always carries the fixed sentence.
    const info = view && view.scope ? view.scope : ctx.t("benchmark.rating.info_none");
    return el("div", { class: "bench-rating" }, [
      el("div", { class: "bench-rating-head" }, [
        el("span", { class: "engines-small", text: ctx.t("benchmark.rating.label") }),
        el("strong", { class: words.untested ? "is-untested" : null, text: words.text }),
        infoMark(info)]),
      view ? ratingDetails(ctx, view, o.id || "bench.rating").node : null,
      o.after || null]);
  }

  root.SaropaBench = { languageName: languageName, day: day, choice: choice, pick: pick, speed: speed,
    rating: rating, ratingWords: ratingWords, infoMark: infoMark };
})(typeof window !== "undefined" ? window : globalThis);
