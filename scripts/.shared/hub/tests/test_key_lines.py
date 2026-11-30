"""Key lines from the adapters: project-check.v1 and catalog-check.v1 ``file`` and ``line``.

Why these tests: the extension opens a finding at the line the hub gives, so
a wrong line sends the owner to the wrong text. The old way, a text search in
the extension, landed on a key's first mention: an ARB ``@key`` block, the
same text used as a value, the same leaf name under another parent, or missed
a key written with escapes. These prove the parser's own positions are used
for ARB, nested JSON, ``package.nls``, static JSON and TypeScript registries,
through a BOM and CRLF or lone CR line breaks; that an absent key and a
missing language file give null, never a guess; and that the commit gate's
items carry the line of the bytes it judged.
"""
from __future__ import annotations

import sys
from pathlib import Path

# Cache isolation first (repo rule), then the hub test environment.
_SHARED = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(_SHARED / "i18n" / "tests"))
import _isolation  # noqa: E402,F401
import _hub_env  # noqa: E402,F401  (after _isolation)

sys.path.insert(0, str(_hub_env.fixture_dir("write")))
import write_project as wp  # noqa: E402

import json  # noqa: E402
import tempfile  # noqa: E402
import unittest  # noqa: E402

from hub.adapters import arb, base, static_json, ts_registry, vscode_en_json, vscode_nls  # noqa: E402
from hub.health import catalogs, document  # noqa: E402
from hub.write import baseline as bl  # noqa: E402
from hub.write.commit import ProjectRef  # noqa: E402

BOM = "﻿"


class _Temp(unittest.TestCase):
    """A temp folder for the files of one test."""

    def setUp(self):
        """Empty folder."""
        self._tmp = tempfile.TemporaryDirectory(prefix="saropa_key_lines_")
        self.root = Path(self._tmp.name)

    def tearDown(self):
        """Remove it."""
        self._tmp.cleanup()

    def write(self, rel: str, text: str) -> None:
        """One file, exact text (no newline translation), UTF-8."""
        path = self.root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(text.encode("utf-8"))


def ref(adapter: str, path: str, *, source: bool = False, locale: str = "de") -> base.ResourceRef:
    """A ref as discover() would give it."""
    return base.ResourceRef(adapter, path, "en" if source else locale, "en" if source else locale, source)


