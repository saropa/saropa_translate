/*
 * Audit > Reports: the optional pages of a report ("What goes in the report").
 *
 * `translate.py report` takes four optional inputs, each a FILE written by another command:
 *   --levels   a levels.v1 document      (made from `levels list <project> --format json`)
 *   --profile  the stored PC profile     (`pc_profile --show`)
 *   --setup    the list of `setup check --json`
 *   --jobs     a jobs.v1 status document (only the background helper can write it; see JOBS_NOTE)
 * plus `--page-locale TAG`, the language of the report pages.
 *
 * The screen offers each input as a tick. Ticking one means: run the command that makes the data, write
 * it into a private temporary folder, pass the file to `report`, then delete the folder. This module
 * holds the pure parts (which command, which flag, the levels.v1 wrapping) and the file handling behind
 * an injected interface, so the controller tests write no file.
 *
 * No vscode import.
 */
import { t } from "../../errorReport";
import { traced } from "./tabTrap";
import * as fs from "fs";
import { tempDir } from "../../rootProbe";
import * as path from "path";

/** The inputs the screen can make, in tick order. */
export const INCLUDES = ["levels", "profile", "setup"] as const;
export type Include = typeof INCLUDES[number];

/** The `report` flag that takes each input's file. */
export const INCLUDE_FLAGS: Readonly<Record<Include, string>> = {
  levels: "--levels",
  profile: "--profile",
  setup: "--setup",
};

/**
 * `report --jobs` has no tick: the jobs.v1 document is only written by the background helper, which
 * no screen can start yet (owner ruling O3). The flag stays pinned here so the gap is on record.
 */
export const JOBS_NOTE = { flag: "--jobs", blockedOn: "daemon serve (ruling O3)" } as const;

/** The command that makes one input's data. */
export function includeArgs(kind: Include, project: string): string[] {
  switch (kind) {
    case "levels":
      return ["levels", "list", project, "--format", "json"];
    case "profile":
      // Reads the stored file only; no probe runs. Exit 2 when none is stored yet.
      return ["pc_profile", "--show"];
    default:
      return ["setup", "check", "--json"];
  }
}

/** A plain object, or null. */
function object(value: unknown): Record<string, unknown> | null {
  return value && typeof value === "object" && !Array.isArray(value) ? value as Record<string, unknown> : null;
}

/** The ISO time `levels.v1` requires: UTC to the second, "Z" ending (no milliseconds). */
export function stamp(date: Date): string {
  return date.toISOString().replace(/\.\d+Z$/, "Z");
}

/**
 * The document to write for one input, from the command's JSON; null when the data is not the shape
 * the report accepts (the screen then says the part could not be read instead of writing a bad file).
 */
export function includeDocument(kind: Include, json: unknown, project: string, now: Date): unknown | null {
  if (kind === "setup") {
    // `report --setup` takes the bare list of `setup check --json`.
    return Array.isArray(json) ? json : null;
  }
  const doc = object(json);
  if (kind === "profile") {
    return doc;
  }
  const strings = doc?.strings;
  if (!Array.isArray(strings)) {
    return null;
  }
  // `levels list` names no project and carries the texts themselves; the report needs levels.v1 with the
  // project on each row and nothing else (no English or translated text is copied into a file).
  const rows: Record<string, string>[] = [];
  for (const raw of strings) {
    const s = object(raw);
    if (!s || ![s.resource, s.key, s.locale, s.level].every((v) => typeof v === "string" && v)) {
      return null;
    }
    rows.push({ project, resource: s.resource as string, key: s.key as string, locale: s.locale as string,
      level: s.level as string });
  }
  return { schema: "levels.v1", generated_at: stamp(now), strings: rows };
}

/** Where the input files go while one report is written. */
export interface IncludeFiles {
  /** Write one input's document; resolves to the file's absolute path. */
  write(kind: Include, doc: unknown): string;
  /** Remove everything written since the last clean. */
  clean(): void;
}

/** The real files: one private folder under the system temp folder, removed after the report. */
export function realFiles(): IncludeFiles {
  let folder: string | null = null;
  return {
    write: (kind, doc) => {
      // A failure to make the folder or write the page's file names the place in the log; the export card shows the line.
      return traced("reports write include file", t("A page file for the report could not be written."), [path.join(tempDir(), "saropa-report-")], () => {
        folder = folder || fs.mkdtempSync(path.join(tempDir(), "saropa-report-"));
        const file = path.join(folder, `${kind}.json`);
        fs.writeFileSync(file, JSON.stringify(doc), "utf8");
        return file;
      });
    },
    clean: () => {
      if (folder) {
        // A leftover temp folder is harmless; a failed delete must not fail the report.
        try {
          fs.rmSync(folder, { recursive: true, force: true });
        } catch {
          // Left for the system's temp cleanup.
        }
        folder = null;
      }
    },
  };
}

/** The remembered ticks of this project, checked (the screen is untrusted). */
export function includesOf(value: unknown): Record<Include, boolean> {
  const v = object(value) || {};
  return { levels: v.levels === true, profile: v.profile === true, setup: v.setup === true };
}
