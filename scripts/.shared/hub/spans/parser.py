"""The hub's one placeholder parser: source string to runs and protected spans (plan 3.5).

Source: the positional scanner design comes from the benchmark tokenizer
``scripts/.shared/bench/spans.py`` (copied and extended, not imported,
because WS15 re-scores the benchmark with this code). Extensions over the
benchmark: structural ICU with branch bodies, ``#`` and apostrophe quoting,
``md_bold``, linked partner ids, URLs that keep balanced parentheses,
``command:`` and domain kinds, and mark-aware word boundaries for
do-not-translate terms.

It is one left-to-right scanner, not a chain of regex passes: at each
position the kinds are tried in priority order and the first match is
taken, so a code span that contains ``{filePath}`` is one ``code`` span and
the brace inside it is not counted twice.
"""
from __future__ import annotations

import functools
import re
import unicodedata
from collections.abc import Sequence
from dataclasses import dataclass

from . import brand_list, icu
from .icu import SpanParseError
from .model import IcuBlock, IcuBranch, Parsed, Run, Span
from .profiles import Profile, get_profile

# Priority table for the single-token kinds (plan 3.5 order after ICU). The
# markdown kinds sit between code and command_uri; they are paired, so the
# scanner handles them in ``_markdown_at`` instead of this table.
_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    # {name}, {0}, {a.b}, { name }, and simple typed ICU arguments such as
    # {n, number} or {d, date, short}, which have no branches.
    ("brace", re.compile(
        r"\{\s*[A-Za-z0-9_]+(?:\.[A-Za-z0-9_]+)*\s*"
        r"(?:,\s*(?:number|date|time|spellout|ordinal|duration)\s*(?:,[^{}]*)?)?\}")),
    # ${x}, $name, $_keyword. "$(" is a codicon and "$5" is money, so a
    # letter or underscore must follow the dollar.
    ("dollar", re.compile(r"\$\{[A-Za-z_][A-Za-z0-9_]*\}|\$[A-Za-z_][A-Za-z0-9_]*")),
    # %s, %d, %1$s, %.2f. Not after a word character or "%", and not followed
    # by a letter, so "50%ige" and "{pct}% scanned" are not tokens (plan 3.2).
    ("printf", re.compile(r"(?<![\w%])%(?:\d+\$)?[-+0#]?\d*(?:\.\d+)?[sdifuxXc@](?![A-Za-z])")),
    # $(warning), $(sync~spin).
    ("codicon", re.compile(r"\$\([a-z0-9-]+(?:~spin)?\)")),
    # saropa.com markup pairs; the kind (open or close) is decided below.
    ("markup", re.compile(r"\[\[/?[A-Za-z0-9]+\]\]")),
    # HTML tags with optional attributes; the kind is decided below.
    ("html", re.compile(r"</?[A-Za-z][A-Za-z0-9]*(?:\s[^<>]*)?/?>")),
    ("html_entity", re.compile(r"&(?:[A-Za-z][A-Za-z0-9]*|#\d+|#[xX][0-9A-Fa-f]+);")),
    ("code", re.compile(r"`[^`\n]+`")),
    # command:ext.id with optional ?args; not inside a word ("subcommand:x").
    ("command_uri", re.compile(r"(?<!\w)command:[A-Za-z0-9_.\-]+(?:\?[^\s)\]]*)?")),
    # Braces, square brackets and backticks end a URL: they open a token,
    # close an ICU branch or a markdown link text, and never belong to an
    # address in these catalogs.
    # The host cannot start with a hyphen or dot. Fix (false positive): German "https://-Link" ("an https:// link")
    # was read as a URL the English lacked, while the English bare "https://" is plain text.
    ("url", re.compile(r"(?:https?|ftp)://(?![-.])[^\s<>\"'`{}\[\]]+")),
    ("email", re.compile(r"(?<![\w.%+-])[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)*\.[A-Za-z]{2,}")),
    # Bare domains with a listed top-level domain (plan 3.5 "listed domain"),
    # with an optional path ("github.com/saropa"), which is an address too.
    # Lowercase TLDs only, so "File.Com" style words in titles stay text.
    ("domain", re.compile(
        r"(?<![\w@./:-])(?:[A-Za-z0-9](?:[A-Za-z0-9-]*[A-Za-z0-9])?\.)+"
        r"(?:com|org|net|dev|io|app|ai|edu|gov|info)(?![\w-]|\.[A-Za-z0-9])"
        r"(?:/[^\s<>\"'`{}\[\]]*)?")),
)
_NEWLINE = re.compile(r"\r\n|\n|\r|\\n")
# Edge whitespace: space, tab, no-break space, ideographic space, thin and
# narrow no-break space. Newlines are their own kind (count kept, plan 3.8).
_EDGE_WS = " \t 　  "
_LEAD_WS = re.compile(f"[{_EDGE_WS}]+")
_TRAIL_WS = re.compile(f"[{_EDGE_WS}]+$")
# A full markdown link; its "[" and "](target)" become linked spans.
_MD_LINK = re.compile(r"\[(?!\[)([^\[\]\n]+)\](\((?:[^()\s]|\([^()\s]*\))+\))")
# **bold**: no space just inside the markers, no newline, no nested "**".
_MD_BOLD = re.compile(r"\*\*(?=\S)(?:(?!\*\*)[^\n])+?(?<=\S)\*\*")
# Trailing characters a URL or command: URI ends before (plan 3.2 URL rule).
_URL_TRAIL = ".,;:!?'\"*"
_HTML_VOID = frozenset({"br", "hr", "img", "wbr", "input", "meta", "link", "area", "source"})
_TAG_NAME = re.compile(r"</?([A-Za-z][A-Za-z0-9]*)")


