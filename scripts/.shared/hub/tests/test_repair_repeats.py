"""Repeated and runaway texts already stored: collapse (``fixes.repeat_fix``) or revert (``repair --revert-repeats``).

Why: texts that repeat a word or run on were listed but never cleaned (owner ruling D5: the tool fixes problems
itself, with Undo). A repeat is said once only when what is left is a whole translation; every other one goes back
to English in one run with one backup, which marks it missing for the next translation run. No model runs here and
every project lives in a temp folder.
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

sys.path.insert(0, str(_hub_env.fixture_dir("write")))
import write_project as wp  # noqa: E402

from hub.cli import repair as repair_cli  # noqa: E402
from hub.l10n import configure, t  # noqa: E402
from hub.memory._common import StringId  # noqa: E402
from hub.memory.protected import ProtectedStore  # noqa: E402
from hub.repair import engine, fixes, revert  # noqa: E402
from hub.settings import register  # noqa: E402
from hub.validate import HARD, ValidateContext, validate  # noqa: E402

CTX = ValidateContext(locale="de", profile="generic")


def hard_ids(english: str, value: str, locale: str = "de") -> list[str]:
    """The hard check ids of one value (what makes a row)."""
    return [f.check_id for f in validate(english, value, ValidateContext(locale, "generic")) if f.severity == HARD]


class RepeatFixTests(unittest.TestCase):
    """fixes.repeat_fix: the repeat is said once only when a whole translation is left."""

    def test_triple_collapses_to_one(self):
        """A word said three times for a one-word English becomes that word, marked as removed text."""
        fix = fixes.repeat_fix("Save", "Speichern Speichern Speichern", CTX)
        self.assertEqual((fix.kind, fix.after, fix.needs_review), (fixes.REPEAT_COLLAPSE, "Speichern", False))
        self.assertTrue(fix.before_marks)
        self.assertEqual(hard_ids("Save", fix.after), [])

    def test_echo_with_colon_collapses(self):
        """The reported "X: X" shape collapses to X."""
        self.assertEqual(fixes.repeat_fix("Dublin", "Dublin: Dublin", CTX).after, "Dublin")

    def test_repeat_inside_a_sentence_keeps_the_rest(self):
        """Words around a loop stay as written."""
        english = "Please save the file now"
        value = "Bitte Datei Datei Datei jetzt speichern"
        self.assertEqual(fixes.repeat_fix(english, value, CTX).after, "Bitte Datei jetzt speichern")

    def test_mostly_loop_is_not_a_whole_translation(self):
        """A four-word English answered with one looped word: nothing whole is left, so no rule fix."""
        with self.assertRaises(fixes.NoFix) as cm:
            fixes.repeat_fix("Health and sports day", "Gesundheit Gesundheit Gesundheit", CTX)
        self.assertEqual(cm.exception.reason_key, fixes.REPEAT_INCOMPLETE)

    def test_no_loop_found_is_not_fixed(self):
        """A text with no repeat the checks can find has nothing to collapse."""
        with self.assertRaises(fixes.NoFix) as cm:
            fixes.repeat_fix("Save", "Speichern", CTX)
        self.assertEqual(cm.exception.reason_key, fixes.REPEAT_INCOMPLETE)

    def test_reason_sentence_names_the_fix(self):
        """The row's reason is in the catalog and names Revert This Text to English."""
        configure(locale="en")
        sentence = t(fixes.REPEAT_INCOMPLETE)
        self.assertNotEqual(sentence, fixes.REPEAT_INCOMPLETE)
        self.assertIn("Revert This Text to English", sentence)


