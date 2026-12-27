"""Remove the extra Flutter plural form (``icu.selector_overlap``) from language files.

``flutter gen-l10n`` treats ``=0`` and ``zero``, ``=1`` and ``one`` and ``=2``
and ``two`` as one branch, so a plural holding a pair has one text too many.
The fix removes one branch of each pair, at any depth (``pair_choice``):
the keyword (``zero``, ``one``, ``two``) where the language shows it for the
``=N`` count alone (``cldr_plurals.flutter_twin_is_exact``), and the ``=N``
branch where the keyword serves more counts and says the same words with the
count written in. In Russian ``one`` also serves 21 and 31, and in Bengali
and French ``one`` serves 0 too: keeping the ``=1`` text ("1 file") there
would show it for those counts, while the same words with ``{count}`` read
right for all of them. A rule cannot judge grammar, so a wide keyword worded
differently from ``=N`` (a plural "{count} files", or no number at all) has
no safe removal: ``=N`` may be the only correct singular text.

One such case needs no judgment of grammar (``zero_split``): where ``one``
serves exactly 0 and 1 (French, Hindi, Bengali) and the English has ``=1`` and
no ``=0``, the ``one`` branch becomes ``=0``. ``=1`` is then shown for 1 alone
and 0 keeps a text that reads right for it. Every other differently worded pair
is left for a person, listed by ``scan`` (``FileFix.left``) and stays on
Problems.

Why not ``commit_value``: it renders the whole value again, rewrites the file
once per value (hundreds of times for one press) and refuses a value that has
any other defect. This module cuts only the characters of the removed branch
out of the string literal in the file, so every other byte (escapes, key
order, indentation, line endings, BOM) stays as it was. It still keeps the
write path's rules: language files only, a backup before the first write, an
atomic write, and a provenance record per value the hub may record.

The caller checks the write approval (``hub.write.approval``); ``apply``
refuses a read-only project itself as well.
"""
from __future__ import annotations

import json
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass, replace
from pathlib import Path

from hub.adapters import base as adapter_base
from hub.adapters import get as get_adapter
from hub.adapters._jsontext import JsonDoc
from hub.l10n import t
from hub.memory import provenance as prov
from hub.memory._common import StringId, value_hash
from hub.memory.protected import ProtectedStore
from hub.spans import IcuBlock, Parsed, SpanParseError, parse
from hub.validate import VALIDATOR_VERSION, cldr_plurals
from hub.validate.icu import (
    exact_spread,
    names_own_number,
    overlapping,
    own_number_at,
    selector_overlaps,
    shows_number,
)

from .approval import is_read_only
from .atomic import atomic_write_bytes
from . import file_undo
from .backup import BackupError
from .commit import ProjectRef, RefusedWrite, one_writer
import safe_read  # noqa: E402 - scripts/.shared: reads that fail naming the file and purpose

# Only ARB catalogs are compiled by gen-l10n, so only they have the overlap.
ADAPTER = "arb"
# The engine name on the provenance record of a changed value.
ENGINE_NAME = "plural_forms"
# Called with (files done, files in all, file path) while the files are read or written.
Progress = Callable[[int, int, str], None]
# Called with (texts done in this file, texts in this file, file path, key of the text about to be read), before each text.
TextProgress = Callable[[int, int, str, str], None]
# One change to a message: replace characters start..end with the new text ("" removes them).
Edit = tuple[int, int, str]

# Seconds one language file may take. Why: one file whose text takes very long used to hold the whole check until its
# own limit (10 minutes) and hid every other file's answer. The slowest real file of a 33-file project reads in about a
# second, so 30 s only ever stops a file that is stuck, and the others are still checked.
# This is the ONE place the bound is set. It is deliberately not a user setting: nobody can judge it, and the hub
# decides it. The card and the console say it in words from this value.
FILE_BUDGET_S = 30.0

# Abandoned workers one scan may leave running. Why: an abandoned worker keeps running (a thread cannot be killed) and
# a stuck text may spin the CPU, so a project where every file hangs would leak one busy thread per file. After this
# many, the scan stops starting files and reports the rest as not checked, with the same fix (open file, Try Again).
MAX_ABANDONED = 3


class FileTooSlow(Exception):
    """Raised inside a file's read when it passes ``FILE_BUDGET_S``; ``scan`` turns it into a ``SkippedFile``."""


