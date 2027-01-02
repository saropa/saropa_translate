/*
 * Run > Translate, the extension side: the check kind, the view model and the three confirmed runs,
 * through the real screen host and run service with a fake spawn.
 *
 * The rule under test above all: a translation run starts only from the click on its confirm bar, and
 * only that child gets the owner go-ahead. No process, model or project file is touched.
 */
import * as assert from "node:assert/strict";
import * as path from "node:path";
import { describe, it } from "node:test";

import { FIX_LIST_MAX, FOLDER_PREVIEW_MAX, languagePlans, runTranslateFacts, TranslateFacts, VarietyTagFacts, varietyPreviewFacts } from "../../src/checks/kinds/flutter";
import { Scheduler } from "../../src/checks/scheduler";
import { CheckContext, CheckDefinition, CheckKind, CliResult, EnginesStatus, PrereqData, ProjectCheck } from "../../src/checks/types";
import { OWNER_GO_ENV, OWNER_GO_VALUE } from "../../src/pageGate";
import { RunService } from "../../src/screens/runService";
import { PanelFactory, ScreenHost } from "../../src/screens/screenPanel";
import { ServiceRouter } from "../../src/screens/services";
import { controller, fixWhen, jobSkipped, jobsWithFixes, keepFixesWithFailure, placeJobFixes, placeRegistered, TranslateState } from "../../src/screens/tabs/translate";
import { shownResult, tableRowLine } from "../../src/screens/tabs/overview";
import { clearUndo, offeredRun, undoLine } from "../../src/screens/undo";
import { registeredFromCauses, registeredFromRows } from "../../src/screens/duplicates";
import { TabContext } from "../../src/screens/tab";
import { JobRow } from "../../src/types";
import { HELPER_ARGS, HelperControl, helperCommand } from "../../src/services/helper";
import { SHOW_RUN_COMMAND, ToScreen } from "../../src/screens/protocol";
import { FakeChild, FakeSpawn, FakeTimers, flush } from "./fakeChild";
import { t } from "./helpers";

/**
 * A translation run's command without the pause file the run service adds (its own temp path), after
 * checking the file is there: every real translation run can be paused from the run bar.
 */
function runCommand(args: string[]): string[] {
  const at = args.indexOf("--pause-file");
  assert.ok(at > 0 && args[at + 1], "a translation run carries its pause file");
  return [...args.slice(1, at), ...args.slice(at + 2)];
}

const FOLDER = path.resolve("proj");
const PRE: PrereqData = {
  state: "ok", python: { found: true, version: "3.14.0", path: "py", ok: true, command: ["py"] },
  tool: { found: true, folder: "T" }, folder: { open: true, path: FOLDER }, minimum: "3.11"
};

/** An engine that is ready (or not), with one listed model. */
function engines(over: Partial<EnginesStatus["ollama"]> = {}, installed = true, state: "current" | "old" = "current"): EnginesStatus {
  return {
    schema: "engines-status.v1", ollama: { installed: true, running: true, version: "0.40", ...over }, gpu: { vram_gb: 8 },
    default: { model: "qwen3:8b", state, replaced_by: state === "old" ? "qwen3.5:9b" : null, evidence: [] },
    models: [{
      tag: "qwen3:8b", name: "Qwen 3 8B", size_gb: 5.2, installed, fits: true, vram_need_gb: 6.7, need_source: "measured",
      license: "Apache 2.0", quality: null, in_use: true, state: "current"
    }],
    list_date: "2026-11-29", list_age_days: 0, online: null, redo_count: 0,
  };
}

const PROJECT = {
  state: "ok",
  languages: [{ locale: "de", name: "German" }, { locale: "ja", name: "Japanese" }, { locale: "fr", name: "French" },
  { locale: "en-GB", name: "English (UK)" }],
  problems: [{ resource: "l/app_de.arb", key: "hello", locale: "de", english: "Hello" }],
} as unknown as ProjectCheck;

/** A run-dry.v1 document with n requests per (locale, level). */
function dry(spec: [string, string, number][]) {
  const requests = spec.flatMap(([locale, level, n]) => Array.from({ length: n }, (_x, i) =>
    ({ resource: `l/app_${locale}.arb`, key: i === 0 ? "hello" : `k${i}`, locale, level, model: "qwen3:8b" })));
  const locales = Object.fromEntries(spec.map(([l]) => [l, { model: "qwen3:8b" }]));
  return { schema: "run-dry.v1", project: "proj", estimate: { locales }, requests };
}

/** The check data the tab shows. */
function facts(spec: [string, string, number][], over: Partial<TranslateFacts> = {}): TranslateFacts {
  return {
    project: "proj", languages: languagePlans(dry(spec)), planError: null,
    regional: { locales: ["en-GB"], writes: 2, create: [], changes: [{ locale: "en-GB", previous: "Color", value: "Colour" }], errors: 0 },
    regionalError: null, flutter: true, manifest: { stale: true, differences: ["templateKeys", "de"] }, manifestError: null, ...over
  };
}

/** A Review check result: whether writes are allowed, and whether the tool says it never writes the project. */
function reviewOf(approved: boolean | null, readOnly = false) {
  return { approval: { approved, name: "my_app", ...(readOnly ? { protected: true } : {}) }, exportFolder: path.join(FOLDER, "reports") };
}

/** The project's step list (after-run-steps.v1) with the given steps; none by default. */
function noSteps(steps: unknown[] = []): unknown {
  return {
    list: {
      schema: "after-run-steps.v1", project: "proj", error: null, approved: true, log_folder: "L", steps, applied: false,
      refused: []
    }, presets: []
  };
}

/** A host over fakes, with the real translate controller. */
async function rig(opts: {
  engines?: EnginesStatus; facts?: () => TranslateFacts | Promise<TranslateFacts>; translation?: boolean;
  /** The project check (the language table); PROJECT by default. */
  project?: ProjectCheck;
  review?: () => unknown; pc?: unknown; helper?: HelperControl; pickFile?: (request: { folders?: boolean }) => Promise<string | null>;
  /** The gear options (C-F), e.g. run.confirmWrites ("Ask before every file change"); none by default. */
  options?: Record<string, boolean>;
  /** The engine check fails from the first read on (no earlier good result), so the tab sees it as unreadable. */
  enginesUnreadable?: true;
  /** The holding check (texts a stopped run left unsaved); absent: the check is not defined, as before it existed. */
  holding?: () => unknown
} = {}) {
  const timers = new FakeTimers();
  const spawn = new FakeSpawn();
  const posted: ToScreen[] = [];
  // The screens opened, in order, so a test sees which screen a command brought up.
  const created: string[] = [];
  // The VS Code commands the host ran (executeCommand), in order.
  const commands: string[] = [];
  let send: (raw: unknown) => void = () => undefined;
  let n = 0;
  // Every check gets its own time, as two real checks never share one.
  let clock = Date.parse("2026-12-01T00:00:00Z");
  const current = {
    review: opts.review || (() => reviewOf(true)), facts: opts.facts || (() => facts([["de", "missing", 3], ["de", "outdated", 1], ["ja", "failed", 2]])),
    engines: opts.engines || engines(), afterRun: (): unknown => noSteps()
  };
  // The tool is asked for the steps before every translation run. With none on in the list it answers at once,
  // as the real tool does; those children are kept apart so spawn.calls holds the runs a test is about.
  const befores: string[][] = [];
  const spawnRun: FakeSpawn["spawn"] = (file, args, options) => {
    const list = current.afterRun() as { list: { steps: { when?: string; auto: boolean }[] } };
    if (!args.includes("run-auto") || list.list.steps.some((s) => s.when === "before" && s.auto)) {
      return spawn.spawn(file, args, options);
    }
    befores.push(args.slice(1));
    const child = new FakeChild();
    setImmediate(() => child.out(JSON.stringify({ schema: "after-run-result.v1", project: "proj", runs: [], refused: [], skipped: [] })).close(0));
    return child as unknown as ReturnType<FakeSpawn["spawn"]>;
  };
  const def = (kind: CheckKind, data: () => unknown): CheckDefinition =>
    ({ kind, triggers: {}, needsFolder: false, run: () => Promise.resolve(data()) });
  const scheduler = new Scheduler({
    definitions: [def("prereq", () => PRE), def("project", () => opts.project ?? PROJECT),
    // A failing read rejects the check, as a status command that printed nothing readable does.
    opts.enginesUnreadable ? { kind: "engines", triggers: {}, needsFolder: false, run: () => Promise.reject(new Error("engines unreadable")) }
      : def("engines", () => current.engines),
    def("flutter", () => current.facts()), def("review", () => current.review()),
    // The project's step list with no step (work item 18b).
    def("after_run", () => current.afterRun()),
    ...(opts.pc !== undefined ? [def("pc", () => opts.pc)] : []),
    ...(opts.holding ? [def("holding", opts.holding)] : [])],
    context: () => ({}) as CheckContext, cache: null, timers, now: () => new Date((clock += 1000)), folder: () => FOLDER, frozen: null,
  });
  // Declared before `runs` so `runs` callbacks can close over `host` before `new ScreenHost(...)` is constructed.
  // eslint-disable-next-line prefer-const
  let host: ScreenHost;
  const runs = new RunService({
    // Agent markers as an extension host can inherit them: only a clicked approval change drops them.
    t, repo: () => "T", python: () => ["py"], logRoot: () => FOLDER,
    env: () => ({ [OWNER_GO_ENV]: "leaked", CLAUDECODE: "1", CLAUDE_CODE_ENTRYPOINT: "cli", CLAUDE_CODE_TMPDIR: "D:\\t" }),
    // The checks' clock, as in the extension: whether a check began after a run ended compares the two.
    now: () => new Date((clock += 1000)), suspendWatch: () => scheduler.suspendWatch(), requestCheck: (k, r) => scheduler.request(k, r),
    onChange: (section) => host.runChanged(section), spawn: spawnRun, newId: () => `r${++n}`,
    writeLog: (root) => path.join(root, "reports", "x.log"),
  });
  const factory: PanelFactory = {
    create: (section, _title, events) => {
      created.push(section);
      send = (raw) => events.message(raw);
      return { post: (m) => { posted.push(JSON.parse(JSON.stringify(m))); }, reveal: () => undefined, visible: true, dispose: () => undefined };
    },
  };
  host = new ScreenHost({
    t, factory, scheduler, runs,
    services: new ServiceRouter({
      render: { request: () => Promise.resolve(null), dispose: () => undefined },
      lookup: { request: () => Promise.resolve(null), dispose: () => undefined }
    }),
    project: () => ({ name: "proj", folder: FOLDER }), dev: () => false, translation: opts.translation ?? true,
    // The commands the host runs are recorded, so a test can see Resume focus the sidebar's run view.
    options: () => opts.options ?? {}, strings: () => ({}), lang: "en", openFile: () => undefined,
    executeCommand: (command: string) => { commands.push(command); },
    newId: () => `i${++n}`, fixtures: null, log: () => undefined,
    helper: opts.helper, pickFile: opts.pickFile as never,
  });
  host.open("translate");
  const message = async (raw: unknown) => { send(raw); await flush(30); };
  await message({ type: "ready" });
  // The step list is read in this window (as the Languages page, or the run before, reads it in the extension).
  scheduler.request("after_run", "test");
  await flush(30);
  const state = (): TranslateState & { confirm: { id: string; text: string; action: string } | null } => {
    const tabs = posted.filter((m) => m.type === "tab" && m.tab === "translate") as unknown as { state: never }[];
    return tabs[tabs.length - 1].state;
  };
  const op = (name: string, args?: unknown) => message({ type: "op", tab: "translate", op: name, args });
  // Owner ruling: the first click is the go-ahead, so the fallback question of Translate and Translate Only is direct and
  // the host redeems it at once; no bar is left to click. With a bar open (the gear option or a paused run keeps the
  // question) the click is sent; without one the run has already started, so there is nothing more to send.
  const confirm = () => state().confirm ? message({ type: "confirm", tab: "translate", confirmId: state().confirm!.id }) : flush(30);
  // Update Flutter Text List is one click (plan 6b): its button's own token is the act, no confirm bar.
  const update = () => message({ type: "confirm", tab: "translate", confirmId: state().manifestUpdate!.token });
  // Create Regional English / Varieties is one click too (plan 6b and 9.8): its token is the act.
  const regional = () => message({ type: "confirm", tab: "translate", confirmId: state().regionalWrite!.token });
  return { host, spawn, befores, posted, message, state, op, confirm, update, regional, current, scheduler, runs, created, commands };
}

describe("translate and the project's write approval", () => {
  it("not approved: no write is asked; Allow Changes asks, records the approval, and the writes return", async () => {
    const r = await rig({ review: () => reviewOf(false) });
    assert.equal(r.state().approval, "needed");
    for (const op of ["translate", "regional", "manifest"]) {
      await r.op(op);
      assert.ok(!r.state().confirm, op);
    }
    // The op alone (not a click) opens no question and runs nothing.
    await r.op("approveProject");
    assert.ok(!r.state().confirm);
    assert.equal(r.spawn.calls.length, 0, "nothing runs from an op");
    // A made-up token is refused by the host: still nothing runs.
    await r.message({ type: "confirm", tab: "translate", confirmId: "forged" });
    assert.equal(r.spawn.calls.length, 0, "a token the host did not issue runs nothing");
    // One click: the button's own token is the act, no confirm bar first.
    const token = r.state().approvalSwitch!.token;
    assert.equal(r.state().approvalSwitch!.allowed, false);
    r.current.review = () => reviewOf(true);
    await r.message({ type: "confirm", tab: "translate", confirmId: token });
    assert.deepEqual(r.spawn.calls[0].args.slice(-4), ["projects", "approve", "my_app", "--yes"]);
    // While it runs the button waits (busy), and a second click on it starts nothing.
    assert.equal(r.state().approvalSwitch!.busy, true);
    await r.message({ type: "confirm", tab: "translate", confirmId: r.state().approvalSwitch!.token });
    assert.equal(r.spawn.calls.length, 1, "a double click runs the approval once");
    // The owner's click: the inherited agent markers are gone for this child; user config stays.
    const env = r.spawn.calls[0].options.env!;
    assert.equal(env.CLAUDECODE, undefined);
    assert.equal(env.CLAUDE_CODE_ENTRYPOINT, undefined);
    assert.equal(env.CLAUDE_CODE_TMPDIR, "D:\\t");
    assert.equal(env[OWNER_GO_ENV], undefined);
    r.spawn.calls[0].child.close(0);
    await flush(30);
    assert.equal(r.state().approval, "ok_or_unknown");
    // Once allowed, the switch's token takes the approval back, also one click.
    assert.equal(r.state().approvalSwitch!.allowed, true);
    // Success adds no green line (one fact, once): the switch itself shows the new state.
    assert.equal(r.state().approvalDone, "");
    assert.equal(r.state().approvalSwitch!.busy, undefined, "settled: the button is free again");
    // The used token does not act twice, and its click is not silent: the line says nothing changed.
    await r.message({ type: "confirm", tab: "translate", confirmId: token });
    assert.equal(r.spawn.calls.length, 1);
    assert.match(r.state().approvalNote, /out of date, so nothing changed/);
    // The project is allowed and no button is drawn for it, so the line names none and is not an error.
    assert.match(r.state().approvalNote, /Changes to this project are allowed\./);
    assert.equal(r.state().approvalError, "");
    // The fresh token still acts, and its result replaces the stale line.
    await r.message({ type: "confirm", tab: "translate", confirmId: r.state().approvalSwitch!.token });
    assert.deepEqual(r.spawn.calls[1].args.slice(-3), ["projects", "revoke", "my_app"]);
    r.spawn.calls[1].child.close(0);
    await flush(30);
    assert.deepEqual([r.state().approvalError, r.state().approvalNote], ["", ""]);
  });

  it("an Allow Changes click without a token (a folder the tool does not know) says why", async () => {
    const r = await rig({ review: () => ({ approval: { approved: false, name: null }, exportFolder: path.join(FOLDER, "reports") }) });
    // The project check of this rig does not register the folder, so no name and no token.
    assert.equal(r.state().approvalSwitch, null);
    await r.op("approveProject");
    assert.equal(r.spawn.calls.length, 0);
    assert.match(r.state().approvalError, /cannot be allowed yet\. Click Refresh at the top of this screen/);
  });

  it("an approval lost after the update button was drawn stops the write with a visible line", async () => {
    const r = await rig();
    const token = r.state().manifestUpdate!.token;
    r.current.review = () => reviewOf(false);
    r.scheduler.request("review", "test");
    await flush(30);
    // No longer writable: the button goes, but a click on the token the screen still showed is checked again.
    assert.equal(r.state().manifestUpdate, null);
    await r.message({ type: "confirm", tab: "translate", confirmId: token });
    assert.equal(r.spawn.calls.length, 0);
    assert.match(r.state().result!.line, /Allow changes to this project first: use Allow Changes on this screen/);
  });

  it("read-only is named as such, and an unknown approval runs as before", async () => {
    const readOnly = await rig({ review: () => reviewOf(false, true) });
    assert.equal(readOnly.state().approval, "read_only");
    await readOnly.op("approveProject");
    assert.ok(!readOnly.state().confirm);
    const unknown = await rig({ review: () => reviewOf(null) });
    assert.ok(unknown.state().manifestUpdate, "an unknown approval still offers the update");
  });
});

describe("translate approval result lines", () => {
  it("a failed approval keeps its log reachable", async () => {
    const r = await rig({ review: () => reviewOf(false) });
    await r.message({ type: "confirm", tab: "translate", confirmId: r.state().approvalSwitch!.token });
    r.spawn.calls[0].child.close(1);
    await flush(30);
    assert.notEqual(r.state().approvalError, "");
    assert.ok(r.state().approvalLogRef);
  });

  it("the allowed line goes once the approval is taken back elsewhere", async () => {
    const r = await rig({ review: () => reviewOf(false) });
    r.current.review = () => reviewOf(false);
    await r.message({ type: "confirm", tab: "translate", confirmId: r.state().approvalSwitch!.token });
    r.current.review = () => reviewOf(true);
    r.spawn.calls[0].child.close(0);
    await flush(30);
    assert.equal(r.state().approvalDone, "");
    // Another tab disallows: only the Review check changes here.
    r.current.review = () => reviewOf(false);
    r.scheduler.request("review", "changes disallowed");
    await flush(30);
    assert.equal(r.state().approvalSwitch!.allowed, false);
    assert.equal(r.state().approvalDone, "");
  });

  it("the allowed line goes when the revoke lands before the tab ever saw the allowed state", async () => {
    // Every recheck reports not allowed, as when it was allowed and taken back while away.
    const r = await rig({ review: () => reviewOf(false) });
    await r.message({ type: "confirm", tab: "translate", confirmId: r.state().approvalSwitch!.token });
    r.spawn.calls[0].child.close(0);
    await flush(30);
    r.scheduler.request("review", "changes disallowed");
    await flush(30);
    assert.equal(r.state().approvalDone, "");
  });
});

