"""Start Ollama at sign-in, and the go-between that keeps a started server out of Stop's reach.

Everything here is a fake: a fake set of sign-in entries, a fake registry module,
a fake task listing, temp folders and fake process starters. Nothing reads or
writes this PC's registry, Startup folders, tasks or services, and nothing is
started (the real-process tests are in test_engines_detach_real.py).
"""
from __future__ import annotations

import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

# Cache isolation first (repo rule), then the hub test environment (WS01).
_TESTS = Path(__file__).resolve().parent
sys.path.insert(0, str(_TESTS.parents[1] / "i18n" / "tests"))
import _isolation  # noqa: E402,F401
sys.path.insert(0, str(_TESTS))
import _hub_env  # noqa: E402,F401  (after _isolation)

sys.path.insert(0, str(_hub_env.fixture_dir("write")))
import write_project as wp  # noqa: E402

from hub.cli import engines as engines_cli  # noqa: E402
from hub.engines import detach, signin, signin_launch  # noqa: E402
from hub.engines.gate import NoGoAhead  # noqa: E402
from hub.l10n import configure  # noqa: E402

ARGV = ["C:\\Programs\\Ollama\\ollama app.exe"]
PYTHONW = "C:\\Py\\pythonw.exe"


class Temp(unittest.TestCase):
    """A test with its own folder for the launcher's files."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name) / signin.FOLDER_NAME
        self.launch = self.make()

    def make(self, program=ARGV, python=PYTHONW, port=11434, folder=None):
        """What the entry would run."""
        return signin.Launch(folder or self.folder, program, port, python)


class FakeStartup:
    """Sign-in entries held in memory."""

    def __init__(self, run=None, machine=None, files=None, off=(), tasks=(), services=()):
        """*run*/*machine*: Run values; *files*: user Startup files; *off*: names Windows has turned off.

        *tasks*/*services*: (name, command) rows, or an OSError for a source that cannot be read.
        """
        self.task_rows, self.service_rows = tasks, services
        self.run = {signin.USER: dict(run or {}), signin.MACHINE: dict(machine or {})}
        self.files = list(files or [])
        self.off = set(off)
        self.writes: list[tuple] = []

    def run_values(self, scope):
        return dict(self.run[scope])

    def folder_files(self, scope):
        return list(self.files) if scope == signin.USER else []

    def enabled(self, scope, kind, name):
        return name not in self.off

    def tasks(self):
        return self._rows(self.task_rows)

    def services(self):
        return self._rows(self.service_rows)

    @staticmethod
    def _rows(rows):
        if isinstance(rows, Exception):
            raise rows
        return list(rows)

    def set_run(self, name, command):
        self.writes.append(("set", name, command))
        self.run[signin.USER][name] = command

    def delete_run(self, name):
        self.writes.append(("delete", name))
        del self.run[signin.USER][name]


class StateTests(Temp):
    """What the switch reads and what it allows."""

    def state(self, startup, launch=None):
        found = signin.read_state(startup, launch or self.launch)
        return found["state"], found["actions"]

    def ours(self):
        """Entries holding this tool's value, with its files written."""
        self.launch.install()
        return {signin.OUR_NAME: self.launch.line()}

    def test_the_entry_runs_the_launcher_without_a_window(self):
        """pythonw runs the copy in the settings folder; the Start command is in its configuration."""
        script = str(self.folder / signin.SCRIPT_NAME)
        self.assertEqual(self.launch.line(), signin.command_line([PYTHONW, "-I", script]))
        self.launch.install()
        config = json.loads((self.folder / signin_launch.CONFIG_NAME).read_text(encoding="utf-8"))
        self.assertEqual(config, {"argv": ARGV, "port": 11434})
        self.assertEqual((self.folder / signin.SCRIPT_NAME).read_bytes(), Path(signin_launch.__file__).read_bytes())

    def test_each_state(self):
        """Off by default; anything else that starts Ollama is reported; ours is the only one offered for removal."""
        ours = self.ours()
        self.assertEqual(self.state(FakeStartup()), ("off", ["on"]))
        self.assertEqual(self.state(FakeStartup(run=ours)), ("on", ["off"]))
        self.assertEqual(self.state(FakeStartup(run=ours, off=[signin.OUR_NAME])), ("on_disabled", ["off"]))
        # The earlier kind of entry ran the program itself and left a console window open.
        self.assertEqual(self.state(FakeStartup(run={signin.OUR_NAME: '"C:\\old\\ollama.exe" serve'})),
                         ("on_stale", ["on", "off"]))
        # Another program or port than the entry was made for.
        for changed in (self.make(program=["x.exe"]), self.make(port=12000)):
            self.assertEqual(self.state(FakeStartup(run=ours), changed), ("on_stale", ["on", "off"]))
        self.assertEqual(self.state(FakeStartup(run=ours), self.make(program=None)), ("on_stale", ["off"]))
        # An older launcher on disk.
        (self.folder / signin.SCRIPT_NAME).write_text("old", encoding="utf-8")
        self.assertEqual(self.state(FakeStartup(run=ours)), ("on_stale", ["on", "off"]))
        self.launch.install()
        self.assertEqual(self.state(FakeStartup(files=["Ollama.lnk"])), ("other", []))
        self.assertEqual(self.state(FakeStartup(machine={"Server": "C:\\x\\ollama.exe serve"})), ("other", []))
        self.assertEqual(self.state(FakeStartup(files=["Ollama.lnk"], off=["Ollama.lnk"])), ("other_disabled", []))
        self.assertEqual(self.state(FakeStartup(run=ours, files=["Ollama.lnk"])), ("on_and_other", ["off"]))
        self.assertEqual(self.state(FakeStartup(), self.make(program=None)), ("no_program", []))
        self.assertEqual(self.state(FakeStartup(), self.make(python=None)), ("no_launcher", []))
        self.assertEqual(self.state(FakeStartup(), self.make(folder=Path("C:\\" + "d" * 300))), ("too_long", []))
        self.assertEqual(signin.read_state(None, self.launch)["state"], "unsupported")

    def test_tasks_and_services_count_as_other_entries(self):
        """A task or service that starts Ollama blocks a second entry and says what it is."""
        for kind, startup in (("task", FakeStartup(tasks=[("Nightly", "C:\\o\\ollama.exe serve")])),
                              ("service", FakeStartup(services=[("LLM", "nssm.exe C:\\o\\ollama.exe")]))):
            found = signin.read_state(startup, self.launch)
            self.assertEqual((found["state"], found["actions"], found["others"][0]["kind"]), ("other", [], kind))
            with self.assertRaises(signin.Refused):
                signin.turn_on(startup, self.launch)
            self.assertEqual(startup.writes, [])
        unrelated = FakeStartup(tasks=[("Backup", "backup.exe")], services=[("Spooler", "spoolsv.exe")])
        self.assertEqual(self.state(unrelated), ("off", ["on"]))

    def test_a_source_that_cannot_be_read_is_named(self):
        """Tasks or services alone do not hide the rest."""
        found = signin.read_state(FakeStartup(tasks=OSError("no"), services=PermissionError("no")), self.launch)
        self.assertEqual((found["state"], found["unreadable"]), ("off", ["tasks", "services"]))

    def test_unreadable_entries_are_said(self):
        """A registry that cannot be read offers no change."""
        broken = FakeStartup()
        broken.run_values = mock.Mock(side_effect=PermissionError("no"))
        self.assertEqual(self.state(broken), ("unreadable", []))
        with self.assertRaises(signin.Refused):
            signin.turn_off(broken, self.launch)

    def test_turn_on_writes_one_value_and_never_a_duplicate(self):
        """One value of this tool's name; nothing beside another entry; asking twice writes once."""
        startup = FakeStartup()
        self.assertEqual(signin.turn_on(startup, self.launch)["state"], "on")
        signin.turn_on(startup, self.launch)
        self.assertEqual(startup.writes, [("set", signin.OUR_NAME, self.launch.line())])
        other = FakeStartup(files=["Ollama.lnk"])
        untouched = self.make(folder=self.folder.parent / "none")
        with self.assertRaises(signin.Refused):
            signin.turn_on(other, untouched)
        self.assertEqual(other.writes, [])
        self.assertFalse(untouched.folder.exists())

    def test_turn_off_removes_only_ours(self):
        """Another entry and another file stay; with no entry of ours nothing is removed."""
        startup = FakeStartup(run={**self.ours(), "Ollama": "x\\ollama.exe"})
        (self.folder / "mine.txt").write_text("keep", encoding="utf-8")
        self.assertEqual(signin.turn_off(startup, self.launch)["state"], "other")
        self.assertEqual(startup.writes, [("delete", signin.OUR_NAME)])
        signin.turn_off(startup, self.launch)
        self.assertEqual(len(startup.writes), 1)
        self.assertIn("Ollama", startup.run[signin.USER])
        self.assertEqual([f.name for f in self.folder.iterdir()], ["mine.txt"])


