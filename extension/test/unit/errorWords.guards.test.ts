/*
 * Style guide 7.15: errors in plain words with no exit codes or command IDs, and every file, folder and
 * log they mention clickable. Guards the English strings, and tests the one path finder (pathLinks.ts)
 * and the screen half that draws its links (kit.linkPaths).
 */
import * as assert from "node:assert/strict";
import * as fs from "node:fs";
import * as path from "node:path";
import { describe, it } from "node:test";

import { causeText, screenFix } from "../../src/causes";
import { atSection, encodeProject, findPathLinks, linkNotification, linkTargets, OPEN_PATH_COMMAND, PathKind, pinLog, plainTargets, targetCommands, tooltipMarkdown } from "../../src/pathLinks";
import { isSectionId, OPEN_LAST_LOG_COMMAND, OPEN_SCREEN_COMMAND, tabOfLink } from "../../src/screens/protocol";
import { foundManifestPlace } from "../../src/screens/tabs/manifestPlace";
import { FakeElement, FakeWindow, runScripts } from "./fakeDom";
import { DASHBOARD, EXTENSION } from "./helpers";

/** Every English string a person can read: the screens' catalogs, the extension's and the tool's. */
function englishStrings(): [string, string][] {
  const hub = path.join(path.dirname(EXTENSION), "scripts", ".shared", "hub", "l10n", "locales", "en");
  const screens = path.join(DASHBOARD, "strings");
  const files = [
    path.join(DASHBOARD, "strings.en.json"), path.join(EXTENSION, "l10n", "bundle.l10n.json"),
    ...fs.readdirSync(screens).filter((n) => n.endsWith(".en.json")).map((n) => path.join(screens, n)),
    ...fs.readdirSync(hub).filter((n) => n.endsWith(".json")).map((n) => path.join(hub, n)),
  ];
  return files.flatMap((file) => Object.entries(JSON.parse(fs.readFileSync(file, "utf8")) as Record<string, unknown>)
    .filter((e): e is [string, string] => typeof e[1] === "string")
    .map(([key, value]): [string, string] => [`${path.basename(file)} ${key}`, value]));
}

describe("error words guard", () => {
  it("no English string shows an exit code, a command ID or a job action ID", () => {
    const banned = /exit(?:ed with)? code|\bsaropaTranslate\.[a-z]\w+|\bjobs\.[a-z_]+\b|\{command_id\}/i;
    const bad = englishStrings().filter(([, text]) => banned.test(text));
    assert.deepEqual(bad, []);
  });
});

/** A pretend disk: the listed paths exist, folders end without a file type. */
function disk(...existing: string[]): PathKind {
  return (p) => {
    const found = existing.find((e) => path.normalize(e) === path.normalize(p));
    return found ? (/\.\w+$/.test(found) ? "file" : "folder") : null;
  };
}

