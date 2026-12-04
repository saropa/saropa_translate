/*
 * Shared fakes of the Issues tab tests: the contract fixtures as check results and a recording tab
 * context. Not a test file itself, so importing it runs no test twice.
 */
import * as assert from "node:assert/strict";
import * as path from "path";

import { CheckKind, CheckResult, ProjectCheck } from "../../src/checks/types";
import { RunOutcome, RunRequest } from "../../src/screens/runService";
import { ConfirmRequest, TabContext } from "../../src/screens/tab";
import { controller } from "../../src/screens/tabs/issues";
import { IssuesState } from "../../src/screens/tabs/issuesModel";
import { t } from "./helpers";
import { AT, PRE, fixture, passed, repairsData } from "./problemsFixtures";

export const FOLDER = path.resolve("my_app");

/** A recording fake of the tab context, with the fixture checks unless a test names others. */
export function issuesRig(opts: { checks?: Partial<Record<CheckKind, CheckResult | null>>; dev?: boolean;
  project?: { name: string; folder: string } | null; outcome?: (r: RunRequest) => Partial<RunOutcome> } = {}) {
  const checks: Partial<Record<CheckKind, CheckResult | null>> = {
    prereq: passed("prereq", PRE), project: passed("project", fixture<ProjectCheck>("project-check.ok.json")),
    issues: passed("issues", fixture("issues.ok.json")), projconf: passed("projconf", fixture("project-config.ok.json")),
    repairs: passed("repairs", repairsData()), ...(opts.checks || {}),
  };
  const runs: (RunRequest & { clicked: boolean })[] = [];
  const confirms: ConfirmRequest[] = [];
  const requested: string[] = [];
  const opened: [string, unknown][] = [];
  const refs: string[] = [];
  let refreshes = 0;
  let clicked = false;
  let data: unknown = null;
  const memory: Record<string, unknown> = {};
  // One-click tokens as the host issues them: the newest data per key, redeemed by clickOneClick.
  const oneClicks: Record<string, unknown> = {};
  const ctx: TabContext = {
    t, tab: "issues", project: opts.project === undefined ? { name: "my_app", folder: FOLDER } : opts.project,
    dev: !!opts.dev, translation: true,
    option: () => false,
    check: <T>(kind: CheckKind) => (checks[kind] || null) as CheckResult<T> | null,
    requestCheck: (kind) => { requested.push(kind); },
    run: async (request) => {
      runs.push({ ...request, tab: "issues", clicked });
      const out = opts.outcome ? opts.outcome(request as RunRequest) : {};
      return { ok: true, code: 0, reason: "exit", json: null, log: null, summary: "Finished.", ...out } as RunOutcome;
    },
    askConfirm: (request) => { confirms.push(request); return `c${confirms.length}`; },
    confirmData: () => (clicked ? data : null),
    get clicked() { return clicked; },
    ref: (file, line) => { refs.push(`${file}:${line ?? ""}`); return `ref${refs.length}`; },
    refresh: () => { refreshes += 1; },
    open: (tab, focus) => { opened.push([tab, focus]); },
    oneClick: (key, value) => { oneClicks[key] = value; return `tok:${key}`; },
    memory,
  };
  return {
    ctx, runs, confirms, requested, opened, refs, checks,
    refreshes: () => refreshes,
    state: () => controller.state(ctx) as IssuesState,
    /** The click on a one-click button (Undo): its token's data comes back as a clicked confirm. */
    async clickOneClick(key: string): Promise<void> {
      clicked = true;
      data = oneClicks[key];
      try {
        await controller.confirm!(`tok:${key}`, ctx);
      } finally {
        clicked = false;
        data = null;
      }
    },
    /** Click the confirm button of the newest confirmation. */
    async click(): Promise<void> {
      const last = confirms[confirms.length - 1];
      assert.ok(last, "a confirmation is open");
      clicked = true;
      data = last.data;
      try {
        await controller.confirm!(`c${confirms.length}`, ctx);
      } finally {
        clicked = false;
        data = null;
      }
    },
  };
}

export { AT, fixture, passed };
