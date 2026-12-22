/*
 * Quick Fix for a text the Problems panel flags in the editor (owner request: "i want the extension to fix issue").
 *
 * Why: the diagnostics ([brand_name_changed], [placeholder_changed], [unreadable_text], ...) showed a defect on a
 * translation line, but the only lightbulb action opened the Problems screen. This is the fix on the line itself, and
 * it reuses what the tool already has; nothing here repairs or translates a text:
 *   1. A rule repair first (`repair --preview --select`, then `repair --apply --select`): a dropped {placeholder},
 *      brand name or plural form is put back by the tool's own rules, no model. Written with a backup; Undo is the
 *      tool's `restore --run`.
 *   2. Otherwise the text is marked for the next translation run (`levels queue --select`, the Problems screen's
 *      Retranslate). Marking is all this does: no model starts and no go-ahead is used; the person starts the run on
 *      Translate, which is the owner's go-ahead for it. Undo is the tool's `levels undo --action-id`.
 *   A suggestion a person must read first (`needs_review`) is never written from here: it falls back to marking.
 *
 * Every outcome is a visible notice that says what happened and where the next step is. No vscode import: the host
 * hands in the run start, the notice and the temp files, so the whole flow is tested under plain node.
 */
import { RunOutcome, RunRequest } from "../screens/runService";
import { RETRANSLATE_KINDS, fixUndoArgs, repairApplyArgs, repairApplyResult } from "../screens/tabs/problemsModel";
import { ruleOfKind } from "../diagnosticCodes";
import { levelsUndoArgs, queueArgs, selectionJson } from "../screens/tabs/reviewModel";
import { Translate } from "../types";

/**
 * The rules (diagnostic codes) a fix or a new translation can clear: the same kinds the Problems screen's Retranslate
 * button takes (RETRANSLATE_KINDS, one list), by their readable rule names. Missing and unused texts are not: the
 * next run translates a missing one, and an unused one is removed on Problems.
 */
export const FIXABLE_RULES: ReadonlySet<string> = new Set(RETRANSLATE_KINDS.map((kind) => ruleOfKind(kind)));

/** The rules whose damage a rule repair can often put right with no model (the rest are marked for a new translation). */
const RULE_REPAIRABLE: ReadonlySet<string> = new Set([
  "placeholder_changed", "plural_forms_broken", "markup_broken", "unreadable_text", "brand_name_changed",
]);

/** What the quick fix needs to know about one flagged text. */
export interface FindingFixTarget {
  /** The project's registered name, as the tool's commands take it. */
  project: string;
  /** The problem's id (the repair selection takes it). */
  problemId: string;
  /** The translation file as the tool names it (the queue selection needs it). */
  resource: string;
  key: string;
  locale: string;
  /** The language's readable name, for the notice. */
  language: string;
  /** The readable rule name of the diagnostic. */
  rule: string;
}

/** True when a quick fix is offered for the rule. */
export function isFixableRule(rule: string): boolean {
  return FIXABLE_RULES.has(rule);
}

/**
 * The action's name, worded for the act it does first. A rule that a repair can often clear says "Fix"; the notice then
 * says which of the two happened. The others only ever mark the text for a new translation.
 */
export function fixTitle(rule: string, t: Translate): string {
  return RULE_REPAIRABLE.has(rule) ? t("Fix this string") : t("Re-translate this string");
}

/** `repair <project> --preview --select FILE --json`: only the chosen problem, no run planning (repair.v1). */
export function previewArgs(project: string, selectFile: string): string[] {
  return ["repair", "--preview", "--select", selectFile, "--json", "--", project];
}

/** `levels queue` with the action id, so Undo can take back exactly this marking (levels undo --action-id). */
export function queueRequestArgs(project: string, selectFile: string, actionId: string): string[] {
  return [...queueArgs(project, selectFile), "--action-id", actionId, "--json"];
}

/**
 * The id of the safe rule repair for one problem in a repair.v1 preview, or null when there is none. A repair flagged
 * `needs_review` is a suggestion a person must read, so it is never picked here.
 */
export function safeRepairId(json: unknown, problemId: string): string | null {
  const repairs = (json as { repairs?: unknown } | null)?.repairs;
  if (!Array.isArray(repairs)) {
    return null;
  }
  for (const r of repairs) {
    const row = r as { id?: unknown; problem_id?: unknown; needs_review?: unknown } | null;
    if (row && row.problem_id === problemId && !row.needs_review && typeof row.id === "string" && row.id) {
      return row.id;
    }
  }
  return null;
}

