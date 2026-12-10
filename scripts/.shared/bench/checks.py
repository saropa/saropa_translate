"""Minimal hard and soft checks for benchmark outputs (plan 3.10, 5.9 E1a scope).

``check(english, translation, locale)`` returns every finding for one output.
Hard findings are the ones the plan's pass criteria count: span multiset
with counts, ICU parse and frame, residue, prompt leaks, control tokens,
empty, brace imbalance, edge whitespace, newline count, pair nesting.
Soft findings (length ratio, echo, wrong script) are reported only.

The finding IDs are stable strings because stored results are re-scored
later with the hub validators (plan 5.9): the report compares IDs, so a
renamed ID would silently change the comparison.
"""
from __future__ import annotations

import re
import unicodedata
from collections import Counter
from dataclasses import dataclass

from bench import icu
from bench import spans as sp
from hub.spans import SpanParseError
from hub.spans import parse as hub_parse
from hub.spans.pairing import by_argument
from hub.validate import cldr_plurals
# The hub's Flutter exact-form check, run on ARB answers (_exact_shared); aliased beside bench's own icu.
from hub.validate import icu as hub_icu

HARD = "hard"
SOFT = "soft"

# Residue forms from plan 3.2 ("Internal mask forms ... always residue if seen
# in output") plus this harness's own stand-ins, so a tag or sentinel the
# model mangled is caught after decode.
_RESIDUE = re.compile(
    r"ZZ\d+ZZ|(?<![A-Za-z])ZZ(?![A-Za-z])|(?<![A-Za-z])q\d+q(?![A-Za-z])|[﷐﷑]"
    r"|XBQ|VKZ|Bqavkz|_{1,2}\s?PH\d+_{1,2}|(?<![A-Za-z])PH\d+__|ПХ\d+|ПХО|⟦PH\d+⟧"
    r"|__SRO?PH\d+__|<B\d+>|⁇|</?g\d+>|<x\d+\s*/?>",
)
# Prompt leaks: phrases from our own prompts and known leaked back-translations
# (plan 3.10). Matched case-insensitively and only when English lacks them.
LEAK_PHRASES: tuple[str, ...] = (
    "Strict rule", "厳格なルール", "엄격한 규칙", "English source string", "Return only the translation",
    "fixed elements", "Copy each one exactly", "Translate every other word", "Translate the English UI text",
    "直接输出翻译结果", "不要进行任何解释", "【源文】", "【约束要求】", "【硬性要求】", "【注意】",
    "只输出译文", "严格遵循所有约束要求", "placeholder tokens", "ICU MessageFormat",
    # The ICU form instructions (adapters/base.icu_instructions).
    "exactly these forms", "只写这些形式",
    # The written-ordinal line of the same function.
    "write the ordinal numbers this way", "序数的写法",
)
# Control and think tokens a chat model can emit (plan 3.10 hard list).
_CONTROL = re.compile(r"</?think>|<\|im_start\|>|<\|im_end\|>|<\|endoftext\|>|<\|[a-z_]+\|>")

# Main script per non-Latin locale, as Unicode name prefixes; used only for
# the soft wrong-script finding.
_SCRIPT = {
    "ar": ("ARABIC",), "fa": ("ARABIC",), "ur": ("ARABIC",), "he": ("HEBREW",),
    "bn": ("BENGALI",), "hi": ("DEVANAGARI",), "th": ("THAI",),
    "ja": ("CJK", "HIRAGANA", "KATAKANA"), "zh": ("CJK",), "ko": ("HANGUL",),
    "ru": ("CYRILLIC",), "uk": ("CYRILLIC",),
}
# Span types compared outside ICU by the multiset rule. Edge whitespace and
# newlines get their own findings so the report can tell them apart.
_EDGE_TYPES = frozenset({"lead_ws", "trail_ws"})
_NEWLINE_TYPES = frozenset({"newline", "escaped_newline"})