class AdapterLineTests(_Temp):
    """Each format points at the key itself."""

    def test_arb_key_not_its_metadata_or_a_value(self):
        """``title`` is named first as a value and in ``@title``; the line is the key's own. CRLF and BOM."""
        lines = ['{', '  "@@locale": "de",', '  "intro": "title",', '  "@title": {"description": "x"},',
                 '  "title": "Titel",', '  "caf\\u00e9": "Kaffee"', '}', '']
        self.write("app_de.arb", BOM + "\r\n".join(lines))
        found = arb.ADAPTER.key_lines(self.root, ref("arb", "app_de.arb"))
        self.assertEqual((found["title"], found["intro"]), (5, 3))
        # Written with an escape, read as the decoded key.
        self.assertEqual(found["café"], 6)
        self.assertNotIn("absent", found)

    def test_nested_same_leaf_under_two_parents(self):
        """``a.title`` and ``b.title`` each get their own line; lone CR line breaks count."""
        text = '{\r  "a": {\r    "title": "A"\r  },\r  "b": {\r    "title": "B"\r  }\r}\r'
        self.write("de.json", text)
        found = vscode_en_json.ADAPTER.key_lines(self.root, ref("vscode_en_json", "de.json"))
        self.assertEqual(found, {"a.title": 3, "b.title": 6})

    def test_package_nls_both_value_forms(self):
        """Plain and ``{message, comment}`` values point at the key; LF file."""
        text = ('{\n  "cmd.open": "Öffnen",\n  "cmd.save": {\n    "message": "Speichern",\n'
                '    "comment": ["cmd.open"]\n  }\n}\n')
        self.write("package.nls.de.json", text)
        found = vscode_nls.ADAPTER.key_lines(self.root, ref("vscode_nls", "package.nls.de.json"))
        self.assertEqual(found, {"cmd.open": 2, "cmd.save": 3})

    def test_static_json_pointer_and_array_item(self):
        """An object member points at its name, an array item at itself."""
        text = '{\n  "items": [\n    "first",\n    {\n      "title": "T"\n    }\n  ]\n}\n'
        self.write("data_de.json", text)
        found = static_json.ADAPTER.key_lines(self.root, ref("static_json", "data_de.json"))
        self.assertEqual(found, {"/items/0": 3, "/items/1/title": 5})

    def test_ts_registry_source_and_bundle(self):
        """A registry key's line in the TS file (repeat: the first); a bundle key by its English text."""
        source = ("// 'x.open': 'not this one'\r\nexport const S = {\r\n  'x.open': 'Open ' +\r\n"
                  "    'file',\r\n  close: 'Close',\r\n  'x.open': 'Open file',\r\n};\r\n")
        self.write("src/strings.ts", source)
        self.write("l10n/bundle.l10n.de.json", '{\n  "Close": "Schließen",\n  "Open file": "Datei öffnen"\n}\n')
        found = ts_registry.ADAPTER.key_lines(self.root, ref("ts_registry", "src/strings.ts", source=True))
        self.assertEqual(found, {"x.open": 3, "close": 5})
        bundle = ts_registry.ADAPTER.key_lines(self.root, ref("ts_registry", "l10n/bundle.l10n.de.json"))
        self.assertEqual(bundle, {"Close": 2, "Open file": 3})

    def test_duplicate_json_key_stops_the_read(self):
        """A JSON file with a key twice cannot say which line is meant: it is refused, as read refuses it."""
        self.write("app_de.arb", '{\n  "a": "1",\n  "a": "2"\n}\n')
        with self.assertRaises(base.AdapterReadError):
            arb.ADAPTER.key_lines(self.root, ref("arb", "app_de.arb"))


class HealthLineTests(_Temp):
    """Rows of the project check carry the line, or null."""

    def test_judged_pair_lines_and_missing_file(self):
        """A finding's key gets its line; a missing text and a missing language file get null."""
        self.write("app_en.arb", json.dumps({"hello": "Hello {name}", "bye": "Bye", "gone": "Gone"}, indent=2))
        self.write("app_de.arb", json.dumps({"bye": "Tschüss", "hello": "Hallo", "extra": "X"}, indent=2))
        cfg = {"source": "app_en.arb", "pattern": "app_{file_tag}.arb", "locales": ["de", "fr"]}
        res = catalogs._Resource(_resource(cfg), arb, *_split(arb.discover(self.root, cfg)))
        english = {}

        def english_of(r, source):
            """English entries, read once."""
            return english.setdefault(source.path, arb.read(self.root, source, source))

        out = catalogs.Catalogs()
        for target in res.targets:
            result = catalogs._judge(res, res.sources[0], target, self.root, _config(), english_of, {},
                                     catalogs.oldchecks.OldChecks(()), {})
            out.pairs.append(catalogs.PairResult("app", target.path, target.locale, result, target))
        rows = document._rows(out, frozenset(), {})
        by = {(r["locale"], r["key"], r["kind"]): r for r in rows}
        self.assertEqual(by[("de", "hello", "placeholder_changed")]["line"], 3)
        self.assertEqual(by[("de", "hello", "placeholder_changed")]["file"], "app_de.arb")
        self.assertIsNone(by[("de", "gone", "missing")]["line"])
        # The French file does not exist: every row names it, none has a line.
        french = [r for r in rows if r["locale"] == "fr"]
        self.assertTrue(french)
        self.assertEqual({(r["file"], r["line"]) for r in french}, {("app_fr.arb", None)})
        self.assertEqual(catalogs.extra_keys(out), [{"resource": "app_de.arb", "locale": "de", "key": "extra",
                                                     "file": "app_de.arb", "line": 4}])

    def test_stored_result_without_lines_reads_as_null(self):
        """A result stored by an older hub has no lines: null, not an error."""
        pair = catalogs.PairResult("app", "app_de.arb", "de", {"findings": [], "old_findings": [],
                                                                "missing": [], "extra": ["old"]})
        row = document._row(pair, "k", "garbage", "warning", [], "E", "V", "", False, {})
        self.assertEqual((row["file"], row["line"]), ("app_de.arb", None))
        judged = catalogs.Catalogs(pairs=[pair])
        self.assertIsNone(catalogs.extra_keys(judged)[0]["line"])


