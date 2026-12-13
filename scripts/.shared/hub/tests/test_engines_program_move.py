"""Moving the Ollama PROGRAM folder by reinstalling it (``hub.engines.program_move``, ``engines ollama-move``).

Every test uses temp folders and a fake ``Machine``: nothing is downloaded, no installer runs, no program is quit or
started, the registry is never read or written and Ollama is never asked anything. The installer is a fake that
writes the two program files into the new folder, the way the real one would.
"""
from __future__ import annotations

import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

# Cache isolation first (repo rule), then the hub test environment.
_SHARED = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(_SHARED / "i18n" / "tests"))
import _isolation  # noqa: E402,F401
import _hub_env  # noqa: E402,F401  (after _isolation)

sys.path.insert(0, str(_hub_env.fixture_dir("write")))
import write_project as wp  # noqa: E402
from hub.cli import engines as engines_cli  # noqa: E402
from hub.engines import program_move as pm  # noqa: E402
from hub.l10n import configure  # noqa: E402

GB = 1_000_000_000
SUBJECT = 'CN="Ollama Inc.", O="Ollama Inc.", L=Palo Alto, S=California, C=US'


def make_install(folder: Path) -> Path:
    """An Ollama program folder as the installer leaves it: both programs, lib, the icon and the uninstaller."""
    (folder / "lib" / "ollama").mkdir(parents=True)
    for name in ("ollama.exe", "ollama app.exe", "app.ico", "unins000.exe", "unins000.dat"):
        (folder / name).write_bytes(b"x")
    (folder / "lib" / "Ollama.lnk").write_bytes(b"new-link")
    return folder


class FakeMachine:
    """A ``Machine`` whose every call is recorded; the installer fake installs into the /DIR folder."""

    def __init__(self, *, signature=None, install_code=0, starts=("new", "old"), models=("qwen3:8b",),
                 models_after=None, loaded=(), job=False, free=100 * GB, path=("C:\\Other;D:\\Ollama", 2),
                 startup: Path | None = None, url="https://github.com/ollama/ollama/releases/download/v1/OllamaSetup.exe"):
        """Set what each fake answers; *starts* names which folders' tray app brings a server up."""
        self.calls: list[tuple] = []
        self.running = True
        self.from_folder: str | None = "old"
        self.sig = signature or {"status": "Valid", "subject": SUBJECT}
        self.install_code, self.starts, self.url = install_code, starts, url
        self.models_before, self.models_after = list(models), list(models_after if models_after is not None else models)
        self.loaded, self.job, self.free, self.path, self.startup = list(loaded), job, free, path, startup
        self.old: Path | None = None
        self.t = 0.0

    def machine(self) -> pm.Machine:
        """The ``Machine`` over these fakes."""
        return pm.Machine(fetch=self.fetch, signature=self.signature, processes=self.processes, terminate=self.terminate,
                          run_installer=self.run_installer, spawn=self.spawn, server_version=self.version,
                          model_names=self.models, loaded_names=lambda: list(self.loaded), running_paths=lambda: [],
                          read_user_path=lambda: self.path, write_user_path=self.write_path,
                          startup_link=lambda: self.startup, job_running=lambda: self.job,
                          free_bytes=lambda _p: self.free, sleep=self.sleep, clock=lambda: self.t)

    def sleep(self, s: float) -> None:
        """Waiting moves the fake clock only."""
        self.t += s

    def fetch(self, url, dest, on_bytes):
        """A small "installer" file, with two progress calls."""
        self.calls.append(("fetch", url))
        dest.write_bytes(b"MZ")
        on_bytes(1, 2)
        on_bytes(2, 2)
        return self.url

    def signature(self, path):
        """The signature this test chose."""
        self.calls.append(("signature", path.name))
        return self.sig

    def processes(self):
        """Ollama's two programs while it runs."""
        return [(10, "ollama app.exe"), (11, "ollama.exe")] if self.running else [(1, "explorer.exe")]

    def terminate(self, pid):
        """Ending either program stops the fake Ollama."""
        self.calls.append(("terminate", pid))
        self.running = False

    def run_installer(self, line):
        """Install into the /DIR folder (or fail with the chosen code)."""
        self.calls.append(("install", line))
        target = line.split('/DIR="', 1)[1].split('"', 1)[0]
        if self.install_code == 0:
            make_install(Path(target))
        return self.install_code

    def spawn(self, argv):
        """Starting a tray app brings the server up only from the folders in *starts*."""
        folder = Path(argv[0]).parent
        which = "old" if self.old and folder == self.old else "new"
        self.calls.append(("spawn", which))
        if which in self.starts:
            self.running, self.from_folder = True, which

    def version(self):
        """The server answers while it runs."""
        return "0.40.19" if self.running else None

    def models(self):
        """Models as the running server lists them (the new copy may list fewer in a test)."""
        if not self.running:
            return None
        return self.models_after if self.from_folder == "new" else self.models_before

    def write_path(self, value, kind):
        """Keep the written PATH."""
        self.calls.append(("path", value, kind))
        self.path = (value, kind)

    def names(self):
        """The call names in order."""
        return [c[0] for c in self.calls]


