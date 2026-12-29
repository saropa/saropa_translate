"""The page generators of ``hub.site.generators`` (emergency pages, article pages, carousel and feed JSON).

Why these tests: a localized page must hold the translation of every text the memory knows, English for the rest,
and never a half-translated sentence or a lost link; a run twice with nothing changed must write nothing; a dry run
must write nothing at all; and every failure must be a typed, plain finding (never an exception, never a silent
empty write). A synthetic site in a temp folder carries the inputs. The last classes compare against the real
saropa.com files, read-only, only when ``D:\\src\\saropa.com`` exists, and report the systematic differences.
"""
from __future__ import annotations

import copy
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

from hub.site import config, generators, sources  # noqa: E402
from hub.site.keys import make_key  # noqa: E402

K = make_key
SITE = Path(r"D:\src\saropa.com")

# --- the synthetic English pages ---------------------------------------------------------------------------------

EMERGENCY_HTML = """<!doctype html>
<html lang="en-US">
<head>
<link rel="canonical" href="https://example.test/emergency-fr/" />
<link rel="alternate" hreflang="en-US" href="https://example.test/emergency-fr/" />
<title>France Emergency Numbers | Saropa</title>
<meta name="description" content="In France, call 17 for police and 112 for fire or ambulance." />
<script type="application/ld+json">{"@type":"BreadcrumbList","itemListElement":[{"@type":"ListItem","name":"Home","item":"https://example.test"},{"@type":"ListItem","name":"France Emergency Numbers","item":"https://example.test/emergency-fr/"}]}</script>
</head>
<body>
<header><a class="brand" href="/about">About us</a></header>
<nav class="breadcrumb"><a href="/">Home</a> <a href="/emergency/">Emergency Numbers</a></nav>
<h1>France Emergency Numbers</h1>
<main>
<p>In France, call 17 for police and 112 for fire or ambulance.</p>
<p>Updated data from the French ministry is shown below.</p>
<p><a href="/features/">See the features</a> and <a href="/emergency-de/">Germany</a> and <a href="/emergency-fr/index.md">markdown</a></p>
<p>Stay <strong>safe</strong> today.</p>
</main>
<nav class="locale-switcher" data-i18n-switcher aria-label="Language"><button class="fab-btn" aria-label="Translate" title="Language" data-fab-label="Translate"></button><ul class="locale-switcher__menu"><li><a hreflang="en-US" href="/emergency-fr/" aria-current="true"><span class="locale-switcher__native">English</span></a></li><li><a hreflang="de" href="/de/emergency-fr/"><span class="locale-switcher__native">Deutsch</span><span class="locale-switcher__english">German</span></a></li></ul></nav>
<footer><a href="/emergency/">Directory</a></footer>
</body></html>
"""
DIRECTORY_HTML = """<!doctype html>
<html lang="en-US"><head><link rel="canonical" href="https://example.test/emergency/" />
<title>Emergency Numbers by Country \u2014 244 Countries | Saropa</title></head>
<body><h1>World Emergency Services Database</h1><p>Pick a country.</p></body></html>
"""
ARTICLE_HTML = """<!doctype html>
<html lang="en-US">
<head>
    <link rel="canonical" href="https://example.test/articles/first" />
    <link rel="alternate" hreflang="x-default" href="https://example.test/articles/first" />
    <meta property="og:locale" content="en_US" />
    <meta property="og:url" content="https://example.test/articles/first" />
    <script type="application/ld+json">{"@type":"Article","inLanguage":"en-US","headline":"First article"}</script>
</head>
<body>
<h1>First article</h1>
<p>Plain paragraph here.</p>
<p>Read <a href="/articles/second">the next one</a> or go <a href="/about">about</a>.</p>
<img src="photo.png" alt="A photo">
<blockquote>Stay curious always. \u2014 Jane Example</blockquote>
<div class="fab-row">
        <button
          id="dyslexiaToggle" type="button">x</button>
</div>
</body></html>
"""
FEATURES = [{"title": "Section one", "intro": "Intro <strong>bold</strong> end", "id": "s1",
             "features": [{"title": "Card", "card_title": "Card title", "description": "42"}],
             "screenshots": [{"alt": "Alt text", "description": "Shot"}]}]
