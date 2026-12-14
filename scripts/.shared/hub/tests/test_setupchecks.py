"""The three setup checks: a resource inside an example or dependency folder, languages on disk the project's
list lacks, and a configured language with no file.

Why: a project's settings pointed the resource ``app`` at an example folder inside a dependency
(``dependency_overrides/arb_translate/example_l10n``) instead of ``lib/l10n``, so the five languages that
exist in ``lib/l10n`` were never in the project. Nothing said so. Each check is a settings note of the project
check with a fix in the same card: ``point-resource`` and ``add-locales`` (both with a backup and Undo through
``projconf change``), and a plain sentence for the language with no file (a translation run creates it).

Synthetic projects in temp folders only; the tool data folder and the backups are temp folders too. No model,
no translation: the project check and the settings changes read file names and write the tool's own copy.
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

from hub import cli  # noqa: E402
from hub.configcheck import notefix  # noqa: E402
from hub.health import setupchecks  # noqa: E402
from hub.l10n import configure, t  # noqa: E402
from hub.project_config import detect  # noqa: E402
from hub.project_config.vendored import vendored_part  # noqa: E402
from hub.settings import paths, register  # noqa: E402

ENGLISH = {"@@locale": "en", "title": "Title", "save": "Save"}
EXAMPLE = "dependency_overrides/arb_translate/example_l10n"


def _write(path: Path, data: dict) -> None:
    """One ARB file, parents created."""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


def _tree(root: Path) -> dict[str, bytes]:
    """Every file under *root* with its bytes, to prove what was (not) written."""
    return {p.relative_to(root).as_posix(): p.read_bytes() for p in sorted(root.rglob("*")) if p.is_file()}


class _Case(unittest.TestCase):
    """The contacts case in a temp folder: ``lib/l10n`` holds de, nb, sv; the example folder holds only de."""

    @classmethod
    def setUpClass(cls):
        """English messages regardless of the machine's locale."""
        configure(locale="en")

    def setUp(self):
        """The project, a tool data folder with the project's settings copy, and a backup folder."""
        self._tmp = tempfile.TemporaryDirectory(prefix="saropa_setup_test_")
        self.addCleanup(self._tmp.cleanup)
        base = Path(self._tmp.name).resolve()
        self.hub, self.backups = base / "hub", base / "backups"
        self.project = base / "my_app"
        self.hub.mkdir()
        (self.project / "pubspec.yaml").parent.mkdir()
        (self.project / "pubspec.yaml").write_text("name: my_app\n", encoding="utf-8")
        for tag in ("en", "de", "nb", "sv"):
            _write(self.project / "lib/l10n" / f"app_{tag}.arb", {**ENGLISH, "@@locale": tag})
        for tag in ("en", "de"):
            _write(self.project / EXAMPLE / f"app_{tag}.arb", {**ENGLISH, "@@locale": tag})
        self.set_config(["de"], f"{EXAMPLE}/app_en.arb", f"{EXAMPLE}/app_{{file_tag}}.arb")

    def set_config(self, locales: list[str], source: str, pattern: str) -> None:
        """Register the project and write the tool's settings copy (no settings file in the project)."""
        register.add(self.hub, self.project, "my_app", hub_config=True)
        copy = paths.hub_config_file(self.hub, "my_app")
        copy.parent.mkdir(parents=True, exist_ok=True)
        copy.write_text(json.dumps({"schema": "project-config.v1", "name": "my_app", "locales": locales,
                                    "resources": [{"name": "app", "adapter": "arb", "source": source,
                                                   "pattern": pattern}]}), encoding="utf-8")

    def run_cli(self, *argv: str) -> tuple[int, dict | None]:
        """``(exit code, document)`` of one command line, in English, with backups in the temp folder."""
        out = io.StringIO()
        line = ["--ui-locale", "en", "--settings-dir", str(self.hub), *argv]
        if "change" in argv:
            line += ["--backup-root", str(self.backups)]
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(io.StringIO()):
            code = cli.main(line)
        return code, json.loads(out.getvalue()) if out.getvalue() else None

    def change(self, op: str, value: str) -> tuple[int, dict]:
        """One ``projconf change``."""
        code, doc = self.run_cli("projconf", str(self.project), "change", "--op", op, "--value", value, "--json")
        assert doc is not None
        return code, doc

    def notes(self) -> list[dict]:
        """The settings notes of a check with the settings check on."""
        code, doc = self.run_cli("health", str(self.project), "--json", "--doctor")
        self.assertEqual(code, 0, doc)
        return doc["settings_notes"]

    def of(self, rule: str) -> list[dict]:
        """The notes of one setup rule."""
        return [n for n in self.notes() if n["rule_id"] == rule]

    def copy(self) -> dict:
        """The tool's settings copy of the project."""
        return json.loads(paths.hub_config_file(self.hub, "my_app").read_text(encoding="utf-8"))


