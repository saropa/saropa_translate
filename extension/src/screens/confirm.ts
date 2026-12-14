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
    return p ? { id: p.id, text: p.request.text, action: p.request.action, anchor: p.request.anchor } : null;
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

  /**
   * The id of the tab's open question when it is a direct one (ConfirmRequest.direct), else null. The host
   * redeems it right after the op handler that asked it, so the button's own click is the go-ahead.
   */
  directId(tab: TabId): string | null {
    const p = this.open.get(tab);
    return p && p.request.direct ? p.id : null;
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
  /**
   * Tab -> action key -> the standing token and the data it carries back. `spent` marks a token whose
   * click is being acted on: it keeps standing (the screen's button keeps its token and shows busy)
   * but never acts again; settle() retires it when the action ends.
   */
  private readonly open = new Map<TabId, Map<string, { id: string; data: unknown; same: string; spent: boolean }>>();
  /**
   * Tab -> token -> action key, for tokens that no longer act (used, or replaced by a redraw). A click
   * on one is stale, not forged: the screen showed that button, so the person gets a visible line.
   */
  private readonly retired = new Map<TabId, Map<string, string>>();
  /** Tab -> action keys whose last click arrived with a stale token (the tab says so once). */
  private readonly stale = new Map<TabId, Set<string>>();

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
    // Same action as the screen already shows (also while its click runs): the same token.
    if (held && held.same === same) {
      return held.id;
    }
    // The action changed: the old token is retired, and an older stale line no longer applies.
    if (held) {
      this.retire(tab, held.id, key);
    }
    this.stale.get(tab)?.delete(key);
    const id = this.newId();
    forTab.set(key, { id, data, same, spent: false });
    return id;
  }

  /**
   * Redeem a click. "act": the id is a standing token of this tab; its data is returned and the token
   * is spent (it never acts again). "busy": the token's earlier click is still being acted on.
   * "stale": the screen showed this token but it no longer acts (used, or the action changed); the
   * tab is flagged so it can say so. null: never issued for this tab (forged, or another tab's).
   */
  take(tab: TabId, id: string): { kind: "act"; key: string; data: unknown } | { kind: "busy" | "stale"; key: string } | null {
    const forTab = this.open.get(tab);
    for (const [key, held] of forTab ?? []) {
      if (held.id !== id) {
        continue;
      }
      // Fix (review): a second click while the first one's run was under way used to start a second
      // run; a spent token only reports that its action is busy.
      if (held.spent) {
        return { kind: "busy", key };
      }
      held.spent = true;
      // A new click: an older stale line would read as the answer to this one.
      this.stale.get(tab)?.delete(key);
      return { kind: "act", key, data: held.data };
    }
    const key = this.retired.get(tab)?.get(id);
    // Fix (review): a stale token only redrew the tab, so the click had no visible outcome (a dead
    // button). It is now remembered, and the tab shows a line that nothing changed.
    if (key !== undefined) {
      const keys = this.stale.get(tab) ?? new Set<string>();
      keys.add(key);
      this.stale.set(tab, keys);
      return { kind: "stale", key };
    }
    return null;
  }

  /** The action of a spent token ended: retire it, so the next state carries a fresh token. */
  settle(tab: TabId, key: string, id: string): void {
    const forTab = this.open.get(tab);
    const held = forTab?.get(key);
    // Only the token that was acted on; a redraw during the action may already have replaced it.
    if (held && held.id === id) {
      forTab!.delete(key);
      this.retire(tab, id, key);
    }
  }

  /**
   * The standing token of one action, or null when none stands or its click is already being acted on.
   * W8 (owner decision D5): the sidebar's play icon is a click on a row the extension drew, so it redeems the
   * same standing token as the home's Translate button; a spent token returns null so a second click starts
   * nothing new.
   */
  current(tab: TabId, key: string): string | null {
    const held = this.open.get(tab)?.get(key);
    return held && !held.spent ? held.id : null;
  }

  /** What a tab shows about one action: busy while its click is acted on, stale after a stale click. */
  status(tab: TabId, key: string): { busy: boolean; stale: boolean } {
    return { busy: Boolean(this.open.get(tab)?.get(key)?.spent), stale: Boolean(this.stale.get(tab)?.has(key)) };
  }

  /** Forget stale clicks on actions whose key begins with one of the prefixes, in every tab. */
  clearStale(prefixes: readonly string[]): void {
    for (const keys of this.stale.values()) {
      for (const key of [...keys]) {
        if (prefixes.some((p) => key.startsWith(p))) {
          keys.delete(key);
        }
      }
    }
  }

  /** Drop every token (another folder is the project: an action on the old one must not run). */
  clear(): void {
    this.open.clear();
    // Old tokens of another project are not stale clicks to explain: they are unknown from now on.
    this.retired.clear();
    this.stale.clear();
  }

  /** Remember a token that no longer acts; only the newest few per tab, so memory stays bounded. */
  private retire(tab: TabId, id: string, key: string): void {
    const forTab = this.retired.get(tab) ?? new Map<string, string>();
    forTab.set(id, key);
    // A Map keeps insertion order, so the first key is the oldest token.
    while (forTab.size > RETIRED_PER_TAB) {
      forTab.delete(forTab.keys().next().value as string);
    }
    this.retired.set(tab, forTab);
  }
}

/** Retired one-click tokens remembered per tab: enough for every button a tab shows, a few redraws back. */
const RETIRED_PER_TAB = 64;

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
