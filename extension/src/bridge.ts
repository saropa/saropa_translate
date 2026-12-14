/*
 * The gate between a request to act and the hub's background helper (WS13 tasks 2, 4 and 7).
 *
 * The extension sends its job controls and setup fix through it; the tests also run the shared WS08
 * dashboard pages against it with test/webviewTransport.js. A request is
 * {type: "load" | "act", id, request} here; the bridge answers
 * {type: "answer", id, ok, result} or {type: "answer", id, ok: false, error: {message, code, problems, status}}.
 *
 * Before an action leaves VS Code it checks, whatever the caller did:
 *   - a read-only backend (no daemon) never acts (open item 4: no writes without the daemon);
 *   - the kind and its required fields match daemon/api.py, and no request claims an owner record;
 *   - a project settings change goes out only when that project is editable in a fresh config view
 *     (C15: a non-editable project never sends a write);
 *   - setup.apply carries confirmed_by "click" (WS22);
 *   - keyscan.remove and levels.apply follow a preview of the same scope in this webview
 *     (preview-then-click, WS23 task 4 and C12);
 *   - keys.set never has its value in an answer, an error or a log (C13, R26).
 */
import { ACTIONS, NEVER_ECHOED, VIEWS } from "./contract";
import { reportError, t } from "./errorReport";
import { Action, Backend, HubError, LoadRequest } from "./types";

/** A message from the webview transport. */
export interface BridgeRequest {
  type: "load" | "act";
  id: number;
  request: unknown;
}

/** The answer posted back to the webview. */
export interface BridgeAnswer {
  type: "answer";
  id: number;
  ok: boolean;
  result?: unknown;
  error?: { message: string; code: string; problems: string[]; status: number; request?: string };
}

/** Kinds that need a matching preview first, and the preview kind for each. */
const NEEDS_PREVIEW: Record<string, string> = { "keyscan.remove": "keyscan.preview_remove", "levels.apply": "levels.preview" };

/** A stable text for a preview's scope, so the apply must name exactly what was previewed. */
function scopeKey(action: Action): string {
  if (action.kind.startsWith("keyscan.")) {
    const keys = Array.isArray(action.keys) ? (action.keys as unknown[]).map(String).sort() : [];
    return JSON.stringify(["keyscan", action.project, keys]);
  }
  return JSON.stringify(["levels", action.action, sortKeys(action.filters)]);
}

/** A copy of a JSON value with object keys sorted (equal scopes give equal text). */
function sortKeys(value: unknown): unknown {
  if (Array.isArray(value)) {
    return value.map(sortKeys);
  }
  if (value && typeof value === "object") {
    const out: Record<string, unknown> = {};
    Object.keys(value as object).sort().forEach((k) => { out[k] = sortKeys((value as Record<string, unknown>)[k]); });
    return out;
  }
  return value;
}

/** Every problem of one action before it is sent; empty when the bridge may forward it. */
export function checkAction(action: unknown): string[] {
  if (!action || typeof action !== "object" || Array.isArray(action)) {
    return ["action: must be an object"];
  }
  const a = action as Action;
  const required = typeof a.kind === "string" && Object.prototype.hasOwnProperty.call(ACTIONS, a.kind)
    ? ACTIONS[a.kind] : null;
  if (!required) {
    return [`kind: unknown action ${JSON.stringify(a.kind)}`];
  }
  const problems = required.filter((f) => !(f in a)).map((f) => `${a.kind}: missing field ${f}`);
  // Only the daemon makes an owner record, after its token check (api.py check_action).
  if ("owner" in a) {
    problems.push(`${a.kind}: owner is set by the daemon, not by the request`);
  }
  if (a.kind === "setup.apply" && a.confirmed_by !== "click") {
    problems.push("setup.apply: confirmed_by must be 'click' (WS22: fix only after a preview)");
  }
  if (a.kind === "keys.set" && (typeof a.value !== "string" || !a.value)) {
    problems.push("keys.set: value must be a non-empty text");
  }
  return problems;
}

/** The project name of a "project:<name>" settings scope, or null for the shared scope. */
export function projectOfScope(scope: unknown): string | null {
  return typeof scope === "string" && scope.startsWith("project:") ? scope.slice("project:".length) : null;
}

/** Drop the fields an answer must never carry (api.py NEVER_ECHOED). */
function clean(result: unknown): unknown {
  if (!result || typeof result !== "object" || Array.isArray(result)) {
    return result;
  }
  const out: Record<string, unknown> = {};
  for (const [k, v] of Object.entries(result as Record<string, unknown>)) {
    if (!(NEVER_ECHOED as readonly string[]).includes(k)) {
      out[k] = v;
    }
  }
  return out;
}

/** Called after each forwarded action (the extension logs the kind and outcome, never the body). */
export type ActionLog = (kind: string, outcome: "ok" | "refused" | "failed", code: string) => void;

export class Bridge {
  /** Scopes previewed in this webview and not yet applied (cleared when the page reloads). */
  private readonly previewed = new Set<string>();

