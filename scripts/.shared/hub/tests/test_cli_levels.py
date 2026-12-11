"""Quality levels per string (WS07 task 8, contract C12): list, scopes, actions, detection.

Why these tests: C12 asks for "view, filter and act" at every scope
(string, selection, key, language, project, level). Acceptance: each
action at each scope on a fixture project, a blocked string is skipped,
and history records are written through WS09 (``LevelStore``,
``commit_value``). The tests also pin the safety rules: a dry run writes
nothing, ``--apply`` writes only into a registered project whose
migration is approved, ``reject`` stays refused while C12 open point 3 is
undecided, and a damaged value cannot be approved.
"""
from __future__ import annotations

import sys
from pathlib import Path

# Cache isolation first (repo rule), then the hub test environment.
_SHARED = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(_SHARED / "i18n" / "tests"))
import _isolation  # noqa: E402,F401
import _hub_env  # noqa: E402,F401  (after _isolation)

import contextlib  # noqa: E402
import io  # noqa: E402
import json  # noqa: E402
import shutil  # noqa: E402
import tempfile  # noqa: E402
import unittest  # noqa: E402
from unittest import mock  # noqa: E402

from hub import cli, project_config  # noqa: E402
from hub.audit import levels as lvl  # noqa: E402
from hub.memory import LevelStore  # noqa: E402

SEEDED = _hub_env.fixture_dir("audit") / "seeded"
DE = "lib/l10n/app_de.arb"
FR = "lib/l10n/app_fr.arb"
JA = "lib/l10n/app_ja.arb"
REASON = "test reason"


class _Project(unittest.TestCase):
    """A writable copy of the seeded fixture, registered with migration approved."""

    approved = True

    def setUp(self):
        """Copy the fixture and write the registry into a temp hub folder."""
        self._tmp = tempfile.TemporaryDirectory(prefix="saropa_levels_test_")
        self.hub = Path(self._tmp.name) / "hub"
        self.hub.mkdir()
        self.root = Path(self._tmp.name) / "seeded"
        shutil.copytree(SEEDED, self.root)
        (self.hub / "registry.json").write_text(json.dumps({"schema": "registry.v1", "projects": {
            "seeded_app": {"path": str(self.root), "migration_approved": self.approved}}}), encoding="utf-8")

    def tearDown(self):
        """Remove the temp folders."""
        self._tmp.cleanup()

    def rows(self) -> list[lvl.Row]:
        """Every string of the copy, with levels from its history."""
        return lvl.collect(self.root, project_config.load(self.root))

    def cli(self, *argv: str) -> tuple[int, str, str]:
        """``levels ...`` against the copy, in English."""
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            try:
                code = cli.main(["--ui-locale", "en", "--settings-dir", str(self.hub), "levels", *argv])
            except SystemExit as exc:
                code = int(exc.code or 0)
        return code, out.getvalue(), err.getvalue()

    def records(self) -> list[dict]:
        """The WS09 level history of the copy."""
        return LevelStore.for_project(self.root).records()

    def level(self, resource: str, key: str, locale: str) -> str:
        """Current level of one string."""
        return next(r.level for r in self.rows() if (r.resource, r.key, r.locale) == (resource, key, locale))


