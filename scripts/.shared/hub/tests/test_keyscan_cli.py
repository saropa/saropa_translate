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
from hub.adapters import base  # noqa: E402
from hub.health import unused  # noqa: E402
from hub.cli import audit as audit_cli  # noqa: E402
from hub.write.backup import BackupError  # noqa: E402
from pathlib import Path  # noqa: E402
from hub.keyscan import (C17_KEY, KINDS, KeyScanError, ResourceClash, matching_resources, resource_cfgs,  # noqa: E402
                         scan_config, scan_project)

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

    def run_restore(self, *argv: str) -> tuple[int, str, str]:
        """``restore ...`` against the same temp hub; returns (code, stdout, stderr)."""
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = cli.main(["--ui-locale", "en", "--settings-dir", str(self.hub), "restore", *argv])
        return code, out.getvalue(), err.getvalue()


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
        (root / ".saropa/translate/config.json").write_text('{"schema": "project-config.v1"}', encoding="utf-8")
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
        # Every project file, the history records under .saropa/translate/ aside: those are append-only and
        # keep the removal on record, as for every other whole-file Undo.
        def catalog(snap: dict) -> dict:
            """The snapshot without the tool's own record folder."""
            return {p: b for p, b in snap.items() if ".saropa" not in p.parts}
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

    def test_out_of_date_list_sends_its_own_cause(self):
        """A text no longer unused, or no longer in the catalog, asks for a new check.

        Before: the unknown cause, which said to press the button again. After: ``unused_list_old`` with the text.
        """
        for key in ("statusIdle", "goneKey"):
            with mock.patch.dict("os.environ", {causes.PROGRESS_ENV: causes.PROGRESS_MODE}):
                code, _, err = self.run_cli("remove", str(self.root), key, "--resource", "app", "--preview")
            self.assertEqual(code, 1)
            sent = [json.loads(line[len(causes.CAUSE_PREFIX):]) for line in err.splitlines()
                    if line.startswith(causes.CAUSE_PREFIX)]
            self.assertEqual([(c["code"], c["keys"]) for c in sent], [("unused_list_old", key)])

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


