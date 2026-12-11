"""Failure causes (``hub.causes``): classification, the cause line and how ``run`` reports an early end.

Every failure here is a stand-in exception or the scripted fake backend; no
model, server or process is touched.
"""
from __future__ import annotations

import contextlib
import errno
import io
import json
import os
import re
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

# Cache isolation first (repo rule), then the hub test environment.
_SHARED = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(_SHARED / "i18n" / "tests"))
import _isolation  # noqa: E402,F401
import _hub_env  # noqa: E402,F401  (after _isolation)

sys.path.insert(0, str(_hub_env.fixture_dir("write")))
import write_project as wp  # noqa: E402
from hub import causes  # noqa: E402
from hub.adapters.base import AdapterReadError, MissingResourceError  # noqa: E402
from hub.cli import _common  # noqa: E402
from hub.cli import run as run_cli  # noqa: E402
from hub.engines import ollama  # noqa: E402
from hub.engines import settings as es  # noqa: E402
from hub.engines.fake import FakeBackend  # noqa: E402
from hub.engines.gate import NoGoAhead  # noqa: E402
from hub.project_config import ConfigError  # noqa: E402
from hub.translate import runner  # noqa: E402
from hub.write.atomic import AtomicWriteError  # noqa: E402
from hub.write.backup import BackupError  # noqa: E402

MODEL = "fake-model:9b"
ENGLISH = {"a": "Open {0}", "b": "Save"}


def lines(text: str) -> list[dict]:
    """The cause records in a stderr text."""
    return [json.loads(line[len(causes.CAUSE_PREFIX):]) for line in text.splitlines()
            if line.startswith(causes.CAUSE_PREFIX)]


def captured(action) -> list[dict]:
    """Run *action* with progress lines on and give the cause records it wrote."""
    err = io.StringIO()
    with mock.patch.dict(os.environ, {causes.PROGRESS_ENV: causes.PROGRESS_MODE}), \
            contextlib.redirect_stderr(err), contextlib.redirect_stdout(io.StringIO()):
        action()
    return lines(err.getvalue())


