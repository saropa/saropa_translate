/*
 * The density budget of every screen (owner ruling: the screens are far too information dense; docs/UI_STYLE_GUIDE.md
 * 5.3). fakeDom.ts calls checkDensity after every state a test draws, so each state any screen test knows, also the ones
 * with warnings and failures, is held to it: a change that adds a button or a section to a full screen fails at once.
 *
 * What counts is what a person sees on opening the screen, before any click of theirs. To add a control to a screen at
 * its limit, put it in the screen's menu (kit.tuck, kit.more) or a row's menu (kit.rowMenu), or take another one away. Never
 * raise a number here to make room.
 */
import * as fs from "fs";

import type { FakeElement } from "./fakeDom";

/** One screen's limits: controls, sections (headers that open and close) and controls on one list row. */
export interface Budget { controls: number; sections: number; row: number }

/** At most one blue button on any screen (docs/UI_STYLE_GUIDE.md 5.2). */
export const PRIMARY = 1;

/** Every screen's limits, set from the fullest state its tests draw after the density review (bugs/SCREEN_DENSITY_REVIEW.md). */
export const BUDGETS: Record<string, Budget> = {
  activity: { controls: 3, sections: 2, row: 4 },
  after: { controls: 4, sections: 2, row: 2 },
  // With no model in use yet, choosing one is the next step, so every model shows.
  benchmark: { controls: 8, sections: 6, row: 2 },
  engines: { controls: 5, sections: 1, row: 2 },
  finish: { controls: 8, sections: 3, row: 2 },
  helper: { controls: 4, sections: 2, row: 2 },
  issues: { controls: 4, sections: 3, row: 2 },
  languages: { controls: 7, sections: 3, row: 2 },
  logs: { controls: 3, sections: 1, row: 1 },
  problems: { controls: 8, sections: 3, row: 4 },
  projectSettings: { controls: 3, sections: 1, row: 3 },
  projects: { controls: 1, sections: 1, row: 4 },
  reports: { controls: 4, sections: 1, row: 2 },
  review: { controls: 4, sections: 2, row: 3 },
  settings: { controls: 3, sections: 1, row: 1 },
  // One section is kept free for the list of languages ready to ship.
  status: { controls: 7, sections: 3, row: 2 },
  translate: { controls: 9, sections: 3, row: 4 },
  translators: { controls: 1, sections: 1, row: 1 },
  website: { controls: 7, sections: 3, row: 1 },
};

/** No screen's own limit may pass these, so a limit is never raised to make room. */
export const CEILING: Budget = { controls: 9, sections: 6, row: 4 };

/** Answers to a person's own click (a question, a result with Undo, a run's line) come and go, so they are not counted. */
const PASSING = ["kit-confirm", "kit-undo", "pr-notice", "run-bar", "run-slot", "kit-failure"];

/** Buttons drawn only as entries of a menu (kit.tuck, kit.rowMenu): the menu's own button is what counts. */
const TUCKED = ["kit-overflow", "kit-tucked"];

/** List rows that are not list items: a list's group header, one language on For Translators. */
const ROWS = ["kit-group-head", "tr-group"];

/** The one More section of a tab. */
const MORE = ["kit-more"];

const tag = (n: FakeElement) => String(n.tagName).toLowerCase();

