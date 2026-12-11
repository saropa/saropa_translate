/*
 * Setup > Compare Models (plan 7.9; was Run > Benchmark): the screen side of extension/src/screens/tabs/benchmark.ts.
 *
 * Top to bottom: what to compare (size, the chosen models, the request count) with the one primary
 * button, the inline confirmation, then the last results as two bars per model with the gate verdict,
 * and the results' forward step "Use {model} as Default" when the best passing model is not the default.
 * The line a click leaves behind is drawn in the card of that button, never between the cards.
 * The full model list, the exact model tags and the tools that work on results are folded away, so the
 * last results are in view when the tab opens. Developer choices are one closed block.
 *
 * Below the results, the "Try a model" card (UI plan 4.8, work item 16; extension benchmarkTrial.ts): one model on
 * 20 sample texts against the default (moved from Setup > Engine), and on this project's first texts as a preview
 * that writes nothing until "Use These {n} Translations", which then offers the shared Undo in the same card.
 *
 * Rules kept here: text goes in with textContent only (kit.el); the results bars are kept between
 * updates so a new value moves instead of redrawing; while the confirmation bar is open or a run is
 * under way the choices are locked, so what was counted is what runs; the Run Comparison button is
 * hidden while the bar shows, so the tab never has two primary buttons.
 */
