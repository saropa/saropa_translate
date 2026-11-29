"""Tests for hub/keystore: protectors, the store file, the C13 functions and the screen view (WS20 tasks 1, 2, 6).

Why: R26 requires that a key is stored only protected, in a file outside
the repository, and never shown. These tests pin task 1 (round trip; the
stored file never holds the plain key bytes; a schema version that is
checked), the DPAPI call wiring of task 2 against fake Windows libraries
(the real DPAPI is LOCAL-VERIFY), and the task 6 view, which never
carries a value. Every key here is a fake built at run time, and every
store file lives in a temp folder.
"""
from __future__ import annotations

import base64
import ctypes
import json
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
from hub.keystore import protector as protector_mod  # noqa: E402
from hub.keystore import redaction as redact_mod  # noqa: E402
from hub.keystore import store as store_mod  # noqa: E402
from hub.keystore import (  # noqa: E402
    ABSENT,
    PRESENT,
    SCHEMA_VERSION,
    DpapiProtector,
    FakeProtector,
    KeyStore,
    KeyStoreError,
    Protector,
    ProtectorError,
    ProtectorUnavailable,
    delete_key,
    get_key,
    key_status,
    set_key,
)


def fake_key(tag: str) -> str:
    """A fake key built at run time (no key-shaped literal in this file for the secret scan)."""
    return "fake" + "-" + tag + "-" + "Q9z" * 5


class StoreCase(unittest.TestCase):
    """Base: English messages, a temp folder and a fake-protected store per test."""

    def setUp(self):
        """Fresh folder, store and redaction list per test, so no test sees another's keys."""
        l10n.configure(locale="en")
        redact_mod.clear()
        self._tmp = tempfile.TemporaryDirectory(prefix="hub_keystore_")
        self.path = Path(self._tmp.name) / "machine" / "keys.dpapi"
        self.store = KeyStore(self.path, FakeProtector())

    def tearDown(self):
        """Remove the temp folder and the module default store."""
        store_mod.configure(None)
        redact_mod.clear()
        self._tmp.cleanup()


class FakeProtectorTests(unittest.TestCase):
    """Task 1: the fake protector is reversible and hides the plain bytes."""

    def test_round_trip(self):
        """unprotect(protect(x)) is x."""
        fp = FakeProtector()
        data = fake_key("a").encode()
        self.assertEqual(fp.unprotect(fp.protect(data)), data)

    def test_blob_hides_plain_bytes(self):
        """No part of the plain key of 4+ bytes appears in the blob."""
        data = fake_key("a").encode()
        blob = FakeProtector().protect(data)
        self.assertNotIn(data, blob)
        self.assertTrue(all(data[i:i + 4] not in blob for i in range(len(data) - 3)))

    def test_foreign_blob_refused(self):
        """A blob without the fake marker fails instead of decoding to junk."""
        with self.assertRaises(ProtectorError):
            FakeProtector().unprotect(b"not a fake blob")

    def test_satisfies_protocol(self):
        """FakeProtector is a Protector (the interface the store accepts)."""
        self.assertIsInstance(FakeProtector(), Protector)


