// The automatic rules run: when it starts, when it stays quiet, and that an Undo is not written over again.
import { strict as assert } from "assert";
import { describe, it } from "node:test";

import type { CheckResult } from "../../src/checks/types";
import type { RunOutcome, RunRequest } from "../../src/screens/runService";
import { RulesAuto, readRulesAuto, rulesAutoKey, wroteNoRules } from "../../src/services/rulesAuto";

/** A service with a fake run, fake kept values and a file time the test moves. */
function setup(out: Partial<RunOutcome> = {}) {
  const kept = new Map<string, unknown>();
  const started: RunRequest[] = [];
  const file = { size: 1, mtimeMs: 1 };
  const service = new RulesAuto({
    t: (m) => m,
    kept: { get: (k) => kept.get(k), set: (k, v) => void kept.set(k, v) },
    start: async (request) => {
      started.push(request);
      return { ok: true, code: 0, reason: "exit", log: null, summary: "",
        json: { schema: "variants-run.v1", written: 2, created: [], refused: 0, backup_run: "variants-1" }, ...out } as RunOutcome;
    },
    requestCheck: () => undefined,
    log: () => undefined,
    stat: () => ({ ...file }),
  });
  return { service, kept, started, file };
}

/** A good project check of a project with one rule-made and one plain language. */
function check(blocked: "not_allowed" | null = null): CheckResult {
  return { kind: "project", ok: true, data: { state: "ok", rules_blocked: blocked, project: { name: "app", folder: "/p" },
    source: { files: [{ resource: "l10n/app_en.arb" }] },
    languages: [{ locale: "de", made_by: null }, { locale: "en-GB", made_by: "rules" }] } } as unknown as CheckResult;
}

describe("rulesAuto", () => {
  it("runs the rules once, with no click and no model, and keeps the Undo", async () => {
    const s = setup();
    await s.service.checkDone(check());
    await s.service.checkDone(check());
    assert.equal(s.started.length, 1);
    assert.deepEqual(s.started[0].args, ["variants", "app", "--auto", "--json"]);
    assert.equal(s.started[0].click, false);
    assert.deepEqual(readRulesAuto(s.kept.get(rulesAutoKey("/p")))?.undo, { run: "variants-1", project: "app", locales: ["en-GB"] });
  });

  it("runs again when the English file changes", async () => {
    const s = setup();
    await s.service.checkDone(check());
    s.file.mtimeMs = 2;
    await s.service.checkDone(check());
    assert.equal(s.started.length, 2);
  });

  it("does nothing while changes are not allowed, and runs once they are", async () => {
    const s = setup();
    await s.service.checkDone(check("not_allowed"));
    assert.equal(s.started.length, 0);
    await s.service.checkDone(check());
    assert.equal(s.started.length, 1);
  });

  it("asks again when another run was under way", async () => {
    const s = setup({ reason: "busy", ok: false, json: null });
    await s.service.checkDone(check());
    await s.service.checkDone(check());
    assert.equal(s.started.length, 2);
  });

  it("calls a run that wrote nothing quiet", () => {
    assert.equal(wroteNoRules({ schema: "variants-run.v1", written: 0, created: [], refused: 0 }), true);
    assert.equal(wroteNoRules({ schema: "variants-run.v1", written: 1 }), false);
    assert.equal(wroteNoRules(null), false);
  });
});
