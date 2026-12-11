"""Tests for the confirm-click signal (owner ruling O1) of the four commands that ask for a "yes".

Why: a click on the extension's inline confirm button counts as the typed
"yes" for ``keys set --stdin``, ``setup fix``, ``keyscan remove`` and
``projects approve``. Without the signal each must keep refusing piped input,
an agent session must be refused even with it, the signal must be used up so
child processes cannot inherit it, and a key must never be printed.
"""
from __future__ import annotations

import contextlib
import importlib.util
import io
import json
import os
import shutil
import sys
import tempfile
from pathlib import Path

# Cache isolation first (repo rule), then the hub test environment.
_TESTS = Path(__file__).resolve().parent
sys.path.insert(0, str(_TESTS.parents[1] / "i18n" / "tests"))
import _isolation  # noqa: E402,F401
sys.path.insert(0, str(_TESTS))
import _hub_env  # noqa: E402,F401  (after _isolation)

import unittest  # noqa: E402
from unittest import mock  # noqa: E402

from hub import cli, l10n  # noqa: E402
from hub.cli import _common  # noqa: E402
from hub.cli import setup as setup_cli  # noqa: E402
from hub.engines.gate import agent_variables  # noqa: E402
from hub.keystore import FakeProtector, KeyStore, redaction  # noqa: E402
from hub.l10n import Localizer  # noqa: E402
from hub.settings import registry  # noqa: E402
from hub.setup import SetupContext, read_log  # noqa: E402

# The keys command is a command file run by translate.py, so it is loaded by path.
_SPEC = importlib.util.spec_from_file_location("keys_click", _hub_env.SHARED / "commands" / "cmd_keys.py")
keys_cli = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(keys_cli)


def fake_key() -> str:
    """A fake key built at run time (no key-shaped literal in this file)."""
    return "fake" + "-click-" + "Wm4" * 5


class ClickCase(unittest.TestCase):
    """A temp folder and an environment with no agent variables, so the click can count."""

    def setUp(self):
        """Restore the environment after each test; the suite itself may run inside an agent."""
        patcher = mock.patch.dict(os.environ)
        patcher.start()
        self.addCleanup(patcher.stop)
        for name in [*agent_variables(os.environ), _common.CLICK_ENV]:
            os.environ.pop(name, None)
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)
        l10n.configure(locale="en")

    def click(self):
        """What the extension sets for the child of a confirm click."""
        os.environ[_common.CLICK_ENV] = _common.CLICK_VALUE


class SignalTests(ClickCase):
    """click_confirmed itself."""

    def test_used_up_by_reading(self):
        """True once; the variable is gone, so nothing started later inherits it."""
        self.click()
        self.assertTrue(_common.click_confirmed())
        self.assertNotIn(_common.CLICK_ENV, os.environ)
        self.assertFalse(_common.click_confirmed())

    def test_other_values_and_agents_refused(self):
        """Only the exact value counts, and never in an agent session."""
        self.assertFalse(_common.click_confirmed({_common.CLICK_ENV: "yes"}))
        env = {_common.CLICK_ENV: _common.CLICK_VALUE, "CLAUDECODE": "1"}
        self.assertFalse(_common.click_confirmed(env))


class KeysStdinTests(ClickCase):
    """keys set ENGINE --stdin."""

    def run_keys(self, argv, text):
        """Run the keys command with *text* on stdin; return (code, all output, stdin, store)."""
        redaction.clear()
        self.addCleanup(redaction.clear)
        store = KeyStore(self.tmp / "keys.dpapi", FakeProtector())
        out, err, stdin = io.StringIO(), io.StringIO(), io.StringIO(text)
        with contextlib.redirect_stderr(err):
            code = keys_cli.main(argv, store=store, out=out, stdin=stdin,
                                 prompt=lambda _t: self.fail("--stdin must not prompt"))
        return code, out.getvalue() + err.getvalue(), stdin, store

    def test_click_stores_without_printing(self):
        """The piped key is stored and never shown."""
        self.click()
        code, output, _, store = self.run_keys(["set", "deepl", "--stdin"], fake_key() + "\n")
        self.assertEqual(code, 0, output)
        self.assertEqual(store.engines(), ["deepl"])
        self.assertNotIn(fake_key(), output)

    def test_without_click_refused_unread(self):
        """A pipe alone stores nothing, and stdin is not read."""
        code, output, stdin, store = self.run_keys(["set", "deepl", "--stdin"], fake_key())
        self.assertEqual(code, 1)
        self.assertIn("confirm button", output)
        self.assertEqual(stdin.tell(), 0)
        self.assertEqual(store.engines(), [])

    def test_empty_and_bad_input(self):
        """Nothing sent, or a value with spaces: refused without echoing it."""
        for text in ("", "two words " + fake_key()):
            self.click()
            code, output, _, store = self.run_keys(["set", "deepl", "--stdin"], text)
            self.assertEqual(code, 1)
            self.assertNotIn(fake_key(), output)
            self.assertEqual(store.engines(), [])

    def test_stdin_belongs_to_set_only(self):
        """--stdin with delete, or carrying a value, is a refused command line."""
        for argv in (["delete", "deepl", "--stdin"], ["set", "deepl", "--stdin=" + fake_key()]):
            self.click()
            code, output, _, _ = self.run_keys(argv, "")
            self.assertEqual(code, 2)
            self.assertNotIn(fake_key(), output)


