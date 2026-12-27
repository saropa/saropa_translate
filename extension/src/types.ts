/*
 * Shapes the extension reads from the hub (WS13). Each mirrors a contract the Python core owns, so a
 * change there is a change here: jobs.v1 (daemon/status.py), daemon-session.v1 (daemon/server.py),
 * the action kinds of daemon/api.py, and the data.js transport interface (dashboard/README.md).
 * The extension holds no translation logic (hub plan 11); these are read-only views of hub data.
 */
import type { HubCrash } from "./hubCrash";

/** A text lookup with named {placeholders}; vscode.l10n.t in the extension, a stub in unit tests. */
export type Translate = (message: string, args?: Record<string, string | number>) => string;

/** Daemon states shown by the status bar (plan 6.8), plus "offline" when no daemon answers. */
export type DaemonState = "idle" | "waiting" | "translating" | "paused" | "error";
export type BarState = DaemonState | "offline";

/** The daemon block of a jobs.v1 status document (daemon/status.py daemon_block). */
export interface DaemonBlock {
  state: DaemonState;
  reason: string | null;
  reason_params: Record<string, string | number>;
  /**
   * What ends a wait (daemon/waits.py): ends is a status.py WAIT_ENDS code, reason the rule that decides
   * it, job_id the waiting job. Absent from an older helper, null when nothing waits. ends is a plain
   * string because a newer helper may send a code this build does not know.
   */
  wait?: { ends: string; reason: string; job_id: string } | null;
  current: { job_id: string; project: string; locale: string; key?: string } | null;
  model: string | null;
  vram_bytes: number | null;
  last_error: string | null;
}

/** One job row of jobs.v1 or jobs.v2. */
export interface JobRow {
  job_id: string;
  project: string;
  locales: string[];
  state: string;
  priority?: number;
  position?: number;
  /** Where the job stands in the order jobs will really run; absent for a running or ended job and from an older helper. */
  run_order?: number | null;
  /** True for a click that passes a job which cannot start yet (daemon/service.py _jumpers). */
  goes_ahead?: boolean;
  /** False where the row's wait cannot be skipped by Run Now; null or absent where the helper has not judged it. */
  run_now_helps?: boolean | null;
  /** When the job may run: "now", "idle" or "overnight" (daemon/status.py). Absent from an older helper. */
  window?: string;
  done: number;
  failed: number;
  parked?: number;
  total: number;
  updated_at?: string;
  /** The agent client that queued the job, or null for an owner job (daemon/queue.py agent_label). */
  agent?: string | null;
  /**
   * Languages the job left out because their file cannot be read (daemon/queue.py, hub causes.skipped_rows): the
   * rest of the job runs. `code` "duplicate_keys" is fixed by Remove Duplicate Texts. Absent from an older helper.
   */
  skipped?: { locale: string; file: string; code: string; detail?: string }[];
  /**
   * Language files the job fixed before translating (owner decision: duplicate texts are fixed, never skipped), each
   * with its backup run for Undo (hub.write.duplicate_keys.fixed_rows). Absent from an older helper.
   */
  fixed?: { file: string; locale: string; collapsed: string[]; removed: string[]; meta_removed?: string[]; backup_run: string | null }[];
  /**
   * Passes that added the job's languages to the project's own language lists, each with its backup run for Undo
   * (hub.write.locale_register.row). Absent from an older helper.
   */
  registered?: { files: { file: string; added: string[] }[]; added: string[]; backup_run: string | null }[];
  /** Why the job failed or waits to try again (daemon/worker.py); absent from an older helper or when nothing went wrong. */
  cause?: string | null;
  /** When a job that hit an engine failure tries again by itself (ISO time); absent when it does not wait. */
  retry_at?: string | null;
  /** How many times it has tried again. */
  retries?: number;
  /** The job's own run log (<project>/reports/<day>/<stamp>_helper_translate.log); absent from an older helper. */
  log?: string | null;
  /** Why the job is in its state (daemon reason: "owner", "helper_closed", "after_language"...), or null. */
  reason?: string | null;
  /** When the job first ran (ISO), or null before. */
  started_at?: string | null;
  // jobs.v2 (Activity plan 5.2, docs/contracts/jobs.v2.md): each absent from a jobs.v1 helper.
  /** The job's kind ("strings" for the helper's own worker, "translate", "download_model"...). */
  kind?: string;
  /** Plain words naming the job, when its client gave one. */
  label?: string | null;
  /**
   * Who gave the go-ahead and when; null only while a child job has none. A `strings` job reports its owner record
   * here (daemon/queue.py row_consent); an older helper sends null for it, which is not a wait for a go-ahead.
   */
  consent?: { by: string; at: string } | null;
  /** True once Run Now was pressed: the job no longer waits for an idle PC or its window. */
  run_now?: boolean;
  /** Why the job at the head of the line has not started, in the helper's words; null on every other queued row. */
  reason_text?: string | null;
  /** The id of the job this one follows (an after-run step behind its translation). */
  chain?: string | null;
  /** What an ended job did: verdict, counts, next action, backup id for Undo This Run. */
  result?: Record<string, unknown> | null;
  /** Progress worked out once by the helper; pace is null until measured (style guide 6.2). */
  progress?: { done: number; total: number; item: { locale?: string; key?: string; text?: string } | null;
    pace: { per_minute: number; ends_at: string | null } | null } | null;
}

