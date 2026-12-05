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
}

/** Longest text (UTF-16 units) compared; a longer one is shown plainly, so a huge text never stalls the screen. */
export const MAX_CHARS = 4000;

/** Most token comparisons (the table cells of the changed middle); past this the texts are shown plainly. */
export const MAX_CELLS = 120_000;

/**
 * Fallback cutter when Intl.Segmenter is missing (an old runtime): a whitespace run, a run of letters, marks and
 * digits (so a word keeps its combining marks), or one other character with any marks and zero-width-joined parts
 * after it (so an emoji sequence or an accented symbol stays whole). The "u" flag keeps surrogate pairs together.
 * Scripts without spaces then compare as whole runs: coarser, never wrong.
 */
const FALLBACK = /\s+|[\p{L}\p{M}\p{N}]+|\P{M}\p{M}*(?:‍\P{M}\p{M}*)*/gu;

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
  return out;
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
  // lcs[i * (m + 1) + j]: length of the longest common run of a[head+i..] and b[head+j..] (suffix form, so the walk
  // below goes forward and prefers keeping the earliest equal pieces).
  const width = m + 1;
  const lcs = new Uint32Array((n + 1) * width);
  for (let i = n - 1; i >= 0; i--) {
    for (let j = m - 1; j >= 0; j--) {
      lcs[i * width + j] = a[head + i] === b[head + j]
        ? lcs[(i + 1) * width + j + 1] + 1
        : Math.max(lcs[(i + 1) * width + j], lcs[i * width + j + 1]);
    }
  }
  // Every piece starts changed; the walk clears the ones both texts keep (plus the equal start and end).
  const changedA = a.map((_, i) => i >= head && i < head + n);
  const changedB = b.map((_, j) => j >= head && j < head + m);
  let i = 0;
  let j = 0;
  while (i < n && j < m) {
    // A shared piece is kept on both sides; otherwise step the side whose skip keeps the longer common run.
    if (a[head + i] === b[head + j]) {
      changedA[head + i] = false;
      changedB[head + j] = false;
      i++;
      j++;
    } else if (lcs[(i + 1) * width + j] >= lcs[i * width + j + 1]) {
      i++;
    } else {
      j++;
    }
  }
  return { before: ranges(before, a, changedA), after: ranges(after, b, changedB) };
}
