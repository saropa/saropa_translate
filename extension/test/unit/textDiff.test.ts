/*
 * Word-level differences between a held card's two texts (src/screens/tabs/textDiff.ts): the ranges the Problems card
 * marks on the text in the file and on the held answer. Checks every script shape the hub translates into (spaces,
 * none, combining marks, surrogate pairs, right-to-left, ICU braces), the bounded cost and the regex fallback.
 */
import * as assert from "node:assert/strict";
import { describe, it } from "node:test";

import { HeldText } from "../../src/checks/kinds/flutter";
import { HOLD_SINGULAR_KEPT, buildHeldRows } from "../../src/screens/tabs/problemsModel";
import { FOLD_MIN, MAX_CELLS, MAX_CHARS, Range, TextDiff, foldRanges, textDiff, textDirection, tokens } from "../../src/screens/tabs/textDiff";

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
    // The mark holds the word, not the space after it (edges are trimmed).
    assert.equal(after, "two [big] files");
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
      ["files 👍🏽 ok", "files 👨\u200D👩\u200D👧 ok", "en"],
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
      const text = "́x café 👨\u200D👩\u200D👧 {n}";
      assert.equal(tokens(text, "fr").join(""), text);
      const d = textDiff("café ouvert 👍🏽", "café fermé 👍🏽", "fr") as TextDiff;
      assert.deepEqual(show("café fermé 👍🏽", d.after), "café [fermé] 👍🏽");
    });
  });

  it("a moved word stays unmarked: whitespace weighs nothing when choosing what both texts keep", () => {
    // Review fix: two shared spaces outweighed the shared word, so "Delete" was marked on both sides.
    assert.deepEqual(both("Delete the file", "Remove a b c Delete", "en"), ["Delete [the file]", "[Remove a b c] Delete"]);
  });

  it("a mark never starts or ends with a blank, except a changed line break alone", () => {
    const [before, after] = both("x Delete the file", "x Remove a b c Delete", "en");
    assert.equal(before, "x Delete [the file]");
    assert.equal(after, "x [Remove a b c] Delete");
    // A line break against a space is whitespace on both sides: it stays marked (the screen draws a return symbol).
    assert.deepEqual(textDiff("a\nb", "a b", "en"), { before: [[1, 2]], after: [[1, 2]] });
  });

  it("without Intl.Segmenter a skin-toned emoji, a flag and a subdivision flag each stay one piece", () => {
    // Review fix: the skin tone (Emoji_Modifier) and the second regional indicator were cut off on their own.
    withoutSegmenter(() => {
      const thumb = "\u{1F44D}\u{1F3FD}";
      const flags = "\u{1F1E9}\u{1F1EA}\u{1F1EB}\u{1F1F7}";
      const england = "\u{1F3F4}\u{E0067}\u{E0062}\u{E0065}\u{E006E}\u{E0067}\u{E007F}";
      const coder = "\u{1F469}\u{1F3FD}\u200D\u{1F4BB}";
      const pieces = tokens(`x ${thumb} ${flags} ${england} ${coder}`, "en");
      assert.deepEqual(pieces.filter((p) => p.trim()), ["x", thumb, "\u{1F1E9}\u{1F1EA}", "\u{1F1EB}\u{1F1F7}", england, coder]);
      const d = textDiff(`ok ${thumb}`, "ok \u{1F44D}\u{1F3FF}", "en") as TextDiff;
      assert.deepEqual(d.before, [[3, 3 + thumb.length]]);
    });
  });

  it("the source writes the zero-width joiner as an escape, never as the invisible character", () => {
    const source = require("fs").readFileSync(require("path").join(__dirname, "..", "..", "..", "src", "screens", "tabs", "textDiff.ts"), "utf8");
    assert.equal(source.includes("\u200D"), false);
    assert.ok(source.includes("\\u{200D}"));
  });

  it("the pieces always rebuild the text exactly, so offsets match the stored text", () => {
    for (const text of ["", "a", "  two  spaces ", "{n, plural, one{x} other{y}}", "ไฟล์หนึ่ง", "مرحبا {name}"]) {
      assert.equal(tokens(text, "en").join(""), text);
    }
  });
});

describe("textDirection: a held text's writing direction", () => {
  it("follows the language's script, with an explicit script winning and bad tags falling back to the base", () => {
    for (const tag of ["ar", "he", "fa", "ur", "ps", "yi", "dv", "ckb", "ku_Arab", "pa_Arab", "ar_EG", "ar!!"]) {
      assert.equal(textDirection(tag), "rtl", tag);
    }
    for (const tag of ["en", "bn", "ku", "zh_Hans", "pa", "tr", "", null, "!!"]) {
      assert.equal(textDirection(tag as string), "ltr", String(tag));
    }
  });
});

/** The text as "Show Changes Only" shows it: each folded stretch replaced by "~" (the screen draws a muted sign). */
function folded(text: string, folds: Range[]): string {
  let out = "";
  let at = 0;
  for (const [start, end] of folds) {
    out += text.slice(at, start) + "~";
    at = end;
  }
  return out + text.slice(at);
}

