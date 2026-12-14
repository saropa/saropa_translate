/*
 * The environment of every child process the extension starts (pure; no VS Code).
 *
 * Rules (owner):
 *   - only a click on an inline confirm button may add the owner go-ahead, and only to that one child
 *     process's environment (the confirm bar is screens/confirm.ts);
 *   - nothing else ever carries the owner go-ahead (it is removed from every child environment);
 *   - a click on an inline confirm button counts as the typed "yes" (owner ruling O1): only the
 *     commands that ask for one get the click signal, and only on a run from that click;
 *   - a clicked approval change (`projects approve|revoke`), and a clicked after_run act (Allow Step, Run Now,
 *     turning an automatic run on, Use This Python), runs without the agent-session markers the
 *     extension host inherited; no other command and no terminal ever has them removed, with one
 *     exception: every clicked run, and `after_run run-auto`, drops the one variable
 *     LEAKED_BY_ANOTHER_EXTENSION names.
 */

/** The owner go-ahead variable and value (scripts/.shared/i18n/target_paths.py). */
export const OWNER_GO_ENV = "SAROPA_TRANSLATE_OWNER_GO";
export const OWNER_GO_VALUE = "run-it";
/** The confirm-click variable and value (scripts/.shared/hub/cli/_common.py). */
export const CLICK_ENV = "SAROPA_TRANSLATE_CLICK";
export const CLICK_VALUE = "confirmed";
/** Variables never passed to a child unasked: the go-ahead, the click and the agent-only target (test isolation). */
const DROPPED = [OWNER_GO_ENV, CLICK_ENV, "SAROPA_TRANSLATE_TARGET", "SAROPA_I18N_MACHINE_TRANSLATE"];

/**
 * The one agent marker removed from a clicked run, named here and nowhere else in the extension.
 * The Claude Code extension assigns it to process.env of the extension host that all extensions
 * share, so every child inherited it and the Python gate refused the owner's own click as an agent
 * session. A real agent session also sets CLAUDECODE or CLAUDE_CODE_* variables, which are passed on
 * and still refused.
 *
 * Constraint: a session that set ONLY this variable would not be refused on a clicked run. It cannot
 * be told apart from the leak (same name, any value), so no check here would be sound. The drop is
 * limited to a person's confirmed click in a screen, and to the automatic `after_run run-auto` the
 * extension starts itself under the owner's per-step opt-in (isAutoAfterRun); terminals, checks and
 * every other automatic run keep the variable, and the Python gate (agent_variables) still counts it.
 */
export const LEAKED_BY_ANOTHER_EXTENSION = "CLAUDE_AGENT_SDK_VERSION";

/**
 * The agent-session markers `projects approve` refuses on: the same names and prefix as
 * AGENT_ENV_NAMES and AGENT_ENV_PREFIXES in scripts/.shared/i18n/target_paths.py. Kept in step by
 * hand; a test compares the two lists.
 */
export const AGENT_MARKER_NAMES: readonly string[] = [
  "CLAUDECODE", "AI_AGENT", "CLAUDE_PID", "CLAUDE_EFFORT", LEAKED_BY_ANOTHER_EXTENSION,
  "CURSOR_AGENT", "CURSOR_TRACE_ID", "CODEX_SANDBOX", "CODEX_SANDBOX_NETWORK_DISABLED",
  "GEMINI_CLI", "AIDER_MODEL",
];
export const AGENT_MARKER_PREFIXES: readonly string[] = ["CLAUDE_CODE_"];
/**
 * Under the prefix but user configuration, not a marker (USER_CONFIG_ENV_NAMES in Python): kept.
 * Exported so the parity test compares it with the Python list too.
 */
export const USER_CONFIG_NAMES: readonly string[] = ["CLAUDE_CODE_TMPDIR"];

/**
 * True for an environment variable name Python counts as an agent-session marker. Compared in upper
 * case: Windows variable names are case-insensitive and Python's os.environ upper-cases them there,
 * so "ClaudeCode" in VS Code's environment is still CLAUDECODE to the guard.
 */
export function isAgentMarker(name: string): boolean {
  const upper = name.toUpperCase();
  // User configuration is checked first, since the prefix would otherwise catch it.
  if (USER_CONFIG_NAMES.includes(upper)) {
    return false;
  }
  return AGENT_MARKER_NAMES.includes(upper) || AGENT_MARKER_PREFIXES.some((p) => upper.startsWith(p));
}

