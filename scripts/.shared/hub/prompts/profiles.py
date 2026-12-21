"""Per-model profiles: the format a model was rated in, in ONE place for the hub run path and the benchmark.

Why this exists: a model's rating (``hub.models`` quality records, the benchmark's check rating) is only
worth something when a real run sends the model the same thing the benchmark sent. Index-Translate-9B and
the Hy-MT models are rated in their own documented format (one user turn, no system message, the card's
own sampling), and the hub used to send them the generic format. A profile holds what a run must match:

* the prompt wording and the shared message assemblers (``index_prompt``, ``hy_prompt``), used by the
  benchmark adapters (``bench/adapters``) and the hub adapters (``hub.prompts.builder``), so the text
  is never written twice;
* the language-name table the wording uses (English or Chinese; the tables live in ``languages``);
* the sampling options the card gives (sent with every call, over the hub's own defaults);
* the context window floor, and whether the ``think`` field is sent;
* the placeholder mode the rating used (``native``: the model's own constraint format, spans shown raw);
* whether the model can word a batch request (none of these can; a run then sends one string per request).

A model without a profile gets none of this: ``profile_for`` answers None and every caller keeps the code
path it had before, byte for byte (``tests/test_model_profiles.py`` holds that).

The wording is taken from the public model cards, read 2026-11-29 and 2026-12-20 (see the benchmark
adapters' docstrings for the quoted passages and what is unverified).
"""
from __future__ import annotations

import fnmatch
from collections.abc import Mapping
from dataclasses import dataclass, field

# -- Index-Translate-9B (card: one user message, no system message) ------------------------------------
# Plain translation line, English named as the source language.
INDEX_PLAIN_HEAD = "请将以下英语文本翻译为{lang}，直接输出翻译结果，不要进行任何解释。"
# Constrained "instTrans" opening; the genre is "software UI text".
INDEX_CONSTRAINED_HEAD = "请将以下英语{genre}翻译成{lang}，并且严格遵循所有约束要求。"
INDEX_GENRE = "软件界面文本"
INDEX_SOURCE_MARK = "【源文】"
INDEX_CONSTRAINTS_MARK = "【约束要求】"
INDEX_HARD_MARK = "【硬性要求】"
INDEX_SOFT_MARK = "【注意】"
INDEX_CLOSING = "只输出译文，不要有任何额外说明。"
# Constraint line for a source that starts or ends with whitespace (the model would otherwise trim it).
INDEX_KEEP_EDGES = "保留源文开头和结尾的空格。"


def has_edge_space(text: str) -> bool:
    """True when *text* starts or ends with whitespace (the one test both code paths use for the edge-space line).

    The benchmark sends such a source as it is and asks the model to keep the spaces. The hub cuts edge
    whitespace off before the prompt (``hub.prompts.units.strip_edges``) and puts it back by code, so for a
    hub unit this is False; the shared test keeps both paths worded alike if an edge ever reaches a prompt.
    """
    return text[:1].isspace() or text[-1:].isspace()


def index_prompt(lang: str, text: str, hard: list[str], soft: list[str], *, plain: bool) -> list[dict]:
    """The Index-Translate-9B user message: the card's plain prompt, or its constrained template.

    *lang* is the Chinese language name, *hard* and *soft* the constraint sentences (the caller words them
    from its own inputs; the marks and the template are added here). *plain* sends the vendor default:
    the plain line, a blank line, the source, nothing else. The constraints block is left out when there
    are no constraints, as the benchmark's raw mode needs.
    """
    if plain:
        return [{"role": "user", "content": INDEX_PLAIN_HEAD.format(lang=lang) + "\n\n" + text}]
    items = [f"{INDEX_HARD_MARK}{h}" for h in hard] + [f"{INDEX_SOFT_MARK}{s}" for s in soft]
    lines = [INDEX_CONSTRAINED_HEAD.format(genre=INDEX_GENRE, lang=lang), INDEX_SOURCE_MARK, text]
    # The card's template has a constraints block only when there is something to constrain.
    if items:
        lines.append(INDEX_CONSTRAINTS_MARK)
        lines += [f"{i}. {item}" for i, item in enumerate(items, 1)]
    lines.append(INDEX_CLOSING)
    return [{"role": "user", "content": "\n".join(lines)}]


