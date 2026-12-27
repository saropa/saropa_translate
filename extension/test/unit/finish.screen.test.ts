/*
 * Translate > Finish screen (dashboard/js/screens/tabs/finish.js) in the fake DOM: what each state draws, the
 * one primary button, and what each click sends.
 *
 * Isolation: only repository files are read; nothing is started.
 */
import * as assert from "node:assert/strict";
import * as fs from "fs";
import * as path from "path";
import { describe, it } from "node:test";

import { blueButtons, FakeWindow, runScripts } from "./fakeDom";
import { DASHBOARD } from "./helpers";

/** A view model with one French file changed, on branch main. */
function view(over: Record<string, unknown> = {}): Record<string, unknown> {
  return {
    status: "ok", checkedAt: "2026-12-04T10:00:00Z", error: null, lastGood: false, branch: "main",
    files: [{ path: "lib/l10n/app_fr.arb", change: "modified", language: "French", ticked: true }],
    history: [{ path: ".saropa/translate/levels.jsonl", change: "modified", language: null, ticked: false }],
    message: "Update translations: French", busy: null, note: null, last: null, push: null,
    settings: { commitAfterReview: false, pushAfterCommit: false, canSave: true }, auto: null,
    guard: { state: "absent", refused: [], preview: { action: "install", file: ".git/hooks/pre-commit", lines: ["# saropa-translate-check"],
      chains_existing: false }, note: null, pending: null, approvalSwitch: null, approvalNote: null },
    publish: { state: "absent", steps: [{ id: "package.json#publish", file: "package.json", supported: true, installed: false }],
      step: "package.json#publish", refused: [], preview: { action: "install", file: "package.json",
        lines: ["git -c \"alias.saropa-translate-check=!sh .git/hooks/saropa-translate-check --publish .\" saropa-translate-check && "],
        byHand: false }, note: null, pending: null }, ...over,
  };
}

