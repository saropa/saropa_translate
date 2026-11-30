/*
 * The function inventory (src/inventory.ts) against the two Python entry scripts, Appendix A of the
 * UX plan, and the controls the screens declare (screens/registry.ts).
 *
 * Isolation (repo rule 2): only repository files are read as text; no process is started.
 * Files that other work packages add (screens/registry.ts, new command rows) may be absent: those
 * parts then pass or are reported as skipped.
 */
import * as assert from "node:assert/strict";
import * as fs from "fs";
import * as path from "path";
import { describe, it } from "node:test";

import { INVENTORY, INVENTORY_TABS, commandOf, inventoryEntry, unclaimed } from "../../src/inventory";
import { EXTENSION, REPO } from "./helpers";

/** One repository file as text, with plain line ends. */
const repoFile = (...parts: string[]): string => fs.readFileSync(path.join(REPO, ...parts), "utf8").replace(/\r\n/g, "\n");

const TRANSLATE_PY = repoFile("scripts", "translate.py");
const BUILD_PY = repoFile("scripts", "build.py");
const COMMANDS = [...TRANSLATE_PY.matchAll(/Command\("([a-z_]+)"/g)].map((m) => m[1]);
const MODES = [...(/MODES: dict\[str, tuple\[str, \.\.\.\]\] = \{([\s\S]*?)\n\}/.exec(BUILD_PY)![1])
  .matchAll(/"([a-z]+)": \(/g)].map((m) => m[1]);
const IDS = new Set(INVENTORY.map((e) => e.id));

/** True when some row is the command itself or one of its actions. */
const hasRows = (command: string): boolean => INVENTORY.some((e) => commandOf(e.id) === command);

/** The names a Python source gives its subcommands: literal add_parser("x") and `for name in (...)`. */
function subcommands(source: string): string[] {
  const literal = [...source.matchAll(/add_parser\("([a-z-]+)"/g)].map((m) => m[1]);
  const looped = [...source.matchAll(/for name in \(((?:"[a-z-]+",?\s*)+)\):/g)]
    .flatMap((m) => [...m[1].matchAll(/"([a-z-]+)"/g)].map((x) => x[1]));
  return [...literal, ...looped];
}

describe("inventory matches the entry scripts", () => {
  it("ids are unique, and every tab named is one of the nine", () => {
    assert.equal(IDS.size, INVENTORY.length);
    for (const e of INVENTORY) {
      for (const tab of [e.tab, ...(e.also || [])]) {
        assert.ok(tab === null || (INVENTORY_TABS as readonly string[]).includes(tab), `${e.id}: ${tab}`);
      }
      // A row without a control or an automatic run has to say why.
      assert.ok(e.reach === "control" || e.reach === "auto" || e.note, e.id);
    }
  });

  it("every translate.py command has a row, and no row names a command that does not exist", () => {
    assert.ok(COMMANDS.length >= 30);
    assert.deepEqual(COMMANDS.filter((name) => !hasRows(name)), []);
    // A pending row may name a command another work package adds.
    const madeUp = INVENTORY.filter((e) => !e.pending && commandOf(e.id) !== "build" && !COMMANDS.includes(commandOf(e.id)));
    assert.deepEqual(madeUp.map((e) => e.id), []);
  });

  it("every build.py mode has a row, and no row names a mode that does not exist", () => {
    assert.deepEqual(MODES.filter((mode) => !IDS.has(`build.${mode}`)), []);
    const madeUp = INVENTORY.filter((e) => !e.pending && commandOf(e.id) === "build" && !MODES.includes(e.id.slice(6)));
    assert.deepEqual(madeUp.map((e) => e.id), []);
  });

  it("every subcommand of a command has its own row", () => {
    const cli = (name: string) => repoFile("scripts", ".shared", "hub", "cli", `${name}.py`);
    const sources: Record<string, string> = {
      findings: cli("findings"), keyscan: cli("keyscan"), projects: cli("projects"), redo: cli("redo"),
      settings: cli("settings"), setup: cli("setup"), status: cli("status"), levels: cli("levels"),
      models: repoFile("scripts", ".shared", "hub", "models", "models_cli.py"),
      daemon: repoFile("scripts", ".shared", "commands", "cmd_daemon.py"),
      engines: cli("engines"),
    };
    // levels adds one subcommand per key of ACTION_MAP rather than by a literal name.
    const actionMap = /ACTION_MAP: dict\[str, str\] = \{([\s\S]*?)\n\}/.exec(repoFile("scripts", ".shared", "hub", "audit", "levels.py"))![1];
    const levelActions = [...actionMap.matchAll(/"([a-z_]+)":/g)].map((m) => m[1]);
    assert.ok(levelActions.length >= 6);
    // engines does the same from its ACTIONS tuple.
    const engineActions = [...(/^ACTIONS = \(([^)]*)\)/m.exec(cli("engines"))![1]).matchAll(/"([a-z-]+)"/g)].map((m) => m[1]);
    assert.ok(engineActions.length >= 8);
    const missing: string[] = [];
    for (const [command, source] of Object.entries(sources)) {
      const names = subcommands(source).concat(command === "levels" ? levelActions : [],
        command === "engines" ? engineActions : []);
      // A source that stops matching would otherwise make this test pass on nothing.
      assert.ok(names.length > 0, command);
      for (const name of names) {
        const id = `${command}.${name.replace(/-/g, "_")}`;
        if (!IDS.has(id)) {
          missing.push(id);
        }
      }
    }
    assert.deepEqual(missing, []);
  });

  it("every command in Appendix A of the UX plan has its row", () => {
    const plan = repoFile("plans", "PLAN_extension_ux.md");
    const appendix = plan.split("## Appendix A")[1].split("## Appendix B")[0];
    const aliases = [...TRANSLATE_PY.matchAll(/\("([a-z_]+)",\)\),/g)].map((m) => m[1]);
    const missing: string[] = [];
    let seen = 0;
    for (const line of appendix.split("\n").filter((l) => l.startsWith("| `"))) {
      // The command the following short words and --options belong to, within this table row.
      let command = "";
      for (const token of [...line.split("|")[1].matchAll(/`([^`]+)`/g)].map((m) => m[1])) {
        const words = token.split(/\s+/).map((w) => w.replace(/^--/, "").replace(/-/g, "_"));
        // An alias of a command is not a function of its own.
        if (words.length === 1 && aliases.includes(words[0])) {
          continue;
        }
        let id: string;
        if (words.length === 1 && command && IDS.has(`${command}.${words[0]}`)) {
          id = `${command}.${words[0]}`;
        } else if (hasRows(words[0])) {
          command = words[0];
          // "set --remove" or "levels detect" name the action; a bare command needs any row of it.
          id = words[1] ? `${command}.${words[1]}` : command;
        } else {
          id = `${command}.${words[0]}`;
        }
        seen++;
        // "build full" and a bare command are both covered by hasRows or an exact id.
        if (!IDS.has(id) && !(id === command && hasRows(command))) {
          missing.push(`${token} -> ${id}`);
        }
      }
    }
    assert.ok(seen > 60, String(seen));
    assert.deepEqual(missing, []);
  });
});

/** The compiled screen registry; another package's file, so it may not be there yet. */
const REGISTRY = path.join(EXTENSION, "out", "src", "screens", "registry.js");
const REGISTRY_SOURCE = path.join(EXTENSION, "src", "screens", "registry.ts");

/** Load the registry with a stand-in for the "vscode" module, which exists only inside VS Code. */
function loadRegistry(): Record<string, unknown> {
  const nodeModule = require("module") as { _load: (request: string, ...rest: unknown[]) => unknown };
  const original = nodeModule._load;
  // Any property or call on the stand-in gives the stand-in again: enough for module-level code.
  const stand: unknown = new Proxy(function () { /* stand-in */ }, {
    get: (_target, key) => (key === "then" ? undefined : key === Symbol.toPrimitive ? () => "" : stand),
    apply: () => stand,
    construct: () => stand as object,
  });
  nodeModule._load = function (this: unknown, request: string, ...rest: unknown[]) {
    return request === "vscode" ? stand : original.call(this, request, ...rest);
  };
  try {
    return require(REGISTRY);
  } finally {
    nodeModule._load = original;
  }
}

describe("screen controls (registry.TABS)", () => {
  // The source decides: a stale compiled file must not stand in for a removed registry.
  const skip = fs.existsSync(REGISTRY_SOURCE) ? false : "screens/registry.ts is not in this checkout yet";

  it("every declared control names an inventory row; coverage may be incomplete until Wave 4", { skip }, (ctx) => {
    const tabs = Object.values(loadRegistry().TABS as object) as
      { id: string; controls: { fn: string; label: string; gate: string }[] }[];
    assert.ok(tabs.length > 0);
    const gates = ["auto", "read", "write", "delete", "download", "model", "dev"];
    const claimed: string[] = [];
    for (const tab of tabs) {
      for (const c of tab.controls) {
        const row = inventoryEntry(c.fn);
        assert.ok(row, `${tab.id}: no inventory row "${c.fn}"`);
        assert.ok(c.label, `${tab.id}: ${c.fn} has no label`);
        assert.ok(gates.includes(c.gate), `${tab.id}: ${c.fn} gate ${c.gate}`);
        // A function that is deliberately not offered must never get a control.
        assert.ok(row!.reach !== "unoffered" && row!.reach !== "blocked", `${tab.id}: ${c.fn} is not offered`);
        claimed.push(c.fn);
      }
    }
    // Reported, not failed: Wave 4 turns this into an assertion.
    ctx.diagnostic(`functions still without a control: ${unclaimed(claimed).length}`);
  });
});
