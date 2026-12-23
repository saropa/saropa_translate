"""Engines page commands (owner rulings 2026-11-29): the line shown and the command run come from one source.

Covers ``hub.engines.commands`` (per-platform Ollama commands, model commands,
measured numbers, engine rows, the status additions) and ``engines ollama
STEP`` in the CLI. Nothing is installed, started or downloaded: the program
lookup, the platform and the step runners are fakes, and the owner go-ahead
is only tested for its refusal unless a test replaces the gate on purpose.
"""
from __future__ import annotations

import io
import json
import sys
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest import mock

# Cache isolation first (repo rule), then the hub test environment.
_SHARED = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(_SHARED / "i18n" / "tests"))
import _isolation  # noqa: E402,F401
import _hub_env  # noqa: E402,F401  (after _isolation)

sys.path.insert(0, str(_hub_env.fixture_dir("write")))
import write_project as wp  # noqa: E402
from hub.cli import engines as engines_cli  # noqa: E402
from hub.engines import actions, commands, eventlog, startguard  # noqa: E402
from hub.engines.ollama import OllamaUnavailable  # noqa: E402
from hub.l10n import configure  # noqa: E402
from hub.pc_profile.live import MIB, FakeResources  # noqa: E402
from hub.setup import tools  # noqa: E402

NOW = datetime(2026, 11, 29, 14, 14, tzinfo=timezone.utc)
GIB = 1024 * MIB


def which_of(*found: str):
    """A program lookup that finds only *found* (on a fake PATH)."""
    return lambda name: f"C:/bin/{name}.exe" if name in found else None


class PlatformTests(unittest.TestCase):
    """The platform names hub.setup uses."""

    def test_names(self):
        """win32 is Windows, darwin is macOS, anything else is Linux."""
        self.assertEqual([commands.platform_name(p) for p in ("win32", "darwin", "linux", "freebsd13")],
                         ["windows", "macos", "linux", "linux"])


class OllamaCommandTests(unittest.TestCase):
    """One source for the command shown and the command run, per platform."""

    def test_windows_with_winget_uses_the_setup_fix_commands(self):
        """The same winget lines as the setup fix: the page and the setup check cannot disagree."""
        plan = commands.ollama_commands("windows", which_of("winget", "ollama"), environ={})
        self.assertEqual(plan["update"]["argv"], tools.winget_upgrade(tools.OLLAMA_PACKAGE))
        self.assertEqual(plan["install"]["argv"], tools.winget_install(tools.OLLAMA_PACKAGE))
        self.assertEqual(plan["update"]["line"], tools.command_text(plan["update"]["argv"]))
        self.assertTrue(plan["update"]["line"].startswith("winget upgrade --id Ollama.Ollama"))
        self.assertEqual(plan["download_url"], commands.DOWNLOAD_URL)

    def test_windows_without_winget_offers_no_command(self):
        """No package manager: no line and no argv, so the page shows the download page instead."""
        plan = commands.ollama_commands("windows", which_of("ollama"), environ={})
        self.assertEqual(plan["update"], {"line": None, "argv": None})
        self.assertEqual(plan["install"], {"line": None, "argv": None})

    def test_windows_start_is_the_server_from_the_found_program(self):
        """Without the tray app next to it, Start runs ``ollama serve`` from the found program."""
        plan = commands.ollama_commands("windows", which_of("ollama"), environ={})
        self.assertEqual(plan["start"]["argv"], ["C:/bin/ollama.exe", "serve"])

    def test_macos_with_and_without_homebrew(self):
        """Homebrew when it is there; Start opens the app either way."""
        brew = commands.ollama_commands("macos", which_of("brew"), environ={})
        self.assertEqual(brew["update"]["line"], "brew upgrade ollama")
        self.assertEqual(brew["start"]["argv"], ["open", "-a", "Ollama"])
        plain = commands.ollama_commands("macos", which_of(), environ={})
        self.assertIsNone(plain["update"]["argv"])

    def test_linux_shows_the_pipeline_as_typed(self):
        """The install script is shown as a person types it and run through sh."""
        plan = commands.ollama_commands("linux", which_of(), environ={})
        self.assertEqual(plan["update"]["line"], commands.LINUX_INSTALL)
        self.assertEqual(plan["update"]["argv"], ["sh", "-c", commands.LINUX_INSTALL])
        self.assertEqual(plan["start"]["argv"], ["ollama", "serve"])

    def test_linux_start_is_ollama_serve_never_the_mac_or_tray_app(self):
        """Linux has no tray app or ``open -a``: Start is ``<program> serve``, from the program found or the plain name."""
        # The builder alone: nothing known is None (the caller then names the plain command), a program is served.
        self.assertIsNone(tools.start_command("linux", {}))
        self.assertEqual(tools.start_command("linux", {"executable": "ollama"}), ["ollama", "serve"])
        # An install folder without the Windows tray app in it does not change the answer.
        with tempfile.TemporaryDirectory() as tmp:
            self.assertEqual(tools.start_command("linux", {"install_dir": tmp, "executable": "/usr/local/bin/ollama"}),
                             ["/usr/local/bin/ollama", "serve"])
        # Through the page's plan: the found program is what runs; with none found the plain name is used.
        found = commands.ollama_commands("linux", which_of("ollama"), environ={})
        self.assertEqual(found["start"]["argv"], ["C:/bin/ollama.exe", "serve"])
        self.assertEqual(found["start"]["line"], "C:/bin/ollama.exe serve")
        missing = commands.ollama_commands("linux", which_of(), environ={})
        self.assertEqual(missing["start"]["argv"], ["ollama", "serve"])
        self.assertEqual(missing["start"]["line"], "ollama serve")
        self.assertNotIn("open", missing["start"]["argv"])

    def test_windows_user_install_is_found_off_path(self):
        """The per-user install folder counts when ollama is not on PATH."""
        with tempfile.TemporaryDirectory() as tmp:
            exe = Path(tmp) / "Programs" / "Ollama" / "ollama.exe"
            exe.parent.mkdir(parents=True)
            exe.write_text("", encoding="utf-8")
            paths = commands.ollama_paths(which_of(), environ={"LOCALAPPDATA": tmp})
        self.assertEqual(paths["executable"], str(exe))
        self.assertEqual(paths["install_dir"], str(exe.parent))