@dataclass(frozen=True)
class SkippedFile:
    """A language file the scan gave up on because it took too long, so the card can say which file and which text.

    Fields:
        path: the file's project-relative path.
        locale: its language.
        key: the text being read when the time ran out ("" when none had started).
        done: texts finished before it.
        total: texts in the file.
        seconds: the time the file was given.
        not_started: True when the file was never read because earlier files left too many stuck workers running
            (``MAX_ABANDONED``); ``key`` is then empty and ``done`` is 0.
    """

    path: str
    locale: str
    key: str
    done: int
    total: int
    seconds: float
    not_started: bool = False


class _FileClock:
    """The cooperative time bound of one file: ``check`` between two texts stops the file once its budget is used.

    Why only cooperative: an earlier version also injected ``FileTooSlow`` into the scanning thread from a timer
    (async exception). That could land after the file had finished or inside the clean-up, outside every handler,
    and fail the whole project's check. A text that never returns is now handled by ``_run_bounded``, which abandons
    the worker thread instead of interrupting it, so no exception ever arrives at a point the code did not choose.
    """

    def __init__(self, budget: float, clock: Callable[[], float]) -> None:
        self.budget = budget
        self._clock = clock
        self._start = clock()

    def check(self) -> None:
        """Between two texts: stop at once when the time is used up."""
        if self.budget > 0 and self._clock() - self._start > self.budget:
            raise FileTooSlow()


def _run_bounded(work: Callable[[_FileClock, TextProgress | None], FileFix | None], budget: float,
                 clock: Callable[[], float], on_text: TextProgress | None,
                 wait: Callable[[threading.Event, float], bool]) -> FileFix | None:
    """Run one file's read in a worker thread and give up on it (not interrupt it) after *budget* seconds.

    Returns the file's fix. Raises ``FileTooSlow(key, done, total)`` when the budget ran out, whether the worker
    noticed (cooperative check) or never came back (the thread is left to finish on its own; it is a daemon and its
    late result is dropped). Any other error of the worker (``ScanError``) is re-raised here unchanged.

    Race-free by construction: the worker publishes its outcome under *lock* and the caller decides under the same
    lock, so a worker that finishes exactly as the wait times out is either taken whole or dropped whole.
    """
    bound = _FileClock(budget, clock)
    done_event = threading.Event()
    lock = threading.Lock()
    # outcome: None while running, else ("ok", fix) or ("err", exception); abandoned: the caller has given up.
    state: dict = {"outcome": None, "abandoned": False, "last": ("", 0, 0)}

    def heard(done: int, total: int, path: str, key: str) -> None:
        """Remember the text being read (names the stuck text) and forward progress unless the file is abandoned."""
        state["last"] = (key, done, total)
        if on_text and not state["abandoned"]:
            on_text(done, total, path, key)

    def worker() -> None:
        """Do the read; store the result or the error. Never lets an exception escape the thread."""
        try:
            outcome = ("ok", work(bound, heard))
        except BaseException as exc:  # noqa: BLE001 - handed to the caller, which re-raises it
            outcome = ("err", exc)
        with lock:
            # Drop a result nobody is waiting for any more.
            if not state["abandoned"]:
                state["outcome"] = outcome
        done_event.set()

    thread = threading.Thread(target=worker, name="plural-forms-file", daemon=True)
    thread.start()
    wait(done_event, budget)
    with lock:
        outcome = state["outcome"]
        if outcome is None:
            # Still running past its budget: abandon it. Its late result and progress are ignored from here on.
            state["abandoned"] = True
    if outcome is None:
        slow = FileTooSlow(*state["last"])
        # Marks a worker left running (as opposed to one that stopped itself at a check between texts).
        slow.abandoned = True
        raise slow
    kind, value = outcome
    if kind == "err":
        raise value
    return value


class ScanError(RuntimeError):
    """A language file could not be read: stop instead of reporting a count that leaves it out."""


@dataclass(frozen=True)
class FileFix:
    """What one language file would get.

    Fields:
        ref: the language file.
        source: its English file (for the provenance hash).
        original: the file's bytes as read.
        updated: the bytes with the extra forms removed.
        values: ``(key, before, after)`` of every changed text.
        left: keys of texts with a doubled form the fix leaves for a hand
            edit (``left_for_hand``); a file may have only these.
    """

    ref: adapter_base.ResourceRef
    source: adapter_base.ResourceRef | None
    original: bytes
    updated: bytes
    values: tuple[tuple[str, str, str], ...]
    left: tuple[str, ...] = ()