@dataclass(frozen=True)
class Finding:
    """One defect in one output."""
    id: str
    severity: str
    detail: str

    def as_dict(self) -> dict:
        """JSON-ready form stored in results.jsonl."""
        return {"id": self.id, "severity": self.severity, "detail": self.detail}


def is_arb_row(row: dict) -> bool:
    """True when a test-set row came from a Flutter ARB file, whose plurals follow gen-l10n's rules.

    There ``=0``, ``=1`` and ``=2`` are the ``zero``, ``one`` and ``two`` forms, so the prompt
    must not ask for both and the checks must not require both (the hub rejects the pair).
    """
    return str((row.get("source") or {}).get("file", "")).endswith(".arb")


def check(english: str, translation: str | None, locale: str, flutter: bool = False) -> list[Finding]:
    """All findings for *translation* of *english* into *locale*; *flutter* for ARB rows (``is_arb_row``)."""
    if translation is None or not translation.strip():
        # Nothing else is meaningful on an empty answer.
        return [Finding("empty", HARD, "no translation returned")]
    found: list[Finding] = []
    en_spans = sp.tokenize(english)
    tr_spans = sp.tokenize(translation)
    found += _edges(en_spans, tr_spans)
    found += _multiset(en_spans, tr_spans)
    found += _nesting(en_spans, tr_spans)
    found += _icu(english, translation, en_spans, tr_spans, locale, flutter)
    found += _residue(english, translation)
    found += _leaks(english, translation)
    found += _control(english, translation)
    found += _braces(english, translation)
    found += _soft(english, translation, locale)
    return found


def hard(findings: list[Finding] | list[dict]) -> list:
    """Only the hard findings, from objects or stored dicts."""
    return [f for f in findings if (f.severity if isinstance(f, Finding) else f["severity"]) == HARD]


def _edges(en: list[sp.Span], tr: list[sp.Span]) -> list[Finding]:
    """Leading/trailing whitespace byte for byte, and newline count (plan 3.8)."""
    out = []
    for kind in ("lead_ws", "trail_ws"):
        want = next((s.text for s in en if s.type == kind), "")
        got = next((s.text for s in tr if s.type == kind), "")
        if want != got:
            out.append(Finding("edge_whitespace", HARD, f"{kind}: English {want!r}, got {got!r}"))
    for kind in _NEWLINE_TYPES:
        want = sum(1 for s in en if s.type == kind)
        got = sum(1 for s in tr if s.type == kind)
        if want != got:
            out.append(Finding("newline_count", HARD, f"{kind}: English {want}, got {got}"))
    return out


def _multiset(en: list[sp.Span], tr: list[sp.Span]) -> list[Finding]:
    """Every non-ICU span the same number of times, by type and exact bytes."""
    skip = _EDGE_TYPES | _NEWLINE_TYPES | {"icu"}
    want = sp.multiset(en, skip)
    got = sp.multiset(tr, skip)
    if want == got:
        return []
    parts = []
    for key in sorted(set(want) | set(got)):
        if want[key] != got[key]:
            parts.append(f"{key[1]!r} ({key[0]}) English {want[key]}, got {got[key]}")
    # Brand-count differences get their own ID: the plan lists them under
    # do-not-translate terms, and the report shows them separately.
    brand_only = all(k[0] == "brand" for k in (set(want) | set(got)) if want[k] != got[k])
    return [Finding("brand_count" if brand_only else "span_multiset", HARD, "; ".join(parts))]


def _nesting(en: list[sp.Span], tr: list[sp.Span]) -> list[Finding]:
    """Paired spans close after they open and nest as in English."""
    en_rel, en_ok = sp.nesting(en)
    tr_rel, tr_ok = sp.nesting(tr)
    # An English string that is itself badly nested cannot be held to the rule.
    if not en_ok:
        return []
    if not tr_ok or en_rel != tr_rel:
        return [Finding("pair_order", HARD, "paired spans out of order or nested differently")]
    return []


