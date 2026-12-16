"""``repair <project> --preview|--apply`` end to end on a temporary project (W2-12, WOW 2).

Why: the screen shows the preview rows and writes only what the person
picked. These tests pin the contract (repair.v1, repair-apply.v1): the
preview writes nothing; apply writes only into an approved project, only
ids that still match the files, through the one write path with a backup;
and every refusal carries its reason. Every project here lives in a temp
folder; backups go to a temp root.
"""
from __future__ import annotations

import json
import os
import shutil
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

from hub.cli import _common  # noqa: E402
from hub.cli import repair as repair_cli  # noqa: E402
from hub.l10n import configure, t  # noqa: E402
from hub.memory._common import StringId  # noqa: E402
from hub.memory.protected import ProtectedStore  # noqa: E402
from hub.repair import engine, fixes, kinds  # noqa: E402
from hub.settings import register  # noqa: E402

ENGLISH = {
    "a": "{count} contacts",
    "b": "Hello {name}, welcome",
    "c": "{count, plural, one{# item} other{# items}}",
    "d": "Delete {name} now",
    "e": "Save",
    "f": "{name}: {count, plural, one{# item} other{# items}}",
}
GERMAN = {
    "a": "{anzahl} Kontakte",
    "b": "Hallo, willkommen",
    # A wordless "other" is the only form the repair copies (a copy of words may need another ending).
    "c": "{count, plural, other{#}}",
    "d": "Jetzt löschen",
    "e": "Speichern",
    # Two problems in one text: neither repair alone makes it pass.
    "f": "{nom}: {count, plural, other{# Elemente}}",
}


def tree(root: Path) -> dict:
    """Every file under *root* with its bytes (to prove nothing was written)."""
    return {p.relative_to(root).as_posix(): p.read_bytes() for p in sorted(root.rglob("*")) if p.is_file()}


class _Case(unittest.TestCase):
    """A temp project in German with one text per case, a temp hub and a temp backup root."""

    @classmethod
    def setUpClass(cls):
        """English messages regardless of the machine's locale."""
        configure(locale="en")

    def setUp(self):
        """The project (ICU profile, so plural blocks are read), registered but not approved."""
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name)
        self.project = wp.make_project(self.tmp, ENGLISH, {"de": dict(GERMAN)}, profile="arb")
        self.hub = self.tmp / "hub"
        self.hub.mkdir()
        register.add(self.hub, self.project.root, self.project.name)
        self.backups = self.tmp / "backups"
        self.path = wp.ref("de").path

    def tearDown(self):
        """Remove the temp folder."""
        self._tmp.cleanup()

    def approve(self):
        """Record the owner's approval directly (the approve command has its own tests)."""
        register.set_approval(self.hub, self.project.name, True)

    def cli(self, *args, project: str | None = None):
        """Run ``repair`` with the temp hub and backup root; returns (code, stdout, stderr)."""
        return wp.run_cli(repair_cli, ["--settings-dir", str(self.hub), project or self.project.name, *args,
                                       "--backup-root", str(self.backups)])

    def select(self, ids) -> str:
        """A select file holding *ids*."""
        path = self.tmp / "select.json"
        path.write_text(json.dumps(list(ids)), encoding="utf-8")
        return str(path)

    def preview(self, *args) -> dict:
        """The preview document (exit 0 asserted)."""
        code, out, err = self.cli("--preview", "--json", *args)
        self.assertEqual(code, 0, err)
        return json.loads(out)

    def pid(self, key: str, kind: str) -> str:
        """The project-check problem id of one German text."""
        return kinds.problem_id(self.path, key, "de", kind)


