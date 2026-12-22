/*
 * Setup > Engine, extension side (W2-8): the engines and keys check kinds, and the tab controller's
 * view model and actions, against the fixture folders in test/fixtures/screens/engines/<state>/ (built
 * from the real Python status builder, so they have the shape the CLI prints).
 *
 * Owner rulings checked here: the setup flowchart and its waiting nodes, one primary button, the
 * version stated for every model, out-of-date items with the command shown = the command run, Re-check,
 * one engine's result never hiding another's, the online lookup on by default, and the owner go-ahead
 * only on a confirm click. No process starts: the CLI and the run service are fakes.
 */
import * as assert from "node:assert/strict";
import * as fs from "fs";
import * as path from "path";
import { describe, it } from "node:test";

import { EnginesData, LLAMA_ARGS, ONLINE_ARGS, REFRESH_ARGS, STATUS_ARGS, legacyView, runEngines } from "../../src/checks/kinds/engines";
import { KEYS_ARGS, runKeys } from "../../src/checks/kinds/keys";
import { CheckContext, CheckFailed, CheckKind, CheckResult, CliResult } from "../../src/checks/types";
import { EnginesView, SuggestedActionInput, applyLocaleChoice, buildView, controller, suggestedAction } from "../../src/screens/tabs/engines";
import { ConfirmRequest, TabContext } from "../../src/screens/tab";
import { RunOutcome, RunRequest } from "../../src/screens/runService";
import { DASHBOARD, FIXTURES, t } from "./helpers";

const ENGINES = path.join(FIXTURES, "screens", "engines");
const AT = "2026-11-30T19:14:00.000Z";

/** The check results of one fixture state, as the scheduler would hold them. */
function checksOf(state: string): Map<CheckKind, CheckResult> {
  const out = new Map<CheckKind, CheckResult>();
  const dir = path.join(ENGINES, state, "checks");
  if (!fs.existsSync(dir)) {
    return out;
  }
  for (const file of fs.readdirSync(dir)) {
    const kind = file.replace(/\.json$/, "") as CheckKind;
    const doc = JSON.parse(fs.readFileSync(path.join(dir, file), "utf8"));
    // A full result (the failed state) is kept as it is; bare data is a passed check.
    out.set(kind, doc && typeof doc.ok === "boolean" && doc.kind ? doc : { kind, at: AT, ok: true, data: doc, lastGood: null });
  }
  return out;
}

/** A fake tab context over a fixture state, recording runs, confirmations and check requests. */
function context(state: string, options: { dev?: boolean; clicked?: boolean; data?: unknown; outcome?: Partial<RunOutcome>; settings?: Record<string, unknown>; picked?: string | null } = {}) {
  const checks = checksOf(state);
  const runs: Omit<RunRequest, "tab" | "click">[] = [];
  const asked: ConfirmRequest[] = [];
  const requested: string[] = [];
  // One-click tokens as the host issues them (the shared Undo's button), newest data per key.
  const oneClicks: Record<string, unknown> = {};
  let refreshed = 0;
  const settings: Record<string, unknown> = { ...(options.settings || {}) };
  const ctx: TabContext = {
    t, tab: "engines", project: { name: "my_app", folder: "D:\\src\\my_app" }, dev: !!options.dev, translation: true,
    option: () => false,
    check: <T>(kind: CheckKind) => (checks.get(kind) as CheckResult<T> | undefined) || null,
    requestCheck: (kind) => { requested.push(kind); },
    run: async (request) => {
      runs.push(request);
      return { ok: true, code: 0, reason: "exit", json: null, log: null, summary: "done", ...options.outcome };
    },
    askConfirm: (request) => { asked.push(request); return "c1"; },
    confirmData: () => (options.clicked ? options.data : null),
    clicked: !!options.clicked,
    ref: (file) => `ref:${file}`,
    refresh: () => { refreshed += 1; },
    memory: {},
    // The saved VS Code settings (the legacy NLLB folder and hidden flag); undefined removes a value.
    setting: (key) => settings[key],
    updateSetting: async (key, value) => { if (value === undefined) { delete settings[key]; } else { settings[key] = value; } },
    pickFile: async () => (options.picked === undefined ? null : options.picked),
    oneClick: (key, data) => { oneClicks[key] = data; return `tok:${key}`; },
  };
  return { ctx, runs, asked, requested, refreshed: () => refreshed, checks, settings, oneClicks };
}

/** The view of a fixture state. */
function view(state: string, dev = false): EnginesView {
  return controller.state(context(state, { dev }).ctx) as EnginesView;
}

// ---- check kinds ----------------------------------------------------------------------------------

/** A fake check context: answers per argument list, records the calls. */
function checkCtx(answers: Record<string, Partial<CliResult>>, option?: (key: string) => boolean) {
  const calls: string[][] = [];
  const ctx = {
    project: { name: "my_app", folder: "D:\\src\\my_app" }, repo: "C:\\tool", data: "C:\\data", python: ["py"],
    cli: async (args: string[]) => {
      calls.push(args);
      const a = answers[args.join(" ")] || { code: 2, stderr: "usage" };
      return { code: 0, stdout: "", stderr: "", json: null, reason: "exit", ...a } as CliResult;
    },
    exec: async () => ({ code: 0, stdout: "", stderr: "", json: null, reason: "exit" } as CliResult),
    exists: () => true, progress: () => undefined, previous: null,
    ...(option ? { option } : {}),
  } as CheckContext;
  return { ctx, calls };
}

const fixtureData = (state: string) => checksOf(state).get("engines")!.data as EnginesData;

describe("engines check kind", () => {
  it("reads the status, then the online lookup by default (owner ruling O7: on, once a day by Python's cache)", async () => {
    const data = fixtureData("outdated");
    const { ctx, calls } = checkCtx({ [STATUS_ARGS.join(" ")]: { json: data.cli }, [ONLINE_ARGS.join(" ")]: { json: data.onlineResult } });
    const got = await runEngines(ctx);
    // The llama.cpp runner's read comes last; with no answer it is simply left out.
    assert.deepEqual(calls, [STATUS_ARGS, ONLINE_ARGS, LLAMA_ARGS]);
    assert.equal(got.llamacpp, null);
    assert.equal(got.onlineOn, true);
    assert.equal(got.onlineResult?.ollama_release?.latest, "0.41.0");
    // The legacy fields other readers use are filled from the built shape.
    assert.equal(got.ollama.running, true);
    assert.equal(got.default.model, "qwen3:8b");
    assert.equal(got.default.replaced_by, "qwen3.5:9b");
  });

  it("never goes online when the gear option is off", async () => {
    const data = fixtureData("current");
    const { ctx, calls } = checkCtx({ [STATUS_ARGS.join(" ")]: { json: data.cli } }, () => false);
    const got = await runEngines(ctx);
    assert.deepEqual(calls, [STATUS_ARGS, LLAMA_ARGS]);
    assert.equal(got.onlineOn, false);
  });

  it("a failed online lookup leaves the local status standing (one result never hides another)", async () => {
    const data = fixtureData("current");
    const { ctx } = checkCtx({ [STATUS_ARGS.join(" ")]: { json: data.cli }, [ONLINE_ARGS.join(" ")]: { code: 1, stderr: "no connection\nmore" } });
    const got = await runEngines(ctx);
    // The screen line is fixed; the command's words are kept for the log.
    assert.equal(got.onlineError, "The online lookup gave no result.");
    assert.ok(got.onlineDetail?.includes("no connection\nmore"));
    assert.equal(got.cli.ollama.state, "running");
  });

  it("a status that fails is the check's failure, with one plain line", async () => {
    const { ctx } = checkCtx({ [STATUS_ARGS.join(" ")]: { code: 1, stderr: "A file could not be read: x\nTraceback" } });
    await assert.rejects(runEngines(ctx), (e: Error) => e instanceof CheckFailed
      && e.message === "The engine check gave no result." && e.output.includes("A file could not be read: x"));
  });

  it("counts texts made by an older model only after a default change, for the open project", async () => {
    const data = fixtureData("changed");
    const oldArgs = ["engines", "old-strings", "--project", "my_app", "--format", "json"];
    const { ctx, calls } = checkCtx({ [STATUS_ARGS.join(" ")]: { json: data.cli }, [ONLINE_ARGS.join(" ")]: { json: data.onlineResult },
      [oldArgs.join(" ")]: { json: { schema: "engines-old-strings.v1", default: "qwen3.5:9b", total: 1234 } } });
    const got = await runEngines(ctx);
    assert.deepEqual(calls[2], oldArgs);
    assert.equal(got.oldStrings?.total, 1234);
    assert.equal(got.redo_count, 1234);
  });

  it("legacyView keeps the guessed contract's fields", () => {
    const v = legacyView(fixtureData("download").cli, null, null);
    assert.equal(v.schema, "engines-status.v1");
    assert.ok(v.models.some((m) => m.name === "Qwen 3.5, 9B" && m.installed === false));
  });
});

describe("keys check kind", () => {
  it("reads the key list (never a key)", async () => {
    const { ctx } = checkCtx({ [KEYS_ARGS.join(" ")]: { json: [{ engine: "deepl", stored: true, needs_key: true }] } });
    const got = await runKeys(ctx);
    assert.deepEqual(got, { available: true, keys: [{ engine: "deepl", stored: true, needs_key: true }], line: null });
  });

  it("exit 1 is 'not available on this system', not a failure", async () => {
    const { ctx } = checkCtx({ [KEYS_ARGS.join(" ")]: { code: 1, stderr: "Windows only" } });
    assert.deepEqual(await runKeys(ctx), { available: false, keys: [], line: "Windows only" });
  });

  it("anything else fails with one line", async () => {
    const { ctx } = checkCtx({ [KEYS_ARGS.join(" ")]: { code: 2, stderr: "usage: keys" } });
    await assert.rejects(runKeys(ctx), (e: Error) => e instanceof CheckFailed
      && e.message === "The key list gave no result." && e.output.includes("usage: keys"));
  });
});