describe("path links", () => {
  const root = path.resolve("proj");
  const log = path.join(root, "reports", "a b.log");

  it("finds a full path with spaces inside a sentence, without the period after it", () => {
    const found = findPathLinks({ line: `The run stopped. Log: ${log}.` }, null, disk(log));
    assert.deepEqual(found, [{ text: log, file: log }]);
  });

  it("finds a project file by its name in the project", () => {
    const arb = path.join(root, "lib", "app_de.arb");
    const found = findPathLinks(["lib/app_de.arb cannot be read."], root, disk(arb));
    assert.deepEqual(found, [{ text: "lib/app_de.arb", file: arb }]);
  });

  it("links nothing that does not exist", () => {
    assert.deepEqual(findPathLinks(`${log} and/or app.arb`, root, disk()), []);
  });

  it("turns a notification's path into a command link", () => {
    const text = linkNotification(`Helper log: ${log}`, null, disk(log));
    assert.ok(text.startsWith(`Helper log: [${log}](command:${OPEN_PATH_COMMAND}?`), text);
    // The argument decodes back to the path.
    assert.deepEqual(JSON.parse(decodeURIComponent(text.slice(text.indexOf("?") + 1, -1))), [log]);
  });

  it("leaves a sentence without paths alone", () => {
    assert.equal(linkNotification("Nothing was changed.", null, disk()), "Nothing was changed.");
    assert.equal(tooltipMarkdown("Nothing was changed.", null, disk()), null);
  });

  it("makes a tooltip's path a command link and keeps its other words as written", () => {
    const text = tooltipMarkdown(`Run *stopped*\nLog: ${log}`, null, disk(log))!;
    assert.ok(text.startsWith("Run \\*stopped\\*  \nLog: ["), text);
    assert.ok(text.includes(`](command:${OPEN_PATH_COMMAND}?`), text);
  });

  it("links a drive shown as a value, but not a root inside a sentence", () => {
    assert.deepEqual(findPathLinks({ path: "D:\\" }, null, () => "folder"), [{ text: "D:\\", file: "D:\\" }]);
    assert.deepEqual(findPathLinks("Nothing on D:\\ now", null, () => "folder").filter((l) => l.text === "D:\\"), []);
  });

  it("keeps the closing parenthesis of a folder's name, so the link opens that folder", () => {
    const folder = "C:\\Program Files (x86)";
    assert.deepEqual(findPathLinks(folder, null, disk("C:\\Program Files", folder)).map((l) => l.text), [folder]);
  });

  it("the Flutter text list's one-name folder can be linked", () => {
    const config = { detected: { resources: [{ adapter: "arb", pattern: "l10n/app_{locale}.arb", source: "l10n/app_en.arb" }] } };
    const found = foundManifestPlace(config as unknown as Parameters<typeof foundManifestPlace>[0]);
    assert.equal(found.folder, "./l10n");
    assert.deepEqual(findPathLinks(found, root, disk(path.join(root, "l10n"))).map((l) => l.text), ["./l10n"]);
  });
});

describe("a missing Python package", () => {
  const t = (s: string, p: Record<string, unknown> = {}) => s.replace(/\{(\w+)\}/g, (_m, k) => String(p[k]));

  it("is said in plain words, with the command on a Copy Command button", () => {
    const text = causeText(t, { code: "python_package_missing", facts: { module: "yaml" } });
    assert.ok(!/pip/.test(`${text.line} ${text.fix}`), text.fix);
    const button = screenFix(text.action, { project: null, ref: () => "" });
    assert.deepEqual(button, { label: "Copy Command", copy: "py -3 -m pip install yaml" });
  });

  it("offers no command without a plain package name", () => {
    const cases: Record<string, string>[] = [{}, { module: "yaml; del x" }];
    for (const facts of cases) {
      const text = causeText(t, { code: "python_package_missing", facts });
      assert.equal(text.action?.copy, undefined);
      assert.equal(text.action?.tab, "settings");
    }
  });
});

describe("path links on a screen", () => {
  it("draws a known path as a link that opens its token, and leaves buttons alone", () => {
    const win = new FakeWindow();
    const html = fs.readFileSync(path.join(DASHBOARD, "screens.html"), "utf8");
    // Only the string table and the kit are needed.
    const scripts = Array.from(html.matchAll(/<script src="([^"]+)"><\/script>/g)).map((m) => m[1])
      .filter((s) => /i18n\.js|kit\.js/.test(s)).map((s) => path.join(DASHBOARD, s));
    runScripts(win, scripts);
    // eslint-disable-next-line @typescript-eslint/no-explicit-any
    const kit = (win as unknown as { SaropaKit: any }).SaropaKit;
    const card = win.document.createElement("div");
    const line = win.document.createElement("p");
    line.textContent = "Log: C:\\x\\run.log. Open it.";
    const button = win.document.createElement("button");
    button.textContent = "C:\\x\\run.log";
    card.appendChild(line);
    card.appendChild(button);
    kit.setLinks({ "C:\\x\\run.log": "t1" });
    const opened: string[] = [];
    kit.linkPaths(card, (token: string) => opened.push(token));
    // A second pass over the same card adds nothing.
    kit.linkPaths(card, (token: string) => opened.push(token));
    const links = card.querySelectorAll("a") as unknown as FakeElement[];
    assert.equal(links.length, 1);
    assert.equal(line.textContent, "Log: C:\\x\\run.log. Open it.");
    (links[0] as unknown as { click(): void }).click();
    assert.deepEqual(opened, ["t1"]);
  });
});

