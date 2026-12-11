"""ICU plural and select validation (plan 3.7 items 3-6, WS03 task 4).

The span parser (C1) reads ICU structurally; this module judges a
translated block against its English block:

* ``icu.skeleton``: the number of blocks, argument names, ``plural`` /
  ``select`` / ``selectordinal`` keyword, ``offset:N``, the ``=N``
  selectors and the select keys English has are kept byte for byte. Two ARB
  exceptions: an ``=N`` written as its keyword (``cldr_plurals.flutter_swapped``),
  and an ``=0`` added beside ``=1`` where ``one`` serves 0 and 1
  (``cldr_plurals.flutter_zero_one``).
* ``icu.keyword_translated``: a translated keyword (``seleccione``,
  ``plurale``, ``jamak``), a plural category name that is not a CLDR name,
  or a select key English does not have. A hard reject, never a repair
  (plan 3.7 item 6).
* ``icu.categories``: a translated ``plural`` or ``selectordinal`` lacks a
  category CLDR requires for the locale (Russian ``few`` and ``many``),
  unless its ``=N`` selectors cover every number of that category, or the
  category is reached only for millions (``cldr_plurals`` says which).
* ``icu.hash_count``: ``#`` appears in each branch the English number of
  times, ``=N`` branches excepted (plan 3.7 items 4-5).
* Each branch body gets the full parity check of ``parity.py``; a category
  English lacks (added for the locale) is compared with English ``other``.

* ``icu.selector_overlap`` (ARB only): one plural block holds ``=0`` and
  ``zero``, ``=1`` and ``one`` or ``=2`` and ``two``. Flutter gen-l10n treats
  each pair as one branch, so the later text silently replaces the earlier.
  For the same reason ARB never requires the twin of an ``=N`` selector.
* ``icu.exact_form_shared`` (ARB only): an ``=0``, ``=1`` or ``=2`` text that
  Flutter also shows for other counts of the language and that names a
  fixed number instead of writing the count (``exact_spread``; its
  number-outside exemption and the digit guard on it are documented there).
  The same check covers a ``zero``, ``one`` or ``two`` text that writes its
  own number in digits ("1 fichier") where Flutter shows it for other counts.
* ``icu.categories_extra`` (soft): a category the locale does not use
  (Japanese ``one``) is noted, never failed (owner ruling): ICU never
  selects it, so it cannot show wrong text.
"""
from __future__ import annotations

import re
import unicodedata
from collections.abc import Sequence

from hub.spans import IcuBlock, IcuBranch, Parsed, Run, Span, SpanParseError, parse
from hub.spans.pairing import by_argument
from hub.spans.profiles import FLUTTER_PROFILES

from . import cldr_plurals, parity
from .findings import Finding, ValidateContext, finding

_BRANCH_TYPES = ("plural", "select", "selectordinal")


def _pair_key(block: IcuBlock) -> tuple[str, str]:
    """What identifies a block's counterpart; offset is left to the frame check."""
    return (block.argument, block.icu_type)


def compare_blocks(en_blocks: Sequence[IcuBlock], tr_blocks: Sequence[IcuBlock], ctx: ValidateContext,
                   path: tuple[str, ...], under_plural: bool = False) -> list[Finding]:
    """Findings for the ICU blocks of one message level, paired by argument name and type."""
    # Blocks cannot be paired when their number differs (a block collapsed
    # into plain text, or one invented).
    if len(en_blocks) != len(tr_blocks):
        return [finding("icu.skeleton", f"English has {len(en_blocks)} ICU block(s), value {len(tr_blocks)}",
                        span_kind="icu", expected=len(en_blocks), actual=len(tr_blocks), branch=path)]
    out: list[Finding] = []
    # Block order is free (word order differs by language), so both sides are
    # ordered alike before pairing; counts are equal here, so zip drops nothing.
    for en, tr in zip(by_argument(en_blocks, _pair_key), by_argument(tr_blocks, _pair_key)):
        out += _compare_block(en, tr, ctx, path, under_plural)
    return out