// ---- the view model ---------------------------------------------------------------------------------

describe("engines view: the setup flowchart", () => {
  it("has the four steps in order: Ollama, model, translation files, ready", () => {
    assert.deepEqual(view("current").flow.map((n) => n.id), ["ollama", "models", "files", "ready"]);
  });

  it("all green when everything is in place; no primary button (nothing to do)", () => {
    const v = view("current");
    assert.deepEqual(v.flow.map((n) => n.level), ["ok", "ok", "ok", "ok"]);
    assert.equal(v.primary, null);
    assert.equal(v.status, "ok");
    assert.equal(v.flow[0].version, "0.40.16");
    assert.equal(v.flow[1].version, "Qwen 3.5, 9B");
  });

  it("a broken step marks the steps after it as waiting (Ollama not running)", () => {
    const v = view("stopped");
    // A stopped engine is a warning, not a failure, and still holds back the later steps.
    assert.deepEqual(v.flow.map((n) => n.level), ["attention", "waiting", "waiting", "waiting"]);
    assert.equal(v.status, "attention");
    assert.equal(v.blocked, true);
    assert.deepEqual(v.primary, { op: "ollama", args: { step: "start" }, label: "engines.action.start" });
    // The start command is shown beside the button, from the status (one source).
    assert.equal(v.flow[0].command, fixtureData("stopped").cli.ollama_commands!.start.line);
  });

  it("the last step names the step that holds it back, not a mark no step carries", () => {
    for (const name of ["stopped", "not-installed"]) {
      const ready = view(name).flow[3];
      assert.equal(ready.detail, "engines.node.ready.waiting_detail", name);
      assert.deepEqual(ready.params, { step: "engines.node.ollama.title" }, name);
    }
    const strings = JSON.parse(fs.readFileSync(path.join(DASHBOARD, "strings", "engines.en.json"), "utf8"));
    assert.equal(strings["engines.node.ready.waiting_detail"], "Fix this step first: {step}.");
  });

  it("no Ollama: Install Ollama runs the shown winget line", () => {
    const v = view("not-installed");
    assert.equal(v.flow[0].level, "attention");
    assert.equal(v.primary?.op, "ollama");
    assert.deepEqual(v.primary?.args, { step: "install" });
    assert.match(v.flow[0].command || "", /^winget install --id Ollama\.Ollama/);
  });

  it("out of date: the command, a run button and Re-check on the node (owner ruling)", () => {
    const v = view("outdated");
    const node = v.flow[0];
    assert.equal(node.level, "attention");
    assert.ok(node.outdated);
    assert.equal(node.outdated!.command, fixtureData("outdated").cli.ollama_commands!.update.line);
    assert.deepEqual(node.outdated!.run?.args, { step: "update" });
    assert.equal(node.outdated!.recheck.op, "recheck");
    // Updating Ollama is the first open step, so it is the one primary.
    assert.equal(v.primary?.op, "ollama");
  });

  it("the translation files step reads the project check: kind, source language, language count", () => {
    const n = view("current").flow[2];
    assert.equal(n.level, "ok");
    assert.equal(n.params.source, "en");
    assert.ok(Number(n.params.languages) > 0);
  });

  it("before any check: not checked yet, engine rows already present with their own spinners", () => {
    const v = view("not-checked");
    assert.equal(v.status, "not_checked");
    // Only the services row waits here; Ollama has no row of its own.
    assert.deepEqual(v.engines.map((e) => [e.id, e.level]), [["services", "checking"]]);
  });

  it("no Python: the not-available card, nothing else", () => {
    const v = view("not-available");
    assert.equal(v.status, "unavailable");
    assert.equal(v.unavailable?.reason, "no_python");
  });

  it("a failed check keeps the last good result and says what failed", () => {
    const v = view("failed");
    assert.equal(v.status, "failed");
    assert.match(v.error?.line || "", /model_registry\.json is damaged/);
    assert.equal(v.flow.length, 4);
  });
});

describe("engines view: models and the upgrade", () => {
  it("every model states its version plainly, with tag, size and build", () => {
    for (const m of view("outdated").models) {
      assert.match(m.version, /^Qwen \d/);
      assert.ok(m.tag.includes(":"));
    }
    const current = view("outdated").models.find((m) => m.inUse)!;
    assert.equal(current.tag, "qwen3:8b");
    assert.equal(current.sizeText, "5.2 GB");
    assert.equal(current.build, "abababababab");
  });

  it("only the default tag is in use", () => {
    assert.equal(view("outdated").models.filter((m) => m.inUse).length, 1);
  });

  it("one suggested upgrade, and the model in use is not flagged", () => {
    const models = view("outdated").models;
    // The same model the upgrade card offers, and no other row.
    // Neutral, not "attention": an optional offer is information, never a yellow warning.
    assert.deepEqual(models.filter((m) => m.level === "neutral").map((m) => m.tag), [view("outdated").upgrade!.suggested.tag]);
    assert.equal(models.filter((m) => m.level === "attention").length, 0);
    assert.equal(models.filter((m) => m.role === "suggested").length, 1);
    const used = models.find((m) => m.inUse)!;
    assert.deepEqual([used.level, used.word], [null, null]);
  });

  it("not tested is null, never 0", () => {
    const untested = view("outdated").models.find((m) => m.tag === "qwen3.6:27b")!;
    assert.equal(untested.goodPct, null);
    assert.equal(untested.brokenPct, null);
    assert.equal(untested.role, "too_big");
  });

  // Bug: the Translate screen said "choose a smaller model" but a row on the Models tab offered the choice only inside
  // the hidden "..." menu, so clicking a model chose nothing. A model on this PC that fits and is not in use now
  // carries a visible `use` act (the same make-default op); the model in use and one too big carry none.
  it("a model on this PC that fits has a visible Use This Model act; the one in use and the too big one have none", () => {
    const models = view("outdated").models;
    const used = models.find((m) => m.inUse)!;
    assert.equal(used.use, null);
    const tooBig = models.find((m) => m.role === "too_big")!;
    assert.equal(tooBig.use, null);
    const choosable = models.filter((m) => m.use);
    for (const m of choosable) {
      assert.equal(m.use!.op, "makeDefault");
      assert.deepEqual(m.use!.args, { tag: m.tag });
      assert.equal(m.installed, true);
      assert.notEqual(m.fits, false);
    }
  });

  it("the upgrade card shows the suggestion beside the current model; Try comes before Make Default", () => {
    const card = view("outdated").upgrade!;
    assert.equal(card.current.version, "Qwen 3, 8B");
    assert.equal(card.suggested.version, "Qwen 3.5, 9B");
    assert.equal(card.step.op, "trial");
    assert.equal(view("trial").upgrade!.step.op, "makeDefault");
    assert.deepEqual(view("trial").upgrade!.trial, { newPassed: 19, oldPassed: 17, total: 20 });
    const dl = view("download").upgrade!;
    assert.equal(dl.step.op, "download");
    assert.equal(dl.command, "ollama pull qwen3.5:9b");
    // The upgrade is optional: with setup done it never takes the primary from Open Translate (W10).
    assert.equal(view("download").primary, null);
  });

  it("an optional upgrade is neutral: not a warning on the step, the screen or the tab count", () => {
    const v = view("outdated");
    assert.ok(v.upgrade);
    const models = v.flow.find((n) => n.id === "models")!;
    // The step names the offer but is not yellow, and it does not block the chain.
    assert.equal(models.level, "neutral");
    assert.equal(models.word, "engines.node.models.old");
    // The offer alone leaves the screen green with no tab count; only an unfinished step warns.
    if (!v.flow.some((n) => n.level === "attention" || n.level === "problem")) {
      assert.equal(v.status, "ok");
      assert.equal(controller.count!(context("outdated").ctx), null);
      assert.equal(controller.level!(context("outdated").ctx), null);
    }
  });

  it("Not Now hides the card for that suggestion; its row can bring it back", async () => {
    const c = context("outdated");
    await controller.handle("notNow", { tag: "qwen3.5:9b" }, c.ctx);
    const v = controller.state(c.ctx) as EnginesView;
    assert.equal(v.upgrade, null);
    assert.ok(v.models.find((m) => m.tag === "qwen3.5:9b")!.actions.some((a) => a.op === "showUpgrade"));
    await controller.handle("showUpgrade", null, c.ctx);
    assert.ok((controller.state(c.ctx) as EnginesView).upgrade);
  });

  it("after a default change: Go Back, Remove the old model (ends Go Back), and the old-text count", () => {
    const f = view("changed").followUps!;
    assert.equal(f.goBack?.op, "goBack");
    // The sentence above the button names both models, so Go Back is never a bare "go back to X".
    assert.ok(f.goBackWhy && f.goBackWhy.current && f.goBackWhy.previous, "Go Back explains what it goes back from");
    assert.equal(f.remove[0].action.args?.tag, "qwen3:8b");
    assert.equal(f.remove[0].endsGoBack, true);
    assert.equal(f.oldTexts, 1234);
  });
});

