"""Tests for hub/keystore/redaction: no stored key reaches a CLI, report, audit JSON or log output (WS20 task 4).

Why: R26 forbids a key in logs, reports, audit JSON (C5) and error
messages. The acceptance: engine code that raises with a fake key in its
message, and logs it, leaves no trace of the key in any output path. The
"engine" here is a fake that reads its key from a fake-protected store;
no network is touched (sockets are blocked by _hub_env).
"""
from __future__ import annotations

import contextlib
import io
import json
import logging
import sys
import tempfile
import traceback
import urllib.parse
from pathlib import Path

# Cache isolation first (repo rule), then the hub test environment.
_SHARED = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(_SHARED / "i18n" / "tests"))
import _isolation  # noqa: E402,F401
import _hub_env  # noqa: E402,F401  (after _isolation)

import unittest  # noqa: E402
from hub import l10n  # noqa: E402
from hub.keystore import (  # noqa: E402
    REDACTED,
    FakeProtector,
    KeyStore,
    RedactedError,
    format_exception,
    get_key,
    guard,
    guarded,
    install_excepthook,
    install_log_redaction,
    redact,
    redact_obj,
)
from hub.keystore import redaction  # noqa: E402


def fake_key() -> str:
    """A fake key with '/' and '+' (so its URL-encoded form differs), built at run time."""
    return "fake" + "/" + "Rt5+" * 6


class FakeCloudEngine:
    """Stands in for a WS10 cloud engine: reads its key, logs carelessly, then fails with the key in the message."""

    def __init__(self, store: KeyStore, logger: logging.Logger):
        """Keep the store and the logger the engine writes to."""
        self.store = store
        self.log = logger

    def translate(self, strings):
        """Fail the way a careless HTTP client does: the key in the log and in the exception."""
        key = get_key("fakecloud", store=self.store)
        self.log.warning("calling provider with key %s", key)
        url = "https://provider.invalid/v1?auth=" + urllib.parse.quote(key, safe="")
        raise RuntimeError(f"401 Unauthorized for key {key} at {url}")


class RedactionCase(unittest.TestCase):
    """Base: a fake store holding one fake key, and a logger writing to a buffer."""

    def setUp(self):
        """Fresh store, logger and redaction list per test."""
        l10n.configure(locale="en")
        redaction.clear()
        self._tmp = tempfile.TemporaryDirectory(prefix="hub_redact_")
        self.store = KeyStore(Path(self._tmp.name) / "keys.dpapi", FakeProtector())
        self.key = fake_key()
        self.store.set("fakecloud", self.key)
        self.log_buffer = io.StringIO()
        self.logger = logging.getLogger(f"test.keystore.{self.id()}")
        self.logger.propagate = False
        handler = logging.StreamHandler(self.log_buffer)
        handler.setFormatter(logging.Formatter("%(levelname)s %(message)s"))
        self.logger.addHandler(handler)
        install_log_redaction(self.logger)
        self.engine = FakeCloudEngine(self.store, self.logger)

    def tearDown(self):
        """Drop handlers and the temp folder."""
        self.logger.handlers.clear()
        redaction.clear()
        self._tmp.cleanup()

    def assertNoKey(self, text: str):
        """Neither the key nor its URL-encoded form is in *text*."""
        self.assertNotIn(self.key, text)
        self.assertNotIn(urllib.parse.quote(self.key, safe=""), text)

    def run_engine(self) -> RedactedError:
        """Run the engine under guard(); return the redacted error it raised."""
        with self.assertRaises(RedactedError) as ctx:
            with guard():
                self.engine.translate(["Hello"])
        return ctx.exception


