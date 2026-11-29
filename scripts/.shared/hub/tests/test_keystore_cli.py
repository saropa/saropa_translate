"""Tests for ``translate.py keys`` (scripts/.shared/commands/cmd_keys.py): list, set at a hidden prompt, delete, and refusal of a key on the command line (WS20 task 3).

Why: proposal P2 and R26 keep keys out of command-line arguments, where the
shell history and the process list would keep them. The acceptance: passing
a key as an argument exits with an error that does not echo it. The prompt
is injected (no terminal in tests) and the store is fake-protected in a temp
folder.
"""
from __future__ import annotations

import contextlib
import importlib.util
import io
import sys
import tempfile
from pathlib import Path

# Cache isolation first (repo rule), then the hub test environment.
_SHARED = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(_SHARED / "i18n" / "tests"))
import _isolation  # noqa: E402,F401
import _hub_env  # noqa: E402,F401  (after _isolation)

import unittest  # noqa: E402
from hub import l10n  # noqa: E402
from hub.keystore import FakeProtector, KeyStore  # noqa: E402
from hub.keystore import redaction  # noqa: E402

# Load the keys command by path: it is a command file run by translate.py, not
# a package module. It moved from scripts/keys.py when scripts/ was reduced to
# the translate.py and build.py entry points.
_SPEC = importlib.util.spec_from_file_location(
    "keys_cli", _hub_env.REPO / "scripts" / ".shared" / "commands" / "cmd_keys.py")
keys_cli = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(keys_cli)


def fake_key(tag: str) -> str:
    """A fake key built at run time (no key-shaped literal in this file)."""
    return "fake" + "-" + tag + "-" + "Wm4" * 5


def provider_shaped() -> str:
    """A fake key with a provider prefix, built at run time, to test the shape refusal."""
    return "sk" + "-" + "Ab3dE6gH9jK2mN5pQ8sT1vW4"


class CliCase(unittest.TestCase):
    """Base: English messages, a fake store in a temp folder, captured stdout and stderr."""

    def setUp(self):
        """Fresh store per test."""
        l10n.configure(locale="en")
        redaction.clear()
        self._tmp = tempfile.TemporaryDirectory(prefix="hub_keys_cli_")
        self.store = KeyStore(Path(self._tmp.name) / "keys.dpapi", FakeProtector())

    def tearDown(self):
        """Remove the temp folder."""
        redaction.clear()
        self._tmp.cleanup()

    def run_cli(self, argv, answers=()):
        """Run the keys command's main with *answers* for the hidden prompt; return (code, stdout, stderr, prompts)."""
        queue = list(answers)
        prompts = []

        def prompt(text):
            """Fake getpass: record the prompt text, return the next answer."""
            prompts.append(text)
            return queue.pop(0) if queue else ""

        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stderr(err):
            code = keys_cli.main(argv, store=self.store, prompt=prompt, out=out)
        return code, out.getvalue(), err.getvalue(), prompts


class RefusalTests(CliCase):
    """A key on the command line is refused, and never echoed."""

    def test_key_as_extra_argument(self):
        """set ENGINE KEY exits with the usage code; nothing echoes the key; nothing stored."""
        key = fake_key("argv")
        code, out, err, prompts = self.run_cli(["set", "deepl", key])
        self.assertEqual(code, keys_cli.USAGE)
        self.assertNotIn(key, out + err)
        self.assertIn("never accepted on the command line", err)
        self.assertEqual(prompts, [])
        self.assertEqual(self.store.engines(), [])

    def test_key_as_option(self):
        """--key=VALUE and --key VALUE are refused without echo."""
        key = fake_key("opt")
        for argv in (["set", "deepl", f"--key={key}"], ["set", "deepl", "--key", key], ["-k", key, "set"]):
            code, out, err, _ = self.run_cli(argv)
            self.assertEqual(code, keys_cli.USAGE, argv)
            self.assertNotIn(key, out + err)

    def test_key_as_engine_name(self):
        """A provider-shaped engine name is refused without echo (a key typed in the wrong place)."""
        key = provider_shaped()
        code, out, err, _ = self.run_cli(["set", key])
        self.assertEqual(code, keys_cli.USAGE)
        self.assertNotIn(key, out + err)

    def test_key_as_command(self):
        """A key typed in place of the command word is not echoed."""
        key = fake_key("cmd")
        code, out, err, _ = self.run_cli([key])
        self.assertEqual(code, keys_cli.USAGE)
        self.assertNotIn(key, out + err)

    def test_extra_argument_after_list(self):
        """list KEY is refused too."""
        key = fake_key("list")
        code, out, err, _ = self.run_cli(["list", key])
        self.assertEqual(code, keys_cli.USAGE)
        self.assertNotIn(key, out + err)

    def test_invalid_engine_not_echoed(self):
        """An invalid engine name is refused with a message that does not repeat it."""
        code, out, err, _ = self.run_cli(["set", "Not Valid"])
        self.assertEqual(code, keys_cli.FAILED)
        self.assertNotIn("Not Valid", out + err)