def _trim_url(value: str) -> str:
    """Drop trailing punctuation and an unbalanced closing parenthesis from a URL match.

    A closing ``)`` stays when the URL opened one, so
    ``https://en.wikipedia.org/wiki/Dart_(language)`` keeps its parenthesis
    while ``(see https://x.dev)`` loses it.
    """
    while value:
        last = value[-1]
        # Sentence punctuation always goes; ")" only when it closes nothing
        # the URL opened.
        if last in _URL_TRAIL or (last == ")" and value.count(")") > value.count("(")):
            value = value[:-1]
        else:
            break
    return value


def blocks_dnt(ch: str) -> bool:
    """True when *ch* next to a do-not-translate term means the term is part of a longer word.

    Mark-aware: a combining mark (``Saropa`` + U+0308) continues the word, so
    the term does not match. Latin letters and digits continue it too
    ("Saropas", "Dart2"). A letter of another script does not: Japanese
    "Saropaの" or Korean "Saropa는" attach particles directly, and the term
    must still count there.

    Public because the benchmark tokenizer (``bench/spans.py``) applies the
    same boundary rule; the rule lives only here.
    """
    if ch == "_" or ch.isdigit():
        return True
    if unicodedata.category(ch).startswith("M"):
        return True
    if ch.isalpha():
        # Only Latin letters extend a Latin term; ASCII letters are Latin too.
        return ch.isascii() or "LATIN" in unicodedata.name(ch, "")
    return False


@dataclass
class _Ctx:
    """Per-call parser state: the profile, the do-not-translate index and the id counter."""

    profile: Profile
    # First character -> terms starting with it, longest first.
    dnt_index: dict[str, tuple[str, ...]]
    patterns: tuple[tuple[str, re.Pattern[str]], ...]
    next_id: int = 1

    def new_id(self) -> int:
        """Hand out the next span id (1-based, source order across all depths)."""
        value = self.next_id
        self.next_id += 1
        return value


class _NextMatch:
    """Where each single-token pattern next matches in ``source[:limit]``, found by one search per match.

    Fix for slow project checks: the scanner called every pattern's
    ``match`` at every character of every text, though almost no position
    starts a token.
    ``pattern.search(source, p, limit)`` tries ``match`` at p, p+1, ... in C
    and stops at the first success, so the match it returns at q is the one
    ``pattern.match(source, q, limit)`` gives, and no position in [p, q)
    matches. Keeping that leftmost match per pattern answers "does this
    pattern match at pos" without a call while pos is before it.

    Valid only while positions only grow, as they do within one ``_scan``
    level (each level gets its own instance, with its own limit).
    """

    __slots__ = ("_source", "_limit", "_patterns", "_found", "_low")

    # Stand-in start of a pattern with no match left before the limit.
    _NEVER = float("inf")

    def __init__(self, source: str, limit: int, patterns: tuple[tuple[str, re.Pattern[str]], ...]) -> None:
        """Search every pattern from the start of nothing yet; the first ``at`` call searches."""
        self._source = source
        self._limit = limit
        self._patterns = patterns
        # Per pattern: its leftmost match at or after the last searched position, or None when it has none.
        self._found: list = [None] * len(patterns)
        # Lowest start of any kept match; -1 forces the first refresh.
        self._low: float = -1

    def _refresh(self, pos: int) -> None:
        """Search again every pattern whose kept match starts before *pos* (or was never searched)."""
        low = self._NEVER
        for index, (_kind, pattern) in enumerate(self._patterns):
            found = self._found[index]
            # A pattern never searched (None) or whose kept match is behind pos needs a new search.
            # A kept "no match" (False) stays: nothing matches after the position it was searched from.
            if found is None or (found is not False and found.start() < pos):
                found = pattern.search(self._source, pos, self._limit) or False
                self._found[index] = found
            # The earliest start of any pattern bounds where the scanner must look again.
            if found is not False and found.start() < low:
                low = found.start()
        self._low = low

    def possible(self, pos: int) -> bool:
        """False when no pattern can match at *pos*: every kept match starts after it."""
        # Fast path: before the earliest kept match nothing can start (no refresh needed).
        if pos < self._low:
            return False
        self._refresh(pos)
        return pos >= self._low

    def at(self, index: int, pos: int):
        """The match of pattern *index* at *pos* (as ``pattern.match`` gives it), or None.

        Call only after :meth:`possible` for the same *pos*, so every kept
        match starts at or after *pos*.
        """
        found = self._found[index]
        # Only a kept match that starts exactly here is a match at pos.
        return found if found is not False and found.start() == pos else None


