"""Synthetic strings and helpers shared by the WS10 engine tests (no real catalog, no model).

``CASES`` names one string per span family the prompt contract must
handle; the snapshot test renders each under every mode and compares with
``prompts/<case>.<mode>.txt``. ``request`` builds a C7 request the way the
runner does, with a fixed ``num_ctx``.
"""
from __future__ import annotations

from hub.engines.base import TranslateRequest
from hub.spans import parse

# name -> (English, span profile)
CASES: dict[str, tuple[str, str]] = {
    "braces_url": ("Delete {count} files from {folder}? See https://example.com/help.", "vscode_l10n"),
    "dollar_only": ("Scan $_keyword now", "arb"),
    "no_spans": ("Save changes", "generic"),
    "pairs": ("Click **Run** to open [the overview](https://example.com) or <b>stop</b> $(gear)", "generic"),
    "newline_edges": ("  First line\nSecond line {0} ", "vscode_l10n"),
    "icu_plural": ("{count, plural, =0{No files} one{# file left} other{# files left}}", "arb"),
}
MODES = ("raw", "tag", "sentinel")


def request(english: str, profile: str = "generic", locale: str = "de", *, mode: str = "tag",
            kind_modes=None, adapter: str = "default", structured: bool = False, context=None,
            identical_ok: bool = False, echo_twice: bool = False) -> TranslateRequest:
    """A C7 request with the shipped default modes unless told otherwise."""
    km = {"brace": "raw", "dollar": "raw", "printf": "raw"} if kind_modes is None else kind_modes
    return TranslateRequest(english, parse(english, profile), locale, dict(context or {}), mode, structured,
                            "fake-model:9b", {"num_ctx": 2048, "temperature": 0.1}, km, adapter,
                            identical_ok=identical_ok, echo_twice=echo_twice)
