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

import io  # noqa: E402
import json  # noqa: E402
import re  # noqa: E402
import tempfile  # noqa: E402
import unittest  # noqa: E402
import zipfile  # noqa: E402
from unittest import mock  # noqa: E402

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "commands"))
import cmd_check  # noqa: E402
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
            "extension/out/extension.js": "const a = '%LOCALAPPDATA%'; // file:///x",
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

    def test_icon_font_passes(self):
        """The three icon font files ship; the rest of the package does not."""
        self.assertEqual(self._problems({
            "extension/node_modules/@vscode/codicons/dist/codicon.css": "",
            "extension/node_modules/@vscode/codicons/dist/codicon.ttf": "",
            "extension/node_modules/@vscode/codicons/LICENSE": "",
        }), [])
        self.assertEqual(len(self._problems({"extension/node_modules/@vscode/codicons/dist/codicon.html": ""})), 1)

    def test_only_the_bundle_ships_as_extension_code(self):
        """The one bundle passes; the unbundled out/src tree and its source map are refused and not listed."""
        self.assertEqual(self._problems({"extension/out/extension.js": ""}), [])
        for name in ("extension/out/src/extension.js", "extension/out/src/screens/tabs/overview.js",
                     "extension/out/src/siblings/capture.js", "extension/out/extension.js.map"):
            self.assertEqual(len(self._problems({name: ""})), 1, name)
        lines = (cmd_package.EXTENSION / ".vscodeignore").read_text(encoding="utf-8").splitlines()
        self.assertIn("!out/extension.js", lines)
        self.assertFalse([l for l in lines if l.startswith("!out/src")], "out/src must not be listed")

    def test_bundle_is_the_manifest_main_and_the_script_writes_it(self):
        """package.json main, the bundle script's outfile and cmd_package.BUNDLE name one file."""
        manifest = json.loads((cmd_package.EXTENSION / "package.json").read_text(encoding="utf-8"))
        self.assertEqual("extension/" + manifest["main"].removeprefix("./"), cmd_package.BUNDLE)
        script = manifest["scripts"][cmd_package.BUNDLE_SCRIPT]
        self.assertIn("--outfile=" + manifest["main"].removeprefix("./"), script)
        # vscode is provided by the host, never bundled.
        self.assertIn("--external:vscode", script)

    def test_translated_manifest_text_ships(self):
        """Fix: package.nls.fr.json was on neither list, so the French manifest text never shipped."""
        lines = (cmd_package.EXTENSION / ".vscodeignore").read_text(encoding="utf-8").splitlines()
        self.assertIn("!package.nls.*.json", lines)
        # Every translated manifest file in the extension passes the built-file check.
        for path in sorted(cmd_package.EXTENSION.glob("package.nls.*.json")):
            self.assertEqual(self._problems({"extension/" + path.name: ""}), [], path.name)
        # A name that is not a language file is still refused.
        self.assertEqual(len(self._problems({"extension/package.nls.json.bak": ""})), 1)

    def test_third_party_notices_ship_with_the_tool(self):
        """Fix: the flag pictures shipped without their MIT notice, a name the suffix rule never took."""
        lines = (cmd_package.EXTENSION / ".vscodeignore").read_text(encoding="utf-8").splitlines()
        for name in cmd_package.TOOL_NOTICES:
            self.assertTrue(cmd_package.shippable(name), name)
            self.assertIn(f"!tool/{name}", lines)
            self.assertTrue((cmd_package.REPO / name).is_file(), name)
        # Only the named notice: another suffix-less file in the same folder stays out.
        self.assertFalse(cmd_package.shippable("dashboard/flags/NOTES"))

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
        example = drive + sep + "x" + sep + "run"
        real = drive + sep + "src" + sep + "contacts"
        self.assertEqual(self._problems({"extension/tool/scripts/a.py": example}), [])
        # WS19 task 3: the development PC's scratch folder is no longer an accepted example.
        self.assertEqual(len(self._problems({"extension/tool/scripts/a.py": drive + sep + "tmp" + sep + "run"})), 1)
        self.assertEqual(len(self._problems({"extension/readme.md": example})), 1)
        # A real path after an accepted one is still found.
        self.assertEqual(len(self._problems({"extension/tool/scripts/a.py": example + "\n" + real})), 1)
        # A longer name that merely starts like an example is not accepted.
        self.assertEqual(len(self._problems({"extension/tool/scripts/a.py": drive + sep + "xyz"})), 1)

    def test_machine_defaults_file_alone_may_hold_drive_paths(self):
        """The setting-defaults file is exempt from the drive-path rule; the same text elsewhere is not."""
        # Built from parts so this file holds no text a secret scan would stop on.
        text = "d" + ":" + "\\\\" + "tmp"
        name = "extension/tool/" + cmd_package.TOOL_PATH_DEFAULTS_FILE
        self.assertEqual(self._problems({name: text}), [])
        self.assertEqual(len(self._problems({"extension/tool/scripts/.shared/other.py": text})), 1)
        # Only the drive-path rule is lifted: a secret in that file still refuses the package.
        self.assertEqual(len(self._problems({name: "BEGIN RSA " + "PRIVATE KEY"})), 1)

    def test_user_name_is_refused_inside_the_tool(self):
        """The tool exemption covers example paths only."""
        self.assertEqual(len(self._problems({"extension/tool/scripts/a.py": "by SomeUser"})), 1)

    def test_generic_account_name_counts_only_in_a_home_path(self):
        """Fix: accounts named root, build or user were refused for ordinary words."""
        for user in ("root", "build", "user"):
            prose = f"Run {user}.py; the {user} step, scripts/{user}/x and https://example.com/{user}/y."
            self.assertEqual(cmd_package.text_problems("a", prose, user), [], user)
            # Built from parts so this file holds no text a path scan would stop on.
            for path in ("/home/" + user + "/x", "/Users/" + user, "\\\\Users\\\\" + user + "\\\\x",
                         "~" + user + "/.ssh"):
                self.assertEqual(cmd_package.text_problems("a", path, user), ["a: this machine's user name"], path)
            # A longer folder name is another account.
            self.assertEqual(cmd_package.text_problems("a", "/home/" + user + "er2", user), [], user)

    def test_other_account_names_are_still_refused_as_words(self):
        """The generic list weakens nothing for a name that is not on it, prose included."""
        self.assertNotIn("someuser", cmd_package.GENERIC_USERS)
        self.assertEqual(cmd_package.text_problems("a", "by SomeUser", "someuser"), ["a: this machine's user name"])

    def test_vsce_is_told_not_to_rewrite_links(self):
        """Fix: vsce rewrote "#12" and relative links, so the packaged changelog differed from the root."""
        args = cmd_package.vsce_args("node", "x.vsix")
        self.assertIn("--no-rewrite-relative-links", args)
        self.assertEqual(args[-2:], ["--out", "x.vsix"])

    def test_readme_links_need_no_rewriting(self):
        """With rewriting off, a relative README link or image would be broken on the Marketplace."""
        text = (cmd_package.EXTENSION / "README.md").read_text(encoding="utf-8")
        # Inline links and images, reference definitions, and raw HTML attributes.
        targets = [next(filter(None, m)) for m in re.findall(
            r"\]\(\s*([^)\s]+)|^\s*\[[^\]]+\]:\s*(\S+)|(?:src|href|srcset)=[\"']([^\"']+)", text, re.MULTILINE)]
        self.assertTrue(targets)
        for target in targets:
            self.assertTrue(target.startswith(("https://", "#")), target)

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
        for name in ("extension/out/test/unit/a.test.js", "extension/out/extension.js.map", "extension/CLAUDE.md"):
            self.assertEqual(len(self._problems({name: ""})), 1, name)

    def test_paths_secrets_and_user_name_are_refused(self):
        """A drive path, a key shape and the account name are each reported."""
        # Built from parts so this file holds no text a secret scan would stop on.
        for text in ("d:" + "\\\\src\\\\thing", "C:" + "/Users/x", "sk-" + "a" * 24, "by SomeUser"):
            self.assertEqual(len(self._problems({"extension/readme.md": text})), 1, text)


