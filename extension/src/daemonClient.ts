/*
 * The extension's client for the daemon's loopback API (WS13 tasks 1, 2 and 4; WS11 daemon/api.py).
 *
 * Security (D27, plan 10.3): the client only talks to http://127.0.0.1:<port> named in the session
 * file, sends the per-session token in the X-Saropa-Session header (never in a URL), and never
 * hands the token to the webview: the webview asks the extension through the postMessage bridge.
 * The HTTP layer is injected, so unit tests run against a fake without sockets.
 */
import * as fs from "fs";
import * as http from "http";

import { HubCrash, crashFromCause, crashText } from "./hubCrash";
import { SESSION_SCHEMA, STATUS_SCHEMAS, TOKEN_HEADER } from "./contract";
import { reportError, t } from "./errorReport";
import { Action, HubError, LoadRequest, Session, StatusDoc } from "./types";

/** One HTTP exchange, as the client needs it. */
export interface HttpCall {
  method: "GET" | "POST";
  url: string;
  headers: Record<string, string>;
  body?: string;
  /** Set only for a request the helper needs longer than TIMEOUT_MS to answer. */
  timeoutMs?: number;
}
export interface HttpAnswer {
  status: number;
  body: string;
}
export type HttpRequest = (call: HttpCall) => Promise<HttpAnswer>;

/** Seconds before a request is given up (a loopback answer is fast; a hang means the daemon is stuck). */
export const TIMEOUT_MS = 5000;
/**
 * The limit for jobs.queue_idle, which reads every project before it answers (over 20 seconds measured). Fix:
 * under TIMEOUT_MS it was always given up while the helper went on working, so its answer never arrived.
 */
export const QUEUE_IDLE_TIMEOUT_MS = 60 * 1000;
/** The problem text of a request that was given up; idle runs tell it apart from a helper that is gone. */
export const TIMEOUT_PROBLEM = "timeout";
/** Largest answer body read; a live bundle view is far smaller (the server caps request bodies at 1 MB). */
export const MAX_ANSWER_BYTES = 16 * 1024 * 1024;
/** The only host a session may name (daemon/server.py LOOPBACK). */
const LOOPBACK_URL = /^http:\/\/127\.0\.0\.1:(\d{1,5})$/;

/**
 * Read and check the session file; null when there is none or it is not a usable loopback session.
 * A file that names any other host is refused: the token must never leave this PC.
 */
export function readSession(file: string, read: (f: string) => string = (f) => fs.readFileSync(f, "utf8")): Session | null {
  let text: string;
  try {
    text = read(file);
  } catch {
    // No daemon has written the file (ENOENT) or it cannot be read: treat as not running. This is the normal "no helper"
    // case and polls hit it often, so it is not an error to report.
    return null;
  }
  let data: unknown;
  try {
    data = JSON.parse(text);
  } catch (err) {
    // The file exists but is not JSON (half written, or damaged). Not running is still the answer, but a damaged session
    // file keeps the helper unreachable, so it is reported once (the facility throttles repeats) with the file named.
    reportError("daemon session file", err, {
      what: t("The background helper's session file could not be read."),
      todo: t("Restart the background helper; it writes a new session file."), paths: [file], severity: "warning" });
    return null;
  }
  return checkSession(data);
}

/** The session when it is a daemon-session.v1 document on loopback with a token; otherwise null. */
export function checkSession(data: unknown): Session | null {
  if (!data || typeof data !== "object") {
    return null;
  }
  const s = data as Partial<Session>;
  const match = typeof s.url === "string" ? LOOPBACK_URL.exec(s.url) : null;
  // Schema, host, port and token must all hold; a partial session is no session.
  if (s.schema !== SESSION_SCHEMA || !match || typeof s.token !== "string" || !s.token
      || Number(match[1]) !== s.port) {
    return null;
  }
  return s as Session;
}

