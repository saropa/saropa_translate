/*
 * Setup > Engines, unused Ollama files (enginesBlobs.ts): the scan, the two-step question, the confirmed
 * change, ignore and "use this folder". The CLI and the run service are fakes: no process starts and no
 * file is touched. Checked here: Delete and Move ask first with the size said once, the confirming click runs
 * exactly what was shown, the store in use never gets whole-folder actions, a model removal needs the owner
 * go-ahead flag only from a click, and every outcome stays in the part.
 */
import * as assert from "node:assert/strict";
import { describe, it } from "node:test";

import { RunOutcome, RunRequest } from "../../src/screens/runService";
import { TabContext } from "../../src/screens/tab";
import { BlobsScan, BlobsView, SURE_KEY, blobsView, handleBlobsOp, isBlobsPending, runBlobsPending } from "../../src/screens/tabs/enginesBlobs";
import { t } from "./helpers";

const ACTIVE = "F:\\Ollama";
const STRAY = "D:\\OllamaModels";

/** The Recycle Bin has room: Delete goes there. */
const BIN = { mode: "trash" as const, reason: "", free_bytes: 50_000_000_000 };

/** A scan with unused blobs in the active store, one stray store and one unused model. */
function scan(over: Partial<BlobsScan> = {}): BlobsScan {
  return {
    store: ACTIVE,
    orphans: [{ name: `sha256-${"a".repeat(64)}`, bytes: 4_900_000_000, age_days: 40 }, { name: `sha256-${"b".repeat(64)}`, bytes: 4_400_000_000, age_days: 12 }],
    orphan_count: 2, orphan_bytes: 9_300_000_000, partial_count: 0, unreadable: [], blocked: "",
    stores: [
      { path: ACTIVE, drive: "F:", bytes: 11_800_000_000, blob_count: 14, active: true, holds_program: false, in_project: false, trash: BIN },
      { path: STRAY, drive: "D:", where: { kind: "drive", name: "D:" }, created: "2026-03-04", updated: "2026-11-20", bytes: 4_700_000_000, blob_count: 5, active: false, holds_program: false, in_project: false, trash: BIN },
    ],
    trash: BIN,
    search_cut: false, configured_folder: null, unused_models: [{ tag: "old:1b", bytes: 1_000_000_000 }], ...over,
  };
}

/** A fake context whose runs answer from `answer(args)`; it records runs and issues tokens like the host. */
function harness(answer: (args: string[]) => Partial<RunOutcome>, picked: string | null = "E:\\kept") {
  const runs: Omit<RunRequest, "tab" | "click">[] = [];
  const checks: string[] = [];
  const ctx = {
    t, tab: "engines", project: null, dev: false, translation: true, option: () => false, check: () => null,
    requestCheck: (kind: string) => { checks.push(kind); },
    run: async (request: Omit<RunRequest, "tab" | "click">) => {
      runs.push(request);
      return { ok: true, code: 0, reason: "exit", json: null, log: null, summary: "done", ...answer(request.args) } as RunOutcome;
    },
    askConfirm: () => "c", confirmData: () => null, clicked: true, ref: (f: string) => `ref:${f}`, refresh: () => undefined,
    memory: {} as Record<string, unknown>,
    oneClick: (key: string, data: unknown) => `tok:${key}:${JSON.stringify(data)}`,
    pickFile: async () => picked,
  } as unknown as TabContext;
  return { ctx, runs, checks };
}

/** Scan through the op, as a click does. */
async function scanned(h: ReturnType<typeof harness>): Promise<BlobsView> {
  await handleBlobsOp("blobsScan", null, h.ctx);
  return blobsView(h.ctx);
}

const SCAN_ARGS = ["engines", "blobs", "--scan", "--format", "json"];
const scanAnswer = (over: Partial<BlobsScan> = {}) => (args: string[]) => (args.join(" ") === SCAN_ARGS.join(" ") ? { json: scan(over) } : {});

