"""Prompt adapter for Hy-MT2-7B (candidates C, C0 and C5, plan 5.7; WS15 task 2).

Prompt formats from the public model card https://huggingface.co/tencent/Hy-MT2-7B,
read 2026-11-29 through a fetch summary (source; short quotes only, so the
longer wording below is this harness's own where marked):

* No system prompt (card: "our models do not have a default system_prompt");
  one user message.
* Default translation (card, Chinese form): ``将以下文本翻译为{target_lang}，
  注意只需要输出翻译后的结果，不要额外解释：`` then the source on its own line.
  Used for mode ``raw`` with plain output: the vendor default, nothing added.
* Structured-data template (card): keep structure and hierarchy, translate only
  user-facing text, never translate code tags, keys or variable placeholders
  (the card's examples: ``{{var}}``, ``${var}``, ``%s``, ``%d``). Used for
  mode ``native`` (raw spans, each named) and for ``tag``/``sentinel``. The
  card's exact Chinese sentences for this template were longer than the fetch
  could quote, so the rule sentences below are this harness's own (unverified
  against the card text).
* Language names: full names, Chinese names in Chinese prompts (card), so the
  same table as Index-Translate (``locales.CHINESE_NAMES``).
* Card sampling for the 7B: temperature 0.7, top_p 0.6, top_k 20,
  repetition_penalty 1.05 (Ollama calls it ``repeat_penalty``).
* No thinking mode on the card, so ``think`` is not sent.
* Languages: 38 listed, no Swahili (card; plan 5.7 excludes Hy-MT2 for sw).
"""
from __future__ import annotations

from bench import checks, codec, locales
from bench.adapters import base
# The card wording and message template live in hub.prompts.profiles, shared with the hub run path.
from hub.prompts import profiles

PROFILE = profiles.HY_MT2


class HyMt2Adapter(base.Adapter):
    """Card formats: default prompt for raw, structured-data rules for native, tag and sentinel."""

    name = "hy_mt2"
    modes = ("raw", "native", "tag", "sentinel")
    default_mode = "native"
    send_think = PROFILE.send_think
    excluded_locales = frozenset({"sw"})

    def messages(self, row: dict, locale: str, encoded: codec.Encoded, mode: str,
                 output: str, defect_lines: list[str]) -> list[dict]:
        """One user message in the card's default or structured-data form."""
        lang = locales.CHINESE_NAMES[locale]
        if mode == "raw" and not defect_lines and output == "plain":
            # The vendor default: instruction line, then the raw string.
            return profiles.hy_prompt(profiles.HY_MT2_WORDING, lang, encoded.text, [], plain=True)
        lines: list[str] = []
        if encoded.elements:
            # Counts in Chinese keep the rule line in one language, as for Index-Translate.
            listed = "、".join(f"{form}（{count}次）" for form, count, _desc in encoded.elements)
            lines.append("以下元素必须原样保留，出现次数与原文相同：" + listed)
        if any(form.startswith("<g") for form, _c, _d in encoded.elements):
            lines.append("每对 <gN> … </gN> 标记包裹的文字需要翻译，两个标记都必须保留。")
        if row.get("icu"):
            # Lists the target language's plural forms (shared by every adapter).
            lines += base.icu_instructions(row["english"], locale, "zh", flutter=checks.is_arb_row(row))
        if profiles.has_edge_space(row["english"]):
            # The wording is the profile's, shared with the hub adapter.
            lines.append(profiles.HY_MT2_WORDING.keep_edges)
        if row.get("context"):
            lines.append("界面位置（英文说明）：" + row["context"])
        for defect in defect_lines:
            # Retry hints stay in English: they quote the elements verbatim.
            lines.append("上次译文有误：" + defect)
        if output == "structured":
            lines.append('以 JSON 格式输出：{"translation": "译文"}')
        # The shared template wraps these lines in the card's opening, rule and closing line.
        return profiles.hy_prompt(profiles.HY_MT2_WORDING, lang, encoded.text, lines, plain=False)
