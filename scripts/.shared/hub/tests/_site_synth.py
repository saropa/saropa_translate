"""A synthetic website in a temp folder for the ``hub.site`` tests (never the real saropa.com).

Layout: three English pages (one folder-style), generated-catalog inputs of every kind the sources read (a Python
table, a JSON list, article pages with a quote attribution, scraped and listing JSON, a features file) and a
``SiteConfig`` that points at them. Import after ``_isolation`` and ``_hub_env``.
"""
from __future__ import annotations

from pathlib import Path

from hub.site import config, sources

CATALOG_DIR = "i18n/catalogs"

PY_SLUGS = '''"""Service types."""
TYPE_META: dict[str, tuple[str, str, str]] = {
    "FIRE": ("fire", "Fire", "Fire brigade and wildfire response"),
    "GAS": ("gas", "Gas Emergency", "Gas leak " "response"),
}
'''
PY_EXTRAS = '''SECTION_CALLOUTS = {
    "numbers": ("emergency", "In the app, numbers appear on their own.", None),
    "calling": ("culture", "In the app, calling info appears.", ("shot_stem", "A screenshot of calling")),
}
'''
PY_READER = '''LABEL_UPDATED = "Updated:"
LABEL_VIEW_MD = "View as Markdown"
CLIENT_STRINGS = {"copy": "Copy link", "done": "Link copied"}
'''
ARTICLE_HTML = ("<html><body><h1>First article</h1><p>Plain paragraph here.</p>"
                "<blockquote>Stay curious always. \u2014 Jane Example</blockquote>"
                "<pre>code sample</pre></body></html>")


def write(root: Path, rel: str, text: str) -> Path:
    """Write a UTF-8 file with LF line ends, creating folders."""
    path = Path(root) / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(text.encode("utf-8"))
    return path


def make_site(tmp: Path) -> tuple[Path, config.SiteConfig]:
    """Create the synthetic site under *tmp*; returns ``(project root, validated SiteConfig)``."""
    root = Path(tmp) / "site"
    write(root, "wwwroot/index.html", "<html><body><h1>Welcome home</h1><p>Hello <b>big</b> world.</p></body></html>")
    write(root, "wwwroot/about.html", "<html><body><h1>About us</h1></body></html>")
    write(root, "wwwroot/features/index.html", "<html><body><h1>All features</h1></body></html>")
    write(root, "py/slugs.py", PY_SLUGS)
    write(root, "py/extras.py", PY_EXTRAS)
    write(root, "py/reader.py", PY_READER)
    write(root, "data/templates.json", '["Emergency numbers in {name}", "Home"]')
    write(root, "wwwroot/articles/first/index.html", ARTICLE_HTML)
    write(root, "wwwroot/data/articles-scraped.json",
          '[{"title": "A title", "subtitle": "A subtitle"}, {"title": "Second", "subtitle": ""}]')
    write(root, "wwwroot/data/articles.json", '[{"intro": "An intro line"}, {"intro": ""}]')
    write(root, "wwwroot/data/features.json",
          '[{"title": "Section one", "intro": "Intro <strong>bold</strong> end", "features": '
          '[{"title": "Card", "card_title": "Card title", "description": "42"}], '
          '"screenshots": [{"alt": "Alt text", "description": "Shot"}]}]')
    raw = {
        "catalog_dir": CATALOG_DIR, "tm_dir": "i18n/tm", "site_base": "https://example.test",
        "pages": {"index": "", "about": "about", "features": "features/"},
        "generated_stems": ["emergency-generated", "articles-generated", "articles-preview"],
        "extra_catalogs": ["features-carousel"],
        "scope": {"default_exclude": ["articles-generated"]},
        "hard_excluded": ["terms"],
        "generators": {
            "emergency": {
                "stem": "emergency-generated",
                "template_strings": {"file": "data/templates.json"},
                "type_meta": {"file": "py/slugs.py", "name": "TYPE_META"},
                "callouts": {"file": "py/extras.py", "name": "SECTION_CALLOUTS"},
                "reader_strings": {"file": "py/reader.py", "names": ["LABEL_UPDATED", "LABEL_VIEW_MD"],
                                   "maps": ["CLIENT_STRINGS"]},
            },
            "articles": {"stem": "articles-generated", "articles_dir": "wwwroot/articles"},
            "previews": {"stem": "articles-preview", "scraped": "wwwroot/data/articles-scraped.json",
                         "listing": "wwwroot/data/articles.json"},
            "carousel": {"stem": "features-carousel", "features": "wwwroot/data/features.json"},
        },
    }
    return root, config.parse(raw)


def sample_matches_shape() -> bool:
    """True when the sample sections name exactly the four sources (guards the helper against drifting)."""
    return set(sources.sample_sections()) == set(sources.SOURCE_NAMES)
