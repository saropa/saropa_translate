"""The common ``--json`` envelope and exit codes (coverage doc gap 4).

Why these tests: a script or agent drives the CLI headless and parses stdout whole, so every subcommand must
take ``--json``, print exactly one document and keep human text off stdout. The walk below reads the REAL
argparse trees (the hub dispatcher and the ``daemon`` group), so a new subcommand without the switch fails here.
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
import os  # noqa: E402
import io  # noqa: E402
import json  # noqa: E402
import subprocess  # noqa: E402
import tempfile  # noqa: E402
import unittest  # noqa: E402
from unittest import mock  # noqa: E402

from hub import cli, envelope  # noqa: E402

# The daemon group is a command file, not a hub subcommand module.
sys.path.insert(0, str(_SHARED / "commands"))
import cmd_daemon  # noqa: E402

# Leaves that may lack --json, with the reason (the hub's own table is JSON_EXEMPT; the daemon has none).
DAEMON_EXEMPT: dict[str, str] = {}


def _flags(parser) -> set[str]:
    """Every option string of one parser."""
    return {o for a in parser._actions for o in a.option_strings}  # noqa: SLF001


def run_main(main, *argv: str) -> tuple[int, str, str]:
    """Run an entry ``main`` with captured output; returns ``(code, stdout, stderr)``."""
    out, err = io.StringIO(), io.StringIO()
    code = 0
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        try:
            code = main(list(argv))
        except SystemExit as exc:  # argparse exits on usage errors and help
            code = int(exc.code or 0)
    return code, out.getvalue(), err.getvalue()


class EveryLeafTakesJsonTests(unittest.TestCase):
    """Walks the real parsers: no subcommand may lack ``--json`` unless listed with a reason."""

    def test_hub_leaves(self) -> None:
        """Every leaf of the dispatcher's parser has --json, except the protocol-stream commands."""
        commands = cli.discover()
        parser = cli.build_parser(commands)
        missing, seen = [], 0
        for path, leaf in cli.leaves(parser, []):
            if not path:  # the bare parser (no command)
                continue
            seen += 1
            if path[0] in cli.JSON_EXEMPT:
                continue
            if "--json" not in _flags(leaf):
                missing.append(" ".join(path))
        self.assertGreater(seen, 100, "the walk found suspiciously few leaves")
        self.assertEqual(missing, [])

    def test_exemptions_have_reasons_and_exist(self) -> None:
        """An allowlist entry names a real command and says why; a stale entry fails."""
        commands = cli.discover()
        for name, reason in cli.JSON_EXEMPT.items():
            self.assertIn(name, commands)
            self.assertGreater(len(reason), 20)
        # And an exempt command really has no --json (otherwise the entry is dead weight).
        parser = cli.build_parser(commands)
        for path, leaf in cli.leaves(parser, []):
            if path and path[0] in cli.JSON_EXEMPT:
                self.assertNotIn("--json", _flags(leaf), path)

    def test_daemon_leaves(self) -> None:
        """Every leaf of the daemon group (serve, open, status, signals, stop, jobs, logs, proposals) has --json."""
        missing, seen = [], 0
        for path, leaf in cli.leaves(cmd_daemon._parser(), []):  # noqa: SLF001
            if not path:
                continue
            seen += 1
            if " ".join(path) not in DAEMON_EXEMPT and "--json" not in _flags(leaf):
                missing.append(" ".join(path))
        self.assertGreater(seen, 15)
        self.assertEqual(missing, [])

    def test_exit_table_is_complete_and_unique(self) -> None:
        """Each exit constant is in the one table, and the daemon group re-exports the same values."""
        values = [v for k, v in vars(envelope).items() if k.startswith("EXIT_") and k != "EXIT_CODES"]
        self.assertEqual(sorted(values), sorted(envelope.EXIT_CODES))
        self.assertEqual(len(values), len(set(values)))
        from daemon import cli_control  # noqa: PLC0415

        self.assertEqual((cli_control.EXIT_NOT_RUNNING, cli_control.EXIT_NOT_FOUND, cli_control.EXIT_NEEDS_YES,
                          cli_control.EXIT_NO_GO_AHEAD), (4, 5, 6, 7))


