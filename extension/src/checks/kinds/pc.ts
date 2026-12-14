/*
 * Check kind "pc": this PC and its setup (`pc_profile --write --json`, `pc_profile --live --json`,
 * `setup check --json`) plus the background helper's status and signals for developers.
 *
 * The one write is the saved PC description in the tool's own data folder: `setup check` reads it, so
 * it must be saved first. Nothing is written into a project, nothing is started or downloaded.
 *
 * No vscode import.
 */
import { CheckContext, CheckDefinition, CheckFailed } from "../types";

/** One item of `setup check --json` (docs/contracts/setup-check.md). */
export interface SetupItemData {
  item_id: string;
  state: "ok" | "fixable" | "instructions" | "unknown";
  detail: string;
  params: Record<string, unknown>;
  preview: string[];
  instructions: string[];
  /** The same lines with a marker: `copy` is the literal to paste (command, path, variable name), null for prose. */
  steps?: { text: string; copy: string | null }[];
  needs_admin: boolean;
  /** What the check read, in the tool's words; absent when there is nothing to show. */
  facts?: string[];
  /** An "ok" item that only says something could not be checked: shown plainly, counted nowhere. */
  neutral?: boolean;
  download_bytes: number | null;
  fix_kind: string | null;
}

/** What the check gives; null marks a part that could not be read. */
export interface PcData {
  profile: Record<string, any>; // eslint-disable-line @typescript-eslint/no-explicit-any
  live: { vram?: { free: number | null; total: number | null }[]; ram?: { free: number | null; total: number | null } } | null;
  setup: SetupItemData[] | null;
  helper: { running: boolean; status: Record<string, any> | null } | null; // eslint-disable-line @typescript-eslint/no-explicit-any
  signals: Record<string, unknown> | null;
}

/** A JSON object (not an array), else null. */
function object(value: unknown): Record<string, unknown> | null {
  return value && typeof value === "object" && !Array.isArray(value) ? (value as Record<string, unknown>) : null;
}

/** The check itself, one child at a time so the probes do not compete. */
export async function runPc(ctx: CheckContext): Promise<PcData> {
  // Exit 1 means "a gap exists" and still prints the document, so the exit code is not tested.
  // Five commands one after the other; the header names the one that is slow.
  ctx.step?.({ id: "pc_profile", index: 1, total: 5 });
  const made = await ctx.cli(["pc_profile", "--write", "--json"]);
  const profile = object(object(made.json)?.profile);
  if (!profile) {
    throw new CheckFailed("This PC could not be checked.", made.stderr);
  }
  ctx.step?.({ id: "pc_live", index: 2, total: 5 });
  const live = await ctx.cli(["pc_profile", "--live", "--json"]);
  // Exit 1 here means items need action; the list is still printed.
  ctx.step?.({ id: "pc_setup", index: 3, total: 5 });
  const setup = await ctx.cli(["setup", "check", "--json"]);
  ctx.step?.({ id: "pc_helper", index: 4, total: 5 });
  const helper = await ctx.cli(["daemon", "status", "--json"]);
  // `signals` has no flag: its output is JSON already.
  ctx.step?.({ id: "pc_signals", index: 5, total: 5 });
  const signals = await ctx.cli(["daemon", "signals"]);
  const helperDoc = object(helper.json);
  return {
    profile,
    live: (object(object(live.json)?.live) as PcData["live"]) || null,
    setup: Array.isArray(setup.json) ? (setup.json as SetupItemData[]) : null,
    helper: helperDoc?.schema === "daemon-status.v1" ? (helperDoc as unknown as PcData["helper"]) : null,
    signals: object(signals.json),
  };
}

// Once per session, and on opening Settings when the last check is over a day old (plan 4A.1).
export const kind: CheckDefinition<PcData> = {
  kind: "pc",
  run: runPc,
  triggers: { startup: true, maxAgeMs: 24 * 60 * 60 * 1000 },
  needsFolder: false,
  // Hardware, tool setup and helper state hold for the whole PC: one window's result serves the others.
  machineWide: () => true,
};
