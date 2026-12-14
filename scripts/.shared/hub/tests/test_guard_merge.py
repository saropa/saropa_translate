"""``guard --target merge``: the check in the pre-merge-commit hook, in real temporary git repositories.

Git runs no pre-commit hook for a merge that completes without a conflict, so the proof is a real
``git merge`` of a branch holding broken translations: it must pass without the merge hook and stop with it.
Like ``test_guard`` this file builds its own repositories, data folder and git config in a temporary folder.
"""
from __future__ import annotations

import os
import sys
import unittest
from pathlib import Path
from unittest import mock

# Cache isolation first (repo rule).
_SHARED = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(_SHARED / "i18n" / "tests"))
import _isolation  # noqa: E402,F401

sys.path.insert(0, str(_SHARED))
sys.path.insert(0, str(Path(__file__).resolve().parent))
# The module, not its classes: importing a TestCase class here would make this file run it a second time.
import test_guard as tg  # noqa: E402

from hub.engines.gate import _target_paths  # noqa: E402
from hub.guard import hookfiles, repo, service, tool_file  # noqa: E402
from hub.settings import register  # noqa: E402


class _MergeBase(tg._Base):
    """One approved project with the commit check installed, ready for the merge target."""

    @property
    def merge_hook(self) -> Path:
        """The default pre-merge-commit hook file."""
        return self.top / ".git" / "hooks" / repo.MERGE_HOOK_NAME

    def merge(self, *args: str) -> tuple[int, dict | None, str]:
        """``guard ... --target merge``."""
        return self.guard(*args, "--target", "merge")

    def keys_of(self, args: tuple[int, dict | None, str]) -> list[str]:
        """The refusal ids of a ``merge`` result."""
        return self.keys(args[1])

    def diverge(self) -> str:
        """A clean first commit, then a side branch with broken text and a different commit on the main one.

        Returns the side branch's name. The two histories touch different files, so the merge has no conflict
        and git skips pre-commit for it. The broken commit is made with --no-verify: only the merge is under test.
        """
        self.assertEqual(self.commit().returncode, 0)
        main = self.git("rev-parse", "--abbrev-ref", "HEAD").stdout.decode().strip()
        self.git("checkout", "-q", "-b", "side")
        self.break_translation()
        self.git("add", "-A")
        self.git("commit", "-q", "--no-verify", "-m", "broken")
        self.git("checkout", "-q", main)
        (self.top / "other.txt").write_text("x", encoding="utf-8")
        self.git("add", "-A")
        self.git("commit", "-q", "-m", "other")
        return "side"


    def clean_diverge(self) -> str:
        """Like :meth:`diverge` but the side branch holds only an unrelated file; returns its name."""
        self.assertEqual(self.commit().returncode, 0)
        main = self.git("rev-parse", "--abbrev-ref", "HEAD").stdout.decode().strip()
        self.git("checkout", "-q", "-b", "side")
        (self.top / "side.txt").write_text("s", encoding="utf-8")
        self.git("add", "-A")
        self.git("commit", "-q", "-m", "side")
        self.git("checkout", "-q", main)
        (self.top / "other.txt").write_text("x", encoding="utf-8")
        self.git("add", "-A")
        self.git("commit", "-q", "-m", "other")
        return "side"


class StatusAndPreviewTests(_MergeBase):
    """Read-only calls and the document."""

    def test_status_and_preview_write_nothing(self):
        """Status and a preview leave the repository and the data folder alone."""
        self.guard("install")
        before = self.hook.read_bytes()
        code, doc, _ = self.merge("status")
        self.assertEqual((code, doc["schema"], doc["target"], doc["installed"], doc["refused"]),
                         (0, "guard.v1", "merge", False, []))
        self.assertEqual(doc["hook"], ".git/hooks/pre-merge-commit")
        code, doc, _ = self.merge("install", "--preview")
        self.assertEqual(code, 0)
        self.assertEqual(doc["preview"]["lines"], hookfiles.added_lines(None))
        self.assertFalse(doc["preview"]["chains_existing"])
        self.assertFalse(self.merge_hook.exists())
        self.assertEqual(self.hook.read_bytes(), before)
        # Nothing to remove yet: no preview, still exit 0.
        self.assertIsNone(self.merge("remove", "--preview")[1]["preview"])

    def test_find_default_hook_name_is_unchanged(self):
        """repo.find without a hook name still names pre-commit; the new name only changes the file."""
        self.assertEqual(repo.find(self.root).hook.name, "pre-commit")
        found = repo.find(self.root, repo.MERGE_HOOK_NAME)
        self.assertEqual(found.hook.name, "pre-merge-commit")
        self.assertEqual(found.hook.parent, repo.find(self.root).hook.parent)

    def test_commit_output_has_no_target_field(self):
        """Adding the target leaves a call without --target as it was."""
        self.assertNotIn("target", self.guard("status")[1])