describe("translate check kind", () => {
  /** A check context whose commands answer from a table. */
  function context(answers: Record<string, Partial<CliResult>>, flutter: boolean, calls: string[][]): CheckContext {
    return {
      project: { name: "proj", folder: FOLDER }, data: "D", exists: () => flutter,
      cli: async (args: string[]) => {
        calls.push(args);
        return { code: 0, stdout: "", stderr: "", json: null, reason: "exit", ...answers[args[0]] } as CliResult;
      },
    } as unknown as CheckContext;
  }

  it("counts levels per language and reads only with preview flags", async () => {
    const calls: string[][] = [];
    const data = await runTranslateFacts(context({
      run: { json: dry([["de", "missing", 2], ["de", "outdated", 1], ["de", "failed", 1]]) },
      variants: { json: { schema: "variants-dry.v1", locales: [], writes: 0, would_create: [], changes: [], errors: [] } },
      manifest: { code: 1, json: { schema: "manifest-check.v1", stale: true, differences: ["de"] } },
    }, true, calls), () => null);
    const de = data.languages![0];
    assert.deepEqual([de.missing, de.changed, de.broken, de.model], [2, 1, 1, "qwen3:8b"]);
    assert.deepEqual(data.manifest, { stale: true, differences: ["de"] });
    for (const call of calls) {
      assert.ok(call.includes("--dry-run") || call.includes("--check"), call.join(" "));
    }
    // With no saved name the folder names the project.
    assert.equal(calls[0][1], FOLDER);
  });

  // W1: the full request list of contacts passed the 50,000,000-character check cap, so the count asks for the
  // summary, takes its counts from by_locale (the cut request list would undercount) and its preview from the rows.
  it("asks for the summary count and reads per-language counts from by_locale", async () => {
    const calls: string[][] = [];
    const doc = {
      ...dry([["de", "missing", 2], ["fr", "failed", 1]]), requests_total: 12_003,
      by_locale: {
        de: { missing: 9_000, changed: 2_000, broken: 1_000, model: "qwen3:8b" },
        fr: { missing: 0, changed: 0, broken: 3, model: "qwen3:8b" }
      },
      held: [{ resource: "l/app_de.arb", key: "h", locale: "de", model: "qwen3:8b" }], held_total: 70
    };
    const data = await runTranslateFacts(context({
      run: { json: doc },
      variants: { json: { schema: "variants-dry.v1", locales: [], writes: 0, would_create: [], changes: [], errors: [] } },
    }, false, calls), () => null);
    assert.deepEqual(calls[0], ["run", FOLDER, "--dry-run", "--json", "--summary", "--all-held"]);
    const [de, fr] = data.languages!;
    assert.deepEqual([de.locale, de.missing, de.changed, de.broken, de.model], ["de", 9_000, 2_000, 1_000, "qwen3:8b"]);
    assert.deepEqual([fr.locale, fr.missing, fr.broken], ["fr", 0, 3]);
    // The preview still comes from the rows the summary kept.
    assert.deepEqual(de.preview.map((p) => p.key), ["hello", "k1"]);
    // Held rows beyond the listed ones are counted, not lost.
    assert.equal(data.held!.length, 1);
    assert.equal(data.heldTotal, 70);
  });

  it("names a language listed only in by_locale, and a full document still counts its rows", () => {
    const summary = languagePlans({ requests: [], by_locale: { ja: { missing: 4, model: null } } });
    assert.deepEqual(summary.map((p) => [p.locale, p.missing, p.changed, p.broken, p.model, p.preview.length]),
      [["ja", 4, 0, 0, null, 0]]);
    const full = languagePlans(dry([["de", "outdated", 3]]));
    assert.deepEqual([full[0].changed, full[0].missing], [3, 0]);
  });

  it("uses the saved name, keeps one part's failure apart and skips the list outside Flutter", async () => {
    const calls: string[][] = [];
    const registry = JSON.stringify({ projects: { saved: { path: FOLDER } } });
    const data = await runTranslateFacts(context({
      run: { code: 2, stderr: "first\nno model chosen" },
      variants: { json: { schema: "variants-dry.v1", locales: ["en-GB"], writes: 1, would_create: [{ locale: "en-GB" }] } },
    }, false, calls), () => registry);
    assert.equal(calls[0][1], "saved");
    assert.equal(data.planError, "no model chosen");
    // Without a log writer there is no path to show; with one, the part that failed gets its own log.
    assert.equal(data.planLog, undefined);
    const written: string[] = [];
    const logging = context({ run: { code: 2, stderr: "no model chosen" } }, false, []);
    logging.failureLog = (text) => { written.push(text); return "R/x.log"; };
    assert.equal((await runTranslateFacts(logging, () => null)).planLog, "R/x.log");
    assert.ok(written[0].includes("no model chosen"));
    assert.equal(data.regional!.writes, 1);
    assert.equal(calls.length, 2);
    assert.equal(data.manifest, null);
  });

  it("draws no text list for a project without one, and names a missing English file", async () => {
    const none = await runTranslateFacts(context({
      manifest: { json: { schema: "manifest-check.v1", applies: false, stale: false, differences: [] } },
    }, true, []), () => null);
    assert.deepEqual([none.manifest, none.manifestError, none.manifestMissing], [null, null, undefined]);
    // The hand-chosen place goes with the check, so choosing another file can clear the warning.
    const calls: string[][] = [];
    const ctx = context({
      manifest: {
        code: 2, stderr: "missing", json: {
          schema: "manifest-check.v1", applies: true,
          missing_template: "lib/l10n/app_en.arb"
        }
      }
    }, true, calls);
    ctx.manifestPlace = { folder: null, template: "a.arb" };
    const lost = await runTranslateFacts(ctx, () => null);
    assert.equal(lost.manifestMissing, "lib/l10n/app_en.arb");
    assert.equal(lost.manifest, null);
    assert.deepEqual(calls.filter((c) => c[0] === "manifest")[0].slice(2), ["--check", "--json", "--template", "a.arb"]);
  });

  it("keeps the regional files found on disk, dropping malformed rows, and nothing when none", async () => {
    const found = [{ locale: "en-GB", folder: "x", covered: true }, { locale: "en-AU", covered: false }, { nope: 1 }, null];
    const withFound = await runTranslateFacts(context({
      variants: { json: { schema: "variants-dry.v1", locales: [], writes: 0, would_create: [], found_on_disk: found } },
    }, false, []), () => null);
    assert.deepEqual(withFound.regional!.found, [{ locale: "en-GB", folder: "x", covered: true }, { locale: "en-AU", folder: "", covered: false }]);
    const none = await runTranslateFacts(context({
      variants: { json: { schema: "variants-dry.v1", locales: [], writes: 0, would_create: [], found_on_disk: [] } },
    }, false, []), () => null);
    assert.equal(none.regional!.found, undefined);
  });

  it("keeps the same language found in two folders as two rows, with one preview per folder", async () => {
    const found = [{ locale: "en-GB", folder: "a/msgs", covered: false }, { locale: "en-GB", folder: "b/msgs", covered: false }];
    const calls: string[][] = [];
    const ctx = {
      project: { name: "proj", folder: FOLDER }, data: "D", exists: () => false,
      cli: async (args: string[]) => {
        calls.push(args);
        return {
          code: 0, stdout: "", stderr: "", json: null, reason: "exit",
          ...(args[0] === "projconf" ? {
            json: {
              schema: "project-config-change.v1", applied: false, dry_run: true, refused: [],
              preview: { lines: ["+ resources:"], resources_pinned: [] }
            }
          }
            : { variants: { json: { schema: "variants-dry.v1", locales: [], writes: 0, would_create: [], found_on_disk: found } } }[args[0]])
        } as CliResult;
      },
    } as unknown as CheckContext;
    const data = await runTranslateFacts(ctx, () => null);
    assert.deepEqual(data.regional!.found, found);
    assert.deepEqual(calls.filter((c) => c[0] === "projconf").map((c) => c[6]).sort(), ["a/msgs", "b/msgs"]);
    assert.deepEqual(Object.keys(data.regional!.previews!).sort(), ["a/msgs", "b/msgs"]);
  });

  it("previews Set Up This Folder per uncovered folder with a read-only dry run, and says why when it cannot", async () => {
    const found = [{ locale: "en-GB", folder: "assets/words", covered: false }, { locale: "en-AU", folder: "assets/words", covered: false },
    { locale: "en-CA", folder: "bad", covered: false }, { locale: "en-NZ", folder: "lib/l10n", covered: true }];
    const calls: string[][] = [];
    const answers = (args: string[]) => args[6] === "assets/words"
      ? {
        json: {
          schema: "project-config-change.v1", applied: false, dry_run: true, refused: [], preview: {
            lines: ["+ resources:", '+ locales: "en-GB"'], resources_pinned: [{ name: "app", locales: ["de"] }, null, { name: 5 }]
          }
        }
      }
      : {
        code: 1, json: {
          schema: "project-config-change.v1", applied: false, dry_run: true,
          refused: [{ reason_key: "projconf.refused.invalid_value", reason: "x" }]
        }
      };
    const ctx = {
      project: { name: "proj", folder: FOLDER }, data: "D", exists: () => false,
      cli: async (args: string[]) => {
        calls.push(args);
        return {
          code: 0, stdout: "", stderr: "", json: null, reason: "exit",
          ...(args[0] === "projconf" ? answers(args) : {
            variants: {
              json: {
                schema: "variants-dry.v1", locales: [], writes: 0,
                would_create: [], found_on_disk: found
              }
            }
          }[args[0]])
        } as CliResult;
      },
    } as unknown as CheckContext;
    const data = await runTranslateFacts(ctx, () => null);
    const asked = calls.filter((c) => c[0] === "projconf");
    // One read-only call per uncovered folder (the covered one is not asked), always with --dry-run.
    assert.deepEqual(asked.map((c) => c[6]), ["assets/words", "bad"]);
    for (const c of asked) {
      assert.deepEqual([c[2], c[3], c[4], c[5], c[7], c[8]], ["change", "--op", "add-folder-set", "--value", "--dry-run", "--json"]);
    }
    assert.deepEqual(data.regional!.previews, {
      "assets/words": { state: "ok", lines: ["+ resources:", '+ locales: "en-GB"'], pinned: [{ name: "app", locales: ["de"] }] },
      bad: { state: "refused", lines: [], pinned: [], reason: "projconf.refused.invalid_value" }
    });
    // Nothing uncovered: no preview command runs at all.
    const quiet: string[][] = [];
    await runTranslateFacts(context({
      variants: {
        json: {
          schema: "variants-dry.v1", locales: [], writes: 0, would_create: [],
          found_on_disk: [{ locale: "en-GB", folder: "x", covered: true }]
        }
      }
    }, false, quiet), () => null);
    assert.ok(!quiet.some((c) => c[0] === "projconf"));
  });

  /** A check context with `n` uncovered folders (invented names) whose dry runs answer after a tick, counting overlap. */
  function manyFolders(n: number, previous: CheckContext["previous"], seen: { calls: string[]; peak: number; now: number },
    answer?: (folder: string) => Partial<CliResult>): CheckContext {
    const found = Array.from({ length: n }, (_, i) => ({ locale: "en-GB", folder: `d${i}`, covered: false }));
    return {
      project: { name: "proj", folder: FOLDER }, data: "D", exists: () => false, previous,
      failureLog: () => "R/preview.log",
      cli: async (args: string[]) => {
        if (args[0] !== "projconf") {
          return {
            code: 0, stdout: "", stderr: "", reason: "exit",
            json: args[0] === "variants" ? { schema: "variants-dry.v1", locales: [], writes: 0, would_create: [], found_on_disk: found } : null
          } as CliResult;
        }
        seen.calls.push(args[6]);
        seen.now += 1;
        seen.peak = Math.max(seen.peak, seen.now);
        await flush(2);
        seen.now -= 1;
        return {
          code: 0, stdout: "", stderr: "boom", reason: "exit", json: {
            schema: "project-config-change.v1", applied: false,
            dry_run: true, refused: [], preview: { lines: [`+ ${args[6]}`], resources_pinned: [] }
          }, ...answer?.(args[6])
        } as CliResult;
      },
    } as unknown as CheckContext;
  }

  it("bounds the dry runs: a capped number per check, a few at once, the rest skipped with their own state", async () => {
    const seen = { calls: [] as string[], peak: 0, now: 0 };
    const data = await runTranslateFacts(manyFolders(FOLDER_PREVIEW_MAX + 3, null, seen), () => null);
    assert.equal(seen.calls.length, FOLDER_PREVIEW_MAX);
    // Never more than the pool size at the same time.
    assert.ok(seen.peak >= 1 && seen.peak <= 2, `peak ${seen.peak}`);
    const states = Object.values(data.regional!.previews!).map((p) => p.state);
    assert.equal(states.filter((s) => s === "ok").length, FOLDER_PREVIEW_MAX);
    assert.equal(states.filter((s) => s === "skipped").length, 3);
    // The folders keep the order the tool listed them.
    assert.deepEqual(Object.keys(data.regional!.previews!).slice(0, 2), ["d0", "d1"]);
  });

  it("reuses finished previews when nothing they read changed, and asks again for failed ones or after a change", async () => {
    const first = { calls: [] as string[], peak: 0, now: 0 };
    const earlier = await runTranslateFacts(manyFolders(2, null, first, (f) => (f === "d1" ? { json: null } : {})), () => null);
    assert.equal(earlier.regional!.previews!.d0.state, "ok");
    // A dry run with no document is recorded as failed, with the log the card links (never the command's own text).
    assert.deepEqual([earlier.regional!.previews!.d1.state, earlier.regional!.previews!.d1.log], ["failed", "R/preview.log"]);
    const prev = { ok: true, data: earlier } as unknown as CheckContext["previous"];
    // Same inputs: the finished folder is not asked again; the failed one is.
    const again = { calls: [] as string[], peak: 0, now: 0 };
    const next = await runTranslateFacts(manyFolders(2, prev, again), () => null);
    assert.deepEqual(again.calls, ["d1"]);
    assert.deepEqual([next.regional!.previews!.d0.state, next.regional!.previews!.d1.state], ["ok", "ok"]);
    // A different set of found files: nothing is reused.
    const changed = { calls: [] as string[], peak: 0, now: 0 };
    await runTranslateFacts(manyFolders(3, prev, changed), () => null);
    assert.deepEqual(changed.calls.sort(), ["d0", "d1", "d2"]);
    // A check that failed last time gives nothing to reuse.
    const failedBefore = { calls: [] as string[], peak: 0, now: 0 };
    await runTranslateFacts(manyFolders(2, { ok: false, data: earlier } as unknown as CheckContext["previous"], failedBefore), () => null);
    assert.equal(failedBefore.calls.length, 2);
  });

  it("asks again when the project settings change, even with the same languages and covered flags", async () => {
    // Fix: the reuse key ignored the settings text, so a change that kept the languages and flags showed a stale preview.
    const text = { v: "locales: [de]" };
    const read = (file: string) => (file.endsWith("config.yaml") ? text.v : null);
    const first = { calls: [] as string[], peak: 0, now: 0 };
    const earlier = await runTranslateFacts(manyFolders(2, null, first), read);
    const prev = { ok: true, data: earlier } as unknown as CheckContext["previous"];
    // Same settings text: both finished previews are reused, nothing is asked.
    const same = { calls: [] as string[], peak: 0, now: 0 };
    await runTranslateFacts(manyFolders(2, prev, same), read);
    assert.deepEqual(same.calls, []);
    // Different settings text: every folder is asked again.
    text.v = "locales: [de, fr]";
    const changed = { calls: [] as string[], peak: 0, now: 0 };
    await runTranslateFacts(manyFolders(2, prev, changed), read);
    assert.deepEqual(changed.calls.sort(), ["d0", "d1"]);
  });

  // WS27 task 13: the Regional differences part is read only when the project has regional versions, with
  // the cached page size, and its failure keeps its own line beside the other parts.
  it("reads variety_preview only for a project with regional versions; its failure stays apart", async () => {
    const fs = await import("node:fs");
    const dryDoc = JSON.parse(fs.readFileSync(path.join(__dirname, "..", "..", "..", "test", "fixtures", "screens", "variants-dry.ok.json"), "utf8"));
    const calls: string[][] = [];
    const data = await runTranslateFacts(context({
      run: { json: dry([["de", "missing", 1]]) }, variants: { json: dryDoc },
      variety_preview: { code: 2, stderr: "settings broken" }
    }, false, calls), () => null);
    assert.deepEqual(calls.find((c) => c[0] === "variety_preview"), ["variety_preview", FOLDER, "--json", "--limit", "20"]);
    assert.equal(data.varietyPreview, null);
    assert.equal(data.varietyPreviewError, "settings broken");
    assert.ok(data.regional!.varieties);
    assert.ok(data.languages);
    // English only: the command is not run at all.
    const plain: string[][] = [];
    await runTranslateFacts(context({
      run: { json: dry([["de", "missing", 1]]) },
      variants: { json: { schema: "variants-dry.v1", locales: ["en-GB"], writes: 0, would_create: [], changes: [], errors: [] } }
    }, false, plain), () => null);
    assert.ok(!plain.some((c) => c[0] === "variety_preview"));
  });
});

describe("translate with no model chosen (fresh setup)", () => {
  /** A run-dry.v1 document as the tool writes it when no model is chosen: model null, no_model named. */
  function unassigned(spec: [string, string, number][]) {
    const doc = dry(spec);
    return {
      ...doc, estimate: { locales: {} }, requests: doc.requests.map((r) => ({ ...r, model: null })),
      no_model: [...new Set(spec.map(([l]) => l))]
    };
  }

  it("the check keeps the counts and names the languages without a model", async () => {
    const data = await runTranslateFacts({
      project: { name: "proj", folder: FOLDER }, data: "D", exists: () => false,
      cli: async (args: string[]) => ({
        code: 0, stdout: "", stderr: "", reason: "exit",
        json: args[0] === "run" ? unassigned([["de", "missing", 2]]) : null
      }) as CliResult,
    } as unknown as CheckContext, () => null);
    assert.equal(data.planError, null);
    assert.deepEqual(data.noModel, ["de"]);
    assert.deepEqual([data.languages![0].missing, data.languages![0].model], [2, null]);
  });

  it("asks for a model (no_model in the checklist) instead of saying the texts could not be counted", async () => {
    const r = await rig({
      facts: () => ({ ...facts([]), languages: languagePlans(unassigned([["de", "missing", 3]])), noModel: ["de"] }),
      engines: { ...engines(), default: { model: null, state: "current", replaced_by: null, evidence: [] } } as unknown as EnginesStatus
    });
    const s = r.state();
    assert.equal(s.status, "ready");
    assert.equal(s.error, null);
    assert.equal(s.total, 3);
    assert.ok(s.engine.items.some((i) => i.id === "no_model"));
    assert.equal(s.engine.level, "problem");
  });

  it("also asks for a model while the engine is not installed", async () => {
    const r = await rig({
      facts: () => ({ ...facts([]), languages: languagePlans(unassigned([["de", "missing", 1]])), noModel: ["de"] }),
      engines: { ...engines({ installed: false, running: false }), default: { model: null, state: "current", replaced_by: null, evidence: [] } } as unknown as EnginesStatus
    });
    assert.deepEqual(r.state().engine.items.map((i) => i.id), ["not_installed", "no_model"]);
  });
});