class CombiningMarkTests(unittest.TestCase):
    """The word-run check reads words with vowel signs (Thai, Indic) as whole words."""

    def test_spaced_triple_with_marks_is_hard(self):
        """Three spaced copies of a word with combining marks are loop.run in Thai, Hindi and Bengali."""
        for english, value, locale in (("Save", "บันทึก บันทึก บันทึก", "th"), ("Save", "सहेजें सहेजें सहेजें", "hi"),
                                       ("Language", "ভাষা ভাষা ভাষা", "bn")):
            with self.subTest(locale=locale):
                self.assertIn("loop.run", hard_ids(english, value, locale))

    def test_collapse_with_marks(self):
        """The repair collapses such a loop to one copy."""
        self.assertEqual(fixes.repeat_fix("Save", "บันทึก บันทึก บันทึก", ValidateContext("th", "generic")).after,
                         "บันทึก")

    def test_two_different_marked_words_are_no_loop(self):
        """Different words that share a start ("दूरी दूर दूरी") stay clean: the marks keep them apart."""
        self.assertNotIn("loop.run", hard_ids("Distance", "दूरी दूर दूरी", "hi"))


class _Case(unittest.TestCase):
    """A temp project, a temp hub and a temp backup root."""

    ENGLISH = {"a": "Save", "b": "Health and sports day", "c": "Open"}
    # a: a looped word that collapses; b: mostly loop (no whole text left); c: clean.
    GERMAN = {"a": "Speichern Speichern Speichern", "b": "Gesundheit Gesundheit Gesundheit", "c": "Öffnen"}

    @classmethod
    def setUpClass(cls):
        """English messages regardless of the machine's locale."""
        configure(locale="en")

    def setUp(self):
        """German project with one collapsible loop, one runaway text and one clean text."""
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.tmp = Path(self._tmp.name)
        self.project = wp.make_project(self.tmp, self.ENGLISH, {"de": dict(self.GERMAN)})
        self.hub = self.tmp / "hub"
        self.hub.mkdir()
        register.add(self.hub, self.project.root, self.project.name)
        self.backups = self.tmp / "backups"
        self.path = wp.ref("de").path

    def cli(self, *args):
        """Run ``repair`` against the temp project; returns (code, stdout, stderr)."""
        return wp.run_cli(repair_cli, ["--settings-dir", str(self.hub), self.project.name, *args,
                                       "--backup-root", str(self.backups)])

    def select(self, ids) -> str:
        """A select file holding *ids*."""
        path = self.tmp / "select.json"
        path.write_text(json.dumps(list(ids)), encoding="utf-8")
        return str(path)

    def approve(self):
        """Record the owner's approval directly."""
        register.set_approval(self.hub, self.project.name, True)


class PreviewTests(_Case):
    """The preview lists the collapse as a Fix and the runaway text under its named revert."""

    def test_fix_for_a_and_reason_for_b(self):
        """a is a repair of kind collapse_repeat; b is skipped with the repeat sentence; c is not listed."""
        code, out, err = self.cli("--preview", "--json")
        self.assertEqual(code, 0, err)
        doc = json.loads(out)
        rows = {r["key"]: r for r in doc["repairs"]}
        self.assertEqual(sorted(rows), ["a"])
        self.assertEqual((rows["a"]["kind"], rows["a"]["after"], rows["a"]["needs_review"]),
                         (fixes.REPEAT_COLLAPSE, "Speichern", False))
        skipped = {s["key"]: s for s in doc["skipped"]}
        self.assertEqual(skipped["b"]["reason_key"], fixes.REPEAT_INCOMPLETE)

    def test_revert_preview_lists_only_b_and_writes_nothing(self):
        """Only the text no rule can collapse is offered for the revert, with its English."""
        before = (self.project.root / self.path).read_bytes()
        code, out, err = self.cli("--revert-repeats", "--preview", "--json")
        self.assertEqual(code, 0, err)
        doc = json.loads(out)
        self.assertEqual(doc["schema"], "repair-revert.v1")
        self.assertEqual([(r["key"], r["english"]) for r in doc["reverts"]], [("b", "Health and sports day")])
        self.assertEqual((self.project.root / self.path).read_bytes(), before)

    def test_two_revert_flags_are_refused_together(self):
        """--revert-script and --revert-repeats name different rows, so one command takes one of them."""
        with self.assertRaises(SystemExit):
            self.cli("--revert-script", "--revert-repeats", "--preview", "--json")


