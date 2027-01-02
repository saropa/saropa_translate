/*
 * The frame every editor screen shares (plan 7): the header, the tabs and one run line, above the tab panels. Built
 * once per screen and then updated in place; a tab switch only hides one panel and shows another, so nothing on the
 * page is redrawn.
 *
 *   Saropa Translate · Audit                       my_app · Checked 2 min ago  (refresh)
 *   [ Overview ]  Problems 162   Reports
 *   my_app · (spinner) Reading German translations (3 of 8) · 0:41   (the activity line, in the header: checks)
 *   (spinner) Writing fixes: running.                                  [Show in Activity]
 *
 * Activity plan surfaces 5 and 6: the run bar with its progress, pace and controls, and the separate paused bar, are
 * gone. Translate > Activity is the one place that shows a run's progress, Pause, Stop and Resume. A run started from
 * a card gets one line in that card's slot (the clicked button's place): running or paused, with Show in Activity;
 * ended, its verdict with its fix, Open Log and a dismiss. A run that names no card keeps the line under the header.
 *
 *   const frame = SaropaFrame.create(node, {section, tabs, active, frame,
 *     onSwitch(tab), onRefresh(), onStopCheck(), onStop(runId), onPause(runId, at), onKeepGoing(runId), onResume(runId), onOpenLog(runId), onFix(fix),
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
  // The header's check line moves its elapsed time each second while a check runs.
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
    const refresh = kit.iconButton("refresh", t("kit.header.refresh"), function () {
      // The icon turns at once (the click is seen) and stops when the next frame says the check began or ended.
      refreshing = true;
      refresh.classList.add("is-busy");
      refresh.setAttribute("aria-busy", "true");
      if (o.onRefresh) { o.onRefresh(); }
    }, { class: "screen-refresh" });
    // Fix (owner: "how do I refresh the check for missing/translated?"): the icon alone was not found, so it carries its
    // word, the same one every sentence on the screens uses. The accessible name is the visible word; the tooltip says what it does.
    refresh.appendChild(el("span", { class: "tool-btn-label", text: t("kit.header.refresh_label") }));
    refresh.setAttribute("aria-label", t("kit.header.refresh_label"));
    // Expand All (plan 7, renamed from Open Warnings): opens every closed section of the shown tab;
    // hidden with none. Nothing opens by itself on a warning any more (plan 5.3), so the header opens all.
    // Drawn as VS Code's own Expand All toolbar icon beside Refresh (style guide 5.2): a boxed text button
    // in the header was one more bordered button competing with the tab's one primary action.
    const openWarnings = kit.iconButton("expand-all", t("kit.header.expand_all"), function () { openWarningSections(); },
      { class: "screen-open-warnings" });
    // The tooltip says what the click does; the accessible name stays the short label "Expand All".
    openWarnings.setAttribute("title", t("kit.header.expand_all_hint"));
    openWarnings.hidden = true;
    // Owner ruling (2027-01-02): what is not critical is behind one hamburger menu, in the same place on every screen.
    // Expand All is in it too.
    kit.tuck(openWarnings);
    // Owner (2027-01-02): all the information for debugging in one file, from any screen. Named in every screen's menu.
    const saveAll = kit.button({ label: t("kit.header.save_diagnostics"), icon: "save", title: t("kit.header.save_diagnostics_hint"), busyOnClick: false,
      onClick: function () { if (o.onFix) { o.onFix({ command: "saropaTranslate.saveDiagnostics" }); } } });
    kit.tuck(saveAll);
    const screenMenu = kit.screenMenu(function () { return active && tabs[active] ? [tabs[active].panel, where] : [where]; });
    const title = el("h1", { class: "screen-title" }, [
      el("span", { class: "screen-brand", text: t("kit.brand") }),
      el("span", { class: "screen-sep", "aria-hidden": "true", text: "·" }),
      el("span", { class: "screen-section", text: t("kit.section." + o.section) })
    ]);
    const where = el("div", { class: "screen-where" }, [project, el("span", { class: "screen-sep", "aria-hidden": "true", text: "·" }), freshness, refresh, openWarnings, saveAll, screenMenu.button]);
    const tablist = el("div", { class: "screen-tabs", role: "tablist", "aria-label": t("kit.tabs.label", { section: t("kit.section." + o.section) }) });
    const header = el("header", { class: "screen-head" }, [el("div", { class: "screen-head-row" }, [title, where]), outdatedBox, tablist]);

    // ------------------------------------------------------------ run line
    // One line per screen for the run its cards started: its state in words, Show in Activity (where its progress and
    // controls are), and once ended its verdict, fix, Open Log and dismiss. No bar, count, pace or control here.
    const runIcon = el("span", { class: "run-icon" });
    const runLabel = el("span", { class: "run-label" });
    // Show in Activity: a plain link to the one view of the run (it opens the Activity tab, on any screen).
    // Fix (style guide 5.2 rule 4): it was a text link right beside Open Log (and its Copy Path twin) and the fix, adjacent
    // controls of two looks; it is the default button with the arrow now (it only opens Activity). The paused line below
    // keeps its lone link.
    const runShow = kit.button({ label: t("kit.run.show_activity"), icon: "arrow-right", busyOnClick: false, onClick: function () {
      if (o.onFix) { o.onFix({ label: t("kit.run.show_activity"), tab: "activity" }); }
    } });
    const runOpenLog = kit.button({ copyPath: true, label: t("kit.run.open_log"), icon: "go-to-file", busyOnClick: false, onClick: function () {
      if (current && current.run && o.onOpenLog) { o.onOpenLog(current.run.id); }
    } });
    const runDismiss = kit.iconButton("close", t("kit.run.dismiss"), function () {
      // The summary goes away for this run only; the next run shows the line again.
      dismissed = current && current.run ? current.run.id : null;
      runBox.hidden = true;
    }, { class: "run-dismiss" });
    // The button that clears a failed run's cause (frame.run.fix); filled when a run brings one.
    const runFix = el("span", { class: "run-fix", hidden: true });
    // The same button alone, for a run whose tab words the result itself: only the fix is added to its card.
    const lone = el("div", { class: "kit-actions run-fix-only", hidden: true });
    const runBox = el("div", { class: "run-bar", hidden: true }, [
      el("div", { class: "run-main" }, [runIcon, el("div", { class: "run-words" }, [runLabel])]),
      el("div", { class: "run-actions" }, [runFix, runOpenLog, runShow, runDismiss])
    ]);

    // A paused run's line: the plain fact and Show in Activity, where Resume is (one signal: the pause icon).
    const pausedLabel = el("span", { class: "run-label" });
    const pausedShow = kit.button({ label: t("kit.run.show_activity"), kind: "link", busyOnClick: false, onClick: function () {
      if (o.onFix) { o.onFix({ label: t("kit.run.show_activity"), tab: "activity" }); }
    } });
    const pausedBox = el("div", { class: "run-paused", hidden: true }, [
      el("div", { class: "run-main" }, [kit.icon("debug-pause"), el("div", { class: "run-words" }, [pausedLabel])]),
      el("div", { class: "run-actions" }, [pausedShow])
    ]);
    // A click that failed while a run holds the run line: its own line in the clicked card, dismissable.
    const clickLabel = el("span", { class: "run-label" });
    const clickFix = el("span", { class: "run-fix" });
    let clickDismissed = null;
    const clickBox = el("div", { class: "run-bar phase-failed", role: "alert", hidden: true }, [
      el("div", { class: "run-main" }, [el("div", { class: "run-words" }, [clickLabel])]),
      el("div", { class: "run-actions" }, [clickFix, kit.iconButton("close", t("kit.run.dismiss"), function () {
        clickDismissed = current && current.clickLine ? current.clickLine.id : null;
        clickBox.hidden = true;
      }, { class: "run-dismiss" })])
    ]);
    // Phase changes (started, finished) are announced once; progress ticks are not (too chatty).
    const live = el("div", { class: "sr-only", role: "status", "aria-live": "polite" });

    const body = el("main", { class: "screen-body" });
    const screen = el("div", { class: "screen", dataset: { section: o.section } }, [header, runBox, pausedBox, body, live]);
    // Opening or closing a section or group shows or hides a card's own copy of the run bar's button.
    // "toggle" does not bubble, so it is caught on the way down.
    // Both listeners are guarded: a throw while moving the run bar's twin button is reported and drawn on the screen.
    const onScreenFailed = function (report) { kit.showError(screen, report, { into: screen }); };
    screen.addEventListener("toggle", kit.guard("frame: section toggled", function () { hideTwin(current && current.run); }, onScreenFailed), true);
    screen.addEventListener("click", kit.guard("frame: screen click", function () { hideTwin(current && current.run); }, onScreenFailed));
    container.replaceChildren(screen);

    // ------------------------------------------------------------ tabs

    /** Make one tab button and its panel (once per tab id). */
    function makeTab(spec) {
      const counter = kit.count(spec.count);
      const label = el("span", { class: "screen-tab-label", text: spec.label });
      const button = el("button", { type: "button", role: "tab", class: "screen-tab", id: "tab-" + spec.id,
        "aria-controls": "panel-" + spec.id, "aria-selected": "false", tabindex: "-1", dataset: { tab: spec.id } },
        [label, el("span", { class: "screen-tab-badge" }, counter.node)]);
      // A tab switch that throws is reported and drawn in the tab strip's own screen, so the click is not silent.
      const tabFailedHere = function (report) { kit.showError(screen, report, { into: screen }); };
      button.addEventListener("click", kit.guard("frame: switch tab " + spec.id, function () { activate(spec.id, true); }, tabFailedHere));
      button.addEventListener("keydown", kit.guard("frame: tab key " + spec.id, function (event) {
        const moved = kit.roveKeys(event, tablist, "button.screen-tab");
        // Tabs follow focus (the WAI tabs pattern): moving with the arrows also opens the tab.
        if (moved) { activate(moved.getAttribute("data-tab"), true); }
      }, tabFailedHere));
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
        paintClick(current.clickLine);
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
      screenMenu.sync();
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
      const withTime = time ? t("kit.header.activity_time", { activity: words, time: time }) : words;
      // A check that runs several commands names the current one and how long it alone has run, on the same clock as the
      // total, so a slow check shows which command is slow.
      const part = busy.step;
      if (!part || !part.label) { return withTime; }
      const named = t("kit.header.activity_step", { activity: withTime, index: kit.number(part.index), total: kit.number(part.total),
        name: part.label });
      const stepTime = part.since ? kit.elapsed(part.since) : null;
      return stepTime ? t("kit.header.activity_time", { activity: named, time: stepTime }) : named;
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
        // The tick rewrites the header's words; a failure is reported and drawn once in the screen, not every second.
        checkTimer = root.setInterval(kit.guardTick("frame: running-check clock", tickActivity, screen), RUN_TICK_MS);
      } else if (!on && checkTimer !== null) {
        root.clearInterval(checkTimer);
        checkTimer = null;
      }
    }

    /** One button of the failure line: an in-place fix goes out as the shown tab's one-click token. */
    function headFix(fix) {
      // A command to copy acts in the page itself; the kit's button does it, as on a card.
      if (fix.copy) { return kit.fixButton(fix, {}); }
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
      // One shared place for the first-check wording: every first-check card follows the frame (kit.holdFirstChecks).
      kit.holdFirstChecks(f && f.waitingForFocus, f && f.checkingProject);
      setCheckTimer(Boolean(f && f.rechecking && (f.rechecking.since || (f.rechecking.step && f.rechecking.step.since))));
      const busy = f && f.rechecking;
      const first = !f || !f.checkedAt;
      const failed = !busy && f && f.failed ? f.failed : null;
      const words = busy ? activityWords(f) : "";
      // Fix: every progress tick rebuilt the header (spinner restarted, time node replaced), which flickered
      // the screen. The same shape of header now only has its changed text rewritten in place.
      // A check the person stopped says so in place of the failure line and the checked time (one signal).
      const stopped = !busy && f && f.stopped ? f.stopped : null;
      const shape = (busy ? "busy" : "idle") + "|" + (first ? "first" : "again") + "|" + (f && f.checkedAt || "")
        + "|" + (failed && !stopped ? JSON.stringify(failed) : "") + "|" + (stopped ? JSON.stringify(stopped) : "")
        + "|" + (f && f.coverage || "");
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
        // Stop: ends the check at once, no confirm (a stopped check is harmless and Check Again reruns it). The
        // header then says it was stopped, so the click always has a visible outcome.
        freshness.appendChild(kit.button({ label: t("kit.header.stop"), icon: "debug-stop", kind: "secondary", busyOnClick: false,
          onClick: function () { if (o.onStopCheck) { o.onStopCheck(); } } }));
      } else {
        freshWords = "";
      }
      if (stopped) {
        // Neutral info with its fix in the same line (style guide 7.11): what happened, when, and the button that runs it again.
        freshness.appendChild(el("span", { class: "screen-stopped" }, [kit.icon("debug-stop"),
          el("span", { text: t("kit.header.stopped", { name: stopped.name || "" }) })]));
        freshness.appendChild(kit.relTime(stopped.at, "kit.header.stopped_at"));
        freshness.appendChild(el("span", { class: "screen-muted", text: t("kit.header.stopped_help") }));
        freshness.appendChild(kit.button({ label: t("kit.header.check_again"), icon: "refresh", busyOnClick: false,
          onClick: function () { if (o.onRefresh) { o.onRefresh(); } } }));
      } else if (failed) {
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
      // The one count of the project (the same words as Status), beside the time of the check it came from.
      if (f && f.coverage) { freshness.appendChild(el("span", { class: "screen-muted", text: f.coverage })); }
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
      // Fix (style guide 7.11): a run the person stopped drew the yellow attention frame with no button that could clear it
      // (stopping was their own act). It is neutral information now, like the header's stopped-check line; any other
      // unknown phase still asks for attention.
      return { running: "checking", done: "ok", failed: "problem", stopped: "neutral" }[phase] || "attention";
    }

    /** The bar's status: its phase's, except that a run that ended well and did nothing is attention, not green. */
    function runLevel(run) {
      return run.phase === "done" && run.nothingDone ? "attention" : phaseLevel(run.phase);
    }

    /**
     * The line of a run waiting in the helper's line: which project it is queued behind (neutral info; the run bar's
     * Open Activity button is its action). Without that fact, the older "added to the line" wording stays.
     */
    function queuedLine(run) {
      const label = run.label || "";
      const behind = run.behind;
      if (!behind) { return t("kit.run.queued_line", { label: label }); }
      if (!behind.project) { return t("kit.run.queued_behind_unnamed_line", { label: label }); }
      return behind.ahead > 1
        ? t("kit.run.queued_behind_more_line", { label: label, project: behind.project, others: behind.ahead - 1 })
        : t("kit.run.queued_behind_line", { label: label, project: behind.project });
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
      // A run still waiting in the queue, clicked on another tab (a Redo on Review), says so in the card that was
      // clicked; it moves to the home's panel once it runs.
      if (run && run.waiting && run.anchor && run.tab !== "translate") { return false; }
      return Boolean(run) && Boolean(run.pausable) && o.section === "run" && Boolean(tabs.translate);
    }

    /** The fix button of an ended run, or null. */
    function fixNode(run) {
      if (!run || run.phase === "running" || !run.fix) { return null; }
      // A command to copy acts in the page itself; sent to onFix it would reach the extension as no command.
      if (run.fix.copy) { return kit.fixButton(run.fix, {}); }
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
      // The failed click's line goes in its card too, after the run's line.
      const clickSlot = slotOf(current && current.clickLine);
      // In the page only while there is a line: it shares the run bar's classes, and an empty one would be taken for it.
      if (!current || !current.clickLine) {
        if (clickBox.parentNode) { clickBox.parentNode.removeChild(clickBox); }
      } else if (clickSlot) {
        if (clickBox.parentNode !== clickSlot) { clickSlot.appendChild(clickBox); }
      } else if (clickBox.parentNode !== screen) {
        screen.insertBefore(clickBox, body);
      }
      // A redraw of the tab may have added or removed the card's own copy of the bar's button.
      hideTwin(run);
    }

    /** Draw the paused line from frame.paused; hidden when no run waits for Resume. */
    function paintPaused(p) {
      pausedBox.hidden = !p;
      if (!p) { return; }
      pausedLabel.textContent = t("kit.run.paused_line", { label: p.label || "" });
      // The sentence names Activity as link markup; this label is drawn outside the tabs' own redraw, so it is linked here.
      kit.linkPaths(pausedLabel);
    }

    /** Draw the failed click's line from frame.clickLine; hidden when there is none or it was dismissed. */
    function paintClick(line) {
      clickBox.hidden = !line || clickDismissed === line.id;
      if (!line) { return; }
      clickLabel.textContent = line.summary || "";
      // The sentence can name a place or a log as link markup.
      kit.linkPaths(clickLabel);
      const fix = fixNode(line);
      clickFix.replaceChildren.apply(clickFix, fix ? [fix] : []);
      kit.statusFrame(clickBox, "problem");
    }

    /** Draw the run line from frame.run; hidden when there is no run or its summary was dismissed. */
    function paintRun(run) {
      // A run whose tab shows the result (or that is gone) clears the screen reader line, so "Started: ..." does
      // not linger after the run ended; a paused phase is cleared the same way.
      if (lastPhase && (lastPhase.endsWith(":running") || lastPhase.endsWith(":paused"))
        && (!run || (run.inTab && run.phase !== "running" && run.phase !== "paused"))) {
        live.textContent = "";
        lastPhase = null;
      }
      // A pause is said once, so the next "running" of the same run (Resume keeps the id) counts as a new phase.
      if (run && run.phase === "paused" && lastPhase !== run.id + ":paused") {
        live.textContent = t("kit.run.paused", { label: run.label || "" });
        lastPhase = run.id + ":paused";
      }
      // A paused run is drawn by the paused line (frame.paused), never twice. A run whose tab shows the result itself
      // (run.inTab) keeps the line only while it runs: the tab's own line is the one place its result is said.
      if (!run || dismissed === run.id || run.phase === "paused" || (run.inTab && run.phase !== "running")) {
        paintLone(run);
        runBox.hidden = true;
        return;
      }
      runBox.hidden = false;
      runBox.className = kit.names("run-bar", "phase-" + run.phase);
      kit.statusFrame(runBox, runLevel(run));
      const running = run.phase === "running";
      if (lastPhase !== run.id + ":" + run.phase) {
        // An ended run draws no pill: the box's own border carries its status (one signal per status).
        runIcon.replaceChildren(...(running ? [kit.status({ level: phaseLevel(run.phase), word: t("kit.status.running") }).node] : []));
        live.textContent = running ? t("kit.run.started", { label: run.label || "" }) : runWords(run);
        lastPhase = run.id + ":" + run.phase;
      }
      // Running: the plain fact and where to follow it. Ended: the verdict; a clean finish with no summary says Done.
      // Activity plan Step 5: a run in the helper's line says so until the helper starts it (or while it is paused there).
      runLabel.textContent = running ? (run.waiting ? queuedLine(run) : t("kit.run.running_line", { label: run.label || "" }))
        : run.phase === "done" && !run.summary ? t("kit.run.done") : runWords(run);
      // Fix (style guide 7.11): a failed run with no cause button and no log drew only its reason, with nothing to do next.
      // The sentence names the way on: the button that started the run is still there, so pressing it again retries.
      if (run.phase === "failed" && !run.fix && !run.log) {
        runLabel.textContent = runLabel.textContent + " " + t("kit.run.failed_fix");
      }
      runLabel.hidden = !runLabel.textContent;
      placeRun();
      const fix = fixNode(run);
      runFix.replaceChildren.apply(runFix, fix ? [fix] : []);
      hideTwin(run);
      // An ended run keeps Open Log beside its verdict (style guide 7.11: a failure names where to look); a running
      // one's log is beside it on Activity.
      runOpenLog.hidden = running || !run.log;
      runDismiss.hidden = running;
      // A line that only answers a click (run.reported) is no run: Activity does not list it, so nothing leads there.
      runShow.hidden = Boolean(run.reported);
    }

    /** Apply a frame message: project, freshness, counts and the run bar. */
    function setFrame(f) {
      const before = current;
      current = f || null;
      paintProject(current);
      paintFreshness(current);
      paintOutdated(current);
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
      paintRun(current && current.run);
      paintPaused(current && current.paused);
      paintClick(current && current.clickLine);
      placeRun();
    }

    // The relative times on the whole screen move on by themselves.
    const timeTimer = typeof root.setInterval === "function"
      ? root.setInterval(kit.guardTick("frame: relative times", function () { kit.refreshTimes(screen); }, screen), TIME_TICK_MS) : null;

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
      /** Move the run line into its card again after a tab redraw (the card's slot is a new node). */
      placeRun: placeRun,
      frame: function () { return current; },
      /** Stop the timers and empty the container (before a new init). */
      destroy: function () {
        setCheckTimer(false);
        if (timeTimer !== null) { root.clearInterval(timeTimer); }
        container.replaceChildren();
      }
    };
  }

  root.SaropaFrame = { create: create };
})(typeof window !== "undefined" ? window : globalThis);
