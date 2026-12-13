"""``after_run``: the project's own steps after a translation run (UI plan 9.6, work item 18).

Why: these steps run commands from a project's settings file, which anyone
who can write the project can change. The rules pinned here are the safety
of the feature: a listed step never runs until the owner enables it on this
PC; a changed command needs enabling again; enabling and running need the
owner's click (or a typed yes), never an agent session; a step that uploads
confirms inline; a failed automatic step stops the ones after it.

Every command run here is a harmless fixture (this Python printing a line,
or exiting with a code) in a temporary folder; no real project command runs.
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
import subprocess  # noqa: E402
import tempfile  # noqa: E402
import unittest  # noqa: E402
from unittest import mock  # noqa: E402

from hub import cli, project_config  # noqa: E402
from hub.after_run import presets, python, runner, steps  # noqa: E402
from hub.cli import _common  # noqa: E402
from hub.engines.gate import agent_variables  # noqa: E402

SETTINGS = ".saropa/translate/config.yaml"
# A harmless step: this Python prints one line.
HELLO = [sys.executable, "-c", "print('hello from the step')"]


def _config(after_run: list) -> dict:
    """A valid project settings object with *after_run* steps."""
    return {"schema": project_config.SCHEMA, "name": "fixture", "locales": ["de"],
            "resources": [{"name": "app", "adapter": "arb", "source": "lib/l10n/app_en.arb",
                           "pattern": "lib/l10n/app_{file_tag}.arb"}],
            "after_run": after_run}


def _exit_with(code: int) -> list[str]:
    """A harmless step that prints a line and exits with *code*."""
    return [sys.executable, "-c", f"import sys; print('exiting {code}'); sys.exit({code})"]


class SchemaTests(unittest.TestCase):
    """The ``after_run`` field is strict: its entries become commands."""

    def test_valid_steps_parse(self):
        """A list command, a command line, the irreversible mark, a note and exit-code words are kept."""
        cfg = project_config.parse(_config([
            {"name": "One", "command": HELLO},
            {"name": "Two", "command": "Write-Output hi", "irreversible": True, "note": "Uploads.",
             "exit_codes": {"2": "lock held"}}]), "fixture")
        self.assertEqual([s.name for s in cfg.after_run], ["One", "Two"])
        self.assertEqual(cfg.after_run[0].command, tuple(HELLO))
        self.assertTrue(cfg.after_run[1].irreversible)
        self.assertEqual(cfg.after_run[1].exit_codes, {2: "lock held"})

    def test_mistakes_are_refused(self):
        """A typo'd key, a repeated name, a two-line command and a bad exit code are each refused."""
        bad = [{"name": "A", "command": HELLO, "irreversable": True},
               {"name": "a", "command": HELLO},
               {"name": "B", "command": "first\nsecond"},
               {"name": "C", "command": HELLO, "exit_codes": {"x": "no"}},
               {"name": "D", "command": HELLO, "irreversible": "true"}]
        with self.assertRaises(project_config.ConfigError) as caught:
            project_config.parse(_config(bad), "fixture")
        text = " | ".join(caught.exception.problems)
        for part in ("irreversable", "used twice", "after_run[2].command", "'x'", "after_run[4].irreversible"):
            self.assertIn(part, text)

    def test_no_steps_by_default(self):
        """Settings without the field have no steps."""
        data = _config([])
        del data["after_run"]
        self.assertEqual(project_config.parse(data, "fixture").after_run, ())


class _Base(unittest.TestCase):
    """A temporary project folder and tool data folder; real processes allowed for the fixture steps."""

    def setUp(self):
        # Registered first: the fixture steps are real (harmless) processes, which _hub_env blocks by default.
        real = mock.patch.object(subprocess, "Popen", _hub_env.REAL_POPEN)
        real.start()
        self.addCleanup(real.stop)
        tmp = tempfile.TemporaryDirectory(prefix="saropa after run ", ignore_cleanup_errors=True)
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name).resolve()
        self.hub = self.tmp / "data"
        self.folder = self.tmp / "project"
        self.folder.mkdir()
        # The tests stand in for the owner: the agent-session variables of the shell running them are removed.
        clean = {k: v for k, v in os.environ.items() if k not in agent_variables(os.environ)}
        clean.pop(_common.CLICK_ENV, None)
        env = mock.patch.dict(os.environ, clean, clear=True)
        env.start()
        self.addCleanup(env.stop)
        # No console: only the click counts as consent.
        stdin = mock.patch.object(sys, "stdin", io.StringIO(""))
        stdin.start()
        self.addCleanup(stdin.stop)

    def settings(self, after_run: list) -> None:
        """Write the project's own settings file with these steps."""
        path = self.folder / SETTINGS
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(_config(after_run)), encoding="utf-8")

    def cli(self, *argv: str, click: bool = False, env: dict | None = None) -> tuple[int, dict | str, str]:
        """Run ``after_run <folder> argv``; the JSON document (or the text) and stderr."""
        extra = dict(env or {})
        # The click signal is set for this one call, as the extension does for the child it starts.
        if click:
            extra[_common.CLICK_ENV] = _common.CLICK_VALUE
        out, err = io.StringIO(), io.StringIO()
        with mock.patch.dict(os.environ, extra), contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = cli.main(["--settings-dir", str(self.hub), "after_run", str(self.folder), *argv])
        text = out.getvalue()
        try:
            return code, json.loads(text), err.getvalue()
        except json.JSONDecodeError:
            return code, text, err.getvalue()


