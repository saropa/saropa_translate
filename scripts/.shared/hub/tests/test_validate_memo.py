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

import json  # noqa: E402
import os  # noqa: E402
import sqlite3  # noqa: E402
import tempfile  # noqa: E402
import time  # noqa: E402
import unittest  # noqa: E402
from unittest import mock  # noqa: E402

from hub.health import catalogs  # noqa: E402
from hub.health import project as health_project  # noqa: E402
from hub.spans import brand_list  # noqa: E402
from hub.validate import HARD, ValidateContext, loops, memo, validate  # noqa: E402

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


# One text with a warning only (left in English) beside the hard and clean ones: the full record must keep both kinds.
SOFT_TEXT = ("Open the file", "Open the file")
# Texts around the word-loop pre-check: loops in several scripts and letter cases, near misses, and short texts.
LOOP_TEXTS = (
    "", "a", "go go", "go go go", "Go, go, GO!", "one two one two one two", "a b c a b c a b c", "go go gone",
    "ſo so so", "İz iz iz", "Σας σας σας", "ς σ Σ", "µ μ Μ", "बटन बटन बटन", "บันทึก บันทึก บันทึก",
    "000 000 000", "{name} {name} {name}", "no repeats here at all", "Knock knock! Who is there?",
)


class FullRecordTests(unittest.TestCase):
    """The record of every finding, and the catalog read that uses it (owner report 2026-12-23)."""

    def setUp(self):
        """A small project and a record file of its own."""
        self._tmp = tempfile.TemporaryDirectory(prefix="saropa_full_memo_test_")
        base = Path(self._tmp.name)
        self.path = base / memo.FILE_NAME
        self.project = base / "my_app"
        (self.project / "lib" / "l10n").mkdir(parents=True)
        (self.project / "pubspec.yaml").write_text("name: my_app\n", encoding="utf-8")
        self._write("en", {"hello": "Hello {name}", "open": "Open the file"})
        self._write("de", {"hello": "Hallo", "open": "Datei Datei öffnen"})
        self._write("fr", {"hello": "Bonjour {name}", "open": "Ouvrir le fichier"})
        self.found = health_project.find(base / "hub", self.project, register=False)

    def tearDown(self):
        """Remove the temp folders."""
        self._tmp.cleanup()

    def _write(self, tag, texts):
        """One ARB file."""
        body = json.dumps({"@@locale": tag, **texts}, ensure_ascii=False)
        (self.project / "lib" / "l10n" / f"app_{tag}.arb").write_text(body, encoding="utf-8")

    def _read(self):
        """One catalog read as a new process does it: own record object, stored per-file results not used."""
        counting = _Counting()
        with mock.patch.dict(memo._shared, clear=True), mock.patch.object(memo, "_cache_path", lambda: self.path), \
                mock.patch("hub.validate.validate", counting):
            judged = catalogs.read(self.found.folder, self.found.config, previous={}, incremental=False)
            memo.shared_full().close()
        return [pair.result for pair in judged.pairs], counting.calls

    def test_full_record_returns_what_validate_returns(self):
        """Hard and soft findings come back from the file as the validators made them, and are not judged again."""
        counting = _Counting()
        m = memo.FullMemo(self.path, counting)
        for text in (BROKEN, CLEAN, SOFT_TEXT):
            self.assertEqual(m.judge(*text, DE), validate(*text, DE))
        self.assertTrue(any(f.severity != HARD for f in validate(*SOFT_TEXT, DE)), "the fixture needs a warning")
        m.close()
        second = _Counting()
        again = memo.FullMemo(self.path, second)
        for text in (BROKEN, CLEAN, SOFT_TEXT):
            self.assertEqual(again.judge(*text, DE), validate(*text, DE))
        self.assertEqual(second.calls, 0)
        # Without the larger page cache a cold project check read its own record from disk a million times.
        self.assertEqual(again._db.execute("PRAGMA cache_size").fetchone()[0], -memo.PAGE_CACHE_KB)
        # The hard record lives in its own table: it must not be answered with the full one's warnings.
        hard_count = _Counting()
        hard = memo.HardMemo(self.path, hard_count)
        self.assertEqual(hard.hard(*SOFT_TEXT, DE), [f for f in validate(*SOFT_TEXT, DE) if f.severity == HARD])
        self.assertEqual(hard_count.calls, 1)
        hard.close()
        again.close()

    def test_a_second_catalog_read_judges_nothing_until_a_file_changes(self):
        """The next command reads the verdicts back; an edited text alone is judged again."""
        first, calls = self._read()
        self.assertEqual(calls, 4)
        second, calls = self._read()
        self.assertEqual(calls, 0)
        self.assertEqual(second, first)
        self._write("de", {"hello": "Hallo {name}", "open": "Datei Datei öffnen"})
        third, calls = self._read()
        self.assertEqual(calls, 1)
        self.assertNotEqual(third, first)

    def test_a_read_that_stops_part_way_gives_no_result_and_the_next_one_is_complete(self):
        """Nothing partial is returned as a check; the next run judges only what was left."""
        complete, total = self._read()
        self.path.unlink()
        seen = []

        def stops(english, value, ctx):
            """Judge two texts, then stop as a killed or failing run would."""
            if len(seen) == 2:
                raise KeyboardInterrupt
            seen.append(value)
            return validate(english, value, ctx)

        with mock.patch.dict(memo._shared, clear=True), mock.patch.object(memo, "_cache_path", lambda: self.path), \
                mock.patch("hub.validate.validate", stops), mock.patch.object(memo, "FLUSH_SECONDS", 0):
            with self.assertRaises(KeyboardInterrupt):
                catalogs.read(self.found.folder, self.found.config, previous={}, incremental=False)
            memo.shared_full().close()
        again, calls = self._read()
        self.assertEqual(calls, total - 2)
        self.assertEqual(again, complete)

    def test_a_stopped_run_keeps_what_it_judged(self):
        """Answers are on disk before the run ends, so a check killed at its limit does not start from nothing."""
        m = memo.FullMemo(self.path, _Counting())
        with mock.patch.object(memo, "FLUSH_SECONDS", 0):
            m.judge(*BROKEN, DE)
        # No flush and no close, as in a killed process: another connection already sees the answer.
        counting = _Counting()
        other = memo.FullMemo(self.path, counting)
        other.judge(*BROKEN, DE)
        self.assertEqual(counting.calls, 0)
        other.close()
        m.close()


