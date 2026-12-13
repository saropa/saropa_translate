"""Quality levels: every C12 transition row, actors, reasons, history and undo (WS09 task 9).

Each rule in ``hub.memory.levels.RULES`` is one C12 row; every row is
exercised from every source level with every allowed actor, and refused
without its required reason or finding id. Disallowed transitions, open
C12 points, blocked strings and undo are tested on their own.
"""
from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

# Cache isolation first (repo rule), then the hub test environment.
_SHARED = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(_SHARED / "i18n" / "tests"))
import _isolation  # noqa: E402,F401
import _hub_env  # noqa: E402,F401  (after _isolation)

from hub.memory import levels as lv  # noqa: E402
from hub.memory._common import StringId, value_hash  # noqa: E402
from hub.memory._jsonl import StoreReadError  # noqa: E402
from hub.validate import finding  # noqa: E402
from hub.validate.levels import IMPORT, LEVELS, outcome  # noqa: E402

SID = StringId("l10n/bundle.l10n.de.json", "a", "de")
HASHES = {"source_hash_before": "sha256:old", "source_hash_after": "sha256:new"}


def _args(rule: lv.Rule) -> dict:
    """The required fields of *rule*, filled."""
    out = {}
    if rule.reason:
        out["reason"] = "because"
    if rule.finding:
        out["finding_id"] = "parity.count"
    if rule.source_hashes:
        out.update(HASHES)
    # WS27 rows name their own required record keys (base hashes, varieties).
    for key in rule.needs:
        out[key] = f"x-{key}"
    return out


class _Base(unittest.TestCase):
    """A fresh store per test."""

    def setUp(self):
        """Temp project."""
        self._tmp = tempfile.TemporaryDirectory()
        self.store = lv.LevelStore.for_project(Path(self._tmp.name))

    def tearDown(self):
        """Remove the temp folder."""
        self._tmp.cleanup()

    def fresh(self) -> lv.LevelStore:
        """Another empty store in this test's temp folder."""
        sub = Path(tempfile.mkdtemp(dir=self._tmp.name))
        return lv.LevelStore.for_project(sub)


class RuleRowTests(_Base):
    """Every C12 row, from every source level, by every allowed actor."""

    def test_every_row(self):
        """Allowed with its required fields; the record holds from, to, actor and reason."""
        for rule in lv.RULES:
            for source in sorted(rule.sources):
                for actor in sorted(rule.actors):
                    with self.subTest(row=rule.row, source=source, actor=actor):
                        store = self.fresh()
                        if rule.target == lv.BEFORE_BLOCK:
                            store.transition(SID, lv.BLOCK, "owner", "o", reason="hold", initial="translated")
                        rec = store.transition(SID, rule.action, actor, "name", level_from=source
                                               if rule.target != lv.BEFORE_BLOCK else None, **_args(rule))
                        want = {lv.SAME: source, lv.BEFORE_BLOCK: "translated"}.get(rule.target, rule.target)
                        self.assertEqual((rec["level_from"], rec["level_to"]), (source, want))
                        self.assertEqual((rec["actor_kind"], rec["action"]), (actor, rule.action))
                        self.assertEqual(store.level(SID), want)

    def test_required_fields_refused(self):
        """A row that needs a reason, finding id or source hashes refuses without each one."""
        for rule in lv.RULES:
            source = sorted(rule.sources)[0]
            actor = sorted(rule.actors)[0]
            full = _args(rule)
            for missing in full:
                # The two source hashes are one requirement; dropping either refuses.
                with self.subTest(row=rule.row, missing=missing):
                    store = self.fresh()
                    if rule.target == lv.BEFORE_BLOCK:
                        store.transition(SID, lv.BLOCK, "owner", "o", reason="hold", initial="translated")
                        source = None
                    args = {k: v for k, v in full.items() if k != missing}
                    with self.assertRaises(lv.TransitionRefused):
                        store.transition(SID, rule.action, actor, "name", level_from=source, **args)

    def test_every_level_is_reachable_and_known(self):
        """The rules only name C12 levels (plus import as a source)."""
        for rule in lv.RULES:
            self.assertTrue(rule.sources <= set(LEVELS) | {IMPORT}, rule.row)
            self.assertIn(rule.target, set(LEVELS) | {lv.SAME, lv.BEFORE_BLOCK}, rule.row)
        targets = {r.target for r in lv.RULES} - {lv.SAME, lv.BEFORE_BLOCK}
        self.assertEqual(targets, set(LEVELS))