class PreviewTests(_Case):
    """repair.v1."""

    def test_all_three_kinds_and_skips(self):
        """a, b, c get one repair each; d and both rows of f are skipped with their reasons."""
        before = tree(self.project.root)
        doc = self.preview()
        self.assertEqual(doc["schema"], "repair.v1")
        rows = {r["key"]: r for r in doc["repairs"]}
        self.assertEqual(sorted(rows), ["a", "b", "c"])
        self.assertEqual((rows["a"]["kind"], rows["a"]["after"]), (fixes.RENAME, "{count} Kontakte"))
        self.assertEqual(rows["a"]["problem_id"], self.pid("a", kinds.PLACEHOLDER))
        self.assertEqual(rows["a"]["id"], kinds.repair_id(rows["a"]["problem_id"], fixes.RENAME, "{count} Kontakte"))
        self.assertEqual((rows["b"]["kind"], rows["b"]["after"]), (fixes.LOST, "Hallo {name}, willkommen"))
        self.assertEqual(rows["c"]["kind"], fixes.PLURAL_FORM)
        self.assertTrue(rows["c"]["needs_review"])
        self.assertTrue(all(r["revalidated"] and r["resource"] == self.path for r in doc["repairs"]))
        skipped = {s["problem_id"]: s["reason_key"] for s in doc["skipped"]}
        self.assertEqual(skipped, {self.pid("d", kinds.PLACEHOLDER): fixes.AMBIGUOUS_POSITION,
                                   self.pid("f", kinds.PLACEHOLDER): fixes.STILL_BROKEN,
                                   # A worded plural form is never copied: left for a person with its reason.
                                   self.pid("f", kinds.PLURAL): fixes.PLURAL_NEEDS_WORDS})
        # Each skipped row names its text, language and the reason's own sentence, for the screen's row.
        self.assertEqual([(s["key"], s["locale"]) for s in doc["skipped"]], [("d", "de"), ("f", "de"), ("f", "de")])
        # And its file, so a screen counting broken texts tells apart one text ID held by two files.
        self.assertTrue(all(s["resource"] == self.path for s in doc["skipped"]))
        self.assertTrue(all(s["reason"] == t(s["reason_key"]) != s["reason_key"] for s in doc["skipped"]))
        # Contract order: locale, resource, key.
        self.assertEqual([r["key"] for r in doc["repairs"]], ["a", "b", "c"])
        self.assertEqual(tree(self.project.root), before)

    def test_select_narrows_and_reports_unknown(self):
        """Only selected ids are shown; an id that matches nothing is skipped as not found."""
        first = self.preview()
        a = next(r for r in first["repairs"] if r["key"] == "a")
        gone = "p-0000000000000000"
        doc = self.preview("--select", self.select([a["id"], self.pid("c", kinds.PLURAL), gone]))
        self.assertEqual([r["key"] for r in doc["repairs"]], ["a", "c"])
        # No row is left for a gone id, so it has a reason but no text or language.
        self.assertEqual(doc["skipped"], [{"problem_id": gone, "reason_key": fixes.NOT_FOUND,
                                           "reason": t(fixes.NOT_FOUND)}])

    def test_locale_filter(self):
        """--locale leaves other languages out."""
        project = wp.make_project(self.tmp, ENGLISH, {"de": dict(GERMAN), "fr": {"a": "{nombre} de contacts"}},
                                  name="two", profile="arb")
        code, out, err = wp.run_cli(repair_cli, ["--settings-dir", str(self.hub), str(project.root), "--preview",
                                                 "--json", "--locale", "fr"])
        self.assertEqual(code, 0, err)
        doc = json.loads(out)
        self.assertEqual([(r["locale"], r["key"]) for r in doc["repairs"]], [("fr", "a")])
        self.assertEqual(doc["skipped"], [])

    def test_nothing_to_repair(self):
        """A clean project gives an empty document and exit 0.

        The whole-project preview also carries ``retranslate`` (the texts a Retranslate run would send), which is
        empty here because nothing failed.
        """
        project = wp.make_project(self.tmp, {"e": "Save"}, {"de": {"e": "Speichern"}}, name="clean")
        code, out, _ = wp.run_cli(repair_cli, ["--settings-dir", str(self.hub), str(project.root), "--preview", "--json"])
        self.assertEqual((code, json.loads(out)),
                         (0, {"schema": "repair.v1", "repairs": [], "skipped": [], "retranslate": []}))

    def test_unreadable_file_is_named_never_nothing_to_fix(self):
        """A language file that does not parse is left out and named in ``unreadable``, never read as "nothing to fix".

        Owner bug report (contacts): it used to fail the whole preview, so one bad language blocked Repair for all.
        """
        (self.project.root / self.path).write_text("{ not json", encoding="utf-8")
        code, out, _err = self.cli("--preview", "--json")
        self.assertEqual(code, 0)
        doc = json.loads(out)
        self.assertEqual([(r["file"], r["code"]) for r in doc["unreadable"]], [(self.path, "file_unreadable")])

    def test_progress_lines(self):
        """With SAROPA_PROGRESS=json, progress lines go to stderr and stdout stays one document."""
        with mock.patch.dict(os.environ, {_common.PROGRESS_ENV: _common.PROGRESS_MODE}):
            code, out, err = self.cli("--preview", "--json")
        self.assertEqual((code, json.loads(out)["schema"]), (0, "repair.v1"))
        self.assertIn('"step":"repair_read"', err)
        self.assertIn('"total":1', err)

    def test_text_output(self):
        """Without --json: one line per repair and a summary."""
        code, out, _ = self.cli("--preview")
        self.assertEqual(code, 0)
        self.assertIn("{anzahl} Kontakte -> {count} Kontakte", out)
        self.assertIn("Safe repairs: 3.", out)


