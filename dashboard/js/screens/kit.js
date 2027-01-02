/*
 * The UI kit of the editor screens (plan 7, style guide 3 to 6): every piece a tab draws with, so the
 * nine tabs look and behave as one product. Loaded by dashboard/screens.html after js/i18n.js.
 *
 *   window.SaropaKit = { el, icon, spinner, button, primary, iconButton, explain, clearBusy, chips, filterChips,
 *     groupedList (summary rows, paging, compact rows), skeleton, firstCheck, headline, failure, unavailable, approvalLine, allowButton, empty, stateView, confirmBar,
 *     count, ring, bar, number, pct, relTime, relativeTime, clock, elapsed, duration, runWorkMs, runPace, refreshTimes, tp,
 *     reducedMotion, setNow, now, stubTab, settleMarkers, about(text), worstWarning, reportError, setErrorSink }
 *
 * Rules every helper keeps:
 *   - Text goes in with textContent only. Values come from translation files and can hold markup.
 *   - No style attribute and no inline handler: the webview policy blocks both. Sizes that must be
 *     set from code (a bar width, a ring segment) go through the style object (CSSOM), which the
 *     policy allows.
 *   - Colors live in css/tokens.css; this file only names classes.
 *   - Nothing here redraws a whole tab. Components return an object with update() so a change moves
 *     a number, a ring or a row instead of replacing the page (that is what lets motion explain it).
 *   - Every click changes something visible at once: buttons show a pressed, busy look until the
 *     extension answers (host.js clears it with clearBusy when the tab's next state arrives).
 *   - Under reduce motion (the system setting or VS Code's own) values change at once.
 *   - One marker per status: a warning or error is marked once, by the outermost box that carries
 *     it; host.js runs settleMarkers over each tab after every redraw to quiet the repeats.
 */