describe("the shared failure card and Copy Command on a screen", () => {
  /** The string table and the kit, as the page loads them. */
  function kitPage() {
    const win = new FakeWindow();
    const html = fs.readFileSync(path.join(DASHBOARD, "screens.html"), "utf8");
    runScripts(win, Array.from(html.matchAll(/<script src="([^"]+)"><\/script>/g)).map((m) => m[1])
      .filter((s) => /i18n\.js|kit\.js/.test(s)).map((s) => path.join(DASHBOARD, s)));
    // eslint-disable-next-line @typescript-eslint/no-explicit-any
    return { win, kit: (win as unknown as { SaropaKit: any }).SaropaKit };
  }

  it("draws the failure card's log path as a link", () => {
    const { kit } = kitPage();
    const card = kit.failure({ line: "The check did not finish.", log: "C:\\x\\run.log" }) as FakeElement;
    kit.setLinks({ "C:\\x\\run.log": "t1" });
    const opened: string[] = [];
    kit.linkPaths(card, (token: string) => opened.push(token));
    (card.querySelectorAll("a")[0] as unknown as { click(): void }).click();
    assert.deepEqual(opened, ["t1"]);
  });

  it("Copy Command puts the command on the clipboard", () => {
    const { win, kit } = kitPage();
    const copied: string[] = [];
    // A clipboard that takes the text at once, like the webview's.
    win.navigator = { clipboard: { writeText: (text: string) => { copied.push(text); return Promise.resolve(); } } };
    const box = kit.fixButton({ label: "Copy Command", copy: "py -3 -m pip install yaml" }, {}) as FakeElement;
    (box.querySelectorAll("button")[0] as unknown as { click(): void }).click();
    assert.deepEqual(copied, ["py -3 -m pip install yaml"]);
  });

  it("shows the command to select when there is no clipboard", () => {
    const { kit } = kitPage();
    const box = kit.fixButton({ label: "Copy Command", copy: "py -3 -m pip install yaml" }, {}) as FakeElement;
    (box.querySelectorAll("button")[0] as unknown as { click(): void }).click();
    assert.equal(box.querySelectorAll("code")[0].textContent, "py -3 -m pip install yaml");
  });
});

describe("screen and log links in a message (owner rule: a pointer is a link)", () => {
  it("turns [words](tab:id) and [words](log:last) into command links for a notification", () => {
    const text = linkNotification("Open [the log](log:last), or use the [Problems tab](tab:problems).", null, disk());
    assert.ok(text.includes(`[the log](command:${OPEN_LAST_LOG_COMMAND})`), text);
    // The screen id travels as the command's one argument.
    const link = /\[Problems tab\]\(command:([^)]+)\)/.exec(text)!;
    const [command, argument] = link[1].split("?");
    assert.equal(command, OPEN_SCREEN_COMMAND);
    assert.deepEqual(JSON.parse(decodeURIComponent(argument)), ["problems"]);
  });

  it("keeps the words and drops the markup for a surface that cannot hold a link", () => {
    assert.equal(plainTargets("Open [the log](log:last) now."), "Open the log now.");
    assert.equal(linkTargets("No markup here."), "No markup here.");
  });

  it("makes a tooltip's screen link a command link and still escapes its other words", () => {
    const text = tooltipMarkdown("Run *stopped*. Resume it on [Activity](tab:activity).", null, disk())!;
    assert.ok(text.startsWith("Run \\*stopped\\*"), text);
    assert.ok(text.includes(`[Activity](command:${OPEN_SCREEN_COMMAND}?`), text);
    // A trusted tooltip may run exactly these commands.
    assert.ok(targetCommands().includes(OPEN_SCREEN_COMMAND) && targetCommands().includes(OPEN_LAST_LOG_COMMAND));
  });

  it("draws the markup on a screen as links that open the screen or the log, words kept", () => {
    const win = new FakeWindow();
    const html = fs.readFileSync(path.join(DASHBOARD, "screens.html"), "utf8");
    runScripts(win, Array.from(html.matchAll(/<script src="([^"]+)"><\/script>/g)).map((m) => m[1])
      .filter((s) => /i18n\.js|kit\.js/.test(s)).map((s) => path.join(DASHBOARD, s)));
    // eslint-disable-next-line @typescript-eslint/no-explicit-any
    const kit = (win as unknown as { SaropaKit: any }).SaropaKit;
    const card = win.document.createElement("div");
    const line = win.document.createElement("p");
    line.textContent = "Fix these texts on the [Problems tab](tab:problems), or read [the log](log:last).";
    card.appendChild(line);
    const opened: string[] = [];
    kit.setTargetOpener((kind: string, id: string) => opened.push(`${kind}:${id}`));
    // No path table is set: markup must still become links (it used to stop on an empty table).
    kit.linkPaths(card, () => undefined);
    // A second pass over the same card adds nothing.
    kit.linkPaths(card, () => undefined);
    const links = card.querySelectorAll("a") as unknown as FakeElement[];
    assert.equal(links.length, 2);
    assert.equal(line.textContent, "Fix these texts on the Problems tab, or read the log.");
    (links[0] as unknown as { click(): void }).click();
    (links[1] as unknown as { click(): void }).click();
    assert.deepEqual(opened, ["tab:problems", "log:last"]);
    assert.equal(kit.plain("Open [the log](log:last)."), "Open the log.");
  });
});