class LaunchTests(Temp):
    """What the entry runs: start unless answering, wait a bounded time, record."""

    def setUp(self):
        super().setUp()
        self.launch.install()
        self.now = 0.0

    def run_launch(self, answers, popen=None):
        """One launch with scripted answers and a fake clock; returns the result, the record and the starter."""
        popen = popen or mock.Mock()
        replies = iter(answers)
        result = signin_launch.launch(self.folder, ask=lambda _port: next(replies, False), popen=popen,
                                      sleep=lambda s: setattr(self, "now", self.now + s), clock=lambda: self.now)
        return result, signin.last_start(self.folder), popen

    def test_starts_the_command_and_records_the_answer(self):
        result, record, popen = self.run_launch([False, False, True])
        self.assertEqual((result, record["result"], record["already"]), ("answered", "answered", False))
        self.assertEqual(popen.call_args.args[0], ARGV)

    def test_a_server_already_answering_is_not_started_again(self):
        _result, record, popen = self.run_launch([True])
        self.assertTrue(record["already"])
        popen.assert_not_called()

    def test_the_wait_is_bounded(self):
        result, record, _popen = self.run_launch([])
        self.assertEqual((result, record["wait_s"]), ("no_answer", signin_launch.WAIT_S))
        self.assertLessEqual(self.now, signin_launch.WAIT_S + signin_launch.POLL_S)

    def test_a_program_that_cannot_start_or_a_broken_configuration_is_recorded(self):
        result, record, _popen = self.run_launch([], mock.Mock(side_effect=OSError("gone")))
        self.assertEqual((result, record["detail"]), ("start_failed", "gone"))
        (self.folder / signin_launch.CONFIG_NAME).write_text("{", encoding="utf-8")
        self.assertEqual(self.run_launch([])[0], "start_failed")

    def test_the_record_as_read(self):
        """Never run, unfinished after the wait, and a damaged record."""
        self.assertIsNone(signin.last_start(self.folder))
        began = datetime(2026, 12, 3, 8, 0, tzinfo=timezone.utc)
        signin_launch.write_record(self.folder, "checking", began.isoformat())
        self.assertEqual(signin.last_start(self.folder, began + timedelta(seconds=30))["result"], "checking")
        self.assertEqual(signin.last_start(self.folder, began + timedelta(hours=1))["result"], "unfinished")
        (self.folder / signin_launch.LAST_NAME).write_text('{"time": 4}', encoding="utf-8")
        self.assertEqual(signin.last_start(self.folder)["result"], "damaged")
        # A new entry starts with no record.
        self.launch.install()
        self.assertIsNone(signin.last_start(self.folder))

    def test_only_an_answer_shaped_like_ollamas_counts(self):
        """Another program on the port, or nothing there, is no answer."""
        def opener(body):
            return lambda *_a, **_k: io.BytesIO(body)

        self.assertTrue(signin_launch.answers(1, opener(b'{"version": "1"}')))
        self.assertFalse(signin_launch.answers(1, opener(b"<html>")))
        self.assertFalse(signin_launch.answers(1, opener(b"{}")))
        self.assertFalse(signin_launch.answers(1, mock.Mock(side_effect=ConnectionRefusedError())))

    def test_the_started_program_gets_a_hidden_console_of_its_own_group(self):
        """Not "detached": a program without any console makes its console helpers open visible ones."""
        self.assertEqual((signin_launch.NEW_PROCESS_GROUP, signin_launch.NO_WINDOW),
                         (detach.NEW_PROCESS_GROUP, detach.NO_WINDOW))


