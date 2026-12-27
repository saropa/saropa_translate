/*
 * Translate > Finish Git logic (src/git/finishModel.ts, src/checks/kinds/git.ts) against real, temporary Git
 * repositories: what is listed, the commit by explicit path that leaves other staged work alone, Undo Commit
 * and its refusals, and a push to a temporary bare remote.
 *
 * Isolation: every repository is made under the OS temp folder and removed after; each has its own user,
 * no signing and an empty hooks folder, so neither the person's global Git settings nor any real project
 * is touched. Nothing is ever pushed anywhere but the temporary bare remote.
 */
import * as assert from "node:assert/strict";
import * as fs from "fs";
import * as path from "path";
import { after, describe, it } from "node:test";

import { runGit } from "../../src/checks/kinds/git";
import { CheckContext, ProjectConfig } from "../../src/checks/types";
import {
  GitFailed, classify, commitFiles, committingSince, commitLimitMinutes, indexLock, noteSlowCommit, isHistoryFile, parseStatus, patternMatcher, pushBranch, pushTarget, readGitState, splitUpstream,
  translationPatterns, undoCommit
} from "../../src/git/finishModel";
import { GitRun } from "../../src/git/gitCli";
import { parseProcessList } from "../../src/git/gitProcesses";
// finishRepo.ts provides the repo/fixture helpers for finish.git.test.ts; verify its scanned folder is in SCAN_FOLDERS
import { RESOURCES, cleanRepos, git, run, tempDir, tempRepo, write } from "./finishRepo";

after(cleanRepos);