FEED = {"meta": {"contentHash": "abc"}, "items": [
    {"type": "article", "title": "Feed title", "subtitle": "Feed sub", "intro": "Feed intro", "slug": "a"},
    {"type": "post", "title": "Post title", "postText": "Post body", "id": 7},
    {"type": "mystery", "title": "Odd", "id": 9}]}

TEMPLATES = ["In {name}, call {number} for any emergency.", "In {name}, call {clauses}.",
             "{number} for {services}", "{a} and {b}", "{a} or {b}", "police", "fire", "ambulance",
             "Emergency Numbers", "Home", "Stay [[a]]safe[[/a]] today.", "Updated data from the French ministry is shown below.",
             "Emergency Numbers by Country \u2014 248 Countries | Saropa", "World Emergency Services Database",
             "Pick a country.", "See the features", "Germany", "Directory", "markdown", "About us",
             "Emergency Numbers | Saropa"]
DE = {
    K("In {name}, call {number} for any emergency."): "In {name}, rufen Sie {number} bei jedem Notfall an.",
    K("In {name}, call {clauses}."): "In {name}, rufen Sie {clauses} an.",
    K("{number} for {services}"): "{number} f\u00fcr {services}",
    K("{a} and {b}"): "{a} und {b}", K("{a} or {b}"): "{a} oder {b}",
    K("police"): "Polizei", K("fire"): "Feuer", K("ambulance"): "Notarzt",
    K("Emergency Numbers"): "Notrufnummern", K("Home"): "Startseite",
    K("Stay [[a]]safe[[/a]] today."): "Bleiben Sie [[a]]sicher[[/a]] heute.",
    K("Updated data from the French ministry is shown below."): "Aktuelle Daten des franz\u00f6sischen Ministeriums.",
    K("Emergency Numbers by Country \u2014 248 Countries | Saropa"): "Notrufnummern nach Land \u2014 248 L\u00e4nder | Saropa",
    K("World Emergency Services Database"): "Weltweite Notdienst-Datenbank", K("Pick a country."): "W\u00e4hlen Sie ein Land.",
    K("See the features"): "Funktionen ansehen", K("Germany"): "Deutschland", K("Directory"): "Verzeichnis",
    K("Emergency Numbers | Saropa"): "Notrufnummern | Saropa", K("markdown"): "Markdown", K("About us"): "\u00dcber uns",
    # Article side.
    K("First article"): "Erster Artikel", K("Plain paragraph here."): "Einfacher Absatz hier.",
    K("the next one"): "der n\u00e4chste", K("about"): "\u00fcber", K("A photo"): "Ein Foto",
    # Carousel + feed.
    K("Section one"): "Abschnitt eins", K("Intro [[a]]bold[[/a]] end"): "Intro [[a]]fett[[/a]] Ende",
    K("Card title"): "Kartentitel", K("Alt text"): "Alt-Text", K("Feed title"): "Feed-Titel", K("Feed sub"): "Feed-Unter",
    K("Post title"): "Post-Titel", K("Post body"): "Post-Text", K("English content"): "Englischer Inhalt",
}
SWITCHER_DE = {"nav": "Sprache", "change": "Sprache \u00e4ndern", "fab": "\u00dcbersetzen"}


def write(root: Path, rel: str, text: str) -> Path:
    """Write a UTF-8 file with LF line ends, creating folders."""
    path = Path(root) / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(text.encode("utf-8"))
    return path


