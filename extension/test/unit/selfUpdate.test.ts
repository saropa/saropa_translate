/*
 * The self-update (src/selfUpdate.ts): when a copy counts as out of date, and that an update is believed only
 * once the installed files changed. Real temp folders, no process, no VS Code and no git.
 */
import * as assert from "node:assert/strict";
import * as fs from "fs";
import * as os from "os";
import * as path from "path";
import { afterEach, beforeEach, describe, it } from "node:test";

import { LiveLog } from "../../src/logFile";
import { STAMP_FILE, SelfUpdater, UPDATE_COMMAND, UpdateDeps, sourceStamp, updateCard } from "../../src/selfUpdate";
import { Translate } from "../../src/types";

/** The placeholders filled, as vscode.l10n.t does. */
const t: Translate = (message, args) => message.replace(/\{(\w+)\}/g, (_, name) => String((args as Record<string, unknown>)?.[name]));
/** The temp folders hold no git repository, so the tool file list is given. */
const toolFiles = async () => ["scripts/translate.py"];

let root = "";
let repo = "";
let installed = "";

/** Write one file, making its folders. */
function put(file: string, body: string): void {
  fs.mkdirSync(path.dirname(file), { recursive: true });
  fs.writeFileSync(file, body);
}

/** The stamp of the sources as they are, written into an extension folder as packaging does. */
async function stampInto(folder: string): Promise<void> {
  put(path.join(folder, STAMP_FILE), JSON.stringify(await sourceStamp(repo, toolFiles)));
}

/** An updater whose steps succeed; `install` copies the packaged stamp unless a test replaces it. */
function updater(over: Partial<UpdateDeps> = {}): { u: SelfUpdater; commands: string[][] } {
  const commands: string[][] = [];
  const u = new SelfUpdater({
    extensionPath: installed, toolFolder: () => repo, python: () => ["python"], env: () => ({ NODE_OPTIONS: "--x" }),
    vsix: () => path.join(root, "out", "x.vsix"), openLog: () => new LiveLog(path.join(root, "update.log"), { what: "test" }),
    install: async () => put(path.join(installed, STAMP_FILE), fs.readFileSync(path.join(repo, "extension", STAMP_FILE), "utf8")),
    changed: () => undefined, toolFiles,
    run: async (command, _cwd, env) => {
      commands.push(command);
      assert.equal(env.NODE_OPTIONS, undefined);
      // The package step is the one that stamps the build.
      if (command.includes("--local")) {
        await stampInto(path.join(repo, "extension"));
      }
      return 0;
    },
    ...over,
  });
  return { u, commands };
}

beforeEach(async () => {
  root = fs.mkdtempSync(path.join(os.tmpdir(), "saropa-update-"));
  repo = path.join(root, "repo");
  installed = path.join(root, "extensions", "saropa.saropa-translate-0.6.6");
  put(path.join(repo, "scripts", "translate.py"), "print()\n");
  put(path.join(repo, "dashboard", "index.html"), "<p></p>\n");
  put(path.join(repo, "extension", "package.json"), '{"version":"0.6.6"}\n');
  put(path.join(repo, "extension", "src", "extension.ts"), "one\n");
  put(path.join(repo, "extension", "node_modules", "typescript", "bin", "tsc"), "");
  put(path.join(repo, "extension", "node_modules", "@vscode", "vsce", "vsce"), "");
  put(path.join(installed, "package.json"), '{"version":"0.6.6"}\n');
  await stampInto(installed);
});

afterEach(() => fs.rmSync(root, { recursive: true, force: true }));

describe("self-update check", () => {
  it("shows nothing while the installed stamp matches the source", async () => {
    const { u } = updater();
    await u.check();
    assert.equal(u.state.kind, "none");
    assert.equal(updateCard(u.state, t), null);
  });

  it("notices changed source at the same version, and offers Update Extension", async () => {
    put(path.join(repo, "extension", "src", "extension.ts"), "two\n");
    const { u } = updater();
    await u.check();
    assert.equal(u.state.kind, "stale");
    assert.deepEqual(updateCard(u.state, t)?.buttons, [{ label: "Update Extension", command: UPDATE_COMMAND }]);
  });

  it("ignores line-end differences", async () => {
    put(path.join(repo, "extension", "src", "extension.ts"), "one\r\n");
    const { u } = updater();
    await u.check();
    assert.equal(u.state.kind, "none");
  });

  it("counts tool files only for a copy that carries the tool", async () => {
    put(path.join(repo, "scripts", "translate.py"), "changed\n");
    const plain = updater().u;
    await plain.check();
    assert.equal(plain.state.kind, "none");
    put(path.join(installed, "tool", "scripts", "translate.py"), "print()\n");
    const bundled = updater().u;
    await bundled.check();
    assert.equal(bundled.state.kind, "stale");
  });

  it("says to run npm install when the packages are missing, with no button", async () => {
    put(path.join(repo, "extension", "src", "extension.ts"), "two\n");
    fs.rmSync(path.join(repo, "extension", "node_modules"), { recursive: true });
    const { u } = updater();
    await u.check();
    assert.equal(u.state.kind, "needsPackages");
    const card = updateCard(u.state, t);
    assert.deepEqual(card?.buttons, []);
    assert.match(card!.text, /npm install in .*extension\./);
  });

  it("does not apply without a tool folder, without sources, or to a run from source", async () => {
    put(path.join(repo, "extension", "src", "extension.ts"), "two\n");
    for (const over of [{ toolFolder: () => "" }, { extensionPath: path.join(repo, "extension") }]) {
      const { u } = updater(over);
      await u.check();
      assert.equal(u.state.kind, "none");
    }
    fs.rmSync(path.join(repo, "extension", "src"), { recursive: true });
    const { u } = updater();
    await u.check();
    assert.equal(u.state.kind, "none");
  });
});

describe("self-update run", () => {
  beforeEach(() => put(path.join(repo, "extension", "src", "extension.ts"), "two\n"));

  it("compiles, packages, installs, then asks for a reload, and stays that way on the next check", async () => {
    const { u, commands } = updater();
    await u.update();
    assert.equal(u.state.kind, "installed");
    assert.match(commands[0].join(" "), /tsc -p \.$/);
    assert.ok(commands[1].includes("--local") && !commands[1].includes("--bundle"));
    await u.check();
    assert.equal(u.state.kind, "installed");
    assert.equal(updateCard(u.state, t)?.buttons[0].label, "Reload Window");
  });

  it("a window started on the new copy shows nothing", async () => {
    await updater().u.update();
    const { u } = updater();
    await u.check();
    assert.equal(u.state.kind, "none");
  });

  it("fails at verify when the install call changed no file", async () => {
    const { u } = updater({ install: async () => undefined });
    await u.update();
    assert.equal(u.state.kind, "failed");
    assert.equal(u.state.kind === "failed" && u.state.step, "verify");
  });

  it("a failed step names the step, command and log, keeps that card, and offers a retry", async () => {
    const { u } = updater({ run: async () => 1 });
    await u.update();
    await u.check();
    const card = updateCard(u.state, t)!;
    assert.match(card.text, /^Update failed: Compiling\. Command: node .*tsc.* -p \.\. Log: .*update\.log$/);
    assert.deepEqual(card.buttons.map((b) => b.label), ["Try Again", "Open Log"]);
  });
});
