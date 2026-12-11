/*
 * Repair says what it can and cannot do (owner report: "Repair has never seemed to work", no logs to be found):
 * the counts by what can fix them, a visible result with that run's log for every ending, Run Update for the app's
 * files after a repair wrote, and finding logs filed in date folders.
 *
 * Isolation (repo rule 2): no process starts and no file is written; runs, checks and the file list are fakes.
 */
import * as assert from "node:assert/strict";
import * as path from "path";
import { describe, it } from "node:test";

import { AfterRunStep, ProjectCheck, RepairPreview } from "../../src/checks/types";
import { isRepairLog, logFiles, logsNewestFirst, newestLog } from "../../src/project";
import { RunOutcome, RunRequest } from "../../src/screens/runService";
import { splitCounts } from "../../src/screens/repairStatus";
import { controller, problemsFiles } from "../../src/screens/tabs/problems";
import { LATER, fixture, passed, repairsData, rig } from "./problemsFixtures";

/** One offered fix of the preview. */
function fix(key: string, locale: string, needsReview = false): RepairPreview["repairs"][number] {
  return { id: `r-${key}-${locale}`, problem_id: `p-${key}-${locale}`, kind: "restore_placeholder_name", resource: "app.arb", key, locale,
    before: "a", after: "b", highlight: { before: [], after: [] }, needs_review: needsReview, revalidated: true };
}

/** One broken text with no fix. */
function skip(key: string, locale: string, resource = "app.arb"): RepairPreview["skipped"][number] {
  return { problem_id: `p-${key}-${locale}`, reason_key: "repair.skip.no_safe_fix", resource, key, locale };
}

/** A project step that runs after translations are written. */
function step(over: Partial<AfterRunStep> = {}): AfterRunStep {
  return { name: "Update app", command: "python regen.py", irreversible: false, note: null, exit_codes: {}, enabled: true, changed: false,
    auto: false, last: null, ...over };
}

/** The after_run check with these steps. */
function steps(list: AfterRunStep[]) {
  return passed("after_run", { list: { schema: "after-run-steps.v1", project: "my_app", error: null, approved: true, log_folder: "",
    steps: list, applied: false, refused: [] }, presets: [] });
}

/** The tab with a kept store (as the host has), and every run answering `outcome`. */
function withKept(over: Parameters<typeof rig>[0] = {}) {
  const r = rig(over);
  const store = new Map<string, unknown>();
  r.ctx.kept = { get: (key: string) => store.get(key), set: (key: string, value: unknown) => { store.set(key, value); } } as typeof r.ctx.kept;
  return { ...r, store };
}

/** Run the Fix of the first fixable row with this tool answer; the selection file is a fake. */
async function fixOneRow(outcome: (request: RunRequest, id: string) => Partial<RunOutcome>) {
  const saved = { ...problemsFiles };
  let id = "";
  problemsFiles.writeTemp = (text) => { id = (JSON.parse(text) as string[])[0]; return "SELECT.json"; };
  problemsFiles.removeTemp = () => undefined;
  try {
    const r = withKept({ outcome: (request) => outcome(request, id) });
    const row = r.state().rows.find((x) => x.repair && !x.repair.needsReview)!;
    await controller.handle("fix", { ids: [row.id] }, r.ctx);
    return r;
  } finally {
    Object.assign(problemsFiles, saved);
  }
}

