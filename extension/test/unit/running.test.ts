/*
 * What Is Running (running.ts, owner report 2026-12-04): the window's checks and runs, the helper and its
 * jobs, the processes on this PC, and the top line that answers "is a model or translation running?".
 */
import * as assert from "node:assert/strict";
import { describe, it } from "node:test";

import { CheckKind } from "../../src/checks/types";
import { barCells, checkRows, helperRows, parseProcesses, percentOf, processRows, runRows, sidebarRuns, summaryLine, words } from "../../src/running";
import { RunState } from "../../src/screens/protocol";
import { StatusDoc } from "../../src/types";
import { t } from "./helpers";

const NOW = Date.parse("2026-12-04T14:41:00Z");
const f = { t, number: (n: number) => String(n), time: (iso: string) => iso.slice(11, 16), nowMs: NOW };

describe("the window's checks and runs", () => {
  it("lists a running check with its step, done of total, time spent and the tab that shows it", () => {
    const rows = checkRows({ kinds: ["prereq", "project"] as CheckKind[], isRunning: (k) => k === "project",
      progress: () => ({ label: "Reading files", done: 3, total: 7 }) as never, runningSince: () => "2026-12-04T14:40:00Z" }, "contacts", f);
    assert.equal(rows.length, 1);
    assert.equal(rows[0].label, "Checking: Reading files (3 of 7) · 1:00");
    assert.equal(rows[0].description, "contacts");
    // A check may save results in the tool's data folder, so it never claims to change nothing.
    assert.match(rows[0].detail!, /A check writes no translation files\./);
    assert.doesNotMatch(rows[0].detail!, /changes nothing/);
    assert.deepEqual(rows[0].open, { tab: "translate" }, "W9: the project check is shown by the Translate home");
    // The id stays the same while the label's time spent changes every second.
    assert.equal(rows[0].id, "check:project");
    assert.equal(rows[0].model, undefined);
  });

  it("lists running and paused runs, ended ones not; only a running translation counts as a model", () => {
    const run = (over: Partial<RunState>): RunState => ({ id: "r", tab: "translate", label: "Translate", phase: "running",
      startedAt: "2026-12-04T14:40:30Z", ...over });
    const rows = runRows([run({ pausable: true, done: 2, total: 10 }), run({ phase: "paused", priorMs: 5000 }), run({ phase: "done" }), null], "", f);
    assert.equal(rows.length, 2);
    assert.equal(rows[0].label, "Translate (2 of 10) · 0:30");
    assert.equal(rows[0].model, true);
    assert.equal(rows[1].label, "Paused: Translate · 0:05");
    assert.equal(rows[1].model, false);
    assert.equal(rows[0].id, "run:translate:r");
  });
});

