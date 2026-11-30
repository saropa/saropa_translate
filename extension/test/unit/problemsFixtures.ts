/*
 * Shared fakes of the Problems tab tests (W2-3): the contract fixtures, check results and a recording
 * tab context. Not a test file itself, so importing it runs no test twice.
 */
import * as assert from "node:assert/strict";
import * as fs from "fs";
import * as path from "path";

import { RepairsData } from "../../src/checks/kinds/repairs";
import { CheckKind, CheckResult, PrereqData, ProjectCheck } from "../../src/checks/types";
import { RunOutcome, RunRequest } from "../../src/screens/runService";
import { ConfirmRequest, TabContext } from "../../src/screens/tab";
import { ProblemsState } from "../../src/screens/tabs/problemsModel";
import { controller } from "../../src/screens/tabs/problems";
import { FIXTURES, t } from "./helpers";

export const AT = "2026-11-30T14:00:00.000Z";
export const LATER = "2026-11-30T14:05:00.000Z";
export const FOLDER = path.resolve("my_app");

/** A contract fixture by file name. */
export function fixture<T = unknown>(name: string): T {
  return JSON.parse(fs.readFileSync(path.join(FIXTURES, "screens", name), "utf8")) as T;
}

export const PRE: PrereqData = { state: "ok", python: { found: true, version: "3.14.0", path: "py", ok: true, command: ["py"] },
  tool: { found: true, folder: "T" }, folder: { open: true, path: FOLDER }, minimum: "3.11" };

/** A passed check result. */
export function passed<T>(kind: CheckKind, data: T, at = AT): CheckResult<T> {
  return { kind, at, ok: true, data, lastGood: null };
}

/** The repairs kind's data from the fixtures (repair.v1 plus bad translations and reports). */
export function repairsData(over: Partial<RepairsData> = {}): RepairsData {
  return { ...fixture<RepairsData>("repair.ok.json"), repair_error: null, bad: fixture("bad-translations.ok.json"),
    qa: { scope: "project", project: "my_app", root: path.resolve("tool"), queue: fixture("qa-queue.ok.json") }, ...over };
}

/** A recording fake of the tab context. */
export function rig(opts: { checks?: Partial<Record<CheckKind, CheckResult | null>>; dev?: boolean; translation?: boolean;
  project?: { name: string; folder: string } | null; outcome?: (r: RunRequest) => Partial<RunOutcome>; options?: Record<string, boolean> } = {}) {
  const checks: Partial<Record<CheckKind, CheckResult | null>> = {
    prereq: passed("prereq", PRE), project: passed("project", fixture<ProjectCheck>("project-check.ok.json")),
    repairs: passed("repairs", repairsData()), ...(opts.checks || {}),
  };
  const runs: (RunRequest & { clicked: boolean })[] = [];
  const confirms: ConfirmRequest[] = [];
  const requested: string[] = [];
  const refs: string[] = [];
  let refreshes = 0;
  let clicked = false;
  let data: unknown = null;
  const oneClicks: Record<string, unknown> = {};
  const memory: Record<string, unknown> = {};
  const ctx: TabContext = {
    t, tab: "problems", project: opts.project === undefined ? { name: "my_app", folder: FOLDER } : opts.project,
    dev: !!opts.dev, translation: opts.translation !== false,
    option: (key) => !!(opts.options || {})[key],
    check: <T>(kind: CheckKind) => (checks[kind] || null) as CheckResult<T> | null,
    requestCheck: (kind) => { requested.push(kind); },
    run: async (request) => {
      runs.push({ ...request, tab: "problems", clicked });
      const out = opts.outcome ? opts.outcome(request as RunRequest) : {};
      return { ok: true, code: 0, reason: "exit", json: null, log: null, summary: "Finished.", ...out } as RunOutcome;
    },
    askConfirm: (request) => { confirms.push(request); return `c${confirms.length}`; },
    confirmData: () => (clicked ? data : null),
    // One-click tokens: the newest data per key is kept, so clickOneClick can redeem it like the host.
    oneClick: (key, value) => { oneClicks[key] = value; return `tok:${key}`; },
    get clicked() { return clicked; },
    ref: (file, line) => { refs.push(`${file}:${line ?? ""}`); return `ref${refs.length}`; },
    refresh: () => { refreshes += 1; },
    memory,
  };
  return {
    ctx, runs, confirms, requested, refs, checks, oneClicks,
    /** Click a one-click button: its token comes back as a confirm, with the click and its data. */
    async clickOneClick(key: string): Promise<void> {
      assert.ok(key in oneClicks, "a one-click token was handed out");
      clicked = true;
      data = oneClicks[key];
      try {
        await controller.confirm!(`tok:${key}`, ctx);
      } finally {
        clicked = false;
        data = null;
      }
    },
    refreshes: () => refreshes,
    state: () => controller.state(ctx) as ProblemsState,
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


/** The fixture check with a short-label group of three texts, two of them listed. */
export function labelCheck(): ProjectCheck {
  const check = fixture<ProjectCheck>("project-check.ok.json");
  const row = (key: string) => ({ id: "p-label-" + key, kind: "short_label" as const, severity: "warning" as const,
    checks: ["label.suspicious"], resource: "lib/l10n/app_de.arb", key, locale: "de", english: "OK", value: "Gut.",
    detail: "suspicious short label: sentence punctuation", known: false, where: [], found_by: ["verify_locales"] });
  check.problems.push(row("ok"), row("go"));
  check.groups.push({ kind: "short_label", severity: "warning", count: 3, checks: ["label.suspicious"] });
  return check;
}
