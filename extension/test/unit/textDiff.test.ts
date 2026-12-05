/*
 * Word-level differences between a held card's two texts (src/screens/tabs/textDiff.ts): the ranges the Problems card
 * marks on the text in the file and on the held answer. Checks every script shape the hub translates into (spaces,
 * none, combining marks, surrogate pairs, right-to-left, ICU braces), the bounded cost and the regex fallback.
 */
import * as assert from "node:assert/strict";
import { describe, it } from "node:test";

import { HeldText } from "../../src/checks/kinds/flutter";
import { HOLD_SINGULAR_KEPT, buildHeldRows } from "../../src/screens/tabs/problemsModel";
import { MAX_CELLS, MAX_CHARS, Range, TextDiff, textDiff, tokens } from "../../src/screens/tabs/textDiff";

/** The text with each marked range in [brackets], so an expectation reads as the card would show it. */
function show(text: string, ranges: Range[]): string {
  let out = "";
  let at = 0;
  for (const [start, end] of ranges) {
    out += text.slice(at, start) + "[" + text.slice(start, end) + "]";
    at = end;
  }
  return out + text.slice(at);
}

/** Both sides shown with their marks; fails the test when there is no diff. */
function both(before: string, after: string, locale?: string): [string, string] {
  const d = textDiff(before, after, locale) as TextDiff;
  assert.ok(d, "expected a diff");
  return [show(before, d.before), show(after, d.after)];
}

/** True when every range edge in text falls on a grapheme boundary (never inside a surrogate pair or mark run). */
function onGraphemes(text: string, ranges: Range[]): boolean {
  const edges = new Set<number>([text.length]);
  for (const g of new Intl.Segmenter(undefined, { granularity: "grapheme" }).segment(text)) {
    edges.add(g.index);
  }
  return ranges.every(([s, e]) => edges.has(s) && edges.has(e) && s < e);
}

/** Runs fn with Intl.Segmenter removed, as on an old runtime, then puts it back. */
function withoutSegmenter(fn: () => void): void {
  const intl = Intl as unknown as Record<string, unknown>;
  const saved = intl.Segmenter;
  intl.Segmenter = undefined;
  try {
    fn();
  } finally {
    intl.Segmenter = saved;
  }
}

