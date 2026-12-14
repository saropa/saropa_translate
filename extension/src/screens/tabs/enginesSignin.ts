/*
 * Setup > Engine: the "Start Ollama when this PC signs in" card.
 *
 * The engine check reads what sign-in does now (`engines status`, hub.engines.signin); this module turns
 * it into the card and runs `engines ollama-signin on|off` after the inline confirmation. Only the tool's
 * own entry is ever written or removed; anything else that starts Ollama is reported and left alone. The
 * card also says how the last sign-in start went, with Start Ollama in place when it failed.
 *
 * No vscode import: used by the Engines controller and its tests.
 */
import type { CliSignin } from "../../checks/kinds/engines";
import type { ConfirmRequest, TabContext } from "../tab";

/** The card that owns the switch's question, run bar and result. */
export const SIGNIN_ANCHOR = "signin";

/** What the confirmation remembers until its click. */
export interface SigninPending {
  kind: "signin";
  mode: "on" | "off";
}

/** One button of the card; the label is a dashboard string key. A token button is redeemed by the screen host. */
export interface SigninButton {
  op: "signin" | "signinCheck" | "startOllama";
  args: { mode: "on" | "off" } | null;
  label: string;
  token?: string;
  /** Why the last click on the token button started nothing. */
  note?: string;
}

/** The last sign-in start as one sentence of the card. */
export interface SigninLast {
  /** String key of the sentence; a failure's sentence names its fix. */
  line: string;
  /** ISO time of that start; the screen writes it on a 12-hour clock. Empty: the sentence names no time. */
  time: string;
  seconds: number;
}

/** The card as the screen gets it. */
export interface SigninView {
  level: "ok" | "neutral" | "attention";
  /** String key of the one sentence saying what happens at sign-in (and, for a warning, what to do). */
  line: string;
  /** The command the entry runs (or would run), shown so the person sees what is registered. */
  command: string | null;
  /** The command that entry starts without a window. */
  runs: string | null;
  /** Other things that start Ollama: each with the string key naming where to change it. */
  others: { line: string; name: string }[];
  /** String keys saying which sources could not be read and where to look instead. */
  unread: string[];
  /** The last sign-in start; null while there is no entry of this tool's. */
  last: SigninLast | null;
  /** True when only the failed last start makes this card a warning: its sentence is then the one to show. */
  lastIsCause: boolean;
  buttons: SigninButton[];
  /** Why the last click started nothing, or null. */
  note: string | null;
}

/** What the card needs to know about Ollama now, for a last sign-in start that failed. */
export interface SigninOllama {
  running: boolean;
  /** The token of an in-place Start Ollama button; absent where this PC has no start command. */
  startToken?: string;
  /** Why the last click on that button started nothing. */
  startNote?: string;
}

/** States that need the person: each has a button here or says where to go. */
const ATTENTION = ["on_stale", "on_disabled", "on_and_other", "unreadable"];
/** States the person can only clear outside the card: the sentence says how, and Check Again reads again. */
const LOOK_AGAIN = ["unreadable", "no_launcher", "too_long"];
/** States in which this tool has an entry, so a last sign-in start has a meaning. */
const OURS = ["on", "on_stale", "on_disabled", "on_and_other"];
/** Records that say Ollama did not come up. */
const FAILED = ["no_answer", "start_failed", "unfinished"];

/**
 * The last sign-in start's sentence, whether it still needs the person, and its button. A failure is a
 * warning only while Ollama is still not running; then Start Ollama (or the sentence) is its fix, in this card.
 */
function lastStart(signin: CliSignin, ollama: SigninOllama): { last: SigninLast | null; warn: boolean; button: SigninButton | null } {
  // An older tool reports no record at all; "never run" is only said when the tool says so.
  if (signin.last === undefined || !OURS.includes(signin.state)) {
    return { last: null, warn: false, button: null };
  }
  const record = signin.last;
  if (!record) {
    return { last: { line: "engines.signin.last.never", time: "", seconds: 0 }, warn: false, button: null };
  }
  const facts = { time: record.time, seconds: record.wait_s };
  if (!FAILED.includes(record.result)) {
    return { last: { line: `engines.signin.last.${record.result}`, ...facts }, warn: false, button: null };
  }
  // Started since: the failure is history, not something to act on.
  if (ollama.running) {
    return { last: { line: "engines.signin.last.failed_running", ...facts }, warn: false, button: null };
  }
  const button: SigninButton | null = ollama.startToken
    ? { op: "startOllama", args: null, label: "engines.signin.start", token: ollama.startToken,
      ...(ollama.startNote ? { note: ollama.startNote } : {}) } : null;
  // Without a start command no button can clear it, so the sentence says where to go.
  const line = `engines.signin.last.${record.result}${button ? "" : "_manual"}`;
  return { last: { line, ...facts }, warn: true, button };
}

