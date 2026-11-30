"""A temp hub for the WS25 tests: one synthetic project, registered, approval chosen per test.

``make_hub(tmp, approved=True)`` writes the WS09 synthetic project (US
English ``a`` and ``b``, German ``b``) under *tmp* and a ``registry.json``
naming it ``app``. ``set_access(root, level, project=None, caps=None)``
writes the agent access setting through the real C15 library, so the tests
exercise the same path the configuration screens use.
"""
from __future__ import annotations

import datetime
import json
import sys
from pathlib import Path

NAME = "app"
NOW = datetime.datetime(2026, 12, 1, 10, 0, 0, tzinfo=datetime.timezone.utc)


def make_hub(tmp: Path, *, approved: bool = True):
    """``(hub root, ProjectRef)`` of a temp hub with one registered synthetic project."""
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "write"))
    import write_project as wp  # noqa: PLC0415 - the shared WS09 builder
    project = wp.make_project(tmp, {"a": "Open {0}", "b": "Save"}, {"de": {"b": "Speichern"}}, name=NAME)
    root = Path(tmp) / "hub"
    root.mkdir(exist_ok=True)
    registry = {"schema": "registry.v1",
                "projects": {NAME: {"path": str(project.root), "migration_approved": approved}}}
    (root / "registry.json").write_text(json.dumps(registry), encoding="utf-8")
    return root, project


def set_access(root: Path, level: str | None, *, project: str | None = None, caps: dict | None = None) -> None:
    """Write ``agents.access`` (shared, or one project's override and caps) through hub.settings."""
    from hub import settings  # noqa: PLC0415
    if project is None:
        request = {"scope": "shared", "path": "shared.agents.access", "value": level, "reason": "test"}
    else:
        request = {"scope": f"project:{project}", "path": "settings.agents",
                   "value": {"access": level, "unattended": caps}, "reason": "test"}
    result = settings.apply_change(request, root, actor="test", now=NOW)
    if result.status not in (settings.APPLIED, settings.UNCHANGED):
        raise AssertionError(f"settings change refused: {result.as_dict()}")


def files(folder: Path) -> dict[str, bytes]:
    """Every file under *folder* with its bytes (to prove a preview wrote nothing)."""
    return {p.relative_to(folder).as_posix(): p.read_bytes() for p in sorted(Path(folder).rglob("*")) if p.is_file()}
