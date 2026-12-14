/*
 * The store rating request (ratePrompt.ts), driven with fakes: when it shows, what it says, what each
 * answer stores, and the failure paths. The numbers in the test names are the acceptance criteria of
 * bugs/proposal_extension_rating_prompt.md.
 *
 * Isolation: nothing here starts a run, a model or a browser; the only files read are the manifest
 * and extension.ts.
 */
import * as assert from "node:assert/strict";
import * as fs from "fs";
import * as path from "path";
import { describe, it } from "node:test";

import { RATE_KEYS, RATE_URLS, RateDeps, RatePrompt } from "../../src/ratePrompt";
import { EXTENSION } from "./helpers";

const DONE = { phase: "done" };
/** The four buttons, in their required order. */
const BUTTONS = ["Rate on Marketplace", "Rate on Open VSX", "Not now", "Don’t ask again"];

/** Fakes that record everything. `answers` are handed to the notifications in order. */
function fakes(answers: (string | undefined)[] = [], stored = new Map<string, unknown>()) {
  const shown: { message: string; buttons: string[] }[] = [];
  const opened: string[] = [];
  const copied: string[] = [];
  const logged: string[] = [];
  const deps: RateDeps = {
    get: (key) => stored.get(key),
    update: async (key, value) => void stored.set(key, value),
    show: async (message, ...buttons) => {
      shown.push({ message, buttons });
      return answers.shift();
    },
    open: async (url) => {
      opened.push(url);
      return true;
    },
    copy: async (text) => void copied.push(text),
    log: (line) => void logged.push(line),
    // English with {name} placeholders filled, as vscode.l10n.t does without a bundle.
    t: (message, args) => message.replace(/\{(\w+)\}/g, (_, name) => String(args?.[name])),
  };
  return { deps, stored, shown, opened, copied, logged, prompt: new RatePrompt(deps) };
}

/** Feed `times` successful runs, one after the other. */
async function runs(prompt: RatePrompt, times: number): Promise<void> {
  for (let i = 0; i < times; i += 1) {
    await prompt.runChanged(DONE);
  }
}