describe("finish: which files are listed", () => {
  it("a pattern matches its language files and gives the tag", () => {
    const m = patternMatcher("lib/l10n/app_{file_tag}.arb")!;
    assert.equal(m("lib/l10n/app_pt_BR.arb"), "pt_BR");
    assert.equal(m("lib/l10n/other_fr.arb"), null);
    assert.equal(m("lib/l10n/sub/app_fr.arb"), null);
    assert.equal(patternMatcher("lib/l10n/app_en.arb"), null);
  });

  it("history files are levels.jsonl and provenance/*.jsonl only", () => {
    assert.ok(isHistoryFile(".saropa/translate/levels.jsonl"));
    assert.ok(isHistoryFile(".saropa/translate/provenance/fr.jsonl"));
    assert.ok(!isHistoryFile(".saropa/translate/config.yaml"));
    assert.ok(!isHistoryFile(".saropa/translate/provenance/x/fr.jsonl"));
  });

  it("history files under the old folder are listed too, so a move is committed whole", () => {
    assert.ok(isHistoryFile(".saropa-translate/levels.jsonl"));
    assert.ok(isHistoryFile(".saropa-translate/provenance/fr.jsonl"));
    assert.ok(!isHistoryFile(".saropa-translate/config.yaml"));
  });

  it("lists changed translation files and history files apart; never the source or other files", () => {
    const f = classify([{ path: "lib/l10n/app_fr.arb", change: "modified" }, { path: "lib/l10n/app_en.arb", change: "modified" },
    { path: "lib/main.dart", change: "modified" }, { path: ".saropa/translate/levels.jsonl", change: "modified" },
    { path: "lib/l10n/app_de.arb", change: "untracked" }], RESOURCES);
    assert.deepEqual(f.translation.map((x) => [x.path, x.tag]), [["lib/l10n/app_de.arb", "de"], ["lib/l10n/app_fr.arb", "fr"]]);
    assert.deepEqual(f.history.map((x) => x.path), [".saropa/translate/levels.jsonl"]);
  });

  it("saropa.com: each language's made-by file is listed with its language file; other TM files are not", () => {
    // The page-texts set as projconf sends it: English by a glob (no source file), one TM file per language.
    const config = {
      config: {
        locales: ["de", "pt-BR"], resources: [{
          source: "", pattern: "i18n/tm/{file_tag}.json",
          catalogs: "i18n/catalogs/*.en.json"
        }]
      }, detected: { locales: [], resources: [] }, names: {}
    } as unknown as ProjectConfig;
    const patterns = translationPatterns(config);
    assert.deepEqual(patterns.map((p) => p.pattern), ["i18n/tm/{file_tag}.json", "i18n/tm/{file_tag}.prov.json"]);
    const f = classify([{ path: "i18n/tm/de.json", change: "modified" }, { path: "i18n/tm/de.prov.json", change: "modified" },
    { path: "i18n/tm/pt-BR.prov.json", change: "modified" }, { path: "i18n/tm/de.errors.json", change: "modified" },
    { path: "i18n/tm/integrity_baseline.json", change: "modified" }, { path: "i18n/catalogs/about.en.json", change: "modified" }],
      patterns);
    assert.deepEqual(f.translation.map((x) => [x.path, x.tag]),
      [["i18n/tm/de.json", "de"], ["i18n/tm/de.prov.json", "de"], ["i18n/tm/pt-BR.prov.json", "pt-BR"]]);
    // A set without page texts gets no made-by pattern.
    const plain = translationPatterns({
      config: { locales: ["fr"], resources: [{ source: "en.json", pattern: "{file_tag}.json" }] },
      detected: { locales: [], resources: [] }, names: {}
    } as unknown as ProjectConfig);
    assert.deepEqual(plain.map((p) => p.pattern), ["{file_tag}.json"]);
  });

  it("reads porcelain v2: branch, upstream, ahead, changes and renames, inside the project folder only", () => {
    const text = ["# branch.oid abc", "# branch.head main", "# branch.upstream my/remote/main", "# branch.ab +2 -0",
      "1 .M N... 100644 100644 100644 a b app/lib/l10n/app_fr.arb", "1 .M N... 100644 100644 100644 a b other/x.txt",
      "2 R. N... 100644 100644 100644 a b R100 app/new name.arb", "app/old.arb", "? app/lib/l10n/app_de.arb", ""].join("\0");
    const s = parseStatus(text, "app/", ["my/remote"]);
    assert.equal(s.branch, "main");
    assert.equal(s.head, "abc");
    assert.equal(s.ahead, 2);
    assert.deepEqual(s.upstream, { remote: "my/remote", branch: "main" });
    assert.deepEqual(s.entries, [{ path: "lib/l10n/app_fr.arb", change: "modified" }, { path: "new name.arb", change: "renamed" },
    { path: "lib/l10n/app_de.arb", change: "untracked" }]);
    assert.deepEqual(splitUpstream("origin/feature/x", []), { remote: "origin", branch: "feature/x" });
  });

  it("a folder outside any repository is a state, not a failure", async () => {
    const dir = tempDir("finish-norepo-");
    // GIT_CEILING_DIRECTORIES keeps git from finding a repository above the temp folder.
    const outside: GitRun = (args, cwd, o) => {
      const before = process.env.GIT_CEILING_DIRECTORIES;
      process.env.GIT_CEILING_DIRECTORIES = path.dirname(dir);
      return run(args, cwd, o).finally(() => {
        if (before === undefined) { delete process.env.GIT_CEILING_DIRECTORIES; } else { process.env.GIT_CEILING_DIRECTORIES = before; }
      });
    };
    assert.equal((await readGitState(outside, dir)).state, "no_repo");
  });

  it("the check kind reads a real repository", async () => {
    const dir = await tempRepo();
    write(dir, "lib/l10n/app_fr.arb", "{\"hello\": \"Salut\"}\n");
    const ctx = { project: { name: "p", folder: dir }, progress: () => undefined } as unknown as CheckContext;
    const data = await runGit(ctx, run);
    assert.equal(data.state, "ok");
    assert.equal(data.branch, "main");
    assert.deepEqual(data.entries, [{ path: "lib/l10n/app_fr.arb", change: "modified" }]);
  });
});

