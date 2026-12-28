/*
 * VS Code's Problems panel (findings surfacing item 3).
 *
 * Why these tests: the panel is a second view of the Problems screen's list, so it must list exactly the rows the
 * plan's severity table says, at each level; keep the last good entries when a check fails; clear on a folder
 * change; never list Saropa Lints' rows (Lints owns them); and point every quick fix at the right row.
 */
import * as assert from "node:assert/strict";
import * as fs from "fs";
import * as path from "path";
import { describe, it } from "node:test";

import { CheckResult, ProjectCheck } from "../../src/checks/types";
import { RULE_FILE_ROLLUP, ruleOfKind, ruleOfNote } from "../../src/diagnosticCodes";
import {
  DEFAULT_CHOICES, FINDING_LINK, PAGE_LINK, PER_FILE_CAP, PanelChoices, PanelController, PanelEntry, PanelLevel, REMAINDER_CODE,
  ageWords, byFile, heldEntry, pageLinkUri, panelEntries, readChoices
} from "../../src/problemsPanel";
import { buildRows, listedProblems } from "../../src/screens/tabs/problemsModel";
import { FIXTURES, t } from "./helpers";

const FOLDER = path.join(path.sep, "synthetic", "demo");

/** The panel fixture: a synthetic project check with every row kind the table names. */
function doc(): ProjectCheck {
  return JSON.parse(fs.readFileSync(path.join(FIXTURES, "panel", "project-check.json"), "utf8")) as ProjectCheck;
}

/** The entries as short tuples: severity, file:line, code. */
function short(entries: PanelEntry[]): string[] {
  return entries.map((e) => `${e.severity} ${e.file}:${e.line} ${e.code}`);
}

const choices = (level: PanelLevel, extra: Partial<PanelChoices> = {}): PanelChoices => ({ ...DEFAULT_CHOICES, level, ...extra });
/** The choices once the panel is turned on at "Broken and warnings": the default is Off (owner ruling). */
const ON = choices("warnings");

describe("problems panel: entries per level", () => {
  // The rows every level but Off shares, in document order.
  const broken = ["error lib/l10n/app_de.arb:4 p-0000000000000001", "error lib/l10n/app_de.arb:1 p-0000000000000002"];
  const warnings = ["warning lib/l10n/app_de.arb:6 p-0000000000000004", "warning lib/l10n/app_de.arb:8 p-0000000000000005"];
  const unused = ["hint lib/l10n/app_en.arb:12 unused:leftover"];

  it("Off lists nothing", () => {
    assert.deepEqual(panelEntries(doc(), choices("off"), FOLDER, t), []);
  });

  it("Broken only: broken rows, the critical settings note, and the faded unused hint", () => {
    assert.deepEqual(short(panelEntries(doc(), choices("broken"), FOLDER, t)),
      [...broken, ...unused, "error scripts/engine.py:2 engine.url_hardcoded"]);
  });

  it("Broken and warnings (once on): adds warnings, short labels and the high note on its whole file", () => {
    assert.deepEqual(short(panelEntries(doc(), ON, FOLDER, t)),
      [...broken, ...warnings, ...unused, "error scripts/engine.py:2 engine.url_hardcoded", "warning scripts/publish.py:1 publish.no_l10n"]);
  });

  it("Everything: adds the medium note as information", () => {
    assert.deepEqual(short(panelEntries(doc(), choices("everything"), FOLDER, t)),
      [...broken, ...warnings, ...unused, "error scripts/engine.py:2 engine.url_hardcoded", "warning scripts/publish.py:1 publish.no_l10n",
        "information a/hook.sh:3 hooks.style"]);
  });

  it("never lists known, missing, uncertain unused, extra keys, failed-check notes, notes without a file, or Lints rows", () => {
    const codes = panelEntries(doc(), choices("everything"), FOLDER, t).map((e) => e.code);
    for (const gone of ["p-0000000000000003", "p-0000000000000006", "unused:maybeUsed", "settings.check_failed", "old.tool", "l-0000000000000001"]) {
      assert.ok(!codes.includes(gone), gone);
    }
    assert.ok(!panelEntries(doc(), choices("everything"), FOLDER, t).some((e) => e.file === "lib/main.dart"), "no Saropa Lints row");
  });

  it("the unused and settings choices turn their entries off", () => {
    const codes = panelEntries(doc(), choices("everything", { unused: false, settings: false }), FOLDER, t).map((e) => e.code);
    assert.deepEqual(codes, ["p-0000000000000001", "p-0000000000000002", "p-0000000000000004", "p-0000000000000005"]);
  });

  it("an unknown line goes on line 1 and says so; unused hints are faded", () => {
    const entries = panelEntries(doc(), ON, FOLDER, t);
    const noLine = entries.find((e) => e.code === "p-0000000000000002")!;
    assert.ok(noLine.message.includes("Its line is not known; it is shown on line 1."));
    assert.ok(!entries.find((e) => e.code === "p-0000000000000001")!.message.includes("not known"));
    assert.ok(entries.find((e) => e.code === "publish.no_l10n")!.message.includes("names the whole file"));
    assert.deepEqual(entries.find((e) => e.code === "unused:leftover")!.tags, ["unnecessary"]);
    assert.ok(entries.find((e) => e.code === "p-0000000000000001")!.message.startsWith("[placeholder_changed] Placeholder changed in German: greeting"));
  });

  it("error plus warning entries equal the Problems screen's listed broken and warning rows (same filter)", () => {
    const d = doc();
    const panel = panelEntries(d, choices("broken", { unused: false, settings: false }), FOLDER, t).length
      + panelEntries(d, choices("warnings", { unused: false, settings: false }), FOLDER, t).filter((e) => e.severity === "warning").length;
    // The screen's own rows of the same document, Lints rows aside (Lints lists those itself).
    const rows = listedProblems(buildRows(d, null, (file) => file, false)).filter((r) => r.kind !== "not_in_catalog"
      && (r.severity === "broken" || r.severity === "warning"));
    assert.equal(panel, rows.length);
    assert.equal(panel, 4);
  });
});