class StartGuardTests(unittest.TestCase):
    """The two guards that the packaged extension can start: requires resolve, activation reported."""

    MANIFEST = '{"publisher": "p", "name": "n", "main": "./out/extension.js"}'

    def _unresolved(self, files: dict[str, str]) -> list[str]:
        """Zip *files* and return the bundle problems of the package."""
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "x.vsix"
            with zipfile.ZipFile(path, "w") as archive:
                for name, text in files.items():
                    archive.writestr(name, text)
            return cmd_package.unresolved_requires(path)

    def test_a_clean_bundle_passes(self):
        """main on the bundle, Node built-ins and vscode required, tool JavaScript and the icon font ignored."""
        self.assertEqual(self._unresolved({
            "extension/package.json": self.MANIFEST,
            "extension/out/extension.js": "const fs = require('fs'); require(\"vscode\");",
            "extension/tool/dashboard/app.js": "require('./not-node');",
            "extension/node_modules/@vscode/codicons/dist/x.js": "",
        }), [])

    def test_missing_bundle_is_refused(self):
        """Deliberate break: main names a file the package does not hold."""
        problems = self._unresolved({"extension/package.json": self.MANIFEST})
        self.assertEqual(len(problems), 2, problems)
        self.assertIn("main", problems[0])
        self.assertIn("bundle is missing", problems[1])

    def test_main_on_another_file_is_refused(self):
        """main resolving to a file that exists but is not the bundle would activate unbundled code."""
        problems = self._unresolved({
            "extension/package.json": '{"main": "./out/src/extension.js"}',
            "extension/out/src/extension.js": "",
            "extension/out/extension.js": "",
        })
        self.assertTrue(any("not the bundle" in p for p in problems), problems)
        self.assertTrue(any("outside the bundle" in p for p in problems), problems)

    def test_stray_out_src_file_is_refused(self):
        """Deliberate break: an out/src file shipping beside the bundle."""
        problems = self._unresolved({
            "extension/package.json": self.MANIFEST,
            "extension/out/extension.js": "",
            "extension/out/src/suiteHost.js": "",
        })
        self.assertEqual(problems, ["extension/out/src/suiteHost.js: extension code outside the bundle"])

    def test_external_relative_require_is_refused(self):
        """Deliberate break: the bundler left a relative require (the 0.2.1 failure shape), reported with its line."""
        problems = self._unresolved({
            "extension/package.json": self.MANIFEST,
            "extension/out/extension.js": '"use strict";\nconst c = require("./siblings/capture");\nrequire("../../../outside");',
        })
        self.assertEqual(problems, [
            "extension/out/extension.js:2: require('./siblings/capture') escapes the package",
            "extension/out/extension.js:3: require('../../../outside') escapes the package",
        ])

    def test_activation_report(self):
        """Activation error, inactive, an unregistered command and a tab that failed are each named."""
        tabs = ["overview", "translate"]
        ok = {"found": True, "active": True, "error": None, "missingCommands": [], "tabs": {"overview": "ok", "translate": "ok"}}
        self.assertEqual(cmd_package.activation_report(ok, "p.n", tabs), [])
        failed = {"found": True, "active": False, "error": "Error: Cannot find module './siblings/capture'\n  at x", "tabs": {}}
        self.assertEqual(cmd_package.activation_report(failed, "p.n", tabs),
                         ["p.n failed to activate: Error: Cannot find module './siblings/capture'"])
        self.assertEqual(cmd_package.activation_report({"found": False}, "p.n", tabs), ["p.n was not installed in the throwaway profile"])
        partial = dict(ok, missingCommands=["p.cmd"], tabs={"overview": "ok", "translate": "boom"})
        self.assertEqual(len(cmd_package.activation_report(partial, "p.n", tabs)), 2)

    def test_host_log_activation_line_is_found(self):
        """Only the activation failure line of this extension is a problem in the host log."""
        with tempfile.TemporaryDirectory() as tmp:
            log = Path(tmp) / "logs" / "1" / "window1" / "exthost" / "exthost.log"
            log.parent.mkdir(parents=True)
            log.write_text("[info] ExtensionService#_doActivateExtension p.n\n"
                           "[error] Activating extension p.n failed due to an error:\n"
                           "[error] other.ext failed\n", encoding="utf-8")
            found = cmd_package.host_log_problems(Path(tmp), "p.n")
        self.assertEqual(len(found), 1)
        self.assertIn("Activating extension p.n failed", found[0])


