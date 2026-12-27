/*
 * Drift guard for the steps a check kind declares (`ctx.step?.({ id, index, total })`).
 *
 * Why: a kind that runs several commands announces each one so the header can say which is slow. The total is a
 * literal in the kind, so adding a command without touching the declarations left a header that lies ("3 of 3" while
 * a fourth command ran). Nothing failed. This guard fails when the commands a kind runs and its declared steps differ.
 *
 * How it works, per kind with steps:
 *  1. Runtime (generic): each kind runs under a fake `ctx.cli` that records every command and a recording `ctx.step`.
 *     Several scenarios drive every optional ("only when asked") branch. Per run the guard checks that indexes are within
 *     1..total, strictly ascending, ids unique, one total, and that no command runs before the first declaration.
 *     Across the scenarios, the distinct slots announced must be exactly 1..total, so a total that is too large (a
 *     slot nothing announces) or too small (an index above it) fails. The first words of the commands issued inside
 *     each step are pinned, so a new command in a step with a different head fails until the step list is revisited.
 *  2. Source level (fallback for branches no scenario can reach, and for the call-site count): the kind's .ts text is
 *     read. The number of step declarations must equal the declared total, their ids/indexes must match the runtime
 *     ones, and the count of `.cli(` call sites is pinned, so a command added in an unreachable branch also fails.
 *
 * Kinds deliberately without steps sit in an explicit allow-list with the reason and a pinned call-site count. A kind
 * file that is in neither list fails, so a new multi-command kind cannot ship without steps or a stated reason.
 *
 * Isolation (repo rule 2): every CLI answer is a stub; no process starts and nothing is read from a project.
 */
import * as assert from "node:assert/strict";
import * as fs from "fs";
import * as path from "path";
import { describe, it } from "node:test";

import { runAfterRun } from "../../src/checks/kinds/afterRun";
import { runBrands } from "../../src/checks/kinds/brands";
import { runEngines } from "../../src/checks/kinds/engines";
import { runTranslateFacts } from "../../src/checks/kinds/flutter";
import { runHandover } from "../../src/checks/kinds/handover";
import { runHistory } from "../../src/checks/kinds/history";
import { runPc } from "../../src/checks/kinds/pc";
import { runProjconf } from "../../src/checks/kinds/projconf";
import { runReports } from "../../src/checks/kinds/reports";
import { kind as reviewAll } from "../../src/checks/kinds/reviewAll";
import { runSettings } from "../../src/checks/kinds/settings";
import { runSite } from "../../src/checks/kinds/site";
import { CheckContext, CliResult } from "../../src/checks/types";
import { FIXTURES } from "./helpers";

/** One stub CLI answer. */
function reply(json: unknown = null, code = 0): CliResult {
  return { code, stdout: "", stderr: "", json, reason: "exit" };
}

/** A declared step, and one command issued while it was the current step (null: before any declaration). */
interface Declared { id: string; index: number; total: number }
interface Issued { step: string | null; head: string }

/** What one scenario run recorded. */
interface Recorded { steps: Declared[]; issued: Issued[] }

/** One way to drive a kind: the answers its commands get, extra context members, and the function that runs it. */
interface Scenario {
  name: string;
  answers: (args: string[]) => CliResult;
  extra?: Record<string, unknown>;
  run: (ctx: CheckContext) => Promise<unknown>;
}

/** Run one scenario with a recording context. A kind that throws after declaring (a failed first command) still counts. */
async function drive(s: Scenario): Promise<Recorded> {
  const steps: Declared[] = [];
  const issued: Issued[] = [];
  let current: string | null = null;
  const ctx = { project: { name: "my_app", folder: path.resolve("my_app") }, repo: path.resolve("tool"), python: ["py"],
    data: path.resolve("data"), exists: () => false, progress: () => undefined,
    step: (d: Declared) => { steps.push(d); current = d.id; },
    cli: async (args: string[]) => { issued.push({ step: current, head: args[0] }); return s.answers(args); },
    ...s.extra } as unknown as CheckContext;
  try {
    await s.run(ctx);
  } catch {
    // A kind may fail on a stub answer; what it declared and ran before failing is still what the guard checks.
  }
  return { steps, issued };
}

