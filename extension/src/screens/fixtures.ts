/*
 * Fixture mode, for screenshots (W2-20 and the Wave 3 visual checks): with SAROPA_SCREEN_FIXTURE=<dir>
 * set when VS Code starts, the screens draw from files and the scheduler is frozen, so every state of
 * every tab can be captured without a project, Python or a model.
 *
 * Folder layout (every file optional):
 *
 *     <dir>/frame.json          part of a Frame, laid over the live one (project, checkedAt, rechecking, run)
 *     <dir>/tabs/<tab>.json     a tab's whole view model, sent instead of the controller's state
 *     <dir>/checks/<kind>.json  a check result: a full CheckResult, or bare data (wrapped as a passed check)
 *
 * In fixture mode no run starts (the run service refuses with one line) and no check runs. Only known
 * tab and kind ids name a file, so nothing outside the folder is read.
 *
 * No vscode import.
 */
import * as path from "path";

import { CHECK_KINDS, CheckKind, CheckResult } from "../checks/types";
import { Frame, TAB_IDS, TabId } from "./protocol";

/** The environment variable that turns fixture mode on. */
export const FIXTURE_ENV = "SAROPA_SCREEN_FIXTURE";

/** How long a sample run has been going when its screen opens. */
export const FIXTURE_ELAPSED_MS = 42 * 1000;

/**
 * Fix: a running fixture kept its written start time, so the run bar read "Elapsed 21:54:16". A
 * running sample run is moved to have started just before `now`; ended runs keep their own times.
 */
function freshRun(frame: Partial<Frame>, now: Date): Partial<Frame> {
  const run = frame.run;
  if (!run || run.phase !== "running") {
    return frame;
  }
  return { ...frame, run: { ...run, startedAt: new Date(now.getTime() - FIXTURE_ELAPSED_MS).toISOString() } };
}

/** What a fixture folder holds. */
export interface Fixtures {
  dir: string;
  frame: Partial<Frame>;
  tabs: ReadonlyMap<TabId, unknown>;
  checks: ReadonlyMap<CheckKind, CheckResult>;
}

/** Parse one JSON file; undefined when it is missing or damaged (a damaged fixture is skipped, not fatal). */
function readJson(read: (file: string) => string | null, file: string): unknown {
  const body = read(file);
  if (body === null) {
    return undefined;
  }
  try {
    return JSON.parse(body);
  } catch {
    return undefined;
  }
}

/** True when a value already has the CheckResult shape. */
function isResult(value: unknown): value is CheckResult {
  const r = value as Record<string, unknown> | null;
  return !!r && typeof r === "object" && typeof r.kind === "string" && typeof r.at === "string" && typeof r.ok === "boolean";
}

/**
 * Load a fixture folder, or null when fixture mode is off. `read` returns a file's text or null when it
 * does not exist; `now` stamps bare check data so the header says "just now" and a running run.
 */
export function loadFixtures(env: Record<string, string | undefined>, read: (file: string) => string | null, now: Date): Fixtures | null {
  const dir = (env[FIXTURE_ENV] || "").trim();
  // An unset or relative folder is not fixture mode: a relative path would depend on where VS Code started.
  if (!dir || !path.isAbsolute(dir)) {
    return null;
  }
  const frameDoc = readJson(read, path.join(dir, "frame.json"));
  const frame = frameDoc && typeof frameDoc === "object" && !Array.isArray(frameDoc) ? (frameDoc as Partial<Frame>) : {};
  const tabs = new Map<TabId, unknown>();
  for (const tab of TAB_IDS) {
    const doc = readJson(read, path.join(dir, "tabs", `${tab}.json`));
    if (doc !== undefined) {
      tabs.set(tab, doc);
    }
  }
  const checks = new Map<CheckKind, CheckResult>();
  for (const kind of CHECK_KINDS) {
    const doc = readJson(read, path.join(dir, "checks", `${kind}.json`));
    if (doc === undefined) {
      continue;
    }
    // Bare data is the common case: a CLI fixture copied as is, shown as a passed check made now.
    checks.set(kind, isResult(doc) ? { ...doc, kind } : { kind, at: now.toISOString(), ok: true, data: doc, lastGood: null });
  }
  return { dir, frame: freshRun(frame, now), tabs, checks };
}
