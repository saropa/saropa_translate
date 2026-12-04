/*
 * Audit > Reports tab (plan 7.6): release readiness with Export Report, the past reports and logs,
 * the commit check and the README progress table. The view model is built by
 * extension/src/screens/tabs/reports.ts (ReportsView).
 *
 * Each part has its own slot and is redrawn only when its own data changes, so a button keeps the
 * focus and one result never hides or replaces another.
 */
(function (root) {
  "use strict";

  const kit = root.SaropaKit;
  const el = kit.el;
  const t = root.SaropaI18n.t;
  const tp = kit.tp;

  // Blocker kinds with their own words (contract project-check.v1); anything else reads "Other".
  const KINDS = ["placeholder_changed", "plural_broken", "markup_broken", "english_left", "garbage", "short_label", "brand_changed",
    "script_wrong", "missing", "unused"];
  // Kinds that mean work still to do rather than damaged text: yellow, not red.
  const SOFT_KINDS = ["missing", "unused"];
  const FORMATS = ["html", "csv", "md", "json"];
  // "stopped" is neutral: the owner stopped that run, so nothing is left to fix (style guide 7.11).
  const OUTCOME_LEVELS = { done: "ok", failed: "problem", stopped: "neutral", check_failed: "problem" };
  const NOTE_LEVELS = { saved: "ok", opened: "ok", installed: "ok", removed: "ok", written: "ok",
    failed: "problem", open_failed: "problem", refused: "attention", gone: "neutral", part_failed: "attention", allowed: "ok" };
  // The optional report pages (extension reportsInclude.ts INCLUDES) and the release-check rules (GATE_OPTIONS).
  const INCLUDES = ["levels", "profile", "setup"];
  const GATE_RULES = [["every", "everyProblem"], ["missing", "missing"], ["orphans", "orphans"]];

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

  /**
   * A closed card: title, count and status stay in view. level: the worst thing inside, so a closed
   * card never hides a warning or an error.
   */
  function card(id, title, level, count, children) {
    return kit.fold({ id: "reports." + id, title: title, titleClass: "reports-title", level: level, count: count,
      class: "reports-card", children: children }).node;
  }

  /**
   * Check Again for the parts that read the reports check (files, commit check, README, release rules).
   * Added to every state that says "could not be read" so the warning has its fix in the same card
   * (style guide 7.11); the op asks for a new reports check.
   */
  function recheckButton(ctx) {
    return el("div", { class: "kit-actions" }, kit.button({ label: t("reports.next.recheck"), kind: "action", busyOnClick: true,
      onClick: function () { ctx.op("recheckReports"); } }));
  }

  /**
   * The outcome of the last click of one part: a status badge and one sentence, with Open Log beside
   * it when the run failed, so the log is one click away inside the card that owns the click.
   */
  function note(n, words, ctx) {
    if (!n) { return null; }
    const text = n.code === "part_failed" ? t("reports.export.part_failed." + n.part) : words[n.code] || n.text || words.failed;
    // A refusal or a failure without a log says what to do next; "part_failed" already names its tick,
    // and a note with its own sentence (the approval note) carries its own fix.
    const fixWords = n.code === "refused" ? t("reports.note.refused_fix")
      : n.code === "failed" && !n.text && !n.logRef ? t("reports.note.failed_fix") : null;
    return el("p", { class: "reports-note", role: "status" }, [
      kit.status({ level: NOTE_LEVELS[n.code] || "attention", compact: true }).node,
      el("span", { text: fixWords ? text + " " + fixWords : text }),
      n.logRef && ctx ? kit.button({ label: t("kit.run.open_log"), kind: "secondary", busyOnClick: false,
        onClick: function () { ctx.openRef(n.logRef); } }) : null
    ]);
  }

  /**
   * The refusals the tool reported, each in its own words. When approval is missing the fix is inline:
   * the same Allow Changes line Review uses, so the warning clears in the card that shows it.
   */
  function refusals(list, state, ctx) {
    if (!list || !list.length) { return null; }
    const approve = list.some(function (r) { return /\.not_approved$/.test(r.reason_key); });
    return el("div", { class: "reports-refused" }, [
      list.map(function (r) {
        return el("p", { class: "reports-note" }, [kit.status({ level: "attention", compact: true }).node, el("span", { text: r.reason })]);
      }),
      approve ? [kit.approvalLine({ state: "needed", text: t("reports.write.approve"), primary: false,
        switch: state.approvalSwitch || null, onSwitch: function (token) { ctx.confirm(token); },
        onAllow: function () { ctx.op("approveProject"); } }),
      note(state.approvalNote, { allowed: state.approvalNote && state.approvalNote.text, failed: state.approvalNote && state.approvalNote.text }, ctx)]
        // Any other refusal names its cause; the fix is to clear it and check again, right here.
        : [el("p", { class: "kit-muted", text: t("reports.refused.fix") }), recheckButton(ctx)]
    ]);
  }

  /** The headline of one readiness (not loading, not failed). */
  function readinessHeadline(r) {
    const extra = [];
    if (r.warnings > 0) { extra.push(tp("reports.release.warnings", r.warnings)); }
    if (r.unusedPending) { extra.push(t("reports.release.unused_pending")); }
    if (r.state === "ready") {
      // A report to share is the next step of a ready release (style guide 3.2).
      return kit.headline({ tone: "ok", title: tp("reports.release.ready", r.languages), checkedAt: r.checkedAt,
        detail: [t("reports.release.ready_detail")].concat(extra).join(" ") });
    }
    if (r.state === "blocked") {
      // Damaged text is red; only missing or unused texts is yellow.
      const hard = r.blockers.some(function (b) { return SOFT_KINDS.indexOf(b.kind) < 0; });
      return kit.headline({ tone: hard ? "bad" : "warn", title: t("reports.release.blocked"), checkedAt: r.checkedAt,
        detail: [t("reports.release.blocked_detail")].concat(extra).join(" ") });
    }
    return kit.headline({ tone: "warn", title: t("reports.release." + r.state), detail: t("reports.release." + r.state + "_detail"),
      checkedAt: r.checkedAt });
  }

  /** Switch to another tab of this screen. */
  function goTo(ctx, tab) {
    ctx.send({ type: "switchTab", tab: tab });
  }

  /** What blocks a release, each row with its count and its status word. */
  function blockers(r) {
    if (r.state !== "blocked" || !r.blockers.length) { return null; }
    const list = el("ul", { class: "reports-list" }, r.blockers.map(function (b) {
      const level = SOFT_KINDS.indexOf(b.kind) < 0 ? "problem" : "attention";
      return kit.statusFrame(el("li", { class: "reports-row" }, [
        el("span", { class: "reports-row-main", text: t("reports.blocker." + (KINDS.indexOf(b.kind) < 0 ? "other" : b.kind)) }),
        el("span", { class: "kit-count", text: kit.number(b.count) }),
        // The word is shown, not only read out: a color and an icon alone were not enough.
        kit.status({ level: level }).node
      ]), level);
    }));
    // The headline already says the release is blocked; the reasons open on request.
    const hard = r.blockers.some(function (b) { return SOFT_KINDS.indexOf(b.kind) < 0; });
    return kit.fold({ id: "reports.blockers", title: t("reports.blockers.title"), count: r.blockers.length,
      level: hard ? "problem" : "attention", children: list }).node;
  }

  /** Release readiness: skeleton, failure with the last good answer, or the headline. */
  function release(r, ctx) {
    if (r.state === "loading") {
      return kit.firstCheck("cards", ctx.frame() && ctx.frame().rechecking).node;
    }
    if (r.state === "failed") {
      // Only the last good headline sits here; its rows go below the actions (see update).
      const good = r.lastGood ? { at: r.lastGood.checkedAt, node: readinessHeadline(r.lastGood) } : null;
      return kit.failure(Object.assign(kit.causeProps(r, ctx, { line: r.error || t("reports.release.failed"),
        fix: t("reports.release.failed_fix") }), { log: r.log, lastGood: good,
        onOpenLog: r.logRef ? function () { ctx.openRef(r.logRef); } : null }));
    }
    return readinessHeadline(r);
  }

  /** The count of blockers whose kind passes the test. */
  function sum(list, test) {
    return list.reduce(function (n, b) { return test(b.kind) ? n + b.count : n; }, 0);
  }

  /**
   * The tab's one primary button while the release is not ready: it names the fix, so Export Report
   * never reads as the next step of a blocked or failed check. Null when ready (Export is primary).
   */
  function nextStep(r, ctx) {
    const make = function (label, onClick, busy) {
      return kit.button({ label: label, kind: "primary", busyOnClick: Boolean(busy), onClick: onClick });
    };
    if (r.state === "failed") {
      return make(t("reports.next.recheck"), function () { ctx.op("recheck"); }, true);
    }
    if (r.state === "no_files" || r.state === "only_english") {
      return make(t("reports.release.go_overview"), function () { goTo(ctx, "overview"); });
    }
    // Blocked with no rows to open: the only honest fix is a new check, never a headline with no action.
    if (r.state === "blocked" && !r.blockers.length) {
      return make(t("reports.next.recheck"), function () { ctx.op("recheck"); }, true);
    }
    if (r.state !== "blocked") { return null; }
    const open = function () { ctx.op("fix"); };
    const broken = sum(r.blockers, function (k) { return SOFT_KINDS.indexOf(k) < 0; });
    if (broken) { return make(tp("reports.next.fix", broken), open); }
    const missing = sum(r.blockers, function (k) { return k === "missing"; });
    if (missing) { return make(tp("reports.next.translate", missing), open); }
    return make(tp("reports.next.unused", sum(r.blockers, function () { return true; })), open);
  }

  /** The words for where reports are kept; the full path is never shown. */
  function folderWords(where) {
    return t(where === "tool" ? "reports.folder.tool" : "reports.folder.project");
  }

  /** The next step, the format pick list, Export Report, Open Report in Browser and the developer report. */
  function exportRow(x, r, where, asking, ctx) {
    const select = el("select", { class: "reports-select", "aria-label": t("reports.export.format") }, FORMATS.map(function (f) {
      return el("option", { value: f, selected: f === x.format, text: t("reports.export.format." + f) });
    }));
    select.value = x.format;
    select.addEventListener("change", function () { ctx.op("format", { format: select.value }); });
    // While a confirmation is open its action is the one primary button.
    const step = asking ? null : nextStep(r, ctx);
    const primary = !asking && !step && r.state === "ready";
    const main = kit.button({ label: t("reports.export.button"), icon: "export", kind: primary ? "primary" : "secondary",
      disabled: !x.ready, onClick: function () { ctx.op("export", { format: select.value }); } });
    const words = function (n, place) {
      // A report that leaves warnings out says how many and where they are, so its count never silently
      // differs from the Warnings chip (R-P12); otherwise the plain "saved" line.
      // One whole sentence per case (style guide 3.4: no text joined from fragments).
      const saved = n && n.leftOut > 0
        ? tp("reports.export.saved_left_out", n.leftOut, { folder: folderWords(place) })
        : t("reports.export.saved", { folder: folderWords(place) });
      return { saved: saved, failed: t("reports.export.failed"),
        opened: t("reports.export.opened"), open_failed: t("reports.export.open_failed", { folder: folderWords(place) }),
        gone: t("reports.export.gone") };
    };
    return [
      el("div", { class: "kit-actions" }, [
        step, select, main,
        x.canBrowse ? kit.button({ label: t("reports.export.browse"), icon: "link-external",
          onClick: function () { ctx.op("browse", { id: "report.html" }); } }) : null,
        x.dev ? kit.button({ label: t("reports.dev.all"), kind: "secondary", busyOnClick: true,
          onClick: function () { ctx.op("exportAll", { format: select.value }); } }) : null
      ]),
      // Export progress, failure and result appear under the buttons that started them.
      kit.runSlot("export"),
      x.ready ? null : el("p", { class: "kit-muted", text: t("reports.export.after_check") }),
      x.note ? note(x.note, words(x.note, where), ctx) : null,
      // The all-projects report always goes to the tool's own folder.
      x.dev && x.allNote ? [note(x.allNote, words(x.allNote, "tool"), ctx),
        x.allNote.browse && x.allNote.code === "saved" ? kit.button({ label: t("reports.export.browse"), kind: "secondary", busyOnClick: false,
          onClick: function () { ctx.op("browse", { id: "all" }); } }) : null] : null
    ];
  }

  /** One tick with its words; the change is sent at once, so no tick is left without an outcome. */
  function tick(label, checked, onChange) {
    const box = el("input", { type: "checkbox" });
    box.checked = checked;
    box.addEventListener("change", function () { onChange(box.checked); });
    return el("label", { class: "reports-tick" }, [box, el("span", { text: label })]);
  }

  /** The optional pages and the language of the report, inside their own closed part. */
  function includePart(x, ctx) {
    const select = el("select", { class: "reports-select", "aria-label": t("reports.include.language") }, [
      el("option", { value: "", text: t("reports.include.language.default") })
    ].concat(x.pageLanguages.map(function (tag) { return el("option", { value: tag, text: tag }); })));
    select.value = x.pageLanguage || "";
    select.addEventListener("change", function () { ctx.op("pageLanguage", { language: select.value }); });
    return part("include", t("reports.include.title"), "ok", undefined, [
      el("p", { class: "kit-muted", text: t("reports.include.body") }),
      el("div", { class: "reports-ticks" }, INCLUDES.map(function (id) {
        return tick(t("reports.include." + id), Boolean(x.include[id]), function (on) { ctx.op("include", { part: id, on: on }); });
      })),
      x.pageLanguages.length ? el("label", { class: "reports-tick" }, [el("span", { text: t("reports.include.language") }), select]) : null
    ]);
  }

  /** The release-check rules as ticks, with what the check says under them. */
  function gatePart(state, ctx) {
    const g = state.gate;
    const title = t("reports.gate.title");
    if (g.state === "loading") { return part("gate", title, "checking", undefined, kit.skeleton("list", 1)); }
    const c = g.result && g.result.counts;
    const level = g.state === "ok" ? "ok" : "attention";
    return part("gate", title, level, t("reports.gate." + g.state), [
      el("p", { class: "kit-muted", text: t("reports.gate.body") }),
      el("div", { class: "reports-ticks" }, GATE_RULES.map(function (rule) {
        return tick(t("reports.gate." + rule[0]), Boolean(g.options[rule[1]]), function (on) { ctx.op("gate", { option: rule[0], on: on }); });
      })),
      c && g.state === "blocked" ? el("p", { text: t("reports.gate.counts", { failing: kit.number(c.failing), missing: kit.number(c.missing),
        orphans: kit.number(c.orphans), repeated: kit.number(c.repeated) }) }) : null,
      g.state === "unknown" ? [el("p", { class: "kit-muted", text: t("reports.gate.unknown_body") }), recheckButton(ctx)] : null,
      // "Would block" names its fix: open Problems for the counted texts, or untick a rule above.
      g.state === "blocked" ? [el("p", { class: "kit-muted", text: t("reports.gate.blocked_fix") }),
        el("div", { class: "kit-actions" }, kit.button({ label: t("reports.gate.open_problems"), kind: "action", busyOnClick: false,
          onClick: function () { goTo(ctx, "problems"); } }))] : null
    ]);
  }

  /** One past report or log: what it is, when, how it ended and one way to open it. */
  function fileRow(f, ctx) {
    const title = f.outcome === "check_failed" ? t("reports.files.check_failed") : f.label || t("reports.files.type." + f.type);
    const level = f.outcome ? OUTCOME_LEVELS[f.outcome] : null;
    const web = f.type === "web";
    const open = kit.button({ label: t(web ? "reports.files.open_browser" : "reports.files.open"), kind: "secondary",
      ariaLabel: t("reports.files.open_name", { name: f.name }), busyOnClick: web,
      onClick: function () { if (web) { ctx.op("browse", { id: f.id }); } else { ctx.openRef(f.ref); } } });
    const row = el("li", { class: "reports-row" }, [
      el("span", { class: "reports-row-main", title: f.name, text: title }),
      kit.relTime(f.at),
      level ? kit.status({ level: level, word: t("reports.files.outcome." + f.outcome) }).node : null,
      open
    ]);
    return kit.statusFrame(row, level);
  }

  /** The past reports and logs; a failed listing keeps the last good list below its line. */
  function files(f, ctx) {
    if (f.state === "loading") { return card("files", t("reports.files.title"), "checking", null, kit.skeleton("list", 3)); }
    const list = f.rows.length
      ? [el("ul", { class: "reports-list" }, f.rows.map(function (row) { return fileRow(row, ctx); })),
        f.total > f.rows.length ? el("p", { class: "kit-muted",
          text: t("reports.files.more", { shown: kit.number(f.rows.length), total: kit.number(f.total) }) }) : null,
        f.folder ? el("p", { class: "kit-muted", text: t("reports.files.where", { folder: folderWords(f.where) }) }) : null]
      : kit.empty(t("reports.files.empty"));
    // The failed listing names its fix (read the log, then check again) with the button in this card.
    const failure = f.state === "failed" ? [kit.failure(Object.assign(kit.causeProps(f, ctx, { line: f.error || t("reports.files.failed"),
      fix: t("reports.files.failed_fix") }), { log: f.log,
      onOpenLog: f.logRef ? function () { ctx.openRef(f.logRef); } : null })), recheckButton(ctx)] : null;
    // A failed listing, or the worst outcome among the files, colors the closed header.
    const outcomes = f.rows.map(function (row) { return row.outcome ? OUTCOME_LEVELS[row.outcome] : null; });
    const level = f.state === "failed" || outcomes.indexOf("problem") >= 0 ? "problem"
      : outcomes.indexOf("attention") >= 0 ? "attention" : "ok";
    return card("files", t("reports.files.title"), level, f.total || f.rows.length,
      [failure, f.state === "failed" && !f.rows.length ? null : list]);
  }

  /** The inline confirmation bar, only inside the card whose change it asks about. */
  function confirmFor(state, kinds, ctx) {
    const c = state.confirm;
    if (!c || kinds.indexOf(state.pending) < 0) { return null; }
    return ctx.confirmBar({ id: c.id, text: c.text, label: c.action });
  }

  /**
   * One part of the shared card, closed until opened, with its status on the header. reveal: open it
   * now (it holds a question or the answer to a click).
   */
  function part(id, title, level, word, children, reveal) {
    const made = kit.fold({ id: "reports." + id, title: title, titleClass: "reports-subtitle", level: level, word: word,
      class: "reports-part", children: children });
    if (reveal) { made.reveal(); }
    return made.node;
  }

  /** The commit check part. */
  function guard(state, ctx) {
    const g = state.guard;
    const title = t("reports.guard.title");
    if (g.state === "loading") { return part("guard", title, "checking", undefined, kit.skeleton("list", 1)); }
    const word = t("reports.guard." + (g.state === "installed" ? "on" : g.state === "absent" ? "off" : "unknown"));
    const asking = Boolean(state.confirm) && (state.pending === "guard_install" || state.pending === "guard_remove");
    const preview = g.preview;
    const action = g.state === "installed" ? "guardRemove" : "guardInstall";
    // A button that cannot work is left out, never shown disabled without a reason.
    const blocked = Boolean(g.refused.length) || !preview;
    const change = g.state === "unknown" || asking || blocked ? null : kit.button({
      label: t(g.state === "installed" ? "reports.guard.remove" : "reports.guard.install"), busyOnClick: false,
      onClick: function () { ctx.op(action); }
    });
    // Refusals explain themselves; a missing preview needs its own line.
    // Off is a warning only while something on this card can turn it on (the button, the question or a
    // refusal with its own fix); with none of them it is a plain fact, never a warning without a fix.
    const level = g.state === "installed" ? "ok" : change || asking || g.refused.length || g.state === "unknown" ? "attention" : "neutral";
    const why = g.state !== "unknown" && !asking && !preview && !g.refused.length
      ? el("p", { class: "kit-muted", text: t("reports.guard.no_change") }) : null;
    const lines = asking && preview ? [
      el("p", { text: t(preview.action === "install" ? "reports.guard.adds" : "reports.guard.removes", { file: preview.file }) }),
      el("pre", { class: "reports-preview", tabindex: "0", text: preview.lines.join("\n") }),
      preview.chains_existing ? el("p", { class: "kit-muted", text: t("reports.guard.keeps") }) : null
    ] : null;
    return part("guard", title, level, word, [
      el("p", { text: t(g.state === "unknown" ? "reports.guard.unknown_body" : "reports.guard.body") }),
      refusals(g.refused, state, ctx),
      lines,
      confirmFor(state, ["guard_install", "guard_remove"], ctx),
      change ? el("div", { class: "kit-actions" }, change) : why,
      // An unreadable commit check is fixed by reading it again.
      g.state === "unknown" ? recheckButton(ctx) : null,
      // The commit check's run bar (progress, failure) appears under its button.
      kit.runSlot("guard"),
      note(g.note, { installed: t("reports.guard.installed"), removed: t("reports.guard.removed"), failed: t("reports.write.failed") }, ctx)
    ], asking || Boolean(g.note));
  }

  /** The README progress table part. */
  function readme(state, ctx) {
    const r = state.readme;
    const title = t("reports.readme.title");
    if (r.state === "loading") { return part("readme", title, "checking", undefined, kit.skeleton("list", 1)); }
    const level = r.state === "current" ? "ok" : "attention";
    const word = t("reports.readme." + (r.state === "refused" ? "blocked" : r.state));
    const asking = Boolean(state.confirm) && state.pending === "readme";
    const change = r.state === "outdated" && !asking ? kit.button({ label: t("reports.readme.button"), busyOnClick: false,
      onClick: function () { ctx.op("readme"); } }) : null;
    return part("readme", title, level, word, [
      el("p", { text: t(r.state === "unknown" ? "reports.readme.unknown_body" : "reports.readme.body") }),
      refusals(r.refused, state, ctx),
      asking && r.after ? [el("p", { text: t("reports.readme.new_table", { file: r.file || "" }) }),
        el("pre", { class: "reports-preview", tabindex: "0", text: r.after })] : null,
      confirmFor(state, ["readme"], ctx),
      change ? el("div", { class: "kit-actions" }, change) : null,
      // An unreadable README table is fixed by reading it again.
      r.state === "unknown" ? recheckButton(ctx) : null,
      // The README write's run bar (progress, failure) appears under its button.
      kit.runSlot("readme"),
      note(r.note, { written: t("reports.readme.written"), failed: t("reports.write.failed") }, ctx)
    ], asking || Boolean(r.note));
  }

  /** The card shown instead of everything when a prerequisite is missing. */
  function unavailable(state, ctx) {
    const folder = state.prereq === "no_folder";
    return kit.unavailable({ title: t("reports.unavailable.title"),
      why: t(folder ? "reports.unavailable.no_folder" : "reports.unavailable.other"),
      action: folder
        ? { label: t("reports.unavailable.open_folder"), onClick: function () { ctx.command("vscode.openFolder"); } }
        : { label: t("reports.unavailable.overview"), onClick: function () { goTo(ctx, "overview"); } } });
  }

  let holder = null;
  let slots = null;
  let first = null;

  root.SaropaScreen.register("reports", {
    /** Called once: skeleton rows until the first state arrives. */
    mount: function (node, ctx) {
      holder = el("div", { class: "kit-tab reports-tab" });
      node.appendChild(holder);
      first = kit.firstCheck("cards", ctx.frame() && ctx.frame().rechecking);
      holder.appendChild(first.node);
      slots = null;
    },
    /** A new view model: redraw only the parts that changed. */
    update: function (state, ctx) {
      first = null;
      if (!slots) {
        slots = { blocked: slot("reports-slot"), release: slot("reports-slot"), export: slot("reports-slot"),
          list: slot("reports-slot"), files: slot("reports-slot"), guard: slot("reports-slot"), readme: slot("reports-slot"),
          include: slot("reports-slot"), gate: slot("reports-slot") };
        slots.head = el("section", { class: "reports-card", "aria-label": t("reports.release.title") },
          [el("h3", { class: "reports-title", text: t("reports.release.title") }), slots.release.node, slots.export.node,
            slots.include.node, slots.list.node]);
        slots.keep = el("section", { class: "reports-card", "aria-label": t("reports.keep.title") },
          [el("h3", { class: "reports-title", text: t("reports.keep.title") }), slots.guard.node, slots.readme.node, slots.gate.node]);
        holder.replaceChildren(slots.blocked.node, slots.head, slots.files.node, slots.keep);
      }
      const off = state.status === "unavailable";
      slots.blocked.draw(off ? state.prereq : null, function () { return off ? unavailable(state, ctx) : null; });
      // The other parts are hidden, not destroyed, so they return as they were.
      [slots.blocked.node, slots.head, slots.files.node, slots.keep].forEach(function (n, i) {
        n.hidden = i === 0 ? !off : off;
      });
      if (off) { return; }
      const asking = Boolean(state.confirm);
      slots.release.draw(state.release, function () { return release(state.release, ctx); });
      slots.export.draw([state.export, state.release, state.files.where, asking], function () {
        return exportRow(state.export, state.release, state.files.where, asking, ctx);
      });
      slots.include.draw(state.export, function () { return includePart(state.export, ctx); });
      // After a failed check the rows are the last good ones, under their "Last good check" headline.
      slots.list.draw(state.release, function () {
        const r = state.release.state === "failed" ? state.release.lastGood : state.release;
        return r ? blockers(r) : null;
      });
      slots.files.draw(state.files, function () { return files(state.files, ctx); });
      const bar = function (kinds) { return asking && kinds.indexOf(state.pending) >= 0 ? state.confirm.id : null; };
      slots.guard.draw([state.guard, state.approvalSwitch, state.approvalNote, bar(["guard_install", "guard_remove"])], function () { return guard(state, ctx); });
      slots.readme.draw([state.readme, state.approvalSwitch, state.approvalNote, bar(["readme"])], function () { return readme(state, ctx); });
      slots.gate.draw(state.gate, function () { return gatePart(state, ctx); });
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
