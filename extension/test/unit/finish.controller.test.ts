/*
 * Translate > Finish controller (src/screens/tabs/finish.ts) and the automatic commit after review
 * (src/git/autoCommit.ts), against temporary Git repositories with a fake diff and an in-memory store.
 *
 * Isolation: repositories from finishRepo.ts only (OS temp folder, own user, no hooks, no signing); the only
 * remote pushed to is a temporary bare repository. No tool child, model or real project is used.
 */
import * as assert from "node:assert/strict";
import * as fs from "fs";
import * as path from "path";
import { after, describe, it } from "node:test";

import { CheckKind, CheckResult, ProjectConfig } from "../../src/checks/types";
import { AutoCommit, defaultMessage, writtenFiles, wroteIn } from "../../src/git/autoCommit";
import { LINT_BASELINE_FILE } from "../../src/git/commitPrep";
import { GitData, commitFiles, committingSince, keptKey, readGitState, stopCommit } from "../../src/git/finishModel";
import { RunState } from "../../src/screens/protocol";
import { setGitLister } from "../../src/git/gitProcesses";
import { FinishGit, KeptStore, TabContext } from "../../src/screens/tab";
import { FinishView, controller, saveGitSetting } from "../../src/screens/tabs/finish";
import { publishArgs, publishStepOf, setPublishStep } from "../../src/screens/tabs/publishCheck";
import { ReviewCheck } from "../../src/screens/tabs/reviewModel";
import { FIXTURES, t } from "./helpers";
import { RESOURCES, cleanRepos, git, run, tempRepo, write } from "./finishRepo";

after(cleanRepos);

/** A project settings answer holding the test pattern and the language names. */
const CONFIG = { detected: { locales: ["fr", "de"], resources: RESOURCES, candidates: [] }, names: { fr: "French", de: "German" } } as unknown as ProjectConfig;

/** An in-memory store standing in for VS Code's global state. */
function store(): KeptStore & { map: Map<string, unknown> } {
  const map = new Map<string, unknown>();
  return { map, get: (k) => map.get(k), set: (k, v) => { if (v === undefined) { map.delete(k); } else { map.set(k, v); } } };
}

/** A Review answer with `waitingIn` texts waiting (needs review) in each named language. */
function review(waitingIn: Record<string, number>): ReviewCheck {
  const items = Object.entries(waitingIn).flatMap(([locale, n]) => Array.from({ length: n }, (_, i) => ({ resource: "app", key: `k${i}`,
    locale, level: "machine", english: "Hello", value: "x", engine: "qwen", model: "", notes: [], reasons: ["problem"], entry: null, oldValue: null })));
  return { attention: { project: "p", total: items.length, items }, levels: null, approval: { approved: true, name: "p" }, exportFolder: null,
    stricter: null, backups: null, oldGenerator: null } as unknown as ReviewCheck;
}

/** The controller's context over a real repository; the git check is read fresh by `reread()`. */
async function harness(dir: string, options: { git?: boolean } = {}) {
  const kept = store();
  const opened: string[] = [];
  const requested: string[] = [];
  let gitResult: CheckResult<GitData> | null = null;
  const reread = async () => {
    gitResult = { kind: "git", at: new Date().toISOString(), ok: true, data: await readGitState(run, dir), lastGood: null };
  };
  await reread();
  const fakeGit: FinishGit = { run, openChange: async (file) => { opened.push(file); return true; } };
  const ctx: TabContext = {
    t, tab: "finish", project: { name: "p", folder: dir }, dev: false, translation: true, option: () => false,
    check: <T>(kind: CheckKind) => (kind === "git" ? gitResult as CheckResult<T> | null
      : kind === "projconf" ? { kind, at: "2026-12-04T10:00:00Z", ok: true, data: CONFIG as T, lastGood: null } : null),
    requestCheck: (kind) => { requested.push(kind); },
    run: () => Promise.reject(new Error("no runs on Finish")),
    askConfirm: () => "c1", confirmData: () => null, clicked: false,
    ref: (file) => "ref:" + path.basename(file), refresh: () => undefined, memory: {}, kept,
    ...(options.git === false ? {} : { git: fakeGit }),
  };
  const state = () => controller.state(ctx) as FinishView;
  const op = async (name: string, args: unknown = null) => { await controller.handle(name, args, ctx); await reread(); };
  return { ctx, kept, opened, requested, state, op, reread };
}

/** Replace the settings check's answer (null: not answered yet); the other checks stay as the harness made them. */
function withProjconf(ctx: TabContext, answer: { ok: boolean; data: unknown } | null): void {
  const before = ctx.check;
  ctx.check = <T>(kind: CheckKind) => (kind !== "projconf" ? before<T>(kind)
    : answer && { kind, at: "2026-12-04T10:00:00Z", lastGood: null, ...answer } as CheckResult<T>);
}

