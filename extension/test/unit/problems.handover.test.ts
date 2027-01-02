/*
 * Problems' Brief for AI Tool card (plans/non_native_fix_flow.md Decisions 5 and 6, docs/contracts/handover.v1.md):
 * the check kind that reads the plan, the controller (make, copy, check, follow-up, undo, queue) and the screen that
 * draws it in the fake DOM. Nothing runs: the fake rig answers every run with the hub's documents.
 */
import * as assert from "node:assert/strict";
import * as fs from "fs";
import * as path from "path";
import { describe, it } from "node:test";

import { HandoverData, kind as handoverKind, parsePlan, parseSaved } from "../../src/checks/kinds/handover";
import { CheckFailed } from "../../src/checks/types";
import { controller } from "../../src/screens/tabs/problems";
import { cardKey, handoverHooks } from "../../src/screens/tabs/problemsHandover";
import { FakeElement, FakeWindow, runScripts, openMore } from "./fakeDom";
import { DASHBOARD } from "./helpers";
import { passed, rig } from "./problemsFixtures";

/** The plan: two briefs (French brand names, Arabic placeholders split in two parts) and 4 texts a rule fixes. */
function data(over: Partial<HandoverData> = {}): HandoverData {
  return { plan: { schema: "handover-plan.v1", fixable_by_rule: 4, items: 52, briefs: [
    { group: "brand_names", title: "Brand names", locale: "fr", language: "French", part: 1, parts: 1, items: 12, items_in_group: 12 },
    { group: "placeholders", title: "Placeholders and markup", locale: "ar", language: "Arabic", part: 1, parts: 2, items: 40, items_in_group: 55 }] },
  saved: [], ...over };
}

const FR = cardKey("brand_names", "fr", 1);

/** One handover-make.v1 brief. */
function made(over: Record<string, unknown> = {}): Record<string, unknown> {
  return { id: "b1", group: "brand_names", title: "Brand names", locale: "fr", language: "French", part: 1, parts: 1, items: 12,
    files: [{ file: "lib/l10n/app_fr.arb", path: "/p/lib/l10n/app_fr.arb", items: 12 }], json: "/hub/b1/brief.json",
    md: "/hub/b1/brief.md", backup_run: "run-1", markdown: "# Brief\nFix these.", ...over };
}

/** A handover-result.v1 document: 12 texts, 9 fixed, 3 still open, with the hub's own warnings and actions. */
function result(over: Record<string, unknown> = {}): Record<string, unknown> {
  return { schema: "handover-result.v1", verdict: "some_open", generated_at: "2026-12-14T10:00:00Z",
    counts: { total: 12, fixed: 9, still_open: 3, other_problem: 0, untouched: 0, key_removed: 0 },
    summary: "Fixed 9 of 12. 3 still fail.", reasons: [{ state: "still_open", count: 3, text: "The brand name is still missing." }],
    items: [{ id: "p1", key: "hello", locale: "fr", file: "lib/l10n/app_fr.arb", was_kind: "brand_changed", now_kind: "brand_changed",
      from_value: "Bonjour l'outil", now_value: "Bonjour", why_now: "The brand name is missing.", state: "still_open", next: "Add the brand name." },
    { id: "p2", key: "bye", locale: "fr", file: "lib/l10n/app_fr.arb", was_kind: "brand_changed", now_kind: null, from_value: "x",
      now_value: "Saropa", why_now: "", state: "fixed", next: "" }],
    files: [{ file: "lib/l10n/app_fr.arb", path: "/p/lib/l10n/app_fr.arb", exists: true, changed: true }],
    warnings: [{ id: "other_keys_changed", file: "lib/l10n/app_fr.arb", path: "/p/lib/l10n/app_fr.arb", fix: "undo", text: "A text the brief did not list changed." }],
    undo: { available: true, run_id: "run-1", undone: false, reason: null, command: "restore my_app --run run-1 --apply" },
    next_actions: [{ id: "followup_brief", label: "x", command: "x" }, { id: "queue_for_next_run", label: "x", command: null },
      { id: "undo", label: "x", command: "x" }, { id: "open_file", label: "x", command: null, path: "/p/lib/l10n/app_fr.arb" },
      { id: "check_meaning", label: "x", command: null }],
    meaning_note: "Checks passed. They cannot confirm the meaning.", ...over };
}

/** Run *body* with the clipboard and file hooks replaced; they are put back after. */
async function withHooks(over: Partial<typeof handoverHooks>, body: () => Promise<void>): Promise<void> {
  const saved = { ...handoverHooks };
  Object.assign(handoverHooks, over);
  try {
    await body();
  } finally {
    Object.assign(handoverHooks, saved);
  }
}

/** A rig whose runs answer by the hub command they carry. */
function hubRig(answers: Record<string, (args: string[]) => Record<string, unknown>>, checks = { handover: passed("handover", data()) }) {
  return rig({ checks, outcome: (req) => {
    const verb = req.args[0] === "handover" ? `handover ${req.args[2]}` : req.args[0];
    const answer = answers[verb];
    return answer ? answer(req.args) : {};
  } });
}