describe("finish: commit by explicit path", () => {
  it("commits only the listed files, a new one included, and leaves other staged work staged", async () => {
    const dir = await tempRepo();
    write(dir, "lib/l10n/app_fr.arb", "{\"hello\": \"Salut\"}\n");
    write(dir, "lib/l10n/app_de.arb", "{\"hello\": \"Hallo\"}\n");
    write(dir, "README.md", "changed and staged by the person\n");
    await git(dir, "add", "README.md");
    const state = await readGitState(run, dir);
    const files = classify(state.entries, RESOURCES).translation;
    const done = await commitFiles(run, dir, files, "Update translations: French, German");
    assert.deepEqual(done.files.sort(), ["lib/l10n/app_de.arb", "lib/l10n/app_fr.arb"]);
    assert.equal(await git(dir, "log", "-1", "--format=%s"), "Update translations: French, German");
    assert.deepEqual((await git(dir, "show", "--name-only", "--format=", "HEAD")).split("\n").sort(),
      ["lib/l10n/app_de.arb", "lib/l10n/app_fr.arb"]);
    // The person's staged README is still staged, not committed.
    assert.equal(await git(dir, "diff", "--cached", "--name-only"), "README.md");
  });

  it("a removed translation file is committed as removed", async () => {
    const dir = await tempRepo();
    fs.rmSync(path.join(dir, "lib/l10n/app_fr.arb"));
    const files = classify((await readGitState(run, dir)).entries, RESOURCES).translation;
    assert.deepEqual(files.map((f) => f.change), ["deleted"]);
    await commitFiles(run, dir, files, "Remove French");
    assert.equal(await git(dir, "status", "--porcelain"), "");
  });

  it("a hook's refusal comes back as git's words and leaves new files unstaged", async () => {
    const dir = await tempRepo();
    const hooks = await git(dir, "config", "core.hooksPath");
    fs.writeFileSync(path.join(hooks, "pre-commit"), "#!/bin/sh\necho 'refused by the commit check' >&2\nexit 1\n", { mode: 0o755 });
    write(dir, "lib/l10n/app_de.arb", "{}\n");
    const files = classify((await readGitState(run, dir)).entries, RESOURCES).translation;
    await assert.rejects(commitFiles(run, dir, files, "x"), /refused by the commit check/);
    assert.equal(await git(dir, "diff", "--cached", "--name-only"), "");
  });

  /** A repository whose hook takes `seconds`, with one new translation file waiting. */
  async function slowRepo(seconds: number, hook = "pre-commit") {
    const dir = await tempRepo();
    const hooks = await git(dir, "config", "core.hooksPath");
    fs.writeFileSync(path.join(hooks, hook), `#!/bin/sh\nsleep ${seconds}\n`, { mode: 0o755 });
    write(dir, "lib/l10n/app_de.arb", "{}\n");
    return { dir, files: classify((await readGitState(run, dir)).entries, RESOURCES).translation };
  }
  const locks = (dir: string) => fs.readdirSync(path.join(dir, ".git")).filter((n) => n.endsWith(".lock"));

  // Fix: the commit had the 20-second read limit, so a project's commit check ended git half way.
  it("waits for a commit check that runs past the read limit", async () => {
    const { dir, files } = await slowRepo(23);
    assert.equal(committingSince(dir), null);
    const under = commitFiles(run, dir, files, "slow");
    assert.ok(committingSince(dir));
    // A second one is refused while the first runs, never left to fail on its lock.
    await assert.rejects(commitFiles(run, dir, files, "second"), /already running/);
    assert.equal((await under).sha, await git(dir, "rev-parse", "HEAD"));
    assert.equal(committingSince(dir), null);
  });

  it("one ended at its limit or by Stop leaves no lock and nothing staged", async () => {
    for (const how of ["timeout", "stopped"]) {
      const { dir, files } = await slowRepo(60);
      const stop = new AbortController();
      if (how === "stopped") { setTimeout(() => stop.abort(), 4000); }
      await assert.rejects(commitFiles(run, dir, files, "x", how === "timeout" ? { timeoutMs: 4000 } : { signal: stop.signal }),
        (err: GitFailed) => err.result?.reason === how && err.lock === undefined);
      assert.deepEqual(locks(dir), [], how);
      assert.equal(await git(dir, "diff", "--cached", "--name-only"), "", how);
      assert.equal(await git(dir, "log", "-1", "--format=%s"), "start", how);
    }
  });

  it("counts as made when it exists by the time git is ended", async () => {
    const { dir, files } = await slowRepo(60, "post-commit");
    const done = await commitFiles(run, dir, files, "made", { timeoutMs: 5000 });
    assert.equal(done.sha, await git(dir, "rev-parse", "HEAD"));
  });

  it("names a lock file that is already there, and leaves it", async () => {
    const { dir, files } = await slowRepo(0);
    const lock = path.join(dir, ".git", "index.lock");
    fs.writeFileSync(lock, "");
    await assert.rejects(commitFiles(run, dir, files, "x"), (err: GitFailed) => err.lock === lock);
    assert.equal(await indexLock(run, dir), lock);
    assert.ok(fs.existsSync(lock));
  });

  it("refuses an empty message and an unsafe path before running git", async () => {
    const dir = await tempRepo();
    await assert.rejects(commitFiles(run, dir, [{ path: "lib/l10n/app_fr.arb", change: "modified", tag: "fr" }], "  "), /empty/);
    await assert.rejects(commitFiles(run, dir, [{ path: "../x.arb", change: "modified", tag: "x" }], "m"), /No files/);
  });
});

