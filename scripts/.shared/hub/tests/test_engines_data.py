"""Ollama's logs and downloads: sizes and cleanup (``hub.engines.data_clean``), move, undo and recovery
(``hub.engines.data_move``), and ``engines ollama-data`` / ``ollama-data-move``.

Every test works in a temp folder with a fake ``Machine``: no program is ended or started, Ollama is never asked
anything and the real ``%LOCALAPPDATA%\\Ollama`` is never read or written (the command tests replace its seam).
Junctions are real, made only inside the temp folder.
"""
from __future__ import annotations

import json
import os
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
from hub.cli import _engines_data  # noqa: E402
from hub.cli import engines as engines_cli  # noqa: E402
from hub.engines import data_clean as dc  # noqa: E402
from hub.engines import data_move as dm  # noqa: E402
from hub.l10n import configure  # noqa: E402

GB = 1_000_000_000

# What a fake Ollama folder holds: current and rotated logs, a downloaded installer, the database and strangers.
FILES = {
    "server.log": 50,
    "server-1.log": 300,
    "app.log": 20,
    "app-5.log": 10,
    "upgrade.log": 5,
    "db.sqlite": 40,
    "db.sqlite-wal": 7,
    "config.json": 3,
    "server-notes.log": 11,
    "updates_v2/abc123/OllamaSetup.exe": 900,
    "updates_v2/abc123/readme.txt": 4,
}


def make_folder(base: Path) -> Path:
    """An ``Ollama`` data folder with ``FILES`` of those sizes."""
    folder = base / "Local" / "Ollama"
    for rel, size in FILES.items():
        path = folder / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b"x" * size)
    return folder


def junction(target: Path, link: Path) -> None:
    """A real junction on Windows, a directory symlink elsewhere."""
    if sys.platform == "win32":
        dm.make_junction(target, link)
    else:
        os.symlink(target, link, target_is_directory=True)


class Fake:
    """A ``Machine`` over fakes: programs are a list, the server answers while it is "running"."""

    def __init__(self, *, starts=True, job=False, loaded=(), free=100 * GB, ntfs=True, locked=(), quits=True,
                 junction_fails=False) -> None:
        """Choose what each fake answers; *starts* False means Ollama never answers after a start."""
        self.running, self.starts, self.job, self.quits = True, starts, job, quits
        self.loaded, self.free, self.ntfs = list(loaded), free, ntfs
        self.locked_names, self.junction_fails = set(locked), junction_fails
        self.t = 0.0
        self.calls: list[str] = []

    def list_processes(self):
        """The tray app and the server while running."""
        return [(1, "ollama app.exe"), (2, "ollama.exe")] if self.running else []

    def terminate(self, pid):
        """End one; both are gone after either (enough for the quit's wait)."""
        self.calls.append(f"terminate {pid}")
        if not self.quits:
            raise OSError("access denied")
        self.running = False

    def start(self):
        """Start Ollama (or not, when this fake never answers)."""
        self.calls.append("start")
        self.running = bool(self.starts)

    def sleep(self, s):
        """Waiting moves the fake clock only."""
        self.t += s

    def make(self, target, link):
        """The junction step, failing when asked to."""
        if self.junction_fails:
            self.junction_fails = False
            raise OSError("junction refused")
        junction(target, link)

    def machine(self) -> dm.Machine:
        """The ``Machine`` over this fake."""
        return dm.Machine(controller=self, start=self.start, server_up=lambda: self.running,
                          job_running=lambda: self.job, loaded_names=lambda: list(self.loaded),
                          free_bytes=lambda _p: self.free, local_ntfs=lambda _p: self.ntfs, make_junction=self.make,
                          locked=lambda p: Path(p).name in self.locked_names, sleep=self.sleep, clock=lambda: self.t)


def quiet(*_args):
    """A progress report nobody reads."""