/** The backup run name of a repair-apply.v1 answer (the folder name the `backup` path ends in), or null. */
export function backupRunName(json: unknown): string | null {
  const backup = (json as { backup?: unknown } | null)?.backup;
  if (typeof backup !== "string" || !backup) {
    return null;
  }
  const name = backup.replace(/[\\/]+$/, "").split(/[\\/]/).pop();
  return name || null;
}

/** One button on a notice. */
export interface FixNoticeAction {
  label: string;
  run(): unknown;
}

export interface FindingFixDeps {
  t: Translate;
  /** Starts one tool run (the run service); never rejects. */
  start(request: RunRequest): Promise<RunOutcome>;
  /** Shows one notice with buttons (the window's one-at-a-time notice gate). */
  notify(severity: "info" | "hard", text: string, actions: FixNoticeAction[]): void;
  /** Writes a selection file into the system temp folder; returns its path. */
  writeTemp(text: string): string;
  removeTemp(file: string): void;
  /** A fresh 32-hex action id (the tool's format). */
  newActionId(): string;
  /** Opens the Translate screen, where the person starts the run. */
  openTranslate(): void;
  /** Opens the Problems screen, where Allow Changes and the row's own buttons are. */
  openProblems(): void;
  /** Opens a log file. */
  openLog(file: string): void;
  log(line: string): void;
}

/** The quick fix: one flagged text at a time. */
export class FindingFix {
  /** Texts being fixed now ("project|resource|key|locale"), so a second click on the same one is told, not run twice. */
  private readonly busy = new Set<string>();

  constructor(private readonly deps: FindingFixDeps) {}

  /** The lightbulb's click: rule repair when one is safe, else mark the text for the next run. Always ends in a notice. */
  async fix(target: FindingFixTarget): Promise<void> {
    const { t } = this.deps;
    const id = [target.project, target.resource, target.key, target.locale].join("|");
    if (this.busy.has(id)) {
      this.deps.notify("info", t("{key} in {language} is already being fixed.", { key: target.key, language: target.language }), []);
      return;
    }
    this.busy.add(id);
    try {
      // The problem is looked up again by the tool: an id whose text changed since the check matches nothing, so a
      // stale lightbulb never rewrites a text nobody looked at.
      if (RULE_REPAIRABLE.has(target.rule) && await this.tryRepair(target)) {
        return;
      }
      await this.queue(target);
    } finally {
      this.busy.delete(id);
    }
  }

  /** Step 1. True when the text was fixed by rule (the notice is told); false to fall back to marking it. */
  private async tryRepair(target: FindingFixTarget): Promise<boolean> {
    const { t } = this.deps;
    const file = this.deps.writeTemp(JSON.stringify([target.problemId]));
    let repairId: string | null = null;
    try {
      const preview = await this.deps.start({ tab: "problems", label: t("Looking for a rule fix"), script: "translate",
        args: previewArgs(target.project, file), log: "onFailure", auto: true });
      repairId = preview.ok ? safeRepairId(preview.json, target.problemId) : null;
    } finally {
      this.deps.removeTemp(file);
    }
    // No safe repair (or the preview could not run): the fallback below says so; nothing was written.
    if (!repairId) {
      return false;
    }
    const applyFile = this.deps.writeTemp(JSON.stringify([repairId]));
    let outcome: RunOutcome;
    try {
      outcome = await this.deps.start({ tab: "problems", label: t("Fixing {key} in {language}", { key: target.key, language: target.language }),
        script: "translate", args: repairApplyArgs(target.project, applyFile), log: "always", click: true,
        writesProject: true, writesLocales: [target.locale] });
    } finally {
      this.deps.removeTemp(applyFile);
    }
    const result = repairApplyResult(outcome.json);
    const run = backupRunName(outcome.json);
    // Written: the one outcome where a model-free fix reached the file.
    if (result && result.written.length > 0) {
      const actions: FixNoticeAction[] = [];
      // A backup run name is what restore needs; without one no Undo is offered (never a button that cannot work).
      if (run) {
        actions.push({ label: t("Undo"), run: () => this.undoRepair(target, run) });
      }
      this.deps.notify("info", t("Fixed {key} in {language} by rule. No model ran. A backup is kept, and Undo takes it back.",
        { key: target.key, language: target.language }), actions);
      return true;
    }
    // A refusal for the project (changes not allowed, protected) would refuse the marking too: say it once, with its fix.
    if (!outcome.ok && !result) {
      this.failed(target, outcome, t("The fix could not be written."));
      return true;
    }
    // Refused for this text alone (it changed since the check): marking it for a new translation is still right.
    return false;
  }

