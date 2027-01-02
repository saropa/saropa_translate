"""Every text left, in one file an AI fills in place and the tool imports again (``failed_report --export``).

Owner report (2027-01-02): "There is no way to get an ai handover of all open keys to manually extract and then
import to close gaps." The failed-translations report lists only what a run tried and failed. This file lists
every text the project check counts as left, one row each, in the Import Corrections format: the AI writes
``new_value`` into the same rows and the file is imported from the same path (``import_overrides``), through
every check a run's answer passes.

Texts the spelling rules write are not in it, since no AI is needed for them; ``counts.by_rules`` says how many,
so ``counts.listed + counts.by_rules`` is the number every screen calls left.

Saved as ``<hub>/open_texts/<project>/open-texts-<all or language>-<stamp>.json``, never in the project. Each
export is a new file: an older one may hold answers nobody has imported yet.
"""
from __future__ import annotations

import json
from collections.abc import Sequence
from pathlib import Path

from hub.l10n import t
from hub.locale_tags import fold
from hub.write.atomic import atomic_write_bytes
from hub.write.backup import BackupError, safe_name

from .store import StoreError

SCHEMA = "open-texts.v1"
RESULT_SCHEMA = "open-texts-export.v1"
FOLDER = "open_texts"
PREFIX = "open-texts-"
# The scope part of the name of an export of every language.
ALL = "all"
# Catalog keys of what the AI must do, in file order.
INSTRUCTION_KEYS = tuple(f"problems_export.open.instructions.{n}" for n in range(1, 7))


def document(doc: dict, pairs, locales: Sequence[str] = ()) -> dict:
    """The ``open-texts.v1`` file from *doc* (``failed-translations.v1`` built with ``everything``).

    *pairs* are the judged language files, for the number of texts the rules
    still owe; *locales* narrows both to these languages (none: every one).
    """
    wanted = {fold(tag) for tag in locales}
    items = [i for i in doc["items"] if not wanted or fold(i["locale"]) in wanted]
    by_rules = sum(p.result.get("rules_pending", 0) for p in pairs if not wanted or fold(p.locale) in wanted)
    return {"schema": SCHEMA, "project": doc["project"], "generated_at": doc["generated_at"],
            "source_language": doc["source_language"], "languages": sorted({i["locale"] for i in items}),
            "counts": {"left": len(items) + by_rules, "listed": len(items), "by_rules": by_rules},
            "instructions": [t(key) for key in INSTRUCTION_KEYS], "register": doc["register"],
            "overrides": [_row(i) for i in items]}


def _row(item: dict) -> dict:
    """One text: what it is, what to keep, and the answer fields the import reads. Empty hints are left out."""
    hints = {name: item[name] for name in ("placeholders", "plural_blocks", "keep_as_is", "glossary") if item[name]}
    return {"locale": item["locale"], "language": item["language"], "key": item["key"], "resource": item["file"],
            "english": item["english"], "why": " ".join(r["why"] for r in item["reasons"]), **hints,
            "from_value": item["current"], "new_value": "", "reason": ""}


def _same(path: Path, doc: dict) -> bool:
    """True when the file at *path* says exactly what *doc* says (its time aside), so it holds no answer either."""
    try:
        old = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return False
    return isinstance(old, dict) and {**old, "generated_at": None} == {**doc, "generated_at": None}


def save(hub: Path, project: str, doc: dict, locales: Sequence[str] = ()) -> dict:
    """Write the file and return the ``open-texts-export.v1`` result; no file when nothing is listed."""
    result = {"schema": RESULT_SCHEMA, "project": doc["project"], "file": None, **doc["counts"],
              "languages": len(doc["languages"])}
    if not doc["overrides"]:
        return result
    try:
        folder = Path(hub) / FOLDER / safe_name(project, "project name")
        scope = safe_name("_".join(locales), "language") if locales else ALL
    except BackupError as exc:
        raise StoreError(str(exc)) from exc
    base = f"{PREFIX}{scope}-"
    try:
        folder.mkdir(parents=True, exist_ok=True)
        # A second click with nothing changed gives the same file, so the folder does not fill with copies.
        newest = max(folder.glob(f"{base}[0-9]*.json"), key=lambda p: p.name, default=None)
        if newest is not None and _same(newest, doc):
            return {**result, "file": str(newest)}
        stem = base + doc["generated_at"].replace("-", "").replace(":", "")
        target, number = folder / f"{stem}.json", 2
        # Two exports in one second keep both files.
        while target.exists():
            target, number = folder / f"{stem}-{number}.json", number + 1
        atomic_write_bytes(target, (json.dumps(doc, indent=1, ensure_ascii=False) + "\n").encode("utf-8"))
    except OSError as exc:
        raise StoreError(str(exc)) from exc
    return {**result, "file": str(target)}