/** A kind with steps: its source file, scenarios that together reach every branch, and pinned facts. */
interface Spec {
  file: string;
  total: number;
  /** The first word of each command the step may issue (sorted), so a new kind of command in a step fails. */
  heads: Record<string, string[]>;
  /** The number of `.cli(` call sites in the file's code (comments excluded). */
  sites: number;
  scenarios: Scenario[];
}

const engineDoc = JSON.parse(fs.readFileSync(path.join(FIXTURES, "screens", "engines", "current", "checks", "engines.json"), "utf8")).cli;
const isStatus = (a: string[]) => a[0] === "engines" && a[1] === "status";
const variantsDoc = { schema: "variants-dry.v1", varieties: { locales: [{ locale: "en-GB" }] },
  found_on_disk: [{ locale: "en-GB", folder: "lib/l10n", covered: false }] };

const SPECS: Spec[] = [
  { file: "history.ts", total: 2, sites: 2, heads: { progress_history: ["status"], bad_translations: ["bad_translations"] },
    scenarios: [{ name: "both reads", answers: (a) => (a[0] === "status" ? reply({ schema: "progress-view.v1", projects: [] }) : reply()),
      run: runHistory }] },
  { file: "reviewAll.ts", total: 2, sites: 2, heads: { review_all_levels: ["levels"], review_all_stricter: ["levels"] },
    scenarios: [
      { name: "levels read, then stricter", answers: (a) => (a[0] === "levels" ? reply({ counts: {}, strings: [] }) : reply()),
        run: (ctx) => reviewAll.run(ctx) },
    ] },
  { file: "reports.ts", total: 5, sites: 8,
    heads: { reports_guard: ["guard"], reports_publish: [], reports_merge: [], reports_readme: ["coverage_report"], reports_gate: [] },
    scenarios: [{ name: "all groups", answers: () => reply(),
      run: (ctx) => runReports(ctx, { list: () => [], head: () => "", isProtected: () => false }) }] },
  { file: "pc.ts", total: 5, sites: 5, heads: { pc_profile: ["pc_profile"], pc_live: ["pc_profile"], pc_setup: ["setup"],
    pc_helper: ["daemon"], pc_signals: ["daemon"] },
    scenarios: [{ name: "all five", answers: (a) => (a[0] === "pc_profile" && a[1] === "--write" ? reply({ profile: {} }) : reply()), run: runPc }] },
  { file: "settings.ts", total: 3, sites: 3, heads: { settings_show: ["settings"], settings_history: ["settings"], settings_projects: ["projects"] },
    scenarios: [{ name: "all three", answers: (a) => (a[1] === "show" ? reply({ schema: "settings.v1", shared: {} }) : reply()), run: runSettings }] },
  { file: "site.ts", total: 2, sites: 2, heads: { site_status: ["site"], site_scope: ["site"] },
    scenarios: [{ name: "status then scope",
      answers: (a) => (a[2] === "status" ? reply({ schema: "site.v1", action: "status", catalogs: [], gate: [] }) : reply()), run: runSite }] },
  { file: "engines.ts", total: 4, sites: 4,
    heads: { engines_status: ["engines"], engines_online: ["engines"], engines_old: ["engines"], engines_llama: ["llamacpp"] },
    scenarios: [
      { name: "online off, no rollback", answers: (a) => (isStatus(a) ? reply(engineDoc) : reply()),
        extra: { option: () => false, setting: () => undefined }, run: runEngines },
      { name: "online on, rollback available",
        answers: (a) => (isStatus(a) ? reply({ ...engineDoc, rollback: { available: true } }) : reply()),
        extra: { option: () => true, setting: () => undefined }, run: runEngines },
    ] },
  { file: "flutter.ts", total: 4, sites: 5,
    heads: { flutter_plan: ["run"], flutter_regional: ["projconf", "variants"], flutter_varieties: ["variety_preview"], flutter_manifest: ["manifest"] },
    scenarios: [
      { name: "plain project", answers: () => reply(), run: (ctx) => runTranslateFacts(ctx, () => null) },
      { name: "Flutter project with regional varieties",
        answers: (a) => (a[0] === "variants" ? reply(variantsDoc) : reply()), extra: { exists: () => true },
        run: (ctx) => runTranslateFacts(ctx, () => null) },
    ] },
  { file: "afterRun.ts", total: 3, sites: 3,
    heads: { after_run_list: ["after_run"], after_run_presets: ["after_run"], after_run_interpreters: ["after_run"] },
    scenarios: [
      { name: "command-only project", answers: (a) => (a[2] === "list" ? reply({ schema: "after-run-steps.v1", steps: [] }) : reply()), run: runAfterRun },
      { name: "project with a script", answers: (a) => (a[2] === "list" ? reply({ schema: "after-run-steps.v1", steps: [{ kind: "script" }] }) : reply()),
        run: runAfterRun },
    ] },
  { file: "brands.ts", total: 2, sites: 2, heads: { brands_list: ["brands"], brands_suggest: ["brands"] },
    scenarios: [{ name: "list then suggestions",
      answers: (a) => (a[1] === "list" ? reply({ schema: "brand-list-view.v1", shipped: [], effective: [] }) : reply()), run: runBrands }] },
  { file: "handover.ts", total: 2, sites: 2, heads: { handover_plan: ["handover"], handover_list: ["handover"] },
    scenarios: [{ name: "plan then saved briefs",
      answers: (a) => (a[2] === "plan" ? reply({ schema: "handover-plan.v1", briefs: [] }) : reply()), run: runHandover }] },
  { file: "projconf.ts", total: 2, sites: 2, heads: { projconf_show: ["projconf"], projconf_save: ["projconf"] },
    scenarios: [
      { name: "settings held by the tool", answers: (a) => (a[2] === "show" ? reply({ detected: {}, config: {}, saved: { in_hub: true } }) : reply()),
        run: runProjconf },
      { name: "settings only in the project", answers: (a) => (a[2] === "show" ? reply({ detected: {}, config: {}, saved: { in_hub: false } }) : reply()),
        run: runProjconf },
    ] },
];