class ListTests(_Project):
    """Derived levels and the list output."""

    def test_derived_levels(self):
        """No history: missing, failed (hard finding) or translated; none recorded."""
        counts = lvl.counts(self.rows())
        self.assertEqual(counts, {"missing": 7, "failed": 2, "translated": 9, "blind_approved": 0,
                                  "native_approved": 0, "blocked": 0, "outdated": 0})
        self.assertFalse(any(r.recorded for r in self.rows()))

    def test_list_formats_and_filters(self):
        """JSON carries counts and strings; filters narrow; list writes nothing."""
        code, out, _ = self.cli("list", "seeded_app", "--level", "failed", "--format", "json")
        self.assertEqual(code, 0)
        data = json.loads(out)
        self.assertEqual([(s["key"], s["locale"], s["findings"]) for s in data["strings"]],
                         [("greeting", "de", ["parity.count"]), ("title", "fr", ["residue.qmark"])])
        code, out, _ = self.cli("list", "seeded_app", "--check", "residue.qmark", "--format", "csv")
        self.assertEqual(out.splitlines(), ["resource,key,locale,level,recorded,findings",
                                            f"{FR},title,fr,failed,no,residue.qmark"])
        code, out, _ = self.cli("list", "seeded_app", "--key", "nothing*")
        self.assertEqual(out, "No strings match.\n")
        self.assertEqual(self.records(), [])

    def test_progress_names_each_language_file(self):
        """With SAROPA_PROGRESS=json, list and preview say which language file they read, N of M.

        Owner report 2026-12-10: Review sat on one step for minutes with no sign of life during these reads.
        """
        from hub.cli import _common  # noqa: PLC0415
        prefix = "saropa-progress:"
        for argv in (("list", "seeded_app", "--format", "json"), ("preview", "seeded_app", "--format", "json")):
            with mock.patch.dict("os.environ", {_common.PROGRESS_ENV: _common.PROGRESS_MODE}):
                code, _out, err = self.cli(*argv)
            self.assertIn(code, (0, 1), err)
            lines = [json.loads(line[len(prefix):]) for line in err.splitlines() if line.startswith(prefix)]
            reads = [e for e in lines if e["step"] == "read_language"]
            # The seeded fixture has three language files (de, fr, ja): one line each, counted 1 to 3 of 3.
            self.assertEqual([(e["done"], e["total"]) for e in reads], [(1, 3), (2, 3), (3, 3)], argv)
            self.assertTrue(all("item" not in e for e in reads), "item is a run screen's per-language count")
            # The label names each language; the raw tag ("id") meant nothing to the reader (owner report).
            self.assertEqual(sorted(e["label"] for e in reads),
                             ["Reading French translations", "Reading German translations",
                              "Reading Japanese translations"])
        # A person at a console gets no machine lines.
        _code, _out, err = self.cli("list", "seeded_app", "--format", "json")
        self.assertNotIn(prefix, err)

    def test_progress_counts_languages_when_english_is_in_several_files(self):
        """saropa.com's English is split over many files: progress still counts one step per language.

        Owner report: the header read "347 of 24", one step per English file and language against a total
        of languages.
        """
        from hub.adapters import base  # noqa: PLC0415

        # A fake adapter with three English files and two languages; only the loop shape is under test.
        adapter = mock.Mock()
        adapter.discover.return_value = (
            [base.ResourceRef("fake", f"en/{n}.json", "en", "en", True) for n in range(3)]
            + [base.ResourceRef("fake", f"{tag}.json", tag, tag, False) for tag in ("de", "fr")])
        adapter.read.return_value = []
        config = mock.Mock(resources=[mock.Mock(adapter="fake", cfg={})])
        seen: list[tuple[str, int, int]] = []
        with mock.patch.object(lvl.adapters, "get", return_value=adapter):
            lvl.collect(self.root, config, hub=self.hub, on_file=lambda *call: seen.append(call))
        self.assertEqual(seen, [("de", 1, 2), ("fr", 2, 2)])

    def test_streamed_json_matches_print_json(self):
        """print_json_list writes exactly what print_json writes for the same document (it only streams)."""
        from hub.cli import _common  # noqa: PLC0415

        cases = [({"counts": {"a": 1, "b": {"c": [1, 2]}}}, [{"k": "é", "n": [1, {"x": None}]}, {"k": "two"}]),
                 ({"counts": {}}, []),
                 ({}, [{"only": True}])]
        for head, items in cases:
            want, got = io.StringIO(), io.StringIO()
            with contextlib.redirect_stdout(want):
                _common.print_json({**head, "strings": items})
            with contextlib.redirect_stdout(got):
                _common.print_json_list(head, "strings", iter(items))
            self.assertEqual(got.getvalue(), want.getvalue())

    def test_review_rows_keeps_what_a_review_shows(self):
        """--review-rows drops missing and plain translated strings; the counts stay whole."""
        code, out, _ = self.cli("list", "seeded_app", "--review-rows", "--format", "json")
        self.assertEqual(code, 0)
        data = json.loads(out)
        self.assertEqual([(s["key"], s["locale"], s["level"]) for s in data["strings"]],
                         [("greeting", "de", "failed"), ("title", "fr", "failed")])
        self.assertEqual((data["counts"]["missing"], data["counts"]["translated"]), (7, 9))

    def test_made_by_reads_the_language_history(self):
        """UI plan 9.9: --made-by names the maker from provenance/<locale>.jsonl; other rows say unknown.

        Why: Review showed "Maker not recorded" for approved and locked rows because the levels list
        carried no maker; the history file has it for every text the tool wrote.
        """
        from hub.memory import provenance as prov  # noqa: PLC0415
        from hub.memory._common import StringId  # noqa: PLC0415

        made = prov.Provenance(tier="local_model", engine="ollama", model="qwen3.5:9b", model_digest=None,
                               prompt_version=None, validator_version="test", actor="engine")
        prov.record(self.root, StringId(DE, "greeting", "de"), made, "Hallo", None, "run-1")
        code, out, _ = self.cli("list", "seeded_app", "--locale", "de", "--format", "json", "--made-by")
        self.assertEqual(code, 0)
        makers = {s["key"]: (s["engine"], s["model"]) for s in json.loads(out)["strings"]}
        self.assertEqual(makers["greeting"], ("hub", "qwen3.5:9b"))
        # A text no record wrote has no maker anywhere.
        self.assertTrue(all(m == ("unknown", "") for k, m in makers.items() if k != "greeting"), makers)
        # Without the flag the shape is unchanged (the extension's other readers).
        code, out, _ = self.cli("list", "seeded_app", "--locale", "de", "--format", "json")
        self.assertNotIn("engine", json.loads(out)["strings"][0])

    def test_unknown_level_and_bad_selection(self):
        """argparse refuses an unknown level (exit 2); a broken --select file is a usage error."""
        self.assertEqual(self.cli("list", "seeded_app", "--level", "good")[0], 2)
        bad = Path(self._tmp.name) / "sel.json"
        bad.write_text('{"resource": "x"}', encoding="utf-8")
        self.assertEqual(self.cli("list", "seeded_app", "--select", str(bad))[0], 2)