class VendoredPartTests(unittest.TestCase):
    """Which folders count as not the project's own."""

    def test_folders_are_matched_in_any_case(self):
        """Every named folder matches, whatever its letter case; the first match is returned as written."""
        for path, part in (("dependency_overrides/x/app_en.arb", "dependency_overrides"),
                           ("a/Example/l10n/app_en.arb", "Example"), ("node_modules/p/en.json", "node_modules"),
                           (".dart_tool/x/app_en.arb", ".dart_tool"), ("vendor/x/en.json", "vendor"),
                           ("third_party/x/en.json", "third_party"), ("build/x/app_en.arb", "build"),
                           ("out/x/en.json", "out"), ("dist/x/en.json", "dist"),
                           ("tests/fixtures/app_en.arb", "tests"), ("a\\build\\app_en.arb", "build")):
            self.assertEqual(vendored_part(path), part, path)

    def test_the_project_own_folder_and_file_names_do_not_match(self):
        """``lib/l10n`` is the project's; a file called example.arb is not inside an example folder."""
        for path in ("lib/l10n/app_en.arb", "l10n/example.arb", "package.nls.json", "extension/package.nls.json"):
            self.assertIsNone(vendored_part(path), path)


class VendoredNoteTests(_Case):
    """Check 1: the resource sits in the example folder while lib/l10n holds more languages."""

    def test_the_note_names_the_resource_and_has_its_fix_and_title(self):
        """One high note at the old English file; it has a fix sentence and a plain title (no warning without a fix)."""
        found = self.of(setupchecks.RULE_VENDORED)
        self.assertEqual(len(found), 1)
        note = found[0]
        self.assertEqual((note["severity"], note["evidence"]), ("high", f"{EXAMPLE}/app_en.arb"))
        self.assertIn("app", note["detail"])
        self.assertIn("lib/l10n", note["detail"].replace("\\", "/"))
        self.assertNotEqual(note["fix"], t("health.fix._generic"))
        self.assertIn("Point Resource at", note["fix"])
        self.assertNotEqual(note["title"], setupchecks.RULE_VENDORED)

    def test_best_candidate_is_the_folder_with_the_most_language_files(self):
        """lib/l10n has three languages, the example folder one: lib/l10n wins, never the example folder itself."""
        found = detect.detect(self.project)
        res = {"name": "app", "adapter": "arb", "source": f"{EXAMPLE}/app_en.arb"}
        best = setupchecks.best_candidate(res, found)
        self.assertEqual(best.source, "lib/l10n/app_en.arb")
        self.assertEqual(sorted(best.locales), ["de", "nb", "sv"])

    def test_no_note_without_a_better_set(self):
        """A resource alone in an example folder may be the project's real set: nothing is said, no button-less warning."""
        import shutil  # noqa: PLC0415
        shutil.rmtree(self.project / "lib")
        self.assertEqual(self.of(setupchecks.RULE_VENDORED), [])

    def test_the_example_folder_languages_are_not_offered_meanwhile(self):
        """While the resource is mis-pointed, the languages check stays quiet: its first fix is the folder."""
        self.assertEqual(self.of(setupchecks.RULE_UNLISTED), [])

    def test_the_check_writes_nothing_into_the_project(self):
        """A check only reads; the project tree is byte for byte what it was."""
        before = _tree(self.project)
        self.notes()
        self.assertEqual(_tree(self.project), before)

    def test_a_correct_project_has_no_setup_note(self):
        """The resource at lib/l10n with every language listed and present: all three checks are silent."""
        self.set_config(["de", "nb", "sv"], "lib/l10n/app_en.arb", "lib/l10n/app_{file_tag}.arb")
        rules = {n["rule_id"] for n in self.notes()}
        self.assertEqual(rules & set(setupchecks.RULE_IDS), set())