class ClassifyTests(unittest.TestCase):
    """Each common failure gets its own code and the facts a screen words it with."""

    def test_server_down_names_missing_or_stopped(self):
        """No program on the PC and a stopped program have different fixes; a timeout is a third."""
        down = ollama.OllamaUnavailable("Ollama did not answer")
        with mock.patch.object(causes, "ollama_installed", return_value=True):
            self.assertEqual(causes.classify(down).code, "ollama_not_running")
        with mock.patch.object(causes, "ollama_installed", return_value=False):
            self.assertEqual(causes.classify(down).code, "ollama_not_installed")
        self.assertEqual(causes.classify(ollama.OllamaUnavailable("x", timeout=True)).code, "ollama_timeout")

    def test_server_errors(self):
        """A full memory is named apart from other server errors."""
        self.assertEqual(causes.classify(ollama.OllamaError(500, "model requires more system memory")).code,
                         "out_of_memory")
        self.assertEqual(causes.classify(ollama.OllamaError(500, "boom")).code, "ollama_server_error")
        self.assertEqual(causes.classify(ollama.OllamaError(400, "bad")).code, "ollama_error")

    def test_ollama_too_old_is_named_before_other_server_errors(self):
        """Ollama's refusal of a newer model (in-stream, so HTTP 500) is ollama_too_old, with its own words kept."""
        words = "pull qwen4:35b-a3b: model requires ollama version 0.40.21 or newer (current version is v0.40.16)"
        found = causes.classify(ollama.OllamaError(500, words))
        self.assertEqual(found.code, "ollama_too_old")
        self.assertIn("0.40.21", found.facts["detail"])

    def test_version_refusal_matches_reworded_releases(self):
        """Both known wordings and plausible rewordings match; other errors (memory, missing tags) do not."""
        refusals = (
            # server/images.go checkPullRequires, as checked on 2026-12-04.
            "model requires ollama version 0.40.21 or newer (current version is v0.40.16)",
            # The registry's 412 answer, as the CLI prints it (several lines).
            "Error: pull model manifest: 412: \n\nThe model you are attempting to pull requires a newer version of "
            "Ollama that may be in pre-release.\n\nPlease see https://github.com/ollama/ollama/releases for more details.",
            # The 412 line alone, with its sentence cut off.
            "pull model manifest: 412",
            # Rewordings a later release might use.
            "this model requires Ollama v0.41.0 or later",
            "requires a more recent version of Ollama",
            "Ollama 0.41 or higher is required for this model",
        )
        for text in refusals:
            self.assertTrue(causes.is_version_refusal(text), text)
        for text in ("model requires more system memory (12 GiB) than is available",
                     "pull model manifest: file does not exist", "pull model manifest: 404",
                     'pull model manifest: Get "https://registry.ollama.ai/v2/": read tcp 10.0.0.2:412: reset', "", None):
            self.assertFalse(causes.is_version_refusal(text), text)

    def test_refused_load_keeps_its_numbers(self):
        """A refusal keeps the model and the byte counts."""
        found = causes.classify(ollama.NotEnoughVram(MODEL, 10, 4, "card"))
        self.assertEqual((found.code, found.facts["model"], found.facts["need_bytes"]), ("vram", MODEL, 10))
        self.assertEqual(causes.classify(ollama.ModelNotPulled(MODEL)).code, "not_pulled")

    def test_go_ahead_and_agent_session(self):
        """The two refusals of one exception type have different fixes."""
        self.assertEqual(causes.classify(NoGoAhead("a real run needs the owner")).code, "owner_go_missing")
        self.assertEqual(causes.classify(NoGoAhead("agent environment variables are present (X)")).code,
                         "agent_session")

    def test_parse_error_names_file_and_line(self):
        """The message of a damaged translation file gives the file and line."""
        found = causes.classify(AdapterReadError(
            "vscode_l10n_bundle: extension/l10n/bundle.l10n.json: invalid JSON: Expecting name: line 345 column 1"))
        self.assertEqual((found.code, found.facts["file"], found.facts["line"]),
                         ("file_unreadable", "extension/l10n/bundle.l10n.json", 345))
        self.assertEqual(causes.classify(MissingResourceError("l10n/app_de.arb: missing")).code, "file_missing")

    def test_disk_and_file_problems(self):
        """A full disk wins wherever it is in the chain; a held file and a missing program are named."""
        full = BackupError("could not copy")
        full.__cause__ = OSError(errno.ENOSPC, "No space left on device")
        self.assertEqual(causes.classify(full).code, "disk_full")
        self.assertEqual(causes.classify(BackupError("could not copy")).code, "backup_failed")
        self.assertEqual(causes.classify(PermissionError(13, "Denied", "a.json")).facts["file"], "a.json")
        self.assertEqual(causes.classify(AtomicWriteError("cannot replace a.json: held")).code, "file_locked")
        self.assertEqual(causes.classify(FileNotFoundError(2, "no", "C:/x/ollama.exe")).code, "ollama_not_installed")

    def test_other_known_types(self):
        """Python package, settings, planner and project lookups."""
        self.assertEqual(causes.classify(ModuleNotFoundError("No module", name="babel.core")).facts["module"], "babel")
        self.assertEqual(causes.classify(ConfigError("bad")).code, "project_settings_invalid")
        self.assertEqual(causes.classify(runner.RunRefused("no model chosen for de")).code, "no_model")
        self.assertEqual(causes.classify(runner.RunRefused("a k: the English does not parse (x)")).code,
                         "source_unparsable")
        self.assertEqual(causes.classify(LookupError("no project")).code, "project_not_found")
        self.assertEqual(causes.classify(KeyboardInterrupt()).code, "canceled")

    def test_unknown_keeps_one_readable_line(self):
        """A code bug is sent as its type and last line, never a traceback."""
        found = causes.classify(TypeError("first\nsecond line"))
        self.assertEqual((found.code, found.facts["detail"]), ("unknown", "TypeError: second line"))
        # A KeyError is a LookupError too, but it is not a missing project.
        self.assertEqual(causes.classify(KeyError("k")).code, "unknown")


class ReportTests(unittest.TestCase):
    """The cause line: only for a screen, and from the shared places."""

    def test_silent_without_the_switch(self):
        """A person at a console sees no machine line."""
        err = io.StringIO()
        with mock.patch.dict(os.environ, {causes.PROGRESS_ENV: ""}), contextlib.redirect_stderr(err):
            causes.report("disk_full")
        self.assertEqual(err.getvalue(), "")

    def test_err_inside_except_sends_a_known_cause(self):
        """A command that catches and words an error also says why; an unknown one is left to its words."""
        def known():
            try:
                raise ConfigError("bad config")
            except ConfigError as exc:
                _common.err(str(exc))

        def unknown():
            try:
                raise ValueError("odd")
            except ValueError as exc:
                _common.err(str(exc))

        self.assertEqual([c["code"] for c in captured(known)], ["project_settings_invalid"])
        self.assertEqual(captured(unknown), [])
        self.assertEqual(captured(lambda: _common.err("plain")), [])

    def test_guard_reports_and_reraises(self):
        """An escaping exception is named and still raised, so the traceback and exit code stay."""
        def action():
            with self.assertRaises(TypeError):
                causes.guard(lambda: (_ for _ in ()).throw(TypeError("boom")))

        self.assertEqual(captured(action)[0]["detail"], "TypeError: boom")

    def test_every_code_is_worded_and_documented(self):
        """The extension has words for each code and the catalog document lists it."""
        repo = _hub_env.REPO
        worded = (repo / "extension" / "src" / "causes.ts").read_text(encoding="utf-8")
        listed = (repo / "docs" / "analysis" / "run_failure_causes.md").read_text(encoding="utf-8")
        for code in causes.CODES:
            self.assertRegex(worded, rf"\b{code}\b", code)
            self.assertIn(f"`{code}`", listed, code)
        # No class maps to a code that is not in the list.
        self.assertEqual(set(causes._BY_CLASS.values()) - set(causes.CODES), set())
        self.assertTrue(re.fullmatch(r"[a-z_]+", causes.UNKNOWN))


