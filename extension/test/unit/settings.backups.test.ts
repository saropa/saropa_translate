/*
 * Setup > Settings > Backups: the number of backups to keep (catalog row B63, a plain pick list) and the
 * Clean Up Old Backups button with its result in the row's card. No process runs: the run service is a stub.
 */
import * as assert from "node:assert/strict";
import * as fs from "fs";
import * as path from "path";
import { describe, it } from "node:test";

import { INVENTORY } from "../../src/inventory";
import { offerUndo, standingBackupRuns } from "../../src/screens/undo";
import { TabContext } from "../../src/screens/tab";
import { controller } from "../../src/screens/tabs/settings";
import { sizeWords } from "../../src/screens/tabs/settingsBackups";
import { FIXTURES, t } from "./helpers";

// eslint-disable-next-line @typescript-eslint/no-explicit-any
type Any = any;
const fixture = (name: string): Any => JSON.parse(fs.readFileSync(path.join(FIXTURES, "screens", name), "utf8"));

/** A settings tab context whose run service answers with the given document. */
function rig(answer: Any) {
  const runs: { args: string[]; label: string }[] = [];
  const good = (kind: string, data: unknown) => ({ kind, at: "2026-12-16T10:00:00Z", ok: true, data, lastGood: null });
  const checks: Record<string, unknown> = {
    settings: good("settings", { view: fixture("settings.ok.json"), history: fixture("settings-history.ok.json"),
      projects: fixture("projects-list.ok.json").projects }),
    pc: good("pc", { profile: fixture("pc-profile.ok.json").profile, live: fixture("pc-profile.live.json").live,
      setup: fixture("setup-check.items.json"), helper: fixture("daemon-status.running.json"), signals: { on_ac: true } }),
  };
  const ctx = {
    t, tab: "settings", project: null, dev: false, translation: true, option: () => false,
    check: (kind: string) => checks[kind] || null, requestCheck: () => undefined,
    run: (r: { args: string[]; label: string }) => { runs.push(r); return Promise.resolve(answer); },
    ref: () => "ref1", refresh: () => undefined, memory: {} as Record<string, unknown>,
    askConfirm: () => "c1", confirmData: () => null, clicked: false,
  } as unknown as TabContext;
  const row = () => (controller.state(ctx) as Any).settings.catalog.flatMap((g: Any) => g.rows).find((r: Any) => r.id === "B63");
  return { ctx, runs, row, op: (name: string, args?: unknown) => controller.handle(name, args, ctx) };
}

const OK_DOC = { schema: "backups.v1", kept: 5, removed: 3, freed_bytes: 1_250_000_000, skipped: [{ run: "r", path: "D:\\x\\locked.txt", reason: "in use" }],
  projects: [{ project: "proj", folder: "D:\\data\\backups\\proj", kept: ["a"], removed: ["b", "c", "d"], freed_bytes: 1 }] };

describe("settings: backups to keep", () => {
  it("B63 is a pick list in its own Backups group with the default 5 and the minimum 1", () => {
    const r = rig({ ok: true, json: null, log: null, summary: "" });
    const row = r.row();
    assert.equal(row.kind, "pick");
    assert.equal(row.cleanup.button, "Clean Up Old Backups");
    assert.deepEqual(row.options.slice(0, 3), [1, 3, 5]);
    assert.equal(row.options[row.defaultIndex], 5);
    assert.ok(Math.min(...row.options) >= 1);
  });

  it("Clean Up Old Backups runs the tool's pass and shows kept, removed, freed and the file left in place", async () => {
    const r = rig({ ok: true, code: 0, reason: "exit", json: OK_DOC, log: null, summary: "Finished." });
    await r.op("cleanBackups");
    assert.deepEqual(r.runs[0].args, ["backups", "--apply", "--json"]);
    const c = r.row().cleanup;
    assert.equal(c.outcome.line, "Kept 5 backups of all types, removed 3, freed 1.3 GB.");
    assert.equal(c.outcome.level, "ok");
    // The folder and the locked file are named with their paths (the screen turns them into links) and what to do.
    assert.ok(c.lines.some((l: string) => l.includes("D:\\data\\backups\\proj") && l.includes("removed 3")));
    assert.ok(c.lines.some((l: string) => l.includes("Left in place: D:\\x\\locked.txt") && l.includes("Close it and clean up again")));
  });

  it("a failed pass says what failed and to try again, in the row", async () => {
    const r = rig({ ok: false, code: 2, reason: "exit", json: null, log: "L", summary: "Failed.", message: "The backup folder is unreadable." });
    await r.op("cleanBackups");
    const o = r.row().cleanup.outcome;
    assert.equal(o.level, "problem");
    assert.equal(o.line, "Backups were not cleaned up. The backup folder is unreadable. Try again.");
    assert.equal(o.logRef, "ref1");
  });

  it("a backup an Undo on screen points to is passed as --keep-run, and an unsafe name is left out", async () => {
    const r = rig({ ok: true, code: 0, reason: "exit", json: OK_DOC, log: null, summary: "" });
    offerUndo(r.ctx, "card", { run: "projconf-save-20260101T000000Z-0000abcd", project: "proj", text: "x", done: "y", recheck: [] });
    offerUndo(r.ctx, "card2", { run: "run-1", project: "C:\\a\\b", text: "x", done: "y", recheck: [] });
    assert.deepEqual(standingBackupRuns().filter((n) => n.startsWith("proj/")), ["proj/projconf-save-20260101T000000Z-0000abcd"]);
    await r.op("cleanBackups");
    const args = r.runs[0].args;
    assert.equal(args[args.indexOf("--keep-run") + 1], "proj/projconf-save-20260101T000000Z-0000abcd");
  });

  it("sizes read in plain units and the command is in the function inventory", () => {
    assert.equal(sizeWords(2_500_000), "2.5 MB");
    assert.equal(sizeWords(4000), "4 KB");
    assert.ok(INVENTORY.some((e) => e.id === "backups" && e.tab === "settings" && e.reach === "control"));
  });
});