def _icu(english: str, translation: str, en_spans, tr_spans, locale: str, flutter: bool) -> list[Finding]:
    """ICU parse, frame and per-branch spans (plan 3.7 items 1, 3, 4, 6)."""
    en_icu = [s.text for s in en_spans if s.type == "icu"]
    tr_icu = [s.text for s in tr_spans if s.type == "icu"]
    # A translation that invents an ICU block where English had none is a
    # span difference; the multiset check skips icu spans, so report it here.
    if not en_icu:
        return [Finding("icu_skeleton", HARD, "ICU block added")] if tr_icu else []
    if len(en_icu) != len(tr_icu):
        return [Finding("icu_skeleton", HARD, f"English has {len(en_icu)} ICU block(s), got {len(tr_icu)}")]
    en_nodes: list[icu.Complex] = []
    for en_text in en_icu:
        try:
            en_nodes += icu.complex_nodes(icu.parse(en_text))
        except icu.IcuError as exc:
            # The source itself does not parse; record it once and stop.
            return [Finding("icu_source_unparsed", SOFT, str(exc))]
    out: list[Finding] = []
    tr_nodes: list[icu.Complex] = []
    for tr_text in tr_icu:
        try:
            tr_nodes += icu.complex_nodes(icu.parse(tr_text))
        except icu.IcuError as exc:
            out.append(Finding("icu_parse", HARD, str(exc)))
    # A block that did not parse is already reported; compare only the English
    # blocks that still have a partner, so it does not also count as a skeleton break.
    if len(tr_nodes) < len(en_nodes):
        unused = Counter((n.name, n.kind) for n in tr_nodes)
        partnered = []
        for node in en_nodes:
            # Each translated block can partner one English block of its name and kind.
            if unused[(node.name, node.kind)]:
                unused[(node.name, node.kind)] -= 1
                partnered.append(node)
        # A parsed block with no namesake (renamed argument) must still be reported,
        # so the full list is kept when the partners do not account for every block.
        if len(partnered) == len(tr_nodes):
            en_nodes = partnered
    out += _compare_complex(en_nodes, tr_nodes, locale, flutter)
    # ARB rows only: Flutter shows an "=N" text for its keyword's whole category (gen-l10n).
    if flutter:
        out += _exact_shared(translation, locale)
    return out


def _exact_shared(translation: str, locale: str) -> list[Finding]:
    """Hub ``icu.exact_form_shared`` for an ARB answer: a fixed-number text Flutter also shows for other counts.

    Fix (review): with the =N kept, ``required(..., flutter=True)`` drops its
    keyword, so a Russian "=1{один файл}" with no "one" passed here although
    Flutter shows it for 21 and 31 (French: for 0), and the hub rejects it.
    The hub's own function judges it, so request, check and re-score agree.
    """
    try:
        parsed = hub_parse(translation, "arb")
    except SpanParseError:
        # An answer the hub cannot parse is already icu_parse (or a skeleton finding) above.
        return []
    return [Finding("icu_exact_form_shared", HARD, f.detail) for f in hub_icu.exact_spread(parsed, locale)]


def _pair_key(node) -> tuple[str, str]:
    """Argument name and kind: what identifies a block's counterpart."""
    return (node.name, node.kind)


