"""Folder rows (``hub.engines.folders``) and the OLLAMA_MODELS setter (``hub.engines.model_env``).

Read-only readers run on temp folders; the setter runs on an in-memory fake. The real user variable is never
read or written (the cache isolation import comes first, per the repo rule).
"""
from __future__ import annotations

import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

# Cache isolation first (repo rule), then the hub test environment.
_SHARED = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(_SHARED / "i18n" / "tests"))
import _isolation  # noqa: E402,F401
import _hub_env  # noqa: E402,F401  (after _isolation)

from hub.engines import folders, model_env  # noqa: E402
from hub.pc_profile.live import FakeResources  # noqa: E402


class FakeEnv:
    """An in-memory user variable: stands in for the registry."""

    def __init__(self, value=None, fail=False):
        self.value, self.fail = value, fail

    def get(self):
        return self.value

    def put(self, value):
        if self.fail:
            raise OSError("refused")
        self.value = value

    def remove(self):
        if self.fail:
            raise OSError("refused")
        self.value = None


class FolderRowTests(unittest.TestCase):
    def test_size_free_and_missing(self):
        with tempfile.TemporaryDirectory() as tmp:
            (Path(tmp) / "a").mkdir()
            (Path(tmp) / "a" / "f.bin").write_bytes(b"x" * 2000)
            rows = folders.read([("one", Path(tmp)), ("gone", Path(tmp) / "nope")], FakeResources())
        one, gone = rows
        self.assertEqual((one["exists"], one["size_bytes"]), (True, 2000))
        self.assertEqual(one["size_text"], "2 KB")
        self.assertIsNotNone(one["free_text"])
        # A missing folder has no size but still reports its drive's free space.
        self.assertEqual((gone["exists"], gone["size_bytes"]), (False, None))
        self.assertIsNotNone(gone["free_text"])

    def test_same_id_read_once(self):
        with tempfile.TemporaryDirectory() as tmp:
            rows = folders.read([("x", tmp), ("x", tmp)], FakeResources())
        self.assertEqual(len(rows), 1)


def _there(_folder: str) -> bool:
    """A folder test that says every folder exists (the setter's seam; no real folder is needed)."""
    return True


class ModelEnvTests(unittest.TestCase):
    def test_set_returns_previous_and_undo_restores(self):
        env = FakeEnv(r"C:\old")
        done = model_env.set_folder(env, r"D:\new", True, exists=_there)
        self.assertEqual((done["ok"], done["changed"], done["previous"]), (True, True, r"C:\old"))
        self.assertEqual(env.value, r"D:\new")
        back = model_env.undo(env, r"D:\new", r"C:\old", True)
        self.assertTrue(back["ok"])
        self.assertEqual(env.value, r"C:\old")

    def test_undo_to_unset(self):
        env = FakeEnv()
        model_env.set_folder(env, r"D:\new", True, exists=_there)
        self.assertTrue(model_env.undo(env, r"D:\new", "", True)["ok"])
        self.assertIsNone(env.value)

    def test_undo_refused_after_a_later_change(self):
        env = FakeEnv(r"E:\later")
        result = model_env.undo(env, r"D:\new", r"C:\old", True)
        self.assertEqual((result["ok"], result["code"]), (False, "changed"))
        self.assertEqual(env.value, r"E:\later")

    def test_default_clears_and_same_value_is_unchanged(self):
        env = FakeEnv(r"D:\new")
        self.assertFalse(model_env.set_folder(env, r"d:\NEW\\", True, exists=_there)["changed"])
        cleared = model_env.clear(env, True)
        self.assertEqual((cleared["changed"], cleared["previous"]), (True, r"D:\new"))
        self.assertIsNone(env.value)
        self.assertFalse(model_env.clear(env, True)["changed"])

    def test_refusals(self):
        self.assertEqual(model_env.set_folder(FakeEnv(), "rel", True)["code"], "not_absolute")
        self.assertEqual(model_env.set_folder(FakeEnv(), r"D:\x", False)["code"], "not_supported")
        self.assertEqual(model_env.set_folder(FakeEnv(fail=True), r"D:\x", True, exists=_there)["code"], "write_failed")

    def test_missing_folder_is_refused_before_anything_is_saved(self):
        """A path that does not exist is refused with not_found and the variable is left alone."""
        env = FakeEnv(r"C:\old")
        done = model_env.set_folder(env, r"D:\nowhere", True, exists=lambda _p: False)
        self.assertEqual((done["ok"], done["code"]), (False, "not_found"))
        self.assertEqual(env.value, r"C:\old")

    def test_a_real_folder_passes_the_default_test(self):
        """The default folder test is the real one: an existing temp folder is accepted."""
        with tempfile.TemporaryDirectory() as tmp:
            done = model_env.set_folder(FakeEnv(), tmp, True)
        self.assertTrue(done["ok"], done)

    def test_expand_spelling_is_the_same_folder(self):
        """A %VAR% value (REG_EXPAND_SZ) and the expanded folder are the same, so nothing changes."""
        with tempfile.TemporaryDirectory() as tmp, mock.patch.dict(os.environ, {"SAROPA_TEST_MODELS": tmp}):
            env = FakeEnv("%SAROPA_TEST_MODELS%")
            # os.path.expandvars reads %VAR% on Windows only; elsewhere the $VAR spelling is the equivalent.
            env.value = "%SAROPA_TEST_MODELS%" if os.name == "nt" else "$SAROPA_TEST_MODELS"
            done = model_env.set_folder(env, tmp, True)
        self.assertEqual((done["ok"], done["changed"]), (True, False))


if __name__ == "__main__":
    unittest.main()
