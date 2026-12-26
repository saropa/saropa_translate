/*
 * Run > Review, the pure model (screens/tabs/reviewModel.ts): the readers against the contract
 * fixtures, the chips, the model names, the command lines and the translator round trip.
 *
 * Isolation (repo rule 2): only the repository's own fixtures are read; nothing runs.
 */
import * as assert from "node:assert/strict";
import * as fs from "fs";
import * as path from "path";
import { describe, it } from "node:test";

import * as m from "../../src/screens/tabs/reviewModel";
import { FIXTURES } from "./helpers";

/** One contract fixture (extension/test/fixtures/screens). */
const fixture = (name: string): unknown => JSON.parse(fs.readFileSync(path.join(FIXTURES, "screens", name), "utf8"));

/** The check data the fixtures give. */
function check(approved: boolean | null = true): m.ReviewCheck {
  return { attention: m.parseAttention(fixture("redo-attention.ok.json"))!, levels: m.parseLevels(fixture("levels-list.ok.json")),
    approval: { approved, name: "my_app" }, exportFolder: "D:\\src\\my_app" };
}

describe("review model: readers", () => {
  it("reads the attention list and refuses another schema", () => {
    const a = m.parseAttention(fixture("redo-attention.ok.json"))!;
    assert.equal(a.project, "my_app");
    assert.equal(a.items.length, 5);
    const redone = a.items.find((i) => i.key === "labelHome")!;
    assert.equal(redone.entry, 4);
    assert.equal(redone.oldValue, "家");
    assert.equal(m.parseAttention({ schema: "redo-attention.v2", items: [] }), null);
    assert.equal(m.parseAttention("not json"), null);
    // A note printed before the document does not stop the reader.
    assert.ok(m.parseAttention("warning: x\n" + JSON.stringify(fixture("redo-attention.empty.json"))));
  });

  it("reads the levels list", () => {
    const l = m.parseLevels(fixture("levels-list.ok.json"))!;
    assert.equal(l.strings.length, 6);
    assert.equal(l.strings.find((s) => s.key === "labelNew")!.value, null);
    assert.equal(m.unmarkedEnglishChanged(l), 0);
    l.strings[0].sourceChanged = true;
    assert.equal(m.unmarkedEnglishChanged(l), 1);
    assert.equal(m.parseLevels({ strings: [] }), null);
  });

  it("fills an approved row's maker from the levels list (UI plan 9.9)", () => {
    // Why: approved and locked rows came only from the levels list, which carried no maker, so each said
    // "Maker not recorded" although the language's history file named the model.
    const raw = { counts: {}, strings: [
      { resource: "a.arb", key: "k1", locale: "de", level: "native_approved", english: "Hi", value: "Hallo", engine: "hub", model: "qwen3:8b" },
      { resource: "a.arb", key: "k2", locale: "de", level: "native_approved", english: "Bye", value: "Tschuss" }] };
    const levels = m.parseLevels(raw)!;
    assert.deepEqual([levels.strings[0].engine, levels.strings[0].model], ["hub", "qwen3:8b"]);
    const rows = m.allRows({ attention: { project: "p", total: 0, items: [] }, levels, approval: { approved: true, name: "p" }, exportFolder: null });
    const made = (key: string) => m.madeBy(rows.find((r) => r.key === key)!);
    assert.equal(made("k1").kind, "model");
    // No maker anywhere: the row stays "unknown", which the screen draws as nothing.
    assert.deepEqual(made("k2"), { kind: "engine", engine: "unknown", model: null });
  });

  it("matches the project's approval by folder, any case and slash", () => {
    const list = fixture("projects-list.ok.json");
    assert.deepEqual(m.parseApproval(list, "d:/src/my_app/"),
      { approved: true, name: "my_app", folders: { my_app: "D:\\src\\my_app", old_site: "D:\\src\\old_site" } });
    // Every listed project's folder by name comes along, for the every-project write declaration.
    const folders = { my_app: "D:\\src\\my_app", old_site: "D:\\src\\old_site" };
    assert.deepEqual(m.parseApproval(list, "D:\\src\\old_site"), { approved: false, name: "old_site", folders });
    assert.deepEqual(m.parseApproval(list, "D:\\elsewhere"), { approved: null, name: null, folders });
    assert.deepEqual(m.parseApproval({ schema: "other" }, "D:\\src\\my_app"), { approved: null, name: null });
    // Read-only is stated by the tool's own `protected` flag, whatever approval is on record.
    const lints = { schema: "projects-list.v1", projects: [{ name: "lints", path: "D:\\src\\lints", migration_approved: true, protected: true }] };
    assert.equal(m.parseApproval(lints, "D:\\src\\lints").protected, true);
  });
});

