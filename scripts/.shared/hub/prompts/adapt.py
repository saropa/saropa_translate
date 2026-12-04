"""The "adapt to variety" prompt of WS27 (task 10; Design 4): edit a base text into a regional variety.

The translation prompt (``builder``) asks a model to translate English. This
one asks something narrower: given the English source, the base text (the
bare catalog's value, for example Brazilian Portuguese), the rule-made draft
for the target variety (word rules and glossary already applied) and both
variety names, change only what differs in the target variety (vocabulary,
grammar such as vosotros/ustedes, the pt-PT gerund) and return the draft
unchanged when nothing differs. Glossary terms of the target variety are
listed as required, so the model is told what the adapt check will demand.

The answer is structured JSON ``{"translation": ...}``, the same shape the
translation prompt uses, so every backend (and the scripted fake) answers it
the same way. No placeholder encoding: the texts are sent as they are in the
catalogs, and the full validator judges the answer against the English
before ``commit_value`` writes it (placeholders, ICU, script, plurals).

``ADAPT_PROMPT_VERSION`` is stored with every adapted value (provenance
``prompt_version``). Bump it on any change to the wording or the answer shape.
"""
from __future__ import annotations

import json
from collections.abc import Sequence

# Bumped on any change to the wording or answer parsing below (recorded in provenance).
ADAPT_PROMPT_VERSION = "adapt-1"
SYSTEM = "You are a professional software localization editor for regional language varieties."
# The JSON schema of the answer (the translation prompt's shape, so backends need nothing new).
SCHEMA: dict = {
    "type": "object",
    "properties": {"translation": {"type": "string"}},
    "required": ["translation"],
}


def messages(*, english: str, base_text: str, draft: str, base_name: str, target_name: str,
             required_terms: Sequence[str] = ()) -> tuple[dict, ...]:
    """The system and user messages of one adapt request (Design 4).

    Every input is placed under its own label, so the model can tell the
    English source, the base text and the draft apart. The draft is what
    the answer defaults to: "return the draft unchanged" keeps a model from
    rewording a text that has no regional difference.
    """
    lines = [
        f"Adapt a {base_name} software text to {target_name}.",
        f"Change only what differs in {target_name}: vocabulary, spelling and grammar forms. "
        "Keep the meaning, tone, length, punctuation and every placeholder, tag and code exactly as they are.",
        "Start from the draft. If nothing in it differs in "
        f"{target_name}, return the draft unchanged. Never translate the text again from the English.",
        "",
        f"English source string: {english}",
        f"{base_name} text: {base_text}",
        f"{target_name} draft: {draft}",
    ]
    # Required terms only when the glossary has some for this text, so an empty line never confuses a model.
    if required_terms:
        lines.append(f"Required {target_name} terms (use each exactly as written): "
                     + "; ".join(required_terms))
    lines += ["", 'Answer with JSON only: {"translation": "<the ' + target_name + ' text>"}']
    return ({"role": "system", "content": SYSTEM}, {"role": "user", "content": "\n".join(lines)})


def parse_answer(content: str) -> str | None:
    """The adapted text from a model answer, or None when the answer is not the asked JSON.

    A plain-text answer is not accepted: without the JSON wrapper there is
    no telling commentary from the text, and a guessed text would be
    written into the catalog.
    """
    try:
        data = json.loads(content)
    except (TypeError, ValueError):
        return None
    value = data.get("translation") if isinstance(data, dict) else None
    # An empty or non-string answer has no text to judge.
    if not isinstance(value, str) or not value.strip():
        return None
    return value
