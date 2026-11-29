"""protected.jsonl and known_bad.jsonl stores (WS09 task 2, invariant 3, incident C10).

Append-only, union-merge friendly, loud on an unreadable line: a damaged
store never reads as empty and is never extended.
"""
from __future__ import annotations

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

from hub.memory import _jsonl  # noqa: E402
from hub.memory._common import StringId, value_hash  # noqa: E402
from hub.memory.known_bad import KnownBadStore  # noqa: E402
from hub.memory.protected import ProtectedStore  # noqa: E402
from hub.memory.provenance import Provenance, history, locale_file, record  # noqa: E402

INCIDENT_C10 = _hub_env.REPO / "tests" / "incidents" / "C10_unreadable_cache_loads_empty.json"
SID = StringId("l10n/bundle.l10n.de.json", "app.save", "de")


class JsonlTests(unittest.TestCase):
    """The shared JSON-lines reader and appender."""

    def setUp(self):
        """A temp folder."""
        self._tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self._tmp.name)

    def tearDown(self):
        """Remove the temp folder."""
        self._tmp.cleanup()

    def test_missing_is_empty(self):
        """Only a missing file reads as empty (a new project)."""
        self.assertEqual(_jsonl.read_records(self.dir / "none.jsonl"), [])

    def test_append_then_read(self):
        """Records come back in order, one sorted-key line each, LF only."""
        path = self.dir / "s.jsonl"
        _jsonl.append_record(path, {"b": 2, "a": "ä"})
        _jsonl.append_record(path, {"a": 3})
        self.assertEqual(_jsonl.read_records(path), [{"a": "ä", "b": 2}, {"a": 3}])
        self.assertEqual(path.read_bytes(), '{"a":"ä","b":2}\n{"a":3}\n'.encode("utf-8"))

    def test_incident_c10_jsonl_variant_raises(self):
        """Incident C10: a cut-off JSONL store raises loudly, and its bytes stay unchanged."""
        fixture = json.loads(INCIDENT_C10.read_text(encoding="utf-8"))
        text = next(v["file_text"] for v in fixture["setup"]["variants"] if v["format"] == "jsonl")
        path = self.dir / "known_bad.jsonl"
        path.write_bytes(text.encode("utf-8"))
        with self.assertRaises(_jsonl.StoreReadError) as cm:
            _jsonl.read_records(path)
        self.assertIn("known_bad.jsonl", str(cm.exception))
        # The fixture's then_save: appending to the damaged store is refused.
        with self.assertRaises(_jsonl.StoreReadError):
            _jsonl.append_record(path, {"key": "Open", "value": "Öffnen"})
        self.assertEqual(path.read_bytes(), text.encode("utf-8"))

    def test_corrupt_middle_line_raises_with_line_number(self):
        """A bad line anywhere stops the read and names its number."""
        path = self.dir / "s.jsonl"
        path.write_text('{"a":1}\nnot json\n{"a":2}\n', encoding="utf-8")
        with self.assertRaises(_jsonl.StoreReadError) as cm:
            _jsonl.read_records(path)
        self.assertIn(":2:", str(cm.exception))

    def test_non_object_line_raises(self):
        """A JSON value that is not an object is not a record."""
        path = self.dir / "s.jsonl"
        path.write_text('["a"]\n', encoding="utf-8")
        with self.assertRaises(_jsonl.StoreReadError):
            _jsonl.read_records(path)

    def test_not_utf8_raises(self):
        """Bytes that are not UTF-8 are damage, not an empty store."""
        path = self.dir / "s.jsonl"
        path.write_bytes(b'{"a":"\xff"}\n')
        with self.assertRaises(_jsonl.StoreReadError):
            _jsonl.read_records(path)

    def test_union_merge_reads(self):
        """Two branches' appends joined line by line (git union merge) read as one store."""
        a, b = self.dir / "a.jsonl", self.dir / "b.jsonl"
        store_a, store_b = KnownBadStore(a), KnownBadStore(b)
        store_a.reject(SID, "Tor vorbei", "meaning", "owner")
        store_b.reject(SID, "Torweg", "meaning", "owner")
        merged = self.dir / "merged.jsonl"
        merged.write_bytes(a.read_bytes() + b"\n" + b.read_bytes())
        self.assertEqual(KnownBadStore(merged).values_for(SID), frozenset({"Tor vorbei", "Torweg"}))


