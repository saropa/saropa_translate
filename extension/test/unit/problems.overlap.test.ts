/**
 * Problems rows for a Flutter plural overlap (icu.selector_overlap): the row opens the language file at
 * the key's line first, because the fix is a hand edit there and the owner asked for the exact place.
 */
import * as assert from "node:assert/strict";
import { describe, it } from "node:test";

import { ProjectCheck } from "../../src/checks/types";
import { buildRows } from "../../src/screens/tabs/problemsModel";

/** A one-problem check document with the given check ids, line and code places. */
function check(checks: string[], line: number | null): ProjectCheck {
  const problem = {
    id: "p-1", kind: "plural_broken", severity: "broken", checks, resource: "lib/l10n/app_bn.arb", key: "k",
    locale: "bn", english: "{n, plural, other{x}}", value: "{n, plural, =1{a} one{b} other{c}}", detail: "",
    known: false, found_by: [], where: [{ file: "lib/a.dart", line: 3 }], file: "lib/l10n/app_bn.arb", line,
  };
  return { state: "ok", problems: [problem] } as unknown as ProjectCheck;
}

/** The labels and actions of the only row. */
function row(checks: string[], line: number | null) {
  const [r] = buildRows(check(checks, line), null, (file, at) => `${file}@${at}`, false);
  return { labels: r.where.map((w) => w.label), actions: r.actions };
}

describe("problem rows: plural overlap location", () => {
  it("opens the language file line before the code", () => {
    const got = row(["icu.selector_overlap"], 25072);
    assert.deepEqual(got.labels, ["lib/l10n/app_bn.arb:25072", "lib/a.dart:3"]);
    assert.ok(got.actions.includes("where"));
  });

  it("keeps only the code places for other checks or an unknown line", () => {
    assert.deepEqual(row(["icu.categories"], 25072).labels, ["lib/a.dart:3"]);
    assert.deepEqual(row(["icu.selector_overlap"], null).labels, ["lib/a.dart:3"]);
  });
});
