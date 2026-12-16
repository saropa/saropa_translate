"""Tests for the PC profile probes (WS18, C14) with fixtures and fake runners.

Why these tests: the macOS probes cannot run on the owner's PC, so recorded
command output (synthetic values) drives them through the injectable
runner. Every store, app database and log is built in a temp folder; no
test reads the real machine, starts a process or opens a socket.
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

import ctypes  # noqa: E402
import json  # noqa: E402
import plistlib  # noqa: E402
import sqlite3  # noqa: E402
import tempfile  # noqa: E402
import unittest  # noqa: E402

from hub.pc_profile import (collect, loader, model_store, nvidia_drs, probes_common,  # noqa: E402
                            probes_windows, schema)
from hub.pc_profile.probes_common import Context  # noqa: E402

FIX = _hub_env.fixture_dir("pcprofile")
NOW = "2026-01-01T10:00:00+00:00"


def fixture(name: str) -> str:
    """Text of one synthetic fixture file."""
    return (FIX / name).read_text(encoding="utf-8")


def fake_runner(table: dict):
    """Runner answering from *table* keyed by the first two argv items; others fail."""
    calls = []

    def run(argv, timeout):
        """Record the call and replay its recorded output."""
        calls.append(list(argv))
        # Unknown commands behave like a missing tool.
        return table.get(tuple(argv[:3]), table.get(tuple(argv[:2]), (-1, "not found")))
    run.calls = calls
    return run


def write_manifest(store: Path, repo: str, tag: str, weight_digest: str, with_blob: bool):
    """Create one manifest (config, weights, license) and optionally its weight blob."""
    folder = store / "manifests" / "registry.ollama.ai" / "library" / repo
    folder.mkdir(parents=True, exist_ok=True)
    manifest = {"config": {"digest": "sha256:c0", "size": 10},
                "layers": [{"mediaType": "application/vnd.ollama.image.model",
                            "digest": weight_digest, "size": 1000},
                           {"mediaType": "application/vnd.ollama.image.license",
                            "digest": "sha256:11", "size": 5}]}
    (folder / tag).write_text(json.dumps(manifest), encoding="utf-8")
    (store / "blobs").mkdir(exist_ok=True)
    # The missing-blob case leaves the weight file out on purpose.
    if with_blob:
        (store / "blobs" / weight_digest.replace(":", "-")).write_bytes(b"x" * 16)


def write_app_db(path: Path, expose: int, context: int, models: str):
    """Synthetic Ollama app database with the columns the probe reads plus a private one."""
    path.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(path)
    con.execute("CREATE TABLE settings (id INTEGER PRIMARY KEY, device_id TEXT, expose BOOLEAN, "
                "models TEXT, context_length INTEGER, airplane_mode BOOLEAN)")
    con.execute("INSERT INTO settings VALUES (1, 'device-secret', ?, ?, ?, 0)",
                (expose, models, context))
    con.commit()
    con.close()


class MacTests(unittest.TestCase):
    """macOS probes driven entirely by fixtures."""

    def _ctx(self, tmp: Path, arm: bool, env: dict | None = None) -> Context:
        """macOS context with a fixture root, home and recorded commands."""
        home, root = tmp / "home", tmp / "root"
        home.mkdir()
        table = {("sysctl", "machdep.cpu.brand_string"):
                 (0, fixture("macos_sysctl_arm64.txt" if arm else "macos_sysctl_intel.txt")),
                 ("vm_stat",): (0, fixture("macos_vm_stat.txt")),
                 ("system_profiler", "SPDisplaysDataType"):
                 (0, fixture("macos_displays_arm64.json" if arm else "macos_displays_intel.json")),
                 ("launchctl", "getenv", "OLLAMA_MODELS"): (0, "/Volumes/Models/ollama\n"),
                 ("launchctl", "getenv", "OLLAMA_API_KEY"): (0, "fake-key\n")}
        return Context(platform_name="macos", env=env or {}, home=home, root=root,
                       runner=fake_runner(table), now=lambda: NOW, which=lambda n: None,
                       python={"executable": "/usr/bin/python3", "version": "3.12.1"})

    def test_apple_silicon_unified_memory(self):
        """Apple Silicon: GPU memory is the unified RAM total; available from vm_stat."""
        with tempfile.TemporaryDirectory() as t:
            p = collect.build_profile(self._ctx(Path(t), arm=True))
        self.assertEqual(p["system"]["cpu"], "Apple M2 Pro")
        self.assertTrue(p["system"]["apple_silicon"])
        self.assertTrue(p["ram"]["unified_memory"])
        self.assertEqual(p["ram"]["visible_total_bytes"], 32 * 1024 ** 3)
        self.assertEqual(p["ram"]["available_bytes"], 350000 * 16384)
        gpu = p["gpu"]["devices"][0]
        self.assertEqual(gpu["vram_total_mib"], 32 * 1024)
        self.assertTrue(gpu["unified_memory"])
        self.assertEqual(schema.validate(p), [])

    def test_intel_mac_discrete_vram(self):
        """Intel Mac: VRAM parsed from MB and GB strings; no arm64 flag."""
        with tempfile.TemporaryDirectory() as t:
            p = collect.build_profile(self._ctx(Path(t), arm=False))
        self.assertFalse(p["system"]["apple_silicon"])
        self.assertEqual([d["vram_total_mib"] for d in p["gpu"]["devices"]], [1536, 8192])

    def test_launchctl_and_app_bundle(self):
        """launchctl values land in the user scope; the version comes from Info.plist."""
        with tempfile.TemporaryDirectory() as t:
            ctx = self._ctx(Path(t), arm=True)
            plist = ctx.root / "Applications" / "Ollama.app" / "Contents" / "Info.plist"
            plist.parent.mkdir(parents=True)
            plist.write_bytes(plistlib.dumps({"CFBundleShortVersionString": "0.13.0"}))
            p = collect.build_profile(ctx)
        self.assertEqual(p["environment"]["user"], {"OLLAMA_MODELS": "/Volumes/Models/ollama"})
        self.assertTrue(p["ollama"]["installed"])
        self.assertEqual(p["ollama"]["version"], "0.13.0")
        # The launchctl store counts as a candidate store (inactive, missing).
        paths = [s["path"] for s in p["model_store"]["stores"]]
        self.assertIn(str(Path("/Volumes/Models/ollama")), paths)

    def test_mac_store_and_app_settings(self):
        """~/.ollama/models manifests and the app database under Application Support."""
        with tempfile.TemporaryDirectory() as t:
            ctx = self._ctx(Path(t), arm=True)
            write_manifest(ctx.home / ".ollama" / "models", "qwen3", "8b", "sha256:aa", True)
            write_app_db(ctx.home / "Library" / "Application Support" / "Ollama" / "db.sqlite",
                         1, 8192, "")
            p = collect.build_profile(ctx)
        # The launchctl OLLAMA_MODELS is the owner's configured store, so it (not the default folder)
        # is the active one; the default folder is still read as another store.
        self.assertTrue(p["model_store"]["stores"][0]["active"])
        store = next(s for s in p["model_store"]["stores"]
                     if s["path"] == str(ctx.home / ".ollama" / "models"))
        self.assertEqual(store["models"][0]["name"], "qwen3:8b")
        self.assertTrue(store["models"][0]["weight_blobs_present"])
        self.assertEqual(p["ollama_settings"]["app"]["expose"], True)
        self.assertNotIn("device_id", json.dumps(p))

    def test_failing_command_fails_its_section_only(self):
        """system_profiler failing gives gpu.error; the other sections stay filled."""
        with tempfile.TemporaryDirectory() as t:
            ctx = self._ctx(Path(t), arm=True)
            ctx.runner = fake_runner({("sysctl", "machdep.cpu.brand_string"):
                                      (0, fixture("macos_sysctl_arm64.txt"))})
            p = collect.build_profile(ctx)
        self.assertIn("error", p["gpu"])
        self.assertNotIn("error", p["system"])
        self.assertEqual(schema.validate(p), [])


class WindowsLogicTests(unittest.TestCase):
    """Windows parsing and registry logic with a fake registry (no winreg)."""

    class FakeReg:
        """Registry stand-in: {(hive, path): values} and subkey lists."""

        def __init__(self, values: dict, subkeys: dict):
            """Store the canned keys."""
            self._v, self._s = values, subkeys

        def values(self, hive, path):
            """Canned values or empty."""
            return dict(self._v.get((hive, path), {}))

        def subkeys(self, hive, path):
            """Canned subkeys or empty."""
            return list(self._s.get((hive, path), []))

    def test_nvidia_smi_parse(self):
        """One device per CSV line; junk lines are skipped."""
        rows = probes_windows.parse_nvidia_smi("Fake GPU 12GB, 555.10, 12288, 9000\nwarning\n")
        self.assertEqual(rows, [{"name": "Fake GPU 12GB", "driver_version": "555.10",
                                 "vram_total_mib": 12288, "vram_free_mib": 9000}])

    def test_install_and_env_scopes(self):
        """Uninstall entry gives the version; env scopes are filtered separately."""
        u = probes_windows.UNINSTALL_KEY
        reg = self.FakeReg(
            {("HKCU", u + "\\Ollama_is1"): {"DisplayName": "Ollama version 0.13.0",
                                           "DisplayVersion": "0.13.0", "InstallLocation": ""},
             ("HKCU", "Environment"): {"OLLAMA_MODELS": "X:\\Store", "PATH": "x",
                                       "OLLAMA_API_KEY": "fake"},
             ("HKLM", probes_windows.MACHINE_ENV_KEY): {"OLLAMA_MODELS": "Y:\\Other"}},
            {("HKCU", u): ["Other", "Ollama_is1"]})
        info = probes_windows.find_ollama_install(reg, {})
        self.assertEqual((info["installed"], info["version"]), (True, "0.13.0"))
        with tempfile.TemporaryDirectory() as t:
            ctx = Context(platform_name="windows", env={"LOCALAPPDATA": t, "SAROPA_X": "1",
                                                        "USERNAME": "someone"},
                          home=Path(t), runner=fake_runner({}), now=lambda: NOW,
                          which=lambda n: None, sysmem_policy=lambda: {"sysmem_fallback": None},
                          memory_status=lambda: {"visible_total_bytes": 16 * 1024 ** 3,
                                                 "available_bytes": 8 * 1024 ** 3,
                                                 "installed_total_bytes": 16 * 1024 ** 3,
                                                 "unified_memory": False})
            parts = probes_windows.collect(ctx, reg)
        env = parts["environment"]
        self.assertEqual(env["user"], {"OLLAMA_MODELS": "X:\\Store"})
        self.assertEqual(env["machine"], {"OLLAMA_MODELS": "Y:\\Other"})
        self.assertEqual(env["process"], {"SAROPA_X": "1"})
        self.assertEqual(parts["gpu"]["devices"], [])
        self.assertIn("nvidia-smi unavailable", parts["gpu"]["note"])
        # No PowerShell answer: the memory totals stay, the module list says why.
        self.assertEqual(parts["ram"]["available_bytes"], 8 * 1024 ** 3)
        self.assertEqual(parts["ram"]["modules"], [])
        self.assertIn("powershell failed", parts["ram"]["modules_error"])

    def test_ram_modules(self):
        """CIM JSON becomes module rows; pwsh is preferred; 0 MHz stays unknown."""
        out = json.dumps([{"Capacity": 8 * 1024 ** 3, "Speed": 3200, "ConfiguredClockSpeed": 0}])
        runner = fake_runner({("pwsh", "-NoProfile", "-NonInteractive"): (0, out)})
        ctx = Context(platform_name="windows", env={}, home=Path("h"), runner=runner,
                      which=lambda n: n)
        self.assertEqual(probes_windows.ram_modules(ctx), {"modules": [
            {"bytes": 8 * 1024 ** 3, "speed_mhz": 3200, "configured_mhz": None}]})
        ctx.runner = fake_runner({("pwsh", "-NoProfile", "-NonInteractive"): (0, "banner")})
        self.assertIn("JSONDecodeError", probes_windows.ram_modules(ctx)["modules_error"])

    def test_sysmem_policy_values(self):
        """Global value and differing program values; nothing stored is the driver default."""
        closed = []

        def session(stored, programs):
            """Factory for a fake driver session."""
            class Fake:
                """Canned values; records close."""

                def global_value(self):
                    """The canned global value."""
                    return stored

                def program_value(self, name):
                    """The canned program value: a number is the program's own, a pair is passed on."""
                    found = programs.get(name)
                    return (found, True) if isinstance(found, int) else found

                def close(self):
                    """Record that the session was released."""
                    closed.append(True)
            return Fake

        read = nvidia_drs.read_sysmem_fallback
        self.assertEqual(read(session(None, {})),
                         {"sysmem_fallback": "driver_default", "sysmem_fallback_programs": {}})
        # Every own value is listed, also one equal to the global value.
        self.assertEqual(read(session(1, {"ollama.exe": 2, "llama-server.exe": 1})),
                         {"sysmem_fallback": "prefer_no_sysmem_fallback",
                          "sysmem_fallback_programs": {"ollama.exe": "prefer_sysmem_fallback",
                                                       "llama-server.exe": "prefer_no_sysmem_fallback"}})
        # An inherited value is listed only when it differs from the global one.
        self.assertEqual(read(session(2, {"ollama.exe": (2, False), "llama-server.exe": (1, False)})),
                         {"sysmem_fallback": "prefer_sysmem_fallback",
                          "sysmem_fallback_programs": {"llama-server.exe": "prefer_no_sysmem_fallback"}})
        self.assertEqual(read(session(7, {}))["sysmem_fallback"], "unknown_7")
        self.assertEqual(len(closed), 4)

    def test_sysmem_policy_failure_is_unknown(self):
        """No driver library: None plus the reason, never an exception."""
        def broken():
            """Behave like a PC without nvapi64.dll."""
            raise OSError("no dll")
        result = nvidia_drs.read_sysmem_fallback(broken)
        self.assertIsNone(result["sysmem_fallback"])
        self.assertIn("no dll", result["sysmem_fallback_error"])


