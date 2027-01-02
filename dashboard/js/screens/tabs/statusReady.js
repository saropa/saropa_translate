/*
 * Translate > Status: which languages are ready to ship. The view model is built by
 * extension/src/screens/readyLanguages.ts; tabs/status.js places the node this file draws in the project's row.
 *
 * One line is always visible; the languages that are not ready open on a click, each with its reason and one link
 * that leads to its fix (style guide 7.11).
 */
(function (root) {
  "use strict";

  const kit = root.SaropaKit;
  const el = kit.el;
  const t = root.SaropaI18n.t;
  const tp = kit.tp;

  /** Rows shown before Show All, so a project with many languages stays one screen. */
  const FIRST_ROWS = 10;

  /** A text link, drawn only when the caller gave something for it to do (a read-only project gives nothing). */
  function link(row, actions) {
    const run = row.unreadable ? actions.openFile : actions.finish;
    return run ? kit.button({ label: t(row.unreadable ? "status.ready.open_file" : "status.ready.finish"), kind: "link", icon: "arrow-right",
      busyOnClick: false, onClick: function () { run(row); } }) : null;
  }

  /** One language that is not ready: its name, why, and the link. */
  function line(row, actions) {
    return el("li", { class: "status-note" }, [
      el("span", { text: t("status.ready.row", { language: row.name, reason: row.reason }) }), link(row, actions)]);
  }

  /** The not-ready rows, the first ten until Show All; that choice is kept like a fold's, so a redraw keeps it. */
  function rows(view, id, actions) {
    const list = el("ul", { class: "status-parts" });
    const allId = id + ":all";
    /** Fill the list with the first rows or with every row. */
    const fill = function (every) {
      list.replaceChildren.apply(list, (every ? view.notReady : view.notReady.slice(0, FIRST_ROWS))
        .map(function (row) { return line(row, actions); }));
    };
    const every = Boolean(kit.foldChoice(allId));
    fill(every);
    if (every || view.notReady.length <= FIRST_ROWS) { return [list]; }
    const more = kit.button({ label: t("status.ready.show_all"), kind: "link", busyOnClick: false, onClick: function () {
      kit.rememberFold(allId, true);
      fill(true);
      more.remove();
    } });
    return [list, more];
  }

  /**
   * The summary line and, unless every language is ready, the closed section of the others.
   * view: ReadyLanguages or null (nothing is drawn). actions: {id (the project's name), finish(row), openFile(row)}.
   */
  function draw(view, actions) {
    if (!view) { return null; }
    const summary = el("p", { class: "status-note", text: view.summary });
    if (!view.notReady.length) { return el("div", { class: "status-ready" }, [summary]); }
    const id = "status.ready:" + actions.id;
    const section = kit.fold({ id: id, title: t("status.ready.fold"), count: view.notReady.length,
      countLabel: tp("status.ready.count", view.notReady.length),
      children: rows(view, id, actions).concat(view.ready.length
        ? [el("p", { class: "status-note kit-muted", text: t("status.ready.ready", { languages: view.ready.join(", ") }) })] : []) });
    return el("div", { class: "status-ready" }, [summary, section.node]);
  }

  root.SaropaStatusReady = { draw: draw };
})(typeof window !== "undefined" ? window : globalThis);
