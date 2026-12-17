"""Tests for tool prerequisites: install, upgrade and start after the click (WS22, owner request).

Why: the old translation scripts checked for Ollama, started its server and
pulled the model. The owner expects the hub to manage prerequisites at
least as fully, always with the user's permission. These tests use a fake
command runner and fake probes. They check that each install, upgrade or
start shows its exact command before the click, runs only after
confirmation, logs its go-ahead record first, and falls back to
instructions when winget or a runner is missing. They also cover the C15
settings bridge.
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

import http.client  # noqa: E402
import json  # noqa: E402
import os  # noqa: E402
import tempfile  # noqa: E402
import unittest  # noqa: E402
from unittest import mock  # noqa: E402

from hub.engines import detach, startguard  # noqa: E402
from hub.l10n import Localizer  # noqa: E402
from hub.setup import FIXABLE, INSTRUCTIONS, OK, UNKNOWN, SetupContext, apply, check_all, find_item, read_log  # noqa: E402
from hub.setup import c15, live, tools  # noqa: E402

FIX = _hub_env.fixture_dir("setup")
STAMP = "2026-01-01T10:00:00+00:00"


def load(name: str) -> dict:
    """A fixture profile by stem."""
    return json.loads((FIX / f"{name}.json").read_text(encoding="utf-8"))


class FakeRunner:
    """Command runner that records commands and the log at the moment each one ran."""

    def __init__(self, log_path: Path, code: int = 0):
        """Exit code *code* for every run."""
        self.log_path = log_path
        self.code = code
        self.ran: list[list[str]] = []
        self.spawned: list[list[str]] = []
        self.log_at_call: list[dict] = []

    def run(self, argv):
        """Record and return the configured exit code."""
        self.ran.append(list(argv))
        self.log_at_call = read_log(self.log_path)
        return self.code

    def spawn(self, argv):
        """Record a detached start."""
        self.spawned.append(list(argv))
        self.log_at_call = read_log(self.log_path)


class PrereqBase(unittest.TestCase):
    """A temp hub root with every folder, a fake runner and a winget on PATH."""

    def setUp(self):
        """Temp root and fakes."""
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        for name in ("settings", "logs", "backups", "cache"):
            (self.root / name).mkdir()
        self.log = self.root / "logs" / "setup_fixes.jsonl"
        self.runner = FakeRunner(self.log)
        self.settings = {"paths": {"root": str(self.root)}, "model": {"tag": "fake-model:7b"}}

    def tearDown(self):
        """Remove the temp root."""
        self._tmp.cleanup()

    def ctx(self, **kw) -> SetupContext:
        """English context: winget found, fake runner, server up unless a test says otherwise."""
        base = {"localizer": Localizer(locale="en", read_os=False), "command_runner": self.runner,
                "which": lambda name: f"C:\\fake\\{name}.exe", "ollama_up": lambda: True,
                "log_path": self.log, "clock": lambda: STAMP}
        base.update(kw)
        return SetupContext(**base)

    def item(self, profile: dict, item_id: str, **kw):
        """One item of *profile* with this test's settings."""
        return find_item(check_all(profile, self.settings, self.ctx(**kw)), item_id)