describe("finish: undo and push", () => {
  it("Undo Commit takes the commit back, keeps the new text on disk and unstages the files", async () => {
    const dir = await tempRepo();
    const start = await git(dir, "rev-parse", "HEAD");
    write(dir, "lib/l10n/app_fr.arb", "{\"hello\": \"Salut\"}\n");
    write(dir, "lib/l10n/app_de.arb", "{}\n");
    const files = classify((await readGitState(run, dir)).entries, RESOURCES).translation;
    const done = await commitFiles(run, dir, files, "m");
    assert.equal(await undoCommit(run, dir, done.sha, done.files), null);
    assert.equal(await git(dir, "rev-parse", "HEAD"), start);
    assert.match(fs.readFileSync(path.join(dir, "lib/l10n/app_fr.arb"), "utf8"), /Salut/);
    assert.equal(await git(dir, "diff", "--cached", "--name-only"), "");
    // The new file is untracked again and the changed one modified, exactly as before the commit.
    const status = (await readGitState(run, dir)).entries.slice().sort((a, b) => (a.path < b.path ? -1 : 1));
    assert.deepEqual(status, [{ path: "lib/l10n/app_de.arb", change: "untracked" }, { path: "lib/l10n/app_fr.arb", change: "modified" }]);
  });

  it("refuses to undo a commit that moved on, or the first commit", async () => {
    const dir = await tempRepo();
    const first = await git(dir, "rev-parse", "HEAD");
    assert.equal(await undoCommit(run, dir, first, []), "first");
    write(dir, "lib/l10n/app_fr.arb", "{}\n");
    const done = await commitFiles(run, dir, classify((await readGitState(run, dir)).entries, RESOURCES).translation, "m");
    write(dir, "README.md", "more\n");
    await git(dir, "commit", "-q", "-am", "newer");
    assert.equal(await undoCommit(run, dir, done.sha, done.files), "moved");
  });

  it("pushes to the remote, sets the upstream on a first push, and then refuses Undo", async () => {
    const remote = await tempRepo({ bare: true });
    const dir = await tempRepo();
    await git(dir, "remote", "add", "origin", remote);
    write(dir, "lib/l10n/app_fr.arb", "{\"hello\": \"Salut\"}\n");
    const done = await commitFiles(run, dir, classify((await readGitState(run, dir)).entries, RESOURCES).translation, "m");
    const before = await readGitState(run, dir);
    const target = pushTarget(before)!;
    assert.deepEqual(target, { remote: "origin", branch: "main", setUpstream: true });
    await pushBranch(run, dir, before.branch!, target, target.setUpstream);
    assert.equal(await git(remote, "rev-parse", "main"), done.sha);
    const after = await readGitState(run, dir);
    assert.deepEqual(after.upstream, { remote: "origin", branch: "main" });
    assert.equal(after.ahead, 0);
    assert.equal(await undoCommit(run, dir, done.sha, done.files), "pushed");
  });

  // Finish review: a commit pushed under another branch name (no upstream set) was undone as if never shared.
  it("refuses Undo for a commit any remote branch holds, even with no upstream", async () => {
    const remote = await tempRepo({ bare: true });
    const dir = await tempRepo();
    await git(dir, "remote", "add", "origin", remote);
    write(dir, "lib/l10n/app_fr.arb", "{\"hello\": \"Salut\"}\n");
    const done = await commitFiles(run, dir, classify((await readGitState(run, dir)).entries, RESOURCES).translation, "m");
    // Pushed by hand to another name; fetch makes the remote-tracking branch, as Source Control's push does.
    await git(dir, "push", "-q", "origin", "main:elsewhere");
    await git(dir, "fetch", "-q", "origin");
    assert.equal((await readGitState(run, dir)).upstream, null);
    assert.equal(await undoCommit(run, dir, done.sha, done.files), "pushed");
    assert.equal(await git(dir, "rev-parse", "HEAD"), done.sha);
  });

  it("no remote means no push target", async () => {
    const dir = await tempRepo();
    assert.equal(pushTarget(await readGitState(run, dir)), null);
  });
});

