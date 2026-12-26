"""Hardcoded-text ratchet: a project's Dart files may not gain user-facing literals (gate ``literals``).

Ported from the contacts CI guard (``ci_guard_l10n_no_new_hardcoded.py`` and its baseline file) and made
generic. A user-facing literal is text typed straight into a widget (``Text('Save')``, ``title: 'Save'``)
instead of read from the language files. Old text stays until it is moved; the ratchet only stops NEW text:
a file fails when its count is above the accepted count (the baseline), or when a file with no accepted count
has any. The accepted counts live in the hub's folder of the project (``literal_baseline.json``) and are
replaced only by :func:`accept` (the fix action "Accept Current Counts").

The detector, its patterns and its dev-only path rule are the contacts ones unchanged, so the two tools never
disagree about what counts as a literal.
"""
from __future__ import annotations

import json
import re
from datetime import date
from pathlib import Path

from hub.l10n import t
from hub.project_folder import project_folder
from hub.write.atomic import atomic_write_bytes

from . import _settings

GATE_ID = "literals"
BASELINE_NAME = "literal_baseline.json"
BASELINE_SCHEMA = "literal-baseline.v1"
# Files scanned unless the project's ``gates.literals.include`` says otherwise.
DEFAULT_INCLUDE = ("lib/**/*.dart",)
# Never user-facing or not eligible for translation. The first group is contacts' dev-only rule (screens that
# only developers see); the second is generated code and generated language output.
DEFAULT_EXCLUDE = (
    "_developer", "_designer", "/debug/", "_dev/",
    "lib/l10n/app_localizations_", ".g.dart", ".freezed.dart", ".gr.dart", ".config.dart", "/generated/",
)
# How many files the ranking lists (the whole list is the project's backlog; the screen shows the worst first).
RANKING_LIMIT = 100

# Contacts' detector. A word boundary on each named parameter keeps ``textValueSubtitle:`` from counting as
# ``title:``; the one on ``Text(`` keeps ``SuggestionText(`` and ``AutoSizeText(`` out.
UI_PATTERNS = (
    re.compile(r"\b(?:text|label|hintText|title|subtitle|tooltip|semanticLabel)\s*:\s*'[^']+'", re.I),
    re.compile(r'\b(?:text|label|hintText|title|subtitle|tooltip|semanticLabel)\s*:\s*"[^"]+"', re.I),
    re.compile(r"\bText\s*\(\s*'[^']+'"),
    re.compile(r'\bText\s*\(\s*"[^"]+"'),
    re.compile(r"\bSelectableText\s*\(\s*'[^']+'"),
    re.compile(r'\bSelectableText\s*\(\s*"[^"]+"'),
    re.compile(r"\bCommonText\s*\(\s*'[^']+'"),
    re.compile(r'\bCommonText\s*\(\s*"[^"]+"'),
)


def baseline_path(root: Path) -> Path:
    """Where the accepted counts of the project are kept: the hub's folder inside the project."""
    return project_folder(root) / BASELINE_NAME


def count_text(text: str) -> int:
    """The number of user-facing literals in one Dart file's text."""
    return sum(len(pattern.findall(text)) for pattern in UI_PATTERNS)


def scan(root: Path, hub: Path | None = None) -> dict[str, int]:
    """``{project-relative posix path: count}`` for every scanned file with at least one literal."""
    root = Path(root)
    # *hub* goes with the read so a settings copy in a chosen data folder is found.
    own = _settings.block(root, "literals", hub)
    include = own.get("include") or DEFAULT_INCLUDE
    # The project's exclusions ADD to the defaults: dropping the dev-only and generated rules because one folder
    # was added would count text that never reaches a user.
    exclude = (*DEFAULT_EXCLUDE, *own.get("exclude", ()))
    counts: dict[str, int] = {}
    for path in _settings.glob_files(root, tuple(include)):
        rel = path.relative_to(root).as_posix()
        if _settings.excluded(rel, tuple(exclude)):
            continue
        try:
            text = path.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            # A file that vanished or is not UTF-8 is skipped rather than failing the whole gate; real damage
            # surfaces in the checks of those files.
            continue
        found = count_text(text)
        if found:
            counts[rel] = found
    return counts


class BaselineError(ValueError):
    """The saved counts exist but cannot be read."""


