/*
 * The sidebar (owner rules R34-R38): three sections, the section options and overflow menus, the owner
 * go-ahead, the links into the screens, the project of this window, and the single "folder not set"
 * notice. That every command-line function has a control is inventory.test.ts.
 *
 * Isolation (repo rule 2): no process is started and no real hub folder is read; file reads are
 * fakes, and only repository files (extension sources and package.json) are read as text.
 */
import * as assert from "node:assert/strict";
import * as fs from "fs";
import * as path from "path";
import { describe, it } from "node:test";

import { AGENT_MARKER_NAMES, AGENT_MARKER_PREFIXES, CLICK_ENV, LEAKED_BY_ANOTHER_EXTENSION, OWNER_GO_ENV, USER_CONFIG_NAMES, changesApproval, childEnvFor, isAgentMarker } from "../../src/pageGate";
import { devCheckout, repoRoot } from "../../src/paths";
import { loadFixtures } from "../../src/screens/fixtures";
import { DirEntry, currentFolder, hasTranslationFiles, newestLog, registeredName, samePath, toolRecord } from "../../src/project";
import { CheckKind, CheckResult } from "../../src/checks/types";
import { GEAR_OPTIONS, HIDDEN_TABS, SECTION_IDS, SECTION_TABS, TAB_IDS as ALL_TAB_IDS, TabId } from "../../src/screens/protocol";

// The Issues record is the History filter of Problems: it has no sidebar row, so the rows are every tab but the hidden ones.
const TAB_IDS = ALL_TAB_IDS.filter((id) => !HIDDEN_TABS.includes(id));
import { sectionLabel, tabLabel } from "../../src/screens/registry";
import { SETUP_FAILURES, SETUP_WARNINGS, setupLevel, STATUS_ICONS } from "../../src/screens/status";
import { COUNTED_TABS, ENTRY_CHECKS, OVERFLOW_ACTIONS, OncePerSession, SIDEBAR_CLICK, SidebarInput, TRANSLATE_READY_CONTEXT, badgeFor,
  blockedWords, clockTime, rowSelection, sectionOptions, sections, sidebarState, tabOfPage } from "../../src/sidebarModel";
import { EXTENSION, t } from "./helpers";

const MANIFEST = JSON.parse(fs.readFileSync(path.join(EXTENSION, "package.json"), "utf8"));
const EXTENSION_TS = fs.readFileSync(path.join(EXTENSION, "src", "extension.ts"), "utf8");

