/*
 * Problems' Failed translations card (owner, 2026-12-13): the report for an AI made after every check, its Copy for AI,
 * Open Report, Paste Fixes and Import Fixes. The answers go through the same import as Export for AI.
 */
import * as assert from "node:assert/strict";
import { describe, it } from "node:test";

import { FailedReport, kind as failedKind, parseFailed } from "../../src/checks/kinds/failed";
import { CheckFailed } from "../../src/checks/types";
import { controller } from "../../src/screens/tabs/problems";
import { FAILED_ANCHOR, answerJson, failedHooks } from "../../src/screens/tabs/problemsFailed";
import { reviewHooks } from "../../src/screens/tabs/review";
import { overridesFromFile } from "../../src/screens/tabs/reviewModel";
import { passed, rig } from "./problemsFixtures";

/** A failed-report-result.v1 document with two saved reports, the newest made from these failures. */
function report(over: Partial<FailedReport> = {}): FailedReport {
  return {
    schema: "failed-report-result.v1", project: "my_app", generated_at: "2026-12-13T18:00:00Z", fingerprint: "sha256:new",
    counts: { items: 3, languages: 2, repeats: 1, check: 2, held: 1, removed: 1 }, unread: [],
    preview: [{ id: "f-1", language: "German", locale: "de", key: "hello", english: "Hello {name}", failed_value: "Hallo",
      why: "The translation in the file fails a check: a placeholder is missing", repeat: false }],
    saved: true,
    reports: [
      { stamp: "20261213T180000Z", generated_at: "2026-12-13T18:00:00Z", fingerprint: "sha256:new", items: 3, languages: 2,
        json: "/hub/new.json", md: "/hub/new.md" },
      { stamp: "20261212T090000Z", generated_at: "2026-12-12T09:00:00Z", fingerprint: "sha256:old", items: 5, languages: 3,
        json: "/hub/old.json", md: "/hub/old.md" },
    ],
    ...over,
  };
}

/** Run *body* with the clipboard and file hooks replaced; they are put back after. */
async function withHooks(over: Partial<typeof failedHooks>, body: () => Promise<void>): Promise<void> {
  const saved = { ...failedHooks };
  Object.assign(failedHooks, over);
  try {
    await body();
  } finally {
    Object.assign(failedHooks, saved);
  }
}

describe("failed check kind", () => {
  it("runs failed_report on the open folder after every project check, and refuses anything else", async () => {
    assert.deepEqual(failedKind.triggers, { startup: true, after: ["project"] });
    let args: string[] = [];
    const ctx = { project: { name: "my_app", folder: "/p" }, cli: async (a: string[]) => { args = a; return { json: report(), stderr: "" }; } };
    const data = await failedKind.run(ctx as never);
    assert.deepEqual(args, ["failed_report", "/p", "--json"]);
    assert.equal(data.counts.items, 3);
    assert.throws(() => parseFailed({ schema: "other" }, ""), CheckFailed);
  });
});