describe("translate tab view model", () => {
  it("lists languages with counts, all ticked, regional English apart", async () => {
    const r = await rig();
    const s = r.state();
    assert.equal(s.status, "ready");
    // French has nothing waiting; English (UK) is made by rules, so it has no row.
    assert.deepEqual(s.languages.map((l) => [l.name, l.total, l.ticked]), [["French", 0, false], ["German", 4, true], ["Japanese", 2, true]]);
    assert.deepEqual(s.selected, { texts: 6, languages: 2 });
    assert.equal(s.engine.level, "ok");
    assert.deepEqual(s.engine.models[0], { tag: "qwen3:8b", name: "Qwen 3 8B", size_gb: 5.2, installed: true, build: null, date: null });
  });

  it("a language handed over narrows the count; the preview shows English where known", async () => {
    const r = await rig();
    // The ticks are gone (UI plan 4.4b): another tab's hand-over is the one way to run a single language.
    r.host.open("translate", { locale: "de" });
    await flush(30);
    assert.deepEqual(r.state().selected, { texts: 4, languages: 1 });
    assert.equal(r.state().preview.open, false);
    await r.op("preview");
    assert.equal(r.state().preview.rows.length, 4);
    assert.deepEqual(r.state().preview.rows[0], { language: "German", text: "hello", english: "Hello", key: "hello", picked: false });
    assert.equal(r.spawn.calls.length, 0, "a preview starts nothing");
  });

  it("an engine that is not ready lists what is missing and refuses the question", async () => {
    const r = await rig({ engines: engines({ running: false }, false) });
    assert.deepEqual(r.state().engine.items.map((i) => i.id), ["not_running", "model_missing"]);
    await r.op("translate");
    assert.equal(r.state().confirm, null);
  });

  // Owner bug report: a run blocked by a stopped Ollama is fixed on this tab, and the blocked state clears itself.
  it("Ollama not running: Start Ollama in the engine card starts it here, then Run Again asks the same run", async () => {
    const r = await rig();
    await r.op("translate");
    await r.confirm();
    const run = r.spawn.last;
    assert.ok(run.args.includes("run"));
    // The run finds Ollama stopped; the check after it says so too.
    r.current.engines = engines({ running: false });
    run.child.err('saropa-cause: {"v":1,"code":"ollama_not_running"}\n').close(1);
    await flush(30);
    const blocked = r.state();
    assert.equal(blocked.result?.cause?.line, "Ollama is not running.");
    assert.deepEqual(blocked.engine.items.map((i) => i.id), ["not_running"]);
    // The engine card's line has its fix in the card: a one-click Start Ollama, not a link to Setup > Engine.
    const start = blocked.engine.start!;
    assert.equal(start.label, "Start Ollama");
    assert.ok(start.token);
    await r.message({ type: "confirm", tab: "translate", confirmId: start.token });
    assert.deepEqual(r.spawn.last.args.slice(-5), ["engines", "ollama", "start", "--format", "jsonl"]);
    assert.equal(r.spawn.last.options.env![OWNER_GO_ENV], OWNER_GO_VALUE, "a person's click hands on the go-ahead");
    // Ollama answers: the checklist line and its button go, and the failed run's card offers Run Again.
    r.current.engines = engines();
    r.spawn.last.child.out('{"summary":"Ollama was started."}').close(0);
    await flush(30);
    const cleared = r.state();
    assert.deepEqual(cleared.engine.items, []);
    assert.equal(cleared.engine.start, undefined);
    assert.equal(cleared.result?.cause?.line, "Ollama is running now.");
    const again = cleared.result!.cause!.action!;
    assert.equal(again.label, "Run Again");
    // Nothing runs by itself, and Run Again only asks: the usual question, with no go-ahead carried over.
    const calls = r.spawn.calls.length;
    await r.message({ type: "confirm", tab: "translate", confirmId: again.token });
    assert.equal(r.spawn.calls.length, calls, "Run Again starts nothing");
    assert.ok(r.state().confirm, "the usual confirmation is open");
    assert.equal(r.state().result!.cause!.action, undefined, "one button: the question's own");
    // Cancel brings the offer back.
    await r.message({ type: "cancelConfirm", tab: "translate", confirmId: r.state().confirm!.id });
    assert.equal(r.state().result!.cause!.action!.label, "Run Again");
    await r.message({ type: "confirm", tab: "translate", confirmId: r.state().result!.cause!.action!.token });
    await r.confirm();
    assert.equal(r.spawn.calls.length, calls + 1);
    // Each run gets its own pause file, so that last value differs; everything before it is the same run.
    assert.deepEqual(r.spawn.last.args.slice(0, -1), run.args.slice(0, -1), "the same run");
    assert.equal(r.spawn.last.options.env![OWNER_GO_ENV], OWNER_GO_VALUE, "from the confirm click");
    r.spawn.last.child.close(0);
    await flush(30);
  });

  // Review fix: the cached result view held the spent token, so the card's Start Ollama worked once at most.
  it("the result card's Start Ollama gets a fresh token after a start that failed", async () => {
    const r = await rig();
    await r.op("translate");
    await r.confirm();
    r.current.engines = engines({ running: false });
    r.spawn.last.child.err('saropa-cause: {"v":1,"code":"ollama_not_running"}\n').close(1);
    await flush(30);
    const first = r.state().result!.cause!.action!.token!;
    await r.message({ type: "confirm", tab: "translate", confirmId: first });
    r.spawn.last.child.close(1);
    await flush(30);
    const second = r.state().result!.cause!.action!.token!;
    assert.notEqual(second, first);
    const calls = r.spawn.calls.length;
    await r.message({ type: "confirm", tab: "translate", confirmId: second });
    assert.equal(r.spawn.calls.length, calls + 1);
    r.spawn.last.child.close(1);
    await flush(30);
  });

  // Owner ruling: no screen has a run lane of its own, so a click is never refused because another run goes.
  it("Start Ollama while the screen has a read under way starts, with no busy line", async () => {
    const r = await rig({ engines: engines({ running: false }) });
    const other = r.runs.start({ tab: "review", label: "Other", script: "translate", args: ["export"], log: "onFailure" });
    const read = r.spawn.last.child;
    await r.message({ type: "confirm", tab: "translate", confirmId: r.state().engine.start!.token });
    assert.equal(r.spawn.calls.length, 2);
    assert.equal(r.state().engine.start?.note, undefined);
    r.spawn.last.child.close(1);
    read.close(0);
    await other;
    await flush(30);
  });

  // Review fix: two screens could each send the start command at once.
  it("a second start from another screen is refused with a line on its own run bar", async () => {
    const r = await rig({ engines: engines({ running: false }) });
    const args = ["engines", "ollama", "start", "--format", "jsonl"];
    const first = r.runs.start({ tab: "problems", label: "Starting Ollama", script: "translate", args, log: "onFailure" });
    const child = r.spawn.last.child;
    await r.message({ type: "confirm", tab: "translate", confirmId: r.state().engine.start!.token });
    assert.equal(r.spawn.calls.length, 1);
    assert.match(r.runs.state("run")!.summary!, /already being started/);
    assert.equal(r.runs.state("run")!.anchor, "engine");
    child.close(0);
    await first;
    await flush(30);
  });

  // UX redesign W6: one model run at a time in the window; a second is refused with Show It, never queued.
  it("Translate while another screen's model run goes is refused in the result card with Show It, and runs nothing", async () => {
    const r = await rig();
    const other = r.runs.start({
      tab: "problems", label: "Translating again", script: "translate", args: ["run", "proj", "--locale", "fr"],
      ownerGo: true, click: true, writesProject: true, writesLocales: "args", log: "always"
    });
    const child = r.spawn.last.child;
    const before = r.befores.length;
    await r.op("translate");
    await r.confirm();
    assert.equal(r.spawn.calls.length, 1, "no second model run started");
    assert.equal(r.befores.length, before, "the steps before a run are skipped for a run that cannot start");
    const result = r.state().result!;
    assert.equal(result.line, "", "the cause says it once");
    assert.equal(result.level, "attention");
    assert.equal(result.cause!.line, "A translation is running.");
    assert.deepEqual(result.cause!.action, { label: "Show It", tab: "activity" });
    // The run bar of this screen says nothing: the card is the one place (ownFix).
    assert.equal(r.runs.state("run"), null);
    child.close(0);
    await other;
    await flush(30);
  });

  // The card keeps what the run wrote; if Ollama stops again, it offers Start Ollama again instead of Run Again.
  it("a run that wrote texts before Ollama stopped keeps its counts; Run Again gives way if Ollama stops again", async () => {
    let list: [string, string, number][] = [["de", "missing", 3], ["ja", "failed", 2]];
    const r = await rig({ facts: () => facts(list) });
    await r.op("translate");
    await r.confirm();
    // The run wrote the German texts, then found Ollama stopped.
    list = [["ja", "failed", 2]];
    r.current.engines = engines({ running: false });
    r.spawn.last.child.err('saropa-cause: {"v":1,"code":"ollama_not_running"}\n').close(1);
    await flush(30);
    assert.ok(r.state().result!.written > 0);
    r.current.engines = engines();
    r.scheduler.request("engines", "test");
    await flush(30);
    assert.ok(r.state().result!.written > 0);
    assert.equal(r.state().result!.cause!.action!.label, "Run Again");
    r.current.engines = engines({ running: false });
    r.scheduler.request("engines", "test");
    await flush(30);
    assert.equal(r.state().result!.cause!.line, "Ollama is not running.");
  });

  it("gives each failed part of the tab its own Start Ollama slot", async () => {
    const cause = { code: "ollama_not_running", facts: {} };
    const r = await rig({
      facts: () => facts([["de", "missing", 1]], {
        planError: "x", planCause: cause, regionalError: "x",
        regionalCause: cause, manifestError: "x", manifestCause: cause
      })
    });
    const state = r.state();
    const parts = [state.error, state.regionalError, state.manifestError].map((p) => p!.cause!.action!);
    assert.deepEqual(parts.map((a) => a.slot), ["cause:count", "cause:regional", "cause:manifest"]);
    assert.equal(new Set(parts.map((a) => a.token)).size, 3);
  });

  it("names a better model when the default is old", async () => {
    const r = await rig({ engines: engines({}, true, "old") });
    assert.equal(r.state().engine.level, "ok");
    assert.equal(r.state().engine.better?.tag, "qwen3.5:9b");
  });

  it("with translation off no question is asked", async () => {
    const r = await rig({ translation: false });
    await r.op("translate");
    assert.equal(r.state().confirm, null);
    assert.equal(r.spawn.calls.length, 0);
  });
});

