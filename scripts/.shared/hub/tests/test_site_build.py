"""The page build, the publish gate and the sitemap (``hub.site.build``, ``hub.site.coverage``, ``hub.site.seo``).

Why these tests: a localized page must be the English page with only its text swapped and its search-engine
identity (lang, dir, canonical, hreflang cluster, og:locale, inLanguage) made its own, and the build must be safe to
run any time. Pinned here on a synthetic mini site in a temp folder:

* lang and dir (RTL for Arabic), self canonical, the hreflang cluster of PUBLISHED languages plus x-default and the
  source aliases, og:locale, og:url and JSON-LD inLanguage and copy;
* links rewritten to the same language, relative URLs re-anchored by page depth, runtime asset folders at the root;
* the switcher with curated labels, the marker blocks in the English pages and the switcher-only pages (listed and
  by prefix), the legal notice and the English-content note taken from the config;
* a translation whose markup tokens do not match keeps English, counted and warned about, never a broken page;
* a second run writes nothing (bytes compared), a dry run writes nothing, a failed write is a problem;
* the gate: 0.89 does not ship and 0.90 does, failed English fallbacks do not count and brand-only English does, a
  language below the bar is reported with how far it is and what to do, a named language below the bar builds and is
  reported, a language with no file is refused without force, and a ready language is never dropped from a cluster;
* the sitemap lists ready languages only, keeps recorded dates and is byte-stable;
* parity with the real saropa.com pages (skipped when the site is absent).
"""
from __future__ import annotations

import ast
import json
import re
import sys
import tempfile
import unittest
from pathlib import Path

# Cache isolation first (repo rule), then the hub test environment.
_SHARED = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(_SHARED / "i18n" / "tests"))
import _isolation  # noqa: E402,F401
import _hub_env  # noqa: E402,F401  (after _isolation)

from bs4 import BeautifulSoup  # noqa: E402

from hub.site import build, config, coverage, page_config, seo  # noqa: E402
from hub.site.extract import extract_catalog  # noqa: E402
from hub.site.keys import make_key  # noqa: E402

BASE = "https://example.test"
SWITCHER_DE = {"nav": "Sprache", "change": "Sprache ändern", "fab": "Übersetzen"}
SWITCHER_AR = {"nav": "اللغة", "change": "تغيير اللغة", "fab": "ترجمة"}

INDEX_HTML = """<!doctype html>
<html lang="en-US">
<head>
<meta charset="utf-8">
<title>Home page</title>
<meta name="description" content="A short description of the site.">
<meta property="og:locale" content="en_US">
<meta property="og:url" content="https://example.test">
<link rel="canonical" href="https://example.test" />
<link rel="alternate" hreflang="x-default" href="https://example.test" />
<link rel="icon" href="img/favicon.png" />
<script type="application/ld+json">{"@type": "WebSite", "inLanguage": "en-US", "name": "Home page", "url": "https://example.test"}</script>
</head>
<body>
<div class="fab-row">
<button id="dyslexiaToggle" type="button">Dyslexia</button>
</div>
<h1>The <span class="hero">superpower</span> you need.</h1>
<p>Welcome to the home page.</p>
<img src="img/a.png" alt="A picture of a dog" srcset="img/a.png 1x, img/b.png 2x">
<img src="scripts/app/shot.png" alt="">
<a href="/about">About us</a>
<a href="/features/">Features</a>
<a href="/about#team">Team</a>
<a href="https://other.example/x">Elsewhere</a>
<a href="#top">Top</a>
</body>
</html>
"""

ABOUT_HTML = """<!doctype html>
<html lang="en-US">
<head>
<title>About</title>
<link rel="canonical" href="https://example.test/about" />
<link rel="alternate" hreflang="x-default" href="https://example.test/about" />
</head>
<body>
<div class="fab-row"><button id="dyslexiaToggle" type="button">Dyslexia</button></div>
<p>Contact <a href="mailto:a@b.test">us</a> today.</p>
<p>We make a Saropa thing.</p>
</body>
</html>
"""

FEATURES_HTML = """<!doctype html>
<html lang="en-US">
<head>
<title>Features</title>
<link rel="canonical" href="https://example.test/features/" />
<link rel="alternate" hreflang="x-default" href="https://example.test/features/" />
</head>
<body>
<div class="fab-row"><button id="dyslexiaToggle" type="button">Dyslexia</button></div>
<img src="../img/a.png" alt="">
<div class="features-group__landing-link"><a href="/articles/one">Read the article</a></div>
<div class="features-group__landing-link"><a href="/about">Read about us</a></div>
</body>
</html>
"""

LEGAL_HTML = """<!doctype html>
<html lang="en-US">
<head>
<title>Legal</title>
<link rel="canonical" href="https://example.test/legal" />
<link rel="alternate" hreflang="x-default" href="https://example.test/legal" />
</head>
<body>
<main><div class="legal-policy-tabs__bar">Tabs</div><p>The terms apply.</p></main>
</body>
</html>
"""

SWITCHER_ONLY_HTML = """<!doctype html>
<html><head><title>Gone</title></head>
<body>
<div class="fab-row">
<button id="dyslexiaToggle" type="button">Dyslexia</button>
</div>
</body></html>
"""