describe("problems panel: cap and remainder", () => {
  it("a truncated document gives one remainder entry on the English file, linking to the Problems screen", () => {
    const d = { ...doc(), problems_truncated: true };
    const entries = panelEntries(d, ON, FOLDER, t);
    // groups: 3 broken, 1 + 1 warning rows; the document holds all of them (the known one counts): nothing more.
    assert.equal(entries.filter((e) => e.code === REMAINDER_CODE).length, 0);
    // The groups say 1,203 broken rows; the document holds 3: 1,200 more.
    const bigger = { ...d, groups: d.groups.map((g) => g.severity === "broken" ? { ...g, count: 1203 } : g) };
    const remainder = panelEntries(bigger, ON, FOLDER, t).filter((e) => e.code === REMAINDER_CODE);
    assert.equal(remainder.length, 1);
    assert.equal(remainder[0].file, "lib/l10n/app_en.arb");
    assert.equal(remainder[0].severity, "information");
    assert.ok(remainder[0].message.startsWith("[more_problems_not_listed] 1,200 more problems"));
    assert.deepEqual(remainder[0].target, { command: PAGE_LINK, args: { page: "problems", project: FOLDER } });
  });

  it("no remainder when nothing was left out", () => {
    assert.ok(!panelEntries(doc(), ON, FOLDER, t).some((e) => e.code === REMAINDER_CODE));
  });

  it("never lists more than the contract cap of one severity", () => {
    const d = doc();
    // Distinct files and keys: identical rows are one entry now (dedupe), and one file lists at most PER_FILE_CAP.
    const many = Array.from({ length: 620 }, (_, i) => ({
      ...d.problems[0], id: `p-${String(i).padStart(16, "0")}`,
      key: `key${i}`, file: `lib/l10n/app_${i}.arb`
    }));
    const entries = panelEntries({ ...d, problems: many }, choices("broken", { unused: false, settings: false }), FOLDER, t);
    assert.equal(entries.length, 500);
  });
});