def pair_choice(block: IcuBlock, pair: tuple[str, str], locale: str | None) -> str | None:
    """The selector of an overlapping pair to remove, or None when no removal is safe.

    * The keyword serves only counts the block names with ``=N`` (German
      ``one``, French ``one`` beside ``=0``): it goes and ``=N`` stays, as the
      English has it. Not when ``=N`` is worded like ``other`` and the keyword
      is not: the keyword then holds the only wording of its own for ``N``.
    * The keyword serves more counts (Russian ``one``: 21, 31; Bengali and
      French ``one``: 0) and says what ``=N`` says, with the count where
      ``=N`` has its number (or the very same text): ``=N`` goes. The keyword
      text then reads right for every count it is shown for.
    * The keyword serves more counts and is worded in any other way: it may be
      plural wording ("{count} files") or name no number, and ``=N`` may be
      the only correct singular, so nothing is removed (a hand edit). This
      holds even when the message writes the count outside the block, which
      ``icu.exact_form_shared`` exempts: there the two texts differ in words,
      and which of them a person meant cannot be told by rule.
    * Unknown language (no locale or not in the tables): nothing is assumed.
    """
    if not locale:
        return None
    exact = next(s for s in pair if s.startswith("="))
    name = next(s for s in pair if not s.startswith("="))
    bodies = {b.selector: b.body for b in block.branches}
    selectors = [b.selector for b in block.branches]
    explicit = frozenset(int(s[1:]) for s in selectors if s.startswith("=") and s[1:].isdigit())
    count, number = block.argument, int(exact[1:])
    # Fix (review): removing a keyword that serves more counts than "=N" (Russian one: 21, 31) changed what
    # the app shows for those counts to the "=N" text. Only an exact twin goes this way.
    if cldr_plurals.flutter_twin_is_exact(locale, name, explicit):
        other = bodies.get("other")
        # Fix: an "=1" that is a copy of "other" ("1 Dateien") was kept and the singular "one" deleted.
        if (other is not None and _same_words(bodies[exact], other, count, number)
                and not _same_words(bodies[exact], bodies[name], count, number)):
            return None
        return name
    # An unknown language never reaches here as "wide": flutter_twin_is_exact is False for it too.
    if cldr_plurals.flutter_category(locale, 0) is None:
        return None
    # Owner ruling, narrowed: where the keyword writes the number, removing "=N" is right only when the
    # keyword is worded like "=N". Fix: writing the number was the whole test, so a plural "one"
    # ("{count} tentatives restantes") passed and the only singular text ("=1") was deleted.
    return exact if _same_words(bodies[exact], bodies[name], count, number) else None


def zero_split(block: IcuBlock, pair: tuple[str, str], locale: str | None, split_args: frozenset[str]) -> str | None:
    """How to turn the ``one`` of an ``=1``/``one`` pair into ``=0``, or None when that does not apply.

    For a pair ``pair_choice`` cannot cut: ``one`` is worded unlike ``=1``, and
    removing either loses a text the app needs (``one`` serves 0, ``=1`` holds
    the singular). Where ``one`` serves exactly 0 and 1, naming 0 separates
    them. Returns ``"rename"`` when the ``one`` text writes the count (it stays
    as the text for 0), or ``"copy"`` when it does not, so 0 gets the ``other``
    text, as the English shows it.

    Not applied when the English lacks ``=1`` or has its own ``=0`` (*split_args*
    lists the arguments where it applies), when the block already names 0, or
    when ``=1`` is worded like ``other`` (then ``one`` may hold the only
    singular wording, and a person decides).
    """
    # Only this pair, only where the English allows it, and only in a known language.
    if set(pair) != {"=1", "one"} or block.argument not in split_args or not locale:
        return None
    bodies = {b.selector: b.body for b in block.branches}
    # A block that already names 0 has nothing left to separate.
    if "=0" in bodies or "zero" in bodies or "other" not in bodies or not cldr_plurals.flutter_zero_one(locale):
        return None
    # "=1" must be a real singular: a copy of "other" would put plural wording on 1.
    if _same_words(bodies["=1"], bodies["other"], block.argument, 1):
        return None
    one = bodies["one"]
    # A "one" that writes the count (and no fixed digit of its own) reads right for 0 as it is.
    keep = shows_number(one, block.argument) and not names_own_number(one, "one", block.argument)
    return "rename" if keep else "copy"