describe("translate tab runs", () => {
  // Owner ruling: the first click is the go-ahead. The fallback question is direct, so the host redeems it at once and
  // the run starts with the owner go-ahead on that one child; no bar is drawn.
  it("the click on the button starts the run at once: no bar, the go-ahead reaches that one child", async () => {
    const r = await rig();
    await r.op("translate");
    assert.equal(r.state().confirm, null, "a direct question is redeemed, never drawn");
    assert.ok(r.spawn.calls.length > 0, "the first click started the run");
    const call = r.spawn.last;
    assert.deepEqual(runCommand(call.args), ["run", "proj", "--locale", "de", "--locale", "ja"]);
    assert.equal((call.options.env as Record<string, string>)[OWNER_GO_ENV], OWNER_GO_VALUE);
    assert.deepEqual(r.state().running, ["de", "ja"]);
    // The tool names a language by its code in progress lines; the run bar gets the name.
    call.child.stderr.emit("data", `saropa-progress: ${JSON.stringify({ v: 1, label: "Translating", done: 1, total: 6, item: "de" })}\n`);
    assert.match(JSON.stringify(r.posted), /"step":"Translating: German"/);
    // After the run two German texts are still waiting: they are held back.
    r.current.facts = () => facts([["de", "missing", 2]]);
    call.child.close(0);
    await flush(60);
    const s = r.state();
    assert.equal(s.running, null);
    assert.deepEqual([s.result!.phase, s.result!.written, s.result!.left, s.result!.level], ["finished", 4, 2, "attention"]);
  });

  // The user's own opt-in ("Ask before every file change") keeps the question: the click only asks, the bar's click starts.
  it("with Ask before every file change on, the click only asks; the bar's click hands the go-ahead to that one child", async () => {
    const r = await rig({ options: { "run.confirmWrites": true } });
    await r.op("translate");
    assert.equal(r.spawn.calls.length, 0);
    assert.equal(r.state().confirm!.action, "Translate 6 Texts");
    // The model is named once, in the engine card, so the question does not repeat it.
    assert.doesNotMatch(r.state().confirm!.text, /qwen3:8b/);
    await r.confirm();
    assert.equal((r.spawn.last.options.env as Record<string, string>)[OWNER_GO_ENV], OWNER_GO_VALUE);
  });

  // UX redesign W7: the home's run panel counts each language against what waited at the start, and an ended run
  // offers Undo This Run of every backup run the tool named (one per part), newest first.
  it("the run panel counts per language and offers Undo This Run of every part, newest first", async () => {
    const r = await rig();
    await r.op("translate");
    await r.confirm();
    const call = r.spawn.last;
    // The texts that waited per language when the run started (German 4, Japanese 2).
    assert.deepEqual(r.state().panel.totals, { de: 4, ja: 2 });
    assert.equal(r.state().panel.names.de, "German");
    const line = (done: number, item: string, key: string, run: string) =>
      `saropa-progress: ${JSON.stringify({ v: 1, step: "translate", label: "Translating", done, total: 6, item, key, run })}\n`;
    call.child.stderr.emit("data", line(1, "de", "hello", "b1"));
    call.child.stderr.emit("data", line(2, "ja", "bye", "b2"));
    const run = r.runs.state("run")!;
    assert.deepEqual(Object.fromEntries(Object.entries(run.perLocale!).map(([k, v]) => [k, v.done])), { de: 1, ja: 1 });
    assert.deepEqual([run.locale, run.text, run.parts], ["ja", "bye", ["b1", "b2"]]);
    // Second review fix: the "Now:" language is kept from the line that finished the text, so a later line that only
    // moves the step to the next language (done unchanged) does not pair "bye" with German.
    const named = r.runs.state("run")!.textLanguage;
    assert.ok(named && named !== "German", `the finished text's language: ${named}`);
    call.child.stderr.emit("data", line(2, "de", "next", "b2"));
    const after = r.runs.state("run")!;
    assert.deepEqual([after.text, after.textLanguage], ["bye", named]);
    assert.match(after.step || "", /German|de$/, "the step moved on");
    // No Undo while the run goes: it may still write.
    assert.equal(r.state().panel.undo, null);
    r.current.facts = () => facts([["de", "missing", 2]]);
    call.child.close(0);
    await flush(60);
    const panel = r.state().panel;
    assert.ok(panel.ended, "the ended line says when the run ended");
    assert.equal(panel.undo!.label, "Undo This Run");
    const before = r.spawn.calls.length;
    await r.message({ type: "confirm", tab: "translate", confirmId: panel.undo!.token! });
    assert.deepEqual(r.spawn.calls[before].args.slice(-6), ["restore", "proj", "--run", "b2", "--apply", "--json"]);
    r.spawn.calls[before].child.close(0);
    await flush(30);
    assert.deepEqual(r.spawn.calls[before + 1].args.slice(-6), ["restore", "proj", "--run", "b1", "--apply", "--json"]);
    r.spawn.calls[before + 1].child.close(0);
    await flush(60);
    assert.equal(r.state().panel.undo!.tone, "ok");
    assert.equal(r.state().result, null, "the run's result no longer holds once it is undone");
  });

  it("texts ticked in the preview reach the run as --key; the model is the one setting (no --limit, no --model)", async () => {
    // The question's own words are asserted, so the user's opt-in keeps the bar open.
    const r = await rig({ options: { "run.confirmWrites": true } });
    await r.op("preview");
    await r.op("pickText", { key: "hello", on: true });
    // A text the preview does not show cannot be ticked.
    await r.op("pickText", { key: "not-listed", on: true });
    assert.equal(r.state().run.picked, 1);
    assert.equal(r.state().preview.rows[0].picked, true);
    // The ops of the removed per-run choices change nothing (UI plan 4.8).
    await r.op("runLimit", { value: "2" });
    await r.op("runModel", { tag: "qwen3:8b" });
    await r.op("translate");
    assert.equal(r.state().confirm!.action, "Translate 1 Text");
    assert.match(r.state().confirm!.text, /^Translate 1 chosen text in 2 languages\? The files in this project are changed\. A backup is kept\.$/);
    assert.equal(r.spawn.calls.length, 0, "asking starts nothing");
    await r.confirm();
    assert.deepEqual(runCommand(r.spawn.last.args), ["run", "proj", "--locale", "de", "--locale", "ja", "--key=hello"]);
    // The owner go-ahead still goes to this one child only.
    assert.equal((r.spawn.last.options.env as Record<string, string>)[OWNER_GO_ENV], OWNER_GO_VALUE);
    // Ticked texts that went are done: the next run is not narrowed by surprise.
    r.spawn.last.child.close(0);
    await flush(60);
    assert.equal(r.state().run.picked, 0);
  });

  it("the model line names the default model and each language's own exception, read-only", async () => {
    const r = await rig();
    assert.deepEqual(r.state().modelLine, { main: "Qwen 3 8B", others: [] });
  });

  // The owner's report: the cause was only in the log, in bytes, and the failure showed no fix.
  it("a refused model load reaches the result card in GB and MB, said once, and keeps the ticked texts", async () => {
    const r = await rig();
    await r.op("preview");
    await r.op("pickText", { key: "hello", on: true });
    await r.op("translate");
    await r.confirm();
    const call = r.spawn.last;
    call.child.stderr.emit("data", `saropa-refusal: ${JSON.stringify({
      v: 1, code: "vram", model: "qwen3:8b",
      need_bytes: 7087696462, free_bytes: 7029653504, card: "NVIDIA GeForce RTX 3070"
    })}\nModel not loaded: x\n`);
    call.child.close(1);
    await flush(60);
    const result = r.state().result!;
    assert.deepEqual(result.causes, [{ code: "vram", model: "qwen3:8b", need: "6.60", free: "6.55", short: 56, smaller: false }]);
    assert.equal(result.phase, "failed");
    // The card is the one place the ending is said: the run bar steps aside once the run ends.
    assert.match(JSON.stringify(r.posted), /"inTab":true/);
    // Nothing ran, so the retry after the fix is the same ticked texts.
    assert.equal(r.state().run.picked, 1);
  });

  it("short graphics memory warns in the engine card before the click and never blocks the question", async () => {
    const short = { ...engines(), memory: [{ tag: "qwen3:8b", code: "vram" as const, need_bytes: 7087696462, free_bytes: 7029653504 }] };
    // The question's own action is asserted, so the user's opt-in keeps the bar open.
    const r = await rig({ engines: short, options: { "run.confirmWrites": true } });
    assert.equal(r.state().engine.level, "attention");
    assert.deepEqual(r.state().engine.memory, [{ code: "vram", model: "qwen3:8b", need: "6.60", free: "6.55", short: 56, smaller: false }]);
    // The check at model load is the gate: the question still opens, and nothing has run.
    await r.op("translate");
    assert.equal(r.state().confirm!.action, "Translate 6 Texts");
    assert.equal(r.spawn.calls.length, 0);
    // While the run goes its own model holds the memory, so nothing warns.
    await r.confirm();
    assert.equal(r.state().engine.memory, undefined);
    // The refused run says the cause in its result card, so the engine card does not say it again.
    r.spawn.last.child.stderr.emit("data", `saropa-refusal: ${JSON.stringify({
      v: 1, code: "vram", model: "qwen3:8b",
      need_bytes: 7087696462, free_bytes: 7029653504
    })}\n`);
    r.spawn.last.child.close(1);
    await flush(60);
    assert.equal(r.state().result!.causes!.length, 1);
    assert.equal(r.state().engine.memory, undefined);
  });

  it("a newer engine check updates the refused run's apps, and says when the model fits now", async () => {
    const r = await rig();
    await r.op("translate");
    await r.confirm();
    r.spawn.last.child.stderr.emit("data", `saropa-refusal: ${JSON.stringify({
      v: 1, code: "vram", model: "qwen3:8b",
      need_bytes: 7087696462, free_bytes: 7029653504, apps: [{ name: "Firefox", bytes: 609222656 }], apps_enough: true
    })}\n`);
    r.spawn.last.child.close(1);
    await flush(60);
    assert.deepEqual(r.state().result!.causes![0].apps, [{ name: "Firefox", mb: 581 }]);
    const recheck = async (memory: EnginesStatus["memory"]) => {
      r.current.engines = { ...engines(), memory };
      r.scheduler.request("engines", "test");
      await flush(60);
      await r.op("preview");
    };
    await recheck([{
      tag: "qwen3:8b", code: "vram", need_bytes: 7087696462, free_bytes: 6929653504,
      apps: [{ name: "WhatsApp", bytes: 209715200 }], apps_enough: true
    }]);
    assert.deepEqual(r.state().result!.causes![0].apps, [{ name: "WhatsApp", mb: 200 }]);
    await recheck([]);
    assert.equal(r.state().result!.causes![0].fits, true);
  });

  it("the confirm bar names the language files the run creates, counting only ticked languages", async () => {
    // A manifest with no German or Japanese file yet: the dry run lists both files.
    const create = [{ path: "package.nls.de.json", locale: "de" }, { path: "package.nls.ja.json", locale: "ja" }];
    // The question's own words are asserted, so the user's opt-in keeps the bar open.
    const r = await rig({ facts: () => facts([["de", "missing", 3], ["ja", "missing", 2]], { create }), options: { "run.confirmWrites": true } });
    await r.op("translate");
    assert.match(r.state().confirm!.text, /2 missing language files are created/);
    // German alone (handed over by another tab): Japanese's file is not part of this run.
    r.host.open("translate", { locale: "de" });
    await flush(30);
    await r.op("translate");
    assert.match(r.state().confirm!.text, /1 missing language file is created/);
    assert.equal(r.spawn.calls.length, 0, "asking starts nothing");
  });

  it("a replayed or invented confirm starts nothing", async () => {
    const r = await rig();
    await r.message({ type: "confirm", tab: "translate", confirmId: "made-up" });
    assert.equal(r.spawn.calls.length, 0);
  });

  // Owner ruling (contacts report: "stop limiting"): the click on an open bar runs what that bar named; languages handed
  // over meanwhile no longer turn the click into a second question.
  it("languages changed while the bar is open: the click runs what the bar named", async () => {
    const r = await rig();
    await r.op("translate");
    r.host.open("translate", { locale: "de" });
    await flush(30);
    await r.confirm();
    assert.deepEqual(runCommand(r.spawn.last.args), ["run", "proj", "--locale", "de", "--locale", "ja"]);
    r.spawn.last.child.close(0);
    await flush(30);
  });

  it("Stop reports what was written and what was not", async () => {
    const r = await rig();
    await r.op("translate");
    await r.confirm();
    r.current.facts = () => facts([["de", "missing", 1]]);
    r.host.stopRun("run");
    await flush(80);
    const result = r.state().result!;
    assert.deepEqual([result.phase, result.written, result.left], ["stopped", 5, 1]);
  });

  // Fix: Pause and Resume were only on the run bar while Stop is also a command; the commands now reach
  // the same run. Review fix: each Pause answer has its own word (nothing to pause, asked, already pausing).
  it("the Pause and Resume commands reach the translation run, as Stop does", async () => {
    const r = await rig();
    assert.equal(r.host.pauseRun("run"), "none");
    await r.op("translate");
    await r.confirm();
    const args = r.spawn.last.args;
    const file = args[args.indexOf("--pause-file") + 1];
    assert.equal(await r.host.resumeRun("run"), "none");
    assert.equal(r.host.pauseRun("run"), "asked");
    const fs = await import("node:fs");
    assert.ok(fs.existsSync(file));
    assert.equal(r.host.pauseRun("run"), "already", "a second Pause is not 'nothing to pause'");
    r.host.stopRun("run");
    await flush(80);
    fs.rmSync(file, { force: true });
  });

  // Owner feature: Pause After This Language from the command and from the run bar's message.
  it("Pause After This Language reaches the run from the command and the run bar, only with another language to go", async () => {
    const r = await rig();
    assert.equal(r.host.pauseRun("run", "language"), "none");
    await r.op("translate");
    await r.confirm();
    const args = r.spawn.last.args;
    const file = args[args.indexOf("--pause-file") + 1];
    const fs = await import("node:fs");
    const line = (languages: number) => `saropa-progress: {"v":1,"step":"translate","label":"Translating","done":1,"total":4,"item":"de","languages":${languages}}\n`;
    try {
      // The last language under way: no language end to wait for, and the answer says to use Pause.
      r.spawn.last.child.err(line(1));
      assert.equal(r.host.pauseRun("run", "language"), "last");
      assert.ok(!fs.existsSync(file));
      r.spawn.last.child.err(line(2));
      // The run bar's button: the screen's message carries `at`, and the run service gets it.
      await r.message({ type: "pause", runId: r.runs.state("run")!.id, at: "language" });
      assert.equal(fs.readFileSync(file, "utf8"), "after-language\n");
      assert.equal(r.runs.state("run")?.pauseAfterLanguage, true);
      assert.equal(r.host.pauseRun("run", "language"), "already");
      // Keep Going, from the command and from the run bar's message: the request is taken back each time.
      assert.equal(r.host.keepGoingRun("run"), "kept");
      assert.ok(!fs.existsSync(file));
      assert.equal(r.host.keepGoingRun("run"), "none", "nothing left to take back");
      await r.message({ type: "pause", runId: r.runs.state("run")!.id, at: "language" });
      await r.message({ type: "keepGoing", runId: r.runs.state("run")!.id });
      assert.ok(!fs.existsSync(file));
      assert.equal(r.runs.state("run")?.pauseAfterLanguage, undefined);
      await r.message({ type: "pause", runId: r.runs.state("run")!.id, at: "language" });
      // Pause still stops sooner from the command.
      assert.equal(r.host.pauseRun("run"), "asked");
      assert.equal(fs.readFileSync(file, "utf8"), "pause\n");
      // Review fix: Keep Going after a plain Pause says the run pauses now, not "after this language".
      assert.equal(r.host.keepGoingRun("run"), "pausing");
    } finally {
      r.host.stopRun("run");
      await flush(80);
      fs.rmSync(file, { force: true });
    }
  });

  // Review fix: a pause request that could not be written read "Nothing to pause"; it now has its own answer.
  it("Pause says when the pause request could not be written", async () => {
    const r = await rig();
    await r.op("translate");
    await r.confirm();
    const args = r.spawn.last.args;
    const file = args[args.indexOf("--pause-file") + 1];
    const fs = await import("node:fs");
    // A folder in the file's place makes the write fail, as a full or locked temp folder would.
    fs.mkdirSync(file, { recursive: true });
    try {
      assert.equal(r.host.pauseRun("run"), "failed");
      assert.equal(r.runs.state("run")?.phase, "running", "the run goes on");
    } finally {
      fs.rmSync(file, { recursive: true, force: true });
    }
    r.host.stopRun("run");
    await flush(80);
  });

  // Review fix: Resume used to start every paused run at once and drop the outcome. It now resumes one: the
  // only one, or the one picked when several wait (a dismissed pick resumes none), and opens its screen.
  it("Resume resumes one paused run, picked when several wait, and opens its screen", async () => {
    const r = await rig();
    const fs = await import("node:fs");
    const PAUSED = 'saropa-cause: {"v":1,"code":"run_paused","written":1,"left":2}\n';
    /** Start a translation run on a tab, pause it, and let the tool end it as paused. */
    const pausedRun = async (tab: "translate" | "problems", locale: string) => {
      const ended = r.runs.start({ tab, label: `Translating ${locale}`, script: "translate", args: ["run", "proj", "--locale", locale], log: "always" });
      const call = r.spawn.last;
      r.runs.pause(r.runs.state(tab === "translate" ? "run" : "audit")!.id);
      fs.rmSync(call.args[call.args.indexOf("--pause-file") + 1], { force: true });
      call.child.err(PAUSED).close(1);
      await ended;
    };
    await pausedRun("translate", "de");
    await pausedRun("problems", "fr");
    assert.equal(r.host.pausedRuns().length, 2);
    const offered: string[][] = [];
    // A dismissed pick resumes nothing.
    assert.equal(await r.host.resumeRun(undefined, async (runs) => { offered.push(runs.map((x) => x.label)); return undefined; }), "cancelled");
    assert.deepEqual(offered.map((labels) => [...labels].sort()), [["Translating de", "Translating fr"]], "both are offered");
    assert.equal(r.host.pausedRuns().length, 2);
    const spawned = r.spawn.calls.length;
    assert.equal(await r.host.resumeRun(undefined, async (runs) => runs.find((x) => x.tab === "problems")), "resumed");
    assert.equal(r.spawn.calls.length, spawned + 1, "exactly one run started");
    assert.ok(r.spawn.last.args.includes("fr"));
    assert.deepEqual(r.host.pausedRuns().map((x) => x.label), ["Translating de"], "the other stays paused");
    assert.ok(r.created.includes("audit"), "the resumed run's screen opened");
    // Problems' run is shown on its own tab, so the sidebar's run view is not focused for it.
    assert.ok(!r.commands.includes(SHOW_RUN_COMMAND));
    // One waiting: no pick is asked for.
    r.spawn.last.child.close(0);
    await flush(80);
    let asked = false;
    assert.equal(await r.host.resumeRun(undefined, async (runs) => { asked = true; return runs[0]; }), "resumed");
    assert.equal(asked, false);
    // Review fix: the Translate screen's run is drawn by the sidebar, not the page, so Resume focuses the sidebar's
    // run view and the resumed run is in sight.
    assert.deepEqual(r.commands.filter((c) => c === SHOW_RUN_COMMAND), [SHOW_RUN_COMMAND]);
    r.host.stopRun();
    await flush(80);
  });

  // Review fix (Problems): a read refused as busy waits for the screen to be idle; the host answers that wait.
  it("a tab's wait for an idle screen is answered on the next turn when idle, else once the blocking run ends", async () => {
    const r = await rig();
    // The host's context of a tab (private): only its whenIdle is used here.
    const ctxOf = (tab: string) => (r.host as unknown as { ctx(tab: string, clicked: boolean, data: unknown): { whenIdle(cb: () => void): void } })
      .ctx(tab, false, null);
    let calls = 0;
    ctxOf("translate").whenIdle(() => { calls += 1; });
    // Deferred (adversarial review): never answered inside the run service's own change call.
    assert.equal(calls, 0);
    await flush(10);
    assert.equal(calls, 1, "nothing running: on the next turn");
    await r.op("translate");
    await r.confirm();
    ctxOf("translate").whenIdle(() => { calls += 1; });
    await flush(10);
    assert.equal(calls, 1, "a run is under way: it waits");
    r.spawn.last.child.close(0);
    await flush(80);
    assert.equal(calls, 2, "answered once the run ended");
    r.spawn.last.child.close(0);
    await flush(20);
    assert.equal(calls, 2, "and only once");
    // An approval change on another screen also refuses as busy: the wait lasts until it ends too.
    const approval = r.runs.start({ tab: "problems", label: "Allow", script: "translate", args: ["projects", "approve", "proj"], log: "always" });
    const approvalChild = r.spawn.last.child;
    ctxOf("translate").whenIdle(() => { calls += 1; });
    await flush(10);
    assert.equal(calls, 2, "this screen is idle, but the approval change goes on elsewhere");
    approvalChild.close(0);
    await approval;
    await flush(20);
    assert.equal(calls, 3);
    // Review: a wait made for the old project, or before the panel closed, never fires.
    await r.op("translate");
    await r.confirm();
    ctxOf("translate").whenIdle(() => { calls += 1; });
    r.host.projectChanged();
    r.spawn.last.child.close(0);
    await flush(80);
    assert.equal(calls, 3, "another folder was opened: the old project's wait is dropped");
    await r.op("translate");
    await r.confirm();
    ctxOf("translate").whenIdle(() => { calls += 1; });
    r.host.dispose();
    r.spawn.last.child.close(0);
    await flush(80);
    assert.equal(calls, 3, "the panel closed: its wait is dropped");
  });

  // Review fix: a run resumed (or dropped) while the pick list was open was still resumed a second time.
  it("Resume answers none when the picked run stopped waiting while the list was open", async () => {
    const r = await rig();
    const fs = await import("node:fs");
    const PAUSED = 'saropa-cause: {"v":1,"code":"run_paused","written":1,"left":2}\n';
    // Two paused runs, so the pick list is asked for.
    for (const [tab, locale] of [["translate", "de"], ["problems", "fr"]] as const) {
      const ended = r.runs.start({ tab, label: `Translating ${locale}`, script: "translate", args: ["run", "proj", "--locale", locale], log: "always" });
      const call = r.spawn.last;
      r.runs.pause(r.runs.state(tab === "translate" ? "run" : "audit")!.id);
      fs.rmSync(call.args[call.args.indexOf("--pause-file") + 1], { force: true });
      call.child.err(PAUSED).close(1);
      await ended;
    }
    const spawned = r.spawn.calls.length;
    // While the list is open, the picked run is resumed from its own bar.
    const answer = await r.host.resumeRun(undefined, async (runs) => {
      const pick = runs.find((x) => x.tab === "problems")!;
      void r.runs.resume(pick.id);
      return pick;
    });
    assert.equal(answer, "none");
    assert.equal(r.spawn.calls.length, spawned + 1, "only the bar's resume started a run");
    r.host.stopRun();
    await flush(80);
  });

  it("regional English and the text list run without the go-ahead", async () => {
    const r = await rig();
    for (const [op, args] of [["regional", ["variants", "proj", "--json"]], ["manifest", ["manifest", "proj", "--json"]]] as const) {
      // Neither has a confirm bar any more (plan 6b): each one click runs it.
      await (op === "manifest" ? r.update() : r.regional());
      assert.ok(!r.state().confirm, "the write asks nothing first");
      const call = r.spawn.last;
      assert.deepEqual(call.args.slice(1), args);
      assert.equal((call.options.env as Record<string, string>)[OWNER_GO_ENV], undefined);
      call.child.close(0);
      await flush(60);
      assert.deepEqual([r.state().result!.kind, r.state().result!.phase], [op, "finished"]);
    }
  });
});



describe("regional English: the ticked languages only (variants --locale)", () => {
  const two = () => facts([["de", "missing", 1]], { regional: { locales: ["en-GB", "en-AU"], writes: 2, create: [], changes: [], errors: 0 } });

  it("everything ticked runs the plain command; unticking one passes --locale for the others", async () => {
    const r = await rig({ facts: two });
    assert.deepEqual(r.state().regional!.off, []);
    await r.op("regionalTick", { locale: "en-AU", on: false });
    assert.deepEqual(r.state().regional!.off, ["en-AU"]);
    await r.regional();
    assert.ok(!r.state().confirm, "rules only, with a backup and Undo: no question first");
    assert.deepEqual(r.spawn.last.args.slice(1), ["variants", "proj", "--locale", "en-GB", "--json"]);
    assert.equal((r.spawn.last.options.env as Record<string, string>)[OWNER_GO_ENV], undefined);
    // Fix: the list shows no step before a run, and the tool is still asked before the write.
    assert.deepEqual(r.befores, [["after_run", FOLDER, "run-auto", "--when", "before", "--json"]]);
  });

  // Work item 18b fix: a regional write skipped the project's steps set to run before a translation run.
  it("a step set to run before a run goes first for a regional write too; the write starts after it", async () => {
    const r = await rig({ facts: two });
    r.current.afterRun = () => noSteps([{
      name: "Fetch", command: "python fetch.py", irreversible: false, note: null, exit_codes: {},
      enabled: true, changed: false, auto: true, last: null, when: "before"
    }]);
    r.scheduler.request("after_run", "test");
    await flush(30);
    await r.regional();
    assert.deepEqual(r.spawn.last.args.slice(1), ["after_run", FOLDER, "run-auto", "--when", "before", "--json"]);
    r.spawn.last.child.out(JSON.stringify({
      schema: "after-run-result.v1", project: "proj", refused: [], skipped: [],
      runs: [{ name: "Fetch", status: "done", exit_code: 0, result: "Done", started: "s", finished: "f", seconds: 1, log: "f.log" }]
    }));
    r.spawn.last.child.close(0);
    await flush(30);
    assert.deepEqual(r.spawn.last.args.slice(1), ["variants", "proj", "--json"]);
  });

  // Hardening (review): regional English writes translation files, but declared no languages, so the
  // Overview rows of those languages never said a run was on them. It now declares the ticked ones; with
  // every one ticked (no --locale on the command line) it still names each, never "every language".
  it("the run says which regional languages it writes while it goes", async () => {
    const r = await rig({ facts: two });
    await r.regional();
    assert.deepEqual(r.runs.writing(), { all: false, locales: ["en-AU", "en-GB"] });
    r.spawn.last.child.close(0);
    await flush(60);
    assert.deepEqual(r.runs.writing(), { all: false, locales: [] });
    const one = await rig({ facts: two });
    await one.op("regionalTick", { locale: "en-AU", on: false });
    await one.regional();
    assert.deepEqual(one.runs.writing(), { all: false, locales: ["en-GB"] });
  });

  it("re-ticking restores the plain command, and none ticked asks nothing and runs nothing", async () => {
    const r = await rig({ facts: two });
    await r.op("regionalTick", { locale: "en-AU", on: false });
    await r.op("regionalTick", { locale: "en-AU", on: true });
    await r.regional();
    assert.deepEqual(r.spawn.last.args.slice(1), ["variants", "proj", "--json"]);
    const none = await rig({ facts: two });
    await none.op("regionalTick", { locale: "en-AU", on: false });
    await none.op("regionalTick", { locale: "en-GB", on: false });
    // None ticked: no token at all, and the plain op writes nothing.
    assert.equal(none.state().regionalWrite, null);
    await none.op("regional");
    assert.ok(!none.state().confirm);
    assert.equal(none.spawn.calls.length, 0);
  });

  it("a token issued before a tick changed writes nothing; a plain op writes nothing and says to click again", async () => {
    const r = await rig({ facts: two });
    const old = r.state().regionalWrite!.token;
    await r.op("regionalTick", { locale: "en-AU", on: false });
    await r.message({ type: "confirm", tab: "translate", confirmId: old });
    assert.equal(r.spawn.calls.length, 0, "the old token was for both languages");
    await r.op("regional");
    assert.equal(r.spawn.calls.length, 0, "an op is not a click");
    assert.match(r.state().result!.line, /out of date, so nothing changed/);
  });
});