describe("the sidebar's run rows (W4)", () => {
  const run = (over: Partial<RunState>): RunState => ({ id: "r", tab: "translate", label: "Translate", phase: "running",
    startedAt: "2026-12-04T14:40:30Z", ...over });
  const endMs = () => NOW + 60 * 60_000;
  const end = () => "9:40 PM";

  it("a running translation shows its task name, language and counts, and a pace line once measured", () => {
    const [row] = sidebarRuns([run({ label: "Translating Urdu", pausable: true, step: "Translating: German", done: 340, total: 1204,
      languages: 3, speed: { texts: 10, words: 212, ms: 60_000 } })], null, f, endMs, end);
    assert.deepEqual([row.label, row.description, row.pace], ["Translating Urdu", "German · 340 of 1204", "212 words a minute · ends about 9:40 PM"]);
    assert.deepEqual([row.source, row.phase, row.runId, row.tab, row.pausable, row.multiLanguage], ["window", "running", "r", "translate", true, true]);
    assert.match(row.tooltip, /Click to open the run\./);
    // Not measured yet: "Measuring speed...", never a guess (the page's run bar said the same before it moved here).
    assert.equal(sidebarRuns([run({ pausable: true, done: 0, total: 9 })], null, f, () => null, end)[0].pace, "Measuring speed...");
  });

  // Owner request: the run panel moved from the Translate home into the sidebar, so the run rows carry what it showed.
  it("a running translation carries the progress bar and percent, its start and elapsed times", () => {
    const [row] = sidebarRuns([run({ pausable: true, done: 340, total: 1000 })], null, f, endMs, end);
    assert.deepEqual(row.bar, { cells: "███░░░░░░░", percent: "34%" });
    // Started at 14:40:30, now 14:41:00: 30 seconds of work, on the clock the format gives.
    assert.equal(row.times, "Started 14:40 · Elapsed 0:30");
    // A resumed run counts its earlier working time too.
    assert.equal(sidebarRuns([run({ pausable: true, priorMs: 60 * 60_000 })], null, f, endMs, end)[0].times, "Started 14:40 · Elapsed 1:00:30");
    // No total yet (the model is loading): no bar, never an empty one that reads as "nothing done".
    assert.equal(sidebarRuns([run({ pausable: true })], null, f, endMs, end)[0].bar, undefined);
  });

  it("a pause under way hides the Pause icons and says Pausing instead of the speed; Keep Going while it waits for its language", () => {
    const measured = { pausable: true, languages: 3, step: "Translating: German", speed: { texts: 10, words: 212, ms: 60_000 } };
    const [pausing] = sidebarRuns([run({ ...measured, pausing: true })], null, f, endMs, end);
    assert.deepEqual([pausing.pace, pausing.pausing, pausing.multiLanguage], ["Pausing...", true, undefined]);
    const [waiting] = sidebarRuns([run({ ...measured, pauseAfterLanguage: true })], null, f, endMs, end);
    assert.deepEqual([waiting.pace, waiting.waiting, waiting.multiLanguage], ["Pausing after German...", true, undefined]);
    // No language named in the step: the general words.
    assert.equal(sidebarRuns([run({ ...measured, step: "Translating", pauseAfterLanguage: true })], null, f, endMs, end)[0].pace,
      "Pausing after this language...");
  });

  it("a paused run says how much is written; a run that cannot pause and ended runs get no row", () => {
    const rows = sidebarRuns([run({ phase: "paused", done: 340, total: 1204 }), run({ id: "x", phase: "running" }),
      run({ id: "d", phase: "done" }), null], null, f, endMs, end);
    assert.deepEqual(rows.map((r) => [r.label, r.description, r.phase]), [["Paused", "340 of 1204 written", "paused"]]);
    // The same paused run handed twice (screen run and paused bar) is one row.
    assert.equal(sidebarRuns([run({ phase: "paused" }), run({ phase: "paused" })], null, f, endMs, end).length, 1);
  });

  it("a paused run has no pace, its working time, and a note that written texts are kept", () => {
    const [row] = sidebarRuns([run({ phase: "paused", done: 300, total: 400, priorMs: 10 * 60_000 })], null, f, endMs, end);
    assert.equal(row.pace, undefined);
    assert.equal(row.times, "Elapsed 10:00");
    assert.deepEqual(row.bar, { cells: "███████░░░", percent: "75%" });
    assert.equal(row.note, "Texts already written are kept. Resume goes on with the rest.");
    assert.equal(row.noteFix, undefined);
  });

  // UX redesign W6, moved with the paused bar: a refused Resume says why, with the button that clears it (style guide 7.11).
  it("a refused Resume's line carries its Show It fix; a token fix is left out", () => {
    const [row] = sidebarRuns([run({ phase: "paused", notice: "A translation is running.", noticeSeq: 1,
      noticeFix: { label: "Show It", tab: "problems" } })], null, f, endMs, end);
    assert.deepEqual([row.note, row.noteFix], ["A translation is running.", { label: "Show It", tab: "problems" }]);
    const [token] = sidebarRuns([run({ phase: "paused", notice: "Start the engine.", noticeFix: { label: "Start", token: "x" } })],
      null, f, endMs, end);
    assert.deepEqual([token.note, token.noteFix], ["Start the engine.", undefined]);
  });

  it("percents follow the style guide and the bar is full only when the run is", () => {
    assert.equal(percentOf(0, 12481), 0);
    assert.equal(percentOf(996, 1000), 99.6);
    assert.equal(percentOf(9999, 10000), 99.9, "never rounds up to 100% while a text is left");
    assert.equal(percentOf(10, 10), 100);
    assert.equal(percentOf(5, 0), null);
    assert.equal(percentOf(5, undefined), null);
    assert.equal(barCells(99.9), "█████████░");
    assert.equal(barCells(100), "██████████");
    assert.equal(barCells(null), null);
    assert.equal(sidebarRuns([run({ pausable: true, done: 996, total: 1000 })], null, f, endMs, end)[0].bar?.percent, "99.6%");
  });

  it("the helper's running and paused jobs get rows with their job id; queued and ended ones do not", () => {
    const job = (job_id: string, state: string) => ({ job_id, project: "jupiter-tablet", locales: ["fr"], state, done: 40, failed: 0, total: 300 });
    const doc = { schema: "jobs.v1", generated_at: "", daemon: {} as never, alerts: [],
      jobs: [job("a", "running"), job("b", "paused"), job("c", "queued"), job("d", "done")] } as StatusDoc;
    const rows = sidebarRuns([], doc, f, endMs, end);
    assert.deepEqual(rows.map((r) => [r.label, r.description, r.jobId, r.source]), [
      ["Background", "jupiter-tablet · fr · 40 of 300", "a", "helper"],
      ["Paused", "jupiter-tablet · fr · 40 of 300 written", "b", "helper"]]);
    // A helper job has its progress row too; its start is not known to this window, so no time row.
    assert.deepEqual([rows[0].bar, rows[0].times, rows[0].pace], [{ cells: "█░░░░░░░░░", percent: "13%" }, undefined, undefined]);
  });
});

