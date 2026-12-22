/*
 * Always remove broken translations (contract C12 points 1-2, owner ruling 2026-12-13), carried out after each check.
 *
 * By default only the owner's click removes a broken translation. With the setting "Always remove broken translations"
 * on (Setup > Settings, row B62, default off), a project check that finds broken text is followed by
 * `translate.py levels remove-broken <project> --apply --json`: each stored translation failing a hard check (never an
 * approved, locked, outdated or hand-written one) is removed through the tool's writer, with a backup, so the app
 * shows US English there. The removal is recorded per text and language; Problems lists it with its repeat count.
 * The run writes the project, so the run service starts a project check at its end (runService writesProject).
 *
 * The check itself says when this may run (project-check.v1 `removals.auto_ready`: the setting is on and the project,
 * by its registered name, allows changes), so a project that does not allow changes is never asked and never shows a
 * refused run. Each check is followed at most once; the check after a pass finds the removed texts missing. While a click is still writing, the pass waits for the
 * next check, so it never runs in the middle of the owner's own work.
 *
 * No vscode import: tested with fakes.
 */
import { CheckResult, ProjectCheck } from "../checks/types";
import { RunOutcome, RunRequest } from "../screens/runService";
import { safe, t } from "../errorReport";
import { Translate } from "../types";

/** What `levels remove-broken --json` answers (only the fields read here). */
export interface RemoveBrokenReport {
  enabled: boolean;
  applied: boolean;
  found: number;
  removed: number;
  refused: unknown[];
}

/** The report of one run, or null when the output is not one. */
export function parseRemoveBroken(json: unknown): RemoveBrokenReport | null {
  const doc = json as Partial<RemoveBrokenReport> | null;
  if (!doc || typeof doc !== "object" || typeof doc.removed !== "number" || typeof doc.enabled !== "boolean") {
    return null;
  }
  return { enabled: doc.enabled, applied: !!doc.applied, found: typeof doc.found === "number" ? doc.found : 0,
    removed: doc.removed, refused: Array.isArray(doc.refused) ? doc.refused : [] };
}

/** True for an answer with nothing done and nothing refused: such a run leaves no trace (RunRequest.quietWhen). */
export function removedNothing(json: unknown): boolean {
  const doc = parseRemoveBroken(json);
  return !!doc && doc.removed === 0 && doc.refused.length === 0;
}

/** The request of one pass over the project named *name*. */
export function removeBrokenRequest(t: Translate, name: string): RunRequest {
  return { tab: "problems", label: t("Removing broken translations"), script: "translate",
    args: ["levels", "remove-broken", name, "--apply", "--json"],
    log: "onFailure",
    // No click: the owner's setting is the consent (it asked to confirm when it was turned on).
    click: false, auto: true,
    quietWhen: removedNothing,
    writesProject: true, writesLocales: "all" };
}

export interface AlwaysRemoveDeps {
  t: Translate;
  start(request: RunRequest): Promise<RunOutcome>;
  log(line: string): void;
  /** True while a click is still writing (the pass then waits for the next check). */
  acting(): boolean;
  /** Told how many translations a pass removed, so the window can say so (with a way to Problems). */
  removed(count: number, project: string): void;
}

/** Follows project checks and removes broken translations when the setting allows it. */
export class AlwaysRemoveBroken {
  private busy = false;
  /** The check (its time) the last pass followed, so one check is followed once. */
  private followed: string | null = null;

  constructor(private readonly deps: AlwaysRemoveDeps) {}

  /** Called after every check; acts only on a project check that found broken text with the setting ready. */
  checkDone(result: CheckResult): void {
    const data = result.kind === "project" && result.ok ? result.data as ProjectCheck | null : null;
    if (!data || data.state !== "ok" || !data.project?.registered || !data.removals?.auto_ready || !(data.totals?.broken > 0)) {
      return;
    }
    const at = data.generated_at || result.at;
    if (this.busy || this.followed === at || this.deps.acting()) {
      return;
    }
    this.followed = at;
    void safe("always remove broken", () => this.pass(data.project.name), { severity: "warning",
      what: t("Broken translations could not be removed automatically."), todo: t("Open [Review](tab:review) and remove them there.") });
  }

  private async pass(name: string): Promise<void> {
    this.busy = true;
    try {
      const out = await this.deps.start(removeBrokenRequest(this.deps.t, name));
      const doc = parseRemoveBroken(out.json);
      this.deps.log(`always remove broken: ${out.reason}, exit ${out.code}, removed ${doc?.removed ?? "?"}`);
      // Another run holds the section: the next check tries again.
      if (out.reason === "busy") {
        this.followed = null;
        return;
      }
      if (doc && doc.removed > 0) {
        this.deps.removed(doc.removed, name);
      }
    } finally {
      this.busy = false;
    }
  }
}
