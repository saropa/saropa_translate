/*
 * The rules of the release check on Audit > Reports ("What blocks a release").
 *
 * `translate.py catalog_check <folder>` is the gate a release runs. Its rules are three flags:
 *   --fail-on any          known problems count too (the default only fails on new ones)
 *   --fail-on-missing      a language file that lacks a text fails
 *   --fail-on-orphans      a language file text English no longer has fails
 *
 * The check kind "reports" runs the gate by itself (read only), and the user's ticks choose the rules.
 * A check cannot read a tab's memory, so the ticks live here, per project folder, and both sides read
 * them: the tab writes on a tick and asks for a recheck; the kind reads when it runs. Keyed by folder so
 * one project's rules never apply to another.
 *
 * No vscode import.
 */
import { GateOptions, GateResult } from "../../checks/types";

/** The standard rules: what the commit check uses. */
export const DEFAULT_GATE: GateOptions = { everyProblem: false, missing: false, orphans: false };

/** The ticks by project folder. */
const store = new Map<string, GateOptions>();

/** The rules chosen for a project, or the standard rules. */
export function gateOptionsOf(folder: string): GateOptions {
  return store.get(folder) || DEFAULT_GATE;
}

/** Remember the rules for a project. */
export function setGateOptions(folder: string, options: GateOptions): void {
  store.set(folder, { ...options });
}

/** The command line of the gate for these rules. `--format json` is the screen's own reading format. */
export function gateArgs(folder: string, options: GateOptions): string[] {
  return ["catalog_check", folder, "--format", "json",
    ...(options.everyProblem ? ["--fail-on", "any"] : []),
    ...(options.missing ? ["--fail-on-missing"] : []),
    ...(options.orphans ? ["--fail-on-orphans"] : [])];
}

/** A whole number, or null. */
function count(value: unknown): number | null {
  return typeof value === "number" && Number.isInteger(value) && value >= 0 ? value : null;
}

/**
 * The gate's document, or null when it is not catalog-check.v1. Exit code 1 (something would block)
 * still prints the document, so the exit code is not the test; the shape is.
 */
export function parseGate(json: unknown): GateResult | null {
  const doc = json as { schema?: unknown; ok?: unknown; checked?: unknown; counts?: Record<string, unknown> } | null;
  if (!doc || doc.schema !== "catalog-check.v1" || typeof doc.ok !== "boolean" || !doc.counts) {
    return null;
  }
  const counts = { failing: count(doc.counts.failing), missing: count(doc.counts.missing),
    orphans: count(doc.counts.orphans), repeated: count(doc.counts.repeated) };
  const checked = count(doc.checked);
  // A count that is not a number must not read as zero ("nothing blocks").
  if (checked === null || Object.values(counts).some((n) => n === null)) {
    return null;
  }
  // Critical settings notes (findings surfacing item 5); an older tool sends no such count, which is none.
  const settings = doc.counts.settings === undefined ? 0 : count(doc.counts.settings);
  if (settings === null) {
    return null;
  }
  return { schema: "catalog-check.v1", ok: doc.ok, checked, counts: { ...(counts as Omit<GateResult["counts"], "settings">), settings } };
}