class EnableTests(_Base):
    """Listing never enables; enabling is the owner's act; a change needs enabling again."""

    def test_listed_step_is_not_enabled(self):
        """A step in the settings is shown, off, with its command."""
        self.settings([{"name": "Hello", "command": HELLO}])
        code, doc, _ = self.cli("list")
        self.assertEqual(code, 0)
        self.assertEqual(doc["schema"], "after-run-steps.v1")
        row = doc["steps"][0]
        self.assertEqual((row["enabled"], row["changed"], row["auto"], row["last"]), (False, False, False, None))
        self.assertIn("print", row["command"])

    def test_enable_needs_the_click(self):
        """Without the click and without a console, enabling is refused."""
        self.settings([{"name": "Hello", "command": HELLO}])
        code, doc, _ = self.cli("enable", "Hello")
        self.assertEqual(code, 1)
        self.assertEqual(doc["refused"][0]["reason_key"], "after_run.refused.no_consent")
        self.assertFalse(doc["steps"][0]["enabled"])

    def test_agent_session_never_enables(self):
        """An agent session is refused even with the click signal."""
        self.settings([{"name": "Hello", "command": HELLO}])
        code, doc, _ = self.cli("enable", "Hello", click=True, env={"CLAUDECODE": "1"})
        self.assertEqual(code, 1)
        self.assertEqual(doc["refused"][0]["reason_key"], "after_run.refused.agent")

    def test_changed_command_needs_enabling_again(self):
        """Enabled, then the settings change the command: the step reads as changed and will not run."""
        self.settings([{"name": "Hello", "command": HELLO}])
        self.assertEqual(self.cli("enable", "Hello", click=True)[0], 0)
        self.settings([{"name": "Hello", "command": _exit_with(0)}])
        code, doc, _ = self.cli("list")
        self.assertEqual((doc["steps"][0]["enabled"], doc["steps"][0]["changed"]), (False, True))
        code, doc, _ = self.cli("run", "Hello", "--json", click=True)
        self.assertEqual(code, 1)
        self.assertEqual(doc["refused"][0]["reason_key"], "after_run.refused.changed")
        self.assertEqual(doc["runs"], [])

    def test_removing_the_irreversible_mark_counts_as_a_change(self):
        """Dropping the mark would drop the inline confirm, so it needs enabling again."""
        self.settings([{"name": "Up", "command": HELLO, "irreversible": True}])
        self.cli("enable", "Up", click=True)
        self.settings([{"name": "Up", "command": HELLO}])
        self.assertTrue(self.cli("list")[1]["steps"][0]["changed"])

    def test_disable_needs_no_click(self):
        """Turning a step off is always allowed."""
        self.settings([{"name": "Hello", "command": HELLO}])
        self.cli("enable", "Hello", click=True)
        code, doc, _ = self.cli("disable", "Hello")
        self.assertEqual((code, doc["applied"], doc["steps"][0]["enabled"]), (0, True, False))


