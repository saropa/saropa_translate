/*
 * Setup > Engine, folder rows (enginesFolders.ts): every folder is a row with its full path, size and drive's free
 * space, the buttons that change it sit on that row, Change Folder and Use Default Folder set the user's OLLAMA_MODELS
 * themselves with an exact Undo, and a refusal is said on the row with what to do. The run service is a fake: no
 * process starts and the real variable is never read or written.
 */
import * as assert from "node:assert/strict";
import { describe, it } from "node:test";
import * as os from "os";
import * as path from "path";

import { RunOutcome, RunRequest } from "../../src/screens/runService";
import { TabContext } from "../../src/screens/tab";
import { FOLDERS_ANCHOR, FOLDER_OPS, foldersView, handleFolderOp, runFolderPending } from "../../src/screens/tabs/enginesFolders";
import { handleLlamaOp, llamaView } from "../../src/screens/tabs/enginesLlamacpp";
import { t } from "./helpers";

const STORE = "F:\\Ollama";
const NEW = "G:\\Models";

const folder = (id: string, p: string, over: Record<string, unknown> = {}) =>
  ({ id, path: p, exists: true, size_bytes: 1, size_text: "120.0 GB", free_bytes: 1, free_text: "7.4 GB", drive: "F:", ...over });

/** A fake host with the engines status (and an optional llama.cpp status); runs answer from `answer(args)`. */
function harness(answer: (args: string[]) => Partial<RunOutcome>, opts: { windows?: boolean; low?: boolean; store?: string;
  picked?: string | null; llama?: Record<string, unknown> | null; folders?: unknown[] } = {}) {
  const runs: Omit<RunRequest, "tab" | "click">[] = [];
  const checks: string[] = [];
  const store = opts.store ?? STORE;
  const ctx = {
    t, tab: "engines", project: null, dev: false, translation: true, option: () => false,
    check: (kind: string) => kind === "engines" ? { ok: true, data: { cli: {
      disk: { store, free_text: "7.4 GB", low: opts.low === true },
      folders: opts.folders ?? [folder("ollama_models", store), folder("hub_logs", "D:\\hub\\logs", { size_text: "3.0 MB", drive: "D:" }),
        folder("hub_cache", "D:\\hub\\cache", { exists: false, size_text: null, size_bytes: null, drive: "D:" })],
      program_move: { windows: opts.windows ?? true, unfinished: null } }, llamacpp: opts.llama ?? null } } : null,
    requestCheck: (kind: string) => { checks.push(kind); },
    run: async (request: Omit<RunRequest, "tab" | "click">) => {
      runs.push(request);
      return { ok: true, code: 0, reason: "exit", json: null, log: null, summary: "done", ...answer(request.args) } as RunOutcome;
    },
    askConfirm: () => "c", confirmData: () => null, clicked: true,
    ref: (f: string) => `ref:${f}`, refresh: () => undefined, memory: {} as Record<string, unknown>,
    pickFile: async () => (opts.picked === undefined ? NEW : opts.picked),
    revealFolder: async () => true,
  } as unknown as TabContext;
  return { ctx, runs, checks };
}

const set = (over: Record<string, unknown> = {}) => ({ json: { schema: "engines-model-folder.v1", ok: true, code: null, folder: NEW,
  previous: STORE, changed: true, ...over } });

/** The harness with the log folders the tool reports (log-file sizes) and a recorded confirmation. */
function logHarness(answer: (args: string[]) => Partial<RunOutcome>, files = 3) {
  const logs = [folder("hub_logs", "D:\\hub\\logs", { size_text: "4.2 GB", files, drive: "D:" }),
    folder("ollama_logs", "C:\\Ollama", { size_text: "1.0 GB", files: 2, drive: "C:" })];
  const h = harness(answer, { folders: [folder("ollama_models", STORE)] });
  const asked: { text: string; action: string; data: unknown }[] = [];
  const base = h.ctx.check;
  (h.ctx as unknown as { check: unknown }).check = (kind: string) => {
    const c = (base as (k: string) => unknown)(kind) as { data: { cli: Record<string, unknown> } } | null;
    if (c) { c.data.cli.log_folders = logs; }
    return c;
  };
  (h.ctx as unknown as { askConfirm: unknown }).askConfirm = (r: { text: string; action: string; data: unknown }) => { asked.push(r); return "c"; };
  return { ...h, asked };
}