class EnvelopeTests(unittest.TestCase):
    """``run_json`` and the builders."""

    def test_success_document(self) -> None:
        """A success prints one document; text printed by the command goes to stderr, data it adds is kept."""
        def command() -> int:
            print("human line")
            envelope.add_data(file="x.json")
            return 0

        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stderr(err):
            code = envelope.run_json("demo run", command, out=out)
        doc = json.loads(out.getvalue())
        self.assertEqual(code, 0)
        self.assertEqual((doc["ok"], doc["command"], doc["exit_code"], doc["error"]), (True, "demo run", 0, None))
        self.assertEqual(doc["data"], {"file": "x.json"})
        self.assertIn("human line", err.getvalue())
        self.assertNotIn("human line", out.getvalue())

    def test_failure_quotes_stderr_and_keeps_code(self) -> None:
        """A refusal's own stderr message becomes the why; the exit code is passed through unchanged."""
        def command() -> int:
            print("No such job 'x'.", file=sys.stderr)
            return envelope.EXIT_NOT_FOUND

        out = io.StringIO()
        with contextlib.redirect_stderr(io.StringIO()):
            code = envelope.run_json("demo", command, out=out)
        doc = json.loads(out.getvalue())
        self.assertEqual(code, 5)
        self.assertFalse(doc["ok"])
        self.assertEqual(doc["exit_code"], 5)
        self.assertEqual(set(doc["error"]), {"what", "why", "fix", "paths"})
        self.assertIn("No such job", doc["error"]["why"])
        self.assertTrue(doc["error"]["fix"])

    def test_exception_is_an_envelope_not_a_traceback(self) -> None:
        """A command that raises still leaves one parseable document and exit 1."""
        def command() -> int:
            raise ValueError("boom")

        out = io.StringIO()
        with contextlib.redirect_stderr(io.StringIO()):
            code = envelope.run_json("demo", command, out=out)
        doc = json.loads(out.getvalue())
        self.assertEqual((code, doc["ok"]), (1, False))
        self.assertIn("ValueError: boom", doc["error"]["why"])

    def test_sink_is_closed_after_the_run(self) -> None:
        """add_data outside a run is a no-op and does not leak into the next run."""
        envelope.add_data(stray=1)
        self.assertFalse(envelope.active())
        out = io.StringIO()
        envelope.run_json("demo", lambda: 0, out=out)
        self.assertEqual(json.loads(out.getvalue())["data"], {})

    def test_failure_paths_are_absolute(self) -> None:
        """Files named in an error are absolute."""
        doc = envelope.failure("demo", 1, "what", "why", "fix", ["relative.json"])
        self.assertTrue(Path(doc["error"]["paths"][0]).is_absolute())

    def test_flat_success_keeps_old_top_level_fields(self) -> None:
        """The daemon group's earlier top-level fields survive beside ``data``."""
        doc = envelope.success("daemon jobs list", {"jobs": [1]}, flat=True)
        self.assertEqual(doc["jobs"], [1])
        self.assertEqual(doc["data"], {"jobs": [1]})


