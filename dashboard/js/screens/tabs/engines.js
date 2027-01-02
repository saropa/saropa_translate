/*
 * Setup > Engine (plan 7.2 and 8; owner rulings of 2026-11-29). Draws the view model of
 * extension/src/screens/tabs/engines.ts:
 *
 *   1. the headline ("Engine ready" or "Setup is not finished" and the next unfinished step's button; the
 *      check time is the screen header's alone) over the numbered setup steps Ollama, Model, Translation files. "Ready to translate" is no
 *      step of its own: it is the headline's state. Each node has the shared status (color, border, icon,
 *      word), its current version and one sentence; a node with something to do takes the whole row
 *      and holds the exact command (selectable, Copy), the button that runs that same command, and
 *      Re-check when out of date;
 *   2. the upgrade card (a better measured model fits this PC) with Not Now, and the follow-ups after a
 *      default change (Go Back, Remove the old model, texts the old model made);
 *   3. four closed sections: Models, Start Ollama at sign-in, Online engines and keys (online services and
 *      NLLB for developers, one row each with its own status) and Folders and disk (model folder, program
 *      folder, unused files, about the model list). A closed section with a warning keeps its fix below
 *      its header. Ollama's status is on its step card only;
 *   4. the model table: version stated plainly, tag, size, build, date, fit, measured numbers ("not
 *      tested" in gray, never 0), license, in use; a "..." menu per row with what applies.
 *
 * W4 (engine/model split): this one file draws two screens. create("engine") is Setup > Engine (the runtime: the steps,
 * the llama.cpp status card, how each model runs, backup models and memory, sign-in start, keys, Folders and disk);
 * create("models") is the part of Setup > Models that comes from the model tools (model rows and sizes, the larger
 * model, the upgrade offer and its follow-ups, Model checks, Speed test and About the model list). benchmark.js
 * mounts the second one around its own compare cards. Nothing was removed: every section is drawn once, on one screen.
 *
 * Nothing here checks anything: the tab fills itself from the automatic checks. The only manual check
 * is Re-check on an out-of-date item (owner ruling). Exactly one primary button: the view's `primary`.
 *
 * Updates move only what changed: each part is keyed and redrawn only when its own data changed, so
 * one engine's new result never redraws another's row.
 */
