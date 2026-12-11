/*
 * The frame every editor screen shares (plan 7): the header, the tabs and the run bar, above the
 * tab panels. Built once per screen and then updated in place; a tab switch only hides one panel
 * and shows another, so nothing on the page is redrawn.
 *
 *   Saropa Translate · Audit                       my_app · Checked 2 min ago  (refresh)
 *   [ Overview ]  Problems 162   Reports
 *   my_app · (spinner) Reading German translations (3 of 8) · 0:41   (the activity line, in the header)
 *   (spinner) Checking German · 3 of 8  [=====-----] 38%  Elapsed 0:41        [Stop]
 *
 * A translation run also shows its speed and expected end ("240 words a minute · ends about 4:12 PM",
 * "Measuring speed..." until there is enough to measure) and a Pause button. A paused run gets its own
 * bar (frame.paused) with Resume and Stop, kept apart from the run bar so other runs never hide it:
 *
 *   (pause) Paused: Translating Urdu  [=======---] 82%  Elapsed 3:14:12      [Resume] [Stop]
 *
 * A translation run or redo of the Translate screen (a panel run) is the exception: while it goes or waits paused the
 * sidebar's Translate section shows it with its controls (extension/src/sidebar.ts), and the page draws no bar for it,
 * so the page does not shift as the run starts, pauses and ends. Its ended summary still shows in the panel's slot.
 *
 *   const frame = SaropaFrame.create(node, {section, tabs, active, frame,
 *     onSwitch(tab), onRefresh(), onStop(runId), onPause(runId, at), onKeepGoing(runId), onResume(runId), onOpenLog(runId), onFix(fix),
 *     onFixToken(tab, token)});
 *   frame.panel(tab)     the panel node a tab mounts into
 *   frame.activate(tab)  show a tab (also on its click and arrow keys)
 *   frame.setFrame(f)    header freshness, tab counts, run bar
 *   frame.syncWarnings() show or hide the header's Expand All button after a redraw
 *   frame.destroy()
 *
 * The project shown is the folder open in the window; it is text, never a control (plan 4, 7).
 */
