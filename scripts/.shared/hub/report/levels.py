"""Quality levels on the pages (contract C12, WS08 task 6).

Input: a ``levels.v1`` document (proposal, recorded in the WS08 plan: WS09
stores levels and is not merged yet)::

    {"schema": "levels.v1", "generated_at": "2026-12-01T10:00:00Z",
     "strings": [{"project": "app", "resource": "lib/app_de.arb", "key": "title",
                  "locale": "de", "level": "translated", "reason": ""}]}

Static reports show counts per project and locale only. The live pages add
filters at every C12 scope (string, selection, key, language, project,
level) and the six actions; ``preview`` gives the count an action would
affect, which the page shows before the click. The write itself belongs to
WS09 (through the daemon, WS11); this module never changes a level.
"""
from __future__ import annotations

import fnmatch
import re
from collections.abc import Iterable, Mapping

SCHEMA = "levels.v1"
# C12 levels in the order the pages list them (worst first, then approvals).
LEVELS = ("missing", "failed", "outdated", "translated", "blind_approved", "native_approved", "blocked")
# C12 actions, in button order.
ACTIONS = ("queue", "clear", "approve", "reject", "block", "unblock")
BLOCKED = "blocked"
# Which levels each action can change (C12 transition table). A blocked
# string is skipped by every action but unblock (C12 invariant, proposal).
APPLIES_TO: dict[str, frozenset[str]] = {
    "queue": frozenset({"missing", "failed", "outdated"}),
    "clear": frozenset({"failed"}),
    "approve": frozenset({"translated", "blind_approved"}),
    # C12 point 3: the same levels the reject row allows (hub/memory/levels.py).
    "reject": frozenset({"translated", "blind_approved", "native_approved", "outdated", "failed"}),
    "block": frozenset(set(LEVELS) - {BLOCKED}),
    "unblock": frozenset({BLOCKED}),
}
# C12 open point 10 default: queueing ``translated`` for an upgrade is off.
UPGRADE_LEVEL = "translated"
# Actions that need a reason in the C12 transition table.
NEEDS_REASON = frozenset({"reject", "block", "unblock"})
# Fields of a filter (C12 scopes); one place so the page and the preview agree.
FILTER_FIELDS = ("project", "resource", "key", "locale", "level")
_STRING_FIELDS = ("project", "resource", "key", "locale", "level")
_STAMP = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z$")


def check(doc: object) -> list[str]:
    """Every problem of a ``levels.v1`` document (empty when valid)."""
    if not isinstance(doc, Mapping):
        return ["top: must be an object"]
    problems: list[str] = []
    if doc.get("schema") != SCHEMA:
        problems.append(f"schema: must be {SCHEMA!r}")
    if not isinstance(doc.get("generated_at"), str) or not _STAMP.match(doc["generated_at"]):
        problems.append("generated_at: must be UTC written YYYY-MM-DDTHH:MM:SSZ")
    strings = doc.get("strings")
    if not isinstance(strings, list):
        return [*problems, "strings: must be a list"]
    seen: set[tuple] = set()
    for i, item in enumerate(strings):
        where = f"strings[{i}]"
        # Each string needs its identity and a known level.
        if not isinstance(item, Mapping):
            problems.append(f"{where}: must be an object")
            continue
        for key in _STRING_FIELDS:
            if not isinstance(item.get(key), str) or not item[key]:
                problems.append(f"{where}.{key}: must be non-empty text")
        if item.get("level") not in LEVELS:
            problems.append(f"{where}.level: unknown level {item.get('level')!r}")
        ident = tuple(item.get(k) for k in ("project", "resource", "key", "locale"))
        # C12: one level per string.
        if ident in seen:
            problems.append(f"{where}: string listed twice")
        seen.add(ident)
    return problems


def counts(doc: Mapping) -> list[dict]:
    """Level counts per project and locale, every level present (zeros included)."""
    table: dict[tuple[str, str], dict[str, int]] = {}
    for item in doc["strings"]:
        bucket = table.setdefault((item["project"], item["locale"]), dict.fromkeys(LEVELS, 0))
        bucket[item["level"]] += 1
    return [{"project": p, "locale": loc, "counts": c, "total": sum(c.values())}
            for (p, loc), c in sorted(table.items())]


def totals(rows: Iterable[Mapping]) -> dict[str, int]:
    """Level counts summed over several ``counts`` rows."""
    out = dict.fromkeys(LEVELS, 0)
    for row in rows:
        for level, n in row["counts"].items():
            out[level] += n
    return out


def matches(item: Mapping, filters: Mapping) -> bool:
    """True when one string passes every filter; ``key`` accepts a glob (``status.*``).

    A filter value may be a list (a selection or several levels); an absent
    or empty value passes every string.
    """
    for name in FILTER_FIELDS:
        wanted = filters.get(name)
        # No filter on this field.
        if wanted in (None, "", []):
            continue
        values = wanted if isinstance(wanted, list) else [wanted]
        if name == "key":
            # Key patterns are globs, the C12 "key pattern" filter.
            if not any(fnmatch.fnmatchcase(item["key"], str(v)) for v in values):
                return False
        elif item[name] not in values:
            return False
    return True


def _ident(item: Mapping) -> tuple:
    """The C12 identity of one string: project, resource, key, locale."""
    return tuple(item.get(k) for k in ("project", "resource", "key", "locale"))


def _in_scope(item: Mapping, filters: Mapping) -> bool:
    """True when *item* is in the page's scope: the ticked strings when there is a selection, else the filters.

    The page sends ``{"selection": [...]}`` when strings are ticked (the C12
    "selection" scope), and the daemon applies exactly those strings, so the
    count shown before the click must count exactly those too.
    """
    selection = filters.get("selection")
    if selection is not None:
        return _ident(item) in {_ident(s) for s in selection if isinstance(s, Mapping)}
    return matches(item, filters)


def preview(doc: Mapping, action: str, filters: Mapping, *, upgrade_translated: bool = False) -> dict:
    """What *action* would change under *filters*: ``{"action", "matched", "affected", "skipped_blocked"}``.

    Shown before the click (C12: every bulk action shows its count first).
    Raises ValueError for an unknown action.
    """
    if action not in ACTIONS:
        raise ValueError(f"unknown action {action!r}")
    allowed = set(APPLIES_TO[action])
    # Queueing translated strings for an upgrade is a user option (default off).
    if action == "queue" and upgrade_translated:
        allowed.add(UPGRADE_LEVEL)
    chosen = [s for s in doc["strings"] if _in_scope(s, filters)]
    affected = [s for s in chosen if s["level"] in allowed]
    blocked = sum(1 for s in chosen if s["level"] == BLOCKED and action != "unblock")
    return {"action": action, "matched": len(chosen), "affected": len(affected), "skipped_blocked": blocked,
            "needs_reason": action in NEEDS_REASON}
