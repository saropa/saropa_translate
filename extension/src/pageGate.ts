/*
 * The gate every page button passes before its command runs (pure; the panel does the VS Code part).
 *
 * Rules (owner, sidebar spec):
 *   - a write that has a preview runs only after that preview ran on exactly the same field values
 *     in this page; changing a field drops the preview;
 *   - a deletion always asks, inline on the page (there are no modal dialogs);
 *   - a write without a preview asks inline, naming the change;
 *   - a download or a model run asks inline, naming what will run; only the click on that
 *     confirm button may add the owner go-ahead, and only to that one child process's environment;
 *   - nothing else ever carries the owner go-ahead (it is removed from every child environment);
 *   - a click on an inline confirm button counts as the typed "yes" (owner ruling O1): only the
 *     commands that ask for one get the click signal, and only on a run from that click.
 */
import { Action, Built, Ctx, Values } from "./pageSpecs";
import { Translate } from "./types";

/** The owner go-ahead variable and value (scripts/.shared/i18n/target_paths.py). */
export const OWNER_GO_ENV = "SAROPA_TRANSLATE_OWNER_GO";
export const OWNER_GO_VALUE = "run-it";
/** The confirm-click variable and value (scripts/.shared/hub/cli/_common.py). */
export const CLICK_ENV = "SAROPA_TRANSLATE_CLICK";
export const CLICK_VALUE = "confirmed";
/** Variables never passed to a child unasked: the go-ahead, the click and the agent-only target (test isolation). */
const DROPPED = [OWNER_GO_ENV, CLICK_ENV, "SAROPA_TRANSLATE_TARGET", "SAROPA_I18N_MACHINE_TRANSLATE"];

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

/** What the panel must do for one click. */
export type Decision =
  | { kind: "refuse"; reason: string }
  | { kind: "run"; built: Extract<Built, { script: string }>; confirm: string | null; terminal: boolean; ownerGo: boolean };

/** A stable text for a card's values, so an apply must match its preview exactly. */
export function valuesKey(v: Values): string {
  return JSON.stringify(Object.keys(v).sort().map((k) => [k, v[k]]));
}

/** Previews seen in one page: "<card>|<preview action id>" -> values key. */
export class PreviewState {
  private readonly seen = new Map<string, string>();

  /** Record a finished preview of these values. */
  record(card: string, previewId: string, v: Values): void {
    this.seen.set(`${card}|${previewId}`, valuesKey(v));
  }

  /** True when that preview ran on exactly these values. */
  has(card: string, previewId: string, v: Values): boolean {
    return this.seen.get(`${card}|${previewId}`) === valuesKey(v);
  }

  /** Drop the card's previews (a field changed, or an apply used them). */
  clear(card: string): void {
    for (const key of [...this.seen.keys()]) {
      if (key.startsWith(`${card}|`)) {
        this.seen.delete(key);
      }
    }
  }
}

/** A confirmation waiting on the page: which action, its text and the exact values it names. */
export interface Pending {
  action: string;
  text: string;
  key: string;
}

/** True when the confirm button belongs to this action and the values are still the ones it named. */
export function confirms(pending: Pending | undefined, actionId: string, v: Values): boolean {
  return !!pending && pending.action === actionId && pending.key === valuesKey(v);
}

/**
 * Decide one click. `confirmWrites` is the Run section option that asks before every change even
 * after its preview.
 */
export function decide(action: Action, card: string, v: Values, ctx: Ctx, previews: PreviewState, t: Translate,
                       confirmWrites: boolean): Decision {
  // A VS Code command button never reaches here; the panel runs it directly.
  if (!action.build) {
    return { kind: "refuse", reason: t("This button has no command.") };
  }
  const built = action.build(v, ctx, t);
  if ("problem" in built) {
    return { kind: "refuse", reason: built.problem };
  }
  // The apply must follow its own preview of the same values (preview-then-click).
  if (action.needs && !previews.has(card, action.needs, v)) {
    return { kind: "refuse", reason: t("Show the preview of these exact choices first.") };
  }
  const text = action.confirm ? action.confirm(v, ctx, t) : "";
  let confirm: string | null = null;
  // Deletions, downloads and model runs always ask; their text names what happens.
  if (action.gate === "delete" || action.gate === "download" || action.gate === "model") {
    confirm = text || t("Continue with {action}?", { action: action.label });
  } else if (action.gate === "write") {
    // A write with no preview asks with its change named; one after a preview asks only when its text
    // says so (a removal) or the confirm-every-change option is on.
    if (!action.needs || text || confirmWrites) {
      confirm = text || t("Continue with {action}?", { action: action.label });
    }
  } else if (action.gate === "terminal" && text) {
    confirm = text;
  }
  return { kind: "run", built, confirm, terminal: action.gate === "terminal", ownerGo: action.gate === "model" };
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
