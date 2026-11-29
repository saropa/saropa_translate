"""Read side of the three VS Code formats (WS05 task 2).

Why these tests: lints-layout nested JSON, ``package.nls`` files and
``vscode.l10n`` bundles are read by the audit (WS07) and the write path
(WS09). Pinned: keys and English in file order, None for a missing key,
the message-with-comment form, unreadable JSON raising instead of reading as
empty (invariant 3), and a configured locale with no file being reported
instead of skipped (config audit: locale gates that discover from disk).
"""
from __future__ import annotations

import sys
from pathlib import Path

# Cache isolation first (repo rule), then the hub test environment.
_SHARED = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(_SHARED / "i18n" / "tests"))
import _isolation  # noqa: E402,F401
import _hub_env  # noqa: E402,F401  (after _isolation)

import shutil  # noqa: E402
import tempfile  # noqa: E402
import unittest  # noqa: E402

from hub.adapters import base  # noqa: E402

FIXTURES = _hub_env.fixture_dir("adapters")


def by_key(entries):
    """Entries keyed by key, for lookups in assertions."""
    return {e.key: e for e in entries}


def refs_of(adapter, root, cfg):
    """(English ref, {locale: ref}) from discover."""
    refs = adapter.discover(root, cfg)
    sources = [r for r in refs if r.is_source]
    return sources, {r.locale: r for r in refs if not r.is_source}
from hub.adapters import vscode_en_json, vscode_l10n_bundle, vscode_nls  # noqa: E402

EN_JSON_CFG = {"source": "src\\i18n\\locales\\en.json", "pattern": "src/i18n/locales/{file_tag}.json",
               "locales": ["de", "pt-BR", "fr", "ja"], "file_tags": {"pt-BR": "pt-br"}}


class VscodeEnJsonTests(unittest.TestCase):
    """Nested runtime catalogs, keys joined with dots."""

    root = FIXTURES / "vscode_en_json"

    def setUp(self):
        """Discover refs from the fixture config."""
        self.sources, self.locales = refs_of(vscode_en_json, self.root, EN_JSON_CFG)

    def test_discover(self):
        """One English ref and one ref per configured locale, file tags mapped."""
        self.assertEqual([s.path for s in self.sources], ["src/i18n/locales/en.json"])
        self.assertEqual(self.locales["pt-BR"].path, "src/i18n/locales/pt-br.json")
        self.assertEqual(sorted(self.locales), ["de", "fr", "ja", "pt-BR"])

    def test_read_german(self):
        """Dotted keys in English order; missing keys read None; Unicode punctuation intact."""
        entries = vscode_en_json.read(self.root, self.locales["de"], self.sources[0])
        self.assertEqual([e.key for e in entries],
                         ["status.ready", "status.count", "menu.open", "menu.codicon", "plain"])
        got = by_key(entries)
        self.assertEqual(got["menu.open"].english, "Open “Settings”…")
        self.assertEqual(got["menu.open"].value, "„Einstellungen“ öffnen…")
        self.assertIsNone(got["menu.codicon"].value)
        self.assertEqual(got["status.count"].profile, "vscode_json")

    def test_read_english_against_itself(self):
        """The English ref read as a locale gives English values (used by audits for parity)."""
        entries = vscode_en_json.read(self.root, self.sources[0], self.sources[0])
        self.assertTrue(all(e.value == e.english for e in entries))

    def test_configured_locale_without_file_is_reported(self):
        """fr is configured but has no file: MissingResourceError, never an empty read."""
        with self.assertRaises(base.MissingResourceError):
            vscode_en_json.read(self.root, self.locales["fr"], self.sources[0])

    def test_unreadable_json_raises(self):
        """ja.json has a trailing comma: AdapterReadError (not missing, not empty)."""
        with self.assertRaises(base.AdapterReadError) as ctx:
            vscode_en_json.read(self.root, self.locales["ja"], self.sources[0])
        self.assertNotIsInstance(ctx.exception, base.MissingResourceError)

    def test_non_string_leaf_raises(self):
        """A number where a string belongs is not read as text or skipped."""
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "en.json").write_text('{"a": {"b": 3}}', encoding="utf-8")
            ref = vscode_en_json.discover(root, {"source": "en.json"})[0]
            with self.assertRaisesRegex(base.AdapterReadError, "a.b"):
                vscode_en_json.read(root, ref, ref)

    def test_ambiguous_dotted_key_raises(self):
        """{"a.b": .., "a": {"b": ..}} flattens to one key twice: refused."""
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "en.json").write_text('{"a.b": "x", "a": {"b": "y"}}', encoding="utf-8")
            ref = vscode_en_json.discover(root, {"source": "en.json"})[0]
            with self.assertRaisesRegex(base.AdapterReadError, "ambiguous"):
                vscode_en_json.read(root, ref, ref)

    def test_duplicate_key_raises(self):
        """Duplicate keys in one object are refused (json.loads would keep the last silently)."""
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "en.json").write_text('{"a": "x", "a": "y"}', encoding="utf-8")
            ref = vscode_en_json.discover(root, {"source": "en.json"})[0]
            with self.assertRaisesRegex(base.AdapterReadError, "duplicate"):
                vscode_en_json.read(root, ref, ref)

    def test_bom_and_crlf_read(self):
        """A BOM and CRLF line endings (built from bytes; fixtures are LF) read normally."""
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            shutil.copy(self.root / "src/i18n/locales/en.json", root / "en.json")
            (root / "de.json").write_bytes(b"\xef\xbb\xbf{\r\n  \"plain\": \"Saropa Lints\"\r\n}\r\n")
            refs = vscode_en_json.discover(root, {"source": "en.json", "pattern": "{file_tag}.json",
                                                  "locales": ["de"]})
            got = by_key(vscode_en_json.read(root, refs[1], refs[0]))
            self.assertEqual(got["plain"].value, "Saropa Lints")

    def test_non_utf8_raises(self):
        """A cp1252 file is not silently decoded."""
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "en.json").write_bytes('{"a": "café"}'.encode("cp1252"))
            ref = vscode_en_json.discover(root, {"source": "en.json"})[0]
            with self.assertRaisesRegex(base.AdapterReadError, "UTF-8"):
                vscode_en_json.read(root, ref, ref)


