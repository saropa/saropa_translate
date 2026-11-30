/*
 * The shared WS08 pages inside the webview host (WS13 tasks 2, 3, 4 and 7), run in a fake DOM with
 * the real media/webviewTransport.js and the real Bridge.
 */
import * as assert from "node:assert/strict";
import { describe, it } from "node:test";

import { Bridge } from "../../src/bridge";
import { FileBackend } from "../../src/fallback";
import { FakeElement, settle } from "./fakeDom";
import { MockLiveBackend, PageHarness, bundle, data, pageCatalog, text } from "./helpers";

const S = pageCatalog();
/** Every route the navigation lists, plus one project and one language page. */
const ROUTES = ["overview", "findings", "levels", "keyscan", "models", "config", "jobs", "pc", "setup"];

async function staticPages(): Promise<PageHarness> {
  const backend = new FileBackend(bundle("static"), data, () => pageCatalog());
  const h = new PageHarness(new Bridge(backend));
  await h.boot();
  return h;
}

async function livePages(backend = new MockLiveBackend()): Promise<{ h: PageHarness; backend: MockLiveBackend }> {
  const h = new PageHarness(new Bridge(backend));
  await h.boot();
  return { h, backend };
}

describe("read-only fallback renders every reporting page (task 3)", () => {
  for (const route of ROUTES.concat(["project/app_one", "language/de"])) {
    it(`renders ${route} without an error state or a missing string`, async () => {
      const h = await staticPages();
      const main = await h.go(route);
      assert.ok(main.children.length > 0, "page rendered nothing");
      assert.equal(main.findAll((el) => el.getAttribute("role") === "alert").length, 0, text(main));
      assert.ok(!text(main).includes(S["state.load_failed"]), text(main));
      assert.deepEqual(h.win.warnings, []);
    });
  }

  it("shows no action button on any page and sends no action", async () => {
    const h = await staticPages();
    const actionLabels = [S["action.save"], S["setup.show_preview"], S["keyscan.preview_remove"], S["keys.action.delete"]];
    for (const route of ROUTES) {
      const main = await h.go(route);
      for (const label of actionLabels) {
        assert.equal(h.buttons(main, label).length, 0, `${route} offers ${label}`);
      }
    }
    assert.deepEqual(h.acts(), []);
  });

  it("marks the shell as static", async () => {
    const h = await staticPages();
    assert.ok(text(h.win.document.body).includes(S["mode.static"]));
  });
});

describe("project filters default to the window's project", () => {
  /** The value the Project filter on a route starts with. */
  async function selected(route: string, project: string): Promise<boolean> {
    const h = await staticPages();
    h.win.emit("message", { type: "project", name: project });
    const main = await h.go(route);
    return main.findAll((el) => el.tagName === "option" && el.textContent === project)
      .some((el) => el.getAttribute("selected") !== null);
  }

  it("selects the current project on the findings page", async () => {
    assert.ok(await selected("findings", "app_one"));
  });
});

describe("live pages through the bridge (tasks 2 and 4)", () => {
  it("renders every page live", async () => {
    const { h } = await livePages();
    for (const route of ROUTES) {
      const main = await h.go(route);
      assert.equal(main.findAll((el) => el.getAttribute("role") === "alert").length, 0, `${route}: ${text(main)}`);
    }
    assert.ok(text(h.win.document.body).includes(S["mode.live"]));
  });
});

/** The element after a heading with this text (the section a page built for it). */
function sectionTitled(root: FakeElement, title: string) {
  const found = root.findAll((el) => el.tagName === "section" && el.children[0] !== undefined
    && (el.children[0] as FakeElement).textContent === title);
  assert.ok(found.length, `no section ${title}`);
  return found[0];
}

