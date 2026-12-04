/*
 * The optional Get Started walkthrough (plan choice C4): five steps in job order, one action each,
 * reachable from the Setup menu (UI plan 4.1) and never opening by itself. Only repository files are read.
 */
import * as assert from "node:assert/strict";
import * as fs from "fs";
import * as path from "path";
import { describe, it } from "node:test";

import { TAB_IDS, TabId } from "../../src/screens/protocol";
import { GET_STARTED_CONTEXT, OVERFLOW_ACTIONS, WALKTHROUGH_ID, openedContext } from "../../src/sidebarModel";
import { EXTENSION } from "./helpers";

/** One manifest step; only the fields the checks read. */
interface Step { id: string; description: string; media: { markdown: string }; completionEvents: string[] }

const read = (name: string): string => fs.readFileSync(path.join(EXTENSION, name), "utf8");
const MANIFEST = JSON.parse(read("package.json"));
const NLS: Record<string, string> = JSON.parse(read("package.nls.json"));
/** The text behind a %key% manifest value. */
const nls = (value: string): string => NLS[value.slice(1, -1)];
const WALKTHROUGHS = MANIFEST.contributes.walkthroughs;
const STEPS: Step[] = WALKTHROUGHS[0].steps;

describe("Get Started walkthrough", () => {
  it("there is one, with five steps, hidden until the menu item sets its key", () => {
    assert.equal(WALKTHROUGHS.length, 1);
    assert.equal(WALKTHROUGHS[0].id, WALKTHROUGH_ID);
    assert.equal(WALKTHROUGHS[0].when, GET_STARTED_CONTEXT);
    assert.equal(STEPS.length, 5);
  });

  it("the Setup menu ends with it, no other menu has it, and nothing else opens it", () => {
    assert.equal(OVERFLOW_ACTIONS.setup[OVERFLOW_ACTIONS.setup.length - 1], "getStarted");
    assert.ok(!OVERFLOW_ACTIONS.run.includes("getStarted") && !OVERFLOW_ACTIONS.audit.includes("getStarted"));
    const source = read(path.join("src", "extension.ts"));
    // One call of the VS Code command, and getStarted is reached only through its registered command.
    assert.equal(source.match(/"workbench\.action\.openWalkthrough"/g)?.length, 1);
    assert.equal(source.match(/this\.getStarted\(\)/g)?.length, 1);
    assert.ok(source.includes('register("saropaTranslate.getStarted", () => this.getStarted())'));
  });

  it("the steps follow the job: engine, languages, compare models (optional), translate, review", () => {
    // Languages are chosen on Overview until Setup > Languages exists, so that step opens Overview.
    assert.deepEqual(STEPS.map((s) => s.id), ["engines", "overview", "benchmark", "translate", "review"]);
    assert.match(nls(MANIFEST.contributes.walkthroughs[0].steps[2].title), /\(optional\)$/);
  });

  it("each step has one button that opens a real tab and is ticked by opening that tab", () => {
    for (const step of STEPS) {
      const links = [...nls(step.description).matchAll(/\]\(command:([^)]+)\)/g)].map((m) => m[1]);
      assert.equal(links.length, 1, step.id);
      const [command, query] = links[0].split("?");
      assert.equal(command, "saropaTranslate.openScreen");
      const [tab] = JSON.parse(decodeURIComponent(query)) as [TabId];
      assert.ok(TAB_IDS.includes(tab), tab);
      assert.deepEqual(step.completionEvents, [`onContext:${openedContext(tab)}`]);
    }
  });

  it("each page is a file named through package.nls, so a translation can point elsewhere", () => {
    for (const step of STEPS) {
      assert.match(step.media.markdown, /^%.+%$/);
      const page = read(nls(step.media.markdown));
      assert.match(page, /^# \w+/);
      assert.doesNotMatch(page, /\b(I|me|my|we|our|us|audit|locale|ETA|minutes?)\b/i);
    }
  });
});
