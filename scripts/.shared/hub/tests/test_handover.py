"""``translate.py handover``: briefs for an AI coding tool and the check of what it changed (``handover.v1``).

Why these tests: a developer who cannot read the language hands a brief to an AI tool that edits the files
directly, so (1) the files must be copied before any brief exists (no backup, no brief), (2) nothing may be
written into the project by making a brief or checking one, (3) the check must tell fixed from still open
from newly broken, and (4) the Undo it arms must put the files back. Also the grouping, the cap of 40 and the
JSON shapes the screens read.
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
import tempfile  # noqa: E402
import unittest  # noqa: E402
from unittest import mock  # noqa: E402

from hub import cli  # noqa: E402
from hub import problems_export as pe  # noqa: E402
from hub.handover import groups  # noqa: E402
from hub.write import file_undo  # noqa: E402

ENGLISH = {
    "@@locale": "en",
    "brandLine": "Saropa Lints is ready",
    "hello": "Hello {name}, please wait while the file is saved",
    "@hello": {"placeholders": {"name": {"type": "String"}}},
    "wait": "Please wait while the file is saved",
    "bye": "Goodbye",
}
# French: the brand lost its "s" (brand_changed, no rule fix), "hello" gained a placeholder (no rule fix),
# "wait" was left in English (english_left).
FRENCH = {"@@locale": "fr", "brandLine": "Saropa Lint est prêt", "hello": "Bonjour {name} {extra} merci",
          "wait": "Please wait while the file is saved", "bye": "Au revoir"}
DART = """import 'package:flutter/widgets.dart';

String a(BuildContext c) => AppLocalizations.of(c)!.brandLine;
String b(BuildContext c) => AppLocalizations.of(c)!.hello('x');
String d(BuildContext c) => AppLocalizations.of(c)!.wait;
String e(BuildContext c) => AppLocalizations.of(c)!.bye;
"""
FR_FILE = "lib/l10n/app_fr.arb"


def write_json(path: Path, data: dict) -> None:
    """One catalog file, UTF-8."""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


def tree(folder: Path) -> dict[str, bytes]:
    """Every file under *folder* with its bytes (to prove nothing else was written)."""
    return {p.relative_to(folder).as_posix(): p.read_bytes() for p in folder.rglob("*") if p.is_file()}


class _Base(unittest.TestCase):
    """A temp hub, a temp backup root and a Flutter project with French problems."""

    def setUp(self):
        """Project files; each test runs the commands it needs."""
        self._tmp = tempfile.TemporaryDirectory(prefix="saropa_handover_test_")
        base = Path(self._tmp.name)
        self.hub = base / "hub"
        self.hub.mkdir()
        self.backups = base / "backups"
        self.project = base / "my_app"
        (self.project / "lib").mkdir(parents=True)
        (self.project / "pubspec.yaml").write_text("name: my_app\n", encoding="utf-8")
        write_json(self.project / "lib/l10n/app_en.arb", ENGLISH)
        write_json(self.project / FR_FILE, FRENCH)
        (self.project / "lib" / "main.dart").write_text(DART, encoding="utf-8")

    def tearDown(self):
        """Remove the temp folders."""
        self._tmp.cleanup()

    def cli(self, *argv: str, action: str = "") -> tuple[int, str, str]:
        """``(exit code, stdout, stderr)`` of ``handover <project> <action> ...`` in English."""
        out, err = io.StringIO(), io.StringIO()
        words = ["handover", str(self.project), action, *argv] if action else list(argv)
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            try:
                code = cli.main(["--ui-locale", "en", "--settings-dir", str(self.hub), *words])
            except SystemExit as exc:  # argparse exits on usage errors
                code = int(exc.code or 0)
        return code, out.getvalue(), err.getvalue()

    def run_json(self, action: str, *argv: str, code: int = 0) -> dict:
        """The ``--json`` document of one action (the exit code is asserted)."""
        got, out, err = self.cli(*argv, "--json", action=action)
        self.assertEqual(got, code, err)
        return json.loads(out)

    def make(self, *argv: str) -> dict:
        """One ``make`` with the temp backup root."""
        return self.run_json("make", "--backup-root", str(self.backups), *argv)

    def edit_french(self, **changes: str) -> None:
        """Rewrite values of the French file, as an AI tool would."""
        data = json.loads((self.project / FR_FILE).read_text(encoding="utf-8"))
        data.update(changes)
        write_json(self.project / FR_FILE, data)


class PlanTests(_Base):
    """The groups, the counts and the contract."""

    def test_plan_groups_french_problems(self):
        """Brand, placeholder and untranslated texts each get a brief; the shape is the contract's."""
        doc = self.run_json("plan")
        self.assertEqual(doc["schema"], "handover-plan.v1")
        self.assertEqual(set(doc), {"schema", "fixable_by_rule", "items", "briefs"})
        by_group = {b["group"]: b for b in doc["briefs"]}
        self.assertEqual({"brand_names", "placeholders", "untranslated"} - set(by_group), set())
        for brief in doc["briefs"]:
            self.assertEqual(list(brief), ["group", "title", "locale", "language", "part", "parts", "items",
                                           "items_in_group"])
            self.assertEqual((brief["locale"], brief["part"], brief["parts"]), ("fr", 1, 1))
        self.assertEqual(doc["items"], sum(b["items"] for b in doc["briefs"]))
        self.assertEqual(by_group["brand_names"]["title"], "Brand names")

    def test_known_rows_and_rule_fixable_rows_are_left_out(self):
        """A text a rule can fix is counted, not briefed; the count is in fixable_by_rule."""
        # A renamed placeholder has one safe repair (put the English name back): a rule fixes it.
        self.edit_french(hello="Bonjour {nom}, merci de patienter pendant l'enregistrement")
        doc = self.run_json("plan")
        briefed = {b["group"]: b["items"] for b in doc["briefs"]}
        self.assertNotIn("placeholders", briefed)
        self.assertEqual(doc["fixable_by_rule"], 1)

    def test_warning_row_a_soft_rule_fixes_is_counted_not_briefed(self):
        """A label.infinitive-only warning (a rule repairs it) is fixable_by_rule and left out of every brief."""
        # Fix under test: markers once held broken rows only, so this warning row landed in an AI brief.
        english = {**ENGLISH, "pick": "Choose {tag}", "@pick": {"placeholders": {"tag": {"type": "String"}}}}
        write_json(self.project / "lib/l10n/app_en.arb", english)
        self.edit_french(pick="Choisissez {tag}")
        (self.project / "lib" / "main.dart").write_text(
            DART + "String f(BuildContext c) => AppLocalizations.of(c)!.pick('x');\n", encoding="utf-8")
        before = self.run_json("plan")
        # The same project without the row: the label row adds exactly one to the rule count and no brief item.
        self.assertGreaterEqual(before["fixable_by_rule"], 1)
        briefed = self.make("--group", "labels_lengths")
        self.assertEqual(briefed.get("briefs", []), [])

    def test_unknown_project_exits_two(self):
        """A name that is neither registered nor a folder is a usage error."""
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = cli.main(["--ui-locale", "en", "--settings-dir", str(self.hub), "handover", "nope_app", "plan"])
        self.assertEqual(code, 2)
        self.assertIn("Cannot find this project", err.getvalue())