class Base(unittest.TestCase):
    """A temp folder with an Ollama data folder, a destination and the tool's state folder."""

    def setUp(self) -> None:
        """Fresh folders; links are removed first at the end so the cleanup never follows one."""
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name).resolve()
        self.source = make_folder(self.base)
        self.target = self.base / "Other" / "OllamaData"
        self.state = self.base / "state"
        self.addCleanup(self._unlink_links)

    def _unlink_links(self) -> None:
        """Remove the junction before the temp folder is deleted."""
        if dm.is_link(self.source):
            dm.remove_link(self.source)

    def plan(self, fake: Fake, target: Path | None = None) -> dm.Plan:
        """The move's checks with nothing protected and no project."""
        return dm.plan(self.source, str(target or self.target), machine=fake.machine(), is_protected=lambda _p: False,
                       in_project=lambda _p: False, windows=True)

    def move(self, fake: Fake | None = None) -> dict:
        """A whole move."""
        fake = fake or Fake()
        return dm.run_move(fake.machine(), self.plan(fake), self.state, quiet)

    def snapshot(self, folder: Path) -> dict:
        """{relative path: size} of a folder."""
        return dm.manifest(folder)[0]


class ScanTests(Base):
    """Sizes."""

    def test_sizes_by_kind(self):
        """Logs, downloads and total are summed; the database and strangers count in the total only."""
        found = dc.scan(self.source, lambda _p: False)
        self.assertEqual(found["total_bytes"], sum(FILES.values()))
        self.assertEqual(found["logs_bytes"], 50 + 300 + 20 + 10 + 5)
        self.assertEqual(found["downloads_bytes"], 904)
        self.assertEqual(found["cleanable_bytes"], 50 + 300 + 20 + 10 + 5 + 900)
        listed = {r["rel"] for r in found["files"]}
        self.assertNotIn("db.sqlite", listed)
        self.assertIn("updates_v2/abc123/OllamaSetup.exe", listed)

    def test_sizes_through_a_junction(self):
        """After a move the same folder path gives the same sizes."""
        before = dc.scan(self.source, lambda _p: False)
        self.move()
        after = dc.scan(self.source, lambda _p: False)
        self.assertEqual(after["total_bytes"], before["total_bytes"])
        self.assertTrue(all(r["path"].startswith(str(self.source)) for r in after["files"]))

    def test_link_inside_is_not_followed(self):
        """A junction inside the folder adds nothing to the size."""
        outside = self.base / "outside"
        outside.mkdir()
        (outside / "big.bin").write_bytes(b"x" * 5000)
        junction(outside, self.source / "linked")
        self.assertEqual(dc.scan(self.source, lambda _p: False)["total_bytes"], sum(FILES.values()))
        dm.remove_link(self.source / "linked")

    def test_large_log_in_use_is_named(self):
        """A held current log at the threshold is listed for Clear Current Log."""
        with mock.patch.object(dc, "LARGE_LOG_BYTES", 40):
            found = dc.scan(self.source, lambda p: p.name == "server.log")
        self.assertEqual([r["rel"] for r in found["large_in_use"]], ["server.log"])

    def test_missing_folder(self):
        """No folder: nothing exists and nothing failed."""
        found = dc.scan(self.base / "none", lambda _p: False)
        self.assertFalse(found["exists"])
        self.assertIsNone(found["error"])


class CleanTests(Base):
    """The cleanup."""

    def test_deletes_only_recognized_files(self):
        """Rotated logs, unheld current logs and the installer go; everything else stays."""
        result = dc.clean(self.source, lambda _p: False)
        left = set(self.snapshot(self.source))
        self.assertEqual(left, {"db.sqlite", "db.sqlite-wal", "config.json", "server-notes.log",
                                "updates_v2/abc123/readme.txt"})
        self.assertEqual(result["freed_bytes"], 50 + 300 + 20 + 10 + 5 + 900)

    def test_held_log_is_kept_and_reported(self):
        """A file in use stays and is reported with its size."""
        result = dc.clean(self.source, lambda p: p.name == "server.log")
        self.assertTrue((self.source / "server.log").is_file())
        self.assertEqual([(r["rel"], r["bytes"]) for r in result["in_use"]], [("server.log", 50)])

    def test_emptied_download_folder_is_removed(self):
        """An installer's own folder goes once empty; updates_v2 stays."""
        (self.source / "updates_v2" / "abc123" / "readme.txt").unlink()
        dc.clean(self.source, lambda _p: False)
        self.assertFalse((self.source / "updates_v2" / "abc123").exists())
        self.assertTrue((self.source / "updates_v2").is_dir())

    def test_restart_closes_cleans_and_starts(self):
        """With a restart the current log is free once Ollama is closed."""
        fake = Fake()
        machine = fake.machine()
        machine.locked = lambda p: fake.running and p.name == "server.log"
        result = dc.clean_with_restart(machine, self.source)
        self.assertFalse((self.source / "server.log").exists())
        self.assertTrue(result["restarted"])
        self.assertEqual(fake.calls[-1], "start")

    def test_restart_refused_while_translating(self):
        """A running translation: nothing is closed or deleted."""
        fake = Fake(job=True)
        with self.assertRaises(dm.Refused) as caught:
            dc.clean_with_restart(fake.machine(), self.source)
        self.assertEqual(caught.exception.code, "job_running")
        self.assertEqual(fake.calls, [])
        self.assertEqual(self.snapshot(self.source), FILES)


