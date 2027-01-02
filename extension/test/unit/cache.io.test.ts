/*
 * The check cache's file helpers (checks/cacheIo.ts) and its folder choice (paths.cacheBase): a write that waits out a
 * shortage of file handles, an error text that names the real cause, and the one-time move off the old folder.
 * No disk fault is real: the file operations are fakes. No translation, no model.
 */
import * as assert from "node:assert/strict";
import * as path from "node:path";
import { describe, it } from "node:test";

import { describeWriteFailure, isHandleShortage, migrateCacheFolder, writeWithRetry, MoveOps } from "../../src/checks/cacheIo";
import { cacheBase } from "../../src/paths";

/** An error with a system code, as fs throws it. */
function sysErr(code: string): NodeJS.ErrnoException {
  return Object.assign(new Error(`${code}: test`), { code });
}

/** The identity translation, as the tests need no catalog. */
const t = (text: string): string => text;

describe("writeWithRetry", () => {
  it("retries a handle shortage with growing waits, then succeeds", () => {
    let calls = 0;
    const waits: number[] = [];
    writeWithRetry("f.json", "{}", {
      write: () => { calls++; if (calls < 3) { throw sysErr("EMFILE"); } },
      sleep: (ms) => waits.push(ms),
    }, [10, 20, 40]);
    assert.equal(calls, 3);
    assert.deepEqual(waits, [10, 20]);
  });

  it("throws the shortage once the waits are used up", () => {
    let calls = 0;
    assert.throws(() => writeWithRetry("f.json", "{}", {
      write: () => { calls++; throw sysErr("ENFILE"); },
      sleep: () => undefined,
    }, [1, 1]), /ENFILE/);
    // One first try and one per wait.
    assert.equal(calls, 3);
  });

  it("does not retry a rights error", () => {
    let calls = 0;
    assert.throws(() => writeWithRetry("f.json", "{}", {
      write: () => { calls++; throw sysErr("EACCES"); },
      sleep: () => assert.fail("must not wait"),
    }), /EACCES/);
    assert.equal(calls, 1);
  });
});

describe("describeWriteFailure", () => {
  it("names too many open files, not disk space or rights", () => {
    const text = describeWriteFailure(sysErr("EMFILE"), t);
    assert.ok(isHandleShortage(sysErr("EMFILE")));
    assert.match(text.what, /too many files were open/);
    assert.doesNotMatch(text.todo, /disk space|folder rights/);
  });

  it("keeps the disk and rights text for those causes only", () => {
    assert.match(describeWriteFailure(sysErr("ENOSPC"), t).todo, /Free disk space/);
    assert.match(describeWriteFailure(sysErr("EACCES"), t).todo, /folder rights/);
    assert.doesNotMatch(describeWriteFailure(sysErr("EIO"), t).todo, /disk space|folder rights/);
  });
});

describe("migrateCacheFolder", () => {
  /** A fake folder set; `crossDrive` makes rename fail as it does between drives. */
  function fake(existing: string[], crossDrive: boolean) {
    const folders = new Set(existing);
    const log: string[] = [];
    const ops: MoveOps = {
      exists: (f) => folders.has(f),
      rename: (a, b) => { if (crossDrive) { throw sysErr("EXDEV"); } folders.delete(a); folders.add(b); log.push("rename"); },
      copy: (a, b) => { folders.add(b); log.push("copy"); },
      remove: (a) => { folders.delete(a); log.push("remove"); },
      mkdir: () => undefined,
    };
    return { folders, log, ops };
  }
  const from = path.join("C:", "data", "ui-cache");
  const to = path.join("D:", "repo", ".cache", "ui-cache");

  it("moves the old folder and leaves nothing behind", () => {
    const f = fake([from], false);
    assert.equal(migrateCacheFolder(from, to, f.ops), true);
    assert.ok(f.folders.has(to) && !f.folders.has(from));
  });

  it("copies then removes when a rename cannot cross drives", () => {
    const f = fake([from], true);
    assert.equal(migrateCacheFolder(from, to, f.ops), true);
    assert.deepEqual(f.log, ["copy", "remove"]);
    assert.ok(!f.folders.has(from));
  });

  it("removes only the half-built new folder when the copy fails, keeps the source, and a retry can proceed", () => {
    const folders = new Set<string>([from]);
    const removed: string[] = [];
    let failCopy = true;
    const ops: MoveOps = {
      exists: (f) => folders.has(f),
      rename: () => { throw sysErr("EXDEV"); },
      // A failing copy leaves the destination behind, as cpSync does when it stops half way.
      copy: (_a, b) => { folders.add(b); if (failCopy) { throw sysErr("ENOSPC"); } },
      remove: (a) => { removed.push(a); folders.delete(a); },
      mkdir: () => undefined,
    };
    assert.throws(() => migrateCacheFolder(from, to, ops), /ENOSPC/);
    assert.deepEqual(removed, [to], "only the destination is removed");
    assert.ok(folders.has(from), "the source is never deleted");
    assert.ok(!folders.has(to), "the half-built folder is gone");
    // The next start is not blocked by a leftover destination.
    failCopy = false;
    assert.equal(migrateCacheFolder(from, to, ops), true);
    assert.ok(folders.has(to) && !folders.has(from));
  });

  it("reports the copy error even when cleaning the half-built folder also fails", () => {
    const ops: MoveOps = {
      exists: (f) => f === from,
      rename: () => { throw sysErr("EXDEV"); },
      copy: () => { throw sysErr("EIO"); },
      remove: () => { throw sysErr("EBUSY"); },
      mkdir: () => undefined,
    };
    assert.throws(() => migrateCacheFolder(from, to, ops), /EIO/);
  });

  it("does nothing when there is no old folder, or the new one is already in use", () => {
    assert.equal(migrateCacheFolder(from, to, fake([], false).ops), false);
    const used = fake([from, to], false);
    assert.equal(migrateCacheFolder(from, to, used.ops), false);
    assert.ok(used.folders.has(from));
    assert.equal(migrateCacheFolder(from, from, fake([from], false).ops), false);
  });
});

describe("cacheBase", () => {
  const repo = path.join("D:", "src", "saropa_translate");
  const data = path.join("C:", "Users", "u", "AppData", "Local", "saropa-translate");
  const none = (): boolean => false;

  it("keeps a checkout's cache beside its code, off the data folder", () => {
    assert.equal(cacheBase("", {}, repo, path.join("D:", "ext"), data, none), path.join(repo, ".cache"));
  });

  it("respects a data folder the person chose", () => {
    assert.equal(cacheBase("E:\\mine", {}, repo, "x", "E:\\mine", none), "E:\\mine");
    assert.equal(cacheBase("", { SAROPA_TRANSLATE_SETTINGS_DIR: "E:\\env" }, repo, "x", "E:\\env", none), "E:\\env");
  });

  it("uses the data folder for the bundled tool and when there is no tool", () => {
    // Absolute on every system: a relative folder is never taken for the tool ("C:" is relative off Windows).
    const ext = path.resolve("/ext");
    const bundled = path.join(ext, "tool");
    // The bundled copy is recognised by its two marker files.
    const exists = (f: string): boolean => f.startsWith(bundled);
    assert.equal(cacheBase("", {}, bundled, ext, data, exists), data);
    assert.equal(cacheBase("", {}, null, ext, data, none), data);
  });
});