describe("review model: chips and rows", () => {
  it("puts each row in its chips; approved and locked come from the levels list", () => {
    const rows = m.allRows(check());
    const counts = m.chipCounts(rows);
    assert.deepEqual(counts, { held_back: 1, english_changed: 1, old_engine: 2, redone: 1, stricter: 0, approved: 2, locked: 1 });
    // A text listed as made by an old engine but approved by a person is one row, and no longer waits.
    const save = rows.filter((r) => r.key === "buttonSave");
    assert.equal(save.length, 1);
    assert.deepEqual(save[0].chips, ["approved"]);
    assert.equal(m.waiting(rows), 4);
  });

  it("opens on the largest group that needs action, or none", () => {
    assert.equal(m.defaultChip({ held_back: 1, english_changed: 1, old_engine: 3, redone: 1, stricter: 0, approved: 9, locked: 9 }), "old_engine");
    // Ties keep the earlier chip: held back first.
    assert.equal(m.defaultChip({ held_back: 2, english_changed: 2, old_engine: 0, redone: 0, stricter: 0, approved: 0, locked: 0 }), "held_back");
    assert.equal(m.defaultChip({ held_back: 0, english_changed: 0, old_engine: 0, redone: 0, stricter: 0, approved: 4, locked: 1 }), null);
  });

  it("an action covers the ticked rows, or the whole chip when nothing is ticked", () => {
    const rows = m.allRows(check());
    assert.equal(m.pick(rows, "old_engine", []).length, 2);
    const one = rows[0].id;
    assert.deepEqual(m.pick(rows, "old_engine", [one, "gone"]).map((r) => r.id), [one]);
    assert.deepEqual(m.pick(rows, null, []), []);
  });

  it("sends one page of each group, more on request; the group counts stay whole", () => {
    const big: m.ReviewCheck = { ...check(), attention: m.parseAttention(fixture("redo-attention.large.json"))! };
    const rows = m.allRows(big);
    const shown = m.shownRows(rows);
    const groups = m.groupCounts(rows);
    const counts = m.chipCounts(rows);
    for (const chip of m.CHIPS) {
      const list = groups[chip] ?? [];
      // Every text is counted in exactly one language.
      assert.equal(list.reduce((n, g) => n + g.count, 0), counts[chip]);
      for (const g of list) {
        const sent = m.rowsOfGroup(shown, chip, g.locale, g.project, "").length;
        const reasons = g.reasons.length ? g.reasons.map((r) => r.code) : [""];
        for (const code of reasons) {
          const all = m.rowsOfGroup(rows, chip, g.locale, g.project, code).length;
          assert.ok(m.rowsOfGroup(shown, chip, g.locale, g.project, code).length >= Math.min(m.GROUP_PAGE, all));
          if (all > m.GROUP_PAGE) {
            // Show More for this group reaches the next page, so no text stays out of reach.
            const more = m.shownRows(rows, { [m.pageKey(chip, g.locale, g.project, code)]: all });
            assert.equal(m.rowsOfGroup(more, chip, g.locale, g.project, code).length, all);
          }
        }
        assert.ok(sent > 0);
      }
    }
  });

  it("names why a check stopped a text, one reason per text, only for the stopped groups", () => {
    assert.equal(m.stopReason("held_back", { findings: ["length.ratio", "parity.placeholders"] }), "placeholders");
    assert.equal(m.stopReason("held_back", { findings: ["loop.echo"] }), "repeats");
    assert.equal(m.stopReason("held_back", { findings: ["new.check"] }), "other");
    // A level recorded as failed with no finding left, or an older tool's list.
    assert.equal(m.stopReason("held_back", {}), "unnamed");
    assert.equal(m.stopReason("stricter", { newerChecks: ["script.wrong"], findings: ["empty"] }), "alphabet");
    assert.equal(m.stopReason("old_engine", { findings: ["empty"] }), "");
  });
});

