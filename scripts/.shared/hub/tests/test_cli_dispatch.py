"""Dispatcher and status (WS07 task 2): discovery, unknown command, read-only status.

Why these tests: other workstreams add subcommands as modules the
dispatcher must find without editing it; an unknown command must exit 2
(argparse usage error, so scripts can tell misuse from failure); and status,
the default with no command (ruling R3), must never write a file.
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
import io  # noqa: E402
import json  # noqa: E402
import os  # noqa: E402
import tempfile  # noqa: E402
import unittest  # noqa: E402

from hub import cli  # noqa: E402

FIXTURES = _hub_env.fixture_dir("audit")


def run_cli(*argv: str) -> tuple[int, str, str]:
    """Run the CLI in English with captured output; returns ``(code, stdout, stderr)``."""
    out, err = io.StringIO(), io.StringIO()
    code = 0
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        try:
            code = cli.main(["--ui-locale", "en", *argv])
        except SystemExit as exc:  # argparse exits on usage errors
            code = int(exc.code or 0)
    return code, out.getvalue(), err.getvalue()


def tree(folder: Path) -> list[str]:
    """Every path under *folder*, relative and sorted (to prove nothing was written)."""
    return sorted(p.relative_to(folder).as_posix() for p in folder.rglob("*"))


class DiscoveryTests(unittest.TestCase):
    """Subcommand modules are found, helpers are not."""

    def test_finds_every_ws07_command(self):
        """status, audit, scan, findings, doctor and settings are subcommands."""
        names = set(cli.discover())
        self.assertTrue({"status", "audit", "scan", "findings", "doctor", "settings"} <= names)

    def test_private_helpers_are_not_commands(self):
        """``_common`` stays a helper (leading underscore)."""
        self.assertNotIn("_common", cli.discover())
        for module in cli.discover().values():
            for attr in cli.REQUIRED:
                self.assertTrue(hasattr(module, attr), f"{module.__name__} lacks {attr}")


def _dests(parser) -> set[str]:
    """Every option dest of *parser* and of all its nested subparsers."""
    import argparse  # noqa: PLC0415 - only this walk needs the action types

    found: set[str] = set()
    for action in parser._actions:  # noqa: SLF001 - argparse has no public walk
        # Nested subcommands (setup check/fix, levels list/...) hold more options.
        if isinstance(action, argparse._SubParsersAction):  # noqa: SLF001
            for child in action.choices.values():
                found |= _dests(child)
        elif action.option_strings:
            found.add(action.dest)
    return found


class HubRootGuardTests(unittest.TestCase):
    """A subcommand with its own hub-root option honors the global --settings-dir.

    Why: setup's --root silently ignored --settings-dir, so a check read, and
    a fix wrote into, the default per-user hub folder instead of the one
    named. The dispatcher now copies --settings-dir into the option a module
    names in HUB_ROOT_DEST; this guard fails when a module adds a root-style
    option without declaring it.
    """

    def test_every_root_style_option_is_declared(self):
        """Each subcommand whose options include a root-style dest names it in HUB_ROOT_DEST."""
        parser = cli.build_parser(cli.discover())
        subparsers = next(a for a in parser._actions  # noqa: SLF001
                          if a.__class__.__name__ == "_SubParsersAction")
        for name, module in cli.discover().items():
            with self.subTest(command=name):
                root_like = _dests(subparsers.choices[name]) & cli.ROOT_STYLE_DESTS
                # At most one hub-root option per command, and it must be declared.
                self.assertLessEqual(len(root_like), 1, root_like)
                if root_like:
                    self.assertEqual(getattr(module, "HUB_ROOT_DEST", None), next(iter(root_like)))

    def test_settings_dir_fills_the_declared_option(self):
        """--settings-dir reaches setup's --root through main; an explicit --root wins."""
        from unittest import mock  # noqa: PLC0415 - only this test replaces the runner

        setup = cli.discover()["setup"]
        seen = []
        # Record the namespace setup would run with; no check runs.
        with mock.patch.object(setup, "_execute", side_effect=lambda a: seen.append(a) or 0), \
                tempfile.TemporaryDirectory() as tmp:
            run_cli("--settings-dir", tmp, "setup", "check")
            run_cli("--settings-dir", tmp, "setup", "check", "--root", str(Path(tmp) / "other"))
        self.assertEqual(seen[0].root, Path(tmp))
        self.assertEqual(seen[1].root, Path(tmp) / "other")
        # Neither option: the value is left to hub_root's default (checked
        # on a namespace, so no real settings folder is read).
        import argparse  # noqa: PLC0415

        args = argparse.Namespace(settings_dir=None, root=None)
        cli.fill_hub_root(setup, args)
        self.assertIsNone(args.root)


