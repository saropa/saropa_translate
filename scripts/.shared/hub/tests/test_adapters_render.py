"""Write side: byte-preserving ``render`` for every adapter (WS05 task 6, cloud half).

Why these tests: the write path (WS09) turns every accepted value into a
``render`` call, and rebuilding files with ``json.dumps`` is how key order,
Unicode punctuation, escapes and line endings were lost before (hub plan
11.1, invariant 6). Pinned for every fixture: ``render(original, {})`` is
the original bytes; a one-key change differs from the original only inside
that value; removal deletes only that member (and ARB's ``@key``); new keys
follow the file's indentation, line endings, BOM and escape style. CRLF and
BOM cases are built from bytes because ``.gitattributes`` stores fixtures
as LF. Real catalogs on the owner's PC are LOCAL-VERIFY.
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
import json  # noqa: E402

from hub import adapters  # noqa: E402
from hub.adapters import arb, html_tm, static_json, ts_registry, vscode_en_json, vscode_l10n_bundle  # noqa: E402
from hub.adapters import vscode_nls, web_json  # noqa: E402

# Fixture folder of each adapter whose files are rendered (ts_registry
# renders its JSON bundles; its .ts sources are never written).
RENDERED = {name: FIXTURES / name for name in adapters.NAMES}
SUFFIXES = (".json", ".arb")


def json_files(name):
    """Every parseable JSON or ARB fixture of one adapter."""
    out = []
    for path in sorted(RENDERED[name].rglob("*")):
        # Only catalog files; ja.json is the deliberately broken fixture.
        if path.suffix in SUFFIXES and path.name != "ja.json":
            out.append(path)
    return out


def crlf_bom(text):
    """*text* with CRLF line endings and a UTF-8 BOM, as bytes."""
    return b"\xef\xbb\xbf" + text.replace("\n", "\r\n").encode("utf-8")


class RoundTripTests(unittest.TestCase):
    """render(original, {}) == original for every fixture, also as CRLF with BOM."""

    def test_every_fixture(self):
        """No change means no byte changes, in LF and in CRLF+BOM form."""
        count = 0
        for name in adapters.NAMES:
            module = adapters.get(name)
            for path in json_files(name):
                # html_tm provenance and static data are JSON too; all must round trip.
                original = path.read_bytes()
                self.assertEqual(module.render(original, {}), original, f"{name}: {path.name}")
                variant = crlf_bom(original.decode("utf-8"))
                # ARB is the one format whose consumers require LF (bug infra_arb_output_crlf_in_lib_l10n):
                # its renderer repairs CRLF to LF on every render and keeps the BOM; the others keep the
                # file's own line ending byte for byte.
                expected = variant.replace(b"\r\n", b"\n") if name == "arb" else variant
                self.assertEqual(module.render(variant, {}), expected, f"{name}: {path.name} CRLF+BOM")
                count += 1
        self.assertGreaterEqual(count, 20)

    def test_unparsable_original_raises(self):
        """A broken file cannot be rendered over."""
        broken = (FIXTURES / "vscode_en_json/src/i18n/locales/ja.json").read_bytes()
        with self.assertRaises(base.AdapterReadError):
            vscode_en_json.render(broken, {"status.ready": "x"})


class ParserTests(unittest.TestCase):
    """The position-aware parser (``_jsontext``) after its speed fix (owner report 2026-12-10).

    Strings are now decoded by the json module's ``scanstring`` and whitespace skipped by one regex match,
    instead of loops per character. Values and every recorded range must stay exactly what they were.
    """

    def test_escapes_and_ranges_match_json(self):
        """Each escape form decodes as json.loads does, and key and value ranges cover the literals."""
        import json  # noqa: PLC0415 - only this test compares against it

        from hub.adapters._jsontext import JsonDoc  # noqa: PLC0415

        # Quotes, backslashes, \u escapes, a surrogate pair, slash, control escapes; CRLF and tabs between.
        text = '{\r\n\t"a\\"b" : "x\\\\y\\"",\r\n  "\\u00e9": "\\ud83d\\ude00\\/\\n\\t",  "n": [1, -2.5e3, true, null] }'
        doc = JsonDoc.parse(text.encode("utf-8"), "test")
        expected = json.loads(text)
        members = doc.root.members
        self.assertEqual([m.key for m in members], list(expected))
        self.assertEqual(members[0].node.value, expected['a"b'])
        self.assertEqual(members[1].node.value, expected["é"])
        self.assertEqual([i.value for i in members[2].node.items], expected["n"])
        for m in members:
            # A key range is exactly its literal; a value range decodes to the value.
            self.assertEqual(json.loads(text[m.key_start:m.key_end]), m.key)
            self.assertEqual(json.loads(text[m.node.start:m.node.end]), expected[m.key])
        self.assertEqual((doc.root.start, doc.root.end), (0, len(text)))


class OneKeyChangeTests(unittest.TestCase):
    """A change alters only the bytes of that value."""

    def assert_only_value_changed(self, module, path, key, old_literal, new_value):
        """Output equals the original with exactly one literal replaced."""
        original = path.read_text(encoding="utf-8")
        # The literal must be unique, or the expected text would be ambiguous.
        self.assertEqual(original.count(old_literal), 1, old_literal)
        out = module.render(original.encode("utf-8"), {key: new_value}).decode("utf-8")
        self.assertEqual(out, original.replace(old_literal, json.dumps(new_value, ensure_ascii=False)))

    def test_each_format(self):
        """One existing value per format, nested and object forms included."""
        cases = [
            (vscode_en_json, "vscode_en_json/src/i18n/locales/de.json", "menu.open",
             '"„Einstellungen“ öffnen…"', "„Optionen“ öffnen…"),
            (vscode_nls, "vscode_nls/package.nls.de.json", "command.open.title",
             '"Bericht öffnen"', "Bericht anzeigen"),
            (vscode_l10n_bundle, "vscode_l10n_bundle/l10n/bundle.l10n.de.json", "Saved/button",
             '"Gespeichert"', "Gesichert"),
            (arb, "arb/lib/l10n/app_de.arb", "searchHint", '"Nach $_keyword suchen"', "$_keyword suchen"),
            (web_json, "web_json/assets/web/l10n/web.zh-cn.json", "toolbar.refresh", '"刷新"', "重新加载"),
            (static_json, "static_json/data/de/items.json", "/items/1/title", '"Zweiter Eintrag"', "Zweites"),
            (html_tm, "html_tm/i18n_data/tm/de.json", "h7e8f9", '"Über uns"', "Über Saropa"),
            (ts_registry, "ts_registry/l10n/bundle.l10n.de.json", "Copy row",
             '"Zeile kopieren"', "Zeile übernehmen"),
        ]
        for module, rel, key, old, new in cases:
            with self.subTest(adapter=module.name):
                self.assert_only_value_changed(module, FIXTURES / rel, key, old, new)

    def test_crlf_bom_change(self):
        """A change in a CRLF file with a BOM keeps both."""
        original = crlf_bom((FIXTURES / "vscode_nls/package.nls.de.json").read_text(encoding="utf-8"))
        out = vscode_nls.render(original, {"command.open.title": "Neu"})
        self.assertEqual(out, original.replace('"Bericht öffnen"'.encode(), b'"Neu"'))

    def test_escape_style_kept(self):
        """A file that writes \\u escapes gets \\u escapes in the new value."""
        original = b'{\n  "a": "Caf\\u00e9"\n}\n'
        self.assertEqual(vscode_nls.render(original, {"a": "Thé"}), b'{\n  "a": "Th\\u00e9"\n}\n')

    def test_non_string_target_refused(self):
        """Replacing a number with text would change the file's structure: refused."""
        original = (FIXTURES / "static_json/data/de/items.json").read_bytes()
        with self.assertRaises(base.AdapterRenderError):
            static_json.render(original, {"/version": "drei"})


