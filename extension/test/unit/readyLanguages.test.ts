/*
 * Which languages are ready to ship: the module (screens/readyLanguages.ts) and what is drawn
 * (dashboard/js/screens/tabs/statusReady.js).
 *
 * Why: a language with an unreadable file or an unknown count must never read as ready, and the languages that
 * are not ready must add up to the project's one "left".
 *
 * Isolation: only repository files are read; nothing is started.
 */
import * as assert from "node:assert/strict";
import * as fs from "fs";
import * as path from "path";
import { describe, it } from "node:test";

import { ProjectCheck } from "../../src/checks/types";
import { coverageOf } from "../../src/screens/coverage";
import { readyLanguages } from "../../src/screens/readyLanguages";
import { FakeElement, FakeWindow, runScripts } from "./fakeDom";
import { DASHBOARD } from "./helpers";

/** ctx.t without a translation: the message with its values put in. */
const t = (message: string, args: Record<string, string | number> = {}): string =>
  message.replace(/\{(\w+)\}/g, (_m, key: string) => String(args[key]));

/** One language row of the project check. */
function lang(locale: string, broken: number, missing: number, over: Record<string, unknown> = {}): Record<string, unknown> {
  return { locale, name: locale, total: 1000, warnings: 0, broken, missing, left: broken + missing, ...over };
}

/** A project check with these rows; its coverage is summed the way hub/health/coverage.py sums it. */
function checked(languages: Record<string, unknown>[], broken: Record<string, unknown>[] = []): ProjectCheck {
  const sum = (pick: (r: Record<string, number>) => number) =>
    (languages as unknown as Record<string, number>[]).reduce((total, r) => total + pick(r), 0);
  const left = sum((r) => r.broken + r.missing + (r.rules_pending || 0));
  return { state: "ok", source: { locale: "en", files: [] }, languages, broken_files: broken,
    coverage: { left, pct: 50 } } as unknown as ProjectCheck;
}

/** The view, with plain numbers. */
const view = (check: ProjectCheck | null) => readyLanguages(t, (n) => n.toLocaleString("en-US"), check);

describe("readyLanguages", () => {
  it("is null before a check, after a failed one, and with no language to translate into", () => {
    assert.equal(view(null), null);
    assert.equal(view({ ...checked([lang("de", 0, 0)]), state: "failed" }), null);
    assert.equal(view(checked([])), null);
  });

  it("counts a warning-only language as ready", () => {
    const got = view(checked([lang("de", 0, 0, { warnings: 7 }), lang("fr", 0, 0)]))!;
    assert.deepEqual([got.ready, got.notReady, got.summary], [["de", "fr"], [], "Every language is ready to ship"]);
  });

  it("gives each other language one reason, fewest left first, and adds up to the project's left", () => {
    const check = checked([lang("de", 12, 340), lang("fr", 0, 0), lang("en-GB", 0, 0, { rules_pending: 5, left: 5 }),
      lang("es", 3, 0)]);
    const got = view(check)!;
    assert.deepEqual(got.notReady.map((r) => [r.locale, r.reason, r.left]), [["es", "3 translated wrongly", 3],
      ["en-GB", "5 not translated", 5], ["de", "12 translated wrongly, 340 not translated", 352]]);
    assert.equal(got.summary, "1 of 4 languages are ready to ship");
    assert.equal(got.notReady.reduce((total, r) => total + (r.left ?? 0), 0), coverageOf(check)!.left);
  });

  it("without a per-language left, sums wrong, missing and the regional texts still to write", () => {
    const check = checked([lang("de", 1, 2, { left: undefined }), lang("en-GB", 0, 0, { left: undefined, rules_pending: 4 })]);
    const got = view(check)!;
    assert.deepEqual(got.notReady.map((r) => r.left), [3, 4]);
    assert.equal(3 + 4, coverageOf(check)!.left);
  });

  it("never calls an unreadable or uncounted language ready", () => {
    const got = view(checked([lang("de", 0, 0), lang("fr", 0, 0, { left: undefined, broken: undefined })],
      [{ locale: "de", name: "German" }, { locale: "bn", name: "Bengali" }, { locale: "en", name: "English" }]))!;
    assert.deepEqual(got.ready, []);
    assert.deepEqual(got.notReady.map((r) => [r.name, r.reason, r.unreadable]), [["de", "The file cannot be read", true],
      ["Bengali", "The file cannot be read", true], ["fr", "Not checked", false]]);
  });

  it("does not say \"0 of 1 languages\"", () => {
    assert.equal(view(checked([lang("de", 1, 0)]))!.summary, "The language of this project is not ready to ship");
  });
});

