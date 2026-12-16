"""Keep the newest backups of each project and backup type and remove the older ones (owner ruling: default 5, minimum 1).

Every write makes a backup folder ``<backup root>/<project>/<run id>/`` (``hub.write.backup``). Without a
limit they pile up (one machine reached 808 files and 0.94 GiB). After each backup is made, ``after_backup``
keeps the newest ``keep`` backups of every backup type of that project and removes the rest; the first run of it
also clears the old ones that were already there.

A backup type is the kind of write that made the folder: ``projconf-save``, ``levels``, ``always-remove``,
``duplicate-keys``, ``issue-fix`` and so on (``backup_type`` reads it from the folder name). The limit applies per
project AND per type, so a burst of one kind (a hundred always-remove runs) can never push out the only recent
backup of another kind (a settings save). The names come from every writer found in the code: the
``file_undo.new_run_id`` and ``new_run_id`` helpers (``<type>-<UTC time>-<8 hex>``), ``levels apply``
(``levels-<action>-<12 hex>``) and ``remove_broken`` (``always-remove-<12 hex>``).

Safety rules, each enforced in code:

* Only a folder directly inside ``<backup root>/<project>`` is ever removed, and only when its name is one
  the tool itself makes (see ``backup_type``) and it holds a ``manifest.json``.
  Any other file or folder in there is left exactly as it is.
* The newest backup of each type is never removed (``keep`` is never below 1), and neither is a run named in ``protect``
  (the backups an Undo on screen still points to).
* A link is never followed or removed as a backup. Files are removed one at a time with one directory open
  at a time, so the number of open handles stays small however large a backup is.
* A file that cannot be removed (locked by another program) stays; its backup is reported as skipped with
  the path and the reason, and the next pass tries again. ``manifest.json`` goes last, so a half-removed
  backup keeps its record until the rest is gone.
"""
from __future__ import annotations

import json
import os
import re
from dataclasses import dataclass, field
from pathlib import Path

from .backup import BACKUP_FOLDER, MANIFEST, default_root, safe_name

# The shared setting (catalog row B63): ``shared.backups.keep``. Its default and its smallest value live here only.
SETTING_SECTION = "backups"
SETTING_KEY = "keep"
DEFAULT_KEEP = 5
MIN_KEEP = 1
# A ceiling so a mistyped value cannot be read as "never remove" by accident; far above any real need.
MAX_KEEP = 1000
# The values the Setup list offers (a choice never below MIN_KEEP).
KEEP_CHOICES = (1, 3, 5, 10, 20, 50)

# The names the tool gives a backup run. ``file_undo.new_run_id`` and the CLI ``new_run_id`` helpers make
# ``<type>-<YYYYMMDDTHHMMSSZ>-<8 hex>``; the type is the group. A folder named any other way is not ours to remove.
RUN_NAME = re.compile(r"^(?P<type>[A-Za-z][A-Za-z0-9._-]*?)-\d{8}T\d{6}Z-[0-9a-f]{8}$")
# The two writers that build their own run id from an action id (no time in the name): ``levels apply`` for clear
# and reject (``audit/levels.py``) and the always-remove setting (``audit/remove_broken.py``). Each is one type.
ACTION_NAMES = (
    re.compile(r"^(?P<type>levels)-(?:clear|reject)-[0-9a-f]{12}$"),
    re.compile(r"^(?P<type>always-remove)-[0-9a-f]{12}$"),
)


def backup_type(name: str) -> str | None:
    """The backup type of a folder name the tool makes (``projconf-save``, ``levels``, ...), else None.

    Why one function: both the removal gate and the per-type grouping read the name here, so a name that is
    not recognized is never grouped and never removed (a folder of somebody else's stays untouched).
    """
    for pattern in (RUN_NAME, *ACTION_NAMES):
        found = pattern.fullmatch(name)
        if found:
            return found.group("type")
    return None


