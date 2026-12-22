/*
 * Setup > After Translating: the project's own steps after a translation run, as one plain step of Setup (owner: the steps
 * were never found: they were the last, closed card of Setup > Languages, below eight other parts). The view model is
 * built by extension/src/screens/tabs/after.ts (AfterState, over afterRunSteps.ts).
 *
 * Parts, in order:
 *   1. A card titled for the task, one sentence of what the page is for, and the automatic run's own line (waiting for the
 *      commit, or how the last automatic run went).
 *   2. The project's steps, three visible lines each: its name, ONE plain sentence of what it does and why, and its status
 *      (off by default; the last result in words). One Details toggle per step holds everything else: its one main button
 *      (Allow Step, then Run Now), the switch, Stop Allowing, Open Log, Edit, Remove, the command and the Python.
 *   3. Add steps: a picker of the ready-made steps with the project's own choice already selected (Saropa Contacts,
 *      saropa.com) and Add Steps; nothing is added or run until that click. Add Your Own Step is a closed form.
 *   4. Where the app's own copy of the translation files is: a closed fold (it is about the app's files, not the steps).
 *
 * Warnings on this page and their fix, in the same card (style guide 7.11):
 *   - a failed read or a list problem: Check Again;
 *   - a step changed since it was allowed: Allow Step on that step;
 *   - the last automatic run failed: Run Now on the step (or Open Commit for a failed Git step) and Open Log;
 *   - a script's Python that is gone or too old: the step's Python list (Details), which is the fix;
 *   - a step change waiting for Save to Project: neutral, with Open Languages, where the save bar is.
 * A step that is simply off is neutral (a choice, not a problem). Every click answers in the card it was made in.
 */
