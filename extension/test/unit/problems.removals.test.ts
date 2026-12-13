/*
 * Removed translations on Problems (C12 points 1-2): the card's view of project-check.v1 `removals`, and each row's
 * "removed before" count with the repeat flag that brings its help.
 */
import * as assert from "node:assert/strict";
import { describe, it } from "node:test";

import { ProjectCheck, RemovalsBlock } from "../../src/checks/types";
import { REMOVAL_LINES, buildRows, removalsView } from "../../src/screens/tabs/problemsModel";

function block(extra: Partial<RemovalsBlock> = {}): RemovalsBlock {
  return { texts: 0, removals: 0, repeats: 0, by_setting: 0, rows: [], truncated: false, always_remove: false,
    error: null, ...extra };
}

function row(key: string, count: number, extra: Record<string, unknown> = {}) {
  return { resource: "lib/l10n/app_de.arb", key, locale: "de", count, by_setting: 0, by_click: count, rejected: 0,
    last_at: "2026-12-13T10:00:00Z", checks: ["parity.count"], last_value: "x", repeat: count >= 2, help: [], ...extra };
}

describe("removed translations", () => {
  it("has nothing to say with nothing removed and the setting off, or from an older tool", () => {
    assert.equal(removalsView(undefined, []), null);
    assert.equal(removalsView(block(), []), null);
    // The setting on is worth saying even before anything was removed.
    assert.equal(removalsView(block({ always_remove: true }), [])?.alwaysRemove, true);
  });

  it("lists only the texts that keep breaking, with the language name, at most REMOVAL_LINES", () => {
    const rows = [row("a", 3, { rejected: 1 }), row("b", 1), ...Array.from({ length: 20 }, (_, i) => row(`r${i}`, 2))];
    const view = removalsView(block({ texts: 22, removals: 46, repeats: 21, by_setting: 4, rows }), [{ locale: "de", name: "German" }])!;
    assert.equal(view.top.length, REMOVAL_LINES);
    assert.deepEqual(view.top[0], { key: "a", locale: "de", language: "German", count: 3, bySetting: 0, rejected: 1, checks: ["parity.count"] });
    assert.ok(view.top.every((l) => l.key !== "b"));
    assert.equal(view.bySetting, 4);
  });

  it("says an unreadable record instead of nothing removed", () => {
    assert.equal(removalsView(block({ error: "unreadable" }), [])?.unreadable, true);
  });

  it("carries each problem's removed count onto its row", () => {
    const problem = (key: string, removed: unknown) => ({ id: `p-${key}`, kind: "missing", severity: "missing", resource: "lib/l10n/app_de.arb",
      key, locale: "de", english: "Hello", value: null, detail: "", known: false, where: [], checks: [], removed });
    const check = { problems: [problem("a", { count: 2, by_setting: 1, repeat: true }), problem("b", null)], unused: [],
      state: "ok" } as unknown as ProjectCheck;
    const rows = buildRows(check, null, (f) => f, false);
    assert.deepEqual(rows.find((r) => r.key === "a")?.removed, { count: 2, bySetting: 1, repeat: true });
    assert.equal(rows.find((r) => r.key === "b")?.removed, undefined);
  });
});
