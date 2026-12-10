"""Prompt adapter for Index-Translate-9B (candidate B, plan 5.7).

Prompt formats taken from the public model cards, read 2026-11-29:
https://huggingface.co/IndexTeam/Index-Translate-9B and its GGUF repository
https://huggingface.co/IndexTeam/Index-Translate-9B-GGUF.

* Plain prompt (card): ``请将以下{source-language}文本翻译为{target-language}，
  直接输出翻译结果，不要进行任何解释。`` then a blank line, then the source text.
  Used for mode ``raw``: the model sees the raw string and nothing else, which
  is the vendor's own default.
* Constrained "instTrans" prompt (card): an opening line
  ``请将以下{source-language}{genre}翻译成{target-language}，并且严格遵循所有约束要求。``,
  a ``【源文】`` block holding the source, a ``【约束要求】`` block with numbered
  items prefixed ``【硬性要求】`` (hard) or ``【注意】`` (soft), and the closing
  line ``只输出译文，不要有任何额外说明。``. The card names variable placeholders
  (``{variable}``) and code blocks as hard-constraint content. Used for modes
  ``native`` (raw spans named as hard constraints), ``tag`` and ``sentinel``.
* One user message, no system message (card: "no system message is added by
  the client"); greedy decoding, temperature 0, thinking off.

Unverified, because the card shows fragments, not a complete template file:
the exact line breaks between the blocks, the wording of a placeholder
constraint (the card gives terminology and style examples only, so the
Chinese constraint sentences below are this harness's own), and the Chinese
language names the vendor client uses (see ``locales.CHINESE_NAMES``).
"""
from __future__ import annotations

from bench import checks, codec, locales
from bench.adapters import base

# Card: plain translation line, with English named as the source language.
PLAIN_HEAD = "请将以下英语文本翻译为{lang}，直接输出翻译结果，不要进行任何解释。"
# Card: constrained template opening; the genre here is "software UI text".
CONSTRAINED_HEAD = "请将以下英语{genre}翻译成{lang}，并且严格遵循所有约束要求。"
GENRE = "软件界面文本"
SOURCE_MARK = "【源文】"
CONSTRAINTS_MARK = "【约束要求】"
HARD_MARK = "【硬性要求】"
SOFT_MARK = "【注意】"
CLOSING = "只输出译文，不要有任何额外说明。"


class IndexTranslateAdapter(base.Adapter):
    """Card prompt formats; ``native`` is the constrained template with raw spans."""

    name = "index_translate"
    modes = ("raw", "native", "tag", "sentinel")
    default_mode = "native"

    def messages(self, row: dict, locale: str, encoded: codec.Encoded, mode: str,
                 output: str, defect_lines: list[str]) -> list[dict]:
        """One user message in the card's plain or constrained format."""
        lang = locales.CHINESE_NAMES[locale]
        if mode == "raw" and not defect_lines and output == "plain":
            # The vendor default: plain prompt, raw string, no constraints.
            return [{"role": "user", "content": PLAIN_HEAD.format(lang=lang) + "\n\n" + encoded.text}]
        hard: list[str] = []
        soft: list[str] = []
        if encoded.elements:
            # Chinese counts ("（2次）") keep the constraint line in one language.
            listed = "、".join(f"{form}（{count}次）" for form, count, _desc in encoded.elements)
            hard.append("以下占位符和标记必须原样保留，不得翻译、修改、增加或删除，出现次数与源文相同：" + listed)
        if any(form.startswith("<g") for form, _c, _d in encoded.elements):
            hard.append("每对 <gN> … </gN> 标记包裹的文字需要翻译，两个标记都必须保留。")
        if row.get("icu"):
            # Lists the target language's plural forms, one hard constraint per line.
            hard += base.icu_instructions(row["english"], locale, "zh", flutter=checks.is_arb_row(row))
        if row["english"][:1].isspace() or row["english"][-1:].isspace():
            hard.append("保留源文开头和结尾的空格。")
        for defect in defect_lines:
            # Retry hints stay in English: they quote the elements verbatim.
            hard.append("上次译文有误：" + defect)
        if output == "structured":
            hard.append('以 JSON 格式输出：{"translation": "译文"}')
        if row.get("context"):
            soft.append("界面位置（英文说明）：" + row["context"])
        items = [f"{HARD_MARK}{h}" for h in hard] + [f"{SOFT_MARK}{s}" for s in soft]
        lines = [CONSTRAINED_HEAD.format(genre=GENRE, lang=lang), SOURCE_MARK, encoded.text]
        # The card's template always has a constraints block; with nothing to
        # constrain (raw mode, plain output, no context) the plain prompt above applies.
        if items:
            lines.append(CONSTRAINTS_MARK)
            lines += [f"{i}. {item}" for i, item in enumerate(items, 1)]
        lines.append(CLOSING)
        return [{"role": "user", "content": "\n".join(lines)}]