# A real second process over one record file. argv: scripts/.shared, record, first text number, count, mode.
_WRITER = """
import os, sys
sys.path.insert(0, sys.argv[1])
sys.path.insert(0, os.path.join(sys.argv[1], 'i18n'))
from pathlib import Path
from hub.validate import ValidateContext, memo, validate
memo.FLUSH_SECONDS = 0
m = memo.FullMemo(Path(sys.argv[2]), validate)
ctx = ValidateContext(locale='de', profile='arb')
first, count = int(sys.argv[3]), int(sys.argv[4])
for n in range(first, first + count):
    m.judge(f'Item {n} {{name}}', f'Ding {n}', ctx)
if sys.argv[5] == 'die':
    # Killed inside a write: a transaction is open, a row is in it, and no code of ours runs again.
    m._db.execute('BEGIN IMMEDIATE')
    m._db.execute("INSERT INTO full (key, found) VALUES (x'00', 'half-written')")
    os._exit(7)
assert m._db is not None, 'the record was switched off'
m.close()
"""


class SafetyTests(unittest.TestCase):
    """Kept verdicts stay right: after a kill, with two writers, and when anything they depend on changes."""

    def setUp(self):
        """A record file of its own."""
        self._tmp = tempfile.TemporaryDirectory(prefix="saropa_memo_safety_")
        self.path = Path(self._tmp.name) / memo.FILE_NAME

    def tearDown(self):
        """Remove the temp folder."""
        self._tmp.cleanup()

    def _start(self, first, count, mode="close"):
        """One writer process; the hub tests block Popen, so the real one kept by ``_hub_env`` is used."""
        argv = [sys.executable, "-B", "-c", _WRITER, str(_SHARED), str(self.path), str(first), str(count), mode]
        return _hub_env.REAL_POPEN(argv)

    def _calls_to_read(self, first, count):
        """How many of the writers' texts have to be judged again, checking every answer on the way."""
        counting = _Counting()
        m = memo.FullMemo(self.path, counting)
        for n in range(first, first + count):
            english, value = f"Item {n} {{name}}", f"Ding {n}"
            self.assertEqual(m.judge(english, value, DE), validate(english, value, DE))
        m.close()
        return counting.calls

    def _integrity(self):
        """SQLite's own check of the file."""
        db = sqlite3.connect(str(self.path))
        try:
            return db.execute("PRAGMA integrity_check").fetchone()[0]
        finally:
            db.close()

    def test_a_writer_killed_inside_a_write_leaves_a_usable_record(self):
        """Committed answers stay, the half-written row is gone, and the next run writes as before."""
        self.assertEqual(self._start(0, 20, "die").wait(timeout=120), 7)
        self.assertEqual(self._integrity(), "ok")
        self.assertEqual(self._calls_to_read(0, 20), 0)
        db = sqlite3.connect(str(self.path))
        try:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM full WHERE found = 'half-written'").fetchone()[0], 0)
        finally:
            db.close()
        self.assertEqual(self._calls_to_read(20, 5), 5)
        self.assertEqual(self._calls_to_read(20, 5), 0)

    def test_two_writers_at_once_keep_both_sets(self):
        """Neither corrupts the other or is switched off (each asserts that before it ends)."""
        # The file is made first: the two then only compete for writes, as two checks do on a project.
        memo.FullMemo(self.path, validate).close()
        writers = [self._start(0, 150), self._start(1000, 150)]
        self.assertEqual([w.wait(timeout=120) for w in writers], [0, 0])
        self.assertEqual(self._integrity(), "ok")
        self.assertEqual(self._calls_to_read(0, 150), 0)
        self.assertEqual(self._calls_to_read(1000, 150), 0)

    def test_a_locked_record_does_not_block_or_change_an_answer(self):
        """Another process holding the write lock past the wait: this one goes on without the record."""
        memo.FullMemo(self.path, validate).close()
        holder = sqlite3.connect(str(self.path), isolation_level=None)
        holder.execute("BEGIN IMMEDIATE")
        try:
            with mock.patch.object(memo, "BUSY_TIMEOUT_S", 0), mock.patch.object(memo, "FLUSH_SECONDS", 0):
                m = memo.FullMemo(self.path, validate)
                self.assertEqual(m.judge(*BROKEN, DE), validate(*BROKEN, DE))
                self.assertEqual(m.judge(*CLEAN, DE), validate(*CLEAN, DE))
                m.close()
        finally:
            holder.execute("ROLLBACK")
            holder.close()

    def test_a_change_of_text_english_or_settings_is_judged_again(self):
        """Every input of a verdict is in its key."""
        counting = _Counting()
        m = memo.FullMemo(self.path, counting)
        m.judge(*BROKEN, DE)
        changed = [
            ("Hello {name}", "Hallo du", DE),
            ("Hi {name}", "Hallo", DE),
            (*BROKEN, ValidateContext(locale="de", profile="arb", dnt_terms=("Hallo",))),
            (*BROKEN, ValidateContext(locale="de", profile="arb", parity_exception=True)),
            (*BROKEN, ValidateContext(locale="de", profile="generic")),
        ]
        for english, value, ctx in changed:
            before = counting.calls
            m.judge(english, value, ctx)
            self.assertEqual(counting.calls, before + 1, (english, value, ctx))
        m.close()

    def test_a_brand_list_change_in_the_same_process_is_judged_again(self):
        """A long-running process (MCP server) must not answer from the list as it was when it first asked."""
        counting = _Counting()
        m = memo.FullMemo(self.path, counting)
        ctx = ValidateContext(locale="de", profile="arb", project="my_app")
        m.judge(*CLEAN, ctx)
        accepted = []
        with mock.patch.object(brand_list, "fingerprint", lambda *a, **k: "\n".join(accepted)):
            accepted.append("Hallo")
            # What every in-process write of a settings file calls.
            brand_list.forget_stamps()
            m.judge(*CLEAN, ctx)
        self.assertEqual(counting.calls, 2)
        m.close()

    def test_other_validator_code_empties_the_full_record_too(self):
        """A new rules version drops every kept verdict."""
        m = memo.FullMemo(self.path, validate)
        m.judge(*BROKEN, DE)
        m.close()
        counting = _Counting()
        with mock.patch.object(memo, "fingerprint", lambda: "newer code"):
            again = memo.FullMemo(self.path, counting)
            again.judge(*BROKEN, DE)
            again.close()
        self.assertEqual(counting.calls, 1)


class LoopPrecheckTests(unittest.TestCase):
    """The word-count pre-check of ``validate.loops`` never changes an answer."""

    def test_same_answers_as_the_pattern_alone(self):
        """Each text gives the findings it gave when the word pattern ran on everything."""
        for english in ("Go now", "Go go go", "Knock knock!"):
            for value in LOOP_TEXTS:
                fast = (loops.check(english, value), loops.run_span(english, value))
                with mock.patch.object(loops, "_may_loop", lambda text: True):
                    slow = (loops.check(english, value), loops.run_span(english, value))
                self.assertEqual(fast, slow, (english, value))

    def test_the_pattern_is_not_run_on_text_without_a_thrice_said_word(self):
        """Counting words answers these; the backtracking pattern is not reached."""
        pattern = mock.MagicMock(wraps=loops._word_loop())
        with mock.patch.object(loops, "_word_loop", lambda: pattern):
            loops.check("Open the file now", "Die Datei jetzt öffnen und die Datei lesen")
        self.assertEqual(pattern.search.call_count + pattern.finditer.call_count, 0)


if __name__ == "__main__":
    unittest.main()