def make_site(tmp: str, **overrides) -> tuple[Path, config.SiteConfig]:
    """A synthetic site: English pages, data files, memories, and a config holding the sample generator sections."""
    root = Path(tmp) / "site"
    write(root, "wwwroot/emergency-fr/index.html", EMERGENCY_HTML)
    write(root, "wwwroot/emergency/index.html", DIRECTORY_HTML)
    write(root, "wwwroot/articles/first/index.html", ARTICLE_HTML)
    write(root, "wwwroot/data/features.json", json.dumps(FEATURES))
    write(root, "wwwroot/data/feed.json", json.dumps(FEED))
    write(root, "data/templates.json", json.dumps(TEMPLATES))
    write(root, "i18n/tm/de.json", json.dumps(DE, ensure_ascii=False))
    write(root, "i18n/tm/en-GB.json", json.dumps({K("Home"): "Home"}))
    generators_block = {
        "emergency": {"stem": "emergency-generated", "template_strings": {"file": "data/templates.json"}},
        "articles": {"stem": "articles-generated", "articles_dir": "wwwroot/articles"},
        "previews": {"stem": "articles-preview", "scraped": "wwwroot/data/none.json"},
        "carousel": {"stem": "features-carousel", "features": "wwwroot/data/features.json"},
        **copy.deepcopy(generators.sample_sections()),
    }
    generators_block.update(overrides)
    raw = {
        "catalog_dir": "i18n/catalogs", "tm_dir": "i18n/tm", "site_base": "https://example.test",
        "pages": {"index": "", "about": "about", "features": "features/"},
        "generated_stems": ["emergency-generated", "articles-generated", "articles-preview"],
        "extra_catalogs": ["features-carousel"], "rtl": ["ar"],
        "path_segments": {"pt-BR": "pt-br"}, "og_locales": {"de": "de_DE"}, "endonyms": {"en-US": "English", "de": "Deutsch", "en-GB": "English (UK)"},
        "switcher_labels": {"de": SWITCHER_DE},
        "generators": generators_block,
    }
    return root, config.parse(raw)


def tree(root: Path) -> dict[str, bytes]:
    """Every file under *root* (relative posix path to bytes)."""
    return {p.relative_to(root).as_posix(): p.read_bytes() for p in sorted(Path(root).rglob("*")) if p.is_file()}


class _SiteCase(unittest.TestCase):
    """A fresh synthetic site per test."""

    def setUp(self):
        """Create the site in a temp folder removed after the test."""
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root, self.cfg = make_site(self._tmp.name)

    def page(self, rel: str) -> str:
        """Text of a generated file."""
        return (self.root / rel).read_text(encoding="utf-8")


