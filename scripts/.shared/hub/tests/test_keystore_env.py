"""Tests for the optional environment-variable key (WS20 open item 2).

Why: the owner settled it as a user choice that defaults to off. These tests
pin the default, the opt-in through the C15 settings, that a stored key wins,
and that the variable's text reaches no message. Fake keys, fake protector,
temp folders only.
"""
from __future__ import annotations

import importlib.util
import io
import json
import os
import sys
import tempfile
from pathlib import Path
from unittest import mock

# Cache isolation first (repo rule), then the hub test environment.
_SHARED = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(_SHARED / "i18n" / "tests"))
import _isolation  # noqa: E402,F401
import _hub_env  # noqa: E402,F401  (after _isolation)

import unittest  # noqa: E402
from hub import l10n  # noqa: E402
from hub.keystore import ABSENT, PRESENT, FakeProtector, KeyStore, KeyStoreError, redact  # noqa: E402
from hub.keystore import redaction as redact_mod  # noqa: E402
from hub.keystore import store as store_mod  # noqa: E402
from hub.settings import fields, paths  # noqa: E402
from hub.settings import store as settings_store  # noqa: E402

VARIABLE = "SAROPA_TRANSLATE_KEY_DEEPL"


def fake_key(tag: str) -> str:
    """A fake key built at run time (no key-shaped literal in this file for the secret scan)."""
    return "fake" + "-" + tag + "-" + "Q9z" * 5


class EnvCase(unittest.TestCase):
    """Base: a temp hub root, a store in it, and the variable set to a fake key."""

    def setUp(self):
        """Fresh root, redaction list and environment per test."""
        l10n.configure(locale="en")
        redact_mod.clear()
        tmp = tempfile.TemporaryDirectory(prefix="hub_keyenv_")
        self.addCleanup(tmp.cleanup)
        self.addCleanup(redact_mod.clear)
        self.root = Path(tmp.name)
        self.store = KeyStore(self.root / "keys.dpapi", FakeProtector())
        # patch.dict restores the real environment afterward.
        env = mock.patch.dict(os.environ, {VARIABLE: fake_key("env")})
        env.start()
        self.addCleanup(env.stop)

    def switch(self, value: object) -> None:
        """Write the setting straight into the shared file (any JSON value)."""
        path = paths.shared_file(self.root)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps({"schema": "settings-shared.v1", "shared": {store_mod.ENV_SETTING: value}}),
                        encoding="utf-8")


class DefaultOffTests(EnvCase):
    """Without a real boolean true the variable is ignored."""

    def test_off_by_default(self):
        """No settings file: absent, and get refuses."""
        self.assertIs(fields.default(fields.SHARED, store_mod.ENV_SETTING), False)
        self.assertEqual(self.store.status("deepl"), ABSENT)
        with self.assertRaises(KeyStoreError):
            self.store.get("deepl")

    def test_only_boolean_true_counts(self):
        """False, "true", 1, null and a damaged file all leave it off."""
        for value in (False, "true", 1, None):
            self.switch(value)
            self.assertEqual(self.store.status("deepl"), ABSENT, repr(value))
        paths.shared_file(self.root).write_text("{not json", encoding="utf-8")
        self.assertEqual(self.store.status("deepl"), ABSENT)


