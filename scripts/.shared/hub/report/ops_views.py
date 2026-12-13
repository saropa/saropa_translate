"""Job progress, PC profile, setup and key-scan pages (WS08 tasks 10 and 11).

Inputs, each optional (a page with no input shows its empty state):

* jobs: a ``jobs.v1`` status document. **Proposal** until WS11 task 1
  defines the daemon status schema; the fields below are the ones plan 6.8
  and 6.9 name (state, progress, ETA range, alerts).
* PC profile: a C14 ``profile.json`` (WS18), with its gaps from
  ``hub.pc_profile.gaps.find_gaps``.
* setup: C16 items (WS22 ``SetupItem.as_dict``); the detail text is
  rendered here from the ``setup`` catalog, so the page holds no text of
  its own for them.
* key scan: C17 blocks (WS23) under each C5 project's ``key_scan``.

Point-in-time values (free VRAM, free RAM, free disk, job progress) carry
the time they were measured, so a page never shows a stored number as
current.
"""
from __future__ import annotations

import re
from collections.abc import Iterable, Mapping

from hub.l10n import t
from hub.pc_profile import gaps as _gaps
from hub.pc_profile import schema as _profile_schema

from . import numbers
from .c5_views import KEY_SCAN_KINDS

# The helper writes jobs.v2 (Activity plan 5.2: kind, progress, result per job); a jobs.v1 document from an older
# helper is still read, since every v2 field is additive.
JOBS_SCHEMA = "jobs.v2"
JOBS_SCHEMAS = ("jobs.v1", JOBS_SCHEMA)
# Job states (plan 6.9 job controls); one place for the page and the check.
JOB_STATES = ("queued", "running", "paused", "done", "failed", "stopped")
# Alert severities, worst first.
ALERT_SEVERITIES = ("error", "warning", "info")
# Profile fields that are provenance, shown in the section header, not as rows.
_PROVENANCE = ("measured", "source", "error")
_STAMP = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:Z|[+-]\d{2}:\d{2})$")
# The only C17 kind with a per-key action (WS23 task 4: remove unused, with a preview).
REMOVABLE_KIND = "unused_in_source"


def _count(value: object) -> bool:
    """A whole number of 0 or more (JSON true is not a count)."""
    return isinstance(value, int) and not isinstance(value, bool) and value >= 0


def check_jobs(doc: object) -> list[str]:
    """Every problem of a ``jobs.v1`` or ``jobs.v2`` document (empty when valid)."""
    if not isinstance(doc, Mapping):
        return ["top: must be an object"]
    problems = []
    if doc.get("schema") not in JOBS_SCHEMAS:
        problems.append(f"schema: must be one of {', '.join(JOBS_SCHEMAS)}")
    if not isinstance(doc.get("generated_at"), str) or not _STAMP.match(doc["generated_at"]):
        problems.append("generated_at: must be an ISO 8601 time with a zone")
    for i, job in enumerate(doc.get("jobs") or []):
        where = f"jobs[{i}]"
        # Each job needs an id, a known state and consistent counts.
        if not isinstance(job, Mapping):
            problems.append(f"{where}: must be an object")
            continue
        if job.get("state") not in JOB_STATES:
            problems.append(f"{where}.state: unknown state {job.get('state')!r}")
        if not all(_count(job.get(k)) for k in ("done", "total", "failed")):
            problems.append(f"{where}: done, total and failed must be whole numbers")
        elif job["done"] + job["failed"] > job["total"]:
            problems.append(f"{where}: done + failed is more than total")
        if not isinstance(job.get("updated_at"), str) or not _STAMP.match(job["updated_at"]):
            problems.append(f"{where}.updated_at: must be an ISO 8601 time with a zone")
    for i, alert in enumerate(doc.get("alerts") or []):
        # Alerts need a known severity so the page can order them.
        if not isinstance(alert, Mapping) or alert.get("severity") not in ALERT_SEVERITIES:
            problems.append(f"alerts[{i}].severity: must be one of {', '.join(ALERT_SEVERITIES)}")
    return problems