class RefusalTests(_Base):
    """Transitions C12 does not allow."""

    def test_disallowed(self):
        """Wrong actor or wrong source level is refused."""
        cases = [
            ("translated", lv.APPROVE_NATIVE, "engine", {}),          # engines never approve
            ("translated", lv.APPROVE_NATIVE, "judge", {}),           # the judge gives blind approval only
            ("native_approved", lv.WRITE, "engine", {}),              # machine never overwrites approval
            ("blind_approved", lv.WRITE, "engine", {}),
            ("native_approved", lv.WRITE, "owner", {"reason": "x"}),  # owner clears first (manual level open)
            ("missing", lv.FAIL, "validator", {"reason": "x", "finding_id": "empty"}),  # never at write time
            ("native_approved", lv.FAIL, "validator", {"reason": "x", "finding_id": "empty"}),  # level stays
            ("translated", lv.QUEUE, "owner", {}),                    # upgrade queue is off by default
            ("translated", lv.BLOCK, "native_reviewer", {"reason": "x"}),  # C12 open point 9
            ("missing", lv.OUTDATE, "scan", HASHES),                  # nothing to outdate
            ("outdated", lv.WRITE, "import", {}),
            ("translated", lv.CLEAR, "engine", {"reason": "x"}),
        ]
        for level, action, actor, extra in cases:
            with self.subTest(level=level, action=action, actor=actor), self.assertRaises(lv.TransitionRefused):
                self.fresh().transition(SID, action, actor, "n", level_from=level, **extra)

    def test_upgrade_queue_option(self):
        """Queueing translated strings works only with the option on (R32, default off)."""
        rec = self.store.transition(SID, lv.QUEUE, "owner", "o", level_from="translated", allow_upgrade=True)
        self.assertEqual(rec["level_to"], "translated")

    def test_restore_approval_refused_by_ruling(self):
        """Re-approving an outdated value is refused: it is always translated again (owner ruling, C12 point 8)."""
        with self.assertRaises(lv.TransitionRefused) as cm:
            self.store.transition(SID, lv.RESTORE_APPROVAL, "owner", "o", reason="x", level_from="outdated")
        self.assertIn("point 8", str(cm.exception))

    def test_reject_clears_to_missing(self):
        """A rejected meaning goes to missing from every level it allows, by a person, with a reason (C12 point 3)."""
        for level in ("translated", "blind_approved", "native_approved", "outdated", "failed"):
            for actor in ("owner", "native_reviewer"):
                with self.subTest(level=level, actor=actor):
                    rec = self.fresh().transition(SID, lv.REJECT, actor, "o", reason="wrong sense",
                                                  level_from=level)
                    self.assertEqual(rec["level_to"], "missing")
        # A machine never rejects, and a rejection without its reason is refused.
        for actor, extra in (("engine", {"reason": "x"}), ("judge", {"reason": "x"}), ("owner", {})):
            with self.subTest(actor=actor, extra=extra), self.assertRaises(lv.TransitionRefused):
                self.fresh().transition(SID, lv.REJECT, actor, "o", level_from="translated", **extra)

    def test_blocked_only_unblocks(self):
        """A blocked string is never queued, written, cleared or blocked again until unblocked."""
        self.store.transition(SID, lv.BLOCK, "owner", "o", reason="legal", initial="failed")
        for action, actor, extra in ((lv.QUEUE, "owner", {}), (lv.WRITE, "engine", {}),
                                     (lv.CLEAR, "owner", {"reason": "x"}), (lv.BLOCK, "owner", {"reason": "x"}),
                                     (lv.FAIL, "validator", {"reason": "x", "finding_id": "empty"})):
            with self.subTest(action=action), self.assertRaises(lv.TransitionRefused):
                self.store.transition(SID, action, actor, "n", **extra)
        rec = self.store.transition(SID, lv.UNBLOCK, "owner", "o", reason="cleared by legal")
        self.assertEqual(rec["level_to"], "failed")

    def test_unknown_action_or_actor(self):
        """Typos never pass as a rule."""
        with self.assertRaises(lv.TransitionRefused):
            self.store.transition(SID, "approve", "owner", "o")
        with self.assertRaises(lv.TransitionRefused):
            self.store.transition(SID, lv.WRITE, "robot", "o")


