/*
 * The sidebar (owner rules R34-R38): three sections, every CLI function reachable or tracked, the
 * page gates (preview first, modals, owner go-ahead only on a model-run click), the page markup, the
 * project of this window, the section options, and the single "folder not set" notice.
 *
 * Isolation (repo rule 2): no process is started and no real hub folder is read; file reads are
 * fakes, and only repository files (translate.py, build.py, the plan, package.json) are read as text.
 */
import * as assert from "node:assert/strict";
import * as fs from "fs";
import * as path from "path";
import { describe, it } from "node:test";

import { OWNER_GO_ENV, PreviewState, childEnvFor, decide } from "../../src/pageGate";
import { esc, renderPage } from "../../src/pageRender";
import { Action, Ctx, FUNCTIONS, Values, defaults, page, pages } from "../../src/pageSpecs";
import { devCheckout, repoRoot } from "../../src/paths";
import { loadFixtures } from "../../src/screens/fixtures";
import { DirEntry, currentFolder, hasTranslationFiles, newestLog, registeredName, samePath, toolRecord } from "../../src/project";
import { CheckKind, CheckResult } from "../../src/checks/types";
import { GEAR_OPTIONS, TAB_IDS, TabId } from "../../src/screens/protocol";
import { STATUS_ICONS } from "../../src/screens/status";
import { OVERFLOW_ACTIONS, OncePerSession, SidebarInput, badgeFor, clockTime, ctxOptions, rowSelection, sectionOptions, sections,
  sidebarState } from "../../src/sidebarModel";
import { EXTENSION, REPO, t } from "./helpers";

const MANIFEST = JSON.parse(fs.readFileSync(path.join(EXTENSION, "package.json"), "utf8"));
const TRANSLATE_PY = fs.readFileSync(path.join(REPO, "scripts", "translate.py"), "utf8");
const BUILD_PY = fs.readFileSync(path.join(REPO, "scripts", "build.py"), "utf8");
const PLAN = fs.readFileSync(path.join(REPO, "plans", "sidebar_unwired_functions.md"), "utf8");
const EXTENSION_TS = fs.readFileSync(path.join(EXTENSION, "src", "extension.ts"), "utf8");

/** A context with a registered project and default options. */
function ctx(over: Partial<Ctx> = {}): Ctx {
  return { project: "demo", settingsDir: "", options: ctxOptions((_k, def) => def), ...over };
}

/** One action of a page by id. */
function action(pageId: Parameters<typeof page>[1], id: string): Action {
  const found = page(t, pageId).cards.flatMap((c) => c.actions).find((a) => a.id === id);
  assert.ok(found, id);
  return found!;
}

/** The arguments an action builds (fails the test on a refusal). */
function args(a: Action, v: Values, c: Ctx = ctx()): string[] {
  const built = a.build!(v, c, t);
  assert.ok(!("problem" in built), JSON.stringify(built));
  return (built as { args: string[] }).args;
}

