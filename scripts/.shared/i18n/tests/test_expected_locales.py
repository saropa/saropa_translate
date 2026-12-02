"""Recorded target locales (check_locale_garbage.expected_locales) and the Ollama address helper.

Why: verify_locales listed targets from the catalogs on disk only, so a deleted
catalog passed; the i18n tools wrote the Ollama port as a literal.
"""
from __future__ import annotations

import contextlib
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path

# Process-wide cache isolation; must precede every pipeline import (see _isolation.py).
import _isolation  # noqa: E402,F401
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import check_locale_garbage as garbage  # noqa: E402
import ollama_url  # noqa: E402
import verify_locales as v  # noqa: E402


def _write(path: Path, data: object) -> None:
    """Write one JSON catalog, creating its folder."""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data), encoding="utf-8")


class ExpectedLocaleTests(unittest.TestCase):
    """The coverage record keeps a deleted catalog in the list."""

    def setUp(self) -> None:
        """A synthetic extension that ships German only."""
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.ext = Path(tmp.name)
        _write(self.ext / "src/i18n/locales/en.json", {"a": "Hello world"})
        _write(self.ext / "src/i18n/locales/de.json", {"a": "Hallo Welt"})
        _write(self.ext / "package.nls.json", {"k": "Hello world"})
        _write(self.ext / "package.nls.de.json", {"k": "Hallo Welt"})

    def test_disk_only_without_a_record(self) -> None:
        """No coverage file: the catalogs on disk, without English."""
        self.assertEqual(garbage.expected_locales(self.ext), ["de"])

    def test_damaged_record_is_ignored(self) -> None:
        """A coverage file of another shape does not stop the check."""
        _write(self.ext / "src/i18n/locale_coverage.json", ["not", "an", "object"])
        self.assertEqual(garbage.expected_locales(self.ext), ["de"])

    def test_deleted_catalog_fails_verification(self) -> None:
        """French is recorded but has no files: verify_locales reports it and exits 1."""
        _write(self.ext / "src/i18n/locale_coverage.json", {"locales": {"en": {}, "de": {}, "fr": {}}})
        self.assertEqual(garbage.expected_locales(self.ext), ["de", "fr"])
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.assertEqual(v.main(["--ext", str(self.ext)]), 1)
        # The way out of a retired language is said, naming the entry and the file that holds it.
        self.assertIn('delete the "fr" entry under "locales"', out.getvalue())
        self.assertIn("locale_coverage.json", out.getvalue())
        _write(self.ext / "src/i18n/locale_coverage.json", {"locales": {"en": {}, "de": {}}})
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(v.main(["--ext", str(self.ext)]), 0)


class OllamaUrlTests(unittest.TestCase):
    """The port follows OLLAMA_HOST; the host is always this PC."""

    def test_values(self) -> None:
        """Unset, scheme-less, wildcard, URL, remote and damaged values."""
        cases = {"": 11434, "127.0.0.1:11500": 11500, "0.0.0.0:11600": 11600, ":11700": 11700,
                 "http://localhost:11800": 11800, "localhost": 11434, "gpu-box:9000": 11434,
                 "localhost:abc": 11434}
        for value, port in cases.items():
            with self.subTest(value=value):
                self.assertEqual(ollama_url.local_base_url({"OLLAMA_HOST": value}), f"http://localhost:{port}")


if __name__ == "__main__":
    unittest.main()
