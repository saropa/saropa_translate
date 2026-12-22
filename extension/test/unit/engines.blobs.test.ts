/*
 * Setup > Engine, unused Ollama files (enginesBlobs.ts): the scan, the two-step question, the confirmed
 * change, ignore and "use this folder". The CLI and the run service are fakes: no process starts and no
 * file is touched. Checked here: Delete and Move ask first with the size said once, the confirming click runs
 * exactly what was shown, the store in use never gets whole-folder actions, a model removal needs the owner
 * go-ahead flag only from a click, and every outcome stays in the part.
 */
import * as assert from "node:assert/strict";
import { describe, it } from "node:test";

import { RunOutcome, RunRequest } from "../../src/screens/runService";
import { TabContext } from "../../src/screens/tab";
import { BlobsScan, BlobsView, SAVED_VERSION, SCAN_OLD_DAYS, SURE_KEY, blobsView, setBlobsClock, handleBlobsOp, isBlobsPending, repeatBlobs, runBlobsPending } from "../../src/screens/tabs/enginesBlobs";
import { controller as engines } from "../../src/screens/tabs/engines";
import { t } from "./helpers";

const ACTIVE = "F:\\Ollama";
const STRAY = "D:\\OllamaModels";
/** The folder the picker returns: a full path on this OS, because a Move refuses one that is not (path.isAbsolute). */
const KEPT = process.platform === "win32" ? "E:\\kept" : "/media/kept";
/** A second picked folder, full on this OS like KEPT. */
const TWO = process.platform === "win32" ? "G:\\two" : "/media/two";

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
function harness(answer: (args: string[]) => Partial<RunOutcome>, picked: string | null = KEPT, saved?: { kept?: Map<string, unknown>; folder?: () => string | null }) {
  const runs: Omit<RunRequest, "tab" | "click">[] = [];
  const checks: string[] = [];
  const ctx = {
    t, tab: "engines", project: null, dev: false, translation: true, option: () => false,
    // The settings result the saved-scan folder rule reads: the Ollama model folder row (B61) with `folder()` as its value.
    check: (kind: string) => {
      const folder = saved?.folder?.();
      return kind === "settings" && folder !== undefined && folder !== null
        ? { ok: true, data: { view: { catalog: { rows: [{ id: "B61", default: "" }] }, effective: { B61: { value: folder } } } } } : null;
    },
    // The saved-scan store (JSON round trip like VS Code's global state); left out when a test passes none.
    kept: saved?.kept ? { get: (k: string) => saved.kept!.get(k), set: (k: string, v: unknown) => { if (v === undefined) { saved.kept!.delete(k); } else { saved.kept!.set(k, JSON.parse(JSON.stringify(v))); } } } : undefined,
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
    assert.deepEqual(blobsView(h.ctx).ask?.say, { key: "engines.blobs.ask_move", params: { size: "9.3 GB", folder: KEPT } });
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
    // The token runs only while its own question is the open one, so the stray store is asked again first.
    await handleBlobsOp("blobsAsk", { kind: "delete", path: STRAY }, h.ctx);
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

  // Run Again of a blocked model removal only arms the card's question again; nothing runs from it.
  it("a model removal blocked by a stopped Ollama can be asked again", async () => {
    let down = true;
    const h = harness((args) => (args[1] === "remove" && down ? { ok: false, code: 1, summary: "Ollama is not running.",
      cause: { code: "ollama_not_running" } as RunOutcome["cause"], endedAt: "2026-12-03T10:00:00Z" } : scanAnswer()(args)));
    // The engine check on hand, begun after the failed removal once Ollama is back.
    let running = false;
    const base = h.ctx.check;
    h.ctx.check = (<T>(kind: string) => (kind === "engines"
      ? { kind, at: "2026-12-03T10:01:00Z", startedAt: "2026-12-03T10:00:30Z", ok: true, data: { ollama: { running } }, lastGood: null }
      : base(kind as never)) as never as T) as TabContext["check"];
    await scanned(h);
    const pending = { kind: "blobs" as const, ask: { what: "model" as const, tag: "old:1b" } };
    await handleBlobsOp("blobsAsk", { kind: "model", tag: "old:1b" }, h.ctx);
    await runBlobsPending(pending, h.ctx);
    assert.equal(blobsView(h.ctx).outcome!.text, "Ollama is not running. Start Ollama in [the Ollama step](here:step-ollama).");
    // Once Ollama answers, no "not running" text is left beside Run Again.
    running = true;
    assert.equal(blobsView(h.ctx).outcome!.text, "Ollama is running now. This run did not finish. Run it again.");
    // The run declares the card's own question as what repeats it.
    assert.deepEqual((h.runs[1] as { repeat?: { data?: unknown } }).repeat?.data, pending);
    down = false;
    const runs = h.runs.length;
    repeatBlobs(pending, h.ctx);
    assert.equal(h.runs.length, runs, "asking runs nothing");
    assert.equal(blobsView(h.ctx).result!.models[0].remove.label, SURE_KEY);
    await runBlobsPending(pending, h.ctx);
    assert.equal(h.runs.length, runs + 1);
  });

  // Plan 9.8 (undo not confirm): Ignore asked for a second click; it hides on one click and offers Undo.
  it("hides an ignored store on one click, and Undo shows the same row again", async () => {
    const h = harness(scanAnswer());
    await scanned(h);
    // A stray op of the old second click runs nothing.
    await handleBlobsOp("blobsIgnore", { path: STRAY }, h.ctx);
    assert.equal(h.runs.length, 1);
    await handleBlobsOp("blobsAsk", { kind: "ignore", path: STRAY }, h.ctx);
    assert.deepEqual(h.runs[1].args, ["engines", "blobs", "--ignore", STRAY, "--format", "json"]);
    let v = blobsView(h.ctx);
    assert.deepEqual(v.result?.stores.map((s) => s.path), [ACTIVE]);
    assert.equal(v.undoSetting?.op, "blobsUndoSetting");
    await handleBlobsOp("blobsUndoSetting", null, h.ctx);
    assert.deepEqual(h.runs[2].args, ["engines", "blobs", "--unignore", STRAY, "--format", "json"]);
    v = blobsView(h.ctx);
    assert.deepEqual(v.result?.stores.map((s) => s.path), [ACTIVE, STRAY]);
    assert.equal(v.undoSetting, null);
  });

  it("records the chosen folder on one click, shows the steps, and Undo puts back the folder chosen before", async () => {
    const steps = ["Set it.", "Move models.", "Restart Ollama."];
    const h = harness((args) => (args.includes("--use")
      ? { json: { folder: STRAY, steps, command: `setx OLLAMA_MODELS "${STRAY}"`, previous: "E:\\Before", changed: true } }
      : scanAnswer()(args)));
    await scanned(h);
    await handleBlobsOp("blobsAsk", { kind: "use", path: STRAY }, h.ctx);
    let v = blobsView(h.ctx);
    assert.deepEqual(v.use, { folder: STRAY, steps, command: `setx OLLAMA_MODELS "${STRAY}"` });
    assert.equal(v.result?.stores[1].chosen, true);
    assert.ok(h.runs.every((r) => !r.ownerGo));
    // Setup > Settings reads the same saved folder, so it is re-checked and shows the one value (B61).
    assert.ok(h.checks.includes("settings"));
    await handleBlobsOp("blobsUndoSetting", null, h.ctx);
    assert.deepEqual(h.runs[h.runs.length - 1].args, ["engines", "blobs", "--undo-use", STRAY, "E:\\Before", "--format", "json"]);
    v = blobsView(h.ctx);
    assert.equal(v.use, null);
    assert.equal(v.result?.stores[1].chosen, false);
    assert.equal(v.undoSetting, null);
  });

  it("Undo of Use after a later choice says why and goes; with no earlier folder it clears the choice", async () => {
    const refused = { ok: false, code: 2, summary: "x", json: { summary: "Not undone: another model folder was chosen.", code: "changed" } };
    const h = harness((args) => (args.includes("--use") ? { json: { folder: STRAY, steps: ["s"], command: "c", previous: null, changed: true } }
      : args.includes("--undo-use") ? refused : scanAnswer()(args)));
    await scanned(h);
    await handleBlobsOp("blobsAsk", { kind: "use", path: STRAY }, h.ctx);
    await handleBlobsOp("blobsUndoSetting", null, h.ctx);
    // No earlier folder: the tool is asked to clear the choice ("").
    assert.deepEqual(h.runs[h.runs.length - 1].args, ["engines", "blobs", "--undo-use", STRAY, "", "--format", "json"]);
    const v = blobsView(h.ctx);
    assert.equal(v.outcome?.text, "Not undone: another model folder was chosen.");
    assert.equal(v.outcome?.fixed, true);
    assert.equal(v.undoSetting, null);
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
    await handleBlobsOp("blobsAsk", { kind: "delete" }, h.ctx);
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
    await handleBlobsOp("blobsAsk", { kind: "move", path: STRAY }, h.ctx);
    const row = blobsView(h.ctx).result!.stores[1];
    assert.deepEqual(row.actions.map((a) => a.label), [SURE_KEY, "engines.blobs.store_delete", "engines.blobs.ignore", "engines.blobs.use"]);
    assert.deepEqual([row.created, row.updated, row.where], ["2026-03-04", "2026-11-20", { kind: "drive", name: "D:" }]);
    await handleBlobsOp("blobsCancel", null, h.ctx);
    assert.ok(blobsView(h.ctx).result!.stores[1].actions.every((a) => !a.armed));
  });

  it("a stale token runs nothing: Cancel, another question or a different ask leaves the files alone", async () => {
    const h = harness(scanAnswer());
    await scanned(h);
    await handleBlobsOp("blobsAsk", { kind: "delete" }, h.ctx);
    const stale = { kind: "blobs" as const, ask: { what: "delete" as const, path: null, dest: null } };
    // Cancelled: the token of the earlier view must not run the delete.
    await handleBlobsOp("blobsCancel", null, h.ctx);
    await runBlobsPending(stale, h.ctx);
    assert.equal(h.runs.length, 1);
    // A different open question (Move) does not honour the Delete token either.
    await handleBlobsOp("blobsAsk", { kind: "move" }, h.ctx);
    await runBlobsPending(stale, h.ctx);
    assert.equal(h.runs.length, 1);
    // The token of the Move question that is open runs exactly that move, with the folder shown.
    await runBlobsPending({ kind: "blobs", ask: { what: "move", path: null, dest: KEPT } }, h.ctx);
    assert.deepEqual(h.runs[1].args, ["engines", "blobs", "--move", KEPT, "--format", "json"]);
    // A token that carries another folder cannot redirect the move: the run uses the folder the person was shown.
    await scanned(h);
    await handleBlobsOp("blobsAsk", { kind: "move" }, h.ctx);
    await runBlobsPending({ kind: "blobs", ask: { what: "move", path: null, dest: "C:\\elsewhere" } }, h.ctx);
    assert.equal(h.runs.length, 4);
    assert.ok(h.runs[3].args.includes(KEPT) && !h.runs[3].args.includes("C:\\elsewhere"));
  });

  it("names an unused model without a size instead of printing 0 MB", async () => {
    const v = await scanned(harness(scanAnswer({ unused_models: [{ tag: "odd:1b", bytes: null }, { tag: "old:1b", bytes: 1_000_000_000 }] })));
    assert.deepEqual(v.result!.models.map((m) => m.sizeText), [null, "1.0 GB"]);
  });

  it("refuses a move folder that is not a full path and says so in the part", async () => {
    const h = harness(scanAnswer(), "relative\\folder");
    await scanned(h);
    await handleBlobsOp("blobsAsk", { kind: "move" }, h.ctx);
    const v = blobsView(h.ctx);
    assert.equal(v.ask, null);
    assert.equal(v.outcome?.ok, false);
    assert.match(v.outcome!.text, /full path/);
    assert.equal(v.level, "attention");
  });

  it("ignores a scan or a question while a change is running", async () => {
    let release: () => void = () => undefined;
    const gate = new Promise<void>((resolve) => { release = resolve; });
    const h = harness(scanAnswer());
    const base = h.ctx.run;
    h.ctx.run = async (request) => { if (request.args.includes("--delete")) { await gate; } return base(request); };
    await scanned(h);
    await handleBlobsOp("blobsAsk", { kind: "delete" }, h.ctx);
    const running = runBlobsPending({ kind: "blobs", ask: { what: "delete", path: null, dest: null } }, h.ctx);
    // The delete is in flight: a second scan must not reset the part or start a run, nor may a question open.
    await handleBlobsOp("blobsScan", null, h.ctx);
    await handleBlobsOp("blobsAsk", { kind: "move" }, h.ctx);
    assert.equal(h.runs.filter((r) => r.args.includes("--scan")).length, 1);
    assert.equal(blobsView(h.ctx).busy, "working");
    assert.equal(blobsView(h.ctx).ask, null);
    release();
    await running;
    assert.equal(blobsView(h.ctx).busy, null);
  });

  it("summarizes the last scan for the Disk space row: unscanned, size once, or nothing", async () => {
    const h = harness(scanAnswer());
    assert.deepEqual(blobsView(h.ctx).summary, { state: "unscanned", size: null, age: null, old: false });
    // Unused blobs 9.3 GB plus the one unused model (1 GB): the whole reclaimable amount, said once.
    assert.deepEqual((await scanned(h)).summary, { state: "some", size: "10.3 GB", age: { unit: "now", count: 0 }, old: false });
    // A change that succeeds spends the list: the row goes back to asking for a scan, never a stale size.
    await handleBlobsOp("blobsKeep", null, h.ctx);
    assert.deepEqual(blobsView(h.ctx).summary, { state: "unscanned", size: null, age: null, old: false });
    const none = await scanned(harness(scanAnswer({ orphans: [], orphan_count: 0, orphan_bytes: 0, unused_models: [] })));
    assert.deepEqual(none.summary, { state: "none", size: null, age: { unit: "now", count: 0 }, old: false });
    // A model with no reported size adds nothing and is never counted as 0 MB.
    const unsized = await scanned(harness(scanAnswer({ orphans: [], orphan_count: 0, orphan_bytes: 0, unused_models: [{ tag: "odd:1b", bytes: null }] })));
    assert.deepEqual(unsized.summary, { state: "some", size: null, age: { unit: "now", count: 0 }, old: false });
  });

  it("records when the scan arrived and words its age and oldness from the injected clock, at the threshold edges", async () => {
    const DAY = 86_400_000;
    let now = 1_000_000_000_000;
    setBlobsClock(() => now);
    try {
      const h = harness(scanAnswer());
      assert.equal(blobsView(h.ctx).summary.age, null);
      await scanned(h);
      const at = () => blobsView(h.ctx).summary;
      assert.deepEqual([at().age, at().old], [{ unit: "now", count: 0 }, false]);
      now += 59_999;
      assert.equal(at().age?.unit, "now");
      now += 1;
      assert.deepEqual(at().age, { unit: "min", count: 1 });
      now += 2 * 3_600_000 - 60_000;
      assert.deepEqual(at().age, { unit: "hour", count: 2 });
      // One millisecond under the threshold: still fresh. At the threshold: old.
      now = 1_000_000_000_000 + SCAN_OLD_DAYS * DAY - 1;
      assert.deepEqual([at().age, at().old], [{ unit: "day", count: SCAN_OLD_DAYS - 1 }, false]);
      now += 1;
      assert.deepEqual([at().age, at().old], [{ unit: "day", count: SCAN_OLD_DAYS }, true]);
      // A clock moved back never gives a negative age.
      now = 1_000_000_000_000 - 5 * DAY;
      assert.deepEqual([at().age, at().old], [{ unit: "now", count: 0 }, false]);
      // A change that spends the scan drops its time with it.
      now = 1_000_000_000_000 + 9 * DAY;
      await handleBlobsOp("blobsKeep", null, h.ctx);
      assert.deepEqual(blobsView(h.ctx).summary, { state: "unscanned", size: null, age: null, old: false });
    } finally {
      setBlobsClock();
    }
  });

  it("recognizes only its own confirm data", () => {
    assert.equal(isBlobsPending({ kind: "blobs", ask: { what: "delete" } }), true);
    assert.equal(isBlobsPending({ kind: "remove", tag: "x" }), false);
    assert.equal(isBlobsPending(null), false);
  });
});