describe("when the rating request shows", () => {
  it("1: not after the 1st successful run, after the 2nd", async () => {
    const f = fakes();
    await runs(f.prompt, 1);
    assert.equal(f.shown.length, 0);
    await runs(f.prompt, 1);
    assert.equal(f.shown.length, 1);
  });

  it("2: running, failed and stopped runs never count", async () => {
    const f = fakes();
    for (const phase of ["running", "failed", "stopped", "running", "failed", "stopped"]) {
      await f.prompt.runChanged({ phase });
    }
    assert.equal(f.shown.length, 0);
    assert.equal(f.stored.size, 0);
  });

  it("2: runs the screen started by itself never count", async () => {
    const f = fakes();
    for (let i = 0; i < 5; i += 1) {
      await f.prompt.runChanged({ phase: "done", auto: true });
    }
    assert.equal(f.shown.length, 0);
    assert.equal(f.stored.size, 0);
    // They also do not move a count already started.
    await runs(f.prompt, 1);
    await f.prompt.runChanged({ phase: "done", auto: true });
    assert.equal(f.stored.get(RATE_KEYS.useCount), 1);
    assert.equal(f.shown.length, 0);
  });

  it("2: the extension hands it runs from one place only, the run service's change handler", () => {
    // Activation, checks, screen opening and status polling cannot count if they never reach it.
    const source = fs.readFileSync(path.join(EXTENSION, "src", "extension.ts"), "utf8");
    assert.equal(source.match(/this\.rate\.\w+\(/g)?.length, 1);
    const handler = /private runChanged\(section: SectionId, run: RunState\): void \{[\s\S]*?\n {2}\}/.exec(source)![0];
    // The call runs inside safe(), so a failing prompt is logged and never breaks the run service's change handler.
    assert.ok(handler.includes('void safe("extension runChanged", () => this.rate.runChanged(run))'));
    // Before the early return, so a run whose screen is visible counts too.
    assert.ok(handler.indexOf("this.rate.runChanged") < handler.indexOf("return;"));
  });

  it("a damaged stored counter reads as 0", async () => {
    const f = fakes([], new Map<string, unknown>([[RATE_KEYS.useCount, "7"], [RATE_KEYS.deferred, Number.NaN]]));
    await runs(f.prompt, 1);
    assert.equal(f.shown.length, 0);
    assert.equal(f.stored.get(RATE_KEYS.useCount), 1);
    await runs(f.prompt, 1);
    assert.equal(f.shown.length, 1);
  });
});

describe("what the rating request says", () => {
  it("3 and 4: the message, its links and the four buttons", async () => {
    const f = fakes();
    await runs(f.prompt, 2);
    assert.equal(f.shown[0].message, "Finding Saropa Translate helpful? A quick rating or review helps other developers "
      + "find it, and it really motivates the people building it. Every one counts! If it could be more helpful, "
      + "please raise an issue report. "
      + "[View the store page](https://marketplace.visualstudio.com/items?itemName=saropa.saropa-translate) · "
      + "[Report an issue](https://github.com/saropa/saropa_translate/issues)");
    assert.deepEqual(f.shown[0].buttons, BUTTONS);
  });

  it("4: each rate button opens its review page", async () => {
    const pages: [string, string][] = [
      ["Rate on Marketplace",
        "https://marketplace.visualstudio.com/items?itemName=saropa.saropa-translate&ssr=false#review-details"],
      ["Rate on Open VSX", "https://open-vsx.org/extension/saropa/saropa-translate/reviews"],
    ];
    for (const [button, url] of pages) {
      const f = fakes([button]);
      await runs(f.prompt, 2);
      assert.deepEqual(f.opened, [url]);
    }
  });

  it("4: the addresses match the manifest", () => {
    const manifest = JSON.parse(fs.readFileSync(path.join(EXTENSION, "package.json"), "utf8"));
    const id = `${manifest.publisher}.${manifest.name}`;
    assert.ok(RATE_URLS.listing.endsWith(`itemName=${id}`));
    assert.ok(RATE_URLS.marketplaceReview.startsWith(`${RATE_URLS.listing}&`));
    assert.ok(RATE_URLS.openVsxReview.includes(`/extension/${manifest.publisher}/${manifest.name}/`));
    assert.equal(RATE_URLS.issues, `${manifest.repository.url.replace(/\.git$/, "")}/issues`);
  });
});

describe("answers", () => {
  it("5: Not now or closing brings it back exactly 10 successful runs later, repeatedly", async () => {
    const f = fakes(["Not now", undefined, "Not now"]);
    await runs(f.prompt, 2);
    // Several rounds: each is quiet for 9 runs and asks on the 10th.
    for (let round = 1; round <= 3; round += 1) {
      assert.equal(f.stored.get(RATE_KEYS.deferred), round);
      await runs(f.prompt, 9);
      assert.equal(f.shown.length, round);
      await runs(f.prompt, 1);
      assert.equal(f.shown.length, round + 1);
    }
    assert.deepEqual(f.opened, []);
  });

  it("6: a rate button or Don’t ask again ends it, also after a restart", async () => {
    for (const button of ["Rate on Marketplace", "Rate on Open VSX", "Don’t ask again"]) {
      const f = fakes([button]);
      await runs(f.prompt, 2);
      assert.equal(f.stored.get(RATE_KEYS.dismissed), true);
      assert.equal(f.opened.length, button === "Don’t ask again" ? 0 : 1);
      await runs(f.prompt, 30);
      assert.equal(f.shown.length, 1);
      assert.equal(f.stored.get(RATE_KEYS.useCount), 2);
      // A restart is a new object over the same stored values.
      const again = fakes([], f.stored);
      await runs(again.prompt, 30);
      assert.equal(again.shown.length, 0);
    }
  });

  it("6: the refusal is stored before the browser opens", async () => {
    const f = fakes(["Rate on Open VSX"]);
    let storedAtOpen: unknown;
    f.deps.open = async () => {
      storedAtOpen = f.stored.get(RATE_KEYS.dismissed);
      return true;
    };
    await runs(f.prompt, 2);
    assert.equal(storedAtOpen, true);
  });

  it("Not now writes nothing over a later answer from another window", async () => {
    const elsewhere: [string, unknown][] = [[RATE_KEYS.dismissed, true], [RATE_KEYS.deferred, 2]];
    for (const [key, value] of elsewhere) {
      const f = fakes();
      f.deps.show = async () => {
        // The other window writes while this notification waits.
        f.stored.set(key, value);
        f.stored.set(RATE_KEYS.useCount, 40);
        return "Not now";
      };
      await runs(f.prompt, 2);
      assert.equal(f.stored.get(RATE_KEYS.useCount), 40);
      assert.equal(f.stored.get(key), value);
    }
  });
});

describe("failures", () => {
  it("7: a browser that does not open, or throws, offers Copy link and confirms", async () => {
    const failures: RateDeps["open"][] = [async () => false, async () => { throw new Error("no browser"); }];
    for (const open of failures) {
      const f = fakes(["Rate on Open VSX", "Copy link"]);
      f.deps.open = open;
      await runs(f.prompt, 2);
      assert.deepEqual(f.shown.slice(1), [
        { message: "The review page could not be opened.", buttons: ["Copy link"] },
        { message: "Review link copied.", buttons: [] },
      ]);
      assert.deepEqual(f.copied, [RATE_URLS.openVsxReview]);
      assert.ok(f.logged[0].includes(RATE_URLS.openVsxReview));
    }
  });

  it("7: closing the failure message copies nothing", async () => {
    const f = fakes(["Rate on Marketplace", undefined]);
    f.deps.open = async () => false;
    await runs(f.prompt, 2);
    assert.deepEqual(f.copied, []);
    assert.equal(f.shown.length, 2);
  });

  it("a rating that cannot be stored is logged and the page still opens", async () => {
    for (const button of ["Rate on Marketplace", "Rate on Open VSX", "Don’t ask again"]) {
      const f = fakes([button]);
      const update = f.deps.update;
      // Only the final answer fails to store; the counting before it works.
      f.deps.update = async (key, value) => {
        if (key === RATE_KEYS.dismissed) {
          throw new Error("storage is full");
        }
        await update(key, value);
      };
      await runs(f.prompt, 2);
      assert.equal(f.opened.length, button === "Don’t ask again" ? 0 : 1);
      assert.equal(f.logged.length, 1);
      assert.ok(f.logged[0].includes("storage is full"));
    }
  });

  it("a link that cannot be copied is said, with the address", async () => {
    const f = fakes(["Rate on Open VSX", "Copy link"]);
    f.deps.open = async () => false;
    f.deps.copy = async () => { throw new Error("clipboard is locked"); };
    await runs(f.prompt, 2);
    // The failure replaces the confirmation: nothing claims the link was copied.
    assert.deepEqual(f.shown.slice(2), [{ message: `The link could not be copied: ${RATE_URLS.openVsxReview}`, buttons: [] }]);
    assert.ok(f.logged[1].includes("clipboard is locked"));
  });

  it("8: runs ending while the notification is open do not stack another", async () => {
    const f = fakes();
    let answer: (choice: string | undefined) => void = () => undefined;
    let notifications = 0;
    f.deps.show = () => {
      notifications += 1;
      return new Promise((resolve) => { answer = resolve; });
    };
    await runs(f.prompt, 1);
    const waiting = f.prompt.runChanged(DONE);
    await runs(f.prompt, 12);
    assert.equal(notifications, 1);
    // The ignored runs were not counted.
    assert.equal(f.stored.get(RATE_KEYS.useCount), 2);
    answer("Not now");
    await waiting;
    // Released afterwards: 10 more runs bring it back.
    await runs(f.prompt, 9);
    const next = f.prompt.runChanged(DONE);
    // The notification is reached after the count is stored, a few promise turns later.
    await new Promise((resolve) => setImmediate(resolve));
    assert.equal(notifications, 2);
    answer(undefined);
    await next;
  });

  it("9: an error is logged, never thrown, and does not stop later requests", async () => {
    const run = Object.freeze({ phase: "done", summary: "Finished." });
    const f = fakes();
    const update = f.deps.update;
    f.deps.update = async () => { throw new Error("storage is full"); };
    await f.prompt.runChanged(run);
    assert.ok(f.logged[0].includes("storage is full"));
    // A notification that throws at once, not through a rejected promise.
    f.deps.update = update;
    f.deps.show = () => { throw new Error("no window"); };
    await runs(f.prompt, 2);
    assert.ok(f.logged[1].includes("no window"));
    // The in-hand mark was released both times.
    await runs(f.prompt, 1);
    assert.equal(f.logged.length, 3);
    assert.deepEqual(run, { phase: "done", summary: "Finished." });
  });
});
