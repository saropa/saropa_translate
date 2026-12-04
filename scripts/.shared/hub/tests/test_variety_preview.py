"""``variety_preview`` (WS27 task 13, Design 8a): the side-by-side preview writes nothing and matches the run.

A pt + pt-PT project (WS09's ``write_project`` builder, as
``test_variants_generate.py`` uses it). Pinned here: the preview rows are
exactly the writes and removals ``apply_varieties`` then makes; no project
file and nothing under ``.saropa-translate/`` changes (bytes and
modification times); no engine is called and no go-ahead is needed; an
adapt-on language says the model step is not previewed; word diffs;
``--limit`` / ``--offset`` paging; the ``variety-preview.v1`` shape.
Regional text comes from the rule tables' JSON fixture (US spelling gate).
"""
from __future__ import annotations

import contextlib
import io
import json
import os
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

from hub.cli import variety_preview  # noqa: E402
from hub.l10n import configure  # noqa: E402
from hub.variants import generate  # noqa: E402
from hub.write.commit import ProjectRef, end_run  # noqa: E402

_CASES = json.loads((_hub_env.fixture_dir("variants") / "variety_cases.json").read_text(encoding="utf-8"))["cases"]
PT = next(c for c in _CASES if (c["base"], c["target"]) == ("pt-BR", "pt-PT") and c.get("profile") is None)
ENGLISH = {"a": "Open the file of the user", "b": "Open", "c": "Close"}


def _configure(project: ProjectRef, *, fallback: str | None = None, adapt: bool = False) -> ProjectRef:
    """*project* reloaded with an explicit pt-BR base (WS27 active) and the resource's fallback."""
    path = Path(project.root) / ".saropa-translate" / "config.json"
    cfg = json.loads(path.read_text(encoding="utf-8"))
    cfg["varieties"] = {"pt": {"base": "pt-BR", **({"adapt": True} if adapt else {})}}
    if fallback is not None:
        cfg["resources"][0]["variety_fallback"] = fallback
    path.write_text(json.dumps(cfg, indent=2), encoding="utf-8")
    return ProjectRef.load(project.root, project.name, project.backup_root)


def _snapshot(root: Path) -> dict:
    """Every file under *root*: bytes and modification time (nothing may change)."""
    return {str(p.relative_to(root)): (p.read_bytes(), os.stat(p).st_mtime_ns)
            for p in sorted(root.rglob("*")) if p.is_file()}