class ExceptionTests(RedactionCase):
    """Exception text, chain and traceback hold no key."""

    def test_guarded_error_text(self):
        """The error message is redacted and keeps the original type name."""
        err = self.run_engine()
        self.assertNoKey(str(err))
        self.assertIn(REDACTED, str(err))
        self.assertEqual(err.type_name, "RuntimeError")

    def test_guard_suppresses_and_scrubs_chain(self):
        """guard(): the chain is suppressed in tracebacks, and the linked original holds no key."""
        err = self.run_engine()
        self.assertTrue(err.__suppress_context__)
        self.assertIsNone(err.__cause__)
        original = err.__context__
        # Python links the original from a with block; it must be scrubbed.
        if original is not None:
            self.assertNoKey(str(original) + repr(original.args))
            self.assertIsNone(original.__traceback__)
        self.assertNoKey("".join(traceback.format_exception(type(err), err, err.__traceback__)))
        self.assertNoKey(format_exception(err))

    def test_guarded_has_no_chain(self):
        """guarded(): the error has no context at all, and success returns the value."""
        with self.assertRaises(RedactedError) as ctx:
            guarded(self.engine.translate, ["Hello"])
        self.assertIsNone(ctx.exception.__context__)
        self.assertNoKey(str(ctx.exception))
        self.assertEqual(guarded(len, "abc"), 3)

    def test_cli_excepthook(self):
        """An uncaught error printed by the CLI hook holds no key, even unguarded."""
        saved = sys.excepthook
        try:
            install_excepthook()
            try:
                self.engine.translate(["Hello"])
            except RuntimeError as exc:
                err = io.StringIO()
                with contextlib.redirect_stderr(err):
                    sys.excepthook(type(exc), exc, exc.__traceback__)
            self.assertNoKey(err.getvalue())
            self.assertIn("401 Unauthorized", err.getvalue())
        finally:
            sys.excepthook = saved


class LogTests(RedactionCase):
    """Log records, arguments and tracebacks hold no key."""

    def test_log_arguments_and_exception(self):
        """A %-argument and logger.exception() traceback text are redacted."""
        try:
            self.engine.translate(["Hello"])
        except RuntimeError:
            self.logger.exception("engine failed")
        text = self.log_buffer.getvalue()
        self.assertIn("calling provider with key " + REDACTED, text)
        self.assertIn("Traceback", text)
        self.assertNoKey(text)

    def test_install_twice_adds_one_filter(self):
        """Repeated installs do not stack filters on a handler."""
        install_log_redaction(self.logger)
        self.assertEqual(len(self.logger.handlers[0].filters), 1)


class ReportAndAuditTests(RedactionCase):
    """Report and audit JSON built from a failure hold no key."""

    def test_report_and_audit_json(self):
        """redact_obj cleans nested values and dictionary keys before the JSON is written."""
        try:
            self.engine.translate(["Hello"])
        except RuntimeError as exc:
            message = str(exc)
        audit = {"schema": "audit.v1", "findings": [{"engine": "fakecloud", "error": message,
                                                      "context": (message, 3)}],
                 "by_key": {self.key: "seen"}}
        report = "<li>" + message + "</li>"
        audit_text = json.dumps(redact_obj(audit))
        self.assertNoKey(audit_text)
        self.assertNoKey(redact(report))
        # Structure survives: tuples stay tuples, numbers untouched.
        self.assertEqual(redact_obj(audit)["findings"][0]["context"][1], 3)
        self.assertIsInstance(redact_obj(audit)["findings"][0]["context"], tuple)


class RegistryTests(RedactionCase):
    """What gets redacted, and when."""

    def test_value_read_from_file_is_redacted(self):
        """A key only read from the file (never set in this process) is redacted after get."""
        redaction.clear()
        self.assertEqual(redact(self.key), self.key)
        KeyStore(self.store.path, FakeProtector()).get("fakecloud")
        self.assertEqual(redact(self.key), REDACTED)

    def test_deleted_key_still_redacted(self):
        """Deleting a key keeps it redacted for the rest of the process (pending output)."""
        self.store.delete("fakecloud")
        self.assertEqual(redact("x " + self.key), "x " + REDACTED)

    def test_longest_first(self):
        """A key that contains another key is replaced whole."""
        longer = self.key + "-and-more-text"
        redaction.remember(longer)
        self.assertEqual(redact(longer), REDACTED)

    def test_non_text_passes(self):
        """None and numbers pass through unchanged."""
        self.assertIsNone(redact(None))
        self.assertEqual(redact_obj(5), 5)


if __name__ == "__main__":
    unittest.main()