class PlanTests(Base):
    """Refusals, none of which change anything."""

    def refused(self, code: str, fake: Fake | None = None, target: Path | None = None) -> None:
        """The plan refuses with *code* and the folder is untouched."""
        with self.assertRaises(dm.Refused) as caught:
            self.plan(fake or Fake(), target)
        self.assertEqual(caught.exception.code, code)
        self.assertEqual(self.snapshot(self.source), FILES)

    def test_destination_rules(self):
        """Inside the source, not empty, not NTFS and too small are each refused."""
        self.refused("target_inside_old", target=self.source / "sub")
        full = self.base / "full"
        full.mkdir()
        (full / "x").write_bytes(b"1")
        self.refused("target_not_empty", target=full)
        self.refused("target_not_local_ntfs", Fake(ntfs=False))
        self.refused("target_low_space", Fake(free=10))

    def test_busy(self):
        """A translation or a loaded model refuses."""
        self.refused("job_running", Fake(job=True))
        self.refused("model_loaded", Fake(loaded=["qwen3:8b"]))

    def test_already_moved(self):
        """A source that is a junction is refused and names where it points."""
        self.move()
        with self.assertRaises(dm.Refused) as caught:
            self.plan(Fake(), self.base / "third")
        self.assertEqual(caught.exception.code, "source_linked")
        self.assertEqual(Path(caught.exception.detail), self.target)