class StoreFileTests(StoreCase):
    """Task 1: the file format, schema version and refusal of foreign files."""

    def test_round_trip_and_status(self):
        """set then get returns the value; status goes absent to present to absent."""
        value = fake_key("deepl")
        self.assertEqual(self.store.status("deepl"), ABSENT)
        self.store.set("deepl", value)
        self.assertEqual(self.store.status("deepl"), PRESENT)
        self.assertEqual(self.store.get("deepl"), value)
        self.assertTrue(self.store.delete("deepl"))
        self.assertEqual(self.store.status("deepl"), ABSENT)
        self.assertFalse(self.store.delete("deepl"))

    def test_file_never_holds_plain_key(self):
        """The file on disk holds neither the key nor its base64 form."""
        value = fake_key("openai")
        self.store.set("openai", value)
        raw = self.path.read_bytes()
        self.assertNotIn(value.encode(), raw)
        self.assertNotIn(base64.b64encode(value.encode()), raw)

    def test_file_format(self):
        """Format name, schema version, protector name and engine ids are recorded."""
        self.store.set("deepl", fake_key("d"))
        self.store.set("anthropic", fake_key("a"))
        data = json.loads(self.path.read_text(encoding="utf-8"))
        self.assertEqual(data["format"], "saropa-translate-keys")
        self.assertEqual(data["schema_version"], SCHEMA_VERSION)
        self.assertEqual(data["protector"], "fake")
        self.assertEqual(sorted(data["keys"]), ["anthropic", "deepl"])
        self.assertEqual(self.store.engines(), ["anthropic", "deepl"])

    def test_replace_keeps_other_keys(self):
        """Replacing one key changes only that entry."""
        self.store.set("deepl", fake_key("one"))
        self.store.set("openai", fake_key("two"))
        self.store.set("deepl", fake_key("three"))
        self.assertEqual(self.store.get("deepl"), fake_key("three"))
        self.assertEqual(self.store.get("openai"), fake_key("two"))

    def test_no_temp_files_left(self):
        """The atomic write leaves only the store file in its folder."""
        self.store.set("deepl", fake_key("d"))
        self.assertEqual([p.name for p in self.path.parent.iterdir()], ["keys.dpapi"])

    def test_newer_schema_refused_and_untouched(self):
        """A file with another schema version is refused and left byte for byte."""
        self.path.parent.mkdir(parents=True)
        text = json.dumps({"format": "saropa-translate-keys", "schema_version": 99, "protector": "fake",
                           "keys": {}})
        self.path.write_text(text, encoding="utf-8")
        with self.assertRaises(KeyStoreError) as ctx:
            self.store.set("deepl", fake_key("d"))
        self.assertIn("99", str(ctx.exception))
        self.assertEqual(self.path.read_text(encoding="utf-8"), text)

    def test_other_protector_refused(self):
        """A file written by another protector is not opened with this one."""
        self.store.set("deepl", fake_key("d"))

        class OtherProtector(FakeProtector):
            """Same bytes, another name: stands in for DPAPI reading a fake file."""

            name = "other"

        with self.assertRaises(KeyStoreError):
            KeyStore(self.path, OtherProtector()).get("deepl")

    def test_damaged_file_refused(self):
        """Non-JSON and foreign JSON are refused, never overwritten."""
        self.path.parent.mkdir(parents=True)
        for text in ("{not json", json.dumps({"format": "other"}), json.dumps([1, 2])):
            self.path.write_text(text, encoding="utf-8")
            with self.assertRaises(KeyStoreError):
                self.store.set("deepl", fake_key("d"))
            self.assertEqual(self.path.read_text(encoding="utf-8"), text)

    def test_swapped_blob_refused(self):
        """A blob copied onto another engine's entry does not open as that engine's key."""
        self.store.set("deepl", fake_key("d"))
        self.store.set("openai", fake_key("o"))
        data = json.loads(self.path.read_text(encoding="utf-8"))
        data["keys"]["openai"] = data["keys"]["deepl"]
        self.path.write_text(json.dumps(data), encoding="utf-8")
        with self.assertRaises(KeyStoreError):
            self.store.get("openai")

    def test_absent_key_raises(self):
        """get on an absent engine raises (engine code must not run without a key)."""
        with self.assertRaises(KeyStoreError):
            self.store.get("deepl")

    def test_missing_file_status_needs_no_protector(self):
        """status of a missing file is absent even where no protector exists (Linux, no DPAPI)."""
        self.assertEqual(KeyStore(self.path).status("deepl"), ABSENT)


class ValidationTests(StoreCase):
    """Engine ids and values are checked, and the errors never repeat a value."""

    def test_bad_engine_ids(self):
        """Uppercase, spaces, separators and empty ids are refused without echo."""
        for bad in ("", "DeepL", "a b", "../x", "x/y", "a" * 65):
            with self.assertRaises(KeyStoreError) as ctx:
                self.store.set(bad, fake_key("v"))
            # Only a non-empty id could be echoed; the message must not hold it.
            if bad:
                self.assertNotIn(bad, str(ctx.exception))

    def test_bad_values_not_echoed(self):
        """Short, spaced, quoted or non-ASCII values are refused; the message does not hold them."""
        for bad in ("short", "has space in it", 'quote"inside-value', "café-key-value", ""):
            with self.assertRaises(KeyStoreError) as ctx:
                self.store.set("deepl", bad)
            if bad:
                self.assertNotIn(bad, str(ctx.exception))
        self.assertFalse(self.path.exists())

    def test_repr_hides_values(self):
        """repr of a store names the file and protector only."""
        self.store.set("deepl", fake_key("d"))
        self.assertNotIn(fake_key("d"), repr(self.store))
        self.assertIn("fake", repr(self.store))


class ModuleFunctionTests(StoreCase):
    """The C13 module functions use the configured store or an explicit one."""

    def test_configured_store(self):
        """key_status / set_key / get_key / delete_key work through configure()."""
        store_mod.configure(self.store)
        self.assertEqual(key_status("deepl"), ABSENT)
        set_key("deepl", fake_key("d"))
        self.assertEqual(key_status("deepl"), PRESENT)
        self.assertEqual(get_key("deepl"), fake_key("d"))
        delete_key("deepl")
        delete_key("deepl")  # absent is not an error
        self.assertEqual(key_status("deepl"), ABSENT)

    def test_explicit_store(self):
        """A store passed by keyword wins over the default."""
        set_key("openai", fake_key("o"), store=self.store)
        self.assertEqual(get_key("openai", store=self.store), fake_key("o"))

    @unittest.skipIf(sys.platform == "win32", "checks the non-Windows refusal")
    def test_no_default_path_off_windows(self):
        """Off Windows there is no default store file (open item 1)."""
        with self.assertRaises(KeyStoreError):
            store_mod.default_path()

    @unittest.skipIf(sys.platform == "win32", "checks the non-Windows refusal")
    def test_dpapi_unavailable_off_windows(self):
        """DpapiProtector refuses to build off Windows without fake libraries."""
        with self.assertRaises(ProtectorUnavailable):
            DpapiProtector()