class RequiredFilesTests(unittest.TestCase):
    """The .vsix must hold the manifest, README and the changelog copied from the root."""

    ROOT = b"# Changelog\n\n## Unreleased\n\n- a\n"

    def _missing(self, names: list[str], packaged: bytes = ROOT) -> list[str]:
        """Zip *names* (the changelog holding *packaged*) and return missing_required's problems."""
        with tempfile.TemporaryDirectory() as tmp:
            source = Path(tmp) / "CHANGELOG.md"
            source.write_bytes(self.ROOT)
            path = Path(tmp) / "x.vsix"
            with zipfile.ZipFile(path, "w") as archive:
                for name in names:
                    archive.writestr(name, packaged if name == cmd_package.PACKAGED_CHANGELOG else b"")
            return cmd_package.missing_required(path, source)

    def test_all_present_passes(self):
        """A package with the three required files has no problem."""
        self.assertEqual(self._missing(list(cmd_package.REQUIRED)), [])

    def test_missing_changelog_is_refused(self):
        """A package built without the vscode:prepublish copy step names the changelog."""
        found = self._missing(["extension/package.json", "extension/readme.md"])
        self.assertEqual(found, ["extension/changelog.md: missing from the package"])

    def test_changelog_that_differs_from_the_root_is_refused(self):
        """A stale copy, even one differing only in line endings, is not the root file."""
        expected = ["extension/changelog.md: differs from the root CHANGELOG.md"]
        for packaged in (b"# Changelog\n", self.ROOT.replace(b"\n", b"\r\n")):
            self.assertEqual(self._missing(list(cmd_package.REQUIRED), packaged), expected, packaged)

    def test_prepublish_runs_the_one_copy_script(self):
        """vsce runs vscode:prepublish before packaging; it must call the changelog copy script."""
        manifest = json.loads((cmd_package.EXTENSION / "package.json").read_text(encoding="utf-8"))
        self.assertEqual(manifest["scripts"]["vscode:prepublish"], "node tools/changelog.js")
        lines = (cmd_package.EXTENSION / ".vscodeignore").read_text(encoding="utf-8").splitlines()
        self.assertIn("!CHANGELOG.md", lines)


