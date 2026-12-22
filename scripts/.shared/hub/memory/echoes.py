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


class EchoStore:
    """The ``echoes.jsonl`` file of one project."""

    def __init__(self, path: Path) -> None:
        """Bind to *path*; nothing is read until a query."""
        self.path = Path(path)
        # Read once, reread when the file changes (see _jsonl.CachedRecords).
        self._cache = _jsonl.CachedRecords(self.path, self._check)

    @classmethod
    def for_project(cls, project_root: Path) -> EchoStore:
        """The store at ``<project>/.saropa/translate/echoes.jsonl``."""
        return cls(project_folder(project_root) / FILE_NAME)

    @staticmethod
    def _check(path: Path, number: int, rec: dict) -> None:
        """Refuse a record that carries no English hash: it could never match a question."""
        if not isinstance(rec.get("source_hash"), str):
            raise _jsonl.StoreReadError(f"{path}: record {number} is not an echo record")

    def accepted(self, sid: StringId, english: str) -> bool:
        """True when this exact English text was accepted as its own translation for *sid*."""
        want = value_hash(english)
        # Only this string's records: another string's acceptance does not apply here.
        return any(rec["source_hash"] == want for rec in self._cache.of(sid))

    def remember(self, sid: StringId, english: str, actor: str = "hub:ladder") -> bool:
        """Record the acceptance of *english* for *sid*; False (nothing written) when it is already recorded."""
        # One record per string and English text: a rerun must not grow the file.
        if self.accepted(sid, english):
            return False
        rec = {"schema": SCHEMA, "id": new_id(), "time": utc_now(), "actor": actor,
               "source_hash": value_hash(english), **sid.fields()}
        _jsonl.append_record(self.path, rec)
        # The next query must include this record.
        self._cache.forget()
        return True