describe("sections (R36)", () => {
  it("exactly Setup, Audit and Run with one-word entries; Setup has only Engines and Settings", () => {
    const s = sections(t);
    assert.deepEqual(s.map((x) => x.title), ["Setup", "Audit", "Run"]);
    assert.deepEqual(s.map((x) => x.entries.map((e) => e.label)), [["Engines", "Settings"],
      ["Overview", "Problems", "Reports"], ["Translate", "Review", "Benchmark"]]);
    // One word and an icon each, and the entries are exactly the screen tabs, in their order.
    for (const e of s.flatMap((x) => x.entries)) {
      assert.match(e.label, /^[A-Z][a-z]+$/);
      assert.ok(e.icon);
    }
    assert.deepEqual(s.flatMap((x) => x.entries.map((e) => e.tab)), [...TAB_IDS]);
  });

  it("package.json has the container with the activity-bar icon and the three views", () => {
    const c = MANIFEST.contributes;
    assert.equal(c.viewsContainers.activitybar[0].icon, "media/saropa-translate-activitybar.svg");
    assert.ok(fs.existsSync(path.join(EXTENSION, c.viewsContainers.activitybar[0].icon)));
    assert.deepEqual(c.views.saropaTranslate.map((v: { id: string }) => v.id), sections(t).map((s) => s.view));
  });

  it("one badge only: the problem count, hidden when zero, unknown or switched off", () => {
    assert.equal(badgeFor(3, true, t)?.value, 3);
    assert.equal(badgeFor(0, true, t), undefined);
    assert.equal(badgeFor(null, true, t), undefined);
    assert.equal(badgeFor(3, false, t), undefined);
    // Only one setProblems target exists in the sidebar code.
    const src = fs.readFileSync(path.join(EXTENSION, "src", "sidebar.ts"), "utf8");
    assert.equal(src.match(/\.badge\s*=/g)?.length, 1);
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

  it("switching and listing projects are gone; locating the tool hides when it is bundled", () => {
    const all = JSON.stringify(MANIFEST) + EXTENSION_TS;
    assert.ok(!/switchProject|showProjects|showToolActions|runAudit"/.test(all));
    const locate = titleMenu.find((m) => m.command === "saropaTranslate.chooseRepoFolder");
    assert.equal(locate?.when, "view == saropaTranslate.setup && !saropaTranslate.toolBundled");
  });

  it("the gears are the contract C-F options, and the one that waits on a ruling is disabled with a reason", () => {
    const all = Object.values(sectionOptions(t)).flat();
    assert.deepEqual(all.map((o) => o.key).sort(), Object.keys(GEAR_OPTIONS).sort());
    assert.deepEqual(all.filter((o) => o.disabled).map((o) => o.key), ["run.backgroundWhenIdle"]);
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

  it("options change command lines: settings check in audits, updates and only-missing", () => {
    const on = ctx({ options: { includeSettingsCheck: true, checkUpdates: true, onlyMissing: true } });
    const off = ctx({ options: { includeSettingsCheck: false, checkUpdates: false, onlyMissing: false } });
    assert.ok(args(action("overview", "audit.run"), {}, on).includes("--doctor"));
    assert.ok(!args(action("overview", "audit.run"), {}, off).includes("--doctor"));
    assert.ok(args(action("settings", "setup.check"), {}, on).includes("--updates"));
    assert.ok(args(action("settings", "pc.check"), {}, on).includes("--gaps"));
    assert.ok(!args(action("settings", "pc.check"), {}, off).includes("--gaps"));
  });
});

describe("100% of CLI functions reachable or tracked (R34)", () => {
  const commandNames = [...TRANSLATE_PY.matchAll(/Command\("([a-z_]+)"/g)].map((m) => m[1]);
  const modes = Object.keys(Object.fromEntries([...(/MODES: dict\[str, tuple\[str, \.\.\.\]\] = \{([\s\S]*?)\n\}/.exec(BUILD_PY)![1])
    .matchAll(/"([a-z]+)": \(/g)].map((m) => [m[1], 1])));
  const allActions = pages(t).flatMap((p) => p.cards.flatMap((c) => c.actions.map((a) => ({ page: p.id, a }))));

  it("every translate.py command and build.py mode has inventory rows, and no row is made up", () => {
    assert.ok(commandNames.length >= 30);
    for (const name of commandNames) {
      assert.ok(FUNCTIONS.some((f) => f.id === name || f.id.startsWith(name + ".")), name);
    }
    for (const f of FUNCTIONS) {
      const base = f.id.split(".")[0];
      assert.ok(base === "build" ? modes.includes(f.id.split(".")[1]) : commandNames.includes(base), f.id);
    }
    assert.deepEqual(FUNCTIONS.filter((f) => f.id.startsWith("build.")).map((f) => f.id.slice(6)).sort(), [...modes].sort());
    assert.equal(new Set(FUNCTIONS.map((f) => f.id)).size, FUNCTIONS.length);
  });

  it("every wired function has a working button on its own page", () => {
    for (const f of FUNCTIONS.filter((x) => !x.unwired)) {
      assert.ok(allActions.some(({ page: p, a }) => p === f.page && !a.translationOnly && a.fn.includes(f.id)), f.id);
    }
  });

  it("an unwired function never has a working button, and is listed in the plan with its page", () => {
    for (const { a } of allActions) {
      for (const id of a.fn) {
        const row = FUNCTIONS.find((f) => f.id === id);
        assert.ok(row, id);
        // The only exception: a model run built behind the translation switch, hidden in this build.
        assert.ok(!row!.unwired || a.translationOnly, id);
      }
    }
    for (const f of FUNCTIONS.filter((x) => x.unwired)) {
      assert.ok(PLAN.includes(`| \`${f.id}\` | ${f.page} |`), f.id);
    }
  });

  it("labels are plain words: no option flags, no time estimates", () => {
    const words: string[] = [];
    for (const p of pages(t)) {
      words.push(p.title);
      for (const c of p.cards) {
        words.push(c.title, ...c.fields.map((f) => f.label), ...c.fields.map((f) => f.hint || ""),
          ...c.fields.flatMap((f) => (f.options || []).map((o) => o.label)), ...c.actions.map((a) => a.label));
      }
    }
    assert.deepEqual(words.filter((w) => /--|estimate|remaining|\bETA\b|dry run|stdout|json\b|cli\b/i.test(w)), []);
  });
});

describe("command lines", () => {
  it("project commands refuse until the first audit added the project", () => {
    const built = action("problems", "findings.list").build!({}, ctx({ project: null }), t);
    assert.ok("problem" in built);
  });

  it("findings, report, settings and key scan pass the page's choices", () => {
    assert.deepEqual(args(action("problems", "findings.list"), { locale: "de, fr", severity: "hard", check: "", format: "csv" }),
      ["findings", "list", "--project", "demo", "--locale", "de", "--locale", "fr", "--severity", "hard", "--format", "csv"]);
    assert.deepEqual(args(action("settings", "settings.set"), { scope: "project", path: "settings.locales", value: '["de"]', reason: "" }),
      ["settings", "set", "project:demo", "settings.locales", '["de"]']);
    assert.deepEqual(args(action("settings", "settings.set"), { scope: "shared", path: "shared.languages", value: "", reason: "r" }),
      ["settings", "set", "shared", "shared.languages", "null", "--reason", "r"]);
    const report = args(action("reports", "report.create"), { format: "md", out: "OUT", all: true });
    assert.deepEqual(report.slice(0, 7), ["report", "--format", "md", "--out", "OUT", "--projects", "all"]);
    assert.deepEqual(args(action("problems", "unused.preview"), { resource: "app", keys: "a.b c.d" }),
      ["keyscan", "remove", "demo", "a.b", "c.d", "--resource", "app", "--preview"]);
    // The data folder override goes to the hub commands.
    assert.ok(args(action("overview", "audit.status"), {}, ctx({ settingsDir: "HUB" })).join(" ").includes("--settings-dir HUB"));
  });

  it("no command line ever carries the owner go-ahead", () => {
    for (const p of pages(t)) {
      for (const c of p.cards) {
        for (const a of c.actions.filter((x) => x.build)) {
          const built = a.build!(defaults(c), ctx(), t);
          assert.ok(!JSON.stringify(built).includes("OWNER_GO"), a.id);
        }
      }
    }
  });
});

describe("page gate", () => {
  const cardValues = { format: "md", out: "O", all: true };

  it("a write with a preview needs that preview on the same values first", () => {
    const previews = new PreviewState();
    const apply = action("translate", "variants.write");
    assert.equal(decide(apply, "variants", { locale: "" }, ctx(), previews, t, false).kind, "refuse");
    previews.record("variants", "variants.preview", { locale: "" });
    const ok = decide(apply, "variants", { locale: "" }, ctx(), previews, t, false);
    assert.equal(ok.kind, "run");
    // After a preview, a plain write runs without a modal unless the confirm option is on.
    assert.equal(ok.kind === "run" && ok.confirm, null);
    const strict = decide(apply, "variants", { locale: "" }, ctx(), previews, t, true);
    assert.ok(strict.kind === "run" && strict.confirm);
    // Changed values: the preview no longer counts.
    assert.equal(decide(apply, "variants", { locale: "en-GB" }, ctx(), previews, t, false).kind, "refuse");
    previews.clear("variants");
    assert.equal(decide(apply, "variants", { locale: "" }, ctx(), previews, t, false).kind, "refuse");
  });

  it("deletions and writes without a preview ask in a modal naming the change", () => {
    const del = decide(action("engines", "keys.delete"), "keys", { engine: "deepl" }, ctx(), new PreviewState(), t, false);
    assert.ok(del.kind === "run" && del.confirm?.includes("deepl"));
    const set = decide(action("settings", "settings.set"), "settings", { scope: "shared", path: "shared.languages", value: "x" },
      ctx(), new PreviewState(), t, false);
    assert.ok(set.kind === "run" && set.confirm?.includes("shared.languages"));
    const dl = decide(action("engines", "licenses.fetch"), "licenses", { model: "m", url: "https://x" }, ctx(), new PreviewState(), t, false);
    assert.ok(dl.kind === "run" && dl.confirm?.includes("https://x") && !dl.ownerGo);
    // A read runs at once.
    const read = decide(action("reports", "report.create"), "report", cardValues, ctx(), new PreviewState(), t, false);
    assert.ok(read.kind === "run" && read.confirm === null && !read.ownerGo);
  });

  it("console prompts go to a terminal; the key never passes through the page", () => {
    const keys = decide(action("engines", "keys.set"), "keys", { engine: "deepl" }, ctx(), new PreviewState(), t, false);
    assert.ok(keys.kind === "run" && keys.terminal);
    assert.deepEqual(keys.kind === "run" && keys.built.args, ["keys", "set", "deepl"]);
  });

  it("only a model run, and only after its modal click, gets the owner go-ahead, for that child alone", () => {
    const previews = new PreviewState();
    const run = action("benchmark", "bench.run");
    previews.record("bench", "bench.preview", { candidates: "A" });
    const d = decide(run, "bench", { candidates: "A" }, ctx(), previews, t, false);
    assert.ok(d.kind === "run" && d.ownerGo && d.confirm?.includes("A"));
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
});

describe("page markup", () => {
  const benchmark = page(t, "benchmark");
  const state = (features: boolean, previewed: string[] = []) => ({
    header: { line: "<Project>", buttons: [] }, translationFeatures: features,
    cards: Object.fromEntries(benchmark.cards.map((c) => [c.id, { values: defaults(c), previewed }])),
  });

  it("is escaped, has a nonce-only policy and styles only from theme variables", () => {
    const html = renderPage(benchmark, state(false), t, "N0NCE", "vscode-resource:");
    // One nonce stylesheet and classes; never a style attribute (the policy would block it).
    assert.ok(html.includes('<style nonce="N0NCE">') && !/ style=/.test(html));
    assert.ok(html.includes("style-src 'nonce-N0NCE'") && html.includes("var(--vscode-button-background"));
    assert.ok(html.includes("&lt;Project&gt;"));
    assert.ok(html.includes("script-src 'nonce-N0NCE'"));
    assert.equal(esc(`"&'`), "&quot;&amp;&#39;");
  });

  it("each page has exactly one primary button, and a header button takes it", () => {
    // A page with no actions of its own has no primary button.
    for (const p of pages(t).filter((x) => x.cards.length)) {
      const cards = Object.fromEntries(p.cards.map((c) => [c.id, { values: defaults(c), previewed: [] }]));
      const plain = renderPage(p, { header: { line: "x", buttons: [] }, translationFeatures: false, cards }, t, "n", "c");
      assert.equal(plain.split('class="primary"').length - 1, 1, p.id);
      const header = { line: "x", buttons: [{ label: "Open Folder", command: "vscode.openFolder" }] };
      const withHeader = renderPage(p, { header, translationFeatures: false, cards }, t, "n", "c");
      assert.equal(withHeader.split('class="primary"').length - 1, 1, p.id);
      assert.ok(withHeader.includes('class="primary" data-command="vscode.openFolder"'), p.id);
    }
  });

  it("an apply is disabled until its preview; a translation-only button is absent in this build", () => {
    const off = renderPage(benchmark, state(false), t, "n", "c");
    assert.ok(!off.includes('data-action="bench.run"'));
    const on = renderPage(benchmark, state(true), t, "n", "c");
    assert.match(on, /data-action="bench.run" disabled/);
    const ready = renderPage(benchmark, state(true, ["bench.preview"]), t, "n", "c");
    assert.match(ready, /data-action="bench.run">/);
  });

  it("unwired functions are listed as text, never as buttons", () => {
    const html = renderPage(benchmark, state(false), t, "n", "c");
    assert.ok(html.includes("Not in this version"));
    assert.ok(html.includes("<li>Run comparison</li>"));
  });
});

/** Every VS Code command a page button runs. */
function allPageCommands(): string[] {
  return pages(t).flatMap((p) => p.cards.flatMap((c) => c.actions.map((a) => a.command || "")));
}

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
    assert.ok(hasTranslationFiles(root, tree({ "": [folder(".saropa-translate")] })));
    assert.ok(!hasTranslationFiles(root, tree({ "": [folder("node_modules"), file("readme.md")], node_modules: [file("a.arb")] })));
    assert.ok(!hasTranslationFiles(root, () => null));
  });

  it("no button, command or message asks for a project", () => {
    const sources = ["extension.ts", "pagePanel.ts", "pageSpecs.ts", "sidebar.ts", "sidebarModel.ts"]
      .map((f) => fs.readFileSync(path.join(EXTENSION, "src", f), "utf8")).join("\n");
    assert.ok(!/Choose (the )?project|chooseProject|Choose folder/.test(sources + JSON.stringify(MANIFEST)));
    assert.ok(!allPageCommands().includes("saropaTranslate.switchProject"));
  });

  it("the Project page lists facts about the current project", () => {
    const spec = page(t, "project");
    const html = renderPage(spec, { header: { line: "L", details: ["<d>"], buttons: [] }, translationFeatures: false,
      cards: {} }, t, "n", "c");
    assert.ok(html.includes("<li>&lt;d&gt;</li>"));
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
    assert.ok(EXTENSION_TS.includes('t("Locate the Saropa Translate tool (the saropa_translate download), not your project. Python code from it will run on this PC.")'));
    assert.ok(!/modal: true|createTerminal|createOutputChannel/.test(EXTENSION_TS));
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
  it("before the first check: the blue dot on Overview only, no numbers, the entries' own icons", () => {
    const s = sidebarState(input(), t);
    assert.deepEqual(Object.values(s.entries).filter((e) => e.dot).map((e) => e.tab), ["overview"]);
    assert.ok(Object.values(s.entries).every((e) => !e.count && !e.color && !e.level));
    assert.equal(s.entries.overview.icon, "dashboard");
    assert.equal(s.badge, null);
    // No folder: nothing to start.
    assert.equal(sidebarState(input({}, { folder: false }), t).entries.overview.dot, false);
  });

  it("counts: Problems is broken, plus warnings when that option is on; Translate is missing", () => {
    const s = sidebarState(input({ project: totals(1620, 3, 51) }), t);
    assert.equal(s.entries.problems.count, "1,620");
    assert.equal(s.entries.translate.count, "51");
    assert.equal(s.badge, 1620);
    assert.equal(s.entries.overview.dot, false);
    const withWarnings = sidebarState(input({ project: totals(2, 3, 0) }, { option: (k) => k === "audit.warningsAsProblems" || !!GEAR_OPTIONS[k] }), t);
    assert.equal(withWarnings.entries.problems.count, "5");
    // The badge option hides the badge, not the number beside Problems.
    const off = sidebarState(input({ project: totals(2, 0, 0) }, { option: (k) => k !== "audit.problemBadge" && !!GEAR_OPTIONS[k] }), t);
    assert.equal(off.badge, null);
    assert.equal(off.entries.problems.count, "2");
  });

  it("status is the matching colored codicon, with the word, the reason and the check time", () => {
    const broken = sidebarState(input({ project: totals(2, 0, 4) }), t).entries;
    assert.deepEqual([broken.problems.level, broken.problems.icon, broken.problems.color],
      ["problem", STATUS_ICONS.problem.icon, STATUS_ICONS.problem.color]);
    assert.equal(broken.problems.tooltip, "Problems: Problem\nBroken texts: 2\nChecked 2:03 PM");
    assert.equal(broken.translate.level, "attention");
    const clean = sidebarState(input({ project: totals(0, 0, 0) }), t).entries;
    assert.deepEqual([clean.overview.level, clean.problems.level, clean.translate.level], ["ok", "ok", "ok"]);
    assert.equal(clean.overview.color, STATUS_ICONS.ok.color);
  });

  it("a failed check keeps the last good numbers and turns Overview red; no files is never green", () => {
    const failed: CheckResult = { kind: "project", at: "x", ok: false, data: null,
      lastGood: { at: "2026-11-30T14:03:00", data: totals(7, 0, 0) } };
    const s = sidebarState(input({}, { check: (k) => (k === "project" ? failed : null) }), t);
    assert.equal(s.entries.problems.count, "7");
    assert.equal(s.entries.overview.level, "problem");
    const none = sidebarState(input({ project: { state: "no_files", totals: totals(0, 0, 0).totals } }), t).entries;
    assert.equal(none.overview.level, "attention");
    assert.equal(none.problems.level, null);
  });

  it("an entry spins while its area is checked or its tab runs something", () => {
    const s = sidebarState(input({}, { running: (k) => k === "project", runningTabs: ["benchmark"] }), t).entries;
    for (const tab of ["overview", "problems", "translate", "benchmark"] as TabId[]) {
      assert.equal(s[tab].icon, "loading~spin", tab);
    }
    assert.equal(s.settings.level, null);
  });

  it("Engines warns when a better model is available or the engine is not ready", () => {
    const engines = (name: string) => sidebarState(input({ engines: fixture(`engines-status.${name}.json`) }), t).entries.engines;
    assert.equal(engines("current").level, "ok");
    assert.equal(engines("old").level, "attention");
    assert.ok(engines("old").tooltip.includes("A better model is available."));
    assert.equal(engines("stopped").level, "attention");
    assert.equal(engines("not-installed").level, "problem");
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

  it("a missing prerequisite marks Overview and Engines", () => {
    const s = sidebarState(input({ prereq: { state: "no_python" } }), t).entries;
    assert.equal(s.overview.level, "attention");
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
    assert.match(EXTENSION_TS, /register\("saropaTranslate\.openScreen", \(target\?: unknown, focus\?: unknown\)/);
    assert.match(EXTENSION_TS, /this\.screens\.open\(id, focus\)/);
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
    assert.equal(draw("first-run").entries.overview.dot, true);
    assert.deepEqual([draw("attention").badge, draw("attention").entries.engines.level], [162, "attention"]);
    assert.deepEqual([draw("clean").badge, draw("clean").entries.engines.level], [null, "ok"]);
    assert.equal(draw("running").entries.translate.level, "checking");
    assert.equal(draw("setup-needed").entries.overview.level, "attention");
  });
});
