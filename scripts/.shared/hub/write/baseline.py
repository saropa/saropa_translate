"""Shrink-only findings baseline and the read-only catalog gate (WS09 task 5, hub plan 3.10).

The gate behind ``check --staged`` (pre-commit) and ``--fail-on new``
(publish): read the configured catalog files, run the C2 validators on every
value, and fail on any hard finding that is not in the project's baseline.
No model, no daemon, no Ollama, no write to a catalog.

``<project>/.saropa-translate/baseline.json`` lists damage that existed when
the project joined the hub. It is shrink-only (plan 3.10, Q4-Q6):

* a finding not in the baseline fails the gate, even when old ones remain;
* the baseline can only lose entries: ``shrink`` drops entries whose value
  is fixed and refuses to add any; ``init`` writes the first baseline only
  when no file exists.

An entry is (resource, key, locale, check id, value hash): a damaged value
that changes is a new value, so it is checked again.

Owner overrides (``protected.jsonl`` accepted findings, plan 3.11) are not
findings for the gate: the next audit does not re-flag them.
"""
from __future__ import annotations

import fnmatch
import json
import tempfile
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from pathlib import Path

from hub.adapters import base as adapter_base
from hub.adapters import get as get_adapter
from hub.memory._common import STATE_FOLDER, StringId, value_hash
from hub.memory.known_bad import KnownBadStore
from hub.memory.protected import ProtectedStore
from hub.validate import HARD, Finding, ValidateContext, validate

from .atomic import atomic_write_bytes
from .commit import ProjectRef

FILE_NAME = "baseline.json"
SCHEMA = "baseline.v1"
FIELDS = ("resource", "key", "locale", "check_id", "value_hash")


class BaselineError(ValueError):
    """The baseline is unreadable, or a write would add entries."""


class GateError(RuntimeError):
    """The gate cannot judge: no files, an unreadable file, a broken config (fails the commit)."""


@dataclass(frozen=True)
class Item:
    """One hard finding on one stored value."""

    resource: str
    key: str
    locale: str
    value: str
    finding: Finding

    @property
    def entry(self) -> tuple[str, str, str, str, str]:
        """The baseline entry for this finding."""
        return (self.resource, self.key, self.locale, self.finding.check_id, value_hash(self.value))

    def line(self) -> str:
        """One report line (no absolute paths, C5 rule)."""
        return f"{self.resource} {self.key} [{self.locale}] {self.finding.check_id}: {self.finding.detail}"


def baseline_path(project_root: Path) -> Path:
    """``<project>/.saropa-translate/baseline.json``."""
    return Path(project_root) / STATE_FOLDER / FILE_NAME


def load(path: Path) -> frozenset[tuple]:
    """Baseline entries; empty only when the file does not exist; BaselineError when damaged."""
    path = Path(path)
    # A project without a baseline has no accepted legacy damage.
    if not path.exists():
        return frozenset()
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        # Invariant 3: an unreadable baseline must not pass as empty or full.
        raise BaselineError(f"{path}: unreadable: {exc}") from exc
    if not isinstance(data, dict) or data.get("schema") != SCHEMA or not isinstance(data.get("entries"), list):
        raise BaselineError(f"{path}: not a {SCHEMA} file")
    out = set()
    for number, ent in enumerate(data["entries"], start=1):
        # Every field is needed to match a finding; a partial entry is damage.
        if not isinstance(ent, dict) or any(not isinstance(ent.get(f), str) for f in FIELDS):
            raise BaselineError(f"{path}: entry {number} is incomplete")
        out.add(tuple(ent[f] for f in FIELDS))
    return frozenset(out)


def _dump(path: Path, entries: Iterable[tuple]) -> None:
    """Write entries sorted, one per line, atomically (stable diffs)."""
    rows = [dict(zip(FIELDS, e)) for e in sorted(entries)]
    body = ",\n".join("    " + json.dumps(r, ensure_ascii=False, sort_keys=True) for r in rows)
    text = '{\n  "schema": "' + SCHEMA + '",\n  "entries": [\n' + body + ("\n" if rows else "") + "  ]\n}\n"
    path.parent.mkdir(parents=True, exist_ok=True)
    atomic_write_bytes(path, text.encode("utf-8"))


def init(path: Path, items: Iterable[Item]) -> int:
    """Write the first baseline from *items*; refuses when a baseline exists (shrink-only)."""
    path = Path(path)
    # Re-initializing would let new damage into the baseline.
    if path.exists():
        raise BaselineError(f"{path} exists; a baseline can only shrink")
    entries = {i.entry for i in items}
    _dump(path, entries)
    return len(entries)


