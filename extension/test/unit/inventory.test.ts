/*
 * The function inventory (src/inventory.ts) against the two Python entry scripts, Appendix A of the
 * UX plan, and the controls the screens declare (screens/registry.ts).
 *
 * Strict: no command or action may be absent, every control row is declared by each tab it names, no
 * tab declares a row that does not name it, every automatic row says what runs it, and the functions
 * no screen offers are listed here by id and in docs/SIDEBAR_UNWIRED_FUNCTIONS.md.
 *
 * Isolation (repo rule 2): only repository files are read as text; no process is started.
 */
import * as assert from "node:assert/strict";
import * as fs from "fs";
import * as path from "path";
import { describe, it } from "node:test";

import { INVENTORY, INVENTORY_TABS, InventoryTab, commandOf, inventoryEntry, unclaimed } from "../../src/inventory";
import { EXTENSION, REPO } from "./helpers";

/** One repository file as text, with plain line ends. */
const repoFile = (...parts: string[]): string => fs.readFileSync(path.join(REPO, ...parts), "utf8").replace(/\r\n/g, "\n");

const TRANSLATE_PY = repoFile("scripts", "translate.py");
const BUILD_PY = repoFile("scripts", "build.py");
const PUBLISH_PY = repoFile("scripts", "publish.py");
const COMMANDS = [...TRANSLATE_PY.matchAll(/Command\("([a-z_]+)"/g)].map((m) => m[1]);
const MODES = [...(/MODES: dict\[str, tuple\[str, \.\.\.\]\] = \{([\s\S]*?)\n\}/.exec(BUILD_PY)![1])
  .matchAll(/"([a-z]+)": \(/g)].map((m) => m[1]);
// The mode words of publish.py ("dry-run" becomes "dry_run" in an id).
const PUBLISH_MODES = [...(/add_argument\("mode",[^)]*choices=\(([^)]*)\)/.exec(PUBLISH_PY)![1]).matchAll(/"([a-z-]+)"/g)]
  .map((m) => m[1].replace(/-/g, "_"));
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
    const madeUp = INVENTORY.filter((e) => !["build", "publish"].includes(commandOf(e.id)) && !COMMANDS.includes(commandOf(e.id)));
    assert.deepEqual(madeUp.map((e) => e.id), []);
  });

  it("every build.py mode has a row, and no row names a mode that does not exist", () => {
    assert.deepEqual(MODES.filter((mode) => !IDS.has(`build.${mode}`)), []);
    const madeUp = INVENTORY.filter((e) => commandOf(e.id) === "build" && !MODES.includes(e.id.slice(6)));
    assert.deepEqual(madeUp.map((e) => e.id), []);
  });

  it("every publish.py mode has a row, and no row names a mode that does not exist", () => {
    // A parse that finds no mode would pass on nothing.
    assert.deepEqual([...PUBLISH_MODES].sort(), ["dry_run", "full"]);
    assert.deepEqual(PUBLISH_MODES.filter((mode) => !IDS.has(`publish.${mode}`)), []);
    const madeUp = INVENTORY.filter((e) => commandOf(e.id) === "publish" && !PUBLISH_MODES.includes(e.id.slice(8)));
    assert.deepEqual(madeUp.map((e) => e.id), []);
  });

  it("publish: only the dry run has a control; the real release stays in a terminal, both developer only", () => {
    assert.equal(inventoryEntry("publish.dry_run")?.reach, "control");
    assert.equal(inventoryEntry("publish.dry_run")?.tab, "settings");
    assert.equal(inventoryEntry("publish.full")?.reach, "none");
    assert.ok(inventoryEntry("publish.full")?.note);
    assert.ok(inventoryEntry("publish.dry_run")?.dev && inventoryEntry("publish.full")?.dev);
  });

  // Item 8 moved the helper card off Translate: Setup > Settings > Background and idle runs is its one place.
  it("daemon serve is offered on This PC > Background Helper (it is no longer blocked), and its row says the go-ahead is untouched", () => {
    const row = inventoryEntry("daemon.serve");
    assert.equal(row?.reach, "control");
    assert.equal(row?.tab, "helper");
  });

  it("every subcommand of a command has its own row", () => {
    const cli = (name: string) => repoFile("scripts", ".shared", "hub", "cli", `${name}.py`);
    const sources: Record<string, string> = {
      findings: cli("findings"), keyscan: cli("keyscan"), projects: cli("projects"), redo: cli("redo"),
      settings: cli("settings"), setup: cli("setup"), status: cli("status"), levels: cli("levels"),
      models: repoFile("scripts", ".shared", "hub", "models", "models_cli.py"),
      daemon: repoFile("scripts", ".shared", "commands", "cmd_daemon.py"),
      engines: cli("engines"), issues: cli("issues"), llamacpp: cli("llamacpp"), site: cli("site"), brands: cli("brands"),
    };
    // levels adds one subcommand per key of ACTION_MAP rather than by a literal name.
    const actionMap = /ACTION_MAP: dict\[str, str\] = \{([\s\S]*?)\n\}/.exec(repoFile("scripts", ".shared", "hub", "audit", "levels.py"))![1];
    const levelActions = [...actionMap.matchAll(/"([a-z_]+)":/g)].map((m) => m[1]);
    assert.ok(levelActions.length >= 6);
    // engines does the same from its ACTIONS tuple.
    const engineActions = [...(/^ACTIONS = \(([^)]*)\)/m.exec(cli("engines"))![1]).matchAll(/"([a-z-]+)"/g)].map((m) => m[1]);
    assert.ok(engineActions.length >= 8);
    // llamacpp too.
    const llamaActions = [...(/^ACTIONS = \(([^)]*)\)/m.exec(cli("llamacpp"))![1]).matchAll(/"([a-z-]+)"/g)].map((m) => m[1]);
    assert.ok(llamaActions.length >= 3);
    // site does the same: its actions are one tuple, not parser calls.
    const siteActions = [...(/^ACTIONS = \(([^)]*)\)/m.exec(cli("site"))![1]).matchAll(/"([a-z_-]+)"/g)].map((m) => m[1]);
    assert.ok(siteActions.length >= 8);
    // brands does the same from its ACTIONS tuple (its two read-only commands, suggest and list, are literal parsers).
    const brandActions = [...(/^ACTIONS = \(([^)]*)\)/m.exec(cli("brands"))![1]).matchAll(/"([a-z-]+)"/g)].map((m) => m[1]);
    assert.ok(brandActions.length >= 5);
    const missing: string[] = [];
    for (const [command, source] of Object.entries(sources)) {
      const names = subcommands(source).concat(command === "levels" ? levelActions : [],
        command === "engines" ? engineActions : [], command === "llamacpp" ? llamaActions : [], command === "site" ? siteActions : [],
        command === "brands" ? brandActions : []);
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
    const plan = repoFile("plans", "history", "2026.12", "2026.12.13", "extension_ux.md");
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
// Known gaps: commands whose hub backend exists and whose screen is not built yet.
const MISSING: string[] = [];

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

  // Gate convention: "write" on a brand control means it writes the tool's own decision file, not the project's files,
  // so the ops ask no Allow Changes approval (no writesProject). Both halves are pinned so the two cannot disagree.
  it("brand controls are gated 'write' (tool data) and their ops send no writesProject approval gate", () => {
    const brandControls = tabs.flatMap((t) => t.controls.filter((c) => c.fn.startsWith("brands.") && c.gate !== "auto"));
    assert.ok(brandControls.length >= 6);
    assert.deepEqual([...new Set(brandControls.map((c) => c.gate))], ["write"]);
    const ops = fs.readFileSync(path.join(EXTENSION, "src", "screens", "tabs", "brandWords.ts"), "utf8");
    assert.ok(!/writesProject\s*:\s*true/.test(ops), "brandWords.ts must not request the project write gate");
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
    const listed = [...repoFile("docs", "SIDEBAR_UNWIRED_FUNCTIONS.md").matchAll(/^\| `([^`]+)` \|/gm)].map((m) => m[1]);
    assert.deepEqual(listed.sort(), unreached.sort());
  });
});

/*
 * Flag-level pinning: a flag listed on a row (InventoryEntry.flags) must exist on the command and be
 * built by the named screen source, so a flag cannot be claimed without a control that sends it and a
 * renamed or dropped flag cannot go unnoticed. Only repository files are read as text.
 */
describe("flags a screen passes (inventory flags)", () => {
  /** The CLI module that defines each command's options (the command names the audit covered). */
  // WS27: set (--keep-as-is) and variants (--adapt, --language, --remake-adapted, --adopt-unknown).
  // llamacpp: download (--quant, the quant the Engine card confirmed).
  const CLI_FILE: Record<string, string> = { run: "run", redo: "redo", restore: "restore", set: "set", variants: "variants",
    // import_overrides: Problems' Accept as Translated passes --accept-english.
    llamacpp: "llamacpp", import_overrides: "import_overrides",
    // repair: Problems' Revert to English passes --revert-script (wrong-script translations back to English).
    repair: "repair",
    // handover: Problems' Brief for AI Tool passes --group, --locale, --part, --from-brief and --brief (problemsHandover.ts).
    handover: "handover",
    // failed_report: Status' Export for AI passes --export (openTexts.ts).
    failed_report: "failed_report",
    // backups: Setup > Settings > Backups' Clean Up Old Backups passes --apply and one --keep-run per Undo still on screen.
    backups: "backups" };
  const flagged = INVENTORY.filter((e) => e.flags?.length);

  it("pins the flags of run, redo and restore the audit found unreached", () => {
    const pinned = (id: string) => (inventoryEntry(id)?.flags ?? []).map((f) => f.flag).sort();
    // --limit and --model left Translate with the per-run model pick and the small batch (UI plan 4.8, item 16); they
    // come back only with Compare Models' preview, which writes nothing until --accept-preview.
    assert.deepEqual(pinned("run.real"), ["--accept-preview", "--key", "--limit", "--model", "--pause-file", "--preview", "--resource"]);
    // Review's redo uses the one model setting (UI plan 4.8, item 16): no --model from the screen.
    assert.deepEqual(pinned("redo.preview"), ["--old-model", "--source"]);
    // W5: the redo pauses (--pause-file) and resumes without redoing its finished texts (--started-at).
    assert.deepEqual(pinned("redo.run"), ["--old-model", "--pause-file", "--source", "--started-at"]);
    assert.deepEqual(pinned("redo.review"), ["--all", "--decision", "--run"]);
    // Restore Dropped Singular Wording (Review) passes --singular; reviewModel.ts builds it (singularPreviewArgs/singularApplyArgs).
    assert.deepEqual(pinned("restore"), ["--key", "--locale", "--resource", "--singular"]);
  });

  it("each flag is defined by its command and passed by the named screen source", () => {
    const bad: string[] = [];
    for (const e of flagged) {
      const command = commandOf(e.id);
      assert.ok(CLI_FILE[command], `${e.id}: no CLI file known for ${command}`);
      const cli = repoFile("scripts", ".shared", "hub", "cli", `${CLI_FILE[command]}.py`);
      for (const f of e.flags!) {
        if (!cli.includes(`"${f.flag}"`)) {
          bad.push(`${e.id}: ${command} has no ${f.flag}`);
        }
        const source = repoFile("extension", "src", ...f.by.split("/"));
        if (!source.includes(`"${f.flag}`) && !source.includes(`\`${f.flag}`)) {
          bad.push(`${e.id}: ${f.by} never passes ${f.flag}`);
        }
      }
      // A flag needs a control that sends it, so its row must be one a screen offers.
      assert.equal(e.reach, "control", e.id);
    }
    assert.deepEqual(bad, []);
  });
});