def site_config_raw() -> dict:
    """The ``site`` block of the synthetic site: four pages, German and Arabic, the page_build section."""
    page_build = {
        "hreflang_aliases": {"en-US": "en"},
        "language_names": {"de": "German", "ar": "Arabic"},
        "brand_terms": ["Saropa"],
        "legal_disclaimer": {
            "stem": "legal",
            "message": "This page is machine translated into {language}. Only the {english_link} is binding. "
                       "Contact {contact_link}.",
            "english_link_text": "English version", "contact_email": "legal@example.test",
            "insert_before_class": "legal-policy-tabs__bar", "container_id": "legal-policy-tabs",
        },
        "features_note": {"stem": "features", "text": "English content", "link_prefix": "/articles/"},
        "sitemap": {
            "output": "wwwroot/sitemap-pages.xml", "localized_stems": ["index", "about", "features", "news"],
            "news_stem": "news", "english_only": [["/conduct", "2026-03-20"]],
            "page_globs": [{"glob": "dev/*/log/**/index.html", "skip_marker": "fallback-page"}],
        },
    }
    return {
        "wwwroot": "wwwroot", "site_base": BASE, "catalog_dir": "i18n/catalogs", "tm_dir": "i18n/tm",
        "pages": {"index": "", "about": "about", "features": "features/", "legal": "legal", "news": "news"},
        "rtl": ["ar"], "og_locales": {"de": "de_DE", "ar": "ar_SA"},
        "endonyms": {"en-US": "English", "en-GB": "English (UK)", "de": "Deutsch", "ar": "العربية"},
        "switcher_labels": {"de": SWITCHER_DE, "ar": SWITCHER_AR},
        "switcher_only": {"pages": ["404.html"], "prefixes": ["dev/*/log/"]},
        "min_publish_coverage": 0.90,
        "generators": {"page_build": page_build},
    }


def write(path: Path, text: str) -> Path:
    """Create a file (and its folders) with LF text."""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(text.encode("utf-8"))
    return path


def make_site(tmp: str) -> tuple[Path, config.SiteConfig]:
    """The synthetic site folder and its parsed config."""
    root = Path(tmp) / "site"
    www = root / "wwwroot"
    write(www / "index.html", INDEX_HTML)
    write(www / "about.html", ABOUT_HTML)
    write(www / "features" / "index.html", FEATURES_HTML)
    write(www / "legal.html", LEGAL_HTML)
    write(www / "news.html", "<!doctype html><html><head><title>News</title></head><body><p>Latest news here.</p></body></html>\n")
    write(www / "404.html", SWITCHER_ONLY_HTML)
    write(www / "dev" / "x" / "log" / "index.html", SWITCHER_ONLY_HTML)
    return root, config.parse(site_config_raw())


def pool_of(root: Path, cfg: config.SiteConfig) -> dict[str, str]:
    """The page pool of the site as the gate reads it."""
    return coverage.page_pool(root, cfg)


def write_tm(root: Path, cfg: config.SiteConfig, tag: str, prefix: str, overrides: dict[str, str] | None = None,
             skip: int = 0, prov: dict | None = None) -> dict[str, str]:
    """A TM for *tag* that translates every pool text as ``prefix + english`` (tokens kept), leaving *skip* words
    of texts untranslated (the last ones), with *overrides* by English text and an optional made-by file."""
    pool = pool_of(root, cfg)
    tm = {k: prefix + v for k, v in pool.items()}
    for english, value in (overrides or {}).items():
        tm[make_key(english)] = value
    left = skip
    for key in list(tm):
        if left <= 0:
            break
        n = coverage.words(pool[key])
        if n <= left:
            del tm[key]
            left -= n
    write(root / cfg.tm_dir / f"{tag}.json", json.dumps(tm, ensure_ascii=False, indent=2))
    if prov is not None:
        write(root / cfg.tm_dir / f"{tag}.prov.json", json.dumps(prov))
    return tm


def parse(path: Path) -> BeautifulSoup:
    """A written page as a soup."""
    return BeautifulSoup(path.read_bytes().decode("utf-8"), "html.parser")


def hreflangs(soup: BeautifulSoup) -> list[tuple[str, str]]:
    """The ``(hreflang, href)`` pairs of a page's head, in order."""
    return [(link["hreflang"], link["href"]) for link in soup.head.find_all("link", attrs={"hreflang": True})]


