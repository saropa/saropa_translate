/*
 * The Progress block: an animated line chart of progress over time (per language,
 * selectable range) and animated donuts of the current coverage, review states and
 * engine mix. Hand-written SVG, no dependency, no network.
 *
 * Usage
 *   Styles: css/tokens.css, css/progress.css (in a VS Code webview also css/vscode.css).
 *   Scripts, in this order: js/i18n.js, js/ui.js, js/progress.js.
 *   Data: the JSON of `translate.py status progress <project> --json`
 *   (progress-view.v1), passed in by the host; this file reads nothing itself.
 *
 *     SaropaI18n.setStrings(catalog);                  // strings.<locale>.json
 *     const block = SaropaProgress.render(node, data, { project: "demo" });
 *     block.update(newData);                           // after an audit
 *     block.destroy();                                 // before the node is dropped
 *
 *   The block fills `node`. Without options.project it shows the first project of
 *   the data. It is safe under a policy of default-src 'none' with nonce scripts:
 *   no inline style attribute, no inline handler, text set with textContent only.
 *
 * Rules: shares come floored from Python (the geometry here is only drawing); a
 * part that was not measured is said, never drawn as zero; no projection, trend
 * line or time estimate.
 */
(function (root) {
  "use strict";

  const i18n = root.SaropaI18n;
  // The words of the block being drawn may come from a screen's own catalog first (render's
  // options.prefix, "overview." on Audit > Overview): the editor screens use plain words ("check",
  // "broken") where the browser dashboard keeps its own. Set by render() before it draws.
  let wordPrefix = "";

  /** A catalog string, from the screen's own prefix when it has the key, else the block's own. */
  function t(key, params) {
    return wordPrefix && i18n.has && i18n.has(wordPrefix + key) ? i18n.t(wordPrefix + key, params) : i18n.t(key, params);
  }

  /**
   * The helpers this block draws with: js/ui.js on the browser dashboard; on the editor screens, which
   * load the screen kit instead of ui.js, the kit's el and its percent (no share is "not measured").
   * Looked up at use, because the screens load this file before every helper is ready.
   */
  function helpers() {
    if (root.SaropaUi) {
      return root.SaropaUi;
    }
    const kit = root.SaropaKit;
    return {
      el: kit.el,
      pct: function (share) {
        return share === null || share === undefined ? t("progress.not_measured") : kit.pct(share);
      }
    };
  }

  /**
   * addEventListener with a guard: a throw in fn is reported and drawn in the node's card (the screen kit's
   * showError in the editor, the dashboard ui's showFailure in the browser), never lost in the console.
   */
  function listen(node, type, context, fn) {
    node.addEventListener(type, function (event) {
      try {
        fn(event);
      } catch (err) {
        const kit = root.SaropaKit;
        if (kit && kit.showError) {
          kit.showError(node, kit.reportError("progress " + context, err));
        } else if (root.SaropaUi && root.SaropaUi.showFailure) {
          root.SaropaUi.showFailure(node, "progress " + context, err);
        }
      }
    });
  }

  /** One element (see helpers). */
  function el(tag, attrs, children) {
    return helpers().el(tag, attrs, children);
  }

  const ui = { pct: function (share) { return helpers().pct(share); } };
  const SVG = "http://www.w3.org/2000/svg";
  // One color per language on screen; a ninth color would repeat, so more are not drawn.
  const MAX_SERIES = 8;
  const SLOTS = ["one", "two", "three", "four", "five", "six", "seven", "eight"];
  // Range choices as days back from the newest measurement (0: everything).
  const RANGES = [["all", 0], ["week", 7], ["month", 30], ["quarter", 90]];
  const METRICS = ["share", "problems", "missing"];
  const DAY = 86400000;
  const HEIGHT = 240;
  // Plot margins inside the line chart, in pixels.
  const LEFT = 48;
  const RIGHT = 16;
  const TOP = 12;
  const BOTTOM = 28;
  // Past this many points the markers would touch, so only the line is drawn.
  const MARKER_LIMIT = 40;
  // Fixed colors by meaning for the coverage and review parts.
  const TONES = {
    clean: "ok", flagged: "bad", english_fallback: "warn", missing: "muted",
    failed: "bad", translated: "one", blind_approved: "three", native_approved: "six",
    outdated: "four", blocked: "seven", not_recorded: "muted", other: "muted"
  };
  // Ids that have a catalog name; any other id is an engine or model name shown as is.
  const NAMED = Object.keys(TONES);

  /** Class names joined into one attribute value; false entries are left out. */
  function names() {
    return Array.prototype.filter.call(arguments, Boolean).join(" ");
  }

  /** One SVG element with attributes. */
  function svg(tag, attrs, children) {
    const node = root.document.createElementNS(SVG, tag);
    Object.keys(attrs || {}).forEach(function (name) { node.setAttribute(name, String(attrs[name])); });
    (children || []).forEach(function (child) { node.appendChild(child); });
    return node;
  }

  /** An SVG text node at x, y. */
  function label(x, y, text, anchor, cls) {
    const node = svg("text", { x: x, y: y, "text-anchor": anchor, class: cls });
    node.textContent = text;
    return node;
  }

  /** A measurement time in the reader's own zone, 12-hour clock. */
  function when(ms) {
    return new Date(ms).toLocaleString(undefined,
      { month: "short", day: "numeric", year: "numeric", hour: "numeric", minute: "2-digit", hour12: true });
  }

  /** The short date for an axis tick. */
  function day(ms) {
    return new Date(ms).toLocaleDateString(undefined, { month: "short", day: "numeric" });
  }

  /** The plotted number of one language at one point, or null when it was not measured. */
  function valueOf(counts, metric) {
    if (!counts) {
      return null;
    }
    if (metric === "share") {
      // No share means an empty set: nothing to plot.
      return counts.share === null || counts.share === undefined ? null : Number(counts.share);
    }
    return metric === "problems" ? counts.hard + counts.soft : counts.missing;
  }

  /** The words for one value in tooltips and the table. */
  function valueText(counts, metric) {
    if (valueOf(counts, metric) === null) {
      return t("progress.not_measured");
    }
    if (metric === "share") {
      return ui.pct(counts.share);
    }
    if (metric === "missing") {
      return String(counts.missing);
    }
    return t("progress.hard_soft", { hard: counts.hard, soft: counts.soft });
  }

  /** The smallest round axis top at or above max, so ticks are whole numbers. */
  function niceTop(max) {
    const step = Math.pow(10, Math.floor(Math.log10(Math.max(max, 4) / 4)));
    const unit = [1, 2, 5, 10].map(function (m) { return m * step; }).find(function (s) { return s * 4 >= max; });
    // Counts are whole, so a step below one would repeat tick labels.
    return Math.max(1, Math.ceil(unit || 1)) * 4;
  }

  /** A marker for a series slot: four shapes, filled then hollow, so color is not the only cue. */
  function marker(slot, x, y) {
    const shape = slot % 4;
    const cls = names("progress-marker", "series-" + SLOTS[slot], slot >= 4 && "progress-hollow");
    if (shape === 0) {
      return svg("circle", { cx: x, cy: y, r: 4, class: cls });
    }
    if (shape === 1) {
      return svg("rect", { x: x - 3.5, y: y - 3.5, width: 7, height: 7, class: cls });
    }
    const points = shape === 2
      ? [[x, y - 4.5], [x + 4.5, y + 3.5], [x - 4.5, y + 3.5]]
      : [[x, y - 5], [x + 5, y], [x, y + 5], [x - 5, y]];
    return svg("polygon", { points: points.map(function (p) { return p.join(","); }).join(" "), class: cls });
  }

  /** A labeled select; onChange gets the chosen value. */
  function select(name, options, value, onChange) {
    const node = el("select", { on: { change: function () { onChange(node.value); } } },
      options.map(function (o) { return el("option", { value: o.value, text: o.label }); }));
    node.value = value;
    return el("label", { class: "progress-filter" }, [el("span", { text: name }), node]);
  }

  /** A floating readout inside a positioned box: show(lines, x, y) and hide(). */
  function tooltip() {
    const node = el("div", { class: "progress-tip", "aria-hidden": "true" });
    node.hidden = true;
    return {
      node: node,
      show: function (lines, x, y) {
        node.replaceChildren.apply(node, lines);
        node.hidden = false;
        const room = node.parentNode.clientWidth;
        // Flip to the left of the point near the right edge, and never leave the box.
        const left = x + 12 + node.offsetWidth > room ? x - 12 - node.offsetWidth : x + 12;
        // The policy blocks style attributes; the style object is allowed.
        node.style.setProperty("left", Math.max(0, left) + "px");
        node.style.setProperty("top", Math.max(0, y) + "px");
      },
      hide: function () { node.hidden = true; }
    };
  }

  /** The block; see the usage note at the top. */
  function render(container, data, options) {
    const settings = options || {};
    const state = { metric: "share", range: "all", language: "all", slots: {}, chosen: false };
    // Language names by tag (options.names); the tag itself when no name is known.
    const nameOf = function (loc) { return (settings.names && settings.names[loc]) || loc; };
    wordPrefix = settings.prefix || "";
    let view = data;
    let observer = null;
    let width = 0;
    let redraw = null;

    /** The project shown, or null when the data has none. */
    function project() {
      const all = (view && view.projects) || [];
      if (!settings.project) {
        return all[0] || null;
      }
      return all.find(function (p) { return p.name === settings.project; }) || null;
    }

    /** Points with a numeric time, oldest first. */
    function points() {
      const p = project();
      return ((p && p.points) || []).map(function (point) {
        return Object.assign({ ms: Date.parse(point.time) }, point);
      }).filter(function (point) { return !Number.isNaN(point.ms); });
    }

    /** The points inside the chosen range, counted back from the newest one (never from today). */
    function inRange() {
      const all = points();
      const days = RANGES.find(function (r) { return r[0] === state.range; })[1];
      if (!days || !all.length) {
        return all;
      }
      const from = all[all.length - 1].ms - days * DAY;
      return all.filter(function (point) { return point.ms >= from; });
    }

    /**
     * Selected languages in slot order; until the reader chooses, options.initial (the host's pick, such as
     * Overview's least complete languages, UI plan 4.6) when any of them has data, else the first MAX_SERIES.
     */
    function selected() {
      const p = project();
      const locales = (p && p.locales) || [];
      // A language keeps its color while it stays on, whatever else is toggled.
      Object.keys(state.slots).forEach(function (loc) {
        if (locales.indexOf(loc) < 0) {
          delete state.slots[loc];
        }
      });
      if (!state.chosen) {
        // Only languages the history knows can be drawn; a host pick with none of them falls back to the first ones.
        const picked = (settings.initial || []).filter(function (loc) { return locales.indexOf(loc) >= 0; });
        state.slots = {};
        (picked.length ? picked : locales).slice(0, MAX_SERIES).forEach(function (loc, i) { state.slots[loc] = i; });
      }
      return locales.filter(function (loc) { return state.slots[loc] !== undefined; });
    }

    /** Turn a language on (lowest free color) or off. */
    function toggle(locale) {
      state.chosen = true;
      if (state.slots[locale] !== undefined) {
        delete state.slots[locale];
        return;
      }
      const used = Object.keys(state.slots).map(function (loc) { return state.slots[loc]; });
      const free = SLOTS.findIndex(function (_name, i) { return used.indexOf(i) < 0; });
      if (free >= 0) {
        state.slots[locale] = free;
      }
    }

    /** The legend: one toggle per language with its color and marker. */
    function legend(onChange) {
      const on = selected();
      const p = project();
      const full = on.length >= MAX_SERIES;
      const items = p.locales.map(function (loc) {
        const slot = state.slots[loc];
        const pressed = slot !== undefined;
        const key = svg("svg", { width: 18, height: 12, "aria-hidden": "true" }, pressed
          ? [svg("line", { x1: 0, y1: 6, x2: 18, y2: 6, class: names("progress-line", "series-" + SLOTS[slot]) }), marker(slot, 9, 6)]
          : [svg("line", { x1: 0, y1: 6, x2: 18, y2: 6, class: "progress-grid" })]);
        const button = el("button", { type: "button", class: names("pick", "progress-key", pressed && "is-on"), "aria-pressed": String(pressed),
          dataset: { locale: loc } }, [key, el("span", { text: nameOf(loc) })]);
        button.disabled = !pressed && full;
        listen(button, "click", "legend button click", function () {
          toggle(loc);
          onChange(loc);
        });
        return button;
      });
      const note = p.locales.length > MAX_SERIES
        ? el("span", { class: "progress-note", text: t("progress.language_limit", { count: MAX_SERIES }) }) : null;
      return el("div", { class: "progress-legend", role: "group", "aria-label": t("progress.languages") }, [items, note]);
    }

    /** The table twin of the line chart: every value without hovering. */
    function lineTable(shown, locales) {
      const head = [t("progress.col.time"), t("progress.col.source")].concat(locales.map(nameOf));
      const rows = shown.slice().reverse().map(function (point) {
        return el("tr", null, [el("td", { text: when(point.ms) }), el("td", { text: t("progress.source." + point.source) }),
          locales.map(function (loc) { return el("td", { text: valueText(point.locales[loc], state.metric) }); })]);
      });
      return table(head, rows);
    }

    /** A collapsed table with its own scroll box. */
    function table(head, rows) {
      const box = el("div", { class: "progress-scroll" }, el("table", null, [
        el("thead", null, el("tr", null, head.map(function (h) { return el("th", { scope: "col", text: h }); }))),
        el("tbody", null, rows)]));
      // On the editor screens the shared part keeps the user's choice; the browser dashboard has no kit.
      if (root.SaropaKit && root.SaropaKit.fold) {
        return root.SaropaKit.fold({ id: "progress.table", title: t("progress.table"), class: "progress-details", children: box }).node;
      }
      return el("details", { class: "progress-details" }, [el("summary", { text: t("progress.table") }), box]);
    }

    /** Draw the line chart into box at its current width; animate: draw the lines in. */
    function drawLines(box, tip, live, shown, locales, animate) {
      const w = Math.max(260, box.clientWidth || 640);
      const metric = state.metric;
      const values = [];
      shown.forEach(function (point) {
        locales.forEach(function (loc) {
          const v = valueOf(point.locales[loc], metric);
          if (v !== null) {
            values.push(v);
          }
        });
      });
      // A share is always read against the whole 0 to 100 scale.
      const top = metric === "share" ? 100 : niceTop(values.length ? Math.max.apply(null, values) : 0);
      const first = shown.length ? shown[0].ms : 0;
      const last = shown.length ? shown[shown.length - 1].ms : 0;
      const plot = w - LEFT - RIGHT;
      const x = function (ms) { return last === first ? LEFT + plot / 2 : LEFT + (ms - first) / (last - first) * plot; };
      const y = function (v) { return TOP + (1 - v / top) * (HEIGHT - TOP - BOTTOM); };
      const chart = svg("svg", { width: w, height: HEIGHT, viewBox: "0 0 " + w + " " + HEIGHT, tabindex: 0, role: "group",
        class: names("progress-chart", animate && "progress-animate"),
        "aria-label": t("progress.chart_label", { metric: t("progress.metric." + metric) }) });

      for (let i = 0; i <= 4; i += 1) {
        const v = top * i / 4;
        chart.appendChild(svg("line", { x1: LEFT, x2: w - RIGHT, y1: y(v), y2: y(v), class: "progress-grid" }));
        chart.appendChild(label(LEFT - 6, y(v) + 4, metric === "share" ? v + "%" : String(v), "end", "progress-tick"));
      }
      // First, middle and last date; repeated days are written once.
      const ticks = last === first ? [first] : [first, first + (last - first) / 2, last];
      let written = null;
      ticks.forEach(function (ms, i) {
        const text = day(ms);
        if (text !== written) {
          const anchor = ticks.length === 1 ? "middle" : (i === 0 ? "start" : (i === ticks.length - 1 ? "end" : "middle"));
          chart.appendChild(label(x(ms), HEIGHT - 8, text, anchor, "progress-tick"));
          written = text;
        }
      });

      locales.forEach(function (loc) {
        const slot = state.slots[loc];
        // Only measured points are joined; a language left out of one audit is not drawn as zero.
        const own = shown.filter(function (point) { return valueOf(point.locales[loc], metric) !== null; });
        const at = own.map(function (point) { return [x(point.ms), y(valueOf(point.locales[loc], metric))]; });
        if (at.length > 1) {
          chart.appendChild(svg("path", { d: "M" + at.map(function (p) { return p.join(","); }).join("L"),
            pathLength: 1, class: names("progress-line", "progress-draw", "series-" + SLOTS[slot]) }));
        }
        if (at.length === 1 || at.length <= MARKER_LIMIT) {
          at.forEach(function (p) { chart.appendChild(marker(slot, p[0], p[1])); });
        }
      });

      const cross = svg("line", { y1: TOP, y2: HEIGHT - BOTTOM, class: "progress-cross", visibility: "hidden" });
      chart.appendChild(cross);
      let current = -1;

      /** Move the crosshair to point i and show every selected language there. */
      function point(i, announce) {
        current = Math.max(0, Math.min(shown.length - 1, i));
        const p = shown[current];
        const px = x(p.ms);
        cross.setAttribute("x1", px);
        cross.setAttribute("x2", px);
        cross.setAttribute("visibility", "visible");
        const title = when(p.ms) + " · " + t("progress.source." + p.source);
        const rows = locales.map(function (loc) {
          return el("div", { class: "progress-tip-row" }, [
            el("span", { class: names("progress-swatch", "series-" + SLOTS[state.slots[loc]]) }),
            el("strong", { text: valueText(p.locales[loc], metric) }), el("span", { text: nameOf(loc) })]);
        });
        tip.show([el("div", { class: "progress-tip-title", text: title })].concat(rows), px, TOP);
        // Pointer moves are not announced: a screen reader would never stop talking.
        if (announce) {
          live.textContent = t("progress.readout", { time: title, values: locales.map(function (loc) {
            return t("progress.value", { language: nameOf(loc), value: valueText(p.locales[loc], metric) });
          }).join(", ") });
        }
      }

      /** Hide the crosshair and readout. */
      function clear() {
        cross.setAttribute("visibility", "hidden");
        tip.hide();
        current = -1;
      }

      if (shown.length && locales.length) {
        listen(chart, "pointermove", "line chart pointermove", function (event) {
          const at = event.clientX - chart.getBoundingClientRect().left;
          let best = 0;
          shown.forEach(function (p, i) {
            if (Math.abs(x(p.ms) - at) < Math.abs(x(shown[best].ms) - at)) {
              best = i;
            }
          });
          point(best, false);
        });
        listen(chart, "pointerleave", "line chart pointerleave", clear);
        listen(chart, "blur", "line chart blur", clear);
        listen(chart, "focus", "line chart focus", function () { point(shown.length - 1, true); });
        listen(chart, "keydown", "line chart keydown", function (event) {
          const moves = { ArrowLeft: current - 1, ArrowRight: current + 1, Home: 0, End: shown.length - 1 };
          if (event.key === "Escape") {
            clear();
          } else if (Object.prototype.hasOwnProperty.call(moves, event.key)) {
            // The page must not scroll while the arrows read the chart.
            event.preventDefault();
            point(moves[event.key], true);
          }
        });
      }
      // querySelectorAll, not querySelector: the same call works in the test DOM the screens run in.
      const old = box.querySelectorAll("svg.progress-chart")[0];
      const focused = old && root.document.activeElement === old;
      if (old) {
        old.remove();
      }
      tip.hide();
      box.insertBefore(chart, box.firstChild);
      if (focused) {
        chart.focus();
      }
    }

    /** The line chart card: legend, plot, notes and table. */
    function lineCard() {
      const host = el("section", { class: "progress-card" });
      /** Rebuild the card; focusLocale keeps keyboard focus on the toggle just used. */
      function fill(focusLocale) {
        const shown = inRange();
        const locales = selected();
        const tip = tooltip();
        const live = el("p", { class: "progress-sr", role: "status", "aria-live": "polite" });
        const box = el("div", { class: "progress-plot" }, tip.node);
        const note = !locales.length ? t("progress.no_language") : (points().length === 1 ? t("progress.one") : null);
        host.replaceChildren(el("h3", { text: t("progress.line_title") }), legend(fill));
        if (note) {
          host.appendChild(el("p", { class: "progress-note", text: note }));
        }
        host.appendChild(box);
        host.appendChild(live);
        host.appendChild(lineTable(shown, locales));
        redraw = function (animate) { drawLines(box, tip, live, shown, locales, animate); };
        redraw(true);
        width = box.clientWidth;
        if (focusLocale) {
          const button = Array.from(host.querySelectorAll("button.progress-key")).find(function (b) {
            return b.dataset.locale === focusLocale;
          });
          if (button) {
            button.focus();
          }
        }
      }
      return { node: host, fill: fill };
    }

    /** Engine names in a fixed order, so an engine keeps its color across languages. */
    function engineTones() {
      const all = (project().current.all.engines || { slices: [] }).slices.map(function (s) { return s.id; });
      const tones = {};
      all.filter(function (id) { return NAMED.indexOf(id) < 0; }).sort().forEach(function (id, i) {
        tones[id] = SLOTS[i % SLOTS.length];
      });
      return tones;
    }

    /** One donut with its legend, tooltips and table; name is coverage, review or engines. */
    function donut(name, breakdown, tones) {
      const card = el("section", { class: "progress-card" }, el("h3", { text: t("progress.donut." + name) }));
      const slices = breakdown ? breakdown.slices : [];
      const total = slices.reduce(function (sum, s) { return sum + s.count; }, 0);
      // Not measured, or nothing to count: say it instead of drawing an empty ring.
      if (!total) {
        card.appendChild(el("p", { class: "progress-note", text: t("progress.donut.none." + name) }));
        return card;
      }
      const naming = function (id) { return NAMED.indexOf(id) < 0 ? id : t("progress.slice." + id); };
      const tone = function (id) { return TONES[id] || tones[id] || "muted"; };
      const words = function (s) { return t("progress.slice", { part: naming(s.id), count: s.count, share: ui.pct(s.share) }); };
      const tip = tooltip();
      const ring = svg("svg", { viewBox: "0 0 160 160", width: 160, height: 160, class: names("progress-donut", "progress-animate"),
        role: "group", "aria-label": t("progress.donut." + name) });
      const box = el("div", { class: "progress-ring" }, [ring, tip.node]);
      ring.appendChild(svg("circle", { cx: 80, cy: 80, r: 62, class: "progress-track" }));
      const present = slices.filter(function (s) { return s.count > 0; });
      // A hairline of surface separates neighbors; a lone slice is a closed ring.
      const gap = present.length > 1 ? 0.7 : 0;
      let start = 0;
      present.forEach(function (s) {
        const size = s.count / total * 100;
        // A tiny part stays visible and hoverable.
        const drawn = Math.max(0.6, size - gap);
        const arc = svg("circle", { cx: 80, cy: 80, r: 62, pathLength: 100, "stroke-dasharray": drawn + " " + (100 - drawn),
          "stroke-dashoffset": -start, transform: "rotate(-90 80 80)", tabindex: 0, role: "img", "aria-label": words(s),
          class: names("progress-arc", "series-" + tone(s.id)) });
        const show = function () { tip.show([el("strong", { text: words(s) })], 80, 60); };
        listen(arc, "pointerenter", "donut arc pointerenter", show);
        listen(arc, "focus", "donut arc focus", show);
        listen(arc, "pointerleave", "donut arc pointerleave", tip.hide);
        listen(arc, "blur", "donut arc blur", tip.hide);
        ring.appendChild(arc);
        start += size;
      });
      ring.appendChild(label(80, 80, String(total), "middle", "progress-total"));
      ring.appendChild(label(80, 98, t("progress.total"), "middle", "progress-tick"));
      const keys = el("ul", { class: "progress-parts" }, slices.map(function (s) {
        return el("li", null, [el("span", { class: names("progress-swatch", "series-" + tone(s.id)) }),
          el("span", { text: naming(s.id) }), el("span", { class: "progress-num", text: String(s.count) }),
          el("span", { class: "progress-num", text: ui.pct(s.share) })]);
      }));
      card.appendChild(box);
      card.appendChild(keys);
      card.appendChild(table([t("progress.col.part"), t("progress.col.count"), t("progress.col.share")],
        slices.map(function (s) {
          return el("tr", null, [el("td", { text: naming(s.id) }), el("td", { text: String(s.count) }),
            el("td", { text: ui.pct(s.share) })]);
        })));
      return card;
    }

    /** The three donuts for the chosen language. */
    function donuts(host) {
      const current = project().current;
      const entry = current[state.language] || current.all || {};
      const tones = engineTones();
      host.replaceChildren(donut("coverage", entry.coverage, {}), donut("review", entry.review, {}),
        donut("engines", entry.engines, tones));
    }

    /** Build the whole block from the current data. */
    function draw() {
      // The prefix is module-wide; a block redrawing must use its own words again.
      wordPrefix = settings.prefix || "";
      // options.title false: the host already titles the section (Audit > Overview).
      const block = el("div", { class: "progress-block" }, settings.title === false ? null : el("h2", { text: t("progress.title") }));
      redraw = null;
      container.replaceChildren(block);
      if (observer) {
        observer.disconnect();
      }
      if (!points().length) {
        block.appendChild(el("p", { class: "progress-empty", text: t("progress.empty") }));
        return;
      }
      const lines = lineCard();
      const rings = el("div", { class: "progress-donuts" });
      block.appendChild(el("div", { class: "progress-filters" }, [
        select(t("progress.metric"), METRICS.map(function (m) { return { value: m, label: t("progress.metric." + m) }; }),
          state.metric, function (v) { state.metric = v; lines.fill(); }),
        select(t("progress.range"), RANGES.map(function (r) { return { value: r[0], label: t("progress.range." + r[0]) }; }),
          state.range, function (v) { state.range = v; lines.fill(); })]));
      block.appendChild(lines.node);
      // options.lineOnly: only the line chart (Overview shows the current state in its own language list).
      if (settings.lineOnly) {
        lines.fill();
        watchWidth(lines);
        return;
      }
      const languages = [{ value: "all", label: t("progress.all_languages") }].concat(
        project().locales.map(function (loc) { return { value: loc, label: loc }; }));
      block.appendChild(el("div", { class: "progress-filters" },
        select(t("progress.breakdown_language"), languages, state.language, function (v) {
          state.language = v;
          donuts(rings);
        })));
      block.appendChild(rings);
      lines.fill();
      donuts(rings);
      watchWidth(lines);
    }

    /** The plot is drawn in real pixels, so text keeps its size; redraw when the width changes. */
    function watchWidth(lines) {
      if (root.ResizeObserver) {
        observer = new root.ResizeObserver(function () {
          const plot = lines.node.querySelectorAll(".progress-plot")[0];
          if (plot && redraw && plot.clientWidth !== width) {
            width = plot.clientWidth;
            // No draw-in again: only the size changed.
            redraw(false);
          }
        });
        observer.observe(lines.node);
      }
    }

    draw();
    return {
      update: function (next) {
        view = next;
        draw();
      },
      destroy: function () {
        if (observer) {
          observer.disconnect();
        }
        container.replaceChildren();
      }
    };
  }

  root.SaropaProgress = { render: render };
})(typeof window !== "undefined" ? window : globalThis);
