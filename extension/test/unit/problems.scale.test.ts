/*
 * Problems at the size of a real project (27,000 texts in 28 languages): the screen is sent a trimmed copy of the rows,
 * the extension keeps all of them, so a group's button still acts on every text of the group.
 */
import * as assert from "node:assert/strict";
import { describe, it } from "node:test";

import { ProjectCheck } from "../../src/checks/types";
import { controller } from "../../src/screens/tabs/problems";
import { ProblemsState, RowView, SCREEN_GROUP_ROWS, SCREEN_MISSING_ROWS, screenRows } from "../../src/screens/tabs/problemsModel";
import { fixture, passed, rig } from "./problemsFixtures";

/** A row of one group; only the fields screenRows reads matter. */
function row(id: string, group: string, severity: string, locale = "de"): RowView {
  return { id, group, severity, locale } as unknown as RowView;
}

/** A state holding these rows. */
function state(rows: RowView[], extra: Partial<ProblemsState> = {}): ProblemsState {
  return { rows, busy: [], errors: {}, path: null, ...extra } as unknown as ProblemsState;
}

describe("Problems at scale", () => {
  it("sends at most SCREEN_GROUP_ROWS per group and SCREEN_MISSING_ROWS missing per language", () => {
    const rows = [
      ...Array.from({ length: 1200 }, (_, i) => row(`b${i}`, "broken:markup_broken", "broken")),
      ...Array.from({ length: 300 }, (_, i) => row(`m${i}`, "missing:missing", "missing", i % 2 ? "de" : "fr")),
      ...Array.from({ length: 700 }, (_, i) => row(`u${i}`, "unused:unused", "unused")),
    ];
    const sent = screenRows(state(rows));
    assert.equal(sent.rowsTrimmed, true);
    assert.equal(sent.rows.filter((r) => r.group === "broken:markup_broken").length, SCREEN_GROUP_ROWS);
    assert.equal(sent.rows.filter((r) => r.severity === "missing" && r.locale === "de").length, SCREEN_MISSING_ROWS);
    assert.equal(sent.rows.filter((r) => r.severity === "missing" && r.locale === "fr").length, SCREEN_MISSING_ROWS);
    // Remove Unused Text acts on the rows the screen lists, so they are never trimmed.
    assert.equal(sent.rows.filter((r) => r.severity === "unused").length, 700);
  });

  it("keeps rows being worked on, and leaves a small state as it is", () => {
    const rows = Array.from({ length: SCREEN_GROUP_ROWS + 10 }, (_, i) => row(`b${i}`, "broken:markup_broken", "broken"));
    const last = `b${SCREEN_GROUP_ROWS + 9}`;
    const sent = screenRows(state(rows, { busy: [last] }));
    assert.ok(sent.rows.some((r) => r.id === last));
    const small = state(rows.slice(0, 3));
    assert.equal(screenRows(small), small);
  });

  it("a group's button acts on every row of the group, also past what the screen is sent", async () => {
    const base = fixture<ProjectCheck>("project-check.ok.json");
    const one = base.problems.find((p) => p.severity === "broken" && p.kind === "placeholder_changed")!;
    const many = Array.from({ length: SCREEN_GROUP_ROWS + 50 }, (_, i) => ({ ...one, id: `p-${i}`, key: `k${i}` }));
    const check = { ...base, problems: [...base.problems, ...many] } as ProjectCheck;
    const r = rig({ checks: { project: passed("project", check) } });
    const group = `broken:${one.kind}`;
    // A button names the cause, not the rows the screen holds, so every text of it goes.
    await controller.handle("remove", { group }, r.ctx);
    const removed = r.runs.filter((x) => x.args[0] === "set" && x.args.includes("--remove"));
    assert.ok(removed.length > SCREEN_GROUP_ROWS, `removed ${removed.length}`);
  });

  it("each group carries its language spread over every row", () => {
    const base = fixture<ProjectCheck>("project-check.ok.json");
    const r = rig({ checks: { project: passed("project", base) } });
    const g = r.state().groups.find((x) => x.severity === "broken")!;
    const locales = new Set(r.state().rows.filter((x) => x.group === g.id).map((x) => x.locale));
    assert.equal(g.languages, locales.size);
  });

  it("Hand Over exports every text of one cause, by its severity and kind", async () => {
    const base = fixture<ProjectCheck>("project-check.ok.json");
    const r = rig({ checks: { project: passed("project", base) } });
    await controller.handle("export", { filters: { severity: "broken", kind: "placeholder_changed" } }, r.ctx);
    const run = r.runs.find((x) => x.args[0] === "problems_export")!;
    assert.ok(run, "the export ran");
    assert.deepEqual(run.args.slice(run.args.indexOf("--severity"), run.args.indexOf("--severity") + 4), ["--severity", "broken", "--kind", "placeholder_changed"]);
    assert.ok(!run.args.includes("--select"));
  });

  it("each group says how many of its texts a rule fixes", () => {
    const base = fixture<ProjectCheck>("project-check.ok.json");
    const r = rig({ checks: { project: passed("project", base) } });
    const g = r.state().groups.find((x) => x.id === "broken:placeholder_changed")!;
    assert.equal(g.ruleFix, 1);
  });
});