describe("Create Regional: Undo instead of a confirm (plan 6b and 9.8)", () => {
  it("the run offers Undo in the regional card; Undo restores that run and its created files", async () => {
    const r = await rig();
    assert.equal(r.state().regionalUndo, null);
    await r.regional();
    r.spawn.last.child.out(JSON.stringify({
      schema: "variants-run.v1", project: "proj", ok: true, written: 2, created: ["l10n/x.en-GB.json"],
      refused: 0, backup_run: "variants-20261204T000000Z-abcd1234", summary: "Wrote 2 values."
    }));
    r.spawn.last.child.close(0);
    await flush(60);
    const line = r.state().regionalUndo!;
    assert.match(line.text, /kept as a backup/);
    await r.message({ type: "confirm", tab: "translate", confirmId: line.token! });
    const call = r.spawn.last;
    assert.deepEqual(call.args.slice(1), ["restore", "proj", "--run", "variants-20261204T000000Z-abcd1234", "--apply", "--json"]);
    // Fix: the Undo declared no language, so the automatic commit and the steps after translation never followed it.
    assert.deepEqual(r.runs.state("run")?.wrote, ["en-GB"]);
    call.child.out(JSON.stringify({
      schema: "restore.v1", restored: 2, skipped: 0, refused: [], verify: [], summary: "x",
      removed_files: ["l10n/x.en-GB.json"], kept_files: []
    }));
    call.child.close(0);
    await flush(60);
    assert.deepEqual([r.state().regionalUndo!.tone, r.state().regionalUndo!.token], ["ok", null]);
    assert.match(r.state().regionalUndo!.text, /files this run created are removed/);
    // The result card no longer claims the regional texts were written.
    assert.equal(r.state().result, null);
  });

  it("a run that changed nothing offers no Undo", async () => {
    const r = await rig();
    await r.regional();
    r.spawn.last.child.out(JSON.stringify({
      schema: "variants-run.v1", project: "proj", ok: true, written: 0, created: [], refused: 0,
      backup_run: null, summary: "Wrote 0 values."
    }));
    r.spawn.last.child.close(0);
    await flush(60);
    assert.equal(r.state().regionalUndo, null);
  });
});

describe("Flutter text list: folder and file chosen by hand (manifest --arb-dir, --template)", () => {
  it("nothing is chosen at first, and the card offers the picker", async () => {
    const r = await rig();
    // The host always hands tabs a picker (it answers "nothing chosen" when VS Code has none).
    assert.deepEqual(r.state().manifestPlace, { folder: null, template: null, canPick: true, found: { folder: null, template: null } });
  });

  it("a chosen folder and file are passed as --arb-dir and --template, and Reset takes them back", async () => {
    const picked = [path.resolve("proj", "lib", "l10n"), path.resolve("proj", "lib", "l10n", "app_en.arb")];
    const asked: (boolean | undefined)[] = [];
    const r = await rig({ pickFile: (request) => { asked.push(request.folders); return Promise.resolve(picked[asked.length - 1]); } });
    await r.op("manifestFolder");
    await r.op("manifestTemplate");
    // The first pick is a folder picker, the second a file picker.
    assert.deepEqual(asked, [true, undefined]);
    assert.deepEqual(r.state().manifestPlace, { folder: picked[0], template: picked[1], canPick: true, found: { folder: null, template: null } });
    await r.update();
    assert.deepEqual(r.spawn.last.args.slice(1), ["manifest", "proj", "--arb-dir", picked[0], "--template", picked[1], "--json"]);
    r.spawn.last.child.close(0);
    await flush(60);
    await r.op("manifestReset");
    assert.deepEqual(r.state().manifestPlace, { folder: null, template: null, canPick: true, found: { folder: null, template: null } });
  });

  it("a cancelled picker changes nothing; a chosen place can be written even when the check says up to date", async () => {
    const current = () => facts([["de", "missing", 1]], { manifest: { stale: false, differences: [] } });
    const r = await rig({ facts: current, pickFile: () => Promise.resolve(null) });
    await r.op("manifestFolder");
    assert.equal(r.state().manifestPlace.folder, null);
    assert.equal(r.state().manifestUpdate, null, "an up to date list with no choice offers no update");
    await r.op("manifest");
    assert.equal(r.spawn.calls.length, 0);
    const chosen = await rig({ facts: current, pickFile: () => Promise.resolve(path.resolve("proj", "arb")) });
    const before = chosen.state().manifestUpdate;
    await chosen.op("manifestFolder");
    // The token names the folder it writes with: the one drawn before the choice no longer writes.
    assert.equal(before, null);
    await chosen.update();
    assert.deepEqual(chosen.spawn.last.args.slice(1), ["manifest", "proj", "--arb-dir", path.resolve("proj", "arb"), "--json"]);
  });

  it("a token drawn for another folder writes nothing", async () => {
    const r = await rig({ pickFile: () => Promise.resolve(path.resolve("proj", "arb")) });
    const old = r.state().manifestUpdate!.token;
    await r.op("manifestFolder");
    assert.notEqual(r.state().manifestUpdate!.token, old, "a new choice gets a new token");
    await r.message({ type: "confirm", tab: "translate", confirmId: old });
    assert.equal(r.spawn.calls.length, 0);
  });
});

describe("Flutter text list: Undo instead of a confirm (plan 6b)", () => {
  /** Run the update and let the tool answer with its backup run. */
  async function updated(r: Awaited<ReturnType<typeof rig>>, run: string | null = "manifest-20261204T000000Z-abcd1234") {
    await r.update();
    r.spawn.last.child.out(JSON.stringify({ schema: "manifest-check.v1", stale: true, locales: 2, differences: ["de"], written: true, backup_run: run }));
    r.spawn.last.child.close(0);
    await flush(60);
  }

  it("the update offers Undo in the list card, and Undo restores exactly that run", async () => {
    const r = await rig();
    assert.equal(r.state().listUndo, null);
    await updated(r);
    const line = r.state().listUndo!;
    assert.equal(line.tone, "neutral");
    assert.match(line.text, /kept as a backup/);
    await r.message({ type: "confirm", tab: "translate", confirmId: line.token! });
    const call = r.spawn.last;
    assert.deepEqual(call.args.slice(1), ["restore", "proj", "--run", "manifest-20261204T000000Z-abcd1234", "--apply", "--json"]);
    assert.equal((call.options.env as Record<string, string>)[OWNER_GO_ENV], undefined, "Undo never carries the go-ahead");
    assert.equal(r.state().listUndo!.busy, true, "the button waits while Undo runs");
    call.child.out(JSON.stringify({ schema: "restore.v1", kind: "files", restored: 1, refused_reason: null, summary: "x" }));
    call.child.close(0);
    await flush(60);
    assert.deepEqual([r.state().listUndo!.tone, r.state().listUndo!.token], ["ok", null]);
    assert.match(r.state().listUndo!.text, /back as it was before the update/);
    // The top result card no longer claims the list was updated.
    assert.equal(r.state().result, null);
    // A second click on the spent token undoes nothing again.
    await r.message({ type: "confirm", tab: "translate", confirmId: line.token! });
    assert.equal(r.spawn.last, call);
  });

  it("a list changed since the update: the tool refuses, the line says what to do and Undo goes", async () => {
    const r = await rig();
    await updated(r);
    await r.message({ type: "confirm", tab: "translate", confirmId: r.state().listUndo!.token! });
    r.spawn.last.child.out(JSON.stringify({
      schema: "restore.v1", kind: "files", restored: 0, refused_reason: "changed",
      changed: ["assets/l10n/manifest.json"], summary: "Not undone: assets/l10n/manifest.json changed after this run. To change it now, run the action again or edit the file."
    }));
    r.spawn.last.child.close(1);
    await flush(60);
    const line = r.state().listUndo!;
    assert.deepEqual([line.tone, line.token], ["bad", null]);
    assert.match(line.text, /run the action again/);
  });

  it("Undo of a project whose changes are no longer allowed runs nothing and says where to allow them", async () => {
    const r = await rig();
    await updated(r);
    const token = r.state().listUndo!.token!;
    r.current.review = () => reviewOf(false);
    r.scheduler.request("review", "test");
    await flush(30);
    const calls = r.spawn.calls.length;
    await r.message({ type: "confirm", tab: "translate", confirmId: token });
    assert.equal(r.spawn.calls.length, calls);
    assert.match(r.state().listUndo!.text, /Allow changes to this project first, then press Undo again/);
    // The offer stays, so Undo works once changes are allowed again.
    assert.ok(r.state().listUndo!.token);
  });

  it("no backup run named: no Undo is offered", async () => {
    const r = await rig();
    await updated(r, null);
    assert.equal(r.state().listUndo, null);
  });
});

// The helper card moved to Setup > Settings (item 6b, removed here by item 8); its command builder stays pinned.
describe("background helper command (daemon serve)", () => {
  it("builds the command only: python, translate.py, daemon serve --no-browser, no go-ahead word", () => {
    const cmd = helperCommand(path.resolve("T"), ["py", "-3"]);
    assert.equal(cmd.file, "py");
    assert.deepEqual(cmd.args, ["-3", path.join(path.resolve("T"), "scripts", "translate.py"), "daemon", "serve", "--no-browser"]);
    assert.deepEqual([...HELPER_ARGS], ["daemon", "serve", "--no-browser"]);
    assert.ok(!cmd.args.some((a) => /run-it|i-said/i.test(a)));
  });
});

describe("translate tab: a language handed over from Problems", () => {
  it("ticks only that language, names it in the note, and starts nothing", async () => {
    const r = await rig();
    // Both languages with texts are ticked by default.
    assert.deepEqual(r.state().languages.filter((l) => l.ticked).map((l) => l.locale).sort(), ["de", "ja"]);
    r.host.open("translate", { locale: "ja" });
    await flush(30);
    assert.deepEqual(r.state().languages.filter((l) => l.ticked).map((l) => l.locale), ["ja"]);
    assert.equal(r.state().focus?.locale, "ja");
    assert.equal(r.state().focus?.name, "Japanese");
    // Selection only: no question is open and no process was spawned (no go-ahead, no run).
    assert.ok(!r.state().confirm);
    assert.equal(r.spawn.calls.length, 0);
  });

  it("each hand-over gets a new sequence number so the screen scrolls once per request", async () => {
    const r = await rig();
    r.host.open("translate", { locale: "ja" });
    await flush(30);
    const first = r.state().focus!.seq;
    r.host.open("translate", { locale: "de" });
    await flush(30);
    assert.ok(r.state().focus!.seq > first);
    assert.deepEqual(r.state().languages.filter((l) => l.ticked).map((l) => l.locale), ["de"]);
  });

  it("a language the project lacks, or a non-string, selects nothing and shows no note", async () => {
    const r = await rig();
    r.host.open("translate", { locale: "xx" });
    await flush(30);
    assert.equal(r.state().focus, null);
    r.host.open("translate", { locale: 5 });
    await flush(30);
    assert.equal(r.state().focus, null);
    assert.equal(r.spawn.calls.length, 0);
  });

  it("Translate All Languages ends the note and puts every language back in the run", async () => {
    const r = await rig();
    r.host.open("translate", { locale: "ja" });
    await flush(30);
    await r.op("allLanguages");
    assert.equal(r.state().focus, null);
    assert.deepEqual(r.state().languages.filter((l) => l.ticked).map((l) => l.locale).sort(), ["de", "ja"]);
  });

  // After the checking rules change, the home counts what the review check's newer-check list names.
  it("translations failing a newer check: counted once each, and Review Them opens Review on that group", async () => {
    const item = (key: string, locale: string) => ({ project: "", resource: `l/app_${locale}.arb`, key, locale, level: "translated" });
    // The same text listed twice is one translation, as Review's group counts it.
    const r = await rig({ review: () => ({ ...reviewOf(true), stricter: [item("a", "de"), item("b", "de"), item("a", "ja"), item("a", "de")] }) });
    assert.equal(r.state().stricter, 3);
    const opened: unknown[] = [];
    const real = r.host.open.bind(r.host);
    r.host.open = (target, focus) => { opened.push([target, focus]); };
    await r.op("reviewStricter");
    // whole: Review drops an earlier language, scope and narrowing, so it shows what was counted here.
    assert.deepEqual(opened, [["review", { chip: "stricter", whole: true }]]);
    assert.equal(r.spawn.calls.length, 0, "the click only opens Review");
    r.host.open = real;
  });

  // Code review fix: the count followed Review's Narrow the list; the whole list read beside it is counted instead.
  it("translations failing a newer check: counted from the whole list while Review's list is narrowed", async () => {
    const item = (key: string, locale: string) => ({ project: "", resource: `l/app_${locale}.arb`, key, locale, level: "translated" });
    const r = await rig({
      review: () => ({
        ...reviewOf(true), stricter: [item("a", "de")],
        stricterWhole: [item("a", "de"), item("b", "de"), item("a", "ja")]
      })
    });
    assert.equal(r.state().stricter, 3);
    // An unreadable whole list claims nothing, even though the narrowed one has rows.
    const unread = await rig({ review: () => ({ ...reviewOf(true), stricter: [item("a", "de")], stricterWhole: null }) });
    assert.equal(unread.state().stricter, 0);
  });

  it("translations failing a newer check: none, or a list that could not be read, shows nothing and opens nothing", async () => {
    for (const stricter of [[], null, undefined]) {
      const r = await rig({ review: () => ({ ...reviewOf(true), ...(stricter === undefined ? {} : { stricter }) }) });
      assert.equal(r.state().stricter, 0, String(stricter));
      const opened: unknown[] = [];
      r.host.open = (target, focus) => { opened.push([target, focus]); };
      // A stale screen's click redraws and opens nothing.
      await r.op("reviewStricter");
      assert.deepEqual(opened, []);
    }
  });

  it("Fix Broken Texts opens Problems filtered to that language's broken texts and starts nothing", async () => {
    const r = await rig({ facts: () => facts([["de", "failed", 2], ["ja", "missing", 2]]) });
    assert.equal(r.state().languages.find((l) => l.locale === "de")!.broken, 2);
    const before = r.created.length;
    await r.op("fixBroken", { locale: "de" });
    await flush(30);
    // The Check screen (where Problems lives) is opened, and nothing ran.
    assert.equal(r.created.length, before + 1);
    assert.equal(r.spawn.calls.length, 0);
  });
});

/** One region tag of variants-dry.v1 `varieties.locales` with every count zero unless given. */
function tagFacts(over: Partial<VarietyTagFacts> & { locale: string; language: string }): VarietyTagFacts {
  return {
    base: "pt-BR", adapt: false, writes: 0, copies: 0, removals: 0, revalidations: 0, outdate_base: 0, same_as_base: 0,
    waiting_for_base: {}, outdated: 0, outdated_adapted: 0, outdated_human: 0, adapt_candidates: 0, engine_values: 0,
    unknown_origin: 0, stale: 0, ...over
  };
}

/**
 * WS27 tasks 12 and 13: the regional versions of other languages on the Translate tab. Portuguese with
 * pt-PT made from pt-BR, Chinese with zh-TW post-edited; the preview has one row of pt-PT and 25 in all.
 */
function withVarieties(tag: Partial<VarietyTagFacts> = {}, adapt = false): TranslateFacts {
  return facts([["de", "missing", 1], ["pt", "missing", 2]], {
    regional: {
      locales: ["en-GB"], writes: 1, create: [], changes: [], errors: 0, varieties: {
        tags: [tagFacts({ locale: "pt-PT", language: "pt", adapt, writes: 3, ...tag })],
        scripts: [{ locale: "zh-TW", post_edits: 2, revalidations: 0, rules_changed: 1 }],
        languages: {
          pt: { base: "pt-BR", adapt, written_in: { value: "pt-BR", result: "match" } },
          zh: { base: "zh-CN", adapt: false, written_in: { value: "zh-CN", result: "match" } }
        },
        create: ["pt-PT"], errors: 0
      }
    },
    varietyPreview: {
      tags: [{
        locale: "pt-PT", base: "pt-BR", kind: "region", adaptNotPreviewed: adapt, total: 25,
        rows: [{
          key: "bus", english: "Bus", base_text: "ônibus", current: null, result: "autocarro", action: "write", made_by_now: null,
          refusal: null, diff: [{ text: "ônibus", change: "removed" }, { text: "autocarro", change: "added" }]
        }]
      }],
      fixLists: { variety_unknown: [{ resource: "app", key: "old", locale: "pt" }], rules_changed: [{ resource: "app", key: "k2", locale: "zh-TW" }] },
      fixTotals: { variety_unknown: { pt: 1 }, rules_changed: { zh: 1 } }
    },
  });
}