(function (root) {
  "use strict";

  const i18n = root.SaropaI18n;
  const t = i18n.t;
  const SVG = "http://www.w3.org/2000/svg";
  // Content appearing and numbers changing take 200 to 300 ms (style guide 6.1).
  const ROLL_MS = 260;
  // A row leaving slides and fades in this time before it is removed.
  const LEAVE_MS = 240;
  const MINUTE = 60 * 1000;
  const HOUR = 60 * MINUTE;
  const DAY = 24 * HOUR;

  // The clock is replaceable so tests (and fixture screenshots) show fixed relative times.
  let nowFn = function () { return Date.now(); };

  /** The current time in ms; see setNow. */
  function now() {
    return nowFn();
  }

  /** Replace the clock (tests and fixture mode); a non-function restores the real one. */
  function setNow(fn) {
    nowFn = typeof fn === "function" ? fn : function () { return Date.now(); };
  }

  /** The page language for number and date formats; English when the host set none. */
  function lang() {
    const value = root.document.documentElement.getAttribute("lang");
    return value || "en";
  }

  /**
   * True when motion must stop: the system's reduce-motion setting, or the class VS Code puts on
   * <body> when its own "reduce motion" setting is on. Read at each use, because either can change
   * while the screen is open.
   */
  function reducedMotion() {
    const body = root.document.body;
    if (body && body.classList && body.classList.contains("vscode-reduce-motion")) {
      return true;
    }
    // Some hosts (and the test DOM) have no matchMedia; that means no reduce-motion request.
    if (typeof root.matchMedia !== "function") {
      return false;
    }
    return Boolean(root.matchMedia("(prefers-reduced-motion: reduce)").matches);
  }

  /** The next paint, or at once where there is none (the test DOM). */
  function nextFrame(fn) {
    // A throw inside a frame callback is reported (it has no card of its own) instead of vanishing into the browser.
    const safe = guard("animation frame step", fn);
    if (typeof root.requestAnimationFrame === "function") {
      root.requestAnimationFrame(safe);
    } else {
      safe(now());
    }
  }

  /** Run fn after ms, or at once under reduce motion (nothing to wait for when nothing moves). */
  function later(ms, fn) {
    // A throw in a deferred step is reported (the step has no card of its own, so it is not drawn).
    const safe = guard("deferred step", fn);
    if (reducedMotion() || typeof root.setTimeout !== "function") {
      safe();
      return;
    }
    root.setTimeout(safe, ms);
  }

  // ---------------------------------------------------------------- building nodes

  /**
   * One element. attrs: plain attributes, plus "class", "text" (textContent), "on" ({event: fn}),
   * "dataset" and "hidden". children: nodes, strings, nested arrays; null and false are skipped.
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
        node.textContent = String(value);
      } else if (name === "on") {
        // Every handler given through "on" is guarded: a throw is reported and drawn in the node's own card
        // instead of dying silently in the page's console (error audit G8).
        Object.keys(value).forEach(function (event) {
          node.addEventListener(event, guard("handler " + tag + " " + event, value[event], function (report) { showError(node, report); }));
        });
      } else if (name === "dataset") {
        Object.keys(value).forEach(function (key) { node.dataset[key] = value[key]; });
      } else if (name === "hidden") {
        node.hidden = true;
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

  /** One SVG element with attributes. */
  function svg(tag, attrs) {
    const node = root.document.createElementNS(SVG, tag);
    Object.keys(attrs || {}).forEach(function (name) { node.setAttribute(name, String(attrs[name])); });
    return node;
  }

  /**
   * addEventListener with a guard: a throw in fn is reported under `context` and drawn in the node's card, so no
   * listener in this file can fail with nothing on screen (error audit G8). fn gets the event as usual.
   */
  function listen(node, type, context, fn) {
    node.addEventListener(type, guard(context, fn, function (report) { showError(node, report); }));
  }

  /** Class names joined; false entries are left out. */
  function names() {
    return Array.prototype.filter.call(arguments, Boolean).join(" ");
  }

  // ---------------------------------------------------------------- words and numbers

  /**
   * A plural string: base + "." + the language's plural category for count (Intl.PluralRules), with
   * ".other" when the catalog has no entry for that category. {count} is the formatted number, so a
   * caller never joins a number and a word itself (style guide 3.4).
   */
  function tp(base, count, params) {
    let category = "other";
    try {
      category = new Intl.PluralRules(lang()).select(Number(count));
    } catch (_err) {
      // An unknown language tag falls back to the catalog's "other" form.
      category = "other";
    }
    const key = i18n.has(base + "." + category) ? base + "." + category : base + ".other";
    return t(key, Object.assign({}, params || {}, { count: number(count) }));
  }

  /**
   * The one count pill of every section header (kit.fold, grouped lists, and the flat sub-titles of
   * Languages, Overview and Review). Fix: a header count was a bare number ("Models 4") that read like part of the
   * name (Qwen 4) and gave a screen reader only "4". The node is drawn as a pill and named by its unit ("4 models");
   * with no unit given it still says "4 items", never a bare number. Returns the node for chaining.
   */
  function pill(node, count, label) {
    node.classList.add("kit-pill");
    const words = label || tp("kit.count.items", count);
    // title for the pointer, aria-label + role img for the screen reader (a span has no name of its own).
    node.setAttribute("title", words);
    node.setAttribute("aria-label", words);
    node.setAttribute("role", "img");
    return node;
  }

  /** A whole number with the language's thousands separators ("1,380"); null reads "unknown". */
  function number(value) {
    // "Unknown" is shown as a word, never as 0 (style guide 4).
    if (value === null || value === undefined || value === "" || Number.isNaN(Number(value))) {
      return t("kit.unknown");
    }
    return new Intl.NumberFormat(lang(), { maximumFractionDigits: 0 }).format(Number(value));
  }

  /**
   * A percent for a screen (style guide 3.1): whole numbers, except one decimal between 99 and 100;
   * 100% only when complete is true (nothing missing or broken), otherwise at most 99.9%. The value
   * is the floored share from Python (a number or text such as "95.6"); it is never rounded up.
   */
  function pct(value, complete) {
    if (value === null || value === undefined || value === "" || Number.isNaN(Number(value))) {
      return t("kit.not_tested");
    }
    let v = Number(value);
    // A share from rounding can read 100 while something is still missing; it must not say 100%.
    if (v >= 100 && complete === false) {
      v = 99.9;
    }
    const between = v >= 99 && v < 100;
    const shown = between ? Math.floor(v * 10) / 10 : Math.floor(v);
    const text = new Intl.NumberFormat(lang(), {
      minimumFractionDigits: between ? 1 : 0, maximumFractionDigits: between ? 1 : 0
    }).format(shown);
    return t("kit.fmt.pct", { value: text });
  }

  /** A parsed time in ms, or null for an absent or unreadable value. */
  function parseTime(iso) {
    if (iso === null || iso === undefined || iso === "") {
      return null;
    }
    const ms = typeof iso === "number" ? iso : Date.parse(String(iso));
    return Number.isNaN(ms) ? null : ms;
  }

  /** "2:03 PM": the 12-hour clock in the reader's own zone. */
  function clock(iso) {
    const ms = parseTime(iso);
    if (ms === null) {
      return t("kit.unknown");
    }
    return new Date(ms).toLocaleTimeString(lang(), { hour: "numeric", minute: "2-digit", hour12: true });
  }

  /**
   * "just now", "2 min ago", "2 hours ago", "yesterday", then the date (style guide 3.1). A time in
   * the future (a clock skew between processes) reads "just now" rather than a negative age.
   */
  function relativeTime(iso, nowMs) {
    const ms = parseTime(iso);
    if (ms === null) {
      return t("kit.unknown");
    }
    const at = nowMs === undefined ? now() : nowMs;
    const age = at - ms;
    if (age < 45 * 1000) {
      return t("kit.time.just_now");
    }
    if (age < HOUR) {
      return tp("kit.time.min", Math.max(1, Math.round(age / MINUTE)));
    }
    // "Yesterday" means the calendar day before today, not "24 to 48 hours ago".
    const then = new Date(ms);
    const today = new Date(at);
    const startOfToday = new Date(today.getFullYear(), today.getMonth(), today.getDate()).getTime();
    if (ms >= startOfToday || age < 12 * HOUR) {
      return tp("kit.time.hour", Math.max(1, Math.floor(age / HOUR)));
    }
    if (ms >= startOfToday - DAY) {
      return t("kit.time.yesterday");
    }
    const sameYear = then.getFullYear() === today.getFullYear();
    const date = then.toLocaleDateString(lang(), sameYear
      ? { month: "short", day: "numeric" } : { month: "short", day: "numeric", year: "numeric" });
    return t("kit.time.date", { date: date });
  }

  /**
   * A <time> node showing a relative time, with the exact date and 12-hour time as its tooltip.
   * template is an optional catalog key with a {time} placeholder ("Checked {time}"), so the whole
   * sentence is one translatable string rather than two joined pieces. refreshTimes() rewrites every
   * such node, so "just now" becomes "2 min ago" while the tab is open.
   */
  function relTime(iso, template) {
    const ms = parseTime(iso);
    const node = el("time", { class: "rel-time", datetime: ms === null ? null : new Date(ms).toISOString(),
      dataset: template ? { template: template } : null });
    paintTime(node);
    return node;
  }

  /** Write one relative-time node from its datetime attribute (and template, when it has one). */
  function paintTime(node) {
    const iso = node.getAttribute("datetime");
    const template = node.getAttribute("data-template");
    const when = relativeTime(iso);
    node.textContent = template ? t(template, { time: when }) : when;
    const ms = parseTime(iso);
    // The tooltip carries the exact moment, for a reader who wants more than "2 hours ago".
    if (ms !== null) {
      node.setAttribute("title", new Date(ms).toLocaleDateString(lang(),
        { month: "short", day: "numeric", year: "numeric" }) + " " + clock(ms));
    }
  }

  /** Rewrite every relative time under scope (frame.js calls this on its minute tick). */
  function refreshTimes(scope) {
    const start = scope || root.document.body;
    start.querySelectorAll(".rel-time").forEach(paintTime);
  }

  /** Time elapsed as m:ss or h:mm:ss, from fromIso to toIso (or now). */
  function elapsed(fromIso, toIso) {
    const from = parseTime(fromIso);
    if (from === null) {
      return null;
    }
    const to = parseTime(toIso);
    return duration((to === null ? now() : to) - from);
  }

  /** A length of time in milliseconds as m:ss or h:mm:ss (a negative or bad value reads 0:00). */
  function duration(ms) {
    const total = Math.max(0, Math.floor((Number(ms) || 0) / 1000));
    const h = Math.floor(total / 3600);
    const m = Math.floor((total % 3600) / 60);
    const s = total % 60;
    const two = function (n) { return (n < 10 ? "0" : "") + n; };
    return h > 0 ? h + ":" + two(m) + ":" + two(s) : m + ":" + two(s);
  }

  /**
   * Working time of a run in milliseconds: the earlier parts of a resumed run (priorMs) plus this part,
   * up to its end or nowMs. Paused time never counts. Null when the run has no start.
   */
  function runWorkMs(run, nowMs) {
    const from = run ? parseTime(run.startedAt) : null;
    if (from === null) {
      return null;
    }
    const to = run.phase === "running" ? null : parseTime(run.endedAt);
    return (Number(run.priorMs) || 0) + Math.max(0, (to === null ? (nowMs === undefined ? now() : nowMs) : to) - from);
  }

  /**
   * The speed and expected end of a running run, from the run service's measured speed only (run.speed:
   * texts and words over working time, absent until there is enough to go on). Returns null while there
   * is nothing measured yet, so the screen never shows a guess. wpm is null when the run counts no words;
   * endMs is null when the total is unknown. The owner asked for both figures on a running translation.
   */
  function runPace(run, nowMs) {
    const speed = run && run.phase === "running" ? run.speed : null;
    if (!speed || !(speed.texts > 0) || !(speed.ms > 0)) {
      return null;
    }
    const wpm = run.words !== undefined && run.words !== null && speed.words > 0
      ? Math.round(speed.words / (speed.ms / 60000)) : null;
    const known = run.total !== undefined && run.total !== null && Number(run.total) > 0;
    const left = known ? Math.max(0, Number(run.total) - Number(run.done || 0)) : null;
    const endMs = left === null ? null : (nowMs === undefined ? now() : nowMs) + left * (speed.ms / speed.texts);
    return { wpm: wpm, endMs: endMs };
  }

  // ---------------------------------------------------------------- icons and buttons

  /**
   * A codicon (VS Code's own icon font): <span class="codicon codicon-NAME">. Decorative by default;
   * with label it is announced as an image. css/screens.css draws a plain shape for the state icons
   * until the codicon font is loaded (host.js marks <html> "codicons-ready" when it is), so a state
   * never shows an empty box.
   */
  function icon(name, options) {
    const o = options || {};
    return el("span", {
      class: names("codicon", "codicon-" + name, o.spin && "codicon-modifier-spin", o.tone && "tone-" + o.tone, o.class),
      role: o.label ? "img" : null,
      "aria-label": o.label || null,
      "aria-hidden": o.label ? null : "true"
    });
  }

  /** The spinner shown while work runs; under reduce motion it stands still (css). */
  function spinner(label) {
    return icon("loading", { spin: true, label: label, class: "kit-spinner" });
  }

  /**
   * A VS Code button. spec: {label, onClick, kind: "primary"|"action"|"secondary"|"link"|"text-action", icon, title,
   * disabled, busyOnClick (default true for every kind except link)}. Looks (style guide 5.2): primary and
   * action are the blue button (primary also carries the per-tab marker, action does not); secondary is the
   * grey button for every other standalone choice (Cancel, Dismiss, Back); link is text only, for an inline
   * Show details / Learn more or a navigation link; text-action is the same text-only look for a button that runs an op
   * (a row's Use This Size), so it is never mistaken for a link by the style guard. The click shows a busy look at
   * once (style guide 7.9: a visible change within 100 ms); clearBusy() or the tab's next state ends it.
   */
  function button(spec) {
    const s = spec || {};
    const kind = s.kind || "secondary";
    const node = el("button", {
      type: "button",
      // Four kinds, three looks (style guide 5.2). "primary" is the blue .btn plus the marker class the host
      // counts per tab; "action" is the same blue .btn WITHOUT the marker (the one forward step of a card
      // whose tab already has its marked primary, so the per-tab count stays truthful); "secondary" is the
      // ONE grey look; "link" is the text-only .btn-link (no fill, no edge, the theme's link color).
      class: names("btn", kind === "primary" && "btn-primary", kind === "secondary" && "btn-secondary", kind === "link" && "btn-link", kind === "text-action" && "btn-text-action"),
      title: s.title || null,
      "aria-label": s.ariaLabel || null
    }, [s.icon ? icon(s.icon) : null, el("span", { class: "btn-label", text: s.label })]);
    node.disabled = Boolean(s.disabled);
    const busyOnClick = s.busyOnClick === undefined ? kind !== "link" : Boolean(s.busyOnClick);
    listen(node, "click", "kit button: node click", function (event) {
      // A busy button already did its work; a second click must not send the action twice.
      if (node.getAttribute("aria-busy") === "true") {
        return;
      }
      if (busyOnClick) {
        setBusy(node, true);
      }
      if (typeof s.onClick === "function") {
        // Fix (error audit G7/G8): a handler that threw left the button spinning for good with no word of why.
        // The failure is reported, the busy look ends so the click can be retried, and the card says what failed.
        runClick("button " + (s.label || s.title || "unnamed"), node, s.onClick, event);
      }
    });
    // An opener (Open Log, Open Report, Open File) marked copyPath gets its Copy Path twin right beside it.
    return s.copyPath && typeof s.onClick === "function" ? withCopyPath(node, s) : node;
  }

  // The Copy Path click in progress, or null. While set, host.js turns the opener's one open message into the same
  // message with copy:true and drops any other message, so the twin can only ever copy what its opener opens.
  let copyRun = null;

  /** True while a Copy Path click runs its opener's handler (host.js send asks this). */
  function copying() {
    return copyRun !== null;
  }

  /** Called by host.js when it turned the opener's message into a copy request. */
  function copySent() {
    if (copyRun) { copyRun.sent = true; }
  }

  /** How long "Copied" stays on a Copy Path button before it reads Copy Path again. */
  const COPIED_MS = 1500;

  /**
   * Put a Copy Path button beside an opener (the one source of this action: every Open Log, Open Report and Open File
   * button passes copyPath: true). The twin runs the opener's own handler in copy mode, so it copies exactly what
   * the opener would open, never a second path of its own (copyPath may instead be a function that sends the opener's
   * own copy op, for an opener that is an op, not a token). The twin is icon-only (title and aria-label "Copy Path"):
   * its icon swaps to a check for a moment when the path was put on the clipboard (or to a cross when the opener sent
   * nothing to copy), and a polite live status says "Copied" / "Not copied", so the click is never silent for sight or
   * for a screen reader; a refused clipboard is said in the card by the extension. The wrapper is inline-flex with no
   * gap (css/screens.css) so the pair reads as one joined control and stays one flex item of its parent's row.
   */
  function withCopyPath(node, s) {
    const copyLabel = t("kit.copy_path");
    // Fix: with many rows on a screen every twin read just "Copy Path". When the opener has its own accessible name
    // (for example the file's name) the twin's name says which path it copies; the visible title stays short.
    const twinName = s.ariaLabel ? copyLabel + ": " + s.ariaLabel : copyLabel;
    const quiet = iconOnlyCopy({ name: twinName, kind: s.kind === "link" ? "link" : "secondary", onClick: function (event) {
      // copyPath as a function: the opener is an op that has its own copy op; the tab says the outcome in its card
      // (the redraw after an op replaces this button, so an icon change here would not be seen).
      if (typeof s.copyPath === "function") {
        s.copyPath(event);
        return;
      }
      const run = { sent: false };
      copyRun = run;
      try {
        s.onClick(event);
      } finally {
        // Cleared even when the handler threw, so a later real open is never turned into a copy.
        copyRun = null;
      }
      quiet.flash(run.sent);
    } });
    return el("span", { class: "kit-copy-pair" }, [node, quiet.button, quiet.status]);
  }

  /**
   * The ONE icon-only Copy Path button (owner rule: Copy Path never shows a visible text label, to keep screens quiet).
   * Used by the opener's twin (withCopyPath) and by the copy fix buttons that copy a path (copyButton), so the look,
   * the names and the feedback cannot drift apart. Hide nothing: the label is moved, not removed. It stays in the DOM
   * as the visually hidden .btn-label and in title and aria-label (spec.name, "Copy Path" or "Copy Path: file").
   * spec: {name, kind, onClick}. Returns {button, status, flash(ok)}: flash swaps the icon to a check (copied) or a
   * cross (nothing copied) and sets the polite live status "Copied" / "Not copied"; both revert after COPIED_MS.
   */
  function iconOnlyCopy(spec) {
    const copyLabel = t("kit.copy_path");
    // Pending icon-revert timer (see flash).
    let revertTimer = null;
    const twin = button({ label: copyLabel, ariaLabel: spec.name || copyLabel, title: copyLabel, kind: spec.kind || "secondary",
      icon: "copy", busyOnClick: false, onClick: spec.onClick });
    twin.classList.add("kit-copy-twin");
    // The visible label is dropped (icon-only); the accessible name is the aria-label above.
    // Own class (not .sr-only: the announcement lookup of .sr-only must not find a button label; not a .btn-* selector: the
    // button-look guard allows only the shared looks). css/screens.css hides it the same way as .sr-only.
    twin.querySelectorAll(".btn-label")[0].classList.add("kit-copy-label");
    // Live region for the outcome: sits next to the button so it is announced without moving focus.
    const status = el("span", { class: "kit-copy-status", role: "status", "aria-live": "polite" });
    /** Swap the twin's codicon in place (a new node would drop the button's focus ring on redraw). */
    function setTwinIcon(name) {
      const glyph = twin.querySelectorAll(".codicon")[0];
      if (glyph) { glyph.className = names("codicon", "codicon-" + name); }
    }
    return {
      button: twin,
      status: status,
      flash: function (ok) {
        // Icon swap (check = copied, close = nothing to copy) plus the spoken status; both revert after COPIED_MS.
        setTwinIcon(ok ? "check" : "close");
        status.textContent = t(ok ? "kit.copy.done" : "kit.copy.not_done");
        // Fix: a second click inside the window kept the first click's timer, which reset the check icon early.
        // The pending timer is cancelled before a new one is set.
        if (revertTimer) { root.clearTimeout(revertTimer); }
        revertTimer = root.setTimeout(function () { revertTimer = null; setTwinIcon("copy"); status.textContent = ""; }, COPIED_MS);
      }
    };
  }

  /**
   * Run a click handler under a guard. On a throw (or a rejected promise the handler returned) the failure is
   * reported, the button's busy look is taken off so it can be pressed again, and the error is drawn in its card.
   */
  function runClick(context, node, fn, event) {
    const fail = function (err) {
      const report = reportError(context, err);
      try { setBusy(node, false); } catch (inner) { /* a detached node has nothing to clear */ }
      showError(node, report);
    };
    try {
      const out = fn(event);
      if (out && typeof out.then === "function") { out.then(null, fail); }
    } catch (err) {
      fail(err);
    }
  }

  /** The tab's one primary button (style guide 5.2); host.js warns when a tab shows two. */
  function primary(label, onClick, options) {
    return button(Object.assign({}, options || {}, { label: label, onClick: onClick, kind: "primary" }));
  }

  /**
   * A setting's explanation as a disclosure (style guide 5.2): a text button with a chevron and the word
   * "Explain", and the paragraph it opens inline. spec: {id (the paragraph's DOM id), text, about (the
   * element naming the setting), open, onToggle(open)}. Returns {button, about}; the caller places both.
   * Fix: this was an (i) icon button built six times, which did not look like something that expands, and
   * whose tooltip was a sentence templated from the setting's name ("What If this model will not load,
   * try does"). The name now reaches a screen reader through aria-describedby, so no sentence is built.
   * The class names set-info and set-about are the hooks of the styles and tests.
   */
  function explain(spec) {
    let open = Boolean(spec.open);
    const about = el("p", { class: "set-about", id: spec.id, hidden: !open, text: spec.text });
    const node = button({ label: t("kit.explain"), kind: "link", icon: open ? "chevron-down" : "chevron-right",
      onClick: function () {
        open = !open;
        about.hidden = !open;
        node.setAttribute("aria-expanded", String(open));
        // The chevron points down while the text is shown, as every fold on these screens does.
        node.children[0].classList.remove(open ? "codicon-chevron-right" : "codicon-chevron-down");
        node.children[0].classList.add(open ? "codicon-chevron-down" : "codicon-chevron-right");
        // A tab that redraws its rows keeps the open state itself.
        if (typeof spec.onToggle === "function") { spec.onToggle(open); }
      } });
    node.classList.add("set-info");
    node.setAttribute("aria-expanded", String(open));
    node.setAttribute("aria-controls", spec.id);
    // "Explain" repeats on every row, so the setting's own name is read after it.
    if (spec.about) {
      spec.about.setAttribute("id", spec.id + "-name");
      node.setAttribute("aria-describedby", spec.id + "-name");
    }
    return { button: node, about: about };
  }

  /**
   * An explanation that is not needed at a glance (owner, 2027-01-02: "useless information that could be hidden inside
   * (I) info tooltips"): an (i) whose tooltip and accessible name are the words. It is no control and runs nothing.
   * Put it where the paragraph was: as the first thing in a section, or right after a heading, it moves to that header
   * (settleAbouts), so it takes no line of its own. Link markup is dropped, since a tooltip cannot be clicked.
   */
  function about(text) {
    const words = String(text || "").replace(/\[([^\]]+)\]\((?:[^()]*)\)/g, "$1");
    return el("span", { class: "kit-about", title: words, tabindex: "0", role: "img", "aria-label": words }, icon("info"));
  }

  /** True when node is an element with this class. */
  function hasClass(node, name) { return Boolean(node && node.classList && node.classList.contains(name)); }

  /** The header an (i) explains: its section's header when it opens the body, else the heading before it; null for none. */
  function aboutHome(node) {
    // A section may wrap its content in a plain box; the (i) that opens the box opens the section.
    for (let at = node, box = node.parentNode; box && box.classList; at = box, box = box.parentNode) {
      if (hasClass(box, "kit-fold-body")) {
        // The title, count and status stay first; the (i) ends the header.
        return Array.prototype.filter.call(box.parentNode.children, function (n) { return hasClass(n, "kit-fold-head"); })[0] || null;
      }
      if (box.children[0] !== at || !/^(div|section)$/i.test(box.tagName)) { break; }
    }
    const list = Array.prototype.slice.call((node.parentNode && node.parentNode.children) || []);
    const before = list[list.indexOf(node) - 1];
    return before && (/^h[1-6]$/i.test(before.tagName || "") || hasClass(before, "review-tool-title") || hasClass(before, "set-label")) ? before : null;
  }

  /** Move every (i) under scope to the header it explains, in place of the one an earlier draw left there. */
  function settleAbouts(scope) {
    if (!scope || !scope.querySelectorAll) { return; }
    Array.prototype.slice.call(scope.querySelectorAll(".kit-about")).forEach(function (node) {
      const home = aboutHome(node);
      if (!home) { return; }
      const old = Array.prototype.filter.call(home.children, function (n) { return hasClass(n, "kit-about"); })[0];
      if (old) { old.remove(); }
      home.appendChild(node);
    });
  }

  /**
   * A quiet toolbar icon button ("...", x, Refresh): the label is its accessible name and tooltip.
   * Look (style guide 5.2, plan 5.2): VS Code's own toolbar icon, the native .tool-btn (no fill, the icon
   * color, the toolbar hover). It used to be the filled blue .btn, so a row of (i) and x squares had the
   * weight of an alert badge and outranked the real actions.
   */
  function iconButton(name, label, onClick, options) {
    const o = options || {};
    // .is-icon stays as a hook for tests and the busy spin; it carries no look of its own.
    const node = el("button", { type: "button", class: names("tool-btn", "is-icon", o.class), title: label, "aria-label": label },
      icon(name));
    listen(node, "click", "kit iconButton: node click", function (event) {
      if (typeof onClick === "function") {
        // Same trap as button(): report, end any busy look, draw the failure in the card.
        runClick("icon button " + label, node, onClick, event);
      }
    });
    return node;
  }

  /**
   * Show or end a button's busy look: a spinner in front of its label, aria-busy, and no second
   * click. The label stays, so the reader still sees what is running.
   */
  function setBusy(node, busy) {
    const has = node.getAttribute("aria-busy") === "true";
    if (busy === has) {
      return;
    }
    if (busy) {
      node.setAttribute("aria-busy", "true");
      node.classList.add("is-busy");
      node.insertBefore(spinner(), node.children[0] || null);
    } else {
      node.removeAttribute("aria-busy");
      node.classList.remove("is-busy");
      // children is a live collection in a browser; copy it before removing from it.
      Array.prototype.slice.call(node.children).filter(function (c) {
        return c.classList && c.classList.contains("kit-spinner");
      }).forEach(function (c) { c.remove(); });
    }
  }

  /** End every busy button under scope (host.js calls this when the tab's next state arrives). */
  function clearBusy(scope) {
    scope.querySelectorAll("button.is-busy").forEach(function (b) { setBusy(b, false); });
  }

  // Control -> the function that puts it back to what the last state said (see optimistic).
  const optimisticReverts = new WeakMap();

  /**
   * A control that showed its new value at once (a switch flipped, a list disabled while "Saving" shows) registers
   * how to put itself back. Fix (review): when the host refused the change or changed nothing, the tab's section
   * signature was unchanged, so nothing redrew it and the control stayed flipped and disabled for good. The tab's
   * next state (the host always sends one after a click) runs settleOptimistic, which calls revert for every control
   * still on the page; a control the redraw replaced is gone from the page and needs no revert.
   */
  function optimistic(node, revert) {
    optimisticReverts.set(node, revert);
    node.classList.add("is-optimistic");
  }

  /**
   * optimistic() plus the words. Fix: a control still on the page when the next state arrives means the host refused
   * the change or changed nothing (a changed state redraws and replaces it). Putting it back silently left the person
   * with a switch that snapped back and no reason, so the revert is followed by a line in the control's own card
   * saying what happened, why and what to do (style guide 7.11); the button or switch is enabled again, so a retry is
   * one click away. A refusal that carries its own outcome note redraws the section and never reaches this line.
   */
  function optimisticUnchanged(node, revert) {
    optimistic(node, function () {
      revert();
      showError(node, { message: "" }, { line: t("kit.unchanged.line") });
    });
  }

  /** Put every optimistic control under scope back to the state it was drawn from (host.js, after a tab redraw). */
  function settleOptimistic(scope) {
    scope.querySelectorAll(".is-optimistic").forEach(function (node) {
      const revert = optimisticReverts.get(node);
      optimisticReverts.delete(node);
      node.classList.remove("is-optimistic");
      if (typeof revert !== "function") { return; }
      // A revert that throws is reported and drawn in the control's card; the rest still run.
      guard("kit optimistic revert", revert, function (report) { showError(node, report); })();
    });
  }

  // ---------------------------------------------------------------- chips

  /**
   * A row of toggle chips (Problems' Broken 162, Warnings 312, ...). spec: {label (group name for a
   * screen reader), items: [{id, label, count, tone}], selected: id or [ids], multi, onSelect(id)}.
   * Returns {node, update(items, selected)}; counts roll to their new value.
   */
  function chips(spec) {
    const s = spec || {};
    const node = el("div", { class: "kit-chips", role: "group", "aria-label": s.label || null });
    const known = {};
    let selected = [];

    /** True when the chip with id is pressed. */
    function isOn(id) {
      return selected.indexOf(id) >= 0;
    }

    /** One chip button, made once per id and then updated in place. */
    function make(item) {
      const counter = count(item.count);
      const name = el("span", { class: "kit-chip-label" });
      const chip = el("button", { type: "button", class: "pick kit-chip", dataset: { id: item.id } },
        [item.tone ? icon(toneIcon(item.tone), { tone: item.tone }) : null, name, counter.node]);
      listen(chip, "click", "kit chips: chip click", function () {
        if (typeof s.onSelect === "function") {
          s.onSelect(item.id);
        }
      });
      // Left and Right move between chips, so the row is one stop for Tab.
      listen(chip, "keydown", "kit chips: chip keydown", function (event) { roveKeys(event, node, "button.kit-chip"); });
      return { chip: chip, counter: counter, name: name };
    }

    /** Draw items in order, reusing chips that stay. */
    function update(items, sel) {
      selected = Array.isArray(sel) ? sel.slice() : (sel === undefined || sel === null ? [] : [sel]);
      const order = [];
      (items || []).forEach(function (item) {
        const part = known[item.id] || (known[item.id] = make(item));
        part.name.textContent = item.label;
        part.counter.set(item.count);
        // A chip with no number shows only its name; zero is shown, since "Broken 0" is news.
        part.counter.node.hidden = item.count === null || item.count === undefined;
        part.chip.setAttribute("aria-pressed", String(isOn(item.id)));
        part.chip.classList.toggle("is-on", isOn(item.id));
        statusFrame(part.chip, item.tone);
        order.push(part.chip);
      });
      Object.keys(known).forEach(function (id) {
        if (!(items || []).some(function (i) { return i.id === id; })) {
          known[id].chip.remove();
          delete known[id];
        }
      });
      order.forEach(function (chip) { node.appendChild(chip); });
      roveInit(node, "button.kit-chip", function (c) { return c.getAttribute("aria-pressed") === "true"; });
    }

    update(s.items, s.selected);
    return { node: node, update: update };
  }

  /**
   * The active filters as removable chips ("German x"). spec: {items: [{id, label}], onRemove(id)}.
   * Returns {node, update(items)}.
   */
  function filterChips(spec) {
    const s = spec || {};
    const node = el("div", { class: "kit-filters", role: "group", "aria-label": t("kit.chip.filters") });
    /** Draw the chips; an empty list hides the row. */
    function update(items) {
      node.replaceChildren();
      (items || []).forEach(function (item) {
        const remove = el("button", { type: "button", class: "list-btn kit-filter-remove", title: t("kit.chip.remove", { label: item.label }),
          "aria-label": t("kit.chip.remove", { label: item.label }) }, icon("close"));
        listen(remove, "click", "kit filterChips: remove click", function () {
          // The chip fades at once, so the click is seen before the extension answers.
          chip.classList.add("is-leaving");
          if (typeof s.onRemove === "function") {
            s.onRemove(item.id);
          }
        });
        const chip = el("span", { class: "kit-filter" }, [el("span", { text: item.label }), remove]);
        node.appendChild(chip);
      });
      node.hidden = !(items || []).length;
    }
    update(s.items);
    return { node: node, update: update };
  }

  /** The codicon for a state tone. */
  function toneIcon(tone) {
    return { ok: "pass", warn: "warning", bad: "error", missing: "circle-outline", info: "info" }[tone] || "circle-outline";
  }

  /**
   * Roving focus for a row of controls: only one is a Tab stop; arrows move between them. pick
   * chooses the stop (the pressed chip, the active tab), else the first.
   */
  function roveInit(container, selector, pick) {
    const all = container.querySelectorAll(selector);
    const list = Array.prototype.slice.call(all);
    const stop = list.find(pick) || list[0];
    list.forEach(function (c) { c.setAttribute("tabindex", c === stop ? "0" : "-1"); });
  }

  /** Arrow, Home and End keys inside a roving row; returns the control moved to, or null. */
  function roveKeys(event, container, selector) {
    const list = Array.prototype.slice.call(container.querySelectorAll(selector));
    const at = list.indexOf(event.currentTarget || event.target);
    const moves = { ArrowRight: at + 1, ArrowDown: at + 1, ArrowLeft: at - 1, ArrowUp: at - 1, Home: 0, End: list.length - 1 };
    if (at < 0 || !Object.prototype.hasOwnProperty.call(moves, event.key)) {
      return null;
    }
    // The page must not scroll while the arrows move focus.
    if (event.preventDefault) {
      event.preventDefault();
    }
    const next = list[(moves[event.key] + list.length) % list.length];
    list.forEach(function (c) { c.setAttribute("tabindex", c === next ? "0" : "-1"); });
    next.focus();
    return next;
  }

  // ---------------------------------------------------------------- collapsible sections

  /*
   * The one open-and-close part of the product. What the user chose is kept here by id, so a redraw or
   * an automatic recheck cannot close or reopen a section, and handed to the extension (host.js), which
   * keeps it after the panel is closed. Only a click or a key press is a choice: opening done by code
   * (a question or a result inside, a search hit) is never remembered.
   */
  let foldChoices = {};
  let saveFold = null;

  /** Take the remembered choices and the function that stores a new one (host.js, on init). */
  function setFolds(initial, save) {
    // A copy, so a later choice never changes the message it came from.
    foldChoices = Object.assign({}, initial && typeof initial === "object" ? initial : {});
    saveFold = typeof save === "function" ? save : null;
  }

  /** The user's own choice for a section, or undefined when they never made one. */
  function foldChoice(id) {
    return Object.prototype.hasOwnProperty.call(foldChoices, id) ? Boolean(foldChoices[id]) : undefined;
  }

  /** Keep a choice here and in the extension. */
  function rememberFold(id, open) {
    foldChoices[id] = Boolean(open);
    if (saveFold) { saveFold(id, Boolean(open)); }
  }

  /**
   * A collapsible section on the native <details>, so Tab, Enter and Space work without extra code.
   * Every header carries a pill (style guide 7.17): the count of what is inside (0 included), or, for a fold whose content cannot be
   * counted (a form, free text, buttons), spec.fact, the one key fact as the pill's words ("Draft", "Off"); a fact marks the fold
   * data-countless. A fold with neither is drawn without a pill and marked data-pill="missing", which
   * screens.collapsible.test.ts fails on.
   * spec: {id (remembered by it), title, count (drawn as a pill), countLabel (its unit, "4 models"), fact (see above), level and word (the header's status, so a closed part
   * never hides a warning), note (a short line on the header), fixes (the header's warnings with their buttons; the fold shows them while closed and opens itself when one is pressed), open (default when the user never
   * chose; closed otherwise), class, titleClass, children, onToggle(open)}.
   * Returns {node, body, update(next), isOpen(), setOpen(open), reveal(), defaultOpen(open), restore()}.
   */
  function fold(spec) {
    const s = spec || {};
    let wanted = Boolean(s.open);
    // How many header fixes the last update drew.
    let fixCount = 0;
    const title = el("span", { class: names("kit-fold-title", s.titleClass) });
    const counter = el("span", { class: "kit-count kit-fold-count", hidden: true });
    const badge = status({});
    const note = el("span", { class: "kit-fold-note", hidden: true });
    // The header's own fixes (spec.fixes): each warning inside the section as its reason and the button that clears it,
    // so a closed section never says "open me for the fix". Hidden by CSS while the section is open (the fix is inside).
    const fixesNode = el("span", { class: "kit-fold-fixes", hidden: true });
    // A click on a fix is the fix's own, never the header's open or close.
    listen(fixesNode, "click", "kit fold: fixesNode click", function (event) { if (event && event.stopPropagation) { event.stopPropagation(); } });
    const summary = el("summary", { class: "kit-fold-head" },
      [icon("chevron-right", { class: "kit-fold-chevron" }), title, counter, badge.node, note, fixesNode]);
    const body = el("div", { class: "kit-fold-body" }, s.children);
    const node = el("details", { class: names("kit-fold", s.class), dataset: { fold: s.id } }, [summary, body]);

    /** True while the section is open (the attribute is what the browser keeps current). */
    function isOpen() { return node.hasAttribute("open"); }

    /** Open or close without remembering it. */
    function setOpen(open) {
      if (open) { node.setAttribute("open", ""); } else { node.removeAttribute("open"); }
      // A closed More section is not on the page (settleMore); opened from anywhere it shows at once, so a jump can scroll to it.
      if (open && node.saropaMore) { node.hidden = false; }
      showFixes();
    }

    /**
     * The header's fixes show only while the section is closed (the fix is inside an open one). Every open and close
     * passes through here, so no caller has to redraw them; hidden rather than removed, so a button pressed in them
     * stays in the page while its click is handled.
     */
    function showFixes() { fixesNode.hidden = !fixCount || isOpen(); }

    /** Back to what the user chose, else the default (after a search or a forced opening). */
    function restore() {
      const chosen = foldChoice(s.id);
      setOpen(chosen === undefined ? wanted : chosen);
    }

    /** The default can depend on data that arrives later (a step with something to do). */
    function defaultOpen(open) {
      wanted = Boolean(open);
      // A section the user already opened or closed stays as they left it.
      if (foldChoice(s.id) === undefined) { setOpen(wanted); }
    }

    /** Redraw the header; fields left out keep what they show. */
    function update(next) {
      const n = next || {};
      if (n.title !== undefined) { title.textContent = n.title; }
      if ("count" in n) {
        const none = n.count === null || n.count === undefined;
        counter.hidden = none;
        counter.textContent = none ? "" : number(n.count);
        // The count is a pill named by its unit (n.countLabel, "4 models"), never a bare number.
        if (!none) { pill(counter, n.count, n.countLabel); }
        // Fix (review): a fold that once showed a fact stayed marked countless after a count replaced it, so the
        // "every header has a pill" check was blind to it. A count makes the header countable again; a fact below re-marks it.
        if (!none) { node.removeAttribute("data-countless"); }
      }
      // A countless fold (form, free text) shows its one key fact in the same pill; the fact wins over a missing count.
      if (n.fact !== undefined && n.fact !== null && n.fact !== "") {
        counter.hidden = false;
        // The fact is the explicit mark that this fold's content is not countable (the collapsible test allows only these).
        node.dataset.countless = "true";
        counter.textContent = String(n.fact);
        pill(counter, 0, String(n.fact));
      }
      // Tell the checks whether the header ended up with a pill: a fold without one (and not marked countless) is a defect.
      node.dataset.pill = counter.hidden ? "missing" : "shown";
      if ("level" in n) {
        badge.update({ level: n.level, word: n.word });
        statusFrame(node, n.level);
      }
      if ("note" in n) {
        note.hidden = !n.note;
        note.textContent = n.note || "";
      }
      // fixes: [{text (why), label and onClick (the button that clears it; none: the text says what to do and where)}].
      if ("fixes" in n) {
        const list = Array.isArray(n.fixes) ? n.fixes : [];
        fixCount = list.length;
        fixesNode.replaceChildren.apply(fixesNode, list.map(function (f) {
          // A header fix runs in the section: it opens first, so the run's progress and outcome are seen.
          const run = f.onClick ? function (event) { choose(true); return f.onClick(event); } : f.onClick;
          return el("span", { class: "kit-fold-fix" }, [el("span", { text: f.text }),
            f.label ? button({ label: f.label, onClick: run, busyOnClick: f.busyOnClick, disabled: f.disabled, title: f.title }) : null]);
        }));
        showFixes();
      }
    }

    /** The user's own open or close: applied, remembered and told to the tab. */
    function choose(open) {
      setOpen(open);
      rememberFold(s.id, open);
      if (typeof s.onToggle === "function") { s.onToggle(open); }
    }

    // A click (the browser also sends one for Enter and Space) is the user's choice. It is applied
    // here and the browser's own toggle is stopped, so the two never undo each other.
    listen(summary, "click", "kit fold: summary click", function (event) {
      if (event && event.preventDefault) { event.preventDefault(); }
      choose(!isOpen());
    });
    // For the header's Expand All button (closedSections): the same act as a click, so a
    // later redraw cannot close the section again, and where the keyboard goes afterwards.
    // show() opens it without remembering (a part inside was revealed by code).
    node.saropaSection = { head: summary, closed: function () { return !isOpen(); }, open: function () { choose(true); }, show: function () { setOpen(true); } };
    update({ title: s.title, count: s.count, countLabel: s.countLabel, fact: s.fact, level: s.level, word: s.word, note: s.note, fixes: s.fixes });
    restore();
    return { node: node, body: body, update: update, isOpen: isOpen, setOpen: setOpen,
      reveal: function () {
        const was = isOpen();
        setOpen(true);
        // The "More" section around it opens too, or the revealed part would stay out of sight. Only when this reveal
        // opened something: a redraw that reveals an already open part must not undo the person's close of More.
        for (let up = node.parentNode; up && !was; up = up.parentNode) { if (up.saropaMore) { up.saropaSection.show(); } }
      }, defaultOpen: defaultOpen, restore: restore };
  }

  // ---------------------------------------------------------------- grouped, selectable list

  // Rows one page of a paged group shows, and the step of Show More (plan 4.7b: 50 a page). One value
  // here, so every paged list in the product moves by the same step.
  const LIST_PAGE = 50;

  /**
   * The rows one page holds for a list spec: pageSize when given, 50 for paged: true, else no paging
   * (Infinity), so a list that never asked for pages draws every row as it always did.
   */
  function pageSizeOf(spec) {
    if (Number(spec.pageSize) > 0) { return Math.floor(Number(spec.pageSize)); }
    return spec.paged ? LIST_PAGE : Infinity;
  }

  /**
   * The grouped list (Problems, Review, Engines): every list of like items as collapsed summary rows (plan
   * 5.3). A group's header is its summary row: name, count (with its unit as tooltip), one status icon and
   * one fix button, so a closed group still shows its warning and what clears it (style guide 7.11). Rows
   * have a checkbox and the tab's own content. Updates are keyed by id, so a row that stays keeps its
   * checkbox, focus and place; a row that goes slides out; a new row fades in.
   *
   * Paging (plan 4.7b): with paged or pageSize, an open group shows one page of rows with "Showing 1–50 of
   * N", Show 50 More, Previous and Next. Only rows that have been on screen are built, so a group of
   * thousands stays light. Selection, Select All {n} and reveal work on every row, on screen or not.
   *
   * Compact rows (plan 4.7b): a row with `compact` is one line (its summary and its first action); a click
   * on the line opens the row's full card (`content`, which may be a function so a card is only built when
   * it is opened).
   *
   * Two levels (Review): a group with `sections` (the same shape as a group) holds no rows of its own; its sections
   * open and close inside it. `lazy` builds a group's rows only while it and its parent are open. `slot` is a node
   * kept under the group's line (its run bar). `more` {label, onClick} is the button under the rows that asks for
   * the rows not sent yet.
   *
   * spec: {label, selectable, closed (every group starts closed, plan 5.3), paged, pageSize, groups: [{id,
   *   title, detail, tone, count, countLabel (the count with its unit, "120 texts", as tooltip), collapsed
   *   (starts closed), fix: {label, onClick, kind (default "action": the safe fix that clears a warning is
   *   blue), title} or action (a node), rows: [{id, label, content (node or function), compact (one line, no
   *   buttons), action (the row's first action, beside the line), level, word, busy, error}]}],
   *   collapsed: [groupIds], foldId (remember each group's open or closed choice under it),
   *   onSelect(ids), onRowToggle(id, open), empty: node shown when no row exists}
   * Returns {node, update(groups), selected(), select(ids), selectAll(on), clear(), reveal(id), openRow(id),
   *   setRowBusy(id, on), setRowError(id, text), total()}.
   */
  function groupedList(spec) {
    const s = spec || {};
    const node = el("div", { class: "kit-list", role: "region", "aria-label": s.label || null });
    const size = pageSizeOf(s);
    const groups = {};
    // Built row shells, by id. Only rows that have been on a page are built, so a paged group of
    // thousands holds one page of nodes (plus the pages the reader visited), not every row.
    const rows = {};
    // Every row's latest data and its group, on screen or not: selection, paging and refusals use these.
    const data = {};
    const groupOf = {};
    // Every row id in list order (groups in order, rows in order inside each): the order of selected().
    let order = [];
    // What each row carried at the last update, so a new refusal is told from one already shown.
    const seen = {};
    const picked = new Set();
    const collapsed = new Set(s.collapsed || []);
    // Compact rows the reader opened to their full card; kept over updates while the row exists.
    const openRows = new Set();
    let emptyNode = null;

    /** Tell the tab which rows are selected. */
    function notify() {
      if (typeof s.onSelect === "function") {
        s.onSelect(selected());
      }
    }

    /** The selected row ids, in list order, on every page. */
    function selected() {
      return order.filter(function (id) { return picked.has(id); });
    }

    /** True when a group holds more rows than one page, so it pages and names its Select All count. */
    function isPaged(g) {
      return g.rowIds.length > size;
    }

    /** True when the group and every group around it are open, so its rows are on screen. */
    function onScreen(g) {
      for (let at = g; at; at = at.parent) {
        if (at.toggle.getAttribute("aria-expanded") !== "true") { return false; }
      }
      return true;
    }

    /** Set a group's checkboxes from its rows (every page): on, off or mixed; the group around it follows. */
    function syncGroupBox(g) {
      if (g.parent) { syncGroupBox(g.parent); }
      if (!g.box) {
        return;
      }
      const ids = g.rowIds;
      const on = ids.filter(function (id) { return picked.has(id); }).length;
      [g.box, g.allBox].forEach(function (box) {
        box.checked = on > 0 && on === ids.length;
        box.indeterminate = on > 0 && on < ids.length;
      });
      // The line names the full number, so the reader knows the box reaches rows on other pages.
      g.allText.textContent = t("kit.list.select_all_group", { count: number(ids.length) });
    }

    /** Select or clear every row of one group, on every page; never rows of another group. */
    function pickGroup(g, on) {
      g.rowIds.forEach(function (id) {
        if (on) { picked.add(id); } else { picked.delete(id); }
        const r = rows[id];
        // A row not built yet takes its checkbox state from picked when it first reaches a page.
        if (r && r.box) {
          r.box.checked = on;
          r.node.classList.toggle("is-selected", on);
        }
      });
      // The sections' own boxes follow a tick on the group around them.
      g.children.forEach(syncSection);
      syncGroupBox(g);
      notify();
    }

    /** Set one section's boxes from its rows without walking back up (its parent is synced by the caller). */
    function syncSection(child) {
      if (!child.box) { return; }
      const on = child.rowIds.filter(function (id) { return picked.has(id); }).length;
      [child.box, child.allBox].forEach(function (box) {
        box.checked = on > 0 && on === child.rowIds.length;
        box.indeterminate = on > 0 && on < child.rowIds.length;
      });
    }

    /**
     * Make one group's shell once: the summary row (disclosure, checkbox, title, count, meaning, fix, status),
     * the Select All line of a paged group, the rows, and the pager.
     */
    function makeGroup(group) {
      const g = { id: group.id, rowIds: [], start: 0, shown: size, fix: null, fixNode: null, fixKey: null,
        parent: null, children: [], lazy: false, moreKey: null };
      g.sections = el("div", { class: "kit-sections" });
      g.slot = el("div", { class: "kit-group-slot" });
      g.foot = el("div", { class: "kit-group-more" });
      g.title = el("span", { class: "kit-group-title" });
      g.toggle = el("button", { type: "button", class: "list-btn kit-group-toggle", "aria-expanded": "true" },
        [icon("chevron-down", { class: "kit-chevron" }), g.title]);
      g.counter = count(group.count);
      g.status = status({});
      g.detail = el("span", { class: "kit-group-detail" });
      g.body = el("ul", { class: "kit-rows", role: "list" });
      // What an open group says when it has no row to show (`note`: a node), so it never opens empty.
      g.note = el("div", { class: "kit-group-note", hidden: true });
      // One control that acts on the whole group (its fix button, or a tab's own `action` node), beside its title.
      g.action = el("span", { class: "kit-group-action" });
      /** The user's own open or close of this group. */
      function choose(open) {
        setOpen(g, open);
        // A lazy group's rows are built on its first opening, and so are those of its open sections.
        drawOpened(g);
        // The user's choice outlives a rebuild of the list and the panel (same store as fold()).
        if (s.foldId) { rememberFold(s.foldId + ":" + g.id, open); }
      }
      listen(g.toggle, "click", "kit groupedList: g.toggle click", function () {
        choose(g.toggle.getAttribute("aria-expanded") !== "true");
      });
      if (s.selectable) {
        g.box = el("input", { type: "checkbox", class: "kit-group-box" });
        listen(g.box, "change", "kit groupedList: g.box change", function () { pickGroup(g, g.box.checked); });
        // A paged group's box says how far it reaches ("Select All 12,340 in This Group", plan 4.7b): a
        // bare header box over one page of 50 would hide that it also takes the rows on other pages.
        g.allBox = el("input", { type: "checkbox", class: "kit-group-all-box" });
        listen(g.allBox, "change", "kit groupedList: g.allBox change", function () { pickGroup(g, g.allBox.checked); });
        g.allText = el("span");
        g.allLine = el("label", { class: "kit-group-all", hidden: true }, [g.allBox, g.allText]);
      }
      g.pager = makePager(g);
      g.node = el("section", { class: "kit-group", dataset: { id: group.id } }, [
        el("div", { class: "kit-group-head" }, [g.box || null, g.toggle, g.counter.node, g.detail, g.action, g.status.node]),
        g.slot,
        g.allLine || null,
        g.body,
        g.note,
        g.sections,
        g.foot,
        g.pager.node
      ]);
      // A group is a section too: the header's Expand All button opens it like a fold().
      g.node.saropaSection = { head: g.toggle,
        closed: function () { return g.toggle.getAttribute("aria-expanded") !== "true"; },
        open: function () { choose(true); } };
      return g;
    }

    /**
     * The pager under a paged group: "Showing 1–50 of N", Show 50 More, Previous, "Page 1 of N", Next.
     * The nodes are made once and only their words change, so focus stays on the button just pressed.
     * The buttons act on this screen only (no message to the extension), so none takes the busy look,
     * which would stay until the tab's next state.
     */
    function makePager(g) {
      const range = el("span", { class: "kit-pager-range", role: "status" });
      const more = button({ label: t("kit.list.show_more", { count: number(LIST_PAGE) }), kind: "link", busyOnClick: false, onClick: function () {
        // Show More keeps the rows already shown and adds the next step below them.
        g.shown += size;
        drawPage(g);
      } });
      const prev = button({ label: t("kit.list.previous"), busyOnClick: false, onClick: function () {
        g.start = Math.max(0, g.start - size);
        g.shown = size;
        drawPage(g);
      } });
      const page = el("span", { class: "kit-pager-page" });
      const next = button({ label: t("kit.list.next"), busyOnClick: false, onClick: function () {
        // Next starts after the last row shown, so rows added by Show More are not shown twice.
        g.start = Math.min(g.rowIds.length, g.start + g.shown);
        g.shown = size;
        drawPage(g);
      } });
      const nodeOf = el("div", { class: "kit-pager", role: "group", hidden: true }, [range, more,
        el("span", { class: "kit-pager-steps" }, [prev, page, next])]);
      return { node: nodeOf, range: range, more: more, prev: prev, page: page, next: next };
    }

    /** Draw the lazy rows that an opening just put on screen: this group's, and those of its sections. */
    function drawOpened(g) {
      if (g.lazy && !g.children.length && onScreen(g)) { drawPage(g); }
      g.children.forEach(drawOpened);
    }

    /** Show the Select All line, the header box and the pager as the group's size and open state ask. */
    function drawChrome(g) {
      const open = g.toggle.getAttribute("aria-expanded") === "true";
      const paged = isPaged(g);
      if (g.box) {
        // One box per group: the header box, or for a paged group the line that names its full number.
        g.box.hidden = paged;
        g.allLine.hidden = !paged || !open;
      }
      g.pager.node.hidden = !paged || !open;
      // Closed groups hide their note with their rows.
      g.note.hidden = !open || !g.note.firstChild;
    }

    /** Move a group's page to the one holding its row at index (a refusal or a row asked for by name). */
    function pageTo(g, index) {
      // An unpaged list has one page; Infinity arithmetic would give NaN.
      if (!Number.isFinite(size) || index < 0) { return; }
      if (index >= g.start && index < g.start + g.shown) { return; }
      g.start = Math.floor(index / size) * size;
      g.shown = size;
    }

    /**
     * Put the group's current page of rows in its body, building rows on first sight and taking rows of
     * other pages out (kept built, so going back keeps their nodes). entering: ids that are new to the list
     * and fade in. Then the pager's words.
     */
    function drawPage(g, entering) {
      const total = g.rowIds.length;
      // Rows that left can shrink a group below the page shown; step back to its last page.
      if (g.start >= total) {
        g.start = total > 0 && Number.isFinite(size) ? Math.floor((total - 1) / size) * size : 0;
        g.shown = size;
      }
      const end = Math.min(total, g.start + g.shown);
      const visible = g.rowIds.slice(g.start, end);
      const want = new Set(visible);
      Object.keys(rows).forEach(function (id) {
        const r = rows[id];
        // Only this group's own rows; a row that moved to another group is placed by that group.
        if (r.group === g.id && !want.has(id) && r.node.parentNode === g.body) { r.node.remove(); }
      });
      // A lazy group that is closed builds nothing; a group with sections holds its rows in them.
      if (g.children.length || (g.lazy && !onScreen(g))) {
        drawChrome(g);
        return;
      }
      visible.forEach(function (id) {
        const row = data[id];
        let r = rows[id];
        // A row that turned compact or back keeps its id but needs the other shell.
        if (r && r.compact !== Boolean(row.compact)) {
          r.node.remove();
          r = null;
        }
        if (!r) { r = rows[id] = makeRow(row); }
        r.group = g.id;
        fillRow(r, row);
        g.body.appendChild(r.node);
        // A new row (not the first draw) fades in, so the reader sees what arrived.
        if (entering && entering.has(id) && !reducedMotion()) {
          r.node.classList.add("is-entering");
          nextFrame(function () { r.node.classList.remove("is-entering"); });
        }
      });
      if (Number.isFinite(size) && total > size) {
        const rest = total - end;
        g.pager.range.textContent = t("kit.list.showing",
          { from: number(total ? g.start + 1 : 0), to: number(end), total: number(total) });
        // Show More names the rows it adds; the last step can be fewer than a page.
        g.pager.more.hidden = rest <= 0;
        const label = g.pager.more.querySelectorAll(".btn-label")[0];
        if (label) { label.textContent = t("kit.list.show_more", { count: number(Math.min(size, rest)) }); }
        g.pager.prev.disabled = g.start === 0;
        g.pager.next.disabled = end >= total;
        g.pager.page.textContent = t("kit.list.page",
          { page: number(Math.floor(g.start / size) + 1), pages: number(Math.ceil(total / size)) });
      }
      drawChrome(g);
    }

    /** Open or close a group; closed groups keep their rows (and selection) but hide them. */
    function setOpen(g, open) {
      g.toggle.setAttribute("aria-expanded", String(open));
      g.node.classList.toggle("is-collapsed", !open);
      g.body.hidden = !open;
      g.sections.hidden = !open;
      g.foot.hidden = !open;
      if (open) { collapsed.delete(g.id); } else { collapsed.add(g.id); }
      drawChrome(g);
    }

    /** Make one row's shell once: checkbox, content holder (or the compact line and its card), status line. */
    function makeRow(row) {
      const r = { id: row.id, compact: Boolean(row.compact) };
      r.content = el("div", { class: "kit-row-content" });
      r.level = status({});
      r.status = el("div", { class: "kit-row-status", role: "status", hidden: true });
      if (s.selectable) {
        r.box = el("input", { type: "checkbox", class: "kit-row-box" });
        listen(r.box, "change", "kit groupedList: r.box change", function () {
          if (r.box.checked) { picked.add(r.id); } else { picked.delete(r.id); }
          r.node.classList.toggle("is-selected", r.box.checked);
          syncGroupBox(groups[r.group]);
          notify();
        });
        // Up and Down move between row checkboxes; Tab still reaches each row's buttons.
        listen(r.box, "keydown", "kit groupedList: r.box keydown", function (event) {
          if (event.key === "ArrowDown" || event.key === "ArrowUp") {
            const boxes = Array.prototype.slice.call(node.querySelectorAll("input.kit-row-box"))
              .filter(function (b) { return !b.closest || !b.closest("[hidden]"); });
            const at = boxes.indexOf(r.box);
            const next = boxes[at + (event.key === "ArrowDown" ? 1 : -1)];
            if (next) {
              if (event.preventDefault) { event.preventDefault(); }
              next.focus();
            }
          }
        });
      }
      let main;
      if (r.compact) {
        // The one line: a list toggle (the native list look) with the row's summary, and its first action
        // beside it, outside the toggle, because a button cannot hold another button.
        r.summary = el("span", { class: "kit-row-summary" });
        r.toggle = el("button", { type: "button", class: "list-btn kit-row-open", "aria-expanded": "false" },
          [icon("chevron-right", { class: "kit-chevron" }), r.summary]);
        r.act = el("span", { class: "kit-row-action" });
        r.card = el("div", { class: "kit-row-card", hidden: true }, r.content);
        listen(r.toggle, "click", "kit groupedList: r.toggle click", function () {
          const open = !openRows.has(r.id);
          if (open) { openRows.add(r.id); } else { openRows.delete(r.id); }
          // Refilled so a card given as a function is built only now, on its first opening.
          if (data[r.id]) { fillRow(r, data[r.id]); }
          if (typeof s.onRowToggle === "function") { s.onRowToggle(r.id, open); }
        });
        main = el("div", { class: "kit-row-main" }, [el("div", { class: "kit-row-line" }, [r.toggle, r.act]), r.card, r.status]);
      } else {
        main = el("div", { class: "kit-row-main" }, [r.content, r.status]);
      }
      r.node = el("li", { class: names("kit-row", r.compact && "is-compact"), dataset: { id: row.id } }, [r.box || null, main, r.level.node]);
      return r;
    }

    /** A row's full card: a node, or a function that builds it (called only when the card is shown). */
    function cardOf(row) {
      return typeof row.content === "function" ? row.content() : row.content;
    }

    /** Fill a row from its data: label, content (or compact line and card), busy spinner, refused-write reason. */
    function fillRow(r, row) {
      if (r.box) {
        r.box.setAttribute("aria-label", t("kit.list.select_row", { row: row.label || row.id }));
        r.box.checked = picked.has(r.id);
      }
      r.node.classList.toggle("is-selected", picked.has(r.id));
      statusFrame(r.node, row.level);
      r.level.update({ level: row.level, word: row.word });
      r.content.replaceChildren();
      if (r.compact) {
        const open = openRows.has(r.id);
        r.summary.replaceChildren();
        append(r.summary, row.compact);
        r.act.replaceChildren();
        append(r.act, row.action || null);
        r.toggle.setAttribute("aria-expanded", String(open));
        r.node.classList.toggle("is-open", open);
        r.card.hidden = !open;
        // A closed card is not built: on a page of 50 compact rows only the opened ones cost a card.
        if (open) { append(r.content, cardOf(row) || el("span", { text: row.label || row.id })); }
      } else {
        append(r.content, cardOf(row) || el("span", { text: row.label || row.id }));
      }
      paintBusy(r, Boolean(row.busy));
      paintError(r, row.error || null);
    }

    /** Remove a node after its leave motion (at once under reduce motion). */
    function leave(target, done) {
      target.classList.add("is-leaving");
      later(LEAVE_MS, function () {
        target.remove();
        if (done) { done(); }
      });
    }

    /** Draw groups and rows, keyed by id; see the note above groupedList. */
    function update(next) {
      const list = next || [];
      const seenGroups = {};
      const seenRows = {};
      const nextOrder = [];
      // Groups and their sections in one list, each parent before its sections; a section remembers its parent.
      const flat = [];
      list.forEach(function (group) {
        flat.push({ group: group, parent: null });
        (group.sections || []).forEach(function (section) { flat.push({ group: section, parent: group.id }); });
      });
      flat.forEach(function (entry) {
        const group = entry.group;
        seenGroups[group.id] = true;
        const fresh = !groups[group.id];
        const g = groups[group.id] || (groups[group.id] = makeGroup(group));
        // Only a new group takes its starting state: its default, then what the user chose before. With
        // closed (plan 5.3) every group starts closed and a warning sits on its summary row instead.
        if (fresh) {
          if (group.collapsed || s.closed) { collapsed.add(group.id); }
          const chosen = s.foldId ? foldChoice(s.foldId + ":" + group.id) : undefined;
          if (chosen === true) { collapsed.delete(group.id); }
          if (chosen === false) { collapsed.add(group.id); }
        }
        g.parent = entry.parent === null ? null : groups[entry.parent];
        g.children = [];
        if (g.parent) { g.parent.children.push(g); }
        g.lazy = Boolean(group.lazy);
        // The run slot is made by the tab and kept, so a run bar inside it survives redraws.
        if (group.slot && group.slot.parentNode !== g.slot) { g.slot.replaceChildren(group.slot); }
        drawMore(g, group);
        g.title.textContent = group.title;
        g.counter.set(group.count === undefined ? (group.rows || []).length : group.count);
        // The count's unit ("120 texts") as its tooltip: a bare number does not say what it counts.
        // Same pill as a fold header: a group with no unit of its own still reads "N items", not a bare number.
        const shownCount = group.count === undefined ? (group.rows || []).length : group.count;
        if (shownCount !== null) { pill(g.counter.node, shownCount, group.countLabel); }
        g.detail.textContent = group.detail || "";
        g.detail.hidden = !group.detail;
        drawFix(g, group);
        g.note.replaceChildren();
        append(g.note, group.note || null);
        g.note.hidden = !group.note || collapsed.has(group.id);
        // The anchor a "[words](here:group-ID)" link scrolls to (showAnchor).
        if (g.node.setAttribute) { g.node.setAttribute("data-anchor", "group-" + group.id); }
        g.node.className = names("kit-group", group.tone && "tone-" + group.tone, collapsed.has(group.id) && "is-collapsed");
        statusFrame(g.node, group.tone);
        g.status.update({ level: group.tone });
        if (g.box) {
          g.box.setAttribute("aria-label", t("kit.list.select_group", { group: group.title }));
        }
        g.rowIds = [];
        // The first row of this group that turned red in this update, by its place in the group.
        let failedAt = -1;
        const entering = new Set();
        (group.rows || []).forEach(function (row, index) {
          seenRows[row.id] = true;
          nextOrder.push(row.id);
          g.rowIds.push(row.id);
          const before = seen[row.id];
          // Only a new refusal counts, so a group the user closes afterwards stays closed over redraws.
          // Fix (review): "new" meant new words only, so a second refusal with the same reason stayed
          // inside the closed group when no cleared state came between. A row that was busy and now
          // is not has had another answer.
          if (row.error && (!before || row.error !== before.error || (before.busy && !row.busy)) && failedAt < 0) {
            failedAt = index;
          }
          seen[row.id] = { error: row.error || null, busy: Boolean(row.busy) };
          // A row new to the list (not on the first draw of its group) fades in when it reaches a page.
          if (!data[row.id] && !fresh) { entering.add(row.id); }
          data[row.id] = row;
          groupOf[row.id] = group.id;
        });
        // The group around a section holds all of its rows: its checkbox ticks them all.
        if (g.parent) { g.parent.rowIds = g.parent.rowIds.concat(g.rowIds); }
        // Fix: a refused write inside a closed group was invisible. The group opens (not remembered
        // as the user's choice), and its class drops the closed look set above. On a paged group the
        // page moves to the refused row too, or the refusal would sit on a page nobody sees.
        if (failedAt >= 0) {
          for (let at = g; at; at = at.parent) {
            at.node.classList.remove("is-collapsed");
            collapsed.delete(at.id);
          }
          pageTo(g, failedAt);
        }
        g.entering = entering;
      });
      // Rows that left go before any page is drawn: a page drawn first would take such a row off the
      // screen as "on another page", and it would vanish without its leave motion.
      let dropped = false;
      Object.keys(data).forEach(function (id) {
        if (!seenRows[id]) {
          delete data[id];
          delete seen[id];
          delete groupOf[id];
          openRows.delete(id);
          // A row that left is no longer selected: a later bulk action must not touch it.
          if (picked.delete(id)) { dropped = true; }
          const gone = rows[id];
          if (gone) {
            delete rows[id];
            // Only a row on screen slides out; one on another page just goes.
            if (gone.node.parentNode) { leave(gone.node); }
          }
        }
      });
      order = nextOrder;
      // Every row's group is known now, so a row that moved between groups is placed by its new group.
      // Every group's open state is set before any rows are drawn, since a lazy section asks its parent's.
      flat.forEach(function (entry) { setOpen(groups[entry.group.id], !collapsed.has(entry.group.id)); });
      flat.forEach(function (entry) {
        const g = groups[entry.group.id];
        drawPage(g, g.entering);
        g.entering = null;
        (g.parent ? g.parent.sections : node).appendChild(g.node);
        syncGroupBox(g);
      });
      Object.keys(groups).forEach(function (id) {
        if (!seenGroups[id]) {
          const gone = groups[id];
          delete groups[id];
          leave(gone.node);
        }
      });
      const anyRow = flat.some(function (entry) { return (entry.group.rows || []).length > 0; });
      if (!anyRow && s.empty) {
        emptyNode = emptyNode || s.empty;
        node.appendChild(emptyNode);
      } else if (emptyNode) {
        emptyNode.remove();
      }
      if (dropped) { notify(); }
    }

    /** The Show More button under a group's rows; made again only when its words change, so it keeps its focus. */
    function drawMore(g, group) {
      const more = group.more || null;
      // The click always runs the newest spec's action.
      g.more = more;
      const key = more ? more.label : "";
      if (key === g.moreKey) { return; }
      g.moreKey = key;
      g.foot.replaceChildren();
      if (more) {
        g.foot.appendChild(button({ label: more.label, kind: "secondary", busyOnClick: false, onClick: function () { g.more.onClick(); } }));
      }
    }

    /**
     * The summary row's one fix button (plan 5.3), or the tab's own action node. The button is made again
     * only when its label or look changes, so a redraw keeps its busy look and focus; its click always
     * runs the latest spec's onClick.
     */
    function drawFix(g, group) {
      g.action.replaceChildren();
      const fix = group.fix;
      if (fix && fix.label) {
        // Owner ruling (style guide 5.2): the safe button that clears a warning is the blue action kind.
        const kind = fix.kind || "action";
        const key = kind + "\u0000" + fix.label + "\u0000" + (fix.title || "");
        if (key !== g.fixKey) {
          g.fixKey = key;
          g.fixNode = button({ label: fix.label, kind: kind, title: fix.title || null, busyOnClick: fix.busyOnClick,
            onClick: function (event) { if (g.fix && typeof g.fix.onClick === "function") { g.fix.onClick(event); } } });
        }
        g.fix = fix;
        g.action.appendChild(g.fixNode);
        return;
      }
      g.fix = null;
      g.fixKey = null;
      g.fixNode = null;
      append(g.action, group.action || null);
    }

    /** Show or end a built row's spinner (a fix in progress). */
    function paintBusy(r, on) {
      r.node.classList.toggle("is-busy", on);
      r.node.setAttribute("aria-busy", String(on));
    }

    /** Turn a built row red with a reason (a write refused), or clear it with null. */
    function paintError(r, text) {
      r.node.classList.toggle("is-error", Boolean(text));
      r.status.replaceChildren();
      if (text) {
        append(r.status, [icon("error", { tone: "bad" }), el("span", { text: text })]);
      }
      r.status.hidden = !text;
    }

    /**
     * Keep a row state set from outside an update in the row's data (a copy; the tab's object is not
     * changed), so a row on another page shows it when it is drawn, and a page change does not lose it.
     */
    function keep(id, field, value) {
      const patch = {};
      patch[field] = value;
      data[id] = Object.assign({}, data[id], patch);
    }

    /** Show or end a row's spinner (a fix in progress). */
    function setRowBusy(id, on) {
      if (!data[id]) { return; }
      keep(id, "busy", Boolean(on));
      if (rows[id]) { paintBusy(rows[id], Boolean(on)); }
    }

    /** Turn a row red with a reason (a write refused), or clear it with null. */
    function setRowError(id, text) {
      if (!data[id]) { return; }
      keep(id, "error", text || null);
      const r = rows[id];
      if (r) { paintError(r, text || null); }
      // A refusal for a row that is not on screen (another page, a closed group) would be unseen: show it.
      if (text && (!r || !r.node.parentNode)) { reveal(id); }
    }

    /** Replace the selection with ids (only ids of rows in the list are kept, on any page). */
    function select(ids) {
      picked.clear();
      (ids || []).forEach(function (id) { if (data[id]) { picked.add(id); } });
      Object.keys(rows).forEach(function (id) {
        if (rows[id].box) { rows[id].box.checked = picked.has(id); }
        rows[id].node.classList.toggle("is-selected", picked.has(id));
      });
      Object.keys(groups).forEach(function (id) { syncGroupBox(groups[id]); });
      notify();
    }

    /** Select every row of the list on every page ("Select All {n} in This View"), or clear with false. */
    function selectAll(on) {
      select(on === false ? [] : order);
    }

    /** Open the group that holds a row at the page that holds it, so a row asked for by name is seen. */
    function reveal(rowId) {
      const g = groups[groupOf[rowId]];
      if (!g) { return; }
      setOpen(g, true);
      pageTo(g, g.rowIds.indexOf(rowId));
      drawPage(g);
    }

    /**
     * Open a compact row's full card from the tab (a form started from the row's one-line button lives in its card).
     * Fix: the tab searched the page for the row's toggle and clicked it, a stand-in that depended on the list's
     * markup and missed a row not built yet (another page). This only ever opens, and never moves the list (the
     * click came from where the reader is looking): the row is marked open, a built row is refilled at once, a row
     * not built yet opens when it reaches a page, and onRowToggle hears of it as of the reader's own click. A row
     * not in the list, a full (not compact) row, or one already open is left as it is.
     */
    function openRow(rowId) {
      const row = data[rowId];
      if (!row || !row.compact || openRows.has(rowId)) { return; }
      openRows.add(rowId);
      const r = rows[rowId];
      // Only a built row of the same (compact) shell is refilled; drawPage builds the others open.
      if (r && r.compact) { fillRow(r, row); }
      if (typeof s.onRowToggle === "function") { s.onRowToggle(rowId, true); }
    }

    update(s.groups);
    return {
      node: node, update: update, selected: selected, select: select, selectAll: selectAll, reveal: reveal, openRow: openRow,
      clear: function () { select([]); }, setRowBusy: setRowBusy, setRowError: setRowError,
      // The number of rows in the list on every page: the {n} of a tab's "Select All {n} in This View".
      total: function () { return order.length; }
    };
  }

  // ---------------------------------------------------------------- status (green, yellow, red)

  /*
   * One status look for the whole product (owner ruling, style guide 5.4): a color, a colored border,
   * an icon AND a word, so color is never the only signal. Levels: "ok" (green), "attention" (yellow),
   * "problem" (red), "checking" (neutral, with a spinner) and "neutral" (a plain fact, an outline circle). The same map, for the sidebar and the
   * status bar, is extension/src/screens/status.ts.
   */
  const STATUS_ICONS = { ok: "pass", attention: "warning", problem: "error", checking: "loading", neutral: "circle-outline" };
  // Kit tones (chips, groups, headlines) to levels; "missing" is something to do, so attention.
  const TONE_LEVELS = { ok: "ok", warn: "attention", bad: "problem", missing: "attention",
    attention: "attention", problem: "problem", checking: "checking", neutral: "neutral" };

  /** The level of a tone or level name; null for none (a plain, informational thing). */
  function level(tone) {
    return TONE_LEVELS[tone] || null;
  }

  /** Give a card, row or chip its status border; a null level takes it away. Returns node. */
  function statusFrame(node, value) {
    const next = level(value);
    Object.keys(STATUS_ICONS).forEach(function (name) { node.classList.remove("level-" + name); });
    node.classList.toggle("kit-framed", Boolean(next));
    if (next) { node.classList.add("level-" + next); }
    return node;
  }

  /**
   * The status badge: icon plus word inside a colored border. spec: {level, word (the default says the
   * level), compact (the word is read out and shown as a tooltip only, for tight places)}.
   * Returns {node, update(spec)}.
   */
  function status(spec) {
    const node = el("span", { class: "kit-status" });
    /** Redraw for a new level or word; no level hides the badge. */
    function update(next) {
      const s = next || {};
      const value = level(s.level);
      node.hidden = !value;
      node.replaceChildren();
      if (!value) { return; }
      const word = s.word || t("kit.status." + value);
      Object.keys(STATUS_ICONS).forEach(function (name) { node.classList.remove("level-" + name); });
      node.classList.add("level-" + value);
      node.classList.toggle("is-compact", Boolean(s.compact));
      // A badge with its own word ("Not installed", "Unknown") says more than the level. When an outer
      // box already marks the same status (settleMarkers), such a badge keeps its word as plain text;
      // a badge with only the default level word repeats the box and is hidden instead.
      node.classList.toggle("is-custom", Boolean(s.word));
      node.setAttribute("title", word);
      node.appendChild(value === "checking" ? spinner() : icon(STATUS_ICONS[value]));
      node.appendChild(el("span", { class: s.compact ? "sr-only" : "kit-status-word", text: word }));
    }
    update(spec);
    return { node: node, update: update };
  }

  /**
   * The one save note for every setting row (owner ruling: a save is small, borderless text beside the
   * control). o is {phase: "saving"|"saved"|"refused", level ("ok"|"attention"|"problem"|"neutral"), line, logRef}; spec is {saving (word),
   * openLog (label), onOpenLog(ref), dismiss: {label, onClick}}. Signal = ONE icon in the level's
   * tone plus the line: no border, no badge, no box (it sat inside the row, which sat in a card). A
   * green note fades by itself (css .kit-note-ok) so a finished save leaves nothing behind; a refusal
   * stays until the next state because it says what to do. Returns null for no outcome.
   */
  // How long a plain success note stays (matches the 4 s fade in css/screens.css).
  const NOTE_FADE_MS = 4000;

  function saveNote(o, spec) {
    const s = spec || {};
    if (!o) { return null; }
    if (o.phase === "saving") {
      return el("span", { class: "kit-note", role: "status" }, [spinner(), el("span", { text: s.saving || "" })]);
    }
    const bad = o.level === "problem";
    // Fix (UI guide 7.11): every level that was not "ok" or "problem" drew the yellow warning icon, so a
    // "neutral" line (a plain fact no control clears, such as a read-only setting) looked like a warning
    // with no fix. A neutral note now gets the untoned info icon, which never counts as a warning marker.
    const neutral = o.level === "neutral";
    const tone = o.level === "ok" ? "ok" : (bad ? "bad" : (neutral ? "neutral" : "warn"));
    // Literal icon names (the marker guard test reads them); green gets the check-circle of the product.
    const mark = bad ? icon("error", { tone: "bad" }) : (o.level === "ok" ? icon("pass", { tone: "ok" })
      : (neutral ? icon("info") : icon("warning", { tone: "warn" })));
    const note = el("span", { class: names("kit-note", "kit-note-" + tone), role: bad ? "alert" : "status" }, [
      mark, el("span", { class: "kit-note-text", text: o.line || "" }),
      o.logRef && s.onOpenLog ? button({ copyPath: true, label: s.openLog || "", kind: "secondary", icon: "go-to-file", busyOnClick: false,
        onClick: function () { s.onOpenLog(o.logRef); } }) : null,
      s.dismiss ? iconButton("close", s.dismiss.label, s.dismiss.onClick) : null]);
    // The css fade does not run under reduced motion, so a green note also removes itself after the
    // fade time; without this it would stay for good for people who turned motion off.
    if (o.level === "ok" && typeof setTimeout === "function") {
      const timer = setTimeout(guard("save note fade", function () { if (note.remove) { note.remove(); } }), NOTE_FADE_MS);
      if (timer && typeof timer.unref === "function") { timer.unref(); }
    }
    return note;
  }

  // ---------------------------------------------------------------- clickable files, folders and logs

  /*
   * Style guide 7.15: every file, folder and log a screen mentions is a link. The extension finds the
   * paths in what it sends (src/pathLinks.ts) and gives a token for each; linkPaths turns that text into a
   * link wherever a tab drew it, so no card builds its own link and none can forget to.
   */
  // Path text as shown to the token that opens it; tokens stay valid while the extension runs.
  const pathTokens = new Map();
  // The host's open-a-path function, kept from the last linkPaths call (null before the first).
  let pathOpener = null;
  // Inside these a link would fight the control's own click, or cannot be drawn at all.
  const NO_LINK_TAGS = ["a", "button", "option", "select", "textarea", "input", "svg", "script", "style"];

  /** Remember the {path text: token} pairs that came with a message. */
  function setLinks(links) {
    Object.keys(links || {}).forEach(function (text) { pathTokens.set(text, links[text]); });
  }

  /** True when the match at `at` is a whole path, not a piece of a longer name ("app.arb" in "app.arbx"). */
  function wholePath(text, at, length) {
    const before = at > 0 ? text.charAt(at - 1) : "";
    const after = text.slice(at + length, at + length + 2);
    return !/[\w\\/@-]/.test(before) && !/^(?:[\w\\/@-]|\.\w)/.test(after);
  }

  /** The first (and, there, longest) known path in text at or after `from`; null when there is none. */
  function nextPath(text, from) {
    let best = null;
    pathTokens.forEach(function (token, path) {
      let at = text.indexOf(path, from);
      while (at >= 0 && !wholePath(text, at, path.length)) { at = text.indexOf(path, at + 1); }
      if (at >= 0 && (!best || at < best.at || (at === best.at && path.length > best.path.length))) {
        best = { at: at, path: path, token: token };
      }
    });
    return best;
  }

  /** A text node's words as text and links; null when it names no known path. */
  function linkedPieces(doc, text, open) {
    const pieces = [];
    let from = 0;
    for (let hit = nextPath(text, from); hit; hit = nextPath(text, from)) {
      if (hit.at > from) { pieces.push(doc.createTextNode(text.slice(from, hit.at))); }
      pieces.push(pathLink(hit.path, hit.token, open));
      from = hit.at + hit.path.length;
    }
    if (!pieces.length) { return null; }
    if (from < text.length) { pieces.push(doc.createTextNode(text.slice(from))); }
    return pieces;
  }

  /** One clickable path. It stops the click, so a link in a row or a section header does not also act on it. */
  function pathLink(path, token, open) {
    const node = el("a", { class: "kit-pathlink", href: "#", title: t("kit.path.open"), text: path });
    listen(node, "click", "kit pathLink: node click", function (event) {
      if (event && event.preventDefault) { event.preventDefault(); }
      if (event && event.stopPropagation) { event.stopPropagation(); }
      open(token, node);
    });
    return node;
  }

  /** The token that opens `path`, for a control that cannot hold a link (a list choice); null when unknown. */
  function pathToken(path) {
    return pathTokens.get(path) || null;
  }

  /*
   * Owner rule: a message that points the user elsewhere carries a real link to that place, never a hint such as
   * "the Translate tab shows why". A string names the place with link markup that survives translation: the words
   * are the string's own ("[the Problems tab](tab:problems)", "[the log](log:last)"), the target is a fixed id.
   * linkPaths draws the markup wherever a screen put it, as it does for paths, so no card builds its own link.
   */
  /*
   * Forms: "[words](tab:id)" opens that screen; "[words](tab:id?project=ENC)" opens it for that project (ENC is the
   * project's name or folder from kit.enc); "[words](log:last)" opens the last run log; "[words](ref:TOKEN)" opens the
   * exact file the host issued TOKEN for (a failing job's own log); "[words](here:ID)" scrolls to and highlights the
   * part of this screen marked data-anchor="ID"; "[words](https://...)" is a plain web link.
   */
  const TARGET_MARK = /\[([^\]\n]+)\]\((?:(tab|log|ref|here):([\w.:-]*)(?:\?project=([\w%.~-]*))?(?:#([\w-]*))?|(https?:\/\/[^)\s]+))\)/;
  // The host's open-a-target function (host.js), set once; null before that and in tests.
  let targetOpener = null;

  /** Remember how the host opens a screen or the last log; fn(kind, id, node, project). */
  function setTargetOpener(fn) {
    targetOpener = typeof fn === "function" ? fn : null;
  }

  /** Any text as one safe anchor word for "[words](here:ID)": letters, digits, "_", "." and "-" only. */
  function aid(text) {
    return String(text === undefined || text === null ? "" : text).replace(/[^\w.-]/g, "_");
  }

  /** Mark a node as the target of "[words](here:id)" and return it. */
  function anchor(node, id) {
    if (node && node.setAttribute) { node.setAttribute("data-anchor", id); }
    return node;
  }

  /** A project's name or folder as one safe word of link markup: no ")" or space can end the markup early. */
  function enc(project) {
    // encodeURIComponent leaves ! ' ( ) * alone; ")" would end the markup, so all five are escaped too.
    return encodeURIComponent(String(project === undefined || project === null ? "" : project))
      .replace(/[!'()*]/g, function (c) { return "%" + c.charCodeAt(0).toString(16).toUpperCase(); });
  }

  /** The words of a string with its link markup reduced to the link words, for a place that cannot hold a link. */
  function plain(text) {
    return String(text === undefined || text === null ? "" : text).replace(new RegExp(TARGET_MARK.source, "g"), "$1");
  }

  /**
   * Scroll to the part of this screen marked data-anchor="id" and flash it, so a sentence that says "the Ollama step
   * above" brings the person to that step. Returns false when nothing carries the anchor (the part is not drawn now).
   */
  function showAnchor(id, from) {
    const doc = root.document;
    const clean = String(id).replace(/"/g, "");
    // "fold:ID" names a kit.fold section (its data-fold id); any other id is a data-anchor.
    const selector = clean.indexOf("fold:") === 0 ? '[data-fold="' + clean.slice(5) + '"]' : '[data-anchor="' + clean + '"]';
    let target = null;
    if (clean === "next" || clean === "prev") {
      // "above" and "below" for a part with no name of its own: the nearest visible sibling before or after the block
      // the link sits in, climbing outward until one exists.
      for (let block = from && from.parentNode; block && !target; block = block.parentNode) {
        for (let sib = clean === "next" ? block.nextElementSibling : block.previousElementSibling; sib && !target;
          sib = clean === "next" ? sib.nextElementSibling : sib.previousElementSibling) {
          if (!sib.hidden) { target = sib; }
        }
      }
    } else if (doc && doc.querySelector) {
      target = doc.querySelector(selector);
    }
    if (!target) { return false; }
    // A closed section holding the part is opened first (engines.js sections expose engineReveal); a collapsed
    // list group is opened by its own toggle, so the rows the sentence points to are visible when the view lands.
    for (let up = target; up; up = up.parentNode) {
      if (typeof up.engineReveal === "function") { up.engineReveal(); }
      // A closed fold (a details element) around the part is opened so the part is visible when the view lands.
      if (up.tagName && String(up.tagName).toLowerCase() === "details" && !up.open) { up.open = true; }
    }
    const toggle = target.querySelector && target.classList && target.classList.contains("is-collapsed")
      ? target.querySelector(".kit-group-toggle") : null;
    if (toggle && typeof toggle.click === "function") { toggle.click(); }
    if (typeof target.scrollIntoView === "function") { target.scrollIntoView({ block: "center", behavior: "smooth" }); }
    // Focus so a keyboard user lands there too; -1 keeps it out of the tab order.
    if (target.setAttribute) { target.setAttribute("tabindex", "-1"); }
    if (typeof target.focus === "function") { target.focus({ preventScroll: true }); }
    if (target.classList) {
      target.classList.add("kit-anchor-flash");
      // Removed after the animation so a second click flashes it again.
      root.setTimeout(function () { target.classList.remove("kit-anchor-flash"); }, 2000);
    }
    return true;
  }

  /** One clickable link: a screen, the log, a file, a part of this screen, or a web page. */
  function targetLink(words, kind, id, project, section, url) {
    // A web link is an ordinary anchor: a webview opens https links itself (same as the engines page links).
    if (url) { return el("a", { class: "kit-pathlink", href: url, title: url, text: words }); }
    const node = el("a", { class: "kit-pathlink", href: "#", title: t("kit.path.open"), text: words });
    listen(node, "click", "kit targetLink: node click", function (event) {
      if (event && event.preventDefault) { event.preventDefault(); }
      // It stops the click so a link inside a row does not also act on the row.
      if (event && event.stopPropagation) { event.stopPropagation(); }
      // A part of this screen needs no host.
      if (kind === "here") { showAnchor(id, node); return; }
      // "log:here": the exact log of the failure card the link sits in (its own Open Log); else the newest log.
      if (kind === "log" && id === "here") {
        for (let up = node; up; up = up.parentNode) {
          if (typeof up._openLog === "function") { up._openLog(); return; }
        }
        id = "last";
      }
      let name = "";
      try { name = project ? decodeURIComponent(project) : ""; } catch (err) { name = ""; }
      if (targetOpener) { targetOpener(kind, id, node, name, section || ""); }
    });
    return node;
  }

  /** A text node's words as text, screen links and path links; null when it holds neither. */
  function textPieces(doc, text, open) {
    // A cheap guard: most text has no markup, and this runs over every text node after every redraw.
    if (text.indexOf("](") < 0) { return linkedPieces(doc, text, open); }
    const pieces = [];
    let rest = text;
    // Words between links may still name a path, so each stretch goes through the path linker.
    const addPlain = function (stretch) {
      if (!stretch) { return; }
      const sub = linkedPieces(doc, stretch, open);
      if (sub) { Array.prototype.push.apply(pieces, sub); } else { pieces.push(doc.createTextNode(stretch)); }
    };
    for (let hit = TARGET_MARK.exec(rest); hit; hit = TARGET_MARK.exec(rest)) {
      addPlain(rest.slice(0, hit.index));
      pieces.push(targetLink(hit[1], hit[2], hit[3], hit[4], hit[5], hit[6]));
      rest = rest.slice(hit.index + hit[0].length);
    }
    // No markup after all (a "](" in ordinary words): the path linker alone decides.
    if (!pieces.length) { return linkedPieces(doc, text, open); }
    addPlain(rest);
    return pieces;
  }

  /** Turn every known path under `scope` into a link; open(token, node) asks the extension to open it. */
  function linkPaths(scope, open) {
    // Remembered so a failure drawn later (showError) can link its paths with the host's own opener.
    if (typeof open === "function") { pathOpener = open; } else { open = pathOpener; }
    // Fix: an empty path table used to stop here, so link markup in a message ("[words](tab:id)") was never drawn
    // as a link on a screen with no file or folder to name. Markup needs no token, so only a missing scope stops.
    if (!scope) { return; }
    const nodes = Array.prototype.slice.call(scope.childNodes || scope.children || []);
    if (NO_LINK_TAGS.indexOf(String(scope.tagName || "").toLowerCase()) >= 0) { return; }
    let changed = false;
    const next = [];
    nodes.forEach(function (child) {
      const pieces = child.nodeType === 3 ? textPieces(scope.ownerDocument, child.textContent || "", open) : null;
      if (pieces) {
        changed = true;
        Array.prototype.push.apply(next, pieces);
      } else {
        next.push(child);
        if (child.nodeType === 1) { linkPaths(child, open); }
      }
    });
    // Rewritten only when something became a link, so an untouched card keeps its focus.
    if (changed) { scope.replaceChildren.apply(scope, next); }
  }

  // ---------------------------------------------------------------- one marker per status

  /*
   * Owner ruling: in any visual hierarchy a warning or error is marked ONCE (border plus icon or
   * badge), by the outermost element that carries that status. Before this, a yellow card held a row
   * with its own "Needs attention" badge, which held a yellow confirmation bar with its own warning
   * icon: three markers for one fact. settleMarkers() runs over a whole tab after every redraw
   * (host.js), so every screen, new ones included, follows the rule without each tab repeating it.
   *
   * Only warnings count ("attention" 1, "problem" 2). Green "ok" and neutral "checking" are not
   * warnings and are never quieted; a nested marker of HIGHER severity (an error inside a yellow box)
   * still marks itself, because the outer box does not say it.
   */
  const WARN_SEVERITY = { attention: 1, problem: 2 };
  // Icon tones that are warning marks (kit.icon(name, {tone})); "missing" is something to do, so yellow.
  const ICON_SEVERITY = { "tone-warn": 1, "tone-missing": 1, "tone-bad": 2 };

  /**
   * The level a group's one marker takes from its rows' levels: "problem" over "attention", null when
   * no row warns (green and checking rows never frame their group).
   */
  function worstWarning(levels) {
    if (levels.indexOf("problem") >= 0) { return "problem"; }
    return levels.indexOf("attention") >= 0 ? "attention" : null;
  }

  /** The warning severity a level-* class gives node (0 for none, ok or checking). */
  function levelSeverity(node) {
    if (node.classList.contains("level-problem")) { return WARN_SEVERITY.problem; }
    return node.classList.contains("level-attention") ? WARN_SEVERITY.attention : 0;
  }

  // Only these shapes are status marks; a red "worse" arrow or a toned chip icon is data, not a marker.
  // circle-outline is here because a "missing" headline draws it (toneIcon); untoned it never counts.
  const MARK_ICONS = ["codicon-warning", "codicon-error", "codicon-circle-slash", "codicon-circle-outline"];

  /** The severity of a colored warning icon (a warning, error or blocked codicon with a tone); 0 otherwise. */
  function iconSeverity(node) {
    if (!node.classList.contains("codicon")) { return 0; }
    if (!MARK_ICONS.some(function (name) { return node.classList.contains(name); })) { return 0; }
    return Object.keys(ICON_SEVERITY).reduce(function (found, tone) {
      return found || (node.classList.contains(tone) ? ICON_SEVERITY[tone] : 0);
    }, 0);
  }

  /**
   * Keep or quiet one badge or icon. The box that marks a status keeps the FIRST badge and the FIRST
   * icon of its own severity in its own content (its header); any other mark of the same or a lower
   * severity under a marked box repeats it and is quieted. A mark not under any marked box stays.
   */
  function settleMark(node, severity, ctx, slot) {
    let keep;
    if (ctx.owner && !ctx.owner[slot] && severity === ctx.owner.severity) {
      // The marking box's own badge or icon: the one marker it is allowed.
      ctx.owner[slot] = true;
      keep = true;
    } else {
      keep = severity > ctx.max;
    }
    node.classList.toggle("kit-quiet", !keep);
    // A quieted badge of a LOWER level than the box around it (a yellow row in a red box) keeps its
    // word as plain muted text: with every repeat unseen, yellow and red rows looked the same.
    if (slot === "badge") { node.classList.toggle("is-lower", !keep && severity < ctx.max); }
  }

  /**
   * True when a box's own content (not a nested box, a control or a hidden part) holds a badge of its
   * severity. That badge, icon plus word, is then the box's one marker, so a separate large icon
   * beside it (headline, failure, unavailable card) is a second one and is quieted.
   */
  function hasOwnBadge(node, severity) {
    return Array.prototype.some.call(node.children || [], function (child) {
      if (!child || child.nodeType !== 1 || !child.classList || child.hidden) { return false; }
      if (String(child.tagName).toLowerCase() === "button" || child.classList.contains("kit-framed")) { return false; }
      return child.classList.contains("kit-status") ? levelSeverity(child) === severity : hasOwnBadge(child, severity);
    });
  }

  /**
   * Walk node's element children with ctx {max: highest warning severity already marked by an
   * ancestor, owner: the nearest marking box and which of its own marks are used}. Only
   * classList.toggle(name, force) is used: it writes nothing when the class is already right, so the
   * MutationObserver in host.js settles after one extra pass instead of looping.
   */
  function walkMarkers(node, ctx) {
    const children = node.children || [];
    for (let i = 0; i < children.length; i += 1) {
      const child = children[i];
      // The fake DOM of the unit tests keeps text nodes in children; browsers do not.
      if (!child || child.nodeType !== 1 || !child.classList) { continue; }
      // A control (a filter chip, a button) colors itself by what it filters or does; that is not a
      // second marker of the box around it, so controls are left as they are.
      if (String(child.tagName).toLowerCase() === "button") { continue; }
      // Nothing under a hidden element is on screen, so it marks nothing: without this, a badge in a
      // hidden holder took the box's one badge or icon slot and the visible one was quieted. Showing
      // it again settles it (host.js watches "hidden"), and long collapsed groups are not walked.
      if (child.hidden) { continue; }
      // A refused write is its own failure, not a repeat of the group's status: its line keeps the
      // red icon even inside a red group (some tabs draw the row without a tint, so the icon is the cue).
      if (child.classList.contains("kit-row-status")) { continue; }
      if (child.classList.contains("kit-status")) {
        const severity = levelSeverity(child);
        if (severity) {
          settleMark(child, severity, ctx, "badge");
        } else {
          // Green and checking badges are never quiet, whatever they were before.
          child.classList.toggle("kit-quiet", false);
          child.classList.toggle("is-lower", false);
        }
        continue;
      }
      const iconLevel = iconSeverity(child);
      if (iconLevel) {
        settleMark(child, iconLevel, ctx, "icon");
        continue;
      }
      let next = ctx;
      const frameLevel = child.classList.contains("kit-framed") ? levelSeverity(child) : 0;
      if (frameLevel) {
        // A box (card, row, confirmation bar) whose status an ancestor already marks is drawn plain.
        const covered = frameLevel <= ctx.max;
        child.classList.toggle("kit-quiet", covered);
        // A plain box owns no marks, and the outer box's own marks live in its own content only: a
        // confirmation bar's warning icon inside a yellow card must not stand in as the card's icon.
        next = covered ? { max: ctx.max, owner: null }
          // With a badge of its own the box's icon slot counts as taken: border plus badge only.
          : { max: frameLevel, owner: { severity: frameLevel, badge: false, icon: hasOwnBadge(child, frameLevel) } };
      } else {
        // A box that stopped being a warning (statusFrame(node, null) or "ok") loses an old quiet look.
        child.classList.toggle("kit-quiet", false);
      }
      walkMarkers(child, next);
    }
  }

  // ---------------------------------------------------------------- the one "More" section of a tab

  /*
   * Owner ruling (screen density): a tab shows its headline, its few core actions and at most two closed sections;
   * everything else sits in this one section at the bottom. Each part keeps its own section and id inside it, so a
   * link to a part still finds it and nothing a person could do before is gone.
   */

  /** True when the part has something to show (hidden slots and slots not drawn yet do not count). */
  function morePartShown(node) {
    return Boolean(node) && !node.hidden && node.textContent.trim() !== "";
  }

  /**
   * The sections inside one part as [{name, node}]: its data-more name, else its outermost section titles, else its
   * heading. The name is what the screen's menu and the More header call the section.
   */
  function morePartSections(node) {
    if (node.hidden) { return []; }
    if (node.dataset && node.dataset.more) { return [{ name: node.dataset.more, node: node }]; }
    if (node.saropaSection) {
      const title = node.querySelectorAll(".kit-fold-title")[0];
      return title && title.textContent ? [{ name: title.textContent, node: node }] : [];
    }
    const inside = Array.prototype.slice.call(node.children || []).filter(function (c) { return c && c.nodeType === 1; });
    // A part with a heading of its own is named by it alone; the sections under that heading are its content.
    const heading = inside.filter(function (c) { return /^h[1-6]$/i.test(String(c.tagName)); })[0];
    return heading ? [{ name: heading.textContent, node: node }]
      : inside.reduce(function (all, c) { return all.concat(morePartSections(c)); }, []);
  }

  /** The names of the sections inside one part (morePartSections). */
  function morePartNames(node) {
    return morePartSections(node).map(function (part) { return part.name; });
  }

  /** The worst warning severity marked anywhere inside node (0 none, 1 attention, 2 problem), closed parts included. */
  function worstInside(node) {
    return sectionChildren(node).reduce(function (worst, c) { return Math.max(worst, worstInside(c)); },
      Math.max(levelSeverity(node), iconSeverity(node)));
  }

  /**
   * The "More" section: spec {id, children}. Owner ruling (2027-01-02): what is not critical sits behind a hamburger
   * menu. Closed, it is not on the page at all: the screen's menu (screenMenu) lists each section inside by name with its
   * warning mark, and choosing one opens it here. settleMore() keeps its header after every redraw.
   */
  function more(spec) {
    const made = fold({ id: spec.id, title: t("kit.more.title"), count: 0, class: "kit-more", children: spec.children });
    made.node.saropaMore = { id: spec.id, fold: made, shown: null, asked: null };
    return made;
  }

  /** Bring every "More" header under scope up to date; writes only what changed, so the host's observer settles. */
  function settleMore(scope) {
    if (!scope || !scope.querySelectorAll) { return; }
    Array.prototype.forEach.call(scope.querySelectorAll(".kit-more"), function (node) {
      const own = node.saropaMore;
      if (!own) { return; }
      const shown = Array.prototype.filter.call(own.fold.body.children, morePartShown);
      const list = shown.reduce(function (all, n) { return all.concat(morePartNames(n)); }, []);
      const worst = shown.reduce(function (w, n) { return Math.max(w, worstInside(n)); }, 0);
      const key = JSON.stringify([list, worst]);
      if (key !== own.shown && !own.ownHeader) {
        own.shown = key;
        own.fold.update({ count: list.length, countLabel: tp("kit.more.count", list.length),
          level: worst === 2 ? "problem" : worst === 1 ? "attention" : null, note: list.join(", ") });
      }
      // A question waits for its answer, so it opens the section; once per question, so closing it again holds.
      const ask = own.fold.body.querySelectorAll(".kit-confirm")[0];
      const text = ask && !ask.hidden ? ask.textContent : null;
      // A section inside that opened itself for a warning (no translation file yet) must be seen, until the person
      // has opened or closed More themselves.
      if (worst && foldChoice(own.id) === undefined && Array.prototype.some.call(own.fold.body.querySelectorAll(".kit-fold"), function (f) {
        return !f.hidden && f.hasAttribute("open") && worstInside(f) > 0; })) { own.fold.setOpen(true); }
      if (text !== own.asked) {
        own.asked = text;
        if (text) { own.fold.reveal(); }
      }
      // Closed, its sections are in the screen's menu only. The keyboard moves there with them, never to the page.
      const away = own.none || !shown.length || !own.fold.isOpen();
      if (away && !node.hidden && screenMenuButton && node.contains(root.document.activeElement)) { screenMenuButton.focus(); }
      if (node.hidden !== away) { node.hidden = away; }
    });
  }

  // The button of the screen's one menu, for the keyboard when a More section closes.
  let screenMenuButton = null;

  /** The codicon name on a button, or null. */
  function iconNameOf(node) {
    const mark = node.querySelectorAll(".codicon")[0];
    const found = mark && /(?:^|\s)codicon-(?!modifier)([a-z0-9-]+)/.exec(mark.getAttribute("class") || "");
    return found ? found[1] : null;
  }

  /**
   * The menu items of the buttons inside the given nodes. A tucked button stays in the page, not drawn, and keeps its
   * handler, label, disabled state and Copy Path twin; the menu reads them when it opens and presses the button itself.
   */
  function tuckedItems(nodes) {
    const items = [];
    /** Collect node's own button, or the ones under it; a hidden part offers nothing. */
    function walk(node) {
      if (!node || node.hidden || !node.tagName) { return; }
      if (String(node.tagName).toLowerCase() === "button") {
        const label = node.querySelectorAll(".btn-label")[0] || node.querySelectorAll(".kit-chip-label")[0];
        const twin = node.classList.contains("kit-copy-twin");
        items.push({ label: twin ? t("kit.copy_path") : (label && label.textContent) || node.getAttribute("aria-label") || node.textContent,
          // A chosen chip (a sort) is marked as the one in use.
          icon: node.getAttribute("aria-pressed") === "true" ? "check" : iconNameOf(node), title: node.getAttribute("title"), run: function () { node.click(); },
          disabled: Boolean(node.disabled) || node.getAttribute("aria-busy") === "true" });
        return;
      }
      Array.prototype.forEach.call(node.children || [], walk);
    }
    nodes.forEach(walk);
    return items;
  }

  /**
   * A list row's menu made of buttons: spec {label, buttons}. The buttons are not drawn; the "..." button lists them.
   * Null when there is none, so a row without extra actions has no empty menu.
   */
  function rowMenu(spec) {
    const list = [].concat.apply([], [spec.buttons]).filter(Boolean);
    if (!list.length) { return null; }
    const tucked = el("span", { class: "kit-tucked" }, list);
    const made = menu({ label: spec.label, collect: function () { return tuckedItems([tucked]); } });
    return el("span", { class: "kit-row-menu" }, [tucked, made.button]);
  }

  /** Mark a button (or its wrapper) as not critical: it is drawn only in the screen's menu. Returns node. */
  function tuck(node) {
    if (node) { node.classList.add("kit-overflow"); }
    return node;
  }

  /**
   * The screen's one hamburger menu, in the header beside Refresh: every button of the shown tab marked with tuck(), then
   * the sections of its More section. scopes() returns the nodes to read. sync() runs after every redraw: no items, no
   * button; and the worst warning in a section that is not on the page is marked on the button, so it is never hidden.
   */
  function screenMenu(scopes) {
    /** The More sections under the scopes that have something in them. */
    function parts() {
      return scopes().reduce(function (all, scope) {
        return Array.prototype.reduce.call(scope.querySelectorAll(".kit-more"), function (list, node) {
          const own = node.saropaMore;
          if (!own || own.none) { return list; }
          return Array.prototype.filter.call(own.fold.body.children, morePartShown).reduce(function (l, n) {
            return l.concat(morePartSections(n).map(function (part) { return { own: own, node: part.node, name: part.name, worst: worstInside(part.node) }; }));
          }, list);
        }, all);
      }, []);
    }
    /** Open the More section and the chosen part in it, and bring it into view with the keyboard on it. */
    function show(part) {
      part.own.fold.node.saropaSection.open();
      if (part.node.saropaSection) { part.node.saropaSection.open(); }
      const head = part.node.saropaSection ? part.node.saropaSection.head : part.own.fold.node.saropaSection.head;
      if (part.node.scrollIntoView) { part.node.scrollIntoView({ block: "start", behavior: reducedMotion() ? "auto" : "smooth" }); }
      if (head.focus) { head.focus({ preventScroll: true }); }
    }
    /** The tucked buttons under one scope; one without an icon gets the "go there" arrow, so the labels line up. */
    function buttonsOf(scope) {
      return tuckedItems(Array.prototype.filter.call(scope.querySelectorAll(".kit-overflow"), function (node) { return inView(node, scope); }))
        .map(function (item) { return Object.assign(item, { icon: item.icon || "arrow-right" }); });
    }
    /** Everything on offer now: the tab's buttons, its sections, then the header's own (scopes() names the header last). */
    function collect() {
      const all = scopes();
      const own = all.slice(0, -1).reduce(function (list, scope) { return list.concat(buttonsOf(scope)); }, []);
      return own.concat(parts().map(function (part) {
        return { label: part.name, icon: part.worst === 2 ? "error" : part.worst === 1 ? "warning" : "list-unordered", run: function () { show(part); } };
      })).concat(buttonsOf(all[all.length - 1]));
    }
    const made = menu({ label: t("kit.menu.screen"), icon: "menu", collect: collect });
    const mark = el("span", { class: "screen-menu-mark", hidden: true });
    made.button.classList.add("screen-menu");
    made.button.appendChild(mark);
    screenMenuButton = made.button;
    return { button: made.button, close: made.close, sync: function () {
      made.button.hidden = !collect().length;
      const worst = parts().reduce(function (w, part) { return part.own.fold.isOpen() ? w : Math.max(w, part.worst); }, 0);
      const label = worst ? t("kit.menu.screen_attention") : t("kit.menu.screen");
      // Written only on a change, so the page is not touched on every progress tick.
      if (made.button.getAttribute("aria-label") !== label || mark.hidden !== !worst) {
        made.button.setAttribute("aria-label", label);
        made.button.setAttribute("title", label);
        mark.hidden = !worst;
      }
    } };
  }

  /** True when neither node nor anything around it, up to scope, is hidden. */
  function inView(node, scope) {
    for (let at = node; at && at !== scope; at = at.parentNode) { if (at.hidden) { return false; } }
    return true;
  }

  /** Apply the one-marker rule to everything under scope (a tab's panel). Returns scope. */
  function settleMarkers(scope) {
    settleAbouts(scope);
    settleMore(scope);
    // The repeated "waits for the run" lines are folded to one per card in the same after-redraw pass.
    settleWhy(scope);
    if (scope && scope.children) {
      walkMarkers(scope, { max: 0, owner: null });
    }
    return scope;
  }

  // ---------------------------------------------------------------- closed sections with a warning

  /**
   * The element children of node that count as content: nothing hidden, no control (a filter chip
   * colors itself by what it filters). A closed group hides its rows with "hidden"; they still count.
   */
  function sectionChildren(node) {
    return Array.prototype.filter.call(node.children || [], function (child) {
      if (!child || child.nodeType !== 1 || !child.classList) { return false; }
      if (String(child.tagName).toLowerCase() === "button") { return false; }
      return !child.hidden || child.classList.contains("kit-rows");
    });
  }

  /** True when node or anything inside it is a warning or error mark (the one-marker rule's marks). */
  function holdsWarning(node) {
    return levelSeverity(node) > 0 || iconSeverity(node) > 0 || sectionChildren(node).some(holdsWarning);
  }

  /**
   * Every closed section (fold() or list group) under scope that holds a warning or error, in page
   * order, nested ones included. Each is {head, closed(), open()}.
   */
  function closedWarningSections(scope) {
    return closedSections(scope, true);
  }

  /**
   * Every closed section (fold() or list group) under scope, in page order, nested ones included: what the
   * header's Expand All button opens (plan 7: "Open Warnings" became "Expand All", since nothing opens by
   * itself on a warning any more and the button opens every closed part). warningsOnly keeps only those
   * holding a warning or error (closedWarningSections). Each is {head, closed(), open()}.
   */
  function closedSections(scope, warningsOnly) {
    const found = [];
    /** Collect from node's children, going into closed sections as well. */
    function walk(node) {
      sectionChildren(node).forEach(function (child) {
        const section = child.saropaSection;
        // A section counts when it is closed and, for the warnings-only list, holds a warning mark.
        if (section && section.closed() && (!warningsOnly || holdsWarning(child))) { found.push(section); }
        walk(child);
      });
    }
    if (scope) { walk(scope); }
    return found;
  }

  /**
   * Open the sections of `tab` that a "go to" link names ("tab:languages#files"): each fold whose id is
   * "tab.name", or that lists the name in data-section (one name for several folds). Opening is remembered, as a
   * click would be. False when none is drawn yet.
   */
  function openSection(scope, tab, name) {
    const found = [];
    /** Every section under node, closed ones included. */
    function walk(node) {
      // A closed More section is not on the page, but a link still reaches the sections in it.
      sectionChildren(node).concat(Array.prototype.filter.call(node.children || [], function (c) { return c && c.hidden && c.saropaMore; })).forEach(function (child) {
        const data = child.dataset || {};
        if (child.saropaSection && (data.fold === tab + "." + name || String(data.section || "").split(" ").indexOf(name) >= 0)) {
          found.push(child);
        }
        walk(child);
      });
    }
    if (scope) { walk(scope); }
    // The sections around it open too: a part inside "More" would otherwise open unseen.
    found.forEach(function (node) {
      for (let up = node; up && up !== scope; up = up.parentNode) {
        if (up.saropaSection && up.saropaSection.closed()) { up.saropaSection.open(); }
      }
    });
    if (found.length && typeof found[0].scrollIntoView === "function") { found[0].scrollIntoView({ block: "nearest" }); }
    return found.length > 0;
  }

  // ---------------------------------------------------------------- language flags

  let flagOverrides = {};

  /** The user's own language-to-country choices (setting saropaTranslate.flags; host.js passes them). */
  function setFlags(overrides) {
    flagOverrides = overrides && typeof overrides === "object" ? overrides : {};
  }

  /**
   * A language's flag, or a neutral badge with the language code when there is no flag. spec:
   * {label}: the accessible name; without it the flag is decoration beside the language's name.
   * {name}: the language name shown with the flag, where the tool sends one; a name that names a
   * variety ("Brazilian Portuguese" for pt) decides the country.
   */
  function flag(locale, spec) {
    const label = (spec || {}).label || null;
    const code = root.SaropaFlags ? root.SaropaFlags.country(locale, flagOverrides, (spec || {}).name) : null;
    const badge = function () {
      return el("span", { class: "kit-flag is-fallback", role: label ? "img" : null, "aria-label": label,
        "aria-hidden": label ? null : "true", text: String(locale || "?").split(/[-_]/)[0].toUpperCase() });
    };
    if (!code) { return badge(); }
    const base = root.document.documentElement.getAttribute("data-saropa-flags") || "flags/";
    const image = el("img", { class: "kit-flag", src: base + code + ".svg", alt: label || "" });
    // A missing file must not leave a broken-image mark.
    listen(image, "error", "kit flag: image error", function () {
      if (image.parentNode) {
        image.parentNode.insertBefore(badge(), image);
        image.remove();
      }
    });
    return image;
  }

  // ---------------------------------------------------------------- context menu

  let openedMenu = null;

  /** Close whatever menu is open (a tab being destroyed, a second menu opening). */
  function closeMenus() {
    if (openedMenu) { openedMenu.close(false); }
  }

  /**
   * The context menu of a row: opened by right-click, by its "..." button, or by Shift+F10 or the
   * Menu key. Arrows, Home and End move; Enter or Space choose; Escape closes and returns focus.
   * spec: {label (the button's name, "More actions for German"), items: [{id, label, icon, hidden,
   * disabled, copyPath}], onSelect(id, copy)}. Items that do not apply are passed hidden (or left out); with none the
   * button is hidden. Returns {button, attach(row), open(x, y), close(), update(items), destroy()}.
   */
  function menu(spec) {
    const s = spec || {};
    let items = [];
    let layer = null;
    let origin = null;
    const api = {};
    const button = iconButton(s.icon || "ellipsis", s.label || t("kit.menu.more"), function (event) {
      if (event && event.stopPropagation) { event.stopPropagation(); }
      if (layer) { close(true); } else { open(); }
    }, { class: s.icon ? null : "kit-menu-button" });
    button.setAttribute("aria-haspopup", "menu");
    button.setAttribute("aria-expanded", "false");

    /** The items that apply now. */
    function shownItems() {
      // A menu made of the page's own buttons (rowMenu, screenMenu) reads them when it opens, so it is never stale.
      if (s.collect) { items = s.collect().map(function (item, i) { return Object.assign({ id: String(i) }, item); }); }
      return items.filter(function (item) { return !item.hidden; });
    }

    /** Close the menu; focusBack returns the keyboard to where it was. */
    function close(focusBack) {
      if (!layer) { return; }
      layer.remove();
      layer = null;
      openedMenu = null;
      button.setAttribute("aria-expanded", "false");
      if (focusBack !== false && origin && origin.focus) { origin.focus(); }
    }

    /** Show the menu at (x, y), or beside its button when no point is given. */
    function open(x, y) {
      closeMenus();
      // An item that opens a file or folder (copyPath: true) carries its Copy Path twin right under it, as kit.button
      // does, so no screen draws its own; choosing it calls onSelect(id, true).
      const list = shownItems().reduce(function (all, item) {
        return all.concat([item], item.copyPath ? [{ id: item.id, icon: "copy", label: t("kit.copy_path"), disabled: item.disabled, twin: true }] : []);
      }, []);
      if (!list.length) { return; }
      origin = root.document.activeElement || button;
      const entries = list.map(function (item) {
        const entry = el("button", { type: "button", role: "menuitem", class: "kit-menu-item", tabindex: "-1", title: item.title || null,
          dataset: { id: item.id } }, [item.icon ? icon(item.icon) : null, el("span", { text: item.label })]);
        entry.disabled = Boolean(item.disabled);
        listen(entry, "click", "kit menu: entry click", function () {
          close(true);
          if (item.run) { item.run(); } else if (typeof s.onSelect === "function") { s.onSelect(item.id, Boolean(item.twin)); }
        });
        return entry;
      });
      const panel = el("div", { class: "kit-menu", role: "menu", "aria-label": s.label || t("kit.menu.more") }, entries);
      listen(panel, "keydown", "kit menu: panel keydown", function (event) {
        const live = entries.filter(function (e) { return !e.disabled; });
        const at = live.indexOf(root.document.activeElement);
        const moves = { ArrowDown: at + 1, ArrowUp: at - 1, Home: 0, End: live.length - 1 };
        if (event.key === "Escape" || event.key === "Tab") {
          if (event.key === "Escape" && event.preventDefault) { event.preventDefault(); }
          close(true);
        } else if (Object.prototype.hasOwnProperty.call(moves, event.key) && live.length) {
          if (event.preventDefault) { event.preventDefault(); }
          live[(moves[event.key] + live.length) % live.length].focus();
        }
      });
      // The layer catches a click outside the menu; document listeners are not needed.
      layer = el("div", { class: "kit-menu-layer" }, panel);
      listen(layer, "click", "kit menu: layer click", function (event) { if (event.target === layer) { close(true); } });
      listen(layer, "contextmenu", "kit menu: layer contextmenu", function (event) {
        if (event.preventDefault) { event.preventDefault(); }
        if (event.target === layer) { close(true); }
      });
      root.document.body.appendChild(layer);
      openedMenu = api;
      button.setAttribute("aria-expanded", "true");
      let left = x;
      let top = y;
      if ((left === undefined || top === undefined) && button.getBoundingClientRect) {
        const box = button.getBoundingClientRect();
        left = box.left;
        top = box.bottom;
      }
      // Kept inside the window; the size is a close upper bound of the styled menu.
      const maxX = (root.innerWidth || 10000) - 240;
      const maxY = (root.innerHeight || 10000) - 30 * list.length - 12;
      panel.style.setProperty("left", Math.max(0, Math.min(left || 0, maxX)) + "px");
      panel.style.setProperty("top", Math.max(0, Math.min(top || 0, maxY)) + "px");
      const first = entries.find(function (e) { return !e.disabled; });
      if (first) { first.focus(); }
    }

    /** Right-click and the keyboard's menu keys on a row open this menu. */
    function attach(row) {
      listen(row, "contextmenu", "kit menu: row contextmenu", function (event) {
        if (!shownItems().length) { return; }
        if (event.preventDefault) { event.preventDefault(); }
        open(event.clientX, event.clientY);
      });
      listen(row, "keydown", "kit menu: row keydown", function (event) {
        if (event.key === "ContextMenu" || (event.key === "F10" && event.shiftKey)) {
          if (event.preventDefault) { event.preventDefault(); }
          open();
        }
      });
    }

    /** New items (a row's state changed); an open menu closes, since its choices may be stale. */
    function update(next) {
      close(false);
      items = (next || []).slice();
      // A collected menu reads the page only when it opens: its buttons may not be placed yet while it is made.
      button.hidden = !s.collect && !shownItems().length;
    }

    update(s.items);
    Object.assign(api, { button: button, attach: attach, open: open, close: close, update: update,
      destroy: function () { close(false); } });
    return api;
  }

  // ---------------------------------------------------------------- the seven states

  /**
   * Skeleton rows in the result's shape (not checked yet): gray, gently pulsing, static under reduce
   * motion. shape: "list" (rows), "rings" (a grid of rings), "cards" (blocks). Hidden from screen
   * readers; firstCheck() carries the words.
   */
  function skeleton(shape, rowsCount) {
    const kind = shape || "list";
    const n = rowsCount || (kind === "rings" ? 8 : kind === "cards" ? 3 : 6);
    const items = [];
    for (let i = 0; i < n; i += 1) {
      items.push(el("div", { class: "kit-skel-item" }, kind === "rings"
        ? [el("span", { class: "kit-skel kit-skel-ring" }), el("span", { class: "kit-skel kit-skel-line kit-skel-short" })]
        : [el("span", { class: "kit-skel kit-skel-line" }), el("span", { class: "kit-skel kit-skel-line kit-skel-short" })]));
    }
    return el("div", { class: "kit-skeleton kit-skeleton-" + kind, "aria-hidden": "true" }, items);
  }

  /**
   * "Checking for the first time..." with what is being read, above skeleton rows. step is the
   * frame's rechecking value (label, name, and done/total when known). Returns {node, update(step)}.
   */
  function firstCheck(shape, step) {
    const words = el("p", { class: "kit-first-text" });
    const line = statusFrame(el("div", { class: "kit-first-line" }, [status({ level: "checking" }).node, words]), "checking");
    const skel = skeleton(shape);
    const node = el("div", { class: "kit-first", role: "status" }, [line, skel]);
    let lastStep = step;
    /**
     * Fix: a check held until the window is in front still drew the "checking" spinner and pulsing rows, which
     * claimed progress that was not happening. Held, the card is neutral info: plain words, no status icon, no rows.
     */
    function paintHold() {
      // No null child: replaceChildren would turn it into the text "null".
      line.replaceChildren.apply(line, firstHold.held ? [words] : [status({ level: "checking" }).node, words]);
      statusFrame(line, firstHold.held ? null : "checking");
      skel.hidden = firstHold.held;
    }
    /** Rewrite the words for the current step. */
    function update(next) {
      lastStep = next;
      if (firstHold.held) {
        // Neutral info with nothing to fix: the check starts by itself once this window is in front.
        words.textContent = t("kit.state.first_check_held");
        paintHold();
        return;
      }
      paintHold();
      // The project check reads the whole project, so its first-time card names it.
      if (firstHold.project && !(next && (next.name || next.label))) {
        words.textContent = t("kit.state.first_check_project");
        return;
      }
      // Fix: with no reported step the label is "Checking: <name>", so this line said "Checking" twice; the
      // bare name is used when the frame sends one.
      const what = next ? next.name || next.label : "";
      if (what && next.total) {
        words.textContent = t("kit.state.first_check_count", { step: what, done: number(next.done || 0), total: number(next.total) });
      } else if (what) {
        words.textContent = t("kit.state.first_check_step", { step: what });
      } else {
        words.textContent = t("kit.state.first_check");
      }
    }
    update(step);
    // Registered so a frame that changes the hold repaints every first-check card on screen (see holdFirstChecks).
    firstChecks.push({ node: node, redraw: function () { update(lastStep); } });
    return { node: node, update: update };
  }

  /** What the frame says about the first checks on screen: held until the window is in front; the project check. */
  const firstHold = { held: false, project: false };
  /** Every first-check card drawn, so the one shared setter below can repaint them without per-tab code. */
  const firstChecks = [];

  /**
   * The one shared place for "this check waits for the window to be in front" (Scheduler.deferred, sent on the
   * frame as waitingForFocus) and "this screen shows the project check" (checkingProject). Every first-check card
   * reads it, so no tab repeats the wording. Cards that left the page are dropped here.
   */
  function holdFirstChecks(held, project) {
    const next = { held: Boolean(held), project: Boolean(project) };
    if (next.held === firstHold.held && next.project === firstHold.project) { return; }
    firstHold.held = next.held;
    firstHold.project = next.project;
    for (let i = firstChecks.length - 1; i >= 0; i -= 1) {
      if (firstChecks[i].node.isConnected === false) { firstChecks.splice(i, 1); } else { firstChecks[i].redraw(); }
    }
  }

  /**
   * The headline of a result: icon and color by tone (ok, warn, bad, info), title and one detail line.
   * Success, needs attention and failed use it (style guide 4). It shows no check time: the header says
   * "Checked {time}" once, and a second copy here was reported as a fault (and could disagree with it).
   */
  function headline(spec) {
    const s = spec || {};
    const tone = s.tone || "info";
    // "info" is a plain result (the last good one): no status of its own, so its plain icon leads.
    // A level leads with its status (one colored icon, the word read out): the old large icon in front plus an
    // icon-and-word badge behind the title were two marks of one fact (style guide 5.4).
    const mark = level(tone) ? status({ level: tone }).node : icon(toneIcon(tone), { tone: tone });
    return statusFrame(el("div", { class: names("kit-headline", "tone-" + tone) }, [
      el("h2", { class: "kit-headline-title" }, [mark, el("span", { text: s.title }), s.about ? about(s.about) : null]),
      s.detail ? el("p", { class: "kit-headline-detail", text: s.detail }) : null
    ]), tone);
  }

  /**
   * Whether the tool may write the open project (extension/src/screens/approval.ts), as one line inside
   * a headline card. spec: {state: "needed" | "read_only" | other, text, primary, disabled, onAllow}.
   * "needed" carries Allow Changes, the tab's one primary action until writes are allowed (pass
   * primary: false while a confirm bar is open); "read_only" has no button, since nothing can be
   * allowed. Any other state returns null: no line.
   * spec.switch ({allowed, token, busy?}, extension/src/screens/approval.ts approvalSwitch) with
   * spec.onSwitch(token): Allow Changes is one click (owner ruling). Without a switch, Allow Changes
   * calls spec.onAllow (the tab's op), which says why nothing changed.
   * An allowed project draws NO line (plan 5.1, 5.4): the allow/disallow line no longer sits in any
   * screen header. Disallow is the switch on Setup > Languages, and Allow Changes
   * shows only where a write is blocked, beside the action it holds back.
   */
  // The reason of the read-only project whose state is being drawn (host.js sets it before each draw).
  let readOnlyWhy = null;
  // What the Remove protection button calls (host.js, which knows the tab being drawn).
  let removeProtection = null;

  /** {why, link?} from the state (approval.ts readOnlyWhy), or nothing. */
  function setReadOnlyWhy(value, onRemove) { readOnlyWhy = value || null; removeProtection = onRemove || null; }

  /**
   * The read-only sentence with its "why": a tooltip on the sentence and, for a folder added in the settings, the
   * link to it after the sentence (a tooltip cannot be clicked). Returns the nodes to put where the sentence went.
   */
  function withReadOnlyWhy(node) {
    if (!readOnlyWhy) { return [node]; }
    node.setAttribute("title", readOnlyWhy.why);
    node.setAttribute("aria-description", readOnlyWhy.why);
    // linkPaths turns the markup into the link once the tab is drawn.
    // Remove protection is offered only when the state names it (a folder the person added).
    const remove = readOnlyWhy.remove && removeProtection
      ? button({ label: readOnlyWhy.remove, kind: "secondary", onClick: removeProtection }) : null;
    return [node, readOnlyWhy.link ? el("span", { class: "kit-readonly-why", text: readOnlyWhy.link }) : null, remove];
  }

  function approvalLine(spec) {
    const s = spec || {};
    const sw = s.switch || null;
    // Fix (plan 2.4): the allowed state drew a green line with a blue Disallow Changes in the headline of
    // Overview, Translate and Review, so the way to stop writes outranked every real action. Allowed is the
    // normal state and needs no line; the switch back is on Settings.
    if (sw && sw.allowed) {
      return null;
    }
    const needed = s.state === "needed";
    // An unknown or allowed approval holds nothing back, so nothing is said.
    if (!needed && s.state !== "read_only") {
      return null;
    }
    return el("div", { class: "kit-approval" }, [
      // Plain icon, no pill outline: the warning is the icon plus its sentence, and the fix button is beside it.
      // Fix (UI guide 7.11): the read-only line drew the same warning icon with no button, since nothing can
      // be allowed there. It is a plain fact, so it gets the untoned info icon (neutral, not a warning).
      el("p", { class: "kit-approval-text" }, needed
        ? [icon("warning", { tone: "warn" }), el("span", { text: s.text || t("kit.approval.text") })]
        : [icon("info")].concat(withReadOnlyWhy(el("span", { text: t("kit.approval.read_only") })))),
      // Only a blocked write gets the button; a read-only project can never be allowed.
      needed ? allowButton(s) : null
    ]);
  }

  /**
   * The Allow Changes button alone, for a card whose own write is blocked (plan 5.1: Allow Changes shows
   * inline only where an action is blocked). spec is approvalLine's: {state, switch, onSwitch, onAllow,
   * disabled, primary}. Null unless the approval is "needed" and not already allowed. The label, the
   * one-click token and the trusted-click check live here once, for the line and every card.
   */
  function allowButton(spec) {
    const s = spec || {};
    const sw = s.switch || null;
    // Nothing to allow: already allowed, read-only, or not known.
    if (s.state !== "needed" || (sw && sw.allowed)) {
      return null;
    }
    // sw.busy: the extension is acting on this button's click; it waits so a second click cannot start
    // the same run again (the run bar shows the spinner meanwhile).
    const waiting = Boolean(s.disabled) || Boolean(sw && sw.busy);
    // Fix (UX redesign 5.2, one blue button per tab): beside the tab's own primary (primary: false) Allow Changes was
    // the blue "action" kind, a second blue button; it is gray there now, and still the button that clears the block.
    // With a switch token the click allows at once; without one (an older host) the tab's own op runs.
    return button({ label: sw && sw.busy ? t("kit.approval.allowing") : t("kit.approval.button"), kind: s.primary === false ? "secondary" : "primary",
      disabled: waiting, onClick: sw ? function (event) { switchClick(event, sw, s); } : s.onAllow });
  }

  /**
   * A control that waits on a running job, with the reason beside it. A button or switch that is greyed out only
   * because another run is under way said nothing about why (UI guide 7.11: no state without its explanation).
   * Returns the node itself when nothing runs (layouts and lookups stay as they were); while busy it returns a
   * small wrapper holding the node and one plain line, so the reason sits in the same card, beside the control.
   */
  function withWhy(node, busy) {
    if (!node || !busy) { return node; }
    // Each line gets its own id so a control can point at it (aria-describedby); settleWhy() later keeps ONE
    // line per card and re-points the other waiting controls at it, so the card never repeats the sentence.
    whySeq += 1;
    const id = "kit-why-" + whySeq;
    const line = el("span", { class: "kit-muted kit-why", role: "status", id: id, text: t("kit.busy.why") });
    describe(node, id);
    return el("span", { class: "kit-why-wrap" }, [node, line]);
  }

  // Counter behind the unique ids of the reason lines (one per withWhy call, before settleWhy drops repeats).
  let whySeq = 0;

  /** Point the control inside node (the node itself, or the first button or switch below it) at a line by id. */
  function describe(node, id) {
    const isControl = function (n) { return n && (String(n.tagName).toLowerCase() === "button" || (n.getAttribute && n.getAttribute("role") === "switch")); };
    const find = function (n) {
      if (isControl(n)) { return n; }
      const kids = (n && n.children) || [];
      for (let i = 0; i < kids.length; i += 1) {
        const hit = find(kids[i]);
        if (hit) { return hit; }
      }
      return null;
    };
    const target = find(node);
    if (target && target.setAttribute) { target.setAttribute("aria-describedby", id); }
  }

  /** The card a reason line belongs to: the nearest card or section above it, else the top of its tree. */
  function whyCard(node) {
    let at = node;
    while (at && at.parentNode) {
      at = at.parentNode;
      const cls = at.classList;
      if (cls && (cls.contains("kit-card") || cls.contains("ov-card") || cls.contains("lang-section"))) { return at; }
    }
    return at;
  }

  /**
   * One reason line per card. Several controls in one card that all wait on the same run used to each print
   * "Waits for the current run to finish." (up to four times: the same fact repeated, UI guide 7.11 and the
   * one-fact-per-card rule). The first waiting control keeps its line; the lines of the later ones are removed
   * and those controls point at the first through aria-describedby, so each still has a visible, announced
   * reason in its card. Safe to run after every redraw (a card with no repeats is left as it was). Returns scope.
   */
  function settleWhy(scope) {
    if (!scope || !scope.querySelectorAll) { return scope; }
    const owners = [];
    Array.prototype.forEach.call(scope.querySelectorAll(".kit-why-wrap"), function (wrap) {
      const kids = wrap.children || [];
      const line = Array.prototype.filter.call(kids, function (k) { return k.classList && k.classList.contains("kit-why"); })[0];
      const card = whyCard(wrap);
      const own = owners.filter(function (o) { return o.card === card; })[0];
      if (!own) {
        // First wrapper in this card with a line becomes the card's one visible reason.
        if (line) { owners.push({ card: card, id: line.getAttribute("id") }); }
        return;
      }
      if (line) { line.remove(); }
      Array.prototype.forEach.call(kids, function (k) { describe(k, own.id); });
    });
    return scope;
  }

  /**
   * Send the approval switch's token, only for a real click. A click a script makes (element.click(),
   * dispatchEvent) has event.isTrusted false and sends nothing, so no message but a person's click
   * can change the approval; the extension also accepts the token only once, for this tab.
   */
  function switchClick(event, sw, spec) {
    if (event && event.isTrusted === false) {
      // The busy look the click put on is taken off again: nothing was sent, so nothing will answer.
      if (event.currentTarget) { setBusy(event.currentTarget, false); }
      return;
    }
    // The label changes with the click (not on the later redraw), so the click is seen within 100 ms. The
    // kit draws only Allow Changes now (Disallow lives on Settings with its own words), so it says Allowing.
    if (event && event.currentTarget) {
      const label = event.currentTarget.querySelectorAll(".btn-label")[0];
      if (label) { label.textContent = t("kit.approval.allowing"); }
    }
    if (typeof spec.onSwitch === "function") {
      spec.onSwitch(sw.token);
    }
  }

  /**
   * The one button that helps with a failure cause (extension causes.ts): it opens a Saropa tab, an
   * allowed command or a file token. Null without an action. ctx is the tab context from host.js. kind is the
   * button kind, "secondary" when absent.
   */
  function fixButton(action, ctx, kind) {
    if (!action) { return null; }
    // Fix (UX redesign 5.2, one blue button per tab): every cause fix was the blue "action" kind, so a tab with its
    // own primary and a warning showed two or more blue buttons. A fix is gray by default and still a button named
    // for the act (style guide 7.11); a tab whose fix is its one forward step (the first unmet step) passes
    // "primary" or "action".
    const look = kind || "secondary";
    // A fix that is a command to run (a missing Python package) copies it, so it is not typed from a sentence.
    // What is copied is a file's path (action.isPath): the button is the icon-only Copy Path (owner rule), never a text label.
    if (action.copy) { return action.isPath ? copyPathButton(action.copy, look) : copyButton(action.label, action.copy, look); }
    // A fix that acts in place (Start Ollama) carries a one-click token: sent as a confirm from a real click
    // only, so a script cannot start anything. It waits (busy) until the tab's next state ends the click.
    if (action.token) {
      const start = button({ label: action.label, kind: look, onClick: function (event) { tokenClick(event, action.token, ctx.confirm); } });
      // Named on the node, so the frame can tell that a card already shows this same button (frame.hideTwin).
      start.dataset.token = action.token;
      if (!action.note && !action.slot) { return start; }
      // Under the button: why the last click started nothing, and the slot where this start's run bar goes.
      return el("div", { class: "kit-fix" }, [start,
        action.note ? el("p", { class: "kit-muted", role: "status", text: action.note }) : null,
        action.slot ? runSlot(action.slot) : null]);
    }
    return button({ label: action.label, kind: look, busyOnClick: false, onClick: function () {
      if (action.ref) { ctx.openRef(action.ref); return; }
      // A section names the collapsed part of that screen to open (style guide 7.23).
      if (action.tab) { ctx.command("saropaTranslate.openScreen", action.section ? [action.tab, { section: action.section }] : action.tab); return; }
      ctx.command(action.command);
    } });
  }

  /**
   * A button that puts `command` on the clipboard and says so on itself. Where the webview has no clipboard or
   * refuses it, the command appears on its own line under the button, so it can still be selected and copied.
   */
  function copyButton(label, command, look) {
    return copyToClipboard(command, look, label);
  }

  /**
   * The icon-only Copy Path button for a path shown in a card (problems.js reports, the hand-over file): same quiet
   * look and feedback as the opener's twin (iconOnlyCopy). A refused clipboard still shows the path on its own line.
   */
  function copyPathButton(path, look) {
    return copyToClipboard(path, look, null);
  }

  /**
   * Shared body of copyButton and copyPathButton. label null: icon-only Copy Path (icon swap + live status);
   * otherwise a text button whose label says the outcome (a command to copy is not a path, so it keeps its words).
   */
  function copyToClipboard(command, look, label) {
    const box = el("div", { class: "kit-fix" });
    // Added once, however often a refused copy is clicked again.
    let shown = false;
    // Icon-only (Copy Path): the outcome is the icon swap + live status. Text (a command): the label itself says it.
    const quiet = label === null ? iconOnlyCopy({ kind: look, onClick: function () { click(); } }) : null;
    const copy = quiet ? quiet.button : button({ label: label, kind: look, icon: "copy", busyOnClick: false, onClick: function () { click(); } });
    function click() {
      const say = function (key) {
        if (quiet) { quiet.flash(key === "kit.copy.done"); return; }
        copy.querySelectorAll(".btn-label")[0].textContent = t(key);
      };
      const refused = function () {
        say("kit.copy.failed");
        if (!shown) { box.appendChild(el("code", { class: "kit-path", text: command })); shown = true; }
      };
      const clip = root.navigator && root.navigator.clipboard;
      if (!clip) { refused(); return; }
      // A clipboard that throws at once or rejects later is a refused copy: reported, and the command is shown to select.
      const refusedWith = function (err) { reportError("copy fix command", err); refused(); };
      try {
        clip.writeText(command).then(function () { say("kit.copy.done"); }, refusedWith);
      } catch (err) {
        refusedWith(err);
      }
    }
    box.appendChild(copy);
    // The live status sits beside the icon so "Copied" is announced without moving focus.
    if (quiet) { box.appendChild(quiet.status); }
    return box;
  }

  /**
   * Send a fix button's one-click token, only for a person's click (event.isTrusted), the same rule as the
   * approval switch: a click a script makes sends nothing and the button's busy look is taken off again.
   * send(token) is the tab's confirm (ctx.confirm) or, for the run bar, the frame's own sender.
   */
  function tokenClick(event, token, send) {
    if (event && event.isTrusted === false) {
      if (event.currentTarget) { setBusy(event.currentTarget, false); }
      return;
    }
    send(token);
  }

  /**
   * The shared Undo line of a card (extension/src/screens/undo.ts, plan 6b and 9.8): a reversible write runs
   * on its click without a confirm, keeps a backup, and this line offers Undo in the same card until the next
   * change to the same files. view: {text, tone: "neutral" | "ok" | "bad", token, busy?, logRef?, label?}.
   * token null: nothing left to undo, so only the sentence shows (the result of the last Undo). The Undo
   * button is gray (style guide 5.2: Undo is secondary) and sends its one-click token only for a person's
   * click (tokenClick), so a script can never undo anything. ctx is the tab context from host.js.
   * Null without a view.
   */
  function undoLine(view, ctx) {
    if (!view) { return null; }
    // One marker per status (style guide 5.4): done is the pass icon, a refusal the error icon, an offer none.
    const mark = view.tone === "ok" ? icon("pass", { tone: "ok" }) : view.tone === "bad" ? icon("error", { tone: "bad" }) : icon("history");
    // view.label (W7): "Undo This Run" for an Undo of every part of a translation run; else the plain Undo.
    const undo = view.token ? button({ label: view.busy ? t("kit.undo.undoing") : view.label || t("kit.undo.button"), kind: "secondary",
      disabled: Boolean(view.busy), onClick: function (event) { tokenClick(event, view.token, ctx.confirm); } }) : null;
    // A failed Undo keeps its log one click away; its sentence already says what to do.
    // Fix (style guide 5.2): Open Log was drawn as a link, a look kept for inline show/hide toggles only; it is
    // the gray button with the file icon, as on every other run line.
    const log = view.logRef ? button({ copyPath: true, label: t("kit.run.open_log"), kind: "secondary", icon: "go-to-file", busyOnClick: false,
      onClick: function () { ctx.openRef(view.logRef); } }) : null;
    return el("div", { class: "kit-undo", role: "status" }, [
      el("p", { class: "kit-undo-text" }, [mark, el("span", { text: view.text })]),
      undo || log ? el("div", { class: "kit-actions" }, [undo, log]) : null]);
  }

  /**
   * failure() spec fields from a failed check's error: a known cause's words and button replace the
   * screen's own; an unknown one adds the tool's error line. fallback: {line, fix}.
   */
  function causeProps(error, ctx, fallback) {
    const cause = (error && error.cause) || {};
    return { line: cause.line || fallback.line, fix: cause.fix || fallback.fix, reason: cause.reason || null,
      fixButton: fixButton(cause.action, ctx) };
  }

  /**
   * The failed state: red error icon, one plain line, the fix when known, the log path and Open Log;
   * the last good result stays below, marked "Last good check" (style guide 4, plan 4A.3).
   * spec: {line, fix, log (path text), onOpenLog, lastGood: {at, node}}.
   */
  function failure(spec) {
    const s = spec || {};
    // A failure that has its own Open Log button points "[the log](log:last)" at that log, not at whichever is newest:
    // the markup becomes "log:here", which the link resolves through the card's opener (targetLink).
    const own = typeof s.onOpenLog === "function";
    const pin = function (text) { return own && typeof text === "string" ? text.replace(/\]\(log:last\)/g, "](log:here)") : text; };
    s.line = pin(s.line); s.reason = pin(s.reason); s.fix = pin(s.fix);
    const card = el("div", { class: "kit-card kit-failure tone-bad", role: "alert" }, [
      // One mark, leading the line (style guide 5.4): the status icon; the separate error icon was a second.
      el("h2", { class: "kit-headline-title" }, [status({ level: "problem" }).node, el("span", { text: s.line })]),
      // The tool's own error line, when no known cause words the failure.
      s.reason ? el("p", { class: "kit-failure-reason", text: s.reason }) : null,
      s.fix ? el("p", { class: "kit-failure-fix", text: s.fix }) : null,
      s.log ? el("p", { class: "kit-log" }, [el("span", { text: t("kit.run.log_label") }), el("code", { class: "kit-path", text: s.log })]) : null,
      // retry: {label, onClick} puts the fix inside the card that failed (never "use the refresh icon").
      // Merge: agent/prb's refresh icon on the retry button is kept inside agent/trl's actions row.
      s.retry || s.onOpenLog || s.fixButton ? el("div", { class: "kit-actions" }, [
        // The button that clears the cause comes first.
        s.fixButton || null,
        // Open Log first: it is the tab's primary after a failed check.
        s.onOpenLog ? button({ copyPath: true, label: t("kit.run.open_log"), icon: "go-to-file", onClick: s.onOpenLog, busyOnClick: false }) : null,
        s.retry ? button({ label: s.retry.label, icon: "refresh", onClick: s.retry.onClick, busyOnClick: false }) : null]) : null
    ]);
    const lastGood = s.lastGood && s.lastGood.node ? el("div", { class: "kit-last-good" }, [
      el("p", { class: "kit-last-good-label" }, relTime(s.lastGood.at, "kit.state.last_good")),
      s.lastGood.node]) : null;
    // Read by targetLink for a "log:here" link inside this card.
    if (own) { card._openLog = s.onOpenLog; }
    return el("div", { class: "kit-failed" }, [statusFrame(card, "problem"), lastGood]);
  }

  /**
   * Not available: a card with the title, one line why and one button to fix it (never a disabled
   * screen without a reason). spec: {title, why, action: {label, onClick}}. The button is the tab's
   * primary, since nothing else on the tab can be done. W10: `actions` (nodes the tab built, the first its primary)
   * replaces `action` where the fix is more than one control: Get Python is a link to the download page (a webview
   * opens pages only from links), with Check Again beside it.
   */
  function unavailable(spec) {
    const s = spec || {};
    // The tab's own controls when it gave them; else the one primary button of `action`.
    const actions = s.actions && s.actions.length ? el("div", { class: "kit-actions" }, s.actions)
      : s.action ? primary(s.action.label, s.action.onClick) : null;
    return statusFrame(el("div", { class: "kit-card kit-unavailable" }, [
      // One mark, leading the title (style guide 5.4): the status icon; the separate blocked icon was a second.
      el("h2", { class: "kit-headline-title" }, [status({ level: "attention" }).node, el("span", { text: s.title })]),
      el("p", { text: s.why }),
      actions
    ]), "attention");
  }

  /** An empty list: why it is empty and the way out ("No problems match." + Clear Filters). */
  function empty(text, action) {
    return el("div", { class: "kit-empty", role: "status" }, [
      el("p", { text: text }),
      action ? button({ label: action.label, kind: "secondary", busyOnClick: false, onClick: action.onClick }) : null
    ]);
  }

  /**
   * One of the seven states from a plain spec, for tabs that need nothing special (and for the
   * stub tabs until Wave 2). spec.status: "not_checked" | "success" | "attention" | "failed" |
   * "unavailable" (rechecking and running are drawn by the frame over the last result).
   * The other fields: headline, detail, primary {label, op, args}, error {line, fix, log,
   * logRef}, unavailable {title, why, action {label, op, args}}, lastGood {at, headline, detail}.
   * ctx is the tab context from host.js (op, openRef, frame).
   */
  function stateView(spec, ctx, shape) {
    const s = spec || {};
    const opClick = function (action) {
      return function () { ctx.op(action.op, action.args); };
    };
    if (!s.status || s.status === "not_checked") {
      return firstCheck(shape, ctx.frame() && ctx.frame().rechecking).node;
    }
    if (s.status === "unavailable") {
      const u = s.unavailable || {};
      return unavailable({ title: u.title, why: u.why,
        action: u.action ? { label: u.action.label, onClick: opClick(u.action) } : null });
    }
    if (s.status === "failed") {
      const e = s.error || {};
      const good = s.lastGood ? { at: s.lastGood.at, node: headline({ tone: "info", title: s.lastGood.headline, detail: s.lastGood.detail }) } : null;
      return failure({ line: e.line, fix: e.fix, log: e.log, lastGood: good,
        onOpenLog: e.logRef ? function () { ctx.openRef(e.logRef); } : null });
    }
    const tone = s.status === "attention" ? "warn" : "ok";
    return el("div", { class: "kit-state" }, [
      headline({ tone: tone, title: s.headline, detail: s.detail }),
      s.primary ? el("div", { class: "kit-actions" }, primary(s.primary.label, opClick(s.primary)))
        : el("p", { class: "kit-muted", text: t("kit.state.nothing") })
    ]);
  }

  // ---------------------------------------------------------------- confirmation bar

  /**
   * The inline confirmation bar (style guide 2.5 and 7.3: no pop-up). It names what changes, the
   * backup that is kept, the action's own label ("Write 12 Fixes") and Cancel. Focus moves to the
   * action when it appears; Escape cancels. After a click both buttons lock and the action shows a
   * spinner until the tab's next state replaces the bar.
   * spec: {text, detail, backup, label, tone}; handlers: {onConfirm, onCancel}. Returns the node.
   */
  function confirmBar(spec, handlers) {
    const s = spec || {};
    const h = handlers || {};
    let ok = null;
    let cancel = null;
    /** Lock both buttons after the first choice, so a second click cannot change it. */
    function lock() {
      ok.disabled = true;
      cancel.disabled = true;
    }
    ok = button({ label: s.label, kind: "primary", onClick: function () { lock(); if (h.onConfirm) { h.onConfirm(); } } });
    cancel = button({ label: t("kit.confirm.cancel"), busyOnClick: false, onClick: function () {
      lock();
      node.classList.add("is-leaving");
      if (h.onCancel) { h.onCancel(); }
    } });
    const node = el("div", { class: names("kit-confirm", "kit-framed", "level-attention", s.tone && "tone-" + s.tone),
      role: "group", "aria-label": s.text }, [
      el("div", { class: "kit-confirm-text" }, [
        el("p", { class: "kit-confirm-title" }, [icon("warning", { tone: "warn" }), el("span", { text: s.text })]),
        s.detail ? el("p", { class: "kit-confirm-detail", text: s.detail }) : null,
        s.backup ? el("p", { class: "kit-confirm-backup" }, [icon("history"), el("span", { text: t("kit.confirm.backup", { name: s.backup }) })]) : null
      ]),
      el("div", { class: "kit-actions" }, [ok, cancel])
    ]);
    listen(node, "keydown", "kit confirmBar: node keydown", function (event) {
      // Escape is the keyboard's Cancel, only while the choice is still open.
      if (event.key === "Escape" && !cancel.disabled) {
        cancel.click();
      }
    });
    // Focus goes to the action once the bar is in the page, so a keyboard user lands on the choice.
    nextFrame(function () { ok.focus(); });
    return node;
  }

  /**
   * The place inside a card where its run bar (progress, failure, result, Open Log) and its inline
   * confirmation appear, next to the button that was clicked. The frame moves the run bar into the
   * slot with the same data-anchor (frame.placeRun). Empty, it takes no room. Shared by every tab so
   * an action's outcome is never drawn in a banner at the top of the screen, out of view.
   */
  function runSlot(anchor) {
    return el("div", { class: "run-slot kit-slot", dataset: { anchor: anchor } });
  }

  /**
   * Keeps one tab's open confirmation bar inside the slot of the card that asked (ConfirmView.anchor).
   * `holder` is the tab's root (searched for slots); `top` is the fallback box, used when the question
   * names no card or the card is not drawn, so a question is never lost. place(ctx, confirm) is called on
   * every update: the bar is rebuilt only when the question changes or its slot was replaced by a redraw,
   * which keeps the keyboard focus on its button. `build(c)` may return a custom bar (default: ctx.confirmBar).
   */
  function confirmPlacer(holder, top, build) {
    let node = null;
    let key = null;
    return function place(ctx, c) {
      const next = c || null;
      const nextKey = JSON.stringify(next);
      const slotNode = next && next.anchor
        ? Array.prototype.slice.call(holder().querySelectorAll(".run-slot")).filter(function (n) { return n.dataset.anchor === next.anchor; })[0] : null;
      const target = slotNode || top();
      if (key === nextKey && node && node.parentNode === target) { return; }
      if (node && node.parentNode) { node.remove(); }
      node = null;
      key = nextKey;
      if (top()) { top().hidden = !(next && target === top()); }
      if (!next) { return; }
      node = build ? build(next) : ctx.confirmBar({ id: next.id, text: next.text, label: next.action });
      target.appendChild(node);
    };
  }

  // ---------------------------------------------------------------- numbers that move

  /**
   * A number that rolls to its new value (style guide 6.1: 200 to 300 ms, ease-out); under reduce
   * motion, and on the first draw, it is set at once. Returns {node, set(value), value()}.
   */
  function count(initial) {
    const node = el("span", { class: "kit-count" });
    let shown = null;
    let target = null;
    let ticket = 0;
    /** Paint a value. */
    function paint(v) {
      shown = v;
      node.textContent = v === null ? t("kit.unknown") : number(Math.round(v));
    }
    /** Move to value: at once the first time, when unknown, or under reduce motion; else roll. */
    function set(value) {
      const v = value === null || value === undefined || Number.isNaN(Number(value)) ? null : Number(value);
      if (v === target && shown === v) {
        return;
      }
      target = v;
      ticket += 1;
      const mine = ticket;
      if (shown === null || v === null || reducedMotion() || typeof root.requestAnimationFrame !== "function") {
        paint(v);
        return;
      }
      const from = shown;
      const start = now();
      node.classList.add("is-rolling");
      /** One animation step; a newer set() wins over an older roll. */
      function step() {
        if (mine !== ticket) {
          return;
        }
        const k = Math.min(1, (now() - start) / ROLL_MS);
        const eased = 1 - Math.pow(1 - k, 3);
        paint(from + (v - from) * eased);
        if (k < 1) {
          root.requestAnimationFrame(step);
        } else {
          paint(v);
          node.classList.remove("is-rolling");
        }
      }
      root.requestAnimationFrame(step);
    }
    set(initial);
    return { node: node, set: set, value: function () { return target; } };
  }

  // ---------------------------------------------------------------- the four-segment ring

  // Fixed order clockwise from the top (style guide 6.3), each with its state token class.
  const RING_PARTS = ["clean", "warnings", "broken", "missing"];
  const RING_TONES = { clean: "ok", warnings: "warn", broken: "bad", missing: "missing" };
  const RING_R = 42;

  /**
   * The ring per language: segments clean, warnings, broken, missing (counts), in that order from
   * the top; the center shows the clean percent from Python (clean_pct), formatted by pct(). It
   * fills from empty on first show and from the old values to the new on update (css transition on
   * the dash, off under reduce motion). spec: {label (language name), clean, warnings, broken,
   * missing, cleanPct, onClick}. Returns {node, update(values)}. With onClick it is a button
   * (Overview: open Problems for that language).
   */
  function ring(spec) {
    const s = spec || {};
    const box = svg("svg", { viewBox: "0 0 100 100", class: "kit-ring-svg", "aria-hidden": "true", focusable: "false" });
    box.appendChild(svg("circle", { cx: 50, cy: 50, r: RING_R, class: "kit-ring-track" }));
    const arcs = {};
    RING_PARTS.forEach(function (part) {
      const arc = svg("circle", { cx: 50, cy: 50, r: RING_R, pathLength: 100, transform: "rotate(-90 50 50)",
        class: "kit-ring-arc tone-" + RING_TONES[part] });
      // Every segment starts empty, so the first update fills the ring with motion.
      arc.style.setProperty("stroke-dasharray", "0 100");
      arc.style.setProperty("stroke-dashoffset", "0");
      arcs[part] = arc;
      box.appendChild(arc);
    });
    const center = el("span", { class: "kit-ring-pct" });
    const caption = el("span", { class: "kit-ring-label" });
    const state = status({});
    const tag = s.onClick ? "button" : "div";
    const node = el(tag, { class: names("kit-ring", s.onClick && "is-button"), type: s.onClick ? "button" : null, role: s.onClick ? null : "img" },
      [el("span", { class: "kit-ring-graphic" }, [box, el("span", { class: "kit-ring-center" }, [center, el("span", { class: "kit-ring-sub", text: t("kit.ring.clean") })])]), caption, state.node]);
    if (s.onClick) {
      listen(node, "click", "kit ring: node click", s.onClick);
    }

    /** Draw the segments and words from counts. */
    function update(values) {
      const v = Object.assign({}, s, values || {});
      const parts = RING_PARTS.map(function (p) { return Math.max(0, Number(v[p]) || 0); });
      const total = parts.reduce(function (a, b) { return a + b; }, 0);
      const present = parts.filter(function (n) { return n > 0; }).length;
      // A hairline gap separates neighbors; a lone segment is a closed ring.
      const gap = present > 1 ? 1 : 0;
      let start = 0;
      const apply = function () {
        RING_PARTS.forEach(function (part, i) {
          const size = total ? parts[i] / total * 100 : 0;
          // A tiny part stays visible (a single broken text among thousands must still show).
          const drawn = parts[i] > 0 ? Math.max(0.8, size - gap) : 0;
          arcs[part].style.setProperty("stroke-dasharray", drawn + " " + (100 - drawn));
          arcs[part].style.setProperty("stroke-dashoffset", String(-start));
          start += size;
        });
      };
      // The change happens on the next paint, so the css transition runs from the old values.
      nextFrame(apply);
      const complete = parts[1] === 0 && parts[2] === 0 && parts[3] === 0 && total > 0;
      center.textContent = total ? pct(v.cleanPct, complete) : t("kit.ring.none");
      caption.textContent = v.label || "";
      // The ring's own status: anything broken is a problem; warnings or missing texts ask attention.
      const level = !total ? null : parts[2] > 0 ? "problem" : parts[1] > 0 || parts[3] > 0 ? "attention" : "ok";
      statusFrame(node, level);
      state.update({ level: level });
      node.setAttribute("aria-label", t("kit.ring.aria", {
        language: v.label || "", pct: total ? pct(v.cleanPct, complete) : t("kit.ring.none"),
        warnings: number(parts[1]), broken: number(parts[2]), missing: number(parts[3])
      }));
    }

    update(s);
    return { node: node, update: update };
  }

  /**
   * A progress bar with done of total and percent beside it (style guide 6.2); an unknown total is
   * an indeterminate bar with no fake percent. Returns {node, update({done, total, percent})}.
   */
  function bar() {
    const fill = el("span", { class: "kit-bar-fill" });
    const track = el("span", { class: "kit-bar", role: "progressbar", "aria-valuemin": "0", "aria-valuemax": "100" }, fill);
    const counts = el("span", { class: "kit-bar-count" });
    const percent = el("span", { class: "kit-bar-pct" });
    const node = el("span", { class: "kit-bar-box" }, [track, counts, percent]);
    /** Move the bar. percent wins over done/total when given (Python's floored number). */
    function update(p) {
      const known = p && p.total !== undefined && p.total !== null && Number(p.total) > 0;
      track.classList.toggle("is-indeterminate", !known);
      if (!known) {
        fill.style.setProperty("width", "");
        track.removeAttribute("aria-valuenow");
        counts.textContent = p && p.done ? t("kit.run.done_only", { done: number(p.done) }) : "";
        percent.textContent = "";
        return;
      }
      const raw = p.percent !== undefined && p.percent !== null ? Number(p.percent) : Number(p.done || 0) / Number(p.total) * 100;
      const share = Math.max(0, Math.min(100, Math.floor(raw)));
      fill.style.setProperty("width", share + "%");
      track.setAttribute("aria-valuenow", String(share));
      counts.textContent = t("kit.run.of", { done: number(p.done || 0), total: number(p.total) });
      percent.textContent = t("kit.fmt.pct", { value: number(share) });
    }
    update(null);
    return { node: node, update: update };
  }

  // ---------------------------------------------------------------- stub tab

  /**
   * A tab that draws the seven states from a plain state (see stateView): what each tab file is
   * until its Wave 2 package replaces it, and a working example of the register() API.
   */
  function stubTab(shape) {
    let holder = null;
    let first = null;
    let last = null;
    return {
      /** Called once, when the tab is first shown. */
      mount: function (node, ctx) {
        holder = el("div", { class: "kit-tab" });
        node.appendChild(holder);
        first = firstCheck(shape, ctx.frame() && ctx.frame().rechecking);
        holder.appendChild(first.node);
      },
      /** A new state from the extension: draw the state it names. */
      update: function (state, ctx) {
        last = state;
        first = null;
        holder.replaceChildren(stateView(state, ctx, shape));
      },
      /** The frame changed: only the first-check words follow it. */
      frame: function (frameState) {
        if (first && !last) {
          first.update(frameState && frameState.rechecking);
        }
      },
      /** The tab is going away. */
      destroy: function () {
        if (holder) { holder.remove(); }
      }
    };
  }

  // ---- caught failures -------------------------------------------------------------

  // Where caught failures go; host.js points it at the extension (its clientError message) at start.
  let errorSink = null;

  /** host.js: the function that carries a report to the extension. */
  function setErrorSink(fn) {
    errorSink = typeof fn === "function" ? fn : null;
  }

  /** The console line of a failure that could not reach the extension; never throws (a page may have no console). */
  function trace(context, message) {
    try {
      if (root.console && typeof root.console.error === "function") { root.console.error("[saropa] " + context + ": " + message); }
    } catch (inner) { /* nothing left to tell */ }
  }

  /**
   * The page's twin of the extension's reportError: a tab script that catches a failure calls this so the failure
   * reaches the extension's log, Output channel and notification instead of being swallowed. It never throws and
   * returns the plain object the tab draws in its own card ({ context, message, text }); `text` is the failure's first
   * line only (the stack goes to the extension). options.what is the tab's own plain sentence for the card.
   */
  function reportError(context, err, options) {
    const opts = options || {};
    let message = "";
    let stack = "";
    try {
      message = String((err && err.message) || err || "").split("\n")[0].slice(0, 300);
      stack = err && typeof err.stack === "string" ? err.stack : "";
      if (errorSink) {
        errorSink({ context: String(context || ""), message: message || "unknown error", stack: stack });
      }
      // Fix (review): with no sink (before host.js wires it, or a page without a host) a report went nowhere at all.
      // The console is the last place left, so the failure is never silent.
      if (!errorSink) { trace(context, message); }
    } catch (inner) {
      // Reporting must never throw a second error; the original goes to the console, where it is not lost.
      trace(context, message);
    }
    return { context: String(context || ""), message: message, text: opts.what ? opts.what : message };
  }

  /**
   * Wrap fn so a throw (or a rejected promise it returns) is reported through reportError under `context` and handed
   * to onError(report, err) so the caller can draw it in its card. The wrapped function never throws; it returns
   * fn's result, or undefined after a failure. Used for event handlers, timer bodies and promise callbacks.
   */
  function guard(context, fn, onError) {
    const fail = function (err) {
      const report = reportError(context, err);
      if (typeof onError === "function") {
        try { onError(report, err); } catch (inner) { /* drawing the failure must not throw a second failure */ }
      }
      return undefined;
    };
    return function () {
      try {
        const out = typeof fn === "function" ? fn.apply(this, arguments) : undefined;
        // A handler that returns a promise fails later, not here.
        return out && typeof out.then === "function" ? out.then(undefined, fail) : out;
      } catch (err) {
        return fail(err);
      }
    };
  }

  /**
   * A guard for a timer tick (setInterval / setTimeout body). Every failure is reported (the extension throttles
   * repeats), but the card is redrawn only when the failure text changed, so a tick that fails the same way every
   * few seconds does not rebuild its error line each time. anchor is a node or a function returning one (the card
   * to draw in); it may be null, in which case the failure is only reported.
   */
  function guardTick(context, fn, anchor) {
    let shown = "";
    // Fix (review): `shown` was never reset, so a tick that failed, recovered and then failed the same way again drew
    // nothing the second time (the card had been redrawn without the line, and the text matched the old one). A tick
    // that works clears it, so the next failure is drawn again; a promise result clears it when it resolves.
    const recovered = function () { shown = ""; };
    return guard(context, function () {
      const out = fn.apply(this, arguments);
      if (out && typeof out.then === "function") { return out.then(function (value) { recovered(); return value; }); }
      recovered();
      return out;
    }, function (report) {
      if (report.message === shown) { return; }
      shown = report.message;
      const node = typeof anchor === "function" ? anchor() : anchor;
      if (node) { showError(node, report); }
    });
  }

  /**
   * Draw a reported failure inside the card that holds `anchor` (the node of the action that failed), replacing an
   * earlier one, so the failure is where the person acted (style guide 7.11, never a top banner). report is what
   * reportError returned; options.line overrides the plain sentence of what failed. The fix line says what to do.
   * Returns the drawn node, or null when there is no page to draw on.
   */
  function showError(anchor, report, options) {
    try {
      if (!anchor || !root.document) { return null; }
      const opts = options || {};
      // The nearest card; else the anchor's own parent, so the line is never far from the control.
      // options.into draws straight into that node (a whole tab panel whose own script failed).
      let box = opts.into || null;
      for (let n = anchor; n && !box; n = n.parentNode) {
        if (n.classList && n.classList.contains("kit-card")) { box = n; }
      }
      box = box || anchor.parentNode || anchor;
      Array.prototype.slice.call(box.querySelectorAll(".kit-inline-error")).forEach(function (old) { old.remove(); });
      const reason = report && report.message ? report.message : t("kit.error.unknown");
      const node = el("div", { class: "kit-inline-error" }, [
        saveNote({ level: "problem", line: opts.line || t("kit.error.line", { reason: reason }) }),
        el("p", { class: "kit-muted", text: t("kit.error.fix") })
      ]);
      // A file or folder named in the failure is clickable like everywhere else.
      if (pathOpener) { linkPaths(node, pathOpener); }
      box.appendChild(node);
      return node;
    } catch (inner) {
      // Drawing must never throw a second error; the report already reached the extension, and the console says
      // the line could not be drawn (a failure that is neither drawn nor logged would be silent).
      trace("kit showError", String((inner && inner.message) || inner));
      return null;
    }
  }

  /**
   * The one fix for leftover texts on any screen (plans/overview_status_and_finish.md section 3): a way to the open
   * project's Status row, where Finish is. With a *locale*, the row's button works on that language alone. It only
   * opens a screen, so no run or approval holds it here; the row itself asks for those.
   */
  function finishLink(ctx, locale, name, lead) {
    return button({ label: locale ? t("kit.finish_language", { language: name || locale }) : t("kit.finish"), icon: "check-all",
      kind: lead ? "primary" : "secondary", busyOnClick: false,
      onClick: function () { ctx.command("saropaTranslate.openScreen", ["status", locale ? { locale: locale } : {}]); } });
  }

  root.SaropaKit = {
    finishLink: finishLink,
    guard: guard, guardTick: guardTick, listen: listen, showError: showError,
    setLinks: setLinks, linkPaths: linkPaths, pathToken: pathToken, setTargetOpener: setTargetOpener, plain: plain, enc: enc, aid: aid, anchor: anchor, showAnchor: showAnchor,
    level: level, status: status, statusFrame: statusFrame, saveNote: saveNote, flag: flag, setFlags: setFlags,
    menu: menu, closeMenus: closeMenus,
    el: el, append: append, svg: svg, names: names,
    icon: icon, spinner: spinner, button: button, copying: copying, copySent: copySent, primary: primary, iconButton: iconButton, explain: explain,
    setBusy: setBusy, clearBusy: clearBusy, optimistic: optimistic, optimisticUnchanged: optimisticUnchanged, settleOptimistic: settleOptimistic,
    chips: chips, filterChips: filterChips, roveInit: roveInit, roveKeys: roveKeys,
    groupedList: groupedList, fold: fold, more: more, settleMore: settleMore, setFolds: setFolds, closedWarningSections: closedWarningSections, closedSections: closedSections, openSection: openSection,
    // The same kept on/off choices, for a tab's own view switch that must hold after the panel is closed.
    foldChoice: foldChoice, rememberFold: rememberFold,
    skeleton: skeleton, firstCheck: firstCheck, holdFirstChecks: holdFirstChecks, headline: headline, failure: failure,
    fixButton: fixButton, tokenClick: tokenClick, undoLine: undoLine, causeProps: causeProps, unavailable: unavailable, approvalLine: approvalLine, setReadOnlyWhy: setReadOnlyWhy, withReadOnlyWhy: withReadOnlyWhy, allowButton: allowButton, withWhy: withWhy, settleWhy: settleWhy, empty: empty, stateView: stateView, stubTab: stubTab,
    confirmBar: confirmBar, runSlot: runSlot, confirmPlacer: confirmPlacer, count: count, ring: ring, bar: bar, settleMarkers: settleMarkers, about: about, rowMenu: rowMenu, tuck: tuck, screenMenu: screenMenu, worstWarning: worstWarning, reportError: reportError, setErrorSink: setErrorSink,
    number: number, pct: pct, tp: tp, pill: pill, clock: clock, relativeTime: relativeTime, relTime: relTime,
    refreshTimes: refreshTimes, elapsed: elapsed, duration: duration, runWorkMs: runWorkMs, runPace: runPace, toneIcon: toneIcon,
    reducedMotion: reducedMotion, nextFrame: nextFrame, later: later, setNow: setNow, now: now
  };
})(typeof window !== "undefined" ? window : globalThis);
