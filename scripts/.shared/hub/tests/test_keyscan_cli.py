"""``keyscan`` subcommand of the hub CLI (WS23): scan output formats and the remove flow.

Why these tests: the CLI is how the owner runs the scan before WS08 and
WS13 screens exist. Pinned: the dispatcher finds the command, JSON output
is the C17 fragment, Markdown and CSV list every kind, errors exit 1 with a
message instead of a traceback, ``--preview`` only reads, ``remove``
without a typed "yes" at an interactive terminal changes nothing (piped
input is refused), an approved registered project removes the locale
values through C6, and any other project gets a change set only.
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
from unittest import mock  # noqa: E402

from hub import causes, cli, project_config  # noqa: E402
from hub.health import unused  # noqa: E402
from hub.keyscan import C17_KEY, KINDS  # noqa: E402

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


class CliCase(unittest.TestCase):
    """A temp hub folder per test, so no real settings or registry is read."""

    def setUp(self):
        """Empty hub settings folder."""
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.hub = Path(tmp.name) / "hub"
        self.hub.mkdir()
        self.tmp = Path(tmp.name)

    def run_cli(self, *argv: str, stdin: Stdin | None = None) -> tuple[int, str, str]:
        """Run ``keyscan ...`` in English; returns (code, stdout, stderr)."""
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err), \
                mock.patch("sys.stdin", stdin or Stdin("", False)):
            try:
                code = cli.main(["--ui-locale", "en", "--settings-dir", str(self.hub), "keyscan", *argv])
            except SystemExit as exc:  # argparse usage errors
                code = int(exc.code or 0)
        return code, out.getvalue(), err.getvalue()

    def copy(self, name: str) -> Path:
        """A writable copy of a fixture project."""
        root = self.tmp / name
        shutil.copytree(FIXTURES / name, root)
        return root


class ScanCliTests(CliCase):
    """keyscan scan."""

    def test_discovered(self):
        """The dispatcher finds the module."""
        self.assertIn("keyscan", cli.discover())

    def test_json_is_c17(self):
        """--format json prints the key_scan fragment."""
        code, out, _ = self.run_cli("scan", str(FIXTURES / "arb"), "--format", "json")
        self.assertEqual(code, 0)
        data = json.loads(out)
        self.assertEqual(list(data), [C17_KEY])
        self.assertEqual(data[C17_KEY]["missing_from_catalog"][0]["key"], "missingKey")

    def test_markdown_lists_every_kind(self):
        """Summary line with counts, one section per kind, project by name, no absolute path."""
        code, out, _ = self.run_cli("scan", str(FIXTURES / "vscode_en_json"))
        self.assertEqual(code, 0)
        self.assertIn("Key scan of demo_lints: 1 source files, 1 missing, 0 unused, 3 possibly used, "
                      "2 undetermined.", out)
        self.assertEqual(out.count("\n## "), len(KINDS))
        self.assertIn("| cmd.missing | runtime | src/extension.ts | 7 |", out)
        self.assertNotIn(str(FIXTURES), out)

    def test_csv_rows(self):
        """One CSV row per item with its kind."""
        code, out, _ = self.run_cli("scan", str(FIXTURES / "web_json"), "--format", "csv")
        self.assertEqual(code, 0)
        rows = list(csv.DictReader(io.StringIO(out)))
        self.assertEqual(sorted(r["kind"] for r in rows),
                         sorted(["missing_from_catalog", "possibly_used", "possibly_used",
                                 "undetermined_calls", "undetermined_calls"]))
        # Each uncertain row says why it is not offered for removal.
        self.assertEqual(sorted(r["reason"] for r in rows if r["kind"] == "possibly_used"),
                         ["dynamic_prefix", "name_in_source"])

    def test_unknown_project(self):
        """Neither registered nor a project folder: exit 2."""
        code, _, err = self.run_cli("scan", str(self.tmp / "nowhere"))
        self.assertEqual(code, 2)
        self.assertTrue(err.strip())

    def test_bad_config(self):
        """A config the WS07 schema refuses: exit 1 with the problems."""
        root = self.copy("arb")
        (root / ".saropa-translate/config.json").write_text('{"schema": "project-config.v1"}', encoding="utf-8")
        code, _, err = self.run_cli("scan", str(root))
        self.assertEqual(code, 1)
        self.assertIn("resources", err)

    def test_unreadable_source_exits_1(self):
        """A scan error exits 1 with a message, not a traceback."""
        root = self.copy("vscode_en_json")
        (root / "src/cut.ts").write_text("l10n('x", encoding="utf-8")
        code, _, err = self.run_cli("scan", str(root))
        self.assertEqual(code, 1)
        self.assertIn("Key scan stopped", err)

    def test_unknown_format_is_usage_error(self):
        """argparse rejects an unknown format with exit 2."""
        code, _, _ = self.run_cli("scan", str(FIXTURES / "arb"), "--format", "xml")
        self.assertEqual(code, 2)


class RemoveCliTests(CliCase):
    """keyscan remove."""

    def setUp(self):
        """A writable copy of the ARB fixture and its bytes."""
        super().setUp()
        self.root = self.copy("arb")
        self.before = self.snapshot()

    def snapshot(self) -> dict:
        """Bytes of every file of the copy."""
        return {p: p.read_bytes() for p in self.root.rglob("*") if p.is_file()}

    def remove(self, *keys: str, stdin: Stdin | None = None, extra=()):
        """``keyscan remove <copy> KEYS --resource app``."""
        return self.run_cli("remove", str(self.root), *keys, "--resource", "app", *extra, stdin=stdin)

    def test_preview_reads_only(self):
        """--preview prints the diff and exits 0 without writing."""
        code, out, _ = self.remove("unusedKey", extra=["--preview"])
        self.assertEqual(code, 0)
        self.assertIn('-  "unusedKey": "Never shown",', out)
        self.assertEqual(self.snapshot(), self.before)

    def test_preview_json_names_each_file_language(self):
        """--preview --json: the change as data, each file with its language, so a screen marks only those."""
        code, out, _ = self.remove("unusedKey", extra=["--preview", "--json"])
        self.assertEqual(code, 0)
        doc = json.loads(out)
        self.assertEqual(doc["keys"], ["unusedKey"])
        self.assertTrue(doc["files"])
        self.assertTrue(all(f["path"] and f["locale"] for f in doc["files"]))
        self.assertEqual(self.snapshot(), self.before)

    def test_piped_input_refused(self):
        """A "yes" on piped stdin is not a confirmation."""
        code, _, err = self.remove("unusedKey", stdin=Stdin("yes\n", False))
        self.assertEqual(code, 1)
        self.assertIn("interactive terminal", err)
        self.assertEqual(self.snapshot(), self.before)

    def test_confirmed_other_project_prints_change_set(self):
        """Typed yes in an unregistered project: the change set is printed, nothing is written."""
        code, out, _ = self.remove("unusedKey", stdin=Stdin("yes\n", True))
        self.assertEqual(code, 0)
        self.assertIn("nothing was written", out)
        self.assertIn("# Remove unused keys from app in arb", out)
        self.assertEqual(self.snapshot(), self.before)

    def register(self, approved: bool) -> None:
        """Register the copy as demo_arb with or without an approved migration."""
        registry = {"schema": "registry.v1", "projects": {"demo_arb": {"path": str(self.root),
                                                                        "migration_approved": approved}}}
        (self.hub / "registry.json").write_text(json.dumps(registry), encoding="utf-8")

    def test_approved_project_removes_through_write_path(self):
        """Approved migration: the German value goes through C6; English stays and is named for a hand edit."""
        self.register(True)
        backups = self.tmp / "backups"
        code, out, _ = self.run_cli("remove", "demo_arb", "unusedKey", "--resource", "app",
                                    "--backup-root", str(backups), stdin=Stdin("yes\n", True))
        self.assertEqual(code, 0, out)
        self.assertIn("Removed 1 translated values", out)
        self.assertIn("remove these keys by hand from: lib/l10n/app_en.arb", out)
        self.assertNotIn(b"unusedKey", (self.root / "lib/l10n/app_de.arb").read_bytes())
        self.assertIn(b"unusedKey", (self.root / "lib/l10n/app_en.arb").read_bytes())
        self.assertTrue(any(backups.rglob("app_de.arb")))

    def test_click_removal_json_and_undo_byte_for_byte(self):
        """A clicked removal (--json) names its backup run, and restore puts every file back byte for byte.

        Why: Remove Unused Texts runs on one click with Undo (plan 9.8). That is only sound when Undo
        returns the files exactly as they were; a value restore would re-insert the key at the end.
        """
        self.register(True)
        backups = self.tmp / "backups"
        with mock.patch.dict("os.environ", {"SAROPA_TRANSLATE_CLICK": "confirmed"}), \
                mock.patch("hub.engines.gate.agent_variables", return_value=[]):
            code, out, err = self.run_cli("remove", "demo_arb", "unusedKey", "--resource", "app", "--json",
                                          "--backup-root", str(backups))
        self.assertEqual(code, 0, err)
        doc = json.loads(out)
        self.assertEqual(doc["removed"], 1)
        self.assertTrue(doc["backup_run"])
        self.assertNotEqual(self.snapshot(), self.before)
        code, out, err = self.run_restore("demo_arb", f"--run={doc['backup_run']}", "--apply", "--json",
                                          "--backup-root", str(backups))
        self.assertEqual(code, 0, err)
        self.assertEqual(json.loads(out)["kind"], "files")
        # Every project file, the history records under .saropa-translate/ aside: those are append-only and
        # keep the removal on record, as for every other whole-file Undo.
        def catalog(snap: dict) -> dict:
            """The snapshot without the tool's own record folder."""
            return {p: b for p, b in snap.items() if ".saropa-translate" not in p.parts}
        self.assertEqual(catalog(self.snapshot()), catalog(self.before))

    def test_undo_refused_after_a_later_save(self):
        """A file saved after the removal is a later change: Undo refuses and leaves it as it is."""
        self.register(True)
        backups = self.tmp / "backups"
        with mock.patch.dict("os.environ", {"SAROPA_TRANSLATE_CLICK": "confirmed"}), \
                mock.patch("hub.engines.gate.agent_variables", return_value=[]):
            _, out, _ = self.run_cli("remove", "demo_arb", "unusedKey", "--resource", "app", "--json",
                                     "--backup-root", str(backups))
        de = self.root / "lib/l10n/app_de.arb"
        later = de.read_bytes() + b"\n"
        de.write_bytes(later)
        code, out, _ = self.run_restore("demo_arb", f"--run={json.loads(out)['backup_run']}", "--apply", "--json",
                                        "--backup-root", str(backups))
        self.assertEqual(code, 1)
        self.assertEqual(json.loads(out)["refused_reason"], "changed")
        self.assertEqual(de.read_bytes(), later)

    def test_typed_yes_with_json_shows_preview_on_stderr(self):
        """A typed "yes" with --json: the preview and question on stderr, one JSON document on stdout.

        Why: the typed confirmation means "remove what was shown". With --json the preview was left out, so
        the person confirmed blind, and the question text broke the JSON document on stdout.
        """
        self.register(True)
        backups = self.tmp / "backups"
        code, out, err = self.run_cli("remove", "demo_arb", "unusedKey", "--resource", "app", "--json",
                                      "--backup-root", str(backups), stdin=Stdin("yes\n", True))
        self.assertEqual(code, 0, err)
        self.assertIn('-  "unusedKey": "Never shown",', err)
        self.assertEqual(json.loads(out)["removed"], 1)

    def run_restore(self, *argv: str) -> tuple[int, str, str]:
        """``restore ...`` against the same temp hub; returns (code, stdout, stderr)."""
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = cli.main(["--ui-locale", "en", "--settings-dir", str(self.hub), "restore", *argv])
        return code, out.getvalue(), err.getvalue()

    def test_registered_not_approved_gets_change_set(self):
        """Registered without approval: change set only, no file changes."""
        self.register(False)
        code, out, _ = self.run_cli("remove", "demo_arb", "unusedKey", "--resource", "app",
                                    stdin=Stdin("yes\n", True))
        self.assertEqual(code, 0)
        self.assertIn("nothing was written", out)
        self.assertEqual(self.snapshot(), self.before)

    def test_not_confirmed(self):
        """Anything but yes cancels."""
        code, out, _ = self.remove("unusedKey", stdin=Stdin("no\n", True))
        self.assertEqual(code, 1)
        self.assertIn("Nothing was changed", out)
        self.assertEqual(self.snapshot(), self.before)

    def test_possibly_used_refused(self):
        """A possibly used key is refused before any prompt."""
        code, _, err = self.remove("statusIdle", stdin=Stdin("yes\n", True))
        self.assertEqual(code, 1)
        self.assertIn("not reported unused", err)
        self.assertEqual(self.snapshot(), self.before)

    def test_unknown_resource(self):
        """A resource name not in the config lists the known names."""
        code, _, err = self.run_cli("remove", str(self.root), "unusedKey", "--resource", "nope", "--preview")
        self.assertEqual(code, 1)
        self.assertIn("app", err)

    def test_resource_by_english_file(self):
        """The English file the project check names for an unused text works as --resource.

        Regression (owner bug report): the check calls the resource ``lib/l10n/app_en.arb``, the screen
        passes that on, and the command only knew the config name ``app``. The path comes from the check's
        own scan, so the two cannot drift apart again.
        """
        config = project_config.load(self.root, "arb")
        row = next(u for u in unused.scan(self.root, config).unused if u["key"] == "unusedKey")
        self.assertEqual(row["resource"], "lib/l10n/app_en.arb")
        # Both slash directions: a Windows caller may pass backslashes.
        for ref in (row["resource"], row["resource"].replace("/", "\\")):
            code, out, err = self.run_cli("remove", str(self.root), "unusedKey", f"--resource={ref}",
                                          "--preview", "--json")
            self.assertEqual(code, 0, err)
            self.assertEqual(json.loads(out)["resource"], "app")
        self.assertEqual(self.snapshot(), self.before)

    def test_unknown_resource_sends_its_own_cause(self):
        """A screen gets a cause naming the settings file, not the unknown cause that says to press again.

        A language file is not an English file, so it names no resource either.
        """
        with mock.patch.dict("os.environ", {causes.PROGRESS_ENV: causes.PROGRESS_MODE}):
            code, _, err = self.run_cli("remove", str(self.root), "unusedKey", "--resource",
                                        "lib/l10n/app_de.arb", "--preview")
        self.assertEqual(code, 1)
        sent = [json.loads(line[len(causes.CAUSE_PREFIX):]) for line in err.splitlines()
                if line.startswith(causes.CAUSE_PREFIX)]
        self.assertEqual([c["code"] for c in sent], ["resource_unknown"])
        self.assertEqual(sent[0]["resource"], "lib/l10n/app_de.arb")
        self.assertTrue((self.root / sent[0]["file"]).is_file())


if __name__ == "__main__":
    unittest.main()