class ApplyTests(_Case):
    """Collapse through repair; revert through --revert-repeats; one backup each, the second kept for Undo."""

    def ids(self) -> dict:
        """Revert ids by key."""
        return {r["key"]: r["id"] for r in json.loads(self.cli("--revert-repeats", "--preview", "--json")[1])["reverts"]}

    def test_collapse_is_written_through_the_repair_path(self):
        """Applying the fix writes the one-word text with a backup of the old file."""
        self.approve()
        rid = next(r["id"] for r in json.loads(self.cli("--preview", "--json")[1])["repairs"])
        code, out, err = self.cli("--apply", "--json", "--select", self.select([rid]))
        self.assertEqual(code, 0, out + err)
        doc = json.loads(out)
        self.assertEqual(doc["written"], [rid])
        self.assertEqual(wp.locale_values(self.project, "de")["a"], "Speichern")
        self.assertEqual(json.loads((Path(doc["backup"]) / self.path).read_text(encoding="utf-8")), self.GERMAN)

    def test_revert_removes_with_one_backup_and_keeps_the_rest(self):
        """b leaves the file (English shows, text is missing for the next run); a and c stay; backup holds the old file."""
        self.approve()
        ids = self.ids()
        code, out, err = self.cli("--revert-repeats", "--apply", "--json", "--select", self.select(ids.values()))
        self.assertEqual(code, 0, out + err)
        doc = json.loads(out)
        self.assertEqual((doc["schema"], doc["written"], doc["refused"]), ("repair-apply.v1", [ids["b"]], []))
        self.assertEqual(wp.locale_values(self.project, "de"), {"a": self.GERMAN["a"], "c": self.GERMAN["c"]})
        self.assertEqual(json.loads((Path(doc["backup"]) / self.path).read_text(encoding="utf-8")), self.GERMAN)
        # Gone from the list: nothing is left to revert.
        self.assertEqual(self.ids(), {})

    def test_collapsible_text_is_never_reverted(self):
        """The id of a (a Fix exists for it) is refused as stale by the revert: good words are never thrown away."""
        self.approve()
        aid = next(r["problem_id"] for r in json.loads(self.cli("--preview", "--json")[1])["repairs"])
        code, out, _ = self.cli("--revert-repeats", "--apply", "--json", "--select", self.select([aid]))
        doc = json.loads(out)
        self.assertEqual((code, doc["written"]), (1, []))
        self.assertEqual(doc["refused"][0]["reason_key"], engine.REFUSED_STALE)
        self.assertEqual(wp.locale_values(self.project, "de")["a"], self.GERMAN["a"])

    def test_not_approved_refuses_everything(self):
        """Without the owner's approval nothing is removed."""
        ids = self.ids()
        before = (self.project.root / self.path).read_bytes()
        code, out, _ = self.cli("--revert-repeats", "--apply", "--json", "--select", self.select(ids.values()))
        doc = json.loads(out)
        self.assertEqual((code, doc["written"], doc["backup"]), (1, [], None))
        self.assertEqual((self.project.root / self.path).read_bytes(), before)

    def test_a_persons_text_is_never_removed(self):
        """A protected (person-written) text is refused and stays."""
        self.approve()
        ids = self.ids()
        ProtectedStore.for_project(self.project.root).protect(StringId(self.path, "b", "de"), self.GERMAN["b"],
                                                              "manual", "owner")
        code, out, _ = self.cli("--revert-repeats", "--apply", "--json", "--select", self.select(ids.values()))
        doc = json.loads(out)
        self.assertEqual((code, doc["written"]), (1, []))
        self.assertEqual(doc["refused"][0]["reason_key"], engine.REFUSED_PROTECTED)
        self.assertEqual(wp.locale_values(self.project, "de")["b"], self.GERMAN["b"])

    def test_history_records_the_repeat_reason(self):
        """The revert is recorded under its own reason, apart from the wrong-script revert."""
        self.assertNotEqual(revert.REPEAT_REASON, revert.REASON)


if __name__ == "__main__":
    unittest.main()
