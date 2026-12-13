"""The holding database: every engine answer lands here before anything is written (plans/history/2026.12/2026.12.13/staged_translation_cpu_audit.md).

One SQLite file per project in the tool's data folder,
``<hub_root>/holding/<project>.sqlite3``: never inside a project (a binary file
in a project's git tree is wrong) and never in ``.cache/``. A row is one
answer of one text. ``hub.translate.holding`` audits it and writes it into the
project through ``commit_value``; this module only stores rows. It never
imports the catalog adapters (hub source scan, plan 3.9).

States: ``pending`` (just arrived) -> ``passed`` (audit) -> ``migrated``
(written). ``held`` (audit failed; has a ``way_out``), ``refused`` (the write
path said no), ``stale`` (the English or the text on disk changed) and
``superseded`` (a newer answer for the same text).

Failures are loud: unlike the validator memo this is not a cache, so every
open, read or write error raises ``HoldingError`` naming the file, and no
caller writes around it.
"""
from __future__ import annotations

import contextlib
import json
import os
import sqlite3
from collections.abc import Iterator, Sequence
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path

from hub.memory._common import utc_now, value_hash
from hub.write.backup import BackupError, safe_name

# Under the tool's data folder: one database per project.
FOLDER = "holding"
SUFFIX = ".sqlite3"
# PRAGMA user_version of the schema below; a newer file was made by a newer build and is never guessed at.
VERSION = 1
# How long a writer waits for another process's transaction before failing.
BUSY_SECONDS = 10.0
# Finished rows older than this are deleted when a run opens the store; held rows stay.
KEEP_DAYS = 30

PENDING, PASSED, HELD, MIGRATED, REFUSED, STALE, SUPERSEDED = (
    "pending", "passed", "held", "migrated", "refused", "stale", "superseded")
STATES: tuple[str, ...] = (PENDING, PASSED, HELD, MIGRATED, REFUSED, STALE, SUPERSEDED)
# Rows still waiting for the write.
WAITING: tuple[str, ...] = (PENDING, PASSED)
# Rows a newer answer for the same text replaces.
OPEN: tuple[str, ...] = (PENDING, PASSED, HELD)
# Rows nothing will happen to any more; pruned by age.
FINAL: tuple[str, ...] = (MIGRATED, REFUSED, STALE, SUPERSEDED)
# way_out of a held row: ask again, take the repaired text, or a person decides.
RETRY, REPAIR, REVIEW = "retry", "repair", "review"

_SCHEMA = (
    """CREATE TABLE IF NOT EXISTS answer (
  id              INTEGER PRIMARY KEY,
  run_id          TEXT NOT NULL,
  writer          TEXT NOT NULL,
  owner_pid       INTEGER NOT NULL,
  owner_start     TEXT,
  resource        TEXT NOT NULL,
  resource_name   TEXT NOT NULL,
  key             TEXT NOT NULL,
  locale          TEXT NOT NULL,
  english         TEXT NOT NULL,
  english_hash    TEXT NOT NULL,
  previous        TEXT,
  value           TEXT,
  commit_extra    TEXT NOT NULL DEFAULT '{}',
  provenance      TEXT NOT NULL,
  model           TEXT NOT NULL,
  model_digest    TEXT,
  prompt_version  TEXT NOT NULL,
  attempts        INTEGER NOT NULL,
  state           TEXT NOT NULL CHECK (state IN
                  ('pending','passed','held','migrated','refused','stale','superseded')),
  validator_version TEXT,
  hard            TEXT NOT NULL DEFAULT '[]',
  soft            TEXT NOT NULL DEFAULT '[]',
  reason          TEXT,
  way_out         TEXT CHECK (way_out IN ('retry','repair','review')),
  suggestion      TEXT,
  created_at      TEXT NOT NULL,
  audited_at      TEXT,
  migrated_at     TEXT
)""",
    "CREATE INDEX IF NOT EXISTS answer_string ON answer(resource, key, locale)",
    "CREATE INDEX IF NOT EXISTS answer_state ON answer(state)",
)


class HoldingError(RuntimeError):
    """The holding database cannot be opened, read or written.

    Fields:
        path: the database file, so every screen can link it.
        detail: the underlying error in its own words.
    """

    def __init__(self, path: Path, detail: str) -> None:
        """Name the file and the cause."""
        super().__init__(f"{path}: {detail}")
        self.path = Path(path)
        self.detail = detail


@dataclass(frozen=True)
class StagedAnswer:
    """One engine answer about to be stored.

    *value* is the text to write (after the post-edit); None only for a park
    with no answer. *previous* is the text on disk when the answer was asked
    for, which the write is pinned to. *commit_extra* holds the extra
    ``commit_value`` keywords and *provenance* the fields of its ``Provenance``.
    """

    run_id: str
    writer: str
    resource: str
    resource_name: str
    key: str
    locale: str
    english: str
    previous: str | None
    value: str | None
    provenance: dict
    model: str
    prompt_version: str
    attempts: int = 1
    model_digest: str | None = None
    commit_extra: dict = field(default_factory=dict)
    state: str = PENDING