def _log_id(path: object) -> str | None:
    """The Logs page id of a job's run log path (``log_layout.log_id``), or None without one."""
    if not isinstance(path, str) or not path:
        return None
    try:
        import log_layout  # noqa: PLC0415 - scripts/.shared, on sys.path wherever the report runs
    except ImportError:
        # Outside the hub layout there is no Logs page to link to.
        return None
    return log_layout.log_id(path)


# Translation memory states the page has words for (hub.memory.tm_process.STATES); others show as unknown.
MEMORY_STATES = ("unavailable", "stopped", "starting", "ready", "refused", "writes_stopped", "failed")
# The longest memory reason shown; the helper's own messages are one line.
MEMORY_REASON_MAX = 300


def memory_view(block: object) -> dict | None:
    """The translation memory line from the status document's ``memory`` block, or None without a usable one."""
    # Written by another process: each field is checked, and a block without a state is no line.
    if not isinstance(block, Mapping) or not isinstance(block.get("state"), str):
        return None
    state = block["state"] if block["state"] in MEMORY_STATES else "unknown"
    reason = block.get("reason")
    # A ready memory needs no reason; elsewhere a reason string is kept, cut to one readable length.
    reason = reason.strip()[:MEMORY_REASON_MAX] or None if state != "ready" and isinstance(reason, str) else None
    queued = block.get("queued")
    # Only a whole number above zero is a count (bool is an int in Python, and is not a count).
    queued = queued if isinstance(queued, int) and not isinstance(queued, bool) and queued > 0 else 0
    return {"state": state, "reason": reason, "queued": queued}


def jobs_view(doc: Mapping | None) -> dict:
    """Jobs and alerts page; ``available`` is False when no daemon status was given."""
    # No status document: the daemon (WS11) is not running or not built yet.
    if doc is None:
        return {"available": False, "generated_at": None, "jobs": [], "alerts": [], "memory": None}
    jobs = []
    for job in doc.get("jobs") or []:
        jobs.append({"job_id": job.get("job_id") or "", "project": job.get("project") or "",
                     "locales": list(job.get("locales") or []), "state": job["state"],
                     "done": job["done"], "failed": job["failed"], "total": job["total"],
                     "progress_pct": numbers.floor_share(job["done"], job["total"]),
                     "started_at": job.get("started_at"), "updated_at": job["updated_at"],
                     "eta": job.get("eta"),
                     # Additive (helper status): why it waits or failed, in plain words that name the fix, the
                     # retry time after an engine failure, and the id of its run log for the Logs page (never
                     # the path: the page sends ids only).
                     "reason": job.get("reason"), "cause": job.get("cause"), "cause_code": job.get("cause_code"),
                     "retry_at": job.get("retry_at"),
                     "log_id": _log_id(job.get("log"))})
    alerts = sorted(doc.get("alerts") or [],
                    key=lambda a: (ALERT_SEVERITIES.index(a["severity"]), a.get("time") or ""))
    return {"available": True, "generated_at": doc["generated_at"], "jobs": jobs,
            "alerts": [{"time": a.get("time"), "severity": a["severity"], "text": a.get("text") or ""}
                       for a in alerts],
            # Additive: the translation memory service's state (None from a helper older than the block).
            "memory": memory_view(doc.get("memory"))}


def _scalar_rows(section: Mapping, prefix: str = "") -> list[dict]:
    """Flatten one profile section into ``{"field", "value"}`` rows (lists of objects kept as JSON)."""
    rows = []
    for key, value in section.items():
        # Provenance fields are shown once per section, not as data rows.
        if not prefix and key in _PROVENANCE:
            continue
        name = f"{prefix}{key}"
        if isinstance(value, Mapping):
            rows.extend(_scalar_rows(value, f"{name}."))
        else:
            rows.append({"field": name, "value": value})
    return rows