class RowTests(unittest.TestCase):
    """Model commands, measured numbers and engine rows."""

    def test_model_commands(self):
        """The line a person types and the action the button runs, for the same model."""
        cmd = commands.model_commands("qwen3.5:9b")
        self.assertEqual(cmd["pull"]["line"], "ollama pull qwen3.5:9b")
        self.assertEqual(cmd["pull"]["run"], ["engines", "pull", "qwen3.5:9b", "--format", "jsonl"])
        self.assertEqual(cmd["remove"]["line"], "ollama rm qwen3.5:9b")

    def test_not_tested_is_none_never_zero(self):
        """No measured test (or vendor numbers only) is None, so the page says "not tested"."""
        self.assertIsNone(commands.measured(None))
        self.assertIsNone(commands.measured({"status": "vendor-only", "measured": [], "vendor": [{"x": 1}]}))

    def test_measured_newest_test(self):
        """The newest test's all-languages rates; a rate it did not measure stays None."""
        summary = {"measured": [{"test_id": "q1", "test_label": "Q1", "test_date": "2026-11-29", "judge": "AI",
                                 "metrics": {"*": {"good_rate": {"numerator": 104, "denominator": 160, "value": 0.65},
                                                   "wrong_rate": {"numerator": 9, "denominator": 160, "value": 0.056}},
                                             "de": {"good_rate": {"numerator": 1, "denominator": 2, "value": 0.5}}}},
                                {"test_id": "old"}]}
        got = commands.measured(summary)
        self.assertEqual((got["good_rate"], got["wrong_rate"], got["broken_rate"]), (0.65, 0.056, None))
        self.assertEqual((got["sample"], got["date"], got["tests"]), (160, "2026-11-29", 2))

    def test_rating_comes_from_its_own_test_and_never_hides_the_rates(self):
        """A rating import is a test of its own: the rates keep the newest quality test, the rating the newest rated one."""
        scope = {"key": "bench.rating.scope", "params": {}, "text": "scope"}
        plural = {"key": "bench.rating.plural_missing", "params": {}, "text": "Hebrew: the two form is missing."}
        quality = {"test_id": "q1", "test_label": "Q1", "test_date": "2026-11-29", "judge": "AI",
                   "metrics": {"*": {"good_rate": {"numerator": 1, "denominator": 2, "value": 0.5}}}}
        # Sorts first (same date, later id), as the real "...-rating" test does.
        rated = {"test_id": "q1-rating", "test_label": "Check rating", "test_date": "2026-11-29", "judge": "checks",
                 "metrics": {"*": {"rating_out_of_10": {"numerator": 9, "denominator": 10, "value": 9.0,
                                                        "note_lines": [plural, scope]}},
                             "he": {"rating_out_of_10": {"numerator": 5, "denominator": 10, "value": None,
                                                         "note_lines": [scope]}}}}
        got = commands.measured({"measured": [rated, quality]})
        self.assertEqual(got["good_rate"], 0.5)
        self.assertEqual(got["rating"]["value"], 9.0)
        # The fixed sentence is its own field; the notes keep the findings only.
        self.assertEqual(got["rating"]["notes"], ["Hebrew: the two form is missing."])
        self.assertTrue(got["rating"]["scope"])
        # A language under the minimum has no number: not tested, never 0.
        self.assertEqual([(x["locale"], x["value"]) for x in got["rating"]["languages"]], [("he", None)])

    def test_rating_alone_leaves_the_rates_not_tested(self):
        """A model with only a rating shows it, and every rate stays None (gray "not tested")."""
        rated = {"test_id": "r", "test_date": "2026-12-20", "metrics": {"*": {"rating_out_of_10": {
            "numerator": 3, "denominator": 5, "value": None}}}}
        got = commands.measured({"measured": [rated]})
        self.assertEqual((got["good_rate"], got["broken_rate"], got["rating"]["value"]), (None, None, None))
        # No rating anywhere: the key is there and empty.
        self.assertIsNone(commands.measured({"measured": [{"test_id": "q", "metrics": {"*": {"good_rate": {
            "value": 0.1, "denominator": 3}}}}]})["rating"])

    def test_engine_rows_keep_each_engine(self):
        """Ollama and NLLB each have a row and their own state; NLLB is developer only and never "ready" from files alone."""
        rows = commands.engine_rows({"ollama": {"state": "not_running", "version": None}}, {"state": "found"})
        self.assertEqual([(r["id"], r["state"], r["dev_only"]) for r in rows],
                         [("ollama", "attention", False), ("nllb", "found", True)])

    def test_nllb_rows_carry_the_variant_read_from_the_folder(self):
        """The row's version is the variant in plain words, with revision and folder, so the page shows each fact once."""
        model = {"label": "NLLB-200 3.3B, CTranslate2 float16", "revision_short": "32092a96"}
        rows = commands.engine_rows({"ollama": {}}, {"state": "found", "folder": "D:/m", "source": "default", "model": model})
        nllb = rows[1]
        self.assertEqual((nllb["version"], nllb["revision"], nllb["folder"]),
                         ("NLLB-200 3.3B, CTranslate2 float16", "32092a96", "D:/m"))
        missing = commands.engine_rows({"ollama": {}}, {"state": "not_found", "folder": "D:/m", "model": None})[1]
        self.assertEqual((missing["state"], missing["version"]), ("missing", None))

    def test_nllb_row_reports_its_folder(self):
        """The row carries the folder its state was read from, so the page can show the stored path."""
        rows = commands.engine_rows({"ollama": {"state": "running"}}, {"state": "not_installed", "folder": "D:/m"})
        self.assertEqual(rows[1]["folder"], "D:/m")
        rows = commands.engine_rows({"ollama": {"state": "running"}}, {"state": "unknown", "folder": None})
        self.assertIsNone(rows[1]["folder"])

    def test_nllb_is_read_from_disk_only(self):
        """The folder decides (variable, saved choice, default); no folder or an empty one is "not found", never guessed."""
        with tempfile.TemporaryDirectory() as tmp:
            empty = Path(tmp) / "none"
            cache = Path(tmp) / "cache"
            # The default is injected so a test never reads this PC's real folder.
            self.assertEqual(commands.nllb_state({}, cache_dir=cache, default=empty)["state"], "not_found")
            self.assertEqual(commands.nllb_state({"SAROPA_NLLB_MODEL_DIR": tmp}, cache_dir=cache,
                                                 default=empty)["state"], "not_found")

    def test_only_the_default_tag_is_the_default(self):
        """Other sizes of the default's family are not "in use" (they were all flagged as the default)."""
        from hub.engines import upgrade  # noqa: PLC0415
        from hub.models import model_pick  # noqa: PLC0415

        models, meta = model_pick.load()
        local = upgrade.LocalOllama("running", "0.40.16", [{"name": "qwen3:8b", "size": 5_200_000_000, "digest": "ab" * 32}])
        pick = model_pick.pick(models, meta, vram_gb=8.0)
        built = upgrade.build_status(models=models, meta=meta, local=local, disk=None, card=upgrade.Card(8.0, "GPU"),
                                     free_disk=None, store=None, default=pick, previous=None, engine_model=None,
                                     selection=None, trials={}, now=NOW)
        self.assertEqual([r["tag"] for r in built["models"] if r["is_default"]], [pick.tag])
        self.assertEqual(built["default"]["row"]["tag"], pick.tag)

    def test_enrich_survives_a_damaged_quality_store(self):
        """A quality store that cannot be read leaves "not tested", not a failed page."""
        status = {"ollama": {"state": "running", "version": "0.40.16"},
                  "models": [{"tag": "qwen3:8b", "model_id": "qwen3"}]}

        def broken(_model_id, _tag):
            raise ValueError("damaged")

        commands.enrich(status, [{"id": "qwen3", "license": {"name": "Apache 2.0", "source_url": None}}],
                        quality=broken, plat="linux", which=which_of(), environ={}, nllb={"state": "not_found"})
        row = status["models"][0]
        self.assertIsNone(row["measured"])
        self.assertEqual(row["license"]["name"], "Apache 2.0")
        self.assertEqual(row["commands"]["pull"]["line"], "ollama pull qwen3:8b")
        self.assertEqual(status["ollama_commands"]["platform"], "linux")
        self.assertEqual([e["id"] for e in status["engines"]], ["ollama", "nllb"])


