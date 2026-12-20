"""Shared adapter machinery: request shape, token budget, answer parsing, retry hints.

An adapter owns one model family's prompt format (plan 5.9: "per-model prompt
format, sampling, placeholder modes, output parsing"). Everything that must be
identical across adapters lives here, so a difference between two candidates
in the report comes from the prompt format and the weights, not from one
adapter sending a smaller context or parsing answers differently.
"""
from __future__ import annotations

import hashlib
import json
import math
from collections import Counter
from dataclasses import dataclass, field

from bench import codec, icu
from bench import spans as sp
# ARB rows read the hub's own request plan (units.plan), so the prompt lists what a translation run asks for.
from hub.prompts import builder, units
from hub.spans import SpanParseError
# The hub's exact-form check, for its number-outside fix sentence (icu.OUTSIDE_FIX).
from hub.validate import icu as hub_icu
from hub.spans import parse as hub_parse
from hub.validate import cldr_plurals, ordinal_forms

# Plan 5.6: num_ctx is sent on every request, always; default 2048.
DEFAULT_NUM_CTX = 2048
# Plan 3.9 step 2: the retry raises temperature (0.1 to 0.4, per benchmark).
RETRY_TEMPERATURE = 0.3
# Fixed seed so a rerun with the same weights repeats its sampled tokens.
SEED = 42
# keep_alive while a candidate is being run; the runner unloads with 0 after.
RUN_KEEP_ALIVE = "10m"
OUTPUTS = ("plain", "structured")

# JSON schema for structured output (plan 3.6: {"translation": string}).
STRUCTURED_SCHEMA = {
    "type": "object",
    "properties": {"translation": {"type": "string"}},
    "required": ["translation"],
}


def estimate_tokens(text: str) -> int:
    """Rough token count: UTF-8 bytes / 3, at least 1 (an estimate, never measured here)."""
    return max(1, math.ceil(len(text.encode("utf-8")) / 3))


def num_predict_for(source: str) -> int:
    """Plan 5.6: num_predict = 4 x source tokens + 64."""
    return 4 * estimate_tokens(source) + 64


def prompt_hash(body: dict) -> str:
    """SHA-256 over the canonical JSON of the whole request body (model, messages, options, format)."""
    canon = json.dumps(body, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canon.encode("utf-8")).hexdigest()


@dataclass
class BuiltRequest:
    """One Ollama /api/chat body plus what the runner needs to score its answer."""
    body: dict
    encoded: codec.Encoded
    output: str
    est_prompt_tokens: int
    # Warnings the dry run prints, such as a prompt that may not fit num_ctx.
    warnings: list[str] = field(default_factory=list)

    @property
    def hash(self) -> str:
        """Prompt hash shown in the dry run and stored with every result."""
        return prompt_hash(self.body)