class RunTests(_Base):
    """Run Now: output, log, result words, the inline confirm and the lock."""

    def test_run_now_streams_logs_and_records(self):
        """An enabled step runs in the project folder; output, log and last result are kept."""
        self.settings([{"name": "Hello", "command": HELLO}])
        self.cli("enable", "Hello", click=True)
        code, doc, err = self.cli("run", "Hello", "--json", click=True)
        self.assertEqual(code, 0)
        run = doc["runs"][0]
        self.assertEqual((run["status"], run["exit_code"], run["result"]), ("done", 0, "Done"))
        self.assertIn("hello from the step", run["tail"])
        # With --json the output goes to stderr, so stdout held only the document.
        self.assertIn("hello from the step", err)
        log = Path(run["log"])
        self.assertTrue(log.is_file())
        # The project is not approved, so the log stays in the tool's data folder.
        self.assertTrue(log.is_relative_to(self.hub))
        self.assertIn("hello from the step", log.read_text(encoding="utf-8"))
        self.assertEqual(self.cli("list")[1]["steps"][0]["last"]["status"], "done")

    def test_run_needs_enabling_and_the_click(self):
        """Not enabled: refused; enabled without the click: refused; nothing ran either time."""
        self.settings([{"name": "Hello", "command": HELLO}])
        code, doc, _ = self.cli("run", "Hello", "--json", click=True)
        self.assertEqual(doc["refused"][0]["reason_key"], "after_run.refused.not_enabled")
        self.cli("enable", "Hello", click=True)
        code, doc, _ = self.cli("run", "Hello", "--json")
        self.assertEqual((code, doc["refused"][0]["reason_key"], doc["runs"]),
                         (1, "after_run.refused.no_consent", []))

    def test_irreversible_step_confirms_inline(self):
        """A step that uploads needs --confirm-irreversible on a manual run and to run automatically."""
        self.settings([{"name": "Up", "command": HELLO, "irreversible": True, "note": "Uploads."}])
        self.cli("enable", "Up", click=True)
        code, doc, _ = self.cli("run", "Up", "--json", click=True)
        self.assertEqual((code, doc["refused"][0]["reason_key"]), (1, "after_run.refused.needs_confirm"))
        code, doc, _ = self.cli("auto", "Up", "on", click=True)
        self.assertEqual(doc["refused"][0]["reason_key"], "after_run.refused.needs_confirm")
        code, doc, _ = self.cli("run", "Up", "--confirm-irreversible", "--json", click=True)
        self.assertEqual((code, doc["runs"][0]["status"]), (0, "done"))

    def test_exit_code_words(self):
        """A failed step says its own meaning of the code, or the code in plain words."""
        self.settings([{"name": "Lock", "command": _exit_with(2), "exit_codes": {"2": "lock held"}},
                       {"name": "Bad", "command": _exit_with(5)}])
        self.cli("enable", "Lock", click=True)
        self.cli("enable", "Bad", click=True)
        code, doc, _ = self.cli("run", "Lock", "--json", click=True)
        self.assertEqual((code, doc["runs"][0]["status"], doc["runs"][0]["result"]),
                         (1, "failed", "lock held"))
        doc = self.cli("run", "Bad", "--json", click=True)[1]
        self.assertEqual(doc["runs"][0]["result"], "Failed. The step's log shows why.")

    def test_missing_program_is_said_not_raised(self):
        """A program that does not exist gives a not-started result."""
        self.settings([{"name": "Gone", "command": [str(self.tmp / "no_such_program.exe")]}])
        self.cli("enable", "Gone", click=True)
        code, doc, _ = self.cli("run", "Gone", "--json", click=True)
        self.assertEqual((code, doc["runs"][0]["status"]), (1, "not_started"))

    def test_second_run_in_the_folder_is_refused(self):
        """While the folder's lock is held, another run is refused as busy."""
        self.settings([{"name": "Hello", "command": HELLO}])
        self.cli("enable", "Hello", click=True)
        project = steps.load_project(self.hub, self.folder)
        with runner.folder_lock(self.hub, project):
            code, doc, _ = self.cli("run", "Hello", "--json", click=True)
        self.assertEqual((code, doc["refused"][0]["reason_key"]), (1, "after_run.refused.busy"))

    def lock_path(self) -> Path:
        """The folder's lock file, found by holding the lock once (its name is a digest of the folder)."""
        project = steps.load_project(self.hub, self.folder)
        with runner.folder_lock(self.hub, project):
            found = list((steps.data_folder(self.hub) / "locks").glob("*.lock"))
        return found[0]

    def test_lock_of_a_gone_process_is_taken_over(self):
        """A lock left by a crashed run (its process gone) no longer blocks for hours: the next run takes it over."""
        self.settings([{"name": "Hello", "command": HELLO}])
        self.cli("enable", "Hello", click=True)
        path = self.lock_path()
        path.write_text("12345 67890\n", encoding="utf-8")
        # The holder is reported gone: the run goes ahead at once and leaves no lock behind.
        with mock.patch.object(runner, "_holder_alive", return_value=False):
            code, doc, _ = self.cli("run", "Hello", "--json", click=True)
        self.assertEqual((code, doc["runs"][0]["status"]), (0, "done"))
        self.assertFalse(path.exists())

    def test_lock_of_a_live_process_still_refuses(self):
        """A lock whose process still runs is a real run: refused as busy, the lock left in place."""
        self.settings([{"name": "Hello", "command": HELLO}])
        self.cli("enable", "Hello", click=True)
        path = self.lock_path()
        path.write_text("12345 67890\n", encoding="utf-8")
        with mock.patch.object(runner, "_holder_alive", return_value=True):
            code, doc, _ = self.cli("run", "Hello", "--json", click=True)
        self.assertEqual((code, doc["refused"][0]["reason_key"]), (1, "after_run.refused.busy"))
        self.assertTrue(path.exists())

    def test_holder_is_read_from_the_lock(self):
        """The lock names this process and its start; an id-only (older) lock reads with stamp 0; junk is None."""
        path = self.tmp / "x.lock"
        path.write_text("42 7\n", encoding="utf-8")
        self.assertEqual(runner._holder(path), (42, 7))
        path.write_text("42\n", encoding="utf-8")
        self.assertEqual(runner._holder(path), (42, 0))
        path.write_text("", encoding="utf-8")
        self.assertIsNone(runner._holder(path))
        # An unreadable lock is treated as held, so a lock being written by a starting run is never stolen.
        self.assertTrue(runner._holder_alive(None))
        # This very process is alive.
        project = steps.load_project(self.hub, self.folder)
        with runner.folder_lock(self.hub, project):
            held = runner._holder(next((steps.data_folder(self.hub) / "locks").glob("*.lock")))
        self.assertEqual(held[0], os.getpid())
        self.assertTrue(runner._holder_alive(held))

    def test_child_does_not_inherit_the_go_ahead(self):
        """The owner go-ahead and the click signal never reach a step."""
        env = runner.child_env({"SAROPA_TRANSLATE_OWNER_GO": "run-it", "SAROPA_TRANSLATE_CLICK": "confirmed",
                                "PATH": "x"})
        self.assertEqual(set(env), {"PATH", "PYTHONIOENCODING"})

    def test_command_line_uses_the_platform_shell(self):
        """A command line runs through PowerShell on Windows and sh elsewhere; a list runs as is."""
        # The command line is passed unchanged, followed by the tool's exit line (on its own lines).
        self.assertEqual(runner.shell_argv("a b", os_name="nt", which=lambda n: "pwsh.exe" if n == "pwsh" else None),
                         ["pwsh.exe", "-NoProfile", "-NonInteractive", "-Command", "a b" + runner._PS_EXIT])
        self.assertEqual(runner.shell_argv("a b", os_name="posix"), ["/bin/sh", "-c", "a b"])
        self.assertEqual(runner.shell_argv(("x", "y")), ["x", "y"])