class OutputLocationTests(unittest.TestCase):
    """Where main() leaves the .vsix; Node, git and every check are replaced by fakes."""

    NAME = "saropa-translate-9.9.9.vsix"

    def _package(self, content: list[str], start: list[str], missing: tuple[str, ...] = ()) -> tuple[int, bool, bool, str]:
        """Run main() in a temp repo; *content* and *start* are the two checks' problems.

        Returns the exit code, whether the file is at the root and in extension/, and the output.
        """
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            extension = repo / "extension"
            extension.mkdir()
            (extension / "package.json").write_text('{"version": "9.9.9"}', encoding="utf-8")
            (repo / "LICENSE").write_text("x", encoding="utf-8")
            # An older file of the same name must not survive as this run's result.
            (repo / self.NAME).write_bytes(b"stale")

            def run(args: list[str], _env: dict[str, str]) -> int:
                """Stand in for npm test, the bundle step and vsce; vsce writes the zip inside extension/."""
                if args[1:3] == ["run", cmd_package.BUNDLE_SCRIPT]:
                    # The bundle step must leave the one shipped file where main() looks for it.
                    (extension / "out").mkdir(exist_ok=True)
                    (extension / "out" / "extension.js").write_text("", encoding="utf-8")
                if "--out" in args:
                    # The stale root file is gone before the build starts.
                    self.assertFalse((repo / self.NAME).exists())
                    with zipfile.ZipFile(extension / args[-1], "w") as archive:
                        archive.writestr("extension/package.json", "{}")
                return 0

            with mock.patch.multiple(cmd_package, REPO=repo, EXTENSION=extension, TOOL=extension / "tool",
                                     VSCE=repo / "LICENSE", _run=run,
                                     tracked_files=mock.Mock(return_value=[]),
                                     copy_tool=mock.Mock(return_value=0),
                                     missing_required=mock.Mock(return_value=content),
                                     check_vsix=mock.Mock(return_value=[]),
                                     build_service=mock.Mock(return_value=None),
                                     verify_vsix=mock.Mock(return_value=start)), \
                    mock.patch.object(cmd_package.shutil, "which", side_effect=lambda n: None if n in missing else "tool"), \
                    mock.patch.object(cmd_package.l10n_bundle, "refresh", return_value=("current", "")), \
                    mock.patch("sys.stdout", new_callable=io.StringIO) as out, \
                    mock.patch("sys.stderr", new_callable=io.StringIO) as err:
                code = cmd_package.main()
                self.service_built = cmd_package.build_service.called
            self.stderr = err.getvalue()
            return code, (repo / self.NAME).exists(), (extension / self.NAME).exists(), out.getvalue()

    def test_clean_package_is_moved_to_the_root(self):
        """The file ends at the root only, and the printed line measures it there."""
        code, at_root, in_extension, out = self._package([], [])
        self.assertEqual((code, at_root, in_extension), (0, True, False), out)
        self.assertRegex(out.splitlines()[-1], re.escape(self.NAME) + r" \(\d+ bytes\)$")
        self.assertNotIn(str(Path("extension") / self.NAME), out)

    def test_package_without_dart_is_made_without_the_service(self):
        """No Dart SDK: a warning, no service build, and the package is still made."""
        code, at_root, _, out = self._package([], [], missing=("dart",))
        self.assertEqual((code, at_root), (0, True), out + self.stderr)
        self.assertFalse(self.service_built)
        self.assertIn("WARNING: the Dart SDK", self.stderr)
        code, _, _, _ = self._package([], [])
        self.assertEqual(code, 0)
        self.assertTrue(self.service_built)

    def test_refused_package_never_reaches_the_root(self):
        """Either check refusing leaves no file in either place, the stale one included."""
        for content, start in ((["leak"], []), ([], ["does not activate"])):
            self.assertEqual(self._package(content, start)[:3], (1, False, False), (content, start))


