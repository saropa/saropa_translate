"""Prompt adapter for general Qwen chat models (candidates A, A0 and R, plan 5.7).

Builds the default prompt contract of plan 3.6, written fresh for the
harness. It does not import or copy the ported ``qwen_engine._build_prompt``:
that builder carries defect T2 (it tells the model about "placeholder
tokens" that are not in the text) and seeded example names (T15).

Contract points kept from plan 3.6:
* every element is named in the form the model receives it, with its count;
* the element block is omitted when there are no elements (no "add none");
* the source label avoids the word "Text" (it was echoed as an invented
  ``{text}``), and no example token names appear anywhere.
"""
from __future__ import annotations

from bench import codec, locales
from bench.adapters import base

SYSTEM = "You are a professional software localization translator."


class QwenChatAdapter(base.Adapter):
    """System plus one user message, English instructions; raw, tag and sentinel modes."""

    name = "qwen_chat"
    # Qwen chat has no documented constraint format of its own, so no "native".
    modes = ("raw", "tag", "sentinel")
    default_mode = "raw"

    def messages(self, row: dict, locale: str, encoded: codec.Encoded, mode: str,
                 output: str, defect_lines: list[str]) -> list[dict]:
        """Plan 3.6 prompt contract for one string."""
        lang = locales.ENGLISH_NAMES[locale]
        lines = [f"Translate the English UI text below into {lang} ({locale}), for a software product."]
        if row.get("context"):
            lines.append(f"Where it appears: {row['context']}")
        if encoded.elements:
            lines.append("The text contains these fixed elements. Copy each one exactly, the stated number "
                         f"of times, and place it where {lang} grammar needs it. Do not translate, change, "
                         "add or remove any:")
            lines.append("  " + base.element_list(encoded))
        if any(form.startswith("<g") for form, _c, _d in encoded.elements):
            # Paired tags wrap translatable text; say so, or models drop the close.
            lines.append("Each <gN> ... </gN> pair wraps words: translate the words between them and keep both markers.")
        if row.get("icu"):
            lines.append("The text is an ICU MessageFormat message. Keep the argument names, the "
                         "plural/select keyword, every selector and every brace exactly; translate only "
                         "the words inside the branches.")
        if row["english"][:1].isspace() or row["english"][-1:].isspace():
            lines.append("Keep the leading and trailing spaces exactly.")
        for defect in defect_lines:
            lines.append(defect)
        if output == "structured":
            lines.append('Translate every other word. Answer with JSON only: {"translation": "<the translation>"}')
        else:
            lines.append("Translate every other word. Return only the translation.")
        lines.append("English source string:")
        lines.append(encoded.text)
        return [{"role": "system", "content": SYSTEM},
                {"role": "user", "content": "\n".join(lines)}]