describe("repair: what can be fixed and what needs retranslation", () => {
  it("counts texts from the preview itself, one text once, suggestions apart", () => {
    const counts = splitCounts({
      // "a" has a safe fix and also a skipped row: the fix passes every check, so it is one fixable text.
      repairs: [fix("a", "de"), fix("b", "de", true)],
      // "c" has two problem rows and is one text; "d" in two files is two texts; a gone id names no text.
      skipped: [skip("a", "de"), skip("c", "de"), skip("c", "de"), skip("d", "fr"), skip("d", "fr", "other.arb"),
        { problem_id: "p-gone", reason_key: "repair.skip.not_found" }],
    });
    assert.deepEqual(counts, { de: { fix: 1, check: 1, retranslate: 1 }, fr: { fix: 0, check: 0, retranslate: 2 } });
  });

  // Hardening: the retranslate count used to come from the skipped rows, which named held and accepted texts the run
  // skips ("h") and left out a suggestion text the run sends ("s"). The run's own list now sets the number.
  it("counts retranslation from the run's own list when the preview carries it", () => {
    const row = (key: string, locale: string) => ({ resource: "app.arb", key, locale });
    const counts = splitCounts({
      repairs: [fix("a", "de"), fix("s", "de", true), fix("k", "de", true)],
      skipped: [skip("h", "de"), skip("d", "de")],
      retranslate: [row("s", "de"), row("d", "de")],
    });
    // "a" fixed; "s" and "d" sent by the run; "k" a suggestion the run does not send; "h" not counted at all.
    assert.deepEqual(counts, { de: { fix: 1, check: 1, retranslate: 2 } });
  });

  it("gives the Problems card the counts, and none while the preview failed", () => {
    const known = rig({ checks: { repairs: passed("repairs", { repairs: [fix("a", "de")], skipped: [skip("c", "de")], repair_error: null }) } });
    assert.deepEqual(known.state().repairs.cards[0].split, { de: { fix: 1, check: 0, retranslate: 1 } });
    const failed = rig({ checks: { repairs: passed("repairs", { repairs: [], skipped: [], repair_error: "boom" }) } });
    assert.equal(failed.state().repairs.cards[0].split, null);
  });

  it("Fix Texts writes without a model; Retranslate asks first", async () => {
    const preview = { schema: "repair.v1", repairs: [fix("a", "de")], skipped: [skip("c", "de")] };
    const outcome = (request: RunRequest) => ({ json: request.args.includes("--preview") ? preview
      : { schema: "repair-apply.v1", written: ["r-a-de"], refused: [], backup: "B/repair-1" }, log: "L.log" });
    const fixing = withKept({ outcome });
    await controller.handle("card", { id: "repairs", act: "fix" }, fixing.ctx);
    assert.deepEqual(fixing.runs.map((x) => x.args[0]), ["repair", "repair"], "preview and write, no model run");
    assert.equal(fixing.confirms.length, 0);
    const again = withKept({ outcome });
    await controller.handle("card", { id: "repairs", act: "retranslate" }, again.ctx);
    assert.equal(again.runs.length, 1, "only the preview ran before the click on the question");
    assert.equal(again.confirms[0].action, "Fix and Retranslate");
    assert.match(again.confirms[0].text, /retranslate 1 other/);
  });
});

describe("repair: every ending shows a result with that run's log", () => {
  /** The line the tab shows after the run: the Undo's line, else the notice. */
  const line = (r: ReturnType<typeof rig>) => {
    const s = r.state();
    return s.undos[0] ?? s.notice!;
  };

  it("success keeps Open Log beside Undo", async () => {
    const r = await fixOneRow((_q, id) => ({ json: { schema: "repair-apply.v1", written: [id], refused: [], backup: "B/repair-1" }, log: "L.log" }));
    assert.match(line(r).text, /^Fixes written: 1\./);
    assert.ok(line(r).logRef);
  });

  it("nothing written and nothing refused says so, with the log", async () => {
    const r = await fixOneRow(() => ({ json: { schema: "repair-apply.v1", written: [], refused: [], backup: null }, log: "L.log" }));
    assert.match(line(r).text, /^Nothing was changed\./);
    assert.ok(line(r).logRef);
  });

  it("everything refused says nothing was changed", async () => {
    const r = await fixOneRow((_q, id) => ({ ok: false, code: 1, log: "L.log",
      json: { schema: "repair-apply.v1", written: [], refused: [{ id, reason: "Stale." }], backup: null } }));
    assert.match(line(r).text, /^Nothing was changed\. Refused: 1\./);
    assert.ok(line(r).logRef);
  });

  it("a failed run and a stopped run each say so, with the log", async () => {
    const failed = await fixOneRow(() => ({ ok: false, code: 2, json: null, log: "L.log" }));
    assert.match(line(failed).text, /^The repair did not finish\./);
    assert.ok(line(failed).logRef);
    const stopped = await fixOneRow(() => ({ ok: false, code: null, reason: "cancel", json: null, log: "L.log" }));
    assert.match(line(stopped).text, /^Repair stopped/);
    assert.ok(line(stopped).logRef);
  });

  it("the card's no-op and stopped preview say nothing was changed, with the log", async () => {
    const none = withKept({ outcome: () => ({ json: { schema: "repair.v1", repairs: [], skipped: [skip("c", "de")] }, log: "L.log" }) });
    await controller.handle("card", { id: "repairs", act: "fix" }, none.ctx);
    const first = none.state().repairs.cards[0].result!;
    assert.match(first.line, /^Nothing was changed\. No rule can fix/);
    assert.ok(first.ref);
    const stopped = withKept({ outcome: () => ({ ok: false, reason: "cancel", log: "L.log" }) });
    await controller.handle("card", { id: "repairs", act: "fix" }, stopped.ctx);
    const second = stopped.state().repairs.cards[0].result!;
    assert.equal(second.line, "Repair stopped. Nothing was changed.");
    assert.ok(second.ref);
  });
});

