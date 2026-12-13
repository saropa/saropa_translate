/*
 * The status menu's behavior, driven as extension.ts drives it: fake quick pick, commands and
 * notifications, and the real bridge over a fake helper. No VS Code, no helper and no real job.
 */
import * as assert from "node:assert/strict";
import { describe, it } from "node:test";

import { Bridge } from "../../src/bridge";
import { MenuEntry, MenuHost, openStatusMenu } from "../../src/services/statusMenu";
import { Action, Backend, HubError, StatusDoc } from "../../src/types";
import { t } from "./helpers";

/** A status whose helper waits on queued job "a", ending the way *ends* says. */
function doc(ends: string): StatusDoc {
  const row = (job_id: string) => ({ job_id, project: "app_" + job_id, locales: ["de"], state: "queued", done: 0, failed: 0, total: 4 });
  return { schema: "jobs.v1", generated_at: "2026-12-03T12:00:00Z", jobs: [row("a"), row("b")], alerts: [],
    daemon: { state: "waiting", reason: "expired", reason_params: {}, current: null, model: null, vram_bytes: null,
      last_error: null, wait: { ends, reason: "expired", job_id: "a" } } };
}

/** One run of the menu: *picks* are the labels chosen at each quick pick in turn (undefined is Escape). */
async function menu(picks: (string | undefined)[], options: { last?: StatusDoc | null; now?: StatusDoc;
  translation?: boolean; refuse?: HubError } = {}) {
  const seen = { menus: [] as { items: MenuEntry[]; heading: string }[], ran: [] as string[], sent: [] as Action[],
    notes: [] as [string, string][], refreshed: 0 };
  let last: StatusDoc | null = options.last === undefined ? doc("cancel_job") : options.last;
  const backend: Backend = { live: true, load: async () => ({}), act: async (action) => {
    seen.sent.push(action);
    if (options.refuse) {
      throw options.refuse;
    }
    return {};
  } };
  const bridge = new Bridge(backend);
  const host: MenuHost = { t, translation: options.translation ?? true, toolBundled: () => true,
    lastStatus: () => last, barHeading: () => "Bar heading", stuckHeading: () => "This job cannot start.",
    quickPick: async (items, heading) => {
      seen.menus.push({ items, heading });
      const wanted = picks[seen.menus.length - 1];
      const found = items.find((i) => i.label === wanted);
      assert.ok(wanted === undefined || found, "no such entry: " + wanted);
      return found;
    },
    run: async (command) => { seen.ran.push(command); },
    readStatus: async () => options.now ?? doc("cancel_job"),
    remember: (read) => { last ??= read; },
    // As in the extension: without a last status there is no bridge.
    act: async (request) => (last ? bridge.handle({ type: "act", id: 0, request }) : null),
    notify: (severity, text) => { seen.notes.push([severity, text]); },
    refresh: () => { seen.refreshed++; } };
  await openStatusMenu(host);
  return seen;
}

describe("the status menu", () => {
  it("puts Cancel This Job first, names the job, and heads the menu with the stuck line", async () => {
    const seen = await menu([undefined]);
    const [first] = seen.menus[0].items;
    assert.deepEqual([first.label, first.description], ["Cancel This Job", "app_a (de)"]);
    assert.equal(seen.menus[0].heading, "This job cannot start.");
    assert.deepEqual([seen.ran, seen.sent, seen.notes], [[], [], []]);
  });

  it("has no such entry for another wait, without a helper, or in the reports-only build", async () => {
    for (const options of [{ last: doc("self") }, { last: null }, { translation: false }]) {
      const seen = await menu([undefined], options);
      assert.ok(!seen.menus[0].items.some((i) => i.label === "Cancel This Job"));
      assert.equal(seen.menus[0].heading, "Bar heading");
    }
  });

  it("runs an ordinary entry's command", async () => {
    // Activity plan surface 4: the job pickers are gone; the first entry opens Activity.
    const seen = await menu(["Open Activity"]);
    assert.deepEqual(seen.ran, ["saropaTranslate.showRunning"]);
    assert.deepEqual(seen.sent, []);
  });

  it("cancels only after the job is picked, then says so and refreshes", async () => {
    const left = await menu(["Cancel This Job", undefined]);
    assert.deepEqual(left.sent, []);
    assert.deepEqual(left.notes, [["info", "Cancelled; nothing changed."]]);
    const done = await menu(["Cancel This Job", "app_a (de)"]);
    assert.equal(done.menus[1].heading, "Choose a job");
    assert.equal(done.menus[1].items.length, 1);
    assert.deepEqual(done.sent, [{ kind: "jobs.cancel_stuck", job_id: "a" }]);
    assert.deepEqual(done.notes, [["info", "Canceled the job app_a (de)."]]);
    assert.equal(done.refreshed, 1);
  });

  it("sends nothing when the job can start again by the time of the pick", async () => {
    const seen = await menu(["Cancel This Job", "app_a (de)"], { now: doc("self") });
    assert.deepEqual(seen.sent, []);
    assert.equal(seen.refreshed, 1);
  });

  it("shows the helper's refusal of the conditional cancel", async () => {
    const refuse = new HubError("http-409", "refused", ["job a was not canceled"], 409);
    const seen = await menu(["Cancel This Job", "app_a (de)"], { refuse });
    assert.deepEqual(seen.notes, [["error", "The background helper refused this: job a was not canceled. Refresh status, then try again."]]);
  });
});