describe("engines view: every engine on screen", () => {
  it("each online service has its own row, NLLB only for developers, and Ollama only its step card", () => {
    assert.deepEqual(view("current").engines.map((e) => e.id), ["key:deepl", "key:google"]);
    assert.deepEqual(view("current", true).engines.map((e) => e.id), ["key:deepl", "key:google", "nllb"]);
    // Ollama's status still has its one place, the first step of the chart.
    assert.equal(view("current").flow[0].id, "ollama");
  });

  it("the legacy NLLB row is neutral: no warning level, not counted, with inline folder and hide actions", () => {
    const row = view("current", true).engines.find((e) => e.id === "nllb")!;
    // Level null: no badge, no border, outside every count and the group's "Needs attention".
    assert.equal(row.level, null);
    assert.equal(row.word, "engines.engine.not_in_use");
    // Set Model Folder is the row's picker (stores a path with `engines nllb-folder`); Hide is its inline action.
    assert.equal(row.pickFolder, true);
    assert.deepEqual((row.actions || []).map((a) => a.op), ["nllbHide"]);
    // The tab's own count and level never include the engine rows.
    const c = context("current", { dev: true });
    assert.equal(controller.level?.(c.ctx), null);
  });

  it("Hide This Engine is saved, removes the row and leaves a Show action; Show brings it back", async () => {
    const c = context("current", { dev: true });
    await controller.handle("nllbHide", null, c.ctx);
    assert.equal(c.settings.nllbHidden, true);
    const hidden = controller.state(c.ctx) as EnginesView;
    assert.equal(hidden.engines.some((e) => e.id === "nllb"), false);
    assert.equal(hidden.hiddenEngines[0].show.op, "nllbShow");
    await controller.handle("nllbShow", null, c.ctx);
    assert.equal("nllbHidden" in c.settings, false);
    assert.ok((controller.state(c.ctx) as EnginesView).engines.some((e) => e.id === "nllb"));
  });

  // W10 (UX redesign 7.6): no translation files offers Choose English File…, which opens Setup > Languages with its
  // picker; only English still opens that page to add languages.
  it("no translation files offers Choose English File…; only English offers Open Languages", () => {
    const stepOf = (state: string) => {
      const c = context("current");
      const project = c.checks.get("project")!;
      c.checks.set("project", { ...project, data: { ...(project.data as object), state } });
      return (controller.state(c.ctx) as EnginesView).flow.find((n) => n.id === "files")!;
    };
    assert.deepEqual(stepOf("no_files").clear, { op: "command", label: "engines.action.choose_english_file",
      command: "saropaTranslate.openScreen", commandArg: ["languages", { pick: "source" }] });
    assert.equal(stepOf("only_english").clear?.label, "engines.action.open_languages");
  });

  // Owner report: the files card said "The Translate tab shows why" and no tab did. The failure now rides on the card itself.
  it("a failed project check puts its own line, log and cause on the Files card, and never points at another tab", () => {
    const c = context("current");
    const project = c.checks.get("project")!;
    c.checks.set("project", { kind: "project", at: AT, ok: false, data: null, lastGood: null,
      error: { line: "Project texts took longer than 10 minutes and was stopped.", log: "D:\\reports\\project.log" } } as CheckResult);
    void project;
    const files = (controller.state(c.ctx) as EnginesView).flow.find((n) => n.id === "files")!;
    assert.equal(files.failure?.line, "Project texts took longer than 10 minutes and was stopped.");
    // The log path becomes the token behind Open Log (clickable), the raw path is not the card's prose.
    assert.equal(files.failure?.logRef, "ref:D:\\reports\\project.log");
    // The fix stays on the card: Check Again re-reads this step's own check.
    assert.equal(files.clear?.op, "recheckCard");
    // The fixed sentence names no other tab.
    const strings = JSON.parse(fs.readFileSync(path.join(DASHBOARD, "strings", "engines.en.json"), "utf8"));
    assert.doesNotMatch(strings["engines.node.files.failed_detail"], /tab/i);
  });

  it("every yellow or red setup card carries an inline control that clears it, or has a step already", () => {
    for (const state of ["current", "outdated", "changed", "offline-off"]) {
      for (const n of view(state).flow) {
        if (n.level === "attention" || n.level === "problem") {
          assert.ok(n.next || n.link || n.outdated || n.clear, `${state}/${n.id} has no control`);
        }
      }
    }
  });

  it("every yellow or red model row carries its own fix: a button, or a plain sentence", () => {
    // Fix under test: a row badge (Suggested upgrade, In use but not on this PC, fit not known) used to
    // be clearable only from the "..." menu or from another card, so the badge showed with no control.
    for (const state of ["current", "outdated", "changed", "offline-off", "not-installed", "stopped", "running", "download", "trial"]) {
      for (const m of view(state).models) {
        if (m.level === "attention" || m.level === "problem") {
          assert.ok(m.fix || m.fixText, `${state}/${m.tag} has a warning badge and no fix`);
        } else if (m.role !== "suggested") {
          // A suggested row may carry the offer's act when the upgrade card is not drawn (tested below).
          assert.equal(m.fix, null, `${state}/${m.tag} has no warning, so no fix is drawn`);
        }
      }
    }
  });

  it("the suggested row is a neutral offer (no fix on it); the step links to the card, or brings it back after Not Now", async () => {
    const c = context("outdated");
    const before = (controller.state(c.ctx) as EnginesView);
    const row = before.models.find((m) => m.role === "suggested");
    if (row) {
      // Neutral: not a warning, so the row draws no fix; the flow step carries the link to the card.
      assert.equal(row.level, "neutral");
      assert.equal(row.fix, null);
      const step = before.flow.find((n) => n.id === "models")!;
      assert.deepEqual([step.clear?.op, step.clear?.scrollTo], ["scroll", "upgrade"]);
      await controller.handle("notNow", { tag: row.tag }, c.ctx);
      const after = (controller.state(c.ctx) as EnginesView);
      assert.equal(after.flow.find((n) => n.id === "models")!.clear?.op, "showUpgrade");
      assert.ok(after.models.find((m) => m.tag === row.tag)!.actions.some((a) => a.op === "showUpgrade"));
      // Fix under test: with the card set aside, the offered row carries its own button, not only the "..." menu.
      assert.equal(after.models.find((m) => m.tag === row.tag)!.fix?.op, "showUpgrade");
    }
  });

  it("a default model that is not installed offers its Download on the row", () => {
    const v = view("not-installed");
    const row = v.models.find((m) => m.inUse)!;
    assert.ok(row.level === "attention" || row.level === "problem");
    assert.equal(row.fix?.op, "download");
  });

  it("a failed key check is red with a Re-check on the same row; a checking row has none", async () => {
    const failed = context("current");
    failed.checks.set("keys", { kind: "keys", at: AT, ok: false, data: null, lastGood: null, error: { line: "x" } });
    const row = (controller.state(failed.ctx) as EnginesView).engines.find((e) => e.id === "services")!;
    assert.equal(row.level, "problem");
    // A local re-check: the card-scoped read-only check, never the online lookup.
    assert.deepEqual((row.actions || []).map((a) => a.op), ["recheckCard"]);
    // It carries no online marker and sends no run: the read is local (it asks for the engines check only).
    assert.equal(row.actions![0].gate, undefined);
    const before = failed.runs.length;
    await controller.handle(row.actions![0].op, row.actions![0].args, failed.ctx);
    assert.equal(failed.runs.length, before);
    const waiting = context("current");
    waiting.checks.delete("keys");
    const checking = (controller.state(waiting.ctx) as EnginesView).engines.find((e) => e.id === "services")!;
    assert.equal(checking.level, "checking");
    assert.equal(checking.actions, undefined);
  });

  it("an online lookup that did not get through offers Look Online Now again, so its warning has its fix", () => {
    const base = fixtureData("current");
    const failed = context("current", { data: null });
    failed.checks.set("engines", { kind: "engines", at: AT, ok: true, lastGood: null,
      data: { ...base, onlineOn: true, onlineError: "no route", onlineResult: null } as EnginesData });
    assert.equal((controller.state(failed.ctx) as EnginesView).online.lookNow?.op, "recheck");
    const offline = context("current");
    offline.checks.set("engines", { kind: "engines", at: AT, ok: true, lastGood: null,
      data: { ...base, onlineOn: true, onlineError: null, onlineResult: { ...(base.onlineResult || {}), offline: true, checked_at: AT } } as unknown as EnginesData });
    const v = controller.state(offline.ctx) as EnginesView;
    assert.equal(v.online.state, "offline");
    assert.equal(v.online.lookNow?.op, "recheck");
  });

  it("a failed engine check does not hide the service rows", () => {
    const c = context("current");
    c.checks.set("engines", { kind: "engines", at: AT, ok: false, data: null, lastGood: null, error: { line: "x" } });
    const v = controller.state(c.ctx) as EnginesView;
    assert.equal(v.engines[0].id, "key:deepl");
    // The failure itself is still said: the tab's status and its failure line.
    assert.equal(v.status, "failed");
    assert.equal(v.error?.line, "x");
  });

  it("keys not available on this system: a note, no key rows", () => {
    const v = view("offline-off");
    assert.equal(v.keysNote, "engines.keys.unavailable");
    assert.deepEqual(v.engines, []);
    assert.equal(v.online.state, "off");
    assert.equal(v.online.lookNow?.op, "recheck");
  });
});

// ---- actions ---------------------------------------------------------------------------------------