(function (root) {
  "use strict";

  const kit = root.SaropaKit;
  const el = kit.el;
  // How long "Copied" stays on a Copy button before it reads "Copy" again.
  const COPIED_MS = 1600;

  // Style guide 5.2: a button inside a list row is drawn as text, never boxed. These buttons run ops, so they use the
  // text-action kind (a text look that is not a link); the literal kind is written at each call so the style guard sees it.

  /**
   * A gigabyte figure with one decimal. Fix (review): the figure came straight from the host and was formatted with
   * toFixed, which throws on a missing value and took the whole card down; a figure that is not a number says "?" instead.
   */
  function gb(value) {
    return typeof value === "number" && isFinite(value) ? value.toFixed(1) : "?";
  }

  /** JSON of a value, to tell whether a part's data changed since it was drawn. */
  function sig(value) {
    return JSON.stringify(value === undefined ? null : value);
  }

  /** True when two actions are the same step (the primary is drawn where it lives, once). */
  function same(a, b) {
    // The target counts too: "Open Folder" and "Open Overview" share the op "command" and have no args.
    const target = function (x) { return sig([x.args, x.command, x.commandArg, x.scrollTo, x.url]); };
    return Boolean(a && b) && a.op === b.op && target(a) === target(b);
  }

  /** The label of an action: its string with its params, then what the click does (style guide 7.4, 7.5). */
  function actionLabel(ctx, action) {
    return ctx.t(action.label, action.params || {});
  }

  /**
   * The label of an action inside a model's "..." menu, where it must name the model. Only Download differs: the
   * row's own button says "Download" beside the name, the menu item says which model.
   */
  function menuLabel(ctx, action) {
    if (action.op !== "download") { return actionLabel(ctx, action); }
    // The size is added only when the model list knows it.
    return ctx.t(action.params && action.params.size ? "engines.action.download_size" : "engines.action.download", action.params || {});
  }

  /** A button for an action: primary when it is the tab's one primary step, else secondary or a link. */
  function actionButton(ctx, view, action, kind) {
    const isPrimary = same(action, view.primary);
    const gateTitle = action.gate ? ctx.t("engines.gate." + action.gate) : null;
    return kit.button({
      label: actionLabel(ctx, action), kind: isPrimary ? "primary" : (kind || "secondary"), title: gateTitle,
      // Fix: a click that only scrolls or runs a VS Code command sends no state back, so its busy spinner never ended.
      busyOnClick: !(action.command || action.scrollTo || action.tab),
      icon: action.gate === "download" ? "cloud-download" : action.gate === "model" ? "play" : action.gate === "online" ? "globe" : null,
      onClick: function () {
        // A warning's inline fix may live outside this card: a host command, or the list further down.
        if (action.command) { ctx.command(action.command, action.commandArg); return; }
        if (action.scrollTo) { scrollToPart(action.scrollTo); return; }
        // W4: a step whose work moved to another screen opens it (Open Models); nothing is sent to the controller.
        if (action.tab) { ctx.send({ type: "switchTab", tab: action.tab }); return; }
        ctx.op(action.op, action.args || null);
      }
    });
  }

  /** Scroll to a part of the tab by name, opening the closed section that holds it. */
  function scrollToPart(name) {
    // Parts carry the class made in create().part(). Setup > Engine and Setup > Models both draw parts of this file and
    // both stay mounted, so the part of the screen that is shown is the one wanted (a hidden panel's part is skipped).
    const part = Array.prototype.slice.call((root.document.body || root.document).querySelectorAll(".engines-part-" + name)).filter(function (n) {
      for (let at = n; at; at = at.parentNode) { if (at.hidden && at.classList && at.classList.contains("screen-panel")) { return false; } }
      return true;
    })[0];
    if (!part) { return; }
    // The models, folders and about parts live in closed sections: a link to them must show them.
    for (let at = part.parentNode; at; at = at.parentNode) {
      if (at.engineReveal) { at.engineReveal(); }
    }
    if (part.scrollIntoView) { part.scrollIntoView({ block: "start" }); }
  }

  /** Write text to the clipboard; *failed* runs where there is no clipboard or the webview refuses it. */
  function copyText(text, done, failed) {
    const clip = root.navigator && root.navigator.clipboard;
    if (clip && typeof clip.writeText === "function") {
      // A rejected or throwing clipboard is reported, then handled as a refused copy (the text is selected instead).
      const refused = function (err) { kit.reportError("engines: copy to the clipboard", err); failed(err); };
      try {
        clip.writeText(text).then(done, refused);
      } catch (err) {
        refused(err);
      }
    } else {
      failed();
    }
  }

  /**
   * A command line a person can select, with Copy. The text is selectable as plain code; Copy uses the
   * clipboard and says "Copied" briefly; where the clipboard is refused, the text is selected instead.
   */
  function commandBox(ctx, line) {
    const code = el("code", { class: "engines-command-text", text: line });
    const copy = kit.button({ label: ctx.t("engines.copy"), icon: "copy", busyOnClick: false, ariaLabel: ctx.t("engines.copy_aria", { command: line }),
      onClick: function () {
        const done = function () {
          copy.querySelector(".btn-label").textContent = ctx.t("engines.copied");
          kit.later(COPIED_MS, function () { copy.querySelector(".btn-label").textContent = ctx.t("engines.copy"); });
        };
        const select = function () {
          // No clipboard (refused in this webview): select the text so Ctrl+C copies it.
          const doc = root.document;
          if (doc.createRange && root.getSelection) {
            const range = doc.createRange();
            range.selectNodeContents(code);
            const selection = root.getSelection();
            selection.removeAllRanges();
            selection.addRange(range);
          }
        };
        copyText(line, done, select);
      } });
    return el("div", { class: "engines-command" }, [code, copy]);
  }

  /**
   * The place inside a card where its run bar (progress, failure, result, Open Log) and its inline
   * confirmation appear: next to the button that was clicked, never in a banner at the top of the
   * screen. The frame moves the run bar into the slot with the same data-anchor (frame.placeRun).
   */
  function slot(anchor) {
    return el("div", { class: "run-slot engines-slot", dataset: { anchor: anchor } });
  }

  /** True while the open confirmation belongs to this card: its button is replaced by the question. */
  function confirming(view, anchor) {
    return Boolean(view.confirm && view.confirm.anchor === anchor);
  }

  /** A link that opens a page in the browser (VS Code opens https links from a webview outside it). */
  function pageLink(ctx, label, url) {
    return el("a", { class: "engines-link", href: url, title: url }, [kit.icon("link-external"), el("span", { text: ctx.t(label) })]);
  }

  /** The primary step that opens a page: a link with the primary button's look (a webview opens pages only from links). */
  function primaryLink(ctx, action) {
    return el("a", { class: "btn btn-primary engines-primary-link", href: action.url, title: action.url },
      [kit.icon("link-external"), el("span", { class: "btn-label", text: actionLabel(ctx, action) })]);
  }

  /** The status badge of a level, with "waiting" as a neutral word (a step before it is broken). */
  function levelBadge(ctx, level, word) {
    if (level === "waiting") {
      return el("span", { class: "kit-status engines-waiting" }, [kit.icon("circle-outline"), el("span", { class: "kit-status-word", text: ctx.t(word) })]);
    }
    return kit.status({ level: level, word: word ? ctx.t(word) : undefined }).node;
  }

  // ------------------------------------------------------------------ the flowchart

  /** The out-of-date block: the sentence, the command with Copy, the run button, Re-check. */
  function outdatedBlock(ctx, view, o, asking) {
    return el("div", { class: "engines-outdated", role: "group", "aria-label": ctx.t(o.text, o.params) }, [
      el("p", { class: "engines-outdated-text" }, [kit.icon("arrow-circle-up"), el("span", { text: ctx.t(o.text, o.params) })]),
      o.command ? commandBox(ctx, o.command) : null,
      asking ? null : el("div", { class: "kit-actions" }, [
        // The primary run button is drawn once, in the headline above the steps.
        o.run && !same(o.run, view.primary) ? actionButton(ctx, view, o.run) : null,
        o.url ? pageLink(ctx, "engines.action.get_ollama", o.url) : null,
        actionButton(ctx, view, o.recheck)
      ])
    ]);
  }

  /** True when a step has something to do: an out-of-date block, a next step or a page to open. */
  function hasStep(node) {
    return node.level !== "waiting" && Boolean(node.outdated || node.next || node.link || node.clear);
  }

  /** A date as "Nov 2, 2026" in the screen's language; null for a missing or unreadable date. */
  function shortDate(iso) {
    const ms = iso ? Date.parse(iso) : NaN;
    if (isNaN(ms)) { return null; }
    return new Date(ms).toLocaleDateString(root.document.documentElement.getAttribute("lang") || "en", { month: "short", day: "numeric", year: "numeric" });
  }

  /**
   * The Model step's facts under the version: tag and size, then installed date and build (owner ruling:
   * the model version is critical, so the step states everything that tells two builds apart).
   */
  function modelFacts(ctx, m, hasName) {
    const date = shortDate(m.installedDate);
    // The heading already names the model in words, so the raw tag is shown only when there is no
    // human name to show (each fact once per card).
    const first = [hasName ? null : m.tag, m.size].filter(Boolean).join(" · ");
    const second = [date ? ctx.t("engines.node.installed", { date: date }) : null,
      m.build ? ctx.t("engines.table.build", { build: m.build.slice(0, 12) }) : null].filter(Boolean).join(" · ");
    // Monospace is for the raw tag only. Fix: the size alone ("6.6 GB") was set in the code font too, a third
    // type style in one card.
    return [first ? el("p", { class: kit.names("engines-node-fact", !hasName && "engines-tag"), text: first }) : null,
      second ? el("p", { class: "engines-node-fact", text: second }) : null];
  }

  /**
   * What a node has to do: the out-of-date block (sentence, command with Copy, run button, Re-check),
   * or the next step's command and button.
   */
  function stepBody(ctx, view, node) {
    // While this card's confirmation is open the question takes the button's place (in the slot below).
    const asking = confirming(view, node.id);
    if (node.outdated) { return [outdatedBlock(ctx, view, node.outdated, asking)]; }
    // A plain next step: its command (when it runs one) above the button, so the user sees what runs.
    return [node.command && node.next ? commandBox(ctx, node.command) : null,
      asking ? null : el("div", { class: "kit-actions" }, [
        // The tab's primary step is drawn once, in the headline; the step keeps its command and other controls.
        node.next && !same(node.next, view.primary) ? actionButton(ctx, view, node.next) : null,
        // A page link promoted to the headline is drawn there only.
        node.link && !(view.primary && view.primary.url === node.link.url) ? pageLink(ctx, node.link.label, node.link.url) : null,
        // The inline control of a warning that has no step of its own; drawn in the headline when it is the primary.
        node.clear && !same(node.clear, view.primary) ? actionButton(ctx, view, node.clear, "secondary") : null
      ])];
  }

  /** The node's one sentence, or nothing when it has none or its text is empty (the badge or title already says it). */
  function detailLine(ctx, node) {
    if (!node.detail) { return null; }
    const params = translateParams(ctx, node.params);
    // The Files "found" sentence counts languages, so it takes the plural form (one/other); "1 languages"
    // was ungrammatical. Every other detail keeps its single string.
    const counted = node.detail === "engines.node.files.found_detail" && node.params && typeof node.params.languages === "number";
    const text = counted ? kit.tp(node.detail, node.params.languages, params) : ctx.t(node.detail, params);
    return text ? el("p", { class: "engines-node-detail", text: text }) : null;
  }

  /**
   * What the step's own failed check said, in this card: the check's plain sentence (what failed, why, what to do), the
   * named cause's reason and fix, and Open Log for the failure log. Fix: the card said "The Translate tab shows why"
   * and no tab did, so the failure now lives where it happened. Null for a step with no failure, or one still waiting.
   */
  function hasFailureText(node) {
    const f = node.failure;
    return Boolean(f && node.level !== "waiting" && (f.line || (f.cause && f.cause.line)));
  }

  function failureLines(ctx, node) {
    const f = node.failure;
    if (!f || node.level === "waiting") { return []; }
    const cause = f.cause || {};
    // A named cause words the failure better than the check's general line; either way each fact appears once.
    const said = cause.line || f.line;
    return [
      said ? el("p", { class: "engines-node-detail", role: "alert", text: said }) : null,
      cause.reason ? el("p", { class: "kit-muted engines-node-fact", text: cause.reason }) : null,
      cause.fix ? el("p", { class: "kit-muted engines-node-fact", text: cause.fix }) : null,
      // The log is a button that opens the file (clickable path, style guide 4); it is only offered when a log was written.
      f.logRef ? el("div", { class: "kit-actions" }, [kit.button({ copyPath: true, label: ctx.t("kit.run.open_log"), kind: "secondary", icon: "go-to-file",
        busyOnClick: false, onClick: function () { ctx.openRef(f.logRef); } })]) : null
    ];
  }

  /**
   * "Last successful check 5 min ago" with Check Again, only for a step whose own check failed. A time that
   * merely trails the header matters to nobody (checks run by themselves when something changes), so the
   * header's "Checked" is the screen's only check time. A failed engine check draws no line here either: the
   * failure card above the steps already says when the last good result was.
   */
  function staleLine(ctx, view, node) {
    const again = node.recheckCard;
    const engineCheck = Boolean(again && again.args && again.args.kind === "engines");
    if (!node.checkFailed || (view.error && engineCheck)) { return null; }
    // With no readable last good time there is nothing true to claim.
    if (isNaN(node.checkedAt ? Date.parse(node.checkedAt) : NaN)) { return null; }
    const kids = [el("p", { class: "kit-muted engines-node-fact" }, kit.relTime(node.checkedAt, "engines.node.last_good"))];
    // The button is offered only with the line it clears; kit.button shows the usual busy spinner on click
    // and the card is redrawn with a fresh state when the check ends. A step that already offers a re-check
    // (its own control, or the out-of-date block) gets no second "Check Again".
    const offered = Boolean(node.outdated) || Boolean(node.clear && node.clear.op === "recheckCard");
    if (again && !offered) {
      kids.push(el("div", { class: "kit-actions" }, [kit.button({ label: ctx.t(again.label), kind: "secondary",
        onClick: function () { ctx.op(again.op, again.args || null); } })]));
    }
    return el("div", { class: "engines-node-stale" }, kids);
  }

  /**
   * One node of the setup chain: number and title, the status on its own line, the version in body text, one
   * short sentence, then what to do about it. Fix: the step was repeated in a second panel under the
   * chart, so one problem showed twice. A node with a step takes the whole row instead, which keeps a
   * long command readable without making one narrow node much taller than the others.
   */
  function flowNode(ctx, view, node) {
    // Why a confirmed Start Ollama started nothing (another run was under way): said in its own step.
    const refused = node.note ? el("p", { class: "kit-muted engines-node-fact", role: "status", text: node.note }) : null;
    const title = ctx.t("engines.node." + node.id + ".title");
    const step = hasStep(node);
    const body = [
      el("div", { class: "engines-node-head" }, [el("h3", { class: "engines-node-title", text: title }), levelBadge(ctx, node.level, node.word)]),
      node.version ? el("p", { class: "engines-node-version", text: node.version }) : null,
      // Scope label: the Translation files step is about the open project's text, while the screen is machine-wide.
      // Drawn only when the host sent a project name (a project is open); other steps are PC-wide and get none.
      node.projectName ? el("p", { class: "kit-muted engines-node-scope", text: ctx.t("engines.node.files.scope", { name: node.projectName }) }) : null,
      node.model ? modelFacts(ctx, node.model, Boolean(node.version) && node.version !== node.model.tag) : null,
      // An out-of-date block states the same fact with both versions, so the short sentence is left out.
      // A sentence that is empty restates the badge or heading (each fact once per card), so no line is drawn.
      step && node.outdated ? null : (hasFailureText(node) && node.word === "engines.node.files.failed" ? null : detailLine(ctx, node)),
      // The step's own failure replaces its fixed sentence: it names the real cause instead of a generic line.
      ...failureLines(ctx, node),
      staleLine(ctx, view, node)
    // main also hangs the inline-slot placeholder under the ollama and models cards; keep it with dedup's detail line.
    ].concat(step ? stepBody(ctx, view, node) : [], node.id === "ollama" || node.id === "models"
      ? [refused, node.id === "models" ? tooOldIn(ctx, view, "models", confirming(view, "models"), node.level === "attention" || node.level === "problem") : null,
        node.id === "models" ? llamaKeptIn(ctx, view, "models", node.level === "attention" || node.level === "problem") : null, slot(node.id)] : []);
    const card = el("li", { class: kit.names("engines-node", step && "has-step"), dataset: { id: node.id, anchor: "step-" + node.id } }, body);
    if (node.level !== "waiting") { kit.statusFrame(card, node.level); } else { card.classList.add("is-waiting"); }
    return card;
  }

  /** A language code as its name in the screen's language ("en" -> "English"); the code when unknown. */
  function languageName(code) {
    try {
      const lang = root.document.documentElement.getAttribute("lang") || "en";
      return new Intl.DisplayNames([lang], { type: "language" }).of(String(code).replace("_", "-")) || code;
    } catch (_err) {
      // A tag Intl does not know is shown as written.
      return code;
    }
  }

  /**
   * Params whose value is itself a string key (the kind of translation files) are translated first; the
   * source language is shown by name (visual pass 1: "the source is en" used the code).
   */
  function translateParams(ctx, params) {
    const out = {};
    Object.keys(params || {}).forEach(function (name) {
      const value = params[name];
      if (name === "source" && typeof value === "string" && value) {
        out[name] = languageName(value);
        return;
      }
      out[name] = typeof value === "string" && value.indexOf("engines.") === 0 ? ctx.t(value) : (typeof value === "number" ? kit.number(value) : value);
    });
    return out;
  }

  /**
   * The severity the setup chart itself can clear: its own steps. An upgrade offer is optional information
   * and a low disk is left out on purpose (its warning and its fix live together under the Models header).
   */
  function chainLevel(view) {
    if (view.flow.some(function (n) { return n.level === "problem"; })) { return "problem"; }
    return view.flow.some(function (n) { return n.level === "attention"; }) ? "attention" : "ok";
  }

  /** The steps drawn as rows: "Ready to translate" is the headline's state, not a step. */
  function stepNodes(view) {
    return view.flow.filter(function (n) { return n.id !== "ready"; });
  }

  /**
   * W4: the Model step on Setup > Engine states where the model stands in one line and says where it is chosen: its
   * own buttons (Download, Update, the upgrade offer's step) moved to Setup > Models, so the step offers Open Models
   * instead. A primary action that belonged to that step is Open Models too, so the headline never points at a button
   * this screen no longer draws. The other steps are unchanged.
   */
  function engineView(view) {
    const open = { label: "engines.models.open", tab: "benchmark" };
    let primary = view.primary;
    const flow = view.flow.map(function (n) {
      if (n.id !== "models") { return n; }
      if (primary && (same(n.next, primary) || same(n.clear, primary) || Boolean(n.outdated && same(n.outdated.run, primary)))) { primary = open; }
      return Object.assign({}, n, { next: open, command: null, outdated: null, clear: null, link: null });
    });
    const next = Object.assign({}, view, { flow: flow, primary: primary });
    // A primary that only the moved cards drew (the upgrade offer's step) has no home here: without it the headline
    // can lead on to Open Translate when every step is done.
    if (!headlinePrimary(next)) { next.primary = null; }
    return next;
  }

  /**
   * The one-line Engine status shown on Setup > Models (W4): green "Engine ready", else the first runtime problem in
   * words, with the link that opens Setup > Engine at the card that warns. A runtime problem keeps the same fix as on
   * Engine (Open Engine lands on its button), so the warning is never without one.
   */
  function engineLine(ctx, d) {
    const text = d.key ? ctx.t(d.key, translateParams(ctx, d.params)) : ctx.t("engines.line.ready");
    const level = warns(d.level) ? d.level : "ok";
    // A navigation button (nothing runs): gray with the arrow, never blue, since Compare is this screen's one primary.
    const open = kit.button({ label: ctx.t("engines.line.open_engine"), kind: "secondary", icon: "arrow-right", busyOnClick: false,
      onClick: function () { ctx.send({ type: "switchTab", tab: "engines" }); } });
    return kit.statusFrame(el("div", { class: "engines-engine-line", role: warns(level) ? "alert" : "status" },
      [kit.status({ level: level, compact: true }).node, el("span", { text: text }), open]), level);
  }

  /** What the Engine status line says: the first runtime step or llama.cpp fact that needs the person, else ready. */
  function engineLineData(view) {
    const ollama = view.flow.filter(function (n) { return n.id === "ollama"; })[0] || null;
    if (ollama && warns(ollama.level)) {
      // A step with no sentence of its own is named by its status word (never an empty line).
      return { level: ollama.level, key: ollama.detail || ollama.word || "engines.line.problem", params: ollama.params || null };
    }
    const fact = view.llamaStatus ? view.llamaStatus.facts.filter(function (f) { return warns(f.level); })[0] : null;
    if (fact) { return { level: fact.level, key: fact.key, params: fact.params || null }; }
    return { level: "ok", key: null, params: null };
  }

  /** True when the tab's primary action belongs to a setup step, so the headline draws it. */
  function headlinePrimary(view) {
    if (!view.primary) { return false; }
    return stepNodes(view).some(function (n) {
      // A step's clearing control or page link is the primary when the step has nothing to run.
      return n.level !== "waiting" && (same(n.next, view.primary) || same(n.clear, view.primary)
        || Boolean(n.link && view.primary.url === n.link.url) || Boolean(n.outdated && same(n.outdated.run, view.primary)));
    });
  }

  /**
   * The headline: "Engine ready" or "Setup is not finished" with the status icon and the next unfinished
   * step's button, so the first line of the tab says whether setup is done and what to do next. The check
   * time is left to the screen header (it stood twice, one line apart).
   */
  function flowHead(ctx, view) {
    const failed = view.status === "failed";
    const ready = view.flow.filter(function (n) { return n.id === "ready"; })[0] || null;
    const checking = !view.blocked && Boolean(ready) && ready.level === "checking";
    // Fix: the badge followed the tab's status, which also turns yellow for a low disk. That warning's
    // fix sits under "Folders and disk", so the headline showed a warning with no control. The headline
    // now reports only what its own steps can clear.
    const level = failed ? "problem" : checking ? "checking" : chainLevel(view);
    // Two verdicts only (finished or not); the badge beside it carries the severity.
    const title = ctx.t(failed ? "engines.flow.failed" : view.blocked ? "engines.flow.problem" : checking ? "engines.flow.checking" : "engines.flow.ready");
    const button = headlinePrimary(view);
    // With every step done the headline's primary leads on to translating. W10 (UX redesign 7.6): it opened Setup >
    // Languages ("Choose Languages"), another setup page, not the work; it now opens the Translate home, which shows
    // any step still missing (no language chosen included) with its fix in place of its button. Only when ready (not
    // blocked, failed or checking) and no setup step holds the primary, so the tab never shows two; an open
    // question's bar is the primary then.
    const done = !button && !view.blocked && !failed && !checking && Boolean(ready) && !view.primary && !view.confirm;
    const next = done ? kit.primary(ctx.t("engines.flow.open_translate"), function () {
      ctx.command("saropaTranslate.openScreen", "translate");
    }, { icon: "arrow-right", busyOnClick: false }) : null;
    return el("div", { class: "engines-flow-head" }, [
      // Compact: the title already says the verdict, so the badge is the icon alone ("Engine ready OK" said it twice).
      el("h2", { class: "engines-section-title engines-headline" }, [el("span", { text: title }), failed ? null : kit.status({ level: level, compact: true }).node]),
      // With no button to press, the Ready step's sentence says what to do next ("Fix this step first: ...").
      !button && ready && !checking && !failed ? detailLine(ctx, ready) : null,
      button ? el("div", { class: "kit-actions" }, [view.primary.url ? primaryLink(ctx, view.primary) : actionButton(ctx, view, view.primary)]) : null,
      next ? el("div", { class: "kit-actions" }, next) : null,
      slot("flow")
    ]);
  }

  /**
   * The first check's placeholder in the tab's own shape: the three setup steps, each "Checking". The
   * kit's gray skeleton rows were nearly invisible in dark themes (visual pass 1) and did not show
   * the chart that is coming; these steps carry their names, so the user sees the chain at once.
   */
  function flowPlaceholder(ctx) {
    const ids = ["ollama", "models", "files"];
    return el("ol", { class: "engines-flow engines-flow-first", "aria-hidden": "true" }, ids.map(function (id) {
      return kit.statusFrame(el("li", { class: "engines-node" }, [
        el("div", { class: "engines-node-head" }, [el("h3", { class: "engines-node-title", text: ctx.t("engines.node." + id + ".title") }),
          kit.status({ level: "checking" }).node])]), "checking");
    }));
  }

  /** The first-check block: the kit's words and spinner, with the three steps in place of gray rows. */
  function firstCheckView(ctx) {
    const block = kit.firstCheck("list", ctx.frame() && ctx.frame().rechecking);
    block.node.classList.add("engines-first");
    block.node.appendChild(flowPlaceholder(ctx));
    return block;
  }

  // ------------------------------------------------------------------ the upgrade card

  /** A measured share for a sentence: "65%", or the gray "not tested" (never 0). */
  function share(ctx, value) {
    return value === null || value === undefined ? ctx.t("engines.not_tested") : kit.pct(value);
  }

  /**
   * A download Ollama refused as too old, in the card it was clicked in: the refusal, then what the newer-Ollama
   * lookup (run by itself after the refusal) found, with its fix: Update Ollama, the download page, or Look Again
   * (style guide 7.11). While the lookup runs, the run bar in this card's slot shows its progress, so no sentence
   * here repeats it. Drawn as a plain group inside the card, never a box of its own (one container, one signal).
   */
  function tooOldBlock(ctx, view, b, asking, marked) {
    const title = ctx.t("engines.too_old.title", { version: b.version });
    const fixes = [];
    // Update Ollama runs the same command as the Ollama step's own Update button, which is the tab's one primary
    // (headline) once the status has read the lookup; drawn here as a secondary button so the tab keeps one primary.
    if (b.update) { fixes.push(actionButton(ctx, view, b.update)); }
    if (b.url) { fixes.push(pageLink(ctx, "engines.action.get_ollama", b.url)); }
    if (b.again) { fixes.push(actionButton(ctx, view, b.again)); }
    return el("div", { class: "engines-baseline engines-too-old", role: "group", "aria-label": title }, [
      // Inside a card already framed as a warning, a second warning icon would nest markers (one per status).
      el("p", { class: "engines-baseline-title" }, [marked ? null : kit.icon("warning"), el("span", { text: title })]),
      // Ollama's own words (with the versions), as the cause words them.
      el("p", { class: "kit-muted", text: b.line }),
      b.help ? el("p", { role: "status", text: ctx.t(b.help, b.params || {}) }) : null,
      // While this card's question is open the question takes the buttons' place (in the slot below).
      asking || !fixes.length ? null : el("div", { class: "kit-actions" }, fixes)
    ]);
  }

  /** The too-old block when it belongs to the card *anchor*, else null. */
  function tooOldIn(ctx, view, anchor, asking, marked) {
    return view.tooOld && view.tooOld.anchor === anchor ? tooOldBlock(ctx, view, view.tooOld, asking, marked) : null;
  }

  /**
   * A default that was saved while the llama.cpp model could not be turned off, in the card the click was made in
   * (*anchor*), else null: what failed, why, what to do, Try Again and Open Log (style guide 7.11 and 7.15).
   * *marked*: the card already carries a warning icon, so no second one is drawn.
   */
  function llamaKeptIn(ctx, view, anchor, marked) {
    const k = view.llamaKept;
    if (!k || k.anchor !== anchor) { return null; }
    const title = ctx.t("engines.llama_kept.title");
    const fixes = [actionButton(ctx, view, k.retry)];
    // The log is offered only when one was written.
    if (k.logRef) {
      fixes.push(kit.button({ copyPath: true, label: ctx.t("kit.run.open_log"), kind: "secondary", icon: "go-to-file", busyOnClick: false,
        onClick: function () { ctx.openRef(k.logRef); } }));
    }
    return el("div", { class: "engines-baseline engines-too-old", role: "group", "aria-label": title }, [
      el("p", { class: "engines-baseline-title" }, [marked ? null : kit.icon("warning"), el("span", { text: title })]),
      el("p", { role: "status", text: ctx.t("engines.llama_kept.what", { version: k.version }) }),
      // The tool's own words say why.
      el("p", { class: "kit-muted", text: k.reason }),
      el("p", { text: ctx.t(k.logRef ? "engines.llama_kept.help" : "engines.llama_kept.help_no_log") }),
      el("div", { class: "kit-actions" }, fixes)
    ]);
  }

  /** The upgrade card: current and suggested side by side, measured numbers, one step, Not Now (plan 8). */
  function upgradeCard(ctx, view, card, asking) {
    const pair = el("div", { class: "engines-upgrade-pair" }, [
      el("div", { class: "engines-upgrade-model" }, [el("span", { class: "engines-small", text: ctx.t("engines.upgrade.current") }),
        el("strong", { text: card.current.version }), el("span", { class: "engines-tag", text: card.current.tag })]),
      kit.icon("arrow-right", { class: "engines-upgrade-arrow" }),
      el("div", { class: "engines-upgrade-model" }, [el("span", { class: "engines-small", text: ctx.t("engines.upgrade.suggested") }),
        el("strong", { text: card.suggested.version }), el("span", { class: "engines-tag", text: card.suggested.tag })])
    ]);
    const facts = [];
    if (card.numbers) {
      facts.push(el("p", { text: ctx.t("engines.upgrade.numbers", {
        suggested: share(ctx, card.numbers.suggested), current: share(ctx, card.numbers.current),
        sample: kit.number(card.numbers.sample) }) }));
    }
    if (card.suggested.installed === false && card.suggested.sizeText) {
      facts.push(el("p", { text: ctx.t("engines.upgrade.download_size", { size: card.suggested.sizeText }) }));
    } else if (card.suggested.installed) {
      facts.push(el("p", { text: ctx.t("engines.upgrade.installed") }));
    }
    if (card.trial) {
      facts.push(el("p", { text: ctx.t("engines.upgrade.trial", { new: kit.number(card.trial.newPassed), old: kit.number(card.trial.oldPassed),
        total: kit.number(card.trial.total), version: card.suggested.version, current: card.current.version }) }));
    }
    const node = el("section", { class: "kit-card engines-upgrade", "aria-label": ctx.t("engines.upgrade.title") }, [
      // Fix: this carried a yellow "Upgrade" warning badge, but a better model is an optional offer, not a
      // problem. The sparkle and the title already say it, so no status badge repeats it.
      el("h2", { class: "kit-headline-title" }, [kit.icon("sparkle"), el("span", { text: ctx.t("engines.upgrade.title") })]),
      pair,
      facts,
      card.command ? commandBox(ctx, card.command) : null,
      tooOldIn(ctx, view, "upgrade", asking),
      llamaKeptIn(ctx, view, "upgrade"),
      // While the card's confirmation is open the question takes the buttons' place (in the slot below).
      asking ? null : el("div", { class: "kit-actions" }, [
        actionButton(ctx, view, card.step),
        kit.button({ label: ctx.t("engines.action.not_now"), kind: "secondary", busyOnClick: false,
          onClick: function () { ctx.op("notNow", { tag: card.suggested.tag }); } })
      ]),
      slot("upgrade")
    ]);
    // Neutral frame, not the yellow warning one: the offer has a primary action but nothing is wrong.
    return kit.statusFrame(node, "neutral");
  }

  /**
   * The notice after a one-click Make Default: what is now the default, with Undo (back to the previous
   * default) and Dismiss. Drawn in its own green frame inside the tab, never a modal or a top banner.
   */
  function defaultChanged(ctx, view, c) {
    const actions = [];
    // The view is passed so actionButton can tell whether a step is the tab's primary (neither is).
    if (c.undo) { actions.push(actionButton(ctx, view, c.undo)); }
    actions.push(actionButton(ctx, view, c.dismiss));
    const node = el("div", { class: "engines-default-changed" }, [
      el("p", { role: "status", text: ctx.t("engines.default_changed", { version: c.version }) }),
      el("div", { class: "kit-actions" }, actions)
    ]);
    return kit.statusFrame(node, "ok");
  }

  /** The cards below the top of the page that hold their own default-change notice (the model table and the larger model's card). */
  // "top" is Setup > Models' "Translating with" line, which draws its own notice (benchmark.js).
  const CHANGED_IN_CARD = ["table", "llamacppOllama", "top"];

  /**
   * The default-change notice when the click was made in the card *anchor*, else null. Fix: the notice was drawn only in
   * the top part of the page, so a click on a row of the model table, far below, showed nothing beside the button and
   * the click read as "does nothing". The card of the click now holds it, with its Undo and Dismiss.
   */
  function changedIn(ctx, view, anchor) {
    const c = view.defaultChange;
    return c && c.anchor === anchor ? defaultChanged(ctx, view, c) : null;
  }

  /** The notice for the top part of the page: only one whose click was not made in a card of its own (see CHANGED_IN_CARD). */
  function changedAtTop(c) {
    return c && CHANGED_IN_CARD.indexOf(c.anchor) < 0 ? c : null;
  }

  /** After a default change: Go Back, Remove the old model, and how many texts the old model made. */
  function followUps(ctx, view, f) {
    // The slot comes first: a Go Back or Remove run reports here, inside the opened section.
    const parts = [slot("follow")];
    if (f.oldTexts) {
      parts.push(el("p", {}, [el("span", { text: kit.tp("engines.follow.old_texts", f.oldTexts) }), " ",
        kit.button({ label: ctx.t("engines.follow.open_review"), kind: "link", busyOnClick: false,
          // Fix: with no target the command opened Check > Overview, not Review.
          onClick: function () { ctx.command("saropaTranslate.openScreen", "review"); } })]));
    }
    // Fix: the Go Back button said only "Go Back to X". This sentence says what is the default now, why a way back
    // exists (a Make Default replaced the earlier model) and what the one button does, in the same card.
    if (f.goBack && f.goBackWhy) {
      parts.push(el("p", { class: "engines-go-back-why", text: ctx.t(f.goBackWhy.auto ? "engines.follow.go_back_why_auto" : "engines.follow.go_back_why",
        { current: f.goBackWhy.current, previous: f.goBackWhy.previous }) }));
    }
    const actions = [];
    if (f.goBack) { actions.push(actionButton(ctx, view, f.goBack)); }
    f.remove.forEach(function (r) {
      actions.push(el("span", { class: "engines-remove" }, [actionButton(ctx, view, r.action),
        r.endsGoBack ? el("span", { class: "engines-small", text: ctx.t("engines.follow.ends_go_back") }) : null]));
    });
    if (actions.length) { parts.push(el("div", { class: "kit-actions" }, actions)); }
    // Secondary (nothing here is needed for setup to work), so it starts closed with its action count.
    const fold = kit.fold({ id: "engines.follow", title: ctx.t("engines.follow.title"), count: actions.length, countLabel: kit.tp("engines.count.followups", actions.length),
      class: "engines-follow", children: parts });
    // A question or run bar in the fold's slot opens it (placeConfirm asks every card around the question to show itself),
    // so a Go Back or Remove question is never hidden inside the closed fold it was asked from.
    fold.node.engineReveal = function () { fold.reveal(); };
    return fold.node;
  }

  // ------------------------------------------------------------------ engines

  /** The inline key field of an online service row: a password field that is cleared once sent. */
  function keyControls(ctx, row) {
    const engine = row.id.slice(4);
    const input = el("input", { type: "password", class: "engines-key-input", autocomplete: "off", spellcheck: "false",
      "aria-label": ctx.t("engines.key.field", { service: engine }), placeholder: ctx.t("engines.key.placeholder") });
    const empty = el("p", { class: "kit-muted engines-key-empty", role: "alert", hidden: true, text: ctx.t("engines.key.empty") });
    // Busy is set by hand: an empty field sends nothing, so no new state would ever end an automatic spinner.
    const store = kit.button({ label: ctx.t("engines.action.key_set"), busyOnClick: false, onClick: function () {
      const value = input.value;
      // Fix: an empty field only redrew the tab, so the click looked ignored.
      empty.hidden = Boolean(String(value || "").trim());
      if (!empty.hidden) { input.focus(); return; }
      // The field is emptied at once: the key must not stay in the page.
      input.value = "";
      kit.setBusy(store, true);
      ctx.op("keySet", { engine: engine, key: value });
    } });
    // Typing answers the line, so it goes.
    kit.listen(input, "input", "engines keyControls: input input", function () { empty.hidden = true; });
    const form = el("div", { class: "engines-key", hidden: true }, [input, store, empty]);
    const open = kit.button({ label: ctx.t("engines.action.key_open"), kind: "secondary", busyOnClick: false,
      onClick: function () { form.hidden = !form.hidden; if (!form.hidden) { input.focus(); } } });
    return el("div", { class: "engines-key-actions" }, [
      el("div", { class: "kit-actions" }, [open, row.key.canDelete ? kit.button({ label: ctx.t("engines.action.key_delete"), kind: "secondary", busyOnClick: false,
        onClick: function () { ctx.op("keyDelete", { engine: engine }); } }) : null]),
      form]);
  }

  /** One engine row's content. */
  function engineContent(ctx, row) {
    const name = row.id === "services" ? ctx.t("engines.engine.services") : row.id.indexOf("key:") === 0 ? ctx.t("engines.engine.service_name", { service: row.name }) : row.name;
    // The version fact, once per row (owner ruling): a row with a model variant shows it as its title, like
    // a Qwen row shows its version, with the revision beside it as the small tag; the name is not repeated.
    const title = row.variant || name;
    return el("div", { class: "engines-engine" }, [
      el("div", { class: "engines-model-name" }, [el("strong", { text: title }),
        row.revision ? el("span", { class: "engines-tag", text: ctx.t("engines.engine.revision", { revision: row.revision }) }) : null]),
      row.versionNote ? el("span", { class: "engines-small", text: ctx.t(row.versionNote) }) : null,
      el("span", { class: "engines-engine-detail", text: ctx.t(row.detail, row.params || {}) }),
      // A neutral row without a badge says its state in words here, so "Not in use" is never silent.
      row.level ? null : el("span", { class: "engines-small", text: ctx.t(row.word) }),
      // The folder is named once, here; the picker only stores a path.
      row.folder ? el("span", { class: "engines-small engines-engine-folder", text: ctx.t("engines.engine.folder", { path: row.folder }) }) : null,
      row.devOnly ? el("span", { class: "engines-small", text: ctx.t("engines.engine.dev_only") }) : null,
      row.pickFolder ? el("div", { class: "kit-actions" }, [kit.button({ label: ctx.t("engines.action.nllb_folder"), kind: "secondary", busyOnClick: false,
        onClick: function () { ctx.op("nllbFolder", {}); } })]) : null,
      // Fix: the result of Set Model Folder was only a colored edge, so color alone carried the status.
      // The level's icon now stands before the words (the edge, the icon and the line say it together).
      row.note ? el("span", { class: kit.names("engines-small", "engines-engine-note", "level-" + row.note.level), role: "status" },
        [kit.icon(row.note.level === "problem" ? "error" : row.note.level === "attention" ? "warning" : row.note.level === "ok" ? "pass" : "info"),
          el("span", { text: " " + row.note.line })]) : null,
      row.key ? keyControls(ctx, row) : null,
      // Inline actions of the row besides the folder picker (a legacy engine: hide it); each ends in a visible redraw.
      row.actions && row.actions.length ? el("div", { class: "kit-actions" }, row.actions.map(function (a) {
        return kit.button({ label: ctx.t(a.label), kind: "secondary", busyOnClick: false, onClick: function () { ctx.op(a.op, a.args || null); } });
      })) : null
    ]);
  }

  // ------------------------------------------------------------------ settings beside the models

  /**
   * A setting's name with its Explain toggle (kit.explain), which opens the catalog's explanation inline
   * under it (settings UI plan 4.7 item 2). The suffix keeps the ids apart when one setting is drawn per model.
   */
  function settingName(ctx, s) {
    const aboutId = "engines-about-" + s.id.replace(/[^A-Za-z0-9_-]/g, "_") + "-" + (s.suffix || "");
    const label = el("span", { class: "set-setting-label", text: s.label });
    const parts = kit.explain({ id: aboutId, text: s.about, about: label });
    return { head: el("span", { class: "set-setting-name" }, [label, parts.button]), about: parts.about };
  }

  /** A save's outcome in its row: saving, saved, or the tool's refusal with Open Log. */
  function outcomeLine(ctx, o) {
    // One shared borderless note (kit.saveNote): icon plus words, no box, fades when it is a plain success.
    return kit.saveNote(o, { saving: ctx.t("engines.settings.saving"), openLog: ctx.t("kit.run.open_log"),
      onOpenLog: function (ref) { ctx.openRef(ref); } });
  }

  /**
   * An on/off setting as a switch that saves on one click (settings UI plan 4.7 item 4). The switch flips
   * and says Saving at once; a switch that widens what the tool may do only asks first (the bar in the card's slot).
   */
  function switchRow(ctx, s, op, args) {
    const name = settingName(ctx, s);
    const status = el("span", { class: "set-row-status", role: "status" }, outcomeLine(ctx, s.outcome));
    const node = el("button", { type: "button", class: "set-switch", role: "switch", "aria-checked": String(Boolean(s.on)), "aria-label": s.label },
      el("span", { class: "set-switch-track", "aria-hidden": "true" }, el("span", { class: "set-switch-thumb" })));
    node.disabled = Boolean(s.outcome && s.outcome.phase === "saving");
    kit.listen(node, "click", "engines switchRow: node click", function () {
      const next = !s.on;
      // Owner ruling: the click is the go-ahead even for a widening switch, so it always shows Saving at once
      // (the host redeems the question; there is no second card to wait for).
      // Fix (review): a refused or no-op click left the switch flipped and disabled, because an unchanged row is not
      // redrawn. The revert runs on the next state for a switch still on the page and restores the status line.
      const was = Array.prototype.slice.call(status.childNodes || status.children);
      node.setAttribute("aria-checked", String(next));
      status.replaceChildren(kit.spinner(), el("span", { text: ctx.t("engines.settings.saving") }));
      node.disabled = true;
      kit.optimistic(node, function () {
        node.setAttribute("aria-checked", String(Boolean(s.on)));
        node.disabled = false;
        status.replaceChildren.apply(status, was);
      });
      ctx.op(op, Object.assign({}, args, { on: next }));
    });
    // A widening switch keeps its catalog sentence visible in the row (it was the question before the click).
    return el("div", { class: "set-setting engines-setting", dataset: { row: s.id } }, [
      el("div", { class: "set-setting-head" }, [name.head, el("span", { class: "set-setting-control" }, [status, node])]),
      s.confirm ? el("p", { class: "kit-muted engines-setting-widens", text: s.confirm }) : null, name.about]);
  }

  /**
   * How to clear a pinned model. Fix: the tool's sentence was drawn in a code box with "Copy the command", although
   * it is not a command. It is plain text, with the restart it needs and a button that copies the variable's name.
   */
  function pinnedFix(ctx, p) {
    const note = el("div", { class: "engines-copy-note", role: "status", hidden: true });
    const copy = kit.button({ label: ctx.t("engines.settings.copy_name"), icon: "copy", busyOnClick: false,
      onClick: function () { copyWithNote(ctx, note, p.name); } });
    return el("div", { class: "engines-pinned-fix" }, [el("p", { text: p.fix }), el("p", { text: ctx.t("engines.settings.pinned_restart") }),
      el("div", { class: "kit-actions" }, [copy]), note]);
  }

  /**
   * Copy text and say what happened in *note*: "Copied" for a moment, or, with no clipboard, the text itself as a
   * selectable line with its own Copy (which selects it).
   */
  function copyWithNote(ctx, note, text) {
    copyText(text, function () {
      note.replaceChildren(el("span", { class: "kit-muted", text: ctx.t("engines.copied") }));
      note.hidden = false;
      kit.later(COPIED_MS, function () { note.hidden = true; });
    }, function () {
      note.replaceChildren(commandBox(ctx, text));
      note.hidden = false;
    });
  }

  /** The yellow banners: a fixed model replaces the table; a PC variable pins the model. */
  function settingBanners(ctx, s) {
    const out = [];
    if (s.fixed) {
      const name = settingName(ctx, s.fixed);
      out.push(kit.statusFrame(el("div", { class: "kit-card engines-setting-banner", dataset: { row: s.fixed.id } }, [
        el("div", { class: "set-setting-head" }, [name.head, kit.status({ level: "attention", compact: true }).node]), name.about,
        el("p", { text: ctx.t("engines.settings.fixed", { version: s.fixed.model.version }) }),
        el("div", { class: "kit-actions" }, [kit.button({ label: ctx.t("engines.settings.use_table"),
          onClick: function () { ctx.op("useTable", null); } })]),
        outcomeLine(ctx, s.fixed.outcome)]), "attention"));
    }
    if (s.pinned) {
      const name = settingName(ctx, s.pinned);
      out.push(kit.statusFrame(el("div", { class: "kit-card engines-setting-banner", dataset: { row: s.pinned.id } }, [
        el("div", { class: "set-setting-head" }, [name.head, kit.status({ level: "attention", compact: true }).node]), name.about,
        el("p", { text: s.pinned.model ? ctx.t("engines.settings.pinned", { name: s.pinned.name, model: s.pinned.model })
          : ctx.t("engines.settings.pinned_hidden", { name: s.pinned.name }) }),
        // The banner is a warning, so it always says how to clear it: the exact text when the tool has it, else one sentence.
        s.pinned.fix ? pinnedFix(ctx, s.pinned) : el("p", { text: ctx.t("engines.settings.pinned_fix_none", { name: s.pinned.name }) })]), "attention"));
    }
    return out.length ? out : null;
  }

  /** The key source switch and, for developers, Thinking off. */
  function settingSwitches(ctx, s) {
    const out = [];
    if (s.keysFromEnv) { out.push(switchRow(ctx, s.keysFromEnv, "setting", { id: s.keysFromEnv.id })); }
    if (s.thinkOff) { out.push(switchRow(ctx, s.thinkOff, "setting", { id: s.thinkOff.id })); }
    // The slot is where a widening switch's question opens (anchor "settings"), so it never lands in a banner at the top.
    return out.length ? el("div", { class: "kit-card engines-settings" }, out.concat([slot("settings")])) : null;
  }

  /**
   * The backup models of one installed model (B52): the smaller models to try, in order, each with
   * Remove, and Add from the smaller installed models. With nothing listed and nothing to add there is
   * no choice to make, so it is one neutral sentence: what happens, and the download that would give a
   * choice when one exists. Fix: that case drew the setting's title, its explanation, "None. The run
   * stops..." and "No smaller model is on this PC.", four things for a feature that was not there.
   */
  function fallbackBlock(ctx, m) {
    const ms = m.settings;
    const row = m.stepDown.id + ":" + m.tag;
    // A saved list is shown even when nothing more can be added, so it can still be removed.
    if (!ms.fallbacks.length && !ms.offered.length) {
      return el("p", { class: "kit-muted", dataset: { row: row },
        text: ctx.t(ms.canDownloadSmaller ? "engines.settings.stops_download" : "engines.settings.stops") });
    }
    const name = settingName(ctx, Object.assign({}, m.stepDown, { suffix: m.tag }));
    // The picker exists only while there is a model left to add.
    const add = ms.offered.length ? el("select", { class: "engines-select", "aria-label": ctx.t("engines.settings.add_fallback"),
      dataset: { focus: "fallback-" + m.tag } }, [el("option", { value: "", text: ctx.t("engines.settings.add_fallback") })]
      .concat(ms.offered.map(function (o) { return el("option", { value: o.tag, text: o.version }); }))) : null;
    if (add) {
      // The first option is only the picker's prompt and sends nothing.
      kit.listen(add, "change", "engines fallbackBlock: add change", function () { if (add.value) { ctx.op("fallback", { tag: m.tag, add: add.value }); } });
    }
    return el("div", { class: "set-setting engines-setting", dataset: { row: row } }, [
      el("div", { class: "set-setting-head" }, [name.head]), name.about,
      // The chosen models in order, or what an empty list means for a run.
      ms.fallbacks.length ? el("ol", { class: "engines-fallbacks" }, ms.fallbacks.map(function (f) {
        return el("li", { class: "set-chip" }, [el("span", { text: f.version }),
          kit.iconButton("close", ctx.t("engines.settings.remove_fallback", { version: f.version }), function () {
            ctx.op("fallback", { tag: m.tag, remove: f.tag });
          }, { class: "set-chip-remove" })]);
      })) : el("p", { class: "kit-muted", text: ctx.t("engines.settings.no_fallback") }),
      add]);
  }

  /** One installed model's settings (plan 4.4): its backup models and, for developers, the main-memory switch. */
  function modelSettings(ctx, m) {
    const ms = m.settings;
    if (!ms) { return null; }
    const parts = [];
    // Only when the tool's catalog has the setting.
    if (m.stepDown) { parts.push(fallbackBlock(ctx, m)); }
    if (m.offloadText && ms.offload !== null) {
      parts.push(switchRow(ctx, Object.assign({}, m.offloadText, { on: ms.offload, confirm: null, outcome: null, suffix: m.tag }),
        "offload", { tag: m.tag }));
    }
    parts.push(outcomeLine(ctx, ms.outcome));
    return el("div", { class: "engines-model-settings" }, parts);
  }

  // ------------------------------------------------------------------ models

  /**
   * "on this PC" facts: size, build and date, or "not on this PC". The model in use answers yes or no only:
   * the Model step above already states its size, build and date (*inStep*).
   */
  function onPc(ctx, m) {
    if (m.installed === null) { return ctx.t("engines.table.unknown"); }
    if (m.inStep) { return ctx.t(m.installed ? "engines.table.installed" : "engines.table.not_installed"); }
    if (!m.installed) { return m.sizeText ? ctx.t("engines.table.not_installed_size", { size: m.sizeText }) : ctx.t("engines.table.not_installed"); }
    const parts = [m.sizeText || ctx.t("engines.table.installed")];
    if (m.build) { parts.push(ctx.t("engines.table.build", { build: m.build })); }
    if (m.installedDate) { parts.push(new Date(m.installedDate).toLocaleDateString(root.document.documentElement.getAttribute("lang") || "en", { month: "short", day: "numeric", year: "numeric" })); }
    return parts.join(" · ");
  }

  /** "fits: yes, needs 6.6 GB (measured)" and the other cases. */
  function fit(ctx, m) {
    if (m.fits === null) { return ctx.t("engines.table.fit_unknown"); }
    const need = m.needGb === null ? "" : ctx.t("engines.table.need", { gb: String(m.needGb), source: ctx.t("engines.need." + m.needSource) });
    return (m.fits ? ctx.t("engines.table.fits") : ctx.t("engines.table.too_big")) + (need ? " · " + need : "");
  }

  /** One measured number, gray "not tested" when absent. */
  function measure(ctx, value, label) {
    const absent = value === null || value === undefined;
    return el("span", { class: kit.names("engines-measure", absent && "is-untested") }, [
      el("span", { class: "engines-small", text: ctx.t(label) }), el("span", { text: absent ? ctx.t("engines.not_tested") : kit.pct(value) })]);
  }

  /**
   * The rating n/10 of a model row (measured check rating, owner ruling: per model, from the strings that pass every check
   * after the automatic fixes), with its (i) sentence and a fold of per-language ratings and notes. A model with no
   * number shows the gray "not tested" and, in the same place, what gets one: on Setup > Models the row's own Compare
   * tick; elsewhere a button that opens Models. That is neutral information, so no warning icon is drawn (7.11).
   */
  function modelRating(ctx, m, inCard) {
    const done = m.rating && typeof m.rating.value === "number";
    let after = null;
    // Whether this row really has a Compare tick: only a downloaded model of the comparison does.
    const ticked = ctx.compareKey && !inCard ? ctx.compareKey(m) : null;
    if (!done && ctx.compareTick && !inCard && (m.installed === false || (ticked && ticked[1] !== "downloaded"))) {
      // Fix: "Tick Compare on this row" was said of a model that is not downloaded and has no tick.
      const get = (m.actions || []).filter(function (a) { return a.op === "download"; })[0];
      after = el("div", { class: "kit-actions" }, [el("p", { class: "kit-muted engines-small", text: ctx.t("engines.rating.fix_download") }),
        // The row's own fix is the Download button when it has one; it is not drawn twice.
        get && !(m.fix && m.fix.op === "download") ? kit.button({ label: actionLabel(ctx, get), kind: "secondary", icon: "cloud-download",
          busyOnClick: true, onClick: function () { ctx.op(get.op, get.args || null); } }) : null]);
    } else if (!done && !(ctx.compareTick && !inCard && !ticked)) {
      // Fix: the larger model's card has no title line and so no Compare tick of its own; "Tick Compare on this row"
      // would point at nothing there. Its sizes carry the ticks, so the sentence says that instead.
      after = ctx.compareTick
        ? el("p", { class: "kit-muted engines-small", text: ctx.t(inCard ? "engines.rating.fix_card" : "engines.rating.fix_here") })
        : el("div", { class: "kit-actions" }, [el("span", { class: "kit-muted engines-small", text: ctx.t("engines.rating.fix_open") }),
          kit.button({ label: ctx.t("engines.rating.open"), kind: "secondary", busyOnClick: false,
            onClick: function () { ctx.send({ type: "switchTab", tab: "benchmark" }); } })]);
    }
    return root.SaropaBench.rating(ctx, m.rating || null, { id: "engines.rating:" + m.tag, after: after });
  }

  /**
   * The inline fix of a model row that carries a warning badge: a button named for the act (Download,
   * Show, Re-check), or one plain sentence when no button can do it. The "..." menu alone hid the act.
   */
  function modelFix(ctx, m) {
    if (m.fix) {
      const fix = m.fix;
      return el("div", { class: "kit-actions" }, [kit.button({ label: actionLabel(ctx, fix), kind: "secondary", title: fix.gate ? ctx.t("engines.gate." + fix.gate) : null,
        icon: fix.gate === "download" ? "cloud-download" : null,
        // A scroll-only fix gets no state back, so it must not turn busy.
        busyOnClick: !fix.scrollTo,
        onClick: function () {
          // Scroll fixes only move the view; the rest send the same op the menu sends.
          if (fix.scrollTo) { scrollToPart(fix.scrollTo); return; }
          ctx.op(fix.op, fix.args || null);
        } })]);
    }
    return m.fixText ? el("p", { class: "kit-muted", text: ctx.t(m.fixText) }) : null;
  }

  /**
   * The visible Use This Model button of a row, or null. Not drawn in the larger model's card (it has its own use
   * button), when the row already carries the same act as its fix (the suggested row), or when the row cannot be chosen.
   */
  function modelUse(ctx, m, inCard) {
    if (inCard || !m.use || (m.fix && same(m.fix, m.use))) { return null; }
    return el("div", { class: "kit-actions" }, [kit.button({ label: ctx.t("engines.action.use_row"), kind: "secondary",
      title: actionLabel(ctx, m.use), busyOnClick: true, onClick: function () { ctx.op(m.use.op, m.use.args || null); } })]);
  }

  /**
   * One model row's content (a table row that stacks under 600 px). *wayHead*: set when the row is the Ollama way of
   * the larger model's card, which already says the name and license, so both are left out and nothing is dimmed;
   * it is that way's title line, where the row's "..." button goes.
   */
  function modelContent(ctx, m, menuFor, wayHead) {
    const inCard = Boolean(wayHead);
    // The row's title line (name, tag, chip); the card's way has its own, so none is made there.
    const title = inCard ? null : el("div", { class: "engines-model-name" });
    const tags = [];
    // Each card states its status once: a role chip only when the row has no status badge saying it.
    // (The suggested row always has one, so it needs no chip at all.)
    // Setup > Models: the section header already says "In use", so the chip would state it twice.
    if (!m.word && m.role === "current" && !ctx.sectionHide) { tags.push(ctx.t("engines.table.role.current")); }
    // The "Older models" group title moved into the one "More models" group, so each older row names itself.
    if (m.role === "older" && !inCard) { tags.push(ctx.t("engines.table.role.older")); }
    // A too-big model gets no chip: its graphics card column says "too big", and the row is dimmed.
    const box = el("div", { class: kit.names("engines-model", inCard ? "is-way" : m.role === "too_big" && "is-dim") }, [
      title,
      el("span", { class: "engines-model-fact" }, [el("span", { class: "engines-small", text: ctx.t("engines.table.on_pc") }), el("span", { text: onPc(ctx, m) })]),
      // Setup > Models: the model's check card states fit and speed, so the row does not state fit again.
      m.hide && m.hide.fit ? null : el("span", { class: "engines-model-fact" }, [el("span", { class: "engines-small", text: ctx.t("engines.table.fit") }), el("span", { text: fit(ctx, m) })]),
      measure(ctx, m.brokenPct, "engines.table.broken"),
      measure(ctx, m.goodPct, "engines.table.good"),
      // Fix (owner bug: no ratings on the Models tab): the larger model's card used to skip its rating, so the model
      // most people use showed none. Every row, the card's Ollama way included, now shows its rating or what gets one.
      // Skipped when the comparison result of the same section carries the rating (each fact once).
      m.hide && m.hide.rating ? null : modelRating(ctx, m, inCard),
      inCard ? null : el("span", { class: "engines-model-fact" }, [el("span", { class: "engines-small", text: ctx.t("engines.table.license") }),
        el("span", { class: m.license ? null : "is-untested", text: m.license || ctx.t("engines.table.unknown") })]),
      m.sample ? el("span", { class: "engines-small engines-model-test", text: ctx.t("engines.table.tested", { sample: kit.number(m.sample), date: m.testDate || "" }) }) : null,
      // In the larger model's card the caller strips the fix: the card's default view already says it with its fix.
      modelFix(ctx, m),
      // Fix (owner bug: clicking a model did not choose it): the choice sat only in the hidden "..." menu. A model on
      // this PC that fits the card now has a visible Use This Model button; the click runs the same make-default
      // op as the menu item, and the outcome (with Undo) shows in the Models tab's own result card.
      m.hide && m.hide.use ? null : modelUse(ctx, m, inCard)
      // Density limit: an installed model's backup models and main-memory switch moved out of the row to the
      // "Backup models and memory" expander of the Models section (modelSettingsPart), so a row stays one line of facts.
    ]);
    if (title) {
      // Setup > Models: the section header already names the model.
      kit.append(title, [ctx.sectionHide ? null : el("strong", { text: m.version }), el("span", { class: "engines-tag", text: m.tag }),
        tags.map(function (tag) { return el("span", { class: "engines-role", text: tag }); }),
        // Setup > Models: the "Compare" tick of this model sits on its title line, beside the name it acts on.
        ctx.compareTick ? ctx.compareTick(m) : null]);
    }
    // Setup > Models: why a downloaded model cannot be compared now, with its fix, under the row's facts.
    const compareNote = ctx.compareNote && !inCard ? ctx.compareNote(m) : null;
    if (compareNote) { box.appendChild(compareNote); }
    // Where the menu's copy item says what it did.
    const note = el("div", { class: "engines-copy-note", role: "status", hidden: true });
    box.appendChild(note);
    const menu = menuFor(m);
    if (menu) {
      menu.route.note = note;
      // Fix: the "..." button was the row's last grid cell, so after the full-width settings it landed on a line of
      // its own, apart from its model. It sits on the model's title line now.
      (title || wayHead).appendChild(menu.button);
      menu.attach(box);
    }
    return box;
  }

  /**
   * The "Backup models and memory" expander's content: each installed model's own settings (plan 4.4) under the
   * model's name. They used to stand inside every model row; moved here so the rows stay short. Returns the model
   * blocks, or null when no model has a setting to show.
   */
  function modelSettingsPart(ctx, rows, cachedBlock) {
    const blocks = rows.map(function (m) {
      return cachedBlock("msettings:" + m.tag, m, function () {
        const body = modelSettings(ctx, m);
        return body ? el("div", { class: "engines-model-settings-block" }, [el("h4", { class: "engines-blobs-head", text: m.version }), body]) : null;
      });
    }).filter(Boolean);
    return blocks.length ? blocks : null;
  }

  /**
   * Where a row stands in the one models list (lower comes first). The model in use, the suggestion and
   * every usable model lead; a model not on this PC with no known fit or test result follows; a model
   * this card cannot run is last. Order only: the Models section is the one fold (UI plan 5.3), so no
   * row is put away in a closed group of its own.
   */
  function modelRank(m) {
    if (m.inUse || m.role === "suggested") { return 0; }
    if (m.role === "too_big" || m.fits === false) { return 2; }
    // A rating counts as a test result too: a model with only a rating is not "untested".
    const untested = m.brokenPct === null && m.goodPct === null && !(m.rating && typeof m.rating.value === "number");
    return m.installed !== true && (untested || m.fits === null) ? 1 : 0;
  }

  // ------------------------------------------------------------------ the tab

  /** The tab implementation registered with the host. */
  /**
   * Unused Ollama files (extension/src/screens/tabs/enginesBlobs.ts): one part under the models list. One level
   * only: plain lines and buttons, no boxes inside it. Results, questions and failures all stay here; progress is
   * the run bar's. The confirming button carries a token and sends it only from a real click.
   */
  function blobsSay(ctx, say) {
    // A sentence with a count takes its own plural form.
    return say.params && say.params.count !== undefined ? kit.tp(say.key, say.params.count, say.params) : ctx.t(say.key, say.params || {});
  }

  /** The Free up disk space heading drawn last (the focus target of links to it); null before it is drawn. */
  let blobsHeading = null;

  /**
   * Bring the Free up disk space section into view and move keyboard focus to its heading, so a link to it
   * visibly lands on the cleanup section (and a screen reader announces where it went).
   */
  function focusBlobs() {
    scrollToPart("blobs");
    // preventScroll: scrollToPart has already placed the section; focus alone must not jump the page a second time.
    if (blobsHeading && blobsHeading.focus) { blobsHeading.focus({ preventScroll: true }); }
  }

  // The larger model's two way names, spelled out for the same reason as the age keys below.
  const WAY_KEYS = { split: "engines.llamacpp.way_split", ollama: "engines.llamacpp.way_ollama" };

  // Literal keys per unit (not built from the unit name) so the key check can see every string the row uses.
  const AGE_KEYS = { min: "engines.diskrow.age_min", hour: "engines.diskrow.age_hour", day: "engines.diskrow.age_day" };

  /** How old the held scan is, as one sentence; null without a scan or while one runs. */
  function scanAge(ctx, b) {
    // The host computes the unit and count from the scan's recorded time, so tests inject the clock there.
    const age = b.busy === "scanning" ? null : b.summary.age;
    // A scan under a minute old is as fresh as the header's "Checked just now", so it says no time of its own.
    if (!age || age.unit === "now") { return null; }
    return kit.tp(AGE_KEYS[age.unit], age.count, { count: age.count });
  }

  /**
   * The unused-files summary on the closed "Folders and disk" header (it was a row at the top of the tab,
   * where housekeeping came before setup). Plain text, never a warning; the open section's card says it
   * with its own button, so the stylesheet hides this note while the section is open.
   */
  function diskNote(ctx, b) {
    if (!b) { return ""; }
    if (b.busy === "scanning") { return ctx.t("engines.blobs.scanning"); }
    const sum = b.summary;
    if (sum.state === "unscanned") { return ctx.t("engines.diskrow.unscanned"); }
    if (sum.state === "none") { return ctx.t("engines.diskrow.none"); }
    return sum.size ? ctx.t("engines.diskrow.some", { size: sum.size }) : ctx.t("engines.diskrow.some_unsized");
  }

  /** Removes the Escape / click-elsewhere listeners of the armed button drawn last (set while one is armed). */
  let disarmListeners = null;

  /**
   * A button of the part: a VS Code secondary button. An armed one (the first click already happened) reads
   * the confirm label and runs on the next click: through its one-click token, or its own op.
   */
  function blobsButton(ctx, b, kind) {
    const node = kit.button({
      label: ctx.t(b.label, b.params || {}), kind: kind || "secondary", busyOnClick: !b.armed,
      onClick: function (event) {
        if (b.token) {
          // Only a real click redeems the token (a scripted click is dropped).
          if (event && event.isTrusted === false) { kit.clearBusy(event.currentTarget); return; }
          ctx.confirm(b.token);
          return;
        }
        ctx.op(b.op, b.args || null);
      }
    });
    // The marker the outside-click check looks for, so a click on the armed button itself is not "elsewhere".
    if (b.armed) { node.classList.add("is-armed"); }
    return node;
  }

  /**
   * While a button is armed: Escape, or a click that lands on no button, puts the label back. A click on another
   * button needs no listener: that button's own op replaces the armed state on the host.
   */
  function listenForDisarm(ctx) {
    // The listeners live on the document, so they can outlive the part (cleared or hidden by a later draw that
    // never reaches blobsPart's cleanup). Cancelling only while an armed button is still on screen keeps a stray
    // click or Escape from sending a pointless blobsCancel round trip to the host.
    const stillArmed = function () { return !!root.document.querySelector(".is-armed"); };
    // These run on the whole document, so a failure is drawn at the armed button (the card the person acted in).
    const drawAtArmed = function (report) {
      const armed = root.document.querySelector(".is-armed");
      if (armed) { kit.showError(armed, report); }
    };
    const onKey = kit.guard("engines: Escape cancels an armed button", function (event) {
      if (event.key === "Escape" && stillArmed()) { ctx.op("blobsCancel", null); }
    }, drawAtArmed);
    const onClick = kit.guard("engines: click away cancels an armed button", function (event) {
      const t = event.target;
      if (!(t && t.closest && t.closest(".btn")) && stillArmed()) { ctx.op("blobsCancel", null); }
    }, drawAtArmed);
    root.document.addEventListener("keydown", onKey);
    root.document.addEventListener("click", onClick);
    disarmListeners = function () {
      root.document.removeEventListener("keydown", onKey);
      root.document.removeEventListener("click", onClick);
    };
  }

  /**
   * One unused file for the preview: size and change day with age, then where it came from and when it was last used.
   * An origin no source names is said plainly ("Origin unknown"), never guessed.
   */
  function blobsFile(ctx, i) {
    const facts = i.modified
      ? kit.tp("engines.blobs.file_facts", i.days, { size: i.sizeText, date: i.modified })
      : i.sizeText + " · " + kit.tp("engines.blobs.age", i.days, { count: i.days });
    const origin = i.model
      ? ctx.t("engines.blobs.origin_known", { model: i.model, date: i.modelDate || "" })
      : ctx.t("engines.blobs.origin_unknown");
    const used = i.lastUsed ? ctx.t("engines.blobs.last_used", { date: i.lastUsed }) : ctx.t("engines.blobs.last_used_none");
    return el("li", { class: "engines-blobs-file" }, [
      el("span", { class: "engines-blobs-path", text: i.name }), el("span", { text: " " + facts }),
      el("div", { class: "kit-muted", text: origin + " · " + used })]);
  }

  /** "drive F:", "volume Backup" or "this Mac"; null where no label applies (the path says the rest). */
  function blobsWhere(ctx, w) {
    if (!w || w.kind === "none") { return null; }
    // Spelled out (not built from the kind) so the string-key check sees every key this uses.
    const key = { drive: "engines.blobs.where_drive", volume: "engines.blobs.where_volume", boot: "engines.blobs.where_boot" }[w.kind];
    return key ? ctx.t(key, { name: w.name }) : null;
  }

  /**
   * One model of a folder: a native checkbox with the name and size when the folder can be changed, else the plain
   * name (the folder Ollama uses lists its models as information only). A model whose size is unknown shows its name
   * only ("0 MB" would read as a real, empty model).
   */
  function blobsModel(ctx, m, pickable) {
    const words = m.sizeText ? m.tag + " · " + m.sizeText : m.tag;
    if (!pickable) { return el("li", { class: "engines-blobs-model", text: words }); }
    const box = el("input", { type: "checkbox", checked: m.checked, "aria-label": ctx.t(m.toggle.label, m.toggle.params || {}),
      on: { change: function () { ctx.op(m.toggle.op, m.toggle.args); } } });
    return el("li", { class: "engines-blobs-model" }, [el("label", {}, [box, el("span", { text: " " + words })])]);
  }

  /**
   * Where Move sends the checked models: a native select of the other Ollama folders (the one Ollama uses is chosen by
   * default), plus "Other folder…", which opens VS Code's own folder picker.
   */
  function blobsDest(ctx, s) {
    // The label names the folder the models leave, so the select is never a bare "Move to" (rule R1).
    const select = el("select", { class: "engines-select", "aria-label": ctx.t("engines.blobs.move_to_from", { folder: s.path }) },
      s.dests.map(function (d) { return el("option", { value: d.path, text: d.path, selected: d.selected }); })
        .concat([el("option", { value: "", text: ctx.t("engines.blobs.dest_other") })]));
    kit.listen(select, "change", "engines blobsDest: select change", function () { ctx.op("blobsDest", { path: s.path, dest: select.value }); });
    return el("label", { class: "engines-blobs-dest" }, [el("span", { text: ctx.t("engines.blobs.move_to") + " " }), select]);
  }

  /**
   * One store: its path and facts once, its models (checkboxes where they can be changed), then its actions, the
   * armed question, the one warning and the last change's verdict, all inside this row (never a top banner).
   */
  function blobsStore(ctx, s) {
    const facts = [kit.tp("engines.blobs.store_facts", s.count, { size: s.sizeText }), blobsWhere(ctx, s.where),
      s.created && s.updated ? ctx.t("engines.blobs.store_dates", { created: s.created, updated: s.updated }) : null,
      s.active ? ctx.t("engines.blobs.store_active") : null, s.chosen ? ctx.t("engines.blobs.store_chosen") : null,
      s.program ? ctx.t("engines.blobs.store_program") : null].filter(Boolean).join(" · ");
    const models = s.models || [];
    // A row that can be changed always has actions (Ignore at least); the store in use and project folders have none.
    const pickable = !s.active && !s.unreadable && s.actions.length > 0;
    const list = models.length ? el("ul", { class: "engines-blobs-models", "aria-label": ctx.t("engines.blobs.models_in", { folder: s.path }) },
      (pickable && s.pickAll ? [(function () {
        const all = el("input", { type: "checkbox", checked: s.allChecked, on: { change: function () { ctx.op(s.pickAll.op, s.pickAll.args); } } });
        // Some but not all checked: the native mixed state, like VS Code's own select-all boxes.
        all.indeterminate = !s.allChecked && models.some(function (m) { return m.checked; });
        return el("li", { class: "engines-blobs-model" }, [el("label", {}, [all, el("span", { text: " " + ctx.t(s.pickAll.label) })])]);
      })()] : []).concat(models.map(function (m) { return blobsModel(ctx, m, pickable); }))) : null;
    const out = s.outcome;
    return el("li", { class: "engines-blobs-store" }, [
      el("span", { class: "engines-blobs-path", text: s.path }), el("span", { class: "kit-muted", text: " " + facts }),
      list,
      // Neutral information (not a warning): why this folder has no checkboxes; its Move and Delete are right below.
      s.unreadable ? el("span", { class: "kit-muted engines-blobs-dest", text: ctx.t("engines.blobs.models_unreadable") }) : null,
      // Shown with the row's path and buttons from the start, so the destination is visible before a model is ticked.
      pickable && s.dests && s.dests.length ? blobsDest(ctx, s) : null,
      // Open Folder leads the row's buttons (every row has it, the folder in use included: finding a folder changes
      // nothing), then the row's own changes. An older host sends no `open`, so only the changes are drawn.
      s.open || s.actions.length ? el("span", { class: "kit-actions" }, (s.open ? [blobsButton(ctx, s.open)] : [])
        .concat(s.actions.map(function (a) { return blobsButton(ctx, a); }))) : null,
      s.note ? el("span", { class: "kit-muted", role: "status", text: blobsSay(ctx, s.note) }) : null,
      // What a failed run left: plain information with its own button.
      s.leftover ? el("span", { class: "kit-muted engines-blobs-dest", text: blobsSay(ctx, s.leftover.say) }) : null,
      s.leftover ? el("span", { class: "kit-actions" }, [blobsButton(ctx, s.leftover.remove)]) : null,
      // The one warning of this row: a checked model in use that no other folder holds. The fix is in the sentence
      // (uncheck it, or move it), and the checkbox and Move button are right above. The icon takes the kit's "warn"
      // tone (not a color of its own) so kit.settleMarkers sees it and keeps one marker for the whole framed part.
      s.warn ? el("p", { class: "engines-blobs-warn", role: "alert" }, [kit.status({ level: "attention", compact: true }).node, el("span", { text: " " + blobsSay(ctx, s.warn) })]) : null,
      out ? el("div", { class: "engines-blobs-outcome", role: out.ok ? "status" : "alert" }, [el("span", { text: out.text }),
        out.logRef ? kit.button({ copyPath: true, label: ctx.t("kit.run.open_log"), kind: "secondary", icon: "go-to-file", busyOnClick: false,
          onClick: function () { ctx.openRef(out.logRef); } }) : null,
        out.actions.length ? el("span", { class: "kit-actions" }, out.actions.map(function (a) { return blobsButton(ctx, a); })) : null,
        // The generic retry line offers the log only when this row has one.
        out.say ? el("p", { class: "kit-muted", text: out.say.key === "engines.blobs.retry" && !out.logRef ? ctx.t("engines.blobs.retry_no_log") : blobsSay(ctx, out.say) }) : null,
        // What a button costs (unsaved work, no undo), as plain text beside it.
        out.caution ? el("p", { class: "kit-muted", text: blobsSay(ctx, out.caution) }) : null]) : null]);
  }

  function blobsPart(ctx, b) {
    const r = b.result;
    // The previous draw's armed-button listeners end here; a new one is added below if a button is armed now.
    if (disarmListeners) { disarmListeners(); disarmListeners = null; }
    if (b.ask) { listenForDisarm(ctx); }
    // The card names itself and says in one sentence what it is for, so the scan is found and understood without
    // opening any engine section (it used to sit unlabeled under the models list).
    // Fix: the card repeated the section's own heading and one-sentence intro (drawn above it, outside the card),
    // so the same two lines stood twice. The card now holds only the scan control and what it found.
    const children = [
      el("div", { class: "kit-actions" }, [blobsButton(ctx, b.scan, "secondary"),
      // A scan is a read and keeps its line; work on the files is a run, shown by its line in this card and on
      // Activity (Activity plan surface 12), so it gets no spinner of its own here.
      b.busy === "scanning" ? el("span", { class: "kit-muted", role: "status" }, [kit.spinner(), el("span", { text: " " + ctx.t("engines.blobs.scanning") })]) : null])];
    // The age of a held scan, beside the button that scans again (it was said on the removed top row).
    const age = scanAge(ctx, b);
    if (age) { children.push(el("p", { class: "kit-muted engines-scan-age", text: age })); }
    if (b.outcome) {
      children.push(el("p", { class: "engines-blobs-outcome", role: b.outcome.ok ? "status" : "alert" }, [el("span", { text: b.outcome.text }),
        b.outcome.logRef ? kit.button({ copyPath: true, label: ctx.t("kit.run.open_log"), kind: "secondary", icon: "go-to-file", busyOnClick: false,
          onClick: function () { ctx.openRef(b.outcome.logRef); } }) : null]));
    }
    // Undo Move sits right under the Move's verdict, in this same card: one secondary button that confirms in place
    // like every other button here. It is absent once used or replaced by the next Move (the host drops it).
    if (b.undo) { children.push(el("div", { class: "kit-actions" }, [blobsButton(ctx, b.undo, "secondary")])); }
    // Undo of the last Ignore or Use, under that action's line in this same card (both run on one click).
    if (b.undoSetting) { children.push(el("div", { class: "kit-actions" }, [blobsButton(ctx, b.undoSetting, "secondary")])); }
    if (r) {
      // The store in use: its unused blobs (count and size said once), why they cannot change, their actions.
      children.push(r.unused ? el("p", { text: blobsSay(ctx, r.unused.say) }) : el("p", { class: "kit-muted", text: ctx.t("engines.blobs.none") }));
      if (r.unused) {
        // Collapsed: the facts a person wants before deleting. Each file is one list item with each fact once.
        // Through kit.fold (not a raw details element) so the header carries the count pill of unused files like every section.
        const unusedCount = r.unused.items.length + (Number(r.unused.more) || 0);
        children.push(kit.fold({ id: "engines.blobs.why", title: ctx.t("engines.blobs.why_title"), class: "engines-blobs-why",
          count: unusedCount, countLabel: kit.tp("engines.count.files", unusedCount), children: [
            el("p", { class: "kit-muted", text: ctx.t("engines.blobs.why_note") }),
            el("ul", { class: "engines-blobs-list" }, r.unused.items.map(function (i) { return blobsFile(ctx, i); })
              .concat(r.unused.more ? [el("li", { class: "kit-muted", text: ctx.t("engines.blobs.more", { count: r.unused.more }) })] : []))] }).node);
      }
      if (r.blocked) { children.push(el("p", { class: "kit-muted", text: blobsSay(ctx, r.blocked) })); }
      if (r.partial) { children.push(el("p", { class: "kit-muted", text: blobsSay(ctx, r.partial) })); }
      // Half copies of a canceled move: the sentence and the button that removes them, together.
      if (r.unfinished) {
        children.push(el("p", { class: "kit-muted", text: blobsSay(ctx, r.unfinished.say) }),
          el("div", { class: "kit-actions" }, [blobsButton(ctx, r.unfinished.remove)]));
      }
      // A kept scan's age is the line under the scan button. This adds only what a Delete or Move click on it will do,
      // so that scanning again is no surprise; with no such button there is nothing to warn of.
      const changes = r.actions.length > 0 || r.models.length > 0 || r.stores.some(function (s) { return s.actions.length > 0; });
      if (b.restored && changes) { children.push(el("p", { class: "kit-muted", text: ctx.t("engines.blobs.restored") })); }
      // The actions stay where they are; the clicked one reads the confirm label in place (no separate question block).
      if (r.actions.length) {
        children.push(el("div", { class: "kit-actions" }, r.actions.map(function (a) { return blobsButton(ctx, a); })));
      }
      // The sentence of an armed part-level Delete or Move (permanent delete, move destination), under its buttons.
      if (b.ask && !b.ask.path && b.ask.say) { children.push(el("p", { class: "kit-muted", role: "status", text: blobsSay(ctx, b.ask.say) })); }
      if (r.models.length) {
        children.push(el("p", { class: "engines-blobs-head", text: ctx.t("engines.blobs.models_title") }),
          el("ul", { class: "engines-blobs-list" }, r.models.map(function (m) {
            // A model whose size the tool did not report shows its name only; "0 MB" would read as a real, empty model.
            return el("li", {}, [el("span", { text: m.sizeText ? m.tag + " · " + m.sizeText : m.tag }), el("span", { class: "kit-actions" }, [blobsButton(ctx, m.remove)])]);
          })));
      }
      if (r.stores.length) {
        children.push(el("p", { class: "engines-blobs-head", text: ctx.t("engines.blobs.stores_title") }),
          el("ul", { class: "engines-blobs-list" }, r.stores.map(function (s) { return blobsStore(ctx, s); })));
      }
      if (r.cut) { children.push(el("p", { class: "kit-muted", text: ctx.t("engines.blobs.cut") })); }
    }
    if (b.use) {
      children.push(el("p", { text: ctx.t("engines.blobs.use_saved", { folder: b.use.folder }) }),
        el("ol", {}, b.use.steps.map(function (s) { return el("li", { text: s }); })), commandBox(ctx, b.use.command));
    }
    // A failed scan or change said what went wrong above; this says what to do, so the warning never
    // stands without its fix (UI style guide 7.11). The Find button is in this same card.
    // An Undo Move refusal (outcome.fixed) already says what to do and where in its own sentence, so no second line.
    // With no log there is nothing to open, so the line does not offer it.
    if (b.outcome && !b.outcome.ok && !b.outcome.fixed) {
      children.push(el("p", { class: "kit-muted", text: ctx.t(b.outcome.logRef ? "engines.blobs.retry" : "engines.blobs.retry_no_log") }));
    }
    const box = el("div", { class: "engines-blobs", "aria-label": ctx.t("engines.blobs.title") }, children);
    // One marker for the whole part, and only once there is something to report. The level is "ok"
    // (green) unless a scan is blocked or failed, so the idle card is never drawn as a warning.
    const card = r || b.outcome || b.undo || b.undoSetting ? kit.statusFrame(box, b.level) : box;
    // The section's own heading and one-sentence intro sit above the card, outside it: a heading in the
    // card would be a second box.
    // tabindex -1: the heading is not a tab stop, but links to the cleanup move focus here (focusBlobs).
    blobsHeading = el("h3", { class: "engines-section-title", tabindex: "-1", text: ctx.t("engines.blobs.section") });
    return [blobsHeading, el("p", { class: "kit-muted", text: ctx.t("engines.blobs.intro") }), card];
  }

  // The sizes' plain names, spelled out (not built from the quality) so the key check sees every string used.
  const SIZE_KEYS = { best: "engines.llamacpp.size.level.best", high: "engines.llamacpp.size.level.high",
    medium: "engines.llamacpp.size.level.medium", low: "engines.llamacpp.size.level.low", lowest: "engines.llamacpp.size.level.lowest" };

  /** The args a card button sends: its own, or the size a size button carries in its words' params. */
  function llamaArgs(b) {
    return b.args || (b.op === "llamaQuant" ? { quant: b.params.quant } : null);
  }

  /** A button of the larger model's card: gray (the headline keeps the tab's one blue button, style guide 5.2). */
  // `hold` (optional) is the plain reason the button waits (the card's question is open or a step runs); the button is
  // drawn disabled with that reason as its tooltip, so a warning never loses its fix while the card is locked (7.11).
  function llamaButton(ctx, b, hold) {
    return kit.button({ label: ctx.t(b.label, b.params || {}), kind: "secondary", busyOnClick: false,
      disabled: Boolean(hold), title: hold || (b.gate ? ctx.t("engines.gate." + b.gate) : null), icon: b.gate === "download" ? "cloud-download" : null,
      onClick: function () { ctx.op(b.op, llamaArgs(b)); } });
  }

  /**
   * One model size as a flat row (no box inside the card): its quality and download size in words, the free memory it
   * needs now (an estimate), whether that fits now, whether it is on this PC, and Use This Size. Only the chosen size
   * can carry a warning (the card's memory line); another size that does not fit now is plain information.
   */
  function llamaSizeRow(ctx, size, locked) {
    // Style guide 3.3: a size is named in plain words with its download size, never by its file code (UD-IQ4_XS).
    const facts = [];
    if (size.needGb !== null) { facts.push(ctx.t("engines.llamacpp.size.need", { need: gb(size.needGb) })); }
    facts.push(ctx.t(size.downloaded ? "engines.llamacpp.size.on_pc" : "engines.llamacpp.size.not_on_pc"));
    // A download size not yet compared with the published files is said to be the list's figure (owner: invent nothing).
    if (!size.downloadVerified) { facts.push(ctx.t("engines.llamacpp.size.download_listed")); }
    // Fits now is green; not now is plain words (its fix is choosing it only when it fits, so no marker here).
    const now = size.fitsNow === true ? kit.status({ level: "ok", word: ctx.t("engines.llamacpp.size.fits_now") }).node
      : size.fitsNow === false ? el("span", { class: "kit-muted", text: ctx.t("engines.llamacpp.size.not_now") }) : null;
    const pick = size.pick && !locked ? kit.button({ label: ctx.t(size.pick.label, size.pick.params || {}), kind: "secondary",
      busyOnClick: false, onClick: function () { ctx.op(size.pick.op, { quant: size.quant }); } }) : null;
    return el("li", { class: "engines-size", dataset: { quant: size.quant } }, [
      el("div", { class: "engines-size-head" }, [el("strong", { text: ctx.t(SIZE_KEYS[size.quality], { size: gb(size.downloadGb) }) }),
        size.chosen ? el("span", { class: "engines-role", text: ctx.t("engines.llamacpp.size.chosen") }) : null, now].filter(Boolean)),
      el("span", { class: "engines-small", text: facts.join(" · ") }),
      pick].filter(Boolean));
  }

  /**
   * The size list under Advanced: every size this PC can hold, best first, then the ones too big for it under their
   * own line (flat: no fold inside a fold). A size chosen by hand offers Choose Automatically.
   */
  function llamaSizes(ctx, v, locked) {
    const list = function (sizes) {
      return el("ul", { class: "engines-sizes" }, sizes.map(function (s) { return llamaSizeRow(ctx, s, locked); }));
    };
    const parts = [el("h4", { class: "engines-blobs-head", text: ctx.t("engines.llamacpp.size.title") }),
      el("p", { class: "kit-muted", text: ctx.t(v.sizes.auto ? "engines.llamacpp.size.auto_note" : "engines.llamacpp.size.set_note") }),
      list(v.sizes.fit)];
    if (v.sizes.tooBig.length) {
      parts.push(el("p", { class: "kit-muted engines-sizes-more", text: ctx.t("engines.llamacpp.size.too_big") }), list(v.sizes.tooBig));
    }
    if (!v.sizes.auto && !locked) {
      parts.push(el("div", { class: "kit-actions" }, [kit.button({ label: ctx.t("engines.llamacpp.size.auto"), kind: "secondary",
        busyOnClick: false, onClick: function () { ctx.op("llamaQuantAuto", null); } })]));
    }
    return el("div", { class: "engines-sizes-part" }, parts);
  }

  /**
   * The larger model's one card (extension/src/screens/tabs/enginesLlamacpp.ts; owner ruling "one button plus
   * Advanced"). Default view: one line on where the model stands, each warning with its fix, and the one next-step
   * button. Everything else (the way to run it, the size, the folder) is under the closed Advanced section.
   * *whole* is the model's Ollama row taken from the model list (null when the list has none).
   */
  /**
   * The llama.cpp status card: is llama.cpp set up on this PC. One card, one signal (the frame and the badge both come
   * from the card's level); each fact is one plain line, and a fact that is not green carries its fix button right under
   * it (style guide 7.11). The checks run by themselves, so the card has a spinner while it reads and no check button.
   * *d*: {card, asked, rechecking}; asked is true while this card's own run bar is open (its buttons step aside).
   */
  function llamaStatusPart(ctx, d) {
    const v = d.card;
    // A recheck under way shows the spinner badge over the last facts, so the card never claims a stale color.
    const level = d.rechecking ? "checking" : v.level;
    // A button offered by two facts is drawn once (the first fact that needs it).
    const drawn = {};
    const locked = Boolean(d.asked) || v.busy;
    // Fix (review): while the card was locked (its question open, a step running) every fix button was dropped, so a
    // warning stood with no fix (style guide 7.11). The buttons stay, disabled, and the reason is said in place.
    const hold = !locked ? null : ctx.t(d.asked ? "engines.llamastatus.locked.asked" : "engines.llamastatus.locked.busy");
    const rows = v.facts.map(function (f) {
      // A fix an earlier fact already offers is not drawn twice; the fact says where it is instead of standing with none.
      const above = [];
      const fixes = f.fixes.filter(function (b) {
        const key = b.op + ":" + b.label;
        if (drawn[key]) { above.push({ text: ctx.t(b.label, b.params || {}), ref: kit.aid(key) }); return false; }
        drawn[key] = true;
        return true;
      });
      return el("div", { class: "engines-llamastatus-fact", dataset: { level: f.level } }, [
        el("p", { role: f.level === "problem" || f.level === "attention" ? "alert" : "status", text: ctx.t(f.key, f.params) }),
        fixes.length ? el("div", { class: "kit-actions" }, fixes.map(function (b) {
          // The target of "The fix is [X](here:...)": the first place this fix is offered.
          const button = llamaButton(ctx, b, hold);
          button.setAttribute("data-anchor", kit.aid(b.op + ":" + b.label));
          return button;
        })) : null,
        hold && fixes.length ? el("p", { class: "kit-muted", text: hold }) : null,
        !fixes.length && above.length ? el("p", { class: "kit-muted", text: ctx.t("engines.llamastatus.fix_above", { action: above[0].text, ref: above[0].ref }) }) : null]);
    });
    // The first read: no facts yet, so the spinner badge is joined by one plain line saying what is being read.
    if (!rows.length) { rows.push(el("p", { class: "kit-muted", role: "status", text: ctx.t("engines.llamastatus.checking") })); }
    // A failed Set Up in the card where it was clicked: what failed (the tool's words), what to do, and its log.
    const failure = v.failure ? el("div", { class: "engines-llamastatus-fact", dataset: { level: "problem" } }, [
      el("p", { role: "alert", text: ctx.t("engines.llamastatus.failed", { why: v.failure.text }) }),
      v.failure.logRef ? el("div", { class: "kit-actions" }, [kit.button({ copyPath: true, label: ctx.t("kit.run.open_log"), kind: "secondary", icon: "go-to-file",
        busyOnClick: false, onClick: function () { ctx.openRef(v.failure.logRef); } })]) : null,
      // The log's full path is linked by the kit like every other path on the screen.
      v.failure.logPath ? el("p", { class: "kit-muted", text: ctx.t("engines.llamacpp.log", { path: v.failure.logPath }) }) : null]) : null;
    const badge = level === "neutral" ? null : kit.status({ level: level, word: ctx.t(level === "checking" ? "engines.llamastatus.word.checking" : v.word) }).node;
    const card = el("div", { class: "engines-llamastatus", dataset: { id: "llamaStatus" } }, [
      el("div", { class: "engines-node-head" }, [el("h3", { class: "engines-node-title", text: ctx.t("engines.llamastatus.title") }), badge]),
      el("div", {}, rows), failure, slot("llamaStatus")]);
    return [level === "neutral" ? card : kit.statusFrame(card, level)];
  }

  function llamaPart(ctx, view, v, asked, whole) {
    const muted = function (text) { return el("p", { class: "kit-muted", text: text }); };
    // While a question of this card is open, or a step runs, the card's own buttons step aside.
    const locked = Boolean(asked) || v.busy;
    // Operations already offered: one fix shared by two warnings is drawn once, and Advanced repeats none of them.
    const drawnOps = {};
    const actions = function (buttons) {
      const fresh = buttons.filter(function (b) { return !drawnOps[b.op]; });
      fresh.forEach(function (b) { drawnOps[b.op] = true; });
      // Fix (review): a locked card (question open, step running) dropped every fix; the buttons stay, disabled, with the reason said beside them.
      if (!fresh.length) { return null; }
      const hold = locked ? ctx.t(asked ? "engines.llamastatus.locked.asked" : "engines.llamastatus.locked.busy") : null;
      return el("div", { class: "kit-actions" }, fresh.map(function (b) { return llamaButton(ctx, b, hold); }).concat(hold ? [el("span", { class: "kit-muted", text: hold })] : []));
    };
    // Setup > Models: the section header already says "In use", so the card does not say it a second time.
    const said = ctx.sectionHide && v.status && /^engines\.llamacpp\.in_use(_ollama)?$/.test(v.status.key);
    const body = [v.status && !said ? el("p", { role: "status", text: ctx.t(v.status.key) }) : null];
    // Every warning with its fix directly under it (style guide 7.11).
    v.warnings.forEach(function (w) {
      body.push(el("p", { role: "alert", text: ctx.t(w.key, w.params) }), actions(w.buttons));
    });
    // Activity plan surface 12: a llama.cpp install or download at work is shown by its run line and on Activity.
    if (v.outcome) {
      body.push(el("p", { role: v.outcome.ok ? "status" : "alert" }, [el("span", { text: v.outcome.text }),
        v.outcome.logRef ? kit.button({ copyPath: true, label: ctx.t("kit.run.open_log"), kind: "secondary", icon: "go-to-file", busyOnClick: false,
          onClick: function () { ctx.openRef(v.outcome.logRef); } }) : null]));
      // The log's full path, after a success too: "no log" was reported while one had been written unseen.
      if (v.outcome.logPath) { body.push(muted(ctx.t("engines.llamacpp.log", { path: v.outcome.logPath }))); }
    }
    // The Ollama way's slot stands by the main button when that is the way in use, or when it has something to say
    // (a question, a refused download); otherwise under the model's row in Advanced, where its menu was clicked.
    const tooOld = whole ? tooOldIn(ctx, view, "llamacppOllama", Boolean(asked), warns(v.level)) : null;
    // A warning of the Ollama row holds a Download on either way, so its run bar must not open under closed Advanced.
    const rowWarning = v.warnings.some(function (w) { return w.row; });
    const ollamaUp = Boolean(whole) && (v.way === "ollama" || rowWarning || asked === "llamacppOllama" || Boolean(tooOld));
    // A default clicked here that the llama.cpp model still outranks says so beside the card's buttons.
    const kept = llamaKeptIn(ctx, view, "llamacppOllama", warns(v.level));
    // A default made here says so beside the button that made it, with its Undo.
    body.push(tooOld, kept, changedIn(ctx, view, "llamacppOllama"), v.main ? actions([v.main]) : null, slot("llamacpp"), ollamaUp ? slot("llamacppOllama") : null);
    // The pill counts the model sizes offered inside (fit and too big).
    const sizeCount = v.sizes ? v.sizes.fit.length + v.sizes.tooBig.length : 0;
    const advanced = kit.fold({ id: "engines.llama.advanced", title: ctx.t("engines.llamacpp.advanced"), class: "engines-llama-advanced",
      count: sizeCount, countLabel: kit.tp("engines.count.sizes", sizeCount),
      children: llamaAdvanced(ctx, v, whole, locked, ollamaUp).filter(Boolean) });
    const box = el("div", { class: "engines-blobs engines-llama", "aria-label": ctx.t("engines.llamacpp.title", { name: v.name }) },
      body.concat([advanced.node]).filter(Boolean));
    // An optional offer is plain information; a warning or the model in use is marked.
    const card = v.level === "neutral" ? box : kit.statusFrame(box, v.level);
    // The title is the header of the "Larger model" expander that holds this card, so it is not said twice here.
    return [card];
  }

  /**
   * The larger model's Advanced section on Setup > Models: the Ollama row of the same model (its facts and "..." menu)
   * with its license, and the size list. How to run it (Split or Whole model) and the memory it needs moved to Setup >
   * Engine, "How models run" (llamaWays); the folders are rows of "Folders and disk". Flat headings, no boxes.
   */
  function llamaAdvanced(ctx, v, whole, locked, ollamaUp) {
    const muted = function (text) { return el("p", { class: "kit-muted", text: text }); };
    const out = [];
    if (whole) {
      // The row stands under its own title line (the "..." menu sits there). Its warning and fix are in the default
      // view (on either way), so neither is repeated here.
      const way = v.ways.filter(function (w) { return w.id === "ollama"; })[0] || null;
      const head = el("div", { class: "engines-way-head" }, [el("strong", { text: whole.row.version }),
        way && way.chosen ? el("span", { class: "engines-role", text: ctx.t("engines.llamacpp.way_chosen") }) : null].filter(Boolean));
      out.push(el("div", { class: "engines-way", dataset: { way: "ollama" } },
        [head, modelContent(ctx, Object.assign({}, whole.row, { fix: null, fixText: null }), whole.menuFor, head), ollamaUp ? null : slot("llamacppOllama")].filter(Boolean)));
      if (v.ollama.license) { out.push(muted(ctx.t("engines.llamacpp.license", { license: v.ollama.license }))); }
    }
    out.push(llamaSizes(ctx, v, locked));
    // The folders of llama.cpp (paths, size, free space, Choose Folder, Use Default Folder, Move llama.cpp) are rows of
    // "Folders and disk" on Setup > Engine: each button stands beside the path it changes (rule R1), so none is drawn here.
    return out;
  }

  /**
   * How models run (Setup > Engine): per model, Split or Whole model in Ollama with its recommendation and the Use button
   * of the way, then the memory the split way needs, the PC's memory and the llama.cpp program line. Moved out of the
   * larger model's Advanced section when the model choice moved to Setup > Models; the runtime part stays here.
   * *whole* is the Ollama row of the same model (null when the list has none). The slot below takes the run bar and
   * question of the way's buttons.
   */
  function llamaWays(ctx, v, whole, locked) {
    const muted = function (text) { return el("p", { class: "kit-muted", text: text }); };
    const out = [];
    if (whole && v.ways.length) {
      out.push(el("h4", { class: "engines-blobs-head", text: ctx.t("engines.llamacpp.way_title") }));
      v.ways.forEach(function (way) {
        const head = el("div", { class: "engines-way-head" }, [el("strong", { text: ctx.t(WAY_KEYS[way.id]) }),
          way.chosen ? el("span", { class: "engines-role", text: ctx.t("engines.llamacpp.way_chosen") }) : null,
          way.recommended ? el("span", { class: "engines-small", text: ctx.t("engines.llamacpp.recommended") }) : null].filter(Boolean));
        const kids = [head, way.why ? muted(ctx.t(way.why)) : null,
          way.pick && !locked ? el("div", { class: "kit-actions" }, [llamaButton(ctx, way.pick)]) : null];
        out.push(el("div", { class: "engines-way", dataset: { way: way.id } }, kids.filter(Boolean)));
      });
    }
    out.push(muted(ctx.t("engines.llamacpp.intro")));
    out.push(el("p", { text: ctx.t("engines.llamacpp.needs", { ram: gb(v.quant.ramGb) }) }));
    if (v.pc.ramGb !== null) { out.push(muted(ctx.t("engines.llamacpp.pc", { ram_gb: v.pc.ramGb }))); }
    // A program that is there but gives no build is not "not installed". When the status card warns about it (with
    // Install llama.cpp), the fact is not said again here; otherwise it is plain information.
    if (!v.warnings.some(function (w) { return w.key === "engines.llamacpp.server_broken"; })) {
      out.push(muted(v.server.build === null ? ctx.t(v.server.found ? "engines.llamacpp.server_unread" : "engines.llamacpp.server_none", { min: v.server.min })
        : ctx.t("engines.llamacpp.server", { build: v.server.build, min: v.server.min })));
    }
    // The run bar and question of a way's button open here, on the screen where it was clicked.
    out.push(slot("llamacpp"));
    return [el("div", { class: "engines-blobs engines-llama", "aria-label": ctx.t("engines.how.title") }, out)];
  }

  /**
   * The Ollama program folder (extension/src/screens/tabs/enginesProgram.ts): where the program is, the check of a
   * picked folder, Move Ollama and Finish Recovery. One card, one marker: every warning in it has its fix button (or
   * the tool's sentence says what to do) right beside it. The confirmation bar and the run bar open in its slot.
   */
  function programButton(ctx, b, kind) {
    return kit.button({ label: ctx.t(b.label, b.params || {}), kind: kind || "secondary", busyOnClick: false,
      onClick: function () {
        ctx.op(b.op, b.args || null);
        // Show Model Folders lands on the model folder tools just below, where the scan result is drawn.
        if (b.op === "programModels") { focusBlobs(); }
      } });
  }

  /** A record's date and time on a 12-hour clock, in the screen's language. */
  function signinTime(stamp) {
    const ms = Date.parse(stamp || "");
    if (!ms) { return ""; }
    return new Date(ms).toLocaleString(root.document.documentElement.getAttribute("lang") || "en",
      { month: "short", day: "numeric", year: "numeric", hour: "numeric", minute: "2-digit", hour12: true });
  }

  /** The Start Ollama at sign-in card: what happens now, how the last start went, the commands and the buttons. */
  function signinPart(ctx, s, asked) {
    const muted = function (text) { return el("p", { class: "kit-muted", text: text }); };
    const children = [el("p", { role: "status", text: ctx.t(s.line) }),
      // The last sign-in start sits right under the state, above its fix button.
      s.last ? el("p", { role: "status", text: ctx.t(s.last.line, { time: signinTime(s.last.time), seconds: s.last.seconds }) }) : null,
      s.command ? el("p", {}, [el("code", { class: "engines-blobs-path", text: s.command })]) : null,
      s.runs ? muted(ctx.t("engines.signin.runs", { command: s.runs })) : null]
      // The other entries by name, each with where the person changes it, then the sources that could not be read.
      .concat(s.others.map(function (o) { return muted(ctx.t(o.line, { name: o.name })); }))
      .concat(s.unread.map(function (key) { return muted(ctx.t(key)); }))
      .concat([s.note ? el("p", { class: "kit-muted", role: "status", text: s.note }) : null,
        // The question takes the buttons' place while it is open.
        !asked && s.buttons.length ? el("div", { class: "kit-actions" }, s.buttons.map(function (b) {
          // A token button (Start Ollama) is the kit's own: its click gate, its note, and the mark that lets
          // the run bar's copy step aside. The others are this tab's own ops.
          if (b.token) { return kit.fixButton({ label: ctx.t(b.label), token: b.token, note: b.note }, ctx); }
          return kit.button({ label: ctx.t(b.label), kind: "text-action", busyOnClick: true, onClick: function () { ctx.op(b.op, b.args || null); } });
        })) : null,
        slot("signin")]);
    const box = el("div", { class: "engines-blobs", "aria-label": ctx.t("engines.signin.title") }, children.filter(Boolean));
    // Plain information stays unframed: only a state that needs the person, or a working entry, is marked.
    const card = s.level === "neutral" ? box : kit.statusFrame(box, s.level);
    // The section's header already carries the title, so the card has no heading of its own.
    return card;
  }

  /**
   * One result line of a model's checks: its status icon, label and value, then the detail and the fix as muted
   * text. A line with level attention or problem always has a fix (enginesChecks.ts draws one without it neutral).
   */
  function checkLine(line, next) {
    return el("li", { class: "engines-check-line" }, [
      kit.status({ level: line.level, compact: true }).node,
      el("strong", { text: line.label }), el("span", { text: " " + line.value }),
      line.detail ? el("p", { class: "kit-muted", text: line.detail }) : null,
      // The card's closing sentence is the first fix: a fix is said once per card, never twice.
      line.fix && line.fix !== next ? el("p", { class: "kit-muted", text: line.fix }) : null]);
  }

  /** One model's card in the Model checks section: version, verdict, the checks, what to do next, Check This Model. */
  function checkCard(ctx, c, heading) {
    // Inside a model's own section the card is headed by what it holds, since the section already names the model.
    const kids = [el("h3", { class: "engines-section-title", text: heading || c.version })];
    if (c.unchecked) {
      // No record yet: one neutral sentence says when checks run and what the button does.
      kids.push(el("p", { class: "kit-muted", role: "status", text: ctx.t("engines.checks.none") }));
    } else {
      // One status icon with the verdict; neutral stays an outline circle, never a warning.
      kids.push(el("p", { class: "engines-check-headline", role: "status" },
        [kit.status({ level: c.level, compact: true }).node, el("span", { text: " " + (c.headline || "") })]));
      if (c.ran) {
        // The tool's own 12-hour time and length of the run.
        kids.push(el("p", { class: "kit-muted", text: c.ran.elapsed ? ctx.t("engines.checks.ran", { time: c.ran.time, elapsed: c.ran.elapsed })
          : ctx.t("engines.checks.ran_time", { time: c.ran.time }) }));
      }
      if (c.lines.length) { kids.push(el("ul", { class: "engines-check-lines" }, c.lines.map(function (line) { return checkLine(line, c.next); }))); }
      if (c.next) { kids.push(el("p", { text: c.next })); }
      c.waiting.forEach(function (w) { kids.push(el("p", { class: "kit-muted", text: w })); });
    }
    // The tooltip says what the check does and, once measured, the speed it found.
    const tip = ctx.t("engines.checks.check_tip") + (c.speed ? " " + ctx.t("engines.checks.speed_tip", { value: c.speed }) : "");
    const buttons = [kit.button({ label: ctx.t(c.button.label), kind: "secondary", title: tip, onClick: function () { ctx.op(c.button.op, c.button.args); } })];
    // The log is offered only when the run wrote one.
    if (c.logRef) {
      buttons.push(kit.button({ copyPath: true, label: ctx.t("kit.run.open_log"), kind: "secondary", icon: "go-to-file", busyOnClick: false,
        onClick: function () { ctx.openRef(c.logRef); } }));
    }
    kids.push(el("div", { class: "kit-actions" }, buttons));
    return el("div", { class: "engines-check-card", role: "group", "aria-label": ctx.t("engines.checks.card", { version: c.version }) }, kids);
  }

  /** The Model checks section's body: one card per installed model, then the run slot of the Check This Model click. */
  function checksPart(ctx, v) {
    return v.cards.map(function (c) { return checkCard(ctx, c); }).concat([slot("checks")]);
  }

  function programPart(ctx, p, asked) {
    const children = [el("p", {}, [el("span", { text: ctx.t("engines.program.folder") + " " }),
      el("code", { class: "engines-blobs-path", text: p.folder })])];
    // A move that stopped part way: the sentence and the one button that brings a working Ollama back. Gray (UX
    // redesign 5.2): the headline keeps the tab's one blue button.
    if (p.unfinished) {
      children.push(el("p", { role: "alert", text: ctx.t("engines.program.unfinished", { old: p.unfinished.old, new: p.unfinished.target }) }),
        el("div", { class: "kit-actions" }, [asked ? null : programButton(ctx, p.unfinished.recover)]));
    }
    // A folder check is a read and keeps its line; moving Ollama is a run, shown by its run line and on Activity
    // (Activity plan surface 12).
    if (p.busy === "checking") {
      children.push(el("p", { class: "kit-muted", role: "status" }, [kit.spinner(), el("span", { text: " " + ctx.t("engines.program.checking") })]));
    }
    // The picked folder's check: the tool's own sentence (what is wrong and what to do), then its fix buttons.
    if (p.check) {
      children.push(el("p", {}, [el("span", { text: ctx.t("engines.program.target") + " " }), el("code", { class: "engines-blobs-path", text: p.check.target })]),
        el("p", { role: p.check.ok ? "status" : "alert", text: p.check.text }));
      if (p.check.fixes.length) {
        children.push(el("div", { class: "kit-actions" }, p.check.fixes.map(function (b) { return programButton(ctx, b); })));
      }
    }
    if (p.outcome) {
      children.push(el("p", { role: p.outcome.ok ? "status" : "alert" }, [el("span", { text: p.outcome.text }),
        p.outcome.logRef ? kit.button({ copyPath: true, label: ctx.t("kit.run.open_log"), kind: "secondary", icon: "go-to-file", busyOnClick: false,
          onClick: function () { ctx.openRef(p.outcome.logRef); } }) : null]));
      if (p.outcome.fixes.length) {
        children.push(el("div", { class: "kit-actions" }, p.outcome.fixes.map(function (b) { return programButton(ctx, b); })));
      }
    }
    // Move Ollama is the card's forward step; Choose New Folder stays beside it. Both step aside while the bar asks.
    // Fix: Choose New Folder was blue whenever no move was ready, so an optional step outranked the whole tab.
    // An unfinished move hides them too: Finish Recovery comes first, and a new check would only refuse.
    // Fix: a refused folder showed "Choose Another Folder…" and "Choose New Folder…", two buttons for one act.
    const another = [].concat(p.check ? p.check.fixes : [], p.outcome ? p.outcome.fixes : [])
      .some(function (b) { return b.op === p.choose.op; });
    // Move Ollama is gray as well (UX redesign 5.2, one blue button per tab, the headline's).
    if (!asked && !p.busy && !p.unfinished && (p.move || !another)) {
      children.push(el("div", { class: "kit-actions" }, [p.move ? programButton(ctx, p.move) : null,
        another ? null : programButton(ctx, p.choose, "secondary")]));
    }
    children.push(slot("program"));
    const box = el("div", { class: "engines-blobs", "aria-label": ctx.t("engines.program.section") }, children);
    // Neutral until there is something to report: the idle card is plain information, never a warning.
    const card = p.check || p.outcome || p.unfinished ? kit.statusFrame(box, p.level) : box;
    return [el("h3", { class: "engines-section-title", text: ctx.t("engines.program.section") }),
      el("p", { class: "kit-muted", text: ctx.t("engines.program.intro") }), card];
  }

  /** A button of the logs-and-downloads card: a one-click token (acts on this click) or an op that asks first. */
  function dataButton(ctx, b) {
    const label = ctx.t(b.label, b.params || {});
    if (b.token) { return kit.fixButton({ label: label, token: b.token }, ctx); }
    return kit.button({ label: label, kind: "secondary", busyOnClick: false, onClick: function () { ctx.op(b.op, b.args || null); } });
  }

  /**
   * Ollama's logs and downloads (extension/src/screens/tabs/enginesData.ts): sizes and the files behind them, Clean Up,
   * old copies, and Move Ollama Logs and Downloads with Undo Move. One card; every warning in it has its fix button or
   * a sentence saying what to do. The confirmation and run bars open in its slot. Every path is linked by the kit.
   */
  function dataPart(ctx, d, asked) {
    const path = function (text) { return el("code", { class: "engines-blobs-path", text: text }); };
    const muted = function (text) { return el("p", { class: "kit-muted", text: text }); };
    // Buttons step aside while the card asks a question or works, so nothing can be started twice.
    const free = !asked && !d.busy;
    const row = function (buttons) {
      const shown = buttons.filter(Boolean);
      return free && shown.length ? el("div", { class: "kit-actions" }, shown.map(function (b) { return dataButton(ctx, b); })) : null;
    };
    const children = [el("p", {}, [path(d.folder), d.exists ? el("span", { text: " \u00b7 " + d.total }) : null])];
    if (d.exists) {
      children.push(el("p", { text: ctx.t("engines.data.parts", { logs: d.logs, downloads: d.downloads }) }));
    } else if (!d.unfinished && !d.missing && !d.readError) {
      children.push(muted(ctx.t("engines.data.none")));
    }
    // Moved: plain information, where the files really are.
    if (d.linkedTo) {
      children.push(el("p", { class: "kit-muted" }, [el("span", { text: ctx.t("engines.data.moved_to") + " " }), path(d.linkedTo)]));
    }
    if (d.files.length) {
      // Through kit.fold (not a raw details element) so the header shows how many files are listed.
      children.push(kit.fold({ id: "engines.data.files", title: ctx.t("engines.data.files"), class: "engines-blobs-why",
        count: d.files.length, countLabel: kit.tp("engines.count.files", d.files.length), children: [
          el("ul", { class: "engines-blobs-list" }, d.files.map(function (f) {
            return el("li", { class: "engines-blobs-file" }, [path(f.path),
              el("span", { text: " " + (f.inUse ? ctx.t("engines.data.file_in_use", { size: f.size }) : f.size) })]);
          }))] }).node);
    }
    if (d.unfinished) {
      children.push(el("p", { role: "alert", text: ctx.t("engines.data.unfinished") }), row([d.unfinished.button]));
    }
    if (d.missing) {
      // With no backup no button can bring the files back: the sentence says what to do.
      children.push(el("p", { role: "alert", text: ctx.t(d.missing.button ? "engines.data.missing_backup" : "engines.data.missing", { folder: d.missing.target }) }),
        row([d.missing.button]));
    }
    if (d.readError) {
      children.push(el("p", { role: "alert", text: ctx.t("engines.data.read_error", { error: d.readError }) }));
    }
    // A check of the new folder and starting Ollama are quick and keep their line; moving, undoing, finishing a move
    // and deleting are runs, shown by their run line and on Activity (Activity plan surface 12).
    if (d.busy === "checking" || d.busy === "starting") {
      children.push(el("p", { class: "kit-muted", role: "status" }, [kit.spinner(), el("span", { text: " " + ctx.t("engines.data.busy." + d.busy) })]));
    }
    if (d.outcome) {
      children.push(el("p", { role: d.outcome.ok ? "status" : "alert" }, [el("span", { text: d.outcome.text }),
        d.outcome.logRef ? kit.button({ copyPath: true, label: ctx.t("kit.run.open_log"), kind: "secondary", icon: "go-to-file", busyOnClick: false,
          onClick: function () { ctx.openRef(d.outcome.logRef); } }) : null]));
      // Undo Move and Finish Recovery already stand in the card, so a fix never repeats them.
      children.push(row(d.outcome.fixes));
    }
    // A large log Ollama holds: information with the one way to clear it.
    if (d.bigLog) {
      children.push(el("p", {}, [path(d.bigLog.path), el("span", { text: " " + ctx.t("engines.data.big_log", { size: d.bigLog.size }) })]),
        row([d.bigLog.button]));
    }
    // Server logs still on the system drive: the plain sentence and its fix button in this card (style guide 7.11).
    if (d.serverLogs) {
      children.push(el("p", { role: "alert", text: ctx.t(d.serverLogs.kind === "held" ? "engines.data.logs_held" : "engines.data.logs_waiting",
        { size: d.serverLogs.size, count: d.serverLogs.count }) }), row([d.serverLogs.button]));
    }
    // Where the server logs are now (information; the path opens the folder).
    if (d.toolLogs) {
      children.push(el("p", { class: "kit-muted" }, [el("span", { text: ctx.t("engines.data.logs_now") + " " }), path(d.toolLogs.folder),
        el("span", { text: " \u00b7 " + d.toolLogs.size })]));
    }
    d.copies.forEach(function (c) {
      children.push(el("p", {}, [el("span", { text: ctx.t("engines.data.copy") + " " }), path(c.path), el("span", { text: " \u00b7 " + c.size })]),
        row([c.button]));
    });
    children.push(row([d.clean, d.move, d.undo]));
    // What the move does with the original, said before the click.
    if (free && d.move) { children.push(muted(ctx.t("engines.data.move_hint"))); }
    children.push(slot("ollamaData"));
    const box = el("div", { class: "engines-blobs", "aria-label": ctx.t("engines.data.section") }, children.filter(Boolean));
    const card = d.level === "attention" ? kit.statusFrame(box, d.level) : box;
    return [el("h3", { class: "engines-section-title", text: ctx.t("engines.data.section") }), card];
  }

  /**
   * One closed section of the tab: a kit fold with lines below its header that keep the fix of a warning
   * inside it in view while it is closed (style guide 7.11 without opening anything on a warning).
   */
  function section(name, title) {
    const fixBox = el("div", { class: "engines-closed-fix", hidden: true });
    let fixSig = null;
    // How many fix lines the box holds; none means nothing to show under the header.
    let lines = 0;
    let fold = null;
    // One entry per fix line: its element and, when given, a test for "the warning's own card is on screen".
    let drawnLines = [];
    /**
     * A fix line shows while the section is closed. Open, it is hidden only when the warning's own control is on
     * screen (a line's `inside()` is true). Fix: the Models header kept its warning mark while the section was open
     * and the larger model's expander inside it was closed, so the mark had no sentence and no button anywhere.
     * A line with no `inside` keeps the old rule (hidden whenever the section is open).
     */
    function sync() {
      const sectionOpen = fold.isOpen();
      drawnLines.forEach(function (d) { d.node.hidden = sectionOpen && (!d.inside || d.inside()); });
      fixBox.hidden = !lines || drawnLines.every(function (d) { return d.node.hidden; });
    }
    fold = kit.fold({ id: "engines.fold." + name, title: title, count: 0, class: "engines-fold", onToggle: sync });
    const node = el("div", { class: "engines-section engines-section-" + name }, [fold.node, fixBox]);
    /** Open without remembering it: a click elsewhere asked for something inside. */
    function open() { fold.reveal(); sync(); }
    node.engineReveal = open;
    return { node: node, body: fold.body, open: open, sync: sync,
      defaultOpen: function (on) { fold.defaultOpen(on); sync(); },
      /** Header level, count (a pill named by countLabel) and note, and the closed fixes; the lines are rebuilt only when their data changed. */
      update: function (spec) {
        // fact: the pill of a section whose content cannot be counted (sign-in on/off, speed test state).
        fold.update({ level: spec.level, count: spec.count, countLabel: spec.countLabel, fact: spec.fact, note: spec.note });
        const key = sig(spec.fixes.map(function (f) { return [f.text, f.key]; }));
        if (key !== fixSig) {
          fixSig = key;
          fixBox.replaceChildren();
          lines = spec.fixes.length;
          drawnLines = [];
          spec.fixes.forEach(function (f) {
            const lineNode = el("div", { class: "engines-closed-line" }, [el("span", { text: f.text }), f.control ? f.control(open) : null]);
            drawnLines.push({ node: lineNode, inside: null });
            kit.append(fixBox, lineNode);
          });
        }
        // The tests are refreshed on every update (they are functions, so they are not part of the change key).
        spec.fixes.forEach(function (f, i) { if (drawnLines[i]) { drawnLines[i].inside = f.inside || null; } });
        sync();
      } };
  }

  /**
   * A labeled expander inside an open section (UI density limit: an opened section shows about six controls, the
   * rest sit one click deeper). Nothing is removed: what used to stand open in the section is the body of this
   * expander, and its header says what is inside, with a count where there is one. It opens by itself while its
   * content holds a warning, a question or a running step (style guide 7.11: a warning is never hidden from its
   * fix), and a person's own open or close is remembered by the kit's fold memory.
   */
  function more(name, onToggle) {
    // onToggle lets the section around it recheck which of its fix lines are still needed under its header.
    const fold = kit.fold({ id: "engines.more." + name, title: "", count: 0, class: "engines-more", onToggle: onToggle });
    // A click elsewhere (a link, a question) that needs something inside opens it without remembering the choice.
    fold.node.engineReveal = function () { fold.reveal(); if (onToggle) { onToggle(true); } };
    return { node: fold.node, body: fold.body, isOpen: fold.isOpen, open: function () { fold.reveal(); if (onToggle) { onToggle(true); } },
      /** Header words, the count of what is inside (a pill named by countLabel), the worst level inside and whether to start open. */
      update: function (spec) {
        fold.update({ title: spec.title, count: spec.count === undefined ? null : spec.count, countLabel: spec.countLabel, fact: spec.fact, level: spec.level || null });
        fold.defaultOpen(Boolean(spec.open));
      } };
  }

  /**
   * A closed section's fix button: it opens the section, then acts, so progress and results are in view. Fix (UX
   * redesign 5.2): the callers passed the blue "action" kind, so the Engine tab showed up to four blue buttons beside
   * its headline's primary; every caller passes "secondary" now.
   */
  function closedButton(label, kind, act, copyPath) {
    return function (open) {
      return kit.button({ label: label, kind: kind, busyOnClick: false, copyPath: Boolean(copyPath), onClick: function () { open(); act(); } });
    };
  }

  /** True for a level that is a warning or a failure. */
  function warns(level) { return level === "attention" || level === "problem"; }

  /** The worst level of the fixes listed, or null: a closed header is marked only when something is wrong. */
  function warnLevel(fixes) {
    // A line no button or sentence of "what to do" can clear is plain information, so it never raises a mark (style guide 7.11).
    const marked = fixes.filter(function (f) { return !f.info; });
    if (marked.some(function (f) { return f.level === "problem"; })) { return "problem"; }
    return marked.length ? "attention" : null;
  }

  /** The fix of the Models section: the first model row with a warning, with the row's own fix. */
  function modelFixes(ctx, view) {
    const m = view.models.filter(function (r) { return warns(r.level); })[0];
    if (!m) { return []; }
    const fix = m.fix;
    const line = { level: m.level, text: ctx.t("engines.fold.warning", { name: m.version, word: m.word ? ctx.t(m.word) : "" }), key: [fix, m.fixText], control: null };
    if (fix) {
      // Fix (UX redesign 5.2): one blue button per tab, the headline's; a fix under a closed header is gray.
      line.control = closedButton(actionLabel(ctx, fix), "secondary", function () {
        if (fix.scrollTo) { scrollToPart(fix.scrollTo); return; }
        ctx.op(fix.op, fix.args || null);
      });
    } else if (m.fixText) {
      // No button can pick another model for the row: the sentence says where to look.
      line.control = function () { return el("span", { class: "kit-muted", text: ctx.t(m.fixText) }); };
    }
    return [line];
  }

  /**
   * The fix of the larger model's card while Models is closed: its first warning with that warning's button, else a
   * failed step's sentence with the button that tries again (else Open Log). The card itself holds the same controls.
   * A warning of the model's Ollama row is left to the model rows' own line, so it is not said twice. The retry
   * button is taken only on the split way: every step that can fail here is llama.cpp's, so the Ollama way's button
   * (a multi-GB download) would not try it again.
   */
  function llamaFixes(ctx, v) {
    if (!v) { return []; }
    const w = v.warnings.filter(function (x) { return !x.row; })[0] || null;
    const failed = v.outcome && !v.outcome.ok ? v.outcome : null;
    if (!w && !failed) { return []; }
    const b = w ? w.buttons[0] : v.way === "split" ? v.main || v.folderButtons[0] : null;
    const log = failed && failed.logRef;
    const text = ctx.t("engines.fold.warning", { name: v.name, word: w ? ctx.t(w.key, w.params) : failed.text });
    let control = null;
    if (b) {
      control = closedButton(ctx.t(b.label, b.params || {}), "secondary", function () { ctx.op(b.op, llamaArgs(b)); });
    } else if (!w && log) {
      control = closedButton(ctx.t("kit.run.open_log"), "secondary", function () { ctx.openRef(log); }, true);
    }
    // The warning's own card is on screen only while the larger model's expander is open; closed (a choice the person
    // made), the sentence and its button must stay under the Models header or the header's mark has no reason.
    // With no button to press the sentence is information only: the card names the cause, no mark is raised.
    // (The caller adds the "is the card on screen" test: only the tab's closure knows its expanders.)
    return [{ level: "attention", text: text, key: [b, log, text], control: control, info: !control }];
  }

  /** The fix of the sign-in section: its state sentence with its first button. */
  function signinFixes(ctx, s) {
    if (!s || !warns(s.level)) { return []; }
    const b = s.buttons[0];
    // Fix: with sign-in on and a failed last start, the line said "Ollama starts when you sign in", not the problem.
    const text = s.lastIsCause ? ctx.t(s.last.line, { time: signinTime(s.last.time), seconds: s.last.seconds }) : ctx.t(s.line);
    // A failed start with no Start button says where to go; Turn Off (the first button then) is not its fix.
    const fixless = !b || (s.lastIsCause && !b.token);
    return [{ level: s.level, text: text, key: [s.buttons, text],
      // A state no button clears already says what to do and where in its sentence.
      control: fixless ? null : function (open) {
        // A token button (Start Ollama) is the kit's own, with its trusted-click gate.
        if (b.token) { return kit.fixButton({ label: ctx.t(b.label), token: b.token, note: b.note }, ctx); }
        return closedButton(ctx.t(b.label), "secondary", function () { ctx.op(b.op, b.args || null); })(open);
      } }];
  }

  /**
   * The fix lines of the Model checks section while it is closed: each model whose verdict needs the person, with the
   * tool's own sentence saying what to do. The section opens by itself on such a verdict, so this shows only after
   * the person closed it.
   */
  function checksFixes(v) {
    if (!v) { return []; }
    return v.cards.filter(function (c) { return warns(c.level); }).map(function (c) {
      return { level: c.level, text: c.version + ": " + (c.next || c.headline || ""), key: [c.tag, c.level, c.next], control: null };
    });
  }

  /** The fixes of the online engines section: one line per service or engine with a warning. */
  function onlineFixes(ctx, rows, reveal) {
    return rows.filter(function (r) { return warns(r.level); }).map(function (r) {
      const act = (r.actions || [])[0];
      const line = { level: r.level, text: ctx.t("engines.fold.warning", { name: r.name || ctx.t("engines.engines.title"), word: ctx.t(r.word) }), key: [r.id, r.key, act], control: null };
      if (r.key && !r.key.stored && r.key.canSet) {
        // A key has to be typed: the button opens the section at the row and puts the cursor in its field.
        line.control = closedButton(ctx.t("engines.action.key_open"), "secondary", function () { reveal(r.id); });
      } else if (act) {
        line.control = closedButton(ctx.t(act.label, act.params || {}), "secondary", function () { ctx.op(act.op, act.args || null); });
      }
      return line;
    });
  }

  /** The fix of the logs-and-downloads card while "Folders and disk" is closed: its first warning and that fix. */
  function dataFixes(ctx, d) {
    if (!d || !warns(d.level)) { return []; }
    let text = "";
    let b = null;
    if (d.unfinished) {
      text = ctx.t("engines.data.unfinished");
      b = d.unfinished.button;
    } else if (d.missing) {
      b = d.missing.button;
      text = ctx.t(b ? "engines.data.missing_backup" : "engines.data.missing", { folder: d.missing.target });
    } else if (d.readError) {
      text = ctx.t("engines.data.read_error", { error: d.readError });
    } else if (d.outcome) {
      text = d.outcome.text;
      b = d.outcome.fixes[0] || null;
    }
    return [{ level: d.level, text: text, key: [text, b], control: !b ? null : function (open) {
      // A one-click button keeps its own token, so the click counts as the person's; the section opens to show it run.
      if (b.token) {
        const button = dataButton(ctx, b);
        kit.listen(button, "click", "engines fix button: open its section", open);
        return button;
      }
      return closedButton(ctx.t(b.label, b.params || {}), "secondary", function () { ctx.op(b.op, b.args || null); })(open);
    } }];
  }

  /** The fixes of "Folders and disk": logs and downloads, program move, unused files and low disk. */
  function folderFixes(ctx, view) {
    const out = dataFixes(ctx, view.ollamaData);
    const p = view.program;
    if (p && warns(p.level)) {
      const refused = p.check && !p.check.ok ? p.check : null;
      const b = p.unfinished ? p.unfinished.recover : refused ? refused.fixes[0] : p.outcome && p.outcome.fixes[0];
      const text = p.unfinished ? ctx.t("engines.program.unfinished", { old: p.unfinished.old, new: p.unfinished.target })
        : refused ? refused.text : p.outcome ? p.outcome.text : "";
      out.push({ level: p.level, text: text, key: b || null, control: !b ? null : closedButton(ctx.t(b.label, b.params || {}), "secondary", function () {
        ctx.op(b.op, b.args || null);
        if (b.op === "programModels") { focusBlobs(); }
      }) });
    }
    const blobs = view.blobs;
    if (blobs && warns(blobs.level)) {
      const failed = blobs.outcome && !blobs.outcome.ok ? blobs.outcome : null;
      const blocked = blobs.result && blobs.result.blocked;
      // A failed or blocked scan is cleared by scanning again; a warning on one folder row is cleared at that row.
      const again = Boolean((failed && !failed.fixed) || (!failed && blocked));
      out.push({ level: blobs.level,
        text: failed ? failed.text : blocked ? blobsSay(ctx, blocked) : ctx.t("engines.fold.folder_warning"),
        key: [again, blobs.scan],
        control: closedButton(again ? ctx.t(blobs.scan.label, blobs.scan.params || {}) : ctx.t("engines.diskrow.show"), "secondary", function () {
          if (again) { ctx.op(blobs.scan.op, blobs.scan.args || null); }
          focusBlobs();
        }) });
    }
    if (view.machine.storePath && view.machine.lowDisk) {
      // The row's own warning and its Change Folder button are always drawn, so the button only brings them into view.
      out.push({ level: "attention", text: ctx.t("engines.folder.low_short"), key: "disk",
        control: closedButton(ctx.t("engines.folder.show_steps"), "secondary", function () { scrollToPart("folderRows"); }) });
    }
    return out;
  }

  /**
   * The fix of "About the model list" (Setup > Models) while it is closed: the online lookup that failed or found no
   * network, with Look Online Now. It moved here from "Folders and disk" with the section it belongs to.
   */
  function aboutFixes(ctx, view) {
    const online = view.online;
    if (!online || (online.state !== "failed" && online.state !== "offline")) { return []; }
    const look = online.lookNow;
    return [{ level: "attention", text: ctx.t(online.state === "failed" ? "engines.online.failed" : "engines.online.offline"), key: look,
      control: !look ? null : closedButton(ctx.t(look.label), "secondary", function () { ctx.op(look.op, null); }) }];
  }

  /**
   * The section that holds each confirmation anchor: a question must never open inside a closed section. One map per
   * screen (W4): the anchors of the model tools open Setup > Models' sections, the runtime's open Setup > Engine's.
   */
  const MODELS_SECTION = { llamacpp: "models", llamacppOllama: "models", table: "models", checks: "checks", speed: "speed", about: "about" };
  const ENGINE_SECTION = { llamacpp: "how", signin: "signin", engines: "online", settings: "online", program: "folders", ollamaData: "folders" };

  /**
   * The expander inside a section that holds each confirmation anchor: a question must never open inside a closed
   * expander either (the section's own map above opens the section, this one the expander).
   */
  const MODELS_MORE = { llamacpp: "llama", llamacppOllama: "llama" };
  const ENGINE_MORE = { settings: "online", program: "files", ollamaData: "files" };

  /** How many model rows (and service rows) the open section shows before "More ..." (the density limit). */
  const SHOWN_ROWS = 2;
  const SHOWN_SERVICES = 2;

  /**
   * One screen's drawing. *variant* is "engine" (Setup > Engine, the default) or "models" (the model tools drawn on
   * Setup > Models, mounted by benchmark.js). Both draw from the same view model; each mounts only the parts that belong
   * to it, so a section is on one screen and never on both.
   */
  function create(variant) {
    const MODELS = variant === "models";
    const parts = {};
    let holder = null;
    let first = null;
    let lastView = null;
    let models = null;
    // The closed model groups (Older, Too big for this PC): a list of their own, drawn after the larger model.
    let foldedModels = null;
    let engines = null;
    // The tab's closed sections by name: models, signin, online, folders.
    const sections = {};
    // The labeled expanders inside the sections by name: llama, settings, online, files, cleanup, about.
    const mores = {};
    // The service rows past the first few, drawn inside the online expander.
    let moreEngines = null;
    // Setup > Models only: the place between the top parts and the sections where the compare cards are mounted.
    let between = null;
    let tests = null;
    // The last "show the model folders" request seen, so each request opens the section once.
    let shownFolders = 0;
    const menus = {};
    const drawn = {};
    // Whether the person opened the change-folder help (it is always open while the disk is low).
    // The open confirmation's bar and the data it was drawn from (see placeConfirm).
    let confirmNode = null;
    let confirmKey = null;

    const contents = {};
    // Setup > Models: the nodes of the newest draw, for the per-model sections.
    let modelNodes = null;
    // True when the host draws one section per model (benchmark.js): the rows, the larger model and the checks go to it.
    let hosted = false;

    /**
     * A row's content node, made again only when the row's own data changed. The list puts the same
     * node back on every update, so a half-typed service key or an open menu survives another row's
     * new result (owner ruling: one result never replaces another's).
     */
    function cached(id, data, make) {
      const key = sig(data);
      if (!contents[id] || contents[id].key !== key) { contents[id] = { key: key, node: make() }; }
      return contents[id].node;
    }

    /** A part's holder, made once and kept in order. */
    function part(name, tag) {
      // The "engines-part-" prefix keeps a part's class apart from its content's classes: with the
      // plain "engines-" prefix the "flow" part got the flowchart's own grid class, so the title and
      // the step list became two cramped grid columns and the four steps were crushed to slivers.
      if (!parts[name]) { parts[name] = el(tag || "div", { class: "engines-part engines-part-" + name, dataset: { anchor: "part-" + name } }); }
      return parts[name];
    }

    /** Redraw a part only when its own data changed (one result never redraws another's part). */
    function redraw(name, data, draw) {
      const key = sig(data);
      if (drawn[name] === key) { return; }
      drawn[name] = key;
      const node = part(name);
      node.replaceChildren();
      const content = data === null || data === undefined ? null : draw(data);
      if (content) { kit.append(node, content); }
      node.hidden = !content;
    }

    /**
     * Draw the open confirmation inside its card's slot, replacing the control that asked. Without an
     * anchor, or when the card is not drawn, it falls back to the top part so a question is never lost.
     * Kept between redraws: the bar is rebuilt only when the question changes or its slot was replaced.
     */
    function placeConfirm(ctx, view) {
      const c = view.confirm || null;
      const key = sig(c);
      const slotNode = c && c.anchor ? ownSlots().filter(function (n) { return n.dataset.anchor === c.anchor; })[0] : null;
      const top = part("confirm");
      // On Setup > Models a question with no slot here belongs to the compare cards beside this one, which place it
      // themselves (benchmark.js); only the Engine screen falls back to its top part.
      const target = slotNode || (MODELS ? null : top);
      if (!target) {
        if (confirmNode && confirmNode.parentNode) { confirmNode.remove(); }
        confirmNode = null;
        confirmKey = key;
        return;
      }
      if (confirmKey === key && confirmNode && confirmNode.parentNode === target) { return; }
      if (confirmNode && confirmNode.parentNode) { confirmNode.remove(); }
      confirmNode = null;
      confirmKey = key;
      top.hidden = true;
      if (!c) { return; }
      confirmNode = ctx.confirmBar({ id: c.id, text: c.text, label: c.action });
      target.appendChild(confirmNode);
      if (target === top) { top.hidden = false; }
      // A closed section, expander or fold around the slot opens, so the question is in view where it was asked.
      for (let at = target; at; at = at.parentNode) { if (at.engineReveal) { at.engineReveal(); } }
    }

    /** The run slots drawn by this screen's own parts (not the compare cards that Setup > Models draws between them). */
    function ownSlots() {
      return Array.prototype.slice.call(holder.querySelectorAll(".run-slot")).filter(function (n) {
        // Fix: a model row's slots moved into the compare screen's sections, so "not inside it" no longer means "mine":
        // a slot under a node this screen handed over (engines-owned) is still this screen's.
        for (let up = n; up; up = up.parentNode) {
          if (up.classList && up.classList.contains("engines-owned")) { return true; }
          // The compare screen's own places: between the parts, and its output test inside More.
          if (up === between || up === tests) { return false; }
        }
        return true;
      });
    }

    /** A node of this screen in a wrapper that marks its question slots as this screen's own. */
    function owned(id, node) {
      if (!contents["own:" + id] || contents["own:" + id].node.firstChild !== node) {
        contents["own:" + id] = { node: el("div", { class: "engines-owned" }, [node]) };
      }
      return contents["own:" + id].node;
    }

    /** What the compare screen puts into its per-model sections: the lines above them, each row, the larger model and the checks. */
    function sectionNodes(ctx, view, ordered, wholeRow, withSettings) {
      const rows = ordered.map(function (m) {
        const row = Object.assign(withSettings(m), { hide: ctx.sectionHide ? ctx.sectionHide(m) : null });
        return { data: row, node: owned("model:" + m.tag, cached("model:" + m.tag, row, function () { return modelContent(ctx, row, menuFor(ctx)); })) };
      });
      const checks = (view.checks ? view.checks.cards : []).map(function (c) {
        return { data: c, node: owned("check:" + c.tag, cached("check:" + c.tag, c, function () { return checkCard(ctx, c, ctx.t("engines.checks.title")); })) };
      });
      // The checks' one question slot stays above the sections, with the table's own lines.
      if (!parts.checkSlot) { parts.checkSlot = el("div", { class: "engines-part" }, slot("checks")); }
      return {
        top: [owned("tableTop", part("tableTop")), owned("machine", part("machine")), owned("checkSlot", parts.checkSlot)],
        rows: rows, checks: checks,
        llama: view.llamacpp ? { data: view.llamacpp, merged: wholeRow ? wholeRow.tag : null, node: owned("llamacpp", part("llamacpp")) } : null
      };
    }

    /** The row menu of a model: what applies to it, plus copying its download command (kit context menu). */
    function menuFor(ctx) {
      return function (m) {
        const items = m.actions.map(function (a, i) { return { id: String(i), label: menuLabel(ctx, a), icon: a.gate === "download" ? "cloud-download" : null }; });
        // Every item names the model: read away from its row, "Copy Download Command" did not say of what.
        items.push({ id: "copy", label: ctx.t("engines.menu.copy_command", { version: m.version }), icon: "copy" });
        // Setup > Models: an unrated model's menu goes to the Compare button, where a rating starts. Fix: the row's own
        // link was removed to keep the list within its control limit, which left no click from the row to the button.
        if (ctx.compareTick && !(m.rating && typeof m.rating.value === "number")) {
          items.push({ id: "compare", label: ctx.t("engines.menu.compare"), icon: "arrow-right" });
        }
        let menu = menus[m.tag];
        // One menu per model, made once; kit.menu takes onSelect at creation, so it routes to the newest handler.
        if (!menu) {
          const route = {};
          menu = kit.menu({ label: ctx.t("engines.table.menu", { version: m.version }), items: [],
            onSelect: function (id) { if (route.select) { route.select(id); } } });
          menu.route = route;
          menus[m.tag] = menu;
        }
        menu.update(items);
        // The choice reads this row's newest actions, not the ones the menu was made with.
        menu.route.select = function (id) {
          // Fix: the copy gave no feedback, and did nothing at all without a clipboard.
          if (id === "copy") { copyWithNote(ctx, menu.route.note, m.command); return; }
          // Moves the view only; nothing is sent or run.
          if (id === "compare") { kit.showAnchor("bench-compare"); return; }
          const action = m.actions[Number(id)];
          if (!action) { return; }
          // W11: "Use for One Language" opens Setup > Languages, where each language has its model row (the op only opens it).
          ctx.op(action.op, action.args || null);
        };
        return menu;
      };
    }

    /**
     * The folder rows of "Folders and disk" (extension/src/screens/tabs/enginesFolders.ts): one row per folder with its
     * FULL path, size and the free space of its drive, and the buttons that change it beside that path (style guide
     * rule R1: no Change button without the value it acts on). The host links every path that exists, so it opens in
     * File Explorer; a missing folder stays plain text with one sentence saying what to do. A row's warning has its
     * fix in the same row. The run bar and questions of the rows open in the slot at the bottom.
     */
    function folderRows(ctx, v) {
      const rows = v.rows.map(function (r) { return folderRow(ctx, r); });
      // Always inside one framed card: attention only while a row warns (and then the fix is in that row).
      const list = el("ul", { class: "engines-folder-rows" }, rows);
      return [el("h3", { class: "engines-section-title", text: ctx.t("engines.folder.section") }),
        el("p", { class: "kit-muted", text: ctx.t("engines.folder.intro") }),
        kit.statusFrame(el("div", { class: "engines-disk-folder" }, [list, slot("folderRows")]), v.level === "attention" ? "attention" : "neutral")];
    }

    /**
     * The Export Settings card (extension/src/screens/tabs/enginesExport.ts): one button that saves every engine setting
     * to a JSON file (no secrets). While it runs the button gives way to a status line; afterwards the card says where the
     * file is (the host links the path) or what failed and what to do, with Open Log. The host also raises a toast with
     * Copy Path and Copy JSON. The run bar opens in the slot at the bottom.
     */
    function exportCard(ctx, v) {
      const out = v.outcome;
      return [el("p", { class: "kit-muted", text: ctx.t("engines.export.intro") }),
        v.busy ? el("p", { class: "kit-muted", role: "status" }, [kit.spinner(), el("span", { text: " " + ctx.t("engines.export.working") })])
          : el("div", { class: "kit-actions" }, [kit.button({ label: ctx.t("engines.export.button"), kind: "secondary", icon: "export", busyOnClick: true,
            onClick: function () { ctx.op("exportSettings", null); } })]),
        out ? el("p", { class: "engines-blobs-outcome", role: out.ok ? "status" : "alert" }, [el("span", { text: out.text }),
          out.logRef ? kit.button({ copyPath: true, label: ctx.t("kit.run.open_log"), kind: "secondary", icon: "go-to-file", busyOnClick: false,
            onClick: function () { ctx.openRef(out.logRef); } }) : null]) : null,
        slot("exportSettings")].filter(Boolean);
    }

    /** One folder row: name, path, facts, what a missing folder needs, the warning, then buttons, result and Undo. */
    function folderRow(ctx, r) {
      const facts = [r.size ? ctx.t("engines.folderrow.size", { size: r.size }) : null,
        r.free ? ctx.t(r.drive ? "engines.folderrow.free" : "engines.folderrow.free_plain", { free: r.free, drive: r.drive || "" }) : null]
        .filter(Boolean).join(" \u00b7 ");
      const out = r.outcome;
      return el("li", { class: "engines-folder-row", dataset: { folder: r.id } }, [
        el("strong", { text: ctx.t(r.label) }),
        // The full path as plain text: the host turns a path that exists into a link that opens it.
        el("span", { class: "engines-blobs-path", text: " " + (r.path || "") }),
        facts ? el("span", { class: "kit-muted", text: " " + facts }) : null,
        // A folder that does not exist yet is plain information with what to do, not a warning.
        r.missing ? el("p", { class: "kit-muted", text: ctx.t(r.missing) }) : null,
        r.warning ? el("p", { class: "engines-blobs-warn", role: "alert" }, [kit.status({ level: "attention", compact: true }).node, el("span", { text: " " + ctx.t(r.warning) })]) : null,
        r.note ? el("p", { class: "kit-muted", text: ctx.t(r.note.key, r.note.params) }) : null,
        // While a step runs the buttons give way to its status line (one thing at a time on a row).
        r.busy ? el("p", { class: "kit-muted", role: "status" }, [kit.spinner(), el("span", { text: " " + ctx.t("engines.folderrow.working") })])
          : r.buttons.length ? el("div", { class: "kit-actions" }, r.buttons.map(function (b) {
            return kit.button({ label: ctx.t(b.label), kind: "text-action", busyOnClick: true, onClick: function () { ctx.op(b.op, b.args || null); } });
          })) : null,
        // What the last step did, right on the row: the result sentence, its log, and Undo for a reversible change.
        out ? el("p", { class: "engines-blobs-outcome", role: out.ok ? "status" : "alert" }, [el("span", { text: out.text }),
          out.logRef ? kit.button({ copyPath: true, label: ctx.t("kit.run.open_log"), kind: "secondary", icon: "go-to-file", busyOnClick: false,
            onClick: function () { ctx.openRef(out.logRef); } }) : null]) : null,
        r.undo && !r.busy ? el("div", { class: "kit-actions" }, [kit.button({ label: ctx.t(r.undo.label), kind: "secondary",
          onClick: function () { ctx.op(r.undo.op, r.undo.args || null); } })]) : null].filter(Boolean));
    }

    /**
     * The prerequisite card (plan 4.2): Python or the tool files missing. Fix (W10, UX redesign 3.9): the tool-files
     * card had no button (a warning without its fix); it now offers Choose Tool Folder… (VS Code's folder picker, the
     * extension checks the folder before keeping it). Python's card keeps Get Python and adds Check Again.
     */
    function unavailableCard(ctx, u) {
      const key = "engines.unavailable." + u.reason;
      const python = u.reason === "no_python" || u.reason === "old_python";
      const actions = python
        ? [pageLink(ctx, "engines.unavailable.get_python", "https://www.python.org/downloads/"),
          kit.button({ label: ctx.t("engines.unavailable.check_again"), icon: "refresh", busyOnClick: false,
            onClick: function () { ctx.send({ type: "refresh" }); } })]
        // Any other reason is the tool files (the card is drawn only for these two prerequisites).
        : [kit.primary(ctx.t("engines.unavailable.choose_tool"), function () { ctx.command("saropaTranslate.chooseRepoFolder"); },
          { icon: "folder-opened", busyOnClick: false })];
      return kit.statusFrame(el("div", { class: "kit-card kit-unavailable" }, [
        el("h2", { class: "kit-headline-title" }, [kit.icon("circle-slash", { tone: "missing" }), el("span", { text: ctx.t(key + ".title") }),
          kit.status({ level: u.level }).node]),
        el("p", { text: ctx.t(key + ".why", { minimum: u.minimum }) }),
        el("div", { class: "kit-actions" }, actions)
      ]), u.level);
    }

    /** Open the online engines section at a row and put the cursor in its key field. */
    function revealEngine(id) {
      sections.online.open();
      // The row may sit in either list: the first few, or the expander's.
      mores.online.open();
      engines.reveal(id);
      moreEngines.reveal(id);
      const field = contents["engine:" + id] && contents["engine:" + id].node.querySelectorAll(".engines-key-input")[0];
      if (!field) { return; }
      // The field starts folded behind the row's own Add or Replace Key: show it, as that button would.
      field.parentNode.hidden = false;
      if (field.focus) { field.focus(); }
    }

    /** Each section's visibility, header, default and closed-state fixes. */
    function updateSections(ctx, view, shownEngines) {
      // A line of the larger model's card is "inside" (its own sentence and button are on screen) only while that
      // expander is open; closed, the line stays under the Models header so the header's mark keeps its reason.
      const llamaLines = llamaFixes(ctx, view.llamacpp).map(function (f) {
        return Object.assign({}, f, { inside: function () { return Boolean(mores.llama && mores.llama.isOpen()); } });
      });
      const modelLines = modelFixes(ctx, view).concat(llamaLines);
      sections.models.node.hidden = !view.models.length;
      sections.models.update({ level: warnLevel(modelLines), count: view.models.length,
        countLabel: kit.tp("engines.count.models", view.models.length), note: "", fixes: modelLines });
      // The model list is the point of Setup > Models, so it starts open there (W4); on Engine this section is not drawn.
      sections.models.defaultOpen(MODELS);
      const signin = signinFixes(ctx, view.signin);
      sections.signin.node.hidden = !view.signin;
      // Not countable: the pill says whether Ollama starts at sign-in.
      sections.signin.update({ level: warnLevel(signin), fact: ctx.t(view.signin && view.signin.line === "engines.signin.off" ? "engines.fact.off" : "engines.fact.on"), note: "", fixes: signin });
      // Model checks: the header carries the worst verdict inside; a verdict that needs the person opens the section by itself.
      const checks = view.checks || null;
      const checkLines = checksFixes(checks);
      sections.checks.node.hidden = !checks;
      const checkCount = checks ? checks.cards.length : 0;
      sections.checks.update({ level: checks && checks.level !== "neutral" ? checks.level : null,
        count: checkCount, countLabel: kit.tp("engines.count.checks", checkCount), note: "", fixes: checkLines });
      sections.checks.defaultOpen(checkLines.length > 0);
      const online = onlineFixes(ctx, shownEngines, revealEngine);
      const switches = view.settings && (view.settings.keysFromEnv || view.settings.thinkOff);
      sections.online.node.hidden = !(shownEngines.length || view.keysNote || (view.hiddenEngines || []).length || switches);
      sections.online.update({ level: warnLevel(online), count: shownEngines.length,
        countLabel: kit.tp("engines.count.services", shownEngines.length), note: "", fixes: online });
      const folders = folderFixes(ctx, view);
      sections.folders.node.hidden = !(view.flow.length || view.blobs);
      // The pill counts the folders listed in the rows (R2), else the cards the tab manages; the note keeps the unused-files fact.
      const cardCount = [view.ollamaData, view.program, view.blobs].filter(Boolean).length;
      const folderCount = view.folderRows && view.folderRows.rows.length ? view.folderRows.rows.length : cardCount;
      sections.folders.update({ level: warnLevel(folders), count: folderCount, countLabel: kit.tp("engines.count.folders", folderCount),
        note: diskNote(ctx, view.blobs), fixes: folders });
    }

    /**
     * Each expander's header, visibility and default state. An expander starts open only while something inside needs
     * the person (a warning with its fix, a running step, an open question), so a warning is never hidden from its fix.
     */
    function updateMores(ctx, view, laterEngines, settingRows) {
      const llama = view.llamacpp || null;
      mores.llama.node.hidden = !llama;
      if (llama) {
        // Not countable: the pill is the model's state (working, needs attention, or ready).
        mores.llama.update({ title: ctx.t("engines.llamacpp.title", { name: llama.name }), level: warns(llama.level) ? llama.level : null,
          fact: ctx.t(llama.busy ? "engines.fact.working" : warns(llama.level) ? "engines.fact.attention" : "engines.fact.ready"),
          open: warns(llama.level) || Boolean(llama.busy) || Boolean(llama.outcome && !llama.outcome.ok) });
      }
      // Setup > Engine: how each model runs (Split or Whole model in Ollama, the memory it needs), closed with its count.
      sections.how.node.hidden = !llama;
      const wayCount = llama ? llama.ways.length : 0;
      sections.how.update({ level: null, count: wayCount || null, countLabel: kit.tp("engines.count.ways", wayCount),
        fact: wayCount ? undefined : ctx.t(llama && llama.busy ? "engines.fact.working" : "engines.fact.ready"), note: "", fixes: [] });
      sections.how.defaultOpen(Boolean(llama && llama.busy));
      // Setup > Engine: each installed model's backup models and main-memory switch, closed with its count.
      sections.backup.node.hidden = !settingRows.length;
      sections.backup.update({ level: null, count: settingRows.length, countLabel: kit.tp("engines.count.models", settingRows.length), note: "", fixes: [] });
      sections.backup.defaultOpen(false);
      const hidden = (view.hiddenEngines || []).length;
      const switches = view.settings && (view.settings.keysFromEnv || view.settings.thinkOff);
      mores.online.node.hidden = !(laterEngines.length || hidden || switches);
      mores.online.update({ title: ctx.t("engines.online.more"), count: laterEngines.length,
        countLabel: kit.tp("engines.count.services", laterEngines.length),
        level: warnLevel(onlineFixes(ctx, laterEngines, revealEngine)), open: false });
      const data = view.ollamaData || null;
      const program = view.program || null;
      mores.files.node.hidden = !(data || program);
      // The header carries the key fact (hide nothing) and the pill counts what is inside (R2).
      const filesCount = Number(Boolean(data)) + Number(Boolean(program));
      mores.files.update({ title: filesTitle(ctx, data, program), count: filesCount,
        countLabel: kit.tp("engines.count.folders", filesCount), level: (data && warns(data.level)) || (program && warns(program.level)) ? "attention" : null,
        open: Boolean((data && warns(data.level)) || (program && warns(program.level))) });
      const blobs = view.blobs || null;
      mores.cleanup.node.hidden = !blobs;
      // The stores the last scan found (0 before a scan); the title says what the scan found.
      const storeCount = blobs && blobs.result && blobs.result.stores ? blobs.result.stores.length : 0;
      const unused = blobs && blobs.result && blobs.result.unused ? blobs.result.unused.say.params : null;
      mores.cleanup.update({ title: cleanupTitle(ctx, blobs, unused), count: storeCount, countLabel: kit.tp("engines.count.stores", storeCount), level: blobs && warns(blobs.level) ? blobs.level : null, open: Boolean(blobs && warns(blobs.level)) });
      const lookup = view.online.state === "failed" || view.online.state === "offline";
      // Setup > Models: About the model list. Not countable (free text): the pill is the lookup's state and the note says
      // when the list was made; a failed lookup keeps its Look Online Now under the closed header.
      const aboutLines = aboutFixes(ctx, view);
      sections.about.node.hidden = false;
      sections.about.update({ level: lookup ? warnLevel(aboutLines) : null,
        fact: ctx.t(view.online.state === "failed" ? "engines.fact.lookup_failed" : view.online.state === "offline" ? "engines.fact.lookup_offline" : "engines.fact.lookup_ok"),
        note: aboutNote(ctx, view.machine, view.models.length), fixes: aboutLines });
      // Closed even when the lookup failed: a closed section keeps its fix (Look Online Now) under its header, as the
      // Folders section did before the list moved here.
      sections.about.defaultOpen(false);
    }

    /** "Ollama program and its logs", then the program's folder and the logs' size (path and size once, in the header). */
    function filesTitle(ctx, data, program) {
      const facts = [program && program.folder ? program.folder : null, data && data.logs ? ctx.t("engines.folders.files_logs", { size: data.logs }) : null].filter(Boolean);
      return [ctx.t("engines.folders.files_more")].concat(facts).join(" \u00b7 ");
    }

    /** "Unused model files", then the count and size of what a scan found (or that none was made, or nothing was found). */
    function cleanupTitle(ctx, blobs, unused) {
      const fact = !blobs ? "" : unused ? kit.tp("engines.folders.cleanup_found", unused.count, { size: unused.size }) : diskNote(ctx, blobs);
      return fact ? ctx.t("engines.folders.cleanup_more") + " \u00b7 " + fact : ctx.t("engines.folders.cleanup_more");
    }

    /** When the model list was made and how many models it holds (the header's note of "About the model list"). */
    function aboutNote(ctx, machine, listed) {
      return machine.listDate ? ctx.t("engines.folders.about_fact", { date: machine.listDate, models: kit.tp("engines.count.models", listed) }) : "";
    }

    /**
     * The Speed test section (benchParts.js). Its choices are locked while a question is open or a run works,
     * so the counted requests are the ones sent.
     */
    function drawSpeed(ctx, view) {
      // The speed test is a Setup > Models section (W4); Setup > Engine does not draw it.
      if (!MODELS) { return; }
      // Owner ruling: only this section's own open question (Replace Judging Sheets, anchored "speed") locks its
      // choices; a question open elsewhere (a key, a model) never greys these sibling controls.
      const locked = confirming(view, "speed");
      sections.speed.node.hidden = !view.speed;
      redraw("speed", view.speed ? { speed: view.speed, locked: locked } : null, function (d) {
        return root.SaropaBench.speed(d.speed, ctx, d.locked);
      });
      // No level on the header: the section has no standing warning; a failure inside carries its own Try Again.
      // Not countable: the pill says whether a speed test result exists.
      sections.speed.update({ level: null, fact: ctx.t(view.speed && view.speed.result ? "engines.fact.speed_done" : "engines.fact.speed_none"), note: "", fixes: [] });
    }

    /** Draw the whole view by parts. */
    function draw(state, ctx) {
      // While a confirmation is open its action is the one primary button (style guide: one per tab),
      // so the step that asked for it is drawn as a secondary button until the bar closes.
      const open = state.confirm ? Object.assign({}, state, { primary: null }) : state;
      // W4: Setup > Engine's Model step points to Setup > Models; Setup > Models has no primary button of this file's
      // (its Compare button is the screen's one).
      const view = MODELS ? Object.assign({}, open, { primary: null }) : engineView(open);
      lastView = view;
      holder.classList.toggle("is-dev", Boolean(view.dev));
      // The confirmation is drawn inside the card that owns the clicked control, after the parts below
      // are drawn (their slots must exist); see placeConfirm. A card whose button the question
      // replaces is redrawn when the question opens or closes, so the confirm anchor is in its key.
      const asked = view.confirm && view.confirm.anchor ? view.confirm.anchor : null;
      // Without Python nothing else can be shown: the card alone (plan 4.2).
      const blocked = view.status === "unavailable";
      parts["engines-list"].hidden = blocked;
      parts["models-list"].hidden = blocked;
      parts["models-folded"].hidden = blocked;
      parts["engines-more-list"].hidden = blocked;
      Object.keys(sections).forEach(function (name) { sections[name].node.hidden = blocked; });
      if (blocked) {
        // Setup > Models draws its own "needs Python" card from the compare side; a second one here would say it twice.
        redraw("unavailable", MODELS ? null : view.unavailable, function (u) { return unavailableCard(ctx, u); });
        // Fix: "blobs" was left out, so a Free up disk space card drawn before Python went missing stayed on screen with live
        // Delete/Move buttons whose scripts cannot run; it is cleared with the other parts.
        ["error", "flow", "engineLine", "ways", "upgrade", "changed", "follow", "enginesTop", "tableTop", "keysNote", "hiddenEngines", "machine", "folderRows", "exportSettings", "aboutHead", "licenses", "list", "online", "settingBanners", "settingSwitches", "modelSettings", "blobs", "program", "ollamaData", "signin", "checks", "llamacpp", "llamaStatus", "speed"]
          .forEach(function (name) { redraw(name, null); });
        return;
      }
      redraw("unavailable", null);
      // A failed check: the failure on top; the last good result stays drawn below it (plan 4A.3).
      // The line is the screen's own plain sentence, never Python's raw words (visual pass 1 showed
      // "Python" and a file name), and Open Log opens the log the path names.
      redraw("error", view.error ? Object.assign({}, view.error, { steps: view.flow.length }) : null, function (e) {
        // Fix: with no earlier good result the card still said "The last good result is below".
        const below = Boolean(e.lastGoodAt && view.flow.length);
        return [kit.failure(Object.assign(kit.causeProps(e, ctx, { line: ctx.t("engines.failed"), fix: ctx.t(below ? "engines.failed_fix" : "engines.failed_fix_first") }),
          { log: e.log, onOpenLog: e.logRef ? function () { ctx.openRef(e.logRef); } : null,
            // The failure carries its own way to try again: the local, read-only engine check.
            retry: { label: ctx.t("engines.action.try_again"), onClick: function () { ctx.op("recheckCard", { kind: "engines" }); } } })),
          e.lastGoodAt && view.flow.length ? el("p", { class: "kit-last-good-label" }, kit.relTime(e.lastGoodAt, "kit.state.last_good")) : null];
      });
      redraw("flow", view.flow.length ? { flow: view.flow, status: view.status, blocked: view.blocked, error: Boolean(view.error), primary: view.primary, asked: asked, tooOld: view.tooOld, kept: view.llamaKept } : null, function () {
        const steps = stepNodes(view);
        return [flowHead(ctx, view),
          // An ordered list: the step numbers carry the order, with nothing drawn between the steps.
          el("ol", { class: "engines-flow", "aria-label": ctx.t("engines.flow.title") }, steps.map(function (n) { return flowNode(ctx, view, n); }))];
      });
      // One marker for the group (owner ruling): the chart's headline badge names the chain's warning,
      // so the chart itself carries the border and settleMarkers draws the steps of the same severity
      // plain (their own words stay as text). A failed check has its own failure card instead, and a
      // green chain keeps each step's green marks, since only warnings are deduplicated.
      const flowLevel = chainLevel(view);
      const flowWarn = view.flow.length && view.status !== "failed" && (flowLevel === "problem" || flowLevel === "attention");
      kit.statusFrame(part("flow"), flowWarn ? flowLevel : null);
      redraw("upgrade", view.upgrade ? { card: view.upgrade, primary: view.primary, asked: asked, tooOld: view.tooOld, kept: view.llamaKept } : null,
        function (d) { return upgradeCard(ctx, view, d.card, asked === "upgrade"); });
      // One click applies Make Default (no confirm bar): this notice in the step's own area is the
      // feedback, with an inline Undo back to the previous default. It clears on Dismiss, Undo or the
      // next change (the controller drops it).
      redraw("changed", changedAtTop(view.defaultChange), function (c) { return defaultChanged(ctx, view, c); });
      // A failed Go Back follow-through stands above the closed section, so it is never hidden inside it.
      redraw("follow", view.followUps ? { f: view.followUps, kept: view.llamaKept } : null,
        function (d) { return [llamaKeptIn(ctx, view, "follow"), followUps(ctx, view, d.f)]; });
      // Setup > Models: the one-line Engine status with Open Engine, above the model tools.
      redraw("engineLine", MODELS ? engineLineData(view) : null, function (d) { return engineLine(ctx, d); });
      // The slots above the engine list and the model table (key actions; downloads and removals of
      // table rows). The trial and its comparison-model offer moved to This PC > Models (UI plan 4.8).
      redraw("enginesTop", true, function () { return slot("engines"); });
      redraw("tableTop", { asked: asked, tooOld: view.tooOld, undo: view.localeUndo, kept: view.llamaKept, changed: view.defaultChange }, function () {
        // A refused download of a table row says so above the slot, so its Update question and run bar open under it.
        // Under the slot: the Undo of the newest per-language model change (plan 9.8), where that change ran.
        return [tooOldIn(ctx, view, "table", asked === "table"), llamaKeptIn(ctx, view, "table"), changedIn(ctx, view, "table"), slot("table"),
          view.localeUndo ? kit.undoLine(view.localeUndo, ctx) : null];
      });
      // Engines: one keyed list; a row changes only when its own data does (kit groupedList). Its single
      // group's header is hidden by the stylesheet, since the section's header says the same title.
      // Ollama has no row here, so the count covers only the rows that are listed.
      const shownEngines = view.engines.filter(function (r) { return !r.devOnly || view.dev; });
      // With no row at all (no service keys on this system) the list is left out, so nothing says zero;
      // the keys note below still says why.
      // Density limit: the first services stay in the section (every row with a warning too, so its fix is in view);
      // the rest are in the "More online services" expander, with the hidden-service links and the key switches.
      const serviceRow = function (r) {
        return { id: r.id, level: r.level, word: ctx.t(r.word), label: r.name, content: cached("engine:" + r.id, r, function () { return engineContent(ctx, r); }) };
      };
      const firstEngines = shownEngines.filter(function (r, i) { return i < SHOWN_SERVICES || warns(r.level); });
      const laterEngines = shownEngines.filter(function (r) { return firstEngines.indexOf(r) < 0; });
      parts["engines-list"].hidden = blocked || !firstEngines.length;
      engines.update(firstEngines.length ? [{ id: "engines", title: ctx.t("engines.engines.title"), count: firstEngines.length,
        rows: firstEngines.map(serviceRow) }] : []);
      parts["engines-more-list"].hidden = blocked || !laterEngines.length;
      moreEngines.update(laterEngines.length ? [{ id: "engines", title: ctx.t("engines.online.more_services"), count: laterEngines.length,
        rows: laterEngines.map(serviceRow) }] : []);
      // Hidden engines stay reachable: one link each brings the row back (hiding is reversible).
      redraw("hiddenEngines", view.hiddenEngines && view.hiddenEngines.length ? view.hiddenEngines : null, function (list) {
        return el("div", { class: "engines-hidden" }, [el("span", { class: "kit-muted", text: ctx.t("engines.engine.hidden_title") }),
          el("div", { class: "kit-actions" }, list.map(function (h) {
            return kit.button({ label: ctx.t(h.show.label, { name: h.name }), kind: "secondary", busyOnClick: false, onClick: function () { ctx.op(h.show.op, h.show.args || null); } });
          }))]);
      });
      redraw("keysNote", view.keysNote, function (key) { return el("p", { class: "kit-muted", text: ctx.t(key) }); });
      // The settings beside the models (settings UI plan 4.4): banners on top, switches by the keys.
      redraw("settingBanners", view.settings, function (s) { return settingBanners(ctx, s); });
      redraw("settingSwitches", view.settings, function (s) { return settingSwitches(ctx, s); });
      // Models: one keyed list too, with the machine facts as the group's detail line.
      // The graphics card is named here only: the larger model's card says nothing about it.
      const facts = view.machine.cardGb === null ? ctx.t("engines.machine.card_unknown") : ctx.t("engines.machine.card", { gb: String(view.machine.cardGb) });
      // The folder Ollama really uses sits beside the free space, so the figure says which drive it is.
      // Fix: the line repeated the model folder's path and free space, which the folder row now shows once beside its buttons.
      const rowShowsDisk = Boolean(view.folderRows && view.folderRows.rows.some(function (r) { return r.id === "ollama_models" && r.free; }));
      const disk = !view.machine.freeText || rowShowsDisk ? ""
        : view.machine.storePath ? ctx.t("engines.machine.disk_in", { free: view.machine.freeText, folder: view.machine.storePath })
          : ctx.t("engines.machine.disk", { free: view.machine.freeText });
      // The graphics card and free disk, above the model rows they judge.
      redraw("machine", [facts, disk], function () { return el("p", { class: "kit-muted engines-machine", text: [facts, disk].filter(Boolean).join(" \u00b7 ") }); });
      // The change-folder control: open when the disk is low (it is the fix for that warning), else on request.
      redraw("folderRows", view.folderRows && view.folderRows.rows.length ? view.folderRows : null,
        function (d) { return folderRows(ctx, d); });
      // Export Settings sits below the sections; Setup > Models has no such card (it is not an engine setting step).
      redraw("exportSettings", !MODELS && view.exportSettings ? view.exportSettings : null, function (d) { return exportCard(ctx, d); });
      // One list inside the Models fold, usable models first (UI plan 5.3: no fold inside a fold; the two
      // closed side groups this replaces hid rows two clicks deep).
      const settings = view.settings || null;
      // Whether the Model step states the facts of the model in use, so its row does not state them again.
      const stepSaysModel = view.flow.some(function (n) { return n.id === "models" && Boolean(n.model); });
      // A row carries its own settings, so its content is made again when they change.
      const withSettings = function (m) {
        return Object.assign({}, m, { inStep: Boolean(m.inUse && stepSaysModel), settings: settings && settings.models[m.tag] || null,
          stepDown: settings && settings.stepDown, offloadText: settings && settings.offload,
          // Setup > Models only: what the compare tick of this row shows, so the row is drawn again when it changes
          // (the row's content is cached by this object).
          compare: ctx.compareKey ? ctx.compareKey(m) : null });
      };
      const toRow = function (m) {
        const row = withSettings(m);
        return { id: m.tag, level: m.level, word: m.word ? ctx.t(m.word) : undefined, label: m.version,
          content: cached("model:" + m.tag, row, function () { return modelContent(ctx, row, menuFor(ctx)); }) };
      };
      // The larger model's Ollama row is drawn in its own card, never listed a second time.
      const merged = view.llamacpp && view.llamacpp.ollama ? view.llamacpp.ollama.tag : null;
      const wholeRow = view.models.filter(function (m) { return m.tag === merged; })[0] || null;
      // The sort is stable, so rows of one rank keep the order the tool listed them in.
      const ordered = view.models.filter(function (m) { return m !== wholeRow; }).sort(function (x, y) { return modelRank(x) - modelRank(y); });
      // Owner: "collapse/hide older models unless they are needed to fit the environment". An older model stays in
      // the main list while it is in use, on this PC, or the only kind that fits (no newer model fits this card);
      // a model too big for this PC is folded the same way unless it is in use or installed. Both folds stay one
      // click away, closed by default, so every option is still reachable.
      const newerFits = ordered.some(function (m) { return m.role !== "older" && m.fits === true; });
      // A row with a warning is never folded away: its warning and fix must stay in view (style guide 7.11).
      const kept = function (m) { return m.inUse || m.installed === true || m.level === "attention" || m.level === "problem"; };
      const older = ordered.filter(function (m) { return m.role === "older" && !kept(m) && !(m.fits === true && !newerFits); });
      const tooBig = ordered.filter(function (m) { return older.indexOf(m) < 0 && !kept(m) && (m.role === "too_big" || m.fits === false); });
      const usable = ordered.filter(function (m) { return older.indexOf(m) < 0 && tooBig.indexOf(m) < 0; });
      // Density limit: the first usable models stay in the section (the one in use and every row with a warning
      // always); the other usable models join the older and too-big ones in the one "More models" group.
      const main = usable.filter(function (m, i) { return i < SHOWN_ROWS || m.inUse || warns(m.level); });
      const later = usable.filter(function (m) { return main.indexOf(m) < 0; });
      // The main group's header is hidden by the stylesheet (the "Models" section header is its title) and carries no
      // tone, since the section's own header is marked. No models: no group, so nothing says zero.
      const groups = main.length ? [{ id: "models", title: ctx.t("engines.models.title"), count: main.length,
        countLabel: kit.tp("engines.count.models", main.length), tone: null, rows: main.map(toRow) }] : [];
      // Fix: the closed groups were in the main list, above the larger model's block, so that block read as a stray row
      // under "Too big for this PC". They are a second list now, last in the section.
      // One group instead of two: its title says what is inside; each row keeps its own "older" chip or "too big" fit line.
      const folded = [];
      const laterRows = later.concat(older, tooBig);
      if (laterRows.length) {
        folded.push({ id: "more", title: ctx.t("engines.models.more"), detail: ctx.t("engines.models.more_detail"), count: laterRows.length,
          countLabel: kit.tp("engines.count.models", laterRows.length), tone: null, collapsed: true, rows: laterRows.map(toRow) });
      }
      models.update(hosted ? [] : groups);
      // No closed group: the whole part is left out, so it takes no space in the section.
      parts["models-folded"].hidden = !folded.length;
      foldedModels.update(hosted ? [] : folded);
      // Setup > Models: the same row and check nodes are handed to benchmark.js, one section per model.
      if (hosted) { modelNodes = sectionNodes(ctx, view, ordered, wholeRow, withSettings); }
      // Backup models and memory of each installed model: their own expander, no longer inside each row.
      const settingRows = view.models.filter(function (m) { return Boolean(settings && settings.models[m.tag]); }).map(withSettings);
      redraw("modelSettings", settingRows.length ? settingRows : null, function (rows) { return modelSettingsPart(ctx, rows, cached); });
      // Unused Ollama files, stores and models: inside "Folders and disk".
      redraw("blobs", view.blobs || null, function (b) { return blobsPart(ctx, b); });
      // The llama.cpp status card; its run bar's anchor and the recheck state are in the key so both redraw it.
      redraw("llamaStatus", view.llamaStatus ? { card: view.llamaStatus, asked: asked === "llamaStatus",
        rechecking: Boolean(ctx.frame() && ctx.frame().rechecking) } : null,
        function (d) { return llamaStatusPart(ctx, d); });
      // The larger model's card, under the model table; its confirmation anchor is in the key, as the program card's.
      const llamaAsked = asked === "llamacpp" || asked === "llamacppOllama" ? asked : null;
      redraw("llamacpp", view.llamacpp ? { llamacpp: view.llamacpp, asked: llamaAsked, row: wholeRow && Object.assign(withSettings(wholeRow), { hide: ctx.sectionHide ? ctx.sectionHide(wholeRow) : null }),
        tooOld: view.tooOld, kept: view.llamaKept, changed: view.defaultChange, primary: view.primary } : null,
        function (d) { return llamaPart(ctx, view, d.llamacpp, d.asked, d.row ? { row: d.row, menuFor: menuFor(ctx) } : null); });
      // Setup > Engine, "How models run": the way each model runs, the memory it needs and the llama.cpp program line.
      redraw("ways", !MODELS && view.llamacpp ? { llamacpp: view.llamacpp, asked: asked === "llamacpp", row: Boolean(wholeRow) } : null,
        function (d) { return llamaWays(ctx, d.llamacpp, d.row ? {} : null, Boolean(d.asked) || d.llamacpp.busy); });
      // The Ollama program folder card; its confirmation anchor is in the key so the bar's open and close redraw it.
      redraw("program", view.program ? { program: view.program, asked: asked === "program" } : null,
        function (d) { return programPart(ctx, d.program, d.asked); });
      // Ollama's logs and downloads; the confirmation anchor is in the key, as the program card's.
      redraw("ollamaData", view.ollamaData ? { data: view.ollamaData, asked: asked === "ollamaData" } : null,
        function (d) { return dataPart(ctx, d.data, d.asked); });
      redraw("signin", view.signin ? { signin: view.signin, asked: asked === "signin" } : null,
        function (d) { return signinPart(ctx, d.signin, d.asked); });
      redraw("checks", !hosted && view.checks || null, function (v) { return checksPart(ctx, v); });
      // The model list's background facts, under their own plain heading (no section inside a section).
      redraw("aboutHead", true, function () { return [el("h3", { class: "engines-section-title", text: ctx.t("engines.about.title") }), slot("about")]; });
      // Read Model Licenses and what the last click recorded.
      redraw("licenses", view.readLicenses ? { action: view.readLicenses, result: view.licenses } : null, function (d) {
        const r = d.result;
        // Two counted sentences, so each takes its own plural form; a refused start shows its own words.
        const line = !r ? null : r.note ? r.note
          : kit.tp("engines.licenses.recorded", r.recorded) + " " + kit.tp("engines.licenses.need_person", r.needPerson);
        return [el("div", { class: "kit-actions" }, [actionButton(ctx, view, d.action)]),
          line ? el("p", { class: "kit-muted", role: "status", text: line }) : null];
      });
      redraw("list", view.machine.listDate ? view.machine : null, function (mach) {
        return el("p", { class: kit.names("kit-muted") }, mach.listStale && mach.listAge !== null
          ? ctx.t("engines.list.stale", { days: kit.number(mach.listAge) }) : ctx.t("engines.list.dated", { date: mach.listDate }));
      });
      redraw("online", view.online, function (o) {
        const words = {
          off: ctx.t("engines.online.off"), never: ctx.t("engines.online.never"), offline: ctx.t("engines.online.offline"),
          failed: ctx.t("engines.online.failed")
        };
        return el("p", { class: "engines-online" }, [kit.icon("globe"),
          o.state === "checked" ? kit.relTime(o.at, "engines.online.checked") : el("span", { text: words[o.state] || "" }),
          o.lookNow ? kit.button({ label: ctx.t(o.lookNow.label), kind: "secondary", busyOnClick: false, onClick: function () { ctx.op(o.lookNow.op, null); } }) : null]);
      });
      updateSections(ctx, view, shownEngines);
      updateMores(ctx, view, laterEngines, settingRows);
      // The expanders' default states are set just above, so the Models header's lines are checked once more against them.
      sections.models.sync();
      drawSpeed(ctx, view);
      // A question inside a closed section opens it: the click that asked is answered in view.
      const sectionOf = MODELS ? MODELS_SECTION : ENGINE_SECTION;
      const moreOf = MODELS ? MODELS_MORE : ENGINE_MORE;
      if (asked && sectionOf[asked]) { sections[sectionOf[asked]].open(); }
      if (asked && moreOf[asked]) { mores[moreOf[asked]].open(); }
      if (MODELS) {
        // A refused download of a table row or of the larger model's card opens the Models section, so its fix is in view.
        if (view.tooOld && (view.tooOld.anchor === "table" || view.tooOld.anchor === "llamacppOllama")) { sections.models.open(); }
        // The same for a default the llama.cpp model still outranks.
        if (view.llamaKept && (view.llamaKept.anchor === "table" || view.llamaKept.anchor === "llamacppOllama")) { sections.models.open(); }
        // ... and the larger model's expander, where the "llamacppOllama" slot (the refusal's place) is drawn.
        if ((view.tooOld && view.tooOld.anchor === "llamacppOllama") || (view.llamaKept && view.llamaKept.anchor === "llamacppOllama")) { mores.llama.open(); }
      }
      // Another screen's "Show Model Folders": open the section at the cleanup list, once per request (Engine only: the
      // folders and the cleanup stayed on Setup > Engine).
      if (!MODELS && view.showFolders && view.showFolders !== shownFolders) {
        shownFolders = view.showFolders;
        focusBlobs();
      }
      // Fix: the question was placed before the settings card existed, so a widening switch's question found no
      // slot and fell back to the top part. It is placed last, after every part (and its slot) is drawn.
      placeConfirm(ctx, view);
    }

    return {
      /** Called once: the parts in their fixed order, and the first-check skeleton until data arrives. */
      mount: function (node, ctx) {
        hosted = MODELS && Boolean(ctx.sectionHide);
        // A new init mounts this same object again: start from nothing, so no old signature skips a draw.
        [parts, drawn, contents, menus].forEach(function (store) { Object.keys(store).forEach(function (k) { delete store[k]; }); });
        confirmNode = null;
        confirmKey = null;
        shownFolders = 0;
        lastView = null;
        between = null;
        tests = null;
        // Setup > Models sits inside the compare screen's own tab holder, so it adds no second tab wrapper.
        holder = el("div", { class: MODELS ? "engines-tab engines-models" : "kit-tab engines-tab" });
        node.appendChild(holder);
        // No remembered open state for the engines list: its one group has no visible header to reopen it.
        engines = kit.groupedList({ label: ctx.t("engines.engines.title") });
        // A new memory key: a main group closed under its old visible header could never be reopened.
        models = kit.groupedList({ label: ctx.t("engines.models.title"), foldId: "engines.modelgroups" });
        // Same memory key as the main list: a group the person opened stays open.
        foldedModels = kit.groupedList({ label: ctx.t("engines.models.title"), foldId: "engines.modelgroups" });
        // The service rows past the first few, inside the online expander (its own memory key).
        moreEngines = kit.groupedList({ label: ctx.t("engines.engines.title") });
        ["llama", "online", "files", "cleanup"].forEach(function (name) {
          // The larger model's expander holds a warning the Models header can point to, so its open or close rechecks the header's line.
          mores[name] = more(name, name === "llama" ? function () { if (sections.models) { sections.models.sync(); } } : undefined);
        });
        sections.models = section("models", ctx.t("engines.models.title"));
        sections.signin = section("signin", ctx.t("engines.signin.title"));
        // Closed by default: the install checks run by themselves after a download.
        sections.checks = section("checks", ctx.t("engines.checks.title"));
        sections.online = section("online", ctx.t("engines.engines.title"));
        sections.folders = section("folders", ctx.t("engines.folders.title"));
        // The speed test, closed: an occasional measurement, not a setup step.
        sections.speed = section("speed", ctx.t("benchmark.speed.title"));
        // W4: how each model runs and the backup models are Engine sections; About the model list is a Models section.
        sections.how = section("how", ctx.t("engines.how.title"));
        sections.backup = section("backup", ctx.t("engines.models.settings_more"));
        sections.about = section("about", ctx.t("engines.folders.about_more"));
        if (MODELS) {
          // Setup > Models: what the person was just offered or told, then (in the gap) the compare cards that
          // benchmark.js mounts, then the model list, the larger model, and the closed Model checks, Speed test and About.
          ["error", "engineLine", "changed", "follow", "upgrade"].forEach(function (name) { holder.appendChild(part(name)); });
          between = el("div", { class: "engines-models-between" });
          holder.appendChild(between);
          // Hosted in the Models tab, what is not choosing a model (the output test the host puts in `tests`, the speed
          // test, the list's background facts) is in the one More section (screen density).
          tests = el("div", { class: "engines-models-tests" });
          if (hosted) {
            holder.appendChild(kit.more({ id: "benchmark.more", children: [tests, sections.speed.node, sections.about.node] }).node);
          } else {
            ["models", "checks", "speed", "about"].forEach(function (name) { holder.appendChild(sections[name].node); });
          }
          // The usable models, then the larger model under its own title, then the closed groups.
          if (hosted) {
            // Made now, drawn into by draw(), and placed by the host in its per-model sections.
            ["tableTop", "machine", "llamacpp"].forEach(function (name) { part(name); });
          } else {
            ["tableTop", "machine", "models-list", "models-folded"].forEach(function (name) { sections.models.body.appendChild(part(name)); });
            sections.models.body.appendChild(mores.llama.node);
            mores.llama.body.appendChild(part("llamacpp"));
          }
          part("models-list").appendChild(models.node);
          part("models-folded").appendChild(foldedModels.node);
          sections.speed.body.appendChild(part("speed"));
          if (!hosted) { sections.checks.body.appendChild(part("checks")); }
          // The model list's background facts, under their own plain heading (no section inside a section).
          ["aboutHead", "licenses", "list", "online"].forEach(function (name) { sections.about.body.appendChild(part(name)); });
        } else {
          // The headline and steps first, then what the person was just offered or told, then the closed sections.
          ["confirm", "unavailable", "error", "flow", "settingBanners", "llamaStatus"].forEach(function (name) { holder.appendChild(part(name)); });
          // The headline and the three steps are the screen; every other part is in the one More section (screen density).
          holder.appendChild(kit.more({ id: "engines.more", children: ["how", "backup", "signin", "online", "folders"]
            .map(function (name) { return sections[name].node; }) }).node);
          sections.how.body.appendChild(part("ways"));
          sections.backup.body.appendChild(part("modelSettings"));
          sections.signin.body.appendChild(part("signin"));
          ["enginesTop", "engines-list", "keysNote"].forEach(function (name) { sections.online.body.appendChild(part(name)); });
          sections.online.body.appendChild(mores.online.node);
          ["engines-more-list", "hiddenEngines", "settingSwitches"].forEach(function (name) { mores.online.body.appendChild(part(name)); });
          parts["engines-list"].appendChild(engines.node);
          parts["engines-more-list"].appendChild(moreEngines.node);
          // The program folder card sits just above the cleanup it sends people to ("Show Model Folders").
          // Density limit: the change-folder control stays in the section; the Ollama files and the cleanup each sit in a
          // labeled expander.
          sections.folders.body.appendChild(part("folderRows"));
          // Export Settings lives inside the closed Folders and disk section: as a loose card after the sections it put a
          // second visible button on the default screen (density cap: six controls) and displaced Folders as the last section.
          sections.folders.body.appendChild(part("exportSettings"));
          ["files", "cleanup"].forEach(function (name) { sections.folders.body.appendChild(mores[name].node); });
          ["ollamaData", "program"].forEach(function (name) { mores.files.body.appendChild(part(name)); });
          mores.cleanup.body.appendChild(part("blobs"));
        }
        // The list parts hold a list made once and are shown or hidden by draw(); every other part starts hidden.
        const lists = ["engines-list", "engines-more-list", "models-list", "models-folded"];
        // Every list part exists on both screens (draw() sets its visibility), though one screen mounts only its own.
        lists.forEach(function (name) { part(name); });
        Object.keys(parts).forEach(function (name) { if (lists.indexOf(name) < 0) { parts[name].hidden = true; } });
        Object.keys(sections).forEach(function (name) { sections[name].node.hidden = true; });
        Object.keys(mores).forEach(function (name) { mores[name].node.hidden = true; });
        // Setup > Models has its own first-check skeleton (the compare cards'), so the model tools wait without one.
        first = MODELS ? null : firstCheckView(ctx);
        if (first) { holder.insertBefore(first.node, holder.firstChild); }
      },
      /** A new view model: the first check's skeleton gives way to the parts, which move only where changed. */
      update: function (state, ctx) {
        const view = state || {};
        const waiting = view.status === "not_checked" || !view.status;
        // Back to "not checked yet" (another folder opened): the skeleton returns over hidden parts.
        if (waiting && !first) {
          Object.keys(parts).forEach(function (name) { parts[name].hidden = true; drawn[name] = undefined; });
          Object.keys(sections).forEach(function (name) { sections[name].node.hidden = true; });
          if (!MODELS) {
            first = firstCheckView(ctx);
            holder.insertBefore(first.node, holder.firstChild);
          }
          return;
        }
        if (first) {
          first.node.hidden = !waiting;
          if (!waiting) { first.node.remove(); first = null; }
        }
        // Still the first check: the skeleton stays until a result arrives.
        if (waiting) {
          return;
        }
        draw(view, ctx);
      },
      /** The first-check words follow the frame's progress while nothing is drawn yet. */
      frame: function (frameState, ctx) {
        if (first) { first.update(frameState && frameState.rechecking); return; }
        // A run starting or ending locks or unlocks the speed test's choices without waiting for a new state.
        if (lastView && lastView.status !== "unavailable" && ctx) { drawSpeed(ctx, lastView); }
      },
      /** Setup > Models: the node where its compare cards are mounted, between the top parts and the sections. */
      between: function () { return between; },
      /** Setup > Models: the place inside More where the compare screen puts its output test. */
      tests: function () { return tests; },
      /** Setup > Models: the nodes for the per-model sections; null before the first draw. */
      modelNodes: function () { return modelNodes; },
      /** Place the open question again, after the compare screen has put these nodes into the page. */
      place: function (ctx) { if (lastView) { placeConfirm(ctx, lastView); } },
      /**
       * True when the open question's card is drawn by this screen's own parts, so the compare cards next to it leave
       * the question to it (one question is drawn once, in the card of the button that asked).
       */
      owns: function (confirm) {
        return Boolean(confirm && confirm.anchor && holder && ownSlots().some(function (n) { return n.dataset.anchor === confirm.anchor; }));
      },
      destroy: function () {
        Object.keys(menus).forEach(function (k) { menus[k].destroy(); });
        if (holder) { holder.remove(); }
      }
    };
  }

  root.SaropaScreen.register("engines", create("engine"));
  // Setup > Models (benchmark.js) makes its own "models" instance of the same drawing code; the unit tests use it too.
  root.SaropaEnginesTab = { create: create };
})(typeof window !== "undefined" ? window : globalThis);
