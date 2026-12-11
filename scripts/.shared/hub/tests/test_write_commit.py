"""commit_value and the run-end re-verify (WS09 tasks 3 and 4; invariants 1, 4, 6, 11, 12).

Synthetic ``vscode_l10n_bundle`` projects in temp folders; the backup root
is inside the temp folder. Golden records run with the resource's
``profile`` set to the record's profile (WS07 config override), so every
record goes through the real write path (validation, render, atomic write)
under its own span profile.
"""
from __future__ import annotations

import json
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

sys.path.insert(0, str(_hub_env.fixture_dir("write")))
import write_project as wp  # noqa: E402

from hub.adapters.base import ResourceRef  # noqa: E402
from hub.memory._common import StringId, value_hash  # noqa: E402
from hub.memory.known_bad import KnownBadStore  # noqa: E402
from hub.memory.levels import LevelStore  # noqa: E402
from hub.memory.protected import ProtectedStore  # noqa: E402
from hub.memory.provenance import Provenance, history  # noqa: E402
from hub.validate import VALIDATOR_VERSION  # noqa: E402
from hub.write import commit  # noqa: E402
from hub.write.commit import RefusedWrite, commit_value, end_run  # noqa: E402

GOLDEN = _hub_env.REPO / "tests" / "golden" / "placeholders"
INCIDENTS = _hub_env.REPO / "tests" / "incidents"


def _incident(prefix: str) -> dict:
    """The incident fixture whose file name starts with *prefix*."""
    path = next(INCIDENTS.glob(f"{prefix}_*.json"))
    return json.loads(path.read_text(encoding="utf-8"))


def _golden() -> list[tuple[str, dict]]:
    """Every golden record as ("file:line", record)."""
    out = []
    for path in sorted(GOLDEN.glob("*.jsonl")):
        for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
            out.append((f"{path.name}:{number}", json.loads(line)))
    return out


class _Base(unittest.TestCase):
    """A temp folder per test and a unique run id."""

    def setUp(self):
        """Temp folder; runs left open by a failed test are closed in tearDown."""
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name)

    def tearDown(self):
        """Close open runs and remove the temp folder."""
        for run_id in commit.open_runs():
            end_run(run_id)
        self._tmp.cleanup()

    def project(self, english, locales, **kw):
        """A synthetic project under this test's temp folder."""
        return wp.make_project(self.tmp, english, locales, **kw)


class GoldenTests(_Base):
    """Every golden reject is refused with its finding; every accept is written."""

    def test_golden_records(self):
        """Plan 3.12 through commit_value, engine provenance."""
        records = _golden()
        self.assertGreaterEqual(len(records), 65)
        for number, (where, rec) in enumerate(records):
            with self.subTest(record=where, note=rec["note"]):
                ctx = rec.get("context") or {}
                project = wp.make_project(
                    self.tmp / f"g{number}", {"k": rec["english"]}, {rec["locale"]: {}},
                    dnt_terms=ctx.get("dnt_terms", ()), profile=rec["profile"],
                    parity_exceptions=("k",) if ctx.get("parity_exception") else ())
                ref = wp.ref(rec["locale"])
                sid = StringId(ref.path, "k", rec["locale"])
                for bad in ctx.get("known_bad_values", ()):
                    KnownBadStore.for_project(project.root).reject(sid, bad, "golden", "owner")
                before = (project.root / ref.path).read_bytes()
                if rec["expected"] == "reject":
                    with self.assertRaises(RefusedWrite) as cm:
                        commit_value(project, ref, "k", rec["locale"], rec["value"], wp.engine(),
                                     run_id=f"g{number}")
                    ids = [f.check_id for f in cm.exception.findings]
                    stated = rec["finding"]
                    self.assertTrue(any(i == stated or (stated.endswith(".") and i.startswith(stated))
                                        for i in ids), f"stated {stated}, got {ids}")
                    self.assertEqual((project.root / ref.path).read_bytes(), before)
                else:
                    result = commit_value(project, ref, "k", rec["locale"], rec["value"], wp.engine(),
                                          run_id=f"g{number}")
                    self.assertTrue(result.changed)
                    self.assertEqual(wp.locale_values(project, rec["locale"]), {"k": rec["value"]})
                end_run(f"g{number}")


