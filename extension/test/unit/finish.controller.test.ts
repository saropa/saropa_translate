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
import { AutoCommit, defaultMessage } from "../../src/git/autoCommit";
import { GitData, keptKey, readGitState } from "../../src/git/finishModel";
import { RunState } from "../../src/screens/protocol";
import { FinishGit, KeptStore, TabContext } from "../../src/screens/tab";
import { FinishView, controller } from "../../src/screens/tabs/finish";
import { ReviewCheck } from "../../src/screens/tabs/reviewModel";
import { t } from "./helpers";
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

describe("finish tab", () => {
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

  it("saves the two choices per project and drops a waiting run when the automatic commit is turned off", async () => {
    const dir = await tempRepo();
    const h = await harness(dir);
    await h.op("setting", { key: "commitAfterReview", on: true });
    await h.op("setting", { key: "pushAfterCommit", on: true });
    assert.deepEqual(h.kept.get(keptKey("settings", dir)), { commitAfterReview: true, pushAfterCommit: true });
    h.kept.set(keptKey("pending", dir), { endedAt: "2026-12-04T10:00:00Z" });
    await h.op("setting", { key: "commitAfterReview", on: false });
    assert.equal(h.kept.get(keptKey("pending", dir)), undefined);
    await h.op("setting", { key: "somethingElse", on: true });
    assert.equal(h.state().note?.code, "save_failed");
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
  async function auto(dir: string, settings: { commitAfterReview: boolean; pushAfterCommit?: boolean }) {
    const kept = store();
    kept.set(keptKey("settings", dir), settings);
    let reviewResult: CheckResult<ReviewCheck> | null = null;
    const requested: string[] = [];
    const a = new AutoCommit({ t, kept, git: () => run, folder: () => dir, now: () => new Date(), log: () => undefined, changed: () => undefined,
      requestCheck: (kind) => { requested.push(kind); },
      check: <T>(kind: CheckKind) => (kind === "review" ? reviewResult as CheckResult<T> | null
        : kind === "projconf" ? { kind, at: "x", ok: true, data: CONFIG as T, lastGood: null } : null) });
    const setReview = (data: ReviewCheck, startedAt: string) => {
      reviewResult = { kind: "review", at: startedAt, startedAt, ok: true, data, lastGood: null };
    };
    return { a, kept, setReview, requested };
  }
  const ended = (id: string, endedAt: string): RunState => ({ id, tab: "translate", label: "Translate", phase: "done", startedAt: endedAt, endedAt });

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
});