describe("the background helper", () => {
  const doc = (state: string, jobs: StatusDoc["jobs"] = [], model: string | null = null): StatusDoc => ({ schema: "jobs.v1", generated_at: "",
    daemon: { state, reason: null, reason_params: {}, current: null, model, vram_bytes: null, last_error: null } as never, jobs, alerts: [] });

  it("says plainly when no helper answers, as neutral information", () => {
    const rows = helperRows(null, f);
    assert.equal(rows[0].label, "Background helper: not running");
    assert.equal(rows[0].model, undefined);
  });

  it("lists the helper's state, its model and only its open jobs", () => {
    const job = (job_id: string, state: string) => ({ job_id, project: "contacts", locales: ["de", "fr"], state, done: 4, failed: 0, total: 9 });
    const rows = helperRows(doc("translating", [job("a", "running"), job("b", "queued"), job("c", "done")], "qwen"), f);
    assert.deepEqual(rows.map((r) => r.label), ["Background helper: translating", "Translating: 4 of 9 texts", "Waiting in the queue: 4 of 9 texts"]);
    assert.equal(rows[0].detail, "Model in use: qwen");
    assert.equal(rows[1].description, "contacts (de, fr)");
    // One translation shows as two rows (the helper's state and its job); the top line says yes, not "2".
    assert.equal(summaryLine(rows, t), "A model or translation is running.");
    assert.deepEqual(rows.map((r) => r.id), ["helper", "job:a", "job:b"]);
  });

  it("an idle helper holds no model", () => {
    assert.equal(summaryLine(helperRows(doc("idle"), f), t), "No model or translation is running.");
  });
});

