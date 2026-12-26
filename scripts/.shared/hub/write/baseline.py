"""Shrink-only findings baseline and the read-only catalog gate (WS09 task 5, hub plan 3.10).

The gate behind ``check --staged`` (pre-commit) and ``--fail-on new``
(publish): read the configured catalog files, run the C2 validators on every
value, and fail on any hard finding that is not in the project's baseline.
No model, no daemon, no Ollama, no write to a catalog.

``<project>/.saropa/translate/baseline.json`` lists damage that existed when
the project joined the hub. It is shrink-only (plan 3.10, Q4-Q6):

* a finding not in the baseline fails the gate, even when old ones remain;
* the baseline can only lose entries: ``shrink`` drops entries whose value
  is fixed and refuses to add any; ``init`` writes the first baseline only
  when no file exists.

An entry is (resource, key, locale, check id, value hash): a damaged value
that changes is a new value, so it is checked again.

A symbolic key that two source files of one bundle define (adapters with
``MERGED_KEYS``) always fails ``catalog_check``, with the same text or
different ones: one copy is silently overridden by merge order. It has no
value to baseline.

A key the locale file lacks is not damage (it ships as English) and has no
value to baseline. It is collected only when the caller asks (``catalog_check
--fail-on-missing``); the config's ``english_only`` patterns are skipped.

Owner overrides (``protected.jsonl`` accepted findings, plan 3.11) are not
findings for the gate: the next audit does not re-flag them.
"""
from __future__ import annotations

import json
import tempfile
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field, replace
from pathlib import Path

from hub.project_folder import project_folder
from hub.adapters import base as adapter_base
from hub.adapters import get as get_adapter
from hub.memory._common import StringId, value_hash
from hub.memory.known_bad import KnownBadStore
from hub.memory.protected import ProtectedStore
from hub.validate import HARD, Finding, validate

from .atomic import atomic_write_bytes
from .commit import ProjectRef, validate_context
import safe_read  # noqa: E402 - scripts/.shared: reads that fail naming the file and purpose

FILE_NAME = "baseline.json"
SCHEMA = "baseline.v1"
FIELDS = ("resource", "key", "locale", "check_id", "value_hash")


class BaselineError(ValueError):
    """The baseline is unreadable, or a write would add entries."""


class GateError(RuntimeError):
    """The gate cannot judge: no files, an unreadable file, a broken config (fails the commit)."""


# The severity word of a gate line: "error" fails the gate; "warning" only prints (findings surfacing item 5).
LEVEL_ERROR = "error"
LEVEL_WARNING = "warning"


def gate_line(file: str, line: int | None, text: str, level: str = LEVEL_ERROR) -> str:
    """``path:line: level: text`` (``path: level: text`` when the line is unknown), the compiler-style form.

    Why: terminals, editors and CI logs turn ``path:line:`` into a link, so a stopped commit or publish opens
    at the place. *text* is the line as it was before, kept whole after the severity word, so a reader that
    searched the old text still finds it.
    """
    where = file if line is None else f"{file}:{line}"
    return f"{where}: {level}: {text}"


@dataclass(frozen=True)
class Item:
    """One hard finding on one stored value."""

    resource: str
    key: str
    locale: str
    value: str
    finding: Finding
    # 1-based line of the key in ``resource`` (catalog-check.v1 ``line``); None when unknown.
    # Not compared: the same finding at another line is the same finding (the baseline ignores lines).
    at_line: int | None = field(default=None, compare=False)

    @property
    def entry(self) -> tuple[str, str, str, str, str]:
        """The baseline entry for this finding."""
        return (self.resource, self.key, self.locale, self.finding.check_id, value_hash(self.value))

    def line(self) -> str:
        """One report line (no absolute paths, C5 rule): ``file:line`` when the line is known."""
        where = self.resource if self.at_line is None else f"{self.resource}:{self.at_line}"
        return gate_line(self.resource, self.at_line,
                         f"{where} {self.key} [{self.locale}] {self.finding.check_id}: {self.finding.detail}")