class SetupFixClickTests(ClickCase):
    """setup fix with the click, using a temp root and a fake context."""

    def run_fix(self, *extra, item="folders.backups"):
        """``setup fix <item>`` on piped stdin; return (code, output)."""
        root = self.tmp / "root"
        for name in ("settings", "logs", "cache"):
            (root / name).mkdir(parents=True, exist_ok=True)
        settings = self.tmp / "settings.json"
        settings.write_text(json.dumps({"paths": {"root": str(root)}, "model": {"tag": "fake-new:9b"}}),
                            encoding="utf-8")
        self.log = root / "logs" / "setup_fixes.jsonl"
        self.folder = root / "backups"
        registry_models = json.loads((_hub_env.fixture_dir("setup") / "registry.json").read_text(encoding="utf-8"))
        ctx = SetupContext(localizer=Localizer(locale="en", read_os=False), registry=registry_models["models"],
                           log_path=self.log)
        out = io.StringIO()
        code = setup_cli.main(["fix", item, *extra, "--settings", str(settings), "--profile",
                               str(_hub_env.fixture_dir("setup") / "profile_fixable.json")],
                              stdin=io.StringIO(""), stdout=out, context=ctx)
        return code, out.getvalue()

    def test_click_applies(self):
        """The fix runs and is logged as clicked."""
        self.click()
        code, out = self.run_fix()
        self.assertEqual(code, 0, out)
        self.assertTrue(self.folder.is_dir())
        self.assertEqual(read_log(self.log)[-1]["confirmed_by"], "click")

    def test_preview_never_applies(self):
        """--preview with the signal still only shows."""
        self.click()
        code, _ = self.run_fix("--preview")
        self.assertEqual(code, 0)
        self.assertFalse(self.folder.exists())

    def test_agent_with_signal_refused(self):
        """An agent that sets the variable still needs a terminal."""
        self.click()
        os.environ["CLAUDECODE"] = "1"
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            code, out = self.run_fix()
        self.assertEqual(code, 1)
        self.assertIn("interactive terminal", out)
        # The refusal names its cause, so the screen can say why.
        self.assertIn("click was refused", err.getvalue())
        self.assertIn("CLAUDECODE", err.getvalue())
        self.assertFalse(self.folder.exists())

    def test_expected_change_must_match(self):
        """--expect refuses a change other than the one shown, and applies the one that matches."""
        self.click()
        with contextlib.redirect_stderr(io.StringIO()):
            code, out = self.run_fix("--expect", "Create folder somewhere else.")
        self.assertEqual(code, 1)
        self.assertIn("something else", out)
        self.assertFalse(self.folder.exists())
        _, preview = self.run_fix("--preview")
        shown = " ".join(line.strip() for line in preview.splitlines()[1:])
        self.click()
        code, out = self.run_fix("--expect", shown)
        self.assertEqual(code, 0, out)
        self.assertTrue(self.folder.is_dir())

    def test_clicked_refusal_reaches_stderr(self):
        """A clicked fix that does nothing says why on stderr, where the screen reads the reason."""
        self.click()
        err = io.StringIO()
        # An id no check reports: there is nothing to apply, so the run is refused.
        with contextlib.redirect_stderr(err):
            code, out = self.run_fix(item="folders.unknown")
        self.assertEqual(code, 1)
        self.assertIn("no fix the hub can apply", out)
        self.assertIn("no fix the hub can apply", err.getvalue())

    def test_clicked_step_already_done_succeeds(self):
        """A button drawn from an older check, for a step done since: success, said in the line the screen reads."""
        (self.tmp / "root" / "backups").mkdir(parents=True)
        self.click()
        code, out = self.run_fix()
        self.assertEqual(code, 0, out)
        follow_up = json.loads(out.strip().splitlines()[-1])["follow_up"]
        self.assertEqual((follow_up["state"], follow_up["level"]), ("already", "ok"))


class RemoveAndApproveClickTests(ClickCase):
    """keyscan remove and projects approve through the dispatcher."""

    def run_cli(self, *argv):
        """Run a subcommand with closed, non-terminal stdin; return (code, stdout, stderr)."""
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err), \
                mock.patch("sys.stdin", io.StringIO("")):
            code = cli.main(["--ui-locale", "en", "--settings-dir", str(self.tmp / "hub"), *argv])
        return code, out.getvalue(), err.getvalue()

    def test_keyscan_remove(self):
        """Refused without the click; with it an unregistered project gets its change set."""
        project = self.tmp / "arb"
        shutil.copytree(_hub_env.fixture_dir("keyscan") / "arb", project)
        argv = ("keyscan", "remove", str(project), "unusedKey", "--resource", "app")
        self.assertEqual(self.run_cli(*argv)[0], 1)
        self.click()
        code, out, err = self.run_cli(*argv)
        self.assertEqual(code, 0, err)
        self.assertIn("nothing was written", out)

    def test_projects_approve(self):
        """Refused without the click; approved with it and no --yes."""
        hub = self.tmp / "hub"
        hub.mkdir()
        (self.tmp / "app").mkdir()
        (hub / "registry.json").write_text(json.dumps(
            {"schema": "registry.v1", "projects": {"app": {"path": str(self.tmp / "app"),
                                                           "migration_approved": False}}}), encoding="utf-8")
        self.assertNotEqual(self.run_cli("projects", "approve", "app")[0], 0)
        self.assertFalse(registry.find(registry.load(hub), "app").migration_approved)
        self.click()
        code, _, err = self.run_cli("projects", "approve", "app")
        self.assertEqual(code, 0, err)
        self.assertTrue(registry.find(registry.load(hub), "app").migration_approved)


if __name__ == "__main__":
    unittest.main()