describe("handover check kind", () => {
  it("reads the plan, then the saved briefs, after every project check", async () => {
    assert.deepEqual(handoverKind.triggers, { startup: true, after: ["project"] });
    const asked: string[][] = [];
    const ctx = { project: { name: "my_app", folder: "/p" }, cli: async (a: string[]) => { asked.push(a);
      return { json: a[2] === "plan" ? data().plan : { schema: "handover-list.v1", briefs: [] }, stderr: "" }; } };
    const got = await handoverKind.run(ctx as never);
    assert.deepEqual(asked, [["handover", "/p", "plan", "--json"], ["handover", "/p", "list", "--json"]]);
    assert.equal(got.plan.briefs.length, 2);
    assert.deepEqual(got.saved, []);
  });

  it("keeps the plan when only the saved list fails, and refuses anything that is not a plan", async () => {
    const ctx = { project: { name: "my_app", folder: "/p" }, cli: async (a: string[]) => {
      if (a[2] === "list") { throw new Error("no list"); }
      return { json: data().plan, stderr: "" };
    } };
    assert.equal((await handoverKind.run(ctx as never)).saved, null);
    assert.throws(() => parsePlan({ schema: "other" }, ""), CheckFailed);
    assert.equal(parseSaved({ schema: "other" }), null);
  });
});

describe("Brief for AI Tool card model", () => {
  it("is loading before the first plan and lists one plain card per brief with the progress", () => {
    assert.equal(rig().state().handover?.state, "loading");
    const r = rig({ checks: { handover: passed("handover", data()) } });
    const h = r.state().handover!;
    assert.equal(h.state, "ready");
    assert.deepEqual([h.fixable, h.items, h.total, h.done], [4, 52, 2, 0]);
    assert.deepEqual(h.cards.map((c) => [c.title, c.language, c.items, c.stage, c.part, c.parts]),
      [["Brand names", "French", 12, "plan", 1, 1], ["Placeholders and markup", "Arabic", 40, "plan", 1, 2]]);
  });

  it("keeps the last good plan beside a failure, with the log", () => {
    const r = rig({ checks: { handover: { kind: "handover", at: "t2", ok: false, data: null, lastGood: { at: "t1", data: data() },
      error: { line: "The project cannot be read.", log: "/logs/x.log" } } } });
    const h = r.state().handover!;
    assert.equal(h.cards.length, 2);
    assert.equal(h.error, "The project cannot be read.");
    assert.ok(h.logRef);
  });

  it("shows a brief saved by an earlier window on its plan card, with its last check", () => {
    const saved = { id: "old", group: "brand_names", title: "Brand names", locale: "fr", language: "French", part: 1, parts: 1, items: 12,
      generated_at: "2026-12-13T09:00:00Z", json: "/h/o.json", md: "/h/o.md", backup_run: "run-0",
      last_check: { generated_at: "2026-12-13T10:00:00Z", verdict: "some_open", counts: {}, summary: "Fixed 9 of 12." } };
    const r = rig({ checks: { handover: passed("handover", data({ saved: [saved, { ...saved, id: "older", locale: "de" }] })) } });
    const card = r.state().handover!.cards[0];
    assert.equal(card.stage, "made");
    assert.equal(card.brief!.mdPath, "/h/o.md");
    assert.equal(card.earlier!.summary, "Fixed 9 of 12.");
    // A saved brief of an address the plan no longer lists is not drawn.
    assert.equal(r.state().handover!.cards.length, 2);
  });
});

