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

# The kinds hub/repair/engine.candidate can repair. MARKUP: a typed line break made real, or the spacing or
# order of [[x]] tokens (rows with no safe repair still get none: ``plan`` marks only rows the engine fixes).
# GARBAGE: a repeated word or phrase said once when a whole translation is left (``fixes.repeat_fix``); any other
# garbage row gets the engine's no-safe-fix reason, and a repeat that cannot be collapsed gets the reason that
# names Revert This Text to English.
REPAIRABLE = frozenset({K.PLACEHOLDER, K.PLURAL, K.MARKUP, K.GARBAGE})


def fill(rows: list[dict], judged: Catalogs, root: Path, config, hub: Path | None = None) -> str:
    """Set ``fix`` on every row in *rows*: ``{available, id}`` (``id`` is the ``r-`` repair id or None).

    *hub* is the hub data folder (a read-only project's accepted findings are
    kept there). Returns a note for the log when the repairs could not be worked out, else "".
    """
    for row in rows:
        row["fix"] = {"available": False, "id": None}
    # A list per id: one language file paired with several English files holding the same key
    # (html_tm catalogs) gives rows with the same id, and each of them must get the Fix.
    wanted: dict[str, list[dict]] = {}
    for row in rows:
        if row["severity"] == K.BROKEN and row["kind"] in REPAIRABLE:
            wanted.setdefault(row["id"], []).append(row)
    # Nothing repairable: the repair engine is not even imported.
    if not wanted:
        return ""
    try:
        markers = {(r["resource"], r["locale"], r["key"]) for same in wanted.values() for r in same}
        for repair in plan(markers, judged, root, config, hub).repairs:
            # A repair of a row that was cut from the list has no row to mark.
            for row in wanted.get(repair.row.problem_id, []):
                row["fix"] = {"available": True, "id": repair.id}
    except Exception as exc:  # noqa: BLE001 - a damaged known-bad store must not fail the check
        # The rows offer no fix, and the log says why.
        return f"repairs: {type(exc).__name__}: {exc}"
    return ""


def plan(markers, judged: Catalogs, root: Path, config, hub: Path | None = None):
    """The repair engine's plan (``engine.Plan``) for the texts *markers* names, from the judged files.

    *markers* are ``(language file, locale, key)`` of texts with a finding.
    Built from the values this check already read, so the repairs and skip
    reasons belong to the same read of the files as the rows (``fill`` and
    ``problems_export`` share this one path). Raises what the engine raises
    (a damaged known-bad store); each caller decides what that means.
    """
    # Imported late: the repair engine imports this package's kinds and the whole write path.
    from hub.memory.known_bad import KnownBadStore  # noqa: PLC0415
    from hub.repair import engine  # noqa: PLC0415
    from hub.write.commit import ProjectRef  # noqa: PLC0415

    project = ProjectRef(config.name, Path(root), config, None)
    known_bad = KnownBadStore.for_project(project.root)
    # The same acceptances as `repair` reads, so the check never offers to rewrite a form kept on purpose.
    accepted = engine.acceptances(project.root, hub)
    resources = {res.name: res for res in config.resources}
    # Which pair judged each text. Fix: this used to keep one pair per (language file, language),
    # but a language file serves every English file of its resource (one html_tm TM for all
    # catalogs), so a text from any but the last catalog was not found (StopIteration).
    # The first pair holding the text wins, as in engine.scan, which reads each text once.
    texts: dict[tuple[str, str, str], tuple] = {}
    for pair in judged.pairs:
        for item in pair.result["findings"]:
            texts.setdefault((pair.path, pair.locale, item["key"]), (pair, item))
    # One engine pass per text, however many rows it has.
    found: list = []
    for marker in sorted(markers):
        # A text with no validator finding (an old-check row) has nothing the engine could repair.
        if marker not in texts:
            continue
        pair, item = texts[marker]
        entry = base.Entry(marker[2], item["english"], item["value"], item["profile"], {})
        found += engine._rows(project, resources[pair.resource], pair.ref, entry,  # noqa: SLF001
                              known_bad, accepted)
    return engine.plan(found)