class InstallTests(PrereqBase):
    """Ollama and Python installs through winget after the click."""

    def no_ollama(self) -> dict:
        """The ok profile without Ollama installed."""
        profile = load("profile_ok")
        profile["ollama"] = {"measured": STAMP, "source": "fixture", "installed": False,
                             "version": None, "install_dir": None, "executable": None}
        return profile

    def test_install_ollama_preview(self):
        """Missing Ollama with winget: fixable, the exact command and the agreements named."""
        item = self.item(self.no_ollama(), "ollama.installed")
        self.assertEqual(item.state, FIXABLE)
        self.assertEqual(item.fix_args["argv"], tools.winget_install(tools.OLLAMA_PACKAGE))
        self.assertEqual(item.preview[0], "Run: winget install --id Ollama.Ollama --exact --source "
                         "winget --accept-package-agreements --accept-source-agreements "
                         "--disable-interactivity")
        self.assertIn("agreements", item.preview[1])

    def test_install_without_winget_or_runner_is_instructions(self):
        """No winget on PATH, no runner, or macOS: the download page instead."""
        for kw in ({"which": lambda name: None}, {"command_runner": None}, {"which": None}):
            item = self.item(self.no_ollama(), "ollama.installed", **kw)
            self.assertEqual(item.state, INSTRUCTIONS, kw)
            self.assertIn("ollama.com/download", item.instructions[0])
        mac = self.no_ollama()
        mac["platform_name"] = "macos"
        self.assertEqual(self.item(mac, "ollama.installed").state, INSTRUCTIONS)

    def test_install_runs_only_after_confirmation_with_go_ahead(self):
        """Unconfirmed: nothing runs. Confirmed: go-ahead logged, then winget runs once."""
        profile = self.no_ollama()
        refused = apply("ollama.installed", "agent", profile=profile, settings=self.settings,
                        context=self.ctx())
        self.assertFalse(refused.applied)
        self.assertEqual(self.runner.ran, [])
        result = apply("ollama.installed", "click", profile=profile, settings=self.settings,
                       context=self.ctx())
        self.assertTrue(result.applied, result)
        self.assertEqual(self.runner.ran, [tools.winget_install(tools.OLLAMA_PACKAGE)])
        self.assertEqual([r["event"] for r in self.runner.log_at_call], ["go_ahead"])
        self.assertEqual(self.runner.log_at_call[0]["argv"][:4],
                         ["winget", "install", "--id", "Ollama.Ollama"])
        self.assertEqual([r["event"] for r in read_log(self.log)], ["go_ahead", "fix"])

    def test_install_failure(self):
        """A non-zero winget exit is a failed, logged result."""
        self.runner.code = 1603
        result = apply("ollama.installed", "cli", profile=self.no_ollama(), settings=self.settings,
                       context=self.ctx())
        self.assertFalse(result.applied)
        self.assertEqual(result.reason, "setup.fix.failed")
        self.assertEqual(read_log(self.log)[-1]["result"], "failed")

    def test_python_old_install(self):
        """Python older than 3.11 with winget: install Python 3.14 after the click."""
        profile = load("profile_ok")
        profile["python"]["version"] = "3.10.4"
        item = self.item(profile, "python.version")
        self.assertEqual(item.state, FIXABLE)
        self.assertEqual(item.fix_args["argv"], tools.winget_install(tools.PYTHON_PACKAGE))
        self.assertIn("new Python", item.preview[-1])