class ServiceTests(unittest.TestCase):
    """The compiled translation memory service: what ships, what the scan forgives, and the build step."""

    def _problems(self, files: dict[str, bytes | str], repo: Path) -> list[str]:
        """Zip *files* and return the check's problems for it, as built in *repo*."""
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "x.vsix"
            with zipfile.ZipFile(path, "w") as archive:
                for name, data in files.items():
                    archive.writestr(name, data)
            return cmd_package.check_vsix(path, "someuser", repo)

    def test_service_files_pass_and_others_beside_them_are_refused(self):
        """The program and its libraries ship; anything else in the build folder does not."""
        for name in ("tm/build/bundle/bin/saropa_tm", "tm/build/bundle/bin/saropa_tm.exe",
                     "tm/build/bundle/lib/sqlite3.dll", "tm/build/bundle/lib/libsqlite3.so",
                     "tm/build/bundle/lib/libdartaotsaropa_tm.dylib"):
            self.assertTrue(cmd_package.service_file(name), name)
        for name in ("tm/build/bundle/bin/other.exe", "tm/build/bundle/lib/x.pdb", "tm/lib/src/store.dart",
                     "tm/build/bundle/lib/../bin/saropa_tm"):
            self.assertFalse(cmd_package.service_file(name), name)
        # An absolute repo path: on Windows Path("/r") has no drive, so it is relative and as_uri() refuses it.
        problems = self._problems({"extension/tool/tm/build/bundle/lib/x.pdb": b"x"},
                                  Path(tempfile.gettempdir()) / "r")
        self.assertEqual(problems, ["extension/tool/tm/build/bundle/lib/x.pdb: not on the allowlist"])

    def test_vscodeignore_lists_the_service(self):
        """Every file kind the check allows is also picked by .vscodeignore, or vsce would leave it out."""
        lines = (cmd_package.EXTENSION / ".vscodeignore").read_text(encoding="utf-8").splitlines()
        for line in ("!tool/tm/build/bundle/bin/saropa_tm", "!tool/tm/build/bundle/bin/saropa_tm.exe",
                     "!tool/tm/build/bundle/lib/*.dll", "!tool/tm/build/bundle/lib/*.so",
                     "!tool/tm/build/bundle/lib/*.dylib"):
            self.assertIn(line, lines)

    def test_the_build_uri_and_library_drive_paths_are_forgiven_but_names_and_secrets_are_not(self):
        """The entry script's URI on this PC is removed; the user name elsewhere and a key still refuse."""
        repo = Path(tempfile.gettempdir()) / "someuser" / "saropa_translate"
        uri = Path(repo, *cmd_package.SERVICE_ENTRY).as_uri()
        name = "extension/tool/tm/build/bundle/lib/libdartaotsaropa_tm.so"
        self.assertEqual(self._problems({name: b"\x00" + uri.encode() + b"\x00C:\\a\\_work\\sqlite.pdb"}, repo), [])
        self.assertEqual(self._problems({name: b"/home/someuser/x"}, repo), [f"{name}: this machine's user name"])
        self.assertEqual(self._problems({name: b"sk-" + b"a" * 30}, repo), [f"{name}:1: API key"])
        # The forgiveness is the service's only: the same drive path in a tool script still refuses.
        script = "extension/tool/scripts/x.py"
        self.assertEqual(self._problems({script: "p = 'C:\\a\\_work'"}, repo), [f"{script}:1: drive path"])

    def test_build_needs_dart(self):
        """Without the SDK the step says so and builds nothing."""
        with mock.patch.object(cmd_package.shutil, "which", return_value=None):
            self.assertIn("Dart SDK", cmd_package.build_service(Path("/r"), Path("/t"), {}))

    def test_build_runs_dart_build_cli_and_checks_what_it_wrote(self):
        """pub get only when needed, then dart build cli into the tool copy; a missing program or a stray fails."""
        program = "saropa_tm.exe" if sys.platform == "win32" else "saropa_tm"
        with tempfile.TemporaryDirectory() as tmp:
            repo, tool = Path(tmp) / "repo", Path(tmp) / "tool"
            (repo / "tm").mkdir(parents=True)
            (repo / "tm" / "pubspec.yaml").write_text("name: saropa_tm\n", encoding="utf-8")
            calls: list[list[str]] = []

            def fake(write: list[str]):
                """A subprocess.run that records the command and, for the build, writes *write*."""
                def run(args, cwd, env, check):
                    calls.append(args[1:3])
                    if args[1] == "build":
                        out = Path(args[args.index("--output") + 1])
                        for rel in write:
                            (out / rel).parent.mkdir(parents=True, exist_ok=True)
                            (out / rel).write_bytes(b"")
                    return mock.Mock(returncode=0)
                return run

            with mock.patch.object(cmd_package.shutil, "which", return_value="dart"):
                with mock.patch.object(cmd_package.subprocess, "run", fake([f"bundle/bin/{program}", "bundle/lib/sqlite3.dll"])):
                    self.assertIsNone(cmd_package.build_service(repo, tool, {}))
                self.assertEqual(calls, [["pub", "get"], ["build", "cli"]])
                self.assertTrue((tool / "tm" / "build" / "bundle" / "bin" / program).is_file())
                # With the packages fetched, pub get is not run again.
                (repo / "tm" / ".dart_tool").mkdir()
                (repo / "tm" / ".dart_tool" / "package_config.json").write_text("{}", encoding="utf-8")
                calls.clear()
                with mock.patch.object(cmd_package.subprocess, "run", fake([])):
                    self.assertIn("wrote no", cmd_package.build_service(repo, tool, {}))
                self.assertEqual(calls, [["build", "cli"]])
                with mock.patch.object(cmd_package.subprocess, "run", fake([f"bundle/bin/{program}", "bundle/x.txt"])):
                    self.assertIn("tm/build/bundle/x.txt", cmd_package.build_service(repo, tool, {}))