describe("engines actions", () => {
  it("a write or a download asks an inline confirmation first; nothing runs on the first click", async () => {
    const c = context("outdated");
    await controller.handle("ollama", { step: "update" }, c.ctx);
    assert.equal(c.runs.length, 0);
    assert.equal(c.asked.length, 1);
    // The confirmation names the exact command that will run.
    assert.ok(c.asked[0].text.includes(fixtureData("outdated").cli.ollama_commands!.update.line!));
  });

  it("the confirm click runs that same step with the owner go-ahead, then Re-check runs by itself", async () => {
    const c = context("outdated", { clicked: true, data: { kind: "ollama", step: "update" } });
    await controller.confirm!("c1", c.ctx);
    assert.deepEqual(c.runs.map((r) => r.args), [["engines", "ollama", "update", "--format", "jsonl"], REFRESH_ARGS]);
    assert.equal(c.runs[0].ownerGo, true);
    assert.notEqual(c.runs[1].ownerGo, true);
    assert.deepEqual(c.requested, ["engines"]);
  });

  it("a step the status does not offer asks nothing (no command on this PC)", async () => {
    const c = context("outdated");
    await controller.handle("ollama", { step: "format-disk" }, c.ctx);
    assert.equal(c.asked.length, 0);
    assert.equal(c.refreshed(), 1);
  });

  it("download and remove run their engines actions", async () => {
    const cases: [string, unknown, string[], boolean][] = [
      ["download", { kind: "download", tag: "qwen3.5:9b", update: false }, ["engines", "pull", "qwen3.5:9b", "--format", "jsonl"], true],
      ["changed", { kind: "remove", tag: "qwen3:8b" }, ["engines", "remove", "qwen3:8b", "--format", "json"], true],
    ];
    for (const [state, data, args, ownerGo] of cases) {
      const c = context(state, { clicked: true, data });
      await controller.confirm!("c1", c.ctx);
      assert.deepEqual(c.runs[0].args, args);
      assert.equal(!!c.runs[0].ownerGo, ownerGo, args.join(" "));
      assert.ok(c.requested.includes("engines"));
    }
  });

  // Plan 6b and 9.8: Go Back only switches the default setting back, so it runs on its click with the same Undo.
  it("go back runs on one click with no question and offers Undo back to the default it replaced", async () => {
    const c = context("changed");
    const before = (controller.state(c.ctx) as EnginesView);
    assert.ok(before.followUps?.goBack, "the status offers Go Back");
    await controller.handle("goBack", null, c.ctx);
    assert.equal(c.asked.length, 0);
    // The stored default on screen is named, so the tool refuses when it was changed elsewhere since.
    assert.deepEqual(c.runs[0].args, ["engines", "go-back", "--expect", "qwen3.5:9b", "--format", "json"]);
    assert.notEqual(c.runs[0].ownerGo, true);
    assert.ok(c.requested.includes("engines"));
    const notice = (controller.state(c.ctx) as EnginesView).defaultChange;
    assert.ok(notice, "the notice says what the default is now");
    assert.equal(notice!.undo?.op, "undoDefault");
  });

  // Owner ruling: Make Default applies on one click. Safety is visible feedback plus an inline Undo.
  it("make default runs on one click with no confirmation and no owner go-ahead", async () => {
    const c = context("trial");
    await controller.handle("makeDefault", { tag: "qwen3.5:9b" }, c.ctx);
    assert.equal(c.asked.length, 0);
    assert.equal(c.runs.length, 1);
    assert.deepEqual(c.runs[0].args, ["engines", "make-default", "qwen3.5:9b", "--format", "json"]);
    // Setting a default loads, downloads and runs nothing.
    assert.notEqual(c.runs[0].ownerGo, true);
    assert.ok(c.requested.includes("engines"));
  });

  it("after make default the card says what the default is now and offers Undo back to the old one", async () => {
    const c = context("trial");
    const before = view("trial").upgrade!.current;
    await controller.handle("makeDefault", { tag: "qwen3.5:9b" }, c.ctx);
    const v = controller.state(c.ctx) as EnginesView;
    assert.equal(v.defaultChange?.version, "Qwen 3.5, 9B");
    assert.equal(v.defaultChange?.undo?.op, "undoDefault");
    assert.deepEqual(v.defaultChange?.undo?.args, { tag: before.tag });
    assert.equal(v.defaultChange?.undo?.params?.version, before.version);
    // Undo is itself one click, runs make-default on the previous model, and leaves a notice for the reverse.
    await controller.handle("undoDefault", { tag: before.tag }, c.ctx);
    assert.deepEqual(c.runs[1].args, ["engines", "make-default", before.tag, "--format", "json"]);
    assert.equal(c.asked.length, 0);
    assert.notEqual(c.runs[1].ownerGo, true);
  });

  // Regression: Use This Model / Make Default on a Models-tab row showed its notice only in the top part of the page,
  // far from the row, so the click looked like it did nothing. The notice now remembers the card of the click.
  it("the make default notice names the card the click was made in, so the screen draws it there", async () => {
    const c = context("trial");
    c.ctx.anchor = "table";
    await controller.handle("makeDefault", { tag: "qwen3.5:9b" }, c.ctx);
    assert.equal((controller.state(c.ctx) as EnginesView).defaultChange?.anchor, "table");
    // A click with no known card (or one outside the cards that can hold it) falls back to the table, never to nothing.
    const d = context("trial");
    d.ctx.anchor = "somewhere-else";
    await controller.handle("makeDefault", { tag: "qwen3.5:9b" }, d.ctx);
    assert.equal((controller.state(d.ctx) as EnginesView).defaultChange?.anchor, "table");
  });

  it("the make default notice clears on Dismiss and on the next change; a failed save leaves none", async () => {
    const c = context("trial");
    await controller.handle("makeDefault", { tag: "qwen3.5:9b" }, c.ctx);
    await controller.handle("dismissDefault", null, c.ctx);
    assert.equal((controller.state(c.ctx) as EnginesView).defaultChange, null);
    await controller.handle("makeDefault", { tag: "qwen3.5:9b" }, c.ctx);
    assert.ok((controller.state(c.ctx) as EnginesView).defaultChange);
    // Any other confirmed change (here Go Back) retires the notice so Undo cannot overwrite newer work.
    const d = context("trial", { clicked: true, data: { kind: "goBack" } });
    d.ctx.memory = c.ctx.memory;
    await controller.confirm!("c1", d.ctx);
    assert.equal((controller.state(d.ctx) as EnginesView).defaultChange, null);
    const f = context("trial", { outcome: { ok: false, code: 1, reason: "exit", summary: "failed" } });
    await controller.handle("makeDefault", { tag: "qwen3.5:9b" }, f.ctx);
    assert.equal((controller.state(f.ctx) as EnginesView).defaultChange, null);
  });

  /** A context whose engine status says the llama.cpp model is in use; *results* answers each run in turn. */
  function withLlama(state: string, results: Partial<RunOutcome>[] = []) {
    const c = context(state);
    const held = c.checks.get("engines")!;
    c.checks.set("engines", { ...held, data: { ...(held.data as EnginesData),
      llamacpp: { in_use: "big@llama.cpp", next: "ready", quants: [] } } as unknown as EnginesData });
    const run = c.ctx.run;
    c.ctx.run = async (request) => ({ ...(await run(request)), ...results[c.runs.length - 1] });
    return c;
  }
  const CLEAR = ["settings", "set", "shared", "shared.engine.model", "null"];

  // Fix: the engine model setting wins over the default, so the llama.cpp model kept translating.
  it("every default change turns off a llama.cpp model in use, after the new default is saved", async () => {
    const cases: [string, string, unknown, string][] = [
      ["trial", "makeDefault", { tag: "qwen3.5:9b" }, "make-default"],
      ["trial", "undoDefault", { tag: "qwen3.5:9b" }, "make-default"],
      ["changed", "goBack", null, "go-back"],
    ];
    for (const [state, op, args, command] of cases) {
      const c = withLlama(state);
      await controller.handle(op, args, c.ctx);
      assert.equal(c.runs[0].args[1], command, op);
      assert.deepEqual(c.runs.slice(1).map((r) => r.args), [CLEAR], op);
    }
  });

  it("a refused default leaves the llama.cpp model in use", async () => {
    const c = withLlama("trial", [{ ok: false, code: 1, summary: "failed" }]);
    await controller.handle("makeDefault", { tag: "qwen3.5:9b" }, c.ctx);
    assert.equal(c.runs.length, 1);
  });

  it("a llama.cpp model that cannot be turned off is said in the clicked card, with Try Again and the log", async () => {
    const c = withLlama("trial", [{}, { ok: false, code: 1, summary: "failed", message: "The file is locked.", log: "x.log" }]);
    c.ctx.anchor = "models";
    await controller.handle("makeDefault", { tag: "qwen3.5:9b" }, c.ctx);
    const v = controller.state(c.ctx) as EnginesView;
    assert.equal(v.defaultChange, null, "no success line");
    assert.equal(v.llamaKept?.anchor, "models");
    assert.equal(v.llamaKept?.reason, "The file is locked.");
    assert.equal(v.llamaKept?.logRef, "ref:x.log");
    assert.equal(controller.anchor!(v.llamaKept!.retry.op, v.llamaKept!.retry.args, c.ctx), "models");
    // Try Again runs only the second half, then says the default changed.
    await controller.handle(v.llamaKept!.retry.op, v.llamaKept!.retry.args, c.ctx);
    assert.deepEqual(c.runs.slice(2).map((r) => r.args), [CLEAR]);
    const after = controller.state(c.ctx) as EnginesView;
    assert.equal(after.llamaKept, null);
    assert.equal(after.defaultChange?.version, "Qwen 3.5, 9B");
  });

  it("make default of a model the status does not list runs nothing and still redraws", async () => {
    const c = context("trial");
    await controller.handle("makeDefault", { tag: "no-such:1b" }, c.ctx);
    assert.equal(c.runs.length, 0);
    assert.equal(c.asked.length, 0);
    assert.ok(c.refreshed() >= 1);
  });

  it("remove never offers the default model", async () => {
    const c = context("outdated");
    await controller.handle("remove", { tag: "qwen3:8b" }, c.ctx);
    assert.equal(c.asked.length, 0);
  });

  // Plan 6b and 9.8: the per-language choice is journaled by the tool, so it runs on its click with Undo.
  it("use for one language runs on its click with the model's id and offers Undo of that change", async () => {
    const c = context("current", { outcome: { json: { ok: true, locale: "de", model: "qwen3", version: "qwen3:8b", undo_id: "abc123" } } });
    const lang = (c.checks.get("project")!.data as { languages: { locale: string }[] }).languages[0].locale;
    // W11: the choice is applied from Setup > Languages (languages.ts calls applyLocaleChoice); the row menu only opens that page.
    await applyLocaleChoice(c.ctx, "useForLanguage", { tag: "qwen3:8b", locale: lang });
    assert.equal(c.asked.length, 0, "no question first");
    assert.deepEqual(c.runs[0].args, ["models", "choose", "qwen3", "--version", "qwen3:8b", "--locale", lang, "--json"]);
    assert.notEqual(c.runs[0].ownerGo, true, "no model is loaded or downloaded");
    const line = (controller.state(c.ctx) as EnginesView).localeUndo!;
    assert.equal(line.token, "tok:undo:table");
    assert.equal(controller.anchor!("oneClick", "undo:table", c.ctx), "table");
    // The Undo click: models locale-undo of exactly that change.
    const u = context("current", { clicked: true, data: c.oneClicks["undo:table"], outcome: { json: { ok: true, locale: lang, refused_reason: null, reason: null } } });
    u.ctx.memory = c.ctx.memory;
    await controller.confirm!("tok:undo:table", u.ctx);
    assert.deepEqual(u.runs[0].args, ["models", "locale-undo", "abc123", "--json"]);
    const after = (controller.state(u.ctx) as EnginesView).localeUndo!;
    assert.deepEqual([after.tone, after.token], ["ok", null]);
    // A language the project does not have is refused: nothing runs.
    const e = context("current");
    await applyLocaleChoice(e.ctx, "useForLanguage", { tag: "qwen3:8b", locale: "xx-nowhere" });
    assert.equal(e.runs.length + e.asked.length, 0);
  });

  it("W11: the row menu's Use for One Language runs nothing; it opens Setup > Languages", async () => {
    const c = context("current");
    const opened: unknown[] = [];
    (c.ctx as unknown as { open: (tab: unknown) => void }).open = (tab) => { opened.push(tab); };
    await controller.handle("useForLanguage", { tag: "qwen3:8b" }, c.ctx);
    assert.deepEqual(opened, ["languages"]);
    assert.equal(c.runs.length + c.asked.length, 0);
  });

  it("use the default for a language runs clear-locale on its click; nothing set means no Undo", async () => {
    const c = context("current", { outcome: { json: { ok: true, locale: "de", removed: false, undo_id: null } } });
    const lang = (c.checks.get("project")!.data as { languages: { locale: string }[] }).languages[0].locale;
    await applyLocaleChoice(c.ctx, "defaultForLanguage", { locale: lang });
    assert.deepEqual(c.runs[0].args, ["models", "clear-locale", lang, "--json"]);
    assert.equal((controller.state(c.ctx) as EnginesView).localeUndo, null);
  });

  it("a service key goes on stdin only, never on the command line, and the key list is checked again", async () => {
    const c = context("current");
    await controller.handle("keySet", { engine: "deepl", key: "  secret-value  " }, c.ctx);
    assert.ok(!c.asked[0].text.includes("secret"));
    const d = context("current", { clicked: true, data: c.asked[0].data });
    await controller.confirm!("c1", d.ctx);
    assert.deepEqual(d.runs[0].args, ["keys", "set", "deepl", "--stdin"]);
    assert.equal(d.runs[0].stdin, "secret-value");
    assert.ok(!d.runs[0].args.join(" ").includes("secret"));
    assert.deepEqual(d.requested, ["keys"]);
    // An empty key or an engine name that is not a plain id asks nothing.
    const e = context("current");
    await controller.handle("keySet", { engine: "deepl", key: "  " }, e.ctx);
    await controller.handle("keyDelete", { engine: "deepl; rm -rf" }, e.ctx);
    assert.equal(e.asked.length, 0);
  });

  it("Re-check goes online for version numbers without the owner go-ahead", async () => {
    const c = context("outdated");
    await controller.handle("recheck", null, c.ctx);
    assert.deepEqual(c.runs[0].args, REFRESH_ARGS);
    assert.notEqual(c.runs[0].ownerGo, true);
  });

  it("every control names an inventory row and a gate", () => {
    assert.ok(controller.controls.length >= 10);
    assert.ok(controller.controls.some((c) => c.fn === "engines.ollama"));
  });

  // Confirmed while another Setup run is under way, Start Ollama used to vanish without a line.
  it("a Start Ollama refused by a busy screen is said in the Ollama step", async () => {
    const refused: string[] = [];
    const ctx = { t, tab: "engines", project: null, dev: false, translation: true, option: () => false, check: () => null,
      requestCheck: () => undefined, refresh: () => undefined, memory: {}, ref: () => "r", clicked: true,
      run: async () => ({ ok: false, code: null, reason: "busy", json: null, log: null, summary: "busy" }),
      confirmData: () => ({ kind: "ollama", step: "start" }), askConfirm: () => "c",
      refuseFix: (key: string) => { refused.push(key); } } as unknown as TabContext;
    await controller.confirm!("c", ctx);
    assert.deepEqual(refused, ["startOllama:ollama"]);
  });

  it("the tab count and level follow the open steps", () => {
    assert.equal(controller.count(context("current").ctx), null);
    // "outdated" has an out-of-date Ollama step and an optional upgrade; only the step counts.
    assert.equal(controller.count(context("outdated").ctx), view("outdated").flow.filter((n) => n.level === "attention" || n.level === "problem").length);
    assert.ok((controller.count(context("outdated").ctx) || 0) >= 1);
    assert.equal(controller.level!(context("stopped").ctx), "attention");
  });

  it("buildView is pure: the same inputs give the same view", () => {
    const c = context("outdated");
    const input = { prereq: c.ctx.check("prereq"), engines: c.ctx.check("engines"), keys: c.ctx.check("keys"),
      project: c.ctx.check("project"), dev: false, dismissed: null } as Parameters<typeof buildView>[0];
    assert.deepEqual(buildView(input), buildView(input));
  });
});

