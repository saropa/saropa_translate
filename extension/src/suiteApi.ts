/*
 * The Saropa Suite API (WS26 task 1): the object `activate()` returns, so the other Saropa
 * extensions reach Saropa Translate the way they reach each other:
 *
 *     const ext = vscode.extensions.getExtension('saropa.saropa-translate');
 *     const api = ext ? (ext.isActive ? ext.exports : await ext.activate()) : undefined;
 *     if (api?.apiVersion === 1) { ... }
 *
 * Rules (API.md section 4, the siblings' shared conventions):
 *   - `apiVersion` is a whole number, bumped only when an existing member changes shape or meaning;
 *     new members are additive, so callers test for a member before calling it;
 *   - read only: no member writes, queues or starts anything (a sibling that wants a run uses the
 *     prepareRun deep link, which opens the preview for a person to confirm, rulings D1 and D36);
 *   - built on call from what the extension already has (cached check results in the data folder,
 *     the daemon status, the day journal): no work at activation, nothing sent anywhere;
 *   - never hands out the daemon token or any setting value: each answer is copied field by field.
 *
 * No vscode import: everything is injected, so the tests run against fakes.
 */
import * as path from "path";

import { CheckKind, CheckResult, ProblemKind, ProblemSeverity, ProjectCheck } from "./checks/types";
import { relativeFile } from "./envelope";
import { REGISTRY_FILES, samePath } from "./project";
import { EditedBy } from "./siblings/chats";
import { DayJournal, SaropaDailySummary, dailySummary, dayKey, isDay, levelCounts } from "./suiteDays";
import { BarState, StatusDoc, Translate } from "./types";

export { SaropaDailySummary, SuiteTroubleItem } from "./suiteDays";

/** The API version this build speaks. */
export const SUITE_API_VERSION = 1;
/** This extension's id, the one siblings hardcode (publisher "saropa", name "saropa-translate"). */
export const EXTENSION_ID = "saropa.saropa-translate";
/** Most findings one getFindings call returns. */
export const MAX_FINDINGS = 1000;

/** A listener subscription, the shape of vscode.Event without the vscode import. */
export type SuiteEvent<T> = (listener: (e: T) => unknown) => { dispose(): unknown };

/** Daemon state, current job and queue: what the status bar shows. */
export interface TranslateStatus {
  /** "offline" when no daemon answers. */
  state: BarState;
  /** The daemon's reason code for its state, or null. */
  reason: string | null;
  current: { project: string; locale: string } | null;
  /** Jobs waiting or running. */
  queue: number;
  model: string | null;
  jobs: { project: string; locales: string[]; state: string; done: number; failed: number; total: number }[];
}

/** Per-language counts of one project's last check. */
export interface LanguageCoverage {
  locale: string;
  name: string;
  total: number;
  clean: number;
  warnings: number;
  broken: number;
  missing: number;
  /** Share of clean texts, 0 to 100, one decimal. */
  cleanPct: number;
}

/** One project the tool knows: registered in the hub or open in this window. */
export interface TranslateProject {
  name: string;
  folder: string;
  registered: boolean;
  /** ISO time of the last project check, or null before one ran. */
  checkedAt: string | null;
  /** The source language (US English, "en"). */
  source: string | null;
  texts: number;
  broken: number;
  warnings: number;
  missing: number;
  languages: LanguageCoverage[];
}

/** One project with the release state and the review counts. */
export interface TranslateProjectSummary extends TranslateProject {
  /** Whether nothing blocks a release; null before a check. */
  releaseReady: boolean | null;
  blockers: { kind: string; count: number }[];
  unused: number | null;
  /** Approved texts and texts whose English changed since translation; null before a review check. */
  approved: number | null;
  outdated: number | null;
}

/** One finding of the last audit. */
export interface TranslateFinding {
  /** The problem id (`p-...`), or `l-...` for a hardcoded string from Saropa Lints. */
  id: string;
  kind: ProblemKind | "not_in_catalog";
  severity: ProblemSeverity | "warning";
  /** Project-relative catalog file, or the code file for a hardcoded string. */
  file: string;
  key: string;
  locale: string;
  english: string;
  value: string | null;
  detail: string;
  /** Where the app's code uses the text (project-relative). */
  where: { file: string; line: number }[];
  /** The deep link that opens it. */
  command: string;
  args: Record<string, string>;
  /** The Claude Code session that last edited the catalog (Saropa Chats), when known; broken findings only. */
  editedBy?: EditedBy;
}

