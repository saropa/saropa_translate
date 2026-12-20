"""Prompt adapter for Hy-MT3-7B (candidate H).

Prompt formats from the public model card
https://huggingface.co/tencent/Hy-MT3-7B-GGUF, read 2026-12-20:

* No system prompt (card: "our models do not have a default system_prompt");
  one user message.
* Language names are full names; an English prompt takes the English name.
* Default translation (card, English form): ``Translate the following text into
  {target_lang}. Note that you should only output the translated result without
  any additional explanation:``, a blank line, the source. Used for mode
  ``raw`` with plain output: the vendor default, nothing added. The card's bold
  markers are table formatting and are left out.
* Structured modes (``native``, ``tag``, ``sentinel``): the card's structured-data
  template asks that code tags, keys and variable placeholders are never
  translated or altered. The rule sentences below are this harness's own, short
  forms of it, plus the same span list every adapter sends.
* Card sampling for the 7B: temperature 0.7, top_p 0.6, top_k 20,
  repetition_penalty 1.05 (Ollama calls it ``repeat_penalty``); context 8192.
* No thinking mode on the card, so ``think`` is not sent.
"""
from __future__ import annotations

from bench import checks, codec
from bench.adapters import base
# One table of language names for every English-instruction prompt.
from hub.prompts import languages

# Card: default translation instruction, English form.
DEFAULT_HEAD = ("Translate the following text into {lang}. Note that you should only output the translated result "
                "without any additional explanation:")
# Structured-data opening; the genre is "software UI text" as for the other adapters.
STRUCTURED_HEAD = "Translate the following software interface text into {lang}."
# The card's structured-data rule, shortened.
KEEP_RULE = ("Translate only the user-facing text. Never translate or alter code tags, keys or variable "
             "placeholders.")
CLOSING = "Only output the translated result without any additional explanation:"
# Card: max_context 8192.
CARD_NUM_CTX = 8192


class HyMt3Adapter(base.Adapter):
    """Card formats: default prompt for raw, structured-data rules for native, tag and sentinel."""

    name = "hy_mt3"
    modes = ("raw", "native", "tag", "sentinel")
    default_mode = "native"
    send_think = False
    min_num_ctx = CARD_NUM_CTX

    def messages(self, row: dict, locale: str, encoded: codec.Encoded, mode: str,
                 output: str, defect_lines: list[str]) -> list[dict]:
        """One user message in the card's default or structured-data form."""
        lang = languages.name(locale)
        # The vendor default applies only to a first, plain request for the raw string.
        if mode == "raw" and not defect_lines and output == "plain":
            return [{"role": "user", "content": DEFAULT_HEAD.format(lang=lang) + "\n\n" + encoded.text}]
        lines = [STRUCTURED_HEAD.format(lang=lang), KEEP_RULE]
        # Name each fixed element and its count, so the model cannot drop or double one unnoticed.
        if encoded.elements:
            lines.append("Keep these elements exactly, each as often as in the source: " + base.element_list(encoded))
        # Paired markers wrap words that must still be translated.
        if any(form.startswith("<g") for form, _c, _d in encoded.elements):
            lines.append("Translate the text inside each <gN> … </gN> pair and keep both markers.")
        if row.get("icu"):
            # Lists the target language's plural forms (shared by every adapter).
            lines += base.icu_instructions(row["english"], locale, "en", flutter=checks.is_arb_row(row))
        # Edge spaces are part of the string and are otherwise trimmed by the model.
        if row["english"][:1].isspace() or row["english"][-1:].isspace():
            lines.append("Keep the leading and trailing spaces of the source.")
        if row.get("context"):
            lines.append("Where the text appears: " + row["context"])
        for defect in defect_lines:
            # Retry hints quote the elements verbatim.
            lines.append("The last translation was wrong: " + defect)
        if output == "structured":
            lines.append('Answer as JSON: {"translation": "..."}')
        lines.append(CLOSING)
        lines.append("")
        lines.append(encoded.text)
        return [{"role": "user", "content": "\n".join(lines)}]
