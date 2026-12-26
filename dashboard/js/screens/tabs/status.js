/*
 * Translate > Status tab: one row per project with a status, one percent and links. The view model is built by
 * extension/src/screens/tabs/status.ts (StatusView). No detail here: the language table is on Translate and the
 * texts are on Problems.
 *
 * Every warning carries its fix in the same row (style guide 7.11); everything else is neutral information.
 */
(function (root) {
  "use strict";

  const kit = root.SaropaKit;
  const el = kit.el;
  const t = root.SaropaI18n.t;
  const tp = kit.tp;

  let holder = null;
  let list = null;
  let shown = null;
  let chart = null;
  let first = null;

  /** A quiet row button that only opens something. */
  function opener(label, icon, onClick) {
    return kit.button({ label: label, icon: icon, busyOnClick: false, onClick: onClick });
  }

  /** The row's status sentence: one icon (none when neutral) and a few words. */
  function stateOf(row) {
    return el("span", { class: "status-state" }, [
      row.level ? kit.status({ level: row.level, compact: true }).node : null,
      el("span", { class: row.level ? null : "kit-muted", text: t("status.state." + row.state, { left: kit.number(row.left) }) })
    ]);
  }

  /** The buttons that clear the row's warning, then the links. A button with nothing to open is not drawn. */
  function buttons(row, state, ctx) {
    const screen = function (tab, args) { ctx.command("saropaTranslate.openScreen", args ? [tab, args] : tab); };
    const open = state.canOpen && !row.here
      ? kit.button({ label: t(row.opening ? "status.button.opening" : "status.button.open"), icon: "folder-opened",
        disabled: row.opening, onClick: function () { ctx.op("open", { name: row.name }); } })
      : null;
    const here = row.here ? [
      row.level === "checking" ? opener(t("status.button.activity"), "arrow-right", function () { screen("activity"); }) : null,
      row.state === "left" && row.level ? opener(t("status.button.translate"), "arrow-right", function () { screen("translate"); }) : null,
      row.state === "unreadable" ? opener(t("status.button.open_translate"), "arrow-right", function () { screen("translate"); }) : null,
      row.broken ? opener(t("status.button.problems"), "arrow-right", function () { screen("problems"); }) : null,
      opener(t("status.button.languages"), "list-unordered", function () { screen("translate"); }),
      opener(t("status.button.setup"), "settings-gear", function () { screen("languages"); })
    ] : [open];
    const file = function (kind, icon) {
      return row.links[kind] ? opener(t("status.button." + kind), icon, function () { ctx.openRef(row.links[kind]); }) : null;
    };
    return el("div", { class: "kit-actions" }, here.concat([
      file("config", "go-to-file"), file("log", "output"), file("report", "file"), file("handover", "account")]));
  }

  /** One project. */
  function rowNode(row, state, ctx) {
    return el("li", { class: "status-row", "aria-label": row.name, "data-anchor": "rule:" + row.name }, [
      el("div", { class: "status-line" }, [
        el("span", { class: "status-name" }, [
          el("strong", { text: row.name }),
          row.here ? el("span", { class: "kit-muted", text: t("status.row.here") }) : null
        ]),
        stateOf(row),
        // Warnings are their own number: a text with only a warning is done.
        row.warnings ? el("span", { class: "kit-muted", text: tp("status.row.warnings", row.warnings) }) : null,
        row.pct === null ? el("span", { class: "status-pct" })
          : el("strong", { class: "status-pct", "aria-label": t("status.row.pct_label", { pct: row.pct }),
            text: t("status.row.pct", { pct: row.pct }) }),
        row.checkedAt ? el("span", { class: "kit-muted" }, [kit.relTime(row.checkedAt, "status.row.checked")]) : null
      ]),
      row.setAside ? el("p", { class: "status-note kit-muted", text: tp("status.row.set_aside", row.setAside) }) : null,
      row.openFailed ? el("p", { class: "status-note", role: "alert", text: t("status.row.open_failed") }) : null,
      buttons(row, state, ctx),
      kit.undoLine(row.undo, ctx)
    ]);
  }

  /** The whole list, or the one card that says why there is none. */
  function content(state, ctx) {
    if (state.status === "unavailable") {
      return el("p", { role: "alert" }, [kit.status({ level: "attention", compact: true }).node, el("span", { text: t("status.unavailable") }),
        opener(t("status.unavailable.fix"), "arrow-right", function () { ctx.command("saropaTranslate.openScreen", "engines"); })]);
    }
    const failed = state.error ? el("p", { role: "alert" }, [
      kit.status({ level: "problem", compact: true }).node, el("span", { text: state.error.line }),
      kit.button({ label: t("status.failed.retry"), icon: "refresh", onClick: function () { ctx.op("recheck"); } }),
      state.error.logRef ? opener(t("status.failed.log"), "go-to-file", function () { ctx.openRef(state.error.logRef); }) : null]) : null;
    const rows = state.rows.length ? el("ul", { class: "status-list" }, state.rows.map(function (row) { return rowNode(row, state, ctx); }))
      : state.status === "ok" ? el("p", { class: "kit-muted", text: t("status.empty") }) : null;
    return el("div", null, [failed, rows]);
  }

  root.SaropaScreen.register("status", {
    /** Skeleton rows until the first state arrives. */
    mount: function (node, ctx) {
      holder = el("div", { class: "kit-tab status-tab" });
      node.appendChild(holder);
      first = kit.firstCheck("cards", ctx.frame() && ctx.frame().rechecking);
      holder.appendChild(first.node);
      list = null;
      shown = null;
      chart = null;
    },
    /** Redraw the list only when it changed; the chart keeps its node so it does not draw in again. */
    update: function (state, ctx) {
      if (state.status === "loading") { return; }
      if (!list) {
        first = null;
        list = el("div");
        holder.replaceChildren(list);
      }
      const key = JSON.stringify([state.status, state.error, state.rows, state.canOpen]);
      if (key !== shown) {
        shown = key;
        list.replaceChildren(content(state, ctx));
      }
      // Progress over time of the open project, closed; the same section the language table's chart was.
      const progress = state.progress;
      if (progress && !chart && root.SaropaOverviewParts) {
        chart = root.SaropaOverviewParts.progressSection(t("status.progress.title", { name: progress.name }));
        holder.appendChild(chart.node);
      }
      if (chart) {
        chart.node.hidden = !progress;
        if (progress) { chart.update(progress); }
      }
    },
    /** Only the first-check words follow the frame. */
    frame: function (frameState) {
      if (first) { first.update(frameState && frameState.rechecking); }
    },
    destroy: function () {
      if (chart) { chart.destroy(); }
      if (holder) { holder.remove(); }
      holder = null;
      list = null;
      chart = null;
      first = null;
    }
  });
})(typeof window !== "undefined" ? window : globalThis);
