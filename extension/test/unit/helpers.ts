/*
 * Shared test helpers (WS13): paths, the English t() stub, fixture bundles, and a harness that runs
 * the real dashboard pages (the browser report and live page) with the test transport against a Bridge.
 *
 * Isolation (repo rule 2): no test reads a real hub folder, catalog, drive or project. Fixtures are
 * the synthetic WS08 report fixtures turned into bundles by extension/test/make_fixtures.py.
 * No socket is opened and no process is started (the HTTP layer and the runner are fakes).
 */
import * as fs from "fs";
import * as path from "path";

import { Bridge, BridgeAnswer } from "../../src/bridge";
import { loadDataLayer } from "./dashboardScripts";
import { fill } from "../../src/statusBar";
import { Action, Backend, LoadRequest, Translate } from "../../src/types";
import { FakeElement, FakeWindow, runScripts, settle } from "./fakeDom";

/** out/test/unit -> extension/ */
export const EXTENSION = path.resolve(__dirname, "..", "..", "..");
export const REPO = path.dirname(EXTENSION);
export const DASHBOARD = path.join(REPO, "dashboard");
export const FIXTURES = path.join(EXTENSION, "test", "fixtures");

/** English text with placeholders filled: what vscode.l10n.t does with no translation bundle. */
export const t: Translate = (message, args) => fill(message, args || {});

/** A fixture bundle (a fresh copy each call, so a test cannot change another's data). */
export function bundle(mode: "static" | "live"): Record<string, unknown> {
  return JSON.parse(fs.readFileSync(path.join(FIXTURES, `report-${mode}.json`), "utf8"));
}

/** The English page catalog. */
export function pageCatalog(): Record<string, string> {
  return JSON.parse(fs.readFileSync(path.join(DASHBOARD, "strings.en.json"), "utf8"));
}

/** The data.js layer, loaded once. */
export const data = loadDataLayer(DASHBOARD);

/** A live backend over the live fixture bundle that records every action and answers from a table. */
export class MockLiveBackend implements Backend {
  readonly live = true;
  readonly actions: Action[] = [];
  readonly loads: LoadRequest[] = [];
  readonly answers: Record<string, unknown> = {
    "levels.preview": { affected: 2, matched: 2, skipped_blocked: 0, needs_reason: false },
    "levels.apply": { queued: true, affected: 2, refused: [], jobs: ["j1"] },
    "settings.change": { status: "applied", problems: [] },
    "keys.set": { status: "present", value: "must-never-come-back" },
    "keys.delete": { status: "absent" },
    "setup.apply": { applied: true, text: "Created." },
    "keyscan.preview_remove": { lines: ["remove a.b from fr.json"] },
    "keyscan.remove": { queued: true, jobs: ["j2"], source_edits: [], text: "" },
  };
  constructor(readonly bundleData: Record<string, unknown> = bundle("live")) {}

  load(request: LoadRequest): Promise<unknown> {
    this.loads.push(request);
    if (request.strings) {
      return Promise.resolve(pageCatalog());
    }
    return Promise.resolve(data.resolveView(this.bundleData, String(request.view), request.params || {}));
  }

  act(action: Action): Promise<unknown> {
    this.actions.push(JSON.parse(JSON.stringify(action)));
    return Promise.resolve(this.answers[action.kind] ?? { ok: true });
  }
}

/** The dashboard pages in a fake window, wired to a bridge through test/webviewTransport.js. */
export class PageHarness {
  readonly win = new FakeWindow();
  readonly posted: unknown[] = [];
  readonly answers: BridgeAnswer[] = [];

  constructor(readonly bridge: Bridge) {}

  /** Load the shell scripts in index.html order, the transport first, and boot. */
  async boot(): Promise<void> {
    const doc = this.win.document;
    doc.documentElement.setAttribute("lang", "en");
    doc.documentElement.setAttribute("data-saropa-bridge", this.bridge.live ? "live" : "static");
    const app = doc.createElement("div");
    app.setAttribute("id", "app");
    doc.body.appendChild(app);
    // acquireVsCodeApi: the transport's only channel; each post goes through the bridge and back.
    this.win.acquireVsCodeApi = () => ({
      postMessage: (msg: unknown) => {
        this.posted.push(JSON.parse(JSON.stringify(msg)));
        void this.bridge.handle(msg).then((answer) => {
          if (answer) {
            this.answers.push(answer);
            this.win.emit("message", JSON.parse(JSON.stringify(answer)));
          }
        });
      },
    });
    const js = ["i18n.js", "data.js", "ui.js", "components.js", "pages.js", "app.js"].map((f) => path.join(DASHBOARD, "js", f));
    runScripts(this.win, [path.join(EXTENSION, "test", "webviewTransport.js")].concat(js));
    await settle();
  }

  /** Go to one page and wait for it to render. */
  async go(route: string): Promise<FakeElement> {
    this.win.location.hash = "#/" + route;
    this.win.emit("hashchange");
    await settle();
    return this.main();
  }

  main(): FakeElement {
    const main = this.win.document.getElementById("main");
    if (!main) {
      throw new Error("no main element: the shell did not boot");
    }
    return main;
  }

  /** Actions the page sent (act messages only). */
  acts(): Action[] {
    return this.posted.filter((m) => (m as { type: string }).type === "act").map((m) => (m as { request: Action }).request);
  }

  /** Buttons under root whose text is exactly label. */
  buttons(root: FakeElement, label: string): FakeElement[] {
    return root.findAll((el) => el.tagName === "button" && el.textContent === label);
  }
}

/** Every element's text joined, for "does the page say X" checks. */
export function text(el: FakeElement): string {
  return el.textContent;
}
