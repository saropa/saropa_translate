"""Every adapter module satisfies contract C4 (WS05 tasks 2-4).

Why this test: consumers pick an adapter by name (``hub.adapters.get``) and
call the module-level ``discover``, ``read`` and ``render``. Pinned: each
listed name imports, names itself, satisfies the ``Adapter`` protocol and
uses a WS02 profile name, and unknown names are refused.
"""
from __future__ import annotations

import sys
from pathlib import Path

# Cache isolation first (repo rule), then the hub test environment.
_SHARED = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(_SHARED / "i18n" / "tests"))
import _isolation  # noqa: E402,F401
import _hub_env  # noqa: E402,F401  (after _isolation)

import unittest  # noqa: E402

from hub import adapters  # noqa: E402
from hub.adapters import base  # noqa: E402


class ProtocolTests(unittest.TestCase):
    """Every adapter module satisfies the protocol."""

    def test_every_adapter_module(self):
        """Each listed adapter imports, names itself and uses a WS02 profile."""
        for name in adapters.NAMES:
            module = adapters.get(name)
            self.assertEqual(module.name, name)
            self.assertIsInstance(module.ADAPTER, base.Adapter)
            for attr in ("discover", "read", "render"):
                self.assertTrue(callable(getattr(module, attr)), f"{name}.{attr}")
            self.assertIn(module.ADAPTER.profile, base.PROFILES, name)

    def test_every_adapter_fills_region_files_in_full(self):
        """WS27 Design 7: each adapter names its region-file default, and it is full until a proof exists.

        No adapter models its app's runtime lookup, so none is proven to fall
        back to the base language; moving one to "base" needs a proof recorded
        in docs/VARIETY_FALLBACK.md and this test changed with it.
        """
        for name in adapters.NAMES:
            with self.subTest(adapter=name):
                self.assertEqual(adapters.get(name).variety_fallback_default, base.VARIETY_FALLBACK_FULL)

    def test_unknown_adapter(self):
        """get() refuses names outside the list."""
        with self.assertRaises(KeyError):
            adapters.get("os")


if __name__ == "__main__":
    unittest.main()