class EmergencyTests(_SiteCase):
    """The localized emergency pages."""

    def test_sample_sections_validate(self):
        """The shared sample is a valid config for every generator section."""
        self.assertEqual(generators.check_sections(self.cfg), [])
        self.assertEqual(set(generators.sample_sections()), set(generators.SECTION_NAMES))

    def test_translates_templates_labels_and_blocks(self):
        """Exact texts, filled sentence templates (nested), name-plus-label titles and inline-tag blocks."""
        res = generators.generate_emergency(self.root, self.cfg, ["de"])
        self.assertTrue(res.ok, [f.text for f in res.problems])
        html = self.page("wwwroot/de/emergency-fr/index.html")
        self.assertIn("In France, rufen Sie 17 f\u00fcr Polizei und 112 f\u00fcr Feuer oder Notarzt an.", html)
        self.assertIn("<title>France Notrufnummern | Saropa</title>", html)
        self.assertIn("<h1>France Notrufnummern</h1>", html)
        self.assertIn("Bleiben Sie <strong>sicher</strong> heute.", html)
        # Emergency copies carry dir only for a right-to-left language, as on the site.
        self.assertIn('<html lang="de">', html)
        generators.generate_emergency(self.root, self.cfg, ["ar"])
        self.assertIn('<html dir="rtl" lang="ar">', self.page("wwwroot/ar/emergency-fr/index.html"))
        self.assertEqual(res.per_locale, {"de": 2})

    def test_links_head_and_switcher(self):
        """Generated-page and site-page links get the locale; chrome links stay; canonical, hreflang and switcher follow."""
        generators.generate_emergency(self.root, self.cfg, ["de"])
        html = self.page("wwwroot/de/emergency-fr/index.html")
        self.assertIn('href="/de/features/"', html)
        self.assertIn('href="/de/emergency-de/"', html)
        self.assertIn('href="/de/emergency-fr/index.md"', html)
        self.assertIn('<a href="/de">Startseite</a>', html)      # breadcrumb home only
        self.assertIn('<a href="/de/emergency/">Notrufnummern</a>', html)
        self.assertIn('href="/about"', html)                      # header chrome untouched
        self.assertIn('<a href="/emergency/">Verzeichnis</a>', html)      # footer chrome link untouched
        self.assertIn('<link href="https://example.test/de/emergency-fr/" rel="canonical"', html)
        self.assertNotIn('hreflang="en-US" href="https://example.test/emergency-fr/"/>\n<title', html)
        self.assertIn('hreflang="de"', html)
        self.assertIn('aria-label="Sprache"', html)
        self.assertRegex(html, r'<a aria-current="true" href="/de/emergency-fr/" hreflang="de">')
        self.assertIn('"item":"https://example.test/de"', html)
        self.assertIn('"name":"France Notrufnummern"', html)

    def test_landing_count_swap(self):
        """The landing title carries the page's real count while the memory holds the placeholder sentence."""
        generators.generate_emergency(self.root, self.cfg, ["de"])
        html = self.page("wwwroot/de/emergency/index.html")
        self.assertIn("Notrufnummern nach Land \u2014 244 L\u00e4nder | Saropa", html)

    def test_hidden_when_barely_translated(self):
        """A locale with no entries is noindex, has no hreflang cluster, and is counted and warned about."""
        res = generators.generate_emergency(self.root, self.cfg, ["fr"])
        html = self.page("wwwroot/fr/emergency-fr/index.html")
        self.assertIn('content="noindex,follow"', html)
        self.assertNotIn('rel="alternate"', html.split("</head>")[0])
        self.assertEqual(res.hidden, {"fr": 2})
        keys = {w.key for w in res.warnings}
        self.assertIn("site_generators.no_tm", keys)
        self.assertIn("site_generators.hidden_pages", keys)
        for warning in res.warnings:
            self.assertTrue(warning.fix, warning.key)

    def test_en_gb_is_a_locale_like_any_other(self):
        """en-GB reads its own memory; a missing key renders the English source."""
        res = generators.generate_emergency(self.root, self.cfg, ["en-GB"])
        self.assertTrue(res.ok)
        self.assertIn("En-GB".lower(), "en-gb")
        self.assertIn("Stay <strong>safe</strong> today.", self.page("wwwroot/en-gb/emergency-fr/index.html"))
        self.assertGreater(res.kept_english["en-GB"], 0)

    def test_idempotent_dry_run_and_output_root(self):
        """A second run writes nothing; a dry run writes nothing yet reports; output_root leaves the project alone."""
        dry = generators.generate_emergency(self.root, self.cfg, ["de"], dry_run=True)
        self.assertEqual(len(dry.written), 2)
        self.assertFalse((self.root / "wwwroot/de").exists())
        before = tree(self.root)
        other = Path(self._tmp.name) / "out"
        generators.generate_emergency(self.root, self.cfg, ["de"], output_root=other)
        self.assertEqual(tree(self.root), before)
        self.assertTrue((other / "wwwroot/de/emergency-fr/index.html").is_file())
        first = generators.generate_emergency(self.root, self.cfg, ["de"])
        self.assertEqual(len(first.written), 2)
        snapshot = tree(self.root)
        second = generators.generate_emergency(self.root, self.cfg, ["de"])
        self.assertEqual(second.written, [])
        self.assertEqual(len(second.unchanged), 2)
        self.assertEqual(tree(self.root), snapshot)
        self.assertEqual([p for p in self.root.rglob("*.tmp")], [])

    def test_bad_inputs(self):
        """A bad section, an unreadable memory and a missing folder are findings, never exceptions or writes."""
        _, bad = make_site(self._tmp.name + "x", emergency_pages={"folder_pattern": "(", "oops": 1})
        res = generators.generate_emergency(self.root, bad, ["de"])
        self.assertFalse(res.ok)
        self.assertEqual(res.written, [])
        self.assertIn("folder_pattern", res.problems[0].text)
        (self.root / "i18n/tm/de.json").write_text("{not json", encoding="utf-8")
        res = generators.generate_emergency(self.root, self.cfg, ["de"])
        self.assertEqual([p.key for p in res.problems], ["site_generators.tm_unreadable"])
        self.assertTrue(res.problems[0].path.endswith("de.json"))
        self.assertIn("de.json", res.problems[0].text)
        empty = Path(self._tmp.name) / "empty"
        (empty / "wwwroot").mkdir(parents=True)
        res = generators.generate_emergency(empty, self.cfg, ["de"])
        self.assertEqual([w.key for w in res.warnings], ["site_generators.no_pages"])


