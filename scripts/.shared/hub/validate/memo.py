"""A kept record of validator findings, so read-only checks stop judging every stored text again on each run.

Fix (owner report 2026-12-08, contacts): Run > Review sat on its spinner for ten minutes and more. Three of
its six read-only commands (``redo attention``, ``levels list``, ``levels preview``) each ran every
validator over every stored text of the project: about 470,000 values in contacts, about three minutes
per command alone and far longer beside the other checks. Nothing had changed in those texts, so the
same answers were worked out again on every check.

``validate`` is pure (its docstring: no state, no I/O beyond one phrase table), so its hard findings
depend only on the English, the value, the context and the validator code itself. This module keeps
them in one SQLite file in the tool's cache folder, keyed by a hash of exactly those inputs. The code
is part of the key: a fingerprint of every file the validators read (their modules, the span parser,
the locale helpers, the invented-phrase table) and the Python version. Any change to those empties
the record, so an answer of older code is never served.

Two records share the file, one table each. ``hard`` keeps hard findings only, for ``audit.levels``. ``full`` keeps
every finding, for the catalog read behind the project check, the failed-translations report, the handover plan and
the other commands of ``health.catalogs``. Fix (owner report 2026-12-23, contacts): those validated every text from
nothing, which took longer than the 10-minute check limit, and a stopped run kept nothing, so every later run started
cold again and no check ever finished. Answers are now written as they are worked out, so a stopped run's work counts.

A record that
cannot be opened, read or written is switched off for the rest of the process and the validators run
as before: the memo may make a check faster, never wrong and never failed.
"""
from __future__ import annotations

import atexit
import hashlib
import functools
import json
import os
import sqlite3
import sys
import time
import unicodedata
from pathlib import Path

from hub.spans import brand_list

from .findings import HARD, Finding, ValidateContext
import safe_read  # noqa: E402 - scripts/.shared: reads that fail naming the file and purpose

# The record's file name inside the cache folder (git-ignored with the rest of that folder). The shared
# record adds its fingerprint to the stem (``_cache_path``); this plain name is the one of releases before.
FILE_NAME = "validate_memo.sqlite3"
_STEM, _SUFFIX = "validate_memo", ".sqlite3"
# A record of another fingerprint unopened this long is removed: its code or its Python is no longer used.
KEEP_DAYS = 7
# Past this size the record is emptied and grows again: old values of edited texts would otherwise
# pile up for ever. Far above one large project's need (contacts: well under 50 MB).
MAX_BYTES = 512 * 1024 * 1024
# How many new answers wait in memory before they are written in one transaction.
FLUSH_EVERY = 20_000
# Waiting answers are also written after this long, so a run stopped at a time limit loses only a few seconds of work.
FLUSH_SECONDS = 5.0
# Memory SQLite may hold the record's pages in while writing (the whole record of a large project fits).
PAGE_CACHE_KB = 64 * 1024
# How long a context's key part is trusted before the brand lists are asked again, for a change made by another
# process (one made in this process is seen at once, through brand_list.generation).
CONTEXT_TTL = 1.0
# How long a writer waits for another process holding the file (the review and project checks
# can run side by side); past it this process goes on without the record.
BUSY_TIMEOUT_S = 10

_HUB = Path(__file__).resolve().parents[1]


def _fingerprint_files() -> list[Path]:
    """Every file whose content can change a validator's answer, in a fixed order."""
    files = sorted((_HUB / "validate").glob("*.py")) + sorted((_HUB / "spans").glob("*.py"))
    # Locale helpers decide script and plural rules; the phrase table is the one data file validate reads.
    files += [_HUB / "locale_tags.py", _HUB.parent / "i18n" / "invented_phrases.json"]
    return files


def _interpreter() -> bytes:
    """What of the running Python can change a validator's answer: its language version and Unicode tables.

    Fix (owner report 2026-12-10, Review still minutes on contacts): the whole ``sys.version`` was hashed. It
    names the build too ("free-threading build", compiler, build date), and on the owner's machine the
    extension's ``py -3`` starts 3.14t while a terminal's ``python`` starts 3.14 of the same release. Each one
    found the other's stamp and emptied the record, so after any command of the other Python every check
    filled it again at the old speed. The build flags change no regex, string or Unicode result.
    """
    v = sys.version_info
    return f"{sys.implementation.name} {v.major}.{v.minor}.{v.micro} unicode {unicodedata.unidata_version}".encode()