describe("project, exact-log, in-page and web targets (owner rule: every pointer is a link)", () => {
  it("opens a screen for one project through openScreen's focus object", () => {
    const text = linkTargets(`Open [its Languages page](tab:languages?project=${encodeProject("My App (v2)")}).`);
    const link = /\[its Languages page\]\(command:([^)]+)\)/.exec(text)!;
    const [command, argument] = link[1].split("?");
    assert.equal(command, OPEN_SCREEN_COMMAND);
    assert.deepEqual(JSON.parse(decodeURIComponent(argument)), ["languages", { inProject: "My App (v2)" }]);
  });

  it("opens the exact log of a failed job when it is known, the newest log otherwise", () => {
    assert.ok(linkTargets("See [the log](log:last).").includes(`command:${OPEN_LAST_LOG_COMMAND})`));
    const exact = linkTargets("See [the log](log:last).", "C:\\logs\\job.log");
    assert.ok(exact.includes(`command:${OPEN_PATH_COMMAND}?`), exact);
    assert.ok(!exact.includes(OPEN_LAST_LOG_COMMAND), exact);
  });

  it("pins a screen message's log link to one token, and keeps words for screen-only targets", () => {
    assert.equal(pinLog("Open [the log](log:last).", "tok-1"), "Open [the log](ref:tok-1).");
    assert.equal(pinLog("Open [the log](log:last).", null), "Open [the log](log:last).");
    assert.equal(plainTargets("[a](ref:t) [b](here:step-ollama) [c](https://ollama.com/download)"), "a b c");
    // A notification cannot scroll a screen: the words stay, never raw markup.
    assert.equal(linkTargets("Start it in [the Ollama step](here:step-ollama)."), "Start it in the Ollama step.");
    assert.equal(linkTargets("Get [it](https://ollama.com/download)."), "Get [it](https://ollama.com/download).");
  });

  it("draws project, in-page, token and web links on a screen", () => {
    const win = new FakeWindow();
    const html = fs.readFileSync(path.join(DASHBOARD, "screens.html"), "utf8");
    runScripts(win, Array.from(html.matchAll(/<script src="([^"]+)"><\/script>/g)).map((m) => m[1])
      .filter((x) => /i18n\.js|kit\.js/.test(x)).map((x) => path.join(DASHBOARD, x)));
    // eslint-disable-next-line @typescript-eslint/no-explicit-any
    const kit = (win as unknown as { SaropaKit: any }).SaropaKit;
    const card = win.document.createElement("div");
    const line = win.document.createElement("p");
    line.textContent = `Go to [its page](tab:languages?project=${kit.enc("My App (v2)")}), [the log](ref:abc-1) or [Ollama](https://ollama.com/download).`;
    card.appendChild(line);
    const opened: string[] = [];
    kit.setTargetOpener((kind: string, id: string, _node: unknown, project: string) => opened.push(`${kind}:${id}:${project}`));
    kit.linkPaths(card, () => undefined);
    const links = card.querySelectorAll("a") as unknown as FakeElement[];
    assert.equal(links.length, 3);
    (links[0] as unknown as { click(): void }).click();
    (links[1] as unknown as { click(): void }).click();
    assert.deepEqual(opened, ["tab:languages:My App (v2)", "ref:abc-1:"]);
    assert.equal(kit.plain("See [x](here:step-ollama)."), "See x.");
  });
});