class BuildPagesTests(unittest.TestCase):
    """Localized pages on the synthetic site, German and Arabic complete."""

    def setUp(self) -> None:
        """A fresh site with full German and Arabic TMs; the German h1 and one broken Arabic value are overridden."""
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root, self.cfg = make_site(self._tmp.name)
        self.www = self.root / "wwwroot"
        write_tm(self.root, self.cfg, "de", "DE ", {
            "The [[a]]superpower[[/a]] you need.": "Die [[a]]Superkraft[[/a]] die Sie brauchen.",
            "Home page": "Startseite",
            "A short description of the site.": "Eine kurze Beschreibung.",
            "English content": "Englischer Inhalt",
        })
        write_tm(self.root, self.cfg, "ar", "AR ", {
            # Close token missing: the markup no longer matches the English, so this block must stay English.
            "Contact [[a]]us[[/a]] today.": "اتصل [[a]]بنا اليوم.",
        })

    def run_build(self, **kw):
        """Build German and Arabic for every page with the source updated."""
        return build.build_pages(self.root, self.cfg, kw.pop("locales", ["de", "ar"]), kw.pop("stems", None),
                                 update_source=kw.pop("update_source", True), **kw)

    def test_lang_dir_canonical_cluster_og_inlanguage(self) -> None:
        """The head identity of a localized page is its own, and the cluster lists the published languages only."""
        result = self.run_build()
        self.assertEqual(result.problems, [], [p.message for p in result.problems])
        de = parse(self.www / "de" / "index.html")
        ar = parse(self.www / "ar" / "index.html")
        self.assertEqual((de.html["lang"], de.html["dir"]), ("de", "ltr"))
        self.assertEqual((ar.html["lang"], ar.html["dir"]), ("ar", "rtl"))
        self.assertEqual(de.find("link", rel="canonical")["href"], f"{BASE}/de/")
        # The cluster: x-default, source, its alias, then each published language in order.
        expected = [("x-default", BASE), ("en-US", BASE), ("en", BASE), ("ar", f"{BASE}/ar/"), ("de", f"{BASE}/de/")]
        self.assertEqual(hreflangs(de), expected)
        self.assertEqual(hreflangs(ar), expected)
        self.assertEqual(de.find("meta", property="og:locale")["content"], "de_DE")
        self.assertEqual(ar.find("meta", property="og:locale")["content"], "ar_SA")
        self.assertEqual(de.find("meta", property="og:url")["content"], f"{BASE}/de/")
        ld = json.loads(de.find("script", attrs={"type": "application/ld+json"}).string)
        self.assertEqual(ld["inLanguage"], "de")
        # JSON-LD copy reuses the page's translation; the URL passes through verbatim.
        self.assertEqual(ld["name"], "Startseite")
        self.assertEqual(ld["url"], BASE)

    def test_text_attributes_meta_and_inline_markup(self) -> None:
        """Text, attribute and meta units are swapped; the inline span is re-injected around the translated word."""
        self.run_build()
        de = parse(self.www / "de" / "index.html")
        self.assertEqual(de.title.string, "Startseite")
        self.assertEqual(de.find("meta", attrs={"name": "description"})["content"], "Eine kurze Beschreibung.")
        h1 = de.find("h1")
        self.assertEqual(h1.get_text(), "Die Superkraft die Sie brauchen.")
        self.assertEqual(h1.find("span")["class"], ["hero"])
        self.assertEqual(h1.find("span").string, "Superkraft")
        self.assertEqual(de.find("img", src=re.compile("a.png"))["alt"], "DE A picture of a dog")

    def test_links_and_relative_urls(self) -> None:
        """Internal links go to the same language; relative assets are anchored by depth; runtime assets at the root."""
        self.run_build()
        de = parse(self.www / "de" / "index.html")
        # The switcher links are checked in their own test; here only the page body links.
        hrefs = [a["href"] for a in de.body.find_all("a", href=True) if a.find_parent("nav") is None]
        self.assertEqual(hrefs, ["/de/about", "/de/features/", "/de/about#team", "https://other.example/x", "#top"])
        self.assertEqual(de.find("link", rel="icon")["href"], "../img/favicon.png")
        img = de.find("img", alt="DE A picture of a dog")
        self.assertEqual(img["src"], "../img/a.png")
        self.assertEqual(img["srcset"], "../img/a.png 1x, ../img/b.png 2x")
        self.assertEqual(de.find("img", src=re.compile("shot"))["src"], "/scripts/app/shot.png")
        # A folder page's own relative URL already climbs one level; the locale folder adds one more "../".
        folder = parse(self.www / "de" / "features" / "index.html")
        self.assertEqual(folder.find("img")["src"], "../../img/a.png")

    def test_switcher_and_labels(self) -> None:
        """The switcher lists the source and each published language, marks the current one, uses curated labels."""
        self.run_build()
        de = parse(self.www / "de" / "index.html")
        nav = de.find("nav", class_="locale-switcher")
        self.assertEqual(nav["aria-label"], "Sprache")
        self.assertEqual([a["hreflang"] for a in nav.find_all("a")], ["en-US", "ar", "de"])
        self.assertEqual([a["href"] for a in nav.find_all("a")], ["/", "/ar/", "/de/"])
        self.assertEqual([a["hreflang"] for a in nav.find_all("a", attrs={"aria-current": "true"})], ["de"])
        # The English name rides under the native one only when it differs and is configured.
        self.assertIn("German", str(nav))
        self.assertEqual(len(de.find_all("nav", class_="locale-switcher")), 1)
        # It sits before the dyslexia toggle in the floating bar.
        self.assertEqual(de.find(id="dyslexiaToggle").find_previous_sibling().name, "nav")
        ar = parse(self.www / "ar" / "index.html")
        self.assertEqual(ar.find("nav", class_="locale-switcher")["aria-label"], "اللغة")

    def test_english_pages_and_switcher_only_pages(self) -> None:
        """The English page gets marked alternates and a switcher; listed and prefix switcher-only pages get one."""
        result = self.run_build()
        text = (self.www / "index.html").read_text(encoding="utf-8")
        self.assertIn("<!--i18n-alts-->", text)
        self.assertIn('hreflang="de" href="https://example.test/de/"', text)
        self.assertIn("<!--i18n-switcher--><nav", text)
        for rel in ("404.html", "dev/x/log/index.html"):
            page = (self.www / rel).read_text(encoding="utf-8")
            self.assertIn("<!--i18n-switcher-->", page, rel)
            # Switcher-only pages point every language at the homepage.
            self.assertIn('href="/de/"', page, rel)
        kinds = {item.kind for item in result.sources}
        self.assertEqual(kinds, {"source", "switcher_only"})

    def test_notices_from_config(self) -> None:
        """The legal notice and the English-content note come from the config and only on foreign-language pages."""
        self.run_build()
        legal = parse(self.www / "de" / "legal.html")
        notice = legal.find("aside", class_="legal-mt-disclaimer")
        self.assertIsNotNone(notice)
        self.assertIn("machine translated into German", notice.get_text())
        # The link to the binding version stays the English URL (not rewritten to /de/legal).
        self.assertEqual(notice.find("a")["href"], "/legal")
        self.assertIs(notice.next_sibling, legal.find("div", class_="legal-policy-tabs__bar"))
        features = parse(self.www / "de" / "features" / "index.html")
        notes = features.find_all("span", class_="features-group__landing-link-note")
        # Only the link into the configured prefix gets it; its text is the translated config text.
        self.assertEqual([n.string for n in notes], ["Englischer Inhalt"])
        # The English page itself never gets either notice.
        self.assertNotIn("legal-mt-disclaimer", (self.www / "legal.html").read_text(encoding="utf-8"))

    def test_broken_placeholders_keep_english(self) -> None:
        """A translation whose markup tokens do not match keeps the English block, counted and warned about."""
        result = self.run_build()
        ar = parse(self.www / "ar" / "about.html")
        paragraph = ar.find_all("p")[0]
        self.assertEqual(paragraph.get_text(), "Contact us today.")
        self.assertEqual(paragraph.find("a")["href"], "mailto:a@b.test")
        # The other paragraph translated.
        self.assertEqual(ar.find_all("p")[1].get_text(), "AR We make a Saropa thing.")
        about_ar = next(p for p in result.pages if (p.locale, p.stem) == ("ar", "about"))
        self.assertEqual(about_ar.stats.kept_english, 1)
        warning = next(w for w in result.warnings if w.key == "site_build.broken_markup")
        self.assertEqual((warning.locale, warning.stem, warning.path), ("ar", "about", about_ar.path))
        # The warning says what to do, not only what happened.
        self.assertIn("redo", warning.message)
        self.assertEqual(result.by_locale()["ar"]["kept_english"], 1)

    def test_idempotent_and_byte_stable(self) -> None:
        """A second run writes nothing: every output is unchanged and the file list for a commit is empty."""
        first = self.run_build()
        self.assertTrue(first.touched)
        before = {p: p.read_bytes() for p in self.www.rglob("*.html")}
        second = self.run_build()
        self.assertEqual(second.touched, [])
        self.assertEqual(second.would_touch, [])
        self.assertEqual(second.unchanged, len(second.pages) + len(second.sources))
        self.assertEqual({p: p.read_bytes() for p in self.www.rglob("*.html")}, before)

    def test_dry_run_writes_nothing(self) -> None:
        """A dry run reports what would change and creates and edits no file."""
        before = {p: p.read_bytes() for p in self.root.rglob("*") if p.is_file()}
        result = self.run_build(dry_run=True)
        self.assertEqual(result.touched, [])
        self.assertTrue(result.would_touch)
        self.assertEqual({p: p.read_bytes() for p in self.root.rglob("*") if p.is_file()}, before)
        self.assertFalse((self.www / "de").exists())
        self.assertFalse(list(self.root.rglob("*.tmp")))

    def test_crlf_files_keep_their_ending(self) -> None:
        """An existing CRLF output stays CRLF, and a file equal apart from the ending is not rewritten."""
        self.run_build()
        page = self.www / "de" / "about.html"
        page.write_bytes(page.read_bytes().replace(b"\n", b"\r\n"))
        again = self.run_build()
        self.assertEqual(again.touched, [])
        self.assertTrue(page.read_bytes().count(b"\r\n") == page.read_bytes().count(b"\n"))

    def test_unwritable_target_is_a_problem(self) -> None:
        """A path that cannot be written becomes a problem naming the path, and the other files still build."""
        blocker = self.www / "de"
        blocker.write_text("not a folder", encoding="utf-8")
        result = self.run_build(locales=["de", "ar"])
        failed = [p for p in result.problems if p.key == "site_build.write_failed"]
        self.assertTrue(failed)
        self.assertTrue(str(failed[0].path).startswith(str(blocker)))
        self.assertIn("build again", failed[0].message)
        self.assertTrue((self.www / "ar" / "index.html").is_file())

    def test_unknown_stem_and_missing_page(self) -> None:
        """An unknown page name and a missing English page are problems with the fix named."""
        (self.www / "news.html").unlink()
        result = self.run_build(stems=["about", "news", "nope"])
        keys = sorted(p.key for p in result.problems)
        self.assertEqual(keys, ["site_build.page_unreadable", "site_build.unknown_stem"])
        self.assertTrue((self.www / "de" / "about.html").is_file())

    def test_no_update_source_leaves_english_pages(self) -> None:
        """With update_source off the English pages and switcher-only pages are not touched."""
        before = {p: p.read_bytes() for p in self.www.rglob("*.html")}
        result = self.run_build(update_source=False)
        self.assertEqual(result.sources, [])
        for path, data in before.items():
            self.assertEqual(path.read_bytes(), data)

    def test_translation_helpers(self) -> None:
        """The shared lookup helpers keep English for a missing or format-mangled entry."""
        tm = {make_key("Hello {name}"): "Hallo {nom}", make_key("Plain"): "Schlicht"}
        self.assertIsNone(build.usable_translation("Hello {name}", tm))
        self.assertEqual(build.usable_translation("Plain", tm), "Schlicht")
        say = build.translator(tm)
        self.assertEqual((say("Hello {name}"), say("Plain"), say("Unknown")), ("Hello {name}", "Schlicht", "Unknown"))


