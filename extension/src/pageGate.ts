/*
 * The environment of every child process the extension starts (pure; no VS Code).
 *
 * Rules (owner):
 *   - only a click on an inline confirm button may add the owner go-ahead, and only to that one child
 *     process's environment (the confirm bar is screens/confirm.ts);
 *   - nothing else ever carries the owner go-ahead (it is removed from every child environment);
 *   - a click on an inline confirm button counts as the typed "yes" (owner ruling O1): only the
 *     commands that ask for one get the click signal, and only on a run from that click.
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
 * The one agent marker removed from a clicked run. The Claude Code extension assigns it to
 * process.env of the extension host that all extensions share, so every child inherited it and the
 * Python gate refused the owner's own click as an agent session. A real agent session also sets
 * CLAUDECODE or CLAUDE_CODE_* variables, which are passed on and still refused.
 */
const LEAKED_BY_ANOTHER_EXTENSION = "CLAUDE_AGENT_SDK_VERSION";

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
    || (command === "projects" && action === "approve");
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
    if (v !== undefined && !DROPPED.includes(k)) {
      out[k] = v;
    }
  }
  out.PYTHONIOENCODING = "utf-8";
  // Only for a run a person clicked; automatic runs keep the environment as inherited.
  if (clicked) {
    delete out[LEAKED_BY_ANOTHER_EXTENSION];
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