describe("finish tab", () => {
  it("on a read-only project offers no commit or push, ignores those clicks, and counts nothing", async () => {
    const dir = await tempRepo();
    write(dir, "lib/l10n/app_fr.arb", "{}\n");
    const h = await harness(dir);
    const before = h.ctx.check;
    const data = { ...review({}), approval: { approved: true, name: "p", protected: true as const } };
    h.ctx.check = <T>(kind: CheckKind) => (kind === "review"
      ? { kind, at: "2026-12-04T10:00:00Z", ok: true, data, lastGood: null } as unknown as CheckResult<T> : before<T>(kind));
    const s = h.state();
    assert.deepEqual([s.readOnly, s.push, s.last, s.files.length], [true, null, null, 1]);
    assert.equal(controller.count!(h.ctx), null);
    const head = (await run(["status", "--porcelain"], dir)).stdout;
    await h.op("commit", { message: "m" });
    assert.equal((await run(["status", "--porcelain"], dir)).stdout, head);
    assert.equal(h.state().note, null);
  });

  // Regression: sets listed only in the settings (detection cannot guess their names) were never listed, so the
  // tab said every translation file matched the last commit while Git showed them changed and untracked.
  it("lists files that only the settings' patterns name, and parked.jsonl with the history files", async () => {
    const dir = await tempRepo();
    write(dir, "dashboard/strings.en.json", "{}\n");
    write(dir, "dashboard/strings.ar.json", "{}\n");
    write(dir, "dashboard/strings/finish.ar.json", "{}\n");
    write(dir, "dashboard/strings/finish.en.json", "{}\n");
    write(dir, ".saropa/translate/parked.jsonl", "{}\n");
    const h = await harness(dir);
    const settings = { ...CONFIG, config: { resources: [
      { source: "dashboard/strings.en.json", pattern: "dashboard/strings.{file_tag}.json" },
      { source: "dashboard/strings/finish.en.json", pattern: "dashboard/strings/finish.{file_tag}.json" }] } } as unknown as ProjectConfig;
    withProjconf(h.ctx, { ok: true, data: settings });
    const s = h.state();
    assert.equal(s.patterns, "ok");
    assert.deepEqual(s.files.map((f) => f.path), ["dashboard/strings.ar.json", "dashboard/strings/finish.ar.json"]);
    assert.deepEqual(s.history.map((f) => f.path), [".saropa/translate/parked.jsonl"]);
  });

  it("says when the patterns are not known, and when a run or a helper job is writing", async () => {
    const dir = await tempRepo();
    write(dir, ".saropa/translate/levels.jsonl", "{}\n");
    const h = await harness(dir);
    assert.equal(h.state().writing, false);
    h.ctx.writing = () => ({ all: false, locales: ["ar"] });
    assert.equal(h.state().writing, true);
    h.ctx.writing = () => ({ all: false, locales: [] });
    const job = { job_id: "1", project: "p", locales: ["ar"], state: "queued", done: 0, failed: 0, total: 1 };
    h.ctx.jobs = () => [job, { ...job, project: "other", state: "running" }];
    assert.equal(h.state().writing, false);
    h.ctx.jobs = () => [{ ...job, state: "running" }];
    assert.equal(h.state().writing, true);
    // No settings answer yet, a failed one, a damaged file and no pattern at all: never "ok".
    withProjconf(h.ctx, null);
    assert.equal(h.state().patterns, "reading");
    // The history files need no pattern.
    assert.equal(h.state().history.length, 1);
    withProjconf(h.ctx, { ok: false, data: null });
    assert.equal(h.state().patterns, "failed");
    withProjconf(h.ctx, { ok: true, data: { ...CONFIG, error: { reason_key: "projconf.refused.unreadable", reason: "bad file" },
      saved: { exists: true, file: ".saropa/translate/config.yaml", in_hub: false } } });
    assert.equal(h.state().patterns, "unreadable");
    assert.deepEqual(h.state().settingsFile,
      { name: ".saropa/translate/config.yaml", inHub: false, copyDamaged: false, ref: "ref:config.yaml" });
    assert.deepEqual(h.state().patternsError, { line: "bad file", logRef: null, problems: [], at: null });
    // A line the reader gave is passed on, and the file opens there.
    const refs: [string, number | undefined][] = [];
    const plainRef = h.ctx.ref;
    h.ctx.ref = (file, line) => { refs.push([path.basename(file), line]); return plainRef(file, line); };
    withProjconf(h.ctx, { ok: true, data: { ...CONFIG, saved: { exists: true, file: ".saropa/translate/config.yaml", in_hub: false },
      error: { reason_key: "projconf.refused.unreadable", reason: "bad file", problems: ["Expecting value"], line: 3, column: 5 } } });
    assert.deepEqual(h.state().patternsError, { line: "bad file", logRef: null, problems: ["Expecting value"], at: { line: 3, column: 5 } });
    assert.deepEqual(refs.at(-1), ["config.yaml", 3]);
    h.ctx.ref = plainRef;
    // The tool's copy damaged: its own path is what opens.
    withProjconf(h.ctx, { ok: true, data: { ...CONFIG, saved: { exists: false, file: null, in_hub: true },
      error: { reason_key: "projconf.refused.unreadable", reason: "bad file", copy_path: path.join(dir, "copy_of_p.json") } } });
    assert.deepEqual(h.state().settingsFile, { name: null, inHub: true, copyDamaged: true, ref: "ref:copy_of_p.json" });
    withProjconf(h.ctx, { ok: true, data: { ...CONFIG, detected: { ...CONFIG.detected, resources: [] } } });
    assert.equal(h.state().patterns, "none");
  });

  // Regression: {file_tag} matches any name, so a settings pattern listed the person's own web/manifest.json.
  it("lists only files whose captured name can be a language, or is a tag the settings spell", async () => {
    const dir = await tempRepo();
    for (const name of ["en", "de", "pt_BR", "klingon", "manifest", "app", "web", "log", "my-config", "pirate", "dev"]) {
      write(dir, `web/${name}.json`, "{}\n");
    }
    const h = await harness(dir);
    const settings = { detected: { locales: [], resources: [], candidates: [] }, names: {},
      config: { locales: ["tlh", "dev"], file_tags: { tlh: ["klingon"] }, language_names: { pirate: "Pirate" },
        resources: [{ source: "web/en.json", pattern: "web/{file_tag}.json" }] } };
    withProjconf(h.ctx, { ok: true, data: settings });
    // klingon (a file spelling), pirate (a named language) and dev (a listed one) are declared, so they stay.
    assert.deepEqual(h.state().files.map((f) => f.path),
      ["web/de.json", "web/dev.json", "web/klingon.json", "web/pirate.json", "web/pt_BR.json"]);
  });

  // Regression: the helper names jobs by the registry name; a multi-write click has gaps with no live run; and the
  // redraw at a job's end used the Git read from before its last writes.
  it("follows a job under the registered name and a writing click, and reads Git again before calling files settled", async () => {
    const dir = await tempRepo();
    const h = await harness(dir);
    withProjconf(h.ctx, { ok: true, data: { ...CONFIG, registered_name: "registered_name" } });
    h.ctx.writingAction = () => true;
    assert.equal(h.state().writing, true);
    h.ctx.writingAction = () => false;
    const job = { job_id: "1", project: "Registered_Name", locales: ["ar"], state: "running", done: 0, failed: 0, total: 1 };
    // The folder's own name belongs to some other listed project once the registered name is known.
    h.ctx.jobs = () => [{ ...job, project: "p" }];
    await new Promise((resolve) => setTimeout(resolve, 5));
    assert.equal(h.state().writing, false);
    await new Promise((resolve) => setTimeout(resolve, 5));
    await h.reread();
    h.requested.length = 0;
    h.ctx.jobs = () => [job];
    assert.equal(h.state().writing, true);
    // The job ends: the Git read in hand began before that, so the tab waits and asks for another.
    h.ctx.jobs = () => [];
    await new Promise((resolve) => setTimeout(resolve, 5));
    const ended = h.state();
    assert.deepEqual([ended.writing, ended.rereading], [false, true]);
    assert.deepEqual(h.requested, ["git"]);
    // A redraw with the same read still waits, without asking twice.
    assert.equal(h.state().rereading, true);
    assert.deepEqual(h.requested, ["git"]);
    await new Promise((resolve) => setTimeout(resolve, 5));
    await h.reread();
    assert.equal(h.state().rereading, false);
  });

  // A job that started and ended while the tab was never drawn left no trace in the tab, so an older read stood.
  it("reads Git again for an end it never watched, and waits past a read that was already under way", async () => {
    const dir = await tempRepo();
    const h = await harness(dir);
    /** A good Git answer that began and ended at the given times. */
    let read = { startedAt: new Date(Date.now() - 60_000), at: new Date(Date.now() - 59_000) };
    const before = h.ctx.check;
    h.ctx.check = <T>(kind: CheckKind) => {
      const result = before<T>(kind);
      return kind === "git" && result ? { ...result, startedAt: read.startedAt.toISOString(), at: read.at.toISOString() } : result;
    };
    const done = { job_id: "2", project: "p", locales: ["ar"], state: "done", done: 1, failed: 0, total: 1,
      updated_at: new Date(Date.now() - 10_000).toISOString() };
    // Another project's ended job is none of this tab's.
    h.ctx.endedJobs = () => [{ ...done, project: "other" }];
    assert.equal(h.state().rereading, false);
    h.ctx.endedJobs = () => [done];
    assert.equal(h.state().rereading, true);
    assert.deepEqual(h.requested, ["git"]);
    // The read in flight when the job ended: it finished after the end but began before it.
    read = { startedAt: new Date(Date.now() - 20_000), at: new Date() };
    assert.equal(h.state().rereading, true);
    assert.deepEqual(h.requested, ["git", "git"]);
    read = { startedAt: new Date(), at: new Date() };
    assert.equal(h.state().rereading, false);
    // A run or click this window saw end counts the same way; a stamp far ahead is never waited for.
    h.ctx.endedJobs = () => [{ ...done, updated_at: new Date(Date.now() + 3_600_000).toISOString() }];
    assert.equal(h.state().rereading, false);
    h.ctx.writeEndedAt = () => Date.now() + 500;
    assert.equal(h.state().rereading, true);
    assert.equal(h.requested.length, 3);
  });

  it("counts a paused job that wrote, keeps the window's own end time, and stops waiting after a failed read", async () => {
    const dir = await tempRepo();
    const h = await harness(dir);
    const job = { job_id: "3", project: "p", locales: ["ar"], state: "paused", done: 2, failed: 0, total: 5,
      updated_at: new Date(Date.now() + 100).toISOString() };
    h.ctx.jobs = () => [{ ...job, done: 0 }];
    assert.equal(h.state().rereading, false);
    h.ctx.jobs = () => [job];
    assert.equal(h.state().rereading, true);
    await new Promise((resolve) => setTimeout(resolve, 1200));
    await h.reread();
    assert.equal(h.state().rereading, false);
    // Watched while writing; the window stamps the end, and a read made after it stands however late the tab looks.
    h.ctx.jobs = () => [];
    h.ctx.writing = () => ({ all: true, locales: [] });
    assert.equal(h.state().writing, true);
    h.ctx.writing = () => ({ all: false, locales: [] });
    const end = Date.now() + 1;
    h.ctx.writeEndedAt = () => end;
    await new Promise((resolve) => setTimeout(resolve, 5));
    await h.reread();
    await new Promise((resolve) => setTimeout(resolve, 5));
    assert.equal(h.state().rereading, false);
    // A read that began after the end and failed: nothing more is under way.
    h.ctx.writeEndedAt = () => Date.now();
    const before = h.ctx.check;
    h.ctx.check = <T>(kind: CheckKind) => (kind !== "git" ? before<T>(kind)
      : { kind, at: new Date(Date.now() + 10).toISOString(), ok: false, data: null, lastGood: null,
        error: { line: "no" } } as unknown as CheckResult<T>);
    assert.equal(h.state().rereading, false);
  });

  it("lists the changed translation files ticked and the history files unticked, with a prefilled message", async () => {
    const dir = await tempRepo();
    write(dir, "lib/l10n/app_fr.arb", "{\"hello\": \"Salut\"}\n");
    write(dir, ".saropa/translate/levels.jsonl", "{}\n");
    write(dir, "lib/main.dart", "code\n");
    const h = await harness(dir);
    const s = h.state();
    assert.equal(s.status, "ok");
    assert.equal(s.branch, "main");
    assert.deepEqual(s.files, [{ path: "lib/l10n/app_fr.arb", change: "modified", language: "French", ticked: true }]);
    assert.deepEqual(s.history, [{ path: ".saropa/translate/levels.jsonl", change: "untracked", language: null, ticked: false }]);
    assert.equal(s.message, "Update translations: French");
    assert.deepEqual(s.settings, { commitAfterReview: false, pushAfterCommit: false, canSave: true });
    // UX redesign 7.1 ("Commit 3"): the sidebar and tab strip count the changed translation files, not history files.
    assert.equal(controller.count(h.ctx), 1);
    // Without Git there is nothing to count, so no number may show.
    assert.equal(controller.count((await harness(dir, { git: false })).ctx), null);
  });

  it("Show Changes opens VS Code's diff for a listed file only", async () => {
    const dir = await tempRepo();
    write(dir, "lib/l10n/app_fr.arb", "{}\n");
    const h = await harness(dir);
    await h.op("diff", { path: "lib/l10n/app_fr.arb" });
    assert.equal(h.opened.length, 1);
    assert.ok(h.opened[0].endsWith("app_fr.arb"));
    await h.op("diff", { path: "README.md" });
    assert.equal(h.opened.length, 1);
    assert.equal(h.state().note?.code, "stale");
  });

  it("commits the ticked files with the typed message, then offers Undo Commit, which takes it back", async () => {
    const dir = await tempRepo();
    write(dir, "lib/l10n/app_fr.arb", "{\"hello\": \"Salut\"}\n");
    write(dir, ".saropa/translate/levels.jsonl", "{}\n");
    const h = await harness(dir);
    await h.op("tick", { path: ".saropa/translate/levels.jsonl", on: true });
    await h.op("commit", { message: "French by hand", paths: [".saropa/translate/levels.jsonl", "lib/l10n/app_fr.arb"] });
    assert.equal(h.state().note?.code, "committed");
    assert.equal(await git(dir, "log", "-1", "--format=%s"), "French by hand");
    assert.ok(h.requested.includes("git"));
    const s = h.state();
    assert.equal(s.files.length, 0);
    // Nothing left to commit: the Commit row shows no number.
    assert.equal(controller.count(h.ctx), null);
    assert.equal(s.last?.message, "French by hand");
    assert.equal(s.last?.canUndo, true);
    // No remote: Push says so instead of offering a button that cannot work.
    assert.deepEqual(s.push, { target: null, ahead: null });
    await h.op("undo");
    assert.equal(h.state().note?.code, "undone");
    assert.equal(await git(dir, "log", "-1", "--format=%s"), "start");
    assert.equal(h.state().files.length, 1);
  });

  it("a list that changed since it was drawn is drawn again instead of committed", async () => {
    const dir = await tempRepo();
    write(dir, "lib/l10n/app_fr.arb", "{}\n");
    const h = await harness(dir);
    await h.op("commit", { message: "m", paths: ["lib/l10n/app_fr.arb", "lib/l10n/app_de.arb"] });
    assert.equal(h.state().note?.code, "stale");
    assert.equal(await git(dir, "log", "-1", "--format=%s"), "start");
  });

  it("pushes to the remote on its own click", async () => {
    const remote = await tempRepo({ bare: true });
    const dir = await tempRepo();
    await git(dir, "remote", "add", "origin", remote);
    write(dir, "lib/l10n/app_fr.arb", "{}\n");
    const h = await harness(dir);
    await h.op("commit", { message: "m", paths: ["lib/l10n/app_fr.arb"] });
    assert.deepEqual(h.state().push, { target: "origin/main", ahead: null });
    await h.op("push");
    assert.deepEqual(h.state().note, { code: "pushed", text: "origin/main" });
    const s = h.state();
    assert.equal(s.push, null);
    assert.equal(s.last?.pushed, true);
    assert.equal(s.last?.canUndo, false);
  });

  // The switches are on Setup > Languages' Git card now (UI plan 4.3a); it saves through saveGitSetting.
  it("saves the two choices per project and drops a waiting run when the automatic commit is turned off", async () => {
    const dir = await tempRepo();
    const h = await harness(dir);
    assert.equal(saveGitSetting(h.ctx, "commitAfterReview", true), true);
    assert.equal(saveGitSetting(h.ctx, "pushAfterCommit", true), true);
    assert.deepEqual(h.kept.get(keptKey("settings", dir)), { commitAfterReview: true, pushAfterCommit: true });
    assert.deepEqual(h.state().settings, { commitAfterReview: true, pushAfterCommit: true, canSave: true });
    h.kept.set(keptKey("pending", dir), { endedAt: "2026-12-04T10:00:00Z" });
    assert.equal(saveGitSetting(h.ctx, "commitAfterReview", false), true);
    assert.equal(h.kept.get(keptKey("pending", dir)), undefined);
    assert.equal(saveGitSetting(h.ctx, "somethingElse", true), false);
    assert.equal(saveGitSetting(h.ctx, "pushAfterCommit", "yes"), false);
    // The old op is gone from Finish: it saves nothing.
    await h.op("setting", { key: "pushAfterCommit", on: false });
    assert.deepEqual(h.kept.get(keptKey("settings", dir)), { commitAfterReview: false, pushAfterCommit: true });
  });

  it("Change in Languages opens Setup > Languages", async () => {
    const dir = await tempRepo();
    const h = await harness(dir);
    const went: string[] = [];
    h.ctx.open = (tab) => { went.push(tab); };
    await h.op("openLanguages");
    assert.deepEqual(went, ["languages"]);
  });

  it("states without Git: no host, and not a repository", async () => {
    const dir = await tempRepo();
    assert.equal((await harness(dir, { git: false })).state().status, "no_host");
    const h = await harness(dir);
    const ctx = { ...h.ctx, check: <T>(kind: CheckKind) => (kind === "git" ? { kind, at: "x", ok: true, lastGood: null,
      data: { state: "no_repo", prefix: "", branch: null, head: null, upstream: null, ahead: null, remotes: [], entries: [] } } as CheckResult<T> : null) };
    assert.equal((controller.state(ctx) as FinishView).status, "no_repo");
  });

  it("the message names up to four languages, then counts them", () => {
    const f = (tag: string) => ({ path: tag, change: "modified" as const, tag });
    assert.equal(defaultMessage(t, [f("fr"), f("de")], { fr: "French", de: "German" }), "Update translations: French, German");
    assert.equal(defaultMessage(t, ["a", "b", "c", "d", "e"].map(f), {}), "Update translations in 5 languages");
  });
});