def overridden_choice(block: IcuBlock, pair: tuple[str, str], locale: str | None) -> str | None:
    """The earlier branch of an ``=N``/keyword pair, which gen-l10n overrides, or None when it is not safe to drop.

    gen-l10n gives ``=0``/``zero``, ``=1``/``one`` and ``=2``/``two`` one slot
    each and the LATER branch wins, so the earlier text is never shown:
    removing it changes nothing the app displays and ends the "overridden by a
    later plural part" warning, however the two texts are worded. This holds in
    every language (Persian, French, Filipino, German, Russian, ...), so no
    language table is consulted. The kept text must write the block's count as
    ``{argument}``: a kept text without it would show fixed words for every
    count the slot serves, and that is a decision for a person (stays left).
    *locale* is unused; it stays in the signature so the callers of the
    pair rules keep one shape.
    """
    order = [b.selector for b in block.branches]
    # Both members of the pair must be branches of this block (overlapping() guarantees it; a stray pair is refused).
    if any(sel not in order for sel in pair):
        return None
    # The earlier of the two is the overridden one; the later is what the app shows today.
    early, late = sorted(pair, key=order.index)
    kept = next(b.body for b in block.branches if b.selector == late)
    # The kept text must carry the count placeholder, or the repaired message would show fixed words for the slot.
    if not shows_number(kept, block.argument):
        return None
    return early


def split_arguments(english: str | None) -> frozenset[str]:
    """Plural arguments whose English has ``=1`` and never ``=0``, at any depth.

    Only there may a translation gain an ``=0`` (``icu._selectors``). Empty for
    no English or one that does not parse, so nothing is split on a guess.
    """
    # Cheap test first: without an "=1" nothing can qualify.
    if not english or "=1" not in english:
        return frozenset()
    try:
        parsed = parse(english, ADAPTER)
    except SpanParseError:
        return frozenset()
    with_one: set[str] = set()
    with_zero: set[str] = set()
    pending = [parsed]
    while pending:
        for item in pending.pop().items:
            if not isinstance(item, IcuBlock):
                continue
            selectors = {b.selector for b in item.branches}
            # Only "plural" has the Flutter pairs.
            if item.icu_type == "plural" and "=1" in selectors:
                with_one.add(item.argument)
            # An English "=0" anywhere has its own words for 0, which a copy must not replace.
            if "=0" in selectors:
                with_zero.add(item.argument)
            pending += [b.body for b in item.branches]
    return frozenset(with_one - with_zero)


def _same_words(fixed: Parsed, other: Parsed, argument: str, number: int) -> bool:
    """True when *other* says what *fixed* says: the same text, or *argument* where *fixed* writes *number*.

    "1 file" and "{count} file" are the same words for ``number`` 1. Digits of
    any script count, and only one standalone number is replaced
    (``icu.own_number_at``): with none, or several, nothing is proven and the
    answer is False, so no text is removed on a guess.
    """
    text, wanted = _text(fixed), _text(other)
    # Both forms say the same thing: the app shows the same text whichever goes.
    if text == wanted:
        return True
    spans = own_number_at(fixed, number, standalone=True)
    # Zero or several numbers: which one stands for the count is not known.
    if len(spans) != 1:
        return False
    # Spans are offsets in the whole message; the body's own text starts at its first item.
    base = fixed.items[0].start
    start, end = (at - base for at in spans[0])
    return text[:start] + "{" + argument + "}" + text[end:] == wanted


def _text(body: Parsed) -> str:
    """A branch body as written (its items' own text, nested blocks included)."""
    return "".join(item.text for item in body.items)


def _edits(parsed: Parsed, text: str, locale: str | None, split_args: frozenset[str]) -> list[Edit]:
    """Every change that resolves an overlapping pair in *text*: a removed branch, or a ``one`` turned ``=0``.

    A pair with neither is left; the overlap check in ``extra_ranges`` then
    leaves the whole value alone.
    """
    out: list[Edit] = []
    for item in parsed.items:
        if not isinstance(item, IcuBlock):
            continue
        drop: set[str] = set()
        split: str | None = None
        # Same scope as the check: gen-l10n merges the pairs in "plural" only.
        if item.icu_type == "plural":
            for pair in overlapping([b.selector for b in item.branches]):
                chosen = pair_choice(item, pair, locale)
                if chosen is not None:
                    drop.add(chosen)
                    continue
                split = zero_split(item, pair, locale, split_args) or split
                # Fix: a differently worded =1/one pair (fa, fr, hi, bn) stayed on Problems although gen-l10n
                # already ignores the earlier branch; dropping it keeps the display and clears the warning.
                # Not when zero_split turns "one" into "=0" (that resolves the pair with a better text).
                if split is None:
                    early = overridden_choice(item, pair, locale)
                    if early is not None:
                        drop.add(early)
        for branch in item.branches:
            # branch.start is just after "{"; walk back over the spacing to the selector.
            pos = branch.start - 1
            while text[pos - 1].isspace():
                pos -= 1
            pos -= len(branch.selector)
            turned = branch.selector == "one"
            # "one" becomes "=0" with the "other" text: the whole body is replaced, so nothing inside it is edited.
            if turned and split == "copy":
                other = next(b.body for b in item.branches if b.selector == "other")
                out.append((pos, branch.end, "=0{" + _text(other)))
                continue
            if branch.selector not in drop:
                # Only the selector changes; blocks nested in the kept text are still fixed below.
                if turned and split == "rename":
                    out.append((pos, pos + len(branch.selector), "=0"))
                out += _edits(branch.body, text, locale, split_args)
                continue
            # The spacing before the selector belongs to the removed branch, so no double space stays.
            while text[pos - 1].isspace():
                pos -= 1
            # branch.end is the branch's closing brace, which goes too. A removed branch is cut whole, so
            # blocks nested in it need no edit of their own.
            out.append((pos, branch.end + 1, ""))
    return out


