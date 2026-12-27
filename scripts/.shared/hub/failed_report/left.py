"""What is left after Finish, saved as two pages in the tool's data folder.

``<hub>/finish/<project>/ai.md`` is the failed-translations page (``markdown.render``) over every text left, so
its answer block imports as it is (``import_overrides``). ``left-for-person.md`` lists the same texts by
language with their reasons, for someone who translates by hand. Each run replaces both: only the newest state
of the project is worth handing over. Nothing is written into the project.
"""
from __future__ import annotations

from pathlib import Path

from hub.l10n import t
from hub.write.atomic import atomic_write_bytes
from hub.write.backup import BackupError, safe_name

from . import markdown
from .store import StoreError

# The folder under the hub folder that also holds the extension's saved Finish step.
FOLDER = "finish"
AI_PAGE = "ai.md"
PERSON_PAGE = "left-for-person.md"
RESULT_SCHEMA = "finish-left.v1"


def person_page(doc: dict) -> str:
    """The texts left, one section per language, each with its English and why it is left."""
    by_language: dict[tuple[str, str], list[dict]] = {}
    for item in doc["items"]:
        by_language.setdefault((item["language"], item["locale"]), []).append(item)
    lines = [f"# {t('problems_export.left.title', project=doc['project'])}", "",
             t("problems_export.left.summary", items=len(doc["items"]), languages=len(by_language)), ""]
    # Languages by name, so a translator finds theirs.
    for (language, locale), items in sorted(by_language.items()):
        lines += [f"## {language} ({locale}): {len(items)}", ""]
        for item in items:
            why = " ".join(reason["why"] for reason in item["reasons"])
            # Newlines inside a text would break the list, so each is shown on its one line.
            english = " ".join(str(item["english"]).split())
            lines.append(f"- `{item['key']}` ({item['file']}): {english}")
            lines.append(f"  - {why}")
        lines.append("")
    return "\n".join(lines) + "\n"


def save(hub: Path, project: str, doc: dict) -> dict:
    """Write both pages and return the ``finish-left.v1`` result; with nothing left, no page is kept."""
    try:
        folder = Path(hub) / FOLDER / safe_name(project, "project name")
    except BackupError as exc:
        raise StoreError(str(exc)) from exc
    ai, person = folder / AI_PAGE, folder / PERSON_PAGE
    try:
        if not doc["items"]:
            # An older page would hand over texts that are done now.
            ai.unlink(missing_ok=True)
            person.unlink(missing_ok=True)
        else:
            folder.mkdir(parents=True, exist_ok=True)
            atomic_write_bytes(ai, markdown.render(doc).encode("utf-8"))
            atomic_write_bytes(person, person_page(doc).encode("utf-8"))
    except OSError as exc:
        raise StoreError(str(exc)) from exc
    count = len(doc["items"])
    return {"schema": RESULT_SCHEMA, "project": doc["project"], "items": count,
            "languages": len({i["locale"] for i in doc["items"]}),
            "ai": str(ai) if count else None, "report": str(person) if count else None}
