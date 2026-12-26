/*
 * Translate > Status, the Finish button (tabs/statusFinish.ts): the nine steps on one click, the commit of only what
 * Finish wrote, a failed step that the next click continues from, the saved step after a reload, and Import Answers.
 *
 * Isolation: every run of the tool is faked (no model is ever started); Git works in a temporary repository and the
 * saved step goes to a temporary data folder, both removed after.
 */
import * as assert from "node:assert/strict";
import * as fs from "fs";
import * as path from "path";
import { after, describe, it } from "node:test";

import { RunOutcome, RunRequest } from "../../src/screens/runService";
import { TabContext } from "../../src/screens/tab";
import { controller as status } from "../../src/screens/tabs/status";
import { finishView } from "../../src/screens/tabs/statusFinish";
import { failedHooks } from "../../src/screens/tabs/problemsFailed";
import { fixAllFiles } from "../../src/screens/tabs/problemsFixAll";
import { problemsFiles } from "../../src/screens/tabs/problems";
import { ProjectCheck } from "../../src/checks/types";
import { RESOURCES, cleanRepos, git, run, tempDir, tempRepo, write } from "./finishRepo";
import { fixture, rig } from "./problemsFixtures";

// The selection and answer files are faked, so no test writes outside its own temporary folders.
problemsFiles.writeTemp = () => "SELECT.json";
problemsFiles.removeTemp = () => undefined;
fixAllFiles.writeTemp = () => "ALL.json";
fixAllFiles.removeTemp = () => undefined;
failedHooks.writeTemp = () => "ANSWERS.json";
failedHooks.paste = async () => "{\"overrides\": []}";

after(cleanRepos);

type Answer = (req: RunRequest) => Partial<RunOutcome>;

/** The command a run carries, in one word or two. */
const verb = (args: string[]): string => args[0] === "redo" ? `redo ${args[1]}`
  : args[0] === "run" && args.includes("--dry-run") ? "count" : args[0];

/** A temporary project with a person's own uncommitted edit, and a Status context whose tool runs are faked. */
async function finishRig(on: Record<string, Answer> = {}) {
  const folder = await tempRepo();
  const data = tempDir("finish-data-");
  // The person's edit, there before Finish: never Finish's to commit.
  write(folder, "lib/l10n/app_fr.arb", "{\"hello\": \"Salut\"}\n");
  const health = fixture<ProjectCheck>("project-check.ok.json");
  health.project = { ...health.project, name: "my_app", registered: true };
  // The plan lists one missing German text until the translation run has written it.
  let translated = false;
  const answers: Record<string, Answer> = {
    health: () => ({ json: health }),
    projconf: () => ({ code: 0, json: { detected: { locales: [], resources: RESOURCES }, config: { locales: ["de", "fr"], resources: [] },
      saved: {}, names: {} } }),
    variants: () => ({ json: { schema: "variants-run.v1", backup_run: "variants-1" } }),
    repair: () => ({ json: fixture("repair-apply.ok.json") }),
    plural_forms: () => ({ json: { schema: "plural-forms-apply.v1", texts: 0, files: [], failed: [], refused: null, backup: null, backup_run: null } }),
    duplicate_keys: () => ({ json: { schema: "duplicate-keys.v1", refused: null, backup_run: "dup-1" } }),
    after_run: () => ({ json: { schema: "after-run-result.v1", runs: [], refused: [], skipped: [] } }),
    count: () => ({ json: { schema: "run-dry.v1", held_total: 0,
      by_locale: translated ? {} : { de: { missing: 1, changed: 0, broken: 0, model: "m" } } } }),
    run: (req) => {
      translated = true;
      write(folder, "lib/l10n/app_de.arb", "{\"hello\": \"Hallo\"}\n");
      req.onState?.({ id: "run-t", phase: "running", done: 1, total: 1, parts: ["run-t"] } as never);
      return {};
    },
    failed_report: () => ({ json: { schema: "finish-left.v1", items: 2, ai: path.join(data, "ai.md"), report: path.join(data, "p.md") } }),
    import_overrides: () => {
      write(folder, "lib/l10n/app_de.arb", "{\"hello\": \"Guten Tag\"}\n");
      return { json: { schema: "import.v1", counts: { apply: 1 }, problems: [] } };
    },
    ...on };
  const r = rig({ outcome: (req) => answers[verb(req.args)]?.(req) ?? {} });
  let clicked = false;
  let pending: unknown = null;
  let only: string | undefined;
  /** A context over the rig's, with the temporary project; a new one stands for a reloaded window. */
  const context = (): TabContext => {
    const ctx = Object.create(r.ctx) as TabContext;
    const memory: Record<string, unknown> = {};
    for (const [key, value] of Object.entries({ tab: "status", project: { name: "my_app", folder }, memory,
      logPlaces: () => ({ data, legacy: [] }), git: { run, openChange: async () => true } })) {
      Object.defineProperty(ctx, key, { value, enumerable: true });
    }
    Object.defineProperty(ctx, "clicked", { get: () => clicked });
    Object.defineProperty(ctx, "confirmData", { value: () => (clicked ? pending : null) });
    return ctx;
  };
  let ctx = context();
  return {
    folder, data, runs: r.runs,
    get ctx() { return ctx; },
    reload() { ctx = context(); },
    /** The language the next click's button is for, as a link from another screen sets it. */
    click(locale?: string) { only = locale; },
    async finish(): Promise<void> {
      clicked = true;
      pending = { kind: "finish", name: "my_app", ...(only ? { locale: only } : {}) };
      try {
        await status.confirm!("tok", ctx);
      } finally {
        clicked = false;
      }
    },
    view: () => finishView(ctx, "my_app", true),
    verbs: () => r.runs.map((x) => verb(x.args)),
    saved: () => JSON.parse(fs.readFileSync(path.join(data, "finish", "my_app.json"), "utf8")) as { next: number },
  };
}

