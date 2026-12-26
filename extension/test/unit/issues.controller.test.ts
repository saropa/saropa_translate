/*
 * Audit > Issues, extension side: the view model from the tool's issue record (issues.v1), the states
 * (not checked, failed with the last good list, not available, success, attention), each action's
 * command line, Mark Fixed only for hand-made issues with an inline confirm, the next step of each kind,
 * the focus handed over by Problems, the developer card of reported bugs (moved from Problems), and Ignore /
 * Stop Ignoring (an ignored issue leaves the counts but stays listed under Ignored).
 *
 * Isolation (repo rule 2): no process starts and no file is written; the run service and the checks
 * are fakes. The JSON is the contract fixtures in test/fixtures/screens.
 */
import * as assert from "node:assert/strict";
import * as path from "path";
import { describe, it } from "node:test";

import { IssueTrendPoint, IssuesDoc } from "../../src/checks/kinds/issues";
import { CheckResult, ProjectCheck } from "../../src/checks/types";
import { inventoryEntry } from "../../src/inventory";
import { CONTROLS, controller, fixProjectFiles } from "../../src/screens/tabs/issues";
import {
  addArgs, addResourceArgs, fixAllArgs, canIgnore, canMarkFixed, canUnignore, closeArgs, fieldLine, fixArgs, fixWritesTranslations, historyOf, ignoreArgs, issueOfRow, nextStep, noteArgs, noteText,
  oneIssueArgs, parseIssueFocus, relativeFile, sampleViews, summaryLevel, syncArgs, trendView, unignoreArgs,
} from "../../src/screens/tabs/issuesModel";
import { FOLDER, AT, fixture, issuesRig as rig, passed } from "./issuesFixtures";
import { repairsData } from "./problemsFixtures";

const LATER = "2026-12-01T10:00:00.000Z";

/** What the card of one issue shows once it is opened. */
function opened(r: ReturnType<typeof rig>, number: number) {
  r.ctx.memory.open = [number];
  return r.state().details[0];
}

describe("Issues view model", () => {
  it("lists the project's issues worst first, with one status for the summary and every issue closed", () => {
    const s = rig().state();
    assert.equal(s.status, "attention");
    assert.equal(s.checkedAt, AT);
    assert.equal(s.level, "problem");
    assert.deepEqual(s.summary, { open: 5, reopened: 1, ignored: 0, closed: 0, broken: 3, warning: 3 });
    // Broken first (by number), then warnings: the order the eye needs.
    assert.deepEqual(s.issues.map((i) => i.number), [1, 2, 4, 3, 5, 6]);
    assert.equal(s.issues.find((i) => i.number === 4)!.language, "German");
    // Nothing opens by itself; an opened issue carries its own next step.
    assert.deepEqual([s.open, s.details], [[], []]);
    const d = opened(rig(), 1);
    assert.equal(d.next.kind, "settings");
    assert.equal(d.fullHistory, false);
    assert.deepEqual(d.events.map((e) => e.action), ["opened"]);
    // The language filter offers the languages the issues name, by name (French, German).
    assert.deepEqual(s.languages.map((l) => l.locale), ["fr", "de"]);
  });

  it("the tab count is the open broken issues and its level the summary's one status", () => {
    const r = rig();
    assert.equal(controller.count(r.ctx), 3);
    assert.equal(controller.level!(r.ctx), "problem");
    const empty = rig({ checks: { issues: passed("issues", fixture("issues.empty.json")) } });
    assert.equal(controller.count(empty.ctx), 0);
    assert.equal(controller.level!(empty.ctx), "ok");
    assert.equal(empty.state().status, "success");
    assert.deepEqual(empty.state().details, []);
    // No list read: no number and no color, never a false green.
    const none = rig({ checks: { issues: null } });
    assert.equal(controller.count(none.ctx), null);
    assert.equal(controller.level!(none.ctx), null);
  });

  // Plan 4.7b: the badge's tooltip names its unit, so issues are never read as the texts Problems counts.
  it("the badge tooltip says what one issue is; no tooltip without a number", () => {
    assert.equal(controller.countTip!(rig().ctx), "3 open issues: one per kind of problem in one language");
    assert.equal(controller.countTip!(rig({ checks: { issues: passed("issues", fixture("issues.empty.json")) } }).ctx), null);
  });

  it("summaryLevel: red with a broken issue open, yellow with a warning open, green otherwise", () => {
    const z = { open: 0, reopened: 0, ignored: 2, closed: 4 };
    assert.equal(summaryLevel({ ...z, broken: 1, warning: 3 }), "problem");
    assert.equal(summaryLevel({ ...z, broken: 0, warning: 2 }), "attention");
    assert.equal(summaryLevel({ ...z, broken: 0, warning: 0 }), "ok");
  });

  it("before the first read: skeleton; after a failed project check with no list: a failure that says why", () => {
    assert.equal(rig({ checks: { issues: null } }).state().status, "not_checked");
    const failedProject: CheckResult<ProjectCheck> = { kind: "project", at: LATER, ok: false, data: null, lastGood: null,
      error: { line: "The check did not finish." } };
    const s = rig({ checks: { issues: null, project: failedProject } }).state();
    assert.equal(s.status, "failed");
    assert.match(s.error!.line, /issue list was not read/);
    assert.ok(s.error!.fix);
  });

  it("a damaged record is a failure with its fix and log; the last good list stays below, marked stale", () => {
    const good = fixture("issues.ok.json");
    const failed: CheckResult = { kind: "issues", at: LATER, ok: false, data: null, lastGood: { at: AT, data: good },
      error: { line: "The issue database cannot be read.", log: "L.log" } };
    const s = rig({ checks: { issues: failed } }).state();
    assert.equal(s.status, "failed");
    assert.equal(s.stale, true);
    assert.equal(s.checkedAt, AT);
    assert.equal(s.error!.line, "The issue database cannot be read.");
    assert.match(s.error!.fix, /Update Issue List/);
    assert.ok(s.error!.logRef);
    assert.equal(s.issues.length, 6);
  });

  it("is not available without a folder, a prerequisite or translation files, each with one way out", () => {
    const none = rig({ project: null }).state();
    assert.equal(none.status, "unavailable");
    assert.equal(none.unavailable!.action!.command, "vscode.openFolder");
    const noFiles = rig({ checks: { project: passed("project", fixture<ProjectCheck>("project-check.no-files.json")) } }).state();
    assert.equal(noFiles.status, "unavailable");
    // W9: Overview is gone; the English file is chosen on Setup > Languages, opened through the openScreen command.
    assert.deepEqual(noFiles.unavailable!.action!.arg, ["languages", { section: "languages" }]);
    const pre = rig({ checks: { prereq: passed("prereq", { state: "no_python" }) } }).state();
    assert.equal(pre.status, "unavailable");
  });

  it("shows the project check's sync failure with Update Issue List, until that runs for the same check", async () => {
    const check = { ...fixture<ProjectCheck>("project-check.issues-error.json") };
    const r = rig({ checks: { project: passed("project", check) }, outcome: () => ({ json: fixture("issues-change.sync.json") }) });
    assert.equal(r.state().syncError, "The issue list was not updated after this check.");
    await controller.handle("sync", null, r.ctx);
    assert.deepEqual(r.runs[0].args, ["issues", "sync", FOLDER, "--json"]);
    assert.deepEqual(r.runs[0].args, syncArgs(FOLDER));
    assert.equal(r.runs[0].writesProject, undefined, "the record is the tool's own: the project is not written");
    assert.equal(r.state().syncError, null);
    assert.equal(r.state().notes.sync!.code, "synced");
    assert.ok(r.requested.includes("issues"));
  });

  it("offers the form the project's languages with the language file the check found for each", () => {
    const langs = rig().state().form.languages;
    const de = langs.find((l) => l.locale === "de")!;
    assert.equal(de.name, "German");
    assert.equal(de.file, "lib/l10n/app_de.arb");
    // English is the source; it is not a language to report a translation against.
    assert.ok(!langs.some((l) => l.locale === "en"));
  });
});

