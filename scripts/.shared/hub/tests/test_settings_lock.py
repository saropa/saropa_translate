"""One writer at a time for the hub files, and the values a settings change accepts.

Why these tests: the extension, the background helper and a console write the
same registry and settings files; without a lock the second write silently
dropped the first, such as a project just left out of background runs. A
number that is not finite is not JSON, so saving one would break every reader.
"""
from __future__ import annotations

import sys
from pathlib import Path

# Cache isolation first (repo rule), then the hub test environment.
_SHARED = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(_SHARED / "i18n" / "tests"))
import _isolation  # noqa: E402,F401
import _hub_env  # noqa: E402,F401  (after _isolation)

import tempfile  # noqa: E402
import threading  # noqa: E402
import unittest  # noqa: E402
from unittest import mock  # noqa: E402

from hub import settings  # noqa: E402
from hub.project_config import _io  # noqa: E402
from hub.settings import lock, register, registry  # noqa: E402


class LockTests(unittest.TestCase):
    """hub.settings.lock."""

    def setUp(self):
        """A temp tool data folder."""
        tmp = tempfile.TemporaryDirectory(prefix="saropa_lock_test_")
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)

    def test_second_writer_is_refused_while_the_first_holds_the_lock(self):
        """Another thread cannot take it, and may once it is released."""
        seen: list[str] = []

        def other():
            """Try to take the lock briefly."""
            try:
                with lock.writing(self.root, timeout=0.1):
                    seen.append("taken")
            except lock.HubBusy:
                seen.append("busy")

        with lock.writing(self.root):
            # The same thread may nest: a writer calling a writer.
            with lock.writing(self.root, timeout=0.1):
                pass
            thread = threading.Thread(target=other)
            thread.start()
            thread.join()
        thread = threading.Thread(target=other)
        thread.start()
        thread.join()
        self.assertEqual(seen, ["busy", "taken"])

    def test_concurrent_changes_are_all_kept(self):
        """Registrations made at the same time all end up in the registry."""
        folders = []
        for i in range(8):
            folder = self.root / f"p{i}"
            folder.mkdir()
            folders.append(folder)
        threads = [threading.Thread(target=register.add, args=(self.root, f), kwargs={"hub_config": True})
                   for f in folders]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
        self.assertEqual([p.name for p in registry.load(self.root)], [f.name for f in folders])


class ReplaceTests(unittest.TestCase):
    """write_json_atomic while a reader holds the file."""

    def test_a_brief_refusal_is_tried_again(self):
        """Windows refuses a replace while the file is read; the next try writes it."""
        with tempfile.TemporaryDirectory(prefix="saropa_replace_test_") as tmp:
            target = Path(tmp) / "a.json"
            real, calls = _io.os.replace, []

            def flaky(source, destination):
                """Refuse once."""
                calls.append(1)
                if len(calls) == 1:
                    raise PermissionError("in use")
                real(source, destination)

            with mock.patch.object(_io.os, "replace", flaky):
                _io.write_json_atomic(target, {"a": 1})
            self.assertEqual((len(calls), _io.read_object(target, label="a")), (2, {"a": 1}))


class FiniteNumberTests(unittest.TestCase):
    """Settings numbers must be finite."""

    def test_infinity_and_nan_are_refused(self):
        """Neither is saved."""
        with tempfile.TemporaryDirectory(prefix="saropa_finite_test_") as tmp:
            for path, value in (("shared.daemon.auto_pause.cpu_pct", float("inf")),
                                ("shared.daemon.auto_pause.cpu_pct", float("nan")),
                                ("shared.limits.max_hours", float("inf"))):
                with self.subTest(path=path, value=value):
                    result = settings.apply_change({"scope": "shared", "path": path, "value": value}, Path(tmp))
                    self.assertEqual(result.status, "invalid")


if __name__ == "__main__":
    unittest.main()