describe("regional varieties of other languages (WS27 tasks 12 and 13)", () => {
  it("Create Regional Varieties writes English and the regional versions; ticks narrow it with --locale", async () => {
    const r = await rig({ facts: () => withVarieties() });
    const regional = r.state().regional!;
    // English, the region version and the script variety with post-edits waiting.
    assert.deepEqual(regional.locales, ["en-GB", "pt-PT", "zh-TW"]);
    assert.equal(regional.writes, 1 + 3 + 2);
    assert.deepEqual(regional.create, ["pt-PT"]);
    assert.equal(regional.otherLanguages, true);
    // The region version is made by rules, so it is not a row of the translation list; zh-TW is not listed here.
    assert.ok(!r.state().languages.some((l) => l.locale === "pt-PT"));
    await r.regional();
    assert.ok(!r.state().confirm, "rules only, with a backup and Undo: no question first");
    assert.deepEqual(r.spawn.last.args.slice(1), ["variants", "proj", "--json"]);
    r.spawn.last.child.close(0);
    await flush(60);
    const narrow = await rig({ facts: () => withVarieties() });
    await narrow.op("regionalTick", { locale: "en-GB", on: false });
    await narrow.regional();
    assert.deepEqual(narrow.spawn.last.args.slice(1), ["variants", "proj", "--locale", "pt-PT", "--locale", "zh-TW", "--json"]);
    assert.equal((narrow.spawn.last.options.env as Record<string, string>)[OWNER_GO_ENV], undefined);
  });

  it("each warning carries its own fix; texts waiting for their base are shown per cause", async () => {
    const r = await rig({
      facts: () => withVarieties({
        waiting_for_base: { base_not_translated: 4, variety_unknown: 1 },
        outdated_adapted: 5, outdated_human: 6, stale: 7, engine_values: 8, unknown_origin: 9, same_as_base: 10
      })
    });
    const pt = r.state().varieties!.languages.find((l) => l.locale === "pt")!;
    const fixesOf = (notes: { id: string; fixes: { fix: string }[] }[]) => Object.fromEntries(notes.map((n) => [n.id, n.fixes.map((f) => f.fix)]));
    assert.deepEqual(fixesOf(pt.notes), { base_not_translated: ["translateLanguage"], base_redo: ["translateAgain"] });
    const tag = pt.tags.find((t) => t.tag === "pt-PT")!;
    assert.deepEqual(fixesOf(tag.notes), {
      outdated_adapted: ["remake"], outdated_human: ["review"], stale: [], engine_values: ["keepEngine"],
      unknown_origin: ["replaceRules"], same_as_base: []
    });
    // Same as base is neutral information; every other note here is a warning with its fix or sentence.
    assert.equal(tag.notes.find((n) => n.id === "same_as_base")!.level, "neutral");
    // Chinese: the changed vocabulary rule of zh-TW has Translate Again.
    assert.deepEqual(fixesOf(r.state().varieties!.languages.find((l) => l.locale === "zh")!.notes), { rules_changed: ["translateAgain"] });
  });

  it("Remake with Rules and Replace With Rules run on their click for one version, with Undo and no go-ahead", async () => {
    const r = await rig({ facts: () => withVarieties({ outdated_adapted: 2, unknown_origin: 3 }) });
    const fix = (id: string) => r.state().varieties!.languages.find((l) => l.locale === "pt")!.tags[0].notes
      .find((n) => n.id === id)!.fixes[0];
    // Plan 6b and 9.8: rules only with a backup, so the button's own token is the act (no confirm bar).
    await r.message({ type: "confirm", tab: "translate", confirmId: fix("outdated_adapted").token! });
    assert.ok(!r.state().confirm);
    assert.deepEqual(r.spawn.last.args.slice(1), ["variants", "proj", "--locale", "pt-PT", "--remake-adapted", "--json"]);
    assert.equal((r.spawn.last.options.env as Record<string, string>)[OWNER_GO_ENV], undefined);
    r.spawn.last.child.out(JSON.stringify({
      schema: "variants-run.v1", project: "proj", ok: true, written: 2, created: [], refused: 0,
      backup_run: "variants-r1", summary: "Wrote 2 values."
    }));
    r.spawn.last.child.close(0);
    await flush(60);
    // The regional card offers Undo of exactly that run.
    await r.message({ type: "confirm", tab: "translate", confirmId: r.state().regionalUndo!.token! });
    assert.deepEqual(r.spawn.last.args.slice(1), ["restore", "proj", "--run", "variants-r1", "--apply", "--json"]);
    r.spawn.last.child.close(0);
    await flush(60);
    await r.message({ type: "confirm", tab: "translate", confirmId: fix("unknown_origin").token! });
    assert.deepEqual(r.spawn.last.args.slice(1), ["variants", "proj", "--locale", "pt-PT", "--adopt-unknown", "--json"]);
    // A plain op (no token) is not a click: nothing runs, and the line says to click again.
    const calls = r.spawn.calls.length;
    r.spawn.last.child.close(0);
    await flush(60);
    await r.op("varietyFix", { fix: "remake", locale: "pt", tag: "pt-PT" });
    assert.equal(r.spawn.calls.length, calls);
    assert.match(r.state().result!.line, /out of date, so nothing changed/);
    // A fix the card did not offer for that version runs nothing.
    await r.op("varietyFix", { fix: "remake", locale: "pt", tag: "pt-XX" });
    assert.equal(r.spawn.calls.length, calls);
  });

  it("Adapt with the Model is offered only with adapt on, and only its confirm click carries the go-ahead", async () => {
    const off = await rig({ facts: () => withVarieties() });
    assert.equal(off.state().varieties!.adapt, null);
    const r = await rig({ facts: () => withVarieties({ outdated_adapted: 1, adapt_candidates: 4 }, true) });
    assert.deepEqual(r.state().varieties!.adapt, { locales: ["pt"], candidates: 5 });
    // With adapt on, outdated adapted texts are made again by the model.
    assert.deepEqual(r.state().varieties!.languages.find((l) => l.locale === "pt")!.tags[0].notes.map((n) => n.fixes.map((f) => f.fix)), [["adapt"]]);
    // Owner ruling: the Adapt click is the go-ahead; its direct question is redeemed at once, so no bar is drawn.
    await r.op("adapt");
    assert.equal(r.state().confirm, null);
    assert.deepEqual(r.spawn.last.args.slice(1), ["variants", "proj", "--adapt", "--language", "pt"]);
    assert.equal((r.spawn.last.options.env as Record<string, string>)[OWNER_GO_ENV], OWNER_GO_VALUE);
  });

  it("Translate Again runs redo of the named texts from a temporary list, with the go-ahead of its click", async () => {
    const r = await rig({ facts: () => withVarieties({ waiting_for_base: { variety_unknown: 1 } }) });
    await r.op("varietyFix", { fix: "translateAgain", locale: "pt" });
    // Owner ruling: the Translate Again click is the go-ahead (a backup is kept), so no bar is drawn.
    assert.equal(r.state().confirm, null);
    const args = r.spawn.last.args.slice(1);
    assert.deepEqual(args.slice(0, 3), ["redo", "run", "proj"]);
    // redo run requires --engine (review fix): every engine is named, then the temporary list.
    assert.ok(args.includes("--engine") && args.includes("--select"));
    assert.equal((r.spawn.last.options.env as Record<string, string>)[OWNER_GO_ENV], OWNER_GO_VALUE);
    r.spawn.last.child.close(0);
    await flush(60);
  });

  it("Translate Again takes one language's share and says how many stay for the next run", async () => {
    const many = Array.from({ length: FIX_LIST_MAX + 3 }, (_, i) => ({ resource: "app", key: `k${i}`, locale: "pt" }));
    const base = withVarieties({ waiting_for_base: { base_old_variety: FIX_LIST_MAX + 3 } });
    const r = await rig({
      facts: () => ({
        ...base, varietyPreview: {
          ...base.varietyPreview!, fixLists: { base_old_variety: many },
          fixTotals: { base_old_variety: { pt: FIX_LIST_MAX + 3 } }
        }
      })
    });
    await r.op("varietyFix", { fix: "translateAgain", locale: "pt" });
    // The click is the go-ahead, so the run starts at once with this run's share (no bar names it any more); the
    // rest stays listed in the note for the next Translate Again.
    assert.equal(r.state().confirm, null);
    const select = r.spawn.last.args.slice(1);
    assert.deepEqual(select.slice(0, 3), ["redo", "run", "proj"]);
    assert.ok(select.includes("--select"));
  });

  it("while changes are not allowed, a fix that writes is not offered and the note says where to allow", async () => {
    const r = await rig({ review: () => reviewOf(false), facts: () => withVarieties({ outdated_adapted: 2, outdated_human: 1 }) });
    const notes = r.state().varieties!.languages.find((l) => l.locale === "pt")!.tags[0].notes;
    const remake = notes.find((n) => n.id === "outdated_adapted")!;
    assert.deepEqual([remake.fixes, remake.allowFirst], [[], true]);
    // Review opens another screen and writes nothing, so it stays.
    assert.deepEqual(notes.find((n) => n.id === "outdated_human")!.fixes.map((f) => f.fix), ["review"]);
    await r.op("varietyFix", { fix: "remake", locale: "pt", tag: "pt-PT" });
    assert.ok(!r.state().confirm);
  });

  it("a read-only project shows every note as neutral information with no button", async () => {
    const r = await rig({
      review: () => reviewOf(false, true), facts: () => withVarieties({
        outdated_adapted: 2,
        waiting_for_base: { base_not_translated: 1 }
      })
    });
    assert.equal(r.state().approval, "read_only");
    const pt = r.state().varieties!.languages.find((l) => l.locale === "pt")!;
    for (const n of [...pt.notes, ...pt.tags[0].notes]) {
      assert.deepEqual([n.level, n.fixes, n.allowFirst], ["neutral", [], false], n.id);
    }
  });

  it("Regional differences fills itself from the check; Show more reads the next rows read-only", async () => {
    const r = await rig({ facts: () => withVarieties() });
    const preview = r.state().varieties!.preview!;
    assert.equal(preview.status, "ready");
    assert.equal(preview.picked, "pt-PT");
    assert.deepEqual(preview.tags[0].rows.map((x) => [x.key, x.base, x.result]), [["bus", "ônibus", "autocarro"]]);
    assert.equal(preview.tags[0].more, true);
    await r.op("varietyMore", { tag: "pt-PT" });
    const call = r.spawn.last;
    assert.deepEqual(call.args.slice(1), ["variety_preview", "proj", "--json", "--locale", "pt-PT", "--limit", "20", "--offset", "1"]);
    assert.equal((call.options.env as Record<string, string>)[OWNER_GO_ENV], undefined);
    call.child.out(JSON.stringify({
      schema: "variety-preview.v1", locales: [{
        locale: "pt-PT", base: "pt-BR", kind: "region", total_rows: 25,
        rows: [{
          key: "train", english: "Train", base_text: "trem", current: "trem", result: "comboio", action: "write", made_by_now: "local_model",
          refusal: null, diff: null
        }]
      }]
    })).close(0);
    await flush(60);
    const rows = r.state().varieties!.preview!.tags[0].rows;
    assert.deepEqual(rows.map((x) => x.key), ["bus", "train"]);
    assert.equal(rows[1].madeBy, "local_model");
  });

  it("a failed preview keeps its own line and log; the other parts still show", async () => {
    const r = await rig({ facts: () => ({ ...withVarieties(), varietyPreview: null, varietyPreviewError: "boom" }) });
    assert.equal(r.state().varieties!.preview!.status, "failed");
    assert.ok(r.state().regional);
    assert.ok(r.state().languages.length);
  });
});

describe("variety-preview.v1 fixtures (WS27 task 13)", () => {
  it("the check reads the ok fixture into rows and fix lists, and the empty one into nothing", async () => {
    const fs = await import("node:fs");
    const read = (name: string) => JSON.parse(fs.readFileSync(path.join(__dirname, "..", "..", "..", "test", "fixtures", "screens", name), "utf8"));
    const ok = varietyPreviewFacts(read("variety-preview.ok.json"));
    assert.deepEqual(ok.tags.map((x) => [x.locale, x.kind, x.total, x.rows.length]), [["pt-PT", "region", 13, 3], ["zh-TW", "script", 2, 1]]);
    assert.equal(ok.tags[0].rows[2].action, "remove");
    assert.deepEqual(ok.fixLists.rules_changed, [{ resource: "app", key: "labelVideo", locale: "zh-TW" }]);
    assert.deepEqual(ok.fixTotals, { rules_changed: { zh: 1 } });
    assert.deepEqual(varietyPreviewFacts(read("variety-preview.empty.json")), { tags: [], fixLists: {}, fixTotals: {} });
  });

  it("caps each fix list per language, so a language listed late keeps its own texts", () => {
    const many = Array.from({ length: FIX_LIST_MAX + 2 }, (_, i) => ({ resource: "app", key: `k${i}`, locale: "pt" }));
    const facts = varietyPreviewFacts({
      fix_lists: { base_old_variety: [...many, { resource: "app", key: "k0", locale: "es" }] },
      fix_list_totals: { base_old_variety: { pt: FIX_LIST_MAX + 2, es: 1 } }
    });
    const named = facts.fixLists.base_old_variety;
    assert.equal(named.filter((x) => x.locale === "pt").length, FIX_LIST_MAX);
    assert.deepEqual(named.filter((x) => x.locale === "es").map((x) => x.key), ["k0"]);
    assert.deepEqual(facts.fixTotals.base_old_variety, { pt: FIX_LIST_MAX + 2, es: 1 });
  });
});

describe("translate: handover walk fixes", () => {
  it("a count that fails after a stopped run is marked uncounted, and the next good check counts it", async () => {
    const r = await rig();
    await r.op("translate");
    await r.confirm();
    r.current.facts = () => { throw new Error("no count"); };
    r.host.stopRun("run");
    await flush(80);
    assert.deepEqual([r.state().result!.phase, r.state().result!.uncounted], ["stopped", true]);
    r.current.facts = () => facts([["de", "missing", 1]]);
    r.scheduler.request("flutter", "test");
    await flush(30);
    assert.deepEqual([r.state().result!.uncounted, r.state().result!.written, r.state().result!.left], [undefined, 5, 1]);
  });

  it("a regional note's Translate with the engine not ready says why and narrows nothing", async () => {
    const r = await rig({
      engines: engines({ running: false }),
      facts: () => withVarieties({ waiting_for_base: { base_not_translated: 4 } })
    });
    const pt = r.state().varieties!.languages.find((l) => l.locale === "pt")!;
    await r.op("varietyFix", { fix: "translateLanguage", locale: pt.locale });
    assert.ok(r.state().varietyRefusal);
    assert.equal(r.state().focus, null);
    assert.ok(!r.state().confirm);
  });

  it("the sidebar asks for no attention when nothing can clear it", async () => {
    const rows = await rig({ review: () => reviewOf(false, true) });
    const ctx = { translation: true, memory: {}, check: (k: string) => rows.scheduler.get(k as CheckKind), project: { name: "proj", folder: FOLDER } };
    assert.equal(controller.level!(ctx as never), null);
    assert.equal(controller.level!({ ...ctx, translation: false } as never), null);
  });
});

// W3 (UX redesign 7.2): while anything blocks a run, numbered steps stand where the Translate button is; only the
// first unmet step has the blue fix, and Use {model} and Download {model} run in place from their one click.
describe("translate blocked steps", () => {
  /** An engine status with the given models; `fits` false marks a model too big for this graphics card. */
  function withModels(models: { tag: string; name: string; size_gb: number; installed: boolean; fits: boolean }[], def: string | null,
    over: Partial<EnginesStatus["ollama"]> = {}): EnginesStatus {
    const base = engines(over);
    return {
      ...base, default: { model: def, state: "current", replaced_by: null, evidence: [] },
      models: models.map((m) => ({ ...base.models[0], ...m, in_use: m.tag === def }))
    } as unknown as EnginesStatus;
  }

  it("a ready engine and an allowed project have no steps: the Translate button stands", async () => {
    const r = await rig();
    assert.deepEqual(r.state().steps, []);
  });

  it("Ollama stopped and the model missing: Start Ollama is the next step, the download waits for it", async () => {
    const r = await rig({ engines: engines({ running: false }, false) });
    const steps = r.state().steps;
    assert.deepEqual(steps.map((s) => [s.id, s.state, s.waitsFor ?? null]), [["ollama_installed", "done", null],
    ["ollama_running", "blocked", null], ["model_downloaded", "waiting", 2], ["languages", "done", null], ["approval", "done", null]]);
    // The first step's fix is the shared in-place start, the token the engine card's start carries.
    assert.equal(steps[1].fix!.act, "start");
    assert.equal(steps[1].fix!.token, r.state().engine.start!.token);
    // The download names the model and its size; its token is issued, but the screen shows only "Waits for step 2".
    assert.deepEqual([steps[2].model, steps[2].fix!.act, steps[2].fix!.size], ["Qwen 3 8B", "download", "5.2 GB"]);
    assert.equal(steps[3].count, 3);
    assert.equal(r.spawn.calls.length, 0, "drawing the steps starts nothing");
  });

  it("Download {model}: one click pulls the model with the go-ahead for that child only", async () => {
    const r = await rig({ engines: engines({}, false) });
    const step = r.state().steps.find((s) => s.id === "model_downloaded")!;
    assert.equal(step.state, "blocked");
    // An op is not a click: nothing runs from a made-up token.
    await r.message({ type: "confirm", tab: "translate", confirmId: "forged" });
    assert.equal(r.spawn.calls.length, 0);
    await r.message({ type: "confirm", tab: "translate", confirmId: step.fix!.token });
    assert.deepEqual(r.spawn.last.args.slice(-5), ["engines", "pull", "qwen3:8b", "--format", "jsonl"]);
    assert.equal(r.spawn.last.options.env![OWNER_GO_ENV], OWNER_GO_VALUE, "the click is the go-ahead for this download");
    // Its run bar opens under the step that offered it.
    assert.equal(r.runs.state("run")!.anchor, "engine");
    // While it runs the button waits, and a second click starts nothing.
    const again = r.state().steps.find((s) => s.id === "model_downloaded")!;
    assert.equal(again.fix!.busy, true);
    await r.message({ type: "confirm", tab: "translate", confirmId: again.fix!.token });
    assert.equal(r.spawn.calls.length, 1);
    // Downloaded: the next engine check ticks the step off and the list goes.
    r.current.engines = engines();
    r.spawn.last.child.close(0);
    await flush(30);
    assert.deepEqual(r.state().steps, []);
  });

  it("a download token for a model that is here by now runs nothing", async () => {
    const r = await rig({ engines: engines({}, false) });
    const token = r.state().steps.find((s) => s.id === "model_downloaded")!.fix!.token!;
    r.current.engines = engines();
    r.scheduler.request("engines", "test");
    await flush(30);
    await r.message({ type: "confirm", tab: "translate", confirmId: token });
    assert.equal(r.spawn.calls.length, 0);
  });

  it("no model chosen: Use {model} makes the model that fits the default, with no go-ahead; Other Models opens Engine", async () => {
    const plans = languagePlans({ requests: [], by_locale: { de: { missing: 2, model: null } } });
    const r = await rig({
      facts: () => ({ ...facts([]), languages: plans, noModel: ["de"] }),
      engines: withModels([{ tag: "qwen3:8b", name: "Qwen 3 8B", size_gb: 5.2, installed: true, fits: true },
      { tag: "qwen3.5:9b", name: "Qwen 3.5 9B", size_gb: 6.6, installed: false, fits: true }], null)
    });
    const step = r.state().steps.find((s) => s.id === "model_chosen")!;
    // The largest model that fits is offered (the tool named no default).
    assert.deepEqual([step.state, step.model, step.fix!.act, step.fix!.model, step.more!.act], ["blocked", "Qwen 3.5 9B", "use", "Qwen 3.5 9B", "others"]);
    await r.message({ type: "confirm", tab: "translate", confirmId: step.fix!.token });
    assert.deepEqual(r.spawn.last.args.slice(-5), ["engines", "make-default", "qwen3.5:9b", "--format", "json"]);
    assert.equal(r.spawn.last.options.env![OWNER_GO_ENV], undefined, "a setting change carries no go-ahead");
    r.spawn.last.child.close(0);
    await flush(30);
  });

  it("a model too big for the card offers the largest smaller one that fits", async () => {
    const r = await rig({
      engines: withModels([{ tag: "big:14b", name: "Big 14B", size_gb: 9, installed: true, fits: false },
      { tag: "mid:9b", name: "Mid 9B", size_gb: 6.6, installed: true, fits: true },
      { tag: "small:4b", name: "Small 4B", size_gb: 3, installed: true, fits: true }], "big:14b"),
      facts: () => ({ ...facts([["de", "missing", 2]]), languages: languagePlans({ requests: [], by_locale: { de: { missing: 2, model: "big:14b" } } }) })
    });
    const step = r.state().steps.find((s) => s.id === "model_fits")!;
    assert.deepEqual([step.state, step.model, step.fix!.act, step.fix!.model], ["blocked", "Big 14B", "smaller", "Mid 9B"]);
    await r.message({ type: "confirm", tab: "translate", confirmId: step.fix!.token });
    assert.deepEqual(r.spawn.last.args.slice(-5), ["engines", "make-default", "mid:9b", "--format", "json"]);
    r.spawn.last.child.close(0);
    await flush(30);
  });

  it("a step's fix starts beside a read under way", async () => {
    const r = await rig({ engines: engines({}, false) });
    const other = r.runs.start({ tab: "review", label: "Other", script: "translate", args: ["export"], log: "onFailure" });
    const read = r.spawn.last.child;
    await r.message({ type: "confirm", tab: "translate", confirmId: r.state().steps.find((s) => s.id === "model_downloaded")!.fix!.token });
    assert.equal(r.spawn.calls.length, 2);
    r.spawn.last.child.close(0);
    read.close(0);
    await other;
    await flush(30);
  });

  it("changes not allowed: Allow Changes is a step with the switch's token; read-only and translation off have none", async () => {
    const r = await rig({ review: () => reviewOf(false) });
    const last = r.state().steps.at(-1)!;
    assert.deepEqual([last.id, last.state, last.fix!.act, last.fix!.token], ["approval", "blocked", "allow", r.state().approvalSwitch!.token]);
    const readOnly = await rig({ review: () => reviewOf(false, true), engines: engines({ running: false }) });
    assert.deepEqual(readOnly.state().steps, []);
    const off = await rig({ translation: false, engines: engines({ running: false }) });
    assert.deepEqual(off.state().steps, []);
  });

  it("nothing waiting to translate: no steps, even with the engine stopped", async () => {
    const r = await rig({ engines: engines({ running: false }), facts: () => facts([["de", "missing", 0]]) });
    assert.equal(r.state().total, 0);
    assert.deepEqual(r.state().steps, []);
  });
});