describe("finish: a commit ended at the limit", () => {
  // Fix: a commit-message hook rewriting the subject made a made commit read as not made.
  it("is reported as made when the new commit holds the files, whatever its subject", async () => {
    const dir = await tempRepo();
    write(dir, "lib/l10n/app_fr.arb", "{}\n");
    const hooks = await git(dir, "config", "core.hooksPath");
    fs.writeFileSync(path.join(hooks, "commit-msg"), "#!/bin/sh\necho 'PROJ-1 rewritten' > \"$1\"\n", { mode: 0o755 });
    // Git makes the commit, then the answer says it ran out of time.
    const late: GitRun = async (args, cwd, options) => {
      const r = await run(args, cwd, options);
      return args.includes("commit") ? { ...r, code: null, reason: "timeout" } : r;
    };
    const done = await commitFiles(late, dir, classify((await readGitState(run, dir)).entries, RESOURCES).translation, "m");
    assert.equal(done.sha, await git(dir, "rev-parse", "HEAD"));
    assert.equal(await git(dir, "log", "-1", "--format=%s"), "PROJ-1 rewritten");
  });

  // Earlier review fix: only the first line of a two-line message was compared with Git's subject.
  it("is reported as made when the message has two lines", async () => {
    const dir = await tempRepo();
    write(dir, "lib/l10n/app_fr.arb", "{}\n");
    const late: GitRun = async (args, cwd, options) => {
      const r = await run(args, cwd, options);
      return args.includes("commit") ? { ...r, code: null, reason: "timeout" } : r;
    };
    const done = await commitFiles(late, dir, classify((await readGitState(run, dir)).entries, RESOURCES).translation, "one\ntwo");
    assert.equal(done.sha, await git(dir, "rev-parse", "HEAD"));
  });

  it("gives the project the long limit after a slow commit", () => {
    const map = new Map<string, unknown>();
    const kept = { get: (k: string) => map.get(k), set: (k: string, v: unknown) => map.set(k, v) };
    assert.equal(commitLimitMinutes(kept, "C:/p"), 10);
    noteSlowCommit(kept, "C:/p");
    assert.equal(commitLimitMinutes(kept, "C:/p"), 60);
  });

  // One commit holds every language, so the paths can pass the Windows command-line limit.
  it("commits more paths than one command line holds", async () => {
    const dir = await tempRepo();
    const files = Array.from({ length: 400 }, (_, i) => `lib/l10n/${"long_name_".repeat(6)}${i}.arb`);
    for (const f of files) {
      write(dir, f, "{}\n");
    }
    assert.ok(files.join(" ").length > 24_000);
    const done = await commitFiles(run, dir, files.map((p) => ({ path: p, change: "untracked" as const, tag: "fr" })), "many");
    assert.equal((await git(dir, "show", "--name-only", "--format=", done.sha)).split("\n").length, 400);
  });
});

describe("finish: which processes can hold a lock", () => {
  it("counts git itself, not its long-lived readers or other programs", () => {
    const text = ['11 "C:\\Program Files\\Git\\cmd\\git.exe" commit -m x', "12 git cat-file --batch", "13 git fsmonitor--daemon run",
      "14 /usr/bin/git rebase -i", "15 git-credential-manager get", "16 node server.js git"].join("\n");
    assert.deepEqual(parseProcessList(text), [11, 14]);
  });
});