@dataclass
class Pruned:
    """What one pass over one project did.

    Fields:
        project: the project's backup folder name.
        kept: run ids that stay, newest first.
        removed: run ids whose folder is gone.
        freed_bytes: bytes of the files actually removed.
        skipped: one entry per backup that could not be removed in full: ``{"run", "path", "reason"}``.
        folder: the project's backup folder (what the screen links to).
        types: per backup type, how many stay and how many go: ``{type: {"kept": n, "removed": n}}``.
    """

    project: str
    folder: Path
    kept: list[str] = field(default_factory=list)
    removed: list[str] = field(default_factory=list)
    freed_bytes: int = 0
    skipped: list[dict] = field(default_factory=list)
    types: dict[str, dict[str, int]] = field(default_factory=dict)

    def as_dict(self) -> dict:
        """JSON-ready form (``backups.v1``)."""
        return {"project": self.project, "folder": str(self.folder), "kept": list(self.kept),
                "removed": list(self.removed), "freed_bytes": self.freed_bytes, "skipped": list(self.skipped),
                "types": {name: dict(counts) for name, counts in self.types.items()}}


def clamp_keep(value: object) -> int:
    """*value* as a number of backups to keep: a whole number from ``MIN_KEEP`` up, else the default.

    Why: the setting file can hold anything a person typed; a damaged value must not remove everything
    (0 or negative) or crash the write that asked.
    """
    # bool is an int in Python; "true" must not read as 1.
    if isinstance(value, bool) or not isinstance(value, int):
        return DEFAULT_KEEP
    return max(MIN_KEEP, min(MAX_KEEP, value))