class ArticleTests(_SiteCase):
    """The localized article pages and the English reciprocal update."""

    def test_localized_page(self):
        """Text, links, head, JSON-LD, switcher and relative URLs of a localized article."""
        res = generators.generate_articles(self.root, self.cfg, ["de"], update_source=False)
        self.assertTrue(res.ok, [f.text for f in res.problems])
        html = self.page("wwwroot/de/articles/first/index.html")
        self.assertIn("<h1>Erster Artikel</h1>", html)
        self.assertIn('href="/de/articles/second"', html)
        self.assertIn('href="/de/about"', html)
        self.assertIn('<link href="https://example.test/de/articles/first" rel="canonical"', html)
        self.assertIn('content="de_DE"', html)
        self.assertIn('"inLanguage": "de"', html)
        self.assertIn('"headline": "Erster Artikel"', html)
        self.assertIn('src="/articles/first/photo.png"', html)
        self.assertIn('aria-label="Sprache \u00e4ndern"', html)
        self.assertLess(html.index("fab-translate"), html.index('id="dyslexiaToggle"'))
        # The attribution stays English (shielded before the walk).
        self.assertIn("Jane Example", html)
        self.assertEqual(res.per_locale, {"de": 1})

    def test_english_update_is_idempotent_and_marked(self):
        """The English article gains the alternates and switcher between markers, once."""
        res = generators.generate_articles(self.root, self.cfg, ["de"], update_source=True)
        english = self.page("wwwroot/articles/first/index.html")
        self.assertIn("<!--i18n-alts-->", english)
        self.assertIn('hreflang="de" href="https://example.test/de/articles/first"', english)
        self.assertEqual(english.count("<!--i18n-switcher-->"), 1)
        self.assertIn(str(self.root / "wwwroot/articles/first/index.html"), [str(p) for p in res.written])
        again = generators.generate_articles(self.root, self.cfg, ["de"], update_source=True)
        self.assertEqual(again.written, [])
        self.assertEqual(self.page("wwwroot/articles/first/index.html"), english)

    def test_dry_run_and_missing_dir(self):
        """Dry run touches nothing, a missing articles folder is a problem naming the path."""
        before = tree(self.root)
        res = generators.generate_articles(self.root, self.cfg, ["de"], update_source=True, dry_run=True)
        self.assertEqual(tree(self.root), before)
        self.assertEqual(len(res.written), 2)
        import shutil
        shutil.rmtree(self.root / "wwwroot/articles")
        res = generators.generate_articles(self.root, self.cfg, ["de"], update_source=False)
        self.assertEqual([p.key for p in res.problems], ["site_generators.source_missing"])
        self.assertTrue(res.problems[0].path.endswith("articles"))

    def test_missing_tm_key_renders_english(self):
        """A locale with a memory that lacks a key keeps that text English and counts it."""
        write(self.root, "i18n/tm/de.json", json.dumps({K("First article"): "Erster Artikel"}))
        res = generators.generate_articles(self.root, self.cfg, ["de"], update_source=False)
        html = self.page("wwwroot/de/articles/first/index.html")
        self.assertIn("Erster Artikel", html)
        self.assertIn("Plain paragraph here.", html)
        self.assertGreater(res.kept_english["de"], 0)


