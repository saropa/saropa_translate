/*
 * The Saropa Suite integration (WS26 tasks 1 to 4), against fakes only: a memory journal, fake check
 * results, a fake daemon status, and fake sibling exports. No process starts, no file is written
 * outside memory, nothing reaches a network.
 */
import * as assert from "node:assert/strict";
import * as fs from "fs";
import * as path from "path";
import { describe, it } from "node:test";

import { runProject } from "../../src/checks/kinds/project";
import { CheckContext, CheckKind, CheckResult, ProjectCheck } from "../../src/checks/types";
import { DEEP_LINKS, isTab, parseFinding, parsePage, parseProject, parseRun, parseUriTab, resolveProject } from "../../src/deepLinks";
import { Envelope, EnvelopeFs, FINDING_COMMAND, buildEnvelope, envelopeFile, hubLine, readLintsStrings, relativeFile, writeEnvelope,
  TRANSLATE_FILE } from "../../src/envelope";
import { buildGroups, buildRows, parseFocus } from "../../src/screens/tabs/problemsModel";
import { RunState } from "../../src/screens/protocol";
import { ReviewCheck } from "../../src/screens/tabs/reviewModel";
import { captureProvider, headerLine, missingKeysInLog, usableCapture } from "../../src/siblings/capture";
import { editedBy, newestEditor, usableChats } from "../../src/siblings/chats";
import { BOARD_GROUP_ID, boardGroup, boardItems, usableWorkspace } from "../../src/siblings/workspace";
import { KnownProject, SUITE_API_VERSION, SuiteDeps, createSuiteApi, findingsOf, knownProjects, localeOfFile, registeredProjects,
  toStatus } from "../../src/suiteApi";
import { DayJournal, JOURNAL_SCHEMA, KEEP_DAYS, OPEN_COMMAND, SUITE_TOOL, dailySummary, dayKey, levelCounts } from "../../src/suiteDays";
import { JobRow, StatusDoc } from "../../src/types";
import { EXTENSION, t } from "./helpers";
import { fixture } from "./problemsFixtures";

const FOLDER = path.resolve("my_app");
const OTHER = path.resolve("other_app");
const DAY = "2026-11-30";
const NOON = new Date(2026, 10, 30, 12, 0, 0);
const MANIFEST = JSON.parse(fs.readFileSync(path.join(EXTENSION, "package.json"), "utf8"));

/** A fresh copy of the main project check fixture. */
function check(): ProjectCheck {
  return fixture<ProjectCheck>("project-check.ok.json");
}

/** A memory store for the journal. */
function memory(body: string | null = null) {
  const io = { body, writes: 0, read: () => io.body, write: (b: string) => { io.body = b; io.writes += 1; } };
  return io;
}

/** A finished run. */
function run(phase: RunState["phase"], id = "r1", tab: RunState["tab"] = "translate"): RunState {
  return { id, tab, label: "Translate de", phase, startedAt: "2026-11-30T10:00:00.000Z", endedAt: "2026-11-30T10:30:00.000Z",
    summary: phase === "failed" ? "Ollama stopped." : undefined };
}

/** A levels list as the review check holds it. */
function review(): ReviewCheck {
  return { attention: { project: "my_app", total: 0, items: [] }, approval: { approved: true, name: "my_app" }, exportFolder: null,
    levels: { counts: { blind_approved: 2, native_approved: 3, outdated: 4 }, strings: [] } };
}

/** A daemon status with the given jobs. */
function status(jobs: Partial<JobRow>[] = []): StatusDoc {
  return {
    schema: "jobs.v1", generated_at: "2026-11-30T12:00:00Z",
    daemon: { state: "translating", reason: null, reason_params: {}, current: { job_id: "j1", project: "my_app", locale: "de" },
      model: "qwen", vram_bytes: 1, last_error: null },
    jobs: jobs.map((j) => ({ job_id: "j1", project: "my_app", locales: ["de"], state: "running", done: 1, failed: 0, total: 10, ...j })),
    alerts: [],
  };
}

