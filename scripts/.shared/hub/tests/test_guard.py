"""``guard``: the commit check in real, temporary git repositories.

This file does not import ``_hub_env``: the command asks git where the hook
is, and the check is only proven by a real ``git commit`` that runs it. The
hub suite runs each file in its own process; in a shared process another
file's ``_hub_env`` has already blocked processes, so each repository test
lifts that block for itself only and puts it back afterwards.
Every repository, the tool's data folder and git's global config live in a
temporary folder; no hook is ever installed anywhere else. The only processes
started are git, the hook's ``sh`` and ``catalog_check`` (no model, no network).
"""
from __future__ import annotations

import contextlib
import io
import json
import os
import shlex
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

# Cache isolation first (repo rule).
_SHARED = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(_SHARED / "i18n" / "tests"))
import _isolation  # noqa: E402,F401

sys.path.insert(0, str(_SHARED))
sys.path.insert(0, str(_SHARED / "hub" / "tests" / "fixtures" / "write"))
import write_project as wp  # noqa: E402

from hub import cli  # noqa: E402
from hub.engines.gate import _target_paths  # noqa: E402
from hub.guard import hookfiles, service, tool_file  # noqa: E402
from hub.settings import paths, register  # noqa: E402

ENGLISH = {"a": "Open {0}", "b": "Save"}
GOOD = {"a": "Öffnen {0}", "b": "Speichern"}
# The placeholder is lost: catalog_check must stop this commit.
BROKEN = {"a": "Öffnen", "b": "Speichern"}
FIXTURES = _SHARED.parents[1] / "extension" / "test" / "fixtures" / "screens"
BUNDLE_DE = wp.PATTERN.replace("{file_tag}", "de")


@unittest.skipUnless(shutil.which("git"), "needs git")
class _Base(unittest.TestCase):
    """A temporary repository holding one approved project."""

    # Where the project sits in the repository; "." is the root.
    SUB = "."

    def setUp(self):
        """Isolated git config and data folder, a repository, a registered and approved project."""
        # Fix: _hub_env, imported by any other file in this process, replaces
        # subprocess.Popen for the whole process, so every git call here raised.
        # Resolved at run time because that import may come after this file's.
        # Registered first, so the block returns even if the rest of setUp fails.
        hub_env = sys.modules.get("_hub_env")
        if hub_env is not None:
            real = mock.patch.object(subprocess, "Popen", hub_env.REAL_POPEN)
            real.start()
            self.addCleanup(real.stop)
        self._tmp = tempfile.TemporaryDirectory(prefix="saropa guard ", ignore_cleanup_errors=True)
        self.tmp = Path(self._tmp.name).resolve()
        self.data = self.tmp / "data"
        config = self.tmp / "gitconfig"
        config.write_text("[user]\n name = t\n email = t@example.invalid\n[core]\n autocrlf = false\n",
                          encoding="utf-8")
        # The developer's own git config (a global core.hooksPath) must not reach these repositories.
        # The check script falls back to these folders, so they point into the temporary folder, never at the tool
        # records of this PC.
        self.local = self.tmp / "local"
        home = str(self.tmp / "home")
        env = {"GIT_CONFIG_GLOBAL": str(config), "GIT_CONFIG_NOSYSTEM": "1", paths.SETTINGS_ENV: str(self.data),
               "LOCALAPPDATA": str(self.local), "HOME": home, "USERPROFILE": home,
               "OLLAMA_MODELS": str(self.tmp / "models")}
        patch = mock.patch.dict(os.environ, env)
        patch.start()
        self.addCleanup(patch.stop)
        self.addCleanup(self._tmp.cleanup)
        self.top = self.tmp / "repo"
        self.top.mkdir()
        self.git("init", "-q")
        self.root = self.top / self.SUB
        self.root.mkdir(parents=True, exist_ok=True)
        self.make_project(self.root, "app")

    def make_project(self, root: Path, name: str, approve: bool = True) -> None:
        """A clean synthetic project at *root*, registered as *name*."""
        made = wp.make_project(self.tmp / "scratch" / name, ENGLISH, {"de": GOOD}, name=name)
        shutil.copytree(made.root, root, dirs_exist_ok=True)
        register.add(self.data, root, name)
        if approve:
            register.set_approval(self.data, name, True)

    def git(self, *args: str, cwd: Path | None = None, check: bool = True) -> subprocess.CompletedProcess:
        """One git command in the test repository."""
        done = subprocess.run(["git", *args], cwd=str(cwd or self.top), capture_output=True, check=False)
        if check:
            self.assertEqual(done.returncode, 0, done.stderr.decode("utf-8", "replace"))
        return done

    def guard(self, *args: str, folder: Path | None = None) -> tuple[int, dict | None, str]:
        """``(exit code, document, stderr)`` of ``guard <folder> ... --json``."""
        out, err = io.StringIO(), io.StringIO()
        argv = ["--ui-locale", "en", "--settings-dir", str(self.data), "guard", str(folder or self.root),
                *args, "--json"]
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = cli.main(argv)
        text = out.getvalue()
        return code, json.loads(text) if text else None, err.getvalue()

    def commit(self, cwd: Path | None = None, message: str = "x") -> subprocess.CompletedProcess:
        """Stage everything and commit; the caller reads the return code."""
        self.git("add", "-A", cwd=cwd)
        return self.git("commit", "-q", "-m", message, cwd=cwd, check=False)

    def break_translation(self, root: Path | None = None) -> None:
        """Damage the German file."""
        ((root or self.root) / BUNDLE_DE).write_bytes(wp.dump(BROKEN))

    @property
    def hook(self) -> Path:
        """The default hook file."""
        return self.top / ".git" / "hooks" / "pre-commit"

    def keys(self, document: dict) -> list[str]:
        """The reason ids of a document."""
        return [item["reason_key"] for item in document["refused"]]


