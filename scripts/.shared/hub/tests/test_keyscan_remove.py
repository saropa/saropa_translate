"""Remove-unused action with preview (WS23 task 4, owner ruling R31).

Why these tests: removal is the one step of the key scan that changes
catalogs. Pinned: the preview writes nothing and shows every affected
locale file; only keys the scan reports unused are accepted; nothing acts
without an explicit confirmation; a project without an approved migration
gets a change set and never a write, even when a writer is passed; this
repository and approved projects write only through the injected C6
writer; a file changed after the preview refuses the write.
"""
from __future__ import annotations

import sys
from pathlib import Path

# Cache isolation first (repo rule), then the hub test environment.
_SHARED = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(_SHARED / "i18n" / "tests"))
import _isolation  # noqa: E402,F401
import _hub_env  # noqa: E402,F401  (after _isolation)

import json  # noqa: E402
import shutil  # noqa: E402
import tempfile  # noqa: E402
import unittest  # noqa: E402

from hub.keyscan import (  # noqa: E402
    TARGET_APPROVED,
    TARGET_OTHER,
    TARGET_THIS_REPO,
    AppliedRemoval,
    ChangeSet,
    RemovalRefused,
    apply_removal,
    preview_removal,
    c6_writer,
    remove,
    scan_project,
)
from hub.write import ProjectRef, RefusedWrite, end_run  # noqa: E402

FIXTURES = _hub_env.fixture_dir("keyscan")


class FakeWriter:
    """Stands in for C6 commit_value: records calls, writes nothing."""

    def __init__(self):
        """No calls yet."""
        self.calls = []

    def __call__(self, ref, key, locale):
        """Record one removal."""
        self.calls.append((ref.path, key, locale))


def t(key: str, **params) -> str:
    """Stand-in translator: the key and its parameters, so tests need no catalog."""
    return key + "".join(f" {k}={v}" for k, v in sorted(params.items()))


class Project:
    """A writable copy of a fixture project in a temp folder."""

    def __init__(self, name: str):
        """Copy the fixture and load its config."""
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name) / name
        shutil.copytree(FIXTURES / name, self.root)
        self.resources = json.loads((self.root / ".saropa-translate/config.json").read_text(encoding="utf-8"))["resources"]
        self.cfg = self.resources[0]

    def scan(self):
        """A fresh scan of the copy."""
        return scan_project(self.root, self.resources)

    def snapshot(self) -> dict:
        """Bytes of every file, to prove nothing was written."""
        return {p: p.read_bytes() for p in self.root.rglob("*") if p.is_file()}

    def close(self):
        """Delete the copy."""
        self.tmp.cleanup()


class PreviewTests(unittest.TestCase):
    """preview_removal reads only and refuses keys that are not unused."""

    def setUp(self):
        """A fresh ARB project copy."""
        self.p = Project("arb")
        self.addCleanup(self.p.close)

    def test_preview_lists_every_file_and_writes_nothing(self):
        """English and German files change in the preview; disk stays the same."""
        before = self.p.snapshot()
        preview = preview_removal(self.p.root, self.p.cfg, ["unusedKey"], self.p.scan())
        self.assertEqual([c.ref.path for c in preview.changes], ["lib/l10n/app_en.arb", "lib/l10n/app_de.arb"])
        self.assertIn('-  "unusedKey": "Nie gezeigt",', preview.changes[1].diff())
        self.assertNotIn(b"unusedKey", preview.changes[0].after)
        self.assertEqual(self.p.snapshot(), before)

    def test_only_files_holding_the_key(self):
        """customKey is only in English: one file, and its file keys list only present keys."""
        # The fixture names customKey in code (myLoc.customKey), which keeps it
        # out of removal; drop that read so the scan calls it unused.
        home = self.p.root / "lib/src/home.dart"
        home.write_text(home.read_text(encoding="utf-8").replace("myLoc.customKey", "0"), encoding="utf-8")
        preview = preview_removal(self.p.root, self.p.cfg, ["customKey", "unusedKey"], self.p.scan())
        self.assertEqual([(c.ref.path, c.file_keys) for c in preview.changes],
                         [("lib/l10n/app_en.arb", ("customKey", "unusedKey")),
                          ("lib/l10n/app_de.arb", ("unusedKey",))])

    def test_refuses_keys_not_reported_unused(self):
        """Possibly used, used and unknown keys are refused with their reason."""
        scan = self.p.scan()
        cases = {"statusIdle": remove.REASON_NOT_UNUSED, "greeting": remove.REASON_NOT_UNUSED,
                 "noSuchKey": remove.REASON_NOT_IN_CATALOG}
        for key, reason in cases.items():
            with self.subTest(key=key), self.assertRaises(RemovalRefused) as ctx:
                preview_removal(self.p.root, self.p.cfg, [key], scan)
            self.assertEqual(ctx.exception.reason, reason)
        with self.assertRaises(RemovalRefused):
            preview_removal(self.p.root, self.p.cfg, [], scan)

    def test_missing_locale_file_listed(self):
        """A configured locale without a file is named, not skipped silently."""
        cfg = {**self.p.cfg, "locales": ["de", "fr"]}
        preview = preview_removal(self.p.root, cfg, ["unusedKey"], scan_project(self.p.root, [cfg]))
        self.assertEqual(preview.missing_files, ["lib/l10n/app_fr.arb"])


