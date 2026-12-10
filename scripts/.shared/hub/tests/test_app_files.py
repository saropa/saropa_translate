"""``after_run <folder> app-files``: the app's own copies of the translation files (owner report, contacts).

Why: Repair and translation runs write the translation files (contacts: ``lib/l10n``), while the app ships other
files (contacts: ``assets/l10n``) that a project step merges from them. 125 repair fixes never reached the app and
the tool could not say so. These tests pin what the tool now knows by itself: which folder is the app's copy
(found without anyone writing it down, a pick when several look alike), and, by content, which texts of each
language the copy does not hold. Every project here is a temporary fixture; nothing runs a step or a model.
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
import hashlib  # noqa: E402
import io  # noqa: E402
import json  # noqa: E402
import os  # noqa: E402
import tempfile  # noqa: E402
import unittest  # noqa: E402
from unittest import mock  # noqa: E402

from hub import cli, project_config  # noqa: E402
from hub.after_run import app_files  # noqa: E402

SETTINGS = ".saropa-translate/config.yaml"
ENGLISH = {"@@locale": "en", "hello": "Hello", "bye": "Goodbye", "thanks": "Thanks",
           "@hello": {"description": "greeting"}}


def _arb(locale: str, values: dict) -> str:
    """An ARB file's text for *locale* with *values*."""
    return json.dumps({"@@locale": locale, **values}, ensure_ascii=False, indent=2)


class _Base(unittest.TestCase):
    """A temporary project with lib/l10n (translation files) and a tool data folder."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="saropa app files ", ignore_cleanup_errors=True)
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name).resolve()
        self.hub = self.tmp / "data"
        self.folder = self.tmp / "project"
        self.write("lib/l10n/app_en.arb", json.dumps(ENGLISH))
        self.write("lib/l10n/app_de.arb", _arb("de", {"hello": "Hallo", "bye": "Tschuss", "thanks": "Danke"}))
        self.write("lib/l10n/app_fr.arb", _arb("fr", {"hello": "Bonjour", "bye": "Au revoir"}))
        self.settings()
        # The click signal of the shell running the tests must not leak in: these commands need none.
        env = mock.patch.dict(os.environ, {}, clear=False)
        env.start()
        self.addCleanup(env.stop)

    def write(self, rel: str, text: str) -> None:
        """Write one project file (folders made as needed)."""
        path = self.folder / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")

    def settings(self, extra: list | None = None) -> None:
        """The project's settings: the lib/l10n set, plus *extra* resources."""
        resources = [{"name": "app", "adapter": "arb", "source": "lib/l10n/app_en.arb",
                      "pattern": "lib/l10n/app_{file_tag}.arb"}, *(extra or [])]
        self.write(SETTINGS, json.dumps({"schema": project_config.SCHEMA, "name": "fixture", "locales": ["de", "fr"],
                                         "resources": resources}))

    def cli(self, *argv: str) -> tuple[int, dict]:
        """Run ``after_run <folder> argv --json``; the exit code and the document."""
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = cli.main(["--settings-dir", str(self.hub), "after_run", str(self.folder), *argv, "--json"])
        return code, json.loads(out.getvalue())

    def digest(self) -> str:
        """One hash over every project file, to prove a command wrote nothing there."""
        h = hashlib.sha256()
        for path in sorted(self.folder.rglob("*")):
            if path.is_file():
                h.update(str(path.relative_to(self.folder)).encode())
                h.update(path.read_bytes())
        return h.hexdigest()


