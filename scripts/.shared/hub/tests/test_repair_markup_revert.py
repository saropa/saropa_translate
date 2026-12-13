"""``[[x]]`` token repair (``fixes.markup_fix``) and the wrong-script revert (``repair --revert-script``).

Why: bug 28 (broken ``[[a]]...[[/a]]`` tokens in html_tm catalogs) and bug 29 (Korean or Japanese letters inside
Hebrew or Arabic texts). A token repair is allowed only when it is provable (spacing, one swapped pair); every other
case must say plainly that no safe fix exists. The revert takes wrong-script translations back to English in one
run with a backup, never touching a protected text, and never runs a model. Every project lives in a temp folder.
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
from hub.health import fixes as health_fixes  # noqa: E402
from hub.health import kinds as health_kinds  # noqa: E402
from hub.l10n import configure, t  # noqa: E402
from hub.memory._common import StringId  # noqa: E402
from hub.memory.protected import ProtectedStore  # noqa: E402
from hub.repair import engine, fixes, kinds  # noqa: E402
from hub.settings import register  # noqa: E402
from hub.validate import HARD, ValidateContext, validate  # noqa: E402

TOKENS = "Click [[a]]here[[/a]] now"
CTX = ValidateContext(locale="de", profile="html_tm")


def clean(english: str, value: str) -> bool:
    """True when the value has no hard finding (what the engine re-validates)."""
    return not any(f.severity == HARD for f in validate(english, value, CTX))


class MarkupFixTests(unittest.TestCase):
    """fixes.markup_fix: spacing and one swapped pair only."""

    def test_spaced_tokens_are_restored(self):
        """``[[ a ]]`` and ``[[/ a]]`` go back to the exact tokens; no review needed."""
        fix = fixes.markup_fix(TOKENS, "Klick [[ a ]]hier[[/ a]] jetzt", CTX)
        self.assertEqual((fix.kind, fix.after, fix.needs_review),
                         (fixes.MARKUP_SPACING, "Klick [[a]]hier[[/a]] jetzt", False))
        self.assertTrue(clean(TOKENS, fix.after))

    def test_swapped_pair_is_put_back_and_flagged(self):
        """A close before its open is swapped; the words between stay, so a person should read it."""
        fix = fixes.markup_fix(TOKENS, "Klick [[/a]]hier[[a]] jetzt", CTX)
        self.assertEqual((fix.kind, fix.after, fix.needs_review),
                         (fixes.MARKUP_ORDER, "Klick [[a]]hier[[/a]] jetzt", True))
        self.assertTrue(clean(TOKENS, fix.after))

    def test_spaced_and_swapped_in_one_fix(self):
        """Both damages in one text are repaired together."""
        fix = fixes.markup_fix(TOKENS, "Klick [[ /a ]]hier[[ a ]] jetzt", CTX)
        self.assertEqual(fix.after, "Klick [[a]]hier[[/a]] jetzt")

    def test_lost_token_has_no_safe_fix(self):
        """A dropped close needs new words: the row gets the tokens reason."""
        with self.assertRaises(fixes.NoFix) as cm:
            fixes.markup_fix(TOKENS, "Klick [[a]]hier jetzt", CTX)
        self.assertEqual(cm.exception.reason_key, fixes.MARKUP_TOKENS)

    def test_extra_close_has_no_safe_fix(self):
        """The reported shape ``[[a]][[/a]] ... [[/a]]``: an extra token is never removed by rule."""
        with self.assertRaises(fixes.NoFix) as cm:
            fixes.markup_fix(TOKENS, "[[a]][[/a]] Klick hier [[/a]]", CTX)
        self.assertEqual(cm.exception.reason_key, fixes.MARKUP_TOKENS)

    def test_renamed_token_has_no_safe_fix(self):
        """A token English does not have (``[[b]]``) is not renamed back by guess."""
        with self.assertRaises(fixes.NoFix) as cm:
            fixes.markup_fix(TOKENS, "Klick [[b]]hier[[/b]] jetzt", CTX)
        self.assertEqual(cm.exception.reason_key, fixes.MARKUP_TOKENS)

    def test_two_pairs_of_one_name_are_not_guessed(self):
        """Which close belongs to which open is unknown when a name repeats."""
        english = "[[a]]x[[/a]] and [[a]]y[[/a]]"
        with self.assertRaises(fixes.NoFix) as cm:
            fixes.markup_fix(english, "[[/a]]x[[a]] und [[a]]y[[/a]]", CTX)
        self.assertEqual(cm.exception.reason_key, fixes.MARKUP_TOKENS)

    def test_english_without_tokens_gets_the_general_reason(self):
        """A row whose English has no [[x]] token is not this problem."""
        with self.assertRaises(fixes.NoFix) as cm:
            fixes.markup_fix("Click here", "Klick [[a]] hier", CTX)
        self.assertEqual(cm.exception.reason_key, fixes.NO_SAFE_FIX)

    def test_stray_spaced_token_after_valid_tokens(self):
        """A leftover ``[[ b ]]`` beside valid tokens is a token English lacks: no fix, never silently kept."""
        with self.assertRaises(fixes.NoFix) as cm:
            fixes.markup_fix(TOKENS, "Klick [[a]]hier[[/a]] [[ b ]] jetzt", CTX)
        self.assertEqual(cm.exception.reason_key, fixes.MARKUP_TOKENS)

    def test_reason_has_one_plain_sentence(self):
        """The row's sentence exists in the catalog and says what to do."""
        configure(locale="en")
        sentence = t(fixes.MARKUP_TOKENS)
        self.assertNotEqual(sentence, fixes.MARKUP_TOKENS)
        self.assertIn("Edit the text", sentence)

    def test_problems_tab_offers_markup_fixes(self):
        """The Problems tab asks the engine about markup rows too (it used to skip the whole kind)."""
        self.assertIn(health_kinds.MARKUP, health_fixes.REPAIRABLE)


