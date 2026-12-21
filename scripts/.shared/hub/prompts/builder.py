"""The prompt contract (WS10 task 1, hub plan 3.6 and 4.2) and the per-model prompt adapters.

Contract points, each covered by a snapshot test:

* every fixed element is named in the form the model receives it, with its
  count and a plain description; nothing is described in the abstract;
* when a unit has no element, the element block is left out entirely: no
  "add none" (defect T11: a string whose only token is ``$_keyword`` was
  told it had no placeholders);
* no example names appear anywhere (T2, T15); the source label is
  "English source string", never a bare "Text" (it was echoed as ``{text}``);
* a retry prompt names the exact defect with both counts, in the form the
  model sees ("Your answer had <x1/> 0 times; the English has it 1 time.");
* context comes from the request (where the string appears, maximum length,
  register, glossary entries present in the string, branch hints, and the
  project's product description and audience when set); key names are not
  sent (plan 4.2);
* nearby texts with their existing translations, and the whole message of
  an ICU branch or sentence part, are marked reference only and must not be
  translated or copied (``reference_lines``, checked by ``reference_echo``).

The adapters are ``default`` (one system and one user message in English, the
plan 3.6 wording) and, for models with their own documented format, ``index_translate``
(Index-Translate-9B), ``hy_mt3`` and ``hy_mt2``. The model-specific wording and message
templates live in ``profiles`` and are shared with the benchmark adapters
(``bench/adapters``), so a rating and a real run send the same text. Which adapter a model
gets is its profile or configuration (``hub.engines.settings``), so the E1b result (D7)
changes a setting, not this code.
"""
from __future__ import annotations

import json
from collections import Counter
from collections.abc import Mapping, Sequence
from dataclasses import dataclass

from hub.validate import Finding, icu
# One typed-newline rule shared with the newline.escaped check, so the swap and the check never disagree.
from hub.validate.format import TYPED_NEWLINE, typed_newline_count

from . import catalog, element_notes, languages, profiles
from .encode import Encoded

PLAIN, STRUCTURED = "plain", "structured"
OUTPUTS = (PLAIN, STRUCTURED)
# JSON schema for structured output (plan 3.6: {"translation": string}).
STRUCTURED_SCHEMA: dict = {
    "type": "object",
    "properties": {"translation": {"type": "string"}},
    "required": ["translation"],
}
# Batch output (plan 3.6 "batch requests use structured output with items"):
# one entry per string, numbered from 1 in the order the prompt lists them.
BATCH_SCHEMA: dict = {
    "type": "object",
    "properties": {"items": {"type": "array", "items": {
        "type": "object",
        "properties": {"id": {"type": "integer"}, "translation": {"type": "string"}},
        "required": ["id", "translation"]}}},
    "required": ["items"],
}
DEFAULT_PRODUCT = "a software product"
SYSTEM = "You are a professional software localization translator."

# Context keys the builder renders, in this order. Anything else in a
# request's context is ignored, so a caller cannot slip free text (or a key
# name) into the prompt by accident.
CONTEXT_KEYS = ("where", "max_length", "register", "placeholders", "glossary")
# Project-wide context keys (the project's ``context`` setting): what the product is and who uses it. Kept
# apart from CONTEXT_KEYS because they are the same for every string, so a batch says them once, not per
# string. Absent or empty, no line is added and the prompt reads exactly as before.
PRODUCT_KEYS = ("about", "audience")

# Format failures that are not C2 findings (the answer could not be read).
FORMAT_JSON = "answer.json"
FORMAT_TRUNCATED = "answer.truncated"
FORMAT_EMPTY = "answer.empty"
ENGLISH_COPY = "english_copy"
# Retry line for icu.exact_form_shared: a plural form shown for other counts too wrote a fixed number.
EXACT_SHARED_LINE = ("Your answer wrote a fixed number in this form, but this form is also shown for other numbers"
                     " and the number is written outside it. Write only the words, with no number.")
