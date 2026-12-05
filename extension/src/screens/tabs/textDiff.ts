/*
 * Word-level differences between two texts, as character ranges a screen can mark (Audit > Problems: the held card
 * marks where the text in the file and the held answer differ). Pure: no VS Code, no DOM, so a unit test runs it.
 *
 * Correct for every script: texts are cut into word segments with Intl.Segmenter (Unicode word boundaries, which are
 * always grapheme boundaries, and dictionary breaks for Thai, Chinese or Japanese written without spaces), so a range
 * never splits a surrogate pair or a letter from its combining marks. ICU braces and other punctuation are their own
 * segments, so "{n}" against "one" marks only what changed. The cost is bounded: texts past MAX_CHARS, or a changed
 * middle past MAX_CELLS comparisons, give null, and the screen then shows both texts plainly, as it did before.
 */

/** A marked range: [start, end) in JavaScript string positions (UTF-16 units), as the dashboard's marked() takes. */
export type Range = [number, number];

/** The changed ranges of each side: `before` in the first text, `after` in the second. */
export interface TextDiff {
  before: Range[];
  after: Range[];
  /**
   * Where a change of the other text sits in a text that has no mark there (a pure insertion or deletion): positions
   * in `before` and in `after`. Not drawn; "Show Changes Only" keeps the words around them in sight, so both texts
   * fold around the same change. Present only when there is one.
   * Fix (review): a word added to the answer marked only the answer, so the file's text folded nowhere near it.
   */
  beforeAt?: number[];
  afterAt?: number[];
}

/** Longest text (UTF-16 units) compared; a longer one is shown plainly, so a huge text never stalls the screen. */
export const MAX_CHARS = 4000;

/** Most token comparisons (the table cells of the changed middle); past this the texts are shown plainly. */
export const MAX_CELLS = 120_000;

/**
 * Fallback cutter when Intl.Segmenter is missing (an old runtime): a whitespace run, a run of letters, marks and
 * digits (so a word keeps its combining marks), a flag (a pair of regional indicators), or one other character with
 * its marks, an emoji skin tone and tag characters (subdivision flags), plus any zero-width-joined parts after it
 * (so a family emoji or an accented symbol stays whole). The joiner is written as an escape, never as the invisible
 * character itself. The "u" flag keeps surrogate pairs together. Scripts without spaces then compare as whole runs:
 * coarser, never wrong.
 * Fix (review): the skin tone (Emoji_Modifier, not a mark) and the second half of a flag were cut off as pieces
 * of their own, so a range could split one visible emoji.
 */
const FALLBACK =
  /\s+|[\p{L}\p{M}\p{N}]+|\p{Regional_Indicator}\p{Regional_Indicator}|\P{M}\p{M}*\p{Emoji_Modifier}?[\u{E0020}-\u{E007F}]*(?:\u{200D}\P{M}\p{M}*\p{Emoji_Modifier}?[\u{E0020}-\u{E007F}]*)*/gu;

/**
 * The word segmenter for a language, or null when the runtime has none. The project's language codes may use "_"
 * ("pt_BR"), which BCP 47 rejects, so it becomes "-"; a tag the runtime still rejects falls back to its default
 * locale, since word breaks barely depend on the tag outside the dictionary scripts the default handles too.
 */
function segmenter(locale: string | null | undefined): Intl.Segmenter | null {
  // Old runtimes have no Segmenter; the regex fallback then cuts the text. Checked before the cache, so a runtime
  // (or a test) without it never gets a cached one.
  if (typeof Intl === "undefined" || typeof Intl.Segmenter !== "function") {
    return null;
  }
  const tag = (locale || "").replace(/_/g, "-");
  // One segmenter per language: building one loads ICU data, and a held list can hold hundreds of rows.
  const cached = SEGMENTERS.get(tag);
  if (cached) {
    return cached;
  }
  let made: Intl.Segmenter;
  try {
    made = new Intl.Segmenter(tag || undefined, { granularity: "word" });
  } catch {
    // An invalid tag throws RangeError; the default locale still cuts every script correctly.
    made = new Intl.Segmenter(undefined, { granularity: "word" });
  }
  SEGMENTERS.set(tag, made);
  return made;
}

/** Segmenters by language tag; the hub's languages are a few dozen at most, so the cache stays small. */
const SEGMENTERS = new Map<string, Intl.Segmenter>();

