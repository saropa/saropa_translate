/*
 * Setup > Engine, the closed "Model checks" section (enginesChecks.ts): one card per installed model from the
 * stored install checks, the rule that a warning never draws without its fix, and the Check This Model click.
 * No process starts: the run service is a fake.
 */
import * as assert from "node:assert/strict";
import * as fs from "fs";
import * as path from "path";
import { describe, it } from "node:test";

import { CliInstallCheck, CliModelRow, EnginesData } from "../../src/checks/kinds/engines";
import { CheckKind, CheckResult } from "../../src/checks/types";
import { RunRequest, isModelRun, queueKind } from "../../src/screens/runService";
import { TabContext, TabRunRequest } from "../../src/screens/tab";
import { EnginesView, controller } from "../../src/screens/tabs/engines";
import { controller as benchmarkController } from "../../src/screens/tabs/benchmark";
import { checkableTag, checksView, drawnLevel } from "../../src/screens/tabs/enginesChecks";
import { FIXTURES, t } from "./helpers";

const ref = (file: string) => `ref:${file}`;

/** A model row with only what the section reads. */
function row(tag: string, version: string, installed: boolean | null): CliModelRow {
  return { tag, version, installed } as CliModelRow;
}

/** A stored record; fields override. */
function record(tag: string, over: Partial<CliInstallCheck> = {}): CliInstallCheck {
  return { tag, engine: "ollama", state: "ok", headline: "Runs well on this PC.", next: "No action needed.",
    ran_at: "2026-12-14T14:03:00Z", ran_text: "2:03 PM", elapsed_text: "1 min 20 s", log: null,
    checks: [{ id: "memory", state: "ok", label: "Graphics card memory", value: "Fits", detail: null, fix: null }],
    waiting: [], ...over };
}

describe("model checks: the section's cards", () => {
  it("one card per installed model; a model with no record says it is not checked and is neutral", () => {
    const v = checksView([row("a:1", "Model A", true), row("b:1", "Model B", false), row("c:1", "Model C", true)],
      { "a:1": record("a:1") }, ref)!;
    assert.deepEqual(v.cards.map((c) => [c.tag, c.version, c.unchecked, c.level]),
      [["a:1", "Model A", false, "ok"], ["c:1", "Model C", true, "neutral"]]);
    assert.equal(v.cards[1].headline, null);
    assert.equal(v.cards[1].button.label, "engines.checks.check_model");
    assert.deepEqual(v.cards[1].button.args, { tag: "c:1" });
    assert.equal(v.level, "ok");
  });

  it("nothing checked leaves the header neutral; no installed model and no record hides the section", () => {
    assert.equal(checksView([row("a:1", "A", true)], undefined, ref)!.level, "neutral");
    assert.equal(checksView([row("a:1", "A", false)], {}, ref), null);
    assert.equal(checksView([], undefined, ref), null);
  });

  it("a record of a model that is not in the rows (the larger model) still gets a card", () => {
    const v = checksView([row("a:1", "A", true)], { "qwen4": record("Qwen4", { engine: "llamacpp" }) }, ref)!;
    assert.deepEqual(v.cards.map((c) => c.tag), ["a:1", "Qwen4"]);
  });

  it("the header is the worst card, and the card shows time, checks, next, waiting lines and the log token", () => {
    const warn = record("b:1", { state: "problem", headline: "Too big.", next: "Choose a smaller model.", log: "D:\\logs\\check.log",
      waiting: ["Speed needs a real run."], checks: [{ id: "x", state: "attention", label: "Speed", value: "Slow", detail: "3 words a minute", fix: "Use a smaller model." }] });
    const v = checksView([row("a:1", "A", true), row("b:1", "B", true)], { "a:1": record("a:1", { state: "attention", next: "Close other programs." }), "b:1": warn }, ref)!;
    assert.equal(v.level, "problem");
    const b = v.cards[1];
    assert.deepEqual(b.ran, { time: "2:03 PM", elapsed: "1 min 20 s" });
    assert.equal(b.logRef, "ref:D:\\logs\\check.log");
    assert.deepEqual(b.waiting, ["Speed needs a real run."]);
    assert.deepEqual(b.lines.map((l) => [l.level, l.detail, l.fix]), [["attention", "3 words a minute", "Use a smaller model."]]);
    assert.equal(b.next, "Choose a smaller model.");
    assert.equal(v.cards[0].logRef, null);
  });
});

describe("model checks: no warning without its fix (style guide 7.11)", () => {
  it("an attention or problem item with no fix text is drawn neutral; with a fix it keeps its level", () => {
    for (const state of ["attention", "problem"] as const) {
      for (const none of [null, undefined, "", "   "]) {
        assert.equal(drawnLevel(state, none), "neutral");
      }
      assert.equal(drawnLevel(state, "Do this."), state);
    }
    assert.equal(drawnLevel("ok", null), "ok");
    assert.equal(drawnLevel("neutral", "x"), "neutral");
  });

  it("a record or a line without its fix reaches the screen neutral, and cannot raise the header", () => {
    const bad = record("a:1", { state: "problem", next: "", checks: [
      { id: "m", state: "attention", label: "Memory", value: "Tight", detail: null, fix: null },
      { id: "s", state: "problem", label: "Speed", value: "Slow", detail: null, fix: "Use a smaller model." }] });
    const v = checksView([row("a:1", "A", true)], { "a:1": bad }, ref)!;
    assert.equal(v.cards[0].level, "neutral");
    assert.deepEqual(v.cards[0].lines.map((l) => l.level), ["neutral", "problem"]);
    assert.equal(v.level, "neutral");
  });
});