class InstallTests(_Base):
    """Install, status, remove and the commit itself."""

    def test_preview_writes_nothing(self):
        """The preview has the contract's fields and leaves the repository and data folder alone."""
        code, doc, _ = self.guard("install", "--preview")
        self.assertEqual(code, 0)
        fixture = json.loads((FIXTURES / "guard.preview.json").read_text(encoding="utf-8"))
        self.assertEqual(set(doc), set(fixture))
        self.assertEqual(set(doc["preview"]), set(fixture["preview"]))
        self.assertEqual((doc["installed"], doc["hook"], doc["refused"]), (False, ".git/hooks/pre-commit", []))
        self.assertEqual(doc["preview"]["lines"], hookfiles.added_lines(None))
        self.assertFalse(doc["preview"]["chains_existing"])
        self.assertFalse(self.hook.exists())
        self.assertFalse(tool_file.path(self.data).exists())

    def test_installed_hook_blocks_broken_and_passes_clean(self):
        """A real commit runs catalog_check through the recorded tool."""
        code, doc, _ = self.guard("install")
        self.assertEqual((code, doc["installed"], doc["preview"], doc["refused"]), (0, True, None, []))
        self.assertTrue(tool_file.usable(self.data))
        done = self.commit()
        self.assertEqual(done.returncode, 0, done.stderr)
        self.break_translation()
        done = self.commit()
        self.assertNotEqual(done.returncode, 0)
        # The block comes from catalog_check's finding, not from a check that could not run.
        self.assertIn(BUNDLE_DE.encode("utf-8"), done.stdout + done.stderr)

    def test_data_folder_is_found_without_the_environment(self):
        """A data folder that is not the default is written into the untracked script."""
        self.guard("install")
        with mock.patch.dict(os.environ):
            del os.environ[paths.SETTINGS_ENV]
            done = self.commit()
        self.assertEqual(done.returncode, 0, done.stderr)

    def test_status_and_second_install(self):
        """Status reports the state; installing twice adds nothing."""
        self.assertEqual(self.guard("status")[1]["installed"], False)
        self.guard("install")
        before = self.hook.read_bytes()
        self.assertIsNone(self.guard("install", "--preview")[1]["preview"])
        self.guard("install")
        self.assertEqual(self.hook.read_bytes(), before)
        self.assertEqual(self.guard("status")[1]["installed"], True)

    def test_remove_deletes_what_install_created(self):
        """Remove previews first, then leaves no hook and no check script."""
        self.guard("install")
        code, doc, _ = self.guard("remove", "--preview")
        self.assertEqual((code, doc["installed"], doc["preview"]["action"]), (0, True, "remove"))
        self.assertTrue(self.hook.exists())
        code, doc, _ = self.guard("remove")
        self.assertEqual((code, doc["installed"]), (0, False))
        self.assertFalse(self.hook.exists())
        self.assertFalse(self.hook.with_name(hookfiles.CHECK_NAME).exists())
        # Nothing left to do is not an error.
        self.assertEqual(self.guard("remove")[0], 0)

    def test_existing_hook_is_chained_and_restored(self):
        """The old hook still runs after the check, even when it ends in exit 0, and comes back unchanged."""
        original = b"#!/bin/sh\necho ran >> ran.log\nexit 0\n"
        self.hook.parent.mkdir(parents=True, exist_ok=True)
        self.hook.write_bytes(original)
        os.chmod(self.hook, 0o755)
        self.assertTrue(self.guard("install", "--preview")[1]["preview"]["chains_existing"])
        self.guard("install")
        self.assertEqual(self.commit().returncode, 0)
        self.assertTrue((self.top / "ran.log").is_file())
        self.break_translation()
        self.assertNotEqual(self.commit().returncode, 0)
        self.guard("remove")
        self.assertEqual(self.hook.read_bytes(), original)

    def test_failing_old_hook_still_fails(self):
        """A passing check does not swallow the old hook's failure."""
        self.hook.parent.mkdir(parents=True, exist_ok=True)
        self.hook.write_bytes(b"#!/bin/sh\nexit 3\n")
        os.chmod(self.hook, 0o755)
        self.guard("install")
        self.assertNotEqual(self.commit().returncode, 0)

    def test_missing_tool_blocks_the_commit(self):
        """A check that cannot run does not let the commit through."""
        self.guard("install")
        tool_file.path(self.data).unlink()
        done = self.commit()
        self.assertNotEqual(done.returncode, 0)
        self.assertIn(b"no record of where", done.stderr)

    def test_record_with_backslashes_and_one_line(self):
        """The hook reads a record written as the extension may write it (native paths, no indent)."""
        record = {"schema": tool_file.SCHEMA, "tool": str(tool_file.ENTRY_SCRIPT), "python": sys.executable}
        self.data.mkdir(exist_ok=True)
        tool_file.path(self.data).write_text(json.dumps(record), encoding="utf-8")
        self.guard("install")
        # The working record was kept, not rewritten.
        self.assertEqual(json.loads(tool_file.path(self.data).read_text(encoding="utf-8")), record)
        done = self.commit()
        self.assertEqual(done.returncode, 0, done.stderr)

    def test_linked_work_tree(self):
        """A second work tree shares the hook and checks its own files."""
        self.guard("install")
        self.assertEqual(self.commit().returncode, 0)
        other = self.tmp / "other"
        self.git("worktree", "add", "-q", str(other))
        self.break_translation(other)
        self.assertNotEqual(self.commit(cwd=other).returncode, 0)