class FakeClient:
    """Ollama that is up (or down) and answers version and models only."""

    def __init__(self, down=False):
        self.down = down

    def version(self):
        """GET /api/version."""
        if self.down:
            raise OllamaUnavailable("refused")
        return {"version": "0.41.0"}

    def loaded(self):
        """GET /api/ps: the status reads it for the memory warning; nothing is loaded here."""
        return []

    def models(self):
        """GET /api/tags."""
        if self.down:
            raise OllamaUnavailable("refused")
        return []


class CliTests(unittest.TestCase):
    """``engines status`` carries the additions; ``engines ollama STEP`` runs the line the status shows."""

    @classmethod
    def setUpClass(cls):
        """English lines regardless of the machine's locale."""
        configure(locale="en")

    def setUp(self):
        """Temp hub; fake card, disk, Ollama, platform and runners."""
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name)
        self.hub = self.tmp / "hub"
        self.hub.mkdir()
        self.client = FakeClient()
        self.ran: list[list[str]] = []
        res = FakeResources(vram={"Fake GPU": (6 * GIB, 8 * GIB)})

        def run(argv, line):
            """Record the command and print two lines, as an installer would."""
            self.ran.append(argv)
            line("Found Ollama [Ollama.Ollama]")
            line("")
            return 0

        def start(argv, _line):
            """Record the start; the fake server is then up."""
            self.ran.append(argv)
            self.client.down = False
            return 0

        self.patches = [mock.patch.object(engines_cli, "_resources", lambda: res),
                        mock.patch.object(engines_cli, "_read_client", lambda: self.client),
                        mock.patch.object(engines_cli, "_store", lambda: self.tmp / "store"),
                        mock.patch.object(engines_cli, "_which", which_of("winget", "ollama")),
                        mock.patch.object(engines_cli, "_platform", lambda: "windows"),
                        # The status reads sign-in entries: never this PC's registry.
                        mock.patch.object(engines_cli, "_signin_entries", lambda _plat: None),
                        mock.patch.object(engines_cli, "_run_command", run),
                        mock.patch.object(engines_cli, "_start_detached", start),
                        mock.patch.object(engines_cli, "START_POLL_S", 0.0),
                        # A lock of this test's own, so a real start on this PC and the test never meet.
                        mock.patch.object(startguard, "lock_path", lambda: self.tmp / "start.lock"),
                        mock.patch.object(engines_cli, "_now", lambda: NOW)]
        for p in self.patches:
            p.start()

    def tearDown(self):
        """Stop the patches and remove the temp folder."""
        for p in self.patches:
            p.stop()
        self._tmp.cleanup()

    def cli(self, *args):
        """Run ``engines`` with the temp hub; returns (code, stdout, stderr)."""
        return wp.run_cli(engines_cli, ["--settings-dir", str(self.hub), *args])

    def test_status_carries_commands_rows_and_engines(self):
        """The page reads every command line and engine row from the status."""
        code, out, err = self.cli("status", "--format", "json")
        self.assertEqual(code, 0, err)
        data = json.loads(out)
        self.assertEqual(data["ollama"]["state"], "running")
        self.assertTrue(data["ollama_commands"]["update"]["line"].startswith("winget upgrade"))
        for row in data["models"]:
            self.assertEqual(row["commands"]["pull"]["line"], f"ollama pull {row['tag']}")
            self.assertIn("measured", row)
        self.assertEqual([e["id"] for e in data["engines"]], ["ollama", "nllb"])
        # The languages a comparison translates when none are picked (the screen shows them ticked).
        self.assertTrue(data["trial_locales"])
        # The sample set's size, which caps the texts one language can be sent (the screen's confirm count).
        self.assertEqual(data["trial_rows"], len(actions.load_sample()))

    def test_steps_refuse_without_the_owner_go_ahead(self):
        """Install, update and start need the go-ahead for that run; nothing runs without it."""
        for step in commands.STEPS:
            with self.subTest(step=step):
                code, _, err = self.cli("ollama", step)
                self.assertEqual(code, 2)
                self.assertIn("Refused", err)
        self.assertEqual(self.ran, [])

    def test_update_runs_exactly_the_line_the_status_shows(self):
        """The button runs the argv behind the shown line, streams its lines and logs it."""
        shown = json.loads(self.cli("status", "--format", "json")[1])["ollama_commands"]["update"]
        with mock.patch.object(engines_cli.GoAhead, "owner_run", lambda: object()):
            code, out, err = self.cli("ollama", "update", "--format", "jsonl")
        self.assertEqual(code, 0, err)
        self.assertEqual(self.ran, [shown["argv"]])
        events = [json.loads(line) for line in out.splitlines()]
        self.assertEqual([e["event"] for e in events], ["start", "line", "done"])
        self.assertEqual(events[0]["command"], shown["line"])
        log = eventlog.read(eventlog.log_path(datetime.now().astimezone()))
        self.assertIn("engines.ollama.update", [e for _t, e, _f in log])

    def test_start_waits_until_the_server_answers(self):
        """Start counts as done only once Ollama answers, with its version."""
        self.client.down = True
        with mock.patch.object(engines_cli.GoAhead, "owner_run", lambda: object()):
            code, out, err = self.cli("ollama", "start", "--format", "jsonl")
        self.assertEqual(code, 0, err)
        self.assertEqual(self.ran, [["C:/bin/ollama.exe", "serve"]])
        self.assertEqual(json.loads(out.splitlines()[-1])["version"], "0.41.0")

    def test_start_that_never_answers_fails(self):
        """A server that does not come up within the wait is a failure, said in one line."""

        def start(argv, _line):
            self.ran.append(argv)
            return 0

        self.client.down = True
        with mock.patch.object(engines_cli.GoAhead, "owner_run", lambda: object()), \
                mock.patch.object(engines_cli, "_start_detached", start), \
                mock.patch.object(engines_cli, "START_WAIT_S", 0.0):
            code, _, err = self.cli("ollama", "start")
        self.assertEqual(code, 1)
        self.assertIn("did not answer", err)

    def test_start_shows_each_check_of_its_limit_and_names_the_cause(self):
        """The wait is visible check by check, and ends in a cause the page can offer a fix for."""
        self.client.down = True
        with mock.patch.object(engines_cli.GoAhead, "owner_run", lambda: object()), \
                mock.patch.object(engines_cli, "_start_detached", lambda argv, line: 0), \
                mock.patch.object(engines_cli, "START_POLL_S", 0.001), \
                mock.patch.object(engines_cli, "START_WAIT_S", 0.002), \
                mock.patch.dict("os.environ", {"SAROPA_PROGRESS": "json"}):
            code, _, err = self.cli("ollama", "start", "--format", "jsonl")
        self.assertEqual(code, 1)
        self.assertIn('"done":1,"total":3', err)
        self.assertIn('"code":"ollama_no_answer"', err)

    def test_start_of_a_running_server_launches_nothing(self):
        """Already answering (started from another window or the app): reported, not repeated."""
        with mock.patch.object(engines_cli.GoAhead, "owner_run", lambda: object()):
            code, out, err = self.cli("ollama", "start", "--format", "jsonl")
        self.assertEqual(code, 0, err)
        self.assertEqual(self.ran, [])
        self.assertIn("already running", json.loads(out.splitlines()[-1])["summary"])

    def test_start_while_another_start_waits_launches_nothing(self):
        """The lock is held by another start: this one waits for the same server instead of launching."""
        self.client.down = True

        def came_up(_seconds):
            """The other start's server answers during this one's wait."""
            self.client.down = False

        with startguard.starting() as owned:
            self.assertTrue(owned)
            with mock.patch.object(engines_cli.GoAhead, "owner_run", lambda: object()), \
                    mock.patch.object(engines_cli, "START_POLL_S", 0.001), \
                    mock.patch("time.sleep", came_up):
                code, out, err = self.cli("ollama", "start", "--format", "jsonl")
        self.assertEqual(code, 0, err)
        self.assertEqual(self.ran, [])
        self.assertEqual(json.loads(out.splitlines()[-1])["event"], "done")

    def test_no_command_on_this_pc_points_to_the_download_page(self):
        """Without winget there is nothing to run: a usage refusal naming the download page."""
        with mock.patch.object(engines_cli, "_which", which_of("ollama")):
            code, _, err = self.cli("ollama", "update")
        self.assertEqual(code, 2)
        self.assertIn(commands.DOWNLOAD_URL, err)
        self.assertEqual(self.ran, [])