/** The default HTTP layer: Node's http module, loopback only, with a timeout and a size cap. */
export const nodeRequest: HttpRequest = (call) => new Promise((resolve, reject) => {
  // Fix ("body is not JSON"): without Content-Length, Node sends a written body chunked. The helper's server
  // (Python http.server, daemon/server.py) reads only Content-Length bytes, so it parsed an empty body and
  // refused every action. The length is in bytes, not characters, so non-ASCII text is not cut short.
  const headers = call.body === undefined ? call.headers
    : { ...call.headers, "Content-Length": String(Buffer.byteLength(call.body)) };
  // Trapped by the Promise executor: a throw here (bad URL, bad header) rejects, and DaemonClient.call turns every
  // rejection into an "offline" HubError that the screens report in their own card.
  const req = http.request(call.url, { method: call.method, headers, timeout: call.timeoutMs ?? TIMEOUT_MS }, (res) => {
    const chunks: Buffer[] = [];
    let size = 0;
    // Event bodies run outside the Promise executor, so a throw in one would be an uncaught exception and the request
    // would never settle. Each is trapped and turned into the rejection DaemonClient.call words as "offline".
    res.on("data", (chunk: Buffer) => {
      try {
        size += chunk.length;
        // An answer this large is not from the hub; stop reading instead of filling memory.
        if (size > MAX_ANSWER_BYTES) {
          req.destroy(new Error("answer-too-large"));
          return;
        }
        chunks.push(chunk);
      } catch (err) {
        reject(err);
      }
    });
    res.on("end", () => {
      try {
        resolve({ status: res.statusCode || 0, body: Buffer.concat(chunks).toString("utf8") });
      } catch (err) {
        // A body too large for a string, or memory gone: the request fails instead of hanging.
        reject(err);
      }
    });
    // A connection cut while the answer was coming: without a listener this is an uncaught error event.
    res.on("error", reject);
  });
  req.on("timeout", () => {
    try {
      req.destroy(new Error(TIMEOUT_PROBLEM));
    } catch (err) {
      reject(err);
    }
  });
  // reject is the whole body: it cannot throw, so this listener needs no trap of its own.
  req.on("error", reject);
  if (call.body !== undefined) {
    req.write(call.body);
  }
  req.end();
});

/** The daemon API: status, views, strings, actions and the browser open code. */
export class DaemonClient {
  constructor(private readonly session: () => Session | null, private readonly request: HttpRequest = nodeRequest) {}

  /** True when a session file names a daemon (it may still not answer). */
  hasSession(): boolean {
    return this.session() !== null;
  }

  /** GET /api/status: the jobs.v2 (or an older helper's jobs.v1) document for the status bar and the toasts. */
  async status(): Promise<StatusDoc> {
    const doc = await this.call("GET", "/api/status");
    // A document without the schema would make the status bar show made-up states.
    if (!doc || typeof doc !== "object" || !STATUS_SCHEMAS.includes((doc as StatusDoc).schema)
        || typeof (doc as StatusDoc).daemon !== "object") {
      throw new HubError("bad-status", "invalid", ["status: not a jobs.v1 or jobs.v2 document"]);
    }
    return doc as StatusDoc;
  }

  /** One data.js load request: GET /api/view/<name> or GET /api/strings. */
  load(request: LoadRequest): Promise<unknown> {
    if (request.strings) {
      return this.call("GET", "/api/strings?locale=" + encodeURIComponent(request.locale || ""));
    }
    const query = new URLSearchParams(request.params || {}).toString();
    return this.call("GET", "/api/view/" + encodeURIComponent(request.view || "") + (query ? "?" + query : ""));
  }

  /** POST /api/action with one action body; the answer is the result itself (server.py _action). */
  act(action: Action): Promise<unknown> {
    // The action's kind goes along, so a failure can name the request that failed.
    const kind = String(action.kind);
    // Only the idle check is slow by design; every other action keeps the short limit.
    return this.call("POST", "/api/action", JSON.stringify(action), kind,
      kind === "jobs.queue_idle" ? QUEUE_IDLE_TIMEOUT_MS : undefined);
  }