def load_baseline(root: Path) -> dict[str, int] | None:
    """The accepted counts, or None when none were saved; raises BaselineError for an unreadable file."""
    path = baseline_path(root)
    if not path.is_file():
        return None
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
        counts = payload["counts"]
        return {str(k): int(v) for k, v in counts.items()}
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as exc:
        raise BaselineError(str(exc)) from exc


def accept(root: Path, counts: dict[str, int] | None = None, hub: Path | None = None) -> dict[str, int]:
    """Save the current counts as the accepted ones, atomically; returns what was saved.

    Sorted keys and a stable layout keep the file's diff reviewable, as in the contacts original.
    """
    # The same settings as the check, or the accepted counts would cover other files than the checked ones.
    counts = scan(root, hub) if counts is None else counts
    payload = {
        "schema": BASELINE_SCHEMA,
        "snapshot_date": date.today().isoformat(),
        "total": sum(counts.values()),
        "files": len(counts),
        "counts": dict(sorted(counts.items())),
    }
    path = baseline_path(root)
    path.parent.mkdir(parents=True, exist_ok=True)
    atomic_write_bytes(path, (json.dumps(payload, indent=2, ensure_ascii=False) + "\n").encode("utf-8"))
    return counts


def ranking(counts: dict[str, int], baseline: dict[str, int] | None) -> list[dict]:
    """The files with the most literals first (the backlog), each with its accepted count."""
    rows = sorted(counts.items(), key=lambda kv: (-kv[1], kv[0]))
    base = baseline or {}
    return [{"path": path, "count": n, "baseline": base.get(path, 0)} for path, n in rows[:RANKING_LIMIT]]


def fix_action() -> dict:
    """The fix of a failed gate: one button, and the plain way to clear it without the button."""
    return {"kind": "action", "action": "accept_baseline", "label": t("gates.literals.fix_label"),
            "text": t("gates.literals.fix_text")}


def run(root: Path, hub: Path | None = None) -> dict:
    """The gate result for the project at *root* (see ``hub.gates.runner`` for the shape)."""
    # *hub* picks the data folder the project's settings copy is read from.
    counts = scan(root, hub)
    total, files = sum(counts.values()), len(counts)
    data = {"total": total, "files": files, "baseline_total": None}
    try:
        baseline = load_baseline(root)
    except BaselineError as exc:
        # Replacing the unreadable file is what the fix does, so the failure still carries its fix.
        return {"status": "failed", "message": t("gates.literals.unreadable", detail=str(exc)), "items": [],
                "fix": fix_action(), "data": {**data, "ranking": ranking(counts, None)}}
    if baseline is None:
        # Nothing accepted yet. A project without any literal has nothing to ratchet, so it passes.
        if not counts:
            return _ok(data, counts, None)
        items = [{"path": p, "text": t("gates.literals.item_new", now=n), "was": 0, "now": n}
                 for p, n in sorted(counts.items(), key=lambda kv: (-kv[1], kv[0]))]
        return {"status": "failed", "message": t("gates.literals.no_baseline", total=total, files=files),
                "items": items, "fix": fix_action(), "data": {**data, "ranking": ranking(counts, None)}}
    data["baseline_total"] = sum(baseline.values())
    # Only an increase fails: moving text into the language files lowers a count and needs nothing.
    worse = [(p, baseline.get(p, 0), n) for p, n in counts.items() if n > baseline.get(p, 0)]
    if not worse:
        return _ok(data, counts, baseline)
    # The worst offender first, so the reviewer sees it on top.
    worse.sort(key=lambda r: (-(r[2] - r[1]), r[0]))
    items = [{"path": p, "was": was, "now": now,
              "text": t("gates.literals.item_new", now=now) if was == 0
              else t("gates.literals.item_more", delta=now - was, was=was, now=now)}
             for p, was, now in worse]
    return {"status": "failed", "message": t("gates.literals.regressed", count=len(worse)), "items": items,
            "fix": fix_action(), "data": {**data, "ranking": ranking(counts, baseline)}}


def _ok(data: dict, counts: dict[str, int], baseline: dict[str, int] | None) -> dict:
    """The passing result."""
    return {"status": "ok", "message": t("gates.literals.ok", files=data["files"], total=data["total"]),
            "items": [], "fix": None, "data": {**data, "ranking": ranking(counts, baseline)}}