TASKS_XML = r"""
<Tasks>
<!-- \Ollama at logon -->
<Task><Triggers><LogonTrigger /></Triggers><Settings><Enabled>true</Enabled></Settings>
<Actions><Exec><Command>"C:\o\ollama.exe"</Command><Arguments>serve &amp; wait</Arguments></Exec></Actions></Task>
<!-- \Vendor\AtBoot -->
<Task><Triggers><BootTrigger><Delay>PT1M</Delay></BootTrigger></Triggers><Settings />
<Actions><Exec><Command>b.exe</Command></Exec></Actions></Task>
<!-- \Disabled -->
<Task><Triggers><LogonTrigger /></Triggers><Settings><Enabled>false</Enabled></Settings></Task>
<!-- \TriggerOff -->
<Task><Triggers><LogonTrigger><Enabled>false</Enabled></LogonTrigger></Triggers><Settings></Settings></Task>
<!-- \Timed -->
<Task><Triggers><TimeTrigger></TimeTrigger></Triggers><Settings></Settings></Task>
</Tasks>
"""


class TaskListTests(unittest.TestCase):
    """The task listing, read with a fake query."""

    def test_only_tasks_that_run_at_sign_in_or_boot(self):
        self.assertEqual(signin.parse_tasks(TASKS_XML),
                         [("Ollama at logon", '"C:\\o\\ollama.exe" serve & wait'), ("Vendor\\AtBoot", "b.exe")])

    def test_the_query_only_reads_and_failures_are_errors(self):
        run = mock.Mock(return_value=subprocess.CompletedProcess([], 0, TASKS_XML, ""))
        startup = signin.WindowsStartup(FakeRegistry(), {"SystemRoot": "C:\\Windows"}, run)
        self.assertEqual(len(startup.tasks()), 2)
        argv = run.call_args.args[0]
        self.assertTrue(argv[0].endswith("schtasks.exe"))
        self.assertEqual(argv[1:], ["/query", "/xml", "ONE"])
        for failing in (mock.Mock(return_value=subprocess.CompletedProcess([], 1, "", "denied")),
                        mock.Mock(side_effect=subprocess.TimeoutExpired("schtasks", 1)),
                        mock.Mock(return_value=subprocess.CompletedProcess([], 0, "words", ""))):
            with self.assertRaises(OSError):
                signin.WindowsStartup(FakeRegistry(), {}, failing).tasks()