describe("automatic commit after review", () => {
  /** The automatic commit over a repository, with a Review answer the test sets. */
  async function auto(dir: string, settings: { commitAfterReview: boolean; pushAfterCommit?: boolean },
                      extra: { writing?: () => boolean; narrowed?: (folder: string) => boolean; preparing?: (folder: string) => boolean; changed?: () => void; git?: () => typeof run } = {}) {
    const kept = store();
    kept.set(keptKey("settings", dir), settings);
    let reviewResult: CheckResult<ReviewCheck> | null = null;
    const requested: string[] = [];
    const a = new AutoCommit({ t, kept, git: () => run, folder: () => dir, now: () => new Date(), log: () => undefined, changed: () => undefined,
      requestCheck: (kind) => { requested.push(kind); }, ...extra,
      check: <T>(kind: CheckKind) => (kind === "review" ? reviewResult as CheckResult<T> | null
        : kind === "projconf" ? { kind, at: "x", ok: true, data: CONFIG as T, lastGood: null } : null) });
    const setReview = (data: ReviewCheck, startedAt: string) => {
      reviewResult = { kind: "review", at: startedAt, startedAt, ok: true, data, lastGood: null };
    };
    return { a, kept, setReview, requested };
  }
  const ended = (id: string, endedAt: string): RunState => ({ id, tab: "translate", label: "Translate", phase: "done", startedAt: endedAt, endedAt,
    writesTranslations: true });

  // Fix: the steps before a translation run end "done" on the Translate screen; nothing is translated yet.
  it("the end of the steps before a translation run leaves nothing to commit", async () => {
    const dir = await tempRepo();
    write(dir, "lib/l10n/app_fr.arb", "{}\n");
    const x = await auto(dir, { commitAfterReview: true });
    x.a.runChanged({ ...ended("r1", "2026-12-04T10:00:00.000Z"), beforeTranslation: true });
    x.setReview(review({}), "2026-12-04T10:01:00.000Z");
    await x.a.attempt();
    assert.equal(await git(dir, "log", "-1", "--format=%s"), "start");
    assert.equal(x.kept.get(keptKey("pending", dir)), undefined);
  });

  // The project's own cleanup must run before its commit check sees the files.
  it("waits for the steps before the commit; a failed one stops the commit and says which", async () => {
    const dir = await tempRepo();
    write(dir, "lib/l10n/app_fr.arb", "{}\n");
    let owed = true;
    const x = await auto(dir, { commitAfterReview: true }, { preparing: () => owed });
    x.a.runChanged(ended("r1", "2026-12-04T10:00:00.000Z"));
    x.setReview(review({}), "2026-12-04T10:01:00.000Z");
    await x.a.attempt();
    assert.equal(await git(dir, "log", "-1", "--format=%s"), "start", "held while the cleanup is owed");
    owed = false;
    x.a.prepared(dir, "Clean: Failed");
    await x.a.attempt();
    assert.equal(await git(dir, "log", "-1", "--format=%s"), "start");
    const failed = (x.kept.get(keptKey("pending", dir)) as { failed: { message: string; step?: boolean } }).failed;
    assert.deepEqual([failed.message, failed.step], ["Clean: Failed", true]);
    // The next write's cleanup goes well: its commit is made.
    x.a.runChanged(ended("r2", "2026-12-04T10:02:00.000Z"));
    x.setReview(review({}), "2026-12-04T10:03:00.000Z");
    await x.a.attempt();
    assert.equal(await git(dir, "log", "-1", "--format=%s"), "Update translations: French");
  });

  it("does nothing for a project that did not turn it on", async () => {
    const dir = await tempRepo();
    write(dir, "lib/l10n/app_fr.arb", "{}\n");
    const x = await auto(dir, { commitAfterReview: false });
    x.a.runChanged(ended("r1", "2026-12-04T10:00:00.000Z"));
    x.setReview(review({}), "2026-12-04T10:01:00.000Z");
    await x.a.attempt();
    assert.equal(await git(dir, "log", "-1", "--format=%s"), "start");
    assert.equal(x.kept.get(keptKey("pending", dir)), undefined);
  });

  // Owner ruling: review is optional, so texts listed there never hold the commit.
  it("commits though Review lists texts, and only the translation files", async () => {
    const dir = await tempRepo();
    write(dir, "lib/l10n/app_fr.arb", "{}\n");
    write(dir, "README.md", "changed\n");
    const x = await auto(dir, { commitAfterReview: true });
    x.a.runChanged(ended("r1", "2026-12-04T10:00:00.000Z"));
    x.setReview(review({ fr: 3, "": 1 }), "2026-12-04T10:01:00.000Z");
    await x.a.attempt();
    assert.deepEqual((await git(dir, "show", "--name-only", "--format=", "HEAD")).split("\n"), ["lib/l10n/app_fr.arb"]);
    assert.equal(x.kept.get(keptKey("pending", dir)), undefined);
  });

  it("pushes after committing when asked, and records a refused commit without retrying it", async () => {
    const remote = await tempRepo({ bare: true });
    const dir = await tempRepo();
    await git(dir, "remote", "add", "origin", remote);
    write(dir, "lib/l10n/app_fr.arb", "{}\n");
    const x = await auto(dir, { commitAfterReview: true, pushAfterCommit: true });
    x.a.runChanged(ended("r1", "2026-12-04T10:00:00.000Z"));
    x.setReview(review({}), "2026-12-04T10:01:00.000Z");
    await x.a.attempt();
    assert.equal(await git(remote, "log", "-1", "--format=%s", "main"), "Update translations: French");
    assert.equal((x.kept.get(keptKey("last", dir)) as { push: { state: string } }).push.state, "pushed");
    // A hook that refuses: the refusal is kept and not tried again by the next Review check.
    const hooks = await git(dir, "config", "core.hooksPath");
    // Executable: git skips a hook without the execute bit on Linux and macOS (Windows has no such bit).
    fs.writeFileSync(path.join(hooks, "pre-commit"), "#!/bin/sh\necho 'no commits today' >&2\nexit 1\n", { mode: 0o755 });
    write(dir, "lib/l10n/app_de.arb", "{}\n");
    x.a.runChanged(ended("r2", "2026-12-04T11:00:00.000Z"));
    x.setReview(review({}), "2026-12-04T11:01:00.000Z");
    await x.a.attempt();
    const pending = x.kept.get(keptKey("pending", dir)) as { failed: { message: string } };
    assert.match(pending.failed.message, /no commits today/);
    fs.rmSync(path.join(hooks, "pre-commit"));
    await x.a.attempt();
    assert.equal(await git(dir, "log", "-1", "--format=%s"), "Update translations: French");
  });

  // Writes from Problems are followed too (W9: Overview's writes run from Problems now), and only the written
  // languages' files are taken.
  it("commits what a Problems write changed, and no file the tool did not write", async () => {
    for (const tab of ["problems"] as const) {
      const dir = await tempRepo();
      write(dir, "lib/l10n/app_fr.arb", "{\"hello\": \"Salut\"}\n");
      // A hand edit in a language the run did not write stays for the person.
      write(dir, "lib/l10n/app_de.arb", "{}\n");
      const x = await auto(dir, { commitAfterReview: true });
      x.a.runChanged({ ...ended("r1", "2026-12-04T10:00:00.000Z"), tab, wrote: ["fr"] });
      x.setReview(review({}), "2026-12-04T10:01:00.000Z");
      await x.a.attempt();
      assert.deepEqual((await git(dir, "show", "--name-only", "--format=", "HEAD")).split("\n"), ["lib/l10n/app_fr.arb"]);
      assert.match(await git(dir, "status", "--porcelain", "--untracked-files=all"), /app_de\.arb/);
      assert.equal(x.kept.get(keptKey("pending", dir)), undefined);
    }
  });

  // Owner ruling: one commit for all the languages, so the project's commit check runs once.
  it("keeps the languages of earlier row writes and commits them together", async () => {
    const dir = await tempRepo();
    write(dir, "lib/l10n/app_fr.arb", "{}\n");
    write(dir, "lib/l10n/app_de.arb", "{}\n");
    const x = await auto(dir, { commitAfterReview: true });
    x.a.runChanged({ ...ended("r1", "2026-12-04T10:00:00.000Z"), tab: "problems", wrote: ["fr"] });
    x.a.runChanged({ ...ended("r2", "2026-12-04T10:00:01.000Z"), tab: "problems", wrote: ["de"] });
    await x.a.attempt();
    assert.equal(await git(dir, "rev-list", "--count", "HEAD"), "2", "start plus one commit for both languages");
    assert.equal(x.kept.get(keptKey("pending", dir)), undefined);
  });

  it("makes one commit for every language of a run, running the commit check once, and Undo takes it back whole", async () => {
    const dir = await tempRepo();
    write(dir, "lib/l10n/app_fr.arb", "{}\n");
    write(dir, "lib/l10n/app_de.arb", "{}\n");
    const hooks = await git(dir, "config", "core.hooksPath");
    // The check leaves one line per time it runs.
    fs.writeFileSync(path.join(hooks, "pre-commit"), "#!/bin/sh\necho ran >> .git/check-runs\n", { mode: 0o755 });
    const x = await auto(dir, { commitAfterReview: true });
    x.a.runChanged(ended("r1", "2026-12-04T10:00:00.000Z"));
    await x.a.attempt();
    // Without the settings answer nothing happens; the harness gives it, so the commit is made.
    assert.equal(await git(dir, "rev-list", "--count", "HEAD"), "2");
    assert.equal(fs.readFileSync(path.join(dir, ".git", "check-runs"), "utf8").trim(), "ran");
    assert.deepEqual((await git(dir, "show", "--name-only", "--format=", "HEAD")).split("\n"),
      ["lib/l10n/app_de.arb", "lib/l10n/app_fr.arb"]);
    assert.equal(await git(dir, "log", "-1", "--format=%s"), "Update translations: German, French");
    const last = x.kept.get(keptKey("last", dir)) as { files: string[]; earlier?: unknown };
    assert.equal(last.files.length, 2);
    assert.equal(last.earlier, undefined);
  });

  // Earlier review fix: a click's commit begun while the automatic one prepared was recorded as its failure.
  it("leaves the run waiting when a click's commit begins while it prepares", async () => {
    const dir = await tempRepo();
    write(dir, "lib/l10n/app_fr.arb", "{}\n");
    write(dir, "README.md", "by hand\n");
    let click: Promise<unknown> | null = null;
    // The click's commit is held until the automatic try ended: a fast git finished it first, so nothing was under way.
    let release = (): void => undefined;
    const tried = new Promise<void>((resolve) => { release = resolve; });
    const held: typeof run = async (args, cwd, options) => {
      if (args.includes("commit")) {
        await tried;
      }
      return run(args, cwd, options);
    };
    const clicking: typeof run = async (args, cwd, options) => {
      // The line-ending look is the last step before the automatic commit starts.
      if (args.includes("ls-files") && !click) {
        click = commitFiles(held, dir, [{ path: "README.md", change: "modified", tag: null }], "by hand");
      }
      return run(args, cwd, options);
    };
    const x = await auto(dir, { commitAfterReview: true }, { git: () => clicking });
    x.a.runChanged(ended("r1", "2026-12-04T10:00:00.000Z"));
    await x.a.attempt();
    release();
    await click;
    const pending = x.kept.get(keptKey("pending", dir)) as { failed?: unknown };
    assert.ok(pending && !pending.failed, "still waiting, not refused");
  });

  // A commit check slower than the limit ended every automatic commit the same way, run after run.
  it("gives the project the long limit after a commit check ran past the usual one", async () => {
    const dir = await tempRepo();
    write(dir, "lib/l10n/app_fr.arb", "{}\n");
    const limits: number[] = [];
    const slow: typeof run = async (args, cwd, options) => {
      if (!args.includes("commit")) {
        return run(args, cwd, options);
      }
      limits.push(options?.timeoutMs ?? 0);
      return { code: null, stdout: "", stderr: "", reason: "timeout" };
    };
    const x = await auto(dir, { commitAfterReview: true }, { git: () => slow });
    for (const id of ["r1", "r2"]) {
      x.a.runChanged(ended(id, "2026-12-04T10:00:00.000Z"));
      await x.a.attempt();
    }
    assert.deepEqual(limits, [600_000, 3_600_000]);
    assert.equal((x.kept.get(keptKey("pending", dir)) as { failed: { minutes: number } }).failed.minutes, 60);
  });

  // The automatic commit had no Stop: a long commit check could only be waited out.
  it("can be stopped while its commit check runs, and is not retried by itself", async () => {
    const dir = await tempRepo();
    write(dir, "lib/l10n/app_fr.arb", "{}\n");
    const hooks = await git(dir, "config", "core.hooksPath");
    fs.writeFileSync(path.join(hooks, "pre-commit"), "#!/bin/sh\nsleep 30\n", { mode: 0o755 });
    let changes = 0;
    const x = await auto(dir, { commitAfterReview: true }, { changed: () => {
      // The redraw after the commit is recorded as under way is where the screen offers Stop.
      if (committingSince(dir) && changes++ === 0) {
        setTimeout(() => stopCommit(dir), 300);
      }
    } });
    x.a.runChanged(ended("r1", "2026-12-04T10:00:00.000Z"));
    await x.a.attempt();
    assert.equal((x.kept.get(keptKey("pending", dir)) as { failed: { stopped?: boolean } }).failed.stopped, true);
    assert.equal(committingSince(dir), null);
    assert.equal(await git(dir, "log", "-1", "--format=%s"), "start");
  });

  // CRLF to LF, only for the committed files, only where the repository does not store CRLF.
  it("normalizes CRLF line endings of the committed files before the commit", async () => {
    const dir = await tempRepo();
    write(dir, "lib/l10n/app_fr.arb", "{\r\n\"a\": \"b\"\r\n}\r\n");
    const x = await auto(dir, { commitAfterReview: true });
    x.a.runChanged(ended("r1", "2026-12-04T10:00:00.000Z"));
    x.setReview(review({}), "2026-12-04T10:01:00.000Z");
    await x.a.attempt();
    assert.equal(fs.readFileSync(path.join(dir, "lib/l10n/app_fr.arb"), "utf8"), "{\n\"a\": \"b\"\n}\n");
    assert.equal(await git(dir, "log", "-1", "--format=%s"), "Update translations: French");
  });

  // The regenerated baseline goes into the first checkpoint, but only when a before-commit step makes it.
  it("commits a regenerated lint baseline with the translations when a before-commit step makes it", async () => {
    for (const withStep of [true, false]) {
      const dir = await tempRepo();
      write(dir, "lib/l10n/app_fr.arb", "{}\n");
      write(dir, LINT_BASELINE_FILE, "total: 1\n");
      const kept = store();
      kept.set(keptKey("settings", dir), { commitAfterReview: true });
      const steps = { steps: withStep ? [{ name: "Baseline", command: "python scripts/audit/lint/lint_baseline_generate.py", when: "before_commit", script: null }] : [] };
      const reviewResult = { kind: "review", at: "x", startedAt: "2026-12-04T10:01:00.000Z", ok: true, data: review({}), lastGood: null };
      const a = new AutoCommit({ t, kept, git: () => run, folder: () => dir, now: () => new Date(), log: () => undefined, changed: () => undefined,
        requestCheck: () => undefined,
        check: <T>(kind: CheckKind) => (kind === "review" ? reviewResult as unknown as CheckResult<T>
          : kind === "projconf" ? { kind, at: "x", ok: true, data: CONFIG as T, lastGood: null }
          : kind === "after_run" ? { kind, at: "x", ok: true, data: steps as unknown as T, lastGood: null } : null) });
      a.runChanged(ended("r1", "2026-12-04T10:00:00.000Z"));
      await a.attempt();
      const files = (await git(dir, "show", "--name-only", "--format=", "HEAD")).split("\n");
      assert.deepEqual(files, withStep ? ["lib/l10n/app_fr.arb", LINT_BASELINE_FILE] : ["lib/l10n/app_fr.arb"]);
    }
  });

  // A translation run also writes rule-made region files; their languages join what the run wrote
  // (runService.addRuleLocales), so the commit must take those files too.
  it("commits the regional files a translation run wrote by rules", async () => {
    const dir = await tempRepo();
    write(dir, "lib/l10n/app_fr.arb", "{}\n");
    write(dir, "lib/l10n/app_en_GB.arb", "{}\n");
    const x = await auto(dir, { commitAfterReview: true });
    x.a.runChanged({ ...ended("r1", "2026-12-04T10:00:00.000Z"), wrote: ["fr", "en-GB"] });
    x.setReview(review({}), "2026-12-04T10:01:00.000Z");
    await x.a.attempt();
    const committed = (await git(dir, "log", "--name-only", "--format=")).split("\n").filter((l) => l.startsWith("lib/l10n/"));
    assert.ok(committed.includes("lib/l10n/app_en_GB.arb"), committed.join());
    assert.equal(await git(dir, "status", "--porcelain", "--", "lib/l10n"), "");
  });

  it("matches a language the settings spell differently in file names", () => {
    const file = { path: "res/values-pt-rBR/strings.xml", change: "modified" as const, tag: "pt-rBR" };
    assert.equal(writtenFiles([file], ["pt-BR"], { "pt-BR": ["pt-rBR"] }).length, 1);
    assert.equal(writtenFiles([file], ["fr"], { "pt-BR": ["pt-rBR"] }).length, 0);
    assert.equal(writtenFiles([file], "all").length, 1);
  });

  it("takes only the open project's languages from a run over several projects", () => {
    const run = { ...ended("r1", "2026-12-04T10:00:00.000Z"), wrote: ["de", "fr"], wroteIn: [{ folder: "C:/one", locales: ["fr"] }] };
    assert.deepEqual(wroteIn(run, "C:/one"), ["fr"]);
    assert.equal(wroteIn(run, "C:/two"), null);
  });

  it("a write that ends while a commit is under way keeps its own record", async () => {
    const dir = await tempRepo();
    write(dir, "lib/l10n/app_fr.arb", "{}\n");
    const x = await auto(dir, { commitAfterReview: true });
    x.a.runChanged({ ...ended("r1", "2026-12-04T10:00:00.000Z"), tab: "problems", wrote: ["fr"] });
    x.setReview(review({}), "2026-12-04T10:01:00.000Z");
    const first = x.a.attempt();
    // Ends before the commit above settles.
    x.a.runChanged({ ...ended("r2", "2026-12-04T10:01:30.000Z"), tab: "problems", wrote: ["de"] });
    await first;
    assert.equal((x.kept.get(keptKey("pending", dir)) as { run: string }).run, "r2");
  });

  // Fix: the newer write's Review check landed on the busy try and was dropped, so its files waited for good.
  it("a try asked for while one is under way runs once that one ends", async () => {
    const dir = await tempRepo();
    write(dir, "lib/l10n/app_fr.arb", "{}\n");
    const x = await auto(dir, { commitAfterReview: true });
    x.a.runChanged({ ...ended("r1", "2026-12-04T10:00:00.000Z"), tab: "problems", wrote: ["fr"] });
    x.setReview(review({}), "2026-12-04T10:01:00.000Z");
    const first = x.a.attempt();
    // A second write ends and Review is read after it, all while the first commit is under way.
    write(dir, "lib/l10n/app_de.arb", "{}\n");
    x.a.runChanged({ ...ended("r2", "2026-12-04T10:01:30.000Z"), tab: "problems", wrote: ["de"] });
    x.setReview(review({}), "2026-12-04T10:02:00.000Z");
    await x.a.attempt();
    await first;
    // The follow-up try is started without a caller to await it: wait for its record to clear.
    for (let i = 0; i < 100 && x.kept.get(keptKey("pending", dir)) !== undefined; i++) {
      await new Promise((resolve) => setTimeout(resolve, 20));
    }
    assert.equal(x.kept.get(keptKey("pending", dir)), undefined);
    assert.match(await git(dir, "show", "--name-only", "--format=", "HEAD"), /app_de\.arb/);
  });

  // Finish review: a run that only read (an approval, reading a backup) leaves nothing to commit.
  it("ignores a run that wrote no translation file", async () => {
    const dir = await tempRepo();
    write(dir, "lib/l10n/app_fr.arb", "{}\n");
    const x = await auto(dir, { commitAfterReview: true });
    x.a.runChanged({ ...ended("r1", "2026-12-04T10:00:00.000Z"), writesTranslations: undefined });
    assert.equal(x.kept.get(keptKey("pending", dir)), undefined);
  });

  // A commit made while the run writes would put half a language into history.
  it("waits while a translation run is writing", async () => {
    const dir = await tempRepo();
    write(dir, "lib/l10n/app_fr.arb", "{}\n");
    let writing = true;
    const x = await auto(dir, { commitAfterReview: true }, { writing: () => writing });
    x.a.runChanged(ended("r1", "2026-12-04T10:00:00.000Z"));
    await x.a.attempt();
    assert.equal(await git(dir, "log", "-1", "--format=%s"), "start");
    writing = false;
    await x.a.attempt();
    assert.equal(await git(dir, "log", "-1", "--format=%s"), "Update translations: French");
  });

  // Finish review: with no branch checked out the commit would be lost from view; it is refused with the reason.
  it("refuses to commit with no branch checked out", async () => {
    const dir = await tempRepo();
    await git(dir, "checkout", "-q", "--detach");
    write(dir, "lib/l10n/app_fr.arb", "{}\n");
    const x = await auto(dir, { commitAfterReview: true });
    x.a.runChanged(ended("r1", "2026-12-04T10:00:00.000Z"));
    x.setReview(review({}), "2026-12-04T10:01:00.000Z");
    await x.a.attempt();
    assert.equal(await git(dir, "log", "-1", "--format=%s"), "start");
    assert.match((x.kept.get(keptKey("pending", dir)) as { failed: { message: string } }).failed.message, /No branch is checked out/);
  });

  it("turning the automatic commit off asks for a git read, so waiting steps are released at once", async () => {
    const dir = await tempRepo();
    const h = await harness(dir);
    saveGitSetting(h.ctx, "commitAfterReview", true);
    saveGitSetting(h.ctx, "commitAfterReview", false);
    assert.ok(h.requested.includes("git"));
  });
});

