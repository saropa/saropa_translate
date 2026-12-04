/*
 * What Is Running (running.ts, owner report 2026-12-04): the window's checks and runs, the helper and its
 * jobs, the processes on this PC, and the top line that answers "is a model or translation running?".
 */
import * as assert from "node:assert/strict";
import { describe, it } from "node:test";

import { CheckKind } from "../../src/checks/types";
import { checkRows, helperRows, parseProcesses, processRows, runRows, summaryLine, words } from "../../src/running";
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
    assert.deepEqual(rows[0].open, { tab: "overview" });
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