# -- Hy-MT2 and Hy-MT3 (card: no default system prompt, one user message) ------------------------------
@dataclass(frozen=True)
class HyWording:
    """The wording of one Hy-MT card: default line, structured-data opening, rule and closing line."""

    default_head: str
    structured_head: str
    keep_rule: str
    closing: str
    keep_edges: str


# Hy-MT2 card, Chinese form; the structured rule sentences are the harness's own short forms of the card's.
HY_MT2_WORDING = HyWording(
    default_head="将以下文本翻译为{lang}，注意只需要输出翻译后的结果，不要额外解释：",
    structured_head="请将以下软件界面文本翻译为{lang}。",
    keep_rule="只翻译用户可见的文字；代码标记、键名和变量占位符不得翻译、修改、增加或删除。",
    closing="只需要输出翻译后的结果，不要额外解释：",
    keep_edges="保留原文开头和结尾的空格。")
# Hy-MT3 card, English form (an English prompt takes the English language name).
HY_MT3_WORDING = HyWording(
    default_head=("Translate the following text into {lang}. Note that you should only output the translated "
                  "result without any additional explanation:"),
    structured_head="Translate the following software interface text into {lang}.",
    keep_rule=("Translate only the user-facing text. Never translate or alter code tags, keys or variable "
               "placeholders."),
    closing="Only output the translated result without any additional explanation:",
    keep_edges="Keep the leading and trailing spaces of the source.")


def hy_prompt(wording: HyWording, lang: str, text: str, extras: list[str], *, plain: bool) -> list[dict]:
    """The Hy-MT user message: the card's default line, or the structured-data rules plus *extras*.

    *extras* are the caller's own lines (elements, context, retry hints), placed between the rule and the
    closing line. *plain* is the vendor default: instruction line, blank line, the raw string.
    """
    if plain:
        return [{"role": "user", "content": wording.default_head.format(lang=lang) + "\n\n" + text}]
    lines = [wording.structured_head.format(lang=lang), wording.keep_rule, *extras, wording.closing, "", text]
    return [{"role": "user", "content": "\n".join(lines)}]


# -- Profiles ------------------------------------------------------------------------------------------
@dataclass(frozen=True)
class ModelProfile:
    """What a run must match for one model family (see the module text).

    Fields:
        key: the profile's name (also the registry family it belongs to).
        patterns: lowercase ``fnmatch`` patterns on the lowercase model tag.
        adapter: the hub prompt adapter name (``hub.prompts.builder.ADAPTERS``).
        names: ``zh`` or ``en``: which language-name table the wording uses.
        options: the card's sampling options, sent with every call over the hub's defaults.
        min_num_ctx: the context window floor (0: the run's own).
        send_think: False for a model with no thinking mode (the field is left out of the request).
        mode: the placeholder mode the rating used (``native``), or None for the hub's own setting.
        batch: True when the model's format can word a batch request.
        no_batch_reason: the plain sentence for the run log when ``batch`` is False.
        revision: the profile's own prompt revision, stored in the provenance stamp (``stamp``). Bump it when
            the profile's wording or message shape changes, so stored values tell the old prompt from the new.
    """

    key: str
    patterns: tuple[str, ...]
    adapter: str
    names: str
    options: Mapping[str, object] = field(default_factory=dict)
    min_num_ctx: int = 0
    send_think: bool = True
    mode: str | None = "native"
    batch: bool = False
    no_batch_reason: str = ("its own prompt format takes one string per request and has no wording for a "
                            "list of strings with a JSON answer")
    revision: str = "1"


# Index-Translate-9B: greedy decoding, thinking off (card). Rated with candidate B of the benchmark.
INDEX_TRANSLATE = ModelProfile("index-translate-9b", ("*index-translate*",), "index_translate", "zh",
                               options={"temperature": 0.0})