class GateTests(unittest.TestCase):
    """The publish gate on a one-page site of exactly 100 words."""

    def setUp(self) -> None:
        """A one-page site of ten 10-word paragraphs (tests that need other text rewrite the page)."""
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name) / "site"
        raw = site_config_raw()
        raw["pages"] = {"index": ""}
        raw["generators"]["page_build"].pop("legal_disclaimer")
        raw["generators"]["page_build"].pop("features_note")
        raw["generators"]["page_build"]["sitemap"]["localized_stems"] = ["index"]
        raw["switcher_only"] = {}
        self.cfg = config.parse(raw)
        self.paras = [" ".join(f"w{i}x{j}" for j in range(10)) for i in range(10)]
        write(self.root / "wwwroot" / "index.html", "<html><head></head><body>" + "".join(f"<p>{p}</p>" for p in self.paras) + "</body></html>")

    def test_089_does_not_ship_and_090_does(self) -> None:
        """Coverage 89 of 100 words is below the 0.90 bar and 90 of 100 clears it."""
        # Page text of exactly 100 words: eight 10-word paragraphs, one 9-word, one 1-word, one 10-word filler.
        paras = list(self.paras[:8])
        paras += [" ".join(f"v{j}" for j in range(9)), "single"]
        filler = " ".join(f"f{j}x" for j in range(10))
        write(self.root / "wwwroot" / "index.html",
              "<html><head></head><body>" + "".join(f"<p>{p}</p>" for p in [*paras, filler]) + "</body></html>")
        pool = coverage.page_pool(self.root, self.cfg)
        self.assertEqual(sum(coverage.words(v) for v in pool.values()), 100)
        # 89 words translated: 8 full paragraphs (80) + the 9-word one.
        tm = {make_key(p): "X " + p for p in paras[:9]}
        write(self.root / self.cfg.tm_dir / "de.json", json.dumps(tm))
        low = build.gate(self.root, self.cfg, ["de"]).verdict("de")
        self.assertEqual((low.ready_words, low.total_words, low.ships), (89, 100, False))
        self.assertEqual(low.short_by_words, 1)
        # One more word translated (the single word) makes 90 of 100.
        tm[make_key("single")] = "X single"
        write(self.root / self.cfg.tm_dir / "de.json", json.dumps(tm))
        high = build.gate(self.root, self.cfg, ["de"]).verdict("de")
        self.assertEqual((high.ready_words, high.ships, high.short_by_words), (90, True, 0))
        self.assertEqual(build.gate(self.root, self.cfg).shipping, ("de",))

    def test_failed_english_does_not_count_but_brand_only_does(self) -> None:
        """A text the made-by file marks english counts only when it is brand terms; the report says what to do."""
        brand = "Saropa"
        write(self.root / "wwwroot" / "index.html",
              "<html><head></head><body>" + "".join(f"<p>{p}</p>" for p in self.paras[:9]) + f"<p>{brand}</p></body></html>")
        tm = {make_key(p): p for p in self.paras[:9]}
        tm[make_key(brand)] = brand
        prov = {make_key(self.paras[0]): "english", make_key(brand): "english"}
        write(self.root / self.cfg.tm_dir / "de.json", json.dumps(tm))
        write(self.root / self.cfg.tm_dir / "de.prov.json", json.dumps(prov))
        verdict = build.gate(self.root, self.cfg, ["de"]).verdict("de")
        # 91 words total; the failed 10-word paragraph does not count, the one-word brand text does.
        self.assertEqual((verdict.total_words, verdict.ready_words, verdict.failed_words), (91, 81, 10))
        self.assertFalse(verdict.ships)
        self.assertIn("kept in English", verdict.message)
        self.assertIn("Review", verdict.message)
        # The made-by shapes of the site (list per sentence) and the tool's object record also count as english.
        prov[make_key(self.paras[0])] = ["qwen", "english"]
        write(self.root / self.cfg.tm_dir / "de.prov.json", json.dumps(prov))
        self.assertEqual(build.gate(self.root, self.cfg, ["de"]).verdict("de").failed_words, 10)
        prov[make_key(self.paras[0])] = {"by": "saropa_translate", "engine": "english"}
        write(self.root / self.cfg.tm_dir / "de.prov.json", json.dumps(prov))
        self.assertEqual(build.gate(self.root, self.cfg, ["de"]).verdict("de").failed_words, 10)

    def test_not_started_and_empty_pool_messages(self) -> None:
        """A language with no file says it is not started and what to do; an empty site says nothing can be judged."""
        verdict = build.gate(self.root, self.cfg, ["fr"]).verdict("fr")
        self.assertFalse(verdict.started)
        self.assertFalse(verdict.ships)
        self.assertIn("Run and Translate", verdict.message)
        (self.root / "wwwroot" / "index.html").unlink()
        report = build.gate(self.root, self.cfg, ["fr"])
        self.assertTrue(report.problems)
        self.assertEqual(report.problems[0].key, "site_build.page_unreadable")

    def test_started_locales_ignore_sidecars_and_non_languages(self) -> None:
        """Only language files count as started: made-by sidecars and other json files do not."""
        folder = self.root / self.cfg.tm_dir
        for name in ("de.json", "de.prov.json", "de.errors.json", "integrity_baseline.json", "ar.json"):
            write(folder / name, "{}")
        pb = page_config.parse(self.cfg)
        self.assertEqual(coverage.started_locales(self.root, self.cfg, pb), ["ar", "de"])