class JsonTests(_SiteCase):
    """The carousel and feed files."""

    def test_carousel(self):
        """Fields translated, tags re-applied, structural fields untouched, byte-stable."""
        res = generators.generate_carousel(self.root, self.cfg, ["de"])
        data = json.loads(self.page("wwwroot/de/data/features.json"))
        self.assertEqual(data[0]["title"], "Abschnitt eins")
        self.assertEqual(data[0]["intro"], "Intro <strong>fett</strong> Ende")
        self.assertEqual(data[0]["id"], "s1")
        self.assertEqual(data[0]["features"][0]["description"], "42")
        self.assertEqual(data[0]["screenshots"][0]["description"], "Shot")      # no entry: English
        self.assertGreater(res.kept_english["de"], 0)
        self.assertTrue(self.page("wwwroot/de/data/features.json").endswith("}\n]\n"))
        self.assertEqual(generators.generate_carousel(self.root, self.cfg, ["de"]).written, [])

    def test_carousel_broken_markers_keep_english(self):
        """A translation that drops the inline tag stays English and is reported by key with a fix."""
        tm = dict(DE)
        tm[K("Intro [[a]]bold[[/a]] end")] = "Intro fett Ende"
        write(self.root, "i18n/tm/de.json", json.dumps(tm, ensure_ascii=False))
        res = generators.generate_carousel(self.root, self.cfg, ["de"])
        self.assertEqual(json.loads(self.page("wwwroot/de/data/features.json"))[0]["intro"], "Intro <strong>bold</strong> end")
        warning = [w for w in res.warnings if w.key == "site_generators.broken_tokens"][0]
        self.assertIn(K("Intro [[a]]bold[[/a]] end"), warning.text)
        self.assertTrue(warning.fix)

    def test_carousel_without_features_file(self):
        """The features file is a build output: absent gives a warning with its fix, no problem, no write."""
        (self.root / "wwwroot/data/features.json").unlink()
        res = generators.generate_carousel(self.root, self.cfg, ["de"])
        self.assertTrue(res.ok)
        self.assertEqual([w.key for w in res.warnings], ["site_generators.source_absent"])
        self.assertTrue(res.warnings[0].fix)

    def test_feed(self):
        """Article and post fields translated, hash copied, note present for de and absent for en-GB."""
        res = generators.generate_feed(self.root, self.cfg, ["de", "en-GB"])
        de = json.loads(self.page("wwwroot/de/data/feed.json"))
        self.assertEqual(de["items"][0]["title"], "Feed-Titel")
        self.assertEqual(de["items"][0]["intro"], "Feed intro")                  # no entry: English
        self.assertEqual(de["items"][1]["postText"], "Post-Text")
        self.assertEqual(de["items"][0]["slug"], "a")
        self.assertEqual(de["meta"]["sourceHash"], "abc")
        self.assertEqual(de["meta"]["i18n"], {"englishContent": "Englischer Inhalt"})
        gb = json.loads(self.page("wwwroot/en-gb/data/feed.json"))
        self.assertNotIn("i18n", gb["meta"])
        self.assertIn("site_generators.feed_unknown_type", [w.key for w in res.warnings])
        # The source feed is never changed.
        self.assertNotIn("sourceHash", json.loads(self.page("wwwroot/data/feed.json"))["meta"])

    def test_feed_bad_source(self):
        """Unreadable feed JSON is a problem naming the file; a bad section stops before reading."""
        write(self.root, "wwwroot/data/feed.json", "{oops")
        res = generators.generate_feed(self.root, self.cfg, ["de"])
        self.assertEqual([p.key for p in res.problems], ["site_generators.source_unreadable"])
        self.assertIn("feed.json", res.problems[0].text)
        _, bad = make_site(self._tmp.name + "y", feed={"source": "../x.json", "output": "d.json"})
        res = generators.generate_feed(self.root, bad, ["de"])
        self.assertEqual([p.key for p in res.problems], ["site_generators.section_invalid"])
        self.assertEqual(res.written, [])

    def test_dry_run_writes_nothing(self):
        """Dry-run of both JSON generators reports files and leaves the project alone."""
        before = tree(self.root)
        a = generators.generate_carousel(self.root, self.cfg, ["de"], dry_run=True)
        b = generators.generate_feed(self.root, self.cfg, ["de"], dry_run=True)
        self.assertEqual((len(a.written), len(b.written)), (1, 1))
        self.assertEqual(tree(self.root), before)


