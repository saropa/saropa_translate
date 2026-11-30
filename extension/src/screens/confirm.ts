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