class DownBackend(FakeBackend):
    """A backend whose server does not answer at load time."""

    def prepare(self, model, num_ctx, keep_alive):
        """Fail as a stopped server does."""
        raise ollama.OllamaUnavailable("Ollama did not answer")


class RunReportsTests(unittest.TestCase):
    """``run_models`` says why it ended early or wrote nothing."""

    def setUp(self):
        """A temp project with two missing German texts."""
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.project = wp.make_project(Path(self._tmp.name), ENGLISH, {"de": {}})
        self.settings = es.resolve({})
        self.plan = runner.plan_run(self.project, locales=["de"], settings=self.settings, model_for=lambda _l: MODEL)

    def run_with(self, backend):
        """The exit code and cause records of one run."""
        out: list[int] = []
        records = captured(lambda: out.append(run_cli.run_models(self.plan, self.settings, backend, "run-cause")))
        return out[0], records

    def test_server_down_at_load(self):
        """No traceback: the run stops with the server's cause."""
        with mock.patch.object(causes, "ollama_installed", return_value=True):
            code, records = self.run_with(DownBackend())
        self.assertEqual((code, [r["code"] for r in records]), (run_cli.EXIT_STOPPED, ["ollama_not_running"]))

    def test_stop_part_way_carries_counts(self):
        """A stop after some texts names the cause and how many were left."""
        with mock.patch.object(run_cli.runner, "execute", wraps=runner.execute):
            code, records = self.run_with(FakeBackend(["timeout"]))
        self.assertEqual(code, run_cli.EXIT_STOPPED)
        self.assertEqual((records[-1]["code"], records[-1]["written"], records[-1]["left"]),
                         ("ollama_timeout", 0, 2))

    def test_full_memory_named_from_the_server_words(self):
        """The transient reason alone says server error; the server's words say memory."""
        backend = FakeBackend([_server_error])
        backend.last_error = "model requires more memory"
        _code, records = self.run_with(backend)
        self.assertEqual(records[-1]["code"], "out_of_memory")

    def test_prefetched_transient_carries_counts(self):
        """The second request is sent ahead of the first save; its failure still counts from its own text."""
        with mock.patch.object(causes, "ollama_installed", return_value=True):
            code, records = self.run_with(FakeBackend(["ok", "down"]))
        self.assertEqual(code, run_cli.EXIT_STOPPED)
        self.assertEqual((records[-1]["written"], records[-1]["left"]), (1, 1))

    def test_prefetched_error_is_named(self):
        """An error raised on the request thread reaches the command's guard with its own type."""
        def refused(_call):
            raise ollama.OllamaError(400, "bad request")

        def action():
            with self.assertRaises(ollama.OllamaError):
                causes.guard(lambda: run_cli.run_models(self.plan, self.settings,
                                                        FakeBackend(["ok", refused]), "run-cause"))

        self.assertEqual([r["code"] for r in captured(action)], ["ollama_error"])

    def test_all_held_back(self):
        """Every answer fails the checks: exit 0, nothing written, and the cause says so."""
        code, records = self.run_with(FakeBackend(["empty"]))
        self.assertEqual(code, run_cli.EXIT_OK)
        self.assertEqual((records[-1]["code"], records[-1]["count"]), ("all_held", 2))