describe("Issues actions", () => {
  it("opening an issue shows it at once, then reads its full history (read only, by itself)", async () => {
    // The fixture of one issue with its history is issue 3.
    const r = rig({ outcome: () => ({ json: fixture("issues.one.json") }) });
    await controller.handle("select", { number: 3 }, r.ctx);
    assert.deepEqual(r.runs[0].args, oneIssueArgs(FOLDER, 3));
    assert.equal(r.runs[0].auto, true);
    assert.equal(r.runs[0].ownerGo, undefined);
    const s = r.state();
    assert.deepEqual(s.open, [3]);
    assert.equal(s.details[0].fullHistory, true);
    assert.deepEqual(s.details[0].events.map((e) => [e.action, e.actor]), [["opened", "tool"]]);
    // The same issue again needs no second read.
    await controller.handle("select", { number: 3 }, r.ctx);
    assert.equal(r.runs.length, 1);
    // A number no longer listed: the card says so, nothing runs.
    await controller.handle("select", { number: 99 }, r.ctx);
    assert.equal(r.runs.length, 1);
    assert.equal(r.state().notes.detail!.code, "gone");
    // Closing it again takes only its own card away.
    await controller.handle("collapse", { number: 3 }, r.ctx);
    assert.deepEqual(r.state().open, []);
  });

  it("Report an Issue checks each field in the form's card first, then adds through the tool", async () => {
    const r = rig({ outcome: () => ({ json: fixture("issues-change.add.json") }) });
    const good = { locale: "fr", file: "lib\\l10n\\app_fr.arb", key: "hello", title: "Placeholder reads oddly", note: "" };
    for (const [bad, words] of [[{ locale: "xx" }, /language/], [{ file: "C:\\x\\app.arb" }, /inside the project/],
      [{ file: "../other/app.arb" }, /inside the project/], [{ key: "  " }, /name/], [{ title: "two\nlines" }, /what is wrong/i]] as const) {
      await controller.handle("add", { ...good, ...bad }, r.ctx);
      assert.equal(r.state().form.note!.code, "invalid");
      assert.match(r.state().form.note!.text!, words);
    }
    assert.equal(r.runs.length, 0, "nothing reaches the tool before the form is right");
    await controller.handle("add", good, r.ctx);
    assert.deepEqual(r.runs[0].args, addArgs(FOLDER, { resource: "lib/l10n/app_fr.arb", key: "hello", locale: "fr", title: "Placeholder reads oddly" }));
    assert.deepEqual(r.runs[0].args, ["issues", "add", FOLDER, "--resource=lib/l10n/app_fr.arb", "--key=hello", "--locale=fr",
      "--title=Placeholder reads oddly", "--json"]);
    assert.deepEqual(r.state().form.note, { code: "added", number: 7 });
    assert.ok(r.requested.includes("issues"));
  });

  it("Save Note replaces the note; an empty note asks for text first", async () => {
    const r = rig({ outcome: () => ({ json: { ...fixture<object>("issues-change.add.json"), action: "note" } }) });
    await controller.handle("note", { number: 6, text: "   " }, r.ctx);
    assert.equal(r.runs.length, 0);
    assert.equal(r.state().notes.detail!.code, "empty");
    await controller.handle("note", { number: 6, text: "Line one\nLine two" }, r.ctx);
    assert.deepEqual(r.runs[0].args, noteArgs(FOLDER, 6, "Line one\nLine two"));
    assert.equal(r.state().notes.detail!.code, "noted");
  });

  // Plan 6b and 9.8: Mark Fixed can be taken back (issues undo), so it runs on its click and offers Undo.
  it("Mark Fixed: only a hand-made open issue, on its click, with Undo of exactly that change in its card", async () => {
    const r = rig({ outcome: (run) => (run.args[1] === "undo"
      ? { json: { ...fixture<object>("issues-change.add.json"), action: "undo", event_id: null } }
      : { json: { ...fixture<object>("issues-change.add.json"), action: "close", event_id: 41 } }) });
    // An automatic issue closes by itself: the card says so and nothing runs.
    await controller.handle("close", { number: 1 }, r.ctx);
    assert.equal(r.runs.length, 0);
    assert.equal(r.state().notes.detail!.code, "refused");
    await controller.handle("close", { number: 6 }, r.ctx);
    assert.equal(r.confirms.length, 0, "no question: the change can be undone");
    assert.deepEqual(r.runs[0].args, closeArgs(FOLDER, 6));
    assert.equal(r.state().notes.detail!.code, "closed");
    const undo = r.state().undo!;
    assert.equal(undo.number, 6);
    assert.equal(undo.line.text, "Issue 6 was marked fixed.");
    await r.clickOneClick("undo:issue-6");
    // The Undo names the event the close wrote, and writes no project file (no approval, nothing to commit).
    assert.deepEqual(r.runs[1].args, ["issues", "undo", FOLDER, "6", "--event", "41", "--json"]);
    assert.equal(r.runs[1].writesProject, undefined);
    assert.deepEqual(r.state().undo!.line, { text: "Undone: issue 6 is back as it was.", tone: "ok", token: null });
  });

  it("an Undo the tool refuses (the issue changed since) says so and offers no button", async () => {
    const r = rig({ outcome: (run) => (run.args[1] === "undo"
      ? { ok: false, code: 1, json: { ...fixture<object>("issues-change.refused.json"), action: "undo",
        reason_key: "issues.refuse.changed_since", reason: "This issue changed after that action, so Undo was not done. Use the issue's own buttons instead." } }
      : { json: { ...fixture<object>("issues-change.add.json"), action: "close", event_id: 7 } }) });
    await controller.handle("close", { number: 6 }, r.ctx);
    // The screen draws the line first, which issues the button's token.
    assert.ok(r.state().undo!.line.token);
    await r.clickOneClick("undo:issue-6");
    const line = r.state().undo!.line;
    assert.equal(line.token, null);
    assert.equal(line.text, "This issue changed after that action, so Undo was not done. Use the issue's own buttons instead.");
  });

  it("a refusal from the tool is shown in the card with the tool's own line", async () => {
    const r = rig({ outcome: () => ({ ok: false, code: 1, json: fixture("issues-change.refused.json") }) });
    await controller.handle("close", { number: 6 }, r.ctx);
    assert.deepEqual(r.state().notes.detail, { code: "refused", text: "This issue closes by itself when the check that found it passes.", number: 6 });
  });

  it("Fix in Problems opens Problems filtered to the issue; a setting never sends the person away", async () => {
    const r = rig();
    await controller.handle("select", { number: 4 }, r.ctx);
    await controller.handle("fix", { number: 4 }, r.ctx);
    assert.deepEqual(r.opened.pop(), ["problems", { kind: "placeholder_changed", locale: "de" }]);
    await controller.handle("select", { number: 5 }, r.ctx);
    await controller.handle("fix", { number: 5 }, r.ctx);
    assert.deepEqual(r.opened.pop(), ["problems", { severity: "unused" }]);
    await controller.handle("select", { number: 6 }, r.ctx);
    await controller.handle("fix", { number: 6 }, r.ctx);
    assert.deepEqual(r.opened.pop(), ["problems", { key: "bye", locale: "de" }]);
    await controller.handle("select", { number: 1 }, r.ctx);
    await controller.handle("fix", { number: 1 }, r.ctx);
    assert.equal(r.opened.length, 0);
    // An issue that is not open has no button: nothing opens, but the click is still answered.
    const before = r.refreshes();
    await controller.handle("fix", { number: 2 }, r.ctx);
    assert.equal(r.opened.length, 0);
    assert.ok(r.refreshes() > before);
  });

  it("Problems' link focuses one issue once per hand-over", () => {
    const r = rig();
    controller.focus({ number: 5 }, r.ctx);
    assert.deepEqual(r.state().open, [5]);
    assert.deepEqual(r.state().focus, { seq: 1, number: 5 });
    controller.focus({ number: "5" }, r.ctx);
    assert.equal(r.state().focus!.seq, 1, "a malformed focus is ignored");
  });

  it("every op leaves something visible: a run, a confirm bar or a redraw", async () => {
    for (const op of ["select", "collapse", "sync", "add", "note", "close", "ignore", "unignore", "fix", "applyFix", "manifest",
      "translate", "lead", "approvalAt", "approveProject", "qaClose", "dismiss", "nonsense"]) {
      const r = rig();
      await controller.handle(op, { number: 999 }, r.ctx);
      assert.ok(r.runs.length + r.confirms.length + r.refreshes() > 0, op);
    }
  });
});

