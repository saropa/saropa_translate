/*
 * Saropa Chats (WS26 design 8): which Claude Code session edited a catalog file.
 *
 * A broken text in a language file is often a hand edit, and a hand edit is often an agent's. Saropa
 * Chats indexes Claude Code transcripts and answers `chatsForFile(absolutePath)` with the sessions
 * that read or edited the file (its docs/API.md, version 1). Translate names the newest session that
 * edited the file, with the command that resumes it, beside the finding.
 *
 * Read only and optional: without Chats, or while its index is still building, nothing is shown.
 * No vscode import: the API object is handed in, so the tests use a fake.
 */
import { reportError, t } from "../errorReport";

/** Saropa Chats' extension id (its package.json publisher and name). */
export const CHATS_EXTENSION = "saropa.claude-chat-explorer";
/** Longest wait for one answer; a slow index must never hold up an audit or an API call. */
export const CHATS_TIMEOUT_MS = 3000;

/** The session that last edited a file. */
export interface EditedBy {
  /** The Claude Code session id. */
  id: string;
  title: string;
  /** ISO time the session was last used. */
  last: string | null;
  /** The command that resumes the session in a terminal. */
  resume: string;
}

/** The part of Chats' API used here. */
export interface ChatsApi {
  apiVersion?: number;
  chatsForFile?: (file: string) => Promise<unknown>;
}

/** Chats' API when it speaks version 1 and has chatsForFile; otherwise null (an older or newer shape is not guessed at). */
export function usableChats(exports: unknown): ChatsApi | null {
  const api = exports as ChatsApi | null | undefined;
  return api && api.apiVersion === 1 && typeof api.chatsForFile === "function" ? api : null;
}

/** A promise that gives up after ms with the fallback value. */
export function withTimeout<T>(work: Promise<T>, ms: number, fallback: T): Promise<T> {
  return new Promise((resolve) => {
    const timer = setTimeout(() => resolve(fallback), ms);
    work.then((value) => {
      clearTimeout(timer);
      resolve(value);
    }, (err: unknown) => {
      clearTimeout(timer);
      // A failed lookup is the same as no answer: the finding shows without the session. The cause goes to the log
      // (quiet: the finding is complete without the session).
      reportError("chats lookup", err, { quiet: true, severity: "warning", what: t("Saropa Chats did not answer.") });
      resolve(fallback);
    });
  });
}

/** Session ids are plain tokens; anything else is not put into a command line. */
const SAFE_ID = /^[A-Za-z0-9_-]{1,100}$/;

/** The newest editing session in a ChatsForFile answer, or null (also while Chats is still indexing). */
export function newestEditor(answer: unknown): EditedBy | null {
  const a = answer as { indexing?: unknown; items?: unknown } | null;
  // While the first index build runs, the answer is empty and not final.
  if (!a || a.indexing === true || !Array.isArray(a.items)) {
    return null;
  }
  let best: { id: string; title: string; last: number } | null = null;
  for (const raw of a.items) {
    const item = raw as { id?: unknown; title?: unknown; edited?: unknown; last?: unknown } | null;
    // Only sessions that edited the file; a read is not a cause.
    if (!item || item.edited !== true || typeof item.id !== "string" || !SAFE_ID.test(item.id)) {
      continue;
    }
    const last = typeof item.last === "number" && Number.isFinite(item.last) ? item.last : 0;
    if (!best || last > best.last) {
      best = { id: item.id, title: typeof item.title === "string" ? item.title.slice(0, 200) : "", last };
    }
  }
  return best ? { id: best.id, title: best.title || best.id, last: best.last ? new Date(best.last).toISOString() : null,
    resume: `claude --resume ${best.id}` } : null;
}

/** Ask Chats about one file; null when Chats is absent, slow, failing or has no editing session. */
export async function editedBy(api: ChatsApi | null, file: string, ms = CHATS_TIMEOUT_MS): Promise<EditedBy | null> {
  if (!api?.chatsForFile) {
    return null;
  }
  let call: Promise<unknown>;
  try {
    call = Promise.resolve(api.chatsForFile(file));
  } catch {
    // A sibling that throws synchronously is treated as absent.
    return null;
  }
  return newestEditor(await withTimeout(call, ms, null));
}
