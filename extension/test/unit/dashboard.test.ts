/*
 * The browser dashboard (W2-21): project filters default to the current project, every screen has the
 * "Saropa Translate" heading, and statuses carry a word and the classes that give them color, edge
 * and mark. The real pages run in a fake DOM over the synthetic report fixtures.
 *
 * Isolation (repo rule 2): only repository files and fixtures are read; nothing is started or sent.
 */
import * as assert from "node:assert/strict";
import * as fs from "fs";
import * as path from "path";
import { describe, it } from "node:test";

import { Bridge } from "../../src/bridge";
import { FileBackend } from "./fileBackend";
import { FakeElement } from "./fakeDom";
import { DASHBOARD, PageHarness, bundle, data, pageCatalog, text } from "./helpers";

const S = pageCatalog();

/** The read-only dashboard, booted, over the static fixture (a copy a test may change first). */
async function boot(doc: Record<string, unknown> = bundle("static")): Promise<PageHarness> {
  const h = new PageHarness(new Bridge(new FileBackend(doc, data, () => pageCatalog())));
  await h.boot();
  return h;
}

/** The value of the first select under root (the Project filter comes first), "" for All. */
function projectFilter(root: FakeElement): string {
  return root.findAll((el) => el.tagName === "select")[0].value;
}

describe("current project in the browser dashboard", () => {
  for (const route of ["findings", "keyscan"]) {
    it(`${route} shows all projects before any project is opened`, async () => {
      const h = await boot();
      assert.equal(projectFilter(await h.go(route)), "");
    });

    it(`${route} starts on the project last opened`, async () => {
      const h = await boot();
      await h.go("project/app_one");
      assert.equal(projectFilter(await h.go(route)), "app_one");
    });

    it(`${route} keeps the window's project over a project opened later`, async () => {
      const h = await boot();
      h.win.emit("message", { type: "project", name: "web_two" });
      await h.go("project/app_one");
      assert.equal(projectFilter(await h.go(route)), "web_two");
    });
  }

  it("stays on a current project that has no problems, instead of showing all", async () => {
    const doc = bundle("static") as { views: { findings: { findings: { project: string }[]; filters: { project: string[] } } } };
    const view = doc.views.findings;
    view.findings = view.findings.filter((f) => f.project !== "app_one");
    view.filters.project = view.filters.project.filter((p) => p !== "app_one");
    const h = await boot(doc as unknown as Record<string, unknown>);
    h.win.emit("message", { type: "project", name: "app_one" });
    const main = await h.go("findings");
    assert.equal(projectFilter(main), "app_one");
    assert.equal(main.findAll((el) => el.tagName === "table").length, 0, text(main));
    assert.ok(main.findAll((el) => el.classList.contains("message-ok")).length === 1, text(main));
  });
});

describe("the Saropa heading", () => {
  it("is the one top heading on every page and names the current project", async () => {
    const h = await boot();
    for (const route of ["overview", "findings", "jobs", "project/app_one"]) {
      await h.go(route);
      const tops = h.win.document.body.findAll((el) => el.tagName === "h1");
      assert.deepEqual(tops.map((el) => el.textContent), [S["app.title"]], route);
    }
    assert.ok(text(h.win.document.body).includes("Project: app_one"));
  });

  it("names no project before one is current", async () => {
    const h = await boot();
    const label = h.win.document.body.findAll((el) => el.classList.contains("brand-project"))[0];
    assert.equal(label.textContent, "");
  });
});

describe("statuses show a colored mark and a word", () => {
  const WORDS = ["ok", "warn", "bad", "muted"].map((tone) => S["status." + tone]);

  it("every completeness row and meter carries a status badge with its word", async () => {
    const h = await boot();
    const main = await h.go("overview");
    const badges = main.findAll((el) => el.tagName === "span" && el.classList.contains("badge"));
    const rows = main.findAll((el) => el.tagName === "tr").length - main.findAll((el) => el.tagName === "thead").length;
    const meters = main.findAll((el) => el.classList.contains("meter")).length;
    assert.equal(badges.length, rows + meters);
    for (const badge of badges) {
      assert.ok(WORDS.includes(badge.textContent), badge.textContent);
    }
  });

  it("the stylesheet gives every badge, box, tile and log tone a mark, and no colored edge (style guide 5.4)", () => {
    const css = fs.readFileSync(path.join(DASHBOARD, "css", "status.css"), "utf8");
    for (const part of [".badge {", ".badge::before", ".badge-ok::before", ".badge-warn::before", ".badge-bad::before",
      ".message-ok p:first-child::before", ".message-error p:first-child::before", ".tile.tone-bad .tile-value::before",
      ".log-line.tone-warn::before", ".outcome-info::before"]) {
      assert.ok(css.includes(part), part);
    }
    // Native look: the old sheet framed every status in its own color; one colored mark is the status now.
    assert.ok(!/border[a-z-]*:[^;]*(currentColor|var\(--tone\)|var\(--color-(ok|warn|bad|info)\))/.test(css), "a colored edge is back");
    assert.ok(fs.readFileSync(path.join(DASHBOARD, "index.html"), "utf8").includes("css/status.css\" data-inline"));
  });
});