class RemovalTests(unittest.TestCase):
    """None removes the key and nothing else."""

    def test_middle_and_last(self):
        """Removing a middle or last member keeps the rest byte-identical and valid."""
        original = b'{\n  "a": "1",\n  "b": "2",\n  "c": "3"\n}\n'
        self.assertEqual(vscode_nls.render(original, {"b": None}), b'{\n  "a": "1",\n  "c": "3"\n}\n')
        self.assertEqual(vscode_nls.render(original, {"c": None}), b'{\n  "a": "1",\n  "b": "2"\n}\n')
        self.assertEqual(vscode_nls.render(original, {"b": None, "c": None}), b'{\n  "a": "1"\n}\n')
        self.assertEqual(vscode_nls.render(original, {"a": None, "b": None, "c": None}), b'{}\n')

    def test_missing_key_is_a_no_op(self):
        """Removing an absent key changes nothing."""
        original = (FIXTURES / "vscode_nls/package.nls.de.json").read_bytes()
        self.assertEqual(vscode_nls.render(original, {"view.title": None}), original)

    def test_nested_removal(self):
        """A dotted key removes the leaf inside its object."""
        original = (FIXTURES / "vscode_en_json/src/i18n/locales/de.json").read_text(encoding="utf-8")
        out = vscode_en_json.render(original.encode("utf-8"), {"status.count": None}).decode("utf-8")
        self.assertEqual(out, original.replace(',\n    "count": "{count} Probleme in {file}"', ""))
        json.loads(out)

    def test_arb_removes_metadata_too(self):
        """Removing an ARB key also removes its @key in that file."""
        original = (FIXTURES / "arb/lib/l10n/app_de.arb").read_bytes()
        out = json.loads(arb.render(original, {"greeting": None}))
        self.assertNotIn("greeting", out)
        self.assertNotIn("@greeting", out)
        self.assertEqual(list(out), ["@@locale", "inboxCount", "searchHint"])

    def test_arb_metadata_key_refused(self):
        """@key is metadata: the write path may not set it."""
        with self.assertRaises(base.AdapterRenderError):
            arb.render(b'{"a": "x"}', {"@a": "y"})

    def test_static_array_item_removal_refused(self):
        """Removing an array item would renumber later keys."""
        original = (FIXTURES / "static_json/data/de/items.json").read_bytes()
        with self.assertRaises(base.AdapterRenderError):
            static_json.render(original, {"/items/0/tags/0": None})


