"""The issue database: one SQLite file in the tool's data folder.

Where: ``<hub root>/issues/issues.db``, hub root as everywhere else
(``hub.settings.paths.hub_root``: ``--settings-dir``, then
``SAROPA_TRANSLATE_SETTINGS_DIR``, then ``%LOCALAPPDATA%\\saropa-translate``,
then ``~/.saropa-translate``). One database for every project; rows carry the
project's folder id (``hub.health.store.folder_id``), so a project is found
again whether or not it is registered and its name never becomes a path.

Tables:

``schema_version``
    One row, the layout version. A database without it (but with other
    tables) or with another version is refused, never guessed at.
``counters``
    The next issue number of each project. Numbers are never reused: a
    closed issue keeps its number, and a reopened one gets it back.
``issues``
    One row per (project, signature). See ``docs/contracts/issues.v1.md``.
``events``
    Append-only history of each issue (opened, closed, reopened, note).

Unlike the check's JSON caches, this is not a cache: it is the only record of
which issues the tool already raised. A damaged database is therefore an
error (:class:`IssuesStoreError`) and never reads as empty, because reading
it as empty would raise every old issue again as new. A database that does
not exist yet is empty (nothing was ever recorded).

WAL journal mode lets the screens read while a check writes; a busy timeout
covers two writers (a check and a CLI action) meeting.
"""
from __future__ import annotations

import contextlib
import json
import sqlite3
from collections.abc import Iterator
from pathlib import Path

FOLDER = "issues"
DB_NAME = "issues.db"
# Bumped when the table layout changes; an older or newer file is refused, not misread.
SCHEMA_VERSION = 1
# Waiting time (ms) for another writer before a write gives up with an error.
BUSY_MS = 5000

STATUS_OPEN, STATUS_CLOSED, STATUS_REOPENED = "open", "closed", "reopened"
STATUSES = (STATUS_OPEN, STATUS_REOPENED, STATUS_CLOSED)
# Statuses an issue is "active" in: shown as needing work.
ACTIVE = (STATUS_OPEN, STATUS_REOPENED)
SEVERITY_BROKEN, SEVERITY_WARNING = "broken", "warning"
SEVERITIES = (SEVERITY_BROKEN, SEVERITY_WARNING)
ORIGIN_AUTO, ORIGIN_MANUAL = "auto", "manual"

# Event actions (the ``action`` column of ``events``).
EVENT_OPENED, EVENT_CLOSED, EVENT_REOPENED, EVENT_NOTE = "opened", "closed", "reopened", "note"

# Columns stored as JSON text; decoded on read.
_JSON_COLUMNS = ("title_params", "samples")

_SCHEMA = (
    "CREATE TABLE schema_version (version INTEGER NOT NULL)",
    "CREATE TABLE counters (project TEXT PRIMARY KEY, next_number INTEGER NOT NULL)",
    """CREATE TABLE issues (
        id INTEGER PRIMARY KEY,
        project TEXT NOT NULL,
        number INTEGER NOT NULL,
        signature TEXT NOT NULL,
        source TEXT NOT NULL,
        rule TEXT NOT NULL,
        locale TEXT NOT NULL DEFAULT '',
        resource TEXT NOT NULL DEFAULT '',
        key TEXT NOT NULL DEFAULT '',
        title_key TEXT NOT NULL,
        title_params TEXT NOT NULL DEFAULT '{}',
        severity TEXT NOT NULL,
        status TEXT NOT NULL,
        origin TEXT NOT NULL,
        count INTEGER NOT NULL DEFAULT 0,
        samples TEXT NOT NULL DEFAULT '[]',
        opened_at TEXT NOT NULL,
        last_seen_at TEXT,
        last_checked_at TEXT,
        closed_at TEXT,
        close_reason TEXT,
        closed_by TEXT,
        note TEXT,
        watch_value TEXT,
        UNIQUE (project, number),
        UNIQUE (project, signature)
    )""",
    """CREATE TABLE events (
        id INTEGER PRIMARY KEY,
        issue_id INTEGER NOT NULL REFERENCES issues(id),
        at TEXT NOT NULL,
        action TEXT NOT NULL,
        reason TEXT,
        actor TEXT,
        detail TEXT
    )""",
    "CREATE INDEX events_issue ON events (issue_id, id)",
)


class IssuesStoreError(RuntimeError):
    """The issue database cannot be used: damaged, foreign, another layout version, or locked."""


def db_path(hub: Path) -> Path:
    """``<hub root>/issues/issues.db``."""
    return Path(hub) / FOLDER / DB_NAME


