/*
 * Saropa Capture (WS26 design 6): an integration provider registered through Capture's
 * `registerIntegrationProvider` (its api-types.ts, apiVersion 2).
 *
 *   - Session start: one header line with the project's translation state (clean share, languages,
 *     when it was checked), so a log says which catalogs the app ran with.
 *   - Session end: the log's missing-translation lines (a key the app asked for and no catalog had)
 *     matched to keys, handed back as meta `saropa-translate` and a sidecar `<log>.translate.json`,
 *     each with the deep link that opens the finding.
 *
 * Capture's contributions today are header, meta and sidecar; turning the sidecar into Capture
 * signals is a Capture change (WS26 task 5). Read only: the provider never writes a catalog.
 * No vscode import: the provider receives plain objects, and Capture's API is handed in.
 */
import { ProjectCheck } from "../checks/types";
import { Translate } from "../types";

/** Capture's extension id (its manifest's; the Suite pack's old `saropa.saropa-capture` was an unpublished duplicate). */
export const CAPTURE_EXTENSIONS = ["saropa.saropa-log-capture"] as const;
/** The provider id and the meta key. */
export const PROVIDER_ID = "saropaTranslate";
export const META_KEY = "saropa-translate";
/** Most of the log read at session end (its tail; a long session's newest lines are the ones that matter). */
export const MAX_LOG_BYTES = 8 * 1024 * 1024;
/** Most distinct missing keys reported per session. */
export const MAX_KEYS = 200;

/** Missing-translation messages of the common Flutter and web localization libraries. */
const PATTERNS: { re: RegExp; key: number; locale?: number }[] = [
  // easy_localization: "[Easy Localization] [WARNING] Localization key [home.title] not found"
  { re: /Localization key \[([^\]\s]{1,200})\] not found/g, key: 1 },
  // intl / Intl.message lookups: 'Missing message: "homeTitle" for locale: "de"'
  { re: /Missing message:?\s*"([^"\s]{1,200})"\s*for locale:?\s*"?([A-Za-z]{2,3}(?:[_-][A-Za-z0-9]{2,8})*)"?/g, key: 1, locale: 2 },
  // i18next and similar: 'missingKey de translation home.title'
  { re: /missingKey\s+([A-Za-z]{2,3}(?:[_-][A-Za-z0-9]{2,8})*)\s+\S+\s+([^\s]{1,200})/g, key: 2, locale: 1 },
  // Generic: 'Translation key "home.title" not found' / "No translation found for key 'x'"
  // A "[" needs no backslash inside a character class; "]" does.
  { re: /[Tt]ranslation (?:key|for key) ["'[]([^"'\]\s]{1,200})["'\]] (?:not found|is missing)/g, key: 1 },
  { re: /[Nn]o translation found for (?:key )?["'[]([^"'\]\s]{1,200})["'\]]/g, key: 1 },
];

/** One missing key the log named. */
export interface MissingInLog {
  key: string;
  locale: string | null;
  count: number;
  /** 1-based line of its first appearance in the text read. */
  line: number;
}

/** The missing keys in a log text, first appearance order, at most MAX_KEYS. */
export function missingKeysInLog(text: string): MissingInLog[] {
  const found = new Map<string, MissingInLog>();
  const lines = text.split(/\r?\n/);
  for (let i = 0; i < lines.length; i += 1) {
    const line = lines[i];
    // Most lines are not about translations; a cheap test skips them before the regular expressions.
    if (!/[Ll]ocali[sz]ation key|Missing message|missingKey|[Tt]ranslation/.test(line)) {
      continue;
    }
    for (const p of PATTERNS) {
      p.re.lastIndex = 0;
      for (const m of line.matchAll(p.re)) {
        const key = m[p.key];
        const locale = p.locale ? m[p.locale] : null;
        const id = `${key}\u001f${locale ?? ""}`;
        const hit = found.get(id);
        if (hit) {
          hit.count += 1;
        } else if (found.size < MAX_KEYS) {
          found.set(id, { key, locale, count: 1, line: i + 1 });
        }
      }
    }
  }
  return [...found.values()];
}