// ---- Check Before Every Commit (moved here from Reports, UI plan 9.1) --------------------------------------

describe("finish: the commit check", () => {
  const FIX = path.join(FIXTURES, "screens");
  const fixture = <T>(name: string): T => JSON.parse(fs.readFileSync(path.join(FIX, `${name}.json`), "utf8")) as T;
  const FOLDER = path.resolve("proj");

  /** A context with the reports check's commit check data and recorded runs and questions; no Git, no child. */
  function rig(guardChange: string | Record<string, unknown> = "guard.preview", outcome: Record<string, unknown> = {}) {
    const asked: { text: string; action: string; data?: unknown; anchor?: string; direct?: boolean }[] = [];
    const runs: { args: string[]; writesProject?: boolean }[] = [];
    const requested: string[] = [];
    let data: unknown = null;
    const reports = { folder: "r", toolReports: null, files: [], total: 0, guard: fixture("guard.absent"), guardChange: typeof guardChange === "string" ? fixture(guardChange) : guardChange,
      readme: null, gate: null, gateOptions: { everyProblem: false, missing: false, orphans: false } };
    const ctx = {
      t, tab: "finish", project: { name: "p", folder: FOLDER }, dev: false, translation: true, option: () => false,
      check: <T>(kind: CheckKind) => (kind === "reports" ? { kind, at: "x", ok: true, data: reports as T, lastGood: null } : null),
      requestCheck: (kind: CheckKind) => { requested.push(kind); },
      run: async (request: { args: string[]; writesProject?: boolean }) => {
        runs.push(request);
        return { ok: true, code: 0, reason: "exit", json: null, log: null, summary: "", ...outcome };
      },
      askConfirm: (request: { text: string; action: string; data?: unknown }) => { asked.push(request); return "c" + asked.length; },
      confirmData: () => data, clicked: true, ref: (f: string) => "ref:" + f, refresh: () => undefined, memory: {},
    } as unknown as TabContext;
    return { ctx, asked, runs, requested, state: () => controller.state(ctx) as FinishView,
      click: async () => { data = asked[asked.length - 1].data; await controller.confirm!("c1", ctx); data = null; } };
  }

  it("asks in its own card, then writes the hook only after the confirm click", async () => {
    const r = rig();
    assert.equal(r.state().guard.state, "absent");
    await controller.handle("guardInstall", null, r.ctx);
    assert.equal(r.runs.length, 0);
    assert.equal(r.asked[0].action, "Add Commit Check");
    assert.equal(r.asked[0].anchor, "guard");
    assert.equal(r.state().guard.pending, "guard_install");
    await r.click();
    assert.deepEqual(r.runs[0].args, ["guard", FOLDER, "install", "--json"]);
    assert.equal(r.runs[0].writesProject, true);
    assert.equal(r.state().guard.note?.code, "installed");
    assert.ok(r.requested.includes("reports"));
  });

  // Pins the one-click rule (owner ruling): adding or removing the hook is reversible by the opposite button, so the
  // question is marked direct and the host redeems the first click at once; without the mark a second card would
  // appear and the first click would do nothing visible.
  it("the question for adding and for removing the commit check is direct: the first click is the go-ahead", async () => {
    const add = rig();
    await controller.handle("guardInstall", null, add.ctx);
    assert.equal(add.asked.length, 1);
    assert.equal(add.asked[0].direct, true);
    // The redeemed click then writes the hook, as for a drawn card.
    await add.click();
    assert.deepEqual(add.runs[0].args, ["guard", FOLDER, "install", "--json"]);
    const preview = fixture<{ preview: Record<string, unknown> }>("guard.preview");
    const remove = rig({ ...preview, installed: true, preview: { ...preview.preview, action: "remove" } });
    await controller.handle("guardRemove", null, remove.ctx);
    assert.equal(remove.asked.length, 1);
    assert.equal(remove.asked[0].action, "Remove Commit Check");
    assert.equal(remove.asked[0].direct, true);
    await remove.click();
    assert.deepEqual(remove.runs[0].args, ["guard", FOLDER, "remove", "--json"]);
  });

  it("asks nothing when the tool would refuse, and shows the refusal before any click", async () => {
    const r = rig("guard.refused");
    await controller.handle("guardInstall", null, r.ctx);
    assert.equal(r.asked.length, 0);
    assert.equal(r.state().guard.refused[0].reason_key, "guard.refused.not_approved");
  });

  // An installed check that needs repair: one click runs install, which rewrites the script and the tool record.
  it("Repair Commit Check runs install at once, in the commit check's card", async () => {
    const r = rig();
    assert.equal(controller.anchor!("guardRepair", null, r.ctx), "guard");
    await controller.handle("guardRepair", null, r.ctx);
    assert.equal(r.asked.length, 0);
    assert.deepEqual(r.runs[0].args, ["guard", FOLDER, "install", "--json"]);
    assert.equal(r.state().guard.note?.code, "repaired");
  });

  it("anchors the commit check's clicks in its card and declares its controls", () => {
    assert.equal(controller.anchor!("guardInstall", null, {} as TabContext), "guard");
    assert.equal(controller.anchor!("oneClick", "approval:p", {} as TabContext), "guard");
    assert.equal(controller.anchor!("diff", null, {} as TabContext), null);
    assert.ok(controller.controls.some((c) => c.fn === "guard.install"));
    assert.ok(controller.checks.includes("reports"));
  });
});

