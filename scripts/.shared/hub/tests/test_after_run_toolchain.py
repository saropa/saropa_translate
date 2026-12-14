"""Dart and Flutter discovery for after-run steps, and the Dart and bundle presets (survey gaps 4 and 12).

Only temp folders and stand-in program lookups: no step is started, no Flutter or Dart is run.
"""
from __future__ import annotations

import os
import stat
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

from hub import project_config  # noqa: E402
from hub.after_run import presets, runner, steps, toolchain  # noqa: E402


def _step(**fields):
    """One parsed after-run step (the settings schema validates it, as for a real project)."""
    doc = {"schema": project_config.SCHEMA, "name": "fixture", "locales": ["de"],
           "resources": [{"name": "app", "adapter": "arb", "source": "lib/l10n/app_en.arb",
                          "pattern": "lib/l10n/app_{file_tag}.arb"}],
           "after_run": [{"name": "S", **fields}]}
    return project_config.parse(doc, "fixture").after_run[0]


def _fake_program(folder: Path, name: str) -> Path:
    """An empty program file the PATH lookup accepts on this OS (``.bat`` on Windows, an executable file elsewhere)."""
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / (name + (".bat" if os.name == "nt" else ""))
    path.write_text("", encoding="utf-8")
    path.chmod(path.stat().st_mode | stat.S_IXUSR)
    return path


class NeededToolTests(unittest.TestCase):
    """Which program a command step starts with."""

    def test_command_text_and_list(self):
        """The first word decides, with a path, an extension or a PowerShell call operator in front."""
        for command, tool in (("flutter gen-l10n", "flutter"), ("dart format .", "dart"),
                              ("& 'C:\\sdk\\bin\\flutter.bat' gen-l10n", "flutter"),
                              (["dart", "pub", "get"], "dart"), ("python x.py", None), ("echo flutter", None)):
            self.assertEqual(toolchain.needed_tool(_step(command=command)), tool, command)

    def test_project_script_needs_nothing_here(self):
        """A project script is run by Python; what it starts is its own business."""
        self.assertIsNone(toolchain.needed_tool(_step(script="scripts/l10n/regen_l10n.py")))


class LocateTests(unittest.TestCase):
    """Finding the program on the PATH and in the places an SDK is named or unpacked."""

    def setUp(self):
        """A temp home."""
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.home = Path(self._tmp.name).resolve()

    def test_path_wins(self):
        """A program on the PATH is used as is."""
        found = toolchain.locate("flutter", {}, self.home, which=lambda _name: "/x/flutter")
        self.assertEqual(found, Path("/x/flutter"))

    def test_flutter_root_variable(self):
        """FLUTTER_ROOT names an SDK that is not on the PATH; its bin folder is where the program is."""
        program = _fake_program(self.home / "sdk" / "bin", "flutter")
        found = toolchain.locate("flutter", {"FLUTTER_ROOT": str(self.home / "sdk")}, self.home, which=lambda _n: None)
        self.assertEqual(found.resolve(), program.resolve())

    def test_dart_inside_flutter_cache(self):
        """Dart is found in the SDK Flutter carries, so a Flutter-only PC still runs dart steps."""
        program = _fake_program(self.home / "flutter" / "bin" / "cache" / "dart-sdk" / "bin", "dart")
        found = toolchain.locate("dart", {}, self.home, which=lambda _n: None)
        self.assertEqual(found.resolve(), program.resolve())

    def test_not_found(self):
        """Nothing anywhere: None, and the step's words name the program and what to do."""
        self.assertIsNone(toolchain.locate("flutter", {}, self.home, which=lambda _n: None))