class HistoryTests(_Base):
    """Append-only history and undo."""

    def test_outdated_drops_approval_keeps_value(self):
        """Owner decision: outdated keeps the shipped value (hash unchanged) and drops approval."""
        self.store.transition(SID, lv.APPROVE_NATIVE, "native_reviewer", "r", initial="translated")
        rec = self.store.transition(SID, lv.OUTDATE, "scan", "audit", value_before="Speichern",
                                    value_after="Speichern", **HASHES)
        self.assertEqual((rec["level_from"], rec["level_to"]), ("native_approved", "outdated"))
        self.assertEqual(rec["value_hash_before"], rec["value_hash_after"])
        self.assertFalse(lv.is_approved(self.store.level(SID)))

    def test_undo_appends(self):
        """Undo adds a record that reverses the level and never deletes one."""
        first = self.store.transition(SID, lv.WRITE, "engine", "m", value_after="Speichern")
        self.store.transition(SID, lv.APPROVE_NATIVE, "owner", "o")
        before = self.store.path.read_bytes()
        latest = self.store.history(SID)[-1]
        with self.assertRaises(lv.TransitionRefused):
            self.store.undo(latest["id"], "o", "")
        with self.assertRaises(lv.TransitionRefused):
            self.store.undo(first["id"], "o", "not the latest")
        rec = self.store.undo(latest["id"], "o", "approved by mistake")
        self.assertEqual((rec["level_from"], rec["level_to"], rec["undo_of"]),
                         ("native_approved", "translated", latest["id"]))
        self.assertTrue(self.store.path.read_bytes().startswith(before))
        self.assertEqual(len(self.store.history(SID)), 3)
        self.assertEqual(self.store.level(SID), "translated")

    def test_record_fields(self):
        """C12 history fields: identity, levels, action, actor, reason, finding, hashes, time."""
        rec = self.store.transition(SID, lv.FAIL, "validator", "hub", reason="scan", finding_id="residue.mask",
                                    level_from="translated", value_before="x __PH0__", value_after="x __PH0__")
        for name in ("id", "time", "resource", "key", "locale", "level_from", "level_to", "action",
                     "actor_kind", "actor_name", "reason", "finding_id", "action_id", "value_hash_before",
                     "value_hash_after"):
            self.assertIn(name, rec)
        self.assertEqual(rec["value_hash_before"], value_hash("x __PH0__"))
        self.assertNotIn("value_before", rec)

    def test_damaged_history_is_loud(self):
        """An unknown level in the file stops every query (invariant 3)."""
        self.store.path.parent.mkdir(parents=True, exist_ok=True)
        self.store.path.write_text('{"action":"write","level_to":"great","key":"a"}\n', encoding="utf-8")
        with self.assertRaises(StoreReadError):
            self.store.level(SID)