class StatusViewTests(StoreCase):
    """Task 6 (keystore half): the screen data holds status and actions, never a value."""

    def test_view_never_holds_value(self):
        """Present offers replace/delete, absent offers set; the JSON holds no key."""
        self.store.set("deepl", fake_key("d"))
        rows = self.store.status_view(["deepl", "openai"])
        self.assertEqual(rows, [{"engine": "deepl", "status": PRESENT, "actions": ["replace", "delete"]},
                                {"engine": "openai", "status": ABSENT, "actions": ["set"]}])
        self.assertNotIn(fake_key("d"), json.dumps(rows))

    def test_view_does_not_unprotect(self):
        """Building the view never calls unprotect (no value is decrypted for the screen)."""
        calls = []

        class CountingProtector(FakeProtector):
            """Counts unprotect calls."""

            def unprotect(self, blob):
                """Record the call, then decode."""
                calls.append(1)
                return super().unprotect(blob)

        store = KeyStore(self.path, CountingProtector())
        store.set("deepl", fake_key("d"))
        store.status_view(["deepl"])
        self.assertEqual(calls, [])


class FakeWindows:
    """Fake crypt32 and kernel32 for the DPAPI wiring test.

    The fake "encrypts" by reversing the bytes and appending the current
    user's tag; unprotect fails (returns 0) for a blob from another user,
    as DPAPI does. Output buffers are kept alive here, and LocalFree calls
    are recorded.
    """

    def __init__(self):
        """Start as user A with no buffers and no frees."""
        self.user = b"A"
        self.buffers = []
        self.freed = []
        self.flags = []
        self.entropy = []
        self.CryptProtectData = self._protect
        self.CryptUnprotectData = self._unprotect
        self.LocalFree = self._local_free

    @staticmethod
    def _read(byref_blob) -> bytes:
        """Bytes behind a byref(DATA_BLOB) argument."""
        blob = byref_blob._obj
        return ctypes.string_at(blob.pbData, blob.cbData)

    def _out(self, byref_blob, data: bytes) -> int:
        """Write *data* into the out blob the way DPAPI does (a buffer it owns)."""
        buf = ctypes.create_string_buffer(data, len(data))
        self.buffers.append(buf)
        out = byref_blob._obj
        out.cbData = len(data)
        out.pbData = ctypes.cast(buf, ctypes.POINTER(ctypes.c_char))
        return 1

    def _protect(self, data_in, descr, entropy, reserved, prompt, flags, data_out):
        """Fake CryptProtectData."""
        self.flags.append(flags)
        self.entropy.append(self._read(entropy))
        return self._out(data_out, self._read(data_in)[::-1] + b"|" + self.user)

    def _unprotect(self, data_in, descr, entropy, reserved, prompt, flags, data_out):
        """Fake CryptUnprotectData: refuses a blob from another user."""
        self.flags.append(flags)
        self.entropy.append(self._read(entropy))
        body, _, user = self._read(data_in).rpartition(b"|")
        if user != self.user:
            return 0
        return self._out(data_out, body[::-1])

    def _local_free(self, pointer):
        """Fake LocalFree: record the call."""
        self.freed.append(pointer)
        return None


class DpapiWiringTests(StoreCase):
    """Task 2 (cloud half): DpapiProtector calls DPAPI correctly; real DPAPI is LOCAL-VERIFY."""

    def test_round_trip_and_other_user(self):
        """Protect and unprotect round trip; another user's unprotect fails; outputs are freed."""
        win = FakeWindows()
        dp = DpapiProtector(crypt32=win, kernel32=win)
        blob = dp.protect(b"plain-bytes")
        self.assertNotIn(b"plain-bytes", blob)
        self.assertEqual(dp.unprotect(blob), b"plain-bytes")
        self.assertEqual(win.flags, [protector_mod.CRYPTPROTECT_UI_FORBIDDEN] * 2)
        self.assertEqual(win.entropy, [protector_mod.DPAPI_ENTROPY] * 2)
        self.assertEqual(len(win.freed), 2)
        win.user = b"B"
        with self.assertRaises(ProtectorError) as ctx:
            dp.unprotect(blob)
        self.assertNotIn("plain-bytes", str(ctx.exception))

    def test_store_over_dpapi(self):
        """The store works unchanged on the DPAPI protector and records its name."""
        win = FakeWindows()
        store = KeyStore(self.path, DpapiProtector(crypt32=win, kernel32=win))
        store.set("deepl", fake_key("d"))
        self.assertEqual(store.get("deepl"), fake_key("d"))
        self.assertEqual(json.loads(self.path.read_text(encoding="utf-8"))["protector"], "dpapi")
        win.user = b"B"
        with self.assertRaises(KeyStoreError):
            store.get("deepl")


if __name__ == "__main__":
    unittest.main()