class UpgradeTests(PrereqBase):
    """Ollama upgrades, looked up only on request."""

    def test_no_lookup_without_updates(self):
        """Without --updates there is no update item (winget's source is not contacted)."""
        self.assertIsNone(self.item(load("profile_ok"), "ollama.update"))

    def test_upgrade_available(self):
        """A newer version offered: fixable winget upgrade, both versions shown."""
        asked: list[str] = []

        def offer(pkg):
            """Offer 0.14.0 for Ollama."""
            asked.append(pkg)
            return "0.14.0"

        item = self.item(load("profile_ok"), "ollama.update", upgrade_available=offer)
        self.assertEqual(asked, ["Ollama.Ollama"])
        self.assertEqual(item.state, FIXABLE)
        self.assertEqual(item.params, {"package": "Ollama.Ollama", "version": "0.13.0",
                                       "newer": "0.14.0"})
        self.assertEqual(item.fix_args["argv"], tools.winget_upgrade(tools.OLLAMA_PACKAGE))
        result = apply("ollama.update", "click", profile=load("profile_ok"), settings=self.settings,
                       context=self.ctx(upgrade_available=offer))
        self.assertTrue(result.applied)
        self.assertEqual(self.runner.ran, [tools.winget_upgrade(tools.OLLAMA_PACKAGE)])

    def test_up_to_date(self):
        """Nothing newer: ok."""
        item = self.item(load("profile_ok"), "ollama.update", upgrade_available=lambda p: None)
        self.assertEqual(item.state, OK)

    def test_upgrade_without_winget_is_instructions(self):
        """Newer version but no winget runner: the upgrade command to run by hand."""
        item = self.item(load("profile_ok"), "ollama.update", upgrade_available=lambda p: "0.14.0",
                         command_runner=None)
        self.assertEqual(item.state, INSTRUCTIONS)
        self.assertIn("winget upgrade --id Ollama.Ollama", item.instructions[0])

    def test_parse_upgrade_listing(self):
        """winget list output: the Available column of the matching id row."""
        text = ("Name   Id             Version Available Source\n"
                "--------------------------------------------\n"
                "Ollama Ollama.Ollama  0.13.0  0.14.0    winget\n")
        self.assertEqual(live.parse_upgrade_listing(text, "Ollama.Ollama"), "0.14.0")
        self.assertIsNone(live.parse_upgrade_listing(
            "No installed package found matching input criteria.", "Ollama.Ollama"))
        # A name containing the id as a substring is not a match.
        self.assertIsNone(live.parse_upgrade_listing("Ollama.Ollama.Extra x 1 2 winget",
                                                     "Ollama.Ollama"))


class RunningTests(PrereqBase):
    """The Ollama server answers; if not, start it after the click."""

    def installed(self, install_dir=None, executable="C:\\Ollama\\ollama.exe") -> dict:
        """The ok profile with install folders set."""
        profile = load("profile_ok")
        profile["ollama"].update({"install_dir": install_dir, "executable": executable})
        return profile

    def test_unknown_without_probe(self):
        """No live probe: unknown, never fixable."""
        self.assertEqual(self.item(load("profile_ok"), "ollama.running", ollama_up=None).state,
                         UNKNOWN)

    def test_running_ok(self):
        """Server up: ok."""
        self.assertEqual(self.item(load("profile_ok"), "ollama.running").state, OK)

    def test_start_tray_app(self):
        """Down, tray app present but no known executable: start the tray app detached after the click."""
        app_dir = self.root / "Ollama"
        app_dir.mkdir()
        (app_dir / tools.OLLAMA_APP).write_text("", encoding="utf-8")
        # No known executable: the tray app is the only way. With one, serve wins (test_start_prefers_serve_over_tray_app).
        profile = self.installed(str(app_dir), None)
        item = self.item(profile, "ollama.running", ollama_up=lambda: False)
        self.assertEqual(item.state, FIXABLE)
        self.assertEqual(item.fix_args["argv"], [str(app_dir / tools.OLLAMA_APP)])
        self.assertIn("127.0.0.1", item.preview[1])
        self.assertEqual(self.runner.spawned, [])
        # The fix waits for the server: it answers once the program was spawned. A lock of this test's own.
        with mock.patch.object(startguard, "lock_path", lambda: self.root / "start.lock"):
            result = apply("ollama.running", "click", profile=profile, settings=self.settings,
                           context=self.ctx(ollama_up=lambda: bool(self.runner.spawned)))
        self.assertTrue(result.applied)
        self.assertEqual(self.runner.spawned, [[str(app_dir / tools.OLLAMA_APP)]])
        self.assertEqual([r["event"] for r in self.runner.log_at_call], ["go_ahead"])

    def test_start_prefers_serve_over_tray_app(self):
        """Fix: the tray app writes its own server.log on the system drive; a known executable runs ``serve`` so its
        output goes to the tool's log file."""
        app_dir = self.root / "Ollama"
        app_dir.mkdir()
        (app_dir / tools.OLLAMA_APP).write_text("", encoding="utf-8")
        argv = tools.start_command("windows", {"install_dir": str(app_dir), "executable": "C:\\Ollama\\ollama.exe"})
        self.assertEqual(argv, ["C:\\Ollama\\ollama.exe", "serve"])

    def test_start_serve_fallback(self):
        """No tray app: ``ollama serve`` from the probed executable (what the old scripts ran)."""
        item = self.item(self.installed(None), "ollama.running", ollama_up=lambda: False)
        self.assertEqual(item.fix_args["argv"], ["C:\\Ollama\\ollama.exe", "serve"])

    def test_start_unknown_executable(self):
        """No known executable: instructions to start it from the Start menu."""
        item = self.item(self.installed(None, None), "ollama.running", ollama_up=lambda: False)
        self.assertEqual(item.state, INSTRUCTIONS)
        self.assertIn("Start menu", item.instructions[0])

    def test_macos_start(self):
        """macOS: open -a Ollama."""
        self.assertEqual(tools.start_command("macos", {}), ["open", "-a", "Ollama"])

    def test_not_installed_has_no_running_item(self):
        """Without Ollama the server check is not shown (install comes first)."""
        profile = load("profile_ok")
        profile["ollama"]["installed"] = False
        self.assertIsNone(self.item(profile, "ollama.running", ollama_up=lambda: False))