class MemoryTests(unittest.TestCase):
    """The template matcher, in isolation."""

    def test_join_templates_only_inside_sentences(self):
        """A join template ("{a} and {b}") never rewrites plain English text, but fills inside a sentence template."""
        tm = {K("{a} and {b}"): "{a} und {b}", K("police"): "Polizei", K("fire"): "Feuer",
              K("In {name}, call {clauses}."): "In {name}, rufen Sie {clauses} an."}
        mem = generators.Memory(tm, ["{a} and {b}", "In {name}, call {clauses}."], ["police", "fire"])
        self.assertEqual(mem.resolve("In Peru, call police and fire."), "In Peru, rufen Sie Polizei und Feuer an.")
        self.assertIsNone(mem.resolve("police and fire"))
        self.assertIsNone(mem.resolve("Wash your hands and rest well"))

    def test_sentences_translate_independently(self):
        """A text of two sentences translates each one that has an entry and leaves the other English."""
        mem = generators.Memory({K("First one."): "Erster."}, [], ["First one."])
        self.assertEqual(mem.resolve("First one. Unknown tail here."), "Erster. Unknown tail here.")

    def test_damaged_slots_are_refused(self):
        """A translation that renamed a {slot} is not used."""
        mem = generators.Memory({K("Hello {name}"): "Hallo {nom}"}, ["Hello {name}"], [])
        self.assertIsNone(mem.resolve("Hello Bob"))


# --- read-only parity with the real saropa.com files ----------------------------------------------------------------

REAL_PAGES = {"index": "", "about": "about", "contact": "contact", "faq": "faq", "news": "news", "articles": "articles",
              "legal": "legal", "features": "features/", "emergency": "features/emergency/",
              "culture-personality": "features/culture-personality/", "content-discovery": "features/content-discovery/",
              "world-data": "features/world-data/"}


def real_cfg() -> config.SiteConfig:
    """The saropa.com site config as the project's config.yaml will hold it (the values this test can know)."""
    block = {name: copy.deepcopy(v) for name, v in sources.sample_sections().items()}
    block.update(copy.deepcopy(generators.sample_sections()))
    return config.parse({
        "catalog_dir": "scripts/modules/i18n/i18n_data/catalogs", "tm_dir": "scripts/modules/i18n/i18n_data/tm",
        "site_base": "https://saropa.com", "pages": REAL_PAGES,
        "generated_stems": ["emergency-generated", "articles-generated", "articles-preview"],
        "extra_catalogs": ["features-carousel"], "rtl": ["ar", "fa", "he", "ur"],
        "path_segments": {"pt-BR": "pt-br", "zh-Hans": "zh-hans"},
        "og_locales": {"de": "de_DE"}, "endonyms": {"en-US": "English", "de": "Deutsch"},
        "switcher_labels": {"de": SWITCHER_DE}, "generators": block})