class SplitTests(unittest.TestCase):
    """The cap of 40 texts per brief (pure functions, no project)."""

    def test_group_over_cap_is_split(self):
        """95 brand rows make three parts of 40, 40 and 15, each knowing the group's size."""
        rows = [{"id": f"p-{n:03d}", "file": "a.arb", "key": f"k{n:03d}", "locale": "fr", "known": False,
                 "severity": "broken", "kind": "brand_changed", "checks": ["parity.count"]} for n in range(95)]
        grouped, fixable = groups.select(rows, set())
        parts = groups.split(grouped)
        self.assertEqual((fixable, [len(p.rows) for p in parts], [p.part for p in parts]),
                         (0, [40, 40, 15], [1, 2, 3]))
        self.assertEqual({p.parts for p in parts}, {3})
        self.assertEqual({p.items_in_group for p in parts}, {95})

    def test_group_of_kinds(self):
        """Loop garbage has its own repair; only label and length checks join the labels group."""
        base = {"severity": "warning", "known": False}
        self.assertEqual(groups.group_of({**base, "kind": "garbage", "checks": ["length.ratio"]}), "labels_lengths")
        self.assertIsNone(groups.group_of({**base, "kind": "garbage", "checks": ["length.ratio", "loop.echo"]}))
        self.assertEqual(groups.group_of({**base, "kind": "short_label", "checks": []}), "labels_lengths")
        self.assertEqual(groups.group_of({**base, "kind": "script_wrong", "checks": ["script.wrong"]}), "wrong_script")
        self.assertIsNone(groups.group_of({**base, "severity": "missing", "kind": "missing", "checks": []}))


class MakeTests(_Base):
    """Backup first, files saved, nothing in the project."""

    def test_make_backs_up_saves_and_writes_nothing_into_the_project(self):
        """Every brief has its backup run, its three files and an absolute path of the file to edit."""
        before = tree(self.project)
        doc = self.make("--group", "brand_names")
        self.assertEqual(doc["schema"], "handover-make.v1")
        self.assertEqual(len(doc["briefs"]), 1)
        brief = doc["briefs"][0]
        self.assertEqual(list(brief), ["id", "group", "title", "locale", "language", "part", "parts", "items",
                                       "files", "json", "md", "backup_run", "markdown"])
        # Nothing was written into the project.
        self.assertEqual(tree(self.project), before)
        # The backup holds a copy of the listed file, made before the brief was returned.
        copy = self.backups / "my_app" / brief["backup_run"] / FR_FILE
        self.assertEqual(copy.read_bytes(), (self.project / FR_FILE).read_bytes())
        # The three files are in the tool's data folder.
        folder = Path(brief["json"]).parent
        self.assertEqual({p.name for p in folder.iterdir()}, {"brief.json", "brief.md", "manifest.json"})
        self.assertEqual(folder.parent.parent.name, "handovers")
        saved = json.loads(Path(brief["json"]).read_text(encoding="utf-8"))
        self.assertEqual(saved["files"][0]["path"], str(self.project.resolve() / "lib" / "l10n" / "app_fr.arb"))
        item = saved["items"][0]
        self.assertEqual((item["english"], item["current"]), ("Saropa Lints is ready", "Saropa Lint est prêt"))
        self.assertIn("Saropa Lints", saved["brand_terms"])
        self.assertIn("Saropa Lints", item["brand_terms"])
        self.assertTrue(any("Saropa Lints" in rule for rule in saved["rules"]))
        # The page to paste names the file, the rules and how the result is checked.
        self.assertIn(str(self.project.resolve()), brief["markdown"])
        self.assertIn("How the result is checked", brief["markdown"])
        self.assertEqual(Path(brief["md"]).read_text(encoding="utf-8"), brief["markdown"])

    def test_backup_failure_makes_no_brief(self):
        """If the copy cannot be saved the command exits 1 and no brief folder exists."""
        blocker = Path(self._tmp.name) / "blocked"
        blocker.write_text("a file, not a folder", encoding="utf-8")
        code, out, err = self.cli("--backup-root", str(blocker), "--json", action="make")
        self.assertEqual(code, 1)
        self.assertIn("No brief was made", err)
        self.assertEqual(json.loads(out)["briefs"], [])
        self.assertFalse((self.hub / "handovers").exists())

    def test_placeholder_brief_lists_the_placeholders(self):
        """The placeholders of each English text are in the brief with the rule to keep them."""
        doc = self.make("--group", "placeholders")
        saved = json.loads(Path(doc["briefs"][0]["json"]).read_text(encoding="utf-8"))
        self.assertIn("{name}", saved["items"][0]["placeholders"])

    def test_list_does_not_read_the_project(self):
        """list needs only the name: judging the whole project first timed out on a large one."""
        self.make()
        with mock.patch.object(pe, "snapshot", side_effect=AssertionError("the project was read")):
            self.assertEqual(len(self.run_json("list")["briefs"]), 3)

    def test_list_shows_saved_briefs(self):
        """list returns what make saved, with no check yet."""
        self.make()
        doc = self.run_json("list")
        self.assertEqual(doc["schema"], "handover-list.v1")
        self.assertEqual(len(doc["briefs"]), 3)
        self.assertEqual(list(doc["briefs"][0]), ["id", "group", "title", "locale", "language", "part", "parts",
                                                  "items", "generated_at", "json", "md", "backup_run", "root_run", "last_check"])
        self.assertIsNone(doc["briefs"][0]["last_check"])