class CommitTests(_Base):
    """The rules of commit_value."""

    def test_write_records_provenance_and_level(self):
        """A clean value is written; provenance and the C12 record follow; backup made first."""
        project = self.project({"a": "Save", "b": "Open"}, {"de": {"b": "Öffnen"}})
        before = (project.root / wp.ref("de").path).read_bytes()
        result = commit_value(project, wp.ref("de"), "a", "de", "Speichern", wp.engine(), run_id="r1")
        self.assertTrue(result.changed)
        self.assertEqual((result.level_from, result.level_to), ("missing", "translated"))
        self.assertEqual(wp.locale_values(project, "de"), {"b": "Öffnen", "a": "Speichern"})
        self.assertEqual(result.backup.read_bytes(), before)
        sid = StringId(wp.ref("de").path, "a", "de")
        self.assertEqual(len(history(project.root, sid)), 1)
        self.assertEqual(LevelStore.for_project(project.root).level(sid), "translated")
        # The second write of the run keeps the pre-run backup.
        commit_value(project, wp.ref("de"), "a", "de", "Sichern", wp.engine(), run_id="r1")
        self.assertEqual(result.backup.read_bytes(), before)
        self.assertTrue(end_run("r1").ok)

    def test_write_records_english_hash(self):
        """WS07 open item 13: each write records the English hash, so a later English change reads as outdated."""
        from hub.audit import levels as audit_levels  # noqa: PLC0415 - WS07 consumer of these records
        from hub.memory._common import value_hash  # noqa: PLC0415
        project = self.project({"a": "Save"}, {"de": {}})
        ref = wp.ref("de")
        sid = StringId(ref.path, "a", "de")
        commit_value(project, ref, "a", "de", "Speichern", wp.engine(), run_id="rs", action_id="act-1")
        rec = LevelStore.for_project(project.root).history(sid)[-1]
        self.assertEqual((rec["source_hash_before"], rec["source_hash_after"], rec["action_id"]),
                         (None, value_hash("Save"), "act-1"))
        self.assertEqual(history(project.root, sid)[-1]["source_hash"], value_hash("Save"))
        rows = audit_levels.collect(project.root, project.config)
        self.assertEqual(audit_levels.detect_outdated(rows)[0], [])
        (project.root / wp.SOURCE).write_bytes(wp.dump({"a": "Save all"}))
        rows = audit_levels.collect(project.root, project.config)
        outdated, unknown = audit_levels.detect_outdated(rows)
        self.assertEqual([(r.key, r.locale) for r in outdated], [("a", "de")])
        self.assertEqual(unknown, 0)
        # The next write over the changed English names the old hash as its before.
        commit_value(project, ref, "a", "de", "Alles speichern", wp.engine(), run_id="rs")
        rec = LevelStore.for_project(project.root).history(sid)[-1]
        self.assertEqual((rec["source_hash_before"], rec["source_hash_after"]),
                         (value_hash("Save"), value_hash("Save all")))

    def test_clear_carries_action_id(self):
        """A bulk clear ties each level record to its actions row."""
        project = self.project({"a": "Save"}, {"de": {"a": "Speichern"}})
        commit_value(project, wp.ref("de"), "a", "de", None, wp.owner(), run_id="rc", reason="bulk",
                     action_id="act-2")
        rec = LevelStore.for_project(project.root).history(StringId(wp.ref("de").path, "a", "de"))[-1]
        self.assertEqual((rec["action"], rec["action_id"]), ("clear", "act-2"))

    def test_same_value_is_noop(self):
        """Writing the current value changes nothing and records nothing."""
        project = self.project({"a": "Save"}, {"de": {"a": "Speichern"}})
        before = (project.root / wp.ref("de").path).read_bytes()
        result = commit_value(project, wp.ref("de"), "a", "de", "Speichern", wp.engine(), run_id="r1")
        self.assertFalse(result.changed)
        self.assertEqual((project.root / wp.ref("de").path).read_bytes(), before)
        self.assertFalse((project.root / ".saropa/translate" / "provenance").exists())

    def test_incident_5_english_and_empty_refused(self):
        """Invariant 1: English and empty never replace a translation; bytes stay."""
        fx = _incident("5")["setup"]
        project = self.project({fx["key"]: fx["english"]}, {fx["locale"]: {fx["key"]: fx["on_disk"]}})
        ref = wp.ref(fx["locale"])
        before = (project.root / ref.path).read_bytes()
        for value in fx["candidates"]:
            for prov in (wp.engine(), wp.importer(), wp.owner()):
                with self.subTest(value=value, actor=prov.actor), self.assertRaises(RefusedWrite) as cm:
                    commit_value(project, ref, fx["key"], fx["locale"], value, prov, run_id="r5")
                self.assertTrue(cm.exception.reasons)
        self.assertEqual((project.root / ref.path).read_bytes(), before)

    def test_incident_t5_every_candidate_refused(self):
        """Invariant 12: each candidate is refused with its finding whatever its source; no append."""
        fx = _incident("T5")["setup"]
        project = self.project({fx["key"]: fx["english"]}, {fx["locale"]: {}})
        ref = wp.ref(fx["locale"])
        before = (project.root / ref.path).read_bytes()
        prov = {"engine": wp.engine(), "manual": wp.owner(), "import": wp.importer()}
        for cand in fx["candidates"]:
            with self.subTest(source=cand["source"]), self.assertRaises(RefusedWrite) as cm:
                commit_value(project, ref, fx["key"], fx["locale"], cand["value"], prov[cand["source"]],
                             run_id="rt5")
            self.assertIn(cand["finding"], [f.check_id for f in cm.exception.findings])
        self.assertEqual((project.root / ref.path).read_bytes(), before)

    def test_incident_2_bytes_preserved(self):
        """Invariant 6: only the changed value's bytes change (CRLF, order, punctuation kept)."""
        fx = _incident("2")["setup"]
        english = {"z.last": "Last…", "a.label": "{0}: ", "m.quote": fx["english"]}
        project = self.project(english, {fx["locale"]: {}})
        ref = wp.ref(fx["locale"])
        path = project.root / ref.path
        path.write_bytes(fx["file_text"].encode("utf-8"))
        commit_value(project, ref, fx["key"], fx["locale"], fx["value"], wp.engine(), run_id="r2")
        want = fx["file_text"].replace('"„Zitat“"', json.dumps(fx["value"], ensure_ascii=False))
        self.assertEqual(path.read_bytes(), want.encode("utf-8"))

    def test_protected_value_not_overwritten_by_machine(self):
        """A manual value stays when an engine or import writes; the owner may change it."""
        project = self.project({"a": "Save"}, {"de": {}})
        ref = wp.ref("de")
        commit_value(project, ref, "a", "de", "Sichern", wp.owner(), run_id="r1")
        sid = StringId(ref.path, "a", "de")
        self.assertIsNotNone(ProtectedStore.for_project(project.root).protection(sid))
        for prov in (wp.engine(), wp.importer()):
            with self.subTest(actor=prov.actor), self.assertRaises(RefusedWrite) as cm:
                commit_value(project, ref, "a", "de", "Speichern", prov, run_id="r1")
            self.assertEqual(cm.exception.reasons, [commit.PROTECTED])
        with self.assertRaises(RefusedWrite):
            commit_value(project, ref, "a", "de", None, wp.engine(), run_id="r1")
        commit_value(project, ref, "a", "de", "Speichern", wp.owner(), run_id="r1")
        self.assertEqual(wp.locale_values(project, "de"), {"a": "Speichern"})

    def test_reviewed_value_never_overwritten_by_machine(self):
        """A reviewed (native_approved) value is never replaced or removed by the machine."""
        project = self.project({"a": "Save"}, {"de": {"a": "Speichern"}})
        ref = wp.ref("de")
        sid = StringId(ref.path, "a", "de")
        reviewed = Provenance("reviewed", None, None, None, None, VALIDATOR_VERSION, "owner")
        ProtectedStore.for_project(project.root).protect(sid, "Speichern", reviewed.tier, "owner")
        LevelStore.for_project(project.root).transition(sid, "approve_native", "native_reviewer", "reviewer-de",
                                                         initial="translated")
        before = (project.root / ref.path).read_bytes()
        for value in ("Sichern", None):
            with self.subTest(value=value), self.assertRaises(RefusedWrite) as cm:
                commit_value(project, ref, "a", "de", value, wp.engine(), run_id="rr")
            self.assertEqual(cm.exception.reasons, [commit.APPROVED])
        self.assertEqual((project.root / ref.path).read_bytes(), before)

    def test_removal(self):
        """value=None removes the key (English shows); the owner gives a reason."""
        project = self.project({"a": "Save", "b": "Open"}, {"de": {"a": "Speichern", "b": "Öffnen"}})
        ref = wp.ref("de")
        with self.assertRaises(RefusedWrite):
            commit_value(project, ref, "a", "de", None, wp.owner(), run_id="rm")
        result = commit_value(project, ref, "a", "de", None, wp.owner(), run_id="rm", reason="wrong term")
        self.assertEqual((result.value, result.level_to), (None, "missing"))
        self.assertEqual(wp.locale_values(project, "de"), {"b": "Öffnen"})

    def test_failed_value_removed_bad_text_kept(self):
        """C12: a failed value leaves the file through render; history keeps its text."""
        project = self.project({"a": "Open {0}"}, {"de": {"a": "Öffnen"}})
        ref = wp.ref("de")
        sid = StringId(ref.path, "a", "de")
        levels = LevelStore.for_project(project.root)
        levels.transition(sid, "fail", "validator", "hub", reason="scan", finding_id="parity.count",
                          initial="translated")
        result = commit_value(project, ref, "a", "de", None, wp.engine(), run_id="rf")
        self.assertEqual((result.level_from, result.level_to), ("failed", "failed"))
        self.assertEqual(wp.locale_values(project, "de"), {})
        last = levels.history(sid)[-1]
        self.assertEqual((last["action"], last["value_before"], last["finding_id"]),
                         ("remove_failed", "Öffnen", "parity.count"))

    def test_blocked_refused(self):
        """A blocked string is never written or removed, by anyone."""
        project = self.project({"a": "Save"}, {"de": {"a": "Speichern"}})
        ref = wp.ref("de")
        sid = StringId(ref.path, "a", "de")
        LevelStore.for_project(project.root).transition(sid, "block", "owner", "owner", reason="legal text",
                                                         initial="translated")
        for value, prov in (("Sichern", wp.owner()), ("Sichern", wp.engine()), (None, wp.owner())):
            with self.subTest(value=value, actor=prov.actor), self.assertRaises(RefusedWrite) as cm:
                commit_value(project, ref, "a", "de", value, prov, run_id="rb", reason="x")
            self.assertEqual(cm.exception.reasons, [commit.BLOCKED])

    def test_known_bad_store_refuses(self):
        """A value in known_bad.jsonl is refused as the hard finding known_bad."""
        project = self.project({"a": "Gate passing"}, {"de": {}})
        ref = wp.ref("de")
        KnownBadStore.for_project(project.root).reject(StringId(ref.path, "a", "de"), "Tor vorbei", "meaning",
                                                       "owner")
        with self.assertRaises(RefusedWrite) as cm:
            commit_value(project, ref, "a", "de", "Tor vorbei", wp.engine(), run_id="rk")
        self.assertEqual([f.check_id for f in cm.exception.findings], ["known_bad"])

    def test_accept_finding(self):
        """Plan 3.11: the owner override needs a real finding id and a reason; engines cannot use it."""
        project = self.project({"a": "Open {"}, {"de": {}})
        ref = wp.ref("de")
        value = "Öffnen {{"
        with self.assertRaises(RefusedWrite) as cm:
            commit_value(project, ref, "a", "de", value, wp.owner(), run_id="ra")
        self.assertIn("brace.imbalance", [f.check_id for f in cm.exception.findings])
        with self.assertRaises(RefusedWrite) as cm:
            commit_value(project, ref, "a", "de", value, wp.engine(), run_id="ra",
                         accept_finding=("brace.imbalance", "x"))
        self.assertEqual(cm.exception.reasons, [commit.ACCEPT_REFUSED])
        for bad in (("brace.imbalance", " "), ("residue.mask", "not this value's finding")):
            with self.subTest(accept=bad), self.assertRaises(RefusedWrite):
                commit_value(project, ref, "a", "de", value, wp.owner(), run_id="ra", accept_finding=bad)
        result = commit_value(project, ref, "a", "de", value, wp.owner(), run_id="ra",
                              accept_finding=("brace.imbalance", "literal brace in the UI"))
        self.assertTrue(result.changed)
        sid = StringId(ref.path, "a", "de")
        self.assertEqual(ProtectedStore.for_project(project.root).accepted_findings(sid, value),
                         frozenset({"brace.imbalance"}))

    def test_owner_english_copy_needs_override(self):
        """The owner may keep the English text only through --accept-finding english_copy."""
        project = self.project({"a": "Saropa"}, {"de": {}})
        ref = wp.ref("de")
        with self.assertRaises(RefusedWrite) as cm:
            commit_value(project, ref, "a", "de", "Saropa", wp.owner(), run_id="re")
        self.assertEqual(cm.exception.reasons, [commit.ENGLISH_COPY])
        commit_value(project, ref, "a", "de", "Saropa", wp.owner(), run_id="re",
                     accept_finding=("english_copy", "brand name"))
        self.assertEqual(wp.locale_values(project, "de"), {"a": "Saropa"})

    def test_identical_allowed_key_may_equal_english(self):
        """WS07 identical_allowed covers brand names: the English value is written without an override."""
        project = self.project({"brand": "Saropa", "a": "Save"}, {"de": {}}, identical_allowed=("brand",))
        commit_value(project, wp.ref("de"), "brand", "de", "Saropa", wp.engine(), run_id="ri")
        with self.assertRaises(RefusedWrite):
            commit_value(project, wp.ref("de"), "a", "de", "Save", wp.engine(), run_id="ri")
        self.assertEqual(wp.locale_values(project, "de"), {"brand": "Saropa"})

    def test_text_with_nothing_to_translate_may_equal_english(self):
        """Placeholders and punctuation only: the same text in every language, written without an override."""
        project = self.project({"a": "{symbol} - {code}"}, {"de": {}})
        commit_value(project, wp.ref("de"), "a", "de", "{symbol} - {code}", wp.engine(), run_id="rw")
        self.assertEqual(wp.locale_values(project, "de"), {"a": "{symbol} - {code}"})

    def test_bad_targets_refused(self):
        """English file, unknown key, unconfigured file and missing locale file are refused."""
        project = self.project({"a": "Save"}, {"de": {}, "fr": None})
        source = ResourceRef(wp.ADAPTER, wp.SOURCE, "en", "en", True)
        cases = [
            (source, "a", "en", commit.SOURCE_LOCALE),
            (wp.ref("de"), "zzz", "de", commit.UNKNOWN_KEY),
            (ResourceRef(wp.ADAPTER, "other/de.json", "de", "de", False), "a", "de", commit.UNKNOWN_KEY),
            (wp.ref("fr"), "a", "fr", commit.MISSING_FILE),
        ]
        for ref, key, locale, reason in cases:
            with self.subTest(path=ref.path, key=key), self.assertRaises(RefusedWrite) as cm:
                commit_value(project, ref, key, locale, "Sichern", wp.engine(), run_id="rx")
            self.assertEqual(cm.exception.reasons, [reason])

    def test_history_failure_restores_file(self):
        """When the history cannot be appended, the file goes back to its previous bytes."""
        project = self.project({"a": "Save"}, {"de": {}})
        ref = wp.ref("de")
        before = (project.root / ref.path).read_bytes()
        with mock.patch.object(commit.prov, "record", side_effect=OSError("disk full")), \
                self.assertRaises(OSError):
            commit_value(project, ref, "a", "de", "Speichern", wp.engine(), run_id="rh")
        self.assertEqual((project.root / ref.path).read_bytes(), before)