def _compare_block(en: IcuBlock, tr: IcuBlock, ctx: ValidateContext, path: tuple[str, ...],
                   under_plural: bool) -> list[Finding]:
    """Frame, selectors, categories and branches of one block pair."""
    frame_en = (en.argument, en.icu_type, en.offset)
    frame_tr = (tr.argument, tr.icu_type, tr.offset)
    # Branches of blocks with different frames mean different things; stop here.
    if frame_en != frame_tr:
        return [finding("icu.skeleton", f"frame {frame_en} became {frame_tr}", span_kind="icu", branch=path)]
    out = _selectors(en, tr, ctx, path)
    en_branches = {b.selector: b for b in en.branches}
    is_plural = en.icu_type != "select"
    # Keyword forms Flutter shows for more than their own number in this language (French "one": 0 and 1).
    spread = cldr_plurals.flutter_keyword_spread(ctx.locale, tuple(b.selector for b in tr.branches)) \
        if ctx.profile in FLUTTER_PROFILES and en.icu_type == "plural" else {}
    for branch in tr.branches:
        # An added category is compared with English "other" (plan 3.7 item 4).
        en_branch = en_branches.get(branch.selector, en_branches.get("other"))
        # A select key English lacks was reported by _selectors; nothing to compare.
        if en_branch is None or (not is_plural and branch.selector not in en_branches):
            continue
        # An English "one{1 file}" is right in English only. Where this language shows "one" for more counts the
        # translation must write the count (icu.exact_form_shared), which the English "one" lacks: comparing the
        # two then failed parity.count, so no value could pass both. English "other" is the counterpart there.
        if (branch.selector in spread and "other" in en_branches and shows_number(branch.body, en.argument)
                and names_own_number(en_branch.body, branch.selector, en.argument)):
            en_branch = en_branches["other"]
        sub = (*path, f"{en.argument}:{branch.selector}")
        explicit = branch.selector.startswith("=")
        exempt = en.argument if is_plural and explicit else None
        out += parity.compare_level(
            en_branch.body.items, branch.body.items, ctx, sub,
            lambda e, t, c, p, _u=is_plural or under_plural: compare_blocks(e, t, c, p, _u),
            exempt_argument=exempt)
        # "#" stands for the plural number in a plural branch and in a
        # select nested inside one; =N branches may drop it (item 5).
        if (is_plural or under_plural) and not explicit:
            out += _hash_count(en_branch.body, branch.body, sub)
    return out


