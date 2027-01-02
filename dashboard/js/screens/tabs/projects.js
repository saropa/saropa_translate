/*
 * Setup > Projects tab (UI plan 4.3b, owner ruling: one central page). The tool-wide list of projects in the
 * owner's priority order, each with only a "Background" switch, Move Up / Move Down and Open Project (a new
 * window, where the project's own settings are made). The view model is built by
 * extension/src/screens/tabs/projects.ts (ProjectsView).
 *
 * Each part has its own slot and is redrawn only when its own data changes, so the focused control survives a
 * redraw. Every warning carries its fix in the same row or card (style guide 7.11); "off" is neutral.
 */
(function (root) {
  "use strict";

  const kit = root.SaropaKit;
  const el = kit.el;
  const t = root.SaropaI18n.t;
  const tp = kit.tp;

  /** A holder that redraws only when the data it shows changes. */
  function slot(className) {
    const node = el("div", { class: className });
    let shown = null;
    return {
      node: node,
      draw: function (data, build) {
        const key = JSON.stringify(data);
        if (key === shown) { return; }
        shown = key;
        node.replaceChildren();
        kit.append(node, build());
      }
    };
  }

  /** One status line: a plain icon and word (none for neutral info), the sentence, and the button that clears it. */
  function noteLine(level, text, actions) {
    return el("p", { class: "projects-note", role: "status" }, [
      level ? kit.status({ level: level, compact: true }).node : null,
      el("span", { text: text }),
      actions || null
    ]);
  }

  /**
   * The row's "Background" switch: one click saves; it flips and says Saving at once. The switch itself shows
   * on or off (thumb and color) and tells screen readers through aria-checked, so no "On"/"Off" word repeats it.
   */
  function switchOf(row, state, ctx) {
    const busy = state.busy && state.busy.name === row.name && state.busy.what === "include";
    const on = busy ? !row.on : row.on;
    const sw = el("button", { type: "button", class: "set-switch", role: "switch", "aria-checked": String(Boolean(on)),
      // The name carries the project, so a screen reader can tell the rows apart; the title says what it does.
      "aria-label": t("projects.row.switch_name", { name: row.name }), title: t("projects.row.switch_tip") },
      el("span", { class: "set-switch-track", "aria-hidden": "true" }, el("span", { class: "set-switch-thumb" })));
    // Another row saving: wait, so two changes never race on the one list file.
    sw.disabled = Boolean(state.busy);
    // Empty unless saving; kept in the page so screen readers announce "Saving" when it is filled.
    const words = el("span", { class: "kit-muted", role: "status", text: busy ? t("projects.row.saving") : "" });
    kit.listen(sw, "click", "projects switchOf: sw click", function () {
      const wasWords = words.textContent;
      sw.setAttribute("aria-checked", String(!row.on));
      sw.disabled = true;
      words.textContent = t("projects.row.saving");
      // Fix: when the tool refused the change or changed nothing, no state redrew this row, so the switch stayed flipped
      // and disabled with "Saving" beside it. The revert restores the saved value, the words and the enabled look, and
      // the row's card says nothing was changed (Try Again is the same click).
      kit.optimisticUnchanged(sw, function () {
        sw.setAttribute("aria-checked", String(Boolean(row.on)));
        sw.disabled = Boolean(state.busy);
        words.textContent = wasWords;
      });
      ctx.op("include", { name: row.name, on: !row.on });
    });
    // The tooltip is on the visible word too, not only on the small switch.
    return el("span", { class: "projects-switch" }, [el("span", { text: t("projects.row.switch"), title: t("projects.row.switch_tip") }), sw, words]);
  }

  /** True when the row's idle job cannot be made, so its idle line is a warning with a fix. */
  function isBlocked(row) {
    return row.idle === "blocked_changes" || row.idle === "blocked_unreadable";
  }

  /** The Open Project button: the project's folder in a new window, where its own settings are made. */
  function openButton(row, state, ctx, kind) {
    if (!state.canOpen) { return null; }
    const busy = state.busy && state.busy.name === row.name && state.busy.what === "open";
    // The label says what opens and where: a bare "Open" named neither.
    return kit.button({ label: busy ? t("projects.row.opening") : t("projects.row.open"), icon: "folder-opened", kind: kind || "secondary",
      ariaLabel: t("projects.row.open_name", { name: row.name }), disabled: Boolean(state.busy),
      onClick: function () { ctx.op("open", { name: row.name }); } });
  }

  /** The fix of a row whose files cannot be read: open the file at fault, check again, open where it is fixed. */
  function unreadableFixes(row, state, ctx) {
    const file = row.problem && row.problem.file;
    const checking = state.busy && state.busy.name === row.name && state.busy.what === "check";
    return [
      file ? kit.button({ label: t("projects.row.open_file", { name: file.name }), icon: "go-to-file", busyOnClick: false,
        onClick: function () { ctx.openRef(file.ref); } }) : null,
      kit.button({ label: t(checking ? "projects.row.checking" : "projects.row.check_again"), icon: "refresh",
        disabled: Boolean(state.busy), onClick: function () { ctx.op("check_again", { name: row.name }); } }),
      // This window's project is already open: a new window of the same folder fixed nothing, so its fix is
      // its own Languages page. Gray, not blue: the tab keeps one blue button.
      row.here
        ? kit.button({ label: t("projects.row.open_languages"), kind: "secondary", busyOnClick: false,
          onClick: function () { ctx.command("saropaTranslate.openScreen", ["languages", { section: "files" }]); } })
        : openButton(row, state, ctx)
    ];
  }

  /** The sentence of an unreadable row: what failed, why and what to do. */
  function unreadableText(row) {
    const ref = kit.enc(row.folder || row.name);
    const suffix = row.here ? "_here" : "";
    const problem = row.problem;
    // No settings anywhere is its own fix (save them); otherwise the helper's reason is shown as it is.
    if (problem && problem.noSettings) { return t("projects.idle.no_settings" + suffix, { ref: ref }); }
    if (problem && problem.reason) { return t("projects.idle.blocked_unreadable_why", { reason: problem.reason }); }
    return t("projects.idle.blocked_unreadable" + suffix, { ref: ref });
  }

  /** The row's idle line; a warning names its fix beside it, a protected project's line is plain information. */
  function idleLine(row, state, ctx) {
    // "waiting" is the normal state the tab's intro sentence already states, so no card repeats it.
    if (!row.idle || row.idle === "waiting") { return null; }
    if (row.idle === "blocked_changes") {
      // Allowed right here in one click: the line it leaves offers Undo.
      return noteLine("attention", t("projects.idle.blocked_changes"), kit.allowButton({ state: "needed", switch: row.allow,
        primary: false, disabled: Boolean(state.busy), onSwitch: function (token) { ctx.confirm(token); } }));
    }
    if (row.idle === "blocked_unreadable") {
      return noteLine("attention", unreadableText(row), unreadableFixes(row, state, ctx));
    }
    // Waiting, nothing to do and read-only are neutral info: nothing is wrong and nothing can be pressed.
    return noteLine(null, t("projects.idle." + row.idle), null);
  }

  /** The row's result line after a refused click: the tool's words, Try Again, and Open Log when one was written. */
  function rowNote(row, state, ctx) {
    const n = state.note;
    if (!n || n.name !== row.name) { return null; }
    const words = n.code === "refused" || n.code === "allow_failed" ? t("projects.note." + n.code, { message: n.text || "" })
      : t("projects.note." + n.code);
    // Fix (UX redesign 5.2): gray, not the blue "action" kind; the tab keeps one blue button.
    const retry = n.retry ? kit.button({ label: t("projects.retry"), icon: "refresh", kind: "secondary", busyOnClick: false,
      disabled: Boolean(state.busy), onClick: function () { ctx.op(n.retry.op, n.retry.args); } }) : null;
    const log = n.logRef ? kit.button({ copyPath: true, label: t("projects.open_log"), icon: "go-to-file", busyOnClick: false,
      onClick: function () { ctx.openRef(n.logRef); } }) : null;
    // An approval change that worked is plain information; the allowed line carries its Undo.
    const done = n.code === "allowed" || n.code === "disallowed";
    const undo = n.code === "allowed" ? kit.button({ label: t("projects.undo"), icon: "discard", kind: "secondary",
      disabled: Boolean(state.busy), onClick: function () { ctx.op("disallow", { name: row.name }); } }) : null;
    return noteLine(done ? null : "attention", words, [retry, undo, log]);
  }

  /** One project: place, name, folder, switch, arrows and Open, then its idle line and result line. */
  function projectRow(row, state, ctx) {
    const busy = Boolean(state.busy);
    // The order is changed now and then, so it is in the row's menu, not two more buttons on every row. The first row
    // cannot go up and the last cannot go down; nothing moves while a save runs.
    const order = kit.menu({ label: t("projects.row.menu", { name: row.name }), items: [
      { id: "up", icon: "arrow-up", label: t("projects.row.up", { name: row.name }), disabled: busy || !row.canUp },
      { id: "down", icon: "arrow-down", label: t("projects.row.down", { name: row.name }), disabled: busy || !row.canDown }],
    onSelect: function (id) { ctx.op("move", { name: row.name, direction: id }); } });
    const movable = state.rows.length > 1;
    return el("li", { class: "projects-row", "aria-label": row.name }, [
      el("div", { class: "projects-line" }, [
        el("span", { class: "projects-name" }, [
          el("span", { class: "kit-muted projects-rank", text: t("projects.row.rank", { rank: row.rank }) }),
          el("strong", { text: row.name }),
          row.here ? el("span", { class: "kit-muted", text: t("projects.row.here") }) : null,
          // Neutral info while a helper job of this project runs: the badge, then the job's current item when Activity has one.
          row.running ? el("span", { class: "projects-running", title: t("projects.row.running_tip"), text: t("projects.row.running") }) : null,
          row.running && row.runningItem ? el("span", { class: "kit-muted", text: row.runningItem }) : null
        ]),
        switchOf(row, state, ctx),
        el("span", { class: "projects-moves" }, [movable ? order.button : null,
          // Fix: a move showed nothing until the new order arrived.
          state.busy && state.busy.name === row.name && state.busy.what === "move"
            ? el("span", { class: "kit-muted", role: "status", text: t("projects.row.saving") }) : null]),
        // An unreadable row's Open is the one beside its warning; a second, identical one is not drawn.
        row.here || row.idle === "blocked_unreadable" ? null : openButton(row, state, ctx)
      ]),
      el("span", { class: "kit-muted projects-path", text: row.folder }),
      idleLine(row, state, ctx),
      rowNote(row, state, ctx)
    ]);
  }

  /** Open Background Helper (W11: the idle switch and its card left Settings). Gray everywhere (UX redesign 5.2). */
  function settingsButton(ctx, kind) {
    return kit.button({ label: t("projects.idle.open_settings"), icon: "sync", kind: kind || "secondary",
      busyOnClick: false, onClick: function () { ctx.send({ type: "switchTab", tab: "helper" }); } });
  }

  /**
   * The headline: counts, what the order is for, and the idle runs' state with Open Settings when they are
   * off or cannot start.
   */
  function head(state, ctx) {
    const on = state.rows.filter(function (r) { return r.on; }).length;
    // The sentence about the order must not promise idle runs while they are off; an empty list has no order.
    const detail = state.rows.length ? t(state.idleOn === false ? "projects.headline.detail_off" : "projects.headline.detail") : null;
    return [
      kit.headline({ tone: "info", title: tp("projects.headline", state.rows.length, { on: on }), detail: detail }),
      // Neutral: idle runs being off is a choice, not a fault; the way to change it is named beside it.
      state.idleOn === false ? noteLine(null, t("projects.idle.off"), kit.tuck(settingsButton(ctx))) : null,
      // One line for what stops every idle run; Settings names the cause and its fix. No row claims to wait.
      // Fix (UX redesign 5.2): gray, not the blue "action" kind; the tab keeps one blue button.
      state.idleBlocked ? noteLine("attention", t("projects.idle.cannot_start"), settingsButton(ctx)) : null
    ];
  }

  /** The list card, or the empty list with its way out. */
  function listCard(state, ctx) {
    const note = state.note && !state.rows.some(function (r) { return r.name === state.note.name; })
      ? noteLine(null, t("projects.note." + state.note.code)) : null;
    if (!state.rows.length) {
      return [kit.empty(t("projects.empty"), { label: t("projects.empty.open_folder"), onClick: function () { ctx.command("vscode.openFolder"); } }), note];
    }
    // No title of its own: the tab and the headline above ("2 projects") already name the list, and a third
    // "Projects" said the same thing again. The name stays for screen readers.
    return el("section", { class: "projects-card", "aria-label": t("projects.title") }, [
      el("ul", { class: "projects-list" }, state.rows.map(function (r) { return projectRow(r, state, ctx); })),
      // A click on a project that left the list: said once under the list (nothing changed).
      note
    ]);
  }

  /**
   * W11: the developer-only list of every project and whether the tool may change it, read only. A protected project is
   * permanently read-only (plain information); not allowing changes is a valid choice, so it is neutral, never a warning.
   */
  function developerCard(state) {
    const list = state.developerProjects;
    if (!list) { return null; }
    return el("section", { class: "projects-card", "aria-label": t("projects.dev.title") }, [
      el("h3", { text: t("projects.dev.title") }),
      list.length ? el("ul", { class: "projects-list" }, list.map(function (p) {
        return el("li", { class: "projects-row" }, [
          el("div", { class: "projects-line" }, [el("strong", { text: p.name }),
            p.protected ? el("span", { class: "kit-muted" }, [kit.icon("lock"), el("span", { text: t("projects.dev.protected") })])
              : kit.status({ level: p.approved ? "ok" : "neutral", word: t(p.approved ? "projects.dev.approved" : "projects.dev.not_approved") }).node]),
          el("code", { class: "kit-path", text: p.path }),
          // The row's own link to that project's Languages page (the sentence below points to it).
          el("p", { class: "kit-muted" }, [el("span", { text: t("projects.dev.row_link", { ref: kit.enc(p.path || p.name) }) })])]);
      })) : el("p", { class: "kit-muted", text: t("projects.dev.none") }),
      // With no row there is nothing for the sentence to point to.
      list.length ? el("p", { class: "kit-muted", text: t("projects.dev.where") }) : null]);
  }

  /**
   * The failed read, with Try Again and Open Log in the same card, and the last good headline under its
   * "Last good check" label when an earlier list is shown.
   */
  function failed(state, ctx) {
    const error = state.error || {};
    const logRef = error.logRef || null;
    // The fix names the log only when one was written; a named cause brings its own words and button.
    const words = kit.causeProps(error, ctx, { line: error.line || t("projects.failed.line"),
      fix: t(logRef ? "projects.failed.fix" : "projects.failed.fix_no_log") });
    // Fix: Try Again changed nothing on screen while the list was being read.
    const trying = state.retrying ? kit.button({ label: t("projects.retrying"), icon: "refresh", disabled: true }) : null;
    return kit.failure(Object.assign(words, { fixButton: words.fixButton || trying ? [words.fixButton, trying] : null,
      retry: state.retrying ? null : { label: t("projects.retry"), onClick: function () { ctx.op("recheck"); } },
      onOpenLog: logRef ? function () { ctx.openRef(logRef); } : null,
      lastGood: state.status === "ok" ? { at: state.checkedAt, node: el("div", { class: "projects-slot" }, head(state, ctx)) } : null }));
  }

  /** Python or the tool files are missing: nothing here can be read until Setup > Engine fixes it. */
  function unavailable(prereq, ctx) {
    // Which of the three is missing: "Python or the tool files" left the reader to guess.
    const why = prereq === "no_python" || prereq === "old_python" ? prereq : "no_tool";
    return kit.unavailable({ title: t("projects.unavailable.title"), why: t("projects.unavailable." + why),
      action: { label: t("projects.unavailable.open_engine"), onClick: function () { ctx.send({ type: "switchTab", tab: "engines" }); } } });
  }

  /** True when node is one of this tab's buttons. */
  function ownButton(node) {
    return Boolean(node && holder && String(node.tagName).toLowerCase() === "button" && holder.contains(node));
  }

  /** What identifies a button across redraws: its accessible name (or words) and its project row. */
  function describe(button) {
    let at = button;
    while (at && !(at.classList && at.classList.contains("projects-row"))) { at = at.parentNode; }
    return { label: button.getAttribute("aria-label") || button.textContent, row: at ? at.getAttribute("aria-label") : null };
  }

  /** Every button under node, in page order. */
  function buttonsUnder(node, found) {
    Array.prototype.forEach.call(node.children || [], function (child) {
      if (String(child.tagName).toLowerCase() === "button") { found.push(child); }
      buttonsUnder(child, found);
    });
    return found;
  }

  /** True when the keyboard is nowhere in particular: unset, the page, or the tab's panel around the holder. */
  function focusFree() {
    const active = root.document.activeElement;
    return !active || active === root.document.body || Boolean(active.contains && active.contains(holder));
  }

  /**
   * Put the keyboard back on the button it was on before a redraw replaced it. While a save disables that
   * button it stays remembered; if it is still disabled afterwards (a row now first or last), its row's
   * first usable button takes the focus. Focus the person has moved elsewhere is never taken.
   */
  function restoreFocus(busy) {
    if (!holder || !wanted || !focusFree()) { return; }
    const buttons = buttonsUnder(holder, []);
    const same = buttons.filter(function (b) {
      const d = describe(b);
      return d.label === wanted.label && d.row === wanted.row;
    })[0];
    let target = same && !same.disabled ? same : null;
    if (!target && !busy && wanted.row) {
      target = buttons.filter(function (b) { return !b.disabled && describe(b).row === wanted.row; })[0] || null;
    }
    if (target) {
      target.focus();
      wanted = null;
    }
  }

  let holder = null;
  let slots = null;
  let first = null;
  // The button the keyboard was last on (describe()), kept while a redraw or a save takes it away.
  let wanted = null;

  root.SaropaScreen.register("projects", {
    /** Called once: skeleton rows until the first state arrives. */
    mount: function (node, ctx) {
      holder = el("div", { class: "kit-tab projects-tab" });
      node.appendChild(holder);
      first = kit.firstCheck("cards", ctx.frame() && ctx.frame().rechecking);
      holder.appendChild(first.node);
      slots = null;
      wanted = null;
      // Remember a button as it gets the keyboard: its click disables it before the redraw arrives.
      kit.listen(holder, "focusin", "projects restoreFocus: holder focusin", function (event) { if (ownButton(event.target)) { wanted = describe(event.target); } });
    },
    /** A new view model: redraw only the parts that changed. */
    update: function (state, ctx) {
      if (state.status === "loading") {
        // Still the first read: the skeleton stays.
        return;
      }
      first = null;
      if (!slots) {
        slots = { off: slot("projects-slot"), failed: slot("projects-slot"), head: slot("projects-slot"), list: slot("projects-slot"),
          dev: slot("projects-slot") };
        holder.replaceChildren(slots.off.node, slots.failed.node, slots.head.node, slots.list.node, slots.dev.node);
      }
      // The keyboard's button, read before this redraw removes it; focus moved elsewhere is forgotten.
      if (ownButton(root.document.activeElement)) {
        wanted = describe(root.document.activeElement);
      } else if (!focusFree()) {
        wanted = null;
      }
      const off = state.status === "unavailable";
      const listed = !off && state.status !== "failed";
      // A failed recheck keeps the last good list under the failure card (style guide 4).
      const bad = !off && (state.status === "failed" || state.lastGood);
      // checkedAt is in the key for the failed card, whose "Last good check" label shows it.
      const headParts = [state.rows.length, state.rows.map(function (r) { return r.on; }), state.checkedAt, state.idleOn, state.idleBlocked];
      slots.off.draw(off ? state.prereq : null, function () { return off ? unavailable(state.prereq, ctx) : null; });
      slots.failed.draw(bad ? [state.status, state.error, state.retrying, headParts] : null,
        function () { return bad ? failed(state, ctx) : null; });
      // With a last good list the headline sits inside the failure card, under its label.
      slots.head.draw(listed && !bad ? headParts : null, function () { return listed && !bad ? head(state, ctx) : null; });
      slots.list.draw(listed ? [state.rows, state.busy, state.note, state.canOpen] : null,
        function () { return listed ? listCard(state, ctx) : null; });
      // W11: the developer list, only while developer functions are on.
      slots.dev.draw(listed && state.developerProjects ? state.developerProjects : null, function () { return listed ? developerCard(state) : null; });
      // After the host's own redraw steps, which park focus on the panel when the focused control is gone.
      if (wanted && typeof root.setTimeout === "function") {
        const busy = Boolean(state.busy);
        // Returning the keyboard is a courtesy: a failure is reported and drawn in the tab, never fatal.
        root.setTimeout(kit.guard("projects: restore keyboard focus", function () { restoreFocus(busy); },
          function (report) { if (holder) { kit.showError(holder, report, { into: holder }); } }), 0);
      }
    },
    /** Only the first-check words follow the frame; results are redrawn by update(). */
    frame: function (frameState) {
      if (first) { first.update(frameState && frameState.rechecking); }
    },
    destroy: function () {
      if (holder) { holder.remove(); }
      holder = null;
      slots = null;
      first = null;
      wanted = null;
    }
  });
})(typeof window !== "undefined" ? window : globalThis);