class RunEndTests(_Base):
    """Task 4: re-read every changed value; restore on mismatch."""

    def test_clean_run(self):
        """Nothing tampered: report ok, run closed."""
        project = self.project({"a": "Save", "b": "Open"}, {"de": {}})
        commit_value(project, wp.ref("de"), "a", "de", "Speichern", wp.engine(), run_id="v1")
        commit_value(project, wp.ref("de"), "b", "de", "Öffnen", wp.engine(), run_id="v1")
        report = end_run("v1")
        self.assertEqual((report.ok, report.verified), (True, 2))
        self.assertNotIn("v1", commit.open_runs())

    def test_tampered_value_restored(self):
        """A value changed on disk mid-run is put back to its pre-run value; other changes stay."""
        project = self.project({"a": "Save", "b": "Open"}, {"de": {"a": "Speichern"}})
        ref = wp.ref("de")
        commit_value(project, ref, "a", "de", "Sichern", wp.engine(), run_id="v2")
        commit_value(project, ref, "b", "de", "Öffnen", wp.engine(), run_id="v2")
        path = project.root / ref.path
        path.write_bytes(path.read_bytes().replace("Sichern".encode(), "Sichern __PH0__".encode()))
        report = end_run("v2")
        self.assertFalse(report.ok)
        self.assertEqual(len(report.restored), 1)
        self.assertIn(" a [de]", report.restored[0])
        self.assertEqual(wp.locale_values(project, "de"), {"a": "Speichern", "b": "Öffnen"})

    def test_unreadable_file_restored_whole(self):
        """A file that no longer parses comes back whole from the run backup."""
        project = self.project({"a": "Save"}, {"de": {"a": "Speichern"}})
        ref = wp.ref("de")
        before = (project.root / ref.path).read_bytes()
        commit_value(project, ref, "a", "de", "Sichern", wp.engine(), run_id="v3")
        (project.root / ref.path).write_bytes(b'{"a": "Sich')
        report = end_run("v3")
        self.assertFalse(report.ok)
        self.assertIn("run backup", report.restored[0])
        self.assertEqual((project.root / ref.path).read_bytes(), before)

    def test_unknown_run(self):
        """A run that never wrote reports zero."""
        self.assertEqual(end_run("never").verified, 0)


