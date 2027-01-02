/*
 * Translate > Activity (plans/history/2026.12/2026.12.13/activity_page_and_queue.md section 3): the one list of what runs now, what waits and
 * why, and what finished today, with the chosen row's log beside it. The view model is built by
 * extension/src/screens/tabs/activity.ts (ActivityView).
 *
 * Nothing moves by itself (style guide 7.16): each row is drawn once and kept by its id; a new state changes its
 * numbers, bar and words in place, and redraws a row's buttons only when the buttons it offers change. Rows are put
 * in order by moving the kept nodes, so a button under the pointer is never replaced while the numbers change.
 *
 * Controls: a window run's Pause, Pause After This Language, Stop and Resume go straight to the run service (the
 * frame's stop, pause and resume messages); a helper job's controls go through ctx.op("job", {id, control}). Logs
 * open by their token (ctx.openRef) or, for a window run, by its run id (openLog). While the chosen row runs the tab
 * asks for its new lines every 2 seconds ("tail"); the timer stops on destroy.
 */
(function (root) {
  "use strict";

  const kit = root.SaropaKit;
  const el = kit.el;
  const t = root.SaropaI18n.t;

  // How often a running row's new log lines are read.
  const TAIL_MS = 2000;
  // Row state to status level: running a spinner, waiting neutral, done green, failed red, stopped neutral.
  const LEVELS = { running: "checking", queued: "neutral", paused: "neutral", done: "ok", failed: "problem", stopped: "neutral" };
  // Verdict words that only restate a Done chip (the helper's fixed verdict for a finished job is "finished").
  const REPEATS_DONE = new Set(["finished", "done", "complete", "completed"]);
  // The three lists, in the order they are drawn.
  const LISTS = ["now", "waiting", "finished"];

  /**
   * The words of who started a row, or who added one that has not started ("Added by ..."): a waiting job that never
   * ran was not "started". Nothing when the helper does not say who.
   */
  function startedBy(item) {
    if (item.startedBy === "unknown") { return ""; }
    const waiting = item.source === "helper" && (item.state === "queued" || (item.state === "paused" && !item.startedAt));
    return t("activity.tab." + (waiting ? "added." : "by.") + item.startedBy);
  }

  /** The line under a waiting row: why it waits, in plain words. */
  function whyLine(item) {
    if (!item.why) { return ""; }
    // The helper's own sentence for the job at the head of the line (memory, PC in use...), as it sent it.
    if (item.why === "reason") { return item.reason; }
    // A queued row with jobs ahead says who and how many, in place of the vaguer "Runs next" / "Runs after the jobs
    // above it" / "Runs when the PC is idle" (same facts, one line). Consent and held waits keep their own reason.
    if (item.behind && ["next", "later", "background", "overnight", "ahead"].indexOf(item.why) >= 0) {
      return item.behind.project
        ? t("activity.tab.why.behind", { project: item.behind.project, n: kit.number(item.behind.ahead) })
        : t("activity.tab.why.behind_unnamed", { n: kit.number(item.behind.ahead) });
    }
    return t("activity.tab.why." + item.why);
  }

  /** The pace line of a running row: "120 words a minute, ends about 2:03 PM", or "Measuring speed..." (6.2). */
  function paceLine(item) {
    if (item.state !== "running" || !item.translation) { return ""; }
    if (!item.pace) { return t("activity.tab.measuring"); }
    const per = t("activity.tab.pace." + item.pace.unit, { n: kit.number(item.pace.perMinute) });
    return item.pace.endsAt ? t("activity.tab.pace_ends", { pace: per, time: kit.clock(item.pace.endsAt) }) : per;
  }

  /**
   * True when a verdict only restates the row's status chip ("finished" under "Done"). Words compared: the verdict
   * stripped of case and end punctuation against the state's own word and the helper's fixed "finished" verdict.
   */
  function repeatsStatus(item, verdict) {
    const plain = String(verdict || "").trim().replace(/[.!\s]+$/, "").toLowerCase();
    if (!plain) { return true; }
    const own = t("activity.tab.state." + item.state).toLowerCase();
    return plain === own || (item.state === "done" && REPEATS_DONE.has(plain));
  }

  /** The one-line text that changes as a row runs: the item under way, or a finished row's verdict. */
  function detailLine(item) {
    if (item.state === "running") { return item.item || ""; }
    if (item.state === "done" || item.state === "failed" || item.state === "stopped") {
      // Fix (owner: "finished" printed under the Done chip said nothing new): a verdict that repeats the status is
      // not drawn; real detail (a failure's cause, a result summary) still is.
      return repeatsStatus(item, item.verdict) ? "" : item.verdict;
    }
    return whyLine(item);
  }

  /** The label of one control. */
  function controlLabel(control) {
    // Fix (shared button base-class guard): openProject moved from a nested inline button to a standard row control
    // while reusing the existing activity.tab.open_project string key.
    if (control === "openProject") { return t("activity.tab.open_project"); }
    return t("activity.tab.control." + control);
  }

  // The icon of each control (style guide 5.2: a quiet row button carries its icon, the at-rest cue that it is an action).
  // Fix (shared button base-class guard): openProject joins the row action icons using a bundled codicon (folder-opened).
  const CONTROL_ICONS = {
    fixLists: "wrench", pause: "debug-pause", pauseAfter: "debug-pause", stop: "debug-stop", forceStop: "debug-stop",
    cancel: "close", remove: "close", resume: "debug-continue", runNow: "debug-start", runNext: "arrow-up", up: "chevron-up",
    down: "chevron-down", openLog: "go-to-file", openProject: "folder-opened", copyJson: "json", gpuLimitConfig: "gear"
  };

  // The row buttons that may stand on the row itself, the most needed first; a row shows the first two it offers.
  // fixLists is always among them when offered: it needs a real click for its one-click token.
  const FRONT_CONTROLS = ["fixLists", "gpuLimitConfig", "resume", "runNow", "pause", "stop", "cancel", "openLog", "remove", "forceStop"];

  // The controls whose effect the label alone does not say: a tooltip says it before the click (there is no Undo for
  // Remove: a removed job has ended and the helper has no action that brings it back).
  const CONTROL_HINTS = {
    fixLists: "activity.tab.control.fixLists.hint", forceStop: "activity.tab.control.forceStop.hint", runNow: "activity.tab.control.runNow.hint",
    remove: "activity.tab.control.remove.hint", copyJson: "activity.tab.control.copyJson.hint",
    gpuLimitConfig: "activity.tab.control.gpuLimitConfig.hint"
  };

  /** True when a row's wait reason is the daily GPU-hours cap (daemon.daily_cap_hours). */
  function isGpuLimitWait(item) {
    const text = detailLine(item);
    return typeof text === "string" && /gpu\s+hours/i.test(text);
  }

  /** Copy a job item as formatted JSON to the clipboard and briefly swap the button icon to a check. */
  function copyJobJson(item, btn) {
    const payload = JSON.stringify(item, null, 2);
    const clip = typeof navigator !== "undefined" && navigator.clipboard && typeof navigator.clipboard.writeText === "function";
    if (!clip) { return; }
    navigator.clipboard.writeText(payload).then(function () {
      if (!btn) { return; }
      const ic = btn.querySelector && btn.querySelector(".codicon");
      if (!ic) { return; }
      ic.classList.remove("codicon-json");
      ic.classList.add("codicon-check");
      if (typeof root.setTimeout === "function") {
        root.setTimeout(function () {
          ic.classList.remove("codicon-check");
          ic.classList.add("codicon-json");
        }, 1500);
      }
    }).catch(function () { /* clipboard denied */ });
  }

  /** What one control does when clicked: a window run's message, or the helper job op. */
  function act(item, control, ctx, btn, event) {
    // Starts a translation, so it redeems the row's one-click token, and only for a person's click.
    if (control === "fixLists") {
      if (item.fixToken) { kit.tokenClick(event, item.fixToken, ctx.confirm); }
      return;
    }
    // Fix (shared button base-class guard): route the row's Open Projects button to the Projects tab without a nested <button>.
    if (control === "openProject") {
      ctx.send({ type: "switchTab", tab: "projects" });
      return;
    }
    if (control === "copyJson") {
      copyJobJson(item, btn);
      return;
    }
    if (control === "gpuLimitConfig") {
      // Fix: the gear sent a switchTab, which names no setting and was dropped (PC Settings is on the This PC screen).
      // openScreen opens it at one row: B17 is daemon.daily_cap_hours.
      ctx.command("saropaTranslate.openScreen", ["settings", { section: "row-B17" }]);
      return;
    }

    if (control === "openLog") {
      if (item.logRef) { ctx.openRef(item.logRef); } else { ctx.send({ type: "openLog", runId: item.ref }); }
      return;
    }
    if (item.source === "window") {
      if (control === "pauseAfter") {
        ctx.send({ type: "pause", runId: item.ref, at: "language" });
      } else if (control === "pause" || control === "stop" || control === "resume") {
        ctx.send({ type: control, runId: item.ref });
      }
      return;
    }
    ctx.op("job", { id: item.id, control: control });
  }

  /**
   * One kept row: its parts are made once and changed in place by update(item). The buttons are rebuilt only when
   * the list of controls changes (a running row becoming paused), never for a number.
   */
  function makeRow(ctx) {
    const label = el("span", { class: "activity-label" });
    const mark = kit.status({ level: "neutral" });
    // Fix (HTML validity & button base-class guard): pick is already a <button class="list-btn activity-pick">, so the
    // inline project label must be a plain <span> rather than a nested <button> without a shared base class.
    const project = el("span", { class: "kit-muted activity-project" });

    const by = el("span", { class: "kit-muted activity-by" });
    const progress = kit.bar();
    const detail = el("span", { class: "activity-detail" });
    const pace = el("span", { class: "kit-muted activity-pace", role: "status" });
    // A helper job's own note (languages left out with their fix, or why it last stopped), framed when a warning.
    const note = el("p", { class: "activity-note-line", role: "status" });
    const actions = el("div", { class: "kit-actions activity-actions" });
    const pick = el("button", { type: "button", class: "list-btn activity-pick" }, [
      el("span", { class: "activity-line" }, [label, mark.node, project]),
      progress.node, detail, pace
    ]);
    // A row whose log file is gone says so here, in place, as neutral information (nothing the person did failed, and
    // no button can bring the file back), with the logs that remain one click away. It is built on first need.
    const gone = el("div", { class: "activity-gone", role: "status" });
    gone.hidden = true;
    // Fix (style guide 7.11): a failed row with no log to open showed the red Failed chip and its cause with no next step.
    // This line says what to do when Open Log is not among its buttons (a row whose log is gone has its own line below).
    const failedFix = el("p", { class: "kit-muted", role: "status", hidden: true, text: t("activity.tab.failed_fix") });
    const node = el("li", { class: "kit-row activity-row" }, [pick, note, actions, failedFix, gone]);
    let item = null;
    let controlsKey = null;
    let goneKey = null;
    let goneFold = null;
    let slot = null;
    /** The row's own slot, made once: a refused control or a failed log open is answered in this row. */
    function ensureSlot(id) {
      if (slot) { return; }
      slot = kit.runSlot("row:" + id);
      node.appendChild(slot);
    }
    // Selecting a row shows its log beside the list; clicking it again goes back to the running row's.
    kit.listen(pick, "click", "activity makeRow: pick click", function () {
      if (item) { ctx.op("select", { id: item.id }); }
    });
    /** "Log removed or moved" with the logs that remain, in the row. */
    function drawGone(next) {
      gone.hidden = !next.logGone;
      if (!next.logGone) { goneKey = null; return; }
      const left = Array.isArray(next.logsLeft) ? next.logsLeft : [];
      const key = JSON.stringify(left);
      if (key === goneKey) { return; }
      goneKey = key;
      gone.replaceChildren(el("p", { class: "kit-muted activity-gone-line", text: t("activity.tab.log_gone") }));
      if (!left.length) {
        // Nothing remains: the sentence says so, there is nothing to expand.
        gone.appendChild(el("p", { class: "kit-muted activity-gone-line", text: t("activity.tab.logs_left.none") }));
        return;
      }
      const list = el("ul", { class: "kit-rows activity-logs-left" });
      kit.append(list, left.map(function (l) {
        const when = l.at && !Number.isNaN(Date.parse(l.at)) ? new Date(l.at).toLocaleString() : "";
        return el("li", { class: "kit-row" }, [
          // Fix (links-vs-quiet-buttons rule 4): several adjacent open-file links read as one phrase, so each is a
          // quiet row button (the row rule draws it) with the go-to-file icon; opening a log shows no busy state.
          kit.button({
            copyPath: true, label: l.label, kind: "secondary", icon: "go-to-file", busyOnClick: false,
            title: t("activity.tab.logs_left.open", { name: l.label }), onClick: function () { ctx.openRef(l.ref); }
          }),
          when ? el("span", { class: "kit-muted", text: when }) : null
        ]);
      }));
      // The shared fold and count pill (style guide 7.14); closed until the person opens it, remembered by row.
      goneFold = kit.fold({
        id: "activity-logs-left:" + next.id, title: t("activity.tab.logs_left.title"),
        count: left.length, countLabel: kit.tp("activity.tab.logs_left.count", left.length), children: [list]
      });
      goneFold.update({ count: left.length, countLabel: kit.tp("activity.tab.logs_left.count", left.length) });
      gone.appendChild(goneFold.node);
    }
    return {
      node: node,
      /** Bring the row to a new state, changing only what changed. */
      update: function (next, selectedId) {
        item = next;
        label.textContent = next.label;
        mark.update({ level: LEVELS[next.state] || "neutral", word: t("activity.tab.state." + next.state) });
        project.textContent = next.project || "";
        project.hidden = !next.project;
        const origin = startedBy(next);
        const bodyDetail = detailLine(next);
        detail.textContent = bodyDetail && origin ? bodyDetail + " · " + origin : bodyDetail || origin;
        const showBar = next.state === "running" || (next.state === "paused" && next.total);
        progress.node.hidden = !showBar;
        if (showBar) { progress.update({ done: next.done, total: next.total }); }
        pace.textContent = paceLine(next);
        note.textContent = next.note || "";
        note.hidden = !next.note;
        kit.statusFrame(note, next.note && next.noteLevel === "attention" ? "attention" : null);
        pick.setAttribute("aria-pressed", next.id === selectedId ? "true" : "false");
        node.classList.toggle("is-selected", next.id === selectedId);
        ensureSlot(next.id);
        drawGone(next);
        failedFix.hidden = !(next.state === "failed" && !next.logGone && next.actions.indexOf("openLog") < 0);
        const rowActions = next.actions.slice();
        // Fix ('Log removed or moved' plain-info rule): a row whose log is gone renders as plain neutral info with the
        // remaining-logs fold and no extra row action buttons injected into .activity-actions.
        if (!next.logGone) {
          // Offer the setting when the row is held by the daily GPU-hours cap. Fix: Run Now was added here too, but the
          // helper keeps the cap for Run Now (admission.RUN_NOW_EXEMPT), so that click started nothing.
          if (isGpuLimitWait(next)) {
            if (rowActions.indexOf("gpuLimitConfig") < 0) {
              rowActions.unshift("gpuLimitConfig");
            }
          }
          // Fix (shared button base-class guard): expose project navigation as a standard kit.button in .activity-actions.
          if (next.project && rowActions.indexOf("openProject") < 0) {
            rowActions.push("openProject");
          }
          // Fix (empty-actions parity): append Copy JSON only on rows that carry actions so plain-info rows stay button-free.
          if (rowActions.length > 0 && rowActions.indexOf("copyJson") < 0) {
            rowActions.push("copyJson");
          }
        }
        const key = rowActions.join(",");
        if (key !== controlsKey) {
          controlsKey = key;
          actions.replaceChildren();
          // Screen density: a running row carried nine buttons. The first two it offers, in order of use, stay on the
          // row with their words; every other one is in the row's "..." menu under its own words.
          const front = FRONT_CONTROLS.filter(function (c) { return rowActions.indexOf(c) >= 0; }).slice(0, 2);
          const rest = rowActions.filter(function (c) { return front.indexOf(c) < 0; });
          const menu = rest.length ? kit.menu({ label: t("activity.tab.row_menu", { job: item.label }), items: rest.map(function (c) {
            return { id: c, icon: CONTROL_ICONS[c], label: controlLabel(c), copyPath: c === "openLog" && Boolean(item.logRef) };
          }), onSelect: function (c, copy) {
            if (copy) { ctx.send({ type: "openRef", ref: item.logRef, copy: true }); } else { act(item, c, ctx, null, null); }
          } }) : null;
          kit.append(actions, front.map(function (control) {
            // Pause and Stop look pressed at once (7.9); the next state ends it.
            // Force Stop runs at once (it is reversible: the job waits paused and Resume goes on), so no confirm; its
            // tooltip says beforehand what it ends and what happens to the text in flight.
            // Run Now is the row's one go button, so it alone is primary.
            const labelText = controlLabel(control);
            let btn = null;
            btn = kit.button({
              label: labelText, kind: control === "runNow" || control === "fixLists" ? "primary" : "secondary",
              icon: CONTROL_ICONS[control],
              // Fix (7.9 busy state): tab-switching and local clipboard/file openers complete synchronously without a host reply,
              // so openProject joins openLog, copyJson and gpuLimitConfig in skipping the busy spinner.
              busyOnClick: control !== "openLog" && control !== "openProject" && control !== "copyJson" && control !== "gpuLimitConfig",
              // Open Log on a row gets its Copy Path twin (the run's log path); the row's other controls do not.
              copyPath: control === "openLog",
              ariaLabel: labelText,
              title: CONTROL_HINTS[control] ? t(CONTROL_HINTS[control]) : labelText,
              onClick: function (event) { act(item, control, ctx, btn, event); }
            });
            return btn;
          }).concat(menu ? [menu.button] : []));
        }
      }
    };
  }

  let holder = null;
  let parts = null;
  let rows = null;
  let text = null;
  let shownText = null;
  let timer = null;

  /** Start the tail timer while the shown log runs; stop it otherwise. A test DOM has no timers. */
  function schedule(live, ctx) {
    if (!live) { stop(); return; }
    if (timer || typeof root.setInterval !== "function") { return; }
    // The tail request is a plain send; a failure is reported and drawn once in the tab (not on every tick).
    timer = root.setInterval(kit.guardTick("activity: refresh the shown log", function () { ctx.op("tail"); },
      function () { return holder; }), TAIL_MS);
  }

  /** Stop the tail timer. */
  function stop() {
    if (timer) { root.clearInterval(timer); }
    timer = null;
  }

  /** Put one list's rows in order, reusing kept rows by id and dropping the ones gone. */
  function drawList(name, items, selectedId, ctx) {
    const list = parts[name].list;
    const keep = rows[name];
    const seen = new Set();
    items.forEach(function (item, index) {
      seen.add(item.id);
      let row = keep.get(item.id);
      if (!row) {
        row = makeRow(ctx);
        keep.set(item.id, row);
      }
      row.update(item, selectedId);
      // Move the node only when it is not already in its place, so nothing under the pointer is touched.
      if (list.children[index] !== row.node) {
        list.insertBefore(row.node, list.children[index] || null);
      }
    });
    keep.forEach(function (row, id) {
      if (!seen.has(id)) {
        row.node.remove();
        keep.delete(id);
      }
    });
    parts[name].empty.hidden = items.length > 0;
    if (parts[name].fold) {
      parts[name].fold.update({ count: items.length, countLabel: String(items.length) });
    }
  }

  // Memory state to status level: working green, starting a spinner, a refusal or stop red, saving stopped amber.
  const MEMORY_LEVELS = { ready: "ok", starting: "checking", refused: "problem", failed: "problem", writes_stopped: "attention" };

  // The memory states whose line is a warning: each needs a next step in the same card (style guide 7.11).
  const MEMORY_FIX_KEYS = {
    refused: "activity.tab.memory.fix.refused", writes_stopped: "activity.tab.memory.fix.writes_stopped",
    failed: "activity.tab.memory.fix.failed"
  };

  /** The translation memory line: its node, and update(line) that changes its words in place (null hides it). */
  function memorySection(ctx) {
    const mark = kit.status({ level: "neutral", compact: true });
    const words = el("span", { class: "activity-memory-words" });
    const state = el("p", { class: "activity-memory-state" }, [mark.node, words]);
    const reason = el("p", { class: "kit-muted activity-memory-reason" });
    const queued = el("p", { class: "kit-muted activity-memory-queued" });
    // Fix (style guide 7.11): the red and amber memory lines named a state and nothing to do about it. The sentence says
    // what clears the state, and Open Background Helper is the button to the screen where the helper restarts the service.
    const fixWords = el("span", {});
    const fixButton = kit.button({
      label: t("projects.idle.open_settings"), icon: "arrow-right", busyOnClick: false,
      onClick: function () { ctx.send({ type: "switchTab", tab: "helper" }); }
    });
    const fix = el("p", { class: "kit-muted" }, [fixWords, fixButton]);
    fix.hidden = true;
    const node = el("div", { class: "activity-memory", role: "status" }, [state, reason, queued, fix]);
    node.hidden = true;
    return {
      node: node,
      update: function (line) {
        node.hidden = !line;
        // No line: the helper is not running or is older than the memory block.
        if (!line) { return; }
        const text = t("activity.tab.memory." + line.state);
        mark.update({ level: MEMORY_LEVELS[line.state] || "neutral", word: text, compact: true });
        words.textContent = text;
        // The helper's reason is technical English, so it goes on its own line as details.
        reason.textContent = line.reason ? t("activity.tab.memory.reason", { reason: line.reason }) : "";
        reason.hidden = !line.reason;
        queued.textContent = line.queued ? t("activity.tab.memory.queued", { n: kit.number(line.queued) }) : "";
        queued.hidden = !line.queued;
        // Only the warning states carry the fix line; working, starting, stopped and not-installed are plain information.
        const fixKey = MEMORY_FIX_KEYS[line.state];
        fix.hidden = !fixKey;
        fixWords.textContent = fixKey ? t(fixKey) + " " : "";
      }
    };
  }

  /** The note of the last click that changed less than asked. */
  function noteLine(note) {
    return note ? t("activity.tab.note." + note) : "";
  }

  /** The log beside the list: its title and buttons, then its text, keeping a reader scrolled up in place. */
  function drawLog(log, ctx) {
    parts.log.hidden = !log;
    if (!log) {
      text.textContent = "";
      shownText = null;
      parts.logTitle.textContent = "";
      return;
    }
    if (parts.logRef !== log.ref) {
      parts.logRef = log.ref;
      parts.logTitle.textContent = log.label;
      parts.logActions.replaceChildren(kit.button({
        copyPath: true, label: t("activity.tab.open_log"), kind: "secondary", busyOnClick: false,
        onClick: function () { ctx.openRef(log.ref); }
      }));
    }
    parts.logCut.hidden = !log.cut;
    text.setAttribute("aria-label", t("activity.tab.log_label", { name: log.label }));
    const body = log.text || t("activity.tab.log_empty");
    // The same text: nothing moves, so a reader scrolled up keeps the place.
    if (body === shownText) { return; }
    const atEnd = shownText === null || text.scrollTop + text.clientHeight >= text.scrollHeight - 4;
    text.textContent = body;
    shownText = body;
    if (atEnd) { text.scrollTop = text.scrollHeight; }
  }

  /** One list section: its title, its rows and its empty line. Waiting and Finished today are collapsible with a count pill. */
  function section(name) {
    const list = el("ul", { class: "kit-rows activity-rows" });
    const empty = el("p", { class: "kit-muted activity-empty", text: t("activity.tab.empty." + name) });
    if (name === "waiting" || name === "finished") {
      const fold = kit.fold({
        id: "activity-" + name, title: t("activity.tab.title." + name),
        class: "activity-section", count: 0, countLabel: "0", children: [list, empty]
      });
      return { node: fold.node, list: list, empty: empty, fold: fold };
    }
    const node = el("section", { class: "activity-section", "aria-label": t("activity.tab.title." + name) },
      [el("h3", { class: "activity-title", text: t("activity.tab.title." + name) }), list, empty]);
    return { node: node, list: list, empty: empty, fold: null };
  }

  /**
   * "Also on this PC" (plan section 3, item 6), folded and neutral: the Saropa processes the operating system lists.
   * Opening the fold reads them once; Look Again reads them again. Rows are only information, with no controls.
   */
  function othersSection(ctx) {
    const list = el("ul", { class: "kit-rows activity-rows" });
    const line = el("p", { class: "kit-muted activity-empty", role: "status" });
    const again = kit.button({ label: t("activity.tab.others_again"), kind: "secondary", onClick: function () { ctx.op("processes"); } });
    // The shared fold (style guide 7.17: every collapsible header shows a pill): the pill counts the processes read, "0" until
    // the first opening reads them. The old CSS class stays so the summary's pointer style and the section spacing still apply.
    const fold = kit.fold({
      id: "activity-others", title: t("activity.tab.title.others"), class: "activity-section activity-others",
      count: 0, countLabel: kit.tp("activity.tab.others.count", 0),
      children: [el("p", { class: "kit-muted", text: t("activity.tab.others_intro") }), line, list, again]
    });
    const node = fold.node;
    let asked = false;
    kit.listen(node, "toggle", "activity othersSection: node toggle", function () {
      // The first opening reads the processes; later openings show the last read until Look Again.
      if (node.open && !asked) {
        asked = true;
        ctx.op("processes");
      }
    });
    let shown = null;
    return {
      node: node,
      update: function (others) {
        const key = JSON.stringify(others);
        if (key === shown) { return; }
        shown = key;
        const rows = others ? others.rows : [];
        // The header pill follows the rows read (0 while nothing is read yet), so a closed fold still says what is inside.
        fold.update({ count: rows.length, countLabel: kit.tp("activity.tab.others.count", rows.length) });
        line.textContent = !others ? "" : others.reading ? t("activity.tab.others_reading")
          : rows.length ? "" : t("activity.tab.others_none");
        line.hidden = !line.textContent;
        list.replaceChildren();
        kit.append(list, rows.map(function (r) {
          return el("li", { class: "kit-row activity-other" }, [
            el("span", { class: "activity-line" }, [
              kit.icon(r.model ? "loading" : "server-process", { spin: r.model }),
              el("span", { class: "activity-label", text: r.label }),
              r.project ? el("span", { class: "kit-muted", text: r.project }) : null
            ]),
            r.detail ? el("span", { class: "kit-muted activity-detail", text: r.detail }) : null,
            // A process that writes a log offers it with the same button and Copy Path as a job row.
            r.logRef ? el("div", { class: "kit-actions activity-actions" }, [kit.button({
              label: controlLabel("openLog"),
              kind: "secondary", icon: CONTROL_ICONS.openLog, busyOnClick: false, copyPath: true,
              onClick: function () { ctx.openRef(r.logRef); }
            })]) : null
          ]);
        }));
      }
    };
  }

  /**
   * "Logs and settings files": where the logs and the all-projects settings files are, shown whether or not anything
   * runs. Each path is the button that opens it (a folder, or a file not made yet, shows the folder in the file
   * manager), with Copy Path beside it. A missing one says "Not made yet." as plain information.
   */
  function filesSection(ctx) {
    const list = el("ul", { class: "kit-rows activity-rows" });
    const note = el("p", { class: "kit-muted activity-empty", role: "status" });
    const fold = kit.fold({
      id: "activity-files", title: t("activity.tab.title.files"),
      class: "activity-section", count: 0, countLabel: "0", children: [list, note]
    });
    const node = fold.node;
    let shown = null;
    /** The opener of one row: an existing file opens by its token; anything else goes through the tab's ops. */
    function opener(row) {
      const file = !!row.ref;
      return kit.button({
        label: row.path, kind: "secondary", icon: file ? "go-to-file" : "folder-opened", busyOnClick: false,
        title: file ? t("activity.tab.files.open_file") : t("activity.tab.files.open_folder"),
        ariaLabel: t("activity.tab.files." + row.what),
        copyPath: file ? true : function () { ctx.op("fileCopy", { id: row.id }); },
        onClick: function () { if (file) { ctx.openRef(row.ref); } else { ctx.op("fileReveal", { id: row.id }); } }
      });
    }
    return {
      node: node,
      update: function (files) {
        // A host that cannot say where the files are sends no rows: no empty heading.
        const fileRows = files ? files.rows : [];
        node.hidden = !files || !fileRows.length;
        fold.update({ count: fileRows.length, countLabel: String(fileRows.length) });
        note.textContent = files && files.note ? t("activity.tab.files.note." + files.note) : "";
        note.hidden = !note.textContent;
        // Rows are rebuilt only when a path or its presence changes, so a button under the pointer stays.
        const key = JSON.stringify(files && files.rows);
        if (key === shown) { return; }
        shown = key;
        list.replaceChildren();
        kit.append(list, fileRows.map(function (row) {
          return el("li", { class: "kit-row activity-file" }, [
            el("span", { class: "activity-label", text: t("activity.tab.files." + row.what) }),
            row.exists ? null : el("span", { class: "kit-muted", text: t("activity.tab.files.not_made") }),
            row.path ? opener(row) : null
          ]);
        }));
      }
    };
  }

  root.SaropaScreen.register("activity", {
    /** Called once: the three lists, the held-line card and the log beside them. */
    mount: function (node, ctx) {
      holder = el("div", { class: "kit-tab activity-tab" });
      node.appendChild(holder);
      parts = {};
      rows = {};
      LISTS.forEach(function (name) {
        parts[name] = section(name);
        rows[name] = new Map();
      });
      // After a PC restart or a helper crash the helper's line waits for one Resume Line (owner ruling).
      parts.held = el("div", { class: "activity-held", role: "status" }, [
        el("p", { text: t("activity.tab.held") }),
        kit.button({ label: t("activity.tab.resume_line"), kind: "primary", onClick: function () { ctx.op("resumeLine"); } })
      ]);
      parts.held.hidden = true;
      parts.helper = el("p", { class: "kit-muted activity-helper", text: t("activity.tab.helper_off") });
      parts.helper.hidden = true;
      // The translation memory: one line for its state, a details line for the helper's reason, and the outbox count.
      parts.memory = memorySection(ctx);
      parts.note = el("p", { class: "activity-note", role: "status" });
      // The rows beyond the first five finished today stay in this screen, in a fold under the list (the old line sent
      // the person to the Logs tab). They are drawn like any other finished row, so Open Log and selection work.
      parts.finishedRest = { list: el("ul", { class: "kit-rows activity-rows" }), empty: el("p", { hidden: true }) };
      rows.finishedRest = new Map();
      parts.moreFold = kit.fold({
        id: "activity-finished-more", title: t("activity.tab.finished_more.title"),
        // 0 until update() counts the rows (the fold is hidden while 0), so the header never exists without its pill.
        count: 0, countLabel: kit.tp("activity.tab.finished_more.count", 0),
        children: [parts.finishedRest.list]
      });
      parts.moreFold.node.hidden = true;
      parts.finished.node.appendChild(parts.moreFold.node);
      parts.logTitle = el("h3", { class: "activity-title" });
      parts.logActions = el("div", { class: "kit-actions" });
      parts.logCut = el("p", { class: "kit-muted", text: t("activity.tab.log_cut") });
      parts.logRef = null;
      text = el("pre", { class: "activity-log-text", tabindex: "0" });
      shownText = null;
      parts.log = el("section", { class: "activity-log", "aria-label": t("activity.tab.log_title") },
        [parts.logTitle, parts.logActions, parts.logCut, text]);
      parts.log.hidden = true;
      parts.others = othersSection(ctx);
      parts.files = filesSection(ctx);
      // A job control the helper refused (Pause, Resume, Cancel, Resume Line) says why here, in the list that was
      // clicked, with the button that clears it (RunService.report with the "jobs" anchor), never at the top of the screen.
      const lists = el("div", { class: "activity-lists" },
        [kit.runSlot("jobs"), parts.held, parts.helper, parts.memory.node, parts.note, parts.now.node, parts.waiting.node, parts.finished.node,
          // Where files are and what else runs on this PC is looked up now and then (screen density).
          kit.more({ id: "activity.more", children: [parts.files.node, parts.others.node] }).node]);
      holder.replaceChildren(el("div", { class: "activity-body" }, [lists, parts.log]));
    },
    /** A new view model: change the rows in place, then the log. */
    update: function (state, ctx) {
      if (!parts) { return; }
      const selectedId = state.log ? state.log.id : null;
      LISTS.forEach(function (name) { drawList(name, state[name] || [], selectedId, ctx); });
      parts.held.hidden = !(state.helper && state.helper.held);
      parts.helper.hidden = !state.helper || state.helper.known;
      parts.memory.update(state.memory || null);
      parts.note.textContent = noteLine(state.note);
      parts.note.hidden = !state.note;
      drawList("finishedRest", state.finishedRest || [], selectedId, ctx);
      const more = state.finishedMore || 0;
      parts.moreFold.node.hidden = !more;
      if (more) { parts.moreFold.update({ count: more, countLabel: kit.tp("activity.tab.finished_more.count", more) }); }
      parts.others.update(state.others || null);
      parts.files.update(state.files || null);
      drawLog(state.log, ctx);
      schedule(!!(state.log && state.log.live), ctx);
      // Any button that showed busy for a click is answered by this state (7.9).
      kit.clearBusy(holder);
    },
    destroy: function () {
      stop();
      if (holder) { holder.remove(); }
      holder = null;
      parts = null;
      rows = null;
      text = null;
      shownText = null;
    }
  });
})(typeof window !== "undefined" ? window : globalThis);
