/*
 * Translate > Translate (UI plan 4.4, 4.4b, 4.4c, 4.8): the headline and its Translate button, the languages
 * and the model as read-only lines (Change Languages, Change Model), the last run, then the languages' counts,
 * regional English, the Flutter text list and the engine as folds. The button stands under the headline, so
 * the next step is in view however many languages a project has.
 *
 * Moved away: the language ticks and the project choices (Setup > Languages), the background helper (Setup >
 * Settings), the background-run switch (Setup > Projects), the per-run model pick and the small batch (one
 * model setting on Setup > Engine; trials on Compare Models). makeChoices stays here because Setup > Languages
 * draws the project choices with it.
 *
 * The extension sends data (extension/src/screens/tabs/translate.ts); the sentences are here, from
 * strings/translate.en.json. Each part has its own box and is redrawn on its own, so one part's news
 * never hides another's. Language rows, and the main buttons, are kept and updated in place, so focus
 * and the ticks survive a new state.
 *
 * W3 (UX redesign 7.2): while anything blocks a run, the numbered steps (drawSteps) stand where the Translate
 * button is, and the engine fold keeps only the model, the memory warning and a better model. Only the first
 * unmet step's fix is blue; later fixes are text, and Allow Changes is one of the steps.
 *
 * Exactly one primary button shows at a time (see pickPrimary).
 *
 * Density (owner ruling, ui_density_audit.md): in the healthy default state the tab shows the Translate button
 * and closed section headers only. Nothing was removed; each part moved behind a labeled section:
 *   - "This run" holds the languages, model and background-run lines with their Change buttons, Preview Texts
 *     and the model details (what the old Run settings block and the Model details fold held);
 *   - "Languages" holds the language table with its filter, sort, per-language rows, links and chart. Its header
 *     carries the worst status and one sentence saying where to look, so a closed table hides no warning;
 *   - each language row keeps its one fix on the row and holds the "..." menu and the per-language count in the
 *     opened row.
 * The waiting count is said once, on the Translate button (the headline names the state without a number).
 */