def _variety_project(test: _Base, bare: dict, region: dict | None, *, base: str | None = "pt-BR", sub="v"):
    """A pt + pt-PT project whose config has ``varieties.pt`` (explicit *base* makes WS27 active)."""
    locales = {"pt": bare} if region is None else {"pt": bare, "pt-PT": region}
    project = wp.make_project(test.tmp / sub, {"a": "Open the file", "b": "Saropa"}, locales)
    path = Path(project.root) / ".saropa/translate" / "config.json"
    cfg = json.loads(path.read_text(encoding="utf-8"))
    # No base: the block is absent, so the language is inactive (today's behavior).
    if base is not None:
        cfg["varieties"] = {"pt": {"base": base}}
    path.write_text(json.dumps(cfg, indent=2), encoding="utf-8")
    return commit.ProjectRef.load(project.root, project.name, project.backup_root)


def _rules() -> Provenance:
    """Provenance of a WS27 rule-made variety value."""
    return Provenance("rule", commit.ENGINE_VARIETY_RULES, None, None, "rules-x", VALIDATOR_VERSION, "engine")


def _copy() -> Provenance:
    """Provenance of a WS27 full-file base copy."""
    return Provenance("rule", commit.ENGINE_BASE_COPY, None, None, "rules-x", VALIDATOR_VERSION, "engine")


