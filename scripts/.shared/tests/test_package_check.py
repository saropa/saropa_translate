"""Tests for the .vsix content check of ``build.py package`` (``commands/cmd_package.py``).

Synthetic zip files and copies in temp folders; the real tool files are listed with git
and read from the checkout. No Node, no packaging, no network.
"""
from __future__ import annotations

import sys
from pathlib import Path

# Cache isolation first (repo rule), though the package check touches no cache.
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "i18n" / "tests"))
import _isolation  # noqa: E402,F401

import tempfile  # noqa: E402
import unittest  # noqa: E402
import zipfile  # noqa: E402

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "commands"))
import cmd_package  # noqa: E402


class CheckVsixTests(unittest.TestCase):
    """What the package step accepts and what it refuses."""

    def _problems(self, files: dict[str, str]) -> list[str]:
        """Zip *files* and return the check's problems for it."""
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "x.vsix"
            with zipfile.ZipFile(path, "w") as archive:
                for name, text in files.items():
                    archive.writestr(name, text)
            return cmd_package.check_vsix(path, "someuser")

    def test_shipped_files_pass(self):
        """Allowed names with ordinary text, URLs and environment names are clean."""
        self.assertEqual(self._problems({
            "extension/package.json": '{"url": "https://github.com/x/y.git"}',
            "extension/out/src/extension.js": "const a = '%LOCALAPPDATA%'; // file:///x",
        }), [])

    def test_icon_files_pass_and_icon_source_is_refused(self):
        """The two icon files ship; the app SVG they are rendered from does not."""
        self.assertEqual(self._problems({
            "extension/media/icon.png": "",
            "extension/media/saropa-translate-activitybar.svg": "",
        }), [])
        self.assertEqual(len(self._problems({"extension/media/saropa-translate-app.svg": ""})), 1)

    def test_walkthrough_pages_pass_and_are_listed(self):
        """The Get Started pages ship, translated copies too; other notes in media do not."""
        self.assertEqual(self._problems({
            "extension/media/walkthrough/overview.md": "",
            "extension/media/walkthrough/overview.pt-br.md": "",
        }), [])
        self.assertEqual(len(self._problems({"extension/media/notes.md": ""})), 1)
        lines = (cmd_package.EXTENSION / ".vscodeignore").read_text(encoding="utf-8").splitlines()
        self.assertIn("!media/walkthrough/*.md", lines)

    def test_screen_folders_and_icon_font_pass(self):
        """The compiled screen folders and the three icon font files ship; the rest of the package does not."""
        self.assertEqual(self._problems({
            "extension/out/src/screens/tabs/overview.js": "",
            "extension/out/src/checks/kinds/prereq.js": "",
            "extension/node_modules/@vscode/codicons/dist/codicon.css": "",
            "extension/node_modules/@vscode/codicons/dist/codicon.ttf": "",
            "extension/node_modules/@vscode/codicons/LICENSE": "",
        }), [])
        self.assertEqual(len(self._problems({"extension/node_modules/@vscode/codicons/dist/codicon.html": ""})), 1)

    def test_services_folder_passes(self):
        """The third compiled subfolder ships too, nested files included."""
        self.assertEqual(self._problems({
            "extension/out/src/services/render.js": "",
            "extension/out/src/screens/protocol.js": "",
        }), [])

    def test_bundled_tool_files_pass(self):
        """Tool code, catalogs, pages and the benchmark set ship."""
        self.assertEqual(self._problems({
            "extension/tool/scripts/translate.py": "",
            "extension/tool/scripts/.shared/hub/l10n/locales/en/daemon.json": "",
            "extension/tool/dashboard/index.html": "",
            "extension/tool/dashboard/js/screens/kit.js": "",
            "extension/tool/dashboard/css/tokens.css": "",
            "extension/tool/bench/sets/round1.jsonl": "",
        }), [])

    def test_private_tool_files_are_refused(self):
        """Caches, tests, notes, reports and anything outside the two folders never ship."""
        for name in (
            "scripts/.shared/i18n/.cache/mt_strings.json",
            "scripts/.shared/hub/tests/test_x.py",
            "scripts/.shared/__pycache__/launch.pyc",
            "scripts/.env",
            "scripts/README.md",
            "dashboard/reports/audit.json",
            "research/notes.py",
            "bugs/qa_queue/a.json",
            "reports/a.json",
            "bench/sets/other.jsonl",
            "scripts/../research/a.py",
        ):
            self.assertFalse(cmd_package.shippable(name), name)
            self.assertEqual(len(self._problems({"extension/tool/" + name: ""})), 1, name)

    def test_example_paths_pass_only_inside_the_tool(self):
        """Documented example paths are accepted in tool files; other drive paths are not."""
        # Built from parts so this file holds no text a secret scan would stop on.
        drive, sep = "d" + ":", "\\\\"
        example = drive + sep + "tmp" + sep + "run"
        real = drive + sep + "src" + sep + "contacts"
        self.assertEqual(self._problems({"extension/tool/scripts/a.py": example}), [])
        self.assertEqual(len(self._problems({"extension/readme.md": example})), 1)
        # A real path after an accepted one is still found.
        self.assertEqual(len(self._problems({"extension/tool/scripts/a.py": example + "\n" + real})), 1)
        # A longer name that merely starts like an example is not accepted.
        self.assertEqual(len(self._problems({"extension/tool/scripts/a.py": drive + sep + "xyz"})), 1)

    def test_user_name_is_refused_inside_the_tool(self):
        """The tool exemption covers example paths only."""
        self.assertEqual(len(self._problems({"extension/tool/scripts/a.py": "by SomeUser"})), 1)

    def test_copy_takes_only_shippable_files_and_replaces_a_stale_copy(self):
        """The copy holds the wanted files, ignores itself in git and drops old leftovers."""
        with tempfile.TemporaryDirectory() as tmp:
            repo, dest = Path(tmp) / "repo", Path(tmp) / "tool"
            wanted = ["scripts/translate.py", "dashboard/index.html"]
            unwanted = ["scripts/.shared/tests/test_a.py", "scripts/notes.md"]
            for name in wanted + unwanted:
                (repo / name).parent.mkdir(parents=True, exist_ok=True)
                (repo / name).write_text("x", encoding="utf-8")
            dest.mkdir()
            (dest / "stale.py").write_text("x", encoding="utf-8")
            # A listed file that is gone from disk is skipped, not an error.
            count = cmd_package.copy_tool(repo, dest, wanted + unwanted + ["scripts/deleted.py"])
            self.assertEqual(count, len(wanted))
            files = sorted(p.relative_to(dest).as_posix() for p in dest.rglob("*") if p.is_file())
            # The bundle marker is added by the copy, so the bundled tool writes outside the extension.
            self.assertEqual(files, sorted(wanted + [".gitignore", "scripts/.shared/bundled.json"]))

    def test_vscodeignore_lists_every_bundled_suffix(self):
        """A suffix the copy takes but .vscodeignore omits would be missing from the .vsix."""
        lines = (cmd_package.EXTENSION / ".vscodeignore").read_text(encoding="utf-8").splitlines()
        for suffix in cmd_package.TOOL_SUFFIXES:
            self.assertIn(f"!tool/scripts/**/*{suffix}", lines)
        for name in cmd_package.TOOL_DATA:
            self.assertIn(f"!tool/{name}", lines)

    def test_the_real_tool_files_pass_the_check(self):
        """Every tracked file the copy would take is clean, so packaging cannot be refused for them."""
        # The real copy step into a temp folder; no packaging.
        with tempfile.TemporaryDirectory() as tmp:
            dest = Path(tmp) / "tool"
            cmd_package.copy_tool(cmd_package.REPO, dest, cmd_package.tracked_files(cmd_package.REPO))
            files = {"extension/tool/" + p.relative_to(dest).as_posix(): p.read_text(encoding="utf-8", errors="replace")
                     for p in dest.rglob("*") if p.is_file() and p.name != ".gitignore"}
        self.assertIn("extension/tool/bench/sets/round1.jsonl", files)
        self.assertIn("extension/tool/scripts/translate.py", files)
        self.assertIn("extension/tool/dashboard/index.html", files)
        self.assertEqual(self._problems(files), [])

    def test_unlisted_file_is_refused(self):
        """Tests, source maps and private notes are not on the allowlist."""
        for name in ("extension/out/test/unit/a.test.js", "extension/out/src/a.js.map", "extension/CLAUDE.md"):
            self.assertEqual(len(self._problems({name: ""})), 1, name)

    def test_paths_secrets_and_user_name_are_refused(self):
        """A drive path, a key shape and the account name are each reported."""
        # Built from parts so this file holds no text a secret scan would stop on.
        for text in ("d:" + "\\\\src\\\\thing", "C:" + "/Users/x", "sk-" + "a" * 24, "by SomeUser"):
            self.assertEqual(len(self._problems({"extension/readme.md": text})), 1, text)


if __name__ == "__main__":
    unittest.main()
