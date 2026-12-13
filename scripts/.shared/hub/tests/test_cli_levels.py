"""Quality levels per string (WS07 task 8, contract C12): list, scopes, actions, detection.

Why these tests: C12 asks for "view, filter and act" at every scope
(string, selection, key, language, project, level). Acceptance: each
action at each scope on a fixture project, a blocked string is skipped,
and history records are written through WS09 (``LevelStore``,
``commit_value``). The tests also pin the safety rules: a dry run writes
nothing, ``--apply`` writes only into a registered project whose
migration is approved, ``reject`` removes the value and records the
rejection (C12 point 3), and a damaged value cannot be approved.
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
from hub.validate import HARD_IDS  # noqa: E402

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


def _split_english(resources: int = 1):
    """``(adapter, config)`` of fake resources, each with three English files and two languages (de, fr).

    Only the loop shape of a read is under test, so every file is empty.
    """
    from hub.adapters import base  # noqa: PLC0415

    def discover(_root, cfg):
        """The files of the resource numbered in its settings, so two resources have different paths."""
        at = cfg["n"]
        return ([base.ResourceRef("fake", f"r{at}/en/{n}.json", "en", "en", True) for n in range(3)]
                + [base.ResourceRef("fake", f"r{at}/{tag}.json", tag, tag, False) for tag in ("de", "fr")])

    adapter = mock.Mock()
    adapter.discover.side_effect = discover
    adapter.read.return_value = []
    listed = []
    for at in range(resources):
        resource = mock.Mock(adapter="fake", cfg={"n": at})
        # "name" is Mock's own argument, so it is set after construction.
        resource.name = f"fake{at}"
        listed.append(resource)
    return adapter, mock.Mock(resources=listed)


def _levels_reads_through(adapter):
    """Make ``hub.audit.levels``, and no other module, get *adapter* for every resource.

    ``hub.adapters.get`` itself must stay real: ``preview`` imports the write path on first use, and
    ``hub.write.commit`` binds ``get`` by name, so a patched ``get`` stayed in it after the patch ended
    and later tests of the same process wrote through the fake (KeyError "n" in the clear test,
    only when the runner's file split put a preview test first).
    """
    return mock.patch.object(lvl, "adapters", mock.Mock(get=mock.Mock(return_value=adapter)))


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
        adapter, config = _split_english()
        seen: list[tuple[str, int, int, str]] = []
        with _levels_reads_through(adapter):
            lvl.collect(self.root, config, hub=self.hub, on_file=lambda *call: seen.append(call))
        # One call per read, each carrying its language's number and the English file being read.
        self.assertEqual(seen, [(tag, done, 2, f"r0/en/{n}.json")
                                for done, tag in enumerate(("de", "fr"), 1) for n in range(3)])

    def test_two_resources_count_each_language_once(self):
        """Two resources with the same two languages read "of 2", never "of 4", and name each language once."""
        adapter, config = _split_english(resources=2)
        for read in (lambda sink: lvl.collect(self.root, config, hub=self.hub, on_file=sink),
                     lambda sink: lvl.preview(self.root, config, HARD_IDS, on_file=sink)):
            seen: list = []
            with _levels_reads_through(adapter):
                read(lambda *call: seen.append(call[:3]))
            # Runs of equal steps collapse to one: German in full, then French in full.
            self.assertEqual(list(dict.fromkeys(seen)), [("de", 1, 2), ("fr", 2, 2)])
            self.assertEqual(seen, sorted(seen, key=lambda call: call[1]))

    def test_one_english_file_is_named_by_no_one(self):
        """With a single read per language there is nothing to tell apart, so no file name is passed."""
        adapter, config = _split_english()
        three = adapter.discover.side_effect
        adapter.discover.side_effect = lambda root, cfg: three(root, cfg)[2:]
        seen: list = []
        with _levels_reads_through(adapter):
            lvl.collect(self.root, config, hub=self.hub, on_file=lambda *call: seen.append(call))
        self.assertEqual(seen, [("de", 1, 2, ""), ("fr", 2, 2, "")])

    def test_preview_progress_counts_languages_and_only_the_files_asked_for(self):
        """The preview has the same one-step-per-language count, and a narrowed one ends at its own total."""
        adapter, config = _split_english()
        for locales, expected in (((), [("de", 1, 2), ("fr", 2, 2)]), (("fr",), [("fr", 1, 1)])):
            seen: list = []
            with _levels_reads_through(adapter):
                lvl.preview(self.root, config, HARD_IDS, locales=locales,
                            on_file=lambda *call: seen.append(call[:3]))
            self.assertEqual(list(dict.fromkeys(seen)), expected, locales)

    def test_rows_keep_resource_english_file_language_order(self):
        """The languages are the outer loop of the read, but the rows still come in file-then-language order."""
        from hub.adapters import base  # noqa: PLC0415

        adapter, config = _split_english(resources=2)
        adapter.read.side_effect = lambda _root, _ref, source: [base.Entry(source.path, "Hi", None, "generic", {})]
        with _levels_reads_through(adapter):
            rows = lvl.collect(self.root, config, hub=self.hub)
        self.assertEqual([(r.key, r.locale) for r in rows],
                         [(f"r{at}/en/{n}.json", tag) for at in range(2) for n in range(3) for tag in ("de", "fr")])

    def test_preview_ties_follow_the_english_file_order(self):
        """Two English files with the same ID give two rows equal in file, ID and language: config order wins."""
        from hub.adapters import base  # noqa: PLC0415

        adapter, config = _split_english()
        # The English text tells the three rows apart; the empty value fails the "empty" check.
        adapter.read.side_effect = lambda _root, _ref, source: [
            base.Entry("same", f"Text of {source.path}", "", "generic", {})]
        config.dnt_terms = ()
        config.parity_exception.return_value = None
        config.identical_ok.return_value = False
        config.name = "fake"
        config.resources[0].profile = "generic"
        with _levels_reads_through(adapter):
            rows, _ = lvl.preview(self.root, config, ("empty",), locales=("de",))
        self.assertEqual([r.english for r in rows], [f"Text of r0/en/{n}.json" for n in range(3)])

    def test_an_unreadable_language_file_is_reported_once_with_no_rows(self):
        """One broken file was recorded once per English file; it is now one entry and gives no rows at all.

        Even when only the last English file fails against it, the rows of the earlier ones are dropped.
        """
        from hub.adapters import base  # noqa: PLC0415

        for failing in (("0", "1", "2"), ("2",)):
            adapter, config = _split_english()

            def read(_root, ref, source, failing=failing):
                """German cannot be read against the *failing* English files; every other read has one text."""
                if ref.locale == "de" and source.path[-6] in failing:
                    raise base.AdapterReadError("broken")
                return [base.Entry(source.path, "Hi", None, "generic", {})]

            adapter.read.side_effect = read
            unreadable: list = []
            with _levels_reads_through(adapter):
                rows = lvl.collect(self.root, config, hub=self.hub, unreadable=unreadable)
            self.assertEqual([u.locale for u in unreadable], ["de"], failing)
            self.assertEqual({r.locale for r in rows}, {"fr"}, failing)

    def test_an_english_file_that_breaks_midway_is_fatal_not_a_broken_language(self):
        """English that reads at first and fails later must not be blamed on a translation file."""
        from hub.adapters import base  # noqa: PLC0415

        adapter, config = _split_english()
        config.name = "fake"
        english_reads: list = []

        def read(_root, ref, source):
            """Each English file reads once; from the first language read on, English is broken."""
            if ref == source and len(english_reads) < 3:
                english_reads.append(source)
                return []
            raise base.AdapterReadError("English changed")

        adapter.read.side_effect = read
        unreadable: list = []
        with _levels_reads_through(adapter), self.assertRaises(lvl.AuditError):
            lvl.collect(self.root, config, hub=self.hub, unreadable=unreadable)
        self.assertEqual(unreadable, [])

    def test_an_english_file_that_vanishes_midway_is_fatal_not_all_missing(self):
        """The "file not found" of a deleted English file must not read as every text not translated."""
        from hub.adapters import base  # noqa: PLC0415

        adapter, config = _split_english()
        config.name = "fake"
        english_reads: list = []

        def read(_root, ref, source):
            """Each English file reads once, then is gone."""
            if ref == source and len(english_reads) < 3:
                english_reads.append(source)
                return []
            raise base.MissingResourceError("gone")

        adapter.read.side_effect = read
        with _levels_reads_through(adapter), self.assertRaises(lvl.AuditError):
            lvl.collect(self.root, config, hub=self.hub)

    def test_progress_label_prefers_the_projects_name_and_falls_back_to_the_tag(self):
        """The project's own language name wins; a tag nothing names is shown as it is, never an error."""
        from hub.cli import _common  # noqa: PLC0415

        own = {"de": "Swiss German"}
        report = _common.language_progress(mock.Mock(language_name=own.get))
        with mock.patch.object(_common, "progress") as line:
            report("de", 1, 2)
            report("qqq", 2, 2)
        self.assertEqual([c.args[0] for c in line.call_args_list],
                         ["Reading Swiss German translations", "Reading qqq translations"])

    def test_progress_names_the_english_file_and_is_not_sent_for_every_read(self):
        """Within one language a new file name is sent after the pause; a new language is sent at once."""
        from hub.cli import _common  # noqa: PLC0415

        now = [100.0]
        report = _common.language_progress(mock.Mock(language_name={"de": "German", "fr": "French"}.get),
                                           clock=lambda: now[0])
        with mock.patch.object(_common, "progress") as line:
            report("de", 1, 2, "i18n/home.en.json")
            now[0] += 0.1
            report("de", 1, 2, "i18n/shop.en.json")
            now[0] += _common.PART_EVERY_SECONDS
            report("de", 1, 2, "i18n/help.en.json")
            report("fr", 2, 2, "i18n/home.en.json")
        self.assertEqual([c.args[:3] for c in line.call_args_list], [
            ("Reading German translations for home.en.json", 1, 2),
            ("Reading German translations for help.en.json", 1, 2),
            ("Reading French translations for home.en.json", 2, 2)])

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
        "reject":  {"string": 1, "selection": 1, "key": 2, "language": 6, "project": 11, "level": 0},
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
        # C12 point 3: the rejected value leaves the file and its level is missing, so the next run translates it.
        code, out, _ = self.cli("reject", "seeded_app", "--key", "title", "--locale", "de", "--reason", REASON,
                                "--apply")
        self.assertEqual(code, 0, out)
        self.assertEqual(self.level(DE, "title", "de"), "missing")
        recs = self.records()
        self.assertEqual({r["action"] for r in recs}, {"approve_native", "queue", "block", "unblock", "reject"})
        # One action id per bulk action (C12: one actions row per bulk action).
        self.assertEqual(len({r["action_id"] for r in recs}), 5)
        self.assertTrue(all(r["actor_kind"] == "owner" for r in recs))
        # Level-only actions name the CLI; a rejection goes through commit_value, which names the owner.
        self.assertTrue(all(r["actor_name"] == ("owner" if r["action"] == "reject" else "cli") for r in recs))
        self.assertTrue(all(r["reason"] == REASON for r in recs if r["action"] in ("block", "unblock", "reject")))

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
        self.assertFalse((self.root / ".saropa/translate" / "levels.jsonl").exists())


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