describe("read model licenses", () => {
  it("is offered only when a model is downloaded", () => {
    assert.equal(view("current").readLicenses?.label, "engines.action.read_licenses");
    assert.equal(view("not-installed").readLicenses, null);
  });

  it("runs on one click, keeps the counts and checks the engines again", async () => {
    const c = context("current", { outcome: { json: { recorded: 3, needs_person: 1 } } });
    await controller.handle("learn", null, c.ctx);
    assert.deepEqual(c.runs.map((r) => r.args), [["models", "learn", "--json"]]);
    assert.equal(c.asked.length, 0);
    assert.deepEqual(c.requested, ["engines"]);
    assert.deepEqual((controller.state(c.ctx) as EnginesView).licenses, { recorded: 3, needPerson: 1 });
  });

  it("shows no counts for a failed run, and the words of a refused one", async () => {
    const failed = context("current", { outcome: { ok: false, code: 1 } });
    await controller.handle("learn", null, failed.ctx);
    assert.equal((controller.state(failed.ctx) as EnginesView).licenses, null);
    const busy = context("current", { outcome: { ok: false, reason: "busy", summary: "Another run is going." } });
    await controller.handle("learn", null, busy.ctx);
    assert.deepEqual((controller.state(busy.ctx) as EnginesView).licenses, { note: "Another run is going." });
  });
});

describe("engines controller: run bars, failures and confirmations belong to the clicked card", () => {
  it("anchors every control to its own card", () => {
    const c = context("outdated");
    const at = (op: string, args: unknown) => controller.anchor!(op, args, c.ctx);
    assert.equal(at("ollama", { step: "update" }), "ollama");
    assert.equal(at("recheck", null), "flow");
    assert.equal(at("keySet", { engine: "deepl", key: "x" }), "engines");
    assert.equal(at("useForLanguage", { tag: "qwen3:8b", locale: "de" }), "table");
    // Settings rows draw their own outcome line, so they name no card; only a switch that asks first
    // (its question needs a place) is anchored, to the settings card (see engines.screen.test.ts).
    assert.equal(at("setting", {}), null);
  });

  it("the larger model card's Download and Use This Model stay in that card, even for the default model", () => {
    const c = context("download");
    const current = (controller.state(c.ctx) as EnginesView).models.find((m) => m.role === "current")!.tag;
    const at = (op: string, args: unknown) => controller.anchor!(op, args, c.ctx);
    // Without the card name the default model's click belongs to the Models step; the name wins.
    assert.equal(at("download", { tag: current }), "models");
    assert.equal(at("download", { tag: current, card: "llamacppOllama" }), "llamacppOllama");
    assert.equal(at("makeDefault", { tag: current, card: "llamacppOllama" }), "llamacppOllama");
  });

  it("a confirmation opened by a click carries that click's card", async () => {
    const c = context("outdated");
    await controller.handle("ollama", { step: "update" }, c.ctx);
    // The host fills the anchor from controller.anchor; the controller itself leaves it unset.
    assert.equal(c.asked.length, 1);
    assert.equal(c.asked[0].action, "Update Ollama");
    // Owner ruling: Update Ollama is reversible enough for one click, so its question is direct and the host
    // redeems the click at once (no second card).
    assert.equal(c.asked[0].direct, true);
  });

  it("the download question gives the size once and does not restate the model or the command", async () => {
    const c = context("download");
    await controller.handle("download", { tag: "qwen3.5:9b" }, c.ctx);
    assert.ok(/^Download [\d.]+ GB to this PC\?$/.test(c.asked[0].text), c.asked[0].text);
  });

  // UI plan 4.8 (work item 16): the trial moved to Setup > Compare Models. The upgrade card's step only opens it.
  it("Try in Compare Models opens that tab with the model chosen, asking and running nothing", async () => {
    const c = context("outdated");
    const opened: [string, unknown][] = [];
    c.ctx.open = (tab, focus) => { opened.push([tab, focus]); };
    await controller.handle("trial", { tag: "qwen3.5:9b" }, c.ctx);
    assert.deepEqual(opened, [["benchmark", { trial: "qwen3.5:9b" }]]);
    assert.deepEqual(c.asked, []);
    assert.deepEqual(c.runs, []);
    assert.equal(c.refreshed(), 1);
    // A tag the status does not list opens nothing; the redraw is still the click's outcome.
    await controller.handle("trial", { tag: "nope:1b" }, c.ctx);
    assert.equal(opened.length, 1);
    assert.equal(c.refreshed(), 2);
  });

  it("an old trial confirmation token runs nothing on Engine", async () => {
    const c = context("outdated", { clicked: true, data: { kind: "trial", tag: "qwen3.5:9b" } });
    await controller.confirm!("c1", c.ctx);
    assert.deepEqual(c.runs, []);
  });
});