  constructor(private readonly backend: Backend, private readonly log: ActionLog = () => undefined) {}

  /** True when the backend can act (the daemon answers); the webview reads it at load. */
  get live(): boolean {
    return this.backend.live;
  }

  /** Answer one webview message; never rejects (a failure is an answer with ok false). */
  async handle(message: unknown): Promise<BridgeAnswer | null> {
    const msg = message as Partial<BridgeRequest> | null;
    // Messages without a numeric id cannot be answered; they are not from the transport.
    if (!msg || typeof msg !== "object" || typeof msg.id !== "number" || (msg.type !== "load" && msg.type !== "act")) {
      return null;
    }
    try {
      const result = msg.type === "load" ? await this.load(msg.request) : await this.act(msg.request);
      return { type: "answer", id: msg.id, ok: true, result: clean(result) };
    } catch (err) {
      // A HubError is a refusal or an offline helper: routine, and the page shows it. Anything else is an unexpected bug
      // that only reached the page as a bare message, so it also goes to the log (quiet: the page card is the notice).
      if (!(err instanceof HubError)) {
        reportError(`bridge ${String(msg.type)}`, err, { what: t("A request from the page failed unexpectedly."), quiet: true });
      }
      return { type: "answer", id: msg.id, ok: false, error: errorFields(err) };
    }
  }

  /** A view or the string catalog; unknown view names are refused before the backend sees them. */
  private load(request: unknown): Promise<unknown> {
    const r = (request || {}) as LoadRequest;
    if (!r.strings && !(VIEWS as readonly string[]).includes(String(r.view))) {
      return Promise.reject(new HubError("unknown-view", "invalid", [`view: unknown ${JSON.stringify(r.view)}`]));
    }
    const params: Record<string, string> = {};
    // Only text parameters pass (project name, locale); anything else is not a view parameter.
    Object.entries(r.params || {}).forEach(([k, v]) => { if (typeof v === "string") { params[k] = v; } });
    return this.backend.load(r.strings ? { strings: true, locale: String(r.locale || "") } : { view: r.view, params });
  }

  /** One action through the gate described at the top of this file. */
  private async act(request: unknown): Promise<unknown> {
    // Read-only pages: nothing is written without the daemon (open item 4).
    if (!this.backend.live) {
      throw new HubError("static", "static", ["read only: the background helper is not running"]);
    }
    const problems = checkAction(request);
    const action = request as Action;
    const kind = typeof action?.kind === "string" ? action.kind : "";
    if (problems.length) {
      this.log(kind, "refused", "invalid");
      throw new HubError("invalid", "invalid", problems);
    }
    await this.checkEditable(action);
    const needs = NEEDS_PREVIEW[kind];
    if (needs && !this.previewed.has(needs + scopeKey(action))) {
      this.log(kind, "refused", "refused");
      throw new HubError("no-preview", "refused", [`${kind}: show the preview of this exact selection first`]);
    }
    try {
      const result = await this.backend.act(action);
      // A preview unlocks one apply of the same scope; an apply uses it up.
      if (kind === "keyscan.preview_remove" || kind === "levels.preview") {
        this.previewed.add(kind + scopeKey(action));
      } else if (needs) {
        this.previewed.delete(needs + scopeKey(action));
      }
      this.log(kind, "ok", "");
      return result;
    } catch (err) {
      this.log(kind, "failed", err instanceof HubError ? err.code : "error");
      throw err;
    }
  }

  /** Refuse a project write unless a fresh config view says the project is editable (C15). */
  private async checkEditable(action: Action): Promise<void> {
    if (action.kind !== "settings.change") {
      return;
    }
    const request = action.request as { scope?: unknown } | null;
    const name = projectOfScope(request?.scope);
    // Shared settings are the hub's own files; the daemon's settings library still validates them.
    if (name === null) {
      return;
    }
    const config = await this.backend.load({ view: "config", params: {} }) as
      { projects?: { name: string; editable: boolean; editable_reason?: string }[] } | null;
    const project = (config?.projects || []).find((p) => p.name === name);
    // Unknown or not editable: the write never leaves VS Code (D35: such a change is a bug stub).
    if (!project || project.editable !== true) {
      this.log(action.kind, "refused", "refused");
      throw new HubError("not-editable", "refused", [project
        ? `project ${name}: not editable (${project.editable_reason || "migration not approved"})`
        : `project ${name}: unknown`]);
    }
  }
}

/** The error fields the webview transport rebuilds into an Error (code and problems as data.js has them). */
function errorFields(err: unknown): NonNullable<BridgeAnswer["error"]> {
  if (err instanceof HubError) {
    // The failed request goes along when one was sent, so the page can name it.
    return { message: err.message, code: err.code, problems: err.problems, status: err.status,
      ...(err.request ? { request: err.request } : {}) };
  }
  // An unexpected failure keeps its message only; no stack or body reaches the page.
  return { message: String((err as Error)?.message || err), code: "", problems: [], status: 0 };
}