describe("Issues: each card's own fix", () => {
  /** The fixture list with one issue rewritten, as the check result of the rig. */
  const listWith = (number: number, over: Record<string, unknown>) => {
    const doc = fixture("issues.ok.json") as IssuesDoc;
    return passed("issues", { ...doc, issues: doc.issues.map((i) => (i.number === number ? { ...i, ...over } : i)) });
  };
  /** The tool's answer to `issues fix`: one changed line. */
  const fixDoc = (applied: boolean) => ({ schema: "issues-fix.v1", ok: true, reason: null, applied, number: 1, choice: "pt", backup: null,
    digest: applied ? null : "abc", changes: [{ file: "bench/locales.py", line: 23, before: "x", after: "y" }] });

  // Plan 6b and 9.8: the fix keeps a backup that restore can put back, so it writes on its click and offers Undo.
  it("a file fix previews, then writes the previewed plan on the same click and offers Undo in its card", async () => {
    const r = rig({ checks: { issues: listWith(1, { rule: "locales.pt_without_variant", fix_choices: ["br", "pt"] }) },
      outcome: (run) => (run.args[0] === "restore" ? { json: { schema: "restore.v1", kind: "files", restored: 1, refused_reason: null, summary: "Undone." } }
        : { json: { ...fixDoc(run.args.includes("--apply")), ...(run.args.includes("--apply") ? { backup_run: "issue-fix-r1" } : {}) } }) });
    r.ctx.memory.open = [1];
    // A choice the tool did not offer never reaches the command.
    await controller.handle("applyFix", { number: 1, choice: "zz" }, r.ctx);
    assert.equal(r.runs.length, 0);
    await controller.handle("applyFix", { number: 1, choice: "pt" }, r.ctx);
    assert.deepEqual(r.runs[0].args, fixArgs("my_app", 1, "pt", false));
    assert.equal(r.runs[0].writesProject, undefined);
    assert.equal(r.confirms.length, 0);
    // The apply names the previewed plan, so a file changed in between is not written.
    assert.deepEqual(r.runs[1].args, fixArgs("my_app", 1, "pt", true, "abc"));
    assert.ok(r.runs[1].args.includes("--expect=abc"));
    assert.equal(r.runs[1].writesProject, true);
    assert.equal(r.state().notes.detail!.code, "fixed");
    assert.equal(r.state().fixPreview, null);
    const undo = r.state().undo!;
    assert.equal(undo.number, 1);
    assert.equal(undo.line.text, "Changed 1 lines in 1 files. The old files are kept as a backup.");
    assert.equal(controller.anchor!("oneClick", "undo:issue-1", r.ctx), "issue-1");
    await r.clickOneClick("undo:issue-1");
    assert.deepEqual(r.runs[2].args, ["restore", "my_app", "--run", "issue-fix-r1", "--apply", "--json"]);
    assert.deepEqual(r.state().undo!.line, { text: "Undone: the files are back as they were before the fix.", tone: "ok", token: null });
  });

  // The ARB line-ending fix rewrites catalogs, so its run must declare every language written; every other
  // fix writes ignore files, requirements.txt or source labels and declares none (issuesModel TRANSLATION_FILE_FIXES).
  it("applyFix declares every language written for the ARB line-ending fix, and none for the other fixes", async () => {
    const arb = rig({ checks: { issues: listWith(1, { rule: "arb.crlf_line_endings", fix_choices: ["apply"] }) },
      outcome: (run) => ({ json: fixDoc(run.args.includes("--apply")) }) });
    await controller.handle("applyFix", { number: 1, choice: "apply" }, arb.ctx);
    // runs[0] is the preview (declares nothing); runs[1] is the write.
    assert.equal(arb.runs[1].writesLocales, "all");
    const pt = rig({ checks: { issues: listWith(1, { rule: "locales.pt_without_variant", fix_choices: ["br", "pt"] }) },
      outcome: (run) => ({ json: fixDoc(run.args.includes("--apply")) }) });
    await controller.handle("applyFix", { number: 1, choice: "pt" }, pt.ctx);
    assert.deepEqual(pt.runs[1].writesLocales, []);
  });

  it("a fix whose answer names no backup run offers no Undo", async () => {
    const r = rig({ checks: { issues: listWith(1, { rule: "locales.pt_without_variant", fix_choices: ["br", "pt"] }) },
      outcome: (run) => ({ json: fixDoc(run.args.includes("--apply")) }) });
    await controller.handle("applyFix", { number: 1, choice: "pt" }, r.ctx);
    assert.equal(r.state().notes.detail!.code, "fixed");
    assert.equal(r.state().undo, null);
  });

  it("untranslated texts hand over to Translate with that language chosen: nothing runs or asks here", async () => {
    const r = rig();
    r.ctx.memory.open = [3];
    assert.deepEqual(r.state().details[0].next, { kind: "translate", locale: "de" });
    await controller.handle("translate", { number: 3 }, r.ctx);
    assert.equal(r.runs.length + r.confirms.length, 0);
    assert.deepEqual(r.opened.pop(), ["translate", { locale: "de" }]);
  });

  it("the top block's issue is the first open one, worked out even while its card is closed", async () => {
    const r = rig();
    assert.equal(r.state().lead!.number, 1);
    assert.deepEqual(r.state().open, []);
    const none = rig({ checks: { issues: passed("issues", fixture("issues.empty.json")) } });
    assert.equal(none.state().lead, null);
    // Its button opens the card and asks the screen to bring it into view.
    await controller.handle("lead", { number: 1 }, r.ctx);
    assert.deepEqual(r.state().open, [1]);
    assert.deepEqual(r.state().focus, { seq: 1, number: 1 });
    assert.equal(controller.anchor!("lead", { number: 1 }, r.ctx), "issue-1");
    // An issue that is no longer the first one is not fixed by a late click.
    await controller.handle("lead", { number: 4 }, r.ctx);
    assert.equal(r.state().notes.detail!.code, "gone");
  });

  it("the top block's button previews a one-choice fix in the opened card; a choice is never picked for the person", async () => {
    const one = rig({ checks: { issues: listWith(1, { rule: "packaging.l10n_tmp_not_ignored", fix_choices: ["apply"] }) },
      outcome: () => ({ json: fixDoc(false) }) });
    await controller.handle("lead", { number: 1 }, one.ctx);
    assert.deepEqual(one.runs[0].args, fixArgs("my_app", 1, "apply", false));
    // The previewed plan is written on the same click (plan 6b): no question in between.
    assert.equal(one.confirms.length, 0);
    assert.deepEqual(one.runs[1].args, fixArgs("my_app", 1, "apply", true, "abc"));
    const two = rig({ checks: { issues: listWith(1, { rule: "locales.pt_without_variant", fix_choices: ["br", "pt"] }) } });
    await controller.handle("lead", { number: 1 }, two.ctx);
    assert.equal(two.confirms.length, 0);
    assert.ok(!two.runs.some((run) => run.args.includes("fix")));
    assert.deepEqual(two.state().open, [1]);
  });

  // Fix (multi-step guard): the top block's button chains the fix and the history read, but a Stop during the fix
  // still started the read. Stop now ends the whole action: neither the write nor the read starts.
  it("Stop during the top block's fix preview starts no write and no history read", async () => {
    const lead = rig({ checks: { issues: listWith(1, { rule: "packaging.l10n_tmp_not_ignored", fix_choices: ["apply"] }) },
      outcome: () => ({ ok: false, reason: "cancel" as const, summary: "Stopped.", json: null }) });
    await controller.handle("lead", { number: 1 }, lead.ctx);
    assert.deepEqual(lead.runs.map((r) => r.args), [fixArgs("my_app", 1, "apply", false)]);
  });

  it("left-out manifest files are added to the tool's settings on the click, in one change with Undo", async () => {
    // No settings file in the project: the tool's copy is what the check reads, so the change is done.
    const config = fixture("project-config.ok.json") as { saved: Record<string, unknown> };
    const r = rig({ checks: { issues: listWith(1, { rule: "settings.manifest_not_listed", samples: [{ evidence: "android/strings.xml" }] }),
      projconf: passed("projconf", { ...config, saved: { exists: false, file: null, in_hub: true } }) },
      outcome: () => ({ json: fixture("project-config-change.ok.json") }) });
    r.ctx.memory.open = [1];
    await controller.handle("manifest", { number: 1 }, r.ctx);
    assert.equal(r.confirms.length, 0, "no question: the change keeps a backup and offers Undo");
    assert.deepEqual(r.runs[0].args, addResourceArgs(FOLDER, ["android/strings.xml"]));
    assert.equal(r.state().notes.detail!.code, "fixed");
  });

  it("Add to Settings offers Undo of the change's backup run", async () => {
    const config = fixture("project-config.ok.json") as { saved: Record<string, unknown> };
    const r = rig({ checks: { issues: listWith(1, { rule: "settings.manifest_not_listed", samples: [{ evidence: "android/strings.xml" }] }),
      projconf: passed("projconf", { ...config, saved: { exists: false, file: null, in_hub: true } }) },
      outcome: (run) => (run.args[0] === "restore" ? { json: { schema: "restore.v1", refused_reason: null, summary: "Undone." } }
        : { json: { ...(fixture("project-config-change.ok.json") as object), backup_run: "projconf-change-1" } }) });
    r.ctx.memory.open = [1];
    await controller.handle("manifest", { number: 1 }, r.ctx);
    assert.equal(r.state().undo!.line.text, "The settings before this change are kept as a backup.");
    await r.clickOneClick("undo:issue-1");
    assert.deepEqual(r.runs[1].args.slice(0, 4), ["restore", "my_app", "--run", "projconf-change-1"]);
  });

  it("Add to Settings says Save to Project is still needed when the tool's answer says so", async () => {
    // The cached settings check says there is no settings file: the tool's own answer wins.
    const config = fixture("project-config.ok.json") as { saved: Record<string, unknown> };
    const r = rig({ checks: { issues: listWith(1, { rule: "settings.manifest_not_listed", samples: [{ evidence: "android/strings.xml" }] }),
      projconf: passed("projconf", { ...config, saved: { exists: false, file: null, in_hub: true } }) },
      outcome: () => ({ json: { ...(fixture("project-config-change.ok.json") as object), needs_save: true } }) });
    r.ctx.memory.open = [1];
    await controller.handle("manifest", { number: 1 }, r.ctx);
    assert.equal(r.state().notes.detail!.code, "unsaved");
  });

  it("untranslated texts a run takes none of send the person to Problems", () => {
    const none = rig({ checks: { issues: listWith(3, { count: 5, translatable: 0 }) } });
    none.ctx.memory.open = [3];
    assert.equal(none.state().details[0].next.kind, "problems");
  });

  it("a card collapsed while its fix was previewed opens again, so the result is seen", async () => {
    const r = rig({ checks: { issues: listWith(1, { rule: "locales.pt_without_variant", fix_choices: ["br", "pt"] }) },
      // Collapsed while the preview runs; the write that follows leaves the card as it is.
      outcome: (run) => {
        if (!run.args.includes("--apply")) {
          r.ctx.memory.open = [];
        }
        return { json: fixDoc(run.args.includes("--apply")) };
      } });
    r.ctx.memory.open = [1];
    await controller.handle("applyFix", { number: 1, choice: "br" }, r.ctx);
    assert.deepEqual(r.state().open, [1]);
  });

  it("a fix that leaves a step by hand is never reported as done", async () => {
    const r = rig({ checks: { issues: listWith(1, { rule: "packaging.l10n_tmp_not_ignored", fix_choices: ["apply"] }) },
      outcome: (run) => ({ json: { ...fixDoc(run.args.includes("--apply")), left: "One step is left." } }) });
    r.ctx.memory.open = [1];
    await controller.handle("applyFix", { number: 1, choice: "apply" }, r.ctx);
    assert.equal(r.confirms.length, 0);
    assert.deepEqual([r.state().notes.detail!.code, r.state().notes.detail!.text], ["partial", "One step is left."]);
  });

  it("a card that only explains an edit opens the file the tool named", () => {
    const r = rig({ checks: { issues: listWith(1, { fix_choices: [], fix_file: "package.json", samples: [{ evidence: "l10n" }] }) } });
    r.ctx.project!.folder = path.resolve(__dirname, "..", "..", "..");
    r.ctx.memory.open = [1];
    const next = r.state().details[0].next;
    assert.ok(next.kind === "settings" && next.ref, "the named file is linked although the evidence is a folder");
  });

  it("the Allow Changes click reports in the card it was pressed in", async () => {
    const r = rig();
    await controller.handle("approvalAt", { number: 3 }, r.ctx);
    assert.equal(controller.anchor!("oneClick", "approval", r.ctx), "issue-3");
  });
});