# Reference-only blocks (nearby texts and the whole message, hub.translate.nearby). Each block starts with its
# mark, so an answer that repeats the block is recognized (reference_echo) whatever else it holds.
REFERENCE_MARK = "Reference only"
# The Chinese template's mark: bracketed like the card's own marks, and never part of a real translation.
REFERENCE_MARK_ZH = "【参考】"
# Problem id of an answer that copied reference text instead of translating the source (retried, then parked).
REFERENCE_ECHO = "reference_echo"
# A reference translation at least this long found inside an answer is a copy; a shorter one may be a shared word.
ECHO_MIN_CHARS = 12
REFERENCE_ECHO_LINE = "Your answer copied a reference text; translate only the English source string."


@dataclass(frozen=True)
class PromptInput:
    """Everything a prompt adapter needs for one unit.

    Fields:
        encoded: the unit as the model sees it.
        locale: target locale tag.
        context: request context (``CONTEXT_KEYS``), with spans already in
            the form the model sees.
        hint: branch hint for an ICU branch unit (``units.Unit.hint``).
        output: ``plain`` or ``structured``.
        defects: retry lines naming the previous answer's defects (empty on
            a first attempt).
        references: nearby texts with their existing translations, (English,
            translation) pairs, shown as reference only (empty: no block).
        whole: the whole English message an ICU branch or sentence part
            belongs to, shown as reference only (empty: no block).
    """

    encoded: Encoded
    locale: str
    context: Mapping[str, str]
    hint: str = ""
    output: str = PLAIN
    defects: tuple[str, ...] = ()
    references: tuple[tuple[str, str], ...] = ()
    whole: str = ""


def _times(n: int) -> str:
    """'1 time' / '3 times', so prompts read as plain English."""
    return f"{n} time" if n == 1 else f"{n} times"


def element_list(encoded: Encoded) -> str:
    """'{count} (1 time, a placeholder), <x1/> (1 time, a web address)'."""
    return ", ".join(f"{e.form} ({_times(e.count)}, {e.description})" for e in encoded.elements)


def context_for_model(context: Mapping[str, str], encoded: Encoded) -> dict[str, str]:
    """*context* with every span named the way the model sees it (plan 3.6).

    "{0} is a port" becomes "ZZ0ZZ is a port" in sentinel mode, so the
    context never names an element that is not in the text.
    """
    out: dict[str, str] = {}
    for key in CONTEXT_KEYS:
        value = context.get(key)
        # Empty or missing context lines are left out, never printed blank.
        if not value:
            continue
        text = str(value)
        for stand_in, original in encoded.mapping:
            text = text.replace(original, stand_in)
        out[key] = text
    # Catalog metadata (ARB placeholders, a VS Code comment), narrowed to the elements this unit holds. Every
    # prompt path comes through here: single, retry, ICU branch, split sentence and batch.
    held = element_notes.notes(context, encoded)
    if held:
        # A caller's own free-text line stays; the metadata notes follow it.
        out["placeholders"] = f"{out['placeholders']} {held}" if out.get("placeholders") else held
    return out


def _context_lines(ctx: Mapping[str, str]) -> list[str]:
    """English lines for the context block, in ``CONTEXT_KEYS`` order."""
    lines = []
    if ctx.get("where"):
        lines.append(f"Where it appears: {ctx['where']}")
    if ctx.get("max_length"):
        lines.append(f"Keep it at most {ctx['max_length']} characters long.")
    if ctx.get("register"):
        lines.append(f"Register: {ctx['register']}.")
    if ctx.get("placeholders"):
        lines.append(f"What the elements hold: {ctx['placeholders']}")
    if ctx.get("glossary"):
        lines.append(f"Use these approved terms: {ctx['glossary']}")
    return lines


def _product_lines(context: Mapping[str, str], encoded: Encoded | None = None) -> list[str]:
    """English lines saying what the product is and who uses it (``PRODUCT_KEYS``), in that order.

    Fix for the generic "for a software product": the project's own
    description and audience tell the model which sense of a word to pick.
    Spans are renamed as in ``context_for_model`` when *encoded* is given, so
    a description never names an element in a form the text does not hold.
    """
    lines = []
    for key, head in (("about", "About the product"), ("audience", "Its users")):
        value = str(context.get(key) or "").strip()
        # Not set: no line, so a project without the setting gets the prompt it always got.
        if not value:
            continue
        for stand_in, original in (encoded.mapping if encoded is not None else ()):
            value = value.replace(original, stand_in)
        lines.append(f"{head}: {value}")
    return lines