class RefusalTests(_Base):
    """Nothing is written when install or remove is refused."""

    def test_not_approved(self):
        """An unapproved project is refused (exit 1); its preview still exits 0."""
        register.set_approval(self.data, "app", False)
        code, doc, _ = self.guard("install")
        self.assertEqual((code, self.keys(doc)), (1, ["guard.refused.not_approved"]))
        self.assertFalse(self.hook.exists())
        self.assertFalse(tool_file.path(self.data).exists())
        code, doc, _ = self.guard("install", "--preview")
        self.assertEqual((code, self.keys(doc)), (0, ["guard.refused.not_approved"]))
        self.assertIsNotNone(doc["preview"])
        self.assertEqual(self.guard("remove")[0], 1)

    def test_protected(self):
        """A protected folder is refused even when approved."""
        # The variable's name comes from the gate module, so a rename fails here, not silently.
        name = _target_paths().PROTECTED_ENV
        with mock.patch.dict(os.environ, {name: str(self.top)}):
            code, doc, _ = self.guard("install")
        self.assertEqual((code, self.keys(doc)), (1, ["guard.refused.protected"]))
        self.assertFalse(self.hook.exists())

    def test_no_settings_in_the_project(self):
        """Without settings in the project the check could never pass, so it is not installed."""
        shutil.rmtree(self.root / ".saropa/translate")
        code, doc, _ = self.guard("install")
        self.assertEqual((code, self.keys(doc)), (1, ["guard.refused.no_settings"]))
        self.assertFalse(self.hook.exists())

    def test_foreign_hook(self):
        """A hook in another language, or without a shebang, is left alone."""
        self.hook.parent.mkdir(parents=True, exist_ok=True)
        for content in (b"#!/usr/bin/env python3\nprint()\n", b"echo hi\n", b"\x7fELF\0\0"):
            with self.subTest(content=content):
                self.hook.write_bytes(content)
                code, doc, _ = self.guard("install")
                self.assertEqual((code, self.keys(doc)), (1, ["guard.refused.foreign_hook"]))
                self.assertIsNone(self.guard("install", "--preview")[1]["preview"])
                self.assertEqual(self.hook.read_bytes(), content)
                self.assertFalse(self.hook.with_name(hookfiles.CHECK_NAME).exists())

    def test_hooks_folder_outside_the_repository(self):
        """A shared hooks folder would put the check into other repositories."""
        shared = self.tmp / "shared-hooks"
        shared.mkdir()
        self.git("config", "core.hooksPath", shared.as_posix())
        code, doc, _ = self.guard("install")
        self.assertEqual((code, self.keys(doc)), (1, ["guard.refused.foreign_hook"]))
        self.assertEqual(list(shared.iterdir()), [])

    def test_tool_cannot_be_recorded(self):
        """No record, no hook."""
        with mock.patch.object(tool_file, "ensure", lambda root: False):
            code, doc, _ = self.guard("install")
        self.assertEqual((code, self.keys(doc)), (1, ["guard.refused.no_tool_file"]))
        self.assertFalse(self.hook.exists())

    def test_not_under_version_control(self):
        """A plain folder reports no hook; status succeeds, install is refused."""
        plain = self.tmp / "plain"
        plain.mkdir()
        fixture = json.loads((FIXTURES / "guard.no-git.json").read_text(encoding="utf-8"))
        self.assertEqual(self.guard("status", folder=plain)[:2], (0, fixture))
        self.assertEqual(self.guard("install", folder=plain)[:2], (1, fixture))

    def test_not_a_folder(self):
        """Exit 2 and no document."""
        code, doc, err = self.guard("status", folder=self.tmp / "missing")
        self.assertEqual((code, doc), (2, None))
        self.assertIn("Not a folder", err)


