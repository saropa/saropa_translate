/*
 * Audit > Reports tab (plan 7.6): release readiness with Export Report, the past reports and logs,
 * and the README progress table. Check Before Every Commit moved to Translate > Finish (UI plan 9.1,
 * work item 14). The view model is built by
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
  function card(id, title, level, pill, children) {
    // Style guide 7.17: every header carries a pill. pill is {count, countLabel} for a list, or {fact} while the list is still being
    // read (nothing to count yet), so no caller can draw a card without one.
    return kit.fold({ id: "reports." + id, title: title, titleClass: "reports-title", level: level, count: pill.count,
      countLabel: pill.countLabel, fact: pill.fact, class: "reports-card", children: children }).node;
  }

  /**
   * Check Again for the parts that read the reports check (files, README, release rules).
   * Added to every state that says "could not be read" so the warning has its fix in the same card
   * (style guide 7.11); the op asks for a new reports check.
   */
  function recheckButton(ctx) {
    // Fix (UX redesign 5.2): gray, not the blue "action" kind; the tab keeps one blue button.
    return el("div", { class: "kit-actions" }, kit.button({ label: t("reports.next.recheck"), kind: "secondary", busyOnClick: true,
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
      n.logRef && ctx ? kit.button({ copyPath: true, label: t("kit.run.open_log"), kind: "secondary", busyOnClick: false,
        onClick: function () { ctx.openRef(n.logRef); } }) : null
    ]);
  }

  /** True when one of the refusals has this ending ("protected", "not_approved", "no_readme"). */
  function refusedFor(list, ending) {
    return (list || []).some(function (r) { return r.reason_key.endsWith("." + ending); });
  }

  /**
   * The refusals the tool reported, each in its own words. When approval is missing the fix is inline:
   * the same Allow Changes line Review uses, so the warning clears in the card that shows it.
   */
  function refusals(list, state, ctx) {
    if (!list || !list.length) { return null; }
    // A protected folder can never be written, so nothing clears it: one neutral line, with no warning and
    // no Check Again that could only repeat the same answer (style guide 7.11). The other reasons are moot.
    if (refusedFor(list, "protected")) {
      return el("div", { class: "reports-refused" }, list.filter(function (r) { return r.reason_key.endsWith(".protected"); })
        .map(function (r) { return el("p", { class: "kit-muted", text: r.reason }); }));
    }
    const line = refusedFor(list, "not_approved") ? kit.approvalLine({ state: "needed", text: t("reports.write.approve"), primary: false,
      switch: state.approvalSwitch || null, onSwitch: function (token) { ctx.confirm(token); },
      onAllow: function () { ctx.op("approveProject"); } }) : null;
    // Fix: with the approval line drawn, the tool's own "not approved" reason was a second warning for one
    // fact. It stays only when no line can be drawn (already allowed, the refusal not yet read again).
    const others = list.filter(function (r) { return !(line && r.reason_key.endsWith(".not_approved")); });
    return el("div", { class: "reports-refused" }, [
      others.map(function (r) {
        return el("p", { class: "reports-note" }, [kit.status({ level: "attention", compact: true }).node, el("span", { text: r.reason })]);
      }),
      // Any other refusal names its cause; the fix is to clear it and check again, right here.
      others.length ? [el("p", { class: "kit-muted", text: t(refusedFor(others, "no_readme") ? "reports.refused.no_readme_fix" : "reports.refused.fix") }),
        recheckButton(ctx)] : null,
      line ? [line, note(state.approvalNote, { allowed: state.approvalNote && state.approvalNote.text,
        failed: state.approvalNote && state.approvalNote.text }, ctx)] : null
    ]);
  }

  /** The headline of one readiness (not loading, not failed). */
  function readinessHeadline(r) {
    const extra = [];
    if (r.warnings > 0) { extra.push(tp("reports.release.warnings", r.warnings)); }
    if (r.unusedPending) { extra.push(t("reports.release.unused_pending")); }
    if (r.state === "ready") {
      // A report to share is the next step of a ready release (style guide 3.2).
      return kit.headline({ tone: "ok", title: tp("reports.release.ready", r.languages),
        detail: [t("reports.release.ready_detail")].concat(extra).join(" ") });
    }
    if (r.state === "blocked") {
      // Damaged text is red; only missing or unused texts is yellow.
      const hard = r.blockers.some(function (b) { return SOFT_KINDS.indexOf(b.kind) < 0; });
      // Fix: the headline gave no number, and with no rows it still said "Fix the items below". The count
      // leads (plan 5.7); with nothing listed the detail says how to get the list.
      const count = sum(r.blockers, function () { return true; });
      return kit.headline({ tone: hard ? "bad" : "warn",
        title: r.blockers.length ? tp("reports.release.blocked", count) : t("reports.release.blocked_unlisted"),
        detail: [t(r.blockers.length ? "reports.release.blocked_detail" : "reports.release.unlisted_detail")].concat(extra).join(" ") });
    }
    return kit.headline({ tone: "warn", title: t("reports.release." + r.state), detail: t("reports.release." + r.state + "_detail") });
  }

  /** Switch to another tab of this screen. */
  function goTo(ctx, tab) {
    ctx.send({ type: "switchTab", tab: tab });
  }

  /**
   * What blocks a release, each row with its count and its status word, in a closed section (screen density: the
   * headline says the total; the split by kind is one click away). Every row opens the texts it counts.
   */
  function blockers(r, ctx) {
    if (r.state !== "blocked" || !r.blockers.length) { return null; }
    const total = sum(r.blockers, function () { return true; });
    return kit.fold({ id: "reports.blockers", title: t("reports.blockers.title"), titleClass: "reports-subtitle", class: "reports-part",
      count: total, countLabel: tp("reports.release.blocked", total), children: el("ul", { class: "reports-list" }, r.blockers.map(function (b) {
      const level = SOFT_KINDS.indexOf(b.kind) < 0 ? "problem" : "attention";
      const name = t("reports.blocker." + (KINDS.indexOf(b.kind) < 0 ? "other" : b.kind));
      return kit.statusFrame(el("li", { class: "reports-row" }, [
        // A kind Problems can filter by opens exactly those texts (warnings of the kind
        // never block a release, so the severity is named too); a kind this screen has no name for stays plain text.
        KINDS.indexOf(b.kind) < 0 ? el("span", { class: "reports-row-main", text: name })
          : el("span", { class: "reports-row-main" }, kit.button({ label: name, kind: "link", icon: "arrow-right", busyOnClick: false, onClick: function () {
            ctx.command("saropaTranslate.openScreen", ["problems", { kind: b.kind, severity: SOFT_KINDS.indexOf(b.kind) < 0 ? "broken" : b.kind }]); } })),
        el("span", { class: "kit-count", text: kit.number(b.count) }),
        // The word is shown, not only read out: a color and an icon alone were not enough.
        kit.status({ level: level }).node
      ]), level);
    })) }).node;
  }

  /** Release readiness: skeleton, failure with the last good answer, or the headline. */
  function release(r, ctx) {
    if (r.state === "loading") {
      return kit.firstCheck("cards", ctx.frame() && ctx.frame().rechecking).node;
    }
    if (r.state === "failed") {
      // Only the last good headline sits here; its rows go below the actions (see update).
      const good = r.lastGood ? { at: r.lastGood.checkedAt, node: readinessHeadline(r.lastGood) } : null;
      // The fix names the log only when one was written (it used to send the reader to a log that did not exist).
      return kit.failure(Object.assign(kit.causeProps(r, ctx, { line: r.error || t("reports.release.failed"),
        fix: t(r.logRef ? "reports.release.failed_fix" : "reports.release.failed_fix_no_log") }), { log: r.log, lastGood: good,
        onOpenLog: r.logRef ? function () { ctx.openRef(r.logRef); } : null }));
    }
    // The way to Problems is the one next-step link under the headline (nextStep); a second link here said the same.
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
    // A step that acts on this tab (a new check) is the blue button.
    const make = function (label, onClick, busy) {
      return kit.button({ label: label, kind: "primary", busyOnClick: Boolean(busy), onClick: onClick });
    };
    // W10 (UX redesign 7.5): a step that only opens another tab is a text link, so this page's one blue button acts on
    // its own work (Export Report) and the page never reads as a place to start work. Marked `navigates` for exportRow.
    const link = function (label, onClick) {
      const node = kit.button({ label: label, kind: "link", icon: "arrow-right", busyOnClick: false, onClick: onClick });
      node.navigates = true;
      return node;
    };
    if (r.state === "failed") {
      return make(t("reports.next.recheck"), function () { ctx.op("recheck"); }, true);
    }
    if (r.state === "no_files") {
      // W9: the translation file is chosen on Setup > Languages (Overview's place is gone), on another screen.
      return link(t("reports.release.go_overview"), function () { ctx.command("saropaTranslate.openScreen", ["languages", { section: "files" }]); });
    }
    // Languages are chosen only on Setup > Languages; this sent the reader to Overview.
    if (r.state === "only_english") {
      return link(t("reports.release.choose_languages"), function () { ctx.command("saropaTranslate.openScreen", ["languages", { section: "languages" }]); });
    }
    // Blocked with no rows to open: the only honest fix is a new check, never a headline with no action.
    if (r.state === "blocked" && !r.blockers.length) {
      return make(t("reports.next.recheck"), function () { ctx.op("recheck"); }, true);
    }
    if (r.state !== "blocked") { return null; }
    // "fix" opens Problems or Translate (reports.ts fix): navigation only, so a link.
    const open = function () { ctx.op("fix"); };
    const broken = sum(r.blockers, function (k) { return SOFT_KINDS.indexOf(k) < 0; });
    if (broken) { return link(tp("reports.next.fix", broken), open); }
    const missing = sum(r.blockers, function (k) { return k === "missing"; });
    if (missing) { return link(tp("reports.next.translate", missing), open); }
    return link(tp("reports.next.unused", sum(r.blockers, function () { return true; })), open);
  }

  /** The words for where reports are kept; the full path is never shown. */
  function folderWords(where) {
    return t(where === "tool" ? "reports.folder.tool" : "reports.folder.project");
  }

  /** The next step, the format pick list, Export Report, Open Report in Browser and the developer report. */
  function exportRow(x, r, where, ctx) {
    const step = nextStep(r, ctx);
    // Export is the blue button when ready, and (W10) also when the next step is only a link to another tab and a
    // report can be written; a recheck step keeps the one blue button for itself.
    const primary = (!step && r.state === "ready") || Boolean(step && step.navigates && x.ready);
    const main = kit.button({ label: t("reports.export.button"), icon: "export", kind: primary ? "primary" : "secondary",
      disabled: !x.ready, onClick: function () { ctx.op("export", { format: x.format }); } });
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
      // The release's next step stands alone, directly under what blocks it; it used to share a row with the
      // export controls, where it read as one more way to export.
      step ? el("div", { class: "kit-actions" }, step) : null,
      el("div", { class: "kit-actions" }, main),
      // Export progress, failure and result appear under the buttons that started them.
      kit.runSlot("export"),
      // A finished check with no translation files is not "after a finished check": it says its own reason.
      x.ready ? null : el("p", { class: "kit-muted", text: t(r.state === "no_files" ? "reports.export.no_files" : "reports.export.after_check") }),
      // After a failed check the report is written from the last good one; say so beside the button.
      x.ready && r.state === "failed" ? el("p", { class: "kit-muted", text: t("reports.export.last_good") }) : null,
      x.note ? note(x.note, words(x.note, where), ctx) : null,
      // The all-projects report always goes to the tool's own folder.
      x.dev && x.allNote ? [note(x.allNote, words(x.allNote, "tool"), ctx),
        // Its own label: two "Open Report in Browser" buttons opened different reports.
        x.allNote.browse && x.allNote.code === "saved" ? kit.button({ label: t("reports.dev.browse"), kind: "secondary", busyOnClick: false,
          onClick: function () { ctx.op("browse", { id: "all" }); } }) : null] : null
    ];
  }

  /**
   * The rarer export choices, inside More: the file format (kept as soon as it is chosen, so Export Report uses it),
   * the browser view and, in a developer build, the report of every project.
   */
  function exportChoices(x, ctx) {
    const select = el("select", { class: "reports-select" }, FORMATS.map(function (f) {
      return el("option", { value: f, selected: f === x.format, text: t("reports.export.format." + f) });
    }));
    select.value = x.format;
    kit.listen(select, "change", "reports exportChoices: select change", function () { ctx.op("format", { format: select.value }); });
    return el("div", { class: "kit-actions", dataset: { more: t("reports.export.format") } }, [
        // A visible label: the bare drop-down did not say what it chose.
        el("label", { class: "reports-tick" }, [el("span", { text: t("reports.export.format") }), select]),
        x.canBrowse ? kit.button({ label: t("reports.export.browse"), icon: "link-external",
          onClick: function () { ctx.op("browse", { id: "report.html" }); } }) : null,
        x.dev ? kit.button({ label: t("reports.dev.all"), kind: "secondary", busyOnClick: true,
          onClick: function () { ctx.op("exportAll", { format: x.format }); } }) : null
    ]);
  }

  /** One tick with its words; the change is sent at once, so no tick is left without an outcome. */
  function tick(label, checked, onChange) {
    const box = el("input", { type: "checkbox" });
    box.checked = checked;
    kit.listen(box, "change", "reports tick: box change", function () { onChange(box.checked); });
    return el("label", { class: "reports-tick" }, [box, el("span", { text: label })]);
  }

  /** A language tag as its name in the screen's language ("de" -> "German"); the tag when unknown. */
  function languageName(code) {
    try {
      const lang = root.document.documentElement.getAttribute("lang") || "en";
      return new Intl.DisplayNames([lang], { type: "language" }).of(String(code).replace("_", "-")) || code;
    } catch (_err) {
      // A tag Intl does not know is shown as written.
      return code;
    }
  }

  /** The optional pages and the language of the report, inside their own closed part. */
  function includePart(x, ctx) {
    const select = el("select", { class: "reports-select", "aria-label": t("reports.include.language") }, [
      el("option", { value: "", text: t("reports.include.language.default") })
      // Names, not raw codes (style guide 3.1); the value sent back stays the tag.
    ].concat(x.pageLanguages.map(function (tag) { return el("option", { value: tag, text: languageName(tag) }); })));
    select.value = x.pageLanguage || "";
    kit.listen(select, "change", "reports includePart: select change", function () { ctx.op("pageLanguage", { language: select.value }); });
    // Options carry no status: nothing here was checked, so no green (style guide 5.4).
    return part("include", t("reports.include.title"), null, undefined, [
      el("p", { class: "kit-muted", text: t("reports.include.body") }),
      el("div", { class: "reports-ticks" }, INCLUDES.map(function (id) {
        return tick(t("reports.include." + id), Boolean(x.include[id]), function (on) { ctx.op("include", { part: id, on: on }); });
      })),
      x.pageLanguages.length ? el("label", { class: "reports-tick" }, [el("span", { text: t("reports.include.language") }), select]) : null
    ], false, { count: INCLUDES.length, countLabel: kit.tp("reports.include.count", INCLUDES.length) });
  }

  /** The release-check rules as ticks, with what the check says under them. */
  function gatePart(state, ctx) {
    const g = state.gate;
    const title = t("reports.gate.title");
    const loading = g.state === "loading";
    const c = g.result && g.result.counts;
    // "Not checked" is neutral gray, not a warning (style guide 5.4); only "would block" asks for attention.
    const level = loading ? "checking" : g.state === "ok" ? "ok" : g.state === "blocked" ? "attention" : "neutral";
    return part("gate", title, level, loading ? undefined : t("reports.gate." + g.state), [
      el("p", { class: "kit-muted", text: t("reports.gate.body") }),
      // The ticks stay while a check runs, so a just-made tick is seen and only the verdict waits.
      el("div", { class: "reports-ticks" }, GATE_RULES.map(function (rule) {
        return tick(t("reports.gate." + rule[0]), Boolean(g.options[rule[1]]), function (on) { ctx.op("gate", { option: rule[0], on: on }); });
      })),
      loading ? kit.skeleton("list", 1) : null,
      c && g.state === "blocked" ? el("p", { text: t("reports.gate.counts", { failing: kit.number(c.failing), missing: kit.number(c.missing),
        orphans: kit.number(c.orphans), repeated: kit.number(c.repeated) }) }) : null,
      // Critical project setting notes stop it too (findings surfacing item 5); said apart, with where they are listed.
      c && g.state === "blocked" && c.settings ? el("p", { text: t("reports.gate.settings", { count: kit.number(c.settings) }) }) : null,
      g.state === "unknown" ? [el("p", { class: "kit-muted", text: t("reports.gate.unknown_body") }), recheckButton(ctx)] : null,
      // "Would block" names its fix: open Problems for the counted texts, or untick a rule above.
      g.state === "blocked" ? [el("p", { class: "kit-muted", text: t("reports.gate.blocked_fix") }),
        // Fix (UX redesign 5.2): gray, not the blue "action" kind; the tab keeps one blue button.
        el("div", { class: "kit-actions" }, kit.button({ label: t("reports.gate.open_problems"), kind: "secondary", busyOnClick: false,
          onClick: function () { goTo(ctx, "problems"); } }))] : null
    ], false, { count: GATE_RULES.length, countLabel: kit.tp("reports.gate.rules.count", GATE_RULES.length) });
  }

  /**
   * One past report or log: what it is, when, how it ended and one way to open it. A history, not a state
   * (plan 6): how an old run ended is a gray word, never a status, since nothing on this row clears it.
   */
  function fileRow(f, ctx) {
    const failedCheck = f.outcome === "check_failed";
    const title = failedCheck ? t("reports.files.check_failed") : f.label || t("reports.files.type." + f.type);
    const web = f.type === "web";
    // A web page opens in the browser (no file path), so only a file row gets Copy Path.
    const open = kit.button({ copyPath: !web, label: t(web ? "reports.files.open_browser" : "reports.files.open"), kind: "secondary",
      ariaLabel: t("reports.files.open_name", { name: f.name }), busyOnClick: web,
      onClick: function () { if (web) { ctx.op("browse", { id: f.id }); } else { ctx.openRef(f.ref); } } });
    // kit-row: Open is drawn as a text action, since list rows carry no boxed buttons (style guide 5.2).
    return el("li", { class: "kit-row reports-row" }, [
      el("span", { class: "reports-row-main", title: f.name, text: title }),
      kit.relTime(f.at),
      // A check's row already says in its title that it did not finish; "Failed" beside it said it twice.
      f.outcome && !failedCheck ? el("span", { class: "kit-muted", text: t("reports.files.outcome." + f.outcome) }) : null,
      open
    ]);
  }

  /** The past reports and logs; a failed listing keeps the last good list below its line. */
  function files(f, ctx) {
    if (f.state === "loading") { return card("files", t("reports.files.title"), "checking", { fact: t("reports.loading.fact") }, kit.skeleton("list", 3)); }
    const list = f.rows.length
      ? [el("ul", { class: "reports-list" }, f.rows.map(function (row) { return fileRow(row, ctx); })),
        f.total > f.rows.length ? el("p", { class: "kit-muted",
          text: t("reports.files.more", { shown: kit.number(f.rows.length), total: kit.number(f.total) }) }) : null,
        f.folder ? el("p", { class: "kit-muted", text: t("reports.files.where", { folder: folderWords(f.where) }) }) : null]
      : kit.empty(t("reports.files.empty"));
    // The failed listing names its fix (read the log, then check again) with the button in this card.
    // Check Again sits with Open Log inside the failure itself; it used to hang below it on a line of its own.
    const failure = f.state === "failed" ? kit.failure(Object.assign(kit.causeProps(f, ctx, { line: f.error || t("reports.files.failed"),
      fix: t(f.logRef ? "reports.files.failed_fix" : "reports.files.failed_fix_no_log") }), { log: f.log,
      onOpenLog: f.logRef ? function () { ctx.openRef(f.logRef); } : null,
      retry: { label: t("reports.next.recheck"), onClick: function () { ctx.op("recheckReports"); } } })) : null;
    // Only a failed listing marks the header; old runs that failed belong to their own run cards (plan 6).
    return card("files", t("reports.files.title"), f.state === "failed" ? "problem" : null,
      // 0 shows as "0": a failed or empty listing still says how many files it holds.
      { count: f.total || f.rows.length, countLabel: kit.tp("reports.files.count", f.total || f.rows.length) },
      [failure, f.state === "failed" && !f.rows.length ? null : list]);
  }

  /**
   * One part of the shared card, closed until opened, with its status on the header. reveal: open it
   * now (it holds the answer to a click).
   */
  function part(id, title, level, word, children, reveal, pill) {
    // The header pill (style guide 7.17): the number of items in the part, or a key fact when none can be counted.
    const p = pill || {};
    const made = kit.fold({ id: "reports." + id, title: title, titleClass: "reports-subtitle", level: level, word: word,
      count: p.count, countLabel: p.countLabel, fact: p.fact, class: "reports-part", children: children });
    if (reveal) { made.reveal(); }
    return made.node;
  }

  /**
   * W9: Check Every Project, moved here from Overview's developer part (developer builds only): its button and its
   * outcome line, drawn by Overview's result line (its close icon and its fix button). The run bar has its own slot.
   */
  function checkAllPart(c, ctx) {
    const resultLine = root.SaropaOverviewParts ? root.SaropaOverviewParts.resultLine : null;
    return [
      // Says what the lone button does before it is clicked.
      el("p", { class: "kit-muted", text: t("reports.dev.body") }),
      el("div", { class: "kit-actions" }, kit.button({ label: t("reports.dev.check_all"), icon: "checklist",
        onClick: function () { ctx.op("checkAll"); } })),
      c.result && resultLine ? resultLine(c.result, "dev", ctx) : null
    ];
  }

  /** The README progress table part. */
  function readme(state, ctx) {
    const r = state.readme;
    const title = t("reports.readme.title");
    if (r.state === "loading") { return part("readme", title, "checking", undefined, kit.skeleton("list", 1), false, { fact: t("reports.loading.fact") }); }
    // A protected folder and an unread table are neutral: nothing is wrong that this card can clear.
    const protectedFolder = r.state === "refused" && refusedFor(r.refused, "protected");
    const level = r.state === "current" ? "ok" : r.state === "unknown" || protectedFolder ? "neutral" : "attention";
    const word = t("reports.readme." + (protectedFolder ? "protected" : r.state === "refused" ? "blocked" : r.state));
    const change = r.state === "outdated" ? kit.button({ label: t("reports.readme.button"), busyOnClick: true,
      onClick: function () { ctx.op("readme"); } }) : null;
    return part("readme", title, level, word, [
      el("p", { text: t(r.state === "unknown" ? "reports.readme.unknown_body" : "reports.readme.body") }),
      refusals(r.refused, state, ctx),
      // The table the button would write, closed until asked for. It was drawn only inside a confirm bar
      // that the one-click write (with Undo) no longer opens, so it could never be seen.
      r.state === "outdated" && r.after ? kit.fold({ id: "reports.readme.table", title: t("reports.readme.new_table"),
        // The table is one block of text, not a list: the pill names the file it is written into.
        fact: r.file || t("reports.readme.table_fact"),
        children: [el("p", { class: "kit-muted", text: t("reports.readme.new_table_file", { file: r.file || "" }) }),
          el("pre", { class: "reports-preview", tabindex: "0", text: r.after })] }).node : null,
      change ? el("div", { class: "kit-actions" }, change) : null,
      // An unreadable README table is fixed by reading it again.
      r.state === "unknown" ? recheckButton(ctx) : null,
      // The README write's run bar (progress, failure) appears under its button.
      kit.runSlot("readme"),
      note(r.note, { written: t("reports.readme.written"), failed: t("reports.write.failed") }, ctx),
      // The shared Undo of the last write (plan 6b and 9.8): gray Undo, or how the Undo ended.
      kit.undoLine(r.undo || null, ctx)
    ], Boolean(r.note), { count: 1, countLabel: kit.tp("reports.readme.count", 1) });
  }

  /** The card shown instead of everything when a prerequisite is missing. */
  function unavailable(state, ctx) {
    const folder = state.prereq === "no_folder";
    return kit.unavailable({ title: t("reports.unavailable.title"),
      why: t(folder ? "reports.unavailable.no_folder" : "reports.unavailable.other"),
      action: folder
        ? { label: t("reports.unavailable.open_folder"), onClick: function () { ctx.command("vscode.openFolder"); } }
        // W9: the missing prerequisite's card and fix are on the Translate home, on another screen.
        : { label: t("reports.unavailable.overview"), onClick: function () { ctx.command("saropaTranslate.openScreen", "translate"); } } });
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
          list: slot("reports-slot"), files: slot("reports-slot"), readme: slot("reports-slot"),
          include: slot("reports-slot"), choices: slot("reports-slot"), gate: slot("reports-slot"), dev: slot("reports-slot") };
        // W9: the developer card (Check Every Project); its run bar's slot is kept across redraws of the card.
        slots.devRun = kit.runSlot("dev");
        slots.devCard = el("section", { class: "reports-card reports-next", "aria-label": t("reports.dev.title") },
          [el("h3", { class: "reports-title", text: t("reports.dev.title") }), slots.dev.node, slots.devRun]);
        slots.head = el("section", { class: "reports-card", "aria-label": t("reports.release.title") },
          // No title of its own: the headline inside says it. The export choices and optional pages are in More.
          [slots.release.node, slots.export.node, slots.list.node]);
        slots.keep = el("section", { class: "reports-card reports-next", "aria-label": t("reports.keep.title") },
          [el("h3", { class: "reports-title", text: t("reports.keep.title") }), slots.readme.node, slots.gate.node]);
        slots.more = kit.more({ id: "reports.more", children: [slots.choices.node, slots.include.node, slots.files.node, slots.keep, slots.devCard] });
        holder.replaceChildren(slots.blocked.node, slots.head, slots.more.node);
      }
      const off = state.status === "unavailable";
      slots.blocked.draw(off ? state.prereq : null, function () { return off ? unavailable(state, ctx) : null; });
      // The other parts are hidden, not destroyed, so they return as they were.
      [slots.blocked.node, slots.head, slots.files.node, slots.keep, slots.include.node, slots.choices.node].forEach(function (n, i) {
        n.hidden = i === 0 ? !off : off;
      });
      // W9: the developer card goes with the other parts while the tab is unavailable.
      if (off) { slots.devCard.hidden = true; return; }
      slots.release.draw(state.release, function () { return release(state.release, ctx); });
      slots.export.draw([state.export, state.release, state.files.where], function () {
        return exportRow(state.export, state.release, state.files.where, ctx);
      });
      slots.choices.draw(state.export, function () { return exportChoices(state.export, ctx); });
      slots.include.draw(state.export, function () { return includePart(state.export, ctx); });
      // After a failed check the rows are the last good ones, under their "Last good check" headline.
      slots.list.draw(state.release, function () {
        const r = state.release.state === "failed" ? state.release.lastGood : state.release;
        return r ? blockers(r, ctx) : null;
      });
      slots.files.draw(state.files, function () { return files(state.files, ctx); });
      slots.readme.draw([state.readme, state.approvalSwitch, state.approvalNote], function () { return readme(state, ctx); });
      slots.gate.draw(state.gate, function () { return gatePart(state, ctx); });
      // W9: drawn only in a developer build; an older host without the field draws nothing.
      const checkAll = state.checkAll || { dev: false, result: null };
      slots.devCard.hidden = !checkAll.dev;
      slots.dev.draw(checkAll, function () { return checkAll.dev ? checkAllPart(checkAll, ctx) : null; });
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