def whole_for_model(whole: str, encoded: Encoded) -> str:
    """The whole English message with this unit's elements named as the model sees them (as ``context_for_model``).

    So the reference never shows an element of the unit in a second form
    the model might copy instead of its stand-in.
    """
    for stand_in, original in encoded.mapping:
        whole = whole.replace(original, stand_in)
    return whole


def _pair(english: str, translation: str) -> str:
    """One reference pair as the prompts write it: the English, then its translation, both quoted."""
    return f'"{english}" = "{translation}"'


def reference_lines(p: PromptInput, lang: str) -> list[str]:
    """English lines of the reference-only blocks (default adapter); empty when the request has none.

    Fix (issue 4 of the prompt review): each string went alone, so wording
    drifted between the texts of one screen and an ICU branch or sentence
    part never saw the message it belongs to. Each block starts with
    ``REFERENCE_MARK`` and says it must not be translated or copied; the
    ladder refuses an answer that copies it anyway (``reference_echo``).
    """
    lines: list[str] = []
    # The whole message first: it says what the unit is part of, the nearby texts only how words were put.
    if p.whole:
        lines.append(f"{REFERENCE_MARK}: the English source string is one part of this whole English message. "
                     "Translate only the English source string, not the whole message:")
        lines.append("  " + whole_for_model(p.whole, p.encoded).replace("\n", "\n  "))
    if p.references:
        lines.append(f"{REFERENCE_MARK}: nearby texts from the same screen with their existing {lang} translations, "
                     "to keep the wording consistent. Do not translate them and do not copy them into your answer:")
        lines += ["  " + _pair(en, tr) for en, tr in p.references]
    return lines


def reference_echo(answer: str, unit_text: str, references, whole: str = "") -> bool:
    """True when *answer* copied reference text instead of translating *unit_text* (problem ``REFERENCE_ECHO``).

    Caught: a reference mark in the answer; an answer that is a reference
    translation while the source is not that reference's English; a long
    reference translation inside the answer whose English the source does
    not hold (a shorter one may be a word the texts rightly share); the
    whole English message inside the answer of one of its parts.
    """
    text = answer.strip()
    folded, source = text.casefold(), unit_text.strip().casefold()
    # The marks never occur in a translation; one in the answer means the block was repeated.
    for mark in (REFERENCE_MARK, REFERENCE_MARK_ZH):
        if mark.casefold() in folded and mark.casefold() not in source:
            return True
    for english, translation in references:
        done = translation.strip().casefold()
        # An empty reference cannot be copied.
        if not done:
            continue
        # The whole answer is another text's translation: the model answered for the wrong text.
        if folded == done and source != english.strip().casefold():
            return True
        # A long reference translation inside the answer, for a source that does not contain its English.
        if len(done) >= ECHO_MIN_CHARS and done in folded and english.strip().casefold() not in source:
            return True
    whole_text = whole.strip()
    # A part's answer holding the whole English message translated nothing of its own.
    return bool(whole_text) and whole_text.casefold() != source and whole_text.casefold() in folded


class Adapter:
    """Base prompt adapter; subclasses set ``name`` and implement ``messages``."""

    name = "base"
    # Modes this adapter can word; "native" only where the model has its own format.
    modes: tuple[str, ...] = ("raw", "tag", "sentinel")

    def messages(self, p: PromptInput) -> list[dict]:
        """Chat messages for one unit."""
        raise NotImplementedError