@dataclass(frozen=True)
class Missing:
    """One key a locale file lacks and the config does not list as English-only."""

    resource: str
    key: str
    locale: str
    # Always None: a missing key is not in the file, so it has no line. Kept so every item has one.
    at_line: int | None = field(default=None, compare=False)

    def line(self) -> str:
        """One report line, in the same order as :meth:`Item.line`."""
        # No line: the key is not in the file, so the link opens the file itself.
        return gate_line(self.resource, None, f"{self.resource} {self.key} [{self.locale}] missing")


@dataclass(frozen=True)
class Duplicate:
    """One symbolic key defined in more than one source file of a bundle."""

    key: str
    paths: tuple[str, ...]
    same_text: bool
    # Line of the key in the last defining file (``paths[-1]``, the one the report line names); None when unknown.
    at_line: int | None = field(default=None, compare=False)

    def line(self) -> str:
        """One report line naming every defining file."""
        texts = "the same text" if self.same_text else "different texts"
        return gate_line(self.paths[-1], self.at_line,
                         f"{self.paths[-1]} {self.key} repeated: defined in {', '.join(self.paths)} with {texts}")


@dataclass(frozen=True)
class Orphan:
    """One key a locale file holds that no English source of the project expects."""

    resource: str
    key: str
    locale: str
    # 1-based line of the orphan key in ``resource``; None when unknown.
    at_line: int | None = field(default=None, compare=False)

    def line(self) -> str:
        """One report line, in the same order as :meth:`Item.line`."""
        return gate_line(self.resource, self.at_line, f"{self.resource} {self.key} [{self.locale}] orphan")