(function (root) {
  "use strict";

  const kit = root.SaropaKit;
  const t = root.SaropaI18n.t;
  const el = kit.el;
  /** Python's download page, the target of Get Python (W10: the home's Python card links to it again). */
  const PYTHON_URL = "https://www.python.org/downloads/";

  let view = null;
  let state = null;
  let ctx = null;
  /**
   * What is typed in the app description and audience boxes (D13, D14), kept across redraws (a check or another
   * row's save redraws the page, which must not wipe a half-typed text). `saved` is the stored pair the draft was
   * started from: once the tool reports another stored pair (this save, or one from elsewhere), the draft goes.
   */
  const appDraft = { saved: null, description: null, audience: null };

  /** Open Setup > Engine. The extension opens the named tab of another screen. */
  function openEngines() {
    ctx.send({ type: "command", command: "saropaTranslate.openScreen", args: "engines" });
  }

  /**
   * Open Setup > Models, where the model is chosen, sized, downloaded and compared. Engine keeps only the runtime
   * (Ollama, llama.cpp, keys), so every "choose / other / change model" link lands here and not on Engine.
   */
  function openModels() {
    ctx.send({ type: "command", command: "saropaTranslate.openScreen", args: "benchmark" });
  }

  /** Open Setup > Languages, where the project's languages are chosen (no detour to a Check page, UI plan 4.4c). */
  function openLanguages() {
    // The language sections are closed by default, so the request names them.
    ctx.command("saropaTranslate.openScreen", ["languages", { section: "languages" }]);
  }

  /**
   * True while a run of this screen is under way. For what the screen SAYS about a run only: no control waits for it,
   * since a click during a run joins the Activity queue (owner ruling: no screen has its own run lane).
   */
  function busy() {
    const frame = ctx.frame();
    return Boolean(frame && frame.run && frame.run.phase === "running");
  }

  /** The language the translation run is on now: the end of the run's step ("Translating: German"). */
  function currentLocale() {
    const run = ctx.run();
    if (!run || run.phase !== "running" || !run.step || !state.running) { return null; }
    return state.running.find(function (l) {
      const row = state.languages.find(function (x) { return x.locale === l; });
      // The step names the language; its code is still accepted for a language with no name.
      return run.step.endsWith(": " + l) || Boolean(row && run.step.endsWith(": " + row.name));
    }) || null;
  }

  /** "Qwen 3 8B · qwen3:8b · 5.2 GB · installed build abc, Nov 12, 2026" (owner ruling). A build the
      engine does not report is left out, never described as missing. */
  function modelLine(model) {
    let installed = t(model.installed ? "translate.model.installed" : "translate.model.not_installed");
    if (model.installed && model.build) {
      const when = model.date ? new Date(model.date) : null;
      installed = when && !Number.isNaN(when.getTime())
        ? t("translate.model.build", { build: model.build, date: when.toLocaleDateString("en-US", { month: "short", day: "numeric", year: "numeric" }) })
        : t("translate.model.build_only", { build: model.build });
    }
    return t("translate.model.line", {
      name: model.name, tag: model.tag, installed: installed,
      size: model.size_gb === null ? t("translate.model.size_unknown") : t("translate.model.size", { size: model.size_gb })
    });
  }

  /**
   * A collapsible card: the title and status badge stay in view when closed. open: its default, true
   * only while it holds the tab's next step. pill: every header carries one (style guide 7.17): a number
   * (0 included) counts what is inside, with its unit in pillLabel; a string is the key fact of a card whose
   * content cannot be counted (a failure, a skeleton, a notice).
   */
  function card(id, title, level, word, children, open, pill, pillLabel) {
    // Fix: a missing or null count drew no pill, so a card closed with nothing on its header; a string now
    // goes to the fact slot, a number to the count slot (0 is shown as "0").
    const isFact = typeof pill === "string";
    return kit.fold({
      id: "translate." + id, title: title, titleClass: "translate-title", level: level, word: word, open: open,
      count: isFact ? undefined : pill, countLabel: isFact ? undefined : pillLabel, fact: isFact ? pill : undefined,
      class: "kit-card translate-card", children: children
    }).node;
  }

  /** "Full log: <path>" for a card about something that failed; null when no log was written. */
  function logPath(log) {
    return log ? el("p", { class: "kit-log" }, [el("span", { text: t("kit.run.log_label") }),
    el("code", { class: "kit-path", text: log })]) : null;
  }

  /** Count Again: the same refresh the header icon sends, as a button inside the card that failed. */
  function countAgain() {
    // Fix (review): busyOnClick was off, so the click showed nothing until the check finished. The spinner shows at once
    // and ends when the tab's next state (the result, drawn in this card) arrives.
    return kit.button({ label: t("translate.failed.again"), busyOnClick: true, onClick: function () { ctx.send({ type: "refresh" }); } });
  }

  /** The body of a part that could not be checked: one plain line, the next step, the log and Open Log. */
  function partFailure(line, error) {
    // A named cause says what happened and what clears it; an unknown one shows the tool's own error line.
    const cause = error.cause || {};
    return [el("p", { text: line }), cause.line || cause.reason ? el("p", { text: cause.line || cause.reason }) : null,
    el("p", { class: "kit-muted", text: cause.fix || t("translate.failed.part_fix") }),
    logPath(error.log),
    // The fix sits beside the log: Count Again is the header's refresh, so no sentence points at an icon.
    el("div", { class: "kit-actions" }, [kit.fixButton(cause.action, ctx), countAgain(),
    error.logRef ? kit.button({
      copyPath: true, label: t("kit.run.open_log"), icon: "go-to-file",
      busyOnClick: false, onClick: function () { ctx.openRef(error.logRef); }
    }) : null])];
  }

  // ------------------------------------------------------------ the parts

  /**
   * Graphics memory too short for the next run, said before the confirm click (UI style guide 7.11). The
   * card's badge is the one warning marker; the fix is a sentence, and Check Again measures once more.
   * With one model on the card its line is not repeated by name.
   */
  function memoryLines(engine) {
    const memory = busy() ? [] : engine.memory || [];
    if (!memory.length) { return null; }
    const alone = engine.models.length === 1 && memory[0].model === engine.models[0].tag;
    const lines = memory.map(function (m) {
      const key = alone && m.code === "vram" ? "translate.memory.one" : "translate.memory.line." + m.code;
      return el("p", { text: t(key, { model: m.model, need: m.need || "", free: m.free || "" }) });
    });
    const worst = largest(memory);
    lines.push(el("p", {
      class: "kit-muted", text: worst.code === "vram"
        ? freeMemoryFix("translate.memory.fix.", worst, { short: kit.number(worst.short) })
        : t("translate.memory.fix.vram_unknown")
    }));
    // A smaller installed model is chosen on Setup > Engine now (one model setting, UI plan 4.8).
    // Fix (owner bug): the old line said "choose a smaller model with Change Model" and named a place without
    // linking it. It now links the Models tab, where Use This Model on a row makes the choice. The model and the
    // memory numbers are the line just above (each fact once per card), so this line does not repeat the name.
    const tooBig = memory.filter(function (m) { return m.smaller; })[0];
    if (tooBig) {
      lines.push(el("p", { class: "kit-muted", text: t("translate.cause.smaller_engine", { model: tooBig.model }) }));
    }
    lines.push(el("div", { class: "kit-actions" }, checkMemoryAgain()));
    return lines;
  }

  /** The sentence of one readiness link, from its id and state (translate.ready.<id>.<state>). */
  function readyText(item) {
    return t("translate.ready." + item.id + "." + item.state, item.params || {});
  }

  /**
   * What a readiness fix button does. Restart Background Helper is an op (the extension restarts the helper from its
   * own clean environment); Check Again asks every check of this tab again; the rest open a place and change nothing.
   */
  function readyFixClick(fix) {
    return {
      restart_helper: function () { ctx.op("helperRestart"); },
      recheck: function () { ctx.send({ type: "refresh" }); },
      engine: openEngines,
      projects: function () { ctx.command("saropaTranslate.openScreen", "projects"); },
      settings: function () { ctx.command("saropaTranslate.openScreen", "settings"); },
      // The Background Helper page (This PC): its card says why a restart failed.
      helper: function () { ctx.command("saropaTranslate.openScreen", "helper"); },
      reload: function () { ctx.command("workbench.action.reloadWindow"); }
    }[fix.act] || openEngines;
  }

  /** A readiness fix as a button; Restart Background Helper waits while a run of this screen goes (it would end the run). */
  // Secondary, not a link: the fixes are mixed (restart, recheck and reload act; the others navigate), and a link must be navigation only (style guide 5.2).
  function readyFixButton(fix) {
    // Check Again acts and answers in the card (the readiness rows redraw with the result), so it shows the busy look
    // at once (style guide 7.9); the rest open a place and answer by opening it.
    const node = kit.button({ label: t("translate.ready.fix." + fix.act), kind: "secondary", busyOnClick: fix.act === "recheck", onClick: readyFixClick(fix) });
    // Read once here is enough: the caller remakes the button whenever the run state flips (see the readyFix key).
    // Restarting the helper ends the job it runs, so this one button does wait.
    if (fix.act === "restart_helper") { node.disabled = busy(); }
    return node;
  }

  /**
   * The Translation readiness line above the Translate button (owner: Translate must never fail silently). One fold: its
   * header is the one status line (the worst level, the sentence and the fix of every link that is not green, so a closed
   * line never says "open me for the fix"); its body lists every link with its own mark. Green when everything a click
   * meets is proven; the lines are read-only checks that ran by themselves, nothing was translated to prove them.
   */
  function drawReadiness() {
    const r = state.readiness;
    view.readiness.hidden = !r || state.status === "not_checked" || state.status === "unavailable" || !state.translation;
    if (view.readiness.hidden) { return; }
    const fixes = r.items.filter(function (item) { return item.fix && (item.level === "attention" || item.level === "problem"); })
      .map(function (item) {
        const restart = item.fix.act === "restart_helper";
        // Fix (review): the header's Restart Background Helper stayed pressable during a run, where it ends the run; it is
        // disabled then, with the reason as its tooltip. The header is redrawn on every state, so this stays live.
        return {
          text: readyText(item), label: t("translate.ready.fix." + item.fix.act), onClick: readyFixClick(item.fix),
          busyOnClick: item.fix.act === "recheck", disabled: restart && busy(), title: restart && busy() ? t("translate.ready.fix.restart_busy") : null
        };
      });
    // Sentences without a button (a held graphics card) still say what to do, in the header.
    // Fix (review): only an attention line was listed, so a problem with no fix button drew a red mark on the closed
    // header with no reason beside it. Every line that is not green gives its reason in the header, with its fix when it has one.
    r.items.filter(function (item) { return !item.fix && (item.level === "attention" || item.level === "problem"); })
      .forEach(function (item) { fixes.push({ text: readyText(item) }); });
    const rows = r.items.map(function (item) {
      const mark = kit.status({ level: item.level, compact: true }).node;
      return el("li", { class: "translate-ready-row is-" + item.level, dataset: { ready: item.id } }, [
        el("div", { class: "translate-step-line" }, [mark, el("span", { class: "translate-grow", text: readyText(item) }),
          item.fix ? el("span", { class: "translate-step-fix" }, readyFixButton(item.fix)) : null]),
        // A restart that found a job running says so in this card, never at the top of the screen.
        item.id === "helper" && r.restartNote ? el("p", { class: "kit-muted", role: "status", text: t("translate.ready.restart." + r.restartNote) }) : null,
        // A failed restart points at Background Helper (the helper moved off Settings); the place is a button here, never only a name in a sentence.
        item.id === "helper" && r.restartNote === "failed" ? el("div", { class: "kit-actions" }, readyFixButton({ act: "helper" })) : null]);
    });
    view.readyList.replaceChildren(el("ul", { class: "translate-ready-list", "aria-label": t("translate.ready.title") }, rows));
    // Closed when everything is green; open while something needs attention, so the reason and fix are never hidden.
    view.readyFold.defaultOpen(r.level === "problem" || r.level === "attention");
    view.readyFold.update({
      title: t("translate.ready.title"), count: r.items.length, countLabel: kit.tp("translate.ready.count", r.items.length),
      level: r.level, word: t("translate.ready.summary." + r.summary), fixes: fixes
    });
  }

  /**
   * Switch every Restart Background Helper button of the readiness line (row and closed header) to the run state now:
   * off while a run of this screen goes (a restart would end it, with the reason as the tooltip), on when it ends.
   * Only properties change, so a progress frame keeps the nodes, their focus and their place.
   */
  function syncReadyRestart() {
    if (!view.readiness) { return; }
    const label = t("translate.ready.fix.restart_helper");
    const off = busy();
    view.readiness.querySelectorAll("button").forEach(function (b) {
      const words = b.querySelectorAll("span.btn-label")[0];
      if (!words || words.textContent !== label) { return; }
      b.disabled = off;
      if (off) { b.setAttribute("title", t("translate.ready.fix.restart_busy")); } else { b.removeAttribute("title"); }
    });
  }

  /** True while the numbered steps before the first run stand where the Translate button is (W3). */
  function stepsShown() {
    return Boolean(state.steps && state.steps.length);
  }

  /** The words of a step's fix button, from its act (the extension sends only names and sizes). */
  function stepFixLabel(fix) {
    if (fix.act === "allow") { return t(fix.busy ? "kit.approval.allowing" : "kit.approval.button"); }
    if (fix.act === "download" && !fix.size) { return t("translate.step.fix.download_nosize", { model: fix.model || "" }); }
    return t("translate.step.fix." + fix.act, { model: fix.model || "", size: fix.size || "" });
  }

  /**
   * A step's fix as a button. first: the first unmet step, whose fix is the blue one (kind "action"; pickPrimary
   * makes it the tab's primary). Every other fix is a text action (style guide 5.2: rows never carry boxed
   * buttons), so Allow Changes and the rest are never the prominent button unless they are the next step.
   */
  function stepButton(fix, first) {
    const kind = first ? "action" : "link";
    const label = stepFixLabel(fix);
    // A one-click token (Start Ollama, Use, Download, Allow Changes): sent as a confirm from a person's click only.
    if (fix.token) {
      const node = kit.button({
        label: label, kind: kind, busyOnClick: true, disabled: Boolean(fix.busy),
        onClick: function (event) { kit.tokenClick(event, fix.token, ctx.confirm); }
      });
      // Named on the node, so the run bar can tell this card already shows the same button (frame.hideTwin).
      node.dataset.token = fix.token;
      view.stepButtons.push({ node: node, off: Boolean(fix.busy) });
      return node;
    }
    // The rest open a place or check again; none of them changes anything, so none waits for an answer.
    const open = {
      allow: function () { ctx.op("approveProject"); },
      engine: openEngines, choose: openModels, others: openModels, languages: openLanguages,
      recheck: function () { ctx.send({ type: "refresh" }); }
    }[fix.act] || openEngines;
    // Check Again (recheck) shows the busy look until its result arrives in this card (style guide 7.9); the rest
    // open a place and change nothing.
    const node = kit.button({ label: label, kind: kind, busyOnClick: fix.act === "recheck", onClick: open });
    // Allow Changes without a token still answers (the op says why nothing changed), but not during a run.
    if (fix.act === "allow") {
      node.disabled = false;
      view.stepButtons.push({ node: node, off: false });
    }
    return node;
  }

  /** The status mark of a step: check when met, error on the next step, warning on a later one, a circle when it waits. */
  function stepMark(step) {
    if (step.state === "done") { return kit.status({ level: "ok", compact: true }).node; }
    if (step.state === "checking") { return kit.status({ level: "checking", compact: true }).node; }
    if (step.state === "blocked") { return kit.status({ level: "problem", compact: true }).node; }
    // Waiting for an earlier step is neutral: nothing can be done on this row yet (UX redesign 5, rule 7.11).
    if (step.waitsFor) { return kit.icon("circle-large-outline", { label: t("translate.step.waits", { number: step.waitsFor }) }); }
    return kit.status({ level: "attention", compact: true }).node;
  }

  /** The sentence of one step, from its id and state. */
  function stepText(step) {
    const values = { model: step.model || "", project: step.project || "", count: kit.number(step.count || 0) };
    if (step.id === "languages") { return kit.tp("translate.step.languages.done", step.count || 0); }
    if (step.id === "model_chosen" && step.model) { return t("translate.step.model_chosen.suggest", values); }
    const phase = step.state === "done" ? "done" : step.state === "checking" ? "checking" : "blocked";
    // A project the tool has no name for yet is "this project", never an empty name.
    const unnamed = step.id === "approval" && !step.project ? "_unnamed" : "";
    return t("translate.step." + step.id + "." + phase + unnamed, values);
  }

  /**
   * W3 (UX redesign 7.2, fix B4): the numbered steps before the first run, where the Translate button is. Only
   * the first unmet step has the blue fix, which runs in place (its progress shows in the run slot under it); a
   * later step says what it waits for, or carries its fix as a text action. The list ticks itself off as the
   * checks answer; when the last step clears, the extension sends no steps and the Translate button returns.
   */
  function drawSteps() {
    view.steps.replaceChildren();
    view.stepFix = null;
    view.stepButtons = [];
    view.stepSlotPlaced = false;
    if (!stepsShown()) { return; }
    const rows = state.steps.map(function (step, i) {
      // Allow Changes reads the approval switch itself, the one source of its token and its busy mark.
      const sw = state.approvalSwitch;
      if (step.id === "approval" && step.fix && sw && !sw.allowed) {
        step = Object.assign({}, step, { fix: Object.assign({}, step.fix, { token: sw.token, busy: sw.busy ? true : undefined }) });
      }
      const first = step.state === "blocked";
      const fix = step.fix && step.state !== "done" && step.state !== "checking" && !step.waitsFor ? stepButton(step.fix, first) : null;
      if (first) { view.stepFix = fix; }
      // A met step keeps only a quiet way to change it (Change Languages), as text.
      const change = step.state === "done" && step.fix ? stepButton(step.fix, false) : null;
      const more = step.more && !step.waitsFor && step.state !== "done" ? stepButton(step.more, false) : null;
      const waits = step.state === "waiting" && step.waitsFor
        ? el("span", { class: "kit-muted", text: t("translate.step.waits", { number: step.waitsFor }) }) : null;
      // The approval row carries its own refusal line and run slot, beside the button that was clicked.
      const approval = step.id === "approval" ? approvalNotes(true) : null;
      // Start Ollama, Use and Download report under the step that offered them (anchor "engine").
      const slot = first && !view.stepSlotPlaced ? kit.runSlot("engine") : null;
      if (slot) { view.stepSlotPlaced = true; }
      return el("li", { class: "translate-step is-" + step.state, dataset: { step: step.id } }, [
        el("div", { class: "translate-step-line" }, [
          el("span", { class: "translate-step-number", text: kit.number(i + 1) }),
          stepMark(step),
          el("span", { class: "translate-grow", text: stepText(step) }),
          fix || change || more || waits ? el("span", { class: "translate-step-fix" }, [fix, more, change, waits]) : null]),
        // Why the last click started nothing, in the step's own row (errors inline, never a top banner).
        step.fix && step.fix.note ? el("p", { class: "kit-muted", role: "status", text: step.fix.note }) : null,
        step.error ? el("p", { class: "kit-muted", role: "status", text: step.error }) : null,
        approval, slot]);
    });
    // No unmet step had a row to hold the slot (only a check under way): the slot still exists once.
    const tail = view.stepSlotPlaced ? null : kit.runSlot("engine");
    if (tail) { view.stepSlotPlaced = true; }
    view.steps.appendChild(el("ol", { class: "translate-steps", "aria-label": t("translate.steps.title") }, rows));
    if (tail) { view.steps.appendChild(tail); }
  }

  /** The engine fold: the model in use, the graphics memory warning and a better model. Its checklist is the steps. */
  function drawEngine() {
    const engine = state.engine;
    const ready = engine.items.length === 0;
    const memory = memoryLines(engine);
    const body = [
      // W3: the checklist lines and their fixes moved to the numbered steps where the button is. Without the
      // steps (a read-only project, translation off) nothing can be run, so the run slot stays here.
      stepsShown() ? null : kit.runSlot("engine"),
      engine.models.map(function (m) { return el("p", { class: "kit-muted translate-model", text: modelLine(m) }); }),
      memory,
      engine.better ? el("div", { class: "translate-better" }, [
        // An optional offer, not a status: a plain icon. Fix: the neutral status mark read "Not tested" on hover.
        kit.icon("lightbulb"),
        // The model line above already gives the full details of the chosen model; only the name is new here.
        el("span", { class: "translate-grow", text: t("translate.engine.better", { name: engine.better.name }) }),
        // With the checklist open its button already leads there.
        ready ? kit.button({ label: t("translate.engine.see"), onClick: openEngines, busyOnClick: false }) : null
      ]) : null
    ];
    // W3: what blocks the engine is said once, on the numbered steps, so the section carries no second marker for
    // it (one signal per status): neutral while a step is open, its own level (the memory warning) otherwise.
    const level = memory ? "attention" : ready ? engine.level : "neutral";
    // The model details are a titled part of "This run" (they were their own fold; a closed fold per fact made the
    // tab dense). The status that fold carried now sits on the This run header, so a memory warning stays visible.
    // Fix: a neutral status with no word of its own reads "Not tested", which said nothing about the model.
    view.engine.replaceChildren();
    kit.append(view.engine, [el("h3", { class: "translate-title", text: t("translate.engine.title") }), body]);
    view.runFold.update({ level: level, word: level === "neutral" ? t("translate.engine.word_not_ready") : undefined });
    // Open only for the memory warning, the one thing this section still asks to be read.
    view.runFold.defaultOpen(Boolean(memory));
  }

  /**
   * W9: the model line of each language's row, named only when the languages use different models (one model for
   * every language is named once, in the engine card). Added to the home table's run plan for the rows to show.
   */
  function withModels(table) {
    const plan = {};
    Object.keys(table.plan || {}).forEach(function (locale) {
      const p = table.plan[locale];
      const found = state.engine.models.find(function (m) { return m.tag === p.model; });
      const modelLabel = p.model && state.engine.models.length > 1 ? t("translate.lang.model", { model: found ? found.name : p.model }) : "";
      plan[locale] = Object.assign({}, p, { modelLabel: modelLabel });
    });
    // The numbered steps carry their own Change Languages, so the table's head leaves its button out then.
    // Change Languages lives in "This run" (or in the steps), and the Languages section's header is the table's title.
    return Object.assign({}, table, { plan: plan, noChange: true, noTitle: true });
  }

  /**
   * The language another tab handed over (Problems > Translate These): one plain line says why that row
   * is the only one in the next run, and the row is opened and scrolled into view once per request. Selection
   * only: no op is sent here, so nothing starts.
   */
  function drawFocus() {
    const focus = state.focus;
    // A state from an older extension, or after Translate All Languages, has no focus: the note is gone.
    view.focusNote.hidden = !focus;
    // The note and its way back in one line: with no ticks, Translate All Languages is the only way to undo
    // the hand-over, so the note is never a state without its fix.
    view.focusNote.replaceChildren();
    // Kept for pickPrimary: once the handed-over language is done, this button is the tab's next step.
    view.allButton = focus ? kit.button({
      label: t("translate.lang.all"), kind: "secondary", busyOnClick: false,
      onClick: function () { ctx.op("allLanguages"); }
    }) : null;
    kit.append(view.focusNote, focus ? [el("span", { text: t("translate.lang.focus_note", { language: focus.name }) }),
    view.allButton] : []);
    if (!focus || focus.seq <= view.focusSeq) { return; }
    // Applied once per request: a redraw (a frame, a check) must not pull the page back to the row.
    view.focusSeq = focus.seq;
    // The table sits in a closed section by default: the hand-over opens it (by code, so it is not remembered).
    view.langFold.setOpen(true);
    // W9: the language table is a fixed section (no fold to open); its row of that language is scrolled to.
    const row = view.table ? view.table.rowOf(focus.locale) : null;
    if (row && typeof row.scrollIntoView === "function") {
      row.scrollIntoView({ block: "center", behavior: kit.reducedMotion() ? "auto" : "smooth" });
    }
  }

  /** True when the language table has rows to draw (it then names the languages and holds Change Languages). */
  function tableShown() {
    const table = state.table;
    return Boolean(table && root.SaropaOverviewParts && table.languages && table.languages.length);
  }

  /**
   * W9 (UX redesign 7.2): the language table, Overview's list moved under the Translate button (its rows, sort,
   * per-language actions, the change since the last check and Progress over time), drawn by Overview's builder
   * (root.SaropaOverviewParts.languageTable) from state.table. A failed project check shows its card above the last
   * good rows, with Check Again; nothing is drawn while the check has nothing to list (the steps and cards say why).
   */
  function drawLanguages() {
    const table = state.table;
    const parts = root.SaropaOverviewParts;
    view.tableFailure.replaceChildren();
    if (table && table.state === "failed") {
      const error = table.error || {};
      view.tableFailure.appendChild(kit.failure(Object.assign(
        kit.causeProps(error, ctx, { line: error.line || t("overview.failed.line"), fix: t("overview.failed.fix") }), {
          log: error.log,
        onOpenLog: error.logRef ? function () { ctx.openRef(error.logRef); } : null,
        retry: { label: t("overview.failed.retry"), onClick: function () { ctx.send({ type: "refresh" }); } }
      })));
    }
    const shown = tableShown();
    if (shown) {
      if (!view.table) {
        view.table = parts.languageTable(ctx);
        view.tableHolder.appendChild(view.table.node);
      }
      view.table.update(withModels(table), state.confirm || null);
    }
    if (view.table) { view.table.node.hidden = !shown; }
    view.langFold.node.hidden = !shown;
    if (shown) { drawLanguagesHeader(table); }
    drawFocus();
    drawSummary();
  }

  /**
   * The Languages section's header: how many languages, the worst status among them (so a closed table never
   * hides a warning) and, while any is not fine, one plain sentence saying where the fix is (style guide 7.11).
   * The section opens by itself while a row holds a question, a result or a run, so that feedback is never
   * out of sight (a click's outcome shows where the click was).
   */
  function drawLanguagesHeader(table) {
    const rows = table.languages;
    const worst = rows.some(function (r) { return r.level === "problem"; }) ? "problem"
      : rows.some(function (r) { return r.level === "attention"; }) ? "attention" : "ok";
    view.langFold.update({
      count: rows.length, level: worst,
      note: worst === "ok" ? "" : t("translate.lang.fold_note")
    });
    // A row's own feedback (open question, result with Undo, run bar, refusal note) forces the section open once
    // when it appears; a reader who then closes it stays in charge until the next new feedback.
    const only = table.only || {};
    const anchored = Boolean(state.confirm && typeof state.confirm.anchor === "string" && state.confirm.anchor.indexOf("lang:") === 0);
    const feedback = anchored || rows.some(function (r) { return r.result || r.busy || r.running; })
      || Object.keys(only).some(function (k) { return only[k] && (only[k].busy || only[k].note); });
    if (feedback && !view.langFeedback) { view.langFold.setOpen(true); }
    view.langFeedback = feedback;
  }

  /**
   * "French, German and 21 more" for the languages line: the first two names, then how many more. Every
   * language with its count is in the line's tooltip, so the full list is one hover away.
   */
  function languagesText(rows) {
    const names = rows.map(function (r) { return r.name; });
    if (names.length <= 3) { return names.join(", "); }
    return t("translate.summary.languages_more", { first: names.slice(0, 2).join(", "), count: kit.number(names.length - 2) });
  }

  /** "Qwen 3.5 9B (French: Gemma 3 12B)": the default model and each language's own exception. */
  function modelText(m) {
    const others = m.others.map(function (o) { return t("translate.summary.model_other", { language: o.language, model: o.model }); });
    const main = m.main || t("translate.summary.model_none");
    return others.length ? t("translate.summary.model_with", { model: main, others: others.join(", ") }) : main;
  }

  /**
   * The read-only lines under the headline (UI plan 4.4 rows 2 and 3; item 35), under their own section title:
   * the one model setting with Change Model, and whether background runs include the project with its link to
   * Setup > Projects. The languages line is drawn only while there is no language table, which otherwise lists
   * them and holds Change Languages (each fact once). Each is a fact with the button that changes it.
   */
  function drawSummary() {
    const rows = state.languages;
    const lines = [];
    // W3: the languages step of the steps list says the same fact with the same Change Languages, so the line
    // is left out while the steps show (each fact once per screen).
    // Fix: the line also repeated the names of the language table right below it.
    // The table below is closed by default, so the line (with Change Languages) stays here, in "This run".
    if (rows.length && !stepsShown()) {
      const tip = rows.map(function (r) { return t("translate.summary.language_tip", { language: r.name, count: kit.number(r.total) }); }).join("\n");
      lines.push(el("p", { class: "translate-summary-line", title: tip }, [
        el("span", { class: "translate-summary-label", text: t("translate.summary.languages") }),
        el("span", { class: "translate-grow", text: languagesText(rows) }),
        kit.button({ label: t("translate.summary.change_languages"), kind: "secondary", busyOnClick: false, onClick: openLanguages })]));
    }
    // The model line waits for the engine check: a guessed model name would be a wrong fact.
    if (state.modelLine) {
      lines.push(el("p", { class: "translate-summary-line" }, [
        el("span", { class: "translate-summary-label", text: t("translate.summary.model") }),
        el("span", { class: "translate-grow", text: modelText(state.modelLine) }),
        kit.button({ label: t("translate.summary.change_model"), kind: "secondary", busyOnClick: false, onClick: openModels })]));
    }
    // Background runs: read-only here; the switch is on Setup > Projects (work item 35).
    if (state.background !== null && state.background !== undefined) {
      lines.push(el("p", { class: "translate-summary-line" }, [
        el("span", { class: "translate-summary-label", text: t("translate.summary.background") }),
        el("span", { class: "translate-grow", text: t(state.background ? "translate.summary.background_on" : "translate.summary.background_off") }),
        // Fix: Projects is a tab of the Setup screen, and a screen drops another screen's switchTab, so the
        // button did nothing. The openScreen command opens it, as every other cross-screen link does.
        kit.button({
          label: t("translate.summary.change_background"), kind: "secondary", busyOnClick: false,
          onClick: function () { ctx.command("saropaTranslate.openScreen", "projects"); }
        })]));
    }
    // Fix: after a failed count the rows still showed their old numbers as if current; they are now named
    // as the last good check.
    // Not when the failure card above already says "Last good check" with its time.
    if (state.status === "failed" && rows.length && !state.lastGoodAt) {
      lines.unshift(el("p", { class: "kit-muted translate-summary-line", text: t("translate.lang.last_good") }));
    }
    view.summary.replaceChildren();
    // The lines sit under the "This run" header (the old Run settings title); no second title here.
    kit.append(view.summary, lines);
    view.summary.hidden = !lines.length;
    // The closed header says the run in one sentence (languages, then model), so it is readable without opening.
    const said = [];
    if (rows.length) { said.push(languagesText(rows)); }
    if (state.modelLine) { said.push(modelText(state.modelLine)); }
    // The pill: how many texts the run would translate, or that the count is not in yet (state.total is not a number
    // while counting or after a failed count), so the fact is never a guessed number.
    const runFact = typeof state.total === "number" ? kit.tp("translate.count.texts", state.total + regionalLeft()) : t("translate.fact.counting");
    view.runFold.update({ note: said.join(" \u00b7 "), fact: runFact });
  }

  /**
   * The newer-check line: how many stored translations fail a check added or tightened since they were made, and
   * Review Them, which opens Review on that group (its Redo, Approve and Edit clear each one). A warning with its way
   * to the fix in the same line (style guide 7.11). None, or a list that could not be read: nothing is drawn.
   */
  function drawStricter() {
    view.stricter.replaceChildren();
    const count = state.stricter || 0;
    view.stricter.hidden = !count;
    // Nothing newly fails: no line at all (owner ruling), not a green "0".
    if (!count) { return; }
    view.stricter.appendChild(el("p", { class: "translate-summary-line", role: "status" }, [
      kit.status({ level: "attention", compact: true }).node,
      el("span", { class: "translate-grow", text: kit.tp("translate.stricter.line", count) }),
      // Only opens another tab (style guide 5.2): a link with the arrow, never the tab's blue button.
      kit.button({
        label: t("translate.stricter.review"), icon: "arrow-right", kind: "link", busyOnClick: false,
        onClick: function () { ctx.op("reviewStricter"); }
      })]));
  }

  /** True while the project may not be written, so no button that writes it is shown. */
  function writeBlocked() {
    return state.approval === "needed" || state.approval === "read_only";
  }

  /** True while the extension is acting on the approval button's click (approvalSwitch.busy). */
  function approvalWaiting() {
    return Boolean(state && state.approvalSwitch && state.approvalSwitch.busy);
  }

  /** True while the numbered steps hold the approval (W3): its line, refusal and run slot are drawn there. */
  function approvalInSteps() {
    return stepsShown() && state.steps.some(function (s) { return s.id === "approval"; });
  }

  /**
   * Why the last approval click failed, or that it changed nothing, and the approval's run slot. inStep: drawn
   * in the approval step's row (W3), so the refusal stands beside the button that was clicked.
   */
  function approvalNotes(inStep) {
    // One line for the last click: the tool's reason when it refused, else what changed.
    // Fix: on a read-only project the sentence drew the red failure mark, though nothing failed and nothing can clear it.
    const readOnly = state.approval === "read_only";
    const error = state.approvalError
      ? el("p", { class: "translate-approval-error", role: "status" }, [readOnly ? null : kit.status({ level: "problem", compact: true }).node,
      el("span", { class: "translate-grow", text: state.approvalError }),
      // A failed approval change keeps its log reachable (the run bar is gone by now).
      state.approvalLogRef ? kit.button({
        copyPath: true, label: t("kit.run.open_log"), kind: inStep ? "link" : "secondary", busyOnClick: false,
        onClick: function () { ctx.openRef(state.approvalLogRef); }
      }) : null])
      : state.approvalDone
        ? el("p", { class: "translate-approval-error", role: "status" }, [kit.status({ level: "ok", compact: true }).node,
        el("span", { class: "translate-grow", text: state.approvalDone })]) : null;
    // An outdated click on an allowed project: no warning or success icon, since nothing happened or needs doing.
    const note = state.approvalNote ? el("p", { class: "kit-muted", role: "status", text: state.approvalNote }) : null;
    // The slot shows the approval change's progress or failure beside the button that was clicked.
    return [error, note, kit.runSlot("approval")];
  }

  /** The Allow Changes line (or the read-only sentence) and why the last try failed; null when neither. */
  function approvalBox() {
    view.approvalButton = null;
    // W3: while the steps hold the approval, Allow Changes is one numbered step there, never a second button here.
    if (approvalInSteps()) { return null; }
    // The switch's click sends its one-click token as a confirm: one click allows or disallows.
    const line = kit.approvalLine({
      state: state.approval, primary: true,
      switch: state.approvalSwitch || null, onSwitch: function (token) { ctx.confirm(token); },
      onAllow: function () { ctx.op("approveProject"); }
    });
    // Only Allow Changes is the tab's chosen button; Disallow Changes never takes the focus first.
    if (line && !(state.approvalSwitch && state.approvalSwitch.allowed)) {
      view.approvalButton = line.querySelectorAll("button")[0] || null;
    }
    const notes = approvalNotes(false);
    // Nothing to say (allowed or unknown, no last click): no box, as before the steps.
    return line || notes[0] || notes[1] ? el("div", { class: "translate-approval" }, [line].concat(notes)) : null;
  }

  /**
   * Allow Changes inside a card whose own write it blocks (plan 5.1: inline only where an action is blocked).
   * It replaces the sentence "Press Allow Changes at the top of this tab first", which named a fix the card
   * did not hold (UI guide 7.11). Fix (W3 owner brief): it was blue, so a setup act outranked the card's own
   * work; it is the gray secondary button now, and blue only as the first unmet step of the Translate steps.
   */
  function cardAllow() {
    const button = kit.allowButton({
      state: state.approval, primary: false,
      switch: state.approvalSwitch || null, onSwitch: function (token) { ctx.confirm(token); },
      onAllow: function () { ctx.op("approveProject"); }
    });
    if (button) { button.classList.add("btn-secondary"); }
    return button ? el("div", { class: "kit-actions" }, button) : null;
  }

  /**
   * "1,800 left: 1,550 for Translate, 250 for the AI export": the number every screen shows and the parts that add up
   * to it, so the Translate button's smaller number is read as one of them. Null with nothing left, or while the parts
   * are not known. Owner (2027-01-02, "Why are they separated? How does this help users?"): regional English was a part
   * of its own, which only says how the tool works inside. A run writes it too, so it is in the part for Translate.
   */
  function leftLine() {
    const left = state.left;
    if (!left || !left.left || !left.next) { return null; }
    const counts = { translate: left.next.translate + left.next.rules, by_hand: left.next.by_hand };
    const parts = ["translate", "by_hand"].filter(function (id) { return counts[id] > 0; })
      .map(function (id) {
        // Each number opens exactly its texts, as on Status; regional English alone opens its card further down.
        const words = kit.tp("status.left." + id, counts[id], { count: kit.number(counts[id]) });
        const args = id === "translate" && !left.next.translate ? ["translate", { section: "regional" }] : ["problems", { next: id }];
        return kit.button({ label: words, kind: "link", icon: "arrow-right", busyOnClick: false,
          onClick: function () { ctx.command("saropaTranslate.openScreen", args); } });
      });
    return el("p", { class: "kit-headline-detail" }, [el("span", { text: t("translate.head.left", { count: kit.number(left.left) }) }), " "].concat(parts));
  }

  /** Regional English still to be written; 0 while the parts of what is left are not known. */
  function regionalLeft() {
    return (state.left && state.left.next && state.left.next.rules) || 0;
  }

  /**
   * True when regional English is all Translate has left to do. The button then writes it at once (no model, so no
   * engine is needed), instead of the screen saying that nothing is left for it.
   */
  function regionalOnly() {
    return counted() && state.total === 0 && regionalLeft() > 0 && Boolean(state.regional && state.regional.writes > 0);
  }

  /** Write the regional English, as the button of its own card does (a one-click token, else the op). */
  function writeRegional(event) {
    const write = state.regionalWrite;
    if (write) { kit.tokenClick(event, write.token, ctx.confirm); } else { ctx.op("regional"); }
  }

  /** The headline above the list: how much waits, or that nothing does. */
  function drawHeadline() {
    view.headline.replaceChildren();
    const approval = approvalBox();
    if (state.status !== "ready") {
      // With no headline (the count failed) the line still says why the buttons are gone.
      kit.append(view.headline, [approval]);
      return;
    }
    const done = state.total === 0 && !regionalOnly();
    // Fix: with texts left that no run takes, the headline said every language is translated.
    const rest = done && Boolean(leftLine());
    // "Nothing to do" is only true when the regional files and the text list are current too.
    const filesWait = Boolean((state.regional && (state.regional.writes > 0 || state.regional.create.length)) ||
      (state.manifest && state.manifest.stale));
    const headline = kit.headline({
      // Waiting texts are a warning only while a button here can clear them (Translate, or the engine and
      // Allow Changes buttons that unblock it). With translation runs off in this version nothing can, so
      // the headline is a plain fact (info), not a warning with no fix.
      // Fix: a read-only project can never be written, so its waiting texts are a plain fact as well; the
      // yellow headline had nothing to clear it.
      tone: rest ? "info" : done ? "ok" : state.translation && state.approval !== "read_only" ? "warn" : "info",
      title: rest ? t("translate.head.rest") : done ? t("translate.head.done") : kit.tp("translate.head.waiting", state.total),
      // Fix: "Nothing to do here." stood above a waiting Review of the changed files; it is said only when
      // there is truly no next step.
      // W3: while steps block the first run, the detail says how many are left (UX redesign 7.2).
      detail: rest ? null : done && !filesWait && !finishFiles() ? t("translate.head.done_detail")
        : !done && stepsShown() ? kit.tp("translate.head.steps", unmetSteps()) : null
    });
    // Beside the detail it replaces: the steps that block the first run come first.
    if (rest || (!done && !stepsShown())) { kit.append(headline, [leftLine()]); }
    // What no run takes is closed on Status, where the file for an AI is written and imported.
    if (rest) { headline.appendChild(kit.finishLink(ctx)); }
    // Inside the headline card, beside what it holds back.
    kit.append(headline, [approval]);
    view.headline.appendChild(headline);
  }

  /** How many steps are still unmet (the next one and the later ones; a check under way is not counted). */
  function unmetSteps() {
    return (state.steps || []).filter(function (s) { return s.state === "blocked" || s.state === "waiting"; }).length;
  }

  /** Why the Translate button is off, or null when it may be clicked. */
  function blockedReason() {
    if (!state.translation) { return "translate.go.off"; }
    // A link of the Translate path that would make the click fail (the environment still marked as an AI agent session,
    // an unreadable project list): the button says so in place, with the fix under it (drawActions).
    if (readyBlock()) { return "translate.go.not_ready"; }
    // Owner ruling (contacts report: "it is stupid to instantly block translations"): a count that failed, runs or
    // never ran no longer turns Translate off; the run works out its own texts. An engine check still under way or
    // unreadable is information too: only a real engine problem (the run would refuse it) holds the button.
    if (engineProblems()) { return "translate.go.blocked"; }
    if (counted() && !state.selected.texts) { return "translate.go.nothing_chosen"; }
    return null;
  }

  /**
   * True when the numbers come from a count that worked. A state without the field (an older host, a saved screenshot
   * fixture) is read as counted, as every state was before the field existed.
   */
  function counted() {
    return state.counted !== false;
  }

  /** The readiness link that would make a click fail, or null (translateReady.ts "blocks"). */
  function readyBlock() {
    return state.readiness && state.readiness.blocking ? state.readiness.blocking : null;
  }

  /** True while an engine line names something the run would refuse (not a check that is only running or unread). */
  function engineProblems() {
    return state.engine.items.some(function (item) { return item.id !== "checking" && item.id !== "unreadable"; });
  }


  /**
   * True while the frame's run is a translation run or redo under way (running and pausable): the run frame.js leaves
   * to the sidebar (its inSidebar), so the page draws no bar for it.
   *
   * Fix (review): the pointer to the sidebar keyed on state.running, the languages of a run started from this page.
   * After a Resume, or a redo started from Review, that list is empty, so the line said "Another run is under way on
   * this screen." while no bar showed on the screen. The frame's own run is the one fact both sides agree on.
   */
  function sidebarRunning() {
    const frame = ctx.frame();
    const run = frame && frame.run;
    return Boolean(run && run.phase === "running" && run.pausable);
  }

  /** True while a paused translation run of this screen waits for Resume. */
  function paused() {
    const frame = ctx.frame();
    return Boolean(frame && frame.paused);
  }

  /**
   * How many texts the next run translates: the ticked preview texts when any are ticked, else every text
   * of the chosen languages. Fix: the button said "Translate 114 Texts" while its question said 2.
   * A run of every language ends with the regional English, so those texts are in its number: the button, the headline
   * and Status say the same. Not with one language or ticked texts, where the number is about those alone.
   */
  function goCount() {
    if (state.run.picked > 0) { return state.run.picked; }
    return state.selected.texts + (!state.focus && state.selected.texts === state.total ? regionalLeft() : 0);
  }

  /** True when Finish leads: every language is meant, and a click on Translate would work too. */
  function finishLeads() {
    const offer = state.finishAll;
    return Boolean(offer && (offer.running || (!paused() && blockedReason() === null)) && counted() && state.total > 0 && !state.focus &&
      !state.run.picked && !writeBlocked() && !stepsShown());
  }

  /** Start Finish on Status's own token and show it there, where its steps and Stop are. */
  function startFinish(event) {
    const offer = state.finishAll;
    if (offer && offer.token) { kit.tokenClick(event, offer.token, function (token) { ctx.send({ type: "confirm", tab: "status", confirmId: token }); }); }
    ctx.command("saropaTranslate.openScreen", ["status", {}]);
  }

  /** Finish beside Translate: with it shown, Translate alone is the rarer choice and sits in the screen's menu. */
  function drawFinish() {
    const leads = finishLeads();
    view.finishAll.hidden = !leads;
    view.go.classList.toggle("kit-overflow", leads);
    if (!leads) { return; }
    const running = state.finishAll.running;
    view.finishAll.querySelectorAll("span.btn-label")[0].textContent = t(running ? "translate.finish.show" : "kit.finish");
    // Two runs on the same files would fight, so Translate waits for the Finish under way.
    if (running) { view.go.disabled = true; }
    view.goLine.textContent = t(running ? "translate.finish.running" : "translate.finish.line") +
      (!running && state.left && state.left.changed ? " " + kit.tp("translate.go.changed", state.left.changed, { count: kit.number(state.left.changed) }) : "");
  }

  /** The Translate button, its model line and Preview. */
  function drawActions() {
    // With nothing waiting anywhere there is nothing to translate or preview. Only a count that worked can say so: while
    // the count runs or after it failed, Translate stays (owner ruling, contacts report).
    view.actions.hidden = counted() && state.total === 0 && !regionalOnly();
    // Preview lists counted texts, so without a count it has nothing to show.
    // It sits in "This run" now; with nothing waiting there is nothing to preview, as before.
    view.previewButton.hidden = !counted() || state.total === 0;
    // Regional English alone needs no engine and no chosen language: only a click already being acted on holds it.
    const alone = regionalOnly();
    const blocked = alone ? null : blockedReason();
    view.go.querySelectorAll("span.btn-label")[0].textContent = goLabel();
    // W8: the button also waits while its own one click is being acted on, so a double click starts one run.
    view.go.disabled = blocked !== null || (alone ? view.regionalOffNow || Boolean(state.regionalWrite && state.regionalWrite.busy)
      : Boolean(state.translateStart && state.translateStart.busy));
    // Fix: the button was hidden while an open question carried the same label; it stays now (a click re-asks, which
    // replaces the question). It is not offered while the project may not be written; Preview stays.
    // W3: while steps block the first run they stand in the button's place, so the button is not drawn at all.
    view.go.hidden = writeBlocked() || stepsShown();
    // The model is named once, in the engine card; the texts are in the headline and the button.
    // Without a count the line says what the click covers instead of a language number it does not have.
    const uncountedLine = state.focus ? t("translate.go.line_uncounted_one", { language: state.focus.name })
      : t("translate.go.line_uncounted");
    let line = blocked === "translate.go.not_ready" ? t(blocked, { reason: readyText(readyBlock()) })
      : blocked ? t(blocked) : counted() ? kit.tp("translate.go.line", state.selected.languages) : uncountedLine;
    // W8: a one-click start says what follows the click, since no question names it first; an out-of-date click
    // says it started nothing (the host's sentence), so the click is never without an outcome.
    const start = state.translateStart;
    if (!blocked && start) { line = start.note || line + " " + t("translate.go.undo"); }
    // Texts done again because their US English changed are in the button's number and are not left: said, so the two
    // numbers can be compared.
    if (!blocked && counted() && state.left && state.left.changed) {
      line += " " + kit.tp("translate.go.changed", state.left.changed, { count: kit.number(state.left.changed) });
    }
    // The run's progress and controls moved from this page to the sidebar (owner request: always in view, no layout
    // shift), so while a translation goes or waits paused the line under the button says where they are. It changes
    // the line's text only, so the page keeps its layout.
    if (alone) { line = t("translate.go.regional"); }
    const where = sidebarRunning() ? t("translate.go.in_sidebar") : paused() && !busy() ? t("translate.go.paused_in_sidebar") : "";
    if (where) {
      // Fix (review): the pointer replaced the whole line, so a Translate button disabled for another reason (the
      // translation is off, an engine problem, nothing chosen) lost the sentence that says why and what to do. The
      // reason stays and the pointer follows it.
      // Fix (second review): a click that started nothing (start.note, the host's sentence) was overwritten by the
      // pointer while a run was paused, so that click had no visible outcome. Its note stays and the pointer follows.
      const said = blocked ? t(blocked) : !blocked && start && start.note ? start.note : "";
      line = said ? said + " " + where : where;
    }
    view.goLine.textContent = line;
    drawFinish();
    // Fix: a button held back by the model had a sentence and nothing to press; the line now has its fix. With
    // the steps shown, or writes blocked, the line is not drawn, so neither is the button.
    // Made only when needed, so the tab never holds a second, unseen Open Engine button.
    const needsEngine = blocked === "translate.go.blocked" && !writeBlocked() && !stepsShown();
    // The blocking link's own fix stands beside the button (made or removed only when the link changes).
    const block = blocked === "translate.go.not_ready" ? readyBlock() : null;
    // Fix (review): readyFixButton reads busy() once when drawn, so the button kept the disabled state of the frame it
    // was made in (Restart Background Helper stayed enabled after a run began and could end it; one drawn during a run
    // stayed disabled after it ended). The run state is part of the key, so the button is remade when it flips.
    const blockKey = block ? block.id + ":" + block.fix.act + ":" + (busy() ? "run" : "idle") : "";
    if (view.readyFixKey !== blockKey) {
      view.readyFixKey = blockKey;
      view.readyFix.replaceChildren.apply(view.readyFix, block ? [readyFixButton(block.fix)] : []);
    }
    // Style guide 7.16: a progress frame changes nodes in place; the button is made or removed only when its need flips.
    if (needsEngine !== (view.engineFix.children.length > 0)) {
      view.engineFix.replaceChildren.apply(view.engineFix,
        needsEngine ? [kit.button({ label: t("translate.engine.open"), busyOnClick: false, onClick: openEngines })] : []);
    }
    // The line under the button says what a click would do, so it goes with the button.
    // With the steps shown the line under a missing button would name a click there is no button for.
    view.goLine.hidden = writeBlocked() || stepsShown();
    // The button is disabled for a readiness block even while the numbered steps stand where it is: the reason shows.
    view.previewButton.querySelectorAll("span.btn-label")[0].textContent =
      t(state.preview.open ? "translate.preview.close" : "translate.preview.open");
    // A screen reader hears whether the preview below is open.
    view.previewButton.setAttribute("aria-expanded", String(Boolean(state.preview.open)));
    // Opening the preview opens the section that holds its button (by code, once), so Close Preview is in view.
    if (state.preview.open && !view.previewWasOpen) { view.runFold.setOpen(true); }
    view.previewWasOpen = Boolean(state.preview.open);
  }

  /**
   * The preview list under the actions. Drawn from a new state only (style guide 7.16): a progress frame only locks or
   * redraws nothing for a run, so a run's ticks never rebuild the list or move the page.
   */
  function drawPreview() {
    view.preview.replaceChildren();
    if (state.preview.open) {
      const rows = state.preview.rows.map(function (r) {
        // A box per text: ticked texts are the only ones the next run translates (in every ticked language).
        const box = el("input", {
          type: "checkbox", class: "translate-pick",
          "aria-label": t("translate.preview.pick", { text: r.english || r.text })
        });
        box.checked = Boolean(r.picked);
        kit.listen(box, "change", "translate drawPreview: box change", function () {
          // Fix: a refused pick left the box ticked or cleared against what the tool holds; the revert redraws its value.
          kit.optimistic(box, function () { box.checked = Boolean(r.picked); });
          ctx.op("pickText", { key: r.key, on: box.checked });
        });
        return el("li", { class: "translate-preview-row" }, [
          box,
          el("span", { class: "translate-preview-lang", text: r.language }),
          el("span", { class: "translate-grow", text: r.english || r.text }),
          r.english ? el("code", { class: "kit-muted", text: r.text }) : null
        ]);
      });
      kit.append(view.preview, el("section", { class: "kit-card translate-card" }, [
        el("h2", { class: "translate-title", text: t("translate.preview.title") }),
        rows.length ? el("ul", { class: "translate-preview-list" }, rows) : el("p", { text: t("translate.preview.empty") }),
        el("p", { class: "kit-muted", text: state.run.picked ? kit.tp("translate.preview.picked", state.run.picked) : t("translate.preview.pick_hint") }),
        state.preview.more ? el("p", { class: "kit-muted", text: t("translate.preview.more", { count: kit.number(state.preview.more) }) }) : null
      ]));
    }
  }

  /**
   * "Try {count} Texts" beside Preview Texts. Redrawn only when its data or the lock changed, so an open list of
   * texts and the keyboard's place survive the frame's progress updates.
   */
  /** Lock or unlock the Try card's controls in place without redrawing the card. */
  function syncTryLock() {
    if (!view || !view.tryTexts) { return; }
    const locked = busy();
    view.tryTexts.querySelectorAll(".try-lock").forEach(function (node) {
      node.disabled = locked;
    });
  }

  function drawTry() {
    const signature = JSON.stringify([state.tryTexts]);
    if (view.trySignature === signature) {
      syncTryLock();
      return;
    }
    view.trySignature = signature;
    const card = root.SaropaTryTexts.card(state.tryTexts, ctx, busy(), "translate");
    view.tryTexts.replaceChildren();
    if (card) { view.tryTexts.appendChild(card); }
    syncTryLock();
  }

  /** The sentence of a finished run. */
  function resultText(result) {
    const numbers = { left: kit.number(result.left) };
    if (result.phase === "counting") { return t("translate.result.counting"); }
    if (result.phase === "unknown") { return t("translate.result.unknown"); }
    if (result.kind !== "translate") {
      const suffix = result.phase === "finished" ? "" : "_" + result.phase;
      // Fix: a Create Regional Varieties run reported "Regional English"; the result is named like its card.
      const kind = result.kind === "regional" && state.regional && state.regional.otherLanguages ? "variety" : result.kind;
      return t("translate.result." + kind + suffix);
    }
    // Fix: when the count after a stopped or failed run failed, the zeros read as "Nothing ran." or "0 texts
    // written". The card says the texts could not be counted, with Count Again.
    if (result.uncounted) { return t("translate.result." + result.phase + "_uncounted"); }
    // A run started without a count: what it wrote is not known, only how many texts still wait after it.
    if (result.blind) { return kit.tp("translate.result." + result.phase + "_blind", result.left, numbers); }
    // A refused start wrote nothing and left nothing to count.
    if (result.phase === "failed" && !result.written && !result.left) { return t("translate.result.refused"); }
    // Plural by the number written, so one text never reads "1 texts".
    if (result.phase === "finished") {
      return kit.tp(result.left ? "translate.result.finished_held" : "translate.result.finished", result.written, numbers);
    }
    return kit.tp("translate.result." + result.phase, result.written, numbers);
  }

  /** The label of the Translate button, which a fix sentence names. */
  function goLabel() {
    // A number only from a count that worked; otherwise the plain "Translate Texts" (the run finds its own texts).
    return counted() && (state.selected.texts || regionalOnly()) ? kit.tp("translate.go", goCount()) : t("translate.go.none");
  }

  /**
   * The words for freeing graphics memory: the apps to close with what each holds, or that closing apps
   * is not enough, or the general sentence when the apps could not be read. *prefix* is the card's
   * string family; *values* carries what its sentences name.
   */
  function freeMemoryFix(prefix, cause, values) {
    if (!cause.apps) { return t(prefix + "vram", values); }
    if (!cause.appsEnough) { return t(prefix + "vram_not_enough", values); }
    const apps = cause.apps.map(function (a) {
      return t("translate.apps.item", { name: a.name, mb: kit.number(a.mb) });
    }).join(", ");
    return t(prefix + "vram_apps", Object.assign({ apps: apps }, values));
  }

  /** The cause with the largest shortfall: freeing for it frees enough for the others. */
  function largest(causes) {
    return causes.reduce(function (a, b) { return (b.short || 0) > (a.short || 0) ? b : a; });
  }

  /** Check Again for a graphics memory fix: the header's refresh, beside the sentence it re-reads. */
  function checkMemoryAgain() {
    return kit.button({
      label: t("translate.memory.again"), kind: "secondary", busyOnClick: false,
      onClick: function () { ctx.send({ type: "refresh" }); }
    });
  }

  /**
   * Why the models were not loaded, each model once, then one fix per kind of cause (UI style guide
   * 7.11). No button here can free graphics memory, so that fix is a sentence naming the Translate
   * button.
   */
  function causeLines(causes) {
    const lines = causes.map(function (c) {
      return el("p", { text: t("translate.cause." + c.code, { model: c.model, need: c.need || "", free: c.free || "" }) });
    });
    // Said once, however many models: why the next check may ask for more memory than this one did.
    if (causes.some(function (c) { return c.measuredDropped; })) {
      lines.push(el("p", { text: t("translate.cause.measured_dropped") }));
    }
    // One fix per kind: two models short of memory need one instruction, for the larger shortfall.
    const codes = causes.map(function (c) { return c.code; }).filter(function (c, i, all) { return all.indexOf(c) === i; });
    codes.forEach(function (code) {
      let same = causes.filter(function (c) { return c.code === code; });
      let text;
      if (code === "vram") {
        // A newer reading found room for these: only the others still need memory freed.
        same = same.filter(function (c) { return !c.fits; });
        text = same.length
          ? freeMemoryFix("translate.fix.", largest(same), { short: kit.number(largest(same).short), button: goLabel() })
          : t("translate.fix.vram_fits", { button: goLabel() });
      } else {
        text = t("translate.fix." + code, { button: goLabel() });
      }
      lines.push(el("p", { class: "kit-muted", text: text }));
    });
    // Offered only when a smaller model is installed; Change Model on the model line opens where it is chosen.
    // Same fix as memoryLines: link the Models tab; the cause line above already names the model and the memory.
    const tooBigCause = causes.filter(function (c) { return c.smaller && !c.fits && (c.code === "vram" || c.code === "not_resident"); })[0];
    if (tooBigCause) {
      lines.push(el("p", { class: "kit-muted", text: t("translate.cause.smaller_engine", { model: tooBigCause.model }) }));
    }
    return lines;
  }

  /** The count of texts the checks held back, or 0. */
  function heldBack() {
    const r = state.result;
    return r && r.kind === "translate" && r.phase === "finished" ? r.left : 0;
  }

  /**
   * The changed translation files the last run's card offers to open on Finish: only after a translation run
   * that wrote something. 0 means no such button.
   */
  function finishFiles() {
    const r = state.result;
    return r && r.kind === "translate" && (r.phase === "finished" || r.phase === "stopped") && r.written > 0
      ? state.changedFiles || 0 : 0;
  }

  /** The result card of the last run; it stays until the next run. */
  function drawResult() {
    view.result.replaceChildren();
    view.held = null;
    view.finish = null;
    const r = state.result;
    if (!r) { return; }
    const held = heldBack();
    if (held) {
      // Held back means the checks refused the text: Problems lists it. Never a prompt to review, and never the
      // tab's primary (review is optional, owner ruling).
      view.held = kit.button({
        label: kit.tp("translate.result.review", held), kind: "secondary", busyOnClick: false,
        onClick: function () { ctx.send({ type: "switchTab", tab: "problems" }); }
      });
    }
    // Work item 14: a translation run that wrote something leads on to Translate > Finish, where the changed
    // files are compared and committed. Gray until pickPrimary finds no earlier step (nothing left to
    // translate): then it is the tab's primary.
    const files = finishFiles();
    const finish = files ? kit.button({
      label: kit.tp("translate.result.finish", files), kind: "secondary", busyOnClick: false,
      onClick: function () { ctx.send({ type: "switchTab", tab: "finish" }); }
    }) : null;
    view.finish = finish;
    // Every warning names its fix in this card (UI style guide 7.11): held back has Problems, an uncounted
    // result has Count Again; a stopped or failed run gets one plain sentence saying what to do.
    const recount = r.phase === "unknown" || r.uncounted ? countAgain() : null;
    // A named cause replaces the general retry sentence with its own fix.
    const causes = r.phase === "failed" && r.causes ? r.causes : [];
    // The engine card already offers Open Engine while its checklist is open: never two of one button.
    const download = causes.some(function (c) { return c.code === "not_pulled"; }) && !state.engine.items.length
      ? kit.button({ label: t("translate.engine.open"), busyOnClick: false, onClick: openEngines }) : null;
    // Fix: a failed run with a log offered only Open Log, which clears nothing; it now says to read
    // the log and then press the button again.
    // Check Again re-reads the memory and the apps; the engine card's own button is never doubled.
    const measure = causes.some(function (c) { return c.code === "vram" || c.code === "vram_unknown"; })
      && !(state.engine.memory || []).length ? checkMemoryAgain() : null;
    // The run's cause (what happened, then the fix) replaces the general retry sentence. A button that
    // another control on this tab already offers (Open Engine, Show Held-Back Texts) is not drawn twice.
    const why = r.cause || null;
    // Start Ollama is the same act as the engine card's own Start Ollama: drawn once, in the engine card.
    const fixAction = why && why.action && !(why.action.tab === "engines" && state.engine.items.length)
      && !(why.action.token && state.engine.start)
      && !(why.action.tab === "problems" && held) ? why.action : null;
    const whyButton = kit.fixButton(fixAction, ctx);
    // Fix: a refusal whose own line says what to do also got "Press the button again", which contradicted it.
    const retryHint = !causes.length && !why && !r.fixInLine && (r.phase === "stopped" || r.phase === "failed")
      ? el("p", { class: "kit-muted", text: t(r.phase === "failed" && r.logRef ? "translate.result.fix_log" : "translate.result.fix_again") })
      : null;
    // W7: a translation run's card says when it ended and how long it worked, and carries Undo This Run (the panel
    // draws them on their own only for a run this card does not show, such as a redo started from Review).
    const own = r.kind === "translate";
    view.undoInResult = own && Boolean(state.panel && state.panel.undo);
    // Open Log sits in this card beside the result; the status badge is the one signal, so no frame.
    view.result.appendChild(el("section", { class: "kit-card translate-card", role: "status" }, [
      el("div", { class: "translate-card-head" }, [el("p", { class: "translate-grow translate-title", text: resultText(r) }),
      kit.status({ level: r.level }).node]),
      own ? endedLine() : null,
      r.phase === "failed" && r.line ? el("p", { text: r.line }) : null,
      // A run that did not finish names its log path here.
      r.phase === "failed" && r.log ? logPath(r.log) : null,
      causes.length ? causeLines(causes) : null,
      why ? el("p", { text: why.line }) : null,
      why ? el("p", { class: "kit-muted", text: why.fix }) : null,
      retryHint,
      view.held || finish || r.logRef || recount || download || measure || whyButton ? el("div", { class: "kit-actions" }, [whyButton, view.held,
        finish, recount, download, measure,
        r.logRef ? kit.button({
          copyPath: true, label: t("translate.result.log_open"), icon: "go-to-file", kind: "secondary",
          busyOnClick: false, onClick: function () { ctx.openRef(r.logRef); }
        }) : null]) : null,
      view.undoInResult ? kit.undoLine(state.panel.undo, ctx) : null
    ]));
  }

  /**
   * W7: "Ended 9:40 PM · worked 12:03" of the newest ended translation run or redo, or null when none ended. Working
   * time counts every part of a resumed run and no paused time.
   */
  function endedLine() {
    const e = state.panel && state.panel.ended;
    if (!e) { return null; }
    const text = e.ms === null ? t("translate.panel.ended", { time: kit.clock(e.at) })
      : t("translate.panel.ended_took", { time: kit.clock(e.at), took: kit.duration(e.ms) });
    return el("p", { class: "kit-muted translate-ended", text: text });
  }

  /**
   * The home's run panel (UX redesign W7), its top section: the frame places the run's one line in its slot (running or
   * paused with Show in Activity; ended with its verdict). This draws the last run's result card with Undo This Run and
   * Open Last Log. Activity plan surfaces 7 and 8: the per-language progress and the helper's other jobs ("Also
   * running") are gone; Activity shows both.
   */
  function drawPanel() {
    const panel = state.panel || { totals: null, names: {}, ended: null, undo: null };
    drawPanelLive();
    // The ended line and Undo This Run on their own, for a run whose result this tab's card does not show.
    const alone = !view.undoInResult && (panel.undo || (panel.ended && !(state.result && state.result.kind === "translate")));
    view.panelUndo.replaceChildren.apply(view.panelUndo, alone ? [endedLine(), kit.undoLine(panel.undo, ctx)].filter(Boolean) : []);
    view.panelUndo.hidden = !alone;
  }

  /** The part of the panel that follows each frame: Open Last Log, offered once a run ended or while one goes or waits. */
  function drawPanelLive() {
    const panel = state.panel || { totals: null, names: {}, ended: null, undo: null };
    view.panelLog.hidden = !(panel.ended || panel.undo || busy() || paused());
  }

  /** Language names of the regional tags; a language not in the project yet is named by the platform. */
  function regionalNames(tags) {
    return tags.map(function (l) {
      if (state.regional.names[l]) { return state.regional.names[l]; }
      try {
        return new Intl.DisplayNames(["en"], { type: "language" }).of(l) || l;
      } catch (_err) {
        // A tag the platform cannot read shows as itself.
        return l;
      }
    }).join(", ");
  }

  /**
   * How the last Add Found Regional English ended, as card children (the sentence, plus Open Log for a failure with a log).
   * Shared by both branches of the regional card. Fix: after a successful add the languages left the found list, the card
   * switched to its normal branch and the "Added ..." sentence was never drawn, so the click showed no outcome.
   */
  function foundNoteNodes(note) {
    if (!note) { return null; }
    return el("div", { role: "status" }, [
      el("p", { class: note.level === "problem" ? "" : "kit-muted", text: note.line }),
      note.logRef ? el("div", { class: "kit-actions" }, kit.button({
        copyPath: true, label: t("kit.run.open_log"), icon: "go-to-file",
        busyOnClick: false, onClick: function () { ctx.openRef(note.logRef); }
      })) : null
    ]);
  }

  /**
   * The preview of Set Up This Folder for one folder, in a closed section of the same card: the settings lines the change
   * would add (the tool's own dry run, nothing written), and the file sets that keep their current languages. Without
   * a preview the section says in words why and what to do (no warning without its fix: the sentence is the fix).
   * Null when the host sent no preview for the folder (an older host), so the card reads exactly as before.
   */
  function folderPreview(r, folder) {
    const p = r.folderPreviews && r.folderPreviews[folder];
    if (!p) { return null; }
    const id = "translate.regional.preview." + folder;
    // The reason it cannot be shown, with what to do, as the card's own sentence.
    if (p.note) {
      return kit.fold({
        id: id, title: t("translate.regional.folder_preview"), class: "translate-details",
        fact: t("translate.regional.preview_none"), children: el("div", { class: "kit-stack" }, [
          el("p", { class: "kit-muted", text: p.note }),
          // A failed dry run links its log, so the cause can be read without any command text in the sentence.
          p.logRef ? kit.button({
            copyPath: true, label: t("translate.result.log_open"), icon: "go-to-file", kind: "secondary",
            busyOnClick: false, onClick: function () { ctx.openRef(p.logRef); }
          }) : null])
      }).node;
    }
    return kit.fold({
      id: id, title: t("translate.regional.folder_preview"), class: "translate-details",
      count: p.lines.length, countLabel: kit.tp("translate.regional.preview_lines", p.lines.length, { count: kit.number(p.lines.length) }),
      children: el("div", { class: "kit-stack" }, [
        p.pinned ? el("p", { class: "kit-muted", text: p.pinned }) : null,
        el("pre", { class: "translate-preview-lines", tabindex: "0", text: p.lines.join("\n") })])
    }).node;
  }

  /** Regional English: its state, a before-and-after, and the button. */
  function drawRegional() {
    view.regional.replaceChildren();
    view.regionalButton = null;
    view.regionalOffNow = false;
    const r = state.regional;
    if (!r) {
      if (state.regionalError) {
        view.regional.appendChild(card("regional", t("translate.regional.title"), "problem", undefined,
          partFailure(t("translate.regional.failed"), state.regionalError), false, t("translate.fact.failed")));
      }
      return;
    }
    // WS27: with regional versions of other languages the card is Create Regional Varieties.
    const other = Boolean(r.otherLanguages);
    const varietyNotes = varietyBlocks();
    // The uncovered folders (a language may be in several): one block each, built once for both branches of the card.
    const looseFound = (r.found || []).filter(function (f) { return !f.covered; });
    const names = function (list) { return regionalNames(Array.from(new Set(list.map(function (f) { return f.locale; })))); };
    // One block per folder no file set covers: its languages, the folder (a link), and its own fix button, so a
    // click names exactly the folder it sets up. A failed set-up also offers Open Languages, where the file set can
    // be added by hand (the failure line says why the automatic way could not).
    const looseBlocks = Array.from(new Set(looseFound.map(function (f) { return f.folder || "."; }))).map(function (folder) {
      const here = looseFound.filter(function (f) { return (f.folder || ".") === folder; });
      return el("div", { class: "kit-stack" }, [
        el("p", { text: t("translate.regional.found_loose", { languages: names(here) }) }),
        // The folder opens in the file manager (a link) when the host issued a token for it; plain path otherwise.
        el("p", { class: "kit-log" }, (r.folderRefs && r.folderRefs[folder])
          // Fix (style guide 5.2 rules 4 and 5): the opener and its Copy Path twin were two adjacent links; it opens a folder
          // in the file manager, so it is the default button with folder-opened.
          ? kit.button({ copyPath: true, label: folder, icon: "folder-opened", busyOnClick: false, onClick: function () { ctx.openRef(r.folderRefs[folder]); } })
          : el("code", { class: "kit-path", text: folder })),
        // The change before the click, read-only: the settings lines Set Up This Folder would add (closed until opened).
        folderPreview(r, folder),
        el("div", { class: "kit-actions" }, kit.button({
          label: t("translate.regional.set_up"), kind: "secondary",
          busyOnClick: false, disabled: Boolean(r.foundBusy), onClick: function () { ctx.op("regionalSetUpFolder", { folder: folder === "." ? "" : folder }); }
        }))
      ]);
    });
    if (!r.locales.length && r.found && r.found.length) {
      // Regional English files exist on disk but the settings do not list them. The card says so and carries the fix:
      // Add Found Regional English for files a settings resource already reads, and Set Up This Folder, one per
      // folder, for a folder no resource covers (the same language in two folders gets a button for each).
      const covered = r.found.filter(function (f) { return f.covered; });
      const loose = looseFound;
      const note = r.foundNote || null;
      view.regional.appendChild(card("regional", t("translate.regional.title"), "attention", t("translate.regional.word_found"), [
        el("p", { class: "kit-muted", text: t("translate.regional.about") }),
        covered.length ? el("p", { text: t("translate.regional.found_covered", { languages: names(covered) }) }) : null,
        covered.length ? el("div", { class: "kit-actions" }, kit.button({
          label: t("translate.regional.add_found"), kind: "secondary",
          busyOnClick: false, disabled: Boolean(r.foundBusy), onClick: function () { ctx.op("regionalAddFound"); }
        })) : null
      ].concat(looseBlocks, [
        loose.length ? el("p", { class: "kit-muted", text: t("translate.regional.found_loose_fix") }) : null,
        loose.length && note && note.level === "problem" ? el("div", { class: "kit-actions" }, kit.button({
          label: t("translate.regional.open_languages"), busyOnClick: false,
          onClick: function () { ctx.command("saropaTranslate.openScreen", ["languages", { section: "languages" }]); }
        })) : null,
        // How the last add ended: a problem names what failed, why and what to do; a log opens from its button.
        foundNoteNodes(note),
        // Undo of the last Set Up This Folder, or how the Undo ended (shared kit.undoLine).
        kit.undoLine(state.regionalUndo || null, ctx),
        kit.runSlot("regional")]), true, t("translate.fact.found")));
      return;
    }
    if (!r.locales.length) {
      // The fix is a regional language added on Setup > Languages, which the button opens. Fix (UI plan 4.4c):
      // it opened Overview, a Check page, so a translation task sent the user out of the setup flow.
      // Fix: the sentence and button stood bare on the page, under no title; they are a closed, neutral section
      // named like the card they become once a regional language exists.
      view.regional.appendChild(card("regional", t("translate.regional.title"), "neutral", t("translate.regional.word_none"), [
        el("p", { class: "kit-muted", text: t("translate.regional.none") }),
        el("div", { class: "kit-actions" }, kit.button({
          label: t("translate.regional.add"), busyOnClick: false,
          onClick: function () { ctx.command("saropaTranslate.openScreen", ["languages", { section: "languages" }]); }
        }))], false, t("translate.regional.word_none")));
      return;
    }
    const waiting = r.writes > 0 || r.create.length > 0;
    // Every language is ticked until the user unticks one; the button writes only the ticked ones.
    // An older state without `off` has every language ticked.
    const off = r.off || [];
    const ticked = r.locales.filter(function (l) { return off.indexOf(l) < 0; });
    if (waiting && !writeBlocked()) {
      // Blue: the safe fix of the card's warning (rule 5.1): spelling rules, no model, a backup is kept.
      // Plan 6b and 9.8: reversible, so it runs on its click (a one-click token) and the card offers Undo; without
      // a token (an older host) the op only says to click again.
      const write = state.regionalWrite || null;
      // Fix: a frame update re-enabled the button from the run bar alone; the other two reasons are kept for it.
      view.regionalOffNow = !ticked.length || Boolean(write && write.busy);
      // Fix (UX redesign 5.2): gray, not the blue "action" kind; the tab keeps one blue button.
      view.regionalButton = kit.button({
        label: other ? t("translate.variety.button") : t("translate.regional.button"), kind: "secondary",
        disabled: view.regionalOffNow,
        onClick: write ? function (event) { kit.tokenClick(event, write.token, ctx.confirm); } : function () { ctx.op("regional"); }
      });
    }
    // One tick per regional language, only when there is a choice to make.
    const picks = r.locales.length > 1 ? el("ul", { class: "translate-checks" }, r.locales.map(function (l) {
      const box = el("input", {
        type: "checkbox", class: "translate-tick", checked: off.indexOf(l) < 0,
        "aria-label": t("translate.regional.pick", { language: regionalNames([l]) })
      });
      kit.listen(box, "change", "translate drawRegional: box change", function () {
        // Fix: a refused tick must not stay ticked or cleared (see drawPreview).
        kit.optimistic(box, function () { box.checked = off.indexOf(l) < 0; });
        ctx.op("regionalTick", { locale: l, on: box.checked });
      });
      return el("li", {}, el("label", { class: "translate-label" }, [box, kit.flag(l, { name: regionalNames([l]) }), el("span", { text: regionalNames([l]) })]));
    })) : null;
    const changes = r.changes.map(function (c) {
      return el("li", { class: "translate-preview-row" }, [
        el("span", { class: "translate-preview-lang", text: regionalNames([c.locale]) }),
        el("span", { class: "kit-muted", text: c.previous === null ? t("translate.regional.new_value") : c.previous }),
        kit.icon("arrow-right"),
        el("span", { text: c.value })
      ]);
    });
    // Attention only while Create Regional English can clear it. Read-only: nothing can, so neutral.
    // Texts the rules cannot make never raise it: no button changes that, so they are a plain note below.
    // WS27: a regional note with its fix in this card raises it too (each note carries its button or sentence).
    const noteWaits = varietyNotes.attention && state.approval !== "read_only";
    // A folder no file set covers (a second folder of a language already set up) raises it too: its own Set Up This
    // Folder button below is the fix, so the warning always has one in the same card.
    const level = !waiting && !noteWaits && !looseBlocks.length ? "ok" : state.approval === "read_only" ? "neutral" : "attention";
    // Adapt with the Model: offered only when a language has its adapt switch on; its click asks first.
    // Fix: when a note already offered Adapt with the Model, the card showed the same button a second time.
    const adapt = state.varieties && state.varieties.adapt && !writeBlocked() && state.translation && !varietyNotes.adapt
      ? kit.button({ label: t("translate.variety.fix.adapt"), busyOnClick: true, onClick: function () { ctx.op("adapt"); } }) : null;
    // Neutral here means the project is never changed; without its own word the mark reads "Not tested".
    view.regional.appendChild(card("regional", other ? t("translate.variety.title") : t("translate.regional.title"), level,
      level === "neutral" ? t("translate.read_only_word") : undefined, [
      el("p", { class: "kit-muted", text: other ? t("translate.variety.about") : t("translate.regional.about") }),
      el("p", {
        text: !waiting ? (other ? t("translate.variety.current") : t("translate.regional.current"))
          : r.locales.length > 1
            // With more than one language the ticks below (and the rows above) already name them.
            ? kit.tp("translate.regional.waiting_count", r.writes, { count: kit.number(r.writes) })
            : kit.tp("translate.regional.waiting", r.writes, { languages: regionalNames(r.locales) })
      }),
      picks,
      !ticked.length ? el("p", { class: "kit-muted", text: t("translate.regional.none_ticked") }) : null,
      r.create.length ? el("p", { text: t("translate.regional.create", { languages: regionalNames(r.create) }) }) : null,
      r.errors ? el("p", { class: "kit-muted", text: kit.tp("translate.regional.errors", r.errors, { count: kit.number(r.errors) }) }) : null,
      // Create Regional English is hidden until writes are allowed, so the card offers Allow Changes itself.
      // Also for a note whose own fix waits for it: its "Press Allow Changes below" needs the button in this card.
      (waiting || varietyNotes.allowFirst) && state.approval === "needed" ? cardAllow() : null,
      changes.length ? kit.fold({
        id: "translate.regional.changes", title: t("translate.regional.preview"), count: changes.length,
        class: "translate-details", children: el("ul", { class: "translate-preview-list" }, changes)
      }).node : null,
      varietyNotes.node,
      varietyRefusal(),
      view.regionalButton || adapt ? el("div", { class: "kit-actions" }, [view.regionalButton, adapt]) : null,
      // Folders of regional English no file set reads, each with its own Set Up This Folder (also when the language
      // is already in the settings through another folder).
      looseBlocks.length ? el("div", { class: "kit-stack" }, looseBlocks.concat([el("p", { class: "kit-muted", text: t("translate.regional.found_loose_fix") })])) : null,
      // The outcome of Add Found Regional English: its languages are listed now, so this branch must say they were added.
      foundNoteNodes(r.foundNote || null),
      // Undo of the last rules run (Create, Remake, Replace With Rules), or how the Undo ended (shared kit.undoLine).
      kit.undoLine(state.regionalUndo || null, ctx),
      // Progress and failure of Create Regional English and of its Undo appear here, under its button.
      kit.runSlot("regional")
      // With nothing to translate, a waiting regional update is the next step, so it opens, unless Translate writes it.
      // The pill counts the changes the rules would write (0 included), not only while attention is raised.
    ], waiting && state.total === 0 && !regionalOnly(), changes.length, kit.tp("translate.count.changes", changes.length)));
  }

  /**
   * Why a note's Translate {language} asked nothing, with its fix in the regional card. Fix: with the engine
   * not ready the click only narrowed the next run and redrew the tab, so the button looked dead.
   */
  function varietyRefusal() {
    const f = state.varietyRefusal;
    if (!f) { return null; }
    // No checklist line means the language simply has nothing waiting: a plain fact with no button.
    if (!f.item) { return el("p", { class: "kit-muted", role: "status", text: t("translate.variety.refused.nothing", { language: f.name }) }); }
    const checking = f.item.level === "checking";
    const button = f.fix ? kit.fixButton(f.fix, ctx)
      : checking ? null
        : f.item.id === "unreadable" ? checkMemoryAgain()
          : kit.button({ label: t("translate.engine.open"), kind: "secondary", busyOnClick: false, onClick: openEngines });
    return el("div", { class: "translate-variety-refused", role: "status" }, [
      el("p", { text: t("translate.variety.refused.engine", { language: f.name }) }),
      el("p", { class: "kit-muted", text: t("translate.engine.item." + f.item.id, { model: f.item.model || "" }) }),
      button ? el("div", { class: "kit-actions" }, button) : null]);
  }

  /**
   * WS27: the notes of the regional versions of other languages, per language then per version. Each
   * warning carries its fix button, or the sentence that says where to allow changes (UI guide 7.11);
   * neutral notes are gray with no icon. Returns {node, attention, adapt}; adapt: a note offers Adapt.
   */
  function varietyBlocks() {
    const v = state.varieties;
    if (!v || !v.languages.length) { return { node: null, attention: false, adapt: false, allowFirst: false }; }
    let attention = false;
    // Whether any note waits for Allow Changes, so the card draws that button.
    let allowFirst = false;
    // Whether any note draws its own Adapt with the Model, so the card does not draw it again.
    let offersAdapt = false;
    const fixLabel = function (f, lang) {
      return t("translate.variety.fix." + f.fix, { language: lang.name, name: f.name || "" });
    };
    const noteNode = function (n, lang, tag) {
      if (n.level === "attention") { attention = true; }
      if (n.allowFirst) { allowFirst = true; }
      const text = t("translate.variety.note." + n.id, { count: kit.number(n.count), language: lang.name, base: lang.baseName });
      const buttons = n.fixes.map(function (f) {
        if (f.fix === "adapt") { offersAdapt = true; }
        // Remake and Replace With Rules carry a one-click token (plan 9.8: they run on the click, with Undo).
        return kit.button({
          label: fixLabel(f, lang), kind: "secondary", busyOnClick: !f.token,
          onClick: f.token ? function (event) { kit.tokenClick(event, f.token, ctx.confirm); }
            : function () { ctx.op("varietyFix", { fix: f.fix, locale: lang.locale, tag: f.tag || (tag ? tag.tag : "") }); }
        });
      });
      return el("li", { class: n.level === "neutral" ? "kit-muted translate-variety-note" : "translate-variety-note" }, [
        n.level === "attention" ? kit.icon("warning", { tone: "attention" }) : null,
        el("span", { text: text }),
        // Its fix needs Allow Changes, which this card draws under the notes.
        n.allowFirst ? el("span", { class: "kit-muted", text: t("translate.write_first") }) : null,
        buttons.length ? el("span", { class: "kit-actions" }, buttons) : null]);
    };
    const blocks = v.languages.map(function (lang) {
      const items = lang.notes.map(function (n) { return noteNode(n, lang, null); });
      lang.tags.forEach(function (tag) {
        tag.notes.forEach(function (n) {
          // A version's own note names the version first, so two versions' notes are told apart.
          const node = noteNode(n, lang, tag);
          node.insertBefore(el("span", { class: "translate-preview-lang" }, [kit.flag(tag.tag, { name: tag.name }), el("span", { text: tag.name })]), node.firstChild);
          items.push(node);
        });
      });
      if (!items.length) { return null; }
      return el("div", { class: "translate-variety", role: "group", "aria-label": lang.name }, [
        el("p", { class: "set-label" }, [kit.flag(lang.locale, { name: lang.name }), el("span", {
          text: lang.baseName
            ? t("translate.variety.language", { language: lang.name, base: lang.baseName }) : lang.name
        })]),
        el("ul", { class: "translate-checks" }, items)]);
    }).filter(Boolean);
    return {
      node: blocks.length ? el("div", { class: "translate-varieties" }, blocks) : null, attention: attention, adapt: offersAdapt,
      allowFirst: allowFirst
    };
  }

  /** One side of a preview row: the words, the changed ones struck (base) or underlined (variety), never by color alone. */
  function diffSide(diff, side) {
    return el("span", { class: "translate-diff" }, diff.filter(function (d) {
      return d.change === "same" || (side === "base" ? d.change === "removed" : d.change === "added");
    }).map(function (d) {
      if (d.change === "same") { return el("span", { text: d.text }); }
      return side === "base" ? el("del", { "aria-label": t("translate.diff.removed", { text: d.text }), text: d.text })
        : el("ins", { "aria-label": t("translate.diff.added", { text: d.text }), text: d.text });
    }));
  }

  /** Who made the text now in the file, in words. */
  function madeBy(tier) {
    const known = { rule: "rule", adapted: "adapted", manual: "manual", unknown: "unknown" };
    return t("translate.diff.made." + (known[tier] || "engine"));
  }

  /**
   * WS27 Design 8a: the Regional differences card. It fills itself (the tab's check reads it), writes
   * nothing, and has only the version picks and Show more as controls.
   */
  function drawDifferences() {
    view.differences.replaceChildren();
    const p = state.varieties && state.varieties.preview;
    if (!p) { return; }
    const title = t("translate.diff.title");
    if (p.status === "checking") {
      view.differences.appendChild(card("differences", title, "checking", undefined, [kit.skeleton("list", 3)], false, t("translate.fact.checking")));
      return;
    }
    if (p.status === "failed") {
      // The failed part keeps its own line, path and Open Log; the other parts still show.
      view.differences.appendChild(card("differences", title, "problem", undefined, [
        el("p", { text: t("translate.diff.failed") }), el("p", { class: "kit-muted", text: t("translate.failed.part_fix") }), logPath(p.log),
        el("div", { class: "kit-actions" }, [countAgain(), p.logRef ? kit.button({
          copyPath: true, label: t("kit.run.open_log"), icon: "go-to-file",
          busyOnClick: false, onClick: function () { ctx.openRef(p.logRef); }
        }) : null])], false, t("translate.fact.failed")));
      return;
    }
    const picked = p.tags.filter(function (x) { return x.tag === p.picked; })[0] || p.tags[0];
    const total = p.tags.reduce(function (sum, x) { return sum + x.total; }, 0);
    const picks = p.tags.length > 1 ? kit.chips({
      label: t("translate.diff.pick"), items: p.tags.map(function (x) {
        return { id: x.tag, label: x.name + " (" + x.tag + ")", count: x.total };
      }), selected: picked ? picked.tag : null, onSelect: function (id) { ctx.op("varietyPick", { tag: id }); }
    }).node : null;
    const body = [el("p", { class: "kit-muted", text: t("translate.diff.about") }), picks];
    if (!total && !p.tags.some(function (x) { return x.copies; })) {
      body.push(el("p", {}, [kit.icon("pass", { tone: "ok" }), el("span", { text: t("translate.diff.none") })]));
    } else if (picked) {
      if (picked.adaptNotPreviewed) { body.push(el("p", { class: "kit-muted", text: t("translate.diff.adapt_not_previewed") })); }
      // Plural forms: one text never reads "1 texts".
      if (picked.copies) { body.push(el("p", { class: "kit-muted", text: kit.tp("translate.diff.copies", picked.copies, { count: kit.number(picked.copies) }) })); }
      body.push(el("p", { class: "kit-muted", text: kit.tp("translate.diff.count", picked.total, { count: kit.number(picked.total) }) }));
      const head = el("div", { class: "translate-diff-head", "aria-hidden": "true" }, [
        el("span", { text: t("translate.diff.base_column", { name: picked.baseName || t("translate.diff.engine") }) }),
        el("span", { text: picked.name })]);
      const rows = picked.rows.map(function (r) {
        const english = el("p", { class: "kit-muted translate-diff-english" }, [el("span", { text: r.english || "" }), el("code", { text: r.key })]);
        let right;
        if (r.action === "remove") {
          right = el("span", { class: "kit-muted", text: t("translate.diff.uses_base") });
        } else if (r.action === "refused") {
          // Neutral: the text now in the file keeps shipping; only a rule change could alter it.
          right = el("span", { class: "kit-muted", text: t("translate.diff.refused", { reason: r.refusal || "" }) });
        } else {
          right = r.diff ? diffSide(r.diff, "variety") : el("span", { text: r.result || "" });
        }
        const left = r.diff ? diffSide(r.diff, "base") : el("span", { text: r.base || "" });
        return el("li", { class: "translate-diff-row" }, [english,
          el("div", { class: "translate-diff-cols" }, [el("div", {}, left), el("div", {}, right)]),
          r.current !== null && r.current !== undefined ? el("p", { class: "kit-muted", text: t("translate.diff.now", { text: r.current, who: madeBy(r.madeBy) }) }) : null]);
      });
      body.push(head, el("ul", { class: "translate-diff-list" }, rows));
      if (picked.more) {
        body.push(kit.button({
          label: p.loading ? t("translate.diff.loading") : t("translate.diff.more"), kind: "link", busyOnClick: true, disabled: p.loading,
          onClick: function () { ctx.op("varietyMore", { tag: picked.tag }); }
        }));
      }
    }
    body.push(kit.runSlot("differences"));
    // Neutral: the card shows what a run would write; the write and its warning are on the card above.
    view.differences.appendChild(card("differences", title, total ? "neutral" : "ok",
      total ? t("translate.diff.word_preview") : undefined, body, false, total, kit.tp("translate.count.differences", total)));
  }

  /**
   * The text list's English file is expected and missing: what failed, which file, both ways to fix it, and the
   * button for the one the screen can do (choosing another English file; restoring is done in version control).
   */
  function missingEnglish(error) {
    const canPick = Boolean(state.manifestPlace && state.manifestPlace.canPick);
    return [el("p", { text: t("translate.list.failed") }),
    el("p", {}, [el("span", { text: t("translate.list.missing") + " " }), el("code", { class: "kit-path", text: error.missing })]),
    el("p", { class: "kit-muted", text: t(canPick ? "translate.list.missing_fix" : "translate.list.missing_restore") }),
    logPath(error.log),
    el("div", { class: "kit-actions" }, [
      canPick ? kit.button({
        label: t("translate.list.choose_english"), kind: "secondary",
        onClick: function () { ctx.op("manifestTemplate"); }
      }) : null,
      countAgain(),
      error.logRef ? kit.button({
        copyPath: true, label: t("kit.run.open_log"), icon: "go-to-file",
        busyOnClick: false, onClick: function () { ctx.openRef(error.logRef); }
      }) : null])];
  }

  /** The Flutter text list: up to date, or what differs and Update. */
  function drawList() {
    view.textList.replaceChildren();
    view.listButton = null;
    view.listOffNow = false;
    const m = state.manifest;
    if (!m) {
      // A project that is not Flutter has neither a list nor an error: nothing shows.
      if (state.manifestError) {
        view.textList.appendChild(card("list", t("translate.list.title"), "problem", undefined,
          state.manifestError.missing ? missingEnglish(state.manifestError)
            : partFailure(t("translate.list.failed"), state.manifestError), false, t("translate.fact.failed")));
      }
      return;
    }
    // A folder or file chosen by hand is not what the check read, so the list can be written then too.
    const place = state.manifestPlace || { folder: null, template: null, canPick: false };
    const chosen = Boolean(place.folder || place.template);
    // Plan 6b: the update is reversible, so it runs on its click (a one-click token) with no confirm bar; the
    // backup it keeps is undone from the Undo line below. Without a token (an older host) the op still runs
    // and the extension says to click again.
    const update = state.manifestUpdate || null;
    if ((m.stale || chosen) && !writeBlocked()) {
      // The safe fix that clears the card's warning (UI plan 4.4b): it writes only the list
      // file, keeps a backup and offers Undo.
      // Kept for frame updates, so a run bar change never re-enables a click still being acted on.
      view.listOffNow = Boolean(update && update.busy);
      // Fix (UX redesign 5.2): gray, not the blue "action" kind; the tab keeps one blue button.
      view.listButton = kit.button({
        label: t("translate.list.button"), kind: "secondary", disabled: view.listOffNow,
        onClick: update ? function (event) { kit.tokenClick(event, update.token, ctx.confirm); } : function () { ctx.op("manifest"); }
      });
    }
    // Fix (UI plan 4.4c, item 21): the rows said "Found automatically" where the path belongs, behind a closed
    // "Choose the files by hand" fold. Each row now shows the path (chosen, else found) with "(found
    // automatically)" as its muted note, and Change… beside it (VS Code's own picker, the store Setup >
    // Languages shares). A path the tool could not name shows the note alone.
    const found = place.found || { folder: null, template: null };
    const placeRow = function (label, value, auto, op, change) {
      const shown = value || auto;
      return el("p", { class: "set-row translate-place" }, [el("span", { text: label }),
      shown ? el("code", { class: "kit-path", text: shown }) : null,
      !value ? el("span", { class: "kit-muted", text: t(shown ? "translate.list.place.found" : "translate.list.place.auto") }) : null,
      place.canPick ? kit.button({ label: t(change), kind: "secondary", onClick: function () { ctx.op(op); } }) : null]);
    };
    const choose = el("div", { class: "translate-places" }, [
      placeRow(t("translate.list.place.folder"), place.folder, found.folder, "manifestFolder", "translate.list.place.change_folder"),
      placeRow(t("translate.list.place.template"), place.template, found.template, "manifestTemplate", "translate.list.place.change_file"),
      chosen ? el("div", { class: "kit-actions" }, kit.button({
        label: t("translate.list.place.reset"), kind: "secondary",
        onClick: function () { ctx.op("manifestReset"); }
      })) : null]);
    // The list is the next step only when nothing waits to be translated or written to regional files.
    const regionalWaits = Boolean(state.regional && (state.regional.writes > 0 || state.regional.create.length));
    // Out of date is attention only while Update can clear it; read-only has no fix, so it is neutral.
    const listLevel = !m.stale ? "ok" : state.approval === "read_only" ? "neutral" : "attention";
    // The card's word is the list's own state, also for a read-only project's neutral mark.
    view.textList.appendChild(card("list", t("translate.list.title"), listLevel,
      t(m.stale ? "translate.list.stale" : "translate.list.current"), [
      // Fix: nothing on the card said what the "Flutter text list" is or who reads it.
      el("p", { class: "kit-muted", text: t("translate.list.about") }),
      m.stale ? el("ul", { class: "translate-checks" }, m.differences.map(function (d) {
        return el("li", { text: t("translate.list.diff." + d.id, { language: d.name }) });
      })) : null,
      // Update is hidden until writes are allowed, so the card offers Allow Changes itself.
      m.stale && state.approval === "needed" ? cardAllow() : null,
      choose,
      view.listButton ? el("div", { class: "kit-actions" }, view.listButton) : null,
      // Undo of the last update, or how the Undo ended, in this same card (shared kit.undoLine).
      kit.undoLine(state.listUndo || null, ctx),
      // Progress and failure of Update Flutter Text List and of its Undo appear here, under its button.
      kit.runSlot("list")
    ], m.stale && state.total === 0 && !regionalWaits, m.differences.length, kit.tp("translate.count.differences", m.differences.length)));
  }

  // ------------------------------------------------------------ texts waiting to be saved

  /** One of the holding card's two buttons: its click sends the one-click token; it waits while any run goes. */
  function holdingButton(spec, key) {
    const off = Boolean(spec.busy);
    const button = kit.button({
      label: t(key), kind: "secondary", disabled: off,
      onClick: function (event) { kit.tokenClick(event, spec.token, ctx.confirm); }
    });
    // Kept for frame updates, so a run bar change never re-enables a click still being acted on.
    view.holdingButtons.push({ node: button, off: off });
    return el("div", { class: "kit-actions" }, button);
  }

  /** What unblocks Save Them Now when changes are not allowed: the button here, or where it already stands. */
  function holdingBlocked() {
    // A project that is never written has no fix, so this is a plain fact.
    if (state.approval === "read_only") { return el("p", { class: "kit-muted", text: t("translate.holding.read_only") }); }
    // While the numbered steps hold Allow Changes there is never a second button for it.
    return approvalInSteps() ? el("p", { text: t("translate.holding.allow_in_steps") }) : cardAllow();
  }

  /**
   * Texts a stopped run translated but did not save, or the file that holds them being unreadable. Each warning has
   * its fix in this card, and the click's progress, result and Undo open here too.
   */
  function drawHolding() {
    view.holding.replaceChildren();
    view.holdingButtons = [];
    const h = state.holding || null;
    const error = state.holdingError || null;
    if (!h && !error) { return; }
    const parts = [];
    // The check itself failed: what failed, why, the log and the way to look again.
    if (error) { parts.push.apply(parts, partFailure(t("translate.holding.failed"), error)); }
    // A headline with its one status mark; a read-only project's waiting texts are neutral (nothing can clear it).
    const title = function (level, text) {
      return el("h3", { class: "translate-title" }, [level ? kit.status({ level: level }).node : null, el("span", { text: text })]);
    };
    if (h && h.damaged) {
      parts.push(title("problem", t("translate.holding.damaged")),
        // The tool's sentence says why; the file is its own line so it can be opened.
        el("p", { text: h.damaged.reason }),
        el("p", { class: "kit-log" }, el("code", { class: "kit-path", text: h.damaged.file })),
        el("p", { class: "kit-muted", text: t("translate.holding.damaged_fix") }),
        h.damaged.aside ? holdingButton(h.damaged.aside, "translate.holding.aside") : null);
    } else if (h && h.unsaved) {
      parts.push(title(state.approval === "read_only" ? null : "attention", kit.tp("translate.holding.unsaved", h.unsaved)),
        h.write ? el("p", { class: "kit-muted", text: t("translate.holding.save_hint") }) : null,
        h.write ? holdingButton(h.write, "translate.holding.save") : writeBlocked() ? holdingBlocked() : null);
    }
    if (h && h.line) {
      parts.push(el("p", { class: "kit-undo-text", role: "status" }, [
        // The neutral line takes the untoned info icon: it is a fact, not a success or a failure.
        h.line.tone === "neutral" ? kit.icon("info") : kit.icon(h.line.tone === "ok" ? "pass" : "error", { tone: h.line.tone }),
        el("span", { text: h.line.text })]));
      const logRef = h.line.logRef;
      if (logRef) {
        parts.push(el("div", { class: "kit-actions" }, kit.button({
          copyPath: true, label: t("kit.run.open_log"), kind: "secondary",
          icon: "go-to-file", busyOnClick: false, onClick: function () { ctx.openRef(logRef); }
        })));
      }
    }
    parts.push(kit.undoLine((h && h.undo) || null, ctx), kit.runSlot("holding"));
    const section = el("section", { class: "kit-card translate-card" });
    kit.append(section, parts);
    view.holding.appendChild(section);
  }

  // ------------------------------------------------------------ project choices (settings UI plan 4.5)

  /**
   * The project choices' builders, for one ctx and state. A factory (UI plan item 6a) so Setup > Languages
   * draws the same rows with its own ctx and state: the inner names shadow this file's ctx and state, so
   * each builder reads the page it is drawn on. Returns the content builder and the open-question test.
   */
  function makeChoices(ctx, state) {
    /**
     * A setting's name with its Explain toggle (kit.explain), which opens the catalog's explanation inline
     * under it (settings UI plan 4.7 item 2).
     */
    function settingName(s) {
      const aboutId = "translate-about-" + s.id.replace(/[^A-Za-z0-9_-]/g, "_");
      const label = el("span", { class: "set-setting-label", text: s.label });
      const parts = kit.explain({ id: aboutId, text: s.about, about: label });
      return { head: el("span", { class: "set-setting-name" }, [label, parts.button]), about: parts.about };
    }

    /** A save's outcome in its row: saving, saved, or the tool's refusal with Open Log. */
    function settingOutcome(o) {
      // One shared borderless note (kit.saveNote): icon plus words, no box, fades when it is a plain success.
      return kit.saveNote(o, {
        saving: t("translate.settings.saving"), openLog: t("kit.run.open_log"),
        onOpenLog: function (ref) { ctx.openRef(ref); }
      });
    }

    /**
     * One setting row: name and Explain toggle with the control in the head, then the explanation, the body (picks),
     * the reason a row is off, an inline question that belongs to it, and its outcome.
     */
    function choiceRow(s, control, body, extra) {
      const name = settingName(s);
      return el("div", { class: "set-setting translate-setting", dataset: { row: s.id } }, [
        // The save note stands beside the control (small, borderless), not in a line of its own below.
        el("div", { class: "set-setting-head" }, [name.head, el("span", { class: "set-setting-control" },
          [el("span", { class: "set-row-status", role: "status" }, settingOutcome(s.outcome)), control || null])]),
        name.about, body || null,
        // A row the tool will not save yet says why, in plain words (changes are not allowed yet).
        s.off ? el("p", { class: "set-off" }, [kit.icon("circle-slash"), el("span", { text: t("translate.settings.reason." + s.off) }),
        // Fix (UI guide 7.11): "not_allowed" was an instruction pointing at a switch elsewhere, with no button.
        // The row now holds Allow Changes itself; the click is the same one-click act as the Changes switch
        // (allowing is reversible there, so no confirm card).
        s.off === "not_allowed" ? kit.allowButton({
          state: state.approval, primary: false, disabled: Boolean(state.busy),
          switch: state.approvalSwitch || null, onSwitch: function (token) { ctx.confirm(token); },
          onAllow: function () { ctx.op("approveProject"); }
        }) : null]) : null,
        extra || null]);
    }

    /**
     * An on/off setting as a switch that saves on one click (settings UI plan 4.7 item 4). A switch that
     * widens what the tool may do (`confirm`) only asks first, so it does not flip until the answer.
     */
    function settingSwitch(s, confirm) {
      const node = el("button", { type: "button", class: "set-switch", role: "switch", "aria-checked": String(Boolean(s.on)), "aria-label": s.label },
        el("span", { class: "set-switch-track", "aria-hidden": "true" }, el("span", { class: "set-switch-thumb" })));
      // Off for a row the tool will not save, and while its own save runs (a second click would race it).
      node.disabled = Boolean(s.off) || Boolean(s.outcome && s.outcome.phase === "saving");
      kit.listen(node, "click", "translate settingSwitch: node click", function () {
        const next = !s.on;
        if (!(confirm && next)) {
          node.setAttribute("aria-checked", String(next));
          node.disabled = true;
          // Fix: a refusal (or a change that did nothing) sent a state with this row unchanged, so no redraw undid the
          // flip and the switch stayed flipped and disabled. The revert runs on the next state for a switch still on the
          // page, so a refused switch is clickable again at the value the tool holds.
          kit.optimistic(node, function () {
            node.setAttribute("aria-checked", String(Boolean(s.on)));
            node.disabled = Boolean(s.off);
          });
        }
        ctx.op("projectSetting", { id: s.id, on: next });
      });
      return node;
    }

    /** A labeled pick; choices are [value, words]. */
    function settingPick(id, locale, name, choices, value, disabled, valueKey) {
      const select = el("select", {
        class: "set-select", dataset: { focus: "translate-" + id + "-" + locale },
        "aria-label": t("translate.settings.pick_for", { language: name })
      }, choices.map(function (c) {
        return el("option", { value: c[0], text: c[1] });
      }));
      select.value = value;
      select.disabled = Boolean(disabled);
      kit.listen(select, "change", "translate settingPick: select change", function () {
        const args = { id: id, locale: locale };
        args[valueKey || "value"] = select.value;
        // Fix: a refused pick left the list showing the refused value; the revert puts back the value the tool holds.
        kit.optimistic(select, function () { select.value = value; select.disabled = Boolean(disabled); });
        ctx.op("projectSetting", args);
      });
      return el("label", { class: "set-field" }, [el("span", { class: "set-label" }, [kit.flag(locale, { name: name }), el("span", { text: name })]), select]);
    }

    /**
     * The project-wide tone (UI plan 9.4): one list beside the row's name, saved at once; the per-language
     * picks under it are the exceptions. While a save runs the list waits, like the per-language ones.
     */
    function toneAll(s, tones) {
      const select = el("select", {
        class: "set-select", dataset: { focus: "translate-" + s.id + "-all" },
        "aria-label": t("translate.settings.tone.all")
      }, tones.map(function (c) { return el("option", { value: c[0], text: c[1] }); }));
      select.value = s.all || "";
      select.disabled = Boolean(s.outcome && s.outcome.phase === "saving");
      kit.listen(select, "change", "translate toneAll: select change", function () {
        // Fix: a refused pick must not leave the list on the refused value (see settingPick).
        kit.optimistic(select, function () { select.value = s.all || ""; });
        ctx.op("projectSetting", { id: s.id, scope: "all", value: select.value });
      });
      return el("label", { class: "set-field" }, [el("span", { class: "set-label", text: t("translate.settings.tone.all") }), select]);
    }

    /**
     * One language's tone (D8): a list of Formal, Informal (the language's default marked), Custom and the
     * choice of none of its own, named for what it then takes ("Same as Spanish", "Same as project", "Not
     * set"). Custom opens a text box with the tone in force, saved by its own button, so hand-written tones
     * are shown and edited as written, never replaced by a pick. A tone the language does not set itself
     * (inherited, project-wide or a rule shared with other languages) is quoted under the list.
     */
    function tonePick(s, i) {
      const saving = Boolean(s.outcome && s.outcome.phase === "saving");
      // The default mark tells the person what Fill Missing Tones would pick for this language.
      const named = function (v) {
        const words = t("translate.settings.tone." + v);
        return i.defaultTone === v ? t("translate.settings.tone.default", { tone: words }) : words;
      };
      const unsetWords = i.unset === "base" && i.unsetName ? t("translate.settings.tone.same_as", { language: i.unsetName })
        : i.unset === "project" ? t("translate.settings.tone.same") : t("translate.settings.not_set");
      const choices = [["formal", named("formal")], ["informal", named("informal")]];
      // Custom only when the tool takes the project's own words (it says its limit).
      if (s.maxTone > 0) { choices.push(["custom", t("translate.settings.tone.custom")]); }
      // A shared hand-written rule stays in force without a pick of its own, so "none" would change nothing.
      if (!(i.hand && !i.own)) { choices.push(["", unsetWords]); }
      const select = el("select", {
        class: "set-select", dataset: { focus: "translate-" + s.id + "-" + i.locale },
        "aria-label": t("translate.settings.pick_for", { language: i.name })
      }, choices.map(function (c) {
        return el("option", { value: c[0], text: c[1] });
      }));
      select.value = i.value;
      select.disabled = saving;
      const box = el("input", {
        type: "text", class: "set-input translate-tone-text", maxlength: String(s.maxTone || 0),
        dataset: { focus: "translate-tone-text-" + i.locale }, "aria-label": t("translate.settings.tone.custom_for", { language: i.name })
      });
      box.value = i.value === "custom" ? (i.own || i.text || "") : "";
      box.disabled = saving;
      const save = kit.button({
        label: t("translate.settings.tone.save"), kind: "secondary", busyOnClick: false, onClick: function () {
          ctx.op("projectSetting", { id: s.id, locale: i.locale, value: "custom", text: box.value });
        }
      });
      const custom = el("div", { class: "set-row translate-tone-custom", hidden: i.value !== "custom" }, [box, save]);
      // Enter saves, as the button does.
      kit.listen(box, "keydown", "translate tonePick: box keydown", function (e) { if (e.key === "Enter") { save.click(); } });
      kit.listen(select, "change", "translate tonePick: select change", function () {
        // Custom saves nothing yet: it opens the text box, whose own button saves the words.
        if (select.value === "custom") {
          custom.hidden = false;
          box.focus();
          return;
        }
        // Fix: a refused pick must not leave the list on the refused value (see settingPick).
        kit.optimistic(select, function () { select.value = i.value; custom.hidden = i.value !== "custom"; });
        ctx.op("projectSetting", { id: s.id, locale: i.locale, value: select.value });
      });
      // The tone in force when the language does not set it itself, quoted so its words are never hidden.
      const quoted = i.value !== "custom" && i.text && (i.source === "base" || i.source === "project" || i.hand)
        ? el("p", { class: "kit-muted translate-tone-note", text: t("translate.settings.tone.uses", { tone: i.text }) }) : null;
      // Rules for only some texts are kept as written; the note says they exist so nothing is hidden.
      const some = i.someTexts > 0 ? el("p", { class: "kit-muted translate-tone-note", text: kit.tp("translate.settings.tone.some_texts", i.someTexts) }) : null;
      return el("div", { class: "translate-tone" }, [
        el("label", { class: "set-field" }, [el("span", { class: "set-label" }, [kit.flag(i.locale, { name: i.name }), el("span", { text: i.name })]), select]),
        custom, quoted, some]);
    }

    /**
     * The languages with no tone (D8): neutral info, since the model then picks its own register, with its fix
     * in the same row (UI guide 7.11): Fill Missing Tones gives each its default in one change.
     */
    function toneMissing(s) {
      if (!s.missing) { return null; }
      return el("div", { class: "set-row translate-tone-missing" }, [
        el("span", { class: "kit-muted", text: kit.tp("translate.settings.tone.missing", s.missing) }),
        kit.button({
          label: kit.tp("translate.settings.tone.fill", s.missing), kind: "secondary", icon: "wand",
          disabled: Boolean(s.outcome && s.outcome.phase === "saving"),
          onClick: function () { ctx.op("projectSetting", { id: s.id, act: "fill" }); }
        })]);
    }

    /** Two to four buttons, one pressed (the plan's "segments"); a click on another saves it. */
    function segments(s, items) {
      return el("div", { class: "translate-segments", role: "group", "aria-label": s.label }, items.map(function (item) {
        const pressed = item[0] === s.value;
        const button = el("button", {
          type: "button", class: "pick translate-segment" + (pressed ? " is-on" : ""), "aria-pressed": String(pressed),
          text: item[1]
        });
        button.disabled = Boolean(s.off) || Boolean(s.outcome && s.outcome.phase === "saving");
        kit.listen(button, "click", "translate segments: button click", function () {
          // The pressed one is already in use: nothing to save, and nothing is sent.
          if (pressed) { return; }
          button.disabled = true;
          // Fix: the button disabled itself with no way back when the tool refused; the revert re-enables it.
          kit.optimistic(button, function () { button.disabled = Boolean(s.off); });
          ctx.op("projectSetting", { id: s.id, value: item[0] });
        });
        return button;
      }));
    }

    /**
     * D13 and D14 as one row: two text boxes and one Save App Details button that sends both. While no description
     * is saved, the box starts with the tool's suggestion from the project's files and a muted line says it is
     * not saved yet; with neither a description nor a suggestion, the line says what an empty one means and how
     * to set it (neutral info with its fix, UI guide 7.11: not a warning).
     */
    function appRow(s) {
      const saved = JSON.stringify([s.description, s.audience]);
      // The stored pair changed since the draft began: what was typed is in (or replaced by) the stored text.
      if (appDraft.saved !== saved) {
        appDraft.saved = saved;
        appDraft.description = null;
        appDraft.audience = null;
      }
      const saving = Boolean(s.outcome && s.outcome.phase === "saving");
      const box = function (key, value, max, label, rows) {
        const node = el("textarea", {
          class: "set-input translate-app-box", rows: String(rows), maxlength: String(max),
          dataset: { focus: "translate-" + s.id + "-" + key }, "aria-label": label, spellcheck: "true"
        });
        node.value = appDraft[key] !== null ? appDraft[key] : value;
        node.disabled = saving;
        kit.listen(node, "input", "translate appRow: node input", function () { appDraft[key] = node.value; });
        return node;
      };
      const description = box("description", s.description || (s.suggestion ? s.suggestion.text : ""), s.maxDescription, s.label, 3);
      const audience = box("audience", s.audience, s.maxAudience, s.audienceText.label, 1);
      const save = kit.button({
        label: t("translate.settings.app.save"), kind: "secondary", busyOnClick: true, disabled: saving,
        onClick: function () { ctx.op("projectSetting", { id: s.id, description: description.value, audience: audience.value }); }
      });
      // The suggestion is named with its file, so a person knows it was read from the project and is not saved yet.
      const note = s.suggestion ? t("translate.settings.app.suggested", { file: s.suggestion.source })
        : !s.description ? t("translate.settings.app.empty") : null;
      const audienceName = settingName(s.audienceText);
      return choiceRow(s, null, el("div", { class: "set-body translate-app" }, [
        // The row's own name and Explain toggle are in its head already; the box carries the name only for screen readers.
        el("div", { class: "set-field translate-app-field" }, [description]),
        note ? el("p", { class: "kit-muted", text: note }) : null,
        el("div", { class: "set-field translate-app-field" }, [audienceName.head, audienceName.about, audience]),
        el("div", { class: "set-row" }, [save])]));
    }

    /** The inline question of the online services switch, drawn in its own row (no modal). */
    function settingConfirm(s) {
      const c = state.confirm;
      return c && s && state.settings && state.settings.confirmId === c.id ? ctx.confirmBar({ id: c.id, text: c.text, label: c.action }) : null;
    }

    /** True while the open question belongs to the project choices (it is drawn there, not on top). */
    function settingAsks() {
      return Boolean(state.confirm && state.settings && state.settings.confirmId === state.confirm.id);
    }

    /** The project choices' content, from state.settings. */
    function settingsContent(s) {
      const tones = [["formal", t("translate.settings.tone.formal")], ["informal", t("translate.settings.tone.informal")],
      ["", t("translate.settings.not_set")]];
      const reuse = [["exact", t("translate.settings.reuse.exact")], ["off", t("translate.settings.reuse.off")]];
      const perLanguage = [["same", t("translate.settings.reuse.same")]].concat(reuse);
      return [
        el("p", { class: "kit-muted", text: s.about }),
        // Each language's tone in force with its pick; the missing-tone note and its fix sit in the same row.
        s.tone ? choiceRow(s.tone, toneAll(s.tone, tones), el("div", { class: "translate-setting-picks" }, s.tone.items.map(function (i) {
          return tonePick(s.tone, i);
        })), toneMissing(s.tone)) : null,
        // What the app is and who uses it: sent with every translation request, so it sits beside the tone.
        s.app ? appRow(s.app) : null,
        // Nearby texts as examples (C12): a plain switch that saves on its click; it widens nothing, so it never asks.
        s.nearby ? choiceRow(s.nearby, settingSwitch(s.nearby, false), null) : null,
        // Format translation files after a run (C13): the check always runs, this switch only decides the rewriting. Every
        // rewritten file keeps a backup with Undo, so the click saves at once and never asks.
        s.format ? choiceRow(s.format, settingSwitch(s.format, false), null) : null,
        // Owner ruling: the switch's click is the go-ahead, so it flips at once (confirm false). What turning it on
        // allows was the question's sentence; it stays visible in the row. A re-asked question still draws below it.
        s.cloud ? choiceRow(s.cloud, settingSwitch(s.cloud, false), null, el("div", {}, [
          s.cloud.widens ? el("p", { class: "kit-muted", text: s.cloud.widens }) : null, settingConfirm(s.cloud)])) : null,
        s.reuse ? choiceRow(s.reuse, null, segments(s.reuse, reuse)) : null,
        // The per-language choice is background to the one above, so it sits in a closed disclosure.
        s.reuseLocales ? kit.fold({
          id: "translate.settings.reuse_locales", title: s.reuseLocales.label, class: "translate-details",
          count: s.reuseLocales.items.length, countLabel: kit.tp("translate.count.languages", s.reuseLocales.items.length),
          children: choiceRow(s.reuseLocales, null, el("div", { class: "translate-setting-picks" }, s.reuseLocales.items.map(function (i) {
            return settingPick(s.reuseLocales.id, i.locale, i.name, perLanguage, i.value,
              s.reuseLocales.off || (s.reuseLocales.outcome && s.reuseLocales.outcome.phase === "saving"));
          })))
        }).node : null,
        s.active ? choiceRow(s.active, settingSwitch(s.active, false), null) : null
      ];
    }

    return { content: settingsContent, asks: settingAsks };
  }

  /**
   * Make node the tab's primary button or not. safe: keep the node's own look when it is not the primary (no gray
   * class added); since UX redesign 5.2 (one blue button per tab) every caller passes false, so a button that is
   * not the primary takes the gray secondary look.
   */
  function setPrimary(node, on, safe) {
    if (!node) { return; }
    node.classList.toggle("btn-primary", on);
    node.classList.toggle("btn-secondary", !on && !safe);
  }

  /**
   * Exactly one primary (an open question does not change it): 
   * then the first unmet step's fix (W3: Start Ollama, Use or Download a model, Allow Changes), then Translate,
   * then Translate All Languages (a handed-over language is done), then Finish (nothing left to translate),
   * then the two file updates. A button that is off is never the primary.
   */
  function pickPrimary() {
    // W3: the first unmet step's fix replaces the engine fold's buttons and the headline's Allow Changes. A fix
    // that is waiting on its own click (busy) is not the primary; nothing else is either, the step is next.
    const stepFix = view.stepFix && !view.stepFix.disabled ? view.stepFix : null;
    // Fix: a disabled Translate stayed primary (a finished one-language run, an engine still being checked), and
    // it stayed primary beside Resume while a run was paused.
    // Without a count Translate is still offered (owner ruling, contacts report), so it can be the primary then too.
    const go = (state.total > 0 || !counted() || regionalOnly()) && !stepsShown() && !writeBlocked() && !view.go.disabled && !paused() && !finishLeads() ? view.go : null;
    const finishAll = finishLeads() && !state.finishAll.running ? view.finishAll : null;
    // The handed-over language has nothing left while others wait: the way back to them is the next step.
    const all = state.total > 0 && !stepsShown() && !writeBlocked() && state.focus && !state.selected.texts ? view.allButton : null;
    // Fix: after a run that left nothing, no button was primary while its changes waited on Finish.
    const finish = state.total === 0 ? view.finish : null;
    const order = [stepFix, finishAll, go, all, finish, view.regionalButton, view.listButton];
    const failureButtons = Array.prototype.slice.call(view.failure.querySelectorAll("button"));
    // Owner report (contacts): a failed count made Open Log the blue button and Translate was off. The count is
    // information now, so the usual order stands (a step's fix, then Translate); the failure card's own buttons are
    // the primary only when nothing in that order can be pressed.
    let chosen = order.find(Boolean) || (state.status === "failed" ? failureButtons[0] || null : null);
    // Fix (W3 owner brief): the headline's Allow Changes was made the primary whenever writes were not allowed, so
    // a setup act outranked the screen's work. It is blue only as the first unmet step of the steps list; the
    // headline line (drawn only without steps: nothing to translate, or translation off) stays a gray button.
    // A run has only Stop. Fix: an open question no longer demotes the primary (a button never changes look because
    // another prompt is open); its click replaces the open question with its own.
    if (busy()) { chosen = null; }
    [view.approvalButton, view.finishAll, view.go, view.allButton, view.finish]
      .concat(failureButtons)
      .forEach(function (node) { setPrimary(node, node === chosen, false); });
    // Fix (UX redesign 5.2, one blue button per tab): the two file updates and the first step's fix stayed blue as
    // "safe fixes" beside the chosen primary (Translate 114 Texts plus two more blue buttons); they are gray unless
    // chosen now.
    [view.regionalButton, view.listButton, view.stepFix].forEach(function (node) { setPrimary(node, node === chosen, false); });
    // The next step is never only in a menu: with it in the More section, that section is on the page, open.
    view.more.defaultOpen(Boolean(chosen && view.more.body.contains(chosen)));
  }

  /**
   * The inline confirm bar, drawn inside the card of the button that asked (the slot named by its
   * anchor), once per question so focus stays on it. The top box is the fallback for an unanchored one.
   */
  function drawConfirm() {
    let c = state.confirm || null;
    // A new translation run drops the paused one (run service), so its question says so before the click.
    if (c && paused() && c.action === goLabel()) {
      c = Object.assign({}, c, { text: c.text + " " + t("translate.go.replaces_paused") });
    }
    view.placeConfirm(ctx, c);
  }

  /**
   * The not-available card: what is missing and the control that fixes it (UX redesign 7.2, blocked states table).
   * Fix (W10): W3 left Python and the tool files with "Open VS Code Settings" only, W9 dropped Overview's Get Python
   * from the home, and no translation files opened Setup > Languages without a picker. Each state now has its own act.
   */
  function unavailableCard() {
    const id = state.unavailable;
    const run = function (command, args) { return function () { ctx.command(command, args); }; };
    let actions;
    if (id === "no_python" || id === "old_python") {
      // Get Python is a link: a webview opens a page only from a link, and nothing runs in the extension. Check Again
      // reads the setup again (the prerequisite check also runs by itself when VS Code gets focus back).
      actions = [el("a", { class: "btn btn-primary tr-link-button", href: PYTHON_URL, title: PYTHON_URL }, [kit.icon("link-external"),
      el("span", { class: "btn-label", text: t("translate.unavailable.get_python") })]),
      kit.button({
        label: t("translate.unavailable.check_again"), icon: "refresh", busyOnClick: true,
        onClick: function () { ctx.send({ type: "refresh" }); }
      })];
    } else if (id === "no_tool") {
      // VS Code's folder picker; the extension checks the folder holds the tool before it keeps the choice.
      actions = [kit.primary(t("translate.unavailable.choose_tool"), run("saropaTranslate.chooseRepoFolder"), { icon: "folder-opened", busyOnClick: false })];
    } else if (id === "no_folder") {
      actions = [kit.primary(t("translate.unavailable.no_folder.action"), run("vscode.openFolder"), { busyOnClick: false })];
    } else if (id === "no_files") {
      // The English file is chosen on Setup > Languages, where Save to Project keeps it; the picker opens on arrival.
      actions = [kit.primary(t("translate.unavailable.choose_english"), run("saropaTranslate.openScreen", ["languages", { pick: "source" }]),
        { icon: "folder-opened", busyOnClick: false })];
    } else {
      // Only English: languages are chosen on Setup > Languages (the one language page, owner ruling); that page's
      // Translate button returns here.
      actions = [kit.primary(t("translate.unavailable.choose_languages"), run("saropaTranslate.openScreen", ["languages", { section: "languages" }]), { busyOnClick: false })];
    }
    return kit.unavailable({
      title: t("translate.unavailable." + id + ".title"), why: t("translate.unavailable." + id + ".why"),
      actions: actions
    });
  }

  /** Draw the whole state into the kept boxes. */
  function draw() {
    const whole = state.status === "not_checked" || state.status === "unavailable";
    view.whole.replaceChildren();
    view.body.hidden = whole;
    if (state.status === "not_checked") {
      view.first = kit.firstCheck("list", ctx.frame() && ctx.frame().rechecking);
      view.whole.appendChild(view.first.node);
      return;
    }
    if (state.status === "unavailable") {
      view.whole.appendChild(unavailableCard());
      return;
    }
    view.failure.replaceChildren();
    if (state.status === "failed") {
      const error = state.error || {};
      view.failure.appendChild(kit.failure(Object.assign(
        kit.causeProps(error, ctx, { line: t("translate.failed.line"), fix: t("translate.failed.fix") }), {
          log: error.log,
        onOpenLog: error.logRef ? function () { ctx.openRef(error.logRef); } : null,
        retry: { label: t("translate.failed.again"), onClick: function () { ctx.send({ type: "refresh" }); } }
      })));
      // The counts below are from the last count that worked; the header shows the failure, so their age is here.
      if (state.lastGoodAt) {
        view.failure.appendChild(el("p", { class: "kit-last-good-label" }, kit.relTime(state.lastGoodAt, "kit.state.last_good")));
      }
    }
    // The first count is still under way: a plain fact, not a warning (nothing needs doing), since Translate works
    // without it (owner ruling, contacts report).
    if (state.status === "counting") {
      view.failure.appendChild(el("p", { class: "kit-muted", role: "status", text: t("translate.counting") }));
    }
    // The steps first: the headline counts them, and the approval step decides where Allow Changes is drawn.
    drawReadiness();
    drawSteps();
    drawHeadline();
    // With nothing to translate the file updates are the next step, so the language list moves below them.
    view.body.classList.toggle("is-done", state.status === "ready" && state.total === 0);
    drawEngine();
    drawLanguages();
    drawStricter();
    drawActions();
    drawPreview();
    drawTry();
    drawResult();
    drawPanel();
    drawHolding();
    drawRegional();
    drawDifferences();
    drawList();
    drawConfirm();
    pickPrimary();
  }

  /** The project choices' builders for Setup > Languages ("How this project is translated", UI plan 4.3a). */
  root.SaropaTranslateParts = { makeChoices: makeChoices };

  root.SaropaScreen.register("translate", {
    /** Build the boxes once. */
    mount: function (node, context) {
      ctx = context;
      view = {
        approvalButton: null, held: null, finish: null, allButton: null, first: null,
        regionalButton: null, regionalOffNow: false, listButton: null, listOffNow: false, stepFix: null, stepButtons: [], holdingButtons: []
      };
      ["whole", "failure", "holding", "headline", "readiness", "steps", "summary", "stricter", "result", "engine", "preview", "tryTexts", "confirm", "regional", "differences", "textList"].forEach(function (name) {
        view[name] = el("div", { class: "translate-" + name });
      });
      view.placeConfirm = kit.confirmPlacer(function () { return view.holder; }, function () { return view.confirm; }, null);
      // The note sits under the summary lines, outside the fold: it changes what the Translate button runs,
      // so it must stay in view even when the counts per language are folded away.
      view.focusNote = el("p", { class: "kit-muted translate-focus-note", hidden: true });
      view.focusSeq = 0;
      // W9: the language table's holder (built on the first state with rows) and the failure card of its check.
      view.tableFailure = el("div", { class: "translate-table-failure" });
      // The table sits in a closed section (its header carries the worst status); the failure card stays outside it.
      view.tableHolder = el("div", { class: "translate-table-holder" });
      view.langFold = kit.fold({
        id: "translate.languages", title: t("overview.section.languages"), titleClass: "translate-title", count: 0,
        class: "kit-card translate-card", children: view.tableHolder
      });
      view.langFold.node.hidden = true;
      view.languages = el("div", { class: "translate-languages" }, [view.tableFailure, view.langFold.node]);
      view.table = null;
      // W8 (UX redesign D1): with a one-click token the click starts the run (sent as a confirm, only from a person's
      // click: tokenClick); without one (the gear option "Ask before every file change", a paused run, an older host)
      // the op opens the inline question as before.
      view.go = kit.button({
        label: t("translate.go.none"), kind: "primary", onClick: function (event) {
          if (regionalOnly()) { writeRegional(event); return; }
          const start = state && state.translateStart;
          // From the screen's menu the click is made by the menu, which cannot carry the one-click go-ahead: it asks.
          if (start && start.token && !finishLeads()) { kit.tokenClick(event, start.token, ctx.confirm); } else { ctx.op("translate"); }
        }
      });
      view.finishAll = kit.button({ label: t("kit.finish"), icon: "check-all", kind: "primary", busyOnClick: false, onClick: startFinish });
      view.finishAll.hidden = true;
      view.previewButton = kit.button({ label: t("translate.preview.open"), onClick: function () { ctx.op("preview"); } });
      view.goLine = el("p", { class: "kit-muted" });
      view.engineFix = el("span", { class: "translate-engine-fix" });
      view.readyFix = el("span", { class: "translate-ready-fix" });
      view.readyFixKey = "";
      // Translation readiness: a fold whose header is the one status line (see drawReadiness); built once, filled by each state.
      view.readyList = el("div", { class: "translate-ready-body" });
      view.readyFold = kit.fold({
        id: "translate.readiness", title: t("translate.ready.title"), titleClass: "translate-title",
        count: 0, class: "kit-card translate-card", children: view.readyList
      });
      view.readiness.appendChild(view.readyFold.node);
      // The small batch and the model for one run left this card (UI plan 4.8): the run uses the model line.
      view.actions = el("div", { class: "translate-actions" }, [
        el("div", { class: "kit-actions" }, [view.finishAll, view.go, view.engineFix, view.readyFix]), view.goLine]);
      // Preview Texts moved into "This run": it shows what the run would translate, so it belongs with the run's settings.
      // The run's pill is its key fact (a form-like section: languages, model, engine), set by drawSummary; until the
      // first draw it says the count is still being made, so the header never shows without a pill.
      view.runFold = kit.fold({
        id: "translate.run", title: t("translate.summary.title"), titleClass: "translate-title",
        fact: t("translate.fact.counting"),
        class: "kit-card translate-card", children: [view.summary, el("div", { class: "kit-actions" }, view.previewButton), view.tryTexts, view.engine]
      });
      // The translation's run bar (progress, Stop, failure) and its question open here, under Translate. Fix:
      // the slot sat inside the actions box, which is hidden with nothing counted, hiding the run with it.
      view.runSlot = kit.runSlot("translate");
      // W7: the run panel, the home's top section. The frame puts a translation run's or redo's one line in its slot;
      // the result card (moved here from below the summary), Undo This Run of a run this tab's card does not show and
      // Open Last Log follow it.
      view.panelUndo = el("div", { class: "translate-panel-undo", hidden: true });
      view.panelLog = el("div", { class: "kit-actions translate-panel-log", hidden: true, dataset: { more: t("translate.panel.open_last_log") } }, [
        kit.button({
          copyPath: true, label: t("translate.panel.open_last_log"), icon: "go-to-file", kind: "secondary", busyOnClick: false,
          onClick: function () { ctx.command("saropaTranslate.openLastLog"); }
        })]);
      view.panel = el("section", { class: "translate-panel", "aria-label": t("translate.panel.label") }, [
        kit.runSlot("panel"), view.result, view.panelUndo]);
      // The button and its question come before the long lists, in view at 1280 x 800. The preview opens directly
      // under the actions: it had opened below the settings lines, away from the button that asked for it.
      // The order of UI plan 4.4: headline and Translate, the languages and model lines, the last run, then the
      // folds (counts per language, regional, regional differences directly under it per WS27 Design 9, the
      // text list), and the engine last: it opens only when it blocks.
      // W3: the numbered steps sit directly above the actions, in the button's place (UX redesign 7.2).
      // W7: the run panel leads, so what is translating (or how the last run ended) is the first thing seen.
      // Texts a stopped run left unsaved come right after the run panel: they are the last run's unfinished part.
      // A stable name: Remove protection draws its outcome back into the box that was clicked.
      view.headline.setAttribute("data-anchor", "translate-headline");
      view.more = kit.more({ id: "translate.more", children: [view.regional, view.differences, view.textList, view.panelLog] });
      view.body = el("div", { class: "translate-body", hidden: true }, [view.failure, view.panel, view.holding, view.headline, view.readiness, view.steps, view.actions, view.runSlot,
      view.preview, view.runFold.node, view.stricter, view.focusNote, view.confirm, view.languages,
      // Screen density: the regional spelling, its differences, the text list and the last log are looked at now and
      // then, so they are in the one More section. It opens by itself when one of them holds the next step.
      view.more.node]);
      view.holder = el("div", { class: "kit-tab translate-tab" }, [view.whole, view.body]);
      node.appendChild(view.holder);
      view.first = kit.firstCheck("list", ctx.frame() && ctx.frame().rechecking);
      view.whole.appendChild(view.first.node);
    },
    /** A new state from the extension. */
    update: function (next, context) {
      ctx = context;
      state = next;
      draw();
    },
    /** The frame moved (run progress, a recheck): rows and buttons follow a run without a new state. */
    frame: function (_frame, context) {
      ctx = context;
      // Fix: the first check's step text never moved, since this returned before updating it.
      if ((!state || state.status === "not_checked") && view.first) { view.first.update(ctx.frame() && ctx.frame().rechecking); }
      if (!state || state.status === "not_checked" || state.status === "unavailable") { return; }
      // W9: the language table follows the states (a run on a row is in its state), not each frame.
      drawActions();
      // Fix (review): the readiness line (its Restart Background Helper buttons, in the rows and in the closed header)
      // is drawn from the state only, so a run that began or ended in between left those buttons as they were drawn:
      // enabled during a run (a click ends the run) or still disabled after it. A progress frame never rebuilds a list
      // (style guide 7.16), so the buttons are switched in place.
      syncReadyRestart();
      // The per-language rows and Open Last Log follow the run's progress.
      drawPanelLive();
      // Fix (review): this frame update re-enabled Allow Changes while its own click was still being
      // acted on (approvalSwitch.busy), so a second click could be sent; the button waits for both.
      if (view.approvalButton) { view.approvalButton.disabled = approvalWaiting(); }
      // The draw's own reasons stay (nothing ticked, its click still acted on): the run bar only adds one.
      if (view.regionalButton) { view.regionalButton.disabled = view.regionalOffNow; }
      if (view.listButton) { view.listButton.disabled = view.listOffNow; }
      // W3: a step's fix waits while any run of this screen goes, and keeps waiting while its own click is acted on.
      view.stepButtons.forEach(function (b) { b.node.disabled = b.off; });
      view.holdingButtons.forEach(function (b) { b.node.disabled = b.off; });
      syncTryLock();
      // A run paused or resumed while the question is open changes what the question must say.
      drawConfirm();
      pickPrimary();
    },
    /** The tab is going away. */
    destroy: function () {
      // The table's menus and chart let go of their listeners (W9).
      if (view && view.table) { view.table.destroy(); }
      if (view && view.holder) { view.holder.remove(); }
      view = null;
      state = null;
    }
  });
})(typeof window !== "undefined" ? window : globalThis);
