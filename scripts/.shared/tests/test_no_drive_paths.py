"""WS19 task 3: no machine's folder is written into the shipped code, and the folder settings work.

The grep test reads tracked source files of the checkout (git ls-files); the settings tests
pass their own environment mapping. Nothing is written, started or downloaded.
"""
from __future__ import annotations

import sys
from pathlib import Path

# Cache isolation first (repo rule), though these checks touch no cache.
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "i18n" / "tests"))
import _isolation  # noqa: E402,F401

import os  # noqa: E402
import subprocess  # noqa: E402
import tempfile  # noqa: E402
import unittest  # noqa: E402
from unittest import mock  # noqa: E402

SHARED = Path(__file__).resolve().parents[1]
REPO = SHARED.parents[1]
sys.path.insert(0, str(SHARED))
sys.path.insert(0, str(SHARED / "commands"))
import cmd_package  # noqa: E402
import machine_defaults  # noqa: E402

# Product code: what the install file ships and what the extension compiles. Tests, fixtures and
# notes may hold drive paths (they describe Windows cases); docs keep the owner's paths as examples.
CODE_SUFFIXES = (".py", ".ts", ".js", ".mjs", ".html", ".css")
CODE_ROOTS = ("scripts/", "extension/src/", "dashboard/")
SKIPPED_PARTS = ("/tests/", "/test/", "/fixtures/")


def _tracked_code() -> list[str]:
    """Tracked product-code files, as repository-relative names with forward slashes."""
    out = subprocess.run(["git", "ls-files", "-z", *CODE_ROOTS], cwd=REPO, capture_output=True,
                         check=True, stdin=subprocess.DEVNULL).stdout.decode("utf-8")
    names = [n for n in out.split("\0") if n]
    return [n for n in names if n.endswith(CODE_SUFFIXES)
            and not any(part in "/" + n for part in SKIPPED_PARTS)]


def packaged_name(name: str) -> tuple[str, bool]:
    """Where a tracked product-code file lands in the .vsix, and whether it is a bundled tool file.

    The scan below passes this name to the package check, so the test and ``build.py package``
    judge each file by the same rule (a mismatch let main pass here while every package was refused).
    """
    if name.startswith("extension/src/"):
        # tsc writes extension/src/x.ts to extension/out/src/x.js, comments included.
        return "extension/out/" + name[len("extension/"):].rsplit(".", 1)[0] + ".js", False
    return cmd_package.TOOL_PREFIX + name, True


class NoDrivePathTests(unittest.TestCase):
    """Drive-letter folders live in machine_defaults.py only (plus generic examples)."""

    def test_shipped_code_names_no_machine_folder(self):
        """The package check's own rule, run over every tracked product-code file."""
        names = _tracked_code()
        # Guard against a broken listing passing vacuously.
        self.assertGreater(len(names), 100)
        self.assertTrue(cmd_package.TOOL_PATH_DEFAULTS_FILE in names, "defaults file is not tracked")
        problems: list[str] = []
        for name in names:
            text = (REPO / name).read_text(encoding="utf-8", errors="replace")
            # Judged under its packaged name, exactly as the package check will judge it.
            # Only the drive-path finding matters here.
            packaged, bundled = packaged_name(name)
            problems += [p for p in cmd_package.text_problems(packaged, text, "", bundled=bundled)
                         if p.endswith("drive path")]
        self.assertEqual(problems, [])

    def test_packaged_names_match_the_package_check(self):
        """Keeps this test and the package check in step: each code root maps to where it ships."""
        self.assertEqual(packaged_name("extension/src/paths.ts"), ("extension/out/src/paths.js", False))
        self.assertEqual(packaged_name("scripts/a.py"), ("extension/tool/scripts/a.py", True))
        self.assertEqual(packaged_name("dashboard/a.js"), ("extension/tool/dashboard/a.js", True))
        self.assertTrue(cmd_package.examples_allowed("extension/out/src/paths.js", False))
        self.assertFalse(cmd_package.examples_allowed("extension/readme.md", False))
        # The real example that refused every package on main passes in compiled code, not in the readme.
        example = "C:" + "\\x\\run-1"
        self.assertEqual(cmd_package.text_problems("extension/out/src/paths.js", example, ""), [])
        self.assertEqual(len(cmd_package.text_problems("extension/readme.md", example, "")), 1)

    def test_owner_folders_are_only_in_the_defaults_file(self):
        """The development PC's folders named in WS19 task 3 appear in no other code file."""
        # Built from parts so this file is not itself a hit.
        needles = ("d:\\" + "tools", "d:\\" + "ollama", "d:\\" + "tmp", "d:\\" + "src")
        hits = []
        for name in _tracked_code():
            if name == cmd_package.TOOL_PATH_DEFAULTS_FILE:
                continue
            text = (REPO / name).read_text(encoding="utf-8", errors="replace").lower().replace("\\\\", "\\")
            hits += [f"{name}: {n}" for n in needles if n in text]
        self.assertEqual(hits, [])


class MachineDefaultsTests(unittest.TestCase):
    """Each folder setting: the variable wins, else the existing default, else a portable answer."""

    def test_scratch_setting_wins(self):
        with tempfile.TemporaryDirectory() as tmp:
            env = {machine_defaults.SCRATCH_ENV: tmp}
            self.assertEqual(machine_defaults.scratch_dir(env), Path(tmp))
            self.assertEqual(machine_defaults.scratch_file("a.json", env), str(Path(tmp) / "a.json"))

    def test_scratch_falls_back_to_temp_when_default_is_missing(self):
        """Off Windows, or with no such folder, the system temp folder is used."""
        with mock.patch.object(machine_defaults, "DEFAULT_SCRATCH", str(Path(tempfile.gettempdir()) / "no-such-x")):
            self.assertEqual(machine_defaults.scratch_dir({}), Path(tempfile.gettempdir()))
        # A blank setting counts as unset.
        with mock.patch.object(machine_defaults, "_on_windows", return_value=False):
            self.assertEqual(machine_defaults.scratch_dir({machine_defaults.SCRATCH_ENV: "  "}),
                             Path(tempfile.gettempdir()))

    def test_scratch_uses_existing_default_on_windows(self):
        """The development PC keeps its folder with no setting: an existing default is used on Windows."""
        with tempfile.TemporaryDirectory() as tmp, \
                mock.patch.object(machine_defaults, "DEFAULT_SCRATCH", tmp), \
                mock.patch.object(machine_defaults, "_on_windows", return_value=True):
            self.assertEqual(machine_defaults.scratch_dir({}), Path(tmp))

    def test_python_roots_setting_comes_first(self):
        env = {machine_defaults.PYTHON_ROOTS_ENV: os.pathsep.join(["/opt/py", "", "/srv/py "])}
        roots = machine_defaults.python_roots(env)
        self.assertEqual(roots[:2], [Path("/opt/py"), Path("/srv/py")])
        self.assertEqual(roots[2:], [Path(p) for p in machine_defaults.DEFAULT_PYTHON_ROOTS])
        self.assertEqual(machine_defaults.python_roots({}), [Path(p) for p in machine_defaults.DEFAULT_PYTHON_ROOTS])

    def test_system32_follows_system_root(self):
        """A Windows folder on another drive is named right; the default only fills an unset variable."""
        self.assertEqual(str(machine_defaults.system32({"SystemRoot": "E:\\Win"})), "E:\\Win\\System32")
        self.assertEqual(str(machine_defaults.system32({})), machine_defaults.DEFAULT_SYSTEM_ROOT + "\\System32")


if __name__ == "__main__":
    unittest.main()
