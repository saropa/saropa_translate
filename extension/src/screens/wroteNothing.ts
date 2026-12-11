/*
 * Whether a run that ended well, though declared as writing translation files, changed none: the project's own steps
 * after translation (services/afterRunAuto.ts) must not follow it (an upload after nothing changed). Only what the
 * tool itself reports counts; a command that says nothing is taken to have written, so no real write is missed.
 *
 * No vscode import: tested without VS Code.
 */
import { Cause } from "../progressLine";

/**
 * Causes of a run that ended well and wrote nothing (hub.causes: every text held back, or every write refused).
 * Exported for the run service: a resumed run's last part can say this while earlier parts wrote, so the finish
 * notification never repeats it (RunState.endNotice); its counts are in Show Details instead.
 */
export const NOTHING_WRITTEN: ReadonlySet<string> =new Set(["all_held", "writes_refused"]);

/** What a finished run left behind. */
export interface Ended {
  args: readonly string[];
  /** The run's document on stdout, or null. */
  json: unknown;
  causes: readonly Pick<Cause, "code">[];
  /** A translation run's own "translate" step counted no text at all. */
  nothingToSend?: boolean;
}

/** A list field that is present and empty. */
const empty = (value: unknown) => Array.isArray(value) && !value.length;

/** True only when the tool's own answer says no translation file changed. */
export function wroteNothing(run: Ended): boolean {
  // A translation run: nothing was there to send, or nothing it sent was written.
  if (run.nothingToSend || run.causes.some((c) => NOTHING_WRITTEN.has(c.code))) {
    return true;
  }
  const doc = (run.json && typeof run.json === "object" ? run.json : {}) as Record<string, unknown>;
  switch (doc.schema) {
    case "repair-apply.v1":
      return empty(doc.written);
    case "plural-forms-apply.v1":
      return empty(doc.files);
    case "restore.v1":
      // A texts restore counts them (a created file removed again is a change too); a whole-file one lists files.
      return doc.kind === "files" ? empty(doc.files)
        : doc.restored === 0 && !(Array.isArray(doc.removed_files) && doc.removed_files.length);
    case "import.v1":
      // Only "apply" rows change a file; "record" rows note who made a text.
      return !(doc.counts as { apply?: number } | undefined)?.apply;
    case "set.v1":
      return doc.changed === false;
    default:
      // "It's fine" on a read-only project prints no document and records only in the tool's own data.
      return run.args[0] === "set" && run.args.includes("--accept-finding") && run.args.includes("--json") && !run.json;
  }
}
