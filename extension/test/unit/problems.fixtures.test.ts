/*
 * Screenshot fixtures of Audit > Problems (W2-3; fixture mode, screens/fixtures.ts, and
 * `build.py screens --fixtures DIR`): one folder per state under
 * test/fixtures/screens/problems/<state>/, each with frame.json and tabs/problems.json.
 *
 * The view models are made by the real controller from the contract fixtures, so a screenshot shows
 * what the tab really draws. This test fails when a folder is out of date; with
 * SAROPA_WRITE_PROBLEM_FIXTURES=1 it writes them instead (a developer step, never run by a check).
 *
 * States a fixture cannot show (they need a click on the screen): a filter that matches nothing, an
 * open edit field, the Reported Bugs list and the confirmation bar (the host replaces `confirm`).
 */
import * as assert from "node:assert/strict";
import * as fs from "fs";
import * as path from "path";
import { describe, it } from "node:test";

import { CheckResult, ProjectCheck } from "../../src/checks/types";
import { FIXTURES } from "./helpers";
import { AT, fixture, passed, repairsData, rig } from "./problemsFixtures";

const DIR = path.join(FIXTURES, "screens", "problems");
const PROJECT = { name: "my_app", folder: "D:\\src\\my_app" };
const BASE_FRAME = { project: PROJECT, checkedAt: AT, rechecking: null, run: null, tabs: [{ id: "problems", count: 9, level: "problem" }] };

/** The view model of a rig, as plain JSON. */
function view(r: ReturnType<typeof rig>): unknown {
  return JSON.parse(JSON.stringify(r.state()));
}

/** Every state: its frame and its view model. */
function states(): Record<string, { frame: object; tab: unknown }> {
  const failed: CheckResult<ProjectCheck> = { kind: "project", at: "2026-11-30T14:05:00.000Z", ok: false, data: null,
    lastGood: { at: AT, data: fixture<ProjectCheck>("project-check.ok.json") },
    error: { line: "The check did not finish: a translation file cannot be read.", log: "D:\\src\\my_app\\reports\\20261130_140500_saropa_translate.log" } };
  const busy = rig();
  Object.assign(busy.ctx.memory, { busy: ["p-d68b22b2b420118f", "p-7690cf30b2fb2895"] });
  const refused = rig();
  // A partly refused fix run: the tool exits 1, so the run bar says it did not finish (never "Finished").
  Object.assign(refused.ctx.memory, { errors: { "p-d68b22b2b420118f": "The text changed since the check, so the fix was not written." },
    notice: { tone: "warn", text: "Fixes written: 1. Refused: 1. Each refused row says why; edit it or mark it as fine.", undo: false } });
  return {
    not_checked: { frame: { ...BASE_FRAME, checkedAt: null, rechecking: { label: "Reading German", done: 3, total: 8 }, tabs: [] },
      tab: view(rig({ checks: { project: null, repairs: null } })) },
    attention: { frame: BASE_FRAME, tab: view(rig()) },
    rechecking: { frame: { ...BASE_FRAME, rechecking: { label: "Reading French", done: 5, total: 8 } }, tab: view(rig()) },
    running: { frame: { ...BASE_FRAME, run: { id: "r1", tab: "problems", label: "Writing 2 fixes", phase: "running", step: "German: appTitleCount",
      done: 1, total: 2, percent: 50, startedAt: "2026-11-30T14:06:00.000Z" } }, tab: view(busy) },
    refused: { frame: { ...BASE_FRAME, run: { id: "r2", tab: "problems", label: "Writing 2 fixes", phase: "failed", startedAt: "2026-11-30T14:06:00.000Z",
      endedAt: "2026-11-30T14:06:02.000Z", summary: "The run did not finish.", log: "D:\\src\\my_app\\reports\\20261130_140600_saropa_translate.log" } }, tab: view(refused) },
    success: { frame: { ...BASE_FRAME, tabs: [{ id: "problems", count: 0, level: "ok" }] },
      tab: view(rig({ checks: { project: passed("project", fixture<ProjectCheck>("project-check.clean.json")), repairs: passed("repairs", repairsData({ repairs: [], bad: null })) } })) },
    failed: { frame: { ...BASE_FRAME, checkedAt: AT }, tab: view(rig({ checks: { project: failed } })) },
    unavailable: { frame: { ...BASE_FRAME, tabs: [] }, tab: view(rig({ checks: { project: passed("project", fixture<ProjectCheck>("project-check.no-files.json")) } })) },
    developer: { frame: BASE_FRAME, tab: view(rig({ dev: true })) },
  };
}

/** The files of one state folder, as text. */
function files(state: { frame: object; tab: unknown }): Record<string, string> {
  return {
    "frame.json": JSON.stringify(state.frame, null, 2) + "\n",
    [path.join("tabs", "problems.json")]: JSON.stringify(state.tab, null, 2) + "\n",
  };
}

describe("Problems screenshot fixtures", () => {
  it("one folder per state, current with the controller", () => {
    const write = process.env.SAROPA_WRITE_PROBLEM_FIXTURES === "1";
    const stale: string[] = [];
    for (const [name, state] of Object.entries(states())) {
      for (const [file, text] of Object.entries(files(state))) {
        const target = path.join(DIR, name, file);
        if (write) {
          fs.mkdirSync(path.dirname(target), { recursive: true });
          fs.writeFileSync(target, text, "utf8");
        } else if (!fs.existsSync(target) || fs.readFileSync(target, "utf8").replace(/\r\n/g, "\n") !== text) {
          stale.push(path.join(name, file));
        }
      }
    }
    assert.deepEqual(stale, [], "run the tests once with SAROPA_WRITE_PROBLEM_FIXTURES=1 to update the screenshot fixtures");
  });
});