  /** Step 2: mark the text for the next translation run, with an action id so Undo can take back exactly this. */
  private async queue(target: FindingFixTarget): Promise<void> {
    const { t } = this.deps;
    const actionId = this.deps.newActionId();
    const file = this.deps.writeTemp(selectionJson([{ resource: target.resource, key: target.key, locale: target.locale }]));
    let outcome: RunOutcome;
    try {
      // The marking writes the tool's level history, not a translation file (as the Problems screen's Retranslate).
      outcome = await this.deps.start({ tab: "problems", label: t("Marking {key} in {language} for the next run", { key: target.key, language: target.language }),
        script: "translate", args: queueRequestArgs(target.project, file, actionId), log: "onFailure", click: true,
        writesProject: true, writesLocales: [] });
    } finally {
      this.deps.removeTemp(file);
    }
    const doc = outcome.json as { written?: unknown } | null;
    const written = typeof doc?.written === "number" ? doc.written : 0;
    if (!outcome.ok || written < 1) {
      // Exit 0 with nothing written: the text is already marked, locked or approved; the Problems row says which.
      if (outcome.ok) {
        this.deps.notify("info", t("{key} in {language} was not marked: it is already marked, approved or locked. Open [Problems](tab:problems) to see why.",
          { key: target.key, language: target.language }), [{ label: t("Open Problems"), run: () => this.deps.openProblems() }]);
        return;
      }
      this.failed(target, outcome, t("The text could not be marked for the next run."));
      return;
    }
    this.deps.notify("info", t("Marked {key} in {language} for the next translation run. Nothing was translated. Start the run on Translate when ready.",
      { key: target.key, language: target.language }), [
      { label: t("Open Translate"), run: () => this.deps.openTranslate() },
      { label: t("Undo"), run: () => this.undoQueue(target, actionId) },
    ]);
  }

  /** A failed run: what failed, why (the tool's own sentence when it gave one) and the button that leads to the fix. */
  private failed(target: FindingFixTarget, outcome: RunOutcome, what: string): void {
    const { t } = this.deps;
    this.deps.log(`finding fix: ${target.key}/${target.locale} ${outcome.reason}, exit ${outcome.code}`);
    const why = outcome.message || outcome.summary || "";
    const actions: FixNoticeAction[] = [
      // Allow Changes (the usual reason a write is refused) and each row's own buttons live on Problems.
      { label: t("Open Problems"), run: () => this.deps.openProblems() },
    ];
    const log = outcome.log;
    if (log) {
      actions.push({ label: t("Open Log"), run: () => this.deps.openLog(log) });
    }
    this.deps.notify("hard", `${what} ${why} ${t("Open [Problems](tab:problems): if changes are not allowed for this project, press Allow Changes there, then try again.")}`.replace(/\s+/g, " ").trim(), actions);
  }

  /** Undo of a rule fix: the tool puts back only the text that run wrote, and refuses when it changed since. */
  private async undoRepair(target: FindingFixTarget, run: string): Promise<void> {
    const out = await this.deps.start({ tab: "problems", label: this.deps.t("Undoing the fix"), script: "translate",
      args: fixUndoArgs(target.project, run), log: "onFailure", click: true, writesProject: true, writesLocales: [target.locale] });
    this.undone(target, out);
  }

  /** Undo of a marking: the tool takes back exactly this action's level record. */
  private async undoQueue(target: FindingFixTarget, actionId: string): Promise<void> {
    const out = await this.deps.start({ tab: "problems", label: this.deps.t("Undoing the marking"), script: "translate",
      args: levelsUndoArgs(target.project, actionId), log: "onFailure", click: true, writesProject: true, writesLocales: [] });
    this.undone(target, out);
  }

  /** The visible end of an Undo: done, or the tool's reason and where to go. */
  private undone(target: FindingFixTarget, out: RunOutcome): void {
    const { t } = this.deps;
    const doc = out.json as { ok?: unknown; refused_reason?: unknown; reason?: unknown } | null;
    // The tool refuses for good when the text changed since: its sentence says so, and the row is the place to edit it.
    const refused = doc && (doc.ok === false || typeof doc.refused_reason === "string");
    if (out.ok && !refused) {
      this.deps.notify("info", t("Undone: {key} in {language} is back as it was.", { key: target.key, language: target.language }), []);
      return;
    }
    const why = typeof doc?.reason === "string" && doc.reason ? doc.reason : out.message || out.summary || "";
    this.deps.notify("hard", `${t("{key} in {language} could not be put back.", { key: target.key, language: target.language })} ${why} ${t("Open [Problems](tab:problems) to edit the text by hand.")}`.replace(/\s+/g, " ").trim(),
      [{ label: t("Open Problems"), run: () => this.deps.openProblems() }]);
  }
}