describe("suite day journal and daily summary (WS26 task 1)", () => {
  it("a day with no data gives undefined; a checked day gives the Suite shape", () => {
    const journal = new DayJournal(memory(), () => NOON);
    assert.equal(dailySummary(DAY, journal.get(DAY), t), undefined);
    journal.recordCheck(FOLDER, check(), NOON);
    const s = dailySummary(DAY, journal.get(DAY), t)!;
    assert.equal(s.tool, SUITE_TOOL);
    assert.equal(s.date, DAY);
    assert.equal(s.openCommand, OPEN_COMMAND);
    assert.deepEqual(Object.keys(s.counts).sort(), ["approved", "failed", "gpuMinutes", "jobsDone", "missing", "outdated", "strings",
      "translated"].sort());
    assert.equal(s.counts.strings, 1380);
    assert.equal(s.counts.failed, 9);
    assert.equal(s.counts.missing, 48);
    assert.match(s.headline, /my_app: 9 texts translated wrongly and 48 not translated yet in 8 languages\./);
    // Trouble: broken texts per language, worst first, each a page deep link with the project and language.
    assert.ok(s.trouble.length > 0);
    assert.match(s.trouble[0].label, /my_app: 7 texts translated wrongly in German/);
    assert.deepEqual(s.trouble[0].args, { page: "problems", project: FOLDER, locale: "de" });
    assert.equal(s.trouble[0].command, "saropaTranslate.openPage");
  });

  it("runs, jobs and reviews are counted once; failures become trouble; stopped runs are neither", () => {
    const journal = new DayJournal(memory(), () => NOON);
    journal.recordCheck(FOLDER, check(), NOON);
    journal.recordReview(FOLDER, review(), NOON);
    journal.recordRun(run("running"));
    journal.recordRun(run("done"));
    journal.recordRun(run("done"));
    journal.recordRun(run("failed", "r2"));
    journal.recordRun(run("stopped", "r3"));
    const job = status([{ job_id: "j9", state: "done", updated_at: "2026-11-30T11:10:00Z" }]).jobs[0];
    journal.recordJob(job, t, "2026-11-30T11:00:00Z", NOON);
    journal.recordJob(job, t, "2026-11-30T11:00:00Z", NOON);
    journal.recordJob({ ...job, job_id: "j10", state: "failed", failed: 3 }, t, undefined, NOON);
    const s = dailySummary(DAY, journal.get(DAY), t)!;
    assert.equal(s.counts.jobsDone, 2);
    assert.equal(s.counts.approved, 5);
    assert.equal(s.counts.outdated, 4);
    // Three 30-minute translate runs (done, failed, stopped) and one 10-minute job.
    assert.equal(s.counts.gpuMinutes, 100);
    assert.match(s.headline, / 2 runs failed\.$/);
    const labels = s.trouble.map((x) => x.label);
    assert.ok(labels.includes("Run failed: Translate de"));
    assert.ok(labels.some((l) => l.startsWith("Job failed: my_app (de)")));
    assert.ok(s.trouble.length <= 10);
  });

  it("only today carries the setup gap, and a day with only a gap still has a summary", () => {
    assert.equal(dailySummary(DAY, undefined, t, { setupGap: null }), undefined);
    const s = dailySummary(DAY, undefined, t, { setupGap: "Python is needed." })!;
    assert.equal(s.trouble[0].label, "Setup needs attention: Python is needed.");
    assert.deepEqual(s.trouble[0].args, { page: "translate" }, "W9: the project overview is the Translate home");
  });

  it("a failed or file-less check is not a day's line; a review alone is not either", () => {
    const journal = new DayJournal(memory(), () => NOON);
    journal.recordCheck(FOLDER, fixture<ProjectCheck>("project-check.no-files.json"), NOON);
    journal.recordReview(FOLDER, review(), NOON);
    assert.equal(dailySummary(DAY, journal.get(DAY), t), undefined);
  });

  it("the file keeps KEEP_DAYS days, and a damaged or foreign file starts empty", () => {
    const io = memory();
    const journal = new DayJournal(io, () => NOON);
    for (let d = 0; d < KEEP_DAYS + 5; d += 1) {
      journal.recordCheck(FOLDER, check(), new Date(2026, 0, 1 + d, 12));
    }
    const saved = JSON.parse(io.body!);
    assert.equal(saved.schema, JOURNAL_SCHEMA);
    assert.equal(Object.keys(saved.days).length, KEEP_DAYS);
    assert.equal(new DayJournal(memory("{not json"), () => NOON).get(DAY), undefined);
    assert.equal(new DayJournal(memory(JSON.stringify({ schema: "other", days: { [DAY]: {} } })), () => NOON).get(DAY), undefined);
    // A reload reads what was saved.
    assert.ok(new DayJournal(memory(io.body), () => NOON).get(dayKey(new Date(2026, 0, 1 + KEEP_DAYS + 4, 12))));
  });

  it("levels counts: every approval level adds up; outdated is its own count", () => {
    assert.deepEqual(levelCounts({ counts: { blind_approved: 1, native_approved: 2, outdated: 3, missing: 9 } }), { approved: 3, outdated: 3 });
    assert.deepEqual(levelCounts({ counts: {}, strings: [{ sourceChanged: true }, { sourceChanged: false }] }), { approved: 0, outdated: 1 });
  });
});

