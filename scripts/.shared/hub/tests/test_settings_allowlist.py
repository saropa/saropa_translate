"""Allow-list of ``settings set`` (plan ``settings_ui.md`` step 3).

Why these tests: the catalog decides which settings a request may change,
so read-only displays (benchmark results, the engine address, the project
file copies) and unknown paths are refused before any file is touched, and
a change that widens what the tool may do (sending texts to online
services, keys from environment variables, assistants acting on their own)
needs the person's yes: the confirm click, ``--yes`` or a typed yes, never
an agent session. The extension's ``cleanValue`` reads the same rows from
``settings show``; its test fixture is pinned to the catalog here so the
screen's tests always run against the real list.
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
import os  # noqa: E402
import tempfile  # noqa: E402
import unittest  # noqa: E402
from unittest import mock  # noqa: E402

from hub import cli, l10n  # noqa: E402
from hub.cli import _common  # noqa: E402
from hub.engines.gate import agent_variables  # noqa: E402
from hub.settings import allowlist, catalog  # noqa: E402

FIXTURE = _hub_env.REPO / "extension" / "test" / "fixtures" / "screens" / "settings.ok.json"
# Catalog fields the extension's allow-list and Settings screen read; the fixture carries exactly these per
# row. Label, explanation and read-only reason were added for the screen's rows and (i) (plan steps 4, 5).
FIXTURE_FIELDS = ("id", "store", "path", "group", "control", "choices", "joint", "developer", "default",
                  "read_only", "confirm", "set_scope", "set_path", "label", "about", "read_only_reason")


class CheckTests(unittest.TestCase):
    """allowlist.check without touching any file."""

    @classmethod
    def setUpClass(cls):
        """English, so refusal lines can be matched."""
        l10n.configure(locale="en")

    def test_every_changeable_row_is_allowed(self):
        """Each row settings set reaches, unless read only, passes with its default value."""
        for row in catalog.rows():
            # Only rows settings set writes; the rest belong to VS Code, the project file, keys and so on.
            if row.set_path is None:
                continue
            scope = "shared" if row.set_scope == catalog.SET_SHARED else "project:app"
            verdict = allowlist.check(scope, row.set_path, row.default)
            with self.subTest(row=row.id):
                self.assertEqual(bool(verdict.problems), not row.changeable, verdict.problems)
                # The default never widens anything, so it never needs a confirmation.
                self.assertEqual(verdict.confirm, ())

    def test_read_only_rows_and_parents_holding_them_are_refused(self):
        """Benchmark results, the engine address; a parent that includes one."""
        for scope, path in (("shared", "shared.engine.adapters"), ("shared", "shared.engine.port"),
                            ("shared", "shared.engine"), ("shared", "shared.engine.per_model.qwen")):
            with self.subTest(path=path):
                verdict = allowlist.check(scope, path, {})
                self.assertTrue(verdict.problems)
                self.assertTrue(all("cannot be changed here" in p for p in verdict.problems))

    def test_project_copies_pass_the_allow_list(self):
        """Ruling O-S2 (plan step 8): the copies of project-file fields are changeable again.

        The store decides by the project's approval whether the copy or the project's own file is the home.
        """
        for path in ("settings.locales", "settings.glossary", "settings.do_not_translate",
                     "settings.parity_exceptions"):
            with self.subTest(path=path):
                self.assertEqual(allowlist.check("project:app", path, []), allowlist.Verdict())

    def test_protected_folders_pass_and_never_need_a_confirmation(self):
        """Ruling O-S5: adding a protected folder only narrows what the tool may do."""
        verdict = allowlist.check("shared", "shared.protected_folders", ["D:\\src\\other"])
        self.assertEqual(verdict, allowlist.Verdict())

    def test_unknown_paths_and_keys_are_refused(self):
        """A path the catalog does not name, and a key inside an allowed parent that is not a setting."""
        self.assertTrue(allowlist.check("shared", "shared.nope", 1).problems)
        self.assertTrue(allowlist.check("shared", "shared.daemon", {"bogus": 1}).problems)
        self.assertTrue(allowlist.check("shared", "shared.schedule", "x").problems)
        self.assertTrue(allowlist.check("project:app", "settings.engine", {}).problems)

    def test_parents_of_changeable_rows_are_allowed(self):
        """The overnight window is one control writing three rows; null resets a whole parent."""
        window = {"start": "23:00", "stop_by": "06:00", "days": ["mon"]}
        self.assertEqual(allowlist.check("shared", "shared.schedule.overnight", window), allowlist.Verdict())
        self.assertEqual(allowlist.check("shared", "shared.schedule", None), allowlist.Verdict())

    def test_widening_needs_confirmation_narrowing_does_not(self):
        """Turning on is confirmed; turning off or resetting is not."""
        cases = (("shared", "shared.keys_from_env", True, ["B58"]),
                 ("shared", "shared.keys_from_env", False, []),
                 ("project:app", "settings.allow_cloud_engines", True, ["C5"]),
                 ("project:app", "settings.allow_cloud_engines", None, []),
                 ("project:app", "settings.agents.unattended", {"max_strings": 100, "window": "idle"},
                  ["C9", "C11"]),
                 ("project:app", "settings.agents", None, []),
                 ("project:app", "settings.agents.unattended.max_gpu_hours", 2, ["C10"]))
        for scope, path, value, ids in cases:
            with self.subTest(path=path, value=value):
                verdict = allowlist.check(scope, path, value)
                self.assertEqual(verdict.problems, ())
                self.assertEqual([r.id for r in verdict.confirm], ids)

    def test_malformed_scope_is_left_to_the_store(self):
        """The store words scope problems; the allow-list does not guess."""
        self.assertEqual(allowlist.check("elsewhere", "shared.languages", []), allowlist.Verdict())

    def test_no_row_path_is_inside_another(self):
        """Paths are leaves, so a request path names one row or a parent, never both."""
        paths = [r.set_path for r in catalog.rows() if r.set_path]
        self.assertEqual(len(paths), len(set(paths)))
        nested = [(a, b) for a in paths for b in paths if b.startswith(a + ".")]
        self.assertEqual(nested, [])


class CliTests(unittest.TestCase):
    """``settings set`` refuses, asks or saves as the allow-list says."""

    def setUp(self):
        """A temp tool data folder with one approved project, and no agent variables or click signal."""
        patcher = mock.patch.dict(os.environ)
        patcher.start()
        self.addCleanup(patcher.stop)
        # The suite may run inside an agent session; these tests stand for a person at the screen.
        for name in [*agent_variables(os.environ), _common.CLICK_ENV]:
            os.environ.pop(name, None)
        tmp = tempfile.TemporaryDirectory(prefix="saropa_allowlist_test_")
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        seeded = _hub_env.fixture_dir("audit") / "seeded"
        registry = {"schema": "registry.v1", "projects": {"app": {"path": str(seeded), "migration_approved": True}}}
        (self.root / "registry.json").write_text(json.dumps(registry), encoding="utf-8")

    def cli(self, *argv: str) -> tuple[int, str, str]:
        """Run the CLI in English against this folder, with stdin not a console."""
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err), \
                mock.patch("sys.stdin.isatty", return_value=False):
            try:
                code = cli.main(["--ui-locale", "en", "--settings-dir", str(self.root), *argv])
            except SystemExit as exc:
                code = int(exc.code or 0)
        return code, out.getvalue(), err.getvalue()

    def shared_file(self) -> dict:
        """The saved shared block ({} when nothing is saved)."""
        path = self.root / "settings" / "shared.json"
        return json.loads(path.read_text(encoding="utf-8"))["shared"] if path.is_file() else {}

    def test_read_only_refused_with_nothing_written(self):
        """A benchmark-written value cannot be set from the command line."""
        code, _, err = self.cli("settings", "set", "shared", "shared.engine.adapters", "{}")
        self.assertEqual(code, 1)
        self.assertIn("Written by benchmark results", err)
        self.assertFalse((self.root / "settings").exists())

    def test_widening_without_yes_is_refused(self):
        """A pipe without --yes or a click cannot turn on keys from environment variables."""
        code, _, err = self.cli("settings", "set", "shared", "shared.keys_from_env", "true")
        self.assertEqual(code, 1)
        self.assertIn("needs a confirmation", err)
        self.assertNotIn("keys_from_env", self.shared_file())

    def test_click_or_yes_confirms(self):
        """The confirm click's signal or --yes saves it; turning it off needs neither."""
        os.environ[_common.CLICK_ENV] = _common.CLICK_VALUE
        self.assertEqual(self.cli("settings", "set", "shared", "shared.keys_from_env", "true")[0], 0)
        self.assertNotIn(_common.CLICK_ENV, os.environ, "the click signal is used up")
        self.assertIs(self.shared_file()["keys_from_env"], True)
        self.assertEqual(self.cli("settings", "set", "shared", "shared.keys_from_env", "false")[0], 0)
        code, _, _ = self.cli("settings", "set", "project:app", "settings.allow_cloud_engines", "true", "--yes")
        self.assertEqual(code, 0)

    def test_agent_session_never_confirms(self):
        """Even with --yes and the click signal, an agent session cannot widen what the tool may do."""
        os.environ["CLAUDECODE"] = "1"
        os.environ[_common.CLICK_ENV] = _common.CLICK_VALUE
        code, _, err = self.cli("settings", "set", "shared", "shared.keys_from_env", "true", "--yes")
        self.assertEqual(code, 1)
        self.assertIn("only a person can confirm", err)
        self.assertNotIn("keys_from_env", self.shared_file())
        # A change that widens nothing is unaffected by the session.
        self.assertEqual(self.cli("settings", "set", "shared", "shared.languages", '["de"]')[0], 0)

    def test_typed_yes_at_a_console(self):
        """A person at a console types yes; anything else cancels."""
        def run(answer: str) -> int:
            """settings set with a console that answers *answer*."""
            with mock.patch("sys.stdin.isatty", return_value=True), mock.patch("builtins.input", return_value=answer):
                return cli.main(["--ui-locale", "en", "--settings-dir", str(self.root),
                                 "settings", "set", "shared", "shared.keys_from_env", "true"])
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(run("no"), 1)
            self.assertNotIn("keys_from_env", self.shared_file())
            self.assertEqual(run("yes"), 0)
        self.assertIs(self.shared_file()["keys_from_env"], True)


class ExtensionFixtureTests(unittest.TestCase):
    """The extension's settings fixture carries the catalog rows its allow-list reads, unchanged."""

    def test_fixture_rows_match_the_catalog(self):
        """Every catalog row and group, with the fields the extension reads, equal to settings show.

        All rows, not only those settings set reaches: the Settings screen draws every row of its groups
        (read-only and VS Code rows too), so its tests need the whole catalog.
        """
        l10n.configure(locale="en")
        data = catalog.as_data(l10n.t)
        want = [{k: r[k] for k in FIXTURE_FIELDS} for r in data["rows"]]
        fixture = json.loads(FIXTURE.read_text(encoding="utf-8"))["catalog"]
        self.assertEqual(fixture["rows"], want, "regenerate catalog.rows in extension/test/fixtures/screens/settings.ok.json")
        self.assertEqual(fixture["groups"], data["groups"],
                         "regenerate catalog.groups in extension/test/fixtures/screens/settings.ok.json")


if __name__ == "__main__":
    unittest.main()
