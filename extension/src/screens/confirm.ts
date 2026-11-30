/*
 * Inline confirmations (style guide 2.5 and 7.3: no pop-up dialogs; a write shows what changes in a
 * bar with the action's own label and Cancel).
 *
 * Why the extension issues and checks the id: the confirm click is the only path that may hand the
 * owner go-ahead to a child (contract C-C). A screen could send any message, so a confirm counts only
 * when its id is the one this store issued for that tab, is still open, and is used once.
 *
 * No vscode import.
 */
import { ConfirmView, TabId } from "./protocol";
import { ConfirmRequest } from "./tab";

/** One open confirmation. */
interface Pending {
  id: string;
  tab: TabId;
  request: ConfirmRequest;
}

/** Issues, shows and redeems confirmation ids. One open confirmation per tab. */
export class ConfirmStore {
  private readonly open = new Map<TabId, Pending>();

  /** @param newId a source of unguessable ids (crypto in the extension, a counter in tests). */
  constructor(private readonly newId: () => string) {}

  /** Open a confirmation for a tab, replacing any open one there; returns its id. */
  issue(tab: TabId, request: ConfirmRequest): string {
    const id = this.newId();
    this.open.set(tab, { id, tab, request });
    return id;
  }

  /** The bar a tab shows now, or null. The controller's data stays here; only text goes to the screen. */
  view(tab: TabId): ConfirmView | null {
    const p = this.open.get(tab);
    return p ? { id: p.id, text: p.request.text, action: p.request.action } : null;
  }

  /**
   * Redeem a click: the request when the id is the open one of this tab, else null. Used once, so a
   * replayed message does nothing.
   */
  take(tab: TabId, id: string): ConfirmRequest | null {
    const p = this.open.get(tab);
    if (!p || p.id !== id) {
      return null;
    }
    this.open.delete(tab);
    return p.request;
  }

  /** Cancel: close the tab's bar when the id matches. True when something closed. */
  cancel(tab: TabId, id: string): boolean {
    const p = this.open.get(tab);
    if (!p || p.id !== id) {
      return false;
    }
    this.open.delete(tab);
    return true;
  }

  /** Close every bar (another folder is the project: a question about the old one must not be answered). */
  clear(): void {
    this.open.clear();
  }
}

/**
 * One-click actions: a button that acts on its first click, without an inline confirm bar, yet still
 * counts as the person's click the way a confirm button does (owner ruling: Allow Changes and its undo
 * are one click each).
 *
 * Why a token and not a plain op: an op is any message a screen sends, and the host treats it as no
 * click (ctx.clicked false). A one-click action is redeemed like a confirm: the extension issued the
 * token for this tab and action, the screen sends it back only from a real click, and it is used once.
 * The token stays the same while the action is the same, so a redraw just before the click does not
 * make the click stale and swallow it.
 */
export class OneClickStore {
  /** Tab -> action key -> the standing token and the data it carries back. */
  private readonly open = new Map<TabId, Map<string, { id: string; data: unknown; same: string }>>();

  constructor(private readonly newId: () => string) {}

  /**
   * The token for one action of a tab. The same key and data keep the token the screen already has;
   * changed data (another project, the other direction) gets a new one, so an old token cannot act on
   * what the screen no longer shows.
   */
  standing(tab: TabId, key: string, data: unknown): string {
    const forTab = this.open.get(tab) ?? new Map();
    this.open.set(tab, forTab);
    const same = JSON.stringify(data ?? null);
    const held = forTab.get(key);
    if (held && held.same === same) {
      return held.id;
    }
    const id = this.newId();
    forTab.set(key, { id, data, same });
    return id;
  }

  /** Redeem a click: the action's data when the id is a standing token of this tab, else null. Used once. */
  take(tab: TabId, id: string): { data: unknown } | null {
    const forTab = this.open.get(tab);
    if (!forTab) {
      return null;
    }
    for (const [key, held] of forTab) {
      if (held.id === id) {
        forTab.delete(key);
        return { data: held.data };
      }
    }
    return null;
  }

  /** Drop every token (another folder is the project: an action on the old one must not run). */
  clear(): void {
    this.open.clear();
  }
}

/**
 * Opaque tokens for files a screen may open (openRef). The screen never sends a path; it can only
 * name a token the extension issued, so a page script cannot open an arbitrary file.
 */
export class RefStore {
  private readonly refs = new Map<string, { file: string; line?: number }>();
  /** Bound so a long session does not keep every token ever made. */
  private static readonly MAX = 5000;

  constructor(private readonly newId: () => string) {}

  /** A token for this file and line. The same file and line get the same token while it is kept. */
  issue(file: string, line?: number): string {
    for (const [token, ref] of this.refs) {
      if (ref.file === file && ref.line === line) {
        return token;
      }
    }
    // The oldest token goes first when the store is full (Map keeps insertion order).
    if (this.refs.size >= RefStore.MAX) {
      const oldest = this.refs.keys().next().value;
      if (oldest !== undefined) {
        this.refs.delete(oldest);
      }
    }
    const token = this.newId();
    this.refs.set(token, { file, line });
    return token;
  }

  /** The file behind a token, or null for a token this store never issued. */
  resolve(token: string): { file: string; line?: number } | null {
    return this.refs.get(token) || null;
  }

  clear(): void {
    this.refs.clear();
  }
}