class DefaultAdapter(Adapter):
    """System plus one user message, English instructions (plan 3.6 default contract)."""

    name = "default"

    def messages(self, p: PromptInput) -> list[dict]:
        """Plan 3.6 prompt contract for one unit."""
        # "language" is the project's own name for the locale; it is not one of the printed context lines.
        lang = languages.name(p.locale, override=p.context.get("language"))
        ctx = context_for_model(p.context, p.encoded)
        product = p.context.get("product") or DEFAULT_PRODUCT
        lines = [f"Translate the English UI text below into {lang} ({p.locale}), for {product}."]
        # The product right after the task line, before the per-string context it frames.
        lines += _product_lines(p.context, p.encoded)
        lines += _context_lines(ctx)
        if p.hint:
            lines.append(p.hint)
        # Reference-only blocks (nearby texts, whole message); none for a request without them, so its prompt
        # is exactly the one it was before the blocks existed.
        lines += reference_lines(p, lang)
        if p.encoded.elements:
            lines.append("The text contains these fixed elements. Copy each one exactly, the stated number "
                         f"of times, and place it where {lang} grammar needs it. Do not translate, change, "
                         "add or remove any:")
            lines.append("  " + element_list(p.encoded))
        if p.encoded.has_pairs:
            # Paired tags wrap translatable words; say so, or models drop the close.
            lines.append("Each <gN>...</gN> pair wraps words: translate the words between them and keep "
                         "both markers.")
        if p.encoded.newlines:
            lines.append(f"Keep exactly {_times(p.encoded.newlines).replace('time', 'line break')}.")
        lines += list(p.defects)
        if p.output == STRUCTURED:
            lines.append('Translate every other word. Answer with JSON only: {"translation": "<the translation>"}')
        else:
            lines.append("Translate every other word. Return only the translation.")
        lines.append("English source string:")
        lines.append(p.encoded.text)
        return [{"role": "system", "content": SYSTEM}, {"role": "user", "content": "\n".join(lines)}]


class IndexTranslateAdapter(Adapter):
    """Index-Translate-9B card formats (ported from ``bench/adapters/index_translate.py``).

    Plain prompt for a raw unit with nothing to constrain; otherwise the
    card's constrained template with fixed elements as hard constraints.
    One user message, no system message (card). Always the constrained template: that is the format the model
    was rated in (benchmark native mode), whether or not the string has constraints.
    """

    name = "index_translate"
    modes = ("raw", "native", "tag", "sentinel")
    # The card wording is written once, in hub.prompts.profiles, and shared with the benchmark adapter; these
    # names stay so callers and tests that read them from the adapter keep working.
    PLAIN_HEAD = profiles.INDEX_PLAIN_HEAD
    CONSTRAINED_HEAD = profiles.INDEX_CONSTRAINED_HEAD
    GENRE = profiles.INDEX_GENRE
    SOURCE_MARK = profiles.INDEX_SOURCE_MARK
    CONSTRAINTS_MARK = profiles.INDEX_CONSTRAINTS_MARK
    HARD_MARK = profiles.INDEX_HARD_MARK
    SOFT_MARK = profiles.INDEX_SOFT_MARK
    CLOSING = profiles.INDEX_CLOSING
    # Reference-only items (hub.translate.nearby): the whole message of a part, and nearby texts with their
    # existing translations. Both say not to translate or output them.
    REFERENCE_WHOLE = REFERENCE_MARK_ZH + "【源文】是下面这条完整英文消息的一部分，只翻译【源文】，不要翻译整条消息："
    REFERENCE_NEARBY = REFERENCE_MARK_ZH + "同一界面的其他文本及其现有{lang}译文，仅用于统一用词，不要翻译，也不要写进译文："

    def messages(self, p: PromptInput) -> list[dict]:
        """One user message in the card's plain or constrained format."""
        lang = languages.name(p.locale, languages.CHINESE_NAMES, p.context.get("language"))
        ctx = context_for_model(p.context, p.encoded)
        hard: list[str] = []
        soft: list[str] = []
        if p.encoded.elements:
            # A masked brand term is named, as in the English prompt (catalog, M2).
            listed = "、".join(f"{e.form}（{e.count}次" + (f"，{catalog.named_term_zh(e.term)}" if e.term else "") + "）"
                              for e in p.encoded.elements)
            hard.append("以下占位符和标记必须原样保留，不得翻译、修改、增加或删除，出现次数与源文相同：" + listed)
        if p.encoded.has_pairs:
            hard.append("每对 <gN>...</gN> 标记包裹的文字需要翻译，两个标记都必须保留。")
        if p.encoded.newlines:
            hard.append(f"保留源文的换行数（{p.encoded.newlines}）。")
        # Same line and test as the benchmark adapter (profiles): a unit's edges are normally cut by code before
        # the prompt (units.strip_edges), so this fires only if a source with an edge space reaches the model.
        if profiles.has_edge_space(p.encoded.text):
            hard.append(profiles.INDEX_KEEP_EDGES)
        for defect in p.defects:
            # Retry hints stay in English: they quote the elements verbatim.
            hard.append("上次译文有误：" + defect)
        if p.output == STRUCTURED:
            hard.append('以 JSON 格式输出：{"translation": "译文"}')
        # Context lines stay in English, marked as such (the card has no context field).
        # The product lines come first, like in the default adapter; English, marked as such.
        soft += [f"（英文说明）{line}" for line in _product_lines(p.context, p.encoded) + _context_lines(ctx)]
        if p.hint:
            soft.append(f"（英文说明）{p.hint}")
        # Reference-only items, in Chinese like the card, each under the REFERENCE_MARK_ZH mark so an answer that
        # repeats one is caught (reference_echo). None without references, so the plain prompt stays possible.
        if p.whole:
            soft.append(f"{self.REFERENCE_WHOLE}{whole_for_model(p.whole, p.encoded)}")
        if p.references:
            soft.append(self.REFERENCE_NEARBY.format(lang=lang) + "；".join(_pair(en, tr) for en, tr in p.references))
        # Fix: a unit with nothing to constrain used to get the card's plain line here, but the rating was made in
        # native mode, where the benchmark sends the constrained template for every string (the constraints block
        # is simply left out). The run path sends what was rated, so a bare string gets the same template.
        return profiles.index_prompt(lang, p.encoded.text, hard, soft, plain=False)