/** One alert row of jobs.v1. */
export interface AlertRow {
  time: string;
  severity: "error" | "warning" | "info";
  code: string;
  params?: Record<string, unknown>;
  text: string;
}

/**
 * The helper's account of idle checks (daemon/idle_jobs.py CheckState). A check can outlast the request that
 * asked for it, so its progress and outcome are read here.
 */
export interface IdleCheck {
  /** Names the helper process: another value means a replacement helper. */
  instance: string;
  running: boolean;
  /** Checks ended since the helper started; one more than at an ask means that check has ended. */
  finished: number;
  /** The last ended check's answer (queued, skipped), or null when it was refused or failed. */
  result: { queued?: unknown; skipped?: unknown } | null;
  /** A standing reason the helper refuses every check ("agent_session"), or null. */
  refused: string | null;
}

/** The daemon status document served at GET /api/status. */
export interface StatusDoc {
  /** Absent from a helper older than this field. */
  idle_check?: IdleCheck;
  /** The version of the tool files the helper loaded when it started; absent from a helper older than this field. */
  hub_version?: string | null;
  schema: "jobs.v1" | "jobs.v2";
  generated_at: string;
  daemon: DaemonBlock;
  jobs: JobRow[];
  alerts: AlertRow[];
  /** The translation memory service (hub.memory.tm_process); absent from a helper older than this field. */
  memory?: MemoryBlock;
}

/** What the translation memory service is doing, as the helper's status document reports it. */
export interface MemoryBlock {
  /** unavailable, stopped, starting, ready, refused, writes_stopped or failed; any other word is shown as unknown. */
  state: string;
  /** Why it is not ready, in the helper's own words (English, technical); null when there is nothing to add. */
  reason: string | null;
  /** Saved translations waiting in the outbox for the service. */
  queued: number;
}

/** The daemon session file: where to connect and the per-session token (D27, plan 10.3). */
export interface Session {
  schema: "daemon-session.v1";
  url: string;
  port: number;
  token: string;
  started_at?: string;
}

/** A data.js load request: one view, or the page string catalog. */
export interface LoadRequest {
  view?: string;
  params?: Record<string, string>;
  strings?: boolean;
  locale?: string;
}

/** One action body ({kind, ...fields}), as the pages and the daemon API define it. */
export interface Action {
  kind: string;
  [field: string]: unknown;
}

/** What answers the pages: the daemon (live) or the read-only files (fallback). Mirrors data.js. */
export interface Backend {
  readonly live: boolean;
  load(request: LoadRequest): Promise<unknown>;
  act(action: Action): Promise<unknown>;
}

/**
 * A refused or failed call, with the daemon's envelope fields (daemon/api.py error()):
 * code is one of token, invalid, refused, not_found, unavailable, or the extension's own
 * offline and static; problems are untrusted text the pages show with textContent.
 */
export class HubError extends Error {
  constructor(message: string, public readonly code: string, public readonly problems: string[] = [],
              public readonly status = 0, public readonly request = "", public readonly crash: HubCrash | null = null) {
    // request: the method, address and action that failed ("" when nothing was sent), so a screen can name it.
    // crash: the helper's own plain what / why / todo when it answered with a crash envelope (error.cause), else null.
    super(message);
    this.name = "HubError";
  }
}
