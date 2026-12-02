"""The real SET_USER_ENV writer against the real HKCU registry, on a throwaway variable only.

Windows only. The variable name is random (SAROPA_TRANSLATE_TEST_<hex>), never OLLAMA_MODELS or any
real variable, and it is removed in a finally block even when an assertion fails.
"""
from __future__ import annotations

import sys
from pathlib import Path

# Cache isolation first (repo rule), then the hub test environment.
_TESTS = Path(__file__).resolve().parent
sys.path.insert(0, str(_TESTS.parents[1] / "i18n" / "tests"))
import _isolation  # noqa: E402,F401
sys.path.insert(0, str(_TESTS))
import _hub_env  # noqa: E402,F401  (after _isolation)

import unittest  # noqa: E402
import uuid  # noqa: E402

from hub.setup import WindowsEnvWriter  # noqa: E402


@unittest.skipUnless(sys.platform == "win32", "writes HKCU Environment: Windows only")
class WindowsEnvWriterRegistryTests(unittest.TestCase):
    """set_user round trip through the registry."""

    def test_set_user_writes_and_reads_back_a_throwaway_variable(self):
        """The writer stores the value in HKCU Environment; the test deletes it afterwards."""
        import winreg
        # Random suffix: parallel runs never collide and no real variable can match the prefix.
        name = "SAROPA_TRANSLATE_TEST_" + uuid.uuid4().hex[:12].upper()
        # Hard guard: the test can never write a real variable even if the prefix above is edited.
        self.assertTrue(name.startswith("SAROPA_TRANSLATE_TEST_"))
        try:
            WindowsEnvWriter().set_user(name, r"C:\saropa-translate-test")
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, "Environment", 0, winreg.KEY_READ) as key:
                value, kind = winreg.QueryValueEx(key, name)
            self.assertEqual(value, r"C:\saropa-translate-test")
            self.assertEqual(kind, winreg.REG_SZ)
        finally:
            # Always remove the throwaway variable, even after a failed assertion.
            try:
                with winreg.OpenKey(winreg.HKEY_CURRENT_USER, "Environment", 0,
                                    winreg.KEY_SET_VALUE) as key:
                    winreg.DeleteValue(key, name)
            except FileNotFoundError:
                # Never written (the writer failed before the registry call): nothing to remove.
                pass

    def test_overlay_reads_the_value_the_writer_just_wrote(self):
        """Re-check: the live overlay sees the new value at once (no stale snapshot)."""
        import winreg
        from hub.pc_profile.probes_windows import overlay_live_user_env
        name = "SAROPA_TRANSLATE_TEST_" + uuid.uuid4().hex[:12].upper()
        try:
            WindowsEnvWriter().set_user(name, "one")
            # filter_env keeps only copyable names; the throwaway name has no credential marker.
            fresh = overlay_live_user_env({"environment": {"user": {}}})
            self.assertEqual(fresh["environment"]["user"].get(name), "one")
        finally:
            try:
                with winreg.OpenKey(winreg.HKEY_CURRENT_USER, "Environment", 0,
                                    winreg.KEY_SET_VALUE) as key:
                    winreg.DeleteValue(key, name)
            except FileNotFoundError:
                pass


if __name__ == "__main__":
    unittest.main()