/** The files of the newest commit. */
const committed = (folder: string): Promise<string> => git(folder, "show", "--name-only", "--format=", "HEAD");

describe("Status > Finish", () => {
  it("works through every step on one click and commits only what it wrote", async () => {
    const f = await finishRig();
    await f.finish();
    const view = f.view();
    assert.equal(view.status, "done", view.why ?? "");
    assert.equal(await committed(f.folder), "lib/l10n/app_de.arb");
    // The person's edit stays as it was, and the row says so.
    assert.match(await git(f.folder, "status", "--porcelain"), /app_fr\.arb/);
    assert.deepEqual([view.committed, view.uncommitted, view.left, view.canCopy], [1, 1, 2, true]);
    const verbs = f.verbs();
    for (const [first, then] of [["health", "variants"], ["variants", "repair"], ["repair", "run"], ["run", "failed_report"]]) {
      assert.ok(verbs.indexOf(first) >= 0 && verbs.indexOf(first) < verbs.indexOf(then), `${first} before ${then}`);
    }
    // Only the model runs carry the owner's go-ahead.
    assert.ok(f.runs.filter((x) => x.ownerGo).every((x) => ["run", "redo run"].includes(verb(x.args))));
    assert.ok(f.runs.some((x) => x.ownerGo));
    assert.equal(f.saved().next, 10);
    assert.deepEqual(f.runs.find((x) => verb(x.args) === "failed_report")!.args, ["failed_report", "my_app", "--left", "--json"]);
  });

  it("shows a failed step with why, keeps it over a reload and continues from it", async () => {
    let down = true;
    const f = await finishRig({ run: (req) => (down ? { ok: false, code: 1, message: "Ollama is not running." }
      : (write(req.args[1] === "my_app" ? f.folder : f.folder, "lib/l10n/app_de.arb", "{\"hello\": \"Hallo\"}\n"), {})) });
    await f.finish();
    assert.deepEqual([f.view().status, f.view().step, f.view().why], ["failed", 4, "Ollama is not running."]);
    assert.equal(await git(f.folder, "log", "--format=%s"), "start");
    // A reload keeps the step: it comes from the data folder, not memory.
    f.reload();
    assert.deepEqual([f.view().status, f.view().step], ["failed", 4]);
    assert.ok(f.view().token);
    down = false;
    const before = f.runs.length;
    await f.finish();
    assert.equal(f.view().status, "done", f.view().why ?? "");
    // Regional English was done already and is not made again.
    assert.ok(!f.runs.slice(before).some((x) => verb(x.args) === "variants"));
    assert.equal(await committed(f.folder), "lib/l10n/app_de.arb");
  });

  it("imports answers, then fixes, checks and commits again with no model", async () => {
    const f = await finishRig();
    await f.finish();
    const before = f.runs.length;
    await status.handle("finishImport", { name: "my_app" }, f.ctx);
    const after = f.runs.slice(before);
    assert.ok(after.some((x) => verb(x.args) === "import_overrides"));
    assert.ok(after.every((x) => !x.ownerGo), "no model run");
    assert.equal(await committed(f.folder), "lib/l10n/app_de.arb");
    assert.match(await git(f.folder, "show", "HEAD:lib/l10n/app_de.arb"), /Guten Tag/);
    assert.match(f.view().note!.text, /Imported/);
  });
});