class FakeKey:
    """An open fake registry key."""

    def __init__(self, values, children=()):
        self.values = values
        self.children = list(children)

    def __enter__(self):
        return self

    def __exit__(self, *_):
        return False


class FakeRegistry:
    """The parts of ``winreg`` the switch uses, over dictionaries."""

    HKEY_CURRENT_USER, HKEY_LOCAL_MACHINE, KEY_SET_VALUE, REG_SZ = "HKCU", "HKLM", 2, 1

    def __init__(self):
        self.keys: dict[tuple[str, str], dict] = {}
        self.denied: set[str] = set()

    def OpenKey(self, hive, path, _reserved=0, _access=0):
        if path in self.denied:
            raise PermissionError(path)
        below = sorted({p[len(path) + 1:].split("\\")[0] for h, p in self.keys
                        if h == hive and p.startswith(path + "\\")})
        if (hive, path) not in self.keys and not below:
            raise FileNotFoundError(path)
        return FakeKey(self.keys.get((hive, path), {}), below)

    def CreateKey(self, hive, path):
        return FakeKey(self.keys.setdefault((hive, path), {}))

    def QueryInfoKey(self, key):
        return (len(key.children), len(key.values), 0)

    def EnumKey(self, key, index):
        return key.children[index]

    def EnumValue(self, key, index):
        name = list(key.values)[index]
        return name, key.values[name], 1

    def SetValueEx(self, key, name, _reserved, _kind, data):
        key.values[name] = data

    def DeleteValue(self, key, name):
        del key.values[name]