@functools.cache
def fingerprint() -> str:
    """A hash of the validator code, its data and the Python version; a changed one empties the record.

    Worked out once per process: the record's file name and its stamp both use it, and the files it reads
    do not change under a running command.
    """
    digest = hashlib.sha256(_interpreter())
    for path in _fingerprint_files():
        digest.update(path.name.encode())
        try:
            digest.update(path.read_bytes())
        except OSError:
            # A missing file still changes the hash (its name is in it, its bytes are not).
            digest.update(b"\0missing")
    return digest.hexdigest()


def _context_part(ctx: ValidateContext) -> bytes:
    """The context's share of a key: every field of *ctx*, as JSON so the parts stay apart."""
    parts = [ctx.locale, ctx.profile, list(ctx.dnt_terms), ctx.parity_exception, sorted(ctx.known_bad_values)]
    # A change of the tool-wide brand list changes the findings, so it changes the key; while the list equals the
    # shipped one nothing is added and every stored key stays valid.
    hub_list = brand_list.fingerprint(project=ctx.project)
    if hub_list:
        parts.append(hub_list)
    # Fix: the leftover-English and wrong-script checks also read the kept scope (Python, Qwen, ...); an edit of
    # it (a tool-wide term added) changes their findings, so it changes the key as well. Empty while shipped.
    kept_list = brand_list.fingerprint(brand_list.SCOPE_KEPT, project=ctx.project)
    if kept_list:
        parts.append("kept:" + kept_list)
    return json.dumps(parts, ensure_ascii=False).encode("utf-8")


def _key(english: str, value: str, context_part: bytes) -> bytes:
    """The record key: the context part, then the English with its length, then the value, hashed to 16 bytes.

    The English length keeps "ab"+"c" and "a"+"bc" apart; the value is the rest. Cheaper than JSON per text,
    which was a tenth of a warm run on contacts.
    """
    digest = hashlib.blake2b(context_part, digest_size=16)
    digest.update(b"|%d|" % len(english))
    digest.update(english.encode("utf-8", "surrogatepass"))
    digest.update(value.encode("utf-8", "surrogatepass"))
    return digest.digest()


def _encode(found: list[Finding]) -> str:
    """Findings as compact JSON, in the validators' order; severity is kept because the full record holds both."""
    return json.dumps([[f.check_id, f.severity, f.detail, f.span_kind, f.expected, f.actual, list(f.branch)]
                       for f in found], ensure_ascii=False, separators=(",", ":"))


# The answer of nearly every text: no hard finding. Kept as one shared string and skipped when decoding.
_NONE = "[]"


def _decode(text: str) -> list[Finding]:
    """The findings of one kept answer, rebuilt as the validators made them."""
    # Most texts have none: no JSON parse for them.
    if text == _NONE:
        return []
    return [Finding(cid, severity, detail, kind, expected, actual, tuple(branch))
            for cid, severity, detail, kind, expected, actual, branch in safe_read.loads(text, "memo._decode")]


