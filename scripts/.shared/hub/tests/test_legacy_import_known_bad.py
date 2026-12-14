"""``legacy_import --kind known_bad``: the old known-bad ledger becomes the project's known-bad store."""
from __future__ import annotations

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
import write_project as wp  # noqa: E402

from hub.imports import known_bad  # noqa: E402
from hub.memory._common import StringId  # noqa: E402
from hub.memory.known_bad import KnownBadStore  # noqa: E402

AR = "l10n/bundle.l10n.ar.json"
DE = "l10n/bundle.l10n.de.json"


class KnownBadImportTests(ls.LegacyCase):
    """The ledger of the fixture: 10 records and one line that is not JSON."""

    def test_source_path_is_the_contacts_path(self):
        """The importer reads the file where contacts keeps it."""
        self.assertEqual(known_bad.LEDGER, ls.FILES["ledger"])

    def test_preview_counts_every_line_and_writes_nothing(self):
        """4 new, 1 repeat, 4 left out with their reasons, 1 unreadable line; the target is untouched."""
        project_before = self.project_state()
        code, _doc, row = self.only("preview", "known_bad")
        self.assertEqual(code, 0)
        self.assertEqual(row["entries"], 11)
        self.assertEqual(row["counts"], {"add": 4, "already": 1, "skipped": 4, "unreadable": 1})
        reasons = {g["reason"]: g["count"] for g in row["groups"]}
        self.assertEqual(reasons, {"ledger_line_unreadable": 1, "duplicate_in_source": 1, "locale_not_in_project": 1,
                                   "key_not_in_project": 1, "ledger_withdrawn": 1, "ledger_event_unknown": 1})
        self.assertEqual(self.project_state(), project_before)
        self.assertFalse(KnownBadStore.for_project(self.project.root).path.exists())

    def test_every_left_out_item_says_what_why_and_what_to_do(self):
        """No skipped or unreadable entry is only counted."""
        _code, _doc, row = self.only("preview", "known_bad")
        left_out = [i for i in row["items"] if i["status"] in ("skipped", "unreadable")]
        self.assertEqual(len(left_out), 5)
        for item in left_out:
            for part in ("what", "why", "do"):
                self.assertTrue(item[part].strip(), (item["label"], part))
            # The unreadable line is named by its line number in the file.
            if item["reason"] == "ledger_line_unreadable":
                self.assertIn("line 4", item["label"])
        for group in row["groups"]:
            self.assertTrue(group["what"] and group["why"] and group["do"])

    def test_apply_writes_one_rejection_per_text_with_the_old_facts(self):
        """The store holds the four values for the right language files; the record keeps where it came from."""
        code, _doc, row = self.only("apply", "known_bad")
        # One unreadable line is left for a person, so apply exits 1 after writing the rest.
        self.assertEqual(code, 1)
        self.assertTrue(row["applied"])
        self.assertEqual(row["written"], 4)
        self.assertTrue(row["run_id"])
        store = KnownBadStore.for_project(self.project.root)
        self.assertEqual(store.values_for(StringId(AR, "entityAgeGroup", "ar")), {"الفئة العمرية Age Group فئة العمر"})
        self.assertEqual(store.values_for(StringId(DE, "b", "de")), {"Speichern."})
        self.assertEqual(store.values_for(StringId(DE, "a", "de")), frozenset())
        record = next(r for r in store.records() if r["key"] == "b")
        self.assertEqual(record["actor"], "import")
        self.assertEqual(record["time"], "2026-11-24T03:44:12.000000Z")
        self.assertIn("V7: short name became a sentence ending in a period", record["reason"])
        self.assertEqual(record["legacy"]["event"], "hit")
        self.assertEqual(record["legacy"]["checks"], ["LEDGER", "V7"])
        self.assertEqual(record["legacy"]["en"], "Save")

    def test_second_apply_imports_nothing_new(self):
        """Idempotent: the same counts move to already, the file does not change, and no new run is made."""
        self.only("apply", "known_bad")
        path = KnownBadStore.for_project(self.project.root).path
        first = path.read_bytes()
        code, _doc, row = self.only("apply", "known_bad")
        self.assertEqual(row["counts"], {"add": 0, "already": 5, "skipped": 4, "unreadable": 1})
        self.assertEqual(row["written"], 0)
        self.assertIsNone(row["run_id"])
        self.assertEqual(path.read_bytes(), first)
        self.assertEqual(code, 1)

    def test_a_value_the_owner_withdrew_is_never_rejected_again(self):
        """A withdrawn value in the target's store is left alone, with its reason."""
        store = KnownBadStore.for_project(self.project.root)
        sid = StringId(DE, "b", "de")
        store.reject(sid, "Speichern.", "bad", "owner")
        store.withdraw(sid, "Speichern.", "it is fine", "owner")
        _code, _doc, row = self.only("apply", "known_bad")
        self.assertEqual(row["counts"]["add"], 3)
        self.assertIn("withdrawn_here", {g["reason"] for g in row["groups"]})
        self.assertEqual(store.values_for(sid), frozenset())

    def test_reviewed_ok_values_are_not_brought_in_as_bad(self):
        """A value the old reviewers judged fine is skipped, when that file exists."""
        review = {"locale": "ar", "key": "entityAgeGroup", "en": "Age Group", "by": "human", "note": "",
                  "ts": "2026-10-02T00:00:00Z", "value": "الفئة العمرية Age Group فئة العمر"}
        import json
        ls.put(self.old, "scripts/l10n/l10n_reviewed_ok_translations.jsonl", json.dumps(review, ensure_ascii=False) + "\n")
        self.before = ls.snapshot(self.old)
        _code, _doc, row = self.only("preview", "known_bad")
        self.assertEqual(row["counts"]["add"], 3)
        self.assertIn("ledger_reviewed_ok", {g["reason"] for g in row["groups"]})

    def test_unapproved_project_is_refused_with_its_fix(self):
        """Without Allow Changes nothing is written, the row says how to fix it, and the preview already says so."""
        other = wp.make_project(self.tmp / "target2", ls.ENGLISH, {"ar": ls.ARABIC, "de": ls.GERMAN}, name="other")
        wp.approve(self.hub, other, approved=False)
        code, doc, _out, _err = self.run_cli("preview", "--kind", "known_bad", project="other")
        row = self.kind(doc, "known_bad")
        self.assertEqual(code, 0)
        self.assertEqual(row["apply_blocked"]["reason"], "write_not_approved")
        self.assertIn("Allow Changes", row["apply_blocked"]["do"])
        code, doc, _out, _err = self.run_cli("apply", "--kind", "known_bad", project="other")
        row = self.kind(doc, "known_bad")
        self.assertEqual(code, 1)
        self.assertFalse(row["applied"])
        self.assertEqual(row["written"], 0)
        self.assertFalse(KnownBadStore.for_project(other.root).path.exists())

    def test_missing_file_is_reported_in_plain_words(self):
        """No ledger: the kind says so and nothing fails."""
        for path in (Path(self.old) / ls.FILES["ledger"],):
            before = path.read_bytes()
            path.unlink()
        self.before = ls.snapshot(self.old)
        code, _doc, row = self.only("preview", "known_bad")
        self.assertEqual(code, 0)
        self.assertEqual(row["state"], "missing")
        self.assertEqual(row["files"][0]["state"], "missing")
        self.assertTrue(row["files"][0]["what"] and row["files"][0]["why"] and row["files"][0]["do"])
        self.assertEqual(row["counts"], {"add": 0, "already": 0, "skipped": 0, "unreadable": 0})
        self.assertTrue(before)

    def test_damaged_store_blocks_the_kind_with_a_fix(self):
        """A known-bad file of the target that is not valid is never extended."""
        path = KnownBadStore.for_project(self.project.root).path
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b"not json\n")
        _code, _doc, row = self.only("preview", "known_bad")
        self.assertEqual(row["blocked"]["reason"], "store_unreadable")
        self.assertTrue(row["blocked"]["do"])
        self.assertEqual(path.read_bytes(), b"not json\n")

    def test_reject_many_requires_a_reason(self):
        """The batch path keeps the single path's rule."""
        store = KnownBadStore.for_project(self.project.root)
        with self.assertRaises(ValueError):
            store.reject_many([(StringId(DE, "b", "de"), "x", "  ", "import", {})])
        self.assertFalse(store.path.exists())


if __name__ == "__main__":
    unittest.main()