describe("Fix All Mechanical Issues", () => {
  /** The fixture list with issues 1 and 2 made tool fixes (a Portuguese name and an undeclared package). */
  const twoFixes = () => {
    const doc = fixture("issues.ok.json") as IssuesDoc;
    const over: Record<number, object> = {
      1: { source: "settings", rule: "locales.pt_without_variant", fix_choices: ["br", "pt"], status: "open" },
      2: { source: "settings", rule: "requirements.translation_package_undeclared", fix_choices: ["apply"], status: "open" },
    };
    return passed("issues", { ...doc, issues: doc.issues.map((i) => ({ ...i, ...(i.source === "settings" ? { fix_choices: [] } : {}), ...(over[i.number] || {}) })) });
  };
  const item = (number: number, status: string) => ({ number, rule: "r", title: `Issue ${number}`, kind: "files", choice: "apply", status,
    reason: null, settings_files: [], changes: [{ file: "a.py", line: number, before: null, after: "x" }] });
  const doc = (applied: boolean) => ({ schema: "issues-fix-all.v1", ok: true, reason: null, applied, digest: applied ? null : "d1", backup: null,
    items: [item(1, applied ? "fixed" : "planned"), item(2, applied ? "failed" : "planned")], backup_run: applied ? "issue-fix-all-1" : null });

  it("is counted from the open issues with a tool fix, with a picker entry only where there is a choice", () => {
    const all = rig({ checks: { issues: twoFixes() } }).state().fixAll;
    assert.equal(all.count, 2);
    assert.deepEqual(all.picks.map((p) => [p.number, p.choices]), [[1, ["br", "pt"]]]);
  });

  // Plan 6b and 9.8: the batch keeps one backup run of everything it changes, so it writes on its click with Undo.
  it("previews once, then writes exactly the previewed plan on the same click and offers one Undo", async () => {
    const r = rig({ checks: { issues: twoFixes() }, outcome: (run) => (run.args[0] === "restore"
      ? { json: { schema: "restore.v1", refused_reason: null, summary: "Undone." } } : { json: doc(run.args.includes("--apply")) }) });
    await controller.handle("fixAll", { choices: { 1: "pt", 2: "zz" } }, r.ctx);
    assert.deepEqual(r.runs[0].args, fixAllArgs("my_app", false, ["1=pt"]));
    assert.equal(r.runs[0].writesProject, undefined);
    assert.equal(r.runs[0].ownerGo, undefined);
    assert.equal(r.confirms.length, 0, "no question: the batch can be undone");
    assert.deepEqual(r.runs[1].args, fixAllArgs("my_app", true, ["1=pt"], "d1"));
    assert.equal(r.runs[1].writesProject, true);
    assert.equal(r.runs[1].ownerGo, undefined, "no model is ever started");
    assert.deepEqual(r.state().allResult!.map((i) => i.status), ["fixed", "failed"]);
    assert.equal(r.state().allPreview, null);
    assert.ok(r.requested.includes("project"));
    const undo = r.state().undo!;
    assert.equal(undo.number, 0);
    assert.equal(controller.anchor!("oneClick", "undo:fixall", r.ctx), "fixall");
    await r.clickOneClick("undo:fixall");
    assert.deepEqual(r.runs[2].args.slice(0, 4), ["restore", "my_app", "--run", "issue-fix-all-1"]);
    assert.equal(r.state().undo!.line.tone, "ok");
  });

  /** The two-fix list with issue 1 swapped for the ARB line-ending fix (a translation-file writer). */
  const arbAndRequirements = () => {
    const base = fixture("issues.ok.json") as IssuesDoc;
    const over: Record<number, object> = {
      1: { source: "settings", rule: "arb.crlf_line_endings", fix_choices: ["apply"], status: "open" },
      2: { source: "settings", rule: "requirements.translation_package_undeclared", fix_choices: ["apply"], status: "open" },
    };
    return passed("issues", { ...base, issues: base.issues.map((i) => ({ ...i, ...(i.source === "settings" ? { fix_choices: [] } : {}), ...(over[i.number] || {}) })) });
  };
  const answer = (run: { args: string[] }) => ({ json: doc(run.args.includes("--apply")) });

  it("Fix All declares every language written when the batch holds the ARB fix, and none otherwise", async () => {
    const arb = rig({ checks: { issues: arbAndRequirements() }, outcome: answer });
    await controller.handle("fixAll", { choices: {} }, arb.ctx);
    // runs[0] is the preview; runs[1] is the write.
    assert.equal(arb.runs[1].writesLocales, "all");
    const plain = rig({ checks: { issues: twoFixes() }, outcome: answer });
    await controller.handle("fixAll", { choices: {} }, plain.ctx);
    assert.deepEqual(plain.runs[1].writesLocales, []);
  });

  it("Fix N Problems' project-file step declares the same: every language for the ARB fix, none otherwise", async () => {
    const arb = rig({ checks: { issues: arbAndRequirements() }, outcome: answer });
    await fixProjectFiles(arb.ctx);
    assert.equal(arb.runs[1].writesLocales, "all");
    const plain = rig({ checks: { issues: twoFixes() }, outcome: answer });
    await fixProjectFiles(plain.ctx);
    assert.deepEqual(plain.runs[1].writesLocales, []);
  });

  it("a refusal says why where the button is; a choice the tool did not offer falls back to the default", async () => {
    const r = rig({ checks: { issues: twoFixes() }, outcome: () => ({ ok: false, json: { ...doc(false), ok: false, reason: "Not allowed.", items: [] } }) });
    await controller.handle("fixAll", { choices: { 1: "zz" } }, r.ctx);
    assert.ok(r.runs[0].args.includes("--choice=1=br"));
    assert.deepEqual([r.confirms.length, r.state().allNote!.code, r.state().allNote!.text], [0, "refused", "Not allowed."]);
  });

  it("a preview that finds no fix left says so and reads the list again", async () => {
    const r = rig({ checks: { issues: twoFixes() }, outcome: () => ({ json: { ...doc(false), items: [] } }) });
    await controller.handle("fixAll", {}, r.ctx);
    assert.deepEqual([r.confirms.length, r.state().allResult, r.state().allNote!.code], [0, null, "refused"]);
    assert.ok(r.requested.includes("issues"));
  });

  it("with fewer than two fixes nothing runs", async () => {
    const r = rig();
    await controller.handle("fixAll", {}, r.ctx);
    assert.equal(r.runs.length, 0);
    assert.equal(r.state().allNote!.code, "refused");
  });
});