class CheckChangelogTests(unittest.TestCase):
    """``build.py check`` runs the packaging text scan on the root changelog."""

    def _check(self, text: str) -> tuple[int, str]:
        """Write *text* as a changelog and return cmd_check's problem count and output."""
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "CHANGELOG.md"
            path.write_text(text, encoding="utf-8")
            with mock.patch("sys.stdout", new_callable=io.StringIO) as out:
                count = cmd_check.check_changelog(path, "someuser")
        return count, out.getvalue()

    def test_clean_changelog_passes(self):
        """An open section with ordinary text and URLs has no problem."""
        self.assertEqual(self._check("## [0.2.3] - Unreleased\n\nSee https://example.com/x\n")[0], 0)

    def test_forbidden_text_is_refused_without_echoing_it(self):
        """A drive path, a key shape and the account name are each reported; the key is not printed."""
        # Built from parts so this file holds no text a secret scan would stop on.
        key = "sk-" + "a" * 24
        for text in ("d:" + "\\\\src\\\\thing", key, "by SomeUser"):
            count, out = self._check("## Unreleased\n\n- " + text + "\n")
            self.assertEqual(count, 1, out)
            self.assertNotIn(key, out)

    def test_unreadable_open_heading_is_refused(self):
        """A heading publish.py cannot read fails the check."""
        self.assertEqual(self._check("## [Next] - Unreleased\n\n- a\n")[0], 1)

    def test_log_link_for_another_version_is_refused(self):
        """A section whose [log] link names another version fails the check and prints the fix."""
        count, out = self._check("## [0.2.3] - Unreleased\n\nNew. [log](https://saropa.com/developers/"
                                 "saropa-translate/changelog/0.x/#v0-2-2)\n")
        self.assertEqual(count, 1, out)
        self.assertIn("#v0-2-3", out)


if __name__ == "__main__":
    unittest.main()