def _selectors(en: IcuBlock, tr: IcuBlock, ctx: ValidateContext, path: tuple[str, ...]) -> list[Finding]:
    """Selector sets: select keys and =N kept, category names valid, CLDR categories present."""
    en_sel = [b.selector for b in en.branches]
    tr_sel = [b.selector for b in tr.branches]
    out: list[Finding] = []
    if en.icu_type == "select":
        extra = sorted(set(tr_sel) - set(en_sel))
        missing = sorted(set(en_sel) - set(tr_sel))
        # A key English lacks is a translated key ("männlich" for "male").
        if extra:
            out.append(finding("icu.keyword_translated", f"{en.argument}: select keys {extra} not in English",
                               span_kind="icu", branch=path))
        if missing:
            out.append(finding("icu.skeleton", f"{en.argument}: select keys {missing} dropped",
                               span_kind="icu", branch=path))
        return out
    en_exact = sorted(s for s in en_sel if s.startswith("="))
    tr_exact = sorted(s for s in tr_sel if s.startswith("="))
    flutter = ctx.profile in FLUTTER_PROFILES and en.icu_type == "plural"
    # ARB: an English "=N" that Flutter would show for other counts too in this language (Russian "=1":
    # 21, 31) is rightly written as its keyword ("one") with the number instead (icu.exact_form_shared),
    # so it is not a lost frame selector when that keyword is there in its place.
    if flutter:
        # Fix: each "=N" is judged by the language alone, beside "other" only. Judged among all the English
        # selectors, an English "=0" took the count 0, French "=1" then looked exact, and the hand-corrected
        # "=0{...} one{{n} chose}" failed as a lost selector. With "=0" kept, that "one" is shown for 1
        # alone, so it stands for "=1" without loss. This also covers an English "=1" beside "one".
        # The rule lives in cldr_plurals.flutter_swapped, shared with the benchmark checks (bench.checks).
        en_exact = sorted(set(en_exact) - cldr_plurals.flutter_swapped(ctx.locale, en_exact, tr_sel))
        # Fix: where the language's "one" is 0 and 1, the only way to keep an English "=1" text for 1 alone is
        # to name 0 as well, yet the added "=0" failed as a changed selector. It is allowed beside the "=1"
        # both sides have; its body is checked against English "other", which English shows for 0.
        if ("=0" not in en_sel and "=1" in en_sel and "=1" in tr_exact
                and cldr_plurals.flutter_zero_one(ctx.locale)):
            tr_exact = [s for s in tr_exact if s != "=0"]
    # Explicit selectors are frame, kept byte for byte (plan 3.7 item 2).
    if en_exact != tr_exact:
        out.append(finding("icu.skeleton", f"{en.argument}: explicit selectors {en_exact} became {tr_exact}",
                           span_kind="icu", branch=path))
    names = [s for s in tr_sel if not s.startswith("=")]
    bad = sorted(s for s in names if s not in cldr_plurals.ALL_CATEGORIES)
    # A non-CLDR category name is a translated keyword ("andere", "uno").
    if bad:
        out.append(finding("icu.keyword_translated", f"{en.argument}: {bad} are not CLDR plural categories",
                           span_kind="icu", branch=path))
    # Read from the translation itself, so an allowed added "=0" still counts as covering 0.
    explicit = frozenset(int(s[1:]) for s in tr_sel if s.startswith("="))
    required = cldr_plurals.required(ctx.locale, explicit, ordinal=en.icu_type == "selectordinal",
                                     flutter=ctx.profile in FLUTTER_PROFILES)
    # Unknown locale: the table cannot say what is required, so nothing is.
    if required is not None:
        missing = sorted(required - set(names))
        if missing:
            out.append(finding("icu.categories", f"{en.argument}: {ctx.locale} needs {missing}",
                               span_kind="icu", expected=len(required), actual=len(required) - len(missing),
                               branch=path))
    # Owner ruling: an unused form is noted, not failed. "used" is the locale's
    # full set, not "required", so an optional form (es "many") is not noted.
    used = cldr_plurals.categories(ctx.locale, ordinal=en.icu_type == "selectordinal")
    # Unknown locale: nothing can be called unused.
    if used is not None:
        # Non-CLDR names are already the hard keyword finding above.
        unused = sorted((set(names) & cldr_plurals.ALL_CATEGORIES) - used)
        if unused:
            out.append(finding("icu.categories_extra", f"{en.argument}: {ctx.locale} does not use {unused}",
                               span_kind="icu", branch=path))
    return out


def overlapping(selectors: Sequence[str]) -> list[tuple[str, str]]:
    """``(overridden, winner)`` for each ``=N`` and keyword pair among one block's *selectors*.

    The order is the block's: gen-l10n keeps whichever of the two comes later.
    """
    out: list[tuple[str, str]] = []
    for exact, name in cldr_plurals.FLUTTER_TWINS.items():
        # Only a block holding both halves loses text.
        if exact in selectors and name in selectors:
            first, second = sorted((exact, name), key=list(selectors).index)
            out.append((first, second))
    return out


def selector_overlaps(parsed: Parsed, path: tuple[str, ...] = ()) -> list[Finding]:
    """icu.selector_overlap for every plural block of *parsed* at any depth.

    Walks the value alone, not paired with English, so a block nested in an
    added or unmatched branch is judged too. The caller applies it to Flutter
    profiles only. ``selectordinal`` is left out: gen-l10n has no such part.
    """
    out: list[Finding] = []
    for item in parsed.items:
        if not isinstance(item, IcuBlock):
            continue
        if item.icu_type == "plural":
            for lost, kept in overlapping([b.selector for b in item.branches]):
                out.append(finding("icu.selector_overlap",
                                   f"{item.argument}: {lost!r} and {kept!r} are one form in Flutter; "
                                   f"the later {kept!r} replaces {lost!r}", span_kind="icu", branch=path))
        for branch in item.branches:
            out += selector_overlaps(branch.body, (*path, f"{item.argument}:{branch.selector}"))
    return out