class OptInTests(EnvCase):
    """Switched on, the variable supplies a key the file does not hold."""

    def setUp(self):
        """Same as the base, with the setting on."""
        super().setUp()
        self.switch(True)

    def test_variable_supplies_key_and_is_redacted(self):
        """Present, returned by get, redacted from text, never written to disk."""
        self.assertEqual(self.store.status("deepl"), PRESENT)
        self.assertEqual(self.store.get("deepl"), fake_key("env"))
        self.assertNotIn(fake_key("env"), redact("failed with " + fake_key("env")))
        self.assertFalse(self.store.path.exists())
        self.assertEqual(self.store.engines(), [])

    def test_stored_key_wins(self):
        """The file's key is used; deleting it falls back to the variable."""
        self.store.set("deepl", fake_key("file"))
        self.assertEqual(self.store.get("deepl"), fake_key("file"))
        self.assertTrue(self.store.delete("deepl"))
        self.assertEqual(self.store.get("deepl"), fake_key("env"))

    def test_view_offers_set_only_and_no_value(self):
        """A variable's key cannot be deleted by the hub, and the view holds no value."""
        rows = self.store.status_view(["deepl"])
        self.assertEqual(rows, [{"engine": "deepl", "status": PRESENT, "actions": ["set"]}])
        self.assertNotIn(fake_key("env"), json.dumps(rows))

    def test_saving_over_a_variable_key_says_saved(self):
        """Storing a key while only the variable supplies one replaces nothing, so it says "saved"."""
        # cmd_keys is a command file run by translate.py, so it is loaded by path.
        spec = importlib.util.spec_from_file_location("keys_env_set", _hub_env.SHARED / "commands" / "cmd_keys.py")
        keys_cli = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(keys_cli)
        out = io.StringIO()
        self.assertEqual(keys_cli._set(self.store, "deepl", lambda: fake_key("file"), out), 0)
        self.assertEqual(out.getvalue().strip(), l10n.t("keys.saved", engine="deepl"))
        # A second save does replace the stored key.
        out = io.StringIO()
        keys_cli._set(self.store, "deepl", lambda: fake_key("file2"), out)
        self.assertEqual(out.getvalue().strip(), l10n.t("keys.replaced", engine="deepl"))

    def test_unusable_value_not_echoed(self):
        """A spaced value is absent; the error names the variable, not the value."""
        os.environ[VARIABLE] = "has space " + fake_key("bad")
        self.assertEqual(self.store.status("deepl"), ABSENT)
        with self.assertRaises(KeyStoreError) as ctx:
            self.store.get("deepl")
        self.assertIn(VARIABLE, str(ctx.exception))
        self.assertNotIn(fake_key("bad"), str(ctx.exception))

    def test_empty_or_other_engine(self):
        """An empty variable is unset; one engine's variable serves no other."""
        self.assertEqual(self.store.status("openai"), ABSENT)
        os.environ[VARIABLE] = ""
        self.assertEqual(self.store.status("deepl"), ABSENT)


class NamingTests(unittest.TestCase):
    """The variable name and the test runner's scrub list."""

    def test_name(self):
        """Dots and dashes become underscores."""
        self.assertEqual(store_mod.env_variable("deep-l.v2"), "SAROPA_TRANSLATE_KEY_DEEP_L_V2")

    def test_runner_strips_the_same_prefix(self):
        """cmd_test removes exactly these variables from test children."""
        text = (_SHARED / "commands" / "cmd_test.py").read_text(encoding="utf-8")
        self.assertIn(f'KEY_ENV_PREFIX = "{store_mod.ENV_PREFIX}"', text)


class SettingsFieldTests(EnvCase):
    """The setting is a C15 shared field that the key store then obeys."""

    def change(self, value: object):
        """One change request for the field under the temp root."""
        return settings_store.apply_change(
            {"scope": "shared", "path": f"shared.{store_mod.ENV_SETTING}", "value": value}, self.root)

    def test_change_switches_the_store(self):
        """A string is invalid; true applies; null resets to off."""
        self.assertEqual(self.change("true").status, settings_store.INVALID)
        self.assertEqual(self.change(True).status, settings_store.APPLIED)
        self.assertEqual(self.store.status("deepl"), PRESENT)
        self.assertEqual(self.change(None).status, settings_store.APPLIED)
        self.assertEqual(self.store.status("deepl"), ABSENT)

    def test_default_store_reads_the_hub_root(self):
        """The module default store takes the setting from the settings folder override."""
        self.switch(True)
        elsewhere = self.root / "machine" / "keys.dpapi"
        self.addCleanup(store_mod.configure, None)
        store_mod.configure(None)
        with mock.patch.dict(os.environ, {paths.SETTINGS_ENV: str(self.root)}), \
                mock.patch.object(store_mod, "default_path", return_value=elsewhere):
            self.assertEqual(store_mod.key_status("deepl"), PRESENT)


if __name__ == "__main__":
    unittest.main()
