/*
 * Setup > Engine, the larger model through llama.cpp (enginesLlamacpp.ts): the card's view for each next step,
 * Install and Download behind the inline confirmation with the owner go-ahead, Use This Model and Stop Using through
 * the engine model setting, and the drive warning with its fix. The run service is a fake: nothing is downloaded,
 * installed or started.
 */
import * as assert from "node:assert/strict";
import { describe, it } from "node:test";

import { CliLlama } from "../../src/checks/kinds/engines";
import { RunOutcome, RunRequest } from "../../src/screens/runService";
import { ConfirmRequest, TabContext } from "../../src/screens/tab";
import { LLAMA_MOVE_ARGS, LLAMA_STATUS_ANCHOR, handleLlamaOp, isLlamaPending, llamaStatusCard, llamaView, runLlamaPending } from "../../src/screens/tabs/enginesLlamacpp";
import { t } from "./helpers";

const MODEL = "qwen4-35b-a3b@llama.cpp";

/** A llama.cpp status at *next*, the owner's PC class (8 GB card, 29 GB of memory). */
function status(next: CliLlama["next"], extra: Partial<CliLlama> = {}): CliLlama {
  return {
    model: MODEL, name: "Qwen4-35B-A3B (llama.cpp)", next, fit_reason: null, quant: "UD-IQ4_XS",
    card: { name: "RTX 3070", total_gb: 8.6, free_gb: 7.9 }, ram: { total_gb: 29.0, free_gb: 20.0 },
    server: { build: next === "install" ? null : next === "upgrade" ? 12969 : 12980, min_build: 12973, new_enough: next !== "install" && next !== "upgrade" },
    disk: { kind: "nvme", warning: null, free_gb: 400 },
    quants: [{ quant: "UD-IQ4_XS", download_gb: 32.04, fits: true, n_cpu_moe: 33, ram_need_gb: 21.4, downloaded: next === "ready", chosen: true },
      { quant: "UD-IQ2_XXS", download_gb: 23.39, fits: true, n_cpu_moe: 24, ram_need_gb: 12.0, downloaded: false, chosen: false }],
    ...extra,
  };
}

/** A fake host whose engines check carries *llama*; runs answer from `answer(args)`. */
function harness(llama: CliLlama | null, answer: (args: string[]) => Partial<RunOutcome> = () => ({})) {
  const runs: Omit<RunRequest, "tab" | "click">[] = [];
  const asked: ConfirmRequest[] = [];
  const checks: string[] = [];
  const ctx = {
    t, tab: "engines", project: null, dev: false, translation: true, option: () => false,
    check: (kind: string) => kind === "engines" ? { ok: true, data: { llamacpp: llama } } : null,
    requestCheck: (kind: string) => { checks.push(kind); },
    run: async (request: Omit<RunRequest, "tab" | "click">) => {
      runs.push(request);
      return { ok: true, code: 0, reason: "exit", json: null, log: null, summary: "done", ...answer(request.args) } as RunOutcome;
    },
    askConfirm: (r: ConfirmRequest) => { asked.push(r); return "c"; }, confirmData: () => null, clicked: true,
    ref: (f: string) => `ref:${f}`, refresh: () => undefined, memory: {} as Record<string, unknown>,
  } as unknown as TabContext;
  return { ctx, runs, asked, checks };
}