@dataclass(frozen=True)
class Row:
    """One stored row, with its JSON columns decoded."""

    id: int
    run_id: str
    writer: str
    owner_pid: int
    owner_start: str | None
    resource: str
    resource_name: str
    key: str
    locale: str
    english: str
    english_hash: str
    previous: str | None
    value: str | None
    commit_extra: dict
    provenance: dict
    model: str
    model_digest: str | None
    prompt_version: str
    attempts: int
    state: str
    validator_version: str | None
    hard: list
    soft: list
    reason: str | None
    way_out: str | None
    suggestion: str | None
    created_at: str
    audited_at: str | None
    migrated_at: str | None


_JSON_COLUMNS = ("commit_extra", "provenance", "hard", "soft")


def path_for(hub_root: Path, project: str) -> Path:
    """``<hub_root>/holding/<project>.sqlite3``; HoldingError when the name cannot be a file name."""
    folder = Path(hub_root) / FOLDER
    try:
        return folder / (safe_name(project, "project name") + SUFFIX)
    except BackupError as exc:
        raise HoldingError(folder, str(exc)) from exc


def _start_time(pid: int) -> str | None:
    """The start time of process *pid*, or None when it is gone (``daemon.locks``)."""
    from daemon.locks import process_start_time  # noqa: PLC0415 - the one reading of "is that process alive"

    return process_start_time(pid)