class RunTallyTests(unittest.TestCase):
    """run_tally: the per-language written, held and failed counts a finished or paused run sends."""

    def setUp(self):
        """A temp project with two missing German texts (as RunReportsTests)."""
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.project = wp.make_project(Path(self._tmp.name), ENGLISH, {"de": {}})
        self.settings = es.resolve({})
        self.plan = runner.plan_run(self.project, locales=["de"], settings=self.settings, model_for=lambda _l: MODEL)

    def run_with(self, backend, should_pause=None):
        """The exit code and cause records of one run."""
        out: list[int] = []
        records = captured(lambda: out.append(run_cli.run_models(self.plan, self.settings, backend, "run-tally",
                                                                 should_pause)))
        return out[0], records

    @staticmethod
    def tallies(records):
        """The run_tally records, as (locale, written, held, failed)."""
        return [(r["locale"], r["written"], r["held"], r["failed"]) for r in records if r["code"] == "run_tally"]

    def test_finished_run_sends_its_written_count(self):
        """Both texts written: one German line with written 2, the screen's source for "2 texts translated"."""
        code, records = self.run_with(FakeBackend())
        self.assertEqual(code, run_cli.EXIT_OK)
        self.assertEqual(self.tallies(records), [("de", 2, 0, 0)])

    def test_all_held_counts_held_and_keeps_the_notice_last(self):
        """Every answer held back: written 0, held 2, and all_held is still the last cause line (the run's notice)."""
        code, records = self.run_with(FakeBackend(["empty"]))
        self.assertEqual(code, run_cli.EXIT_OK)
        self.assertEqual(self.tallies(records), [("de", 0, 2, 0)])
        self.assertEqual(records[-1]["code"], "all_held")

    def test_paused_part_sends_its_own_counts_before_the_pause(self):
        """A pause after the first answer: that part's written count comes before run_paused, for Resume to add to."""
        backend = FakeBackend()
        code, records = self.run_with(backend, lambda: len(backend.calls) >= 1)
        self.assertEqual(code, run_cli.EXIT_STOPPED)
        codes = [r["code"] for r in records]
        self.assertEqual(codes[-2:], ["run_tally", "run_paused"])
        tally = self.tallies(records)
        self.assertEqual(len(tally), 1)
        # The written count matches what the pause line says was kept.
        self.assertEqual(tally[0][1], records[-1]["written"])
        self.assertGreaterEqual(tally[0][1], 1)

    def test_failed_run_sends_no_tally(self):
        """A run stopped by its own failure says how far it got in its cause; no run_tally line follows it."""
        with mock.patch.object(causes, "ollama_installed", return_value=True):
            code, records = self.run_with(FakeBackend(["ok", "down"]))
        self.assertEqual(code, run_cli.EXIT_STOPPED)
        self.assertEqual(self.tallies(records), [])

    def test_each_finished_text_sends_its_outcome_on_its_progress_line(self):
        """Review fix: a part the editor cuts off sends no run_tally, so every text's progress line names its outcome.

        Written texts and held answers each send their own outcome with their language, so a screen that stops
        reading mid-run still counts what was written.
        """
        def outcomes(backend):
            """The (item, outcome) pairs of a run's progress lines that carry an outcome."""
            err = io.StringIO()
            with mock.patch.dict(os.environ, {causes.PROGRESS_ENV: causes.PROGRESS_MODE}), \
                    contextlib.redirect_stderr(err), contextlib.redirect_stdout(io.StringIO()):
                run_cli.run_models(self.plan, self.settings, backend, "run-outcome")
            prefix = "saropa-progress:"
            sent = [json.loads(line[len(prefix):]) for line in err.getvalue().splitlines() if line.startswith(prefix)]
            return [(p.get("item"), p["outcome"]) for p in sent if "outcome" in p]

        self.assertEqual(outcomes(FakeBackend()), [("de", "written"), ("de", "written")])
        self._tmp.cleanup()
        self.setUp()
        self.assertEqual(outcomes(FakeBackend(["empty"])), [("de", "held"), ("de", "held")])

    def test_unchanged_and_unsent_texts_are_not_counted(self):
        """Only written, held and refused outcomes count; a language with none of them sends no line at all."""
        de, fr = type("Item", (), {"locale": "de"})(), type("Item", (), {"locale": "fr"})()
        report = runner.RunReport("r", [(de, runner.UNCHANGED, None), (de, runner.NOT_SENT, None),
                                        (fr, runner.WRITTEN, None), (fr, runner.REFUSED, "x"), (fr, runner.PARKED, None)])
        counted: dict[str, dict[str, int]] = {}
        run_cli._tally_outcomes(counted, report)
        self.assertEqual(counted, {"fr": {"written": 1, "held": 1, "failed": 1}})
        records = captured(lambda: run_cli._report_tally(counted))
        self.assertEqual(self.tallies(records), [("fr", 1, 1, 1)])


def _server_error(_call):
    """A scripted 500 answer, as the Ollama backend raises it."""
    from hub.engines.base import Transient

    raise Transient("server_error")


if __name__ == "__main__":
    unittest.main()
