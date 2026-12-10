"""The kept record of hard findings (``hub.validate.memo``).

Why these tests: Run > Review spun for ten minutes and more on contacts because three of its commands each
ran every validator over every stored text (owner report 2026-12-08). The record makes an unchanged text
judged once. It must never serve a wrong answer: it must agree with ``validate``, answer a second process
without judging again, forget answers made by other validator code, and fall back to the validators when
its file cannot be used. And ``levels list`` and ``levels preview`` must give the same rows with it.
"""
from __future__ import annotations

import sys
from pathlib import Path

# Cache isolation first (repo rule), then the hub test environment.
_SHARED = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(_SHARED / "i18n" / "tests"))
import _isolation  # noqa: E402,F401
import _hub_env  # noqa: E402,F401  (after _isolation)

import os  # noqa: E402
import sqlite3  # noqa: E402
import tempfile  # noqa: E402
import time  # noqa: E402
import unittest  # noqa: E402
from unittest import mock  # noqa: E402

from hub.validate import HARD, ValidateContext, memo, validate  # noqa: E402

DE = ValidateContext(locale="de", profile="arb")
# One text with a hard finding (the placeholder is lost) and one clean text.
BROKEN = ("Hello {name}", "Hallo")
CLEAN = ("Hello {name}", "Hallo {name}")


class _Counting:
    """``validate`` that counts its calls, so a test can tell an answer read back from one worked out."""

    def __init__(self):
        """No calls yet."""
        self.calls = 0

    def __call__(self, english, value, ctx):
        """Count, then judge for real."""
        self.calls += 1
        return validate(english, value, ctx)


class MemoTests(unittest.TestCase):
    """The record on its own."""

    def setUp(self):
        """A fresh record file per test."""
        self._tmp = tempfile.TemporaryDirectory(prefix="saropa_memo_test_")
        self.path = Path(self._tmp.name) / memo.FILE_NAME

    def tearDown(self):
        """Remove the temp folder."""
        self._tmp.cleanup()

    def _hard(self, english, value, ctx=DE):
        """The validators' own hard findings, the answer the record must give."""
        return [f for f in validate(english, value, ctx) if f.severity == HARD]

    def test_agrees_with_validate_and_a_second_process_reads_it_back(self):
        """Same findings as validate; a new record over the same file judges nothing again."""
        first = _Counting()
        m = memo.HardMemo(self.path, first)
        self.assertEqual(m.hard(*BROKEN, DE), self._hard(*BROKEN))
        self.assertEqual(m.hard(*CLEAN, DE), [])
        self.assertTrue(self._hard(*BROKEN), "the fixture text must have a hard finding")
        m.close()
        second = _Counting()
        again = memo.HardMemo(self.path, second)
        self.assertEqual(again.hard(*BROKEN, DE), self._hard(*BROKEN))
        self.assertEqual(again.hard(*CLEAN, DE), [])
        # Both answers came from the file: the validators did not run in the "second process".
        self.assertEqual(second.calls, 0)
        self.assertEqual(again.hits, 2)
        again.close()

    def test_each_input_is_part_of_the_key(self):
        """Another locale, value, English or rejected value is judged, never answered from a neighbor."""
        counting = _Counting()
        m = memo.HardMemo(self.path, counting)
        m.hard(*BROKEN, DE)
        m.hard(*BROKEN, ValidateContext(locale="fr", profile="arb"))
        m.hard("Hello {name}!", "Hallo", DE)
        m.hard(*BROKEN, ValidateContext(locale="de", profile="arb", known_bad_values=frozenset({"Hallo"})))
        self.assertEqual(counting.calls, 4)
        # A rejected value is a hard finding only under the context that names it.
        self.assertNotEqual(m.hard(*BROKEN, ValidateContext(locale="de", profile="arb",
                                                            known_bad_values=frozenset({"Hallo"}))),
                            m.hard(*BROKEN, DE))
        m.close()

    def test_other_validator_code_empties_the_record(self):
        """A record stamped by other code is emptied, so its answers are never served."""
        m = memo.HardMemo(self.path, _Counting())
        m.hard(*BROKEN, DE)
        m.close()
        # Closed by hand: sqlite3's "with" only commits, and an open file cannot be removed on Windows.
        db = sqlite3.connect(str(self.path))
        db.execute("UPDATE meta SET v = 'older code' WHERE k = 'fingerprint'")
        db.commit()
        db.close()
        counting = _Counting()
        again = memo.HardMemo(self.path, counting)
        again.hard(*BROKEN, DE)
        self.assertEqual(counting.calls, 1)
        again.close()

    def test_an_unusable_file_falls_back_to_the_validators(self):
        """A folder where the file should be: no record, the same answers, nothing raised."""
        self.path.mkdir(parents=True)
        counting = _Counting()
        m = memo.HardMemo(self.path, counting)
        self.assertEqual(m.hard(*BROKEN, DE), self._hard(*BROKEN))
        self.assertEqual(m.hard(*BROKEN, DE), self._hard(*BROKEN))
        # Without a record every call is judged.
        self.assertEqual(counting.calls, 2)
        m.close()

    def test_the_shared_record_lives_in_the_isolated_cache_folder(self):
        """Tests never write the real cache: the shared record follows SAROPA_TRANSLATE_CACHE_DIR."""
        path = memo._cache_path()
        # Both sides resolved: target_paths resolves the folder (a short 8.3 temp name would differ otherwise).
        self.assertEqual(path.parent.resolve(), Path(_isolation.CACHE_DIR).resolve())
        # One file per fingerprint, so two Pythons or two copies of the code never empty each other's record.
        self.assertEqual(path.name, f"validate_memo-{memo.fingerprint()[:16]}.sqlite3")

    def test_the_build_of_one_python_release_keeps_the_fingerprint(self):
        """3.14 and 3.14t of one release share a record (owner report 2026-12-10: each emptied the other's)."""
        memo.fingerprint.cache_clear()
        try:
            plain = memo.fingerprint()
            with mock.patch.object(sys, "version", sys.version + " free-threading build"):
                memo.fingerprint.cache_clear()
                self.assertEqual(memo.fingerprint(), plain)
            # Another release can decide a regex or Unicode question differently: its own record.
            with mock.patch.object(memo, "_interpreter", lambda: b"cpython 9.9.9 unicode 99"):
                memo.fingerprint.cache_clear()
                self.assertNotEqual(memo.fingerprint(), plain)
        finally:
            memo.fingerprint.cache_clear()

    def test_prune_removes_only_records_unused_for_a_week(self):
        """Old records (and their side files) go; the open one and a recently used one stay."""
        folder = Path(self._tmp.name)
        keep = folder / "validate_memo-aaaa.sqlite3"
        recent = folder / "validate_memo-bbbb.sqlite3"
        old = [folder / "validate_memo-cccc.sqlite3", folder / "validate_memo-cccc.sqlite3-wal",
               folder / memo.FILE_NAME]
        other = folder / "mt_cache.sqlite3"
        for path in [keep, recent, other, *old]:
            path.write_bytes(b"x")
        weeks_ago = time.time() - (memo.KEEP_DAYS + 1) * 86400
        # The open record and an unrelated cache file are old too: neither may be removed.
        for path in [keep, other, *old]:
            os.utime(path, (weeks_ago, weeks_ago))
        memo._prune(keep)
        self.assertTrue(keep.exists())
        self.assertTrue(recent.exists())
        self.assertTrue(other.exists())
        self.assertFalse(any(path.exists() for path in old))


if __name__ == "__main__":
    unittest.main()