/** The harness with the tool's data folder row and (when `files` > 0) the old per-user folder that still holds files. */
function dataHarness(answer: (args: string[]) => Partial<RunOutcome>, files: number) {
  const h = harness(answer, { folders: [folder("ollama_models", STORE), folder("hub_data", "G:\\Models\\saropa-translate-data", { drive: "G:" })] });
  const base = h.ctx.check;
  const root = { new: "G:\\Models\\saropa-translate-data", default: "F:\\Ollama\\saropa-translate-data",
    old: "C:\\Users\\u\\AppData\\Local\\saropa-translate", files, bytes_text: "1.0 GB" };
  (h.ctx as unknown as { check: unknown }).check = (kind: string) => {
    const c = (base as (k: string) => unknown)(kind) as { data: { cli: Record<string, unknown> } } | null;
    if (c) { c.data.cli.data_root = root; }
    return c;
  };
  (h.ctx as unknown as { setDataFolder: unknown }).setDataFolder = async () => true;
  return h;
}

describe("folder rows: the data step's result shows once, on the clicked row", () => {
  const rowsOf = (h: ReturnType<typeof dataHarness>) => foldersView(h.ctx, null).rows;
  const shown = (h: ReturnType<typeof dataHarness>) => rowsOf(h).filter((r) => r.id.startsWith("hub_data") && r.outcome).map((r) => r.id);

  it("Move Files shows its result on the old-folder row only", async () => {
    const h = dataHarness(() => ({ json: { moved: 3, left: [] } }), 3);
    await handleFolderOp("dataMove", null, h.ctx);
    assert.deepEqual(shown(h), ["hub_data_old"]);
    assert.match(rowsOf(h).find((r) => r.id === "hub_data_old")!.outcome!.text, /3 files moved/);
  });

  it("Change Folder and Use Default Folder show their result on the data folder row only", async () => {
    const h = dataHarness(() => ({}), 3);
    await handleFolderOp("dataFolderChange", null, h.ctx);
    assert.deepEqual(shown(h), ["hub_data"]);
    await handleFolderOp("dataFolderDefault", null, h.ctx);
    assert.deepEqual(shown(h), ["hub_data"]);
  });

  it("a click on the data row after a Move moves the result back to the data row", async () => {
    const h = dataHarness(() => ({ json: { moved: 3, left: [] } }), 3);
    await handleFolderOp("dataMove", null, h.ctx);
    await handleFolderOp("dataFolderDefault", null, h.ctx);
    assert.deepEqual(shown(h), ["hub_data"]);
  });

  it("falls back to the data folder row once the old-folder row is gone after a full move", async () => {
    const h = dataHarness(() => ({ json: { moved: 3, left: [] } }), 3);
    await handleFolderOp("dataMove", null, h.ctx);
    // The next status reads no files left in the old folder: that row disappears and the answer must not.
    const gone = dataHarness(() => ({}), 0);
    gone.ctx.memory = h.ctx.memory;
    assert.deepEqual(rowsOf(gone).filter((r) => r.id === "hub_data_old"), []);
    assert.deepEqual(shown(gone), ["hub_data"]);
  });
});

