"""Prompt adapter for translategemma:4b (candidate D, plan 5.7; WS15 task 2).

TranslateGemma requires one fixed user message. Format from the Ollama
library page https://ollama.com/library/translategemma:4b, read 2026-11-29
through a fetch summary (source):

* "You are a professional {SOURCE_LANG} ({SOURCE_CODE}) to {TARGET_LANG}
  ({TARGET_CODE}) translator." then a sentence on meaning and nuances, then
  "Produce only the {TARGET_LANG} translation, without any additional
  explanations or commentary. Please translate the following {SOURCE_LANG}
  text into {TARGET_LANG}:", then two blank lines, then the text (the page:
  "There are two blank lines before the text to translate"). The middle
  sentence was paraphrased by the fetch; the wording below is the published
  TranslateGemma prompt as this harness knows it (unverified word for word).
* Codes: ISO codes, with ``zh-Hans`` for Simplified Chinese (page example).

Consequences of a fixed format, each a harness decision:

* No context line, element list or retry hint: anything added inside the
  message would be read as text to translate. The retry is the same message at
  the retry temperature, so the report shows whether a second sample helps.
* Output ``plain`` only: the format has no place for a JSON instruction.
* Modes ``raw``, ``tag`` and ``sentinel``; there is no ``native`` constraint
  format. In tag and sentinel mode the stand-ins sit in the text unexplained.
* Gemma 3 has no thinking mode, so ``think`` is not sent. Sampling: greedy
  (temperature 0), a harness choice; the page sets only top_k 64 and top_p 0.95.
"""
from __future__ import annotations

from bench import codec, locales
from bench.adapters import base

SOURCE_LANG = "English"
SOURCE_CODE = "en"
# Page example uses zh-Hans for Simplified Chinese; every other code is the hub locale.
CODES = {"zh": "zh-Hans"}
TEMPLATE = ("You are a professional {src} ({src_code}) to {lang} ({code}) translator. Your goal is to "
            "accurately convey the meaning and nuances of the original {src} text while adhering to "
            "{lang} grammar, vocabulary, and cultural sensitivities.\n"
            "Produce only the {lang} translation, without any additional explanations or commentary. "
            "Please translate the following {src} text into {lang}:\n\n\n{text}")
# English names without the script note the Qwen prompt adds ("Persian (Farsi)").
NAMES = {**locales.ENGLISH_NAMES, "fa": "Persian", "fil": "Filipino", "zh": "Chinese"}


class TranslateGemmaAdapter(base.Adapter):
    """The one required message, nothing added."""

    name = "translategemma"
    modes = ("raw", "tag", "sentinel")
    default_mode = "raw"
    outputs = ("plain",)
    send_think = False

    def messages(self, row: dict, locale: str, encoded: codec.Encoded, mode: str,
                 output: str, defect_lines: list[str]) -> list[dict]:
        """The fixed format; *defect_lines* are ignored on purpose (see module docstring)."""
        text = TEMPLATE.format(src=SOURCE_LANG, src_code=SOURCE_CODE, lang=NAMES[locale],
                               code=CODES.get(locale, locale), text=encoded.text)
        return [{"role": "user", "content": text}]