class SharedHookTests(_Base):
    """A committed hooks folder and two projects in one repository."""

    SUB = "apps/one app"

    def setUp(self):
        """Hooks in ``.githooks``, and a second project beside the first."""
        super().setUp()
        self.git("config", "core.hooksPath", ".githooks")
        self.second = self.top / "apps" / "two"
        self.second.mkdir(parents=True)
        self.make_project(self.second, "two")

    def test_committed_script_holds_no_path_of_this_pc(self):
        """The tracked check script names the projects relative to the repository only."""
        code, doc, _ = self.guard("install")
        self.assertEqual((code, doc["hook"]), (0, "../../.githooks/pre-commit"))
        script = (self.top / ".githooks" / hookfiles.CHECK_NAME).read_text(encoding="utf-8")
        for secret in (self.tmp.as_posix(), str(self.tmp)):
            self.assertNotIn(secret, script)
        self.assertEqual(hookfiles.projects_in(script), [self.SUB])

    def test_project_subfolder_in_a_linked_work_tree(self):
        """In a second work tree the project subfolder is still read as a subfolder."""
        self.guard("install")
        self.assertEqual(self.commit().returncode, 0)
        other = self.tmp / "other"
        self.git("worktree", "add", "-q", str(other))
        self.break_translation(other / self.SUB)
        done = self.commit(cwd=other)
        self.assertNotEqual(done.returncode, 0)
        self.assertIn(BUNDLE_DE.encode("utf-8"), done.stdout + done.stderr)

    def test_two_projects_share_one_hook(self):
        """Each project is checked; removing one keeps the other."""
        self.guard("install")
        preview = self.guard("install", "--preview", folder=self.second)[1]["preview"]
        self.assertEqual(preview["lines"], [hookfiles.project_line("apps/two")])
        self.guard("install", folder=self.second)
        self.assertEqual(self.commit().returncode, 0)
        self.break_translation(self.second)
        self.assertNotEqual(self.commit().returncode, 0)
        code, doc, _ = self.guard("remove", folder=self.second)
        self.assertEqual((code, doc["installed"]), (0, False))
        self.assertTrue(self.guard("status")[1]["installed"])
        self.assertEqual(self.commit().returncode, 0)
        self.break_translation()
        self.assertNotEqual(self.commit().returncode, 0)