class ProtectedStoreTests(unittest.TestCase):
    """protect, release and accepted findings."""

    def setUp(self):
        """A store in a temp project."""
        self._tmp = tempfile.TemporaryDirectory()
        self.store = ProtectedStore.for_project(Path(self._tmp.name))

    def tearDown(self):
        """Remove the temp folder."""
        self._tmp.cleanup()

    def test_protect_and_release(self):
        """Latest protect or release decides; the value text is kept."""
        self.assertIsNone(self.store.protection(SID))
        self.store.protect(SID, "Sichern", "manual", "owner")
        got = self.store.protection(SID)
        self.assertEqual((got.tier, got.value), ("manual", "Sichern"))
        self.store.release(SID, "owner", "machine may retranslate")
        self.assertIsNone(self.store.protection(SID))
        self.assertTrue(self.store.path.name == "protected.jsonl")
        self.assertEqual(len(self.store.records()), 2)

    def test_machine_tier_not_protected(self):
        """Only manual and reviewed values are protected."""
        with self.assertRaises(ValueError):
            self.store.protect(SID, "x", "local_model", "engine")

    def test_release_needs_reason(self):
        """An unexplained release is refused."""
        with self.assertRaises(ValueError):
            self.store.release(SID, "owner", " ")

    def test_accepted_finding_tied_to_value(self):
        """An override holds for the exact value only, and a release clears it."""
        self.store.accept_finding(SID, "Speichern {", "brace.imbalance", "literal brace in UI", "owner")
        self.assertEqual(self.store.accepted_findings(SID, "Speichern {"), frozenset({"brace.imbalance"}))
        self.assertEqual(self.store.accepted_findings(SID, "Speichern {{"), frozenset())
        with self.assertRaises(ValueError):
            self.store.accept_finding(SID, "x", "empty", "", "owner")
        self.store.release(SID, "owner", "value replaced")
        self.assertEqual(self.store.accepted_findings(SID, "Speichern {"), frozenset())

    def test_unknown_action_is_damage(self):
        """A record with an action no query knows is refused, not skipped."""
        self.store.path.parent.mkdir(parents=True, exist_ok=True)
        self.store.path.write_text('{"action":"bogus","key":"k"}\n', encoding="utf-8")
        with self.assertRaises(_jsonl.StoreReadError):
            self.store.protection(SID)


class KnownBadStoreTests(unittest.TestCase):
    """reject and withdraw."""

    def setUp(self):
        """A store in a temp project."""
        self._tmp = tempfile.TemporaryDirectory()
        self.store = KnownBadStore.for_project(Path(self._tmp.name))

    def tearDown(self):
        """Remove the temp folder."""
        self._tmp.cleanup()

    def test_reject_and_withdraw(self):
        """Values per string; another string is unaffected; withdraw ends one."""
        self.store.reject(SID, "Tor vorbei", "meaning wrong", "owner")
        self.store.reject(SID, "Torweg", "meaning wrong", "owner", finding_id=None)
        other = StringId(SID.resource, "app.open", "de")
        self.assertEqual(self.store.values_for(SID), frozenset({"Tor vorbei", "Torweg"}))
        self.assertEqual(self.store.values_for(other), frozenset())
        self.store.withdraw(SID, "Torweg", "fine after all", "owner")
        self.assertEqual(self.store.values_for(SID), frozenset({"Tor vorbei"}))
        self.assertEqual(len(self.store.records()), 3)

    def test_reason_required(self):
        """Every record says why."""
        with self.assertRaises(ValueError):
            self.store.reject(SID, "x", "", "owner")


class ProvenanceTests(unittest.TestCase):
    """C6 Provenance and the per-locale log."""

    def test_validation(self):
        """Unknown tier or actor, an engine claiming a human tier, no validator version: refused."""
        ok = Provenance("local_model", "ollama", "m", "d", "p1", "1", "engine")
        self.assertTrue(ok.is_machine)
        bad = [("bogus", "engine"), ("local_model", "robot"), ("manual", "engine"), ("reviewed", "engine")]
        for tier, actor in bad:
            with self.subTest(tier=tier, actor=actor), self.assertRaises(ValueError):
                Provenance(tier, None, None, None, None, "1", actor)
        with self.assertRaises(ValueError):
            Provenance("manual", None, None, None, None, "", "owner")

    def test_log_per_locale(self):
        """One record per write in provenance/<locale>.jsonl, hashes not values."""
        with tempfile.TemporaryDirectory() as tmp:
            p = Provenance("manual", None, None, None, None, "1", "owner")
            record(Path(tmp), SID, p, "Sichern", "Speichern", "run-1")
            recs = history(Path(tmp), SID)
            self.assertEqual(len(recs), 1)
            self.assertEqual(recs[0]["value_hash"], value_hash("Sichern"))
            self.assertNotIn("Sichern", locale_file(Path(tmp), "de").read_text(encoding="utf-8"))
            with self.assertRaises(ValueError):
                locale_file(Path(tmp), "../de")


if __name__ == "__main__":
    unittest.main()
