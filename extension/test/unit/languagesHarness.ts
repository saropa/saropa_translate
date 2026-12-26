/*
 * Shared helpers of the Languages screen tests (languages.tab.test.ts and languages.density.test.ts): the check
 * fixtures, a fake tab context that records instead of running anything, and the screen drawn in a fake window.
 * Nothing here starts a process, runs a model or writes a file (repo rules: test with fakes).
 */
import * as fs from "fs";
import * as path from "path";

import { CheckKind, CheckResult, PrereqData, ProjectCheck, ProjectConfig } from "../../src/checks/types";
import { GEAR_OPTIONS, TabId } from "../../src/screens/protocol";
import { RunOutcome, RunRequest } from "../../src/screens/runService";
import { ConfirmRequest, KeptStore, TabContext } from "../../src/screens/tab";
import { blueButtons, FakeElement, FakeWindow, runScripts } from "./fakeDom";
import { DASHBOARD, FIXTURES, t } from "./helpers";

export const FOLDER = "D:\\src\\my_app";
export const PRE: PrereqData = { state: "ok", python: { found: true, version: "3.14.0", path: "py", ok: true, command: ["py"] },
  tool: { found: true, folder: "T" }, folder: { open: true, path: FOLDER }, minimum: "3.11" };

/** One fixture file of contract C-D. */
export function fixture<T = unknown>(name: string): T {
  return JSON.parse(fs.readFileSync(path.join(FIXTURES, "screens", name), "utf8")) as T;
}

/** A passed check result made at a fixed time. */
export function passed<T>(kind: CheckKind, data: T): CheckResult<T> {
  return { kind, at: "2026-11-29T14:03:11Z", ok: true, data, lastGood: null };
}

/** The usual results: prerequisite, the project check (eight languages) and the project settings. */
export function results(): Partial<Record<CheckKind, CheckResult>> {
  return {
    prereq: passed("prereq", PRE),
    project: passed("project", fixture<ProjectCheck>("project-check.ok.json")),
    projconf: passed("projconf", { ...fixture<ProjectConfig>("project-config.ok.json"), save_preview: null }),
  };
}

/** What a fake context recorded. */
export interface Rec {
  runs: Omit<RunRequest, "tab" | "click">[];
  confirms: ConfirmRequest[];
  opened: TabId[];
  refreshes: number;
}

/** A kept store over a plain object, as VS Code's global state would hold it. */
export function keptStore(): KeptStore {
  const all: Record<string, unknown> = {};
  return { get: (key) => all[key], set: (key, value) => { if (value === undefined) { delete all[key]; } else { all[key] = value; } } };
}

/** A fake tab context over check results; runs succeed. */
export function fakeCtx(checks: Partial<Record<CheckKind, CheckResult>>, opts: {
  memory?: Record<string, unknown>; rec?: Rec; clicked?: boolean; confirmData?: unknown; picked?: string | null; kept?: KeptStore;
  tab?: TabId;
} = {}): { ctx: TabContext; rec: Rec } {
  const rec: Rec = opts.rec || { runs: [], confirms: [], opened: [], refreshes: 0 };
  const ctx: TabContext = {
    t, tab: opts.tab || "languages", project: { name: "my_app", folder: FOLDER }, dev: false, translation: true,
    option: (key) => !!(GEAR_OPTIONS as Record<string, boolean>)[key],
    check: <T>(kind: CheckKind) => (checks[kind] as CheckResult<T>) || null,
    requestCheck: () => undefined,
    run: async (request) => {
      rec.runs.push(request);
      return { ok: true, code: 0, reason: "exit", json: null, log: "L.log", summary: "Finished." } as RunOutcome;
    },
    askConfirm: (request) => { rec.confirms.push(request); return "c" + rec.confirms.length; },
    confirmData: () => (opts.clicked ? opts.confirmData : null),
    oneClick: (key) => "tok:" + key,
    clicked: !!opts.clicked,
    ref: (file) => "ref:" + file,
    refresh: () => { rec.refreshes += 1; },
    memory: opts.memory || {},
    open: (tab) => { rec.opened.push(tab); },
    focus: () => null,
    pickFile: async () => (opts.picked === undefined ? null : opts.picked),
    kept: opts.kept,
  };
  return { ctx, rec };
}

/** The usual results as saropa.com sends them: one page-texts set with its counts, and two names kept in English. */
export function siteResults(): Partial<Record<CheckKind, CheckResult>> {
  const r = results();
  const pc = r.projconf!.data as ProjectConfig;
  const site = { name: "site", adapter: "html_tm", source: "i18n/catalogs/*.en.json", pattern: "i18n/tm/{file_tag}.json",
    locales: ["de"], catalogs: "i18n/catalogs/*.en.json", pages: 42, texts: 19535 };
  return { ...r, projconf: passed("projconf", { ...pc, detected: { ...pc.detected, resources: [site] },
    config: { ...pc.config, dnt_terms: ["Saropa", "Flutter"] } }) };
}

/** Draw the Languages screen for a state in a fake window. */
export function screen(state: unknown, folds: Record<string, boolean> = {}) {
  const win = new FakeWindow();
  win.useFakeTimers();
  const doc = win.document;
  doc.documentElement.setAttribute("lang", "en");
  const root = doc.createElement("div");
  root.setAttribute("id", "screen");
  doc.body.appendChild(root);
  const posted: Record<string, unknown>[] = [];
  win.acquireVsCodeApi = () => ({ postMessage: (m: unknown) => posted.push(JSON.parse(JSON.stringify(m))), getState: () => undefined,
    setState: () => undefined });
  const html = fs.readFileSync(path.join(DASHBOARD, "screens.html"), "utf8");
  runScripts(win, Array.from(html.matchAll(/<script src="([^"]+)"><\/script>/g)).map((m) => path.join(DASHBOARD, m[1])));
  win.advance(0);
  const strings = Object.assign({}, ...["kit", "languages", "overview", "translate", "problems"].map((a) =>
    JSON.parse(fs.readFileSync(path.join(DASHBOARD, "strings", `${a}.en.json`), "utf8"))));
  const send = (m: unknown) => win.emit("message", JSON.parse(JSON.stringify(m)));
  send({ type: "init", section: "setup", active: "languages", strings, features: {}, dev: false, folds,
    tabs: [{ id: "engines", label: "Engines", count: null }, { id: "languages", label: "Languages", count: null }],
    frame: { project: null, checkedAt: null, rechecking: null, run: null, tabs: [] } });
  send({ type: "tab", tab: "languages", version: 1, state });
  const buttons = (label: string): FakeElement[] => root.findAll((e) => e.tagName === "button" && e.textContent === label);
  const primaries = (): FakeElement[] => blueButtons(root);
  // The host's warnings (a failed update, two primaries) land in the fake window's console.
  // A later state for the same mounted tab (the host's answer to a click), with its deferred work run.
  const update = (next: unknown) => { send({ type: "tab", tab: "languages", version: 2, state: next }); win.advance(1); };
  return { root, posted, buttons, primaries, update, send, errors: win.warnings };
}
