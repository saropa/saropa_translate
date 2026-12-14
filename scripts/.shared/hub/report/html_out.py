"""The static HTML report: the dashboard page with its files and data inlined (WS08 task 3, ruling D26).

D26: the same templates render the static report and the live dashboard.
So this module does not lay out any page: it takes ``dashboard/index.html``,
inlines every stylesheet and script marked ``data-inline``, and embeds the
``report-data.v1`` bundle and the string catalog as JSON blocks that
``dashboard/js/data.js`` reads (the embedded transport). The result is one
self-contained file that works offline and can be attached or archived.
"""
from __future__ import annotations

import html
import json
import re
from collections.abc import Mapping
from pathlib import Path
import safe_read  # noqa: E402 - scripts/.shared: reads that fail naming the file and purpose

# scripts/.shared/hub/report/html_out.py -> repository root is four folders up.
DASHBOARD = Path(__file__).resolve().parents[4] / "dashboard"
SOURCE_LOCALE = "en"
# The folder of per-area catalog files (strings/<area>.<tag>.json).
FRAGMENTS_DIR = "strings"
BUNDLE_ID = "saropa-report-data"
STRINGS_ID = "saropa-strings"
# Markers in index.html, one place.
DATA_MARK = "<!-- saropa:data -->"
NOSCRIPT_MARK = "<!-- saropa:noscript -->"
NOSCRIPT_KEY = "app.noscript"
_LINK = re.compile(r'<link rel="stylesheet" href="([^"]+)" data-inline>')
_SCRIPT = re.compile(r'<script src="([^"]+)" data-inline></script>')
_LANG = re.compile(r'<html lang="[^"]*">')
# Locale tags as file name parts (strings.pt-BR.json); anything else is refused.
_LOCALE = re.compile(r"^[A-Za-z]{2,3}(?:-[A-Za-z0-9]{2,8})*$")


class TemplateError(RuntimeError):
    """The dashboard folder is missing a file the page names, or a marker is gone."""


def _fragments(root: Path, tag: str) -> list[Path]:
    """The per-area catalog files ``strings/<area>.<tag>.json``, sorted by name.

    Exactly three dot parts are required, so another tag's file is never
    picked up. A dashboard without the folder simply has none.
    """
    found = (root / FRAGMENTS_DIR).glob(f"*.{tag}.json")
    # Sorted: a key repeated by mistake must resolve the same way everywhere.
    return sorted(p for p in found if p.name.split(".")[1:] == [tag, "json"])


def _merge(catalog: dict, files: list[Path]) -> dict:
    """*catalog* with every file's keys laid over it (a later file wins)."""
    for path in files:
        catalog.update(safe_read.read_json(path, "html_out._merge", encoding="utf-8"))
    return catalog


def load_strings(locale: str | None, root: Path = DASHBOARD) -> tuple[str, dict]:
    """``(locale used, catalog)``: English merged under *locale*'s catalog, key by key.

    A catalog is ``strings.<tag>.json`` plus every ``strings/<area>.<tag>.json``
    (screens are built in parallel, each with its own file); the extension's
    ``pageStrings`` merges the same way. A locale without any catalog file
    falls back to English, so a page never shows raw keys because one language
    is missing.
    """
    # The main English file is required; the fragments add to it.
    main_english = root / f"strings.{SOURCE_LOCALE}.json"
    english = _merge({}, [main_english, *_fragments(root, SOURCE_LOCALE)])
    # No locale, English, or an odd tag: English only.
    if not locale or locale == SOURCE_LOCALE or not _LOCALE.match(locale):
        return SOURCE_LOCALE, english
    main = root / f"strings.{locale}.json"
    files = ([main] if main.is_file() else []) + _fragments(root, locale)
    # Not one file for this locale: say the page is in English.
    if not files:
        return SOURCE_LOCALE, english
    return locale, _merge(dict(english), files)


def json_block(element_id: str, data: object) -> str:
    """A ``<script type="application/json">`` block that no value can close early.

    ``</`` becomes ``<\\/`` and ``<!--`` becomes ``<\\!--`` (both still the
    same JSON), so a translation holding ``</script>`` cannot end the block.
    """
    text = json.dumps(data, ensure_ascii=False, separators=(",", ":"))
    text = text.replace("</", "<\\/").replace("<!--", "<\\!--")
    return f'<script type="application/json" id="{element_id}">{text}</script>'


def _inline(match: re.Match, root: Path, tag: str) -> str:
    """The contents of one referenced file inside a ``<style>`` or ``<script>`` element."""
    path = (root / match.group(1)).resolve()
    # Only files inside the dashboard folder may be inlined.
    if root.resolve() not in path.parents or not path.is_file():
        raise TemplateError(f"dashboard file not found: {match.group(1)}")
    body = safe_read.read_text(path, "html_out._inline", encoding="utf-8").replace("</" + tag, "<\\/" + tag)
    return f"<{tag}>\n{body}\n</{tag}>"


def page(bundle: Mapping, locale: str | None = None, root: Path = DASHBOARD) -> str:
    """The self-contained static report page for *bundle* in *locale* (English fallback)."""
    template = safe_read.read_text(root / "index.html", "html_out.page", encoding="utf-8")
    # Both markers must exist, or the data would silently be left out.
    if DATA_MARK not in template or NOSCRIPT_MARK not in template:
        raise TemplateError("index.html lost a saropa marker")
    used, strings = load_strings(locale, root)
    out = _LINK.sub(lambda m: _inline(m, root, "style"), template)
    out = _SCRIPT.sub(lambda m: _inline(m, root, "script"), out)
    out = _LANG.sub(f'<html lang="{html.escape(used)}">', out, count=1)
    noscript = f"<noscript><p>{html.escape(strings.get(NOSCRIPT_KEY, ''))}</p></noscript>"
    out = out.replace(NOSCRIPT_MARK, noscript, 1)
    data = json_block(STRINGS_ID, strings) + "\n" + json_block(BUNDLE_ID, dict(bundle))
    return out.replace(DATA_MARK, data, 1)