class AutoTests(_Base):
    """Run automatically: off by default, the owner's opt-in, in order, stopped by a failure."""

    def test_nothing_runs_by_default(self):
        """Enabled steps do not run automatically until turned on."""
        self.settings([{"name": "Hello", "command": HELLO}])
        self.cli("enable", "Hello", click=True)
        code, doc, _ = self.cli("run-auto", "--json")
        self.assertEqual((code, doc["runs"], doc["skipped"]), (0, [], []))

    def test_nothing_to_run_ignores_the_lock(self):
        """With nothing set to run, run-auto answers at once even while another step holds the folder's lock.

        The extension asks run-auto before every translation run when it has not read the list yet; an empty
        answer must not refuse the translation as busy.
        """
        self.settings([{"name": "Hello", "command": HELLO}])
        project = steps.load_project(self.hub, self.folder)
        with runner.folder_lock(self.hub, project):
            code, doc, _ = self.cli("run-auto", "--when", "before", "--json")
        self.assertEqual((code, doc["refused"], doc["runs"]), (0, [], []))

    def test_failure_stops_the_rest(self):
        """The chain runs in settings order; after a failure the later steps are listed as not run."""
        self.settings([{"name": "First", "command": HELLO}, {"name": "Fails", "command": _exit_with(1)},
                       {"name": "Last", "command": HELLO}])
        for name in ("First", "Fails", "Last"):
            self.cli("enable", name, click=True)
            self.assertEqual(self.cli("auto", name, "on", click=True)[0], 0)
        code, doc, _ = self.cli("run-auto", "--json")
        self.assertEqual(code, 1)
        self.assertEqual([r["name"] for r in doc["runs"]], ["First", "Fails"])
        self.assertEqual([(s["name"], s["reason_key"]) for s in doc["skipped"]],
                         [("Last", "after_run.skipped.after_failure")])

    def test_changed_auto_step_stops_the_chain(self):
        """A step set to run automatically whose command changed does not run, and stops the ones after it."""
        self.settings([{"name": "A", "command": HELLO}, {"name": "B", "command": HELLO}])
        for name in ("A", "B"):
            self.cli("enable", name, click=True)
            self.cli("auto", name, "on", click=True)
        self.settings([{"name": "A", "command": _exit_with(0)}, {"name": "B", "command": HELLO}])
        code, doc, _ = self.cli("run-auto", "--json")
        self.assertEqual((code, doc["runs"]), (1, []))
        self.assertEqual([s["reason_key"] for s in doc["skipped"]],
                         ["after_run.refused.changed", "after_run.skipped.after_failure"])

    def test_agent_session_never_runs_the_chain(self):
        """run-auto is refused in an agent session even though it needs no click."""
        self.settings([{"name": "Hello", "command": HELLO}])
        self.cli("enable", "Hello", click=True)
        self.cli("auto", "Hello", "on", click=True)
        code, doc, _ = self.cli("run-auto", "--json", env={"CLAUDECODE": "1"})
        self.assertEqual((code, doc["refused"][0]["reason_key"], doc["runs"]), (1, "after_run.refused.agent", []))


