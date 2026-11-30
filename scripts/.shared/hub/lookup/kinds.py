"""Validator findings of one value as the problem rows of ``project-check.v1``.

The check-id to kind table and the id recipe are owned by ``hub/health/kinds``
(the project check): a hover problem must carry the same id as the Problems
row, or its link points nowhere. Integrator fix: this module used to keep its
own copy of the table and recipe; it now imports them.
"""
from __future__ import annotations

from hub.health import kinds as health_kinds
# Re-exported so callers of this module keep working; the table lives in one place.
from hub.health.kinds import kind_of, problem_id  # noqa: F401

# The kinds a lookup can report, in the contract's order (unused never applies to one value).
KINDS = tuple(k for k in health_kinds.KIND_ORDER if k != health_kinds.UNUSED)
SEVERITIES = ("broken", "warning", "missing")


def problems(findings, resource: str, key: str, locale: str) -> list[dict]:
    """One ``{id, kind, severity, detail}`` per kind, from validator findings.

    The severity is the worst of the kind's findings and the detail is the
    first finding of that severity (a hard one explains more than a soft one).
    """
    rows: dict[str, dict] = {}
    for item in findings:
        kind = kind_of(item.check_id, item.span_kind)
        severity = "broken" if item.severity == "hard" else "warning"
        row = rows.get(kind)
        # First finding of the kind, or a worse one than the row already has.
        if row is None or (severity == "broken" and row["severity"] != "broken"):
            rows[kind] = {"id": problem_id(resource, key, locale, kind), "kind": kind,
                          "severity": severity, "detail": item.detail}
    return sorted(rows.values(), key=lambda r: (SEVERITIES.index(r["severity"]), KINDS.index(r["kind"])))


def missing(resource: str, key: str, locale: str) -> dict:
    """The single problem of a text with no translation."""
    return {"id": problem_id(resource, key, locale, "missing"), "kind": "missing", "severity": "missing",
            "detail": ""}
