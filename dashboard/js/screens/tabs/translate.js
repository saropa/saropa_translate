/*
 * Run > Translate (plan 7.7): the headline, the result of the last run, the Translate button, the
 * engine checklist, one row per language, regional English and the Flutter text list. The button
 * stands under the headline, so the next step is in view however many languages a project has.
 *
 * The extension sends data (extension/src/screens/tabs/translate.ts); the sentences are here, from
 * strings/translate.en.json. Each part has its own box and is redrawn on its own, so one part's news
 * never hides another's. Language rows, and the main buttons, are kept and updated in place, so focus
 * and the ticks survive a new state.
 *
 * Exactly one primary button shows at a time (see pickPrimary).
 */
(function (root) {
  "use strict";

  const kit = root.SaropaKit;
  const t = root.SaropaI18n.t;
  const el = kit.el;

  let view = null;
  let state = null;
  let ctx = null;

  /** Open Setup > Engine. The extension opens the named tab of another screen. */
  function openEngines() {
    ctx.send({ type: "command", command: "saropaTranslate.openScreen", args: "engines" });
  }

  /** True while any run of this screen is under way. */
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
    return t("translate.model.line", { name: model.name, tag: model.tag, installed: installed,
      size: model.size_gb === null ? t("translate.model.size_unknown") : t("translate.model.size", { size: model.size_gb }) });
  }

  /**
   * A collapsible card: the title and status badge stay in view when closed. open: its default, true
   * only while it holds the tab's next step.
   */
  function card(id, title, level, word, children, open, count) {
    return kit.fold({ id: "translate." + id, title: title, titleClass: "translate-title", level: level, word: word, open: open,
      count: count === undefined ? null : count, class: "kit-card translate-card", children: children }).node;
  }

  /** "Full log: <path>" for a card about something that failed; null when no log was written. */
  function logPath(log) {
    return log ? el("p", { class: "kit-log" }, [el("span", { text: t("kit.run.log_label") }),
      el("code", { class: "kit-path", text: log })]) : null;
  }

  /** Count Again: the same refresh the header icon sends, as a button inside the card that failed. */
  function countAgain() {
    return kit.button({ label: t("translate.failed.again"), busyOnClick: false, onClick: function () { ctx.send({ type: "refresh" }); } });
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
        error.logRef ? kit.button({ label: t("kit.run.open_log"), icon: "go-to-file",
          busyOnClick: false, onClick: function () { ctx.openRef(error.logRef); } }) : null])];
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
    lines.push(el("p", { class: "kit-muted", text: worst.code === "vram"
      ? freeMemoryFix("translate.memory.fix.", worst, { short: kit.number(worst.short) })
      : t("translate.memory.fix.vram_unknown") }));
    if (memory.some(function (m) { return m.smaller; })) {
      lines.push(el("p", { class: "kit-muted", text: t("translate.cause.smaller", { picker: t("translate.model.label") }) }));
    }
    lines.push(el("div", { class: "kit-actions" }, checkMemoryAgain()));
    return lines;
  }

  /** The engine: the model when ready, else the checklist and one button that goes to fix it. */
  function drawEngine() {
    const engine = state.engine;
    const ready = engine.items.length === 0;
    const lines = engine.items.map(function (item) {
      return el("li", { class: "translate-check" }, [
        kit.status({ level: item.level, compact: true }).node,
        el("span", { class: "translate-grow", text: t("translate.engine.item." + item.id, { model: item.model || "" }) })
      ]);
    });
    // Fix (owner bug report): a stopped engine is started here (engine.start, a one-click token), not on
    // Setup > Engine. Open Engine stays only for the lines Start Ollama cannot clear.
    const start = engine.start ? kit.fixButton(engine.start, ctx) : null;
    // Every other line is fixed on the same tab, so there is one button; a running check has nothing to fix.
    const fixable = engine.items.some(function (item) {
      return item.level !== "checking" && !(start && item.id === "not_running");
    });
    // With no model chosen the button says that is what it is for (a fresh setup's first step);
    // the model is chosen on Setup > Engine either way.
    const choose = engine.items.some(function (item) { return item.id === "no_model"; });
    const memory = memoryLines(engine);
    const body = [
      ready ? null : el("p", { text: t(choose ? "translate.engine.choose_why" : "translate.engine.not_ready") }),
      lines.length ? el("ul", { class: "translate-checks" }, lines) : null,
      start || fixable ? el("div", { class: "kit-actions" }, [start,
        fixable ? kit.button({ label: t(choose ? "translate.engine.choose" : "translate.engine.open"),
          icon: choose ? "settings-gear" : undefined, onClick: openEngines, busyOnClick: false }) : null]) : null,
      // Start Ollama's progress and result show here, in the card that offered it (anchor "engine").
      kit.runSlot("engine"),
      engine.models.map(function (m) { return el("p", { class: "kit-muted translate-model", text: modelLine(m) }); }),
      memory,
      engine.better ? el("div", { class: "translate-better" }, [
        // Fix: a better model is an optional offer, not a warning, so it is neutral (was yellow).
        kit.status({ level: "neutral", compact: true }).node,
        // The model line above already gives the full details of the chosen model; only the name is new here.
        el("span", { class: "translate-grow", text: t("translate.engine.better", { name: engine.better.name }) }),
        // With the checklist open its button already leads there.
        ready ? kit.button({ label: t("translate.engine.see"), onClick: openEngines, busyOnClick: false }) : null
      ]) : null
    ];
    // Open only while the engine needs something; a ready engine is a closed line.
    view.engine.replaceChildren(card("engine", t("translate.engine.title"), engine.level, undefined, body, !ready || Boolean(memory),
      lines.length || null));
  }

  /** Make one language row once; fillRow keeps it current. */
  function makeRow(locale) {
    const box = el("input", { type: "checkbox", class: "translate-tick" });
    box.addEventListener("change", function () { ctx.op("tick", { locale: locale, on: box.checked }); });
    const name = el("span", { class: "translate-name" });
    const counts = el("span", { class: "translate-counts" });
    const model = el("span", { class: "kit-muted translate-row-model" });
    const badge = kit.status({});
    // A holder, so fillRow can redraw the flag once the language's name is known.
    const flag = el("span", {});
    const node = el("li", { class: "translate-row", dataset: { locale: locale } }, [
      el("label", { class: "translate-label" }, [box, flag, name]), counts, model, badge.node]);
    return { node: node, box: box, flag: flag, name: name, counts: counts, model: model, badge: badge, locale: locale };
  }

  /** Fill one row from its data and the run under way. */
  function fillRow(row, data) {
    row.name.textContent = data.name;
    // The flag follows the shown name (a "pt" may be named Brazilian), known only here; redrawn on change.
    if (row.flagName !== data.name) {
      row.flagName = data.name;
      row.flag.replaceChildren(kit.flag(row.locale, { name: data.name }));
    }
    row.box.checked = data.ticked;
    row.box.disabled = data.total === 0 || busy() || !state.translation;
    row.box.setAttribute("aria-label", t("translate.lang.select", { language: data.name }));
    const parts = [t("translate.lang.missing", { count: kit.number(data.missing) })];
    // Zero counts of the two rarer kinds are left out to keep the row short.
    if (data.changed) { parts.push(t("translate.lang.changed", { count: kit.number(data.changed) })); }
    if (data.broken) { parts.push(t("translate.lang.broken", { count: kit.number(data.broken) })); }
    row.counts.textContent = parts.join(" · ");
    const found = state.engine.models.find(function (m) { return m.tag === data.model; });
    // One model for every language is named once, in the engine card; rows name it only when they differ.
    row.model.textContent = data.model && state.engine.models.length > 1
      ? t("translate.lang.model", { model: found ? found.name : data.model }) : "";
    // Waiting is not a warning: ticking the row does not clear it, and the Translate button is the action.
    // So a waiting or translated row is plain text; the one signal is the badge on the language that is
    // being translated now, with no frame (one signal per status).
    const now = busy() && state.running && state.running.indexOf(data.locale) >= 0 && currentLocale() === data.locale;
    row.badge.node.hidden = !now;
    if (now) { row.badge.update({ level: "checking", word: t("translate.lang.running") }); }
  }

  /**
   * The language another tab handed over (Problems > Translate These): one plain line says why that row
   * is the only one ticked, and the row is opened and scrolled into view once per request. Selection
   * only: no op is sent here, so nothing starts.
   */
  function drawFocus() {
    const focus = state.focus;
    // A state from an older extension, or after a manual tick, has no focus: the note is gone.
    view.focusNote.hidden = !focus;
    view.focusNote.textContent = focus ? t("translate.lang.focus_note", { language: focus.name }) : "";
    if (!focus || focus.seq <= view.focusSeq) { return; }
    // Applied once per request: a redraw (a frame, a check) must not pull the page back to the row.
    view.focusSeq = focus.seq;
    // A collapsed list would hide the chosen language, so it is opened first.
    view.languagesFold.reveal();
    const row = view.rows[focus.locale];
    if (row && typeof row.node.scrollIntoView === "function") {
      row.node.scrollIntoView({ block: "center", behavior: kit.reducedMotion() ? "auto" : "smooth" });
    }
  }

  /** The language list, keyed by language. */
  function drawLanguages() {
    const seen = {};
    state.languages.forEach(function (data) {
      seen[data.locale] = true;
      const row = view.rows[data.locale] || (view.rows[data.locale] = makeRow(data.locale));
      fillRow(row, data);
      // Appending in order moves only what is out of place.
      view.list.appendChild(row.node);
    });
    Object.keys(view.rows).forEach(function (locale) {
      if (!seen[locale]) {
        view.rows[locale].node.remove();
        delete view.rows[locale];
      }
    });
    view.languages.hidden = state.languages.length === 0;
    drawFocus();
    // No level on the header either: waiting languages have no fix of their own to offer.
    view.languagesFold.update({ count: state.languages.length });
    // While a run goes the rows show where it is.
    view.languagesFold.defaultOpen(busy());
  }

  /** True while the project may not be written, so no button that writes it is shown. */
  function writeBlocked() {
    return state.approval === "needed" || state.approval === "read_only";
  }

  /** True while the extension is acting on the approval button's click (approvalSwitch.busy). */
  function approvalWaiting() {
    return Boolean(state && state.approvalSwitch && state.approvalSwitch.busy);
  }

  /** The Allow Changes line (or the read-only sentence) and why the last try failed; null when neither. */
  function approvalBox() {
    view.approvalButton = null;
    // The switch's click sends its one-click token as a confirm: one click allows or disallows.
    const line = kit.approvalLine({ state: state.approval, primary: !state.confirm, disabled: busy(),
      switch: state.approvalSwitch || null, onSwitch: function (token) { ctx.confirm(token); },
      onAllow: function () { ctx.op("approveProject"); } });
    // Only Allow Changes is the tab's chosen button; Disallow Changes never takes the focus first.
    if (line && !(state.approvalSwitch && state.approvalSwitch.allowed)) {
      view.approvalButton = line.querySelectorAll("button")[0] || null;
    }
    // One line for the last click: the tool's reason when it refused, else what changed.
    const error = state.approvalError
      ? el("p", { class: "translate-approval-error", role: "status" }, [kit.status({ level: "problem", compact: true }).node,
        el("span", { class: "translate-grow", text: state.approvalError }),
        // A failed approval change keeps its log reachable (the run bar is gone by now).
        state.approvalLogRef ? kit.button({ label: t("kit.run.open_log"), kind: "secondary", busyOnClick: false,
          onClick: function () { ctx.openRef(state.approvalLogRef); } }) : null])
      : state.approvalDone
        ? el("p", { class: "translate-approval-error", role: "status" }, [kit.status({ level: "ok", compact: true }).node,
          el("span", { class: "translate-grow", text: state.approvalDone })]) : null;
    // An outdated click on an allowed project: no warning or success icon, since nothing happened or needs doing.
    const note = state.approvalNote ? el("p", { class: "kit-muted", role: "status", text: state.approvalNote }) : null;
    // The slot shows the approval change's progress or failure beside the button that was clicked.
    return line || error || note ? el("div", { class: "translate-approval" }, [line, error, note, kit.runSlot("approval")]) : null;
  }

  /**
   * Allow Changes inside a card whose own write it blocks (plan 5.1: inline only where an action is blocked).
   * It replaces the sentence "Press Allow Changes at the top of this tab first", which named a fix the card
   * did not hold (UI guide 7.11). The blue "action" kind: the tab's one primary stays where it is.
   */
  function cardAllow() {
    const button = kit.allowButton({ state: state.approval, primary: false, disabled: busy(),
      switch: state.approvalSwitch || null, onSwitch: function (token) { ctx.confirm(token); },
      onAllow: function () { ctx.op("approveProject"); } });
    return button ? el("div", { class: "kit-actions" }, button) : null;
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
    const done = state.total === 0;
    // "Nothing to do" is only true when the regional files and the text list are current too.
    const filesWait = Boolean((state.regional && (state.regional.writes > 0 || state.regional.create.length)) ||
      (state.manifest && state.manifest.stale));
    const headline = kit.headline({
      // Waiting texts are a warning only while a button here can clear them (Translate, or the engine and
      // Allow Changes buttons that unblock it). With translation runs off in this version nothing can, so
      // the headline is a plain fact (info), not a warning with no fix.
      tone: done ? "ok" : state.translation ? "warn" : "info",
      title: done ? t("translate.head.done") : kit.tp("translate.head.waiting", state.total),
      detail: done && !filesWait ? t("translate.head.done_detail") : null,
      checkedAt: state.checkedAt
    });
    // Inside the headline card, beside what it holds back.
    kit.append(headline, [approval]);
    view.headline.appendChild(headline);
  }

  /** Why the Translate button is off, or null when it may be clicked. */
  function blockedReason() {
    if (!state.translation) { return "translate.go.off"; }
    if (busy()) { return "translate.go.busy"; }
    if (state.engine.items.length) { return "translate.go.blocked"; }
    if (!state.selected.texts) { return "translate.go.nothing_ticked"; }
    return null;
  }

  /** The batch size and the model of this run; each keeps what was typed while its box has the keyboard. */
  function drawRunOptions() {
    const run = state.run;
    const active = root.document && root.document.activeElement;
    if (active !== view.limit) { view.limit.value = run.limit === null ? "" : String(run.limit); }
    view.limit.disabled = busy();
    // Only models that are installed can be chosen; with none the picker is not shown.
    view.modelBox.hidden = !run.models.length;
    if (active !== view.modelSelect) {
      view.modelSelect.replaceChildren(el("option", { value: "", text: t("translate.model.each") }));
      run.models.forEach(function (m) {
        view.modelSelect.appendChild(el("option", { value: m.tag, text: m.size_gb ? t("translate.model.option", { name: m.name, size: m.size_gb }) : m.name }));
      });
      view.modelSelect.value = run.model;
    }
    view.modelSelect.disabled = busy();
  }

  /** The Translate button, its model line and Preview. */
  function drawActions() {
    // With nothing waiting anywhere there is nothing to translate or preview.
    view.actions.hidden = state.total === 0;
    const blocked = blockedReason();
    const texts = state.selected.texts;
    view.go.querySelectorAll("span.btn-label")[0].textContent = texts ? kit.tp("translate.go", texts) : t("translate.go.none");
    view.go.disabled = blocked !== null;
    // The open question carries this same label; two of one button would read as two actions.
    // Nor is it offered while the project may not be written; Preview stays.
    view.go.hidden = writeBlocked() || Boolean(state.confirm && state.confirm.action === view.go.textContent);
    // The model is named once, in the engine card; the texts are in the headline and the button.
    let line = blocked ? t(blocked) : t("translate.go.line", { languages: kit.number(state.selected.languages) });
    // While a translation goes, say what Stop does.
    if (busy() && state.running) { line = t("translate.go.stop_keeps"); }
    view.goLine.textContent = line;
    drawRunOptions();
    // The line under the button says what a click would do, so it goes with the button.
    view.goLine.hidden = writeBlocked();
    view.previewButton.querySelectorAll("span.btn-label")[0].textContent =
      t(state.preview.open ? "translate.preview.close" : "translate.preview.open");
    // A screen reader hears whether the preview below is open.
    view.previewButton.setAttribute("aria-expanded", String(Boolean(state.preview.open)));

    view.preview.replaceChildren();
    if (state.preview.open) {
      const rows = state.preview.rows.map(function (r) {
        // A box per text: ticked texts are the only ones the next run translates (in every ticked language).
        const box = el("input", { type: "checkbox", class: "translate-pick", disabled: busy(),
          "aria-label": t("translate.preview.pick", { text: r.english || r.text }) });
        box.checked = Boolean(r.picked);
        box.addEventListener("change", function () { ctx.op("pickText", { key: r.key, on: box.checked }); });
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

  /** The sentence of a finished run. */
  function resultText(result) {
    const numbers = { written: kit.number(result.written), left: kit.number(result.left) };
    if (result.phase === "counting") { return t("translate.result.counting"); }
    if (result.phase === "unknown") { return t("translate.result.unknown"); }
    if (result.kind !== "translate") {
      const suffix = result.phase === "finished" ? "" : "_" + result.phase;
      return t("translate.result." + result.kind + suffix);
    }
    // A refused start wrote nothing and left nothing to count.
    if (result.phase === "failed" && !result.written && !result.left) { return t("translate.result.refused"); }
    if (result.phase === "finished") {
      return t(result.left ? "translate.result.finished_held" : "translate.result.finished", numbers);
    }
    return t("translate.result." + result.phase, numbers);
  }

  /** The label of the Translate button, which a fix sentence names. */
  function goLabel() {
    return state.selected.texts ? kit.tp("translate.go", state.selected.texts) : t("translate.go.none");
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
    return kit.button({ label: t("translate.memory.again"), kind: "secondary", busyOnClick: false,
      onClick: function () { ctx.send({ type: "refresh" }); } });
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
    // Offered only when a smaller model is installed, so the picker it names is on the screen.
    if (causes.some(function (c) { return c.smaller && !c.fits && (c.code === "vram" || c.code === "not_resident"); })) {
      lines.push(el("p", { class: "kit-muted", text: t("translate.cause.smaller", { picker: t("translate.model.label") }) }));
    }
    return lines;
  }

  /** The held-back count the result offers to review, or 0. */
  function heldBack() {
    const r = state.result;
    return r && r.kind === "translate" && r.phase === "finished" ? r.left : 0;
  }

  /** The result card of the last run; it stays until the next run. */
  function drawResult() {
    view.result.replaceChildren();
    view.review = null;
    const r = state.result;
    if (!r) { return; }
    const held = heldBack();
    if (held) {
      view.review = kit.button({ label: kit.tp("translate.result.review", held), busyOnClick: false,
        onClick: function () { ctx.send({ type: "switchTab", tab: "review" }); } });
    }
    // Every warning names its fix in this card (UI style guide 7.11): held back has Review, an uncounted
    // result has Count Again; a stopped or failed run gets one plain sentence saying what to do.
    const recount = r.phase === "unknown" ? countAgain() : null;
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
    // another control on this tab already offers (Open Engine, Review Held Back) is not drawn twice.
    const why = r.cause || null;
    // Start Ollama is the same act as the engine card's own Start Ollama: drawn once, in the engine card.
    const fixAction = why && why.action && !(why.action.tab === "engines" && state.engine.items.length)
      && !(why.action.token && state.engine.start)
      && !(why.action.tab === "review" && held) ? why.action : null;
    const whyButton = kit.fixButton(fixAction, ctx);
    const retryHint = !causes.length && !why && (r.phase === "stopped" || r.phase === "failed")
      ? el("p", { class: "kit-muted", text: t(r.phase === "failed" && r.logRef ? "translate.result.fix_log" : "translate.result.fix_again") })
      : null;
    // Open Log sits in this card beside the result; the status badge is the one signal, so no frame.
    view.result.appendChild(el("section", { class: "kit-card translate-card", role: "status" }, [
      el("div", { class: "translate-card-head" }, [el("p", { class: "translate-grow translate-title", text: resultText(r) }),
        kit.status({ level: r.level }).node]),
      r.phase === "failed" && r.line ? el("p", { text: r.line }) : null,
      // A run that did not finish names its log path here.
      r.phase === "failed" && r.log ? logPath(r.log) : null,
      causes.length ? causeLines(causes) : null,
      why ? el("p", { text: why.line }) : null,
      why ? el("p", { class: "kit-muted", text: why.fix }) : null,
      retryHint,
      view.review || r.logRef || recount || download || measure || whyButton ? el("div", { class: "kit-actions" }, [whyButton, view.review,
        recount, download, measure,
        r.logRef ? kit.button({ label: t("translate.result.log_open"), icon: "go-to-file", kind: "secondary",
          busyOnClick: false, onClick: function () { ctx.openRef(r.logRef); } }) : null]) : null
    ]));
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

  /** Regional English: its state, a before-and-after, and the button. */
  function drawRegional() {
    view.regional.replaceChildren();
    view.regionalButton = null;
    const r = state.regional;
    if (!r) {
      if (state.regionalError) {
        view.regional.appendChild(card("regional", t("translate.regional.title"), "problem", undefined,
          partFailure(t("translate.regional.failed"), state.regionalError), false));
      }
      return;
    }
    // WS27: with regional versions of other languages the card is Create Regional Varieties.
    const other = Boolean(r.otherLanguages);
    const varietyNotes = varietyBlocks();
    if (!r.locales.length) {
      // The fix is a regional language added on Setup > Languages, which the button opens. Fix (UI plan 4.4c):
      // it opened Overview, a Check page, so a translation task sent the user out of the setup flow.
      view.regional.appendChild(el("div", {}, [el("p", { class: "kit-muted", text: t("translate.regional.none") }),
        el("div", { class: "kit-actions" }, kit.button({ label: t("translate.regional.add"), busyOnClick: false,
          onClick: function () { ctx.command("saropaTranslate.openScreen", "languages"); } }))]));
      return;
    }
    const waiting = r.writes > 0 || r.create.length > 0;
    // Every language is ticked until the user unticks one; the button writes only the ticked ones.
    // An older state without `off` has every language ticked.
    const off = r.off || [];
    const ticked = r.locales.filter(function (l) { return off.indexOf(l) < 0; });
    if (waiting && !writeBlocked()) {
      view.regionalButton = kit.button({ label: other ? t("translate.variety.button") : t("translate.regional.button"), busyOnClick: true,
        disabled: busy() || !ticked.length, onClick: function () { ctx.op("regional"); } });
    }
    // One tick per regional language, only when there is a choice to make.
    const picks = r.locales.length > 1 ? el("ul", { class: "translate-checks" }, r.locales.map(function (l) {
      const box = el("input", { type: "checkbox", class: "translate-tick", checked: off.indexOf(l) < 0, disabled: busy(),
        "aria-label": t("translate.regional.pick", { language: regionalNames([l]) }) });
      box.addEventListener("change", function () { ctx.op("regionalTick", { locale: l, on: box.checked }); });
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
    const level = !waiting && !noteWaits ? "ok" : state.approval === "read_only" ? "neutral" : "attention";
    // Adapt with the Model: offered only when a language has its adapt switch on; its click asks first.
    const adapt = state.varieties && state.varieties.adapt && !writeBlocked() && state.translation
      ? kit.button({ label: t("translate.variety.fix.adapt"), busyOnClick: true, disabled: busy(), onClick: function () { ctx.op("adapt"); } }) : null;
    view.regional.appendChild(card("regional", other ? t("translate.variety.title") : t("translate.regional.title"), level, undefined, [
      el("p", { class: "kit-muted", text: other ? t("translate.variety.about") : t("translate.regional.about") }),
      el("p", { text: !waiting ? (other ? t("translate.variety.current") : t("translate.regional.current"))
        : t("translate.regional.waiting", { count: kit.number(r.writes), languages: regionalNames(r.locales) }) }),
      picks,
      !ticked.length ? el("p", { class: "kit-muted", text: t("translate.regional.none_ticked") }) : null,
      r.create.length ? el("p", { text: t("translate.regional.create", { languages: regionalNames(r.create) }) }) : null,
      r.errors ? el("p", { class: "kit-muted", text: t("translate.regional.errors", { count: kit.number(r.errors) }) }) : null,
      // Create Regional English is hidden until writes are allowed, so the card offers Allow Changes itself.
      waiting && state.approval === "needed" ? cardAllow() : null,
      changes.length ? kit.fold({ id: "translate.regional.changes", title: t("translate.regional.preview"), count: changes.length,
        class: "translate-details", children: el("ul", { class: "translate-preview-list" }, changes) }).node : null,
      varietyNotes.node,
      view.regionalButton || adapt ? el("div", { class: "kit-actions" }, [view.regionalButton, adapt]) : null,
      // Progress, failure and the question of Create Regional English appear here, under its button.
      kit.runSlot("regional")
      // With nothing to translate, a waiting regional update is the next step, so it opens.
    ], waiting && state.total === 0, level === "attention" ? r.writes || null : null));
  }

  /**
   * WS27: the notes of the regional versions of other languages, per language then per version. Each
   * warning carries its fix button, or the sentence that says where to allow changes (UI guide 7.11);
   * neutral notes are gray with no icon. Returns {node, attention}.
   */
  function varietyBlocks() {
    const v = state.varieties;
    if (!v || !v.languages.length) { return { node: null, attention: false }; }
    let attention = false;
    const fixLabel = function (f, lang) {
      return t("translate.variety.fix." + f.fix, { language: lang.name, name: f.name || "" });
    };
    const noteNode = function (n, lang, tag) {
      if (n.level === "attention") { attention = true; }
      const text = t("translate.variety.note." + n.id, { count: kit.number(n.count), language: lang.name, base: lang.baseName });
      const buttons = n.fixes.map(function (f) {
        return kit.button({ label: fixLabel(f, lang), kind: "secondary", busyOnClick: true, disabled: busy(),
          onClick: function () { ctx.op("varietyFix", { fix: f.fix, locale: lang.locale, tag: f.tag || (tag ? tag.tag : "") }); } });
      });
      return el("li", { class: n.level === "neutral" ? "kit-muted translate-variety-note" : "translate-variety-note" }, [
        n.level === "attention" ? kit.icon("warning", { tone: "attention" }) : null,
        el("span", { text: text }),
        // Its fix needs Allow Changes, which is at the top of this tab.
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
        el("p", { class: "set-label" }, [kit.flag(lang.locale, { name: lang.name }), el("span", { text: lang.baseName
          ? t("translate.variety.language", { language: lang.name, base: lang.baseName }) : lang.name })]),
        el("ul", { class: "translate-checks" }, items)]);
    }).filter(Boolean);
    return { node: blocks.length ? el("div", { class: "translate-varieties" }, blocks) : null, attention: attention };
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
      view.differences.appendChild(card("differences", title, "checking", undefined, [kit.skeleton("list", 3)], false));
      return;
    }
    if (p.status === "failed") {
      // The failed part keeps its own line, path and Open Log; the other parts still show.
      view.differences.appendChild(card("differences", title, "problem", undefined, [
        el("p", { text: t("translate.diff.failed") }), el("p", { class: "kit-muted", text: t("translate.failed.part_fix") }), logPath(p.log),
        el("div", { class: "kit-actions" }, [countAgain(), p.logRef ? kit.button({ label: t("kit.run.open_log"), icon: "go-to-file",
          busyOnClick: false, onClick: function () { ctx.openRef(p.logRef); } }) : null])], false));
      return;
    }
    const picked = p.tags.filter(function (x) { return x.tag === p.picked; })[0] || p.tags[0];
    const total = p.tags.reduce(function (sum, x) { return sum + x.total; }, 0);
    const picks = p.tags.length > 1 ? kit.chips({ label: t("translate.diff.pick"), items: p.tags.map(function (x) {
      return { id: x.tag, label: x.name + " (" + x.tag + ")", count: x.total };
    }), selected: picked ? picked.tag : null, onSelect: function (id) { ctx.op("varietyPick", { tag: id }); } }).node : null;
    const body = [el("p", { class: "kit-muted", text: t("translate.diff.about") }), picks];
    if (!total && !p.tags.some(function (x) { return x.copies; })) {
      body.push(el("p", {}, [kit.icon("pass", { tone: "ok" }), el("span", { text: t("translate.diff.none") })]));
    } else if (picked) {
      if (picked.adaptNotPreviewed) { body.push(el("p", { class: "kit-muted", text: t("translate.diff.adapt_not_previewed") })); }
      if (picked.copies) { body.push(el("p", { class: "kit-muted", text: t("translate.diff.copies", { count: kit.number(picked.copies) }) })); }
      body.push(el("p", { class: "kit-muted", text: t("translate.diff.count", { count: kit.number(picked.total) }) }));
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
        body.push(kit.button({ label: p.loading ? t("translate.diff.loading") : t("translate.diff.more"), kind: "link", busyOnClick: true, disabled: p.loading,
          onClick: function () { ctx.op("varietyMore", { tag: picked.tag }); } }));
      }
    }
    body.push(kit.runSlot("differences"));
    // Neutral: the card shows what a run would write; the write and its warning are on the card above.
    view.differences.appendChild(card("differences", title, total ? "neutral" : "ok", undefined, body, false, total || null));
  }

  /** The Flutter text list: up to date, or what differs and Update. */
  function drawList() {
    view.textList.replaceChildren();
    view.listButton = null;
    const m = state.manifest;
    if (!m) {
      // A project that is not Flutter has neither a list nor an error: nothing shows.
      if (state.manifestError) {
        view.textList.appendChild(card("list", t("translate.list.title"), "problem", undefined,
          partFailure(t("translate.list.failed"), state.manifestError), false));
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
      view.listButton = kit.button({ label: t("translate.list.button"), disabled: busy() || Boolean(update && update.busy),
        onClick: update ? function (event) { kit.tokenClick(event, update.token, ctx.confirm); } : function () { ctx.op("manifest"); } });
    }
    // The tool finds the folder and the English file itself; this is the way out for a project it cannot read.
    const placeRow = function (label, value, op, button) {
      return el("p", { class: "set-row" }, [el("span", { text: label }),
        el("code", { class: "kit-path", text: value || t("translate.list.place.auto") }),
        place.canPick ? kit.button({ label: button, disabled: busy(), onClick: function () { ctx.op(op); } }) : null]);
    };
    const choose = kit.fold({ id: "translate.list.place", title: t("translate.list.place.title"), class: "translate-details",
      children: [
        placeRow(t("translate.list.place.folder"), place.folder, "manifestFolder", t("translate.list.place.pick_folder")),
        placeRow(t("translate.list.place.template"), place.template, "manifestTemplate", t("translate.list.place.pick_file")),
        chosen ? el("div", { class: "kit-actions" }, kit.button({ label: t("translate.list.place.reset"), disabled: busy(),
          onClick: function () { ctx.op("manifestReset"); } })) : null] }).node;
    // The list is the next step only when nothing waits to be translated or written to regional files.
    const regionalWaits = Boolean(state.regional && (state.regional.writes > 0 || state.regional.create.length));
    // Out of date is attention only while Update can clear it; read-only has no fix, so it is neutral.
    const listLevel = !m.stale ? "ok" : state.approval === "read_only" ? "neutral" : "attention";
    view.textList.appendChild(card("list", t("translate.list.title"), listLevel,
      t(m.stale ? "translate.list.stale" : "translate.list.current"), [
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
      ], m.stale && state.total === 0 && !regionalWaits, listLevel === "attention" ? m.differences.length : null));
  }

  /**
   * The background helper: whether it runs, and Start or Stop. Job controls (run now, pause, resume)
   * talk to it, so without it they have nothing to reach. Starting it runs no model by itself.
   */
  function drawHelper() {
    view.helper.replaceChildren();
    view.helperButtons = [];
    const h = state.helper;
    // A state from an older extension has no helper card.
    if (!h) { return; }
    // A stopped helper is a warning only when Start is offered here (canStart); with no way to start it
    // from this window nothing can clear it, so it is a plain fact (neutral).
    const level = h.running === null ? "checking" : h.running ? "ok" : h.canStart ? "attention" : "neutral";
    const words = h.running === null ? t("translate.helper.checking") : h.running ? t("translate.helper.running") : t("translate.helper.stopped");
    const start = h.canStart && h.running === false
      ? kit.button({ label: t("translate.helper.start"), disabled: h.busy, onClick: function () { ctx.op("helperStart"); } }) : null;
    // Only a helper this window started can be stopped here; another one is stopped where it was started.
    const stop = h.canStart && h.running && h.ownedHere
      ? kit.button({ label: t("translate.helper.stop"), disabled: h.busy, onClick: function () { ctx.op("helperStop"); } }) : null;
    view.helperButtons = [start, stop].filter(Boolean);
    view.helper.appendChild(card("helper", t("translate.helper.title"), level, undefined, [
      el("p", { text: words }),
      el("p", { class: "kit-muted", text: t("translate.helper.about") }),
      h.running && !h.ownedHere && h.canStart ? el("p", { class: "kit-muted", text: t("translate.helper.elsewhere") }) : null,
      h.notice ? el("p", { text: h.notice }) : null,
      start || stop ? el("div", { class: "kit-actions" }, [start, stop]) : null,
      kit.runSlot("helper")
    ], h.running === false && h.canStart));
  }

  // ------------------------------------------------------------ project choices (settings UI plan 4.5)

  /**
   * The project choices' builders, for one ctx and state. A factory (UI plan item 6a) so Setup > Languages
   * draws the same rows with its own ctx and state: the inner names shadow this file's ctx and state, so
   * each builder reads the page it is drawn on. Returns the content builder and the open-question test.
   */
  function makeChoices(ctx, state) {
    /**
     * A setting's name with its (i) button, which opens the catalog's explanation inline under it (settings
     * UI plan 4.7 item 2): a real button (Enter and Space), aria-expanded set, focus kept on the button.
     */
    function settingName(s) {
      const aboutId = "translate-about-" + s.id.replace(/[^A-Za-z0-9_-]/g, "_");
      const about = el("p", { class: "set-about", id: aboutId, hidden: true, text: s.about });
      const button = kit.iconButton("info", t("translate.settings.info", { name: s.label }), function () {
        about.hidden = !about.hidden;
        button.setAttribute("aria-expanded", String(!about.hidden));
      }, { class: "set-info" });
      button.setAttribute("aria-expanded", "false");
      button.setAttribute("aria-controls", aboutId);
      return { head: el("span", { class: "set-setting-name" }, [el("span", { class: "set-setting-label", text: s.label }), button]), about: about };
    }

    /** A save's outcome in its row: saving, saved, or the tool's refusal with Open Log. */
    function settingOutcome(o) {
      // One shared borderless note (kit.saveNote): icon plus words, no box, fades when it is a plain success.
      return kit.saveNote(o, { saving: t("translate.settings.saving"), openLog: t("kit.run.open_log"),
        onOpenLog: function (ref) { ctx.openRef(ref); } });
    }

    /**
     * One setting row: name and (i) with the control in the head, then the explanation, the body (picks),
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
        s.off ? el("p", { class: "set-off" }, [kit.icon("circle-slash"), el("span", { text: t("translate.settings.reason." + s.off) })]) : null,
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
      node.addEventListener("click", function () {
        const next = !s.on;
        if (!(confirm && next)) {
          node.setAttribute("aria-checked", String(next));
          node.disabled = true;
        }
        ctx.op("projectSetting", { id: s.id, on: next });
      });
      return node;
    }

    /** A labelled pick; choices are [value, words]. */
    function settingPick(id, locale, name, choices, value, disabled, valueKey) {
      const select = el("select", { class: "set-select", dataset: { focus: "translate-" + id + "-" + locale },
        "aria-label": t("translate.settings.pick_for", { language: name }) }, choices.map(function (c) {
        return el("option", { value: c[0], text: c[1] });
      }));
      select.value = value;
      select.disabled = Boolean(disabled);
      select.addEventListener("change", function () {
        const args = { id: id, locale: locale };
        args[valueKey || "value"] = select.value;
        ctx.op("projectSetting", args);
      });
      return el("label", { class: "set-field" }, [el("span", { class: "set-label" }, [kit.flag(locale, { name: name }), el("span", { text: name })]), select]);
    }

    /**
     * The project-wide tone (UI plan 9.4): one list beside the row's name, saved at once; the per-language
     * picks under it are the exceptions. While a save runs the list waits, like the per-language ones.
     */
    function toneAll(s, tones) {
      const select = el("select", { class: "set-select", dataset: { focus: "translate-" + s.id + "-all" },
        "aria-label": t("translate.settings.tone.all") }, tones.map(function (c) { return el("option", { value: c[0], text: c[1] }); }));
      select.value = s.all || "";
      select.disabled = Boolean(s.outcome && s.outcome.phase === "saving");
      select.addEventListener("change", function () { ctx.op("projectSetting", { id: s.id, scope: "all", value: select.value }); });
      return el("label", { class: "set-field" }, [el("span", { class: "set-label", text: t("translate.settings.tone.all") }), select]);
    }

    /** Two to four buttons, one pressed (the plan's "segments"); a click on another saves it. */
    function segments(s, items) {
      return el("div", { class: "translate-segments", role: "group", "aria-label": s.label }, items.map(function (item) {
        const pressed = item[0] === s.value;
        const button = el("button", { type: "button", class: "pick translate-segment" + (pressed ? " is-on" : ""), "aria-pressed": String(pressed),
          text: item[1] });
        button.disabled = Boolean(s.off) || Boolean(s.outcome && s.outcome.phase === "saving");
        button.addEventListener("click", function () {
          // The pressed one is already in use: nothing to save, and nothing is sent.
          if (pressed) { return; }
          button.disabled = true;
          ctx.op("projectSetting", { id: s.id, value: item[0] });
        });
        return button;
      }));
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
      // UI plan 9.4: with a project-wide tone, a language without its own pick takes it ("Same as project").
      const perTone = s.tone && s.tone.all ? tones.slice(0, 2).concat([["", t("translate.settings.tone.same")]]) : tones;
      const reuse = [["exact", t("translate.settings.reuse.exact")], ["off", t("translate.settings.reuse.off")]];
      const perLanguage = [["same", t("translate.settings.reuse.same")]].concat(reuse);
      return [
        el("p", { class: "kit-muted", text: s.about }),
        s.tone ? choiceRow(s.tone, toneAll(s.tone, tones), el("div", { class: "translate-setting-picks" }, s.tone.items.map(function (i) {
          return settingPick(s.tone.id, i.locale, i.name, perTone, i.value, s.tone.outcome && s.tone.outcome.phase === "saving");
        }))) : null,
        s.cloud ? choiceRow(s.cloud, settingSwitch(s.cloud, true), null, settingConfirm(s.cloud)) : null,
        s.reuse ? choiceRow(s.reuse, null, segments(s.reuse, reuse)) : null,
        // The per-language choice is background to the one above, so it sits in a closed disclosure.
        s.reuseLocales ? kit.fold({ id: "translate.settings.reuse_locales", title: s.reuseLocales.label, class: "translate-details",
          children: choiceRow(s.reuseLocales, null, el("div", { class: "translate-setting-picks" }, s.reuseLocales.items.map(function (i) {
            return settingPick(s.reuseLocales.id, i.locale, i.name, perLanguage, i.value,
              s.reuseLocales.off || (s.reuseLocales.outcome && s.reuseLocales.outcome.phase === "saving"));
          }))) }).node : null,
        s.active ? choiceRow(s.active, settingSwitch(s.active, false), null) : null
      ];
    }

    return { content: settingsContent, asks: settingAsks };
  }

  /**
   * The project choices card: redrawn only when it changed (so an open pick is not closed by a run's
   * progress), red after a refusal, else green. A question or an outcome inside opens it.
   */
  function drawSettings() {
    const s = state.settings;
    if (!s) {
      view.settings.replaceChildren();
      view.settingsKey = null;
      return;
    }
    const choices = makeChoices(ctx, state);
    const key = JSON.stringify([s, choices.asks() ? state.confirm.id : null]);
    if (key === view.settingsKey) { return; }
    view.settingsKey = key;
    const rows = [s.tone, s.cloud, s.reuse, s.reuseLocales, s.active].filter(Boolean);
    const refused = rows.some(function (r) { return r.outcome && r.outcome.level === "problem"; });
    const open = choices.asks() || rows.some(function (r) { return r.outcome; });
    const fold = kit.fold({ id: "translate.settings", title: s.title, titleClass: "translate-title", level: refused ? "problem" : "ok",
      class: "kit-card translate-card translate-settings",
      // The slot shows a choice's saving spinner or failure inside the card whose row was changed.
      children: choices.content(s).concat([kit.runSlot("settings")]) });
    // An inline question or a click's outcome must not sit in a closed card.
    if (open) { fold.reveal(); }
    view.settings.replaceChildren(fold.node);
  }

  /** Make node the tab's primary button or not. */
  function setPrimary(node, on) {
    if (!node) { return; }
    node.classList.toggle("btn-primary", on);
    // Not the primary now: the grey secondary look (restored; the prior pass had dropped it).
    node.classList.toggle("btn-secondary", !on);
  }

  /**
   * Exactly one primary: none while the confirm bar (it has its own) is open; else Allow Changes while
   * it is needed; else review of held back texts, then the engine when it blocks the run, then Translate, then the two file updates.
   */
  function pickPrimary() {
    const engineButtons = view.engine.querySelectorAll("button");
    const blockedByEngine = state.translation && state.total > 0 && state.engine.items.length > 0 && engineButtons.length > 0;
    const order = [view.review, blockedByEngine ? engineButtons[0] : null,
      state.total > 0 && !blockedByEngine && !writeBlocked() ? view.go : null, view.regionalButton, view.listButton];
    const failureButtons = Array.prototype.slice.call(view.failure.querySelectorAll("button"));
    // When the counts failed, the log is the next step; nothing else may start from unknown numbers.
    let chosen = state.status === "failed" ? failureButtons[0] || null : order.find(Boolean) || null;
    // Until writes are allowed, allowing them is the next step.
    if (view.approvalButton) { chosen = view.approvalButton; }
    // An open question carries its own primary, and a run has only Stop.
    if (state.confirm || busy()) { chosen = null; }
    [view.approvalButton, view.review, view.go, view.regionalButton, view.listButton].concat(Array.prototype.slice.call(engineButtons), failureButtons)
      .forEach(function (node) { setPrimary(node, node === chosen); });
  }

  /**
   * The inline confirm bar, drawn inside the card of the button that asked (the slot named by its
   * anchor), once per question so focus stays on it. The top box is the fallback for an unanchored one.
   */
  function drawConfirm() {
    // A project choice's question is drawn in its own row (drawSettings), not here.
    view.placeConfirm(ctx, makeChoices(ctx, state).asks() ? null : state.confirm || null);
  }

  /** The not-available card and its one button. */
  function unavailableCard() {
    const id = state.unavailable;
    let action = { label: t("translate.unavailable.settings"), command: "workbench.action.openSettings" };
    if (id === "no_folder") { action = { label: t("translate.unavailable.no_folder.action"), command: "vscode.openFolder" }; }
    // Adding a language is on Audit > Overview, the screen openScreen shows by itself.
    if (id === "no_files" || id === "only_english") {
      action = { label: t("translate.unavailable.overview"), command: "saropaTranslate.openScreen" };
    }
    return kit.unavailable({ title: t("translate.unavailable." + id + ".title"), why: t("translate.unavailable." + id + ".why"),
      action: { label: action.label, onClick: function () { ctx.command(action.command); } } });
  }

  /** Draw the whole state into the kept boxes. */
  function draw() {
    const whole = state.status === "not_checked" || state.status === "unavailable";
    view.whole.replaceChildren();
    view.body.hidden = whole;
    if (state.status === "not_checked") {
      view.whole.appendChild(kit.firstCheck("list", ctx.frame() && ctx.frame().rechecking).node);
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
        kit.causeProps(error, ctx, { line: t("translate.failed.line"), fix: t("translate.failed.fix") }), { log: error.log,
        onOpenLog: error.logRef ? function () { ctx.openRef(error.logRef); } : null,
        retry: { label: t("translate.failed.again"), onClick: function () { ctx.send({ type: "refresh" }); } } })));
    }
    drawHeadline();
    // With nothing to translate the file updates are the next step, so the language list moves below them.
    view.body.classList.toggle("is-done", state.status === "ready" && state.total === 0);
    drawEngine();
    drawLanguages();
    drawActions();
    drawResult();
    drawRegional();
    drawDifferences();
    drawList();
    drawHelper();
    drawSettings();
    drawConfirm();
    pickPrimary();
  }

  /** The project choices' builders for Setup > Languages ("How this project is translated", UI plan 4.3a). */
  root.SaropaTranslateParts = { makeChoices: makeChoices };

  root.SaropaScreen.register("translate", {
    /** Build the boxes once. */
    mount: function (node, context) {
      ctx = context;
      view = { rows: {}, approvalButton: null, review: null, regionalButton: null, listButton: null, settingsKey: null };
      ["whole", "failure", "headline", "result", "engine", "preview", "confirm", "regional", "differences", "textList", "helper", "settings"].forEach(function (name) {
        view[name] = el("div", { class: "translate-" + name });
      });
      view.placeConfirm = kit.confirmPlacer(function () { return view.holder; }, function () { return view.confirm; }, null);
      view.list = el("ul", { class: "translate-list" });
      // The note sits above the list, inside the fold, so it is hidden with the rows it explains.
      view.focusNote = el("p", { class: "kit-muted translate-focus-note", hidden: true });
      view.focusSeq = 0;
      view.languagesFold = kit.fold({ id: "translate.languages", title: t("translate.lang.title"), titleClass: "translate-title",
        class: "translate-languages", children: el("div", {}, [view.focusNote, view.list]) });
      view.languages = view.languagesFold.node;
      view.go = kit.button({ label: t("translate.go.none"), kind: "primary", onClick: function () { ctx.op("translate"); } });
      view.previewButton = kit.button({ label: t("translate.preview.open"), onClick: function () { ctx.op("preview"); } });
      view.goLine = el("p", { class: "kit-muted" });
      // Narrow the run: a small batch first, and one installed model for this run only. Both send their
      // value when changed; the extension checks them again, so a bad number or tag is never run.
      view.limit = el("input", { type: "number", min: "1", step: "1", class: "translate-limit", inputmode: "numeric",
        "aria-label": t("translate.limit.label") });
      view.limit.addEventListener("change", function () { ctx.op("runLimit", { value: view.limit.value }); });
      view.modelSelect = el("select", { class: "translate-model-select", "aria-label": t("translate.model.label") });
      view.modelSelect.addEventListener("change", function () { ctx.op("runModel", { tag: view.modelSelect.value }); });
      view.limitBox = el("label", { class: "translate-option" }, [el("span", { text: t("translate.limit.label") }), view.limit]);
      view.modelBox = el("label", { class: "translate-option" }, [el("span", { text: t("translate.model.label") }), view.modelSelect]);
      view.options = el("div", { class: "kit-actions translate-options" }, [view.limitBox, view.modelBox]);
      view.actions = el("div", { class: "translate-actions" }, [
        el("div", { class: "kit-actions" }, [view.go, view.previewButton]), view.options, view.goLine,
        // The translation's run bar (progress, Stop, failure) and its question open here, under Translate.
        kit.runSlot("translate")]);
      // The button and its question come before the long lists, in view at 1280 x 800.
      view.body = el("div", { class: "translate-body", hidden: true }, [view.failure, view.headline, view.result, view.actions,
        // The project choices come after the work itself: they change how later runs go.
        // Regional differences sits directly under Create Regional Varieties (WS27 Design 9).
        view.confirm, view.preview, view.engine, view.languages, view.regional, view.differences, view.textList, view.helper, view.settings]);
      view.holder = el("div", { class: "kit-tab translate-tab" }, [view.whole, view.body]);
      node.appendChild(view.holder);
      view.whole.appendChild(kit.firstCheck("list", ctx.frame() && ctx.frame().rechecking).node);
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
      if (!state || state.status === "not_checked" || state.status === "unavailable") { return; }
      state.languages.forEach(function (data) {
        if (view.rows[data.locale]) { fillRow(view.rows[data.locale], data); }
      });
      view.languagesFold.defaultOpen(busy());
      drawActions();
      // Fix (review): this frame update re-enabled Allow Changes while its own click was still being
      // acted on (approvalSwitch.busy), so a second click could be sent; the button waits for both.
      if (view.approvalButton) { view.approvalButton.disabled = busy() || approvalWaiting(); }
      if (view.regionalButton) { view.regionalButton.disabled = busy(); }
      if (view.listButton) { view.listButton.disabled = busy(); }
      // The helper's buttons wait only for their own click, never for a run: the helper runs beside runs.
      (view.helperButtons || []).forEach(function (b) { b.disabled = Boolean(state.helper && state.helper.busy); });
      pickPrimary();
    },
    /** The tab is going away. */
    destroy: function () {
      if (view && view.holder) { view.holder.remove(); }
      view = null;
      state = null;
    }
  });
})(typeof window !== "undefined" ? window : globalThis);
