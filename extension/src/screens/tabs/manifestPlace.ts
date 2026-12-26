/*
 * The Flutter text list's place: the folder with the translation files (manifest --arb-dir) and the English
 * file (--template), as the user chose them by hand, shared by Setup > Languages (where they are chosen,
 * UI plan 4.4c and item 21) and Translate (whose Update Flutter Text List passes them). It used to live in
 * Translate's own tab memory, so a choice made on another tab never reached the run; one store fixes that.
 */
import * as path from "path";
import { ProjectConfig } from "../../checks/types";
import { TabContext } from "../tab";

/** The kept-store key: one record per project folder, so another project never inherits a choice. */
export const KEPT_KEY = "manifestPlace";

/** The folder and the English file chosen by hand; null for each one the tool finds itself. */
export interface ManifestPlace {
  folder: string | null;
  template: string | null;
}

/** The key of the open project; "" when no folder is open (the choice then lives for the session only). */
function projectKey(ctx: TabContext): string {
  return ctx.project?.folder || "";
}

/**
 * The place chosen for *folder*, read straight from the kept store: the Translate check runs outside any tab
 * and must check the same folder and file the update writes with.
 */
export function keptPlace(raw: unknown, folder: string): ManifestPlace {
  const all = raw && typeof raw === "object" && !Array.isArray(raw) ? raw as Record<string, ManifestPlace> : {};
  const held = all[folder];
  return { folder: text(held?.folder), template: text(held?.template) };
}

/** Every kept record, or an empty one when the store holds nothing usable (a value from an older build). */
function keptAll(ctx: TabContext): Record<string, ManifestPlace> {
  const raw = ctx.kept?.get(KEPT_KEY);
  return raw && typeof raw === "object" && !Array.isArray(raw) ? raw as Record<string, ManifestPlace> : {};
}

/** A string value or null, so a damaged kept record never reaches the command line. */
function text(value: unknown): string | null {
  return typeof value === "string" && value.length > 0 ? value : null;
}

/** The place chosen for the open project; both null when the tool finds them itself. */
export function manifestPlace(ctx: TabContext): ManifestPlace {
  // Without a kept store (test contexts, older hosts) the tab's own memory holds it, as before the move:
  // each tab then keeps its own, which only a host without the store can see.
  const held = ctx.kept ? keptAll(ctx)[projectKey(ctx)] : ctx.memory.manifestPlace as ManifestPlace | undefined;
  return { folder: text(held?.folder), template: text(held?.template) };
}

/** Save the place for the open project; both null removes the record (back to found automatically). */
function save(ctx: TabContext, place: ManifestPlace): void {
  const key = projectKey(ctx);
  const empty = !place.folder && !place.template;
  if (!ctx.kept) {
    // Tab memory is cleared when another folder becomes the project, so no key is needed there.
    ctx.memory.manifestPlace = empty ? undefined : place;
    return;
  }
  const all = { ...keptAll(ctx) };
  if (empty) {
    delete all[key];
  } else {
    all[key] = place;
  }
  // An empty record set is removed from the store instead of kept as {}.
  ctx.kept.set(KEPT_KEY, Object.keys(all).length ? all : undefined);
}

/** Back to letting the tool find the folder and the file. */
export function resetManifestPlace(ctx: TabContext): void {
  save(ctx, { folder: null, template: null });
}

/**
 * Pick the folder with the translation files or the English file by hand, for a project whose layout the
 * tool does not find. VS Code's own picker, opened only from this click; a cancelled picker changes nothing.
 * Returns true when a value was chosen, so the caller can say so.
 */
export async function pickManifestPlace(ctx: TabContext, folder: boolean): Promise<boolean> {
  const picked = ctx.pickFile ? await ctx.pickFile(folder
    ? { title: ctx.t("Choose the folder with the translation files"), action: ctx.t("Use This Folder"), folders: true,
      folder: ctx.project?.folder }
    : { title: ctx.t("Choose the English translation file"), action: ctx.t("Use This File"),
      filters: { [ctx.t("Translation files")]: ["arb", "json"] }, folder: ctx.project?.folder }) : null;
  if (!picked) {
    return false;
  }
  const now = manifestPlace(ctx);
  save(ctx, folder ? { ...now, folder: picked } : { ...now, template: picked });
  return true;
}

/**
 * The folder and English file the tool found by itself, from the project settings check: the first
 * resource read as ARB (Flutter). The folder is the one of the per-language file pattern. Null for each
 * one the check did not find (not a Flutter project, or no check yet), so the screen never shows a guess.
 */
export function foundManifestPlace(config: ProjectConfig | null): ManifestPlace {
  const arb = config?.detected.resources.find((r) => r.adapter === "arb");
  if (!arb) {
    return { folder: null, template: null };
  }
  // Project-relative paths with forward slashes, as the tool writes them; "." means the project folder itself.
  const dir = path.posix.dirname((arb.pattern || arb.source).replace(/\\/g, "/"));
  // A folder of one name ("l10n") is written "./l10n": without a separator it reads as a plain word, so the
  // screen could not make it a link (pathLinks.ts, style guide 7.15). It is only shown, never passed to the tool.
  const folder = dir === "." ? null : dir.includes("/") ? dir : `./${dir}`;
  return { folder, template: arb.source || null };
}