(function (root) {
  "use strict";

  const kit = root.SaropaKit;
  const el = kit.el;
  // The gate verdicts of bench-report.v1 as the shared status levels.
  // A failed gate is a measured fact that nothing on this screen can clear (the fix is another model),
  // so it is neutral info, not a warning (style guide 7.11). Only "incomplete" has a fix: see nextStep().
  const VERDICT_LEVELS = { pass: "ok", fail: "neutral", incomplete: "attention" };

  /** A language's name in the reader's language; the code when the platform has none. */
  function languageName(code) {
    try {
      const names = new Intl.DisplayNames([root.document.documentElement.getAttribute("lang") || "en"], { type: "language" });
      return names.of(code) || code;
    } catch (_err) {
      return code;
    }
  }

  /** A share (0 to 1) as a percent with one decimal, so 0.4% broken does not read as 0%. */
  function share(value, ctx) {
    const lang = root.document.documentElement.getAttribute("lang") || "en";
    return ctx.t("kit.fmt.pct", { value: new Intl.NumberFormat(lang, { maximumFractionDigits: 1 }).format(value * 100) });
  }

  /** A date ("2026-11-29" or a start time) for a list or a line. */
  function day(value, ctx) {
    if (!value) { return ctx.t("kit.unknown"); }
    // A bare date is read as local noon, so no time zone moves it to the day before.
    const ms = Date.parse(String(value).length === 10 ? value + "T12:00:00" : value);
    if (Number.isNaN(ms)) { return ctx.t("kit.unknown"); }
    return new Date(ms).toLocaleDateString(root.document.documentElement.getAttribute("lang") || "en",
      { month: "short", day: "numeric", year: "numeric" });
  }

  /** A model's size when known. Its tag is not shown here (style guide 3.3); see the model details. */
  function sizeLine(model, ctx) {
    return model.bytes ? el("span", { class: "bench-variant",
      text: ctx.t("benchmark.model.size", { size: (model.bytes / 1e9).toFixed(1) }) }) : null;
  }

  /**
   * A closed section (the shared collapsible part, which keeps the user's choice across redraws).
   * extra: {count, level, word, class} for its header.
   */
  function fold(name, label, children, extra) {
    const made = kit.fold(Object.assign({ id: "benchmark." + name, title: label, children: children }, extra || {}));
    made.node.classList.add("bench-fold");
    // redraw() puts the keyboard back on the control with the same key.
    made.node.querySelectorAll("summary")[0].dataset.key = "fold-" + name;
    return made.node;
  }

  /** "Qwen 3.5, 9B (Usual settings)": two contestants can be one model with different settings. */
  function fullName(model, ctx) {
    return ctx.t("benchmark.model.named", { name: model.name, variant: ctx.t("benchmark.variant." + model.id) });
  }

  // The tool's gate reasons, each to its plain sentence; {value} is the measured number.
  const REASONS = [
    [/^hard failures after retry: FAIL \((.+)\)$/, "broken"],
    [/^ICU breaks: FAIL \((.+)\)$/, "plurals"],
    [/^prompt leaks: FAIL \((.+)\)$/, "leaks"],
    [/^W rate: FAIL \((.+)\)$/, "wrong"],
    [/^blind W rate: not judged$/, "not_judged"],
    [/^GPU fit: not measured$/, "fit_unknown"],
    [/^GPU fit: FAIL/, "fit"],
    [/^spare VRAM: not measured$/, "spare_unknown"],
    [/^spare VRAM: FAIL \((.+)\)$/, "spare"],
    [/^median latency: FAIL \((.+) s\)$/, "slow"],
    [/^latency: not measured$/, "speed_unknown"],
    [/^locale (.+): FAIL/, "language"]
  ];

  /** A gate reason in plain words; one the screen does not know points to the report. */
  function plainReason(reason, ctx) {
    for (let i = 0; i < REASONS.length; i += 1) {
      const found = REASONS[i][0].exec(String(reason));
      if (found) {
        const value = REASONS[i][1] === "language" ? languageName(found[1]) : found[1] || "";
        return ctx.t("benchmark.reason." + REASONS[i][1], { value: value });
      }
    }
    return ctx.t("benchmark.reason.other");
  }

  /** A labelled checkbox or radio button that reports its new value. */
  function choice(type, name, key, checked, locked, label, onChange) {
    const input = el("input", { type: type, name: name, dataset: { key: key } });
    input.checked = checked;
    input.disabled = locked;
    input.addEventListener("change", function () { onChange(input.checked); });
    return el("label", { class: "bench-choice" }, [input, label]);
  }

  /** A labelled pick list. options: [[value, text]]. */
  function pick(key, label, options, chosen, locked, onChange) {
    const select = el("select", { class: "bench-select", dataset: { key: key }, "aria-label": label },
      options.map(function (o) { return el("option", { value: o[0], selected: o[0] === chosen, text: o[1] }); }));
    select.value = chosen;
    select.disabled = locked;
    select.addEventListener("change", function () { onChange(select.value); });
    return el("label", { class: "bench-pick" }, [el("span", { text: label }), select]);
  }

  /** The size picker and the model list. */
  function choices(state, ctx, locked) {
    const t = ctx.t;
    const sizes = el("fieldset", { class: "bench-set" }, [el("legend", { text: t("benchmark.size.title") }),
      state.sizes.map(function (size) {
        return choice("radio", "bench-size", "size-" + size, state.size === size, locked,
          el("span", { text: t("benchmark.size." + size) }), function () { ctx.op("size", { value: size }); });
      })]);
    const chosen = state.models.filter(function (m) { return m.selected; });
    // Ticked models that cannot run now (extension benchmark.ts blockedRows): not on this PC, or short of free memory.
    const blocked = state.blocked || [];
    // The legend is for screen readers: on screen the section header "Choose models" already says it.
    const list = el("fieldset", { class: "bench-set" }, [el("legend", { class: "sr-only", text: t("benchmark.models.title") }),
      state.modelsListed ? null : el("p", { class: "kit-muted", text: t("benchmark.models.unlisted") }),
      state.models.map(function (m) {
        // Two contestants can be one model with different settings; the second line tells them apart.
        const label = el("span", { class: "bench-model-label" }, [
          el("span", { class: "bench-model-name", text: m.name }),
          el("span", { class: "bench-variant", text: t("benchmark.variant." + m.id) }),
          sizeLine(m, ctx),
          // Only a ticked model blocks the run, and only that one has its fix (the Install line below);
          // an unticked one is plain information, so no warning shows without its fix (style guide 7.11).
          m.installed === false ? kit.status({ level: m.selected ? "attention" : "neutral", word: t("benchmark.model.not_installed") }).node : null,
          // On the PC but short of free memory now (a llama.cpp size): same rule, the ticked one's fix is the line below.
          m.installed === true && m.fitsNow === false
            ? kit.status({ level: m.selected ? "attention" : "neutral", word: t("benchmark.model.no_room") }).node : null,
          m.installed === true && m.fitsNow !== false ? kit.status({ level: "ok", word: t("benchmark.model.installed") }).node : null
        ]);
        return choice("checkbox", "bench-model", "model-" + m.id, m.selected, locked, label,
          function (on) { ctx.op("model", { id: m.id, on: on }); });
      })]);
    // The exact tag of each model, for readers who need it (owner ruling: version, tag and size).
    const tags = fold("tags", t("benchmark.models.details"), el("ul", { class: "bench-tags" },
      state.models.filter(function (m) { return m.tag; }).map(function (m) {
        return el("li", {}, [el("span", { text: fullName(m, ctx) }), el("span", { class: "bench-tag", text: m.tag })]);
      })));
    return el("div", { class: "bench-choices" }, [sizes,
      chosen.length ? el("p", { class: "bench-chosen", text: t("benchmark.models.chosen",
        { models: chosen.map(function (m) { return fullName(m, ctx); }).join("; ") }) }) : null,
      // The one warning for ticked models that cannot run carries its fixes (style guide 7.11): each model says why
      // (not on this PC, or needs more free memory than is free), Leave Them Out unticks them so the rest can run
      // now, and Open Engine is where a model is downloaded or a smaller size chosen. Run Comparison waits meanwhile.
      blocked.length ? el("div", { class: "bench-missing", role: "status" }, [
        kit.status({ level: "attention", compact: true }).node,
        el("ul", { class: "bench-blocked" }, blocked.map(function (b) {
          return el("li", { text: b.why === "missing" ? t("benchmark.blocked.missing", { model: b.name })
            : b.needGb !== null && b.freeGb !== null
              ? t("benchmark.blocked.memory", { model: b.name, need: b.needGb.toFixed(1), free: b.freeGb.toFixed(1) })
              : t("benchmark.blocked.memory_plain", { model: b.name }) });
        })),
        el("div", { class: "kit-actions" }, [
          // The label says what is left out; "Leave Them Out" read as nothing on its own.
          kit.button({ label: kit.tp("benchmark.blocked.leave_out", blocked.length), kind: "secondary", busyOnClick: false, disabled: locked,
            onClick: function () { ctx.op("dropBlocked"); } }),
          // Fix (UX redesign 5.2): gray, not the blue "action" kind; Run Comparison is the tab's one blue button.
          kit.button({ label: t("benchmark.blocked.open_engine"), kind: "secondary", busyOnClick: false,
            onClick: function () { ctx.send({ type: "switchTab", tab: "engines" }); } })])]) : null,
      // No level on the header: the line above is the single warning and holds the fix (one warning level).
      fold("models", t("benchmark.models.change"), [list, tags], { count: chosen.length })]);
  }

  /** The developer block: every other comparison choice. */
  function developer(state, ctx, locked) {
    const t = ctx.t;
    const dev = state.dev;
    const standard = t("benchmark.dev.standard");
    const group = function (title, values, chosen, text, send) {
      return el("fieldset", { class: "bench-set bench-set-row" }, [el("legend", { text: title }), values.map(function (v) {
        return choice("checkbox", title, "dev-" + title + "-" + v, chosen.indexOf(v) >= 0, locked, text(v),
          function (on) { send(v, on); });
      })]);
    };
    const plain = function (v) { return el("span", { text: v }); };
    return [
      Object.keys(dev.lists).map(function (key) {
        return group(t("benchmark.dev." + key), dev.lists[key].values, dev.lists[key].chosen, plain,
          function (value, on) { ctx.op("devList", { key: key, value: value, on: on }); });
      }),
      group(t("benchmark.dev.languages"), dev.languages.values, dev.languages.chosen, function (v) {
        return el("span", { class: "bench-lang" }, [kit.flag(v), el("span", { text: languageName(v) })]);
      }, function (value, on) { ctx.op("devLanguage", { value: value, on: on }); }),
      el("div", { class: "bench-picks" }, [
        Object.keys(dev.picks).map(function (key) {
          return pick("dev-" + key, t("benchmark.dev." + key), dev.picks[key].values.map(function (v) { return [v, v]; }),
            dev.picks[key].chosen, locked, function (value) { ctx.op("devPick", { key: key, value: value }); });
        }),
        pick("dev-set", t("benchmark.dev.set"), [["", standard]].concat(dev.sets.values.map(function (v) { return [v, v]; })),
          dev.sets.chosen, locked, function (value) { ctx.op("devSet", { value: value }); }),
        dev.fullCombo.map(function (row) {
          // The model's name, not the tool's letter for it ("A"), says whose method this is.
          const model = state.models.filter(function (m) { return m.id === row.id; })[0];
          return pick("dev-combo-" + row.id, t("benchmark.dev.combo", { id: model ? fullName(model, ctx) : row.id }),
            [["", standard]].concat(dev.combos.map(function (v) { return [v, v]; })), row.chosen, locked,
            function (value) { ctx.op("devCombo", { id: row.id, value: value }); });
        })
      ])
    ];
  }

  /** One bar with its name and value; "not tested" in gray and no bar when there is no number. */
  function barRow(kind, ctx) {
    const fill = el("span", { class: "bench-bar-fill is-" + kind });
    // The bar starts empty, so its first value is seen to grow.
    fill.style.setProperty("width", "0%");
    const value = el("span", { class: "bench-bar-value" });
    const node = el("div", { class: "bench-bar-row" }, [
      el("span", { class: "bench-bar-name", text: ctx.t("benchmark.chart." + kind) }),
      el("span", { class: "bench-bar", "aria-hidden": "true" }, fill), value]);
    return {
      node: node,
      update: function (n) {
        const known = typeof n === "number";
        value.textContent = known ? share(n, ctx) : ctx.t("kit.not_tested");
        value.classList.toggle("kit-muted", !known);
        // A tiny share stays visible: one broken text among hundreds must still show.
        const width = known && n > 0 ? Math.max(1, Math.min(100, n * 100)) : 0;
        kit.nextFrame(function () { fill.style.setProperty("width", width + "%"); });
      }
    };
  }

  /** One model's block of the chart, made once and then updated. */
  function resultRow(ctx) {
    const name = el("h3", { class: "bench-result-name" });
    const variant = el("span", { class: "bench-variant" });
    const verdict = kit.status({});
    const broken = barRow("broken", ctx);
    const good = barRow("good", ctx);
    const meta = el("p", { class: "kit-muted bench-meta" });
    // Made on the first update, when the model's id is known (each model keeps its own choice).
    const why = el("div", { class: "bench-why-slot" });
    let whyFold = null;
    const node = el("li", { class: "bench-result" }, [
      el("div", { class: "bench-result-head" }, [name, variant, verdict.node]), broken.node, good.node, meta, why]);
    return {
      node: node,
      update: function (m) {
        name.textContent = m.name;
        variant.textContent = ctx.t("benchmark.variant." + m.id);
        const level = VERDICT_LEVELS[m.verdict] || "attention";
        const word = ctx.t("benchmark.verdict." + (VERDICT_LEVELS[m.verdict] ? m.verdict : "incomplete"));
        verdict.update({ level: level, word: word });
        kit.statusFrame(node, level);
        broken.update(m.broken);
        good.update(m.good);
        meta.textContent = ctx.t("benchmark.result.meta",
          { date: day(m.date, ctx), sample: kit.number(m.sample), judged: kit.number(m.judged) });
        // Behind a disclosure: why it did not pass, in plain words, and the exact model tag.
        if (!whyFold) {
          whyFold = kit.fold({ id: "benchmark.why." + m.id + "." + m.mode, title: ctx.t("benchmark.result.why"), class: "bench-why" });
          why.appendChild(whyFold.node);
        }
        // The header says what is inside: a bare "Details" did not, and a passed model has no "why not".
        const heading = m.verdict === "pass" ? "benchmark.result.details" : m.verdict === "fail" ? "benchmark.result.why" : "benchmark.result.missing";
        whyFold.update({ title: ctx.t(heading), count: (m.reasons || []).length || null });
        whyFold.body.replaceChildren(el("ul", {}, (m.reasons || []).map(function (r) { return el("li", { text: plainReason(r, ctx) }); })),
          el("p", { class: "bench-tag", text: m.tag }));
        node.setAttribute("aria-label", ctx.t("benchmark.result.aria", {
          model: m.name, verdict: word,
          broken: typeof m.broken === "number" ? share(m.broken, ctx) : ctx.t("kit.not_tested"),
          good: typeof m.good === "number" ? share(m.good, ctx) : ctx.t("kit.not_tested")
        }));
      }
    };
  }

  /** The same numbers as a table, for readers who cannot use the bars. */
  function table(models, ctx) {
    const t = ctx.t;
    const head = ["model", "broken", "good", "sample", "verdict"].map(function (k) {
      return el("th", { scope: "col", text: t("benchmark.table." + k) });
    });
    const rows = models.map(function (m) {
      return el("tr", {}, [fullName(m, ctx),
        typeof m.broken === "number" ? share(m.broken, ctx) : t("kit.not_tested"),
        typeof m.good === "number" ? share(m.good, ctx) : t("kit.not_tested"),
        kit.number(m.sample), t("benchmark.verdict." + (VERDICT_LEVELS[m.verdict] ? m.verdict : "incomplete"))
      ].map(function (v) { return el("td", { text: v }); }));
    });
    return el("div", { class: "bench-table-box" },
      el("table", { class: "bench-table" }, [el("thead", {}, el("tr", {}, head)), el("tbody", {}, rows)]));
  }

  // ---------------------------------------------------------------- speed settings

  /** One setting's result as a sentence-free table row. */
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
          times: new Intl.NumberFormat(root.document.documentElement.getAttribute("lang") || "en",
            { maximumFractionDigits: 2 }).format(best.speedup || 0) });
    }
    const act = function (op) {
      const button = kit.button({ label: t("benchmark.speed.action." + op), disabled: locked, onClick: function () { ctx.op(op); } });
      button.dataset.key = op;
      return button;
    };
    const open = function (ref, key) {
      return ref ? kit.button({ label: t(key), kind: "secondary", busyOnClick: false, onClick: function () { ctx.openRef(ref); } }) : null;
    };
    const rated = result.rows.some(function (r) { return r.wrong !== null; });
    return [
      el("h3", { class: "bench-result-name", text: t("benchmark.speed.results",
        { date: day(result.started, ctx), language: languageName(result.locale), count: kit.number(result.strings) }) }),
      el("p", { class: "bench-count", text: verdict }),
      result.complete ? null : el("p", { class: "kit-muted", text: t("benchmark.speed.partial") }),
      el("p", { class: "kit-muted", text: t(rated ? "benchmark.speed.next.rated" : "benchmark.speed.next.rate") }),
      speedTable(result, ctx),
      el("div", { class: "kit-actions bench-tools" }, [act("speedSheets"), open(result.sheetRef, "benchmark.open.sheet"),
        act("speedReport"), open(result.reportRef, "benchmark.open.report")])
    ];
  }

  /** The card's own line, drawn like the tab's note, with its fix button where one clears it. */
  function speedNote(note, ctx, locked) {
    const params = Object.assign({}, note.params || {});
    if (typeof params.count === "number") { params.count = kit.number(params.count); }
    // A neutral note is plain text: no icon and no frame (style guide 7.11).
    const mark = note.level === "neutral" ? null : note.level;
    return el("div", { class: "bench-missing", role: "status" }, [
      mark ? kit.status({ level: mark, compact: true }).node : null,
      el("span", { text: ctx.t(note.key, params) }),
      note.fix ? kit.button({ label: ctx.t("benchmark.speed.action." + note.fix), disabled: locked, busyOnClick: false,
        onClick: function () { ctx.op(note.fix); } }) : null]);
  }

  /** The speed settings card: choices, the two buttons, its own note, run bar and results. */
  function drawSpeed(state, ctx, locked) {
    const t = ctx.t;
    const speed = state.speed;
    redraw("speed", [speed, state.translation, locked, Boolean(state.confirm)], function () {
      if (!speed) { return []; }
      const group = function (key) {
        return el("fieldset", { class: "bench-set bench-set-row" }, [el("legend", { text: t("benchmark.speed." + key) }),
          speed.lists[key].values.map(function (v) {
            return choice("checkbox", "bench-speed-" + key, "speed-" + key + "-" + v, speed.lists[key].chosen.indexOf(v) >= 0,
              locked, el("span", { text: v }), function (on) { ctx.op("speedList", { key: key, value: v, on: on }); });
          })]);
      };
      const select = function (key, label, list, text) {
        return pick("speed-" + key, t(label), list.values.map(function (v) { return [v, text(v)]; }), list.chosen, locked,
          function (value) { ctx.op("speedPick", { key: key, value: value }); });
      };
      const run = kit.button({ label: t("benchmark.speed.action.speedRun"), disabled: locked || !state.translation || !speed.ready,
        busyOnClick: false, onClick: function () { ctx.op("speedRun"); } });
      run.dataset.key = "speed-run";
      const preview = kit.button({ label: t("benchmark.speed.action.speedPreview"), kind: "secondary", busyOnClick: false,
        disabled: locked || !speed.ready, onClick: function () { ctx.op("speedPreview"); } });
      preview.dataset.key = "speed-preview";
      const note = speed.note;
      return [fold("speed", t("benchmark.speed.title"), el("div", { class: "bench-card" }, [
        el("p", { class: "kit-muted", text: t("benchmark.speed.intro") }),
        group("slots"), group("batches"),
        el("div", { class: "bench-picks" }, [
          select("locale", "benchmark.speed.locale", speed.languages, languageName),
          select("size", "benchmark.speed.size", speed.picks.size, function (v) { return t("benchmark.speed.size." + v); }),
          select("repeats", "benchmark.speed.repeats", speed.picks.repeats, function (v) { return v; })
        ]),
        // Translation features off is said once, in the first card, for the whole screen.
        speed.ready ? null : el("p", { class: "kit-muted", text: t("benchmark.speed.note.pick") }),
        el("div", { class: "kit-actions" }, [run, preview]),
        // The note sits under the buttons that caused it; its fix button is in the same place.
        note ? speedNote(note, ctx, locked) : null,
        kit.runSlot("speed"),
        speed.result ? speedResult(speed.result, ctx, locked) : el("p", { class: "kit-muted", text: t("benchmark.speed.none") })
      ]))];
    });
  }

  // ---------------------------------------------------------------- the tab

  let holder = null;
  let devFold = null;
  let parts = null;
  let rows = {};
  let last = null;
  let drawn = {};
  // Keeps the open question inside the slot of its card across redraws (kit.confirmPlacer).
  let placeConfirm = null;

  /** The fixed places of the tab, in order; each is filled on its own so one never hides another. */
  function build() {
    parts = {
      problem: el("div", { class: "bench-slot" }),
      setup: el("div", { class: "kit-card bench-card" }),
      confirm: el("div", { class: "bench-slot" }),
      results: el("div", { class: "kit-card bench-card bench-results" }),
      trial: el("div", { class: "kit-card bench-card bench-trial" }),
      speed: el("div", { class: "bench-slot" }),
      dev: null
    };
    // The developer choices: one section whose body is redrawn, so the section itself stays put.
    devFold = kit.fold({ id: "benchmark.dev", class: "kit-card bench-card bench-dev" });
    parts.dev = devFold.body;
    rows = {};
    drawn = {};
    // The question goes into the slot of its card; the kit bar's "label" is the extension's "action" (kit.confirmPlacer).
    placeConfirm = kit.confirmPlacer(function () { return holder; }, function () { return parts.confirm; }, null);
    holder.replaceChildren.apply(holder, Object.keys(parts).map(function (k) { return k === "dev" ? devFold.node : parts[k]; }));
  }

  /** Replace a place's content only when its data changed, keeping keyboard focus on the same control. */
  function redraw(name, data, make) {
    const signature = JSON.stringify(data);
    if (drawn[name] === signature) { return; }
    drawn[name] = signature;
    const node = parts[name];
    const active = root.document.activeElement;
    const key = active && node.contains && node.contains(active) && active.dataset ? active.dataset.key : null;
    node.replaceChildren();
    kit.append(node, make());
    if (key) {
      node.querySelectorAll("[data-key]").forEach(function (c) {
        if (c.getAttribute("data-key") === key) { c.focus(); }
      });
    }
  }

  /** True while a run of this screen is under way. */
  function running(ctx) {
    const frame = ctx.frame();
    return Boolean(frame && frame.run && frame.run.phase === "running");
  }

  /** The size, models, count and the two buttons. */
  function drawSetup(state, ctx, locked) {
    const t = ctx.t;
    const note = noteCard(state.note) === "setup" ? state.note : null;
    const data = [state.size, state.models, state.requests, state.translation, state.selected, state.blocked, locked,
      Boolean(state.confirm), note];
    // A ticked model that cannot run holds the run; the line above the buttons says which and offers the fixes.
    const held = Boolean(state.blocked && state.blocked.length);
    redraw("setup", data, function () {
      const count = !state.selected ? t("benchmark.count.none")
        : state.requests === null ? t("benchmark.count.unknown") : t("benchmark.count", { count: kit.number(state.requests) });
      const run = kit.primary(t("benchmark.action.run"), function () { ctx.op("compare"); },
        { disabled: locked || !state.translation || !state.selected || held });
      // The confirmation bar carries the primary action while it is open.
      run.hidden = Boolean(state.confirm);
      // The key lets redraw() put the keyboard back on this button after the card is rebuilt.
      run.dataset.key = "run";
      const preview = kit.button({ label: t("benchmark.action.preview"), kind: "secondary", busyOnClick: false, disabled: locked || !state.selected,
        onClick: function () { ctx.op("preview"); } });
      preview.dataset.key = "preview";
      return [
        el("h2", { class: "bench-title", text: t("benchmark.setup.title") }),
        choices(state, ctx, locked),
        el("p", { class: "bench-count", role: "status", text: count }),
        state.translation ? null : el("p", { class: "kit-muted", text: t("benchmark.off") }),
        el("div", { class: "kit-actions" }, [run, preview]),
        // What the last click of this card led to, under its buttons.
        note ? noteLine(note, state, ctx) : null,
        // The comparison's run bar and its "send N requests" question appear here, beside the buttons.
        kit.runSlot("setup")
      ];
    });
    // Translation features off is a build flag nothing here can change, so the card stays neutral (7.11).
    kit.statusFrame(parts.setup, null);
  }

  // The lines left by the results card's buttons; every other one belongs to the first card.
  const RESULT_NOTES = ["sheets", "report", "rescored", "sent", "default", "no_results", "tool_failed"];

  /** The card whose button caused a note: "results", "setup", or null without a note. */
  function noteCard(note) {
    if (!note) { return null; }
    return RESULT_NOTES.indexOf(String(note.key).replace("benchmark.note.", "")) >= 0 ? "results" : "setup";
  }

  /**
   * The line a click leaves in its card.
   * Fix: it sat in a slot of its own between the two cards, away from the button, belonging to neither.
   */
  function noteLine(n, state, ctx) {
    const params = Object.assign({}, n.params || {});
    if (typeof params.count === "number") { params.count = kit.number(params.count); }
    // A neutral note is plain text: no icon and no frame, so it cannot read as a warning without a fix.
    const mark = n.level === "neutral" ? null : n.level;
    // "The report is written" names a file, so the file is one click away.
    const ref = n.key === "benchmark.note.report" && state.result ? state.result.reportRef : null;
    return kit.statusFrame(el("p", { class: "bench-note", role: "status" },
      [mark ? kit.status({ level: mark, compact: true }).node : null, el("span", { text: ctx.t(n.key, params) }),
        ref ? kit.button({ label: ctx.t("benchmark.open.report"), kind: "secondary", busyOnClick: false,
          onClick: function () { ctx.openRef(ref); } }) : null]), mark);
  }

  /** The tools that work on the shown results. */
  function tools(result, ctx, locked) {
    const t = ctx.t;
    const act = function (op) {
      const button = kit.button({ label: t("benchmark.action." + op), disabled: locked, onClick: function () { ctx.op(op); } });
      button.dataset.key = "tool-" + op;
      return button;
    };
    const open = function (ref, key) {
      return ref ? kit.button({ label: t(key), kind: "secondary", busyOnClick: false, onClick: function () { ctx.openRef(ref); } }) : null;
    };
    // Inside the section: what a judging sheet is, then where the ratings stand, then the buttons.
    // Fix: the status line stood outside, with no title, and repeated the "Meaning is not rated yet" line above.
    return fold("judge", t("benchmark.tools.title"), [
      el("p", { class: "kit-muted", text: t("benchmark.tools.intro") }),
      el("p", { class: "kit-muted", text: !result.sheets ? t("benchmark.sheets.none")
        : result.judged ? t("benchmark.sheets.judged", { count: kit.number(result.judged) }) : t("benchmark.sheets.empty") }),
      el("div", { class: "kit-actions bench-tools" }, [act("sheets"), act("report"), act("rescore"), act("send"),
        open(result.sheetRef, "benchmark.open.sheet"), open(result.reportRef, "benchmark.open.report")])
    ]);
  }

  /** True for a model whose gate could not finish (unknown verdicts count too): the only verdict with a fix. */
  function isIncomplete(m) {
    return m.verdict !== "pass" && m.verdict !== "fail";
  }

  /**
   * The fix for "Not complete" results, drawn in the results card outside the closed folds: one plain
   * sentence and the button named for the act that clears it. Unrated meaning is cleared by the judging
   * sheets and the report; any other gap (fit or speed not measured) by a new comparison, whose button
   * is in the setup card, so the sentence names it (style guide 7.11).
   */
  function nextStep(result, incomplete, ctx, locked) {
    const t = ctx.t;
    const act = function (op) {
      const button = kit.button({ label: t("benchmark.action." + op), disabled: locked, onClick: function () { ctx.op(op); } });
      button.dataset.key = "next-" + op;
      return button;
    };
    // The tool's reason for an unrated model is exactly this line (see REASONS "not_judged").
    const unrated = incomplete.some(function (m) { return (m.reasons || []).indexOf("blind W rate: not judged") >= 0; });
    let line = "next.rerun";
    let controls = [];
    if (unrated) {
      if (!result.sheets) {
        line = "next.sheets";
        controls = [act("sheets")];
      } else {
        // Fix: an earlier branch said "Ratings are filled in" whenever the report counted any rating, but
        // `judged` comes from the report, so a model still unrated beside rated ones means its sheet is
        // NOT filled in, and filled-in sheets the report has not read yet look the same as empty ones.
        // The screen cannot tell those apart, so one sentence covers both and both buttons are offered.
        line = "next.fill";
        controls = [result.sheetRef ? kit.button({ label: t("benchmark.open.sheet"), kind: "secondary", busyOnClick: false,
          onClick: function () { ctx.openRef(result.sheetRef); } }) : null, act("report")];
      }
    }
    return el("div", { class: "bench-next" }, [el("p", { text: t("benchmark." + line) }),
      controls.some(Boolean) ? el("div", { class: "kit-actions" }, controls) : null]);
  }

  /**
   * The results' forward step (UI plan 4.8): "Use {model} as Default", the Engine tab's own make-default
   * for the best passing model on this PC. Gray (UX redesign 5.2, one blue button per tab), the card's own next step, while
   * Run Comparison stays the tab's one marked primary (style guide 5.1). When that model is the default
   * already, one plain line says so instead, since the button would change nothing. Null for neither.
   */
  function defaultStep(result, ctx, locked) {
    const t = ctx.t;
    if (result.useDefault) {
      const pick = result.useDefault;
      // Fix (UX redesign 5.2): gray, not the blue "action" kind; Run Comparison is the tab's one blue button.
      const button = kit.button({ label: t("benchmark.action.use_default", { model: pick.name }), kind: "secondary", disabled: locked,
        onClick: function () { ctx.op("useDefault", { tag: pick.tag }); } });
      button.dataset.key = "use-default";
      // A sentence above the button says why this model is offered.
      return el("div", { class: "bench-best-step" }, [el("p", { text: t("benchmark.results.best", { model: pick.name }) }),
        el("div", { class: "kit-actions" }, [button])]);
    }
    return result.isDefault ? el("p", { class: "kit-muted", text: t("benchmark.results.is_default", { model: result.isDefault }) }) : null;
  }

  /** The last results: which folder, the headline, one block per model, the table and the tools. */
  function drawResults(state, ctx, locked) {
    const t = ctx.t;
    const result = state.result;
    const note = noteCard(state.note) === "results" ? state.note : null;
    if (!result) {
      redraw("results", ["none", note], function () {
        return [el("h2", { class: "bench-title", text: t("benchmark.results.title") }), kit.empty(t("benchmark.results.none")),
          note ? noteLine(note, state, ctx) : null];
      });
      kit.statusFrame(parts.results, null);
      return;
    }
    const models = result.models;
    const passed = models.filter(function (m) { return m.verdict === "pass"; }).length;
    // "Now the default" answers the Use as Default button under the headline, so it takes that button's place.
    const madeDefault = Boolean(note && note.key === "benchmark.note.default");
    redraw("results", [state.runs, result, state.checkedAt, locked, note], function () {
      const picker = state.runs.length > 1 ? pick("run", t("benchmark.results.from"), state.runs.map(function (r) {
        const name = t("benchmark.run." + (r.size === "full" ? "full" : "small"), { date: day(r.started, ctx) });
        return [r.name, r.rescored ? t("benchmark.run.rescored", { run: name }) : name];
      }), result.name, false, function (value) { ctx.op("show", { value: value }); }) : null;
      let headline = null;
      // A warning headline only when something is incomplete (nextStep draws its fix); all-failed is info.
      const incomplete = models.filter(isIncomplete);
      if (models.length) {
        headline = kit.headline({ tone: passed ? "ok" : (incomplete.length ? "warn" : "info"),
          title: t("benchmark.results.passed", { passed: kit.number(passed), total: kit.number(models.length) }),
          detail: t("benchmark.results.tested", { date: day(result.date, ctx), languages: kit.number(result.languages) }) });
      }
      // Rows are kept by model, so a changed number moves its bar instead of starting over.
      const used = {};
      const list = el("ul", { class: "bench-chart", role: "list", "aria-label": t("benchmark.chart.aria") },
        models.map(function (m) {
          const key = m.id + "/" + m.mode;
          used[key] = true;
          const row = rows[key] || (rows[key] = resultRow(ctx));
          row.update(m);
          return row.node;
        }));
      Object.keys(rows).forEach(function (key) { if (!used[key]) { delete rows[key]; } });
      return [
        el("h2", { class: "bench-title", text: t("benchmark.results.title") }),
        picker,
        // Fix: the report command's raw last line was drawn here; it is in the log instead.
        result.error ? kit.failure({ line: t("benchmark.results.unreadable"), fix: t("benchmark.results.unreadable_fix"),
          log: result.errorLog, onOpenLog: result.errorRef ? function () { ctx.openRef(result.errorRef); } : null }) : null,
        headline,
        // Right under the headline: what the comparison found is what this button acts on.
        // Not both: "X is now the default" and "X is already the default" are one fact.
        madeDefault ? noteLine(note, state, ctx) : defaultStep(result, ctx, locked),
        incomplete.length ? nextStep(result, incomplete, ctx, locked) : null,
        !result.error && !models.length ? kit.empty(t("benchmark.results.empty")) : null,
        // The headline says how many passed; the bars per model and the table are detail, closed.
        // Fix: the header carried a second status icon for the headline's own fact (green even when none passed).
        models.length ? fold("results", t("benchmark.results.by_model"), list, { count: models.length }) : null,
        models.length ? fold("table", t("benchmark.table.title"), table(models, ctx), { class: "bench-as-table" }) : null,
        tools(result, ctx, locked),
        note && !madeDefault ? noteLine(note, state, ctx) : null,
        // The tools' run bar and file-write questions appear under the tools that started them.
        kit.runSlot("results")
      ];
    });
  }

  // ---------------------------------------------------------------- try a model

  /** A gray button that opens another tab, where the fix of the line beside it is (Engine, Languages). */
  function openButton(ctx, op, label, locked) {
    const button = kit.button({ label: ctx.t(label), kind: "secondary", busyOnClick: false, disabled: locked,
      onClick: function () { ctx.op(op); } });
    button.dataset.key = op;
    return button;
  }

  /** The card's own line: an icon unless neutral (style guide 7.11), and its fix button when it names one. */
  function trialNote(note, ctx, locked) {
    const params = Object.assign({}, note.params || {});
    if (typeof params.count === "number") { params.count = kit.number(params.count); }
    const mark = note.level === "neutral" ? null : note.level;
    const fix = note.fix === "engines" ? openButton(ctx, "trialEngines", "benchmark.trial.open_engine", locked)
      : note.fix === "languages" ? openButton(ctx, "trialLanguages", "benchmark.trial.open_languages", locked) : null;
    return el("div", { class: "bench-missing", role: "status" }, [mark ? kit.status({ level: mark, compact: true }).node : null,
      el("span", { text: ctx.t(note.key, params) }), fix]);
  }

  /** Too little free memory for the llama.cpp model: the numbers, what to do, and Open Engine (a smaller size). */
  function trialMemory(memory, ctx, locked) {
    const known = memory.needGb !== null && memory.freeGb !== null;
    const line = known ? ctx.t("benchmark.trial.memory",
      { model: memory.model, need: memory.needGb.toFixed(1), free: memory.freeGb.toFixed(1) })
      : ctx.t("benchmark.trial.memory_plain", { model: memory.model });
    return el("div", { class: "bench-missing", role: "status" }, [kit.status({ level: "attention", compact: true }).node,
      el("span", { text: line }), openButton(ctx, "trialEngines", "benchmark.trial.open_engine", locked)]);
  }

  /** The kept preview: what it found, each text with its translation, and the step that writes them. */
  function previewBlock(trial, ctx, locked) {
    const t = ctx.t;
    const p = trial.preview;
    const head = ["language", "english", "translation"].map(function (k) {
      return el("th", { scope: "col", text: t("benchmark.trial.preview.col." + k) });
    });
    const rows = p.rows.map(function (r) {
      return el("tr", { class: r.held ? "bench-held" : null }, [
        el("td", {}, el("span", { class: "bench-lang" }, [kit.flag(r.locale), el("span", { text: languageName(r.locale) })])),
        el("td", { text: r.english }),
        // A held text is plain information (nothing here clears it; another model may): no warning icon, and no
        // raw check id from the tool (style guide 3.3), only that it did not pass.
        el("td", { class: r.held ? "kit-muted" : null, text: r.held ? t("benchmark.trial.preview.held") : r.value })
      ]);
    });
    let step = null;
    if (p.canAccept) {
      // Plural by the language's rules (kit.tp), so one translation never reads "These 1 Translations".
      // Fix (UX redesign 5.2): gray, not the blue "action" kind; Run Comparison is the tab's one blue button.
      const use = kit.button({ label: kit.tp("benchmark.trial.preview.accept", p.ok), kind: "secondary", disabled: locked,
        onClick: function () { ctx.op("trialAccept", { preview: p.id }); } });
      use.dataset.key = "trial-accept";
      step = el("div", { class: "kit-actions" }, [use]);
    } else if (p.ok && p.approval) {
      // The one warning of the block carries its fix: the switch is on Setup > Languages (read only: plain information).
      step = el("div", { class: "bench-missing", role: "status" }, [
        p.approval.neutral ? null : kit.status({ level: "attention", compact: true }).node,
        el("span", { text: p.approval.text }),
        p.approval.neutral ? null : openButton(ctx, "trialLanguages", "benchmark.trial.open_languages", locked)]);
    } else if (!p.ok) {
      step = el("p", { class: "kit-muted", text: t("benchmark.trial.preview.none_ok") });
    }
    return el("div", { class: "bench-preview" }, [
      el("p", { class: "bench-count", role: "status", text: t("benchmark.trial.preview.summary",
        { model: p.version, ok: kit.number(p.ok), held: kit.number(p.held) }) }),
      p.stopped ? el("p", { class: "kit-muted", text: t("benchmark.trial.preview.stopped") }) : null,
      p.rows.length ? el("div", { class: "bench-table-box" }, el("table", { class: "bench-table" },
        [el("thead", {}, el("tr", {}, head)), el("tbody", {}, rows)])) : null,
      step
    ]);
  }

  /** The "Try a Model" card: the model, the sample trial, the project preview, Use as Default, its line and Undo. */
  function drawTrial(state, ctx, locked) {
    const t = ctx.t;
    const trial = state.trial;
    redraw("trial", [trial, locked], function () {
      if (!trial) { return []; }
      const title = el("h2", { class: "bench-title", text: t("benchmark.trial.title") });
      const note = trial.note ? trialNote(trial.note, ctx, locked) : null;
      const undo = trial.undo ? kit.undoLine(trial.undo, ctx) : null;
      // No model to try: one plain sentence and the button to where models are downloaded.
      if (!trial.models.length) {
        return [title, el("div", { class: "bench-missing" }, [el("span", { text: t("benchmark.trial.none") }),
          openButton(ctx, "trialEngines", "benchmark.trial.open_engine", locked)]), note, undo, kit.runSlot("trial")];
      }
      const model = pick("trial-model", t("benchmark.trial.model"), trial.models.map(function (m) {
        return [m.tag, m.isDefault ? t("benchmark.trial.default_mark", { model: m.version }) : m.version];
      }), trial.chosen, locked, function (value) { ctx.op("trialModel", { tag: value }); });
      // The memory line holds only the buttons whose run would load the model that does not fit now.
      const short = trial.memory || {};
      const tryButton = kit.button({ label: t("benchmark.trial.sample.action", { model: trial.chosenVersion }), icon: "play",
        disabled: locked || !trial.canTry || !trial.translation || Boolean(short.sample), onClick: function () { ctx.op("trialRun"); } });
      tryButton.dataset.key = "trial-run";
      const sample = [el("h3", { class: "bench-result-name", text: t("benchmark.trial.sample.title") }),
        el("p", { class: "kit-muted", text: t("benchmark.trial.sample.intro", { model: trial.chosenVersion }) }),
        trial.result ? el("p", { role: "status", text: t("benchmark.trial.sample.result", { model: trial.chosenVersion,
          new: kit.number(trial.result.newPassed), old: kit.number(trial.result.oldPassed), total: kit.number(trial.result.total),
          current: trial.defaultVersion || "" }) }) : null,
        // The chosen model is the default: plain information, the picker above is how to change it.
        trial.canTry ? null : el("p", { class: "kit-muted", text: t("benchmark.trial.sample.default", { model: trial.chosenVersion }) }),
        el("div", { class: "kit-actions" }, [tryButton])];
      let project;
      if (!trial.project) {
        project = [el("h3", { class: "bench-result-name", text: t("benchmark.trial.project.title") }),
          el("p", { class: "kit-muted", text: t("benchmark.trial.project.no_project") })];
      } else {
        const previewButton = kit.button({ label: t("benchmark.trial.project.action"), icon: "play",
          disabled: locked || !trial.translation || Boolean(short.preview), onClick: function () { ctx.op("trialPreview"); } });
        previewButton.dataset.key = "trial-preview";
        project = [el("h3", { class: "bench-result-name", text: t("benchmark.trial.project.title") }),
          el("p", { class: "kit-muted", text: t("benchmark.trial.project.intro", { count: kit.number(trial.size), model: trial.chosenVersion }) }),
          el("div", { class: "bench-picks" }, [pick("trial-size", t("benchmark.trial.project.size"),
            trial.sizes.map(function (n) { return [String(n), kit.number(n)]; }), String(trial.size), locked,
            function (value) { ctx.op("trialSize", { value: Number(value) }); })]),
          el("div", { class: "kit-actions" }, [previewButton]),
          trial.preview ? previewBlock(trial, ctx, locked) : null];
      }
      let useDefault = null;
      if (trial.useDefault) {
        // Fix (UX redesign 5.2): gray, not the blue "action" kind; Run Comparison is the tab's one blue button.
        const button = kit.button({ label: t("benchmark.action.use_default", { model: trial.useDefault.version }), kind: "secondary",
          disabled: locked, onClick: function () { ctx.op("trialDefault", { tag: trial.useDefault.tag }); } });
        button.dataset.key = "trial-default";
        useDefault = el("div", { class: "kit-actions" }, [button]);
      }
      // The two ways to try are sub-sections of the card, each in its own block, so benchmark.css can part them
      // with one hairline (style guide 5.3); before, every line of both sat loose in the card's single column.
      return [title, el("p", { class: "kit-muted", text: t("benchmark.trial.intro") }),
        el("div", { class: "bench-picks" }, [model]),
        // Directly under the picker: it is about the chosen model and stands above both buttons it holds.
        trial.memory ? trialMemory(trial.memory, ctx, locked) : null,
        el("section", { class: "bench-trial-part" }, sample), el("section", { class: "bench-trial-part" }, project),
        useDefault, note, undo,
        // The trial's question and run bar, and the accept's run bar, open here beside the buttons.
        kit.runSlot("trial")];
    });
    kit.statusFrame(parts.trial, null);
  }

  /** Draw one state from the extension. */
  function update(state, ctx) {
    last = state;
    const t = ctx.t;
    // The three states with nothing to choose from replace the whole tab.
    if (state.status !== "ready") {
      parts = null;
      if (state.status === "unavailable") {
        // One button to fix it (style guide 4): Setup > Engine installs or finds Python and the tool.
        // Fix: "Open Settings" opened VS Code's whole settings editor, which fixes neither.
        holder.replaceChildren(kit.unavailable({ title: t("benchmark.unavailable.title"),
          why: t("benchmark.unavailable." + state.prereq), action: { label: t("benchmark.blocked.open_engine"),
            onClick: function () { ctx.send({ type: "switchTab", tab: "engines" }); } } }));
      } else if (state.status === "failed") {
        const f = state.failure || {};
        holder.replaceChildren(kit.failure(Object.assign(kit.causeProps(f, ctx,
          { line: f.line || t("benchmark.results.unavailable_line"), fix: t("benchmark.failed.fix") }),
          { log: f.log, onOpenLog: f.logRef ? function () { ctx.openRef(f.logRef); } : null })));
        // With nothing else to show, the first button (the cause's fix, else Open Log) is the next step.
        // Fix: every button was painted blue, so a cause with its own fix showed two primaries.
        Array.prototype.slice.call(holder.querySelectorAll("button")).slice(0, 1).forEach(function (b) {
          b.classList.remove("btn-secondary");
          b.classList.add("btn-primary");
        });
      } else {
        holder.replaceChildren(kit.firstCheck("cards", ctx.frame() && ctx.frame().rechecking).node);
      }
      return;
    }
    if (!parts) { build(); }
    // Choices stay locked while a question is open or a run works, so the counted request is the run one.
    const locked = Boolean(state.confirm) || running(ctx);
    redraw("problem", state.failure, function () {
      const f = state.failure;
      return f ? [kit.failure(Object.assign(kit.causeProps(f, ctx,
        { line: f.line || ctx.t("benchmark.results.unavailable_line"), fix: ctx.t("benchmark.failed.fix") }),
        { log: f.log, onOpenLog: f.logRef ? function () { ctx.openRef(f.logRef); } : null })),
      el("p", { class: "kit-muted" }, kit.relTime(state.checkedAt, "kit.state.last_good"))] : null;
    });
    drawSetup(state, ctx, locked);
    drawSpeed(state, ctx, locked);
    drawResults(state, ctx, locked);
    drawTrial(state, ctx, locked);
    // The question opens inside the card of the button clicked (its slot exists only after the cards
    // are drawn, so this runs after them); the top box is only the fallback for an unanchored one.
    placeConfirm(ctx, state.confirm || null);
    devFold.node.hidden = !state.dev;
    devFold.update({ title: t("benchmark.dev.title") });
    redraw("dev", [state.dev, locked], function () {
      return state.dev ? developer(state, ctx, locked) : null;
    });
  }

  root.SaropaScreen.register("benchmark", {
    /** Called once, when the tab is first shown. */
    mount: function (node, ctx) {
      holder = el("div", { class: "kit-tab bench-tab" });
      node.appendChild(holder);
      parts = null;
      last = null;
      holder.appendChild(kit.firstCheck("cards", ctx.frame() && ctx.frame().rechecking).node);
    },
    update: update,
    /** The run bar changed: lock or unlock the choices without waiting for a new state. */
    frame: function (_frame, ctx) {
      if (last && last.status === "ready") { update(last, ctx); }
    },
    /** The tab is going away. */
    destroy: function () {
      if (holder) { holder.remove(); }
      holder = null;
      parts = null;
      last = null;
    }
  });
})(typeof window !== "undefined" ? window : globalThis);
