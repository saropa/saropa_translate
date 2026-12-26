/*
 * Regional versions made by spelling and word rules are written by themselves (owner: "this should be automated if set
 * up because it is basically free and instant"). No model and no click: after each good project check, when the English
 * texts or the rule-made languages changed since the last run, `translate.py variants <project> --auto --json` runs
 * once. It keeps a backup, and the Translate screen offers Undo of it.
 *
 * Runs after a translation run are the tool's own (hub.cli.run.rules_after); this covers edits to the English texts,
 * a project just set up and changes just allowed. No vscode import, so it is tested in plain Node.
 */
import * as fs from "fs";
import * as path from "path";

import type { CheckResult } from "../checks/types";
import type { ProjectCheck } from "../checks/types";
import type { RunOutcome, RunRequest } from "../screens/runService";
import type { KeptStore } from "../screens/tab";
import type { Translate } from "../types";

/** The card of the Translate screen that reports these runs and holds their Undo (translateVarieties VARIETY_ANCHOR). */
const ANCHOR = "regional";

/** What is kept per project folder: what the last run was made for, and the backup run its Undo restores. */
export interface RulesAutoRecord {
  signature: string;
  undo?: { run: string; project: string; locales: string[] };
}

/** The key of a project's record in the kept values, the same for both separators and any casing. */
export function rulesAutoKey(folder: string): string {
  return `rulesAuto:${folder.replace(/\\/g, "/").replace(/\/+$/, "").toLowerCase()}`;
}

/** The saved record, or null when none or damaged. */
export function readRulesAuto(value: unknown): RulesAutoRecord | null {
  const v = value as RulesAutoRecord | null;
  return v && typeof v === "object" && typeof v.signature === "string" ? v : null;
}

/** What the service needs from the extension. */
export interface RulesAutoDeps {
  t: Translate;
  kept: KeptStore;
  /** Start one run through the run service (never rejects). */
  start(request: RunRequest): Promise<RunOutcome>;
  requestCheck(kind: "project" | "flutter", reason: string): void;
  log(line: string): void;
  /** A file's size and time, or null when it cannot be read; replaced in tests. */
  stat?(file: string): { size: number; mtimeMs: number } | null;
}

/** The file's size and time, or null: a file that is gone simply changes the signature. */
function statFile(file: string): { size: number; mtimeMs: number } | null {
  try {
    const s = fs.statSync(file);
    return { size: s.size, mtimeMs: s.mtimeMs };
  } catch {
    return null;
  }
}

/** True for a run that found nothing to write, which then leaves no bar, log or notice behind. */
export function wroteNoRules(json: unknown): boolean {
  const doc = json as { schema?: unknown; written?: unknown; created?: unknown; refused?: unknown } | null;
  return !!doc && doc.schema === "variants-run.v1" && !doc.written && !doc.refused
    && !(Array.isArray(doc.created) && doc.created.length);
}

/** Starts the rules run when a project check shows the English texts or rule-made languages changed. */
export class RulesAuto {
  /** One run at a time per window: a check arriving during it is judged again by the check after the run. */
  private busy = false;

  constructor(private readonly deps: RulesAutoDeps) {}

  /** Judge one finished check; resolves when the run it started (if any) has ended. */
  async checkDone(result: CheckResult): Promise<void> {
    if (result.kind !== "project" || !result.ok || this.busy) {
      return;
    }
    const doc = result.data as ProjectCheck | null;
    if (!doc || doc.state !== "ok") {
      return;
    }
    const locales = doc.languages.filter((l) => l.made_by === "rules").map((l) => l.locale).sort();
    // Nothing made by rules, or a project that may not be written: the screens say which, and nothing runs. The
    // signature is not stored, so allowing changes runs the rules on the next check.
    if (!locales.length || doc.rules_blocked !== null) {
      return;
    }
    const folder = doc.project.folder;
    const stat = this.deps.stat || statFile;
    // English files only: an Undo (which puts variant files back) must not start the same write again.
    const signature = JSON.stringify([locales, doc.source.files.map((f) => {
      const s = stat(path.join(folder, f.resource));
      return [f.resource, s?.size ?? null, s?.mtimeMs ?? null];
    })]);
    const key = rulesAutoKey(folder);
    const last = readRulesAuto(this.deps.kept.get(key));
    if (last?.signature === signature) {
      return;
    }
    this.busy = true;
    try {
      const out = await this.deps.start({
        tab: "translate", label: this.deps.t("Writing regional versions"), script: "translate",
        args: ["variants", doc.project.name, "--auto", "--json"], log: "always", anchor: ANCHOR,
        // No click and no go-ahead: fixed rules, no model, and a backup of every value.
        click: false, auto: true, quietWhen: wroteNoRules, writesProject: true, writesLocales: locales,
      });
      this.deps.log(`rules auto: variants --auto ended (${out.reason}, exit ${out.code})`);
      // Another run was under way: nothing was tried, so the next check asks again.
      if (out.reason === "busy" || out.reason === "no_tool" || out.reason === "disabled") {
        return;
      }
      const run = (out.json as { backup_run?: unknown } | null)?.backup_run;
      // A failed run is kept too: it shows in the card and is not repeated until the English changes again.
      this.deps.kept.set(key, { signature, ...(typeof run === "string" && run
        ? { undo: { run, project: doc.project.name, locales } } : last?.undo ? { undo: last.undo } : {}) } satisfies RulesAutoRecord);
      if (!wroteNoRules(out.json)) {
        this.deps.requestCheck("flutter", "regional rules written");
        this.deps.requestCheck("project", "regional rules written");
      }
    } finally {
      this.busy = false;
    }
  }
}