describe("Larger model through llama.cpp", () => {
  it("shows no card without a status or when no quant fits", () => {
    assert.equal(llamaView(harness(null).ctx), null);
    assert.equal(llamaView(harness(status("no_fit", { quants: [] })).ctx), null);
  });

  it("takes the same model's Ollama row into the card under one name, recommending what this PC can run", () => {
    const row = { tag: "qwen4:35b-a3b", modelId: "qwen4", version: "Qwen 4-35B-A3B", fits: false, license: "Apache-2.0" };
    const merged = llamaView(harness(status("download", { registry_id: "qwen4" })).ctx, [row])!;
    assert.equal(merged.name, "Qwen 4-35B-A3B");
    assert.deepEqual(merged.ollama, { tag: "qwen4:35b-a3b", license: "Apache-2.0" });
    assert.equal(merged.recommended, "split");
    assert.equal(llamaView(harness(status("download", { registry_id: "qwen4" })).ctx, [{ ...row, fits: true }])!.recommended, "ollama");
    // Without an id (an older tool) or without the model in the list, nothing is merged.
    assert.equal(llamaView(harness(status("download")).ctx, [row])!.ollama, null);
    assert.equal(llamaView(harness(status("download", { registry_id: "other" })).ctx, [row])!.ollama, null);
  });

  it("offers the next step in order: install, update, download, use; then Stop Using", () => {
    assert.equal(llamaView(harness(status("install")).ctx)!.step!.op, "llamaInstall");
    const upgrade = llamaView(harness(status("upgrade")).ctx)!;
    assert.deepEqual(upgrade.step, { op: "llamaInstall", label: "engines.llamacpp.upgrade", params: { min: 12973 } });
    const download = llamaView(harness(status("download")).ctx)!;
    assert.deepEqual(download.step, { op: "llamaDownload", label: "engines.llamacpp.download", params: { quant: "UD-IQ4_XS", size: "32.0 GB" } });
    assert.equal(download.quant.layers, 33);
    assert.equal(download.level, "neutral", "an optional offer is never a warning");
    assert.equal(llamaView(harness(status("ready")).ctx)!.step!.op, "llamaUse");
    const using = llamaView(harness(status("ready", { in_use: true })).ctx)!;
    assert.equal(using.step, null);
    assert.equal(using.stop!.op, "llamaStop");
    assert.equal(using.level, "ok");
  });

  it("a chosen model that is not ready says so, keeps Stop Using and offers its fix", async () => {
    // Files not found (after a folder change): the warning names the folder, and Stop Using is its fix.
    const h = harness(status("download", { in_use: true, folder: "H:\\new" }));
    const missing = llamaView(h.ctx)!;
    assert.deepEqual(missing.notReady, { key: "engines.llamacpp.in_use_no_files", params: { folder: "H:\\new" },
      button: { op: "llamaStop", label: "engines.llamacpp.stop" } });
    assert.equal(missing.stop!.op, "llamaStop");
    assert.equal(missing.step!.op, "llamaDownload");
    assert.equal(missing.level, "attention");
    await handleLlamaOp("llamaStop", null, h.ctx);
    assert.equal(h.runs.length, 1, "Stop Using runs while the model is not ready");
    // llama.cpp missing: the install step is the fix.
    const bare = llamaView(harness(status("install", { in_use: true })).ctx)!;
    assert.equal(bare.notReady!.key, "engines.llamacpp.in_use_no_program");
    assert.equal(bare.notReady!.button.op, "llamaInstall");
    // Not chosen: nothing to say, no Stop Using.
    const offer = llamaView(harness(status("download")).ctx)!;
    assert.equal(offer.notReady, null);
    assert.equal(offer.stop, null);
  });

  it("warns about a drive that is not NVMe, with the fix in the same card", () => {
    const v = llamaView(harness(status("download", { disk: { kind: "ssd", warning: "not_nvme", free_gb: 100 } })).ctx)!;
    assert.equal(v.diskWarning, "engines.llamacpp.slow_ssd");
    assert.equal(v.level, "attention");
  });

  it("names the folder and, without room, replaces Download with Choose Folder", async () => {
    const short = status("download", { folder: "F:\\Ollama\\saropa-llamacpp", folder_source: "ollama",
      disk: { kind: "nvme", warning: null, free_gb: 10.1, need_gb: 34, enough: false } });
    const h = harness(short);
    const v = llamaView(h.ctx)!;
    assert.deepEqual(v.places, [{ key: "engines.llamacpp.folder_next", path: "F:\\Ollama\\saropa-llamacpp" }]);
    assert.deepEqual(v.room, { key: "engines.llamacpp.room_short", params: { need: "34.0 GB", free: "10.1 GB" } });
    assert.equal(v.step, null, "a download that would be refused is not offered");
    assert.deepEqual(v.folderButtons.map((b) => b.op), ["llamaFolder"]);
    assert.equal(v.level, "attention");
    await handleLlamaOp("llamaDownload", null, h.ctx);
    assert.equal(h.asked.length, 0);
  });

  it("names a shared folder once, and two folders when llama.cpp is elsewhere", () => {
    const folder = "F:\\Ollama\\saropa-llamacpp";
    const here = { folder, target: folder, found: true, elsewhere: false, error: null, leftover: null };
    const same = llamaView(harness(status("download", { folder, program: here })).ctx)!;
    assert.deepEqual(same.places, [{ key: "engines.llamacpp.both_next", path: folder }]);
    assert.equal(same.move, null);
    const bare = llamaView(harness(status("install", { folder, program: { ...here, found: false } })).ctx)!;
    assert.deepEqual(bare.places, [{ key: "engines.llamacpp.both_planned", path: folder }]);
    const apart = llamaView(harness(status("download", { folder, program: { ...here, folder: "C:\\old", elsewhere: true } })).ctx)!;
    assert.deepEqual(apart.places.map((p) => p.path), ["C:\\old", folder]);
    // Not tried yet: an offer with its button, never a warning, and the destination is not said again.
    assert.deepEqual(apart.move, { warning: null, note: { key: "engines.llamacpp.move_offer", params: {} },
      button: { op: "llamaMove", label: "engines.llamacpp.move" } });
    assert.equal(apart.level, "neutral");
  });

  it("a failed move or a left-over copy is a warning with its button, and the click runs llamacpp move", async () => {
    const folder = "F:\\Ollama\\saropa-llamacpp";
    const failed = status("download", { folder, program: { folder: "C:\\old", target: folder, found: true, elsewhere: true,
      error: { code: "running" }, leftover: null } });
    const h = harness(failed, () => ({ ok: false, code: 2, json: { ok: false, recorded: true, summary: "running" } }));
    const v = llamaView(h.ctx)!;
    assert.equal(v.move!.warning!.key, "engines.llamacpp.move_failed.running");
    assert.equal(v.move!.button.op, "llamaMove");
    assert.equal(v.level, "attention");
    await handleLlamaOp("llamaMove", null, h.ctx);
    assert.deepEqual(h.runs[0].args, LLAMA_MOVE_ARGS);
    assert.ok(!h.runs[0].ownerGo, "a local move needs no go-ahead");
    assert.equal(llamaView(h.ctx)!.outcome, null, "a recorded failure comes with the status, not twice");
    assert.deepEqual(h.checks, ["engines"]);
    // A refusal the tool could not note is said on the click's own line.
    const unnoted = harness(failed, () => ({ ok: false, code: 2, json: { ok: false, recorded: false, summary: "Busy." } }));
    await handleLlamaOp("llamaMove", null, unnoted.ctx);
    assert.equal(llamaView(unnoted.ctx)!.outcome!.text, "Busy.");
    const old = llamaView(harness(status("download", { folder, program: { folder, target: folder, found: true,
      elsewhere: false, error: null, leftover: "C:\\old" } })).ctx)!;
    assert.equal(old.move!.button.label, "engines.llamacpp.remove_old");
    assert.equal(old.level, "attention");
    // Every folder still holding old files is named, not only the last move's.
    const both = llamaView(harness(status("download", { folder, program: { folder, target: folder, found: true,
      elsewhere: false, error: null, leftover: "C:\\old", leftovers: ["C:\\old", "D:\\older"] } })).ctx)!;
    assert.deepEqual(both.move!.warning, { key: "engines.llamacpp.leftover", params: { old: "C:\\old; D:\\older" } });
    // Nothing to move: a stale click runs nothing.
    const idle = harness(status("download"));
    await handleLlamaOp("llamaMove", null, idle.ctx);
    assert.equal(idle.runs.length, 0);
  });

  it("Choose Folder saves the picked folder; Use Default Folder undoes a choice", async () => {
    const chosen = status("download", { folder: "G:\\models", folder_source: "setting" });
    const h = harness(chosen);
    (h.ctx as { pickFile?: unknown }).pickFile = async () => "H:\\big";
    assert.deepEqual(llamaView(h.ctx)!.folderButtons.map((b) => b.op), ["llamaFolder", "llamaDefaultFolder"]);
    await handleLlamaOp("llamaFolder", null, h.ctx);
    await handleLlamaOp("llamaDefaultFolder", null, h.ctx);
    assert.deepEqual(h.runs.map((r) => r.args), [["llamacpp", "folder", "--set", "H:\\big", "--format", "json"],
      ["llamacpp", "folder", "--default", "--format", "json"]]);
    assert.ok(h.runs.every((r) => !r.ownerGo), "choosing a folder downloads nothing");
    assert.deepEqual(h.checks, ["engines", "engines"]);
  });

  it("Remove Old Copy is offered only once llama.cpp is in its folder; before that the button is Move llama.cpp", () => {
    // Fix (review): with llama.cpp still elsewhere, Remove Old Copy ran `llamacpp move`, which copied the program.
    const folder = "F:\\Ollama\\saropa-llamacpp";
    const apart = llamaView(harness(status("download", { folder, program: { folder: "C:\\old", target: folder, found: true,
      elsewhere: true, error: null, leftover: "D:\\older", leftovers: ["D:\\older"] } })).ctx)!;
    assert.deepEqual(apart.move, { warning: null, note: { key: "engines.llamacpp.move_offer", params: {} },
      button: { op: "llamaMove", label: "engines.llamacpp.move" } });
    // A recorded failed move still wins, with Move llama.cpp as its fix.
    const failed = llamaView(harness(status("download", { folder, program: { folder: "C:\\old", target: folder, found: true,
      elsewhere: true, error: { code: "failed", detail: "copying: disk full" }, leftover: "D:\\older" } })).ctx)!;
    assert.deepEqual([failed.move!.warning!.key, failed.move!.button.label],
      ["engines.llamacpp.move_failed.failed", "engines.llamacpp.move"]);
  });

  it("a folder change whose program move failed says it in the card, unless the status reports it", async () => {
    // Fix (review): the tool exited 0 after a failed move, so the card said nothing.
    const chosen = status("download", { folder: "G:\\models", folder_source: "setting" });
    const unrecorded = harness(chosen, () => ({ ok: false, code: 2, json: { ok: false, move: "busy", recorded: false,
      summary: "The folder is H:\\big. llama.cpp was not moved: busy." } }));
    (unrecorded.ctx as { pickFile?: unknown }).pickFile = async () => "H:\\big";
    await handleLlamaOp("llamaFolder", null, unrecorded.ctx);
    const line = llamaView(unrecorded.ctx)!.outcome!;
    assert.deepEqual([line.ok, line.text], [false, "The folder is H:\\big. llama.cpp was not moved: busy."]);
    // Recorded: the status brings the warning with Move llama.cpp, so the card does not say it twice.
    const recorded = harness(chosen, () => ({ ok: false, code: 2, json: { ok: false, move: "running", recorded: true,
      summary: "running" } }));
    await handleLlamaOp("llamaDefaultFolder", null, recorded.ctx);
    assert.equal(llamaView(recorded.ctx)!.outcome, null);
    assert.deepEqual(recorded.checks, ["engines"]);
  });

  it("files used from an older folder than the chosen one are said once, with Choose Folder… as the fix", () => {
    // Fix: after Choose Folder… a copy in an older noted folder was loaded with no word.
    const old = "F:\\Ollama\\saropa-llamacpp";
    const program = { folder: "H:\\big", target: "H:\\big", found: true, elsewhere: false, error: null, leftover: null };
    const v = llamaView(harness(status("ready", { folder: old, folder_source: "setting", target: "H:\\big",
      files_elsewhere: true, program })).ctx)!;
    assert.deepEqual(v.elsewhere, { key: "engines.llamacpp.files_elsewhere", params: { folder: old } });
    // The model files' folder is named in the warning only; llama.cpp keeps its own line.
    assert.deepEqual(v.places, [{ key: "engines.llamacpp.program_here", path: "H:\\big" }]);
    assert.deepEqual(v.folderButtons.map((b) => b.op), ["llamaFolder", "llamaDefaultFolder"]);
    assert.equal(v.level, "attention");
    // A started download continuing in the older folder has its own sentence.
    const started = llamaView(harness(status("download", { folder: old, folder_source: "setting", files_elsewhere: true })).ctx)!;
    assert.equal(started.elsewhere!.key, "engines.llamacpp.download_elsewhere");
    // No chosen folder (files used where they are by design) or an older tool: nothing is claimed.
    assert.equal(llamaView(harness(status("ready", { folder: old, folder_source: "ollama", files_elsewhere: true })).ctx)!.elsewhere, null);
    assert.equal(llamaView(harness(status("ready", { folder: old, folder_source: "setting" })).ctx)!.elsewhere, null);
  });

  it("a cancelled or missing folder picker ends in a line in the card", async () => {
    const h = harness(status("download", { folder: "G:\\models", folder_source: "ollama" }));
    await handleLlamaOp("llamaFolder", null, h.ctx);
    assert.equal(llamaView(h.ctx)!.outcome!.ok, false);
    (h.ctx as { pickFile?: unknown }).pickFile = async () => null;
    await handleLlamaOp("llamaFolder", null, h.ctx);
    assert.equal(llamaView(h.ctx)!.outcome!.text, "No folder chosen. Nothing changed.");
    assert.equal(h.runs.length, 0);
  });

  it("asks before a download and runs it only from the confirmation, with the go-ahead", async () => {
    const h = harness(status("download"));
    await handleLlamaOp("llamaDownload", null, h.ctx);
    assert.equal(h.runs.length, 0, "the click only asks");
    assert.equal(h.asked[0].anchor, "llamacpp");
    const data = h.asked[0].data;
    assert.ok(isLlamaPending(data));
    await runLlamaPending(data, h.ctx);
    assert.deepEqual(h.runs[0].args, ["llamacpp", "download", "--quant", "UD-IQ4_XS", "--format", "jsonl"]);
    assert.equal(h.runs[0].ownerGo, true);
    assert.deepEqual(h.checks, ["engines"]);
  });

  it("asks before an install and runs it with the go-ahead", async () => {
    const h = harness(status("upgrade"));
    await handleLlamaOp("llamaInstall", null, h.ctx);
    const data = h.asked[0].data;
    assert.ok(isLlamaPending(data));
    await runLlamaPending(data, h.ctx);
    assert.deepEqual(h.runs[0].args, ["llamacpp", "install", "--format", "jsonl"]);
    assert.equal(h.runs[0].ownerGo, true);
  });

  it("a stale click asks nothing, and a confirmation for another quant runs nothing", async () => {
    const h = harness(status("ready"));
    await handleLlamaOp("llamaDownload", null, h.ctx);
    await handleLlamaOp("llamaInstall", null, h.ctx);
    assert.equal(h.asked.length, 0);
    await runLlamaPending({ kind: "llamacpp", act: "download", quant: "UD-IQ1_S" }, harness(status("download")).ctx);
    assert.equal(h.runs.length, 0);
  });

  it("Use This Model and Stop Using write the engine model setting and read the status again", async () => {
    const h = harness(status("ready"));
    await handleLlamaOp("llamaUse", null, h.ctx);
    assert.deepEqual(h.runs[0].args, ["settings", "set", "shared", "shared.engine.model", JSON.stringify(MODEL)]);
    assert.ok(!h.runs[0].ownerGo, "a setting change needs no go-ahead");
    const using = harness(status("ready", { in_use: true }));
    await handleLlamaOp("llamaStop", null, using.ctx);
    assert.deepEqual(using.runs[0].args, ["settings", "set", "shared", "shared.engine.model", "null"]);
    assert.deepEqual(using.checks, ["engines"]);
  });

  // Owner: "a smaller model should be an option. show many options that suit the environment".
  it("lists every size with what it needs and a one-click choice; a size too big for the PC is folded", () => {
    const quants = [
      { quant: "UD-IQ4_XS", download_gb: 32.04, fits: true, n_cpu_moe: 33, ram_need_gb: 21.4, downloaded: true, chosen: true,
        fits_now: false, need_now_gb: 18.3, download_verified: true },
      { quant: "UD-IQ2_XXS", download_gb: 23.39, fits: true, n_cpu_moe: 24, ram_need_gb: 12.0, downloaded: false, chosen: false,
        fits_now: false, need_now_gb: 8.7, download_verified: true, small: true },
      { quant: "UD-IQ1_S", download_gb: 21.27, fits: true, n_cpu_moe: 20, ram_need_gb: 9.6, downloaded: false, chosen: false,
        fits_now: true, need_now_gb: 6.2, download_verified: true, small: true },
      { quant: "UD-Q8_K_XL", download_gb: 40.0, fits: false, n_cpu_moe: 40, ram_need_gb: 40.0, downloaded: false, chosen: false },
    ];
    const v = llamaView(harness(status("ready", { quants, ram: { total_gb: 27, free_gb: 6.1 } })).ctx)!;
    assert.deepEqual(v.sizes.fit.map((s) => s.quant), ["UD-IQ4_XS", "UD-IQ2_XXS", "UD-IQ1_S"]);
    assert.deepEqual(v.sizes.tooBig.map((s) => s.quant), ["UD-Q8_K_XL"]);
    assert.equal(v.sizes.fit[0].pick, null, "the chosen size has no button");
    assert.deepEqual(v.sizes.fit[2].pick, { op: "llamaQuant", label: "engines.llamacpp.size.use", params: { quant: "UD-IQ1_S" } });
    assert.equal(v.sizes.auto, true);
    // The chosen size does not fit the free memory now: a warning whose fix is the smaller size that does.
    assert.deepEqual(v.memory!.smaller, { op: "llamaQuant", label: "engines.llamacpp.size.use_smaller", params: { quant: "UD-IQ1_S", size: "21.3" } });
    assert.equal(v.level, "attention");
  });

  it("Use This Size stores the size; Choose Automatically only while a size is fixed; an unlisted size runs nothing", async () => {
    const h = harness(status("download"));
    await handleLlamaOp("llamaQuant", { quant: "UD-IQ2_XXS" }, h.ctx);
    assert.deepEqual(h.runs[0].args, ["llamacpp", "quant", "--set", "UD-IQ2_XXS", "--format", "json"]);
    assert.ok(!h.runs[0].ownerGo, "a setting change needs no go-ahead");
    await handleLlamaOp("llamaQuant", { quant: "UD-NOPE" }, h.ctx);
    await handleLlamaOp("llamaQuant", { quant: "UD-IQ4_XS" }, h.ctx);
    await handleLlamaOp("llamaQuantAuto", null, h.ctx);
    assert.equal(h.runs.length, 1, "unlisted, already chosen and already automatic run nothing");
    const fixed = harness(status("download", { quant_source: "setting" }));
    await handleLlamaOp("llamaQuantAuto", null, fixed.ctx);
    assert.deepEqual(fixed.runs[0].args, ["llamacpp", "quant", "--default", "--format", "json"]);
  });

  // Owner: "one button plus Advanced": the tool picks the way, and the card offers only that way's next step.
  it("offers one button for the picked way; Use This Way under Advanced switches it", async () => {
    const row = { tag: "qwen4:35b-a3b", modelId: "qwen4", version: "Qwen 4-35B-A3B", fits: true, license: null,
      installed: false, sizeText: "37.0 GB", level: null, word: null, inUse: false, fix: null };
    const h = harness(status("download", { registry_id: "qwen4" }));
    const whole = llamaView(h.ctx, [row])!;
    assert.equal(whole.way, "ollama", "the card holds it, so the whole model is picked");
    // The button names its card, so its question and run bar open there.
    assert.deepEqual([whole.main!.op, whole.main!.args, whole.main!.params!.size],
      ["download", { tag: row.tag, card: "llamacppOllama" }, "37.0 GB"]);
    assert.equal(llamaView(h.ctx, [{ ...row, installed: true }])!.main!.op, "makeDefault");
    assert.equal(llamaView(h.ctx, [{ ...row, installed: true, inUse: true }])!.main, null);
    await handleLlamaOp("llamaWay", { way: "split" }, h.ctx);
    assert.equal(llamaView(h.ctx, [row])!.main!.op, "llamaDownload");
    await handleLlamaOp("llamaWay", { way: "nonsense" }, h.ctx);
    assert.equal(llamaView(h.ctx, [row])!.way, "split", "an unknown way is ignored");
    assert.equal(h.runs.length, 0, "picking a way runs nothing");
    // A card too small for the whole model never takes that way, even when asked.
    const small = harness(status("download", { registry_id: "qwen4" }));
    await handleLlamaOp("llamaWay", { way: "ollama" }, small.ctx);
    const v = llamaView(small.ctx, [{ ...row, fits: false }])!;
    assert.equal(v.way, "split");
    assert.deepEqual(v.ways.map((w) => [w.id, w.pick, w.why]), [["split", null, null], ["ollama", null, "engines.llamacpp.whole_too_big"]]);
    // The split model in use stays the way until Stop Using.
    const using = llamaView(harness(status("ready", { registry_id: "qwen4", in_use: true })).ctx, [row])!;
    assert.deepEqual([using.way, using.main!.op], ["split", "llamaStop"]);
    assert.equal(using.ways.find((w) => w.id === "ollama")!.why, "engines.llamacpp.way_locked");
  });

  it("a warning on the Ollama row takes the button's place with the row's fix; split warnings stay out of it", () => {
    const fix = { op: "download", label: "engines.action.download_row", args: { tag: "qwen4:35b-a3b" } };
    const row = { tag: "qwen4:35b-a3b", modelId: "qwen4", version: "Qwen 4-35B-A3B", fits: true, license: null,
      installed: false, sizeText: "37.0 GB", level: "attention", word: "engines.model.state.not_installed", inUse: true, fix };
    const v = llamaView(harness(status("download", { registry_id: "qwen4", disk: { kind: "hdd", warning: "hdd", free_gb: 1, enough: false } })).ctx, [row])!;
    assert.equal(v.main, null);
    assert.deepEqual(v.warnings, [{ key: "engines.llamacpp.row_missing", params: {},
      buttons: [{ ...fix, args: { ...fix.args, card: "llamacppOllama" } }], row: true }]);
    assert.equal(v.diskWarning, null);
  });

  it("the Ollama row's warning and its fix show on the split way too", async () => {
    const fix = { op: "download", label: "engines.action.download_row", args: { tag: "qwen4:35b-a3b" } };
    const row = { tag: "qwen4:35b-a3b", modelId: "qwen4", version: "Qwen 4-35B-A3B", fits: true, license: null,
      installed: false, sizeText: "37.0 GB", level: "attention", word: "engines.model.state.not_installed", inUse: true, fix };
    const h = harness(status("download", { registry_id: "qwen4" }));
    await handleLlamaOp("llamaWay", { way: "split" }, h.ctx);
    const split = llamaView(h.ctx, [row])!;
    assert.equal(split.way, "split");
    assert.deepEqual(split.warnings, [{ key: "engines.llamacpp.row_missing_split", params: {},
      buttons: [{ ...fix, args: { ...fix.args, card: "llamacppOllama" } }], row: true }]);
    assert.equal(split.main!.op, "llamaDownload", "the split way's own step stays");
    assert.equal(split.level, "attention");
    // Fit not known: the same, with the row's Check Again.
    const recheck = { op: "recheckCard", label: "engines.action.recheck", args: { kind: "engines" } };
    const unknown = llamaView(h.ctx, [{ ...row, installed: true, fix: recheck }])!;
    assert.deepEqual(unknown.warnings, [{ key: "engines.llamacpp.row_unknown_split", params: {}, buttons: [recheck], row: true }]);
    // A default too big for the card (always the split way): the sentence says what to do.
    const big = { ...row, fits: false, level: "neutral", fix: null, fixText: "engines.model.fix.too_big" };
    const tooBig = llamaView(harness(status("download", { registry_id: "qwen4" })).ctx, [big])!;
    assert.deepEqual(tooBig.warnings, [{ key: "engines.llamacpp.row_too_big", params: {}, buttons: [] }]);
    // While the split model translates, the default is not used: nothing to warn about.
    assert.deepEqual(llamaView(harness(status("ready", { registry_id: "qwen4", in_use: true })).ctx, [big])!.warnings, []);
  });

  it("a way picked under Advanced ends when the default model changes", async () => {
    const row = { tag: "qwen4:35b-a3b", modelId: "qwen4", version: "Qwen 4-35B-A3B", fits: true, license: null,
      installed: true, sizeText: "37.0 GB", level: null, word: null, inUse: false, fix: null };
    // The engines check names the default model; the test changes it as Use This Model would.
    const llama = status("download", { registry_id: "qwen4" });
    const cli = { default: { tag: "qwen3.5:9b" } };
    const h = harness(llama);
    (h.ctx as unknown as { check: (kind: string) => unknown }).check = (kind) =>
      kind === "engines" ? { ok: true, data: { llamacpp: llama, cli } } : null;
    await handleLlamaOp("llamaWay", { way: "split" }, h.ctx);
    assert.equal(llamaView(h.ctx, [row])!.way, "split", "the pick holds while the default is the same");
    cli.default = { tag: row.tag };
    assert.equal(llamaView(h.ctx, [{ ...row, inUse: true }])!.way, "ollama");
    // Going back does not bring the old pick back.
    cli.default = { tag: "qwen3.5:9b" };
    assert.equal(llamaView(h.ctx, [row])!.way, "ollama");
    // Picking a size picks the split way, which a later default change ends the same way.
    await handleLlamaOp("llamaQuant", { quant: "UD-IQ2_XXS" }, h.ctx);
    assert.equal(llamaView(h.ctx, [row])!.way, "split");
    cli.default = { tag: row.tag };
    assert.equal(llamaView(h.ctx, [{ ...row, inUse: true }])!.way, "ollama");
  });

  it("switching the way drops a failed step's line, so it never gets the other way's button", async () => {
    const row = { tag: "qwen4:35b-a3b", modelId: "qwen4", version: "Qwen 4-35B-A3B", fits: true, license: null,
      installed: false, sizeText: "37.0 GB", level: null, word: null, inUse: false, fix: null };
    const h = harness(status("download", { registry_id: "qwen4" }), () => ({ ok: false, code: 1, summary: "Failed." }));
    await handleLlamaOp("llamaWay", { way: "split" }, h.ctx);
    await runLlamaPending({ kind: "llamacpp", act: "download", quant: "UD-IQ4_XS" }, h.ctx);
    assert.equal(llamaView(h.ctx, [row])!.outcome!.ok, false);
    await handleLlamaOp("llamaWay", { way: "ollama" }, h.ctx);
    assert.equal(llamaView(h.ctx, [row])!.outcome, null);
  });

  it("a llama.cpp whose build cannot be read is a warning with Install llama.cpp, on the split way only", () => {
    const server = { found: true, build: null, min_build: 12973, new_enough: false };
    const v = llamaView(harness(status("install", { server })).ctx)!;
    assert.deepEqual(v.warnings, [{ key: "engines.llamacpp.server_broken", params: {},
      buttons: [{ op: "llamaInstall", label: "engines.llamacpp.install" }] }]);
    assert.equal(v.main, null, "the warning holds the button");
    assert.equal(v.status, null);
    const row = { tag: "qwen4:35b-a3b", modelId: "qwen4", version: "Qwen 4-35B-A3B", fits: true, license: null,
      installed: false, sizeText: "37.0 GB", level: null, word: null, inUse: false, fix: null };
    assert.deepEqual(llamaView(harness(status("install", { server, registry_id: "qwen4" })).ctx, [row])!.warnings, []);
  });

  it("the download question names the size and folder, never the file code", async () => {
    const h = harness(status("download", { folder: "F:\\models" }));
    await handleLlamaOp("llamaDownload", null, h.ctx);
    assert.equal(h.asked[0].action, "Download Model");
    assert.ok(h.asked[0].text.includes("32.0 GB") && h.asked[0].text.includes("F:\\models"), h.asked[0].text);
    assert.ok(!/UD-|IQ\d/.test(h.asked[0].text + h.asked[0].action));
  });

  it("a failed download shows the tool's sentence and its log as a warning", async () => {
    const h = harness(status("download"), () => ({ ok: false, code: 1, json: { event: "refused", code: "disk", detail: "Not enough room." }, log: "x.log" }));
    await runLlamaPending({ kind: "llamacpp", act: "download", quant: "UD-IQ4_XS" }, h.ctx);
    const v = llamaView(h.ctx)!;
    assert.deepEqual(v.outcome, { text: "Not enough room.", ok: false, logRef: "ref:x.log", logPath: "x.log" });
    assert.equal(v.level, "attention");
  });

  it("a finished install says the tool's sentence and keeps its log in the card", async () => {
    const h = harness(status("install"), () => ({ summary: "Finished.", log: "run.log",
      json: { event: "done", detail: "llama.cpp build 13023 is installed.", log: "install.log" } }));
    await runLlamaPending({ kind: "llamacpp", act: "install", quant: null }, h.ctx);
    assert.deepEqual(llamaView(h.ctx)!.outcome,
      { text: "llama.cpp build 13023 is installed.", ok: true, logRef: "ref:install.log", logPath: "install.log" });
  });
});

