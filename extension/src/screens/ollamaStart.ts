/*
 * Start Ollama from wherever a run or check was blocked because it is not running (owner bug report:
 * "let me start ollama from anywhere we translate. don't force me to navigate when you can fix right
 * at the spot").
 *
 * The one place that knows how the start runs (`translate.py engines ollama start`, inventory row
 * engines.ollama) and how a screen offers it in place:
 *   - the Engines tab's own Start Ollama runs startOllama() after its inline confirmation;
 *   - every cause card and the run bar offer a one-click Start Ollama button (a OneClickStore token,
 *     redeemed by the screen host with ctx.clicked true, the same as Allow Changes);
 *   - the Translate tab's engine checklist offers it beside "The engine is not running".
 *
 * The owner go-ahead is unchanged: the run asks for it (ownerGo) and the run service hands it on only
 * for a real click (pageGate.childEnvFor); the Python side checks it again before any process starts
 * (hub.cli.engines._cmd_ollama_step). Nothing here starts a model.
 *
 * No vscode import: used by the screen host, tab controllers and their tests.
 */
import type { CheckResult } from "../checks/types";
import type { RunOutcome } from "./runService";
import type { TabContext } from "./tab";

/** The op name a cause's fix carries (causes.ts Fix.op): start the Ollama server in place. */
export const START_OLLAMA_OP = "startOllama";

/** The command line of the start; the same one the Engines tab's Start Ollama runs. */
export const START_OLLAMA_ARGS: readonly string[] = ["engines", "ollama", "start", "--format", "jsonl"];

/**
 * What a Start Ollama one-click token carries back to the host. `anchor` is the card whose run slot
 * shows the start's progress and result (null: the screen's header run bar).
 */
export interface StartOllamaData {
  kind: "startOllama";
  anchor: string | null;
}

/** True for the data of a Start Ollama token, so the host runs the start instead of the tab's confirm(). */
export function isStartOllama(data: unknown): data is StartOllamaData {
  return !!data && typeof data === "object" && (data as { kind?: unknown }).kind === "startOllama";
}

/**
 * The one-click key of a Start Ollama button in one card. One key per card: two buttons on one tab with
 * the same key and different anchors would replace each other's token on every redraw, so a click on
 * either would arrive stale.
 */
export function startOllamaKey(anchor: string | null): string {
  return `${START_OLLAMA_OP}:${anchor ?? ""}`;
}

/** The data of the engine check: this run's, else the last good one kept beside a failure. */
function enginesData(result: CheckResult<unknown> | null | undefined): unknown {
  return result ? (result.ok ? result.data : result.lastGood?.data ?? null) : null;
}

/**
 * Whether this PC has a start command for Ollama (engine check, `cli.ollama_commands.start`). Without
 * one the tool would refuse the start, so the screen offers the Engines tab instead, whose card says how
 * to start Ollama by hand. No engine data yet, or a status without the commands (an older tool): offered,
 * since the tool says why if it cannot start.
 */
export function canStartOllama(result: CheckResult<unknown> | null | undefined): boolean {
  const data = enginesData(result) as { cli?: { ollama_commands?: { start?: { line?: unknown; argv?: unknown } } } } | null;
  const commands = data?.cli?.ollama_commands;
  if (!commands) {
    return true;
  }
  const start = commands.start;
  return !!start && typeof start.line === "string" && !!start.line && Array.isArray(start.argv) && start.argv.length > 0;
}

/**
 * True when an engine check that began at or after `failedAt` (the end of the failed run) says Ollama is
 * running. Fix: any other check than the one on hand counted, so a check already under way when the run
 * failed, which asked Ollama before it stopped, cleared the blocked state early.
 */
export function ollamaUpSince(result: CheckResult<unknown> | null | undefined, failedAt: string | null | undefined): boolean {
  if (!result?.ok || !failedAt) {
    return false;
  }
  // A result cached by an older version has no start time; its finish time is the closest fact.
  if (Date.parse(result.startedAt ?? result.at) < Date.parse(failedAt)) {
    return false;
  }
  const data = result.data as { ollama?: { running?: unknown } } | null;
  return data?.ollama?.running === true;
}

/**
 * True for a run that failed because Ollama was not running. A tab keeps no sentence of its own for such a
 * run: the run bar words it, and its words change once Ollama answers, while a stored sentence would go on
 * saying "not running" beside Run Again.
 */
export function ollamaBlocked(outcome: Pick<RunOutcome, "cause">): boolean {
  return outcome.cause?.code === "ollama_not_running";
}

/**
 * Start the Ollama server: one run on the tab's run bar (progress, then the tool's own sentence), then
 * the engine check runs again so every card that waits on Ollama sees the new state. Called only from a
 * click (a redeemed confirm or one-click token): the go-ahead reaches the child only then.
 */
export async function startOllama(ctx: Pick<TabContext, "t" | "run" | "requestCheck">): Promise<RunOutcome> {
  const outcome = await ctx.run({ label: ctx.t("Starting Ollama"), script: "translate", args: [...START_OLLAMA_ARGS],
    // Start Ollama is the cure itself: it is never offered as Run Again.
    ownerGo: true, repeat: "never", log: "always" });
  // The tool waits a bounded time for the server to answer; the check then updates every card that waited on it.
  ctx.requestCheck("engines", "ollama start");
  return outcome;
}