describe("folder rows: Clean Logs on the log rows", () => {
  it("shows both log folders with their size and one Clean Logs button on the first", () => {
    const rows = foldersView(logHarness(() => ({})).ctx, null).rows.filter((r) => r.id.endsWith("_logs"));
    assert.deepEqual(rows.map((r) => r.id), ["hub_logs", "ollama_logs"]);
    assert.equal(rows[0].size, "4.2 GB");
    assert.deepEqual(rows[0].buttons.map((b) => b.op), ["logsClean"]);
    assert.equal(rows[1].buttons.length, 0);
  });

  it("offers nothing to clean while every folder holds only its newest log", () => {
    const h = logHarness(() => ({}), 1);
    const c = (h.ctx.check as (k: string) => unknown)("engines") as unknown as { data: { cli: { log_folders: { files: number }[] } } };
    c.data.cli.log_folders.forEach((f) => { f.files = 1; });
    assert.equal(foldersView(h.ctx, null).rows.find((r) => r.id === "hub_logs")!.buttons.length, 0);
  });

  it("asks inline first (a read-only run), naming the files and the room, and deletes nothing yet", async () => {
    const h = logHarness((args) => ({ json: { removable: "4.0 GB", removable_count: 5,
      folders: [{ path: "D:\\hub\\logs", remove: [1, 2, 3] }, { path: "C:\\Ollama", remove: [1, 2] }] }, ok: args.includes("--dry-run") }));
    await handleFolderOp("logsClean", null, h.ctx);
    assert.deepEqual(h.runs.map((r) => r.args.includes("--dry-run")), [true]);
    assert.equal(h.asked.length, 1);
    assert.match(h.asked[0].text, /5 old log files.*D:\\hub\\logs, C:\\Ollama.*4\.0 GB/);
    assert.match(h.asked[0].text, /cannot be restored/);
  });

  it("says plainly when there is nothing to delete", async () => {
    const h = logHarness(() => ({ json: { removable: "0 B", removable_count: 0, folders: [] } }));
    await handleFolderOp("logsClean", null, h.ctx);
    assert.equal(h.asked.length, 0);
    assert.match(foldersView(h.ctx, null).rows.find((r) => r.id === "hub_logs")!.outcome!.text, /No old log files/);
  });

  it("after the confirm, says what was freed, the new size and the file a program kept", async () => {
    const h = logHarness(() => ({ json: { freed: "4.0 GB", folders: [
      { size_after_bytes: 200_000_000, in_use: [{ path: "C:\\Ollama\\server.log", bytes: 5 }] },
      { size_after_bytes: 100_000_000 }] } }));
    await runFolderPending({ kind: "folderLogs" }, h.ctx);
    const out = foldersView(h.ctx, null).rows.find((r) => r.id === "hub_logs")!.outcome!;
    assert.match(out.text, /Freed 4\.0 GB.*300\.0 MB/);
    assert.match(out.text, /C:\\Ollama\\server\.log was kept because a program is using it/);
    assert.equal(out.ok, false);
    assert.ok(!h.runs[0].args.includes("--dry-run"));
  });

  it("a run that cannot start releases the card and says what to do", async () => {
    const h = logHarness(() => ({}));
    (h.ctx as unknown as { run: unknown }).run = async () => { throw new Error("boom"); };
    await handleFolderOp("logsClean", null, h.ctx);
    const row = foldersView(h.ctx, null).rows.find((r) => r.id === "hub_logs")!;
    assert.equal(row.busy, false);
    assert.match(row.outcome!.text, /boom/);
  });
});

describe("folder rows: path, size, free space and the buttons on the row", () => {
  it("lists every hub folder with its full path, size and drive's free space", () => {
    const v = foldersView(harness(() => ({})).ctx, null);
    assert.deepEqual(v.rows.map((r) => r.id), ["ollama_models", "hub_logs", "hub_cache"]);
    const store = v.rows[0];
    assert.equal(store.path, STORE);
    assert.equal(store.size, "120.0 GB");
    assert.equal(store.free, "7.4 GB");
    assert.equal(store.drive, "F:");
  });

  it("a missing folder is plain information with what to do, never a warning", () => {
    const cache = foldersView(harness(() => ({})).ctx, null).rows.find((r) => r.id === "hub_cache")!;
    assert.equal(cache.exists, false);
    assert.equal(cache.missing, "engines.folderrow.missing_hub_cache");
    assert.equal(cache.warning, null);
  });

  it("Change Folder stands on the row of the path it changes; Use Default Folder only when the folder is not the default", () => {
    const row = foldersView(harness(() => ({})).ctx, null).rows[0];
    assert.deepEqual(row.buttons.map((b) => b.op), ["folderChange", "folderDefault"]);
    const home = path.join(os.homedir(), ".ollama", "models");
    const atDefault = foldersView(harness(() => ({}), { store: home, folders: [folder("ollama_models", home)] }).ctx, null).rows[0];
    assert.deepEqual(atDefault.buttons.map((b) => b.op), ["folderChange"]);
  });

  it("no Change button off Windows (the variable cannot be saved there), and no folder row without a path", () => {
    const row = foldersView(harness(() => ({}), { windows: false }).ctx, null).rows[0];
    assert.deepEqual(row.buttons, []);
    assert.equal(row.warning, null);
  });

  it("a low drive warns on the row, with Change Folder in the same row as its fix", () => {
    const v = foldersView(harness(() => ({}), { low: true }).ctx, null);
    assert.equal(v.level, "attention");
    assert.equal(v.rows[0].warning, "engines.folderrow.low");
    assert.ok(v.rows[0].buttons.some((b) => b.op === "folderChange"));
  });

  it("an older tool that reads no folders still shows the model folder's path", () => {
    const row = foldersView(harness(() => ({}), { folders: [] }).ctx, null).rows[0];
    assert.equal(row.path, STORE);
    assert.equal(row.size, null);
  });
});