describe("Issues: history, logs, notes and Undo", () => {
  const one = () => ({ json: fixture("issues.one.json") });

  it("a linked card, the top block's button and a new issue read the history themselves", async () => {
    const linked = rig({ outcome: one });
    controller.focus({ number: 3 }, linked.ctx);
    await new Promise((resolve) => setImmediate(resolve));
    assert.deepEqual(linked.runs.map((r) => r.args), [oneIssueArgs(FOLDER, 3)]);
    assert.equal(linked.state().details[0].fullHistory, true);
    const added = rig({ outcome: (run) => ({ json: fixture(run.args[1] === "add" ? "issues-change.add.json" : "issues.one.json") }) });
    await controller.handle("add", { locale: "fr", file: "lib/l10n/app_fr.arb", key: "hello", title: "Odd", note: "" }, added.ctx);
    assert.deepEqual(added.runs[1].args, oneIssueArgs(FOLDER, 7));
  });

  // Fix (multi-step guard): Report an Issue chains the add and the new card's history read, but a Stop during the
  // add still started the read. Stop now ends the whole action: no later run starts.
  it("Stop during the add starts no history read", async () => {
    // The add was stopped after the tool wrote its answer: the issue exists, yet the read must not start.
    const added = rig({ outcome: (run) => ({ ok: false, reason: "cancel" as const, summary: "Stopped.",
      json: run.args[1] === "add" ? fixture("issues-change.add.json") : null }) });
    await controller.handle("add", { locale: "fr", file: "lib/l10n/app_fr.arb", key: "hello", title: "Odd", note: "" }, added.ctx);
    assert.equal(added.runs.length, 1);
  });

  it("a failed change carries its log; Save Note can clear a saved note", async () => {
    const r = rig({ outcome: () => ({ ok: false, code: 1, log: "L.log", summary: "It stopped." }) });
    await controller.handle("note", { number: 6, text: "Words" }, r.ctx);
    assert.ok(r.state().notes.detail!.logRef);
    const doc = fixture("issues.ok.json") as IssuesDoc;
    const noted = rig({ checks: { issues: passed("issues", { ...doc, issues: doc.issues.map((i) => (i.number === 6 ? { ...i, note: "Old" } : i)) }) } });
    await controller.handle("note", { number: 6, text: "  " }, noted.ctx);
    assert.deepEqual(noted.runs[0].args, noteArgs(FOLDER, 6, ""));
  });

  it("Undo takes the fix's result with it, and a refusal for approval says what to do", async () => {
    const doc = fixture("issues.ok.json") as IssuesDoc;
    const list = passed("issues", { ...doc, issues: doc.issues.map((i) => (i.number === 1 ? { ...i, fix_choices: ["apply"] } : i)) });
    const r = rig({ checks: { issues: list }, outcome: (run) => ({ json: run.args[0] === "restore" ? { refused_reason: null }
      : { schema: "issues-fix.v1", ok: true, reason: null, applied: run.args.includes("--apply"), number: 1, choice: "apply", backup: null,
        digest: "abc", changes: [{ file: "a", line: 1, before: "x", after: "y" }], backup_run: "r1" } }) });
    r.ctx.memory.open = [1];
    await controller.handle("applyFix", { number: 1, choice: "apply" }, r.ctx);
    assert.ok(r.state().undo);
    await r.clickOneClick("undo:issue-1");
    assert.equal(r.state().notes.detail, null);
  });
});