describe("setup severity", () => {
  it("red only for a check that failed; anything the person can fix is yellow", () => {
    assert.equal(setupLevel("check.failed"), "problem");
    for (const code of ["ollama.missing", "ollama.stopped", "models.not_installed", "models.too_big"]) {
      assert.equal(setupLevel(code), "attention", code);
    }
    // A setup check that broke is a failure; keys that could not be read stay a warning.
    assert.equal(setupLevel("setup.probe_failed"), "problem");
    assert.equal(setupLevel("setup.keys.unreadable"), "attention");
    // A code nobody classified is never shown as a mere warning.
    assert.equal(setupLevel("setup.brand_new.failure"), "problem");
  });

  // The codes come from the files that define them, so a new one fails here until it is classified.
  it("every setup code is classified exactly once", () => {
    const read = (...parts: string[]) => fs.readFileSync(path.join(EXTENSION, ...parts), "utf8");
    // The values of one string union such as `state: "ok" | "no_tool";`.
    const union = (source: string, pattern: RegExp) => pattern.exec(source)![1].match(/"([a-z_]+)"/g)!.map((s) => s.slice(1, -1));

    // Every detail key the hub's setup check can put on an item. Text for instructions, previews,
    // the command line and the fix results is not a state of an item.
    const folder = ["..", "scripts", ".shared", "hub", "setup"];
    const hub = fs.readdirSync(path.join(EXTENSION, ...folder)).filter((f) => f.endsWith(".py"))
      .map((f) => read(...folder, f)).join("\n");
    const details = [...new Set((hub.match(/"setup\.[a-z0-9_.]+"/g) || []).map((s) => s.slice(1, -1)))]
      .filter((c) => !/^setup\.(instr|preview|fix|cli|state|value|size)\./.test(c));
    // Details that only ever sit on an item that is "ok", so no level is asked for them.
    const fineOnly = ["setup.folder.present", "setup.store.present", "setup.store.leftover", "setup.ollama.installed", "setup.ollama.running",
      "setup.python.ok", "setup.nvidia_smi.ok", "setup.models.installed", "setup.keys.present",
      "setup.storage.engines_applied", "setup.storage.cache_applied", "setup.update.current",
      "setup.gpu.sysmem_unread",
      // The neutral "using the automatic pick" note is an OK item (hub/setup/checks.py _automatic_reason), so it
      // never asks for a level; its four sentence keys are details of that one OK item.
      "setup.models.automatic", "setup.models.automatic_no_card", "setup.models.automatic_small", "setup.models.automatic_card"];

    // The states the extension names itself, from the types that define them.
    const types = read("src", "checks", "types.ts");
    const kinds = read("src", "checks", "kinds", "engines.ts");
    // "ok" needs no level, and an unopened folder is not a stop on the Engine tab.
    const unavailable = union(types, /interface PrereqData \{[\s\S]*?state: ([^;]+);/)
      .filter((s) => s !== "ok" && s !== "no_folder").map((s) => `unavailable.${s}`);
    // A default model that is "current", "old" or "unknown" gets its level without setupLevel.
    const model = union(kinds, /default: \{[\s\S]*?state: ([^;]+);/)
      .filter((s) => !["current", "old", "unknown"].includes(s)).map((s) => `models.${s}`);
    // The codes written out in a call, such as setupLevel("check.failed").
    const calls = ["engines.ts", "settings.ts"].map((f) => read("src", "screens", "tabs", f))
      .concat(read("src", "sidebarModel.ts")).join("\n");
    const literal = (calls.match(/setupLevel\("[a-z_.]+"\)/g) || []).map((s) => s.slice(12, -2));

    // The two project-file states built as `files.${data.state}`.
    const codes = [...new Set([...details.filter((c) => !fineOnly.includes(c)), ...unavailable, ...model,
      ...literal, "files.no_files", "files.failed"])];
    // Guards against a pattern that silently stopped matching.
    assert.ok(details.length > 30 && unavailable.length && model.length && literal.length);
    for (const code of codes) {
      assert.equal(Number(SETUP_FAILURES.has(code)) + Number(SETUP_WARNINGS.has(code)), 1, `${code} is not classified once`);
    }
    // And nothing stale: a listed code no source produces any more.
    assert.deepEqual([...SETUP_FAILURES, ...SETUP_WARNINGS].filter((c) => !codes.includes(c)), []);
  });
});

describe("sections (R36)", () => {
  // The sidebar rows follow protocol.SECTION_TABS (the screens' tab order), so the two surfaces cannot drift apart again.
  it("every sidebar section lists its rows in the screen's tab order", () => {
    for (const s of sections(t)) {
      const shown = s.entries.map((e) => e.tab);
      assert.deepEqual(shown, SECTION_TABS[s.id].filter((id) => shown.includes(id)));
    }
  });

  it("Translate, Check, then Setup (W4); Models is the Setup row right after Engine (W4 engine/model split)", () => {
    const s = sections(t);
    // W4 (owner decision D2): the daily task first, the one-time setup last.
    assert.deepEqual(s.map((x) => x.title), ["Translate", "Check", "Setup", "This PC"]);
    // Languages is the project's own setup (UI plan 4.3a). Owner ruling (engine/model split): Models (the former
    // Compare Models) is the row right after Engine. W10 (D4): Finish is named Commit.
    assert.deepEqual(s.map((x) => x.entries.map((e) => e.label)), [["Translate", "Activity", "Review", "Commit", "Website"],
      // W9: no Overview row; its language table is the Translate home's.
      ["Problems", "Reports", "Logs", "For Translators"], ["Languages", "After Translating", "Project Settings"],
      // W11: "This PC", the same for every project; Models right after Engine (owner ruling).
      ["Engine", "Models", "Projects", "Background Helper", "PC Settings"]]);
    // The tab strip and editor show the same names as the sidebar.
    for (const e of s.flatMap((x) => x.entries)) {
      assert.equal(e.label, tabLabel(e.tab, t), e.tab);
    }
    // Owner ruling: screen titles equal sidebar names; each section is one screen with exactly its tabs. The screens'
    // own order (SECTION_IDS) is a contract with the webview and stays as it was.
    assert.deepEqual(s.map((x) => x.id), ["run", "audit", "setup", "pc"]);
    assert.deepEqual([...s.map((x) => x.id)].sort(), [...SECTION_IDS].sort());
    assert.deepEqual(s.map((x) => x.title), s.map((x) => sectionLabel(x.id, t)));
    // One word and an icon each and the entries are
    // exactly the screen tabs.
    for (const e of s.flatMap((x) => x.entries)) {
      // After Translating is named for the task the owner could not find otherwise (owner request).
      assert.match(e.label, e.tab === "after" ? /^After Translating$/ : e.tab === "translators" ? /^For Translators$/
        : ["helper", "projectSettings", "settings"].includes(e.tab) ? /^(Background Helper|Project Settings|PC Settings)$/ : /^[A-Z][a-z]+$/);
      assert.ok(e.icon);
    }
    assert.deepEqual(s.flatMap((x) => x.entries.map((e) => e.tab)).sort(), [...TAB_IDS].sort());
  });

  it("package.json has the container with the activity-bar icon and the four views, Setup and This PC last and collapsed", () => {
    const c = MANIFEST.contributes;
    assert.equal(c.viewsContainers.activitybar[0].icon, "media/saropa-translate-activitybar.svg");
    assert.ok(fs.existsSync(path.join(EXTENSION, c.viewsContainers.activitybar[0].icon)));
    assert.deepEqual(c.views.saropaTranslate.map((v: { id: string }) => v.id), sections(t).map((s) => s.view));
    // Only Setup starts collapsed: the home's steps lead into it when needed.
    assert.deepEqual(c.views.saropaTranslate.filter((v: { visibility?: string }) => v.visibility === "collapsed")
      .map((v: { id: string }) => v.id), ["saropaTranslate.setup", "saropaTranslate.pc"]);
  });

  // Activity plan surface 2: no run percent badge; the problem count on Check is the only badge.
  it("one badge only: the problem count on Check", () => {
    assert.equal(badgeFor(3, true, t)?.value, 3);
    assert.equal(badgeFor(0, true, t), undefined);
    assert.equal(badgeFor(null, true, t), undefined);
    assert.equal(badgeFor(3, false, t), undefined);
    const src = fs.readFileSync(path.join(EXTENSION, "src", "sidebar.ts"), "utf8");
    assert.equal(src.match(/\.badge\s*=/g)?.length, 1);
    assert.match(src, /view\.badge = badgeFor\(state\.badge, true, this\.t\);/);
    // TreeView.badge needs VS Code 1.72 or later.
    const [major, minor] = String(MANIFEST.engines.vscode).replace(/^\^/, "").split(".").map(Number);
    assert.ok(major > 1 || minor >= 72);
  });
});

describe("section gear and overflow menus", () => {
  const titleMenu = MANIFEST.contributes.menus["view/title"] as { command: string; when: string; group: string }[];
  const props = MANIFEST.contributes.configuration.properties;

  it("each section has a gear in its title bar and its overflow actions", () => {
    for (const s of sections(t)) {
      // The tool-location action adds a condition after the view test.
      const mine = titleMenu.filter((m) => m.when.split(" && ")[0] === `view == ${s.view}`);
      const gear = mine.filter((m) => m.group === "navigation");
      assert.deepEqual(gear.map((m) => m.command), [`saropaTranslate.${s.id}Options`]);
      const cmd = MANIFEST.contributes.commands.find((x: { command: string }) => x.command === gear[0].command);
      assert.equal(cmd.icon, "$(gear)");
      assert.deepEqual(mine.filter((m) => m.group !== "navigation").map((m) => m.command),
        OVERFLOW_ACTIONS[s.id].map((o) => `saropaTranslate.${o}`));
    }
  });

  it("W4: no What Is Running title icon, and Stop, Pause and Resume left the overflow menu for the run rows", () => {
    assert.ok(!titleMenu.some((m) => m.command === "saropaTranslate.showRunning"));
    for (const id of ["stopRun", "pauseRun", "resumeRun"]) {
      assert.ok(!titleMenu.some((m) => m.command === `saropaTranslate.${id}`), id);
    }
    // The quick pick stays reachable from the Command Palette (not hidden there).
    const palette = MANIFEST.contributes.menus.commandPalette as { command: string; when: string }[];
    assert.ok(!palette.some((m) => m.command === "saropaTranslate.showRunning" && m.when === "false"));
  });

  // Activity plan surfaces 2 and 4: no run rows, so no row icons but the Translate row's play icon, and no job pickers.
  it("the only row icon is the Translate row's play icon; run rows and job pickers are gone", () => {
    const items = MANIFEST.contributes.menus["view/item/context"] as { command: string; when: string; group: string }[];
    assert.deepEqual(items.map((m) => [m.command, m.when]), [["saropaTranslate.translateNow", `view == saropaTranslate.run && viewItem == ${TRANSLATE_READY_CONTEXT}`]]);
    const all = JSON.stringify(MANIFEST.contributes.commands);
    for (const id of ["runJobNow", "pauseJob", "resumeJob", "cancelJob", "setJobPriority", "moveJob"]) {
      assert.ok(!all.includes(`saropaTranslate.${id}"`), id);
    }
    const src = fs.readFileSync(path.join(EXTENSION, "src", "sidebar.ts"), "utf8");
    assert.doesNotMatch(src, /runItem|detailItem|revealRun|"idle"/);
    // Show It and What Is Running open Activity.
    assert.match(EXTENSION_TS, /register\(SHOW_RUN_COMMAND, \(runId\?: unknown\) => this\.showRun\(runId\)\)/);
    // \r?\n: a Windows checkout of extension.ts has CRLF line ends, which the bare \n never matched.
    assert.match(EXTENSION_TS, /private showRunning\(\): void \{\r?\n    this\.openScreen\("activity"\);/);
  });

  it("switching and listing projects are gone; locating the tool hides when it is bundled", () => {
    const all = JSON.stringify(MANIFEST) + EXTENSION_TS;
    assert.ok(!/switchProject|showProjects|showToolActions|runAudit"/.test(all));
    const locate = titleMenu.find((m) => m.command === "saropaTranslate.chooseRepoFolder");
    assert.equal(locate?.when, "view == saropaTranslate.setup && !saropaTranslate.toolBundled");
  });

  it("the gears are the contract C-F options, and none is disabled now that idle runs work (plan 9.2)", () => {
    const all = Object.values(sectionOptions(t)).flat();
    assert.deepEqual(all.map((o) => o.key).sort(), Object.keys(GEAR_OPTIONS).sort());
    assert.deepEqual(all.filter((o) => o.disabled).map((o) => o.key), []);
    // Owner ruling O7: the daily online check is on by default.
    assert.equal(GEAR_OPTIONS["setup.onlineModelCheck"], true);
  });

  it("every option is a real boolean setting with the same default, and every menu command is registered", () => {
    for (const opts of Object.values(sectionOptions(t))) {
      for (const o of opts) {
        assert.equal(props[`saropaTranslate.${o.key}`]?.type, "boolean", o.key);
        assert.equal(props[`saropaTranslate.${o.key}`].default, o.def, o.key);
      }
    }
    for (const m of titleMenu) {
      assert.ok(EXTENSION_TS.includes(`register("${m.command}"`), m.command);
    }
  });

});

describe("the owner go-ahead", () => {
  it("only a model run, and only after its confirm click, gets it, for that child alone", () => {
    const inherited = { PATH: "p", [OWNER_GO_ENV]: "run-it", SAROPA_TRANSLATE_TARGET: "x" };
    assert.equal(childEnvFor(inherited, false, false)[OWNER_GO_ENV], undefined);
    assert.equal(childEnvFor(inherited, false, true)[OWNER_GO_ENV], undefined);
    assert.equal(childEnvFor(inherited, true, false)[OWNER_GO_ENV], undefined);
    assert.equal(childEnvFor(inherited, true, true)[OWNER_GO_ENV], "run-it");
    assert.equal(childEnvFor(inherited, true, true).SAROPA_TRANSLATE_TARGET, undefined);
    assert.equal(childEnvFor(inherited, false, false).PATH, "p");
    // The base environment object is never changed.
    assert.equal(inherited[OWNER_GO_ENV], "run-it");
  });

  it("an owner-signaled child run drops the variable another extension leaks and every other agent marker the guard reads", () => {
    const inherited = { CLAUDE_AGENT_SDK_VERSION: "0.3.332", CLAUDECODE: "1", CLAUDE_CODE_ENTRYPOINT: "sdk-ts" };
    const clicked = childEnvFor(inherited, true, true);
    assert.equal(clicked.CLAUDE_AGENT_SDK_VERSION, undefined);
    // A real agent session keeps its other markers, so the Python gate still refuses it.
    assert.equal(clicked.CLAUDECODE, undefined);
    assert.equal(clicked.CLAUDE_CODE_ENTRYPOINT, undefined);
    // Jobs the owner queued or set to run by themselves carry an owner signal too: the same markers are dropped without a click.
    const optIn = childEnvFor(inherited, true, false, [], "opt-in");
    assert.deepEqual(Object.keys(optIn).filter(isAgentMarker), []);
    // No owner signal (a check, a probe): the environment is left as it is.
    assert.deepEqual(Object.keys(childEnvFor(inherited, true, false)).filter(isAgentMarker).sort(), Object.keys(inherited).sort());
  });

  it("an automatic after_run run (the owner's opt-in) drops every marker, in any case, and gets no consent signal", () => {
    // The extension starts run-auto with no click; the leak alone made the tool refuse every automatic step.
    const inherited = { Claude_Agent_Sdk_Version: "0.3.332", CLAUDECODE: "1", CLAUDE_CODE_ENTRYPOINT: "sdk-ts" };
    for (const args of [["after_run", "d:\\p", "run-auto", "--json"], ["after_run", "d:\\p", "run-auto", "--when", "before", "--json"]]) {
      const env = childEnvFor(inherited, false, false, args, "opt-in");
      assert.equal(env.Claude_Agent_Sdk_Version, undefined, args.join(" "));
      // The opt-in is the owner's own saved setting: the other markers go as well.
      assert.equal(env.CLAUDECODE, undefined);
      assert.equal(env.CLAUDE_CODE_ENTRYPOINT, undefined);
      assert.equal(env[CLICK_ENV], undefined);
      assert.equal(env[OWNER_GO_ENV], undefined);
    }
    // Another after_run command with no owner signal (a list) keeps the environment it inherited.
    assert.equal(childEnvFor(inherited, false, false, ["after_run", "d:\\p", "list", "--json"]).Claude_Agent_Sdk_Version, "0.3.332");
  });

  it("only a clicked approval change drops every agent marker; user config and other commands keep theirs", () => {
    const inherited = { CLAUDE_AGENT_SDK_VERSION: "0.3.332", ClaudeCode: "1", CLAUDE_CODE_ENTRYPOINT: "sdk-ts",
      CURSOR_AGENT: "1", CLAUDE_CODE_TMPDIR: "D:\\t", PATH: "p" };
    for (const args of [["projects", "approve", "my_app", "--yes"], ["projects", "revoke", "my_app"]]) {
      const env = childEnvFor(inherited, false, true, args);
      // Every marker the Python guard reads is gone, compared without case as on Windows.
      assert.deepEqual(Object.keys(env).filter(isAgentMarker), [], args.join(" "));
      assert.equal(env.CLAUDE_CODE_TMPDIR, "D:\\t");
      assert.equal(env.PATH, "p");
      // The owner go-ahead is never added for an approval.
      assert.equal(env[OWNER_GO_ENV], undefined);
    }
    // Not clicked and no owner signal: the markers stay (the Python guard then refuses the approval, as it must for an agent).
    assert.equal(childEnvFor(inherited, false, false, ["projects", "approve", "my_app", "--yes"]).ClaudeCode, "1");
    const other = childEnvFor(inherited, false, true, ["setup", "fix", "x"]);
    assert.equal(other.ClaudeCode, undefined);
    assert.equal(other.CURSOR_AGENT, undefined);
    assert.equal(other.CLAUDE_CODE_TMPDIR, "D:\\t");
    assert.equal(changesApproval(["projects", "list"]), false);
  });

  it("the marker list matches AGENT_ENV_NAMES and AGENT_ENV_PREFIXES in target_paths.py", () => {
    // Kept by hand in two languages, so this test fails when one side changes without the other.
    const py = fs.readFileSync(path.join(EXTENSION, "..", "scripts", ".shared", "i18n", "target_paths.py"), "utf8");
    const names = /AGENT_ENV_NAMES = frozenset\(\{([\s\S]*?)\}\)/.exec(py)![1].match(/"([A-Z_]+)"/g)!.map((s) => s.slice(1, -1));
    const prefixes = /AGENT_ENV_PREFIXES = \(([^)]*)\)/.exec(py)![1].match(/"([A-Z_]+)"/g)!.map((s) => s.slice(1, -1));
    assert.deepEqual([...AGENT_MARKER_NAMES].sort(), names.sort());
    assert.deepEqual([...AGENT_MARKER_PREFIXES].sort(), prefixes.sort());
    // The user-configuration names kept under the prefix must match too, or one side removes what
    // the other still refuses on.
    const config = /USER_CONFIG_ENV_NAMES = frozenset\(\{([^}]*)\}\)/.exec(py)![1].match(/"([A-Z_]+)"/g)!.map((s) => s.slice(1, -1));
    assert.deepEqual([...USER_CONFIG_NAMES].sort(), config.sort());
  });

  // Read from the Python source, not from the extension's copy: a marker added there is covered here
  // at once, and a second name added to the drop would fail this test.
  it("every Python marker is dropped from every owner-signaled child; user configuration is kept; unsignaled children keep them", () => {
    const py = fs.readFileSync(path.join(EXTENSION, "..", "scripts", ".shared", "i18n", "target_paths.py"), "utf8");
    const quoted = (block: RegExp) => block.exec(py)![1].match(/"([A-Z_]+)"/g)!.map((s) => s.slice(1, -1));
    const names = quoted(/AGENT_ENV_NAMES = frozenset\(\{([\s\S]*?)\}\)/);
    // A name under each prefix stands for the family Python refuses by prefix.
    const all = [...names, ...quoted(/AGENT_ENV_PREFIXES = \(([^)]*)\)/).map((p) => `${p}SOMETHING_NEW`)];
    assert.ok(names.includes(LEAKED_BY_ANOTHER_EXTENSION), "the dropped name must stay a marker in Python");
    const inherited = Object.fromEntries(all.map((n) => [n, "1"]));
    // Both a plain clicked run and a clicked model run (owner go-ahead).
    for (const ownerGo of [false, true]) {
      const env = childEnvFor(inherited, ownerGo, true, ["setup", "fix", "x"]);
      for (const name of all) {
        assert.equal(env[name], undefined, name);
        assert.ok(isAgentMarker(name), name);
      }
    }
    // Not a click but an owner signal (the saved opt-in, the helper): dropped just the same, whatever the command says.
    for (const args of [[], ["setup", "fix", "x"], ["projects", "approve", "my_app", "--yes"]]) {
      for (const ownerGo of [false, true]) {
        for (const signal of ["opt-in", "helper"] as const) {
          const env = childEnvFor(inherited, ownerGo, false, args, signal);
          assert.deepEqual(all.filter((n) => env[n] !== undefined), [], args.join(" "));
        }
        // No signal: every marker is still there.
        assert.deepEqual(all.filter((n) => childEnvFor(inherited, ownerGo, false, args)[n] === undefined), [], args.join(" "));
      }
    }
  });

  // Fix (review): the drop list compared names in exact case. On Windows a lowercase copy of the
  // go-ahead is the same variable to Python, so it reached every child.
  it("drops the go-ahead and the click signal in any letter case; adds them back only as before", () => {
    const inherited = { saropa_translate_owner_go: "run-it", Saropa_Translate_Click: "confirmed", claude_agent_sdk_version: "1", PATH: "p" };
    const auto = childEnvFor(inherited, false, false);
    assert.deepEqual(Object.keys(auto).filter((k) => /saropa_translate_(owner_go|click)/i.test(k)), []);
    // The leaked SDK marker goes from every owner-signaled child in any case; an unsignaled one keeps it.
    assert.equal(childEnvFor(inherited, false, true).claude_agent_sdk_version, undefined);
    assert.equal(childEnvFor(inherited, false, false, [], "opt-in").claude_agent_sdk_version, undefined);
    assert.equal(auto.claude_agent_sdk_version, "1");
    // A clicked model run still gets exactly one go-ahead, in the canonical name.
    const go = childEnvFor(inherited, true, true);
    assert.deepEqual(Object.keys(go).filter((k) => /saropa_translate_owner_go/i.test(k)), [OWNER_GO_ENV]);
  });
});

describe("older command ids open the screens", () => {
  it("a tab id is itself, a removed page id goes to the tab that took it over, anything else is nothing", () => {
    for (const tab of TAB_IDS) {
      assert.equal(tabOfPage(tab), tab);
    }
    // "projects" is a tab again (Setup > Projects, UI plan 4.3b), so it opens itself.
    // W9: the project's languages and files are on Setup > Languages; Overview's old links open the Translate home.
    assert.deepEqual(["projects", "tool", "project", "overview"].map(tabOfPage), ["projects", "settings", "languages", "translate"]);
    assert.deepEqual(["", "constructor", "nope", undefined, 3].map(tabOfPage), [null, null, null, null, null]);
  });

  it("openDashboard and openFindings keep their ids and open a screen tab", () => {
    assert.match(EXTENSION_TS, /register\("saropaTranslate\.openDashboard", \(\) => this\.openScreen\("translate"\)\)/);
    assert.match(EXTENSION_TS, /register\("saropaTranslate\.openFindings", \(\) => this\.openScreen\("problems"\)\)/);
    const ids = MANIFEST.contributes.commands.map((c: { command: string }) => c.command);
    assert.ok(ids.includes("saropaTranslate.openDashboard") && ids.includes("saropaTranslate.openFindings"));
  });

  it("without the tool files, opening a screen offers to locate the tool", () => {
    assert.match(EXTENSION_TS, /if \(!this\.repo\(\)\) \{\s*this\.repoNotice\.reset\(\);\s*this\.promptForRepo\(\);\s*return;\s*\}\s*this\.screens\.open/);
  });
});

describe("project of this window (R37)", () => {
  it("the project is derived: active editor's folder, else the first with translation files, else the first", () => {
    assert.equal(currentFolder([]), null);
    assert.equal(currentFolder(["A"]), "A");
    assert.equal(currentFolder(["A", "B"]), "A");
    assert.equal(currentFolder(["A", "B"], undefined, (f) => f === "B"), "B");
    assert.equal(currentFolder(["A", "B"], "A", (f) => f === "B"), "A");
    // A folder that is no longer open does not count.
    assert.equal(currentFolder(["A", "B"], "C", () => false), "A");
    // One folder is the project without reading the disk.
    assert.equal(currentFolder(["A"], undefined, () => assert.fail("no search for one folder")), "A");
  });

  it("translation files are found near the top, never inside ignored or hidden folders", () => {
    const root = path.resolve("ROOT");
    const tree = (files: Record<string, DirEntry[]>) => (dir: string) => files[path.relative(root, dir)] || null;
    const folder = (name: string): DirEntry => ({ name, dir: true });
    const file = (name: string): DirEntry => ({ name, dir: false });
    assert.ok(hasTranslationFiles(root, tree({ "": [folder("lib")], lib: [folder("l10n")], [path.join("lib", "l10n")]: [file("app_de.arb")] })));
    assert.ok(hasTranslationFiles(root, tree({ "": [file("package.nls.de.json")] })));
    assert.ok(hasTranslationFiles(root, tree({ "": [folder(".saropa")], ".saropa": [folder("translate")] })));
    // A folder not yet moved still marks the project; the shared folder without ours does not.
    assert.ok(hasTranslationFiles(root, tree({ "": [folder(".saropa-translate")] })));
    assert.ok(!hasTranslationFiles(root, tree({ "": [folder(".saropa")], ".saropa": [folder("diagnostics")] })));
    assert.ok(!hasTranslationFiles(root, tree({ "": [folder("node_modules"), file("readme.md")], node_modules: [file("a.arb")] })));
    assert.ok(!hasTranslationFiles(root, () => null));
  });

  it("no button, command or message asks for a project", () => {
    const sources = ["extension.ts", "sidebar.ts", "sidebarModel.ts"]
      .map((f) => fs.readFileSync(path.join(EXTENSION, "src", f), "utf8")).join("\n");
    assert.ok(!/Choose (the )?project|chooseProject|Choose folder/.test(sources + JSON.stringify(MANIFEST)));
  });

  it("the registered name is found by folder; damage and absence read as not registered", () => {
    const folder = path.resolve("proj");
    const files: Record<string, string> = { [path.join("HUB", "registry.json")]:
      JSON.stringify({ schema: "registry.v1", projects: { demo: { path: folder.toUpperCase() } } }) };
    const read = (f: string) => files[f] ?? null;
    // Case and trailing separators do not matter (Windows paths).
    assert.equal(registeredName("HUB", folder, read), "demo");
    assert.equal(registeredName("HUB", path.resolve("other"), read), null);
    assert.equal(registeredName("NONE", folder, read), null);
    assert.equal(registeredName("HUB", folder, () => "{not json"), null);
    assert.ok(samePath("a/b/", "a/b"));
  });
});

describe("hub folder (owner F5 report)", () => {
  const checkout = path.resolve("CHK");
  const has = (f: string) => f === path.join(checkout, "scripts", "translate.py") || f === path.join(checkout, "dashboard", "index.html");

  it("a run from source uses its own checkout, whatever the saved setting says", () => {
    assert.equal(devCheckout(path.join(checkout, "extension"), has), checkout);
    assert.equal(repoRoot("", path.join(checkout, "extension"), has), checkout);
    assert.equal(repoRoot(path.resolve("stale"), path.join(checkout, "extension"), has), checkout);
  });

  it("an installed copy uses only the saved setting, which is saved for every window", () => {
    const installed = path.resolve("vscode-ext", "saropa.saropa-translate-0.1.0");
    assert.equal(devCheckout(installed, has), null);
    assert.equal(repoRoot("", installed, has), null);
    assert.equal(repoRoot(checkout, installed, has), checkout);
    assert.match(EXTENSION_TS, /update\("repoPath", folder, vscode\.ConfigurationTarget\.Global\)/);
    // The picker and its confirmation say that Python code from the chosen folder will run.
    assert.ok(EXTENSION_TS.includes('t("Python code from {folder} will run on this PC each time a screen runs a command.'));
    assert.ok(EXTENSION_TS.includes('t("Locate the Saropa Translate tool (the saropa_translate download), not your project. Python code from it will run on this PC.")'));
    assert.ok(!/modal: true|createTerminal/.test(EXTENSION_TS));
    // One Output log channel is allowed (style guide 2.6, owner ruling "No output window"), never opened by itself.
    assert.deepEqual(EXTENSION_TS.match(/createOutputChannel\([^)]*\)/g), ['createOutputChannel("Saropa Translate", { log: true })']);
    // Guard: the extension never opens its Output channel by itself (start-up, a run, an error). The one allowed call is
    // the error toast's "Show Output" button, which runs only on a user click (errorReport.ts); it is wired as the
    // showOutput callback. Strip exactly that callback, require it to be present once, then forbid every other show().
    const userClickShow = /showOutput: \(\) => this\.channel\.show\(true\)/g;
    assert.equal((EXTENSION_TS.match(userClickShow) ?? []).length, 1);
    assert.ok(!/channel\.show\(/.test(EXTENSION_TS.replace(userClickShow, "")));
  });

  it("the folder notice is shown at most once per session, and again only after a new folder", () => {
    const once = new OncePerSession();
    assert.deepEqual([once.take(), once.take(), once.take()], [true, false, false]);
    once.reset();
    assert.equal(once.take(), true);
    // promptForRepo is the only place that shows the notice, and it goes through the guard first.
    assert.match(EXTENSION_TS, /private promptForRepo\(\): void \{\s*if \(!this\.repoNotice\.take\(\)\) \{/);
  });
});

/** A sidebar input over given check data, with nothing running and every option at its default. */
function input(data: Partial<Record<CheckKind, unknown>> = {}, over: Partial<SidebarInput> = {}): SidebarInput {
  const result = (kind: CheckKind): CheckResult | null => (kind in data
    ? { kind, at: "2026-11-30T14:03:00", ok: true, data: data[kind], lastGood: null } : null);
  return { check: result, running: () => false, runningTabs: [], tabs: [], option: (key) => !!GEAR_OPTIONS[key], folder: true,
    time: () => "2:03 PM", number: (v) => v.toLocaleString("en-US"), ...over };
}

const totals = (broken: number, warnings: number, missing: number) =>
  ({ state: "ok", totals: { languages: 2, texts: 10, broken, warnings, missing, unused: 0, unused_pending: false } });
const fixture = (name: string) => JSON.parse(fs.readFileSync(path.join(EXTENSION, "test", "fixtures", "screens", name), "utf8"));

describe("what the sidebar shows (UX plan 6)", () => {
  it("before the first check: no numbers, no play icon, no step words, the entries' own icons", () => {
    const s = sidebarState(input(), t);
    // W4: the blue next-step dot is gone (a third signal); no entry carries one.
    assert.ok(Object.values(s.entries).every((e) => !("dot" in e) && !e.play && !e.blocked));
    assert.ok(Object.values(s.entries).every((e) => !e.count && !e.color && !e.level));
    // UX redesign 7.1: the Problems row's own icon is the error icon.
    assert.equal(s.entries.problems.icon, "error");
    assert.equal(s.badge, null);
    assert.equal(s.entries.activity.level, null);
  });

  it("counts: Problems is broken, plus warnings when that option is on; Translate is its tab's next run", () => {
    const s = sidebarState(input({ project: totals(1620, 3, 51) }), t);
    assert.equal(s.entries.problems.count, "1,620");
    // Fix (plan 2.3): the project's missing slots are not the Translate number; only the tab's own count is.
    assert.equal(s.entries.translate.count, "");
    const planned = sidebarState(input({ project: totals(1620, 3, 51) }, { tabs: [{ id: "translate" as TabId, count: 499 }] }), t);
    assert.equal(planned.entries.translate.count, "499");
    assert.equal(s.badge, 1620);
    const withWarnings = sidebarState(input({ project: totals(2, 3, 0) }, { option: (k) => k === "audit.warningsAsProblems" || !!GEAR_OPTIONS[k] }), t);
    assert.equal(withWarnings.entries.problems.count, "5");
    // The badge option hides the badge, not the number beside Problems.
    const off = sidebarState(input({ project: totals(2, 0, 0) }, { option: (k) => k !== "audit.problemBadge" && !!GEAR_OPTIONS[k] }), t);
    assert.equal(off.badge, null);
    assert.equal(off.entries.problems.count, "2");
  });

  it("status is the matching colored codicon, with the word, the reason and the check time", () => {
    const plan = [{ id: "translate" as TabId, count: 4, level: "attention" as const, languages: 2 }];
    const broken = sidebarState(input({ project: totals(2, 0, 4) }, { tabs: plan }), t).entries;
    assert.deepEqual([broken.problems.level, broken.problems.icon, broken.problems.color],
      ["problem", STATUS_ICONS.problem.icon, STATUS_ICONS.problem.color]);
    // The unit line names the number and replaces the reason that said the same.
    assert.equal(broken.problems.tooltip, "Problems: Problem\n2 texts translated wrongly\nChecked 2:03 PM");
    assert.equal(broken.translate.level, "attention");
    // Yellow only from the tab's own level: project totals alone never turn Translate yellow.
    assert.equal(sidebarState(input({ project: totals(2, 0, 4) }), t).entries.translate.level, null);
    const clean = sidebarState(input({ project: totals(0, 0, 0) }), t).entries;
    assert.deepEqual([clean.problems.level, clean.translate.level], ["ok", "ok"]);
    assert.equal(clean.problems.color, STATUS_ICONS.ok.color);
    assert.equal(broken.translate.tooltip, "Translate: Needs attention\n4 texts to translate in 2 languages\nChecked 2:03 PM");
    assert.match(clean.translate.tooltip, /Every text is translated\./);
  });

  it("a failed check keeps the last good numbers and turns Translate red; no files is never green", () => {
    const failed: CheckResult = { kind: "project", at: "x", ok: false, data: null,
      lastGood: { at: "2026-11-30T14:03:00", data: totals(7, 0, 0) } };
    const s = sidebarState(input({}, { check: (k) => (k === "project" ? failed : null) }), t);
    assert.equal(s.entries.problems.count, "7");
    // W9: the Translate row says it, as Overview's did; the home shows the failure card with Check Again.
    assert.equal(s.entries.translate.level, "problem");
    const none = sidebarState(input({ project: { state: "no_files", totals: totals(0, 0, 0).totals } }), t).entries;
    assert.equal(none.translate.level, "attention");
    assert.equal(none.problems.level, null);
  });

  it("an entry spins while its area is checked or its tab runs something", () => {
    const s = sidebarState(input({}, { running: (k) => k === "flutter", runningTabs: ["benchmark"] }), t).entries;
    for (const tab of ["translate", "benchmark"] as TabId[]) {
      assert.equal(s[tab].icon, "loading~spin", tab);
    }
    // One kind per row: the project check spins no row (W9: Overview, which followed it, is gone), so Problems
    // does not spin for it.
    for (const tab of ["problems"] as TabId[]) {
      assert.notEqual(s[tab].icon, "loading~spin", tab);
    }
    assert.equal(s.settings.level, null);
    // Each row follows exactly one kind, so no kind spins two rows.
    const kinds = Object.values(ENTRY_CHECKS);
    assert.equal(new Set(kinds).size, kinds.length);
  });

  it("Engines warns when a better model is available or the engine is not ready", () => {
    const engines = (name: string) => sidebarState(input({ engines: fixture(`engines-status.${name}.json`) }), t).entries.engines;
    assert.equal(engines("current").level, "ok");
    assert.equal(engines("old").level, "attention");
    assert.ok(engines("old").tooltip.includes("A better model is available."));
    assert.equal(engines("stopped").level, "attention");
    // Not set up yet is a warning, as on the Setup screens.
    assert.equal(engines("not-installed").level, "attention");
  });

  it("other numbers and levels are the tab controllers' own; nothing lingers without a folder", () => {
    const tabs = [{ id: "review" as TabId, count: 12 }, { id: "reports" as TabId, count: null, level: "attention" as const }];
    const s = sidebarState(input({ project: totals(1, 0, 1) }, { tabs }), t);
    assert.equal(s.entries.review.count, "12");
    assert.equal(s.entries.review.level, "attention");
    assert.equal(s.entries.reports.level, "attention");
    const closed = sidebarState(input({ project: totals(1, 0, 1) }, { tabs, folder: false }), t);
    assert.deepEqual([closed.entries.review.count, closed.entries.problems.count, closed.badge], ["", "", null]);
  });

  it("Settings has no color and no number while its tab reports no open setup item", () => {
    // What the host sends for an all-fine setup check: count 0 and no level of the tab's own.
    const fine = sidebarState(input({}, { tabs: [{ id: "settings" as TabId, count: 0 }] }), t).entries.settings;
    assert.deepEqual([fine.level, fine.color, fine.count], [null, null, ""]);
    // With open items the tab's own level still colors the row, but no number shows (plan 4.1).
    const open = sidebarState(input({}, { tabs: [{ id: "settings" as TabId, count: 2, level: "attention" as const }] }), t).entries.settings;
    assert.deepEqual([open.level, open.count], ["attention", ""]);
  });

  it("only Translate, Review, Commit, Problems and Projects show a number, each with its unit in the tooltip", () => {
    assert.deepEqual([...COUNTED_TABS].sort(), ["finish", "problems", "projects", "review", "translate"]);
    // Every tab offers a number; only the five counted ones may show it.
    const tabs = TAB_IDS.map((id) => ({ id, count: 1 }));
    const s = sidebarState(input({ project: totals(1, 0, 0) }, { tabs }), t).entries;
    assert.deepEqual(TAB_IDS.filter((id) => s[id].count).sort(), ["finish", "problems", "projects", "review", "translate"]);
    // Projects counts the registered projects, named in its tooltip (plain info: no status, no fix).
    assert.match(s.projects.tooltip, /\n1 registered project(\n|$)/);
    // UX redesign 7.1 ("Commit 3"): the Commit row's unit is the translation files waiting for a commit.
    assert.match(s.finish.tooltip, /\n1 translation file changed since the last commit(\n|$)/);
    // One of each has its own sentence ("1 texts" is wrong English), and no language count is shown unknown.
    assert.match(s.translate.tooltip, /\n1 text to translate(\n|$)/);
    assert.match(s.review.tooltip, /\n1 text waiting for review(\n|$)/);
    assert.match(s.problems.tooltip, /\n1 text translated wrongly(\n|$)/);
    // With the gear option on, the Problems unit says it holds doubtful texts too.
    const both = sidebarState(input({ project: totals(2, 3, 0) }, { option: (k) => k === "audit.warningsAsProblems" || !!GEAR_OPTIONS[k] }), t);
    assert.match(both.entries.problems.tooltip, /\n5 texts translated wrongly or that may be wrong(\n|$)/);
  });

  it("W4: the play icon on Translate only when nothing blocks; a blocked row says its first step", () => {
    const tabs = [{ id: "translate" as TabId, count: 1204, level: "attention" as const, languages: 3 }];
    const ready = sidebarState(input({}, { tabs, gate: { ready: true, step: null } }), t).entries;
    assert.deepEqual([ready.translate.play, ready.translate.blocked, ready.translate.count], [true, "", "1,204"]);
    // No other row ever offers it.
    assert.deepEqual(TAB_IDS.filter((id) => ready[id].play), ["translate"]);
    // Blocked: the step in a few words replaces nothing else; the tooltip has the sentence and where the fix is.
    const blocked = sidebarState(input({}, { tabs, gate: { ready: false, step: "ollama_running" } }), t).entries.translate;
    assert.deepEqual([blocked.play, blocked.blocked], [false, "Start Ollama first"]);
    assert.match(blocked.tooltip, /\nThe engine is not running\. Open \[Translate\]\(tab:translate\) for the step that fixes it\./);
    // Every step id of translate.ts BlockStep that can block has words; an unknown one shows none (no guess).
    for (const step of ["engine_checked", "ollama_installed", "ollama_running", "model_chosen", "model_downloaded", "model_fits", "approval"]) {
      const words = blockedWords(step, t)!;
      assert.ok(words.short.split(" ").length >= 2 && words.short.split(" ").length <= 4, step);
      assert.match(words.sentence, /\.$/, step);
    }
    assert.equal(blockedWords("new_step", t), null);
    assert.equal(sidebarState(input({}, { tabs, gate: { ready: false, step: null } }), t).entries.translate.blocked, "");
    // No folder: no project, so neither the icon nor a step lingers.
    const closed = sidebarState(input({}, { tabs, gate: { ready: true, step: null }, folder: false }), t).entries.translate;
    assert.deepEqual([closed.play, closed.blocked], [false, ""]);
  });

  // Activity plan surface 2: no run rows. Activity spins while anything runs; a run of this window hides the play icon.
  it("the Activity row spins while anything runs; a window run hides the play icon, a helper job does not", () => {
    const gate = { ready: true, step: null };
    const own = sidebarState(input({}, { gate, busy: { window: true, any: true } }), t);
    assert.deepEqual([own.entries.activity.level, own.entries.translate.play], ["checking", false]);
    const helper = sidebarState(input({}, { gate, busy: { window: false, any: true } }), t);
    assert.deepEqual([helper.entries.activity.level, helper.entries.translate.play], ["checking", true]);
    const idle = sidebarState(input({}, { gate, busy: { window: false, any: false } }), t);
    assert.deepEqual([idle.entries.activity.level, idle.entries.translate.play], [null, true]);
    // No folder: nothing of a project spins.
    assert.equal(sidebarState(input({}, { busy: { window: true, any: true }, folder: false }), t).entries.activity.level, null);
  });

  it("a missing prerequisite marks Translate and Engines", () => {
    const s = sidebarState(input({ prereq: { state: "no_python" } }), t).entries;
    // W9: the home shows the not-available card with its fix, as Overview did.
    assert.equal(s.translate.level, "attention");
    assert.ok(s.engines.tooltip.includes("Python is needed."));
  });

  it("the tooltip time is a 12-hour clock today, else the date", () => {
    const now = new Date(2026, 10, 30, 18, 0);
    assert.match(clockTime(new Date(2026, 10, 30, 14, 3).toISOString(), now, "en-US"), /^2:03\sPM$/);
    assert.equal(clockTime(new Date(2026, 10, 1, 14, 3).toISOString(), now, "en-US"), "Nov 1, 2026");
  });
});

describe("links, logs and the tool record", () => {
  it("openScreen passes only the three row fields on to the tab", () => {
    assert.deepEqual(rowSelection({ problemId: "p-1", key: "a.b", locale: "de", file: "x" }),
      { problemId: "p-1", key: "a.b", locale: "de" });
    assert.equal(rowSelection({ key: 3 }), null);
    assert.equal(rowSelection(undefined), null);
    // The command forwards its second argument to the tab as its focus (one mechanism for hover
    // links, screen links and tab-to-tab links: ScreenHost.open(target, focus)).
    assert.match(EXTENSION_TS, /register\("saropaTranslate\.openScreen", \(target\?: unknown, focus\?: unknown, from\?: unknown\)/);
    assert.match(EXTENSION_TS, /this\.screens\.open\(id, focus, \{ byClick \}\)/);
  });

  it("a sidebar click clears the row's selection after the screen opens; other callers do not", () => {
    const src = fs.readFileSync(path.join(EXTENSION, "src", "sidebar.ts"), "utf8");
    // The row's command carries the marker as its third argument, and the ids carry the generation.
    assert.ok(src.includes("arguments: [entry.tab, undefined, SIDEBAR_CLICK]"));
    assert.match(src, /item\.id = `\$\{this\.section\.id\}\.\$\{entry\.tab\}\.\$\{this\.generation\}`/);
    // Opened first, then cleared, and only for the marker.
    assert.match(EXTENSION_TS, /this\.screens\.open\(id, focus, \{ byClick \}\);[\s\S]{0,300}if \(from === SIDEBAR_CLICK\) \{\s*this\.sidebar\.clearSelection\(\);/);
    assert.equal(SIDEBAR_CLICK, "sidebar");
  });

  it("the newest log is chosen by the date and time in its name", () => {
    const names = ["20261130_090000_saropa_translate.log", "20261130_090000_2_saropa_translate.log",
      "20261130_090000_10_saropa_translate.log", "20261129_235959_saropa_translate.log", "notes.txt"];
    assert.equal(newestLog(names), "20261130_090000_10_saropa_translate.log");
    assert.equal(newestLog(["notes.txt"]), null);
  });

  it("tool.json is tool.v1 with forward slashes, one value per line, as the commit check reads it", () => {
    const body = toolRecord("C:\\tools\\st", "C:\\Python\\python.exe");
    assert.deepEqual(JSON.parse(body), { schema: "tool.v1", tool: "C:/tools/st/scripts/translate.py", python: "C:/Python/python.exe" });
    assert.equal(body.trim().split("\n").length, 5);
    assert.match(EXTENSION_TS, /this\.recordTool\(result\)/);
  });
});

describe("screenshot fixtures", () => {
  it("each sidebar state folder draws the state its name says", () => {
    const read = (f: string) => (fs.existsSync(f) ? fs.readFileSync(f, "utf8") : null);
    const draw = (name: string) => {
      const dir = path.join(EXTENSION, "test", "fixtures", "screens", "sidebar", name);
      const fixtures = loadFixtures({ SAROPA_SCREEN_FIXTURE: dir }, read, new Date(2026, 10, 30))!;
      return sidebarState(input({}, { check: (k) => fixtures.checks.get(k) || null,
        runningTabs: fixtures.frame.run ? [fixtures.frame.run.tab] : [] }), t);
    };
    // First run: nothing counted yet, so no badge and no number on any row.
    assert.equal(draw("first-run").badge, null);
    assert.ok(Object.values(draw("first-run").entries).every((e) => !e.count));
    assert.deepEqual([draw("attention").badge, draw("attention").entries.engines.level], [162, "attention"]);
    assert.deepEqual([draw("clean").badge, draw("clean").entries.engines.level], [null, "ok"]);
    assert.equal(draw("running").entries.translate.level, "checking");
    assert.equal(draw("setup-needed").entries.translate.level, "attention");
  });
});

describe("the sidebar Problems row and doubled plural forms", () => {
  // The project totals do not count them; the row must still turn yellow and name the card's button.
  const repairs = (texts: number, left = 0) => ({ plurals: { schema: "plural-forms.v1", texts, left, files: [] } });
  it("turns yellow and names Fix Plural Texts when the repairs check holds doubled plural forms", () => {
    const e = sidebarState(input({ project: totals(0, 0, 0), repairs: repairs(300) }), t).entries.problems;
    assert.equal(e.level, "attention");
    assert.match(e.tooltip, /300 texts have a doubled plural form\. Open \[Problems\]\(tab:problems\) and press Fix Plural Texts\./);
  });
  it("stays green with no doubled plural forms, and red stays red", () => {
    assert.equal(sidebarState(input({ project: totals(0, 0, 0), repairs: repairs(0) }), t).entries.problems.level, "ok");
    assert.equal(sidebarState(input({ project: totals(2, 0, 0), repairs: repairs(5) }), t).entries.problems.level, "problem");
  });
});
