"""Read side of web JSON and static JSON (WS05 task 3).

Why these tests: drift's web catalogs and contacts' static data are the two
JSON formats that are not VS Code layouts. Pinned: web JSON reads flat and
nested keys alike; static JSON keys are JSON Pointers that name array items
and escape ``/`` in member names, and only string leaves are entries
(numbers and booleans are data, not text).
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


FIXTURES = _hub_env.fixture_dir("adapters")


def by_key(entries):
    """Entries keyed by key, for lookups in assertions."""
    return {e.key: e for e in entries}


def refs_of(adapter, root, cfg):
    """(English ref, {locale: ref}) from discover."""
    refs = adapter.discover(root, cfg)
    sources = [r for r in refs if r.is_source]
    return sources, {r.locale: r for r in refs if not r.is_source}
from hub.adapters import static_json, web_json  # noqa: E402


class WebJsonTests(unittest.TestCase):
    """Web catalogs."""

    root = FIXTURES / "web_json"
    cfg = {"source": "assets/web/l10n/web.en.json", "pattern": "assets/web/l10n/web.{file_tag}.json",
           "locales": ["zh-Hans"], "file_tags": {"zh-Hans": "zh-cn"}}

    def test_read(self):
        """Flat dotted keys and nested keys both read; missing reads None."""
        sources, locales = refs_of(web_json, self.root, self.cfg)
        got = by_key(web_json.read(self.root, locales["zh-Hans"], sources[0]))
        self.assertEqual(list(got), ["table.empty", "table.count", "toolbar.refresh"])
        self.assertEqual(got["table.empty"].value, "没有行")
        self.assertEqual(got["toolbar.refresh"].value, "刷新")
        self.assertIsNone(got["table.count"].value)
        self.assertEqual(got["table.count"].profile, "web_json")


class StaticJsonTests(unittest.TestCase):
    """Static data files."""

    root = FIXTURES / "static_json"
    cfg = {"source": "data/en/items.json", "pattern": "data/{file_tag}/items.json", "locales": ["de"]}

    def test_pointer_keys(self):
        """String leaves keyed by JSON Pointer; numbers and booleans skipped; '/' escaped as ~1."""
        sources, locales = refs_of(static_json, self.root, self.cfg)
        got = by_key(static_json.read(self.root, locales["de"], sources[0]))
        self.assertEqual(list(got), ["/items/0/id", "/items/0/title", "/items/0/tags/0", "/items/0/tags/1",
                                     "/items/1/id", "/items/1/title", "/a~1b"])
        self.assertEqual(got["/items/1/title"].value, "Zweiter Eintrag")
        self.assertEqual(got["/items/0/tags/1"].value, "zwei")
        self.assertIsNone(got["/a~1b"].value)
        self.assertEqual(got["/a~1b"].english, "Slash key")

    def test_array_root(self):
        """A top-level array is valid static data."""
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "en.json").write_text('["One", {"t": "Two"}]', encoding="utf-8")
            ref = static_json.discover(root, {"source": "en.json"})[0]
            self.assertEqual([e.key for e in static_json.read(root, ref, ref)], ["/0", "/1/t"])

    def test_pointer_escape_round_trip(self):
        """escape and unescape are inverse for '~' and '/'."""
        for step in ("a/b", "a~b", "~1", "~/~"):
            self.assertEqual(static_json.unescape(static_json.escape(step)), step)


if __name__ == "__main__":
    unittest.main()