/** Fake API deps over a memory of check results. */
function deps(results: Partial<Record<string, CheckResult>> = {}, over: Partial<SuiteDeps> = {}): SuiteDeps {
  const journal = new DayJournal(memory(), () => NOON);
  return {
    t, now: () => NOON, status: async () => status([{ state: "running" }, { job_id: "j2", state: "queued" }]),
    projects: () => [{ name: "my_app", folder: FOLDER, registered: true }, { name: "other_app", folder: OTHER, registered: false }],
    check: <T>(folder: string, kind: CheckKind) => (results[`${folder}|${kind}`] as CheckResult<T> | undefined) ?? null,
    journal, setupGap: () => null, editedBy: async () => null, onStatus: () => ({ dispose: () => undefined }),
    ...over,
  };
}

function result<T>(kind: CheckKind, data: T): CheckResult<T> {
  return { kind, at: "2026-11-30T11:00:00.000Z", ok: true, data, lastGood: null };
}

describe("SaropaTranslateApi (WS26 task 1)", () => {
  const results = { [`${FOLDER}|project`]: result("project", check()), [`${FOLDER}|review`]: result("review", review()) };

  it("apiVersion 1 and only read members", () => {
    const api = createSuiteApi(deps(results));
    assert.equal(api.apiVersion, 1);
    assert.equal(SUITE_API_VERSION, 1);
    assert.deepEqual(Object.keys(api).sort(), ["apiVersion", "coverageForFile", "getDailySummary", "getFindings", "getProjectSummary",
      "getStatus", "listProjects", "onDidChangeStatus"]);
  });

  it("getDailySummary: undefined without data or with a malformed date; the journal's day otherwise", async () => {
    const d = deps(results);
    const api = createSuiteApi(d);
    assert.equal(await api.getDailySummary(DAY), undefined);
    assert.equal(await api.getDailySummary("yesterday"), undefined);
    d.journal.recordCheck(FOLDER, check(), NOON);
    assert.equal((await api.getDailySummary(DAY))?.counts.strings, 1380);
    // Today adds the setup gap; another day never does.
    const gap = createSuiteApi(deps(results, { setupGap: () => "Python is needed." }));
    assert.equal((await gap.getDailySummary(DAY))?.trouble[0].label, "Setup needs attention: Python is needed.");
    assert.equal(await gap.getDailySummary("2026-11-29"), undefined);
  });

  it("getStatus copies jobs.v1 field by field (no token, queue counted) and is offline on failure", async () => {
    const s = await createSuiteApi(deps(results)).getStatus();
    assert.equal(s.state, "translating");
    assert.equal(s.queue, 2);
    assert.deepEqual(s.current, { project: "my_app", locale: "de" });
    assert.ok(!JSON.stringify(s).includes("token"));
    const off = await createSuiteApi(deps(results, { status: async () => { throw new Error("down"); } })).getStatus();
    assert.equal(off.state, "offline");
    assert.deepEqual(toStatus(null).jobs, []);
  });

  it("listProjects and getProjectSummary read the cached checks; an unknown folder is undefined", async () => {
    const api = createSuiteApi(deps(results));
    const list = await api.listProjects();
    assert.equal(list.length, 2);
    assert.equal(list[0].texts, 1380);
    assert.equal(list[0].languages.length, 8);
    assert.equal(list[1].checkedAt, null);
    const one = (await api.getProjectSummary(FOLDER))!;
    assert.equal(one.approved, 5);
    assert.equal(one.outdated, 4);
    assert.equal(typeof one.releaseReady, "boolean");
    assert.equal(await api.getProjectSummary(path.join(FOLDER, "lib")), undefined);
    assert.equal(await api.getProjectSummary(path.resolve("nowhere")), undefined);
  });

  it("getFindings filters, caps, and names the editing session for broken findings only (Chats asked once per file)", async () => {
    const asked: string[] = [];
    const api = createSuiteApi(deps(results, { editedBy: async (file) => {
      asked.push(file);
      return { id: "abc", title: "Fix German", last: null, resume: "claude --resume abc" };
    } }));
    const broken = await api.getFindings(FOLDER, { severity: ["broken"] });
    assert.equal(broken.length, 9);
    assert.ok(broken.every((f) => f.editedBy?.id === "abc" && f.command === "saropaTranslate.openFinding"));
    assert.deepEqual(asked.sort(), [path.join(FOLDER, "lib", "l10n", "app_de.arb"), path.join(FOLDER, "lib", "l10n", "app_fr.arb"),
      path.join(FOLDER, "lib", "l10n", "app_ja.arb")]);
    const de = await api.getFindings(FOLDER, { locale: "de", limit: 3 });
    assert.equal(de.length, 3);
    assert.equal((await api.getFindings(FOLDER, { severity: ["warning"] }))[0].editedBy, undefined);
    assert.deepEqual(await api.getFindings(OTHER), []);
  });

  it("coverageForFile: the source file lists every language; a language file its own; others undefined", async () => {
    const api = createSuiteApi(deps(results));
    const src = (await api.coverageForFile(path.join(FOLDER, "lib", "l10n", "app_en.arb")))!;
    assert.equal(src.isSource, true);
    assert.equal(src.languages.length, 8);
    const de = (await api.coverageForFile(path.join(FOLDER, "lib", "l10n", "app_de.arb")))!;
    assert.equal(de.locale, "de");
    assert.deepEqual(de.languages.map((l) => l.locale), ["de"]);
    assert.equal(await api.coverageForFile(path.join(FOLDER, "lib", "main.dart")), undefined);
    assert.equal(await api.coverageForFile(path.resolve("elsewhere", "app_de.arb")), undefined);
  });

  it("localeOfFile picks the longest tag set off by separators or a folder", () => {
    assert.equal(localeOfFile("lib/l10n/app_pt_BR.arb", ["pt", "pt-BR"]), "pt-BR");
    assert.equal(localeOfFile("locales/de/common.json", ["de", "fr"]), "de");
    assert.equal(localeOfFile("package.nls.ja.json", ["ja"]), "ja");
    assert.equal(localeOfFile("lib/l10n/debug.arb", ["de"]), null);
  });

  it("registry and open folders make one list, each folder once", () => {
    const reg = registeredProjects("D", (f) => f.endsWith("registry.json") ? JSON.stringify({ projects: { a: { path: FOLDER }, b: {} } }) : null);
    assert.deepEqual(reg, [{ name: "a", folder: FOLDER, registered: true }]);
    assert.deepEqual(registeredProjects("D", () => "{bad"), []);
    const all: KnownProject[] = knownProjects(reg, [{ name: "my_app", folder: FOLDER }, { name: "x", folder: OTHER }]);
    assert.deepEqual(all.map((p) => [p.name, p.registered]), [["a", true], ["x", false]]);
  });
});

