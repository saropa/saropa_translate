"""Catalog files and the per-catalog scope (``hub.site.catalogs``).

Why these tests: the catalog bytes must equal what the site writes (sorted, two-space indent, raw UTF-8, no final
newline), with the line ending controlled by the hub and never by the platform; a refresh must be idempotent and
rewrite only what changed; the dry run must say what would change and write nothing; an empty extraction must never
erase a stored catalog; folder-style pages resolve to ``<folder>/index.html``; and the scope default leaves out the
big article catalog, refuses the redirect pages and honors include, exclude, only and all.
"""
from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

# Cache isolation first (repo rule), then the hub test environment.
_SHARED = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(_SHARED / "i18n" / "tests"))
import _isolation  # noqa: E402,F401
import _hub_env  # noqa: E402,F401  (after _isolation)
import _site_synth  # noqa: E402

from hub.site import catalogs  # noqa: E402
from hub.site.keys import make_key  # noqa: E402
from hub.site.sources import SiteExtractError  # noqa: E402


class CatalogTests(unittest.TestCase):
    """Extraction, bytes, plan and refresh on the synthetic site."""

    def setUp(self):
        """A fresh synthetic site per test."""
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root, self.cfg = _site_synth.make_site(self._tmp.name)

    def _disk(self, stem: str) -> bytes:
        """Bytes of a stored catalog."""
        return catalogs.catalog_path(self.root, self.cfg, stem).read_bytes()

    def test_folder_style_page_source_path(self):
        """features/ is served from <wwwroot>/features/index.html; a flat page from <stem>.html."""
        self.assertEqual(catalogs.source_path(self.root, self.cfg, "features"), self.root / "wwwroot/features/index.html")
        self.assertEqual(catalogs.source_path(self.root, self.cfg, "about"), self.root / "wwwroot/about.html")

    def test_extract_all_pages_and_sources(self):
        """Pages and data catalogs come out keyed by make_key."""
        out = catalogs.extract_all(self.root, self.cfg, ["index", "features", "articles-preview"])
        self.assertIn(make_key("Welcome home"), out["index"])
        self.assertEqual(set(out["features"].values()), {"All features"})
        self.assertIn(make_key("English content"), out["articles-preview"])

    def test_missing_page_is_a_plain_error(self):
        """A page that is not on disk names the stem and the path."""
        (self.root / "wwwroot/about.html").unlink()
        with self.assertRaises(SiteExtractError) as ctx:
            catalogs.extract_stem(self.root, self.cfg, "about")
        self.assertEqual(ctx.exception.key, "site_extract.page_missing")
        self.assertIn("about.html", str(ctx.exception))

    def test_unknown_and_hard_excluded_stem(self):
        """An unknown stem lists the valid ones; a redirect page is refused with its own sentence."""
        with self.assertRaises(SiteExtractError) as unknown:
            catalogs.extract_stem(self.root, self.cfg, "zzz")
        self.assertEqual(unknown.exception.key, "site_extract.unknown_stem")
        with self.assertRaises(SiteExtractError) as hard:
            catalogs.extract_stem(self.root, self.cfg, "terms")
        self.assertEqual(hard.exception.key, "site_extract.hard_excluded")

    def test_bytes_match_the_site_rule(self):
        """Text equals json.dumps(ensure_ascii=False, indent=2, sort_keys=True): no final newline, raw UTF-8, LF for a new file."""
        cat = {"b": "caf\u00e9", "a": "x"}
        path, changed = catalogs.write_catalog(self.root, self.cfg, "index", cat)
        self.assertTrue(changed)
        expected = json.dumps(cat, ensure_ascii=False, indent=2, sort_keys=True).encode("utf-8")
        self.assertEqual(path.read_bytes(), expected)
        self.assertNotIn(b"\r", expected)
        self.assertFalse(path.read_bytes().endswith(b"\n"))

    def test_write_is_idempotent(self):
        """A second write of the same catalog changes nothing and does not touch the file."""
        cat = {"a": "x"}
        catalogs.write_catalog(self.root, self.cfg, "index", cat)
        path = catalogs.catalog_path(self.root, self.cfg, "index")
        before = path.stat().st_mtime_ns
        self.assertEqual(catalogs.write_catalog(self.root, self.cfg, "index", cat), (path, False))
        self.assertEqual(path.stat().st_mtime_ns, before)

    def test_crlf_file_keeps_crlf(self):
        """An existing CRLF catalog is rewritten with CRLF (no whole-file diff); a LF one stays LF."""
        path = catalogs.catalog_path(self.root, self.cfg, "index")
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(catalogs.render_text({"a": "old"}).replace("\n", "\r\n").encode("utf-8"))
        catalogs.write_catalog(self.root, self.cfg, "index", {"a": "new"})
        data = path.read_bytes()
        self.assertEqual(data.count(b"\r\n"), data.count(b"\n"))
        self.assertIn(b'"new"', data)
        path.write_bytes(catalogs.render_text({"a": "old"}).encode("utf-8"))
        catalogs.write_catalog(self.root, self.cfg, "index", {"a": "new"})
        self.assertNotIn(b"\r", path.read_bytes())

    def test_line_ending_alone_is_not_a_change(self):
        """The same catalog stored with CRLF counts as unchanged and is not rewritten."""
        path = catalogs.catalog_path(self.root, self.cfg, "index")
        path.parent.mkdir(parents=True, exist_ok=True)
        raw = catalogs.render_text({"a": "x"}).replace("\n", "\r\n").encode("utf-8")
        path.write_bytes(raw)
        self.assertFalse(catalogs.write_catalog(self.root, self.cfg, "index", {"a": "x"})[1])
        self.assertEqual(path.read_bytes(), raw)

    def test_mixed_endings_become_lf(self):
        """A file that is only partly CRLF is not treated as CRLF."""
        self.assertFalse(catalogs._uses_crlf(b"{\r\n  \"a\": 1,\n  \"b\": 2\n}"))
        self.assertTrue(catalogs._uses_crlf(b"{\r\n}"))

    def test_plan_reports_added_removed_and_writes_nothing(self):
        """The dry run counts keys, lists added and removed, and leaves the folder as it was."""
        stale = {"stale00000001": "Gone text", make_key("Welcome home"): "Welcome home"}
        catalogs.write_catalog(self.root, self.cfg, "index", stale)
        before = self._disk("index")
        [item] = catalogs.plan(self.root, self.cfg, ["index"])
        self.assertEqual(item.removed, ("stale00000001",))
        self.assertIn(make_key("Hello [[a]]big[[/a]] world."), item.added)
        self.assertTrue(item.changed and item.exists)
        self.assertEqual(item.count, len(catalogs.extract_stem(self.root, self.cfg, "index")))
        self.assertEqual(self._disk("index"), before)
        [fresh] = catalogs.plan(self.root, self.cfg, ["about"])
        self.assertFalse(fresh.exists)
        self.assertFalse(catalogs.catalog_path(self.root, self.cfg, "about").exists())

    def test_refresh_writes_only_changed_and_is_idempotent(self):
        """First refresh writes everything; the second writes nothing; one page edit rewrites one catalog."""
        stems = ["index", "about", "features"]
        first = catalogs.refresh(self.root, self.cfg, stems)
        self.assertTrue(all(p.written for p in first))
        self.assertFalse(any(p.written for p in catalogs.refresh(self.root, self.cfg, stems)))
        _site_synth.write(self.root, "wwwroot/about.html", "<html><body><h1>About them</h1></body></html>")
        third = {p.stem: p for p in catalogs.refresh(self.root, self.cfg, stems)}
        self.assertEqual([s for s, p in third.items() if p.written], ["about"])
        self.assertEqual((len(third["about"].added), len(third["about"].removed)), (1, 1))

    def test_empty_extraction_never_erases_a_catalog(self):
        """A carousel with no features file is empty; the stored carousel catalog survives and the plan says so."""
        catalogs.refresh(self.root, self.cfg, ["features-carousel"])
        stored = self._disk("features-carousel")
        (self.root / "wwwroot/data/features.json").unlink()
        [item] = catalogs.refresh(self.root, self.cfg, ["features-carousel"])
        self.assertTrue(item.skipped_empty)
        self.assertFalse(item.written or item.changed)
        self.assertEqual(self._disk("features-carousel"), stored)

    def test_unreadable_stored_catalog_is_a_plain_error(self):
        """A damaged stored file names the path and says to fix or delete it."""
        path = catalogs.catalog_path(self.root, self.cfg, "index")
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b"{not json")
        with self.assertRaises(SiteExtractError) as ctx:
            catalogs.write_catalog(self.root, self.cfg, "index", {"a": "x"})
        self.assertEqual(ctx.exception.key, "site_extract.catalog_unreadable")


