/*
 * The check result cache (plan 4A.3): every result is kept in the tool's data folder, so a screen
 * opens on the last result at once ("Checked 2 hours ago") while the recheck runs.
 *
 *     <data>/ui-cache/<project-hash>/<kind>.json
 *
 * Why a hash and not the folder name: two projects can share a name, and a path is not a safe folder
 * name. The cache lives in the data folder, never in the project (plan 4A.6: checks write nothing
 * into the project).
 *
 * File access is injected, so the tests use a memory store.
 */
import * as crypto from "crypto";
import * as path from "path";

import { CHECK_KINDS, CheckKind, CheckResult } from "./types";

/** The cache folder under the data folder. */
export const CACHE_FOLDER = "ui-cache";
/** The folder used when no project is open (the prerequisite check still caches). */
export const NO_PROJECT = "no-project";

/** The file operations the cache needs. */
export interface CacheFs {
  read(file: string): string | null;
  write(file: string, body: string): void;
}

/**
 * A stable short id for a project folder. Case and trailing separators are ignored on Windows,
 * as project.samePath does, so the same folder opened two ways shares one cache.
 */
export function projectHash(folder: string | null): string {
  if (!folder) {
    return NO_PROJECT;
  }
  const norm = path.resolve(folder).replace(/[\\/]+$/, "");
  const key = process.platform === "win32" ? norm.toLowerCase() : norm;
  return crypto.createHash("sha256").update(key).digest("hex").slice(0, 16);
}

/** The cache file of one kind for one project. */
export function cacheFile(data: string, folder: string | null, kind: CheckKind): string {
  return path.join(data, CACHE_FOLDER, projectHash(folder), `${kind}.json`);
}

/** True when a parsed value has the CheckResult shape (a hand-edited or older file is ignored). */
function isResult(value: unknown, kind: CheckKind): value is CheckResult {
  if (!value || typeof value !== "object") {
    return false;
  }
  const r = value as Record<string, unknown>;
  return r.kind === kind && typeof r.at === "string" && typeof r.ok === "boolean" && "data" in r;
}

/**
 * Reads and writes results for the project that is open now.
 *
 * Fix (owner report, contacts): a result is stamped with the build that made it (`build`, the extension's version and
 * the time its code was built), and a result of another build is not read. The 0.5.0 build counted contacts without
 * --summary, hit the output cap, and kept "The texts to translate could not be counted" in this cache; the 0.6.0 build
 * that fixed the count read that old failure back on every start and showed it until a project file changed. A new
 * build checks afresh instead of showing what an older one could not do.
 */
export class CheckCache {
  constructor(private readonly fsx: CacheFs, private readonly data: () => string, private readonly folder: () => string | null,
              private readonly build: string | null = null) {}

  /** The cached result of one kind, or null when there is none or it is unreadable. */
  read(kind: CheckKind): CheckResult | null {
    // Only known kinds name a file, so nothing outside the cache folder is ever read.
    if (!(CHECK_KINDS as readonly string[]).includes(kind)) {
      return null;
    }
    const body = this.fsx.read(cacheFile(this.data(), this.folder(), kind));
    if (body === null) {
      return null;
    }
    try {
      const parsed = JSON.parse(body);
      // A result of another build (or one from before builds were stamped) is not read when this cache knows its build.
      if (this.build !== null && (parsed as { build?: unknown })?.build !== this.build) {
        return null;
      }
      return isResult(parsed, kind) ? parsed : null;
    } catch {
      // A damaged cache file is treated as no cache; the next check overwrites it.
      return null;
    }
  }

  /** Keep one result. A failure to write is not fatal: the screen still has the result in memory. */
  write(result: CheckResult): boolean {
    try {
      // The build stamp travels in the file only; the result handed back by read() keeps its own fields.
      this.fsx.write(cacheFile(this.data(), this.folder(), result.kind),
        JSON.stringify(this.build !== null ? { ...result, build: this.build } : result));
      return true;
    } catch {
      return false;
    }
  }
}