class WindowsStartupTests(Temp):
    """The real reader over a fake registry, a fake task listing and temp folders."""

    def test_reads_folders_and_turned_off_entries_and_writes_per_user(self):
        """The Startup shortcut is found, an odd first byte means off, and writes stay under the user."""
        registry = FakeRegistry()
        registry.keys[("HKLM", signin.WindowsStartup._SERVICES + "\\Spooler")] = {"Start": 2, "ImagePath": "spoolsv.exe"}
        no_tasks = mock.Mock(return_value=subprocess.CompletedProcess([], 0, "<Tasks></Tasks>", ""))
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp) / signin.WindowsStartup._FOLDER
            folder.mkdir(parents=True)
            (folder / "Ollama.lnk").write_bytes(b"")
            startup = signin.WindowsStartup(registry, {"APPDATA": tmp}, no_tasks)
            self.assertEqual(signin.read_state(startup, self.launch)["state"], "other")
            registry.keys[("HKCU", signin.WindowsStartup._APPROVED + "\\StartupFolder")] = {"Ollama.lnk": b"\x03\x00"}
            self.assertEqual(signin.read_state(startup, self.launch)["state"], "other_disabled")
            (folder / "Ollama.lnk").unlink()
            machine = {k: dict(v) for k, v in registry.keys.items() if k[0] == "HKLM"}
            signin.turn_on(startup, self.launch)
            self.assertEqual(registry.keys[("HKCU", signin.WindowsStartup._RUN)], {signin.OUR_NAME: self.launch.line()})
            self.assertEqual({k: v for k, v in registry.keys.items() if k[0] == "HKLM"}, machine)
            self.assertEqual(signin.turn_off(startup, self.launch)["state"], "off")

    def test_services_that_start_with_windows(self):
        """Automatic ones, with the program a wrapper runs; manual ones and unrelated denials are left out."""
        registry = FakeRegistry()
        root = signin.WindowsStartup._SERVICES
        registry.keys[("HKLM", root + "\\LLM")] = {"Start": 2, "ImagePath": "nssm.exe"}
        registry.keys[("HKLM", root + "\\LLM\\Parameters")] = {"Application": "C:\\o\\ollama.exe"}
        registry.keys[("HKLM", root + "\\Manual")] = {"Start": 3, "ImagePath": "ollama.exe"}
        registry.keys[("HKLM", root + "\\Secret")] = {"Start": 2}
        registry.denied.add(root + "\\Secret")
        startup = signin.WindowsStartup(registry, {})
        rows = startup.services()
        self.assertEqual([name for name, _command in rows], ["LLM"])
        self.assertIn("ollama.exe", rows[0][1])
        registry.keys[("HKLM", root + "\\OllamaService")] = {"Start": 2}
        registry.denied.add(root + "\\OllamaService")
        with self.assertRaises(OSError):
            startup.services()

    def test_only_windows_is_supported(self):
        """Elsewhere there are no entries to read."""
        self.assertIsNone(signin.live("linux"))
        self.assertIsNone(signin.live("macos"))