describe("engines view: old NLLB row and the version on every row", () => {
  const FOUND = { id: "nllb", name: "NLLB", where: "local", dev_only: true, state: "found", detail: "found",
    version: "NLLB-200 3.3B, CTranslate2 float16", revision: "32092a96", folder: "D:/tools/meta_nllb", folder_source: "default" } as const;

  /** The "current" fixture with its NLLB row replaced (the status the tool now sends for a folder with a model). */
  function withNllb(row: Record<string, unknown>) {
    const c = context("current", { dev: true });
    const data = c.checks.get("engines")!.data as EnginesData;
    data.cli.engines = data.cli.engines!.map((e) => (e.id === "nllb" ? (row as never) : e));
    return c;
  }

  it("a found model is neutral (not a warning), names its variant, revision and folder once, and offers only the folder picker", () => {
    const v = controller.state(withNllb(FOUND).ctx) as EnginesView;
    const nllb = v.engines.find((e) => e.id === "nllb")!;
    assert.equal(nllb.level, "neutral");
    assert.equal(nllb.word, "engines.engine.found");
    assert.equal(nllb.variant, "NLLB-200 3.3B, CTranslate2 float16");
    assert.equal(nllb.revision, "32092a96");
    assert.equal(nllb.folder, "D:/tools/meta_nllb");
    assert.equal(nllb.pickFolder, true);
    // Merely untested never counts toward Needs attention: that count comes from the setup chain only.
    assert.equal(v.status, (controller.state(context("current", { dev: true }).ctx) as EnginesView).status);
  });

  it("a folder with no model is neutral (never yellow) with no variant, and still offers the picker", () => {
    const nllb = (controller.state(withNllb({ ...FOUND, state: "missing", detail: "not_found", version: null, revision: null }).ctx) as EnginesView)
      .engines.find((e) => e.id === "nllb")!;
    // Never a warning: an NLLB folder with no model is the neutral "Not in use" (no level, outside every count).
    assert.equal(nllb.level, null);
    assert.equal(nllb.word, "engines.engine.not_in_use");
    assert.equal(nllb.variant, null);
    assert.equal(nllb.pickFolder, true);
  });

  it("every service row says its version fact (none is published), so no row is silent about it", () => {
    const rows = view("current", true).engines.filter((e) => e.id.startsWith("key:"));
    assert.ok(rows.length > 0);
    assert.deepEqual(rows.map((r) => r.versionNote), rows.map(() => "engines.engine.service.version"));
  });

  it("Set Model Folder: the picker's folder is stored with engines nllb-folder, no go-ahead, then the status is read again", async () => {
    const c = withNllb(FOUND);
    c.ctx.pickFile = async (request) => {
      assert.equal(request.folders, true);
      assert.equal(request.folder, "D:/tools/meta_nllb");
      return "F:/models/nllb";
    };
    await controller.handle("nllbFolder", {}, c.ctx);
    assert.deepEqual(c.runs.map((r) => r.args), [["engines", "nllb-folder", "F:/models/nllb", "--format", "json"]]);
    // A path store is not a model run: no owner go-ahead is requested.
    assert.ok(!c.runs[0].ownerGo);
    assert.deepEqual(c.requested, ["engines"]);
  });

  it("Set Model Folder: a cancelled picker, a missing picker and a refused folder each leave a visible line, and run nothing wrong", async () => {
    const cancelled = withNllb(FOUND);
    cancelled.ctx.pickFile = async () => null;
    await controller.handle("nllbFolder", {}, cancelled.ctx);
    assert.equal(cancelled.runs.length, 0);
    assert.equal(((controller.state(cancelled.ctx) as EnginesView).engines.find((e) => e.id === "nllb")!).note?.line, "No folder chosen. Nothing changed.");

    const none = withNllb(FOUND);
    // The shared test context offers a picker by default; this case is the host without one.
    none.ctx.pickFile = undefined;
    await controller.handle("nllbFolder", {}, none.ctx);
    assert.equal(((controller.state(none.ctx) as EnginesView).engines.find((e) => e.id === "nllb")!).note?.level, "attention");

    // A relative path from a picker would be read against an unknown folder: refused before it reaches the command line.
    const relative = withNllb(FOUND);
    relative.ctx.pickFile = async () => "../models";
    await controller.handle("nllbFolder", {}, relative.ctx);
    assert.equal(relative.runs.length, 0);

    const refused = withNllb(FOUND);
    refused.ctx.pickFile = async () => "F:/nope";
    const failing = context("current", { dev: true, outcome: { ok: false, code: 2, reason: "exit", message: "not a folder" } });
    failing.ctx.pickFile = refused.ctx.pickFile;
    failing.checks.set("engines", refused.checks.get("engines")!);
    await controller.handle("nllbFolder", {}, failing.ctx);
    assert.equal(((controller.state(failing.ctx) as EnginesView).engines.find((e) => e.id === "nllb")!).note?.line, "Not stored. not a folder");
  });

  it("Set Model Folder does nothing outside the developer view", async () => {
    const c = context("current", { dev: false });
    c.ctx.pickFile = async () => "F:/x";
    await controller.handle("nllbFolder", {}, c.ctx);
    assert.equal(c.runs.length, 0);
  });
});

// ---- per-step check time and card Recheck -----------------------------------------------------------

describe("engines per-step check time", () => {
  /** The build inputs of a fixture state, with the engine and project results replaceable. */
  function inputs(state: string, over: Partial<Record<"engines" | "project", CheckResult<unknown>>> = {}) {
    const c = context(state);
    return { prereq: c.ctx.check("prereq"), engines: over.engines ?? c.ctx.check("engines"), keys: c.ctx.check("keys"),
      project: over.project ?? c.ctx.check("project"), dev: false, dismissed: null } as Parameters<typeof buildView>[0];
  }

  it("steps carry the time of their own check; Ready has none and no Recheck", () => {
    const v = buildView(inputs("current"));
    const by = (id: string) => v.flow.find((n) => n.id === id)!;
    assert.equal(by("ollama").checkedAt, v.checkedAt);
    assert.equal(by("models").checkFailed, false);
    assert.equal(by("ready").checkedAt, null);
    assert.equal(by("ready").recheckCard, null);
    assert.deepEqual(by("files").recheckCard, { op: "recheckCard", label: "engines.action.recheck_card", args: { kind: "project" } });
    assert.deepEqual(by("ollama").recheckCard?.args, { kind: "engines" });
  });

  it("a failed engine check stamps its last good time and flags the step as failed", () => {
    const good = context("current").ctx.check("engines")!;
    const failed = { kind: "engines", at: "2026-11-30T15:00:00.000Z", ok: false, error: { line: "x", log: null }, lastGood: good } as unknown as CheckResult<unknown>;
    const v = buildView(inputs("current", { engines: failed }));
    const o = v.flow.find((n) => n.id === "ollama")!;
    assert.equal(v.status, "failed");
    assert.equal(o.checkedAt, good.ok ? good.at : null);
    assert.equal(o.checkFailed, true);
  });

  it("card Recheck asks for only the named read-only check: no run, and an unknown kind asks for nothing", async () => {
    const c = context("current");
    await controller.handle("recheckCard", { kind: "project" }, c.ctx);
    await controller.handle("recheckCard", { kind: "engines" }, c.ctx);
    await controller.handle("recheckCard", { kind: "translate" }, c.ctx);
    assert.deepEqual(c.requested, ["project", "engines"]);
    assert.equal(c.runs.length, 0, "no script run (no online lookup, download, Ollama start or translation)");
    // Every click, accepted or refused, sends the state again so the button's busy spinner always ends
    // (a check that cannot start emits no result, and nothing else would redraw the card).
    assert.equal(c.refreshed(), 3);
  });
});

describe("engines: headline primary and anchors", () => {
  it("a failed key check is read again by its own row's button", async () => {
    const c = context("current");
    c.checks.set("keys", { kind: "keys", at: AT, ok: false, data: null, lastGood: null, error: { line: "x" } });
    const row = (controller.state(c.ctx) as EnginesView).engines.find((e) => e.id === "services")!;
    assert.equal(row.detail, "engines.engine.services.failed");
    await controller.handle(row.actions![0].op, row.actions![0].args, c.ctx);
    assert.deepEqual(c.requested, ["keys"]);
  });

  it("a blocking step with nothing to run gives its own control to the headline", () => {
    const base = fixtureData("current");
    /** The view with the engine check's command-line facts patched. */
    const viewWith = (cli: Record<string, unknown>) => {
      const c = context("current");
      c.checks.set("engines", { kind: "engines", at: AT, ok: true, lastGood: null, data: { ...base, cli: { ...base.cli, ...cli } } as unknown as EnginesData });
      return controller.state(c.ctx) as EnginesView;
    };
    const stopped = viewWith({ ollama: { ...base.cli.ollama, state: "not_running" }, ollama_commands: null });
    assert.deepEqual([stopped.primary?.op, stopped.primary?.label], ["recheckCard", "engines.action.recheck"]);
    const missing = viewWith({ ollama: { ...base.cli.ollama, state: "not_installed" }, ollama_commands: null });
    assert.deepEqual([missing.primary?.op, missing.primary?.url], ["link", "https://ollama.com/download"]);
    assert.equal(viewWith({ default: { ...base.cli.default, state: "too_big" } }).primary?.label, "engines.action.choose_model");
  });

  it("Remove asks in the Models section unless the follow-up section was clicked", () => {
    const c = context("changed");
    assert.ok((controller.state(c.ctx) as EnginesView).followUps);
    assert.equal(controller.anchor!("remove", { tag: "qwen3:8b" }, c.ctx), "table");
    assert.equal(controller.anchor!("remove", { tag: "qwen3:8b", from: "follow" }, c.ctx), "follow");
  });
});