class DispatchTests(unittest.TestCase):
    """Exit codes and the default command."""

    def setUp(self):
        """Empty hub folder per test."""
        self._tmp = tempfile.TemporaryDirectory(prefix="saropa_cli_test_")
        self.root = Path(self._tmp.name)

    def tearDown(self):
        """Remove the temp folder."""
        self._tmp.cleanup()

    def test_unknown_command_exits_2(self):
        """argparse usage error: exit 2 and a message on stderr."""
        code, _, err = run_cli("--settings-dir", str(self.root), "no-such-command")
        self.assertEqual(code, 2)
        self.assertIn("invalid choice", err)

    def test_no_command_prints_status_and_writes_nothing(self):
        """R3: no subcommand is read-only status; the hub folder stays empty."""
        code, out, _ = run_cli("--settings-dir", str(self.root))
        self.assertEqual(code, 0)
        self.assertIn("Saropa Translate status (read only)", out)
        self.assertIn("No projects registered.", out)
        self.assertIn("No audit yet.", out)
        self.assertEqual(tree(self.root), [])

    def test_status_lists_projects_and_last_audit_without_writing(self):
        """With a registry and an audit file, status shows both and changes no file."""
        registry = {"schema": "registry.v1", "projects": {
            "seeded_app": {"path": str(FIXTURES / "seeded"), "active": True, "migration_approved": True},
            "other": {"path": str(self.root / "missing"), "active": False}}}
        (self.root / "registry.json").write_text(json.dumps(registry), encoding="utf-8")
        (self.root / "audits").mkdir()
        (self.root / "audits" / "audit-20261201T100000Z.json").write_text(
            json.dumps({"generated_at": "2026-12-01T10:00:00Z", "projects": [{}]}), encoding="utf-8")
        before = {p: p.stat().st_mtime_ns for p in self.root.rglob("*")}
        code, out, _ = run_cli("--settings-dir", str(self.root), "status")
        self.assertEqual(code, 0)
        self.assertIn("Registered projects: 2", out)
        self.assertIn("seeded_app: active, editable", out)
        self.assertIn("other: inactive, not editable", out)
        self.assertIn("Last audit: audit-20261201T100000Z.json", out)
        self.assertEqual({p: p.stat().st_mtime_ns for p in self.root.rglob("*")}, before)

    def test_damaged_registry_is_reported_not_hidden(self):
        """A registry that is not JSON exits 1 instead of showing "no projects"."""
        (self.root / "registry.yaml").write_text("projects:\n  a: {path: x}\n", encoding="utf-8")
        code, out, err = run_cli("--settings-dir", str(self.root))
        self.assertEqual(code, 1)
        self.assertIn("cannot be read", err)
        self.assertNotIn("No projects registered.", out)

    def test_environment_settings_dir_is_used(self):
        """Without --settings-dir the environment override decides the hub folder."""
        old = os.environ.get("SAROPA_TRANSLATE_SETTINGS_DIR")
        os.environ["SAROPA_TRANSLATE_SETTINGS_DIR"] = str(self.root)
        try:
            code, out, _ = run_cli()
        finally:
            # Restore the variable exactly as it was.
            if old is None:
                os.environ.pop("SAROPA_TRANSLATE_SETTINGS_DIR", None)
            else:
                os.environ["SAROPA_TRANSLATE_SETTINGS_DIR"] = old
        self.assertEqual(code, 0)
        self.assertIn(str(self.root), out)

    def test_ui_locale_setting_falls_back_to_english(self):
        """A stored ui_locale without a catalog still prints English (WS21 fallback)."""
        settings_dir = self.root / "settings"
        settings_dir.mkdir()
        (settings_dir / "shared.json").write_text(
            json.dumps({"schema": "settings-shared.v1", "ui_locale": "xx", "shared": {}}), encoding="utf-8")
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = cli.main(["--settings-dir", str(self.root)])
        self.assertEqual(code, 0)
        self.assertIn("Saropa Translate status (read only)", out.getvalue())