/** Which findings getFindings returns. */
export interface FindingFilter {
  severity?: string[];
  kind?: string[];
  locale?: string;
  limit?: number;
}

/** Per-language counts for one catalog file. */
export interface CatalogCoverage {
  /** The file, project-relative. */
  file: string;
  project: string;
  /** The file's language. */
  locale: string;
  /** True for the US English source file: languages then lists every translation. */
  isSource: boolean;
  languages: LanguageCoverage[];
}

/** The API object `activate()` returns. */
export interface SaropaTranslateApi {
  readonly apiVersion: 1;
  getDailySummary(date: string): Promise<SaropaDailySummary | undefined>;
  getStatus(): Promise<TranslateStatus>;
  listProjects(): Promise<TranslateProject[]>;
  getProjectSummary(folder: string): Promise<TranslateProjectSummary | undefined>;
  getFindings(folder: string, filter?: FindingFilter): Promise<TranslateFinding[]>;
  coverageForFile(file: string): Promise<CatalogCoverage | undefined>;
  readonly onDidChangeStatus: SuiteEvent<TranslateStatus>;
}

/** A project the tool can name: an open folder or a registry entry. */
export interface KnownProject {
  name: string;
  folder: string;
  registered: boolean;
}

/** What the API reads from; extension.ts supplies the real ones. */
export interface SuiteDeps {
  t: Translate;
  now(): Date;
  /** The daemon status, or null when no daemon answers. */
  status(): Promise<StatusDoc | null>;
  /** Registered projects and the folders open in this window. */
  projects(): KnownProject[];
  /** The cached result of one check kind for a project folder (the data folder's ui-cache). */
  check<T>(folder: string, kind: CheckKind): CheckResult<T> | null;
  journal: DayJournal;
  /** Today's blocking setup gap (the prerequisite check), or null. */
  setupGap(): string | null;
  /** The Claude Code session that last edited an absolute file path (Saropa Chats), or null. */
  editedBy(file: string): Promise<EditedBy | null>;
  onStatus: SuiteEvent<TranslateStatus>;
}

/** The data of a result, or the last good data while a recheck fails. */
export function resultData<T>(result: CheckResult<T> | null): T | null {
  return result?.data ?? result?.lastGood?.data ?? null;
}

/** A whole, non-negative number. */
function n(value: unknown): number {
  return typeof value === "number" && Number.isFinite(value) && value > 0 ? Math.floor(value) : 0;
}

/** The status as siblings see it: copied field by field from jobs.v1 (no token, no paths). */
export function toStatus(doc: StatusDoc | null): TranslateStatus {
  if (!doc) {
    return { state: "offline", reason: null, current: null, queue: 0, model: null, jobs: [] };
  }
  const jobs = (doc.jobs || []).map((j) => ({ project: String(j.project), locales: (j.locales || []).map(String), state: String(j.state),
    done: n(j.done), failed: n(j.failed), total: n(j.total) }));
  return {
    state: doc.daemon.state, reason: doc.daemon.reason ?? null,
    current: doc.daemon.current ? { project: String(doc.daemon.current.project), locale: String(doc.daemon.current.locale) } : null,
    queue: jobs.filter((j) => j.state === "queued" || j.state === "waiting" || j.state === "running").length,
    model: doc.daemon.model ?? null, jobs,
  };
}

/** Per-language rows of a check. */
function languagesOf(check: ProjectCheck | null): LanguageCoverage[] {
  return (check?.languages || []).map((l) => ({ locale: l.locale, name: l.name || l.locale, total: n(l.total), clean: n(l.clean),
    warnings: n(l.warnings), broken: n(l.broken), missing: n(l.missing), cleanPct: Number(l.clean_pct) || 0 }));
}