class C15BridgeTests(unittest.TestCase):
    """The setup settings come from the hub settings library; setting fixes write C15 requests."""

    def setUp(self):
        """A temp hub root."""
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)

    def tearDown(self):
        """Remove it."""
        self._tmp.cleanup()

    def test_read_defaults(self):
        """An empty hub root and no pickable model: the root path only (no model, no cache override)."""
        with mock.patch.object(c15, "automatic_pick", return_value=None):
            self.assertEqual(c15.settings_from_hub(self.root), {"paths": {"root": str(self.root)}})

    @staticmethod
    def _picked(tag, card_gb, need_gb, source="card"):
        """The shape ``c15.automatic_pick`` returns, for the tests that stand in for it."""
        return {"tag": tag, "source": source, "card_gb": card_gb, "need_gb": need_gb}

    def test_automatic_pick_reports_card_and_need(self):
        """The pick carries the card reading and the model's need (the note's reason); no card gives None."""
        from hub.models import model_pick
        with mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop(model_pick.PIN_ENV, None)
            got = self._pick_full(8.0)
            self.assertEqual((got["tag"], got["source"], got["card_gb"], got["need_gb"]), ("fake-mid:8b", "card", 8.0, 6.0))
            got = self._pick_full(None)
            self.assertEqual((got["tag"], got["source"], got["card_gb"]), ("fake-small:4b", "no_gpu", None))

    def _pick_full(self, card_gb):
        """``c15.automatic_pick`` with the same fakes as ``_pick_with`` (no card, registry file or network)."""
        from hub.engines import upgrade
        from hub.models import model_pick
        from hub.pc_profile import collect, live

        def row(tag, need):
            return {"tag": tag, "stamp": tag.replace(":", "_"), "size": "5 GB", "vram_need_gb": {"value": need}}
        models = [{"id": "fake", "engine": "ollama", "versions": [row("fake-big:14b", 10), row("fake-mid:8b", 6),
                                                                   row("fake-small:4b", 3)]}]
        meta = {"default_ladder": ["fake-big:14b", "fake-mid:8b", "fake-small:4b"], "no_gpu_default": "fake-small:4b"}
        with mock.patch.object(model_pick, "load", return_value=(models, meta)), \
                mock.patch.object(collect, "default_context", return_value=None), \
                mock.patch.object(live, "SystemResources", return_value=None), \
                mock.patch.object(upgrade, "read_card", return_value=upgrade.Card(card_gb)):
            return c15.automatic_pick(self.root)

    def test_automatic_pick_without_selection_file(self):
        """No selection.json: the tool's automatic pick is the model tag, and nothing is written."""
        from hub.models import model_pick
        env = {k: v for k, v in os.environ.items() if k != model_pick.PIN_ENV}
        with mock.patch.dict(os.environ, env, clear=True), \
                mock.patch.object(c15, "automatic_pick", return_value=self._picked("fake-auto:9b", 12.0, 8.0)):
            got = c15.settings_from_hub(self.root)
        # The flag lets the setup check say "using automatic pick" and offer Make Default.
        # The card reading and the model's need ride along, so the note can say why this model.
        self.assertEqual(got["model"], {"tag": "fake-auto:9b", "automatic": True, "card_gb": 12.0, "need_gb": 8.0})
        self.assertFalse((self.root / "models" / "selection.json").exists())

    def test_stored_selection_beats_automatic_pick(self):
        """A stored selection is used and the automatic pick is never consulted."""
        from hub.models import model_settings
        model_settings.save_selection(self.root / "models", "fake", "fake-chosen:8b", None, "2026-01-01", "unclear")
        with mock.patch.object(c15, "automatic_pick", side_effect=AssertionError("not consulted")):
            got = c15.settings_from_hub(self.root)
        self.assertEqual(got["model"], {"tag": "fake-chosen:8b"})

    def test_pinned_pick_offers_no_make_default(self):
        """A shell pin outranks a stored default, so the pinned tag is checked but flagged as no automatic pick."""
        from hub.models import model_pick
        with mock.patch.dict(os.environ, {model_pick.PIN_ENV: "fake-pinned:1b"}), \
                mock.patch.object(c15, "automatic_pick", return_value=self._picked("fake-pinned:1b", None, None, "pin")):
            got = c15.settings_from_hub(self.root)
        self.assertEqual(got["model"], {"tag": "fake-pinned:1b"})

    def _pick_with(self, card_gb, env):
        """``automatic_pick_tag`` with a fake registry, a fake card reading and *env* as the shell variables.

        Why mocks: the real function reads the registry file and the graphics card (nvidia-smi); the test
        feeds both, so no card, model or network is touched.
        """
        from hub.engines import upgrade
        from hub.models import model_pick
        from hub.pc_profile import collect, live

        def row(tag, need):
            return {"tag": tag, "stamp": tag.replace(":", "_"), "size": "5 GB", "vram_need_gb": {"value": need}}
        models = [{"id": "fake", "engine": "ollama", "versions": [row("fake-big:14b", 10), row("fake-mid:8b", 6),
                                                                   row("fake-small:4b", 3)]}]
        meta = {"default_ladder": ["fake-big:14b", "fake-mid:8b", "fake-small:4b"], "no_gpu_default": "fake-small:4b"}
        with mock.patch.dict(os.environ, env, clear=False), \
                mock.patch.object(model_pick, "load", return_value=(models, meta)), \
                mock.patch.object(collect, "default_context", return_value=None), \
                mock.patch.object(live, "SystemResources", return_value=None), \
                mock.patch.object(upgrade, "read_card", return_value=upgrade.Card(card_gb)):
            # A pin left in the real shell must not leak into the no-pin cases.
            if model_pick.PIN_ENV not in env:
                os.environ.pop(model_pick.PIN_ENV, None)
            return c15.automatic_pick_tag(self.root), model_pick.default_pick(models, meta, vram_gb=card_gb).tag

    def test_automatic_pick_card_by_size(self):
        """A readable card picks the largest ladder size that fits; the Engines screen's function agrees."""
        setup_tag, engines_tag = self._pick_with(8.0, {})
        self.assertEqual((setup_tag, engines_tag), ("fake-mid:8b", "fake-mid:8b"))

    def test_automatic_pick_card_unreadable(self):
        """No card can be read: the registry's no-GPU default, the same on Setup and on the Engines screen."""
        setup_tag, engines_tag = self._pick_with(None, {})
        self.assertEqual((setup_tag, engines_tag), ("fake-small:4b", "fake-small:4b"))

    def test_automatic_pick_pin_with_card_unreadable(self):
        """The shell pin still wins when the card cannot be read, on both screens."""
        from hub.models import model_pick
        setup_tag, engines_tag = self._pick_with(None, {model_pick.PIN_ENV: "fake-pinned:1b"})
        self.assertEqual((setup_tag, engines_tag), ("fake-pinned:1b", "fake-pinned:1b"))

    def test_default_pick_pin_switch(self):
        """``use_pin=False`` (Make Default's "what was used before", old-strings) ignores the shell pin."""
        from hub.models import model_pick
        models = [{"id": "fake", "engine": "ollama", "versions": [
            {"tag": "fake-a:1b", "stamp": "fa", "size": "1 GB", "vram_need_gb": {"value": 1}}]}]
        meta = {"default_ladder": ["fake-a:1b"], "no_gpu_default": "fake-a:1b"}
        with mock.patch.dict(os.environ, {model_pick.PIN_ENV: "fake-pinned:1b"}):
            self.assertEqual(model_pick.default_pick(models, meta, vram_gb=4.0).tag, "fake-pinned:1b")
            self.assertEqual(model_pick.default_pick(models, meta, vram_gb=4.0, use_pin=False).tag, "fake-a:1b")

    def test_write_cache_then_read(self):
        """The cache fix writes shared.storage.cache, with a history record, and reads back."""
        target = self.root / "fast-cache"
        target.mkdir()
        c15.settings_writer(self.root)("paths.cache", str(target))
        self.assertEqual(c15.settings_from_hub(self.root)["paths"]["cache"], str(target))
        from hub.settings import history
        self.assertTrue(any(h.get("reason") == c15.REASON for h in history(self.root)))
        # The same value again is unchanged, which is not a failure.
        c15.settings_writer(self.root)("paths.cache", str(target))

    def test_unknown_key_refused(self):
        """A setup key without a C15 home is refused, never written somewhere else."""
        with self.assertRaises(c15.SettingRefused):
            c15.settings_writer(self.root)("model.tag", "x")

    def test_storage_report_recommendation(self):
        """A WS18 storage report's recommendation becomes the C10 comparison."""
        rec = {"engines": {"folder": "R:\\fast"}, "cache": {"folder": "R:\\cache"}}
        got = c15.settings_from_hub(self.root, {"recommendation": rec})
        self.assertEqual(got["storage_recommendation"], rec)

    def test_cli_context_from_hub(self):
        """The real context writes settings through C15 and looks up updates only on request."""
        from hub.cli import setup as cli
        ctx = cli.default_context({"paths": {"root": str(self.root)}}, root=self.root,
                                  from_hub=True)
        self.assertIsNotNone(ctx.settings_writer)
        self.assertIsNone(ctx.upgrade_available)
        self.assertIsInstance(ctx.command_runner, live.SubprocessRunner)
        ctx = cli.default_context({}, updates=True)
        self.assertIs(ctx.upgrade_available, live.winget_upgrade_available)


