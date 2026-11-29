"""``keyscan`` command (WS23): scan output formats and the remove flow.

Why these tests: the CLI is how the owner runs the scan before WS08 and
WS13 screens exist. Pinned: JSON output is the C17 fragment, Markdown and
CSV list every kind, errors exit 1 with a message instead of a traceback,
``--preview`` only reads, and ``remove`` without a typed "yes" at an
interactive terminal changes nothing (piped input is refused).
"""
from __future__ import annotations

import sys
from pathlib import Path

# Cache isolation first (repo rule), then the hub test environment.
_SHARED = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(_SHARED / "i18n" / "tests"))
import _isolation  # noqa: E402,F401
import _hub_env  # noqa: E402,F401  (after _isolation)

import csv  # noqa: E402
import io  # noqa: E402
import json  # noqa: E402
import shutil  # noqa: E402
import tempfile  # noqa: E402
import unittest  # noqa: E402

from hub.cli import keyscan as cli  # noqa: E402
from hub.keyscan import C17_KEY, KINDS  # noqa: E402
from hub.l10n import configure  # noqa: E402

FIXTURES = _hub_env.fixture_dir("keyscan")


class Stdin(io.StringIO):
    """Fake stdin that can claim to be a terminal."""

    def __init__(self, text: str, tty: bool):
        """Text to read and whether isatty() is true."""
        super().__init__(text)
        self.tty = tty

    def isatty(self) -> bool:
        """What the test says."""
        return self.tty


def run(*argv, stdin=None) -> tuple[int, str]:
    """Run the CLI; return (exit code, output)."""
    out = io.StringIO()
    code = cli.main(list(argv), out=out, stdin=stdin or Stdin("", False))
    return code, out.getvalue()


class ScanCliTests(unittest.TestCase):
    """keyscan scan."""

    @classmethod
    def setUpClass(cls):
        """English UI strings, whatever the machine's locale."""
        configure(locale="en")

    def test_json_is_c17(self):
        """--format json prints the key_scan fragment."""
        code, out = run("scan", str(FIXTURES / "arb"), "--format", "json")
        self.assertEqual(code, 0)
        data = json.loads(out)
        self.assertEqual(list(data), [C17_KEY])
        self.assertEqual(data[C17_KEY]["missing_from_catalog"][0]["key"], "missingKey")

    def test_markdown_lists_every_kind(self):
        """Summary line with counts, one section per kind, project by name."""
        code, out = run("scan", str(FIXTURES / "vscode_en_json"))
        self.assertEqual(code, 0)
        self.assertIn("Key scan of demo_lints: 1 source files, 1 missing, 1 unused, 2 possibly used, "
                      "2 undetermined.", out)
        self.assertEqual(out.count("\n## "), len(KINDS))
        self.assertIn("| cmd.missing | src/i18n/locales/en.json | src/extension.ts | 7 |", out)
        self.assertNotIn(str(FIXTURES), out)

    def test_csv_rows(self):
        """One CSV row per item with its kind."""
        code, out = run("scan", str(FIXTURES / "web_json"), "--format", "csv")
        self.assertEqual(code, 0)
        rows = list(csv.DictReader(io.StringIO(out)))
        self.assertEqual(sorted(r["kind"] for r in rows),
                         sorted(["missing_from_catalog", "unused_in_source", "possibly_used",
                                 "undetermined_calls", "undetermined_calls"]))

    def test_missing_config(self):
        """No config file: exit 1 with the expected location."""
        with tempfile.TemporaryDirectory() as tmp:
            code, out = run("scan", tmp)
        self.assertEqual(code, 1)
        self.assertIn(".saropa-translate/config.json", out)

    def test_bad_config(self):
        """A config without resources: exit 1, no traceback."""
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "c.json"
            path.write_text('{"name": "x"}', encoding="utf-8")
            code, out = run("scan", tmp, "--config", str(path))
        self.assertEqual(code, 1)
        self.assertIn("resources list", out)

    def test_unknown_format_is_usage_error(self):
        """argparse rejects an unknown format with exit 2."""
        with self.assertRaises(SystemExit) as ctx:
            run("scan", str(FIXTURES / "arb"), "--format", "xml")
        self.assertEqual(ctx.exception.code, 2)


class RemoveCliTests(unittest.TestCase):
    """keyscan remove."""

    @classmethod
    def setUpClass(cls):
        """English UI strings."""
        configure(locale="en")

    def setUp(self):
        """A writable copy of the ARB fixture."""
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name) / "arb"
        shutil.copytree(FIXTURES / "arb", self.root)
        self.before = {p: p.read_bytes() for p in self.root.rglob("*") if p.is_file()}

    def unchanged(self) -> bool:
        """True when no file of the copy changed."""
        return self.before == {p: p.read_bytes() for p in self.root.rglob("*") if p.is_file()}

    def test_preview_reads_only(self):
        """--preview prints the diff and exits 0 without writing."""
        code, out = run("remove", str(self.root), "unusedKey", "--resource", "lib/l10n/app_en.arb", "--preview")
        self.assertEqual(code, 0)
        self.assertIn('-  "unusedKey": "Never shown",', out)
        self.assertTrue(self.unchanged())

    def test_piped_input_refused(self):
        """A "yes" on piped stdin is not a confirmation."""
        code, out = run("remove", str(self.root), "unusedKey", "--resource", "lib/l10n/app_en.arb",
                        stdin=Stdin("yes\n", False))
        self.assertEqual(code, 1)
        self.assertIn("interactive terminal", out)
        self.assertTrue(self.unchanged())

    def test_confirmed_other_project_prints_change_set(self):
        """Typed yes in another project: the change set is printed, nothing is written."""
        code, out = run("remove", str(self.root), "unusedKey", "--resource", "lib/l10n/app_en.arb",
                        stdin=Stdin("yes\n", True))
        self.assertEqual(code, 0)
        self.assertIn("nothing was written", out)
        self.assertIn("# Remove unused keys from lib/l10n/app_en.arb in demo_arb", out)
        self.assertTrue(self.unchanged())

    def test_not_confirmed(self):
        """Anything but yes cancels."""
        code, out = run("remove", str(self.root), "unusedKey", "--resource", "lib/l10n/app_en.arb",
                        stdin=Stdin("no\n", True))
        self.assertEqual(code, 1)
        self.assertIn("Nothing was changed", out)
        self.assertTrue(self.unchanged())

    def test_possibly_used_refused(self):
        """A possibly used key is refused before any prompt."""
        code, out = run("remove", str(self.root), "statusIdle", "--resource", "lib/l10n/app_en.arb",
                        stdin=Stdin("yes\n", True))
        self.assertEqual(code, 1)
        self.assertIn("not reported unused", out)
        self.assertTrue(self.unchanged())

    def test_unknown_resource(self):
        """A resource name not in the config lists the known names."""
        code, out = run("remove", str(self.root), "unusedKey", "--resource", "nope", "--preview")
        self.assertEqual(code, 1)
        self.assertIn("lib/l10n/app_en.arb", out)


if __name__ == "__main__":
    unittest.main()
