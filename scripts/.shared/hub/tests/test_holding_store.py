"""The holding database (``hub.translate.holding_store``): rows, states, damage and set-aside.

Everything runs on temp folders; no project file and no model is involved.
"""
from __future__ import annotations

import contextlib
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path

# Cache isolation first (repo rule), then the hub test environment.
_SHARED = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(_SHARED / "i18n" / "tests"))
import _isolation  # noqa: E402,F401
import _hub_env  # noqa: E402,F401  (after _isolation)

from hub.translate import holding_store as hs  # noqa: E402

PROVENANCE = {"tier": "local_model", "engine": "ollama", "model": "m", "model_digest": None, "prompt_version": "10",
              "validator_version": "14", "actor": "engine"}


def answer(key="a", value="Offen", **over) -> hs.StagedAnswer:
    """One staged answer for a German text."""
    fields = dict(run_id="run-1", writer="run", resource="l10n/app_de.json", resource_name="app", key=key, locale="de",
                  english="Open", previous=None, value=value, provenance=PROVENANCE, model="m:1", prompt_version="10")
    fields.update(over)
    return hs.StagedAnswer(**fields)


class _Case(unittest.TestCase):
    """A store in a temp hub folder."""

    def setUp(self):
        """The temp folder and an opened store."""
        self._tmp = tempfile.TemporaryDirectory()
        self.hub = Path(self._tmp.name)
        self.store = hs.HoldingStore.open(self.hub, "synthetic")

    def tearDown(self):
        """Remove the temp folder."""
        self._tmp.cleanup()


class RowTests(_Case):
    """Staging, states and counts."""

    def test_stage_then_read_back(self):
        """A staged answer is pending, owned by this process, with its hash of the English."""
        [row_id] = self.store.stage([answer()])
        row = self.store.get(row_id)
        self.assertEqual((row.state, row.value, row.key), (hs.PENDING, "Offen", "a"))
        self.assertEqual(row.provenance["model"], "m")
        self.assertEqual([r.id for r in self.store.pending(mine_only=True)], [row_id])

    def test_a_newer_answer_supersedes_the_open_one(self):
        """Only the newest answer of a text may ever be written."""
        [first] = self.store.stage([answer(value="Offen")])
        [second] = self.store.stage([answer(value="Öffnen")])
        self.assertEqual(self.store.get(first).state, hs.SUPERSEDED)
        self.assertEqual(self.store.get(second).state, hs.PENDING)
        self.assertEqual(self.store.counts()[hs.SUPERSEDED], 1)

    def test_verdicts_move_a_row_between_states(self):
        """Held keeps its findings and way out; migrated clears them."""
        [row_id] = self.store.stage([answer()])
        self.store.set_verdict(row_id, hs.HELD, "14", [{"check_id": "loop.echo"}], [], "repeated_words", hs.REPAIR, "Offen")
        row = self.store.get(row_id)
        self.assertEqual((row.state, row.way_out, row.suggestion, row.hard), (hs.HELD, hs.REPAIR, "Offen", [{"check_id": "loop.echo"}]))
        self.assertEqual([r.id for r in self.store.held()], [row_id])
        # Judged by validator 14: not older than 14, so not due for a new judgment.
        self.assertEqual(self.store.held(validator_older_than="14"), [])
        self.assertEqual([r.id for r in self.store.held(validator_older_than="15")], [row_id])
        self.store.set_migrated(row_id)
        self.assertEqual((self.store.get(row_id).state, self.store.get(row_id).way_out), (hs.MIGRATED, None))

    def test_prune_keeps_held_and_waiting(self):
        """Finished rows older than the limit go; held and waiting rows always stay."""
        ids = self.store.stage([answer("a"), answer("b"), answer("c")])
        self.store.set_migrated(ids[0])
        self.store.set_verdict(ids[1], hs.HELD, "14", [], [], "x", hs.RETRY)
        # A limit of zero days makes every finished row old.
        self.assertEqual(self.store.prune(keep_days=-1), 1)
        self.assertIsNone(self.store.get(ids[0]))
        self.assertIsNotNone(self.store.get(ids[1]))
        self.assertIsNotNone(self.store.get(ids[2]))


class DamageTests(_Case):
    """A file that cannot be read is an error that names it, never a silent loss."""

    def test_garbage_file_raises_with_its_path(self):
        """A file that is not a database raises HoldingError carrying the path."""
        self.store.path.write_bytes(b"not a database at all, just text" * 10)
        with self.assertRaises(hs.HoldingError) as caught:
            self.store.counts()
        self.assertEqual(caught.exception.path, self.store.path)

    def test_newer_version_is_refused(self):
        """A file made by a newer build is never guessed at."""
        # closing: the connection's own context manager only commits, and Windows keeps the file locked.
        with contextlib.closing(sqlite3.connect(self.store.path)) as db:
            db.execute(f"PRAGMA user_version = {hs.VERSION + 1}")
        with self.assertRaises(hs.HoldingError) as caught:
            self.store.counts()
        self.assertIn("newer version", caught.exception.detail)

    def test_set_aside_renames_and_a_new_file_starts(self):
        """The damaged file is kept under another name and the next open starts empty."""
        self.store.stage([answer()])
        moved = self.store.set_aside()
        self.assertTrue(moved.exists())
        self.assertFalse(self.store.path.exists())
        fresh = hs.HoldingStore.open(self.hub, "synthetic")
        self.assertEqual(sum(fresh.counts().values()), 0)

    def test_project_name_that_is_not_a_file_name(self):
        """A path-like project name cannot make a path outside the holding folder."""
        with self.assertRaises(hs.HoldingError):
            hs.path_for(self.hub, "../x")

    def test_at_creates_nothing_until_used(self):
        """``at`` only names the file; the first use creates it (a refused run leaves nothing behind)."""
        other = hs.HoldingStore.at(self.hub, "other")
        self.assertFalse(other.path.exists())
        other.stage([answer()])
        self.assertTrue(other.path.exists())


if __name__ == "__main__":
    unittest.main()