class Ws10BindingTests(unittest.TestCase):
    """Model pulls and the server probe through the WS10 Ollama client, behind its go-ahead."""

    CLEAN = {"PATH": "x"}

    def transport(self, answers):
        """A fake transport answering from *answers* (path -> (status, body)); records every call."""
        calls: list[tuple] = []

        def send(method, url, body, timeout):
            """Record and answer; a missing path means the server is down."""
            calls.append((method, url, json.loads(body) if body else None, timeout))
            path = url.split("11434", 1)[1]
            if path not in answers:
                from hub.engines.ollama import OllamaUnavailable
                raise OllamaUnavailable("down")
            status, data = answers[path]
            return status, json.dumps(data).encode()

        return send, calls

    def test_pull_sends_api_pull(self):
        """A clean environment: POST /api/pull to 127.0.0.1 with the tag, no streaming."""
        send, calls = self.transport({"/api/pull": (200, {"status": "success"})})
        live.OllamaPull("cli", environ=self.CLEAN, transport=send).pull("fake-new:9b")
        method, url, body, _timeout = calls[0]
        self.assertEqual((method, url), ("POST", "http://127.0.0.1:11434/api/pull"))
        self.assertEqual(body, {"model": "fake-new:9b", "stream": False})

    def test_pull_refused_in_agent_session(self):
        """Agent variables present: the gate refuses and nothing is sent."""
        from hub.engines.gate import NoGoAhead
        send, calls = self.transport({"/api/pull": (200, {"status": "success"})})
        with self.assertRaises(NoGoAhead):
            live.OllamaPull("cli", environ={"CLAUDECODE": "1"}, transport=send).pull("x:1b")
        self.assertEqual(calls, [])

    def test_failed_pull_raises(self):
        """A pull Ollama does not finish is an error (apply turns it into a failed result)."""
        from hub.engines.ollama import OllamaError
        send, _calls = self.transport({"/api/pull": (200, {"status": "pulling manifest"})})
        with self.assertRaises(OllamaError):
            live.OllamaPull("cli", environ=self.CLEAN, transport=send).pull("x:1b")

    def test_ollama_refusing_as_too_old_is_worded_with_the_fix(self):
        """Ollama's own too-old refusal (HTTP 500 on a non-streamed pull) becomes the update sentence."""
        from hub.setup.items import FixRefused
        send, _calls = self.transport({"/api/pull": (500, {"error": "model requires ollama version 0.40.21 or newer "
                                                                    "(current version is v0.40.16)"})})
        with self.assertRaises(FixRefused) as caught:
            live.OllamaPull("cli", environ=self.CLEAN, transport=send).pull("x:1b")
        self.assertEqual(caught.exception.reason, "setup.fix.ollama_refused")

    def test_probe(self):
        """Up, down, not Ollama (unknown), and an agent variable does not hide the status."""
        from hub.engines.ollama import OllamaUnavailable
        up, _ = self.transport({"/api/version": (200, {"version": "0.13.0"})})
        down, _ = self.transport({})
        other, _ = self.transport({"/api/version": (404, {})})
        self.assertIs(live.ollama_probe(transport=up)(), True)
        self.assertIs(live.ollama_probe(transport=down)(), False)
        self.assertIsNone(live.ollama_probe(transport=other)())
        # Too slow is not "stopped", and a non-HTTP answer does not crash the check.
        for error in (OllamaUnavailable("slow", timeout=True), http.client.BadStatusLine("x")):
            self.assertIsNone(live.ollama_probe(transport=mock.Mock(side_effect=error))())
        # A status read needs no go-ahead (owner ruling), whatever the environment carries.
        with mock.patch.dict(os.environ, {"CLAUDE_AGENT_SDK_VERSION": "1"}):
            self.assertIs(live.ollama_probe(transport=up)(), True)

    def test_agent_session_never_starts_the_server(self):
        """The spawn is refused with an agent variable and runs without one (nothing real starts)."""
        from hub.engines.gate import NoGoAhead, agent_variables

        with mock.patch.dict(os.environ), mock.patch.object(detach, "start") as popen:
            # The suite itself may run inside an agent session, so start from a clean environment.
            for name in agent_variables(os.environ):
                os.environ.pop(name)
            live.SubprocessRunner().spawn(["ollama", "serve"])
            self.assertEqual(popen.call_count, 1)
            os.environ["CLAUDECODE"] = "1"
            with self.assertRaises(NoGoAhead):
                live.SubprocessRunner().spawn(["ollama", "serve"])
            self.assertEqual(popen.call_count, 1)

    def test_probe_unknown_makes_item_unknown(self):
        """A probe answering None leaves ollama.running unknown."""
        ctx = SetupContext(localizer=Localizer(locale="en", read_os=False), ollama_up=lambda: None)
        item = find_item(check_all(load("profile_ok"), {}, ctx), "ollama.running")
        self.assertEqual(item.state, UNKNOWN)


if __name__ == "__main__":
    unittest.main()