describe("folder rows: Change Folder, Use Default Folder and Undo set OLLAMA_MODELS", () => {
  it("Change Folder picks, saves at once without a confirm, and offers Undo with the exact earlier value", async () => {
    const h = harness(() => set());
    assert.ok(FOLDER_OPS.includes("folderChange") && FOLDERS_ANCHOR === "folderRows");
    await handleFolderOp("folderChange", null, h.ctx);
    assert.deepEqual(h.runs[0].args, ["engines", "model-folder", "--set", NEW, "--format", "json"]);
    assert.ok(!h.runs[0].ownerGo, "setting the variable runs nothing that needs the go-ahead");
    const row = foldersView(h.ctx, null).rows[0];
    assert.equal(row.outcome?.ok, true);
    assert.ok(row.outcome?.text.includes(NEW));
    assert.deepEqual(row.undo, { op: "folderUndo", label: "engines.folderrow.undo" });
    assert.ok(h.checks.includes("engines"), "the status is read again");
  });

  it("Undo restores the earlier value, then goes", async () => {
    const h = harness((args) => (args.includes("--undo") ? set({ folder: STORE, previous: NEW }) : set()));
    await handleFolderOp("folderChange", null, h.ctx);
    await handleFolderOp("folderUndo", null, h.ctx);
    assert.deepEqual(h.runs[1].args, ["engines", "model-folder", "--undo", NEW, STORE, "--format", "json"]);
    const row = foldersView(h.ctx, null).rows[0];
    assert.equal(row.undo, null);
    assert.ok(row.outcome?.text.startsWith("Undone."));
  });

  it("Undo of a first-time value restores 'unset' (an empty previous value)", async () => {
    const h = harness(() => set({ previous: null }));
    await handleFolderOp("folderChange", null, h.ctx);
    await handleFolderOp("folderUndo", null, h.ctx);
    assert.deepEqual(h.runs[1].args, ["engines", "model-folder", "--undo", NEW, "", "--format", "json"]);
  });

  it("Use Default Folder clears the variable and offers Undo with what it removed", async () => {
    const h = harness(() => set({ folder: null, previous: NEW }));
    await handleFolderOp("folderDefault", null, h.ctx);
    assert.deepEqual(h.runs[0].args, ["engines", "model-folder", "--default", "--format", "json"]);
    assert.equal(foldersView(h.ctx, null).rows[0].undo?.op, "folderUndo");
  });

  it("an unchanged value offers no Undo", async () => {
    const h = harness(() => set({ changed: false }));
    await handleFolderOp("folderChange", null, h.ctx);
    assert.equal(foldersView(h.ctx, null).rows[0].undo, null);
  });

  it("a refusal says what failed and what to do, on the row, and offers no Undo", async () => {
    const h = harness(() => ({ ok: false, code: 2, json: { ok: false, code: "write_failed", folder: NEW, changed: false } }));
    await handleFolderOp("folderChange", null, h.ctx);
    const row = foldersView(h.ctx, null).rows[0];
    assert.equal(row.outcome?.ok, false);
    assert.ok(/Windows refused/.test(row.outcome!.text) && /try again|press Change Folder/i.test(row.outcome!.text), row.outcome!.text);
    assert.equal(row.undo, null);
  });

  it("an Undo refused because a newer value owns the setting ends the offer", async () => {
    const h = harness((args) => (args.includes("--undo") ? { ok: false, code: 2, json: { ok: false, code: "changed", folder: "E:\\Later" } } : set()));
    await handleFolderOp("folderChange", null, h.ctx);
    await handleFolderOp("folderUndo", null, h.ctx);
    const row = foldersView(h.ctx, null).rows[0];
    assert.equal(row.undo, null);
    assert.ok(row.outcome!.text.includes("changed after this"));
  });

  it("a cancelled picker changes nothing and says so; a relative path is refused before any run", async () => {
    const cancelled = harness(() => set(), { picked: null });
    await handleFolderOp("folderChange", null, cancelled.ctx);
    assert.equal(cancelled.runs.length, 0);
    assert.equal(foldersView(cancelled.ctx, null).rows[0].outcome?.text, "No folder chosen. Nothing changed.");
    const relative = harness(() => set(), { picked: "models" });
    await handleFolderOp("folderChange", null, relative.ctx);
    assert.equal(relative.runs.length, 0);
    assert.equal(foldersView(relative.ctx, null).rows[0].outcome?.ok, false);
  });

  it("off Windows a click only redraws: nothing runs", async () => {
    const h = harness(() => set(), { windows: false });
    await handleFolderOp("folderChange", null, h.ctx);
    assert.equal(h.runs.length, 0);
  });
});

