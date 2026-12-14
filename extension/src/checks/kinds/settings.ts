/*
 * Check kind "settings": the tool's own settings, their change history and the list of checked
 * projects (`settings show --json`, `settings history --json`, `projects list --json`). Read only.
 *
 * Only the settings view is required. The history and the project list are extras: when one cannot be
 * read it is null and its section says so, so one failure never hides the others.
 *
 * No vscode import.
 */
import { CheckContext, CheckDefinition, CheckFailed } from "../types";

/**
 * One row of the settings catalog (settings.v1 `catalog.rows[]`, hub/settings/catalog.py): the fields the
 * screen's allow-list reads. `set_path` is how `settings set` reaches the row (null: another writer), so
 * the screen and the command allow the same paths (settings UI plan step 3).
 */
export interface CatalogRow {
  id: string;
  store: string;
  path: string;
  group: string;
  control: string;
  choices: unknown[];
  joint: string | null;
  developer: boolean;
  default: unknown;
  read_only: boolean;
  /** The inline confirm sentence for a change that widens what the tool may do, or null. */
  confirm: string | null;
  set_scope: "shared" | "project" | null;
  set_path: string | null;
  /** The row's name and its (i) explanation in the tool's message language (settings UI plan 4.7 item 2). */
  label?: string;
  about?: string;
  /** Why a read-only row is not changed on screen, in the tool's message language; null when it can be. */
  read_only_reason?: string | null;
}

/** One group of the settings catalog (settings.v1 `catalog.groups[]`), in screen order. */
export interface CatalogGroup {
  id: string;
  /** Where the group is shown: "settings" and "settings_developer" are Setup > Settings. */
  place: string;
  developer: boolean;
  label: string;
  about: string;
}

/** A setting's value in use and where it came from (settings.v1 `effective`). */
export interface EffectiveValue {
  value: unknown;
  source: "saved" | "default" | "environment";
  /** For source "environment": the variable used instead, and the screen's own choice. */
  variable?: string;
  screen?: { value: unknown; source: "saved" | "default" };
}

/** One PC environment variable that is set (settings.v1 `overrides`, settings UI plan step 2). */
export interface EnvironmentOverride {
  id: string;
  name: string;
  /** Null when hidden: key values never leave the tool. */
  value: string | null;
  hidden: boolean;
  settings: string[];
  beats: boolean;
  level: "attention" | "ok";
  fix: string | null;
}

/** settings.v1 (docs/contracts/settings.v1.md); only the fields the screen reads. */
export interface SettingsView {
  schema: "settings.v1";
  shared: {
    languages?: string[];
    do_not_translate?: string[];
    /** B5: fixed translations, each `{term, translations: {tag: text}, note}` (hub.settings.fields._glossary). */
    glossary?: { term: string; translations?: Record<string, string>; note?: string }[];
    schedule?: { overnight?: { start?: string; stop_by?: string; days?: string[] } | null; max_gpu_hours_per_night?: number | null };
    limits?: { max_strings?: number | null; max_validation_failures?: number | null };
    storage?: { models?: string | null; cache?: string | null; tm?: string | null };
  };
  /** Absent from an older tool: the screen then allows no edit (the allow-list has nothing to read). */
  catalog?: { groups: CatalogGroup[]; rows: CatalogRow[] };
  effective?: Record<string, EffectiveValue>;
  overrides?: EnvironmentOverride[];
  /**
   * UI plan 9.7: the "Pause when the PC is busy" word the saved thresholds match (sooner, recommended,
   * later), null when they were set one by one; absent from an older tool, which has no preset command.
   */
  pause_preset?: string | null;
}

/** One change record, oldest first in the file. */
export interface HistoryRecord {
  when: string;
  who: string;
  scope: string;
  path: string;
  old: unknown;
  new: unknown;
  reason: string;
}

/** One row of projects-list.v1. */
export interface ListedProject {
  name: string;
  path: string;
  active: boolean;
  migration_approved: boolean;
  /**
   * True when the tool never writes this project (target_paths.is_protected), so Allow Changes can never
   * work. Absent from an older tool: treated as not protected, and the tool's own refusal still says so.
   */
  protected?: boolean;
  /**
   * The owner's priority: 1 runs first (Setup > Projects; the list comes in this order). Absent from an older
   * tool: the list's own position stands in.
   */
  rank?: number;
}

/** What the check gives. */
export interface SettingsData {
  view: SettingsView;
  history: HistoryRecord[] | null;
  projects: ListedProject[] | null;
}

/** The check itself. */
export async function runSettings(ctx: CheckContext): Promise<SettingsData> {
  // Three commands one after the other; the header names the one that is slow.
  ctx.step?.({ id: "settings_show", index: 1, total: 3 });
  const show = await ctx.cli(["settings", "show", "--json"]);
  const view = show.json as SettingsView | null;
  // A damaged file prints nothing on stdout (contract), so the shape test is the failure test.
  if (!view || view.schema !== "settings.v1" || !view.shared) {
    throw new CheckFailed("The settings could not be read.", show.stderr);
  }
  ctx.step?.({ id: "settings_history", index: 2, total: 3 });
  const past = await ctx.cli(["settings", "history", "--json"]);
  ctx.step?.({ id: "settings_projects", index: 3, total: 3 });
  const list = await ctx.cli(["projects", "list", "--json"]);
  const doc = list.json as { schema?: string; projects?: ListedProject[] } | null;
  return {
    view,
    history: Array.isArray(past.json) ? (past.json as HistoryRecord[]) : null,
    projects: doc?.schema === "projects-list.v1" && Array.isArray(doc.projects) ? doc.projects : null,
  };
}

// Runs when Settings opens (a result over a second old is stale) and after a saved change.
export const kind: CheckDefinition<SettingsData> = {
  kind: "settings",
  run: runSettings,
  triggers: { maxAgeMs: 1000 },
  needsFolder: false,
};
