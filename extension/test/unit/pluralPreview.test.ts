/*
 * The live plural and placeholder preview (WOW 5, contract C-D render): the extension's long-lived
 * `render --serve` service (src/services/render.ts) and the screen piece that draws its replies
 * (dashboard/js/screens/pluralPreview.js).
 *
 * Why: the preview answers while the user types. A reply matched to the wrong request, a stuck child
 * that is never replaced, or a late reply drawn over a newer one would each show a false preview.
 * No real process is started (an injected fake spawn) and no test waits on real time.
 */
import * as assert from "node:assert/strict";
import { SpawnOptions } from "node:child_process";
import * as fs from "fs";
import * as path from "path";
import { describe, it } from "node:test";

import { RenderService, ServiceNotBuilt } from "../../src/services/render";
import { FakeChild, FakeTimers, flush } from "./fakeChild";
import { FakeElement, FakeWindow, runScripts } from "./fakeDom";
import { DASHBOARD, FIXTURES } from "./helpers";

// eslint-disable-next-line @typescript-eslint/no-explicit-any
type Loose = Record<string, any>;

/** A fake child whose stdin records every line written to it. */
class LineChild extends FakeChild {
  readonly lines: Loose[] = [];

  constructor() {
    super();
    // The service writes one JSON line per request; the test reads them back as objects.
    (this.stdin as unknown as Loose).write = (text: string) => {
      this.lines.push(JSON.parse(text));
      return true;
    };
  }

  /** Answer one request the way `render --serve` does: one line, the same id. */
  answer(id: unknown, extra: Loose = {}): void {
    this.out(JSON.stringify({ id, ok: true, forms: [], placeholders: [], findings: [], ...extra }) + "\n");
  }
}

/** A service wired to fake spawn and timers. */
function service(options: { repo?: string | null } = {}) {
  const children: { file: string; args: string[]; options: SpawnOptions; child: LineChild }[] = [];
  const timers = new FakeTimers();
  const svc = new RenderService({
    repo: () => (options.repo === undefined ? "T" : options.repo),
    python: () => ["py", "-3"],
    env: () => ({ PATH: "p", SAROPA_TRANSLATE_OWNER_GO: "run-it" }),
    spawn: (file, args, opts) => {
      const child = new LineChild();
      children.push({ file, args, options: opts, child });
      return child as never;
    },
    timeoutMs: 1000,
    setTimer: (fn, ms) => timers.setTimeout(fn, ms),
    clearTimer: (h) => timers.clearTimeout(h),
  });
  return { svc, children, timers };
}

describe("render service (one long-lived render --serve child)", () => {
  it("without wiring it says the preview is not built", async () => {
    await assert.rejects(new RenderService().request({ id: 1 }), ServiceNotBuilt);
  });

  it("starts the child on the first request only, without the owner go-ahead", async () => {
    const { svc, children } = service();
    assert.equal(children.length, 0);
    const first = svc.request({ id: "a", op: "forms" });
    svc.request({ id: "b", op: "forms" }).catch(() => undefined);
    assert.equal(children.length, 1);
    const { file, args, options, child } = children[0];
    assert.equal(file, "py");
    assert.deepEqual(args, ["-3", "-B", path.join("T", "scripts", "translate.py"), "render", "--serve"]);
    const env = options.env as Record<string, string>;
    assert.equal(env.SAROPA_TRANSLATE_OWNER_GO, undefined);
    assert.equal(env.PYTHONIOENCODING, "utf-8");
    // The child sees the service's own ids; the screen gets its id back.
    assert.deepEqual(child.lines.map((l) => l.id), [1, 2]);
    child.answer(1, { forms: [{ category: "", sample: "", text: "x", status: "ok" }] });
    const reply = (await first) as Loose;
    assert.equal(reply.id, "a");
    assert.equal(reply.forms[0].text, "x");
    svc.dispose();
  });

  it("matches replies split across chunks and a null-id reply to the oldest request", async () => {
    const { svc, children } = service();
    const a = svc.request({ id: "a" });
    const b = svc.request({ id: "b" });
    const child = children[0].child;
    const line = JSON.stringify({ id: null, ok: false, error: { reason_key: "render.error.bad_request", line: "x" } });
    child.out(line.slice(0, 10));
    child.out(line.slice(10) + "\n");
    child.answer(2);
    assert.equal(((await a) as Loose).ok, false);
    assert.equal(((await b) as Loose).id, "b");
    svc.dispose();
  });

  it("a stuck child is stopped and the next request starts a new one", async () => {
    const { svc, children, timers } = service();
    const stuck = svc.request({ id: 1 });
    timers.advance(1000);
    await assert.rejects(stuck, /did not answer/);
    assert.ok(children[0].child.killed);
    const next = svc.request({ id: 2 });
    assert.equal(children.length, 2);
    children[1].child.answer(2);
    assert.equal(((await next) as Loose).id, 2);
    svc.dispose();
  });

  it("a child that exits fails its requests; after three deaths in a row it is given up", async () => {
    const { svc, children } = service();
    for (let i = 0; i < 3; i += 1) {
      const pending = svc.request({ id: i });
      children[i].child.close(1);
      await assert.rejects(pending, /stopped/);
    }
    await assert.rejects(svc.request({ id: 9 }), /stopped several times/);
    assert.equal(children.length, 3);
  });

  it("no tool folder: a plain line, no process", async () => {
    const { svc, children } = service({ repo: null });
    await assert.rejects(svc.request({ id: 1 }), /tool folder is not found/);
    assert.equal(children.length, 0);
  });

  it("refuses a request that is not an object, and stops on dispose", async () => {
    const { svc, children } = service();
    await assert.rejects(svc.request("x"), /cannot be read/);
    const pending = svc.request({ id: 1 });
    svc.dispose();
    await assert.rejects(pending, /stopped/);
    assert.ok(children[0].child.killed);
    await assert.rejects(svc.request({ id: 2 }), /stopped/);
  });
});