class HyMt3Adapter(Adapter):
    """Hy-MT3-7B card format (ported from ``bench/adapters/hy_mt3.py``, wording shared through ``profiles``).

    One user message, no system message, English wording and English language names. A unit with nothing to
    say beyond the text still gets the structured-data rules (the format it was rated in), plus these
    lines when present: product, context, hint, reference blocks, the fixed elements, retry hints.
    """

    name = "hy_mt3"
    modes = ("raw", "native", "tag", "sentinel")
    wording = profiles.HY_MT3_WORDING

    def _lang(self, p: PromptInput) -> str:
        """The language name in the form the card's wording uses (the English table, the project's own name wins)."""
        return languages.name(p.locale, override=p.context.get("language"))

    def _lines(self, p: PromptInput, lang: str) -> list[str]:
        """The lines between the rule and the closing line, in English (this model's wording language)."""
        ctx = context_for_model(p.context, p.encoded)
        lines = _product_lines(p.context, p.encoded) + _context_lines(ctx)
        if p.hint:
            lines.append(p.hint)
        lines += reference_lines(p, lang)
        if p.encoded.elements:
            lines.append("Keep these elements exactly, each as often as in the source: " + element_list(p.encoded))
        if p.encoded.has_pairs:
            lines.append("Translate the text inside each <gN> … </gN> pair and keep both markers.")
        if p.encoded.newlines:
            lines.append(f"Keep exactly {_times(p.encoded.newlines).replace('time', 'line break')}.")
        # Same line and test as the benchmark adapter (profiles); see the Index-Translate adapter for why it is rare.
        if profiles.has_edge_space(p.encoded.text):
            lines.append(self.wording.keep_edges)
        lines += list(p.defects)
        if p.output == STRUCTURED:
            lines.append('Answer as JSON: {"translation": "..."}')
        return lines

    def messages(self, p: PromptInput) -> list[dict]:
        """One user message in the card's default or structured-data form."""
        lang = self._lang(p)
        lines = self._lines(p, lang)
        # The rating was made in native mode, which sends the structured-data form for every string, even one
        # with no extra lines; the vendor's bare default line (the benchmark's raw mode) was not what was rated.
        return profiles.hy_prompt(self.wording, lang, p.encoded.text, lines, plain=False)