def shows_number(body: Parsed, argument: str) -> bool:
    """True when *body* writes the count *argument* anywhere: ``{argument}``, ``#`` or a block on it.

    A text that writes the number reads right for every count Flutter shows
    it for ("{count} файл" for 1, 21 and 31); one that names a fixed number
    in words or digits ("один файл", "1 fichier") does not.
    """
    return _shows_number(body, argument, pound=True, in_select=False)


def _shows_number(body: Parsed, argument: str, pound: bool, in_select: bool) -> bool:
    """``shows_number``; *pound* is False where ``#`` stands for another count (see below).

    *in_select*: the level is a select branch inside the plural, where the
    parser leaves ``#`` in the text runs (see ``pound_count``), yet ICU still
    shows the plural's number for it.
    """
    head = re.compile(r"\{\s*" + re.escape(argument) + r"\s*[,}]")
    for item in body.items:
        if isinstance(item, IcuBlock):
            # A block on the same argument (a nested plural or select) uses the number itself.
            if item.argument == argument:
                return True
            # Fix (review): inside a plural on another count, "#" is that count's number, not this one's;
            # inside a select, "#" is still the enclosing plural's.
            select = item.icu_type == "select"
            if any(_shows_number(b.body, argument, pound and select, select) for b in item.branches):
                return True
        elif isinstance(item, Run):
            # A "#" left in the text of a select branch still shows the plural's number.
            if pound and in_select and "#" in item.text:
                return True
        elif isinstance(item, Span) and ((pound and item.kind == "icu_pound") or head.match(item.text)):
            return True
    return False


# The name inside a "{name}" or "{name, ...}" placeholder span.
_BRACE_NAME = re.compile(r"\{\s*([A-Za-z0-9_]+)")
# A whole run of decimal digits in any script ("1", "১", "١"); int() reads each script's digits.
_DIGITS = re.compile(r"\d+")


# Counter words written onto a number that agree with every count of the form (Bengali "১টি ফাইল", "২জন").
# Only these; any other letter on the number may inflect it ("1st", "1er", "1ʳᵉ", "১ম", "1-й").
_COUNTERS = ("টি", "টা", "জন", "খানা", "খানি")
# Japanese, Chinese and Korean ordinal markers beside a number ("1番目", "第1", "1번째", "제1"): never a count.
_CJK_ORDINAL_AFTER = ("番", "目", "번", "째")
_CJK_ORDINAL_BEFORE = ("第", "제")
# Scripts whose counters follow the number with no space and agree with any count ("1个", "1件", "1개").
_CJK_SCRIPTS = ("CJK UNIFIED", "HIRAGANA", "KATAKANA", "HANGUL")
# Grouping marks between digit groups ("1 000", "1'000", "1 000"): the run is part of a larger number.
_GROUP_MARKS = " \u00a0\u202f\u2009'\u2019"
# Sentence marks that may follow a whole number directly (Latin, Arabic, Urdu, CJK full-width).
_SENTENCE_MARKS = ".,!?;…،؟۔。，！？、"
# Decimal and grouping signs in Latin and Arabic writing ("1.5", "1,5", "١٫٥", "١٬٠٠٠").
_DECIMAL_MARKS = ".,\u066b\u066c"


def _edge_space(item: Run | Span) -> bool:
    """True for the parser's leading or trailing whitespace span of a level (plain spaces, no content)."""
    return isinstance(item, Span) and not isinstance(item, IcuBlock) and item.kind in ("lead_ws", "trail_ws")


def _cjk(ch: str) -> bool:
    """True for a Han, kana or Hangul character (``_CJK_SCRIPTS``)."""
    return unicodedata.name(ch, "").startswith(_CJK_SCRIPTS)


def _one_script(digits: str) -> bool:
    """True when every digit of *digits* has the same zero (one script): "11" or "١١", never "1١"."""
    zero = {ord(d) - unicodedata.decimal(d) for d in digits}
    return len(zero) == 1