class CliTests(unittest.TestCase):
    """``engines ollama-signin``."""

    def setUp(self):
        configure(locale="en")
        self._tmp = tempfile.TemporaryDirectory()
        self.startup = FakeStartup()
        self.patches = [mock.patch.object(engines_cli, "_signin_entries", lambda _plat: self.startup),
                        mock.patch.object(engines_cli, "_platform", lambda: "windows"),
                        mock.patch.object(engines_cli, "_signin_argv", lambda: ARGV),
                        mock.patch.object(engines_cli, "_signin_python", lambda: PYTHONW)]
        for p in self.patches:
            p.start()

    def tearDown(self):
        for p in self.patches:
            p.stop()
        self._tmp.cleanup()

    def cli(self, *args):
        return wp.run_cli(engines_cli, ["--settings-dir", self._tmp.name, "ollama-signin", *args, "--format", "json"])

    def test_on_needs_the_go_ahead_and_off_does_not(self):
        """A refused go-ahead writes nothing; with it one value is written; off removes it."""
        with mock.patch.object(engines_cli.GoAhead, "owner_run", mock.Mock(side_effect=NoGoAhead("no"))):
            code, _out, _err = self.cli("on")
        self.assertNotEqual(code, 0)
        self.assertEqual(self.startup.writes, [])
        with mock.patch.object(engines_cli.GoAhead, "owner_run", lambda: object()):
            code, out, err = self.cli("on")
        self.assertEqual(code, 0, err)
        self.assertEqual(json.loads(out)["state"], "on")
        self.assertEqual(json.loads(out)["summary"], "Sign-in entry added.")
        code, out, _err = self.cli("off")
        self.assertEqual((code, json.loads(out)["state"]), (0, "off"))

    def test_status_says_how_the_last_sign_in_start_went(self):
        """Never run, then the launcher's record, in the console and as data; the time is on a 12-hour clock."""
        with mock.patch.object(engines_cli.GoAhead, "owner_run", lambda: object()):
            self.assertEqual(self.cli("on")[0], 0)
        plain = ["--settings-dir", self._tmp.name, "ollama-signin", "status"]
        _code, out, _err = wp.run_cli(engines_cli, plain)
        self.assertIn("Last sign-in start: not run yet.", out)
        folder = Path(self._tmp.name).resolve() / signin.FOLDER_NAME
        signin_launch.write_record(folder, "no_answer", "2026-12-03T15:05:00+00:00")
        _code, out, _err = wp.run_cli(engines_cli, plain)
        self.assertRegex(out, r"Last sign-in start \(\w{3} \d, 2026 \d{1,2}:05 [AP]M\): Ollama did not answer within 120 seconds")
        self.assertIn("translate.py engines ollama start", out)
        _code, out, _err = self.cli("status")
        self.assertEqual(json.loads(out)["last"]["result"], "no_answer")

    def test_a_refused_change_says_nothing_changed(self):
        """Another entry: the page is told nothing changed, the log gets the reason."""
        self.startup.files = ["Ollama.lnk"]
        with mock.patch.object(engines_cli.GoAhead, "owner_run", lambda: object()):
            code, out, err = self.cli("on")
        self.assertNotEqual(code, 0)
        self.assertIn("Nothing was changed", json.loads(out.splitlines()[-1])["summary"])
        self.assertIn("Something else already starts Ollama", err)
        self.assertEqual(self.startup.writes, [])