/** The app_files check: one set copied to assets/l10n, with `pending` German texts not in the copy (0: all there). */
function appFiles(pending: number) {
  const texts = Array.from({ length: Math.min(pending, 20) }, (_v, i) => ({ key: `k${i}`, english: `E${i}`, translation: `T${i}`, app: null }));
  return passed("app_files", { schema: "app-files.v1", folder: "my_app", error: null, sets: [], pending, links: [{ resource: "app",
    translation: "lib/l10n/app_{file_tag}.arb", app: "assets/l10n/app_{file_tag}.arb", how: "found", options: [], pending,
    languages: pending ? [{ locale: "de", pending, app_missing: false, unreadable: null, texts, more: Math.max(0, pending - 20) }] : [] }] });
}

/** The app_files check of a project whose translation files are the app's files (no copy found). */
const noCopy = () => passed("app_files", { schema: "app-files.v1", folder: "my_app", error: null, sets: [], pending: 0, links: [] });

describe("repair: app files not updated", () => {
  /** A tab after a repair that wrote at `wrote`, with these project steps and this comparison. */
  const after = async (list: AfterRunStep[], over: Parameters<typeof rig>[0] = {}, files = appFiles(3)) => {
    const r = withKept({ ...over, checks: { after_run: steps(list), app_files: files, ...(over.checks || {}) } });
    r.store.set("repair.wrote:" + r.ctx.project!.folder.replace(/\\/g, "/").toLowerCase(), LATER);
    return r;
  };
  const ran = (started: string) => step({ last: { name: "Update app", status: "done", exit_code: 0, result: "Done", started,
    finished: started, seconds: 1, log: "x" } });

  it("says nothing while the app's files hold every translated text, whatever was recorded", async () => {
    assert.equal(rig({ checks: { after_run: steps([step()]), app_files: appFiles(0) } }).state().repairs.app!.update, null);
    const r = await after([step()], {}, appFiles(0));
    assert.equal(r.state().repairs.app!.update, null, "a recorded write without a text difference raises nothing");
  });

  it("warns by content, even when no repair was recorded on this PC", () => {
    const r = withKept({ checks: { after_run: steps([step()]), app_files: appFiles(3) } });
    const update = r.state().repairs.app!.update as { state: string; texts: { pending: number; folders: string[]; languages: { name: string }[] } };
    assert.equal(update.state, "needed");
    assert.equal(update.texts.pending, 3);
    assert.deepEqual(update.texts.folders, ["assets/l10n"]);
    assert.equal(update.texts.languages[0].name, "German");
  });

  it("a write by Fix does not show the old counts", async () => {
    const r = await fixOneRow((_q, id) => ({ json: { schema: "repair-apply.v1", written: [id], refused: [], backup: "B/repair-1" } }));
    r.checks.after_run = steps([step()]);
    r.checks.app_files = appFiles(1);
    const view = r.state().repairs;
    assert.equal(view.app!.update!.state, "needed");
    assert.equal(view.cards[0].split, null, "counts read before the write are not claimed");
  });

  it("offers Run Update until the texts are in the app's files, not until the step has run", async () => {
    const r = await after([step()]);
    const update = r.state().repairs.app!.update as { state: string; step: string; allowed: boolean; token: string };
    assert.deepEqual([update.state, update.step, update.allowed, update.token], ["needed", "Update app", true, "tok:appUpdate:Update app"]);
    // Hardening 2a: a resumed retranslation wrote after its recorded pause; the step ran after the pause but before
    // the resume's writes. Time said "up to date"; the content still differs, so the warning stays.
    r.checks.after_run = steps([ran("2999-01-01T00:00:00Z")]);
    assert.equal(r.state().repairs.app!.update!.state, "needed");
    r.checks.app_files = appFiles(0);
    assert.equal(r.state().repairs.app!.update, null);
  });

  it("a retranslation that failed before writing raises no warning (hardening 2b)", async () => {
    // The run is recorded as a possible write (it started), but the files did not change: nothing differs.
    const only = { schema: "repair.v1", repairs: [], skipped: [skip("c", "de")] };
    const r = withKept({ checks: { after_run: steps([step()]), app_files: appFiles(0) },
      outcome: (q) => (q.args.includes("--preview") ? { json: only } : { ok: false, code: 1 }) });
    await controller.handle("card", { id: "repairs", act: "retranslate" }, r.ctx);
    await r.click();
    assert.ok([...r.store.values()].some((v) => typeof v === "string"), "the start is on record");
    assert.equal(r.state().repairs.app!.update, null);
  });

  it("runs the first step after translation only on the click, as a project step, and reads the comparison again", async () => {
    const r = await after([step(), step({ name: "Upload", irreversible: true }), step({ name: "Check", when: "check" })],
      { outcome: () => ({ log: "R.log", json: { schema: "after-run-result.v1",
        project: "my_app", refused: [], skipped: [], runs: [{ name: "Update app", status: "done", exit_code: 0, result: "Done", started: LATER,
          finished: LATER, seconds: 2, log: "S.log" }] } }) });
    r.state();
    assert.equal(r.runs.length, 0, "drawing the card runs nothing");
    await r.clickOneClick("appUpdate:Update app");
    assert.deepEqual(r.runs[0].args, ["after_run", r.ctx.project!.folder, "run", "Update app", "--json"]);
    assert.equal((r.runs[0] as RunRequest).projectStep, true, "the automatic steps and commit do not follow it");
    assert.ok(r.requested.includes("app_files"), "the count is read again at once");
    const result = r.state().repairs.app!.result!;
    assert.equal(result.level, "ok");
    assert.ok(result.logRef);
  });

  it("a step that cannot be undone asks first", async () => {
    const r = await after([step({ irreversible: true, note: "This uploads." })]);
    const update = r.state().repairs.app!.update as { token: string | null };
    assert.equal(update.token, null);
    await controller.handle("runUpdate", null, r.ctx);
    assert.equal(r.runs.length, 0);
    assert.match(r.confirms[0].text, /^This uploads\. Run Update app now\?/);
    assert.equal(r.confirms[0].anchor, "card:repairs");
  });

  it("texts that differ with no update step are a warning pointing to Setup > Languages", async () => {
    const r = await after([step({ when: "manual" })]);
    assert.equal(r.state().repairs.app!.update!.state, "no_step");
  });

  it("with the step list unread the count is shown and the fix waits for the list", async () => {
    const r = await after([step()]);
    r.checks.after_run = null;
    const update = r.state().repairs.app!.update as { state: string; texts?: { pending: number } };
    assert.equal(update.state, "unknown");
    assert.equal(update.texts!.pending, 3);
    await controller.handle("dismissUpdate", null, r.ctx);
    assert.equal(r.store.get([...r.store.keys()][0]), LATER, "closing keeps the repair on record");
  });

  it("a project with no known copy gets a plain note after a repair, which closes", async () => {
    const r = await after([step()], {}, noCopy());
    assert.deepEqual(r.state().repairs.app!.update, { state: "no_copy" });
    await controller.handle("dismissUpdate", null, r.ctx);
    assert.equal(r.state().repairs.app!.update, null);
    assert.equal(rig({ checks: { app_files: noCopy() } }).state().repairs.app!.update, null, "no repair: nothing to say");
  });

  it("before the comparison is read after a repair, the line is neutral", async () => {
    const r = await after([step()], {}, null as never);
    r.checks.app_files = null;
    assert.deepEqual(r.state().repairs.app!.update, { state: "unknown", failed: false });
  });
});

