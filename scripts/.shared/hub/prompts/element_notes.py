"""What the fixed elements hold, from a catalog's own metadata, for the prompt's "What the elements hold:" line.

Two sources exist: the ARB ``@key.placeholders`` object (type, example,
description per name; compact JSON text in ``Entry.meta``) and the VS Code
``comment`` when it names a placeholder ("{0} is a rule set name").

The notes are built per unit, at prompt time, from the elements that unit
shows: an ICU branch, a split sentence or a batch entry never gets a note
about an element it does not hold, and each element is named in the form the
model sees (raw, tag or sentinel).
"""
from __future__ import annotations

import json
import re
from collections.abc import Mapping

from .encode import Encoded

# Request context keys carrying the raw metadata. They are not printed as they are: ``notes`` turns them into
# the printed line, filtered to the unit's own elements.
META_KEY = "placeholder_meta"
COMMENT_KEY = "placeholder_comment"
# Metadata field names in ``Entry.meta``.
_DESCRIPTION, _PLACEHOLDERS, _COMMENT = "description", "placeholders", "comment"
# A comment that names a brace placeholder is about the elements, not about where the string appears.
_TOKEN = re.compile(r"\{\w+\}")
# The placeholder name inside an element's own text: {name}, $name or ${name}.
_NAME = re.compile(r"\{\s*(\w+)\s*\}|\$\{?(\w+)\}?")
# The ARB placeholder fields worth sending, with the words that introduce each.
_FIELDS = (("type", "type"), ("example", "sample value"), (_DESCRIPTION, "meaning"))
# Said whenever a sample value is shown: models otherwise write the sample where the placeholder belongs.
KEEP_ELEMENT = ("A sample value only shows what the code puts there at run time: keep the element itself in the "
                "translation and never write the sample value in its place.")


def meta_context(meta: Mapping[str, str]) -> dict[str, str]:
    """The request context entries that come from an English entry's metadata."""
    out = {"where": meta.get(_DESCRIPTION) or "", META_KEY: meta.get(_PLACEHOLDERS) or ""}
    comment = meta.get(_COMMENT) or ""
    # A comment naming a placeholder explains the elements; "Where it appears: {0} is a name" would mislead.
    if _TOKEN.search(comment):
        out[COMMENT_KEY] = comment
    # A general comment is VS Code's description; an ARB description, when present, keeps the line.
    elif comment and not out["where"]:
        out["where"] = comment
    return out


def _placeholders(text: str) -> dict:
    """The ARB placeholders object from its JSON text; empty when absent or not an object."""
    if not text:
        return {}
    try:
        data = json.loads(text)
    except ValueError:
        # Hand-edited metadata that does not parse costs the note, never the translation.
        return {}
    return data if isinstance(data, dict) else {}


def _one_line(value: object) -> str:
    """*value* as text on one line, so a multi-line note cannot break the prompt's layout."""
    return " ".join(str(value).split())


def _described(spec: object) -> tuple[str, bool]:
    """('type String, sample value "Math"', has a sample) for one placeholder's metadata."""
    # A placeholder entry that is not an object says nothing usable.
    if not isinstance(spec, Mapping):
        return "", False
    parts: list[str] = []
    sampled = False
    for field, label in _FIELDS:
        value = _one_line(spec.get(field) if spec.get(field) is not None else "")
        if not value:
            continue
        # The sample is quoted so it reads as a value, not as words of the instruction.
        if field == "example":
            sampled = True
            value = f'"{value}"'
        parts.append(f"{label} {value}")
    return ", ".join(parts), sampled


def notes(context: Mapping[str, str], encoded: Encoded) -> str:
    """The text of the "What the elements hold:" line for one unit; empty when nothing applies to it."""
    stand_ins = dict(encoded.mapping)
    # (form the model sees, original text) of every element this unit shows.
    shown = [(e.form, stand_ins.get(e.form, e.form)) for e in encoded.elements]
    specs = _placeholders(context.get(META_KEY, ""))
    lines: list[str] = []
    sampled = False
    for form, original in shown:
        match = _NAME.fullmatch(original)
        # Only placeholders have a name to look up; tags, links and ICU blocks do not match.
        if not match:
            continue
        text, has_sample = _described(specs.get(match.group(1) or match.group(2)))
        if text:
            lines.append(f"{form}: {text}")
            sampled = sampled or has_sample
    out = "; ".join(lines)
    if out:
        out += "."
    # Only after a sample: a type alone invites no substitution.
    if sampled:
        out += " " + KEEP_ELEMENT
    comment = _one_line(context.get(COMMENT_KEY, ""))
    # The author's comment is sent only with a unit that holds a placeholder it names.
    if comment and any(original in comment for _form, original in shown):
        for stand_in, original in encoded.mapping:
            comment = comment.replace(original, stand_in)
        out = f"{out} {comment}".strip()
    return out