  /** POST /api/open_code: a one-time link that opens the live dashboard in a browser (no token in it). */
  async openUrl(): Promise<string> {
    const answer = await this.call("POST", "/api/open_code", "{}") as { url?: unknown };
    const session = this.session();
    // Only a link back to this same loopback server is opened.
    if (!session || typeof answer?.url !== "string" || !answer.url.startsWith(session.url + "/open?code=")) {
      throw new HubError("bad-open-url", "invalid", ["open_code: unexpected answer"]);
    }
    return answer.url;
  }

  /** One request; a refused answer rejects with the daemon's envelope code and problems. */
  private async call(method: "GET" | "POST", route: string, body?: string, kind = "", timeoutMs?: number): Promise<unknown> {
    const session = this.session();
    // No session file: no daemon is running for this user.
    if (!session) {
      throw new HubError("offline", "offline");
    }
    const headers: Record<string, string> = { [TOKEN_HEADER]: session.token, Host: `127.0.0.1:${session.port}` };
    if (body !== undefined) {
      headers["Content-Type"] = "application/json";
    }
    let answer: HttpAnswer;
    try {
      answer = await this.request({ method, url: session.url + route, headers, body, timeoutMs });
    } catch (err) {
      // Connection refused or timed out: a stale session file from a daemon that stopped.
      throw new HubError("offline", "offline", [String((err as Error)?.message || err)]);
    }
    let parsed: unknown = null;
    let unreadable = false;
    try {
      parsed = answer.body ? JSON.parse(answer.body) : null;
    } catch (err) {
      parsed = null;
      unreadable = true;
      // A body that is not JSON: the head of it goes to the log, so a proxy page or a crashed server is recognizable.
      reportError(`daemon answer ${method} ${route.split("?")[0]}`, err, {
        what: t("The background helper sent an answer that could not be read."),
        todo: t("Restart the background helper; if it keeps happening, open [the log](log:last) for what it sent."),
        stderrTail: answer.body.slice(0, 2000), severity: "warning",
        // The caller gets a HubError either way and shows it in its own card; the log entry is the extra.
        quiet: true });
    }
    if (answer.status >= 200 && answer.status < 300) {
      // A 2xx with an unreadable body is not data: handing the caller null would read as an empty answer.
      if (unreadable) {
        throw new HubError("bad-answer", "invalid", ["answer: not JSON"], answer.status, `${method} ${session.url}${route.split("?")[0]}`);
      }
      return parsed;
    }
    // The full request, for the screens: which address was asked and, for an action, which one. No token in it.
    const failure = envelopeError(answer.status, parsed, `${method} ${session.url}${route.split("?")[0]}${kind ? ` (${kind})` : ""}`);
    // A helper crash (HTTP 500 with error.cause) leaves its plain words, reference and log path in the log; quiet because
    // the caller shows the same words in the card that was clicked (HubError.problems carries them).
    if (failure.crash) {
      reportError(`daemon answer ${method} ${route.split("?")[0]}`, failure, { quiet: true, severity: "warning",
        stderrTail: failure.crash.detail || (failure.crash.reference ? `reference ${failure.crash.reference}` : "") });
    }
    throw failure;
  }
}

/** The HubError for a non-2xx answer, keeping the daemon's {ok: false, error: {code, problems}}. */
export function envelopeError(status: number, body: unknown, request = ""): HubError {
  const detail = body && typeof body === "object" && (body as { ok?: unknown }).ok === false
    ? (body as { error?: { code?: unknown; problems?: unknown } }).error : undefined;
  const code = typeof detail?.code === "string" ? detail.code : "http";
  // Problems are untrusted text; only strings pass, and the pages show them with textContent.
  let problems = Array.isArray(detail?.problems)
    ? (detail!.problems as unknown[]).filter((p): p is string => typeof p === "string") : [];
  // A crash carries the hub's own plain words (error.cause). They come first in `problems`, which is what the cards and
  // notifications show, so a helper crash reads "what, why, what to do" instead of "internal error (reference ...)".
  const crash: HubCrash | null = crashFromCause((detail as { cause?: unknown } | undefined)?.cause);
  if (crash) {
    problems = [crashText(crash), ...problems];
  }
  return new HubError("http-" + status, code, problems, status, request, crash);
}