/** Kind files that declare no steps on purpose; `sites` is pinned so a new command there forces a second look. */
const WITHOUT_STEPS: Record<string, { sites: number; why: string }> = {
  "appFiles.ts": { sites: 1, why: "one command" },
  "failed.ts": { sites: 1, why: "one command" },
  "holding.ts": { sites: 1, why: "one command" },
  "issues.ts": { sites: 1, why: "one command" },
  "keys.ts": { sites: 1, why: "one command" },
  "project.ts": { sites: 1, why: "one command" },
  "readiness.ts": { sites: 1, why: "one command" },
  "git.ts": { sites: 0, why: "reads the repository directly, no tool command" },
  "prereq.ts": { sites: 0, why: "probes the PC directly, no tool command" },
  "index.ts": { sites: 0, why: "the kind registry, runs nothing" },
  "review.ts": { sites: 8, why: "its eight commands run at the same time and report through one merged progress line, so no order exists to number" },
  "bench.ts": { sites: 3, why: "the count of commands depends on the runs found on disk (one per run), so no fixed total exists; each command prints its own progress line" },
  "status.ts": { sites: 1, why: "one command" },
  "repairs.ts": { sites: 2, why: "each command prints its own progress lines through the scheduler (contract C-A), which the header already shows" },
};

const KINDS_DIR = path.resolve(__dirname, "..", "..", "..", "src", "checks", "kinds");

/** The code of a kind file with comment-only lines removed, so a mention of `.cli(` in prose is not counted. */
function codeOf(file: string): string {
  return fs.readFileSync(path.join(KINDS_DIR, file), "utf8").split(/\r?\n/)
    .filter((l) => !/^\s*(\/\/|\*|\/\*)/.test(l)).join("\n");
}