// Run Again of an engine download or removal blocked by a stopped Ollama (the trial moved to Compare Models).
describe("engines: Run Again of a blocked model action", () => {
  const cases: [string, string, unknown][] = [
    ["download", "download", { kind: "download", tag: "qwen3.5:9b", update: false }],
    ["removal", "changed", { kind: "remove", tag: "qwen3:8b" }],
  ];
  for (const [name, state, data] of cases) {
    it(`a blocked ${name} declares its confirmation and the same question starts the same run`, async () => {
      const outcome: Partial<RunOutcome> = { ok: false, code: 1, summary: "Ollama is not running.",
        cause: { code: "ollama_not_running" } as RunOutcome["cause"] };
      const c = context(state, { clicked: true, data, outcome });
      await controller.confirm!("c1", c.ctx);
      assert.equal((c.runs[0] as { repeat?: unknown }).repeat, "confirm");
      assert.ok(!JSON.stringify(controller.state(c.ctx)).includes("Ollama is not running."), "the run bar alone says it");
      const question = { text: "Same question?", action: "Do", data };
      controller.repeat!(question, c.ctx, { failedAt: "2026-11-30T14:00:00.000Z" });
      assert.deepEqual(c.asked, [question]);
      assert.equal(c.runs.length, 1, "asking runs nothing");
      await controller.confirm!("c2", c.ctx);
      assert.deepEqual(c.runs[1].args, c.runs[0].args);
    });
  }
});

// Start Ollama when this PC signs in: the card shows what the status read; a change runs only from its confirmation.
describe("engines: the sign-in switch", () => {
  const facts = (state: string, actions: string[], others: string[] = []) => ({ state, command: '"C:\\o\\ollama app.exe"', actions,
    others: others.map((name) => ({ name, scope: "user", enabled: true })) });
  function card(signin: unknown, options: Parameters<typeof context>[1] = {}) {
    const c = context("current", options);
    const result = c.checks.get("engines") as CheckResult<EnginesData>;
    c.checks.set("engines", { ...result, data: { ...result.data!, cli: { ...result.data!.cli, signin: signin as never } } } as CheckResult);
    return { ...c, view: () => (controller.state(c.ctx) as EnginesView).signin };
  }

  it("shows each state with its button, and nothing for a tool that reports none", () => {
    assert.equal(card(undefined).view(), null);
    const off = card(facts("off", ["on"])).view()!;
    assert.deepEqual([off.level, off.line, off.buttons.map((b) => b.label)], ["neutral", "engines.signin.off", ["engines.signin.turn_on"]]);
    const other = card(facts("other", [], ["Ollama.lnk"])).view()!;
    assert.deepEqual([other.level, other.buttons.length, other.others.map((o) => o.name)], ["neutral", 0, ["Ollama.lnk"]]);
    // Every warning state has a button.
    for (const [state, actions] of [["on_stale", ["on", "off"]], ["on_disabled", ["off"]], ["on_and_other", ["off"]], ["unreadable", []]] as const) {
      const view = card(facts(state, [...actions])).view()!;
      assert.equal(view.level, "attention", state);
      assert.ok(view.buttons.length > 0, state);
    }
  });

  it("asks first; only Turn On carries the go-ahead; a change the status does not offer is not asked", async () => {
    const c = card(facts("off", ["on"]));
    await controller.handle("signin", { mode: "off" }, c.ctx);
    assert.equal(c.asked.length, 0);
    await controller.handle("signin", { mode: "on" }, c.ctx);
    assert.equal(c.runs.length, 0);
    // Owner ruling: both directions are reversible (Turn On restores what Turn Off removes), so the question is
    // direct: the host redeems the switch's click at once, with no second card.
    assert.equal(c.asked.length, 1);
    assert.equal(c.asked[0].direct, true);
    const off = card(facts("on", ["off"]));
    await controller.handle("signin", { mode: "off" }, off.ctx);
    assert.equal(off.asked.length, 1);
    assert.equal(off.asked[0].direct, true);
    assert.equal(controller.anchor!("signin", { mode: "on" }, c.ctx), "signin");
    for (const [mode, go] of [["on", true], ["off", false]] as const) {
      const k = card(facts("off", ["on"]), { clicked: true, data: { kind: "signin", mode } });
      await controller.confirm!("c1", k.ctx);
      assert.deepEqual(k.runs[0].args, ["engines", "ollama-signin", mode, "--format", "json"]);
      assert.equal(!!k.runs[0].ownerGo, go);
      assert.equal((k.runs[0] as { repeat?: unknown }).repeat, "never");
      assert.ok(k.requested.includes("engines"));
    }
  });

  /** The facts of this tool's entry with a last sign-in start of *result*. */
  const lastFacts = (result: string | null) => ({ ...facts("on", ["off"]),
    last: result && { time: "2026-11-30T08:00:00+00:00", result, already: false, wait_s: 120, detail: "" } });
  /** The card with Ollama in *state* now; its start command stays as the fixture has it. */
  function after(result: string | null, state: "running" | "not_running") {
    const keys: string[] = [];
    const c = card(lastFacts(result));
    const check = c.checks.get("engines") as CheckResult<EnginesData>;
    const cli = check.data!.cli;
    c.checks.set("engines", { ...check, data: { ...check.data!, cli: { ...cli, ollama: { ...cli.ollama, state } } } } as CheckResult);
    c.ctx.oneClick = (key) => { keys.push(key); return "tok"; };
    return { view: c.view()!, keys };
  }

  it("says how the last sign-in start went; never run and answered are information", () => {
    const never = after(null, "not_running").view;
    assert.deepEqual([never.level, never.last!.line, never.buttons.length], ["ok", "engines.signin.last.never", 1]);
    const answered = after("answered", "running").view;
    assert.deepEqual([answered.level, answered.last!.line], ["ok", "engines.signin.last.answered"]);
    // Without this tool's entry there is no last start.
    assert.equal(card({ ...facts("off", ["on"]), last: null }).view()!.last, null);
  });

  it("a failed sign-in start offers Start Ollama in the card, and is history once Ollama runs", () => {
    for (const result of ["no_answer", "start_failed", "unfinished"]) {
      const failed = after(result, "not_running");
      assert.equal(failed.view.level, "attention", result);
      assert.deepEqual([failed.view.buttons[0].label, failed.view.buttons[0].token], ["engines.signin.start", "tok"]);
      assert.deepEqual(failed.keys, ["startOllama:signin"]);
      const since = after(result, "running");
      assert.deepEqual([since.view.level, since.view.last!.line, since.keys], ["ok", "engines.signin.last.failed_running", []]);
    }
  });

  it("names what could not be read and where other entries are changed", () => {
    const view = card({ ...facts("off", ["on"]), unreadable: ["tasks"] }).view()!;
    assert.deepEqual([view.level, view.unread], ["neutral", ["engines.signin.unread.tasks"]]);
    assert.ok(view.buttons.some((b) => b.op === "signinCheck"));
    const other = card({ ...facts("other", []), others: [{ name: "Nightly", scope: "machine", kind: "task", enabled: true }] }).view()!;
    assert.deepEqual(other.others, [{ line: "engines.signin.entry.task", name: "Nightly" }]);
    const stuck = card(facts("on_stale", ["off"])).view()!;
    assert.equal(stuck.line, "engines.signin.on_stale_blocked");
    assert.ok(stuck.buttons.some((b) => b.op === "signinCheck"));
  });

  it("a refused start says why in the card, and Check Again reads the entries", async () => {
    const c = card(facts("off", ["on"]), { clicked: true, data: { kind: "signin", mode: "on" }, outcome: { ok: false, reason: "busy", summary: "Busy." } });
    await controller.confirm!("c1", c.ctx);
    assert.equal(c.view()!.note, "Busy.");
    await controller.handle("signinCheck", null, c.ctx);
    assert.ok(c.requested.filter((k) => k === "engines").length >= 2);
  });
});