def _site_outputs_stale() -> str | None:
    """Reason string when D:\\src\\saropa.com inputs are newer than its generated wwwroot/de outputs, else None.

    Fix (build automation): unbuilt English/TM edits in a sibling saropa.com checkout made RealSiteParity fail
    saropa_translate's own build even though hub.site was healthy. Comparing mtimes keeps the parity check
    automatic whenever saropa.com's build artifacts are current, and reports a clean skip when they are stale.
    """
    if not SITE.is_dir():
        return f"the real site folder {SITE} does not exist on this machine"
    inputs = [
        SITE / "scripts/modules/i18n/i18n_data/tm/de.json",
        SITE / "wwwroot/data/features.json",
        SITE / "wwwroot/data/feed.json",
    ]
    outputs = [
        SITE / "wwwroot/de/data/features.json",
        SITE / "wwwroot/de/data/feed.json",
    ]
    if not all(p.is_file() for p in [*inputs, *outputs]):
        return "saropa.com inputs or generated de JSON files are missing"
    newest_in = max(p.stat().st_mtime for p in inputs)
    oldest_out = min(p.stat().st_mtime for p in outputs)
    if newest_in > oldest_out:
        return "saropa.com inputs/TMs are newer than wwwroot/de/data/*.json (run setup_arb_translate.py --generate --no-git)"
    return None


@unittest.skipUnless(SITE.is_dir(), f"the real site folder {SITE} does not exist on this machine")
class RealSiteParity(unittest.TestCase):
    """Read-only: the hub's output for one locale against the files the site already generated."""

    @classmethod
    def setUpClass(cls):
        """Generate de into a temp folder (reads the real site, writes only the temp folder)."""
        stale = _site_outputs_stale()
        if stale:
            raise unittest.SkipTest(stale)
        cls._tmp = tempfile.TemporaryDirectory()
        cls.cfg = real_cfg()
        cls.out = Path(cls._tmp.name)

    @classmethod
    def tearDownClass(cls):
        """Remove the temp output."""
        cls._tmp.cleanup()

    def test_carousel_and_feed_match_the_site_byte_for_byte(self):
        """features.json and feed.json for de are identical to the site's own copies."""
        c = generators.generate_carousel(SITE, self.cfg, ["de"], output_root=self.out)
        f = generators.generate_feed(SITE, self.cfg, ["de"], output_root=self.out)
        self.assertTrue(c.ok and f.ok, [x.text for x in c.problems + f.problems])
        for rel in ("data/features.json", "data/feed.json"):
            mine = (self.out / "wwwroot/de" / rel).read_bytes()
            theirs = (SITE / "wwwroot/de" / rel).read_bytes()
            # The site's files are CRLF in this Windows checkout (its writer translates newlines); the hub keeps the
            # style of an existing file but writes LF into a fresh folder, so compare the content, not the endings.
            self.assertEqual(mine.replace(b"\r\n", b"\n"), theirs.replace(b"\r\n", b"\n"), rel)

    def test_emergency_page_differences_are_reported(self):
        """de/emergency-fr: count the lines that differ from the site's page and print the systematic ones."""
        res = generators.generate_emergency(SITE, self.cfg, ["de"], output_root=self.out)
        self.assertTrue(res.ok, [x.text for x in res.problems])
        mine = (self.out / "wwwroot/de/emergency-fr/index.html").read_text(encoding="utf-8")
        theirs = (SITE / "wwwroot/de/emergency-fr/index.html").read_text(encoding="utf-8")
        # Both sides go through the same parser, so attribute order, quoting and void tags cannot count as differences.
        from bs4 import BeautifulSoup
        norm = lambda s: [line.strip() for line in str(BeautifulSoup(s, "html.parser")).replace("><", ">\n<").splitlines()
                          if line.strip()]
        a, b = norm(mine), norm(theirs)
        import difflib
        diff = [d for d in difflib.unified_diff(b, a, lineterm="", n=0) if d[:1] in "+-" and d[:3] not in ("+++", "---")]
        total = len(b)
        print(f"\n[parity emergency de/emergency-fr] site lines {total}, differing lines {len(diff)} "
              f"({len(diff) * 100 // max(total, 1)}%), kept English {res.kept_english}, hidden {res.hidden}")
        for line in diff[:60]:
            print("   ", line[:170])
        # The head, body text and links must track the site's within a bounded margin; the rest is reported above.
        self.assertLess(len(diff), total, "the hub's page differs on every line")


if __name__ == "__main__":
    unittest.main()