class DetectionTests(_Base):
    """Which folder is the app's copy, decided by the tool itself."""

    def test_one_copy_is_found_and_kept(self):
        """A folder with the same file names and mostly the same values is the copy; it is kept, not guessed again."""
        self.write("assets/l10n/app_de.arb", _arb("de", {"hello": "Hallo", "bye": "Tschuss"}))
        before = self.digest()
        code, doc = self.cli("app-files")
        self.assertEqual(code, 0)
        self.assertEqual(doc["schema"], "app-files.v1")
        [link] = doc["links"]
        self.assertEqual((link["resource"], link["app"], link["how"]), ("app", "assets/l10n/app_{file_tag}.arb", "found"))
        self.assertEqual(app_files.kept_links(self.hub, self.folder)["app"]["pattern"], "assets/l10n/app_{file_tag}.arb")
        # A check writes nothing into the project (UI guide 7.10).
        self.assertEqual(self.digest(), before)
        # The second read uses the kept link: no folder walk.
        with mock.patch.object(app_files, "candidates", side_effect=AssertionError("walked again")):
            self.assertEqual(self.cli("app-files")[1]["links"][0]["how"], "found")

    def test_lookalike_names_with_other_values_are_not_a_copy(self):
        """Same file names but other values (another app's texts) is not the app's copy."""
        self.write("other/l10n/app_de.arb", _arb("de", {"hello": "Servus", "bye": "Pfiat di", "thanks": "Merci"}))
        self.assertEqual(self.cli("app-files")[1]["links"], [])

    def test_tool_written_sets_and_temp_folders_are_never_a_copy(self):
        """A folder the tool writes itself, and a tmp snapshot (contacts' tmp/l10n_pre_run), are not offered."""
        self.write("ext/l10n/app_de.arb", _arb("de", {"hello": "Hallo"}))
        self.write("ext/l10n/app_en.arb", json.dumps(ENGLISH))
        self.settings([{"name": "ext", "adapter": "arb", "source": "ext/l10n/app_en.arb",
                        "pattern": "ext/l10n/app_{file_tag}.arb"}])
        self.write("tmp/l10n_pre_run/assets/l10n/app_de.arb", _arb("de", {"hello": "Hallo"}))
        self.assertEqual(self.cli("app-files")[1]["links"], [])

    def test_several_copies_use_the_best_until_picked(self):
        """Two candidates: the closer one is the default, nothing is kept, and the pick is kept as chosen."""
        self.write("assets/l10n/app_de.arb", _arb("de", {"hello": "Hallo", "bye": "Tschuss"}))
        self.write("web/l10n/app_de.arb", _arb("de", {"hello": "Hallo", "bye": "Ciao"}))
        _, doc = self.cli("app-files")
        [link] = doc["links"]
        self.assertEqual(link["how"], "default")
        self.assertEqual(link["app"], "assets/l10n/app_{file_tag}.arb")
        self.assertEqual(link["options"], ["assets/l10n/app_{file_tag}.arb", "web/l10n/app_{file_tag}.arb"])
        self.assertEqual(app_files.kept_links(self.hub, self.folder), {})
        code, doc = self.cli("app-files-link", "app", "web/l10n/app_{file_tag}.arb")
        self.assertEqual(code, 0)
        self.assertEqual((doc["links"][0]["app"], doc["links"][0]["how"]), ("web/l10n/app_{file_tag}.arb", "chosen"))
        # None: the app has no copy, so nothing is pending; auto finds it again.
        _, doc = self.cli("app-files-link", "app", "none")
        self.assertEqual((doc["links"][0]["app"], doc["pending"]), (None, 0))
        _, doc = self.cli("app-files-link", "app", "auto")
        self.assertEqual(doc["links"][0]["how"], "default")

    def test_bad_picks_are_refused_with_their_fix(self):
        """An unknown set, a path outside the project and a pattern without the tag are each refused."""
        code, doc = self.cli("app-files-link", "nope", "assets/l10n/app_{file_tag}.arb")
        self.assertEqual(code, 1)
        self.assertIn("nope", doc["refused"][0]["reason"])
        for bad in ("../elsewhere/app_{file_tag}.arb", "C:/x/app_{file_tag}.arb", "assets/l10n/app_de.arb",
                    "missing/app_{file_tag}.arb"):
            code, doc = self.cli("app-files-link", "app", bad)
            self.assertEqual(code, 1, bad)
            self.assertIn("{file_tag}", doc["refused"][0]["reason"])
        self.assertEqual(app_files.kept_links(self.hub, self.folder), {})

    def test_the_translation_folder_is_refused_as_the_apps_copy(self):
        """Picking the translation files themselves would turn the warning off; the refusal says what to pick."""
        for own in ("lib/l10n/app_{file_tag}.arb", "./LIB/l10n/app_{file_tag}.arb"):
            if own.startswith("./LIB") and not (self.folder / "LIB").is_dir():
                # A case-sensitive file system has no such folder; the plain spelling is already covered.
                continue
            code, doc = self.cli("app-files-link", "app", own)
            self.assertEqual(code, 1, own)
            self.assertEqual(doc["refused"][0]["reason_key"], "after_run.refused.own_folder")
            self.assertIn("app's own copy", doc["refused"][0]["reason"])
        self.assertEqual(app_files.kept_links(self.hub, self.folder), {})


