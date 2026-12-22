"""ARB files are always written with LF, and the config check flags CRLF ARB files.

Why: bug infra_arb_output_crlf_in_lib_l10n. A consumer's ARB files held CRLF (rule: LF). The hub keeps the
line ending a file already has, so one CRLF file or CRLF English template stayed CRLF through every write.
These tests pin: the ARB renderer always returns LF, a new file copied from a CRLF template is LF, the
tool's JSON writer writes LF bytes, and the ``arb.crlf_line_endings`` rule fires on CRLF and stays quiet on LF.
"""
from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

# Process-wide cache isolation first (repo rule), then the hub test environment.
import _isolation  # noqa: E402,F401
_SHARED = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(_SHARED / "hub" / "tests"))
import _hub_env  # noqa: E402,F401  (after _isolation)

import json_io  # noqa: E402
from hub.adapters import arb  # noqa: E402
from hub.configcheck import rules_catalogs, run  # noqa: E402

ENGLISH = '{\r\n  "@@locale": "en",\r\n  "hello": "Hello"\r\n}\r\n'
GERMAN_CRLF = '{\r\n  "@@locale": "de",\r\n  "hello": "Hallo"\r\n}\r\n'


class ArbRenderLf(unittest.TestCase):
    """The ARB adapter never returns CRLF bytes."""

    def test_crlf_file_is_repaired_by_a_write(self):
        """A CRLF locale file comes back all LF after a value change."""
        out = arb.render(GERMAN_CRLF.encode(), {"hello": "Hallo Welt"})
        self.assertNotIn(b"\r", out)
        self.assertEqual(json.loads(out)["hello"], "Hallo Welt")

    def test_empty_catalog_from_crlf_template_is_lf(self):
        """A new file starts from the template's endings (CRLF here) and still renders as LF."""
        out = arb.render(ENGLISH.encode(), {"hello": "Bonjour"})
        self.assertNotIn(b"\r", out)

    def test_lf_file_stays_lf(self):
        """An LF file is unchanged in style."""
        out = arb.render(GERMAN_CRLF.replace("\r\n", "\n").encode(), {"hello": "Hi"})
        self.assertNotIn(b"\r", out)


class JsonIoLf(unittest.TestCase):
    """The tool's JSON writer is byte-identical to dumps() on every OS."""

    def test_write_json_bytes_are_lf(self):
        """No CR byte reaches the disk (text mode on Windows would add one per line)."""
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "x.json"
            json_io.write_json(path, {"a": 1, "b": [1, 2]})
            self.assertEqual(path.read_bytes(), json_io.dumps({"a": 1, "b": [1, 2]}).encode("utf-8"))
            self.assertNotIn(b"\r", path.read_bytes())


class ArbCrlfRule(unittest.TestCase):
    """The config rule that flags CRLF ARB files."""

    def setUp(self):
        """A temp Flutter project root."""
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        self.addCleanup(self._tmp.cleanup)
        (self.root / "l10n.yaml").write_text("arb-dir: lib/l10n\n", encoding="utf-8")
        (self.root / "lib" / "l10n").mkdir(parents=True)

    def put(self, name: str, text: str) -> None:
        """Write *text* byte for byte (no newline translation)."""
        (self.root / "lib" / "l10n" / name).write_bytes(text.encode("utf-8"))

    def test_flags_crlf_once_per_folder(self):
        """Two CRLF files and one LF file give one finding naming the two."""
        self.put("app_de.arb", GERMAN_CRLF)
        self.put("app_fr.arb", GERMAN_CRLF)
        self.put("app_hi.arb", GERMAN_CRLF.replace("\r\n", "\n"))
        found = run(self.root, "p", rules=[rules_catalogs.ARB_CRLF])
        self.assertEqual(len(found), 1)
        self.assertIn("app_de.arb", found[0].detail if hasattr(found[0], "detail") else str(found[0]))
        self.assertNotIn("app_hi.arb", str(found[0]))

    def test_quiet_when_all_lf(self):
        """LF files raise nothing."""
        self.put("app_de.arb", GERMAN_CRLF.replace("\r\n", "\n"))
        self.assertEqual(run(self.root, "p", rules=[rules_catalogs.ARB_CRLF]), [])


if __name__ == "__main__":
    unittest.main()