class PublishTests(_Base):
    """The publish target (findings surfacing item 6): the same check in the project's publish step."""

    SH = "scripts/publish.sh"

    def write(self, rel: str, data: bytes) -> Path:
        """A file of the project, committed so the tree is clean; returns its path."""
        path = self.root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
        return path

    def publish(self, *args: str) -> tuple[int, dict | None, str]:
        """``guard ... --target publish``."""
        return self.guard(*args, "--target", "publish")

    def run_step(self, path: Path) -> subprocess.CompletedProcess:
        """Run a shell publish step from the project folder, as a person would."""
        return subprocess.run(["sh", str(path)], cwd=str(self.root), capture_output=True, check=False)

    def test_status_lists_steps_and_no_target_output_is_unchanged(self):
        """Status lists each step with its kind; the commit document has no target field."""
        self.write(self.SH, b"#!/bin/sh\necho published\n")
        self.write("package.json", b'{\n  "name": "x",\n  "scripts": {\n    "release": "echo hi",\n    "test": "t"\n  }\n}\n')
        self.write("tools/deploy.py", b"print('x')\n")
        code, doc, _ = self.publish("status")
        self.assertEqual(code, 0)
        self.assertEqual(doc["target"], "publish")
        self.assertEqual([(r["id"], r["kind"], r["supported"], r["installed"]) for r in doc["steps"]],
                         [("package.json#release", "package_json", True, False), (self.SH, "shell", True, False),
                          ("tools/deploy.py", "other", False, False)])
        # The default step is the first found.
        self.assertEqual(doc["step"], "package.json#release")
        self.assertNotIn("target", self.guard("status")[1])

    def test_document_matches_the_extension_fixtures(self):
        """The publish document has the fields the extension's fixtures carry (guard.publish.*.json)."""
        self.write("package.json", b'{"scripts": {"publish": "vsce publish"}}\n')
        self.guard("install")
        doc = self.publish("install", "--preview")[1]
        fixture = json.loads((FIXTURES / "guard.publish.absent.json").read_text(encoding="utf-8"))
        self.assertEqual(set(doc), set(fixture))
        self.assertEqual(set(doc["preview"]), set(fixture["preview"]))
        self.assertEqual(set(doc["steps"][0]), set(fixture["steps"][0]))
        self.assertEqual(doc["preview"]["lines"], fixture["preview"]["lines"])

    def test_needs_the_commit_check_first(self):
        """The step calls the commit check script, so install without it is refused."""
        self.write(self.SH, b"#!/bin/sh\necho published\n")
        code, doc, _ = self.publish("install", "--step", self.SH)
        self.assertEqual(code, 1)
        self.assertEqual(self.keys(doc), ["guard.refused.no_commit_check"])

    def test_shell_step_stops_on_broken_and_passes_clean_and_removes_byte_for_byte(self):
        """Install, a real run (broken stops, clean passes), a no-op second install, remove restores the bytes."""
        original = b"#!/bin/sh\necho published\n"
        path = self.write(self.SH, original)
        self.assertEqual(self.guard("install")[0], 0)
        code, doc, _ = self.publish("install", "--step", self.SH, "--preview")
        self.assertEqual((code, doc["refused"], doc["preview"]["by_hand"]), (0, [], False))
        self.assertEqual(path.read_bytes(), original, "a preview writes nothing")
        code, doc, _ = self.publish("install", "--step", self.SH)
        self.assertEqual((code, doc["installed"], doc["refused"]), (0, True, []))
        # The preview's lines are exactly what was added, after the shebang.
        added = path.read_bytes()
        self.assertTrue(added.startswith(b"#!/bin/sh\n# saropa-translate publish check\ngit -c "))
        done = self.run_step(path)
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertIn(b"published", done.stdout)
        self.break_translation()
        done = self.run_step(path)
        self.assertNotEqual(done.returncode, 0)
        self.assertNotIn(b"published", done.stdout, "the publish stopped before its own step")
        # The gate names the file and line (item 5).
        self.assertIn(f"{BUNDLE_DE}:".encode(), done.stdout + done.stderr)
        self.publish("install", "--step", self.SH)
        self.assertEqual(path.read_bytes(), added, "a second install changes nothing")
        # The commit check cannot go while a publish step calls it.
        code, doc, _ = self.guard("remove")
        self.assertIn("guard.refused.publish_uses_it", self.keys(doc))
        code, doc, _ = self.publish("remove", "--step", self.SH)
        self.assertEqual((code, doc["installed"]), (0, False))
        self.assertEqual(path.read_bytes(), original)
        self.assertEqual(self.guard("remove")[0], 0)

    def test_package_json_entry_gains_and_loses_the_prefix(self):
        """package.json: the entry's command gets the call in front; remove restores the bytes, CRLF and all."""
        original = b'{\r\n  "scripts": {\r\n    "publish": "vsce publish",\r\n    "x": "vsce publish"\r\n  }\r\n}\r\n'
        path = self.write("package.json", original)
        self.guard("install")
        code, doc, _ = self.publish("install")
        self.assertEqual((code, doc["step"], doc["installed"]), (0, "package.json#publish", True))
        value = json.loads(path.read_bytes())["scripts"]["publish"]
        self.assertTrue(value.startswith('git -c "alias.saropa-translate-check=!sh .git/hooks/saropa-translate-check '
                                         '--publish ." saropa-translate-check && '), value)
        self.assertTrue(value.endswith("&& vsce publish"))
        # The other entry with the same command is untouched.
        self.assertEqual(json.loads(path.read_bytes())["scripts"]["x"], "vsce publish")
        self.publish("remove")
        self.assertEqual(path.read_bytes(), original)

    def test_powershell_step_and_param_block(self):
        """PowerShell: the block in the file's own line endings; a script that starts with param is refused."""
        original = b"Write-Host 'published'\r\n"
        path = self.write("publish.ps1", original)
        self.guard("install")
        code, doc, _ = self.publish("install", "--step", "publish.ps1")
        self.assertEqual(code, 0, doc)
        self.assertTrue(path.read_bytes().startswith(b"# saropa-translate publish check\r\ngit -c "))
        self.assertIn(b"; if ($LASTEXITCODE -ne 0) { exit 1 }\r\n", path.read_bytes())
        self.publish("remove", "--step", "publish.ps1")
        self.assertEqual(path.read_bytes(), original)
        param = self.write("release.ps1", b"# comment\nparam([string]$x)\nWrite-Host $x\n")
        code, doc, _ = self.publish("install", "--step", "release.ps1")
        self.assertEqual(self.keys(doc), ["guard.refused.unsupported_step"])
        self.assertEqual(param.read_bytes(), b"# comment\nparam([string]$x)\nWrite-Host $x\n")

    def test_unsupported_kind_shows_the_hand_line(self):
        """A Python publish script is refused; the preview gives the exact line to add by hand."""
        self.write("publish.py", b"print('x')\n")
        self.guard("install")
        code, doc, _ = self.publish("install", "--preview")
        self.assertEqual(self.keys(doc), ["guard.refused.unsupported_step"])
        self.assertTrue(doc["preview"]["by_hand"])
        self.assertEqual(doc["preview"]["lines"], [('git -c "alias.saropa-translate-check=!sh .git/hooks/saropa-translate-check '
                                                   '--publish ." saropa-translate-check')])
        code, doc, _ = self.publish("install")
        self.assertEqual(code, 1)
        self.assertEqual((self.root / "publish.py").read_bytes(), b"print('x')\n")

    def test_refusals_kept(self):
        """No step is refused; not approved is refused as for the commit check, and nothing is written."""
        _code, doc, _ = self.publish("install")
        self.assertIn("guard.refused.no_step", self.keys(doc))
        self.write(self.SH, b"#!/bin/sh\n")
        self.guard("install")
        register.set_approval(self.data, "app", False)
        _code, doc, _ = self.publish("install")
        self.assertIn("guard.refused.not_approved", self.keys(doc))
        self.assertEqual((self.root / self.SH).read_bytes(), b"#!/bin/sh\n")


