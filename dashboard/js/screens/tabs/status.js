/*
 * Translate > Status tab: one collapsible section per project with a status, one percent and links. The view model is built by
 * extension/src/screens/tabs/status.ts (StatusView). No detail here: the language table is on Translate and the
 * texts are on Problems.
 *
 * Every warning carries its fix in the same row (style guide 7.11); everything else is neutral information.
 * The open project's row holds Finish: its step, done of total, and why it stopped all show under the row.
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

  /** The row's status sentence in a few words. */
  function stateText(row) { return t("status.state." + row.state, { left: kit.number(row.left) }); }

  /** The button that clears the row's warning, on the header of a closed project (style guide 7.11). */
  function headerFixes(row, state, ctx) {
    if (row.level !== "attention" && row.level !== "problem") { return []; }
    // The header's status already says why, so the fix has no text of its own.
    if (!row.here) {
      return state.canOpen ? [{ text: "", label: t(row.opening ? "status.button.opening" : "status.button.open"), disabled: row.opening,
        onClick: function () { ctx.op("open", { name: row.name }); } }] : [];
    }
    const f = row.finish;
    return f && f.token ? [{ text: "", label: finishLabel(f),
      onClick: function (event) { kit.tokenClick(event, f.token, ctx.confirm); } }] : [];
  }

  /** Finish's words: the whole project, or the one language another screen asked for. */
  function finishLabel(f) {
    return f.localeName ? t("status.button.finish_language", { language: f.localeName }) : t("status.button.finish");
  }

  /** Finish, while its click has something to do. The one blue button of the tab: it moves the task forward. */
  function finishButton(row, ctx) {
    const f = row.finish;
    return f && f.token ? kit.button({ label: finishLabel(f), icon: "check-all", kind: "primary",
      onClick: function (event) { kit.tokenClick(event, f.token, ctx.confirm); } }) : null;
  }

  /** A quiet row button that does something (a link only opens). */
  function action(label, icon, onClick) {
    return kit.button({ label: label, icon: icon, onClick: onClick });
  }

  /** The sentence of Finish's state: which step runs, or where and why it ended. */
  function finishLine(f) {
    const step = { step: f.step, total: f.total, name: t("status.finish.step." + f.step) };
    if (f.status === "running") {
      if (f.stopping) { return t("status.finish.stopping", step); }
      return f.progress
        ? t("status.finish.running_count", Object.assign({ done: kit.number(f.progress.done), all: kit.number(f.progress.total) }, step))
        : t("status.finish.running", step);
    }
    if (f.status === "waiting") {
      return t("status.finish.waiting", Object.assign({ why: f.why || t("status.finish.waiting_why") }, step));
    }
    if (f.status === "paused") { return t("status.finish.paused", step); }
    if (f.status === "stopped") { return t("status.finish.stopped", step); }
    if (f.status === "failed") { return t("status.finish.failed", Object.assign({ why: f.why }, step)); }
    if (f.status === "done") {
      return f.left ? tp("status.finish.done_left", f.left) : t("status.finish.done");
    }
    return null;
  }

  /** Finish's block under the row: its line, the button that clears what stopped it, its files and its Undo lines. */
  function finishBlock(row, ctx) {
    const f = row.finish;
    if (!f) { return null; }
    const screen = function (tab) { ctx.command("saropaTranslate.openScreen", tab); };
    const line = finishLine(f);
    const level = f.status === "failed" ? "problem" : f.status === "running" ? "checking" : null;
    const buttons = [
      f.status === "running" || f.status === "waiting"
        ? action(t("status.button.stop"), "debug-stop", function () { ctx.op("finishStop", { name: row.name }); }) : null,
      f.status === "waiting" ? opener(t("status.button.helper"), "arrow-right", function () { screen("helper"); }) : null,
      f.status === "running" || f.status === "paused"
        ? opener(t("status.button.activity"), "arrow-right", function () { screen("activity"); }) : null,
      f.allowToken ? kit.button({ label: t("status.button.allow"), icon: "unlock",
        onClick: function (event) { kit.tokenClick(event, f.allowToken, ctx.confirm); } }) : null,
      f.logRef ? opener(t("status.failed.log"), "go-to-file", function () { ctx.openRef(f.logRef); }) : null,
      f.canCopy ? action(t("status.button.copy_ai"), "copy", function () { ctx.op("finishCopy", { name: row.name }); }) : null,
      f.canCopy ? action(t("status.button.import"), "cloud-download", function () { ctx.op("finishImport", { name: row.name }); }) : null,
      f.reportRef ? opener(t("status.button.person_report"), "file", function () { ctx.openRef(f.reportRef); }) : null,
      f.uncommitted ? opener(t("status.button.commit"), "arrow-right", function () { screen("finish"); }) : null
    ].filter(Boolean);
    return el("div", { class: "status-finish" }, [
      line ? el("p", { class: "status-note", role: f.status === "failed" ? "alert" : "status" }, [
        level ? kit.status({ level: level, compact: true }).node : null, el("span", { text: line })]) : null,
      f.allowToken ? el("p", { class: "status-note", text: t("status.finish.allow") }) : null,
      f.committed ? el("p", { class: "status-note kit-muted", text: tp("status.finish.committed", f.committed) }) : null,
      f.uncommitted ? el("p", { class: "status-note kit-muted", text: tp("status.finish.uncommitted", f.uncommitted) }) : null,
      f.note ? el("p", { class: "status-note", role: "status", text: f.note.text }) : null,
      buttons.length ? el("div", { class: "kit-actions" }, buttons) : null
    ].concat(f.ruleUndos.map(function (u) {
      return el("div", { class: "kit-undo" }, [el("p", { class: "kit-undo-text", text: u.text }),
        el("div", { class: "kit-actions" }, [kit.button({ label: t("status.button.undo"), icon: "discard", disabled: u.busy,
          onClick: function () { ctx.op("finishUndo", { id: u.id }); } })])]);
    }), f.undos.map(function (u) { return kit.undoLine(u, ctx); })));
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
      finishButton(row, ctx),
      // One language asked for by another screen: the way back to the whole project.
      row.finish && row.finish.token && row.finish.locale
        ? opener(t("status.button.finish_every"), "list-unordered", function () { ctx.op("finishEvery"); }) : null,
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

  /** One project: a section, open for this window's project and closed for the others until the user chooses. */
  function rowNode(row, state, ctx) {
    const words = stateText(row);
    const counted = row.pct !== null;
    const section = kit.fold({
      // A choice made while a project was not the open one never closes it once it is.
      id: (row.here ? "status.here:" : "status.project:") + row.name,
      title: row.name, open: row.here,
      fact: counted ? t("status.row.pct", { pct: row.pct }) : words,
      level: row.level, word: counted ? words : undefined,
      note: [row.here ? t("status.row.here") : null, counted && !row.level ? words : null].filter(Boolean).join(" \u00b7 "),
      fixes: headerFixes(row, state, ctx),
      children: [
        row.warnings || row.checkedAt ? el("div", { class: "status-line" }, [
          // Warnings are their own number: a text with only a warning is done.
          row.warnings ? el("span", { class: "kit-muted", text: tp("status.row.warnings", row.warnings) }) : null,
          row.checkedAt ? el("span", { class: "kit-muted" }, [kit.relTime(row.checkedAt, "status.row.checked")]) : null
        ]) : null,
        row.setAside ? el("p", { class: "status-note kit-muted", text: tp("status.row.set_aside", row.setAside) }) : null,
        row.openFailed ? el("p", { class: "status-note", role: "alert", text: t("status.row.open_failed") }) : null,
        buttons(row, state, ctx),
        finishBlock(row, ctx),
        kit.undoLine(row.undo, ctx)
      ]
    });
    return el("li", { class: "status-row", "aria-label": row.name, "data-anchor": "rule:" + row.name }, [section.node]);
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
