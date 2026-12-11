"""Tests for the ``setup`` subcommand (WS22): check, preview and the typed confirmation.

Why: the CLI is the button's twin, so ``setup fix`` must refuse unless a
person types "yes" on an interactive terminal; piped input (a script or an
agent) never confirms. ``check`` and ``--preview`` change nothing.
"""
from __future__ import annotations

import sys
from pathlib import Path

# Cache isolation first (repo rule), then the hub test environment (WS01).
_TESTS = Path(__file__).resolve().parent
sys.path.insert(0, str(_TESTS.parents[1] / "i18n" / "tests"))
import _isolation  # noqa: E402,F401
sys.path.insert(0, str(_TESTS))
import _hub_env  # noqa: E402,F401  (after _isolation)

import io  # noqa: E402
import json  # noqa: E402
import tempfile  # noqa: E402
import unittest  # noqa: E402

from hub.cli import setup as cli  # noqa: E402
from hub.l10n import Localizer  # noqa: E402
from hub.setup import INSTRUCTIONS, SetupContext, SetupItem, read_log  # noqa: E402

FIX = _hub_env.fixture_dir("setup")
REGISTRY = json.loads((FIX / "registry.json").read_text(encoding="utf-8"))["models"]


class FakeTty(io.StringIO):
    """stdin that claims to be an interactive terminal."""

    def isatty(self) -> bool:
        """A person at a terminal."""
        return True


class FakePull:
    """Records pulls."""

    def __init__(self):
        """None yet."""
        self.pulled: list[str] = []

    def pull(self, tag):
        """Record only."""
        self.pulled.append(tag)


