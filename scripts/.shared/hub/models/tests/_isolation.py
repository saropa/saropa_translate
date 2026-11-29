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