describe("Open Folder on a store row", () => {
  it("opened from Setup's Show Model Folders, the tab reads the folders by itself; any other focus starts nothing", async () => {
    const h = harness(scanAnswer());
    engines.focus!({ other: true }, h.ctx);
    assert.equal(h.runs.length, 0);
    engines.focus!({ blobs: "scan" }, h.ctx);
    // The scan is started without awaiting; one turn of the event loop lets the fake run answer.
    await new Promise((done) => setImmediate(done));
    assert.deepEqual(h.runs[0].args, SCAN_ARGS);
  });

  it("offers Open Folder on every listed folder, the one in use included, and opens only a listed one", async () => {
    const h = harness(scanAnswer());
    const opened: string[] = [];
    // The host capability (extension.ts revealFileInOS); recorded here, nothing opens.
    (h.ctx as { revealFolder?: (p: string) => Promise<boolean> }).revealFolder = async (p) => { opened.push(p); return true; };
    const v = await scanned(h);
    assert.deepEqual(v.result!.stores.map((s) => s.open?.label), ["engines.blobs.open_folder", "engines.blobs.open_folder"]);
    await handleBlobsOp("blobsOpen", { path: STRAY.toLowerCase() }, h.ctx);
    // A path the scan did not list is never handed on.
    await handleBlobsOp("blobsOpen", { path: "C:\\Windows" }, h.ctx);
    assert.deepEqual(opened, [STRAY]);
    // Opening is not a run: only the scan ran.
    assert.equal(h.runs.length, 1);
  });

  it("says in the row when the folder could not be opened, and draws no button without the host capability", async () => {
    const h = harness(scanAnswer());
    (h.ctx as { revealFolder?: (p: string) => Promise<boolean> }).revealFolder = async () => false;
    await scanned(h);
    await handleBlobsOp("blobsOpen", { path: STRAY }, h.ctx);
    const row = blobsView(h.ctx).result!.stores[1];
    assert.equal(row.outcome?.ok, false);
    assert.match(row.outcome!.text, /Open it in File Explorer/);
    const bare = harness(scanAnswer());
    assert.equal((await scanned(bare)).result!.stores[0].open, null);
  });
});