describe("deep-link commands (WS26 task 2)", () => {
  it("the ids are in the manifest; argument commands are hidden from the palette; openPage stays visible", () => {
    const ids = MANIFEST.contributes.commands.map((c: { command: string }) => c.command);
    for (const id of Object.values(DEEP_LINKS)) {
      assert.ok(ids.includes(id), id);
    }
    const hidden = MANIFEST.contributes.menus.commandPalette.filter((m: { when: string }) => m.when === "false").map((m: { command: string }) => m.command);
    for (const id of [DEEP_LINKS.openFinding, DEEP_LINKS.openProject, DEEP_LINKS.prepareRun]) {
      assert.ok(hidden.includes(id), id);
    }
    assert.ok(!hidden.includes(DEEP_LINKS.openPage));
    assert.equal(MANIFEST.contributes.configuration.properties["saropaTranslate.writeEnvelope"].default, true);
  });

  it("arguments are checked: short strings only, well-formed tags, a problem id of the contract shape", () => {
    assert.deepEqual(parseFinding({ project: "my_app", key: "k", locale: "pt-BR", problemId: "p-0123456789abcdef" }),
      { project: "my_app", key: "k", locale: "pt-BR", problemId: "p-0123456789abcdef" });
    assert.deepEqual(parseFinding({ project: "my_app", key: "k", locale: "../x", problemId: "evil" }),
      { project: "my_app", key: "k", locale: undefined, problemId: undefined });
    assert.equal(parseFinding({ project: "my_app" }), null);
    assert.equal(parseFinding("my_app"), null);
    assert.equal(parseFinding({ project: "x".repeat(2000), key: "k" }), null);
    assert.deepEqual(parseProject({ folder: FOLDER }), { folder: FOLDER });
    assert.deepEqual(parseProject(FOLDER), { folder: FOLDER });
    assert.equal(parseProject({}), null);
    assert.equal(parsePage("problems"), null);
    assert.deepEqual(parsePage({ page: "problems", project: FOLDER, locale: "de" }), { page: "problems", project: FOLDER, locale: "de" });
    assert.ok(isTab("translate"));
    // Setup > Projects became a real tab (the one central list of projects), so a deep link may open it; the
    // check that a page name outside TAB_IDS is refused now uses names that are no tab at all.
    assert.ok(isTab("projects"));
    assert.ok(!isTab("dashboard"));
    assert.ok(!isTab("../problems"));
  });

  it("prepareRun keeps only well-formed languages and carries no start flag", () => {
    const link = parseRun({ folder: FOLDER, locales: ["de", "fr", 3, "x y"], start: true })!;
    assert.deepEqual(link, { folder: FOLDER, locales: ["de", "fr"] });
  });

  it("a project resolves by path, folder name or registered name, only among open folders", () => {
    const open = [FOLDER, OTHER];
    assert.equal(resolveProject(FOLDER, open, () => null), FOLDER);
    assert.equal(resolveProject("OTHER_APP", open, () => null), OTHER);
    assert.equal(resolveProject("Contacts", open, (f) => (f === OTHER ? "contacts" : null)), OTHER);
    assert.equal(resolveProject(path.resolve("closed"), open, () => null), null);
  });

  it("an openFinding focus reaches the Problems tab's parser unchanged", () => {
    assert.deepEqual(parseFocus({ key: "appTitleCount", locale: "de", problemId: "p-d68b22b2b420118f" }),
      { key: "appTitleCount", locale: "de", problemId: "p-d68b22b2b420118f" });
  });
});