class ProjectScriptTests(_Base):
    """Work item 18b: Python scripts in the project, the Python per PC, its version, cwd, args and when.

    The scripts are fixtures written into the temporary project; the Python
    is this test's own interpreter.
    """

    def setUp(self):
        super().setUp()
        # Every test asks the Pythons afresh, so a probe cached by another test never answers for this one.
        python.forget_probes()
        self.addCleanup(python.forget_probes)

    def script(self, rel: str, body: str) -> None:
        """Write a fixture script at *rel* inside the project."""
        path = self.folder / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(body, encoding="utf-8")

    def enable(self, *names: str, auto: bool = False) -> None:
        """Enable (and optionally turn on run automatically for) the named steps, as the owner would."""
        for name in names:
            self.assertEqual(self.cli("enable", name, click=True)[0], 0)
            if auto:
                self.assertEqual(self.cli("auto", name, "on", click=True)[0], 0)

    def test_schema_rules(self):
        """script and command exclude each other; paths stay inside; args only with script; when and spec checked."""
        bad = [{"name": "A", "script": "x.py", "command": HELLO},
               {"name": "B", "script": "../outside.py"},
               {"name": "C", "script": "C:/abs.py"},
               {"name": "D", "script": "notes.txt"},
               {"name": "E", "command": HELLO, "args": ["x"]},
               {"name": "F", "script": "x.py", "when": "sometimes"},
               {"name": "G", "script": "x.py", "requires_python": "newest"},
               {"name": "H", "command": HELLO, "cwd": "../up"}]
        with self.assertRaises(project_config.ConfigError) as caught:
            project_config.parse(_config(bad), "fixture")
        text = " | ".join(caught.exception.problems)
        for part in ("not both", "after_run[1].script", "after_run[2].script", "Python file", "after_run[4].args",
                     "after_run[5].when", "after_run[6].requires_python", "after_run[7].cwd"):
            self.assertIn(part, text)
        good = project_config.parse(_config([{"name": "S", "script": r"tools\check.py", "args": ["--x"],
                                              "cwd": "tools/", "requires_python": ">=3.8, <99", "when": "check"}]),
                                    "fixture").after_run[0]
        self.assertEqual((good.command, good.script, good.args, good.cwd, good.requires_python, good.when),
                         (None, "tools/check.py", ("--x",), "tools", ">=3.8,<99", "check"))

    def test_old_steps_keep_their_digest(self):
        """A step without 18b's fields digests as before, so an enabling made before 18b still holds."""
        step = project_config.AfterRunStep("Hello", tuple(HELLO))
        payload = json.dumps({"command": list(HELLO), "folder": steps.folder_key(self.folder), "irreversible": False},
                             sort_keys=True, ensure_ascii=True)
        self.assertEqual(steps.digest(self.folder, step), __import__("hashlib").sha256(payload.encode()).hexdigest())

    def test_script_runs_with_args_in_its_folder(self):
        """The script runs with the default Python, its arguments, in its cwd; the list shows the Python."""
        self.script("tools/show.py", "import os, sys\nprint('cwd=' + os.path.basename(os.getcwd()))\n"
                                     "print('args=' + ','.join(sys.argv[1:]))\n")
        self.settings([{"name": "Show", "script": "tools/show.py", "args": ["a b", "c"], "cwd": "tools"}])
        row = self.cli("list")[1]["steps"][0]
        self.assertEqual((row["kind"], row["when"], row["python"]["ok"], row["python"]["chosen"]),
                         ("script", "after", True, False))
        self.enable("Show")
        code, doc, _ = self.cli("run", "Show", "--json", click=True)
        self.assertEqual(code, 0)
        self.assertIn("cwd=tools", doc["runs"][0]["tail"])
        self.assertIn("args=a b,c", doc["runs"][0]["tail"])

    def test_version_requirement_blocks_with_the_fix(self):
        """A Python that does not meet requires_python is shown with the fix, and the script does not start."""
        self.script("x.py", "print('ran')\n")
        self.settings([{"name": "Needs", "script": "x.py", "requires_python": ">=99"}])
        row = self.cli("list")[1]["steps"][0]
        self.assertEqual((row["python"]["ok"], row["python"]["problem"]), (False, "wrong_version"))
        self.assertIn("Choose another Python", row["python"]["problem_text"])
        self.enable("Needs")
        code, doc, _ = self.cli("run", "Needs", "--json", click=True)
        run = doc["runs"][0]
        self.assertEqual((code, run["status"]), (1, "not_started"))
        self.assertIn("needs Python >=99", run["result"])
        self.assertNotIn("ran", run["tail"])

    def test_missing_script_and_folder_are_said(self):
        """A script or working folder that is not in the project is a plain did-not-start."""
        self.settings([{"name": "Gone", "script": "gone.py"}, {"name": "NoDir", "command": HELLO, "cwd": "nodir"}])
        self.enable("Gone", "NoDir")
        self.assertIn("gone.py is not in the project", self.cli("run", "Gone", "--json", click=True)[1]["runs"][0]["result"])
        self.assertIn("nodir", self.cli("run", "NoDir", "--json", click=True)[1]["runs"][0]["result"])

    def test_choose_python(self):
        """Choosing needs the click; a non-Python is refused; a command step has none; default goes back."""
        self.script("x.py", "print('ran')\n")
        self.settings([{"name": "S", "script": "x.py"}, {"name": "C", "command": HELLO}])
        code, doc, _ = self.cli("python", "S", sys.executable)
        self.assertEqual(doc["refused"][0]["reason_key"], "after_run.refused.no_consent")
        code, doc, _ = self.cli("python", "S", sys.executable, click=True)
        self.assertEqual((code, doc["steps"][0]["python"]["chosen"]), (0, True))
        not_python = self.folder / "x.py"
        code, doc, _ = self.cli("python", "S", str(not_python), click=True)
        self.assertEqual(doc["refused"][0]["reason_key"], "after_run.refused.not_python")
        code, doc, _ = self.cli("python", "C", sys.executable, click=True)
        self.assertEqual(doc["refused"][0]["reason_key"], "after_run.refused.not_script")
        code, doc, _ = self.cli("python", "S", "default")
        self.assertEqual((code, doc["steps"][0]["python"]["chosen"]), (0, False))
        code, doc, _ = self.cli("python", "S", sys.executable, click=True, env={"CLAUDECODE": "1"})
        self.assertEqual(doc["refused"][0]["reason_key"], "after_run.refused.agent")

    def test_interpreters_lists_this_python(self):
        """The list holds this test's Python with its version; the default is the tool's own."""
        code, doc, _ = self.cli("interpreters")
        self.assertEqual((code, doc["schema"]), (0, "after-run-interpreters.v1"))
        version = ".".join(str(n) for n in sys.version_info[:3])
        self.assertEqual(doc["default"]["version"], version)
        self.assertTrue(any(i["version"] == version for i in doc["interpreters"]))

    def test_candidates_skip_store_alias_and_scan_roots(self):
        """The WindowsApps alias is never offered; version-named folders in a root are scanned, others not."""
        root = self.tmp / "roots"
        exe = "python.exe" if os.name == "nt" else "python3"
        for child in ("Python399", "Other"):
            (root / child).mkdir(parents=True)
            (root / child / exe).write_text("", encoding="utf-8")
        found = python._candidates(lambda name: r"C:\Users\x\AppData\Local\Microsoft\WindowsApps\python.exe",
                                   [root])
        self.assertIn(os.path.abspath(root / "Python399" / exe), found)
        self.assertNotIn(os.path.abspath(root / "Other" / exe), found)
        self.assertFalse(any("WindowsApps" in p for p in found))

    def test_version_spec(self):
        """A bare version means that or newer; clauses compare as many parts as they name."""
        self.assertTrue(python.meets("3.10", (3, 12, 1)))
        self.assertFalse(python.meets("3.10", (3, 9, 18)))
        self.assertTrue(python.meets(">=3.10,<3.14", (3, 13, 0)))
        self.assertFalse(python.meets(">=3.10,<3.14", (3, 14, 0)))
        self.assertTrue(python.meets("==3.12", (3, 12, 4)))
        self.assertFalse(python.meets("!=3.12", (3, 12, 4)))

    def test_manual_step_cannot_run_by_itself(self):
        """when: manual refuses run automatically, with the fix; Run Now still works."""
        self.settings([{"name": "M", "command": HELLO, "when": "manual"}])
        self.cli("enable", "M", click=True)
        code, doc, _ = self.cli("auto", "M", "on", click=True)
        self.assertEqual(doc["refused"][0]["reason_key"], "after_run.refused.manual_only")
        self.assertEqual(self.cli("run", "M", "--json", click=True)[0], 0)

    def test_changing_when_needs_enabling_again(self):
        """Moving a step from manual to before would make it run by itself, so it reads as changed."""
        self.settings([{"name": "W", "command": HELLO, "when": "manual"}])
        self.cli("enable", "W", click=True)
        self.settings([{"name": "W", "command": HELLO, "when": "before"}])
        self.assertTrue(self.cli("list")[1]["steps"][0]["changed"])

    def test_phases(self):
        """before runs only before steps; after runs after steps then checks; a failed check stops no other check."""
        self.settings([{"name": "Check1", "command": _exit_with(3), "when": "check"},
                       {"name": "Before", "command": HELLO, "when": "before"},
                       {"name": "After", "command": HELLO},
                       {"name": "Check2", "command": HELLO, "when": "check"}])
        self.enable("Check1", "Before", "After", "Check2", auto=True)
        code, doc, _ = self.cli("run-auto", "--when", "before", "--json")
        self.assertEqual((code, [r["name"] for r in doc["runs"]]), (0, ["Before"]))
        code, doc, _ = self.cli("run-auto", "--json")
        self.assertEqual((code, [r["name"] for r in doc["runs"]]), (1, ["After", "Check1", "Check2"]))
        self.assertEqual(doc["runs"][1]["result"], "Found problems. The step's log lists them.")
        self.assertEqual(doc["runs"][2]["result"], "Passed")
        self.assertEqual(doc["skipped"], [])

    def test_before_commit_phases(self):
        """before_commit runs alone ahead of a commit; written runs it first, then after and checks; after skips it."""
        self.settings([{"name": "After", "command": HELLO}, {"name": "Clean", "command": HELLO, "when": "before_commit"},
                       {"name": "Check", "command": HELLO, "when": "check"}])
        self.enable("After", "Clean", "Check", auto=True)
        for when, names in (("before_commit", ["Clean"]), ("written", ["Clean", "After", "Check"]),
                            ("after", ["After", "Check"])):
            code, doc, _ = self.cli("run-auto", "--when", when, "--json")
            self.assertEqual((code, [r["name"] for r in doc["runs"]]), (0, names), when)

    def test_failed_before_commit_step_stops_the_rest(self):
        """A failed cleanup stops the later steps: an upload must not read files it did not finish."""
        self.settings([{"name": "Upload", "command": HELLO},
                       {"name": "Clean", "command": _exit_with(1), "when": "before_commit"}])
        self.enable("Upload", "Clean", auto=True)
        code, doc, _ = self.cli("run-auto", "--when", "written", "--json")
        self.assertEqual((code, [s["name"] for s in doc["skipped"]]), (1, ["Upload"]))

    def test_failed_after_step_skips_the_checks(self):
        """A failed after step stops the checks too: they would look at what it did not finish."""
        self.settings([{"name": "After", "command": _exit_with(1)}, {"name": "Check", "command": HELLO, "when": "check"}])
        self.enable("After", "Check", auto=True)
        code, doc, _ = self.cli("run-auto", "--json")
        self.assertEqual([s["name"] for s in doc["skipped"]], ["Check"])


