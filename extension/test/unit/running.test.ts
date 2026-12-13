/*
 * Also on this PC (running.ts, Activity plan section 3 item 6; it was the What Is Running list): the processes on this
 * PC, read from the operating system, named by purpose, project and tool version.
 */
import * as assert from "node:assert/strict";
import { describe, it } from "node:test";

import { parseProcesses, processRows, words } from "../../src/running";
import { t } from "./helpers";

const NOW = Date.parse("2026-12-04T14:41:00Z");
const f = { t, number: (n: number) => String(n), time: (iso: string) => iso.slice(11, 16), nowMs: NOW };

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
