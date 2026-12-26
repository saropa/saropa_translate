"""One progress point per audit or translation run, kept in the hub data folder.

A point holds what was measured at that moment, per language: coverage
counts, problem counts by severity, review-state counts (C12 levels) and
the engine mix of the values, plus the project's configuration findings by
severity. A part that was not measured is ``None``, never zero: a point made
from an old audit file has no review states and no engine mix, because the
audit file does not hold them and they cannot be known after the fact.

Rules:

* The files live in ``<hub root>/history/``; nothing is written into a
  project (the project's catalogs and level history are only read).
* Append-only JSON lines. A damaged file is an error, never an empty history.
* Backfill uses only the C5 audit files already in ``<hub root>/audits``.
* Recording never fails the audit or run that triggered it: the caller gets
  the reason back and says it.
"""
from __future__ import annotations

import re
from pathlib import Path

from hub import audit as _audit
from hub import project_config
from hub.audit import c5
from hub.audit import levels as lvl
from hub.memory import _jsonl, provenance
from hub.memory._common import StringId, value_hash
from hub.project_config._io import read_object
from hub.settings import paths

SCHEMA = "progress.v1"
FOLDER = "history"
# What triggered a point.
AUDIT, RUN = "audit", "run"
# Engine-mix label of a value no hub write accounts for (made before the hub, or changed by hand).
NOT_RECORDED = "not_recorded"
# A project name becomes a file name: no separators, no leading dot (so never "..").
_NAME = re.compile(r"^[^\\/:*?\"<>|.][^\\/:*?\"<>|]*$")


def folder(root: Path) -> Path:
    """``<hub root>/history``."""
    return Path(root) / FOLDER


def history_file(root: Path, project: str) -> Path:
    """The history file of *project*; ValueError for a name that is not a plain file name."""
    # A name with a separator would write outside the history folder.
    if not _NAME.match(project):
        raise ValueError(f"project name {project!r} cannot be used as a file name")
    return folder(root) / f"{project}.jsonl"


def read_history(root: Path, project: str) -> list[dict]:
    """Stored points of *project* in file order; StoreReadError on a damaged file."""
    return _jsonl.read_records(history_file(root, project))


def projects_with_history(root: Path) -> list[str]:
    """Names that have a history file."""
    base = folder(root)
    # No folder yet: nothing was ever recorded.
    if not base.is_dir():
        return []
    return sorted(p.stem for p in base.glob("*.jsonl"))


def locale_counts(block: dict, row: dict) -> dict:
    """The coverage and problem counts of one C5 locale row.

    ``clean + flagged + english_fallback + missing == total``, so the four
    can be drawn as parts of one whole.
    """
    mine = [f for f in block["findings"] if f["locale"] == row["locale"]]
    # Distinct strings, not findings: one string with three findings is one flagged string.
    flagged_keys = len({(f["resource"], f["key"]) for f in mine})
    # Fallback strings with a finding are not in "present", so they are not taken from it.
    flagged = max(0, flagged_keys - row.get("english_fallback_flagged", 0))
    present = row["present"]
    flagged = min(flagged, present)
    hard = sum(1 for f in mine if f["severity"] == "hard")
    return {"total": row["total"], "present": present, "missing": row["missing"],
            "english_fallback": row.get("english_fallback", 0), "flagged": flagged,
            "clean": present - flagged, "hard": hard, "soft": len(mine) - hard,
            "review": None, "engines": None}


def point_from_block(block: dict, *, time: str, source: str, validator_version: str) -> dict:
    """A point holding what a C5 project block itself says (no review states, no engines)."""
    config = {"high": 0, "medium": 0, "low": 0}
    for finding in block["config_findings"]:
        # An unknown severity is still a finding; count it under its own name.
        config[finding["severity"]] = config.get(finding["severity"], 0) + 1
    return {"schema": SCHEMA, "project": block["name"], "time": time, "source": source,
            "validator_version": validator_version,
            "locales": {row["locale"]: locale_counts(block, row) for row in block["locales"]},
            "config": config}


def engine_mix(project_root: Path, rows: list) -> dict[str, int]:
    """Strings with a value, counted by the model, engine or tier that wrote the value now there.

    A provenance record counts only when its value hash matches the value on
    disk; anything else is ``not_recorded``.
    """
    latest: dict[str, dict] = {}
    mix: dict[str, int] = {}
    for row in rows:
        # A missing string has no engine.
        if row.value is None:
            continue
        # Each locale file of provenance is read once.
        if row.locale not in latest:
            records = _jsonl.read_records(provenance.locale_file(project_root, row.locale))
            # File order: a later write of the same string replaces the earlier one.
            latest[row.locale] = {StringId.of(r): r for r in records}
        rec = latest[row.locale].get(row.sid)
        label = NOT_RECORDED
        if rec and rec.get("value_hash") == value_hash(row.value):
            label = rec.get("model") or rec.get("engine") or rec.get("tier") or NOT_RECORDED
        mix[label] = mix.get(label, 0) + 1
    return mix