def _standalone(text: str, start: int, end: int, open_before: bool, open_after: bool) -> bool:
    """True when the digit run ``text[start:end]`` is a whole count on its own, safe to replace with the count.

    Owner-approved hardening: the repair puts the count in place of this
    run, so anything that could make "21" read wrong is refused, whatever
    the writing system ("where unsure, refuse"):

    * a part of a larger number: a decimal ("1.5", "1,5", "١٫٥"), a
      grouped number ("1 000"), a range or date ("1-2", "1/2", "1:30"),
      a leading zero ("01"), digits of two scripts in one run ("1١");
    * a sign or unit on it: "-1", "#1", "№1", "$1", "1%", "1°", "×1";
    * any letter written onto it, which may inflect it ("1st", "1er",
      "1ʳᵉ", "1º", "1-й", "১ম"), except the Bengali counters
      (``_COUNTERS``) and Han, kana and Hangul counters ("1个", "1件",
      "1개"), which agree with every count; the CJK ordinal markers
      ("第1", "1番目", "1번째") are refused;
    * a period right after it with more text following ("1. Datei" is
      German for "first file");
    * a neighbor that is not plain text (a placeholder or markup directly
      beside the digits: *open_before* / *open_after* say the run edge
      touches one), since what it holds is not known here.
    """
    run = text[start:end]
    # "01" or "1١" is not the plain number the count would replace.
    if (len(run) > 1 and unicodedata.decimal(run[0]) == 0) or not _one_script(run):
        return False
    prev = text[start - 1] if start else ""
    nxt = text[end] if end < len(text) else ""
    # A placeholder, tag or nested block touching the digits: unknown neighbor.
    if (not prev and open_before) or (not nxt and open_after):
        return False
    # Before: nothing, a space or an opening mark; any letter, sign or digit mark there is refused.
    if prev and not (prev.isspace() or unicodedata.category(prev) in ("Ps", "Pi")):
        # Grouping before ("1 000" read from its last group) is caught here too: a digit is not a space.
        return False
    if prev and prev in _GROUP_MARKS and start >= 2 and text[start - 2].isdigit():
        return False
    if any(text[max(0, start - len(m)):start] == m for m in _CJK_ORDINAL_BEFORE):
        return False
    if not nxt:
        return True
    rest = text[end:]
    # A decimal or grouped number continues after a mark: "1.5", "1,000", "1 000".
    if nxt in _DECIMAL_MARKS + _GROUP_MARKS and len(rest) > 1 and rest[1].isdigit():
        return False
    if nxt.isspace():
        return True
    # A period followed by more text may make it an ordinal ("1. Datei"); one ending the text is kept.
    if nxt == "." and rest[1:].strip():
        return False
    # Closing marks and sentence ends: "(1)", "«1»", "1!", "1?", "1, 2".
    if unicodedata.category(nxt) in ("Pe", "Pf") or nxt in _SENTENCE_MARKS:
        return True
    # A counter written onto the number agrees with every count.
    if any(rest.startswith(c) for c in _COUNTERS):
        return True
    if _cjk(nxt):
        return not any(rest.startswith(m) or rest[1:3].startswith(m) for m in _CJK_ORDINAL_AFTER)
    # Anything else: a letter suffix, a hyphen ("1-й", "1-2"), a unit or sign ("1%", "1°"), a slash or colon.
    return False