class _Case(unittest.TestCase):
    """A temp project, a temp hub and a temp backup root."""

    @classmethod
    def setUpClass(cls):
        """English messages regardless of the machine's locale."""
        configure(locale="en")

    def make(self, english: dict, locales: dict, **kw):
        """Create and register the project; sets ``self.project``, ``self.hub``, ``self.backups``."""
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.tmp = Path(self._tmp.name)
        self.project = wp.make_project(self.tmp, english, locales, **kw)
        self.hub = self.tmp / "hub"
        self.hub.mkdir()
        register.add(self.hub, self.project.root, self.project.name)
        self.backups = self.tmp / "backups"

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


class MarkupCliTests(_Case):
    """The engine offers the token repairs and says why the others have none."""

    ENGLISH = {"a": TOKENS, "b": TOKENS, "c": TOKENS, "d": TOKENS}
    GERMAN = {"a": "Klick [[ a ]]hier[[/ a]] jetzt", "b": "Klick [[/a]]hier[[a]] jetzt",
              "c": "Klick [[a]]hier jetzt", "d": "Klick [[a]]hier[[/a]] jetzt"}

    def setUp(self):
        """German html_tm-profile project."""
        self.make(self.ENGLISH, {"de": dict(self.GERMAN)}, profile="html_tm")
        self.path = wp.ref("de").path

    def test_preview_offers_two_and_explains_one(self):
        """a (spacing) and b (swap) get repairs; c (lost close) is skipped with the tokens sentence."""
        code, out, err = self.cli("--preview", "--json")
        self.assertEqual(code, 0, err)
        doc = json.loads(out)
        rows = {r["key"]: r for r in doc["repairs"]}
        self.assertEqual(sorted(rows), ["a", "b"])
        self.assertEqual((rows["a"]["kind"], rows["a"]["needs_review"]), (fixes.MARKUP_SPACING, False))
        self.assertEqual((rows["b"]["kind"], rows["b"]["needs_review"]), (fixes.MARKUP_ORDER, True))
        skipped = {s["key"]: s for s in doc["skipped"]}
        self.assertEqual(sorted(skipped), ["c"])
        self.assertEqual(skipped["c"]["reason_key"], fixes.MARKUP_TOKENS)
        self.assertEqual(skipped["c"]["reason"], t(fixes.MARKUP_TOKENS))

    def test_apply_writes_the_exact_tokens(self):
        """Applying the spacing repair writes the exact tokens through the one write path."""
        self.approve()
        doc = json.loads(self.cli("--preview", "--json")[1])
        rid = next(r["id"] for r in doc["repairs"] if r["key"] == "a")
        code, out, err = self.cli("--apply", "--json", "--select", self.select([rid]))
        self.assertEqual(code, 0, err)
        self.assertEqual(json.loads(out)["written"], [rid])
        self.assertEqual(wp.locale_values(self.project, "de")["a"], "Klick [[a]]hier[[/a]] jetzt")