/** A memory file system for the envelope writer. */
function memFs(files: Record<string, string> = {}): EnvelopeFs & { files: Record<string, string>; writes: number } {
  const m = {
    files, writes: 0,
    read: (f: string) => (f in m.files ? m.files[f] : null),
    write: (f: string, b: string) => { m.files[f] = b; m.writes += 1; },
    mkdir: () => undefined,
    rename: (a: string, b: string) => { m.files[b] = m.files[a]; delete m.files[a]; },
  };
  return m;
}

describe("Saropa Diagnostic Envelope (WS26 task 3)", () => {
  const options = { version: "0.1.0", now: new Date("2026-11-30T12:00:00Z"), t };

  it("one error per broken text, source translate, category i18n, workspace-relative, the openFinding fix", () => {
    const env = buildEnvelope(check(), options);
    assert.equal(env.schemaVersion, 1);
    assert.equal(env.producer.name, "saropa-translate");
    assert.equal(env.diagnostics.length, 9);
    const d = env.diagnostics[0];
    assert.equal(d.source, "translate");
    assert.equal(d.category, "i18n");
    assert.equal(d.severity, "error");
    // The hub's own line for the row (project-check.v1 "Key lines"), not a text search of the file.
    assert.deepEqual(d.location, { file: "lib/l10n/app_de.arb", line: 2 });
    assert.equal(d.fix?.command, FINDING_COMMAND);
    assert.deepEqual(d.fix?.args, [{ project: "my_app", key: "appTitleCount", locale: "de", problemId: "p-d68b22b2b420118f" }]);
    assert.match(d.title, /^Placeholder changed in German: appTitleCount$/);
    // No absolute path anywhere: the fixture's project folder is a drive path.
    assert.ok(!JSON.stringify(env).includes("D:\\\\src"));
  });

  it("names the Chats session that edited the file", () => {
    const editors = new Map([["lib/l10n/app_de.arb", { id: "abc", title: "Fix German", last: null, resume: "claude --resume abc" }]]);
    const env = buildEnvelope(check(), { ...options, editors });
    assert.match(env.diagnostics[0].detail!, /Last edited in the Claude Code session "Fix German" \(claude --resume abc\)\./);
  });

  it("writes only when something changed, never a first empty file, atomically", () => {
    const fsx = memFs();
    const file = envelopeFile(FOLDER, TRANSLATE_FILE);
    const empty: Envelope = { ...buildEnvelope(check(), options), diagnostics: [] };
    assert.equal(writeEnvelope(FOLDER, empty, fsx), false);
    assert.equal(writeEnvelope(FOLDER, buildEnvelope(check(), options), fsx), true);
    assert.deepEqual(Object.keys(fsx.files), [file]);
    // The same diagnostics at a later time: not written again.
    assert.equal(writeEnvelope(FOLDER, buildEnvelope(check(), { ...options, now: new Date() }), fsx), false);
    // Fixed since: the file is emptied so siblings drop the old rows.
    assert.equal(writeEnvelope(FOLDER, empty, fsx), true);
    assert.deepEqual(JSON.parse(fsx.files[file]).diagnostics, []);
  });

  it("an older tool's check (no file or line) still gives the file; a null or bad line gives none", () => {
    const doc = check();
    const first = doc.problems.find((p) => p.severity === "broken")!;
    for (const line of [undefined, null, 0, 2.5, "3"]) {
      const row = { ...first, line: line as number | null | undefined };
      // Older documents have no `file` either: `resource` names the file.
      delete row.file;
      const env = buildEnvelope({ ...doc, problems: [row] }, options);
      assert.deepEqual(JSON.parse(JSON.stringify(env.diagnostics[0].location)), { file: "lib/l10n/app_de.arb" });
    }
    assert.equal(hubLine({ line: 12 }), 12);
    assert.equal(hubLine({}), undefined);
  });

  it("relative paths only", () => {
    assert.equal(relativeFile("lib\\l10n\\app_de.arb"), "lib/l10n/app_de.arb");
    assert.equal(relativeFile("C:\\Users\\x\\app.arb"), undefined);
    assert.equal(relativeFile("/home/x/app.arb"), undefined);
    assert.equal(relativeFile("../app.arb"), undefined);
  });

  it("reads Lints' hardcoded strings, tolerantly: other rules, sources, absolute paths and newer versions are skipped", () => {
    const lints = {
      schemaVersion: 1, producer: { name: "saropa_lints", version: "1" }, generatedAt: "x", extra: true,
      diagnostics: [
        { id: "a", source: "lints", ruleId: "avoid_hardcoded_strings_in_ui", severity: "warning", category: "other", title: "Hardcoded 'Hi'",
          location: { file: "lib/home.dart", line: 12 }, unknown: 1 },
        { id: "b", source: "lints", ruleId: "avoid_print", title: "print", location: { file: "lib/a.dart" } },
        { id: "c", source: "advisor", ruleId: "avoid_hardcoded_strings_in_ui", title: "x", location: { file: "lib/a.dart" } },
        { id: "d", source: "lints", ruleId: "avoid_hardcoded_app_name", title: "App name", location: { file: "C:\\Users\\me\\a.dart" } },
        { id: "e", source: "lints", ruleId: "avoid_hardcoded_locale_strings", title: "Locale", location: { file: "lib/b.dart" } },
        { id: "f", source: "lints", ruleId: "prefer_intl_name", category: "i18n", title: "Code", location: { file: "lib/c.dart" } },
        { id: "g", source: "lints", ruleId: "avoid_hardcoded_strings_in_tooltip", category: "i18n", title: "Tip", location: { file: "lib/d.dart", line: 3 } },
      ],
    };
    const rows = readLintsStrings(JSON.stringify(lints));
    assert.deepEqual(rows.map((r) => [r.file, r.line, r.ruleId]), [["lib/home.dart", 12, "avoid_hardcoded_strings_in_ui"],
      ["lib/b.dart", null, "avoid_hardcoded_locale_strings"], ["lib/d.dart", 3, "avoid_hardcoded_strings_in_tooltip"]]);
    assert.match(rows[0].id, /^l-[0-9a-f]{16}$/);
    assert.deepEqual(readLintsStrings(JSON.stringify({ ...lints, schemaVersion: 2 })), []);
    assert.deepEqual(readLintsStrings("{half"), []);
    assert.deepEqual(readLintsStrings(null), []);
  });

  it("the project check adds Lints' strings, and Problems shows them as their own warning group", async () => {
    const lints = JSON.stringify({ schemaVersion: 1, diagnostics: [{ id: "a", source: "lints", ruleId: "avoid_hardcoded_strings_in_ui",
      title: "Hardcoded 'Hi'", location: { file: "lib/home.dart", line: 12 } }] });
    const ctx = {
      project: { name: "my_app", folder: FOLDER }, repo: "T", data: "D", python: ["py"], exists: () => true, progress: () => undefined,
      previous: null, exec: async () => { throw new Error("no"); },
      cli: async () => ({ code: 0, stdout: "", stderr: "", json: check(), reason: "exit" as const }),
    } as CheckContext;
    const read: string[] = [];
    const doc = await runProject(ctx, (f) => { read.push(f); return lints; });
    assert.deepEqual(read, [envelopeFile(FOLDER, "lints.json")]);
    assert.equal(doc.not_in_catalog?.length, 1);
    // Without Lints the contract's shape is unchanged.
    assert.equal("not_in_catalog" in await runProject(ctx, () => null), false);
    const rows = buildRows(doc, null, (file, line) => `${file}#${line ?? ""}`, false).filter((r) => r.kind === "not_in_catalog");
    assert.equal(rows.length, 1);
    assert.equal(rows[0].severity, "warning");
    assert.deepEqual(rows[0].actions, ["where"]);
    assert.deepEqual(rows[0].where, [{ label: "lib/home.dart:12", ref: "lib/home.dart#12" }]);
    assert.ok(buildGroups(doc).some((g) => g.kind === "not_in_catalog" && g.count === 1));
    const findings = findingsOf(doc).filter((f) => f.kind === "not_in_catalog");
    assert.equal(findings.length, 1);
  });

  it("the Problems screen has words for the new kind", () => {
    const strings = JSON.parse(fs.readFileSync(path.join(EXTENSION, "..", "dashboard", "strings", "problems.en.json"), "utf8"));
    assert.ok(strings["problems.kind.not_in_catalog"]);
    assert.ok(strings["problems.meaning.not_in_catalog"]);
  });
});

