"""Script varieties (zh-TW, zh-HK): engine post-edit and its reapply (WS27 task 9; Design 3a, D1).

A synthetic ``vscode_l10n_bundle`` project in a temp folder lists ``zh``
and ``zh-TW``. With a ``varieties.zh`` block with an explicit base, the
engines' answer for zh-TW gets the vocabulary rows before ``commit_value``
(engine tier kept, ``rule_rows`` and ``rule_set_hash`` recorded), and a
``variants`` run reapplies new rows to engine values at level
``translated`` only. Without the block nothing changes. No model runs: the
engine answer is a hand-made ``TranslateResult``. Chinese words come from
``chinese_rules.json`` itself, so no regional text sits in this file.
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

from hub.engines import base as eb  # noqa: E402
from hub.engines import settings as es  # noqa: E402
from hub.memory._common import StringId  # noqa: E402
from hub.memory.levels import LevelStore  # noqa: E402
from hub.memory.provenance import history  # noqa: E402
from hub.translate import runner  # noqa: E402
from hub.translate.parking import ParkingLot  # noqa: E402
from hub.variants import generate, rules, script_edit, varieties  # noqa: E402
from hub.write.commit import ProjectRef, commit_value, end_run  # noqa: E402

# The zh-TW vocabulary rows of the shipped table, (from, to) in file order.
ROWS = rules.load_language_rules("zh").post_edit["zh-TW"]
# Two rows that never overlap: "軟件"-style and "默認"-style words (indexes into ROWS).
SOFT, DEFAULT = ROWS[2], ROWS[3]
ENGLISH = {"a": "Software", "b": "Default", "c": "Network"}


def rule_set(*pairs) -> rules.RuleSet:
    """A zh-TW rule set of exactly *pairs* (substring match, as the shipped table)."""
    return rules.build_rule_set("zh-TW", [rules.Row("zh-TW", s, t) for s, t in pairs], match=rules.MATCH_SUBSTRING)


def configure(project: ProjectRef, active: bool = True) -> ProjectRef:
    """*project* reloaded with (or without) ``varieties.zh`` holding the explicit base zh-CN."""
    path = Path(project.root) / ".saropa-translate" / "config.json"
    cfg = json.loads(path.read_text(encoding="utf-8"))
    cfg.pop("varieties", None)
    # Only an explicit base switches WS27 on (the activation gate).
    if active:
        cfg["varieties"] = {"zh": {"base": "zh-CN"}}
    path.write_text(json.dumps(cfg, indent=2), encoding="utf-8")
    return ProjectRef.load(project.root, project.name, project.backup_root)


class ScriptVarietyTests(unittest.TestCase):
    """Post-edit on write, reapply on a variants run, and every value left alone."""

    def setUp(self):
        """A zh + zh-TW project with an active zh block; zh-TW starts empty."""
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name)
        raw = wp.make_project(self.tmp, ENGLISH, {"zh": {}, "zh-TW": {}})
        self.project = configure(raw)
        self.n = 0

    def tearDown(self):
        """Close open runs and remove the temp folder."""
        from hub.write import commit  # noqa: PLC0415
        for run_id in commit.open_runs():
            end_run(run_id)
        self._tmp.cleanup()

    def sid(self, key: str) -> StringId:
        """String id of *key* in zh-TW."""
        return StringId(wp.ref("zh-TW").path, key, "zh-TW")

    def newest(self, key: str) -> dict:
        """Newest provenance record of *key* in zh-TW."""
        return history(self.project.root, self.sid(key))[-1]

    def engine_answer(self, key: str, text: str, project: ProjectRef | None = None) -> str:
        """Write *text* for *key* as an engine answer through the run's write step; returns the outcome."""
        project = project or self.project
        plan = runner.plan_run(project, locales=["zh-TW"], settings=es.resolve({}), model_for=lambda _l: "m:1",
                               levels=["missing", "translated", "outdated", "failed"], keys=[key])
        item = plan.items[0]
        self.n += 1
        run_id = f"eng-{self.n}"
        result = eb.TranslateResult(text, [], 1, eb.OK, None, {})
        outcome, detail = runner._settle(project, item, result, ParkingLot.for_project(project.root), run_id)
        self.assertTrue(end_run(run_id).ok)
        self.assertIn(outcome, (runner.WRITTEN, runner.UNCHANGED), detail)
        return outcome

    def variants_run(self, project: ProjectRef | None = None):
        """Plan and apply one variants run; returns (plan, result)."""
        project = project or self.project
        self.n += 1
        run_id = f"var-{self.n}"
        plan = generate.plan_varieties(project)
        result = generate.apply_varieties(project, plan, run_id)
        self.assertTrue(end_run(run_id).ok)
        return plan, result

    def test_engine_answer_post_edited(self):
        """The engine's word becomes the zh-TW word before the write; engine tier kept, rows recorded."""
        self.engine_answer("a", SOFT[0])
        self.assertEqual(wp.locale_values(self.project, "zh-TW")["a"], SOFT[1])
        rec = self.newest("a")
        self.assertEqual((rec["tier"], rec["actor"], rec["model"]), ("local_model", "engine", "m:1"))
        full = script_edit.rule_set_for(self.project.config, self.project.config.resources[0], "zh-TW")
        self.assertEqual(rec["rule_set_hash"], full.rule_set_hash)
        self.assertEqual(len(rec["rule_rows"]), 1)

    def test_no_row_fired_still_stamps_the_set(self):
        """A clean answer is written as is, with the set hash and no rule_rows key."""
        self.engine_answer("c", "互聯")
        rec = self.newest("c")
        self.assertIn("rule_set_hash", rec)
        self.assertNotIn("rule_rows", rec)

    def test_inactive_without_explicit_base(self):
        """No varieties.zh block: the answer is written exactly as the engine gave it, no stamps, no reapply."""
        project = configure(self.project, active=False)
        self.engine_answer("a", SOFT[0], project)
        self.assertEqual(wp.locale_values(project, "zh-TW")["a"], SOFT[0])
        self.assertNotIn("rule_set_hash", self.newest("a"))
        plan = generate.plan_varieties(project)
        self.assertEqual((plan.script_locales, plan.items), ((), []))

    def test_never_skipped_by_the_engines(self):
        """zh-TW is an engine target (D1): it is in no skip list."""
        self.assertEqual(varieties.engine_skip_pairs(self.project.config), ())
        self.assertEqual(generate.engine_skip(self.project), ())

    def test_pre_ws27_value_post_edited_forward(self):
        """An engine value without rule_set_hash gets today's rows on the first variants run, tier kept."""
        commit_value(self.project, wp.ref("zh-TW"), "a", "zh-TW", SOFT[0], wp.engine(), run_id="old")
        end_run("old")
        plan, result = self.variants_run()
        self.assertEqual(plan.script_locales, ("zh-TW",))
        self.assertEqual([(i.key, i.action) for i in plan.items], [("a", "post_edit")])
        self.assertEqual(result.written, 1)
        self.assertEqual(wp.locale_values(self.project, "zh-TW")["a"], SOFT[1])
        rec = self.newest("a")
        self.assertEqual((rec["tier"], rec["engine"], rec["model"]), ("local_model", "ollama", "fake-model"))
        self.assertTrue(rec["rule_rows"] and rec["rule_set_hash"])
        again, _ = self.variants_run()
        self.assertEqual(again.items, [])

    def test_only_translated_values_reapplied(self):
        """Outdated and failed values wait for Translate; nothing is written for them."""
        for key, text in (("a", SOFT[0]), ("b", DEFAULT[0])):
            commit_value(self.project, wp.ref("zh-TW"), key, "zh-TW", text, wp.engine(), run_id="old")
        end_run("old")
        store = LevelStore.for_project(self.project.root)
        store.transition(self.sid("a"), "outdate", "scan", "audit", source_hash_before="sha256:o",
                         source_hash_after="sha256:n")
        store.transition(self.sid("b"), "fail", "validator", "hub", reason="x", finding_id="parity.count")
        plan, _ = self.variants_run()
        self.assertEqual(plan.items, [])
        self.assertEqual(wp.locale_values(self.project, "zh-TW"), {"a": SOFT[0], "b": DEFAULT[0]})

    def test_value_for_old_english_not_reapplied(self):
        """English changed with no scan yet: the reapply would hide the stale text, so it waits for Translate."""
        commit_value(self.project, wp.ref("zh-TW"), "a", "zh-TW", SOFT[0], wp.engine(), run_id="old")
        end_run("old")
        path = Path(self.project.root) / "l10n" / "bundle.l10n.json"
        path.write_bytes(wp.dump({**ENGLISH, "a": "Software now"}))
        plan, _ = self.variants_run()
        self.assertEqual(plan.items, [])
        self.assertEqual(wp.locale_values(self.project, "zh-TW")["a"], SOFT[0])

    def test_human_and_approved_values_untouched(self):
        """An owner value and an approved engine value are never post-edited."""
        commit_value(self.project, wp.ref("zh-TW"), "a", "zh-TW", SOFT[0], wp.owner(), run_id="own")
        commit_value(self.project, wp.ref("zh-TW"), "b", "zh-TW", DEFAULT[0], wp.engine(), run_id="own")
        end_run("own")
        LevelStore.for_project(self.project.root).transition(self.sid("b"), "approve_native", "owner", "o")
        plan, _ = self.variants_run()
        self.assertEqual(plan.items, [])
        self.assertEqual(wp.locale_values(self.project, "zh-TW"), {"a": SOFT[0], "b": DEFAULT[0]})

    def test_rows_added_applied_forward(self):
        """Made with one row; a second row added later is applied on top and both ids recorded."""
        first = rule_set(SOFT)
        with mock.patch.object(script_edit, "rule_set_for", return_value=first):
            self.engine_answer("a", SOFT[0] + DEFAULT[0])
        self.assertEqual(wp.locale_values(self.project, "zh-TW")["a"], SOFT[1] + DEFAULT[0])
        both = rule_set(SOFT, DEFAULT)
        with mock.patch.object(script_edit, "rule_set_for", return_value=both):
            plan, _ = self.variants_run()
        self.assertEqual([i.action for i in plan.items], ["post_edit"])
        self.assertEqual(wp.locale_values(self.project, "zh-TW")["a"], SOFT[1] + DEFAULT[1])
        self.assertEqual(self.newest("a")["rule_rows"], sorted(both.row_ids))
        self.assertEqual(self.newest("a")["rule_set_hash"], both.rule_set_hash)

    def test_rule_changed_listed_then_cleared_by_translate_again(self):
        """A used row removed: the value is listed and kept; an engine rerun with the same text revalidates it."""
        with mock.patch.object(script_edit, "rule_set_for", return_value=rule_set(SOFT, DEFAULT)):
            self.engine_answer("a", SOFT[0])
        stored = wp.locale_values(self.project, "zh-TW")["a"]
        later = rule_set(DEFAULT)
        with mock.patch.object(script_edit, "rule_set_for", return_value=later):
            plan, _ = self.variants_run()
            self.assertEqual(plan.rules_changed, [(wp.ref("zh-TW").path, "a", "zh-TW")])
            self.assertEqual(plan.items, [])
            self.assertEqual(wp.locale_values(self.project, "zh-TW")["a"], stored)
            # Translate Again: the engine returns the stored text; the write records today's stamps.
            self.assertEqual(self.engine_answer("a", stored), runner.UNCHANGED)
            rec = self.newest("a")
            self.assertTrue(rec["revalidated"])
            self.assertEqual(rec["rule_set_hash"], later.rule_set_hash)
            self.assertNotIn("rule_rows", rec)
            again, _ = self.variants_run()
        self.assertEqual((again.rules_changed, again.items), ([], []))

    def test_daemon_commit_post_edits(self):
        """A queued job's write step post-edits exactly as a run does (the daemon path)."""
        from datetime import datetime, timezone  # noqa: PLC0415

        from daemon import schema  # noqa: PLC0415
        from hub.engines.fake import FakeBackend  # noqa: PLC0415
        from hub.settings import register  # noqa: PLC0415
        from hub.settings import store as settings_store  # noqa: PLC0415
        from hub.translate import jobs  # noqa: PLC0415

        hub = self.tmp / "hub"
        hub.mkdir()
        register.add(hub, self.project.root, self.project.name)
        settings_store.apply_change({"scope": "shared", "path": "shared.engine.model", "value": "fake-model:9b",
                                     "reason": "test"}, hub)
        now = datetime(2026, 12, 3, 12, 0, tzinfo=timezone.utc)
        job = schema.new_job(schema.owner_record("dashboard", now, session_verified=True), self.project.name,
                             ["zh-TW"], now)
        parts, runner_ = jobs.make_run_parts(hub, backend_factory=lambda j, s: FakeBackend(["ok"]),
                                             backup_root=self.tmp / "bk")
        self.assertEqual(parts.commit(job, "zh-TW", {"a": SOFT[0]}), {})
        runner_.end(job["job_id"])
        self.assertEqual(wp.locale_values(self.project, "zh-TW")["a"], SOFT[1])
        self.assertTrue(self.newest("a")["rule_rows"])

    def test_hand_edit_never_reapplied(self):
        """A text changed outside the hub after the engine wrote it is not an engine value any more."""
        commit_value(self.project, wp.ref("zh-TW"), "a", "zh-TW", "互聯", wp.engine(), run_id="old")
        end_run("old")
        path = Path(self.project.root) / wp.ref("zh-TW").path
        path.write_bytes(wp.dump({"a": SOFT[0]}))
        plan, _ = self.variants_run()
        self.assertEqual(plan.items, [])
        self.assertEqual(wp.locale_values(self.project, "zh-TW")["a"], SOFT[0])


if __name__ == "__main__":
    unittest.main()
