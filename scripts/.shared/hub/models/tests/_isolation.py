"""Test isolation for the model-license tests. Import it FIRST in every test.

Loads the i18n suite's isolation helper (``scripts/.shared/i18n/tests/
_isolation.py``: temporary MT cache, owner go-ahead and target removed), then
adds what this suite needs on top:

* ``SAROPA_TRANSLATE_SETTINGS_DIR`` points at a fresh temporary folder, so no
  test can read or overwrite the user's real model choice or learned evidence.
* ``OLLAMA_MODELS`` points at an empty temporary folder, so a test that forgets
  ``--models-dir`` scans nothing instead of the real model store.
* ``urllib.request.urlopen`` is replaced with a function that raises, so no
  test can reach the network even by mistake.

It also puts the module folder on ``sys.path`` for the flat imports.

Why this file is not the i18n helper itself (WS17 task 8): the i18n helper
stays the one source of truth for the repo-wide rule and is executed here,
unchanged, first. This suite then loads the hub's ``_hub_env`` (no sockets,
no subprocesses, ``scripts/.shared`` on ``sys.path``) the way every hub test
does, and adds only what the model tests need on top. The differences from
the i18n helper are exactly these four:

1. ``SAROPA_TRANSLATE_SETTINGS_DIR`` set to a temporary folder (model choice
   and learned evidence);
2. ``OLLAMA_MODELS`` set to an empty temporary folder (model store scans);
3. ``urllib.request.urlopen`` refused (``fetch-license`` is the one command
   that uses the network; ``_hub_env`` already blocks raw sockets);
4. the module folder on ``sys.path`` (the models modules import flat).

The model tests cannot import the i18n helper by the name ``_isolation``
directly because this folder is not ``scripts/.shared/i18n/tests``; the
loader below runs it by path instead of copying it, so the two never drift.
"""
from __future__ import annotations

import atexit
import importlib.util
import os
import sys
import tempfile
import urllib.request
from pathlib import Path

_HERE = Path(__file__).resolve().parent
_MODULES = _HERE.parent
_I18N_ISOLATION = _MODULES.parents[1] / "i18n" / "tests" / "_isolation.py"

# Run the shared helper under its own name so its guards and env changes apply.
_spec = importlib.util.spec_from_file_location("_i18n_isolation", _I18N_ISOLATION)
_shared = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_shared)

# Hub test environment (contributor rule 2.2): sockets and subprocesses
# refused, scripts/.shared on sys.path. Loaded by path and registered as
# ``_hub_env``; its import-order guard sees this module as ``_isolation``.
_HUB_ENV = _MODULES.parent / "tests" / "_hub_env.py"
# Load once per process; a second exec would wrap the socket guards again.
if "_hub_env" not in sys.modules:
    _env_spec = importlib.util.spec_from_file_location("_hub_env", _HUB_ENV)
    _hub_env = importlib.util.module_from_spec(_env_spec)
    sys.modules["_hub_env"] = _hub_env
    _env_spec.loader.exec_module(_hub_env)

_TMP = tempfile.TemporaryDirectory(prefix="saropa_translate_test_models_")
atexit.register(_TMP.cleanup)
TMP_ROOT = Path(_TMP.name)
SETTINGS_ROOT = TMP_ROOT / "settings"
EMPTY_STORE = TMP_ROOT / "empty_ollama_store"
EMPTY_STORE.mkdir()
os.environ["SAROPA_TRANSLATE_SETTINGS_DIR"] = str(SETTINGS_ROOT)
os.environ["OLLAMA_MODELS"] = str(EMPTY_STORE)


def _no_network(*_args, **_kwargs):
    """Fail any network call made during tests."""
    raise AssertionError("network access attempted during tests")


urllib.request.urlopen = _no_network

# Flat imports of the module folder (it is not a package).
if str(_MODULES) not in sys.path:
    sys.path.insert(0, str(_MODULES))