class InstallTests(_MergeBase):
    """Install, the merge itself, remove."""

    def test_needs_the_commit_check_first(self):
        """Without the commit check the shared script is not there, so the install is refused."""
        code, doc, _ = self.merge("install")
        self.assertEqual((code, self.keys(doc)), (1, [service.NO_COMMIT_CHECK]))
        self.assertFalse(self.merge_hook.exists())

    def test_clean_merge_of_broken_text_is_stopped_only_with_the_hook(self):
        """The same merge passes without the merge hook and fails with it; nothing is merged then."""
        self.guard("install")
        side = self.diverge()
        # pre-commit does not run for a clean merge: the broken text gets in.
        probe = self.git("merge", "--no-ff", "-q", "-m", "m", side, check=False)
        self.assertEqual(probe.returncode, 0, probe.stderr)
        self.git("reset", "-q", "--hard", "HEAD~1")
        code, doc, _ = self.merge("install")
        self.assertEqual((code, doc["installed"], doc["refused"]), (0, True, []))
        head = self.git("rev-parse", "HEAD").stdout
        done = self.git("merge", "--no-ff", "-q", "-m", "m", side, check=False)
        self.assertNotEqual(done.returncode, 0)
        # The block comes from catalog_check's finding on the merged index.
        self.assertIn(tg.BUNDLE_DE.encode("utf-8"), done.stdout + done.stderr)
        self.assertEqual(self.git("rev-parse", "HEAD").stdout, head)

    def test_clean_merge_passes(self):
        """A merge of good text is not blocked."""
        self.guard("install")
        self.merge("install")
        side = self.clean_diverge()
        done = self.git("merge", "--no-ff", "-q", "-m", "m", side, check=False)
        self.assertEqual(done.returncode, 0, done.stderr)

    def test_second_install_changes_nothing_and_remove_deletes_the_created_hook(self):
        """Install twice writes once; remove takes the hook it created away and keeps the commit check."""
        self.guard("install")
        self.merge("install")
        before = self.merge_hook.read_bytes()
        self.assertIsNone(self.merge("install", "--preview")[1]["preview"])
        self.merge("install")
        self.assertEqual(self.merge_hook.read_bytes(), before)
        self.assertTrue(self.merge("status")[1]["installed"])
        code, doc, _ = self.merge("remove")
        self.assertEqual((code, doc["installed"]), (0, False))
        self.assertFalse(self.merge_hook.exists())
        # The shared script and the commit hook stay: the commit check is still installed.
        self.assertTrue(self.guard("status")[1]["installed"])
        # Nothing left to remove is not an error.
        self.assertEqual(self.merge("remove")[0], 0)

    def test_existing_merge_hook_is_chained_and_restored_byte_for_byte(self):
        """The old hook still runs after the check and comes back unchanged."""
        original = b"#!/bin/sh\necho ran >> merge-ran.log\nexit 0\n"
        self.merge_hook.parent.mkdir(parents=True, exist_ok=True)
        self.merge_hook.write_bytes(original)
        os.chmod(self.merge_hook, 0o755)
        self.guard("install")
        self.assertTrue(self.merge("install", "--preview")[1]["preview"]["chains_existing"])
        self.merge("install")
        side = self.clean_diverge()
        done = self.git("merge", "--no-ff", "-q", "-m", "m", side, check=False)
        self.assertEqual(done.returncode, 0, done.stderr)
        # The check passed and the old hook still ran after it.
        self.assertTrue((self.top / "merge-ran.log").is_file())
        self.merge("remove")
        self.assertEqual(self.merge_hook.read_bytes(), original)

    def test_failing_old_merge_hook_still_fails(self):
        """A passing check does not swallow the old hook's failure."""
        self.merge_hook.parent.mkdir(parents=True, exist_ok=True)
        self.merge_hook.write_bytes(b"#!/bin/sh\nexit 3\n")
        os.chmod(self.merge_hook, 0o755)
        self.guard("install")
        self.merge("install")
        side = self.clean_diverge()
        self.assertNotEqual(self.git("merge", "--no-ff", "-q", "-m", "m", side, check=False).returncode, 0)