describe("siblings (WS26 task 4)", () => {
  it("Capture: version 2 or later with registerIntegrationProvider only", () => {
    assert.equal(usableCapture(undefined), null);
    assert.equal(usableCapture({ apiVersion: 1, registerIntegrationProvider: () => ({ dispose() {} }) }), null);
    assert.ok(usableCapture({ apiVersion: 2, registerIntegrationProvider: () => ({ dispose() {} }) }));
    // Version 3 only adds to version 2.
    assert.ok(usableCapture({ apiVersion: 3, registerIntegrationProvider: () => ({ dispose() {} }) }));
  });

  it("Capture: missing-translation lines become keys with counts and languages", () => {
    const log = [
      "I/flutter: [Easy Localization] [WARNING] Localization key [home.title] not found",
      "plain line",
      "I/flutter: [Easy Localization] [WARNING] Localization key [home.title] not found",
      'Missing message: "appTitleCount" for locale: "de"',
      "i18next::translator: missingKey fr translation settings.save settings.save",
      "No translation found for key 'menu.open'",
    ].join("\n");
    assert.deepEqual(missingKeysInLog(log).map((m) => [m.key, m.locale, m.count, m.line]), [
      ["home.title", null, 2, 1], ["appTitleCount", "de", 1, 4], ["settings.save", "fr", 1, 5], ["menu.open", null, 1, 6]]);
    assert.deepEqual(missingKeysInLog("nothing here"), []);
  });

  it("Capture: header at start, meta and sidecar at end, nothing for an unchecked folder", async () => {
    const provider = captureProvider({
      t, check: (f) => (f === FOLDER ? { data: check(), at: "2026-11-30T11:00:00Z" } : null),
      readLog: async () => 'Missing message: "appTitleCount" for locale: "de"',
    });
    const ctx = { workspaceFolder: { uri: { fsPath: FOLDER } }, logUri: { fsPath: "log.txt" }, baseFileName: "run1" };
    assert.equal(provider.isEnabled(ctx), true);
    assert.equal(provider.isEnabled({ workspaceFolder: { uri: { fsPath: OTHER } } }), false);
    const start = provider.onSessionStartSync(ctx)!;
    assert.equal(start[0].kind, "header");
    assert.match((start[0] as { lines: string[] }).lines[0], /^Saropa Translate: \d+(\.\d)?% of texts clean in 8 languages \(9 translated wrongly, 48 not translated yet\)/);
    const end = (await provider.onSessionEnd(ctx))!;
    assert.deepEqual(end.map((c) => c.kind), ["meta", "sidecar"]);
    const meta = end[0] as { payload: { missing: { args: unknown; command: string }[] } };
    assert.equal(meta.payload.missing[0].command, "saropaTranslate.openFinding");
    assert.deepEqual(meta.payload.missing[0].args, { project: "my_app", key: "appTitleCount", locale: "de" });
    assert.equal((end[1] as { filename: string }).filename, "run1.translate.json");
    assert.equal(await provider.onSessionEnd({ ...ctx, workspaceFolder: { uri: { fsPath: OTHER } } }), undefined);
    assert.equal(headerLine(fixture<ProjectCheck>("project-check.failed.json"), null, t), null);
  });

  it("Workspace: version 1 addBoardGroup only; items worst first, at most 20, plain text", async () => {
    assert.equal(usableWorkspace({ apiVersion: 2, addBoardGroup() {} }), null);
    assert.ok(usableWorkspace({ apiVersion: 1, addBoardGroup() {} }));
    const api = createSuiteApi(deps({ [`${FOLDER}|project`]: result("project", check()) }));
    const items = boardItems(await api.listProjects(), t);
    assert.ok(items.length > 0 && items.length <= 20);
    assert.equal(items[0].title, "my_app: German");
    assert.match(items[0].detail!, /^7 translated wrongly, \d+ not translated yet, of 1380 texts$/);
    assert.ok(items.every((i) => !("url" in i)));
    const group = boardGroup(async () => { throw new Error("x"); }, t);
    assert.equal(group.id, BOARD_GROUP_ID);
    assert.deepEqual(await group.items(), []);
  });

  it("Chats: version 1 only; the newest editing session; nothing while indexing, on failure or on timeout", async () => {
    assert.equal(usableChats({ apiVersion: 2, chatsForFile() {} }), null);
    const answer = { indexing: false, total: 3, edited: 2, items: [
      { id: "old", title: "Old", edited: true, last: 1 }, { id: "new", title: "New", edited: true, last: 5 },
      { id: "read", title: "Read", edited: false, last: 9 }, { id: "bad id; rm", title: "x", edited: true, last: 10 }] };
    assert.deepEqual(newestEditor(answer), { id: "new", title: "New", last: new Date(5).toISOString(), resume: "claude --resume new" });
    assert.equal(newestEditor({ ...answer, indexing: true }), null);
    const api = usableChats({ apiVersion: 1, chatsForFile: async () => answer })!;
    assert.equal((await editedBy(api, "f"))?.id, "new");
    assert.equal(await editedBy(usableChats({ apiVersion: 1, chatsForFile: async () => { throw new Error("x"); } }), "f"), null);
    assert.equal(await editedBy(usableChats({ apiVersion: 1, chatsForFile: () => new Promise(() => undefined) }), "f", 10), null);
    assert.equal(await editedBy(null, "f"), null);
  });
});

describe("browser-page links (vscode://saropa.saropa-translate/open?tab=ID)", () => {
  it("reads a plain tab id from the one address and nothing else", () => {
    assert.equal(parseUriTab("/open", "tab=problems"), "problems");
    assert.equal(parseUriTab("/open", "tab=../x"), null);
    assert.equal(parseUriTab("/other", "tab=problems"), null);
    assert.equal(parseUriTab("/open", ""), null);
  });
});