class CommandTests(CliCase):
    """list, set and delete do what they say and never print a value."""

    def test_set_list_delete(self):
        """set stores the typed key, list shows present, delete removes it."""
        key = fake_key("deepl")
        code, out, err, prompts = self.run_cli(["set", "deepl"], answers=[key, key])
        self.assertEqual(code, keys_cli.OK, err)
        self.assertEqual(len(prompts), 2)
        self.assertIn("Saved the key for deepl.", out)
        self.assertEqual(self.store.get("deepl"), key)
        code, out, err, _ = self.run_cli(["list"])
        self.assertEqual(out.strip(), "deepl: present")
        code, out, err, _ = self.run_cli(["set", "deepl"], answers=[fake_key("new"), fake_key("new")])
        self.assertIn("Replaced the key for deepl.", out)
        code, out, err, _ = self.run_cli(["delete", "deepl"])
        self.assertIn("Deleted the key for deepl.", out)
        code, out, err, _ = self.run_cli(["delete", "deepl"])
        self.assertIn("No key is stored for deepl.", out)
        code, out, err, _ = self.run_cli(["list"])
        self.assertIn("No keys are stored.", out)

    def test_prompt_never_echoes(self):
        """No output of a full set run holds the typed key."""
        key = fake_key("quiet")
        code, out, err, prompts = self.run_cli(["set", "deepl"], answers=[key, key])
        self.assertNotIn(key, out + err + "".join(prompts))

    def test_mismatch_and_empty_save_nothing(self):
        """Two different entries, or an empty entry, store nothing."""
        code, _, err, _ = self.run_cli(["set", "deepl"], answers=[fake_key("a"), fake_key("b")])
        self.assertEqual(code, keys_cli.FAILED)
        self.assertNotIn(fake_key("a"), err)
        code, _, _, _ = self.run_cli(["set", "deepl"], answers=[""])
        self.assertEqual(code, keys_cli.FAILED)
        self.assertEqual(self.store.engines(), [])

    def test_bad_value_not_echoed(self):
        """A value the store refuses (contains a space) is not echoed."""
        bad = "has a space inside it"
        code, out, err, _ = self.run_cli(["set", "deepl"], answers=[bad, bad])
        self.assertEqual(code, keys_cli.FAILED)
        self.assertNotIn(bad, out + err)

    def test_help_and_no_arguments(self):
        """--help prints usage with success; no arguments prints usage with the usage code."""
        code, out, _, _ = self.run_cli(["--help"])
        self.assertEqual(code, keys_cli.OK)
        self.assertIn("hidden prompt", out)
        code, _, err, _ = self.run_cli([])
        self.assertEqual(code, keys_cli.USAGE)
        self.assertIn("Usage", err)

    def test_file_option(self):
        """--file selects the store file when no store is injected."""
        path = Path(self._tmp.name) / "other" / "keys.dpapi"
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stderr(err):
            code = keys_cli.main(["list", "--file", str(path)], out=out)
        # list of a missing file needs no protector, so it works on Linux too.
        self.assertEqual(code, keys_cli.OK, err.getvalue())
        self.assertIn("No keys are stored.", out.getvalue())


if __name__ == "__main__":
    unittest.main()
