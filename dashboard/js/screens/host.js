/*
 * The screen side of contract C-B (extension/src/screens/protocol.ts is the extension side; the two
 * must name the same messages). It owns the one VS Code API handle of the webview, builds the frame
 * from "init", hands each tab its state, and is the only way a tab talks to the extension.
 *
 *   SaropaScreen.register(tabId, {mount(node, ctx), update(state, ctx), destroy(), frame?(frame, ctx)})
 *   SaropaScreen.send(msg)
 *
 * Extension to screen: init {section, tabs:[{id,label,count}], active, frame, dev, features,
 *   strings?, folds?}, frame {frame}, tab {tab, state, version}, serviceReply {id, ok, result?, error?},
 *   activate {tab}.
 * Screen to extension: ready, switchTab {tab}, refresh, stop {runId}, openLog {runId},
 *   openRef {ref}, op {tab, op, args}, confirm {tab, confirmId}, cancelConfirm {tab, confirmId},
 *   service {id, name, request}, command {command}, fold {id, open}, clientError {message, source, line}
 *   (a script error of this page, for the extension log only).
 *
 * A tab is mounted the first time it is shown, then only updated: update() gets the tab's whole view
 * model each time, and the tab moves what changed (kit components have update()). The screen never
 * sends a file path: Open Log names a run, openRef names a token the extension issued.
 *
 * The ctx a tab gets: {tab, section, dev, features, kit, t, tp, frame(), run(), send(msg),
 *   op(op, args), confirm(id), cancelConfirm(id), confirmBar(spec), openRef(ref), command(name, args?),
 *   service(name, request) -> Promise, ui: {get(), set(value)}}.
 */
