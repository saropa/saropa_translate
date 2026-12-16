"""The key store file and the C13 functions: ``key_status``, ``get_key``, ``set_key``, ``delete_key``.

One JSON file per machine, outside the repository (ruling: "an encrypted
file of the app's own"). Format, schema version 1::

    {
      "format": "saropa-translate-keys",
      "schema_version": 1,
      "protector": "dpapi",
      "keys": {"<engine_id>": "<base64 of the protected blob>"}
    }

Each blob protects ``v1\\0<engine_id>\\0<value>``, so a blob copied onto
another engine's entry fails instead of handing one provider's key to
another. Engine ids are plain names and appear in the file; values never
do. Every value read or written is registered with ``redaction`` so it cannot
reach an output afterward.

Environment variable (WS20 open item 2): when the user setting
``shared.keys_from_env`` is true (default off), an engine with no stored key
may take it from ``SAROPA_TRANSLATE_KEY_<ENGINE>``. A stored key wins. The
value gets the same checks and redaction as a stored one, is never written to
the file, and no message repeats it.

Error messages name the engine and the step, never the value. Messages
shown to people go through the ``keys`` catalog area (WS21 ``t()``).
"""
from __future__ import annotations

import base64
import binascii
import json
import os
import re
import sys
import tempfile
import threading
from pathlib import Path
from typing import Callable, Iterable, Literal

import data_paths  # noqa: E402 - scripts/.shared: the single data-root definition
from hub.l10n import t

from . import redaction as _redact
from .protector import Protector, ProtectorError, ProtectorUnavailable, default_protector

FORMAT = "saropa-translate-keys"
SCHEMA_VERSION = 1
# Status literals of contract C13; the screen and the CLI show only these.
PRESENT = "present"
ABSENT = "absent"
# Folder and file name under the per-machine folder (proposal P5).
APP_FOLDER = "saropa-translate"
FILE_NAME = "keys.dpapi"
# Plaintext layout inside a blob: version tag, engine id, value.
_BLOB_TAG = b"v1"
_SEP = b"\0"
# The user setting (a shared C15 field) that allows the environment fallback; one literal each.
ENV_SETTING = "keys_from_env"
ENV_DEFAULT = False
# Variable name prefix; the engine id follows. Derived, never typed by the user,
# so a key cannot be entered where a variable name is expected.
ENV_PREFIX = "SAROPA_TRANSLATE_KEY_"

# Engine ids: lowercase registry-style names, so an id is never a secret and is safe to print.
ENGINE_ID = re.compile(r"^[a-z0-9][a-z0-9._-]{0,63}$")
# Key values: printable ASCII without spaces or quotes (see redaction.py for why), 8 to 4096 characters.
# The minimum keeps a short value from matching ordinary words when outputs are redacted.
KEY_VALUE = re.compile(r"^[!#-&(-~]{8,4096}$")


class KeyStoreError(Exception):
    """A store operation failed; the message names the engine and the step, never a value."""


def default_path() -> Path:
    """``<data root>\\keys.dpapi`` (proposal P5). LOCAL-VERIFY.

    Only Windows has a default: other platforms have no protector (open
    item 1), and tests always pass an explicit path. The file is bound to the
    Windows user, not the drive, so it can live on any drive.
    """
    # Other platforms have no protector, so there is no default file.
    if sys.platform != "win32":
        raise KeyStoreError(t("keys.error.no_default_path"))
    # The one definition of the data root (not a copy of the rule here).
    return data_paths.hub_root() / FILE_NAME


def check_engine_id(engine_id: str) -> str:
    """Return *engine_id* if it is a valid engine name; raise without echoing it otherwise.

    The rejected text is not repeated: someone may have typed a key where
    the engine name goes.
    """
    if not isinstance(engine_id, str) or not ENGINE_ID.fullmatch(engine_id):
        raise KeyStoreError(t("keys.error.bad_engine"))
    return engine_id