describe("Brief for AI Tool buttons", () => {
  it("Brief for AI Tool makes the brief for exactly its group, language and part, and says the backup was made", async () => {
    const r = hubRig({ "handover make": () => ({ json: { schema: "handover-make.v1", briefs: [made()] } }) });
    assert.equal(controller.anchor!("makeBrief", { card: FR }, r.ctx), "handover:" + FR);
    await controller.handle("makeBrief", { card: FR }, r.ctx);
    assert.deepEqual(r.runs[0].args, ["handover", "my_app", "make", "--group", "brand_names", "--locale", "fr", "--part", "1", "--json"]);
    // Making a brief writes the tool's own folders only, never the project.
    assert.ok(!r.runs[0].writesProject);
    const card = r.state().handover!.cards[0];
    assert.equal(card.stage, "made");
    assert.equal(card.brief!.mdPath, "/hub/b1/brief.md");
    assert.deepEqual(card.brief!.files.map((f) => [f.file, f.items]), [["lib/l10n/app_fr.arb", 12]]);
    assert.equal(card.note!.tone, "ok");
    assert.match(card.note!.text, /^Backup made\. Undo AI Edits is available/);
  });

  it("a refused make says what failed and why in its own card, with Try Again and the log, and makes no brief", async () => {
    const r = hubRig({ "handover make": () => ({ ok: false, code: 1, log: "/logs/m.log",
      json: { schema: "handover-make.v1", briefs: [], error: "The backup of app_fr.arb failed: disk full." } }) });
    await controller.handle("makeBrief", { card: FR }, r.ctx);
    const card = r.state().handover!.cards[0];
    assert.equal(card.stage, "plan");
    assert.equal(card.note!.tone, "bad");
    assert.match(card.note!.text, /The brief could not be made\. The backup of app_fr\.arb failed: disk full\. Nothing was changed\./);
    assert.deepEqual(card.note!.fix, { label: "Try Again", op: "makeBrief" });
    assert.ok(card.note!.logRef);
  });

  it("a card that left the plan says so and reads the list again instead of doing nothing", async () => {
    const r = hubRig({});
    await controller.handle("makeBrief", { card: "brand_names|de|1" }, r.ctx);
    assert.equal(r.runs.length, 0);
    assert.deepEqual(r.requested, ["handover"]);
  });

  it("Copy Brief puts the brief page on the clipboard and says to paste it into the AI coding tool", async () => {
    const copied: string[] = [];
    await withHooks({ copy: async (text) => { copied.push(text); } }, async () => {
      const r = hubRig({ "handover make": () => ({ json: { briefs: [made()] } }) });
      await controller.handle("makeBrief", { card: FR }, r.ctx);
      await controller.handle("copyBrief", { card: FR }, r.ctx);
      assert.deepEqual(copied, ["# Brief\nFix these."]);
      const note = r.state().handover!.cards[0].note!;
      assert.equal(note.tone, "ok");
      assert.match(note.text, /Copied the brief for 12 texts\. Paste it into your AI coding tool.*Check Result/);
    });
  });

  it("Copy Brief reads a saved brief's page from its file, and a refused clipboard names the file to copy from", async () => {
    await withHooks({ readText: (file) => `page of ${file}`, copy: async () => { throw new Error("denied"); } }, async () => {
      const saved = { id: "old", group: "brand_names", title: "Brand names", locale: "fr", language: "French", part: 1, parts: 1, items: 12,
        generated_at: "2026-12-13T09:00:00Z", json: "/h/o.json", md: "/h/o.md", backup_run: "run-0", last_check: null };
      const r = rig({ checks: { handover: passed("handover", data({ saved: [saved] })) } });
      await controller.handle("copyBrief", { card: FR }, r.ctx);
      const note = r.state().handover!.cards[0].note!;
      assert.equal(note.tone, "bad");
      // The card says it in plain words: no system error text (it names a code and a full path).
      assert.match(note.text, /could not be put on the clipboard.*Open Brief File/);
      assert.doesNotMatch(note.text, /denied/);
      assert.equal(note.path, "/h/o.md");
      assert.ok(note.ref);
    });
  });

  it("Copy Brief of a brief file that cannot be read names the file as the fix and prints no system error", async () => {
    await withHooks({ readText: () => { throw new Error("ENOENT: no such file or directory, open 'C:\\hub\\o.md'"); } }, async () => {
      const saved = { id: "old", group: "brand_names", title: "Brand names", locale: "fr", language: "French", part: 1, parts: 1, items: 12,
        generated_at: "2026-12-13T09:00:00Z", json: "/h/o.json", md: "/h/o.md", backup_run: "run-0", last_check: null };
      const r = rig({ checks: { handover: passed("handover", data({ saved: [saved] })) } });
      await controller.handle("copyBrief", { card: FR }, r.ctx);
      const note = r.state().handover!.cards[0].note!;
      assert.equal(note.tone, "bad");
      assert.match(note.text, /could not be read.*Open Brief File/);
      assert.doesNotMatch(note.text, /ENOENT|C:/);
      assert.equal(note.path, "/h/o.md");
      assert.ok(note.ref);
    });
  });

  it("Check Result runs check for the brief and shows the verdict, counts, reasons, items, warnings and buttons", async () => {
    const r = hubRig({ "handover make": () => ({ json: { briefs: [made()] } }), "handover check": () => ({ json: result() }) });
    await controller.handle("makeBrief", { card: FR }, r.ctx);
    await controller.handle("checkBrief", { card: FR }, r.ctx);
    assert.deepEqual(r.runs[1].args, ["handover", "my_app", "check", "--brief", "b1", "--json"]);
    const card = r.state().handover!.cards[0];
    assert.equal(card.stage, "checked");
    const res = card.result!;
    assert.equal(res.verdict, "some_open");
    assert.equal(res.summary, "Fixed 9 of 12. 3 still fail.");
    assert.deepEqual([res.counts.fixed, res.counts.total], [9, 12]);
    assert.equal(res.reasons[0].text, "The brand name is still missing.");
    assert.deepEqual(res.items.map((i) => [i.key, i.state]), [["hello", "still_open"], ["bye", "fixed"]]);
    // Every warning names the button that clears it.
    assert.deepEqual(res.warnings.map((w) => [w.id, w.fix]), [["other_keys_changed", "undo"]]);
    assert.deepEqual(res.actions.map((a) => a.id), ["followup_brief", "queue_for_next_run", "undo", "open_file", "check_meaning"]);
    assert.ok(res.actions[3].ref);
    assert.equal(res.meaningNote, "Checks passed. They cannot confirm the meaning.");
    assert.equal(card.note, null);
  });

  it("a failed check says so in its card with Try Again, and keeps the brief", async () => {
    const r = hubRig({ "handover make": () => ({ json: { briefs: [made()] } }), "handover check": () => ({ ok: false, code: 2, summary: "Unknown brief." }) });
    await controller.handle("makeBrief", { card: FR }, r.ctx);
    await controller.handle("checkBrief", { card: FR }, r.ctx);
    const card = r.state().handover!.cards[0];
    assert.equal(card.stage, "made");
    assert.equal(card.note!.tone, "bad");
    assert.deepEqual(card.note!.fix, { label: "Try Again", op: "checkBrief" });
  });

  it("the brief for the texts left is made from the brief's id, and replaces it in the same card", async () => {
    const r = hubRig({ "handover make": (args) => ({ json: { briefs: [args.includes("--from-brief") ? made({ id: "b2", items: 3 }) : made()] } }),
      "handover check": () => ({ json: result() }) });
    await controller.handle("makeBrief", { card: FR }, r.ctx);
    await controller.handle("checkBrief", { card: FR }, r.ctx);
    await controller.handle("followupBrief", { card: FR }, r.ctx);
    assert.deepEqual(r.runs[2].args, ["handover", "my_app", "make", "--from-brief", "b1", "--root-run", "run-1", "--json"]);
    const card = r.state().handover!.cards[0];
    assert.equal(card.stage, "made");
    assert.equal(card.brief!.id, "b2");
    assert.equal(r.state().handover!.cards.length, 2);
  });

  it("Undo AI Edits restores the brief's backup run, then checks again so the card says undone", async () => {
    const r = hubRig({ "handover make": () => ({ json: { briefs: [made()] } }),
      "handover check": (a) => ({ json: a.length && r.runs.some((x) => x.args[0] === "restore") ? result({ verdict: "undone", summary: "Undone.",
        undo: { available: false, undone: true, reason: "Undone.", command: null }, next_actions: [], warnings: [] }) : result() }),
      restore: () => ({ json: { schema: "restore.v1", kind: "files", files: ["lib/l10n/app_fr.arb"] } }) });
    await controller.handle("makeBrief", { card: FR }, r.ctx);
    await controller.handle("checkBrief", { card: FR }, r.ctx);
    await controller.handle("undoBrief", { card: FR }, r.ctx);
    const undo = r.runs.find((x) => x.args[0] === "restore")!;
    assert.deepEqual(undo.args, ["restore", "my_app", "--run=run-1", "--apply", "--json"]);
    assert.equal(undo.writesProject, true);
    const card = r.state().handover!.cards[0];
    assert.equal(card.result!.verdict, "undone");
    assert.equal(r.state().handover!.done, 1);
    assert.ok(r.requested.includes("project"));
  });

  it("an Undo refused because a file changed since says so with the file to open, and overwrites nothing", async () => {
    const r = hubRig({ "handover make": () => ({ json: { briefs: [made()] } }),
      restore: () => ({ json: { schema: "restore.v1", refused_reason: "changed", summary: "app_fr.arb changed since the check." } }) });
    await controller.handle("makeBrief", { card: FR }, r.ctx);
    await controller.handle("undoBrief", { card: FR }, r.ctx);
    const note = r.state().handover!.cards[0].note!;
    assert.equal(note.tone, "warn");
    assert.equal(note.text, "app_fr.arb changed since the check.");
    assert.equal(note.path, "/p/lib/l10n/app_fr.arb");
    assert.ok(note.ref);
    // The refused Undo never ran a second restore or a check.
    assert.equal(r.runs.filter((x) => x.args[0] === "restore").length, 1);
  });

  it("a second Undo from a stale window is refused as already undone, and the card re-reads so its Undo button goes away", async () => {
    // The first check still offers Undo (the window is stale); the hub's restore says the run was undone before, and the
    // check after it reports the undone state.
    const r = hubRig({ "handover make": () => ({ json: { briefs: [made()] } }),
      "handover check": () => ({ json: r.runs.some((x) => x.args[0] === "restore") ? result({ verdict: "undone", summary: "Undone.",
        undo: { available: false, undone: true, reason: "Already undone.", command: null }, next_actions: [], warnings: [] }) : result() }),
      restore: () => ({ json: { schema: "restore.v1", refused_reason: "already", summary: "This run was already undone." } }) });
    await controller.handle("makeBrief", { card: FR }, r.ctx);
    await controller.handle("checkBrief", { card: FR }, r.ctx);
    assert.ok(r.state().handover!.cards[0].result!.actions.some((a) => a.id === "undo"), "the stale card offers Undo");
    await controller.handle("undoBrief", { card: FR }, r.ctx);
    const card = r.state().handover!.cards[0];
    assert.equal(card.result!.verdict, "undone");
    assert.ok(!card.result!.actions.some((a) => a.id === "undo"), "the Undo button is gone");
    // The refusal line stays on the card (the click is answered), and the restore ran once.
    assert.equal(card.note!.text, "This run was already undone.");
    assert.equal(r.runs.filter((x) => x.args[0] === "restore").length, 1);
  });

  it("Undo AI Edits after a follow-up brief restores the FIRST brief's backup run, not the follow-up's", async () => {
    const r = hubRig({ "handover make": (args) => ({ json: { briefs: [args.includes("--from-brief") ? made({ id: "b2", items: 3, backup_run: "run-2" }) : made()] } }),
      "handover check": () => ({ json: result() }),
      restore: () => ({ json: { schema: "restore.v1", kind: "files", files: ["lib/l10n/app_fr.arb"] } }) });
    await controller.handle("makeBrief", { card: FR }, r.ctx);
    await controller.handle("checkBrief", { card: FR }, r.ctx);
    await controller.handle("followupBrief", { card: FR }, r.ctx);
    await controller.handle("undoBrief", { card: FR }, r.ctx);
    // run-1 is the backup taken before any AI edit; run-2 holds the state after round one.
    assert.deepEqual(r.runs.find((x) => x.args[0] === "restore")!.args, ["restore", "my_app", "--run=run-1", "--apply", "--json"]);
  });

  it("a brief saved after a follow-up restores the chain's root run: Undo stays offered after a reload", async () => {
    // The list names the brief's own run (run-5) and the chain's first run (root_run run-0): Undo restores run-0.
    const saved = { id: "fu", group: "brand_names", title: "Brand names", locale: "fr", language: "French", part: 1, parts: 1, items: 3,
      generated_at: "2026-12-13T09:00:00Z", json: "/h/o.json", md: "/h/o.md", backup_run: "run-5", root_run: "run-0", last_check: null };
    const r = rig({ checks: { handover: passed("handover", data({ saved: [saved] })) },
      outcome: (req) => (req.args[0] === "restore"
        ? { json: { schema: "restore.v1", kind: "files", files: ["lib/l10n/app_fr.arb"] } }
        : { json: result({ undo: { available: true, run_id: "run-0", undone: false, reason: null, command: "x" } }) }) });
    await controller.handle("checkBrief", { card: FR }, r.ctx);
    const card = r.state().handover!.cards[0];
    assert.equal(card.result!.undo.available, true, "the hub's Undo run equals the record's first run");
    assert.ok(card.result!.actions.some((a) => a.id === "undo"));
    await controller.handle("undoBrief", { card: FR }, r.ctx);
    assert.deepEqual(r.runs.find((x) => x.args[0] === "restore")!.args, ["restore", "my_app", "--run=run-0", "--apply", "--json"]);
  });

  it("a re-make passes --root-run only after the first brief was checked", async () => {
    let n = 0;
    const r = hubRig({ "handover make": () => ({ json: { briefs: [made({ id: `b${++n}`, backup_run: `run-${n}` })] } }), "handover check": () => ({ json: result() }) });
    await controller.handle("makeBrief", { card: FR }, r.ctx);
    // Never checked: nothing proves run-1 can chain, so the second make is a fresh brief.
    await controller.handle("makeBrief", { card: FR }, r.ctx);
    const makes = () => r.runs.filter((x) => x.args[2] === "make").map((x) => x.args);
    assert.ok(!makes()[1].includes("--root-run"), "an unchecked first brief is not chained");
    await controller.handle("checkBrief", { card: FR }, r.ctx);
    await controller.handle("makeBrief", { card: FR }, r.ctx);
    const third = makes()[2];
    assert.deepEqual(third.slice(third.indexOf("--root-run"), third.indexOf("--root-run") + 2), ["--root-run", "run-2"]);
  });

  it("a follow-up passes the first run it knows as --root-run beside --from-brief", async () => {
    let n = 0;
    const r = hubRig({ "handover make": () => ({ json: { briefs: [made({ id: `b${++n}`, backup_run: `run-${n}` })] } }), "handover check": () => ({ json: result() }) });
    await controller.handle("makeBrief", { card: FR }, r.ctx);
    await controller.handle("followupBrief", { card: FR }, r.ctx);
    const follow = r.runs.filter((x) => x.args[2] === "make")[1].args;
    assert.deepEqual(follow.slice(follow.indexOf("--from-brief"), follow.indexOf("--from-brief") + 4), ["--from-brief", "b1", "--root-run", "run-1"]);
  });

  it("a root run the hub no longer knows (exit 2) drops the stored first run and makes a fresh brief once, saying so", async () => {
    let n = 0;
    const r = hubRig({ "handover make": (args) => (args.includes("--root-run")
      ? { ok: false, code: 2, json: null }
      : { json: { briefs: [made({ id: `b${++n}`, backup_run: `run-new-${n}` })] } }),
    "handover check": () => ({ json: result() }) });
    // First make has no root run; check arms the record; the re-make passes it and the hub refuses it.
    await controller.handle("makeBrief", { card: FR }, r.ctx);
    await controller.handle("checkBrief", { card: FR }, r.ctx);
    await controller.handle("makeBrief", { card: FR }, r.ctx);
    const makes = r.runs.filter((x) => x.args[2] === "make").map((x) => x.args);
    assert.equal(makes.length, 3, "one refused make and exactly one retry");
    assert.ok(makes[1].includes("--root-run"));
    assert.ok(!makes[2].includes("--root-run"), "the retry is a fresh make");
    const card = r.state().handover!.cards[0];
    assert.equal(card.stage, "made", "the dropped record's old result is gone");
    assert.equal(card.note!.tone, "neutral");
    assert.match(card.note!.text, /first backup of this brief is no longer available/);
    assert.doesNotMatch(card.note!.text, /run-/);
  });

  it("a follow-up whose root run is refused (exit 2) is made once more and does not promise an Undo the hub will not offer", async () => {
    let n = 0;
    const r = hubRig({ "handover make": (args) => (args.includes("--root-run")
      ? { ok: false, code: 2, json: null }
      : { json: { briefs: [made({ id: `b${++n}`, backup_run: `run-new-${n}` })] } }),
    "handover check": () => ({ json: result() }) });
    await controller.handle("makeBrief", { card: FR }, r.ctx);
    await controller.handle("checkBrief", { card: FR }, r.ctx);
    await controller.handle("followupBrief", { card: FR }, r.ctx);
    const makes = r.runs.filter((x) => x.args[2] === "make").map((x) => x.args);
    assert.equal(makes.length, 3, "one refused follow-up and exactly one retry");
    assert.ok(makes[2].includes("--from-brief") && !makes[2].includes("--root-run"));
    const note = r.state().handover!.cards[0].note!;
    assert.equal(note.tone, "neutral");
    assert.match(note.text, /first backup of this brief is no longer available/);
    // The hub offers no Undo for this follow-up (its chain root is gone), so the line must not say Undo takes edits back.
    assert.doesNotMatch(note.text, /will take back/);
    assert.doesNotMatch(note.text, /run-/);
  });

  it("a refused Undo of a brief saved before a window reload still names a clickable file to open", async () => {
    const saved = { id: "old", group: "brand_names", title: "Brand names", locale: "fr", language: "French", part: 1, parts: 1, items: 12,
      generated_at: "2026-12-13T09:00:00Z", json: "/h/o.json", md: "/h/o.md", backup_run: "run-0", last_check: null };
    // The reloaded record has no files; the restore answer names the one that changed.
    const r = rig({ checks: { handover: passed("handover", data({ saved: [saved] })) },
      outcome: () => ({ json: { schema: "restore.v1", refused_reason: "changed", summary: "app_fr.arb changed since the check.",
        files: [{ path: "/p/lib/l10n/app_fr.arb" }] } }) });
    await controller.handle("undoBrief", { card: FR }, r.ctx);
    const note = r.state().handover!.cards[0].note!;
    assert.equal(note.tone, "warn");
    assert.equal(note.path, "/p/lib/l10n/app_fr.arb");
    assert.ok(note.ref);
  });

  it("Queue for Next Run marks only the texts that are not fixed and never starts a run", async () => {
    const written: string[] = [];
    await withHooks({ writeTemp: (body) => { written.push(body); return "SEL.json"; }, removeTemp: () => undefined }, async () => {
      const r = hubRig({ "handover make": () => ({ json: { briefs: [made()] } }), "handover check": () => ({ json: result() }), levels: () => ({}) });
      await controller.handle("makeBrief", { card: FR }, r.ctx);
      await controller.handle("checkBrief", { card: FR }, r.ctx);
      await controller.handle("queueBrief", { card: FR }, r.ctx);
      const queue = r.runs[2];
      assert.deepEqual(queue.args.slice(0, 3), ["levels", "queue", "my_app"]);
      assert.ok(!queue.args.includes("run"));
      assert.deepEqual(JSON.parse(written[0]), [{ resource: "lib/l10n/app_fr.arb", key: "hello", locale: "fr" }]);
      const note = r.state().handover!.cards[0].note!;
      assert.equal(note.tone, "ok");
      assert.match(note.text, /1 text is marked for the next translation run\. Nothing was translated\./);
    });
  });

  it("Check Meaning with Model asks the usual question for the brief's language and runs nothing itself", async () => {
    const r = hubRig({ "handover make": () => ({ json: { briefs: [made()] } }) });
    await controller.handle("makeBrief", { card: FR }, r.ctx);
    await controller.handle("meaningBrief", { card: FR }, r.ctx);
    assert.equal(r.runs.length, 1);
    assert.equal(r.confirms.length, 1);
    assert.match(r.confirms[0].text, /needs your go-ahead each time/);
  });

  it("closing a card's line clears it", async () => {
    const r = hubRig({ "handover make": () => ({ json: { briefs: [made()] } }) });
    await controller.handle("makeBrief", { card: FR }, r.ctx);
    await controller.handle("dismissBrief", { card: FR }, r.ctx);
    assert.equal(r.state().handover!.cards[0].note, null);
  });
});

