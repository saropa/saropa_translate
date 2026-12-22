"""``echoes.jsonl``: strings whose English text was accepted as their own translation.

Why this store exists: in a Latin-script language a word such as "Standard" or
"Messenger" is correctly the same as the English. The ladder accepts such an
answer once the model has returned it in two separate asks (see
``hub.translate.ladder``), but the write gate and later runs only knew the
project's allow-lists, so the same string was refused and asked again on every
run. This store is the machine's own memory of that acceptance, one record per
string and English text; a changed English text is a new question and is not
covered by an old record.

Append-only and union-merge friendly (see ``_jsonl``). It never protects the
value: a person's later translation simply replaces it.
"""
from __future__ import annotations

from pathlib import Path

from hub.project_folder import project_folder

from . import _jsonl
from ._common import StringId, new_id, utc_now, value_hash

FILE_NAME = "echoes.jsonl"
SCHEMA = "echoes.v1"
# Append guard: past this size no new record is written (reads still work). One record is ~200 bytes, so the
# cap is tens of thousands of strings; a runaway writer must not grow a file every lookup then re-parses.
MAX_BYTES = 4 * 1024 * 1024

# One store object per file for the whole process: the file is parsed once and re-read only when its
# size or time changes (``_jsonl.CachedRecords``), instead of once per string looked up.
_STORES: dict[str, EchoStore] = {}
# Acceptances the ladder made that the write gate has not yet judged: (file, string, English hash).
# In memory only, so a string the gate then holds leaves nothing behind (see ``provisional``).
_PROVISIONAL: set[tuple[str, StringId, str]] = set()


class EchoStore:
    """The ``echoes.jsonl`` file of one project."""

    def __init__(self, path: Path) -> None:
        """Bind to *path*; nothing is read until a query."""
        self.path = Path(path)
        # Read once, reread when the file changes (see _jsonl.CachedRecords).
        self._cache = _jsonl.CachedRecords(self.path, self._check)

    @classmethod
    def for_project(cls, project_root: Path) -> EchoStore:
        """The shared store at ``<project>/.saropa/translate/echoes.jsonl`` (one object per file per process)."""
        path = project_folder(project_root) / FILE_NAME
        key = str(path)
        # Shared so N lookups parse the file once; CachedRecords still notices an outside edit by its signature.
        store = _STORES.get(key)
        if store is None:
            store = _STORES[key] = cls(path)
        return store

    @staticmethod
    def _check(path: Path, number: int, rec: dict) -> None:
        """Refuse a record that carries no English hash: it could never match a question."""
        if not isinstance(rec.get("source_hash"), str):
            raise _jsonl.StoreReadError(f"{path}: record {number} is not an echo record")

    def accepted(self, sid: StringId, english: str) -> bool:
        """True when this exact English text was accepted as its own translation for *sid*."""
        want = value_hash(english)
        # A provisional acceptance counts for the write gate that is about to judge the string.
        if (str(self.path), sid, want) in _PROVISIONAL:
            return True
        # Only this string's records: another string's acceptance does not apply here.
        return any(rec["source_hash"] == want for rec in self._cache.of(sid))

    def remember(self, sid: StringId, english: str, actor: str = "hub:ladder") -> bool:
        """Record the acceptance of *english* for *sid*; False (nothing written) when it is already recorded."""
        # One record per string and English text: a rerun must not grow the file.
        if self.accepted(sid, english) and (str(self.path), sid, value_hash(english)) not in _PROVISIONAL:
            return False
        # Size guard: a file at the cap takes no more records.
        if self.path.exists() and self.path.stat().st_size > MAX_BYTES:
            return False
        rec = {"schema": SCHEMA, "id": new_id(), "time": utc_now(), "actor": actor,
               "source_hash": value_hash(english), **sid.fields()}
        _jsonl.append_record(self.path, rec)
        # The next query must include this record.
        self._cache.forget()
        return True

    def provisional(self, sid: StringId, english: str) -> None:
        """Count *english* as accepted for *sid* for this process only, until ``promote`` or ``discard``.

        Why: the write gate must see the acceptance to judge the string, but a string the gate then holds must
        not stay pre-approved forever, so nothing reaches the file before the gate has passed it.
        """
        _PROVISIONAL.add((str(self.path), sid, value_hash(english)))

    def promote(self, sid: StringId, english: str) -> bool:
        """The gate passed and the text was written: make the provisional acceptance permanent (False if none)."""
        key = (str(self.path), sid, value_hash(english))
        if key not in _PROVISIONAL:
            return False
        _PROVISIONAL.discard(key)
        return self.remember(sid, english)

    def discard(self, sid: StringId, english: str) -> None:
        """The gate held or refused the string: drop the provisional acceptance so nothing is remembered."""
        _PROVISIONAL.discard((str(self.path), sid, value_hash(english)))
