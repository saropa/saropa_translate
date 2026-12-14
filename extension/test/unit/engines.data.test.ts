/*
 * Setup > Engine, Ollama logs and downloads (enginesData.ts): sizes from the status, Move behind one click (picker,
 * read-only check, move), Undo Move, the inline question before anything is deleted, and the fix beside every
 * warning. The run service is a fake: no process starts, no file is touched and Ollama is never asked.
 */
import * as assert from "node:assert/strict";
import { describe, it } from "node:test";

import { CliOllamaData } from "../../src/checks/kinds/engines";
import { RunOutcome, RunRequest } from "../../src/screens/runService";
import { ConfirmRequest, TabContext } from "../../src/screens/tab";
import { DataPending, dataView, handleDataOp, isDataPending, runDataPending } from "../../src/screens/tabs/enginesData";
import { t } from "./helpers";

const FOLDER = "C:\\Users\\x\\AppData\\Local\\Ollama";
const NEW = "D:\\OllamaData";
const BACKUP = `${FOLDER}.before-move-20261211-101500`;

/** The status facts, with overrides. */
function data(over: Partial<CliOllamaData> = {}): CliOllamaData {
  const log = { path: `${FOLDER}\\server.log`, bytes: 200_000_000, size: "200 MB", in_use: true };
  return { windows: true, folder: FOLDER, linked_to: null, target_missing: false, unfinished: null, copies: [],
    sizes: { exists: true, error: null, total: "505 MB", logs: "504 MB", downloads: "0 B", cleanable: "304 MB",
      cleanable_bytes: 304_000_000, files: [log], large_in_use: [log] }, ...over };
}

/** A fake host: the status carries `facts`; runs answer from `answer(args)`. */
function harness(answer: (args: string[]) => Partial<RunOutcome>,
                 opts: { facts?: CliOllamaData; picked?: string | null; askEvery?: boolean; busy?: boolean } = {}) {
  const runs: Omit<RunRequest, "tab" | "click">[] = [];
  const asked: ConfirmRequest[] = [];
  const tokens = new Map<string, unknown>();
  const ctx = {
    t, tab: "engines", project: null, dev: false, translation: true,
    option: (key: string) => key === "run.confirmWrites" && !!opts.askEvery,
    check: (kind: string) => kind === "engines" ? { ok: true, data: { cli: { ollama_data: opts.facts ?? data() } } } : null,
    requestCheck: () => undefined,
    run: async (request: Omit<RunRequest, "tab" | "click">) => {
      runs.push(request);
      return { ok: true, code: 0, reason: "exit", json: null, log: null, summary: "done", ...answer(request.args) } as RunOutcome;
    },
    askConfirm: (r: ConfirmRequest) => { asked.push(r); return "c"; }, confirmData: () => null, clicked: true,
    oneClick: (key: string, d: unknown) => { tokens.set(key, d); return `token:${key}`; },
    modelBusy: () => !!opts.busy,
    ref: (f: string) => `ref:${f}`, refresh: () => undefined, memory: {} as Record<string, unknown>,
    pickFile: async () => (opts.picked === undefined ? NEW : opts.picked),
  } as unknown as TabContext;
  return { ctx, runs, asked, tokens };
}

const moveClick: DataPending = { kind: "ollamaData", act: "move" };
const ready = (args: string[]) => (args.includes("--dry-run") ? { json: { state: "ready", summary: "Ready." } }
  : { json: { state: "moved", summary: "Moved." } });