class ProjconfAndPresetTests(_Base):
    """Steps are added to the tool's copy through projconf; presets are valid steps."""

    def projconf(self, op: str, value: str) -> dict:
        """``projconf <folder> change --op OP --value VALUE``."""
        out = io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(io.StringIO()):
            cli.main(["--settings-dir", str(self.hub), "projconf", str(self.folder), "change", "--op", op,
                      "--value", value])
        return json.loads(out.getvalue())

    def test_add_replace_and_remove(self):
        """add-after-step adds, the same name replaces in place, remove-after-step removes."""
        self.settings([])
        doc = self.projconf("add-after-step", json.dumps({"name": "Hello", "command": HELLO}))
        self.assertTrue(doc["applied"])
        self.projconf("add-after-step", json.dumps({"name": "Second", "command": HELLO}))
        self.projconf("add-after-step", json.dumps({"name": "hello", "command": _exit_with(0)}))
        held = json.loads(next((self.hub / "project_configs").glob("*.json")).read_text(encoding="utf-8"))
        self.assertEqual([s["name"] for s in held["after_run"]], ["hello", "Second"])
        self.projconf("remove-after-step", "SECOND")
        held = json.loads(next((self.hub / "project_configs").glob("*.json")).read_text(encoding="utf-8"))
        self.assertEqual([s["name"] for s in held["after_run"]], ["hello"])

    def test_bad_step_is_refused(self):
        """A step the schema would refuse is never stored."""
        self.settings([])
        doc = self.projconf("add-after-step", json.dumps({"name": "X", "command": HELLO, "uploads": True}))
        self.assertFalse(doc["applied"])
        self.assertEqual(doc["refused"][0]["reason_key"], "projconf.refused.invalid_value")

    def test_contacts_preset(self):
        """Suggested only for a Contacts-like folder; its steps pass the schema; the upload is irreversible."""
        found = presets.presets(self.folder)
        self.assertFalse(found[0]["suggested"])
        marker = self.folder / "scripts" / "l10n" / "setup_arb_translate.py"
        marker.parent.mkdir(parents=True)
        marker.write_text("", encoding="utf-8")
        found = presets.presets(self.folder)
        self.assertTrue(found[0]["suggested"])
        cfg = project_config.parse(_config(found[0]["steps"]), "fixture")
        self.assertEqual([s.irreversible for s in cfg.after_run], [False, False, True])
        # The cleanup Contacts' commit check needs runs before the commit; the upload stays after it.
        self.assertEqual([s.when for s in cfg.after_run], ["before_commit", "before_commit", "after"])
        # Project scripts, not commands: the settings name the script only, and the Python is chosen per PC.
        self.assertEqual([s.command for s in cfg.after_run], [None, None, None])
        self.assertEqual([s.script for s in cfg.after_run],
                         ["scripts/l10n/regen_l10n.py", "scripts/audit/lint/lint_baseline_generate.py",
                          "scripts/l10n/setup_arb_translate.py"])
        self.assertEqual(cfg.after_run[2].args, ("--run-mode", "publish"))
        # No interpreter path of this PC is written into the project's settings.
        self.assertNotIn(os.path.dirname(sys.executable).casefold(), json.dumps(found[0]["steps"]).casefold())

    def test_every_preset_step_has_a_plain_sentence(self):
        """The After Translating screen shows one sentence per step: the tool keeps one per step name, outside the step."""
        for preset in presets.presets(self.folder):
            self.assertEqual(sorted(preset["about"]), sorted(s["name"] for s in preset["steps"]), preset["id"])
            for sentence in preset["about"].values():
                self.assertTrue(sentence.endswith("."), sentence)
            # The step itself carries no such field: a step is written verbatim into the project's settings.
            self.assertTrue(all("about" not in s for s in preset["steps"]))

    def test_site_preset(self):
        """saropa.com: suggested only for the site; refresh before a run, build after, both without the site's Git."""
        site = next(p for p in presets.presets(self.folder) if p["id"] == "saropa_com_pages")
        self.assertFalse(site["suggested"])
        marker = self.folder / "scripts" / "modules" / "i18n" / "i18n_extract.py"
        marker.parent.mkdir(parents=True)
        marker.write_text("", encoding="utf-8")
        site = next(p for p in presets.presets(self.folder) if p["id"] == "saropa_com_pages")
        self.assertTrue(site["suggested"])
        cfg = project_config.parse(_config(site["steps"]), "fixture")
        self.assertEqual([s.when for s in cfg.after_run], ["before", "after"])
        # Never irreversible and never publishing: the tool does not deploy the site.
        self.assertEqual([s.irreversible for s in cfg.after_run], [False, False])
        self.assertEqual([s.script for s in cfg.after_run], ["scripts/setup_arb_translate.py"] * 2)
        self.assertEqual([s.args for s in cfg.after_run], [("--dry-run", "--no-git"), ("--generate", "--no-git")])

    def test_preset_python_is_the_standard_build(self):
        """A free-threaded interpreter is swapped for the python.exe beside it; without one it is kept."""
        threaded = self.folder / "python3.14t.exe"
        with mock.patch.object(presets.sys, "executable", str(threaded)), \
                mock.patch.object(presets.sysconfig, "get_config_var", return_value=1):
            self.assertEqual(presets._translation_python(), str(threaded))
            (self.folder / "python.exe").write_text("", encoding="utf-8")
            self.assertEqual(presets._translation_python(), str(self.folder / "python.exe"))
        with mock.patch.object(presets.sysconfig, "get_config_var", return_value=0):
            self.assertEqual(presets._translation_python(), sys.executable)


