/*
 * Check > For Translators: the manual tools that need someone who reads the language (plans/non_native_fix_flow.md
 * section c, decisions 1 and 4). A developer who does not read the language never needs this tab: Problems holds the
 * rule fixes, Dismiss All, Revert to English and Retranslate, and hands the rest to an AI tool.
 *
 * What lives here: Edit (write the text by hand), It's Fine (accept a check), Allow This Difference, Add to Glossary and
 * Check Meaning with Model, on the same problem rows Problems lists (the same project check; no second scan), grouped by
 * language, plus the bulk "Mark N as Fine". Every handler stays in tabs/problems.ts (one write path, one backup and Undo
 * mechanism); this controller forwards the clicks to it with its own context, so its notices, row errors and Undo lines
 * are this tab's own and appear in the card where the click was made.
 *
 * It is reached only by an explicit click: no badge, no count, never opened by itself, never a warning (style guide 7.16).
 *
 * No vscode import: the controller is tested without VS Code.
 */
import { ControlSpec, TabContext, TabController } from "../tab";
import { StatusLevel } from "../status";
import { controller as problems } from "./problems";
import { problemsState } from "./problems";
import { ProblemsState, RowView, screenRows } from "./problemsModel";

/**
 * Every control of the tab, by inventory id (owner rule R34). These five moved here from Problems with their
 * handlers unchanged; Allow Changes is the notice's own button when a write needs the project's approval.
 */
const CONTROLS: ControlSpec[] = [
  { fn: "set.value", label: "Edit", gate: "write" },
  { fn: "set.accept_finding", label: "It's Fine", gate: "write" },
  // Settings UI plan 4.5: the project lists placed on the row they are about (tool's copy; Save to Project writes them).
  { fn: "projconf.change", label: "Allow This Difference", gate: "write" },
  { fn: "projconf.change", label: "Add to Glossary", gate: "write" },
  { fn: "semantic_check", label: "Check Meaning with Model", gate: "model" },
  // The undo of a hand tool's result line (it's-fine records are taken back through the same handler as on Problems).
  { fn: "set.unaccept_finding", label: "Undo", gate: "write" },
  { fn: "projects.approve", label: "Allow Changes", gate: "write" },
];

/** The ops this tab forwards to the Problems handlers; anything else a page script sends is refused with a visible line. */
// "dismiss" closes a notice or an Undo line (the close button on the result lines this tab draws).
const FORWARDED_OPS: readonly string[] = ["edit", "fine", "allowDiff", "glossary", "meaning", "approveProject", "undo", "dismiss"];

/** What the screen is sent: the Problems state cut to what this tab draws (rows that offer a hand tool, and their results). */
export type TranslatorsState = Pick<ProblemsState, "status" | "checkedAt" | "unavailable" | "error" | "stale" | "languages" | "rows"
  | "busy" | "errors" | "notice" | "undos" | "focus" | "dev" | "translation" | "settings" | "notes" | "outdated" | "rowsTrimmed">;

/** True when a row offers at least one hand tool: only those rows are listed. */
function hasHandTool(row: RowView): boolean {
  return (row.translatorActions || []).length > 0;
}

/**
 * The tab's state: the one project check the Problems tab reads, with only the rows a translator can act on. An unused
 * text has no translation to judge, so it never appears here (it has no hand tools anyway).
 */
export function translatorsState(ctx: TabContext): TranslatorsState {
  // screenRows trims a huge project to a sendable size exactly as Problems does; the filter then keeps hand-tool rows.
  const s = screenRows(problemsState(ctx));
  return {
    status: s.status, checkedAt: s.checkedAt, unavailable: s.unavailable, error: s.error, stale: s.stale, languages: s.languages,
    rows: s.rows.filter(hasHandTool), busy: s.busy, errors: s.errors, notice: s.notice, undos: s.undos, focus: s.focus,
    dev: s.dev, translation: s.translation, settings: s.settings, notes: s.notes, outdated: s.outdated, rowsTrimmed: s.rowsTrimmed,
  };
}

export const controller: TabController = {
  id: "translators",
  section: "audit",
  // The same checks as Problems: this tab reads the same project check, so opening it never scans twice.
  checks: problems.checks,
  watches: problems.watches,
  controls: CONTROLS,
  state: translatorsState,
  // No badge and no count: the tab is a place to go on purpose, never a thing that asks for attention.
  count: () => null,
  // No status color of its own: nothing here is a warning, and the Problems tab carries the project's level.
  level(): StatusLevel | null {
    return null;
  },
  // The anchors are Problems' own (row:<id>, actions): this tab's rows are drawn with the same data-anchor names.
  anchor(op, args, ctx) {
    return problems.anchor ? problems.anchor(op, args, ctx) : null;
  },
  async handle(op, args, ctx) {
    // Only the hand tools, the Undo of their lines and the notice's Allow Changes belong here.
    if (!FORWARDED_OPS.includes(op)) {
      // A forged or stale op still gets a visible answer (no silent clicks); it names where the tool is.
      // The line alone had no fix (rule 7.11): Open Problems switches to the tab that owns the action, in the same card.
      ctx.notice?.(ctx.t("That action is not part of For Translators. Use the [Problems tab](tab:problems)."),
        { label: ctx.t("Open Problems"), tab: "problems" });
      ctx.refresh();
      return;
    }
    await problems.handle(op, args, ctx);
  },
  async confirm(id, ctx) {
    // The questions and Undo lines this tab asked are answered by the same code that asked them.
    await problems.confirm!(id, ctx);
  },
  focus(args, ctx) {
    problems.focus(args, ctx);
  },
};
