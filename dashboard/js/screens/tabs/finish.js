/*
 * Translate > Finish tab (UI plan 9.1, work item 14): the translation files Git reports changed, VS Code's own
 * diff per file, one commit by explicit path, Undo Commit until pushed, Push as its own click, the project's
 * two Git choices shown read-only (they are set on Setup > Languages, in its Git card), and Check Before Every
 * Commit (moved here from Check > Reports). The view model is built by extension/src/screens/tabs/finish.ts
 * (FinishView; the commit check's part by commitCheck.ts).
 *
 * Each part has its own slot and is redrawn only when its own data changes, so the commit message being typed
 * and the focused button survive a redraw. Every warning carries its fix in the same card (style guide 7.11).
 */
(function (root) {
  "use strict";

  const kit = root.SaropaKit;
  const el = kit.el;
  const t = root.SaropaI18n.t;
  const tp = kit.tp;
  // Where Git is downloaded; a webview opens web pages only from links.
  const GIT_URL = "https://git-scm.com/downloads";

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

  /** A card with its title; the slots inside it are drawn separately. */
  function card(title, children) {
    return el("section", { class: "finish-card", "aria-label": title }, [el("h3", { class: "finish-title", text: title }), children]);
  }

  /** One status line: a plain icon and word, the sentence, and the button that clears it (style guide 7.11). */
  function noteLine(level, text, action) {
    return el("p", { class: "finish-note", role: "status" }, [
      level ? kit.status({ level: level, compact: true }).node : null,
      el("span", { text: text }),
      action || null
    ]);
  }

  /** Opens VS Code's own Source Control view (allowed screen command), for anything beyond this tab. */
  function scmButton(ctx, kind) {
    return kit.button({ label: t("finish.scm"), icon: "source-control", kind: kind || "secondary", busyOnClick: false,
      onClick: function () { ctx.command("workbench.view.scm"); } });
  }

  /** The ticked paths of both lists, as the commit will name them. */
  function tickedPaths(state) {
    return state.files.concat(state.history).filter(function (f) { return f.ticked; }).map(function (f) { return f.path; });
  }

  /** One muted sentence of "what to do", under the line it belongs to. */
  function fixWords(text) {
    return el("p", { class: "kit-muted", text: text });
  }

  /** One file row: its tick, path, language, change and Show Changes. */
  function fileRow(f, state, ctx) {
    const busy = Boolean(state.busy);
    const box = el("input", { type: "checkbox", "aria-label": t("finish.files.tick_name", { file: f.path }) });
    box.checked = f.ticked;
    box.disabled = busy;
    kit.listen(box, "change", "finish fileRow: box change", function () { ctx.op("tick", { path: f.path, on: box.checked }); });
    // kit-row: Show Changes is drawn as a text action, since list rows carry no boxed buttons (style guide 5.2).
    return el("li", { class: "kit-row finish-row" }, [
      el("label", { class: "finish-file" }, [box, el("span", { class: "finish-path", text: f.path })]),
      f.language ? el("span", { text: f.language }) : null,
      el("span", { class: "kit-muted", text: t("finish.change." + f.change) }),
      // A removed file has no new text to compare, but its committed text still opens.
      kit.button({ label: t("finish.files.show"), icon: "diff", kind: "secondary", busyOnClick: false,
        ariaLabel: t("finish.files.show_name", { file: f.path }), onClick: function () { ctx.op("diff", { path: f.path }); } })
    ]);
  }

  /** The words of a result line from its code (git's own message goes in {message}). */
  function noteWords(n) {
    if (n.code === "undo_refused") { return t("finish.note.undo_refused." + (n.why || "moved")); }
    if (n.code === "pushed") { return t("finish.note.pushed", { target: n.text || "" }); }
    return t("finish.note." + n.code, { message: n.text || "" });
  }

  /** The level of a result line: a success is green, a refusal yellow (each with its fix beside it). */
  function noteLevel(code) {
    return ["committed", "undone", "pushed"].indexOf(code) >= 0 ? "ok" : "attention";
  }

  /**
   * The message box: prefilled with the tool's message for the ticked files, kept as typed while the person
   * edits it. A new prefill (other files ticked) replaces it only while the person has not typed.
   */
  let typed = null;
  let message = null;
  function messageBox(state) {
    const area = el("textarea", { class: "finish-message", rows: "2", spellcheck: "true" });
    area.value = typed !== null ? typed : state.message;
    area.disabled = Boolean(state.busy);
    message = area;
    kit.listen(area, "input", "finish messageBox: area input", function () { typed = area.value; });
    return el("label", { class: "finish-message-label" }, [el("span", { text: t("finish.message.label") }), area]);
  }

  /** The automatic commit's line, in the files card it is about: waiting for review, or refused. */
  function autoLine(state, ctx) {
    const a = state.auto;
    if (!a) { return null; }
    if (a.failed && a.failedStep) {
      // The step before the commit failed: its log and Run Now are on its card in Setup > Languages.
      return [noteLine("attention", t("finish.auto.step_failed", { message: a.failed }), languagesButton(ctx, "finish.auto.open_steps")),
        el("p", { class: "kit-muted", text: t("finish.auto.step_failed_fix") })];
    }
    if (a.failed) {
      // The fix is the Commit button of this card (or whatever Git says to do first).
      return [noteLine("attention", t("finish.auto.failed", { message: a.failed })),
        el("p", { class: "kit-muted", text: t("finish.auto.failed_fix") })];
    }
    if (a.waiting) {
      // Not a warning: the commit is waiting for the person's review, and Open Review is the way there.
      // Narrowed: Review's newer-check list shows only some texts, so the line names the fix there (Show
      // Everything) instead of a count that may be short.
      const text = a.waiting.narrowed ? t("finish.auto.narrowed")
        : tp("finish.auto.waiting", a.waiting.count, { languages: a.waiting.languages.join(", ") });
      return noteLine(null, text,
        // Fix (UX redesign 5.2): gray, not the blue "action" kind; the tab keeps one blue button.
        kit.button({ label: t("finish.auto.open_review"), kind: "secondary", busyOnClick: false,
          onClick: function () { ctx.send({ type: "switchTab", tab: "review" }); } }));
    }
    return null;
  }

  /** Opens Activity, the one place a running translation shows its progress (Activity plan surface 9). */
  function translateButton(ctx) {
    return kit.button({ label: t("finish.writing.open"), icon: "arrow-right", kind: "secondary", busyOnClick: false,
      onClick: function () { ctx.send({ type: "switchTab", tab: "activity" }); } });
  }

  /** Opens Setup > Languages; the label says what is done there, since two cards send people for different things. */
  function languagesButton(ctx, labelKey) {
    return kit.button({ label: t(labelKey), kind: "secondary", busyOnClick: false,
      onClick: function () { ctx.op("openLanguages"); } });
  }

  /** Open Settings File, or Open Settings Copy when that copy is the damaged one: opens the file the line names. */
  function settingsFileButton(s, ctx) {
    return kit.button({ copyPath: true, label: t(s.copyDamaged ? "finish.settings.open_copy" : "finish.settings.open_file"), icon: "go-to-file",
      kind: "secondary", busyOnClick: false,
      onClick: function () { ctx.openRef(s.ref); } });
  }

  /**
   * Where to repair a damaged settings file. Fix: "Repair the settings file" named no file, and Change in
   * Languages opens a page that cannot repair one.
   */
  function repairLine(s) {
    // The tool says when its own copy is the damaged file; with no project file nothing else can be.
    if (s.copyDamaged || !s.name) { return t("finish.patterns.unreadable_copy"); }
    return t("finish.patterns.unreadable_fix", { file: s.name });
  }

  /**
   * What is wrong with a damaged settings file: the first problem (the others counted), at its line when the
   * reader gave one. Fix: without a line the card went on to explain that no line was marked, which described a
   * thing that was not there; now only the problem is shown, and nothing when the reader gave none.
   */
  function problemLine(e) {
    const list = e.problems || [];
    const message = list.length > 1 ? tp("finish.patterns.more", list.length - 1, { message: list[0] }) : list[0] || "";
    if (e.at) { return t("finish.patterns.at_line", { line: e.at.line, column: e.at.column, message: message }); }
    return message || null;
  }

  /** Where to name the translation files when none is known: the file in force, which a tool-held copy overrides. */
  function noneLine(s) {
    if (s.inHub) { return t("finish.patterns.none_copy"); }
    return t("finish.patterns.none_detail", { file: s.name || ".saropa/translate/config.yaml" });
  }

  /**
   * The files card's first lines. Fix: with no known file pattern, or while a run was still writing, an empty
   * list said "Every translation file matches the last commit", which the tab could not know.
   */
  function filesHead(state, ctx) {
    const n = state.files.length;
    const p = state.patterns;
    const s = state.settingsFile || { name: null, inHub: false, copyDamaged: false, ref: null };
    if (p === "failed" || p === "unreadable") {
      const e = state.patternsError || {};
      return [kit.failure({ line: e.line || t("finish.patterns.failed"),
        reason: p === "unreadable" ? problemLine(e) : null,
        fix: p === "unreadable" ? repairLine(s) : t("finish.patterns.failed_fix"),
        retry: { label: t("finish.retry"), onClick: function () { ctx.op("recheck"); } },
        onOpenLog: e.logRef ? function () { ctx.openRef(e.logRef); } : null }),
      p === "unreadable" && s.ref ? el("div", { class: "kit-actions" }, settingsFileButton(s, ctx)) : null];
    }
    // The settings check runs by itself; this is a wait, not a result.
    if (p === "reading") {
      return kit.headline({ tone: "info", title: t("finish.patterns.reading") });
    }
    if (p === "none") {
      // Fix: the line named the settings file as plain text. When that file is the one in force it opens from here.
      return [kit.headline({ tone: "info", title: t("finish.patterns.none"), detail: noneLine(s) }),
        el("div", { class: "kit-actions" }, [languagesButton(ctx, "finish.patterns.open_languages"),
          s.ref && !s.inHub ? settingsFileButton(s, ctx) : null])];
    }
    if (n) {
      return [kit.headline({ tone: "info", title: tp("finish.files.headline", n),
        detail: state.branch ? t("finish.files.detail", { branch: state.branch }) : t("finish.files.detail_detached") }),
      state.writing ? noteLine(null, t("finish.writing.changed"), translateButton(ctx)) : null,
      state.rereading ? noteLine(null, t("finish.writing.rereading")) : null];
    }
    if (state.writing) {
      return [kit.headline({ tone: "info", title: t("finish.writing.none"), detail: t("finish.writing.none_detail") }),
        el("div", { class: "kit-actions" }, translateButton(ctx))];
    }
    // Fix: after a failed read the older, empty list still said every file matched, under the failure line,
    // which with Try Again is all this card can say.
    if (state.lastGood) {
      return null;
    }
    // Writing just ended: the next Git read, already asked for, answers; nothing to click.
    if (state.rereading) {
      return kit.headline({ tone: "info", title: t("finish.writing.rereading") });
    }
    return kit.headline({ tone: "ok", title: t("finish.files.none"), detail: t("finish.files.none_detail") });
  }

  /** The files card: headline, both lists, the message, Commit and the result line. */
  function filesCard(state, ctx) {
    const ticked = tickedPaths(state);
    const n = state.files.length;
    const head = filesHead(state, ctx);
    const history = state.history.length ? kit.fold({ id: "finish.history", title: t("finish.history.title"), count: state.history.length,
      class: "finish-history", children: [el("p", { class: "kit-muted", text: t("finish.history.body") }),
        el("ul", { class: "finish-list" }, state.history.map(function (f) { return fileRow(f, state, ctx); }))] }).node : null;
    // Commit is the tab's one primary while files wait; with no branch checked out there is nowhere to commit.
    const canCommit = ticked.length > 0 && Boolean(state.branch) && !state.busy;
    const commit = n || ticked.length ? kit.button({
      label: state.busy === "commit" ? t("finish.commit.busy") : tp("finish.commit.button", ticked.length),
      kind: "primary", icon: "git-commit", disabled: !canCommit, busyOnClick: true,
      onClick: function () {
        ctx.op("commit", { message: message ? message.value : state.message, paths: ticked });
        typed = null;
      } }) : null;
    const n2 = state.note;
    const own = n2 && ["committed", "commit_failed", "diff_failed", "stale"].indexOf(n2.code) >= 0;
    // Fix: with nothing to commit, a lone Open Source Control button sat under "No translation files to commit"
    // with nothing to say why. It is drawn only beside files that can be committed.
    const actions = n || ticked.length ? el("div", { class: "kit-actions" }, [commit, scmButton(ctx)]) : null;
    return [
      head,
      n ? el("ul", { class: "finish-list", dataset: { anchor: "finish-files" } }, state.files.map(function (f) { return fileRow(f, state, ctx); })) : null,
      history,
      autoLine(state, ctx),
      n || ticked.length ? [messageBox(state), el("p", { class: "kit-muted", text: t("finish.commit.where") })] : null,
      n && !ticked.length ? el("p", { class: "kit-muted", text: t("finish.commit.none_ticked") }) : null,
      actions,
      own ? noteLine(noteLevel(n2.code), noteWords(n2)) : null,
      own && n2.code === "commit_failed" ? el("p", { class: "kit-muted", text: t("finish.note.commit_failed_fix") }) : null
    ];
  }

  /** The last commit and Push: Undo Commit until pushed, Push to {remote}/{branch}, a failed push with Push Again. */
  function lastCard(state, ctx) {
    const l = state.last;
    const p = state.push;
    const n = state.note;
    const own = n && ["undone", "undo_refused", "undo_failed", "pushed", "push_failed"].indexOf(n.code) >= 0;
    // Fix: after Undo Commit (or a push of commits made elsewhere) there is no last commit and nothing to push,
    // so the card vanished and took the click's result with it. The result alone keeps the card.
    if (!l && !p && !own) { return null; }
    const busy = Boolean(state.busy);
    // Push is the forward step once nothing is left to commit; otherwise Commit keeps the one primary.
    // Fix (W10, UX redesign 3.4): only waiting translation files counted, so with history files ticked (Commit drawn,
    // blue) Push was blue too. Push is blue only when the files card draws no Commit button, i.e. nothing waits.
    const commitShown = state.files.length > 0 || tickedPaths(state).length > 0;
    // Fix (UX redesign 5.2 and 7.4): beside Commit, Push was the blue "action" kind, a second blue button; it is gray.
    const pushKind = commitShown ? "secondary" : "primary";
    const pushButton = function (label) {
      return kit.button({ label: state.busy === "push" ? t("finish.push.busy") : label, kind: pushKind, icon: "cloud-upload",
        disabled: busy, busyOnClick: true, onClick: function () { ctx.op("push"); } });
    };
    // An undo that cannot go on here gets the Source Control button on its own line.
    const needsScm = own && (n.code === "undo_refused" || n.code === "undo_failed");
    // Fix: a commit pushed later from Source Control still showed the old push failure, with nothing to clear it.
    const pushFailed = l && !l.pushed && l.pushError !== null && !(own && n.code === "push_failed");
    // "1 commit is not on the remote yet" already says the last commit was not pushed, and "Pushed to origin/main"
    // already says it was: each is said once.
    const redundant = l && (l.pushed ? own && n.code === "pushed" : Boolean(p && p.ahead));
    const where = l && !redundant ? t(l.pushed ? "finish.last.pushed" : "finish.last.not_pushed") : null;
    // Without a commit of this tool the card is only about pushing, so it is not titled "Last commit".
    return card(t(!l && p ? "finish.push.title" : "finish.last.title"), [
      l ? [
        el("p", { text: l.message }),
        el("p", { class: "kit-muted" }, [tp("finish.last.detail", l.files, { sha: l.sha }), " ", kit.relTime(l.at)]),
        l.auto ? el("p", { class: "kit-muted", text: t("finish.last.auto") }) : null,
        where ? el("p", { class: "kit-muted", text: where }) : null,
        l.canUndo ? el("p", { class: "kit-muted", text: t("finish.undo.about") }) : null
      ] : null,
      // A push the automatic commit tried and git refused: its words, and the button that tries again.
      // With no target (a detached head) the way on is Source Control; with no remote the line below carries it.
      pushFailed ? noteLine("attention", t("finish.push.failed", { message: l.pushError }),
        p && p.target ? pushButton(t("finish.push.again")) : p ? null : scmButton(ctx)) : null,
      p && p.ahead ? el("p", { class: "kit-muted", text: tp("finish.push.waiting", p.ahead) }) : null,
      // No remote: neutral, with the place that can add one.
      p && !p.target ? noteLine(null, t("finish.push.no_remote"), scmButton(ctx)) : null,
      el("div", { class: "kit-actions" }, [
        p && p.target && !pushFailed ? pushButton(t("finish.push.button", { target: p.target })) : null,
        l && l.canUndo ? kit.button({ label: state.busy === "undo" ? t("finish.undo.busy") : t("finish.undo"), icon: "discard",
          kind: "secondary", disabled: busy, busyOnClick: true, onClick: function () { ctx.op("undo"); } }) : null
      ]),
      own ? noteLine(noteLevel(n.code), noteWords(n),
        // Fix: a refused push with no target to push to (detached head, no remote) had no button. Push Again needs a
        // target; without one the way on is Source Control, as for the other refusals Git alone can clear.
        n.code === "push_failed" ? (p && p.target ? pushButton(t("finish.push.again")) : scmButton(ctx)) : needsScm ? scmButton(ctx) : null) : null,
      // A failed undo says what to do next, as a refused commit does.
      own && n.code === "undo_failed" ? el("p", { class: "kit-muted", text: t("finish.note.undo_failed_fix") }) : null
    ]);
  }

  /**
   * The project's two Git choices, read-only: they are set on Setup > Languages (UI plan 4.3a, the Git card), so
   * this tab only says what they are and offers the way there. Neutral info, never a warning.
   */
  function settingsCard(state, ctx) {
    const s = state.settings;
    const onOff = function (on) { return t(on ? "finish.settings.on" : "finish.settings.off"); };
    return card(t("finish.settings.title"), [
      el("p", { class: "finish-setting" }, [el("span", { text: t("finish.settings.commit") }), el("span", { class: "kit-muted", text: onOff(s.commitAfterReview) })]),
      el("p", { class: "finish-setting" }, [el("span", { text: t("finish.settings.push") }), el("span", { class: "kit-muted", text: onOff(s.pushAfterCommit) })]),
      el("div", { class: "kit-actions" }, languagesButton(ctx, "finish.settings.change"))
    ]);
  }

  /** Open Log for a result that wrote one; null without a log. */
  function logButton(ref, ctx) {
    return ref ? kit.button({ copyPath: true, label: t("kit.run.open_log"), icon: "go-to-file", kind: "secondary", busyOnClick: false,
      onClick: function () { ctx.openRef(ref); } }) : null;
  }

  /**
   * The commit check's last click (added, removed, refused, failed) with its fix: Check Again for a refusal,
   * Open Log for a failure that wrote one.
   */
  function guardNote(n, ctx) {
    if (!n) { return null; }
    if (n.code === "installed" || n.code === "removed") {
      return noteLine("ok", t(n.code === "installed" ? "finish.guard.installed" : "finish.guard.removed"));
    }
    if (n.code === "repaired") { return noteLine("ok", t("finish.guard.repaired")); }
    // Fix: with no words from the tool the line read "...could not be changed. Clear what it says", and nothing
    // had been said. The sentence now points at the log when there is one, else at trying again.
    const fix = n.code === "refused" ? t("finish.guard.refused_fix")
      : t(n.logRef ? "finish.guard.failed_log_fix" : "finish.guard.failed_fix");
    // A refusal is cleared at its cause and read again, so the button that reads again sits on the line.
    return noteLine("attention", (n.text || t("finish.guard.failed")) + " " + fix,
      [n.code === "refused" ? guardRecheck(ctx) : null, logButton(n.logRef, ctx)]);
  }

  /** Check Again for an unreadable commit check or a refusal that is not about approval. */
  function guardRecheck(ctx) {
    // Fix (UX redesign 5.2): gray, not the blue "action" kind; the tab keeps one blue button.
    return kit.button({ label: t("finish.guard.recheck"), kind: "secondary", busyOnClick: true, onClick: function () { ctx.op("recheckReports"); } });
  }

  /**
   * Turning a working check off, behind one closed "Details" section. Fix: a bare Remove button on a healthy card read
   * as advice to remove it. Removal stays reachable, with what it would allow said first. `count`: the checks that
   * are on (the section's pill, style guide 7.17).
   */
  function removalFold(id, count, children) {
    return kit.fold({ id: id, title: t("finish.checks.details"), count: count, countLabel: tp("finish.checks.count", count),
      children: children }).node;
  }

  /**
   * Check Before Every Commit (moved from Reports): off, on, or not readable, each with what clears it in this card
   * (style guide 7.11). Adding or removing asks in an inline bar that shows the lines written.
   */
  function guardCard(state, ctx) {
    const g = state.guard;
    if (g.state === "loading") { return card(t("finish.guard.title"), kit.skeleton("list", 1)); }
    const asking = Boolean(state.confirm) && g.pending !== null;
    const preview = g.preview;
    // A button that cannot work is left out, never shown disabled without a reason.
    const blocked = Boolean(g.refused.length) || !preview;
    const installed = g.state === "installed";
    // Healthy: on and not in need of repair. What only stops its removal is then no problem with the card.
    const healthy = installed && !g.stale;
    const button = g.state === "unknown" || asking || blocked ? null : kit.button({
      // Fix (UX redesign 5.2): gray, not the blue "action" kind; the tab keeps one blue button.
      label: t(installed ? "finish.guard.remove" : "finish.guard.install"), kind: "secondary", busyOnClick: false,
      onClick: function () { ctx.op(installed ? "guardRemove" : "guardInstall"); } });
    // Only adding is offered on the card itself; removing goes into the closed Details section below.
    const change = installed ? null : button;
    // The merge control (Check Before Every Merge) lives in this card; its refusals may need the same approval.
    const m = g.merge || null;
    // Only the approval refusal has a one-click fix here; any other refusal is cleared at its cause, then read again.
    const approve = g.refused.some(function (r) { return /\.not_approved$/.test(r.reason_key); })
      || Boolean(m && m.refused.some(function (r) { return /\.not_approved$/.test(r.reason_key); }));
    // One whole sentence per state. Fix: "Off." was followed by "A commit with wrong texts is stopped", which is
    // only true while the check is on.
    const status = t(g.state === "installed" ? "finish.guard.on" : g.state === "absent" ? "finish.guard.off" : "finish.guard.unknown_body");
    // Fix (duplicate warning): the "changes not allowed" refusal drew its own warning line right above the approval
    // line, which says the same with its Allow Changes fix. The approval line alone carries that fact now.
    const others = g.refused.filter(function (r) { return !(approve && /\.not_approved$/.test(r.reason_key)); });
    // Removing the commit check while the merge hook calls it is refused. That only concerns removal, so the sentence
    // sits in Details beside Remove Merge Check. Every other refusal is cleared at its cause and read again.
    const usesMerge = others.filter(function (r) { return /\.merge_uses_it$/.test(r.reason_key); });
    const rest = others.filter(function (r) { return !/\.merge_uses_it$/.test(r.reason_key); });
    const refusedNote = g.approvalNote;
    // An installed check that needs repair: its warning carries the fix. Without the approval the repair would be
    // refused, so then the Allow Changes line below is the first step and the button comes after it.
    const repair = g.stale && !approve ? kit.button({ label: t("finish.guard.repair"), kind: "secondary", busyOnClick: true,
      onClick: function () { ctx.op("guardRepair"); } }) : null;
    // Each refusal as a line, then the way to read again. Drawn on the card, or in Details when only removal is refused.
    // Fix (style guide 7.11): beside the approval line, other refusals showed with no way to clear them.
    const restBlock = rest.length ? [rest.map(function (r) { return noteLine("attention", r.reason); }),
      fixWords(t("finish.guard.refused_fix")), el("div", { class: "kit-actions" }, guardRecheck(ctx))] : null;
    const approvalBlock = approve ? [kit.approvalLine({ state: "needed", text: t("finish.guard.approve"), primary: false, switch: g.approvalSwitch || null,
      onSwitch: function (token) { ctx.confirm(token); }, onAllow: function () { ctx.op("approveProject"); } }),
    // A refused Allow Changes keeps its log one click away; the button above it is the way to try again.
    refusedNote ? noteLine("attention", refusedNote.text || t("finish.guard.approve_failed"), logButton(refusedNote.logRef, ctx)) : null] : null;
    // The approval stays on the card while something offered there needs it (adding either check, or a repair).
    const approvalForRemovalOnly = healthy && !(m && m.state === "absent");
    const merge = m ? mergeBlock(state, ctx, healthy) : null;
    // How many checks of this card are on: the Details pill, and no section at all when none is.
    const on = (installed ? 1 : 0) + (m && m.state === "installed" ? 1 : 0);
    const removing = [
      // What removal would allow is said first, also for a check that needs repair.
      installed ? el("p", { class: "kit-muted", text: t("finish.guard.without") }) : null,
      healthy ? [usesMerge.map(function (r) { return el("p", { class: "kit-muted", text: r.reason }); }), restBlock,
        approvalForRemovalOnly ? approvalBlock : null] : null,
      installed && button ? el("div", { class: "kit-actions" }, button) : null,
      merge ? merge.removal : null
    ];
    return card(t("finish.guard.title"), [
      // "On. Git stops..." would contradict a check that cannot work, so the warning stands in its place.
      // A working check says so with the healthy (ok) mark.
      g.stale ? noteLine("attention", g.stale.reason, repair) : healthy ? noteLine("ok", status) : el("p", { text: status }),
      // A commit stopped by wrong texts is cleared on Problems; this card only links there.
      el("div", { class: "kit-actions" }, kit.button({ label: t("problems.link.show"), kind: "link", icon: "arrow-right", busyOnClick: false,
        onClick: function () { ctx.command("saropaTranslate.openScreen", "problems"); } })),
      healthy ? null : restBlock,
      approvalForRemovalOnly ? null : approvalBlock,
      // With no preview and nothing refused there is nothing to add or remove now: said plainly, not as a warning.
      g.state !== "unknown" && !asking && !preview && !g.refused.length ? el("p", { class: "kit-muted", text: t("finish.guard.no_change") }) : null,
      asking && preview ? [
        el("p", { text: t(preview.action === "install" ? "finish.guard.adds" : "finish.guard.removes", { file: preview.file }) }),
        el("pre", { class: "finish-preview", tabindex: "0", text: preview.lines.join("\n") }),
        preview.chains_existing ? el("p", { class: "kit-muted", text: t("finish.guard.keeps") }) : null,
        ctx.confirmBar({ id: state.confirm.id, text: state.confirm.text, label: state.confirm.action })
      ] : null,
      change ? el("div", { class: "kit-actions" }, change) : null,
      g.state === "unknown" ? el("div", { class: "kit-actions" }, guardRecheck(ctx)) : null,
      merge ? merge.node : null,
      // The commit check's run bar (progress, failure) appears under its button.
      kit.runSlot("guard"),
      guardNote(g.note, ctx),
      // Last, so turning a check off never competes with the card's status.
      on ? removalFold("finish.guard.removal", on, removing) : null
    ]);
  }

  /** The merge check's last click (added, removed, refused, failed), worded like the commit check's. */
  function mergeNote(n, ctx) {
    if (!n) { return null; }
    if (n.code === "installed" || n.code === "removed") {
      return noteLine("ok", t(n.code === "installed" ? "finish.merge.installed" : "finish.merge.removed"));
    }
    const fix = n.code === "refused" ? t("finish.guard.refused_fix")
      : t(n.logRef ? "finish.guard.failed_log_fix" : "finish.guard.failed_fix");
    return noteLine("attention", (n.text || t("finish.merge.failed")) + " " + fix,
      [n.code === "refused" ? guardRecheck(ctx) : null, logButton(n.logRef, ctx)]);
  }

  /**
   * Check Before Every Merge, a control of the commit check's card: a clean merge runs no commit hook, so this puts the
   * same check in the repository's merge hook. Returns {node, removal}: what the card shows, and what goes into its
   * closed Details section (Remove Merge Check). `commitHealthy`: the commit check is on and needs no repair.
   */
  function mergeBlock(state, ctx, commitHealthy) {
    const g = state.guard;
    const m = g.merge;
    // Nothing to draw or remove until the first read answers.
    if (m.state === "loading") { return null; }
    const installed = m.state === "installed";
    const asking = Boolean(state.confirm) && m.pending !== null;
    const preview = m.preview;
    // Adding it before the commit check stands is refused; the fix is that button, in this line.
    const needsCommit = m.refused.filter(function (r) { return /\.no_commit_check$/.test(r.reason_key); });
    // The approval refusal is carried by the card's one approval line; a refusal the commit check already says is not
    // said twice (the same text on one card).
    const said = g.refused.map(function (r) { return r.reason; });
    const others = m.refused.filter(function (r) {
      return !/\.(no_commit_check|not_approved)$/.test(r.reason_key) && said.indexOf(r.reason) < 0;
    });
    const blocked = Boolean(m.refused.length) || !preview;
    const button = m.state === "unknown" || asking || blocked ? null : kit.button({
      label: t(installed ? "finish.merge.remove" : "finish.merge.install"), kind: "secondary", busyOnClick: false,
      onClick: function () { ctx.op(installed ? "mergeRemove" : "mergeInstall"); } });
    // What only stops removing a working merge check goes into Details with its button.
    const refusals = others.length ? [others.map(function (r) { return noteLine("attention", r.reason); }),
      fixWords(t("finish.guard.refused_fix")), el("div", { class: "kit-actions" }, guardRecheck(ctx))] : null;
    const status = t(m.state === "installed" ? "finish.merge.on" : m.state === "absent" ? "finish.merge.off" : "finish.merge.unknown_body");
    // Removal is handed to the card's closed Details section, never drawn beside the status.
    const removal = installed ? [el("p", { class: "kit-muted", text: t("finish.merge.without") }), commitHealthy ? refusals : null,
      button ? el("div", { class: "kit-actions" }, button) : null] : null;
    const node = el("div", { class: "finish-merge" }, [
      // A working merge check carries the same healthy mark as the commit check.
      installed ? noteLine("ok", status) : el("p", { text: status }),
      needsCommit.map(function (r) {
        return noteLine("attention", r.reason, kit.button({ label: t("finish.guard.install"), kind: "secondary", busyOnClick: false,
          onClick: function () { ctx.op("guardInstall"); } }));
      }),
      installed && commitHealthy ? null : refusals,
      asking && preview ? [
        el("p", { text: t(preview.action === "install" ? "finish.guard.adds" : "finish.guard.removes", { file: preview.file }) }),
        el("pre", { class: "finish-preview", tabindex: "0", text: preview.lines.join("\n") }),
        preview.chains_existing ? el("p", { class: "kit-muted", text: t("finish.guard.keeps") }) : null,
        ctx.confirmBar({ id: state.confirm.id, text: state.confirm.text, label: state.confirm.action })
      ] : null,
      !installed && button ? el("div", { class: "kit-actions" }, button) : null,
      m.state === "unknown" ? el("div", { class: "kit-actions" }, guardRecheck(ctx)) : null,
      mergeNote(m.note, ctx)
    ]);
    return { node: node, removal: removal };
  }

  /** The publish check's last click (added, removed, refused, failed), worded like the commit check's. */
  function publishNote(n, ctx) {
    if (!n) { return null; }
    if (n.code === "installed" || n.code === "removed") {
      return noteLine("ok", t(n.code === "installed" ? "finish.publish.installed" : "finish.publish.removed"));
    }
    const fix = n.code === "refused" ? t("finish.guard.refused_fix")
      : t(n.logRef ? "finish.guard.failed_log_fix" : "finish.guard.failed_fix");
    return noteLine("attention", (n.text || t("finish.publish.failed")) + " " + fix,
      [n.code === "refused" ? guardRecheck(ctx) : null, logButton(n.logRef, ctx)]);
  }

  /**
   * Check Before Every Publish (findings surfacing item 6), under the commit check: the same check, read-only, added to
   * one publish step. A step this tool cannot change safely shows the one line to add by hand instead of a button.
   * Two or more steps get a picker; the first found is the default.
   */
  function publishCard(state, ctx) {
    const p = state.publish;
    if (p.state === "loading") { return card(t("finish.publish.title"), kit.skeleton("list", 1)); }
    // No publish, release or deploy step: one plain line, nothing to add the check to.
    if (p.state === "none") { return card(t("finish.publish.title"), el("p", { class: "kit-muted", text: t("finish.publish.none") })); }
    const asking = Boolean(state.confirm) && p.pending !== null;
    const preview = p.preview;
    const byHand = Boolean(preview && preview.byHand);
    const blocked = Boolean(p.refused.length) || !preview || byHand;
    const installed = p.state === "installed";
    const button = p.state === "unknown" || asking || blocked ? null : kit.button({
      label: t(installed ? "finish.publish.remove" : "finish.publish.install"), kind: "secondary", busyOnClick: false,
      onClick: function () { ctx.op(installed ? "publishRemove" : "publishInstall"); } });
    // A refusal for the step's kind is said by the hand line itself; the other refusals are listed with their fix.
    const others = p.refused.filter(function (r) { return !/\.unsupported_step$/.test(r.reason_key); });
    const status = t(p.state === "installed" ? "finish.publish.on" : p.state === "absent" ? "finish.publish.off" : "finish.publish.unknown_body",
      { file: (p.steps.filter(function (s) { return s.id === p.step; })[0] || {}).file || "" });
    let pick = null;
    // A picker only when there is a choice to make.
    if (p.steps.length > 1) {
      pick = el("select", { class: "lang-select", "aria-label": t("finish.publish.pick") },
        p.steps.map(function (s) { return el("option", { value: s.id, text: s.id }); }));
      pick.value = p.step || p.steps[0].id;
      pick.disabled = asking;
      kit.listen(pick, "change", "finish publishCard: pick change", function () {
        const value = pick.value;
        pick.disabled = true;
        ctx.op("publishStep", { step: value });
      });
    }
    // What only stops removing a working publish check goes into Details with its button.
    const refusals = others.length ? [others.map(function (r) { return noteLine("attention", r.reason); }),
      fixWords(t("finish.guard.refused_fix")), el("div", { class: "kit-actions" }, guardRecheck(ctx))] : null;
    return card(t("finish.publish.title"), [
      // A working check carries the healthy mark, as on the commit card.
      installed ? noteLine("ok", status) : el("p", { text: status }),
      pick ? el("label", { class: "finish-pick" }, [el("span", { class: "kit-muted", text: t("finish.publish.pick") + " " }), pick]) : null,
      installed ? null : refusals,
      byHand ? [el("p", { text: t("finish.publish.by_hand", { file: preview.file }) }),
        el("pre", { class: "finish-preview", tabindex: "0", text: preview.lines.join("\n") })] : null,
      p.state !== "unknown" && !asking && !preview && !p.refused.length ? el("p", { class: "kit-muted", text: t("finish.guard.no_change") }) : null,
      asking && preview ? [
        el("p", { text: t(preview.action === "install" ? "finish.guard.adds" : "finish.guard.removes", { file: preview.file }) }),
        el("pre", { class: "finish-preview", tabindex: "0", text: preview.lines.join("\n") }),
        ctx.confirmBar({ id: state.confirm.id, text: state.confirm.text, label: state.confirm.action })
      ] : null,
      !installed && button ? el("div", { class: "kit-actions" }, button) : null,
      p.state === "unknown" ? el("div", { class: "kit-actions" }, guardRecheck(ctx)) : null,
      kit.runSlot("publish"),
      publishNote(p.note, ctx),
      // Removal is reachable only from the closed Details section, never offered on the card.
      installed ? removalFold("finish.publish.removal", 1, [el("p", { class: "kit-muted", text: t("finish.publish.without") }),
        refusals, button ? el("div", { class: "kit-actions" }, button) : null]) : null
    ]);
  }

  /** One item behind a failed gate: its project file as a link, with the tool's own words about it. */
  function gateItem(i) {
    // The tool's sentence often names the file itself; then it stands alone, so the file is not said twice.
    const words = i.text && (!i.path || i.text.indexOf(i.path) >= 0) ? i.text : i.path ? i.path + (i.text ? " " + i.text : "") : "";
    return el("li", { text: words });
  }

  /** One gate: its verdict, the files behind a failure, and the fix in the same row (style guide 7.11). */
  function gateRow(g, view, ctx) {
    const items = g.items.length ? el("ul", { class: "finish-gate-items" }, g.items.map(gateItem)
      .concat(g.more ? [el("li", { class: "kit-muted", text: t("finish.gates.more", { count: kit.number(g.more) }) })] : [])) : null;
    // A fix button waits while the approval it needs is missing: the approval line below says so and carries its button.
    const fix = !g.fix ? null : g.fix.kind === "action"
      ? [fixWords(g.fix.text), view.needsApproval ? null : el("div", { class: "kit-actions" }, kit.button({ label: g.fix.label, kind: "secondary",
        busyOnClick: false, disabled: Boolean(view.busy), onClick: function () { ctx.op("gatesAccept", { gate: g.id }); } }))]
      : fixWords(g.fix.text);
    return el("li", { class: "finish-gate" }, [
      el("p", { class: "finish-gate-head" }, [kit.status({ level: g.ok ? "ok" : "problem", compact: true }).node,
        el("span", { class: "finish-gate-title", title: g.about, text: g.title })]),
      el("p", { text: g.message }), items, fix]);
  }

  /** The Project Checks' last click (accepted, failed, refused), each with its fix in the fold. */
  function gatesNote(n, ctx) {
    if (!n) { return null; }
    if (n.code === "accepted") {
      return noteLine("ok", t("finish.gates.accepted", { total: kit.number(n.total), files: kit.number(n.files), file: n.file }));
    }
    // A refusal for a project the tool never writes cannot be cleared: plain information, not a warning.
    if (n.code === "refused" && n.readOnly) { return noteLine(null, n.text || t("finish.gates.read_only")); }
    // The missing approval is the approval line's fix, drawn beside this sentence.
    if (n.code === "refused") {
      return noteLine("attention", (n.text || t("finish.gates.refused")) + (n.notApproved ? "" : " " + t("finish.gates.refused_fix")));
    }
    const fix = t(n.logRef ? "finish.gates.failed_log_fix" : "finish.gates.failed_fix");
    return noteLine("attention", (n.text || t("finish.gates.failed")) + " " + fix, logButton(n.logRef, ctx));
  }

  /**
   * Project Checks (gates.v1): a closed fold. Run Project Checks reads files only; each gate is a row with its verdict,
   * the files behind a failure and its fix. The header carries the worst status, so a closed fold never hides a failure.
   */
  function gatesFold(state, ctx) {
    const g = state.gates;
    const busy = Boolean(g.busy);
    const asking = Boolean(state.confirm) && g.pending !== null;
    const run = kit.button({ label: t(g.busy === "run" ? "finish.gates.running" : "finish.gates.run"), kind: "secondary", icon: "play",
      busyOnClick: false, disabled: busy, onClick: function () { ctx.op("gatesRun"); } });
    // Accepting writes into the project: without the approval the fix button waits and this line carries Allow Changes.
    const approve = g.needsApproval || Boolean(g.note && g.note.notApproved);
    const failed = g.gates.filter(function (r) { return !r.ok; }).length;
    const level = g.state === "running" ? "checking" : g.worst === "failed" ? "problem" : g.worst === "ok" ? "ok" : null;
    const word = g.worst === "failed" ? tp("finish.gates.failed_word", failed, { count: kit.number(failed) })
      : g.worst === "ok" ? t("finish.gates.passed") : null;
    // Style guide 7.17: the header's pill is the number of checks inside (0 before the first read lists them).
    const fold = kit.fold({ id: "finish.gates", title: t("finish.gates.title"), class: "kit-card finish-gates",
      count: g.gates.length, countLabel: kit.tp("finish.gates.count", g.gates.length),
      level: level, word: word, note: g.worst === null && g.state !== "running" ? t("finish.gates.not_run") : "",
      children: [
        el("p", { class: "kit-muted", text: t("finish.gates.about") }),
        g.gates.length ? el("ul", { class: "finish-gate-list" }, g.gates.map(function (r) { return gateRow(r, g, ctx); })) : null,
        g.readOnly ? el("p", { class: "kit-muted", text: t("finish.gates.read_only") }) : null,
        approve ? [kit.approvalLine({ state: "needed", text: t("finish.gates.approve"), primary: false, switch: g.approvalSwitch || null,
          onSwitch: function (token) { ctx.confirm(token); }, onAllow: function () { ctx.op("gatesApprove"); } }),
        g.approvalNote ? noteLine("attention", g.approvalNote.text || t("finish.guard.approve_failed"), logButton(g.approvalNote.logRef, ctx)) : null] : null,
        asking ? ctx.confirmBar({ id: state.confirm.id, text: state.confirm.text, label: state.confirm.action }) : null,
        el("div", { class: "kit-actions" }, run),
        kit.runSlot("gates"),
        gatesNote(g.note, ctx)
      ] });
    // A question or a result inside must not sit in a closed fold.
    if (asking || g.note || approve) { fold.reveal(); }
    return fold.node;
  }

  /** Every state that replaces the lists: no project, no Git, no repository, a failed first read. */
  function blocked(state, ctx) {
    switch (state.status) {
      case "no_folder":
        // No project: nothing else on the tab can work, the commit check included.
        return kit.unavailable({ title: t("finish.unavailable.title"), why: t("finish.unavailable.why"),
          action: { label: t("finish.unavailable.open_folder"), onClick: function () { ctx.command("vscode.openFolder"); } } });
      case "no_host":
        return kit.unavailable({ title: t("finish.no_host.title"), why: t("finish.no_host.why"),
          action: { label: t("finish.scm"), onClick: function () { ctx.command("workbench.view.scm"); } } });
      case "no_git":
        // The fix is outside VS Code (install Git). Fix: the web address was plain text; it is now a link.
        return card(t("finish.no_git.title"), [el("p", { text: t("finish.no_git.body") }),
          el("div", { class: "kit-actions" }, el("a", { class: "btn btn-primary finish-link", href: GIT_URL, title: GIT_URL },
            [kit.icon("link-external"), el("span", { text: t("finish.no_git.get") })]))]);
      case "no_repo":
        return card(t("finish.no_repo.title"), [el("p", { text: t("finish.no_repo.body") }),
          el("div", { class: "kit-actions" }, scmButton(ctx, "primary"))]);
      case "failed":
        return kit.failure({ line: (state.error && state.error.line) || t("finish.failed.line"), fix: t("finish.failed.fix"),
          retry: { label: t("finish.retry"), onClick: function () { ctx.op("recheck"); } },
          onOpenLog: state.error && state.error.logRef ? function () { ctx.openRef(state.error.logRef); } : null });
      default:
        return null;
    }
  }

  let holder = null;
  let slots = null;
  let first = null;

  root.SaropaScreen.register("finish", {
    /** Called once: skeleton rows until the first state arrives. */
    mount: function (node, ctx) {
      holder = el("div", { class: "kit-tab finish-tab" });
      node.appendChild(holder);
      first = kit.firstCheck("cards", ctx.frame() && ctx.frame().rechecking);
      holder.appendChild(first.node);
      slots = null;
      typed = null;
    },
    /** A new view model: redraw only the parts that changed. */
    update: function (state, ctx) {
      if (state.status === "loading") {
        // Still the first read: the skeleton stays.
        return;
      }
      first = null;
      if (!slots) {
        slots = { blocked: slot("finish-slot"), files: slot("finish-slot"), last: slot("finish-slot"), settings: slot("finish-slot"),
          guard: slot("finish-slot"), publish: slot("finish-slot"), gates: slot("finish-slot") };
        // No heading of its own: the verdict inside ("3 translation files changed") is this section's title, and
        // a "Changed translation files" heading above it said the same thing twice.
        slots.filesCard = el("section", { class: "finish-card", "aria-label": t("finish.files.title") }, slots.files.node);
        holder.replaceChildren(slots.blocked.node, slots.filesCard, slots.last.node, slots.guard.node, slots.publish.node,
          slots.gates.node, slots.settings.node);
      }
      const off = state.status !== "ok";
      slots.blocked.draw(off ? [state.status, state.error] : null, function () { return off ? blocked(state, ctx) : null; });
      slots.filesCard.hidden = off;
      slots.last.node.hidden = off;
      // The commit check reads no Git state, so it stays while Git cannot be read; only no project hides it.
      const noFolder = state.status === "no_folder";
      slots.guard.node.hidden = noFolder;
      slots.publish.node.hidden = noFolder;
      slots.gates.node.hidden = noFolder;
      slots.settings.node.hidden = noFolder;
      if (!noFolder) {
        // The merge control is part of this card: its question is this card's too.
        const confirmId = state.confirm && (state.guard.pending || (state.guard.merge && state.guard.merge.pending)) ? state.confirm.id : null;
        slots.guard.draw([state.guard, confirmId], function () { return guardCard(state, ctx); });
        // The publish card under it, with its own open question (each card owns the bar it asked).
        const publishConfirm = state.confirm && state.publish && state.publish.pending ? state.confirm.id : null;
        if (state.publish) {
          slots.publish.draw([state.publish, publishConfirm], function () { return publishCard(state, ctx); });
        }
        // Project Checks, a closed fold under the publish check (the question it asked is its own).
        const gatesConfirm = state.confirm && state.gates && state.gates.pending ? state.confirm.id : null;
        if (state.gates) {
          slots.gates.draw([state.gates, gatesConfirm], function () { return gatesFold(state, ctx); });
        }
        // The Git choices stay visible while Git cannot be read (they wait for the next run).
        slots.settings.draw(state.settings, function () { return settingsCard(state, ctx); });
      }
      if (off) {
        return;
      }
      // A failed recheck keeps the last good lists under the failure line with Try Again.
      const files = [state.files, state.history, state.branch, state.busy, state.note, state.auto, state.checkedAt, state.message,
        state.patterns, state.patternsError, state.writing, state.rereading,
        state.settingsFile];
      slots.files.draw(files, function () {
        return [state.lastGood ? kit.failure({ line: (state.error && state.error.line) || t("finish.failed.line"), fix: t("finish.failed.fix"),
          retry: { label: t("finish.retry"), onClick: function () { ctx.op("recheck"); } },
          // Fix: this failure offered no way to its log, unlike the first-read failure.
          onOpenLog: state.error && state.error.logRef ? function () { ctx.openRef(state.error.logRef); } : null }) : null,
        // The lists below are from the last read that worked, so their age is said above them.
        state.lastGood && state.checkedAt
          ? el("p", { class: "kit-last-good-label" }, kit.relTime(state.checkedAt, "kit.state.last_good")) : null,
        filesCard(state, ctx)];
      });
      slots.last.draw([state.last, state.push, state.busy, state.note, state.files.length], function () { return lastCard(state, ctx); });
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