def baseline_path(project_root: Path) -> Path:
    """``<project>/.saropa/translate/baseline.json``."""
    return project_folder(project_root) / FILE_NAME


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
         missing: list[Missing] | None = None,
         duplicates: list[Duplicate] | None = None,
         orphans: list[Orphan] | None = None,
         before: Reader | None = None) -> list[Item]:
    """Hard findings over the project's configured catalogs.

    *reader* supplies file bytes (default: the working tree); the files are
    copied into a temporary folder so adapters read the exact bytes the
    commit will hold. *only* selects which locale refs to check. When
    *missing* is a list, every absent key not listed as ``english_only`` is
    appended to it; None (the default) ignores absent keys. When
    *duplicates* is a list, repeated symbolic keys are appended to it; with
    *only*, just those of a bundle whose English is selected. When
    *orphans* is a list, keys of the selected locale files that no English
    source has are appended to it. *before* reads the files as the last
    commit holds them: a text whose value and English are both unchanged
    from there is not judged, so a commit is stopped only for what it
    changes, never for older problems in a file it happens to touch. Raises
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
        for res in project.config.resources:
            try:
                adapter = get_adapter(res.adapter)
                refs = adapter.discover(root, res.cfg)
            except (KeyError, adapter_base.AdapterError) as exc:
                raise GateError(f"resource config: {exc}") from exc
            sources = [r for r in refs if r.is_source]
            for ref in refs:
                # Selection (staged files) and the English refs themselves are skipped.
                if ref.is_source or (only is not None and not only(ref, sources)):
                    continue
                committed = _committed(adapter, ref, sources, before, view) if before is not None else {}
                items += _scan_ref(project, res, adapter, ref, sources, read, view, protected, known_bad, missing,
                                   committed)
                checked += 1
        # Inside the view's lifetime: the sources are read through it too.
        if duplicates is not None:
            duplicates += _repeated(project, read, view, only)
        if orphans is not None:
            orphans += _orphans(project, read, view, only)
    # Plan 3.10 Q1/Q2: an empty file set is a failure, not a pass.
    if checked == 0 and only is None:
        raise GateError(f"{project.name}: no catalog file was checked")
    return items


def _orphans(project, read, view: Path, only) -> list[Orphan]:
    """Orphan keys of the selected locale files, read from the copies in *view*."""
    root = Path(project.root)
    # Every (adapter, locale ref, sources) pairing, discovered once for both passes.
    pairs: list = []
    for res in project.config.resources:
        adapter = get_adapter(res.adapter)
        refs = adapter.discover(root, res.cfg)
        sources = [r for r in refs if r.is_source]
        pairs += [(adapter, ref, sources) for ref in refs if not ref.is_source]
    # Selected locale files, keyed by path so a file shared by two resources is listed once.
    chosen = {ref.path: (adapter, ref) for adapter, ref, sources in pairs
              if only is None or only(ref, sources)}
    # Locale file path -> keys any English source expects. Unselected resources
    # count too: a key another resource's source defines is not an orphan.
    expected: dict[str, set] = {}
    for adapter, ref, sources in pairs:
        if ref.path in chosen:
            for source in sources:
                # A source of another resource may not have been copied yet.
                for rel in (ref.path, source.path):
                    data = read(rel)
                    if data is None:
                        raise GateError(f"{rel}: configured file is missing")
                    (view / rel).parent.mkdir(parents=True, exist_ok=True)
                    (view / rel).write_bytes(data)
                try:
                    entries = adapter.read(view, ref, source)
                except adapter_base.AdapterError as exc:
                    raise GateError(f"{ref.path}: {exc}") from exc
                expected.setdefault(ref.path, set()).update(adapter_base.file_key(e) for e in entries)
    out: list[Orphan] = []
    for path, (adapter, ref) in sorted(chosen.items()):
        try:
            held = adapter.ADAPTER.locale_keys(view, ref)
        except adapter_base.AdapterError as exc:
            raise GateError(f"{path}: {exc}") from exc
        stale = [key for key in held if key not in expected.get(path, set())]
        # Lines only for a file with orphans: the parse is cached, but clean files need nothing.
        lines = _key_lines(adapter, view, ref) if stale else {}
        out += [Orphan(path, key, ref.locale, lines.get(key)) for key in stale]
    return out


def _repeated(project, read, view, only) -> list[Duplicate]:
    """Repeated keys over every merged-key resource, read as the gate reads (tree or index)."""
    root = Path(project.root)
    defined: dict = {}
    # Bundles with a selected English file; unselected ones are not this commit's business.
    touched: set = set()
    # Source path -> (adapter, ref), to locate a repeated key in the file its report line names.
    located: dict = {}
    for res in project.config.resources:
        adapter = get_adapter(res.adapter)
        # Only formats whose sources share one key space can override a key.
        if not getattr(adapter, "MERGED_KEYS", False):
            continue
        try:
            sources = [r for r in adapter.discover(root, res.cfg) if r.is_source]
        except adapter_base.AdapterError as exc:
            raise GateError(f"resource config: {exc}") from exc
        bundle = res.cfg.get("pattern")
        for source in sources:
            data = read(source.path)
            if data is None:
                # Fix: with --staged, the glob sees the working tree but reads come from the
                # index, so an untracked new registry blocked every unrelated commit. It is
                # not part of this commit; a selected resource still fails in _scan_ref.
                if only is not None:
                    continue
                # Same rule as for locale files: a configured file must be there.
                raise GateError(f"{source.path}: configured file is missing")
            dest = view / source.path
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(data)
            try:
                entries = adapter.read(view, source, source)
            except adapter_base.AdapterError as exc:
                raise GateError(f"{source.path}: {exc}") from exc
            located[source.path] = (adapter, source)
            for entry in entries:
                defined.setdefault((bundle, entry.key), {})[source.path] = entry.english
            if only is None or only(source, sources):
                touched.add(bundle)
    selected = {k: v for k, v in defined.items() if k[0] in touched}
    out: list[Duplicate] = []
    # One located file per path, however many repeated keys it holds.
    lines: dict[str, dict[str, int]] = {}
    for key, paths, same in adapter_base.repeated_keys(selected):
        last = paths[-1]
        # Located while the view still holds the copy the gate read (tree or index).
        if last not in lines:
            adapter, source = located[last]
            lines[last] = _key_lines(adapter, view, source)
        out.append(Duplicate(key, tuple(paths), same, lines[last].get(key)))
    return out


def _key_lines(adapter, view: Path, ref) -> dict[str, int]:
    """``file key -> line`` of *ref* in *view*, or empty when the adapter cannot locate it.

    The verdict is already made from this file; a position it cannot give is
    an unknown line, never a reason to fail or pass the gate.
    """
    try:
        return adapter.ADAPTER.key_lines(view, ref)
    except adapter_base.AdapterError:
        return {}


def _disk(root: Path, rel: str) -> bytes | None:
    """Working-tree bytes of *rel*, or None when absent."""
    path = root / rel
    return safe_read.read_bytes(path, "baseline._disk") if path.is_file() else None


def _committed(adapter, ref, sources, before: Reader, view: Path) -> dict[tuple[str, str], tuple[str, str]]:
    """``(source path, key) -> (English, value)`` of one locale file as the last commit holds it.

    Why: the commit check judged every value of a staged file, so one new or
    corrected string was stopped by older broken texts beside it that the
    commit never touched. Anything that cannot be read from the last commit (a
    new file, no commit yet, a damaged old file) is left out, so its texts are
    judged: unsure never passes a text unseen.
    """
    # A folder of its own, so the old bytes never overwrite the staged ones the gate judges.
    old = view / ".committed"
    for rel in [ref.path] + [s.path for s in sources]:
        data = before(rel)
        if data is None:
            return {}
        dest = old / rel
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(data)
    out: dict[tuple[str, str], tuple[str, str]] = {}
    for source in sources:
        try:
            entries = adapter.read(old, ref, source)
        except adapter_base.AdapterError:
            # The last commit's file was damaged: nothing of it counts as already seen.
            return {}
        for entry in entries:
            # A key the old file lacked has no old value to compare with.
            if entry.value is not None:
                out[(source.path, entry.key)] = (entry.english, entry.value)
    return out


def _scan_ref(project, res, adapter, ref, sources, read, view, protected, known_bad,
              missing: list[Missing] | None, committed: dict | None = None) -> list[Item]:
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
    # Parallel to *out*: the locale file's key of each finding.
    file_keys: list[str] = []
    for source in sources:
        try:
            entries = adapter.read(view, ref, source)
        except adapter_base.AdapterError as exc:
            # Invariant 3: unreadable stops the gate; never "no findings".
            raise GateError(f"{ref.path}: {exc}") from exc
        for entry in entries:
            # A key missing from the locale file ships as English: not damage,
            # so it is only recorded for a caller that asked to fail on gaps.
            if entry.value is None:
                if missing is not None and not project.config.english_only_ok(res.name, entry.key, ref.locale):
                    missing.append(Missing(ref.path, entry.key, ref.locale))
                continue
            # Same text for the same English as in the last commit: this commit did not cause its problems. Also
            # skips validating it, so a commit of a few strings no longer validates a whole catalog.
            if committed and committed.get((source.path, entry.key)) == (entry.english, entry.value):
                continue
            sid = StringId(ref.path, entry.key, ref.locale)
            ctx = validate_context(project, res, entry, ref.locale, known_bad.values_for(sid))
            accepted = protected.accepted_findings(sid, entry.value)
            for f in validate(entry.english, entry.value, ctx):
                # Soft findings never block; owner-accepted ones are not re-flagged.
                if f.severity == HARD and f.check_id not in accepted:
                    out.append(Item(ref.path, entry.key, ref.locale, entry.value, f))
                    # The file's own key (a registry bundle is keyed by English), to find the line below.
                    file_keys.append(adapter_base.file_key(entry))
    # Lines only for a file with findings, located once from the bytes the gate judged (tree or index).
    if out:
        lines = _key_lines(adapter, view, ref)
        out = [replace(item, at_line=lines.get(key)) for item, key in zip(out, file_keys)]
    return out