@functools.lru_cache(maxsize=64)
def _dnt_index(terms: tuple[str, ...]) -> dict[str, tuple[str, ...]]:
    """Index terms by first character, longest first, so the scanner tries few terms per position.

    Kept per term list: every parse of a project check uses the same one, and
    the callers only read the result.
    """
    index: dict[str, list[str]] = {}
    # Empty terms would match everywhere; duplicates add nothing.
    for term in sorted({t for t in terms if t}, key=len, reverse=True):
        index.setdefault(term[0], []).append(term)
    return {k: tuple(v) for k, v in index.items()}


def parse(text: str, profile: str = "generic", dnt_terms: Sequence[str] = (), *, project: str | None = None) -> Parsed:
    """Split *text* into runs and protected spans under *profile*.

    *dnt_terms* are project additions to the shared do-not-translate list
    (``brand_list.effective``: shipped list plus the tool-wide setting). Raises ``SpanParseError`` when the profile is
    ICU and the message is not valid ICU (never guess, plan 3.7 item 1), and
    ValueError for an unknown profile.

    *project* names the registered project whose stored brand layers apply (terms the developer accepted, shipped
    terms switched off for it); None gives the tool-wide list only.
    """
    prof = get_profile(profile)
    patterns = tuple((k, p) for k, p in _PATTERNS if _kind_on(prof, k))
    # Fix: the tool-wide do_not_translate setting never reached the parser, so a term the developer added there was
    # neither masked before a model call nor counted by dnt.count. The one resolver now supplies shipped defaults
    # plus that setting; the project's own terms still come in through *dnt_terms*.
    # Fix: accepted and switched-off terms of a project never reached the parser (only the tool-wide list did);
    # *project* now selects those layers, so a switched-off default is no longer masked or counted for it.
    terms = (*brand_list.effective(brand_list.SCOPE_PARSER, project=project), *dnt_terms) if "dnt" in prof.kinds else ()
    ctx = _Ctx(prof, _dnt_index(terms), patterns)
    items = _scan(text, 0, len(text), ctx, in_plural=False)
    return Parsed(text, prof.name, items)


def _kind_on(prof: Profile, table_kind: str) -> bool:
    """Whether a table entry is on; "markup" and "html" stand for their open/close kinds."""
    if table_kind == "markup":
        return "markup_open" in prof.kinds
    if table_kind == "html":
        return "html_open" in prof.kinds
    return table_kind in prof.kinds