class HyMt2Adapter(HyMt3Adapter):
    """Hy-MT2-7B card format (ported from ``bench/adapters/hy_mt2.py``): the Hy-MT3 layout in Chinese wording.

    Chinese language names and Chinese rule sentences; context, reference and retry lines stay in English,
    marked as English where the card has no field for them (as the Index-Translate adapter does).
    """

    name = "hy_mt2"
    wording = profiles.HY_MT2_WORDING

    def _lang(self, p: PromptInput) -> str:
        """The Chinese language name (the project's own name is translated when the table knows it)."""
        return languages.name(p.locale, languages.CHINESE_NAMES, p.context.get("language"))

    def _lines(self, p: PromptInput, lang: str) -> list[str]:
        """Chinese element and marker rules, English context notes marked as such, English retry hints."""
        ctx = context_for_model(p.context, p.encoded)
        lines: list[str] = []
        if p.encoded.elements:
            listed = "、".join(f"{e.form}（{e.count}次" + (f"，{catalog.named_term_zh(e.term)}" if e.term else "") + "）"
                              for e in p.encoded.elements)
            lines.append("以下元素必须原样保留，出现次数与原文相同：" + listed)
        if p.encoded.has_pairs:
            lines.append("每对 <gN>...</gN> 标记包裹的文字需要翻译，两个标记都必须保留。")
        if p.encoded.newlines:
            lines.append(f"保留原文的换行数（{p.encoded.newlines}）。")
        # Same line and test as the benchmark adapter (profiles); see the Index-Translate adapter for why it is rare.
        if profiles.has_edge_space(p.encoded.text):
            lines.append(self.wording.keep_edges)
        lines += [f"（英文说明）{line}" for line in _product_lines(p.context, p.encoded) + _context_lines(ctx)]
        if p.hint:
            lines.append(f"（英文说明）{p.hint}")
        lines += reference_lines(p, lang)
        # Retry hints stay in English: they quote the elements verbatim.
        lines += [f"上次译文有误：{d}" for d in p.defects]
        if p.output == STRUCTURED:
            lines.append('以 JSON 格式输出：{"translation": "译文"}')
        return lines


# Adapters that can word a batch (several strings in one request).
BATCH_ADAPTERS = ("default",)


def batch_messages(inputs: Sequence[PromptInput]) -> list[dict]:
    """One request for several strings of one locale (default adapter wording, plan 3.6).

    Each string is numbered and keeps its own element list and context, so
    every contract point of a single prompt holds per string. Stand-ins are
    numbered per string (``<x1/>`` in string 1 and string 2 are different
    elements); the JSON answer keeps them apart.
    """
    if not inputs:
        raise ValueError("a batch needs at least one string")
    locale = inputs[0].locale
    if any(p.locale != locale for p in inputs):
        raise ValueError("a batch holds one locale")
    # One locale per batch, so the first string's project name for it holds for all.
    lang = languages.name(locale, override=inputs[0].context.get("language"))
    product = inputs[0].context.get("product") or DEFAULT_PRODUCT
    lines = [(f"Translate each English UI string below into {lang} ({locale}), for {product}. "
              "Translate each string on its own.")]
    # Said once for the batch: one run is one project, so every string shares the first one's product lines.
    # No element renaming here: stand-ins are numbered per string, so no one string's mapping fits all.
    lines += _product_lines(inputs[0].context)
    lines.append("Where a string lists fixed elements, copy each one exactly, the stated number of times, and "
                 f"place it where {lang} grammar needs it. Do not translate, change, add or remove any.")
    if any(p.encoded.has_pairs for p in inputs):
        lines.append("Each <gN>...</gN> pair wraps words: translate the words between them and keep both markers.")
    for n, p in enumerate(inputs, 1):
        lines.append("")
        lines.append(f"String {n}:")
        lines += ["  " + line for line in _context_lines(context_for_model(p.context, p.encoded))]
        # Each string's own nearby texts, on one line under the same mark as a single prompt's block. A batch
        # holds only whole one-unit strings (ladder.batchable), so it never carries a whole-message block.
        if p.references:
            lines.append(f"  {REFERENCE_MARK}, do not translate or copy: nearby texts with their {lang} translations: "
                         + "; ".join(_pair(en, tr) for en, tr in p.references))
        if p.encoded.elements:
            lines.append("  Fixed elements: " + element_list(p.encoded))
        if p.encoded.newlines:
            lines.append(f"  Keep exactly {_times(p.encoded.newlines).replace('time', 'line break')}.")
        lines.append("  English source string:")
        lines.append("  " + p.encoded.text.replace("\n", "\n  "))
    lines.append("")
    lines.append('Answer with JSON only: {"items": [{"id": 1, "translation": "<the translation of string 1>"}, '
                 '...]}, one entry per string, ids as numbered above.')
    return [{"role": "system", "content": SYSTEM}, {"role": "user", "content": "\n".join(lines)}]


