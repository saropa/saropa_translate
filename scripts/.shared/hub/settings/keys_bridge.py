"""API key status through contract C13 (WS20, ``hub.keystore``) only; settings never see a key.

The view lists, per engine that takes a key, ``present`` or ``absent`` and
nothing else (owner ruling R26: no key value in the view, a log, an error
or history). The key file is the one under the same hub root as the other
settings (``<root>/keys.dpapi``), so ``--settings-dir`` and tests redirect
it too. ``KeyStore.status`` reads only which engines have an entry and never
unprotects a value, so this works off Windows as well.
"""
from __future__ import annotations

from collections.abc import Iterable
from pathlib import Path

from hub import keystore
from hub.keystore import store as _store

# Statuses C15 allows in the view.
STATUSES = (keystore.PRESENT, keystore.ABSENT)
SOURCE = "key store"
UNAVAILABLE = "key store not available"


def key_file(root: Path) -> Path:
    """``<root>/keys.dpapi``: the WS20 file name under this hub root."""
    return Path(root) / _store.FILE_NAME


def read(root: Path, engine_ids: Iterable[str],
         store: keystore.KeyStore | None = None) -> tuple[list[dict], str]:
    """``([{"engine_id", "status"}], source)`` for *engine_ids* (the WS17 ``needs_key`` engines).

    *store* replaces the default store under *root* (tests pass one with
    the fake protector). When no protector exists on this system (DPAPI is
    Windows only) the view says the key store is not available instead of
    failing: the rest of the settings stay usable.
    """
    found = store if store is not None else keystore.KeyStore(key_file(root))
    out = []
    try:
        # Which engines the file itself holds. "present" can also come from an environment
        # variable (shared.keys_from_env), and the tool can neither replace nor delete that one,
        # so the page needs to tell the two apart. A missing file is not read at all.
        stored = set(found.engines()) if found.path.exists() else set()
    except keystore.KeyStoreError:
        return [], UNAVAILABLE
    for engine_id in sorted(set(engine_ids)):
        try:
            status = found.status(engine_id)
        except keystore.KeyStoreError:
            # No protector here (LOCAL-VERIFY: DPAPI on the owner's PC); WS20's
            # error text names no key, but it is not echoed either.
            return [], UNAVAILABLE
        # Only the two C15 statuses pass, so no other value can reach the view.
        out.append({"engine_id": engine_id, "status": status if status in STATUSES else keystore.ABSENT,
                    "stored": engine_id in stored})
    return out, SOURCE