/** The screen booted on the Translate section with Finish active, then given one state. */
function show(state: Record<string, unknown>) {
  const win = new FakeWindow();
  win.useFakeTimers();
  const doc = win.document;
  doc.documentElement.setAttribute("lang", "en");
  const screen = doc.createElement("div");
  screen.setAttribute("id", "screen");
  doc.body.appendChild(screen);
  const posted: Record<string, unknown>[] = [];
  win.acquireVsCodeApi = () => ({ postMessage: (m: unknown) => { posted.push(JSON.parse(JSON.stringify(m))); },
    getState: () => undefined, setState: () => undefined });
  const html = fs.readFileSync(path.join(DASHBOARD, "screens.html"), "utf8");
  runScripts(win, Array.from(html.matchAll(/<script src="([^"]+)"><\/script>/g)).map((m) => path.join(DASHBOARD, m[1])));
  const strings = Object.assign({}, ...["kit", "finish"].map((a) =>
    JSON.parse(fs.readFileSync(path.join(DASHBOARD, "strings", `${a}.en.json`), "utf8"))));
  win.advance(0);
  const send = (msg: unknown) => win.emit("message", JSON.parse(JSON.stringify(msg)));
  send({ type: "init", section: "run", tabs: [{ id: "finish", label: "Finish", count: null }], active: "finish",
    frame: { project: null, checkedAt: null, rechecking: null, run: null, tabs: [] }, dev: false, features: {}, strings });
  send({ type: "tab", tab: "finish", state, version: 1 });
  const buttons = (label: string) => screen.findAll((e) => e.tagName === "button" && e.textContent === label);
  /** Primary buttons not hidden by themselves or a parent. */
  const primaries = () => blueButtons(screen);
  const last = () => posted[posted.length - 1];
  return { screen, posted, buttons, primaries, last };
}

describe("finish screen", () => {
  // Owner requirement: the Commit button and the automatic commit's setting are never behind a closed section.
  it("draws the Commit section first and open, with or without files to commit", () => {
    for (const over of [{}, { files: [], history: [] }]) {
      const d = show(view(over));
      const folds = d.screen.findAll((e) => e.tagName === "details" && e.getAttribute("data-fold") !== null);
      assert.equal(folds[0].getAttribute("data-fold"), "finish.commit");
      assert.equal(folds[0].hasAttribute("open"), true);
      assert.match(folds[0].textContent, /Commit the translation files after each run: Off/);
    }
  });

  it("never says every file matches while the patterns are unknown or a run is writing", () => {
    const empty = { files: [], history: [] };
    const clean = show(view({ ...empty, patterns: "ok", writing: false }));
    assert.match(clean.screen.textContent, /Every translation file matches the last commit/);
    for (const over of [{ patterns: "reading" }, { patterns: "none" }, { patterns: "failed", patternsError: { line: "x", logRef: null } },
      { patterns: "unreadable", patternsError: { line: "bad file", logRef: null } }, { patterns: "ok", writing: true }]) {
      const d = show(view({ ...empty, ...over }));
      assert.ok(!/matches the last commit/.test(d.screen.textContent), JSON.stringify(over));
      assert.ok(!/finish\.[a-z_]+\.[a-z_]/.test(d.screen.textContent), "a string id shows: " + d.screen.textContent.slice(0, 200));
    }
    const running = show(view({ ...empty, patterns: "ok", writing: true }));
    // Activity plan surface 9: the running translation is followed on Activity.
    running.buttons("Show in Activity")[0].click();
    assert.deepEqual(running.last(), { type: "command", command: "saropaTranslate.openScreen", args: "activity" });
    // With files listed, the note beside them says they can still change.
    assert.match(show(view({ patterns: "ok", writing: true })).screen.textContent, /these files can change/);
    const failed = show(view({ ...empty, patterns: "failed", patternsError: { line: "x", logRef: null } }));
    assert.equal(failed.buttons("Try Again").length, 1);
  });

  it("names the settings file in force, opens a damaged one, and waits after writing ends", () => {
    const empty = { files: [], history: [] };
    const bad = { patterns: "unreadable", patternsError: { line: "bad file", logRef: null } };
    const file = show(view({ ...empty, ...bad, settingsFile: { name: ".saropa/translate/config.json", inHub: false, ref: "r1" } }));
    assert.match(file.screen.textContent, /Repair \.saropa\/translate\/config\.json and save it; saving checks it again/);
    assert.equal(file.buttons("Open Settings File").length, 1);
    const copy = show(view({ ...empty, ...bad, settingsFile: { name: ".saropa/translate/config.yaml", inHub: true, copyDamaged: true, ref: "r2" } }));
    assert.match(copy.screen.textContent, /Press Open Settings Copy, repair the file/);
    assert.equal(copy.buttons("Open Settings File").length, 0);
    copy.buttons("Open Settings Copy")[0].click();
    assert.deepEqual(copy.last(), { type: "openRef", ref: "r2" });
    const none = show(view({ ...empty, patterns: "none", settingsFile: { name: null, inHub: true, ref: null } }));
    assert.match(none.screen.textContent, /No language files are named or found\. Choose languages/);
    none.buttons("Choose Languages")[0].click();
    assert.deepEqual(none.last(), { type: "op", tab: "finish", op: "openLanguages", args: { section: "languages" } });
    const wait = show(view({ ...empty, patterns: "ok", rereading: true }));
    assert.ok(!/matches the last commit/.test(wait.screen.textContent));
    assert.match(wait.screen.textContent, /Reading what changed in Git/);
  });

  // A damaged file's line is named where the reader gave one; otherwise only the problem is shown.
  it("says where a damaged settings file fails, and names no line when none is known", () => {
    const empty = { files: [], history: [], patterns: "unreadable" };
    const text = (error: Record<string, unknown>) => show(view({ ...empty,
      patternsError: { line: "bad file", logRef: null, ...error } })).screen.textContent;
    assert.match(text({ problems: ["Expecting value"], at: { line: 4, column: 7 } }), /Line 4, column 7: Expecting value/);
    const bare = text({ problems: ["locales: must be a list"], at: null });
    assert.match(bare, /locales: must be a list/);
    assert.ok(!/Line \d/.test(bare));
    assert.match(text({ problems: ["a: bad", "b: bad", "c: bad"], at: null }), /a: bad \(and 2 more problems\)/);
    // An older tool sends no problems at all: the card still draws, with no string id.
    assert.ok(!/finish\.patterns/.test(text({})));
  });

  it("gives every failure line a way on", () => {
    const last = { sha: "abc1234", message: "m", files: 1, at: "2026-12-04T10:00:00Z", auto: false, pushed: false, pushError: "rejected", canUndo: true };
    // Nowhere to push to: Source Control stands beside the failure.
    assert.equal(show(view({ files: [], history: [], last, push: null })).buttons("Open Source Control").length, 1);
    // No remote: the one line that says so carries the one button beside the failure.
    assert.equal(show(view({ files: [], history: [], last, push: { target: null, ahead: 1 } })).buttons("Open Source Control").length, 1);
    // A failed recheck never says the older, empty list matches.
    const stale = show(view({ files: [], history: [], patterns: "ok", lastGood: true, error: { line: "Git could not read this project.", logRef: null } }));
    assert.ok(!/matches the last commit/.test(stale.screen.textContent));
    assert.equal(stale.buttons("Try Again").length, 1);
    // Pushed since: the old failure is gone.
    assert.ok(!/The push failed/.test(show(view({ last: { ...last, pushed: true, canUndo: false } })).screen.textContent));
    assert.match(show(view({ last, note: { code: "undo_failed", text: "locked" } })).screen.textContent, /choose Undo Commit again/);
  });

  it("every state draws with at most one primary and no raw string id", () => {
    const states = [view(), view({ files: [], history: [] }), view({ status: "no_folder" }), view({ status: "no_host" }),
      view({ status: "no_git" }), view({ status: "no_repo" }), view({ status: "failed", error: { line: "Git could not read this project.", logRef: null } }),
      view({ last: { sha: "abc1234", message: "m", files: 1, at: "2026-12-04T10:00:00Z", auto: true, pushed: false, pushError: "rejected", canUndo: true },
        push: { target: "origin/main", ahead: 1 } }),
      view({ autoPending: true }), view({ auto: { failed: "hook said no" } })];
    for (const s of states) {
      const d = show(s);
      assert.ok(d.primaries().length <= 1, JSON.stringify(s).slice(0, 80));
      assert.ok(!/finish\.[a-z_]+\.[a-z_]/.test(d.screen.textContent), "a string id shows: " + d.screen.textContent.slice(0, 200));
    }
  });

  it("Commit is the primary, names the ticked count and sends the message with the ticked paths", () => {
    const d = show(view());
    assert.deepEqual(d.primaries().map((b) => b.textContent), ["Commit 1 Translation File"]);
    d.primaries()[0].click();
    assert.deepEqual(d.last(), { type: "op", tab: "finish", op: "commit",
      args: { message: "Update translations: French", paths: ["lib/l10n/app_fr.arb"] } });
  });

  it("Show Changes, a tick and Open Source Control send their own messages", () => {
    const d = show(view());
    d.buttons("Show Changes")[0].click();
    assert.deepEqual(d.last(), { type: "op", tab: "finish", op: "diff", args: { path: "lib/l10n/app_fr.arb" } });
    d.buttons("Open Source Control")[0].click();
    assert.deepEqual(d.last(), { type: "command", command: "workbench.view.scm" });
    const box = d.screen.findAll((e) => e.tagName === "input" && e.getAttribute("aria-label") === "Include lib/l10n/app_fr.arb in the commit")[0];
    box.checked = false;
    box.fire("change");
    assert.deepEqual(d.last(), { type: "op", tab: "finish", op: "tick", args: { path: "lib/l10n/app_fr.arb", on: false } });
  });

  it("with nothing left to commit, Push is the primary and Undo Commit is beside it", () => {
    const d = show(view({ files: [], history: [], push: { target: "origin/main", ahead: 1 },
      last: { sha: "abc1234", message: "m", files: 1, at: "2026-12-04T10:00:00Z", auto: false, pushed: false, pushError: null, canUndo: true } }));
    assert.deepEqual(d.primaries().map((b) => b.textContent), ["Push to origin/main"]);
    d.buttons("Undo Commit")[0].click();
    assert.deepEqual(d.last(), { type: "op", tab: "finish", op: "undo", args: null });
  });

  // W10 (UX redesign 3.4): with only history files ticked, Commit was blue and Push was blue too.
  it("Push is not blue while a history file is ticked to commit; Commit keeps the one primary", () => {
    const d = show(view({ files: [], history: [{ path: ".saropa/translate/levels.jsonl", change: "modified", language: null, ticked: true }],
      push: { target: "origin/main", ahead: 1 },
      last: { sha: "abc1234", message: "m", files: 1, at: "2026-12-04T10:00:00Z", auto: false, pushed: false, pushError: null, canUndo: true } }));
    assert.deepEqual(d.primaries().map((b) => b.textContent), ["Commit 1 Translation File"]);
    assert.equal(d.buttons("Push to origin/main").length, 1);
  });

  it("a failed push shows git's words with Push Again; no remote names where to add one", () => {
    const failed = show(view({ push: { target: "origin/main", ahead: 1 }, note: { code: "push_failed", text: "rejected: fetch first" },
      last: { sha: "abc1234", message: "m", files: 1, at: "2026-12-04T10:00:00Z", auto: false, pushed: false, pushError: "rejected: fetch first", canUndo: true } }));
    assert.match(failed.screen.textContent, /The push failed: rejected: fetch first/);
    assert.equal(failed.buttons("Push Again").length, 1);
    const none = show(view({ push: { target: null, ahead: null } }));
    assert.match(none.screen.textContent, /no remote to push to/);
  });

  // Fix: a refused push with no target to push to (no remote, detached head) named Push Again nowhere and had no button.
  it("a refused push with no target carries Source Control on its own line, besides the no-remote line", () => {
    const d = show(view({ files: [], history: [], push: { target: null, ahead: 1 }, note: { code: "push_failed", text: "no upstream" } }));
    assert.match(d.screen.textContent, /The push failed: no upstream/);
    assert.equal(d.buttons("Push Again").length, 0);
    // One beside the no-remote line, one beside the failure.
    assert.equal(d.buttons("Open Source Control").length, 2);
  });

  // The switches moved to Setup > Languages' Git card; Finish shows the values and the way there.
  it("shows the project's Git choices read-only with Change Git Choices", () => {
    const d = show(view());
    assert.equal(d.screen.findAll((e) => e.getAttribute("role") === "switch").length, 0);
    assert.match(d.screen.textContent, /Commit the translation files after each run/);
    d.buttons("Change Git Choices")[0].click();
    assert.deepEqual(d.last(), { type: "op", tab: "finish", op: "openLanguages", args: null });
  });

  // The option sat below the file list and said nothing of its state: it is now at the top, beside Commit.
  it("shows the automatic commit's state beside Commit, above the files", () => {
    const off = show(view()).screen.textContent;
    assert.ok(off.indexOf("translation files after each run: Off") > -1 && off.indexOf("translation files after each run: Off") < off.indexOf("app_fr.arb"));
    const on = { commitAfterReview: true, pushAfterCommit: true, canSave: true };
    assert.match(show(view({ settings: on })).screen.textContent, /On\. No run is waiting/);
    assert.match(show(view({ settings: on, autoPending: true })).screen.textContent, /commits when the running work ends/);
    // Review is optional: the tab never sends a person there.
    assert.doesNotMatch(show(view({ settings: on, autoPending: true })).screen.textContent, /Review/);
    const busy = show(view({ settings: on, committingSince: "2026-12-04T10:00:00Z" }));
    assert.match(busy.screen.textContent, /committing now/);
    assert.equal((busy.buttons("Commit 1 Translation File")[0] as { disabled?: boolean }).disabled, true);
    // Fix: the automatic commit had no Stop. It has one now, beside the elapsed time.
    assert.match(busy.screen.textContent, /so far/);
    busy.buttons("Stop Commit")[0].click();
    assert.equal((busy.last() as { op: string }).op, "commitStop");
  });

  // Fix: a commit cut off at its time limit read "refused: Git did not answer in time. Fix what Git says".
  it("says what happened to a commit that was not made, with its button", () => {
    const run = show(view({ busy: "commit", committingSince: "2026-12-04T10:00:00Z" }));
    run.buttons("Stop Commit")[0].click();
    assert.deepEqual(run.last(), { type: "op", tab: "finish", op: "commitStop", args: null });
    const slow = show(view({ note: { code: "commit_slow" } }));
    assert.doesNotMatch(slow.screen.textContent, /refused|Fix what Git says/);
    slow.buttons("Commit Again")[0].click();
    assert.equal((slow.last() as { op: string }).op, "commit");
    const locked = show(view({ note: { code: "commit_locked", text: "D:/p/.git/index.lock" } }));
    assert.match(locked.screen.textContent, /index\.lock/);
    locked.buttons("Remove Git Lock")[0].click();
    assert.deepEqual(locked.last(), { type: "op", tab: "finish", op: "removeLock", args: null });
  });

  // Fix: a warning for a commit ended at the limit had no button with nothing ticked or no branch.
  it("says what to do when Commit Again cannot be offered, and after the long limit", () => {
    const none = view({ note: { code: "commit_slow", text: "10" } });
    for (const f of none.files as { ticked: boolean }[]) {
      f.ticked = false;
    }
    assert.match(show(none).screen.textContent, /Tick the files under/);
    const detached = show(view({ note: { code: "commit_slow", text: "10" }, branch: null }));
    assert.match(detached.screen.textContent, /No branch is checked out\. Check one out/);
    assert.ok(detached.buttons("Open Source Control").length >= 1);
    const long = show(view({ note: { code: "commit_slow", text: "60" } }));
    assert.match(long.screen.textContent, /ran past 60 minutes.*Commit from Source Control/);
    assert.equal(long.buttons("Commit Again").length, 0);
    const busy = show(view({ note: { code: "lock_busy", text: "4242" } }));
    assert.match(busy.screen.textContent, /process 4242/);
    busy.buttons("Remove Git Lock")[0].click();
    assert.equal((busy.last() as { op: string }).op, "removeLock");
    const on = { commitAfterReview: true, pushAfterCommit: false, canSave: true };
    const stopped = show(view({ settings: on, auto: { failed: "stopped", failedStopped: true } }));
    assert.match(stopped.screen.textContent, /automatic commit was stopped/);
    assert.equal(stopped.buttons("Commit Again").length, 1);
  });

  it("offers Check Before Every Commit, shows the lines in its question, and Check Again when unreadable", () => {
    const d = show(view());
    d.buttons("Add Commit Check")[0].click();
    assert.deepEqual(d.last(), { type: "op", tab: "finish", op: "guardInstall", args: null });
    const asking = show(view({ guard: { ...(view().guard as object), pending: "guard_install" },
      confirm: { id: "c1", text: "Add the commit check?", action: "Add Commit Check" } }));
    assert.match(asking.screen.textContent, /saropa-translate-check/);
    // Only the question's own button carries the label while it is open.
    assert.equal(asking.buttons("Add Commit Check").length, 1);
    asking.buttons("Add Commit Check")[0].click();
    assert.deepEqual(asking.last(), { type: "confirm", tab: "finish", confirmId: "c1" });
    const unknown = show(view({ guard: { ...(view().guard as object), state: "unknown", preview: null } }));
    unknown.buttons("Check Again")[0].click();
    assert.deepEqual(unknown.last(), { type: "op", tab: "finish", op: "recheckReports", args: null });
  });

  it("an installed check that needs repair shows the warning with its Repair button, or Allow Changes first", () => {
    const stale = { reason_key: "guard.stale.outdated", reason: "The commit check in this project is an old one." };
    const guard = { ...(view().guard as object), state: "installed", preview: null, stale };
    const d = show(view({ guard }));
    assert.match(d.screen.textContent, /is an old one/);
    // The "On" sentence would contradict the warning.
    assert.doesNotMatch(d.screen.textContent, /On\. Git stops/);
    d.buttons("Repair Commit Check")[0].click();
    assert.deepEqual(d.last(), { type: "op", tab: "finish", op: "guardRepair", args: null });
    const refused = [{ reason_key: "guard.refused.not_approved", reason: "Writing into this project is not approved yet." }];
    const locked = show(view({ guard: { ...guard, refused, approvalSwitch: { allowed: false, token: "t1" } } }));
    assert.equal(locked.buttons("Repair Commit Check").length, 0);
    assert.equal(locked.buttons("Allow Changes").length, 1);
  });

  it("a commit check refused for approval offers Allow Changes inline with its one-click token", () => {
    const refused = [{ reason_key: "guard.refused.not_approved", reason: "Writing into this project is not approved yet." }];
    const d = show(view({ guard: { ...(view().guard as object), refused, preview: null, approvalSwitch: { allowed: false, token: "t1" } } }));
    // One warning for one fact: the approval line with its fix, not the refusal sentence above it as well.
    assert.ok(!d.screen.textContent.includes("not approved yet"));
    d.buttons("Allow Changes")[0].click();
    assert.deepEqual(d.last(), { type: "confirm", tab: "finish", confirmId: "t1" });
  });

  it("offers Check Before Every Publish under the commit check, a picker for two steps, and the hand line", () => {
    // Findings surfacing item 6.
    const d = show(view());
    assert.match(d.screen.textContent, /Off\. Add the check to package\.json/);
    d.buttons("Add Publish Check")[0].click();
    assert.deepEqual(d.last(), { type: "op", tab: "finish", op: "publishInstall", args: null });
    const base = view().publish as Record<string, unknown>;
    const two = show(view({ publish: { ...base, steps: [...(base.steps as object[]),
      { id: "scripts/release.py", file: "scripts/release.py", supported: false, installed: false }] } }));
    const pick = two.screen.findAll((e) => e.tagName === "select")[0];
    pick.value = "scripts/release.py";
    pick.fire("change");
    assert.deepEqual(two.last(), { type: "op", tab: "finish", op: "publishStep", args: { step: "scripts/release.py" } });
    const hand = show(view({ publish: { ...base, refused: [{ reason_key: "guard.refused.unsupported_step", reason: "x" }],
      preview: { action: "install", file: "scripts/release.py", lines: ["git -c HAND"], byHand: true } } }));
    assert.match(hand.screen.textContent, /Add this line to scripts\/release\.py by hand/);
    assert.match(hand.screen.textContent, /git -c HAND/);
    assert.equal(hand.buttons("Add Publish Check").length, 0);
    const none = show(view({ publish: { ...base, state: "none", steps: [], preview: null } }));
    assert.match(none.screen.textContent, /no publish, release or deploy step/);
  });

  it("with no project the commit check is hidden with the rest", () => {
    const d = show(view({ status: "no_folder" }));
    assert.equal(d.buttons("Add Commit Check").length, 0);
  });

  it("keeps the result of Undo Commit when no commit and nothing to push is left", () => {
    const d = show(view({ last: null, push: null, note: { code: "undone" } }));
    assert.match(d.screen.textContent, /The commit was undone/);
  });

  it("offers Source Control beside a refused undo, and a link when Git is missing", () => {
    const d = show(view({ files: [], history: [], note: { code: "undo_refused", why: "moved" } }));
    assert.equal(d.buttons("Open Source Control").length, 1);
    const none = show(view({ status: "no_git" }));
    assert.equal(none.screen.findAll((e) => e.tagName === "a" && e.textContent === "Get Git").length, 1);
  });

});
