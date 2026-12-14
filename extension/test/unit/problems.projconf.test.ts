/*
 * Audit > Problems, the project-list row actions (settings UI plan 4.5, step 8): Allow This Difference
 * (catalog D4 parity exception, D5 allowed to match English) and Add to Glossary (C2, ruling O-S2).
 * Covers the pure value builders (quotes, non-Latin text, a value starting with "-"), which rows offer
 * which action, the catalog texts, and the controller: exact command lines, the outcome in the row,
 * a refusal in the row, and the checks read again.
 *
 * Isolation (repo rule 2): no process starts and no file is written; the run service and the checks
 * are the fakes of problemsFixtures.ts over the contract fixtures.
 */
import * as assert from "node:assert/strict";
import * as fs from "fs";
import * as path from "path";
import { describe, it } from "node:test";

import { CheckResult } from "../../src/checks/types";
import { SettingsData } from "../../src/checks/kinds/settings";
import { controller } from "../../src/screens/tabs/problems";
import {
  actionSettings, allowKindOf, glossaryValue, identicalAllowedValue, oneLine, parityExceptionValue, projconfArgs,
} from "../../src/screens/tabs/problemsModel";
import { FOLDER, rig } from "./problemsFixtures";
import { FIXTURES } from "./helpers";

/** Row ids of the project-check.ok.json fixture used below. */
const PARITY_ROW = "p-07a8a3536d3d47fe"; // greetingName, de: "Hello {name}" -> "Hallo" (parity.count)
const IDENTICAL_ROW = "p-395ab343889d3764"; // weatherFahrenheit, de: left as "Fahrenheit" (english.leftover)
const PLURAL_ROW = "p-7690cf30b2fb2895"; // itemsSelected, de: icu.categories (no list silences it)
const MISSING_ROW = "p-094351ea00edde06"; // settingsItem1, de: not translated

/** The settings check of the regenerated settings fixture (the tool's catalog with labels). */
function settingsCheck(): CheckResult<SettingsData> {
  const view = JSON.parse(fs.readFileSync(path.join(FIXTURES, "screens", "settings.ok.json"), "utf8"));
  return { kind: "settings", at: "2026-11-30T14:00:00.000Z", ok: true, data: { view, history: null, projects: null }, lastGood: null };
}

describe("project list values (pure)", () => {
  it("builds the parity exception scoped to the language, with quotes and non-Latin text intact", () => {
    const value = parityExceptionValue("say \"hi\"", "ja", "リンクは日本語版にない");
    assert.equal(value, '{"key":"say \\"hi\\"","reason":"リンクは日本語版にない","locales":["ja"]}');
    // What the tool parses back is exactly what was typed.
    assert.deepEqual(JSON.parse(value), { key: "say \"hi\"", reason: "リンクは日本語版にない", locales: ["ja"] });
  });

  it("builds the identical-allowed entry without a reason", () => {
    assert.deepEqual(JSON.parse(identicalAllowedValue("brand\\name", "de")), { key: "brand\\name", locales: ["de"] });
  });

  it("builds the glossary entry with the translation, or the term alone when none was typed", () => {
    assert.deepEqual(JSON.parse(glossaryValue("Contacts \"app\"", "ar", "جهات الاتصال")),
      { term: "Contacts \"app\"", translations: { ar: "جهات الاتصال" } });
    assert.deepEqual(JSON.parse(glossaryValue("Saropa", "de", null)), { term: "Saropa" });
  });

  it("keeps a value that starts with '-' a value (the = form of --value)", () => {
    const value = glossaryValue("-5 items", "de", "-5 Elemente");
    const args = projconfArgs(FOLDER, "add-glossary", value);
    assert.deepEqual(args, ["projconf", FOLDER, "change", "--op", "add-glossary", `--value=${value}`, "--json"]);
  });

  it("accepts one short line only", () => {
    assert.equal(oneLine("  a reason  "), "a reason");
    assert.equal(oneLine(""), null);
    assert.equal(oneLine("   "), null);
    assert.equal(oneLine("two\nlines"), null);
    assert.equal(oneLine("tab\there"), null);
    assert.equal(oneLine("x".repeat(301)), null);
    assert.equal(oneLine(42), null);
  });

  it("picks the list by the row's check, falling back to the kind for an older check", () => {
    assert.equal(allowKindOf({ kind: "placeholder_changed", severity: "broken", checks: ["parity.count"] }), "parity");
    assert.equal(allowKindOf({ kind: "markup_broken", severity: "broken", checks: ["parity.count"] }), "parity");
    // A brace imbalance is not a count difference: an exception would not silence it.
    assert.equal(allowKindOf({ kind: "placeholder_changed", severity: "broken", checks: ["brace.imbalance"] }), null);
    assert.equal(allowKindOf({ kind: "english_left", severity: "warning", checks: ["english.leftover"] }), "identical");
    assert.equal(allowKindOf({ kind: "english_left", severity: "warning", checks: [] }), "identical");
    assert.equal(allowKindOf({ kind: "placeholder_changed", severity: "broken" }), "parity");
    assert.equal(allowKindOf({ kind: "brand_changed", severity: "broken", checks: ["dnt.count"] }), null);
    assert.equal(allowKindOf({ kind: "missing", severity: "missing", checks: [] }), null);
  });

  it("reads the label and (i) text of D4, D5 and C2 from the catalog; none without a settings check", () => {
    const texts = actionSettings(settingsCheck().data!);
    assert.equal(texts.parity!.label, "Allowed differences in length");
    assert.equal(texts.identical!.label, "Allowed to match English");
    assert.match(texts.glossary!.about, /glossary/);
    assert.deepEqual(actionSettings(null), { parity: null, identical: null, glossary: null });
  });
});

