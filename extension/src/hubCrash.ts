/*
 * The hub's crash envelope, as the extension reads it (hub/crash.py, daemon/server.py).
 *
 * Two shapes carry the same plain words:
 *   - a CLI command that crashed (exit code 70): `--json` commands print
 *     {"ok": false, "v": 1, "cause": {code, what, why, todo}, "detail": "...", "log": "<path or null>", "exit_code": 70}
 *     on stdout, and a person's console gets the same words on stderr; the traceback only goes to the hub's errors log;
 *   - the helper's HTTP 500: {"ok": false, "kind": "...", "error": {"code", "problems", "cause": {code, reference, log,
 *     what, why, todo}}}.
 *
 * Why this module exists: both used to reach a screen as a raw traceback tail or as "http-500". A screen now words a
 * hub crash with the hub's own what / why / todo in the card that was clicked and in the one notification, and the
 * log path and reference stay clickable. Everything read here is untrusted text: only strings pass, cut and cleaned.
 *
 * No vscode import and no state, so every rule has a unit test with fixture envelopes.
 */
import { redact, stripAnsi } from "./logFile";

/** The exit code of a hub command that crashed (hub/crash.py EXIT_CRASH): distinct from usage (2) and a stop (130). */
export const HUB_CRASH_EXIT = 70;
/** The longest sentence kept from an envelope: the hub's words are short, so a longer one is not its own. */
const MAX_WORDS = 400;

/** One hub crash, in words a person can read. */
export interface HubCrash {
  /** The hub's cause code ("file_locked", "helper_request_failed", "unknown"). */
  code: string;
  /** What failed, one sentence. */
  what: string;
  /** Why, one sentence. */
  why: string;
  /** What to do, one sentence. */
  todo: string;
  /** The one-line technical detail (never a traceback); empty when the hub gave none. */
  detail: string;
  /** The hub's errors log holding the traceback, or null. */
  log: string | null;
  /** The exit code the envelope names (70 for a crash); null for the daemon's 500. */
  exitCode: number | null;
  /** The reference the helper repeats in its log (daemon 500 only). */
  reference: string;
}

/** A string field, cleaned of color codes and keys and cut; "" for anything else. */
function words(value: unknown): string {
  return typeof value === "string" ? redact(stripAnsi(value)).replace(/\s+/g, " ").trim().slice(0, MAX_WORDS) : "";
}

/** A sentence closed with a period, so the next sentence does not run into it. */
function sentence(text: string): string {
  return text && !/[.!?]$/.test(text) ? `${text}.` : text;
}

/**
 * The crash a cause record names, or null when it names none. A cause needs at least a `what` or a `why`: a record with
 * neither would draw an empty card. `rest` carries the fields of the envelope around it (detail, log, exit_code).
 */
export function crashFromCause(cause: unknown, rest: { detail?: unknown; log?: unknown; exit_code?: unknown } = {}): HubCrash | null {
  if (!cause || typeof cause !== "object") {
    return null;
  }
  const c = cause as Record<string, unknown>;
  const what = words(c.what);
  const why = words(c.why);
  if (!what && !why) {
    return null;
  }
  // The log path is the cause's own (daemon 500) or the envelope's (CLI crash); null when neither is a string.
  const log = typeof c.log === "string" && c.log ? c.log : typeof rest.log === "string" && rest.log ? rest.log : null;
  const exit = typeof rest.exit_code === "number" && Number.isFinite(rest.exit_code) ? rest.exit_code : null;
  return { code: words(c.code) || "unknown", what, why, todo: words(c.todo), detail: words(rest.detail), log, exitCode: exit,
    reference: words(c.reference) };
}

/**
 * The crash an already parsed value carries: the CLI envelope (`cause` beside `ok: false`) or the daemon's error envelope
 * (`error.cause`). Null for anything else, including a successful answer and a refusal with no cause.
 */
export function crashFromValue(value: unknown): HubCrash | null {
  if (!value || typeof value !== "object") {
    return null;
  }
  const doc = value as { ok?: unknown; cause?: unknown; error?: unknown; detail?: unknown; log?: unknown; exit_code?: unknown };
  // Only a failure envelope: a success that happens to carry a "cause" field is not a crash.
  if (doc.ok !== false) {
    return null;
  }
  if (doc.cause) {
    return crashFromCause(doc.cause, doc);
  }
  const inner = doc.error && typeof doc.error === "object" ? (doc.error as { cause?: unknown }).cause : undefined;
  return crashFromCause(inner, doc);
}

/**
 * The crash a command's stdout carries: the whole text as JSON, else its last line (a command may print progress first).
 * Never throws; null when there is no envelope.
 */
export function crashFromText(text: string | undefined | null): HubCrash | null {
  const body = (text || "").trim();
  if (!body || body.length > 1_000_000) {
    return null;
  }
  const attempts = [body];
  const last = body.split(/\r?\n/).filter((l) => l.trim()).pop();
  if (last && last !== body) {
    attempts.push(last.trim());
  }
  for (const attempt of attempts) {
    // A cheap check first: most output is not an envelope and parsing a large non-JSON text is wasted work.
    if (!attempt.startsWith("{")) {
      continue;
    }
    try {
      const crash = crashFromValue(JSON.parse(attempt));
      if (crash) {
        return crash;
      }
    } catch {
      // Not JSON: the next attempt (the last line) or no crash. The caller reports unreadable output on its own path.
    }
  }
  return null;
}

/** The crash's what and why as one paragraph (the sentence a card or toast starts with). */
export function crashSentence(crash: HubCrash): string {
  return [sentence(crash.what), sentence(crash.why)].filter(Boolean).join(" ");
}

/** What, why and todo as one paragraph: the whole text of a card or toast. */
export function crashText(crash: HubCrash): string {
  return [crashSentence(crash), sentence(crash.todo)].filter(Boolean).join(" ");
}