class PointResourceTests(_Case):
    """The fix of check 1: ``projconf change --op point-resource``, with a backup and Undo."""

    def test_it_points_the_resource_at_the_best_folder_and_keeps_everything_else(self):
        """Source and pattern move; the name, adapter and the project's language list stay."""
        code, doc = self.change("point-resource", "app=lib/l10n/app_en.arb")
        self.assertEqual((code, doc["applied"]), (0, True), doc)
        entry = self.copy()["resources"][0]
        self.assertEqual((entry["name"], entry["adapter"], entry["source"], entry["pattern"]),
                         ("app", "arb", "lib/l10n/app_en.arb", "lib/l10n/app_{file_tag}.arb"))
        self.assertEqual(self.copy()["locales"], ["de"])
        # The vendored note is gone on the next check, and the languages it uncovered are now offered.
        self.assertEqual(self.of(setupchecks.RULE_VENDORED), [])
        self.assertEqual(sorted(n["evidence"] for n in self.of(setupchecks.RULE_UNLISTED)),
                         ["lib/l10n/app_nb.arb", "lib/l10n/app_sv.arb"])

    def test_it_names_a_backup_run_and_undo_puts_the_old_setting_back(self):
        """One click, one backup of the tool's copy; restore of that run brings the old resource back."""
        before = self.copy()
        _code, doc = self.change("point-resource", "app=lib/l10n/app_en.arb")
        self.assertTrue(doc["backup_run"].startswith("projconf-change-"))
        code, out = self.run_cli("restore", "my_app", "--run", doc["backup_run"], "--apply", "--json",
                                 "--backup-root", str(self.backups))
        self.assertEqual((code, out["refused_reason"]), (0, None))
        self.assertEqual(self.copy(), before)

    def test_it_writes_nothing_into_the_project(self):
        """Only the tool's copy of the settings changes."""
        before = _tree(self.project)
        self.change("point-resource", "app=lib/l10n/app_en.arb")
        self.assertEqual(_tree(self.project), before)

    def test_it_refuses_a_target_inside_another_vendored_folder(self):
        """The example folder is not a better place; nothing changes and no backup run is named."""
        before = self.copy()
        code, doc = self.change("point-resource", f"app={EXAMPLE}/app_en.arb")
        self.assertEqual((code, doc["applied"], doc.get("backup_run")), (1, False, None))
        self.assertEqual(self.copy(), before)

    def test_it_refuses_an_unknown_resource_a_missing_equals_and_a_resource_that_is_not_vendored(self):
        """Only a vendored resource of the settings, moved to a detected set, is accepted."""
        for value in ("nope=lib/l10n/app_en.arb", "lib/l10n/app_en.arb", "app=lib/missing/app_en.arb"):
            code, doc = self.change("point-resource", value)
            self.assertEqual((code, doc["applied"]), (1, False), value)
        # Once it points at lib/l10n it is no longer in a vendored folder, so the op refuses a second move.
        self.change("point-resource", "app=lib/l10n/app_en.arb")
        code, doc = self.change("point-resource", f"app={EXAMPLE}/app_en.arb")
        self.assertEqual((code, doc["applied"]), (1, False))


