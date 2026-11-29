"""Key store for engines that need API keys (WS20, owner requirement R26, contract C13).

Named ``keystore``, not ``secrets``: under flat imports a ``secrets``
package would shadow the standard-library module.

* ``protector``: the ``Protector`` interface, ``DpapiProtector`` (Windows)
  and ``FakeProtector`` (tests only).
* ``store``: the encrypted per-machine file and ``key_status``,
  ``get_key``, ``set_key``, ``delete_key``.
* ``redaction``: ``redact`` and helpers that keep every stored value out of logs, reports, audit JSON,
  errors and console output.
* ``shapes``: key-shaped text detection (pre-commit secret scan).
* ``optin``: the per-project ``allow_cloud_engines`` gate.
"""
from __future__ import annotations

from .optin import SETTING as CLOUD_SETTING
from .optin import CloudEngineRefused, cloud_allowed, disclosure, require_cloud_opt_in
from .protector import (
    DpapiProtector,
    FakeProtector,
    Protector,
    ProtectorError,
    ProtectorUnavailable,
    default_protector,
)
from .redaction import (
    REDACTED,
    RedactedError,
    RedactingFilter,
    format_exception,
    guard,
    guarded,
    install_excepthook,
    install_log_redaction,
    redact,
    redact_obj,
)
from .store import (
    ABSENT,
    PRESENT,
    SCHEMA_VERSION,
    KeyStore,
    KeyStoreError,
    configure,
    default_path,
    default_store,
    delete_key,
    get_key,
    key_status,
    set_key,
)

__all__ = [
    "ABSENT", "CLOUD_SETTING", "PRESENT", "REDACTED", "SCHEMA_VERSION", "CloudEngineRefused",
    "DpapiProtector", "FakeProtector", "KeyStore", "KeyStoreError", "Protector", "ProtectorError",
    "ProtectorUnavailable", "RedactedError", "RedactingFilter", "cloud_allowed", "configure",
    "default_path", "default_protector", "default_store", "delete_key", "disclosure", "format_exception",
    "get_key", "guard", "guarded", "install_excepthook", "install_log_redaction", "key_status", "redact",
    "redact_obj", "require_cloud_opt_in", "set_key",
]