/** The text cut into segments whose concatenation is exactly the text (nothing dropped, so offsets stay true). */
export function tokens(text: string, locale?: string | null): string[] {
  const seg = segmenter(locale);
  if (seg) {
    return Array.from(seg.segment(text), (s) => s.segment);
  }
  // The fallback regex matches every code point (\s, letter runs, or any other non-mark start), so the pieces
  // cover the text; a stray leading mark (no base before it) is caught by the gap check below.
  const out: string[] = [];
  let at = 0;
  for (const m of text.matchAll(FALLBACK)) {
    const start = m.index ?? 0;
    // A gap (a combining mark with no base before it, at the start or after whitespace, which no pattern starts
    // with) is kept as its own piece.
    if (start > at) {
      out.push(text.slice(at, start));
    }
    out.push(m[0]);
    at = start + m[0].length;
  }
  // Anything left after the last match (same cause as the gap above) is kept too.
  if (at < text.length) {
    out.push(text.slice(at));
  }
  return out;
}

/** True for a piece that is only whitespace: a gap of it between two changed pieces joins them into one mark. */
function blank(piece: string): boolean {
  return /^\s*$/u.test(piece);
}

/**
 * The marked ranges of one side, from its pieces and which of them changed. Neighboring changed pieces become one
 * range, and so do two changed runs parted only by whitespace, so "one file" against "{n} files" reads as one mark
 * rather than two with an unmarked space between.
 */
function ranges(text: string, pieces: string[], changed: boolean[]): Range[] {
  const out: Range[] = [];
  let at = 0;
  for (let i = 0; i < pieces.length; i++) {
    const start = at;
    at += pieces[i].length;
    // An unchanged piece only moves the position on.
    if (!changed[i]) {
      continue;
    }
    const last = out[out.length - 1];
    // Join to the previous range when only unchanged whitespace lies between them (the pieces cover the text
    // exactly, so the gap is read straight from it).
    if (last && blank(text.slice(last[1], start))) {
      last[1] = at;
    } else {
      out.push([start, at]);
    }
  }
  // Fix (review): with spaces weighing nothing, an unmatched space can sit at a range's edge (" the file"), so a mark
  // began or ended with a shaded blank. Edge whitespace is dropped, except from a range of whitespace alone (a
  // changed line break, which the screen shows with its own symbol) and except a space carrying a combining mark,
  // which is one grapheme and must not be split.
  return out.map(([start, end]) => {
    const piece = text.slice(start, end);
    if (blank(piece)) {
      return [start, end] as Range;
    }
    const lead = (/^(?:\s(?!\p{M}))*/u.exec(piece) as RegExpExecArray)[0].length;
    const trail = (/\s*$/u.exec(piece) as RegExpExecArray)[0].length;
    return [start + lead, end - trail] as Range;
  });
}

/** How much a shared piece counts when the table picks what both texts keep: a word 1, whitespace nothing. */
function weight(piece: string): number {
  return blank(piece) ? 0 : 1;
}

/**
 * Scripts written right to left (ISO 15924), for the direction of a held text. Fix (review): dir="auto" took the
 * direction from the first strong letter, which in "{n, plural, ...}" is the Latin "n", so an Arabic or Hebrew text
 * was laid out left to right.
 */
const RTL_SCRIPTS = new Set(["Arab", "Hebr", "Syrc", "Thaa", "Nkoo", "Adlm", "Rohg", "Mand", "Samr", "Mend", "Yezi"]);

/** Base languages written right to left, for a runtime that cannot work out a language's script. */
const RTL_LANGUAGES = new Set(["ar", "he", "iw", "fa", "ur", "ps", "yi", "dv", "sd", "ug", "ckb", "syr"]);

/**
 * The writing direction of a language ("rtl" or "ltr"), from its script: an explicit script subtag wins
 * ("ku_Arab" is right to left, "ku" is not), else the likely script of the language (Intl.Locale.maximize). A tag the
 * runtime rejects falls back to its base language against a short list.
 */
export function textDirection(locale: string | null | undefined): "rtl" | "ltr" {
  const tag = (locale || "").replace(/_/g, "-");
  // No language: left to right, the screen's own direction.
  if (!tag) {
    return "ltr";
  }
  try {
    const script = new Intl.Locale(tag).maximize().script;
    // maximize() always fills a script for a known language; only an unknown one leaves it empty.
    if (script) {
      return RTL_SCRIPTS.has(script) ? "rtl" : "ltr";
    }
  } catch {
    // An invalid tag throws RangeError; the base-language list below decides.
  }
  // The leading letters are the base language, even in a malformed tag ("ar!!" is Arabic).
  const base = (/^[A-Za-z]+/.exec(tag) || [""])[0].toLowerCase();
  return RTL_LANGUAGES.has(base) ? "rtl" : "ltr";
}