# The Hy-MT cards give the 7B models the same four sampling values (Ollama calls repetition_penalty
# ``repeat_penalty``). Each model keeps its own copy so a change to one card stays with that model.
_HY_CARD = {"temperature": 0.7, "top_p": 0.6, "top_k": 20, "repeat_penalty": 1.05}
HY_MT2 = ModelProfile("hy-mt2-7b", ("*hy-mt2*",), "hy_mt2", "zh", options=dict(_HY_CARD), send_think=False)
# Card: max_context 8192.
HY_MT3 = ModelProfile("hy-mt3-7b", ("*hy-mt3*",), "hy_mt3", "en", options=dict(_HY_CARD), min_num_ctx=8192,
                      send_think=False)
PROFILES: tuple[ModelProfile, ...] = (INDEX_TRANSLATE, HY_MT2, HY_MT3)


def profile_for(tag: str | None) -> ModelProfile | None:
    """The profile whose pattern matches the model *tag* (case ignored), or None for a model without one."""
    low = (tag or "").lower()
    for profile in PROFILES:
        if any(fnmatch.fnmatchcase(low, pattern) for pattern in profile.patterns):
            return profile
    return None


def language_name(profile: ModelProfile, locale: str, override: str | None = None) -> str:
    """The language name the profile's wording uses for *locale* (the ``languages`` tables, one source)."""
    # Imported here: ``languages`` has no need of this module and the bench adapters import both.
    from . import languages  # noqa: PLC0415
    table = languages.CHINESE_NAMES if profile.names == "zh" else languages.ENGLISH_NAMES
    return languages.name(locale, table, override)


def describe(model: str, profile: ModelProfile | None, batch_size: int) -> list[str]:
    """Plain run-log lines for *model*: the format in use, and why batches are off when they were asked for.

    Empty for a model without a profile, so its log reads exactly as before.
    """
    if profile is None:
        return []
    lines = [f"model {model} runs in its own prompt format ({profile.key}): one user message, "
             f"{'Chinese' if profile.names == 'zh' else 'English'} language names, the card's sampling"
             + (f", context window of at least {profile.min_num_ctx}" if profile.min_num_ctx else "")]
    if batch_size > 1 and not profile.batch:
        # Names the model, the mode it runs in (single-string, placeholder mode) and the reason.
        lines.append(f"model {model} is sent one string per request (single-string mode, placeholders in "
                     f"{profile.mode or 'the hub setting'} mode) although batches of {batch_size} were asked "
                     f"for: {profile.no_batch_reason}")
    return lines


# -- Provenance stamp ---------------------------------------------------------------------------------
# Joins the global prompt version and the profile in a stored ``prompt_version``: "13+hy-mt3-7b.1".
STAMP_JOIN = "+"


def stamp(base: str, model: str | None) -> str:
    """The ``prompt_version`` to store for a value made by *model*: *base* alone, or *base* plus its profile.

    Why not bump the global ``PROMPT_VERSION``: ``hub.translate.runner.held_reason`` sends every held text
    again when the version changes, which would re-run work (queued idle jobs included) for every model and
    project. A profiled model's prompt changed only for that model, so the stamp carries the profile and its
    revision instead: stored values tell the profile prompt (``13+index-translate-9b.1``) from the generic
    one (``13``) with no side effect. A model without a profile gets *base* unchanged, byte for byte.
    """
    profile = profile_for(model)
    return base if profile is None else f"{base}{STAMP_JOIN}{profile.key}.{profile.revision}"


def base_of(stamped: str | None) -> str | None:
    """The global prompt version inside a stored stamp (``"13+hy-mt3-7b.1"`` gives ``"13"``); None stays None.

    Callers that compare a stored version with ``PROMPT_VERSION`` (the held-text rule) use this, so a profile
    stamp never changes what counts as the same prompt: only the global version does.
    """
    if stamped is None:
        return None
    return stamped.split(STAMP_JOIN, 1)[0]
