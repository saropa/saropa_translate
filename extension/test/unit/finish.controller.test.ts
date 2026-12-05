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
import { GitData, keptKey, readGitState } from "../../src/git/finishModel";
import { RunState } from "../../src/screens/protocol";
import { FinishGit, KeptStore, TabContext } from "../../src/screens/tab";
import { FinishView, controller, saveGitSetting } from "../../src/screens/tabs/finish";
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
  // Regression: sets listed only in the settings (detection cannot guess their names) were never listed, so the
  // tab said every translation file matched the last commit while Git showed them changed and untracked.
  it("lists files that only the settings' patterns name, and parked.jsonl with the history files", async () => {
    const dir = await tempRepo();
    write(dir, "dashboard/strings.en.json", "{}\n");
    write(dir, "dashboard/strings.ar.json", "{}\n");
    write(dir, "dashboard/strings/finish.ar.json", "{}\n");
    write(dir, "dashboard/strings/finish.en.json", "{}\n");
    write(dir, ".saropa-translate/parked.jsonl", "{}\n");
    const h = await harness(dir);
    const settings = { ...CONFIG, config: { resources: [
      { source: "dashboard/strings.en.json", pattern: "dashboard/strings.{file_tag}.json" },
      { source: "dashboard/strings/finish.en.json", pattern: "dashboard/strings/finish.{file_tag}.json" }] } } as unknown as ProjectConfig;
    withProjconf(h.ctx, { ok: true, data: settings });
    const s = h.state();
    assert.equal(s.patterns, "ok");
    assert.deepEqual(s.files.map((f) => f.path), ["dashboard/strings.ar.json", "dashboard/strings/finish.ar.json"]);
    assert.deepEqual(s.history.map((f) => f.path), [".saropa-translate/parked.jsonl"]);
  });

  it("says when the patterns are not known, and when a run or a helper job is writing", async () => {
    const dir = await tempRepo();
    write(dir, ".saropa-translate/levels.jsonl", "{}\n");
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
    withProjconf(h.ctx, { ok: true, data: { ...CONFIG, error: { reason_key: "projconf.refused.unreadable", reason: "bad file" } } });
    assert.equal(h.state().patterns, "unreadable");
    withProjconf(h.ctx, { ok: true, data: { ...CONFIG, detected: { ...CONFIG.detected, resources: [] } } });
    assert.equal(h.state().patterns, "none");
  });

  it("lists the changed translation files ticked and the history files unticked, with a prefilled message", async () => {
    const dir = await tempRepo();
    write(dir, "lib/l10n/app_fr.arb", "{\"hello\": \"Salut\"}\n");
    write(dir, ".saropa-translate/levels.jsonl", "{}\n");
    write(dir, "lib/main.dart", "code\n");
    const h = await harness(dir);
    const s = h.state();
    assert.equal(s.status, "ok");
    assert.equal(s.branch, "main");
    assert.deepEqual(s.files, [{ path: "lib/l10n/app_fr.arb", change: "modified", language: "French", ticked: true }]);
    assert.deepEqual(s.history, [{ path: ".saropa-translate/levels.jsonl", change: "untracked", language: null, ticked: false }]);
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
    write(dir, ".saropa-translate/levels.jsonl", "{}\n");
    const h = await harness(dir);
    await h.op("tick", { path: ".saropa-translate/levels.jsonl", on: true });
    await h.op("commit", { message: "French by hand", paths: [".saropa-translate/levels.jsonl", "lib/l10n/app_fr.arb"] });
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
                      extra: { writing?: () => boolean; narrowed?: (folder: string) => boolean } = {}) {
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

  it("waits while Review has texts in the files' languages, then commits only the translation files", async () => {
    const dir = await tempRepo();
    write(dir, "lib/l10n/app_fr.arb", "{\"hello\": \"Salut\"}\n");
    write(dir, ".saropa-translate/levels.jsonl", "{}\n");
    const x = await auto(dir, { commitAfterReview: true });
    x.a.runChanged(ended("r1", "2026-12-04T10:00:00.000Z"));
    // A Review list read before the run ended cannot speak for it.
    x.setReview(review({}), "2026-12-04T09:59:00.000Z");
    await x.a.attempt();
    assert.equal(await git(dir, "log", "-1", "--format=%s"), "start");
    x.setReview(review({ fr: 2, de: 5 }), "2026-12-04T10:01:00.000Z");
    await x.a.attempt();
    assert.deepEqual((x.kept.get(keptKey("pending", dir)) as { waiting: unknown }).waiting, { count: 2, tags: ["fr"] });
    assert.equal(await git(dir, "log", "-1", "--format=%s"), "start");
    // Texts waiting in another language do not hold back the French file.
    x.setReview(review({ de: 5 }), "2026-12-04T10:02:00.000Z");
    await x.a.attempt();
    assert.equal(await git(dir, "log", "-1", "--format=%s"), "Update translations: French");
    assert.deepEqual((await git(dir, "show", "--name-only", "--format=", "HEAD")).split("\n"), ["lib/l10n/app_fr.arb"]);
    assert.equal((x.kept.get(keptKey("last", dir)) as { auto: boolean }).auto, true);
    assert.ok(x.requested.includes("git"));
    // The history file stays out of an automatic commit.
    assert.match(await git(dir, "status", "--porcelain", "--untracked-files=all"), /levels\.jsonl/);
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
    fs.writeFileSync(path.join(hooks, "pre-commit"), "#!/bin/sh\necho 'no commits today' >&2\nexit 1\n");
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

  it("keeps the languages of earlier row writes, and still waits for Review", async () => {
    const dir = await tempRepo();
    write(dir, "lib/l10n/app_fr.arb", "{}\n");
    write(dir, "lib/l10n/app_de.arb", "{}\n");
    const x = await auto(dir, { commitAfterReview: true });
    x.a.runChanged({ ...ended("r1", "2026-12-04T10:00:00.000Z"), tab: "problems", wrote: ["fr"] });
    x.a.runChanged({ ...ended("r2", "2026-12-04T10:00:01.000Z"), tab: "problems", wrote: ["de"] });
    x.setReview(review({ de: 1 }), "2026-12-04T10:01:00.000Z");
    await x.a.attempt();
    assert.equal(await git(dir, "log", "-1", "--format=%s"), "start");
    x.setReview(review({}), "2026-12-04T10:02:00.000Z");
    await x.a.attempt();
    assert.deepEqual((await git(dir, "show", "--name-only", "--format=", "HEAD")).split("\n"),
      ["lib/l10n/app_de.arb", "lib/l10n/app_fr.arb"]);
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

  // Finish review: a Review text with no language cannot be tied to a file, so it holds every file.
  it("a text Review lists with no language holds the commit", async () => {
    const dir = await tempRepo();
    write(dir, "lib/l10n/app_fr.arb", "{}\n");
    const x = await auto(dir, { commitAfterReview: true });
    x.a.runChanged(ended("r1", "2026-12-04T10:00:00.000Z"));
    x.setReview(review({ "": 1 }), "2026-12-04T10:01:00.000Z");
    await x.a.attempt();
    assert.equal(await git(dir, "log", "-1", "--format=%s"), "start");
    assert.deepEqual((x.kept.get(keptKey("pending", dir)) as { waiting: unknown }).waiting, { count: 1, tags: [""] });
    // Finish names it in words rather than an empty language.
    const h = await harness(dir);
    h.kept.set(keptKey("settings", dir), { commitAfterReview: true });
    h.kept.set(keptKey("pending", dir), x.kept.get(keptKey("pending", dir)));
    assert.deepEqual(h.state().auto?.waiting, { count: 1, languages: ["no language named"], narrowed: false });
  });

  // Finish review: a narrowed Review list cannot speak for every held text; the commit waits and says so.
  it("waits while Review's list is narrowed, and while a translation run is writing", async () => {
    const dir = await tempRepo();
    write(dir, "lib/l10n/app_fr.arb", "{}\n");
    let narrowed = true;
    let writing = true;
    const x = await auto(dir, { commitAfterReview: true }, { narrowed: () => narrowed, writing: () => writing });
    x.a.runChanged(ended("r1", "2026-12-04T10:00:00.000Z"));
    x.setReview(review({}), "2026-12-04T10:01:00.000Z");
    await x.a.attempt();
    assert.equal(await git(dir, "log", "-1", "--format=%s"), "start");
    assert.equal((x.kept.get(keptKey("pending", dir)) as { waiting?: unknown }).waiting, undefined, "a write under way: not even read");
    writing = false;
    await x.a.attempt();
    assert.deepEqual((x.kept.get(keptKey("pending", dir)) as { waiting: unknown }).waiting, { count: 0, tags: [], narrowed: true });
    assert.equal(await git(dir, "log", "-1", "--format=%s"), "start");
    narrowed = false;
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
  function rig(guardChange = "guard.preview", outcome: Record<string, unknown> = {}) {
    const asked: { text: string; action: string; data?: unknown; anchor?: string }[] = [];
    const runs: { args: string[]; writesProject?: boolean }[] = [];
    const requested: string[] = [];
    let data: unknown = null;
    const reports = { folder: "r", toolReports: null, files: [], total: 0, guard: fixture("guard.absent"), guardChange: fixture(guardChange),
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

  it("asks nothing when the tool would refuse, and shows the refusal before any click", async () => {
    const r = rig("guard.refused");
    await controller.handle("guardInstall", null, r.ctx);
    assert.equal(r.asked.length, 0);
    assert.equal(r.state().guard.refused[0].reason_key, "guard.refused.not_approved");
  });

  it("anchors the commit check's clicks in its card and declares its controls", () => {
    assert.equal(controller.anchor!("guardInstall", null, {} as TabContext), "guard");
    assert.equal(controller.anchor!("oneClick", "approval:p", {} as TabContext), "guard");
    assert.equal(controller.anchor!("diff", null, {} as TabContext), null);
    assert.ok(controller.controls.some((c) => c.fn === "guard.install"));
    assert.ok(controller.checks.includes("reports"));
  });
});