class SharingTests(_MergeBase):
    """The commit check and the merge hook depend on each other."""

    def test_commit_check_cannot_be_removed_while_the_merge_hook_uses_it(self):
        """Removing the commit check is refused until the merge check is removed first."""
        self.guard("install")
        self.merge("install")
        code, doc, _ = self.guard("remove")
        self.assertEqual((code, self.keys(doc)), (1, [service.MERGE_USES_IT]))
        self.assertTrue(self.hook.exists())
        self.merge("remove")
        self.assertEqual(self.guard("remove")[0], 0)
        self.assertFalse(self.hook.exists())

    def test_merge_check_shares_the_commit_script(self):
        """One script serves both hooks; the merge hook adds no second script."""
        self.guard("install")
        self.merge("install")
        scripts = [p.name for p in self.hook.parent.iterdir() if p.name.startswith("saropa")]
        self.assertEqual(scripts, [hookfiles.CHECK_NAME])
        self.assertIn(hookfiles.CALL.encode("utf-8"), self.merge_hook.read_bytes())


class RefusalTests(_MergeBase):
    """The commit gates apply to the merge hook too."""

    def test_not_approved(self):
        """An unapproved project is refused; the preview still exits 0 and shows the change."""
        self.guard("install")
        register.set_approval(self.data, "app", False)
        result = self.merge("install")
        self.assertEqual((result[0], self.keys_of(result)), (1, [service.NOT_APPROVED]))
        self.assertFalse(self.merge_hook.exists())
        code, doc, _ = self.merge("install", "--preview")
        self.assertEqual((code, self.keys(doc)), (0, [service.NOT_APPROVED]))
        self.assertIsNotNone(doc["preview"])

    def test_protected(self):
        """A protected folder is refused even when approved."""
        self.guard("install")
        name = _target_paths().PROTECTED_ENV
        with mock.patch.dict(os.environ, {name: str(self.top)}):
            result = self.merge("install")
        self.assertEqual((result[0], self.keys_of(result)), (1, [service.PROTECTED]))
        self.assertFalse(self.merge_hook.exists())

    def test_foreign_hook(self):
        """A merge hook in another language is left alone."""
        self.guard("install")
        self.merge_hook.parent.mkdir(parents=True, exist_ok=True)
        content = b"#!/usr/bin/env python3\nprint()\n"
        self.merge_hook.write_bytes(content)
        result = self.merge("install")
        self.assertEqual((result[0], self.keys_of(result)), (1, [service.FOREIGN_HOOK]))
        self.assertEqual(self.merge_hook.read_bytes(), content)

    def test_hooks_folder_outside_the_repository(self):
        """A shared hooks folder would put the merge check into other repositories."""
        shared = self.tmp / "shared-hooks"
        shared.mkdir()
        self.git("config", "core.hooksPath", shared.as_posix())
        result = self.merge("install")
        self.assertIn(service.FOREIGN_HOOK, self.keys_of(result))
        self.assertEqual(list(shared.iterdir()), [])

    def test_tool_cannot_be_recorded(self):
        """No record, no hook."""
        self.guard("install")
        with mock.patch.object(tool_file, "ensure", lambda root: False):
            result = self.merge("install")
        self.assertEqual((result[0], self.keys_of(result)), (1, [service.NO_TOOL_FILE]))
        self.assertFalse(self.merge_hook.exists())

    def test_not_under_version_control(self):
        """A folder outside git has no hook to report on."""
        import shutil  # noqa: PLC0415 - only this test needs it
        shutil.rmtree(self.top / ".git")
        code, doc, _ = self.merge("status")
        self.assertEqual((code, self.keys(doc), doc["hook"]), (0, [service.NOT_GIT], None))


if __name__ == "__main__":
    unittest.main()