class HardMemo:
    """Findings of ``validate``, kept in a SQLite file; ``hard`` answers from it or works them out.

    Never raises for the record itself: any SQLite or file error switches it off and every later call
    runs the validators directly.
    """

    # The table this record reads and writes; FullMemo keeps every finding in its own.
    TABLE = "hard"

    def __init__(self, path: Path | None, validate_fn):
        """Open (or start) the record at *path*; None runs without one. *validate_fn* is ``validate``."""
        self._validate = validate_fn
        # When the waiting answers were last written; see FLUSH_SECONDS.
        self._flushed = time.monotonic()
        self._db: sqlite3.Connection | None = None
        self._pending: list[tuple[bytes, str]] = []
        # Every kept answer, read in one query at open: a query per text cost a third of a warm run on contacts.
        self._known: dict[bytes, str] = {}
        # The context part of the key, worked out once per context (a project has a few dozen of them).
        self._contexts: dict[ValidateContext, bytes] = {}
        # When and at which brand-list generation those parts were worked out.
        self._contexts_seen = (brand_list.generation, time.monotonic())
        # Counts for the tests and for a slow-check log line: answers read back and worked out.
        self.hits = 0
        self.misses = 0
        if path is not None:
            self._open(path)

    def _open(self, path: Path) -> None:
        """Connect, empty an outgrown record or one made by other validator code; off on any error."""
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            # An outgrown file is removed whole (faster than deleting rows, and it frees the disk).
            if path.is_file() and path.stat().st_size > MAX_BYTES:
                path.unlink()
            db = sqlite3.connect(str(path), timeout=BUSY_TIMEOUT_S, isolation_level=None)
            # Marks the record in use, so _prune in another process keeps it (a warm run writes nothing).
            os.utime(path)
            # WAL: readers in other check processes are not blocked by this one's writes.
            db.execute("PRAGMA journal_mode=WAL")
            # Keys are hashes, so each new answer lands on a random page. With SQLite's 2 MB default the pages were read
            # from disk again on almost every insert (a cold contacts check made a million reads, 4.7 GB).
            db.execute(f"PRAGMA cache_size=-{PAGE_CACHE_KB}")
            db.execute("CREATE TABLE IF NOT EXISTS meta (k TEXT PRIMARY KEY, v TEXT NOT NULL)")
            for table in (HardMemo.TABLE, FullMemo.TABLE):
                db.execute(f"CREATE TABLE IF NOT EXISTS {table} (key BLOB PRIMARY KEY, found TEXT NOT NULL) "
                           "WITHOUT ROWID")
            want = fingerprint()
            row = db.execute("SELECT v FROM meta WHERE k = 'fingerprint'").fetchone()
            # Answers of other validator code are wrong for this code: emptied, then stamped with this one.
            if row is None or row[0] != want:
                db.execute("BEGIN IMMEDIATE")
                # Both tables: one stamp covers the file, so neither may outlive the code that made it.
                db.execute(f"DELETE FROM {HardMemo.TABLE}")
                db.execute(f"DELETE FROM {FullMemo.TABLE}")
                db.execute("INSERT OR REPLACE INTO meta (k, v) VALUES ('fingerprint', ?)", (want,))
                db.execute("COMMIT")
            # One read of the whole record; answers without findings share one string to keep memory low.
            self._known = {key: (_NONE if found == _NONE else found) for key, found in db.execute(f"SELECT key, found FROM {self.TABLE}")}
            self._db = db
        except (sqlite3.Error, OSError):
            # No record: slower, still right.
            self._db = None

    def hard(self, english: str, value: str, ctx: ValidateContext) -> list[Finding]:
        """The hard findings of *value* against *english* under *ctx*, from the record when it has them."""
        return self._answer(english, value, ctx)

    def _keep(self, found: list[Finding]) -> list[Finding]:
        """The findings this record holds: the hard ones."""
        return [f for f in found if f.severity == HARD]

    def _answer(self, english: str, value: str, ctx: ValidateContext) -> list[Finding]:
        """The kept findings of one text, read back or worked out and queued for writing."""
        generation, since = self._contexts_seen
        now = time.monotonic()
        # Fix: the part holds the brand lists, and was kept for the life of the process, so a long-running one (the
        # MCP server) would answer with verdicts of the list as it was before a term was accepted.
        if generation != brand_list.generation or now - since >= CONTEXT_TTL:
            self._contexts.clear()
            self._contexts_seen = (brand_list.generation, now)
        part = self._contexts.get(ctx)
        if part is None:
            part = self._contexts[ctx] = _context_part(ctx)
        key = _key(english, value, part)
        kept = self._known.get(key)
        if kept is not None:
            self.hits += 1
            return _decode(kept)
        self.misses += 1
        found = self._keep(self._validate(english, value, ctx))
        if self._db is not None:
            encoded = _NONE if not found else _encode(found)
            # Kept in memory too: the same text met again in this process (preview reads rows twice) is not judged again.
            self._known[key] = encoded
            self._pending.append((key, encoded))
            # Written in batches, so a long read keeps its work even if it is stopped part-way.
            # By time as well: a check is killed at its limit, and what was not written would be judged again.
            if len(self._pending) >= FLUSH_EVERY or time.monotonic() - self._flushed >= FLUSH_SECONDS:
                self.flush()
        return found

    def flush(self) -> None:
        """Write the waiting answers in one transaction; off on any error (the answers stay correct)."""
        if self._db is None or not self._pending:
            self._pending.clear()
            return
        rows, self._pending = self._pending, []
        self._flushed = time.monotonic()
        try:
            self._db.execute("BEGIN IMMEDIATE")
            self._db.executemany(f"INSERT OR REPLACE INTO {self.TABLE} (key, found) VALUES (?, ?)", rows)
            self._db.execute("COMMIT")
        except (sqlite3.Error, UnicodeError):
            # UnicodeError: a detail holding a lone surrogate cannot be stored; the check must not fail over it.
            self._off()

    def _off(self) -> None:
        """Stop using the record for the rest of the process."""
        db, self._db = self._db, None
        self._pending.clear()
        # Answers read from a file that failed are dropped with it; the validators answer from here on.
        self._known.clear()
        try:
            if db is not None:
                db.close()
        except sqlite3.Error:
            # Already broken; nothing more to release.
            pass

    def close(self) -> None:
        """Write what is waiting and let go of the file."""
        self.flush()
        self._off()


