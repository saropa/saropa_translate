/*
 * Temporary Git repositories for the Translate > Finish tests (finish.*.test.ts).
 *
 * Isolation: every repository is made under the OS temp folder and removed by cleanRepos(); each has its own
 * user, no signing and an empty hooks folder, so neither the person's global Git settings nor any real project
 * is touched. A bare repository made here is the only remote any test pushes to.
 */
import * as assert from "node:assert/strict";
import * as fs from "fs";
import * as os from "os";
import * as path from "path";

import { DetectedResource } from "../../src/checks/types";
import { GitRun, gitRunner } from "../../src/git/gitCli";

/** The real git runner the tests use. */
export const run: GitRun = gitRunner();
const made: string[] = [];

/** Remove every repository made so far (call from after()). */
export function cleanRepos(): void {
  for (const dir of made.splice(0)) {
    fs.rmSync(dir, { recursive: true, force: true });
  }
}

/** A fresh empty temporary folder, removed by cleanRepos(). */
export function tempDir(prefix: string): string {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), prefix));
  made.push(dir);
  return dir;
}

/** Run git in a folder and fail the test when it fails. */
export async function git(cwd: string, ...args: string[]): Promise<string> {
  const r = await run(args, cwd);
  assert.equal(r.code, 0, `git ${args.join(" ")}: ${r.stderr}`);
  return r.stdout.trim();
}

/** Write a file, making its folders. */
export function write(dir: string, rel: string, text: string): void {
  fs.mkdirSync(path.dirname(path.join(dir, rel)), { recursive: true });
  fs.writeFileSync(path.join(dir, rel), text);
}

/** A temporary repository with one commit holding an English and a French file; `bare` makes an empty remote. */
export async function tempRepo(options: { bare?: boolean } = {}): Promise<string> {
  const dir = tempDir("finish-git-");
  if (options.bare) {
    await git(dir, "init", "-q", "--bare", "-b", "main");
    return dir;
  }
  await git(dir, "init", "-q", "-b", "main");
  const hooks = path.join(dir, ".no-hooks");
  fs.mkdirSync(hooks);
  for (const [k, v] of [["user.name", "Test"], ["user.email", "test@example.invalid"], ["commit.gpgsign", "false"],
    ["core.hooksPath", hooks], ["core.autocrlf", "false"]]) {
    await git(dir, "config", k, v);
  }
  // The hooks folder itself is not part of the project.
  fs.writeFileSync(path.join(dir, ".git", "info", "exclude"), ".no-hooks/\n");
  write(dir, "lib/l10n/app_en.arb", "{\"hello\": \"Hello\"}\n");
  write(dir, "lib/l10n/app_fr.arb", "{\"hello\": \"Bonjour\"}\n");
  write(dir, "README.md", "readme\n");
  await git(dir, "add", "-A");
  await git(dir, "commit", "-q", "-m", "start");
  return dir;
}

/** The test project's one translation file pattern. */
export const RESOURCES: DetectedResource[] = [{ name: "app", adapter: "arb", source: "lib/l10n/app_en.arb",
  pattern: "lib/l10n/app_{file_tag}.arb", locales: ["fr", "de"] }];