// W4 (UX redesign 7.1): the sidebar's Translate row reads the tab's gate: the play icon when nothing blocks, the first
// blocked step otherwise; the play icon presses the same Translate button, which only asks.
describe("translate gate for the sidebar", () => {
  it("ready exactly when the Translate button would ask; else the first blocked step", async () => {
    assert.deepEqual((await rig()).host.gate("translate"), { ready: true, step: null });
    assert.deepEqual((await rig({ engines: engines({ running: false }, false) })).host.gate("translate"), { ready: false, step: "ollama_running" });
    assert.deepEqual((await rig({ review: () => reviewOf(false) })).host.gate("translate"), { ready: false, step: "approval" });
    // Nothing to translate: not ready, and no step to name.
    assert.deepEqual((await rig({ facts: () => facts([["de", "missing", 0]]) })).host.gate("translate"), { ready: false, step: null });
    // Nothing can start a run (translation off): no gate at all, so the row says nothing about steps.
    assert.equal((await rig({ translation: false })).host.gate("translate"), null);
    // Tabs without a gate give none.
    assert.equal((await rig()).host.gate("review"), null);
  });

  it("the play icon's press opens the same question as the button and starts nothing", async () => {
    const r = await rig();
    await r.host.press("translate", "translate");
    await flush(30);
    assert.match(r.state().confirm!.text, /^Translate \d+ texts in 2 languages\?/);
    assert.equal(r.spawn.calls.length, 0, "a press is not the go-ahead: the run waits for the question's click");
  });
});

// W8 (UX redesign D1 and D5): the Translate button starts the run on its first click, with Undo This Run after; the gear
// option "Ask before every file change" brings the question back. The click is still the only go-ahead.
describe("translate on one click", () => {
  it("the button's token starts the run with the go-ahead, no question first, and Undo This Run follows", async () => {
    const r = await rig();
    const start = r.state().translateStart!;
    assert.ok(start.token, "the button carries a one-click token");
    await r.message({ type: "confirm", tab: "translate", confirmId: start.token });
    assert.equal(r.state().confirm, null, "no question opens");
    assert.deepEqual(runCommand(r.spawn.last.args), ["run", "proj", "--locale", "de", "--locale", "ja"]);
    assert.equal(r.spawn.last.options.env![OWNER_GO_ENV], OWNER_GO_VALUE, "the click hands the go-ahead to this child");
    // A second click on the same button while the run goes starts nothing.
    const calls = r.spawn.calls.length;
    await r.message({ type: "confirm", tab: "translate", confirmId: start.token });
    assert.equal(r.spawn.calls.length, calls, "a double click runs once");
    r.spawn.last.child.stderr.emit("data",
      `saropa-progress: ${JSON.stringify({ v: 1, step: "translate", label: "Translating", done: 1, total: 6, item: "de", key: "hello", run: "b1" })}\n`);
    r.spawn.last.child.close(0);
    await flush(60);
    assert.equal(r.state().panel.undo!.label, "Undo This Run", "the run is taken back from the panel");
  });

  it("a made-up token starts nothing; a spent one says the button is out of date", async () => {
    const r = await rig();
    await r.message({ type: "confirm", tab: "translate", confirmId: "forged" });
    assert.equal(r.spawn.calls.length, 0, "a token the host did not issue runs nothing");
    // A token whose click already ran is retired: a later click on it says so and starts nothing more.
    const used = r.state().translateStart!.token;
    await r.message({ type: "confirm", tab: "translate", confirmId: used });
    r.spawn.last.child.close(0);
    await flush(60);
    const calls = r.spawn.calls.length;
    await r.message({ type: "confirm", tab: "translate", confirmId: used });
    assert.equal(r.spawn.calls.length, calls);
    assert.match(r.state().translateStart!.note!, /out of date/);
  });

  // Finish review fix: the token carried the languages and the count, so a count that finished or ran again between the
  // draw and the click made the click stale and it started nothing, against the owner ruling (no block between a click
  // and the run). The token now names the action only, and the run is read at the click.
  it("a count that changes between the draw and the click keeps the token, and the click runs what stands now", async () => {
    const r = await rig();
    const token = r.state().translateStart!.token;
    r.current.facts = () => facts([["de", "missing", 2]]);
    r.scheduler.request("flutter", "test");
    await flush(30);
    assert.equal(r.state().translateStart!.token, token, "the count is information: the button keeps its token");
    await r.message({ type: "confirm", tab: "translate", confirmId: token });
    assert.deepEqual(runCommand(r.spawn.last.args), ["run", "proj", "--locale", "de"]);
    assert.equal(r.spawn.last.options.env![OWNER_GO_ENV], OWNER_GO_VALUE);
    r.spawn.last.child.close(0);
    await flush(60);
  });

  // Finish review fix: Undo This Run was cleared before a start that could still be refused, so a refused start (another
  // model run goes), which wrote nothing, lost the earlier run's Undo for good.
  it("a refused start keeps the earlier run's Undo This Run", async () => {
    const r = await rig();
    await r.message({ type: "confirm", tab: "translate", confirmId: r.state().translateStart!.token });
    r.spawn.last.child.stderr.emit("data",
      `saropa-progress: ${JSON.stringify({ v: 1, step: "translate", label: "Translating", done: 1, total: 6, item: "de", key: "hello", run: "b1" })}\n`);
    r.spawn.last.child.close(0);
    await flush(60);
    assert.equal(r.state().panel.undo!.label, "Undo This Run");
    const other = r.runs.start({
      tab: "problems", label: "Translating again", script: "translate", args: ["run", "proj", "--locale", "fr"],
      ownerGo: true, click: true, writesProject: true, writesLocales: "args", log: "always"
    });
    const child = r.spawn.last.child;
    const calls = r.spawn.calls.length;
    await r.message({ type: "confirm", tab: "translate", confirmId: r.state().translateStart!.token });
    assert.equal(r.spawn.calls.length, calls, "refused: no second model run");
    assert.equal(r.state().result!.cause!.line, "A translation is running.");
    assert.equal(r.state().panel.undo?.label, "Undo This Run", "the earlier run can still be taken back");
    child.close(0);
    await other;
    await flush(30);
  });

  it("with 'Ask before every file change' on, the button asks first, as before", async () => {
    const r = await rig({ options: { "run.confirmWrites": true } });
    assert.equal(r.state().translateStart, null, "no one-click token: the op opens the question");
    await r.op("translate");
    assert.ok(r.state().confirm, "the question is open");
    assert.equal(r.spawn.calls.length, 0);
    await r.confirm();
    assert.equal(r.spawn.last.options.env![OWNER_GO_ENV], OWNER_GO_VALUE);
  });

  it("nothing to run (a blocked engine, changes not allowed) offers no one-click start", async () => {
    assert.equal((await rig({ engines: engines({ running: false }, false) })).state().translateStart, null);
    assert.equal((await rig({ review: () => reviewOf(false) })).state().translateStart, null);
  });

  it("a one-click run stopped because Ollama was down offers Run Again, which only asks", async () => {
    const r = await rig();
    await r.message({ type: "confirm", tab: "translate", confirmId: r.state().translateStart!.token });
    const run = r.spawn.last;
    r.current.engines = engines({ running: false });
    run.child.err('saropa-cause: {"v":1,"code":"ollama_not_running"}\n').close(1);
    await flush(30);
    r.current.engines = engines();
    r.scheduler.request("engines", "test");
    await flush(30);
    const again = r.state().result!.cause!.action!;
    assert.equal(again.label, "Run Again");
    const calls = r.spawn.calls.length;
    await r.message({ type: "confirm", tab: "translate", confirmId: again.token });
    assert.equal(r.spawn.calls.length, calls, "Run Again starts nothing by itself");
    assert.match(r.state().confirm!.text, /^Translate \d+ texts in 2 languages\?/);
    await r.confirm();
    assert.deepEqual(r.spawn.last.args.slice(0, -1), run.args.slice(0, -1), "the same run");
    r.spawn.last.child.close(0);
    await flush(30);
  });

  it("the sidebar's play icon starts the run through the same token; with the gear option on it only asks", async () => {
    const r = await rig();
    assert.equal(r.host.clickOneClick("translate", "translate"), true);
    // Its token is spent at once: a second click right after finds nothing to act on.
    assert.equal(r.host.clickOneClick("translate", "translate"), false);
    await flush(30);
    assert.equal(r.state().confirm, null);
    assert.equal(r.spawn.calls.length, 1, "one run");
    assert.equal(r.spawn.last.options.env![OWNER_GO_ENV], OWNER_GO_VALUE);
    r.spawn.last.child.close(0);
    await flush(60);
    const asks = await rig({ options: { "run.confirmWrites": true } });
    assert.equal(asks.host.clickOneClick("translate", "translate"), false, "the caller falls back to the question");
    assert.equal(asks.spawn.calls.length, 0);
  });
});

// Owner ruling (contacts report: "it is stupid to INSTANTLY block translations"): the text count is information only.
// Whether it failed, is still running or never ran, Translate and each language row's Translate Only {language} start a
// run on their click, with the click's go-ahead, and the run works out its own texts.
describe("translate without a count", () => {
  /** The project check with texts not translated yet in German and Japanese, as the language table reads it. */
  const WAITING = {
    ...PROJECT, project: { registered: true, name: "proj", folder: FOLDER }, languages: [
      { locale: "de", name: "German", total: 10, clean: 5, warnings: 0, broken: 2, missing: 3, english_fallback: 0, clean_pct: "50.0", reasons: [] },
      { locale: "ja", name: "Japanese", total: 10, clean: 8, warnings: 0, broken: 0, missing: 2, english_fallback: 0, clean_pct: "80.0", reasons: [] },
      { locale: "fr", name: "French", total: 10, clean: 10, warnings: 0, broken: 0, missing: 0, english_fallback: 0, clean_pct: "100.0", reasons: [] }]
  } as unknown as ProjectCheck;
  /** The count as it failed on contacts: the check ran, the planning command was stopped at the output cap. */
  const failed = () => facts([], { languages: null, planError: "The command printed more than 50000000 characters and was stopped." });

  it("count failed: the failure stays, and Translate starts a run of every language with the go-ahead", async () => {
    const r = await rig({ facts: failed, project: WAITING });
    assert.equal(r.state().status, "failed", "the failure card still says the count failed");
    assert.equal(r.state().counted, false);
    const start = r.state().translateStart!;
    assert.ok(start.token, "Translate is on and carries its one-click token");
    await r.message({ type: "confirm", tab: "translate", confirmId: start.token });
    // No --locale: the tool plans every language itself.
    assert.deepEqual(runCommand(r.spawn.last.args), ["run", "proj"]);
    assert.equal(r.spawn.last.options.env![OWNER_GO_ENV], OWNER_GO_VALUE, "the click is the go-ahead");
    r.spawn.last.child.stderr.emit("data",
      `saropa-progress: ${JSON.stringify({ v: 1, step: "translate", label: "Translating", done: 1, total: 6, item: "de", key: "hello", run: "b1" })}\n`);
    r.spawn.last.child.close(0);
    await flush(60);
    assert.equal(r.state().panel.undo!.label, "Undo This Run", "backup and Undo stay");
  });

  it("count still running: the home is drawn with Translate on, and its question names no number", async () => {
    const r = await rig({ facts: () => new Promise<TranslateFacts>(() => undefined), project: WAITING });
    assert.equal(r.state().status, "counting");
    assert.ok(r.state().translateStart!.token);
    assert.equal(r.host.clickOneClick("translate", "translate"), true, "the sidebar's play icon starts it too");
    await flush(60);
    assert.deepEqual(runCommand(r.spawn.last.args), ["run", "proj"]);
    r.spawn.last.child.close(0);
    await flush(60);
    // The Command Palette's press and the gear option's question name the languages, not a count.
    const asks = await rig({ facts: () => new Promise<TranslateFacts>(() => undefined), project: WAITING, options: { "run.confirmWrites": true } });
    await asks.host.press("translate", "translate");
    await flush(30);
    assert.match(asks.state().confirm!.text, /^Translate the texts waiting in every language\?/);
    assert.equal(asks.spawn.calls.length, 0, "a press is not the go-ahead");
  });

  // Finish review fix: while the first count ran, a stopped Ollama turned Translate off with "Finish the engine checklist
  // first." but drew no step and no fix anywhere (UI style guide 7.11). The steps now stand where Translate is.
  it("count still running with Ollama stopped: the steps and their fix stand where Translate is", async () => {
    const r = await rig({ facts: () => new Promise<TranslateFacts>(() => undefined), project: WAITING, engines: engines({ running: false }) });
    assert.equal(r.state().status, "counting");
    assert.equal(r.state().translateStart, null, "the run would be refused: no one-click start");
    assert.equal(r.state().steps.find((s) => s.state === "blocked")?.id, "ollama_running");
    assert.deepEqual(controllerGate(r), { ready: false, step: "ollama_running" });
  });

  // Finish review fix: an unreadable engine check is information (owner ruling), yet as the only unmet step it hid the
  // Translate button while the sidebar's play icon still started a run. Alone it makes no list; beside a block it stays.
  it("an engine check that could not be read: Translate stands and the play icon agrees", async () => {
    const r = await rig({ enginesUnreadable: true });
    assert.ok(r.state().engine.items.some((i) => i.id === "unreadable"), "the engine card says it could not be checked");
    assert.deepEqual(r.state().steps, []);
    assert.ok(r.state().translateStart!.token, "Translate is on");
    assert.deepEqual(controllerGate(r), { ready: true, step: null });
    // Beside a real block (changes not allowed) the unreadable check is listed with its Check Again fix.
    const blocked = await rig({ review: () => reviewOf(false), enginesUnreadable: true });
    assert.deepEqual(blocked.state().steps.map((s) => [s.id, s.state]), [["engine_checked", "blocked"], ["languages", "done"], ["approval", "waiting"]]);
  });

  it("never counted (no count result at all): the play icon is ready and the row buttons stand", async () => {
    const r = await rig({ facts: () => new Promise<TranslateFacts>(() => undefined), project: WAITING });
    assert.deepEqual(controllerGate(r), { ready: true, step: null });
    // German and Japanese have texts not translated yet; French has none, so no button there.
    assert.deepEqual(Object.keys(r.state().table.only).sort(), ["de", "ja"]);
  });

  it("a row's Translate Only {language} starts that language with a failed count; a refusal shows on that row", async () => {
    const r = await rig({ facts: failed, project: WAITING });
    const only = r.state().table.only.de;
    assert.ok(only && only.token, "German's row carries its own one-click start");
    await r.message({ type: "confirm", tab: "translate", confirmId: only.token! });
    assert.deepEqual(runCommand(r.spawn.last.args), ["run", "proj", "--locale", "de"]);
    assert.equal(r.spawn.last.options.env![OWNER_GO_ENV], OWNER_GO_VALUE);
    r.spawn.last.child.close(0);
    await flush(60);
    // Changes not allowed: the click (here the op of a button without a token) is refused on the row, with what to do.
    const blocked = await rig({ facts: failed, project: WAITING, review: () => reviewOf(false) });
    await blocked.op("translateOnly", { locale: "ja" });
    const ja = blocked.state().table.languages.find((l) => l.locale === "ja")!;
    assert.match(ja.result!.line, /Allow changes to this project first/);
    assert.equal(ja.result!.level, "attention");
    assert.equal(blocked.spawn.calls.length, 0);
  });

  it("a count that finished after the button was drawn does not turn the click into a question", async () => {
    const r = await rig({ facts: failed, project: WAITING });
    const token = r.state().table.only.de!.token!;
    // The issued token is redeemed for the run it named; the counts are information.
    r.current.facts = () => facts([["de", "missing", 3]]);
    r.scheduler.request("flutter", "test");
    await flush(30);
    assert.equal(r.state().counted, true, "the count is back");
    await r.message({ type: "confirm", tab: "translate", confirmId: token });
    assert.equal(r.state().confirm, null, "no question");
    assert.deepEqual(runCommand(r.spawn.last.args), ["run", "proj", "--locale", "de"]);
    r.spawn.last.child.close(0);
    await flush(60);
  });
});

/** The Translate row's gate as the sidebar reads it. */
function controllerGate(r: Awaited<ReturnType<typeof rig>>) {
  return r.host.gate("translate");
}
// Owner rule: a language without issues is never blocked. A helper job that left out an unreadable language names
// it under its "Also running" row with where the fix is; a job that skipped nothing says nothing.
describe("helper job skipped languages", () => {
  it("names the skipped language and the Finish fix", () => {
    const text = jobSkipped({ t }, { skipped: [{ locale: "ar", code: "duplicate_keys" }, { locale: "ar", code: "duplicate_keys" }] });
    assert.equal(text, "Skipped ar: its translation file cannot be read. Press Finish on [Status](tab:status).");
  });

  it("points any other read error at the language's row", () => {
    const text = jobSkipped({ t }, { skipped: [{ locale: "de", code: "file_unreadable" }] });
    assert.equal(text, "Skipped de: its translation file cannot be read. Correct it from the de row of the language table.");
  });

  it("says what a job fixed, and skips a duplicate only when changes are not allowed", () => {
    const fixed = [{ file: "l10n/ar.json", locale: "ar", collapsed: [], removed: ["b"], backup_run: "duplicate-keys-1" }];
    assert.equal(jobSkipped({ t }, { skipped: [], fixed }), "Duplicates removed from l10n/ar.json: 0 kept once, 1 removed. Translated again in this run: b.");
    assert.equal(jobSkipped({ t }, { skipped: [{ locale: "ar", code: "duplicate_keys_not_allowed" }] }),
      "Skipped ar: its translation file lists a text more than once, and changes to this project are not allowed. Press Allow Changes on [Setup > Project Settings](tab:projectSettings).");
  });

  it("says nothing for a job that skipped nothing or an older helper", () => {
    assert.equal(jobSkipped({ t }, { skipped: [] }), undefined);
    assert.equal(jobSkipped({ t }, {}), undefined);
  });
});