class Adapter:
    """Base class; subclasses set ``name``, ``modes``, ``default_mode`` and build messages."""

    name = "base"
    modes: tuple[str, ...] = ()
    default_mode = "raw"
    # Output forms this family can be asked for. A model whose required
    # message format has no room for a JSON instruction narrows this.
    outputs: tuple[str, ...] = OUTPUTS
    # Whether to send "think": false. Only hybrid thinking models accept the
    # field meaningfully; families without a thinking mode leave it out, so
    # the server never sees an option the model does not have.
    send_think = True
    # Locales the model does not support (plan 5.7: Hy-MT2 is excluded for
    # sw). The planner skips them and the dry run says so.
    excluded_locales: frozenset[str] = frozenset()
    # The smallest context window this family is run with; 0 means the run's own num_ctx.
    min_num_ctx: int = 0

    def num_ctx_for(self, num_ctx: int) -> int:
        """The window this family's requests and model load use: the run's, raised to the family's floor."""
        return max(num_ctx, self.min_num_ctx)

    def messages(self, row: dict, locale: str, encoded: codec.Encoded, mode: str,
                 output: str, defect_lines: list[str]) -> list[dict]:
        """Chat messages for one request; implemented per model family."""
        raise NotImplementedError

    def encode_mode(self, mode: str) -> str:
        """Codec mode behind an adapter mode ("native" maps to a codec mode per adapter)."""
        return "raw" if mode == "native" else mode

    def build(self, model: str, base_options: dict, row: dict, locale: str, mode: str,
              output: str, num_ctx: int = DEFAULT_NUM_CTX, defect_lines: list[str] | None = None,
              retry: bool = False) -> BuiltRequest:
        """Full request body for *row* in *locale*; deterministic for identical inputs."""
        if mode not in self.modes:
            raise ValueError(f"{self.name} has no mode {mode!r}; it supports {self.modes}")
        if output not in self.outputs:
            raise ValueError(f"{self.name} has no output {output!r}; it supports {self.outputs}")
        # A locale the model does not support is refused, never sent anyway.
        if locale in self.excluded_locales:
            raise ValueError(f"{self.name} does not support locale {locale!r}")
        encoded = codec.encode(row["english"], self.encode_mode(mode))
        if row.get("context") and encoded.mapping:
            # The context must name spans in the form the model sees (plan 3.6:
            # never names that are not in the string), so "{0} is a port"
            # becomes "ZZ0ZZ is a port" in sentinel mode.
            context = row["context"]
            for stand_in, original in encoded.mapping:
                context = context.replace(original, stand_in)
            row = {**row, "context": context}
        msgs = self.messages(row, locale, encoded, mode, output, defect_lines or [])
        options = dict(base_options)
        # The same window the runner loads the model with, or Ollama would reload it on the first request.
        num_ctx = self.num_ctx_for(num_ctx)
        options["num_ctx"] = num_ctx
        options["num_predict"] = num_predict_for(row["english"])
        options.setdefault("seed", SEED)
        if retry:
            options["temperature"] = RETRY_TEMPERATURE
        body = {
            "model": model,
            "messages": msgs,
            "stream": False,
            "keep_alive": RUN_KEEP_ALIVE,
            "options": options,
        }
        if self.send_think:
            # Qwen3.5-based hybrid thinkers: the Index-Translate card requires
            # thinking off, and the 2026-11-29 Qwen run used think:false too.
            body["think"] = False
        if output == "structured":
            body["format"] = STRUCTURED_SCHEMA
        est = sum(estimate_tokens(m["content"]) for m in msgs) + 16 * len(msgs)
        warnings = []
        # Plan 5.6: truncation must be detectable; warn before the run when
        # the estimate already exceeds the window.
        if est + options["num_predict"] > num_ctx:
            warnings.append(f"estimated prompt {est} + num_predict {options['num_predict']} exceeds num_ctx {num_ctx}")
        return BuiltRequest(body, encoded, output, est, warnings)

    def parse(self, content: str, output: str) -> tuple[str | None, str | None]:
        """(translation, error). Plain answers are taken as returned; nothing is repaired."""
        if output == "plain":
            return content, None
        try:
            data = json.loads(content)
        except ValueError as exc:
            return None, f"structured answer is not JSON: {exc}"
        # A JSON answer that lacks the field is a format failure, not a translation.
        if not isinstance(data, dict) or not isinstance(data.get("translation"), str):
            return None, "structured answer has no string 'translation' field"
        return data["translation"], None


def _times(n: int) -> str:
    """'1 time' / '3 times', so prompts read as plain English."""
    return f"{n} time" if n == 1 else f"{n} times"