describe("review model: engines and models", () => {
  it("names models with their version and size", () => {
    assert.equal(m.modelLabel("qwen3.5:9b"), "Qwen 3.5 9B");
    assert.equal(m.modelLabel("qwen3:8b"), "Qwen 3 8B");
    assert.equal(m.modelLabel("gemma2:27b"), "Gemma 2 27B");
    assert.equal(m.modelLabel("llama3.1:8b-instruct-q4_K_M"), "Llama 3.1 8B");
    assert.equal(m.modelLabel("qwen"), "Qwen");
    assert.equal(m.modelLabel("123"), "123");
  });

  it("the picker lists installed models, the current default first (ENGINES_CLI shape)", () => {
    const picker = m.modelPicker({ default: { tag: "qwen3.5:9b" }, models: [
      { tag: "qwen3:8b", installed: true, installed_size_bytes: 5_200_000_000 },
      { tag: "qwen3.5:27b", installed: false, download_text: "17 GB" },
      { tag: "qwen3.5:9b", installed: true, installed_size_bytes: 6_600_000_000 },
    ] });
    assert.equal(picker.defaultTag, "qwen3.5:9b");
    assert.deepEqual(picker.choices.map((c) => [c.tag, c.isDefault, c.sizeText]),
      [["qwen3.5:9b", true, "6.6 GB"], ["qwen3:8b", false, "5.2 GB"]]);
  });

  it("the picker reads the shape guessed in the build plan too, and nothing at all", () => {
    const picker = m.modelPicker(fixture("engines-status.current.json"));
    assert.equal(picker.defaultTag, "qwen3.5:9b");
    assert.equal(picker.choices[0].tag, "qwen3.5:9b");
    assert.equal(picker.choices[0].sizeText, "6.6 GB");
    assert.deepEqual(m.modelPicker(null), { choices: [], defaultTag: null });
  });

  it("old records that only say qwen are Qwen, version unknown", () => {
    assert.equal(m.madeBy({ engine: "qwen", model: "", notes: ["qwen_version_unknown"] }).kind, "qwen_unknown");
    assert.equal(m.madeBy({ engine: "qwen", model: "", notes: [] }).kind, "qwen_unknown");
    const made = m.madeBy({ engine: "hub", model: "qwen3:8b", notes: [] });
    assert.equal(made.kind, "model");
    assert.equal(made.model!.version, "3");
    assert.deepEqual(m.madeBy({ engine: "google", model: "", notes: [] }), { kind: "engine", engine: "google", model: null });
  });
});

