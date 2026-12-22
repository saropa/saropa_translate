"""The failed-translations report as Markdown: one page to paste into an AI chat or hand to a translator.

The JSON file (``failed-translations.v1``) is for tools and for an AI that edits
files; this page is the same report for a chat or a person. It ends with the
answer format, a JSON block in the Import Corrections format already filled
with every item's language, key and current value, so the answer imports as it
is (``import_overrides``).

Every heading and label comes from the catalog (``problems_export.failed.md.*``);
the texts themselves (English, failed values) are fenced so Markdown never
changes them.
"""
from __future__ import annotations

import json

from hub import linkmark
from hub.l10n import t


def _code(text: str | None) -> str:
    """*text* as inline code that survives any backticks inside it; a dash for no text."""
    if text is None:
        return t("problems_export.failed.md.none")
    # One more backtick than the longest run inside, so the text cannot close its own fence.
    longest, run = 0, 0
    for char in text:
        run = run + 1 if char == "`" else 0
        longest = max(longest, run)
    fence = "`" * (longest + 1)
    # A space inside the fence keeps a text that starts or ends with a backtick readable.
    pad = " " if text.startswith("`") or text.endswith("`") or not text.strip() else ""
    return f"{fence}{pad}{text}{pad}{fence}"


def _answer_rows(doc: dict) -> list[dict]:
    """One Import Corrections row per item, with ``new_value`` left for the answer."""
    return [{"locale": item["locale"], "key": item["key"], "resource": item["file"], "from_value": item["current"],
             "new_value": "", "reason": ""} for item in doc["items"]]


def _item_lines(number: int, item: dict) -> list[str]:
    """The lines of one item: heading, then one labeled line per fact."""
    lines = [f"### {number}. {item['language']} ({item['locale']}) · {item['key']}", ""]
    lines.append(f"- {t('problems_export.failed.md.file')}: {_code(item['file'])}")
    lines.append(f"- {t('problems_export.failed.md.english')}: {_code(item['english'])}")
    lines.append(f"- {t('problems_export.failed.md.failed')}: {_code(item['failed_value'])}")
    for reason in item["reasons"]:
        lines.append(f"- {t('problems_export.failed.md.why')}: {reason['why']}")
    if item["placeholders"]:
        lines.append(f"- {t('problems_export.failed.md.placeholders')}: " + ", ".join(_code(p) for p in item["placeholders"]))
    for block in item["plural_blocks"]:
        lines.append(f"- {t('problems_export.failed.md.plural', argument=block['argument'], type=block['type'])}: "
                     + ", ".join(_code(f) for f in block["forms"]))
    if item["keep_as_is"]:
        lines.append(f"- {t('problems_export.failed.md.keep')}: " + ", ".join(_code(p) for p in item["keep_as_is"]))
    for term in item["glossary"]:
        lines.append(f"- {t('problems_export.failed.md.glossary')}: {_code(term['term'])} = {_code(term['translation'])}")
    lines.append(f"- {t('problems_export.failed.md.current')}: {_code(item['current'])}")
    lines.append("")
    return lines


def render(doc: dict) -> str:
    """The whole page for *doc* (a ``failed-translations.v1`` document)."""
    counts = doc["counts"]
    lines = [f"# {t('problems_export.failed.md.title', project=doc['project'])}", "",
             t("problems_export.failed.md.summary", items=counts["items"], languages=counts["languages"],
               at=doc["generated_at"]), ""]
    # A part that could not be read is said, so a short report is never mistaken for a complete one.
    for part in doc["unread"]:
        lines += [t(f"problems_export.failed.md.unread.{part}"), ""]
    lines += [f"## {t('problems_export.failed.md.instructions')}", ""]
    lines += [f"{n}. {text}" for n, text in enumerate(doc["instructions"], start=1)]
    lines.append("")
    register = doc.get("register") or {}
    if register.get("default"):
        lines += [t("problems_export.failed.md.register", register=register["default"]), ""]
    lines += [f"## {t('problems_export.failed.md.items')}", ""]
    for number, item in enumerate(doc["items"], start=1):
        lines += _item_lines(number, item)
    lines += [f"## {t('problems_export.failed.md.answer')}", "", # A report file: the Problems screen the answer is imported on becomes a Markdown link.
              linkmark.render(t("problems_export.failed.md.answer_how"), linkmark.MARKDOWN), "",
              "```json", json.dumps({"version": 1, "overrides": _answer_rows(doc)}, indent=2, ensure_ascii=False), "```", ""]
    return "\n".join(lines)