(function (root) {
  "use strict";

  const t = root.SaropaI18n.t;
  const kit = root.SaropaKit;
  const el = kit.el;
  // The relative times in the header and tabs are rewritten on this tick ("just now" -> "1 min ago").
  const TIME_TICK_MS = 30 * 1000;
  // The run bar's elapsed time moves each second while a run is going.
  const RUN_TICK_MS = 1000;
  // Tabs that show the out-of-date window sentence and Reload Window in their own critical block (plan 4.7b): the
  // header's line hides while one of them is shown, so the fact is said once.
  const OWN_OUTDATED = ["problems"];

  /** Build the frame into container; see the usage note at the top. */
  function create(container, options) {
    const o = options || {};
    const tabs = {};
    let order = [];
    let active = null;
    let current = null;
    let dismissed = null;
    let lastPhase = null;
    let runTimer = null;
    let refreshing = false;
    // The activity line's tick (time spent on the running check) and the frame it was last painted from.
    let checkTimer = null;
    let headFrame = null;

    // ------------------------------------------------------------ header
    const freshness = el("span", { class: "screen-fresh" });
    // What the header shows now (shape, words, words node), so a progress tick can rewrite the words only.
    let freshShape = null;
    let freshWords = null;
    let freshWordsNode = null;
    const project = el("span", { class: "screen-project" });
    // The out-of-date window warning (frame.outdated) with its fix; filled only while it holds.
    const outdatedBox = el("div", { class: "screen-outdated", role: "alert", hidden: true });
    let outdatedShape = "";
    // The self-update card (frame.update): the sentence with its buttons; filled only while there is one.
    const updateBox = el("div", { class: "screen-outdated", role: "status", hidden: true });
    let updateShape = "";
    const refresh = kit.iconButton("refresh", t("kit.header.refresh"), function () {
      // The icon turns at once (the click is seen) and stops when the next frame says the check began or ended.
      refreshing = true;
      refresh.classList.add("is-busy");
      refresh.setAttribute("aria-busy", "true");
      if (o.onRefresh) { o.onRefresh(); }
    }, { class: "screen-refresh" });
    // Expand All (plan 7, renamed from Open Warnings): opens every closed section of the shown tab;
    // hidden with none. Nothing opens by itself on a warning any more (plan 5.3), so the header opens all.
    // Drawn as VS Code's own Expand All toolbar icon beside Refresh (style guide 5.2): a boxed text button
    // in the header was one more bordered button competing with the tab's one primary action.
    const openWarnings = kit.iconButton("expand-all", t("kit.header.expand_all"), function () { openWarningSections(); },
      { class: "screen-open-warnings" });
    // The tooltip says what the click does; the accessible name stays the short label "Expand All".
    openWarnings.setAttribute("title", t("kit.header.expand_all_hint"));
    openWarnings.hidden = true;
    const title = el("h1", { class: "screen-title" }, [
      el("span", { class: "screen-brand", text: t("kit.brand") }),
      el("span", { class: "screen-sep", "aria-hidden": "true", text: "·" }),
      el("span", { class: "screen-section", text: t("kit.section." + o.section) })
    ]);
    const where = el("div", { class: "screen-where" }, [project, el("span", { class: "screen-sep", "aria-hidden": "true", text: "·" }), freshness, refresh, openWarnings]);
    const tablist = el("div", { class: "screen-tabs", role: "tablist", "aria-label": t("kit.tabs.label", { section: t("kit.section." + o.section) }) });
    const header = el("header", { class: "screen-head" }, [el("div", { class: "screen-head-row" }, [title, where]), outdatedBox, updateBox, tablist]);

    // ------------------------------------------------------------ run bar
    const runIcon = el("span", { class: "run-icon" });
    const runLabel = el("span", { class: "run-label" });
    const runItem = el("span", { class: "run-item" });
    const runBar = kit.bar();
    const runElapsed = el("span", { class: "run-elapsed" });
    // Speed and expected end of a translation run (owner ruling: an ETA is wanted), muted like Elapsed.
    const runPace = el("span", { class: "run-elapsed run-pace", hidden: true });
    // W7 (the run panel): when a translation run started, on the 12-hour clock, so the expected end reads against it.
    const runStarted = el("span", { class: "run-started", hidden: true });
    const runLog = el("span", { class: "run-log", hidden: true });
    // The newest output lines of a run that shows its output live (run.output: an after-translation step), while it
    // runs (UI plan 9.6: the output streams into the step's card). Focusable, so a keyboard can scroll it.
    const runOutput = el("pre", { class: "run-output", tabindex: "0", "aria-label": t("kit.run.output"), hidden: true });
    // The run id whose Pause was clicked: "Pausing..." shows at once and stays until the run's own state
    // says so (a progress frame sent before the click arrived must not flip the button back).
    let pauseClicked = null;
    // The run's refusal count when each Pause button was clicked: a higher count later means the host
    // refused that click, so the click-time "Pausing..." is dropped (fix: it stayed until the run ended).
    let pauseClickedRefused = 0;
    let languageClickedRefused = 0;
    const runPause = kit.button({ label: t("kit.run.pause"), icon: "debug-pause", busyOnClick: false, onClick: function () {
      if (!current || !current.run) { return; }
      pauseClicked = current.run.id;
      pauseClickedRefused = current.run.pauseRefused || 0;
      paintPause(current.run);
      paintPace();
      if (o.onPause) { o.onPause(current.run.id); }
    } });
    // Pause After This Language (a run over several languages): the run finishes the language under way, then
    // pauses before the next; the paused bar and Resume are those of Pause. Pause itself stays, to stop sooner.
    let languageClicked = null;
    const runPauseLanguage = kit.button({ label: t("kit.run.pause_language"), icon: "debug-step-over", busyOnClick: false,
      onClick: function () {
        if (!current || !current.run) { return; }
        languageClicked = current.run.id;
        languageClickedRefused = current.run.pauseRefused || 0;
        // Asked again after Keep Going: the earlier take-back no longer stands.
        keepClicked = null;
        paintPause(current.run);
        paintPace();
        if (o.onPause) { o.onPause(current.run.id, "language"); }
      } });
    // Keep Going, beside "Pausing After This Language...": takes the request back, so the run goes on past
    // the language under way. Shown at once (the clicked run id) until the run's own state agrees or the host
    // refuses; if the run had already paused, the paused bar with Resume is drawn instead.
    let keepClicked = null;
    let keepClickedRefused = 0;
    const runKeepGoing = kit.button({ label: t("kit.run.keep_going"), icon: "debug-continue", busyOnClick: false,
      onClick: function () {
        if (!current || !current.run) { return; }
        keepClicked = current.run.id;
        keepClickedRefused = current.run.pauseRefused || 0;
        languageClicked = null;
        paintPause(current.run);
        paintPace();
        if (o.onKeepGoing) { o.onKeepGoing(current.run.id); }
      } });
    const runStop = kit.button({ label: t("kit.run.stop"), icon: "debug-stop", busyOnClick: false, onClick: function () {
      if (!current || !current.run) { return; }
      // "Stopping..." shows at once; the run's end turns the bar into its summary.
      runStop.disabled = true;
      runStop.querySelectorAll(".btn-label")[0].textContent = t("kit.run.stopping");
      if (o.onStop) { o.onStop(current.run.id); }
    } });
    const runOpenLog = kit.button({ label: t("kit.run.open_log"), icon: "go-to-file", busyOnClick: false, onClick: function () {
      if (current && current.run && o.onOpenLog) { o.onOpenLog(current.run.id); }
    } });
    const runDismiss = kit.iconButton("close", t("kit.run.dismiss"), function () {
      // The summary goes away for this run only; the next run shows the bar again.
      dismissed = current && current.run ? current.run.id : null;
      runBox.hidden = true;
    }, { class: "run-dismiss" });
    // The button that clears a failed run's cause (frame.run.fix); filled when a run brings one.
    const runFix = el("span", { class: "run-fix", hidden: true });
    // The same button alone, for a run whose tab words the result itself: only the fix is added to its card.
    const lone = el("div", { class: "kit-actions run-fix-only", hidden: true });
    const runBox = el("div", { class: "run-bar", hidden: true }, [
      el("div", { class: "run-main" }, [runIcon, el("div", { class: "run-words" }, [runLabel, runItem])]),
      el("div", { class: "run-progress" }, [runBar.node, runStarted, runElapsed, runPace]),
      runOutput,
      runLog,
      el("div", { class: "run-actions" }, [runPause, runPauseLanguage, runKeepGoing, runStop, runFix, runOpenLog, runDismiss])
    ]);

    // ------------------------------------------------------------ paused bar
    // One container, one signal: the box's attention border and the pause icon; Resume is the fix in the
    // same card (style guide 7.11), Stop ends the paused run for good (texts already written stay).
    const pausedLabel = el("span", { class: "run-label" });
    const pausedCount = kit.bar();
    const pausedElapsed = el("span", { class: "run-elapsed" });
    const pausedNote = el("p", { class: "run-note" });
    // The paused run whose Resume was clicked, and the refusal count it had then: "Resuming..." shows until
    // the run goes or a new refusal (a higher noticeSeq) arrives.
    let resumeClicked = null;
    let resumeSeq = 0;
    const pausedResume = kit.button({ label: t("kit.run.resume"), icon: "debug-continue", kind: "action", busyOnClick: false,
      onClick: function () {
        const p = current && current.paused;
        if (!p) { return; }
        // "Resuming..." at once; the next frame shows the run going (or the paused bar with the reason).
        resumeClicked = p.id;
        resumeSeq = p.noticeSeq || 0;
        paintPaused(p);
        if (o.onResume) { o.onResume(p.id); }
      } });
    const pausedStop = kit.button({ label: t("kit.run.stop"), icon: "debug-stop", busyOnClick: false, onClick: function () {
      const p = current && current.paused;
      if (!p) { return; }
      pausedStop.disabled = true;
      if (o.onStop) { o.onStop(p.id); }
    } });
    // The button that goes with a refused Resume's line (UX redesign W6: Show It opens the model run in the way), so
    // the refusal names its fix in the same bar (style guide 7.11). Empty while no refusal carries one.
    const pausedFix = el("span", { class: "run-paused-fix", hidden: true });
    const pausedBox = el("div", { class: "run-paused", hidden: true }, [
      el("div", { class: "run-main" }, [kit.icon("debug-pause"), el("div", { class: "run-words" }, [pausedLabel])]),
      el("div", { class: "run-progress" }, [pausedCount.node, pausedElapsed]),
      pausedNote,
      el("div", { class: "run-actions" }, [pausedResume, pausedStop, pausedFix])
    ]);
    // Phase changes (started, finished) are announced once; progress ticks are not (too chatty).
    const live = el("div", { class: "sr-only", role: "status", "aria-live": "polite" });

    const body = el("main", { class: "screen-body" });
    const screen = el("div", { class: "screen", dataset: { section: o.section } }, [header, runBox, pausedBox, body, live]);
    // Opening or closing a section or group shows or hides a card's own copy of the run bar's button.
    // "toggle" does not bubble, so it is caught on the way down.
    screen.addEventListener("toggle", function () { hideTwin(current && current.run); }, true);
    screen.addEventListener("click", function () { hideTwin(current && current.run); });
    container.replaceChildren(screen);

    // ------------------------------------------------------------ tabs

    /** Make one tab button and its panel (once per tab id). */
    function makeTab(spec) {
      const counter = kit.count(spec.count);
      const label = el("span", { class: "screen-tab-label", text: spec.label });
      const button = el("button", { type: "button", role: "tab", class: "screen-tab", id: "tab-" + spec.id,
        "aria-controls": "panel-" + spec.id, "aria-selected": "false", tabindex: "-1", dataset: { tab: spec.id } },
        [label, el("span", { class: "screen-tab-badge" }, counter.node)]);
      button.addEventListener("click", function () { activate(spec.id, true); });
      button.addEventListener("keydown", function (event) {
        const moved = kit.roveKeys(event, tablist, "button.screen-tab");
        // Tabs follow focus (the WAI tabs pattern): moving with the arrows also opens the tab.
        if (moved) { activate(moved.getAttribute("data-tab"), true); }
      });
      const panel = el("section", { class: "screen-panel", role: "tabpanel", id: "panel-" + spec.id,
        "aria-labelledby": "tab-" + spec.id, tabindex: "0", hidden: true, dataset: { tab: spec.id } });
      body.appendChild(panel);
      tablist.appendChild(button);
      return { id: spec.id, button: button, label: label, counter: counter, panel: panel, mark: null };
    }

    /**
     * Set one tab's count: a badge only for a number above zero (a number that asks for attention). `tip` names the
     * number's unit ("110 broken texts", plan 4.7b) and becomes the tooltip, with the status word after it.
     */
    function setCount(tab, value, level, tip) {
      const has = typeof value === "number" && value > 0;
      tab.counter.set(has ? value : null);
      tab.button.classList.toggle("has-count", has);
      tab.counter.node.parentNode.hidden = !has;
      // Plan 5.4 (one marker per fact): the badge is VS Code's plain count, with no status edge or icon;
      // the tab's headline carries the level. The word stays in the tooltip and the accessible name, so
      // the level is still told to a screen reader. A number that asks for attention is "attention".
      const state = has ? kit.level(level) || "attention" : null;
      // Fix: an older redraw may have left a status edge or icon on the badge; both are taken off.
      kit.statusFrame(tab.counter.node.parentNode, null);
      if (tab.mark) { tab.mark.remove(); tab.mark = null; }
      const word = state ? t("kit.status." + state) : "";
      // The unit first, so two badges in different units (texts, issues) never read as one count.
      tab.button.setAttribute("title", has && tip ? tip + (word ? " · " + word : "") : word);
      // A screen reader hears the unit too ("Problems, 110 broken texts"), not only "needs attention".
      tab.button.setAttribute("aria-label", has
        ? (tip ? tab.label.textContent + ", " + tip : kit.tp("kit.tabs.with_count", value, { label: tab.label.textContent }))
          + (state === "attention" ? "" : ", " + word)
        : tab.label.textContent);
    }

    /** Add, relabel and order the tabs from init. */
    function setTabs(list) {
      order = (list || []).map(function (spec) {
        const tab = tabs[spec.id] || (tabs[spec.id] = makeTab(spec));
        tab.label.textContent = spec.label;
        setCount(tab, spec.count, spec.level);
        tablist.appendChild(tab.button);
        return spec.id;
      });
    }

    /**
     * Show a tab: the button is selected and the only Tab stop of the row; its panel shows; the
     * others hide (their content stays, so going back is instant). byUser tells the host to send
     * switchTab; an activate message from the extension does not echo back.
     */
    function activate(id, byUser) {
      if (!tabs[id]) { return; }
      const changed = active !== id;
      active = id;
      order.forEach(function (other) {
        const tab = tabs[other];
        const on = other === id;
        tab.button.setAttribute("aria-selected", String(on));
        tab.button.setAttribute("tabindex", on ? "0" : "-1");
        tab.button.classList.toggle("is-active", on);
        tab.panel.hidden = !on;
      });
      if (o.onActivate) { o.onActivate(id, Boolean(byUser) && changed); }
      // A tab switch draws the run again: the bar of a run with an anchor belongs to that tab's card.
      if (changed && current) {
        paintRun(current.run);
        paintPaused(current.paused);
        placeRun();
      }
      // A tab switch shows or hides the card's own copy of the run bar's button.
      hideTwin(current && current.run);
      // The button speaks for the shown tab only, so a tab switch decides it again.
      syncWarnings();
      // The out-of-date line steps aside on a tab that shows it in its own block, and comes back on the others.
      syncOutdated();
    }

    // ------------------------------------------------------------ closed warnings

    /** The shown tab's closed sections: all of them, since the header button is Expand All. */
    function warningSections() {
      return active && tabs[active] ? kit.closedSections(tabs[active].panel) : [];
    }

    /** Show the button only while there is something for it to open. */
    function syncWarnings() {
      openWarnings.hidden = !warningSections().length;
    }

    /**
     * Open them all. The button then hides, so the keyboard goes to the first opened header instead of
     * falling back to the page, and a screen reader is told how many opened.
     */
    function openWarningSections() {
      const list = warningSections();
      list.forEach(function (section) { section.open(); });
      if (list.length) {
        kit.settleMarkers(tabs[active].panel);
        live.textContent = kit.tp("kit.header.sections_opened", list.length);
        list[0].head.focus();
      }
      syncWarnings();
    }

    // ------------------------------------------------------------ freshness

    /**
     * The words of a running check: step, done of total when counted, and the time spent so far (never an
     * estimate). The same line the status bar shows (extension/src/activity.ts).
     * Fix (owner: "doesn't make any sense"): the step was prefixed "Checking:", giving "Checking: Reading ...".
     * The step already says what happens, and the spinner says it is under way.
     */
    function activityWords(f) {
      const busy = f.rechecking;
      const counted = busy.total !== undefined && busy.total !== null;
      const step = busy.label || "";
      const words = counted
        ? t("kit.header.activity_count", { step: step, done: kit.number(busy.done || 0), total: kit.number(busy.total) })
        : step;
      const time = busy.since ? kit.elapsed(busy.since) : null;
      return time ? t("kit.header.activity_time", { activity: words, time: time }) : words;
    }

    /** Rewrite the running check's words in place; the spinner and time node stay. */
    function tickActivity() {
      if (!headFrame || !headFrame.rechecking || !freshWordsNode) { return; }
      freshWords = activityWords(headFrame);
      freshWordsNode.textContent = freshWords;
    }

    /** Tick only while a check with a known start runs, so an idle screen keeps no timer. */
    function setCheckTimer(on) {
      if (on && checkTimer === null && typeof root.setInterval === "function") {
        checkTimer = root.setInterval(tickActivity, RUN_TICK_MS);
      } else if (!on && checkTimer !== null) {
        root.clearInterval(checkTimer);
        checkTimer = null;
      }
    }

    /** One button of the failure line: an in-place fix goes out as the shown tab's one-click token. */
    function headFix(fix) {
      if (fix.token) {
        return kit.fixButton(fix, { confirm: function (token) { if (o.onFixToken) { o.onFixToken(active, token); } } });
      }
      return kit.button({ label: fix.label, busyOnClick: false, onClick: function () { if (o.onFix) { o.onFix(fix); } } });
    }

    /**
     * The end of a check that failed: which one, when, and its fix in the same line (style guide 7.11): the
     * cause's button, else its sentence and Try Again; Open Log whenever a log was written.
     */
    function failedNodes(failed) {
      const line = el("span", { class: "screen-failed", role: "alert" }, [kit.icon("error", { tone: "bad" }),
        el("span", { text: t("kit.header.failed", { name: failed.name || "" }) })]);
      const nodes = [line, kit.relTime(failed.at, "kit.header.failed_at")];
      if (failed.help) { nodes.push(el("span", { class: "screen-failed-help", text: failed.help })); }
      nodes.push(failed.fix ? headFix(failed.fix)
        : kit.button({ label: t("kit.header.try_again"), icon: "refresh", busyOnClick: false,
          onClick: function () { if (o.onRefresh) { o.onRefresh(); } } }));
      if (failed.log) { nodes.push(headFix(failed.log)); }
      return nodes;
    }

    /** The header's activity line: the running step (counts, time spent), failed with its fix, checked when, or not yet. */
    function paintFreshness(f) {
      headFrame = f;
      setCheckTimer(Boolean(f && f.rechecking && f.rechecking.since));
      const busy = f && f.rechecking;
      const first = !f || !f.checkedAt;
      const failed = !busy && f && f.failed ? f.failed : null;
      const words = busy ? activityWords(f) : "";
      // Fix: every progress tick rebuilt the header (spinner restarted, time node replaced), which flickered
      // the screen. The same shape of header now only has its changed text rewritten in place.
      const shape = (busy ? "busy" : "idle") + "|" + (first ? "first" : "again") + "|" + (f && f.checkedAt || "")
        + "|" + (failed ? JSON.stringify(failed) : "");
      if (freshShape === shape && freshWords !== null) {
        if (busy && freshWords !== words) {
          freshWordsNode.textContent = words;
          freshWords = words;
        }
        return;
      }
      freshShape = shape;
      freshWords = null;
      freshness.replaceChildren();
      if (busy) {
        freshWordsNode = el("span", { text: words });
        freshWords = words;
        freshness.appendChild(el("span", { class: "screen-checking" }, [kit.spinner(), freshWordsNode]));
      } else {
        freshWords = "";
      }
      if (failed) {
        // The failure takes the place of "Checked": when the headline's own check failed, the last good
        // result's time is on its card below. When another check failed, the tab's numbers are as fresh as
        // before and the header is the only place that says so.
        failedNodes(failed).forEach(function (node) { freshness.appendChild(node); });
        if (failed.keepTime && !first) { freshness.appendChild(kit.relTime(f.checkedAt, "kit.header.checked")); }
      } else if (!busy) {
        // Fix (owner): "Checked 1 hour ago" stood beside a running check and contradicted it, so the last
        // check's time (or "Not checked yet") shows only while nothing runs.
        freshness.appendChild(first ? el("span", { class: "screen-muted", text: t("kit.header.not_checked") })
          : kit.relTime(f.checkedAt, "kit.header.checked"));
      }
    }

    /**
     * This window runs an older version than the installed one: the sentence with its blue Reload Window
     * button (style guide 7.11). Rebuilt only when it changes, so a progress tick does not repeat the alert.
     */
    function paintOutdated(f) {
      const old = f && f.outdated ? f.outdated : null;
      const shape = old ? JSON.stringify(old) : "";
      // The hidden state is decided on every paint, before the early return: a tab switch with an unchanged
      // sentence must still show or hide the line (plan 4.7b, item 28 on Problems).
      if (shape === outdatedShape) { syncOutdated(); return; }
      outdatedShape = shape;
      syncOutdated();
      outdatedBox.replaceChildren();
      if (!old) { return; }
      outdatedBox.appendChild(kit.icon("warning", { tone: "warn" }));
      outdatedBox.appendChild(el("span", { class: "screen-outdated-text", text: old.text }));
      // Fix (UX redesign 5.2): gray, not the blue "action" kind; the tab keeps one blue button.
      outdatedBox.appendChild(kit.button({ label: old.fix.label, icon: "refresh", kind: "secondary",
        onClick: function () { if (o.onFix) { o.onFix(old.fix); } } }));
    }

    /**
     * The extension's own update (frame.update): one status icon (a spinner while it runs), the sentence and the
     * buttons that clear it. Rebuilt only when it changes, so a redraw does not take focus from a button.
     */
    function paintUpdate(f) {
      const card = f && f.update ? f.update : null;
      const shape = card ? JSON.stringify(card) : "";
      if (shape === updateShape) { return; }
      updateShape = shape;
      updateBox.hidden = !card;
      updateBox.replaceChildren();
      if (!card) { return; }
      updateBox.appendChild(card.tone === "busy" ? kit.icon("loading", { spin: true })
        : card.tone === "problem" ? kit.icon("error", { tone: "bad" })
          : card.tone === "ok" ? kit.icon("pass", { tone: "ok" }) : kit.icon("warning", { tone: "warn" }));
      updateBox.appendChild(el("span", { class: "screen-outdated-text", text: card.text }));
      (card.buttons || []).forEach(function (fix) {
        updateBox.appendChild(kit.button({ label: fix.label, kind: "secondary",
          onClick: function () { if (o.onFix) { o.onFix(fix); } } }));
      });
    }

    /**
     * Show the out-of-date line only while it holds and the shown tab does not say it itself. Problems puts the
     * same sentence and Reload Window in its own critical block (plan 4.7b), so the header line would say it twice.
     */
    function syncOutdated() {
      outdatedBox.hidden = !outdatedShape || OWN_OUTDATED.indexOf(active) >= 0;
    }

    /** The project's folder name, with the full folder as its tooltip; "No folder open" when none. */
    function paintProject(f) {
      const p = f && f.project;
      project.textContent = p && p.name ? p.name : t("kit.header.no_project");
      if (p && p.folder) { project.setAttribute("title", p.folder); } else { project.removeAttribute("title"); }
      project.classList.toggle("screen-muted", !(p && p.name));
    }

    // ------------------------------------------------------------ run bar

    /** The status level of a run phase: checking while it runs, then ok, problem or (stopped) attention. */
    function phaseLevel(phase) {
      return { running: "checking", done: "ok", failed: "problem" }[phase] || "attention";
    }

    /** The bar's status: its phase's, except that a run that ended well and did nothing is attention, not green. */
    function runLevel(run) {
      return run.phase === "done" && run.nothingDone ? "attention" : phaseLevel(run.phase);
    }

    /** Words for a run: the step while it runs; the summary (or a plain default) when it ends. */
    function runWords(run) {
      if (run.phase === "running") {
        return run.step || run.label || "";
      }
      return run.summary || t("kit.run.phase." + run.phase, { label: run.label || "" });
    }

    /**
     * The slot a run's bar belongs in: the empty box (class run-slot, data-anchor) of the card that owns
     * the action, in the run's own tab. Null when the run names no card or the card is not drawn.
     */
    function slotOf(run) {
      // W7: a translation run or redo goes in the home's run panel (the top of the Translate tab), whichever tab started it.
      if (panelRun(run)) {
        return Array.prototype.slice.call(tabs.translate.panel.querySelectorAll(".run-slot"))
          .filter(function (slot) { return slot.dataset.anchor === "panel"; })[0] || null;
      }
      const panel = run && run.anchor && tabs[run.tab] ? tabs[run.tab].panel : null;
      if (!panel) { return null; }
      // A browser NodeList has no filter(); copy it to an array first (the bar never moved in a real page).
      return Array.prototype.slice.call(panel.querySelectorAll(".run-slot")).filter(function (slot) { return slot.dataset.anchor === run.anchor; })[0] || null;
    }

    /**
     * True for a run the home's run panel shows (UX redesign W7): a pausable run (a translation run or a redo) of the
     * Translate screen, which has the home tab. Any other run keeps its own card's slot.
     */
    function panelRun(run) {
      return Boolean(run) && Boolean(run.pausable) && o.section === "run" && Boolean(tabs.translate);
    }

    /**
     * True for a panel run that goes or waits paused: the sidebar's Translate section shows it (progress, times, pace,
     * Pause, Stop, Resume), so the page draws neither its run bar nor its paused bar. Owner request: the run panel left
     * the page for the sidebar, to be in view at all times and to stop shifting the page as a run starts and ends.
     * It also replaces the compact line Review and Commit showed for such a run, which shifted those tabs the same way.
     * An ended run's summary, fix and Open Log still show in the panel's slot: a result belongs beside its card.
     */
    function inSidebar(run) {
      return panelRun(run) && (run.phase === "running" || run.phase === "paused");
    }

    /** The fix button of an ended run, or null. */
    function fixNode(run) {
      if (!run || run.phase === "running" || !run.fix) { return null; }
      // A fix that acts in place (Start Ollama, a one-click token of the run's tab) is sent only for a
      // person's click, and waits busy until the run it starts replaces this bar.
      if (run.fix.token) {
        // The kit's one token button, so its click gate and its note are the same as on a card.
        return kit.fixButton(run.fix, { confirm: function (token) { if (o.onFixToken) { o.onFixToken(run.tab, token); } } });
      }
      return kit.button({ label: run.fix.label, busyOnClick: false,
        onClick: function () { if (o.onFix) { o.onFix(run.fix); } } });
    }

    /**
     * True when child is folded away inside node: the body of a closed section (its heading stays in view).
     * A collapsed list group hides its body with the hidden attribute, which the walk already sees.
     */
    function folded(node, child) {
      const tag = function (n) { return String((n && n.tagName) || "").toLowerCase(); };
      return tag(node) === "details" && !node.hasAttribute("open") && tag(child) !== "summary";
    }

    /**
     * One in-place button per card. Fix: after a Start Ollama failed, the run bar drew Start Ollama under
     * the row's own Start Ollama. The two share one token, so the bar's copy steps aside.
     */
    function hideTwin(run) {
      const token = run && run.fix ? run.fix.token : null;
      const panel = token && tabs[run.tab] ? tabs[run.tab].panel : null;
      const twin = Boolean(panel) && Array.prototype.slice.call(panel.querySelectorAll("button")).some(function (b) {
        if (b.dataset.token !== token) { return false; }
        // A copy inside the run bar itself is the bar's own, not the card's. A copy that is not on screen
        // (hidden, or on a tab that is not shown) is no twin: the bar must not drop the only visible fix.
        for (let at = b, child = null; at; child = at, at = at.parentNode) {
          if (at === runBox || at === lone || at.hidden || folded(at, child)) { return false; }
        }
        return true;
      });
      runFix.hidden = !runFix.children.length || twin;
    }

    /** Draw the lone fix button in the clicked card of a run whose tab shows the result itself. */
    function paintLone(run) {
      // A tab with its own button (run.ownFix) and a run with no card get nothing here.
      const slot = run && run.inTab && !run.ownFix ? slotOf(run) : null;
      const node = slot ? fixNode(run) : null;
      lone.replaceChildren.apply(lone, node ? [node] : []);
      lone.hidden = !node;
      if (node) {
        if (lone.parentNode !== slot) { slot.appendChild(lone); }
      } else if (lone.parentNode) {
        lone.remove();
      }
    }

    /**
     * Put the run bar where its action lives. Why: the bar sat at the top of the screen, so a failure,
     * progress or result for a button far down the page was out of view and the person had to scroll up
     * to learn what happened. Inside the owning card it is next to the clicked button, with its Open Log
     * and dismiss. A run with no anchor (or whose card is not drawn) keeps the header position. Called
     * after every run change and after every tab redraw, since a redraw replaces the slot node.
     */
    function placeRun() {
      const run = current && current.run;
      // A redraw of the tab replaces the slot, so the lone button is placed again with the bar.
      paintLone(run);
      const slot = slotOf(run);
      if (slot) {
        if (runBox.parentNode !== slot) { slot.appendChild(runBox); }
      } else if (runBox.parentNode !== screen) {
        screen.insertBefore(runBox, body);
      }
      // The paused bar goes in the card of the action that started the run too, after any run bar there.
      const pausedSlot = slotOf(current && current.paused);
      if (pausedSlot) {
        if (pausedBox.parentNode !== pausedSlot) { pausedSlot.appendChild(pausedBox); }
      } else if (pausedBox.parentNode !== screen) {
        screen.insertBefore(pausedBox, body);
      }
      // A redraw of the tab may have added or removed the card's own copy of the bar's button.
      hideTwin(run);
    }

    /**
     * The Pause buttons of a running translation run: shown only for one, "Pausing..." once asked. Pause After
     * This Language shows only while another language follows (run.languages above 1), or once asked; it
     * steps aside when Pause was pressed, since that stops sooner (one signal: "Pausing...").
     */
    function paintPause(run) {
      const running = Boolean(run) && run.phase === "running";
      runPause.hidden = !(running && run.pausable);
      const pausing = running && (run.pausing || pauseClicked === run.id);
      runPause.disabled = pausing;
      runPause.querySelectorAll(".btn-label")[0].textContent = pausing ? t("kit.run.pausing") : t("kit.run.pause");
      const afterLanguage = running && !pausing && waitingLanguage(run);
      runPauseLanguage.hidden = !(running && run.pausable && !pausing && (afterLanguage || run.languages > 1));
      runPauseLanguage.disabled = afterLanguage;
      // W7: the button names the language under way (run.item is its name) when the tool said which; else the general words.
      const language = run && run.item ? run.item : "";
      runPauseLanguage.querySelectorAll(".btn-label")[0].textContent = afterLanguage
        ? (language ? t("kit.run.pausing_language_named", { language: language }) : t("kit.run.pausing_language"))
        : (language ? t("kit.run.pause_language_named", { language: language }) : t("kit.run.pause_language"));
      // Keep Going only beside "Pausing After This Language..." (its one way back).
      runKeepGoing.hidden = !afterLanguage;
    }

    /**
     * True while the run waits to pause after its language: the run says so and Keep Going was not just
     * clicked for it, or Pause After This Language was just clicked and the run has not answered yet.
     */
    function waitingLanguage(run) {
      return (Boolean(run.pauseAfterLanguage) && keepClicked !== run.id) || languageClicked === run.id;
    }

    /**
     * Clear the clicked flags of *run* whose click the host has since refused (pauseRefused rose): the
     * click is no longer pending, so the buttons, the speed and the end follow the run's own state again.
     */
    function forgetRefusedClicks(run) {
      if (!run) { return; }
      const refused = run.pauseRefused || 0;
      // Only this run's clicks: a flag for another run id is cleared by the phase change instead.
      if (pauseClicked === run.id && refused > pauseClickedRefused) { pauseClicked = null; }
      if (languageClicked === run.id && refused > languageClickedRefused) { languageClicked = null; }
      // Fix (review): once the run itself says it waits, the click is confirmed and no longer needed. Kept, it
      // held "Pausing After This Language..." after Keep Going from the command or menu (no bar click).
      if (languageClicked === run.id && run.pauseAfterLanguage) { languageClicked = null; }
      // Keep Going ends when refused (the request stands) or once the run no longer says it waits (taken back).
      if (keepClicked === run.id && (refused > keepClickedRefused || !run.pauseAfterLanguage)) { keepClicked = null; }
    }

    /**
     * Speed and expected end of a running translation run. Honest early and late states: nothing measured
     * yet reads "Measuring speed..."; a run that is pausing shows no figure (it is about to stop).
     */
    function paintPace() {
      const run = current && current.run;
      let words = "";
      // Pause After This Language counts as pausing too (owner brief: the speed and end behave as for Pause).
      if (run && run.phase === "running" && run.pausable && !run.pausing && pauseClicked !== run.id
        && !waitingLanguage(run)) {
        const pace = kit.runPace(run, kit.now());
        if (!pace) {
          words = t("kit.run.measuring");
        } else {
          const end = pace.endMs === null ? null : kit.clock(pace.endMs);
          const wpm = pace.wpm === null ? null : kit.number(pace.wpm);
          // One whole sentence per case, so each stays translatable (no joined fragments).
          words = wpm !== null && end !== null ? t("kit.run.pace_both", { wpm: wpm, time: end })
            : wpm !== null ? t("kit.run.pace_words", { wpm: wpm })
            : end !== null ? t("kit.run.pace_end", { time: end }) : t("kit.run.measuring");
        }
      }
      runPace.textContent = words;
      runPace.hidden = !words;
    }

    /** Draw the paused bar from frame.paused; hidden when no run waits for Resume. */
    function paintPaused(p) {
      // A paused panel run waits in the sidebar with Resume and Stop; the page draws no bar for it.
      pausedBox.hidden = !p || inSidebar(p);
      if (!p) {
        resumeClicked = null;
        return;
      }
      kit.statusFrame(pausedBox, "attention");
      pausedLabel.textContent = t("kit.run.paused", { label: p.label || "" });
      pausedCount.update({ done: p.done, total: p.total, percent: p.percent });
      const work = kit.runWorkMs(p);
      pausedElapsed.textContent = work === null ? "" : t("kit.run.elapsed", { time: kit.duration(work) });
      pausedElapsed.hidden = !pausedElapsed.textContent;
      const waiting = resumeClicked === p.id && (p.noticeSeq || 0) === resumeSeq;
      // A refused Resume says why (the notice names what to do); otherwise the one plain fact a person
      // wants before pressing Resume: nothing done is lost. While a click is pending the old reason is
      // not shown, so it cannot read as the answer to the new click.
      pausedNote.textContent = p.notice && !waiting ? p.notice : t("kit.run.paused_kept");
      // The refusal's own button, only while its line shows: a pending click hides both, so neither reads as the
      // answer to the new click. A tab or command fix only (no file token is ever on a paused bar).
      const fix = p.notice && p.noticeFix && !waiting ? p.noticeFix : null;
      pausedFix.replaceChildren.apply(pausedFix, fix ? [kit.button({ label: fix.label, busyOnClick: false,
        onClick: function () { if (o.onFix) { o.onFix(fix); } } })] : []);
      pausedFix.hidden = !fix;
      pausedResume.disabled = waiting;
      pausedResume.querySelectorAll(".btn-label")[0].textContent = waiting ? t("kit.run.resuming") : t("kit.run.resume");
      pausedStop.disabled = false;
    }

    /** Draw the run bar from frame.run; hidden when there is no run or its summary was dismissed. */
    function paintRun(run) {
      // Fix: a run whose tab shows the result (or that is gone) skips the words below, so the screen
      // reader line (and a copy of the page) kept saying "Started: ..." long after the run had ended.
      // A paused phase is cleared the same way, so "Paused: ..." does not linger once the run is gone.
      if (lastPhase && (lastPhase.endsWith(":running") || lastPhase.endsWith(":paused"))
        && (!run || (run.inTab && run.phase !== "running" && run.phase !== "paused"))) {
        live.textContent = "";
        lastPhase = null;
      }
      // A run whose tab shows the result itself (run.inTab) keeps the bar only while it runs: the
      // spinner is the click's visible outcome, and the tab's line is the one place its result is said.
      // A paused run is drawn by the paused bar (frame.paused), never twice.
      // A panel run under way is drawn by the sidebar (inSidebar), never on the page.
      // Fix (review): the early return below skipped the phase announcement, so a screen reader never heard that a
      // translation started once its bar moved to the sidebar. The start is announced (and lastPhase kept, so it is
      // said once and the run's end is announced by the usual path) before the page skips drawing the bar.
      if (run && inSidebar(run) && run.phase === "running" && lastPhase !== run.id + ":" + run.phase) {
        live.textContent = t("kit.run.started", { label: run.label || "" });
        lastPhase = run.id + ":" + run.phase;
      }
      // Fix (second review): lastPhase stayed "<id>:running" through a pause (a paused run returns early below), so a
      // Resume (same id, running again) looked unchanged and was never announced. The pause is recorded, and said
      // once, so the next "running" of the same run counts as a new phase.
      if (run && run.phase === "paused" && lastPhase !== run.id + ":paused") {
        live.textContent = t("kit.run.paused", { label: run.label || "" });
        lastPhase = run.id + ":paused";
      }
      if (!run || dismissed === run.id || run.phase === "paused" || (run.inTab && run.phase !== "running") || inSidebar(run)) {
        paintLone(run);
        runBox.hidden = true;
        stopRunTimer();
        return;
      }
      runBox.hidden = false;
      // W7: the run panel's bar is the large one of the home; elsewhere the bar keeps its card look.
      runBox.className = kit.names("run-bar", "phase-" + run.phase, panelRun(run) && "is-panel");
      kit.statusFrame(runBox, runLevel(run));
      const running = run.phase === "running";
      if (lastPhase !== run.id + ":" + run.phase) {
        // While running the word says so; ended, it says how it went.
        // An ended run draws no pill: the box's own border already carries its status (one signal per
        // status), and a second "OK" pill beside the card's own status said the same thing twice.
        runIcon.replaceChildren(...(run.phase === "running" ? [kit.status({ level: phaseLevel(run.phase), word: t("kit.status.running") }).node] : []));
        kit.statusFrame(runBox, runLevel(run));
        live.textContent = running ? t("kit.run.started", { label: run.label || "" }) : runWords(run);
        // A new run resets the Stop button the last run may have left as "Stopping...".
        runStop.disabled = false;
        runStop.querySelectorAll(".btn-label")[0].textContent = t("kit.run.stop");
        // And the Pause clicks of an earlier part (a resumed run keeps its id, so this matters).
        pauseClicked = null;
        languageClicked = null;
        keepClicked = null;
        lastPhase = run.id + ":" + run.phase;
      }
      // A clean finish with no summary of its own would only say "Finished: <action>", which repeats the
      // card's status; but a blank result gave no visible confirmation, so it says "Done in 0:12" (the
      // elapsed time is folded into that line, so the separate Elapsed text is hidden to say it once).
      // Failures, stops and real summaries keep their words.
      const bareDone = run.phase === "done" && !run.summary;
      // Working time, so a resumed run's earlier parts count and its paused time does not.
      const doneWork = bareDone ? kit.runWorkMs(run) : null;
      const doneTime = doneWork === null ? null : kit.duration(doneWork);
      runLabel.textContent = bareDone ? (doneTime ? t("kit.run.done_in", { time: doneTime }) : t("kit.run.done")) : runWords(run);
      runLabel.hidden = !runLabel.textContent;
      // The current item ("German: appTitleCount") shows the run is alive.
      // W7: with the newest finished text's ID (run.text) it is "Now: German, appTitleCount", the panel's current text.
      runItem.textContent = !running ? "" : run.text
        ? (run.item ? t("kit.run.now", { language: run.item, text: run.text }) : t("kit.run.now_text", { text: run.text }))
        : run.item || "";
      runItem.hidden = !runItem.textContent;
      runBar.node.hidden = !running;
      if (running) {
        runBar.update({ done: run.done, total: run.total, percent: run.percent });
      }
      // A live-output run's newest lines, only while it runs (ended, the card's own result and Open Log say the rest).
      const lines = running && Array.isArray(run.output) ? run.output : [];
      runOutput.textContent = lines.join("\n");
      runOutput.hidden = !lines.length;
      // Keep the newest line in view, as a terminal does.
      if (lines.length) { runOutput.scrollTop = runOutput.scrollHeight; }
      paintElapsed();
      // The log path is not printed: the Open Log button is the one way to the log (each fact once),
      // and the screen never needs the path itself.
      runLog.replaceChildren();
      placeRun();
      runLog.hidden = true;
      runStop.hidden = !running;
      paintPause(run);
      const fix = fixNode(run);
      runFix.replaceChildren.apply(runFix, fix ? [fix] : []);
      hideTwin(run);
      // Fix (owner: "nothing for me to inspect"): the log is written live from the start, so a run that seems stuck
      // or waits offers Open Log while it runs too, not only after it ended.
      runOpenLog.hidden = !run.log;
      runDismiss.hidden = running;
      if (running) { startRunTimer(); } else { stopRunTimer(); }
    }

    /** Working time of the run (a resumed run counts its earlier parts too), then its speed and end. */
    function paintElapsed() {
      const run = current && current.run;
      const work = run ? kit.runWorkMs(run) : null;
      const value = work === null ? null : kit.duration(work);
      // A bare clean finish already says its time in the label ("Done in 0:12"); not repeated here.
      const inLabel = Boolean(run) && run.phase === "done" && !run.summary;
      runElapsed.textContent = value && !inLabel ? t("kit.run.elapsed", { time: value }) : "";
      runElapsed.hidden = !runElapsed.textContent;
      // W7: a running translation run says when it started, so its expected end reads against a time.
      const started = run && run.phase === "running" && run.pausable && run.startedAt ? kit.clock(run.startedAt) : "";
      runStarted.textContent = started ? t("kit.run.started_at", { time: started }) : "";
      runStarted.hidden = !started;
      paintPace();
    }

    /** Tick the elapsed time each second while a run goes. */
    function startRunTimer() {
      if (runTimer === null && typeof root.setInterval === "function") {
        runTimer = root.setInterval(paintElapsed, RUN_TICK_MS);
      }
    }

    /** Stop the elapsed tick (the run ended or the bar hid). */
    function stopRunTimer() {
      if (runTimer !== null) {
        root.clearInterval(runTimer);
        runTimer = null;
      }
    }

    /** Apply a frame message: project, freshness, counts and the run bar. */
    function setFrame(f) {
      const before = current;
      current = f || null;
      paintProject(current);
      paintFreshness(current);
      paintOutdated(current);
      paintUpdate(current);
      ((current && current.tabs) || []).forEach(function (c) {
        if (tabs[c.id]) { setCount(tabs[c.id], c.count, c.level, c.tip); }
      });
      // A check that began, or a new check time, ends the Refresh icon's busy look.
      const moved = !before || (current && (current.rechecking || current.checkedAt !== before.checkedAt));
      if (refreshing && moved) {
        refreshing = false;
        refresh.classList.remove("is-busy");
        refresh.removeAttribute("aria-busy");
      }
      // A check that just finished is said once to a screen reader.
      // A failed end is announced by its own alert line, never as "Check finished".
      if (before && before.rechecking && current && !current.rechecking && !current.failed && current.checkedAt) {
        live.textContent = t("kit.header.check_done");
      }
      // Before any painting: a click the host refused since must not hide the speed or keep "Pausing...".
      forgetRefusedClicks(current && current.run);
      paintRun(current && current.run);
      paintPaused(current && current.paused);
      placeRun();
    }

    // The relative times on the whole screen move on by themselves.
    const timeTimer = typeof root.setInterval === "function"
      ? root.setInterval(function () { kit.refreshTimes(screen); }, TIME_TICK_MS) : null;

    setTabs(o.tabs);
    setFrame(o.frame);
    activate(o.active && tabs[o.active] ? o.active : order[0], false);

    return {
      node: screen,
      panel: function (id) { return tabs[id] ? tabs[id].panel : null; },
      activate: activate,
      active: function () { return active; },
      setFrame: setFrame,
      setTabs: setTabs,
      syncWarnings: syncWarnings,
      /** Move the run bar into its card again after a tab redraw (the card's slot is a new node). */
      placeRun: placeRun,
      frame: function () { return current; },
      /** Stop the timers and empty the container (before a new init). */
      destroy: function () {
        stopRunTimer();
        setCheckTimer(false);
        if (timeTimer !== null) { root.clearInterval(timeTimer); }
        container.replaceChildren();
      }
    };
  }

  root.SaropaFrame = { create: create };
})(typeof window !== "undefined" ? window : globalThis);