class SharedSourceCliTests(CliCase):
    """Two resources that list one English file (app and web), each with its own language file.

    Regression (review): this valid setup made every removal stop with "unknown resource", because the
    screen passes only the English file and two resources matched it.
    """

    ENGLISH = "lib/l10n/app_en.arb"

    def setUp(self):
        """The arb fixture plus a web resource on the same English file, approved for writing."""
        super().setUp()
        self.root = self.copy("arb")
        (self.root / "lib/l10n/web_de.arb").write_bytes((self.root / "lib/l10n/app_de.arb").read_bytes())
        self.add_resource("web", {"functions": ["lookup"]})
        registry = {"schema": "registry.v1", "projects": {"demo_arb": {"path": str(self.root),
                                                                        "migration_approved": True}}}
        (self.hub / "registry.json").write_text(json.dumps(registry), encoding="utf-8")

    def add_resource(self, name: str, key_scan: dict, source: str = ENGLISH) -> None:
        """Add (or replace) an arb resource *name* reading *source*, with its own language files."""
        path = self.root / ".saropa/translate" / "config.json"
        config = json.loads(path.read_text(encoding="utf-8"))
        config["resources"] = [r for r in config["resources"] if r["name"] != name]
        config["resources"].append({"name": name, "adapter": "arb", "source": source,
                                    "pattern": "lib/l10n/%s_{file_tag}.arb" % name, "locales": ["de"],
                                    "key_scan": key_scan})
        path.write_text(json.dumps(config), encoding="utf-8")

    def web_reads_unused_key(self) -> None:
        """Code only the web resource scans, which reads unusedKey."""
        (self.root / "web").mkdir()
        (self.root / "web/page.dart").write_text("final a = lookup('unusedKey');\n", encoding="utf-8")
        self.add_resource("web", {"functions": ["lookup"], "sources": ["lib/**/*.dart", "web/**/*.dart"]})

    def rows(self) -> list[dict]:
        """The project check's unused rows for unusedKey."""
        config = project_config.load(self.root, "demo_arb")
        return [u for u in unused.scan(self.root, config).unused if u["key"] == "unusedKey"]

    def remove(self, *extra: str) -> tuple[int, str, str]:
        """Remove unusedKey by the English file, as the screen asks."""
        return self.run_cli("remove", "demo_arb", "unusedKey", f"--resource={self.ENGLISH}", "--json", *extra)

    def clicked_remove(self) -> tuple[int, str, str]:
        """A removal confirmed by the screen's click."""
        with mock.patch.dict("os.environ", {"SAROPA_TRANSLATE_CLICK": "confirmed"}), \
                mock.patch("hub.engines.gate.agent_variables", return_value=[]):
            return self.remove("--backup-root", str(self.tmp / "backups"))

    def holds(self, rel: str) -> bool:
        """True when the file *rel* still has unusedKey."""
        return b"unusedKey" in (self.root / rel).read_bytes()

    def test_check_lists_the_shared_text_once(self):
        """Before: two equal rows (one id, counted twice). After: one."""
        self.assertEqual([(r["resource"], r["dynamic"]) for r in self.rows()], [(self.ENGLISH, False)])

    def test_scan_output_says_why_it_lists_a_shared_text_twice(self):
        """Before: two entries beside the check's one, unexplained. After: the output and the audit block say so."""
        _, out, _ = self.run_cli("scan", str(self.root))
        self.assertIn("Listed once for each of app, web: unusedKey", out)
        block = audit_cli.key_scan_block(self.root, project_config.load(self.root, "demo_arb"))
        self.assertIn({"key": "unusedKey", "files": [self.ENGLISH], "resources": ["app", "web"],
                       "state": "listed_per_resource"}, block["shared_texts"])

    def test_unused_in_both_removes_both_language_files(self):
        """Before: "several resources" and nothing removed. After: one run over both language files."""
        code, out, err = self.remove("--preview")
        self.assertEqual(code, 0, err)
        doc = json.loads(out)
        self.assertEqual(doc["resource"], "app, web")
        # The joined name is for display; a program reads the list.
        self.assertEqual((doc["resources"], doc["unchecked"]), (["app", "web"], []))
        paths = [f["path"] for f in doc["files"]]
        # The shared English file is listed once.
        self.assertEqual(sorted(paths), ["lib/l10n/app_de.arb", self.ENGLISH, "lib/l10n/web_de.arb"])
        code, out, err = self.clicked_remove()
        self.assertEqual(code, 0, err)
        self.assertEqual(json.loads(out)["removed"], 2)
        self.assertFalse(self.holds("lib/l10n/app_de.arb"))
        self.assertFalse(self.holds("lib/l10n/web_de.arb"))
        self.assertTrue(self.holds(self.ENGLISH))

    def test_used_by_the_other_resource_is_never_removed(self):
        """A text one sharing resource reads stays everywhere, and the check offers no removal for it."""
        self.web_reads_unused_key()
        self.assertEqual(self.rows(), [])
        before = (self.root / "lib/l10n/app_de.arb").read_bytes()
        code, _, err = self.clicked_remove()
        self.assertEqual(code, 1)
        self.assertIn("not reported unused", err)
        self.assertEqual((self.root / "lib/l10n/app_de.arb").read_bytes(), before)
        self.assertTrue(self.holds("lib/l10n/web_de.arb"))

    def test_scan_audit_and_removal_by_name_agree_with_the_check(self):
        """Before: ``scan``, the audit and ``--resource app`` still called it unused. After: none does."""
        self.web_reads_unused_key()
        config = project_config.load(self.root, "demo_arb")
        block = audit_cli.key_scan_block(self.root, config)
        self.assertNotIn("unusedKey", [u["key"] for u in block["unused_in_source"]])
        self.assertIn(("unusedKey", ["app"], "held"),
                      [(s["key"], s["resources"], s["state"]) for s in block["shared_texts"]])
        _, out, _ = self.run_cli("scan", str(self.root))
        self.assertIn("Not listed as unused for app: unusedKey", out)
        before = self.root.joinpath("lib/l10n/app_de.arb").read_bytes()
        code, _, err = self.run_cli("remove", "demo_arb", "unusedKey", "--resource", "app", "--preview")
        self.assertEqual(code, 1)
        self.assertIn("not reported unused", err)
        self.assertEqual(self.root.joinpath("lib/l10n/app_de.arb").read_bytes(), before)

    def test_unscanned_resource_is_named_in_text_output(self):
        """The preview a person confirms names the resource nobody scanned, and what to do."""
        self.add_resource("web", {"enabled": False})
        for ref in ("app", self.ENGLISH):
            code, out, err = self.run_cli("remove", "demo_arb", "unusedKey", f"--resource={ref}", "--preview")
            self.assertEqual(code, 0, err)
            self.assertIn("No key scan runs for web", out)

    def test_language_file_in_two_formats_stops_the_removal(self):
        """Before: the file was rewritten for one reader. After: nothing is written and the cause names the settings."""
        path = self.root / ".saropa/translate" / "config.json"
        config = json.loads(path.read_text(encoding="utf-8"))
        config["resources"][-1] = {"name": "flat", "adapter": "web_json", "source": self.ENGLISH,
                                   "pattern": "lib/l10n/app_{file_tag}.arb", "locales": ["de"],
                                   "key_scan": {"enabled": False}}
        path.write_text(json.dumps(config), encoding="utf-8")
        before = (self.root / "lib/l10n/app_de.arb").read_bytes()
        with mock.patch.dict("os.environ", {causes.PROGRESS_ENV: causes.PROGRESS_MODE}):
            code, _, err = self.run_cli("remove", "demo_arb", "unusedKey", "--resource", "app", "--preview")
        self.assertEqual(code, 1)
        sent = [json.loads(line[len(causes.CAUSE_PREFIX):]) for line in err.splitlines()
                if line.startswith(causes.CAUSE_PREFIX)]
        self.assertEqual([c["code"] for c in sent], ["resource_clash"])
        self.assertIn("lib/l10n/app_de.arb", sent[0]["detail"])
        self.assertTrue((self.root / sent[0]["file"]).is_file())
        self.assertEqual((self.root / "lib/l10n/app_de.arb").read_bytes(), before)

    def test_shared_language_file_counts_as_sharing(self):
        """Another English file but the same language file: a text the other reads keeps its translation."""
        (self.root / "lib/l10n/web_en.arb").write_text('{"@@locale": "en", "unusedKey": "Shown"}', encoding="utf-8")
        (self.root / "web").mkdir()
        (self.root / "web/page.dart").write_text("final a = lookup('unusedKey');\n", encoding="utf-8")
        self.add_resource("web", {"functions": ["lookup"], "sources": ["web/**/*.dart"]}, "lib/l10n/web_en.arb")
        path = self.root / ".saropa/translate" / "config.json"
        config = json.loads(path.read_text(encoding="utf-8"))
        config["resources"][-1]["pattern"] = "lib/l10n/app_{file_tag}.arb"
        path.write_text(json.dumps(config), encoding="utf-8")
        result = scan_config(self.root, project_config.load(self.root, "demo_arb"))
        self.assertNotIn("unusedKey", result.unused_keys("app"))

    def test_two_resources_of_one_name_are_refused(self):
        """Saved settings refuse this; a caller with its own configs is stopped instead of mixing unused lists."""
        cfgs = resource_cfgs(project_config.load(self.root, "demo_arb"))
        cfgs[1]["name"] = "app"
        with self.assertRaises(ResourceClash) as caught:
            scan_project(self.root, cfgs)
        self.assertEqual(causes.classify(caught.exception).code, "resource_clash")

    def test_scan_turned_off_leaves_that_resource_alone(self):
        """A sharing resource whose usage is not scanned does not block, and its language file is not touched."""
        self.add_resource("web", {"enabled": False})
        code, out, err = self.clicked_remove()
        self.assertEqual(code, 0, err)
        self.assertEqual((json.loads(out)["resource"], json.loads(out)["unchecked"]), ("app", ["web"]))
        self.assertFalse(self.holds("lib/l10n/app_de.arb"))
        self.assertTrue(self.holds("lib/l10n/web_de.arb"))

    def test_one_language_file_listed_twice_is_written_once(self):
        """Two resources with the same language file: one change for it, no refused second removal."""
        path = self.root / ".saropa/translate" / "config.json"
        config = json.loads(path.read_text(encoding="utf-8"))
        config["resources"][-1]["pattern"] = "lib/l10n/app_{file_tag}.arb"
        path.write_text(json.dumps(config), encoding="utf-8")
        code, out, err = self.clicked_remove()
        self.assertEqual(code, 0, err)
        doc = json.loads(out)
        self.assertEqual((doc["removed"], doc["refused"]), (1, []))

    def test_file_only_unscanned_resources_list_has_its_own_cause(self):
        """Finding 8. Before: unused_list_old with Check Again, which can never clear it. After: its own cause."""
        (self.root / "lib/l10n/web_en.arb").write_text('{"@@locale": "en", "webOnly": "Web"}', encoding="utf-8")
        self.add_resource("web", {"enabled": False}, "lib/l10n/web_en.arb")
        with mock.patch.dict("os.environ", {causes.PROGRESS_ENV: causes.PROGRESS_MODE}):
            code, _, err = self.run_cli("remove", "demo_arb", "webOnly", "--resource=lib/l10n/web_en.arb", "--preview")
        self.assertEqual(code, 1)
        sent = [json.loads(line[len(causes.CAUSE_PREFIX):]) for line in err.splitlines()
                if line.startswith(causes.CAUSE_PREFIX)]
        self.assertEqual([(c["code"], c["resource"]) for c in sent], [("resource_not_scanned", "web")])
        self.assertTrue((self.root / sent[0]["file"]).is_file())

    def test_broken_resource_does_not_hide_a_match(self):
        """A resource whose files cannot be listed is passed over while others match."""
        cfgs = resource_cfgs(project_config.load(self.root, "demo_arb"))
        cfgs.insert(0, {"name": "broken", "adapter": "arb"})
        self.assertEqual([c["name"] for c in matching_resources(self.root, cfgs, self.ENGLISH)], ["app", "web"])

    def test_broken_resource_surfaces_when_nothing_matches(self):
        """Before: "resource unknown". After: the adapter's own fault, which picks the screen's cause."""
        cfgs = [{"name": "broken", "adapter": "arb"}]
        with self.assertRaises(KeyScanError) as caught:
            matching_resources(self.root, cfgs, self.ENGLISH)
        self.assertIn("broken", str(caught.exception))
        self.assertIsInstance(caught.exception.__cause__, base.AdapterConfigError)
        self.assertEqual(causes.classify(caught.exception).code, "project_settings_invalid")