describe("repair: which runs leave the app's files behind", () => {
  /** True once a repair write is on record. */
  const recorded = (r: ReturnType<typeof withKept>) => [...r.store.values()].some((v) => typeof v === "string");
  const preview = { schema: "repair.v1", repairs: [fix("a", "de")], skipped: [skip("c", "de")] };

  it("a Fix that was stopped or failed before answering is recorded; one that never started is not", async () => {
    for (const reason of ["cancel", "exit", "timeout"] as const) {
      const r = await fixOneRow(() => ({ ok: false, code: null, reason, json: null }));
      assert.ok(recorded(r as ReturnType<typeof withKept>), reason);
    }
    const busy = await fixOneRow(() => ({ ok: false, code: null, reason: "busy", json: null }));
    assert.ok(!recorded(busy as ReturnType<typeof withKept>));
  });

  it("the card's write is recorded when stopped or failed, not when it wrote nothing", async () => {
    const card = async (write: Partial<RunOutcome>) => {
      const r = withKept({ outcome: (q) => (q.args.includes("--preview") ? { json: preview } : write) });
      await controller.handle("card", { id: "repairs", act: "fix" }, r.ctx);
      return recorded(r);
    };
    assert.equal(await card({ ok: false, reason: "cancel" }), true);
    assert.equal(await card({ ok: false, code: 2 }), true);
    assert.equal(await card({ json: { schema: "repair-apply.v1", written: [], refused: [], backup: null } }), false);
  });

  it("the plural fix is recorded when stopped or failed, not when it was refused", async () => {
    const plurals = async (write: Partial<RunOutcome>) => {
      // The button acts only while the preview lists a plural text to fix.
      const found = { texts: 1, left: 0, files: [{ resource: "app.arb", locale: "de", texts: 1 }] };
      const r = withKept({ checks: { repairs: passed("repairs", repairsData({ plurals: found } as never)) },
        outcome: (q) => (q.args.includes("--apply") ? write : {}) });
      await controller.handle("fixPlurals", null, r.ctx);
      return recorded(r);
    };
    assert.equal(await plurals({ ok: false, reason: "cancel" }), true);
    assert.equal(await plurals({ ok: false, code: 2 }), true);
    assert.equal(await plurals({ ok: false, code: 1, json: { schema: "plural-forms-apply.v1", texts: 0, files: [], refused: "No." } }), false);
  });

  it("a retranslation is recorded unless the tool says it wrote nothing", async () => {
    // No rule fix, so the retranslation is the click's only run.
    const only = { schema: "repair.v1", repairs: [], skipped: [skip("c", "de")] };
    const retranslate = async (run: Partial<RunOutcome>) => {
      const r = withKept({ outcome: (q) => (q.args.includes("--preview") ? { json: only } : run) });
      await controller.handle("card", { id: "repairs", act: "retranslate" }, r.ctx);
      await r.click();
      assert.equal(r.runs.at(-1)!.args[0], "run");
      return recorded(r);
    };
    const skippedLanguages = { code: "languages_skipped", line: "Not translated: fr.", fix: "Correct it." };
    assert.equal(await retranslate({}), true);
    assert.equal(await retranslate({ cause: skippedLanguages }), true, "ended well, one language skipped");
    assert.equal(await retranslate({ ok: false, reason: "cancel" }), true);
    assert.equal(await retranslate({ ok: false, reason: "paused", code: 1 }), true);
    assert.equal(await retranslate({ ok: false, code: 1 }), true);
    assert.equal(await retranslate({ wroteNothing: true }), false);
    assert.equal(await retranslate({ ok: false, reason: "busy", code: null }), false);
  });

  it("nothing written because a language was skipped shows that cause with its button", async () => {
    const r = await fixOneRow(() => ({ json: { schema: "repair-apply.v1", written: [], refused: [], backup: null }, log: "L.log",
      cause: { code: "languages_skipped", line: "Not translated: de.", fix: "Correct the file.", action: { label: "Open File", tab: "languages" } } }));
    const notice = r.state().notice!;
    assert.equal(notice.text, "Nothing was changed. Not translated: de. Correct the file.");
    assert.equal(notice.tone, "warn");
    assert.deepEqual(notice.fix, { label: "Open File", tab: "languages" });
    assert.ok(notice.logRef);
  });
});