class StaleTests(_Base):
    """An installed check script that is old, or that meets a tool record naming removed files."""

    # What an older version wrote: no version line, and only the per-user folder is searched.
    OLD = ("#!/bin/sh\n# Generated by saropa-translate: \"translate.py guard <folder> install\".\n"
           "echo old >&2\ncheck_project .\n")

    @property
    def script(self) -> Path:
        """The check script beside the hook."""
        return self.hook.with_name(hookfiles.CHECK_NAME)

    def dead_record(self, folder: Path) -> None:
        """A record naming a tool that was removed."""
        folder.mkdir(parents=True, exist_ok=True)
        gone = (self.tmp / "removed-version" / "translate.py").as_posix()
        record = {"schema": tool_file.SCHEMA, "tool": gone, "python": Path(sys.executable).as_posix()}
        (folder / tool_file.FILE_NAME).write_text(json.dumps(record, indent=2) + "\n", encoding="utf-8")

    def test_stale_record_is_skipped(self):
        """A dead record in an earlier folder does not stop a commit while a later folder has a good one."""
        self.guard("install")
        good = tool_file.path(self.data).read_bytes()
        (self.local / "saropa-translate").mkdir(parents=True)
        (self.local / "saropa-translate" / tool_file.FILE_NAME).write_bytes(good)
        self.dead_record(self.data)
        done = self.commit()
        self.assertEqual(done.returncode, 0, done.stderr)

    def test_no_usable_record_refuses_and_the_printed_command_repairs(self):
        """With only dead records the commit is refused, naming the record; the printed command works."""
        self.guard("install")
        self.dead_record(self.data)
        done = self.commit()
        self.assertNotEqual(done.returncode, 0)
        err = done.stderr.decode("utf-8", "replace")
        self.assertIn(self.data.as_posix() + "/tool.json", err.replace("\\", "/"))
        line = next(item for item in err.splitlines() if item.rstrip().endswith(" install"))
        words = shlex.split(line.strip().removeprefix("& "))
        self.assertEqual(words[3:], ["guard", self.root.as_posix(), "install"])
        ran = subprocess.run(words, capture_output=True, check=False)
        self.assertEqual(ran.returncode, 0, ran.stderr)
        self.assertEqual(self.commit().returncode, 0)

    def test_old_script_is_refreshed_and_hooks_are_untouched(self):
        """Refresh rewrites our old script, keeps the chained hook byte for byte, then writes nothing more."""
        self.hook.parent.mkdir(parents=True, exist_ok=True)
        self.hook.write_bytes(b"#!/bin/sh\necho mine\n")
        os.chmod(self.hook, 0o755)
        self.guard("install")
        hook = self.hook.read_bytes()
        self.script.write_text(self.OLD, encoding="utf-8", newline="\n")
        self.assertEqual(self.guard("status")[1]["stale"]["reason_key"], service.OUTDATED)
        code, doc, _ = self.guard("refresh")
        self.assertEqual((code, doc["refreshed"], doc["installed"]), (0, True, True))
        self.assertNotIn("stale", doc)
        self.assertEqual(self.hook.read_bytes(), hook)
        self.assertEqual(self.commit().returncode, 0)
        with mock.patch.object(service, "_write") as write:
            self.assertFalse(self.guard("refresh")[1]["refreshed"])
        write.assert_not_called()

    def test_refresh_from_a_linked_work_tree(self):
        """The hooks are shared with the main work tree, whose approval covers a linked one."""
        self.guard("install")
        self.commit()
        other = self.tmp / "linked tree"
        self.git("worktree", "add", "-q", "-b", "side", str(other))
        self.script.write_text(self.OLD, encoding="utf-8", newline="\n")
        self.assertTrue(self.guard("refresh", folder=other)[1]["refreshed"])

    def test_newer_versions_script_is_left_alone(self):
        """Two tool versions cannot keep rewriting each other: only a newer one replaces."""
        self.guard("install")
        with mock.patch.object(service, "tool_version", return_value="999.0.0"):
            self.guard("install")
        # A different text, or the version alone would be what leaves it alone.
        text = self.script.read_text(encoding="utf-8").replace("status=0", "status=0 # newer")
        self.script.write_text(text, encoding="utf-8", newline="\n")
        newer = self.script.read_bytes()
        self.assertFalse(self.guard("refresh")[1]["refreshed"])
        self.assertEqual(self.script.read_bytes(), newer)
        with mock.patch.object(service, "tool_version", return_value="1000.0.0"):
            self.assertTrue(self.guard("refresh")[1]["refreshed"])

    def committed(self) -> Path:
        """Install into a committed hooks folder; returns the check script there."""
        self.git("config", "core.hooksPath", ".githooks")
        self.guard("install")
        return self.top / ".githooks" / hookfiles.CHECK_NAME

    def assert_untouched(self, script: Path) -> None:
        """A newer version of the same text: no stale status, and refresh writes nothing."""
        before = script.read_bytes()
        with mock.patch.object(service, "tool_version", return_value="999.0.0"):
            self.assertNotIn("stale", self.guard("status")[1])
            self.assertFalse(self.guard("refresh")[1]["refreshed"])
        self.assertEqual(script.read_bytes(), before)

    def test_new_version_alone_leaves_a_private_script(self):
        """A release that changes only the stamp is not an old check."""
        self.guard("install")
        self.assert_untouched(self.script)

    def test_new_version_alone_leaves_a_committed_script(self):
        """A committed script is a tracked file: a release must not change it."""
        self.assert_untouched(self.committed())

    def test_dead_repair_path_is_refreshed_without_a_warning(self):
        """The check still works, so only the hint inside the script is renewed."""
        self.guard("install")
        text = self.script.read_text(encoding="utf-8")
        line = next(item for item in text.splitlines() if item.startswith(hookfiles.REPAIR_TOOL))
        gone = hookfiles.REPAIR_TOOL + shlex.quote((self.tmp / "gone.py").as_posix())
        self.script.write_text(text.replace(line, gone), encoding="utf-8", newline="\n")
        self.assertNotIn("stale", self.guard("status")[1])
        self.assertTrue(self.guard("refresh")[1]["refreshed"])
        self.assertNotIn("gone.py", self.script.read_text(encoding="utf-8"))

    def test_older_versions_different_text_is_stale(self):
        """A real difference from an older version warns and is refreshed."""
        with mock.patch.object(service, "tool_version", return_value="0.1.0"):
            self.guard("install")
        text = self.script.read_text(encoding="utf-8")
        self.script.write_text(text.replace("status=0", "status=0 # old"), encoding="utf-8", newline="\n")
        self.assertEqual(self.guard("status")[1]["stale"]["reason_key"], service.OUTDATED)
        self.assertTrue(self.guard("refresh")[1]["refreshed"])
        self.assertNotIn("stale", self.guard("status")[1])

    def test_committed_check_ignores_a_record_it_cannot_reach(self):
        """A record only in the tool's own data folder is no use to a committed script; install then fixes that."""
        self.committed()
        with mock.patch.dict(os.environ):
            del os.environ[paths.SETTINGS_ENV]
            self.assertEqual(self.guard("status")[1]["stale"]["reason_key"], service.DEAD_RECORD)
            self.assertNotEqual(self.commit().returncode, 0)
            self.guard("install")
            self.assertNotIn("stale", self.guard("status")[1])
            done = self.commit()
        self.assertEqual(done.returncode, 0, done.stderr)

    def test_refresh_never_installs_or_takes_over(self):
        """No check, a check taken out of the hook, and another tool's script are all left as they are."""
        self.assertFalse(self.guard("refresh")[1]["refreshed"])
        self.assertFalse(self.script.exists())
        self.assertFalse(self.hook.exists())
        # Turned off by hand: the hook no longer calls the script.
        self.script.parent.mkdir(parents=True, exist_ok=True)
        self.script.write_text(self.OLD, encoding="utf-8", newline="\n")
        self.assertFalse(self.guard("refresh")[1]["refreshed"])
        self.assertEqual(self.script.read_text(encoding="utf-8"), self.OLD)
        # A person's own script under our name.
        self.guard("install")
        foreign = b"#!/bin/sh\necho theirs\ncheck_project .\n"
        self.script.write_bytes(foreign)
        self.assertFalse(self.guard("refresh")[1]["refreshed"])
        self.assertEqual(self.script.read_bytes(), foreign)

    def test_status_reports_a_dead_record(self):
        """A current script with no usable record anywhere is reported; a working one is not."""
        self.guard("install")
        self.assertNotIn("stale", self.guard("status")[1])
        self.dead_record(self.data)
        self.assertEqual(self.guard("status")[1]["stale"]["reason_key"], service.DEAD_RECORD)