def _load_translate_entry():
    """``scripts/translate.py`` loaded as a module (it is an entry script, not a package module)."""
    import importlib.util  # noqa: PLC0415 - only this test class needs it

    spec = importlib.util.spec_from_file_location(
        "translate_entry_for_hub_tests", _hub_env.REPO / "scripts" / "translate.py")
    module = importlib.util.module_from_spec(spec)
    # Registered before exec: the @dataclass in translate.py looks its module
    # up in sys.modules and fails on a module that is not there.
    sys.modules[spec.name] = module
    # Fix: without -B, exec_module writes scripts/__pycache__/translate.*.pyc
    # at the scripts/ root. Bytecode writing is off for this import only.
    saved = sys.dont_write_bytecode
    sys.dont_write_bytecode = True
    try:
        spec.loader.exec_module(module)
    finally:
        sys.dont_write_bytecode = saved
    return module


class EntryPointTests(unittest.TestCase):
    """The hub subcommands are rows of ``scripts/translate.py``.

    The former ``scripts/saropa_translate.py`` entry point was folded into
    translate.py when scripts/ was reduced to translate.py and build.py.
    """

    @classmethod
    def setUpClass(cls):
        """Load translate.py once; loading it runs no command."""
        cls.entry = _load_translate_entry()

    def test_every_hub_subcommand_has_a_row(self):
        """Each discovered hub.cli subcommand is a translate.py row of kind hub, and no row is stale.

        Why: discovery lets a workstream add a module without editing the
        dispatcher, but translate.py has a static table; without this test a
        new module would be unreachable from the entry point.
        """
        rows = {cmd.target for cmd in self.entry.COMMANDS if cmd.kind == "hub"}
        self.assertEqual(rows, set(cli.discover()))
        # The row name is the hub subcommand name, so docs read the same either way.
        for cmd in self.entry.COMMANDS:
            if cmd.kind == "hub":
                self.assertEqual(cmd.name, cmd.target)

    def test_global_options_move_before_the_subcommand(self):
        """--settings-dir and --ui-locale given after the command name reach the hub parser first."""
        argv = self.entry.hub_argv("findings", ["list", "--settings-dir", "D", "--format", "md",
                                                "--ui-locale=en"])
        self.assertEqual(argv, ["--settings-dir", "D", "--ui-locale=en", "findings", "list",
                                "--format", "md"])

    def test_status_row_runs_the_hub_status(self):
        """``translate.py status --settings-dir DIR`` prints the read-only status and writes nothing."""
        with tempfile.TemporaryDirectory(prefix="saropa_cli_entry_") as tmp:
            out = io.StringIO()
            # run_command rebuilds sys.argv for the command; put it back after.
            saved_argv = sys.argv[:]
            try:
                with contextlib.redirect_stdout(out):
                    code = self.entry.main(["status", "--settings-dir", tmp, "--ui-locale", "en"])
            finally:
                sys.argv = saved_argv
            self.assertEqual(code, 0)
            self.assertIn("Saropa Translate status (read only)", out.getvalue())
            self.assertEqual(tree(Path(tmp)), [])


if __name__ == "__main__":
    unittest.main()