def _scan(source: str, start: int, end: int, ctx: _Ctx, in_plural: bool) -> tuple:
    """Items for ``source[start:end]`` (one message level); offsets stay absolute."""
    kinds = ctx.profile.kinds
    quoting = "icu_quote" in kinds
    # Spans are collected as [id, kind, text, start, end, partner] lists and
    # frozen at the end, because a partner id is known only after its close.
    out: list = []
    run_start: int | None = None
    # Close positions found by a paired look-ahead: pos -> (kind, text, open id).
    pending: dict[int, tuple[str, str, int]] = {}

    def flush(pos: int) -> None:
        """Close the open text run, if any, at *pos*."""
        nonlocal run_start
        if run_start is not None and pos > run_start:
            out.append(Run(source[run_start:pos], run_start, pos))
        run_start = None

    def emit(kind: str, s: int, e: int, partner: int | None = None) -> int:
        """Append a span for ``source[s:e]`` and return its id."""
        flush(s)
        sid = ctx.new_id()
        out.append([sid, kind, source[s:e], s, e, partner])
        return sid

    body_start, body_end = start, end
    lead = _LEAD_WS.match(source, start, end) if "lead_ws" in kinds else None
    if lead:
        emit("lead_ws", start, lead.end())
        body_start = lead.end()
    trail = _TRAIL_WS.search(source, body_start, end) if "trail_ws" in kinds else None
    # A whitespace-only string has one edge (the lead), not two overlapping ones.
    if trail and trail.start() < body_start:
        trail = None
    if trail:
        body_end = trail.start()

    pos = body_start
    # One finder per level: its limit is this level's body end, and positions only grow in this loop.
    finder = _NextMatch(source, body_end, ctx.patterns)
    while pos < body_end:
        ch = source[pos]
        # A close found by a paired look-ahead (markdown link target, bold).
        if pos in pending:
            kind, text, open_id = pending.pop(pos)
            emit(kind, pos, pos + len(text), partner=open_id)
            pos += len(text)
            continue
        # ICU block: highest priority, parsed structurally.
        if ch == "{" and "icu" in kinds and icu.ICU_START.match(source, pos, body_end):
            flush(pos)
            pos = _icu_block(source, pos, body_end, ctx, out)
            continue
        # "#" is the formatted number only directly inside a plural branch.
        if ch == "#" and in_plural and "icu_pound" in kinds:
            emit("icu_pound", pos, pos + 1)
            pos += 1
            continue
        # ICU apostrophe quoting, only where the format has it on.
        if ch == "'" and quoting:
            q = icu.quote_end(source, pos, body_end, in_plural)
            if q is not None:
                emit("icu_quote", pos, q)
                pos = q
                continue
        # Only where some pattern matches at pos is the table tried (see _NextMatch); elsewhere none can.
        matched = _match_at(source, pos, body_end, ctx, finder) if finder.possible(pos) else None
        if matched:
            kind, e = matched
            emit(kind, pos, e)
            pos = e
            continue
        # The two tests below are asked only where they can succeed: this loop runs once per
        # plain character of every text, and the calls themselves were a large share of it.
        md = _markdown_at(source, pos, body_end, kinds) if ch in "[*" else None
        if md:
            open_kind, open_end, close_kind, close_start, close_end = md
            open_id = emit(open_kind, pos, open_end)
            pending[close_start] = (close_kind, source[close_start:close_end], open_id)
            pos = open_end
            continue
        dnt_end = _dnt_at(source, pos, body_end, ctx) if ch in ctx.dnt_index else None
        if dnt_end:
            emit("dnt", pos, dnt_end)
            pos = dnt_end
            continue
        # Every form of _NEWLINE starts with one of these.
        nl = _NEWLINE.match(source, pos, body_end) if ch in "\r\n\\" and "newline" in kinds else None
        if nl:
            emit("newline", pos, nl.end())
            pos = nl.end()
            continue
        # Plain text: extend (or open) the current run.
        if run_start is None:
            run_start = pos
        pos += 1
    flush(body_end)
    if trail:
        emit("trail_ws", trail.start(), end)

    items = _link_pairs(out)
    if ctx.profile.icu:
        _check_braces(items)
    return items


def _icu_block(source: str, pos: int, limit: int, ctx: _Ctx, out: list) -> int:
    """Parse the ICU block at *pos*, append it to *out* and return the offset after it."""
    frame = icu.read_block(source, pos, limit, "icu_quote" in ctx.profile.kinds)
    # The block takes its id before any span inside its branches (source order).
    block_id = ctx.new_id()
    branches = []
    for selector, b_start, b_end in frame.branches:
        body_items = _scan(source, b_start, b_end, ctx, in_plural=frame.icu_type != "select")
        body = Parsed(source[b_start:b_end], ctx.profile.name, body_items)
        branches.append(IcuBranch(selector, body, b_start, b_end))
    out.append(IcuBlock(block_id, "icu", source[pos:frame.end], pos, frame.end, None,
                        frame.argument, frame.icu_type, frame.offset, tuple(branches)))
    return frame.end


