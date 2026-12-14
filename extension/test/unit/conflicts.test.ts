/*
 * Resolve Conflict (owner bug report, contacts' app_bn.arb left with git conflict markers): these pin the command line,
 * the document reader, the result sentence, the broken-file cards (a conflict gets its token only when the fix can run,
 * invalid JSON has no button and says so) and that the click is refused, with Allow Changes beside the line, while the
 * project's changes are not allowed.
 */
import * as assert from "node:assert/strict";
import { describe, it } from "node:test";

import { BrokenFile } from "../../src/checks/types";
import {
  RESOLVE_CONFLICT_KEY_PREFIX, brokenCard, brokenFilesView, isResolveConflict, resolveConflict, resolveConflictArgs, resolveConflictDoc,
  resolveConflictFile, resolveConflictKey, resolveConflictLocale, resolvedLine, resolveUndoText,
} from "../../src/screens/conflicts";
import { t } from "./helpers";

const FILE = "lib/l10n/app_bn.arb";

/** One conflicted file as project-check.v1 carries it, with a preview that leaves two texts for a person. */
function conflicted(extra: Partial<BrokenFile> = {}): BrokenFile {
  return { resource: "app", path: FILE, locale: "bn", kind: "conflict", line: 26724, column: null, blocks: 3, detail: "d",
    resolve: { blocks: 3, decided: 5, needs_person_count: 2, truncated: false, refused: null,
      needs_person: [{ key: "a", reason: "tie", chosen: "ours", ours: "x", theirs: "y", english: "E", line: 26724 },
        { key: "b", reason: "neither", chosen: "ours", ours: "p", theirs: "q", english: "F", line: 26880 }] }, ...extra };
}

describe("Resolve Conflict: command, document and words", () => {
  it("builds the command line and the one-click key of one file", () => {
    assert.deepEqual(resolveConflictArgs("contacts", FILE), ["resolve_conflict", "contacts", "--file", FILE, "--apply", "--json"]);
    assert.equal(resolveConflictKey(FILE, "bn"), `${RESOLVE_CONFLICT_KEY_PREFIX}bn:${FILE}`);
    assert.equal(resolveConflictFile(resolveConflictKey("C:\\p\\a.arb", "bn")), "C:\\p\\a.arb");
    assert.equal(resolveConflictLocale(resolveConflictKey(FILE, "bn")), "bn");
    assert.equal(resolveConflictLocale(resolveConflictKey(FILE, null)), "");
    assert.equal(brokenCard(FILE), `broken:${FILE}`);
    assert.ok(isResolveConflict({ kind: "resolveConflict", file: FILE, locale: "bn" }));
    assert.ok(!isResolveConflict({ kind: "removeDuplicates", file: FILE }));
  });

  it("reads only a resolve-conflict.v1 document with its lists", () => {
    assert.equal(resolveConflictDoc({ schema: "duplicate-keys.v1" }), null);
    assert.equal(resolveConflictDoc({ schema: "resolve-conflict.v1", decided: [] }), null);
    const doc = resolveConflictDoc({ schema: "resolve-conflict.v1", file: FILE, locale: "bn", applied: true, written: true, blocks: 3,
      decided: [1, 2], needs_person: [1], refused: null, backup_run: "run-1" });
    assert.ok(doc);
    assert.equal(resolvedLine(t, doc!),
      `Resolved 3 conflicts in ${FILE}. 1 texts need a person to choose between the two versions. Next: finish or abort the git merge, then stage the file.`);
    assert.match(resolveUndoText(t).done, /conflict markers/);
  });
});

describe("Resolve Conflict: the broken-file cards", () => {
  const names = new Map([["bn", "Bengali"]]);
  const ref = (file: string, line?: number) => `ref:${file}:${line ?? ""}`;

  it("a conflict gets its preview, both versions of every undecided text and a one-click token", () => {
    const issued: { key: string; data: unknown }[] = [];
    const [card] = brokenFilesView([conflicted()], names, ref, (key, data) => { issued.push({ key, data }); return "tok"; });
    assert.equal(card.language, "Bengali");
    assert.equal(card.ref, `ref:${FILE}:26724`);
    assert.equal(card.token, "tok");
    assert.deepEqual(issued, [{ key: resolveConflictKey(FILE, "bn"), data: { kind: "resolveConflict", file: FILE, locale: "bn" } }]);
    assert.equal(card.needsPersonCount, 2);
    assert.deepEqual(card.needsPerson.map((p) => [p.key, p.ours, p.theirs]), [["a", "x", "y"], ["b", "p", "q"]]);
  });

  it("a refused preview has no button, its reason is shown", () => {
    const refused = conflicted({ resolve: { blocks: 0, decided: 0, needs_person_count: 0, needs_person: [], truncated: false,
      refused: "a conflict starts inside another one at line 9" } });
    const [card] = brokenFilesView([refused], names, ref, () => "tok");
    assert.equal(card.token, null);
    assert.match(card.refused || "", /starts inside another one/);
  });

  it("other invalid JSON has no button and keeps its line and column", () => {
    const [card] = brokenFilesView([{ ...conflicted(), kind: "invalid_json", line: 3, column: 7, blocks: 0, resolve: null }], names, ref, () => "tok");
    assert.equal(card.kind, "invalid_json");
    assert.equal(card.token, null);
    assert.deepEqual([card.line, card.column], [3, 7]);
  });

  it("a host without one-click tokens draws the sentence alone, and an older tool sends no list", () => {
    assert.equal(brokenFilesView([conflicted()], names, ref, undefined)[0].token, null);
    assert.deepEqual(brokenFilesView(undefined, names, ref, undefined), []);
  });
});

describe("Resolve Conflict: the click", () => {
  /** A context whose review check says the project's changes are not approved. */
  function notAllowed() {
    const calls: unknown[] = [];
    const ctx = { t, project: { folder: "D:/p" }, memory: {},
      check: (kind: string) => kind === "review"
        ? { ok: true, at: "x", data: { approval: { name: "p", approved: false }, exportFolder: "D:/p/export" } } : null,
      run: async (req: unknown) => { calls.push(req); return {}; }, requestCheck: () => undefined } as never;
    return { ctx, calls };
  }

  it("is refused without a run while changes are not allowed, and asks for Allow Changes beside the line", async () => {
    const { ctx, calls } = notAllowed();
    const result = await resolveConflict(ctx, { kind: "resolveConflict", file: FILE, locale: "bn" }, "p");
    assert.deepEqual(calls, []);
    assert.equal(result.run, null);
    assert.equal(result.approve, true);
    assert.match(result.line, /Allow Changes/);
  });
});