class ScopeMatrixTests(_Project):
    """Each action at each C12 scope: the affected count before applying."""

    def scope_filters(self) -> dict[str, lvl.Filter]:
        """One filter per C12 scope."""
        return {
            "string": lvl.Filter(resources=frozenset({DE}), keys=("title",), locales=frozenset({"de"})),
            "selection": lvl.Filter(selection=frozenset({(DE, "title", "de"), (JA, "title", "ja")})),
            "key": lvl.Filter(keys=("title",)),
            "language": lvl.Filter(locales=frozenset({"fr"})),
            "project": lvl.Filter(),
            "level": lvl.Filter(levels=frozenset({"missing"})),
        }

    # Expected strings that would change: action -> scope -> count.
    EXPECTED = {
        "queue":   {"string": 0, "selection": 1, "key": 2, "language": 1, "project": 9, "level": 7},
        "clear":   {"string": 1, "selection": 1, "key": 2, "language": 6, "project": 11, "level": 0},
        "approve": {"string": 1, "selection": 1, "key": 1, "language": 5, "project": 9, "level": 0},
        "reject":  {"string": 0, "selection": 0, "key": 0, "language": 0, "project": 0, "level": 0},
        "block":   {"string": 1, "selection": 2, "key": 3, "language": 6, "project": 18, "level": 7},
        "unblock": {"string": 0, "selection": 0, "key": 0, "language": 0, "project": 0, "level": 0},
    }

    def test_counts_per_action_and_scope(self):
        """The plan's change count matches the fixture for every action and scope."""
        rows = self.rows()
        for scope, flt in self.scope_filters().items():
            chosen = lvl.select(rows, flt)
            for action, by_scope in self.EXPECTED.items():
                with self.subTest(action=action, scope=scope):
                    plan = lvl.plan(action, chosen, reason=REASON)
                    self.assertEqual(len(plan.changes), by_scope[scope])
                    self.assertEqual(len(plan.changes) + len(plan.skipped), len(chosen))

    def test_apply_each_action_through_cli(self):
        """Each action applied at one scope moves the levels and writes history through WS09."""
        self.assertEqual(self.cli("approve", "seeded_app", "--locale", "de", "--apply")[0], 0)
        self.assertEqual(self.level(DE, "title", "de"), "native_approved")
        self.assertEqual(self.cli("queue", "seeded_app", "--level", "missing", "--apply")[0], 0)
        self.assertEqual(self.level(JA, "save", "ja"), "missing")
        self.assertEqual(self.cli("block", "seeded_app", "--key", "items", "--reason", REASON, "--apply")[0], 0)
        self.assertEqual(self.level(FR, "items", "fr"), "blocked")
        self.assertEqual(self.cli("unblock", "seeded_app", "--key", "items", "--reason", REASON, "--apply")[0], 0)
        self.assertEqual(self.level(DE, "items", "de"), "native_approved")
        self.assertEqual(self.level(FR, "items", "fr"), "translated")
        code, out, _ = self.cli("reject", "seeded_app", "--key", "title", "--reason", REASON, "--apply")
        self.assertEqual(code, 0)
        self.assertIn("C12 open point 3", out)
        recs = self.records()
        self.assertEqual({r["action"] for r in recs}, {"approve_native", "queue", "block", "unblock"})
        # One action id per bulk action (C12: one actions row per bulk action).
        self.assertEqual(len({r["action_id"] for r in recs}), 4)
        self.assertTrue(all(r["actor_kind"] == "owner" and r["actor_name"] == "cli" for r in recs))
        self.assertTrue(all(r["reason"] == REASON for r in recs if r["action"] in ("block", "unblock")))

    def test_clear_removes_values_through_commit_value(self):
        """clear at language scope: values leave the file, backups are made, levels become missing."""
        code, out, _ = self.cli("clear", "seeded_app", "--locale", "fr", "--key", "t*", "--reason", REASON,
                                "--apply")
        self.assertEqual(code, 0, out)
        data = json.loads((self.root / FR).read_text(encoding="utf-8"))
        self.assertNotIn("title", data)
        self.assertIn("greeting", data)
        self.assertEqual(self.level(FR, "title", "fr"), "missing")
        self.assertTrue(any((self.hub / "backups").rglob("*.arb")))
        (rec,) = self.records()
        self.assertEqual((rec["action"], rec["reason"]), ("clear", REASON))
        # The bulk action id reaches the WS09 record (commit_value action_id=).
        self.assertIsNotNone(rec["action_id"])

    def test_reason_required(self):
        """clear, block and unblock without a reason skip every string."""
        for action in ("clear", "block"):
            with self.subTest(action=action):
                code, out, _ = self.cli(action, "seeded_app", "--key", "title", "--apply")
                self.assertIn("a reason is required", out)
        self.assertEqual(self.records(), [])