class AddLocalesTests(_Case):
    """Check 2 and its fix: languages on disk the list lacks, added in one click with Undo."""

    def setUp(self):
        """The resource already points at lib/l10n; the list still holds only German."""
        super().setUp()
        self.set_config(["de"], "lib/l10n/app_en.arb", "lib/l10n/app_{file_tag}.arb")

    def test_every_unlisted_language_has_a_note_at_its_file(self):
        """nb and sv are on disk and not listed: one medium note each, at the file, with a fix and title."""
        found = self.of(setupchecks.RULE_UNLISTED)
        self.assertEqual(sorted(n["evidence"] for n in found), ["lib/l10n/app_nb.arb", "lib/l10n/app_sv.arb"])
        for note in found:
            self.assertEqual(note["severity"], "medium")
            self.assertIn("Add to This Project", note["fix"])
        self.assertNotEqual(found[0]["title"], setupchecks.RULE_UNLISTED)

    def test_adding_them_is_one_change_with_a_backup_and_no_translation(self):
        """The list grows by exactly those languages; no file is created or changed in the project."""
        before = _tree(self.project)
        code, doc = self.change("add-locales", "nb\nsv")
        self.assertEqual((code, doc["applied"]), (0, True), doc)
        self.assertEqual(self.copy()["locales"], ["de", "nb", "sv"])
        self.assertTrue(doc["backup_run"].startswith("projconf-change-"))
        self.assertEqual(_tree(self.project), before)
        self.assertEqual(self.of(setupchecks.RULE_UNLISTED), [])

    def test_undo_takes_the_languages_out_again(self):
        """Restore of the named run puts the old list back."""
        _code, doc = self.change("add-locales", "nb\nsv")
        code, out = self.run_cli("restore", "my_app", "--run", doc["backup_run"], "--apply", "--json",
                                 "--backup-root", str(self.backups))
        self.assertEqual((code, out["refused_reason"]), (0, None))
        self.assertEqual(self.copy()["locales"], ["de"])

    def test_one_unknown_tag_refuses_the_whole_list(self):
        """All or nothing: nothing is added and no backup run is named."""
        code, doc = self.change("add-locales", "nb\nnot-a-language")
        self.assertEqual((code, doc["applied"], doc.get("backup_run")), (1, False, None))
        self.assertEqual(self.copy()["locales"], ["de"])

    def test_an_empty_list_is_refused(self):
        """Nothing to add is a mistake, never a silent success."""
        code, doc = self.change("add-locales", "\n \n")
        self.assertEqual((code, doc["applied"]), (1, False))


class MissingFileTests(_Case):
    """Check 3: a configured language with no file says so, and says that translating creates it."""

    def setUp(self):
        """The right folder, French configured but not on disk."""
        super().setUp()
        self.set_config(["de", "nb", "sv", "fr"], "lib/l10n/app_en.arb", "lib/l10n/app_{file_tag}.arb")

    def test_the_language_without_a_file_has_a_note_and_a_plain_sentence(self):
        """One note at the file a run would create; the fix is a sentence (no hub action creates one file)."""
        found = self.of(setupchecks.RULE_NO_FILE)
        self.assertEqual([n["evidence"] for n in found], ["lib/l10n/app_fr.arb"])
        self.assertIn("fr", found[0]["detail"])
        self.assertIn("a run creates its file", found[0]["fix"])
        self.assertNotIn("Click", found[0]["fix"])
        self.assertNotEqual(found[0]["title"], setupchecks.RULE_NO_FILE)

    def test_listed_languages_with_files_are_not_reported(self):
        """de, nb and sv have files: only French is named."""
        self.assertEqual(len(self.of(setupchecks.RULE_NO_FILE)), 1)

    def test_a_language_spelled_differently_on_disk_is_not_missing(self):
        """pt-BR written as app_pt_BR.arb is found through the settings' file spelling."""
        _write(self.project / "lib/l10n/app_pt_BR.arb", {**ENGLISH, "@@locale": "pt_BR"})
        self.change("add-locales", "pt-BR")
        self.assertEqual([n["evidence"] for n in self.of(setupchecks.RULE_NO_FILE)], ["lib/l10n/app_fr.arb"])