def own_number_at(body: Parsed, n: int, standalone: bool = False) -> list[tuple[int, int]]:
    """``(start, end)`` in the top-level source of each digit run in *body*'s own text whose value is *n*.

    Only the body's own text runs are read, not nested blocks or placeholders:
    an ``=1`` text "1 файл" or "১টি ফাইল" writes its fixed number there.
    Digits of every script count ("1", "١", "۱", "১", "１"): a maximal run
    is one number ("21" is never read as "1"), so a text that names another
    number entirely is not counted. Shared by the check (the number-outside
    guard in ``exact_spread``), the request plan (``hub.prompts.units``) and
    the repair (``hub.repair.fixes``), so all three agree on when an ``=N``
    text names its own number.

    *standalone* (the repair, which puts the count in place of the run):
    every run of value *n* must be a whole count on its own
    (``_standalone``: no decimal, suffix, sign or unknown neighbor), or the
    result is empty. Fix (owner-approved hardening): a suffixed "1" used to
    be skipped and another "1" in the same text used, so the repair could
    write "1st of {n}"; now any doubt refuses the whole text. The check
    counts them all: any fixed digit there is suspect.
    """
    out: list[tuple[int, int]] = []
    items = list(body.items)
    for index, item in enumerate(items):
        # Placeholders, "#" and nested blocks are not the text's own fixed words.
        if not isinstance(item, Run):
            continue
        text = item.text
        # A run edge that touches a placeholder or tag (not the body's own edge): see _standalone.
        # The parser's edge whitespace spans are known plain space, so they do not count as one.
        open_before = index > 0 and not _edge_space(items[index - 1])
        open_after = index < len(items) - 1 and not _edge_space(items[index + 1])
        for match in _DIGITS.finditer(text):
            # A digit run with another value ("2 of 1" in a "=2" text) is a different number.
            if int(match.group()) != n:
                continue
            # Fix (review): "1.5 MB" and "1st file" became "{n}.5 MB" and "{n}st file" in the repair.
            if standalone and not _standalone(text, match.start(), match.end(), open_before, open_after):
                return []
            out.append((item.start + match.start(), item.start + match.end()))
    return out


def fixed_number(selector: str) -> int:
    """The number an ``=N`` selector or a ``zero``, ``one`` or ``two`` keyword is named for."""
    return int(selector[1:]) if selector.startswith("=") else cldr_plurals.KEYWORD_COUNTS[selector]


def names_own_number(body: Parsed, selector: str, argument: str) -> bool:
    """True when keyword form *selector* writes its own number as a fixed count ("1 file") and never *argument*.

    Only a whole number on its own counts (``_standalone``): a suffixed or
    joined one ("1er", "1-й", "1.5") is part of a word or another number.
    """
    return not shows_number(body, argument) and bool(own_number_at(body, fixed_number(selector), standalone=True))


def written_names(items: Sequence[Run | Span]) -> frozenset[str]:
    """Names written as plain placeholders among *items* (ICU blocks are not placeholders, nor is their content).

    Shared with the prompt builder (``hub.prompts.units``), so the check and the request agree on when a
    block's count is written outside it.
    """
    names = set()
    for item in items:
        if isinstance(item, Span) and not isinstance(item, IcuBlock) and item.kind == "brace":
            match = _BRACE_NAME.match(item.text)
            if match:
                names.add(match.group(1))
    return frozenset(names)


# The end of an icu.exact_form_shared detail when the count is written outside the block. The retry line
# (prompts.builder.defect_lines) and the ladder's one retry (translate.ladder._redo_shared) read it, so only
# this case is retried with "write only the words": in the other case the form must become its keyword.
# In-process only: the finding and this test come from the same code, so a rewording changes both at once.
# Stored park records never depend on this sentence; they carry the stable code
# translate.parking.HOLD_NUMBER_OUTSIDE (older records: parking.LEGACY_OUTSIDE_FIX, a frozen copy).
OUTSIDE_FIX = "the number is written outside it, so write only the words, with no number"


def outside_case(found: Finding) -> bool:
    """True for an ``icu.exact_form_shared`` finding about a block whose count is written outside it."""
    return found.check_id == "icu.exact_form_shared" and found.detail.endswith(OUTSIDE_FIX)