class ApplyTests(unittest.TestCase):
    """apply_removal routes by target and needs a confirmation."""

    def setUp(self):
        """A fresh ARB project copy and a preview of removing unusedKey."""
        self.p = Project("arb")
        self.addCleanup(self.p.close)
        self.preview = preview_removal(self.p.root, self.p.cfg, ["unusedKey"], self.p.scan())

    def test_other_project_gets_change_set_never_a_write(self):
        """Not approved: a change set, the writer is not called, disk unchanged."""
        before = self.p.snapshot()
        writer = FakeWriter()
        out = apply_removal(self.preview, project="demo_arb", target=TARGET_OTHER, confirmed_by="cli", writer=writer)
        self.assertIsInstance(out, ChangeSet)
        self.assertEqual(writer.calls, [])
        self.assertEqual(self.p.snapshot(), before)
        body = out.as_markdown(t)
        self.assertIn("- `unusedKey`", body)
        self.assertIn("## lib/l10n/app_de.arb", body)
        self.assertEqual(out.as_dict()["project"], "demo_arb")
        self.assertNotIn(str(self.p.root), json.dumps(out.as_dict()))

    def test_this_repo_and_approved_write_through_writer(self):
        """Each locale value goes to the C6 writer; the English source is listed for a manual edit."""
        for target in (TARGET_THIS_REPO, TARGET_APPROVED):
            writer = FakeWriter()
            out = apply_removal(self.preview, project="hub", target=target, confirmed_by="click", writer=writer)
            self.assertIsInstance(out, AppliedRemoval)
            self.assertEqual(writer.calls, [("lib/l10n/app_de.arb", "unusedKey", "de")])
            self.assertEqual(out.writes, 1)
            self.assertEqual(out.source_edits, ("lib/l10n/app_en.arb",))

    def test_refused_value_reported_and_others_continue(self):
        """A value C6 refuses is reported with its reason; the removal goes on."""
        def refusing(ref, key, locale):
            """Refuse every value, like a blocked string."""
            raise RefusedWrite(f"{key} [{locale}] is blocked", reasons=["blocked"])

        out = apply_removal(self.preview, project="hub", target=TARGET_APPROVED, confirmed_by="cli", writer=refusing)
        self.assertEqual(out.writes, 0)
        self.assertEqual([(r.path, r.key, r.locale) for r in out.refused],
                         [("lib/l10n/app_de.arb", "unusedKey", "de")])
        self.assertIn("blocked", out.refused[0].reason)

    def test_no_writer_refuses(self):
        """Without the C6 write path nothing is written in this repository."""
        with self.assertRaises(RemovalRefused) as ctx:
            apply_removal(self.preview, project="hub", target=TARGET_THIS_REPO, confirmed_by="cli")
        self.assertEqual(ctx.exception.reason, remove.REASON_NO_WRITER)

    def test_confirmation_required(self):
        """No confirmation, or an unknown one, refuses before any routing."""
        # "agent" became a confirmation in WS25 (D36); an unknown word still refuses.
        for confirmed in (None, "agent-unknown", ""):
            with self.subTest(confirmed=confirmed), self.assertRaises(RemovalRefused):
                apply_removal(self.preview, project="x", target=TARGET_OTHER, confirmed_by=confirmed,
                              writer=FakeWriter())

    def test_stale_preview_refused(self):
        """A file edited after the preview: refuse, write nothing."""
        path = self.p.root / "lib/l10n/app_de.arb"
        path.write_bytes(path.read_bytes().replace(b"Hallo", b"Servus"))
        writer = FakeWriter()
        with self.assertRaises(RemovalRefused) as ctx:
            apply_removal(self.preview, project="hub", target=TARGET_THIS_REPO, confirmed_by="cli", writer=writer)
        self.assertEqual(ctx.exception.reason, remove.REASON_STALE)
        self.assertEqual(writer.calls, [])

    def test_unknown_target(self):
        """A misspelled target is an error, never a write."""
        with self.assertRaises(ValueError):
            apply_removal(self.preview, project="x", target="approved", confirmed_by="cli", writer=FakeWriter())


class CommitValueTests(unittest.TestCase):
    """The real C6 writer on a temp copy: the value leaves the locale file, with a backup."""

    def test_removal_through_commit_value(self):
        """unusedKey leaves app_de.arb; the English file stays byte-identical; the run is backed up."""
        p = Project("arb")
        self.addCleanup(p.close)
        backups = Path(p.tmp.name) / "backups"
        en_before = (p.root / "lib/l10n/app_en.arb").read_bytes()
        preview = preview_removal(p.root, p.cfg, ["unusedKey"], p.scan())
        project = ProjectRef.load(p.root, "demo_arb", backups)
        run_id = "keyscan-test-run"
        out = apply_removal(preview, project="demo_arb", target=TARGET_APPROVED, confirmed_by="cli",
                            writer=c6_writer(project, run_id, "removed as unused by the key scan"))
        report = end_run(run_id)
        self.assertTrue(report.ok)
        self.assertEqual((out.writes, out.refused), (1, ()))
        self.assertEqual((p.root / "lib/l10n/app_de.arb").read_bytes(), preview.changes[1].after)
        self.assertEqual((p.root / "lib/l10n/app_en.arb").read_bytes(), en_before)
        # WS09 invariant 4: the run backed the file up before writing it.
        self.assertTrue(any(backups.rglob("app_de.arb")))


class RegistryRemovalTests(unittest.TestCase):
    """TS registries: the bundle is keyed by English, the English source is code."""

    def test_bundle_key_and_manual_source_edit(self):
        """panel.unused is removed from the bundle by its English text; the .ts source needs a person."""
        p = Project("ts_registry")
        self.addCleanup(p.close)
        preview = preview_removal(p.root, p.cfg, ["panel.unused"], p.scan())
        self.assertEqual(preview.manual_edits, ["extension/src/l10n/strings-panel.ts"])
        self.assertEqual([(c.ref.path, c.keys, c.file_keys) for c in preview.changes],
                         [("l10n/bundle.l10n.de.json", ("panel.unused",), ("Unused text",))])


if __name__ == "__main__":
    unittest.main()
