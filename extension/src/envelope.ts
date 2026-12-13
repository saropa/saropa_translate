/*
 * The Saropa Diagnostic Envelope (WS26 design 4 and 5): the file format the Saropa Suite tools use
 * to hand each other problems with a place, a severity and a fix.
 *
 *     <workspace>/.saropa/diagnostics/<source>.json
 *     {schemaVersion: 1, producer: {name, version}, generatedAt, diagnostics: [...]}
 *
 * Saropa Drift Advisor owns the schema (its plan 67, section 2); Capture and Lints keep local copies.
 * The rules every copy follows: strings are localized by the producer, `location.file` is
 * workspace-relative (never an absolute home path), consumers ignore unknown fields, refuse a higher
 * `schemaVersion`, and drop a diagnostic whose source or category they do not know. So `translate`
 * and `i18n` show in a sibling only after its copy lists them (WS26 task 5, in the sibling repos).
 *
 * Producer: after each project check, one diagnostic per broken text, written to translate.json.
 * It is the one file the extension writes into a project (setting saropaTranslate.writeEnvelope),
 * and never into a protected project.
 * Consumer: Saropa Lints' lints.json, for its hardcoded-string rules (texts in code that belong in a
 * catalog), shown in Audit > Problems as "Not in a catalog yet".
 *
 * No vscode import; file access is injected.
 */
import * as crypto from "crypto";
import * as path from "path";

import { ProblemKind, ProjectCheck } from "./checks/types";
import { EditedBy } from "./siblings/chats";
import { Translate } from "./types";

/** The highest envelope version this copy reads and the one it writes. */
export const ENVELOPE_SCHEMA_VERSION = 1;
/** The folder every Suite tool shares, under the workspace folder. */
export const DIAGNOSTICS_DIR = [".saropa", "diagnostics"] as const;
/** This tool's source tag, category and file name (added to the canonical lists by WS26 task 5). */
export const TRANSLATE_SOURCE = "translate";
export const I18N_CATEGORY = "i18n";
export const TRANSLATE_FILE = "translate.json";
/** Saropa Lints' file, read for hardcoded strings. */
export const LINTS_FILE = "lints.json";
/** The producer name siblings see. */
export const PRODUCER = "saropa-translate";
/** The deep link each translate diagnostic offers (public, never renamed). */
export const FINDING_COMMAND = "saropaTranslate.openFinding";
/** Most diagnostics written or read; a project with more broken texts needs the Problems tab, not a sibling's list. */
export const MAX_DIAGNOSTICS = 500;

/** Saropa Lints rules that flag a user-facing text written in code instead of a catalog. */
export const HARDCODED_RULES: readonly string[] = ["avoid_hardcoded_strings_in_ui", "avoid_hardcoded_locale_strings",
  "avoid_hardcoded_app_name"];

/** One diagnostic, the shared shape (Capture's saropa-diagnostic-envelope.ts, section 2.1). */
export interface EnvelopeDiagnostic {
  id: string;
  source: string;
  severity: "error" | "warning" | "info";
  category: string;
  title: string;
  detail?: string;
  ruleId?: string;
  location?: { file?: string; line?: number; column?: number };
  fix?: { kind: "quickFix" | "command" | "doc"; title: string; command?: string; args?: unknown[] };
  docUri?: string;
  timestamp?: string;
}

/** The file shape. */
export interface Envelope {
  schemaVersion: number;
  producer: { name: string; version: string };
  generatedAt: string;
  diagnostics: EnvelopeDiagnostic[];
}

/** The envelope file of one source in a workspace folder. */
export function envelopeFile(folder: string, file: string): string {
  return path.join(folder, ...DIAGNOSTICS_DIR, file);
}

/** The words for each problem kind, as the envelope's title shows them. */
export function kindLabel(kind: ProblemKind | string, t: Translate): string {
  switch (kind) {
    case "placeholder_changed": return t("Placeholder changed");
    case "plural_broken": return t("Plural forms broken");
    case "markup_broken": return t("Markup broken");
    case "english_left": return t("English left untranslated");
    case "garbage": return t("Unreadable text");
    case "brand_changed": return t("Brand name changed");
    case "script_wrong": return t("Wrong writing system");
    case "outdated": return t("English changed since translated");
    case "missing": return t("Missing translation");
    default: return t("Translation problem");
  }
}