class SafetyTests(_Project):
    """Blocked strings, damaged values, dry runs."""

    def test_blocked_string_is_skipped(self):
        """A blocked string is skipped by every action but unblock."""
        self.assertEqual(self.cli("block", "seeded_app", "--resource", DE, "--key", "title", "--locale", "de",
                                  "--reason", REASON, "--apply")[0], 0)
        for action in ("queue", "clear", "approve"):
            with self.subTest(action=action):
                code, out, _ = self.cli(action, "seeded_app", "--key", "title", "--locale", "de", "--reason", REASON)
                self.assertIn("title [de]: the string is blocked; unblock it first", out)
                self.assertIn("0 string(s) would change, 1 skipped", out)

    def test_damaged_value_cannot_be_approved(self):
        """greeting [de] has a parity finding: approve skips it."""
        _, out, _ = self.cli("approve", "seeded_app", "--key", "greeting", "--locale", "de")
        self.assertIn("hard findings (parity.count)", out)

    def test_dry_run_writes_nothing(self):
        """Without --apply: the count, the dry-run line, no history, no file change."""
        before = (self.root / DE).read_bytes()
        code, out, _ = self.cli("clear", "seeded_app", "--reason", REASON)
        self.assertEqual(code, 0)
        self.assertIn("clear: 11 string(s) would change, 7 skipped.", out)
        self.assertIn("Dry run", out)
        self.assertEqual(self.records(), [])
        self.assertEqual((self.root / DE).read_bytes(), before)
        self.assertFalse((self.hub / "backups").exists())

    def test_unregistered_folder_is_never_written(self):
        """A project given by path has no recorded approval: --apply is refused."""
        code, _, err = self.cli("block", str(self.root), "--key", "title", "--reason", REASON, "--apply")
        self.assertEqual(code, 1)
        self.assertIn("not a registered project", err)
        self.assertEqual(self.records(), [])


