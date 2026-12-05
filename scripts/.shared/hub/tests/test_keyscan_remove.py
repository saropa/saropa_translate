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

    def __call__(self, ref, key, locale, resource="", source=""):
        """Record one removal (the owning resource and English file are not recorded)."""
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
        def refusing(ref, key, locale, resource="", source=""):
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


REGISTRY = "extension/src/l10n/strings-panel.ts"
BUNDLE = "l10n/bundle.l10n.de.json"


class SharedEntryTests(unittest.TestCase):
    """A language entry another remaining text reads is never deleted (data loss fix).

    ts_registry bundles are keyed by English, so two IDs with one English share
    an entry; resources may also list one language file. Before the fix the
    removal deleted such an entry and the remaining text lost its translation.
    """

    def setUp(self):
        """The registry fixture copy."""
        self.p = Project("ts_registry")
        self.addCleanup(self.p.close)

    def add_registry_line(self, line: str) -> None:
        """Append *line* as the last property of the panel registry (after the IDs English lookups credit)."""
        path = self.p.root / REGISTRY
        text = path.read_text(encoding="utf-8")
        path.write_text(text.replace("};", "  " + line + "\n};", 1), encoding="utf-8")

    def test_same_english_in_one_resource_keeps_the_entry(self):
        """panel.copy ('On') is unused, panel.state.on ('On') is used: the bundle keeps "On"."""
        self.add_registry_line("'panel.copy': 'On',")
        scan = self.p.scan()
        self.assertIn("panel.copy", scan.unused_keys("registry"))
        before = self.p.snapshot()
        preview = preview_removal(self.p.root, self.p.cfg, ["panel.copy"], scan)
        # Before the fix: a bundle change deleting "On", which panel.state.on reads.
        self.assertEqual(preview.changes, [])
        self.assertEqual(preview.manual_edits, [REGISTRY])
        self.assertEqual([(k.path, k.entry, k.keys, k.needed_by) for k in preview.kept],
                         [(BUNDLE, "On", ("panel.copy",), (("registry", "panel.state.on"),))])
        self.assertEqual(preview.as_dict()["kept"][0]["needed_by"], [{"resource": "registry", "key": "panel.state.on"}])
        self.assertIn("panel.state.on", preview.kept_lines(t)[0])
        writer = FakeWriter()
        out = apply_removal(preview, project="hub", target=TARGET_APPROVED, confirmed_by="cli", writer=writer)
        # No write and no count: the only value stays.
        self.assertEqual((writer.calls, out.writes, out.source_edits), ([], 0, (REGISTRY,)))
        self.assertEqual(self.p.snapshot(), before)

    def test_both_ids_removed_delete_the_entry_once(self):
        """Two unused IDs with one English, both picked: one entry removed, counted once, through C6."""
        self.add_registry_line("'panel.copy': 'Unused text',")
        preview = preview_removal(self.p.root, self.p.cfg, ["panel.copy", "panel.unused"], self.p.scan())
        self.assertEqual(preview.kept, [])
        self.assertEqual([(c.ref.path, c.file_keys) for c in preview.changes],
                         [(BUNDLE, ("Unused text", "Unused text"))])
        backups = Path(self.p.tmp.name) / "backups"
        project = ProjectRef.load(self.p.root, "demo_registry", backups)
        run_id = "keyscan-shared-entry-run"
        out = apply_removal(preview, project="demo_registry", target=TARGET_APPROVED, confirmed_by="cli",
                            writer=c6_writer(project, run_id, "removed as unused by the key scan"))
        self.assertTrue(end_run(run_id).ok)
        # Before the fix: 2, for one deleted value.
        self.assertEqual((out.writes, out.refused), (1, ()))
        self.assertEqual((self.p.root / BUNDLE).read_bytes(), preview.changes[0].after)
        self.assertNotIn(b"Unused text", (self.p.root / BUNDLE).read_bytes())
        self.assertIn(b'"On"', (self.p.root / BUNDLE).read_bytes())

    def test_refused_id_protects_the_shared_entry(self):
        """The first ID of a shared entry is refused: the second is not written through it, and is reported."""
        self.add_registry_line("'panel.copy': 'Unused text',")
        preview = preview_removal(self.p.root, self.p.cfg, ["panel.copy", "panel.unused"], self.p.scan())
        calls = []

        def refusing_first(ref, key, locale, resource="", source=""):
            """Refuse the first call, like a blocked text; record any other."""
            calls.append(key)
            if len(calls) == 1:
                raise RefusedWrite(f"{key} [{locale}] is blocked", reasons=["blocked"])

        out = apply_removal(preview, project="hub", target=TARGET_APPROVED, confirmed_by="cli", writer=refusing_first)
        self.assertEqual((calls, out.writes), (["panel.copy"], 0))
        self.assertEqual([r.key for r in out.refused], ["panel.copy", "panel.unused"])

    def test_resource_sharing_the_bundle_keeps_the_entry(self):
        """Another registry resource on the same bundle reads 'Unused text' under its own ID: the entry stays."""
        (self.p.root / "other").mkdir()
        (self.p.root / "other/strings-other.ts").write_text("export const O = {\n  'other.label': 'Unused text',\n};\n",
                                                           encoding="utf-8")
        (self.p.root / "other/use.ts").write_text("t('other.label');\n", encoding="utf-8")
        other = {"name": "other", "adapter": "ts_registry", "registries": ["other/strings-other.ts"],
                 "pattern": "l10n/bundle.l10n.{file_tag}.json", "locales": ["de"],
                 "key_scan": {"sources": ["other/use.ts"]}}
        resources = [self.p.cfg, other]
        scan = scan_project(self.p.root, resources)
        # The IDs differ, so the shared-file rule does not hold panel.unused: only the entry guard protects it.
        self.assertIn("panel.unused", scan.unused_keys("registry"))
        preview = remove.plan_removal(self.p.root, resources, [(self.p.cfg, ["panel.unused"])], scan)
        self.assertEqual(preview.changes, [])
        self.assertEqual([(k.entry, k.needed_by) for k in preview.kept], [("Unused text", (("other", "other.label"),))])