/** Every file under dir whose name ends with one of the suffixes (the dashboard scripts and the extension sources). */
function sourcesUnder(dir: string, suffixes: string[]): string[] {
  return fs.readdirSync(dir, { withFileTypes: true }).flatMap((e) => {
    const full = path.join(dir, e.name);
    if (e.isDirectory()) { return e.name === "node_modules" ? [] : sourcesUnder(full, suffixes); }
    return suffixes.some((s) => e.name.endsWith(s)) ? [full] : [];
  });
}

describe("message link targets", () => {
  // The link markup every surface reads: [words](tab:ID), [words](tab:ID?project=NAME), [words](here:ID).
  const MARK = /\]\((tab|here):([\w.:{}-]*)(?:\?project=[\w%.~{}-]*)?\)/g;
  const links = englishStrings().flatMap(([where, text]) =>
    [...text.matchAll(MARK)].map((m): [string, string, string] => [where, m[1], m[2]]));

  // The anchors the code can mark, read from the code itself (no second list): a quoted word on a line that sets an
  // anchor (data-anchor, dataset.anchor, kit.anchor(...), "anchor:" slots, an engines scrollTo).
  const scripts = sourcesUnder(path.join(DASHBOARD, "js"), [".js"]).map((f) => fs.readFileSync(f, "utf8"));
  const sources = scripts.concat(sourcesUnder(path.join(EXTENSION, "src"), [".ts"]).map((f) => fs.readFileSync(f, "utf8")));
  const anchorLines = scripts.flatMap((s) => s.split("\n")).filter((l) => /anchor/i.test(l) || /scrollTo/.test(l));
  const literal = (word: string): boolean => anchorLines.some((l) => l.includes(`"${word}"`) || l.includes(`'${word}'`));
  const anywhere = (word: string): boolean => sources.some((s) => s.includes(`"${word}"`) || s.includes(`'${word}'`));

  it("finds links to check (the scan itself works)", () => {
    assert.ok(links.some(([, kind]) => kind === "tab") && links.some(([, kind]) => kind === "here"), "no tab: and here: links were found");
  });

  it("every (tab:ID) link names a real screen or tab", () => {
    // protocol.ts is the one list of tab and screen ids; a retired id still maps to its successor.
    const bad = links.filter(([, kind, id]) => kind === "tab" && !isSectionId(id) && !tabOfLink(id));
    assert.deepEqual(bad, []);
  });

  it("every (here:ID) link names an anchor the code draws", () => {
    // Built from the code: "next"/"prev" are the relative words kit.showAnchor handles; "fold:ID" names a kit.fold; the
    // prefixed families are generated per node/part/group/step, so the prefix must be generated in code and the part
    // after it must be a real word there; a "{ref}" placeholder is filled with a generated id at run time.
    const FAMILIES = ["step-", "part-", "group-", "python-", "issue-fix-", "after:"];
    const bad = links.filter(([, kind, id]) => {
      if (kind !== "here" || id === "next" || id === "prev" || id.includes("{")) { return false; }
      if (id.startsWith("fold:")) { return !anywhere(id.slice(5)) && !sources.some((s) => s.includes(id.slice(5))); }
      const family = FAMILIES.find((p) => id.startsWith(p));
      if (family) { // A group id such as "lang:maybe_used" is built from two words in code, so each word must exist there.
        return !anywhere(family) || !id.slice(family.length).split(":").every((w) => sources.some((s) => s.includes(w))); }
      return !literal(id);
    });
    assert.deepEqual(bad, []);
  });
});

describe("link markup: a named section", () => {
  it("runs openScreen with the section, after the project when both are given, and atSection adds it", () => {
    const uri = (text: string) => decodeURIComponent(/command:[^?]+\?([^)]+)\)/.exec(linkTargets(text))![1]);
    assert.equal(uri("[x](tab:languages#files)"), JSON.stringify(["languages", { section: "files" }]));
    assert.equal(uri("[x](tab:languages?project=a#files)"), JSON.stringify(["languages", { inProject: "a", section: "files" }]));
    assert.equal(atSection("See [x](tab:languages) and [y](tab:translate).", "languages", "files"),
      "See [x](tab:languages#files) and [y](tab:translate).");
    assert.equal(atSection("[x](tab:languages?project=a)", "languages", "git"), "[x](tab:languages?project=a#git)");
    assert.equal(plainTargets("[x](tab:languages#files)"), "x");
  });
});