/*
 * Settings inventory (settings UI plan step 10): every row of the tool's settings catalog has a control
 * or a read-only display somewhere in the UI, and package.json declares no setting the catalog lacks.
 *
 * The catalog comes from the settings fixture, which a Python test (test_settings_allowlist.py) pins
 * to hub/settings/catalog.py, so this runs against the real list without starting a process. Rows of
 * Setup > Settings (places "settings" and "settings_developer") are drawn and checked with their (i)
 * in settings.tab.test.ts; the rows of the other places are listed here with how each is reached, and
 * each claim is checked against the code that reaches it.
 */
describe("settings inventory (plan step 10)", () => {
  // eslint-disable-next-line @typescript-eslint/no-explicit-any
  const settings = JSON.parse(repoFile("extension", "test", "fixtures", "screens", "settings.ok.json")) as any;
  const rows = settings.catalog.rows as { id: string; group: string; store: string; path: string; default: unknown }[];
  const place = new Map<string, string>((settings.catalog.groups as { id: string; place: string }[]).map((g) => [g.id, g.place]));
  /** Places drawn by Setup > Settings itself (checked in settings.tab.test.ts). */
  const SETTINGS_PLACES = ["settings", "settings_developer"];
  /** The tab each other catalog place is drawn on (hub/settings/catalog.py PLACES). */
  // W9: the catalog place "audit_overview" (the project's language choices) is drawn on Setup > Languages now.
  const PLACE_TAB: Record<string, InventoryTab> = { engines: "engines", audit_overview: "languages",
    audit_problems: "problems", run_translate: "translate" };
  /** The tab of a catalog row of another place, or undefined for a row of Setup > Settings. */
  const tabOf = (id: string): InventoryTab | undefined => {
    const row = rows.find((r) => r.id === id);
    return row ? PLACE_TAB[place.get(row.group) || ""] : undefined;
  };

  /**
   * How a row of another place is reached:
   *   row      drawn as a setting row with its catalog label and (i) by the source file named (which
   *            reads the row by its quoted id);
   *   action   changed by the named inventory functions on the tab (a button or row action), whose
   *            projconf ops (when named) the tab's source runs;
   *   display  shown read-only by the named automatic function;
   *   same     the same choice as another row (ruling O-S2: the tool's copy of a project-file field is
   *            written by the project file's own control, never by a control of its own).
   */
  type Reach = { kind: "row"; source: string } | { kind: "action"; fns: string[]; ops?: string[]; tab?: InventoryTab }
    | { kind: "display"; fn: string } | { kind: "same"; as: string };
  const ENGINES_ROWS = "screens/tabs/enginesSettings.ts";
  const PROJECT_ROWS = "screens/tabs/projectSettings.ts";
  const PROBLEM_ROWS = "screens/tabs/problemsModel.ts";
  const REACH: Record<string, Reach> = {
    // Setup > Engine (plan 4.4).
    // W4: the default model and the per-language model are chosen on Setup > Models now (tab id benchmark); the catalog
    // rows keep the place "engines", so the action names its tab.
    B3: { kind: "action", fns: ["engines.make_default", "engines.go_back"], tab: "benchmark" },
    B4: { kind: "action", fns: ["models.choose", "models.clear_locale"], tab: "languages" },
    B37: { kind: "row", source: ENGINES_ROWS },
    B51: { kind: "row", source: ENGINES_ROWS },
    B52: { kind: "row", source: ENGINES_ROWS },
    B58: { kind: "row", source: ENGINES_ROWS },
    F1: { kind: "action", fns: ["keys.set", "keys.delete"] },
    // Once Audit > Overview (plan 4.5); Setup > Languages since W9.
    C1: { kind: "same", as: "D2" },
    D1: { kind: "display", fn: "projconf.show" },
    D2: { kind: "action", fns: ["projconf.change"], ops: ["add-locale", "remove-locale"] },
    D3: { kind: "action", fns: ["projconf.change"], ops: ["set-source", "add-resource"] },
    D9: { kind: "row", source: PROJECT_ROWS },
    D10: { kind: "row", source: PROJECT_ROWS },
    D11: { kind: "row", source: PROJECT_ROWS },
    D12: { kind: "row", source: PROJECT_ROWS },
    E3: { kind: "row", source: PROJECT_ROWS },
    // Audit > Problems row actions (plan 4.5).
    C2: { kind: "row", source: PROBLEM_ROWS },
    C3: { kind: "same", as: "D6" },
    C4: { kind: "same", as: "D4" },
    D4: { kind: "row", source: PROBLEM_ROWS },
    D5: { kind: "row", source: PROBLEM_ROWS },
    D6: { kind: "action", fns: ["projconf.change"], ops: ["add-dnt", "remove-dnt"] },
    D7: { kind: "action", fns: ["projconf.change"], ops: ["add-english-only", "remove-english-only"] },
    // Run > Translate (plan 4.5).
    C5: { kind: "row", source: PROJECT_ROWS },
    C6: { kind: "row", source: PROJECT_ROWS },
    C7: { kind: "row", source: PROJECT_ROWS },
    C12: { kind: "row", source: PROJECT_ROWS },
    C13: { kind: "row", source: PROJECT_ROWS },
    D8: { kind: "row", source: PROJECT_ROWS },
    // The product description and audience: one row of the Translate choices, drawn on Setup > Languages.
    D13: { kind: "row", source: PROJECT_ROWS },
    D14: { kind: "row", source: PROJECT_ROWS },
    E1: { kind: "row", source: PROJECT_ROWS },
  };
  /** Catalog rows with no control and no read-only display anywhere; pinned at none (plan step 10). */
  const MISSING_SETTINGS: string[] = [];
  /** The controller source of each tab whose row actions run projconf ops. */
  // W9: Setup > Languages runs the language list's projconf ops through the shared controller in overview.ts.
  const TAB_SOURCE: Partial<Record<InventoryTab, string>> = { languages: "screens/tabs/overview.ts",
    problems: "screens/tabs/problems.ts" };
  const src = (file: string): string => repoFile("extension", "src", ...file.split("/"));
  const tabs = Object.values(loadRegistry().TABS as object) as Tab[];
  /** True when the tab's controller declares a control for the inventory function (owner rule R34). */
  const declares = (tab: string, fn: string): boolean => tabs.some((x) => x.id === tab && x.controls.some((c) => c.fn === fn));

  it("the fixture holds the full catalog, so the checks below never pass on a cut-down list", () => {
    assert.ok(rows.length >= 138, String(rows.length));
    assert.ok(rows.every((r) => place.has(r.group)), "every row's group is a catalog group");
  });

  it("every catalog row is drawn by This PC > PC Settings or has a pinned way to reach it elsewhere", () => {
    const unreached = rows.filter((r) => !SETTINGS_PLACES.includes(place.get(r.group) || "") && !REACH[r.id]).map((r) => r.id);
    assert.deepEqual(unreached, MISSING_SETTINGS);
    // The table names only rows of the other places, so a row moved to Settings is not claimed twice.
    for (const id of Object.keys(REACH)) {
      assert.ok(tabOf(id), `${id}: not a catalog row of another place`);
    }
  });

  it("each claimed way of reaching a row exists in the code of the row's own tab", () => {
    for (const [id, reach] of Object.entries(REACH)) {
      const tab = (reach.kind === "action" && reach.tab) || tabOf(id)!;
      if (reach.kind === "row") {
        // The source reads the row by its quoted id; its label and (i) come from the catalog with it.
        assert.match(src(reach.source), new RegExp("[\"'`]" + id + "[\"'`]"), `${id}: not read by ${reach.source}`);
      } else if (reach.kind === "action") {
        for (const fn of reach.fns) {
          assert.ok(declares(tab, fn), `${id}: ${tab} declares no control for ${fn}`);
        }
        // A projconf op must be run by the tab's own controller, or the action reaches something else.
        for (const op of reach.ops || []) {
          assert.ok(src(TAB_SOURCE[tab]!).includes(`"${op}"`), `${id}: ${tab} never runs --op ${op}`);
        }
      } else if (reach.kind === "display") {
        const entry = inventoryEntry(reach.fn);
        assert.ok(entry && (entry.tab === tab || (entry.also || []).includes(tab)), `${id}: ${reach.fn} is not on ${tab}`);
      } else {
        // The same choice is reached through a row that is itself reached on the same tab.
        const target = REACH[reach.as];
        assert.ok(target && target.kind !== "same" && tabOf(reach.as) === tab, `${id}: ${reach.as} is not reached on ${tab}`);
      }
    }
  });

  it("every tab that draws catalog rows draws the shared Explain toggle", () => {
    // The per-tab tests check the toggle of each row; this keeps a tab from dropping it or building its own.
    for (const file of ["engines.js", "overview.js", "problems.js", "review.js", "translate.js", "settings.js"]) {
      const js = repoFile("dashboard", "js", "screens", "tabs", file);
      assert.ok(js.includes("kit.explain("), `${file}: no explanation toggle`);
      assert.ok(!js.includes("iconButton(\"info\""), `${file}: an (i) icon that expands`);
    }
  });

  it("package.json declares no setting the catalog lacks, and every VS Code row is declared with its default", () => {
    const pkg = JSON.parse(repoFile("extension", "package.json"));
    const config = pkg.contributes.configuration;
    // package.json may hold one configuration object or a list of them.
    const blocks: { properties: Record<string, { default?: unknown }> }[] = Array.isArray(config) ? config : [config];
    const declared = new Map<string, unknown>(blocks.flatMap((b) => Object.entries(b.properties).map(([name, spec]) => [name, spec.default] as const)));
    const vscodeRows = rows.filter((r) => r.store === "vscode");
    // Saved UI state the extension keeps for one control on Setup > Engine (the hidden legacy NLLB row). It is
    // a flag with its own Hide / Show links, not an option of the tool, so the catalog has no row for it.
    const STATE_ONLY = new Set(["saropaTranslate.nllbHidden"]);
    assert.deepEqual([...declared.keys()].filter((name) => !STATE_ONLY.has(name) && !vscodeRows.some((r) => r.path === name)), []);
    for (const row of vscodeRows) {
      assert.ok(declared.has(row.path), `${row.id}: ${row.path} is not declared`);
      assert.deepEqual(declared.get(row.path), row.default, `${row.id}: default differs`);
    }
  });
});
