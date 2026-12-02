/*
 * Setup > Engines, Ollama program folder (enginesProgram.ts): choose a folder, its read-only check, Move Ollama behind
 * the inline confirmation, Finish Recovery, and the fix beside every warning. The run service is a fake: no process
 * starts, nothing is downloaded and Ollama is never touched.
 */
import * as assert from "node:assert/strict";
import { describe, it } from "node:test";

import { RunOutcome, RunRequest } from "../../src/screens/runService";
import { ConfirmRequest, TabContext } from "../../src/screens/tab";
import { handleProgramOp, isProgramPending, programView, runProgramPending } from "../../src/screens/tabs/enginesProgram";
import { t } from "./helpers";

const OLD = "D:\\Ollama";
const NEW = "E:\\Apps\\Ollama";

type Unfinished = { old_dir: string; target: string; state: string } | null;

/** A fake host: the engines status names the install folder; runs answer from `answer(args)`. */
function harness(answer: (args: string[]) => Partial<RunOutcome>, opts: { windows?: boolean; unfinished?: Unfinished; picked?: string | null } = {}) {
  const runs: Omit<RunRequest, "tab" | "click">[] = [];
  const asked: ConfirmRequest[] = [];
  const checks: string[] = [];
  const ctx = {
    t, tab: "engines", project: null, dev: false, translation: true, option: () => false,
    check: (kind: string) => kind === "engines" ? { ok: true, data: { cli: {
      ollama_install: { executable: `${OLD}\\ollama.exe`, install_dir: OLD },
      program_move: { windows: opts.windows ?? true, unfinished: opts.unfinished ?? null } } } } : null,
    requestCheck: (kind: string) => { checks.push(kind); },
    run: async (request: Omit<RunRequest, "tab" | "click">) => {
      runs.push(request);
      return { ok: true, code: 0, reason: "exit", json: null, log: null, summary: "done", ...answer(request.args) } as RunOutcome;
    },
    askConfirm: (r: ConfirmRequest) => { asked.push(r); return "c"; }, confirmData: () => null, clicked: true,
    ref: (f: string) => `ref:${f}`, refresh: () => undefined, memory: {} as Record<string, unknown>,
    pickFile: async () => (opts.picked === undefined ? NEW : opts.picked),
    revealFolder: async () => true,
  } as unknown as TabContext;
  return { ctx, runs, asked, checks };
}

const READY = { json: { state: "ready", target: NEW, download: "2.0 GB", summary: "Ready to move." } };
const refused = (code: string) => ({ ok: false, code: 2, json: { state: "refused", code, summary: `refused ${code}` } });

describe("Ollama program folder", () => {
  it("shows nothing off Windows, and the folder with Choose New Folder on Windows", () => {
    assert.equal(programView(harness(() => ({}), { windows: false }).ctx), null);
    const v = programView(harness(() => ({})).ctx)!;
    assert.equal(v.folder, OLD);
    assert.equal(v.choose.op, "programChoose");
    assert.equal(v.move, null);
    assert.equal(v.level, "ok");
  });

  it("checks a picked folder at once, read only, then offers Move Ollama with the download size", async () => {
    const h = harness(() => READY);
    await handleProgramOp("programChoose", null, h.ctx);
    assert.deepEqual(h.runs[0].args, ["engines", "ollama-move", "--to", NEW, "--dry-run", "--format", "json"]);
    assert.ok(!h.runs[0].ownerGo, "a check never carries the go-ahead");
    const v = programView(h.ctx)!;
    assert.deepEqual(v.move, { op: "programAsk", label: "engines.program.move", params: { size: "2.0 GB" } });
  });

  it("asks inline before the move and runs it only from the confirmation, with the go-ahead", async () => {
    const h = harness((args) => (args.includes("--dry-run") ? READY : { json: { state: "moved", summary: "moved" } }));
    await handleProgramOp("programChoose", null, h.ctx);
    await handleProgramOp("programAsk", null, h.ctx);
    assert.equal(h.runs.length, 1, "the click on Move Ollama only asks");
    assert.equal(h.asked[0].anchor, "program");
    const data = h.asked[0].data;
    assert.ok(isProgramPending(data));
    await runProgramPending(data, h.ctx);
    assert.deepEqual(h.runs[1].args, ["engines", "ollama-move", "--to", NEW, "--format", "json"]);
    assert.equal(h.runs[1].ownerGo, true);
    assert.deepEqual(h.checks, ["engines"]);
    assert.equal(programView(h.ctx)!.outcome?.ok, true);
  });

  it("a confirmation for another folder than the checked one runs nothing", async () => {
    const h = harness(() => READY);
    await handleProgramOp("programChoose", null, h.ctx);
    await runProgramPending({ kind: "program", act: "move", target: "C:\\Elsewhere" }, h.ctx);
    assert.equal(h.runs.length, 1);
  });

  it("every refusal carries its fix in the card", async () => {
    const cases: Record<string, string> = { models_inside: "programModels", other_files: "programOpen", target_not_empty: "programChoose",
      job_running: "programRecheck", model_loaded: "programRecheck", download_low_space: "programRecheck", unfinished: "programRecover" };
    for (const [code, op] of Object.entries(cases)) {
      const h = harness(() => refused(code));
      await handleProgramOp("programChoose", null, h.ctx);
      const v = programView(h.ctx)!;
      assert.equal(v.level, "attention", code);
      assert.equal(v.move, null, code);
      assert.ok(v.check!.fixes.some((b) => b.op === op), `${code} offers ${op}`);
    }
  });

  it("a move that stopped part way offers Finish Recovery, confirmed, with the go-ahead", async () => {
    const h = harness(() => ({ json: { state: "recovered", summary: "back" } }), { unfinished: { old_dir: OLD, target: NEW, state: "quit" } });
    const v = programView(h.ctx)!;
    assert.equal(v.level, "attention");
    assert.equal(v.unfinished?.recover.op, "programRecover");
    await handleProgramOp("programRecover", null, h.ctx);
    const data = h.asked[0].data;
    assert.ok(isProgramPending(data));
    await runProgramPending(data, h.ctx);
    assert.deepEqual(h.runs[0].args, ["engines", "ollama-move", "--recover", "--format", "json"]);
    assert.equal(h.runs[0].ownerGo, true);
  });

  it("a cancelled picker changes nothing and starts no run", async () => {
    const h = harness(() => READY, { picked: null });
    await handleProgramOp("programChoose", null, h.ctx);
    assert.equal(h.runs.length, 0);
    assert.equal(programView(h.ctx)!.check, null);
  });
});