class CliBehaviorTests(unittest.TestCase):
    """The dispatcher end to end, on commands that need no project, model or helper."""

    def test_usage_error_with_json_is_one_document(self) -> None:
        """A bad command line with --json exits 2 with an envelope whose why is argparse's own message."""
        code, out, _err = run_main(lambda a: cli.main(["--ui-locale", "en", *a]), "projects", "set-active", "--json")
        doc = json.loads(out)
        self.assertEqual((code, doc["ok"], doc["exit_code"]), (2, False, 2))
        self.assertIn("required", doc["error"]["why"])

    def test_wrapped_command_failure_keeps_its_exit_code(self) -> None:
        """A command that had no --json gets one: its refusal is the envelope, its exit code stays 2."""
        with tempfile.TemporaryDirectory() as hub:
            code, out, err = run_main(lambda a: cli.main(["--ui-locale", "en", "--settings-dir", hub, *a]),
                                      "projects", "approve", "no-such-project", "--json")
        doc = json.loads(out)
        self.assertEqual(code, 2)
        self.assertEqual((doc["ok"], doc["command"], doc["exit_code"]), (False, "projects approve", 2))
        self.assertIn("no-such-project", doc["error"]["why"])
        # The same text a person reads is on stderr.
        self.assertIn("no-such-project", err)

    def test_format_alias_matches_format_json(self) -> None:
        """--json on a command with --format is --format json (same output, nothing re-wrapped)."""
        commands = cli.discover()
        args = cli.build_parser(commands).parse_args(["catalog_check", "proj", "--json"])
        self.assertTrue(args.json_alias)
        self.assertEqual(args._format_dest, "format")  # noqa: SLF001

    def test_existing_json_shape_untouched(self) -> None:
        """A command with its own --json keeps its own flag (dest ``json``), not the envelope switch."""
        args = cli.build_parser(cli.discover()).parse_args(["gates", "folder", "run", "--json"])
        self.assertTrue(args.json)
        self.assertFalse(getattr(args, "envelope_json", False))

    def test_daemon_stop_json_envelope(self) -> None:
        """``daemon stop --json`` with no helper is a clean exit 0 with an envelope (nothing started)."""
        with tempfile.TemporaryDirectory() as hub:
            code, out, _err = run_main(cmd_daemon.main, "--settings-dir", hub, "stop", "--json")
        doc = json.loads(out)
        self.assertEqual((code, doc["ok"], doc["command"]), (0, True, "daemon stop"))
        self.assertFalse(doc["data"]["stopped"])

    def test_daemon_control_without_helper_is_exit_4_with_fix(self) -> None:
        """``daemon jobs list --json`` with no helper: exit 4, what/why/fix, and the old ``todo`` key still there."""
        with tempfile.TemporaryDirectory() as hub:
            code, out, _err = run_main(cmd_daemon.main, "--settings-dir", hub, "jobs", "list", "--json")
        doc = json.loads(out)
        self.assertEqual((code, doc["exit_code"], doc["command"]), (4, 4, "daemon jobs list"))
        self.assertEqual(doc["error"]["todo"], doc["error"]["fix"])
        self.assertTrue(Path(doc["error"]["paths"][0]).is_absolute())

    def test_daemon_usage_error_with_json(self) -> None:
        """A rejected daemon command line with --json is one envelope with exit 2."""
        code, out, _err = run_main(cmd_daemon.main, "jobs", "show", "--json")
        doc = json.loads(out)
        self.assertEqual((code, doc["ok"]), (2, False))


if __name__ == "__main__":
    unittest.main()


class FileDescriptorGuardTests(unittest.TestCase):
    """stdout carries exactly one document even when something writes to file descriptor 1."""

    def _run(self, body: str) -> subprocess.CompletedProcess:
        """Run ``run_json`` in a fresh interpreter (the only way to see real fd 1) with *body* as the command."""
        code = (
            "import sys, os, subprocess\n"
            f"sys.path.insert(0, {str(_SHARED)!r})\n"
            "from hub import envelope\n"
            f"def run():\n{body}\n"
            "sys.exit(envelope.run_json('t', run))\n"
        )
        # _hub_env bans processes process-wide; this test needs a real child, and only runs this interpreter.
        with mock.patch.object(subprocess, "Popen", _hub_env.REAL_POPEN):
            return subprocess.run([sys.executable, "-B", "-c", code], capture_output=True, text=True,
                                  encoding="utf-8", timeout=60, env={**os.environ, "PYTHONUTF8": "1"})

    def test_child_and_raw_fd_writes_do_not_reach_stdout(self) -> None:
        """A child process and an os.write(1) inside the command land on stderr; stdout is one JSON document."""
        proc = self._run(
            "    subprocess.run([sys.executable, '-c', 'print(\"child noise\")'])\n"
            "    os.write(1, b'raw noise\\n')\n"
            "    envelope.add_data(x=1)\n"
            "    return 0\n")
        doc = json.loads(proc.stdout)
        self.assertEqual((proc.returncode, doc["ok"], doc["data"]), (0, True, {"x": 1}))
        self.assertIn("child noise", proc.stderr)
        self.assertIn("raw noise", proc.stderr)

    def test_early_envelope_is_the_only_document(self) -> None:
        """emit_early prints at once and run_json adds no second document, whatever the exit code."""
        proc = self._run(
            "    envelope.emit_early('t', status='started', pid=7)\n"
            "    print('later human text')\n"
            "    return 3\n")
        doc = json.loads(proc.stdout)
        self.assertEqual((proc.returncode, doc["ok"], doc["data"]["status"]), (3, True, "started"))
        self.assertIn("later human text", proc.stderr)