describe("Issues developer card (reported bugs, moved from Problems)", () => {
  it("is shown only with developer functions", () => {
    assert.equal(rig().state().qa, null);
    assert.equal(rig({ dev: true }).state().qa!.rows[0].tool, "detected");
  });

  it("Close Fixed Reports previews with a dry run, lists the changes beside the confirm, then runs for real", async () => {
    const preview = { schema: "qa-close.v1", audit: "a.json", dry_run: true, counts: {}, orphans: [],
      changes: [{ id: "my_app_infra_hooks_unset", project: "my_app", from: "open", to: "closed", reason: "resolved" }] };
    const r = rig({ dev: true, outcome: () => ({ json: preview }) });
    await controller.handle("qaClose", null, r.ctx);
    assert.deepEqual(r.runs[0].args, ["findings", "qa-close", "--format", "json", "--dry-run", "--project", "my_app"]);
    assert.equal(r.confirms[0].text, "Update the tool's own report list? Closing: 1. Reopening: 0.");
    assert.equal(r.confirms[0].action, "Update 1 Report");
    assert.equal(r.confirms[0].anchor, "dev");
    assert.deepEqual(r.state().qaPreview, [{ id: "my_app_infra_hooks_unset", title: "Commit checks never run", to: "closed" }]);
    await r.click();
    assert.deepEqual(r.runs[1].args, ["findings", "qa-close", "--format", "json", "--project", "my_app"]);
    assert.equal(r.state().qaPreview, null);
    assert.ok(r.requested.includes("repairs"));
    // With the tool's own folder open, every project's reports are closed.
    const all = rig({ dev: true, outcome: () => ({ json: { ...preview, changes: [] } }),
      checks: { repairs: passed("repairs", repairsData({ qa: { scope: "all", project: null, root: "T", queue: fixture("qa-queue.ok.json") } })) } });
    await controller.handle("qaClose", null, all.ctx);
    assert.deepEqual(all.runs[0].args, ["findings", "qa-close", "--format", "json", "--dry-run"]);
    assert.equal(all.confirms.length, 0, "nothing to change: a line, no confirm");
    assert.ok(all.state().qaNote);
    // Without developer functions nothing runs; the card says why.
    const plain = rig();
    await controller.handle("qaClose", null, plain.ctx);
    assert.equal(plain.runs.length, 0);
    assert.equal(plain.state().qaNote!.code, "refused");
  });
});

