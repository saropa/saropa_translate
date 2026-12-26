"""The one registry of project gates and the runner that runs them together (contract ``gates.v1``).

A gate is a read-only check of a project's files with a plain verdict (``ok`` or ``failed``), the files that
caused it, and, when it failed, its fix: either an action the tool can do (``accept_baseline``) or a plain
sentence saying what to do and where (UI rule: no warning without its fix). Gates run on a small thread pool
(default 4 workers): each reads files and nothing else, so they do not wait on one another.

New gates are added with :func:`register`; nothing else in this module changes. ``catalog_check`` (placeholders
and ICU) is its own command and is not a gate here.
"""
from __future__ import annotations

from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path

from hub.l10n import t

from . import cdn_drift, literals

SCHEMA = "gates.v1"
OK, FAILED = "ok", "failed"
DEFAULT_WORKERS = 4
# The fix action ids a document may carry; the screen maps each to one button.
ACCEPT_BASELINE = "accept_baseline"


class UnknownGate(LookupError):
    """A gate id that is not registered."""

    def __init__(self, gate: str):
        super().__init__(gate)
        self.gate = gate


@dataclass(frozen=True)
class Gate:
    """One registered gate.

    Fields:
        id: stable id, used by ``--gate`` and in the document.
        title_key, about_key: catalog keys of the short title and the one plain sentence about the gate.
        run: ``run(root, hub) -> {"status", "message", "items", "fix", "data"}``, read only.
        accept: the handler of the gate's fix action (writes), or None when its fix is a sentence.
    """

    id: str
    title_key: str
    about_key: str
    run: Callable[[Path, Path | None], dict]
    accept: Callable[[Path, Path | None], dict] | None = None


def _accept_literals(root: Path, hub: Path | None = None) -> dict:
    """Save today's literal counts as the accepted ones (the fix action of the ``literals`` gate)."""
    # *hub*: accept must count the files the check counted, with the same settings copy.
    counts = literals.accept(root, hub=hub)
    base = literals.baseline_path(root)
    try:
        shown = base.relative_to(Path(root)).as_posix()
    except ValueError:
        # The hub's folder of an old-layout project may be elsewhere; never print an absolute path as a name.
        shown = base.name
    return {"gate": literals.GATE_ID, "files": len(counts), "total": sum(counts.values()), "file": shown}


# Insertion order is the order of the document.
_REGISTRY: dict[str, Gate] = {}


def register(gate: Gate) -> None:
    """Add *gate*; a second gate with the same id is a programming error."""
    if gate.id in _REGISTRY:
        raise ValueError(f"gate {gate.id!r} is already registered")
    _REGISTRY[gate.id] = gate


register(Gate(literals.GATE_ID, "gates.title.literals", "gates.about.literals", literals.run, _accept_literals))
register(Gate(cdn_drift.GATE_ID, "gates.title.cdn_drift", "gates.about.cdn_drift", cdn_drift.run))


def gate_ids() -> list[str]:
    """Every registered id, in document order."""
    return list(_REGISTRY)


def get(gate_id: str) -> Gate:
    """The registered gate, or UnknownGate."""
    try:
        return _REGISTRY[gate_id]
    except KeyError:
        raise UnknownGate(gate_id) from None


def _relative(path: object, root: Path) -> str | None:
    """*path* as a project-relative posix path (so the screen can open it), or None when it has none."""
    if not path:
        return None
    text = str(path).replace("\\", "/")
    candidate = Path(text)
    if candidate.is_absolute():
        try:
            return candidate.resolve().relative_to(Path(root).resolve()).as_posix()
        except ValueError:
            # Outside the project: no clickable path rather than a path of this PC.
            return None
    return text


def _normalized(gate: Gate, raw: dict, root: Path) -> dict:
    """One gate's entry of the document, every field present, every failure carrying its fix."""
    status = FAILED if raw.get("status") == FAILED else OK
    items = [{**item, "path": _relative(item.get("path"), root)} for item in raw.get("items", [])]
    fix = raw.get("fix")
    # A failure without a fix would break the UI rule; the generic sentence is the floor.
    if status == FAILED and not fix:
        fix = {"kind": "text", "action": None, "label": None, "text": t("gates.fix.default")}
    return {"id": gate.id, "title": t(gate.title_key), "about": t(gate.about_key), "status": status,
            "message": raw.get("message", ""), "items": items, "fix": fix if status == FAILED else None,
            "data": raw.get("data", {}), "can_accept": gate.accept is not None}


def _run_one(gate: Gate, root: Path, hub: Path | None) -> dict:
    """Run one gate; a crash is that gate's failure, never the whole run's."""
    try:
        raw = gate.run(root, hub)
    except Exception as exc:  # noqa: BLE001 - one broken gate must not hide the verdict of the others
        raw = {"status": FAILED, "message": t("gates.crashed", detail=str(exc)), "items": [],
               "fix": {"kind": "text", "action": None, "label": None, "text": t("gates.crashed.fix")}}
    return _normalized(gate, raw, root)


def document(results: list[dict], accepted: dict | None = None) -> dict:
    """The ``gates.v1`` document of *results*."""
    failed = sum(1 for r in results if r["status"] == FAILED)
    return {"schema": SCHEMA, "status": FAILED if failed else OK,
            "summary": {"total": len(results), "ok": len(results) - failed, "failed": failed},
            "gates": results, "accepted": accepted, "refused": []}


def run_gates(root: Path, ids: list[str] | None = None, workers: int = DEFAULT_WORKERS,
              hub: Path | None = None) -> dict:
    """Run the gates *ids* (default all) on the project at *root*; raises UnknownGate for a bad id."""
    chosen = [get(i) for i in (ids or gate_ids())]
    with ThreadPoolExecutor(max_workers=max(1, workers)) as pool:
        # map keeps the registry order whatever finishes first.
        results = list(pool.map(lambda g: _run_one(g, Path(root), hub), chosen))
    return document(results)


def accept(root: Path, gate_id: str, hub: Path | None = None) -> dict:
    """Do the fix action of one gate, then run that gate again; raises UnknownGate, or LookupError when it has none."""
    gate = get(gate_id)
    if gate.accept is None:
        raise LookupError(gate_id)
    # One data folder for the write and the re-check, so both read the same settings.
    done = gate.accept(Path(root), hub)
    return document([_run_one(gate, Path(root), hub)], accepted=done)