/** The card for the status's sign-in facts; null with an older tool that reports none. */
export function signinView(signin: CliSignin | undefined, note: string | null, ollama: SigninOllama): SigninView | null {
  if (!signin) {
    return null;
  }
  const buttons: SigninButton[] = signin.actions.map((mode) => ({ op: "signin" as const, args: { mode },
    label: mode === "off" ? "engines.signin.turn_off" : signin.state === "on_stale" ? "engines.signin.update" : "engines.signin.turn_on" }));
  // An out-of-date entry that cannot be rewritten has no Update Entry: its own sentence says why.
  const stuck = signin.state === "on_stale" && !signin.actions.includes("on");
  const started = lastStart(signin, ollama);
  if (started.button) {
    buttons.unshift(started.button);
  }
  const unread = (signin.unreadable ?? []).map((source) => `engines.signin.unread.${source}`);
  // What cannot be changed or read from here is looked at again after the person acted outside.
  if (LOOK_AGAIN.includes(signin.state) || stuck || unread.length) {
    buttons.push({ op: "signinCheck", args: null, label: "engines.signin.check" });
  }
  // One signal for the card: a state or a failed start that needs the person; a source not read is only said.
  const level = ATTENTION.includes(signin.state) || started.warn ? "attention" : signin.state === "on" ? "ok" : "neutral";
  return { level, line: stuck ? "engines.signin.on_stale_blocked" : `engines.signin.${signin.state}`, command: signin.command,
    runs: signin.runs ?? null,
    others: signin.others.map((e) => ({ line: `engines.signin.entry.${e.kind ?? "run"}`, name: e.name })),
    unread, last: started.last, lastIsCause: started.warn && !ATTENTION.includes(signin.state), buttons, note };
}

/** The question for one click of the switch, or null when the status does not offer that change. */
export function signinConfirm(args: unknown, signin: CliSignin | undefined, t: TabContext["t"]): ConfirmRequest | null {
  const mode = (args as { mode?: unknown } | null)?.mode;
  // Only a change the status offers: what is confirmed is what runs.
  if ((mode !== "on" && mode !== "off") || !signin || !signin.actions.includes(mode)) {
    return null;
  }
  const data: SigninPending = { kind: "signin", mode };
  if (mode === "off") {
    // Owner ruling: the entry is one registry value that Turn On restores, so the switch's click is the go-ahead.
    return { text: t("Remove this tool's sign-in entry? It will no longer start Ollama."), action: t("Turn Off"), data, direct: true };
  }
  return { text: t("Add one sign-in entry for your account that starts {command} with no window and notes whether Ollama answered? No model is loaded.",
    { command: signin.runs || signin.command || "" }),
    // Owner ruling: reversible (Turn Off removes it); the card already shows the command the entry runs.
    action: signin.state === "on_stale" ? t("Update Entry") : t("Turn On"), data, direct: true };
}

/** Run the confirmed change, then read the entries again. Called from the controller's confirm(). */
export async function runSignin(p: SigninPending, ctx: TabContext): Promise<void> {
  delete ctx.memory.signinNote;
  const outcome = await ctx.run({ label: p.mode === "on" ? ctx.t("Adding the sign-in entry") : ctx.t("Removing the sign-in entry"),
    script: "translate", args: ["engines", "ollama-signin", p.mode, "--format", "json"],
    // Turning it on lets a server start later without a click, so it carries the go-ahead. A registry write
    // never waits on a running server, so there is nothing to offer again.
    ownerGo: p.mode === "on", repeat: "never", log: "always" });
  // A refused start has no run bar of its own; the card says why.
  if (["busy", "disabled", "no_tool"].includes(outcome.reason)) {
    ctx.memory.signinNote = outcome.summary;
  }
  ctx.requestCheck("engines", "sign-in entry");
  ctx.refresh();
}