describe("review model: command lines", () => {
  it("redo preview and run name every redo engine, the selection and the chosen model", () => {
    const run = m.redoRunArgs("D:\\p", "sel.json", "qwen3:8b");
    assert.deepEqual(run.slice(0, 3), ["redo", "run", "D:\\p"]);
    assert.deepEqual(run.slice(-4), ["--select", "sel.json", "--model", "qwen3:8b"]);
    assert.equal(run.filter((x) => x === "--engine").length, m.REDO_ENGINES.length);
    // No model chosen: the CLI uses the current default, with per-language choices.
    assert.ok(!m.redoRunArgs("D:\\p", "sel.json", null).includes("--model"));
    const preview = m.redoPreviewArgs("D:\\p", "sel.json", "qwen3:8b");
    assert.equal(preview[1], "preview");
    assert.ok(preview.includes("--page-facts"));
    assert.ok(preview.includes("--model"));
  });

  it("redo can be narrowed to one old model and one place its old text was found", () => {
    const narrow: m.RedoNarrow = { oldModel: "qwen3:8b", source: "old_cache" };
    for (const args of [m.redoPreviewArgs("D:\p", "sel.json", null, narrow), m.redoRunArgs("D:\p", "sel.json", null, narrow)]) {
      assert.ok(args.includes("--old-model=qwen3:8b"));
      assert.deepEqual(args.slice(args.indexOf("--source"), args.indexOf("--source") + 2), ["--source", "old_cache"]);
    }
    // No narrowing: neither flag is sent.
    const plain = m.redoRunArgs("D:\p", "sel.json", null);
    assert.ok(!plain.some((x) => x.startsWith("--old-model")) && !plain.includes("--source"));
  });

  it("earlier redos are read for one run or all of them, and for one decision", () => {
    assert.deepEqual(m.redoReviewArgs("D:\p", "", null), ["redo", "review", "D:\p", "--all", "--format", "json"]);
    assert.deepEqual(m.redoReviewArgs("D:\p", "run-1", "kept"),
      ["redo", "review", "D:\p", "--run=run-1", "--decision", "kept", "--format", "json"]);
    const parsed = m.parsePastRedos({ schema: "redo-review.v1", entries: [{ number: 3, decision: "restored", run_id: "run-1",
      key: "k", locale: "de", english: "E", old_value: "a", new_value: "b" }, { decision: "odd" }] });
    assert.deepEqual(parsed![0], { number: 3, decision: "restored", runId: "run-1", key: "k", locale: "de", english: "E",
      oldValue: "a", newValue: "b" });
    // An unknown decision reads as not decided; another document is not an answer.
    assert.equal(parsed![1].decision, "pending");
    assert.equal(m.parsePastRedos({ schema: "restore.v1" }), null);
  });

  it("an edited text goes after --, so a leading dash is never an option", () => {
    const args = m.editArgs("D:\\p", { resource: "lib/app_de.arb", key: "k", locale: "de" }, "-5 Grad");
    assert.deepEqual(args.slice(-5), ["--", "D:\\p", "k", "de", "-5 Grad"]);
    assert.ok(args.indexOf("--resource") < args.indexOf("--"));
  });

  it("keep, restore, levels, import, detect and approval lines", () => {
    assert.deepEqual(m.keepNewArgs("P", [{ entry: 4 }, { entry: null }, { entry: 7 }]),
      ["redo", "keep", "P", "--number", "4", "--number", "7", "--reason", m.SCREEN_REASON]);
    assert.deepEqual(m.restoreArgs("P", [{ entry: 4 }]), ["redo", "restore", "P", "--number", "4", "--reason", m.SCREEN_REASON]);
    assert.deepEqual(m.dismissArgs("P", "s.json"), ["redo", "dismiss", "P", "--select", "s.json", "--reason", m.SCREEN_REASON]);
    assert.deepEqual(m.levelArgs("block", "P", "s.json"), ["levels", "block", "P", "--select", "s.json", "--reason", m.SCREEN_REASON, "--apply"]);
    assert.ok(m.queueArgs("P", "s.json").includes("--include-translated"));
    assert.deepEqual(m.importArgs("P", "c.json", true), ["import_overrides", "P", "c.json", "--dry-run", "--json"]);
    assert.deepEqual(m.importArgs("P", "c.json", false), ["import_overrides", "P", "c.json", "--json"]);
    // A write named before it starts (--run-id); a preview writes nothing, so it never carries one.
    assert.deepEqual(m.importArgs("P", "c.json", false, "person", false, "import-1"), ["import_overrides", "P", "c.json", "--run-id", "import-1", "--json"]);
    assert.deepEqual(m.importArgs("P", "c.json", true, "person", false, "import-1"), ["import_overrides", "P", "c.json", "--dry-run", "--json"]);
    // The tool's own form: UTC time to the second, then 8 hex digits.
    assert.equal(m.newImportRunId(new Date("2026-12-05T14:03:09.123Z"), () => 0.75), "import-20261205T140309Z-cccccccc");
    assert.deepEqual(m.detectArgs("P"), ["levels", "detect", "P", "--apply"]);
    assert.deepEqual(m.approveProjectArgs("my_app"), ["projects", "approve", "my_app", "--yes"]);
    assert.deepEqual(m.attentionArgs("P"), ["redo", "attention", "P", "--format", "json"]);
    // UI plan 9.9: --made-by brings each text's maker from the language's history file.
    assert.deepEqual(m.levelsListArgs("P"), ["levels", "list", "P", "--format", "json", "--review-rows", "--made-by"]);
  });

  it("reads the preview's facts line", () => {
    const facts = m.previewFacts("Redo preview\n...\npage-facts: {\"project\":\"my_app\",\"count\":3,\"models\":[\"qwen3.5:9b\"],\"approved\":true,\"at_risk\":1}\n");
    assert.deepEqual(facts, { count: 3, models: ["qwen3.5:9b"], project: "my_app", approved: true, atRisk: 1 });
    assert.equal(m.previewFacts("no facts"), null);
    assert.equal(m.previewFacts("page-facts: {broken"), null);
  });

  it("the selection file lists identities only", () => {
    assert.equal(m.selectionJson([{ resource: "r", key: "k", locale: "de" }]), "[{\"resource\":\"r\",\"key\":\"k\",\"locale\":\"de\"}]");
  });
});