/** What one screen shows without a click. */
export function measure(panel: FakeElement): { controls: FakeElement[]; sections: FakeElement[]; rows: Map<FakeElement, FakeElement[]>; primaries: FakeElement[] } {
  const out = { controls: [] as FakeElement[], sections: [] as FakeElement[], rows: new Map<FakeElement, FakeElement[]>(), primaries: [] as FakeElement[] };
  /** Walk what is in view; row is the list row around the node, or null. */
  const walk = (node: FakeElement, row: FakeElement | null): void => {
    for (const child of node.children as unknown as FakeElement[]) {
      if (!child.tagName || child.hidden || PASSING.concat(TUCKED).some((c) => child.classList.contains(c))) { continue; }
      const k = tag(child);
      const section = k === "summary";
      // An inline link inside a sentence names a place, and Copy Path is the second half of its own button.
      const control = ["button", "a", "input", "select", "textarea"].includes(k)
        && !child.classList.contains("kit-pathlink") && !child.classList.contains("kit-copy-twin");
      if (section && !row) { out.sections.push(child); }
      if (control || section) {
        if (row) { out.rows.set(row, (out.rows.get(row) || []).concat(child)); } else { out.controls.push(child); }
      }
      // The blue look, as fakeDom.ts blueButtons tells it: .btn with none of the quiet kinds.
      if (k === "button" && child.classList.contains("btn") && (!row || child.classList.contains("btn-primary"))
        && !["btn-secondary", "btn-link", "btn-text-action"].some((c) => child.classList.contains(c))) { out.primaries.push(child); }
      // More is on the page only after the person chose a part in the screen's menu, or while its question or the next
      // step waits in it, so it is not first sight.
      if (MORE.some((c) => child.classList.contains(c))) { continue; }
      // A list item and a list's group header are rows, but not the open project on Status: it is the screen.
      const isRow = ROWS.some((c) => child.classList.contains(c)) || ["li", "tr"].includes(k) && !(child.classList.contains("status-row") && child.querySelectorAll("details")[0]?.hasAttribute("open"));
      const inner = isRow ? child : row;
      if (k === "details" && (inner || !child.hasAttribute("open"))) {
        // A closed section shows its header only; an open one in a row is that row's detail.
        const head = (child.children as unknown as FakeElement[]).filter((c) => c.tagName && tag(c) === "summary");
        head.forEach((h) => { if (!inner) { out.sections.push(h); } (inner ? out.rows.set(inner, (out.rows.get(inner) || []).concat(h)) : out.controls.push(h)); walk(h, inner); });
      } else { walk(child, inner); }
    }
  };
  walk(panel, null);
  return out;
}

/** What a control is called, for the failure's words. */
const nameOf = (n: FakeElement) => (n.textContent || n.getAttribute("aria-label") || n.getAttribute("type") || tag(n)).trim().slice(0, 40);

/** Throws, naming everything in view, when a screen shows more than its budget. A tab with no budget fails too. */
export function checkDensity(tab: string, panel: FakeElement): void {
  // A question waiting for its answer opened the section it was asked in, so the screen is not at first sight.
  if (panel.querySelectorAll(".kit-confirm").some((n) => !n.hidden)) { return; }
  // The model tools' own drawing code, mounted alone under the Engine tab's name by its tests; people see it inside Models.
  if (tab === "engines" && panel.querySelectorAll(".engines-models").length) { return; }
  // Some tests draw a part of a screen, or a made-up one, under the Issues tab's name.
  if (tab === "issues" && !panel.querySelectorAll(".is-tab").length) { return; }
  const seen = measure(panel);
  const worstRow = [...seen.rows.values()].sort((a, b) => b.length - a.length)[0] || [];
  if (process.env.DENSITY_LOG) {
    fs.appendFileSync(process.env.DENSITY_LOG, JSON.stringify([tab, seen.controls.length, seen.sections.length, worstRow.length,
      seen.primaries.length, seen.controls.map(nameOf), worstRow.map(nameOf)]) + "\n");
    return;
  }
  const limit = BUDGETS[tab];
  if (!limit) { throw new Error(`Screen density: ${tab} has no budget in densityBudget.ts. Give it one within CEILING.`); }
  const over = (what: string, got: FakeElement[], most: number) => {
    if (got.length > most) {
      throw new Error(`Screen density: ${tab} shows ${got.length} ${what} at first sight, its limit is ${most}. `
        + `Move one into the screen's menu (kit.tuck, kit.more) or a row's menu (kit.rowMenu), or take one away: ${got.map(nameOf).join(" | ")}`);
    }
  };
  over("blue buttons", seen.primaries, PRIMARY);
  over("controls", seen.controls, limit.controls);
  over("sections", seen.sections, limit.sections);
  over("controls on one list row", worstRow, limit.row);
}