const SAVED = "engines.blobs.lastScan";
const DAY_MS = 86_400_000;

describe("saved scan", () => {
  it("saves the scan and its time when a scan arrives, and replaces the older copy", async () => {
    const kept = new Map<string, unknown>();
    setBlobsClock(() => 5_000);
    try {
      const h = harness(scanAnswer(), KEPT, { kept });
      await scanned(h);
      const rec = kept.get(SAVED) as { version: number; scannedAt: number; scan: BlobsScan };
      assert.deepEqual([rec.version, rec.scannedAt, rec.scan.orphan_count], [SAVED_VERSION, 5_000, 2]);
      assert.equal(blobsView(h.ctx).restored, false);
    } finally { setBlobsClock(); }
  });

  it("restores on first use with the real age from the injected clock, flagged as restored", () => {
    const kept = new Map<string, unknown>([[SAVED, { version: SAVED_VERSION, scan: scan(), scannedAt: 1_000_000, folder: null }]]);
    setBlobsClock(() => 1_000_000 + 3 * DAY_MS + 5);
    try {
      const v = blobsView(harness(scanAnswer(), KEPT, { kept }).ctx);
      assert.deepEqual([v.restored, v.summary.state, v.summary.age, v.summary.old], [true, "some", { unit: "day", count: 3 }, false]);
      assert.equal(v.result?.unused?.say.params?.count, 2);
    } finally { setBlobsClock(); }
  });

  it("keeps an old restored scan on screen with its age and the old flag (the row then offers Scan Again)", () => {
    const kept = new Map<string, unknown>([[SAVED, { version: SAVED_VERSION, scan: scan(), scannedAt: 0, folder: null }]]);
    setBlobsClock(() => SCAN_OLD_DAYS * DAY_MS + 1);
    try {
      const v = blobsView(harness(scanAnswer(), KEPT, { kept }).ctx);
      assert.deepEqual([v.summary.state, v.summary.old, v.summary.age?.unit], ["some", true, "day"]);
    } finally { setBlobsClock(); }
  });

  it("discards unreadable data, another version and a scan missing its lists, silently, to the no-scan state", () => {
    const bad: unknown[] = ["text", 7, { version: 99, scan: scan(), scannedAt: 1 }, { version: SAVED_VERSION, scan: { ...scan(), orphans: "x" }, scannedAt: 1 },
      { version: SAVED_VERSION, scan: scan(), scannedAt: "yesterday" }, { version: SAVED_VERSION, scannedAt: 1 }];
    for (const record of bad) {
      const v = blobsView(harness(scanAnswer(), KEPT, { kept: new Map([[SAVED, record]]) }).ctx);
      assert.deepEqual([v.restored, v.result, v.summary.state, v.outcome], [false, null, "unscanned", null]);
    }
    // A store that throws is the same as an empty one.
    const h = harness(scanAnswer());
    (h.ctx as { kept?: unknown }).kept = { get: () => { throw new Error("boom"); }, set: () => undefined };
    assert.equal(blobsView(h.ctx).summary.state, "unscanned");
  });

  it("discards the saved scan when the Ollama model folder setting changed since the scan, and forgets the copy", () => {
    const kept = new Map<string, unknown>([[SAVED, { version: SAVED_VERSION, scan: scan(), scannedAt: 1, folder: "F:\\Ollama" }]]);
    let folder: string | null = null;
    const h = harness(scanAnswer(), KEPT, { kept, folder: () => folder });
    // The settings are not loaded yet: nothing to compare, the scan stays.
    assert.equal(blobsView(h.ctx).restored, true);
    // Same folder with another case and a stray space is the same folder.
    folder = "f:\\ollama ";
    assert.equal(blobsView(h.ctx).restored, true);
    folder = "D:\\OllamaModels";
    const v = blobsView(h.ctx);
    assert.deepEqual([v.restored, v.result, v.summary.state], [false, null, "unscanned"]);
    assert.equal(kept.has(SAVED), false);
  });

  it("never lets Delete or Move arm on a restored scan: the first click scans again, then asks as usual", async () => {
    const kept = new Map<string, unknown>([[SAVED, { version: SAVED_VERSION, scan: scan(), scannedAt: 1, folder: null }]]);
    const h = harness(scanAnswer(), KEPT, { kept });
    assert.equal(blobsView(h.ctx).restored, true);
    await handleBlobsOp("blobsAsk", { kind: "delete" }, h.ctx);
    // A scan ran, nothing was armed, and the fresh result is no longer flagged.
    assert.deepEqual(h.runs.map((r) => r.args), [SCAN_ARGS]);
    const v = blobsView(h.ctx);
    assert.deepEqual([v.restored, v.ask], [false, null]);
    await handleBlobsOp("blobsAsk", { kind: "delete" }, h.ctx);
    assert.ok(blobsView(h.ctx).ask);
  });

  it("a token that reaches a restored scan runs nothing", async () => {
    const kept = new Map<string, unknown>([[SAVED, { version: SAVED_VERSION, scan: scan(), scannedAt: 1, folder: null }]]);
    const h = harness(scanAnswer(), KEPT, { kept });
    blobsView(h.ctx);
    const ask = { what: "delete" as const, path: null, dest: null, permanent: false };
    (h.ctx.memory["engines.blobs"] as { ask: unknown }).ask = ask;
    await runBlobsPending({ kind: "blobs", ask } as never, h.ctx);
    assert.equal(h.runs.length, 0);
  });

  it("clears the saved copy after a finished Delete or Move, after Keep, and replaces it when a new scan arrives", async () => {
    for (const kind of ["delete", "move"]) {
      const kept = new Map<string, unknown>();
      const h = harness(scanAnswer(), KEPT, { kept });
      await scanned(h);
      assert.equal(kept.has(SAVED), true);
      await handleBlobsOp("blobsAsk", { kind }, h.ctx);
      const ask = (h.ctx.memory["engines.blobs"] as { ask: never }).ask;
      await runBlobsPending({ kind: "blobs", ask }, h.ctx);
      assert.equal(kept.has(SAVED), false, kind);
    }
    const kept = new Map<string, unknown>();
    const h = harness(scanAnswer(), KEPT, { kept });
    await scanned(h);
    await handleBlobsOp("blobsKeep", null, h.ctx);
    assert.equal(kept.has(SAVED), false);
    let now = 10;
    setBlobsClock(() => now);
    try {
      await scanned(h);
      now = 99;
      await scanned(h);
      assert.equal((kept.get(SAVED) as { scannedAt: number }).scannedAt, 99);
    } finally { setBlobsClock(); }
  });

  it("clears the saved copy after a finished Undo Move", async () => {
    const kept = new Map<string, unknown>();
    const h = harness(undoAnswer(), KEPT, { kept });
    await scanned(h);
    await handleBlobsOp("blobsAsk", { kind: "move" }, h.ctx);
    await runBlobsPending({ kind: "blobs", ask: { what: "move", path: null, dest: KEPT } }, h.ctx);
    await scanned(h);
    assert.equal(kept.has(SAVED), true);
    await handleBlobsOp("blobsAsk", { kind: "undo" }, h.ctx);
    await runBlobsPending({ kind: "blobs", ask: { what: "undo", path: null, dest: null } }, h.ctx);
    assert.equal(kept.has(SAVED), false);
  });
});