def extra_ranges(value: str, locale: str | None, english: str | None = None) -> list[Edit]:
    """The edits to *value* in language *locale*, or ``[]`` when it has no overlap or cannot be fixed safely.

    *english* is the source text; without it only removals are offered, since
    whether an ``=0`` may be added depends on the English (``split_arguments``).
    """
    # Cheap test first: most texts have no plural at all.
    if "plural" not in value:
        return []
    try:
        parsed = parse(value, ADAPTER)
    except SpanParseError:
        # A message that does not parse is a different defect; nothing is guessed about it.
        return []
    edits = sorted(_edits(parsed, value, locale, split_arguments(english)))
    if not edits:
        return []
    try:
        after = parse(cut(value, edits), ADAPTER)
        # The result must still parse and be clean, or the value is left for a person.
        if selector_overlaps(after):
            return []
        # Nor may the change leave an "=N" text shown for other counts that was not so before (a safety net:
        # pair_choice keeps "=N" only where its keyword served nothing more).
        # Only "=N" findings count here: a keyword left with a literal number after an identical "=N" was cut
        # shows the same text as before, and the check then flags that keyword on its own row.
        if locale and not _exact_details(after, locale) <= _exact_details(parsed, locale):
            return []
    except SpanParseError:
        return []
    return edits


def _exact_details(parsed: Parsed, locale: str) -> set[str]:
    """Details of the shared-form findings about "=N" branches (not those about keyword forms)."""
    return {f.detail for f in exact_spread(parsed, locale) if f.branch[-1].rsplit(":", 1)[1].startswith("=")}


def left_for_hand(value: str, locale: str | None, ranges: list[Edit] | None = None,
                  english: str | None = None) -> bool:
    """True when *value* holds an overlapping pair the fix leaves alone (no safe change): a hand edit.

    *ranges* is ``extra_ranges(value, locale, english)`` when the caller already has it, so a file scan
    works out each value's edits once instead of again here.
    """
    # Cheap test first: most texts have no plural at all.
    if "plural" not in value:
        return False
    # Worked out here only when the caller did not pass it.
    if ranges is None:
        ranges = extra_ranges(value, locale, english)
    # A value the fix changes is not left for a hand edit.
    if ranges:
        return False
    try:
        parsed = parse(value, ADAPTER)
    except SpanParseError:
        # A message that does not parse is reported by its own check.
        return False
    return bool(selector_overlaps(parsed))


def cut(text: str, ranges: list[Edit]) -> str:
    """*text* with the edits of *ranges* applied (sorted, not overlapping)."""
    # From the end, so earlier offsets stay valid.
    for start, end, new in reversed(ranges):
        text = text[:start] + new + text[end:]
    return text


def _raw_offsets(literal: str) -> list[int]:
    """Where each decoded character of a JSON string *literal* starts in it, plus the closing quote.

    Needed because the ranges are found in the decoded text while the cut is
    made in the file's own spelling, so escapes elsewhere stay as written.
    """
    out: list[int] = []
    pos, last = 1, len(literal) - 1
    while pos < last:
        out.append(pos)
        # A plain character is itself.
        if literal[pos] != "\\":
            pos += 1
            continue
        # A short escape such as \n or \" is two characters.
        if literal[pos + 1] != "u":
            pos += 2
            continue
        code = int(literal[pos + 2:pos + 6], 16)
        pos += 6
        # A surrogate pair is two \u escapes that decode to one character.
        if 0xD800 <= code < 0xDC00 and literal[pos:pos + 2] == "\\u" and 0xDC00 <= int(literal[pos + 2:pos + 6], 16) < 0xE000:
            pos += 6
    out.append(last)
    return out


