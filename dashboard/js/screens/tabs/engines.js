/*
 * Setup > Engines (plan 7.2 and 8; owner rulings of 2026-11-29). Draws the view model of
 * extension/src/screens/tabs/engines.ts:
 *
 *   1. the setup flowchart: Ollama -> Models -> Translation files -> Ready to translate, under a headline
 *      with the overall status and check time. Each node has the shared status (color, border, icon,
 *      word), its current version and one sentence; a node with something to do takes the whole row
 *      and holds the exact command (selectable, Copy), the button that runs that same command, and
 *      Re-check when out of date;
 *   2. the upgrade card (a better measured model fits this PC) with Not Now, and the follow-ups after a
 *      default change (Go Back, Remove the old model, texts the old model made);
 *   3. the other engines (online services; NLLB for developers), one row each with its own status (a
 *      result updates only its own row). Ollama's status is on its step card only;
 *   4. the model table: version stated plainly, tag, size, build, date, fit, measured numbers ("not
 *      tested" in gray, never 0), license, in use; a "..." menu per row with what applies.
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
  // A card time must trail the header by at least this much before the stale line (and its Recheck) shows.
  const STALE_MIN_MS = 60 * 1000;

  /** JSON of a value, to tell whether a part's data changed since it was drawn. */
  function sig(value) {
    return JSON.stringify(value === undefined ? null : value);
  }

  /** True when two actions are the same step (the primary is drawn where it lives, once). */
  function same(a, b) {
    return Boolean(a && b) && a.op === b.op && sig(a.args) === sig(b.args);
  }

  /** The label of an action: its string with its params, then what the click does (style guide 7.4, 7.5). */
  function actionLabel(ctx, action) {
    return ctx.t(action.label, action.params || {});
  }

  /** A button for an action: primary when it is the tab's one primary step, else secondary or a link. */
  function actionButton(ctx, view, action, kind) {
    const isPrimary = same(action, view.primary);
    const gateTitle = action.gate ? ctx.t("engines.gate." + action.gate) : null;
    return kit.button({
      label: actionLabel(ctx, action), kind: isPrimary ? "primary" : (kind || "secondary"), title: gateTitle,
      icon: action.gate === "download" ? "cloud-download" : action.gate === "model" ? "play" : action.gate === "online" ? "globe" : null,
      onClick: function () {
        // A warning's inline fix may live outside this card: a host command, or the list further down.
        if (action.command) { ctx.command(action.command, action.commandArg); return; }
        if (action.scrollTo) { scrollToPart(action.scrollTo); return; }
        ctx.op(action.op, action.args || null);
      }
    });
  }

  /** Scroll to a part of the tab by name. */
  function scrollToPart(name) {
    // Parts carry the class made in create().part(); the tab has one mounted at a time.
    const part = root.document.querySelector(".engines-part-" + name);
    if (part && part.scrollIntoView) { part.scrollIntoView({ block: "start" }); }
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
        const clip = root.navigator && root.navigator.clipboard;
        if (clip && typeof clip.writeText === "function") {
          clip.writeText(line).then(done, select);
        } else {
          select();
        }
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
        o.run ? actionButton(ctx, view, o.run) : null,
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
    return [first ? el("p", { class: "engines-node-fact engines-tag", text: first }) : null,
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
        node.next ? actionButton(ctx, view, node.next) : null,
        node.link ? pageLink(ctx, node.link.label, node.link.url) : null,
        // The inline control of a warning that has no step of its own (always a secondary button).
        node.clear ? actionButton(ctx, view, node.clear, "secondary") : null
      ])];
  }

  /** The node's one sentence, or nothing when its text is empty (the badge already says it). */
  function detailLine(ctx, node) {
    const params = translateParams(ctx, node.params);
    // The Files "found" sentence counts languages, so it takes the plural form (one/other); "1 languages"
    // was ungrammatical. Every other detail keeps its single string.
    const counted = node.detail === "engines.node.files.found_detail" && node.params && typeof node.params.languages === "number";
    const text = counted ? kit.tp(node.detail, node.params.languages, params) : ctx.t(node.detail, params);
    return text ? el("p", { class: "engines-node-detail", text: text }) : null;
  }

  /**
   * "Checked 2 min ago" for a step whose own check is older than the screen's (the header time), with a
   * Recheck button that re-runs only that step's own read-only check. A step as fresh as the header, or with
   * no time of its own, draws nothing, so the same fact is never shown twice.
   */
  function staleLine(ctx, view, node) {
    const own = node.checkedAt ? Date.parse(node.checkedAt) : NaN;
    const header = view.checkedAt ? Date.parse(view.checkedAt) : NaN;
    // A missing or unreadable time on either side cannot be compared, so nothing is claimed.
    if (isNaN(own) || isNaN(header)) { return null; }
    // Under a minute apart is clock skew or two checks of one refresh (the relative time could not even tell
    // them apart), so no line is drawn; this also covers a card time that is newer than the header.
    if (header - own < STALE_MIN_MS) { return null; }
    // A failed check keeps its last good time: say so, so an old time never reads as a check that passed
    // (the card's own failed status and the failure above the chart stay as they are).
    const template = node.checkFailed ? "engines.node.last_good" : "kit.header.checked";
    const kids = [el("p", { class: "kit-muted engines-node-fact" }, kit.relTime(node.checkedAt, template))];
    const again = node.recheckCard;
    // The button is offered only with the line it clears; kit.button shows the usual busy spinner on click
    // and the card is redrawn with a fresh time (or the failure card) when the check ends.
    if (again) {
      kids.push(el("div", { class: "kit-actions" }, [kit.button({ label: ctx.t(again.label), kind: "secondary",
        onClick: function () { ctx.op(again.op, again.args || null); } })]));
    }
    return el("div", { class: "engines-node-stale" }, kids);
  }

  /**
   * One node of the setup chain: number and title, the status on its own line, the version large, one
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
      node.model ? modelFacts(ctx, node.model, Boolean(node.version) && node.version !== node.model.tag) : null,
      // An out-of-date block states the same fact with both versions, so the short sentence is left out.
      // A sentence that is empty restates the badge or heading (each fact once per card), so no line is drawn.
      step && node.outdated ? null : detailLine(ctx, node),
      staleLine(ctx, view, node)
    // main also hangs the inline-slot placeholder under the ollama and models cards; keep it with dedup's detail line.
    ].concat(step ? stepBody(ctx, view, node) : [], node.id === "ollama" || node.id === "models" ? [refused, slot(node.id)] : []);
    const card = el("li", { class: kit.names("engines-node", step && "has-step"), dataset: { id: node.id } }, body);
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

  /**
   * The chart's headline: the overall status with its word and the check time, so the first line of
   * the tab says whether setup is done (criterion 2: a status report with the time).
   */
  function flowHead(ctx, view) {
    const failed = view.status === "failed";
    // Fix: the badge followed the tab's status, which also turns yellow for a low disk. That warning's
    // fix (the change-folder control) sits under the Models header, so the chart showed a warning with
    // no control. The chart now reports only what its own cards can clear.
    const level = failed ? "problem" : chainLevel(view);
    // The words follow whether the chain is unfinished; the color follows severity (a warning can block).
    const words = view.blocked ? "problem" : level === "ok" ? "ok" : "attention";
    const title = ctx.t("engines.flow." + (failed ? "failed" : words));
    // The verdict is said once: in the status pill's own word. The heading then names the section, since
    // "Setup works; updates are available" beside a "Needs attention" pill stated the same fact twice.
    return el("div", { class: "engines-flow-head" }, [
      el("h2", { class: "engines-section-title" }, [el("span", { text: failed ? title : ctx.t("engines.flow.title") }), failed ? null : kit.status({ level: level, word: title }).node]),
      view.checkedAt && !failed ? el("p", { class: "kit-muted engines-flow-time" }, kit.relTime(view.checkedAt, "kit.header.checked")) : null,
      slot("flow")
    ]);
  }

  /**
   * The first check's placeholder in the tab's own shape: the four setup steps, each "Checking". The
   * kit's gray skeleton rows were nearly invisible in dark themes (visual pass 1) and did not show
   * the chart that is coming; these steps carry their names, so the user sees the chain at once.
   */
  function flowPlaceholder(ctx) {
    const ids = ["ollama", "models", "files", "ready"];
    return el("ol", { class: "engines-flow engines-flow-first", "aria-hidden": "true" }, ids.map(function (id) {
      return kit.statusFrame(el("li", { class: "engines-node" }, [
        el("div", { class: "engines-node-head" }, [el("h3", { class: "engines-node-title", text: ctx.t("engines.node." + id + ".title") }),
          kit.status({ level: "checking" }).node])]), "checking");
    }));
  }

  /** The first-check block: the kit's words and spinner, with the four steps in place of gray rows. */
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
   * The comparison model a failed trial lacked: what is missing, the command to copy and the Download
   * button, in the card that started the trial. The trial compares the current default with the new
   * model, so a missing default must be said by name (not "the model").
   */
  function baselineBlock(ctx, view, b) {
    // While its download question is open the question takes the button's place.
    const asking = confirming(view, b.anchor);
    return el("div", { class: "engines-baseline", role: "group", "aria-label": ctx.t("engines.baseline.title", { version: b.version }) }, [
      el("p", { class: "engines-baseline-title" }, [kit.icon("warning"), el("span", { text: ctx.t("engines.baseline.title", { version: b.version }) })]),
      el("p", { class: "kit-muted", text: ctx.t("engines.baseline.why") }),
      commandBox(ctx, b.command),
      asking ? null : el("div", { class: "kit-actions" }, [
        kit.button({ label: ctx.t("engines.baseline.download"), icon: "cloud-download", title: ctx.t("engines.gate.download"),
          onClick: function () { ctx.op(b.download.op, b.download.args || null); } })])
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
      view.baseline && view.baseline.anchor === "upgrade" ? baselineBlock(ctx, view, view.baseline) : null,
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

  /** After a default change: Go Back, Remove the old model, and how many texts the old model made. */
  function followUps(ctx, view, f) {
    // The slot comes first: a Go Back or Remove run reports here, inside the opened section.
    const parts = [slot("follow")];
    if (f.oldTexts) {
      parts.push(el("p", {}, [el("span", { text: kit.tp("engines.follow.old_texts", f.oldTexts) }), " ",
        kit.button({ label: ctx.t("engines.follow.open_review"), kind: "link", busyOnClick: false,
          onClick: function () { ctx.command("saropaTranslate.openScreen"); } })]));
    }
    const actions = [];
    if (f.goBack) { actions.push(actionButton(ctx, view, f.goBack)); }
    f.remove.forEach(function (r) {
      actions.push(el("span", { class: "engines-remove" }, [actionButton(ctx, view, r.action),
        r.endsGoBack ? el("span", { class: "engines-small", text: ctx.t("engines.follow.ends_go_back") }) : null]));
    });
    if (actions.length) { parts.push(el("div", { class: "kit-actions" }, actions)); }
    // Secondary (nothing here is needed for setup to work), so it starts closed with its action count.
    return kit.fold({ id: "engines.follow", title: ctx.t("engines.follow.title"), count: actions.length || null,
      class: "engines-follow", children: parts }).node;
  }

  // ------------------------------------------------------------------ engines

  /** The inline key field of an online service row: a password field that is cleared once sent. */
  function keyControls(ctx, row) {
    const engine = row.id.slice(4);
    const input = el("input", { type: "password", class: "engines-key-input", autocomplete: "off", spellcheck: "false",
      "aria-label": ctx.t("engines.key.field", { service: engine }), placeholder: ctx.t("engines.key.placeholder") });
    const store = kit.button({ label: ctx.t("engines.action.key_set"), onClick: function () {
      const value = input.value;
      // The field is emptied at once: the key must not stay in the page.
      input.value = "";
      ctx.op("keySet", { engine: engine, key: value });
    } });
    const form = el("div", { class: "engines-key", hidden: true }, [input, store]);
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
   * A setting's name with its (i) button, which opens the catalog's explanation inline under it (settings
   * UI plan 4.7 item 2): a real button (Enter and Space), aria-expanded set, focus kept on the button.
   */
  function settingName(ctx, s) {
    const aboutId = "engines-about-" + s.id.replace(/[^A-Za-z0-9_-]/g, "_") + "-" + (s.suffix || "");
    const about = el("p", { class: "set-about", id: aboutId, hidden: true, text: s.about });
    const button = kit.iconButton("info", ctx.t("engines.settings.info", { name: s.label }), function () {
      about.hidden = !about.hidden;
      button.setAttribute("aria-expanded", String(!about.hidden));
    }, { class: "set-info" });
    button.setAttribute("aria-expanded", "false");
    button.setAttribute("aria-controls", aboutId);
    return { head: el("span", { class: "set-setting-name" }, [el("span", { class: "set-setting-label", text: s.label }), button]), about: about };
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
    node.addEventListener("click", function () {
      const next = !s.on;
      if (!(s.confirm && next)) {
        node.setAttribute("aria-checked", String(next));
        status.replaceChildren(kit.spinner(), el("span", { text: ctx.t("engines.settings.saving") }));
        node.disabled = true;
      }
      ctx.op(op, Object.assign({}, args, { on: next }));
    });
    return el("div", { class: "set-setting engines-setting", dataset: { row: s.id } }, [
      el("div", { class: "set-setting-head" }, [name.head, el("span", { class: "set-setting-control" }, [status, node])]), name.about]);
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
        s.pinned.fix ? commandBox(ctx, s.pinned.fix) : el("p", { text: ctx.t("engines.settings.pinned_fix_none", { name: s.pinned.name }) })]), "attention"));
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
   * One installed model's settings (plan 4.4): the smaller models to try, in order, each with Remove,
   * and Add from the smaller installed models; for developers, the main-memory switch.
   */
  function modelSettings(ctx, m) {
    const ms = m.settings;
    if (!ms) { return null; }
    const parts = [];
    if (m.stepDown) {
      const name = settingName(ctx, Object.assign({}, m.stepDown, { suffix: m.tag }));
      const add = ms.offered.length ? el("select", { class: "engines-select", "aria-label": ctx.t("engines.settings.add_fallback"),
        dataset: { focus: "fallback-" + m.tag } }, [el("option", { value: "", text: ctx.t("engines.settings.add_fallback") })]
        .concat(ms.offered.map(function (o) { return el("option", { value: o.tag, text: o.version }); }))) : null;
      if (add) {
        add.addEventListener("change", function () { if (add.value) { ctx.op("fallback", { tag: m.tag, add: add.value }); } });
      }
      parts.push(el("div", { class: "set-setting engines-setting", dataset: { row: m.stepDown.id + ":" + m.tag } }, [
        el("div", { class: "set-setting-head" }, [name.head]), name.about,
        ms.fallbacks.length ? el("ol", { class: "engines-fallbacks" }, ms.fallbacks.map(function (f) {
          return el("li", { class: "set-chip" }, [el("span", { text: f.version }),
            kit.iconButton("close", ctx.t("engines.settings.remove_fallback", { version: f.version }), function () {
              ctx.op("fallback", { tag: m.tag, remove: f.tag });
            }, { class: "set-chip-remove" })]);
        })) : el("p", { class: "kit-muted", text: ctx.t("engines.settings.no_fallback") }),
        add || el("p", { class: "kit-muted", text: ctx.t("engines.settings.no_smaller") })]));
    }
    if (m.offloadText && ms.offload !== null) {
      parts.push(switchRow(ctx, Object.assign({}, m.offloadText, { on: ms.offload, confirm: null, outcome: null, suffix: m.tag }),
        "offload", { tag: m.tag }));
    }
    parts.push(outcomeLine(ctx, ms.outcome));
    return el("div", { class: "engines-model-settings" }, parts);
  }

  // ------------------------------------------------------------------ models

  /** "on this PC" facts: size, build and date, or "not on this PC". */
  function onPc(ctx, m) {
    if (m.installed === null) { return ctx.t("engines.table.unknown"); }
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
   * The inline fix of a model row that carries a warning badge: a button named for the act (Download,
   * Show, Re-check), or one plain sentence when no button can do it. The "..." menu alone hid the act.
   */
  function modelFix(ctx, m) {
    if (m.fix) {
      const fix = m.fix;
      return el("div", { class: "kit-actions" }, [kit.button({ label: actionLabel(ctx, fix), kind: "secondary", title: fix.gate ? ctx.t("engines.gate." + fix.gate) : null,
        icon: fix.gate === "download" ? "cloud-download" : null,
        onClick: function () {
          // Scroll fixes only move the view; the rest send the same op the menu sends.
          if (fix.scrollTo) { scrollToPart(fix.scrollTo); return; }
          ctx.op(fix.op, fix.args || null);
        } })]);
    }
    return m.fixText ? el("p", { class: "kit-muted", text: ctx.t(m.fixText) }) : null;
  }

  /** One model row's content (a table row that stacks under 600 px). */
  function modelContent(ctx, m, menuFor) {
    const tags = [];
    // Each card states its status once: a role chip only when the row has no status badge saying it.
    // (The suggested row always has one, so it needs no chip at all.)
    if (!m.word && m.role === "current") { tags.push(ctx.t("engines.table.role.current")); }
    // A too-big model sits in the "Too big for this card" group and the Graphics card line says it, so no chip.
    const box = el("div", { class: kit.names("engines-model", m.role === "too_big" && "is-dim") }, [
      el("div", { class: "engines-model-name" }, [el("strong", { text: m.version }), el("span", { class: "engines-tag", text: m.tag }),
        tags.map(function (tag) { return el("span", { class: "engines-role", text: tag }); })]),
      el("span", { class: "engines-model-fact" }, [el("span", { class: "engines-small", text: ctx.t("engines.table.on_pc") }), el("span", { text: onPc(ctx, m) })]),
      el("span", { class: "engines-model-fact" }, [el("span", { class: "engines-small", text: ctx.t("engines.table.fit") }), el("span", { text: fit(ctx, m) })]),
      measure(ctx, m.brokenPct, "engines.table.broken"),
      measure(ctx, m.goodPct, "engines.table.good"),
      el("span", { class: "engines-model-fact" }, [el("span", { class: "engines-small", text: ctx.t("engines.table.license") }),
        el("span", { class: m.license ? null : "is-untested", text: m.license || ctx.t("engines.table.unknown") })]),
      m.sample ? el("span", { class: "engines-small engines-model-test", text: ctx.t("engines.table.tested", { sample: kit.number(m.sample), date: m.testDate || "" }) }) : null,
      modelFix(ctx, m),
      // Fallbacks and main memory for an installed model (settings UI plan 4.4).
      modelSettings(ctx, m)
    ]);
    const menu = menuFor(m);
    if (menu) {
      box.appendChild(menu.button);
      menu.attach(box);
    }
    return box;
  }

  /**
   * Which model group a row belongs to. The model in use and the suggestion always stay in the main
   * list; a model this card cannot run, or one that is not on this PC and has no known fit or test
   * result, is of no use here and goes to a closed group.
   */
  function modelGroup(m) {
    if (m.inUse || m.role === "suggested") { return "models"; }
    if (m.role === "too_big" || m.fits === false) { return "too_big"; }
    const untested = m.brokenPct === null && m.goodPct === null;
    return m.installed !== true && (untested || m.fits === null) ? "other" : "models";
  }

  /** The tone of a group header: its worst row, so a closed group never hides a warning or an error. */
  function worstLevel(rows) {
    // Neutral rows (a fact, not a status) come last, so they never lift a group's tone.
    const found = ["problem", "attention", "checking", "ok", "neutral"].find(function (level) {
      return rows.some(function (r) { return r.level === level; });
    });
    return found || null;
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

  /** The Free up disk space heading drawn last (the focus target of the Disk space row); null before it is drawn. */
  let blobsHeading = null;

  /**
   * Bring the Free up disk space section into view and move keyboard focus to its heading, so a click on the Disk
   * space row at the top visibly lands on the cleanup section (and a screen reader announces where it went).
   */
  function focusBlobs() {
    scrollToPart("blobs");
    // preventScroll: scrollToPart has already placed the section; focus alone must not jump the page a second time.
    if (blobsHeading && blobsHeading.focus) { blobsHeading.focus({ preventScroll: true }); }
  }

  // Literal keys per unit (not built from the unit name) so the key check can see every string the row uses.
  const AGE_KEYS = { min: "engines.diskrow.age_min", hour: "engines.diskrow.age_hour", day: "engines.diskrow.age_day" };

  /**
   * The Disk space row at the top (summary of the last scan, never a warning): one plain line and at most one
   * button, no box (plus the scan's age, and Scan Again once the scan is old). Before any scan the button runs the same read-only scan as the card below; after a scan with
   * something unused the button only goes to the card; after a scan with nothing unused there is no button because
   * nothing is left to do.
   */
  function diskSummaryRow(ctx, b) {
    const sum = b.summary;
    const children = [];
    if (b.busy === "scanning") {
      // The scan is running: its progress is the spinner here and the run bar; no button until it ends.
      children.push(kit.spinner(), el("span", { text: ctx.t("engines.blobs.scanning") }));
    } else if (sum.state === "unscanned") {
      children.push(el("span", { text: ctx.t("engines.diskrow.unscanned") }),
        kit.button({ label: ctx.t(b.scan.label), kind: "secondary", busyOnClick: false, onClick: function () {
          // Same op as the card's own button (read only); then land on the card so the result is seen where it is drawn.
          ctx.op(b.scan.op, null);
          focusBlobs();
        } }));
    } else if (sum.state === "none") {
      children.push(el("span", { text: ctx.t("engines.diskrow.none") }));
    } else {
      children.push(el("span", { text: sum.size ? ctx.t("engines.diskrow.some", { size: sum.size }) : ctx.t("engines.diskrow.some_unsized") }),
        kit.button({ label: ctx.t("engines.diskrow.show"), kind: "link", busyOnClick: false, onClick: focusBlobs }));
    }
    // How old the held scan is, said once (the card below does not repeat it). The host computes the unit and count
    // from the scan's recorded time, so this stays a plain read and tests inject the clock on the host side.
    if (b.busy !== "scanning" && sum.age) {
      const age = sum.age;
      children.push(el("span", { class: "kit-muted", text: age.unit === "now" ? ctx.t("engines.diskrow.age_now")
        : kit.tp(AGE_KEYS[age.unit], age.count, { count: age.count }) }));
      // An old scan is plain info with its verb, not a warning: Scan Again runs the same read-only scan and lands on the card.
      if (sum.old) {
        children.push(kit.button({ label: ctx.t("engines.diskrow.again"), kind: "secondary", busyOnClick: false, onClick: function () {
          ctx.op(b.scan.op, null);
          focusBlobs();
        } }));
      }
    }
    return el("p", { class: "engines-disk-row", role: "status" }, children);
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
    const onKey = function (event) { if (event.key === "Escape" && stillArmed()) { ctx.op("blobsCancel", null); } };
    const onClick = function (event) {
      const t = event.target;
      if (!(t && t.closest && t.closest(".btn")) && stillArmed()) { ctx.op("blobsCancel", null); }
    };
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
    const select = el("select", { class: "engines-select", "aria-label": ctx.t("engines.blobs.move_to") },
      s.dests.map(function (d) { return el("option", { value: d.path, text: d.path, selected: d.selected }); })
        .concat([el("option", { value: "", text: ctx.t("engines.blobs.dest_other") })]));
    select.addEventListener("change", function () { ctx.op("blobsDest", { path: s.path, dest: select.value }); });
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
    const anyChecked = models.some(function (m) { return m.checked; });
    const out = s.outcome;
    return el("li", { class: "engines-blobs-store" }, [
      el("span", { class: "engines-blobs-path", text: s.path }), el("span", { class: "kit-muted", text: " " + facts }),
      list,
      // Neutral information (not a warning): why this folder has no checkboxes; its Move and Delete are right below.
      s.unreadable ? el("span", { class: "kit-muted engines-blobs-dest", text: ctx.t("engines.blobs.models_unreadable") }) : null,
      pickable && anyChecked && s.dests && s.dests.length ? blobsDest(ctx, s) : null,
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
      s.warn ? el("p", { class: "engines-blobs-warn", role: "alert" }, [kit.icon("warning", { tone: "warn" }), el("span", { text: " " + blobsSay(ctx, s.warn) })]) : null,
      out ? el("div", { class: "engines-blobs-outcome", role: out.ok ? "status" : "alert" }, [el("span", { text: out.text }),
        out.logRef ? kit.button({ label: ctx.t("kit.run.open_log"), kind: "secondary", icon: "go-to-file", busyOnClick: false,
          onClick: function () { ctx.openRef(out.logRef); } }) : null,
        out.actions.length ? el("span", { class: "kit-actions" }, out.actions.map(function (a) { return blobsButton(ctx, a); })) : null,
        out.say ? el("p", { class: "kit-muted", text: blobsSay(ctx, out.say) }) : null,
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
      b.busy ? el("span", { class: "kit-muted", role: "status" }, [kit.spinner(), el("span", { text: " " + ctx.t(b.busy === "scanning" ? "engines.blobs.scanning" : "engines.blobs.working") })]) : null])];
    if (b.outcome) {
      children.push(el("p", { class: "engines-blobs-outcome", role: b.outcome.ok ? "status" : "alert" }, [el("span", { text: b.outcome.text }),
        b.outcome.logRef ? kit.button({ label: ctx.t("kit.run.open_log"), kind: "secondary", icon: "go-to-file", busyOnClick: false,
          onClick: function () { ctx.openRef(b.outcome.logRef); } }) : null]));
    }
    // Undo Move sits right under the Move's verdict, in this same card: one secondary button that confirms in place
    // like every other button here. It is absent once used or replaced by the next Move (the host drops it).
    if (b.undo) { children.push(el("div", { class: "kit-actions" }, [blobsButton(ctx, b.undo, "secondary")])); }
    if (r) {
      // The store in use: its unused blobs (count and size said once), why they cannot change, their actions.
      children.push(r.unused ? el("p", { text: blobsSay(ctx, r.unused.say) }) : el("p", { class: "kit-muted", text: ctx.t("engines.blobs.none") }));
      if (r.unused) {
        // Collapsed: the facts a person wants before deleting. Each file is one list item with each fact once.
        children.push(el("details", { class: "engines-blobs-why" }, [el("summary", { text: ctx.t("engines.blobs.why_title") }),
          el("p", { class: "kit-muted", text: ctx.t("engines.blobs.why_note") }),
          el("ul", { class: "engines-blobs-list" }, r.unused.items.map(function (i) { return blobsFile(ctx, i); })
            .concat(r.unused.more ? [el("li", { class: "kit-muted", text: ctx.t("engines.blobs.more", { count: r.unused.more }) })] : []))]));
      }
      if (r.blocked) { children.push(el("p", { class: "kit-muted", text: blobsSay(ctx, r.blocked) })); }
      if (r.partial) { children.push(el("p", { class: "kit-muted", text: blobsSay(ctx, r.partial) })); }
      // Half copies of a canceled move: the sentence and the button that removes them, together.
      if (r.unfinished) {
        children.push(el("p", { class: "kit-muted", text: blobsSay(ctx, r.unfinished.say) }),
          el("div", { class: "kit-actions" }, [blobsButton(ctx, r.unfinished.remove)]));
      }
      // A scan kept from an earlier session says so once, in plain words, so the first Delete or Move click that scans again is not a surprise.
      if (b.restored) { children.push(el("p", { class: "kit-muted", text: ctx.t("engines.blobs.restored") })); }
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
    if (b.outcome && !b.outcome.ok && !b.outcome.fixed) { children.push(el("p", { class: "kit-muted", text: ctx.t("engines.blobs.retry") })); }
    const box = el("div", { class: "engines-blobs", "aria-label": ctx.t("engines.blobs.title") }, children);
    // One marker for the whole part, and only once there is something to report. The level is "ok"
    // (green) unless a scan is blocked or failed, so the idle card is never drawn as a warning.
    const card = r || b.outcome || b.undo ? kit.statusFrame(box, b.level) : box;
    // The section's own heading and one-sentence intro sit above the card, outside it: a heading in the
    // card would be a second box. The part is the last one on the tab (see mount), so it is not lost
    // among the engine and model status cards.
    // tabindex -1: the heading is not a tab stop, but the Disk space row at the top moves focus here (focusBlobs).
    blobsHeading = el("h3", { class: "engines-section-title", tabindex: "-1", text: ctx.t("engines.blobs.section") });
    return [blobsHeading, el("p", { class: "kit-muted", text: ctx.t("engines.blobs.intro") }), card];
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
          return kit.button({ label: ctx.t(b.label), kind: "secondary", onClick: function () { ctx.op(b.op, b.args || null); } });
        })) : null,
        slot("signin")]);
    const box = el("div", { class: "engines-blobs", "aria-label": ctx.t("engines.signin.title") }, children.filter(Boolean));
    // Plain information stays unframed: only a state that needs the person, or a working entry, is marked.
    const card = s.level === "neutral" ? box : kit.statusFrame(box, s.level);
    return [el("h3", { class: "engines-section-title", text: ctx.t("engines.signin.title") }), card];
  }

  function programPart(ctx, p, asked) {
    const children = [el("p", {}, [el("span", { text: ctx.t("engines.program.folder") + " " }),
      el("code", { class: "engines-blobs-path", text: p.folder })])];
    // A move that stopped part way: the sentence and the one button that brings a working Ollama back.
    if (p.unfinished) {
      children.push(el("p", { role: "alert", text: ctx.t("engines.program.unfinished", { old: p.unfinished.old, new: p.unfinished.target }) }),
        el("div", { class: "kit-actions" }, [asked ? null : programButton(ctx, p.unfinished.recover, "action")]));
    }
    if (p.busy) {
      children.push(el("p", { class: "kit-muted", role: "status" }, [kit.spinner(),
        el("span", { text: " " + ctx.t(p.busy === "checking" ? "engines.program.checking" : "engines.program.working") })]));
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
        p.outcome.logRef ? kit.button({ label: ctx.t("kit.run.open_log"), kind: "secondary", icon: "go-to-file", busyOnClick: false,
          onClick: function () { ctx.openRef(p.outcome.logRef); } }) : null]));
      if (p.outcome.fixes.length) {
        children.push(el("div", { class: "kit-actions" }, p.outcome.fixes.map(function (b) { return programButton(ctx, b); })));
      }
    }
    // Move Ollama is the card's forward step; Choose New Folder stays beside it. Both step aside while the bar asks.
    // An unfinished move hides them too: Finish Recovery comes first, and a new check would only refuse.
    if (!asked && !p.busy && !p.unfinished) {
      children.push(el("div", { class: "kit-actions" }, [p.move ? programButton(ctx, p.move, "action") : null,
        programButton(ctx, p.choose, p.move ? "secondary" : "action")]));
    }
    children.push(slot("program"));
    const box = el("div", { class: "engines-blobs", "aria-label": ctx.t("engines.program.section") }, children);
    // Neutral until there is something to report: the idle card is plain information, never a warning.
    const card = p.check || p.outcome || p.unfinished ? kit.statusFrame(box, p.level) : box;
    return [el("h3", { class: "engines-section-title", text: ctx.t("engines.program.section") }),
      el("p", { class: "kit-muted", text: ctx.t("engines.program.intro") }), card];
  }

  function create() {
    const parts = {};
    let holder = null;
    let first = null;
    let lastView = null;
    let models = null;
    let engines = null;
    // The closed section with the model list's background facts.
    let about = null;
    const menus = {};
    const drawn = {};
    // Whether the person opened the change-folder help (it is always open while the disk is low).
    let diskOpen = false;
    // The warning rows of the Engines list last seen (ids joined), so the group opens once per new warning.
    let enginesWarnSig = "";
    let picker = null;
    // The open confirmation's bar and the data it was drawn from (see placeConfirm).
    let confirmNode = null;
    let confirmKey = null;

    const contents = {};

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
      if (!parts[name]) { parts[name] = el(tag || "div", { class: "engines-part engines-part-" + name }); }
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
      const slotNode = c && c.anchor ? Array.prototype.slice.call(holder.querySelectorAll(".run-slot")).filter(function (n) { return n.dataset.anchor === c.anchor; })[0] : null;
      const top = part("confirm");
      const target = slotNode || top;
      if (confirmKey === key && confirmNode && confirmNode.parentNode === target) { return; }
      if (confirmNode && confirmNode.parentNode) { confirmNode.remove(); }
      confirmNode = null;
      confirmKey = key;
      top.hidden = true;
      if (!c) { return; }
      confirmNode = ctx.confirmBar({ id: c.id, text: c.text, label: c.action });
      target.appendChild(confirmNode);
      if (target === top) { top.hidden = false; }
    }

    /** The row menu of a model: what applies to it, plus Copy Download Command (kit context menu). */
    function menuFor(ctx) {
      return function (m) {
        const items = m.actions.map(function (a, i) { return { id: String(i), label: actionLabel(ctx, a), icon: a.gate === "download" ? "cloud-download" : null }; });
        items.push({ id: "copy", label: ctx.t("engines.action.copy_command"), icon: "copy" });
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
          if (id === "copy") {
            if (root.navigator && root.navigator.clipboard) { root.navigator.clipboard.writeText(m.command).then(null, function () {}); }
            return;
          }
          const action = m.actions[Number(id)];
          if (!action) { return; }
          // "Use for One Language" opens the inline language picker instead of asking a question.
          if (action.op === "useForLanguage") { openPicker(ctx, m); return; }
          ctx.op(action.op, action.args || null);
        };
        return menu;
      };
    }

    /**
     * The model folder's control under the Models header: one line saying what is needed, a Change
     * folder toggle and Copy setting. Ollama reads its folder only at start, and the hub never edits
     * Ollama's own settings, so the fix is the person's, with the exact text ready to copy.
     */
    function diskFolder(ctx, d) {
      // The help (and its Copy box) exists only while shown, so a closed control adds nothing to the page.
      const help = function () {
        return el("div", { class: "engines-disk-folder-body" }, [
          el("p", { class: "kit-muted", text: ctx.t(d.low ? "engines.folder.low" : "engines.folder.explain") }),
          el("p", { class: "kit-muted", text: ctx.t("engines.folder.how") }),
          // Copy holds the variable name alone: that is the literal a person pastes into the Name field of the
          // environment-variable dialog. The old "=<new folder>" tail was a placeholder that had to be edited out.
          commandBox(ctx, "OLLAMA_MODELS")]);
      };
      const card = el("div", { class: "engines-disk-folder" });
      const draw = function () {
        const toggle = kit.button({ label: ctx.t("engines.folder.change"), kind: "secondary", busyOnClick: false,
          onClick: function () { diskOpen = !diskOpen; draw(); } });
        // Fix: while the disk is low the help is always open, so the toggle did nothing on click (a silent
        // control). It is drawn only when the help can really open and close.
        card.replaceChildren();
        if (!d.low) { card.appendChild(el("div", { class: "kit-actions" }, [toggle])); }
        // A low disk keeps the fix open: the warning must never show without its remedy.
        if (d.low || diskOpen) { kit.append(card, help()); }
      };
      draw();
      // Always inside a framed card: unframed, the control floated loose in the page. Neutral when the disk is fine
      // (a fact, not a status); attention only when the disk is low, and then the help below is open (its fix).
      return kit.statusFrame(card, d.low ? "attention" : "neutral");
    }

    /** The inline language picker of "Use for One Language" (a list, never a typed field). */
    function openPicker(ctx, m) {
      picker = { tag: m.tag, version: m.version };
      drawPicker(ctx);
    }

    /** Draw or hide the picker from the current languages. */
    function drawPicker(ctx) {
      const node = part("picker");
      node.replaceChildren();
      const langs = (lastView && lastView.languages) || [];
      if (!picker) { node.hidden = true; return; }
      node.hidden = false;
      if (!langs.length) {
        kit.append(node, el("p", { class: "kit-muted", text: ctx.t("engines.picker.no_languages") }));
        return;
      }
      const select = el("select", { class: "engines-select", "aria-label": ctx.t("engines.picker.label") },
        langs.map(function (l) { return el("option", { value: l.locale, text: l.name + " (" + l.locale + ")" }); }));
      const use = kit.button({ label: ctx.t("engines.picker.use", { version: picker.version }), onClick: function () {
        ctx.op("useForLanguage", { tag: picker.tag, locale: select.value });
      } });
      const back = kit.button({ label: ctx.t("engines.picker.default"), kind: "secondary", busyOnClick: false, onClick: function () {
        ctx.op("defaultForLanguage", { locale: select.value });
      } });
      const close = kit.iconButton("close", ctx.t("engines.picker.close"), function () { picker = null; drawPicker(ctx); });
      kit.append(node, el("div", { class: "kit-card engines-picker-card", role: "group", "aria-label": ctx.t("engines.picker.title", { version: picker.version }) }, [
        el("div", { class: "engines-node-head" }, [el("h3", { class: "engines-node-title", text: ctx.t("engines.picker.title", { version: picker.version }) }), close]),
        select, el("div", { class: "kit-actions" }, [use, back])]));
      kit.nextFrame(function () { select.focus(); });
    }

    /** The prerequisite card (plan 4.2): Python or the tool files missing. */
    function unavailableCard(ctx, u) {
      const key = "engines.unavailable." + u.reason;
      return kit.statusFrame(el("div", { class: "kit-card kit-unavailable" }, [
        el("h2", { class: "kit-headline-title" }, [kit.icon("circle-slash", { tone: "missing" }), el("span", { text: ctx.t(key + ".title") }),
          kit.status({ level: u.level }).node]),
        el("p", { text: ctx.t(key + ".why", { minimum: u.minimum }) }),
        u.reason === "no_python" || u.reason === "old_python" ? pageLink(ctx, "engines.unavailable.get_python", "https://www.python.org/downloads/") : null
      ]), u.level);
    }

    /** Draw the whole view by parts. */
    function draw(state, ctx) {
      // While a confirmation is open its action is the one primary button (style guide: one per tab),
      // so the step that asked for it is drawn as a secondary button until the bar closes.
      const view = state.confirm ? Object.assign({}, state, { primary: null }) : state;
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
      about.node.hidden = blocked;
      if (blocked) {
        redraw("unavailable", view.unavailable, function (u) { return unavailableCard(ctx, u); });
        // Fix: "blobs" was left out, so a Free up disk space card drawn before Python went missing stayed on screen with live
        // Delete/Move buttons whose scripts cannot run; it is cleared with the other parts.
        ["error", "flow", "upgrade", "changed", "follow", "enginesTop", "tableTop", "keysNote", "hiddenEngines", "diskFolder", "licenses", "list", "online", "picker", "settingBanners", "settingSwitches", "blobs", "diskSummary", "program", "signin"]
          .forEach(function (name) { redraw(name, null); });
        return;
      }
      redraw("unavailable", null);
      // A failed check: the failure on top; the last good result stays drawn below it (plan 4A.3).
      // The line is the screen's own plain sentence, never Python's raw words (visual pass 1 showed
      // "Python" and a file name), and Open Log opens the log the path names.
      redraw("error", view.error, function (e) {
        return [kit.failure(Object.assign(kit.causeProps(e, ctx, { line: ctx.t("engines.failed"), fix: ctx.t("engines.failed_fix") }),
          { log: e.log, onOpenLog: e.logRef ? function () { ctx.openRef(e.logRef); } : null })),
          e.lastGoodAt && view.flow.length ? el("p", { class: "kit-last-good-label" }, kit.relTime(e.lastGoodAt, "kit.state.last_good")) : null];
      });
      redraw("flow", view.flow.length ? { flow: view.flow, status: view.status, blocked: view.blocked, at: view.checkedAt, primary: view.primary, asked: asked } : null, function () {
        return [flowHead(ctx, view),
          // With a full-row node the left-to-right arrows would point nowhere; the step numbers keep the order.
          el("ol", { class: kit.names("engines-flow", view.flow.some(hasStep) && "has-steps"), "aria-label": ctx.t("engines.flow.title") }, view.flow.map(function (n) { return flowNode(ctx, view, n); }))];
      });
      // One marker for the group (owner ruling): the chart's headline badge names the chain's warning,
      // so the chart itself carries the border and settleMarkers draws the steps of the same severity
      // plain (their own words stay as text). A failed check has its own failure card instead, and a
      // green chain keeps each step's green marks, since only warnings are deduplicated.
      const flowLevel = chainLevel(view);
      const flowWarn = view.flow.length && view.status !== "failed" && (flowLevel === "problem" || flowLevel === "attention");
      kit.statusFrame(part("flow"), flowWarn ? flowLevel : null);
      redraw("upgrade", view.upgrade ? { card: view.upgrade, primary: view.primary, asked: asked, baseline: view.baseline } : null,
        function (d) { return upgradeCard(ctx, view, d.card, asked === "upgrade"); });
      // One click applies Make Default (no confirm bar): this notice in the step's own area is the
      // feedback, with an inline Undo back to the previous default. It clears on Dismiss, Undo or the
      // next change (the controller drops it).
      redraw("changed", view.defaultChange, function (c) { return defaultChanged(ctx, view, c); });
      redraw("follow", view.followUps, function (f) { return followUps(ctx, view, f); });
      // The slots above the engine list and the model table (key actions; downloads and removals of
      // table rows), with the comparison-model offer when the table's Try failed.
      redraw("enginesTop", true, function () { return slot("engines"); });
      redraw("tableTop", { baseline: view.baseline, asked: asked }, function () {
        return [slot("table"), view.baseline && view.baseline.anchor === "table" ? baselineBlock(ctx, view, view.baseline) : null];
      });
      // Engines: one keyed list; a row changes only when its own data does (kit groupedList). The
      // chart above already says what matters, so the list starts closed under its worst status.
      // Ollama has no row here, so the count and the status cover only the rows that are listed.
      const shownEngines = view.engines.filter(function (r) { return !r.devOnly || view.dev; });
      // With no row at all (no service keys on this system) the section is left out, so no header says
      // zero; the keys note below still says why.
      parts["engines-list"].hidden = blocked || !shownEngines.length;
      engines.update(shownEngines.length ? [{ id: "engines", title: ctx.t("engines.engines.title"), count: shownEngines.length, collapsed: true,
        tone: worstLevel(shownEngines),
        rows: shownEngines.map(function (r) {
          return { id: r.id, level: r.level, word: ctx.t(r.word), label: r.name, content: cached("engine:" + r.id, r, function () { return engineContent(ctx, r); }) };
        }) }] : []);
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
      const facts = view.machine.cardGb === null ? ctx.t("engines.machine.card_unknown") : ctx.t("engines.machine.card", { gb: String(view.machine.cardGb) });
      // The folder Ollama really uses sits beside the free space, so the figure says which drive it is.
      const disk = !view.machine.freeText ? ""
        : view.machine.storePath ? ctx.t("engines.machine.disk_in", { free: view.machine.freeText, folder: view.machine.storePath })
          : ctx.t("engines.machine.disk", { free: view.machine.freeText });
      // The change-folder control: open when the disk is low (it is the fix for that warning), else on request.
      redraw("diskFolder", view.machine.storePath ? { low: view.machine.lowDisk, source: view.machine.storeSource } : null,
        function (d) { return diskFolder(ctx, d); });
      // Useful models first and open; the ones of no use here in closed groups with their count.
      const settings = view.settings || null;
      const toRow = function (m) {
        // The row carries its own settings, so the cached content is made again when they change.
        const row = Object.assign({}, m, { settings: settings && settings.models[m.tag] || null,
          stepDown: settings && settings.stepDown, offloadText: settings && settings.offload });
        return { id: m.tag, level: m.level, word: m.word ? ctx.t(m.word) : undefined, label: m.version,
          content: cached("model:" + m.tag, row, function () { return modelContent(ctx, row, menuFor(ctx)); }) };
      };
      const modelGroups = [
        { id: "models", title: ctx.t("engines.models.title"), detail: [facts, disk].filter(Boolean).join(" · ") },
        { id: "too_big", title: ctx.t("engines.models.too_big_group"), collapsed: true },
        { id: "other", title: ctx.t("engines.models.other_group"), collapsed: true }
      ].map(function (group) {
        const mine = view.models.filter(function (m) { return modelGroup(m) === group.id; });
        // Fix: a low disk also raised this header to attention, but its fix (the change-folder card) sits in a
        // different card above, so the header showed a warning with no control and the fact twice. The
        // change-folder card is now the one marker; the header follows its rows only.
        return Object.assign(group, { count: mine.length, tone: worstLevel(mine), rows: mine.map(toRow) });
      });
      // An empty group is left out, so no header says zero.
      models.update(modelGroups.filter(function (group) { return group.rows.length; }));
      // A warning on the Engines header must not hide its own fix: the group starts closed, so a row that
      // newly needs a step (a service with no key) opens it. Only a changed set of warning rows opens it, so a
      // group the person closes again stays closed over redraws.
      const warnIds = shownEngines.filter(function (r) { return r.level === "attention" || r.level === "problem"; })
        .map(function (r) { return r.id; });
      const warnSig = warnIds.join("|");
      if (warnSig !== enginesWarnSig) {
        enginesWarnSig = warnSig;
        if (warnIds.length) { engines.reveal(warnIds[0]); }
      }
      // The Disk space row at the top: only the summary and the scan state, so a scan elsewhere on the tab redraws it
      // and an unrelated state change does not.
      redraw("diskSummary", view.blobs ? { summary: view.blobs.summary, busy: view.blobs.busy, scan: view.blobs.scan } : null,
        function () { return diskSummaryRow(ctx, view.blobs); });
      // Unused Ollama files, stores and models: its own section at the very end of the tab.
      redraw("blobs", view.blobs || null, function (b) { return blobsPart(ctx, b); });
      // The Ollama program folder card; its confirmation anchor is in the key so the bar's open and close redraw it.
      redraw("program", view.program ? { program: view.program, asked: asked === "program" } : null,
        function (d) { return programPart(ctx, d.program, d.asked); });
      redraw("signin", view.signin ? { signin: view.signin, asked: asked === "signin" } : null,
        function (d) { return signinPart(ctx, d.signin, d.asked); });
      // Read Model Licenses and what the last click recorded, under the models card.
      const unreached = view.online.state === "failed" || view.online.state === "offline";
      // The header carries a warning only for an online lookup that did not get through: its fix (Look Online
      // Now) is in the same section. An old list has nothing a click here can clear, so it is plain info.
      about.update({ level: unreached ? "attention" : "ok" });
      // Fix: the section started closed, so its warning showed on the header while the fix (Look Online Now)
      // stayed hidden inside. It opens by itself while the lookup has not got through; a choice the person
      // made is kept (defaultOpen never overrides it).
      about.defaultOpen(unreached);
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
      if (picker) { drawPicker(ctx); }
      // Fix: the question was placed before the settings card existed, so a widening switch's question found no
      // slot and fell back to the top part. It is placed last, after every part (and its slot) is drawn.
      placeConfirm(ctx, view);
    }

    return {
      /** Called once: the parts in their fixed order, and the first-check skeleton until data arrives. */
      mount: function (node, ctx) {
        // A new init mounts this same object again: start from nothing, so no old signature skips a draw.
        [parts, drawn, contents, menus].forEach(function (store) { Object.keys(store).forEach(function (k) { delete store[k]; }); });
        picker = null;
        confirmNode = null;
        confirmKey = null;
        diskOpen = false;
        enginesWarnSig = "";
        lastView = null;
        holder = el("div", { class: "kit-tab engines-tab" });
        node.appendChild(holder);
        engines = kit.groupedList({ label: ctx.t("engines.engines.title"), foldId: "engines.engines" });
        models = kit.groupedList({ label: ctx.t("engines.models.title"), foldId: "engines.models" });
        // Licenses, the list's date and the online lookup are background facts: one closed section.
        about = kit.fold({ id: "engines.about", title: ctx.t("engines.about.title") });
        ["confirm", "unavailable", "error", "diskSummary", "flow", "upgrade", "changed", "follow", "settingBanners"].forEach(function (name) { holder.appendChild(part(name)); });
        holder.appendChild(part("enginesTop"));
        holder.appendChild(part("engines-list"));
        parts["engines-list"].appendChild(engines.node);
        holder.appendChild(part("keysNote"));
        holder.appendChild(part("hiddenEngines"));
        holder.appendChild(part("settingSwitches"));
        holder.appendChild(part("tableTop"));
        holder.appendChild(part("diskFolder"));
        holder.appendChild(part("models-list"));
        parts["models-list"].appendChild(models.node);
        holder.appendChild(part("picker"));
        holder.appendChild(about.node);
        ["licenses", "list", "online"].forEach(function (name) { about.body.appendChild(part(name)); });
        // Last on the tab, after every engine, model and status card and the closed background section:
        // it was drawn mid-stack among the yellow status cards, where it went unseen.
        // The program folder card sits just above the model folder tools it sends people to (the cleanup stays last).
        holder.appendChild(part("program"));
        holder.appendChild(part("blobs"));
        // Under the setup chart: the switch belongs to the Ollama step, not to the model folder tools below.
        holder.insertBefore(part("signin"), part("upgrade"));
        Object.keys(parts).forEach(function (name) { if (name !== "engines-list" && name !== "models-list") { parts[name].hidden = true; } });
        about.node.hidden = true;
        first = firstCheckView(ctx);
        holder.insertBefore(first.node, holder.firstChild);
      },
      /** A new view model: the first check's skeleton gives way to the parts, which move only where changed. */
      update: function (state, ctx) {
        const view = state || {};
        const waiting = view.status === "not_checked" || !view.status;
        // Back to "not checked yet" (another folder opened): the skeleton returns over hidden parts.
        if (waiting && !first) {
          Object.keys(parts).forEach(function (name) { parts[name].hidden = true; drawn[name] = undefined; });
          about.node.hidden = true;
          first = firstCheckView(ctx);
          holder.insertBefore(first.node, holder.firstChild);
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
      frame: function (frameState) {
        if (first) { first.update(frameState && frameState.rechecking); }
      },
      destroy: function () {
        Object.keys(menus).forEach(function (k) { menus[k].destroy(); });
        if (holder) { holder.remove(); }
      }
    };
  }

  root.SaropaScreen.register("engines", create());
  // Exposed for the unit tests only.
  root.SaropaEnginesTab = { create: create };
})(typeof window !== "undefined" ? window : globalThis);