class VarietyCommitTests(_Base):
    """WS27 task 7: stamps, carried stamps, prune, revalidation and the formerly approved guard."""

    def test_variety_stamped_on_bare_writes_only(self):
        """Active language: a bare write gets the base variety; inactive: no WS27 key at all."""
        project = _variety_project(self, {}, {})
        commit_value(project, wp.ref("pt"), "a", "pt", "Abrir o arquivo", wp.engine(), run_id="v1")
        commit_value(project, wp.ref("pt-PT"), "a", "pt-PT", "Abrir o documento", wp.engine(), run_id="v1")
        bare = history(project.root, StringId(wp.ref("pt").path, "a", "pt"))[-1]
        region = history(project.root, StringId(wp.ref("pt-PT").path, "a", "pt-PT"))[-1]
        self.assertEqual(bare["variety"], "pt-BR")
        self.assertNotIn("base_hash", bare)
        self.assertNotIn("variety", region)
        self.assertEqual(region["base_hash"], value_hash("Abrir o arquivo"))
        end_run("v1")
        idle = _variety_project(self, {}, {}, base=None, sub="idle")
        commit_value(idle, wp.ref("pt"), "a", "pt", "Abrir o arquivo", wp.engine(), run_id="v2")
        rec = history(idle.root, StringId(wp.ref("pt").path, "a", "pt"))[-1]
        for key in ("variety", "base_hash", "rule_rows", "rule_set_hash", "revalidated"):
            self.assertNotIn(key, rec)

    def test_stale_base_text_refused(self):
        """A variety value worked out from a base that moved is refused, file untouched."""
        project = _variety_project(self, {"a": "Abrir o arquivo"}, {})
        before = (project.root / wp.ref("pt-PT").path).read_bytes()
        with self.assertRaises(RefusedWrite) as cm:
            commit_value(project, wp.ref("pt-PT"), "a", "pt-PT", "Abrir o ficheiro", _rules(), run_id="v3",
                         base_text="Abrir o arquivo antigo")
        self.assertEqual(cm.exception.reasons, [commit.BASE_CHANGED])
        self.assertEqual((project.root / wp.ref("pt-PT").path).read_bytes(), before)

    def test_rule_stamps_recorded(self):
        """rule_rows and rule_set_hash go beside source_hash."""
        project = _variety_project(self, {"a": "Abrir o arquivo"}, {})
        commit_value(project, wp.ref("pt-PT"), "a", "pt-PT", "Abrir o ficheiro", _rules(), run_id="v4",
                     base_text="Abrir o arquivo", rule_rows=["r2", "r1"], rule_set_hash="h1")
        rec = history(project.root, StringId(wp.ref("pt-PT").path, "a", "pt-PT"))[-1]
        self.assertEqual((rec["rule_rows"], rec["rule_set_hash"]), (["r1", "r2"], "h1"))

    def test_prune_rules(self):
        """Only a variety writer prunes; approved and protected values never; a failed one may go."""
        project = _variety_project(self, {"a": "Abrir"}, {"a": "Abrir já"})
        ref = wp.ref("pt-PT")
        for prov_ in (wp.owner(), wp.engine()):
            with self.subTest(tier=prov_.tier), self.assertRaises(RefusedWrite):
                commit_value(project, ref, "a", "pt-PT", None, prov_, run_id="v5", removal=commit.REMOVAL_PRUNE)
        sid = StringId(ref.path, "a", "pt-PT")
        store = LevelStore.for_project(project.root)
        store.transition(sid, "fail", "validator", "hub", reason="x", finding_id="parity.count",
                         level_from="translated")
        result = commit_value(project, ref, "a", "pt-PT", None, _rules(), run_id="v5", removal=commit.REMOVAL_PRUNE)
        self.assertEqual((result.level_from, result.level_to), ("failed", "missing"))
        self.assertEqual(store.history(sid)[-1]["action"], "variety_prune")
        self.assertEqual(store.history(sid)[-1]["base_hash_after"], value_hash("Abrir"))
        end_run("v5")
        approved = _variety_project(self, {"a": "Abrir"}, {"a": "Abrir já"}, sub="appr")
        LevelStore.for_project(approved.root).transition(sid, "approve_native", "owner", "o", initial="translated")
        with self.assertRaises(RefusedWrite):
            commit_value(approved, ref, "a", "pt-PT", None, _rules(), run_id="v6", removal=commit.REMOVAL_PRUNE)
        human = _variety_project(self, {"a": "Abrir"}, {}, sub="human")
        commit_value(human, ref, "a", "pt-PT", "Abrir já", wp.owner(), run_id="v7")
        with self.assertRaises(RefusedWrite) as cm:
            commit_value(human, ref, "a", "pt-PT", None, _rules(), run_id="v7", removal=commit.REMOVAL_PRUNE)
        self.assertIn(commit.PROTECTED, cm.exception.reasons)
        self.assertEqual(wp.locale_values(human, "pt-PT"), {"a": "Abrir já"})

    def test_prune_needs_active_base(self):
        """With no explicit base (inactive), a prune has no base hash and is refused."""
        project = _variety_project(self, {"a": "Abrir"}, {"a": "Abrir já"}, base=None)
        with self.assertRaises(RefusedWrite):
            commit_value(project, wp.ref("pt-PT"), "a", "pt-PT", None, _rules(), run_id="v8",
                         removal=commit.REMOVAL_PRUNE)
        self.assertEqual(wp.locale_values(project, "pt-PT"), {"a": "Abrir já"})

    def test_revalidate(self):
        """Equal value: one record, no bytes; outdated returns to translated; nothing when all match."""
        project = _variety_project(self, {"a": "Abrir"}, {})
        ref = wp.ref("pt-PT")
        sid = StringId(ref.path, "a", "pt-PT")
        commit_value(project, ref, "a", "pt-PT", "Abrir já", _rules(), run_id="v9", base_text="Abrir")
        end_run("v9")
        store = LevelStore.for_project(project.root)
        store.transition(sid, "outdate", "scan", "audit", source_hash_before="sha256:o", source_hash_after="sha256:n")
        before = (project.root / ref.path).read_bytes()
        result = commit_value(project, ref, "a", "pt-PT", "Abrir já", _rules(), run_id="v10", base_text="Abrir",
                              revalidate=True)
        self.assertFalse(result.changed)
        self.assertEqual(result.level_to, "translated")
        self.assertEqual((project.root / ref.path).read_bytes(), before)
        recs = history(project.root, sid)
        self.assertEqual(len(recs), 2)
        self.assertTrue(recs[-1]["revalidated"])
        self.assertEqual(recs[-1]["previous_hash"], recs[-1]["value_hash"])
        count = len(store.history(sid))
        commit_value(project, ref, "a", "pt-PT", "Abrir já", _rules(), run_id="v10", base_text="Abrir",
                     revalidate=True)
        self.assertEqual(len(history(project.root, sid)), 2)
        self.assertEqual(len(store.history(sid)), count)
        end_run("v10")

    def test_formerly_approved_refused_for_variety_writers(self):
        """Approved, then outdate_base: variety writers refuse; an engine translation is not a variety writer."""
        project = _variety_project(self, {"a": "Abrir"}, {"a": "Abrir já"})
        ref = wp.ref("pt-PT")
        sid = StringId(ref.path, "a", "pt-PT")
        store = LevelStore.for_project(project.root)
        store.transition(sid, "approve_native", "owner", "o", initial="translated")
        store.transition(sid, "outdate_base", "scan", "variants", base_hash_before="sha256:a",
                         base_hash_after="sha256:b")
        for kwargs in ({"value": "Abrir agora", "provenance": _rules()},
                       {"value": None, "provenance": _rules(), "removal": commit.REMOVAL_PRUNE},
                       {"value": "Abrir já", "provenance": _rules(), "revalidate": True}):
            with self.subTest(kwargs=kwargs), self.assertRaises(RefusedWrite) as cm:
                commit_value(project, ref, "a", "pt-PT", run_id="v11", **kwargs)
            self.assertIn(commit.APPROVED, cm.exception.reasons)
        self.assertEqual(wp.locale_values(project, "pt-PT"), {"a": "Abrir já"})

    def test_base_copy_of_english_base(self):
        """A full-file base copy of a base equal to the English (a brand) is written; other writers are not."""
        project = _variety_project(self, {"b": "Saropa"}, {})
        project_cfg = Path(project.root) / ".saropa/translate" / "config.json"
        cfg = json.loads(project_cfg.read_text(encoding="utf-8"))
        cfg["identical_allowed"] = [{"key": "b", "locales": ["pt"]}]
        project_cfg.write_text(json.dumps(cfg), encoding="utf-8")
        project = commit.ProjectRef.load(project.root, project.name, project.backup_root)
        with self.assertRaises(RefusedWrite):
            commit_value(project, wp.ref("pt-PT"), "b", "pt-PT", "Saropa", _rules(), run_id="v12")
        commit_value(project, wp.ref("pt-PT"), "b", "pt-PT", "Saropa", _copy(), run_id="v12", base_text="Saropa")
        self.assertEqual(wp.locale_values(project, "pt-PT"), {"b": "Saropa"})

    def test_carried_stamps(self):
        """carry copies variety and base_hash; a text no record holds carries unknown."""
        project = _variety_project(self, {}, {})
        sid = StringId(wp.ref("pt").path, "a", "pt")
        commit_value(project, wp.ref("pt"), "a", "pt", "Abrir", wp.engine(), run_id="v13",
                     carry={"variety": "pt-PT", "schema": "provenance.v1"})
        self.assertEqual(history(project.root, sid)[-1]["variety"], "pt-PT")
        from hub.memory import provenance as prov_mod  # noqa: PLC0415
        self.assertEqual(prov_mod.carry_of_text(project.root, sid, "never written"), {"variety": "unknown"})
        self.assertEqual(prov_mod.carry_of_text(project.root, sid, "Abrir")["variety"], "pt-PT")
        self.assertIsNone(prov_mod.carry_of_text(project.root, sid, None))
        latest = prov_mod.latest_by_key(project.root, "pt")
        self.assertEqual(latest[(sid.resource, "a")]["variety"], "pt-PT")


if __name__ == "__main__":
    unittest.main()