class Folders:
    """A temp layout: the old program folder, the new folder's parent, and the tool's data folder."""

    def __init__(self, tmp: str):
        """Make the old install; the new folder is not made (a new folder is allowed)."""
        root = Path(tmp)
        self.old = make_install(root / "Ollama")
        self.new = root / "Programs" / "OllamaNew"
        self.new.parent.mkdir()
        self.state = root / "data" / "ollama_program"


def make_plan(f: Folders, fake: FakeMachine, target: str | None = None, stores=()) -> pm.Plan:
    """``plan`` with no protected folders and no projects (those rules have their own tests)."""
    fake.old = f.old
    return pm.plan(f.old, target or str(f.new), machine=fake.machine(), stores=list(stores), download_dir=f.state,
                   is_protected=lambda _p: False, in_project=lambda _p: False, windows=True)


class PlanTests(unittest.TestCase):
    """Every refusal comes before anything changes, and names the problem."""

    def refused(self, call) -> str:
        """The refusal code of *call*."""
        with self.assertRaises(pm.Refused) as ctx:
            call()
        return ctx.exception.code

    def test_a_clean_layout_is_ready(self):
        """An empty new folder, no stores inside, room on the drive: a plan with the models listed now."""
        with tempfile.TemporaryDirectory() as tmp:
            f = Folders(tmp)
            plan = make_plan(f, FakeMachine())
            self.assertEqual((plan.target, plan.models), (str(f.new), ["qwen3:8b"]))
            self.assertGreaterEqual(plan.need_bytes, pm.MIN_INSTALL_BYTES)

    def test_a_model_folder_inside_the_old_folder_refuses(self):
        """D:\\Ollama\\models (the owner's layout) refuses, found on disk even when no setting names it."""
        with tempfile.TemporaryDirectory() as tmp:
            f = Folders(tmp)
            (f.old / "models" / "blobs").mkdir(parents=True)
            self.assertEqual(self.refused(lambda: make_plan(f, FakeMachine())), "models_inside")

    def test_a_known_store_inside_the_old_folder_refuses_even_without_blobs(self):
        """A named store that is still empty is protected too."""
        with tempfile.TemporaryDirectory() as tmp:
            f = Folders(tmp)
            self.assertEqual(self.refused(lambda: make_plan(f, FakeMachine(), stores=[f.old / "data"])), "models_inside")

    def test_other_files_in_the_old_folder_refuse(self):
        """A file the installer never makes is someone's own and is at risk too."""
        with tempfile.TemporaryDirectory() as tmp:
            f = Folders(tmp)
            (f.old / "notes.txt").write_text("mine", encoding="utf-8")
            self.assertEqual(self.refused(lambda: make_plan(f, FakeMachine())), "other_files")

    def test_target_rules(self):
        """Not empty, inside the old folder, holding it, relative, a drive root, the same folder, a model folder."""
        with tempfile.TemporaryDirectory() as tmp:
            f = Folders(tmp)
            busy = f.new.parent / "busy"
            busy.mkdir()
            (busy / "a.txt").write_text("x", encoding="utf-8")
            cases = {str(busy): "target_not_empty", str(f.old / "sub"): "target_inside_old",
                     str(f.old.parent): "target_holds_old", "relative\\path": "target_not_absolute",
                     f.old.anchor: "target_not_absolute", str(f.old): "target_same"}
            for target, code in cases.items():
                self.assertEqual(self.refused(lambda t=target: make_plan(f, FakeMachine(), t)), code, target)
            store = f.new.parent / "store"
            self.assertEqual(self.refused(lambda: make_plan(f, FakeMachine(), str(store / "x"), stores=[store])),
                             "target_in_store")

    def test_protected_and_project_folders_refuse(self):
        """The repository's protection rule and source projects."""
        with tempfile.TemporaryDirectory() as tmp:
            f = Folders(tmp)
            fake = FakeMachine()
            for kw, code in (({"is_protected": lambda _p: True, "in_project": lambda _p: False}, "target_protected"),
                             ({"is_protected": lambda _p: False, "in_project": lambda _p: True}, "target_in_project")):
                self.assertEqual(self.refused(lambda kw=kw: pm.plan(f.old, str(f.new), machine=fake.machine(), stores=[],
                                                                    download_dir=f.state, windows=True, **kw)), code)

    def test_space_running_translation_and_loaded_model_refuse(self):
        """Too little room, a translation job, or a loaded model (a translation may be using it)."""
        with tempfile.TemporaryDirectory() as tmp:
            f = Folders(tmp)
            self.assertEqual(self.refused(lambda: make_plan(f, FakeMachine(free=1))), "target_low_space")
            self.assertEqual(self.refused(lambda: make_plan(f, FakeMachine(job=True))), "job_running")
            self.assertEqual(self.refused(lambda: make_plan(f, FakeMachine(loaded=["qwen3:8b"]))), "model_loaded")

    def test_no_install_and_other_platforms_refuse(self):
        """No program to move, or not Windows."""
        with tempfile.TemporaryDirectory() as tmp:
            f = Folders(tmp)
            fake = FakeMachine()
            self.assertEqual(self.refused(lambda: pm.plan(None, str(f.new), machine=fake.machine(), stores=[],
                                                          download_dir=f.state, is_protected=lambda _p: False,
                                                          in_project=lambda _p: False, windows=True)), "not_installed")
            self.assertEqual(self.refused(lambda: pm.plan(f.old, str(f.new), machine=fake.machine(), stores=[],
                                                          download_dir=f.state, is_protected=lambda _p: False,
                                                          in_project=lambda _p: False, windows=False)), "not_windows")