def cut_literal(literal: str, ranges: list[Edit]) -> str:
    """The JSON string *literal* with the decoded *ranges* applied; ValueError if the result differs."""
    value = safe_read.loads(literal, "plural_forms.cut_literal")
    at = _raw_offsets(literal)
    # One offset per decoded character, or the mapping cannot be trusted.
    if len(at) != len(value) + 1:
        raise ValueError("string literal offsets do not match its text")
    # Inserted text is escaped as JSON needs it (quotes, line breaks); its letters stay as they are.
    new = cut(literal, [(at[start], at[end], json.dumps(text, ensure_ascii=False)[1:-1])
                        for start, end, text in ranges])
    # Proof that the cut in the file's spelling equals the cut in the text.
    if safe_read.loads(new, "plural_forms.cut_literal") != cut(value, ranges):
        raise ValueError("cut string does not read back as expected")
    return new


def _targets(project: ProjectRef) -> list[tuple[adapter_base.ResourceRef, adapter_base.ResourceRef | None]]:
    """``(language file, English file)`` for every ARB language file; the English template is never listed."""
    found: dict[str, tuple[adapter_base.ResourceRef, adapter_base.ResourceRef | None]] = {}
    english: set[str] = set()
    for res in project.config.resources:
        if res.adapter != ADAPTER:
            continue
        try:
            refs = get_adapter(ADAPTER).discover(project.root, res.cfg)
        except adapter_base.AdapterError as exc:
            raise ScanError(f"{project.name}/{res.name}: {exc}") from exc
        source = next((r for r in refs if r.is_source), None)
        for ref in refs:
            if ref.is_source:
                english.add(ref.path)
            else:
                # A file two resources list is read and written once.
                found.setdefault(ref.path, (ref, source))
    # A file any resource names as English is the template, however else it is listed.
    return [pair for path, pair in found.items() if path not in english]


def _english(project: ProjectRef, source) -> dict[str, str]:
    """``key -> English text`` of *source*; empty when there is no English file or it cannot be read."""
    if source is None:
        return {}
    try:
        return {e.key: e.english for e in get_adapter(ADAPTER).read(project.root, source, source)}
    except adapter_base.AdapterError:
        # Without English no "=0" is added and no source hash is recorded; removals still work.
        return {}


def _file_fix(project: ProjectRef, ref, source, english: dict[str, str], clock: _FileClock | None = None,
              on_text: TextProgress | None = None) -> FileFix | None:
    """The fix of one language file, or None when it has nothing to remove and nothing left for a hand edit.

    *clock* bounds the time (raises ``FileTooSlow``) and *on_text* hears each text before it is read; the exception
    carries the key and counts it stopped at (``args``) so the caller can name the text.
    """
    path = Path(project.root) / ref.path
    # A language that has no file yet has nothing to fix.
    if not path.is_file():
        return None
    try:
        original = path.read_bytes()
        # Fast pass with the C JSON reader: most files need no position-aware parse at all.
        plain = json.loads(original.decode("utf-8-sig"))
        if not isinstance(plain, dict):
            return None
        texts = [(k, v) for k, v in plain.items() if isinstance(v, str) and not k.startswith("@")]
        # Each value's edits are worked out once (each costs up to three parses and a spread check) and reused by
        # the left list, the fast pass and the position-aware pass below. Fix (review): it was computed up to
        # five times per text.
        # By key: the same translated text can have different English, which decides what may change.
        ranges_of = {}
        for done, (k, v) in enumerate(texts):
            # Before the text, so a stall is named by the text it is stuck in, not the one before it.
            if on_text:
                on_text(done, len(texts), ref.path, k)
            try:
                if clock:
                    clock.check()
                ranges_of[k] = extra_ranges(v, ref.locale, english.get(k))
            except FileTooSlow:
                # Name the stuck text for the card; the caller catches this and moves on to the next file.
                raise FileTooSlow(k, done, len(texts)) from None
        # Listed so the card can say how many stay for a hand edit, and the Problems rows stay theirs.
        left = tuple(k for k, v in texts if left_for_hand(v, ref.locale, ranges_of[k]))  # cheap: reuses ranges_of
        if not any(ranges_of.values()):
            # Nothing to write; the file is still listed when it has texts left for a hand edit.
            return FileFix(ref, source, original, original, (), left) if left else None
        # The adapter's own load also refuses duplicate keys and a wrong @@locale.
        doc: JsonDoc = get_adapter(ADAPTER).ADAPTER.load(project.root, ref)
    except (OSError, ValueError, adapter_base.AdapterError) as exc:
        raise ScanError(f"{ref.path}: {exc}") from exc
    text = doc.text
    values: list[tuple[str, str, str]] = []
    edits: list[tuple[int, int, str]] = []
    for member in doc.root.members:
        node = member.node
        # "@key" members are metadata, not texts.
        if member.key.startswith("@") or node.kind != "string":
            continue
        # The fast pass already worked out every key; the adapter reads the same file, so this is a lookup.
        ranges = ranges_of.get(member.key)
        if not ranges:
            continue
        try:
            literal = cut_literal(text[node.start:node.end], ranges)
        except ValueError as exc:
            raise ScanError(f"{ref.path}: {member.key}: {exc}") from exc
        edits.append((node.start, node.end, literal))
        values.append((member.key, node.value, cut(node.value, ranges)))
    if not edits:
        return FileFix(ref, source, original, original, (), left) if left else None
    # From the end, so the offsets of earlier values stay valid.
    for start, end, literal in reversed(edits):
        text = text[:start] + literal + text[end:]
    return FileFix(ref, source, original, (doc.bom + text).encode("utf-8"), tuple(values), left)


