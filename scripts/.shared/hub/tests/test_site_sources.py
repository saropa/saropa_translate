"""The JSON/data extractors of ``hub.site.sources`` (emergency, articles, previews, carousel).

Why these tests: each generated catalog must hold exactly the strings the site's own extractors found, keyed with
the one key function; the inputs are read from the project config; a Python data table is read without running the
site's code; the "English content" note is always present; and every failure is a typed, plain error, never an
empty catalog that would erase a stored one. A synthetic site (never the real one) carries the inputs; the last
class checks the real saropa.com values when the folder exists, against the site's own extractors loaded by path.
"""
from __future__ import annotations

import copy
import importlib.util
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

from hub.site import config, sources  # noqa: E402
from hub.site.keys import make_key  # noqa: E402


class SourcesTests(unittest.TestCase):
    """Extraction from the synthetic site."""

    def setUp(self):
        """A fresh synthetic site per test."""
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root, self.cfg = _site_synth.make_site(self._tmp.name)

    def _with(self, **sections):
        """The site config with generator sections replaced (None removes one)."""
        raw = {"catalog_dir": "i18n/catalogs", "tm_dir": "i18n/tm", "site_base": "https://example.test",
               "pages": dict(self.cfg.pages), "generated_stems": list(self.cfg.generated_stems),
               "extra_catalogs": list(self.cfg.extra_catalogs), "generators": copy.deepcopy(dict(self.cfg.generators))}
        for name, value in sections.items():
            if value is None:
                raw["generators"].pop(name)
            else:
                raw["generators"][name] = value
        return config.parse(raw)

    def test_sample_sections_cover_all_sources(self):
        """The shared sample names the four sources, each with a stem."""
        self.assertTrue(_site_synth.sample_matches_shape())
        self.assertTrue(all("stem" in v for v in sources.sample_sections().values()))

    def test_emergency_reads_python_json_and_maps(self):
        """Type labels and descriptions, JSON templates, callout copy and alt text, reader labels and maps; keys by make_key."""
        cat = sources.extract_emergency(self.root, self.cfg)
        expected = ["Fire", "Fire brigade and wildfire response", "Gas Emergency", "Gas leak response",
                    "Emergency numbers in {name}", "Home", "In the app, numbers appear on their own.",
                    "In the app, calling info appears.", "A screenshot of calling", "Updated:", "View as Markdown",
                    "Copy link", "Link copied"]
        self.assertEqual(cat, dict(sorted((make_key(x), x) for x in expected)))
        self.assertEqual(list(cat), sorted(cat))

    def test_emergency_slug_is_not_copy(self):
        """The url slug of a service type is structural and never extracted."""
        self.assertNotIn(make_key("fire"), sources.extract_emergency(self.root, self.cfg))

    def test_emergency_computed_value_is_refused(self):
        """A table built by code (not plain data) stops with a plain error; the site's code is never run."""
        _site_synth.write(self.root, "py/slugs.py", 'TYPE_META = dict(FIRE=("a", "b", "c"))\n')
        with self.assertRaises(sources.SiteExtractError) as ctx:
            sources.extract_emergency(self.root, self.cfg)
        self.assertEqual(ctx.exception.key, "site_extract.literal_unreadable")
        self.assertIn("TYPE_META", str(ctx.exception))

    def test_emergency_missing_name(self):
        """A table name the file does not assign names the name and the file."""
        _site_synth.write(self.root, "py/slugs.py", "OTHER = 1\n")
        with self.assertRaises(sources.SiteExtractError) as ctx:
            sources.extract_emergency(self.root, self.cfg)
        self.assertEqual(ctx.exception.key, "site_extract.literal_missing")

    def test_articles_protect_attribution_and_skip_code(self):
        """Article text is extracted; the quote attribution and the code block are not."""
        cat = sources.extract_articles(self.root, self.cfg)
        texts = set(cat.values())
        self.assertIn("First article", texts)
        self.assertIn("Plain paragraph here.", texts)
        self.assertFalse(any("Jane Example" in x for x in texts))
        self.assertFalse(any("code sample" in x for x in texts))

    def test_articles_missing_folder_stops(self):
        """A wrong articles folder is an error, never an empty catalog."""
        cfg = self._with(articles={"stem": "articles-generated", "articles_dir": "nope"})
        with self.assertRaises(sources.SiteExtractError) as ctx:
            sources.extract_articles(self.root, cfg)
        self.assertEqual(ctx.exception.key, "site_extract.source_missing")

    def test_previews_fields_intros_and_note(self):
        """Titles, subtitles and intros (blank ones dropped) and the English note, sorted."""
        cat = sources.extract_previews(self.root, self.cfg)
        self.assertEqual(set(cat.values()), {"A title", "A subtitle", "Second", "An intro line", "English content"})

    def test_previews_note_survives_without_listing(self):
        """The note stays when the listing file is not built yet; the intros are simply absent."""
        (self.root / "wwwroot/data/articles.json").unlink()
        cat = sources.extract_previews(self.root, self.cfg)
        self.assertIn(make_key("English content"), cat)
        self.assertNotIn(make_key("An intro line"), cat)

    def test_previews_note_comes_from_config(self):
        """A config can word the note; it is still always present."""
        section = {**self.cfg.generator("previews"), "english_content_note": "Contenu anglais"}
        cat = sources.extract_previews(self.root, self._with(previews=section))
        self.assertIn(make_key("Contenu anglais"), cat)

    def test_previews_empty_note_refused(self):
        """An empty note would drop the never-fall-back string; the config is refused."""
        section = {**self.cfg.generator("previews"), "english_content_note": " "}
        with self.assertRaises(sources.SiteExtractError) as ctx:
            sources.extract_previews(self.root, self._with(previews=section))
        self.assertEqual(ctx.exception.key, "site_extract.section_invalid")

    def test_previews_missing_scraped_stops(self):
        """No scraped list means no titles: an error, not a catalog holding only the note."""
        (self.root / "wwwroot/data/articles-scraped.json").unlink()
        with self.assertRaises(sources.SiteExtractError) as ctx:
            sources.extract_previews(self.root, self.cfg)
        self.assertEqual(ctx.exception.key, "site_extract.source_missing")

    def test_previews_curly_quotes_named(self):
        """A listing corrupted with curly quotes gets its own plain error."""
        _site_synth.write(self.root, "wwwroot/data/articles.json", '[{\u201cintro\u201d: \u201cx\u201d}]')
        with self.assertRaises(sources.SiteExtractError) as ctx:
            sources.extract_previews(self.root, self.cfg)
        self.assertEqual(ctx.exception.key, "site_extract.curly_quotes")

    def test_carousel_masks_inline_tags_and_drops_non_copy(self):
        """Inline tags become [[a]] placeholders; a value with no letter ("42") is not copy."""
        cat = sources.extract_carousel(self.root, self.cfg)
        self.assertEqual(set(cat.values()), {"Section one", "Intro [[a]]bold[[/a]] end", "Card", "Card title",
                                             "Alt text", "Shot"})

    def test_carousel_missing_file_is_empty(self):
        """The features file is a build output; absent gives no strings (the refresh never blanks a stored catalog)."""
        (self.root / "wwwroot/data/features.json").unlink()
        self.assertEqual(sources.extract_carousel(self.root, self.cfg), {})

    def test_carousel_fields_override(self):
        """The config can narrow the fields read."""
        section = {**self.cfg.generator("carousel"), "fields": {"section": ["title"], "feature": [], "screenshot": []}}
        cat = sources.extract_carousel(self.root, self._with(carousel=section))
        self.assertEqual(set(cat.values()), {"Section one"})

    def test_section_validation_lists_every_problem(self):
        """A bad section names each wrong key, its stem and unknown keys, in one error."""
        bad = {"stem": "nope", "scraped": "/abs/path", "typo": 1}
        with self.assertRaises(sources.SiteExtractError) as ctx:
            sources.extract_previews(self.root, self._with(previews=bad))
        text = str(ctx.exception)
        self.assertEqual(ctx.exception.key, "site_extract.section_invalid")
        for part in ("stem", "scraped", "typo"):
            self.assertIn(part, text)

    def test_path_escape_refused(self):
        """A path leaving the project is refused."""
        section = {**self.cfg.generator("carousel"), "features": "../outside.json"}
        self.assertTrue(sources.section_problems(self._with(carousel=section), "carousel"))

    def test_source_name_for_stem(self):
        """A data stem maps to its source; a page stem to None."""
        self.assertEqual(sources.source_name_for_stem(self.cfg, "articles-preview"), "previews")
        self.assertIsNone(sources.source_name_for_stem(self.cfg, "index"))


SITE = Path(r"D:\src\saropa.com")


@unittest.skipUnless((SITE / "scripts/modules/i18n/i18n_extract_emergency.py").is_file(),
                     "the real site is not on this PC")
class RealSiteSourcesTests(unittest.TestCase):
    """saropa.com's own sample sections give the catalogs the site's stored files hold."""

    def test_emergency_matches_stored_catalog(self):
        """The emergency catalog equals the site's stored emergency-generated file, read with the sample section."""
        import json
        stored = json.loads((SITE / "scripts/modules/i18n/i18n_data/catalogs/emergency-generated.en.json")
                            .read_text(encoding="utf-8"))
        cfg = config.parse({
            "catalog_dir": "scripts/modules/i18n/i18n_data/catalogs", "tm_dir": "tm", "site_base": "https://saropa.com",
            "pages": {"index": ""}, "generated_stems": ["emergency-generated"],
            "generators": {"emergency": sources.sample_sections()["emergency"]}})
        self.assertEqual(sources.extract_emergency(SITE, cfg), stored)


if __name__ == "__main__":
    unittest.main()
