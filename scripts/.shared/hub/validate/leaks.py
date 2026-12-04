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