describe("processes on this PC", () => {
  const ext = "c:\\Users\\me\\.vscode\\extensions\\saropa.saropa-translate-0.4.3\\tool\\scripts\\translate.py";
  const list = [
    { pid: 1, ppid: 0, name: "py.exe", start: "2026-12-04T14:40:20Z", cmd: `py -3 ${ext} health d:\\src\\contacts --json --incremental` },
    { pid: 2, ppid: 1, name: "python3.14t.exe", start: "2026-12-04T14:40:20Z", cmd: `D:\\Python\\python3.14t.exe ${ext} health d:\\src\\contacts --json --incremental` },
    { pid: 3, ppid: 0, name: "python3.14t.exe", start: "2026-12-04T13:45:48Z",
      cmd: "python.exe c:\\Users\\me\\.vscode\\extensions\\saropa.saropa-translate-0.4.2\\tool\\scripts\\translate.py daemon serve --no-browser" },
    { pid: 4, ppid: 0, name: "python.exe", start: "", cmd: `python.exe ${ext} levels list d:\\src\\contacts --format json` },
    { pid: 5, ppid: 0, name: "python.exe", start: "", cmd: `python.exe ${ext} coverage_report --readme --project d:\\src\\contacts --preview --json` },
    { pid: 6, ppid: 0, name: "python.exe", start: "", cmd: `python.exe ${ext} run contacts --dry-run --json` },
    { pid: 7, ppid: 0, name: "ollama app.exe", start: "", cmd: "\"D:\\Ollama\\ollama app.exe\"" },
    { pid: 8, ppid: 7, name: "ollama.exe", start: "", cmd: "D:\\Ollama\\ollama.exe serve" },
    { pid: 9, ppid: 8, name: "ollama.exe", start: "", cmd: "D:\\Ollama\\ollama.exe runner --model blob --port 5000" },
  ];

  it("drops the launcher, names each command's purpose, project and tool version, and skips the tray app", () => {
    const rows = processRows(list, f);
    assert.deepEqual(rows.map((r) => [r.label, r.description]), [
      ["Checking project texts", "contacts"],
      ["Background helper", undefined],
      ["Reading review states (changes nothing)", "contacts"],
      ["Reading the coverage report (changes nothing)", "contacts"],
      ["Counting texts to translate (changes nothing)", "contacts"],
      ["Ollama server (no model loaded by this process)", undefined],
      ["Ollama model loaded", undefined],
    ]);
    assert.match(rows[0].detail!, /Started 14:40 · 0:40 · Tool version 0\.4\.3 · Process 2/);
    assert.match(rows[1].detail!, /Tool version 0\.4\.2/);
    assert.equal(summaryLine(rows, t), "A model or translation is running.");
    // Each process row is known by its process id, so the highlighted row stays put while its time moves.
    assert.deepEqual(rows.map((r) => r.id), ["pid:2", "pid:3", "pid:4", "pid:5", "pid:6", "pid:8", "pid:9"]);
  });

  it("a real run counts as a translation", () => {
    const rows = processRows([{ pid: 1, ppid: 0, name: "python.exe", start: "", cmd: `python.exe ${ext} run contacts` }], f);
    assert.equal(rows[0].label, "Translating");
    assert.equal(rows[0].model, true);
  });

  /** The row of one tool command line, as the process reader would report it. */
  const row = (command: string) => processRows([{ pid: 1, ppid: 0, name: "python.exe", start: "", cmd: `python.exe ${ext} ${command}` }], f)[0];

  it("never says a command that can write changes nothing", () => {
    const writing: [string, string][] = [
      ["levels queue contacts --apply", "Changing review states"],
      ["levels approve contacts --key a --apply", "Changing review states"],
      ["levels reject contacts --apply", "Changing review states"],
      ["levels block contacts --apply", "Changing review states"],
      ["levels unblock contacts --apply", "Changing review states"],
      ["levels clear contacts --apply", "Removing translations"],
      ["levels detect contacts --apply", "Marking translations whose English changed"],
      // The tool accepts a shortened flag, so it must count as the write it is.
      ["levels queue contacts --ap", "Changing review states"],
      ["coverage_report --readme --project d:\\src\\contacts", "Writing the coverage table into the README"],
      ["coverage_report --read", "Writing the coverage table into the README"],
      ["repair contacts --apply --select ids.json", "Repairing texts"],
      ["health d:\\src\\contacts --json", "Checking project texts"],
      ["catalog_check contacts --init-baseline", "Checking the text list"],
      ["run contacts", "Translating"],
      ["translate contacts", "Translating"],
    ];
    for (const [command, label] of writing) {
      assert.equal(row(command).label, label, command);
      assert.doesNotMatch(row(command).label, /changes nothing/, command);
    }
  });

  it("says changes nothing for the command lines that only read or count", () => {
    const reading: [string, string][] = [
      ["levels list contacts --format json", "Reading review states (changes nothing)"],
      ["levels preview contacts", "Reading review states (changes nothing)"],
      ["levels queue contacts", "Counting review state changes (changes nothing)"],
      // --all-projects is not --apply.
      ["levels detect --all-projects", "Counting review state changes (changes nothing)"],
      ["coverage_report --project d:\\src\\contacts --json", "Reading the coverage report (changes nothing)"],
      ["coverage_report --readme --project d:\\src\\contacts --preview", "Reading the coverage report (changes nothing)"],
      ["repair contacts --preview --json", "Looking for safe repairs (changes nothing)"],
      ["translate contacts --dry-run", "Counting texts to translate (changes nothing)"],
    ];
    for (const [command, label] of reading) {
      assert.equal(row(command).label, label, command);
    }
  });

  it("names the project, not the review-state action", () => {
    assert.equal(row("levels queue contacts --apply").description, "contacts");
    assert.equal(row("levels detect d:\\src\\contacts").description, "contacts");
  });

  it("reads one object, a list, or nothing from the reader", () => {
    assert.equal(parseProcesses("").length, 0);
    assert.equal(parseProcesses("{\"pid\":1,\"ppid\":0,\"name\":\"x\",\"start\":\"\",\"cmd\":\"c\"}").length, 1);
    assert.equal(parseProcesses("[{\"pid\":1,\"cmd\":\"c\"},{\"bad\":true}]").length, 1);
    assert.deepEqual(words("a \"b c\" d"), ["a", "b c", "d"]);
  });
});