class SharedBundleEntryCliTests(CliCase):
    """A ts_registry bundle entry two text IDs share (one English): the CLI's counts, kept lines and Undo.

    Regression (data loss): removing the unused ID deleted the bundle entry the used ID reads.
    """

    REGISTRY = "extension/src/l10n/strings-panel.ts"
    BUNDLE = "l10n/bundle.l10n.de.json"

    def setUp(self):
        """The registry fixture, registered with an approved migration so the removal writes."""
        super().setUp()
        self.root = self.copy("ts_registry")
        registry = {"schema": "registry.v1", "projects": {"demo_registry": {"path": str(self.root),
                                                                            "migration_approved": True}}}
        (self.hub / "registry.json").write_text(json.dumps(registry), encoding="utf-8")

    def add_line(self, line: str) -> None:
        """Append *line* as the last property of the panel registry."""
        path = self.root / self.REGISTRY
        path.write_text(path.read_text(encoding="utf-8").replace("};", "  " + line + "\n};", 1), encoding="utf-8")

    def clicked_remove(self, *keys: str) -> dict:
        """A click-confirmed removal of *keys*; its JSON document."""
        with mock.patch.dict("os.environ", {"SAROPA_TRANSLATE_CLICK": "confirmed"}), \
                mock.patch("hub.engines.gate.agent_variables", return_value=[]):
            code, out, err = self.run_cli("remove", "demo_registry", *keys, "--resource=registry", "--json",
                                          "--backup-root", str(self.tmp / "backups"))
        self.assertEqual(code, 0, err)
        return json.loads(out)

    def test_entry_another_id_reads_is_kept_and_not_counted(self):
        """Before: "On" left the bundle and counted as removed. After: kept, 0 removed, no Undo, said in the text."""
        self.add_line("'panel.copy': 'On',")
        before = (self.root / self.BUNDLE).read_bytes()
        code, out, err = self.run_cli("remove", "demo_registry", "panel.copy", "--resource=registry", "--preview")
        self.assertEqual(code, 0, err)
        self.assertIn('Kept in l10n/bundle.l10n.de.json: the translation of "On", still needed by panel.state.on.',
                      out)
        doc = self.clicked_remove("panel.copy")
        self.assertEqual((doc["removed"], doc["backup_run"], doc["source_edits"]), (0, None, [self.REGISTRY]))
        self.assertEqual([(k["entry"], k["needed_by"]) for k in doc["kept"]],
                         [("On", [{"resource": "registry", "key": "panel.state.on"}])])
        self.assertEqual((self.root / self.BUNDLE).read_bytes(), before)

    def test_two_picked_ids_of_one_entry_count_once_and_undo(self):
        """Both IDs of 'Unused text' picked: one value removed, counted once, and Undo has the run."""
        self.add_line("'panel.copy': 'Unused text',")
        doc = self.clicked_remove("panel.copy", "panel.unused")
        self.assertEqual((doc["removed"], doc["refused"], doc["kept"]), (1, [], []))
        self.assertIsNotNone(doc["backup_run"])
        self.assertNotIn(b"Unused text", (self.root / self.BUNDLE).read_bytes())