describe("review model: translator export and import", () => {
  const header = ["Language code", "Language", "Name in the app", "English", "Current translation", "Corrected translation", "Translation file"];

  it("exports a spreadsheet that reads back, quotes and line breaks included", () => {
    const rows = m.allRows(check()).slice(0, 2);
    rows[0].value = "Zeile 1\nZeile \"2\", mit Komma";
    const csv = m.exportCsv(header, rows, (c) => (c === "de" ? "German" : c));
    assert.ok(csv.startsWith("\uFEFF"));
    const table = m.parseCsv(csv);
    assert.equal(table.length, 3);
    assert.equal(table[1][m.COL.current], "Zeile 1\nZeile \"2\", mit Komma");
    assert.equal(table[1][m.COL.language], "German");
    assert.equal(table[1][m.COL.corrected], "");
  });

  it("turns a filled-in spreadsheet into corrections; empty and unchanged cells are skipped", () => {
    const csv = [header.join(","), "de,German,buttonSave,Save,Speichern,Sichern,lib/app_de.arb",
      "de,German,buttonCancel,Cancel,Abbrechen,,lib/app_de.arb", "fr,French,labelNew,New,,Nouveau,lib/app_fr.arb",
      "fr,French,labelOk,OK,OK,OK,lib/app_fr.arb"].join("\r\n");
    const overrides = m.overridesFromFile("back.csv", csv)!;
    assert.deepEqual(overrides.map((o) => [o.locale, o.key, o.from_value, o.new_value]),
      [["de", "buttonSave", "Speichern", "Sichern"], ["fr", "labelNew", null, "Nouveau"]]);
  });

  it("reads a spreadsheet saved with semicolons, and the import's own JSON", () => {
    const csv = "a;b;c;d;e;f;g\nde;German;k;Save;Speichern;Sichern;x\n";
    assert.equal(m.overridesFromFile("x.csv", csv)!.length, 1);
    const json = JSON.stringify({ overrides: [{ locale: "de", key: "k", from_value: null, new_value: "Neu", reason: "" }] });
    assert.equal(m.overridesFromFile("c.json", json)![0].reason, m.SCREEN_REASON);
    assert.equal(m.overridesFromFile("c.json", "{}"), null);
    assert.equal(m.overridesFromFile("x.csv", "one,column\n"), null);
  });

  it("reads the import preview's counts", () => {
    const facts = m.importFacts(fixture("import.attention.json"));
    assert.ok(facts);
    assert.equal(typeof facts!.apply, "number");
    assert.equal(m.importFacts({ schema: "other" }), null);
  });
});

describe("review model: placeholders", () => {
  it("reads top-level names and plural names, not words inside forms", () => {
    assert.deepEqual(m.placeholders("{count} contacts for {name}"), ["count", "name"]);
    assert.deepEqual(m.placeholders("{count, plural, one{1 {thing}} other{{count} things}}"), ["count"]);
    assert.deepEqual(m.lostPlaceholders("{count} contacts", "{anzahl} Kontakte"), ["count"]);
    assert.deepEqual(m.lostPlaceholders("Hello {name}", "Hallo {name}"), []);
  });
});