(function (root) {
  "use strict";

  const kit = root.SaropaKit;
  const t = root.SaropaI18n.t;
  const el = kit.el;
  const tp = kit.tp;

  let holder = null;
  let body = null;
  // The last drawn state, so an update that changes nothing (a frame refresh) does not wipe a word being typed.
  let lastKey = null;
  // The ready-made choice picked in the list, kept across a redraw so an unrelated refresh never resets it to the default.
  let pickedPreset = null;

  /** A card with a title; `level` gives its one status marker, none when null (one signal per status, 5.4). */
  function card(title, level, children) {
    const node = el("div", { class: "kit-card lang-card after-card" }, [
      el("h2", { class: "kit-headline-title" }, [el("span", { text: title }), level ? kit.status({ level: level, compact: true }).node : null])
    ].concat(children));
    return level ? kit.statusFrame(node, level) : node;
  }

  /** A subsection's title inside a card. */
  function subheading(key) {
    return el("h3", { class: "lang-sub", text: t(key) });
  }

  /** One result line with its marker, and Open Log when the act left one. */
  function note(n, ctx) {
    if (!n) { return null; }
    return el("p", { class: "lang-note", role: "status" }, [kit.status({ level: n.level, compact: true }).node, el("span", { text: n.line }),
      n.logRef ? kit.button({ copyPath: true, label: t("kit.run.open_log"), kind: "secondary", busyOnClick: false,
        onClick: function () { ctx.openRef(n.logRef); } }) : null]);
  }

  /** The open question's bar, in the card that asked it. */
  function bar(state, asking, ctx) {
    const c = state.confirm;
    return asking && c ? ctx.confirmBar({ id: c.id, text: c.text, label: c.action }) : null;
  }

  /**
   * A step's switch "Run by itself". On -> Off needs no consent (an op). Off -> On uses the step's one-click token when
   * the step can be undone, else asks first with its note (the controller draws the question). Off is the default.
   */
  function autoSwitch(step, state, ctx) {
    const before = step.when === "before";
    const name = t(before ? "after.auto_before_name" : "after.auto_name", { step: step.name });
    const sw = el("button", { type: "button", class: "set-switch", role: "switch", "aria-checked": String(step.auto), "aria-label": name },
      el("span", { class: "set-switch-track", "aria-hidden": "true" }, el("span", { class: "set-switch-thumb" })));
    sw.disabled = Boolean(state.busy);
    kit.listen(sw, "click", "after autoSwitch: sw click", function () {
      // The pressed state is the 100 ms answer; the redraw after the op shows the real value.
      sw.disabled = true;
      // Fix: a refusal, a declined question or an unchanged answer redrew nothing, so the switch stayed disabled for
      // good. The revert enables it again for a retry and says in the card that nothing changed.
      kit.optimisticUnchanged(sw, function () { sw.disabled = Boolean(state.busy); });
      if (step.auto) { ctx.op("afterAuto", { name: step.name, on: false }); }
      else if (step.autoToken) { ctx.confirm(step.autoToken); }
      else { ctx.op("afterAuto", { name: step.name, on: true }); }
    });
    return el("div", { class: "set-setting-head lang-git-row" }, [
      el("span", { class: "lang-git-text" }, [el("span", { text: t(before ? "after.auto_before" : "after.auto") }),
        el("span", { class: "kit-muted", text: t(step.auto ? "after.auto_on" : "after.auto_off") })]),
      el("span", { class: "set-setting-control" }, sw)]);
  }

  /**
   * A project script's Python: a native list of the installs found, the default and Browse, then the version problem
   * (whose fix is this same list). Picking a path asks first in the step's card.
   */
  function pythonRow(step, state, ctx) {
    if (step.kind !== "script" || !step.python) { return null; }
    const pick = el("select", { class: "lang-select", "aria-label": t("after.python_name", { step: step.name }) },
      step.pythons.map(function (o) { return el("option", { value: o.value, text: o.label }); }));
    const chosen = step.pythons.filter(function (o) { return o.selected; })[0];
    pick.value = chosen ? chosen.value : "default";
    pick.disabled = Boolean(state.busy) || (step.asking && Boolean(state.confirm));
    kit.listen(pick, "change", "after pythonRow: pick change", function () {
      const value = pick.value;
      pick.disabled = true;
      // Fix: a refused choice left the list on the new Python and disabled; the revert shows the saved one again.
      kit.optimisticUnchanged(pick, function () {
        pick.value = chosen ? chosen.value : "default";
        pick.disabled = Boolean(state.busy) || (step.asking && Boolean(state.confirm));
      });
      ctx.op("afterPython", { name: step.name, choice: value });
    });
    const p = step.python;
    return [
      // The target of "[the Python list](here:python-STEP)" in the step's status line.
      el("label", { class: "lang-field", dataset: { anchor: "python-" + kit.aid(step.name) } }, [el("span", { text: t("after.python") }), pick]),
      !p.ok ? el("p", { class: "lang-note", role: "status" }, [kit.status({ level: "attention", compact: true }).node,
        el("span", { text: p.problem_text || t("after.python_problem") })]) : null,
      step.requiresPython ? el("p", { class: "kit-muted", text: t("after.python_needs", { requires: step.requiresPython }) }) : null
    ];
  }

  /** When the step runs by itself, and in which folder, as plain text (edited with Edit Step). */
  function whenLine(step) {
    const where = step.cwd ? t("after.in_folder", { folder: step.cwd }) : null;
    return el("p", { class: "kit-muted" }, [t("after.when." + (step.when || "after")), where ? " " + where : null]);
  }

  /**
   * Everything about a step that is not its name, sentence and status, behind ONE toggle (owner: screens are too dense; at
   * most three visible lines per step). Inside: the step's one main button (Allow Step while it is off, else Run Now), its
   * switch, the text actions (Stop Allowing, Edit, Remove, Open Log), then the command, when it runs, the Python and the
   * full note. Open by itself while the step has a Python problem, because that list is the fix for the warning.
   */
  function details(step, state, ctx) {
    const asking = step.asking && Boolean(state.confirm);
    // A step that is off and whose last run failed already shows Allow Step beside its warning (statusLine); a second
    // copy here would repeat the same button in one card (rule 7.11 wants the fix once, in plain view).
    // Fix (code review): a disabled step that CHANGED also gets Allow Step from statusLine, so that case counts too;
    // otherwise the same button showed twice in one card.
    const allowInStatus = !step.enabled && Boolean(step.changed || (step.last && step.last.status !== "done"));
    const main = allowInStatus ? null : !step.enabled
      ? kit.button({ label: t("after.allow"), kind: "secondary", disabled: asking, onClick: function () { ctx.op("afterAllow", { name: step.name }); } })
      : kit.button({ label: t("after.run"), icon: "play", kind: "secondary", disabled: asking,
        onClick: function () { if (step.runToken) { ctx.confirm(step.runToken); } else { ctx.op("afterRun", { name: step.name }); } } });
    // Secondary, not a link: a text link may only be an inline show/hide toggle or a navigation step (style guide 5.2,
    // enforced by style.guards). These actions run something, so they stay visible as secondary buttons inside the fold.
    // `copy`: the button opens a file, so it gets a Copy Path twin.
    const text = function (label, onClick, copy) { return kit.button({ label: label, kind: "secondary", disabled: asking, busyOnClick: false, copyPath: Boolean(copy), onClick: onClick }); };
    const last = step.last;
    const long = step.note && step.note.trim() !== step.about ? step.note : null;
    const pythonBad = Boolean(step.python && !step.python.ok);
    // Style guide 7.17: the header's pill is the step's last-run result in words (the content is buttons and text, not countable).
    const lastFact = !last ? t("after.fact.not_run") : t(last.status === "done" ? "after.fact.last_done" : "after.fact.last_failed");
    const fold = kit.fold({ id: "after.details." + step.name, title: t("after.details"), class: "after-details", fact: lastFact, children: [
      // W11 leftover: Allow Step / Stop Allowing is remembered per PC, not in the project, so the group says "This PC"
      // (style guide 2.9 scope areas). Drawn only when a control of that group is on screen.
      el("div", { class: "kit-actions" }, [step.enabled || main ? el("span", { class: "kit-muted after-scope", text: t("after.scope") }) : null, main,
        step.enabled ? text(t("after.disallow"), function () { ctx.op("afterDisallow", { name: step.name }); }) : null,
        last ? text(t("kit.run.open_log"), function () { ctx.openRef(last.logRef); }, true) : null,
        text(t("after.edit_short"), function () { ctx.op("afterEdit", { name: step.name }); }),
        text(t("after.remove_short"), function () { ctx.op("afterRemove", { name: step.name }); })]),
      // A step that runs only when clicked has no switch; the "when" line below says so.
      step.enabled && step.when !== "manual" ? autoSwitch(step, state, ctx) : null,
      step.irreversible ? el("p", { class: "kit-muted", text: t("after.irreversible") }) : null,
      el("code", { class: "kit-path lang-command", text: step.command }),
      whenLine(step),
      pythonRow(step, state, ctx),
      long ? el("p", { class: "kit-muted", text: long }) : null,
      // The output of a Run Now: the whole output is in the log.
      step.result && step.result.tail && step.result.tail.length ? el("pre", { class: "lang-pre", tabindex: "0", text: step.result.tail.join("\n") }) : null
    ] });
    if (pythonBad) { fold.setOpen(true); }
    return fold.node;
  }

  /**
   * The step's one status line: one marker, then the state and the last result in words. A warning (changed since it was
   * allowed, the last run failed) carries its fix button here, in plain view; a step that is merely off is neutral text.
   */
  function statusLine(step, state, ctx) {
    const asking = step.asking && Boolean(state.confirm);
    const last = step.last;
    const bad = Boolean(step.python && !step.python.ok);
    const failedLast = Boolean(last && last.status !== "done");
    const level = step.changed || bad || failedLast ? "attention" : (last && step.enabled ? "ok" : null);
    // Fix (code review): a step that is off hides its last result (below), so a green marker beside "Not allowed" had
    // nothing to back it; only an enabled step with a finished last run is green.
    const words = [];
    if (step.changed) { words.push(t("after.changed")); }
    else if (!step.enabled) { words.push(t("after.not_allowed")); }
    else { words.push(t(step.auto ? (step.when === "before" ? "after.state_on_before" : "after.state_on") : "after.state_off")); }
    if (bad) { words.push(t("after.python_bad", { ref: kit.aid(step.name) })); }
    // Bug fixed: a step that was NOT enabled and whose last run failed showed the attention marker but its fix (Allow
    // Step) was only inside the Details fold. Allow Step now sits beside the warning for that case too. A bad Python
    // keeps its fix in the Python list, which the Details fold opens by itself; the words here say where it is.
    const fix = step.changed || (!step.enabled && failedLast) ? kit.button({ label: t("after.allow"), kind: "secondary", disabled: asking, onClick: function () { ctx.op("afterAllow", { name: step.name }); } })
      : failedLast && step.enabled ? kit.button({ label: t("after.run"), kind: "secondary", disabled: asking,
        onClick: function () { if (step.runToken) { ctx.confirm(step.runToken); } else { ctx.op("afterRun", { name: step.name }); } } }) : null;
    return el("p", { class: "lang-note" }, [level ? kit.status({ level: level, compact: true }).node : null,
      el("span", { text: words.join(" ") }),
      last && step.enabled ? [" ", el("span", { text: t("after.last", { result: last.result, seconds: Math.round(last.seconds * 10) / 10 }) }), " ", kit.relTime(last.finished)] : null,
      fix]);
  }

  /** One step: three visible lines (name, one sentence, status) and one Details toggle; clicks answer under them. */
  function stepRow(step, state, ctx) {
    const asking = step.asking && Boolean(state.confirm);
    return el("li", { class: "lang-step after-step", dataset: { step: step.name } }, [
      el("div", { class: "lang-row-main" }, [el("span", { class: "lang-name", text: step.name })]),
      el("p", { class: "after-about", text: step.about }),
      statusLine(step, state, ctx),
      details(step, state, ctx),
      bar(state, asking, ctx),
      kit.runSlot("after:" + step.name),
      note(step.result, ctx)
    ]);
  }

  /**
   * The automatic run, drawn only when it failed (it then names its fix: Open Commit for the Git step, Open Log, Run Now
   * on the step). Waiting and success are not drawn: nothing there asks the owner to act.
   */
  function autoLines(a, ctx) {
    const l = a.auto.last;
    if (!l || l.outcome === "done" || a.auto.waiting) { return null; }
    const log = l.logRef ? kit.button({ copyPath: true, label: t("kit.run.open_log"), kind: "secondary", busyOnClick: false,
      onClick: function () { ctx.openRef(l.logRef); } }) : null;
    const head = l.outcome === "git_failed" ? t("after.auto_git_failed")
      : l.outcome === "refused" ? t("after.auto_refused")
        : l.outcome === "not_started" ? t("after.auto_not_started") : t("after.auto_failed");
    const fix = l.outcome === "git_failed" ? kit.button({ label: t("after.open_finish"), kind: "secondary", busyOnClick: false,
      onClick: function () { ctx.send({ type: "switchTab", tab: "finish" }); } }) : null;
    const next = l.outcome === "failed" || l.outcome === "not_started" ? (log ? "after.auto_fix" : "after.auto_fix_no_log")
      : l.outcome === "refused" ? "after.auto_refused_fix" : null;
    return el("div", { class: "lang-defaults" }, [
      el("p", { class: "lang-note", role: "status" }, [kit.status({ level: "attention", compact: true }).node,
        el("span", { text: head }), " ", kit.relTime(l.at), fix, log]),
      l.lines.map(function (line) { return el("p", { class: "kit-muted", text: line }); }),
      next ? el("p", { class: "kit-muted", text: t(next) }) : null
    ]);
  }

  /** One labeled field of the step form (the label is the field's accessible name too). */
  function field(label, control) {
    control.setAttribute("aria-label", label);
    return el("label", { class: "lang-field" }, [el("span", { text: label }), control]);
  }

  /**
   * The Add or Edit Step form: a command line, or a Python script in the project with its inputs one per line, the Python
   * version it needs, a working folder and when it runs. Closed until opened (open while editing or holding typed values).
   * Choose Script… picks the file inside the project; what was typed is sent along so it stays.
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
      return el("option", { value: k, text: t("after.kind." + k) });
    }));
    kind.value = d.kind;
    const name = input(d.name, 80);
    const command = input(d.command, 2000);
    const script = input(d.script, 500);
    const args = el("textarea", { class: "lang-input lang-area", rows: "3" });
    args.value = d.args || "";
    const requires = input(d.requires, 40);
    requires.setAttribute("placeholder", t("after.requires_hint"));
    const cwd = input(d.cwd, 500);
    const when = el("select", { class: "lang-select" }, ["after", "before_commit", "before", "check", "manual"].map(function (w) {
      return el("option", { value: w, text: t("after.when_pick." + w) });
    }));
    when.value = d.when || "after";
    const box = el("input", { type: "checkbox" });
    box.checked = Boolean(d.irreversible);
    // Everything typed, as the controller keeps it (a pick or a refusal never loses it).
    const values = function () {
      return { kind: kind.value, name: name.value, command: command.value, script: script.value, args: args.value, cwd: cwd.value,
        requires: requires.value, when: when.value, irreversible: box.checked, editing: d.editing };
    };
    const commandPart = el("div", { class: "lang-form-part" }, field(t("after.add_command"), command));
    const pickScript = a.canPick ? kit.button({ label: t("after.choose_script"), kind: "secondary", busyOnClick: false,
      onClick: function () { ctx.op("afterPickScript", { draft: values() }); } }) : null;
    const scriptPart = el("div", { class: "lang-form-part" }, [
      el("div", { class: "lang-field-row" }, [field(t("after.script"), script), pickScript]),
      field(t("after.inputs"), args),
      field(t("after.requires"), requires),
      el("p", { class: "kit-muted", text: t("after.script_about") })]);
    // Only the fields of the chosen kind are shown; switching keeps what was typed in the other.
    const showKind = function () {
      commandPart.hidden = kind.value !== "command";
      scriptPart.hidden = kind.value !== "script";
    };
    kit.listen(kind, "change", "after showKind: kind change", showKind);
    showKind();
    const editing = Boolean(d.editing);
    const typed = Boolean(a.draft);
    // The form is not countable: its pill names the one fact that matters, which step is being edited, else that a draft is typed or empty.
    const formFact = editing ? t("after.fact.editing", { step: String(d.editing) }) : t(typed ? "after.fact.draft" : "after.fact.new");
    const form = kit.fold({ id: "after.add", title: t(editing ? "after.edit_title" : "after.add_title"),
      class: "lang-add", open: typed, fact: formFact, children: [
        el("p", { class: "kit-muted", text: t("after.add_about") }),
        field(t("after.add_name"), name),
        field(t("after.kind"), kind),
        commandPart, scriptPart,
        field(t("after.cwd"), cwd),
        field(t("after.when"), when),
        el("label", { class: "lang-tick" }, [box, el("span", { text: t("after.add_irreversible") })]),
        el("div", { class: "kit-actions" }, [
          kit.button({ label: t(editing ? "after.save" : "after.add"), kind: "secondary", disabled: Boolean(state.busy),
            onClick: function () { ctx.op("afterAdd", values()); } }),
          // Cancel an Edit, or clear a half-typed step; nothing is written either way.
          typed ? kit.button({ label: t(editing ? "after.cancel_edit" : "after.clear"), kind: "secondary", busyOnClick: false,
            onClick: function () { ctx.op("afterEditCancel"); } }) : null])
      ] });
    // Edit, a pick or a refusal keeps values in the form: it is opened even if it was closed by hand before.
    if (typed) { form.setOpen(true); }
    return form.node;
  }

  /**
   * The ready-made steps: a picker with the project's own choice already selected (a project the tool recognizes), and Add
   * Steps. Adding only lists the steps; each stays off until the owner allows it. With nothing recognized and nothing to
   * choose from, the picker starts empty and Add Steps waits for a choice. Null when every ready-made set is already added.
   */
  function presetPicker(state, ctx, primary) {
    const a = state.afterRun;
    const open = a.presets.filter(function (p) { return !p.added; });
    if (!open.length) { return null; }
    const suggested = open.filter(function (p) { return p.suggested; })[0];
    // The choice kept in this window wins while it is still offered; else the recognized project's set; else none.
    const kept = open.filter(function (p) { return p.id === pickedPreset; })[0];
    const chosen = kept || suggested || null;
    const options = (chosen ? [] : [el("option", { value: "", text: t("after.preset_none") })]).concat(open.map(function (p) {
      return el("option", { value: p.id, text: p.suggested ? t("after.preset_found", { name: p.name }) : p.name });
    }));
    const pick = el("select", { class: "lang-select", "aria-label": t("after.preset_pick") }, options);
    pick.value = chosen ? chosen.id : "";
    // The tab's one blue button, only while there is no step yet and a choice is ready; an open question takes it over.
    const go = kit.button({ label: t("after.preset_add"), kind: primary && chosen && !asking(state) ? "primary" : "secondary",
      // Owner ruling: an open question on a step never greys this sibling button (it only gives up the blue look).
      disabled: !chosen, onClick: function () { ctx.op("afterAddPreset", { id: pick.value }); } });
    kit.listen(pick, "change", "after presetPicker: pick change", function () {
      pickedPreset = pick.value || null;
      // Add Steps waits for a choice: the placeholder is not a set of steps.
      go.disabled = !pick.value;
    });
    return el("div", { class: "after-presets" }, [
      el("p", { class: "kit-muted", text: t(suggested ? "after.preset_about_found" : "after.preset_about") }),
      // The target of "[the list below](here:after-preset-pick)" in the line above.
      el("div", { class: "lang-field-row", dataset: { anchor: "after-preset-pick" } }, [el("label", { class: "lang-field" }, [el("span", { text: t("after.preset_pick") }), pick]), go]),
      el("p", { class: "kit-muted", text: t("after.preset_off") })
    ]);
  }

  /** True while any open question is drawn: the tab's one blue button then steps down (style guide 5.2). */
  function asking(state) {
    return Boolean(state.confirm);
  }

  /**
   * Where the app's own copy of the translation files is (owner report, contacts: the app reads assets/l10n, which the
   * update step merges from lib/l10n). Found by the tool; a list per set offers the folders found, None and Find It
   * Automatically, and Choose App File… names one the tool did not find. A closed fold: it is about the app's files.
   */
  function appFilesPart(state, ctx) {
    const a = state.afterRun;
    const v = a && a.appFiles;
    if (!v) { return null; }
    const how = { found: "after.app.found", chosen: "after.app.chosen", "default": "after.app.default" };
    const rows = v.choices.map(function (c) {
      const pick = el("select", { class: "lang-select", "aria-label": t("after.app.pick", { folder: c.translation }) },
        c.options.map(function (o) { return el("option", { value: o.value, text: o.label }); }).concat([
          el("option", { value: "none", text: t("after.app.none_option") }),
          el("option", { value: "auto", text: t("after.app.auto_option") })]));
      // The list shows what is used now: the copy's pattern, or None when the owner said the app has no copy.
      pick.value = c.app === null ? "none" : (c.options[0] ? c.options[0].value : "none");
      pick.disabled = Boolean(state.busy);
      kit.listen(pick, "change", "after appFilesPart: pick change", function () {
        const value = pick.value;
        pick.disabled = true;
        // Fix: a refused choice left the list on the new folder and disabled; the revert shows the saved one again.
        kit.optimisticUnchanged(pick, function () {
          pick.value = c.app === null ? "none" : (c.options[0] ? c.options[0].value : "none");
          pick.disabled = Boolean(state.busy);
        });
        ctx.op("afterAppFiles", { resource: c.resource, value: value });
      });
      // With several folders found, the one shown could not be confirmed: picking the already selected entry sends no
      // change event, so it stayed a default for good. This button keeps the folder shown.
      const keep = c.how === "default" && c.app !== null && c.options[0] ? kit.button({ label: t("after.app.keep"), kind: "secondary",
        disabled: Boolean(state.busy), onClick: function () { ctx.op("afterAppFiles", { resource: c.resource, value: pick.value }); } }) : null;
      return el("div", { class: "lang-app-row" }, [
        el("label", { class: "lang-field" }, [el("span", { text: t("after.app.label", { folder: c.translation }) }), pick]),
        el("span", { class: "kit-muted", text: t(how[c.how] || "after.app.found") }),
        keep]);
    });
    // A picked file that fits several sets of translation files: one button per set, in place (no pop-up).
    const which = v.ask ? el("div", { class: "lang-app-ask" }, [
      el("p", { text: t("after.app.which", { folder: v.ask.folder }) }),
      el("div", { class: "kit-actions" }, v.ask.sets.map(function (s) {
        return kit.button({ label: t("after.app.which_set", { folder: s.translation }), kind: "secondary",
          disabled: Boolean(state.busy), onClick: function () { ctx.op("afterAppFilesSet", { resource: s.resource }); } });
      }).concat([kit.button({ label: t("after.app.which_cancel"), kind: "secondary", busyOnClick: false,
        onClick: function () { ctx.op("afterAppFilesSetCancel"); } })]))]) : null;
    return el("div", { class: "lang-app" }, [
      subheading("after.app.title"),
      v.none ? el("p", { class: "kit-muted", text: t("after.app.none") }) : null,
      rows,
      which,
      a.canPick ? el("div", { class: "kit-actions" }, kit.button({ label: t("after.app.choose"), kind: "secondary", icon: "folder-opened",
        disabled: Boolean(state.busy), onClick: function () { ctx.op("afterAppFilesPick"); } })) : null
    ]);
  }

  /** The steps card: every part above, with its one marker when something on it needs the owner. */
  function stepsCard(state, ctx) {
    const a = state.afterRun;
    const name = state.project || t("after.project_unknown");
    if (a.state === "loading") { return card(t("after.title", { project: name }), null, [kit.skeleton("list", 2)]); }
    const recheck = el("div", { class: "kit-actions" }, kit.button({ label: t("after.recheck"), kind: "secondary",
      onClick: function () { ctx.op("afterRecheck"); } }));
    const failed = a.state === "failed" || a.error ? kit.failure({ line: (a.error && a.error.line) || t("after.failed"),
      // No log to open when the read left none, so the sentence must not point at one.
      fix: t(a.error && a.error.logRef ? "after.failed_fix" : "after.failed_fix_no_log"),
      retry: { label: t("after.recheck"), onClick: function () { ctx.op("afterRecheck"); } },
      onOpenLog: a.error && a.error.logRef ? function () { ctx.openRef(a.error.logRef); } : null }) : null;
    const warn = Boolean(failed) || Boolean(a.listError)
      || Boolean(a.auto.last && ["failed", "refused", "git_failed", "not_started"].indexOf(a.auto.last.outcome) >= 0)
      || a.steps.some(function (s) { return s.changed || (s.python && !s.python.ok); });
    const empty = a.state === "ready" && !a.listError && !a.steps.length;
    // Owner: at most six visible controls before any toggle is opened. Steps show one toggle each; adding steps is one
    // toggle (open by itself while there is no step, since adding is then the only thing to do); the log folder and the
    // app's files share one "More" toggle.
    // The pill counts the ready-made sets still offered (0 once every set is added), so a closed header says what is inside.
    const offered = (a.presets || []).filter(function (p) { return !p.added; }).length;
    const add = kit.fold({ id: "after.addsteps", title: t("after.add_steps_title"), class: "after-add", open: empty,
      count: offered, countLabel: kit.tp("after.count.presets", offered), children: [
      presetPicker(state, ctx, empty),
      addForm(state, ctx)
    ] });
    if (empty || a.draft) { add.setOpen(true); }
    // The pill counts what is inside: the log folder line (1) plus one row per set of the app's translation files.
    const moreCount = (a.logFolder ? 1 : 0) + (a.appFiles && a.appFiles.choices ? a.appFiles.choices.length : 0);
    const more = a.logFolder || a.appFiles ? kit.fold({ id: "after.more", title: t("after.more"), class: "after-more",
      open: Boolean(a.appFiles && a.appFiles.ask), count: moreCount, countLabel: kit.tp("after.count.items", moreCount), children: [
      a.logFolder ? el("p", { class: "kit-muted" }, [t(a.approved ? "after.logs" : "after.logs_tool"), " ",
        el("code", { class: "kit-path", text: a.logFolder }),
        // The folder is text only unless this window can open it; then Open Log Folder shows it. Secondary, not a link: it
        // opens a folder rather than toggling or navigating a tab, which is all a link may do (style guide 5.2).
        a.canOpenLogs ? [" ", kit.button({ label: t("after.open_logs"), kind: "secondary", icon: "folder-opened", busyOnClick: false,
          copyPath: function () { ctx.op("afterCopyLogs"); },
          onClick: function () { ctx.op("afterOpenLogs"); } })] : null]) : null,
      appFilesPart(state, ctx)
    ] }) : null;
    return card(t("after.title", { project: name }), warn ? "attention" : null, [
      failed,
      a.listError ? [note({ level: "attention", line: a.listError.reason }, ctx),
        a.listError.detail ? el("p", { class: "kit-muted", text: a.listError.detail }) : null, recheck] : null,
      autoLines(a, ctx),
      a.steps.length ? el("ul", { class: "lang-list lang-steps" }, a.steps.map(function (s) { return stepRow(s, state, ctx); })) : null,
      // No step yet: say so; the open Add steps part below holds the way to get one.
      empty ? el("p", { text: t("after.none") }) : null,
      // Neutral: Save to Project (the save bar on Languages) puts a step change into the project's own settings file.
      a.unsaved ? el("p", { class: "kit-muted" }, [el("span", { text: t("after.unsaved") }),
        kit.button({ label: t("after.open_languages"), kind: "secondary", icon: "arrow-right", busyOnClick: false,
          onClick: function () { ctx.op("openLanguages"); } })]) : null,
      bar(state, a.asking, ctx),
      kit.runSlot("afterRun"),
      note(a.result, ctx),
      add.node,
      more ? more.node : null
    ]);
  }

  /** Python or the tool is missing: the same unavailable card as every tab, with its one fix button. */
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

  root.SaropaScreen.register("after", {
    /** Called once: the tab's region. */
    mount: function (node) {
      holder = el("div", { class: "kit-tab lang after-tab", role: "region", "aria-label": t("after.aria") });
      body = el("div", { class: "lang-body" });
      holder.appendChild(body);
      node.appendChild(holder);
    },

    /** A new state: redrawn whole, but only when it changed, so an unrelated refresh never wipes a word being typed. */
    update: function (state, ctx) {
      if (!body) { return; }
      const key = JSON.stringify(state);
      if (key === lastKey) { return; }
      lastKey = key;
      body.replaceChildren();
      kit.append(body, state.view === "unavailable" ? [unavailableCard(state, ctx)] : [stepsCard(state, ctx)]);
    },

    /** The tab is going away. */
    destroy: function () {
      if (holder) { holder.remove(); }
      holder = body = null;
      lastKey = null;
      pickedPreset = null;
    }
  });
})(typeof window !== "undefined" ? window : globalThis);