/** The two folders a finished Move reports for Undo Move. */
const MOVED = { source: ACTIVE, dest: KEPT };
const MOVE_ARGS = ["engines", "blobs", "--move", KEPT, "--format", "json"];
const UNDO_ARGS = ["engines", "blobs", "--undo-move", MOVED.source, MOVED.dest, "--format", "json"];

/** Answers a scan, a Move that reports its undo folders, and an Undo with `undone` (default: it worked). */
function undoAnswer(undone: Partial<RunOutcome> = { json: { summary: "Move undone: 2 files are back." } }) {
  return (args: string[]) => {
    if (args.includes("--move")) {
      return { json: { summary: "Freed 9.3 GB: 2 unused files moved.", undo: MOVED } };
    }
    return args.includes("--undo-move") ? undone : scanAnswer()(args);
  };
}

/** A scan, then a confirmed Move (as the two clicks do); returns the harness with the move finished. */
async function movedHarness(answer = undoAnswer()) {
  const h = harness(answer);
  await scanned(h);
  await handleBlobsOp("blobsAsk", { kind: "move" }, h.ctx);
  await runBlobsPending({ kind: "blobs", ask: { what: "move", path: null, dest: KEPT } }, h.ctx);
  return h;
}

describe("Undo Move", () => {
  it("offers no Undo before a Move, and one secondary Undo Move button in the same card after it", async () => {
    const h = harness(undoAnswer());
    assert.equal((await scanned(h)).undo, null);
    await handleBlobsOp("blobsAsk", { kind: "move" }, h.ctx);
    await runBlobsPending({ kind: "blobs", ask: { what: "move", path: null, dest: KEPT } }, h.ctx);
    assert.deepEqual(h.runs[1].args, MOVE_ARGS);
    const v = blobsView(h.ctx);
    // The scan is spent by the Move, yet the button is still there (it does not depend on the scan).
    assert.equal(v.result, null);
    assert.deepEqual(v.undo, { op: "blobsAsk", args: { kind: "undo" }, label: "engines.blobs.undo" });
    assert.equal(v.outcome?.ok, true);
  });

  it("the first click turns the button into the confirm label with a token and runs nothing", async () => {
    const h = await movedHarness();
    await handleBlobsOp("blobsAsk", { kind: "undo" }, h.ctx);
    const v = blobsView(h.ctx);
    assert.equal(v.undo?.label, SURE_KEY);
    assert.equal(v.undo?.armed, true);
    assert.ok(v.undo?.token);
    // The disarm listeners key off the open question, so Escape or an outside click can revert it.
    assert.deepEqual(v.ask, { say: null, path: null });
    assert.equal(h.runs.length, 2);
  });

  it("Escape or an outside click (blobsCancel) puts the label back, and the token no longer runs", async () => {
    const h = await movedHarness();
    await handleBlobsOp("blobsAsk", { kind: "undo" }, h.ctx);
    await handleBlobsOp("blobsCancel", null, h.ctx);
    assert.equal(blobsView(h.ctx).undo?.label, "engines.blobs.undo");
    await runBlobsPending({ kind: "blobs", ask: { what: "undo", path: null, dest: null } }, h.ctx);
    assert.equal(h.runs.length, 2);
  });

  it("the second click sends the two folders back, then the button and the remembered move are gone", async () => {
    const h = await movedHarness();
    await handleBlobsOp("blobsAsk", { kind: "undo" }, h.ctx);
    await runBlobsPending({ kind: "blobs", ask: { what: "undo", path: null, dest: null } }, h.ctx);
    assert.deepEqual(h.runs[2].args, UNDO_ARGS);
    assert.equal(h.runs[2].ownerGo, undefined);
    const v = blobsView(h.ctx);
    assert.equal(v.undo, null);
    assert.deepEqual([v.outcome?.ok, v.outcome?.text], [true, "Move undone: 2 files are back."]);
    // Used once: a second token does nothing.
    await runBlobsPending({ kind: "blobs", ask: { what: "undo", path: null, dest: null } }, h.ctx);
    assert.equal(h.runs.length, 3);
  });

  it("a refusal shows the tool's sentence in the card, keeps the button, and adds no second 'run again' line", async () => {
    const sentence = "Nothing was changed: Ollama is running and uses F:\Ollama. Quit Ollama completely, then click Undo Move again.";
    const h = await movedHarness(undoAnswer({ ok: false, code: 2, json: { summary: sentence } }));
    await handleBlobsOp("blobsAsk", { kind: "undo" }, h.ctx);
    await runBlobsPending({ kind: "blobs", ask: { what: "undo", path: null, dest: null } }, h.ctx);
    const v = blobsView(h.ctx);
    assert.deepEqual([v.outcome?.ok, v.outcome?.text, v.outcome?.fixed], [false, sentence, true]);
    assert.equal(v.level, "attention");
    // The fix is in the same card: the sentence says what to do, and the button can be clicked again after it.
    assert.equal(v.undo?.label, "engines.blobs.undo");
  });

  it("a refusal that says no record exists removes the button, since it could only repeat the same sentence", async () => {
    const h = await movedHarness(undoAnswer({ ok: false, code: 2, json: { summary: "Nothing was changed: there is no recorded move to undo.", code: "undo_none" } }));
    await handleBlobsOp("blobsAsk", { kind: "undo" }, h.ctx);
    await runBlobsPending({ kind: "blobs", ask: { what: "undo", path: null, dest: null } }, h.ctx);
    const v = blobsView(h.ctx);
    assert.equal(v.undo, null);
    assert.equal(v.outcome?.ok, false);
  });

  it("a stale record removes the button; a refusal a retry can clear (unknown Ollama state, changed size) keeps it", async () => {
    const stale = await movedHarness(undoAnswer({ ok: false, code: 2, json: { summary: "Nothing was changed: the saved record does not fit.", code: "undo_record_stale" } }));
    await handleBlobsOp("blobsAsk", { kind: "undo" }, stale.ctx);
    await runBlobsPending({ kind: "blobs", ask: { what: "undo", path: null, dest: null } }, stale.ctx);
    assert.equal(blobsView(stale.ctx).undo, null);
    for (const code of ["undo_running_unknown", "undo_size_changed", "undo_record_newer"]) {
      const h = await movedHarness(undoAnswer({ ok: false, code: 2, json: { summary: "Nothing was changed: retry after the fix.", code } }));
      await handleBlobsOp("blobsAsk", { kind: "undo" }, h.ctx);
      await runBlobsPending({ kind: "blobs", ask: { what: "undo", path: null, dest: null } }, h.ctx);
      // The sentence carries its fix and the button stays so it can be clicked again.
      assert.equal(blobsView(h.ctx).undo?.label, "engines.blobs.undo");
    }
  });

  it("the next Move replaces the remembered one; a Move that reported nothing leaves it alone", async () => {
    const h = await movedHarness();
    assert.deepEqual(blobsView(h.ctx).undo?.args, { kind: "undo" });
    const next = harness((args) => (args.includes("--move") ? { json: { summary: "moved", undo: { source: ACTIVE, dest: TWO } } } : scanAnswer()(args)), TWO);
    await scanned(next);
    await handleBlobsOp("blobsAsk", { kind: "move" }, next.ctx);
    await runBlobsPending({ kind: "blobs", ask: { what: "move", path: null, dest: TWO } }, next.ctx);
    await handleBlobsOp("blobsAsk", { kind: "undo" }, next.ctx);
    await runBlobsPending({ kind: "blobs", ask: { what: "undo", path: null, dest: null } }, next.ctx);
    assert.deepEqual(next.runs[2].args, ["engines", "blobs", "--undo-move", ACTIVE, TWO, "--format", "json"]);
    // A move that moved nothing carries no folders: the older record stays offered.
    const quiet = harness((args) => (args.includes("--move") ? { json: { summary: "nothing moved" } } : undoAnswer()(args)));
    quiet.ctx.memory = h.ctx.memory;
    await scanned(quiet);
    await handleBlobsOp("blobsAsk", { kind: "move" }, quiet.ctx);
    await runBlobsPending({ kind: "blobs", ask: { what: "move", path: null, dest: KEPT } }, quiet.ctx);
    assert.ok(blobsView(quiet.ctx).undo);
  });

  it("a delete or an unused-model removal does not offer or drop Undo, and only a Move records one", async () => {
    const h = harness((args) => (args.includes("--delete") ? { json: { summary: "gone", undo: MOVED } } : scanAnswer()(args)));
    await scanned(h);
    await handleBlobsOp("blobsAsk", { kind: "delete" }, h.ctx);
    await runBlobsPending({ kind: "blobs", ask: { what: "delete", path: null, dest: null } }, h.ctx);
    assert.equal(blobsView(h.ctx).undo, null);
  });

  it("a stray Undo op with no remembered move arms nothing", async () => {
    const h = harness(scanAnswer());
    await scanned(h);
    await handleBlobsOp("blobsAsk", { kind: "undo" }, h.ctx);
    assert.equal(blobsView(h.ctx).ask, null);
  });
});