class GatedBuildTests(unittest.TestCase):
    """The build honors the gate: default builds ready languages, a named language builds and is reported."""

    def setUp(self) -> None:
        """German complete (ships), Arabic with a third of the words missing (below the bar), French not started."""
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root, self.cfg = make_site(self._tmp.name)
        self.www = self.root / "wwwroot"
        write_tm(self.root, self.cfg, "de", "DE ")
        total = sum(coverage.words(v) for v in pool_of(self.root, self.cfg).values())
        write_tm(self.root, self.cfg, "ar", "AR ", skip=total // 3)

    def test_default_builds_ready_only_and_reports_the_rest(self) -> None:
        """locales=None builds German only; Arabic is reported with how far it is and what to do."""
        result = build.build_pages(self.root, self.cfg, None, None, update_source=True)
        self.assertEqual(result.built_locales, ("de",))
        self.assertTrue((self.www / "de" / "index.html").is_file())
        self.assertFalse((self.www / "ar").exists())
        self.assertEqual([g.locale for g in result.skipped], ["ar"])
        self.assertLess(result.skipped[0].ratio, 0.9)
        self.assertIn("Run and Translate", result.skipped[0].message)
        # The English page lists the ready language only (no phantom alternate for Arabic).
        text = (self.www / "index.html").read_text(encoding="utf-8")
        self.assertIn('hreflang="de"', text)
        self.assertNotIn('hreflang="ar"', text)

    def test_named_language_below_bar_force_builds_and_reports(self) -> None:
        """A language asked for by name builds below the bar, is flagged, and the ready one stays in the cluster."""
        result = build.build_pages(self.root, self.cfg, ["ar"], ["index"], update_source=True)
        self.assertEqual(result.forced_locales, ("ar",))
        warning = next(w for w in result.warnings if w.key == "site_build.forced_below_bar")
        self.assertIn("below the publish bar", warning.message)
        self.assertTrue((self.www / "ar" / "index.html").is_file())
        # German is ready and was not requested: it must stay in the cluster and the switcher of the Arabic page.
        ar = parse(self.www / "ar" / "index.html")
        self.assertEqual([c for c, _u in hreflangs(ar) if c in ("ar", "de")], ["ar", "de"])
        self.assertEqual([a["hreflang"] for a in ar.find("nav", class_="locale-switcher").find_all("a")], ["en-US", "ar", "de"])
        self.assertEqual(result.published, ("ar", "de"))

    def test_named_language_with_no_file_is_refused_without_force(self) -> None:
        """A named language with no TM would be English under a foreign tag: refused unless force is given."""
        refused = build.build_pages(self.root, self.cfg, ["fr"], ["index"], update_source=False)
        self.assertEqual([p.key for p in refused.problems], ["site_build.not_started_refused"])
        self.assertEqual(refused.built_locales, ())
        self.assertFalse((self.www / "fr").exists())
        forced = build.build_pages(self.root, self.cfg, ["fr"], ["index"], update_source=False, force=True)
        self.assertEqual(forced.built_locales, ("fr",))
        self.assertEqual(forced.forced_locales, ("fr",))
        self.assertEqual(parse(self.www / "fr" / "index.html").html["lang"], "fr")

    def test_nothing_ships_leaves_english_pages(self) -> None:
        """With no language at the bar nothing is built and the English pages stay as they are."""
        (self.root / self.cfg.tm_dir / "de.json").unlink()
        before = {p: p.read_bytes() for p in self.www.rglob("*.html")}
        result = build.build_pages(self.root, self.cfg, None, None, update_source=True)
        self.assertEqual(result.built_locales, ())
        self.assertTrue(any(w.key == "site_build.nothing_ships" for w in result.warnings))
        self.assertEqual({p: p.read_bytes() for p in self.www.rglob("*.html")}, before)


class SitemapTests(unittest.TestCase):
    """The pages sitemap lists ready languages only and keeps what it recorded."""

    def setUp(self) -> None:
        """German ready, Arabic not; a dated changelog page and a fallback page under the configured glob."""
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root, self.cfg = make_site(self._tmp.name)
        write_tm(self.root, self.cfg, "de", "DE ")
        write_tm(self.root, self.cfg, "ar", "AR ", skip=10_000)
        www = self.root / "wwwroot"
        write(www / "dev" / "x" / "log" / "index.html",
              f'<link rel="canonical" href="{BASE}/dev/x/log/" /><script>{{"dateModified": "2026-05-05"}}</script>')
        write(www / "dev" / "y" / "log" / "index.html",
              f'<link rel="canonical" href="{BASE}/dev/y/log/" /><p class="fallback-page">thin</p>')

    def test_ready_locales_only_with_alternates(self) -> None:
        """Every variant lists the same alternates; Arabic (below the bar) appears nowhere."""
        result = build.build_sitemap(self.root, self.cfg, today="2026-12-14")
        self.assertEqual(result.status, "written")
        self.assertEqual(result.locales, ("de",))
        xml = (self.root / "wwwroot" / "sitemap-pages.xml").read_text(encoding="utf-8")
        self.assertIn('<loc>https://example.test/de/about</loc>', xml)
        self.assertNotIn("/ar/", xml)
        self.assertNotIn('hreflang="ar"', xml)
        # index: source (root) then de; each carries x-default, source, alias and de.
        block = re.search(r"<url>\s*<loc>https://example.test</loc>.*?</url>", xml, re.DOTALL).group(0)
        for code in ("en-US", "x-default", "en", "de"):
            self.assertIn(f'hreflang="{code}"', block)
        # English-only entry with its default date, the dated changelog page, and no fallback page.
        self.assertRegex(xml, r"<loc>https://example.test/conduct</loc>\s*<lastmod>2026-03-20</lastmod>")
        self.assertRegex(xml, r"<loc>https://example.test/dev/x/log/</loc>\s*<lastmod>2026-05-05</lastmod>")
        self.assertNotIn("/dev/y/log/", xml)
        self.assertEqual(xml.count("<url>"), result.blocks)

    def test_byte_stable_and_dates_kept(self) -> None:
        """A second build writes nothing, and a curated date survives a later day."""
        build.build_sitemap(self.root, self.cfg, today="2026-12-14")
        path = self.root / "wwwroot" / "sitemap-pages.xml"
        edited = path.read_text(encoding="utf-8").replace("<lastmod>2026-03-20</lastmod>", "<lastmod>2026-04-01</lastmod>")
        path.write_text(edited, encoding="utf-8")
        again = build.build_sitemap(self.root, self.cfg, today="2027-01-01")
        self.assertEqual(again.status, "unchanged")
        self.assertIn("<lastmod>2026-04-01</lastmod>", path.read_text(encoding="utf-8"))

    def test_news_lastmod_and_dry_run(self) -> None:
        """The news pages take the newest article date; a dry run writes nothing."""
        path = self.root / "wwwroot" / "sitemap-pages.xml"
        dry = build.build_sitemap(self.root, self.cfg, dry_run=True, today="2026-12-14", news_lastmod="2026-12-10")
        self.assertEqual(dry.status, "would_write")
        self.assertFalse(path.exists())
        build.build_sitemap(self.root, self.cfg, today="2026-12-14", news_lastmod="2026-12-10")
        xml = path.read_text(encoding="utf-8")
        self.assertRegex(xml, r"<loc>https://example.test/de/news</loc>\s*<lastmod>2026-12-10</lastmod>")

    def test_not_configured_is_a_problem(self) -> None:
        """A config without sitemap settings reports it in plain words and builds nothing."""
        raw = site_config_raw()
        raw["generators"]["page_build"].pop("sitemap")
        result = build.build_sitemap(self.root, config.parse(raw))
        self.assertEqual(result.status, "not_built")
        self.assertEqual(result.problems[0].key, "site_build.sitemap_not_configured")


class ConfigTests(unittest.TestCase):
    """The page_build section is validated and the sample is valid."""

    def test_sample_page_build_is_valid(self) -> None:
        """The real saropa.com values parse against a config whose pages hold the stems they name."""
        raw = site_config_raw()
        pb_raw = page_config.sample_page_build()
        raw["pages"] = {stem: ("" if stem == "index" else stem) for stem in pb_raw["sitemap"]["localized_stems"]}
        raw["generators"]["page_build"] = pb_raw
        pb = page_config.parse(config.parse(raw))
        self.assertEqual(pb.hreflang_aliases["pt-BR"], "pt")
        self.assertEqual(pb.brand_terms[0], "The Intelligent Address Book")
        self.assertEqual(len(pb.sitemap.english_only), 20)

    def test_problems_are_listed_together(self) -> None:
        """Every mistake is reported at once, each naming its key."""
        raw = site_config_raw()
        raw["generators"]["page_build"]["legal_disclaimer"]["message"] = "No placeholders here"
        raw["generators"]["page_build"]["sitemap"]["localized_stems"] = ["missing"]
        raw["generators"]["page_build"]["typo"] = 1
        with self.assertRaises(config.SiteConfigError) as ctx:
            page_config.parse(config.parse(raw))
        text = " | ".join(ctx.exception.problems)
        for needle in ("typo", "{english_link}", "{language}", "localized_stems"):
            self.assertIn(needle, text)


# --- parity with the real saropa.com pages ---------------------------------------------------------------------

SITE = Path("D:/src/saropa.com")
SITE_I18N = SITE / "scripts" / "modules" / "i18n" / "i18n_config.py"
WANTED = ("PAGE_URL_PATH", "ENDONYMS", "SWITCHER_LABELS", "SWITCHER_LABELS_EN", "_PATH_SEGMENT_OVERRIDES", "_OG_LOCALE",
          "RTL_CODES", "PRIMARY_LANGUAGES", "SECONDARY_LANGUAGES", "SWITCHER_ONLY_PAGES", "SWITCHER_ONLY_PREFIXES",
          "EN_GB_LOCALE")


def _site_tables() -> dict:
    """The site's own locale tables, read by evaluating only its plain assignments (nothing of it is imported or run)."""
    tree = ast.parse(SITE_I18N.read_text(encoding="utf-8"))
    ns: dict = {"PRIMARY_LOCALE_BCP47": "en-US", "PRIMARY_OG_LOCALE": "en_US"}
    for node in tree.body:
        target = node.target if isinstance(node, ast.AnnAssign) else (node.targets[0] if isinstance(node, ast.Assign) else None)
        if isinstance(target, ast.Name) and target.id in WANTED:
            exec(compile(ast.Module([node], []), str(SITE_I18N), "exec"), ns)  # noqa: S102 - literals only, read only
    return ns


def _real_config(tables: dict) -> config.SiteConfig:
    """A SiteConfig holding saropa.com's real locale tables and page list."""
    raw = {
        "wwwroot": "wwwroot", "site_base": "https://saropa.com", "catalog_dir": "scripts/modules/i18n/i18n_data/catalogs",
        "tm_dir": "scripts/modules/i18n/i18n_data/tm", "pages": dict(tables["PAGE_URL_PATH"]),
        "rtl": sorted(tables["RTL_CODES"]), "path_segments": dict(tables["_PATH_SEGMENT_OVERRIDES"]),
        "og_locales": dict(tables["_OG_LOCALE"]), "endonyms": dict(tables["ENDONYMS"]),
        "switcher_labels": dict(tables["SWITCHER_LABELS"]), "switcher_labels_en": dict(tables["SWITCHER_LABELS_EN"]),
        "switcher_only": {"pages": list(tables["SWITCHER_ONLY_PAGES"]), "prefixes": list(tables["SWITCHER_ONLY_PREFIXES"])},
        "generators": {"page_build": page_config.sample_page_build()},
    }
    return config.parse(raw)



# The site's two later passes over every localized page, which are not part of the page generator: the header nav is
# replaced by the English canonical block (``inject_header_nav``) and the inline critical CSS and platform script are
# refreshed (``inject_critical_css``). Both are removed from the two sides before comparing, so the comparison is
# the generator's own output.
_NAV_BLOCK = re.compile(r"[ \t]*<nav\s+class=\"header-nav\"[^>]*>.*?</nav>", re.DOTALL)
_STYLE_BLOCK = re.compile(r"(?:[ \t]*<script(?: id=\"geo-detect\")?>(?:(?!</script>).)*?(?:is-android|geo-detect|_geo)(?:(?!</script>).)*</script>\s*)*[ \t]*<style>.*?</style>", re.DOTALL)


def strip_post_passes(text: str) -> str:
    """The page without the header nav block and the inline critical style (the site's later passes)."""
    return _STYLE_BLOCK.sub("<style/>", _NAV_BLOCK.sub("<nav/>", text))


def _site_pages_stale(cfg: config.SiteConfig, pages: tuple[str, ...], locales: tuple[str, ...]) -> str | None:
    """Reason string when D:/src/saropa.com source HTML or TM files are newer than its generated localized pages.

    Fix (build automation): skip disk parity cleanly with a named reason when saropa.com has unbuilt HTML/TM
    changes on disk, rather than failing saropa_translate's build on sibling-repo working-tree state.
    """
    for tag in locales:
        tm_path = SITE / cfg.tm_dir / f"{tag}.json"
        if not tm_path.is_file():
            return f"missing TM {tm_path}"
        tm_mtime = tm_path.stat().st_mtime
        for stem in pages:
            src = seo.source_file(SITE, cfg, stem)
            out = seo.output_file(SITE, cfg, tag, stem)
            if not src.is_file() or not out.is_file():
                return f"missing page {src} or {out}"
            if max(src.stat().st_mtime, tm_mtime) > out.stat().st_mtime:
                return f"saropa.com {stem}/{tag} output is older than its English page or TM (run setup_arb_translate.py --generate --no-git)"
    return None


@unittest.skipUnless(SITE_I18N.is_file() and (SITE / "wwwroot" / "de" / "about.html").is_file(),
                     "the saropa.com checkout with generated pages is not at D:/src/saropa.com")
class SiteParityTests(unittest.TestCase):
    """The hub's page equals the page saropa.com's own generator wrote (read only; nothing is written)."""

    PAGES = ("about", "features")
    LOCALES = ("de", "ar")

    def test_pages_equal_the_sites_output(self) -> None:
        """Same English page, same TM, same published set: the markup must be identical after line-ending normalizing."""
        tables = _site_tables()
        cfg = _real_config(tables)
        stale = _site_pages_stale(cfg, self.PAGES, self.LOCALES)
        if stale:
            self.skipTest(stale)
        pb = page_config.parse(cfg)
        diffs = []
        for stem in self.PAGES:
            source = build.read_text(seo.source_file(SITE, cfg, stem))
            for tag in self.LOCALES:
                theirs_path = seo.output_file(SITE, cfg, tag, stem)
                theirs = build.read_text(theirs_path)
                # The published set is what the site itself put in that page's cluster (the site's own result).
                published = [c for c, _u in hreflangs(BeautifulSoup(theirs, "html.parser"))
                             if c not in ("x-default", "en-US", "en", "pt") and "-" not in c or c in ("pt-BR", "zh-Hans", "en-GB")]
                tm = build.load_tm(SITE, cfg, tag)
                mine, stats = build.localize_page(source, cfg, pb, stem, tag, published, tm)
                mine, theirs = strip_post_passes(mine), strip_post_passes(theirs)
                if mine != theirs:
                    a, b = mine.split("\n"), theirs.split("\n")
                    differing = sum(1 for x, y in zip(a, b) if x != y) + abs(len(a) - len(b))
                    diffs.append((stem, tag, differing, len(a), len(b)))
        self.assertEqual(diffs, [], "pages differ from the site's output: (page, locale, differing lines, lines mine, lines theirs)")


if __name__ == "__main__":
    unittest.main()