class SharedLanguageFileTests(unittest.TestCase):
    """Formats keyed by the text ID: a resource that shares the language file and keeps the ID keeps the entry."""

    def test_unscanned_resource_on_the_same_language_file_keeps_the_entry(self):
        """web is not scanned (its code may read unusedKey) and lists app_de.arb: the entry stays there."""
        p = Project("arb")
        self.addCleanup(p.close)
        (p.root / "lib/l10n/web_en.arb").write_text('{"@@locale": "en", "unusedKey": "Shown"}', encoding="utf-8")
        web = {"name": "web", "adapter": "arb", "source": "lib/l10n/web_en.arb",
               "pattern": "lib/l10n/app_{file_tag}.arb", "locales": ["de"], "key_scan": {"enabled": False}}
        resources = [p.cfg, web]
        scan = scan_project(p.root, resources)
        preview = remove.plan_removal(p.root, resources, [(p.cfg, ["unusedKey"])], scan)
        # Before the fix: app_de.arb lost "unusedKey", which web may still show.
        self.assertEqual([c.ref.path for c in preview.changes], ["lib/l10n/app_en.arb"])
        self.assertEqual([(k.path, k.entry, k.needed_by) for k in preview.kept],
                         [("lib/l10n/app_de.arb", "unusedKey", (("web", "unusedKey"),))])
        self.assertEqual(preview.unchecked, ())