# ICU instruction lines per prompt language: frame rule, plural forms, select
# selectors, and the older "every selector" rule used when forms are unknown.
_ICU_TEXT = {
    "en": {
        "frame": ("The text is an ICU MessageFormat message. Keep the argument names, the plural/select "
                  "keyword and every brace exactly; translate only the words inside the branches."),
        "plural": ("In the {kind} block for {name}, write exactly these forms, each one and no others: {forms}. "
                   'Write a form the English lacks from the English "other" form.'),
        "select": "In the select block for {name}, keep every selector: {forms}.",
        "keep_all": ("The text is an ICU MessageFormat message. Keep the argument names, the "
                     "plural/select keyword, every selector and every brace exactly; translate only "
                     "the words inside the branches."),
        "sep": ", ",
        # How the language writes each ordinal form; the sample digits are not the value.
        "written": ("In the selectordinal block for {name}, write the ordinal numbers this way: {forms}. "
                    "The digits shown only stand for the number: keep what the English uses for it."),
        "written_one": "{category} like {usual}",
        "written_sep": "; ",
        "variants": " ({list})",
        "variant": "{label}: {text}",
        # English variant labels are used as they are.
        "labels": {},
        # A number rule of one planned ARB form (_number_rules); {rule} is the hub's own sentence.
        "number_rule": 'For the "{selector}" form of {name}:{rule}',
        # The English text the hub asks for in that form ({n} in place of the digit), after its rule.
        "number_source": ' English text: "{text}"',
    },
    "zh": {
        "frame": "源文是 ICU MessageFormat 消息：参数名、plural/select 关键字和花括号保持不变，只翻译分支内的文字。",
        "plural": "参数 {name} 的 {kind} 块只写这些形式，每个都要写出，不得增减：{forms}。原文没有的形式按原文 other 分支翻译。",
        "select": "参数 {name} 的 select 块保留全部选择器：{forms}。",
        "keep_all": "源文是 ICU MessageFormat 消息：参数名、plural/select 关键字、所有选择器和花括号保持不变，只翻译分支内的文字。",
        "sep": "、",
        "written": "参数 {name} 的 selectordinal 块中序数的写法：{forms}。示例数字只代表实际数字，保留原文表示数字的内容。",
        "written_one": "{category} 写作 {usual}",
        "written_sep": "；",
        "variants": "（{list}）",
        "variant": "{label}：{text}",
        # Chinese names for ordinal_forms' variant labels, so the prompt stays in one language.
        "labels": {"feminine": "阴性", "masculine": "阳性", "plural": "复数", "feminine plural": "阴性复数",
                   "masculine oblique": "阳性间接格", "before a masculine noun": "用于阳性名词前",
                   "neuter": "中性"},
        # The hub's rule sentences are English; the hub's Chinese template labels its English hint the same way.
        "number_rule": '（英文说明）For the "{selector}" form of {name}:{rule}',
        "number_source": ' English text: "{text}"',
    },
}


def _written_line(name: str, locale: str, categories: list[str], text: dict) -> str | None:
    """The line naming how *locale* writes the ordinals of *categories*; None without an entry.

    ``=N`` selectors have no entry and are skipped.
    """
    parts: list[str] = []
    for category in categories:
        entry = ordinal_forms.written(locale, category)
        if entry is None:
            continue
        usual, *variants = entry.forms
        part = text["written_one"].format(category=category, usual=ordinal_forms.shown(entry, usual))
        if variants:
            listed = text["written_sep"].join(
                text["variant"].format(label=text["labels"].get(v.variant, v.variant),
                                       text=ordinal_forms.shown(entry, v)) for v in variants)
            part += text["variants"].format(list=listed)
        parts.append(part)
    # No line at all leaves the prompt as it was before the table existed.
    if not parts:
        return None
    return text["written"].format(name=name, forms=text["written_sep"].join(parts))


def _icu_nodes(nodes: list):
    """Every plural/select block in *nodes*, nested ones included, in source order."""
    for node in icu.complex_nodes(nodes):
        yield node
        for _selector, body in node.branches:
            yield from _icu_nodes(body)


