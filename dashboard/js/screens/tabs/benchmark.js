/*
 * Setup > Models (formerly Compare Models): "Which model should translate?" — the screen side of
 * extension/src/screens/tabs/benchmark.ts.
 *
 * W4 (engine/model split): the model tools that used to be on Setup > Engine (model rows with their menu and sizes, the
 * larger model, the upgrade offer, follow-ups, Model checks, Speed test, About the model list) are drawn by a "models"
 * instance of engines.js, mounted around the compare cards below: its top parts (Engine status line, upgrade, follow-ups)
 * above, its sections after. Its ops go out as "engine:<op>" (benchmark.ts hands them to the Engine controller).
 *
 * Top to bottom:
 *   1. which texts (the sample texts or this project's), the one language picker, the models (each once, grouped
 *      by whether it is really on this PC, with its size; only a model that can run has a checkbox, the others have
 *      their download or the reason), Compare Models, and under it "Compare with {model in use}";
 *   2. the results: a short table with "Use This Model" for the sample texts, or each model's translations of this
 *      project with "Use These {n} Translations" and Undo;
 *   3. one closed "Advanced" section with everything else.
 *
 * A question, a run bar, an error and the line a click leaves all appear in the card or row of that button.
 * Text goes in with textContent only (kit.el). While a question is open the choices are
 * locked, so what was counted is what runs.
 */