describe("foldRanges: what Show Changes Only folds", () => {
  const LONG = "this sentence is long enough to be worth folding away";

  it("folds long unchanged stretches, keeping three words beside each change", () => {
    const before = `{n, plural, one{${LONG} one file} other{${LONG} {n} files}}`;
    const after = `{n, plural, one{${LONG} {n} files} other{${LONG} {n} files}}`;
    const d = textDiff(before, after, "en") as TextDiff;
    const folds = foldRanges(after, d.after, "en");
    assert.equal(folded(after, folds), "~worth folding away {n} files} other{this sentence~");
    // The folds sit outside every mark, so a change is never hidden.
    for (const [fs, fe] of folds) {
      assert.ok(d.after.every(([ms, me]) => fe <= ms || fs >= me));
      assert.ok(fe - fs >= FOLD_MIN);
    }
  });

  it("a pure insertion or deletion folds both texts around the same place", () => {
    // Review fix: only the side with the mark folded; the other kept its whole text or folded away from the change.
    const before = `${LONG} ${LONG} end`;
    const after = `${LONG} inserted ${LONG} end`;
    const d = textDiff(before, after, "en") as TextDiff;
    assert.deepEqual(d.before, []);
    assert.deepEqual(d.beforeAt, [LONG.length + 1]);
    assert.equal("afterAt" in d, false);
    const shown = (text: string, marks: Range[], at?: number[]) => folded(text, foldRanges(text, marks, "en", at));
    assert.equal(shown(before, d.before, d.beforeAt), "~worth folding away this sentence is~");
    assert.equal(shown(after, d.after, d.afterAt), "~worth folding away inserted this sentence is~");
    // The deletion is the mirror image: the point is on the answer's side.
    const back = textDiff(after, before, "en") as TextDiff;
    assert.deepEqual(back.afterAt, [LONG.length + 1]);
    assert.equal(shown(before, back.after, back.afterAt), "~worth folding away this sentence is~");
    // A substitution has marks on both sides, so it carries no points.
    const sub = textDiff("one red file", "one blue file", "en") as TextDiff;
    assert.equal("beforeAt" in sub || "afterAt" in sub, false);
  });

  it("folds nothing without a change, or when every unchanged stretch is short", () => {
    assert.deepEqual(foldRanges(LONG, [], "en"), []);
    const d = textDiff("one red file", "one blue file", "en") as TextDiff;
    assert.deepEqual(foldRanges("one blue file", d.after, "en"), []);
  });

  it("fold edges are word boundaries in every script: never inside a grapheme", () => {
    const cases: [string, string, string][] = [
      ["ไฟล์นี้ยาวมากพอที่จะพับเก็บได้แน่นอนเลยครับ หนึ่ง ไฟล์นี้ยาวมากพอที่จะพับเก็บได้แน่นอนเลยครับ",
        "ไฟล์นี้ยาวมากพอที่จะพับเก็บได้แน่นอนเลยครับ สอง ไฟล์นี้ยาวมากพอที่จะพับเก็บได้แน่นอนเลยครับ", "th"],
      ["هذا نص طويل جدا يشرح ما يحدث عند حفظ الملفات ملف واحد هذا نص طويل جدا يشرح ما يحدث عند حفظ الملفات",
        "هذا نص طويل جدا يشرح ما يحدث عند حفظ الملفات {n} ملفات هذا نص طويل جدا يشرح ما يحدث عند حفظ الملفات", "ar"],
      [`${"👍🏽 cafe\u0301 ".repeat(8)}old ${"👍🏽 cafe\u0301 ".repeat(8)}`,
        `${"👍🏽 cafe\u0301 ".repeat(8)}new ${"👍🏽 cafe\u0301 ".repeat(8)}`, "fr"],
    ];
    for (const [a, b, locale] of cases) {
      const d = textDiff(a, b, locale) as TextDiff;
      const folds = foldRanges(b, d.after, locale);
      assert.ok(folds.length >= 1, locale);
      const edges = new Set<number>([b.length]);
      for (const g of new Intl.Segmenter(undefined, { granularity: "grapheme" }).segment(b)) {
        edges.add(g.index);
      }
      assert.ok(folds.every(([s, e]) => edges.has(s) && edges.has(e)), locale);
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

  it("only a row with a long enough unchanged stretch carries folds", () => {
    const [short] = buildHeldRows([BASE], ref, false);
    assert.equal("heldFolds" in short, false);
    const pad = "Diese Datei wird beim Speichern in den Ordner geschrieben";
    const [long] = buildHeldRows([{ ...BASE, current: `${pad} {n, plural, one{eine Datei} other{{n} Dateien}}`,
      draft: `${pad} {n, plural, one{{n} Dateien} other{{n} Dateien}}` }], ref, false);
    assert.ok(long.heldFolds && long.heldFolds.before.length === 1 && long.heldFolds.after.length === 1);
  });

  it("a held answer that only adds words folds the file's text around the same place", () => {
    const pad = "Diese Datei wird beim Speichern in den Ordner geschrieben";
    const [row] = buildHeldRows([{ ...BASE, current: `${pad} {n, plural, one{eine Datei} other{{n} Dateien}} ${pad}`,
      draft: `${pad} {n, plural, one{eine neue Datei} other{{n} Dateien}} ${pad}` }], ref, false);
    assert.deepEqual(row.heldMarks!.before, []);
    assert.ok(row.heldFolds && row.heldFolds.before.length === 2 && row.heldFolds.after.length === 2);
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