def _run_python(code: str) -> list[str]:
    """A harmless step: this Python running *code*."""
    return [sys.executable, "-c", code]


class ReviewHardeningTests(_Base):
    """Review fixes: exit codes through PowerShell, the environment, the lock, limits, links, the Python picker."""

    def setUp(self):
        super().setUp()
        python.forget_probes()
        self.addCleanup(python.forget_probes)

    def project(self):
        """The fixture project as the runner sees it."""
        return steps.load_project(self.hub, self.folder)

    @unittest.skipUnless(os.name == "nt", "PowerShell command lines run on Windows only")
    def test_powershell_keeps_the_exit_code(self):
        """A command line's failed program exit code reaches the result, so its exit_codes words match."""
        line = f"& '{sys.executable}' -c 'import sys; sys.exit(4)'"
        self.settings([{"name": "Four", "command": line, "exit_codes": {"4": "four"}}])
        self.cli("enable", "Four", click=True)
        code, doc, _ = self.cli("run", "Four", "--json", click=True)
        self.assertEqual((code, doc["runs"][0]["exit_code"], doc["runs"][0]["result"]), (1, 4, "four"))

    def test_child_env_drops_every_signal_in_any_case(self):
        """The go-ahead in lower case, the test target and the machine-translation switch never reach a step."""
        env = runner.child_env({"saropa_translate_owner_go": "run-it", "SAROPA_TRANSLATE_TARGET": "x",
                                "SAROPA_I18N_MACHINE_TRANSLATE": "1", "PATH": "x"})
        self.assertEqual(set(env), {"PATH", "PYTHONIOENCODING"})

    def test_release_keeps_a_lock_that_is_not_ours(self):
        """A lock taken over by another run while this one held it is left in place at the end."""
        project = self.project()
        with runner.folder_lock(self.hub, project):
            path = next((steps.data_folder(self.hub) / "locks").glob("*.lock"))
            # Another run's id and start stamp, written over ours (a takeover after the time limit).
            path.write_text("1 1\n", encoding="utf-8")
        self.assertTrue(path.exists())

    def test_time_limit_stops_the_whole_tree(self):
        """A step past its time limit is stopped with the process it started, and reads as failed."""
        child = "import subprocess, sys; p = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(120)']);" \
                " print(p.pid, flush=True); p.wait()"
        self.settings([{"name": "Hang", "command": _run_python(child)}])
        project = self.project()
        result = runner.run_step(self.hub, project, project.step("Hang"), lambda line: None, timeout=3)
        self.assertEqual(result["status"], "failed")
        self.assertIn("Stopped after", result["result"])
        grandchild = int(result["tail"][0])
        from daemon.locks import process_start_time
        # taskkill or the process group kill has returned before the read ends; allow the OS a moment to reap.
        for _ in range(50):
            if process_start_time(grandchild) is None:
                break
            __import__("time").sleep(0.1)
        self.assertIsNone(process_start_time(grandchild))

    def test_long_line_and_log_are_capped(self):
        """Output without line breaks is read in pieces; past the log limit the output is streamed, not kept."""
        self.settings([{"name": "Big", "command": _run_python("import sys; sys.stdout.write('x' * 200000); "
                                                              "print(); [print(i) for i in range(50)]")}])
        project = self.project()
        seen: list[str] = []
        with mock.patch.object(runner, "MAX_LOG_BYTES", 100 * 1024):
            result = runner.run_step(self.hub, project, project.step("Big"), seen.append)
        self.assertEqual(result["status"], "done")
        self.assertTrue(all(len(line) <= runner.MAX_LINE_BYTES for line in seen))
        self.assertEqual(seen[-1], "49")
        log = Path(result["log"]).read_text(encoding="utf-8")
        self.assertIn("The log stops here", log)
        self.assertNotIn("\n49\n", log)

    def test_cwd_through_a_link_out_of_the_project_does_not_start(self):
        """A cwd that is a link to a folder outside the project is refused before anything starts."""
        outside = self.tmp / "outside"
        outside.mkdir()
        link = self.folder / "tools"
        try:
            os.symlink(outside, link, target_is_directory=True)
        except OSError:
            try:
                import _winapi
                _winapi.CreateJunction(str(outside), str(link))
            except (ImportError, OSError):
                self.skipTest("no symbolic link or junction can be made here")
        self.settings([{"name": "Out", "command": HELLO, "cwd": "tools"}])
        project = self.project()
        result = runner.run_step(self.hub, project, project.step("Out"), lambda line: None)
        self.assertEqual(result["status"], "not_started")
        self.assertIn("outside the project", result["result"])

    def test_probe_never_starts_a_program_not_named_python(self):
        """A path that is not named like a Python is refused without being started."""
        other = self.folder / "tool.exe"
        other.write_text("", encoding="utf-8")

        def never(*args, **kwargs):
            raise AssertionError("started")

        self.assertEqual(python.probe(str(other), runner=never).problem, "not_python")

    def test_probe_answer_is_checked(self):
        """An answer whose version is not whole numbers reads as not a Python, never a crash."""
        fake = self.folder / ("python.exe" if os.name == "nt" else "python3")
        fake.write_text("", encoding="utf-8")
        for answer in ('{"version": ["x", 1, 2]}', '{"version": [true, 1]}', '{"version": [3]}'):
            python.forget_probes()
            done = subprocess.CompletedProcess([], 0, stdout=answer, stderr="")
            self.assertEqual(python.probe(str(fake), runner=lambda *a, **k: done).problem, "not_python")

    def test_choosing_a_python_starts_nothing_before_consent(self):
        """Without the click the chosen path is never asked its version; a non-Python name is refused unasked."""
        self.script_file()
        self.settings([{"name": "S", "script": "x.py"}])
        fake = self.tmp / "other" / ("python.exe" if os.name == "nt" else "python3")
        fake.parent.mkdir()
        fake.write_text("", encoding="utf-8")
        code, doc, _ = self.cli("python", "S", str(fake))
        self.assertEqual(doc["refused"][0]["reason_key"], "after_run.refused.no_consent")
        self.assertNotIn(os.path.normcase(str(fake)), python._probed)
        code, doc, _ = self.cli("python", "S", str(self.folder / "x.py"), click=True)
        self.assertEqual(doc["refused"][0]["reason_key"], "after_run.refused.not_python")
        self.assertNotIn(os.path.normcase(str(self.folder / "x.py")), python._probed)

    def script_file(self) -> None:
        """A fixture script x.py in the project."""
        (self.folder / "x.py").write_text("print('ran')\n", encoding="utf-8")

    def test_run_auto_with_nothing_set_is_done_at_once(self):
        """No step set for the moment: exit 0 even in an agent session and while the lock is held."""
        self.settings([{"name": "Hello", "command": HELLO, "when": "before"}])
        self.cli("enable", "Hello", click=True)
        with runner.folder_lock(self.hub, self.project()):
            code, doc, _ = self.cli("run-auto", "--when", "before", "--json", env={"CLAUDECODE": "1"})
        self.assertEqual((code, doc["runs"], doc["refused"], doc["skipped"]), (0, [], [], []))


if __name__ == "__main__":
    unittest.main()