class MoveTests(Base):
    """Move, rollback, undo and recovery."""

    def assert_original(self) -> None:
        """The folder is a real folder with every file, and nothing is left of the run."""
        self.assertFalse(dm.is_link(self.source))
        self.assertEqual(self.snapshot(self.source), FILES)
        self.assertIsNone(dm.load_journal(self.state))

    def test_move(self):
        """The files are at the destination, the old path is a junction and the backup is whole."""
        fake = Fake()
        result = self.move(fake)
        self.assertTrue(dm.is_link(self.source))
        self.assertEqual(dm.link_target(self.source), self.target)
        self.assertEqual(self.snapshot(self.target), FILES)
        self.assertEqual(self.snapshot(Path(result["backup"])), FILES)
        self.assertEqual(dm.copies(self.state), [result["backup"]])
        self.assertIsNone(dm.load_journal(self.state))
        self.assertTrue(fake.running)

    def test_start_failure_rolls_back(self):
        """Ollama never answers: the original is back and the partial copy is gone."""
        fake = Fake()
        the_plan = self.plan(fake)
        answers = iter([False])
        machine = fake.machine()
        # Silent for the whole first wait, answering after the rollback's start.
        starts: list[int] = []
        machine.start = lambda: (starts.append(1), fake.start())
        machine.server_up = lambda: len(starts) > 1 or next(answers, False)
        with self.assertRaises(dm.Failed) as caught:
            dm.run_move(machine, the_plan, self.state, quiet)
        self.assertEqual((caught.exception.code, caught.exception.recovered), ("start", True))
        self.assert_original()
        self.assertFalse(self.target.exists())

    def test_junction_failure_rolls_back(self):
        """The junction cannot be made: the backup is renamed back."""
        fake = Fake(junction_fails=True)
        with self.assertRaises(dm.Failed) as caught:
            self.move(fake)
        self.assertEqual((caught.exception.code, caught.exception.recovered), ("link", True))
        self.assert_original()

    def test_short_copy_rolls_back(self):
        """A copy that does not match is never swapped in."""
        real = dm.copy_tree

        def short(source, target, on_bytes):
            """Copy, then lose one file."""
            real(source, target, on_bytes)
            # copy_tree calls itself for subfolders: only the top folder holds the database.
            if target == self.target:
                (target / "db.sqlite").unlink()

        with mock.patch.object(dm, "copy_tree", short), self.assertRaises(dm.Failed) as caught:
            self.move()
        self.assertEqual(caught.exception.code, "verify")
        self.assert_original()

    def test_quit_failure_changes_nothing(self):
        """Ollama cannot be closed: no file is copied and no journal stays."""
        fake = Fake(quits=False)
        with self.assertRaises(dm.Failed) as caught:
            self.move(fake)
        self.assertEqual(caught.exception.code, "quit")
        self.assert_original()
        self.assertFalse(self.target.exists())

    def test_interrupted_move_is_recovered(self):
        """A run killed during the swap leaves a journal; recover puts the original back."""

        def killed(_target, _link):
            """The process ends here."""
            raise KeyboardInterrupt

        fake = Fake()
        machine = fake.machine()
        machine.make_junction = killed
        with self.assertRaises(KeyboardInterrupt):
            dm.run_move(machine, self.plan(fake), self.state, quiet)
        self.assertIsNotNone(dm.load_journal(self.state))
        self.assertEqual(dm.recover(fake.machine(), self.state)["recovered"], "move_rolled_back")
        self.assert_original()

    def test_undo_brings_back_newer_files(self):
        """Undo copies back what is at the destination, including what was written after the move."""
        self.move()
        (self.source / "server.log").write_bytes(b"y" * 80)
        fake = Fake()
        the_plan = dm.plan_undo(self.source, self.state, machine=fake.machine(), windows=True)
        result = dm.run_undo(fake.machine(), the_plan, self.state, quiet)
        self.assertFalse(dm.is_link(self.source))
        self.assertEqual(self.snapshot(self.source), {**FILES, "server.log": 80})
        # The far copy stays until the person deletes it.
        self.assertEqual(result["left"], str(self.target))
        self.assertIn(str(self.target), dm.copies(self.state))

    def test_undo_start_failure_keeps_the_junction(self):
        """Undo that cannot start Ollama puts the junction back and leaves the far files alone."""
        self.move()
        fake = Fake()
        the_plan = dm.plan_undo(self.source, self.state, machine=fake.machine(), windows=True)
        machine = fake.machine()
        starts: list[int] = []
        machine.start = lambda: starts.append(1)
        machine.server_up = lambda: len(starts) > 1
        with self.assertRaises(dm.Failed) as caught:
            dm.run_undo(machine, the_plan, self.state, quiet)
        self.assertTrue(caught.exception.recovered)
        self.assertTrue(dm.is_link(self.source))
        self.assertEqual(self.snapshot(self.target), FILES)
        self.assertFalse(self.source.with_name("Ollama" + dm.RESTORE_MARK).exists())

    def test_interrupted_undo_is_recovered_both_ways(self):
        """A killed undo is finished when the swap happened and rolled back (junction kept) when it had not."""
        self.move()
        staging = self.source.with_name("Ollama" + dm.RESTORE_MARK)
        # Killed while copying back: the junction still stands, so recover removes the half copy and keeps it.
        fake = Fake()
        the_plan = dm.plan_undo(self.source, self.state, machine=fake.machine(), windows=True)

        def killed_copy(source, target, on_bytes):
            """The process ends after the copy was written, before it was verified."""
            dm.shutil.copytree(source, target)
            raise KeyboardInterrupt

        with mock.patch.object(dm, "copy_tree", killed_copy), self.assertRaises(KeyboardInterrupt):
            dm.run_undo(fake.machine(), the_plan, self.state, quiet)
        self.assertEqual(dm.load_journal(self.state)["op"], dm.OP_UNDO)
        self.assertEqual(dm.recover(Fake().machine(), self.state)["recovered"], "undo_rolled_back")
        self.assertTrue(dm.is_link(self.source))
        self.assertFalse(staging.exists())
        self.assertEqual(self.snapshot(self.target), FILES)
        self.assertIsNone(dm.load_journal(self.state))
        # Killed after the swap (at the start): the restored folder is kept and recover only starts Ollama.
        fake = Fake()
        the_plan = dm.plan_undo(self.source, self.state, machine=fake.machine(), windows=True)
        machine = fake.machine()

        def killed_start():
            """The process ends when Ollama is started."""
            raise KeyboardInterrupt

        machine.start = killed_start
        with self.assertRaises(KeyboardInterrupt):
            dm.run_undo(machine, the_plan, self.state, quiet)
        self.assertEqual(dm.recover(Fake().machine(), self.state)["recovered"], "undo_finished")
        self.assertFalse(dm.is_link(self.source))
        self.assertEqual(self.snapshot(self.source), FILES)
        self.assertIsNone(dm.load_journal(self.state))

    def test_undo_with_the_destination_gone_uses_the_backup(self):
        """The far folder was deleted: the backup becomes the folder again."""
        self.move()
        dm.remove_tree(self.target)
        fake = Fake()
        the_plan = dm.plan_undo(self.source, self.state, machine=fake.machine(), windows=True)
        self.assertTrue(the_plan.from_backup)
        dm.run_undo(fake.machine(), the_plan, self.state, quiet)
        self.assertEqual(self.snapshot(self.source), FILES)
        self.assertEqual(dm.copies(self.state), [])

    def test_delete_copy(self):
        """The backup can be deleted; the folder in use and unrecorded folders cannot."""
        result = self.move()
        for path, code in ((str(self.base), "not_a_copy"), (str(self.target), "not_a_copy")):
            with self.assertRaises(dm.Refused) as caught:
                dm.delete_copy(self.source, path, self.state)
            self.assertEqual(caught.exception.code, code)
        done = dm.delete_copy(self.source, result["backup"], self.state)
        self.assertEqual(done["freed_bytes"], sum(FILES.values()))
        self.assertFalse(Path(result["backup"]).exists())
        self.assertEqual(self.snapshot(self.target), FILES)

    def test_remove_tree_never_follows_a_junction(self):
        """Deleting a folder that holds a junction removes the junction and keeps what it points to."""
        doomed = self.base / "doomed"
        doomed.mkdir()
        junction(self.source, doomed / "link")
        dm.remove_tree(doomed)
        self.assertFalse(doomed.exists())
        self.assertEqual(self.snapshot(self.source), FILES)