def _row(cursor: sqlite3.Cursor, values: tuple) -> dict:
    """A row as a dict with its JSON columns decoded (sqlite3 row factory)."""
    out = {col[0]: value for col, value in zip(cursor.description, values)}
    for name in _JSON_COLUMNS:
        # Only the issues table has these columns; other queries pass through.
        if name in out and isinstance(out[name], str):
            try:
                out[name] = json.loads(out[name])
            except ValueError as exc:
                # A row the tool did not write is damage, never an empty value.
                raise IssuesStoreError(f"{name} of issue {out.get('id')} is not JSON") from exc
    return out


class Store:
    """An open issue database. Use as a context manager; every method may raise IssuesStoreError."""

    def __init__(self, conn: sqlite3.Connection):
        """Wrap an open, checked connection (use :func:`open_store`)."""
        self._conn = conn

    def __enter__(self) -> Store:
        """The store itself."""
        return self

    def __exit__(self, *exc) -> None:
        """Close the connection whatever happened."""
        self.close()

    def close(self) -> None:
        """Close the connection (idempotent)."""
        with contextlib.suppress(sqlite3.Error):
            self._conn.close()

    def _run(self, sql: str, params: tuple | dict = ()) -> sqlite3.Cursor:
        """Run one statement; any SQLite failure becomes IssuesStoreError."""
        try:
            return self._conn.execute(sql, params)
        except sqlite3.Error as exc:
            # One error type for callers: the check turns it into issues_error, the CLI into exit 1.
            raise IssuesStoreError(f"{type(exc).__name__}: {exc}") from exc

    @contextlib.contextmanager
    def transaction(self) -> Iterator[None]:
        """One write transaction: all of a sync or none of it.

        BEGIN IMMEDIATE takes the write lock at the start, so two syncs of the
        same project cannot both read "next number 5" and both insert it.
        """
        self._run("BEGIN IMMEDIATE")
        try:
            yield
        except BaseException:
            # A half-done sync must not leave some issues closed and others not.
            with contextlib.suppress(sqlite3.Error):
                self._conn.execute("ROLLBACK")
            raise
        self._run("COMMIT")

    def by_signature(self, project: str, signature: str) -> dict | None:
        """The project's issue with *signature*, or None."""
        return self._run("SELECT * FROM issues WHERE project = ? AND signature = ?",
                         (project, signature)).fetchone()

    def by_number(self, project: str, number: int) -> dict | None:
        """The project's issue numbered *number*, or None."""
        return self._run("SELECT * FROM issues WHERE project = ? AND number = ?", (project, number)).fetchone()

    def issues(self, project: str) -> list[dict]:
        """Every issue of the project, by number."""
        return self._run("SELECT * FROM issues WHERE project = ? ORDER BY number", (project,)).fetchall()

    def events(self, issue_id: int) -> list[dict]:
        """The history of one issue, oldest first, each ``detail`` decoded (None when absent)."""
        rows = self._run("SELECT at, action, reason, actor, detail FROM events WHERE issue_id = ? ORDER BY id",
                         (issue_id,)).fetchall()
        for row in rows:
            # Detail is optional JSON; only text the tool wrote is expected here.
            if isinstance(row["detail"], str):
                try:
                    row["detail"] = json.loads(row["detail"])
                except ValueError as exc:
                    # A history row the tool did not write is damage, never silently dropped.
                    raise IssuesStoreError(f"event detail of issue {issue_id} is not JSON") from exc
        return rows

    def insert(self, project: str, fields: dict, *, at: str, actor: str | None = None) -> dict:
        """A new issue with the project's next number, and its ``opened`` event; returns the row.

        The counter is advanced in the same transaction as the insert (the
        caller holds one), so a number is never handed out twice and never
        reused after its issue closes.
        """
        current = self._run("SELECT next_number FROM counters WHERE project = ?", (project,)).fetchone()
        number = current["next_number"] if current else 1
        # First issue of the project: start its counter; otherwise move it on.
        if current is None:
            self._run("INSERT INTO counters (project, next_number) VALUES (?, ?)", (project, number + 1))
        else:
            self._run("UPDATE counters SET next_number = ? WHERE project = ?", (number + 1, project))
        row = {"project": project, "number": number, "opened_at": at, **fields}
        row = {k: (json.dumps(v, ensure_ascii=False) if k in _JSON_COLUMNS else v) for k, v in row.items()}
        # Column names quoted: "key" is an SQL keyword.
        names = ", ".join(f'"{k}"' for k in row)
        marks = ", ".join(f":{k}" for k in row)
        cursor = self._run(f"INSERT INTO issues ({names}) VALUES ({marks})", row)
        self.add_event(cursor.lastrowid, at=at, action=EVENT_OPENED, actor=actor)
        return self._run("SELECT * FROM issues WHERE id = ?", (cursor.lastrowid,)).fetchone()

    def update(self, issue_id: int, fields: dict) -> None:
        """Change some columns of one issue (JSON columns are encoded here)."""
        # Nothing to change: no statement at all.
        if not fields:
            return
        values = {k: (json.dumps(v, ensure_ascii=False) if k in _JSON_COLUMNS else v) for k, v in fields.items()}
        # Column names quoted: "key" is an SQL keyword.
        sets = ", ".join(f'"{k}" = :{k}' for k in values)
        self._run(f"UPDATE issues SET {sets} WHERE id = :_id", {**values, "_id": issue_id})

    def add_event(self, issue_id: int, *, at: str, action: str, reason: str | None = None,
                  actor: str | None = None, detail: dict | None = None) -> None:
        """Append one history record (events are never changed or deleted)."""
        self._run("INSERT INTO events (issue_id, at, action, reason, actor, detail) VALUES (?, ?, ?, ?, ?, ?)",
                  (issue_id, at, action, reason, actor,
                   None if detail is None else json.dumps(detail, ensure_ascii=False)))