/**
 * The differences between `before` and `after` as marked ranges on each side, or null when there is nothing to mark
 * (the texts are equal) or the comparison would cost too much (either text past MAX_CHARS, or a changed middle past
 * MAX_CELLS comparisons). `locale` picks the word breaks; both texts are in that one language.
 *
 * The method: equal pieces at the start and end are skipped, then a longest-common-subsequence table over the
 * middle finds the pieces both keep; every other piece is changed. Quadratic only in the changed middle, which the
 * cell limit bounds.
 */
export function textDiff(before: string, after: string, locale?: string | null): TextDiff | null {
  // Equal texts have nothing to mark; too long ones are shown plainly (bounded cost).
  if (before === after || before.length > MAX_CHARS || after.length > MAX_CHARS) {
    return null;
  }
  const a = tokens(before, locale);
  const b = tokens(after, locale);
  // Skip the equal pieces at the start and at the end: most held answers differ in one place.
  let head = 0;
  while (head < a.length && head < b.length && a[head] === b[head]) {
    head++;
  }
  let tail = 0;
  while (tail < a.length - head && tail < b.length - head && a[a.length - 1 - tail] === b[b.length - 1 - tail]) {
    tail++;
  }
  const n = a.length - head - tail;
  const m = b.length - head - tail;
  // Past the budget the screen shows both texts plainly instead of stalling on a huge table.
  if (n * m > MAX_CELLS) {
    return null;
  }
  // lcs[i * (m + 1) + j]: the most words a[head+i..] and b[head+j..] keep in common (suffix form, so the walk below
  // goes forward and prefers keeping the earliest equal pieces).
  // Fix (review): spaces counted like words, so "Delete the file" against "Remove a b c Delete" kept two shared
  // spaces instead of the shared word and marked "Delete" on both sides. Whitespace now weighs nothing, and a match
  // is taken only where it is part of the best total (with a zero weight it no longer always is).
  const width = m + 1;
  const lcs = new Uint32Array((n + 1) * width);
  for (let i = n - 1; i >= 0; i--) {
    for (let j = m - 1; j >= 0; j--) {
      const skip = Math.max(lcs[(i + 1) * width + j], lcs[i * width + j + 1]);
      lcs[i * width + j] = a[head + i] === b[head + j]
        ? Math.max(lcs[(i + 1) * width + j + 1] + weight(a[head + i]), skip)
        : skip;
    }
  }
  // Every piece starts changed; the walk clears the ones both texts keep (plus the equal start and end).
  const changedA = a.map((_, i) => i >= head && i < head + n);
  const changedB = b.map((_, j) => j >= head && j < head + m);
  // Where each piece starts in its text, so a step of the walk can name a position on the other side.
  const offA = offsets(a);
  const offB = offsets(b);
  // Positions on one side facing a changed (non-blank) piece of the other side: candidates for beforeAt / afterAt.
  const atA: number[] = [];
  const atB: number[] = [];
  let i = 0;
  let j = 0;
  while (i < n && j < m) {
    // A shared piece is kept on both sides when keeping it is part of the best total (a shared space is kept
    // whenever that costs no word); otherwise step the side whose skip keeps more words in common.
    if (a[head + i] === b[head + j] && lcs[i * width + j] === lcs[(i + 1) * width + j + 1] + weight(a[head + i])) {
      changedA[head + i] = false;
      changedB[head + j] = false;
      i++;
      j++;
    } else if (lcs[(i + 1) * width + j] >= lcs[i * width + j + 1]) {
      // A piece only the first text has: the second text's position here faces it.
      if (!blank(a[head + i])) {
        atB.push(offB[head + j]);
      }
      i++;
    } else {
      // A piece only the second text has: the first text's position here faces it.
      if (!blank(b[head + j])) {
        atA.push(offA[head + i]);
      }
      j++;
    }
  }
  // Pieces left on one side after the other ran out (all of a pure insertion or deletion when the middle of one side
  // is empty) face the other side's position where the walk stopped.
  for (; i < n; i++) {
    if (!blank(a[head + i])) {
      atB.push(offB[head + j]);
    }
  }
  for (; j < m; j++) {
    if (!blank(b[head + j])) {
      atA.push(offA[head + i]);
    }
  }
  const marksA = ranges(before, a, changedA);
  const marksB = ranges(after, b, changedB);
  const beforeAt = anchors(atA, marksA);
  const afterAt = anchors(atB, marksB);
  // Absent rather than empty, so a substitution (marks on both sides) reads exactly as before.
  return { before: marksA, after: marksB, ...(beforeAt.length ? { beforeAt } : {}), ...(afterAt.length ? { afterAt } : {}) };
}

/** Where each piece starts, plus the end: offsets(p)[k] is the position of piece k, offsets(p)[p.length] the end. */
function offsets(pieces: string[]): number[] {
  const out = [0];
  for (const piece of pieces) {
    out.push(out[out.length - 1] + piece.length);
  }
  return out;
}