class CommonTests(unittest.TestCase):
    """Env filter, server log, store reader and profile file location."""

    def test_env_filter_drops_credentials(self):
        """Only hub prefixes, never credential-looking names (R26)."""
        kept = probes_common.filter_env({"OLLAMA_HOST": "a", "OLLAMA_API_KEY": "k",
                                         "SAROPA_TOKEN_X": "t", "HOME": "h",
                                         "SAROPA_AUTH": "z", "SAROPA_TRANSLATE_CACHE_DIR": "c"})
        self.assertEqual(kept, {"OLLAMA_HOST": "a", "SAROPA_TRANSLATE_CACHE_DIR": "c"})

    def test_server_log_values(self):
        """The server config line gives host, context and store; backslashes unescaped."""
        with tempfile.TemporaryDirectory() as t:
            log = Path(t) / "server.log"
            log.write_text(fixture("server_log_exposed.txt"), encoding="utf-8")
            server = probes_common.read_server_log(log)["server"]
        self.assertEqual(server["OLLAMA_HOST"], "http://0.0.0.0:11434")
        self.assertEqual(server["OLLAMA_CONTEXT_LENGTH"], "262144")
        self.assertEqual(server["OLLAMA_MODELS"], "X:\\ModelStore")

    def test_store_missing_blob(self):
        """One complete model and one with its weight blob missing."""
        with tempfile.TemporaryDirectory() as t:
            store = Path(t)
            write_manifest(store, "good", "1b", "sha256:aa", True)
            write_manifest(store, "bad", "1b", "sha256:bb", False)
            info = model_store.read_store(store, True)
        present = {m["name"]: m["weight_blobs_present"] for m in info["models"]}
        self.assertEqual(present, {"bad:1b": False, "good:1b": True})

    def test_profile_paths_outside_repo_and_atomic_save(self):
        """Per-platform locations; save then load round trip."""
        home = Path("/h")
        # The profile sits in the data root (the override variable here), not in a folder of its own.
        self.assertEqual(loader.default_profile_path("windows", {"SAROPA_TRANSLATE_SETTINGS_DIR": "L:\\A"}, home),
                         Path("L:\\A") / "profile.json")
        self.assertEqual(loader.default_profile_path("macos", {}, home),
                         home / "Library" / "Application Support" / "saropa-translate"
                         / "profile.json")
        with tempfile.TemporaryDirectory() as t:
            path = Path(t) / "sub" / "profile.json"
            loader.save_profile({"profile_version": 1}, path)
            self.assertEqual(loader.load_profile(path), {"profile_version": 1})
            self.assertFalse(path.with_suffix(".json.tmp").exists())

    def test_schema_flags_missing_source(self):
        """A section without source and a wrong version are both reported."""
        problems = schema.validate({"profile_version": 2, "created": NOW,
                                    "system": {"measured": NOW}})
        self.assertTrue(any("profile_version" in x for x in problems))
        self.assertIn("system: source missing", problems)