/**
 * A project-relative path in forward slashes, or undefined when it is absolute or leaves the folder
 * (the envelope never carries an absolute path, so a home folder never reaches another tool).
 */
export function relativeFile(file: string): string | undefined {
  const forward = file.replace(/\\/g, "/");
  if (!forward || forward.startsWith("/") || /^[A-Za-z]:/.test(forward) || forward.split("/").includes("..")) {
    return undefined;
  }
  return forward.replace(/^\.\//, "");
}

/**
 * The hub's 1-based line of a finding (project-check.v1 "Key lines"), or undefined when it has none.
 *
 * Fix: the extension used to search the catalog text for the key, which landed on the wrong line for an
 * ARB key named first in a value or an `@key` block, a nested leaf whose name repeats under another
 * parent, or a key written with escapes, and read every broken file again. The hub now gives the line
 * from the parser that read the file. A document from an older tool version has no `line`, and a missing
 * text or language file has `null`: the place is then the file alone, never a guessed line.
 */
export function hubLine(row: { line?: unknown }): number | undefined {
  const line = row.line;
  // Only a whole positive number is a line; anything else from an untrusted or older document is unknown.
  return typeof line === "number" && Number.isInteger(line) && line > 0 ? line : undefined;
}

/** What building an envelope needs besides the check. */
export interface BuildOptions {
  version: string;
  now: Date;
  t: Translate;
  /** The session that last edited each catalog (Saropa Chats), by resource. */
  editors?: ReadonlyMap<string, EditedBy>;
}

/** The translate envelope of one project check: one error per broken text, capped at MAX_DIAGNOSTICS. */
export function buildEnvelope(check: ProjectCheck, o: BuildOptions): Envelope {
  const diagnostics: EnvelopeDiagnostic[] = [];
  const project = check.project?.name || "";
  for (const p of check.problems || []) {
    // Only the hard findings: a warning or a missing text is the Problems tab's business, not a sibling's.
    if (p.severity !== "broken" || diagnostics.length >= MAX_DIAGNOSTICS) {
      continue;
    }
    // The hub's `file` when it gives one; older documents name the language file only as `resource`.
    const file = relativeFile(p.file || p.resource);
    const editor = o.editors?.get(p.resource);
    const language = (check.languages || []).find((l) => l.locale === p.locale)?.name || p.locale;
    const detailParts = [p.detail || ""];
    if (editor) {
      detailParts.push(o.t("Last edited in the Claude Code session \"{title}\" ({resume}).", { title: editor.title, resume: editor.resume }));
    }
    diagnostics.push({
      id: `translate:${p.id}`,
      source: TRANSLATE_SOURCE,
      severity: "error",
      category: I18N_CATEGORY,
      title: o.t("{kind} in {language}: {key}", { kind: kindLabel(p.kind, o.t), language, key: p.key }),
      detail: detailParts.filter(Boolean).join(" ") || undefined,
      ruleId: p.kind,
      // No line from the hub: the file alone (a sibling opens it at the top), never a guessed line.
      location: file ? { file, line: hubLine(p) } : undefined,
      // The project by name, never by folder: the file must hold no absolute path (openFinding maps it back).
      fix: { kind: "command", title: o.t("Open in Saropa Translate"), command: FINDING_COMMAND,
        args: [{ project, key: p.key, locale: p.locale, problemId: p.id }] },
      timestamp: check.generated_at,
    });
  }
  return { schemaVersion: ENVELOPE_SCHEMA_VERSION, producer: { name: PRODUCER, version: o.version }, generatedAt: o.now.toISOString(),
    diagnostics };
}

/** The file operations writing needs. */
export interface EnvelopeFs {
  read(file: string): string | null;
  write(file: string, body: string): void;
  mkdir(folder: string): void;
  rename(from: string, to: string): void;
}

/**
 * Write the envelope when it says something new. Skipped when the diagnostics equal the file's (only
 * the time would change, and a write wakes every sibling watching the folder), and when there is
 * nothing to report and no file yet (a clean project gets no .saropa folder from this tool).
 * Returns true when the file was written.
 */
export function writeEnvelope(folder: string, envelope: Envelope, fsx: EnvelopeFs): boolean {
  const file = envelopeFile(folder, TRANSLATE_FILE);
  const before = fsx.read(file);
  if (before === null && envelope.diagnostics.length === 0) {
    return false;
  }
  if (before !== null) {
    try {
      const old = JSON.parse(before) as Envelope;
      if (JSON.stringify(old.diagnostics) === JSON.stringify(envelope.diagnostics)) {
        return false;
      }
    } catch {
      // A damaged file is replaced.
    }
  }
  fsx.mkdir(path.dirname(file));
  // Written beside and renamed, so a sibling reading now never sees half a file.
  const partial = `${file}.${process.pid}.tmp`;
  fsx.write(partial, JSON.stringify(envelope, null, 2) + "\n");
  fsx.rename(partial, file);
  return true;
}

/** One hardcoded string Saropa Lints found: a text in code that belongs in a catalog. */
export interface NotInCatalog {
  /** A stable row id (`l-` and a hash of the Lints id). */
  id: string;
  /** Project-relative file and 1-based line. */
  file: string;
  line: number | null;
  /** Lints' own localized title. */
  title: string;
  detail: string;
  ruleId: string;
}

/** True when an envelope version can be read by this copy (a single whole number, 1 up to ours). */
export function readableVersion(value: unknown): boolean {
  return typeof value === "number" && Number.isInteger(value) && value >= 1 && value <= ENVELOPE_SCHEMA_VERSION;
}

/** A short plain text from an untrusted value. */
function plain(value: unknown, max: number): string {
  return typeof value === "string" ? value.replace(/[\r\n\t]+/g, " ").trim().slice(0, max) : "";
}

/**
 * The hardcoded strings in a lints.json text, or [] when the file is unreadable, of a higher version,
 * or holds none. Tolerant: unknown fields are ignored, a diagnostic without a usable workspace-relative
 * place is skipped.
 */
export function readLintsStrings(text: string | null): NotInCatalog[] {
  if (!text) {
    return [];
  }
  let doc: { schemaVersion?: unknown; diagnostics?: unknown };
  try {
    doc = JSON.parse(text);
  } catch {
    // Lints may be writing the file right now; the next check reads it again.
    return [];
  }
  if (!doc || !readableVersion(doc.schemaVersion) || !Array.isArray(doc.diagnostics)) {
    return [];
  }
  const out: NotInCatalog[] = [];
  for (const raw of doc.diagnostics) {
    const d = raw as Record<string, unknown> | null;
    // Lints marks its Localization pack "i18n"; only its hardcoded-text rules mean "belongs in a catalog".
    const hardcoded = typeof d?.ruleId === "string"
      && (HARDCODED_RULES.includes(d.ruleId) || (d.category === "i18n" && d.ruleId.includes("hardcoded")));
    if (!d || d.source !== "lints" || !hardcoded) {
      continue;
    }
    const loc = d.location as { file?: unknown; line?: unknown } | undefined;
    const file = typeof loc?.file === "string" ? relativeFile(loc.file) : undefined;
    if (!file) {
      continue;
    }
    const line = typeof loc?.line === "number" && Number.isInteger(loc.line) && loc.line > 0 ? loc.line : null;
    const lintsId = plain(d.id, 300) || `${d.ruleId}:${file}:${line ?? ""}`;
    out.push({ id: "l-" + crypto.createHash("sha256").update(lintsId).digest("hex").slice(0, 16), file, line,
      title: plain(d.title, 200) || String(d.ruleId), detail: plain(d.detail, 400), ruleId: d.ruleId as string });
    if (out.length >= MAX_DIAGNOSTICS) {
      break;
    }
  }
  return out;
}