/** The preview's English catalog. */
function previewStrings(): Record<string, string> {
  return JSON.parse(fs.readFileSync(path.join(DASHBOARD, "strings", "pluralPreview.en.json"), "utf8"));
}

/** A reply fixture of the contract. */
function fixture(name: string): Loose {
  return JSON.parse(fs.readFileSync(path.join(FIXTURES, "screens", name), "utf8"));
}

/** The screen scripts in screens.html order, with the kit and preview strings, and a fake service. */
function screen() {
  const win = new FakeWindow();
  win.useFakeTimers();
  win.document.documentElement.setAttribute("lang", "en");
  const html = fs.readFileSync(path.join(DASHBOARD, "screens.html"), "utf8");
  const scripts = Array.from(html.matchAll(/<script src="([^"]+)"><\/script>/g)).map((m) => path.join(DASHBOARD, m[1]));
  // host.js would boot a frame; the preview needs only i18n, the kit and itself.
  runScripts(win, scripts.filter((f) => !/host\.js$|frame\.js$|[\\/]tabs[\\/]/.test(f)));
  const kitStrings = JSON.parse(fs.readFileSync(path.join(DASHBOARD, "strings", "kit.en.json"), "utf8"));
  (win.SaropaI18n as Loose).setStrings({ ...kitStrings, ...previewStrings() });
  const calls: { name: string; request: Loose; resolve(v: unknown): void; reject(e: Error): void }[] = [];
  const ctx = {
    kit: win.SaropaKit,
    service: (name: string, request: Loose) => new Promise((resolve, reject) => { calls.push({ name, request, resolve, reject }); }),
  };
  const api = win.SaropaPluralPreview as Loose;
  return { win, ctx, calls, api };
}

/** Every row's [label, sample, text, status word]. */
function rows(node: FakeElement): string[][] {
  return node.querySelectorAll(".pp-form").map((li) => [".pp-label", ".pp-sample", ".pp-body", ".pp-word"]
    .map((sel) => li.querySelectorAll(sel)[0].textContent));
}