def _match_at(source: str, pos: int, limit: int, ctx: _Ctx,
              finder: _NextMatch | None = None) -> tuple[str, int] | None:
    """(kind, end) of the highest-priority single-token span starting at *pos*, or None.

    With *finder* (built for the same source and limit, ``possible(pos)``
    already asked) each pattern's match is read from it instead of matched
    again; the result is the same, see :class:`_NextMatch`.
    """
    for index, (kind, pattern) in enumerate(ctx.patterns):
        # The finder's kept match equals pattern.match here; without one, match directly.
        m = pattern.match(source, pos, limit) if finder is None else finder.at(index, pos)
        if not m:
            continue
        value = m.group()
        if kind in ("url", "command_uri", "domain"):
            # Keep sentence punctuation and unbalanced brackets out of the address.
            value = _trim_url(value)
            # A scheme with nothing left after trimming is not a URL.
            if value.endswith(":"):
                continue
        elif kind == "markup":
            kind = "markup_close" if value.startswith("[[/") else "markup_open"
        elif kind == "html":
            kind = _html_kind(value)
            # A profile may have html_open on but html_self off; respect it.
            if kind not in ctx.profile.kinds:
                continue
        return kind, pos + len(value)
    return None


def _html_kind(tag: str) -> str:
    """html_close, html_self (``<br/>`` or a void element) or html_open."""
    if tag.startswith("</"):
        return "html_close"
    name = _TAG_NAME.match(tag).group(1).lower()
    if tag.endswith("/>") or name in _HTML_VOID:
        return "html_self"
    return "html_open"


def _markdown_at(source: str, pos: int, limit: int, kinds: frozenset[str]):
    """A markdown pair starting at *pos*: (open kind, open end, close kind, close start, close end)."""
    ch = source[pos]
    if ch == "[" and "md_marker" in kinds and "md_link_target" in kinds:
        m = _MD_LINK.match(source, pos, limit)
        # The target starts at the "]" that ends the link text.
        if m:
            return "md_marker", pos + 1, "md_link_target", m.start(2) - 1, m.end()
    if ch == "*" and "md_bold" in kinds:
        m = _MD_BOLD.match(source, pos, limit)
        if m:
            return "md_bold", pos + 2, "md_bold", m.end() - 2, m.end()
    return None


def _dnt_at(source: str, pos: int, limit: int, ctx: _Ctx) -> int | None:
    """End of the longest do-not-translate term at *pos* with word boundaries on both sides."""
    terms = ctx.dnt_index.get(source[pos])
    # No term starts with this character; also skips terms inside a word.
    if not terms or (pos > 0 and blocks_dnt(source[pos - 1])):
        return None
    for term in terms:
        e = pos + len(term)
        # Longest first; a shorter term may still match where a longer one
        # runs into a following letter ("Saropa Lintsx" still has "Saropa").
        if e <= limit and source.startswith(term, pos) and (e == len(source) or not blocks_dnt(source[e])):
            return e
    return None


def _pair_name(kind: str, text: str) -> str | None:
    """Key that links an open span to its close, or None for kinds paired by look-ahead."""
    if kind in ("markup_open", "markup_close"):
        return "markup:" + text.strip("[]/")
    if kind in ("html_open", "html_close"):
        return "html:" + _TAG_NAME.match(text).group(1).lower()
    return None


def _link_pairs(out: list) -> tuple:
    """Set partner ids for markup and HTML pairs, then freeze every span.

    A close pairs with the nearest earlier unpaired open of the same name.
    Mis-nesting is left for the validators (plan 3.8); the parser only
    records which halves belong together.
    """
    open_stack: list[list] = []
    for item in out:
        if not isinstance(item, list):
            continue
        name = _pair_name(item[1], item[2])
        if name is None:
            continue
        if item[1].endswith("_open"):
            open_stack.append(item)
            continue
        # Search from the top so the nearest open wins.
        for i in range(len(open_stack) - 1, -1, -1):
            if _pair_name(open_stack[i][1], open_stack[i][2]) == name:
                opener = open_stack.pop(i)
                opener[5] = item[0]
                item[5] = opener[0]
                break
    # Look-ahead pairs already carry the open id on the close; copy it back.
    by_id = {item[0]: item for item in out if isinstance(item, list)}
    for item in out:
        if isinstance(item, list) and item[1] in ("md_link_target", "md_bold") and item[5] is not None:
            by_id[item[5]][5] = item[0]
    frozen = []
    for item in out:
        frozen.append(Span(*item) if isinstance(item, list) else item)
    return tuple(frozen)


def _check_braces(items: tuple) -> None:
    """In an ICU format, a brace left in a text run is a syntax error (never guess)."""
    for item in items:
        if isinstance(item, Run) and ("{" in item.text or "}" in item.text):
            i = item.text.find("{") if "{" in item.text else item.text.find("}")
            raise SpanParseError(f"unmatched or invalid brace at {item.start + i}")