describe("configuration actions (task 4)", () => {
  it("a shared settings save sends one settings.change and shows its outcome", async () => {
    const { h, backend } = await livePages();
    const main = await h.go("config");
    const save = h.buttons(main, S["action.save"]);
    assert.ok(save.length > 2, "editable sections offer Save");
    // A shared settings section: one JSON editor and one Save.
    const shared = main.findAll((el) => el.tagName === "section" && h.buttons(el, S["action.save"]).length === 1
      && el.findAll((x) => x.tagName === "textarea").length === 1)[0];
    h.buttons(shared, S["action.save"])[0].click();
    await settle();
    assert.equal(backend.actions.length, 1);
    assert.equal(backend.actions[0].kind, "settings.change");
    assert.equal((backend.actions[0].request as { scope: string }).scope, "shared");
    assert.ok(text(shared).includes(S["settings.result.applied"]), text(shared));
  });

  it("a non-editable project shows the reason and offers no Save", async () => {
    const { h } = await livePages();
    const main = await h.go("config");
    const blocks = main.findAll((el) => el.className === "project-block");
    const web = blocks.find((b) => (b.children[0] as FakeElement).textContent === "web_two")!;
    const app = blocks.find((b) => (b.children[0] as FakeElement).textContent === "app_one")!;
    assert.equal(h.buttons(web, S["action.save"]).length, 0);
    assert.ok(text(web).includes(S["config.read_only"]));
    assert.ok(h.buttons(app, S["action.save"]).length > 0, "the editable project keeps its Save buttons");
  });

  it("a key value goes out once, is cleared, and never comes back in an answer", async () => {
    const { h, backend } = await livePages();
    const main = await h.go("config");
    const keys = sectionTitled(main, S["keys.title"]);
    h.buttons(keys, S["keys.action.replace"])[0].click();
    const input = keys.findAll((el) => el.tagName === "input" && el.getAttribute("type") === "password")[0];
    input.value = "fake-key-123";
    h.buttons(keys, S["action.save"])[0].click();
    await settle();
    assert.equal(input.value, "", "the field is cleared at once");
    assert.deepEqual(backend.actions.map((a) => a.kind), ["keys.set"]);
    assert.ok(!JSON.stringify(h.answers).includes("must-never-come-back"), "the bridge drops value from answers");
    assert.ok(!JSON.stringify(h.answers).includes("fake-key-123"));
  });

  it("deleting a key needs the second click", async () => {
    const { h, backend } = await livePages();
    const main = await h.go("config");
    const keys = sectionTitled(main, S["keys.title"]);
    h.buttons(keys, S["keys.action.delete"])[0].click();
    await settle();
    assert.equal(backend.actions.length, 0, "the first click only asks");
    const confirm = h.buttons(keys, S["keys.action.delete"]);
    confirm[confirm.length - 1].click();
    await settle();
    assert.deepEqual(backend.actions.map((a) => a.kind), ["keys.delete"]);
  });

  it("a level action sends the preview, then the apply only after the confirming click", async () => {
    const { h, backend } = await livePages();
    const main = await h.go("levels");
    h.buttons(main, S["action.queue"])[0].click();
    await settle();
    assert.deepEqual(backend.actions.map((a) => a.kind), ["levels.preview"]);
    const confirm = main.findAll((el) => el.tagName === "button" && el.className.includes("btn-primary"))[0];
    confirm.click();
    await settle();
    assert.deepEqual(backend.actions.map((a) => a.kind), ["levels.preview", "levels.apply"]);
  });
});