/** The session header line for a project's last check, or null when there is none. */
export function headerLine(check: ProjectCheck | null, at: string | null, t: Translate): string | null {
  if (!check || !check.totals || check.state === "failed" || check.state === "no_files") {
    return null;
  }
  const langs = check.languages || [];
  const total = langs.reduce((s, l) => s + (l.total || 0), 0);
  const clean = langs.reduce((s, l) => s + (l.clean || 0), 0);
  const pct = total ? Math.floor((clean / total) * 1000) / 10 : 100;
  return t("Saropa Translate: {pct}% of texts clean in {languages} languages ({broken} translated wrongly, {missing} not translated yet), checked {when}.",
    { pct, languages: check.totals.languages || 0, broken: check.totals.broken || 0, missing: check.totals.missing || 0,
      when: at || check.generated_at || "" });
}

/** The plain shapes of Capture's integration contexts this provider reads. */
interface StartContext {
  workspaceFolder?: { uri?: { fsPath?: string } };
}
interface EndContext extends StartContext {
  logUri?: { fsPath?: string };
  baseFileName?: string;
}

/** A Capture contribution (header, meta or sidecar). */
export type Contribution =
  | { kind: "header"; lines: string[] }
  | { kind: "meta"; key: string; payload: unknown }
  | { kind: "sidecar"; filename: string; content: string; contentType: "json" };

/** What the provider needs from the extension. */
export interface CaptureDeps {
  t: Translate;
  /** The last project check of a workspace folder, with its time, or null. */
  check(folder: string): { data: ProjectCheck; at: string } | null;
  /** The tail of a log file, at most MAX_LOG_BYTES; null when it cannot be read. */
  readLog(file: string): Promise<string | null>;
}

/** Capture's provider object. */
export function captureProvider(deps: CaptureDeps) {
  const folderOf = (ctx: StartContext) => ctx?.workspaceFolder?.uri?.fsPath || null;
  return {
    id: PROVIDER_ID,
    /** On only for a folder the tool has checked: other projects get no Translate line. */
    isEnabled(ctx: StartContext): boolean {
      const folder = folderOf(ctx);
      return !!folder && deps.check(folder) !== null;
    },
    onSessionStartSync(ctx: StartContext): Contribution[] | undefined {
      const folder = folderOf(ctx);
      const hit = folder ? deps.check(folder) : null;
      const line = hit ? headerLine(hit.data, hit.at, deps.t) : null;
      return line ? [{ kind: "header", lines: [line] }] : undefined;
    },
    async onSessionEnd(ctx: EndContext): Promise<Contribution[] | undefined> {
      const folder = folderOf(ctx);
      const log = ctx?.logUri?.fsPath;
      const hit = folder ? deps.check(folder) : null;
      if (!hit || !log) {
        return undefined;
      }
      const text = await deps.readLog(log).catch(() => null);
      const missing = text ? missingKeysInLog(text) : [];
      if (!missing.length) {
        return undefined;
      }
      const project = hit.data.project?.name || "";
      const items = missing.map((m) => ({ ...m, command: "saropaTranslate.openFinding",
        args: { project, key: m.key, ...(m.locale ? { locale: m.locale } : {}) } }));
      const payload = { project, missing: items };
      const base = (ctx.baseFileName || "session").replace(/[\\/]/g, "_");
      return [
        { kind: "meta", key: META_KEY, payload },
        { kind: "sidecar", filename: `${base}.translate.json`, content: JSON.stringify(payload, null, 2), contentType: "json" },
      ];
    },
  };
}

/**
 * Capture's API when it speaks version 2 or later and can take a provider, else null.
 * Fix: only exactly 2 was accepted, so the provider never joined Capture's version 3, which only adds to 2.
 */
export function usableCapture(exports: unknown): { registerIntegrationProvider(p: unknown): { dispose(): unknown } } | null {
  const api = exports as { apiVersion?: unknown; registerIntegrationProvider?: unknown } | null | undefined;
  return api && typeof api.apiVersion === "number" && api.apiVersion >= 2 && typeof api.registerIntegrationProvider === "function"
    ? api as { registerIntegrationProvider(p: unknown): { dispose(): unknown } } : null;
}