describe("textDiff: marked ranges", () => {
  it("equal texts give nothing to mark", () => {
    assert.equal(textDiff("same", "same", "en"), null);
    assert.equal(textDiff("", "", "en"), null);
  });

  it("marks only the changed word on each side", () => {
    assert.deepEqual(both("one red file", "one blue file", "en"), ["one [red] file", "one [blue] file"]);
  });

  it("an added or removed word is marked only on the side that has it", () => {
    const [before, after] = both("two files", "two big files", "en");
    assert.equal(before, "two files");
    assert.equal(after, "two [big ]files");
  });

  it("joins changed words parted only by a space into one mark", () => {
    assert.deepEqual(both("a b c d", "a x y d", "en"), ["a [b c] d", "a [x y] d"]);
  });

  it("ICU braces are their own pieces, so only the changed words inside a plural are marked", () => {
    // The held one-form answer against the kept text (problems.screen.test.ts heldModel, Bengali).
    const kept = "{n, plural, one{একটি ফাইল} other{{n}টি ফাইল}}";
    const answer = "{n, plural, one{{n}টি ফাইল} other{{n}টি ফাইল}}";
    const d = textDiff(kept, answer, "bn") as TextDiff;
    assert.ok(d);
    // The "other" branch and the braces around both branches are the same on both sides.
    assert.ok(show(answer, d.after).endsWith("other{{n}টি ফাইল}}"));
    assert.ok(show(kept, d.before).endsWith("other{{n}টি ফাইল}}"));
    assert.ok(show(kept, d.before).includes("[একটি]"));
    assert.ok(onGraphemes(kept, d.before) && onGraphemes(answer, d.after));
  });

  it("scripts without spaces are cut at word breaks, never at a whole-sentence run", () => {
    // Thai and Chinese use dictionary breaks; the shared words stay unmarked.
    const thai = textDiff("ไฟล์หนึ่งไฟล์", "ไฟล์สองไฟล์", "th") as TextDiff;
    assert.ok(thai);
    assert.ok(thai.before.length >= 1 && thai.before[0][0] > 0, "the leading shared word is not marked");
    const zh = textDiff("我有一个文件", "我有两个文件", "zh_Hans") as TextDiff;
    assert.ok(zh);
    assert.ok(zh.before[0][0] > 0, "the leading shared word is not marked");
  });

  it("never splits a letter from its combining marks or a surrogate pair", () => {
    const cases: [string, string, string][] = [
      ["café ouvert", "café fermé", "fr"],
      ["फ़ाइल खुली", "फ़ाइलें खुली", "hi"],
      ["files 👍🏽 ok", "files 👨‍👩‍👧 ok", "en"],
      ["𠜎𠜱 x", "𠝹𠜱 x", "zh"],
    ];
    for (const [a, b, locale] of cases) {
      const d = textDiff(a, b, locale) as TextDiff;
      assert.ok(d, a);
      assert.ok(onGraphemes(a, d.before) && onGraphemes(b, d.after), a);
    }
  });

  it("right-to-left texts keep their logical order: ranges are positions in the stored text", () => {
    assert.deepEqual(both("ملف واحد", "ملفان اثنان", "ar"), ["[ملف واحد]", "[ملفان اثنان]"]);
    assert.deepEqual(both("{n} קבצים חדשים", "{n} קבצים ישנים", "he"), ["{n} קבצים [חדשים]", "{n} קבצים [ישנים]"]);
  });

  it("a tag the runtime rejects or writes with '_' still compares", () => {
    assert.deepEqual(both("a b", "a c", "pt_BR"), ["a [b]", "a [c]"]);
    assert.deepEqual(both("a b", "a c", "not a tag!!"), ["a [b]", "a [c]"]);
    assert.deepEqual(both("a b", "a c", null as unknown as string), ["a [b]", "a [c]"]);
  });

  it("bounded cost: an over-long text or changed middle gives null (the card shows both plainly)", () => {
    assert.equal(textDiff("x".repeat(MAX_CHARS + 1), "y", "en"), null);
    // Two texts of distinct words with no shared start or end: the changed middle is words x words.
    const side = Math.ceil(Math.sqrt(MAX_CELLS)) + 2;
    const words = (p: string) => Array.from({ length: side }, (_, i) => p + i).join(" ");
    const a = words("a");
    const b = words("b");
    assert.ok(a.length <= MAX_CHARS && b.length <= MAX_CHARS, "the fixture stays under the length limit");
    assert.equal(textDiff(a, b, "en"), null);
    // The same long texts with one word changed skip their equal start and end, so they still compare.
    const c = a.replace("a5 ", "zz ");
    assert.deepEqual(textDiff(a, c, "en")!.after.length, 1);
  });

  it("without Intl.Segmenter the regex fallback still covers the text and keeps graphemes whole", () => {
    withoutSegmenter(() => {
      const text = "́x café 👨‍👩‍👧 {n}";
      assert.equal(tokens(text, "fr").join(""), text);
      const d = textDiff("café ouvert 👍🏽", "café fermé 👍🏽", "fr") as TextDiff;
      assert.deepEqual(show("café fermé 👍🏽", d.after), "café [fermé] 👍🏽");
    });
  });

  it("the pieces always rebuild the text exactly, so offsets match the stored text", () => {
    for (const text of ["", "a", "  two  spaces ", "{n, plural, one{x} other{y}}", "ไฟล์หนึ่ง", "مرحبا {name}"]) {
      assert.equal(tokens(text, "en").join(""), text);
    }
  });
});

describe("textDiff: the held row model", () => {
  /** A one-form held row whose answer differs from the file's text in its "one" branch. */
  const BASE: HeldText = { resource: "lib/l10n/app_de.arb", key: "filesCount", locale: "de", model: "qwen3.5:9b",
    english: "{n, plural, =1{1 file} other{{n} files}}", file: "lib/l10n/app_de.arb", line: 3, why: HOLD_SINGULAR_KEPT,
    draft: "{n, plural, one{{n} Dateien} other{{n} Dateien}}", current: "{n, plural, one{eine Datei} other{{n} Dateien}}",
    acceptable: true, acceptableReason: null, kept: true, answerHash: "sha256:" + "a".repeat(64), currentHash: "sha256:" + "b".repeat(64) };
  // The place maker, as problems.held.test.ts builds it: a plain reference string.
  const ref = (file: string, line?: number) => `${file}#${line ?? ""}`;

  it("a card offering Accept as Is carries the marks of both texts", () => {
    const [row] = buildHeldRows([BASE], ref, false);
    assert.ok(row.heldMarks);
    assert.equal(show(BASE.current!, row.heldMarks!.before), "{n, plural, one{[eine Datei]} other{{n} Dateien}}");
    assert.equal(show(BASE.draft!, row.heldMarks!.after), "{n, plural, one{[{n} Dateien]} other{{n} Dateien}}");
  });

  it("a blocked card (both texts still shown) carries marks; a fixed-number card or equal texts carry none", () => {
    const [blocked] = buildHeldRows([{ ...BASE, acceptable: false, acceptableReason: "text_changed" }], ref, false);
    assert.ok(blocked.heldBlocked && blocked.heldMarks);
    const [fixed] = buildHeldRows([{ ...BASE, why: "plural_number_outside" }], ref, false);
    assert.equal("heldMarks" in fixed, false);
    const [same] = buildHeldRows([{ ...BASE, current: BASE.draft }], ref, false);
    assert.equal("heldMarks" in same, false);
    const [noText] = buildHeldRows([{ ...BASE, current: null }], ref, false);
    assert.equal("heldMarks" in noText, false);
  });
});