describe("Issues model helpers", () => {
  it("every control names an inventory row of this tab (owner rule R34)", () => {
    for (const c of CONTROLS) {
      const row = inventoryEntry(c.fn)!;
      assert.ok(row, c.fn);
      assert.ok(row.tab === "issues" || (row.also || []).includes("issues"), c.fn);
    }
    const ids = CONTROLS.map((c) => c.fn);
    for (const action of ["list", "sync", "add", "note", "close", "ignore", "unignore"]) {
      assert.ok(ids.includes(`issues.${action}`), action);
    }
  });

  // Pins the extension's list of translation-writing fixes; the Python side pins the same list
  // (hub/tests/test_arb_crlf_fix.py, test_every_translation_writing_fix_is_declared_by_the_extension).
  it("fixWritesTranslations is true for the ARB line-ending fix only", () => {
    assert.equal(fixWritesTranslations("arb.crlf_line_endings"), true);
    for (const rule of ["packaging.l10n_tmp_not_ignored", "requirements.translation_package_undeclared", "locales.pt_without_variant", "unknown.rule"]) {
      assert.equal(fixWritesTranslations(rule), false, rule);
    }
    // A row with no rule never counts as a translation write.
    assert.equal(fixWritesTranslations(undefined), false);
  });

  it("Mark Fixed is offered for open hand-made issues only", () => {
    assert.equal(canMarkFixed({ origin: "manual", status: "open" }), true);
    assert.equal(canMarkFixed({ origin: "manual", status: "reopened" }), true);
    assert.equal(canMarkFixed({ origin: "manual", status: "closed" }), false);
    assert.equal(canMarkFixed({ origin: "auto", status: "open" }), false);
  });

  it("a Problems row finds its open issue by kind and language, an unused text by its English file", () => {
    const doc = fixture("issues.ok.json") as never;
    assert.equal(issueOfRow({ kind: "garbage", severity: "broken", locale: "fr", resource: "x" }, doc), 2);
    assert.equal(issueOfRow({ kind: "unused", severity: "unused", locale: "en", resource: "lib/l10n/app_en.arb" }, doc), 5);
    assert.equal(issueOfRow({ kind: "garbage", severity: "broken", locale: "de", resource: "x" }, doc), null);
    assert.equal(issueOfRow({ kind: "garbage", severity: "broken", locale: "fr", resource: "x" }, null), null);
  });

  it("checks typed text: one line for fields, a bounded note, project-relative files only", () => {
    assert.equal(fieldLine("  appTitle "), "appTitle");
    assert.equal(fieldLine("a\tb"), null);
    assert.equal(fieldLine(""), null);
    assert.equal(noteText(" a\r\nb "), "a\nb");
    assert.equal(noteText("x".repeat(3000)), null);
    assert.equal(relativeFile("lib\\l10n\\app_de.arb"), "lib/l10n/app_de.arb");
    assert.equal(relativeFile("./lib/app.arb"), "lib/app.arb");
    for (const bad of ["C:/x.arb", "/etc/x", "\\\\server\\x", "lib/../../x.arb", ""]) {
      assert.equal(relativeFile(bad), null, bad);
    }
  });

  it("a value that starts with a dash stays a value", () => {
    const args = addArgs("F", { resource: "a.arb", key: "-k", locale: "de", title: "-t", note: "-n" });
    assert.ok(args.includes("--key=-k") && args.includes("--title=-t") && args.includes("--note=-n"));
    assert.ok(noteArgs("F", 2, "-x").includes("--text=-x"));
  });

  it("parseIssueFocus keeps whole positive numbers only", () => {
    assert.deepEqual(parseIssueFocus({ number: 3 }), { number: 3 });
    for (const bad of [null, [], { number: 0 }, { number: 1.5 }, { number: "3" }]) {
      assert.equal(parseIssueFocus(bad), null);
    }
  });
});

describe("Issues model rules", () => {
  /** A minimal row of the given source, for the next-step rule. */
  const row = (source: string, extra: Record<string, unknown> = {}) => ({
    number: 1, source, rule: "garbage", locale: "de", language: "German", titleKey: "", titleParams: {}, title: "",
    severity: "warning", status: "open", origin: "auto", count: 1, fixChoices: [], resource: null, key: null, openedAt: "", lastSeenAt: null,
    closedAt: null, closeReason: null, ...extra,
  }) as unknown as Parameters<typeof nextStep>[0];

  it("nextStep: each source has exactly one next step, a fixed issue has none", () => {
    assert.deepEqual(nextStep(row("texts"), []), { kind: "problems", focus: { kind: "garbage", locale: "de" } });
    assert.deepEqual(nextStep(row("unused"), []), { kind: "problems", focus: { severity: "unused" } });
    assert.deepEqual(nextStep(row("saved"), []), { kind: "problems", focus: {} });
    assert.deepEqual(nextStep(row("manual", { key: "k" }), []), { kind: "problems", focus: { key: "k", locale: "de" } });
    assert.deepEqual(nextStep(row("settings"), []), { kind: "settings", choices: [], ref: null });
    assert.deepEqual(nextStep(row("texts", { rule: "missing" }), []), { kind: "translate", locale: "de" });
    assert.deepEqual(nextStep(row("extra"), [{ label: "a", id: null, ref: null }, { label: "b", id: null, ref: "r2" }]),
      { kind: "example", ref: "r2" });
    // A source from a newer tool: the whole list on Problems, never a crash.
    assert.deepEqual(nextStep(row("future"), []), { kind: "problems", focus: {} });
    assert.deepEqual(nextStep(row("texts", { status: "closed" }), []), { kind: "none" });
  });

  it("sampleViews: a settings example is a line without a place to open; a text example opens its line", () => {
    const refs: string[] = [];
    const views = sampleViews([{ evidence: "pubspec.yaml" }, { resource: "lib/a.arb", key: "k", line: 4 }, { resource: "lib/b.arb", key: "j", line: null }],
      (file, line) => { refs.push(`${file}:${line ?? ""}`); return `tok${refs.length}`; });
    assert.deepEqual(views, [
      { label: "pubspec.yaml", id: null, ref: null },
      { label: "lib/a.arb:4", id: "k", ref: "tok1" },
      { label: "lib/b.arb", id: "j", ref: "tok2" },
    ]);
    assert.deepEqual(refs, ["lib/a.arb:4", "lib/b.arb:"]);
  });

  it("historyOf: the tool's events when read, else opened (and closed) from the list's own dates", () => {
    const issue = { opened_at: "T1", origin: "manual", status: "closed", closed_at: "T2", close_reason: "marked_fixed", closed_by: "me" } as Parameters<typeof historyOf>[0];
    assert.deepEqual(historyOf(issue, null).map((e) => [e.at, e.action, e.actor]), [["T1", "opened", "user"], ["T2", "closed", "me"]]);
    const events = [{ at: "T9", action: "note", reason: null, actor: "me", detail: { note: "x" } }];
    assert.deepEqual(historyOf(issue, events), [{ at: "T9", action: "note", reason: null, actor: "me", ignoreReason: null }]);
  });
});