class ScopeTests(unittest.TestCase):
    """The per-catalog scope (d)."""

    def setUp(self):
        """The synthetic site's config."""
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        _root, self.cfg = _site_synth.make_site(self._tmp.name)

    def test_default_is_all_minus_default_exclude(self):
        """The default leaves out articles-generated and keeps everything else, sorted."""
        scope = catalogs.resolve_scope(self.cfg)
        self.assertNotIn("articles-generated", scope)
        self.assertEqual(scope, sorted(set(self.cfg.all_stems) - {"articles-generated"}))

    def test_include_all_and_include(self):
        """include_all and include bring the excluded catalog back."""
        self.assertIn("articles-generated", catalogs.resolve_scope(self.cfg, include_all=True))
        self.assertIn("articles-generated", catalogs.resolve_scope(self.cfg, include=["articles-generated"]))

    def test_exclude(self):
        """exclude removes a catalog from the default."""
        self.assertNotIn("about", catalogs.resolve_scope(self.cfg, exclude=["about"]))

    def test_only_names_exactly(self):
        """only replaces the selection."""
        self.assertEqual(catalogs.resolve_scope(self.cfg, only=["about", "features"]), ["about", "features"])

    def test_carousel_rides_with_its_page(self):
        """Selecting the homepage selects the carousel; exclude can still drop it."""
        self.assertEqual(catalogs.resolve_scope(self.cfg, only=["index"]), ["features-carousel", "index"])
        self.assertEqual(catalogs.resolve_scope(self.cfg, only=["index"], exclude=["features-carousel"]), ["index"])
        self.assertNotIn("features-carousel", catalogs.resolve_scope(self.cfg, only=["about"]))

    def test_hard_excluded_refused_in_every_mode(self):
        """A redirect page is refused with the plain error however it is named."""
        for kwargs in ({"include": ["terms"]}, {"only": ["terms"]}, {"exclude": ["terms"]}):
            with self.subTest(kwargs=kwargs), self.assertRaises(SiteExtractError) as ctx:
                catalogs.resolve_scope(self.cfg, **kwargs)
            self.assertEqual(ctx.exception.key, "site_extract.hard_excluded")
            self.assertIn("terms", str(ctx.exception))

    def test_unknown_and_empty(self):
        """An unknown name lists the valid catalogs; an empty result is refused."""
        with self.assertRaises(SiteExtractError) as unknown:
            catalogs.resolve_scope(self.cfg, include=["nope"])
        self.assertEqual(unknown.exception.key, "site_extract.unknown_stem")
        with self.assertRaises(SiteExtractError) as empty:
            catalogs.resolve_scope(self.cfg, only=["about"], exclude=["about"])
        self.assertEqual(empty.exception.key, "site_extract.scope_empty")


if __name__ == "__main__":
    unittest.main()