describe("review model: newer checks, every project and restore", () => {
  /** The same text in two projects, one level each. */
  const text = (project: string, level: string, key: string) => ({ resource: "l10n/app_de.arb", key, locale: "de", level,
    english: "Save", value: "Sichern", sourceChanged: false, project });

  it("reads the newer-check list and adds its chip, with a row for a text not listed yet", () => {
    const items = m.parsePreview({ checks: ["dnt.count"], rows: [{ project: "a", resource: "l10n/app_de.arb", key: "k",
      locale: "de", level: "translated" }] })!;
    assert.equal(items.length, 1);
    assert.equal(m.parsePreview({ rows: [] }), null);
    const rows = m.allRows({ attention: { project: "a", total: 0, items: [] }, levels: { counts: {}, strings: [] },
      approval: { approved: true, name: "a" }, exportFolder: null, stricter: items });
    assert.deepEqual(rows.map((r) => [r.key, r.chips, r.project]), [["k", ["stricter"], undefined]]);
  });

  it("shows a newer-check row's texts from the preview when the list does not carry it", () => {
    const items = m.parsePreview({ checks: ["dnt.count"], rows: [{ project: "a", resource: "l10n/app_de.arb", key: "k",
      locale: "de", level: "translated", english: "Save", value: "Sichern" }] })!;
    const rows = m.allRows({ attention: { project: "a", total: 0, items: [] }, levels: { counts: {}, strings: [] },
      approval: { approved: true, name: "a" }, exportFolder: null, stricter: items });
    assert.deepEqual(rows.map((r) => [r.english, r.value]), [["Save", "Sichern"]]);
  });

  it("every project: chips follow the levels, and two projects never share a row", () => {
    const rows = m.everyRows({ stricter: null, levels: { counts: {}, strings: [text("a", "blocked", "k"), text("b", "blocked", "k"),
      text("b", "failed", "x"), text("b", "translated", "y")] } });
    assert.deepEqual(rows.map((r) => [r.project, r.chips[0]]), [["a", "locked"], ["b", "locked"], ["b", "held_back"]]);
    assert.equal(new Set(rows.map((r) => r.id)).size, 3);
  });

  it("every-project commands carry --all-projects and the chip's levels; a chip without a level has none", () => {
    assert.deepEqual(m.everyLevelArgs("unblock", "locked"), ["levels", "unblock", "--all-projects", "--level", "blocked",
      "--reason", m.SCREEN_REASON, "--apply"]);
    assert.ok(m.everyLevelArgs("queue", "held_back")!.includes("--include-translated"));
    // Without a filter the change would cover every text of every project.
    assert.equal(m.everyLevelArgs("block", "stricter"), null);
    assert.deepEqual(m.levelsAllArgs().slice(0, 3), ["levels", "list", "--all-projects"]);
    assert.deepEqual(m.previewArgs(null).slice(0, 3), ["levels", "preview", "--all-projects"]);
    assert.deepEqual(m.detectAllArgs(), ["levels", "detect", "--all-projects", "--apply"]);
  });

  it("restore names only the texts that can be written, grouped by file and language", () => {
    const item = (key: string, locale: string, status: string) => ({ resource: `app_${locale}.arb`, key, locale, status,
      current: "x", before: "y" });
    const preview = { run: "r1", refused: null, items: [item("a", "de", "ready"), item("b", "de", "changed"),
      item("a", "fr", "ready"), item("c", "fr", "protected")] };
    const all = m.restoreCalls("p", preview, [], false);
    assert.equal(all.count, 2);
    assert.equal(all.calls.length, 2);
    assert.ok(all.calls[0].includes("--key=a") && all.calls[0].includes("--locale=de") && !all.calls[0].includes("--key=b"));
    assert.equal(m.restoreCalls("p", preview, [], true).count, 3);
    assert.equal(m.restoreCalls("p", preview, [m.itemId(preview.items[1])], false).count, 0);
    // Everything restorable: one call with nothing narrowed.
    const whole = m.restoreCalls("p", { run: "r1", refused: null, items: [item("a", "de", "ready")] }, [], false);
    assert.equal(whole.calls.length, 1);
    assert.ok(!whole.calls[0].some((x) => x.startsWith("--key")));
  });

  it("reads the backup list, the preview and the old generator answer", () => {
    assert.deepEqual(m.parseBackups({ schema: "restore.v1", runs: [{ run: "r1", saved_at: "t", files: ["a"] }] }),
      [{ run: "r1", savedAt: "t", files: ["a"] }]);
    assert.equal(m.parseRestorePreview({ schema: "restore.v1", runs: [] }), null);
    assert.deepEqual(m.parseOldGenerator({ schema: "redo-check.v1", would_overwrite: false, generator_files: ["g.py"] }), []);
    assert.deepEqual(m.parseOldGenerator({ schema: "redo-check.v1", would_overwrite: true, generator_files: ["g.py"] }), ["g.py"]);
  });
});

describe("review model: why a project is read-only", () => {
  it("carries the tool's protected_by, and only with protected", () => {
    const list = (extra: Record<string, unknown>) => m.parseApproval({ schema: "projects-list.v1",
      projects: [{ name: "a", path: "D:/a", migration_approved: false, ...extra }] }, "D:/a");
    const by = { rule: "folder", value: "D:/a" };
    assert.deepEqual(list({ protected: true, protected_by: by }).protectedBy, by);
    assert.equal(list({ protected: false, protected_by: by }).protectedBy, undefined);
    assert.equal(list({ protected: true, protected_by: { rule: "other", value: "x" } }).protectedBy, undefined);
  });
});
