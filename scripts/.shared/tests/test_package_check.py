"""Tests for the .vsix content check of ``build.py package`` (``commands/cmd_package.py``).

Synthetic zip files in a temp folder only: no Node, no packaging, no network.
"""
from __future__ import annotations

import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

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