describe("problems panel: flood control per file", () => {
  /** n distinct broken rows of one file (as a validator that misjudges a whole language produces them). */
  const flood = (n: number, file = "lib/l10n/app_el.arb") => Array.from({ length: n }, (_, i) => ({
    ...doc().problems[0], id: `p-${String(i).padStart(16, "0")}`, key: `key${i}`, line: i + 1, file
  }));
  const only = choices("broken", { unused: false, settings: false });

  it("one file lists at most the per-file cap, the rest is one roll-up entry naming the cause and where to fix", () => {
    const entries = panelEntries({ ...doc(), problems: flood(400) }, only, FOLDER, t);
    assert.equal(entries.length, PER_FILE_CAP);
    const rollup = entries.filter((e) => e.rule === RULE_FILE_ROLLUP);
    assert.equal(rollup.length, 1);
    assert.equal(rollup[0].line, 1);
    // 400 rows, 24 kept: 376 are rolled up; the message says how many, the cause by rule, and what to do.
    assert.ok(rollup[0].message.includes("376 more problems in this file"), rollup[0].message);
    assert.ok(rollup[0].message.includes(ruleOfKind(doc().problems[0].kind) + " 376"), rollup[0].message);
    assert.ok(rollup[0].message.includes("Open the Problems screen"), rollup[0].message);
    // The roll-up carries its fix: a link to the Problems screen.
    assert.deepEqual(rollup[0].target, { command: PAGE_LINK, args: { page: "problems", project: FOLDER } });
  });

  it("the same place and text twice is one entry", () => {
    const one = flood(1)[0];
    const entries = panelEntries({ ...doc(), problems: [one, { ...one, id: "p-00000000000000ff" }] }, only, FOLDER, t);
    assert.equal(entries.length, 1);
  });

  it("a file under the cap is untouched, and the cap is per file, not shared", () => {
    const entries = panelEntries({ ...doc(), problems: [...flood(PER_FILE_CAP), ...flood(PER_FILE_CAP, "lib/l10n/app_bg.arb")] }, only, FOLDER, t);
    assert.equal(entries.length, PER_FILE_CAP * 2);
    assert.ok(!entries.some((e) => e.rule === RULE_FILE_ROLLUP));
  });

  it("a cut never hides a more severe row behind a less severe one", () => {
    const warnings = flood(40).map((p, i) => ({ ...p, severity: "warning" as const, key: `w${i}`, id: `p-w${String(i).padStart(15, "0")}` }));
    const brokenRow = { ...flood(1)[0], key: "last", line: 999, id: "p-00000000000000aa" };
    const entries = panelEntries({ ...doc(), problems: [...warnings, brokenRow] }, choices("warnings", { unused: false, settings: false }), FOLDER, t);
    assert.ok(entries.some((e) => e.severity === "error" && e.line === 999));
  });
});

describe("problems panel: quick fix targets", () => {
  it("a text opens its row by problem id; an unused text by its key; a settings note opens the notes page", () => {
    const entries = panelEntries(doc(), ON, FOLDER, t);
    assert.deepEqual(entries.find((e) => e.code === "p-0000000000000001")!.target,
      { command: FINDING_LINK, args: { project: FOLDER, key: "greeting", locale: "de", problemId: "p-0000000000000001" } });
    assert.deepEqual(entries.find((e) => e.code === "unused:leftover")!.target, { command: FINDING_LINK, args: { project: FOLDER, key: "leftover" } });
    assert.deepEqual(entries.find((e) => e.code === "engine.url_hardcoded")!.target, { command: PAGE_LINK, args: { page: "languages", project: FOLDER } });
  });
});