// Ollama refused a download as too old (cause ollama_too_old): the newer-Ollama lookup runs by itself, and the
// refused download's own card offers Update Ollama or says what to do instead (owner-approved feature).
describe("a download Ollama refuses as too old", () => {
  const TAG = "qwen3.5:9b";
  const REFUSED: Partial<RunOutcome> = { ok: false, code: 1, summary: "refused",
    cause: { code: "ollama_too_old", line: "Ollama is too old for this model: model requires ollama version 0.40.21 or newer.",
      fix: "Update Ollama, then download again." } };

  /** A confirmed download in the upgrade card whose runs answer in turn: the refused pull, then the lookup. */
  function refusedDownload(lookup: Partial<RunOutcome>) {
    const c = context("download", { clicked: true, data: { kind: "download", tag: TAG, update: false } });
    const answers = [REFUSED, lookup];
    c.ctx.run = async (request) => {
      c.runs.push(request);
      return { ok: true, code: 0, reason: "exit", json: null, log: null, summary: "done", ...answers.shift() };
    };
    (c.ctx as { anchor?: string | null }).anchor = "upgrade";
    return c;
  }

  /** The online document the lookup prints (engines-online.v1), with Ollama's release as given. */
  const online = (release: Record<string, unknown> | null, offline = false) => ({ schema: "engines-online.v1", checked_at: AT,
    from_cache: false, offline, builds: [], watch: [], ollama_release: release });

  it("looks up the newest Ollama at once, with progress, and offers Update Ollama in the same card", async () => {
    const c = refusedDownload({ json: online({ latest: "0.40.21", installed: "0.40.16", update_available: true, error: null }) });
    await controller.confirm!("c1", c.ctx);
    // The pull, then the read-only lookup: no install, no second download, no go-ahead on the lookup.
    assert.deepEqual(c.runs.map((r) => r.args), [["engines", "pull", TAG, "--format", "jsonl"], REFRESH_ARGS]);
    assert.equal(c.runs[1].ownerGo, undefined);
    assert.equal(c.runs[1].label, "Looking for a newer Ollama");
    // The bar steps aside when the lookup ends; the card's sentence says the result once.
    assert.equal(c.runs[1].resultInTab, true);
    assert.ok(c.requested.includes("engines"));
    const tooOld = (controller.state(c.ctx) as EnginesView).tooOld!;
    assert.equal(tooOld.anchor, "upgrade");
    assert.equal(tooOld.state, "update");
    assert.match(tooOld.line, /0\.40\.21/);
    assert.equal(tooOld.help, "engines.too_old.update");
    assert.deepEqual(tooOld.update, { op: "ollama", args: { step: "update", card: "upgrade" }, label: "engines.action.update_ollama",
      params: { latest: "0.40.21" }, gate: "download" });
    // Its click asks the existing inline question, in this card (not on the Ollama step).
    assert.equal(controller.anchor!("ollama", tooOld.update!.args, c.ctx), "upgrade");
    const ask = context("download");
    await controller.handle("ollama", tooOld.update!.args, ask.ctx);
    assert.equal(ask.asked.length, 1);
    assert.deepEqual(ask.asked[0].data, { kind: "ollama", step: "update" });
  });

  it("says what to do when the lookup gets no answer, finds no newer release, or this PC cannot update by button", async () => {
    const cases: [Partial<RunOutcome>, string, boolean][] = [
      [{ ok: false, code: 1, json: null }, "engines.too_old.failed", false],
      [{ json: online(null, true) }, "engines.too_old.failed", false],
      [{ json: online({ latest: "0.40.16", installed: "0.40.16", update_available: false, error: null }) }, "engines.too_old.current", true],
    ];
    for (const [lookup, help, link] of cases) {
      const c = refusedDownload(lookup);
      await controller.confirm!("c1", c.ctx);
      const tooOld = (controller.state(c.ctx) as EnginesView).tooOld!;
      assert.equal(tooOld.help, help);
      assert.equal(tooOld.update, null);
      // Every outcome has its fix: the download page, or Look Again for no answer.
      assert.equal(tooOld.url !== null, link, help);
      assert.equal(tooOld.again !== null, !link, help);
    }
    // A newer release but no update command here: the download page, never a button that cannot run.
    const c = refusedDownload({ json: online({ latest: "0.40.21", installed: "0.40.16", update_available: true, error: null }) });
    const engines = c.checks.get("engines")!.data as EnginesData;
    engines.cli.ollama_commands!.update = { line: null, argv: null } as unknown as CliCommandLike;
    await controller.confirm!("c1", c.ctx);
    const manual = (controller.state(c.ctx) as EnginesView).tooOld!;
    assert.equal(manual.help, "engines.too_old.manual");
    assert.equal(manual.update, null);
    assert.equal(manual.url, "https://ollama.com/download");
  });

  it("Look Again repeats only the lookup; a forged card name falls back to the Ollama step", async () => {
    const c = refusedDownload({ ok: false, code: 1, json: null });
    await controller.confirm!("c1", c.ctx);
    const again = (controller.state(c.ctx) as EnginesView).tooOld!.again!;
    assert.equal(controller.anchor!(again.op, again.args, c.ctx), "upgrade");
    c.ctx.run = async (request) => { c.runs.push(request); return { ok: true, code: 0, reason: "exit", log: null, summary: "done",
      json: online({ latest: "0.40.21", installed: "0.40.16", update_available: true, error: null }) }; };
    await controller.handle(again.op, again.args, c.ctx);
    assert.deepEqual(c.runs[c.runs.length - 1].args, REFRESH_ARGS);
    assert.equal((controller.state(c.ctx) as EnginesView).tooOld!.state, "update");
    assert.equal(controller.anchor!("ollama", { step: "update", card: "elsewhere" }, c.ctx), "ollama");
  });

  it("a late or repeated lookup, an outside update and a missing upgrade card leave no stale or lost block", async () => {
    // The refusal is cleared while its lookup runs: the late answer does not bring it back.
    const c = refusedDownload({});
    const answers = [REFUSED, {}];
    c.ctx.run = async (request) => {
      c.runs.push(request);
      if (c.runs.length === 2) {
        delete c.ctx.memory["engines.ollamaTooOld"];
      }
      return { ok: true, code: 0, reason: "exit", json: null, log: null, summary: "done", ...answers.shift() };
    };
    await controller.confirm!("c1", c.ctx);
    assert.equal((controller.state(c.ctx) as EnginesView).tooOld, null);
    const d = refusedDownload({ json: online({ latest: "0.40.21", installed: "0.40.16", update_available: true, error: null }) });
    await controller.confirm!("c1", d.ctx);
    // A download refused as busy started nothing, so the earlier refusal and its fix stay.
    const busy = context("download", { clicked: true, data: { kind: "download", tag: TAG, update: false },
      outcome: { ok: false, code: null, reason: "busy" } });
    busy.ctx.memory = d.ctx.memory;
    await controller.confirm!("c1", busy.ctx);
    assert.ok((controller.state(busy.ctx) as EnginesView).tooOld);
    // Look Again while a lookup is still running starts no second one.
    (d.ctx.memory["engines.ollamaTooOld"] as { state: string }).state = "checking";
    const before = d.runs.length;
    await controller.handle("tooOldLook", { card: "upgrade" }, d.ctx);
    assert.equal(d.runs.length, before);
    // Not Now takes the upgrade card away: the block moves to the model table, with its button.
    d.ctx.memory["engines.ollamaTooOld"] = { ...(d.ctx.memory["engines.ollamaTooOld"] as object), state: "update" };
    const upgrade = (controller.state(d.ctx) as EnginesView).upgrade!;
    await controller.handle("notNow", { tag: upgrade.suggested.tag }, d.ctx);
    const moved = (controller.state(d.ctx) as EnginesView).tooOld!;
    assert.equal(moved.anchor, "table");
    assert.deepEqual(moved.update!.args, { step: "update", card: "table" });
    // Ollama was updated outside the tab: the status shows another version, so the refusal is history.
    (d.checks.get("engines")!.data as EnginesData).cli.ollama.version = "99.0.0";
    assert.equal((controller.state(d.ctx) as EnginesView).tooOld, null);
  });

  it("a successful Ollama update or a new download clears the card; other failures never start the lookup", async () => {
    const c = refusedDownload({ json: online({ latest: "0.40.21", installed: "0.40.16", update_available: true, error: null }) });
    await controller.confirm!("c1", c.ctx);
    const update = context("download", { clicked: true, data: { kind: "ollama", step: "update" } });
    update.ctx.memory = c.ctx.memory;
    await controller.confirm!("c1", update.ctx);
    assert.equal((controller.state(update.ctx) as EnginesView).tooOld, null);
    // Any other failed download is left to its own run bar: no lookup runs.
    const other = context("download", { clicked: true, data: { kind: "download", tag: TAG, update: false },
      outcome: { ok: false, code: 1, cause: { code: "ollama_error", line: "x", fix: "y" } } });
    await controller.confirm!("c1", other.ctx);
    assert.equal(other.runs.length, 1);
    assert.equal((controller.state(other.ctx) as EnginesView).tooOld, null);
  });
});

/** The shape of a status command entry, loose enough to say "no command on this PC". */
type CliCommandLike = { line: string | null; argv: string[] | null };

describe("suggestedAction: one decision for the upgrade card and the suggested row", () => {
  const base: SuggestedActionInput = { installed: true, dismissed: false, cardDrawn: false, trialDone: false, canMakeDefault: true, hasSize: true };
  // Each case: the facts that differ from `base`, then the expected kind and label (null: no action).
  const cases: Array<[string, Partial<SuggestedActionInput>, string | null, string | null]> = [
    ["card, not on PC, size", { cardDrawn: true, installed: false }, "download", "engines.action.download_size"],
    ["card, not on PC, no size", { cardDrawn: true, installed: false, hasSize: false }, "download", "engines.action.download"],
    ["card, on PC, no trial", { cardDrawn: true }, "trial", "engines.action.trial"],
    ["card, on PC, trial done", { cardDrawn: true, trialDone: true }, "makeDefault", "engines.action.make_default"],
    ["card, install unknown, no trial", { cardDrawn: true, installed: null }, "trial", "engines.action.trial"],
    ["card ignores canMakeDefault", { cardDrawn: true, trialDone: true, canMakeDefault: false }, "makeDefault", "engines.action.make_default"],
    ["row, set aside, on PC", { dismissed: true }, "showUpgrade", "engines.action.show_upgrade_model"],
    ["row, set aside, not on PC", { dismissed: true, installed: false }, "showUpgrade", "engines.action.show_upgrade_model"],
    ["row, not on PC, size", { installed: false }, "download", "engines.action.download_row_size"],
    ["row, not on PC, no size", { installed: false, hasSize: false }, "download", "engines.action.download_row"],
    ["row, on PC, may switch", {}, "makeDefault", "engines.action.make_default"],
    ["row, on PC, may not switch", { canMakeDefault: false }, null, null],
    ["row, install unknown", { installed: null }, null, null],
    ["row never offers a trial", { trialDone: false }, "makeDefault", "engines.action.make_default"],
  ];
  for (const [name, over, kind, label] of cases) {
    it(name, () => {
      const got = suggestedAction({ ...base, ...over });
      assert.equal(got?.kind ?? null, kind);
      assert.equal(got?.label ?? null, label);
    });
  }
});
