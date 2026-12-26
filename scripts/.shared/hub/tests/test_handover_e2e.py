"""``translate.py handover`` end to end through the real CLI: plan, make, AI edit, check, hand edit, check, Undo.

Why this test: ``test_handover`` proves each piece alone (and calls ``file_undo.undo`` directly). This one runs
the whole flow a developer gets from "Brief for AI Tool" the way the extension runs it: only ``cli.main`` calls,
with the project registered and approved in a temp hub (the write gate of ``restore --apply`` refuses a folder
or an unapproved project), a temp backup root, and fake data. It checks the documents against
``docs/contracts/handover.v1.md`` and ``restore.v1.md``, including the exact ``restore --apply`` answer of a
brief run that ``extension/src/screens/tabs/problemsHandover.ts`` reads. No model runs, no translation.
"""
from __future__ import annotations

import sys
from pathlib import Path

# Cache isolation first (repo rule), then the hub test environment.
_SHARED = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(_SHARED / "i18n" / "tests"))
import _isolation  # noqa: E402,F401
import _hub_env  # noqa: E402,F401  (after _isolation)

sys.path.insert(0, str(_hub_env.fixture_dir("write")))

import contextlib  # noqa: E402
import io  # noqa: E402
import json  # noqa: E402
import tempfile  # noqa: E402
import unittest  # noqa: E402

from hub import cli  # noqa: E402
from hub.settings import register  # noqa: E402

NAME = "e2e_app"
ENGLISH = {
    "@@locale": "en",
    "brandLine": "Saropa Lints is ready",
    "hello": "Hello {name}, please wait while the file is saved",
    "@hello": {"placeholders": {"name": {"type": "String"}}},
    "wait": "Please wait while the file is saved",
    "open": "Open the file",
    "bye": "Goodbye",
}
# French: the brand lost its "s", "hello" gained a placeholder (no rule repair), "wait" was left in English.
FRENCH = {"@@locale": "fr", "brandLine": "Saropa Lint est prêt", "hello": "Bonjour {name} {extra} merci",
          "wait": "Please wait while the file is saved", "open": "Ouvrir le fichier", "bye": "Au revoir"}
# Russian: "open" is Latin letters (wrong script); the rest is Cyrillic and fine.
RUSSIAN = {"@@locale": "ru", "brandLine": "Saropa Lints готов", "hello": "Привет, {name}, подождите, пока файл сохраняется",
           "wait": "Подождите, пока файл сохраняется", "open": "Otkryt fayl", "bye": "До свидания"}
DART = """import 'package:flutter/widgets.dart';

String a(BuildContext c) => AppLocalizations.of(c)!.brandLine;
String b(BuildContext c) => AppLocalizations.of(c)!.hello('x');
String d(BuildContext c) => AppLocalizations.of(c)!.wait;
String e(BuildContext c) => AppLocalizations.of(c)!.bye;
String f(BuildContext c) => AppLocalizations.of(c)!.open;
"""
FR = "lib/l10n/app_fr.arb"
RU = "lib/l10n/app_ru.arb"


def write_json(path: Path, data: dict) -> None:
    """One catalog file, UTF-8 (what an AI tool leaves behind)."""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


