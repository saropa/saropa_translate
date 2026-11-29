"""Read side of ARB catalogs (WS05 task 3).

Why these tests: contacts and jupiter hold their strings in ARB with ICU
plural and select and ``$_keyword`` variables; their ``@key`` metadata is
translator context the prompts need (WS10). Pinned: metadata reaches
``Entry.meta`` (placeholders as JSON text), ICU text passes through
unchanged for the WS02 ``arb`` profile, ``@`` keys are never entries, and a
file whose ``@@locale`` names another locale stops the read.
"""
from __future__ import annotations

import sys
from pathlib import Path

# Cache isolation first (repo rule), then the hub test environment.
_SHARED = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(_SHARED / "i18n" / "tests"))
import _isolation  # noqa: E402,F401
import _hub_env  # noqa: E402,F401  (after _isolation)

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
import json  # noqa: E402

from hub.adapters import arb  # noqa: E402

CFG = {"source": "lib/l10n/app_en.arb", "pattern": "lib/l10n/app_{file_tag}.arb",
       "locales": ["de", "pt-BR", "fr"], "file_tags": {"pt-BR": "pt_BR"}}


class ArbReadTests(unittest.TestCase):
    """ARB read side."""

    root = FIXTURES / "arb"

    def setUp(self):
        """Discover refs from the fixture config."""
        self.sources, self.locales = refs_of(arb, self.root, CFG)
        self.source = self.sources[0]

    def test_keys_exclude_metadata(self):
        """Only translatable keys, in file order; @@locale and @key are not entries."""
        entries = arb.read(self.root, self.locales["de"], self.source)
        self.assertEqual([e.key for e in entries], ["inboxCount", "greeting", "searchHint", "plain"])
        self.assertTrue(all(e.profile == "arb" for e in entries))

    def test_icu_and_dollar_values(self):
        """Plural, select and $_keyword text read byte for byte."""
        got = by_key(arb.read(self.root, self.locales["de"], self.source))
        self.assertEqual(got["inboxCount"].english,
                         "{count, plural, =0{No messages} =1{One message} other{{count} messages}}")
        self.assertIn("other{{count} Nachrichten}", got["inboxCount"].value)
        self.assertTrue(got["greeting"].english.startswith("{gender, select, male{"))
        self.assertEqual(got["searchHint"].value, "Nach $_keyword suchen")
        self.assertIsNone(got["plain"].value)

    def test_metadata_in_meta(self):
        """description and context as text; placeholders as compact JSON from the English file."""
        got = by_key(arb.read(self.root, self.locales["de"], self.source))
        meta = got["inboxCount"].meta
        self.assertEqual(meta["description"], "Number of unread messages")
        self.assertEqual(json.loads(meta["placeholders"]), {"count": {"type": "int"}})
        self.assertEqual(got["greeting"].meta["context"], "home screen")
        self.assertEqual(dict(got["plain"].meta), {})

    def test_locale_with_underscore_tag(self):
        """@@locale pt_BR matches the pt-BR ref whose file tag is pt_BR."""
        got = by_key(arb.read(self.root, self.locales["pt-BR"], self.source))
        self.assertEqual(got["plain"].value, "Contatos")

    def test_wrong_locale_marker_stops(self):
        """app_fr.arb says @@locale es: refused instead of filing Spanish under French."""
        with self.assertRaisesRegex(base.AdapterReadError, "@@locale"):
            arb.read(self.root, self.locales["fr"], self.source)

    def test_non_string_value_stops(self):
        """A non-metadata key with a non-string value is not a string to skip."""
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "app_en.arb").write_text('{"a": 1}', encoding="utf-8")
            ref = arb.discover(root, {"source": "app_en.arb"})[0]
            with self.assertRaises(base.AdapterReadError):
                arb.read(root, ref, ref)


if __name__ == "__main__":
    unittest.main()