describe("problems panel: controller", () => {
  /** A controller over a recording sink. */
  function make(level: PanelLevel = "warnings") {
    const calls: { kind: "replace" | "clear"; files?: string[] }[] = [];
    let chosen = choices(level);
    const c = new PanelController({
      replace: (files) => { calls.push({ kind: "replace", files: [...files.keys()] }); },
      clear: () => { calls.push({ kind: "clear" }); },
    }, () => chosen, t);
    return { c, calls, set: (l: PanelLevel) => { chosen = choices(l); } };
  }
  const ok = (data: ProjectCheck | null = doc()): CheckResult => ({ kind: "project", at: "x", ok: true, data, lastGood: null });
  const failed: CheckResult = { kind: "project", at: "y", ok: false, data: null, lastGood: null, error: { line: "boom" } };

  it("an ok result replaces the collection, grouped by absolute file", () => {
    const { c, calls } = make();
    c.onResult(ok(), FOLDER);
    const last = calls.at(-1)!;
    assert.equal(last.kind, "replace");
    assert.ok(last.files!.includes(path.join(FOLDER, "lib", "l10n", "app_de.arb")));
    assert.ok(c.targetOf("p-0000000000000001"));
  });

  it("finds the quick fix of a shown diagnostic by its line and message, since the code is a shared rule name", () => {
    const { c } = make();
    c.onResult(ok(), FOLDER);
    const entry = panelEntries(doc(), ON, FOLDER, t).find((e) => e.code === "p-0000000000000001")!;
    assert.deepEqual(c.targetAt(entry.line, entry.message), entry.target);
    assert.equal(c.targetAt(entry.line, "[placeholder_changed] other text"), null);
  });

  it("every entry shows a readable snake_case rule, a matching message prefix, and never the hash id", () => {
    for (const e of panelEntries(doc(), choices("everything"), FOLDER, t)) {
      assert.match(e.rule, /^[a-z][a-z0-9_]*$/, e.code);
      assert.ok(e.message.startsWith(`[${e.rule}] `), e.message);
    }
    assert.equal(ruleOfKind("script_wrong"), "wrong_writing_system");
    assert.equal(ruleOfKind("english_left"), "english_left_untranslated");
    assert.equal(ruleOfKind("made_up_kind"), "translation_problem");
    assert.equal(ruleOfNote("arb.template_key_no_metadata"), "arb_template_key_no_metadata");
    assert.equal(ruleOfNote(""), "settings_note");
  });

  /** A failed result that carries the ok result "x" as its last good one (what the scheduler really stores). */
  const failedAfterOk: CheckResult = { ...failed, lastGood: { at: "x", data: doc() } };

  it("a failed result keeps the entries it shares with the tab's last good rows and adds the age note; other kinds are ignored", () => {
    const { c, calls } = make();
    c.onResult(ok(), FOLDER);
    c.onResult(failedAfterOk, FOLDER);
    const before = calls.length;
    c.onResult({ kind: "prereq", at: "z", ok: true, data: {}, lastGood: null } as CheckResult, FOLDER);
    assert.equal(calls.length, before, "another kind changes nothing");
    assert.equal(calls.at(-1)!.kind, "replace", "redrawn with the note, never cleared");
    assert.ok(c.targetOf("p-0000000000000001"), "the quick fix still works on the kept entries");
    assert.ok(c.targetOf("saropa.held"), "the age note is there");
  });

  it("a failed result with no last good rows clears the entries, so the panel never shows more than the tab", () => {
    const { c, calls } = make();
    c.onResult(ok(), FOLDER);
    c.onResult(failed, FOLDER);
    assert.equal(calls.at(-1)!.kind, "clear");
    assert.equal(c.targetOf("p-0000000000000001"), null, "no quick fix on cleared entries");
  });

  it("a failed result alone (nothing held) lists nothing", () => {
    const { c, calls } = make();
    c.onResult(failed, FOLDER);
    // The first result for a folder clears once (new folder); nothing is ever listed.
    assert.ok(!calls.some((x) => x.kind === "replace"));
  });

  it("a failed result whose last good rows are not the held ones lists those rows, as the tab does", () => {
    const { c, calls } = make();
    // At start-up the stored result is the failure itself, with the earlier good check beside it.
    c.onResult(failedAfterOk, FOLDER);
    assert.equal(calls.at(-1)!.kind, "replace");
    assert.ok(c.targetOf("p-0000000000000001"));
  });

  it("a folder change clears; a refresh of the same folder keeps", () => {
    const { c, calls } = make();
    c.onResult(ok(), FOLDER);
    const before = calls.length;
    c.folderChanged(FOLDER);
    assert.equal(calls.length, before);
    c.folderChanged(path.join(path.sep, "other"));
    assert.equal(calls.at(-1)!.kind, "clear");
    assert.equal(c.targetOf("p-0000000000000001"), null);
  });

  it("level Off clears and lists nothing on the next result; on again redraws from the newest result", () => {
    const { c, calls, set } = make();
    c.onResult(ok(), FOLDER);
    set("off");
    c.choicesChanged(ok());
    assert.equal(calls.at(-1)!.kind, "clear");
    c.onResult(ok(), FOLDER);
    assert.equal(calls.at(-1)!.kind, "clear", "Off stops listing");
    set("broken");
    c.choicesChanged(ok());
    assert.equal(calls.at(-1)!.kind, "replace");
  });

  it("a failed document state is never listed", () => {
    const { c, calls } = make();
    c.onResult(ok({ ...doc(), state: "failed" }), FOLDER);
    assert.ok(!calls.some((x) => x.kind === "replace"));
  });
});