/** Each bulk button that was removed (plan section 3), with the run of one Finish click that does its work. */
describe("Status > Finish does the removed buttons' work", () => {
  /** Run one click over a project whose count names a file with a duplicate and, optionally, one language. */
  async function clicked(locale?: string) {
    let counted = 0;
    const f = await finishRig({ count: () => ({ json: { schema: "run-dry.v1", held_total: 0,
      by_locale: counted++ < 2 ? { de: { missing: 1, changed: 0, broken: 0, model: "m" } } : {},
      unreadable: [{ code: "duplicate_keys", file: "lib/l10n/app_fr.arb", locale: "fr" }] } }) });
    f.click(locale);
    await f.finish();
    return { f, args: f.runs.map((x) => x.args), verbs: f.verbs() };
  }

  it("Remove Duplicate Texts: step 3 removes them from the file the count names, with Undo", async () => {
    const { args } = await clicked();
    assert.deepEqual(args.find((a) => a[0] === "duplicate_keys"),
      ["duplicate_keys", "my_app", "--file", "lib/l10n/app_fr.arb", "--apply", "--json"]);
  });

  it("Fix Plural Texts: step 3 runs the plural fix before the model", async () => {
    const { args, verbs } = await clicked();
    assert.deepEqual(args.find((a) => a[0] === "plural_forms"), ["plural_forms", "--apply", "--json", "--", "my_app"]);
    assert.ok(verbs.indexOf("plural_forms") < verbs.indexOf("run"));
  });

  it("Fix N Problems, Fix Texts by Rule, cause Fix and Remove Bad Translations: step 3 runs Problems' rule fixes", async () => {
    const { verbs } = await clicked();
    assert.ok(verbs.includes("repair"));
  });

  it("Fix All and Translate: the missing texts go to the model in the same click", async () => {
    const { f, verbs } = await clicked();
    assert.ok(verbs.includes("run") && f.runs.some((x) => x.ownerGo));
  });

  it("Queue for Next Run and the Repairs card's Retranslate: step 5 sends the broken texts to the model again", async () => {
    const { f, verbs } = await clicked();
    assert.ok(verbs.includes("redo run"), verbs.join(", "));
    assert.ok(f.runs.find((x) => verb(x.args) === "redo run")!.ownerGo);
  });

  it("Fix This Language and the language row's fix: every step is narrowed to that language", async () => {
    const { f, args } = await clicked("de");
    const one = (verbName: string): string[] => args.find((a) => verb(a) === verbName)!;
    assert.ok(one("variants").join(" ").includes("--locale de"));
    assert.ok(one("plural_forms").join(" ").includes("--locale de"));
    assert.ok(one("run").join(" ").includes("--locale de"));
    assert.deepEqual(one("failed_report"), ["failed_report", "my_app", "--left", "--locale", "de", "--json"]);
    assert.equal((f.saved() as { locale?: string }).locale, "de");
  });
});

