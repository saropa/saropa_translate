/*
 * Remove protection and its Undo (screens/unprotect.ts), with a fake tool: nothing runs, nothing is written.
 */
import * as assert from "node:assert/strict";
import * as fs from "fs";
import * as path from "path";
import { describe, it } from "node:test";

import { FakeElement, FakeWindow, runScripts } from "./fakeDom";
import { DASHBOARD } from "./helpers";

import { handleProtection, protectionLines, UNDO_UNPROTECT_OP, UNPROTECT_OP } from "../../src/screens/unprotect";
import { readOnlyWhy } from "../../src/screens/approval";
import { TabContext } from "../../src/screens/tab";

/**
 * The real host and kit with a stand-in tab: two sections drawn in the order the state names, the first of which
 * ("a") holds the read-only sentence while the project is read-only.
 */
function page() {
  const win = new FakeWindow();
  win.useFakeTimers();
  const screen = win.document.createElement("div");
  screen.setAttribute("id", "screen");
  win.document.body.appendChild(screen);
  win.acquireVsCodeApi = () => ({ postMessage: () => undefined, getState: () => undefined, setState: () => undefined });
  const html = fs.readFileSync(path.join(DASHBOARD, "screens.html"), "utf8");
  runScripts(win, Array.from(html.matchAll(/<script src="([^"]+)"><\/script>/g)).map((m) => path.join(DASHBOARD, m[1])));
  // eslint-disable-next-line @typescript-eslint/no-explicit-any
  const kit = win.SaropaKit as any;
  const strings = JSON.parse(fs.readFileSync(path.join(DASHBOARD, "strings", "kit.en.json"), "utf8"));
  (win.SaropaI18n as { setStrings(s: object): void }).setStrings(strings);
  win.advance(0);
  let panel!: FakeElement;
  (win.SaropaScreen as { register(id: string, impl: object): void }).register("issues", {
    mount: (node: FakeElement) => { panel = node; },
    update: (state: { order: string[]; readOnlyWhy?: object }) => {
      panel.replaceChildren(...state.order.map((id) => kit.el("div", { class: "part-" + id, dataset: { anchor: id } },
        id === "a" && state.readOnlyWhy ? kit.withReadOnlyWhy(kit.el("span", { text: "Read-only." })) : [])));
    },
  });
  const send = (msg: object) => win.emit("message", JSON.parse(JSON.stringify(msg)));
  send({ type: "init", section: "audit", tabs: [{ id: "issues", label: "Issues", count: null }], active: "issues",
    frame: { project: null, checkedAt: null, rechecking: null, run: null, tabs: [] }, dev: false, features: {}, strings });
  const state = (data: object) => send({ type: "tab", tab: "issues", state: data });
  const lines = () => panel.findAll((el) => el.classList.contains("kit-unprotect"));
  return { state, lines, panel: () => panel };
}

/** A context whose tool holds `saved` as the protected list; `fail` makes every save refuse. */
function fake(rule: string, saved: string[], fail = false) {
  const list = { saved };
  const by = { rule, value: "D:\\a" };
  const review = { ok: true, data: { approval: { protected: true, protectedBy: by } } };
  const ctx = {
    memory: {},
    t: (text: string, values: Record<string, unknown> = {}) => text.replace(/\{(\w+)\}/g, (_, k) => String(values[k])),
    check: () => review,
    requestCheck: () => undefined,
    refresh: () => undefined,
    run: async ({ args }: { args: string[] }) => {
      if (args[1] === "show") {
        return { ok: true, json: { effective: { B60: { value: list.saved } } }, summary: "" };
      }
      if (fail) {
        return { ok: false, json: null, summary: "The file is held." };
      }
      list.saved = JSON.parse(args[4]);
      return { ok: true, json: null, summary: "" };
    },
  } as unknown as TabContext;
  return { ctx, list, by };
}

describe("remove protection", () => {
  it("removes only the folder that protects, and Undo adds it back without dropping later additions", async () => {
    const f = fake("folder", ["d:/a/", "D:\\b"]);
    await handleProtection(UNPROTECT_OP, f.ctx);
    assert.deepEqual(f.list.saved, ["D:\\b"]);
    assert.equal(protectionLines(f.ctx)?.[0].undo, "Undo");
    f.list.saved.push("D:\\c");
    await handleProtection(UNDO_UNPROTECT_OP, f.ctx, { id: 1 });
    assert.deepEqual(f.list.saved, ["D:\\b", "D:\\c", "d:/a/"]);
  });

  it("draws the outcome in the clicked section after the sections are reordered", () => {
    const p = page();
    p.state({ order: ["a", "b"], readOnlyWhy: { why: "Listed.", remove: "Remove protection" } });
    p.panel().findAll((el) => el.tagName === "button" && el.textContent === "Remove protection")[0].click();
    p.state({ order: ["b", "a"], unprotect: [{ id: 1, text: "Protection removed.", tone: "ok", undo: "Undo" }] });
    assert.equal(p.lines().length, 1);
    assert.equal(p.lines()[0].parentNode?.getAttribute("data-anchor"), "a");
    // With the clicked section gone the tab takes the line, never another section.
    p.state({ order: ["b"], unprotect: [{ id: 1, text: "Protection removed.", tone: "ok" }] });
    assert.equal(p.lines()[0].parentNode, p.panel());
  });

  it("stays read-only under a second added folder, and Undo restores only the removed one", async () => {
    const f = fake("folder", ["D:\\a", "D:\\"]);
    await handleProtection(UNPROTECT_OP, f.ctx);
    assert.deepEqual(f.list.saved, ["D:\\"]);
    // The recheck now names the folder that still covers the project.
    f.by.value = "D:\\";
    const line = protectionLines(f.ctx)![0];
    assert.equal(line.tone, "neutral");
    assert.ok(line.text.includes("still read-only because D:\\ is also protected"), line.text);
    assert.ok(line.text.includes("Remove protection"));
    assert.equal(line.undo, "Undo");
    // The fix for the remaining folder is the button the read-only reason carries.
    assert.equal(readOnlyWhy(f.ctx)?.remove, "Remove protection");
    await handleProtection(UNDO_UNPROTECT_OP, f.ctx, { id: 1 });
    assert.deepEqual(f.list.saved, ["D:\\", "D:\\a"]);
  });

  it("keeps an Undo for each of two removals made one after the other", async () => {
    const f = fake("folder", ["D:\\a", "D:\\"]);
    await handleProtection(UNPROTECT_OP, f.ctx);
    f.by.value = "D:\\";
    await handleProtection(UNPROTECT_OP, f.ctx);
    assert.deepEqual(f.list.saved, []);
    const lines = protectionLines(f.ctx)!;
    assert.deepEqual(lines.map((l) => l.undo), ["Undo", "Undo"]);
    assert.notEqual(lines[0].id, lines[1].id);
    // The older line's Undo restores its folder alone and leaves the newer one's Undo standing.
    await handleProtection(UNDO_UNPROTECT_OP, f.ctx, { id: lines[0].id });
    assert.deepEqual(f.list.saved, ["D:\\a"]);
    assert.deepEqual(protectionLines(f.ctx)!.map((l) => l.undo), [undefined, "Undo"]);
    await handleProtection(UNDO_UNPROTECT_OP, f.ctx, { id: lines[1].id });
    assert.deepEqual(f.list.saved, ["D:\\a", "D:\\"]);
  });

  it("does nothing for a name protected in code", async () => {
    const f = fake("name", ["D:\\a"]);
    await handleProtection(UNPROTECT_OP, f.ctx);
    assert.deepEqual(f.list.saved, ["D:\\a"]);
    assert.equal(protectionLines(f.ctx), null);
  });

  it("says why a refused removal failed and what to do", async () => {
    const f = fake("folder", ["D:\\a"], true);
    await handleProtection(UNPROTECT_OP, f.ctx);
    const line = protectionLines(f.ctx)![0];
    assert.equal(line.tone, "bad");
    assert.ok(line.text.includes("The file is held.") && line.text.includes("Folder Settings"));
  });
});
