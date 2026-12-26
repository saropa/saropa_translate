/*
 * Failure causes (src/causes.ts, contract C-A "Failure cause"): every code has words and a fix, an
 * unknown one quotes the tool's own line, and a run that fails carries its cause and button.
 */
import * as assert from "node:assert/strict";
import * as fs from "node:fs";
import * as path from "node:path";
import { describe, it } from "node:test";

import { causeCard, causeText, pickCause, thrownReason } from "../../src/causes";
import { Cause, ProgressStream } from "../../src/progressLine";
import { RunService } from "../../src/screens/runService";
import { FakeSpawn } from "./fakeChild";
import { REPO, t } from "./helpers";

/** The codes the tool can send, read from its own list, so a new one cannot go unworded. */
function toolCodes(): string[] {
  const source = fs.readFileSync(path.join(REPO, "scripts", ".shared", "hub", "causes.py"), "utf8");
  const list = /CODES[^=]*=\s*\(([\s\S]*?)\n\)/.exec(source)![1];
  const names = Array.from(list.matchAll(/"([a-z_]+)"|\bUNKNOWN\b/g)).map((m) => m[1] || "unknown");
  assert.ok(names.length > 30, String(names.length));
  return names;
}

describe("failure causes: words and fixes", () => {
  it("every code has what happened and what clears it, with no placeholder left", () => {
    const facts = { model: "m:1b", file: "a.json", module: "babel", detail: "odd", need_bytes: 2 * 1024 ** 3, free_bytes: 1024 ** 3 };
    const unworded = t("The run did not finish: {detail}", { detail: "odd." });
    for (const code of [...toolCodes(), "python_missing", "tool_missing", "timeout", "ended_outside"]) {
      const text = causeText(t, { code, facts });
      assert.ok(text.line && text.fix, code);
      assert.doesNotMatch(`${text.line} ${text.fix}`, /\{\w+\}/, code);
      // Only the unknown code may fall through to the generic sentence.
      assert.equal(text.line === unworded, code === "unknown", code);
    }
  });

  // Owner: "again not useful errors". A memory refusal says needed vs free, the apps to close and the smaller size.
  it("too little free memory names needed and free, the apps to close, the smaller size, and opens Engine", () => {
    // The tool sends the apps as a list of {name, bytes} (closing_plan), wider than the declared fact type.
    const cause = { code: "ram", facts: { model: "Qwen4", quant: "UD-IQ4_XS", need_bytes: 18.3e9, free_bytes: 6.1e9,
      apps: [{ name: "Google Chrome", bytes: 6e9 }, { name: "Slack", bytes: 4e9 }], smaller: "UD-IQ1_S", smaller_need_bytes: 6.2e9, smaller_download_gb: 21.27 } } as unknown as Cause;
    const text = causeText(t, cause, "benchmark");
    assert.match(text.line, /Qwen4 needs 18\.3 GB of free memory; 6\.1 GB is free\./);
    assert.match(text.fix, /Free 12\.2 GB: close Google Chrome, Slack\./);
    assert.match(text.fix, /21\.3 GB size on \[This PC > Models\]\(tab:benchmark\), which needs 6\.2 GB/);
    // Style guide 3.3: the file code of a size is never shown.
    assert.doesNotMatch(`${text.line} ${text.fix}`, /UD-|IQ\d/);
    // Choose a Size is on Models itself, so no button is offered there; elsewhere it opens Models.
    assert.equal(text.action, undefined);
    assert.equal(causeText(t, cause, "translate").action?.tab, "benchmark");
  });

  it("a model that did not fit on the card says needed against room, and how much to free", () => {
    const cause: Cause = { code: "not_resident", facts: { model: "m:9b", need_bytes: 6 * 1024 ** 3, free_bytes: 5 * 1024 ** 3 } };
    const text = causeText(t, cause, "benchmark");
    assert.equal(text.line, "m:9b needs 6.0 GB of graphics memory; the card had room for 5.0 GB.");
    assert.match(text.fix, /Free 1024 MB or more/);
    // Never the download advice: the model is on this PC.
    assert.doesNotMatch(`${text.line} ${text.fix}`, /[Dd]ownload/);
    // Without numbers the plain sentence stays.
    assert.equal(causeText(t, { code: "not_resident", facts: { model: "m:9b" } }, "benchmark").line, "m:9b did not fit fully on the graphics card.");
  });

  it("an unknown cause quotes one cleaned line, never a class path", () => {
    const card = causeCard({ t, project: null, ref: () => "r" }, { code: "unknown", facts: { detail: "TypeError: boom" } });
    assert.deepEqual(card, { reason: "Reason: boom." });
    assert.equal(causeCard({ t, project: null, ref: () => "r" }, { code: "unknown", facts: {} }), undefined);
  });

  it("a button that would only open the tab it is on is left out", () => {
    const cause: Cause = { code: "not_pulled", facts: { model: "m:1b" } };
    assert.equal(causeText(t, cause, "translate").action?.tab, "benchmark");
    assert.equal(causeText(t, cause, "benchmark").action, undefined);
  });

  it("Ollama too old for a model keeps Ollama's own words and says to update", () => {
    const cause: Cause = { code: "ollama_too_old", facts: { detail: "model requires ollama version 0.40.21 or newer (current version is v0.40.16)" } };
    const text = causeText(t, cause, "translate");
    assert.equal(text.line, "Ollama is too old for this model: model requires ollama version 0.40.21 or newer (current version is v0.40.16).");
    assert.equal(text.fix, "Update Ollama, then download again.");
    assert.equal(text.action?.tab, "engines");
    // On the Engine tab the refused download's own card does the lookup and offers Update Ollama, so no button here.
    assert.equal(causeText(t, cause, "engines").action, undefined);
  });

  // Every problem fixable: a second background helper was a sentence only; the button opens the tab that holds Stop Background Helper.
  it("another running background helper offers Open Background Helper", () => {
    const text = causeText(t, { code: "helper_running", facts: {} }, "problems");
    assert.deepEqual({ label: text.action?.label, tab: text.action?.tab }, { label: "Open Background Helper", tab: "helper" });
    // On the Background Helper tab itself the button would only reopen it, so it is left out there.
    assert.equal(causeText(t, { code: "helper_running", facts: {} }, "helper").action, undefined);
  });

  // Owner bug report: a resource the settings do not list said "Press the button again", which can never fix it.
  it("an unlisted resource names the settings file as the fix, never pressing again", () => {
    const cause: Cause = { code: "resource_unknown", facts: { resource: "lib/l10n/app_en.arb", file: ".saropa/translate/config.json" } };
    const text = causeText(t, cause, "problems");
    assert.match(text.line, /lib\/l10n\/app_en\.arb/);
    assert.doesNotMatch(text.fix, /Press the button/);
    // A name or a file may have been asked for, and two entries listing one file are valid: never "remove one".
    assert.match(text.fix, /missing name or English file/);
    assert.doesNotMatch(text.fix, /exactly once|[Dd]elete|[Rr]emove/);
    // With nothing named at all, the line still reads as a whole sentence and the fix still covers both.
    const bare = causeText(t, { code: "resource_unknown", facts: {} }, "problems");
    assert.doesNotMatch(bare.line, /\{resource\}/);
    assert.equal(bare.fix, text.fix);
    assert.equal(text.action?.file, ".saropa/translate/config.json");
    // With no settings file known, the Settings tab is still a button.
    assert.equal(causeText(t, { code: "resource_unknown", facts: {} }, "problems").action?.tab, "settings");
  });

  // Before: the unknown cause, "Press the button again", which resends the same old list. After: a new check.
  it("an out-of-date unused list offers Check Again, never pressing Remove again", () => {
    const cause: Cause = { code: "unused_list_old", facts: { keys: "oldBanner" } };
    const text = causeText(t, cause, "problems");
    assert.match(text.line, /oldBanner/);
    assert.match(text.fix, /Check the project again/);
    assert.doesNotMatch(text.fix, /Press the button/);
    assert.deepEqual(causeCard({ t, project: null, ref: () => "r", tab: "problems" }, cause)?.action,
      { label: "Check Again", command: "saropaTranslate.refreshScreen" });
    assert.doesNotMatch(causeText(t, { code: "unused_list_old", facts: {} }, "problems").line, /\{keys\}/);
  });

  it("clashing resources name the settings change and open that file", () => {
    const text = causeText(t, { code: "resource_clash", facts: { detail: "Two", file: ".saropa/translate/config.json" } }, "problems");
    assert.match(text.fix, /translation settings file/);
    assert.equal(text.action?.file, ".saropa/translate/config.json");
    assert.equal(causeText(t, { code: "resource_clash", facts: {} }, "problems").action?.tab, "settings");
  });

  // Review finding 8. Before: unused_list_old with Check Again, which can never clear it. After: the settings fix.
  it("texts only an unscanned resource lists name that resource and open the settings, never Check Again", () => {
    const text = causeText(t, { code: "resource_not_scanned", facts: { resource: "web", keys: "webOnly",
      file: ".saropa/translate/config.json" } }, "problems");
    assert.match(text.line, /web is never checked for unused texts/);
    // The fix names the setting exactly as the settings file spells it, and where it is.
    assert.match(text.fix, /Turn on key_scan\.enabled for it in the project's translation settings file/);
    assert.equal(text.action?.file, ".saropa/translate/config.json");
    assert.notEqual(text.action?.label, "Check Again");
    assert.equal(causeText(t, { code: "resource_not_scanned", facts: {} }, "problems").action?.tab, "settings");
  });

  it("a file that does not exist gets no button, and its path is never sent", () => {
    const where = { t, project: { folder: path.join(REPO, "extension") }, ref: () => "token" };
    const bad = (file: string) => causeCard(where, { code: "file_unreadable", facts: { file, detail: "x" } })!;
    assert.deepEqual(bad("package.json").action, { label: "Open File", ref: "token" });
    assert.equal(bad("no_such_file.json").action, undefined);
  });

  // Owner bug report: "Ollama is not running" sent the person to Setup > Engine; it now starts Ollama in place.
  it("Ollama not running offers Start Ollama in place, else Open Engine", () => {
    const cause: Cause = { code: "ollama_not_running", facts: {} };
    const issued: { key: string; data: unknown }[] = [];
    const oneClick = (key: string, data: unknown) => { issued.push({ key, data }); return "tok"; };
    const startable = { kind: "engines" as const, at: "a", ok: true, lastGood: null,
      data: { cli: { ollama_commands: { start: { line: "ollama serve", argv: ["ollama", "serve"] } } } } };
    // Never a place to go in the sentence: the button beside it is the act.
    assert.doesNotMatch(causeText(t, cause).fix, /This PC > Engine/);
    // With the token store and a start command: a one-click token, even on the Engine tab itself.
    const card = causeCard({ t, project: null, ref: () => "r", tab: "engines", oneClick, check: () => startable }, cause)!;
    // The card's button names the run slot drawn under it, so the start reports there and not in the header.
    assert.deepEqual(card.action, { label: "Start Ollama", token: "tok", slot: "cause" });
    assert.deepEqual(issued, [{ key: "startOllama:cause", data: { kind: "startOllama", anchor: "cause" } }]);
    // No start command, on the Engine tab: no button, so the sentence points at that tab's Ollama step.
    assert.match(causeText(t, cause, "engines").fix, /\[the Ollama step\]\(here:step-ollama\)/);
    // No token store (an older host) or no start command on this PC: Open Engine instead.
    assert.deepEqual(causeCard({ t, project: null, ref: () => "r" }, cause)!.action, { label: "Open Engine", tab: "engines" });
    const manual = { ...startable, data: { cli: { ollama_commands: { start: { line: null, argv: [] } } } } };
    assert.deepEqual(causeCard({ t, project: null, ref: () => "r", oneClick, check: () => manual }, cause)!.action,
      { label: "Open Engine", tab: "engines" });
  });

  it("an unanswered start has its own words and the same in-place button", () => {
    const text = causeText(t, { code: "ollama_no_answer", facts: {} });
    assert.equal(text.line, "Ollama was started but did not answer.");
    assert.equal(text.action?.op, "startOllama");
  });

  it("a refused load wins, then the last known cause", () => {
    const sent: Cause[] = [{ code: "disk_full", facts: {} }, { code: "unknown", facts: {} }];
    assert.equal(pickCause(sent)?.code, "disk_full");
    assert.equal(pickCause(sent, [{ code: "not_pulled", model: "m:1b" }])?.code, "not_pulled");
    assert.equal(pickCause([]), undefined);
  });

  it("the cause line is read from the child and kept out of the plain lines", () => {
    const stream = new ProgressStream(() => undefined);
    stream.push('saropa-cause: {"v":1,"code":"disk_full"}\nplain\nsaropa-cause: not json\n');
    stream.end();
    assert.deepEqual(stream.causes().map((c) => c.code), ["disk_full"]);
    assert.ok(!stream.otherLines().join("\n").includes('"disk_full"'));
  });
});

describe("failure causes: a run that fails", () => {
  /** A run service over a fake child. */
  function service() {
    const spawn = new FakeSpawn();
    const s = new RunService({
      t, repo: () => "T", python: () => ["py"], logRoot: () => "L", env: () => ({}), now: () => new Date(0),
      suspendWatch: () => ({ dispose: () => undefined }), requestCheck: () => undefined,
      onChange: () => undefined, spawn: spawn.spawn, newId: () => "r1", writeLog: () => "L",
    });
    return { s, spawn };
  }

  it("says the named cause and its fix, never the log alone", async () => {
    const { s, spawn } = service();
    const run = s.start({ tab: "translate", label: "A", script: "translate", args: [], log: "onFailure" });
    spawn.last.child.err('saropa-cause: {"v":1,"code":"disk_full"}\n').close(2);
    const out = await run;
    assert.equal(out.cause?.code, "disk_full");
    assert.equal(out.summary, "The disk is full. Free disk space. Then try again.");
    assert.equal(out.message, out.summary);
  });

  it("a run that ended well says why nothing was written", async () => {
    const { s, spawn } = service();
    const run = s.start({ tab: "translate", label: "A", script: "translate", args: [], log: "onFailure" });
    spawn.last.child.err('saropa-cause: {"v":1,"code":"all_held","count":2}\n').close(0);
    const out = await run;
    assert.equal(out.ok, true);
    assert.equal(out.cause?.action?.tab, "problems");
  });

  it("a run that ended well names the texts it held back for a fixed number, with what to do", async () => {
    // Owner-approved hardening: such texts are no longer sent again on every run (hub runner.held_reason).
    const { s, spawn } = service();
    const run = s.start({ tab: "translate", label: "A", script: "translate", args: [], log: "onFailure" });
    spawn.last.child.err('saropa-cause: {"v":1,"code":"plural_number_held","count":3}\n').close(0);
    const out = await run;
    assert.equal(out.ok, true);
    assert.equal(out.cause?.code, "plural_number_held");
    assert.match(out.cause!.line, /^3 texts were not sent again/);
    assert.match(out.cause!.fix, /by hand/);
  });

  it("a scan that chose no project is not a finished check: attention bar, and the button that clears it", async () => {
    for (const [code, tab] of [["none_included", "projects"], ["none_registered", "projectSettings"]] as const) {
      const { s, spawn } = service();
      const run = s.start({ tab: "reports", label: "A", script: "translate", args: ["scan"], log: "onFailure" });
      spawn.last.child.err(`saropa-cause: {"v":1,"code":"${code}"}
`).close(0);
      const out = await run;
      assert.equal(out.ok, true);
      assert.match(out.summary, /^Nothing was checked: /);
      assert.equal(out.cause?.action?.tab, tab);
    }
  });

  it("a failed run never gives a nothing-checked notice as its reason", async () => {
    const { s, spawn } = service();
    const run = s.start({ tab: "reports", label: "A", script: "translate", args: ["scan"], log: "onFailure" });
    spawn.last.child.err('saropa-cause: {"v":1,"code":"none_included"}\nTraceback: boom\n').close(1);
    assert.notEqual((await run).cause?.code, "none_included");
  });

  it("one held text is said in the singular", () => {
    assert.match(causeText(t, { code: "plural_number_held", facts: { count: 1 } }).line, /^1 text was not sent again/);
  });

  it("the held notice opens Problems, where each held text has its fixes", () => {
    // The fix sentence names a place with buttons, so the card carries the button that goes there.
    assert.equal(causeText(t, { code: "plural_number_held", facts: { count: 2 } }).action?.tab, "problems");
  });

  it("a failed run with no cause of its own never shows the held notice as its reason", async () => {
    // Owner-approved hardening: the notice was the last cause sent, so a crash after it read as "not sent again".
    const { s, spawn } = service();
    const run = s.start({ tab: "translate", label: "A", script: "translate", args: [], log: "onFailure" });
    spawn.last.child.err('saropa-cause: {"v":1,"code":"plural_number_held","count":3}\nTraceback: boom\n').close(1);
    const out = await run;
    assert.equal(out.ok, false);
    assert.notEqual(out.cause?.code, "plural_number_held");
  });

  it("a failed run with a cause of its own still shows that cause after a held notice", async () => {
    const { s, spawn } = service();
    const run = s.start({ tab: "translate", label: "A", script: "translate", args: [], log: "onFailure" });
    spawn.last.child.err('saropa-cause: {"v":1,"code":"plural_number_held","count":3}\nsaropa-cause: {"v":1,"code":"disk_full"}\n').close(1);
    const out = await run;
    assert.equal(out.cause?.code, "disk_full");
  });
});

describe("a thrown value in words", () => {
  const said = (detail: string) => `The action did not finish: ${detail}`;

  it("reads an Error, a string and the message fields of a plain object", () => {
    assert.equal(thrownReason(t, new Error("Access denied\n    at save")), said("Access denied."));
    assert.equal(thrownReason(t, "Access denied"), said("Access denied."));
    assert.equal(thrownReason(t, { error: "Access denied" }), said("Access denied."));
    assert.equal(thrownReason(t, { error: { message: "Access denied" } }), said("Access denied."));
    assert.equal(thrownReason(t, { reason: "Access denied" }), said("Access denied."));
    assert.equal(thrownReason(t, { code: "EACCES" }), said("EACCES."));
  });

  it("never shows [object Object]: a value with no words gets the plain sentence", () => {
    for (const value of [{}, { status: 500 }, { message: { text: "x" } }, { message: "  " }, [], new Error(""), null, undefined]) {
      assert.equal(thrownReason(t, value), "The action did not finish.");
    }
  });

  // Owner decision (2026-12-13): every run ends with the safe fixes and the hand-over file, said with its full path.
  it("words the clean-up after a run with the hand-over file's full path and Copy Path", () => {
    const both = causeText(t, { code: "run_cleanup", facts: { fixed: 12, left: 3, file: "D:/data/failed.md" } });
    assert.equal(both.line, "12 broken texts were fixed by rule after the run. 3 texts still fail. They are listed in the hand-over file: D:/data/failed.md");
    assert.deepEqual(both.action, { label: "Copy Path", copy: "D:/data/failed.md", isPath: true });
    const one = causeText(t, { code: "run_cleanup", facts: { fixed: 0, left: 1, file: "D:/data/failed.md" } });
    assert.equal(one.line, "1 text still fails. It is listed in the hand-over file: D:/data/failed.md");
    const clean = causeText(t, { code: "run_cleanup", facts: { fixed: 1, left: 0 } });
    assert.equal(clean.line, "1 broken text was fixed by rule after the run. Nothing is left failing.");
    assert.equal(clean.action, undefined);
    const broke = causeText(t, { code: "run_cleanup", facts: { fixed: 0, left: 0, detail: "disk full" } });
    assert.match(broke.line, /did not finish: disk full/);
  });
});
