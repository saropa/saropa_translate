/*
 * Setup > Projects tab (UI plan 4.3b, owner ruling: one central page). The tool-wide list of projects in the
 * owner's priority order, each with only "Background runs: On / Off", Move Up / Move Down and Open (a new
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

  /** The row's "Background runs" switch: one click saves; it flips and says Saving at once. */
  function switchOf(row, state, ctx) {
    const busy = state.busy && state.busy.name === row.name && state.busy.what === "include";
    const on = busy ? !row.on : row.on;
    const sw = el("button", { type: "button", class: "set-switch", role: "switch", "aria-checked": String(Boolean(on)),
      "aria-label": t("projects.row.switch_name", { name: row.name }) },
      el("span", { class: "set-switch-track", "aria-hidden": "true" }, el("span", { class: "set-switch-thumb" })));
    // Another row saving: wait, so two changes never race on the one list file.
    sw.disabled = Boolean(state.busy);
    const words = el("span", { class: "kit-muted", role: "status", text: busy ? t("projects.row.saving") : t(on ? "projects.row.on" : "projects.row.off") });
    sw.addEventListener("click", function () {
      sw.setAttribute("aria-checked", String(!row.on));
      sw.disabled = true;
      words.textContent = t("projects.row.saving");
      ctx.op("include", { name: row.name, on: !row.on });
    });
    return el("span", { class: "projects-switch" }, [el("span", { text: t("projects.row.switch") }), sw, words]);
  }

  /** The Open button: the project's folder in a new window, where its own settings are made. */
  function openButton(row, state, ctx, kind) {
    if (!state.canOpen) { return null; }
    const busy = state.busy && state.busy.name === row.name && state.busy.what === "open";
    return kit.button({ label: busy ? t("projects.row.opening") : t("projects.row.open"), icon: "folder-opened", kind: kind || "secondary",
      ariaLabel: t("projects.row.open_name", { name: row.name }), disabled: Boolean(state.busy),
      onClick: function () { ctx.op("open", { name: row.name }); } });
  }

  /** The row's idle line while idle runs are on; a blocked one names its fix (Open) beside it. */
  function idleLine(row, state, ctx) {
    if (!row.idle) { return null; }
    const blocked = row.idle === "blocked_changes" || row.idle === "blocked_unreadable";
    // Waiting and nothing-to-do are neutral info; a blocked row is a warning with Open as its fix.
    return noteLine(blocked ? "attention" : null, t("projects.idle." + row.idle), blocked ? openButton(row, state, ctx, "action") : null);
  }

  /** The row's result line after a refused click: the tool's words, Try Again, and Open Log when one was written. */
  function rowNote(row, state, ctx) {
    const n = state.note;
    if (!n || n.name !== row.name) { return null; }
    const words = n.code === "refused" ? t("projects.note.refused", { message: n.text || "" }) : t("projects.note." + n.code);
    const retry = n.retry ? kit.button({ label: t("projects.retry"), icon: "refresh", kind: "action", busyOnClick: false,
      disabled: Boolean(state.busy), onClick: function () { ctx.op(n.retry.op, n.retry.args); } }) : null;
    const log = n.logRef ? kit.button({ label: t("projects.open_log"), icon: "go-to-file", busyOnClick: false,
      onClick: function () { ctx.openRef(n.logRef); } }) : null;
    return noteLine("attention", words, [retry, log]);
  }

  /** One project: place, name, folder, switch, arrows and Open, then its idle line and result line. */
  function projectRow(row, state, ctx) {
    const busy = Boolean(state.busy);
    const up = kit.iconButton("arrow-up", t("projects.row.up", { name: row.name }), function () { ctx.op("move", { name: row.name, direction: "up" }); });
    const down = kit.iconButton("arrow-down", t("projects.row.down", { name: row.name }), function () { ctx.op("move", { name: row.name, direction: "down" }); });
    // The first row cannot go up and the last cannot go down; nothing moves while a save runs.
    up.disabled = busy || !row.canUp;
    down.disabled = busy || !row.canDown;
    return el("li", { class: "projects-row", "aria-label": row.name }, [
      el("div", { class: "projects-line" }, [
        el("span", { class: "projects-name" }, [
          el("span", { class: "kit-muted projects-rank", text: t("projects.row.rank", { rank: row.rank }) }),
          el("strong", { text: row.name }),
          row.here ? el("span", { class: "kit-muted", text: t("projects.row.here") }) : null
        ]),
        switchOf(row, state, ctx),
        el("span", {}, [up, down]),
        row.here ? null : openButton(row, state, ctx)
      ]),
      el("span", { class: "kit-muted projects-path", text: row.folder }),
      idleLine(row, state, ctx),
      rowNote(row, state, ctx)
    ]);
  }

  /** The headline: counts, what the order is for, and the idle switch's state with Open Settings when it is off. */
  function head(state, ctx) {
    const on = state.rows.filter(function (r) { return r.on; }).length;
    return [
      kit.headline({ tone: "info", title: tp("projects.headline", state.rows.length, { on: on }), detail: t("projects.headline.detail"),
        checkedAt: state.checkedAt }),
      // Neutral: idle runs being off is a choice, not a fault; the way to change it is named beside it.
      state.idleOn === false ? noteLine(null, t("projects.idle.off"), kit.button({ label: t("projects.idle.open_settings"), icon: "settings-gear",
        busyOnClick: false, onClick: function () { ctx.send({ type: "switchTab", tab: "settings" }); } })) : null
    ];
  }

  /** The list card, or the empty list with its way out. */
  function listCard(state, ctx) {
    const note = state.note && !state.rows.some(function (r) { return r.name === state.note.name; })
      ? noteLine(null, t("projects.note." + state.note.code)) : null;
    if (!state.rows.length) {
      return [kit.empty(t("projects.empty"), { label: t("projects.empty.open_folder"), onClick: function () { ctx.command("vscode.openFolder"); } }), note];
    }
    return el("section", { class: "projects-card", "aria-label": t("projects.title") }, [
      el("h3", { class: "projects-title", text: t("projects.title") }),
      el("ul", { class: "projects-list" }, state.rows.map(function (r) { return projectRow(r, state, ctx); })),
      // A click on a project that left the list: said once under the list (nothing changed).
      note
    ]);
  }

  /** The failed read, with Try Again and Open Log in the same card. */
  function failed(state, ctx) {
    return kit.failure({ line: (state.error && state.error.line) || t("projects.failed.line"), fix: t("projects.failed.fix"),
      retry: { label: t("projects.retry"), onClick: function () { ctx.op("recheck"); } },
      onOpenLog: state.error && state.error.logRef ? function () { ctx.openRef(state.error.logRef); } : null });
  }

  let holder = null;
  let slots = null;
  let first = null;

  root.SaropaScreen.register("projects", {
    /** Called once: skeleton rows until the first state arrives. */
    mount: function (node, ctx) {
      holder = el("div", { class: "kit-tab projects-tab" });
      node.appendChild(holder);
      first = kit.firstCheck("cards", ctx.frame() && ctx.frame().rechecking);
      holder.appendChild(first.node);
      slots = null;
    },
    /** A new view model: redraw only the parts that changed. */
    update: function (state, ctx) {
      if (state.status === "loading") {
        // Still the first read: the skeleton stays.
        return;
      }
      first = null;
      if (!slots) {
        slots = { failed: slot("projects-slot"), head: slot("projects-slot"), list: slot("projects-slot") };
        holder.replaceChildren(slots.failed.node, slots.head.node, slots.list.node);
      }
      // A failed recheck keeps the last good list under the failure card (style guide 4).
      const bad = state.status === "failed" || state.lastGood;
      slots.failed.draw(bad ? [state.status, state.error] : null, function () { return bad ? failed(state, ctx) : null; });
      if (state.status === "failed") {
        slots.head.draw(null, function () { return null; });
        slots.list.draw(null, function () { return null; });
        return;
      }
      slots.head.draw([state.rows.length, state.rows.map(function (r) { return r.on; }), state.checkedAt, state.idleOn],
        function () { return head(state, ctx); });
      slots.list.draw([state.rows, state.busy, state.note, state.canOpen], function () { return listCard(state, ctx); });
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
    }
  });
})(typeof window !== "undefined" ? window : globalThis);
