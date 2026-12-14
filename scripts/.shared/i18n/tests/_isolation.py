"""Process-wide test isolation for the i18n tests. Import it FIRST in every test.

Why: in saropa_lints a test that mocked save_mt_cache/save_provenance still
overwrote the developer's real provenance file, because another writer used
the module path constants directly (fixed per-test in
test_parallel_prefetch.py by redirecting the paths). This module adds the
same guarantee for the whole test process, before any pipeline module is
imported:

* ``SAROPA_TRANSLATE_CACHE_DIR`` points at a fresh temporary folder, so
  ``target_paths.CACHE_DIR`` and therefore mt_fallback's cache/provenance
  paths and nllb_engine's config path are throwaway for every test file.
* The owner go-ahead and the target variables are removed, so no test can
  start a model, pull one, or reach a real consumer project by accident.
* Importing it after mt_fallback or target_paths is an error: the cache
  paths would already be bound to the real folder.

``SHIPPED_EXT`` is the optional read-only catalog root the shipped-catalog
audits scan (``SAROPA_TRANSLATE_TEST_CATALOGS``). saropa_translate holds no
catalogs, so those audits skip unless it is set.
"""
from __future__ import annotations

import atexit
import os
import sys
import tempfile
from pathlib import Path

# Import order guard: the cache path is bound when these modules load.
_TOO_LATE = [m for m in ("target_paths", "mt_fallback", "nllb_engine") if m in sys.modules]
if _TOO_LATE:
    raise RuntimeError(
        f"tests/_isolation.py imported after {_TOO_LATE}; import it first so the "
        "MT cache points at a temporary folder"
    )

_TMP = tempfile.TemporaryDirectory(prefix="saropa_translate_test_cache_")
atexit.register(_TMP.cleanup)
CACHE_DIR = Path(_TMP.name)

os.environ["SAROPA_TRANSLATE_CACHE_DIR"] = str(CACHE_DIR)
# A job-kind command in a test runs in its own process and never reaches a real background helper (daemon/cli_queue.py).
os.environ["SAROPA_TRANSLATE_NO_QUEUE"] = "1"
# Fix (plans/history/2026.12/2026.12.13/engine_upgrade.md B2): the old pipeline's model choice now reads the
# stored model table selection, so a test that let it fall through to
# %LOCALAPPDATA% would pick the developer's own model. Every test process
# gets an empty settings folder of its own; a test that needs one sets its own.
_SETTINGS = tempfile.TemporaryDirectory(prefix="saropa_translate_test_settings_")
atexit.register(_SETTINGS.cleanup)
os.environ["SAROPA_TRANSLATE_SETTINGS_DIR"] = _SETTINGS.name
# The engine event log (hub/engines/eventlog.py) writes into the repository's
# reports/ folder by default; tests write into a temporary folder instead.
_LOGS = tempfile.TemporaryDirectory(prefix="saropa_translate_test_logs_")
atexit.register(_LOGS.cleanup)
os.environ["SAROPA_TRANSLATE_LOG_DIR"] = _LOGS.name
# The machine-wide GPU lock record (hub/translate/gpu_lock.py) goes to a throwaway folder, so a test run never
# sees or blocks on a real job of the Workspace extension, and never leaves a record in the real temp folder.
_GPU = tempfile.TemporaryDirectory(prefix="saropa_translate_test_gpu_lock_")
atexit.register(_GPU.cleanup)
os.environ["SAROPA_GPU_LOCK_DIR"] = _GPU.name
# No run-it, no target, no machine translation inside tests.
for _name in ("SAROPA_TRANSLATE_OWNER_GO", "SAROPA_TRANSLATE_TARGET",
              "SAROPA_I18N_MACHINE_TRANSLATE"):
    os.environ.pop(_name, None)

# Read-only shipped-catalog root for the audit tests; None means skip them.
_raw = os.environ.get("SAROPA_TRANSLATE_TEST_CATALOGS", "").strip()
SHIPPED_EXT: Path | None = Path(_raw).resolve() if _raw else None
SKIP_REASON = ("no shipped catalogs in saropa_translate; set "
               "SAROPA_TRANSLATE_TEST_CATALOGS to a catalog root to run this audit")