class OnePlanTests(unittest.TestCase):
    """Review findings on one removal plan over several resources (each test failed before its fix).

    Pinned: a key goes through the write path under the resource that owns it, a same-ID entry of a second
    resource is never dropped, a text unused in every resource sharing its language file is removable when
    one of them is picked, a resource whose files cannot be listed stops the removal, and a refused ID of a
    shared entry keeps the entry for every ID.
    """

    def arb_with(self, name: str, english: dict, scanned: bool = True) -> tuple:
        """The ARB fixture plus resource *name* on its own English file and app's language file app_de.arb.

        Its code reads ``webUsed`` only: a scan that finds no read of its catalog is not trusted.
        """
        p = Project("arb")
        self.addCleanup(p.close)
        (p.root / f"lib/l10n/{name}_en.arb").write_text(json.dumps({"@@locale": "en", "webUsed": "Used", **english}),
                                                       encoding="utf-8")
        (p.root / name).mkdir()
        (p.root / name / "page.dart").write_text("final a = lookup('webUsed');\n", encoding="utf-8")
        key_scan = {"functions": ["lookup"], "sources": [f"{name}/**/*.dart"]} if scanned else {"enabled": False}
        other = {"name": name, "adapter": "arb", "source": f"lib/l10n/{name}_en.arb",
                 "pattern": "lib/l10n/app_{file_tag}.arb", "locales": ["de"], "key_scan": key_scan}
        return p, [p.cfg, other]

    def add_german(self, p: Project, key: str, value: str) -> None:
        """Add *key* to the shared German file app_de.arb."""
        path = p.root / "lib/l10n/app_de.arb"
        data = json.loads(path.read_text(encoding="utf-8"))
        data[key] = value
        path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")

    def c6(self, p: Project, preview, project: str, run_id: str):
        """Carry out *preview* through the real write path; the outcome after the run's re-verify."""
        backups = Path(p.tmp.name) / "backups"
        ref = ProjectRef.load(p.root, project, backups)
        # The test's own resources are the settings the write path resolves against.
        config = json.loads((p.root / ".saropa-translate/config.json").read_text(encoding="utf-8"))
        config["resources"] = self.resources
        (p.root / ".saropa-translate/config.json").write_text(json.dumps(config), encoding="utf-8")
        ref = ProjectRef.load(p.root, project, backups)
        out = apply_removal(preview, project=project, target=TARGET_APPROVED, confirmed_by="cli",
                            writer=c6_writer(ref, run_id, "removed as unused by the key scan"))
        self.assertTrue(end_run(run_id).ok)
        return out

    def test_second_resource_key_is_written_under_its_own_resource(self):
        """Finding 3. Before: webOnly was filed under app's ref and refused UNKNOWN_KEY. After: both removed."""
        p, self.resources = self.arb_with("web", {"webOnly": "Web only"})
        self.add_german(p, "webOnly", "Nur Web")
        scan = scan_project(p.root, self.resources)
        self.assertIn("webOnly", scan.unused_keys("web"))
        preview = remove.plan_removal(p.root, self.resources, [(p.cfg, ["unusedKey"]), (self.resources[1], ["webOnly"])],
                                      scan)
        out = self.c6(p, preview, "demo_arb", "keyscan-owner-run")
        self.assertEqual((out.writes, out.refused), (2, ()))
        german = (p.root / "lib/l10n/app_de.arb").read_bytes()
        self.assertNotIn(b"webOnly", german)
        self.assertNotIn(b"unusedKey", german)

    def test_same_id_with_other_english_on_one_bundle_is_not_dropped(self):
        """Finding 4. Before: the second resource's entry for the same ID was dropped, unlisted. After: both go."""
        p = Project("ts_registry")
        self.addCleanup(p.close)
        (p.root / "other").mkdir()
        # other.used is read, so the scan of "other" is trusted (one that finds no read is not).
        (p.root / "other/strings-other.ts").write_text(
            "export const O = {\n  'other.used': 'Used',\n  'panel.unused': 'Other unused',\n};\n", encoding="utf-8")
        (p.root / "other/use.ts").write_text("t('other.used');\n", encoding="utf-8")
        bundle = p.root / BUNDLE
        data = json.loads(bundle.read_text(encoding="utf-8"))
        data["Other unused"] = "Anderes"
        bundle.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
        other = {"name": "other", "adapter": "ts_registry", "registries": ["other/strings-other.ts"],
                 "pattern": "l10n/bundle.l10n.{file_tag}.json", "locales": ["de"],
                 "key_scan": {"sources": ["other/use.ts"]}}
        self.resources = [p.cfg, other]
        scan = scan_project(p.root, self.resources)
        self.assertIn("panel.unused", scan.unused_keys("other"))
        preview = remove.plan_removal(p.root, self.resources, [(p.cfg, ["panel.unused"]), (other, ["panel.unused"])], scan)
        self.assertEqual(preview.kept, [])
        self.assertEqual([sorted(c.file_keys) for c in preview.changes], [["Other unused", "Unused text"]])
        out = self.c6(p, preview, "demo_registry", "keyscan-same-id-run")
        # The level history keys a value by (file, ID, language), so both entries share one history: after the
        # first removal the second is refused by the write path. Never silent: it is listed and reported.
        self.assertEqual((out.writes, [r.key for r in out.refused]), (1, ["panel.unused"]))
        self.assertNotIn(b"Unused text", bundle.read_bytes())
        self.assertIn(b"Other unused", bundle.read_bytes())

    def test_unused_in_every_resource_sharing_the_language_file_is_removable(self):
        """Finding 6. Before: web's unused copy of the ID kept the entry, from every side, forever. After: removed."""
        p, self.resources = self.arb_with("web", {"unusedKey": "Never shown"})
        scan = scan_project(p.root, self.resources)
        self.assertIn("unusedKey", scan.unused_keys("web"))
        preview = remove.plan_removal(p.root, self.resources, [(p.cfg, ["unusedKey"])], scan)
        self.assertEqual(preview.kept, [])
        self.assertEqual(sorted(c.ref.path for c in preview.changes),
                         ["lib/l10n/app_de.arb", "lib/l10n/app_en.arb", "lib/l10n/web_en.arb"])
        self.assertIn("unusedKey", preview.as_dict()["removed_keys"])

    def test_reader_whose_files_cannot_be_listed_stops_the_removal(self):
        """Finding 7. Before: skipped, so an entry it may read was deleted. After: the removal stops with its fault."""
        p = Project("arb")
        self.addCleanup(p.close)
        broken = {"name": "broken", "adapter": "arb", "pattern": "lib/l10n/app_{file_tag}.arb", "locales": ["de"],
                  "key_scan": {"enabled": False}}
        resources = [p.cfg, broken]
        scan = scan_project(p.root, resources)
        with self.assertRaises(remove.KeyScanError) as caught:
            remove.plan_removal(p.root, resources, [(p.cfg, ["unusedKey"])], scan)
        self.assertIn("broken", str(caught.exception))

    def test_refused_id_of_a_shared_entry_keeps_it_for_every_id(self):
        """Before: the first ID deleted the entry and the blocked second ID was skipped. After: nothing is deleted."""
        p = Project("ts_registry")
        self.addCleanup(p.close)
        path = p.root / REGISTRY
        path.write_text(path.read_text(encoding="utf-8").replace("};", "  'panel.copy': 'Unused text',\n};", 1),
                        encoding="utf-8")
        from hub.memory._common import StringId
        from hub.memory.levels import LevelStore
        LevelStore.for_project(p.root).transition(StringId(BUNDLE, "panel.unused", "de"), "block", "owner", "o",
                                                  reason="r", initial="translated")
        self.resources = [p.cfg]
        before = (p.root / BUNDLE).read_bytes()
        preview = preview_removal(p.root, p.cfg, ["panel.copy", "panel.unused"], p.scan())
        out = self.c6(p, preview, "demo_registry", "keyscan-blocked-run")
        self.assertEqual(out.writes, 0)
        self.assertEqual(sorted(r.key for r in out.refused), ["panel.copy", "panel.unused"])
        self.assertEqual((p.root / BUNDLE).read_bytes(), before)