class TextTests(unittest.TestCase):
    """The pure hook text functions."""

    def test_shells(self):
        """Only shell hooks are extended."""
        for good in (b"#!/bin/sh\n", b"#!/usr/bin/env bash\r\n", b"#! /bin/bash -e\n"):
            self.assertTrue(hookfiles.is_shell_hook(good), good)
        for bad in (b"#!/usr/bin/env node\n", b"", b"\xef\xbb\xbf#!/bin/sh\n", b"#!\n"):
            self.assertFalse(hookfiles.is_shell_hook(bad), bad)

    def test_block_round_trip_keeps_bytes(self):
        """Adding then removing gives back the same bytes, CRLF included."""
        for original in (b"#!/bin/sh\r\necho a\r\n", b"#!/bin/sh\necho a", b"#!/bin/sh\n"):
            added = hookfiles.with_block(original)
            self.assertTrue(hookfiles.has_block(added))
            self.assertEqual(hookfiles.without_block(added)[0], original)

    def test_data_folder_search_order(self):
        """A committed hook (no baked data folder) searches OLLAMA_MODELS\\saropa-translate-data first, then the old
        per-user folder, then the home folder: the order of paths.default_root. A reorder would pick a stale record."""
        script = hookfiles.check_script(["."], None)
        # The first place is derived from OLLAMA_MODELS and ends in the data folder's name.
        models_line = next(line for line in script.splitlines() if line.lstrip().startswith("models_data="))
        self.assertIn("OLLAMA_MODELS", models_line)
        self.assertIn("/saropa-translate-data", models_line)
        loop = next(line for line in script.splitlines() if line.lstrip().startswith("for candidate in"))
        first, second, third = (loop.index(marker) for marker in
                                ('"$models_data"', "$LOCALAPPDATA/saropa-translate", "$HOME/.saropa-translate"))
        self.assertLess(first, second)
        self.assertLess(second, third)
        # The environment (or written-in) folder is tried before every other place, and the first usable record wins.
        self.assertLess(loop.index('"$data"'), loop.index('"$models_data"'))
        self.assertLess(script.index("for candidate in"), script.index("break"))
        self.assertIn('[ -f "$candidate/tool.json" ]', script)

    def test_baked_data_folder_is_set_before_the_search(self):
        """A baked folder (hook that is never committed) is assigned before the search, so the search is skipped."""
        script = hookfiles.check_script(["."], "D:\\Ollama\\saropa-translate-data")
        self.assertLess(script.index("SAROPA_TRANSLATE_SETTINGS_DIR:=D:/Ollama/saropa-translate-data"),
                        script.index('data="${SAROPA_TRANSLATE_SETTINGS_DIR:-}"'))

    def test_project_lines_round_trip(self):
        """Folder names with spaces and quotes survive the shell quoting."""
        for rel in (".", "a b", "it's", "x/y"):
            self.assertEqual(hookfiles.projects_in(hookfiles.project_line(rel)), [rel])


if __name__ == "__main__":
    unittest.main()
