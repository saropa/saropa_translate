/*
 * Setup > Languages > Translation files: Format Files (`translate.py format_json <project> --json`, format-json.v1).
 * The controller (src/screens/tabs/formatFiles.ts through languages.ts) drives a fake tab context whose runs answer like
 * the tool's document, and the screen (dashboard/js/screens/tabs/languages.js) draws the view it builds in the fake DOM.
 *
 * Isolation (repo rule 2): fixtures only; no process starts, no file is written, no model runs.
 */
import * as assert from "node:assert/strict";
import { describe, it } from "node:test";

import { controller, languagesState } from "../../src/screens/tabs/languages";
import { verdictLine } from "../../src/screens/tabs/formatFiles";
import { Rec, fakeCtx, results, screen } from "./languagesHarness";

/** A Languages context whose run answers `format_json` with `doc` (or fails with no document when `doc` is null). */
function rig(doc: unknown | null) {
  const { ctx, rec } = fakeCtx(results());
  const runs: { args: string[]; writesProject?: boolean }[] = [];
  ctx.run = async (request) => {
    runs.push(request as never);
    return doc === null
      ? ({ ok: false, code: 2, reason: "exit", json: null, log: "f.log", summary: "The run did not finish", message: "The settings cannot be read." } as never)
      : ({ ok: true, code: 0, reason: "exit", log: null, summary: "Done.", json: doc } as never);
  };
  return { ctx, rec: rec as Rec, runs, view: () => languagesState(ctx).formatFiles! };
}

const DOC = { schema: "format-json.v1", project: "my_app", check_only: false, checked: 3, backup_run: "format-json-1", error: "", notes: [],
  refused: null, formatted: [{ file: "l10n/de.json", locale: "de" }],
  invalid: [{ file: "l10n/fr.json", locale: "fr", why: "not valid JSON at line 4: Expecting value", line: 4, kind: "" }] };

describe("languages: Format Files", () => {
  it("declares its control and anchors the op and its Undo to the translation files part", () => {
    assert.ok(controller.controls.some((c) => c.fn === "format_json" && c.label === "Format Files" && c.gate === "write"));
    assert.equal(controller.anchor!("formatFiles", null, {} as never), "files");
    assert.equal(controller.anchor!("oneClick", "undo:format", {} as never), "files");
  });

  it("runs the pass with a write declaration and says checked, formatted and failing, with Undo and Open File data", async () => {
    const r = rig(DOC);
    assert.equal(r.view().result, null);
    await controller.handle("formatFiles", null, r.ctx);
    assert.deepEqual(r.runs[0].args, ["format_json", "D:\\src\\my_app", "--json"]);
    assert.equal(r.runs[0].writesProject, true);
    const v = r.view();
    assert.equal(v.result!.line, "Checked 3 translation files. 1 file was formatted. 1 file fails the check and was left as it is.");
    assert.equal(v.result!.level, "problem");
    assert.equal(v.result!.invalid[0].ref, "ref:l10n/fr.json");
    assert.ok(v.result!.invalid[0].why.includes("line 4"));
    assert.ok(v.result!.next.includes("Format Files"));
    assert.ok(v.undo && v.undo.token);
  });

  it("a clean pass is ok with no next action; a pass that formatted nothing offers no Undo", async () => {
    const r = rig({ ...DOC, formatted: [], invalid: [], backup_run: null });
    await controller.handle("formatFiles", null, r.ctx);
    const v = r.view();
    assert.equal(v.result!.level, "ok");
    assert.equal(v.result!.next, "");
    assert.equal(v.undo, null);
    assert.ok(v.result!.line.includes("None needed formatting."));
  });

  it("a refused write says so with Allow Changes in the same result", async () => {
    const r = rig({ ...DOC, invalid: [], refused: "Changes to this project are not allowed.", formatted: [], backup_run: null });
    await controller.handle("formatFiles", null, r.ctx);
    assert.equal(r.view().result!.needsAllow, true);
    assert.equal(r.view().result!.level, "problem");
  });

  it("a run with no answer ends in the part with the reason, the log and the way to try again", async () => {
    const r = rig(null);
    await controller.handle("formatFiles", null, r.ctx);
    const v = r.view();
    assert.equal(v.result!.level, "problem");
    assert.ok(v.result!.line.includes("The settings cannot be read."));
    assert.equal(v.result!.logRef, "ref:f.log");
    assert.ok(v.result!.next.includes("try again"));
  });

  it("words the verdict for 0, 1 and many", () => {
    const t = (s: string, a?: Record<string, unknown>) => s.replace(/\{(\w+)\}/g, (_m, k) => String(a?.[k]));
    assert.equal(verdictLine(t, 5, 0, 0), "Checked 5 translation files. None needed formatting.");
    assert.equal(verdictLine(t, 5, 2, 2), "Checked 5 translation files. 2 files were formatted. 2 files fail the check and were left as they are.");
  });

  it("the screen draws one plain-verb button, then the verdict, Open File per failing file and the Undo line, with the fold open", async () => {
    const r = rig(DOC);
    await controller.handle("formatFiles", null, r.ctx);
    const s = screen(languagesState(r.ctx));
    const text = s.root.textContent;
    assert.ok(text.includes("Checked 3 translation files."));
    assert.ok(text.includes("l10n/fr.json (line 4)"));
    const labels = s.root.findAll((e) => e.tagName.toLowerCase() === "button").map((e) => e.textContent);
    assert.equal(labels.filter((l) => l === "Format Files").length, 1);
    assert.equal(labels.filter((l) => l === "Open File").length, 1);
    assert.ok(labels.includes("Undo"));
    // Said once: the verdict sentence is not repeated by a second element.
    assert.equal(text.split("Checked 3 translation files.").length - 1, 1);
  });
});