class HoldingStore:
    """The holding database of one project. Each call opens its own connection, so no handle stays on the file."""

    def __init__(self, path: Path) -> None:
        """Name the file; nothing is read or created yet (``open`` does that)."""
        self.path = Path(path)

    @classmethod
    def at(cls, hub_root: Path, project: str) -> HoldingStore:
        """The store of *project* without touching the file (for ``set_aside`` of a damaged one)."""
        return cls(path_for(hub_root, project))

    @classmethod
    def open(cls, hub_root: Path, project: str) -> HoldingStore:
        """The store of *project*, created when missing and proven readable; HoldingError otherwise."""
        store = cls.at(hub_root, project)
        try:
            store.path.parent.mkdir(parents=True, exist_ok=True)
        except OSError as exc:
            raise HoldingError(store.path, str(exc)) from exc
        with store._connect():
            pass
        return store

    @contextlib.contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        """One transaction on the database: committed on success, rolled back and re-raised as HoldingError."""
        connection = None
        try:
            # The folder is made here, so a store taken with ``at`` (no file yet) is created by its first use.
            self.path.parent.mkdir(parents=True, exist_ok=True)
            connection = sqlite3.connect(self.path, timeout=BUSY_SECONDS)
            connection.row_factory = sqlite3.Row
            version = connection.execute("PRAGMA user_version").fetchone()[0]
            # A newer build's file may mean something else by the same columns.
            if version > VERSION:
                raise HoldingError(self.path, f"made by a newer version of the tool (database version {version})")
            # A new file: create the tables once and stamp the version.
            if version < VERSION:
                connection.execute("PRAGMA journal_mode=WAL")
                with connection:
                    for statement in _SCHEMA:
                        connection.execute(statement)
                    connection.execute(f"PRAGMA user_version = {VERSION}")
            with connection:
                yield connection
        except (sqlite3.Error, OSError) as exc:
            raise HoldingError(self.path, str(exc)) from exc
        finally:
            if connection is not None:
                connection.close()

    def stage(self, rows: Sequence[StagedAnswer]) -> list[int]:
        """Store *rows* in one transaction and return their ids; older open rows of each text become superseded."""
        ids: list[int] = []
        pid = os.getpid()
        started = _start_time(pid)
        with self._connect() as db:
            for row in rows:
                # Only the newest answer of a text may ever be written.
                db.execute(f"UPDATE answer SET state = ? WHERE resource = ? AND key = ? AND locale = ? "
                           f"AND state IN ({_marks(OPEN)})", (SUPERSEDED, row.resource, row.key, row.locale, *OPEN))
                values = {
                    "run_id": row.run_id, "writer": row.writer, "owner_pid": pid, "owner_start": started,
                    "resource": row.resource, "resource_name": row.resource_name, "key": row.key,
                    "locale": row.locale, "english": row.english, "english_hash": value_hash(row.english),
                    "previous": row.previous, "value": row.value,
                    "commit_extra": json.dumps(row.commit_extra, ensure_ascii=False),
                    "provenance": json.dumps(row.provenance, ensure_ascii=False), "model": row.model,
                    "model_digest": row.model_digest, "prompt_version": row.prompt_version,
                    "attempts": row.attempts, "state": row.state, "created_at": utc_now(),
                }
                cursor = db.execute(f"INSERT INTO answer ({', '.join(values)}) VALUES ({_marks(values)})",
                                    tuple(values.values()))
                ids.append(cursor.lastrowid)
        return ids

    def _rows(self, where: str, args: Sequence = ()) -> list[Row]:
        """Rows matching *where*, oldest first."""
        with self._connect() as db:
            found = db.execute(f"SELECT * FROM answer WHERE {where} ORDER BY id", tuple(args)).fetchall()
        out = []
        for record in found:
            data = dict(record)
            try:
                for column in _JSON_COLUMNS:
                    data[column] = json.loads(data[column])
            except (TypeError, ValueError) as exc:
                # A row that cannot be read means the file is damaged, not that the answer is empty.
                raise HoldingError(self.path, f"row {data.get('id')} is not readable: {exc}") from exc
            out.append(Row(**data))
        return out

    def get(self, row_id: int) -> Row | None:
        """The row *row_id*, or None."""
        found = self._rows("id = ?", (row_id,))
        return found[0] if found else None

    def pending(self, mine_only: bool) -> list[Row]:
        """Rows waiting for the write: this process's own; with *mine_only* False also those of dead processes.

        Rows of another process that is still running are never returned: that
        process is about to write them itself.
        """
        pid = os.getpid()
        mine = _start_time(pid)
        alive: dict[int, str | None] = {pid: mine}
        out = []
        for row in self._rows(f"state IN ({_marks(WAITING)})", WAITING):
            if row.owner_pid == pid and row.owner_start == mine:
                out.append(row)
                continue
            if mine_only:
                continue
            if row.owner_pid not in alive:
                alive[row.owner_pid] = _start_time(row.owner_pid)
            # Gone, or the number now belongs to a program started later.
            if alive[row.owner_pid] is None or alive[row.owner_pid] != row.owner_start:
                out.append(row)
        return out

    def held(self, validator_older_than: str | None = None) -> list[Row]:
        """Held rows; with *validator_older_than*, only those judged by an older validator version."""
        rows = self._rows("state = ?", (HELD,))
        if validator_older_than is None:
            return rows
        limit = int(validator_older_than)
        return [r for r in rows if int(r.validator_version or 0) < limit]

    def _update(self, row_id: int, values: dict) -> None:
        """Set columns of one row."""
        with self._connect() as db:
            db.execute(f"UPDATE answer SET {', '.join(f'{k} = ?' for k in values)} WHERE id = ?",
                       (*values.values(), row_id))

    def set_verdict(self, row_id: int, state: str, validator_version: str, hard: Sequence[dict],
                    soft: Sequence[dict], reason: str | None = None, way_out: str | None = None,
                    suggestion: str | None = None) -> None:
        """Record what the audit found (``passed`` or ``held``), every finding included."""
        self._update(row_id, {"state": state, "validator_version": validator_version,
                              "hard": json.dumps(list(hard), ensure_ascii=False),
                              "soft": json.dumps(list(soft), ensure_ascii=False), "reason": reason,
                              "way_out": way_out, "suggestion": suggestion, "audited_at": utc_now()})

    def set_migrated(self, row_id: int) -> None:
        """The answer is in the project's file."""
        self._update(row_id, {"state": MIGRATED, "reason": None, "way_out": None, "migrated_at": utc_now()})

    def set_refused(self, row_id: int, reasons: Sequence[str]) -> None:
        """The write path refused it (protected, approved, blocked, missing file)."""
        self._update(row_id, {"state": REFUSED, "reason": ", ".join(reasons), "way_out": None,
                              "audited_at": utc_now()})

    def set_stale(self, row_id: int, reason: str) -> None:
        """The English or the text on disk changed, so the answer is about an old text."""
        self._update(row_id, {"state": STALE, "reason": reason, "way_out": None, "audited_at": utc_now()})

    def counts(self) -> dict[str, int]:
        """Rows per state, every state listed."""
        out = dict.fromkeys(STATES, 0)
        with self._connect() as db:
            for state, count in db.execute("SELECT state, COUNT(*) FROM answer GROUP BY state"):
                out[state] = count
        return out

    def prune(self, keep_days: int = KEEP_DAYS) -> int:
        """Delete finished rows older than *keep_days*; held and waiting rows always stay."""
        # Same format as utc_now, so the text comparison orders by time.
        limit = (datetime.now(timezone.utc) - timedelta(days=keep_days)).strftime("%Y-%m-%dT%H:%M:%S.%fZ")
        with self._connect() as db:
            cursor = db.execute(f"DELETE FROM answer WHERE state IN ({_marks(FINAL)}) AND created_at < ?",
                                (*FINAL, limit))
            return cursor.rowcount

    def set_aside(self) -> Path:
        """Rename a damaged database out of the way (never delete it); the next ``open`` starts a new one.

        Nothing held is lost from the screens: every held answer is also in the
        project's ``parked.jsonl``. Returns the new name of the old file.
        """
        stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
        target = self.path.with_name(f"{self.path.stem}.damaged-{stamp}{SUFFIX}")
        try:
            os.rename(self.path, target)
            # The write-ahead files belong to the old database; left behind, they would be read into the new one.
            for extra in ("-wal", "-shm"):
                side = self.path.with_name(self.path.name + extra)
                if side.exists():
                    os.rename(side, target.with_name(target.name + extra))
        except OSError as exc:
            raise HoldingError(self.path, str(exc)) from exc
        return target


def _marks(items) -> str:
    """One "?" per item, for an SQL list."""
    return ", ".join("?" for _ in items)