class SettingReadTests(unittest.TestCase):
    """Every branch of one driver read: found, not set, and each way of not being able to read."""

    NEW = nvidia_drs._FN_GET_SETTING
    OLD = nvidia_drs._FN_GET_SETTING_LEGACY
    NOT_FOUND = nvidia_drs._SETTING_NOT_FOUND

    def read(self, answers: dict, kind: int = 0):
        """Run the real read over a fake driver; *answers* maps present entry points to their status.

        Returns (value or the OSError, calls as (entry point, argument count)).
        """
        calls: list[tuple[int, int]] = []
        session = nvidia_drs.NvapiSession.__new__(nvidia_drs.NvapiSession)
        session._handle = ctypes.c_void_p(1)
        session._query = lambda number: 1 if number in answers else 0

        def call(number, argtypes):
            """A fake entry point that, on success, stores "prefer no fallback"."""
            def run(*args):
                calls.append((number, len(args)))
                if answers[number] == 0:
                    args[3]._obj.current.u32 = 1
                    args[3]._obj.setting_type = kind
                return answers[number]
            return run

        session._call = call
        try:
            return session._value(ctypes.c_void_p(2)), calls
        except OSError as exc:
            return exc, calls

    def test_newer_entry_point_found(self):
        """The newer entry point is asked first, with its extra argument."""
        self.assertEqual(self.read({self.NEW: 0, self.OLD: 0}), (1, [(0xEA99498D, 5)]))

    def test_newer_not_found_is_unset(self):
        """Only the newer entry point may say that nothing is stored."""
        self.assertEqual(self.read({self.NEW: self.NOT_FOUND, self.OLD: 0}), (None, [(self.NEW, 5)]))

    def test_newer_fails_and_older_finds_a_value(self):
        """A value the older one really found is used."""
        self.assertEqual(self.read({self.NEW: -1, self.OLD: 0}), (1, [(self.NEW, 5), (self.OLD, 4)]))

    def test_newer_fails_and_older_finds_nothing(self):
        """The older "not found" never turns a failed read into "unset"."""
        for older in (self.NOT_FOUND, -3):
            result, _ = self.read({self.NEW: -1, self.OLD: older})
            self.assertIsInstance(result, OSError)
            self.assertIn("status -1", str(result))

    def test_newer_fails_without_older(self):
        """Nothing to fall back to: unread."""
        self.assertIsInstance(self.read({self.NEW: -1})[0], OSError)

    def test_older_only(self):
        """Without the newer entry point a found value counts; "not found" and errors are unread."""
        self.assertEqual(self.read({self.OLD: 0}), (1, [(0x73BF8338, 4)]))
        self.assertIsInstance(self.read({self.OLD: self.NOT_FOUND})[0], OSError)
        self.assertIsInstance(self.read({self.OLD: -1})[0], OSError)

    def test_no_entry_point(self):
        """Neither entry point: the real call helper raises."""
        session = nvidia_drs.NvapiSession.__new__(nvidia_drs.NvapiSession)
        session._handle = ctypes.c_void_p(1)
        session._query = lambda number: 0
        with self.assertRaises(OSError):
            session._value(ctypes.c_void_p(2))

    def test_value_that_is_not_a_number(self):
        """Another setting type is not the policy: unread."""
        self.assertIsInstance(self.read({self.NEW: 0}, kind=2)[0], OSError)

    def test_program_failure_keeps_the_global_value(self):
        """One unreadable program is listed; the rest of the answer stays."""
        class Fake:
            """Global reads; the first program raises."""

            def global_value(self):
                """Prefer no fallback."""
                return 1

            def program_value(self, name):
                """Fail for ollama.exe only."""
                if name == "ollama.exe":
                    raise OSError("boom")
                return None

            def close(self):
                """Nothing to release."""

        self.assertEqual(nvidia_drs.read_sysmem_fallback(Fake),
                         {"sysmem_fallback": "prefer_no_sysmem_fallback", "sysmem_fallback_programs": {},
                          "sysmem_fallback_unread": {"ollama.exe": "OSError: boom"}})

    def test_program_value_reports_its_own_location(self):
        """Location 0 means the program's profile stores the value; any other means it is inherited."""
        for location, own in ((0, True), (1, False), (2, False)):
            session = nvidia_drs.NvapiSession.__new__(nvidia_drs.NvapiSession)
            session._handle = ctypes.c_void_p(1)
            session._query = lambda number: 1

            def call(number, argtypes, location=location):
                """The program lookup succeeds; the read stores 2 at *location*."""
                def run(*args):
                    if number == nvidia_drs._FN_GET_SETTING:
                        args[3]._obj.current.u32 = 2
                        args[3]._obj.location = location
                    return 0
                return run

            session._call = call
            self.assertEqual(session.program_value("ollama.exe"), (2, own), location)


if __name__ == "__main__":
    unittest.main()