def parse_batch(content: str, count: int) -> list[str | None]:
    """The translations of a batch answer by position; None where an entry is missing or unreadable.

    A body that is not the batch JSON gives None for every string (each
    then goes through the single-string ladder).
    """
    out: list[str | None] = [None] * count
    try:
        data = json.loads(content)
    except ValueError:
        return out
    items = data.get("items") if isinstance(data, dict) else None
    if not isinstance(items, list):
        return out
    for entry in items:
        if not isinstance(entry, dict):
            continue
        ident, text = entry.get("id"), entry.get("translation")
        # An id outside 1..count, a repeated id or a non-text answer is ignored, never guessed.
        if isinstance(ident, int) and not isinstance(ident, bool) and 1 <= ident <= count \
                and isinstance(text, str) and out[ident - 1] is None:
            out[ident - 1] = text
    return out


ADAPTERS: dict[str, Adapter] = {
    a.name: a for a in (DefaultAdapter(), IndexTranslateAdapter(), HyMt3Adapter(), HyMt2Adapter())}


def get_adapter(name: str) -> Adapter:
    """The adapter called *name*; KeyError names the known ones."""
    try:
        return ADAPTERS[name]
    except KeyError:
        raise KeyError(f"unknown prompt adapter {name!r}; known: {', '.join(sorted(ADAPTERS))}") from None


def _form_count(answer: str, form: str) -> int:
    """How often *form* appears in a raw answer; a pair counts its opening half."""
    head = form.split("...", 1)[0] if form.startswith("<g") else form
    return answer.count(head)


# The retry line for a repeated word (validate loop.echo, loop.run and loop.adjacent).
LOOP_LINE = "Your answer repeated the same word; write each word once unless the English repeats it."


def defect_lines(encoded: Encoded, answer: str | None, findings: Sequence[Finding],
                 problems: Sequence[str] = (), lang: str = "the target language") -> tuple[str, ...]:
    """Plan 3.6: retry lines that name the exact defect of the previous answer.

    *answer* is the model's raw answer (stand-ins not yet decoded), so the
    counts are of the forms the model saw. *problems* are format failures
    and write-path reasons (``answer.json``, ``english_copy``).
    """
    lines: list[str] = []
    ids = {f.check_id for f in findings} | set(problems)
    if answer is not None:
        for e in encoded.elements:
            got = _form_count(answer, e.form)
            # Name each element whose count changed, with both numbers.
            if got != e.count:
                lines.append(f"Your answer had {e.form} {_times(got)}; the English has it {_times(e.count)}.")
        breaks = answer.count("\n")
        # Line breaks are counted from the raw answer, like the elements.
        if encoded.newlines != breaks:
            lines.append(f"Your answer had {breaks} line breaks; the English has {encoded.newlines}.")
    if "parity.pair_order" in ids:
        lines.append("Keep each opening and closing marker in the same order and nesting as the English.")
    # A space the English has beside a [[x]] marker was dropped: name it so the retry keeps the word gaps.
    if "markup.spacing" in ids:
        lines.append("Keep a space beside each marker wherever the English has one, so words never run together.")
    # Chat commentary (leak.commentary, "**Note:** ...") is a note like a leaked instruction: the same line asks for none.
    if ids & {"leak.prompt", "leak.think_token", "leak.commentary"}:
        lines.append("Return only the translated text, with no notes and no instructions.")
    # An invented tag is a made-up marker, like a mangled stand-in.
    if ids & {"residue.mask", "residue.qmark", "tag.invented"}:
        lines.append("Your answer contained broken or invented markers. Copy each fixed element exactly as written.")
    # The count line above only says a break is missing; this one names the typed "\n" that replaced it.
    if "newline.escaped" in ids:
        lines.append("Write each line break as a real new line, not as the characters \\n.")
    # Named per language, so the model knows which alphabet the stray letters broke.
    if "script.foreign_letters" in ids:
        lines.append(f"Your answer mixed in letters of another alphabet; write it in {lang} letters only.")
    # The check behind the number-outside hint (units.NUMBER_OUTSIDE_HINT): the retry names the same rule.
    # Fix (review): only for the number-outside case; elsewhere the form must become its keyword, which a
    # retry of its text cannot do, so "write only the words" would be wrong advice there.
    if any(icu.outside_case(f) for f in findings):
        lines.append(EXACT_SHARED_LINE)
    # The answer looped (loop.echo, loop.run, loop.adjacent): without naming it the retry looped the same way.
    if ids & {"loop.echo", "loop.run", "loop.adjacent"}:
        lines.append(LOOP_LINE)
    if "known_bad" in ids:
        lines.append("A reviewer rejected that answer before; write a different translation.")
    # The answer repeated a reference-only block or another text's translation (reference_echo).
    if REFERENCE_ECHO in ids:
        lines.append(REFERENCE_ECHO_LINE)
    if ENGLISH_COPY in ids:
        lines.append(f"Your answer was the English text; translate it into {lang}.")
    if FORMAT_EMPTY in ids or "empty" in ids:
        lines.append("Your answer was empty; return the translation.")
    if FORMAT_JSON in ids:
        lines.append('Answer with JSON only, in the form {"translation": "<the translation>"}.')
    if FORMAT_TRUNCATED in ids:
        lines.append("Your answer was cut off; return the full translation and nothing else.")
    if "dnt.count" in ids and not lines:
        lines.append("Keep every product name exactly as written in the English, in Latin letters.")
    # A defect with no specific line still gets a general one, so a retry never repeats the first prompt.
    if not lines and (ids or answer is not None):
        lines.append("Your previous answer was refused. Copy each fixed element exactly and translate the rest.")
    return tuple(lines)