def _compare_complex(en_list, tr_list, locale: str, flutter: bool) -> list[Finding]:
    """Frame of each plural/select node and the spans of each branch, recursively."""
    # Order may change between languages; names, kinds, offsets and counts may not.
    # The ordering rule is shared with the hub validator, so the two cannot drift.
    en_list, tr_list = by_argument(en_list, _pair_key), by_argument(tr_list, _pair_key)
    if [(n.name, n.kind, n.offset) for n in en_list] != [(n.name, n.kind, n.offset) for n in tr_list]:
        return [Finding("icu_skeleton", HARD, "argument names, kinds or offsets changed")]
    out: list[Finding] = []
    for en_node, tr_node in zip(en_list, tr_list):
        en_br = dict(en_node.branches)
        tr_br = dict(tr_node.branches)
        if "other" not in tr_br:
            out.append(Finding("icu_skeleton", HARD, f"{tr_node.name}: no 'other' branch"))
        if en_node.kind == "select":
            # Select keywords are never translated (plan 3.7 item 6).
            if set(en_br) != set(tr_br):
                out.append(Finding("icu_skeleton", HARD, f"{tr_node.name}: select keywords changed"))
        else:
            out += _plural_selectors(en_node, en_br, tr_br, locale, flutter)
        for selector, tr_body in tr_br.items():
            # An added CLDR category is compared with English 'other' (plan 3.7 item 4).
            en_body = en_br.get(selector, en_br.get("other"))
            if en_body is None:
                continue
            out += _branch_spans(en_node, selector, en_body, tr_body, flutter)
            out += _compare_complex(icu.complex_nodes(en_body), icu.complex_nodes(tr_body), locale, flutter)
    return out


def _plural_selectors(node, en_br: dict, tr_br: dict, locale: str, flutter: bool) -> list[Finding]:
    """Explicit =N kept; a needed form that is missing fails; an extra form is only noted."""
    out = []
    en_exact = {s for s in en_br if s.startswith("=")}
    tr_exact = {s for s in tr_br if s.startswith("=")}
    # Fix (review): an ARB "=N" that Flutter also shows for other counts (Russian "=1": 21, 31; French "=1": 0)
    # is asked for as its keyword (adapters/base.icu_instructions, from hub.prompts.units), so the correct
    # answer "one{# файл}" failed here as a lost selector. The hub validator's own rule decides the swap.
    if flutter and node.kind == "plural":
        en_exact -= cldr_plurals.flutter_swapped(locale, sorted(en_exact), list(tr_br))
    if en_exact != tr_exact:
        out.append(Finding("icu_skeleton", HARD, f"{node.name}: explicit selectors {sorted(en_exact)} became {sorted(tr_exact)}"))
    # selectordinal uses the ordinal table, plural the cardinal one (WS15 task 6).
    ordinal = node.kind == "selectordinal"
    # A locale the table does not know cannot be judged: every CLDR name is allowed.
    allowed = cldr_plurals.categories(locale, ordinal) or icu.ALL_CATEGORIES
    named = {s for s in tr_br if not s.startswith("=")}
    # Not a CLDR category name at all: a translated or misspelled keyword.
    bad = sorted(named - icu.ALL_CATEGORIES)
    if bad:
        out.append(Finding("icu_category_invalid", HARD, f"{node.name}: {bad} are not plural categories"))
    # Owner ruling: an extra form the language does not use is never selected by
    # ICU, so it cannot show wrong text. A note, whether or not English had it.
    unused = sorted((named & icu.ALL_CATEGORIES) - allowed)
    if unused:
        out.append(Finding("icu_category_unused", SOFT, f"{node.name}: {unused} unused in {locale}"))
    # Owner ruling: a missing form the language needs fails. "Needed" is the hub
    # validator's rule (=N coverage and million-only categories are exempt).
    explicit = frozenset(int(s[1:]) for s in tr_exact)
    # Fix: without *flutter*, a Latvian ARB answer with only "=0" failed for lacking "zero", the same form there.
    missing = sorted((cldr_plurals.required(locale, explicit, ordinal, flutter) or frozenset()) - named)
    if missing:
        out.append(Finding("icu_category_missing", HARD, f"{node.name}: {locale} needs {missing}"))
    return out


def _branch_text(body: list) -> str:
    """Branch text with nested plural/select blocks removed (they are compared recursively)."""
    return "".join(icu.render([n]) for n in body if not isinstance(n, icu.Complex))


