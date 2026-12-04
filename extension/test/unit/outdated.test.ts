/*
 * The out-of-date window check (src/outdated.ts, UI plan R-P16): when a newer installed version warns,
 * and every case where a reload would not clear the warning, so none is raised.
 *
 * Isolation (repo rule 2): the file system is a table in memory; no extensions folder is read.
 */
import * as assert from "node:assert/strict";
import * as path from "path";
import { describe, it } from "node:test";

import { InstallFiles, compareVersions, isRepairWrite, outdatedWindow } from "../../src/outdated";

const ROOT = path.join("X", "extensions");
const OWN = path.join(ROOT, "saropa.saropa-translate-0.4.2");
/** The window started here; folders created later were installed under it. */
const STARTED = 1000;

/** A fake extensions folder: folder name to creation time, plus the .obsolete text. */
function files(folders: Record<string, number>, obsolete: string | null = null, noManifest: string[] = []): InstallFiles {
  return {
    list: () => Object.keys(folders),
    read: (file) => (path.basename(file) === ".obsolete" ? obsolete : null),
    createdAt: (file) => {
      const manifest = path.basename(file) === "package.json";
      const name = path.basename(manifest ? path.dirname(file) : file);
      return name in folders && !(manifest && noManifest.includes(name)) ? folders[name] : null;
    },
  };
}

const check = (fake: InstallFiles, own = OWN, running = "0.4.2") => outdatedWindow(own, running, STARTED, fake);

describe("outdated window (R-P16)", () => {
  it("compares versions by number", () => {
    assert.ok(compareVersions("0.4.10", "0.4.9") > 0);
    assert.ok(compareVersions("0.4.9", "1.0.0") < 0);
    assert.equal(compareVersions("0.4.3", "0.4.3"), 0);
  });

  it("names the newest version installed after the window started", () => {
    const found = check(files({ "saropa.saropa-translate-0.4.2": 1, "saropa.saropa-translate-0.4.3": 2000,
      "saropa.saropa-translate-0.4.10-win32-x64": 3000, "saropa.saropa-lints-9.9.9": 3000 }));
    assert.deepEqual(found, { running: "0.4.2", installed: "0.4.10" });
  });

  it("is quiet when a reload would not load the newer folder", () => {
    const newer = "saropa.saropa-translate-0.4.3";
    // Already there when the window started (another profile, a pinned version, a leftover folder).
    assert.equal(check(files({ [newer]: 500 })), null);
    // Removed since (a downgrade or an uninstall).
    assert.equal(check(files({ [newer]: 2000 }, JSON.stringify({ [newer]: true }))), null);
    // Half installed.
    assert.equal(check(files({ [newer]: 2000 }, null, [newer])), null);
    // Only older versions beside it.
    assert.equal(check(files({ "saropa.saropa-translate-0.4.1": 2000 })), null);
  });

  it("ignores a half-written removed list", () => {
    assert.ok(check(files({ "saropa.saropa-translate-0.4.3": 2000 }, "{\"saropa.")));
  });

  it("is quiet for a run from source and for an unreadable folder", () => {
    const fake = files({ "saropa.saropa-translate-0.4.3": 2000 });
    assert.equal(check(fake, path.join("D", "src", "saropa_translate", "extension")), null);
    assert.equal(check({ ...fake, list: () => { throw new Error("denied"); } }), null);
  });

  it("knows a repair write from a preview", () => {
    assert.equal(isRepairWrite("translate", ["repair", "p", "--apply", "--select", "f"]), true);
    assert.equal(isRepairWrite("translate", ["repair", "p", "--preview", "--json"]), false);
    assert.equal(isRepairWrite("translate", ["restore", "p", "--apply"]), false);
    assert.equal(isRepairWrite("build", ["repair", "--apply"]), false);
  });
});