describe("problems panel: helpers", () => {
  it("byFile joins the folder; readChoices falls back on an unknown level and follows the settings-check gear option", () => {
    const map = byFile([{ file: "a/b.arb", line: 1, severity: "error", message: "m", rule: "r", code: "c", tags: [], target: { command: PAGE_LINK, args: { page: "problems", project: "p" } } }], FOLDER);
    assert.deepEqual([...map.keys()], [path.join(FOLDER, "a", "b.arb")]);
    const values: Record<string, unknown> = { "problemsPanel.level": "loud", "audit.includeSettingsCheck": false };
    const get = <T>(key: string, def: T): T => (key in values ? values[key] as T : def);
    assert.deepEqual(readChoices(get), { level: "off", unused: true, settings: false });
  });
});

describe("problems panel: fix on the line", () => {
  it("a text problem a fix or new translation can clear carries its fix target; missing, unused and notes do not", () => {
    const entries = panelEntries(doc(), choices("everything"), FOLDER, t);
    const placeholder = entries.find((e) => e.rule === "placeholder_changed");
    assert.ok(placeholder?.fix, "placeholder problems are fixable on the line");
    assert.equal(placeholder!.fix!.project, "demo", "the tool takes the registered name, not the folder");
    assert.equal(placeholder!.fix!.problemId, placeholder!.code);
    assert.equal(placeholder!.fix!.resource, "lib/l10n/app_de.arb");
    for (const e of entries.filter((x) => x.rule === "unused_text" || x.code.includes("."))) {
      assert.equal(e.fix, undefined, e.code);
    }
  });

  it("the controller finds the fix by line and message, and forgets it with the entries", () => {
    const files: Map<string, PanelEntry[]>[] = [];
    const controller = new PanelController({ replace: (m) => files.push(m), clear: () => files.push(new Map()) }, () => ON, t);
    controller.onResult({ kind: "project", ok: true, at: "t", data: doc() } as unknown as CheckResult, FOLDER);
    const entry = panelEntries(doc(), ON, FOLDER, t).find((e) => e.fix)!;
    assert.equal(controller.fixAt(entry.line, entry.message)?.key, entry.fix!.key);
    controller.folderChanged(path.join(FOLDER, "other"));
    assert.equal(controller.fixAt(entry.line, entry.message), null);
  });
});