/**
 * The insertion points worth keeping: sorted, each once, and none touching a mark of the same text (a substitution
 * already has its mark there, which keeps the words around it in sight).
 */
function anchors(points: number[], marks: Range[]): number[] {
  return Array.from(new Set(points)).sort((x, y) => x - y)
    .filter((p) => !marks.some(([start, end]) => p >= start && p <= end));
}

/** True for a piece holding a letter or digit: a word that counts as context (braces and spaces do not). */
function wordy(piece: string): boolean {
  return /[\p{L}\p{N}]/u.test(piece);
}

/** Words kept in sight on each side of a change when the card shows changes only, so a mark keeps its context. */
export const FOLD_CONTEXT = 3;

/** Shortest unchanged stretch (UTF-16 units) worth folding; a shorter one costs more to read as "..." than as text. */
export const FOLD_MIN = 24;

/**
 * The unchanged stretches of `text` that "Show Changes Only" folds, as [start, end) ranges, given the text's marks
 * (from textDiff) and insertion points `points` (its beforeAt / afterAt). Each stretch between, before or after the
 * marks keeps FOLD_CONTEXT words beside every mark or point it touches; the rest is folded when at least FOLD_MIN long. Every edge is a word-piece boundary from tokens(), so a
 * fold never splits a grapheme. No marks, or nothing long enough: an empty list, and the card offers no toggle.
 */
export function foldRanges(text: string, marks: readonly Range[], locale?: string | null,
  points: readonly number[] = []): Range[] {
  // The insertion points (textDiff beforeAt / afterAt) count as empty marks, so a text with no mark at a change of
  // the other text still keeps the words around it in sight and folds around the same place.
  const changes: Range[] = marks.concat(points.map((p) => [p, p] as Range));
  // Without a change there is nothing to keep in sight, so nothing is folded (the toggle is not offered).
  if (!changes.length) {
    return [];
  }
  const pieces = tokens(text, locale);
  // bounds[k]: where piece k starts; the last entry is the text's end.
  const bounds: number[] = [0];
  for (const piece of pieces) {
    bounds.push(bounds[bounds.length - 1] + piece.length);
  }
  // The first piece boundary at or after an offset (a mark edge is one already; this only guards odd input). A binary
  // search: a text with many marks has many gaps, and a scan from the start for each would be quadratic.
  const atOrAfter = (offset: number): number => {
    let lo = 0;
    let hi = bounds.length - 1;
    while (lo < hi) {
      const mid = (lo + hi) >> 1;
      if (bounds[mid] < offset) {
        lo = mid + 1;
      } else {
        hi = mid;
      }
    }
    return lo;
  };
  // The last piece boundary at or before an offset (same search, from the other side).
  const atOrBefore = (offset: number): number => {
    let lo = 0;
    let hi = bounds.length - 1;
    while (lo < hi) {
      const mid = (lo + hi + 1) >> 1;
      if (bounds[mid] > offset) {
        hi = mid - 1;
      } else {
        lo = mid;
      }
    }
    return lo;
  };
  const sorted = changes.sort((x, y) => x[0] - y[0]);
  // The unchanged stretches: before the first mark, between marks, after the last; each says which side has a mark.
  const gaps: { start: number; end: number; markBefore: boolean; markAfter: boolean }[] = [];
  let at = 0;
  sorted.forEach(([start, end], index) => {
    gaps.push({ start: at, end: start, markBefore: index > 0, markAfter: true });
    at = Math.max(at, end);
  });
  gaps.push({ start: at, end: text.length, markBefore: true, markAfter: false });
  const out: Range[] = [];
  for (const gap of gaps) {
    let first = atOrAfter(gap.start);
    let last = atOrBefore(gap.end);
    // Keep FOLD_CONTEXT words after the mark before this stretch. Only pieces with a letter or digit count: ICU
    // braces and spaces are kept but not counted, or "} other{" would use up the context and hide the words.
    if (gap.markBefore) {
      for (let words = 0; words < FOLD_CONTEXT && first < last; first++) {
        if (wordy(pieces[first])) {
          words++;
        }
      }
    }
    // Keep FOLD_CONTEXT words before the mark after this stretch.
    if (gap.markAfter) {
      for (let words = 0; words < FOLD_CONTEXT && last > first; last--) {
        if (wordy(pieces[last - 1])) {
          words++;
        }
      }
    }
    // Only a stretch long enough to be worth a "..." is folded.
    if (bounds[last] - bounds[first] >= FOLD_MIN) {
      out.push([bounds[first], bounds[last]]);
    }
  }
  return out;
}
