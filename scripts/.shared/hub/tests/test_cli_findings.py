"""``findings list`` output snapshots (WS07 task 5, hub plan 8.4).

Why these tests: the findings list is how the owner reads an audit without
the dashboard, and a CSV or JSON form feeds other tools, so the output is
pinned byte for byte against snapshots made from a fixture C5 file. The
fixture holds a value with a pipe and a line break, the cases that break a
Markdown table or a naive CSV.
"""
from __future__ import annotations

import sys
from pathlib import Path

# Cache isolation first (repo rule), then the hub test environment.
_SHARED = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(_SHARED / "i18n" / "tests"))
import _isolation  # noqa: E402,F401
import _hub_env  # noqa: E402,F401  (after _isolation)

import contextlib  # noqa: E402
import csv  # noqa: E402
import io  # noqa: E402
import json  # noqa: E402
import shutil  # noqa: E402
import tempfile  # noqa: E402
import unittest  # noqa: E402

from hub import cli  # noqa: E402

CLI = _hub_env.fixture_dir("cli")
SAMPLE = CLI / "audit_sample.json"


def run_cli(*argv: str) -> tuple[int, str, str]:
    """Run the CLI in English with captured output."""
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        try:
            code = cli.main(["--ui-locale", "en", *argv])
        except SystemExit as exc:
            code = int(exc.code or 0)
    return code, out.getvalue(), err.getvalue()


def snapshot(name: str) -> str:
    """A snapshot file, line endings normalized (git may check text out with CRLF on Windows)."""
    return (CLI / name).read_bytes().decode("utf-8").replace("\r\n", "\n")


class SnapshotTests(unittest.TestCase):
    """Each format against its snapshot."""

    def test_markdown(self):
        """Default format: a table with escaped pipes and line breaks, then the count."""
        code, out, _ = run_cli("findings", "list", "--audit", str(SAMPLE))
        self.assertEqual(code, 0)
        self.assertEqual(out, snapshot("findings_all.md"))

    def test_csv(self):
        """CSV round-trips: the multi-line value comes back intact."""
        code, out, _ = run_cli("findings", "list", "--audit", str(SAMPLE), "--format", "csv")
        self.assertEqual(code, 0)
        self.assertEqual(out, snapshot("findings_all.csv"))
        rows = list(csv.DictReader(io.StringIO(out)))
        self.assertEqual(rows[-1]["value"], "Hilfe | Unterstützung und\nKontakt")

    def test_json(self):
        """JSON is a list of findings with the project added."""
        code, out, _ = run_cli("findings", "list", "--audit", str(SAMPLE), "--format", "json")
        self.assertEqual(code, 0)
        self.assertEqual(out, snapshot("findings_all.json"))
        self.assertEqual(len(json.loads(out)), 4)

    def test_filters(self):
        """--project and --severity narrow the list."""
        code, out, _ = run_cli("findings", "list", "--audit", str(SAMPLE), "--severity", "hard",
                               "--project", "web_site")
        self.assertEqual(code, 0)
        self.assertEqual(out, snapshot("findings_hard_web.md"))

    def test_check_and_locale_filters(self):
        """--check and --locale narrow the list; no match prints a sentence, not an empty table."""
        _, out, _ = run_cli("findings", "list", "--audit", str(SAMPLE), "--check", "residue.qmark",
                            "--format", "json")
        self.assertEqual([r["key"] for r in json.loads(out)], ["title"])
        _, out, _ = run_cli("findings", "list", "--audit", str(SAMPLE), "--locale", "ja")
        self.assertEqual(out, "No findings match.\n")


class InputTests(unittest.TestCase):
    """Where the audit file comes from, and damaged input."""

    def test_default_is_newest_audit_in_hub_folder(self):
        """Without --audit the newest audits/audit-*.json is read."""
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp) / "audits"
            folder.mkdir()
            shutil.copy(SAMPLE, folder / "audit-20261201T100000Z.json")
            (folder / "audit-20261130T100000Z.json").write_text("not json", encoding="utf-8")
            code, out, _ = run_cli("--settings-dir", tmp, "findings", "list")
        self.assertEqual(code, 0)
        self.assertEqual(out, snapshot("findings_all.md"))

    def test_no_audit_exits_2(self):
        """No audit file yet: exit 2 with the next step."""
        with tempfile.TemporaryDirectory() as tmp:
            code, _, err = run_cli("--settings-dir", tmp, "findings", "list")
        self.assertEqual(code, 2)
        self.assertIn("saropa-translate audit", err)

    def test_file_breaking_c5_exits_1(self):
        """A file that breaks the contract is refused, not listed partly."""
        with tempfile.TemporaryDirectory() as tmp:
            bad = Path(tmp) / "bad.json"
            doc = json.loads(SAMPLE.read_text(encoding="utf-8"))
            doc["projects"][0]["findings"][0]["check_id"] = "made.up"
            bad.write_text(json.dumps(doc), encoding="utf-8")
            code, _, err = run_cli("findings", "list", "--audit", str(bad))
        self.assertEqual(code, 1)
        self.assertIn("made.up", err)


if __name__ == "__main__":
    unittest.main()