describe("Problems: Allow This Difference and Add to Glossary", () => {
  it("offers each action on the rows it fits, and the catalog texts once the settings were read", () => {
    const s = rig({ checks: { settings: settingsCheck() } }).state();
    const row = (id: string) => s.rows.find((r) => r.id === id)!;
    assert.equal(row(PARITY_ROW).allow, "parity");
    assert.ok(row(PARITY_ROW).translatorActions!.includes("allowDiff") && row(PARITY_ROW).translatorActions!.includes("glossary"));
    assert.equal(row(IDENTICAL_ROW).allow, "identical");
    assert.ok(!row(PLURAL_ROW).translatorActions!.includes("allowDiff"));
    assert.ok(!row(MISSING_ROW).translatorActions!.includes("allowDiff"));
    assert.equal(s.settings.parity!.id, "D4");
    // The settings check is watched, never started by this tab.
    assert.ok(!controller.checks.includes("settings") && controller.watches!.includes("settings"));
    // Without it, the screen uses its plain words.
    assert.deepEqual(rig().state().settings, { parity: null, identical: null, glossary: null });
  });

  it("a parity difference runs add-parity-exception with the reason, then says so in the row", async () => {
    const r = rig();
    await controller.handle("allowDiff", { id: PARITY_ROW, reason: "  The German has no name slot  " }, r.ctx);
    assert.equal(r.runs.length, 1);
    assert.deepEqual(r.runs[0].args, ["projconf", FOLDER, "change", "--op", "add-parity-exception",
      '--value={"key":"greetingName","reason":"The German has no name slot","locales":["de"]}', "--json"]);
    // The tool's copy only: no project write, so no approval or backup is involved.
    assert.ok(!r.runs[0].writesProject);
    const s = r.state();
    assert.match(s.notes[PARITY_ROW], /Not saved to the project yet/);
    assert.ok(!s.busy.includes(PARITY_ROW) && !s.errors[PARITY_ROW]);
    // The row stays until a newer check drops it; both checks are read again, as for Keep in English.
    assert.ok(s.rows.some((x) => x.id === PARITY_ROW));
    assert.deepEqual(r.requested, ["projconf", "project"]);
  });

  it("a parity difference without a reason runs nothing and says why in the row", async () => {
    const r = rig();
    await controller.handle("allowDiff", { id: PARITY_ROW, reason: " " }, r.ctx);
    await controller.handle("allowDiff", { id: PARITY_ROW }, r.ctx);
    assert.equal(r.runs.length, 0);
    assert.match(r.state().errors[PARITY_ROW], /reason/);
  });

  it("a same-as-English text runs add-identical-allowed with no reason", async () => {
    const r = rig();
    await controller.handle("allowDiff", { id: IDENTICAL_ROW, reason: "ignored" }, r.ctx);
    assert.deepEqual(r.runs[0].args, ["projconf", FOLDER, "change", "--op", "add-identical-allowed",
      '--value={"key":"weatherFahrenheit","locales":["de"]}', "--json"]);
    assert.match(r.state().notes[IDENTICAL_ROW], /match English/);
  });

  it("a forged Allow on a row without a list runs nothing and turns the row red", async () => {
    const r = rig();
    await controller.handle("allowDiff", { id: PLURAL_ROW, reason: "x" }, r.ctx);
    assert.equal(r.runs.length, 0);
    assert.ok(r.state().errors[PLURAL_ROW]);
  });

  it("a refusal from the tool turns the row red with its reason and leaves no green line", async () => {
    const r = rig({ outcome: () => ({ ok: false, code: 1, summary: "The value is not valid for this op." }) });
    await controller.handle("allowDiff", { id: PARITY_ROW, reason: "fine" }, r.ctx);
    const s = r.state();
    assert.equal(s.errors[PARITY_ROW], "The value is not valid for this op.");
    assert.equal(s.notes[PARITY_ROW], undefined);
    assert.deepEqual(r.requested, []);
  });

  it("Add to Glossary sends the edited term and the translation for the row's language", async () => {
    const r = rig();
    await controller.handle("glossary", { id: PARITY_ROW, term: "Hello \"you\"", translation: "Hallo" }, r.ctx);
    assert.deepEqual(r.runs[0].args, ["projconf", FOLDER, "change", "--op", "add-glossary",
      '--value={"term":"Hello \\"you\\"","translations":{"de":"Hallo"}}', "--json"]);
    assert.match(r.state().notes[PARITY_ROW], /glossary/);
  });

  it("Add to Glossary on a missing text sends the term alone; an empty term or a two-line translation runs nothing", async () => {
    const r = rig();
    await controller.handle("glossary", { id: MISSING_ROW, term: "Setting", translation: "" }, r.ctx);
    assert.deepEqual(r.runs[0].args.slice(5), ['--value={"term":"Setting"}', "--json"]);
    await controller.handle("glossary", { id: PARITY_ROW, term: "  ", translation: "Hallo" }, r.ctx);
    assert.match(r.state().errors[PARITY_ROW], /English term/);
    await controller.handle("glossary", { id: PARITY_ROW, term: "Hello", translation: "a\nb" }, r.ctx);
    assert.match(r.state().errors[PARITY_ROW], /one short line/);
    assert.equal(r.runs.length, 1);
  });

  it("a row that left the list gets a notice, not a run", async () => {
    const r = rig();
    await controller.handle("glossary", { id: "p-gone", term: "x" }, r.ctx);
    assert.equal(r.runs.length, 0);
    assert.match(r.state().notice!.text, /no longer on the list/);
  });
});
