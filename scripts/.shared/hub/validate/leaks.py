"""Prompt leaks and think or control tokens in a value (plan 3.10, WS03 task 6).

A leak is wording from a translation prompt, or a known back-translation of
it, that the model copied into its answer. Matching is case-insensitive
and only counts phrases English lacks, so a UI string that really says
"Strict rules" is not flagged.
"""
from __future__ import annotations

import re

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