def icu_instructions(english: str, locale: str, prompt_language: str = "en",
                     flutter: bool = False) -> list[str]:
    """Prompt lines for an ICU message: the frame rule, then the forms each block needs in *locale*.

    The one place every adapter gets this wording. The older rule ("keep every
    selector") made the model copy English forms a language does not use and
    leave out forms it needs. It is still used, unchanged, when the locale is
    not in the plural tables or the English does not parse, because no correct
    list can be built then. *flutter* for ARB rows (``checks.is_arb_row``): their
    forms are the hub's request plan (``_flutter_blocks``), since gen-l10n makes
    ``=0``, ``=1`` and ``=2`` the ``zero``, ``one`` and ``two`` forms.
    """
    text = _ICU_TEXT[prompt_language]
    lines: list[str] = []
    # Both readers give (argument, kind, selectors to ask for) per block, nested blocks included.
    blocks = _flutter_blocks(english, locale) if flutter else _plain_blocks(english, locale)
    # The English does not parse: no correct list can be built, so the older rule is said.
    if blocks is None:
        return [text["keep_all"]]
    for name, kind, forms in blocks:
        # Unknown locale: say what was said before (select keys are frame and need no table).
        if kind != "select" and cldr_plurals.categories(locale, kind == "selectordinal") is None:
            return [text["keep_all"]]
        # Set only for a selectordinal block whose locale has written forms.
        written = None
        if kind == "select":
            line = text["select"].format(name=name, forms=text["sep"].join(forms))
        else:
            line = text["plural"].format(kind=kind, name=name, forms=text["sep"].join(forms))
            if kind == "selectordinal":
                written = _written_line(name, locale, forms, text)
        # Repeated blocks need their rule only once; the written forms follow their block's rule.
        for item in (line, written):
            if item and item not in lines:
                lines.append(item)
    # Fix (code review): ARB rows listed only the planned selectors and dropped the number rules the hub sends
    # with them (a form's English with the count in place of the digit and the keep-the-number hint, or the
    # number-outside hint), so the benchmark failed answers (icu_exact_form_shared) for a rule never stated.
    if flutter:
        for name, selector, rule, source in _number_rules(english, locale):
            item = text["number_rule"].format(selector=selector, name=name, rule=rule)
            if source is not None:
                item += text["number_source"].format(text=source)
            if item not in lines:
                lines.append(item)
    return [text["frame"], *lines] if lines else [text["keep_all"]]


def _plain_blocks(english: str, locale: str) -> list[tuple[str, str, list[str]]] | None:
    """(argument, kind, forms) for each block of a non-ARB row: English ``=N`` kept, the locale's categories added.

    None when the English does not parse. An unknown locale keeps the English
    selectors here; ``icu_instructions`` then says the older rule.
    """
    out: list[tuple[str, str, list[str]]] = []
    try:
        for span in sp.tokenize(english):
            if span.type != "icu":
                continue
            for node in _icu_nodes(icu.parse(span.text)):
                selectors = [s for s, _body in node.branches]
                # Select keys are frame: every one is asked for, none added (plan 3.7 item 6).
                if node.kind == "select":
                    out.append((node.name, node.kind, selectors))
                    continue
                forms = cldr_plurals.listed_forms(locale, selectors, node.kind == "selectordinal")
                out.append((node.name, node.kind, forms if forms is not None else selectors))
    except icu.IcuError:
        return None
    return out


def _flutter_blocks(english: str, locale: str) -> list[tuple[str, str, list[str]]] | None:
    """(argument, kind, forms) for each block of an ARB row: exactly the selectors the hub asks a model for.

    Fix (review): ARB rows used ``listed_forms(..., flutter=True)``, which only
    drops the keyword twin of an English ``=N``. But Flutter shows an ``=1``
    text for the whole ``one`` category (Russian: 21, 31; French: 0; Latvian
    ``=0`` for 10-20), so the hub asks for the keyword with the number in place
    of such an ``=N`` (``hub.prompts.units._selectors``, via
    ``cldr_plurals.flutter_exact_spread``) and keeps it only when the count is
    written outside the block. Reading the hub's own plan here is the single
    source: the benchmark prompt cannot drift from a translation run's request.
    None when the English does not parse as an ARB message.
    """
    try:
        level = units.plan(hub_parse(english, "arb"), locale)
    except SpanParseError:
        return None
    return [(blk.block.argument, blk.block.icu_type, [br.selector for br in blk.branches])
            for blk in _planned_blocks(level)]