class HandoverEndToEnd(unittest.TestCase):
    """One project, one hub, one backup root, all in a temp folder."""

    def setUp(self):
        """Fixture project with four problem kinds, registered and approved in a temp hub."""
        self._tmp = tempfile.TemporaryDirectory(prefix="saropa_handover_e2e_")
        base = Path(self._tmp.name)
        self.hub, self.backups, self.project = base / "hub", base / "backups", base / NAME
        self.hub.mkdir()
        (self.project / "lib").mkdir(parents=True)
        (self.project / "pubspec.yaml").write_text(f"name: {NAME}\n", encoding="utf-8")
        write_json(self.project / "lib/l10n/app_en.arb", ENGLISH)
        write_json(self.project / FR, FRENCH)
        write_json(self.project / RU, RUSSIAN)
        (self.project / "lib" / "main.dart").write_text(DART, encoding="utf-8")
        # The write gate of ``restore --apply`` (hub.write.approval): registered and allowed, in the temp hub only.
        register.add(self.hub, self.project, NAME)
        register.set_approval(self.hub, NAME, True)

    def tearDown(self):
        """Remove the temp folders."""
        self._tmp.cleanup()

    def run_cli(self, *words: str) -> tuple[int, str, str]:
        """``(exit code, stdout, stderr)`` of one command, in English, against the temp hub."""
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            try:
                code = cli.main(["--ui-locale", "en", "--settings-dir", str(self.hub), *words])
            except SystemExit as exc:  # argparse exits on usage errors
                code = int(exc.code or 0)
        return code, out.getvalue(), err.getvalue()

    def doc(self, *words: str, code: int = 0) -> dict:
        """The ``--json`` document of one command (the exit code is asserted)."""
        got, out, err = self.run_cli(*words, "--json")
        self.assertEqual(got, code, err)
        return json.loads(out)

    def handover(self, action: str, *argv: str, code: int = 0) -> dict:
        """``handover <project> <action>`` by the registered name, as the extension calls it."""
        extra = ["--backup-root", str(self.backups)] if action == "make" else []
        return self.doc("handover", NAME, action, *extra, *argv, code=code)

    def edit(self, file: str, **changes) -> None:
        """Rewrite values of one language file; a value of None deletes the key (an AI edit)."""
        data = json.loads((self.project / file).read_text(encoding="utf-8"))
        for key, value in changes.items():
            if value is None:
                del data[key]
            else:
                data[key] = value
        write_json(self.project / file, data)

    def restore(self, run: str, code: int = 0) -> dict:
        """``restore <project> --run ID --apply --json``, with the argument form the extension sends."""
        return self.doc("restore", NAME, f"--run={run}", "--apply", "--backup-root", str(self.backups), code=code)

    def test_full_flow(self):
        """Plan, make, AI edit, check, hand edit, check, then Undo on a second file."""
        # --- plan: four groups, two languages, shape as in the contract.
        plan = self.handover("plan")
        self.assertEqual(plan["schema"], "handover-plan.v1")
        groups = {(b["group"], b["locale"]) for b in plan["briefs"]}
        self.assertEqual({("brand_names", "fr"), ("placeholders", "fr"), ("untranslated", "fr"),
                          ("wrong_script", "ru")} - groups, set())

        # --- make: one backup run per brief, the backup made before the brief returned.
        original_fr = (self.project / FR).read_bytes()
        original_ru = (self.project / RU).read_bytes()
        made = self.handover("make")
        self.assertEqual(made["schema"], "handover-make.v1")
        briefs = {(b["group"], b["locale"]): b for b in made["briefs"]}
        self.assertEqual(len({b["backup_run"] for b in made["briefs"]}), len(made["briefs"]))
        self.assertEqual((self.project / FR).read_bytes(), original_fr)
        brand, holders = briefs[("brand_names", "fr")], briefs[("placeholders", "fr")]
        left, script = briefs[("untranslated", "fr")], briefs[("wrong_script", "ru")]

        # --- AI edit round one: fix the brand, break the placeholder, leave "wait", delete the unlisted "bye".
        self.edit(FR, brandLine="Saropa Lints est prêt", hello="Bonjour {name} {extra} {more} merci", bye=None)
        good = self.handover("check", "--brief", brand["id"])
        self.assertEqual((good["schema"], good["verdict"]), ("handover-result.v1", "all_fixed"))
        self.assertEqual(good["counts"], {"total": 1, "fixed": 1, "still_open": 0, "other_problem": 0,
                                          "untouched": 0, "key_removed": 0})
        self.assertTrue(good["undo"]["available"])
        # The deleted unlisted key warns, and its fix (undo) is an offered action.
        warn_ids = {w["id"] for w in good["warnings"]}
        self.assertIn("other_keys_changed", warn_ids)
        self.assertIn("key_removed", warn_ids)
        offered = {a["id"] for a in good["next_actions"]}
        for warning in good["warnings"]:
            self.assertIn(warning["fix"], offered, warning)
        broken = self.handover("check", "--brief", holders["id"])
        self.assertEqual(broken["verdict"], "some_open")
        self.assertIn(broken["items"][0]["state"], {"still_open", "other_problem"})
        self.assertIn("followup_brief", [a["id"] for a in broken["next_actions"]])
        untouched = self.handover("check", "--brief", left["id"])
        self.assertEqual((untouched["verdict"], untouched["counts"]["untouched"]), ("nothing_changed", 1))
        # The listed file did change (other briefs share it), so this brief arms Undo too: contract says "a listed file changed".
        self.assertTrue(untouched["files"][0]["changed"])
        self.assertTrue(untouched["undo"]["available"])

        # --- A second hand edit after the first check withholds Undo and restore refuses without writing.
        self.edit(FR, wait="Veuillez patienter")
        after_hand = (self.project / FR).read_bytes()
        second = self.handover("check", "--brief", brand["id"])
        self.assertFalse(second["undo"]["available"])
        self.assertIn("edited_after_check", [w["id"] for w in second["warnings"]])
        refused = self.restore(brand["backup_run"], code=1)
        self.assertEqual((refused["kind"], refused["refused_reason"], refused["restored"]), ("files", "changed", 0))
        self.assertEqual((self.project / FR).read_bytes(), after_hand)

        # --- Stale: the English of a listed key changes; the warning offers a follow-up brief while texts are open.
        write_json(self.project / "lib/l10n/app_en.arb", {**ENGLISH, "hello": ENGLISH["hello"] + " now"})
        stale = self.handover("check", "--brief", holders["id"])
        stale_warn = [w for w in stale["warnings"] if w["id"] == "stale"]
        self.assertEqual([w["fix"] for w in stale_warn], ["followup_brief"])
        write_json(self.project / "lib/l10n/app_en.arb", ENGLISH)

        # --- Undo on the Russian file: fix, check, restore --apply, check says undone.
        self.edit(RU, open="Открыть файл")
        fixed = self.handover("check", "--brief", script["id"])
        self.assertEqual(fixed["verdict"], "all_fixed")
        self.assertTrue(fixed["undo"]["available"])
        self.assertEqual(fixed["undo"]["command"], f"restore {NAME} --run {script['backup_run']} --apply")
        undone = self.restore(script["backup_run"])
        # The exact shape of a whole-file restore apply (restore.v1, kind "files").
        self.assertEqual(undone["schema"], "restore.v1")
        self.assertEqual((undone["kind"], undone["restored"], undone["refused_reason"], undone["changed"]),
                         ("files", 1, None, []))
        self.assertEqual(undone["files"], [RU])
        self.assertTrue(undone["summary"])
        self.assertEqual((self.project / RU).read_bytes(), original_ru)
        after = self.handover("check", "--brief", script["id"])
        self.assertEqual((after["verdict"], after["undo"]["undone"], after["undo"]["available"]),
                         ("undone", True, False))
        self.assertNotIn("undo", [a["id"] for a in after["next_actions"]])

    def test_follow_up_chain_round_two_edit_then_hand_edit(self):
        """Follow-up chain through the CLI: the offered Undo is the first run and restore accepts it; a hand edit withholds it.

        Bug: after a round-two AI edit the result offered a button that ``restore`` refused as "changed".
        """
        original = (self.project / RU).read_bytes()
        first = self.handover("make", "--group", "wrong_script")["briefs"][0]
        # Round one: a still-wrong edit (Latin again), checked so the first run's Undo is armed.
        self.edit(RU, open="Otkryt dokument")
        self.assertTrue(self.handover("check", "--brief", first["id"])["undo"]["available"])
        follow = self.handover("make", "--from-brief", first["id"])["briefs"][0]
        self.assertNotEqual(follow["backup_run"], first["backup_run"])
        # Round two by the AI tool, then the chain check.
        self.edit(RU, open="Открыть файл")
        checked = self.handover("check", "--brief", follow["id"])
        self.assertEqual(checked["verdict"], "all_fixed")
        self.assertTrue(checked["undo"]["available"])
        self.assertEqual(checked["undo"]["command"], f"restore {NAME} --run {first['backup_run']} --apply")
        # A hand edit afterwards: Undo is withheld and restore refuses, so the edit is never overwritten.
        self.edit(RU, bye="Пока")
        edited = (self.project / RU).read_bytes()
        withheld = self.handover("check", "--brief", follow["id"])
        self.assertFalse(withheld["undo"]["available"])
        self.assertIn("edited_after_check", [w["id"] for w in withheld["warnings"]])
        refused = self.restore(first["backup_run"], code=1)
        self.assertEqual((refused["refused_reason"], refused["restored"]), ("changed", 0))
        self.assertEqual((self.project / RU).read_bytes(), edited)
        # Take the hand edit back by hand: the chain's Undo is offered again and restore accepts it.
        self.edit(RU, bye="До свидания")
        again = self.handover("check", "--brief", follow["id"])
        self.assertTrue(again["undo"]["available"])
        done = self.restore(first["backup_run"])
        self.assertEqual((done["kind"], done["refused_reason"]), ("files", None))
        self.assertEqual((self.project / RU).read_bytes(), original)
        # One restored file is a singular sentence ("1 file is back"), not "1 files are back".
        self.assertEqual(len(done["files"]), 1)
        self.assertIn("1 file is back", done["summary"])

    def test_remade_brief_of_an_unchecked_first_brief_listed_and_undone(self):
        """Re-make against a never-checked first run: ``list`` names the first run and the re-made check's Undo restores it."""
        original = (self.project / RU).read_bytes()
        first = self.handover("make", "--group", "wrong_script")["briefs"][0]
        self.edit(RU, open="Otkryt dokument")
        again = self.handover("make", "--root-run", first["backup_run"], "--group", "wrong_script")["briefs"][0]
        listed = {r["id"]: r for r in self.handover("list")["briefs"]}
        self.assertEqual(listed[again["id"]]["root_run"], first["backup_run"])
        self.edit(RU, open="Открыть файл")
        checked = self.handover("check", "--brief", again["id"])
        self.assertTrue(checked["undo"]["available"])
        self.assertEqual(checked["undo"]["run_id"], listed[again["id"]]["root_run"])
        self.restore(first["backup_run"])
        self.assertEqual((self.project / RU).read_bytes(), original)

    def test_make_combined_writes_one_file_with_every_brief(self):
        """``--combined`` (the screen's Fix All): one Markdown file holds each brief; list shows only the briefs."""
        made = self.handover("make", "--combined")
        text = Path(made["combined"]).read_text(encoding="utf-8")
        for brief in made["briefs"]:
            self.assertIn(brief["markdown"].rstrip(), text)
        self.assertEqual(len(self.handover("list")["briefs"]), len(made["briefs"]))
        # Without the flag no combined file is named.
        self.assertNotIn("combined", self.handover("make", "--group", "wrong_script"))

    def test_undo_refused_for_unapproved_project_writes_nothing(self):
        """The write gate: an unapproved project is never restored, even with a recorded brief run."""
        made = self.handover("make", "--group", "wrong_script")
        brief = made["briefs"][0]
        self.edit(RU, open="Открыть файл")
        self.handover("check", "--brief", brief["id"])
        register.set_approval(self.hub, NAME, False)
        edited = (self.project / RU).read_bytes()
        code, _out, err = self.run_cli("restore", NAME, f"--run={brief['backup_run']}", "--apply",
                                       "--backup-root", str(self.backups), "--json")
        self.assertEqual(code, 2)
        self.assertTrue(err.strip())
        self.assertEqual((self.project / RU).read_bytes(), edited)


if __name__ == "__main__":
    unittest.main()