describe("repair: the card kept after a repair", () => {
  /** The tab after a repair wrote, with this project check. */
  const kept = (project: Parameters<typeof rig>[0]) => {
    const r = withKept({ ...project });
    r.store.set("repair.wrote:" + r.ctx.project!.folder.replace(/\\/g, "/").toLowerCase(), LATER);
    return r.state().repairs.cards;
  };

  it("is the last repair only when a finished check lists nothing broken, else unchecked", () => {
    const clean = fixture<ProjectCheck>("project-check.ok.json");
    clean.languages.forEach((l) => { l.broken = 0; });
    const done = kept({ checks: { project: passed("project", clean), after_run: steps([step()]) } });
    assert.equal(done.length, 1);
    assert.equal(done[0].unchecked, undefined);
    const unread = kept({ checks: { project: null, after_run: steps([step()]) } });
    assert.equal(unread.length, 1, "the app warning stays reachable");
    assert.equal(unread[0].unchecked, true);
    const failed = kept({ checks: { project: { kind: "project", at: LATER, ok: false, data: null, lastGood: null } as never,
      after_run: steps([step()]) } });
    assert.equal(failed[0].unchecked, true);
  });
});

describe("repair: finding the logs", () => {
  const files: Record<string, string[]> = {
    reports: ["20261208", "screens", "20261201_090000_saropa_translate.log"],
    [path.join("reports", "20261208")]: ["20261208_170000_saropa_translate.log", "notes.md"],
  };
  const list = (dir: string) => {
    if (!files[dir]) {
      throw new Error("no folder");
    }
    return files[dir];
  };

  it("reads the date folders too", () => {
    const found = logFiles("reports", list);
    assert.equal(newestLog(found), path.join("reports", "20261208", "20261208_170000_saropa_translate.log"));
    assert.equal(logsNewestFirst(found).length, 2);
    assert.deepEqual(logFiles("missing", list), []);
  });

  it("tells a repair log from any other by its command line", () => {
    assert.equal(isRepairLog("Writing 1 fix\ntranslate repair my_app --apply --select x --json\n"), true);
    assert.equal(isRepairLog("Fixing plural texts\r\ntranslate plural_forms my_app --apply --json\r\n"), true);
    assert.equal(isRepairLog("Translating\ntranslate run my_app --level failed\n"), false);
    assert.equal(isRepairLog("check repairs\nrepair ended"), false);
  });
});