class RevertTests(_Case):
    """``repair --revert-script``: wrong-script translations go back to English, with a backup."""

    ENGLISH = {"a": "Save", "b": "Open", "c": "Close"}
    # a: Hebrew with Hangul inside; b: clean Hebrew; c: Hangul only.
    HEBREW = {"a": "שמור 저장", "b": "פתח", "c": "닫기"}

    def setUp(self):
        """Hebrew project (a language with its own script)."""
        self.make(self.ENGLISH, {"he": dict(self.HEBREW)})
        self.path = wp.ref("he").path

    def preview(self) -> dict:
        """The repair-revert.v1 document (exit 0 asserted)."""
        code, out, err = self.cli("--revert-script", "--preview", "--json")
        self.assertEqual(code, 0, err)
        return json.loads(out)

    def test_preview_lists_only_wrong_script_and_writes_nothing(self):
        """a and c are listed with their text; b is not; no file changes."""
        before = (self.project.root / self.path).read_bytes()
        doc = self.preview()
        self.assertEqual(doc["schema"], "repair-revert.v1")
        self.assertEqual([r["key"] for r in doc["reverts"]], ["a", "c"])
        self.assertEqual(doc["reverts"][0]["before"], self.HEBREW["a"])
        self.assertEqual(doc["reverts"][0]["english"], "Save")
        self.assertEqual((self.project.root / self.path).read_bytes(), before)

    def test_not_approved_refuses_everything(self):
        """Without the owner's approval nothing is removed and every id says why."""
        ids = [r["id"] for r in self.preview()["reverts"]]
        before = (self.project.root / self.path).read_bytes()
        code, out, _ = self.cli("--revert-script", "--apply", "--json", "--select", self.select(ids))
        doc = json.loads(out)
        self.assertEqual((code, doc["written"], doc["backup"]), (1, [], None))
        self.assertEqual({r["reason_key"] for r in doc["refused"]}, {engine.REFUSED_NOT_APPROVED})
        self.assertEqual((self.project.root / self.path).read_bytes(), before)

    def test_apply_removes_with_one_backup(self):
        """Both flagged texts leave the file in one run; the backup holds the old file for Undo; b stays."""
        self.approve()
        ids = [r["id"] for r in self.preview()["reverts"]]
        code, out, err = self.cli("--revert-script", "--apply", "--json", "--select", self.select(ids))
        self.assertEqual(code, 0, out + err)
        doc = json.loads(out)
        self.assertEqual((doc["schema"], doc["written"], doc["refused"]), ("repair-apply.v1", ids, []))
        self.assertEqual(wp.locale_values(self.project, "he"), {"b": self.HEBREW["b"]})
        backup = Path(doc["backup"])
        self.assertTrue(backup.is_relative_to(self.backups.resolve()))
        self.assertEqual(json.loads((backup / self.path).read_text(encoding="utf-8")), self.HEBREW)
        # Nothing is left to revert.
        self.assertEqual(self.preview()["reverts"], [])

    def test_a_persons_text_is_never_removed(self):
        """A text a person wrote (protected) is refused and stays; the other flagged text still goes."""
        self.approve()
        ids = {r["key"]: r["id"] for r in self.preview()["reverts"]}
        ProtectedStore.for_project(self.project.root).protect(StringId(self.path, "a", "he"), self.HEBREW["a"],
                                                              "manual", "owner")
        code, out, _ = self.cli("--revert-script", "--apply", "--json", "--select", self.select(ids.values()))
        doc = json.loads(out)
        self.assertEqual((code, doc["written"]), (1, [ids["c"]]))
        self.assertEqual([(r["id"], r["reason_key"]) for r in doc["refused"]], [(ids["a"], engine.REFUSED_PROTECTED)])
        self.assertEqual(wp.locale_values(self.project, "he"), {"a": self.HEBREW["a"], "b": self.HEBREW["b"]})

    def test_unknown_id_is_refused_as_stale(self):
        """An id that matches no wrong-script text now is refused and writes nothing."""
        self.approve()
        code, out, _ = self.cli("--revert-script", "--apply", "--json", "--select", self.select(["p-0000000000000000"]))
        doc = json.loads(out)
        self.assertEqual((code, doc["written"], doc["backup"]), (1, [], None))
        self.assertEqual(doc["refused"][0]["reason_key"], engine.REFUSED_STALE)

    def test_clean_text_is_never_reverted(self):
        """The id of a clean Hebrew text (b) matches nothing, so it is never removed by a bad selection."""
        self.approve()
        bid = kinds.problem_id(self.path, "b", "he", kinds.SCRIPT)
        code, out, _ = self.cli("--revert-script", "--apply", "--json", "--select", self.select([bid]))
        self.assertEqual(json.loads(out)["written"], [])
        self.assertEqual(wp.locale_values(self.project, "he")["b"], self.HEBREW["b"])


if __name__ == "__main__":
    unittest.main()
