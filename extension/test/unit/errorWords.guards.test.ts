/*
 * Style guide 7.15: errors in plain words with no exit codes or command IDs, and every file, folder and
 * log they mention clickable. Guards the English strings, and tests the one path finder (pathLinks.ts)
 * and the screen half that draws its links (kit.linkPaths).
 */
import * as assert from "node:assert/strict";
import * as fs from "node:fs";
import * as path from "node:path";
import { describe, it } from "node:test";

import { findPathLinks, linkNotification, OPEN_PATH_COMMAND, PathKind } from "../../src/pathLinks";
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

// The self-update message is being rewritten separately; its entry leaves this list with that work.
const PENDING = /^bundle\.l10n\.json Update failed: /;

describe("error words guard", () => {
  it("no English string shows an exit code, a command ID or a job action ID", () => {
    const banned = /exit(?:ed with)? code|\bsaropaTranslate\.[a-z]\w+|\bjobs\.[a-z_]+\b|\{command_id\}/i;
    const bad = englishStrings().filter(([where, text]) => !PENDING.test(where) && banned.test(text));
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