/**
 * A copy of *env* without any agent-session marker (isAgentMarker, so the one list and the one case rule). Used for
 * the background helper the extension itself starts: VS Code may have been opened from an AI agent's terminal, and the
 * helper would then inherit the agent's markers and refuse every job until VS Code was restarted. The start is the
 * owner's own act in this window (a click on a screen, the Translate-when-idle switch, or jobs the owner queued);
 * a process an agent starts on its own (a terminal command) never goes through here and keeps its markers, so the
 * Python guard (target_paths.agent_variables, idle_jobs.REFUSED_AGENT_SESSION) is unchanged for it.
 */
export function withoutAgentMarkers(env: Record<string, string | undefined>): Record<string, string | undefined> {
  const out: Record<string, string | undefined> = {};
  for (const [k, v] of Object.entries(env)) {
    // Compared the way the guard compares (upper case), so "ClaudeCode" is dropped as well.
    if (!isAgentMarker(k)) {
      out[k] = v;
    }
  }
  return out;
}

/**
 * The two sentences the tool gives for a job made in an AI agent session: the twin of `agent_refusal` in
 * scripts/.shared/daemon/schema.py, word for word (a test on each side pins the same text). They name no
 * environment variable and end in exactly one period, so a caller never doubles it. The step they name (Stop
 * Background Helper in Setup > Settings) is a button the notice draws, never only an instruction.
 */
export const AGENT_REFUSAL_HELPER = "The background helper cannot run this job: it was started from an AI agent session, "
  + "which may not run translation. Press Stop Background Helper in Setup > Settings, then start the job again.";
export const AGENT_REFUSAL_TERMINAL = "The job was not queued: it came from an AI agent session, which may not queue "
  + "translation. Queue it from VS Code or from your own terminal instead.";

/**
 * True when *text* (a helper's problem line, or several joined) is the agent-session refusal. The notice then shows
 * the sentence as it is and offers Open Settings, instead of wrapping it as an unknown refusal with Check Again.
 */
export function isAgentRefusal(text: string): boolean {
  return text.includes(AGENT_REFUSAL_HELPER) || text.includes(AGENT_REFUSAL_TERMINAL);
}

/**
 * True for the two translate.py commands that change a project's write approval: `projects approve`
 * and `projects revoke`. Only these, started from the owner's click on the screen, run without the
 * agent markers VS Code's process inherited: the owner clicked, so the run is the owner's own act.
 * Terminals and every other command keep the markers, so the Python guard still refuses a real agent.
 */
export function changesApproval(args: readonly string[]): boolean {
  const [command, action] = args;
  return command === "projects" && (action === "approve" || action === "revoke");
}

/**
 * True for the `after_run` acts the owner's own click consents to: Allow Step (`enable`), turning on a step's
 * automatic run (`auto STEP on`), Run Now (`run`) and Use This Python (`python STEP PATH`). args are
 * ["after_run", folder, ACTION, STEP, ...], so the action is third. run-auto is never here: it runs from the opt-in
 * around a translation run, without a click, so an agent session's markers stay on it (all but the leaked one,
 * isAutoAfterRun) and the Python guard refuses it.
 */
export function afterRunClickAct(args: readonly string[]): boolean {
  const [command, , action] = args;
  return command === "after_run" && (action === "enable" || action === "run" || action === "python" || (action === "auto" && args[4] === "on"));
}

/**
 * True for `after_run <folder> run-auto`: the steps the owner set to run by themselves, before or after a
 * translation run. No click starts it, so only the one leaked variable is dropped for it (childEnvFor); every
 * other agent marker stays and the Python guard still refuses a real agent session.
 */
export function isAutoAfterRun(args: readonly string[]): boolean {
  const [command, , action] = args;
  return command === "after_run" && action === "run-auto";
}

/**
 * True for a command whose clicked run drops every agent marker VS Code's process inherited: an approval change and
 * the after_run click acts. The person clicked a trusted button on the screen, so the run is the owner's own act; the
 * same rule as Allow Changes (fix: Allow Step and Run Now were refused as an agent session whenever VS Code was
 * started from a terminal of an AI agent, with no way to run the step from the screen).
 */
export function ownerActOnClick(args: readonly string[]): boolean {
  return changesApproval(args) || afterRunClickAct(args);
}

/**
 * True for the translate.py commands that need a typed "yes" (for `keys set --stdin`, a person): a
 * fixed list, so a click on any other button never hands out a confirmation. Previews never ask.
 */
