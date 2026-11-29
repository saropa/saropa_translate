/*
 * Where the hub's files are (WS13). Two roots, as the Python core has them:
 *   repo root: the saropa_translate checkout (dashboard/ pages, scripts/translate.py, hub catalogs);
 *   data root: the per-machine hub folder (settings, audits, daemon/session.json), the twin of
 *              scripts/.shared/hub/settings/paths.py hub_root().
 * Pure functions with injected environment and file checks, so the unit tests need no real drive.
 */
import * as path from "path";

/** The data root folder name and override variable (paths.py APP_FOLDER and SETTINGS_ENV). */
export const APP_FOLDER = "saropa-translate";
export const SETTINGS_ENV = "SAROPA_TRANSLATE_SETTINGS_DIR";
/** The file that marks a folder as the hub repository. */
export const REPO_MARKER = path.join("scripts", "translate.py");

/**
 * The per-machine data root, in the order paths.py hub_root() uses: an explicit setting, the
 * override variable, %LOCALAPPDATA%\saropa-translate, then ~/.saropa-translate.
 */
export function dataRoot(explicit: string, env: Record<string, string | undefined>, home: string): string {
  // A path set by the owner wins over every default, as --settings-dir does on the CLI.
  if (explicit.trim()) {
    return explicit.trim();
  }
  const override = (env[SETTINGS_ENV] || "").trim();
  // The override variable is how tests and other tools redirect hub storage.
  if (override) {
    return override;
  }
  const local = (env.LOCALAPPDATA || "").trim();
  // Windows per-user application data (hub plan 11); the only target platform.
  if (local) {
    return path.join(local, APP_FOLDER);
  }
  return path.join(home, "." + APP_FOLDER);
}

/**
 * The hub repository root: the setting, else the folder above this extension (it ships inside the
 * repository), else the first workspace folder that holds scripts/translate.py. Null when none does.
 */
export function repoRoot(explicit: string, extensionPath: string, workspaceFolders: readonly string[],
                         exists: (file: string) => boolean): string | null {
  const candidates = [explicit.trim(), path.dirname(extensionPath)].concat(workspaceFolders).filter(Boolean);
  for (const folder of candidates) {
    // Only a folder with the entry script is the hub; anything else would load the wrong pages.
    if (exists(path.join(folder, REPO_MARKER))) {
      return folder;
    }
  }
  return null;
}

/** The daemon's session file (daemon/service.py daemon_folder + SESSION). */
export function sessionFile(data: string): string {
  return path.join(data, "daemon", "session.json");
}

/** The dashboard pages folder in the repository (WS08). */
export function dashboardFolder(repo: string): string {
  return path.join(repo, "dashboard");
}

/** The hub's daemon string catalog for one locale (WS21 layout: locales/<tag>/daemon.json). */
export function hubCatalog(repo: string, locale: string): string {
  return path.join(repo, "scripts", ".shared", "hub", "l10n", "locales", locale, "daemon.json");
}