class TwoEnglishFilesTests(CliCase):
    """A TS registry that defines one key in two English files, alone and beside resources reading one of them."""

    PANEL = "extension/src/l10n/strings-panel.ts"
    EXTRA = "extension/src/l10n/strings-extra.ts"

    def setUp(self):
        """The registry fixture with ``panel.unused`` written in a second registry file too."""
        super().setUp()
        self.root = self.copy("ts_registry")
        (self.root / self.EXTRA).write_text("export const EXTRA = {\n  'panel.unused': 'Unused text',\n};\n",
                                            encoding="utf-8")

    def config(self, *added: dict) -> project_config.ProjectConfig:
        """The saved settings with *added* resources."""
        path = self.root / ".saropa/translate" / "config.json"
        data = json.loads(path.read_text(encoding="utf-8"))
        data["resources"] += list(added)
        path.write_text(json.dumps(data), encoding="utf-8")
        return project_config.load(self.root, "demo_registry")

    def other(self, name: str, registry_file: str, reads: bool) -> dict:
        """A registry resource over one file, with its own bundle and its own code (which reads the key or not)."""
        (self.root / name).mkdir()
        call = "t('panel.unused');" if reads else "t('panel.title');"
        (self.root / name / "use.ts").write_text(call + "\n", encoding="utf-8")
        return {"name": name, "adapter": "ts_registry", "registries": [registry_file],
                "pattern": "l10n/%s.{file_tag}.json" % name, "locales": ["de"],
                "key_scan": {"sources": [name + "/**/*.ts"]}}

    def rows(self, config) -> list[dict]:
        """The project check's rows for the key."""
        return [u for u in unused.scan(self.root, config).unused if u["key"] == "panel.unused"]

    def test_counted_once_and_removable_by_the_row_file(self):
        """One resource, two definitions: one unused entry, one row, and the row's file removes it."""
        config = self.config()
        self.assertEqual([u.key for u in scan_config(self.root, config).unused_in_source], ["panel.unused"])
        row = self.rows(config)
        self.assertEqual([(r["resource"], r["dynamic"]) for r in row], [(self.EXTRA, False)])
        for ref in (self.EXTRA, self.PANEL):
            code, out, err = self.run_cli("remove", str(self.root), "panel.unused", f"--resource={ref}",
                                          "--preview", "--json")
            self.assertEqual(code, 0, err)
            self.assertEqual(json.loads(out)["manual_edits"], [self.EXTRA, self.PANEL])

    def test_reader_of_the_second_file_holds_the_key_everywhere(self):
        """Before: the check credited one file while removal counted both. After: neither offers it."""
        config = self.config(self.other("second", self.PANEL, reads=True))
        self.assertEqual(self.rows(config), [])
        for ref in ("registry", self.EXTRA, self.PANEL):
            code, _, err = self.run_cli("remove", str(self.root), "panel.unused", f"--resource={ref}", "--preview")
            self.assertEqual(code, 1, ref)
            self.assertIn("not reported unused", err)

    def test_ids_sharing_english_in_two_files_go_in_one_run(self):
        """Finding 2. Before: one run per English file, each kept the entry for the other ID, forever. After: one run."""
        (self.root / self.EXTRA).write_text("export const EXTRA = {\n  'panel.copy': 'Unused text',\n};\n",
                                            encoding="utf-8")
        config = self.config()
        rows = {u["key"]: u["resource"] for u in unused.scan(self.root, config).unused}
        self.assertEqual((rows.get("panel.copy"), rows.get("panel.unused")), (self.EXTRA, self.PANEL))
        code, out, err = self.run_cli("remove", str(self.root), "--item", self.EXTRA, "panel.copy",
                                      "--item", self.PANEL, "panel.unused", "--preview", "--json")
        self.assertEqual(code, 0, err)
        doc = json.loads(out)
        self.assertEqual(doc["kept"], [])
        self.assertEqual(sorted(doc["removed_keys"]), ["panel.copy", "panel.unused"])
        self.assertIn("l10n/bundle.l10n.de.json", [f["path"] for f in doc["files"]])

    def test_the_rule_carries_along_a_chain(self):
        """A shares one file with B, B another with a reader: A and B stay consistent, so no row loops."""
        config = self.config(self.other("middle", "extension/src/l10n/strings-*.ts", reads=False),
                             self.other("reader", self.EXTRA, reads=True))
        result = scan_config(self.root, config)
        self.assertEqual([u for u in result.unused_in_source if u.key == "panel.unused"], [])
        self.assertEqual(self.rows(config), [])