class RunnerTests(unittest.TestCase):
    """The runner checks first and puts a found SDK on the step's PATH."""

    def setUp(self):
        """A project folder and hub folder."""
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.folder = Path(self._tmp.name).resolve()
        self.project = steps.Project(self.folder, "fixture", (), None, False, False)

    def test_missing_flutter_does_not_start_and_says_what_to_do(self):
        """No Flutter: the step is not started, and the words give the fix in plain sentences (no path, no code)."""
        step = _step(command="flutter gen-l10n")
        with mock.patch.object(toolchain, "locate", return_value=None):
            argv, _cwd, words = runner.plan(self.folder, self.project, step)
        self.assertIsNone(argv)
        self.assertIn("Flutter was not found", words)
        self.assertIn("restart VS Code", words)

    def test_missing_dart_has_its_own_words(self):
        """A dart step names Dart, not Flutter."""
        with mock.patch.object(toolchain, "locate", return_value=None):
            _argv, _cwd, words = runner.plan(self.folder, self.project, _step(command="dart format ."))
        self.assertIn("Dart was not found", words)

    def test_found_tool_starts_and_other_commands_are_not_asked(self):
        """A found program (or a command that needs neither) plans normally."""
        with mock.patch.object(toolchain, "locate", return_value=Path("/x/flutter")):
            argv, _cwd, words = runner.plan(self.folder, self.project, _step(command="flutter gen-l10n"))
        self.assertIsNone(words)
        self.assertIsNotNone(argv)
        with mock.patch.object(toolchain, "locate", side_effect=AssertionError("asked")):
            argv, _cwd, words = runner.plan(self.folder, self.project, _step(command="echo hi"))
        self.assertIsNone(words)

    def test_sdk_off_the_path_is_put_first_on_the_steps_path(self):
        """The folder found by FLUTTER_ROOT leads the PATH the step gets; the owner's go-ahead is still not passed on."""
        program = _fake_program(self.folder / "sdk" / "bin", "flutter")
        env = {"PATH": "/usr/bin", "FLUTTER_ROOT": str(self.folder / "sdk"), "SAROPA_TRANSLATE_OWNER_GO": "run-it"}
        with mock.patch.object(toolchain.shutil, "which", side_effect=lambda name, path=None: (
                str(program) if path and Path(path) == program.parent else None)):
            child = runner._step_env(_step(command="flutter gen-l10n"), env)
        self.assertTrue(child["PATH"].startswith(str(program.parent) + os.pathsep))
        self.assertNotIn("SAROPA_TRANSLATE_OWNER_GO", child)

    def test_path_untouched_when_the_path_already_finds_it(self):
        """No extra folder when the PATH has the program."""
        with mock.patch.object(toolchain.shutil, "which", return_value="/usr/bin/flutter"):
            child = runner._step_env(_step(command="flutter gen-l10n"), {"PATH": "/usr/bin"})
        self.assertEqual(child["PATH"], "/usr/bin")


class PresetTests(unittest.TestCase):
    """The Flutter, Contacts Dart and Contacts bundle presets."""

    def setUp(self):
        """A temp project folder."""
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.folder = Path(self._tmp.name).resolve()

    def preset(self, preset_id):
        """One preset of the folder."""
        return next(p for p in presets.presets(self.folder) if p["id"] == preset_id)

    def touch(self, *parts):
        """Create an empty file in the project."""
        path = self.folder.joinpath(*parts)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("", encoding="utf-8")

    def test_every_new_preset_is_valid_and_worded(self):
        """Steps pass the settings schema; each step has its one plain sentence ending in a full stop."""
        for pid in ("flutter_gen_l10n", "saropa_contacts_dart_checks", "saropa_contacts_static_bundles"):
            found = self.preset(pid)
            cfg = project_config.parse({"schema": project_config.SCHEMA, "name": "fixture", "locales": ["de"],
                                        "resources": [{"name": "app", "adapter": "arb", "source": "lib/l10n/app_en.arb",
                                                       "pattern": "lib/l10n/app_{file_tag}.arb"}],
                                        "after_run": found["steps"]}, "fixture")
            self.assertEqual(len(cfg.after_run), len(found["steps"]), pid)
            self.assertEqual(sorted(found["about"]), sorted(s["name"] for s in found["steps"]), pid)
            self.assertTrue(all(v.endswith(".") for v in found["about"].values()), pid)

    def test_contacts_dart_guards_run_before_the_commit(self):
        """Both guards are project scripts that refuse the commit; suggested only where the guard script exists."""
        self.assertFalse(self.preset("saropa_contacts_dart_checks")["suggested"])
        self.touch("scripts", "audit", "ci", "ci_guard_l10n_orchestrator_not_en_only.py")
        found = self.preset("saropa_contacts_dart_checks")
        self.assertTrue(found["suggested"])
        self.assertEqual([s["when"] for s in found["steps"]], ["before_commit", "before_commit"])
        self.assertEqual([s["script"] for s in found["steps"]],
                         ["scripts/audit/ci/ci_guard_l10n_orchestrator_not_en_only.py",
                          "scripts/audit/ci/ci_guard_dependency_overrides_sync.py"])

    def test_bundle_audit_before_commit_and_strip_only_by_button(self):
        """The audit refuses a commit on a hard finding; the strip writes files, so it never runs by itself."""
        found = self.preset("saropa_contacts_static_bundles")
        self.assertEqual([s["when"] for s in found["steps"]], ["before_commit", "manual"])
        self.assertEqual(found["steps"][0]["args"], ["--fail-on-hard"])
        self.assertEqual(found["steps"][1]["args"], ["--apply"])

    def test_plain_flutter_preset_only_for_a_project_without_contacts_regen(self):
        """l10n.yaml suggests gen-l10n, except in Contacts, whose staging folder bare gen-l10n would bypass."""
        self.assertFalse(self.preset("flutter_gen_l10n")["suggested"])
        self.touch("l10n.yaml")
        found = self.preset("flutter_gen_l10n")
        self.assertTrue(found["suggested"])
        self.assertEqual(found["steps"][0]["command"], "flutter gen-l10n")
        self.touch("scripts", "l10n", "setup_arb_translate.py")
        self.assertFalse(self.preset("flutter_gen_l10n")["suggested"])


if __name__ == "__main__":
    unittest.main()
