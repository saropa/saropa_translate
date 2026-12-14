/*
 * The daemon API names the extension checks against (WS13; source of truth: scripts/.shared/daemon/api.py).
 *
 * Why a copy: the bridge refuses a malformed or unknown action before it leaves VS Code, and the
 * unit test test/unit/contract.test.ts reads api.py and fails when these lists drift from it.
 */

/** View names a page may load (api.py VIEWS, dashboard/js/data.js VIEWS). */
export const VIEWS = ["meta", "overview", "project", "language", "findings", "levels", "models", "config",
  // "logs" and "log": the browser dashboard's Logs page (list, and one log read from an offset for a live tail).
  "jobs", "pc", "setup", "keyscan", "logs", "log"] as const;

/** Action kinds and their required fields (api.py ACTIONS). */
export const ACTIONS: Record<string, readonly string[]> = {
  "levels.preview": ["action", "filters"],
  "levels.apply": ["action", "filters", "reason"],
  "settings.change": ["request"],
  "keys.set": ["engine", "value"],
  "keys.delete": ["engine"],
  "setup.apply": ["item_id", "confirmed_by"],
  "keyscan.preview_remove": ["project", "keys"],
  "keyscan.remove": ["project", "keys"],
  "jobs.queue": ["project", "locales", "levels", "window"],
  // Idle runs (UI plan 9.2): the helper queues one idle job per opted-in project; an older helper refuses the kind.
  "jobs.queue_idle": [],
  // Cancels every idle job the helper queued that has not started. Listed so the drift test matches
  // daemon/api.py; this extension cancels idle jobs one by one with jobs.cancel on switch-off instead.
  "jobs.cancel_idle": [],
  "jobs.run_now": ["job_id"],
  "jobs.pause": ["job_id"],
  "jobs.resume": ["job_id"],
  "jobs.cancel": ["job_id"],
  // Force Stop: ends one running job's process tree at once; the job waits paused. An older helper refuses the kind.
  "jobs.kill": ["job_id"],
  // Canceled only while the helper still finds the job cannot start; an older helper refuses the kind.
  "jobs.cancel_stuck": ["job_id"],
  "jobs.priority": ["job_id", "priority"],
  "jobs.reorder": ["job_id", "position"],
  // Activity plan Step 3: queue one child job (Translate, Compare Models, a download...) with its command, and run the
  // helper's line again after it stopped under a running job (Activity's Resume Line).
  "jobs.queue_job": ["job_kind", "command"],
  "jobs.resume_line": [],
  // WS25: agent proposals (access level "ask"), decided by a click.
  "proposals.list": [],
  "proposals.approve": ["request_id"],
  "proposals.reject": ["request_id"],
};

/** The header that carries the session token (api.py TOKEN_HEADER); never a URL parameter. */
export const TOKEN_HEADER = "X-Saropa-Session";

/** Fields an answer never carries back (api.py NEVER_ECHOED; C13: a key is never echoed). */
export const NEVER_ECHOED = ["value"] as const;

/** The session file schema written by daemon/server.py session_file_data. */
export const SESSION_SCHEMA = "daemon-session.v1";

/** The status document schema the helper writes now (daemon/status.py SCHEMA; Activity plan 5.2). */
export const STATUS_SCHEMA = "jobs.v2";
/** Every status schema the extension reads: jobs.v2 only adds fields, so an older helper's jobs.v1 still reads. */
export const STATUS_SCHEMAS: readonly string[] = ["jobs.v1", STATUS_SCHEMA];
