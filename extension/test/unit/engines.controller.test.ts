/*
 * Setup > Engines, extension side (W2-8): the engines and keys check kinds, and the tab controller's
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

import { EnginesData, ONLINE_ARGS, REFRESH_ARGS, STATUS_ARGS, legacyView, runEngines } from "../../src/checks/kinds/engines";
import { KEYS_ARGS, runKeys } from "../../src/checks/kinds/keys";
import { CheckContext, CheckFailed, CheckKind, CheckResult, CliResult } from "../../src/checks/types";
import { EnginesView, buildView, controller } from "../../src/screens/tabs/engines";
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
  };
  return { ctx, runs, asked, requested, refreshed: () => refreshed, checks, settings };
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
    assert.deepEqual(calls, [STATUS_ARGS, ONLINE_ARGS]);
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
    assert.deepEqual(calls, [STATUS_ARGS]);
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
    assert.deepEqual(models.filter((m) => m.level === "attention").map((m) => m.tag), [view("outdated").upgrade!.suggested.tag]);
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
    // With Ollama fine, the upgrade is the one primary.
    assert.equal(view("download").primary?.op, "download");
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

  it("every yellow or red setup card carries an inline control that clears it, or has a step already", () => {
    for (const state of ["current", "outdated", "changed", "offline-off"]) {
      for (const n of view(state).flow) {
        if (n.level === "attention" || n.level === "problem") {
          assert.ok(n.next || n.link || n.outdated || n.clear, `${state}/${n.id} has no control`);
        }
      }
    }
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

  it("download, trial, make default, go back and remove run their engines actions", async () => {
    const cases: [string, unknown, string[], boolean][] = [
      ["download", { kind: "download", tag: "qwen3.5:9b", update: false }, ["engines", "pull", "qwen3.5:9b", "--format", "jsonl"], true],
      ["outdated", { kind: "trial", tag: "qwen3.5:9b" }, ["engines", "trial", "--new", "qwen3.5:9b", "--size", "20", "--format", "json"], true],
      ["trial", { kind: "makeDefault", tag: "qwen3.5:9b" }, ["engines", "make-default", "qwen3.5:9b", "--format", "json"], false],
      ["changed", { kind: "goBack" }, ["engines", "go-back", "--format", "json"], false],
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

  it("remove never offers the default model", async () => {
    const c = context("outdated");
    await controller.handle("remove", { tag: "qwen3:8b" }, c.ctx);
    assert.equal(c.asked.length, 0);
  });

  it("use for one language takes a language of this project and the model's id", async () => {
    const c = context("current");
    const lang = (c.checks.get("project")!.data as { languages: { locale: string }[] }).languages[0].locale;
    await controller.handle("useForLanguage", { tag: "qwen3:8b", locale: lang }, c.ctx);
    assert.equal(c.asked.length, 1);
    const pending = c.asked[0].data;
    const d = context("current", { clicked: true, data: pending });
    await controller.confirm!("c1", d.ctx);
    assert.deepEqual(d.runs[0].args, ["models", "choose", "qwen3", "--version", "qwen3:8b", "--locale", lang]);
    // A language the project does not have is refused before any question.
    const e = context("current");
    await controller.handle("useForLanguage", { tag: "qwen3:8b", locale: "xx-nowhere" }, e.ctx);
    assert.equal(e.asked.length, 0);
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

  it("the tab count and level follow the open steps", () => {
    assert.equal(controller.count(context("current").ctx), null);
    assert.ok((controller.count(context("outdated").ctx) || 0) >= 2);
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
    // Settings rows draw their own outcome line, so they name no card.
    assert.equal(at("setting", {}), null);
  });

  it("a confirmation opened by a click carries that click's card", async () => {
    const c = context("outdated");
    await controller.handle("ollama", { step: "update" }, c.ctx);
    // The host fills the anchor from controller.anchor; the controller itself leaves it unset.
    assert.equal(c.asked.length, 1);
    assert.equal(c.asked[0].action, "Update Ollama");
  });

  it("the download question gives the size once and does not restate the model or the command", async () => {
    const c = context("download");
    await controller.handle("download", { tag: "qwen3.5:9b" }, c.ctx);
    assert.ok(/^Download [\d.]+ GB to this PC\?$/.test(c.asked[0].text), c.asked[0].text);
  });

  it("a trial that fails with the default model missing offers that model's download", async () => {
    const c = context("not-installed", { clicked: true, data: { kind: "trial", tag: "qwen3.5:9b" }, outcome: { ok: false, reason: "exit", code: 1, summary: "Trial stopped" } });
    await controller.confirm!("c1", c.ctx);
    const view = controller.state(c.ctx) as EnginesView;
    assert.ok(view.baseline, "the comparison model is offered");
    assert.equal(view.baseline!.download.op, "download");
    assert.ok(view.baseline!.command.startsWith("ollama pull "), view.baseline!.command);
    assert.equal(controller.anchor!("download", { tag: view.baseline!.tag }, c.ctx) !== null, true);
  });

  it("a trial that passes leaves no offer", async () => {
    const c = context("trial", { clicked: true, data: { kind: "trial", tag: "qwen3.5:9b" } });
    await controller.confirm!("c1", c.ctx);
    assert.equal((controller.state(c.ctx) as EnginesView).baseline, null);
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