def scan(project: ProjectRef, progress: Progress | None = None, *, on_text: TextProgress | None = None,
         skipped: list[SkippedFile] | None = None, budget: float | None = None,
         clock: Callable[[], float] = time.monotonic, log: Callable[[str], None] | None = None,
         wait: Callable[[threading.Event, float], bool] = lambda event, seconds: event.wait(seconds),
         locales: list[str] | None = None) -> list[FileFix]:
    """Every language file with texts to fix or left for a hand edit, in path order; writes nothing.

    A file with only texts left (``values`` empty) is never written by ``apply``.
    A file that passes *budget* seconds is left out and added to *skipped* (when given), and the scan goes on with
    the next file: one slow file must not take the time of all the others. Without *skipped* a slow file is still
    left out, so a caller that does not care keeps working. *wait* is how the scan waits for a file's worker (tests
    pass a fake so no real time is spent). *log* hears one line per abandoned worker (file, seconds, text) so a
    leaked thread is visible in the run's log; after ``MAX_ABANDONED`` of them no further file is started.
    """
    # Read at call time (not as a default) so a caller or test can change FILE_BUDGET_S for one run.
    budget = FILE_BUDGET_S if budget is None else budget
    # Named languages narrow the files themselves, so nothing else is even read; none named is every language.
    targets = sorted((pair for pair in _targets(project) if not locales or pair[0].locale in locales),
                     key=lambda pair: pair[0].path)
    out = []
    # Each English file is read once, however many languages it serves.
    sources: dict[str, dict[str, str]] = {}
    abandoned = 0
    for done, (ref, source) in enumerate(targets):
        # Cap on leaked workers: stop starting files that could leave another one running, and say so per file.
        if budget > 0 and abandoned >= MAX_ABANDONED:
            if skipped is not None:
                skipped.append(SkippedFile(ref.path, ref.locale, "", 0, 0, float(budget), not_started=True))
            continue
        if progress:
            progress(done, len(targets), ref.path)
        path = source.path if source is not None else ""
        if path not in sources:
            sources[path] = _english(project, source)
        try:
            if budget > 0:
                # Worker thread + abandon on timeout: see _run_bounded (no async exceptions, so no race).
                found = _run_bounded(lambda bound, heard: _file_fix(project, ref, source, sources[path], bound, heard),
                                     budget, clock, on_text, wait)
            else:
                # No bound requested: read inline, exactly as before the bound existed.
                found = _file_fix(project, ref, source, sources[path], None, on_text)
        except FileTooSlow as slow:
            # Fix: a text that never returns used to hold the whole check; the file is flagged with the text it
            # stopped in and the others are still read. args are (key, done, total); empty when no text had started.
            key, texts_done, total = slow.args if len(slow.args) == 3 else ("", 0, 0)
            # Only a worker that never answered is still running; a cooperative stop (check between texts) ended it.
            if getattr(slow, "abandoned", False):
                abandoned += 1
                if log:
                    log(f"plural forms: gave up on {ref.path} after {float(budget):g} s in text {key or '(none yet)'}; "
                        f"its worker thread is left running ({abandoned} of {MAX_ABANDONED} allowed)")
            if skipped is not None:
                skipped.append(SkippedFile(ref.path, ref.locale, str(key), int(texts_done), int(total), float(budget)))
            continue
        if found:
            out.append(found)
    return out


# The prefix of an apply's run id (the backup folder's name, made by file_undo), so the backup list says what wrote it.
RUN_PREFIX = "plural-forms"



