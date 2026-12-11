"""Shared pieces of the per-project stores: string identity, hashes, record ids and time.

A string is (resource, key, locale) inside one project (contract C12 "Unit
and scopes"); the project is the folder the store lives in, so it is not
repeated on every line.
"""
from __future__ import annotations

import hashlib
import uuid
from dataclasses import dataclass
from datetime import datetime, timezone

from hub.project_folder import PROJECT_FOLDER

# Folder of the committed per-project state (hub plan 11), relative to the project; used in messages
# and relative paths. Build real paths with hub.project_folder.project_folder.
STATE_FOLDER = PROJECT_FOLDER


@dataclass(frozen=True)
class StringId:
    """One string of one project: resource path (project-relative), key and locale."""

    resource: str
    key: str
    locale: str

    def fields(self) -> dict:
        """The identity as record fields."""
        return {"resource": self.resource, "key": self.key, "locale": self.locale}

    @classmethod
    def of(cls, record: dict) -> StringId:
        """The identity of a stored record."""
        return cls(str(record.get("resource", "")), str(record.get("key", "")), str(record.get("locale", "")))


def value_hash(value: str | None) -> str | None:
    """sha256 of a value's UTF-8 bytes (``sha256:<hex>``), None for no value."""
    # None means "no value in the file", which is different from "".
    if value is None:
        return None
    return "sha256:" + hashlib.sha256(value.encode("utf-8")).hexdigest()


def new_id() -> str:
    """A record id that stays unique across branches (union merge)."""
    return uuid.uuid4().hex


def utc_now() -> str:
    """Current UTC time as ISO 8601 with a Z, to the microsecond (orders records)."""
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%fZ")


def ordered(records: list[dict]) -> list[dict]:
    """Records by time, then file order: after a union merge, file order alone is not history order."""
    return [r for _, r in sorted(enumerate(records), key=lambda p: (str(p[1].get("time", "")), p[0]))]
