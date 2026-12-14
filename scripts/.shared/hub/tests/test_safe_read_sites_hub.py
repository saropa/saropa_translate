"""The ``safe_read`` call sites in hub code: macOS display parse and the position-aware JSON scalar.

Why: both sites were switched from a bare ``json.loads`` to ``safe_read.loads``. The switch must keep the SAME
exception type (``ValueError``) so existing handlers still work, and must now attach a purpose note and, when a path
is known, the file name. Fakes only: strings and temporary files; no model, server, download or translation is
touched and the owner go-ahead variable is never set.
"""
from __future__ import annotations

import json
import sys
import unittest
from pathlib import Path

# Cache isolation first (repo rule), then the hub test environment.
_SHARED = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(_SHARED / "i18n" / "tests"))
import _isolation  # noqa: E402,F401
import _hub_env  # noqa: E402,F401  (after _isolation)

from hub.adapters import _jsontext  # noqa: E402
from hub.pc_profile import probes_macos  # noqa: E402


class ParseDisplaysTests(unittest.TestCase):
    """``probes_macos.parse_displays`` reads the system_profiler JSON through safe_read."""

    def test_good_text_gives_one_gpu_row(self):
        """Pins that the switch to safe_read changed nothing for valid input: VRAM text becomes MiB."""
        text = json.dumps({"SPDisplaysDataType": [{"sppci_model": "Test GPU", "spdisplays_vram": "8 GB"}]})
        rows = probes_macos.parse_displays(text, None)
        self.assertEqual(rows[0]["name"], "Test GPU")
        self.assertEqual(rows[0]["vram_total_mib"], 8 * 1024)

    def test_bad_json_keeps_value_error_and_names_the_purpose(self):
        """Pins the type (callers catch ValueError) and the note that tells a crash report what was being parsed."""
        with self.assertRaises(ValueError) as caught:
            probes_macos.parse_displays("not json {", None)
        self.assertTrue(any("probes_macos.parse_displays" in n for n in getattr(caught.exception, "__notes__", [])))


class JsonScalarTests(unittest.TestCase):
    """``_jsontext._Parser.scalar`` decodes a number or literal through safe_read."""

    def test_valid_scalars_decode(self):
        """Pins the normal path: a number and a literal come back as Python values with their kinds."""
        number = _jsontext._Parser("-12.5").scalar()
        self.assertEqual((number.kind, number.value), ("number", -12.5))
        literal = _jsontext._Parser("true").scalar()
        self.assertEqual((literal.kind, literal.value), ("literal", True))

    def test_bad_scalar_keeps_value_error_and_names_the_purpose(self):
        """Pins that a malformed literal still raises ValueError (not a wrapped type) and carries the purpose note."""
        with self.assertRaises(ValueError) as caught:
            _jsontext._Parser("tru").scalar()
        self.assertTrue(any("_jsontext.scalar" in n for n in getattr(caught.exception, "__notes__", [])))


if __name__ == "__main__":
    unittest.main()
