"""Prompt leaks and think or control tokens in a value (plan 3.10, WS03 task 6).

A leak is wording from a translation prompt, or a known back-translation of
it, that the model copied into its answer. Matching is case-insensitive
and only counts phrases English lacks, so a UI string that really says
"Strict rules" is not flagged.

Also here: ``tag.invented`` (a tag English lacks that is not ASCII markup),
added in validator version 8. Chat-style "**" commentary is
``garble.commentary``'s finding (``leak.commentary``).
"""
from __future__ import annotations

import re
from collections import Counter

from .findings import Finding, finding

# Phrases from Saropa prompts and their known back-translations. Sources:
# plan 3.10 (厳格なルール, 엄격한 규칙, "Strict rules"), plan 3.6 prompt
# contract, plan 3.3 T15 ("preserve message placeholders such as"), and the
# benchmark's list (scripts/.shared/bench/checks.py LEAK_PHRASES, copied,
# not imported, because WS15 re-scores the benchmark with hub code).
LEAK_PHRASES: tuple[str, ...] = (
    "Strict rule", "厳格なルール", "엄격한 규칙", "严格规则", "嚴格規則",
    "English source string", "Return only the translation", "fixed elements",
    "Copy each one exactly", "Translate every other word", "Translate the English UI text",
    "preserve message placeholders", "placeholder tokens", "ICU MessageFormat",
    "直接输出翻译结果", "不要进行任何解释", "【源文】", "【约束要求】", "【硬性要求】", "【注意】",
    "只输出译文", "严格遵循所有约束要求",
)
_LOWER = tuple(p.lower() for p in LEAK_PHRASES)

# Think blocks and chat-template control tokens (plan 3.10 hard list),
# plus "/no_think" and [INST] markers seen in older pipelines.
_CONTROL = re.compile(r"</?think>|<\|[A-Za-z_]+\|>|\[/?INST\]|/no_think")

# The control tokens a model echoes into its answer (``/no_think``, ``<|im_end|>``, ``<|endoftext|>``, [INST]).
# Think tags are not here: they wrap reasoning text, which a strip of the tag alone would leave behind, so a
# think block stays a hard finding (leak.think_token) and is retried, never silently trimmed.
_ECHOED_TOKEN = re.compile(r"<\|[A-Za-z_]+\|>|\[/?INST\]|/no_think")


# A run of one or more tokens (spaces between them allowed) with the spaces and tabs around the run, so
# "a /no_think <|im_end|> b" is one cut and leaves one space.
_ECHOED_WITH_SPACE = re.compile(
    r"([ \t]*)((?:" + _ECHOED_TOKEN.pattern + r")(?:[ \t]*(?:" + _ECHOED_TOKEN.pattern + r"))*)([ \t]*)")


def control_token_edits(text: str, english: str = "") -> list[tuple[int, int, str]]:
    """``(start, end, replacement)`` for each run of echoed control tokens in *text* that *english* lacks.

    Only the exact tokens above (a UI string that really shows "/no_think" keeps it, with any run it
    belongs to). Each run goes with the spaces and tabs touching it, leaving one space when words stood
    on both sides ("a /no_think b" gives "a b"); newlines and every other character are untouched, so
    placeholders, markup and user text survive. One place for the rule: the engine path strips with it
    and the repair of a stored value (``repair.fixes.control_token_fix``) edits with it.
    """
    allowed = set(_ECHOED_TOKEN.findall(english))
    edits: list[tuple[int, int, str]] = []
    for match in _ECHOED_WITH_SPACE.finditer(text):
        # English shows one of these tokens itself: it is part of the text, not an echo.
        if allowed & set(_ECHOED_TOKEN.findall(match.group(2))):
            continue
        before, after = text[:match.start()], text[match.end():]
        # Edge of the text or of a line: nothing to separate. Between two words: one space.
        joined = bool(before) and not before.endswith("\n") and bool(after) and not after.startswith("\n")
        edits.append((match.start(), match.end(), " " if joined and (match.group(1) or match.group(3)) else ""))
    return edits


def strip_control_tokens(text: str, english: str = "") -> str:
    """*text* without echoed control tokens, before it is judged or written (see ``control_token_edits``).

    Done by the engine path on a raw reply, so a model that appends a token still gives a clean
    translation. The validators never repair: a token in a stored value is still flagged
    (``leak.think_token``) and fixed by the repair command, with a backup.
    """
    out, pos = [], 0
    for start, end, replacement in control_token_edits(text, english):
        out += [text[pos:start], replacement]
        pos = end
    return "".join(out) + text[pos:]


# Any angle-bracket tag: an optional "/", a name with no space, "/", "|" or
# bracket, optional attributes, an optional self-closing "/". "<|...|>"
# tokens are leak.think_token's, so a name never starts with "|".
_ANY_TAG = re.compile(r"</?[^\s<>/|][^\s<>/]*(?:\s[^<>]*)?/?>")
# The ASCII markup shape the span parser reads as html (hub/spans/parser.py,
# "html"); parity.count already counts those, so they are not repeated here.
_ASCII_HTML = re.compile(r"</?[A-Za-z][A-Za-z0-9]*(?:\s[^<>]*)?/?>")


def invented_tags(english: str, value: str) -> list[Finding]:
    """tag.invented (hard): a tag English lacks that the markup parity check cannot see.

    Fix for a consumer report: an engine wrote a tag of its own into an ARB
    value. Tags in the ASCII markup shape are spans, so parity.count already
    refuses a new one; a tag with a translated or non-ASCII name ("<ब>") or a
    model byte token ("<0x0A>") is plain text to the parser and passed. Only
    copies beyond English's own count are reported.
    """
    def tags(text: str) -> Counter:
        """Tags of *text* outside the ASCII markup shape, counted."""
        return Counter(m for m in _ANY_TAG.findall(text) if not _ASCII_HTML.fullmatch(m))

    extra = tags(value) - tags(english)
    if not extra:
        return []
    return [finding("tag.invented", "tags English lacks: " + ", ".join(sorted(extra)),
                    actual=sum(extra.values()))]


def check(english: str, value: str) -> list[Finding]:
    """leak.prompt and leak.think_token for one value."""
    out: list[Finding] = []
    low_en, low_tr = english.lower(), value.lower()
    hits = [p for p, low in zip(LEAK_PHRASES, _LOWER) if low in low_tr and low not in low_en]
    if hits:
        out.append(finding("leak.prompt", "prompt wording in value: " + ", ".join(repr(h) for h in hits),
                           actual=len(hits)))
    tokens = sorted(set(_CONTROL.findall(value)) - set(_CONTROL.findall(english)))
    if tokens:
        out.append(finding("leak.think_token", "control tokens in value: " + ", ".join(tokens), actual=len(tokens)))
    return out