describe("Ollama logs and downloads", () => {
  it("shows sizes, Clean Up, Clear Current Log and the move, with nothing marked", () => {
    const v = dataView(harness(() => ({})).ctx)!;
    assert.equal(v.total, "505 MB");
    assert.equal(v.clean?.params?.size, "304 MB");
    assert.equal(v.bigLog?.button.op, "dataClearLog");
    assert.ok(v.move?.token);
    assert.equal(v.undo, null);
    assert.equal(v.level, "ok");
  });

  it("moves on one click: picker, read-only check, then the move with the go-ahead and no question", async () => {
    const h = harness(ready);
    await runDataPending(moveClick, h.ctx);
    assert.deepEqual(h.runs[0].args, ["engines", "ollama-data-move", "--to", NEW, "--dry-run", "--format", "json"]);
    assert.ok(!h.runs[0].ownerGo);
    assert.deepEqual(h.runs[1].args, ["engines", "ollama-data-move", "--to", NEW, "--format", "json"]);
    assert.equal(h.runs[1].ownerGo, true);
    assert.equal(h.asked.length, 0);
    assert.equal(dataView(h.ctx)!.outcome?.text, "Moved.");
  });

  it("asks first when every file change asks", async () => {
    const h = harness(ready, { askEvery: true });
    await runDataPending(moveClick, h.ctx);
    assert.equal(h.runs.length, 1);
    const pending = h.asked[0].data;
    assert.ok(isDataPending(pending));
    await runDataPending(pending, h.ctx);
    assert.equal(h.runs[1].ownerGo, true);
  });

  it("a cancelled picker runs nothing and says so", async () => {
    const h = harness(ready, { picked: null });
    await runDataPending(moveClick, h.ctx);
    assert.equal(h.runs.length, 0);
    assert.ok(dataView(h.ctx)!.outcome?.ok);
  });

  it("a refused folder offers another folder; a busy refusal offers Try Again", async () => {
    for (const [code, label] of [["target_not_empty", "engines.data.choose_other"], ["model_loaded", "engines.data.try_again"]]) {
      const h = harness(() => ({ ok: false, code: 2, json: { state: "refused", code, summary: "No." } }));
      await runDataPending(moveClick, h.ctx);
      const v = dataView(h.ctx)!;
      assert.equal(v.level, "attention");
      assert.equal(v.outcome?.fixes[0].label, label);
      assert.ok(v.outcome?.fixes[0].token);
      assert.equal(v.move, null, "the fix replaces the move button: one button per act");
    }
  });

  it("waits for this window's translation before closing Ollama", async () => {
    const h = harness(ready, { busy: true });
    await runDataPending(moveClick, h.ctx);
    assert.equal(h.runs.length, 0);
    assert.equal(dataView(h.ctx)!.outcome?.fixes[0].label, "engines.data.try_again");
  });

  it("a moved folder offers Undo Move, not the move; Undo carries the go-ahead", async () => {
    const h = harness(() => ({}), { facts: data({ linked_to: NEW, copies: [{ path: BACKUP, bytes: 1, size: "1 B" }] }) });
    const v = dataView(h.ctx)!;
    assert.equal(v.move, null);
    assert.ok(v.undo?.token);
    assert.equal(v.level, "ok");
    await runDataPending({ kind: "ollamaData", act: "undo" }, h.ctx);
    assert.deepEqual(h.runs[0].args, ["engines", "ollama-data-move", "--undo", "--format", "json"]);
    assert.equal(h.runs[0].ownerGo, true);
  });

  it("Clean Up asks with the size, then deletes without the go-ahead", async () => {
    const h = harness(() => ({}));
    handleDataOp("dataClean", null, h.ctx);
    assert.equal(h.runs.length, 0);
    assert.ok(h.asked[0].text.includes("304 MB"));
    // Irreversible (deleted files cannot be restored): the question is NOT direct, so the first click only asks and
    // the card's confirm button is the go-ahead. Marking it direct would delete on the first click.
    assert.notEqual(h.asked[0].direct, true);
    await runDataPending(h.asked[0].data as DataPending, h.ctx);
    assert.deepEqual(h.runs[0].args, ["engines", "ollama-data", "--clean", "--format", "json"]);
    assert.ok(!h.runs[0].ownerGo);
  });

  it("Clear Current Log asks, then restarts Ollama with the go-ahead", async () => {
    const h = harness(() => ({}));
    handleDataOp("dataClearLog", null, h.ctx);
    // Irreversible as well (the log is deleted): the first click asks, it never acts.
    assert.notEqual(h.asked[0].direct, true);
    await runDataPending(h.asked[0].data as DataPending, h.ctx);
    assert.deepEqual(h.runs[0].args, ["engines", "ollama-data", "--clean", "--current-logs", "--format", "json"]);
    assert.equal(h.runs[0].ownerGo, true);
  });

  it("Delete Old Copy asks only for a copy the status lists", () => {
    const h = harness(() => ({}), { facts: data({ copies: [{ path: BACKUP, bytes: 1, size: "1 B" }] }) });
    handleDataOp("dataDeleteCopy", { path: "C:\\Windows" }, h.ctx);
    assert.equal(h.asked.length, 0);
    handleDataOp("dataDeleteCopy", { path: BACKUP }, h.ctx);
    assert.ok(h.asked[0].text.includes(BACKUP));
    // An irreversible delete keeps asking; it is never redeemed by the first click.
    assert.notEqual(h.asked[0].direct, true);
  });

  it("an unfinished move offers Finish Recovery and nothing else that changes files", () => {
    const h = harness(() => ({}), { facts: data({ unfinished: { op: "move", source: FOLDER, target: NEW } }) });
    const v = dataView(h.ctx)!;
    assert.ok(v.unfinished?.button?.token);
    assert.equal(v.move, null);
    assert.equal(v.clean, null);
    assert.equal(v.level, "attention");
  });

  it("a missing destination offers Undo Move when a backup is kept, else a sentence", () => {
    const withBackup = harness(() => ({}), { facts: data({ linked_to: NEW, target_missing: true, copies: [{ path: BACKUP, bytes: 1, size: "1 B" }] }) });
    assert.ok(dataView(withBackup.ctx)!.missing?.button?.token);
    const without = harness(() => ({}), { facts: data({ linked_to: NEW, target_missing: true }) });
    assert.equal(dataView(without.ctx)!.missing?.button, null);
  });

  it("Ollama left closed after a cleanup offers Start Ollama", async () => {
    const h = harness(() => ({ ok: false, code: 1, json: { state: "failed", code: "not_started", summary: "Closed." } }));
    await runDataPending({ kind: "ollamaData", act: "clearLog" }, h.ctx);
    assert.equal(dataView(h.ctx)!.outcome?.fixes[0].label, "engines.data.start");
  });
});