class ComparisonTests(_Base):
    """Which texts have not reached the app's copy, by content."""

    def test_counts_changed_missing_and_absent_files(self):
        """A changed value and a text the copy lacks count; a language with no app file counts every text."""
        self.write("assets/l10n/app_de.arb", _arb("de", {"hello": "Hallo", "bye": "Tschüss alt",
                                                         # The app's own extra text is the app's: never counted.
                                                         "appOnly": "Nur hier"}))
        _, doc = self.cli("app-files")
        [link] = doc["links"]
        by = {g["locale"]: g for g in link["languages"]}
        # German: "bye" differs, "thanks" is missing from the copy.
        self.assertEqual(by["de"]["pending"], 2)
        self.assertEqual({t["key"] for t in by["de"]["texts"]}, {"bye", "thanks"})
        bye = next(t for t in by["de"]["texts"] if t["key"] == "bye")
        self.assertEqual((bye["english"], bye["translation"], bye["app"]), ("Goodbye", "Tschuss", "Tschüss alt"))
        # French has no app file at all: both translated texts are pending.
        self.assertTrue(by["fr"]["app_missing"])
        self.assertEqual(by["fr"]["pending"], 2)
        self.assertEqual(doc["pending"], 4)

    def test_update_clears_by_content_not_by_time(self):
        """Copying the values over clears the count; a later change to the translation file raises it again."""
        self.write("assets/l10n/app_de.arb", _arb("de", {"hello": "Hallo", "bye": "Tschuss", "thanks": "Danke"}))
        self.write("assets/l10n/app_fr.arb", _arb("fr", {"hello": "Bonjour", "bye": "Au revoir"}))
        self.assertEqual(self.cli("app-files")[1]["pending"], 0)
        # A repair (or a resumed translation run) writes a text later: counted at once, whatever any step's time.
        self.write("lib/l10n/app_de.arb", _arb("de", {"hello": "Hallo!", "bye": "Tschuss", "thanks": "Danke"}))
        _, doc = self.cli("app-files")
        self.assertEqual(doc["pending"], 1)
        self.assertEqual(doc["links"][0]["languages"][0]["texts"][0]["key"], "hello")

    def test_unchanged_files_reuse_the_last_result(self):
        """A check after a check reads no language file again; a changed file is read again."""
        self.write("assets/l10n/app_de.arb", _arb("de", {"hello": "Hallo"}))
        # German lacks two texts, French has no app file (two texts).
        self.assertEqual(self.cli("app-files")[1]["pending"], 4)
        with mock.patch.object(app_files, "_compare_one", side_effect=AssertionError("read again")):
            self.assertEqual(self.cli("app-files")[1]["pending"], 4)
        self.write("assets/l10n/app_de.arb", _arb("de", {"hello": "Hallo", "bye": "Tschuss", "thanks": "Danke"}))
        self.assertEqual(self.cli("app-files")[1]["pending"], 2)

    def test_an_unreadable_language_file_is_named(self):
        """The language says which file cannot be read (here the app's), so the screen can open it."""
        self.write("assets/l10n/app_de.arb", _arb("de", {"hello": "Hallo", "bye": "Tschuss", "thanks": "Danke"}))
        self.cli("app-files")
        self.write("assets/l10n/app_fr.arb", "{ not json")
        # Twice: the second answer comes from the cache and must name the file too.
        for _ in range(2):
            _, doc = self.cli("app-files")
            fr = next(g for g in doc["links"][0]["languages"] if g["locale"] == "fr")
            self.assertTrue(fr["unreadable"])
            self.assertEqual(fr["file"], "assets/l10n/app_fr.arb")

    def test_an_adapter_failure_is_reported_on_its_set_not_raised(self):
        """An unreadable English file, or settings the adapter refuses, is that set's error; the command answers."""
        self.write("assets/l10n/app_de.arb", _arb("de", {"hello": "Hallo", "bye": "Tschuss"}))
        self.cli("app-files")
        self.write("lib/l10n/app_en.arb", "{ not json")
        code, doc = self.cli("app-files")
        self.assertEqual(code, 0)
        [link] = doc["links"]
        self.assertEqual(link["error"]["file"], "lib/l10n/app_en.arb")
        self.assertEqual((link["pending"], link["languages"]), (0, []))
        # The same when finding the set's files fails (the first thing the comparison asks the adapter).
        with mock.patch.object(app_files, "_source_ref", side_effect=app_files.base.AdapterConfigError("bad")):
            code, doc = self.cli("app-files")
        self.assertEqual((code, doc["links"][0]["error"]["detail"]), (0, "bad"))

    def test_long_lists_are_cut_with_a_count(self):
        """At most 20 texts per language are listed; the rest is a count, never a raw dump."""
        many = {f"k{i}": f"Text {i}" for i in range(30)}
        self.write("lib/l10n/app_en.arb", json.dumps({"@@locale": "en", **many}))
        self.write("lib/l10n/app_de.arb", _arb("de", {k: v + " de" for k, v in many.items()}))
        self.write("assets/l10n/app_de.arb", _arb("de", {k: v + " de" for k, v in list(many.items())[:5]}))
        _, doc = self.cli("app-files")
        de = next(g for g in doc["links"][0]["languages"] if g["locale"] == "de")
        self.assertEqual((de["pending"], len(de["texts"]), de["more"]), (25, 20, 5))


if __name__ == "__main__":
    unittest.main()