def add_live_state(point: dict, project_root: Path, name: str, config=None, hub: Path | None = None) -> None:
    """Fill review-state counts and engine mix from the project as it is now (read only).

    A project whose catalogs or stores cannot be read keeps ``None``: not
    measured is never shown as zero. *config* is the settings the caller
    already used; the project check passes it because a project whose
    settings live only in the tool's data folder has no file here to load.
    *hub* is that data folder, where a read-only project's accepted findings
    are kept.
    """
    try:
        # Loaded only when the caller has none: the project's own file is the default.
        if config is None:
            # Imported on use: the command layer imports this module.
            from hub.cli._common import held_settings  # noqa: PLC0415
            # Fix: the tool's own settings copy was not passed, so such a project recorded no review states.
            held = held_settings(project_root, hub) if hub else None
            config = project_config.load(project_root, name, fallback=held)
        # The caller's hub folder, so the review states honor the acceptances kept there.
        # An unreadable language file is left out, so the other languages' review counts are still recorded (owner
        # rule: a language without issues is never blocked); that language simply has no counts this time.
        unreadable: list = []
        rows = lvl.collect(project_root, config, hub=hub, unreadable=unreadable)
    except (project_config.ConfigError, _audit.AuditError, _jsonl.StoreReadError, OSError, ValueError):
        return
    for locale, counts in point["locales"].items():
        mine = [r for r in rows if r.locale == locale]
        counts["review"] = lvl.counts(mine)
        try:
            counts["engines"] = engine_mix(project_root, mine)
        except (_jsonl.StoreReadError, OSError, ValueError):
            counts["engines"] = None


# The time in an audit file's name (audit-20261224T055741Z), which is its generated_at.
_STAMP = re.compile(r"audit-(\d{8}T\d{6}Z)$")


def audit_points(root: Path, after: str | None = None) -> tuple[dict[str, list[dict]], int]:
    """``({project: points}, unreadable audit count)`` from the stored C5 audit files.

    *after* (a point's time) leaves unopened the files named no later than it:
    a project's history already holds them, and reading every one of hundreds
    of large audit files made ``status progress`` give no answer for minutes.
    """
    out: dict[str, list[dict]] = {}
    skipped = 0
    base = paths.audits_folder(root)
    files = sorted(base.glob("audit-*.json")) if base.is_dir() else []
    cut = after.replace("-", "").replace(":", "") if after else ""
    for path in files:
        # A file with no time in its name cannot be judged by it, so it is read.
        stamp = _STAMP.match(path.stem)
        if cut and stamp and stamp.group(1) <= cut:
            continue
        try:
            doc = read_object(path, label=path.name)
            # A file that breaks the contract would give invented numbers.
            if c5.check(doc):
                skipped += 1
                continue
        except (ValueError, OSError, RuntimeError):
            skipped += 1
            continue
        for block in doc["projects"]:
            out.setdefault(block["name"], []).append(point_from_block(
                block, time=doc["generated_at"], source=AUDIT, validator_version=doc["validator_version"]))
    return out, skipped


def _backfill(root: Path, project: str, before: str) -> None:
    """Start a new history file with the points of older stored audits."""
    for point in audit_points(root)[0].get(project, []):
        # The audit being recorded now is already in the folder; it is added by the caller, with live state.
        if point["time"] < before:
            _jsonl.append_record(history_file(root, project), point)


def record(root: Path, project_root: Path, block: dict, *, time: str, source: str,
           validator_version: str, config=None, live: bool = True) -> dict:
    """Append one point for *block*, backfilling older audits when the history is new.

    *config* (optional) is the project's settings as the caller loaded them;
    see :func:`add_live_state`. ``live=False`` leaves review states and the
    engine mix unmeasured (``None``): the automatic project check passes it
    because measuring them re-reads and re-judges every text, which was
    half the time of a check on a large project.
    """
    name = block["name"]
    point = point_from_block(block, time=time, source=source, validator_version=validator_version)
    # Not measured stays None, never zero (module rule).
    if live:
        # *root* is the hub data folder this history lives in, so its acceptances apply.
        add_live_state(point, project_root, name, config, hub=root)
    # Only a new history is backfilled; later runs never rewrite or repeat old points.
    if not history_file(root, name).exists():
        _backfill(root, name, time)
    _jsonl.append_record(history_file(root, name), point)
    return point


def record_audit(root: Path, project_root: Path, name: str, source: str) -> str | None:
    """Audit *project_root* (read only, no model) and record the point; the reason when it failed."""
    try:
        # Imported on use: the command layer imports this module.
        from hub.cli._common import held_settings  # noqa: PLC0415
        # Fix: the tool's own settings copy was not passed, so a project not yet saved into its folder recorded no
        # history at all, while every command read it.
        config = project_config.load(project_root, name, fallback=held_settings(project_root, root))
        # *root* is the hub folder: without it a read-only project's accepted findings were counted again.
        doc = _audit.build([_audit.audit_project(project_root, config, hub=root)])
        record(root, project_root, doc["projects"][0], time=doc["generated_at"], source=source,
               validator_version=doc["validator_version"],
               # The settings already read, so the live state is measured from the same ones.
               config=config)
    except Exception as exc:  # noqa: BLE001 - history must never turn a finished run into a failure
        return f"{type(exc).__name__}: {exc}"
    return None