(function (root) {
  "use strict";

  const i18n = root.SaropaI18n;
  const kit = root.SaropaKit;
  // The ids contract C-B allows; anything else is a defect in a tab and is dropped with a warning.
  // W9: no "overview": its parts are drawn by Translate, Problems, Setup > Languages and Reports.
  // "logs": Check > Logs, the dated run logs read in place.
  // "translators": Check > For Translators, the manual tools for people who read the language.
  // "activity": Translate > Activity, the one list of what runs, waits and finished today.
  const TAB_IDS = ["engines", "languages", "after", "settings", "projects", "problems", "issues", "reports", "logs", "status", "translate", "activity", "review", "finish", "website",
    "benchmark", "translators", "helper", "projectSettings"];
  const SECTION_IDS = ["setup", "audit", "run", "pc"];
  // "pause" and "resume" are the run bar's Pause and the paused bar's Resume (translation runs only). "clientError"
  // carries a script error of this page to the extension log (never shown on the screen).
  const OUT_TYPES = ["ready", "switchTab", "refresh", "stopCheck", "stop", "pause", "keepGoing", "resume", "openLog", "openRef", "op", "confirm", "cancelConfirm", "service", "command", "fold",
    "clientError"];
  // Script errors sent per page load; a loop that throws on every frame must not flood the extension log.
  const MAX_CLIENT_ERRORS = 20;
  // Longest message and source sent (protocol.ts MAX_CLIENT_ERROR cuts there too).
  const MAX_ERROR_TEXT = 500;
  // A page stack keeps its line breaks and is cut here (the extension cuts it again).
  const MAX_STACK_TEXT = 2000;
  let clientErrors = 0;
  // Messages that name a tab must name an allowed one.
  const TABBED = ["switchTab", "op", "confirm", "cancelConfirm"];

  const impls = {};
  const mounted = {};
  const states = {};
  const versions = {};
  // Tab -> the section a "go to" asked for, until the tab is drawn (openPendingSection).
  const sections = {};
  const pending = new Map();
  let vscode = null;
  let frame = null;
  let info = null;
  let nextServiceId = 1;

  /** The VS Code API handle; acquireVsCodeApi may be called once per page, so it is kept. */
  function api() {
    if (vscode === null && typeof root.acquireVsCodeApi === "function") {
      vscode = root.acquireVsCodeApi();
    }
    return vscode;
  }

  /** Warn in the webview console (a developer sees it in the webview developer tools). */
  function warn(text) {
    if (root.console && root.console.warn) {
      root.console.warn("saropa-screen: " + text);
    }
  }

  /**
   * Send one message to the extension, after checking its shape against contract C-B. A wrong
   * message is dropped: the extension would refuse it anyway, and a silent wrong action is worse.
   */
  function send(msg) {
    if (!msg || OUT_TYPES.indexOf(msg.type) < 0) {
      warn("refused message " + JSON.stringify(msg && msg.type));
      return false;
    }
    if (TABBED.indexOf(msg.type) >= 0 && TAB_IDS.indexOf(msg.tab) < 0) {
      warn("refused message for tab " + JSON.stringify(msg.tab));
      return false;
    }
    // Copy Path (kit.withCopyPath): the opener's handler runs in copy mode. Its open message becomes the same message
    // with copy:true (the extension puts the path on the clipboard instead of opening it); any other message is
    // dropped, so the Copy Path twin of a button can never do anything but copy what that button opens.
    if (kit.copying()) {
      if (msg.type !== "openRef" && msg.type !== "openLog" && msg.type !== "command") {
        warn("refused " + msg.type + " during Copy Path");
        return false;
      }
      msg = Object.assign({}, msg, { copy: true });
    }
    const channel = api();
    if (!channel) {
      warn("no VS Code channel");
      return false;
    }
    // A message the channel cannot carry (not cloneable, channel closed) throws here. Fix (error audit G8): that
    // escaped to whichever handler sent it. It is reported and the caller sees false, like any refused message.
    try {
      channel.postMessage(msg);
    } catch (err) {
      kit.reportError("post message to the extension (" + msg.type + ")", err);
      return false;
    }
    // Fix: the Copy Path check mark was set before the channel check, so a missing or closed channel still showed
    // "Copied". It is now set only once the copy message was actually posted.
    if (kit.copying()) {
      kit.copySent();
    }
    return true;
  }

  /**
   * A tab's own script failed (mount, update, frame, destroy): report it with the tab named and, when the panel is
   * still on the page, draw the failure in that tab's panel so the person sees what failed and what to do (the
   * console warning alone reached nobody). `what` names the step in plain words for the report.
   */
  function tabFailed(tab, what, err, panel) {
    warn("tab " + tab + " " + what + " failed: " + (err && err.message));
    const report = kit.reportError("tab " + tab + " " + what, err);
    if (panel) { kit.showError(panel, report, { into: panel }); }
  }

  // The control the person last clicked; a "nothing opened" line is drawn in its card (style guide 7.14).
  let clicked = null;
  // Recorded for every click, before any handler redraws the control away. Fix: only a path link set it, so
  // an Open Log or open-file button sent no card, or the card of the last path link clicked.
  if (root.document && typeof root.document.addEventListener === "function") {
    // Recording the click target cannot fail in a browser; the guard keeps even an odd event from ever stopping a click.
    root.document.addEventListener("click", kit.guard("record the clicked control", function (event) { clicked = event.target; }), true);
    // A go-to still waiting for its section is dropped once the person does something else (openPendingSection).
    ["click", "keydown"].forEach(function (type) {
      root.document.addEventListener(type, kit.guard("drop a waiting go-to", dropPendingSections), true);
    });
  }

  /** Forget every section a "go to" is still waiting for. */
  function dropPendingSections() {
    Object.keys(sections).forEach(function (k) { delete sections[k]; });
  }

  /**
   * Name the clicked control's card on an open request: the run slot of the nearest block around it. Without
   * it the extension's line about a link that opened nothing landed at the top of the screen, out of view.
   */
  function withCard(msg) {
    for (let at = clicked; at && at.querySelectorAll; at = at.parentNode) {
      const slot = at.querySelectorAll(".run-slot")[0];
      if (slot && slot.dataset && slot.dataset.anchor) { return Object.assign(msg, { anchor: slot.dataset.anchor }); }
    }
    return msg;
  }

  /** Open the file or folder behind a path link in a card (kit.linkPaths). */
  function openPath(token, node) {
    clicked = node;
    send(withCard({ type: "openRef", ref: token }));
  }

  /**
   * Open the place a message names with link markup (kit.linkPaths): a screen ("[words](tab:problems)"), a screen for
   * one project ("tab:languages?project=NAME", the project arrives decoded), one section of a screen
   * ("tab:languages#files", after the project when both are given), the last run log ("log:last") or the exact
   * file a token names ("ref:TOKEN", a failing job's own log). A part of the same screen ("here:ID") never reaches here
   * (kit.showAnchor handles it). Every command is on the screen command allow-list (protocol.ts SCREEN_COMMANDS).
   */
  function openTarget(kind, id, node, project, section) {
    if (kind === "ref") {
      // The exact file: the same path the path links open, by the token the extension issued.
      openPath(id, node);
      return;
    }
    if (kind === "log") {
      send({ type: "command", command: "saropaTranslate.openLastLog" });
      return;
    }
    // The focus carries the project (extension.ts openScreen routes it) and the section to open.
    const focus = {};
    if (project) { focus.inProject = project; }
    if (section) { focus.section = section; }
    send({ type: "command", command: "saropaTranslate.openScreen", args: project || section ? [id, focus] : id });
  }
  kit.setTargetOpener(openTarget);

  /** Small per-tab view memory (a collapsed group) that survives the panel being hidden and shown. */
  function uiMemory(tab) {
    return {
      get: function () {
        const channel = api();
        const all = channel && channel.getState ? channel.getState() || {} : {};
        return all[tab] === undefined ? null : all[tab];
      },
      set: function (value) {
        const channel = api();
        if (!channel || !channel.setState) { return; }
        const all = Object.assign({}, (channel.getState && channel.getState()) || {});
        all[tab] = value;
        channel.setState(all);
      }
    };
  }

  /** The context handed to one tab; see the note at the top. */
  function context(tab) {
    const ctx = {
      tab: tab,
      section: info ? info.section : null,
      dev: Boolean(info && info.dev),
      features: (info && info.features) || {},
      kit: kit,
      t: i18n.t,
      tp: kit.tp,
      frame: function () { return frame ? frame.frame() : null; },
      /** The run of this tab, or null (the run bar belongs to the frame; the tab picks its next action from it). */
      run: function () {
        const f = frame ? frame.frame() : null;
        return f && f.run && f.run.tab === tab ? f.run : null;
      },
      send: send,
      op: function (op, args) { return send({ type: "op", tab: tab, op: op, args: args === undefined ? null : args }); },
      confirm: function (confirmId) { return send({ type: "confirm", tab: tab, confirmId: confirmId }); },
      cancelConfirm: function (confirmId) { return send({ type: "cancelConfirm", tab: tab, confirmId: confirmId }); },
      /** The inline confirmation bar wired to confirm and cancelConfirm for spec.id. */
      confirmBar: function (spec) {
        return kit.confirmBar(spec, {
          onConfirm: function () { ctx.confirm(spec.id); },
          onCancel: function () { ctx.cancelConfirm(spec.id); }
        });
      },
      openRef: function (ref) { return send(withCard({ type: "openRef", ref: ref })); },
      // args only reach the extension for saropaTranslate.openScreen (a tab id, then an optional
      // focus object); protocol.ts refuses them on any other command.
      command: function (command, args) {
        return send(args === undefined ? { type: "command", command: command } : { type: "command", command: command, args: args });
      },
      /** Ask a long-lived service (render, lookup); the promise settles on its serviceReply. */
      service: function (name, request) {
        const id = "s" + (nextServiceId++);
        return new Promise(function (resolve, reject) {
          pending.set(id, { resolve: resolve, reject: reject });
          if (!send({ type: "service", id: id, name: name, request: request })) {
            pending.delete(id);
            reject(new Error("not sent"));
          }
        });
      },
      ui: uiMemory(tab)
    };
    return ctx;
  }

  /** True when node is shown inside panel (no hidden element between them). */
  function shown(node, panel) {
    let at = node;
    while (at && at !== panel) {
      if (at.hidden) { return false; }
      at = at.parentNode;
    }
    return true;
  }

  /** The classes whose rows draw every non-primary .btn as text (buttons.css), so such a button is not blue. */
  const ROW_CLASSES = ["kit-row", "kit-group-head", "ov-row"];

  /**
   * True when a button is drawn blue (style guide 5.2): the .btn look that is neither secondary nor a link, and not
   * a non-primary button inside a list row, which buttons.css draws as text. Kept in step with
   * extension/test/unit/fakeDom.ts blueButtons, which the screen tests count with.
   */
  function drawnBlue(b, panel) {
    const c = b.classList;
    // Gray, text and toolbar looks are never blue.
    if (!c.contains("btn") || c.contains("btn-secondary") || c.contains("btn-link") || c.contains("btn-text-action")) { return false; }
    // The tab's marked primary stays blue even inside a row.
    if (c.contains("btn-primary")) { return true; }
    for (let at = b.parentNode; at && at !== panel; at = at.parentNode) {
      // A row draws its non-primary buttons as text.
      if (at.classList && ROW_CLASSES.some(function (name) { return at.classList.contains(name); })) { return false; }
    }
    return true;
  }

  /**
   * Style guide 5.2: one blue button per tab. Fix (UX redesign 5.2): only the marked primary was counted, so a
   * blue "action" fix beside it passed; every button drawn blue is counted now. Two is a defect worth a warning.
   */
  function checkPrimary(tab) {
    const panel = frame && frame.panel(tab);
    if (!panel) { return; }
    const visible = Array.prototype.slice.call(panel.querySelectorAll("button"))
      .filter(function (b) { return drawnBlue(b, panel) && shown(b, panel); });
    if (visible.length > 1) {
      // The labels name the offenders, so the warning says which button to make gray.
      warn("tab " + tab + " shows " + visible.length + " blue buttons; the rule is one ("
        + visible.map(function (b) { return (b.textContent || "").trim(); }).join(" | ") + ")");
    }
  }

  // Per tab, the identities of the section whose Remove protection was clicked, innermost first. Identities, not a
  // position: the recheck can reorder, add or drop sections before the outcome is drawn.
  const unprotectAt = {};

  /** The fold ids and anchors around the clicked node; its sections are opened so the outcome is not hidden. */
  function sectionKeys(node, panel) {
    const keys = [];
    for (let at = node; at && at !== panel; at = at.parentNode) {
      ["data-fold", "data-anchor"].forEach(function (attr) {
        const value = at.getAttribute && at.getAttribute(attr);
        if (value) { keys.push({ attr: attr, value: value }); }
      });
      // Remembered as open, as a click would: a section that opens only while read-only would close over the line.
      if (at.saropaSection) { at.saropaSection.open(); }
    }
    return keys;
  }

  /** The element under node that carries the identity, or null. */
  function findSection(node, key) {
    const kids = node.children || [];
    for (let i = 0; i < kids.length; i += 1) {
      if (kids[i].getAttribute && kids[i].getAttribute(key.attr) === key.value) { return kids[i]; }
      const deeper = findSection(kids[i], key);
      if (deeper) { return deeper; }
    }
    return null;
  }

  /** Draw each Remove protection outcome, with its own Undo, in the clicked section (UI errors rule). */
  function drawUnprotect(tab, views, ctx, panel) {
    Array.prototype.slice.call(panel.querySelectorAll(".kit-unprotect")).forEach(function (n) { n.remove(); });
    if (!views) { return; }
    const el = kit.el;
    // The innermost section still drawn; with none left the tab itself takes the lines, never another section.
    let card = null;
    (unprotectAt[tab] || []).some(function (key) { card = findSection(panel, key); return Boolean(card); });
    card = card || panel;
    // One line per removal: a later removal must not take away an earlier one's Undo.
    views.forEach(function (view) {
      card.appendChild(el("div", { class: "kit-undo kit-unprotect", role: "status" }, [
        el("p", { class: "kit-undo-text" }, [el("span", { text: view.text })]),
        view.undo ? el("div", { class: "kit-actions" }, [kit.button({ label: view.undo, kind: "secondary",
          onClick: function () { ctx.op("undoUnprotect", { id: view.id }); } })]) : null]));
    });
  }

  /** Hand a tab its latest state; the busy look of its buttons ends because the answer arrived. */
  function deliver(tab) {
    const impl = impls[tab];
    const ctx = mounted[tab];
    if (!impl || !ctx || states[tab] === undefined) { return; }
    const panel = frame.panel(tab);
    const before = root.document.activeElement;
    const held = Boolean(before && before !== panel && panel.contains && panel.contains(before));
    try {
      // The tool's reason behind the read-only sentence, set before the tab draws it.
      kit.setReadOnlyWhy(states[tab] && states[tab].readOnlyWhy, function (event) {
        // Note which section of the tab was clicked: the sentence goes away, its outcome must appear there.
        unprotectAt[tab] = sectionKeys(event.target, panel);
        ctx.op("unprotectFolder");
      });
      impl.update(states[tab], ctx);
      drawUnprotect(tab, states[tab] && states[tab].unprotect, ctx, panel);
      // Fix (review): a failure line drawn straight into the panel by an earlier failed update (tabFailed) stayed on
      // screen for good, even after the tab drew correctly again. A good update takes it off; failures inside cards
      // are the cards' own and are replaced with their card.
      Array.prototype.slice.call(panel.children).filter(function (c) {
        return c.classList && c.classList.contains("kit-inline-error");
      }).forEach(function (c) { c.remove(); });
    } catch (err) {
      // One broken tab must not take the frame down; the console names it for the tab's builder.
      tabFailed(tab, "update", err, panel);
    }
    kit.clearBusy(panel);
    // A switch or list that showed its new value before the answer is put back to what this state says (a refusal sends no change).
    kit.settleOptimistic(panel);
    // One marker per status (owner ruling): every tab's redraw is settled here, so no tab has to
    // remember to quiet a badge or border its outer card already shows.
    kit.settleMarkers(panel);
    // Every path the redraw wrote becomes a link (style guide 7.15).
    kit.linkPaths(panel, openPath);
    // A redraw can remove the control that had the keyboard (a confirm bar after Cancel, a row after
    // its action); focus then falls to the page and Tab starts over. The tab's panel takes it instead.
    // Fix: only when the focus is really lost. A tab that gave the focus to the right control during its
    // redraw (Review: the button that asked a question that just closed) kept losing it to the panel here.
    const now = root.document.activeElement;
    const rescued = Boolean(now && now !== panel && panel.contains(now));
    if (held && !panel.contains(before) && !rescued && panel.focus) { panel.focus(); }
    // The redraw may have added, cleared, opened or closed a section with a warning.
    frame.syncWarnings();
    // A redraw replaces the card slots, so the run bar moves back into its card.
    frame.placeRun();
    checkPrimary(tab);
    // A "go to" that arrived before this tab was drawn opens its section now.
    openPendingSection(tab);
  }

  /** Mount a tab into its panel the first time it is shown (or when it registers after init). */
  function mount(tab) {
    if (mounted[tab] || !frame || !frame.panel(tab)) { return; }
    const impl = impls[tab] || (impls[tab] = kit.stubTab("list"));
    const ctx = context(tab);
    mounted[tab] = ctx;
    try {
      impl.mount(frame.panel(tab), ctx);
    } catch (err) {
      tabFailed(tab, "mount", err, frame.panel(tab));
    }
    watchMarkers(frame.panel(tab));
    deliver(tab);
  }

  /** True when a mutation can add, remove or restyle a marker: a class, "hidden", or an element. */
  function changesMarkers(record) {
    if (record.type !== "childList") { return true; }
    return [record.addedNodes, record.removedNodes].some(function (nodes) {
      return Array.prototype.some.call(nodes, function (node) { return node.nodeType === 1; });
    });
  }

  /**
   * Tabs also redraw on their own (a service reply, typing in an editor, a fold opening), not only in
   * deliver(). A MutationObserver settles markers after those too, once per animation frame. Where the
   * observer is missing (the unit tests' fake DOM) deliver() and onFrame() still settle every redraw.
   */
  function watchMarkers(panel) {
    if (!panel || typeof root.MutationObserver !== "function") { return; }
    let queued = false;
    const observer = new root.MutationObserver(function (records) {
      // Many changes in one redraw need one pass. Rewritten text (rolling numbers, times) cannot move a
      // marker, so it does not walk the whole panel on every animation frame.
      if (queued || !records.some(changesMarkers)) { return; }
      queued = true;
      kit.nextFrame(kit.guard("settle markers after a redraw", function () {
        queued = false;
        kit.settleMarkers(panel);
        // A tab's own redraw (a service reply) can write a path too.
        kit.linkPaths(panel, openPath);
        // A section opened or closed by hand, or a mark that came without a new state.
        if (frame) { frame.syncWarnings(); }
        // The classes this pass wrote are already settled; dropping their records avoids a second walk.
        observer.takeRecords();
      }, function () {
        // Fix: a throw before the reset left queued true, so no later redraw was ever settled again.
        queued = false;
      }));
    });
    observer.observe(panel, { childList: true, subtree: true, attributes: true, attributeFilter: ["class", "hidden", "open"] });
  }

  /** Destroy every mounted tab and the frame (a new init rebuilds both). */
  function teardown() {
    kit.closeMenus();
    Object.keys(mounted).forEach(function (tab) {
      const impl = impls[tab];
      try {
        if (impl && impl.destroy) { impl.destroy(); }
      } catch (err) {
        // The panel is going away, so there is no card to draw in; the report reaches the extension log.
        tabFailed(tab, "destroy", err, null);
      }
      delete mounted[tab];
    });
    if (frame) {
      frame.destroy();
      frame = null;
    }
  }

  /** init: build the frame for this section and mount the active tab. */
  function onInit(msg) {
    if (SECTION_IDS.indexOf(msg.section) < 0) {
      warn("init for unknown section " + JSON.stringify(msg.section));
      return;
    }
    teardown();
    // The extension sends the merged string fragments (strings/<area>.en.json) with init.
    if (msg.strings && typeof msg.strings === "object") {
      i18n.setStrings(msg.strings);
    }
    info = { section: msg.section, dev: Boolean(msg.dev), features: msg.features || {} };
    // Sections stay open or closed as the user left them; each new choice goes to the extension to keep.
    kit.setFolds(msg.folds, function (id, open) { send({ type: "fold", id: id, open: open }); });
    // The user's language-to-country choices apply to every flag drawn from now on.
    kit.setFlags(info.features.flags);
    Object.keys(states).forEach(function (k) { delete states[k]; delete versions[k]; });
    Object.keys(sections).forEach(function (k) { delete sections[k]; });
    const tabs = (msg.tabs || []).filter(function (tab) { return TAB_IDS.indexOf(tab.id) >= 0; });
    const container = root.document.getElementById("screen");
    frame = root.SaropaFrame.create(container, {
      section: msg.section,
      tabs: tabs,
      active: msg.active,
      frame: msg.frame,
      onActivate: function (tab, byUser) {
        mount(tab);
        if (byUser) { send({ type: "switchTab", tab: tab }); }
      },
      onRefresh: function () { send({ type: "refresh" }); },
      onStopCheck: function () { send({ type: "stopCheck" }); },
      onStop: function (runId) { send({ type: "stop", runId: runId }); },
      // A translation run's Pause and a paused run's Resume (the run service checks the run is one). `at`
      // "language" is Pause After This Language; the plain Pause sends no `at`.
      onPause: function (runId, at) { send(at === "language" ? { type: "pause", runId: runId, at: at } : { type: "pause", runId: runId }); },
      // Keep Going: take back the run's pending Pause After This Language.
      onKeepGoing: function (runId) { send({ type: "keepGoing", runId: runId }); },
      onResume: function (runId) { send({ type: "resume", runId: runId }); },
      onOpenLog: function (runId) { send(withCard({ type: "openLog", runId: runId })); },
      // A failed run's fix button: a file token, a Saropa tab or an allowed command (extension causes.ts).
      onFix: function (fix) {
        // The file button names its card too, so a file that is gone is reported where it was clicked.
        if (fix.ref) { send(withCard({ type: "openRef", ref: fix.ref })); return; }
        if (fix.tab) { send({ type: "command", command: "saropaTranslate.openScreen", args: fix.tab }); return; }
        send({ type: "command", command: fix.command });
      },
      // A failed run's in-place fix (Start Ollama): its one-click token goes back as a confirm of the run's own
      // tab, which the extension redeems once (screenPanel: one-click tokens).
      onFixToken: function (tab, token) {
        send({ type: "confirm", tab: tab, confirmId: token });
      }
    });
    kit.setLinks(msg.links);
    // create() shows the first tab before `frame` is assigned, so that tab is mounted here.
    mount(frame.active());
    // The header and run bar can name the project folder or a log.
    kit.linkPaths(container, openPath);
  }

  /** frame: header, counts and run bar; tabs that asked for it hear about it too. */
  function onFrame(msg) {
    if (!frame) { return; }
    kit.setLinks(msg.links);
    frame.setFrame(msg.frame);
    Object.keys(mounted).forEach(function (tab) {
      const impl = impls[tab];
      if (impl && typeof impl.frame === "function") {
        try {
          impl.frame(msg.frame, mounted[tab]);
        } catch (err) {
          tabFailed(tab, "frame update", err, frame.panel(tab));
        }
        // A tab that redraws on a frame message (a run started) is held to the one-marker rule too. In a
        // browser the panel's observer does it, only when something changed; walking every mounted panel
        // on each progress message would repeat that work.
        if (typeof root.MutationObserver !== "function") { kit.settleMarkers(frame.panel(tab)); }
      }
    });
    frame.syncWarnings();
    kit.linkPaths(root.document.getElementById("screen"), openPath);
  }

  /** tab: a tab's whole view model; an older version than the one shown is ignored. */
  function onTab(msg) {
    if (TAB_IDS.indexOf(msg.tab) < 0) { return; }
    const version = typeof msg.version === "number" ? msg.version : null;
    if (version !== null && versions[msg.tab] !== undefined && version < versions[msg.tab]) {
      return;
    }
    if (version !== null) { versions[msg.tab] = version; }
    states[msg.tab] = msg.state;
    // Before the tab draws, so its paths are known when the redraw is linked.
    kit.setLinks(msg.links);
    deliver(msg.tab);
  }

  /**
   * Open the section a "go to" asked for, once, on the tab being shown. Some sections appear only when their data
   * has been read, so the request waits for them; the person's next click or key drops it, so a section never opens
   * on its own after they have moved on.
   */
  function openPendingSection(tab) {
    const name = sections[tab];
    if (name === undefined || !frame || frame.active() !== tab || !mounted[tab] || !states[tab]) { return; }
    // A tab may take a name that is no fold of its own (PC Settings: one setting's row).
    const own = impls[tab] && typeof impls[tab].openSection === "function" && impls[tab].openSection(name);
    if (own || kit.openSection(frame.panel(tab), tab, name)) { delete sections[tab]; }
  }

  /** section: remember the request, then act on it if the tab is already drawn. */
  function onSection(msg) {
    sections[msg.tab] = String(msg.section);
    openPendingSection(msg.tab);
  }

  /** serviceReply: settle the waiting service() promise. */
  function onServiceReply(msg) {
    const waiter = pending.get(msg.id);
    if (!waiter) { return; }
    pending.delete(msg.id);
    if (msg.ok) {
      waiter.resolve(msg.result);
    } else {
      const err = new Error(msg.error && msg.error.message ? String(msg.error.message) : "failed");
      err.detail = msg.error;
      waiter.reject(err);
    }
  }

  /** Route one message from the extension. Anything not shaped like contract C-B is ignored. */
  function onMessage(event) {
    const msg = event && event.data;
    if (!msg || typeof msg !== "object") { return; }
    // A malformed message from the extension (a missing field a handler reads) must not stop later messages: the
    // failure is reported with the message type and drawn on the screen so the person is not left on stale content.
    try {
      if (msg.type === "init") { onInit(msg); }
      else if (msg.type === "frame") { onFrame(msg); }
      else if (msg.type === "tab") { onTab(msg); }
      else if (msg.type === "section") { onSection(msg); }
      else if (msg.type === "serviceReply") { onServiceReply(msg); }
      else if (msg.type === "activate" && frame) { frame.activate(msg.tab, false); }
    } catch (err) {
      const report = kit.reportError("handle extension message " + String(msg.type), err);
      const container = root.document.getElementById("screen");
      if (container) { kit.showError(container, report, { into: container }); }
    }
  }

  /**
   * Register a tab's implementation (each js/screens/tabs/<tab>.js calls this once). A tab that
   * registers after init and is already showing is mounted at once.
   */
  function register(tab, impl) {
    if (TAB_IDS.indexOf(tab) < 0 || !impl || typeof impl.mount !== "function" || typeof impl.update !== "function") {
      warn("refused registration for " + JSON.stringify(tab));
      return;
    }
    impls[tab] = impl;
    if (frame && frame.active() === tab && !mounted[tab]) {
      mount(tab);
    }
  }

  /**
   * Mark <html> "codicons-ready" once VS Code's icon font is loaded, so css/screens.css stops drawing
   * its stand-in shapes. Without the font (it is not bundled yet) the stand-ins stay.
   */
  function watchIconFont() {
    const fonts = root.document.fonts;
    if (!fonts || typeof fonts.load !== "function") { return; }
    fonts.load("16px codicon").then(function (faces) {
      if (faces && faces.length) {
        root.document.documentElement.classList.add("codicons-ready");
      }
    }, function (err) {
      // No font: the stand-in shapes stay. Reported so a missing icon font is known, not guessed at.
      kit.reportError("load the icon font", err);
    });
  }

  /**
   * Send one script error of this page to the extension log (owner: failures must leave something to inspect; a
   * broken screen used to fail with nothing outside the webview developer tools). Capped per page load and cut to
   * MAX_ERROR_TEXT; a failure to send is ignored, since reporting must never throw a second error.
   */
  function reportError(message, source, line, context, stack) {
    // Past the cap the rest of this page load is not sent; the extension logs that it stopped.
    if (clientErrors >= MAX_CLIENT_ERRORS) { return; }
    clientErrors += 1;
    try {
      send({ type: "clientError", message: String(message || "unknown error").slice(0, MAX_ERROR_TEXT),
        source: String(source || "").slice(0, MAX_ERROR_TEXT), line: typeof line === "number" ? line : null,
        context: String(context || "").slice(0, MAX_ERROR_TEXT), stack: String(stack || "").slice(0, MAX_STACK_TEXT) });
    } catch (err) {
      // Nothing more can be done here; the console still shows the original error.
    }
  }

  // Every caught failure of a tab script (kit.reportError) goes to the extension through the same message, so a
  // handler that catches its own error still leaves an entry in the log, the Output channel and a notification.
  if (kit && typeof kit.setErrorSink === "function") {
    kit.setErrorSink(function (report) {
      reportError(report.message, "", null, report.context, report.stack);
    });
  }

  /** Listen for uncaught script errors and unhandled promise rejections of this page, and report each. */
  function watchErrors() {
    root.addEventListener("error", function (event) {
      // An ErrorEvent names its message, file and line; a failed resource load has none of them and is skipped.
      if (!event || (!event.message && !event.error)) { return; }
      reportError(event.message || (event.error && event.error.message), event.filename, event.lineno, "window error",
        event.error && event.error.stack);
    });
    root.addEventListener("unhandledrejection", function (event) {
      const reason = event && event.reason;
      // A rejection may carry an Error or any value; its message or its text is what the log needs.
      reportError("unhandled rejection: " + (reason && reason.message ? reason.message : String(reason)), "", null,
        "unhandled rejection", reason && reason.stack);
    });
  }

  /** Start: listen, then say ready once every tab script has registered. */
  function boot() {
    // Until init arrives the page shows skeleton rows, never a blank page (style guide 1.2, item 4).
    const container = root.document.getElementById("screen");
    if (container && !frame) {
      container.replaceChildren(kit.el("div", { class: "screen-booting" }, kit.skeleton("cards")));
    }
    root.addEventListener("message", onMessage);
    watchIconFont();
    send({ type: "ready" });
  }

  root.SaropaScreen = { register: register, send: send, TAB_IDS: TAB_IDS.slice(), SECTION_IDS: SECTION_IDS.slice() };

  // Listening starts now, not at boot: an error in a tab script that loads after this one is reported too.
  if (typeof root.addEventListener === "function") { watchErrors(); }

  // The tab scripts load after this one; ready waits until all of them have run.
  if (root.document.readyState === "loading") {
    root.document.addEventListener("DOMContentLoaded", kit.guard("start the screen", boot, function (report) {
      // A failed start leaves the skeleton on screen forever; the screen says what failed instead.
      const container = root.document.getElementById("screen");
      if (container) { kit.showError(container, report, { into: container }); }
    }));
  } else {
    root.setTimeout(kit.guard("start the screen", boot, function (report) {
      // A failed start leaves the skeleton on screen forever; the screen says what failed instead.
      const container = root.document.getElementById("screen");
      if (container) { kit.showError(container, report, { into: container }); }
    }), 0);
  }
})(typeof window !== "undefined" ? window : globalThis);