class PieceTests(unittest.TestCase):
    """The small rules the move relies on."""

    def test_installer_line_quotes_the_folder_inside_the_switch(self):
        """Inno Setup reads /DIR="x"; a folder with spaces stays one value."""
        line = pm.installer_line(Path("C:/d/OllamaSetup.exe"), Path("E:/My Apps/Ollama"), Path("C:/d/i.log"))
        self.assertIn(f'/DIR="{Path("E:/My Apps/Ollama")}"', line)
        for flag in ("/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART"):
            self.assertIn(flag, line)

    def test_signer_org_and_signature_rules(self):
        """Only a Valid signature whose O= is exactly Ollama Inc. passes."""
        self.assertEqual(pm.signer_org(SUBJECT), "Ollama Inc.")
        self.assertEqual(pm.signer_org("CN=x, O=Someone Else, C=US"), "Someone Else")
        for sig in ({"status": "NotSigned", "subject": ""}, {"status": "HashMismatch", "subject": SUBJECT},
                    {"status": "Valid", "subject": 'CN="Ollama Inc.", O="Ollama Inc. Fake"'}):
            fake = FakeMachine(signature=sig)
            with self.assertRaises(pm.Failed):
                pm.check_signature(fake.machine(), Path("x.exe"))

    def test_only_https_on_official_hosts_is_accepted(self):
        """The redirect target must be Ollama's or GitHub's release storage, over https."""
        self.assertTrue(pm.allowed_url("https://objects.githubusercontent.com/a"))
        self.assertTrue(pm.allowed_url(pm.INSTALLER_URL))
        for bad in ("http://ollama.com/x", "https://evil.example/x", "https://ollama.com.evil.example/x"):
            self.assertFalse(pm.allowed_url(bad), bad)

    def test_path_keeps_other_entries_portable(self):
        """The same rule with this OS's own absolute folders, so it is checked on every OS."""
        a, b = (os.path.abspath(os.path.join(os.sep, n)) for n in ("a", "b"))
        old = os.path.abspath(os.path.join(os.sep, "ollama"))
        new = Path(os.path.abspath(os.path.join(os.sep, "new", "ollama")))
        # The old entry is written in another case with a trailing separator; it still goes.
        got = pm.path_without(f"{a};{old.upper()}{os.sep};{b}", Path(old), new)
        self.assertEqual(got.split(";"), [a, b, str(new)])

    @unittest.skipUnless(os.name == "nt", "drive letters and backslashes are Windows path rules")
    def test_path_keeps_every_other_entry_and_drops_only_the_old_folder(self):
        """Other entries keep their place and spelling; the new folder is present once."""
        got = pm.path_without("C:\\A;d:\\ollama\\;C:\\B", Path("D:/Ollama"), Path("E:/Ollama"))
        self.assertEqual(got.split(";")[:2], ["C:\\A", "C:\\B"])
        self.assertEqual(len([p for p in got.split(";") if "Ollama" in p]), 1)

    def test_times_are_twelve_hour_and_elapsed_only(self):
        """2:03 PM, no leading zero; elapsed time is time spent."""
        from datetime import datetime  # noqa: PLC0415

        self.assertEqual(pm.clock_text(datetime(2026, 12, 2, 14, 3)), "2:03 PM")
        self.assertEqual(pm.elapsed_text(125), "2 min 5 s")