const sitesOf = (file: string): number => (codeOf(file).match(/\.cli\(/g) || []).length;

describe("declared steps match the commands each kind runs", () => {
  for (const spec of SPECS) {
    describe(spec.file, () => {
      it("every run is numbered up from 1 within one total, with each command inside a declared step", async () => {
        for (const scenario of spec.scenarios) {
          const { steps, issued } = await drive(scenario);
          const where = `${spec.file} / ${scenario.name}`;
          assert.ok(steps.length > 0, `${where}: no step declared`);
          // (a) one total, equal to the pinned one, and every index inside 1..total.
          assert.ok(steps.every((s) => s.total === spec.total), `${where}: total differs from ${spec.total}`);
          assert.ok(steps.every((s) => s.index >= 1 && s.index <= spec.total), `${where}: an index is outside 1..${spec.total}`);
          // (b) ascending and unique: an equal or lower index would show the header going backwards.
          assert.ok(steps.every((s, i) => i === 0 || s.index > steps[i - 1].index), `${where}: indexes are not strictly ascending`);
          assert.equal(new Set(steps.map((s) => s.id)).size, steps.length, `${where}: a step id is declared twice`);
          // (d) a command before the first declaration, or after none, would run with the header naming nothing.
          assert.ok(issued.length > 0, `${where}: ran no command`);
          assert.ok(issued.every((c) => c.step !== null), `${where}: a command ran before any step was declared`);
        }
      });

      it("the slots announced across all scenarios are exactly 1..total, and each command head is the pinned one", async () => {
        const slots = new Map<number, string>();
        const heads = new Map<string, Set<string>>();
        for (const scenario of spec.scenarios) {
          const { steps, issued } = await drive(scenario);
          for (const s of steps) {
            // The same id always sits at the same index, or a renumbering was half done.
            assert.equal(slots.get(s.index) ?? s.id, s.id, `${spec.file}: index ${s.index} is announced by two ids`);
            slots.set(s.index, s.id);
            heads.set(s.id, heads.get(s.id) ?? new Set());
          }
          for (const c of issued) {
            heads.get(c.step!)!.add(c.head);
          }
        }
        // (c) a total larger than the slots announced leaves a gap nothing fills; a smaller one is caught by (a).
        assert.deepEqual([...slots.keys()].sort((a, b) => a - b), Array.from({ length: spec.total }, (_, i) => i + 1),
          `${spec.file}: the slots the scenarios announce are not 1..${spec.total}`);
        // (d) the commands inside each step: a different first word means a command was added or swapped.
        for (const [id, expected] of Object.entries(spec.heads)) {
          const seen = [...(heads.get(id) ?? [])].sort();
          // An empty pin means the step's commands are built by helper functions; only the count of slots is pinned.
          if (expected.length) {
            assert.deepEqual(seen, [...expected].sort(), `${spec.file}: step ${id} runs different commands`);
          }
        }
        assert.deepEqual([...heads.keys()].sort(), Object.keys(spec.heads).sort(), `${spec.file}: the declared ids changed`);
      });

      it("source level: the declarations in the file equal the total, match the runtime ids, and no command site was added", () => {
        // Fallback for branches the scenarios cannot reach: the text of the kind itself.
        const code = codeOf(spec.file);
        const declared = [...code.matchAll(/step\?\.\(\{ id: "([a-z_]+)", index: (\d+), total: (\d+) \}\)/g)]
          .map((m) => ({ id: m[1], index: Number(m[2]), total: Number(m[3]) }));
        assert.equal(declared.length, spec.total, `${spec.file}: ${declared.length} declarations for a total of ${spec.total}`);
        assert.ok(declared.every((d) => d.total === spec.total), `${spec.file}: a declaration carries another total`);
        assert.deepEqual(declared.map((d) => d.id).sort(), Object.keys(spec.heads).sort(), `${spec.file}: ids in the source differ`);
        assert.deepEqual(declared.map((d) => d.index).sort((a, b) => a - b), Array.from({ length: spec.total }, (_, i) => i + 1));
        assert.equal(sitesOf(spec.file), spec.sites, `${spec.file}: the number of .cli( call sites changed; declare a step for the new command`);
      });
    });
  }

  it("every kind file has steps or a stated reason for none, so a new multi-command kind cannot skip both", () => {
    const files = fs.readdirSync(KINDS_DIR).filter((f) => f.endsWith(".ts"));
    const known = new Set([...SPECS.map((s) => s.file), ...Object.keys(WITHOUT_STEPS)]);
    // reviewAll.ts is a Spec; every other file must be named in one list.
    assert.deepEqual(files.filter((f) => !known.has(f)), [], "a kind file is neither stepped nor allow-listed");
    assert.deepEqual([...known].filter((f) => !files.includes(f)), [], "a listed kind file no longer exists");
  });

  for (const [file, entry] of Object.entries(WITHOUT_STEPS)) {
    it(`${file} stays without steps: ${entry.why}`, () => {
      const code = codeOf(file);
      assert.ok(!/step\?\.\(/.test(code), `${file} declares steps now; move it to SPECS`);
      // A command added here may make the kind multi-command; the pinned count forces that to be decided.
      assert.equal(sitesOf(file), entry.sites, `${file}: the number of .cli( call sites changed; declare steps or update the reason`);
    });
  }
});