(function (root) {
  "use strict";

  const kit = root.SaropaKit;
  const el = kit.el;
  const shared = root.SaropaBench;
  const sectionsOf = root.SaropaModelSections;
  const languageName = shared.languageName;
  const day = shared.day;
  const choice = shared.choice;
  const pick = shared.pick;
  // The gate verdicts of bench-report.v1; anything else reads as not complete.
  const VERDICTS = ["pass", "fail", "incomplete"];

  /**
   * A gigabyte figure with one decimal. Fix (review): the figure came straight from the host and was formatted with
   * toFixed, which throws on a missing value and took the whole card down; a figure that is not a number says "?" instead.
   */
  function gb(value) {
    return typeof value === "number" && isFinite(value) ? value.toFixed(1) : "?";
  }

  /** A share (0 to 1) as a percent with one decimal, so 0.4% does not read as 0%. */
  function share(value, ctx) {
    if (typeof value !== "number") { return ctx.t("kit.not_tested"); }
    const lang = root.document.documentElement.getAttribute("lang") || "en";
    return ctx.t("kit.fmt.pct", { value: new Intl.NumberFormat(lang, { maximumFractionDigits: 1 }).format(value * 100) });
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

  /** A gray button with a focus key, so a redraw keeps the keyboard on it. */
  function act(key, label, locked, onClick, copyPath) {
    const button = kit.button({ label: label, kind: "secondary", busyOnClick: false, disabled: locked, copyPath: Boolean(copyPath), onClick: onClick });
    // With a Copy Path twin the result is a wrapper; the focus key belongs on the opener, its first child.
    (button.classList.contains("kit-copy-pair") ? button.children[0] : button).dataset.key = key;
    return button;
  }

  /** A button that opens another tab, where the fix of the line beside it is. */
  function openTab(ctx, key, tab) {
    return act(key, ctx.t(tab === "languages" ? "benchmark.open.languages" : "benchmark.open.engine"), false,
      function () {
        // Languages is another screen, opened at the section that holds the Allow Changes switch.
        if (tab === "languages") { ctx.command("saropaTranslate.openScreen", ["languages", { section: "files" }]); return; }
        ctx.send({ type: "switchTab", tab: tab });
      });
  }

  /** "Check Again": reads what is downloaded and how much memory is free. */
  function checkAgain(ctx, key, locked) {
    return act(key, ctx.t("benchmark.action.check_again"), locked, function () { ctx.op("checkAgain"); });
  }

  /** One line that needs something done: the warning icon, the sentence and the buttons that fix it. */
  function warning(text, buttons) {
    return el("div", { class: "bench-line", role: "status" },
      [kit.status({ level: "attention", compact: true }).node, el("span", { text: text }), buttons]);
  }

  /** The line a click left in `card`, or nothing when the note belongs to another card. */
  function noteIn(card, state, ctx) {
    const note = state.note && state.note.card === card ? state.note : null;
    if (!note) { return null; }
    const params = Object.assign({}, note.params || {});
    if (typeof params.count === "number") { params.count = kit.number(params.count); }
    // A neutral note is plain text: no icon and no frame (style guide 7.11).
    const mark = note.level === "neutral" ? null : note.level;
    // "The report is written" names a file, so the file is one click away.
    const ref = note.key === "benchmark.note.report" && state.result ? state.result.reportRef : null;
    return el("div", { class: "bench-line bench-note", role: "status" }, [
      mark ? kit.status({ level: mark, compact: true }).node : null,
      el("span", { text: ctx.t(note.key, params) }),
      note.fix ? openTab(ctx, "note-fix", note.fix) : null,
      ref ? act("note-report", ctx.t("benchmark.open.report"), false, function () { ctx.openRef(ref); }, true) : null]);
  }

  // ---------------------------------------------------------------- the models

  /** A model's name as listed; an earlier model says so. */
  function modelLabel(m, ctx) {
    return m.older ? ctx.t("benchmark.model.older", { name: m.name }) : m.name;
  }

  /**
   * The exact model tag, small and gray beside the name, so a row never says only "Qwen 3 (older)" without which
   * version it is. Its tooltip says what the word "older" means for an earlier model.
   */
  function modelTag(m, ctx) {
    if (!m.tag) { return null; }
    return el("span", { class: "kit-muted bench-model-tag", text: m.tag,
      title: m.quant ? ctx.t("benchmark.model.quant_why") : m.older ? ctx.t("benchmark.model.older_why") : ctx.t("benchmark.model.tag_why") });
  }

  /** What the kind word means, shown as the word's tooltip (the word alone is vague). */
  function kindWord(m, ctx) {
    return el("span", { class: "kit-muted", text: ctx.t("benchmark.kind." + m.kind), title: ctx.t("benchmark.kind." + m.kind + "_why") });
  }

  /** True while this row's own download runs: its bar (progress and Stop) is in the row, so the button steps aside. */
  function downloading(m, ctx) {
    const frame = ctx.frame();
    const run = frame && frame.run;
    return Boolean(run && run.phase === "running" && run.anchor === "model-" + m.id);
  }

  /** A model's size; always shown, and says so when the tool gave none. */
  function modelSize(m, ctx) {
    return m.bytes ? ctx.t("benchmark.model.size", { size: (m.bytes / 1e9).toFixed(1) }) : ctx.t("benchmark.model.size_unknown");
  }

  /** The Install or Update llama.cpp button of a model the llama.cpp program runs. */
  function programButton(m, ctx, locked) {
    const update = m.blocked && m.blocked.update;
    // Owner ruling: never greyed by an open prompt or another job. A click while another job runs is refused in this
    // row with a plain sentence (the run service says why), so the button is never dead without a reason.
    if (downloading(m, ctx)) { return null; }
    return act("get-" + m.id, ctx.t(update ? "benchmark.action.update_llama" : "benchmark.action.install_llama"), false,
      function () { ctx.op("download", { id: m.id }); });
  }

  /** Why a downloaded model cannot run now, with the fix beside it; null when it can. */
  function blockedLine(m, ctx, locked) {
    const blocked = m.blocked;
    if (!blocked) { return null; }
    if (blocked.why === "program") {
      return warning(ctx.t("benchmark.model.needs_program"), programButton(m, ctx, locked));
    }
    if (blocked.why === "too_big") {
      // Nothing on this PC can change it, so it is plain information that says what to do instead.
      const sized = typeof blocked.needGb === "number" && typeof blocked.cardGb === "number";
      return el("div", { class: "bench-line" }, el("span", { class: "kit-muted", text: sized
        ? ctx.t("benchmark.model.too_big", { need: gb(blocked.needGb), card: gb(blocked.cardGb) })
        : ctx.t("benchmark.model.too_big_plain") }));
    }
    // Temporary: closing other apps clears it, so the sentence says that first and gives both numbers.
    const known = typeof blocked.needGb === "number" && typeof blocked.freeGb === "number";
    const text = known ? ctx.t("benchmark.model.memory", { need: gb(blocked.needGb), free: gb(blocked.freeGb) })
      : ctx.t("benchmark.model.memory_plain");
    return warning(text, checkAgain(ctx, "again-" + m.id, locked));
  }

  /** What a model that is not downloaded offers: its download, or why this PC cannot get it yet. */
  function getControls(m, ctx, locked) {
    // The sizes under a llama.cpp model carry its Download (the chosen size's row), so it is not offered twice.
    if ((m.get === "download" || m.get === "no_disk") && m.sizes && m.sizes.length) { return null; }
    if (m.get === "download") {
      // The click starts the download at once (no second card); its progress and Stop show in this row. Never greyed
      // by a prompt or by another job: a click that cannot start says why in this row. While this row downloads,
      // the button steps aside for the bar.
      return downloading(m, ctx) ? null
        : act("get-" + m.id, ctx.t("benchmark.action.download"), false, function () { ctx.op("download", { id: m.id }); });
    }
    if (m.get === "program") {
      // Not a warning: nothing is wrong, installing the program is simply the first of two steps.
      return [el("span", { class: "kit-muted", text: ctx.t("benchmark.model.program_first") }), programButton(m, ctx, locked)];
    }
    if (m.get === "no_disk") {
      return warning(ctx.t("benchmark.model.no_disk"), openTab(ctx, "disk-" + m.id, "engines"));
    }
    // Nothing on this PC can change it, so it is plain information.
    return m.get === "no_fit" ? el("span", { class: "kit-muted", text: ctx.t("benchmark.model.no_fit") }) : null;
  }

  // ---------------------------------------------------------------- the sizes of one model

  /**
   * A size's exact name with its quality as a bracketed suffix, e.g. "UD-IQ4_XS (Best)". Fix: the row used to carry a
   * separate "Best quality" label line besides the code; the suffix says the same in one place (each fact once). The
   * suffix word comes from the strings (one source), so it stays translation-ready.
   */
  function sizeCode(quant, quality, ctx) {
    return ctx.t("benchmark.size.code", { quant: quant, level: ctx.t("benchmark.size.level." + quality) });
  }

  /**
   * The memory warning of a size that is not the chosen one: one inline marker, no box around it. Only the issue detail
   * (the numbers) is in its tooltip; the fix is never hidden there, it is drawn in the same row by `smallerFix`
   * (style guide 7.11: every warning shows its fix visibly).
   */
  function slowMarker(s, ctx) {
    const known = typeof s.needGb === "number" && typeof s.freeGb === "number";
    const tip = known ? ctx.t("benchmark.size.slow_tip", { need: gb(s.needGb), free: gb(s.freeGb) }) : ctx.t("benchmark.size.slow_tip_plain");
    // role img + aria-label: a screen reader reads the same sentence the tooltip shows; the emoji is the single marker.
    return el("span", { class: "bench-size-warn", role: "img", title: tip, "aria-label": tip, text: "\u26A0\uFE0F" });
  }

  /** A size's name (code with quality suffix), download size, memory pill and, when memory is short now, the warning marker. */
  function sizeName(s, ctx) {
    return el("span", { class: "bench-model-cells" }, [
      el("span", { class: "bench-model-name", text: sizeCode(s.quant, s.quality, ctx), title: ctx.t("benchmark.size.code_why") }),
      el("span", { class: "bench-model-size", text: ctx.t("benchmark.size.download", { size: gb(s.downloadGb) }) }),
      // Memory is plain information here (a pill, not a sentence): closing apps clears it and the model still runs.
      typeof s.needGb === "number" ? el("span", { class: "kit-pill", text: ctx.t("benchmark.size.memory_pill", { need: gb(s.needGb) }) }) : null,
      // The chosen size has its own warning line (with Check Again) below the row, so it gets no second marker here.
      s.slowNow && !s.chosen ? slowMarker(s, ctx) : null]);
  }

  /** Where a size stands, in one phrase: the chosen one says whether it is on this PC. */
  function sizeState(s, ctx) {
    // Fix: "Not downloaded" stood beside the Download button that already says it; status text stays only where it adds
    // information (Chosen, On this PC, a chosen size that is missing).
    if (!s.chosen && s.state !== "downloaded" && s.get === "download") { return null; }
    const key = s.chosen ? (s.state === "downloaded" ? "chosen" : "chosen_missing") : s.state === "downloaded" ? "on_pc" : "not_pc";
    return el("span", { class: "kit-muted", text: ctx.t("benchmark.size.state." + key) });
  }

  /**
   * The chosen size runs slower while memory is short: one warning with the number it needs and Check Again, which
   * reads the free memory again. A size that does not fit at all is not "slower", so it has no such line.
   */
  function sizeMemory(s, ctx, locked) {
    if (!s.chosen || !s.slowNow || s.state !== "downloaded") { return null; }
    const known = typeof s.needGb === "number" && typeof s.freeGb === "number";
    return warning(known ? ctx.t("benchmark.size.slower", { need: gb(s.needGb), free: gb(s.freeGb) })
      : ctx.t("benchmark.size.slower_plain"), checkAgain(ctx, "again-" + s.id, locked));
  }

  /**
   * The visible fix of a slow (not chosen) size's warning marker. The sizes are listed best first, so the sizes after
   * this one are the smaller ones; the first of them that is on this PC (canUse) and whose memory need fits the free
   * memory now is the largest that fits. It reuses the existing useSize op, so no new backend. With no such size
   * (including the smallest size, which has none below it) a plain sentence says what to do instead; a button is never
   * offered for a size that would not clear the warning.
   * CONSTRAINT: the "Use a smaller size" button only ever considers sizes that are ON THIS PC (canUse). Choosing a size
   * that is not downloaded would leave the model unable to run, so such a size is never the button's target.
   * Second step: when no size on this PC fits but a smaller size NOT yet downloaded does, a "Download a smaller size"
   * button is offered instead. It only wires the row's existing Download op; it never starts a download by itself.
   */
  function smallerFix(m, s, ctx, locked) {
    if (!s.slowNow || s.chosen) { return null; }
    const at = m.sizes.indexOf(s);
    // A size whose need or the free memory is unknown cannot be judged to fit, so it is never offered as the fix.
    const fits = typeof s.freeGb === "number" ? function (c) { return typeof c.needGb === "number" && c.needGb <= s.freeGb; } : function () { return false; };
    const smaller = at < 0 ? [] : m.sizes.slice(at + 1);
    const target = smaller.filter(function (c) { return c.canUse && fits(c); })[0] || null;
    if (!target) {
      // Largest smaller size that fits memory but is not on this PC yet (offered by the same Download the row has).
      const get = smaller.filter(function (c) { return !c.canUse && c.get === "download" && fits(c); })[0] || null;
      if (get) {
        // The label names the size and its download size so the user sees what they would download and why (smaller = fits memory).
        return act("smaller-get-" + s.id, ctx.t("benchmark.size.download_smaller",
          { size: sizeCode(get.quant, get.quality, ctx), gb: gb(get.downloadGb) }), false,
        function () { ctx.op("download", { id: get.id }); });
      }
      // The free-memory figure is a snapshot taken when the screen was drawn (see sizeRows), so this sentence can be
      // stale (or based on no figure at all). A non-chosen size has no other refresh path, so Check Again sits beside
      // the sentence: style guide 7.11 wants the warning's fix, including re-reading the memory, visible in the row.
      return el("span", { class: "bench-line" }, [el("span", { class: "kit-muted", text: ctx.t("benchmark.size.no_smaller") }),
        checkAgain(ctx, "again-" + s.id, locked)]);
    }
    // The target is named in the label so the button never acts on a value the user cannot see.
    return act("smaller-" + s.id, ctx.t("benchmark.size.smaller", { size: sizeCode(target.quant, target.quality, ctx) }), locked,
      function () { ctx.op("useSize", { id: target.id, at: s.id }); });
  }

  /** The buttons of one size: Download, Use This Size, and for a chosen size that is missing, the size that is here. */
  function sizeControls(m, s, ctx, locked) {
    const at = "model-" + s.id;
    const running = Boolean(ctx.frame() && ctx.frame().run && ctx.frame().run.phase === "running" && ctx.frame().run.anchor === at);
    const out = [];
    if (s.get === "download" && !running) {
      out.push(act("get-" + s.id, ctx.t("benchmark.action.download"), false, function () { ctx.op("download", { id: s.id }); }));
    } else if (s.get === "no_disk") {
      out.push(warning(ctx.t("benchmark.model.no_disk"), openTab(ctx, "disk-" + s.id, "engines")));
    } else if (s.get === "no_fit") {
      out.push(el("span", { class: "kit-muted", text: ctx.t("benchmark.size.too_big") }));
    }
    if (s.canUse) {
      out.push(act("use-size-" + s.id, ctx.t("benchmark.size.use"), locked, function () { ctx.op("useSize", { id: s.id, at: s.id }); }));
    }
    // The fix of the warning marker, in the same row as the marker.
    out.push(smallerFix(m, s, ctx, locked));
    if (s.usePc) {
      // The value the button acts on is in its label, so it never reads as an orphan control.
      out.push(act("use-pc-" + s.id, ctx.t("benchmark.size.use_pc", { size: sizeCode(s.usePc.quant, s.usePc.quality, ctx) + ", "
        + gb(s.usePc.downloadGb) + " GB" }), locked, function () { ctx.op("useSize", { id: m.id + "@" + s.usePc.quant, at: s.id }); }));
    }
    return out;
  }

  /** One size sub-row: its names, state, Compare tick and buttons; its download progress and notes open under it. */
  function sizeRow(m, s, ctx, locked) {
    const label = el("span", { class: "bench-model-cells" }, [sizeName(s, ctx), sizeState(s, ctx)]);
    // A size on this PC that can run is ticked to be a contestant of its own; the tick's label is the size's name. The
    // buttons stay outside the label, so pressing one never also toggles the tick.
    const head = el("div", { class: "bench-model-cells" }, [
      s.canTick ? choice("checkbox", "bench-size", "size-" + s.id, s.selected, locked, label,
        function (on) { ctx.op("size", { id: s.id, on: on }); }) : label,
      sizeControls(m, s, ctx, locked)]);
    return el("li", { class: "bench-model bench-size", title: ctx.t("benchmark.size.why") }, [head, sizeMemory(s, ctx, locked),
      noteIn("model-" + s.id, last, ctx), kit.runSlot("model-" + s.id)]);
  }

  /** A size this PC cannot hold: named, sized and said so, with no tick and no download. */
  function tooBigRow(s, ctx) {
    return el("li", { class: "bench-model bench-size", title: ctx.t("benchmark.size.why") }, el("div", { class: "bench-model-cells" }, [
      sizeName(s, ctx), el("span", { class: "kit-muted", text: ctx.t("benchmark.size.too_big") })]));
  }

  /** The sizes of a llama.cpp model: the ones this PC holds, then the folded ones it cannot (hide nothing). */
  function sizesBlock(m, state, ctx, locked) {
    if (!m.sizes || !m.sizes.length) { return null; }
    const big = m.tooBig || [];
    const fold = big.length ? kit.fold({ id: "benchmark.toobig." + m.id, title: ctx.t("benchmark.size.too_big_title"), count: big.length,
      countLabel: kit.tp("benchmark.size.too_big_count", big.length), class: "bench-toobig" }) : null;
    if (fold) { kit.append(fold.body, el("ul", { class: "bench-models bench-sizes" }, big.map(function (s) { return tooBigRow(s, ctx); }))); }
    return el("div", { class: "bench-size-block" }, [
      el("p", { class: "kit-muted", text: ctx.t("benchmark.size.heading") }),
      // Sizes are compared on the sample texts only: said once, where the ticks would be, with what to do.
      state.textsFrom !== "sample" && m.sizes.some(function (s) { return s.state === "downloaded"; })
        ? el("p", { class: "kit-muted", text: ctx.t("benchmark.size.sample_only") }) : null,
      el("ul", { class: "bench-models bench-sizes" }, m.sizes.map(function (s) { return sizeRow(m, s, ctx, locked); })),
      fold ? fold.node : null]);
  }

  /**
   * One model's row. Only a downloaded model has a checkbox (disabled while it cannot run). The exact model tag
   * is the row's tooltip. Its question, progress and failure open under it (the run slot).
   */
  function modelRow(m, ctx, locked, state) {
    const downloaded = m.state === "downloaded";
    const name = el("span", { class: "bench-model-name", text: modelLabel(m, ctx) });
    const size = el("span", { class: "bench-model-size", text: modelSize(m, ctx) });
    let head;
    if (downloaded) {
      // "In use" is on the section header, so the row does not repeat it.
      const label = el("span", { class: "bench-model-cells" }, [name, modelTag(m, ctx), size]);
      head = choice("checkbox", "bench-model", "model-" + m.id, m.selected, locked || Boolean(m.blocked), label,
        function (on) { ctx.op("model", { id: m.id, on: on }); });
    } else {
      head = el("div", { class: "bench-model-cells bench-model-missing" }, [name, modelTag(m, ctx), size,
        m.state === "not_downloaded" ? kindWord(m, ctx) : null,
        getControls(m, ctx, locked)]);
    }
    // A build row (a smaller or larger size of a model) says in its tooltip what the size trades off.
    return el("li", { class: "bench-model", title: m.quant ? ctx.t("benchmark.model.quant_why") : m.tag }, [head,
      downloaded ? blockedLine(m, ctx, locked) : null,
      // The sizes of a llama.cpp model sit under it, wherever the model is listed (a size may be here while the chosen one is not).
      state ? sizesBlock(m, state, ctx, locked) : null,
      // What a click left in this row: a download that could not start, in plain words, beside its Download button.
      noteIn("model-" + m.id, last, ctx),
      // A failed llama.cpp step of this row: what it said, its log, and the button above to try again.
      m.failed ? kit.failure({ line: m.failed.text, fix: ctx.t("benchmark.model.failed_fix"),
        onOpenLog: m.failed.logRef ? function () { ctx.openRef(m.failed.logRef); } : null }) : null,
      kit.runSlot("model-" + m.id)]);
  }

  /**
   * True when the model list below (the Engine's rows) already draws this candidate: its Compare tick and its blocked
   * line sit on that row, so it is not listed a second time here. The larger model's own Ollama row is drawn in the
   * larger model's card, so it never counts as drawn. Without the Engine view (an older host) nothing is drawn below.
   */
  function drawnBelow(m, state) {
    if (!state.engine || !Array.isArray(state.engine.models) || !m.tag) { return false; }
    const low = String(m.tag).toLowerCase();
    const merged = state.engine.llamacpp && state.engine.llamacpp.ollama ? String(state.engine.llamacpp.ollama.tag).toLowerCase() : null;
    return low !== merged && state.engine.models.some(function (row) { return String(row.tag).toLowerCase() === low; });
  }

  /** The candidate for a row of the model list below, or null (a model that is not one of the compared ones). */
  function candidateOf(tag) {
    if (!last || !last.models || !tag || !drawnBelow({ tag: tag }, last)) { return null; }
    const low = String(tag).toLowerCase();
    return last.models.filter(function (m) { return m.tag && String(m.tag).toLowerCase() === low; })[0] || null;
  }

  /** True while a question is open, so the Compare ticks are locked like the other choices. A run never locks them. */
  function lockedNow() {
    return Boolean(last && last.confirm);
  }

  /**
   * The Compare tick of one row of the model list below, on the row's title line beside the model's name. Only a
   * downloaded model that can run has one; the others get their fix from the row itself (Download) or the line under it.
   * Its kind word (Translation only, General) keeps its tooltip here, so no information left with the old list.
   */
  function compareTick(m) {
    const c = candidateOf(m.tag);
    if (!c || c.state !== "downloaded") { return null; }
    return el("span", { class: "bench-row-compare" }, [
      choice("checkbox", "bench-model", "model-" + c.id, c.selected, lockedNow() || Boolean(c.blocked),
        el("span", { text: outerCtx.t("benchmark.model.compare") }), function (on) { outerCtx.op("model", { id: c.id, on: on }); }),
      kindWord(c, outerCtx)]);
  }

  /** Why a downloaded model of the list below cannot be compared now, with its fix beside it; null when it can. */
  function compareNote(m) {
    const c = candidateOf(m.tag);
    return c && c.state === "downloaded" ? blockedLine(c, outerCtx, lockedNow()) : null;
  }

  /** What the row of the list below shows of its candidate, so the row is drawn again when it changes. */
  function compareKey(m) {
    const c = candidateOf(m.tag);
    return c ? [c.id, c.state, c.selected, c.blocked, c.kind, lockedNow()] : null;
  }

  /** The models by whether they are on this PC; while that is unknown, why and what to do. */
  function modelList(state, ctx, locked) {
    const t = ctx.t;
    if (state.engines.state === "checking") {
      return el("p", { class: "kit-muted", role: "status", text: t("benchmark.models.checking") });
    }
    if (state.engines.state === "failed") {
      const ref = state.engines.logRef;
      return kit.failure({ line: t("benchmark.models.not_checked"), fix: t("benchmark.models.not_checked_fix"),
        onOpenLog: ref ? function () { ctx.openRef(ref); } : null,
        retry: { label: t("benchmark.action.check_again"), onClick: function () { ctx.op("checkAgain"); } } });
    }
    if (!state.listed) {
      return el("p", { class: "kit-muted", text: t("benchmark.models.unlisted") });
    }
    // Models the list below draws have their tick and notes there; only the others (the larger model, a model the
    // Engine does not list) stay in this card, so each model is listed once.
    // Not checked is judged over every candidate: the one fix (Start Ollama, Check Again) covers the rows below too.
    const unknown = state.models.filter(function (m) { return m.state === "unknown"; });
    return [
      // The models are the sections above; this card only says where their Compare ticks are.
      el("p", { class: "kit-muted", text: t("benchmark.models.tick_above") }),
      unknown.length ? warning(t("benchmark.models.unknown_fix"),
        [checkAgain(ctx, "again-unknown", locked), openTab(ctx, "engine-unknown", "engines")]) : null
    ];
  }

  /** Why Compare is held, as one plain sentence saying what to do; null when it can be pressed. */
  function whyHeld(state, ctx) {
    if (!state.why || state.why === "unchecked") { return null; }
    // Every downloaded model is held by something its own row explains and fixes.
    const allBlocked = state.why === "tick" && !state.models.some(function (m) { return m.state === "downloaded" && !m.blocked; });
    return el("p", { class: "kit-muted", text: ctx.t(state.why === "off" ? "benchmark.off" : "benchmark.why." + (allBlocked ? "blocked" : state.why)) });
  }

  // ---------------------------------------------------------------- the tab

  let holder = null;
  // The "Translating with" line above everything else, what it last drew, and the tab's own node (both live in it).
  let top = null;
  let topDrawn = null;
  let tabNode = null;
  // The model tools of Setup > Engine drawn on this screen (engines.js "models" instance), and the context it is given.
  let inner = null;
  let innerCtx = null;
  // The screen's own context (ops without the "engine:" prefix), for the compare controls drawn inside the model rows.
  let outerCtx = null;
  let parts = null;
  let advanced = null;
  // The one closed section of everything about testing, and each model's section by its key (kept, so it stays open).
  let testing = null;
  // The section of the models not in use (drawModels).
  let otherModels = null;
  let sections = {};
  let drawn = {};
  let last = null;
  // The last "show Compare with" request seen, so each request scrolls to it once.
  let shownQuick = 0;
  // Keeps the open question inside the slot of its card across redraws (kit.confirmPlacer).
  let placeConfirm = null;

  // ---------------------------------------------------------------- the model in use

  /** True when the model section `e` is the model translations use (state.using); older hosts fall back to the flags. */
  function isUsed(e, state) {
    const using = state.using;
    if (!using || using.checking) {
      return Boolean((e.candidate && e.candidate.inUse) || (e.row && e.row.inUse));
    }
    if (!using.tag) { return false; }
    const want = sectionsOf.key(using.tag);
    return [e.candidate && e.candidate.tag, e.row && e.row.tag].some(function (tag) { return Boolean(tag) && sectionsOf.key(tag) === want; });
  }

  /** Change the model through the Engine's Make Default, so its backup and Undo apply; `card` keeps its lines up here. */
  function useFromTop(tag) {
    if (tag) { outerCtx.op("engine:makeDefault", { tag: tag, card: "top" }); }
  }

  /** The Download button of a model the top line cannot use yet; the larger model downloads through its own row's op. */
  function downloadFromTop(tag, name, state, ctx, locked) {
    const c = (state.models || []).filter(function (m) { return m.tag && sectionsOf.key(m.tag) === sectionsOf.key(tag); })[0];
    const larger = /@llama\.cpp$/i.test(tag);
    // Without its own row op, Setup > Engine holds the larger model's download: the warning is never left without a fix.
    if (larger && !c) { return openTab(ctx, "using-engine", "engines"); }
    return act("using-download", ctx.t("benchmark.using.download", { model: name }), locked, function () {
      if (larger) { ctx.op("download", { id: c.id }); } else { ctx.op("engine:download", { tag: tag, card: "top" }); }
    });
  }

  /** Open one model's section and bring it into view: the fix of its warning is inside. */
  function showModel(e) {
    const s = sections[e.key];
    if (!s) { return; }
    s.fold.reveal();
    if (typeof s.fold.node.scrollIntoView === "function") { s.fold.node.scrollIntoView({ block: "start" }); }
  }

  /** The notice of a model change made up here: what is used now with Undo, or why it did not take over. */
  function topNotices(state, ctx) {
    const view = state.engine || {};
    const change = view.defaultChange && view.defaultChange.anchor === "top" ? view.defaultChange : null;
    const kept = view.llamaKept && view.llamaKept.anchor === "top" ? view.llamaKept : null;
    const send = function (a) { ctx.op("engine:" + a.op, Object.assign({ card: "top" }, a.args || {})); };
    return [
      change ? kit.statusFrame(el("div", { class: "bench-using-changed" }, [
        el("p", { role: "status", text: ctx.t("engines.default_changed", { version: change.version }) }),
        el("div", { class: "kit-actions" }, [
          change.undo ? act("using-undo", ctx.t(change.undo.label, change.undo.params), false, function () { send(change.undo); }) : null,
          act("using-dismiss", ctx.t(change.dismiss.label), false, function () { send(change.dismiss); })])]), "ok") : null,
      // The larger model could not be turned off, so it still translates: why, Try Again and the log.
      kept ? warning(ctx.t("engines.llama_kept.what", { version: kept.version }) + " " + kept.reason,
        [act("using-retry", ctx.t(kept.retry.label), false, function () { send(kept.retry); }),
          kept.logRef ? act("using-log", ctx.t("kit.run.open_log"), false, function () { ctx.openRef(kept.logRef); }, true) : null]) : null
    ];
  }

  /**
   * The first thing on the tab: "Translating with: <model>", that model's one status, the select that changes it, and
   * whatever stops it from translating with the button that fixes that.
   */
  function drawUsing(state, ctx, locked) {
    const using = state.using;
    top.hidden = !using;
    if (!using) { return; }
    const t = ctx.t;
    const entries = inner && state.engine ? merged(state) : [];
    const entry = entries.filter(function (e) { return isUsed(e, state); })[0] || null;
    const project = using.project || null;
    // A project whose every language has one other model really translates with that one, so it is the name shown.
    const overriding = Boolean(project && project.tag);
    const name = overriding ? project.model : using.name;
    const missing = !overriding && using.state === "not_downloaded";
    const st = entry && !missing && !overriding ? sectionsOf.status(entry) : null;
    const data = [using, project, st, locked, state.engine && [state.engine.defaultChange, state.engine.llamaKept],
      state.models && state.models.map(function (m) { return [m.tag, m.state]; })];
    const signature = JSON.stringify(data);
    if (topDrawn === signature) { return; }
    topDrawn = signature;
    const title = using.checking ? t("benchmark.using.checking")
      : name ? t("benchmark.using.title", { model: name }) : t("benchmark.using.none");
    const options = (using.options || []).map(function (o) { return [o.tag, o.name]; });
    const listed = options.some(function (o) { return o[0] === using.tag; });
    // With nothing usable chosen the select starts on a prompt, so picking any model is a change.
    const select = options.length ? pick("using-model", t("benchmark.using.change"),
      listed ? options : [["", t("benchmark.using.choose")]].concat(options), listed ? using.tag : "", locked, useFromTop) : null;
    let problem = null;
    if (!using.checking && !overriding && !using.tag) {
      const first = (state.models || []).filter(function (m) { return m.state === "not_downloaded" && m.get === "download"; })[0];
      problem = options.length ? warning(t("benchmark.using.pick_first"), [])
        : warning(t("benchmark.using.get_first"), first ? [downloadFromTop(first.tag, modelLabel(first, ctx), state, ctx, locked)]
          : [openTab(ctx, "using-engine", "engines")]);
    } else if (missing) {
      problem = warning(t("benchmark.using.missing", { model: name }), [downloadFromTop(using.tag, name, state, ctx, locked)]);
    } else if (st && entry && (st.level === "attention" || st.level === "problem")) {
      // The fix of a model's own warning is in its section.
      problem = el("div", { class: "kit-actions" }, act("using-show", t("benchmark.using.show"), false, function () { showModel(entry); }));
    }
    const badge = st ? kit.status({ level: st.level, word: t("benchmark.status." + st.word) }).node : null;
    const active = root.document.activeElement;
    const key = active && top.contains && top.contains(active) && active.dataset ? active.dataset.key : null;
    top.replaceChildren();
    kit.append(top, [
      el("h2", { class: "bench-using-title", text: title }),
      el("div", { class: "bench-using-row" }, [badge, select]),
      project ? el("p", { class: "bench-using-project" }, [el("span", { text: project.tag
        ? t("benchmark.using.project_all", { project: project.project, model: using.name || t("benchmark.using.no_default") })
        : t("benchmark.using.project_some", { project: project.project, languages: project.languages }) }), " ",
        openTab(ctx, "using-languages", "languages")]) : null,
      problem,
      // Where a model change or download made up here shows its question, progress and failure.
      kit.runSlot("top"),
      topNotices(state, ctx)
    ]);
    if (key) {
      top.querySelectorAll("[data-key]").forEach(function (c) { if (c.getAttribute("data-key") === key) { c.focus(); } });
    }
  }

  /** The fixed places of the tab, in order; each is filled on its own so one never hides another. */
  function build() {
    parts = {
      problem: el("div", { class: "bench-slot" }),
      confirm: el("div", { class: "bench-slot" }),
      tryTexts: el("div", { class: "kit-card bench-card" }),
      // One collapsed section per model.
      models: el("div", { class: "bench-model-sections" }),
      // What stands in for the comparison cards while their data is missing (still reading, failed, unavailable).
      status: el("div", { class: "bench-slot" }),
      setup: el("div", { class: "kit-card bench-card", dataset: { anchor: "bench-setup" } }),
      // The verdict on the sizes compared; empty (and hidden) until a compare that fixed a size has results.
      verdict: el("div", { class: "kit-card bench-card bench-verdict" }),
      results: el("div", { class: "kit-card bench-card bench-results", dataset: { anchor: "bench-results" } })
    };
    // Fix: the test's controls and results stood open above and below the models, so the tab read as a test with no
    // answer to "which model translates". All of it is one section below the list, closed until asked for.
    testing = kit.fold({ id: "benchmark.testing", class: "bench-advanced" });
    parts.advanced = el("div", { class: "bench-card bench-more" });
    [parts.tryTexts, parts.setup, parts.verdict, parts.results, parts.advanced].forEach(function (node) { testing.body.appendChild(node); });
    drawn = {};
    shownQuick = 0;
    // The question goes into the slot of its card; the kit bar's "label" is the extension's "action".
    placeConfirm = kit.confirmPlacer(function () { return tabNode; }, function () { return parts.confirm; }, null);
    sections = {};
    // The models not in use: eight closed rows under the one in use were eight more headers on every visit.
    otherModels = kit.fold({ id: "benchmark.others", title: outerCtx.t("benchmark.others"), count: 0, class: "bench-other-models" });
    otherModels.node.hidden = true;
    holder.replaceChildren(parts.problem, parts.confirm, parts.status, parts.models, otherModels.node);
    (inner.tests() || holder).appendChild(testing.node);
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

  /** The texts, the language, the models, Compare Models and "Compare with". */
  function drawSetup(state, ctx, locked) {
    const t = ctx.t;
    // A model row's note (a download that could not start) is drawn in the list, so a change of it redraws here.
    const note = state.note && (state.note.card === "setup" || String(state.note.card).indexOf("model-") === 0) ? state.note : null;
    const quickNote = state.note && state.note.card === "quick" ? state.note : null;
    redraw("setup", [state.textsFrom, state.project, state.engine && state.engine.models, state.languages, state.engines, state.listed, state.models, state.why, locked,
      Boolean(state.confirm), note, quickNote, state.quick, state.selected, state.translation], function () {
      const texts = el("fieldset", { class: "bench-set bench-set-row" }, [el("legend", { text: t("benchmark.texts.title") }),
        // "This project's texts" is offered only while a project is open, and says which one: this screen is about the
        // PC, so with no project the sample texts are the only choice and nothing about a project is drawn.
        ["sample", "project"].filter(function (from) { return from === "sample" || Boolean(state.project); }).map(function (from) {
          return choice("radio", "bench-texts", "texts-" + from, state.textsFrom === from, locked,
            el("span", { text: from === "project" ? t("benchmark.texts.project_named", { name: state.project }) : t("benchmark.texts.sample") }),
            function () { ctx.op("textsFrom", { value: from }); });
        })]);
      const languages = state.languages.values.length ? el("div", { class: "bench-picks" }, [pick("language", t("benchmark.language"),
        state.languages.values.map(function (l) {
          return [l.code, l.code === "all" ? t("benchmark.language.all") : l.name || languageName(l.code)];
        }), state.languages.chosen, locked,
        function (value) { ctx.op("language", { value: value }); })]) : null;
      const compare = kit.primary(t("benchmark.action.compare"), function () { ctx.op("compare"); },
        { disabled: locked || Boolean(state.why) });
      // The confirmation bar carries the primary action while it is open.
      compare.hidden = Boolean(state.confirm);
      compare.dataset.key = "compare";
      // The target of "[Compare](here:bench-compare)" in the empty-result and engine-row lines.
      compare.dataset.anchor = "bench-compare";
      // What Compare Models would send, without sending it (sample texts only).
      const count = state.textsFrom === "sample" ? act("preview-small", t("benchmark.action.preview"), locked || !state.selected,
        function () { ctx.op("preview", { size: "small" }); }) : null;
      return [
        texts, languages,
        modelList(state, ctx, locked),
        whyHeld(state, ctx),
        el("div", { class: "kit-actions" }, [compare, count]),
        noteIn("setup", state, ctx),
        kit.runSlot("setup"),
        quick(state, ctx, locked)
      ];
    });
  }

  // ---------------------------------------------------------------- the verdict on sizes

  /** A contestant as the verdict names it: the model, then its size in words ("Qwen 4 lowest size"), else the exact size name. */
  function contestant(label, ctx) {
    if (label.quality) { return ctx.t("benchmark.sizes_verdict.sized", { name: label.name, size: ctx.t("benchmark.size.word." + label.quality) }); }
    return label.quant ? ctx.t("benchmark.sizes_verdict.coded", { name: label.name, quant: label.quant }) : label.name;
  }

  /**
   * The one plain verdict of a compare that ran sizes: who scored better, worse or about the same on how many texts,
   * every score, what to do next, and Use This Model for the best. A compare that did not finish says so and what to do.
   */
  function verdictCard(state, ctx, locked) {
    const t = ctx.t;
    const v = state.verdict;
    if (!v) { return []; }
    const title = el("h2", { class: "bench-title", text: t("benchmark.sizes_verdict.title") });
    if (v.state !== "ready") {
      // Plain information, not a warning: the sentence says what to do (press Compare again, above).
      return [title, el("p", { class: "kit-muted", role: "status", text: t("benchmark.sizes_verdict.incomplete." + v.reason) }),
        noteIn("verdict", state, ctx), kit.runSlot("verdict")];
    }
    const win = v.winner;
    // Every size broke the same share: the test cannot rank them, so one neutral line replaces the verdict.
    if (v.scores.length > 1 && v.scores.every(function (r) { return r.broken === v.scores[0].broken; })) {
      return [title, tieLine(ctx), kit.fold({ id: "benchmark.verdict.numbers", title: t("benchmark.tie.numbers"), count: v.scores.length,
        countLabel: kit.tp("benchmark.reference.models", v.scores.length), class: "bench-details",
        children: table([t("benchmark.table.model"), t("benchmark.table.broken")], v.scores.map(function (r) {
          return [contestant(r, ctx), share(r.broken, ctx)];
        })) }).node, noteIn("verdict", state, ctx), kit.runSlot("verdict")];
    }
    const step = win.use
      ? act("verdict-use", t("benchmark.action.use"), locked,
        function () { ctx.op("useDefault", { tag: win.use, at: "verdict", quant: win.quant || undefined }); })
      : win.inUse ? el("span", { class: "kit-muted", text: t("benchmark.model.in_use") }) : null;
    return [title,
      v.comparisons.map(function (c) {
        return el("p", { role: "status", text: t("benchmark.sizes_verdict." + c.relation,
          { subject: contestant(v.subject, ctx), other: contestant(c.other, ctx), count: kit.number(v.texts) }) });
      }),
      table([t("benchmark.table.model"), t("benchmark.table.broken"), ""], v.scores.map(function (r) {
        return [contestant(r, ctx), share(r.broken, ctx), r.best ? t("benchmark.sizes_verdict.best") : ""];
      })),
      el("p", { text: t("benchmark.sizes_verdict.next." + v.next, { name: contestant(win, ctx) }) }),
      el("div", { class: "kit-actions" }, [step]),
      noteIn("verdict", state, ctx),
      kit.runSlot("verdict")];
  }

  /** The verdict card; its place is hidden while there is no verdict. */
  function drawVerdict(state, ctx, locked) {
    const note = state.note && state.note.card === "verdict" ? state.note : null;
    parts.verdict.hidden = !state.verdict;
    redraw("verdict", [state.verdict, state.models, locked, note], function () { return verdictCard(state, ctx, locked); });
  }

  // ---------------------------------------------------------------- results

  /** "Use This Model" for a model that is on this PC and not in use; the one in use says so on its section header. */
  function useStep(row, at, ctx, locked) {
    if (row.use) {
      return act("use-" + at + "-" + row.use, ctx.t("benchmark.action.use"), locked,
        function () { ctx.op("useDefault", { tag: row.use, at: at }); });
    }
    return null;
  }

  /** A table in its own scrolling box. head: column texts; rows: arrays of cells (text or node). */
  function table(head, rows) {
    return el("div", { class: "bench-table-box" }, el("table", { class: "bench-table" }, [
      el("thead", {}, el("tr", {}, head.map(function (text) { return el("th", { scope: "col", text: text }); }))),
      el("tbody", {}, rows.map(function (cells) {
        return el("tr", {}, cells.map(function (c) {
          return typeof c === "string" ? el("td", { text: c }) : el("td", {}, c);
        }));
      }))]));
  }

  /** A results folder whose numbers could not be read, with what to do and its log. */
  function unreadable(result, ctx) {
    return result.error ? kit.failure({ line: ctx.t("benchmark.results.unreadable"), fix: ctx.t("benchmark.results.unreadable_fix"),
      log: result.errorLog, onOpenLog: result.errorRef ? function () { ctx.openRef(result.errorRef); } : null }) : null;
  }

  /** A gate verdict in a word. */
  function verdictWord(m, ctx) {
    return ctx.t("benchmark.verdict." + (VERDICTS.indexOf(m.verdict) >= 0 ? m.verdict : "incomplete"));
  }

  /**
   * Whether a model passed the quality checks, why not, and what to do, shown beside its "Use This Model". Plain
   * information (style guide 7.11): the button stays, and the choice is the person's.
   */
  function qualityCell(m, ctx, inUseFailed) {
    if (m.verdict === "pass") { return verdictWord(m, ctx); }
    // Fix (analysis defect 7): when the model in use failed these limits too, "Compare another model" is no way out of
    // the failure, and it told the person to compare away from the model they use. The sentence now says the model in
    // use failed as well and sends them to the comparison with it, which is where the decision is made.
    const failNext = !inUseFailed ? "benchmark.quality.fail_next"
      : m.inUse ? "benchmark.quality.fail_next_self" : "benchmark.quality.fail_next_inuse";
    return el("div", { class: "bench-quality" }, [
      el("span", { text: verdictWord(m, ctx) }),
      (m.reasons || []).map(function (r) { return el("span", { class: "kit-muted", text: plainReason(r, ctx) }); }),
      el("span", { class: "kit-muted", text: ctx.t(m.verdict === "fail" ? failNext : "benchmark.quality.incomplete_next") })
    ]);
  }

  /** The window a candidate ran at, "unknown" in gray when the run did not record it, and how it differs from what the run asked. */
  function windowLine(m, result, ctx) {
    if (typeof m.numCtx !== "number") { return el("p", { class: "kit-muted bench-fact", text: ctx.t("benchmark.cand.window_unknown") }); }
    const asked = result.runNumCtx;
    // A model with its own larger floor (Hy-MT3 ran at 8,192 while the run asked for 2,048) says both, so the figures are not read as one.
    const differs = typeof asked === "number" && asked !== m.numCtx;
    return el("p", { class: "kit-muted bench-fact", text: ctx.t(differs ? "benchmark.cand.window_differs" : "benchmark.cand.window",
      { count: kit.number(m.numCtx), asked: kit.number(asked) }) });
  }

  /** How many answers had their spaces or line breaks fixed automatically before checking (the repair the rating counts). */
  function repairedLine(m, ctx) {
    if (typeof m.repaired !== "number") { return el("p", { class: "kit-muted bench-fact", text: ctx.t("benchmark.cand.repaired_unknown") }); }
    return el("p", { class: "kit-muted bench-fact",
      text: m.repaired ? kit.tp("benchmark.cand.repaired", m.repaired) : ctx.t("benchmark.cand.repaired_none") });
  }

  /** The line of a comparison that could not rank its models, with the way to rate meaning (the judging sheets). */
  function tieLine(ctx) {
    return el("div", { class: "bench-line", role: "status" }, [el("span", { text: ctx.t("benchmark.tie.line") }),
      act("tie-sheets", ctx.t("benchmark.tie.open"), false, function () { kit.showAnchor("bench-tools"); })]);
  }

  /**
   * One model's comparison result, inside its own section: its rating (or how often it broke a text), Use This Model,
   * the verdict in words with the next action, and the neutral trivia in a closed details fold. On a tie no verdict is
   * drawn per model: the one tie line of the results card says it. A worse verdict carries its icon with the next
   * action beside it as the fix (style guide 7.11).
   */
  function candidate(m, state, ctx, locked) {
    const result = state.result;
    const even = sectionsOf.tie(result.models);
    const rated = Boolean(result.ratings) && Boolean(m.rating);
    const inUseFailed = result.models.some(function (x) { return x.inUse && x.verdict === "fail"; });
    const level = even ? null : m.ratingVerdict === "pass" ? "ok" : m.ratingVerdict === "fail" ? "attention" : null;
    const numbers = [["broken", share(m.broken, ctx)], ["good", share(m.good, ctx)],
      ["sample", typeof m.sample === "number" ? kit.number(m.sample) : ctx.t("kit.not_tested")], ["verdict", verdictWord(m, ctx)]];
    return el("section", { class: "bench-cand" }, [
      el("div", { class: "bench-line" }, [el("h3", { class: "bench-heading", text: ctx.t("benchmark.section.result") }),
        useStep(m, "results", ctx, locked)]),
      rated ? shared.rating(ctx, m.rating, { id: "benchmark.rating:" + m.id })
        : el("div", { class: "bench-line" }, [el("span", { text: ctx.t("benchmark.table.broken") + ": " + share(m.broken, ctx) })]),
      !even && !rated ? qualityCell(m, ctx, inUseFailed) : null,
      !even && rated && m.verdictText ? el("div", { class: "bench-line", role: "status" },
        [level ? kit.status({ level: level, compact: true }).node : null, el("span", { text: m.verdictText })]) : null,
      !even && rated && m.worseIn ? el("p", { class: "kit-muted", text: m.worseIn }) : null,
      even || !rated ? null : m.nextAction ? el("p", { text: m.nextAction })
        // Fix: a worse-than-default verdict (yellow warning) without a next action from the tool had no fix at all; a plain sentence names one.
        // Only when the verdict line (and so the warning itself) is drawn; a sentence without a warning would be noise.
        : level === "attention" && m.verdictText ? el("p", { text: ctx.t("benchmark.verdict.no_next") }) : null,
      kit.fold({ id: "benchmark.numbers:" + m.id, title: ctx.t("benchmark.tie.numbers"), count: numbers.length,
        countLabel: kit.tp("benchmark.paired.rows", numbers.length), class: "bench-details",
        // A rated model's finding sentences already count its fixed answers, so that line is for unrated ones only.
        children: [windowLine(m, result, ctx), rated && m.repaired ? null : repairedLine(m, ctx),
          // Lines, not a table: a table would scroll sideways in a narrow panel.
          el("ul", { class: "bench-numbers" }, numbers.map(function (n) {
            return el("li", { class: "bench-line" }, [el("span", { class: "kit-muted", text: ctx.t("benchmark.table." + n[0]) }), el("span", { text: n[1] })]);
          }))] }).node
    ]);
  }

  /** The paired comparison with the default: wins, losses and same results on the strings both answered, then by language in a fold. */
  function pairedTable(result, ctx) {
    const t = ctx.t;
    const against = result.ratings.defaultName;
    const rows = result.models.filter(function (m) { return m.paired; });
    if (!rows.length) { return null; }
    const head = [t("benchmark.table.model"), t("benchmark.paired.wins", { default: against }),
      t("benchmark.paired.losses", { default: against }), t("benchmark.paired.same")];
    const byLanguage = [];
    rows.forEach(function (m) {
      m.paired.languages.forEach(function (l) {
        byLanguage.push([m.name, languageName(l.locale), kit.number(l.wins), kit.number(l.losses), kit.number(l.ties)]);
      });
    });
    return [
      el("h3", { class: "bench-heading", text: t("benchmark.paired.title", { default: against }) }),
      table(head, rows.map(function (m) {
        return [m.name, kit.number(m.paired.wins), kit.number(m.paired.losses), kit.number(m.paired.ties)];
      })),
      // Strings only one of the two answered are counted apart and never as ties.
      rows.some(function (m) { return m.paired.unpaired > 0; })
        ? el("p", { class: "kit-muted", text: t("benchmark.paired.unpaired", { default: against }) }) : null,
      kit.fold({ id: "benchmark.paired.languages", title: t("benchmark.paired.by_language"), count: byLanguage.length,
        countLabel: kit.tp("benchmark.paired.rows", byLanguage.length), class: "bench-details",
        children: [table([t("benchmark.table.model"), t("benchmark.paired.language"), head[1], head[2], head[3]], byLanguage)] }).node
    ];
  }

  /** The plural forms each language needs, with the CLDR release a copy on this PC confirmed (a fold: nothing is hidden). */
  function pluralRules(result, ctx) {
    const rules = result.ratings.plural || [];
    if (!rules.length) { return null; }
    return kit.fold({ id: "benchmark.ratings.plural", title: ctx.t("benchmark.ratings.plural_title"), count: rules.length,
      countLabel: kit.tp("benchmark.paired.rows", rules.length), class: "bench-details",
      children: rules.map(function (r) {
        return el("p", { class: "kit-muted bench-fact", text: ctx.t(r.checked ? "benchmark.ratings.plural_checked" : "benchmark.ratings.plural_rule",
          { language: languageName(r.locale), forms: r.forms.join(", "), version: r.checked || "" }) });
      }) }).node;
  }

  /**
   * Add Results to Models: the one button of the import, its sentence, the line the click leaves (the preview's question
   * opens in the slot below, then the Undo line), all in this card (style guide 7.14). A secondary button: Compare Models is
   * the tab's blue one. It is drawn with the sample results, or in Advanced while the project's results are shown.
   */
  function ratingsImport(state, ctx, locked) {
    const t = ctx.t;
    const button = act("ratings-add", t("benchmark.action.ratings"), locked || !state.result.canAddResults, function () { ctx.op("ratings"); });
    return el("div", { class: "bench-ratings-add" }, [
      el("p", { class: "kit-muted", text: t("benchmark.ratings.add_intro") }),
      el("div", { class: "kit-actions" }, [button]),
      noteIn("ratings", state, ctx),
      state.ratingsUndo ? kit.undoLine(state.ratingsUndo, ctx) : null,
      kit.runSlot("ratings")
    ]);
  }

  /**
   * The earlier fixed limits (plan 5.7) and their table, kept as a closed reference (owner ruling: nothing removed). The
   * paired comparison above is the gate; this table reads the older absolute figures.
   */
  function referenceLimits(result, ctx, inUseFailed) {
    const t = ctx.t;
    return kit.fold({ id: "benchmark.reference", title: t("benchmark.reference.title"), count: result.models.length,
      countLabel: kit.tp("benchmark.reference.models", result.models.length), class: "bench-details",
      children: [el("p", { class: "kit-muted", text: t("benchmark.reference.note") }),
        table([t("benchmark.table.model"), t("benchmark.table.broken"), t("benchmark.table.quality")],
          result.models.map(function (m) { return [m.name, share(m.broken, ctx), qualityCell(m, ctx, inUseFailed)]; }))] }).node;
  }

  /** The comparison as a whole: what it was rated on, the tie line or the differences, the import and the reference. */
  function ratingsView(state, ctx, locked, inUseFailed) {
    const t = ctx.t;
    const result = state.result;
    const info = result.ratings;
    const even = sectionsOf.tie(result.models);
    const paired = pairedTable(result, ctx);
    return [
      el("p", { class: "kit-muted", text: t(info.sameRows ? "benchmark.ratings.basis" : "benchmark.ratings.basis_uneven",
        { rows: kit.number(info.rows), default: info.defaultName }) }),
      // Models that differ lead with the differences; on a tie the all-even counts move into a closed fold.
      even ? tieLine(ctx) : paired,
      even && paired ? kit.fold({ id: "benchmark.tie.paired", title: t("benchmark.tie.numbers"), count: result.models.length,
        countLabel: kit.tp("benchmark.reference.models", result.models.length), class: "bench-details", children: paired }).node : null,
      pluralRules(result, ctx),
      ratingsImport(state, ctx, locked),
      referenceLimits(result, ctx, inUseFailed)
    ];
  }

  /** The comparison of the sample texts; each model's own result is in its section. */
  function sampleResults(state, ctx, locked) {
    const t = ctx.t;
    const result = state.result;
    if (!result) { return [kit.empty(t("benchmark.results.none"))]; }
    // True when the model in use did not pass the earlier limits either: "Compare another model" must not be offered then.
    const inUseFailed = result.models.some(function (m) { return m.inUse && m.verdict === "fail"; });
    const rated = Boolean(result.ratings) && result.models.some(function (m) { return m.rating; });
    let body;
    if (!result.models.length) {
      body = result.error ? null : kit.empty(t("benchmark.results.empty"));
    } else if (rated) {
      body = ratingsView(state, ctx, locked, inUseFailed);
    } else {
      // No ratings in this run (the sample texts alone make none): the sentence says where ratings come from.
      body = [sectionsOf.tie(result.models) ? tieLine(ctx) : null, el("p", { class: "kit-muted", text: t("benchmark.ratings.none") }),
        ratingsImport(state, ctx, locked)];
    }
    return [
      el("p", { class: "kit-muted", text: t("benchmark.results.tested",
        { date: day(result.date || result.started, ctx), languages: result.languages.map(languageName).join(", ") }) }),
      unreadable(result, ctx),
      body
    ];
  }

  /** A table of preview rows of one language or of the whole result. */
  function previewTable(rows, t) {
    return table(["language", "english", "translation"].map(function (k) { return t("benchmark.trial.preview.col." + k); }),
      rows.map(function (r) {
        return [el("span", { class: "bench-lang" }, [kit.flag(r.locale), el("span", { text: languageName(r.locale) })]), r.english,
          // A held text is plain information (another model may manage it): no icon, and no raw check id.
          r.held ? el("span", { class: "kit-muted", text: t("benchmark.trial.preview.held") }) : String(r.value)];
      }));
  }

  /**
   * One model's texts. One language is a table. Several read as Try's result does: a line per language with how many
   * passed, and its texts behind a closed section.
   */
  function previewTexts(p, t) {
    const locales = p.rows.map(function (r) { return r.locale; }).filter(function (l, i, all) { return all.indexOf(l) === i; });
    if (locales.length < 2) { return p.rows.length ? previewTable(p.rows, t) : null; }
    return el("ul", { class: "try-rows" }, locales.map(function (locale) {
      const rows = p.rows.filter(function (r) { return r.locale === locale; });
      const passed = rows.filter(function (r) { return !r.held; }).length;
      return el("li", { class: "try-row" }, [
        el("div", { class: "try-row-head" }, [el("strong", { class: "try-name", text: languageName(locale) }),
          el("span", { class: "kit-muted", text: t("try.row.passed", { passed: kit.number(passed), total: kit.number(rows.length) }) })]),
        kit.fold({ id: "benchmark.preview." + p.card + "." + locale, title: t("try.texts.title"), count: rows.length,
          children: previewTable(rows, t) }).node
      ]);
    }));
  }

  /** One model's translations of this project: what it found, the texts, and the step that writes them. */
  function previewBlock(p, state, ctx, locked) {
    const t = ctx.t;
    // A model that answered nothing while others did: why, what to do and the log, under its name.
    if (p.failed) {
      return el("section", { class: "bench-preview" }, [
        el("h3", { class: "bench-heading", text: p.name }),
        kit.failure({ line: t("benchmark.trial.preview.failed"), reason: p.failed.reason, fix: t("benchmark.trial.preview.failed_fix"),
          onOpenLog: p.failed.logRef ? function () { ctx.openRef(p.failed.logRef); } : null })
      ]);
    }
    let step = null;
    if (p.canAccept) {
      // Plural by the language's rules (kit.tp), so one translation never reads "These 1 Translations".
      step = act("accept-" + p.card, kit.tp("benchmark.trial.preview.accept", p.ok), locked,
        function () { ctx.op("trialAccept", { preview: p.id }); });
    } else if (p.approval) {
      // Read only is plain information; otherwise the one warning of the block carries its button.
      step = p.approval.neutral ? el("p", { class: "kit-muted", text: p.approval.text })
        : warning(p.approval.text, openTab(ctx, "approve-" + p.card, "languages"));
    } else if (p.undoFirst) {
      step = el("p", { class: "kit-muted", text: t("benchmark.trial.preview.undo_first", { model: p.undoFirst }) });
    } else if (!p.used && !p.ok) {
      step = el("p", { class: "kit-muted", text: t("benchmark.trial.preview.none_ok") });
    }
    return el("section", { class: "bench-preview" }, [
      el("h3", { class: "bench-heading", text: p.name }),
      p.used ? null : el("p", { role: "status", text: t("benchmark.trial.preview.summary", { ok: kit.number(p.ok), held: kit.number(p.held) }) }),
      p.stopped ? el("p", { class: "kit-muted", text: t("benchmark.trial.preview.stopped") }) : null,
      previewTexts(p, t),
      el("div", { class: "kit-actions" }, [step, useStep(p, p.card, ctx, locked)]),
      noteIn(p.card, state, ctx),
      p.undo ? kit.undoLine(p.undo, ctx) : null,
      kit.runSlot(p.card)
    ]);
  }

  /** The results card: the sample table, or one block per model for this project's texts. */
  function drawResults(state, ctx, locked) {
    const t = ctx.t;
    const project = state.textsFrom === "project";
    const note = state.note && (state.note.card === "results" || state.note.card === "ratings" || state.note.card.indexOf("trial-") === 0)
      ? state.note : null;
    redraw("results", [state.textsFrom, project ? state.previews : state.result, locked, note, state.ratingsUndo], function () {
      return [
        el("h2", { class: "bench-title", text: t("benchmark.results.title") }),
        !project ? sampleResults(state, ctx, locked)
          // Each model's translations of the project are in that model's section.
          : state.previews.length ? el("p", { class: "kit-muted", text: t("benchmark.results.in_sections") })
            : kit.empty(t("benchmark.results.none_project")),
        noteIn("results", state, ctx),
        kit.runSlot("results")
      ];
    });
  }

  // ---------------------------------------------------------------- advanced

  /** One part of Advanced under its own heading (no section inside a section). */
  function part(title, children) {
    return el("section", { class: "bench-part" }, [el("h3", { class: "bench-heading", text: title }), children]);
  }

  /** A setting variant (the same model run another way), inside its model's section. */
  function variantRow(m, state, ctx, locked) {
    // A setting variant uses its model's files: until those are here, it only says which to download.
    if (!m.ownFiles && m.state === "not_downloaded") {
      const base = state.models.filter(function (b) { return b.tag === m.tag; })[0];
      return el("li", { class: "bench-model", title: m.tag }, el("span", { class: "kit-muted",
        text: ctx.t("benchmark.advanced.variant_needs", { variant: m.name, model: base ? base.name : m.name }) }));
    }
    return modelRow(m, ctx, locked);
  }

  /** Rate Models in Every Language (the full-size test) and its request count; both belong to the sample texts. */
  function size(state, ctx, locked) {
    const t = ctx.t;
    if (state.textsFrom !== "sample") {
      return part(t("benchmark.advanced.size"), el("p", { class: "kit-muted", text: t("benchmark.advanced.size_sample_only") }));
    }
    const count = !state.selected ? t("benchmark.count.none")
      : state.fullRequests === null ? t("benchmark.count.unknown") : t("benchmark.count", { count: kit.number(state.fullRequests) });
    return part(t("benchmark.advanced.size"), [
      el("p", { class: "kit-muted", text: t("benchmark.advanced.full") }),
      el("p", { class: "kit-muted", role: "status", text: count }),
      el("div", { class: "kit-actions" }, [
        act("rate", t("benchmark.action.rate"), locked || !state.selected || !state.translation, function () { ctx.op("rate"); }),
        act("preview", t("benchmark.action.preview"), locked || !state.selected, function () { ctx.op("preview", { size: "full" }); })]),
      noteIn("count", state, ctx),
      kit.runSlot("count")
    ]);
  }

  /**
   * "Compare with {model in use}", under Compare Models: the other model, how many sample texts, which languages.
   * No heading: the button names the act.
   */
  function quick(state, ctx, locked) {
    const t = ctx.t;
    const q = state.quick;
    const wrap = function (children) { return el("div", { class: "bench-part bench-quick", dataset: { anchor: "bench-quick" } }, children); };
    if (!q.models.length) {
      const why = q.none === "unchecked" || q.none === "too_big" ? "benchmark.quick.none_" + q.none : "benchmark.quick.none";
      return wrap([el("p", { class: "kit-muted", text: t(why) }), noteIn("quick", state, ctx)]);
    }
    const short = q.memory;
    const chosen = q.languages.chosen;
    const languages = q.languages.values.length ? kit.fold({ id: "benchmark.quick.languages", title: t("benchmark.quick.languages"),
      count: chosen.length, countLabel: kit.tp("benchmark.quick.languages_count", chosen.length), class: "bench-details",
      children: el("fieldset", { class: "bench-set bench-set-row" }, [el("legend", { text: t("benchmark.quick.languages") }),
        q.languages.values.map(function (v) {
          return choice("checkbox", "bench-quick-language", "quick-language-" + v, chosen.indexOf(v) >= 0, locked,
            el("span", { class: "bench-lang" }, [kit.flag(v), el("span", { text: languageName(v) })]),
            function (on) { ctx.op("trialLocale", { value: v, on: on }); });
        })]) }).node : null;
    const label = q.inUseName ? t("benchmark.action.try", { current: q.inUseName }) : t("benchmark.action.try_unnamed");
    return wrap([
      el("p", { class: "kit-muted", text: t("benchmark.quick.intro") }),
      el("div", { class: "bench-picks" }, [
        pick("quick-model", t("benchmark.quick.model"), q.models.map(function (m) { return [m.tag, m.name]; }), q.chosen, locked,
          function (value) { ctx.op("trialModel", { tag: value }); }),
        pick("quick-size", t("benchmark.quick.size"), q.sizes.map(function (n) { return [String(n), kit.number(n)]; }), String(q.size), locked,
          function (value) { ctx.op("trialSize", { value: value }); })]),
      languages,
      short ? warning(short.needGb !== null && short.freeGb !== null
        ? t("benchmark.quick.memory", { model: short.name, need: gb(short.needGb), free: gb(short.freeGb) })
        : t("benchmark.quick.memory_plain", { model: short.name }), checkAgain(ctx, "again-quick", locked)) : null,
      q.noLanguage ? el("p", { class: "kit-muted", text: t("benchmark.quick.no_language") }) : null,
      q.result ? el("p", { role: "status", dataset: { anchor: "bench-quick-result" }, text: t("benchmark.quick.result", { model: q.chosenName,
        new: kit.number(q.result.newPassed), old: kit.number(q.result.oldPassed), total: kit.number(q.result.total),
        current: q.inUseName || "" }) }) : null,
      el("div", { class: "kit-actions" }, [
        act("quick-run", label, locked || !state.translation || Boolean(short) || q.noLanguage, function () { ctx.op("trialRun"); }),
        q.use ? act("quick-use", t("benchmark.action.use"), locked, function () { ctx.op("useDefault", { tag: q.use, at: "quick" }); }) : null]),
      noteIn("quick", state, ctx),
      kit.runSlot("quick")
    ]);
  }

  /** The picker of earlier results. */
  function numbers(state, ctx) {
    const t = ctx.t;
    const result = state.result;
    const picker = state.runs.length > 1 ? el("div", { class: "bench-picks" }, [pick("run", t("benchmark.results.from"),
      state.runs.map(function (r) {
        const name = t("benchmark.run." + (r.size === "full" ? "full" : "small"), { date: day(r.started, ctx) });
        return [r.name, r.rescored ? t("benchmark.run.rescored", { run: name }) : name];
      }), result.name, false, function (value) { ctx.op("show", { value: value }); })]) : null;
    // Each model's numbers are in its section; only the choice of an earlier result is about the whole comparison.
    return picker || result.error ? part(t("benchmark.advanced.numbers"), [picker, unreadable(result, ctx)]) : null;
  }

  /** What to do next about results that are not complete: unrated meaning needs the sheets, anything else a new run. */
  function nextStep(result, ctx) {
    const open = result.models.filter(function (m) { return m.verdict !== "pass" && m.verdict !== "fail"; });
    if (!open.length) { return null; }
    const unrated = open.some(function (m) { return (m.reasons || []).indexOf("blind W rate: not judged") >= 0; });
    return el("p", { text: ctx.t(!unrated ? "benchmark.next.rerun" : result.sheets ? "benchmark.next.fill" : "benchmark.next.sheets") });
  }

  /** Rate meaning yourself: judging sheets, the report and scoring again. */
  function tools(state, ctx, locked) {
    const t = ctx.t;
    const result = state.result;
    const tool = function (op) { return act("tool-" + op, t("benchmark.action." + op), locked, function () { ctx.op(op); }); };
    const open = function (ref, key) {
      return ref ? act(key, t(key), false, function () { ctx.openRef(ref); }, true) : null;
    };
    // The tie line's link lands here.
    return el("div", { dataset: { anchor: "bench-tools" } }, part(t("benchmark.tools.title"), [
      el("p", { class: "kit-muted", text: t("benchmark.tools.intro") }),
      el("p", { class: "kit-muted", text: !result.sheets ? t("benchmark.sheets.none")
        : result.judged ? t("benchmark.sheets.judged", { count: kit.number(result.judged) }) : t("benchmark.sheets.empty") }),
      nextStep(result, ctx),
      el("div", { class: "kit-actions bench-tools" }, [tool("sheets"), tool("report"), tool("rescore"),
        open(result.sheetRef, "benchmark.open.sheet"), open(result.reportRef, "benchmark.open.report")]),
      noteIn("tools", state, ctx),
      kit.runSlot("tools"),
      // Add Results to Models is drawn once: with the sample results, or here while the project's results are shown.
      state.textsFrom === "project" ? ratingsImport(state, ctx, locked)
        : el("p", { class: "kit-muted", text: t("benchmark.tools.add_above") })
    ]));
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
    return part(t("benchmark.dev.title"), [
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
          // The model's name, not the tool's letter for it, says whose method this is.
          return pick("dev-combo-" + row.id, t("benchmark.dev.combo", { id: row.name }),
            [["", standard]].concat(dev.combos.map(function (v) { return [v, v]; })), row.chosen, locked,
            function (value) { ctx.op("devCombo", { id: row.id, value: value }); });
        })
      ])
    ]);
  }

  /**
   * The header of the testing section, and its opening by itself: a question or a running test inside it must be in
   * view, so progress never hides in a closed section.
   */
  function drawTesting(state, ctx) {
    const run = ctx.frame() && ctx.frame().run;
    const going = run && run.phase === "running" ? run.anchor : null;
    const asked = state.confirm && state.confirm.anchor;
    const slots = Array.prototype.slice.call(testing.body.querySelectorAll(".run-slot"));
    const holds = function (anchor) { return Boolean(anchor) && slots.some(function (n) { return n.dataset.anchor === anchor; }); };
    testing.update({ title: ctx.t("benchmark.testing.title"), fact: ctx.t(holds(going) ? "benchmark.testing.running"
      : state.result ? "benchmark.testing.has_results" : "benchmark.testing.not_run") });
    if (holds(asked) || holds(going)) { testing.reveal(); }
  }

  /** The rest of the testing section: the full-size test, earlier results, judging sheets, developer choices. */
  function drawAdvanced(state, ctx, locked) {
    const note = state.note && ["count", "tools", "ratings"].indexOf(state.note.card) >= 0 ? state.note : null;
    redraw("advanced", [state.models, state.variants, state.textsFrom, state.selected, state.fullRequests,
      state.translation, state.runs, state.result, state.dev, state.ratingsUndo, locked, note], function () {
      return [
        size(state, ctx, locked),
        state.result ? numbers(state, ctx) : null,
        state.result ? tools(state, ctx, locked) : null,
        state.dev ? developer(state, ctx, locked) : null
      ];
    });
    // The upgrade card's "Compare with" goes to that control, under Compare Models.
    if (state.openQuick > shownQuick) {
      shownQuick = state.openQuick;
      testing.reveal();
      kit.showAnchor("bench-quick");
    }
  }

  /** Everything the page knows, merged by model: comparison candidates and results, model rows, checks, the larger model. */
  function merged(state) {
    const models = sectionsOf.registry();
    const byId = {};
    const view = inner && state.engine ? inner.modelNodes() : null;
    (view ? view.rows : []).forEach(function (r) {
      const entry = models.add(r.data.tag, r.data.version);
      entry.row = r.data;
      entry.rowNode = r.node;
    });
    const llama = view && view.llama;
    (state.models || []).forEach(function (c) {
      // The larger model's Ollama row is the same model as its llama.cpp candidate.
      const isLlama = llama && /@llama\.cpp$/.test(String(c.tag));
      const entry = models.add(isLlama && llama.merged ? llama.merged : c.tag, c.name);
      entry.candidate = c;
      entry.name = c.older ? modelLabel(c, outerCtx) : c.name;
      byId[c.id] = entry;
      if (isLlama) { entry.llamaNode = llama.node; entry.llamaLevel = llama.data.level; }
    });
    // A larger model no candidate names still gets its section.
    if (llama && !models.list.some(function (e) { return e.llamaNode; })) {
      const entry = models.add(llama.merged, llama.data.name);
      entry.llamaNode = llama.node;
      entry.llamaLevel = llama.data.level;
    }
    (view ? view.checks : []).forEach(function (c) {
      const entry = models.add(c.data.tag, c.data.version);
      entry.check = c.data;
      entry.checkNode = c.node;
    });
    const sample = state.textsFrom !== "project" && state.result;
    (sample ? state.result.models : []).forEach(function (m) { (byId[m.id] || models.add(m.tag, m.name)).result = m; });
    (state.textsFrom === "project" ? state.previews : []).forEach(function (p) {
      models.add(p.tag || p.use, p.name).preview = p;
    });
    (state.variants || []).forEach(function (v) { models.add(v.tag, null).variants.push(v); });
    return models.list;
  }

  /** What a model's row leaves out because its section states it elsewhere (engines.js asks per row). */
  function sectionHide(row) {
    if (!last) { return null; }
    const key = sectionsOf.key(row.tag);
    const candidate = (last.models || []).filter(function (c) { return sectionsOf.key(c.tag) === key; })[0];
    const result = candidate && last.textsFrom !== "project" && last.result
      ? last.result.models.filter(function (m) { return m.id === candidate.id; })[0] : null;
    const checks = last.engine && last.engine.checks ? last.engine.checks.cards : [];
    return {
      rating: Boolean(result && result.rating && last.result.ratings),
      use: Boolean(result && result.use),
      fit: checks.some(function (c) { return !c.unchecked && sectionsOf.key(c.tag) === key; })
    };
  }

  /** Put exactly these nodes into `node`, leaving it alone when it already holds them (focus and typing survive). */
  function place(node, children) {
    const now = Array.prototype.slice.call(node.children);
    if (now.length === children.length && children.every(function (c, i) { return now[i] === c; })) { return; }
    node.replaceChildren.apply(node, children);
  }

  /** In use first, then the models on this PC, then the rest; the order within each stays the tool's. */
  function rank(e, state) {
    if (isUsed(e, state)) { return 0; }
    return (e.candidate && e.candidate.state === "downloaded") || (e.row && e.row.installed === true) ? 1 : 2;
  }

  /** The size of a section header's pill when the model is not the one in use; "" when unknown (said inside). */
  function sizeFact(e, ctx) {
    const size = e.candidate ? modelSize(e.candidate, ctx) : e.row && e.row.sizeText;
    return !size || size === ctx.t("benchmark.model.size_unknown") ? "" : size;
  }

  /** One collapsed section per model, holding everything about it. A section opens by itself only to show a click's answer. */
  function drawModels(state, ctx, locked) {
    const entries = merged(state).map(function (e, i) { return { e: e, i: i }; })
      .sort(function (a, b) { return rank(a.e, state) - rank(b.e, state) || a.i - b.i; }).map(function (x) { return x.e; });
    const view = inner && state.engine ? inner.modelNodes() : null;
    const run = ctx.frame() && ctx.frame().run;
    // True when a click inside one of the other models is being answered: their section opens with it.
    let answered = false;
    const nodes = entries.map(function (e) {
      const s = sections[e.key] || (sections[e.key] = { fold: kit.fold({ id: "benchmark.model:" + e.key, class: "bench-model-section" }),
        own: el("div", { class: "bench-section-own" }), after: el("div", { class: "bench-section-own" }), drawn: null });
      const state_ = sectionsOf.status(e);
      const inUse = isUsed(e, state);
      const fact = inUse ? ctx.t("benchmark.section.in_use") : sizeFact(e, ctx);
      s.fold.update(Object.assign({ title: e.name, level: state_.level, word: ctx.t("benchmark.status." + state_.word) },
        fact ? { fact: fact } : { count: null }));
      // An unknown size is not worth a pill on the closed row, so the header is marked as having none on purpose.
      if (!fact) { s.fold.node.dataset.countless = "true"; }
      // The one row of the model in use carries the accent, so it is found without reading.
      s.fold.node.classList.toggle("bench-model-used", inUse);
      const c = e.candidate;
      // A candidate the model row already draws (its tick and blocked line) is not listed a second time.
      const ownRow = c && !e.rowNode;
      const note = state.note && state.note.card && (c && (state.note.card === "model-" + c.id)
        || (e.preview && state.note.card === e.preview.card)) ? state.note : null;
      const signature = JSON.stringify([c, ownRow, e.result, e.preview, e.variants, state.textsFrom, state.result && state.result.ratings,
        state.result && state.result.models, locked, note, state.confirm && state.confirm.anchor, run && [run.anchor, run.phase],
        fact]);
      if (s.drawn !== signature) {
        s.drawn = signature;
        s.own.replaceChildren();
        kit.append(s.own, ownRow ? el("ul", { class: "bench-models" }, modelRow(c, ctx, locked, state))
          // The closed row leaves an unknown size out; a model drawn by the Engine's row says it here.
          : fact ? null : el("p", { class: "kit-muted", text: ctx.t("benchmark.model.size_unknown") }));
        s.after.replaceChildren();
        kit.append(s.after, [
          e.variants.length ? el("ul", { class: "bench-models" }, e.variants.map(function (v) { return variantRow(v, state, ctx, locked); })) : null,
          e.preview ? previewBlock(e.preview, state, ctx, locked) : null,
          e.result ? candidate(e.result, state, ctx, locked) : null]);
      }
      place(s.fold.body, [s.own, e.rowNode, s.after, e.checkNode, e.llamaNode].filter(Boolean));
      // A question, a run or a click's line inside a closed section opens it: a click is answered in view.
      const anchor = state.confirm && state.confirm.anchor;
      const wanted = Array.prototype.slice.call(s.fold.body.querySelectorAll(".run-slot")).some(function (n) {
        return n.dataset.anchor === anchor || Boolean(run && run.anchor === n.dataset.anchor);
      });
      if (wanted || note) { s.fold.reveal(); if (!isUsed(e, state)) { answered = true; } }
      return s.fold.node;
    });
    // The models in use stand on the page; the others are one section. With none in use all of them are shown, since
    // choosing one is then the next step.
    const used = entries.map(function (e) { return isUsed(e, state); });
    const any = used.indexOf(true) >= 0;
    const rest = nodes.filter(function (_n, i) { return any && !used[i]; });
    place(parts.models, (view ? view.top : []).concat(nodes.filter(function (_n, i) { return !any || used[i]; })));
    place(otherModels.body, rest);
    otherModels.node.hidden = !rest.length;
    otherModels.update({ count: rest.length, countLabel: kit.tp("benchmark.others.count", rest.length) });
    if (answered) { otherModels.reveal(); }
  }

  /** The stand-in for the comparison cards: no tool or Python, a failed check, or the first read. */
  function statusCard(state, ctx) {
    const t = ctx.t;
    if (state.status === "unavailable") {
      // One button to fix it (style guide 4): Setup > Engine installs or finds Python and the tool.
      return kit.unavailable({ title: t("benchmark.unavailable.title"),
        why: t("benchmark.unavailable." + state.prereq), action: { label: t("benchmark.open.engine"),
          onClick: function () { ctx.send({ type: "switchTab", tab: "engines" }); } } });
    }
    if (state.status !== "failed") {
      return kit.firstCheck("cards", ctx.frame() && ctx.frame().rechecking).node;
    }
    const f = state.failure || {};
    const node = kit.failure(Object.assign(kit.causeProps(f, ctx,
      { line: f.line || t("benchmark.results.unavailable_line"), fix: t("benchmark.failed.fix") }),
      { log: f.log, onOpenLog: f.logRef ? function () { ctx.openRef(f.logRef); } : null }));
    // With nothing else to show, the first button (the cause's fix, else Open Log) is the next step.
    Array.prototype.slice.call(node.querySelectorAll("button")).slice(0, 1).forEach(function (b) {
      b.classList.remove("btn-secondary");
      b.classList.add("btn-primary");
    });
    return node;
  }

  /** Draw one state from the extension. */
  function update(state, ctx) {
    last = state;
    const t = ctx.t;
    // The model tools first: their cards (and the slots a question opens in) must exist before the compare cards
    // decide where an open question goes. A state without the Engine view (an older host) leaves them out.
    if (inner && state.engine) { inner.update(Object.assign({}, state.engine, { confirm: state.confirm || null }), innerCtx); }
    if (!parts) { build(); }
    // Choices stay locked while a question is open or a run works, so the counted request is the run one.
    const locked = Boolean(state.confirm);
    // "Try {count} Texts" does not depend on the comparison's data, so it is drawn in every state. Fix: a failed check
    // of that data hid the card.
    parts.tryTexts.hidden = !state.tryTexts;
    redraw("tryTexts", [state.tryTexts, locked], function () { return root.SaropaTryTexts.card(state.tryTexts, ctx, locked, "benchmark"); });
    // The three states with nothing to choose from stand in for the comparison cards only.
    const ready = state.status === "ready";
    parts.status.hidden = ready;
    [parts.problem, parts.models, otherModels.node, parts.setup, parts.results, parts.advanced].forEach(function (node) { node.hidden = !ready; });
    testing.node.hidden = !ready && !state.tryTexts;
    drawUsing(state, ctx, locked);
    if (!ready) {
      parts.verdict.hidden = true;
      redraw("status", [state.status, state.prereq, state.failure, ctx.frame() && ctx.frame().rechecking],
        function () { return statusCard(state, ctx); });
      drawTesting(state, ctx);
      placeConfirm(ctx, inner && inner.owns(state.confirm) ? null : state.confirm || null);
      return;
    }
    redraw("problem", state.failure, function () {
      const f = state.failure;
      return f ? [kit.failure(Object.assign(kit.causeProps(f, ctx,
        { line: f.line || ctx.t("benchmark.results.unavailable_line"), fix: ctx.t("benchmark.failed.fix") }),
        { log: f.log, onOpenLog: f.logRef ? function () { ctx.openRef(f.logRef); } : null })),
      el("p", { class: "kit-muted" }, kit.relTime(state.checkedAt, "kit.state.last_good"))] : null;
    });
    drawSetup(state, ctx, locked);
    drawModels(state, ctx, locked);
    // The model tools' questions have their slots in the sections just drawn, so they are placed again.
    if (inner && state.engine) { inner.place(innerCtx); }
    drawVerdict(state, ctx, locked);
    drawResults(state, ctx, locked);
    drawAdvanced(state, ctx, locked);
    drawTesting(state, ctx);
    // The question opens inside the card or row of the button clicked (its slot exists only after the
    // cards are drawn, so this runs after them); the top box is only the fallback for an unanchored one.
    // A question of a model tool was placed by the inner screen in its own card; it is not drawn a second time here.
    placeConfirm(ctx, inner && inner.owns(state.confirm) ? null : state.confirm || null);
  }

  root.SaropaScreen.register("benchmark", {
    /** Called once, when the tab is first shown. */
    mount: function (node, ctx) {
      // The inner screen sends its ops with a prefix, so "download" of its model rows and the compare cards' own
      // "download" stay apart in the controller. Everything else (frame, confirm bar, links) is this screen's ctx.
      outerCtx = ctx;
      // Made before the inner screen mounts, so "Translating with" stands above the engine status and the list.
      tabNode = node;
      top = el("div", { class: "bench-using", hidden: true });
      topDrawn = null;
      node.appendChild(top);
      // The model rows are the one model list: they ask this screen for each row's Compare tick, its blocked line and the
      // key that redraws the row when either changes (see engines.js modelContent).
      innerCtx = Object.create(ctx, { op: { value: function (op, args) { return ctx.op("engine:" + op, args); } },
        compareTick: { value: compareTick }, compareNote: { value: compareNote }, compareKey: { value: compareKey },
        sectionHide: { value: sectionHide } });
      inner = root.SaropaEnginesTab.create("models");
      inner.mount(node, innerCtx);
      holder = el("div", { class: "kit-tab bench-tab" });
      // The compare cards sit between the inner screen's top parts and its sections.
      inner.between().appendChild(holder);
      parts = null;
      last = null;
      holder.appendChild(kit.firstCheck("cards", ctx.frame() && ctx.frame().rechecking).node);
    },
    update: update,
    /** The run bar changed: lock or unlock the choices without waiting for a new state. */
    frame: function (frameState, ctx) {
      if (inner) { inner.frame(frameState, innerCtx); }
      // Every state is redrawn: the try card stands in all of them and its button follows the run.
      if (last) { update(last, ctx); }
    },
    /** The tab is going away. */
    destroy: function () {
      if (inner) { inner.destroy(); }
      inner = null;
      innerCtx = null;
      outerCtx = null;
      if (holder) { holder.remove(); }
      if (top) { top.remove(); }
      holder = null;
      top = null;
      tabNode = null;
      parts = null;
      last = null;
    }
  });
})(typeof window !== "undefined" ? window : globalThis);