// ---- Check Before Every Publish (findings surfacing item 6) ------------------------------------------------------

describe("finish: the publish check", () => {
  const FIX = path.join(FIXTURES, "screens");
  const fixture = <T>(name: string): T => JSON.parse(fs.readFileSync(path.join(FIX, `${name}.json`), "utf8")) as T;
  const FOLDER = path.resolve("publish_proj");

  /** A context whose reports check holds the publish status and preview; runs and questions are recorded. */
  function rig(status = "guard.publish.absent", change = "guard.publish.absent") {
    const asked: { text: string; action: string; data?: unknown; anchor?: string }[] = [];
    const runs: { args: string[]; writesProject?: boolean }[] = [];
    const requested: string[] = [];
    let data: unknown = null;
    const reports = { folder: "r", toolReports: null, files: [], total: 0, guard: fixture("guard.installed"), guardChange: null,
      publish: fixture(status), publishChange: fixture(change), readme: null, gate: null,
      gateOptions: { everyProblem: false, missing: false, orphans: false } };
    const ctx = {
      t, tab: "finish", project: { name: "p", folder: FOLDER }, dev: false, translation: true, option: () => false,
      check: <T>(kind: CheckKind) => (kind === "reports" ? { kind, at: "x", ok: true, data: reports as T, lastGood: null } : null),
      requestCheck: (kind: CheckKind) => { requested.push(kind); },
      run: async (request: { args: string[]; writesProject?: boolean }) => {
        runs.push(request);
        return { ok: true, code: 0, reason: "exit", json: null, log: null, summary: "" };
      },
      askConfirm: (request: { text: string; action: string; data?: unknown }) => { asked.push(request); return "c" + asked.length; },
      confirmData: () => data, clicked: true, ref: (f: string) => "ref:" + f, refresh: () => undefined, memory: {},
    } as unknown as TabContext;
    return { ctx, asked, runs, requested, state: () => controller.state(ctx) as FinishView,
      click: async () => { data = asked[asked.length - 1].data; await controller.confirm!("c1", ctx); data = null; } };
  }

  it("lists the steps, asks in its own card, then writes the step only after the confirm click", async () => {
    setPublishStep(FOLDER, null);
    const r = rig();
    const view = r.state().publish;
    assert.equal(view.state, "absent");
    assert.equal(view.step, "package.json#publish");
    assert.deepEqual(view.steps.map((s) => [s.id, s.supported]), [["package.json#publish", true], ["scripts/release.py", false]]);
    await controller.handle("publishInstall", null, r.ctx);
    assert.equal(r.runs.length, 0);
    assert.equal(r.asked[0].action, "Add Publish Check");
    assert.equal(r.asked[0].anchor, "publish");
    await r.click();
    assert.deepEqual(r.runs[0].args, ["guard", FOLDER, "install", "--target", "publish", "--json"]);
    assert.equal(r.runs[0].writesProject, true);
    assert.equal(r.state().publish.note?.code, "installed");
  });

  it("a step that cannot be changed shows its hand line and asks nothing", async () => {
    const r = rig("guard.publish.absent", "guard.publish.by-hand");
    const view = r.state().publish;
    assert.equal(view.preview?.byHand, true);
    assert.match(view.preview!.lines[0], /saropa-translate-check --publish/);
    await controller.handle("publishInstall", null, r.ctx);
    assert.equal(r.asked.length, 0);
  });

  it("the picker keeps only a listed step, reads the check again, and later runs name it", async () => {
    setPublishStep(FOLDER, null);
    const r = rig();
    await controller.handle("publishStep", { step: "not/listed.sh" }, r.ctx);
    assert.equal(publishStepOf(FOLDER), null);
    await controller.handle("publishStep", { step: "scripts/release.py" }, r.ctx);
    assert.equal(publishStepOf(FOLDER), "scripts/release.py");
    assert.ok(r.requested.includes("reports"));
    assert.deepEqual(publishArgs(FOLDER, "status"), ["guard", FOLDER, "status", "--target", "publish", "--step", "scripts/release.py", "--json"]);
    setPublishStep(FOLDER, null);
  });

  it("an older tool without the publish target reads as unknown, never as off", () => {
    const r = rig("guard.absent", "guard.preview");
    assert.equal(r.state().publish.state, "unknown");
    assert.equal(controller.anchor!("publishInstall", null, {} as TabContext), "publish");
  });
});

