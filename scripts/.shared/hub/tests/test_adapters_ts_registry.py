"""Read side of TypeScript string registries (WS05 task 4).

Why these tests: the drift and log-capture extractors kept only the first
literal of a value concatenated with ``+`` across lines, so the bundle key
was a truncated sentence and the runtime showed English (config audit:
drift finding 8, log-capture finding 1). Pinned: the full concatenated
string is read and is the bundle key; a truncated bundle key is not matched;
a chain with a non-literal or a template with ``${...}`` stops instead of
truncating; escapes decode; comments, ternaries and functions are ignored.
"""
from __future__ import annotations

import sys
from pathlib import Path

# Cache isolation first (repo rule), then the hub test environment.
_SHARED = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(_SHARED / "i18n" / "tests"))
import _isolation  # noqa: E402,F401
import _hub_env  # noqa: E402,F401  (after _isolation)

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
from hub.adapters import ts_registry  # noqa: E402

CFG = {"registries": ["extension/src/l10n/strings-*.ts"], "pattern": "l10n/bundle.l10n.{file_tag}.json",
       "locales": ["de"]}
FULL = "No timeline data when the database has no rows yet. Run a query to start one."


class TsRegistryTests(unittest.TestCase):
    """Registry reading against a bundle keyed by English."""

    root = FIXTURES / "ts_registry"

    def setUp(self):
        """Discover refs from the fixture config."""
        self.sources, self.locales = refs_of(ts_registry, self.root, CFG)
        self.panel = next(s for s in self.sources if s.path.endswith("strings-panel-schema.ts"))
        self.viewer = next(s for s in self.sources if s.path.endswith("strings-viewer.ts"))

    def test_concatenated_value_reads_full_string(self):
        """The three-literal chain reads as one sentence and finds its full-sentence bundle value."""
        got = by_key(ts_registry.read(self.root, self.locales["de"], self.panel))
        body = got["panel.schema.timeline.empty.body"]
        self.assertEqual(body.english, FULL)
        self.assertEqual(base.file_key(body), FULL)
        self.assertTrue(body.value.startswith("Keine Zeitachsendaten, solange die Datenbank keine Zeilen"))

    def test_keys_and_escapes(self):
        """String and identifier keys; escapes decoded; ternary and function strings ignored."""
        got = by_key(ts_registry.read(self.root, self.locales["de"], self.panel))
        self.assertEqual(list(got), ["panel.schema.title", "panel.schema.timeline.empty.body",
                                     "panel.schema.quote", "tooltip"])
        self.assertEqual(got["panel.schema.quote"].english, "It's “ready”")
        self.assertIsNone(got["panel.schema.quote"].value)
        self.assertEqual(got["tooltip"].english, "Refresh")
        self.assertEqual(got["tooltip"].profile, "vscode_l10n")

    def test_nested_keys_joined(self):
        """Identifier keys of nested object literals join with dots."""
        got = by_key(ts_registry.read(self.root, self.locales["de"], self.viewer))
        self.assertEqual(list(got), ["viewer.copy", "viewer.count"])
        self.assertEqual(got["viewer.copy"].value, "Zeile kopieren")

    def test_english_against_itself(self):
        """Reading the registry as its own locale gives English values."""
        entries = ts_registry.read(self.root, self.panel, self.panel)
        self.assertTrue(all(e.value == e.english for e in entries))

    def test_non_literal_chain_stops(self):
        """'Total: ' + count would be truncated by a lenient reader: refused."""
        root = FIXTURES / "ts_registry_bad"
        ref = ts_registry.discover(root, {"registries": "src/strings-bad.ts"})[0]
        with self.assertRaisesRegex(base.AdapterReadError, "non-literal"):
            ts_registry.read(root, ref, ref)

    def test_template_with_substitution_stops(self):
        """A template literal with ${...} is not a constant key."""
        root = FIXTURES / "ts_registry_bad"
        ref = ts_registry.discover(root, {"registries": "src/strings-tmpl.ts"})[0]
        with self.assertRaisesRegex(base.AdapterReadError, "template"):
            ts_registry.read(root, ref, ref)

    def test_conflicting_duplicate_stops(self):
        """One key with two texts in one file is ambiguous; identical repeats are kept once."""
        same = "export const A = {\n  'k': 'x',\n};\nexport const B = {\n  'k': 'x',\n};\n"
        self.assertEqual(ts_registry.registry_strings(same, "t"), {"k": "x"})
        with self.assertRaisesRegex(base.AdapterReadError, "two different"):
            ts_registry.registry_strings("const A = {\n  'k': 'x',\n  'k': 'y',\n};", "t")

    def test_unclosed_string_stops(self):
        """A cut file is refused, not read up to the cut."""
        with self.assertRaises(base.AdapterReadError):
            ts_registry.registry_strings("const A = { 'k': 'x", "t")

    def test_crlf_continuation_and_hex(self):
        """CRLF files and \\x, \\u{...} and line-continuation escapes decode."""
        src = "const A = {\r\n  'k': 'a\\x41\\u{1F600}' +\r\n    'b\\\r\nc',\r\n};\r\n"
        self.assertEqual(ts_registry.registry_strings(src, "t"), {"k": "aA\U0001F600bc"})


if __name__ == "__main__":
    unittest.main()