class VarietyRowTests(_Base):
    """WS27 Design 6c rows: outdate_base, variety_prune, outdate_variety, and was_approved."""

    def test_actor_limits(self):
        """Each WS27 row takes only its own actor: scan, engine, owner."""
        base = {"base_hash_before": "sha256:a", "base_hash_after": "sha256:b"}
        cases = [
            (lv.OUTDATE_BASE, "engine", base),
            (lv.OUTDATE_BASE, "owner", base),
            (lv.PRUNE, "owner", {"reason": "x", "base_hash_after": "sha256:b"}),
            (lv.PRUNE, "agent", {"reason": "x", "base_hash_after": "sha256:b"}),
            (lv.OUTDATE_VARIETY, "scan", {"reason": "x", "variety_before": "pt-PT", "variety_after": "pt-BR"}),
        ]
        for action, actor, extra in cases:
            with self.subTest(action=action, actor=actor), self.assertRaises(lv.TransitionRefused):
                self.fresh().transition(SID, action, actor, "n", level_from="translated", **extra)

    def test_sources(self):
        """A prune never removes an approved level; outdate rows never start from missing."""
        with self.assertRaises(lv.TransitionRefused):
            self.fresh().transition(SID, lv.PRUNE, "engine", "n", level_from="native_approved", reason="x",
                                    base_hash_after="sha256:b")
        with self.assertRaises(lv.TransitionRefused):
            self.fresh().transition(SID, lv.OUTDATE_BASE, "scan", "n", level_from="missing",
                                    base_hash_before="sha256:a", base_hash_after="sha256:b")

    def test_keys_only_when_given(self):
        """Base hashes land in their own keys, never in source_hash; old rows keep their shape."""
        rec = self.store.transition(SID, lv.OUTDATE_BASE, "scan", "variants", level_from="translated",
                                    base_hash_before="sha256:a", base_hash_after="sha256:b")
        self.assertEqual((rec["base_hash_before"], rec["base_hash_after"]), ("sha256:a", "sha256:b"))
        self.assertIsNone(rec["source_hash_after"])
        plain = self.fresh().transition(SID, lv.WRITE, "engine", "m", value_after="x")
        for key in lv.EXTRA_KEYS:
            self.assertNotIn(key, plain)

    def test_old_records_still_load(self):
        """A history written before WS27 (no new keys) reads as before."""
        self.store.path.parent.mkdir(parents=True, exist_ok=True)
        self.store.path.write_text('{"action":"write","level_to":"translated","level_from":"missing",'
                                   '"resource":"l10n/bundle.l10n.de.json","key":"a","locale":"de"}\n',
                                   encoding="utf-8")
        self.assertEqual(self.store.level(SID), "translated")

    def test_was_approved(self):
        """Approved, then outdated by the base: formerly approved until a new write."""
        self.store.transition(SID, lv.APPROVE_NATIVE, "owner", "o", initial="translated")
        self.store.transition(SID, lv.OUTDATE_BASE, "scan", "variants", base_hash_before="sha256:a",
                              base_hash_after="sha256:b")
        self.assertTrue(lv.was_approved(self.store.history(SID)))
        self.store.transition(SID, lv.WRITE, "owner", "o", reason="kept", value_after="x")
        self.assertFalse(lv.was_approved(self.store.history(SID)))

    def test_outdated_without_approval_is_not_formerly_approved(self):
        """An outdate from translated says nothing about approval."""
        self.store.transition(SID, lv.OUTDATE, "scan", "audit", initial="translated", **HASHES)
        self.assertFalse(lv.was_approved(self.store.history(SID)))


class ValidatorAgreementTests(unittest.TestCase):
    """WS03's validator outcomes agree with the fail rule here."""

    def test_outcome_matches_fail_rule(self):
        """Where WS03 moves a level to failed, the fail rule allows it; where it keeps, no rule does."""
        hard = [finding("parity.count", "x")]
        fail = next(r for r in lv.RULES if r.action == lv.FAIL)
        for level in (*LEVELS, IMPORT):
            out = outcome(level, hard)
            with self.subTest(level=level):
                self.assertEqual(out.changed, level in fail.sources)


if __name__ == "__main__":
    unittest.main()
