/*
 * Translate > Status, the file of every open text (tabs/openTexts.ts): the export's command and path, the path still
 * there after a reload, the import from that same path, its left-out answers and its Undo.
 *
 * Isolation: every run of the tool is faked; the data folder is a temporary one, removed after.
 */
import * as assert from "node:assert/strict";
import * as fs from "fs";
import * as path from "path";
import { after, describe, it } from "node:test";

import { coverageDetail } from "../../src/screens/coverage";
import { RunOutcome, RunRequest } from "../../src/screens/runService";
import { TabContext } from "../../src/screens/tab";
import { exportOpenTexts, importOpenTexts, openTextsView } from "../../src/screens/tabs/openTexts";
import { cleanRepos, tempDir } from "./finishRepo";
import { rig } from "./problemsFixtures";

after(cleanRepos);

/** A Status context whose tool runs answer with `json`; `memory` is new each time, as after a reload. */
function context(data: string, json: unknown, extra: Record<string, unknown> = {}) {
  const r = rig({ outcome: () => ({ json }) as Partial<RunOutcome> });
  const ctx = Object.create(r.ctx) as TabContext;
  for (const [key, value] of Object.entries({ tab: "status", project: { name: "my_app", folder: data }, memory: {},
    logPlaces: () => ({ data, legacy: [] }), ...extra })) {
    Object.defineProperty(ctx, key, { value, enumerable: true });
  }
  return { ctx, runs: r.runs as RunRequest[] };
}

describe("every open text in one file", () => {
  it("exports one language or all and names the full path, also after a reload", async () => {
    const data = tempDir("open-texts-");
    const folder = path.join(data, "open_texts", "my_app");
    fs.mkdirSync(folder, { recursive: true });
    const file = path.join(folder, "open-texts-pt-20270102T100000Z.json");
    const { ctx, runs } = context(data, { schema: "open-texts-export.v1", file, left: 1801, listed: 1800, by_rules: 1 });
    await exportOpenTexts(ctx, "my_app", "pt");
    assert.deepEqual(runs[0].args, ["failed_report", "my_app", "--export", "--locale", "pt", "--json"]);
    const view = openTextsView(ctx, "my_app", "pt", 1800);
    assert.equal(view.file?.path, file);
    assert.equal(view.note?.text, "The file lists 1,800 texts.");
    // A new window finds the newest file of the same scope; "pt-BR" is another language's file.
    fs.writeFileSync(file, "{}");
    fs.writeFileSync(path.join(folder, "open-texts-pt-BR-20270103T100000Z.json"), "{}");
    assert.equal(openTextsView(context(data, null).ctx, "my_app", "pt", 1).file?.path, file);
    assert.equal(openTextsView(context(data, null).ctx, "my_app", null, 1).file, null);
  });

  it("makes no file, and says why, when only regional English is left", async () => {
    const { ctx } = context(tempDir("open-texts-"), { schema: "open-texts-export.v1", file: null, left: 3, listed: 0, by_rules: 3 });
    await exportOpenTexts(ctx, "my_app", null);
    const view = openTextsView(ctx, "my_app", null, 0);
    assert.deepEqual([view.file, view.note?.tone], [null, "neutral"]);
    assert.match(view.note!.text, /Translate writes it/);
  });

  it("imports the filled file from the same path, lists what was left out and checks again", async () => {
    const data = tempDir("open-texts-");
    const folder = path.join(data, "open_texts", "my_app");
    fs.mkdirSync(folder, { recursive: true });
    const file = path.join(folder, "open-texts-all-20270102T100000Z.json");
    fs.writeFileSync(file, "{}");
    const checks: string[] = [];
    const { ctx, runs } = context(data, { schema: "import.v1", counts: { apply: 2, refused: 1 }, unanswered: 4,
      problems: [{ locale: "de", key: "hello", reason: "A placeholder is missing." }] },
    { requestCheck: (kind: string) => { checks.push(kind); } });
    await importOpenTexts(ctx, "my_app", null, false);
    assert.deepEqual(runs[0].args.slice(0, 5), ["import_overrides", "my_app", file, "--origin", "ai"]);
    assert.ok(runs[0].writesProject);
    const note = openTextsView(ctx, "my_app", null, 5).note!;
    assert.equal(note.text, "Imported: 2. Left out by the checks: 1. Not answered in the file: 4.");
    assert.deepEqual(note.refused, [{ label: "de · hello", reason: "A placeholder is missing." }]);
    assert.deepEqual(checks, ["project", "status"]);
  });

  it("asks for the file when none was exported, and closing the picker starts nothing", async () => {
    const { ctx, runs } = context(tempDir("open-texts-"), null, { pickFile: async () => null });
    await importOpenTexts(ctx, "my_app", null, false);
    assert.equal(runs.length, 0);
  });
});

describe("the line every screen shows", () => {
  const t = (text: string, values: Record<string, unknown> = {}) => text.replace(/\{(\w+)\}/g, (_m, k: string) => String(values[k]));
  it("names the parts of what is left, and they add up to it", () => {
    const count = { all: 10000, done: 8200, broken: 45, missing: 1755, left: 1800, warnings: 3, pct: 82, unreadable: 0,
      next: { translate: 1350, rules: 200, by_hand: 250 } };
    assert.equal(coverageDetail(t as never, (n) => n.toLocaleString("en-US"), count),
      "82% done, 1,800 left: 45 translated wrongly, 1,555 not translated, 200 regional English");
    assert.equal(45 + 1555 + 200, count.left);
  });
});