@unittest.skipUnless(sys.platform == "win32", "the lock probe reads Windows share modes")
class LockProbeTests(Base):
    """The live probe, on a file of the temp folder."""

    def test_an_open_file_is_locked_and_a_closed_one_is_not(self):
        """A writer that does not share deletion (as Ollama's logger) reads as locked."""
        log = self.source / "server.log"
        with log.open("ab"):
            self.assertTrue(dm.file_locked(log))
        self.assertFalse(dm.file_locked(log))


class ServerLogTests(Base):
    """Ollama's server logs leave the system drive: ``move_server_logs``, the restart, and the size line."""

    def setUp(self) -> None:
        """The tool's logs folder is a temp folder (never the real one)."""
        super().setUp()
        self.logs = self.base / "toollogs"
        patcher = mock.patch.dict(os.environ, {"SAROPA_TRANSLATE_LOG_DIR": str(self.logs)})
        patcher.start()
        self.addCleanup(patcher.stop)
        self.dest = dm.server_logs_dest()

    def test_moves_only_server_logs_and_is_idempotent(self):
        """server.log and server-N.log go; app, upgrade, db, notes and downloads stay; a second run does nothing."""
        out = dm.move_server_logs(self.source, self.dest, lambda _p: False)
        self.assertEqual(sorted(Path(r["path"]).name for r in out["moved"]), ["server-1.log", "server.log"])
        self.assertEqual(out["locked"] + out["failed"], [])
        self.assertEqual(self.snapshot(self.dest), {"server.log": 50, "server-1.log": 300})
        left = {k: v for k, v in FILES.items() if k not in ("server.log", "server-1.log")}
        self.assertEqual(self.snapshot(self.source), left)
        again = dm.move_server_logs(self.source, self.dest, lambda _p: False)
        self.assertEqual(again["moved"], [])
        self.assertEqual(self.snapshot(self.dest), {"server.log": 50, "server-1.log": 300})

    def test_a_held_log_is_skipped_and_reported(self):
        """The running Ollama's log stays where it is and is named, with the rest moved."""
        out = dm.move_server_logs(self.source, self.dest, lambda p: Path(p).name == "server.log")
        self.assertEqual([Path(r["path"]).name for r in out["locked"]], ["server.log"])
        self.assertEqual([Path(r["path"]).name for r in out["moved"]], ["server-1.log"])
        self.assertTrue((self.source / "server.log").is_file())

    def test_a_short_copy_keeps_the_source(self):
        """A copy that does not match in size never lets the original go."""
        real = dm.shutil.copystat

        def shorten(src, dst):
            """Truncate the copy as a full disk would."""
            real(src, dst)
            Path(dst).write_bytes(b"")

        with mock.patch.object(dm.shutil, "copystat", shorten):
            out = dm.move_server_logs(self.source, self.dest, lambda _p: False)
        self.assertEqual(len(out["failed"]), 2)
        self.assertEqual(self.snapshot(self.source), FILES)
        self.assertFalse(any(n.endswith(dm.LOG_PARTIAL) for n in self.snapshot(self.dest)))

    def test_same_name_at_the_destination_keeps_both(self):
        """A different file already there is never overwritten; an identical earlier copy only frees the source."""
        self.dest.mkdir(parents=True)
        (self.dest / "server-1.log").write_bytes(b"y" * 7)
        out = dm.move_server_logs(self.source, self.dest, lambda _p: False)
        self.assertEqual(len(out["moved"]), 2)
        names = self.snapshot(self.dest)
        self.assertEqual(names["server-1.log"], 7)
        self.assertEqual(sum(1 for n in names if n.startswith("server-1.") and n != "server-1.log"), 1)

    def test_a_junctioned_folder_is_left_alone(self):
        """After a whole-folder move the logs already live elsewhere: nothing is copied."""
        fake = Fake()
        dm.run_move(fake.machine(), self.plan(fake), self.state, quiet)
        out = dm.move_server_logs(self.source, self.dest, lambda _p: False)
        self.assertTrue(out["linked"])
        self.assertFalse(self.dest.exists())

    def test_restart_quits_moves_then_starts(self):
        """The held log is free once Ollama quits, so it moves; Ollama is started again."""
        fake = Fake()
        out = dm.restart_through_tool(fake.machine(), self.source, self.dest)
        self.assertEqual(fake.calls[-1], "start")
        self.assertTrue(out["started"])
        self.assertEqual(len(out["moved"]), 2)

    def test_restart_refused_while_a_model_is_loaded(self):
        """A loaded model means work: nothing is quit or moved."""
        fake = Fake(loaded=["m"])
        with self.assertRaises(dm.Refused):
            dm.restart_through_tool(fake.machine(), self.source, self.dest)
        self.assertEqual(fake.calls, [])
        self.assertEqual(self.snapshot(self.source), FILES)

    def test_size_line_reads_the_new_location(self):
        """The logs size counts the moved logs and the ones a start wrote to the tool's folder."""
        dm.move_server_logs(self.source, self.dest, lambda _p: False)
        day = self.logs / "2026-01-01"
        day.mkdir(parents=True)
        (day / "120000_ollama_serve.log").write_bytes(b"z" * 1000)
        with mock.patch.object(_engines_data, "data_source", lambda: self.source):
            seen = _engines_data.overview(self.base / "hub", True)
        self.assertEqual(seen["server_logs"]["tool_bytes"], 350 + 1000)
        # Ollama's folder still holds app 20 + app-5 10 + upgrade 5; the moved and written logs are added.
        self.assertEqual(seen["sizes"]["logs_bytes"], 35 + 1350)
        self.assertEqual(seen["server_logs"]["held"], [])