def exact_spread(parsed: Parsed, locale: str, path: tuple[str, ...] = (),
                 written: frozenset[str] = frozenset()) -> list[Finding]:
    """icu.exact_form_shared for every plural block of *parsed* at any depth (Flutter profiles only).

    A ``zero``, ``one`` or ``two`` keyword text is judged too, but only when
    it writes its own number in digits (``names_own_number``) and Flutter
    shows it for other counts: French ``one{1 fichier}`` reads "1 fichier"
    for 0. A keyword text with no digit is not flagged: whether its words
    name one thing ("un fichier"), or only agree with a number ("fichier"),
    or are plural wording ("{count} fichiers" under ``one``) is grammar,
    which no rule here can judge.

    gen-l10n compiles ``=0``, ``=1`` and ``=2`` into the ``zero``, ``one`` and
    ``two`` arguments, and Flutter shows each argument for its whole category
    (``cldr_plurals.flutter_exact_spread``). So a Russian ``=1`` text without
    ``one`` is shown for 21 and 31 as well, and a French one for 0. That is
    wrong only when the text names a fixed number ("один файл", "1 fichier").
    Never flagged, because they read right for each such count: a text that
    writes ``{count}``, and a block whose count the message writes outside
    it ("{count} {count, plural, =1{файл} ...}": the form is the word that
    agrees with the number, and the language's category is exactly the set
    of numbers that take it). *written* holds the names enclosing levels
    write. A block that also holds the keyword twin is the overlap check's
    (``icu.selector_overlap``), reported once there, not twice.

    The number-outside exemption has one guard: an ``=N`` text that writes
    its own fixed number in digits ("{n} {n, plural, =1{(1 файл)} ...}")
    is flagged all the same, since Flutter shows that "1" for 21 and 31 too
    (``own_number_at``). A fixed number written in words ("один") beside a
    number written outside cannot be told from an agreeing word by any
    language-free rule, so it stays exempt; the plural preview shows the
    text for each count for a person to judge.
    """
    out: list[Finding] = []
    written = written | written_names(parsed.items)
    for item in parsed.items:
        if not isinstance(item, IcuBlock):
            continue
        if item.icu_type == "plural":
            # The message writes the number outside this block: its forms are mostly words around it.
            outside = item.argument in written
            selectors = tuple(b.selector for b in item.branches)
            twinned = {first for pair in overlapping(selectors) for first in pair}
            bodies = {b.selector: b.body for b in item.branches}
            spread = {**cldr_plurals.flutter_exact_spread(locale, selectors),
                      **cldr_plurals.flutter_keyword_spread(locale, selectors)}
            for selector, counts in spread.items():
                # The overlap finding covers a block holding both halves; a text with the number is right.
                if selector in twinned or shows_number(bodies[selector], item.argument):
                    continue
                keyword = not selector.startswith("=")
                # A keyword text is wrong only when it names its own number; its words alone cannot be judged.
                if keyword and not names_own_number(bodies[selector], selector, item.argument):
                    continue
                # Number written outside: exempt, unless the "=N" text writes its own fixed digits (see above).
                if outside and not own_number_at(bodies[selector], fixed_number(selector)):
                    continue
                name = cldr_plurals.FLUTTER_TWINS.get(selector, selector)
                shown = ", ".join(str(n) for n in counts[:5])
                # Fix (owner-approved hardening): the number-outside case said "write it as 'one' with the
                # number", while the request asks for that "=N" with no number (prompts.units); both now
                # say the same: the number is already written outside, so the form keeps only its words.
                # A keyword form is already in place: only its digit has to become the count.
                rewrite = "write the number placeholder in place of the digit" if keyword \
                    else f"write it as {name!r} with the number instead"
                fix = OUTSIDE_FIX if outside else rewrite
                out.append(finding("icu.exact_form_shared",
                                   f"{item.argument}: in {locale} the {selector!r} text is also shown for {shown}; "
                                   f"{fix}",
                                   span_kind="icu", branch=(*path, f"{item.argument}:{selector}")))
        for branch in item.branches:
            out += exact_spread(branch.body, locale, (*path, f"{item.argument}:{branch.selector}"), written)
    return out


def _branches_by_path(parsed: Parsed, path: tuple[str, ...] = ()) -> dict[tuple[str, ...], IcuBranch]:
    """Every plural branch of *parsed* at any depth, by the same path ``exact_spread`` puts on its findings."""
    out: dict[tuple[str, ...], object] = {}
    for item in parsed.items:
        if not isinstance(item, IcuBlock):
            continue
        for branch in item.branches:
            here = (*path, f"{item.argument}:{branch.selector}")
            out[here] = branch
            out.update(_branches_by_path(branch.body, here))
    return out