class HelpTextTests(unittest.TestCase):
    """Every action of the group has its help sentence in the English catalog."""

    def test_no_action_shows_a_raw_key(self):
        """t() returns the key itself for a missing entry, so argparse would print the key."""
        for name in engines_cli.ACTIONS:
            key = f"engines.{name.replace('-', '_')}.help"
            self.assertNotEqual(engines_cli.t(key), key)


class StoppedOllamaCauseTests(unittest.TestCase):
    """A page action that finds Ollama stopped names the cause, so the page can offer Start Ollama in place."""

    @classmethod
    def setUpClass(cls):
        """English lines regardless of the machine's locale."""
        configure(locale="en")

    def _failure(self, exc: Exception) -> tuple[str, str]:
        """Run the shared failure path with page progress on; return (stdout, stderr)."""
        out, err = io.StringIO(), io.StringIO()
        args = type("Args", (), {"format": "jsonl"})()
        # Ollama counts as installed, so the code is "not running" (not "not installed"); nothing is started.
        with mock.patch.dict("os.environ", {"SAROPA_PROGRESS": "json"}), \
                mock.patch("hub.causes.ollama_installed", return_value=True), \
                mock.patch("sys.stdout", out), mock.patch("sys.stderr", err):
            engines_cli._failure(args, exc, "otherwise")
        return out.getvalue(), err.getvalue()

    def test_stopped_ollama_sends_its_cause_and_the_cli_command(self):
        """The cause line lets the page word it with its button; the sentence names the command, not a page."""
        out, err = self._failure(OllamaUnavailable("refused"))
        self.assertIn('saropa-cause: {"v":1,"code":"ollama_not_running"', err)
        summary = json.loads(out.strip())["summary"]
        self.assertIn("translate.py engines ollama start", summary)
        self.assertNotIn("Setup > Engine", summary)

    def test_a_refused_load_sends_its_cause(self):
        """A model that would not load reaches the page with a cause, so its card has a fix button."""
        from hub.engines.ollama import LoadRefused

        _out, err = self._failure(LoadRefused("does not fit"))
        self.assertIn('"code":"load_failed"', err)

    def test_slow_ollama_sends_no_stopped_cause(self):
        """A timeout is a server that is there: no "not running" cause, and the action's own sentence stays."""
        out, err = self._failure(OllamaUnavailable("slow", timeout=True))
        self.assertNotIn("ollama_not_running", err)
        self.assertEqual(json.loads(out.strip())["summary"], "otherwise")


class LocaleModelsTests(unittest.TestCase):
    """The status names each language's own model so Setup > Languages can show it."""

    def test_empty_when_no_language_has_its_own_model(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.assertEqual(engines_cli.locale_models(Path(tmp)), {})

    def test_names_the_tag_of_each_language_choice(self):
        from hub.models import model_settings

        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            model_settings.save_locale_selection(folder, "de", "qwen3", "qwen3:8b", None, "2026-01-01", "good")
            self.assertEqual(engines_cli.locale_models(folder), {"de": "qwen3:8b"})
            # Clearing the choice sends the language back to the default, so it leaves the list.
            model_settings.clear_locale_selection(folder, "de")
            self.assertEqual(engines_cli.locale_models(folder), {})

    def test_damaged_settings_file_reads_as_none_set(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            (folder / model_settings_file()).write_text("{not json", encoding="utf-8")
            self.assertEqual(engines_cli.locale_models(folder), {})


def model_settings_file() -> str:
    from hub.models import model_settings

    return model_settings.SELECTION_FILE


if __name__ == "__main__":
    unittest.main()