class IssueFixTests(_Case):
    """The Problems issue carries the fix the button runs, worked out from the files as they are now."""

    def issues(self) -> list[dict]:
        """The open issues after a check with the settings check on."""
        # The check with the settings check on updates the issue list on its own (as the extension runs it).
        self.run_cli("health", str(self.project), "--json", "--doctor")
        code, doc = self.run_cli("issues", "list", str(self.project), "--json")
        self.assertEqual(code, 0, doc)
        return doc["issues"]

    def test_the_vendored_issue_names_its_button_and_change(self):
        """The issue offers Point Resource at the folder, with the op and value the click runs."""
        issue = next(i for i in self.issues() if i["rule"] == setupchecks.RULE_VENDORED)
        self.assertEqual(issue["setup_fix"], {"op": "point-resource", "value": "app=lib/l10n/app_en.arb",
                                              "label": "Point Resource at lib/l10n"})
        self.assertIn("Click the button", issue["fix"])
        self.assertEqual(issue["fix_choices"], [])

    def test_the_unlisted_issue_names_the_languages_in_its_button(self):
        """After the folder is fixed, the button reads Add Norwegian Bokmal, Swedish to This Project (names, not codes)."""
        self.change("point-resource", "app=lib/l10n/app_en.arb")
        issue = next(i for i in self.issues() if i["rule"] == setupchecks.RULE_UNLISTED)
        self.assertEqual((issue["setup_fix"]["op"], issue["setup_fix"]["value"]), ("add-locales", "nb\nsv"))
        self.assertTrue(issue["setup_fix"]["label"].startswith("Add "))
        self.assertTrue(issue["setup_fix"]["label"].endswith(" to This Project"))
        self.assertIn("Swedish", issue["setup_fix"]["label"])

    def test_more_than_three_languages_say_the_count(self):
        """A long list would not fit a button: it reads Add 5 Languages to This Project."""
        for tag in ("bg", "el", "fi"):
            _write(self.project / "lib/l10n" / f"app_{tag}.arb", {**ENGLISH, "@@locale": tag})
        self.change("point-resource", "app=lib/l10n/app_en.arb")
        issue = next(i for i in self.issues() if i["rule"] == setupchecks.RULE_UNLISTED)
        self.assertEqual(issue["setup_fix"]["label"], "Add 5 Languages to This Project")

    def test_the_missing_file_issue_has_no_button(self):
        """No hub action creates one language file: the card is a sentence, setup_fix is null."""
        self.set_config(["de", "fr"], "lib/l10n/app_en.arb", "lib/l10n/app_{file_tag}.arb")
        issue = next(i for i in self.issues() if i["rule"] == setupchecks.RULE_NO_FILE)
        self.assertIsNone(issue["setup_fix"])
        self.assertIn("a run creates its file", issue["fix"])

    def test_an_issue_of_another_rule_has_no_setup_fix(self):
        """The field is null for every other issue."""
        for issue in self.issues():
            if issue["rule"] not in setupchecks.RULE_IDS:
                self.assertIsNone(issue["setup_fix"])


class WordsTests(unittest.TestCase):
    """Every rule has its own fix, title and issue words, free of the banned screen words."""

    @classmethod
    def setUpClass(cls):
        """English messages."""
        configure(locale="en")

    def test_every_rule_has_a_fix_and_a_title(self):
        """No generic fallback and no raw key for any of the three rules."""
        for rule in setupchecks.RULE_IDS:
            self.assertNotEqual(notefix.fix_for(rule), t("health.fix._generic"), rule)
            self.assertNotEqual(notefix.title_for(rule, {}), rule)
            self.assertNotIn("health.", notefix.title_for(rule, {}))

    def test_the_screen_sentences_use_no_banned_word(self):
        """Style guide 3.3: no catalog, locale, registry or hub on a screen (the button label names Resource by owner ruling)."""
        banned = ("catalog", "locale", "registry", "hub", "audit", "finding")
        texts = [notefix.fix_for(r) for r in setupchecks.RULE_IDS] + [notefix.title_for(r, {}) for r in setupchecks.RULE_IDS]
        texts += [t(f"issues.fix.{r}") for r in setupchecks.RULE_IDS[:2]] + [t(f"issues.about.{r}") for r in setupchecks.RULE_IDS[:2]]
        for text in texts:
            for word in banned:
                self.assertNotIn(word, text.lower(), text)

    def test_every_sentence_is_at_most_thirty_words(self):
        """Short sentences: each fix is two or three of at most twenty words."""
        for rule in setupchecks.RULE_IDS:
            for sentence in notefix.fix_for(rule).replace("? ", ". ").split(". "):
                self.assertLessEqual(len(sentence.split()), 20, sentence)


if __name__ == "__main__":
    unittest.main()
