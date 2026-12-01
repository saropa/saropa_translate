/*
 * Audit > Issues, extension side: the view model from the tool's issue record (issues.v1), the states
 * (not checked, failed with the last good list, not available, success, attention), each action's
 * command line, Mark Fixed only for hand-made issues with an inline confirm, the next step of each kind,
 * the focus handed over by Problems, and the developer card of reported bugs (moved from Problems).
 *
 * Isolation (repo rule 2): no process starts and no file is written; the run service and the checks
 * are fakes. The JSON is the contract fixtures in test/fixtures/screens.
 */
import * as assert from "node:assert/strict";
import { describe, it } from "node:test";

import { CheckResult, ProjectCheck } from "../../src/checks/types";
import { inventoryEntry } from "../../src/inventory";
import { CONTROLS, controller } from "../../src/screens/tabs/issues";
import {
  addArgs, canMarkFixed, closeArgs, fieldLine, historyOf, issueOfRow, nextStep, noteArgs, noteText, oneIssueArgs, parseIssueFocus, relativeFile,
  sampleViews,
  summaryLevel, syncArgs,
} from "../../src/screens/tabs/issuesModel";
import { FOLDER, AT, fixture, issuesRig as rig, passed } from "./issuesFixtures";
import { repairsData } from "./problemsFixtures";

const LATER = "2026-12-01T10:00:00.000Z";

describe("Issues view model", () => {
  it("lists the project's issues worst first, with one status for the summary and the first open issue picked", () => {
    const s = rig().state();
    assert.equal(s.status, "attention");
    assert.equal(s.checkedAt, AT);
    assert.equal(s.level, "problem");
    assert.deepEqual(s.summary, { open: 5, reopened: 1, closed: 0, broken: 3, warning: 3 });
    // Broken first (by number), then warnings: the order the eye needs.
    assert.deepEqual(s.issues.map((i) => i.number), [1, 2, 4, 3, 5, 6]);
    assert.equal(s.issues.find((i) => i.number === 4)!.language, "German");
    // Nothing picked yet: the first issue worth looking at is shown with its next step.
    assert.equal(s.selected, 1);
    assert.equal(s.detail!.next.kind, "settings");
    assert.equal(s.detail!.fullHistory, false);
    assert.deepEqual(s.detail!.events.map((e) => e.action), ["opened"]);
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
    assert.equal(empty.state().detail, null);
    // No list read: no number and no color, never a false green.
    const none = rig({ checks: { issues: null } });
    assert.equal(controller.count(none.ctx), null);
    assert.equal(controller.level!(none.ctx), null);
  });

  it("summaryLevel: red with a broken issue open, yellow with a warning open, green otherwise", () => {
    const z = { open: 0, reopened: 0, closed: 4 };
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
    assert.equal(noFiles.unavailable!.action!.tab, "overview");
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
  it("picking an issue shows it at once, then reads its full history (read only, by itself)", async () => {
    // The fixture of one issue with its history is issue 3.
    const r = rig({ outcome: () => ({ json: fixture("issues.one.json") }) });
    await controller.handle("select", { number: 3 }, r.ctx);
    assert.deepEqual(r.runs[0].args, oneIssueArgs(FOLDER, 3));
    assert.equal(r.runs[0].auto, true);
    assert.equal(r.runs[0].ownerGo, undefined);
    const s = r.state();
    assert.equal(s.selected, 3);
    assert.equal(s.detail!.fullHistory, true);
    assert.deepEqual(s.detail!.events.map((e) => [e.action, e.actor]), [["opened", "tool"]]);
    // The same issue again needs no second read.
    await controller.handle("select", { number: 3 }, r.ctx);
    assert.equal(r.runs.length, 1);
    // A number no longer listed: the card says so, nothing runs.
    await controller.handle("select", { number: 99 }, r.ctx);
    assert.equal(r.runs.length, 1);
    assert.equal(r.state().notes.detail!.code, "gone");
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

  it("Mark Fixed: only a hand-made open issue, after the inline confirm in the detail card", async () => {
    const r = rig({ outcome: () => ({ json: { ...fixture<object>("issues-change.add.json"), action: "close" } }) });
    // An automatic issue closes by itself: the card says so and asks nothing.
    await controller.handle("close", { number: 1 }, r.ctx);
    assert.equal(r.confirms.length, 0);
    assert.equal(r.state().notes.detail!.code, "refused");
    await controller.handle("close", { number: 6 }, r.ctx);
    assert.equal(r.confirms.length, 1);
    assert.equal(r.confirms[0].action, "Mark Fixed");
    assert.equal(r.confirms[0].anchor, "detail");
    assert.equal(r.runs.length, 0, "nothing is written before the confirm click");
    await r.click();
    assert.deepEqual(r.runs[0].args, closeArgs(FOLDER, 6));
    assert.equal(r.state().notes.detail!.code, "closed");
  });

  it("a refusal from the tool is shown in the card with the tool's own line", async () => {
    const r = rig({ outcome: () => ({ ok: false, code: 1, json: fixture("issues-change.refused.json") }) });
    await controller.handle("close", { number: 6 }, r.ctx);
    await r.click();
    assert.deepEqual(r.state().notes.detail, { code: "refused", text: "This issue closes by itself when the check that found it passes." });
  });

  it("Fix in Problems opens Problems filtered to the issue; a setting opens Overview", async () => {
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
    assert.deepEqual(r.opened.pop(), ["overview", undefined]);
    // A number other than the one on screen opens nothing, but the click is still answered.
    const before = r.refreshes();
    await controller.handle("fix", { number: 3 }, r.ctx);
    assert.equal(r.opened.length, 0);
    assert.ok(r.refreshes() > before);
  });

  it("Problems' link focuses one issue once per hand-over", () => {
    const r = rig();
    controller.focus({ number: 5 }, r.ctx);
    assert.equal(r.state().selected, 5);
    assert.deepEqual(r.state().focus, { seq: 1, number: 5 });
    controller.focus({ number: "5" }, r.ctx);
    assert.equal(r.state().focus!.seq, 1, "a malformed focus is ignored");
  });

  it("every op leaves something visible: a run, a confirm bar or a redraw", async () => {
    for (const op of ["select", "sync", "add", "note", "close", "fix", "qaClose", "dismiss", "nonsense"]) {
      const r = rig();
      await controller.handle(op, { number: 999 }, r.ctx);
      assert.ok(r.runs.length + r.confirms.length + r.refreshes() > 0, op);
    }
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
    for (const action of ["list", "sync", "add", "note", "close"]) {
      assert.ok(ids.includes(`issues.${action}`), action);
    }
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
    severity: "warning", status: "open", origin: "auto", count: 1, resource: null, key: null, openedAt: "", lastSeenAt: null,
    closedAt: null, closeReason: null, ...extra,
  }) as Parameters<typeof nextStep>[0];

  it("nextStep: each source has exactly one next step, a fixed issue has none", () => {
    assert.deepEqual(nextStep(row("texts"), []), { kind: "problems", focus: { kind: "garbage", locale: "de" } });
    assert.deepEqual(nextStep(row("unused"), []), { kind: "problems", focus: { severity: "unused" } });
    assert.deepEqual(nextStep(row("saved"), []), { kind: "problems", focus: {} });
    assert.deepEqual(nextStep(row("manual", { key: "k" }), []), { kind: "problems", focus: { key: "k", locale: "de" } });
    assert.deepEqual(nextStep(row("settings"), []), { kind: "settings" });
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
    assert.deepEqual(historyOf(issue, events), [{ at: "T9", action: "note", reason: null, actor: "me" }]);
  });
});
