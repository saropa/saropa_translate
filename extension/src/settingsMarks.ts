/*
 * The failing line of a damaged project settings file, marked in the editor. The settings check
 * (`projconf show`) reads the file; this turns its answer into one editor diagnostic and says when a save
 * has to ask for a new check, so the file is validated as it is edited with no button.
 *
 * Only a line the reader gave is marked: a schema problem has none, and a guessed line would send the person
 * to a line that is not wrong. A good answer, a failed check or another project takes the mark away.
 *
 * No vscode import: the editor's diagnostics are injected (MarkPort), so this is tested without VS Code.
 */
import * as path from "path";

import type { CheckResult, ProjectConfig, SettingsProblem } from "./checks/types";
import { samePath } from "./project";
import { RULE_SETTINGS_UNREADABLE, withRule } from "./diagnosticCodes";
import type { Translate } from "./types";
import { PROJECT_FOLDER } from "./projectFolder";

/** The project's settings files, the first that exists being the one read (schema.CONFIG_NAMES). */
export const SETTINGS_FILES = ["config.yaml", "config.json"];

/** The editor's diagnostics, at most one at a time. */
export interface MarkPort {
  /** Mark one line (from 1) of a file with a message, replacing any earlier mark. */
  set(file: string, line: number, message: string): void;
  /** Take the mark away: the file reads again, or nothing true can be said about it. */
  clear(): void;
}

/** The line and column the reader gave for a damaged file, or null when it gave none. */
export function failingPlace(error: SettingsProblem): { line: number; column: number } | null {
  const { line, column } = error;
  // Anything that is not a real line number is treated as no line: nothing is marked.
  return typeof line === "number" && Number.isInteger(line) && line >= 1
    ? { line, column: typeof column === "number" && column >= 1 ? column : 1 } : null;
}

/** Keeps the editor's mark true to the newest settings check. */
export class SettingsMarks {
  /** The tool's own copy once it was reported damaged: it lies outside the project, where no file watch looks. */
  private copy: string | null = null;

  /**
   * `port` draws the mark; `t` translates its message; `on` says whether the person turned the Problems panel
   * entries on (saropaTranslate.problemsPanel.level is not Off).
   */
  constructor(private readonly port: MarkPort, private readonly t: Translate, private readonly on: () => boolean = () => true) {}

  /** One finished settings check of the open project. */
  checked(folder: string | null, result: CheckResult<ProjectConfig>): void {
    // A failed check says nothing about the file, so an old mark may no longer be true and goes.
    const error = result.ok ? result.data?.error : null;
    if (error?.copy_path) {
      this.copy = error.copy_path;
    }
    const place = error ? failingPlace(error) : null;
    const name = result.ok ? result.data?.saved?.file : null;
    const file = error?.copy_path || (folder && name ? path.join(folder, name) : null);
    // Valid, unknown, or a problem with no line: nothing is marked. Nothing either while the panel entries are off
    // (owner ruling: the tool adds no Problems entry unless turned on); the settings screens still say it.
    if (!this.on() || !error || !place || !file) {
      this.port.clear();
      return;
    }
    // The message carries the "[rule] " prefix like every other diagnostic; extension.ts sets the same rule as the code.
    this.port.set(file, place.line, withRule(RULE_SETTINGS_UNREADABLE, this.t("This settings file cannot be read: {problem} (column {column}). Correct it and save; saving checks it again.",
      { problem: error.problems?.[0] || error.reason, column: String(place.column) })));
  }

  /**
   * True when the answer kept from before (a window reload, or a project switched back to) says the file is
   * damaged: it is not reported again, so without a new check there would be no mark and no known copy.
   */
  needsRecheck(kept: CheckResult<ProjectConfig> | null): boolean {
    return !!(kept?.ok && kept.data?.error);
  }

  /**
   * True when saving `file` needs a settings check asked for here: the tool's copy (outside the project), or a
   * project settings file saved while a run has the file watch off. Otherwise the watch starts the check itself.
   */
  needsCheck(folder: string | null, file: string, watching: boolean): boolean {
    if (!folder) {
      return false;
    }
    if (this.copy && samePath(this.copy, file)) {
      return true;
    }
    return !watching && SETTINGS_FILES.some((name) => samePath(path.join(folder, PROJECT_FOLDER, name), file));
  }

  /** Another folder is the project: its mark and copy are not the new one's. */
  reset(): void {
    this.copy = null;
    this.port.clear();
  }
}