describe("Issues: Ignore and Stop Ignoring", () => {
  /** The rig over the list with issue 4 (broken) ignored and issue 3 (warning) open. */
  const ignoredRig = (outcome?: NonNullable<Parameters<typeof rig>[0]>["outcome"]) =>
    rig({ checks: { issues: passed("issues", fixture("issues.ignored.json")) }, outcome });

  it("an ignored issue leaves the summary, the tab count and the color, but stays listed after the open ones", () => {
    const r = ignoredRig();
    const s = r.state();
    assert.deepEqual(s.summary, { open: 1, reopened: 0, ignored: 1, closed: 0, broken: 0, warning: 1 });
    // The ignored broken issue does not make the card or the sidebar red.
    assert.equal(s.level, "attention");
    assert.equal(controller.count(r.ctx), 0);
    assert.equal(controller.level!(r.ctx), "attention");
    // Open first even though the ignored one is broken.
    assert.deepEqual(s.issues.map((i) => [i.number, i.status]), [[3, "open"], [4, "ignored"]]);
    const d = opened(r, 3);
    assert.deepEqual([d.canIgnore, d.canUnignore], [true, false]);
  });

  it("the ignored issue's card: no fix step, its reason and who, Stop Ignoring offered", () => {
    const r = ignoredRig();
    const d = opened(r, 4);
    assert.equal(d.status, "ignored");
    assert.deepEqual(d.next, { kind: "ignored" });
    assert.equal(d.ignoreReason, "Placeholder renamed on purpose for German grammar");
    assert.equal(d.ignoredBy, "user");
    assert.deepEqual([d.canIgnore, d.canUnignore, d.canClose], [false, true, false]);
    // Before the full history is read, the list's own fields already show the ignore.
    assert.deepEqual(d.events.map((e) => [e.action, e.ignoreReason]), [["opened", null], ["ignored", "Placeholder renamed on purpose for German grammar"]]);
  });

  // Plan 6b and 9.8: the reason is the one step; the Ignore runs on its click and offers Undo (issues undo).
  it("Ignore asks for a one-line reason first, then runs on its click with Undo in its card", async () => {
    const r = ignoredRig(() => ({ json: fixture("issues-change.ignore.json") }));
    for (const bad of ["", "   ", "two\nlines", "x".repeat(301)]) {
      await controller.handle("ignore", { number: 3, reason: bad }, r.ctx);
      assert.equal(r.state().notes.detail!.code, "invalid", JSON.stringify(bad));
    }
    assert.equal(r.confirms.length, 0, "no question without a reason");
    await controller.handle("ignore", { number: 3, reason: "  Known, fixed upstream  " }, r.ctx);
    assert.equal(r.confirms.length, 0, "no second question after the reason");
    assert.deepEqual(r.runs[0].args, ignoreArgs(FOLDER, 3, "Known, fixed upstream"));
    assert.deepEqual(r.runs[0].args, ["issues", "ignore", FOLDER, "3", "--reason=Known, fixed upstream", "--json"]);
    assert.deepEqual(r.state().notes.detail, { code: "ignored", number: 3 });
    assert.equal(r.state().pending, null);
    assert.ok(r.requested.includes("issues"));
  });

  it("Ignore on an ignored issue and Stop Ignoring on an open one are answered in the card, nothing runs", async () => {
    const r = ignoredRig();
    await controller.handle("ignore", { number: 4, reason: "again" }, r.ctx);
    assert.deepEqual(r.state().notes.detail, { code: "refused", text: "This issue is already ignored.", number: 4 });
    await controller.handle("unignore", { number: 3 }, r.ctx);
    assert.deepEqual(r.state().notes.detail, { code: "refused", text: "This issue is not ignored.", number: 3 });
    assert.equal(r.runs.length + r.confirms.length, 0);
  });

  it("Stop Ignoring runs on its click (reversible, no question) and says the issue counts again", async () => {
    const r = ignoredRig(() => ({ json: { ...fixture<object>("issues-change.ignore.json"), action: "unignore" } }));
    await controller.handle("unignore", { number: 4 }, r.ctx);
    assert.equal(r.confirms.length, 0);
    assert.deepEqual(r.runs[0].args, unignoreArgs(FOLDER, 4));
    assert.deepEqual(r.runs[0].args, ["issues", "unignore", FOLDER, "4", "--json"]);
    assert.deepEqual(r.state().notes.detail, { code: "unignored", number: 4 });
  });

  it("a refusal from the tool shows the tool's own line", async () => {
    const refused = { ...fixture<Record<string, unknown>>("issues-change.refused.json"), action: "ignore", reason_key: "issues.refuse.already_ignored",
      reason: "This issue is already ignored." };
    const r = ignoredRig(() => ({ ok: false, code: 1, json: refused }));
    await controller.handle("ignore", { number: 3, reason: "known" }, r.ctx);
    assert.deepEqual(r.state().notes.detail, { code: "refused", text: "This issue is already ignored.", number: 3 });
  });

  it("canIgnore and canUnignore follow the status; a reason starting with a dash stays a value", () => {
    for (const status of ["open", "reopened"] as const) {
      assert.equal(canIgnore({ status }), true, status);
    }
    assert.equal(canIgnore({ status: "ignored" }), false);
    assert.equal(canIgnore({ status: "closed" }), false);
    assert.equal(canUnignore({ status: "ignored" }), true);
    assert.equal(canUnignore({ status: "open" }), false);
    assert.ok(ignoreArgs("F", 2, "-x").includes("--reason=-x"));
  });

  it("the history words an ignore reason from an event's detail", () => {
    const issue = { opened_at: "T1", origin: "auto", status: "open", closed_at: null, close_reason: null, closed_by: null } as Parameters<typeof historyOf>[0];
    const events = [{ at: "T2", action: "ignored", reason: null, actor: "u", detail: { ignore_reason: "brand" } },
      { at: "T3", action: "closed", reason: "check_passed", actor: "tool", detail: { ignore_reason: "brand", ignored_by: "u" } },
      { at: "T4", action: "note", reason: null, actor: "u", detail: { note: "n" } }];
    assert.deepEqual(historyOf(issue, events).map((e) => e.ignoreReason), ["brand", "brand", null]);
  });
});

describe("Issues trend (summary card)", () => {
  it("the view model carries the fixture's three checks with their totals and one shared scale", () => {
    const s = rig().state();
    assert.ok(s.trend);
    assert.deepEqual(s.trend.points.map((p) => [p.opened, p.fixed, p.openTotal]), [[4, 0, 4], [1, 2, 3], [3, 1, 6]]);
    assert.deepEqual([s.trend.opened, s.trend.fixed, s.trend.max], [8, 3, 4]);
    // The trend adds no status: the card's one level is still the summary's.
    assert.equal(s.level, "problem");
  });

  it("trendView: null below two checks or from an older tool without a trend", () => {
    assert.equal(rig({ checks: { issues: passed("issues", fixture("issues.empty.json")) } }).state().trend, null);
    const doc = fixture("issues.ok.json") as IssuesDoc;
    assert.equal(trendView({ ...doc, trend: undefined }), null);
    assert.equal(trendView({ ...doc, trend: doc.trend!.slice(0, 1) }), null);
    assert.equal(trendView(null), null);
  });

  it("trendView: a malformed point is left out and a bad count reads 0, never a negative bar", () => {
    const doc = fixture("issues.ok.json") as IssuesDoc;
    const trend = [{ checked_at: "A", opened: -2, fixed: Number.NaN, open_total: 1 }, null,
      { checked_at: "B", opened: 0, fixed: 0, open_total: 0 }, { opened: 5 }] as unknown as IssueTrendPoint[];
    const view = trendView({ ...doc, trend })!;
    assert.deepEqual(view.points.map((p) => [p.at, p.opened, p.fixed]), [["A", 0, 0], ["B", 0, 0]]);
    // Nothing to draw tall: the scale stays 1 so the screen never divides by 0.
    assert.equal(view.max, 1);
  });
});