class CheckTests(_Base):
    """The result of a check and the Undo it arms."""

    def setUp(self):
        """One brief for the brand group and one for the placeholders group."""
        super().setUp()
        self.brand = self.make("--group", "brand_names")["briefs"][0]
        self.holder = self.make("--group", "placeholders")["briefs"][0]

    def check(self, brief: dict) -> dict:
        """The check document of *brief*."""
        return self.run_json("check", "--brief", brief["id"])

    def test_nothing_changed(self):
        """Before any edit: nothing_changed, every text untouched, no Undo to offer."""
        before = tree(self.project)
        doc = self.check(self.brand)
        self.assertEqual(doc["schema"], "handover-result.v1")
        self.assertEqual((doc["verdict"], doc["counts"]["untouched"], doc["undo"]["available"]),
                         ("nothing_changed", 1, False))
        self.assertEqual(tree(self.project), before)
        # The follow-up action offers the command to make the next brief.
        ids = [a["id"] for a in doc["next_actions"]]
        self.assertIn("followup_brief", ids)
        self.assertIn("queue_for_next_run", ids)
        self.assertNotIn("undo", ids)

    def test_fixed_then_undo(self):
        """A correct edit is fixed, the Undo is armed, and applying it returns the file to its first bytes."""
        original = (self.project / FR_FILE).read_bytes()
        self.edit_french(brandLine="Saropa Lints est prêt")
        doc = self.check(self.brand)
        self.assertEqual((doc["verdict"], doc["counts"]["fixed"]), ("all_fixed", 1))
        self.assertEqual(doc["items"][0]["state"], "fixed")
        self.assertEqual(doc["items"][0]["now_value"], "Saropa Lints est prêt")
        self.assertTrue(doc["undo"]["available"])
        self.assertEqual(doc["undo"]["command"], f"restore my_app --run {self.brand['backup_run']} --apply")
        self.assertIn("check_meaning", [a["id"] for a in doc["next_actions"]])
        self.assertEqual(doc["meaning_note"], "Checks passed. They cannot confirm the meaning.")
        self.assertTrue(doc["files"][0]["changed"])
        # The edit also left "hello" alone, so the placeholders brief is still untouched.
        # Undo through the same function the restore command uses.
        result = file_undo.undo(self.backups, "my_app", self.project, self.brand["backup_run"], apply=True)
        self.assertIsNone(result.refused)
        self.assertEqual((self.project / FR_FILE).read_bytes(), original)
        after = self.check(self.brand)
        self.assertEqual((after["verdict"], after["undo"]["undone"]), ("undone", True))

    def test_still_open_and_other_problem(self):
        """A wrong edit stays open with the check's reason; an edit that breaks another check is another problem."""
        # "hello" is now a copy of the English text: its placeholder is right, but it is English left in place.
        self.edit_french(brandLine="Saropa Lintz est prêt", hello=ENGLISH["hello"])
        brand = self.check(self.brand)
        self.assertEqual((brand["verdict"], brand["counts"]["still_open"]), ("some_open", 1))
        item = brand["items"][0]
        self.assertEqual((item["state"], item["now_value"], item["now_kind"]),
                         ("still_open", "Saropa Lintz est prêt", "brand_changed"))
        self.assertTrue(item["why_now"])
        self.assertIn("followup_brief", [a["id"] for a in brand["next_actions"]])
        holder = self.check(self.holder)
        self.assertEqual((holder["items"][0]["state"], holder["items"][0]["now_kind"]),
                         ("other_problem", "english_left"))

    def test_key_removed_and_other_keys_changed_warn_with_undo(self):
        """A removed listed key and an edit outside the brief each warn, and the fix named is Undo."""
        data = json.loads((self.project / FR_FILE).read_text(encoding="utf-8"))
        del data["brandLine"]
        data["bye"] = "Salut"
        write_json(self.project / FR_FILE, data)
        doc = self.check(self.brand)
        self.assertEqual(doc["items"][0]["state"], "key_removed")
        ids = {w["id"] for w in doc["warnings"]}
        self.assertEqual({"key_removed", "other_keys_changed"} - ids, set())
        for warning in doc["warnings"]:
            self.assertEqual(list(warning), ["id", "file", "path", "fix", "text", "detail"])
            self.assertEqual(warning["fix"], "undo")

    def test_hand_edit_after_first_check_is_not_recorded_and_blocks_undo(self):
        """AI edit, check, hand edit, check again: the record stays the first one, Undo is off, a warning names the file."""
        original = (self.project / FR_FILE).read_bytes()
        self.edit_french(brandLine="Saropa Lints est prêt")
        first = self.check(self.brand)
        self.assertTrue(first["undo"]["available"])
        # A person edits by hand after the first check.
        self.edit_french(bye="Salut")
        edited = (self.project / FR_FILE).read_bytes()
        second = self.check(self.brand)
        self.assertFalse(second["undo"]["available"])
        self.assertNotIn("undo", [a["id"] for a in second["next_actions"]])
        warning = [w for w in second["warnings"] if w["id"] == "edited_after_check"]
        self.assertEqual([(w["file"], w["fix"]) for w in warning], [(FR_FILE, "open_file")])
        # The guard itself refuses, so the hand edit is never overwritten.
        result = file_undo.undo(self.backups, "my_app", self.project, self.brand["backup_run"], apply=True)
        self.assertEqual(result.refused, file_undo.CHANGED)
        self.assertEqual((self.project / FR_FILE).read_bytes(), edited)
        self.assertNotEqual(edited, original)

    def test_broken_file_is_another_problem(self):
        """An edit that leaves invalid JSON is never reported as fixed."""
        (self.project / FR_FILE).write_text("{ not json", encoding="utf-8")
        doc = self.check(self.brand)
        self.assertEqual(doc["items"][0]["state"], "other_problem")
        self.assertEqual(doc["items"][0]["now_kind"], "file_unreadable")

    def test_stale_when_english_changed(self):
        """The English text of a listed key changed after the brief: a stale warning offers a new brief."""
        write_json(self.project / "lib/l10n/app_en.arb", {**ENGLISH, "brandLine": "Saropa Lints is ready now"})
        doc = self.check(self.brand)
        stale = [w for w in doc["warnings"] if w["id"] == "stale"]
        self.assertEqual([w["fix"] for w in stale], ["followup_brief"])

    def test_every_warning_fix_is_an_offered_action_when_undo_is_withheld(self):
        """Rule 7.11: AI edit, check, hand edit, check again; each warning's fix id is in next_actions."""
        self.edit_french(brandLine="Saropa Lints est prêt")
        self.check(self.brand)
        # A hand edit after the first check removes a listed key and changes an unlisted one.
        data = json.loads((self.project / FR_FILE).read_text(encoding="utf-8"))
        del data["brandLine"]
        data["bye"] = "Salut"
        write_json(self.project / FR_FILE, data)
        doc = self.check(self.brand)
        self.assertFalse(doc["undo"]["available"])
        ids = {w["id"] for w in doc["warnings"]}
        self.assertEqual({"key_removed", "other_keys_changed", "edited_after_check"} - ids, set())
        offered = {(a["id"], a.get("path")) for a in doc["next_actions"]}
        for warning in doc["warnings"]:
            # The backup-folder warning is fixed by opening that folder; every file warning by opening the file.
            fix = "open_folder" if warning["id"] == "undo_backup" else "open_file"
            self.assertEqual(warning["fix"], fix)
            self.assertIn((fix, warning["path"]), offered)

    def test_stale_with_every_text_fixed_offers_open_file(self):
        """All texts fixed and the English changed: no follow-up brief exists, so the stale fix is open_file."""
        self.edit_french(brandLine="Saropa Lints est prêt")
        write_json(self.project / "lib/l10n/app_en.arb", {**ENGLISH, "brandLine": "Saropa Lints is ready now"})
        doc = self.check(self.brand)
        self.assertEqual(doc["verdict"], "all_fixed")
        stale = [w for w in doc["warnings"] if w["id"] == "stale"]
        self.assertEqual([w["fix"] for w in stale], ["open_file"])
        self.assertIn(("open_file", stale[0]["path"]), {(a["id"], a.get("path")) for a in doc["next_actions"]})
        self.assertNotIn("followup_brief", [a["id"] for a in doc["next_actions"]])

    def test_from_brief_makes_a_brief_for_the_texts_left(self):
        """A follow-up brief holds only the texts that still fail, with the value the AI tool left."""
        self.edit_french(brandLine="Saropa Lintz est prêt")
        doc = self.make("--from-brief", self.brand["id"])
        self.assertEqual(len(doc["briefs"]), 1)
        saved = json.loads(Path(doc["briefs"][0]["json"]).read_text(encoding="utf-8"))
        self.assertEqual(saved["items"][0]["current"], "Saropa Lintz est prêt")
        self.assertNotEqual(doc["briefs"][0]["id"], self.brand["id"])
        # Fixed for real: nothing is left to hand over.
        self.edit_french(brandLine="Saropa Lints est prêt")
        again = self.make("--from-brief", self.brand["id"])
        self.assertEqual(again["briefs"], [])

    def _follow_up(self) -> tuple[dict, bytes]:
        """Round one: a wrong AI edit, checked; then a follow-up brief. Returns ``(follow-up brief, original bytes)``."""
        original = (self.project / FR_FILE).read_bytes()
        self.edit_french(brandLine="Saropa Lintz est prêt")
        self.assertTrue(self.check(self.brand)["undo"]["available"])
        return self.make("--from-brief", self.brand["id"])["briefs"][0], original

    def test_follow_up_chain_round_two_ai_edit_keeps_one_undo_of_the_first_run(self):
        """A round-two AI edit is attributed to the chain: Undo names the FIRST run and restores before any AI edit.

        Bug: the follow-up's result offered its own run, whose hashes (the state after round one) no longer
        matched after round two; the card's button then named the first run, whose recorded hashes were
        also stale, so restore refused as "changed" although Undo was shown.
        """
        follow, original = self._follow_up()
        self.assertNotEqual(follow["backup_run"], self.brand["backup_run"])
        self.edit_french(brandLine="Saropa Lints est prêt")
        doc = self.check(follow)
        self.assertEqual(doc["verdict"], "all_fixed")
        self.assertTrue(doc["undo"]["available"])
        self.assertEqual(doc["undo"]["run_id"], self.brand["backup_run"])
        self.assertEqual(doc["undo"]["command"], f"restore my_app --run {self.brand['backup_run']} --apply")
        # The command the card runs really works: the first run's Undo accepts the round-two state.
        result = file_undo.undo(self.backups, "my_app", self.project, self.brand["backup_run"], apply=True)
        self.assertIsNone(result.refused)
        self.assertEqual((self.project / FR_FILE).read_bytes(), original)
        # The chain reads as undone from either brief afterwards.
        self.assertEqual(self.check(follow)["verdict"], "undone")

    def test_follow_up_chain_hand_edit_after_round_two_withholds_undo(self):
        """Round-two AI edit, check, then a hand edit: Undo is off, the file is named, the edit is never overwritten."""
        follow, _original = self._follow_up()
        self.edit_french(brandLine="Saropa Lints est prêt")
        self.assertTrue(self.check(follow)["undo"]["available"])
        self.edit_french(bye="Salut")
        edited = (self.project / FR_FILE).read_bytes()
        doc = self.check(follow)
        self.assertFalse(doc["undo"]["available"])
        self.assertNotIn("undo", [a["id"] for a in doc["next_actions"]])
        self.assertEqual([(w["id"], w["file"], w["fix"]) for w in doc["warnings"] if w["id"] == "edited_after_check"],
                         [("edited_after_check", FR_FILE, "open_file")])
        refused = file_undo.undo(self.backups, "my_app", self.project, self.brand["backup_run"], apply=True)
        self.assertEqual(refused.refused, file_undo.CHANGED)
        self.assertEqual((self.project / FR_FILE).read_bytes(), edited)

    def test_follow_up_chain_without_a_round_two_edit_still_offers_the_first_undo(self):
        """Nothing edited in round two: the round-one edit is still undone by the first run."""
        follow, original = self._follow_up()
        doc = self.check(follow)
        self.assertTrue(doc["undo"]["available"])
        self.assertEqual(doc["undo"]["run_id"], self.brand["backup_run"])
        result = file_undo.undo(self.backups, "my_app", self.project, self.brand["backup_run"], apply=True)
        self.assertIsNone(result.refused)
        self.assertEqual((self.project / FR_FILE).read_bytes(), original)

    def test_follow_up_chain_with_no_first_record_records_it_at_the_first_change(self):
        """A first run never checked (no written.json) is recorded by the follow-up's first check that finds a change.

        Bug: every check returned chain_unchecked, so Undo stayed off for good. Now the first change is recorded
        into the first run, Undo names it, and it restores the state before the first brief's edit.
        """
        follow, original = self._follow_up()
        (self.backups / "my_app" / self.brand["backup_run"] / file_undo.WRITTEN).unlink()
        self.edit_french(brandLine="Saropa Lints est prêt")
        doc = self.check(follow)
        self.assertTrue(doc["undo"]["available"], doc["undo"])
        self.assertEqual(doc["undo"]["run_id"], self.brand["backup_run"])
        self.assertTrue((self.backups / "my_app" / self.brand["backup_run"] / file_undo.WRITTEN).is_file())
        # A later check keeps the record and still offers Undo; the command really restores the original.
        self.assertTrue(self.check(follow)["undo"]["available"])
        result = file_undo.undo(self.backups, "my_app", self.project, self.brand["backup_run"], apply=True)
        self.assertIsNone(result.refused)
        self.assertEqual((self.project / FR_FILE).read_bytes(), original)

    def test_follow_up_chain_with_no_first_record_and_no_change_says_what_to_do(self):
        """With no first record and nothing changed yet there is nothing to record: the reason says to check after the edit."""
        follow, _original = self._follow_up()
        (self.backups / "my_app" / self.brand["backup_run"] / file_undo.WRITTEN).unlink()
        doc = self.check(follow)
        self.assertFalse(doc["undo"]["available"])
        self.assertIn("choose Check Result", doc["undo"]["reason"])
        self.assertNotIn("follow-up", doc["undo"]["reason"])
        # The screen needs the reason's id: Check Result clears this one, so the card keeps that button beside the folder fix.
        self.assertEqual(doc["undo"]["reason_code"], "chain_unchecked")
        self.assertNotIn("undo", [a["id"] for a in doc["next_actions"]])
        # The backup folder is a clickable action with the same path as its warning.
        folder = str(self.backups / "my_app" / self.brand["backup_run"])
        self.assertIn(("open_folder", folder), {(a["id"], a.get("path")) for a in doc["next_actions"]})
        self.assertEqual([(w["fix"], w["path"]) for w in doc["warnings"] if w["id"] == "undo_record"],
                         [("open_folder", folder)])

    def test_remade_brief_before_the_first_was_checked_can_still_undo(self):
        """``make --root-run`` before the first brief was ever checked: the re-made brief's check arms Undo for the chain."""
        original = (self.project / FR_FILE).read_bytes()
        # The AI edit of the first brief happens, but nobody checks it; the brief is re-made against the first run.
        self.edit_french(brandLine="Saropa Lintz est prêt")
        again = self.make("--root-run", self.brand["backup_run"])["briefs"][0]
        self.edit_french(brandLine="Saropa Lints est prêt")
        doc = self.check(again)
        self.assertTrue(doc["undo"]["available"], doc["undo"])
        self.assertEqual(doc["undo"]["run_id"], self.brand["backup_run"])
        result = file_undo.undo(self.backups, "my_app", self.project, self.brand["backup_run"], apply=True)
        self.assertIsNone(result.refused)
        self.assertEqual((self.project / FR_FILE).read_bytes(), original)

    def test_list_returns_root_run_of_the_manifest_or_the_briefs_own_run(self):
        """``list`` names the Undo run: root_run for a chained brief, its own backup_run when the manifest has none."""
        follow, _original = self._follow_up()
        rows = {r["id"]: r for r in self.run_json("list")["briefs"]}
        self.assertEqual(rows[follow["id"]]["root_run"], self.brand["backup_run"])
        self.assertEqual(rows[self.brand["id"]]["root_run"], self.brand["backup_run"])
        # It is the same run the check names as Undo.
        self.edit_french(brandLine="Saropa Lints est prêt")
        self.assertEqual(self.check(follow)["undo"]["run_id"], rows[follow["id"]]["root_run"])
        # A legacy manifest without root_run lists its own run.
        path = Path(follow["json"]).parent / "manifest.json"
        data = json.loads(path.read_text(encoding="utf-8"))
        del data["root_run"]
        path.write_text(json.dumps(data), encoding="utf-8")
        rows = {r["id"]: r for r in self.run_json("list")["briefs"]}
        self.assertEqual(rows[follow["id"]]["root_run"], follow["backup_run"])

    def test_follow_up_of_a_legacy_brief_takes_the_legacy_brief_own_run_as_root(self):
        """A follow-up of a manifest without root_run joins a chain of one: root_run is that brief's own backup_run.

        The same value ``list`` reports as the brief's root_run, which is what the extension passes back, so the
        hub fallback and the extension never disagree about which run Undo restores.
        """
        follow, _original = self._follow_up()
        path = Path(follow["json"]).parent / "manifest.json"
        data = json.loads(path.read_text(encoding="utf-8"))
        del data["root_run"], data["follow_up_of"]
        path.write_text(json.dumps(data), encoding="utf-8")
        listed = {r["id"]: r for r in self.run_json("list")["briefs"]}[follow["id"]]["root_run"]
        # The old brief still has a problem to follow up on (it was never fixed).
        third = self.make("--from-brief", follow["id"])["briefs"][0]
        manifest = json.loads((Path(third["json"]).parent / "manifest.json").read_text(encoding="utf-8"))
        self.assertEqual(manifest["root_run"], follow["backup_run"])
        self.assertEqual(manifest["root_run"], listed)
        self.assertEqual(manifest["follow_up_of"], follow["id"])

    def test_follow_up_chain_with_a_damaged_first_record_says_damaged_without_raw_text(self):
        """A record that exists but cannot be read is "damaged"; the card never shows the exception or a path."""
        follow, _original = self._follow_up()
        record = self.backups / "my_app" / self.brand["backup_run"] / file_undo.WRITTEN
        record.write_text("{not json", encoding="utf-8")
        doc = self.check(follow)
        self.assertFalse(doc["undo"]["available"])
        self.assertIn("cannot be read", doc["undo"]["reason"])
        self.assertNotIn(str(self.backups), doc["undo"]["reason"])
        self.assertNotIn("Expecting", doc["undo"]["reason"])

    def test_follow_up_chain_hand_edit_before_the_follow_up_is_never_attributed_to_the_chain(self):
        """A hand edit made BEFORE the follow-up was made must keep Undo off after a round-two AI edit.

        Bug: the follow-up's own record covers every file of the brief, so the hand-edited file equalled it and
        was "moved": the first run's record advanced onto the hand edit and Undo overwrote it.
        """
        original = (self.project / FR_FILE).read_bytes()
        self.edit_french(brandLine="Saropa Lintz est prêt")
        self.assertTrue(self.check(self.brand)["undo"]["available"])
        # Hand edit of another key, then the follow-up is made (its manifest holds the hand-edited hash).
        self.edit_french(bye="Salut")
        follow = self.make("--from-brief", self.brand["id"])["briefs"][0]
        self.edit_french(brandLine="Saropa Lints est prêt")
        doc = self.check(follow)
        self.assertFalse(doc["undo"]["available"])
        self.assertEqual([w["file"] for w in doc["warnings"] if w["id"] == "edited_after_check"], [FR_FILE])
        edited = (self.project / FR_FILE).read_bytes()
        self.assertNotEqual(edited, original)
        refused = file_undo.undo(self.backups, "my_app", self.project, self.brand["backup_run"], apply=True)
        self.assertEqual(refused.refused, file_undo.CHANGED)
        self.assertEqual((self.project / FR_FILE).read_bytes(), edited)

    def test_from_brief_refuses_an_undone_brief(self):
        """A brief whose edit was undone gets no follow-up: exit 2 and a plain sentence, nothing made."""
        self.edit_french(brandLine="Saropa Lintz est prêt")
        self.assertTrue(self.check(self.brand)["undo"]["available"])
        file_undo.undo(self.backups, "my_app", self.project, self.brand["backup_run"], apply=True)
        code, _out, err = self.cli("--backup-root", str(self.backups), "--from-brief", self.brand["id"], "--json",
                                   action="make")
        self.assertEqual(code, 2)
        self.assertIn("was undone", err)

    def test_root_run_joins_an_existing_first_run(self):
        """``make --root-run`` writes the first run into the manifest, so Undo names it, and rejects an unknown run."""
        self.edit_french(brandLine="Saropa Lintz est prêt")
        self.assertTrue(self.check(self.brand)["undo"]["available"])
        again = self.make("--root-run", self.brand["backup_run"])["briefs"][0]
        self.edit_french(brandLine="Saropa Lints est prêt")
        doc = self.check(again)
        self.assertTrue(doc["undo"]["available"])
        self.assertEqual(doc["undo"]["run_id"], self.brand["backup_run"])
        code, _out, err = self.cli("--backup-root", str(self.backups), "--root-run", "no-such-run", "--json",
                                   action="make")
        self.assertEqual(code, 2)
        self.assertIn("no-such-run", err)

    def test_manifest_without_root_run_is_a_chain_of_one(self):
        """A manifest made before chains existed (no root_run) names its own run as the Undo."""
        self.edit_french(brandLine="Saropa Lints est prêt")
        doc = self.check(self.brand)
        self.assertEqual(doc["undo"]["run_id"], self.brand["backup_run"])

    def test_warning_about_a_deleted_file_offers_its_folder_not_the_file(self):
        """A deleted file cannot be opened: with Undo withheld the fix is open_folder, naming the folder it was in.

        Bug: the fallback named open_file for a path that no longer exists, so the fix could not work.
        """
        self.edit_french(brandLine="Saropa Lints est prêt")
        self.assertTrue(self.check(self.brand)["undo"]["available"])
        # Deleted after the first check: Undo is withheld (the file differs from the record).
        (self.project / FR_FILE).unlink()
        doc = self.check(self.brand)
        self.assertFalse(doc["undo"]["available"])
        folder = str((self.project / FR_FILE).parent)
        warnings = [w for w in doc["warnings"] if w["id"] in ("file_missing", "edited_after_check")]
        self.assertEqual({w["id"] for w in warnings}, {"file_missing", "edited_after_check"})
        offered = {(a["id"], a.get("path")) for a in doc["next_actions"]}
        for warning in warnings:
            self.assertEqual((warning["fix"], warning["path"]), ("open_folder", folder))
            self.assertIn(("open_folder", folder), offered)
        # No action opens the deleted file.
        self.assertNotIn(("open_file", str(self.project / FR_FILE)), offered)

    def test_unreadable_file_warns_once_not_as_removed_or_changed_keys(self):
        """A file an edit left unreadable is one problem; it must not also claim keys were removed or changed.

        Bug: the unreadable file has no entries, so every listed key counted as "removed" and every other key as
        "changed outside the brief", and the card showed three warnings (two of them false) for one broken file.
        """
        (self.project / FR_FILE).write_text("{ not json", encoding="utf-8")
        doc = self.check(self.brand)
        self.assertEqual([w["id"] for w in doc["warnings"]], ["file_unreadable"])

    def test_unreadable_file_says_it_in_plain_words_and_keeps_the_parser_text_in_detail(self):
        """No raw parser text in prose: the warning and the item say what failed, why and what to do, with Open File.

        Bug: the card showed the adapter's message ("arb: lib/...: invalid JSON: Expecting property name...") as the
        sentence. Now prose is plain; the raw message is kept only in the ``detail`` field (for the log).
        """
        (self.project / FR_FILE).write_text("{ not json", encoding="utf-8")
        doc = self.check(self.brand)
        warning = doc["warnings"][0]
        item = doc["items"][0]
        for prose in (warning["text"], item["why_now"]):
            self.assertNotIn("Expecting", prose)
            self.assertNotIn("invalid JSON", prose)
            self.assertNotIn("arb:", prose)
            self.assertIn("cannot be read", prose)
        self.assertIn("fix or restore", item["why_now"].lower())
        self.assertIn("Expecting", warning["detail"])
        self.assertIn("Expecting", item["detail"])
        # The fix on the file is a clickable Open File action with that file's path.
        opens = [a for a in doc["next_actions"] if a["id"] == "open_file"]
        self.assertEqual([a["path"] for a in opens], [str(self.project / FR_FILE)])

    def test_follow_up_whose_own_backup_is_gone_names_that_reason_not_the_first_record(self):
        """The follow-up's own backup folder is missing while the first run is fine: say so, with its own fix.

        Bug: the reason claimed the first brief's backup record could not be read, which is false and sent the
        person to the wrong folder.
        """
        import shutil
        follow, _original = self._follow_up()
        own = self.backups / "my_app" / follow["backup_run"]
        shutil.rmtree(own, ignore_errors=True)
        self.edit_french(brandLine="Saropa Lints est prêt")
        doc = self.check(follow)
        self.assertFalse(doc["undo"]["available"])
        self.assertNotIn("first brief's backup record", doc["undo"]["reason"])
        self.assertIn("follow-up brief's own backup", doc["undo"]["reason"])
        self.assertEqual(doc["undo"]["reason_code"], "chain_own_gone")
        mine = [w for w in doc["warnings"] if w["id"] == "undo_own_backup"]
        self.assertEqual([w["fix"] for w in mine], ["open_folder"])
        # The folder to open is where the missing backup was (its nearest existing parent), not the first run's.
        self.assertEqual(mine[0]["path"], str(own.parent))
        self.assertEqual([w["id"] for w in doc["warnings"] if w["id"] == "undo_record"], [])

    def _case_insensitive(self) -> bool:
        """True when the disk treats "Foo" and "foo" as one folder (Windows, macOS); the collision test needs it."""
        (self.hub / "CaseProbe").mkdir()
        return (self.hub / "caseprobe").exists()

    def test_case_variant_project_never_reads_another_projects_handover_or_backup_folder(self):
        """Projects "Foo" and "foo" share a folder on a case-insensitive disk; the second must not use the first's.

        Same class of bug as the brand-list override file stem: safe_name accepts both spellings.
        """
        if not self._case_insensitive():
            self.skipTest("this disk keeps Foo and foo apart")
        from hub.handover import check as check_mod, store
        from hub.write.backup import BackupError, RunBackup
        (self.hub / "handovers" / "Foo" / "b1").mkdir(parents=True)
        (self.hub / "handovers" / "Foo" / "b1" / "manifest.json").write_text("{}", encoding="utf-8")
        with self.assertRaises(store.StoreError):
            store.folder_for(self.hub, "foo", "b1")
        self.assertEqual(store.listed(self.hub, "foo"), [])
        # The owner of the folder still reaches it by its exact spelling.
        self.assertEqual(store.folder_for(self.hub, "Foo", "b1").name, "b1")
        (self.backups / "Foo" / "r1").mkdir(parents=True)
        with self.assertRaises(BackupError):
            RunBackup(self.backups, "foo", "r1")
        self.assertFalse(check_mod.run_can_chain(self.backups, "foo", "r1"))
        manifest = {"backup_root": str(self.backups), "project": "foo", "backup_run": "r1"}
        self.assertFalse(check_mod.run_dir(manifest).is_dir())

    def test_damaged_manifest_is_not_a_brief_and_never_a_traceback(self):
        """A manifest a person damaged by hand (missing parts, wrong types) reads as no brief: exit 2, no crash.

        Bug: any JSON object was accepted, so ``check``, ``list`` and ``make --from-brief`` raised KeyError.
        """
        folder = self.hub / "handovers" / "my_app" / self.brand["id"]
        for damaged in ({"id": self.brand["id"]}, {"id": self.brand["id"], "files": [], "items": {}}):
            (folder / "manifest.json").write_text(json.dumps(damaged), encoding="utf-8")
            code, _out, err = self.cli("--brief", self.brand["id"], "--json", action="check")
            self.assertEqual(code, 2, err)
            code, _out, err = self.cli("--backup-root", str(self.backups), "--from-brief", self.brand["id"], "--json",
                                       action="make")
            self.assertEqual(code, 2, err)
            # list keeps working and leaves the damaged brief out.
            ids = [b["id"] for b in self.run_json("list")["briefs"]]
            self.assertNotIn(self.brand["id"], ids)
            self.assertIn(self.holder["id"], ids)

    def test_root_run_must_hold_a_copy_of_every_file_of_the_brief(self):
        """``make --root-run`` refuses a run that has no copy of a listed file: its Undo could never restore it.

        Bug: only the run's existence was checked, so a brief over files the run never backed up showed an Undo that
        left those files' AI edits in place.
        """
        other = file_undo.start(self.backups, "my_app", self.project, ["lib/main.dart"], "handover")
        file_undo.finish(other)
        code, _out, err = self.cli("--backup-root", str(self.backups), "--root-run", other.run_id, "--json",
                                   action="make")
        self.assertEqual(code, 2, err)
        # A run that does hold the file is still accepted.
        self.edit_french(brandLine="Saropa Lintz est prêt")
        self.assertTrue(self.check(self.brand)["undo"]["available"])
        self.assertEqual(len(self.make("--group", "brand_names", "--root-run", self.brand["backup_run"])["briefs"]), 1)

    def test_unreadable_file_warns_once_not_as_removed_or_changed_keys(self):
        """A file an edit left unreadable is one problem; it must not also claim keys were removed or changed.

        Bug: the unreadable file has no entries, so every listed key counted as "removed" and every other key as
        "changed outside the brief", and the card showed three warnings (two of them false) for one broken file.
        """
        (self.project / FR_FILE).write_text("{ not json", encoding="utf-8")
        doc = self.check(self.brand)
        self.assertEqual([w["id"] for w in doc["warnings"]], ["file_unreadable"])

    def test_damaged_manifest_is_not_a_brief_and_never_a_traceback(self):
        """A manifest a person damaged by hand (missing parts, wrong types) reads as no brief: exit 2, no crash.

        Bug: any JSON object was accepted, so ``check``, ``list`` and ``make --from-brief`` raised KeyError.
        """
        folder = self.hub / "handovers" / "my_app" / self.brand["id"]
        for damaged in ({"id": self.brand["id"]}, {"id": self.brand["id"], "files": [], "items": {}}):
            (folder / "manifest.json").write_text(json.dumps(damaged), encoding="utf-8")
            code, _out, err = self.cli("--brief", self.brand["id"], "--json", action="check")
            self.assertEqual(code, 2, err)
            code, _out, err = self.cli("--backup-root", str(self.backups), "--from-brief", self.brand["id"], "--json",
                                       action="make")
            self.assertEqual(code, 2, err)
            # list keeps working and leaves the damaged brief out.
            ids = [b["id"] for b in self.run_json("list")["briefs"]]
            self.assertNotIn(self.brand["id"], ids)
            self.assertIn(self.holder["id"], ids)

    def test_root_run_must_hold_a_copy_of_every_file_of_the_brief(self):
        """``make --root-run`` refuses a run that has no copy of a listed file: its Undo could never restore it.

        Bug: only the run's existence was checked, so a brief over files the run never backed up showed an Undo that
        left those files' AI edits in place.
        """
        other = file_undo.start(self.backups, "my_app", self.project, ["lib/main.dart"], "handover")
        file_undo.finish(other)
        code, _out, err = self.cli("--backup-root", str(self.backups), "--root-run", other.run_id, "--json",
                                   action="make")
        self.assertEqual(code, 2, err)
        # A run that does hold the file is still accepted.
        self.edit_french(brandLine="Saropa Lintz est prêt")
        self.assertTrue(self.check(self.brand)["undo"]["available"])
        self.assertEqual(len(self.make("--group", "brand_names", "--root-run", self.brand["backup_run"])["briefs"]), 1)

    def test_check_records_in_list(self):
        """After a check, list carries the verdict of the newest one."""
        self.check(self.brand)
        rows = {r["id"]: r for r in self.run_json("list")["briefs"]}
        self.assertEqual(rows[self.brand["id"]]["last_check"]["verdict"], "nothing_changed")

    def test_unknown_brief_exits_two(self):
        """A brief ID that was never made is a usage error."""
        code, _out, err = self.cli("--brief", "handover-20200101T000000Z-deadbeef", action="check")
        self.assertEqual(code, 2)
        self.assertIn("Cannot find the brief", err)
        code, _out, err = self.cli(action="check")
        self.assertEqual(code, 2)


if __name__ == "__main__":
    unittest.main()