def without_fixed_number(value: str | None, locale: str, profile: str) -> str | None:
    """*value* with the fixed digits taken out of each ``=N`` text flagged in the number-outside case, or None.

    Feature (owner-approved): a held text's rejected answer is offered on
    Audit > Problems as the start of a hand edit (Write by Hand), so the user
    only corrects the words. Only what the check itself flags is changed:
    each ``icu.exact_form_shared`` finding in the number-outside case
    (``outside_case``) names its branch, and every digit run of that ``=N``
    there (``own_number_at``, the same reading the check uses) is removed
    with one space next to it, so "(1 файл)" becomes "(файл)". Nothing else
    is touched; the result is a draft for a person, never written by itself.

    None when there is no answer, it does not parse, or nothing is flagged
    that way (the screen then offers the plain Edit).
    """
    # Only Flutter profiles have the check; an empty answer has nothing to start from.
    if not value or profile not in FLUTTER_PROFILES:
        return None
    try:
        parsed = parse(value, profile)
    except SpanParseError:
        # An answer that does not parse cannot be placed safely: no draft.
        return None
    branches = _branches_by_path(parsed)
    cuts: set[tuple[int, int]] = set()
    for found in exact_spread(parsed, locale):
        branch = branches.get(tuple(found.branch or ()))
        # Only the number-outside case: in the other case the form must become its keyword, not lose a digit.
        if branch is None or not outside_case(found):
            continue
        cuts.update(own_number_at(branch.body, fixed_number(branch.selector)))
    # Nothing flagged in that case: no draft, so the screen shows the plain Edit.
    if not cuts:
        return None
    out = value
    # From the end, so earlier offsets stay valid while later text is removed.
    for start, end in sorted(cuts, reverse=True):
        # One space beside the number goes with it ("1 файл" -> "файл"), the following one first.
        if end < len(out) and out[end] == " ":
            end += 1
        elif start > 0 and out[start - 1] == " ":
            start -= 1
        out = out[:start] + out[end:]
    return out


def pound_count(items: Sequence[Run | Span | IcuBlock]) -> int:
    """Number of ``#`` among the items of one branch body, at its own level.

    Public: ``hub.prompts.units`` counts the same way before it asks for a
    singular form (one source of truth for ``icu.hash_count``).

    Counts ``icu_pound`` spans and, for a select nested in a plural (where
    the parser leaves ``#`` in the text, since a select branch is not a
    plural branch), literal ``#`` in its runs. Nested blocks are counted in
    their own branches.
    """
    total = 0
    for item in items:
        if isinstance(item, Run):
            total += item.text.count("#")
        elif isinstance(item, Span) and item.kind == "icu_pound":
            total += 1
    return total


def _hash_count(en_body: Parsed, tr_body: Parsed, path: tuple[str, ...]) -> list[Finding]:
    """icu.hash_count: the English number of ``#`` in one branch."""
    want, got = pound_count(en_body.items), pound_count(tr_body.items)
    if want == got:
        return []
    return [finding("icu.hash_count", f"'#': English {want}, value {got}", span_kind="icu_pound",
                    expected=want, actual=got, branch=path)]


def _blocks(parsed: Parsed):
    """Every ICU block at any depth, outermost first."""
    for item in parsed.items:
        if isinstance(item, IcuBlock):
            yield item
            for branch in item.branches:
                yield from _blocks(branch.body)


def translated_keywords(english: Parsed, value: str) -> list[Finding]:
    """icu.keyword_translated for a value that did not parse because a keyword was translated.

    For every English block argument, look for ``{argument, word,`` in the
    raw value; a word other than the English keyword (``seleccione``,
    ``plurale``) is the cause of the parse failure, so it is reported
    instead of a bare ``icu.parse``.
    """
    out: list[Finding] = []
    seen: set[tuple[str, str]] = set()
    for block in _blocks(english):
        pattern = re.compile(r"\{\s*" + re.escape(block.argument) + r"\s*,\s*([^\s,{}]+)\s*,")
        for m in pattern.finditer(value):
            word = m.group(1)
            key = (block.argument, word)
            # One finding per argument and word, however often it repeats.
            if word != block.icu_type and word not in _BRANCH_TYPES and key not in seen:
                seen.add(key)
                out.append(finding("icu.keyword_translated",
                                   f"{block.argument}: keyword {block.icu_type!r} became {word!r}", span_kind="icu"))
    return out