class CliTests(unittest.TestCase):
    """Text and JSON check, preview, and the confirmation rules."""

    def setUp(self):
        """Temp root without a backups folder, settings file, fake client."""
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        for name in ("settings", "logs", "cache"):
            (self.root / name).mkdir()
        self.settings = self.root / "settings.json"
        self.settings.write_text(json.dumps({"paths": {"root": str(self.root)},
                                             "model": {"tag": "fake-new:9b"}}), encoding="utf-8")
        self.profile = FIX / "profile_fixable.json"
        self.log = self.root / "logs" / "setup_fixes.jsonl"
        self.pull = FakePull()

    def tearDown(self):
        """Remove the temp root."""
        self._tmp.cleanup()

    def run_cli(self, *argv, stdin=None):
        """Run main with this test's files and a fake context; return (code, output)."""
        ctx = SetupContext(localizer=Localizer(locale="en", read_os=False), registry=REGISTRY,
                           pull_client=self.pull, log_path=self.log)
        out = io.StringIO()
        code = cli.main([argv[0], *argv[1:], "--profile", str(self.profile),
                         "--settings", str(self.settings)],
                        stdin=stdin or io.StringIO(""), stdout=out, context=ctx)
        return code, out.getvalue()

    def test_check_text(self):
        """Text lists states and ends with the summary; nothing is created."""
        code, out = self.run_cli("check")
        self.assertEqual(code, 0)
        self.assertIn("[Can be fixed] folders.backups", out)
        self.assertIn("can be fixed", out.splitlines()[-1])
        self.assertFalse((self.root / "backups").exists())

    def test_check_json(self):
        """JSON is a list of C16 items."""
        code, out = self.run_cli("check", "--json")
        self.assertEqual(code, 0)
        data = json.loads(out)
        ids = {d["item_id"]: d for d in data}
        self.assertEqual(ids["models.missing:fake-new:9b"]["download_bytes"], 5_000_000_000)
        self.assertEqual(ids["folders.backups"]["state"], "fixable")

    def test_preview_changes_nothing(self):
        """--preview prints the lines and the size, and does not pull."""
        code, out = self.run_cli("fix", "models.missing:fake-new:9b", "--preview")
        self.assertEqual(code, 0)
        self.assertIn("Download fake-new:9b with ollama pull (5.0 GB).", out)
        self.assertIn("Download size: 5.0 GB.", out)
        self.assertEqual(self.pull.pulled, [])

    def test_fix_refuses_piped_input(self):
        """Piped "yes" is not a confirmation."""
        code, out = self.run_cli("fix", "models.missing:fake-new:9b", stdin=io.StringIO("yes\n"))
        self.assertEqual(code, 1)
        self.assertIn("interactive terminal", out)
        self.assertEqual(self.pull.pulled, [])
        self.assertEqual(read_log(self.log), [])

    def test_fix_declined(self):
        """Anything but yes at the prompt leaves everything unchanged."""
        code, _out = self.run_cli("fix", "folders.backups", stdin=FakeTty("no\n"))
        self.assertEqual(code, 1)
        self.assertFalse((self.root / "backups").exists())

    def test_fix_confirmed(self):
        """Typed yes on a terminal applies the fix as "cli" and logs it."""
        code, out = self.run_cli("fix", "models.missing:fake-new:9b", stdin=FakeTty("yes\n"))
        self.assertEqual(code, 0, out)
        self.assertEqual(self.pull.pulled, ["fake-new:9b"])
        log = read_log(self.log)
        self.assertEqual([r["event"] for r in log], ["go_ahead", "fix"])
        self.assertEqual(log[0]["confirmed_by"], "cli")

    def test_fix_on_an_item_already_done(self):
        """An item that is already in order has nothing to apply and says so, without failing."""
        code, out = self.run_cli("fix", "python.version", stdin=FakeTty("yes\n"))
        self.assertEqual(code, 0, out)
        self.assertIn("Nothing to do.", out)
        self.assertEqual(read_log(self.log), [])

    def test_a_step_done_by_hand_prints_its_steps(self):
        """An instructions item answers with its own steps, not "run setup check"."""
        ctx = SetupContext(localizer=Localizer(locale="en", read_os=False))
        item = SetupItem("ollama.running", INSTRUCTIONS, "setup.ollama.not_running", instructions=["Start Ollama."])
        self.assertEqual(cli._why_not(ctx, item, item.item_id), "This cannot be done from here. Start Ollama.")

    def run_running(self, up):
        """``setup fix ollama.running`` against a server whose probe answers *up*."""
        ctx = SetupContext(localizer=Localizer(locale="en", read_os=False), registry=REGISTRY,
                           log_path=self.log, ollama_up=lambda: up)
        out = io.StringIO()
        code = cli.main(["fix", "ollama.running", "--expect", "Start the Ollama server: x", "--profile",
                         str(FIX / "profile_ok.json"), "--settings", str(self.settings)],
                        stdin=io.StringIO(""), stdout=out, context=ctx)
        return code, out.getvalue()

    def test_start_when_already_running_succeeds(self):
        """Fix: a Start Ollama button drawn before Ollama started failed with "has no fix the hub can apply"."""
        code, out = self.run_running(True)
        self.assertEqual(code, 0, out)
        self.assertIn("Nothing to do. The Ollama server is running.", out)
        self.assertEqual(read_log(self.log), [])

    def test_start_when_the_server_does_not_answer_says_what_to_do(self):
        """A probe that cannot tell never starts a second server; the line says what to do."""
        code, out = self.run_running(None)
        self.assertEqual(code, 1)
        self.assertIn("Quit Ollama from its tray icon", out)

    def test_missing_profile(self):
        """An unreadable profile file stops with the pc_profile hint."""
        self.profile = self.root / "absent.json"
        code, out = self.run_cli("check")
        self.assertEqual(code, 1)
        # The hint names the translate.py command (scripts/pc_profile.py moved there).
        self.assertIn("translate.py pc_profile --write", out)

    def test_dispatcher_runs_setup(self):
        """hub.cli finds setup as a subcommand and its nested check/fix dest does not clobber "setup".

        Why: the dispatcher reads args.command to pick the module; setup's own
        check/fix choice is stored under ACTION_DEST so the two never collide.
        """
        from hub import cli as hub_cli  # noqa: PLC0415 - only this test needs the dispatcher

        self.assertIn("setup", hub_cli.discover())
        parser = hub_cli.build_parser(hub_cli.discover())
        args = parser.parse_args(["setup", "fix", "python.version", "--preview"])
        self.assertEqual(args.command, "setup")
        self.assertEqual(getattr(args, cli.ACTION_DEST), "fix")
        self.assertTrue(args.preview)

    def test_bad_settings(self):
        """A settings file that is not a JSON object is reported."""
        self.settings.write_text("[1, 2]", encoding="utf-8")
        code, out = self.run_cli("check")
        self.assertEqual(code, 1)
        self.assertIn("could not be read", out)

    def test_default_context_capabilities(self):
        """The real context: WS20 key status, WS10 pulls, no settings writer for a file, log under logs."""
        from hub.setup import live
        ctx = cli.default_context({"paths": {"root": str(self.root)}})
        self.assertIsInstance(ctx.pull_client, live.OllamaPull)
        # The server status is a read-only check: always asked, with no person needed.
        self.assertIsNotNone(ctx.ollama_up)
        self.assertIsNone(ctx.settings_writer)
        self.assertEqual(ctx.log_path, self.root / "logs" / "setup_fixes.jsonl")
        self.assertIsNone(cli.default_context({}).log_path)
        # Key presence comes from the WS20 store (C13 key_status), never get_key.
        from hub.keystore import key_status
        self.assertIs(ctx.key_status, key_status)


if __name__ == "__main__":
    unittest.main()