def parse_answer(content: str, output: str, encoded: Encoded) -> tuple[str | None, str | None]:
    """(answer text, format problem) from the model's reply; nothing about spans is repaired.

    Plain answers: the edges are trimmed (code puts the source edges back,
    see ``units``), one pair of wrapping quotes the English lacks is removed,
    and a first line ending in ``:`` is dropped when the answer has more
    lines than the English (a "Here is the translation:" preamble; plan 3.6
    "preambles, quotes and commentary must be stripped"). Spans and
    stand-ins are never touched here.
    """
    if output == STRUCTURED:
        try:
            data = json.loads(content)
        except ValueError:
            return None, FORMAT_JSON
        # A JSON answer that lacks the field is a format failure, not a translation.
        if not isinstance(data, dict) or not isinstance(data.get("translation"), str):
            return None, FORMAT_JSON
        content = data["translation"]
    content = _real_line_breaks(content, encoded)
    text = content.strip()
    lines = text.split("\n")
    # Preamble line: only when the answer has more lines than the English.
    if len(lines) > encoded.newlines + 1 and lines[0].rstrip().endswith(":"):
        text = "\n".join(lines[1:]).strip()
    src = encoded.text
    for left, right in (('"', '"'), ("“", "”"), ("«", "»"), ("'", "'"), ("「", "」")):
        # Wrapping quotes the English does not have were added by the model.
        if len(text) >= 2 and text.startswith(left) and text.endswith(right) \
                and not (src.startswith(left) and src.endswith(right)):
            text = text[len(left):-len(right)].strip()
            break
    if not text:
        return None, FORMAT_EMPTY
    return text, None


def _real_line_breaks(content: str, encoded: Encoded) -> str:
    """*content* with each typed backslash-n made a real line break, only where that is certain.

    Fix for a consumer report (372 ARB values showed a literal "\\n"): a
    model often answers a multi-line source with the escape typed as two
    characters, an answer-format slip like a JSON wrapper or a preamble. The
    swap happens only when the English has real line breaks and no typed
    one, the answer has no real line break, and the typed ones number
    exactly the English line breaks, so each one stands for one English
    break. Any other mix is left as it is for ``newline.escaped`` to refuse
    and the retry to name.
    """
    typed = typed_newline_count(content)
    if (encoded.newlines and typed == encoded.newlines and "\n" not in content
            and typed_newline_count(encoded.text) == 0):
        return TYPED_NEWLINE.sub("\n", content)
    return content


def estimate_tokens(text: str) -> int:
    """Rough token count: UTF-8 bytes / 3, at least 1 (an estimate, never measured here)."""
    return max(1, -(-len(text.encode("utf-8")) // 3))


def glossary_line(english: str, glossary: Mapping[str, str]) -> str:
    """Only the glossary entries present in the string (plan 4.2), as one line."""
    hits = [f"{term} = {value}" for term, value in sorted(glossary.items()) if term and term in english]
    return "; ".join(hits)


def count_forms(encoded: Encoded, answer: str) -> Counter:
    """Form -> count in *answer*, for tests and the dry run."""
    return Counter({e.form: _form_count(answer, e.form) for e in encoded.elements})