describe("problems panel: age of held entries", () => {
  const NOW = Date.parse("2026-12-21T20:00:00Z");
  const minutesAgo = (n: number): string => new Date(NOW - n * 60_000).toISOString();

  it("says the age in one plain unit, singular and plural", () => {
    assert.equal(ageWords(minutesAgo(0), NOW, t), "less than a minute");
    assert.equal(ageWords(minutesAgo(1), NOW, t), "1 minute");
    assert.equal(ageWords(minutesAgo(12), NOW, t), "12 minutes");
    assert.equal(ageWords(minutesAgo(60), NOW, t), "1 hour");
    assert.equal(ageWords(minutesAgo(180), NOW, t), "3 hours");
    assert.equal(ageWords(minutesAgo(24 * 60), NOW, t), "1 day");
    assert.equal(ageWords(minutesAgo(3 * 24 * 60), NOW, t), "3 days");
    // A clock that is behind the check never prints a negative age.
    assert.equal(ageWords(minutesAgo(-5), NOW, t), "less than a minute");
    assert.equal(ageWords("x", NOW, t), null);
  });

  it("the note names the check time and age, sits on the English file, and opens the Problems screen", () => {
    const entry = heldEntry(doc(), minutesAgo(12), NOW, FOLDER, t)!;
    assert.equal(entry.rule, "problems_from_earlier_check");
    assert.equal(entry.severity, "information");
    assert.match(entry.message, /^\[problems_from_earlier_check\] These problems are from the check at .+, 12 minutes ago\./);
    assert.match(entry.message, /Try Again/);
    assert.equal(entry.target.command, PAGE_LINK);
    assert.equal(entry.file, doc().source!.files![0].resource);
  });

  it("an unreadable check time still gets a note, without an age", () => {
    const entry = heldEntry(doc(), "x", NOW, FOLDER, t)!;
    assert.match(entry.message, /from an earlier check\./);
    assert.ok(!/NaN/.test(entry.message));
  });

  it("a fresh ok result carries no note; a failure keeping its rows does, and each failure redraws it", () => {
    const calls: string[][] = [];
    const sink = { replace: (files: Map<string, PanelEntry[]>) => { calls.push([...files.values()].flat().map((e) => e.code)); }, clear: () => { calls.push([]); } };
    let clock = NOW;
    const c = new PanelController(sink, () => ON, t, () => clock);
    c.onResult({ kind: "project", at: minutesAgo(5), ok: true, data: doc(), lastGood: null }, FOLDER);
    assert.ok(!calls.at(-1)!.includes("saropa.held"));
    const failure: CheckResult = { kind: "project", at: "y", ok: false, data: null, lastGood: { at: minutesAgo(5), data: doc() }, error: { line: "boom" } };
    c.onResult(failure, FOLDER);
    assert.ok(calls.at(-1)!.includes("saropa.held"));
    const count = calls.length;
    clock += 10 * 60_000;
    c.onResult(failure, FOLDER);
    assert.equal(calls.length, count + 1, "the age moves, so the next failure redraws");
    // The next good check removes the note.
    c.onResult({ kind: "project", at: minutesAgo(-1), ok: true, data: doc(), lastGood: null }, FOLDER);
    assert.ok(!calls.at(-1)!.includes("saropa.held"));
  });

  it("links the screen a rollup entry points to, and only a page target", () => {
    // The "Open the Problems screen" pointer must be clickable: the rule name carries the page command.
    const uri = pageLinkUri({ command: PAGE_LINK, args: { page: "problems", project: "demo" } })!;
    assert.ok(uri.startsWith(`command:${PAGE_LINK}?`));
    assert.deepEqual(JSON.parse(decodeURIComponent(uri.split("?")[1])), [{ page: "problems", project: "demo" }]);
    // A finding entry sits on its own line, so it points nowhere else.
    assert.equal(pageLinkUri({ command: FINDING_LINK, args: { project: "demo", key: "k" } }), null);
  });
});

describe("Problems panel: off unless turned on", () => {
  it("a new install lists nothing, and turning the setting on brings the entries back", () => {
    assert.equal(DEFAULT_CHOICES.level, "off");
    assert.equal(panelEntries(doc(), DEFAULT_CHOICES, FOLDER, t).length, 0);
    assert.ok(panelEntries(doc(), ON, FOLDER, t).length > 0);
    // The contributed default agrees with catalog row A23: VS Code hands out this value when nothing was saved.
    const pkg = JSON.parse(fs.readFileSync(path.join(__dirname, "..", "..", "..", "package.json"), "utf8"));
    const sections = ([] as { properties: Record<string, { default: unknown }> }[]).concat(pkg.contributes.configuration);
    assert.equal(sections.map((x) => x.properties["saropaTranslate.problemsPanel.level"]).find(Boolean)!.default, "warnings");
  });
});