class MoveTests(unittest.TestCase):
    """The move after the click, with fakes for every step."""

    def run_move(self, f: Folders, fake: FakeMachine):
        """Plan, then move; returns (result or exception, progress steps)."""
        steps: list[str] = []
        plan = make_plan(f, fake)
        try:
            return pm.run_move(fake.machine(), plan, f.state, lambda s, *_: steps.append(s)), steps
        except (pm.Failed, pm.Refused) as exc:
            return exc, steps

    def test_a_good_move_installs_starts_checks_then_fixes_path_and_startup(self):
        """Order: download, signature, quit, install, start; PATH and the shortcut only after the checks."""
        with tempfile.TemporaryDirectory() as tmp:
            f = Folders(tmp)
            link = Path(tmp) / "Startup" / "Ollama.lnk"
            link.parent.mkdir()
            link.write_bytes(b"old-link")
            fake = FakeMachine(startup=link, path=(f"C:\\Other;{f.old}", 2))
            result, steps = self.run_move(f, fake)
            self.assertIsInstance(result, dict, result)
            self.assertEqual(steps[:2], ["download", "download"])
            self.assertEqual([s for s in steps if s != "download"], ["verify", "quit", "install", "start"])
            names = fake.names()
            self.assertLess(names.index("signature"), names.index("terminate"))
            self.assertLess(names.index("install"), names.index("path"))
            self.assertEqual(fake.path, (f"C:\\Other;{f.new}", 2))
            self.assertEqual(link.read_bytes(), b"new-link")
            self.assertTrue(list((f.state / "backup").glob("Ollama.lnk.*.bak")))
            self.assertIsNone(pm.load_journal(f.state))
            self.assertFalse((f.state / pm.INSTALLER_NAME).exists())
            # The old program files are never removed.
            self.assertTrue((f.old / "ollama.exe").is_file())

    def test_a_bad_signature_stops_before_ollama_is_touched(self):
        """Not run, deleted, no quit, no record left."""
        with tempfile.TemporaryDirectory() as tmp:
            f = Folders(tmp)
            fake = FakeMachine(signature={"status": "NotSigned", "subject": ""})
            exc, _ = self.run_move(f, fake)
            self.assertEqual((exc.code, exc.recovered), ("signature", None))
            self.assertNotIn("terminate", fake.names())
            self.assertNotIn("install", fake.names())
            self.assertFalse((f.state / pm.INSTALLER_NAME).exists())
            self.assertIsNone(pm.load_journal(f.state))

    def test_a_redirect_to_another_host_is_refused(self):
        """A download that ended anywhere but the official hosts is dropped."""
        with tempfile.TemporaryDirectory() as tmp:
            f = Folders(tmp)
            fake = FakeMachine(url="https://evil.example/OllamaSetup.exe")
            exc, _ = self.run_move(f, fake)
            self.assertEqual(exc.code, "download")
            self.assertNotIn("signature", fake.names())

    def test_a_failed_install_starts_the_old_copy_again(self):
        """The installer's error leaves Ollama running from the old folder, PATH unchanged."""
        with tempfile.TemporaryDirectory() as tmp:
            f = Folders(tmp)
            fake = FakeMachine(install_code=5)
            exc, _ = self.run_move(f, fake)
            self.assertEqual((exc.code, exc.recovered), ("install", True))
            self.assertEqual(fake.calls[-1], ("spawn", "old"))
            self.assertNotIn("path", fake.names())
            self.assertIsNone(pm.load_journal(f.state))

    def test_missing_models_after_the_move_go_back_to_the_old_copy(self):
        """The new copy must list every model listed before; otherwise PATH stays and the old copy runs."""
        with tempfile.TemporaryDirectory() as tmp:
            f = Folders(tmp)
            fake = FakeMachine(models_after=[])
            exc, _ = self.run_move(f, fake)
            self.assertEqual((exc.code, exc.recovered), ("models", True))
            self.assertNotIn("path", fake.names())

    def test_when_nothing_starts_the_record_stays_and_recover_finishes(self):
        """Neither copy starts: the journal stays; Finish Recovery later starts the new copy once it answers."""
        with tempfile.TemporaryDirectory() as tmp:
            f = Folders(tmp)
            fake = FakeMachine(starts=())
            exc, _ = self.run_move(f, fake)
            self.assertEqual((exc.code, exc.recovered), ("start", False))
            journal = pm.load_journal(f.state)
            self.assertEqual(journal["state"], pm.STATE_INSTALLED)
            fake.starts = ("new", "old")
            got = pm.recover(fake.machine(), journal, f.state)
            self.assertEqual(got["started"], "new")
            self.assertIsNone(pm.load_journal(f.state))

    def test_recover_of_a_stop_during_install_starts_the_old_copy(self):
        """A record left at "quit" (the run was stopped mid-install) brings back the old copy."""
        with tempfile.TemporaryDirectory() as tmp:
            f = Folders(tmp)
            fake = FakeMachine()
            fake.old, fake.running = f.old, False
            pm.save_journal(f.state, {"state": pm.STATE_QUIT, "old_dir": str(f.old), "target": str(f.new), "models": None})
            got = pm.recover(fake.machine(), pm.load_journal(f.state), f.state)
            self.assertEqual(got["started"], "old")