class InsertionTests(unittest.TestCase):
    """New keys follow the file's own style."""

    def test_flat_append(self):
        """A new key is appended with the file's indent and colon spacing."""
        original = b'{\n    "a":"1"\n}\n'
        self.assertEqual(vscode_nls.render(original, {"b": "2"}), b'{\n    "a":"1",\n    "b":"2"\n}\n')

    def test_crlf_bom_append(self):
        """CRLF and BOM are kept on insertion."""
        original = crlf_bom('{\n  "a": "1"\n}\n')
        self.assertEqual(vscode_nls.render(original, {"b": "2"}), crlf_bom('{\n  "a": "1",\n  "b": "2"\n}\n'))

    def test_one_line_file(self):
        """A one-line file stays on one line."""
        self.assertEqual(vscode_nls.render(b'{"a": "1"}', {"b": "2"}), b'{"a": "1", "b": "2"}')

    def test_nested_insert(self):
        """A dotted key goes into its existing parent, or creates the missing parents."""
        original = (FIXTURES / "vscode_en_json/src/i18n/locales/pt-br.json").read_bytes()
        out = vscode_en_json.render(original, {"status.count": "{count} problemas", "menu.open": "Abrir"})
        self.assertEqual(out.decode("utf-8"), '{\n  "status": {\n    "ready": "Pronto",\n'
                         '    "count": "{count} problemas"\n  },\n  "menu": {\n    "open": "Abrir"\n  }\n}\n')

    def test_read_back(self):
        """What render writes, read reads back (render then read round trip)."""
        root_src = FIXTURES / "vscode_en_json"
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "p"
            shutil.copytree(root_src, root)
            cfg = {"source": "src/i18n/locales/en.json", "pattern": "src/i18n/locales/{file_tag}.json",
                   "locales": ["de"]}
            sources, locales = refs_of(vscode_en_json, root, cfg)
            target = root / locales["de"].path
            target.write_bytes(vscode_en_json.render(target.read_bytes(), {"menu.codicon": "$(warning) Prüfen"}))
            got = by_key(vscode_en_json.read(root, locales["de"], sources[0]))
            self.assertEqual(got["menu.codicon"].value, "$(warning) Prüfen")

    def test_ts_registry_uses_bundle_keys(self):
        """ts_registry renders the bundle keyed by English (base.file_key of each entry)."""
        root = FIXTURES / "ts_registry"
        cfg = {"registries": "extension/src/l10n/strings-viewer.ts", "pattern": "l10n/bundle.l10n.{file_tag}.json",
               "locales": ["de"]}
        sources, locales = refs_of(ts_registry, root, cfg)
        entry = by_key(ts_registry.read(root, locales["de"], sources[0]))["viewer.count"]
        original = (root / locales["de"].path).read_bytes()
        out = json.loads(ts_registry.render(original, {base.file_key(entry): "{0} von {1}"}))
        self.assertEqual(out["Showing {0} of {1}"], "{0} von {1}")

    def test_static_insert_under_array_refused(self):
        """A missing array item cannot be inserted."""
        original = (FIXTURES / "static_json/data/de/items.json").read_bytes()
        with self.assertRaises(base.AdapterRenderError):
            static_json.render(original, {"/items/5/title": "x"})


if __name__ == "__main__":
    unittest.main()
