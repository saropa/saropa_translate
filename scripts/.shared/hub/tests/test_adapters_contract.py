"""Contract C4 tests: the shape every adapter shares (WS05 task 1).

Why these tests: WS06, WS07 and WS09 code against ``hub.adapters.base``
before they see any adapter. These pin the dataclass fields, the error
hierarchy (a missing file must still stop a caller that only catches
AdapterReadError), config path rules (relative, either separator) and locale
discovery from config (a configured locale with no file gets a ref).
"""
from __future__ import annotations

import sys
from pathlib import Path

# Cache isolation first (repo rule), then the hub test environment.
_SHARED = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(_SHARED / "i18n" / "tests"))
import _isolation  # noqa: E402,F401
import _hub_env  # noqa: E402,F401  (after _isolation)

import dataclasses  # noqa: E402
import tempfile  # noqa: E402
import unittest  # noqa: E402

from hub.adapters import base  # noqa: E402


class DataclassTests(unittest.TestCase):
    """ResourceRef and Entry carry exactly the C4 fields and are frozen."""

    def test_resource_ref_fields(self):
        """Field names and order match the plan."""
        names = [f.name for f in dataclasses.fields(base.ResourceRef)]
        self.assertEqual(names, ["adapter", "path", "locale", "file_tag", "is_source"])

    def test_entry_fields(self):
        """Field names and order match the plan."""
        names = [f.name for f in dataclasses.fields(base.Entry)]
        self.assertEqual(names, ["key", "english", "value", "profile", "meta"])

    def test_frozen(self):
        """Refs and entries cannot be changed after creation."""
        ref = base.ResourceRef("arb", "a.arb", "de", "de", False)
        with self.assertRaises(dataclasses.FrozenInstanceError):
            ref.path = "b.arb"  # type: ignore[misc]
        entry = base.Entry("k", "English", None, "arb")
        with self.assertRaises(dataclasses.FrozenInstanceError):
            entry.value = "x"  # type: ignore[misc]

    def test_file_key_defaults_to_key(self):
        """file_key is the entry key unless meta names another."""
        self.assertEqual(base.file_key(base.Entry("k", "E", None, "generic")), "k")
        self.assertEqual(base.file_key(base.Entry("k", "E", None, "generic", {base.FILE_KEY: "E"})), "E")


class ErrorTests(unittest.TestCase):
    """The error hierarchy callers rely on."""

    def test_missing_is_a_read_error(self):
        """A caller that stops on AdapterReadError also stops on a missing file."""
        self.assertTrue(issubclass(base.MissingResourceError, base.AdapterReadError))

    def test_all_are_adapter_errors(self):
        """One except clause catches every adapter failure."""
        for cls in (base.AdapterReadError, base.AdapterConfigError, base.AdapterRenderError):
            self.assertTrue(issubclass(cls, base.AdapterError))

    def test_read_bytes_missing(self):
        """Reading a missing file raises MissingResourceError naming the path."""
        with tempfile.TemporaryDirectory() as tmp:
            ref = base.ResourceRef("arb", "lib/app_de.arb", "de", "de", False)
            with self.assertRaisesRegex(base.MissingResourceError, "lib/app_de.arb"):
                base.read_bytes(Path(tmp), ref)


class ConfigTests(unittest.TestCase):
    """Config path and locale rules shared by every adapter."""

    def test_backslashes_accepted(self):
        """Windows-style relative paths normalize to forward slashes."""
        self.assertEqual(base.relative_path("lib\\l10n\\app_en.arb", "source"), "lib/l10n/app_en.arb")

    def test_absolute_and_parent_refused(self):
        """Absolute paths, drive letters and '..' are refused."""
        for bad in ("/etc/x.json", "C:\\src\\x.json", "d:/x.json", "../other/x.json", "", None):
            with self.assertRaises(base.AdapterConfigError, msg=repr(bad)):
                base.relative_path(bad, "source")

    def test_refs_for_every_configured_locale(self):
        """Locale refs come from config with file tags mapped; no disk access needed."""
        cfg = {"source": "l/en.json", "pattern": "l/{file_tag}.json",
               "locales": ["de", "pt-BR", "zh-Hans"], "file_tags": {"pt-BR": "pt-br", "zh-Hans": "zh-hans"}}
        refs = base.standard_refs("x", cfg, ["l/en.json"])
        self.assertEqual([(r.path, r.locale, r.file_tag, r.is_source) for r in refs], [
            ("l/en.json", "en", "en", True),
            ("l/de.json", "de", "de", False),
            ("l/pt-br.json", "pt-BR", "pt-br", False),
            ("l/zh-hans.json", "zh-Hans", "zh-hans", False),
        ])

    def test_locale_list_errors(self):
        """Duplicates (case-insensitive), the English tag, a bare string and a missing placeholder are refused."""
        bad = [
            {"locales": ["de", "DE"]},
            {"locales": ["en"]},
            {"locales": "de"},
            {"locales": ["de"], "file_tags": ["de"]},
        ]
        for cfg in bad:
            with self.assertRaises(base.AdapterConfigError, msg=repr(cfg)):
                base.locale_list(cfg)
        with self.assertRaises(base.AdapterConfigError):
            base.locale_path({"pattern": "l/de.json"}, "de")

    def test_no_locales_is_allowed(self):
        """A project with no target locales yet (saropa_workspace) yields the English ref only."""
        refs = base.standard_refs("x", {"source": "en.json"}, ["en.json"])
        self.assertEqual(len(refs), 1)

    def test_glob_without_match_stops(self):
        """An empty glob is a missing source, never an empty English set."""
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(base.MissingResourceError):
                base.glob_sources(Path(tmp), {"registries": "src/*.ts"}, "registries")
            with self.assertRaises(base.AdapterConfigError):
                base.glob_sources(Path(tmp), {"registries": []}, "registries")


if __name__ == "__main__":
    unittest.main()