class CommandTests(unittest.TestCase):
    """``engines ollama-move`` on the command line, with the live machine replaced."""

    @classmethod
    def setUpClass(cls):
        """English lines regardless of the machine's locale."""
        configure(locale="en")

    def setUp(self):
        """Fakes for the seams that would read this PC."""
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.f = Folders(self.tmp.name)
        self.fake = FakeMachine()
        self.fake.old = self.f.old
        saved = (engines_cli._program_machine, engines_cli._which, engines_cli._platform, engines_cli._program_stores,
                 engines_cli._is_protected)
        engines_cli._program_machine = lambda _root: self.fake.machine()
        engines_cli._which = lambda name: str(self.f.old / "ollama.exe") if name == "ollama" else None
        engines_cli._platform = lambda: "windows"
        engines_cli._program_stores = lambda _root: []
        engines_cli._is_protected = lambda _p: False

        def restore():
            """Put the real seams back."""
            (engines_cli._program_machine, engines_cli._which, engines_cli._platform, engines_cli._program_stores,
             engines_cli._is_protected) = saved
        self.addCleanup(restore)
        self.hub = Path(self.tmp.name) / "hub"
        self.hub.mkdir()

    def cli(self, *args):
        """Run the action; (code, parsed JSON, stderr)."""
        code, out, err = wp.run_cli(engines_cli, ["--settings-dir", str(self.hub), "ollama-move", *args, "--format", "json"])
        return code, json.loads(out) if out.strip() else None, err

    def test_no_flag_reports_where_ollama_is(self):
        """The card's on-open check: read only."""
        code, doc, _ = self.cli()
        self.assertEqual((code, doc["state"], doc["old_dir"]), (0, "idle", str(self.f.old)))
        self.assertEqual(self.fake.calls, [])

    def test_dry_run_checks_and_changes_nothing(self):
        """Ready, with the sizes; no download, no quit."""
        code, doc, _ = self.cli("--to", str(self.f.new), "--dry-run")
        self.assertEqual((code, doc["state"], doc["target"]), (0, "ready", str(self.f.new)))
        self.assertEqual(self.fake.calls, [])

    def test_refusal_names_its_code(self):
        """A model folder inside the old folder: exit 2, code models_inside, nothing done."""
        (self.f.old / "models" / "manifests").mkdir(parents=True)
        code, doc, _ = self.cli("--to", str(self.f.new), "--dry-run")
        self.assertEqual((code, doc["code"]), (2, "models_inside"))

    def test_the_real_move_needs_the_owner_go_ahead(self):
        """Without the go-ahead (tests never have it) nothing is downloaded."""
        code, _, _ = self.cli("--to", str(self.f.new))
        self.assertEqual(code, 2)
        self.assertEqual(self.fake.calls, [])


if __name__ == "__main__":
    unittest.main()