class SameIdTwoEnglishFilesTests(unittest.TestCase):
    """One ts_registry ID written in two English files of one resource, each with its own English.

    Regression (review item 5): the preview mapped the ID to the bundle key of the first English file only
    (``file_keys.setdefault``), so the second file's bundle entry was neither removed nor reported: the
    screen said the text was removed while a translation of it stayed in the bundle.
    """

    EXTRA = "extension/src/l10n/strings-extra.ts"

    def test_every_english_entry_of_the_id_is_removed_or_reported(self):
        """Both bundle entries are in the plan, and after the write each one is gone or listed as refused."""
        p = Project("ts_registry")
        self.addCleanup(p.close)
        # The registry glob (strings-*.ts) picks this second file up for the same resource.
        (p.root / self.EXTRA).write_text("export const EXTRA = {\n  'panel.unused': 'Extra unused',\n};\n",
                                         encoding="utf-8")
        bundle = p.root / BUNDLE
        data = json.loads(bundle.read_text(encoding="utf-8"))
        data["Extra unused"] = "Extra unbenutzt"
        bundle.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
        preview = preview_removal(p.root, p.cfg, ["panel.unused"], p.scan())
        # Before the fix: [["Unused text"]], "Extra unused" left out of the plan altogether.
        self.assertEqual([sorted(c.file_keys) for c in preview.changes], [["Extra unused", "Unused text"]])
        backups = Path(p.tmp.name) / "backups"
        ref = ProjectRef.load(p.root, "demo_registry", backups)
        run_id = "keyscan-two-english-run"
        out = apply_removal(preview, project="demo_registry", target=TARGET_APPROVED, confirmed_by="cli",
                            writer=c6_writer(ref, run_id, "removed as unused by the key scan"))
        self.assertTrue(end_run(run_id).ok)
        after = json.loads(bundle.read_text(encoding="utf-8"))
        refused_entries = {r.entry for r in out.refused}
        # The safety invariant: nothing the removal planned is silently left behind.
        for entry in ("Unused text", "Extra unused"):
            self.assertTrue(entry not in after or entry in refused_entries, entry)
        # The text whose entries left at least one language file counts as removed, once.
        self.assertEqual(out.removed_keys, ("panel.unused",))
        self.assertGreaterEqual(out.writes, 1)


if __name__ == "__main__":
    unittest.main()