class ItemListCliTests(CliCase):
    """``remove --items -``: the texts as a JSON list on stdin, and the per-item answer a screen matches rows by.

    Review items 1-4 and 6. Each test failed before its fix: the screen put every text on the command line (too
    long past a few hundred texts on Windows; a text ID starting with "-" read as an option), the answer named bare
    IDs (two rows with one ID could not be told apart), a refused value hid which items went, and a project whose
    changes are not allowed answered as if the texts were removed.
    """

    APP_EN = "lib/l10n/app_en.arb"

    def setUp(self):
        """A writable copy of the ARB fixture."""
        super().setUp()
        self.root = self.copy("arb")

    def add_keys(self, english: dict, german: dict, name: str = "app") -> None:
        """Add texts to the English and German files of resource *name* (files ``<name>_en/de.arb``)."""
        for tag, values in (("en", english), ("de", german)):
            path = self.root / f"lib/l10n/{name}_{tag}.arb"
            data = json.loads(path.read_text(encoding="utf-8")) if path.is_file() else {"@@locale": tag}
            data.update(values)
            path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")

    def register(self, approved: bool = True) -> None:
        """Register the copy as demo_arb, with or without allowed changes."""
        registry = {"schema": "registry.v1", "projects": {"demo_arb": {"path": str(self.root),
                                                                        "migration_approved": approved}}}
        (self.hub / "registry.json").write_text(json.dumps(registry), encoding="utf-8")

    def items_run(self, items: list, *extra: str, click: bool = True) -> tuple[int, str, str]:
        """``remove demo_arb --items - --json`` with *items* as JSON on stdin, clicked unless *click* is false."""
        stdin = Stdin(json.dumps(items), False)
        env = {"SAROPA_TRANSLATE_CLICK": "confirmed"} if click else {}
        with mock.patch.dict("os.environ", env), mock.patch("hub.engines.gate.agent_variables", return_value=[]):
            return self.run_cli("remove", "demo_arb", "--items", "-", "--json",
                                "--backup-root", str(self.tmp / "backups"), *extra, stdin=stdin)

    def test_dash_key_and_stdin_list(self):
        """Items 3 and 6: a text ID starting with "-" goes through the stdin list and is removed."""
        self.add_keys({"-dash": "Dash"}, {"-dash": "Strich"})
        self.register()
        code, out, err = self.items_run([{"resource": self.APP_EN, "key": "-dash"},
                                         {"resource": self.APP_EN, "key": "unusedKey"}])
        self.assertEqual(code, 0, err)
        doc = json.loads(out)
        self.assertEqual(sorted((i["resource"], i["key"]) for i in doc["removed_items"]),
                         [(self.APP_EN, "-dash"), (self.APP_EN, "unusedKey")])
        german = json.loads((self.root / "lib/l10n/app_de.arb").read_text(encoding="utf-8"))
        self.assertNotIn("-dash", german)

    def test_large_list_is_one_plan(self):
        """Item 3: 600 texts (a command line of that size breaks on Windows) are one preview from stdin."""
        keys = [f"spare{i:03d}" for i in range(600)]
        self.add_keys({k: f"Spare text {k[5:]}" for k in keys}, {k: f"Ersatz {k[5:]}" for k in keys})
        # As many texts read by the code: a catalog mostly unused is a scan the tool does not trust (scan_untrusted).
        used = [f"used{i:03d}" for i in range(700)]
        self.add_keys({k: f"Used {k[4:]}" for k in used}, {})
        (self.root / "lib/src/more.dart").write_text("".join(f"final u{i} = lookup('{k}');\n" for i, k in enumerate(used)),
                                                    encoding="utf-8")
        self.register()
        code, out, err = self.items_run([{"resource": self.APP_EN, "key": k} for k in keys], "--preview",
                                        click=False)
        self.assertEqual(code, 0, err)
        self.assertEqual(len(json.loads(out)["removed_items"]), 600)

    def test_bad_list_is_refused_with_a_reason(self):
        """A list that is not JSON items is refused before anything is read or written."""
        self.register()
        before = (self.root / "lib/l10n/app_de.arb").read_bytes()
        code, _, err = self.items_run([{"resource": self.APP_EN}])
        self.assertEqual(code, 1)
        self.assertIn("list of texts", err)
        self.assertEqual((self.root / "lib/l10n/app_de.arb").read_bytes(), before)

    def test_not_approved_answer_says_nothing_was_written(self):
        """Item 4: changes not allowed: written false and no removed text, so no screen can claim a removal."""
        self.register(approved=False)
        before = (self.root / "lib/l10n/app_de.arb").read_bytes()
        code, out, err = self.items_run([{"resource": self.APP_EN, "key": "unusedKey"}])
        self.assertEqual(code, 0, err)
        doc = json.loads(out)
        # Before: removed_keys came from the preview (["unusedKey"]) beside written false.
        self.assertEqual((doc["written"], doc["removed"], doc["removed_keys"], doc["removed_items"], doc["backup_run"]),
                         (False, 0, [], [], None))
        self.assertEqual((self.root / "lib/l10n/app_de.arb").read_bytes(), before)

    def test_items_with_one_id_are_told_apart_by_file(self):
        """Item 2: one ID in two resources; its translation in one is kept for an unscanned reader, in the other removed.

        Before: removed_keys ["shared"], so a screen hid both rows although one translation stayed.
        """
        web_en = "lib/l10n/web_en.arb"
        self.add_keys({"shared": "Shared"}, {"shared": "Geteilt"})
        self.add_keys({"shared": "Shared web"}, {"shared": "Geteilt web"}, name="web")
        (self.root / "lib/l10n/legacy_en.arb").write_text('{"@@locale": "en", "shared": "Legacy"}', encoding="utf-8")
        path = self.root / ".saropa/translate/config.json"
        config = json.loads(path.read_text(encoding="utf-8"))
        (self.root / "web").mkdir()
        (self.root / "web/page.dart").write_text("final a = lookup('webUsed');\n", encoding="utf-8")
        self.add_keys({"webUsed": "Used"}, {"webUsed": "Benutzt"}, name="web")
        config["resources"] += [
            {"name": "web", "adapter": "arb", "source": web_en, "pattern": "lib/l10n/web_{file_tag}.arb",
             "locales": ["de"], "key_scan": {"functions": ["lookup"], "sources": ["web/**/*.dart"]}},
            # Not scanned and reading web's German file: the entry stays there for it.
            {"name": "legacy", "adapter": "arb", "source": "lib/l10n/legacy_en.arb",
             "pattern": "lib/l10n/web_{file_tag}.arb", "locales": ["de"], "key_scan": {"enabled": False}}]
        path.write_text(json.dumps(config), encoding="utf-8")
        self.register()
        code, out, err = self.items_run([{"resource": self.APP_EN, "key": "shared"},
                                         {"resource": web_en, "key": "shared"}])
        self.assertEqual(code, 0, err)
        doc = json.loads(out)
        self.assertEqual([(i["resource"], i["key"]) for i in doc["removed_items"]], [(self.APP_EN, "shared")])
        self.assertEqual([(i["resource"], i["key"]) for i in doc["kept_items"]], [(web_en, "shared")])

    def test_refused_value_names_its_item_and_keeps_undo(self):
        """Item 1: one blocked value: exit 1, yet the answer says what was written, which item was refused, and Undo."""
        self.add_keys({"spareKey": "Spare"}, {"spareKey": "Ersatz"})
        from hub.memory._common import StringId
        from hub.memory.levels import LevelStore
        LevelStore.for_project(self.root).transition(StringId("lib/l10n/app_de.arb", "unusedKey", "de"), "block",
                                                     "owner", "o", reason="r", initial="translated")
        self.register()
        code, out, err = self.items_run([{"resource": self.APP_EN, "key": "unusedKey"},
                                         {"resource": self.APP_EN, "key": "spareKey"}])
        self.assertEqual(code, 1, err)
        doc = json.loads(out)
        self.assertTrue(doc["written"])
        self.assertEqual([(i["resource"], i["key"]) for i in doc["removed_items"]], [(self.APP_EN, "spareKey")])
        self.assertEqual([(i["resource"], i["key"], i["codes"]) for i in doc["refused_items"]],
                         [(self.APP_EN, "unusedKey", ["blocked"])])
        self.assertTrue(doc["backup_run"])


    def _fail_second_write(self):
        """A c6_writer replacement whose second value raises, after the first was really written."""
        from hub.keyscan import remove as remove_mod
        real = remove_mod.c6_writer

        def make(project, run_id, reason, provenance=None):
            inner = real(project, run_id, reason, provenance)
            calls = []

            class Failing:
                """Delegates to C6; the second call fails like a disk error mid-removal."""
                check = getattr(inner, "check", None)

                def __call__(self, *args, **kwargs):
                    calls.append(1)
                    if len(calls) == 2:
                        raise RuntimeError("disk gone")
                    return inner(*args, **kwargs)
            return Failing()
        return make

    def test_error_after_a_write_reports_it_and_offers_undo(self):
        """Gap a: an error after the first value was written still answers with what went, and Undo works."""
        self.add_keys({"spareKey": "Spare"}, {"spareKey": "Ersatz"})
        self.register()
        before = {p: p.read_bytes() for p in self.root.rglob("*.arb")}
        with mock.patch("hub.cli.keyscan.c6_writer", self._fail_second_write()):
            code, out, err = self.items_run([{"resource": self.APP_EN, "key": "unusedKey"},
                                             {"resource": self.APP_EN, "key": "spareKey"}])
        self.assertEqual(code, 1, err)
        doc = json.loads(out)
        self.assertTrue(doc["written"])
        self.assertEqual(doc["removed"], 1)
        self.assertIn("disk gone", doc["interrupted"])
        self.assertTrue(doc["backup_run"])
        # The run id is told on stderr before the first write (gap c).
        self.assertIn(doc["backup_run"], err)
        code, out, err = self.run_restore("demo_arb", f"--run={doc['backup_run']}", "--apply", "--json",
                                          "--backup-root", str(self.tmp / "backups"))
        self.assertEqual(code, 0, err)
        self.assertEqual({p: p.read_bytes() for p in self.root.rglob("*.arb")}, before)

    def _errors_log(self) -> str:
        """The error log's text in a log folder private to this test (empty when nothing was written)."""
        from hub import crash  # noqa: PLC0415

        path = crash.errors_log_path()
        return path.read_text(encoding="utf-8") if path.exists() else ""

    def test_failed_close_of_an_interrupted_removal_is_logged_and_the_answer_still_comes(self):
        """The run close that follows a failed removal used to fail silently; now the failure is logged.

        Pins both halves: the close error reaches errors.log (so the unverified run can be found by its id), and it
        never replaces the original failure, which still produces the interrupted answer with Undo.
        """
        import log_layout  # noqa: PLC0415

        self.add_keys({"spareKey": "Spare"}, {"spareKey": "Ersatz"})
        self.register()
        logs = self.tmp / "logs"
        with mock.patch.dict("os.environ", {log_layout.LOG_DIR_ENV: str(logs)}), \
                mock.patch("hub.cli.keyscan.c6_writer", self._fail_second_write()), \
                mock.patch("hub.cli.keyscan.end_run", side_effect=OSError("close refused")):
            code, out, err = self.items_run([{"resource": self.APP_EN, "key": "unusedKey"},
                                             {"resource": self.APP_EN, "key": "spareKey"}])
            text = self._errors_log()
        self.assertEqual(code, 1, err)
        doc = json.loads(out)
        # The original failure (not the close failure) is what the answer reports.
        self.assertIn("disk gone", doc["interrupted"])
        self.assertTrue(doc["backup_run"])
        self.assertIn("keyscan end_run keyscan-", text)
        self.assertIn("close refused", text)

    def test_failed_close_before_any_write_is_logged_and_the_original_error_goes_up(self):
        """With nothing written the original error is raised unchanged, and the failed close is still on record."""
        import log_layout  # noqa: PLC0415

        self.register()

        def boom(*_a, **_k):
            raise RuntimeError("disk gone")
        logs = self.tmp / "logs2"
        with mock.patch.dict("os.environ", {log_layout.LOG_DIR_ENV: str(logs)}), \
                mock.patch("hub.cli.keyscan.c6_writer", lambda *a, **k: boom), \
                mock.patch("hub.cli.keyscan.end_run", side_effect=OSError("close refused")):
            with self.assertRaises(RuntimeError) as caught:
                self.items_run([{"resource": self.APP_EN, "key": "unusedKey"}])
            text = self._errors_log()
        self.assertEqual(str(caught.exception), "disk gone")
        self.assertIn("close refused", text)

    def test_error_in_a_later_file_keeps_undo_for_the_files_written(self):
        """Review (keyscan_review): a stop before the last file was reached still leaves a working Undo.

        C6 copies a file only just before its first write, so a file the run never reached has no copy. The
        whole-file record named it anyway and Undo refused the whole run (bad backup) although files had changed.
        """
        french = self.root / "lib/l10n/app_fr.arb"
        french.write_text(json.dumps({"@@locale": "fr", "unusedKey": "Inutilise"}, ensure_ascii=False), encoding="utf-8")
        # The project must list French, or the removal never plans its file.
        config = self.root / ".saropa/translate/config.json"
        config.write_text(config.read_text(encoding="utf-8").replace('"de"', '"de", "fr"'), encoding="utf-8")
        self.register()
        before = {p: p.read_bytes() for p in self.root.rglob("*.arb")}
        with mock.patch("hub.cli.keyscan.c6_writer", self._fail_second_write()):
            code, out, err = self.items_run([{"resource": self.APP_EN, "key": "unusedKey"}])
        doc = json.loads(out)
        self.assertEqual((code, doc["removed"]), (1, 1), err)
        self.assertTrue(doc["backup_run"])
        code, out, err = self.run_restore("demo_arb", f"--run={doc['backup_run']}", "--apply", "--json",
                                          "--backup-root", str(self.tmp / "backups"))
        self.assertEqual(code, 0, out + err)
        self.assertEqual({p: p.read_bytes() for p in self.root.rglob("*.arb")}, before)

    def test_error_before_any_write_claims_nothing(self):
        """Gap a: an error on the first value writes nothing, so no removal is claimed and the error goes up."""
        self.register()

        def boom(*_a, **_k):
            raise RuntimeError("disk gone")
        with mock.patch("hub.cli.keyscan.c6_writer", lambda *a, **k: boom):
            with self.assertRaises(RuntimeError):
                self.items_run([{"resource": self.APP_EN, "key": "unusedKey"}])

    def test_undo_record_failure_says_so_and_names_the_backup(self):
        """Gap b: values removed but no Undo recorded: the answer says so and names the folder with the old files."""
        self.register()
        with mock.patch("hub.cli.keyscan.file_undo.finish", side_effect=BackupError("record failed")):
            code, out, err = self.items_run([{"resource": self.APP_EN, "key": "unusedKey"}])
        doc = json.loads(out)
        self.assertEqual((doc["written"], doc["removed"], doc["backup_run"]), (True, 1, None))
        self.assertTrue(doc["backup_folder"])
        self.assertTrue(Path(doc["backup_folder"]).is_dir())

    def test_undo_record_failure_text_mode_says_no_undo(self):
        """Gap b: the plain output no longer leaves "a backup is kept" as the only claim; it says Undo is missing."""
        self.register()
        with mock.patch("hub.cli.keyscan.file_undo.finish", side_effect=BackupError("record failed")), \
                mock.patch.dict("os.environ", {"SAROPA_TRANSLATE_CLICK": "confirmed"}), \
                mock.patch("hub.engines.gate.agent_variables", return_value=[]):
            code, out, _ = self.run_cli("remove", "demo_arb", "unusedKey", "--resource", "app",
                                        "--backup-root", str(self.tmp / "backups"))
        self.assertIn("Undo could not be recorded", out)

    def test_record_run_makes_a_cut_off_run_undoable(self):
        """Gap c: a run with no record (hard stop, unreadable answer) gets its Undo from --record-run."""
        self.register()
        before = {p: p.read_bytes() for p in self.root.rglob("*.arb")}
        with mock.patch("hub.cli.keyscan.file_undo.finish", side_effect=BackupError("cut off")):
            _, _, err = self.items_run([{"resource": self.APP_EN, "key": "unusedKey"}])
        run = next(line.split()[2] for line in err.splitlines() if line.startswith("Removal run "))
        backups = str(self.tmp / "backups")
        code, out, err = self.run_cli("remove", "demo_arb", "--record-run", run, "--json", "--backup-root", backups)
        self.assertEqual(code, 0, err)
        self.assertEqual(json.loads(out)["backup_run"], run)
        code, _, err = self.run_restore("demo_arb", f"--run={run}", "--apply", "--json", "--backup-root", backups)
        self.assertEqual(code, 0, err)
        self.assertEqual({p: p.read_bytes() for p in self.root.rglob("*.arb")}, before)

    def test_record_run_unknown_run_is_refused(self):
        """Gap c: a run id with no backup is refused with its reason, nothing is recorded."""
        self.register()
        code, out, _ = self.run_cli("remove", "demo_arb", "--record-run", "keyscan-none", "--json",
                                    "--backup-root", str(self.tmp / "backups"))
        self.assertEqual(code, 1)
        self.assertFalse(json.loads(out)["recorded"])


if __name__ == "__main__":
    unittest.main()