// Fix: Remove Git Lock deleted whatever lock existed, also one a running Git still held.
describe("finish: Remove Git Lock", () => {
  after(() => setGitLister(null));

  it("refuses while a Git program stays running or cannot be checked, and removes a leftover lock", async () => {
    const dir = await tempRepo();
    const lock = path.join(dir, ".git", "index.lock");
    fs.writeFileSync(lock, "");
    const h = await harness(dir);
    h.kept.set(keptKey("pending", dir), { endedAt: "2026-12-04T10:00:00.000Z", failed: { message: "lock", at: "x", lock } });
    for (const [list, code] of [[[4242], "lock_busy"], [null, "lock_unknown"]] as const) {
      setGitLister(async () => (list ? [...list] : null));
      await h.op("removeLock");
      assert.equal(h.state().note?.code, code);
      assert.ok(fs.existsSync(lock), "the lock stays");
    }
    // A Git that was only passing by (an editor's status read) does not block.
    let looks = 0;
    setGitLister(async () => (looks++ === 0 ? [7] : [8]));
    await h.op("removeLock");
    assert.equal(h.state().note?.code, "lock_removed");
    assert.ok(!fs.existsSync(lock));
    // The waiting run is cleared of its refusal and the check that triggers its commit is asked for.
    assert.equal((h.kept.get(keptKey("pending", dir)) as { failed?: unknown }).failed, undefined);
    assert.ok(h.requested.includes("projconf"));
  });
});
