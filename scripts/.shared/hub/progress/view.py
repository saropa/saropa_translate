"""``progress-view.v1``: the data the progress charts read.

Computed here once (shares floored to one decimal like every report, hub
plan 4.4) so the page does no arithmetic that could disagree. Stored points
are merged with points read from audit files that no stored point covers, so
audits made before history was recorded show without writing anything. No
projection, trend line or time estimate is ever computed.
"""
from __future__ import annotations

from pathlib import Path

from hub.report.numbers import floor_share
from hub.validate.levels import LEVELS

from . import history

SCHEMA = "progress-view.v1"
# Parts of the coverage whole, in drawing order (they add up to the total).
COVERAGE = ("clean", "flagged", "english_fallback", "missing")
# The key of the all-languages breakdown.
ALL = "all"
# Named engines drawn one by one; more would repeat a color, so the rest are one "other" slice.
ENGINES_SHOWN = 7
OTHER = "other"


def _slices(counts: dict[str, int], order=None) -> list[dict]:
    """``[{id, count, share}]``; *order* fixes the sequence, else largest first with not_recorded last."""
    whole = sum(counts.values())
    ids = order or sorted(counts, key=lambda k: (k == history.NOT_RECORDED, -counts[k], k))
    return [{"id": i, "count": counts.get(i, 0), "share": floor_share(counts.get(i, 0), whole)} for i in ids]


def _add(into: dict[str, int], more: dict[str, int]) -> None:
    """Add counts into *into*."""
    for key, count in more.items():
        into[key] = into.get(key, 0) + count


def _fold(counts: dict[str, int]) -> dict[str, int]:
    """Engine counts with every engine past the largest ``ENGINES_SHOWN`` summed into ``other``."""
    named = sorted((k for k in counts if k != history.NOT_RECORDED), key=lambda k: (-counts[k], k))
    # Few enough engines: nothing to fold.
    if len(named) <= ENGINES_SHOWN:
        return counts
    out = {k: counts[k] for k in named[:ENGINES_SHOWN - 1]}
    out[OTHER] = sum(counts[k] for k in named[ENGINES_SHOWN - 1:])
    if history.NOT_RECORDED in counts:
        out[history.NOT_RECORDED] = counts[history.NOT_RECORDED]
    return out


def _entry(name: str, counts: dict[str, int], time: str | None) -> dict:
    """One breakdown: when it was measured and its slices."""
    shown = _fold(counts) if name == "engines" else counts
    return {"time": time, "slices": _slices(shown, _order(name))}


def _order(name: str):
    """The fixed slice order of a breakdown (None: engines, largest first)."""
    return {"coverage": COVERAGE, "review": LEVELS}.get(name)


def _point(point: dict) -> dict:
    """A point as the page reads it: counts plus the floored clean share per language."""
    return {"time": point["time"], "source": point["source"],
            "locales": {loc: {**c, "share": floor_share(c["clean"], c["total"])}
                        for loc, c in point["locales"].items()},
            "config": point["config"]}


def _current(points: list[dict]) -> dict:
    """The newest measured breakdown per language and for all languages together.

    Each part comes from the newest point that measured it, so a later audit
    of one language, or an old point without review states, hides nothing.
    """
    latest: dict[str, dict[str, tuple[dict, str]]] = {}
    for point in points:
        for locale, counts in point["locales"].items():
            parts = latest.setdefault(locale, {})
            parts["coverage"] = ({k: counts[k] for k in COVERAGE}, point["time"])
            # None means not measured at that point; keep the older measurement.
            for name in ("review", "engines"):
                if counts.get(name) is not None:
                    parts[name] = (counts[name], point["time"])
    totals: dict[str, dict[str, int]] = {}
    out: dict[str, dict] = {}
    for locale in sorted(latest):
        entry = {}
        for name, (counts, time) in latest[locale].items():
            entry[name] = _entry(name, counts, time)
            _add(totals.setdefault(name, {}), counts)
        out[locale] = entry
    # No time on the combined entry: its parts can come from different moments.
    out[ALL] = {name: _entry(name, counts, None) for name, counts in totals.items()}
    return out


def build(root: Path, project: str | None = None) -> dict:
    """The view of every project with history or audits, or of *project* only.

    Raises StoreReadError for a damaged history file and ValueError for a
    named project whose name cannot be a file name.
    """
    # One named project with history: only audits newer than its newest stored point can add to it (the history was
    # backfilled from the older ones when it began).
    newest = None
    if project:
        newest = max((p["time"] for p in history.read_history(root, project)), default=None)
    from_audits, skipped = history.audit_points(root, after=newest)
    names = [project] if project else sorted(set(history.projects_with_history(root)) | set(from_audits))
    out = []
    for name in names:
        # An audit may carry a name no history file could have; it still shows from the audit.
        try:
            stored = history.read_history(root, name)
        except ValueError:
            if project:
                raise
            stored = []
        have = {p["time"] for p in stored}
        merged = stored + [p for p in from_audits.get(name, []) if p["time"] not in have]
        merged.sort(key=lambda p: p["time"])
        locales = sorted({loc for p in merged for loc in p["locales"]})
        out.append({"name": name, "locales": locales, "points": [_point(p) for p in merged],
                    "current": _current(merged)})
    return {"schema": SCHEMA, "projects": out, "unreadable_audits": skipped}
