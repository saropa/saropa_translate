/*
 * DOM helpers shared by every page (WS08 task 3).
 *
 * Values from audits and catalogs are untrusted text (a damaged translation
 * can hold markup), so nodes are built with createElement and textContent
 * only; no helper here parses HTML.
 */
(function (root) {
  "use strict";

  const t = root.SaropaI18n.t;

  /**
   * Build one element. attrs: plain attributes, plus "class", "text" (textContent),
   * "on" ({event: handler}) and "dataset". children: nodes, strings or nested arrays.
   */
  function el(tag, attrs, children) {
    const node = root.document.createElement(tag);
    const options = attrs || {};
    Object.keys(options).forEach(function (name) {
      const value = options[name];
      // Absent values are left out, so callers can pass optional attributes inline.
      if (value === null || value === undefined || value === false) {
        return;
      }
      if (name === "class") {
        node.className = value;
      } else if (name === "text") {
        // Link markup in a string ("[words](tab:id)") is drawn as links (rich); other text stays one text node.
        if (String(value).indexOf("](") >= 0) { append(node, rich(value)); } else { node.textContent = String(value); }
      } else if (name === "on") {
        // Every handler is guarded: a throw is reported and drawn in the node's own card (error audit G8).
        Object.keys(value).forEach(function (event) {
          node.addEventListener(event, guard("handler " + tag + " " + event, value[event], node));
        });
      } else if (name === "dataset") {
        Object.keys(value).forEach(function (key) { node.dataset[key] = value[key]; });
      } else {
        node.setAttribute(name, value === true ? "" : String(value));
      }
    });
    append(node, children);
    return node;
  }

  /** Append children (nodes, text, nested arrays; null skipped) to node. */
  function append(node, children) {
    // A single child may be passed without an array.
    const list = Array.isArray(children) ? children : (children === undefined ? [] : [children]);
    list.forEach(function (child) {
      if (child === null || child === undefined || child === false) {
        return;
      }
      if (Array.isArray(child)) {
        append(node, child);
      } else if (typeof child === "object") {
        node.appendChild(child);
      } else {
        node.appendChild(root.document.createTextNode(String(child)));
      }
    });
    return node;
  }

  /** A floored share (text from Python, never computed here) as display text. */
  function pct(share) {
    // No share means no keys: never show 0% or 100% for an empty set (plan 4.4).
    if (share === null || share === undefined) {
      return t("fmt.no_keys");
    }
    return t("fmt.pct", { value: share });
  }

  /** A byte count as gigabytes with one decimal (download sizes, free space). */
  function bytes(value) {
    if (typeof value !== "number") {
      return t("fmt.unknown");
    }
    const tenths = Math.floor((value * 10) / (1024 * 1024 * 1024));
    return t("fmt.gb", { value: (tenths / 10).toFixed(1) });
  }

  /**
   * A small byte count (a log file) as kilobytes, rounded up so a short log never reads "0 KB".
   * Log files are rarely above a few megabytes, so gigabytes (bytes above) would always read 0.0.
   */
  function kb(value) {
    if (typeof value !== "number") {
      return t("fmt.unknown");
    }
    return t("fmt.kb", { value: Math.max(1, Math.ceil(value / 1024)).toLocaleString() });
  }

  /**
   * An ISO time as the reader's own date and 12-hour clock time (style guide 3.1: "2:03 PM").
   * Text that is not a time (an old log without a header) is shown as it is, never as "Invalid Date".
   */
  function clock(iso) {
    const when = new Date(iso);
    if (!iso || Number.isNaN(when.getTime())) {
      return iso ? String(iso) : t("fmt.unknown");
    }
    return when.toLocaleString(undefined, { month: "short", day: "numeric", hour: "numeric", minute: "2-digit",
      hour12: true });
  }

  /** Any JSON value as compact text for a table cell; only an absent value reads "not set". */
  function valueText(value) {
    // Text is shown as is; empty values get the catalog's "not set" text.
    if (value === null || value === undefined) {
      return t("fmt.unset");
    }
    return typeof value === "string" ? value : JSON.stringify(value);
  }

  /**
   * A table inside its own scrolling container (plan 10.4: tables scroll, the page does not).
   * columns: [{key, label, numeric}], rows: [{key: cell}] where a cell is text or a node;
   * caption names the scroll region for screen readers.
   */
  function table(columns, rows, caption) {
    const head = el("tr", null, columns.map(function (c) {
      return el("th", { scope: "col", class: c.numeric ? "num" : null, text: c.label });
    }));
    const body = rows.map(function (row) {
      return el("tr", { class: row._class || null }, columns.map(function (c) {
        const cell = row[c.key];
        const isNode = cell !== null && typeof cell === "object";
        return el("td", { class: c.numeric ? "num" : null }, isNode ? cell : valueText(cell));
      }));
    });
    return el("div", { class: "table-scroll", tabindex: "0", role: "region", "aria-label": caption || null }, [
      el("table", null, [el("thead", null, head),
        el("tbody", null, body)])
    ]);
  }

  /** A short colored label; kind picks the token (ok, warn, bad, info, muted). */
  function badge(kind, text) {
    return el("span", { class: "badge badge-" + kind, text: text });
  }

  /** A state message box (empty, error, not found, information); role=status so it is announced. */
  function message(kind, text, detail) {
    return el("div", { class: "message message-" + kind, role: kind === "error" ? "alert" : "status" }, [
      el("p", null, rich(text)), detail ? el("p", { class: "detail", text: detail }) : null
    ]);
  }

  // The extension's address for a link out of a browser page (extension.ts registerUriHandler): the page cannot run a
  // command itself, so the link is a VS Code address that opens the screen. Publisher and name from package.json.
  const APP_LINK = "vscode://saropa.saropa-translate/open?tab=";
  // "[words](tab:id)" opens that screen in VS Code; "[words](here:id)" scrolls to a part of this page; "[words](https://...)" is a web link.
  const LINK_MARK = /\[([^\]\n]+)\]\((?:(tab|here):([\w.:-]*)|(https?:\/\/[^)\s]+))\)/;

  /**
   * A string's words as nodes, its link markup drawn as links (owner rule: a message that points elsewhere carries a
   * real link to that place). Text stays text (never parsed as HTML); a string with no markup is one text node.
   */
  function rich(text) {
    const out = [];
    let rest = String(text === undefined || text === null ? "" : text);
    for (let hit = LINK_MARK.exec(rest); hit; hit = LINK_MARK.exec(rest)) {
      if (hit.index) { out.push(rest.slice(0, hit.index)); }
      if (hit[4]) {
        out.push(el("a", { href: hit[4], text: hit[1] }));
      } else if (hit[2] === "tab") {
        out.push(el("a", { href: APP_LINK + encodeURIComponent(hit[3]), text: hit[1] }));
      } else {
        // A part of this page: scrolled to, not a route change (the hash is the page's router).
        out.push(el("a", { href: "#", text: hit[1], on: { click: function (event) {
          event.preventDefault();
          const target = root.document.querySelector('[data-anchor="' + hit[3].replace(/"/g, "") + '"]');
          if (target && target.scrollIntoView) { target.scrollIntoView({ block: "center" }); }
        } } }));
      }
      rest = rest.slice(hit.index + hit[0].length);
    }
    if (rest) { out.push(rest); }
    return out;
  }

  /** A titled page section; tone (ok, warn, bad, muted) adds a colored state edge. */
  function section(title, children, tone) {
    return el("section", { class: "card" + (tone ? " tone-" + tone : "") }, [el("h2", null, rich(title)), children]);
  }

  /** A link to another page of the dashboard (hash routes, so a static file works offline). */
  function link(route, text) {
    return el("a", { href: "#/" + route.map(encodeURIComponent).join("/"), text: text });
  }

  /** A select box; options: [{value, label}]; onChange gets the new value. */
  function select(label, options, value, onChange) {
    const box = el("select", { on: { change: function (event) { onChange(event.target.value); } } },
      options.map(function (o) {
        return el("option", { value: o.value, selected: o.value === value, text: o.label });
      }));
    return el("label", { class: "field" }, [el("span", { text: label }), box]);
  }

  /**
   * A button with one of the three shared looks (style guide 5.2, css/buttons.css): the blue default, "primary"
   * (blue plus the marker class), "secondary" (grey, for Cancel, Reject and every other non-forward choice) or
   * "link" (text only, for an inline Show details). Any other kind (the old "danger") is the blue default.
   */
  function button(text, onClick, kind) {
    const look = kind === "primary" ? " btn-primary" : kind === "secondary" ? " btn-secondary" : kind === "link" ? " btn-link" : "";
    return el("button", { type: "button", class: "btn" + look, text: text, on: { click: onClick } });
  }

  /** An outcome line shown after every click (UI rule: every click gives a visible outcome). */
  function outcome(kind, text) {
    return el("p", { class: "outcome outcome-" + kind, role: "status", text: text });
  }

  /**
   * The error box a failed action shows in its own card: what failed (the reason) and what to do, in plain words.
   * It carries the class ui-failure so a later failure replaces it instead of stacking.
   */
  function failureBox(report) {
    const box = message("error", t("state.action_failed"), t("state.action_failed_fix", { reason: report.message }));
    box.classList.add("ui-failure");
    return box;
  }

  /**
   * Report a caught failure (SaropaData.reportFailure) and draw it in the card that holds `anchor`: the nearest
   * ancestor with the class "card", else the anchor's parent. The anchor's older failure box is replaced. Returns the
   * report. Never throws, so a catch block can call it as its whole body.
   */
  function showFailure(anchor, context, err) {
    const data = root.SaropaData;
    const report = data && data.reportFailure ? data.reportFailure(context, err)
      : { context: context, message: String((err && err.message) || err || "") };
    try {
      let box = null;
      for (let n = anchor; n && !box; n = n.parentNode) {
        if (n.classList && n.classList.contains("card")) { box = n; }
      }
      box = box || (anchor && anchor.parentNode) || anchor;
      if (box) {
        Array.prototype.slice.call(box.querySelectorAll(".ui-failure")).forEach(function (old) { old.remove(); });
        box.appendChild(failureBox(report));
      }
    } catch (inner) {
      // Drawing must never throw a second failure; the report above already went out.
    }
    return report;
  }

  /**
   * Wrap fn so it never throws: a throw (or a rejected promise it returns) is reported and drawn near `anchor` (a
   * node, or a function returning one). The wrapped function returns fn's result, or undefined after a failure.
   */
  function guard(context, fn, anchor) {
    const fail = function (err) {
      showFailure(typeof anchor === "function" ? anchor() : anchor, context, err);
      return undefined;
    };
    return function () {
      try {
        const out = fn.apply(this, arguments);
        return out && typeof out.then === "function" ? out.then(undefined, fail) : out;
      } catch (err) {
        return fail(err);
      }
    };
  }

  root.SaropaUi = {
    guard: guard, showFailure: showFailure, failureBox: failureBox,
    el: el, append: append, pct: pct, bytes: bytes, kb: kb, clock: clock, valueText: valueText, table: table, badge: badge,
    message: message, section: section, link: link, rich: rich, select: select, button: button, outcome: outcome
  };
})(typeof window !== "undefined" ? window : globalThis);