def _check_layout(conn: sqlite3.Connection, *, create: bool) -> bool:
    """Create the tables in a new database, or prove an existing one is ours and current.

    Returns False only for an empty file opened without *create* (nothing
    recorded yet). Raises IssuesStoreError for a foreign database (tables but
    no version table), another layout version, or a file SQLite cannot read.
    """
    tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
    # A brand-new (or zero-byte) file: lay out the tables once.
    if not tables:
        # A reader leaves an empty file as it is and reports nothing recorded.
        if not create:
            return False
        conn.execute("BEGIN IMMEDIATE")
        # Fix: two first writers (a check and a CLI action) can both see "no tables" above; the second
        # one only gets the lock after the first committed, and its CREATE TABLE then failed with
        # "table already exists", an error on a healthy database. Re-read under the lock and, when
        # another writer laid the tables out meanwhile, fall through to the normal validation below.
        if not conn.execute("SELECT 1 FROM sqlite_master WHERE type = 'table' LIMIT 1").fetchone():
            for statement in _SCHEMA:
                conn.execute(statement)
            conn.execute("INSERT INTO schema_version (version) VALUES (?)", (SCHEMA_VERSION,))
            conn.execute("COMMIT")
            return True
        conn.execute("ROLLBACK")
        return _check_layout(conn, create=create)
    # Tables without our version table: some other program's database at our path.
    if "schema_version" not in tables:
        raise IssuesStoreError("not an issue database (no schema_version table)")
    rows = conn.execute("SELECT version FROM schema_version").fetchall()
    # Exactly one row with our version; anything else would be misread.
    if len(rows) != 1 or rows[0][0] != SCHEMA_VERSION:
        raise IssuesStoreError(f"issue database layout {[r[0] for r in rows]} is not {SCHEMA_VERSION}")
    return True


def open_store(hub: Path, *, create: bool = True) -> Store | None:
    """Open the database at ``<hub>/issues/issues.db``.

    With *create* False and no file yet, returns None (nothing was ever
    recorded, so a reader shows an empty list without creating a file).
    Raises IssuesStoreError when the file exists but cannot be used.
    """
    path = db_path(hub)
    # Readers must not create the database (or its folder) just by looking.
    if not create and not path.is_file():
        return None
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        # isolation_level None: transactions are explicit (Store.transaction), never implicit.
        conn = sqlite3.connect(str(path), timeout=BUSY_MS / 1000, isolation_level=None)
    except (OSError, sqlite3.Error) as exc:
        raise IssuesStoreError(f"{type(exc).__name__}: {exc}") from exc
    try:
        conn.execute(f"PRAGMA busy_timeout = {BUSY_MS}")
        # The first real read: a file that is not SQLite fails here ("file is not a database").
        conn.execute("PRAGMA journal_mode = WAL")
        conn.execute("PRAGMA foreign_keys = ON")
        # An empty file opened only to read: the same answer as no file.
        if not _check_layout(conn, create=create):
            conn.close()
            return None
        conn.row_factory = _row
    except IssuesStoreError:
        conn.close()
        raise
    except sqlite3.Error as exc:
        conn.close()
        # Damage is an error, never an empty database (see the module text).
        raise IssuesStoreError(f"{type(exc).__name__}: {exc}") from exc
    return Store(conn)