def pc_view(profile: Mapping | None, expected_models: list | None = None) -> dict:
    """PC profile and setup gaps page (C14).

    States: ``empty`` (no profile yet), ``error`` (the profile breaks C14) or
    ``ok``. Point-in-time fields are listed with their section's measured time.
    """
    # No profile collected yet: the page says how to collect one.
    if profile is None:
        return {"state": "empty", "created": None, "sections": [], "gaps": [], "problems": []}
    problems = _profile_schema.validate(dict(profile))
    # A broken profile is shown as an error with its problems, never as data.
    if problems:
        return {"state": "error", "created": profile.get("created"), "sections": [], "gaps": [],
                "problems": problems}
    sections = []
    for name in _profile_schema.SECTIONS:
        section = profile[name]
        live = set(_profile_schema.POINT_IN_TIME.get(name, ()))
        rows = _scalar_rows(section)
        for row in rows:
            # A point-in-time value is true only at its measured time (C14).
            row["point_in_time"] = row["field"].split(".")[-1] in live
        sections.append({"name": name, "measured": section.get("measured"), "source": section.get("source"),
                         "error": section.get("error"), "rows": rows})
    found = _gaps.find_gaps(dict(profile), expected_models)
    order = {"error": 0, "warning": 1, "info": 2}
    found.sort(key=lambda g: (order.get(g["severity"], 3), g["gap_id"]))
    return {"state": "ok", "created": profile.get("created"), "platform": profile.get("platform_name"),
            "sections": sections, "gaps": found, "problems": []}


def setup_view(items: Iterable[Mapping] | None) -> dict:
    """Setup page (C16): each item with its text, preview, instructions and download size.

    The fix button appears only after the preview (WS22 rule); the page
    reads ``fixable`` to know whether it may offer one at all. Admin items
    are never fixable: they carry instructions only.
    """
    # No setup check ran (no profile): the empty state.
    if items is None:
        return {"available": False, "items": []}
    out = []
    for item in items:
        fixable = item["state"] == "fixable" and not item.get("needs_admin")
        size = item.get("download_bytes")
        out.append({"item_id": item["item_id"], "state": item["state"],
                    # A neutral item was not checked: "ok" would claim it passed.
                    "state_label": t(f"setup.state.{'not_checked' if item.get('neutral') else item['state']}"),
                    "neutral": bool(item.get("neutral")), "facts": list(item.get("facts") or []),
                    "text": t(item["detail"], **dict(item.get("params") or {})),
                    "preview": list(item.get("preview") or []) if fixable else [],
                    "instructions": list(item.get("instructions") or []),
                    "needs_admin": bool(item.get("needs_admin")), "fixable": fixable,
                    "download_bytes": size if _count(size) else None})
    order = {"instructions": 0, "fixable": 1, "unknown": 2, "ok": 3}
    out.sort(key=lambda i: (order.get(i["state"], 4), i["item_id"]))
    return {"available": True, "items": out}


def keyscan_view(doc: Mapping) -> dict:
    """Key-scan page (C17): per project, each kind's entries; projects without a scan are listed apart."""
    projects, unscanned = [], []
    for project in sorted(doc["projects"], key=lambda p: p["name"]):
        scan = project.get("key_scan")
        # Not scanned is not "no problems": it is listed separately.
        if not isinstance(scan, Mapping):
            unscanned.append(project["name"])
            continue
        kinds = {kind: list(scan.get(kind) or []) for kind in KEY_SCAN_KINDS}
        projects.append({"name": project["name"], "kinds": kinds,
                         "counts": {k: len(v) for k, v in kinds.items()},
                         "scanned_files": scan.get("scanned_files"),
                         "scanner_version": scan.get("scanner_version") or ""})
    return {"projects": projects, "unscanned": unscanned, "kinds": list(KEY_SCAN_KINDS),
            "removable_kind": REMOVABLE_KIND}
