"""Removed translations, counted per text and language (contract C12 points 1-2, owner ruling 2026-12-13).

Owner ruling: by default only the owner's click removes a failed value (Remove, Fix N Problems,
``levels clear --apply``). The user may turn on the shared setting ``always_remove_broken`` (default
off): a value failing a hard check is then removed as soon as a check finds it, so the app shows US
English there. Every removal, by click or by the setting, is recorded and surfaced per text and
language with a repeat count, so the tools see a text that keeps breaking and can offer help: another
model, a glossary entry, or a hand translation.

The record is the level history the removals already write (``levels.jsonl``: ``remove_failed`` for a
value recorded as failed, ``clear`` for any other value the owner removed, ``reject`` for a meaning a
person rejected, C12 point 3). Nothing is stored twice:
:func:`ledger` reads that history and counts. A removal made by the setting carries an action id
starting with :data:`SETTING_ACTION_PREFIX`, which is how the ledger tells it from a click.

This module only reads, and stays light (the settings fields import it): the removal itself is
``hub.audit.remove_broken``.
"""
from __future__ import annotations

import json
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path

from . import levels as lv
from ._common import StringId

# The shared user setting (C15 field, catalog row B62) and its default: off, so only a click removes.
SETTING = "always_remove_broken"
DEFAULT = False
# Every removal the setting makes shares this action id prefix; a click's removal never has it.
SETTING_ACTION_PREFIX = "always-remove-"
# The level actions that take a value out of the project's file (a variety prune is not a removal of a
# broken value: the text only stopped differing from its base, so it is not counted).
REMOVAL_ACTIONS: frozenset[str] = frozenset({lv.REMOVE_FAILED, lv.CLEAR, lv.REJECT})
# From this many removals on, a text "keeps breaking" and the screens offer help.
REPEAT_AT = 2
# The help the screens offer for a repeat, in this order (codes; each screen words them).
HELP = ("another_model", "glossary", "by_hand")


def enabled(hub_root: Path | str) -> bool:
    """True only when the shared settings under *hub_root* hold ``always_remove_broken`` as boolean True.

    Fails closed, as ``keys_from_env`` does: a missing, unreadable or damaged settings file, or any
    other value (``"true"``, ``1``), leaves the setting off, so nothing is removed without a click.
    """
    # Imported here: hub.settings imports this module (fields), so a top-level import would be a cycle.
    from hub.settings import paths  # noqa: PLC0415

    try:
        data = json.loads(paths.shared_file(Path(hub_root)).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return DEFAULT
    shared = data.get("shared") if isinstance(data, dict) else None
    return isinstance(shared, dict) and shared.get(SETTING, DEFAULT) is True


def by_setting(record: dict) -> bool:
    """True when *record* was written by the always-remove setting, not by a click."""
    return str(record.get("action_id") or "").startswith(SETTING_ACTION_PREFIX)


@dataclass(frozen=True)
class Removal:
    """Every removal of one text in one language.

    Fields:
        resource, key, locale: the text's identity (resource is project-relative).
        count: removals still in effect (an undone one is not counted).
        by_setting: how many of them the always-remove setting made; the rest were clicks.
        rejected: how many of the clicks were a rejected meaning (Review's Reject Meaning, ``levels reject``).
        last_at: time of the newest removal (ISO 8601, UTC).
        checks: the hard check ids recorded with the removals, sorted (empty when none was recorded).
        last_value: the removed text of the newest removal that kept it, or None.
    """

    resource: str
    key: str
    locale: str
    count: int
    by_setting: int
    rejected: int
    last_at: str
    checks: tuple[str, ...]
    last_value: str | None

    @property
    def repeat(self) -> bool:
        """True when the text was removed at least :data:`REPEAT_AT` times: it keeps breaking."""
        return self.count >= REPEAT_AT

    def as_dict(self) -> dict:
        """JSON-ready form (contracts project-check.v1 ``removals`` and ``levels removals --json``)."""
        return {"resource": self.resource, "key": self.key, "locale": self.locale, "count": self.count,
                "by_setting": self.by_setting, "by_click": self.count - self.by_setting,
                "rejected": self.rejected,
                "last_at": self.last_at, "checks": list(self.checks), "last_value": self.last_value,
                "repeat": self.repeat, "help": list(HELP) if self.repeat else []}


def _checks(rec: dict) -> list[str]:
    """The check ids one removal record names: its finding id, which may list several, comma separated."""
    found = str(rec.get("finding_id") or "")
    return [c.strip() for c in found.split(",") if c.strip()]


def ledger(records: Iterable[dict]) -> list[Removal]:
    """Every removed text of one project's level history, most removals first, then newest first.

    Only records still in effect count (``levels.net_history``): a removal the owner undid is not one.
    """
    by_string: dict[StringId, list[dict]] = {}
    for rec in records:
        by_string.setdefault(StringId.of(rec), []).append(rec)
    out: list[Removal] = []
    for sid, history in by_string.items():
        removed = [r for r in lv.net_history(history) if r.get("action") in REMOVAL_ACTIONS]
        # A text never removed is not on the list.
        if not removed:
            continue
        kept = [r for r in removed if r.get("value_before") is not None]
        checks = sorted({c for r in removed for c in _checks(r)})
        out.append(Removal(sid.resource, sid.key, sid.locale, len(removed), sum(1 for r in removed if by_setting(r)),
                           sum(1 for r in removed if r.get("action") == lv.REJECT),
                           str(removed[-1].get("time") or ""), tuple(checks),
                           kept[-1]["value_before"] if kept else None))
    # Stable sorts, last key first: identity, then newest first, then most removals first.
    out.sort(key=lambda r: (r.resource, r.key, r.locale))
    out.sort(key=lambda r: r.last_at, reverse=True)
    out.sort(key=lambda r: r.count, reverse=True)
    return out


def summary(removals: list[Removal], limit: int) -> dict:
    """The ``removals`` block of project-check.v1: totals and at most *limit* rows (repeats come first)."""
    return {"texts": len(removals), "removals": sum(r.count for r in removals),
            "repeats": sum(1 for r in removals if r.repeat),
            "by_setting": sum(r.by_setting for r in removals),
            "rows": [r.as_dict() for r in removals[:limit]], "truncated": len(removals) > limit}


def of_project(project_root: Path) -> list[Removal]:
    """The ledger of the project at *project_root*; StoreReadError on a damaged history (never guessed)."""
    return ledger(lv.LevelStore.for_project(Path(project_root)).records())
