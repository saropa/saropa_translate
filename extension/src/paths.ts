/*
 * Where the hub's files are (WS13). Two roots, as the Python core has them:
 *   repo root: the folder with dashboard/ pages, scripts/translate.py and hub catalogs: the copy
 *              inside the installed extension (tool/), or a saropa_translate checkout;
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
/** The folder inside an installed extension that holds the bundled tool (cmd_package.py TOOL). */
export const BUNDLED_TOOL = "tool";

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

/** True for a saropa_translate checkout: it has both files the extension uses from it. */
export function isRepo(folder: string, exists: (file: string) => boolean): boolean {
  // A relative path would resolve against whatever folder VS Code was started in.
  return path.isAbsolute(folder) && exists(path.join(folder, REPO_MARKER))
    && exists(path.join(folder, "dashboard", "index.html"));
}

/**
 * The tool shipped inside the install file, or null (a run from source has no tool/ folder).
 * It matches the extension's own version, so nothing else may take its place.
 */
export function bundledTool(extensionPath: string, exists: (file: string) => boolean): string | null {
  const folder = path.join(extensionPath, BUNDLED_TOOL);
  return isRepo(folder, exists) ? folder : null;
}

/**
 * The checkout this extension runs from, when it runs from source (the F5 development host): the
 * folder above extension/ holds scripts/translate.py and dashboard/. Null for an installed copy,
 * whose parent is the VS Code extensions folder.
 */
export function devCheckout(extensionPath: string, exists: (file: string) => boolean): string | null {
  const folder = path.dirname(extensionPath);
  return isRepo(folder, exists) ? folder : null;
}

/**
 * The hub repository root.
 *
 * The bundled tool comes first: an installed copy needs no checkout and no saved folder.
 *
 * Fix (owner report: several "not set up" warnings under F5): the saved setting used to win over the
 * checkout the extension runs from, so a stale or wrong setting made a development host fail even
 * though it sat inside a valid checkout. Now a run from source always uses its own checkout; only an
 * installed copy without a bundled tool reads the saved setting (set once with the folder picker).
 * Null when none of these is a tool folder.
 *
 * Open workspace folders are never used by themselves: the extension runs Python from this folder,
 * so it must be the extension's own files or a folder the user chose. The one exception is a
 * developer build the user clicks (buildCheckout).
 */
export function repoRoot(explicit: string, extensionPath: string, exists: (file: string) => boolean): string | null {
  const bundled = bundledTool(extensionPath, exists);
  // A saved setting from an older install must not replace the version-matched copy.
  if (bundled) {
    return bundled;
  }
  const own = devCheckout(extensionPath, exists);
  // A development host trusts only the checkout it was started from, never a setting or workspace.
  if (own) {
    return own;
  }
  const folder = explicit.trim();
  // An installed copy with no bundled tool and no saved folder has nothing to run; the caller shows the picker state.
  return folder && isRepo(folder, exists) ? folder : null;
}

/**
 * Where the tool's own data (logs, reports) goes: the data root when the tool is the copy inside the
 * installed extension, which every update deletes; else the checkout itself. The twin of
 * scripts/.shared/data_paths.py writable_root().
 */
export function writableRoot(repo: string, extensionPath: string, data: string,
                             exists: (file: string) => boolean): string {
  return repo === bundledTool(extensionPath, exists) ? data : repo;
}

/**
 * Hand the data folder setting to every child process, so a bundled tool writes where the extension
 * looks. `original` is the variable's value before the first call; a cleared setting restores it.
 */
export function exportDataRoot(explicit: string, env: Record<string, string | undefined>,
                               original: string | undefined): void {
  const value = explicit.trim() || original;
  // Assigning undefined to process.env stores the text "undefined", so the variable is removed instead.
  if (value) {
    env[SETTINGS_ENV] = value;
  } else {
    delete env[SETTINGS_ENV];
  }
}

/**
 * The checkout the developer build commands run in, or null. The bundled tool has no tests or
 * extension sources, so build.py needs a real checkout: the one the extension runs from, else an open
 * folder, else the saved setting. Running an open folder's script is limited to a clicked build, and
 * VS Code keeps this extension off in untrusted workspaces (the manifest claims no support for them).
 */
export function buildCheckout(explicit: string, extensionPath: string, workspaceFolders: readonly string[],
                              exists: (file: string) => boolean): string | null {
  // These two files are what a build needs and a bundled copy lacks.
  const full = (folder: string): boolean => isRepo(folder, exists)
    && exists(path.join(folder, "scripts", "build.py")) && exists(path.join(folder, "extension", "package.json"));
  return [path.dirname(extensionPath), ...workspaceFolders, explicit.trim()].find(full) || null;
}

/** Where the folder picker opens: the first open workspace folder that is a checkout, else none. */
export function suggestedRepo(workspaceFolders: readonly string[], exists: (file: string) => boolean): string | null {
  return workspaceFolders.find((folder) => isRepo(folder, exists)) || null;
}

/**
 * The folder that holds the check result cache (its `ui-cache` folder goes inside it).
 *
 * Why not simply the data root: the data root defaults to %LOCALAPPDATA% on the system drive, which this tool must not
 * write to for a cache that is rewritten after every check. Order: a folder the person chose (the dataPath setting or
 * the override variable) is respected as the data root; else a checkout keeps it beside its code in `.cache/` (git-ignored,
 * the same place data_paths.py gives a checkout's MT cache); else, for the copy bundled in the extension (wiped on every
 * update), the data root. Python twin: data_paths.py writable_root().
 */
export function cacheBase(explicit: string, env: Record<string, string | undefined>, repo: string | null,
                          extensionPath: string, data: string, exists: (file: string) => boolean): string {
  // A chosen data folder means the person decided where files go.
  if (explicit.trim() || (env[SETTINGS_ENV] || "").trim()) {
    return data;
  }
  // The bundled tool (or no tool at all) has no stable folder of its own: use the data root.
  if (!repo || repo === bundledTool(extensionPath, exists)) {
    return data;
  }
  return path.join(repo, ".cache");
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

/**
 * The last part of a path the tool reported, with either separator.
 *
 * Why not path.basename alone: off Windows it reads "C:\x\run-1" as one name, so a Windows path in a tool
 * answer (or a test fixture) printed whole where the screen means only the run or file name. A backslash is
 * never part of a file name the tool writes, so splitting on both is safe on every OS.
 */
export function fileName(file: string): string {
  return path.basename(file.replace(/\\/g, "/"));
}