class PreviewTests(unittest.TestCase):
    """The preview of a pt-PT file made from bare pt."""

    @classmethod
    def setUpClass(cls):
        """English messages regardless of the machine's locale."""
        configure(locale="en")

    def setUp(self):
        """Bare pt holds a rule-bearing text and a neutral one; pt-PT holds an old copy of c."""
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name)
        raw = wp.make_project(self.tmp, ENGLISH, {"pt": {"a": PT["text"], "b": "Abrir", "c": "Fechar"},
                                                  "pt-PT": {}})
        self.project = _configure(raw)
        self.hub = self.tmp / "hub"
        self.name = wp.approve(self.hub, self.project)

    def tearDown(self):
        """Close open runs and remove the temp folder."""
        from hub.write import commit  # noqa: PLC0415
        for run_id in commit.open_runs():
            end_run(run_id)
        self._tmp.cleanup()

    def doc(self, project=None, limit=20, offset=0) -> dict:
        """The preview document of *project*."""
        project = project or self.project
        plan = generate.plan_varieties(project)
        return variety_preview.document(project, plan, limit, offset)

    def cli(self, *args: str) -> tuple[int, str]:
        """``(exit code, stdout)`` of one variety_preview command line."""
        from hub import cli  # noqa: PLC0415
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = cli.main(["--ui-locale", "en", "--settings-dir", str(self.hub), "variety_preview", self.name, *args])
        return code, out.getvalue() + err.getvalue()

    def test_rows_equal_the_writes_the_run_makes(self):
        """One plan feeds both: every row is a text apply_varieties then writes, and nothing else is written."""
        doc = self.doc()
        loc = doc["locales"][0]
        self.assertEqual((loc["locale"], loc["base"], loc["kind"]), ("pt-PT", "pt-BR", "region"))
        rows = {(r["key"], r["action"], r["result"]) for r in loc["rows"]}
        plan = generate.plan_varieties(self.project)
        result = generate.apply_varieties(self.project, plan, "preview-1")
        self.assertTrue(end_run("preview-1").ok)
        written = wp.locale_values(self.project, "pt-PT")
        self.assertEqual({(k, v) for k, _a, v in rows}, set(written.items()))
        self.assertEqual(result.written, len(rows))
        # The rule-made text comes first (writes before copies), with its English and base beside it.
        first = loc["rows"][0]
        self.assertEqual((first["key"], first["action"], first["english"], first["base_text"]),
                         ("a", "write", ENGLISH["a"], PT["text"]))
        self.assertEqual((first["current"], first["made_by_now"], first["refusal"]), (None, None, None))

    def test_writes_nothing_and_runs_no_model(self):
        """No byte or time changes in the project (settings and history included); no engine; no go-ahead."""
        before = _snapshot(Path(self.project.root))
        env = {k: v for k, v in os.environ.items() if k != "SAROPA_TRANSLATE_OWNER_GO"}
        with mock.patch.dict(os.environ, env, clear=True), \
                mock.patch("hub.engines.fake.FakeBackend.complete", side_effect=AssertionError("engine called")), \
                mock.patch("hub.write.commit.commit_value", side_effect=AssertionError("write called")), \
                mock.patch("hub.variants.generate.apply_varieties", side_effect=AssertionError("apply called")):
            code, out = self.cli("--json")
        self.assertEqual(code, 0, out)
        self.assertEqual(json.loads(out)["schema"], "variety-preview.v1")
        self.assertEqual(_snapshot(Path(self.project.root)), before)

    def test_only_differences_file_lists_removals(self):
        """A machine copy equal to the base in an only-differences file is a removal row (result null)."""
        generate.apply_varieties(self.project, generate.plan_varieties(self.project), "preview-2")
        self.assertTrue(end_run("preview-2").ok)
        project = _configure(self.project, fallback="base")
        loc = self.doc(project)["locales"][0]
        removals = [r for r in loc["rows"] if r["action"] == "remove"]
        self.assertTrue(removals)
        self.assertTrue(all(r["result"] is None and r["diff"] is None for r in removals))
        self.assertTrue(all(r["made_by_now"] == "rule" and r["fallback"] == "base" for r in removals))

    def test_adapt_on_language_is_marked(self):
        """adapt: true shows the rule layer and says the model step is not previewed."""
        doc = self.doc(_configure(self.project, adapt=True))
        self.assertTrue(doc["adapt_not_previewed"])
        self.assertTrue(doc["locales"][0]["adapt_not_previewed"])
        self.assertFalse(self.doc()["adapt_not_previewed"])

    def test_paging(self):
        """--limit and --offset page the rows; the total counts them all."""
        whole = self.doc()["locales"][0]
        page = self.doc(limit=1, offset=1)["locales"][0]
        self.assertEqual(page["total_rows"], whole["total_rows"])
        self.assertEqual(page["rows"], whole["rows"][1:2])
        self.assertEqual(self.cli("--limit", "-1")[0], 2)

    def test_word_diff(self):
        """Word segments: equal runs merged, a replaced word as removed then added."""
        self.assertEqual(variety_preview.word_diff("Abra o arquivo", "Abra o ficheiro"),
                         [{"text": "Abra o ", "change": "same"}, {"text": "arquivo", "change": "removed"},
                          {"text": "ficheiro", "change": "added"}])
        self.assertIsNone(variety_preview.word_diff("x", None))

    def test_text_output(self):
        """The text form names the tag, its base and each row's English, base and marked result."""
        code, out = self.cli()
        self.assertEqual(code, 0, out)
        self.assertIn("pt-PT from pt-BR", out)
        self.assertIn(ENGLISH["a"], out)
        self.assertIn("{+", out)

    def test_fix_lists_capped_per_language(self):
        """Each language gets its own FIX_MAX share of a fix list; the totals say how many exist."""
        vplan = generate.VarietyPlan()
        # Many Portuguese texts listed first must not crowd out a Spanish one listed after them.
        vplan.fix_keys["base_old_variety"] = ([("pt.json", f"k{i}", "pt") for i in range(variety_preview.FIX_MAX + 3)]
                                              + [("es.json", "k0", "es")])
        vplan.rules_changed = [("zh.json", "k0", "zh-TW")]
        lists, totals, cut = variety_preview._fix_lists(vplan)
        named = lists["base_old_variety"]
        self.assertEqual(sum(1 for x in named if x["locale"] == "pt"), variety_preview.FIX_MAX)
        self.assertEqual([x["key"] for x in named if x["locale"] == "es"], ["k0"])
        self.assertEqual(totals, {"base_old_variety": {"es": 1, "pt": variety_preview.FIX_MAX + 3},
                                  "rules_changed": {"zh": 1}})
        self.assertTrue(cut)

    def test_shape(self):
        """variety-preview.v1: the top-level and per-tag fields the screen reads."""
        doc = self.doc()
        self.assertEqual(set(doc), {"schema", "project", "adapt_not_previewed", "locales", "fix_lists",
                                    "fix_list_totals", "fix_lists_truncated", "errors"})
        loc = doc["locales"][0]
        self.assertEqual(set(loc), {"locale", "language", "base", "kind", "counts", "adapt_not_previewed",
                                    "total_rows", "offset", "rows"})
        self.assertEqual(set(loc["rows"][0]), {"path", "resource", "fallback", "key", "english", "base_text",
                                               "current", "result", "action", "made_by_now", "refusal", "diff"})
        self.assertIn("waiting_for_base", loc["counts"])
        # The screen fixture the extension tests read has the same fields, so the two cannot drift apart.
        fixture = json.loads((_hub_env.REPO / "extension" / "test" / "fixtures" / "screens" / "variety-preview.ok.json")
                             .read_text(encoding="utf-8"))
        self.assertEqual(set(fixture), set(doc))
        self.assertEqual(set(fixture["locales"][0]), set(loc))
        self.assertEqual(set(fixture["locales"][0]["rows"][0]), set(loc["rows"][0]))
        self.assertEqual(set(fixture["locales"][0]["counts"]), set(loc["counts"]))


if __name__ == "__main__":
    unittest.main()