describe("model checks: Check This Model", () => {
  const models = [row("a:1", "Model A", true), row("b:1", "Model B", false)];

  it("only a tag the status lists is runnable", () => {
    assert.equal(checkableTag({ tag: "A:1" }, models, undefined), "a:1");
    assert.equal(checkableTag({ tag: "b:1" }, models, undefined), null, "not on this PC");
    assert.equal(checkableTag({ tag: "x --evil" }, models, undefined), null);
    assert.equal(checkableTag(null, models, undefined), null);
    assert.equal(checkableTag({ tag: "qwen4" }, models, { qwen4: record("Qwen4") }), "Qwen4");
  });

  it("is a model run, queued as a trial job, and listed in the inventory", () => {
    const request = { script: "translate", args: ["engines", "check-model", "a:1", "--format", "jsonl"] } as Pick<RunRequest, "script" | "args">;
    assert.equal(isModelRun(request), true);
    assert.equal(queueKind(request), "trial");
    assert.ok(fs.readFileSync(path.join(__dirname, "..", "..", "..", "src", "inventory.ts"), "utf8").includes('"engines.check_model"'));
  });

  /** The Engine tab over the "current" fixture with install checks added, and a recording run service. */
  function tab(installChecks: Record<string, CliInstallCheck> | undefined) {
    const doc = JSON.parse(fs.readFileSync(path.join(FIXTURES, "screens", "engines", "current", "checks", "engines.json"), "utf8"));
    doc.cli.install_checks = installChecks;
    const checks = new Map<CheckKind, CheckResult>([["engines", { kind: "engines", at: "2026-12-14T14:00:00.000Z", ok: true, data: doc as EnginesData, lastGood: null } as CheckResult]]);
    const runs: TabRunRequest[] = [];
    const requested: string[] = [];
    let refreshed = 0;
    const ctx = {
      t, tab: "engines", project: { name: "my_app", folder: "D:\\src\\my_app" }, dev: false, translation: true, option: () => false,
      check: (kind: CheckKind) => checks.get(kind) || null,
      requestCheck: (kind: string, reason: string) => { requested.push(`${kind}:${reason}`); },
      run: async (request: TabRunRequest) => { runs.push(request); return { ok: true, code: 0, reason: "exit", json: null, log: null, summary: "done" }; },
      askConfirm: () => "c1", confirmData: () => null, clicked: false, ref, refresh: () => { refreshed += 1; }, memory: {},
      setting: () => undefined, updateSetting: async () => undefined, pickFile: async () => null, oneClick: (key: string) => `tok:${key}`,
    } as unknown as TabContext;
    const installed = (doc.cli.models as CliModelRow[]).filter((m) => m.installed === true);
    return { ctx, runs, requested, refreshed: () => refreshed, installed };
  }

  it("the tab view carries the section, with no confirmation question and the click's card as anchor", () => {
    const x = tab(undefined);
    const view = controller.state(x.ctx) as EnginesView;
    assert.equal(view.checks!.cards.length, x.installed.length);
    assert.ok(view.checks!.cards.every((c) => c.unchecked));
    assert.equal(controller.anchor!("checkModel", { tag: x.installed[0].tag }, x.ctx), "checks");
    // W4: Model checks moved to Setup > Models, which hosts this controller and declares the control.
    assert.ok(benchmarkController.controls.some((c) => c.fn === "engines.check_model"));
    assert.ok(!controller.controls.some((c) => c.fn === "engines.check_model"));
  });

  it("runs the CLI with the go-ahead, never offers it again, and reads the status afterward", async () => {
    const x = tab(undefined);
    const tag = x.installed[0].tag;
    await controller.handle("checkModel", { tag }, x.ctx);
    assert.equal(x.runs.length, 1);
    assert.deepEqual(x.runs[0].args, ["engines", "check-model", tag, "--format", "jsonl"]);
    assert.equal(x.runs[0].ownerGo, true);
    assert.equal(x.runs[0].repeat, "never");
    assert.equal(x.runs[0].log, "always");
    assert.equal(x.runs[0].label, `Checking ${x.installed[0].version}`);
    assert.deepEqual(x.requested, ["engines:model check"]);
    assert.ok(x.refreshed() >= 1);
  });

  it("a tag the status does not list runs nothing but still redraws", async () => {
    const x = tab(undefined);
    await controller.handle("checkModel", { tag: "not-a-model" }, x.ctx);
    assert.equal(x.runs.length, 0);
    assert.equal(x.refreshed(), 1);
  });
});