/** One known project with its last check. */
export function projectOf(p: KnownProject, check: ProjectCheck | null, at: string | null): TranslateProject {
  return {
    name: check?.project?.name || p.name, folder: p.folder, registered: p.registered || !!check?.project?.registered,
    checkedAt: check ? at : null, source: check?.source?.locale || null,
    texts: n(check?.totals?.texts), broken: n(check?.totals?.broken), warnings: n(check?.totals?.warnings),
    missing: n(check?.totals?.missing), languages: languagesOf(check),
  };
}

/** The language a catalog file holds, from its name: the longest known tag set off by separators. */
export function localeOfFile(file: string, locales: string[]): string | null {
  const base = path.basename(file.replace(/\\/g, "/")).toLowerCase();
  const dir = file.replace(/\\/g, "/").toLowerCase().split("/");
  let best: string | null = null;
  for (const locale of locales) {
    // Files name a language as de, pt-BR or pt_BR; both spellings count.
    for (const tag of new Set([locale.toLowerCase(), locale.toLowerCase().replace(/-/g, "_")])) {
      const named = new RegExp(`(^|[._-])${tag.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")}([._]|$)`).test(base);
      const folder = dir.slice(0, -1).includes(tag);
      if ((named || folder) && (!best || tag.length > best.length)) {
        best = locale;
      }
    }
  }
  return best;
}

/** Make the API. Each member reads on call. */
export function createSuiteApi(deps: SuiteDeps): SaropaTranslateApi {
  /** The known project whose folder equals or contains a path. */
  const projectFor = (file: string): KnownProject | null => {
    const all = deps.projects();
    const exact = all.find((p) => samePath(p.folder, file));
    if (exact) {
      return exact;
    }
    // The deepest folder that contains the file (a project inside another one wins).
    return all.filter((p) => isInside(p.folder, file)).sort((a, b) => b.folder.length - a.folder.length)[0] || null;
  };
  const projectCheck = (folder: string) => deps.check<ProjectCheck>(folder, "project");

  return {
    apiVersion: SUITE_API_VERSION,

    async getDailySummary(date: string) {
      // A malformed date is a caller's mistake; the convention answers "no data" rather than throwing.
      if (!isDay(date)) {
        return undefined;
      }
      const today = dayKey(deps.now()) === date;
      return dailySummary(date, deps.journal.get(date), deps.t, today ? { setupGap: deps.setupGap() } : undefined);
    },

    async getStatus() {
      try {
        return toStatus(await deps.status());
      } catch {
        // A daemon that fails to answer is offline to a sibling.
        return toStatus(null);
      }
    },

    async listProjects() {
      return deps.projects().map((p) => {
        const result = projectCheck(p.folder);
        return projectOf(p, resultData(result), result?.at ?? null);
      });
    },

    async getProjectSummary(folder: string) {
      const p = typeof folder === "string" ? projectFor(folder) : null;
      if (!p || !samePath(p.folder, folder)) {
        return undefined;
      }
      const result = projectCheck(p.folder);
      const check = resultData(result);
      const review = resultData(deps.check<{ levels: { counts: Record<string, number>; strings: { sourceChanged: boolean | null }[] } | null }>(
        p.folder, "review"));
      return {
        ...projectOf(p, check, result?.at ?? null),
        releaseReady: check?.release ? !!check.release.ready : null,
        blockers: (check?.release?.blockers || []).map((b) => ({ kind: String(b.kind), count: n(b.count) })),
        unused: check?.totals ? (check.totals.unused ?? null) : null,
        approved: review?.levels ? levelCounts(review.levels).approved : null,
        outdated: review?.levels ? levelCounts(review.levels).outdated : null,
      };
    },

    async getFindings(folder: string, filter?: FindingFilter) {
      const p = typeof folder === "string" ? projectFor(folder) : null;
      const check = p && samePath(p.folder, folder) ? resultData(projectCheck(p.folder)) : null;
      if (!p || !check) {
        return [];
      }
      const limit = Math.min(MAX_FINDINGS, filter?.limit && filter.limit > 0 ? Math.floor(filter.limit) : MAX_FINDINGS);
      const all = findingsOf(check);
      const picked = all.filter((f) => (!filter?.severity?.length || filter.severity.includes(f.severity))
        && (!filter?.kind?.length || filter.kind.includes(f.kind))
        && (!filter?.locale || f.locale === filter.locale)).slice(0, limit);
      // Ask Chats once per catalog file, only for broken findings (the ones a hand edit causes).
      const asked = new Map<string, Promise<EditedBy | null>>();
      for (const f of picked) {
        if (f.severity !== "broken") {
          continue;
        }
        const rel = relativeFile(f.file);
        if (!rel) {
          continue;
        }
        if (!asked.has(rel)) {
          asked.set(rel, deps.editedBy(path.join(p.folder, ...rel.split("/"))).catch(() => null));
        }
        const who = await asked.get(rel)!;
        if (who) {
          f.editedBy = who;
        }
      }
      return picked;
    },

    async coverageForFile(file: string) {
      const p = typeof file === "string" ? projectFor(file) : null;
      const check = p ? resultData(projectCheck(p.folder)) : null;
      if (!p || !check) {
        return undefined;
      }
      const rel = relativeFile(path.relative(p.folder, file));
      if (!rel) {
        return undefined;
      }
      const languages = languagesOf(check);
      const project = check.project?.name || p.name;
      const sourceLocale = check.source?.locale || "en";
      if ((check.source?.files || []).some((s) => relativeFile(s.resource) === rel)) {
        return { file: rel, project, locale: sourceLocale, isSource: true, languages };
      }
      // A language file: the locale its problems name, else the one its name or folder carries.
      const fromProblems = (check.problems || []).find((x) => relativeFile(x.resource) === rel)?.locale;
      const locale = fromProblems || localeOfFile(rel, languages.map((l) => l.locale));
      const row = locale ? languages.find((l) => l.locale === locale) : undefined;
      return row ? { file: rel, project, locale: row.locale, isSource: false, languages: [row] } : undefined;
    },

    onDidChangeStatus: deps.onStatus,
  };
}