/** A found program in its folder, as `llamacpp status` reports it. */
const program = (extra: Record<string, unknown> = {}) => ({ folder: "C:\\tools\\llama", target: "C:\\tools\\llama", found: true, elsewhere: false,
  error: null, leftover: null, ...extra });

describe("llama.cpp status card (This PC > Engine)", () => {
  const keys = (h: ReturnType<typeof harness>) => llamaStatusCard(h.ctx)!.facts.map((f) => f.key.replace("engines.llamastatus.", ""));

  it("green: installed, build 13023 against 12973, folder, starts; no fix button anywhere", () => {
    const h = harness(status("ready", { in_use: true, program: program(), server: { found: true, build: 13023, min_build: 12973, new_enough: true } }));
    const c = llamaStatusCard(h.ctx)!;
    assert.equal(c.level, "ok");
    assert.deepEqual(keys(h), ["installed", "build_ok", "folder_ok", "start_ok"]);
    assert.deepEqual(c.facts[1].params, { build: 13023, min: 12973 });
    assert.deepEqual(c.facts.flatMap((f) => f.fixes), []);
  });

  it("red, model in use, not installed: Set Up llama.cpp in the card, folder missing with Choose Folder beside the path", () => {
    const h = harness(status("install", { in_use: true, folder: "F:\\llama", folder_source: "setting",
      program: program({ found: false, folder: "F:\\llama" }), server: { found: false, build: null, min_build: 12973, new_enough: false } }));
    const c = llamaStatusCard(h.ctx)!;
    assert.equal(c.level, "problem");
    assert.deepEqual(keys(h), ["not_installed", "folder_missing"]);
    assert.equal(c.facts[0].fixes[0].label, "engines.llamastatus.setup");
    assert.deepEqual(c.facts[0].fixes[0].args, { card: LLAMA_STATUS_ANCHOR });
    assert.equal(c.facts[1].params.path, "F:\\llama");
    assert.equal(c.facts[1].fixes[0].op, "llamaFolder");
  });

  it("neutral, no model uses llama.cpp and it is missing: Not needed, Set Up stays offered, no warning", () => {
    const h = harness(status("no_fit", { server: { found: false, build: null, min_build: 12973, new_enough: false } }));
    const c = llamaStatusCard(h.ctx)!;
    assert.equal(c.level, "neutral");
    assert.equal(c.facts[0].key, "engines.llamastatus.not_needed");
    assert.equal(c.facts[0].fixes[0].op, "llamaInstall");
  });

  it("yellow, build older than needed: names both builds with Update llama.cpp", () => {
    const h = harness(status("upgrade", { in_use: true, program: program() }));
    const c = llamaStatusCard(h.ctx)!;
    assert.equal(c.level, "attention");
    const old = c.facts.find((f) => f.key === "engines.llamastatus.build_old")!;
    assert.deepEqual(old.params, { build: 12969, min: 12973 });
    assert.equal(old.fixes[0].label, "engines.llamastatus.update");
    // Start is not claimed for an old build: the build line already says what is wrong.
    assert.ok(!keys(h).includes("start_ok") && !keys(h).includes("start_fail"));
  });

  it("red, program on disk without a readable build: Could not start with Set Up Again", () => {
    const h = harness(status("install", { program: program(), server: { found: true, build: null, min_build: 12973, new_enough: false } }));
    const c = llamaStatusCard(h.ctx)!;
    assert.equal(c.level, "problem");
    assert.equal(c.facts.find((f) => f.key === "engines.llamastatus.start_fail")!.fixes[0].label, "engines.llamastatus.setup_again");
  });

  it("every non-green fact carries a fix, in every state", () => {
    const states = [status("install", { in_use: true, program: program({ found: false }), server: { found: false, build: null, min_build: 12973, new_enough: false } }),
      status("upgrade", { in_use: true, program: program() }),
      status("install", { program: program(), server: { found: true, build: null, min_build: 12973, new_enough: false } })];
    for (const st of states) {
      for (const f of llamaStatusCard(harness(st).ctx)!.facts) {
        assert.ok(f.level === "ok" || f.level === "neutral" ? true : f.fixes.length > 0, f.key);
      }
    }
  });

  it("checking before the first engines result; nothing claimed from a tool without llama.cpp status", () => {
    const none = { check: () => null, memory: {} } as unknown as Parameters<typeof llamaStatusCard>[0];
    assert.equal(llamaStatusCard(none)!.level, "checking");
    assert.equal(llamaStatusCard(harness(null).ctx), null);
  });

  it("a failed Set Up shows the tool's words and log in the card", async () => {
    const h = harness(status("install", { in_use: true }), () => ({ ok: false, code: 1, json: { detail: "GitHub could not be reached." }, log: "i.log" }));
    await runLlamaPending({ kind: "llamacpp", act: "install", quant: null }, h.ctx);
    const c = llamaStatusCard(h.ctx)!;
    assert.equal(c.failure!.text, "GitHub could not be reached.");
    assert.equal(c.failure!.logRef, "ref:i.log");
  });

  it("Set Up asks in the status card, also when no model size fits this PC", async () => {
    const h = harness(status("no_fit", { quants: [], server: { found: false, build: null, min_build: 12973, new_enough: false } }));
    await handleLlamaOp("llamaInstall", { card: LLAMA_STATUS_ANCHOR }, h.ctx);
    assert.equal(h.asked.length, 1);
    assert.equal(h.asked[0].anchor, LLAMA_STATUS_ANCHOR);
    // Without the card's name the larger-model card keeps the question.
    await handleLlamaOp("llamaInstall", null, h.ctx);
    assert.equal(h.asked[1].anchor, "llamacpp");
  });

  it("Update is refused while the program is current and the status offers no install", async () => {
    const h = harness(status("ready", { program: program() }));
    await handleLlamaOp("llamaInstall", { card: LLAMA_STATUS_ANCHOR }, h.ctx);
    assert.equal(h.asked.length, 0);
  });
});