export function asksTypedYes(args: readonly string[]): boolean {
  // Only options before "--" count: after it, a value such as a text id may look like an option.
  const end = args.indexOf("--");
  const options = end < 0 ? args : args.slice(0, end);
  const [command, action] = args;
  if (options.includes("--preview")) {
    return false;
  }
  return (command === "keys" && action === "set" && options.includes("--stdin"))
    || (command === "setup" && action === "fix")
    || (command === "keyscan" && action === "remove")
    || (command === "projects" && action === "approve")
    // Settings UI plan step 3: a change that widens what the tool may do (sending texts online, keys from
    // environment variables, assistants on their own) is saved only with its confirm click. Save Changes
    // is not a confirm click, so it never carries the signal.
    || (command === "settings" && action === "set")
    // UI plan 9.6: allowing a project's after-translation step, turning on its automatic run, Run Now and choosing a
    // script's Python are the owner's own act (after-run.v1 "Consent"). Fix: `python` was missing, so Use This Python
    // never carried the click and the tool refused it as not confirmed.
    || afterRunClickAct(args);
}

/**
 * The environment for one child process. The go-ahead and the click signal are removed from whatever
 * VS Code inherited. The go-ahead is added back only for a model run, the click signal only for a
 * command of asksTypedYes (`args` of translate.py), both only when the confirm button was clicked, for
 * that process alone. Python prints
 * UTF-8 so arrows and non-Latin text in the output do not crash a Windows console encoding.
 */
export function childEnvFor(base: Record<string, string | undefined>, ownerGo: boolean, clicked: boolean,
                            args: readonly string[] = []): Record<string, string> {
  const out: Record<string, string> = {};
  for (const [k, v] of Object.entries(base)) {
    // Fix (review): compared in upper case. Windows variable names are case-insensitive and Python
    // upper-cases them there, so an inherited "saropa_translate_owner_go" passed through the exact-case
    // check and reached every child as the owner go-ahead.
    if (v !== undefined && !DROPPED.includes(k.toUpperCase())) {
      out[k] = v;
    }
  }
  out.PYTHONIOENCODING = "utf-8";
  // Only for a run a person clicked, and for run-auto; other automatic runs keep the environment as
  // inherited. Any case, for the same reason as above. Fix: run-auto kept the leaked variable, so with the
  // Claude Code extension installed every step set to run automatically was refused as an agent session.
  if (clicked || isAutoAfterRun(args)) {
    for (const k of Object.keys(out)) {
      if (k.toUpperCase() === LEAKED_BY_ANOTHER_EXTENSION) {
        delete out[k];
      }
    }
  }
  // Fix: the owner's own click on Allow Changes was refused as an agent session, because the
  // extension host inherited agent markers from the environment VS Code started in. For an approval
  // change or an after_run click act the owner clicked, and only for those, every marker the Python
  // guard reads is removed. Automatic runs (run-auto, clicked=false) keep them.
  if (clicked && ownerActOnClick(args)) {
    for (const k of Object.keys(out)) {
      if (isAgentMarker(k)) {
        delete out[k];
      }
    }
  }
  // Both conditions: the action runs a model AND the person clicked its confirm button.
  if (ownerGo && clicked) {
    out[OWNER_GO_ENV] = OWNER_GO_VALUE;
  }
  // The click is the typed "yes" (O1) only for the commands that ask for one.
  if (clicked && asksTypedYes(args)) {
    out[CLICK_ENV] = CLICK_VALUE;
  }
  return out;
}

/** The variable that names the language of the tool's own messages (hub/l10n/resolve.py). */
export const LOCALE_ENV = "SAROPA_TRANSLATE_LOCALE";

/**
 * The environment a child starts from, with VS Code's display language as the language of the tool's
 * messages (settings UI plan 4.6 item 2, gap G8). Python resolves the language as: the tool's own
 * setting (B1), then this variable, then the OS, so a language chosen on Setup > Settings still wins.
 * A variable the user already set on the PC is the user's own choice and is kept as it is; the name is
 * compared in upper case, the way Windows and Python's os.environ treat it. An empty language (a host
 * that gives none) changes nothing. Returns a copy: the extension host's own environment is never changed.
 */
export function withDisplayLanguage(base: Record<string, string | undefined>,
                                    language: string | null | undefined): Record<string, string | undefined> {
  const out = { ...base };
  const tag = typeof language === "string" ? language.trim() : "";
  // No language from the host, or the user's own value on the PC: leave the environment as it is.
  if (!tag || Object.keys(out).some((k) => k.toUpperCase() === LOCALE_ENV && out[k] !== undefined && out[k] !== "")) {
    return out;
  }
  out[LOCALE_ENV] = tag;
  return out;
}