class NotApprovedTests(_Project):
    """A registered project whose migration is not approved."""

    approved = False

    def test_apply_refused_dry_run_allowed(self):
        """The dry run works; --apply is refused and writes nothing (D30)."""
        self.assertEqual(self.cli("block", "seeded_app", "--key", "title", "--reason", REASON)[0], 0)
        code, _, err = self.cli("block", "seeded_app", "--key", "title", "--reason", REASON, "--apply")
        self.assertEqual(code, 1)
        self.assertIn("migration of seeded_app is not approved", err)
        self.assertFalse((self.root / ".saropa-translate" / "levels.jsonl").exists())


class DetectTests(_Project):
    """Source-change detection marks outdated."""

    def test_changed_english_marks_approved_string_outdated(self):
        """Approve de, change one English text, detect: that string becomes outdated with both hashes."""
        self.assertEqual(self.cli("approve", "seeded_app", "--locale", "de", "--apply")[0], 0)
        en = self.root / "lib/l10n/app_en.arb"
        en.write_text(en.read_text(encoding="utf-8").replace('"Settings"', '"Preferences"'), encoding="utf-8")
        code, out, _ = self.cli("detect", "seeded_app")
        self.assertIn("1 string(s) have a changed English source; 5 have no recorded source", out)
        self.assertEqual(self.level(DE, "title", "de"), "native_approved")
        code, out, _ = self.cli("detect", "seeded_app", "--apply")
        self.assertEqual(code, 0)
        self.assertEqual(self.level(DE, "title", "de"), "outdated")
        rec = self.records()[-1]
        self.assertEqual((rec["action"], rec["actor_kind"]), ("outdate", "scan"))
        self.assertNotEqual(rec["source_hash_before"], rec["source_hash_after"])
        # A second detect finds nothing new.
        _, out, _ = self.cli("detect", "seeded_app")
        self.assertIn("0 string(s) have a changed English source", out)

    def test_block_does_not_hide_a_source_change(self):
        """Block and unblock record no English hash, so a change before unblock is still found."""
        self.cli("approve", "seeded_app", "--key", "title", "--locale", "de", "--apply")
        self.cli("block", "seeded_app", "--key", "title", "--locale", "de", "--reason", REASON, "--apply")
        en = self.root / "lib/l10n/app_en.arb"
        en.write_text(en.read_text(encoding="utf-8").replace('"Settings"', '"Preferences"'), encoding="utf-8")
        self.cli("unblock", "seeded_app", "--key", "title", "--locale", "de", "--reason", REASON, "--apply")
        changed, _ = lvl.detect_outdated(self.rows())
        self.assertEqual([(r.key, r.locale) for r in changed], [("title", "de")])


if __name__ == "__main__":
    unittest.main()