def _number_rules(english: str, locale: str) -> list[tuple[str, str, str, str | None]]:
    """``(argument, selector, rule, source)`` for each planned ARB form the hub asks for under a number rule.

    Read from the hub's own request plan (``units.plan``) and its own sentences, never copied: a form asked
    for from its English with the count in place of the digit carries ``units._with_count_hint`` in its hint
    (*source* is that English, as the hub sends it); a form beside a count written outside the block carries
    ``units.NUMBER_OUTSIDE_HINT`` (*source* None: the English text is unchanged). Empty when the English does
    not parse as an ARB message (``_flutter_blocks`` then says the older rule).
    """
    try:
        level = units.plan(hub_parse(english, "arb"), locale)
    except SpanParseError:
        return []
    out: list[tuple[str, str, str, str | None]] = []
    for blk in _planned_blocks(level):
        for branch in blk.branches:
            hint = branch.level.unit.hint
            # The hub's keep-the-words-and-count sentence for this form: the unit's text is the rewritten English.
            count_rule = units._with_count_hint(branch.selector)  # noqa: SLF001 - the hub's one wording of it
            if count_rule in hint:
                out.append((blk.block.argument, branch.selector, count_rule, branch.level.unit.text))
            # The number is written outside the block: only words go in this form.
            if units.NUMBER_OUTSIDE_HINT in hint:
                out.append((blk.block.argument, branch.selector, units.NUMBER_OUTSIDE_HINT, None))
    return out


def _planned_blocks(level: units.Level):
    """Every planned block under *level*, each before the blocks inside its branches (source order)."""
    for blk in level.blocks:
        yield blk
        for branch in blk.branches:
            yield from _planned_blocks(branch.level)


def element_list(encoded: codec.Encoded) -> str:
    """'{count} (1 time, a placeholder), <x1/> (1 time, a web address)' for the prompt."""
    return ", ".join(f"{form} ({_times(count)}, {desc})" for form, count, desc in encoded.elements)


def defect_lines(encoded: codec.Encoded, answer: str, finding_ids: list[str],
                 exact_shared: list[str] | None = None) -> list[str]:
    """Plan 3.6: retry prompts name the exact defect, in the form the model sees.

    *exact_shared* holds the details of the answer's ``icu_exact_form_shared`` findings (the hub's own
    ``icu.exact_form_shared`` sentences, checks._exact_shared), so the retry names the number rule it broke.
    """
    lines: list[str] = []
    got = Counter()
    for form, count, _desc in encoded.elements:
        got[form] = answer.count(form)
        # Name each element whose count changed, with both numbers.
        if got[form] != count:
            lines.append(f"Your answer had {form} {_times(got[form])}; the English has it {_times(count)}.")
    ids = set(finding_ids)
    if "edge_whitespace" in ids:
        lines.append("Keep the leading and trailing spaces of the English text exactly.")
    if "newline_count" in ids:
        lines.append("Keep the same number of line breaks as the English text.")
    # Every ICU defect, the ARB exact-form one (checks._exact_shared) included, gets the frame line.
    if ids & {"icu_parse", "icu_skeleton", "icu_branch_spans", "icu_category_invalid",
              "icu_category_missing", "icu_pound", "icu_exact_form_shared"}:
        # Not "every selector": the instructions list the forms this language needs.
        lines.append("Keep the ICU message frame exactly: argument names, the plural/select keyword and every "
                     "brace, with the selectors these instructions state. Translate only the text inside "
                     "the branches.")
    # Fix (code review): the retry said only the frame line, not the number rule the answer broke. The hub's
    # own words: the number-outside case gets the hub's retry line (prompts.builder.EXACT_SHARED_LINE, keyed by
    # icu.OUTSIDE_FIX as icu.outside_case reads it); any other case gets the finding's own sentence, which names
    # the form, the counts it is shown for and what to write instead.
    for detail in exact_shared or []:
        line = builder.EXACT_SHARED_LINE if detail.endswith(hub_icu.OUTSIDE_FIX) else f"{detail}."
        if line not in lines:
            lines.append(line)
    if ids & {"prompt_leak", "control_token"}:
        lines.append("Return only the translated text, with no notes and no instructions.")
    if "residue" in ids and not lines:
        lines.append("Your answer contained broken markers. Copy each fixed element exactly as written.")
    if "pair_order" in ids:
        lines.append("Keep each opening and closing marker in the same order and nesting as the English.")
    return lines