def configured_keep(hub_root: Path | str) -> int:
    """The keep count saved under *hub_root* (``shared.backups.keep``), or the default.

    Fails safe like the other shared-setting readers: a missing or damaged settings file gives the default.
    """
    # Imported here: hub.settings imports modules that import this package, so a top-level import is a cycle.
    from hub.settings import paths  # noqa: PLC0415

    try:
        data = json.loads(paths.shared_file(Path(hub_root)).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return DEFAULT_KEEP
    shared = data.get("shared") if isinstance(data, dict) else None
    section = shared.get(SETTING_SECTION) if isinstance(shared, dict) else None
    return clamp_keep(section.get(SETTING_KEY, DEFAULT_KEEP)) if isinstance(section, dict) else DEFAULT_KEEP


def _is_run_folder(child: Path) -> bool:
    """True for a real (not linked) folder with a run name the tool makes and a manifest: a backup the tool made."""
    try:
        # A link could lead anywhere; removing "through" it would delete somebody else's files.
        if child.is_symlink() or not child.is_dir():
            return False
        return backup_type(child.name) is not None and (child / MANIFEST).is_file()
    except OSError:
        return False


def _runs(project_folder: Path) -> list[tuple[str, Path]]:
    """The backups of one project, newest first: ``(run id, folder)``.

    Ordered as ``restore.list_runs`` orders them (manifest time, then id) so the "newest" kept here are the
    runs the Undo list shows first. Every type is in the one list; ``prune_project`` counts per type.
    """
    found: list[tuple[float, str, Path]] = []
    try:
        with os.scandir(project_folder) as entries:
            children = [Path(e.path) for e in entries]
    except OSError:
        return []
    for child in children:
        if _is_run_folder(child):
            try:
                found.append(((child / MANIFEST).stat().st_mtime, child.name, child))
            except OSError:
                # A manifest that vanished between the check and now: not a backup any more.
                continue
    found.sort(key=lambda item: (item[0], item[1]), reverse=True)
    return [(name, folder) for _time, name, folder in found]


def _remove_folder(folder: Path, result: Pruned) -> bool:
    """Remove one backup folder file by file; True when it is gone, False when something stayed.

    One directory is open at a time (``os.walk`` bottom-up closes each listing before the next), and the
    manifest is removed last. A file that cannot be removed is recorded in ``result.skipped`` with its path.
    """
    stuck = False
    manifest = folder / MANIFEST
    for current, _dirs, files in os.walk(folder, topdown=False, followlinks=False):
        for name in files:
            path = Path(current) / name
            # The record goes last, so an interrupted pass leaves a backup that is still listed (and retried).
            if path == manifest:
                continue
            try:
                size = path.lstat().st_size
                path.unlink()
                result.freed_bytes += size
            except FileNotFoundError:
                continue
            except OSError as exc:
                # Locked by another program or read-only: left in place, named in plain words by the screen.
                stuck = True
                result.skipped.append({"run": folder.name, "path": str(path), "reason": exc.strerror or str(exc)})
        try:
            # A directory still holding a stuck file raises here; that is already reported above.
            if Path(current) != folder:
                os.rmdir(current)
        except OSError:
            stuck = stuck or Path(current).exists()
    if stuck:
        # A folder that would not go for a reason no file explains (a link inside it) is still named, so the
        # report never says "skipped" without saying where.
        if not any(item["run"] == folder.name for item in result.skipped):
            result.skipped.append({"run": folder.name, "path": str(folder), "reason": "folder not empty"})
        return False
    try:
        size = manifest.stat().st_size if manifest.exists() else 0
        manifest.unlink(missing_ok=True)
        os.rmdir(folder)
        result.freed_bytes += size
    except OSError as exc:
        result.skipped.append({"run": folder.name, "path": str(folder), "reason": exc.strerror or str(exc)})
        return False
    return True


def prune_project(root: Path, project: str, keep: int, protect: frozenset[str] = frozenset(),
                  apply: bool = True) -> Pruned:
    """Keep the newest *keep* backups of each type of *project* (and every run in *protect*); remove the rest.

    With ``apply`` False nothing is removed: ``removed`` lists what a pass would remove and ``freed_bytes``
    stays 0 (the screen's preview and the CLI without ``--apply``).
    """
    keep = clamp_keep(keep)
    folder = Path(root) / safe_name(project, "project name")
    result = Pruned(project, folder)
    # How many runs of each type were seen so far (the list is newest first, so this is the run's rank in its type).
    seen: dict[str, int] = {}
    for run_id, run_folder in _runs(folder):
        kind = backup_type(run_id) or ""
        rank = seen[kind] = seen.get(kind, 0) + 1
        counts = result.types.setdefault(kind, {"kept": 0, "removed": 0})
        # The newest ``keep`` of each type stay (so one busy type never pushes out another's only backup); a
        # run an Undo points to stays whatever its age.
        if rank <= keep or run_id in protect:
            result.kept.append(run_id)
            counts["kept"] += 1
        elif not apply:
            result.removed.append(run_id)
            counts["removed"] += 1
        elif _remove_folder(run_folder, result):
            result.removed.append(run_id)
            counts["removed"] += 1
        else:
            # Part of it stayed: it is still a backup (its manifest is kept), so it counts as kept for now.
            result.kept.append(run_id)
            counts["kept"] += 1
    return result


def prune_all(root: Path, keep: int, protect: dict[str, frozenset[str]] | None = None,
              apply: bool = True) -> list[Pruned]:
    """Prune every project folder under *root*; the projects are the folders whose names are safe folder names."""
    results: list[Pruned] = []
    try:
        with os.scandir(root) as entries:
            names = sorted(e.name for e in entries if e.is_dir(follow_symlinks=False))
    except OSError:
        return results
    for name in names:
        try:
            safe_name(name, "project name")
        except OSError:
            # Not a folder name the tool makes for a project: left alone.
            continue
        results.append(prune_project(root, name, keep, (protect or {}).get(name, frozenset()), apply))
    return results


def after_backup(root: Path, project: str, run_id: str) -> Pruned | None:
    """Called when a backup folder is first made: prune its project (and, the first time, the old ones).

    Runs only on the tool's own backup folder (``default_root()``): a backup made under any other root (a
    test's temporary folder, a path the caller chose) is never pruned behind the caller's back. Never
    raises: a failed clean-up must not stop the write the backup protects.
    """
    try:
        base = default_root()
        if Path(root).resolve() != base.resolve():
            return None
        keep = configured_keep(base.parent)
        return prune_project(base, project, keep, frozenset({run_id}))
    except Exception:  # noqa: BLE001 - see docstring: the write must go on
        return None


__all__ = ["BACKUP_FOLDER", "DEFAULT_KEEP", "KEEP_CHOICES", "MAX_KEEP", "MIN_KEEP", "Pruned", "RUN_NAME",
           "ACTION_NAMES", "after_backup", "backup_type", "clamp_keep", "configured_keep", "prune_all", "prune_project"]