describe("repair: review fixes", () => {
  /** The app_files check with every text in the copy, but French's app file unreadable and one set not compared. */
  const broken = () => passed("app_files", { schema: "app-files.v1", folder: "my_app", error: null, sets: [], pending: 0, links: [
    { resource: "app", translation: "lib/l10n/app_{file_tag}.arb", app: "assets/l10n/app_{file_tag}.arb", how: "found", options: [],
      pending: 0, error: null, languages: [{ locale: "fr", pending: 0, app_missing: false, unreadable: "Bad JSON.",
        file: "assets/l10n/app_fr.arb", texts: [], more: 0 }] },
    { resource: "web", translation: "web/l10n/{file_tag}.json", app: "public/{file_tag}.json", how: "found", options: [], pending: 0,
      error: { detail: "Bad JSON.", file: "web/l10n/en.json" }, languages: [] }] });

  it("carries a file that cannot be read into the card, with that file to open", () => {
    const r = rig({ checks: { after_run: steps([step()]), app_files: broken() } });
    const update = r.state().repairs.app!.update as { state: string; texts: { unreadable: { name: string; file: string; ref: string }[] } };
    assert.equal(update.state, "unreadable");
    assert.deepEqual(update.texts.unreadable.map((u) => [u.name, u.file]),
      [["French", "assets/l10n/app_fr.arb"], ["web", "web/l10n/en.json"]]);
    assert.ok(update.texts.unreadable.every((u) => u.ref));
    assert.ok(r.refs.some((x) => x.includes("app_fr.arb")));
  });

  it("an answer with a problem is unknown, not 'no copy', and closing it keeps the repair on record", async () => {
    const failed = passed("app_files", { schema: "app-files.v1", folder: "my_app", error: { detail: "Bad settings." }, sets: [], pending: 0,
      links: [] });
    const r = withKept({ checks: { after_run: steps([step()]), app_files: failed } });
    r.store.set("repair.wrote:" + r.ctx.project!.folder.replace(/\\/g, "/").toLowerCase(), LATER);
    assert.deepEqual(r.state().repairs.app!.update, { state: "unknown", failed: true });
    await controller.handle("dismissUpdate", null, r.ctx);
    assert.equal([...r.store.values()][0], LATER);
  });

  it("a preview that started before the write is old, even when it ended after it", () => {
    const counted = (startedAt: string, ok = true) => {
      const data = { repairs: [fix("a", "de")], skipped: [], repair_error: null };
      const done = "2026-11-30T14:10:00.000Z";
      const result = ok ? { ...passed("repairs", data, done), startedAt }
        : { kind: "repairs" as const, at: done, ok: false, data: null, lastGood: { at: done, startedAt, data } };
      const r = withKept({ checks: { repairs: result } });
      r.store.set("repair.wrote:" + r.ctx.project!.folder.replace(/\\/g, "/").toLowerCase(), LATER);
      return r.state().repairs.cards[0].split;
    };
    for (const ok of [true, false]) {
      assert.equal(counted("2026-11-30T14:00:00.000Z", ok), null, `started before, ok ${ok}`);
      assert.ok(counted("2026-11-30T14:06:00.000Z", ok), `started after, ok ${ok}`);
    }
  });

  it("a run list the tool could not make leaves that group uncounted", () => {
    const counts = splitCounts({ repairs: [fix("a", "de")], skipped: [skip("c", "de"), skip("d", "fr")], retranslate_error: "boom" });
    assert.deepEqual(counts, { de: { fix: 1, check: 0, retranslate: null }, fr: { fix: 0, check: 0, retranslate: null } });
  });

  /** The question Retranslate asks for this preview. */
  const asked = async (preview: Partial<RepairPreview>) => {
    const r = withKept({ outcome: () => ({ json: { schema: "repair.v1", repairs: [], skipped: [], ...preview } }) });
    await controller.handle("card", { id: "repairs", act: "retranslate" }, r.ctx);
    return r;
  };

  it("the question counts only the texts the run sends, not the suggestions it leaves", async () => {
    const row = { resource: "app.arb", key: "d", locale: "de" };
    const r = await asked({ repairs: [fix("k", "de", true)], skipped: [skip("d", "de")], retranslate: [row] });
    assert.match(r.confirms[0].text, /^Retranslate 1 wrong translation in /);
    // Only a suggestion the run does not send: there is nothing to retranslate, and the line says what to do.
    const none = await asked({ repairs: [fix("k", "de", true)], retranslate: [] });
    assert.equal(none.confirms.length, 0);
    assert.match(none.state().repairs.cards[0].result!.line, /needs your check/);
  });

  it("with the texts not counted, the question gives no number", async () => {
    const r = await asked({ skipped: [skip("d", "de")], retranslate_error: "boom" });
    assert.match(r.confirms[0].text, /^Retranslate the wrong translations in /);
    assert.equal(r.confirms[0].action, "Retranslate Texts");
  });
});
