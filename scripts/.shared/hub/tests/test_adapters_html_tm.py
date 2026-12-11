"""Read side of the saropa.com hash-keyed TM (WS05 task 4).

Why these tests: saropa.com English is spread over extracted catalogs and
each locale's values live in one TM file with provenance beside it. Pinned:
one English ref per catalog from the configured glob; entries carry the TM
value and provenance; keys only in the TM (orphans) are not entries; a
missing provenance file is allowed but a broken one stops; an empty glob
stops (never "no English").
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
from unittest import mock  # noqa: E402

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

from hub.adapters import _catalog, html_tm  # noqa: E402

CFG = {"catalogs": "i18n_data/catalogs/*.json", "pattern": "i18n_data/tm/{file_tag}.json",
       "locales": ["de", "pt-BR"], "file_tags": {"pt-BR": "pt-br"}}


class HtmlTmTests(unittest.TestCase):
    """Hash-keyed TM reading."""

    root = FIXTURES / "html_tm"

    def setUp(self):
        """Discover refs from the fixture config."""
        self.sources, self.locales = refs_of(html_tm, self.root, CFG)
        self.home = next(s for s in self.sources if s.path.endswith("page_home.json"))
        self.about = next(s for s in self.sources if s.path.endswith("page_about.json"))

    def test_discover_catalogs(self):
        """Every catalog file is an English ref, sorted."""
        self.assertEqual([s.path for s in self.sources],
                         ["i18n_data/catalogs/page_about.json", "i18n_data/catalogs/page_home.json"])
        self.assertEqual(self.locales["pt-BR"].path, "i18n_data/tm/pt-br.json")

    def test_values_and_provenance(self):
        """TM values with provenance as text (engine) or compact JSON (record)."""
        home = by_key(html_tm.read(self.root, self.locales["de"], self.home))
        self.assertEqual(home["h1a2b3"].english, "Welcome to [[a]]Saropa[[/a]]")
        self.assertEqual(home["h1a2b3"].value, "Willkommen bei [[a]]Saropa[[/a]]")
        self.assertEqual(home["h1a2b3"].meta["provenance"], "qwen3_8b")
        self.assertIsNone(home["h4c5d6"].value)
        self.assertNotIn("provenance", home["h4c5d6"].meta)
        about = by_key(html_tm.read(self.root, self.locales["de"], self.about))
        self.assertEqual(json.loads(about["h7e8f9"].meta["provenance"])["engine"], "manual")
        self.assertEqual(home["h1a2b3"].profile, "html_tm")

    def test_orphans_not_entries(self):
        """A TM key no catalog holds is not an entry of any catalog."""
        keys = {e.key for s in self.sources for e in html_tm.read(self.root, self.locales["de"], s)}
        self.assertNotIn("horphan", keys)

    def test_no_provenance_file(self):
        """pt-br has no .prov.json: values read, no provenance meta."""
        home = by_key(html_tm.read(self.root, self.locales["pt-BR"], self.home))
        self.assertEqual(home["h4c5d6"].value, "Leia o guia")
        self.assertNotIn("provenance", home["h4c5d6"].meta)

    def test_broken_provenance_stops(self):
        """An unparsable provenance file stops the read."""
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "p"
            shutil.copytree(self.root, root)
            (root / "i18n_data/tm/de.prov.json").write_text("{", encoding="utf-8")
            sources, locales = refs_of(html_tm, root, CFG)
            with self.assertRaises(base.AdapterReadError):
                html_tm.read(root, locales["de"], sources[0])

    def test_empty_glob_stops(self):
        """No catalog matches: MissingResourceError from discover."""
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(base.MissingResourceError):
                html_tm.discover(Path(tmp), CFG)

    def test_provenance_path(self):
        """The provenance file sits beside the TM file."""
        self.assertEqual(html_tm.provenance_path("i18n_data/tm/de.json"), "i18n_data/tm/de.prov.json")
        with self.assertRaises(base.AdapterConfigError):
            html_tm.provenance_path("i18n_data/tm/de.txt")


class EnglishCacheTests(unittest.TestCase):
    """English files are parsed once however many languages read them, within a size limit."""

    def test_many_catalogs_are_each_parsed_once_across_languages(self):
        """Twelve catalogs and three languages: every English file is parsed once, not once per language."""
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "i18n_data" / "catalogs").mkdir(parents=True)
            (root / "i18n_data" / "tm").mkdir()
            for n in range(12):
                (root / "i18n_data" / "catalogs" / f"p{n}.json").write_text(json.dumps({f"k{n}": f"Page {n}"}), "utf-8")
            for tag in ("de", "fr", "ja"):
                (root / "i18n_data" / "tm" / f"{tag}.json").write_text(json.dumps({"k0": tag}), "utf-8")
            sources, locales = refs_of(html_tm, root, {**CFG, "locales": ["de", "fr", "ja"], "file_tags": {}})
            parsed: list[str] = []
            real = _catalog.JsonDoc.parse

            def counting(data, label):
                """The real parse, noting which file it was asked for."""
                parsed.append(label)
                return real(data, label)

            with mock.patch.object(_catalog.JsonDoc, "parse", side_effect=counting):
                for ref in locales.values():
                    for source in sources:
                        html_tm.read(root, ref, source)
            english = [label for label in parsed if "catalogs" in label]
            self.assertEqual(len(english), 12)

    def test_the_cache_stays_within_its_size_and_still_hits_when_not_everything_fits(self):
        """Three files, room for two, read in the same order again and again: the two kept are reused."""
        files = [json.dumps({"k": str(n) * 20}).encode() for n in range(3)]
        now = [0.0]
        cache = _catalog._SourceCache(len(files[0]) * 2, clock=lambda: now[0])
        first = [cache.parse(data, str(n)) for n, data in enumerate(files)]
        again = [cache.parse(data, str(n)) for n, data in enumerate(files)]
        self.assertEqual([a is b for a, b in zip(first, again)], [True, True, False])
        self.assertLessEqual(cache.used, cache.budget)

    def test_idle_files_make_room_and_an_edited_file_replaces_itself(self):
        """A file unused for a while is dropped for a new one; a changed file is parsed afresh, counted once."""
        files = [json.dumps({"k": str(n) * 20}).encode() for n in range(3)]
        now = [0.0]
        cache = _catalog._SourceCache(len(files[0]) * 2, clock=lambda: now[0])
        old = cache.parse(files[0], "a")
        cache.parse(files[1], "b")
        now[0] += _catalog._IDLE_SECONDS
        cache.parse(files[2], "c")
        self.assertEqual(list(cache._docs), ["b", "c"])
        self.assertIsNot(cache.parse(files[0], "c"), old)
        self.assertEqual(cache.used, len(files[1]) + len(files[0]))


if __name__ == "__main__":
    unittest.main()
