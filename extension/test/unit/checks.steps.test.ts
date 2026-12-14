/*
 * Steps declared by the check kinds that run several commands one after the other (reports, pc, settings, site,
 * engines, flutter): each declares `ctx.step` before its command, with a total that never changes during a run, and
 * every declared id has plain words for the header.
 *
 * Isolation (repo rule 2): every CLI answer is a stub; no process starts and nothing is read from a project.
 */
import * as assert from "node:assert/strict";
import * as fs from "fs";
import * as path from "path";
import { describe, it } from "node:test";

import { stepName } from "../../src/activity";
import { runEngines } from "../../src/checks/kinds/engines";
import { runTranslateFacts } from "../../src/checks/kinds/flutter";
import { runPc } from "../../src/checks/kinds/pc";
import { runReports } from "../../src/checks/kinds/reports";
import { runSettings } from "../../src/checks/kinds/settings";
import { runSite } from "../../src/checks/kinds/site";
import { CheckContext, CliResult } from "../../src/checks/types";
import { FIXTURES } from "./helpers";

const t = (text: string) => text;

/** One stub CLI answer. */
function reply(json: unknown = null, code = 0): CliResult {
  return { code, stdout: "", stderr: "", json, reason: "exit" };
}

/** A context whose CLI answers by the first words of the command; every declared step and command lands in `log`. */
function rig(answers: (args: string[]) => CliResult, extra: Record<string, unknown> = {}) {
  const log: string[] = [];
  const steps: { id: string; index: number; total: number }[] = [];
  const ctx = { project: { name: "my_app", folder: path.resolve("my_app") }, repo: path.resolve("tool"), python: ["py"], data: path.resolve("data"),
    exists: () => false,
    step: (s: { id: string; index: number; total: number }) => { steps.push(s); log.push(`step ${s.id}`); },
    cli: async (args: string[]) => { log.push(`cli ${args[0]}`); return answers(args); },
    ...extra } as unknown as CheckContext;
  return { ctx, log, steps };
}

/** The rules every declaration follows: numbered up from 1, one total, plain words. */
function assertSane(steps: { id: string; index: number; total: number }[]): void {
  assert.ok(steps.length > 1);
  assert.equal(new Set(steps.map((s) => s.total)).size, 1, "the total does not change during a run");
  assert.ok(steps.every((s, i) => s.index >= 1 && s.index <= s.total && (i === 0 || s.index > steps[i - 1].index)));
  for (const s of steps) {
    const words = stepName(s.id, t);
    assert.ok(words, `${s.id} has words`);
    assert.ok(!/finding/i.test(words!) && !/[/\\_]/.test(words!), "no banned word, path or ID in the words");
  }
}

describe("steps of multi-command checks", () => {
  it("reports declares its five groups, each before its first command", async () => {
    const { ctx, log, steps } = rig(() => reply());
    await runReports(ctx, { list: () => [], head: () => "", isProtected: () => false });
    assertSane(steps);
    assert.deepEqual(steps.map((s) => s.id), ["reports_guard", "reports_publish", "reports_merge", "reports_readme", "reports_gate"]);
    // Each step precedes the command that follows it.
    assert.equal(log[0], "step reports_guard");
    assert.equal(log[1], "cli guard");
    assert.ok(log.indexOf("step reports_gate") > log.indexOf("step reports_readme"));
  });

  it("pc declares its five commands in order", async () => {
    const { ctx, log, steps } = rig((args) => (args[0] === "pc_profile" && args[1] === "--write" ? reply({ profile: {} }) : reply()));
    await runPc(ctx);
    assertSane(steps);
    assert.deepEqual(steps.map((s) => `${s.index}/${s.total} ${s.id}`),
      ["1/5 pc_profile", "2/5 pc_live", "3/5 pc_setup", "4/5 pc_helper", "5/5 pc_signals"]);
    assert.deepEqual(log.slice(0, 4), ["step pc_profile", "cli pc_profile", "step pc_live", "cli pc_profile"]);
  });

  it("a failed first command declares only its own step", async () => {
    const { ctx, steps } = rig(() => reply());
    await assert.rejects(runPc(ctx));
    assert.deepEqual(steps.map((s) => s.id), ["pc_profile"]);
  });

  it("settings declares its three commands", async () => {
    const { ctx, steps } = rig((args) => (args[1] === "show" ? reply({ schema: "settings.v1", shared: {} }) : reply()));
    await runSettings(ctx);
    assertSane(steps);
    assert.deepEqual(steps.map((s) => s.id), ["settings_show", "settings_history", "settings_projects"]);
  });

  it("site declares the status, then the scope only when it is asked", async () => {
    const status = { schema: "site.v1", action: "status", catalogs: [], gate: [] };
    const { ctx, steps } = rig((args) => (args[2] === "status" ? reply(status) : reply()));
    await runSite(ctx);
    assertSane(steps);
    assert.deepEqual(steps.map((s) => `${s.index}/${s.total} ${s.id}`), ["1/2 site_status", "2/2 site_scope"]);
    const failed = rig(() => reply());
    await assert.rejects(runSite(failed.ctx));
    assert.deepEqual(failed.steps.map((s) => s.id), ["site_status"]);
  });

  it("engines keeps a total of 4 and skips the steps it does not ask", async () => {
    const doc = JSON.parse(fs.readFileSync(path.join(FIXTURES, "screens", "engines", "current", "checks", "engines.json"), "utf8"));
    const { ctx, steps } = rig((args) => (args[0] === "engines" && args[1] === "status" ? reply(doc.cli) : reply()),
      { option: () => false, setting: () => undefined });
    await runEngines(ctx);
    assert.ok(steps.length >= 2);
    assert.equal(steps[0].id, "engines_status");
    assert.equal(steps[steps.length - 1].id, "engines_llama");
    assertSane(steps);
    assert.ok(steps.every((s) => s.total === 4));
  });

  it("flutter declares the plan and regional steps, and the manifest only for a Flutter project", async () => {
    const plain = rig(() => reply());
    await runTranslateFacts(plain.ctx, () => null);
    assert.deepEqual(plain.steps.map((s) => s.id), ["flutter_plan", "flutter_regional"]);
    const app = rig(() => reply(), { exists: () => true });
    await runTranslateFacts(app.ctx, () => null);
    assert.deepEqual(app.steps.map((s) => `${s.index}/${s.total} ${s.id}`), ["1/4 flutter_plan", "2/4 flutter_regional", "4/4 flutter_manifest"]);
    assertSane(app.steps);
  });
});