def _branch_spans(node, selector: str, en_body: list, tr_body: list, flutter: bool = False) -> list[Finding]:
    """Spans per branch match English, except the plural argument in category branches (and ARB ``=N`` ones)."""
    skip = _EDGE_TYPES | _NEWLINE_TYPES | {"icu"}
    want = sp.multiset(sp.tokenize(_branch_text(en_body)), skip)
    got = sp.multiset(sp.tokenize(_branch_text(tr_body)), skip)
    # Fix (review): in an ARB plural an "=N" text kept as "=N" may write the count, and must where Flutter
    # shows it for other counts too ("=1{{n} файл}"; hub icu.exact_form_shared), so the count is exempt there
    # as the hub validator exempts it (parity's exempt_argument, no "#" count for "=N"). Before, the hub's
    # correct answer failed here as icu_branch_spans or icu_pound.
    count_free = node.kind != "select" and (flutter or not selector.startswith("="))
    if count_free:
        # A category such as 'one' covers 1, 21, 31 ... in some locales, so
        # the translation may show or omit the number there (plan 3.7 item 5
        # allows the omission; adding it is the same exception reversed).
        arg = ("brace", "{" + node.name + "}")
        want.pop(arg, None)
        got.pop(arg, None)
    out = []
    if want != got:
        out.append(Finding("icu_branch_spans", HARD, f"{node.name} {selector}: spans differ"))
    # '#' counts must match in explicit =N branches. In category branches the
    # same number exception as the plural argument applies, for the same reason;
    # in ARB rows for "=N" branches too (see the fix above).
    if node.kind != "select" and selector.startswith("=") and not count_free:
        want_pound = sum(isinstance(n, icu.Pound) for n in en_body)
        got_pound = sum(isinstance(n, icu.Pound) for n in tr_body)
        if want_pound != got_pound:
            out.append(Finding("icu_pound", HARD, f"{node.name} {selector}: '#' English {want_pound}, got {got_pound}"))
    return out


def _residue(english: str, translation: str) -> list[Finding]:
    """Mask fragments present in the output but not in English."""
    en_hits = Counter(m.group() for m in _RESIDUE.finditer(english))
    tr_hits = Counter(m.group() for m in _RESIDUE.finditer(translation))
    extra = tr_hits - en_hits
    if extra:
        return [Finding("residue", HARD, ", ".join(sorted(extra)))]
    return []


def _leaks(english: str, translation: str) -> list[Finding]:
    """Prompt wording echoed into the answer."""
    low_en, low_tr = english.lower(), translation.lower()
    hits = [p for p in LEAK_PHRASES if p.lower() in low_tr and p.lower() not in low_en]
    return [Finding("prompt_leak", HARD, ", ".join(hits))] if hits else []


def _control(english: str, translation: str) -> list[Finding]:
    """Think blocks or chat control tokens in the answer."""
    hits = sorted(set(_CONTROL.findall(translation)) - set(_CONTROL.findall(english)))
    return [Finding("control_token", HARD, ", ".join(hits))] if hits else []


def _braces(english: str, translation: str) -> list[Finding]:
    """Unbalanced braces, unless English is unbalanced the same way."""
    def balance(s: str) -> int:
        """Net brace depth; zero means balanced."""
        return s.count("{") - s.count("}")
    if balance(translation) != balance(english):
        return [Finding("brace_balance", HARD, f"English {balance(english)}, got {balance(translation)}")]
    return []


def _soft(english: str, translation: str, locale: str) -> list[Finding]:
    """Reported, never blocking: length ratio, echo, wrong script."""
    out = []
    ratio = len(translation) / max(1, len(english))
    if not 0.3 <= ratio <= 3.0:
        out.append(Finding("length_ratio", SOFT, f"{ratio:.2f}"))
    if translation == english:
        out.append(Finding("echo", SOFT, "identical to English"))
    prefixes = _SCRIPT.get(locale)
    if prefixes:
        letters = [c for c in translation if c.isalpha()]
        # Very short answers (a brand, an abbreviation) are not judged.
        if len(letters) >= 4:
            native = sum(1 for c in letters if unicodedata.name(c, "").startswith(prefixes))
            if native / len(letters) < 0.3:
                out.append(Finding("wrong_script", SOFT, f"{native}/{len(letters)} letters in the expected script"))
    return out