def check_value(value: str) -> str:
    """Return *value* if it is an acceptable key; the error never holds it."""
    if not isinstance(value, str) or not KEY_VALUE.fullmatch(value):
        raise KeyStoreError(t("keys.error.bad_value"))
    return value


def env_variable(engine_id: str) -> str:
    """The environment variable read for *engine_id*: ``deep-l.v2`` gives ``SAROPA_TRANSLATE_KEY_DEEP_L_V2``."""
    # "." and "-" are legal in engine ids but not in shell variable names.
    return ENV_PREFIX + re.sub(r"[.-]", "_", check_engine_id(engine_id)).upper()


def env_enabled(root: Path | str) -> bool:
    """True only when the shared settings under hub root *root* hold ``keys_from_env`` as boolean True.

    Fails closed: a missing, unreadable or damaged settings file, or any
    other value (``"true"``, ``1``), leaves the fallback off.
    """
    # Imported here: hub.settings imports this package, so a top-level import would be a cycle.
    from hub.settings import paths  # noqa: PLC0415

    try:
        data = json.loads(paths.shared_file(Path(root)).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return ENV_DEFAULT
    shared = data.get("shared") if isinstance(data, dict) else None
    return isinstance(shared, dict) and shared.get(ENV_SETTING, ENV_DEFAULT) is True


def _hub_root() -> Path:
    """The hub root the settings commands use (honors the settings folder override)."""
    from hub.settings import paths  # noqa: PLC0415  (cycle, as in env_enabled)

    return paths.hub_root()


class KeyStore:
    """One key file and its protector. Thread-safe; reads the file on every call.

    Reading on every call keeps two processes (the CLI and the daemon)
    consistent without a cache to invalidate; the file holds a few
    entries, so the cost is a small read and one unprotect.
    """

    def __init__(self, path: Path | str, protector: Protector | None = None, *,
                 settings_root: Path | str | Callable[[], Path] | None = None):
        """Bind the store to *path*; *protector* defaults to DPAPI (Windows only).

        *settings_root* is the hub root whose shared settings allow the
        environment fallback; by default the folder holding the key file,
        which is the layout of a hub root.
        """
        self.path = Path(path)
        self._settings_root = self.path.parent if settings_root is None else settings_root
        self._protector = protector
        self._lock = threading.Lock()

    def __repr__(self) -> str:
        """Show the file and protector only; a store never prints a value."""
        name = getattr(self._protector, "name", "default")
        return f"KeyStore({str(self.path)!r}, protector={name!r})"

    @property
    def protector(self) -> Protector:
        """The protector, created on first use so building a store off Windows does not fail."""
        # Lazy: a store used only for key_status of a missing file needs no protector.
        if self._protector is None:
            try:
                self._protector = default_protector()
            except ProtectorUnavailable as exc:
                raise KeyStoreError(t("keys.error.unavailable")) from exc
        return self._protector

    # ---- file -----------------------------------------------------------

    def _read(self) -> dict[str, str]:
        """The ``keys`` map of the file (engine id to base64 blob); empty when the file does not exist."""
        try:
            raw = self.path.read_text(encoding="utf-8")
        except FileNotFoundError:
            return {}
        except OSError as exc:
            raise KeyStoreError(t("keys.error.read", path=str(self.path))) from exc
        try:
            data = json.loads(raw)
        except json.JSONDecodeError as exc:
            raise KeyStoreError(t("keys.error.damaged", path=str(self.path))) from exc
        # Every structural check below refuses rather than guesses, so a damaged
        # or foreign file is never rewritten (which would lose the other keys).
        if not isinstance(data, dict) or data.get("format") != FORMAT:
            raise KeyStoreError(t("keys.error.damaged", path=str(self.path)))
        if data.get("schema_version") != SCHEMA_VERSION:
            raise KeyStoreError(t("keys.error.schema", path=str(self.path),
                                  found=str(data.get("schema_version")), expected=str(SCHEMA_VERSION)))
        if data.get("protector") != self.protector.name:
            raise KeyStoreError(t("keys.error.protector", path=str(self.path)))
        keys = data.get("keys")
        if not isinstance(keys, dict) or not all(isinstance(v, str) for v in keys.values()):
            raise KeyStoreError(t("keys.error.damaged", path=str(self.path)))
        return dict(keys)

    def _write(self, keys: dict[str, str]) -> None:
        """Write the whole file atomically: a temp file in the same folder, then ``os.replace``.

        A crash mid-write leaves the old file, never a half-written one.
        ``os.replace`` over a file another process has open can fail on
        Windows (LOCAL-VERIFY); the error then names the file only.
        """
        data = {"format": FORMAT, "schema_version": SCHEMA_VERSION, "protector": self.protector.name,
                "keys": dict(sorted(keys.items()))}
        text = json.dumps(data, indent=2) + "\n"
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            fd, tmp = tempfile.mkstemp(prefix=".keys-", suffix=".tmp", dir=str(self.path.parent))
            try:
                with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as fh:
                    fh.write(text)
                os.replace(tmp, self.path)
            except BaseException:
                # Remove the temp file on any failure, so no partial copy is left beside the store.
                with _suppress_os_error():
                    os.unlink(tmp)
                raise
        except OSError as exc:
            raise KeyStoreError(t("keys.error.write", path=str(self.path))) from exc

    # ---- blobs ----------------------------------------------------------

    def _seal(self, engine_id: str, value: str) -> str:
        """Protect *value* bound to *engine_id*; return the base64 text stored in the file."""
        plain = _SEP.join((_BLOB_TAG, engine_id.encode("ascii"), value.encode("ascii")))
        try:
            blob = self.protector.protect(plain)
        except ProtectorError as exc:
            raise KeyStoreError(t("keys.error.protect", engine=engine_id)) from exc
        return base64.b64encode(blob).decode("ascii")

    def _open(self, engine_id: str, stored: str) -> str:
        """Unprotect one stored entry and check it belongs to *engine_id*; return the value."""
        try:
            plain = self.protector.unprotect(base64.b64decode(stored, validate=True))
        except (ProtectorError, binascii.Error, ValueError):
            # Not chained: a decoding error message can quote fragments of the stored text.
            raise KeyStoreError(t("keys.error.unprotect", engine=engine_id)) from None
        parts = plain.split(_SEP, 2)
        # A blob for another engine, or of another layout, is refused (see the module docstring).
        if len(parts) != 3 or parts[0] != _BLOB_TAG or parts[1] != engine_id.encode("ascii"):
            raise KeyStoreError(t("keys.error.unprotect", engine=engine_id))
        value = parts[2].decode("ascii", errors="replace")
        _redact.remember(value)
        return value

    # ---- environment fallback ---------------------------------------------

    def _env_value(self, engine_id: str) -> str | None:
        """The variable's raw text when the user setting allows it and it is not empty, else None.

        The setting is read on every call, like the file, so switching it
        off takes effect without restarting the daemon.
        """
        root = self._settings_root() if callable(self._settings_root) else self._settings_root
        # Off (the default) means the variable is not even looked at.
        if not env_enabled(root):
            return None
        raw = os.environ.get(env_variable(engine_id))
        # An empty variable is the same as an unset one.
        if not raw:
            return None
        # Registered before any check, so a refused value cannot be printed either.
        # Shorter text is left out: redacting it would blank ordinary words.
        if len(raw) >= 8:
            _redact.remember(raw)
        return raw

    # ---- C13 operations ---------------------------------------------------

    def engines(self) -> list[str]:
        """Engine ids that have a stored key, sorted."""
        with self._lock:
            return sorted(self._read())

    def status(self, engine_id: str) -> Literal["present", "absent"]:
        """``present`` or ``absent`` for one engine; never unprotects or returns a value."""
        check_engine_id(engine_id)
        # A missing file holds nothing and needs no protector.
        if self.path.exists():
            with self._lock:
                if engine_id in self._read():
                    return PRESENT
        # An unusable variable counts as absent: get() would refuse it.
        raw = self._env_value(engine_id)
        return PRESENT if raw and KEY_VALUE.fullmatch(raw) else ABSENT

    def get(self, engine_id: str) -> str:
        """The key for *engine_id* (engine code only; never log it). Raises when absent."""
        check_engine_id(engine_id)
        with self._lock:
            keys = self._read()
            # A stored key wins over the environment.
            if engine_id in keys:
                return self._open(engine_id, keys[engine_id])
        raw = self._env_value(engine_id)
        # Absent is an error for engine code: it must not call a cloud API without a key.
        if raw is None:
            raise KeyStoreError(t("keys.error.absent", engine=engine_id))
        # The message names the variable only, never its text.
        if not KEY_VALUE.fullmatch(raw):
            raise KeyStoreError(t("keys.error.bad_env", engine=engine_id, variable=env_variable(engine_id)))
        return raw

    def set(self, engine_id: str, value: str) -> None:
        """Store or replace the key for *engine_id*."""
        check_engine_id(engine_id)
        check_value(value)
        # Registered before anything can fail, so even an error path below cannot print it.
        _redact.remember(value)
        with self._lock:
            keys = self._read()
            keys[engine_id] = self._seal(engine_id, value)
            self._write(keys)

    def delete(self, engine_id: str) -> bool:
        """Remove the key for *engine_id*; return False when there was none."""
        check_engine_id(engine_id)
        with self._lock:
            keys = self._read()
            if engine_id not in keys:
                return False
            # The value stays registered for redaction until this process ends: output
            # already produced with it (a pending log line) must still be redacted.
            del keys[engine_id]
            self._write(keys)
            return True

    def status_view(self, engine_ids: Iterable[str]) -> list[dict[str, object]]:
        """What a screen may show per engine (task 6): status and allowed actions, never the value.

        Stored keys offer ``replace`` and ``delete``; others offer ``set``,
        including a key present only through the environment, which the
        hub cannot delete. No value is ever unprotected
        to build it.
        """
        rows = []
        # A missing file needs no protector, so it is not read at all.
        stored = set(self.engines()) if self.path.exists() else set()
        for engine_id in engine_ids:
            state = self.status(engine_id)
            actions = ["replace", "delete"] if engine_id in stored else ["set"]
            rows.append({"engine": engine_id, "status": state, "actions": actions})
        return rows


class _suppress_os_error:
    """Context manager that ignores ``OSError`` (cleanup of a temp file that may be gone)."""

    def __enter__(self):
        """Nothing to set up."""
        return self

    def __exit__(self, exc_type, exc, tb):
        """Swallow OSError only; anything else propagates."""
        return exc_type is not None and issubclass(exc_type, OSError)


# ---- module-level C13 functions (default store) --------------------------

_default: KeyStore | None = None
_default_lock = threading.Lock()


def configure(store: KeyStore | None) -> None:
    """Set the store the module functions use (tests, or the daemon with its own path; open item 4)."""
    global _default
    with _default_lock:
        _default = store


def default_store() -> KeyStore:
    """The configured store, else the per-machine default file with DPAPI."""
    global _default
    with _default_lock:
        if _default is None:
            # The default file ignores the settings folder override, so the setting is read from the hub root.
            _default = KeyStore(default_path(), settings_root=_hub_root)
        return _default


def key_status(engine_id: str, *, store: KeyStore | None = None) -> Literal["present", "absent"]:
    """C13: ``present`` or ``absent`` for *engine_id*."""
    return (store or default_store()).status(engine_id)


def get_key(engine_id: str, *, store: KeyStore | None = None) -> str:
    """C13: the key for *engine_id*, for engine code only; never logged."""
    return (store or default_store()).get(engine_id)


def set_key(engine_id: str, value: str, *, store: KeyStore | None = None) -> None:
    """C13: store or replace the key for *engine_id*."""
    (store or default_store()).set(engine_id, value)


def delete_key(engine_id: str, *, store: KeyStore | None = None) -> None:
    """C13: remove the key for *engine_id*; removing an absent key is not an error."""
    (store or default_store()).delete(engine_id)