describe("unused Ollama files", () => {
  it("scans on one click and lists the count and size once, with each store once", async () => {
    const h = harness(scanAnswer());
    const v = await scanned(h);
    assert.deepEqual(h.runs[0].args, SCAN_ARGS);
    assert.equal(h.runs[0].resultInTab, true);
    assert.deepEqual(v.result?.unused?.say, { key: "engines.blobs.unused", params: { count: 2, size: "9.3 GB" } });
    assert.equal(v.result?.unused?.items[0].sizeText, "4.9 GB");
    assert.equal(v.result?.stores.length, 2);
    assert.equal(v.ask, null);
  });

  it("carries the before-you-delete facts once per file, largest first, and says nothing it does not know", async () => {
    const small = { name: `sha256-${"c".repeat(64)}`, bytes: 1_000_000_000, age_days: 3 };
    const known = { name: `sha256-${"a".repeat(64)}`, bytes: 4_900_000_000, age_days: 40, modified: "2026-10-22", model: "qwen3:8b", model_date: "2026-09-01", last_used: "2026-10-20" };
    const v = await scanned(harness(scanAnswer({ orphans: [small, known], orphan_count: 2 })));
    const [first, second] = v.result!.unused!.items;
    assert.deepEqual([first.sizeText, first.model, first.modelDate, first.lastUsed, first.modified], ["4.9 GB", "qwen3:8b", "2026-09-01", "2026-10-20", "2026-10-22"]);
    // A file with no origin and no log line has nulls (the screen says "Origin unknown"), not invented values.
    assert.deepEqual([second.sizeText, second.model, second.lastUsed, second.modified], ["1.0 GB", null, null, null]);
  });

  it("gives the store in use no whole-folder actions and a stray store move, delete, ignore and use", async () => {
    const v = await scanned(harness(scanAnswer()));
    const [active, stray] = v.result!.stores;
    assert.deepEqual(active.actions, []);
    assert.deepEqual(stray.actions.map((a) => a.label), ["engines.blobs.store_move", "engines.blobs.store_delete", "engines.blobs.ignore", "engines.blobs.use"]);
    assert.deepEqual(v.result!.actions.map((a) => a.label), ["engines.blobs.delete", "engines.blobs.move", "engines.blobs.keep"]);
  });

  it("asks before deleting, with the size once and a token, and runs nothing yet", async () => {
    const h = harness(scanAnswer());
    await scanned(h);
    await handleBlobsOp("blobsAsk", { kind: "delete" }, h.ctx);
    const v = blobsView(h.ctx);
    // The clicked Delete itself becomes the confirm button; no separate question block exists.
    const armed = v.result!.actions.find((a) => a.armed)!;
    assert.equal(armed.label, SURE_KEY);
    assert.ok(armed.token);
    assert.deepEqual(v.result!.actions.map((a) => a.label), [SURE_KEY, "engines.blobs.move", "engines.blobs.keep"]);
    assert.equal(h.runs.length, 1);
  });

  it("runs the delete from the confirming click with no owner go-ahead, then says what was freed", async () => {
    const h = harness((args) => (args.includes("--delete") ? { json: { summary: "Freed 9.3 GB: 2 unused files deleted." } } : scanAnswer()(args)));
    await scanned(h);
    await handleBlobsOp("blobsAsk", { kind: "delete" }, h.ctx);
    await runBlobsPending({ kind: "blobs", ask: { what: "delete", path: null, dest: null } }, h.ctx);
    const run = h.runs[1];
    assert.deepEqual(run.args, ["engines", "blobs", "--delete", "--format", "json"]);
    assert.equal(run.ownerGo, false);
    const v = blobsView(h.ctx);
    assert.equal(v.outcome?.text, "Freed 9.3 GB: 2 unused files deleted.");
    assert.equal(v.result, null);
    assert.deepEqual(h.checks, ["engines"]);
  });

  it("says Delete would be permanent when the Recycle Bin cannot take it, offers Move, and sends --permanent only then", async () => {
    const full = { mode: "permanent" as const, reason: "too_big", free_bytes: 1_000_000_000 };
    const h = harness((args) => (args.includes("--delete") ? { json: { summary: "Deleted permanently." } } : scanAnswer({ trash: full })(args)));
    await scanned(h);
    await handleBlobsOp("blobsAsk", { kind: "delete" }, h.ctx);
    const ask = blobsView(h.ctx).ask!;
    assert.deepEqual(ask.say, { key: "engines.blobs.ask_delete_permanent.too_big", params: { size: "9.3 GB" } });
    await runBlobsPending({ kind: "blobs", ask: { what: "delete", path: null, dest: null, permanent: true, reason: "too_big" } }, h.ctx);
    assert.deepEqual(h.runs[1].args, ["engines", "blobs", "--delete", "--permanent", "--format", "json"]);
    // A scan that carries no plan at all is treated as permanent too (unknown), never as a bin that has room.
    const bare = harness(scanAnswer({ trash: undefined }));
    await scanned(bare);
    await handleBlobsOp("blobsAsk", { kind: "delete" }, bare.ctx);
    assert.equal((blobsView(bare.ctx).ask!.say!.key), "engines.blobs.ask_delete_permanent.unknown");
  });

  it("a confirm op without a click token changes nothing", async () => {
    const h = harness(scanAnswer());
    await scanned(h);
    await handleBlobsOp("blobsAsk", { kind: "delete" }, h.ctx);
    await handleBlobsOp("blobsDo", null, h.ctx);
    assert.equal(h.runs.length, 1);
    assert.ok(blobsView(h.ctx).ask);
  });

  it("moves to the folder picked, asks with that folder, and a cancelled picker asks nothing", async () => {
    const h = harness(scanAnswer());
    await scanned(h);
    await handleBlobsOp("blobsAsk", { kind: "move" }, h.ctx);
    assert.deepEqual(blobsView(h.ctx).ask?.say, { key: "engines.blobs.ask_move", params: { size: "9.3 GB", folder: "E:\\kept" } });
    const none = harness(scanAnswer(), null);
    await scanned(none);
    await handleBlobsOp("blobsAsk", { kind: "move" }, none.ctx);
    assert.equal(blobsView(none.ctx).ask, null);
  });

  it("acts on a stray store with --store, and refuses a path the scan did not list", async () => {
    const h = harness((args) => (args.includes("--delete") ? { json: { summary: "Freed 4.7 GB" } } : scanAnswer()(args)));
    await scanned(h);
    await handleBlobsOp("blobsAsk", { kind: "delete", path: STRAY }, h.ctx);
    // The armed button is the stray store's own Delete; it reads the confirm label and carries the token.
    const row = blobsView(h.ctx).result!.stores[1];
    assert.deepEqual(row.actions.map((a) => a.label), ["engines.blobs.store_move", SURE_KEY, "engines.blobs.ignore", "engines.blobs.use"]);
    assert.ok(row.actions[1].token);
    await handleBlobsOp("blobsAsk", { kind: "delete", path: "C:\\Windows" }, h.ctx);
    assert.equal(blobsView(h.ctx).ask, null);
    await runBlobsPending({ kind: "blobs", ask: { what: "delete", path: "C:\\Windows", dest: null } }, h.ctx);
    assert.equal(h.runs.length, 1);
    await runBlobsPending({ kind: "blobs", ask: { what: "delete", path: STRAY, dest: null } }, h.ctx);
    assert.deepEqual(h.runs[1].args, ["engines", "blobs", "--delete", "--store", STRAY, "--format", "json"]);
  });

  it("removes an unused model with the existing remove command and the owner go-ahead flag", async () => {
    const h = harness(scanAnswer());
    await scanned(h);
    await handleBlobsOp("blobsAsk", { kind: "model", tag: "old:1b" }, h.ctx);
    assert.equal(blobsView(h.ctx).result!.models[0].remove.label, SURE_KEY);
    await runBlobsPending({ kind: "blobs", ask: { what: "model", tag: "old:1b" } }, h.ctx);
    assert.deepEqual(h.runs[1].args, ["engines", "remove", "old:1b", "--format", "json"]);
    assert.equal(h.runs[1].ownerGo, true);
    assert.deepEqual(blobsView(h.ctx).result?.models, []);
  });

  it("hides an ignored store after the tool remembers it", async () => {
    const h = harness(scanAnswer());
    await scanned(h);
    // A stray Ignore without the first click runs nothing.
    await handleBlobsOp("blobsIgnore", { path: STRAY }, h.ctx);
    assert.equal(h.runs.length, 1);
    await handleBlobsOp("blobsAsk", { kind: "ignore", path: STRAY }, h.ctx);
    assert.equal(blobsView(h.ctx).result!.stores[1].actions[2].label, SURE_KEY);
    await handleBlobsOp("blobsIgnore", { path: STRAY }, h.ctx);
    assert.deepEqual(h.runs[1].args, ["engines", "blobs", "--ignore", STRAY, "--format", "json"]);
    assert.deepEqual(blobsView(h.ctx).result?.stores.map((s) => s.path), [ACTIVE]);
  });

  it("records the chosen folder and shows the steps and the command to copy", async () => {
    const steps = ["Set it.", "Move models.", "Restart Ollama."];
    const h = harness((args) => (args.includes("--use") ? { json: { folder: STRAY, steps, command: `setx OLLAMA_MODELS "${STRAY}"` } } : scanAnswer()(args)));
    await scanned(h);
    await handleBlobsOp("blobsAsk", { kind: "use", path: STRAY }, h.ctx);
    await handleBlobsOp("blobsUse", { path: STRAY }, h.ctx);
    const v = blobsView(h.ctx);
    assert.deepEqual(v.use, { folder: STRAY, steps, command: `setx OLLAMA_MODELS "${STRAY}"` });
    assert.equal(v.result?.stores[1].chosen, true);
    assert.ok(h.runs.every((r) => !r.ownerGo));
    // Setup > Settings reads the same saved folder, so it is re-checked and shows the one value (B61).
    assert.ok(h.checks.includes("settings"));
  });

  it("offers no Delete or Move while a download may be running, and says why", async () => {
    const v = await scanned(harness(scanAnswer({ blocked: "partial", partial_count: 1 })));
    assert.deepEqual(v.result?.actions.map((a) => a.label), ["engines.blobs.keep"]);
    assert.equal(v.result?.blocked?.key, "engines.blobs.blocked.partial");
    assert.equal(v.level, "attention");
  });

  it("keeps a failure in the part with its log, and Cancel and Keep leave everything unchanged", async () => {
    const h = harness((args) => (args.includes("--delete") ? { ok: false, code: 2, summary: "Nothing was changed: a download may be running.", log: "L.log" } : scanAnswer()(args)));
    await scanned(h);
    await handleBlobsOp("blobsAsk", { kind: "delete" }, h.ctx);
    await handleBlobsOp("blobsCancel", null, h.ctx);
    assert.equal(blobsView(h.ctx).ask, null);
    await runBlobsPending({ kind: "blobs", ask: { what: "delete", path: null, dest: null } }, h.ctx);
    const v = blobsView(h.ctx);
    assert.deepEqual(v.outcome, { text: "Nothing was changed: a download may be running.", ok: false, logRef: "ref:L.log" });
    assert.ok(v.result, "the list stays after a refusal");
    await handleBlobsOp("blobsKeep", null, h.ctx);
    assert.equal(blobsView(h.ctx).result, null);
    assert.equal(h.runs.length, 2);
  });

  it("another button or Cancel puts the armed label back, and a row carries its dates and disk", async () => {
    const h = harness(scanAnswer());
    await scanned(h);
    await handleBlobsOp("blobsAsk", { kind: "delete", path: STRAY }, h.ctx);
    await handleBlobsOp("blobsAsk", { kind: "ignore", path: STRAY }, h.ctx);
    const row = blobsView(h.ctx).result!.stores[1];
    assert.deepEqual(row.actions.map((a) => a.label), ["engines.blobs.store_move", "engines.blobs.store_delete", SURE_KEY, "engines.blobs.use"]);
    assert.deepEqual([row.created, row.updated, row.where], ["2026-03-04", "2026-11-20", { kind: "drive", name: "D:" }]);
    await handleBlobsOp("blobsCancel", null, h.ctx);
    assert.ok(blobsView(h.ctx).result!.stores[1].actions.every((a) => !a.armed));
  });

  it("recognizes only its own confirm data", () => {
    assert.equal(isBlobsPending({ kind: "blobs", ask: { what: "delete" } }), true);
    assert.equal(isBlobsPending({ kind: "remove", tag: "x" }), false);
    assert.equal(isBlobsPending(null), false);
  });
});