class FullMemo(HardMemo):
    """Every finding of ``validate``, hard and soft, for the catalog read."""

    TABLE = "full"

    def judge(self, english: str, value: str, ctx: ValidateContext) -> list[Finding]:
        """What ``validate(english, value, ctx)`` returns, from the record when it has it."""
        return self._answer(english, value, ctx)

    def _keep(self, found: list[Finding]) -> list[Finding]:
        """All of them: the problem list shows warnings too."""
        return found


def _cache_path() -> Path | None:
    """The record's place: the tool's cache folder (``SAROPA_TRANSLATE_CACHE_DIR`` when set; tests set it).

    One file per fingerprint (``validate_memo-<hash>.sqlite3``). Fix (owner report 2026-12-10): one shared
    file was emptied whenever a process of other validator code or another Python opened it, so two of them
    in turn (the extension's Python and a terminal's, or the installed extension and a checkout sharing the
    cache) each threw the other's answers away and every check ran at the slow speed. Each now keeps its own.
    """
    i18n = str(_HUB.parent / "i18n")
    # target_paths lives in the i18n folder; it owns the one rule for where the cache folder is.
    if i18n not in sys.path:
        sys.path.append(i18n)
    try:
        import target_paths  # noqa: PLC0415 - loaded on use, like hub.health.saved
    except ImportError:
        return None
    return Path(target_paths.CACHE_DIR) / f"{_STEM}-{fingerprint()[:16]}{_SUFFIX}"


def _prune(keep: Path) -> None:
    """Remove records of other fingerprints that no process opened for KEEP_DAYS (old code, old Pythons).

    Opening a record touches it (``HardMemo._open``), so a record still in use by another Python stays.
    Never raises: a file in use or already gone is left for a later run.
    """
    cutoff = time.time() - KEEP_DAYS * 86400
    try:
        candidates = list(keep.parent.glob(f"{_STEM}*{_SUFFIX}*"))
    except OSError:
        return
    for path in candidates:
        # The open record and its SQLite side files (-wal, -shm) are this process's own.
        if path.name.startswith(keep.name):
            continue
        try:
            if path.stat().st_mtime < cutoff:
                path.unlink()
        except OSError:
            # Held by another process or removed meanwhile: tried again on a later run.
            pass


# This process's records by class: the hard one and the full one, each opened on first use.
_shared: dict[type, HardMemo] = {}


def shared() -> HardMemo:
    """This process's hard-findings record, opened on first use and written out when the process ends."""
    return _open_shared(HardMemo)


def shared_full() -> FullMemo:
    """This process's record of every finding, opened on first use like ``shared``."""
    return _open_shared(FullMemo)


def _open_shared(cls: type) -> HardMemo:
    """The one record of *cls* in this process."""
    record = _shared.get(cls)
    if record is None:
        from hub.validate import validate  # noqa: PLC0415 - the package imports nothing from here
        path = _cache_path()
        record = _shared[cls] = cls(path, validate)
        # A command that ends without calling flush still keeps its answers for the next check.
        atexit.register(record.close)
        # Records of code or Pythons no longer in use would otherwise stay on disk for ever.
        if path is not None:
            _prune(path)
    return record