describe("folder rows: the llama.cpp folders sit on their rows and report there", () => {
  const llama = (over: Record<string, unknown> = {}) => ({
    model: "qwen4@llama.cpp", name: "Qwen4 (llama.cpp)", registry_id: "big", next: "download", fit_reason: null, quant: "Q4",
    card: { name: "GPU", total_gb: 8, free_gb: 7 }, ram: { total_gb: 29, free_gb: 20 },
    server: { found: true, build: 12980, min_build: 12973, new_enough: true }, disk: { kind: "nvme", warning: null, free_gb: 400 },
    folder: "F:\\Ollama\\saropa-llamacpp", folder_source: "setting", target: "F:\\Ollama\\saropa-llamacpp", files_elsewhere: false,
    quants: [{ quant: "Q4", download_gb: 32, fits: true, n_cpu_moe: 33, ram_need_gb: 21, downloaded: false, chosen: true }],
    program: { folder: "F:\\Ollama\\saropa-llamacpp", target: "F:\\Ollama\\saropa-llamacpp", found: true, elsewhere: false, error: null, leftover: null, leftovers: [] },
    folders: [folder("llamacpp_models", "F:\\Ollama\\saropa-llamacpp", { size_text: "32.0 GB" }),
      folder("llamacpp_program", "F:\\Ollama\\saropa-llamacpp", { size_text: "32.0 GB" })],
    ...over });

  it("one shared folder is one row with Choose Folder and Use Default Folder beside its path, sent with the folders card", () => {
    const h = harness(() => ({}), { llama: llama() });
    const view = llamaView(h.ctx, []);
    const row = foldersView(h.ctx, view).rows.find((r) => r.id === "llamacpp_models")!;
    assert.equal(row.label, "engines.folderrow.llamacpp_both");
    assert.equal(row.path, "F:\\Ollama\\saropa-llamacpp");
    assert.equal(row.size, "32.0 GB");
    assert.deepEqual(row.buttons.map((b) => b.op), ["llamaFolder", "llamaDefaultFolder"]);
    assert.ok(row.buttons.every((b) => (b.args as { card: string }).card === "folders"));
  });

  it("a program in another folder gets its own row with Move llama.cpp beside its path", () => {
    const status = llama({ program: { folder: "D:\\old\\llama", target: "F:\\Ollama\\saropa-llamacpp", found: true, elsewhere: true, error: null, leftover: null, leftovers: [] },
      folders: [folder("llamacpp_models", "F:\\Ollama\\saropa-llamacpp"), folder("llamacpp_program", "D:\\old\\llama", { drive: "D:" })] });
    const h = harness(() => ({}), { llama: status });
    const rows = foldersView(h.ctx, llamaView(h.ctx, [])).rows;
    const program = rows.find((r) => r.id === "llamacpp_program")!;
    assert.equal(program.path, "D:\\old\\llama");
    assert.deepEqual(program.buttons.map((b) => b.op), ["llamaMove"]);
    assert.ok(!rows.find((r) => r.id === "llamacpp_models")!.buttons.some((b) => b.op === "llamaMove"));
  });

  it("a refused Choose Folder is said on the row, not in the larger-model card", async () => {
    const h = harness(() => ({ ok: false, code: 2, json: { summary: "That folder holds other files." } }), { llama: llama() });
    await handleLlamaOp("llamaFolder", { card: "folders" }, h.ctx);
    const row = foldersView(h.ctx, llamaView(h.ctx, [])).rows.find((r) => r.id === "llamacpp_models")!;
    assert.equal(row.outcome?.text, "That folder holds other files.");
    assert.equal(llamaView(h.ctx, [])!.outcome, null, "the larger-model card does not repeat it");
  });
});

describe("folder rows: a rejected run never leaves the card busy", () => {
  it("releases busy, says the failure on the row, and the next click still runs", async () => {
    let fail = true;
    const h = harness(() => set());
    const inner = h.ctx.run;
    // The first run rejects (the run service threw); later runs answer normally.
    (h.ctx as unknown as { run: typeof inner }).run = async (r) => {
      if (fail) { fail = false; throw new Error("pipe broke"); }
      return inner(r);
    };
    await handleFolderOp("folderDefault", null, h.ctx);
    const row = foldersView(h.ctx, null).rows[0];
    assert.equal(row.busy, false);
    assert.equal(row.outcome?.ok, false);
    assert.ok(row.outcome?.text.includes("pipe broke"));
    // A dropped click would leave outcome unchanged and no run recorded.
    await handleFolderOp("folderDefault", null, h.ctx);
    assert.equal(h.runs.length, 1, "the second click reached the run service");
    assert.equal(foldersView(h.ctx, null).rows[0].outcome?.ok, true);
  });
});