class DetachTests(unittest.TestCase):
    """The started server is not a child of the run that Stop ends."""

    def test_windows_goes_through_go_betweens_and_needs_their_word(self):
        """The run only starts the first go-between; only the second one's marker counts as started."""
        seen = {}

        def run(argv, **kw):
            seen.update(argv=argv, **kw)
            return subprocess.CompletedProcess(argv, 0, "", detach.STARTED + "\n")

        popen = mock.Mock()
        detach.start(["ollama", "serve"], {"A": "1"}, os_name="nt", run=run, popen=popen)
        popen.assert_not_called()
        self.assertEqual(seen["argv"][1], "-I")
        self.assertEqual(Path(seen["argv"][2]).name, "detach.py")
        self.assertEqual(json.loads(seen["input"]), ["ollama", "serve"])
        self.assertEqual(seen["env"], {"A": "1"})
        self.assertEqual(seen["creationflags"], detach.GO_BETWEEN_FLAGS)

    def test_the_first_go_between_starts_no_program(self):
        """It hands the command to the second one and returns."""
        popen = mock.Mock()
        self.assertEqual(detach.main([], io.StringIO('["ollama", "serve"]'), popen), 0)
        argv = popen.call_args.args[0]
        self.assertEqual(argv[3:], [detach.AFTER, str(os.getpid())])
        popen.return_value.stdin.write.assert_called_once_with('["ollama", "serve"]')
        popen.return_value.stdin.close.assert_called_once_with()
        popen.return_value.wait.assert_not_called()

    def test_the_second_starts_the_program_only_once_the_first_is_gone(self):
        """Waited for first; then started with no console, its own group and no inherited handles."""
        order = []
        popen = mock.Mock(side_effect=lambda *_a, **_k: order.append("start"))
        wait = mock.Mock(side_effect=lambda pid: order.append(f"wait {pid}") or True)
        with mock.patch.object(sys, "stderr", io.StringIO()) as err:
            self.assertEqual(detach.main([detach.AFTER, "41"], io.StringIO('["ollama", "serve"]'), popen, wait), 0)
        self.assertEqual(order, ["wait 41", "start"])
        self.assertIn(detach.STARTED, err.getvalue())
        args, kw = popen.call_args
        self.assertEqual(args[0], ["ollama", "serve"])
        self.assertEqual(kw["creationflags"], detach.DETACHED_PROCESS | detach.NEW_PROCESS_GROUP | detach.NO_WINDOW)
        self.assertTrue(kw["close_fds"])
        # A first go-between that stays means nothing is started.
        never = mock.Mock()
        with mock.patch.object(sys, "stderr", io.StringIO()):
            self.assertEqual(detach.main([detach.AFTER, "41"], io.StringIO('["x"]'), never, lambda _pid: False), 1)
        never.assert_not_called()

    def test_a_program_that_cannot_start_raises_with_its_reason(self):
        """The last line of the error pipe becomes the error; silence and a hung start are errors too."""
        for done, words in ((subprocess.CompletedProcess([], 0, "", "not found\n"), "not found"),
                            (subprocess.CompletedProcess([], 0, "", ""), "not started")):
            with self.assertRaisesRegex(OSError, words):
                detach.start(["x"], None, os_name="nt", run=mock.Mock(return_value=done))
        hung = mock.Mock(side_effect=subprocess.TimeoutExpired("x", 1))
        with self.assertRaises(OSError):
            detach.start(["x"], None, os_name="nt", run=hung)
        with mock.patch.object(sys, "stderr", io.StringIO()):
            self.assertEqual(detach.main([], io.StringIO('["x"]'), mock.Mock(side_effect=OSError("gone"))), 1)

    def test_server_output_goes_to_a_dated_log(self):
        """The server log has the layout header; the second go-between appends the program's output to it."""
        log = detach.server_log(["ollama", "serve"])
        self.assertIsNotNone(log)
        self.assertRegex(Path(log).name, r"^\d{8}_\d{6}_ollama_serve(_\d+)?\.log$")
        # Windows: the path rides with the command to the second go-between.
        seen = {}

        def run(argv, **kw):
            seen.update(kw)
            return subprocess.CompletedProcess(argv, 0, "", detach.STARTED + "\n")

        detach.start(["ollama", "serve"], None, os_name="nt", run=run, log=log)
        self.assertEqual(json.loads(seen["input"]), {"argv": ["ollama", "serve"], "log": log})
        # The second go-between hands the program an append handle to that file, merged stderr.
        popen = mock.Mock()
        with mock.patch.object(sys, "stderr", io.StringIO()):
            self.assertEqual(detach.main([detach.AFTER, "41"], io.StringIO(seen["input"]), popen,
                                         lambda _pid: True), 0)
        kw = popen.call_args.kwargs
        self.assertEqual(kw["stderr"], subprocess.STDOUT)
        self.assertEqual(Path(kw["stdout"].name), Path(log))
        self.assertTrue(kw["stdout"].closed)
        text = Path(log).read_text(encoding="utf-8")
        self.assertIn("what: Ollama server", text)
        self.assertNotIn("--- end ---", text)

    def test_elsewhere_a_new_session(self):
        """POSIX: started directly in its own session."""
        popen = mock.Mock()
        detach.start(["ollama", "serve"], None, os_name="posix", popen=popen)
        self.assertTrue(popen.call_args.kwargs["start_new_session"])


if __name__ == "__main__":
    unittest.main()
