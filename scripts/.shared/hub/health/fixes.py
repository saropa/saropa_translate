"""``fix`` of each problem row: whether ``repair`` has a safe repair for it.

Asked of the repair engine itself (same row building, same re-validation),
so the check never offers a Fix that ``repair --preview`` would not. Only
broken rows of the two kinds the engine repairs are looked at, and only
among the rows listed, so the cost is a few hundred texts at most and the
files are not read again.
"""
from __future__ import annotations

from pathlib import Path

from hub.adapters import base

from . import kinds as K
from .catalogs import Catalogs

# The kinds hub/repair/engine.candidate can repair.
REPAIRABLE = frozenset({K.PLACEHOLDER, K.PLURAL})


def fill(rows: list[dict], judged: Catalogs, root: Path, config) -> str:
    """Set ``fix`` on every row in *rows*: ``{available, id}`` (``id`` is the ``r-`` repair id or None).

    Returns a note for the log when the repairs could not be worked out, else "".
    """
    for row in rows:
        row["fix"] = {"available": False, "id": None}
    wanted = {r["id"]: r for r in rows if r["severity"] == K.BROKEN and r["kind"] in REPAIRABLE}
    # Nothing repairable: the repair engine is not even imported.
    if not wanted:
        return ""
    try:
        # Imported late: the repair engine imports this package's kinds and the whole write path.
        from hub.memory.known_bad import KnownBadStore  # noqa: PLC0415
        from hub.repair import engine  # noqa: PLC0415
        from hub.write.commit import ProjectRef  # noqa: PLC0415

        project = ProjectRef(config.name, Path(root), config, None)
        known_bad = KnownBadStore.for_project(project.root)
        resources = {res.name: res for res in config.resources}
        pairs = {(p.path, p.locale): p for p in judged.pairs}
        # One engine pass per text, however many rows it has.
        found: list = []
        for path, locale, key in sorted({(r["resource"], r["locale"], r["key"]) for r in wanted.values()}):
            pair = pairs[(path, locale)]
            item = next(f for f in pair.result["findings"] if f["key"] == key)
            entry = base.Entry(key, item["english"], item["value"], item["profile"], {})
            found += engine._rows(project, resources[pair.resource], pair.ref, entry,  # noqa: SLF001
                                  known_bad)
        for repair in engine.plan(found).repairs:
            row = wanted.get(repair.row.problem_id)
            if row is not None:
                row["fix"] = {"available": True, "id": repair.id}
    except Exception as exc:  # noqa: BLE001 - a damaged known-bad store must not fail the check
        # The rows offer no fix, and the log says why.
        return f"repairs: {type(exc).__name__}: {exc}"
    return ""
