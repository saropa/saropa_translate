/*
 * Error trapping shared by the tab controllers (audit group G4). Two helpers:
 *
 *   traced()      run one piece of work (a temp file write, a folder creation) and, when it throws, write a log entry with the
 *                 tab-specific context and the paths involved, then rethrow. The throw still reaches the tab's own handler
 *                 or the host's dispatch catch, which draws the failure in the clicked card; this only adds the specific
 *                 context to errors.log (quiet: the card and the dispatch notification already tell the person).
 *   wrapTab()     wrap one tab controller so every op that throws is reported with the tab and op named, then rethrown to
 *                 the host (which shows the card line). One wrapper at the registry covers all 15 tabs.
 *
 * No vscode import (tests load this module without the editor).
 */
import { reportError, t } from "../../errorReport";
import { TabContext, TabController } from "../tab";

/** The files and folders a failure involved, for the log entry and for clickable links. */
type Paths = readonly string[];

/** Errors already written to the log by traced(); only objects can be remembered (a thrown string is logged twice at worst). */
const loggedErrors = new WeakSet<object>();

/** Remember that this failure has its log entry. */
function markLogged(err: unknown): void {
  if (typeof err === "object" && err !== null) {
    loggedErrors.add(err);
  }
}

/** True when traced() already logged this failure. */
function wasLogged(err: unknown): boolean {
  return typeof err === "object" && err !== null && loggedErrors.has(err);
}

/**
 * Run `fn`; a throw is logged (quiet) with `context`, a plain `what` sentence and the `paths`, then rethrown unchanged so
 * the caller's own error path (and the host's card line) still runs. Used for the temp-file hooks of the tabs.
 */
export function traced<T>(context: string, what: string, paths: Paths, fn: () => T): T {
  try {
    return fn();
  } catch (err) {
    // The log needs the tab-specific place and the files; the person is told by the card of the clicked control.
    reportError(context, err, { what, paths, quiet: true });
    // Remembered so wrapTab does not write a second entry for the same failure on its way up.
    markLogged(err);
    throw err;
  }
}

/** The plain sentence of a failed tab action, for the log and for the card line the host draws. */
function opWhat(): string {
  return t("The last action did not finish.");
}

/**
 * The same controller with `handle` (and `confirm`, which is a click too) trapped. A failure is logged with the tab and op
 * named, then rethrown: the host's dispatch catch draws the card line ("Press the button again") and notification, so the
 * card stays retryable. Everything else on the controller is untouched, so identity-sensitive callers (ids, controls,
 * checks) see the same values.
 */
export function wrapTab(controller: TabController): TabController {
  const wrapped: TabController = {
    ...controller,
    async handle(op: string, args: unknown, ctx: TabContext): Promise<void> {
      try {
        await controller.handle(op, args, ctx);
      } catch (err) {
        // Quiet: the dispatch catch raises the one notification; this entry names the tab and op for the developer.
        // Skipped when traced() already wrote this failure with its own place and files (one click, one entry).
        if (!wasLogged(err)) {
          reportError(`tab ${controller.id} op ${op}`, err, { what: opWhat(), quiet: true });
        }
        // A tab that keeps a busy flag releases it so the control can be pressed again.
        releaseBusy(controller, ctx);
        throw err;
      }
    },
  };
  if (controller.confirm) {
    wrapped.confirm = async (confirmId: string, ctx: TabContext): Promise<void> => {
      try {
        await controller.confirm!(confirmId, ctx);
      } catch (err) {
        if (!wasLogged(err)) {
          reportError(`tab ${controller.id} confirm`, err, { what: opWhat(), quiet: true });
        }
        releaseBusy(controller, ctx);
        throw err;
      }
    };
  }
  return wrapped;
}

/** Tabs that keep a busy state across an awaited run register how to clear it here (a throw between the set and the clear). */
const releasers = new Map<string, (ctx: TabContext) => void>();

/** A tab registers the function that clears its busy flags, so a failed op leaves the card retryable. */
export function onFailureRelease(tabId: string, release: (ctx: TabContext) => void): void {
  releasers.set(tabId, release);
}

/** Clear the tab's busy state after a failed op; the clearing itself must never throw into the failure path. */
function releaseBusy(controller: TabController, ctx: TabContext): void {
  try {
    releasers.get(controller.id)?.(ctx);
  } catch (err) {
    // A release that fails is logged, not rethrown: the original failure is the one the person needs to see.
    reportError(`tab ${controller.id} release busy`, err, { quiet: true, severity: "warning" });
  }
}
