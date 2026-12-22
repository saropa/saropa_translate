/*
 * Check kind "failed": the failed translations of the project, saved as a report for an AI or a person
 * (docs/contracts/failed-translations.v1.md).
 *
 * Owner (2026-12-13): "I need an easy way (screen/section) that I can use to see reports (automatically created)
 * that I can give to an AI (etc) for manual translation & fixing". `translate.py failed_report <folder> --json`
 * lists every text whose translation fails a check now, whose run answer was held back, or whose failed value was
 * removed, and saves a new report (JSON and a Markdown page) in the tool's own data folder when the failures changed.
 * It never writes into the project and runs no model, so it may run by itself.
 *
 * It runs at start-up and after every project check, which follows every ended run, so a report is ready on
 * Check > Problems (the Failed translations card) after each run and check without a click.
 */
import { t } from "../../errorReport";
import { failureLine } from "../failureReason";
import { CheckContext, CheckDefinition, CheckFailed, CliResult } from "../types";

/** One saved report (failed-report-result.v1 `reports[]`), newest first. */
export interface FailedReportFile {
  stamp: string;
  generated_at: string;
  fingerprint: string;
  items: number;
  languages: number;
  /** Absolute paths of the report and its Markdown page, for Open and Copy. */
  json: string;
  md: string;
}

/** One failed text of the preview (the first few of the report). */
export interface FailedPreview {
  id: string;
  language: string;
  locale: string;
  key: string;
  english: string;
  failed_value: string | null;
  why: string;
  repeat: boolean;
}

/** The failed-report-result.v1 document, as far as the screen reads it. */
export interface FailedReport {
  schema: "failed-report-result.v1";
  project: string;
  generated_at: string;
  fingerprint: string;
  counts: { items: number; languages: number; repeats: number; check: number; held: number; removed: number };
  /** Sources that could not be read ("held", "removed"): the card says so instead of "none". */
  unread: string[];
  preview: FailedPreview[];
  /** True when this check saved a new report. */
  saved: boolean;
  reports: FailedReportFile[];
}

/** Read the answer; anything not failed-report-result.v1 is a failure with one plain line. */
export function parseFailed(json: unknown, stderr: string, out?: CliResult): FailedReport {
  const doc = json as FailedReport | null;
  if (!doc || doc.schema !== "failed-report-result.v1" || !doc.counts || !Array.isArray(doc.reports) || !Array.isArray(doc.preview)) {
    // Fix: one fixed sentence hid whether the command timed out, crashed or answered with something else. With the
    // command's result at hand the line names the cause (timeout, crash, no answer) and the fix; the card shows it alone.
    const subject = t("The failed translations report");
    throw new CheckFailed(out ? failureLine(out, subject) : t("The failed translations report could not be made."), stderr);
  }
  return { ...doc, unread: Array.isArray(doc.unread) ? doc.unread : [] };
}

/** The check itself. */
export async function runFailed(ctx: CheckContext): Promise<FailedReport> {
  // needsFolder keeps the scheduler from calling this without a project; the guard is for direct callers.
  if (!ctx.project) {
    throw new CheckFailed("No folder is open.");
  }
  const out = await ctx.cli(["failed_report", ctx.project.folder, "--json"]);
  return parseFailed(out.json, out.stderr, out);
}

// Start-up and after every project check: a run's end asks for that check, so the report follows every run.
export const kind: CheckDefinition<FailedReport> = {
  kind: "failed",
  needsFolder: true,
  // Reads the project's level history; runs alone (see CheckDefinition.heavy).
  heavy: true,
  run: runFailed,
  triggers: { startup: true, after: ["project"] },
};
