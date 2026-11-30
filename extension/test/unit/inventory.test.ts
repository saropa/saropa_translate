/*
 * The function inventory (src/inventory.ts) against the two Python entry scripts, Appendix A of the
 * UX plan, and the controls the screens declare (screens/registry.ts).
 *
 * Strict: no command or action may be absent, every control row is declared by each tab it names, no
 * tab declares a row that does not name it, every automatic row says what runs it, and the functions
 * no screen offers are listed here by id and in plans/sidebar_unwired_functions.md.
 *
 * Isolation (repo rule 2): only repository files are read as text; no process is started.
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
  it("ids are unique, and every tab named is a screen tab", () => {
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
    const madeUp = INVENTORY.filter((e) => commandOf(e.id) !== "build" && !COMMANDS.includes(commandOf(e.id)));
    assert.deepEqual(madeUp.map((e) => e.id), []);
  });

  it("every build.py mode has a row, and no row names a mode that does not exist", () => {
    assert.deepEqual(MODES.filter((mode) => !IDS.has(`build.${mode}`)), []);
    const madeUp = INVENTORY.filter((e) => commandOf(e.id) === "build" && !MODES.includes(e.id.slice(6)));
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

/** The compiled screen registry. */
const REGISTRY = path.join(EXTENSION, "out", "src", "screens", "registry.js");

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

/** One tab's controller, as far as these tests read it. */
interface Tab {
  id: string;
  controls: { fn: string; label: string; gate: string }[];
}

/** Functions no screen offers. Adding one here needs a reason; wiring one removes it. */
const MISSING = ["models.learn", "profile_storage.dry_run"];

describe("screen controls (registry.TABS)", () => {
  const tabs = Object.values(loadRegistry().TABS as object) as Tab[];
  /** Inventory id -> the tabs that declare a control for it. */
  const declared = new Map<string, Set<string>>();
  for (const tab of tabs) {
    for (const c of tab.controls) {
      declared.set(c.fn, (declared.get(c.fn) ?? new Set<string>()).add(tab.id));
    }
  }
  const tabsOf = (id: string): string[] => [...(declared.get(id) ?? [])].sort();

  it("every declared control names an offered inventory row, with a label and a known gate", () => {
    assert.ok(tabs.length > 0);
    const gates = ["auto", "read", "write", "delete", "download", "model", "dev"];
    for (const tab of tabs) {
      for (const c of tab.controls) {
        const row = inventoryEntry(c.fn);
        assert.ok(row, `${tab.id}: no inventory row "${c.fn}"`);
        assert.ok(c.label, `${tab.id}: ${c.fn} has no label`);
        assert.ok(gates.includes(c.gate), `${tab.id}: ${c.fn} gate ${c.gate}`);
        // A function that is not offered, or is recorded as a gap, must not have a control.
        assert.ok(row!.reach === "control" || row!.reach === "auto", `${tab.id}: ${c.fn} is marked ${row!.reach}`);
      }
    }
  });

  it("every function that needs a control has one (owner rule R34)", () => {
    assert.deepEqual(unclaimed(declared.keys()), []);
  });

  it("a control row is declared by exactly the tabs it names; an automatic one by no other tab", () => {
    const wrong: string[] = [];
    for (const e of INVENTORY) {
      // An automatic row covered by something else is checked below.
      if ((e.reach !== "control" && e.reach !== "auto") || (!declared.has(e.id) && e.by)) {
        continue;
      }
      const named = [e.tab, ...(e.also || [])].filter(Boolean).map(String).sort();
      // An automatic row's home tab may only show the answer of a check, so it need not declare it.
      const wrongTabs = e.reach === "control" ? named.join() !== tabsOf(e.id).join()
        : tabsOf(e.id).some((tab) => !named.includes(tab));
      if (wrongTabs) {
        wrong.push(`${e.id}: row says [${named}], declared by [${tabsOf(e.id)}]`);
      }
    }
    assert.deepEqual(wrong, []);
  });

  it("every automatic row is declared by a tab, or names what runs it", () => {
    const bad: string[] = [];
    for (const e of INVENTORY.filter((x) => x.reach === "auto" && !declared.has(x.id))) {
      if (!e.by) {
        bad.push(`${e.id}: nothing runs it`);
      } else if (e.by.endsWith(".ts")) {
        // The named source file must exist and name the command.
        const file = path.join(EXTENSION, "src", ...e.by.split("/"));
        if (!fs.existsSync(file) || !new RegExp(`["']${commandOf(e.id)}["']`).test(fs.readFileSync(file, "utf8"))) {
          bad.push(`${e.id}: ${e.by} does not run it`);
        }
      } else if (!declared.has(e.by)) {
        bad.push(`${e.id}: covered by ${e.by}, which no tab declares`);
      }
    }
    assert.deepEqual(bad, []);
  });

  it("the functions no screen offers are the pinned list, and the plan file has a row for each", () => {
    assert.deepEqual(INVENTORY.filter((e) => e.reach === "missing").map((e) => e.id).sort(), [...MISSING].sort());
    const unreached = INVENTORY.filter((e) => ["missing", "unoffered", "blocked"].includes(e.reach)).map((e) => e.id);
    // Both directions: every unreached function has its table row, and every table row is unreached.
    const listed = [...repoFile("plans", "sidebar_unwired_functions.md").matchAll(/^\| `([^`]+)` \|/gm)].map((m) => m[1]);
    assert.deepEqual(listed.sort(), unreached.sort());
  });
});