describe("plural preview on the screen", () => {
  it("is ready, asks for the first preview at once and draws every form of the reply", async () => {
    const { ctx, calls, api } = screen();
    assert.equal(api.ready, true);
    const preview = api.create(ctx, { locale: "ar", english: "e", value: "v" });
    assert.equal(calls.length, 1);
    // Round-tripped: the object was made inside the script's own realm, so its prototype differs.
    assert.deepEqual(JSON.parse(JSON.stringify(calls[0].request)), { id: 1, op: "forms", locale: "ar", english: "e", value: "v", samples: {} });
    calls[0].resolve(fixture("render.arabic.json"));
    await flush();
    const node = preview.node as FakeElement;
    assert.deepEqual(rows(node).map((r) => r[0]), ["Zero", "One", "Two", "Few", "Many", "Other"]);
    assert.deepEqual(rows(node)[0], ["Zero", "for 0", "0 جهة اتصال", "Missing"]);
    assert.equal(rows(node)[5][3], "Fine");
    // Missing and broken rows are marked as problems (red), the fine one is not.
    assert.equal(node.querySelectorAll(".pp-form.is-problem").length, 5);
    assert.equal(node.querySelectorAll(".pp-status")[0].textContent, "5 forms need a fix before they ship. Edit the translation; this preview follows as you type.");
    assert.ok(node.textContent.includes("Forms this language needs are missing."));
    assert.equal(node.querySelectorAll(".pp-text")[0].getAttribute("lang"), "ar");
  });

  it("debounces typing, keeps rows in place, and drops a reply for older text", async () => {
    const { win, ctx, calls, api } = screen();
    const preview = api.create(ctx, { locale: "de", english: "e", value: "a" });
    calls[0].resolve(fixture("render.ok.json"));
    await flush();
    const firstRow = (preview.node as FakeElement).querySelectorAll(".pp-form")[0];
    preview.update({ value: "ab" });
    preview.update({ value: "abc" });
    assert.equal(calls.length, 1);
    win.advance(150);
    assert.equal(calls.length, 2);
    assert.equal(calls[1].request.value, "abc");
    preview.update({ value: "abcd" });
    win.advance(150);
    // The older reply arrives after the newer request went out: it is not drawn.
    calls[1].resolve(fixture("render.broken.json"));
    await flush();
    assert.equal(rows(preview.node)[0][2], "1 Kontakt für Alex");
    calls[2].resolve({ ...fixture("render.ok.json"), id: 3 });
    await flush();
    // The same form keeps its row element: the list is updated, not rebuilt.
    assert.equal((preview.node as FakeElement).querySelectorAll(".pp-form")[0], firstRow);
  });

  it("shows placeholders, the plain form and the not-available line", async () => {
    const { ctx, calls, api } = screen();
    const preview = api.create(ctx, { locale: "de", english: "e", value: "v" });
    calls[0].resolve(fixture("render.broken.json"));
    await flush();
    const node = preview.node as FakeElement;
    assert.deepEqual(rows(node), [["", "", "Hallo {nme}", "Wrong"]]);
    assert.ok(node.querySelectorAll(".pp-marks")[0].textContent.includes("namerenamed"));
    preview.update({ value: "w", delay: 0 });
    calls[1].reject(new Error("render is not available yet"));
    await flush();
    assert.equal(node.querySelectorAll(".pp-status")[0].textContent, "The preview did not answer. Press Try Preview Again; the text can still be saved.");
    // The last good rows stay below the line.
    assert.equal(rows(node).length, 1);
  });

  it("an ok:false reply says why in plain words", async () => {
    const { ctx, calls, api } = screen();
    const preview = api.create(ctx, { locale: "de", english: "e", value: "v" });
    calls[0].resolve({ id: 1, ok: false, error: { reason_key: "render.error.english_unreadable", line: "x" } });
    await flush();
    assert.equal((preview.node as FakeElement).querySelectorAll(".pp-status")[0].textContent,
      "The English text is damaged, so there is no preview. Fix it in the English translation file.");
  });

  it("destroy stops a pending update and leaves no timer", () => {
    const { win, ctx, calls, api } = screen();
    const preview = api.create(ctx, { locale: "de", english: "e", value: "v" });
    preview.update({ value: "w" });
    preview.destroy();
    win.advance(1000);
    assert.equal(calls.length, 1);
    assert.equal(win.pendingTimers(), 0);
  });
});

describe("plural preview strings", () => {
  const source = fs.readFileSync(path.join(DASHBOARD, "js", "screens", "pluralPreview.js"), "utf8");

  it("every key the script names is in the catalog", () => {
    const keys = Object.keys(previewStrings());
    for (const m of source.matchAll(/"(pluralPreview\.[A-Za-z0-9_.]+)"/g)) {
      const key = m[1];
      // "pluralPreview.form." is completed with a category name at run time; plural bases end in .other.
      const ok = key.endsWith(".") ? keys.some((k) => k.startsWith(key)) : keys.includes(key) || keys.includes(key + ".other");
      assert.ok(ok, key);
    }
    for (const c of ["zero", "one", "two", "few", "many", "other"]) { assert.ok(keys.includes("pluralPreview.form." + c)); }
  });

  it("no banned word, first person or time estimate", () => {
    const words = Object.values(previewStrings()).join("\n");
    assert.ok(!/\b(remaining|eta|estimate[sd]?|about \d|left to go)\b/i.test(words));
    assert.ok(!/\b(I|we|our|my)\b/.test(words));
    assert.ok(!/\b(audit|scan|doctor|hub|registry|register(ed)?|locale|key|catalog|resource|finding|severity|hard|soft|baseline|provenance|endpoint|daemon|dry run|purge)\b/i
      .test(words));
  });
});