/** The screen's scripts booted, with this file's strings, and a box to draw into. */
function boot() {
  const win = new FakeWindow();
  win.useFakeTimers();
  win.document.documentElement.setAttribute("lang", "en");
  const screen = win.document.createElement("div");
  screen.setAttribute("id", "screen");
  win.document.body.appendChild(screen);
  win.acquireVsCodeApi = () => ({ postMessage: () => undefined, getState: () => undefined, setState: () => undefined });
  const html = fs.readFileSync(path.join(DASHBOARD, "screens.html"), "utf8");
  runScripts(win, Array.from(html.matchAll(/<script src="([^"]+)"><\/script>/g)).map((m) => path.join(DASHBOARD, m[1])));
  const strings = { ...JSON.parse(fs.readFileSync(path.join(DASHBOARD, "strings", "kit.en.json"), "utf8")),
    "status.ready.fold": "Languages not ready", "status.ready.count.one": "{count} language",
    "status.ready.count.other": "{count} languages", "status.ready.row": "{language}: {reason}",
    "status.ready.finish": "Finish This Language", "status.ready.open_file": "Show the File Problem",
    "status.ready.show_all": "Show All", "status.ready.ready": "Ready: {languages}" };
  win.advance(0);
  win.emit("message", JSON.parse(JSON.stringify({ type: "init", section: "run", tabs: [], active: "status",
    frame: { project: null, checkedAt: null, rechecking: null, run: null, tabs: [] }, dev: false, features: {}, strings })));
  const clicked: string[] = [];
  const actions = { id: "app", finish: (row: { locale: string }) => clicked.push("finish:" + row.locale),
    openFile: (row: { locale: string }) => clicked.push("file:" + row.locale) };
  /** Draw the view again, as a redraw of the row does. */
  const draw = (check: ProjectCheck | null, given: object = actions): FakeElement | null => {
    const api = (win as unknown as { SaropaStatusReady: { draw(v: unknown, a: object): FakeElement | null } }).SaropaStatusReady;
    const node = api.draw(view(check), given);
    screen.replaceChildren(...(node ? [node] : []));
    return node;
  };
  const buttons = (text: string) => screen.findAll((e) => e.tagName === "button" && e.textContent === text);
  const items = () => screen.findAll((e) => e.tagName === "li");
  const fold = () => screen.findAll((e) => e.tagName === "details")[0];
  return { screen, draw, buttons, items, fold, clicked };
}

describe("status ready languages, drawn", () => {
  it("draws the line alone when every language is ready, and nothing before a check", () => {
    const l = boot();
    assert.equal(l.draw(null), null);
    l.draw(checked([lang("de", 0, 0)]));
    assert.match(l.screen.textContent, /Every language is ready to ship/);
    assert.equal(l.fold(), undefined);
  });

  it("keeps the list closed, with one link per language and the ready ones on one line", () => {
    const l = boot();
    l.draw(checked([lang("de", 0, 9), lang("fr", 0, 0), lang("it", 0, 0)], [{ locale: "bn", name: "Bengali" }]));
    assert.equal(l.fold().hasAttribute("open"), false);
    assert.match(l.screen.textContent, /de: 9 not translated/);
    assert.match(l.screen.textContent, /Ready: fr, it/);
    l.buttons("Finish This Language")[0].click();
    l.buttons("Show the File Problem")[0].click();
    assert.deepEqual(l.clicked, ["finish:de", "file:bn"]);
    // A read-only project gives no Finish: the reason stays, the link is not drawn.
    l.draw(checked([lang("de", 0, 9)]), { id: "app" });
    assert.equal(l.buttons("Finish This Language").length, 0);
  });

  it("shows ten rows until Show All, and a redraw keeps the list open and complete", () => {
    const l = boot();
    const check = checked(Array.from({ length: 12 }, (_v, i) => lang("l" + i, 0, i + 1)));
    l.draw(check);
    assert.equal(l.items().length, 10);
    l.screen.findAll((e) => e.tagName === "summary")[0].click();
    l.buttons("Show All")[0].click();
    assert.deepEqual([l.items().length, l.buttons("Show All").length], [12, 0]);
    l.draw(check);
    assert.deepEqual([l.items().length, l.fold().hasAttribute("open")], [12, true]);
  });
});