class UsageTests(_Case):
    """Exit 2 cases: nothing on stdout."""

    def test_apply_needs_select(self):
        """--apply without --select writes nothing and is a usage error."""
        self.assertEqual(self.cli("--apply", "--json")[:2], (2, ""))

    def test_bad_select_file(self):
        """A missing or malformed select file is a usage error."""
        self.assertEqual(self.cli("--preview", "--json", "--select", str(self.tmp / "nope.json"))[:2], (2, ""))
        bad = self.tmp / "bad.json"
        bad.write_text('{"a": 1}', encoding="utf-8")
        self.assertEqual(self.cli("--preview", "--json", "--select", str(bad))[:2], (2, ""))

    def test_unknown_project(self):
        """A name that is neither registered nor a project folder."""
        self.assertEqual(self.cli("--preview", "--json", project="no-such-project")[:2], (2, ""))


class ApplyTests(_Case):
    """repair-apply.v1."""

    def ids(self) -> dict:
        """Repair id by key, from a fresh preview."""
        return {r["key"]: r["id"] for r in self.preview()["repairs"]}

    def apply(self, ids, *, project: str | None = None):
        """Run apply with *ids*; returns (code, document or None, stderr)."""
        code, out, err = self.cli("--apply", "--json", "--select", self.select(ids), project=project)
        return code, (json.loads(out) if out else None), err

    def test_not_approved_refuses_everything(self):
        """A registered project without approval: every id refused, nothing written, no backup."""
        ids = self.ids()
        before = tree(self.project.root)
        code, doc, _ = self.apply(ids.values())
        self.assertEqual(code, 1)
        self.assertEqual((doc["schema"], doc["written"], doc["backup"]), ("repair-apply.v1", [], None))
        self.assertEqual({r["reason_key"] for r in doc["refused"]}, {engine.REFUSED_NOT_APPROVED})
        self.assertEqual(doc["refused"][0]["reason"], "Writing into this project is not approved yet.")
        self.assertEqual(tree(self.project.root), before)

    def test_folder_path_is_never_written(self):
        """A project given by folder has no recorded approval."""
        ids = self.ids()
        code, doc, _ = self.apply(ids.values(), project=str(self.project.root.parent / "elsewhere"))
        self.assertEqual(code, 2)
        self.approve()
        unregistered = wp.make_project(self.tmp, ENGLISH, {"de": dict(GERMAN)}, name="loose", profile="arb")
        code, doc, _ = self.apply(ids.values(), project=str(unregistered.root))
        self.assertEqual({r["reason_key"] for r in doc["refused"]}, {engine.REFUSED_NOT_APPROVED})

    def test_protected_folder(self):
        """A protected folder (saropa_lints) is refused whole, even when approved."""
        self.approve()

        class _Protected:
            """Stands in for target_paths with every folder protected."""

            @staticmethod
            def is_protected(path):
                """Every folder is protected."""
                return True

        with mock.patch("hub.engines.gate._target_paths", return_value=_Protected):
            code, doc, _ = self.apply(self.ids().values())
        self.assertEqual({r["reason_key"] for r in doc["refused"]}, {engine.REFUSED_PROTECTED})
        self.assertEqual(code, 1)

    def test_approved_writes_with_backup(self):
        """The selected repairs are written as rule values with a backup; a new preview has none left."""
        self.approve()
        ids = self.ids()
        code, doc, err = self.apply([ids["a"], ids["b"], ids["c"]])
        self.assertEqual(code, 0, err)
        self.assertEqual(doc["written"], [ids["a"], ids["b"], ids["c"]])
        self.assertEqual(doc["refused"], [])
        backup = Path(doc["backup"])
        self.assertTrue(backup.is_absolute() and backup.is_relative_to(self.backups.resolve()))
        self.assertEqual(json.loads((backup / self.path).read_text(encoding="utf-8")), GERMAN)
        values = wp.locale_values(self.project, "de")
        self.assertEqual(values["a"], "{count} Kontakte")
        self.assertEqual(values["b"], "Hallo {name}, willkommen")
        self.assertEqual(values["c"], "{count, plural, one{#} other{#}}")
        # Untouched texts stay as they were.
        self.assertEqual((values["d"], values["f"]), (GERMAN["d"], GERMAN["f"]))
        self.assertEqual(self.preview()["repairs"], [])
        # Written as a machine "rule" value; the copied plural form says it needs review.
        prov = (self.project.root / ".saropa/translate" / "provenance" / "de.jsonl").read_text(encoding="utf-8")
        self.assertIn('"tier": "rule"', prov.replace('"tier":"rule"', '"tier": "rule"'))
        levels = (self.project.root / ".saropa/translate" / "levels.jsonl").read_text(encoding="utf-8")
        self.assertIn("add_plural_form (needs review)", levels)

    def test_select_by_problem_id(self):
        """A problem id selects its repair; the written list names the repair id."""
        self.approve()
        ids = self.ids()
        code, doc, _ = self.apply([self.pid("a", kinds.PLACEHOLDER), ids["a"]])
        self.assertEqual((code, doc["written"]), (0, [ids["a"]]))

    def test_stale_and_unknown_ids_refused(self):
        """A text changed since the preview, an id without a repair and a non-id are refused; the rest is written."""
        self.approve()
        ids = self.ids()
        data = wp.locale_values(self.project, "de")
        # A new text whose repair differs, so the old repair id no longer matches.
        data["a"] = "{anzahl} Kontakte gesamt"
        (self.project.root / self.path).write_bytes(wp.dump(data))
        code, doc, _ = self.apply([ids["a"], ids["b"], self.pid("d", kinds.PLACEHOLDER), "zzz"])
        self.assertEqual(code, 1)
        self.assertEqual(doc["written"], [ids["b"]])
        reasons = {r["id"]: r["reason_key"] for r in doc["refused"]}
        self.assertEqual(reasons, {ids["a"]: engine.REFUSED_STALE,
                                   self.pid("d", kinds.PLACEHOLDER): engine.REFUSED_UNKNOWN,
                                   "zzz": engine.REFUSED_UNKNOWN})
        self.assertEqual(wp.locale_values(self.project, "de")["a"], "{anzahl} Kontakte gesamt")

    def test_same_repair_of_a_changed_text_keeps_its_id(self):
        """The id hashes the new text: another wrong name with the same repair is still that repair."""
        self.approve()
        ids = self.ids()
        data = wp.locale_values(self.project, "de")
        data["a"] = "{anz} Kontakte"
        (self.project.root / self.path).write_bytes(wp.dump(data))
        code, doc, _ = self.apply([ids["a"]])
        self.assertEqual((code, doc["written"]), (0, [ids["a"]]))
        self.assertEqual(wp.locale_values(self.project, "de")["a"], "{count} Kontakte")

    def test_human_value_is_not_overwritten(self):
        """A value a person wrote is protected: the machine repair is refused, the file unchanged."""
        self.approve()
        ids = self.ids()
        sid = StringId(self.path, "a", "de")
        ProtectedStore.for_project(self.project.root).protect(sid, GERMAN["a"], "manual", "owner")
        code, doc, _ = self.apply([ids["a"]])
        self.assertEqual(code, 1)
        self.assertEqual(doc["refused"][0]["reason_key"], engine.REFUSED_PROTECTED)
        self.assertIsNone(doc["backup"])
        self.assertEqual(wp.locale_values(self.project, "de")["a"], GERMAN["a"])

    def test_default_backup_root_is_the_data_root(self):
        """Without --backup-root the backup goes under the data root (the override variable, a temp folder here)."""
        self.approve()
        ids = self.ids()
        data = Path(tempfile.mkdtemp(prefix="saropa_data_root_"))
        self.addCleanup(shutil.rmtree, data, True)
        with mock.patch.dict(os.environ, {"SAROPA_TRANSLATE_SETTINGS_DIR": str(data)}):
            code, _out, _ = wp.run_cli(repair_cli, ["--settings-dir", str(self.hub), self.project.name, "--apply",
                                                    "--json", "--select", self.select(ids.values())])
        self.assertEqual(code, 0)
        self.assertTrue((data / "backups").is_dir())


if __name__ == "__main__":
    unittest.main()
