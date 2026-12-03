/*
 * The "repairs" check kind (W2-3) and the openScreen arguments reaching the Problems tab through the
 * screen host. The kind is driven with a fake CheckContext: no process starts, nothing is written.
 */
import * as assert from "node:assert/strict";
import * as path from "path";
import { describe, it } from "node:test";

import { kind, projectArgs, runRepairs } from "../../src/checks/kinds/repairs";
import { Scheduler } from "../../src/checks/scheduler";
import { CheckContext, CliResult } from "../../src/checks/types";
import { controllerOf } from "../../src/screens/registry";
import { RunService } from "../../src/screens/runService";
import { ScreenHost } from "../../src/screens/screenPanel";
import { ServiceRouter } from "../../src/screens/services";
import { TabController } from "../../src/screens/tab";
import { t } from "./helpers";
import { fixture } from "./problemsFixtures";

/** A CLI answer. */
function answer(code: number | null, json: unknown, stderr = ""): CliResult {
  return { code, stdout: json === null ? "" : JSON.stringify(json), stderr, json, reason: "exit" };
}

/** A fake check context that answers each command from a table, recording the calls. */
function context(answers: (args: string[]) => CliResult, project = { name: "my_app", folder: path.resolve("my_app") }, repo: string | null = path.resolve("tool")) {
  const calls: string[][] = [];
  const ctx: CheckContext = {
    project, repo, data: "D", python: ["py"],
    cli: async (args) => { calls.push(args); return answers(args); },
    exec: async () => answer(0, null),
    exists: () => true, progress: () => undefined, previous: null,
  };
  return { ctx, calls };
}

describe("repairs check kind", () => {
  it("runs after every project check and needs a folder", () => {
    assert.deepEqual(kind.triggers.after, ["project"]);
    assert.equal(kind.needsFolder, true);
  });

  it("reads the fixes, the saved bad translations and this project's reported bugs, all read only", async () => {
    const { ctx, calls } = context((args) => {
      if (args[0] === "repair") { return answer(0, fixture("repair.ok.json")); }
      if (args[0] === "bad_translations") { return answer(0, fixture("bad-translations.ok.json")); }
      return answer(0, fixture("qa-queue.ok.json"));
    });
    const data = await runRepairs(ctx);
    assert.equal(data.repairs.length, 3);
    assert.equal(data.repair_error, null);
    assert.equal(data.bad!.found, 2);
    assert.equal(data.qa!.scope, "project");
    assert.equal(data.qa!.project, "my_app");
    assert.deepEqual(calls, [["repair", "my_app", "--preview", "--json"], ["bad_translations", "--check", "--project", "my_app", "--json"],
      ["plural_forms", "my_app", "--preview", "--json"], ["findings", "qa", "--format", "json", "--project", "my_app"]]);
    // No call writes: none carries --apply, --purge or a close.
    assert.ok(calls.every((c) => !c.includes("--apply") && !c.includes("--purge") && !c.includes("qa-close")));
  });

  it("tries the folder when the tool does not know the project by name", async () => {
    const folder = path.resolve("my_app");
    const { ctx, calls } = context((args) => (args.includes("my_app") ? answer(2, null) : args[0] === "repair" ? answer(0, fixture("repair.empty.json")) : answer(2, null)));
    const data = await runRepairs(ctx);
    assert.deepEqual(calls[0], ["repair", "my_app", "--preview", "--json"]);
    assert.deepEqual(calls[1], ["repair", folder, "--preview", "--json"]);
    assert.equal(data.repairs.length, 0);
    assert.deepEqual(projectArgs({ name: "x", folder: "x" }), ["x"]);
  });

  it("a failing repair command leaves the rows without fixes instead of failing the check", async () => {
    const { ctx } = context((args) => (args[0] === "repair" ? answer(2, null, "repair is not built yet\n") : answer(2, null)));
    const data = await runRepairs(ctx);
    assert.deepEqual(data.repairs, []);
    assert.equal(data.repair_error, "repair is not built yet");
    assert.equal(data.bad, null, "a command without --project yet is simply absent");
    assert.equal(data.qa, null, "no reports folder (the installed tool) is absent, not a failure");
  });

  it("with the tool's own folder open, every project's reports are read", async () => {
    const tool = path.resolve("tool");
    const { ctx, calls } = context((args) => (args[0] === "findings" ? answer(0, fixture("qa-queue.ok.json")) : answer(0, fixture("repair.empty.json"))),
      { name: "tool", folder: tool }, tool);
    const data = await runRepairs(ctx);
    assert.deepEqual(calls[calls.length - 1], ["findings", "qa", "--format", "json"]);
    assert.equal(data.qa!.scope, "all");
    assert.equal(data.qa!.root, tool);
  });
});

describe("openScreen arguments reach the tab (screen host)", () => {
  it("open(tab, args) hands the arguments to that tab's focus(); a screen id or no args does not", () => {
    const seen: unknown[] = [];
    const panels: { section: string }[] = [];
    // Only what the host calls is faked; every check is "none yet".
    const scheduler = {
      onResult: () => ({ dispose: () => undefined }), onProgress: () => ({ dispose: () => undefined }),
      get: () => null, isRunning: () => false, progress: () => null, requestIfStale: () => undefined, request: () => undefined,
      setVisible: () => undefined,
    } as unknown as Scheduler;
    const problems: TabController = {
      id: "problems", section: "audit", checks: ["prereq"], controls: [], state: () => ({}), count: () => null,
      handle: async () => undefined, focus: (args) => { seen.push(args); },
    };
    const host = new ScreenHost({
      t, scheduler, runs: { state: () => null } as unknown as RunService, services: {} as ServiceRouter,
      factory: { create: (section) => { panels.push({ section }); return { post: () => undefined, reveal: () => undefined, visible: true, dispose: () => undefined }; } },
      project: () => ({ name: "my_app", folder: "F" }), dev: () => false, translation: true, options: () => ({}), strings: () => ({}),
      lang: "en", openFile: () => undefined, executeCommand: () => undefined, newId: () => "id", fixtures: null, log: () => undefined,
      controllers: (tab) => (tab === "problems" ? problems : controllerOf(tab)),
    });
    host.open("problems", { problemId: "p-1", locale: "de" });
    host.open("audit", { problemId: "p-2" });
    host.open("problems");
    assert.deepEqual(seen, [{ problemId: "p-1", locale: "de" }]);
    assert.deepEqual(panels, [{ section: "audit" }]);
  });
});
