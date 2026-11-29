"""Debounce of changing English: when a changed key may be translated (WS11 task 3, plan 6.3).

A key is eligible when all hold:

* its English (source hash) has not changed for ``quiet_minutes`` (120);
  editing a string restarts only that key's timer;
* its source file parses and has no unsaved editor buffer (the extension
  reports buffers);
* the change is committed, when ``require_committed`` is on (default);
* the repository is not mid-merge or mid-rebase, has no ``index.lock``, and
  no code generation runs;
* the owner has not marked the project "UI churning" (R6).

Eligible keys are only candidates. Whether a job the hub would queue from
them is covered by D1 is open, so this module never makes a job: the owner
queues one (``schema.new_job``) from the candidates the pages show.
"""
from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path

DEFAULT_QUIET_MINUTES = 120
# Kinds of candidate, in the plan 6.3 order: stale keys users see first,
# then missing keys, then legacy-tier upgrades.
STALE_VISIBLE = "stale_visible"
MISSING = "missing"
LEGACY_UPGRADE = "legacy_upgrade"
KINDS = (STALE_VISIBLE, MISSING, LEGACY_UPGRADE)
# Reasons a key or project is not eligible.
NOT_QUIET = "not_quiet"
UNPARSED = "source_unparsed"
UNSAVED = "unsaved_buffer"
UNCOMMITTED = "uncommitted"
CHURNING = "churning"
CODEGEN = "codegen"
# Repository states, by the git file or folder that shows them.
GIT_MARKERS = (("MERGE_HEAD", "merge"), ("rebase-merge", "rebase"), ("rebase-apply", "rebase"),
               ("index.lock", "index_lock"))


def git_dir(project_root: Path) -> Path | None:
    """The project's git folder: ``.git``, or the folder a ``.git`` file points at (worktree)."""
    dot = Path(project_root) / ".git"
    if dot.is_dir():
        return dot
    # A worktree or submodule has a .git file: "gitdir: <path>".
    if dot.is_file():
        text = dot.read_text(encoding="utf-8", errors="replace").strip()
        if text.startswith("gitdir:"):
            target = Path(text[len("gitdir:"):].strip())
            return target if target.is_absolute() else (Path(project_root) / target).resolve()
    return None


def repo_busy(project_root: Path, *, codegen_running: bool = False) -> str | None:
    """The reason the repository is not in a clean state for writes, or None (plan 6.3)."""
    if codegen_running:
        return CODEGEN
    gdir = git_dir(project_root)
    # Not a git project: no merge or rebase can be in progress.
    if gdir is None:
        return None
    for name, reason in GIT_MARKERS:
        if (gdir / name).exists():
            return reason
    return None


@dataclass(frozen=True)
class SourceState:
    """What the extension and git say about one source file.

    Fields:
        parses: the file parses with its adapter.
        unsaved: an editor holds unsaved changes to it.
        committed: the key's current English is committed.
    """

    parses: bool = True
    unsaved: bool = False
    committed: bool = True


class Debouncer:
    """Per-key quiet timers for one machine; the daemon feeds it every scan."""

    def __init__(self, quiet_minutes: float = DEFAULT_QUIET_MINUTES, require_committed: bool = True):
        """Defaults are the plan 6.3 values (user settings in task 7)."""
        self.quiet = timedelta(minutes=quiet_minutes)
        self.require_committed = require_committed
        # (project, key) -> (source hash, time it was first seen with that hash)
        self._seen: dict[tuple[str, str], tuple[str, datetime]] = {}
        self.churning: set[str] = set()

    def observe(self, project: str, key: str, source_hash: str, now: datetime) -> None:
        """Record the key's current English hash; a new hash restarts only this key's timer."""
        known = self._seen.get((project, key))
        if known is None or known[0] != source_hash:
            self._seen[(project, key)] = (source_hash, now)

    def forget(self, project: str, key: str) -> None:
        """Drop a key that was removed from the source."""
        self._seen.pop((project, key), None)

    def why_not(self, project: str, key: str, now: datetime, source: SourceState = SourceState(),
                repo_reason: str | None = None) -> str | None:
        """The first reason *key* is not eligible, or None when it is."""
        if project in self.churning:
            return CHURNING
        if repo_reason:
            return repo_reason
        if not source.parses:
            return UNPARSED
        if source.unsaved:
            return UNSAVED
        if self.require_committed and not source.committed:
            return UNCOMMITTED
        known = self._seen.get((project, key))
        # A key never observed has no quiet time yet.
        if known is None or now - known[1] < self.quiet:
            return NOT_QUIET
        return None

    def quiet_since(self, project: str, key: str) -> datetime | None:
        """When the key's current English was first seen, or None."""
        known = self._seen.get((project, key))
        return known[1] if known else None


@dataclass(frozen=True)
class Candidate:
    """One eligible key for one locale.

    Fields:
        project, locale, key: which string.
        kind: one of ``KINDS``.
        chars: English length (smaller jobs first).
    """

    project: str
    locale: str
    key: str
    kind: str
    chars: int = 0


def order_candidates(cands: Iterable[Candidate]) -> list[list[Candidate]]:
    """Group per (project, locale) and order them as plan 6.3 says.

    Groups are ordered by their most urgent kind, then smaller groups first
    (fewer strings, then fewer characters); inside a group, by kind, then key.
    """
    groups: dict[tuple[str, str], list[Candidate]] = {}
    for cand in cands:
        groups.setdefault((cand.project, cand.locale), []).append(cand)
    rank = {kind: i for i, kind in enumerate(KINDS)}
    out = []
    for (project, locale), members in groups.items():
        members.sort(key=lambda c: (rank[c.kind], c.key))
        out.append(((rank[members[0].kind], len(members), sum(c.chars for c in members), project, locale), members))
    out.sort(key=lambda pair: pair[0])
    return [members for _, members in out]