class VscodeNlsTests(unittest.TestCase):
    """package.nls files, including the message-with-comment form."""

    root = FIXTURES / "vscode_nls"
    cfg = {"source": "package.nls.json", "pattern": "package.nls.{file_tag}.json", "locales": ["de"]}

    def test_read(self):
        """Plain and object values read; comment goes into meta; missing key is None."""
        sources, locales = refs_of(vscode_nls, self.root, self.cfg)
        got = by_key(vscode_nls.read(self.root, locales["de"], sources[0]))
        self.assertEqual(list(got), ["command.open.title", "config.level.description", "view.title"])
        level = got["config.level.description"]
        self.assertEqual(level.english, "Level of {0} checks")
        self.assertEqual(level.value, "Stufe der {0}-Prüfungen")
        self.assertEqual(level.meta["comment"], "{0} is a rule set name")
        self.assertIsNone(got["view.title"].value)
        self.assertEqual(level.profile, "nls")

    def test_object_without_message_raises(self):
        """An object value with no message has no text: refused."""
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "package.nls.json").write_text('{"a": {"comment": "x"}}', encoding="utf-8")
            ref = vscode_nls.discover(root, {"source": "package.nls.json"})[0]
            with self.assertRaises(base.AdapterReadError):
                vscode_nls.read(root, ref, ref)


class VscodeL10nBundleTests(unittest.TestCase):
    """vscode.l10n bundles: the English text is the key."""

    root = FIXTURES / "vscode_l10n_bundle"
    cfg = {"source": "l10n/bundle.l10n.json", "pattern": "l10n/bundle.l10n.{file_tag}.json",
           "locales": ["de", "ko"]}

    def test_read(self):
        """Keys equal English; object form reads its message; missing reads None."""
        sources, locales = refs_of(vscode_l10n_bundle, self.root, self.cfg)
        got = by_key(vscode_l10n_bundle.read(self.root, locales["de"], sources[0]))
        self.assertEqual(got["Found {0} errors in {1}"].english, "Found {0} errors in {1}")
        self.assertEqual(got["Found {0} errors in {1}"].value, "{0} Fehler in {1} gefunden")
        self.assertEqual(got["Saved/button"].english, "Saved")
        self.assertEqual(got["Saved/button"].value, "Gespeichert")
        self.assertEqual(got["Saved/button"].meta["comment"], "Button label after saving")
        self.assertIsNone(got["Copy"].value)
        self.assertEqual(got["Copy"].profile, "vscode_l10n")

    def test_missing_locale_reported(self):
        """ko is configured with no bundle: reported as missing."""
        sources, locales = refs_of(vscode_l10n_bundle, self.root, self.cfg)
        with self.assertRaises(base.MissingResourceError):
            vscode_l10n_bundle.read(self.root, locales["ko"], sources[0])

    def test_mixed_adapters_refused(self):
        """A source ref of another adapter is refused, not parsed with the wrong grammar."""
        sources, locales = refs_of(vscode_l10n_bundle, self.root, self.cfg)
        nls_ref = base.ResourceRef("vscode_nls", sources[0].path, "en", "en", True)
        with self.assertRaises(base.AdapterReadError):
            vscode_l10n_bundle.read(self.root, locales["de"], nls_ref)
        with self.assertRaises(base.AdapterReadError):
            vscode_l10n_bundle.read(self.root, locales["de"], locales["de"])


if __name__ == "__main__":
    unittest.main()