def _record(project: ProjectRef, fix: FileFix, run_id: str) -> None:
    """Provenance of each changed value (tier ``rule``: fixed rules, no model).

    A protected (human) value keeps its own record: a rule record on top would
    claim a machine made the person's text.
    """
    protected = ProtectedStore.for_project(project.root)
    # Without English the record is still written, only without the source hash.
    english = _english(project, fix.source)
    who = prov.Provenance(tier="rule", engine=ENGINE_NAME, model=None, model_digest=None, prompt_version=None,
                          validator_version=VALIDATOR_VERSION, actor="engine")
    for key, before, after in fix.values:
        sid = StringId(fix.ref.path, key, fix.ref.locale)
        if protected.protection(sid) is not None:
            continue
        source_hash = value_hash(english[key]) if key in english else None
        prov.record(project.root, sid, who, after, before, run_id, source_hash=source_hash)


@dataclass(frozen=True)
class Result:
    """What ``apply`` did: the files written, the ones that failed and the backup folder."""

    written: tuple[FileFix, ...]
    failed: tuple[tuple[str, str], ...]   # (file path, reason)
    backup: str | None
    # The whole-file run Undo restores (``restore --run``); None when nothing was written or the record of what
    # the apply left could not be kept (then no Undo is offered: it could not tell a later change apart).
    backup_run: str | None = None
    # Files the fix did not read because they took too long: they are left as they are.
    skipped: tuple[SkippedFile, ...] = ()


def apply(project: ProjectRef, backup_root: Path, progress: Progress | None = None,
          log: Callable[[str], None] | None = None, locales: list[str] | None = None) -> Result:
    """``_apply_locked`` under the project's write lock: whole files are rewritten, so no other writer may be in them.

    A lock that stays busy writes nothing and is reported as a failed line, which the screen already shows.
    """
    try:
        with one_writer(project.root):
            return _apply_locked(project, backup_root, progress, log, locales)
    except RefusedWrite as exc:
        return Result((), ((project.name, str(exc)),), None)


def _apply_locked(project: ProjectRef, backup_root: Path, progress: Progress | None = None,
          log: Callable[[str], None] | None = None, locales: list[str] | None = None) -> Result:
    """Remove the extra forms from every language file, each backed up first and written in one step.

    The files are read again here, so nothing is written from an older
    preview. Raises ScanError before any write when a file cannot be read.
    """
    # Never into a read-only project, whatever the caller checked.
    if is_read_only(project.root):
        raise PermissionError(f"{project.name} is read only (protected)")
    skipped: list[SkippedFile] = []
    fixes = scan(project, progress, skipped=skipped, log=log, locales=locales)
    # A file listed only for its hand edits has nothing to write.
    todo = [fix for fix in fixes if fix.values]
    if not todo:
        return Result((), (), None, skipped=tuple(skipped))
    # Fix (plan 9.8, undo not confirm): the files were backed up one by one with no record of what the apply
    # left, so restore refused the run and the screen had to ask first. A whole-file run (file_undo) backs up
    # every file before the first write and records what each one holds after, so Undo puts the files back and
    # refuses when a later save changed one.
    try:
        run = file_undo.start(Path(backup_root), project.name, Path(project.root), [f.ref.path for f in todo], RUN_PREFIX)
    except BackupError as exc:
        # Invariant 4: no backup, no write. Every file says why.
        return Result((), tuple((f.ref.path, str(exc)) for f in todo), None, skipped=tuple(skipped))
    run_id = run.run_id
    written: list[FileFix] = []
    failed: list[tuple[str, str]] = []
    for fix in todo:
        path = Path(project.root) / fix.ref.path
        try:
            # Someone saved the file since it was read: writing would undo their change.
            if path.read_bytes() != fix.original:
                # Fix (review): this reason reaches the screen's notice, so it is a catalog line, not fixed English.
                failed.append((fix.ref.path, t("plural_forms.reason.changed")))
                continue
            atomic_write_bytes(path, fix.updated)
        except (BackupError, OSError) as exc:
            failed.append((fix.ref.path, str(exc)))
            continue
        try:
            _record(project, fix, run_id)
        except (OSError, ValueError, RuntimeError) as exc:
            # RuntimeError: a damaged history store (StoreReadError). Disk and history must agree: put the file back and say why.
            atomic_write_bytes(path, fix.original)
            failed.append((fix.ref.path, str(exc)))
            continue
        written.append(fix)
    if not written:
        return Result((), tuple(failed), None, skipped=tuple(skipped))
    backup_run: str | None = run_id
    try:
        # Only the written files are recorded: a file that failed was not changed, and Undo leaves it alone.
        file_undo.finish(replace(run, paths=tuple(f.ref.path for f in written)))
    except BackupError:
        # The files are written and backed up, but without the record Undo could overwrite a later save.
        backup_run = None
    return Result(tuple(written), tuple(failed), str(run.backup.folder.resolve()), backup_run, tuple(skipped))