describe("models inside an Ollama folder", () => {
  const MODELS = [{ tag: "a:8b", bytes: 3_000_000_000 }, { tag: "b:4b", bytes: 1_000_000_000, only_here: true },
    { tag: "hf.co/x/Y-GGUF:Q4_K_M", bytes: 500_000_000 }];
  /** The standard scan with models in the stray folder and one in the folder Ollama uses. */
  const withModels = () => scanAnswer({ stores: [
    { ...scan().stores[0], models: [{ tag: "kept:1b", bytes: 1 }] },
    { ...scan().stores[1], models: MODELS },
  ] });
  /** The held question (the host keeps the same object the token carries). */
  const held = (h: ReturnType<typeof harness>) => (h.ctx.memory["engines.blobs"] as { ask: unknown }).ask;

  it("lists each folder's models, neutral, with checkboxes only where the folder can change", async () => {
    const v = await scanned(harness(withModels()));
    const [active, stray] = v.result!.stores;
    assert.deepEqual(active.models.map((m) => m.tag), ["kept:1b"]);
    assert.equal(active.pickAll, null);
    assert.deepEqual(stray.models.map((m) => [m.tag, m.sizeText, m.checked]), [["a:8b", "3.0 GB", false], ["b:4b", "1.0 GB", false], ["hf.co/x/Y-GGUF:Q4_K_M", "500 MB", false]]);
    // Nothing checked: no Delete or Move yet, no warning (a model in use that is not checked is plain information).
    assert.deepEqual(stray.actions.map((a) => a.label), ["engines.blobs.ignore", "engines.blobs.use"]);
    assert.equal(stray.warn, null);
    assert.equal(v.level, "ok");
  });

  it("checks models, offers Delete and Move by count, and warns only for a checked model in use found nowhere else", async () => {
    const h = harness(withModels());
    await scanned(h);
    await handleBlobsOp("blobsPick", { path: STRAY, tag: "a:8b" }, h.ctx);
    let stray = blobsView(h.ctx).result!.stores[1];
    assert.deepEqual(stray.actions.map((a) => a.label), ["engines.blobs.delete_model", "engines.blobs.move_model", "engines.blobs.ignore", "engines.blobs.use"]);
    assert.equal(stray.warn, null);
    // The Move destination defaults to the folder Ollama uses.
    assert.deepEqual(stray.dests, [{ path: ACTIVE, selected: true }]);
    await handleBlobsOp("blobsPickAll", { path: STRAY }, h.ctx);
    const v = blobsView(h.ctx);
    stray = v.result!.stores[1];
    assert.equal(stray.allChecked, true);
    assert.equal(stray.actions[0].params?.count, 3);
    assert.deepEqual(stray.warn, { key: "engines.blobs.only_here", params: { tags: "b:4b" } });
    assert.equal(v.level, "attention");
    // All models again: everything unchecked.
    await handleBlobsOp("blobsPickAll", { path: STRAY }, h.ctx);
    assert.equal(blobsView(h.ctx).result!.stores[1].models.some((m) => m.checked), false);
  });

  it("arms Delete in place, then runs exactly the checked models of that folder", async () => {
    const h = harness((args) => (args.includes("--model") ? { json: { summary: "Models deleted for good: 1.", models: ["a:8b"] } } : withModels()(args)));
    await scanned(h);
    await handleBlobsOp("blobsPick", { path: STRAY, tag: "a:8b" }, h.ctx);
    await handleBlobsOp("blobsAsk", { kind: "models", act: "delete", path: STRAY }, h.ctx);
    const armed = blobsView(h.ctx).result!.stores[1].actions[0];
    assert.equal(armed.label, SURE_KEY);
    assert.ok(armed.token);
    assert.equal(h.runs.length, 1);
    await runBlobsPending({ kind: "blobs", ask: held(h) as never }, h.ctx);
    assert.deepEqual(h.runs[1].args, ["engines", "blobs", "--delete", "--store", STRAY, "--model", "a:8b", "--format", "json"]);
    assert.equal(blobsView(h.ctx).outcome?.text, "Models deleted for good: 1.");
  });

  it("moves to the chosen folder and never runs a token for a question no longer on screen", async () => {
    const h = harness((args) => (args.includes("--model") ? { json: { summary: "Moved." } } : withModels()(args)));
    await scanned(h);
    await handleBlobsOp("blobsPick", { path: STRAY, tag: "b:4b" }, h.ctx);
    await handleBlobsOp("blobsAsk", { kind: "models", act: "move", path: STRAY }, h.ctx);
    const stale = held(h);
    // Checking another model drops the armed question; the old token then runs nothing.
    await handleBlobsOp("blobsPick", { path: STRAY, tag: "a:8b" }, h.ctx);
    await runBlobsPending({ kind: "blobs", ask: stale as never }, h.ctx);
    assert.equal(h.runs.length, 1);
    await handleBlobsOp("blobsAsk", { kind: "models", act: "move", path: STRAY }, h.ctx);
    await runBlobsPending({ kind: "blobs", ask: held(h) as never }, h.ctx);
    assert.deepEqual(h.runs[1].args, ["engines", "blobs", "--move", ACTIVE, "--store", STRAY, "--model", "a:8b", "--model", "b:4b", "--format", "json"]);
  });

  it("keeps a failure in the row with the reason, Try Again and a close button for the named program", async () => {
    const fail = { summary: "Models deleted for good: 0. Files left in place: 1 (3.0 GB). Models still there: a:8b. These programs have the files open: Viewer.",
      models: [], remaining_models: ["a:8b"], failed: [{ name: "x" }], reason: "locked",
      holders: [{ pid: 7, name: "Viewer", closable: true }, { pid: 9, name: "Visual Studio Code", closable: false }] };
    const h = harness((args) => (args.includes("--model") ? { ok: false, code: 1, json: fail } : withModels()(args)));
    await scanned(h);
    await handleBlobsOp("blobsPick", { path: STRAY, tag: "a:8b" }, h.ctx);
    await handleBlobsOp("blobsAsk", { kind: "models", act: "delete", path: STRAY }, h.ctx);
    await runBlobsPending({ kind: "blobs", ask: held(h) as never }, h.ctx);
    const v = blobsView(h.ctx);
    const row = v.result!.stores[1];
    assert.equal(row.outcome?.text, fail.summary);
    assert.deepEqual(row.outcome?.actions.map((a) => [a.label, a.params?.name]), [["engines.blobs.try_again", undefined], ["engines.blobs.close_retry", "Viewer"]]);
    assert.deepEqual(row.outcome?.say, { key: "engines.blobs.close_self", params: { names: "Visual Studio Code" } });
    assert.equal(v.level, "attention");
    // The close button runs one click, with that program only, and the same model.
    const memory = h.ctx.memory["engines.blobs"] as { rows: Record<string, { offers: { ask: unknown }[] }> };
    const offer = memory.rows[STRAY.toLowerCase()].offers[1].ask;
    await runBlobsPending({ kind: "blobs", ask: offer as never, offer: true }, h.ctx);
    assert.deepEqual(h.runs[2].args, ["engines", "blobs", "--delete", "--store", STRAY, "--model", "a:8b", "--close-pid", "7", "--format", "json"]);
  });

  it("offers Replace and Move only after the destination holds another copy", async () => {
    const h = harness((args) => (args.includes("--model") ? { ok: false, code: 2, json: { summary: "Nothing was changed: a different copy of a:8b is already in the destination folder.", code: "manifest_conflict" } } : withModels()(args)));
    await scanned(h);
    await handleBlobsOp("blobsPick", { path: STRAY, tag: "a:8b" }, h.ctx);
    await handleBlobsOp("blobsAsk", { kind: "models", act: "move", path: STRAY }, h.ctx);
    await runBlobsPending({ kind: "blobs", ask: held(h) as never }, h.ctx);
    const row = blobsView(h.ctx).result!.stores[1];
    assert.deepEqual(row.outcome?.actions.map((a) => a.label), ["engines.blobs.replace_move"]);
  });

  it("offers the whole-folder Move and Delete when a model list cannot be read", async () => {
    // Every folder's models carry an error: per-model buttons would only be refused by the tool.
    const base = withModels();
    const h = harness((args) => {
      const reply = base(args) as { json: { stores: { models?: { error?: boolean }[] }[] } };
      const json = JSON.parse(JSON.stringify(reply.json)) as typeof reply.json;
      for (const s of json.stores) { for (const x of s.models || []) { x.error = true; } }
      return { ...reply, json };
    });
    await scanned(h);
    const row = blobsView(h.ctx).result!.stores[1];
    assert.equal(row.unreadable, true);
    assert.equal(row.pickAll, null);
    assert.deepEqual(row.actions.map((a) => a.label), ["engines.blobs.store_move", "engines.blobs.store_delete", "engines.blobs.ignore", "engines.blobs.use"]);
  });

  it("keeps Replace and Move on the retry after it partly fails", async () => {
    let runs = 0;
    const h = harness((args) => {
      if (!args.includes("--model")) { return withModels()(args); }
      runs += 1;
      return runs === 1 ? { ok: false, code: 2, json: { summary: "different copy", code: "manifest_conflict" } }
        : { ok: false, code: 1, json: { summary: "locked", models: [], remaining_models: ["a:8b"], failed: [{ name: "x" }] } };
    });
    await scanned(h);
    await handleBlobsOp("blobsPick", { path: STRAY, tag: "a:8b" }, h.ctx);
    await handleBlobsOp("blobsAsk", { kind: "models", act: "move", path: STRAY }, h.ctx);
    await runBlobsPending({ kind: "blobs", ask: held(h) as never }, h.ctx);
    const memory = h.ctx.memory["engines.blobs"] as { rows: Record<string, { offers: { ask: unknown }[] }> };
    const offer = (): unknown => memory.rows[STRAY.toLowerCase()].offers[0].ask;
    await runBlobsPending({ kind: "blobs", ask: offer() as never, offer: true }, h.ctx);
    await runBlobsPending({ kind: "blobs", ask: offer() as never, offer: true }, h.ctx);
    assert.ok(h.runs[3].args.includes("--replace"));
  });

  it("asks about a permanent delete after the Recycle Bin refuses, and offers no identical retry", async () => {
    const h = harness((args) => (args.includes("--model") ? { ok: false, code: 2, json: { summary: "bin", code: "trash_unavailable" } } : withModels()(args)));
    await scanned(h);
    await handleBlobsOp("blobsPick", { path: STRAY, tag: "a:8b" }, h.ctx);
    await handleBlobsOp("blobsAsk", { kind: "models", act: "delete", path: STRAY }, h.ctx);
    await runBlobsPending({ kind: "blobs", ask: held(h) as never }, h.ctx);
    const row = blobsView(h.ctx).result!.stores[1];
    assert.deepEqual(row.outcome?.actions, []);
    assert.deepEqual(row.outcome?.say, { key: "engines.blobs.delete_again" });
    await handleBlobsOp("blobsAsk", { kind: "models", act: "delete", path: STRAY }, h.ctx);
    assert.equal((held(h) as { permanent?: boolean }).permanent, true);
  });

  it("offers Force Close only after a normal close was ignored, and only on the second click", async () => {
    const holders = [{ pid: 7, name: "Viewer", closable: true }];
    const h = harness((args) => (args.includes("--model") ? { ok: false, code: 1, json: { summary: "locked", models: [], remaining_models: ["a:8b"], failed: [{ name: "x" }], holders, not_closed: holders } } : withModels()(args)));
    await scanned(h);
    await handleBlobsOp("blobsPick", { path: STRAY, tag: "a:8b" }, h.ctx);
    await handleBlobsOp("blobsAsk", { kind: "models", act: "delete", path: STRAY }, h.ctx);
    await runBlobsPending({ kind: "blobs", ask: held(h) as never }, h.ctx);
    let out = blobsView(h.ctx).result!.stores[1].outcome!;
    assert.deepEqual(out.actions.map((a) => a.label), ["engines.blobs.try_again", "engines.blobs.force_close_retry"]);
    assert.deepEqual(out.caution, { key: "engines.blobs.force_cost" });
    const memory = h.ctx.memory["engines.blobs"] as { rows: Record<string, { offers: { ask: unknown }[] }> };
    const force = memory.rows[STRAY.toLowerCase()].offers[1].ask as never;
    await runBlobsPending({ kind: "blobs", ask: force, offer: true }, h.ctx);
    assert.equal(h.runs.length, 2);
    out = blobsView(h.ctx).result!.stores[1].outcome!;
    assert.equal(out.actions[1].label, SURE_KEY);
    await runBlobsPending({ kind: "blobs", ask: force, offer: true }, h.ctx);
    assert.ok(h.runs[2].args.includes("--force-close-pid"));
    assert.ok(!h.runs[2].args.includes("--close-pid"));
  });

  it("offers Remove Leftover Files from a new scan, confirmed in place, and warns for a model in an unreadable folder", async () => {
    const base = withModels();
    let broken = false;
    const h = harness((args) => {
      if (args.includes("--leftovers")) { return { json: { summary: "Removed." } }; }
      const reply = base(args) as unknown as { json: { stores: { active: boolean; leftovers?: unknown; models?: { error?: boolean }[] }[] } };
      const json = JSON.parse(JSON.stringify(reply.json)) as typeof reply.json;
      for (const s of json.stores.filter((x) => !x.active)) {
        s.leftovers = { count: 1, bytes: 5e6 };
        if (broken) { for (const x of s.models || []) { x.error = true; } }
      }
      return { ...reply, json };
    });
    await scanned(h);
    assert.equal(blobsView(h.ctx).result!.stores[1].leftover!.remove.label, "engines.blobs.remove_leftovers");
    await handleBlobsOp("blobsAsk", { kind: "leftovers", path: STRAY }, h.ctx);
    assert.equal(blobsView(h.ctx).result!.stores[1].leftover!.remove.label, SURE_KEY);
    await runBlobsPending({ kind: "blobs", ask: held(h) as never }, h.ctx);
    assert.ok(h.runs[1].args.includes("--leftovers") && !h.runs[1].args.includes("--model"));
    broken = true;
    await scanned(h);
    assert.equal(blobsView(h.ctx).result!.stores[1].warn?.key, "engines.blobs.only_here_whole");
  });

  it("says to choose another folder when the destination is refused", async () => {
    const h = harness((args) => (args.includes("--model") ? { ok: false, code: 2, json: { summary: "link", code: "dest_link" } } : withModels()(args)));
    await scanned(h);
    await handleBlobsOp("blobsPick", { path: STRAY, tag: "a:8b" }, h.ctx);
    await handleBlobsOp("blobsAsk", { kind: "models", act: "move", path: STRAY }, h.ctx);
    await runBlobsPending({ kind: "blobs", ask: held(h) as never }, h.ctx);
    const out = blobsView(h.ctx).result!.stores[1].outcome!;
    assert.deepEqual([out.actions, out.say], [[], { key: "engines.blobs.pick_dest" }]);
  });

  it("offers Remove Unfinished Copies, confirmed in place", async () => {
    const base = withModels();
    const h = harness((args) => {
      if (args.includes("--clean-copies")) { return { json: { summary: "Removed." } }; }
      const reply = base(args) as unknown as { json: Record<string, unknown> };
      return { ...reply, json: { ...reply.json, unfinished: { count: 2, bytes: 5e6 } } };
    });
    await scanned(h);
    assert.equal(blobsView(h.ctx).result!.unfinished!.remove.label, "engines.blobs.remove_copies");
    await handleBlobsOp("blobsAsk", { kind: "copies" }, h.ctx);
    assert.equal(blobsView(h.ctx).result!.unfinished!.remove.label, SURE_KEY);
    await runBlobsPending({ kind: "blobs", ask: held(h) as never }, h.ctx);
    assert.deepEqual(h.runs[1].args, ["engines", "blobs", "--clean-copies", "--format", "json"]);
  });

  it("retries only the leftover files once the models are gone", async () => {
    const h = harness((args) => (args.includes("--model") ? { ok: false, code: 1, json: { summary: "partly", models: ["a:8b"], remaining_models: [], failed: [{ name: "x" }], leftover_files: { "sha256-x": null } } } : withModels()(args)));
    await scanned(h);
    await handleBlobsOp("blobsPick", { path: STRAY, tag: "a:8b" }, h.ctx);
    await handleBlobsOp("blobsAsk", { kind: "models", act: "delete", path: STRAY }, h.ctx);
    await runBlobsPending({ kind: "blobs", ask: held(h) as never }, h.ctx);
    const row = blobsView(h.ctx).result!.stores[1];
    // The model that went is off the row; Try Again removes only what no model names.
    assert.deepEqual(row.models.map((m) => m.tag), ["b:4b", "hf.co/x/Y-GGUF:Q4_K_M"]);
    const memory = h.ctx.memory["engines.blobs"] as { rows: Record<string, { offers: { ask: unknown }[] }> };
    await runBlobsPending({ kind: "blobs", ask: memory.rows[STRAY.toLowerCase()].offers[0].ask as never, offer: true }, h.ctx);
    assert.deepEqual(h.runs[2].args, ["engines", "blobs", "--delete", "--store", STRAY, "--leftovers", "--format", "json"]);
  });

  it("a folder listed only for its leftovers offers Remove Leftover Files and Ignore, never whole Move, Delete or Use", async () => {
    const base = withModels();
    const h = harness((args) => {
      const reply = base(args) as unknown as { json: { stores: { active: boolean; leftovers?: unknown; leftovers_only?: boolean; models?: unknown[]; blob_count?: number }[] } };
      const json = JSON.parse(JSON.stringify(reply.json)) as typeof reply.json;
      for (const s of json.stores.filter((x) => !x.active)) {
        Object.assign(s, { leftovers: { count: 1, bytes: 5e6 }, leftovers_only: true, models: [], blob_count: 0 });
      }
      return { ...reply, json };
    });
    await scanned(h);
    const row = blobsView(h.ctx).result!.stores[1];
    assert.equal(row.leftover!.remove.label, "engines.blobs.remove_leftovers");
    assert.deepEqual(row.actions.map((a) => a.label), ["engines.blobs.ignore"]);
  });

  it("names a stopped move's copies as the cause of a blocked scan, with the button in the same card", async () => {
    const base = withModels();
    const h = harness((args) => {
      const reply = base(args) as unknown as { json: Record<string, unknown> };
      return { ...reply, json: { ...reply.json, blocked: "copies", partial_count: 1, unfinished: { count: 1, bytes: 5e6 } } };
    });
    await scanned(h);
    const r = blobsView(h.ctx).result!;
    assert.equal(r.blocked?.key, "engines.blobs.blocked.copies");
    assert.equal(r.unfinished!.remove.label, "engines.blobs.remove_copies");
  });

  it("a refusal for a stopped move's copies offers no retry; another run in progress offers Try Again", async () => {
    let code = "busy_copies";
    const h = harness((args) => (args.includes("--model") ? { ok: false, code: 2, json: { summary: "refused", code } } : withModels()(args)));
    await scanned(h);
    await handleBlobsOp("blobsPick", { path: STRAY, tag: "a:8b" }, h.ctx);
    await handleBlobsOp("blobsAsk", { kind: "models", act: "delete", path: STRAY }, h.ctx);
    await runBlobsPending({ kind: "blobs", ask: held(h) as never }, h.ctx);
    let out = blobsView(h.ctx).result!.stores[1].outcome!;
    assert.deepEqual([out.actions, out.say], [[], null]);
    code = "folders_busy";
    await handleBlobsOp("blobsAsk", { kind: "models", act: "delete", path: STRAY }, h.ctx);
    await runBlobsPending({ kind: "blobs", ask: held(h) as never }, h.ctx);
    out = blobsView(h.ctx).result!.stores[1].outcome!;
    assert.deepEqual(out.actions.map((a) => a.label), ["engines.blobs.try_again"]);
  });
});