// Hardening (owner): the fix line of duplicate texts and its Undo must outlive the helper job, survive a failed
// one-language run, and the helper's line must not depend on where the language table is drawn.
describe("duplicate fixes stay on their rows", () => {
  const fixed = [{ file: "l10n/ar.json", locale: "ar", collapsed: [], removed: ["b"], backup_run: "duplicate-keys-1" }];
  /** The smallest tab context these helpers read: the project's facts, memory, words and one-click tokens. */
  function fakeCtx(open: JobRow[], ended: JobRow[], kept?: Map<string, unknown>, engines: unknown = null): TabContext {
    return {
      t, memory: {},
      check: (kind: string) => (kind === "flutter" ? { ok: true, data: { project: "demo" } } : kind === "engines" ? engines : null),
      oneClick: (key: string) => key, refresh: () => undefined, jobs: () => open, endedJobs: () => ended,
      ...(kept ? { kept: { get: (k: string) => kept.get(k), set: (k: string, v: unknown) => (v === undefined ? kept.delete(k) : kept.set(k, v)) } } : {}),
    } as unknown as TabContext;
  }
  const job = (state: string): JobRow => ({ job_id: "j-1", project: "demo", locales: ["ar"], state, fixed } as unknown as JobRow);
  const results = (ctx: TabContext) => (ctx.memory.results || {}) as Record<string, { line: string; level: string }>;

  it("shows a finished job's fix with Undo, once, across redraws", () => {
    const ctx = fakeCtx([], [job("done")]);
    placeJobFixes(ctx, jobsWithFixes(ctx));
    assert.match(results(ctx)["lang:ar"].line, /^Duplicates removed from l10n\/ar.json/);
    assert.ok(undoLine(ctx, "lang:ar")?.token);
    // A later draw does not place it again, so a newer line on the row is never replaced.
    tableRowLine(ctx, "ar", { level: "ok", line: "Newer." });
    placeJobFixes(ctx, jobsWithFixes(ctx));
    assert.equal(results(ctx)["lang:ar"].line, "Newer.");
  });

  it("keeps the fix and its Undo beside a one-language failure", () => {
    const ctx = fakeCtx([], []);
    tableRowLine(ctx, "ar", { level: "problem", line: "The run did not finish." });
    keepFixesWithFailure(ctx, [{ file: "l10n/ar.json", locale: "ar", kept: 0, removed: 1, names: ["b"], run: "duplicate-keys-1" }], "demo");
    const row = shownResult(ctx, "lang:ar");
    assert.equal(row?.level, "problem");
    assert.equal(row?.line, "The run did not finish. Duplicates removed from l10n/ar.json: 0 kept once, 1 removed. Translated again on the next run: b.");
    assert.ok(undoLine(ctx, "lang:ar")?.token);
  });

  it("says the next run translates the texts of a job that failed or stopped, and of such a run", () => {
    // Review finding 1 (helper job) and 6 (a run of the tab).
    const ctx = fakeCtx([], [job("failed")]);
    placeJobFixes(ctx, jobsWithFixes(ctx));
    assert.match(results(ctx)["lang:ar"].line, /Translated again on the next run: b\.$/);
    const done = fakeCtx([], [job("done")]);
    placeJobFixes(done, jobsWithFixes(done));
    assert.match(results(done)["lang:ar"].line, /Translated again in this run: b\.$/);
    assert.equal(fixWhen({ ok: true }), "this");
    assert.equal(fixWhen({ ok: false }), "next");
    assert.equal(fixWhen({ ok: true, reason: "cancel" }), "next");
  });

  it("does not bring back a closed or undone fix after a restart, and keeps only listed runs", () => {
    // Review findings 3 and 8: the done record is kept across restarts and pruned to runs the helper still lists.
    const kept = new Map<string, unknown>([["translate.jobFixesDone:demo", ["duplicate-keys-old"]]]);
    const ctx = fakeCtx([], [job("done")], kept);
    placeJobFixes(ctx, jobsWithFixes(ctx));
    assert.ok(undoLine(ctx, "lang:ar")?.token);
    // The person closes the line (its Undo goes with it); the next draw records the fix as done.
    clearUndo(ctx, "lang:ar");
    placeJobFixes(ctx, jobsWithFixes(ctx));
    assert.deepEqual(kept.get("translate.jobFixesDone:demo"), ["duplicate-keys-1"]);
    // A restart: fresh memory, same kept store. The fix is not placed again.
    const after = fakeCtx([], [job("done")], kept);
    placeJobFixes(after, jobsWithFixes(after));
    assert.equal(results(after)["lang:ar"], undefined);
    assert.equal(undoLine(after, "lang:ar"), null);
  });

  it("keeps the removal and its Undo when Ollama is back after a failed one-language run", () => {
    // Review finding 2: the "Ollama is running now" line replaced the removal sentence and dropped the Undo.
    const engines = { ok: true, at: "2026-12-07T12:00:00Z", startedAt: "2026-12-07T12:00:00Z", data: { ollama: { running: true } } };
    const ctx = fakeCtx([], [], undefined, engines);
    ctx.memory.results = { "lang:ar": { level: "problem", line: "Ollama is not running.", ollamaDown: { failedAt: "2026-12-07T11:00:00Z" } } };
    keepFixesWithFailure(ctx, [{ file: "l10n/ar.json", locale: "ar", kept: 0, removed: 1, names: ["b"], run: "duplicate-keys-1" }], "demo");
    const shown = shownResult(ctx, "lang:ar");
    assert.match(shown?.line || "", /^Ollama is running now\. .* Duplicates removed from l10n\/ar.json/);
    assert.ok((shown as { undo?: { token: string | null } } | null)?.undo?.token);
  });

  it("says one sentence per language and cause, by the language's name", () => {
    // Review findings 4 and 5.
    const names: Record<string, string> = { ar: "Arabic", de: "German" };
    const text = jobSkipped({ t }, {
      skipped: [{ locale: "ar", code: "duplicate_keys" }, { locale: "de", code: "file_unreadable" },
      { locale: "de", code: "file_unreadable" }]
    }, (l) => names[l]) || "";
    assert.equal(text, "Skipped Arabic: its translation file cannot be read. Press Finish on [Status](tab:status). "
      + "Skipped German: its translation file cannot be read. Correct it from the German row of the language table.");
  });

  it("names the row in the helper's line, with no position word", () => {
    for (const code of ["duplicate_keys", "file_unreadable"]) {
      const text = jobSkipped({ t }, { skipped: [{ locale: "ar", code }] }) || "";
      // A duplicate's fix is Finish; any other read error is corrected from the language's row.
      assert.match(text, code === "duplicate_keys" ? /Press Finish on \[Status\]/ : /the ar row of the language table/);
      // Use regex word-boundary escapes (\b) rather than literal 0x08 backspace control bytes.
      assert.doesNotMatch(text, /\b(below|above)\b/);
    }
  });
});

/** The holding check's document: `waiting` texts of German, or a file that cannot be read. */
function holdingDoc(waiting: number, error: { code: string; message: string; file: string } | null = null): unknown {
  return {
    schema: "holding.v1", project: "proj", file: "D:\\hub\\holding\\proj.sqlite3", counts: {},
    waiting: Array.from({ length: waiting }, (_, i) => ({ resource: "l10n/app_de.arb", key: `k${i}`, locale: "de" })), held: [], error
  };
}

describe("texts a stopped run left unsaved: the holding card", () => {
  it("shows no card while nothing waits", async () => {
    const r = await rig({ holding: () => holdingDoc(0) });
    r.scheduler.request("holding", "test");
    await flush(30);
    assert.equal(r.state().holding, null);
  });

  it("a waiting text is a warning with its fix: Save Them Now, which saves with a backup and offers Undo", async () => {
    const r = await rig({ holding: () => holdingDoc(3) });
    r.scheduler.request("holding", "test");
    await flush(30);
    const card = r.state().holding!;
    assert.equal(card.unsaved, 3);
    assert.ok(card.write, "the fix button is drawn with the warning");
    await r.message({ type: "confirm", tab: "translate", confirmId: card.write!.token });
    // The write is the tool's own `holding --write`, run for the project with the languages it will write.
    assert.deepEqual(r.spawn.last.args.slice(1), ["holding", "proj", "--write", "--json"]);
    r.spawn.last.child.out(JSON.stringify({
      schema: "holding.v1", project: "proj", outcomes: [{ outcome: "written" }, { outcome: "written" },
      { outcome: "parked" }], backup_run: "holding-20261204T000000Z-abcd1234", summary: "x"
    }));
    r.spawn.last.child.close(0);
    await flush(60);
    const undo = r.state().holding!.undo!;
    assert.match(undo.text, /2 texts saved\./);
    assert.match(undo.text, /1 text failed a check and is listed under \[Problems\]\(tab:problems\)\./);
    // Undo restores exactly that backup run.
    await r.message({ type: "confirm", tab: "translate", confirmId: undo.token! });
    assert.deepEqual(r.spawn.last.args.slice(1), ["restore", "proj", "--run", "holding-20261204T000000Z-abcd1234", "--apply", "--json"]);
  });

  it("a failed save says why in the same card and keeps the fix", async () => {
    const r = await rig({ holding: () => holdingDoc(1) });
    r.scheduler.request("holding", "test");
    await flush(30);
    await r.message({ type: "confirm", tab: "translate", confirmId: r.state().holding!.write!.token });
    r.spawn.last.child.err("Changes to this project are not approved yet.");
    r.spawn.last.child.close(2);
    await flush(60);
    const card = r.state().holding!;
    assert.equal(card.line?.tone, "bad");
    assert.ok(card.write, "the button stays so the save can be tried again");
  });

  it("an unreadable file is a problem with its fix: Set Aside and Start Fresh, which renames and writes no project file", async () => {
    const error = {
      code: "holding_damaged", message: "The file that holds translated texts until they are saved cannot be read: disk I/O error",
      file: "D:\\hub\\holding\\proj.sqlite3"
    };
    const r = await rig({ holding: () => holdingDoc(0, error) });
    r.scheduler.request("holding", "test");
    await flush(30);
    const card = r.state().holding!;
    assert.equal(card.unsaved, 0);
    assert.equal(card.damaged?.file, error.file);
    assert.ok(card.damaged?.aside);
    await r.message({ type: "confirm", tab: "translate", confirmId: card.damaged!.aside!.token });
    assert.deepEqual(r.spawn.last.args.slice(1), ["holding", "proj", "--set-aside", "--json"]);
    r.spawn.last.child.out(JSON.stringify({ schema: "holding.v1", project: "proj", moved_to: "D:\\hub\\holding\\proj.old.sqlite3", summary: "x" }));
    r.spawn.last.child.close(0);
    await flush(60);
    assert.match(r.state().holding!.line!.text, /kept as D:/);
  });

  it("a failed holding check is shown with its log and a way to look again", async () => {
    const r = await rig({ holding: () => { throw new Error("holding unreadable"); } });
    r.scheduler.request("holding", "test");
    await flush(30);
    assert.ok(r.state().holdingError);
  });
});

// Item 3 (language lists): the locales_registered notice puts its result and one Undo on the first added language's
// row, the button of the printed `restore --run` command.
describe("registered languages carry an Undo button", () => {
  const ctx = () => ({ t, memory: {}, check: () => null, oneClick: (key: string) => key, refresh: () => undefined }) as unknown as TabContext;

  it("reads the notice, says it on the row and offers Undo of the backup run", () => {
    const passes = registeredFromCauses([
      { code: "locales_registered", facts: { locales: "bg, el", locale: "bg", run: "locale-register-1" } },
      // A damaged notice without a language is never placed on a wrong row.
      { code: "locales_registered", facts: { locales: "fi" } }]);
    assert.deepEqual(passes, [{ locale: "bg", languages: "bg, el", run: "locale-register-1" }]);
    const c = ctx();
    placeRegistered(c, passes, "demo");
    assert.equal(((c.memory.results || {}) as Record<string, { line: string }>)["lang:bg"].line,
      "Added bg, el to the project's own language lists before translating.");
    assert.ok(undoLine(c, "lang:bg")?.token);
    assert.equal(offeredRun(c, "lang:bg"), "locale-register-1");
  });

  it("places a finished helper job's registration with Undo, once, across redraws", () => {
    const rows = [{ files: [{ file: "a.py", added: ["bg", "el"] }], added: ["bg", "el"], backup_run: "locale-register-2" }];
    assert.deepEqual(registeredFromRows(rows), [{ locale: "bg", languages: "bg, el", run: "locale-register-2" }]);
    assert.deepEqual(registeredFromRows([{ added: [] }, null]), []);
    const c = {
      t, memory: {}, check: (k: string) => (k === "flutter" ? { ok: true, data: { project: "demo" } } : null),
      oneClick: (key: string) => key, refresh: () => undefined, endedJobs: () => [], jobs: () => []
    } as unknown as TabContext;
    const jobs = [{ project: "demo", state: "done", registered: rows }];
    placeJobFixes(c, jobs);
    assert.equal(offeredRun(c, "lang:bg"), "locale-register-2");
    clearUndo(c, "lang:bg");
    placeJobFixes(c, jobs);
    assert.equal(offeredRun(c, "lang:bg"), null);
  });

  it("says a left-out language in plain words with the button that fixes it, never a settings file to edit", () => {
    const skipped = ["de", "pt-BR"].map((locale) => ({ locale, code: "locale_not_registered", file: "app/build.gradle" }));
    const many = jobSkipped({ t }, { skipped }) ?? "";
    assert.equal(many, "2 languages are not translated yet (de, pt-BR), because the tool cannot add them to the language list in app/build.gradle. Press Fix and Translate.");
    assert.doesNotMatch(many, /locale_lists|config\.yaml/);
    assert.match(jobSkipped({ t }, { skipped: skipped.slice(0, 1) }, undefined, false) ?? "", /^de is not translated yet.*Open that project in VS Code/);
  });

  it("shows the line only when the pass kept no Undo record", () => {
    const c = ctx();
    placeRegistered(c, registeredFromCauses([{ code: "locales_registered", facts: { locales: "bg", locale: "bg" } }]), "demo");
    assert.equal(undoLine(c, "lang:bg"), null);
  });
});

describe("regional English found on disk: Set Up This Folder", () => {
  /** Regional files in a folder no file set reads, invented names; the project has no regional language yet. */
  const loose = () => facts([["de", "missing", 1]], {
    regional: {
      locales: [], writes: 0, create: [], changes: [], errors: 0,
      found: [{ locale: "en-GB", folder: "assets/words", covered: false }, { locale: "en-AU", folder: "assets/words", covered: false }]
    }
  });

  it("shows one Set Up This Folder per folder, with a link to the folder", async () => {
    const r = await rig({ facts: loose });
    const found = r.state().regional!;
    assert.deepEqual(found.found!.map((f) => f.folder), ["assets/words", "assets/words"]);
    assert.deepEqual(Object.keys(found.folderRefs!), ["assets/words"]);
  });

  it("words each folder's preview for the card: the lines and the pinned sets, or why there is none", async () => {
    const r = await rig({
      facts: () => facts([["de", "missing", 1]], {
        regional: {
          locales: [], writes: 0, create: [], changes: [], errors: 0,
          found: [{ locale: "en-GB", folder: "assets/words", covered: false }, { locale: "en-AU", folder: "gone", covered: false },
          { locale: "en-CA", folder: "slow", covered: false }],
          previews: {
            "assets/words": { state: "ok", lines: ["+ locales: \"en-GB\""], pinned: [{ name: "app", locales: ["de", "pt-BR"] }] },
            gone: { state: "refused", lines: [], pinned: [] }, slow: { state: "failed", lines: [], pinned: [], log: "D:/r/x.log" },
            skip: { state: "skipped", lines: [], pinned: [] }, bad: { state: "refused", lines: [], pinned: [], reason: "projconf.refused.unreadable" }
          }
        }
      })
    });
    const p = r.state().regional!.folderPreviews!;
    assert.deepEqual(p["assets/words"].lines, ["+ locales: \"en-GB\""]);
    assert.match(p["assets/words"].pinned, /keep the languages they have now.*app \(de, pt-BR\)/);
    assert.equal(p["assets/words"].note, undefined);
    assert.match(p.gone.note!, /^No file set can be made.*Refresh.*Languages/);
    // A failed dry run: plain words, no command output, and the log is linked.
    assert.match(p.slow.note!, /did not finish.*log.*Refresh/);
    assert.ok(!/exit/.test(p.slow.note!));
    assert.ok(p.slow.logRef);
    // Past the limit: says how many are previewed and how to reach this one.
    assert.match(p.skip.note!, /Only the first 4 folders.*Refresh/);
    // An unreadable settings copy gets its own cause and fix, not the folder's.
    assert.match(p.bad.note!, /cannot be read.*repair/);
  });

  it("changes the settings in one command, saves, and offers one Undo for both backups", async () => {
    const r = await rig({ facts: loose });
    const done = r.op("regionalSetUpFolder", { folder: "assets/words" });
    await flush(30);
    assert.deepEqual(r.spawn.last.args.slice(1), ["projconf", FOLDER, "change", "--op", "add-folder-set", "--value", "assets/words", "--json"]);
    r.spawn.last.child.out(JSON.stringify({
      schema: "project-config-change.v1", applied: true, op: "add-folder-set", value: "assets/words",
      refused: [], needs_save: true, backup_run: "projconf-change-1", view: {}
    }));
    r.spawn.last.child.close(0);
    await flush(30);
    assert.deepEqual(r.spawn.last.args.slice(1), ["projconf", FOLDER, "save", "--apply", "--json"]);
    r.spawn.last.child.out(JSON.stringify({ schema: "project-config-save.v1", diff: [], written: "c", refused: [], backup_run: "projconf-save-2" }));
    r.spawn.last.child.close(0);
    await done;
    await flush(30);
    const state = r.state();
    assert.match(state.regional!.foundNote!.line, /Set up the folder assets\/words and added .*English \(UK\).*Regional English now follows/);
    assert.equal(state.regional!.foundNote!.level, "ok");
    // One Undo: the save is taken back first, then the change it saved.
    assert.ok(state.regionalUndo, "the card offers Undo");
  });

  it("a refusal says what failed and what to do in the card, and offers no Undo", async () => {
    const r = await rig({ facts: loose });
    const done = r.op("regionalSetUpFolder", { folder: "assets/words" });
    await flush(30);
    r.spawn.last.child.out(JSON.stringify({
      schema: "project-config-change.v1", applied: false, op: "add-folder-set", value: "x",
      refused: [{ reason_key: "projconf.refused.invalid_value", reason: "That value is not valid." }], view: {}
    }));
    r.spawn.last.child.close(1);
    await done;
    await flush(30);
    const note = r.state().regional!.foundNote!;
    assert.equal(note.level, "problem");
    assert.match(note.line, /could not be set up.*Open \[Languages\]/);
    assert.equal(r.state().regionalUndo ?? null, null);
  });

  it("a stale click for a folder the tool did not report runs nothing", async () => {
    const r = await rig({ facts: loose });
    const before = r.spawn.calls.length;
    await r.op("regionalSetUpFolder", { folder: "not/reported" });
    await flush(30);
    assert.equal(r.spawn.calls.length, before);
    assert.equal(r.state().regional!.foundNote!.level, "problem");
  });
});