def shrink(path: Path, items: Iterable[Item]) -> int:
    """Drop entries no longer found; never add one. Returns the number dropped."""
    path = Path(path)
    old = load(path)
    current = {i.entry for i in items}
    kept = old & current
    # Nothing fixed: leave the file as it is (no rewrite, no diff).
    if kept == old:
        return 0
    write(path, kept, old)
    return len(old) - len(kept)


def write(path: Path, entries: Iterable[tuple], previous: frozenset[tuple]) -> None:
    """Write *entries*; BaselineError when any is not in *previous* (the shrink-only rule)."""
    entries = set(entries)
    added = entries - set(previous)
    # The rule itself: the baseline file can only lose entries.
    if added:
        raise BaselineError(f"refused: {len(added)} new baseline entries; the baseline can only shrink")
    _dump(Path(path), entries)


def new_items(items: Iterable[Item], baseline: frozenset[tuple]) -> list[Item]:
    """Findings not covered by *baseline* (what ``--fail-on new`` fails on)."""
    return [i for i in items if i.entry not in baseline]


# Reads one project-relative path from wherever the gate looks (working
# tree or git index); returns None when the path does not exist there.
Reader = Callable[[str], "bytes | None"]


def scan(project: ProjectRef, *, reader: Reader | None = None,
         only: Callable[[adapter_base.ResourceRef, list[adapter_base.ResourceRef]], bool] | None = None,
         ) -> list[Item]:
    """Hard findings over the project's configured catalogs.

    *reader* supplies file bytes (default: the working tree); the files are
    copied into a temporary folder so adapters read the exact bytes the
    commit will hold. *only* selects which locale refs to check. Raises
    GateError when no file was checked or a file is unreadable.
    """
    root = Path(project.root)
    read = reader or (lambda rel: _disk(root, rel))
    protected = ProtectedStore.for_project(root)
    known_bad = KnownBadStore.for_project(root)
    items: list[Item] = []
    checked = 0
    with tempfile.TemporaryDirectory(prefix="saropa-translate-check-") as tmp:
        view = Path(tmp)
        for cfg in project.resources:
            try:
                adapter = get_adapter(cfg.get("adapter", ""))
                refs = adapter.discover(root, cfg)
            except (KeyError, adapter_base.AdapterError) as exc:
                raise GateError(f"resource config: {exc}") from exc
            sources = [r for r in refs if r.is_source]
            for ref in refs:
                # Selection (staged files) and the English refs themselves are skipped.
                if ref.is_source or (only is not None and not only(ref, sources)):
                    continue
                items += _scan_ref(project, adapter, ref, sources, read, view, protected, known_bad)
                checked += 1
    # Plan 3.10 Q1/Q2: an empty file set is a failure, not a pass.
    if checked == 0 and only is None:
        raise GateError(f"{project.name}: no catalog file was checked")
    return items


def _disk(root: Path, rel: str) -> bytes | None:
    """Working-tree bytes of *rel*, or None when absent."""
    path = root / rel
    return path.read_bytes() if path.is_file() else None


def _scan_ref(project, adapter, ref, sources, read, view, protected, known_bad) -> list[Item]:
    """Hard findings of one locale file, read through the temporary view."""
    for rel in [ref.path] + [s.path for s in sources]:
        data = read(rel)
        # A configured file missing from the commit is a gap the gate reports.
        if data is None:
            raise GateError(f"{rel}: configured file is missing")
        dest = view / rel
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(data)
    out: list[Item] = []
    for source in sources:
        try:
            entries = adapter.read(view, ref, source)
        except adapter_base.AdapterError as exc:
            # Invariant 3: unreadable stops the gate; never "no findings".
            raise GateError(f"{ref.path}: {exc}") from exc
        for entry in entries:
            # A key missing from the locale file ships as English: not damage.
            if entry.value is None:
                continue
            sid = StringId(ref.path, entry.key, ref.locale)
            ctx = ValidateContext(
                locale=ref.locale, profile=entry.profile, dnt_terms=project.dnt_terms,
                parity_exception=_exception(project, entry.key), known_bad_values=known_bad.values_for(sid))
            accepted = protected.accepted_findings(sid, entry.value)
            for f in validate(entry.english, entry.value, ctx):
                # Soft findings never block; owner-accepted ones are not re-flagged.
                if f.severity == HARD and f.check_id not in accepted:
                    out.append(Item(ref.path, entry.key, ref.locale, entry.value, f))
    return out


def _exception(project: ProjectRef, key: str) -> bool:
    """True when *key* matches an approved parity exception."""
    return any(fnmatch.fnmatchcase(key, p) for p in project.parity_exceptions)