describe("language picker, setup and key scan in the webview (task 7)", () => {
  it("the language picker saves the chosen targets as one settings.change", async () => {
    const { h, backend } = await livePages();
    const main = await h.go("config");
    const targets = sectionTitled(main, S["languages.targets"]);
    const box = targets.findAll((el) => el.tagName === "input" && el.getAttribute("type") === "checkbox")[0];
    box.checked = !box.checked;
    box.dispatch("change");
    assert.equal(backend.actions.length, 0, "ticking a box sends nothing");
    h.buttons(targets, S["action.save"])[0].click();
    await settle();
    assert.equal(backend.actions.length, 1);
    assert.equal((backend.actions[0].request as { path: string }).path, "shared.languages");
  });

  it("setup: no message before the confirming click, then exactly one setup.apply", async () => {
    const { h, backend } = await livePages();
    const main = await h.go("setup");
    const before = h.posted.length;
    const preview = h.buttons(main, S["setup.show_preview"]);
    assert.ok(preview.length >= 1, "fixable items offer a preview");
    preview[0].click();
    await settle();
    assert.equal(h.posted.length, before, "showing the preview sends nothing");
    assert.ok(text(main).includes(S["setup.would_change"]));
    h.buttons(main, S["setup.apply"])[0].click();
    await settle();
    assert.deepEqual(backend.actions, [{ kind: "setup.apply", item_id: backend.actions[0].item_id, confirmed_by: "click" }]);
    assert.ok(text(main).includes("Created."));
  });

  it("setup: cancel after the preview sends nothing", async () => {
    const { h, backend } = await livePages();
    const main = await h.go("setup");
    h.buttons(main, S["setup.show_preview"])[0].click();
    h.buttons(main, S["action.cancel"])[0].click();
    await settle();
    assert.equal(backend.actions.length, 0);
    assert.ok(text(main).includes(S["action.cancelled"]));
  });

  it("key scan: the removal is sent only after its preview and the Remove click", async () => {
    const { h, backend } = await livePages();
    const main = await h.go("keyscan");
    const box = main.findAll((el) => el.tagName === "input" && el.getAttribute("type") === "checkbox")[0];
    assert.ok(box, "unused keys have tick boxes on live pages");
    box.checked = true;
    box.dispatch("change");
    h.buttons(main, S["keyscan.preview_remove"])[0].click();
    await settle();
    assert.deepEqual(backend.actions.map((a) => a.kind), ["keyscan.preview_remove"]);
    assert.ok(text(main).includes("remove a.b from fr.json"));
    h.buttons(main, S["keyscan.remove"])[0].click();
    await settle();
    assert.deepEqual(backend.actions.map((a) => a.kind), ["keyscan.preview_remove", "keyscan.remove"]);
    assert.deepEqual(backend.actions[1].keys, backend.actions[0].keys);
  });
});

describe("agent requests on the Jobs page (WS25, level ask)", () => {
  const proposal = {
    request_id: "req-1", created_at: "2026-11-30T10:00:00Z", tool: "set_value", project: "app_one",
    client: "Claude Code", arguments: { key: "greeting", locale: "de", value: "Hallo <b>Welt</b>" },
  };

  it("lists a waiting request with its full value and sends Approve only on the click", async () => {
    const backend = new MockLiveBackend();
    backend.answers["proposals.list"] = { proposals: [proposal] };
    backend.answers["proposals.approve"] = { state: "done" };
    const { h } = await livePages(backend);
    const main = await h.go("jobs");
    const card = sectionTitled(main, S["proposals.title"]);
    assert.ok(text(card).includes("Set greeting [de] in app_one"), text(card));
    assert.ok(text(card).includes("New value: Hallo <b>Welt</b>"), "the value is shown as text, in full");
    assert.ok(text(card).includes("Proposed by Claude Code"));
    assert.ok(!backend.actions.some((a) => a.kind === "proposals.approve"), "nothing is approved before the click");
    h.buttons(card, S["proposals.approve"])[0].click();
    await settle();
    const sent = backend.actions.filter((a) => a.kind === "proposals.approve");
    assert.equal(sent.length, 1);
    assert.equal(sent[0].request_id, "req-1");
    assert.ok(text(card).includes(S["proposals.state.done"]));
    assert.equal(h.buttons(card, S["proposals.approve"]).length, 0, "a decided request has no buttons left");
  });

  it("Reject sends the reject action and says nothing changed", async () => {
    const backend = new MockLiveBackend();
    backend.answers["proposals.list"] = { proposals: [proposal] };
    backend.answers["proposals.reject"] = { state: "rejected" };
    const { h } = await livePages(backend);
    const card = sectionTitled(await h.go("jobs"), S["proposals.title"]);
    h.buttons(card, S["proposals.reject"])[0].click();
    await settle();
    assert.deepEqual(backend.actions.filter((a) => a.kind.startsWith("proposals.")).map((a) => a.kind),
      ["proposals.list", "proposals.reject"]);
    assert.ok(text(card).includes(S["proposals.state.rejected"]));
  });

  it("with no requests the card says so, and a static report has no card", async () => {
    const { h } = await livePages();
    assert.ok(text(sectionTitled(await h.go("jobs"), S["proposals.title"])).includes(S["proposals.none"]));
    const still = await staticPages();
    assert.ok(!text(await still.go("jobs")).includes(S["proposals.title"]));
  });
});
