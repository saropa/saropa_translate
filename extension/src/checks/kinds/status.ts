/*
 * Check kind "status": one saved row per registered project for Translate > Status
 * (`translate.py projects status --json`). Read only and fast: the tool opens what each project check saved;
 * nothing is checked, scanned or translated, so it runs by itself.
 */
import { Coverage } from "../../screens/coverage";
import { CheckContext, CheckDefinition, CheckFailed } from "../types";

/** One row of projects-status.v1. */
export interface ProjectStatus {
  name: string;
  path: string;
  /** False when the registered folder is gone. */
  found: boolean;
  /** When the saved count was made; null when the project has none. */
  checked_at: string | null;
  coverage: Coverage | null;
  /** The newest file of each kind, or null when there is nothing to open. */
  config: string | null;
  log: string | null;
  report: string | null;
  handover: string | null;
  /** The background job's newest regional English backup run that was not undone. */
  rule_run: string | null;
}

/** The check's data. */
export interface StatusData {
  projects: ProjectStatus[];
}

/** The check itself. */
export async function runStatus(ctx: CheckContext): Promise<StatusData> {
  const out = await ctx.cli(["projects", "status", "--json"]);
  const doc = out.json as { schema?: string; projects?: ProjectStatus[] } | null;
  // Anything else (an older tool, a damaged list) is a failure with one plain line, never an empty list.
  if (!doc || doc.schema !== "projects-status.v1" || !Array.isArray(doc.projects)) {
    throw new CheckFailed("The status of the projects could not be read.", out.stderr);
  }
  return { projects: doc.projects };
}

// After every project check, so the open project's row shows the count that check just saved.
export const kind: CheckDefinition<StatusData> = {
  kind: "status",
  run: runStatus,
  triggers: { after: ["project"], maxAgeMs: 5_000 },
  needsFolder: false,
};