describe("failed translations card", () => {
  it("shows nothing to load before the first report", () => {
    const r = rig();
    assert.equal(r.state().failed?.state, "loading");
  });

  it("shows the counts, the first texts, the newest report and the earlier ones", () => {
    const r = rig({ checks: { failed: passed("failed", report()) } });
    const f = r.state().failed!;
    assert.equal(f.state, "ready");
    assert.deepEqual([f.items, f.languages, f.repeats, f.held, f.removed], [3, 2, 1, 1, 1]);
    assert.equal(f.current, true);
    assert.equal(f.latest!.items, 3);
    assert.equal(f.past.length, 1);
    assert.equal(f.preview[0].failedValue, "Hallo");
    // Open Report and the past report open through tokens.
    assert.ok(r.refs.some((x) => x.startsWith("/hub/new.md")));
    // Owner rule (2026-12-13): a report is handed to an AI by its path, so the newest page's full path is shown with
    // Copy Path. It is the only path the screen gets: the past reports and the JSON file stay tokens.
    assert.equal(f.latest!.mdPath, "/hub/new.md");
    assert.ok(!JSON.stringify({ ...f, latest: { ...f.latest, mdPath: "" } }).includes("/hub/"));
  });

  it("says the newest report is older than the failures when it was made before them", () => {
    const r = rig({ checks: { failed: passed("failed", report({ fingerprint: "sha256:changed", saved: false })) } });
    assert.equal(r.state().failed!.current, false);
  });

  it("keeps the last good report below a failure, with the log", () => {
    const r = rig({ checks: { failed: { kind: "failed", at: "2026-12-13T18:05:00Z", ok: false, data: null,
      lastGood: { at: "2026-12-13T18:00:00Z", data: report() }, error: { line: "The project cannot be read.", log: "/logs/x.log" } } } });
    const f = r.state().failed!;
    assert.equal(f.state, "failed");
    assert.equal(f.error, "The project cannot be read.");
    assert.ok(f.logRef);
    assert.equal(f.items, 3);
  });

  it("Copy for AI puts the newest page on the clipboard and says what to do next, in the card", async () => {
    const copied: string[] = [];
    await withHooks({ readText: (file) => `page of ${file}`, copy: async (text) => { copied.push(text); } }, async () => {
      const r = rig({ checks: { failed: passed("failed", report()) } });
      assert.equal(controller.anchor!("copyFailed", {}, r.ctx), FAILED_ANCHOR);
      await controller.handle("copyFailed", {}, r.ctx);
      assert.deepEqual(copied, ["page of /hub/new.md"]);
      const note = r.state().failed!.note!;
      assert.equal(note.tone, "ok");
      assert.match(note.text, /Copied the report of 3 failed texts\..*Paste Fixes/);
      // Nothing ran: copying is read only.
      assert.equal(r.runs.length, 0);
      await controller.handle("dismissFailed", {}, r.ctx);
      assert.equal(r.state().failed!.note, null);
    });
  });

  it("Copy for AI says a clipboard failure in the card, with the way around it", async () => {
    await withHooks({ readText: () => "page", copy: async () => { throw new Error("denied"); } }, async () => {
      const r = rig({ checks: { failed: passed("failed", report()) } });
      await controller.handle("copyFailed", {}, r.ctx);
      const note = r.state().failed!.note!;
      assert.equal(note.tone, "bad");
      assert.match(note.text, /denied.*Open Report/);
    });
  });

  it("Paste Fixes imports the AI's answer through the same check and write as Import Corrections", async () => {
    const saved = { ...reviewHooks };
    const written: string[] = [];
    const removed: string[] = [];
    const answer = "Here you go:\n```json\n" + JSON.stringify({ version: 1, overrides: [
      { locale: "de", key: "hello", resource: "lib/l10n/app_de.arb", from_value: "Hallo", new_value: "Hallo {name}", reason: "kept the name" },
      { locale: "fr", key: "items", resource: "lib/l10n/app_fr.arb", from_value: null, new_value: "", reason: "" }] }) + "\n```\nDone.";
    try {
      reviewHooks.pickFile = async () => { throw new Error("the picker must not open for a pasted answer"); };
      reviewHooks.readText = (file) => (file === "ANSWER.json" ? written[0] : "");
      reviewHooks.writeTemp = (_name, body) => { written.push(body); return "CORR.json"; };
      reviewHooks.removeTemp = (file) => { removed.push(file); };
      await withHooks({ paste: async () => answer, writeTemp: (body) => { written.unshift(body); return "ANSWER.json"; } }, async () => {
        const r = rig({ outcome: (req) => (req.args.includes("--dry-run")
          ? { json: { schema: "import.v1", dry_run: true, counts: { apply: 1 }, problems: [] } }
          : { json: { schema: "import.v1", dry_run: false, counts: { apply: 1 }, run_id: "import-1", problems: [] } }) });
        assert.equal(controller.anchor!("pasteFixes", {}, r.ctx), FAILED_ANCHOR);
        await controller.handle("pasteFixes", {}, r.ctx);
        assert.deepEqual(r.runs[0].args, ["import_overrides", "my_app", "CORR.json", "--origin", "ai", "--dry-run", "--json"]);
        assert.equal(r.runs[1].writesProject, true);
        // Only the answered row goes on, with its file; the row left empty is not an empty translation.
        const corrections = JSON.parse(written[1]) as { overrides: Record<string, unknown>[] };
        assert.deepEqual(corrections.overrides.map((o) => [o.key, o.resource]), [["hello", "lib/l10n/app_de.arb"]]);
      });
      assert.ok(removed.includes("CORR.json"));
    } finally {
      Object.assign(reviewHooks, saved);
    }
  });

  it("Paste Fixes says an empty clipboard or text without an answer, and runs nothing", async () => {
    for (const [text, words] of [["  ", /clipboard is empty/], ["Sorry, I cannot help.", /no answer in the report's format/]] as const) {
      await withHooks({ paste: async () => text }, async () => {
        const r = rig();
        await controller.handle("pasteFixes", {}, r.ctx);
        assert.equal(r.runs.length, 0);
        assert.match(r.state().failed!.note!.text, words);
      });
    }
  });

  it("Import Fixes from the card keeps its lines in the card", () => {
    const r = rig();
    assert.equal(controller.anchor!("importCorrections", { origin: "ai", from: "failed" }, r.ctx), FAILED_ANCHOR);
    assert.equal(controller.anchor!("importCorrections", { origin: "ai" }, r.ctx), "actions");
  });
});

describe("pasted answers", () => {
  const body = JSON.stringify({ overrides: [{ locale: "de", key: "a", from_value: null, new_value: "x", reason: "" }] });

  it("finds the corrections JSON as is, in a fenced block, or between the outer braces", () => {
    assert.equal(answerJson(body), body);
    assert.equal(answerJson("Answer:\n```json\n" + body + "\n```"), body);
    assert.equal(answerJson("Answer: " + body + " (end)"), body);
    assert.equal(answerJson("{\"no\": 1}"), null);
    assert.equal(answerJson("nothing here"), null);
  });

  it("an import file keeps each row's file and leaves out rows with no answer", () => {
    const rows = overridesFromFile("a.json", JSON.stringify({ overrides: [
      { locale: "de", key: "a", resource: "lib/l10n/app_de.arb", from_value: "x", new_value: "y", reason: "r" },
      { locale: "de", key: "b", from_value: null, new_value: "  ", reason: "" },
      { locale: "de", key: "c", from_value: null, new_value: "z", reason: "" }] }))!;
    assert.deepEqual(rows.map((r) => [r.key, r.resource]), [["a", "lib/l10n/app_de.arb"], ["c", undefined]]);
  });
});