class GateLineTests(_Temp):
    """catalog-check items carry the line of the bytes the gate judged."""

    def test_failing_missing_orphan_lines(self):
        """Broken value: its line; missing key: null; orphan: its line."""
        project = wp.make_project(self.root, {"a": "Open {0}", "b": "Save", "c": "Close"},
                                  {"de": {"z": "Alt", "b": "Speichern", "a": "Öffnen"}})
        missing, orphans = [], []
        items = bl.scan(project, missing=missing, orphans=orphans)
        self.assertEqual([(i.key, i.at_line) for i in items], [("a", 4)])
        self.assertEqual([(m.key, m.at_line) for m in missing], [("c", None)])
        self.assertEqual([(o.key, o.at_line) for o in orphans], [("z", 2)])

    def test_staged_bytes_give_the_line(self):
        """With --staged the line comes from the index copy, not the working tree."""
        project = wp.make_project(self.root, {"a": "Open {0}"}, {"de": {"a": "Öffnen {0}"}})
        staged = {"l10n/bundle.l10n.de.json": wp.dump({"x": "1", "y": "2", "a": "Öffnen"}, crlf=True)}

        def read(rel):
            """Staged bytes, else the working tree."""
            return staged.get(rel, (Path(project.root) / rel).read_bytes())

        items = bl.scan(project, reader=read)
        self.assertEqual([(i.key, i.at_line) for i in items], [("a", 4)])

    def test_repeated_key_line_in_the_named_file(self):
        """A key two registries define points at the last file, the one the report line names."""
        root = self.root / "ext"
        self.root = root
        self.write("src/strings-a.ts", "export const A = { 'x.open': 'Open' };\n")
        self.write("src/strings-b.ts", "export const B = {\n  other: 'Other',\n  'x.open': 'Open',\n};\n")
        self.write("l10n/bundle.l10n.de.json", '{"Open": "Öffnen", "Other": "Andere"}')
        cfg = {"schema": "project-config.v1", "name": "ext", "locales": ["de"],
               "resources": [{"name": "reg", "adapter": "ts_registry", "registries": "src/strings-*.ts",
                              "pattern": "l10n/bundle.l10n.{file_tag}.json"}]}
        self.write(".saropa-translate/config.json", json.dumps(cfg))
        project = ProjectRef.load(root, "ext", backup_root=root.parent / "backups")
        repeated: list = []
        bl.scan(project, duplicates=repeated)
        self.assertEqual([(d.key, d.paths[-1], d.at_line) for d in repeated], [("x.open", "src/strings-b.ts", 3)])


def _split(refs):
    """(sources, targets) of a discover() list."""
    return [r for r in refs if r.is_source], [r for r in refs if not r.is_source]


def _resource(cfg: dict):
    """A configured resource named ``app`` with *cfg*."""
    from hub.project_config import Resource  # noqa: PLC0415 - only these tests build one by hand

    return Resource(name="app", adapter="arb", locales=tuple(cfg["locales"]), cfg=cfg)


def _config():
    """A project config with no exceptions (nothing English on purpose, nothing identical allowed)."""
    from unittest import mock  # noqa: PLC0415

    config = mock.Mock()
    config.english_only_ok.return_value = False
    config.identical_ok.return_value = False
    config.parity_exception.return_value = False
    config.dnt_terms = ()
    return config


if __name__ == "__main__":
    unittest.main()
