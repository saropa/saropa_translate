"""``holding``: status, save and set-aside (docs/contracts/holding.v1.md).

Temp project and hub folders only; no model runs. The write goes through the
same audit and ``commit_value`` as a run, so it also needs the project's approval.
"""
from __future__ import annotations

import dataclasses
import json
import sys
import tempfile
import unittest
from pathlib import Path

# Cache isolation first (repo rule), then the hub test environment.
_SHARED = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(_SHARED / "i18n" / "tests"))
import _isolation  # noqa: E402,F401
import _hub_env  # noqa: E402,F401  (after _isolation)

sys.path.insert(0, str(_hub_env.fixture_dir("write")))
import write_project as wp  # noqa: E402
from hub.cli import holding as holding_cli  # noqa: E402
from hub.l10n import configure  # noqa: E402
from hub.translate import holding_store as hs, runner  # noqa: E402
from hub.write.commit import open_runs  # noqa: E402

ENGLISH = {"a": "Open {0}", "b": "Save"}
PROVENANCE = dataclasses.asdict(runner.engine_provenance("m:1", None, "10"))


class _Case(unittest.TestCase):
    """A project with one German value, registered in a temp hub folder."""

    @classmethod
    def setUpClass(cls):
        """English messages regardless of the machine's locale."""
        configure(locale="en")

    def setUp(self):
        """The temp folders; the project is registered but not approved."""
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name)
        self.hub = self.tmp / "hub"
        self.project = wp.make_project(self.tmp, ENGLISH, {"de": {"b": "Speichern"}})
        self.name = wp.approve(self.hub, self.project, approved=False)

    def tearDown(self):
        """Remove the temp folders."""
        self._tmp.cleanup()

    def cli(self, *args):
        """Run ``holding`` for the project; returns (exit code, stdout, stderr)."""
        return wp.run_cli(holding_cli, ["--settings-dir", str(self.hub), self.name, *args,
                                        "--backup-root", str(self.tmp / "backups")])

    def leave(self, key="a", value="Offnen {0}"):
        """Leave one answer waiting, as a stopped run would."""
        store = hs.HoldingStore.open(self.hub, self.name)
        store.stage([hs.StagedAnswer(run_id="old", writer="run", resource="l10n/bundle.l10n.de.json",
                                     resource_name="bundle", key=key, locale="de", english=ENGLISH[key], previous=None,
                                     value=value, provenance=PROVENANCE, model="m:1", prompt_version="10")])
        return store


class StatusTests(_Case):
    """The read-only status."""

    def test_no_file_reads_as_zero_and_creates_nothing(self):
        """A project no run has translated has no holding file; the status makes none."""
        code, out, _err = self.cli("--json")
        doc = json.loads(out)
        self.assertEqual((code, doc["schema"], doc["waiting"], doc["held"], doc["error"]), (0, "holding.v1", [], [], None))
        self.assertFalse(Path(doc["file"]).exists())

    def test_waiting_text_is_listed(self):
        """A left answer shows with its language and text ID."""
        self.leave()
        _code, out, _err = self.cli("--json")
        doc = json.loads(out)
        self.assertEqual([(w["key"], w["locale"]) for w in doc["waiting"]], [("a", "de")])
        self.assertEqual(doc["counts"]["pending"], 1)

    def test_damaged_file_is_part_of_the_document(self):
        """A file that cannot be read gives holding_damaged with its path, and exit 0 for the document."""
        store = self.leave()
        store.path.write_bytes(b"garbage" * 40)
        code, out, _err = self.cli("--json")
        doc = json.loads(out)
        self.assertEqual((code, doc["error"]["code"], doc["error"]["file"]), (0, "holding_damaged", str(store.path)))

    def test_damaged_file_in_text_form_fails_with_the_fix(self):
        """Without --json the exit code is failed and the message names the file and Set Aside."""
        store = self.leave()
        store.path.write_bytes(b"garbage" * 40)
        code, _out, err = self.cli()
        self.assertEqual(code, 1)
        self.assertIn(str(store.path), err)


class WriteTests(_Case):
    """``--write``."""

    def test_refused_while_changes_are_not_allowed(self):
        """Saving writes the project, so the approval applies; nothing is written."""
        self.leave()
        code, _out, _err = self.cli("--write", "--json")
        self.assertEqual(code, 2)
        self.assertNotIn("a", wp.locale_values(self.project, "de"))

    def test_saves_and_names_the_backup_run(self):
        """An approved project gets its waiting text, with a run Undo can restore."""
        wp.approve(self.hub, self.project)
        store = self.leave()
        code, out, _err = self.cli("--write", "--json")
        doc = json.loads(out)
        self.assertEqual(code, 0)
        self.assertEqual([o["outcome"] for o in doc["outcomes"]], [runner.WRITTEN])
        self.assertTrue(doc["backup_run"])
        self.assertEqual(wp.locale_values(self.project, "de")["a"], "Offnen {0}")
        self.assertEqual(store.counts()[hs.MIGRATED], 1)
        # The command ended its backup run itself.
        self.assertEqual(open_runs(), ())

    def test_nothing_waiting_writes_nothing(self):
        """No waiting text: no backup run is named and the file is untouched."""
        wp.approve(self.hub, self.project)
        _code, out, _err = self.cli("--write", "--json")
        doc = json.loads(out)
        self.assertEqual((doc["outcomes"], doc["backup_run"]), ([], None))


class SetAsideTests(_Case):
    """``--set-aside``."""

    def test_damaged_file_is_renamed_never_deleted(self):
        """The old file is kept under another name and the status is clean afterwards."""
        store = self.leave()
        store.path.write_bytes(b"garbage" * 40)
        code, out, _err = self.cli("--set-aside", "--json")
        doc = json.loads(out)
        self.assertEqual(code, 0)
        self.assertTrue(Path(doc["moved_to"]).exists())
        self.assertIsNone(doc["error"])
        self.assertFalse(store.path.exists())

    def test_no_file_says_so(self):
        """With no holding file nothing moves."""
        _code, out, _err = self.cli("--set-aside", "--json")
        self.assertIsNone(json.loads(out)["moved_to"])


if __name__ == "__main__":
    unittest.main()
