"""``legacy_import --kind manual_overrides``: the old overrides become a converted file for ``import``."""
from __future__ import annotations

import json
import sys
from pathlib import Path

# Cache isolation first (repo rule), then the hub test environment.
_SHARED = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(_SHARED / "i18n" / "tests"))
import _isolation  # noqa: E402,F401
import _hub_env  # noqa: E402,F401  (after _isolation)

sys.path.insert(0, str(_hub_env.fixture_dir("write")))
sys.path.insert(0, str(_hub_env.fixture_dir("legacy_import")))
import unittest  # noqa: E402

import legacy_source as ls  # noqa: E402

from hub.cli import import_overrides as import_cli  # noqa: E402
from hub.imports import manual_overrides  # noqa: E402
from hub.settings import register  # noqa: E402


class ManualOverridesImportTests(ls.LegacyCase):
    """Six rows: two orphans, one to write, one already there, one text changed since, one unreadable."""

    def converted(self) -> Path:
        """Where the converted file goes."""
        return self.hub / "legacy_import" / self.name / "manual_overrides.import.json"

    def test_source_path_is_the_contacts_path(self):
        """The importer reads the file where contacts keeps it."""
        self.assertEqual(manual_overrides.SOURCE, ls.FILES["overrides"])

    def test_preview_gives_the_real_dry_run_counts_and_writes_nothing(self):
        """The counts come from the import command's own planner; nothing is written anywhere."""
        code, _doc, row = self.only("preview", "manual_overrides")
        self.assertEqual(code, 0)
        self.assertEqual(row["entries"], 6)
        self.assertEqual(row["counts"], {"add": 2, "already": 0, "skipped": 3, "unreadable": 1})
        self.assertTrue(row["dry_run"])
        self.assertEqual({g["reason"] for g in row["groups"]},
                         {"override_orphan", "override_drift", "override_row_unreadable"})
        self.assertFalse(self.converted().exists())
        self.assertFalse((self.hub / "legacy_import").exists())

    def test_left_out_items_explain_themselves(self):
        """What, why and what to do for each; the drift names the text found."""
        _code, _doc, row = self.only("preview", "manual_overrides")
        left_out = [i for i in row["items"] if i["status"] != "add"]
        self.assertEqual(len(left_out), 4)
        for item in left_out:
            self.assertTrue(item["what"] and item["why"] and item["do"], item)
        drift = next(i for i in left_out if i["reason"] == "override_drift")
        self.assertIn("entityAgeGroup (de)", drift["label"])
        self.assertTrue(drift["detail"])

    def test_apply_writes_only_the_converted_file(self):
        """The file holds the five readable rows in the import format; the language files are not touched."""
        project_before = self.project_state()
        code, _doc, row = self.only("apply", "manual_overrides")
        # The one unreadable row is left for a person.
        self.assertEqual(code, 1)
        self.assertTrue(row["applied"])
        self.assertEqual(row["written"], 5)
        self.assertEqual(row["converted_file"], str(self.converted()))
        self.assertEqual(row["next_step"], {"command": "import_overrides", "args": [self.name, str(self.converted())]})
        data = json.loads(self.converted().read_text(encoding="utf-8"))
        self.assertEqual(len(data["overrides"]), 5)
        self.assertEqual(set(data["overrides"][0]), {"locale", "key", "from_value", "new_value", "reason"})
        self.assertEqual(self.project_state(), project_before)

    def test_converted_file_is_taken_in_by_the_import_command(self):
        """The existing command reads the file and plans the same two writes (dry run)."""
        self.only("apply", "manual_overrides")
        import contextlib
        import io

        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = import_cli_main(self, ["--dry-run", "--json"])
        report = json.loads(out.getvalue())
        self.assertEqual(code, 1)
        self.assertEqual(report["counts"].get("apply"), 1)
        self.assertEqual(report["counts"].get("record"), 1)
        self.assertEqual(report["counts"].get("orphan"), 2)

    def test_second_apply_leaves_the_file_as_it_was(self):
        """Idempotent: the same bytes, reported as unchanged."""
        self.only("apply", "manual_overrides")
        first = self.converted().read_bytes()
        mtime = self.converted().stat().st_mtime_ns
        _code, _doc, row = self.only("apply", "manual_overrides")
        self.assertTrue(row["unchanged"])
        self.assertEqual(self.converted().read_bytes(), first)
        self.assertEqual(self.converted().stat().st_mtime_ns, mtime)

    def test_project_that_cannot_be_read_still_converts_and_says_why_counts_are_open(self):
        """Without usable project settings the dry run is blocked with its fix; the rows are still converted."""
        bare = self.tmp / "bare"
        (bare / ".saropa" / "translate").mkdir(parents=True)
        register.add(self.hub, bare, "bare")
        _code, doc, _out, _err = self.run_cli("preview", "--kind", "manual_overrides", project="bare")
        row = self.kind(doc, "manual_overrides")
        self.assertFalse(row["dry_run"])
        self.assertEqual(row["dry_run_blocked"]["reason"], "dry_run_project_unavailable")
        self.assertTrue(row["dry_run_blocked"]["do"])
        self.assertEqual(row["counts"]["add"], 5)

    def test_missing_file_is_reported_in_plain_words(self):
        """No override file: the kind says so, nothing else fails."""
        (Path(self.old) / ls.FILES["overrides"]).unlink()
        self.before = ls.snapshot(self.old)
        code, _doc, row = self.only("apply", "manual_overrides")
        self.assertEqual(code, 0)
        self.assertEqual(row["state"], "missing")
        self.assertFalse(self.converted().exists())

    def test_file_that_is_not_json_is_unreadable_with_its_fix(self):
        """A damaged file is named, with what / why / what to do, and exits 1 on apply."""
        ls.put(self.old, ls.FILES["overrides"], "{not json")
        self.before = ls.snapshot(self.old)
        code, _doc, row = self.only("apply", "manual_overrides")
        self.assertEqual(code, 1)
        self.assertEqual(row["state"], "unreadable")
        file = row["files"][0]
        self.assertEqual(file["reason"], "file_not_json")
        self.assertTrue(file["what"] and file["why"] and file["do"])


def import_cli_main(case: ls.LegacyCase, extra: list[str]) -> int:
    """Run the existing ``import`` command on the converted file, through its own parser."""
    import argparse

    parser = argparse.ArgumentParser()
    parser.add_argument("--settings-dir", default=None)
    import_cli.configure(parser)
    path = case.hub / "legacy_import" / case.name / "manual_overrides.import.json"
    args = parser.parse_args(["--settings-dir", str(case.hub), case.name, str(path), *extra])
    return import_cli.run(args)


if __name__ == "__main__":
    unittest.main()