/** True when file is inside folder (not equal to it). */
function isInside(folder: string, file: string): boolean {
  const rel = path.relative(path.resolve(folder), path.resolve(file));
  return !!rel && !rel.startsWith("..") && !path.isAbsolute(rel);
}

/** Every finding of a check, problems first in the check's order, then hardcoded strings from Lints. */
export function findingsOf(check: ProjectCheck): TranslateFinding[] {
  const project = check.project?.name || "";
  const out: TranslateFinding[] = (check.problems || []).map((p) => ({
    id: p.id, kind: p.kind, severity: p.severity, file: p.resource, key: p.key, locale: p.locale, english: p.english,
    value: p.value ?? null, detail: p.detail || "", where: (p.where || []).map((w) => ({ file: w.file, line: n(w.line) })),
    command: "saropaTranslate.openFinding", args: { project, key: p.key, locale: p.locale, problemId: p.id },
  }));
  for (const u of check.not_in_catalog || []) {
    out.push({ id: u.id, kind: "not_in_catalog", severity: "warning", file: u.file, key: "", locale: check.source?.locale || "en",
      english: u.title, value: null, detail: u.detail, where: [{ file: u.file, line: u.line ?? 0 }],
      command: "saropaTranslate.openPage", args: { page: "problems", project } });
  }
  return out;
}

/**
 * Every project in the hub registry (registry.v1: {"projects": {name: {"path": ...}}}), read the way
 * project.registeredName reads it: the first registry file that exists wins; a damaged one lists none.
 */
export function registeredProjects(data: string, read: (file: string) => string | null): KnownProject[] {
  for (const name of REGISTRY_FILES) {
    const body = read(path.join(data, name));
    if (body === null) {
      continue;
    }
    try {
      const doc = JSON.parse(body) as { projects?: Record<string, { path?: unknown }> };
      return Object.entries(doc.projects || {}).filter(([, p]) => typeof p?.path === "string")
        .map(([projectName, p]) => ({ name: projectName, folder: p.path as string, registered: true }));
    } catch {
      return [];
    }
  }
  return [];
}

/** Registered projects first, then open folders that are not registered (each folder once). */
export function knownProjects(registered: KnownProject[], open: { name: string; folder: string }[]): KnownProject[] {
  const out = [...registered];
  for (const o of open) {
    if (!out.some((p) => samePath(p.folder, o.folder))) {
      out.push({ ...o, registered: false });
    }
  }
  return out;
}