// ---- the screen -----------------------------------------------------------------------------------

/** Every screen string fragment, merged as the extension merges them. */
function strings(): Record<string, string> {
  const dir = path.join(DASHBOARD, "strings");
  return Object.assign({}, ...fs.readdirSync(dir).filter((f) => f.endsWith(".en.json"))
    .map((f) => JSON.parse(fs.readFileSync(path.join(dir, f), "utf8"))));
}

/** A loaded Problems screen. */
function screen() {
  const win = new FakeWindow();
  win.useFakeTimers();
  const doc = win.document;
  doc.documentElement.setAttribute("lang", "en");
  const root = doc.createElement("div");
  root.setAttribute("id", "screen");
  doc.body.appendChild(root);
  const posted: Record<string, unknown>[] = [];
  win.acquireVsCodeApi = () => ({ postMessage: (m: unknown) => { posted.push(JSON.parse(JSON.stringify(m))); },
    getState: () => undefined, setState: () => undefined });
  const html = fs.readFileSync(path.join(DASHBOARD, "screens.html"), "utf8");
  runScripts(win, Array.from(html.matchAll(/<script src="([^"]+)"><\/script>/g)).map((m) => path.join(DASHBOARD, m[1])));
  win.advance(0);
  const send = (msg: Record<string, unknown>) => win.emit("message", JSON.parse(JSON.stringify(msg)));
  send({ type: "init", section: "audit", active: "problems", dev: false, features: { translation: true, options: {} }, strings: strings(),
    tabs: [{ id: "problems", label: "Problems", count: 9 }],
    frame: { project: { name: "my_app", folder: "D:\\my_app" }, checkedAt: null, rechecking: null, run: null, tabs: [] } });
  let version = 0;
  const panel = () => root.findAll((el) => el.getAttribute("role") === "tabpanel" && el.getAttribute("data-tab") === "problems")[0];
  return { posted, panel, show(state: unknown) { version += 1; send({ type: "tab", tab: "problems", version, state: { ...(state as object), confirm: null } }); },
    ops: () => posted.filter((m) => m.type === "op") };
}

function shown(el: FakeElement): boolean {
  let at: FakeElement | null = el;
  while (at) {
    if (at.hidden) { return false; }
    at = at.parentNode;
  }
  return true;
}

function buttons(node: FakeElement, label: string): FakeElement[] {
  const all = () => node.findAll((el) => el.tagName === "button" && el.textContent === label && shown(el));
  const now = all();
  // Not on the page: it can be in a part the screen's menu opens.
  return now.length || !openMore(node) ? now : all();
}

describe("Brief for AI Tool screen", () => {
  it("draws a plain card per brief with the group, the language, the count and one Brief for AI Tool button each", () => {
    const s = screen();
    s.show(rig({ checks: { handover: passed("handover", data()) } }).state());
    const card = s.panel().findAll((el) => el.classList.contains("pr-brief-fold"))[0];
    assert.ok(card, "the card is drawn");
    assert.match(card.textContent, /Brand names/);
    assert.match(card.textContent, /in French, 12 texts/);
    assert.match(card.textContent, /part 1 of 2/);
    assert.match(card.textContent, /0 of 2 briefs fixed/);
    assert.match(card.textContent, /4 more texts can be fixed by a rule/);
    const make = buttons(card, "Brief for AI Tool");
    assert.equal(make.length, 2);
    make[0].click();
    assert.deepEqual(s.ops().map((m) => [m.op, m.args]), [["makeBrief", { card: FR }]]);
    // Each card has its own slot for the run bar, the question and the result.
    assert.equal(card.findAll((el) => String(el.getAttribute("data-anchor")).startsWith("handover:")).length, 2);
  });

  it("is not drawn while the plan lists no brief and nothing failed", () => {
    const s = screen();
    const empty = data(); empty.plan.briefs = [];
    s.show(rig({ checks: { handover: passed("handover", empty) } }).state());
    assert.equal(s.panel().findAll((el) => el.classList.contains("pr-brief-fold")).length, 0);
  });

  it("shows the made brief with Copy Brief, Open Brief File, its whole path and the paste sentence", async () => {
    const r = hubRig({ "handover make": () => ({ json: { briefs: [made()] } }) });
    await controller.handle("makeBrief", { card: FR }, r.ctx);
    const s = screen();
    s.show(r.state());
    const card = s.panel().findAll((el) => el.classList.contains("pr-brief-fold"))[0];
    assert.match(card.textContent, /Paste the brief into your AI coding tool/);
    assert.match(card.textContent, /\/hub\/b1\/brief\.md/);
    assert.match(card.textContent, /Backup made\. Undo AI Edits is available/);
    buttons(card, "Copy Brief")[0].click();
    buttons(card, "Check Result")[0].click();
    buttons(card, "Open Brief File")[0].click();
    assert.deepEqual(s.ops().map((m) => m.op), ["copyBrief", "checkBrief"]);
    assert.ok(s.posted.some((m) => m.type === "openRef"));
    // The close button of the line sends the card's own dismiss.
    assert.equal(buttons(card, "Brief for AI Tool").length, 1);
  });

  it("draws the checked result: verdict, counts, reasons, the warning with its fix button, and the hub's buttons", async () => {
    const r = hubRig({ "handover make": () => ({ json: { briefs: [made()] } }), "handover check": () => ({ json: result() }) });
    await controller.handle("makeBrief", { card: FR }, r.ctx);
    await controller.handle("checkBrief", { card: FR }, r.ctx);
    const s = screen();
    s.show(r.state());
    const card = s.panel().findAll((el) => el.classList.contains("pr-brief-fold"))[0];
    assert.match(card.textContent, /Fixed 9 of 12\. 3 still fail\./);
    // The verdict says both numbers, so the counts line does not say them again.
    assert.doesNotMatch(card.textContent, /Still open: 3/);
    assert.match(card.textContent, /The brand name is still missing\./);
    assert.match(card.textContent, /A text the brief did not list changed\./);
    assert.match(card.textContent, /Checks passed\. They cannot confirm the meaning\./);
    // The warning's fix (Undo AI Edits) and the others the hub named, one button each.
    ["Brief for the 3 Texts Left", "Finish", "Undo AI Edits", "Check Meaning with Model"].forEach((label) => {
      assert.ok(buttons(card, label).length >= 1, label);
    });
    buttons(card, "Brief for the 3 Texts Left")[0].click();
    buttons(card, "Undo AI Edits")[0].click();
    buttons(card, "Check Meaning with Model")[0].click();
    assert.deepEqual(s.ops().map((m) => m.op), ["followupBrief", "undoBrief", "meaningBrief"]);
    s.ops().forEach((m) => assert.deepEqual(m.args, { card: FR }));
  });

  /** A result with one file_missing warning whose fix is `fix`, with `actions` as the hub's next_actions. */
  function missingFile(fix: string, actions: Record<string, unknown>[]): Record<string, unknown> {
    return result({ warnings: [{ id: "file_missing", file: "lib/l10n/app_fr.arb", path: "/p/lib/l10n", fix, text: "A language file of the brief was deleted." }],
      next_actions: actions, undo: { available: false, run_id: null, undone: false, reason: null, command: null } });
  }

  it("a file_missing warning with fix open_folder shows an Open Folder button that opens the folder", async () => {
    const r = hubRig({ "handover make": () => ({ json: { briefs: [made()] } }),
      "handover check": () => ({ json: missingFile("open_folder", [{ id: "open_folder", label: "x", command: null, path: "/p/lib/l10n" }]) }) });
    await controller.handle("makeBrief", { card: FR }, r.ctx);
    await controller.handle("checkBrief", { card: FR }, r.ctx);
    // The model keeps the action instead of dropping an id it did not know.
    assert.deepEqual(r.state().handover!.cards[0].result!.actions.map((a) => [a.id, a.path]), [["open_folder", "/p/lib/l10n"]]);
    const s = screen();
    s.show(r.state());
    const card = s.panel().findAll((el) => el.classList.contains("pr-brief-fold"))[0];
    assert.match(card.textContent, /A language file of the brief was deleted\./);
    // One button, in the warning's line; the action list below does not draw it a second time.
    const open = buttons(card, "Open Folder");
    assert.equal(open.length, 1);
    assert.doesNotMatch(card.textContent, /No button can clear this/);
    const before = s.posted.filter((m) => m.type === "openRef").length;
    open[0].click();
    assert.equal(s.posted.filter((m) => m.type === "openRef").length, before + 1);
  });

  /** A result whose Undo is withheld for `code`, with the hub's backup-folder warning (open_folder) beside it. */
  function withheld(code: string, text: string): Record<string, unknown> {
    return result({ warnings: [{ id: "undo_record", file: "", path: "/b/my_app/run-1", fix: "open_folder", text: "The copies are kept in this folder." }],
      next_actions: [{ id: "open_folder", label: "x", command: null, path: "/b/my_app/run-1" }],
      undo: { available: false, run_id: "run-1", undone: false, reason: text, reason_code: code, command: null } });
  }

  /** The line of the card that holds `text`, with the buttons drawn in it. */
  function lineWith(card: FakeElement, text: string): FakeElement {
    return card.findAll((el) => el.classList.contains("pr-line") && el.textContent.includes(text))[0];
  }

  it("chain_unchecked keeps Check Result beside its reason although the folder warning has its own fix; other reasons do not get it", async () => {
    for (const [code, expectCheck] of [["chain_unchecked", true], ["chain_gone", false]] as const) {
      const reason = `Undo AI Edits is off (${code}).`;
      const r = hubRig({ "handover make": () => ({ json: { briefs: [made()] } }), "handover check": () => ({ json: withheld(code, reason) }) });
      await controller.handle("makeBrief", { card: FR }, r.ctx);
      await controller.handle("checkBrief", { card: FR }, r.ctx);
      const s = screen();
      s.show(r.state());
      const card = s.panel().findAll((el) => el.classList.contains("pr-brief-fold"))[0];
      const line = lineWith(card, reason);
      assert.ok(line, code);
      assert.equal(buttons(line, "Check Result").length, expectCheck ? 1 : 0, code);
      // The warning keeps its folder fix in every case (one Open Folder button, none repeated below).
      assert.equal(buttons(card, "Open Folder").length, 1, code);
      if (expectCheck) {
        buttons(line, "Check Result")[0].click();
        assert.deepEqual(s.ops().map((m) => m.op), ["checkBrief"]);
      }
    }
  });

  it("an open_folder warning still gets its button when the hub listed no action for it", async () => {
    const r = hubRig({ "handover make": () => ({ json: { briefs: [made()] } }), "handover check": () => ({ json: missingFile("open_folder", []) }) });
    await controller.handle("makeBrief", { card: FR }, r.ctx);
    await controller.handle("checkBrief", { card: FR }, r.ctx);
    const s = screen();
    s.show(r.state());
    const card = s.panel().findAll((el) => el.classList.contains("pr-brief-fold"))[0];
    assert.equal(buttons(card, "Open Folder").length, 1);
  });

  it("a warning whose fix id is not offered says what to do in plain words instead of vanishing", async () => {
    // Both an id this screen has never heard of and a known id the hub did not list as an action.
    for (const fix of ["rename_the_moon", "undo"]) {
      const r = hubRig({ "handover make": () => ({ json: { briefs: [made()] } }),
        "handover check": () => ({ json: missingFile(fix, [{ id: "rename_the_moon", label: "x", command: null }]) }) });
      await controller.handle("makeBrief", { card: FR }, r.ctx);
      await controller.handle("checkBrief", { card: FR }, r.ctx);
      // The unknown action id is dropped by the model; the warning keeps its text and its fix id.
      assert.deepEqual(r.state().handover!.cards[0].result!.actions, []);
      const s = screen();
      s.show(r.state());
      const card = s.panel().findAll((el) => el.classList.contains("pr-brief-fold"))[0];
      assert.match(card.textContent, /A language file of the brief was deleted\./, fix);
      assert.match(card.textContent, /No button can clear this\. Look at what is named above, correct it by hand, then press Check Result\./, fix);
    }
  });

  it("draws an error line in the card with its fix button, the log and a clickable path", async () => {
    const r = hubRig({ "handover make": () => ({ json: { briefs: [made()] } }) });
    await withHooks({ copy: async () => { throw new Error("denied"); } }, async () => {
      await controller.handle("makeBrief", { card: FR }, r.ctx);
      await controller.handle("copyBrief", { card: FR }, r.ctx);
    });
    const s = screen();
    s.show(r.state());
    const card = s.panel().findAll((el) => el.classList.contains("pr-brief-fold"))[0];
    assert.match(card.textContent, /could not be put on the clipboard\. Another program/);
    assert.doesNotMatch(card.textContent, /denied/);
    assert.ok(buttons(card, "Open File").length >= 1);
    assert.ok(buttons(card, "Copy Path").length >= 1);
  });
});