class CommandTests(Base):
    """The command line, with the folder and the machine replaced."""

    def setUp(self) -> None:
        """Point the command's seams at the temp folder and a fake machine."""
        super().setUp()
        configure("en")
        self.fake = Fake()
        self.hub = self.base / "hub"
        self.hub.mkdir()
        for patcher in (mock.patch.object(_engines_data, "data_source", lambda: self.source),
                        mock.patch.object(_engines_data, "machine", lambda _root, _which: self.fake.machine()),
                        mock.patch.object(engines_cli, "_platform", lambda: "windows"),
                        mock.patch.object(dm, "file_locked", lambda _p: False),
                        mock.patch.dict(os.environ, {"SAROPA_TRANSLATE_LOG_DIR": str(self.base / "log")})):
            patcher.start()
            self.addCleanup(patcher.stop)

    def run_cli(self, *args):
        """One ``engines`` run; its exit code and JSON document."""
        code, out, _err = wp.run_cli(engines_cli, ["--settings-dir", str(self.hub), *args, "--format", "json"])
        lines = out.strip()
        return code, json.loads(lines[lines.index("{"):]) if "{" in lines else None

    def test_sizes_and_clean(self):
        """No flag measures; --clean deletes and says how much was freed."""
        code, doc = self.run_cli("ollama-data")
        self.assertEqual((code, doc["state"], doc["total_bytes"]), (0, "sizes", sum(FILES.values())))
        code, doc = self.run_cli("ollama-data", "--clean", "--dry-run")
        self.assertEqual(doc["state"], "preview")
        self.assertEqual(self.snapshot(self.source), FILES)
        code, doc = self.run_cli("ollama-data", "--clean")
        self.assertEqual((code, doc["state"], doc["freed_bytes"]), (0, "cleaned", 1285))

    def test_move_logs_command(self):
        """--move-logs --dry-run lists, --move-logs moves with no go-ahead needed and says where."""
        os.environ.pop("SAROPA_TRANSLATE_OWNER_GO", None)
        with mock.patch.dict(os.environ, {"SAROPA_TRANSLATE_LOG_DIR": str(self.base / "tl")}):
            code, doc = self.run_cli("ollama-data", "--move-logs", "--dry-run")
            self.assertEqual((code, doc["state"], len(doc["files"])), (0, "preview", 2))
            self.assertEqual(self.snapshot(self.source), FILES)
            code, doc = self.run_cli("ollama-data", "--move-logs")
            self.assertEqual((code, doc["state"], doc["moved_bytes"]), (0, "logs_moved", 350))
            self.assertTrue((self.base / "tl" / dm.SERVER_LOGS_DIR / "server-1.log").is_file())

    def test_through_saropa_needs_the_go_ahead(self):
        """Closing Ollama needs the owner's go-ahead: without it nothing quits and nothing moves."""
        os.environ.pop("SAROPA_TRANSLATE_OWNER_GO", None)
        code, _doc = self.run_cli("ollama-data", "--through-saropa")
        self.assertEqual(code, 2)
        self.assertEqual(self.fake.calls, [])
        self.assertEqual(self.snapshot(self.source), FILES)

    def test_move_needs_the_go_ahead(self):
        """Without the owner's go-ahead nothing moves."""
        os.environ.pop("SAROPA_TRANSLATE_OWNER_GO", None)
        code, _doc = self.run_cli("ollama-data-move", "--to", str(self.target))
        self.assertEqual(code, 2)
        self.assertFalse(dm.is_link(self.source))
        self.assertEqual(self.fake.calls, [])

    def test_check_status_and_refusal(self):
        """--dry-run says ready, a refusal carries its code, and no flag reports the folder."""
        code, doc = self.run_cli("ollama-data-move", "--to", str(self.target), "--dry-run")
        self.assertEqual((code, doc["state"]), (0, "ready"))
        code, doc = self.run_cli("ollama-data-move", "--to", str(self.source / "in"), "--dry-run")
        self.assertEqual((code, doc["code"]), (2, "target_inside_old"))
        code, doc = self.run_cli("ollama-data-move")
        self.assertEqual((code, doc["state"], doc["linked_to"]), (0, "idle", None))


if __name__ == "__main__":
    unittest.main()
