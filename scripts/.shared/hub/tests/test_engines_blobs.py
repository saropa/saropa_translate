"""Unused Ollama files (``hub.engines.blobs`` and ``engines blobs``): synthetic stores in temp folders only.

No model runs, no Ollama, no real model folder: every store is built under a temporary directory, so
nothing here can touch the owner's D:\\Ollama or F:\\Ollama. ``_hub_env`` makes any socket or process fail.
"""
from __future__ import annotations

import argparse
import contextlib
import io
import json
import ntpath
import os
import shutil
import sys
import tempfile
import types
import unittest
from pathlib import Path, PureWindowsPath
from unittest import mock

# Cache isolation first (repo rule), then the hub test environment.
_SHARED = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(_SHARED / "i18n" / "tests"))
import _isolation  # noqa: E402,F401
import _hub_env  # noqa: E402,F401  (after _isolation)

from hub.cli import engines as cli  # noqa: E402
from hub.engines import blob_origin, blobs, commands, trash  # noqa: E402

# Distinct 64-hex digests, so each synthetic blob has a valid sha256 file name.
USED = "a" * 64
USED2 = "b" * 64
ORPHAN = "c" * 64
ORPHAN2 = "d" * 64
CONFIG = "e" * 64


def make_blob(store: Path, digest: str, size: int, *, age_s: int = 10 * 24 * 3600, name: str | None = None) -> Path:
    """One blob file of *size* bytes whose mtime is *age_s* seconds old."""
    folder = store / "blobs"
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / (name or f"sha256-{digest}")
    path.write_bytes(b"x" * size)
    old = path.stat().st_mtime - age_s
    os.utime(path, (old, old))
    return path


def make_manifest(store: Path, tag: str, digests: list[str], *, v2: bool = False, text: str | None = None) -> Path:
    """A manifest under manifests/ (or manifests-v2/) naming *digests* (first is the config)."""
    path = store / ("manifests-v2" if v2 else "manifests") / "registry.ollama.ai" / "library" / "m" / tag
    path.parent.mkdir(parents=True, exist_ok=True)
    body = {"config": {"digest": f"sha256:{digests[0]}", "size": 1},
            "layers": [{"digest": f"sha256:{d}", "size": 1} for d in digests[1:]]}
    path.write_text(text if text is not None else json.dumps(body), encoding="utf-8")
    return path


BIN_ROOM = {"mode": "trash", "reason": "", "free_bytes": 10**12}


def fake_send(path: Path) -> int:
    """Stands in for the Shell: removes the item and records it, so no test touches the real Recycle Bin."""
    FAKE_BIN.append(path.name)
    if path.is_dir():
        shutil.rmtree(path)
    else:
        path.unlink()
    return 0


# Names the fake bin received, in order (reset per test by StoreCase.setUp).
FAKE_BIN: list[str] = []


class StoreCase(unittest.TestCase):
    """A temp folder per test, with the clock fixed so ages are exact."""

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)
        self.store = self.root / "store"
        # Plenty of free space unless a test says otherwise.
        patch = mock.patch.object(blobs, "_free_bytes", lambda p: 10**13)
        patch.start()
        self.addCleanup(patch.stop)
        # The Recycle Bin is always a fake with room; individual tests replace the plan to simulate a full bin.
        FAKE_BIN.clear()
        for target, value in ((trash, "_send"), (trash, "plan")):
            replacement = fake_send if value == "_send" else (lambda p, need: dict(BIN_ROOM))
            patcher = mock.patch.object(target, value, replacement)
            patcher.start()
            self.addCleanup(patcher.stop)
        # Server logs the preview may read: none unless a test writes one (never the real Ollama log).
        self.logs: list[Path] = []

    def standard(self, store: Path | None = None) -> Path:
        """One used model (config + weights) and one orphan, both old."""
        s = store or self.store
        make_manifest(s, "latest", [CONFIG, USED])
        make_blob(s, CONFIG, 10)
        make_blob(s, USED, 100)
        make_blob(s, ORPHAN, 5000)
        return s


class ScanTests(StoreCase):
    def test_orphan_found_and_referenced_kept(self) -> None:
        s = self.standard()
        r = blobs.scan(s)
        self.assertEqual([o["name"] for o in r["orphans"]], [f"sha256-{ORPHAN}"])
        self.assertEqual(r["orphan_bytes"], 5000)
        self.assertEqual(r["referenced_count"], 2)
        self.assertEqual(r["orphans"][0]["age_days"], 10)
        self.assertEqual(r["blocked"], "")

    def test_scan_changes_nothing(self) -> None:
        s = self.standard()
        before = sorted(p.name for p in (s / "blobs").iterdir())
        blobs.scan(s)
        self.assertEqual(before, sorted(p.name for p in (s / "blobs").iterdir()))

    def test_inner_models_layout(self) -> None:
        # The named folder is the data folder; the store sits in <named>/models.
        self.standard(self.store / "models")
        r = blobs.scan(self.store)
        self.assertEqual(r["orphan_count"], 1)
        self.assertTrue(r["store"].endswith("models"))

    def test_manifests_v2_counts_as_reference(self) -> None:
        make_manifest(self.store, "v2tag", [CONFIG, ORPHAN], v2=True)
        make_blob(self.store, CONFIG, 10)
        make_blob(self.store, ORPHAN, 50)
        self.assertEqual(blobs.scan(self.store)["orphan_count"], 0)

    def test_sorted_largest_first(self) -> None:
        s = self.standard()
        make_blob(s, ORPHAN2, 9000)
        self.assertEqual([o["bytes"] for o in blobs.scan(s)["orphans"]], [9000, 5000])

    def test_partial_file_skipped_and_blocks(self) -> None:
        s = self.standard()
        make_blob(s, USED, 7, name=f"sha256-{ORPHAN2}-partial")
        r = blobs.scan(s)
        self.assertEqual(r["partial_count"], 1)
        # The partial file is never an orphan.
        self.assertEqual(r["orphan_count"], 1)
        self.assertEqual(r["blocked"], "partial")
        self.assertTrue(r["busy"])

    def test_recent_orphan_blocks(self) -> None:
        s = self.standard()
        make_blob(s, ORPHAN2, 5, age_s=0)
        self.assertEqual(blobs.scan(s)["blocked"], "recent")

    def test_unreadable_manifest_blocks(self) -> None:
        s = self.standard()
        make_manifest(s, "broken", [CONFIG], text="{not json")
        r = blobs.scan(s)
        self.assertEqual(r["blocked"], "unreadable")
        self.assertEqual(len(r["unreadable"]), 1)

    def test_inactive_store_reported_not_orphaned(self) -> None:
        # OLLAMA_MODELS names <data>/models; <data> still holds an older, self-consistent store.
        data = self.root / "data"
        self.standard(data / "models")
        make_manifest(data, "old", [CONFIG, USED2])
        make_blob(data, CONFIG, 10)
        make_blob(data, USED2, 300)
        r = blobs.scan(data / "models")
        self.assertEqual(r["inactive_store"]["blob_bytes"], 310)
        self.assertEqual(r["orphan_count"], 1)


class DeleteTests(StoreCase):
    def test_delete_removes_only_orphans(self) -> None:
        s = self.standard()
        r = blobs.delete(s)
        self.assertEqual(r["freed_bytes"], 5000)
        names = sorted(p.name for p in (s / "blobs").iterdir())
        self.assertEqual(names, sorted([f"sha256-{CONFIG}", f"sha256-{USED}"]))

    def test_dry_run_removes_nothing(self) -> None:
        s = self.standard()
        r = blobs.delete(s, dry_run=True)
        self.assertEqual((r["count"], r["freed_bytes"]), (1, 5000))
        self.assertTrue((s / "blobs" / f"sha256-{ORPHAN}").exists())

    def test_refuses_while_partial_present(self) -> None:
        s = self.standard()
        make_blob(s, USED, 7, name=f"sha256-{ORPHAN2}-partial")
        with self.assertRaises(blobs.Refused) as ctx:
            blobs.delete(s)
        self.assertEqual(ctx.exception.code, "busy")
        self.assertTrue((s / "blobs" / f"sha256-{ORPHAN}").exists())

    def test_refuses_with_unreadable_manifest(self) -> None:
        s = self.standard()
        make_manifest(s, "broken", [CONFIG], text="[]x")
        with self.assertRaises(blobs.Refused) as ctx:
            blobs.delete(s)
        self.assertEqual(ctx.exception.code, "unreadable")
        self.assertTrue((s / "blobs" / f"sha256-{ORPHAN}").exists())

    def test_rescans_at_action_time(self) -> None:
        # A manifest written after an earlier scan makes the blob used; delete must see that.
        s = self.standard()
        blobs.scan(s)
        make_manifest(s, "late", [CONFIG, ORPHAN])
        self.assertEqual(blobs.delete(s)["count"], 0)
        self.assertTrue((s / "blobs" / f"sha256-{ORPHAN}").exists())

    def test_progress_reports_done_of_total(self) -> None:
        s = self.standard()
        seen: list[tuple[int, int]] = []
        blobs.delete(s, progress=lambda d, t, n: seen.append((d, t)))
        self.assertEqual(seen[-1], (5000, 5000))


class MoveTests(StoreCase):
    def test_move_to_other_folder_verifies_and_removes_original(self) -> None:
        s = self.standard()
        dest = self.root / "elsewhere"
        # Different drive is simulated, so the larger free-space rule applies and passes.
        with mock.patch.object(blobs, "_same_drive", lambda a, b: False):
            r = blobs.move(s, dest)
        self.assertEqual(r["freed_bytes"], 5000)
        self.assertEqual((dest / f"sha256-{ORPHAN}").stat().st_size, 5000)
        self.assertFalse((s / "blobs" / f"sha256-{ORPHAN}").exists())
        # Used blobs stay; no half-copied file is left behind.
        self.assertTrue((s / "blobs" / f"sha256-{USED}").exists())
        self.assertEqual([p.name for p in dest.iterdir() if p.name.endswith(blobs.MOVING_SUFFIX)], [])

    def test_move_dry_run_creates_nothing(self) -> None:
        s = self.standard()
        dest = self.root / "elsewhere"
        r = blobs.move(s, dest, dry_run=True)
        self.assertEqual(r["count"], 1)
        self.assertFalse(dest.exists())
        self.assertTrue((s / "blobs" / f"sha256-{ORPHAN}").exists())

    def test_refuses_destination_inside_store(self) -> None:
        s = self.standard()
        with self.assertRaises(blobs.Refused) as ctx:
            blobs.move(s, s / "blobs" / "spare")
        self.assertEqual(ctx.exception.code, "dest_inside_store")
        self.assertTrue((s / "blobs" / f"sha256-{ORPHAN}").exists())

    def test_refuses_destination_containing_store(self) -> None:
        s = self.standard()
        with self.assertRaises(blobs.Refused) as ctx:
            blobs.move(s, self.root)
        self.assertEqual(ctx.exception.code, "dest_contains_store")

    def test_refuses_same_drive_low_space(self) -> None:
        s = self.standard()
        with mock.patch.object(blobs, "_free_bytes", lambda p: 1_000_000), mock.patch.object(blobs, "_same_drive", lambda a, b: True):
            with self.assertRaises(blobs.Refused) as ctx:
                blobs.move(s, self.root / "near")
        self.assertEqual(ctx.exception.code, "dest_low_space")
        self.assertTrue((s / "blobs" / f"sha256-{ORPHAN}").exists())

    def test_refuses_other_drive_without_room_for_the_files(self) -> None:
        s = self.standard()
        with mock.patch.object(blobs, "_free_bytes", lambda p: 5000), mock.patch.object(blobs, "_same_drive", lambda a, b: False):
            with self.assertRaises(blobs.Refused) as ctx:
                blobs.move(s, self.root / "far")
        self.assertEqual(ctx.exception.code, "dest_low_space")

    def test_size_mismatch_keeps_original(self) -> None:
        s = self.standard()
        dest = self.root / "elsewhere"
        # A copy that loses a byte (a full disk): the size check must fail and keep the original.
        def short(src, target, on_bytes):
            """Copy then truncate the temp file, as a full disk would, before the size check."""
            temp = target.with_name(target.name + blobs.MOVING_SUFFIX)
            temp.write_bytes(b"x" * (src.stat().st_size - 1))
            if temp.stat().st_size != src.stat().st_size:
                temp.unlink()
                raise OSError("size differs after copy")
        with mock.patch.object(blobs, "_copy_verified", short), mock.patch.object(blobs, "_same_drive", lambda a, b: False):
            r = blobs.move(s, dest)
        self.assertEqual(r["count"], 0)
        self.assertEqual(len(r["failed"]), 1)
        self.assertTrue((s / "blobs" / f"sha256-{ORPHAN}").exists())

    def test_refuses_while_busy(self) -> None:
        s = self.standard()
        make_blob(s, USED, 7, name=f"sha256-{ORPHAN2}-partial")
        with self.assertRaises(blobs.Refused) as ctx:
            blobs.move(s, self.root / "elsewhere")
        self.assertEqual(ctx.exception.code, "busy")


class SafetyTests(StoreCase):
    """Defects found in review: raced manifests, capital digests, links, half copies, relative destinations."""

    def test_manifest_written_after_the_scan_protects_its_blob(self) -> None:
        s = self.standard()
        real = blobs.scan

        def scan_then_pull_finishes(store):
            found = real(store)
            # A pull finishes between the scan and the removal: its manifest now names the orphan.
            make_manifest(s, "fresh", [CONFIG, ORPHAN])
            return found

        with mock.patch.object(blobs, "scan", scan_then_pull_finishes):
            r = blobs.delete(s)
        self.assertEqual(r["count"], 0)
        self.assertEqual(len(r["failed"]), 1)
        self.assertTrue((s / "blobs" / f"sha256-{ORPHAN}").exists())

    def test_manifest_with_capital_hex_still_protects_the_blob(self) -> None:
        make_manifest(self.store, "caps", [CONFIG.upper(), ORPHAN.upper()])
        make_blob(self.store, CONFIG, 10)
        make_blob(self.store, ORPHAN, 50)
        self.assertEqual(blobs.scan(self.store)["orphan_count"], 0)

    def test_move_removes_the_half_copy_when_the_copy_fails(self) -> None:
        s = self.standard()
        dest = self.root / "dest"
        with mock.patch.object(blobs, "CHUNK", 1000):
            real_replace = os.replace

            def broken(a, b):
                raise OSError("disk full")

            with mock.patch.object(os, "replace", broken):
                r = blobs.move(s, dest)
            self.assertEqual(os.replace, real_replace)
        self.assertEqual(len(r["failed"]), 1)
        self.assertEqual([p.name for p in dest.iterdir()], [])
        self.assertTrue((s / "blobs" / f"sha256-{ORPHAN}").exists())

    def test_relative_destination_is_refused(self) -> None:
        s = self.standard()
        with self.assertRaises(blobs.Refused) as ctx:
            blobs.move(s, Path("relative"))
        self.assertEqual(ctx.exception.code, "dest_relative")

    def test_trash_route_is_refused_when_the_bin_cannot_take_it(self) -> None:
        s = self.standard()
        with mock.patch.object(trash, "plan", lambda p, need: {"mode": "permanent", "reason": "too_big", "free_bytes": 1}):
            with self.assertRaises(blobs.Refused) as ctx:
                blobs.delete(s, to_trash=True)
        self.assertEqual((ctx.exception.code, ctx.exception.detail), ("trash_unavailable", "too_big"))
        self.assertTrue((s / "blobs" / f"sha256-{ORPHAN}").exists())

    def test_trash_delete_uses_the_bin_and_reports_it(self) -> None:
        s = self.standard()
        r = blobs.delete(s, to_trash=True)
        self.assertTrue(r["trashed"])
        self.assertEqual(FAKE_BIN, [f"sha256-{ORPHAN}"])
        self.assertTrue((s / "blobs" / f"sha256-{USED}").exists())

    def test_link_inside_a_stray_store_is_refused(self) -> None:
        self.standard()
        stray = self.root / "OllamaModels"
        make_manifest(stray, "old", [CONFIG, USED2])
        make_blob(stray, CONFIG, 10)
        elsewhere = self.root / "precious"
        elsewhere.mkdir()
        (elsewhere / "keep.txt").write_text("keep", encoding="utf-8")
        link = stray / "blobs" / "sub"
        try:
            os.symlink(elsewhere, link, target_is_directory=True)
        except (OSError, NotImplementedError):
            self.skipTest("symlinks not permitted on this machine")
        with self.assertRaises(blobs.Refused) as ctx:
            blobs.delete_store(stray, self.store)
        self.assertEqual(ctx.exception.code, "link_inside")
        self.assertTrue((elsewhere / "keep.txt").exists())

    def test_require_listed_refuses_an_unlisted_folder_and_accepts_a_listed_one(self) -> None:
        self.standard()
        stray = self.root / "OllamaModels"
        make_manifest(stray, "old", [CONFIG, USED2])
        make_blob(stray, USED2, 50)
        blobs.require_listed(stray, self.store, [], roots=[self.root])
        with tempfile.TemporaryDirectory() as other:
            odd = Path(other) / "odd"
            make_blob(odd, USED2, 5)
            with self.assertRaises(blobs.Refused) as ctx:
                blobs.require_listed(odd, self.store, [], roots=[self.root])
            self.assertEqual(ctx.exception.code, "not_listed")

    def test_protected_folder_is_refused_whole(self) -> None:
        self.standard()
        stray = self.root / "OllamaModels"
        make_manifest(stray, "old", [CONFIG, USED2])
        make_blob(stray, USED2, 50)
        with self.assertRaises(blobs.Refused):
            blobs.delete_store(stray, self.store, protect=[str(stray)])
        with self.assertRaises(blobs.Refused):
            blobs.move_store(stray, self.store, self.root / "dest", protect=[str(stray)])


class StoreRowFactsTests(StoreCase):
    """The store row's disk label and dates: per platform, no real disk or folder."""

    def test_row_carries_iso_dates_and_a_disk_label(self) -> None:
        s = self.root / "s"
        make_blob(s, USED, 10, age_s=3600)
        row = blobs.store_row(s, False)
        # Local ISO days (YYYY-MM-DD), and a where label whose kind is one of the four the page words.
        self.assertRegex(row["created"], r"^\d{4}-\d{2}-\d{2}$")
        self.assertRegex(row["updated"], r"^\d{4}-\d{2}-\d{2}$")
        self.assertIn(row["where"]["kind"], {"drive", "volume", "boot", "none"})

    def test_updated_is_the_newest_file_or_the_folder_when_empty(self) -> None:
        s = self.root / "s"
        old = make_blob(s, USED, 10, age_s=40 * 24 * 3600)
        new = make_blob(s, USED2, 10, age_s=2 * 24 * 3600)
        self.assertEqual(blobs.folder_updated(s, [old.stat().st_mtime, new.stat().st_mtime]), new.stat().st_mtime)
        self.assertEqual(blobs.folder_updated(s, []), s.stat().st_mtime)

    def test_where_label_per_platform(self) -> None:
        with mock.patch.object(blobs.sys, "platform", "darwin"):
            self.assertEqual(blobs.where_label(Path("/Volumes/Backup/Ollama")), {"kind": "volume", "name": "Backup"})
            self.assertEqual(blobs.where_label(Path("/Users/me/.ollama/models")), {"kind": "boot", "name": ""})
        with mock.patch.object(blobs.sys, "platform", "linux"):
            self.assertEqual(blobs.where_label(Path("/home/me/.ollama")), {"kind": "none", "name": ""})

    def test_created_falls_back_to_mtime_without_a_birth_time(self) -> None:
        s = self.root / "s"
        s.mkdir()
        # A stat result with no st_birthtime (and a different ctime), so the fallback really runs on any host OS
        # (Windows Python 3.12+ and macOS expose a birth time on a real stat).
        fake = types.SimpleNamespace(st_mtime=1000.0, st_ctime=2000.0)
        with mock.patch.object(blobs.sys, "platform", "linux"), mock.patch.object(Path, "stat", return_value=fake):
            self.assertEqual(blobs.folder_created(s), 1000.0)
        # Windows without a birth time keeps the creation-time meaning of st_ctime.
        with mock.patch.object(blobs.sys, "platform", "win32"), mock.patch.object(Path, "stat", return_value=fake):
            self.assertEqual(blobs.folder_created(s), 2000.0)

    def test_created_prefers_the_birth_time_when_present(self) -> None:
        s = self.root / "s"
        s.mkdir()
        fake = types.SimpleNamespace(st_mtime=1000.0, st_ctime=2000.0, st_birthtime=500.0)
        with mock.patch.object(blobs.sys, "platform", "win32"), mock.patch.object(Path, "stat", return_value=fake):
            self.assertEqual(blobs.folder_created(s), 500.0)

    def test_network_path_is_not_a_drive(self) -> None:
        # ntpath keeps the test independent of the host OS: a UNC share has no drive letter to label.
        with mock.patch.object(blobs.sys, "platform", "win32"), mock.patch.object(blobs.os.path, "splitdrive", ntpath.splitdrive):
            # PureWindowsPath: since Python 3.13 a POSIX Path prints "F:/Ollama" as "./F:/Ollama", which has no drive.
            self.assertEqual(blobs.where_label(PureWindowsPath("//nas/models/ollama")), {"kind": "none", "name": ""})
            self.assertEqual(blobs.where_label(PureWindowsPath("F:/Ollama")), {"kind": "drive", "name": "F:"})


class QuotingTests(unittest.TestCase):
    """``commands.ollama_models_command``: a folder name is text in the pasted line, never shell code."""

    def test_posix_names_are_single_quoted(self) -> None:
        f = commands.ollama_models_command
        self.assertEqual(f("/a b/$(id)", False), "export OLLAMA_MODELS='/a b/$(id)'")
        self.assertEqual(f("/a`id`", False), "export OLLAMA_MODELS='/a`id`'")
        self.assertEqual(f('/a"b', False), "export OLLAMA_MODELS='/a\"b'")
        self.assertEqual(f("/it's", False), "export OLLAMA_MODELS='/it'\\''s'")
        self.assertEqual(f("/plain", False), "export OLLAMA_MODELS='/plain'")

    def test_windows_plain_name_keeps_setx_and_risky_names_get_the_literal_form(self) -> None:
        f = commands.ollama_models_command
        self.assertEqual(f("D:\\my models", True), 'setx OLLAMA_MODELS "D:\\my models"')
        literal = "[Environment]::SetEnvironmentVariable('OLLAMA_MODELS', '%s', 'User')"
        self.assertEqual(f("D:\\a$b", True), literal % "D:\\a$b")
        self.assertEqual(f("D:\\a`b", True), literal % "D:\\a`b")
        self.assertEqual(f("D:\\it's", True), literal % "D:\\it''s")
        self.assertEqual(f("D:\\100%", True), literal % "D:\\100%")
        self.assertEqual(f("D:\\m\\", True), literal % "D:\\m\\")


class TrashTests(unittest.TestCase):
    """``trash.plan``: the Recycle Bin is trusted only when it can hold the item; nothing real is queried."""

    def plan(self, state: dict, need: int, *, available: bool = True) -> dict:
        with mock.patch.object(trash, "available", lambda: available), \
                mock.patch.object(trash, "_bin_state", lambda root: state):
            return trash.plan(Path("C:\\x"), need)

    def test_room_means_trash(self) -> None:
        r = self.plan({"fixed": True, "enabled": True, "capacity": 100, "used": 20, "assumed": False}, 80)
        self.assertEqual((r["mode"], r["reason"], r["free_bytes"]), ("trash", "", 80))

    def test_item_over_the_free_room_is_permanent(self) -> None:
        r = self.plan({"fixed": True, "enabled": True, "capacity": 100, "used": 20, "assumed": False}, 81)
        self.assertEqual((r["mode"], r["reason"]), ("permanent", "too_big"))

    def test_switched_off_removable_unreadable_and_other_platforms(self) -> None:
        base = {"fixed": True, "enabled": True, "capacity": 100, "used": 0, "assumed": False}
        self.assertEqual(self.plan({**base, "enabled": False}, 1)["reason"], "disabled")
        self.assertEqual(self.plan({**base, "fixed": False}, 1)["reason"], "not_fixed")
        self.assertEqual(self.plan({**base, "used": None}, 1)["reason"], "unknown")
        self.assertEqual(self.plan(base, 1, available=False)["reason"], "platform")

    def test_send_fails_when_the_item_is_still_there(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            f = Path(tmp) / "x"
            f.write_bytes(b"1")
            # A Shell that says "done" but leaves the file is not believed.
            with mock.patch.object(trash, "_send", lambda p: 0), self.assertRaises(OSError):
                trash.send(f)
            with mock.patch.object(trash, "_send", lambda p: 5), self.assertRaises(OSError):
                trash.send(f)


class UnusedModelTests(unittest.TestCase):
    def test_keeps_default_hub_and_registry_models(self) -> None:
        installed = [{"tag": "qwen3:8b", "size_bytes": 5}, {"tag": "old:1b", "size_bytes": 9}, {"tag": "reg:2b", "size_bytes": 7},
                     {"tag": "hubm:1b", "size_bytes": 1}, {"tag": "bad:1", "error": "x"}]
        rows = blobs.unused_models(installed, lambda tag: tag == "reg:2b", {"qwen3:8b", "hubm:1b"})
        self.assertEqual([r["tag"] for r in rows], ["old:1b"])


class OriginPreviewTests(StoreCase):
    """The "before you delete" preview: origin from other stores' manifests, last use from the server log."""

    def setUp(self) -> None:
        super().setUp()
        self.old = self.root / "old_store"

    def write_log(self, *lines: str) -> Path:
        """A synthetic server log in the temp folder."""
        log = self.root / "logs" / "server.log"
        log.parent.mkdir(parents=True, exist_ok=True)
        log.write_text(os.linesep.join(lines) + os.linesep, encoding="utf-8")
        self.logs = [log]
        return log

    def test_origin_known_from_an_older_store_manifest_and_log(self) -> None:
        s = self.standard()
        # The same model survives in an older folder; its manifest names the orphan's digest.
        make_manifest(self.old, "8b", [CONFIG, ORPHAN])
        self.write_log(f"time=2026-10-02T09:00:00.1+11:00 level=INFO msg=load model=/m/blobs/sha256-{ORPHAN}",
                       f"time=2026-10-20T09:00:00.1+11:00 level=INFO msg=load model=/m/blobs/sha256-{ORPHAN}",
                       f"time=2026-11-01T09:00:00.1+11:00 level=INFO msg=other sha256-{USED}")
        found = blobs.scan(s)
        row = blob_origin.annotate(found["orphans"], Path(found["blobs_dir"]), [self.old], self.logs)[0]
        self.assertEqual((row["model"], row["origin_known"], row["last_used"]), ("m:8b", True, "2026-10-20"))
        self.assertRegex(row["modified"], r"^\d{4}-\d{2}-\d{2}$")
        self.assertRegex(row["model_date"], r"^\d{4}-\d{2}-\d{2}$")
        # Old fields stay.
        self.assertEqual((row["bytes"], row["age_days"]), (5000, 10))

    def test_origin_unknown_when_nothing_names_the_file(self) -> None:
        s = self.standard()
        row = blob_origin.annotate(blobs.scan(s)["orphans"], s / "blobs", [], [])[0]
        self.assertEqual((row["model"], row["model_date"], row["last_used"], row["origin_known"]), (None, None, None, False))
        self.assertIsNotNone(row["modified"])

    def test_log_alone_gives_a_date_but_no_model(self) -> None:
        s = self.standard()
        self.write_log(f"time=2026-09-05T01:02:03Z level=INFO sha256:{ORPHAN}")
        row = blob_origin.annotate(blobs.scan(s)["orphans"], s / "blobs", [], self.logs)[0]
        self.assertEqual((row["model"], row["origin_known"], row["last_used"]), (None, False, "2026-09-05"))

    def test_unreadable_other_manifest_is_skipped_not_fatal(self) -> None:
        s = self.standard()
        make_manifest(self.old, "bad", [CONFIG], text="{not json")
        row = blob_origin.annotate(blobs.scan(s)["orphans"], s / "blobs", [self.old], [])[0]
        self.assertFalse(row["origin_known"])

    def test_partial_files_are_skipped_and_referenced_never_listed(self) -> None:
        s = self.standard()
        make_blob(s, "f" * 64, 700, name=f"sha256-{'f' * 64}-partial-0")
        # A log line and an old manifest naming the USED digest must not turn it into an orphan.
        make_manifest(self.old, "x", [CONFIG, USED])
        self.write_log(f"time=2026-10-02T09:00:00Z sha256-{USED}")
        found = blobs.scan(s)
        rows = blob_origin.annotate(found["orphans"], Path(found["blobs_dir"]), [self.old], self.logs)
        self.assertEqual([r["name"] for r in rows], [f"sha256-{ORPHAN}"])
        self.assertEqual(found["partial_count"], 1)

    def test_scan_json_adds_the_fields_and_keeps_the_old_ones(self) -> None:
        self.standard()
        make_manifest(self.old, "8b", [CONFIG, ORPHAN])
        self.write_log(f"time=2026-10-20T09:00:00Z sha256-{ORPHAN}")
        # The old folder is found as a store, so its manifest is read.
        with mock.patch.object(blobs, "discover", lambda active, extra, **kw: (
                [blobs.store_row(self.store, True), blobs.store_row(self.old, False)], False)):
            _code, out, _ = self.run_cli("blobs", "--scan", "--format", "json")
        row = json.loads(out)["orphans"][0]
        self.assertEqual((row["name"], row["bytes"], row["model"], row["last_used"]), (f"sha256-{ORPHAN}", 5000, "m:8b", "2026-10-20"))

    def test_delete_still_refuses_nothing_new(self) -> None:
        # The preview reads only: a delete after an annotate removes exactly the orphan, as before.
        s = self.standard()
        blob_origin.annotate(blobs.scan(s)["orphans"], s / "blobs", [self.old], [])
        self.assertEqual(blobs.delete(s)["removed"], [f"sha256-{ORPHAN}"])


class CliTests(StoreCase):
    """The ``engines blobs`` subcommand: a mode flag is required, and each action needs its own."""

    # Other folders the run treats as in use (a test sets this to simulate the app setting or the variable).
    protected: list = []

    def parse(self, *argv: str) -> argparse.Namespace:
        parser = argparse.ArgumentParser()
        cli.configure(parser)
        return parser.parse_args(list(argv))

    def run_cli(self, *argv: str) -> tuple[int, str, str]:
        args = self.parse(*argv)
        out, err = io.StringIO(), io.StringIO()
        with mock.patch.object(cli, "_active_store", lambda: (self.store, "env")), \
                mock.patch.object(cli, "_known_stores", lambda root: []), \
                mock.patch.object(cli, "_protected_stores", lambda root: self.protected), \
                mock.patch.object(cli, "_origin_logs", lambda: list(self.logs)), \
                mock.patch.object(blobs, "fixed_roots", lambda: [self.root]), \
                mock.patch.object(cli, "_unused_models", lambda a, r: [{"tag": "old:1b", "bytes": 9}]), \
                mock.patch.object(cli, "_selected_tags", lambda a, r: set()), \
                contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            # _selected_tags is a fake: the real one reads the model choice and this PC's graphics card.
            code = cli._blobs(args, self.root)
        return code, out.getvalue(), err.getvalue()

    def test_no_mode_flag_is_a_usage_error(self) -> None:
        with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit) as ctx:
            self.parse("blobs")
        self.assertEqual(ctx.exception.code, 2)

    def test_scan_json_lists_orphans_and_unused_models(self) -> None:
        self.standard()
        code, out, _ = self.run_cli("blobs", "--scan", "--format", "json")
        doc = json.loads(out)
        self.assertEqual((code, doc["orphan_count"], doc["unused_models"][0]["tag"]), (0, 1, "old:1b"))

    def test_delete_dry_run_changes_nothing(self) -> None:
        s = self.standard()
        code, out, _ = self.run_cli("blobs", "--delete", "--dry-run", "--format", "json")
        self.assertEqual(code, 0)
        self.assertTrue(json.loads(out)["dry_run"])
        self.assertTrue((s / "blobs" / f"sha256-{ORPHAN}").exists())

    def test_delete_frees_and_says_so(self) -> None:
        s = self.standard()
        code, out, _ = self.run_cli("blobs", "--delete", "--format", "json")
        self.assertEqual(code, 0)
        # Delete goes to the Recycle Bin by default, and the line says the space returns only when it is emptied.
        self.assertIn("Moved to the Recycle Bin. Empty it to free", json.loads(out)["summary"])
        self.assertEqual(FAKE_BIN, [f"sha256-{ORPHAN}"])
        self.assertFalse((s / "blobs" / f"sha256-{ORPHAN}").exists())

    def test_permanent_delete_needs_its_flag_and_says_so(self) -> None:
        s = self.standard()
        code, out, _ = self.run_cli("blobs", "--delete", "--permanent", "--format", "json")
        self.assertEqual(code, 0)
        self.assertIn("Deleted permanently.", json.loads(out)["summary"])
        self.assertEqual(FAKE_BIN, [])
        self.assertFalse((s / "blobs" / f"sha256-{ORPHAN}").exists())

    def test_full_bin_refuses_instead_of_deleting_for_good(self) -> None:
        s = self.standard()
        full = {"mode": "permanent", "reason": "too_big", "free_bytes": 10}
        with mock.patch.object(trash, "plan", lambda p, need: dict(full)):
            code, out, _ = self.run_cli("blobs", "--delete", "--format", "json")
        self.assertEqual(code, 2)
        self.assertIn("--permanent", json.loads(out)["summary"])
        self.assertTrue((s / "blobs" / f"sha256-{ORPHAN}").exists())

    def test_permanent_without_delete_is_refused(self) -> None:
        s = self.standard()
        code, _, _ = self.run_cli("blobs", "--move", str(self.root / "elsewhere"), "--permanent", "--format", "json")
        self.assertEqual(code, 2)
        self.assertTrue((s / "blobs" / f"sha256-{ORPHAN}").exists())

    def test_relative_or_empty_move_destination_is_refused(self) -> None:
        s = self.standard()
        for dest in ("", "relative/dir"):
            code, _, _ = self.run_cli("blobs", "--move", dest, "--format", "json")
            self.assertEqual(code, 2, dest)
        self.assertTrue((s / "blobs" / f"sha256-{ORPHAN}").exists())

    def test_scan_carries_the_trash_plan_for_each_target(self) -> None:
        self.standard()
        _, out, _ = self.run_cli("blobs", "--scan", "--format", "json")
        doc = json.loads(out)
        self.assertEqual(doc["trash"]["mode"], "trash")
        self.assertTrue(all("trash" in row for row in doc["stores"]))

    def test_refusal_exits_2_with_summary(self) -> None:
        s = self.standard()
        make_blob(s, USED, 7, name=f"sha256-{ORPHAN2}-partial")
        code, out, _ = self.run_cli("blobs", "--delete", "--format", "json")
        self.assertEqual(code, 2)
        self.assertIn("download", json.loads(out)["summary"])

    def test_move_into_store_refused(self) -> None:
        s = self.standard()
        code, _, _ = self.run_cli("blobs", "--move", str(s / "blobs" / "x"), "--format", "json")
        self.assertEqual(code, 2)
        self.assertTrue((s / "blobs" / f"sha256-{ORPHAN}").exists())


class StrayStoreTests(StoreCase):
    """Stores outside the active folder: found, listed once, and acted on as whole model folders only."""

    def setUp(self) -> None:
        super().setUp()
        # The active store holds one used model and one orphan; the stray one is a self-consistent older store.
        self.standard()
        self.stray = self.root / "OllamaModels"
        make_manifest(self.stray, "old", [CONFIG, USED2])
        make_blob(self.stray, CONFIG, 10)
        make_blob(self.stray, USED2, 300)

    def test_discover_lists_each_store_once_active_first(self) -> None:
        rows, cut = blobs.discover(self.store, [self.stray, str(self.stray).upper()], roots=[self.root])
        self.assertEqual([r["path"] for r in rows], [str(self.store), str(self.stray)])
        self.assertEqual((rows[0]["active"], rows[1]["active"], cut), (True, False, False))
        self.assertEqual(rows[1]["blob_count"], 2)
        self.assertGreater(rows[1]["bytes"], 310)

    def test_discover_skips_system_folders_and_depth(self) -> None:
        # A store inside a skipped folder, and one deeper than the search looks, are not found.
        make_blob(self.root / "node_modules" / "x", USED, 5)
        make_blob(self.root / "a" / "b" / "c" / "d", USED, 5)
        rows, _ = blobs.discover(self.store, [], roots=[self.root])
        self.assertEqual([r["path"] for r in rows], [str(self.store), str(self.stray)])

    def test_discover_reports_a_cut_search(self) -> None:
        ticks = iter(range(0, 100000, 100))
        _rows, cut = blobs.discover(self.store, [], roots=[self.root], clock=lambda: next(ticks))
        self.assertTrue(cut)

    def test_install_folder_store_flagged_as_holding_program(self) -> None:
        (self.stray / "ollama.exe").write_bytes(b"x")
        self.assertTrue(blobs.store_row(self.stray, False)["holds_program"])

    def test_delete_stray_store_removes_model_folders_only(self) -> None:
        (self.stray / "ollama.exe").write_bytes(b"x")
        r = blobs.delete_store(self.stray, self.store)
        self.assertGreater(r["freed_bytes"], 300)
        self.assertFalse((self.stray / "blobs").exists())
        self.assertFalse((self.stray / "manifests").exists())
        # The program beside the store stays; the active store is untouched.
        self.assertTrue((self.stray / "ollama.exe").exists())
        self.assertTrue((self.store / "blobs" / f"sha256-{ORPHAN}").exists())

    def test_delete_stray_dry_run(self) -> None:
        blobs.delete_store(self.stray, self.store, dry_run=True)
        self.assertTrue((self.stray / "blobs" / f"sha256-{USED2}").exists())

    def test_active_store_refused_whole(self) -> None:
        with self.assertRaises(blobs.Refused) as ctx:
            blobs.delete_store(self.store, self.store)
        self.assertEqual(ctx.exception.code, "active_store")

    def test_store_beside_active_inside_one_folder_is_safe(self) -> None:
        # Install-folder layout: the stray store's parts sit beside the active store's folder (<install>/models).
        install = self.root / "install"
        active = install / "models"
        self.standard(active)
        make_manifest(install, "old", [CONFIG, USED2])
        make_blob(install, CONFIG, 10)
        make_blob(install, USED2, 40)
        blobs.delete_store(install, active)
        self.assertTrue((active / "blobs" / f"sha256-{ORPHAN}").exists())
        self.assertFalse((install / "blobs").exists())

    def test_busy_stray_store_refused(self) -> None:
        make_blob(self.stray, USED, 7, name=f"sha256-{ORPHAN2}-partial")
        with self.assertRaises(blobs.Refused) as ctx:
            blobs.delete_store(self.stray, self.store)
        self.assertEqual(ctx.exception.code, "busy")

    def test_move_stray_store_verifies_and_keeps_layout(self) -> None:
        dest = self.root / "kept"
        with mock.patch.object(blobs, "_same_drive", lambda a, b: False):
            r = blobs.move_store(self.stray, self.store, dest)
        self.assertEqual(r["failed"], [])
        self.assertEqual((dest / "blobs" / f"sha256-{USED2}").stat().st_size, 300)
        self.assertTrue((dest / "manifests").is_dir())
        self.assertFalse((self.stray / "blobs").exists())

    def test_move_refuses_destination_inside_active_or_with_store_folders(self) -> None:
        with self.assertRaises(blobs.Refused) as a:
            blobs.move_store(self.stray, self.store, self.store / "sub")
        self.assertIn(a.exception.code, ("dest_conflict", "dest_inside_store"))
        make_blob(self.root / "merge", USED, 5)
        with self.assertRaises(blobs.Refused) as b:
            blobs.move_store(self.stray, self.store, self.root / "merge")
        self.assertEqual(b.exception.code, "dest_conflict")
        self.assertTrue((self.stray / "blobs").exists())

    def test_ignore_is_persisted_per_path(self) -> None:
        blobs.ignore(self.root, str(self.stray))
        blobs.ignore(self.root, str(self.stray).upper())
        self.assertEqual(len(blobs.load_ignored(self.root)), 1)

    def test_damaged_ignore_file_hides_nothing(self) -> None:
        f = self.root / "models" / "ignored_stores.json"
        f.parent.mkdir(parents=True)
        f.write_text("{bad", encoding="utf-8")
        self.assertEqual(blobs.load_ignored(self.root), [])


class StrayCliTests(CliTests):
    """The same CLI harness, with a stray store beside the active one."""

    def setUp(self) -> None:
        super().setUp()
        self.standard()
        self.stray = self.root / "OllamaModels"
        make_manifest(self.stray, "old", [CONFIG, USED2])
        make_blob(self.stray, CONFIG, 10)
        make_blob(self.stray, USED2, 300)

    def test_scan_lists_stores_and_hides_ignored(self) -> None:
        _, out, _ = self.run_cli("blobs", "--scan", "--format", "json")
        stores = json.loads(out)["stores"]
        self.assertEqual([(s["active"], s["path"]) for s in stores], [(True, str(self.store)), (False, str(self.stray))])
        code, _, _ = self.run_cli("blobs", "--ignore", str(self.stray), "--format", "json")
        self.assertEqual(code, 0)
        _, out, _ = self.run_cli("blobs", "--scan", "--format", "json")
        self.assertEqual([s["path"] for s in json.loads(out)["stores"]], [str(self.store)])

    def test_delete_with_store_flag_acts_on_that_store_only(self) -> None:
        code, out, _ = self.run_cli("blobs", "--delete", "--permanent", "--store", str(self.stray), "--format", "json")
        self.assertEqual(code, 0)
        self.assertIn("Deleted permanently", json.loads(out)["summary"])
        self.assertFalse((self.stray / "blobs").exists())
        self.assertTrue((self.store / "blobs" / f"sha256-{ORPHAN}").exists())

    def test_store_flag_naming_the_active_store_is_refused(self) -> None:
        code, _out, _ = self.run_cli("blobs", "--delete", "--store", str(self.store), "--format", "json")
        self.assertEqual(code, 2)
        self.assertTrue((self.store / "blobs" / f"sha256-{USED}").exists())

    def test_store_flag_to_the_recycle_bin_sends_each_model_folder(self) -> None:
        code, out, _ = self.run_cli("blobs", "--delete", "--store", str(self.stray), "--format", "json")
        self.assertEqual(code, 0)
        self.assertIn("Moved to the Recycle Bin", json.loads(out)["summary"])
        self.assertEqual(sorted(FAKE_BIN), ["blobs", "manifests"])
        self.assertFalse((self.stray / "blobs").exists())

    def test_store_flag_outside_the_scan_list_is_refused(self) -> None:
        # Holds a blobs folder, but sits outside every searched drive root and every known location.
        with tempfile.TemporaryDirectory() as other:
            stranger = Path(other) / "SomeOtherApp"
            make_blob(stranger, USED2, 50)
            for extra in ((), ("--permanent",)):
                code, out, _ = self.run_cli("blobs", "--delete", *extra, "--store", str(stranger), "--format", "json")
                self.assertEqual(code, 2)
                self.assertIn("not one of the Ollama folders", json.loads(out)["summary"])
            self.assertTrue((stranger / "blobs" / f"sha256-{USED2}").exists())

    def test_store_flag_naming_a_folder_the_app_or_variable_uses_is_refused(self) -> None:
        # The server log names only the last start's folder; the next start may read this one.
        self.protected = [str(self.stray)]
        try:
            code, _, _ = self.run_cli("blobs", "--delete", "--permanent", "--store", str(self.stray), "--format", "json")
        finally:
            self.protected = []
        self.assertEqual(code, 2)
        self.assertTrue((self.stray / "blobs" / f"sha256-{USED2}").exists())

    def test_use_records_the_folder_and_shows_steps(self) -> None:
        code, out, _ = self.run_cli("blobs", "--use", str(self.stray), "--format", "json")
        doc = json.loads(out)
        self.assertEqual(code, 0)
        self.assertEqual(len(doc["steps"]), 3)
        self.assertIn("OLLAMA_MODELS", doc["command"])
        _, scan_out, _ = self.run_cli("blobs", "--scan", "--format", "json")
        self.assertEqual(json.loads(scan_out)["configured_folder"], str(self.stray))

    def test_use_refuses_a_missing_folder(self) -> None:
        code, _, _ = self.run_cli("blobs", "--use", str(self.root / "nope"), "--format", "json")
        self.assertEqual(code, 2)

    # Plan 9.8 (undo not confirm): Ignore and Use run on one click, so each needs an Undo.
    def test_unignore_shows_the_store_again(self) -> None:
        """Undo of Ignore: the scan lists the folder again; a second Undo changes nothing."""
        self.run_cli("blobs", "--ignore", str(self.stray), "--format", "json")
        for _ in range(2):
            code, out, _ = self.run_cli("blobs", "--unignore", str(self.stray).upper(), "--format", "json")
            self.assertEqual(code, 0)
            self.assertEqual(json.loads(out)["action"], "unignore")
        _, out, _ = self.run_cli("blobs", "--scan", "--format", "json")
        self.assertEqual([s["path"] for s in json.loads(out)["stores"]], [str(self.store), str(self.stray)])

    def test_undo_use_puts_back_the_earlier_folder_or_none(self) -> None:
        """Use names the earlier folder; Undo restores it, or clears the choice when there was none."""
        _, out, _ = self.run_cli("blobs", "--use", str(self.stray), "--format", "json")
        first = json.loads(out)
        self.assertIsNone(first["previous"])
        self.assertTrue(first["changed"])
        _, out, _ = self.run_cli("blobs", "--use", str(self.store), "--format", "json")
        self.assertEqual(json.loads(out)["previous"], str(self.stray))
        code, _, _ = self.run_cli("blobs", "--undo-use", str(self.store), str(self.stray), "--format", "json")
        self.assertEqual(code, 0)
        _, scan_out, _ = self.run_cli("blobs", "--scan", "--format", "json")
        self.assertEqual(json.loads(scan_out)["configured_folder"], str(self.stray))
        code, _, _ = self.run_cli("blobs", "--undo-use", str(self.stray), "", "--format", "json")
        self.assertEqual(code, 0)
        _, scan_out, _ = self.run_cli("blobs", "--scan", "--format", "json")
        self.assertIsNone(json.loads(scan_out)["configured_folder"])

    def test_undo_use_refuses_after_a_later_choice(self) -> None:
        """A folder chosen after Use is a newer choice: Undo leaves it and says why (code changed)."""
        self.run_cli("blobs", "--use", str(self.stray), "--format", "json")
        self.run_cli("blobs", "--use", str(self.store), "--format", "json")
        code, out, _ = self.run_cli("blobs", "--undo-use", str(self.stray), "", "--format", "json")
        self.assertEqual(code, 2)
        self.assertEqual(json.loads(out.strip().splitlines()[-1])["code"], "changed")
        _, scan_out, _ = self.run_cli("blobs", "--scan", "--format", "json")
        self.assertEqual(json.loads(scan_out)["configured_folder"], str(self.store))


# The preview's JSON test drives the same command runner as the CLI tests (one copy of the patching).
OriginPreviewTests.parse = CliTests.parse
OriginPreviewTests.run_cli = CliTests.run_cli


class UndoMoveTests(StoreCase):
    """Undo Move: the last move goes back, or is refused before anything changes (temp folders only)."""

    def setUp(self) -> None:
        super().setUp()
        self.standard()
        self.dest = self.root / "elsewhere"
        # Another drive is simulated so the move's own space rule passes; the undo has its own free-space rule.
        self._drive = mock.patch.object(blobs, "_same_drive", lambda a, b: False)
        self._drive.start()
        self.addCleanup(self._drive.stop)

    def moved(self) -> dict:
        """Run a real move and return the record the CLI would keep."""
        result = blobs.move(self.store, self.dest)
        return result["journal"]

    def test_move_result_carries_the_record_but_dry_run_and_empty_moves_do_not(self) -> None:
        self.assertNotIn("journal", blobs.move(self.store, self.root / "dry", dry_run=True))
        journal = self.moved()
        self.assertEqual((journal["kind"], journal["source"], journal["dest"]), ("orphans", str(self.store), str(self.dest)))
        # Nothing unused is left, so a second move moves nothing and records nothing.
        self.assertNotIn("journal", blobs.move(self.store, self.root / "again"))

    def test_undo_sends_the_files_back_and_removes_the_copies(self) -> None:
        journal = self.moved()
        self.assertFalse((self.store / "blobs" / f"sha256-{ORPHAN}").exists())
        r = blobs.undo_move(journal)
        self.assertEqual((r["count"], r["failed"], r["remaining"]), (1, [], []))
        self.assertEqual((self.store / "blobs" / f"sha256-{ORPHAN}").stat().st_size, 5000)
        self.assertFalse((self.dest / f"sha256-{ORPHAN}").exists())
        # No half-copied file is left on either side.
        self.assertEqual([p.name for p in (self.store / "blobs").iterdir() if p.name.endswith(blobs.MOVING_SUFFIX)], [])

    def test_undo_dry_run_changes_nothing(self) -> None:
        journal = self.moved()
        r = blobs.undo_move(journal, dry_run=True)
        self.assertEqual(r["count"], 1)
        self.assertTrue((self.dest / f"sha256-{ORPHAN}").exists())
        self.assertFalse((self.store / "blobs" / f"sha256-{ORPHAN}").exists())

    def test_refused_when_the_original_file_exists_again(self) -> None:
        journal = self.moved()
        taken = make_blob(self.store, ORPHAN, 3)
        with self.assertRaises(blobs.Refused) as ctx:
            blobs.undo_move(journal)
        self.assertEqual(ctx.exception.code, "undo_source_taken")
        # Nothing was overwritten and the moved copy is still where it was sent.
        self.assertEqual(taken.stat().st_size, 3)
        self.assertEqual((self.dest / f"sha256-{ORPHAN}").stat().st_size, 5000)

    def test_refused_when_the_destination_vanished(self) -> None:
        journal = self.moved()
        shutil.rmtree(self.dest)
        with self.assertRaises(blobs.Refused) as ctx:
            blobs.undo_move(journal)
        self.assertEqual(ctx.exception.code, "undo_dest_missing")

    def test_refused_when_the_moved_files_left_the_destination(self) -> None:
        journal = self.moved()
        (self.dest / f"sha256-{ORPHAN}").unlink()
        with self.assertRaises(blobs.Refused) as ctx:
            blobs.undo_move(journal)
        self.assertEqual(ctx.exception.code, "undo_dest_missing")

    def test_refused_while_ollama_runs_and_uses_the_folder_but_not_otherwise(self) -> None:
        journal = self.moved()
        with self.assertRaises(blobs.Refused) as ctx:
            blobs.undo_move(journal, ollama_state=blobs.OLLAMA_RUNNING, in_use=[self.store])
        self.assertEqual(ctx.exception.code, "undo_in_use")
        self.assertTrue((self.dest / f"sha256-{ORPHAN}").exists())
        # Ollama running on some other folder does not block the undo.
        r = blobs.undo_move(journal, ollama_state=blobs.OLLAMA_RUNNING, in_use=[self.root / "other"])
        self.assertEqual(r["count"], 1)

    def test_refused_when_the_original_drive_is_full(self) -> None:
        journal = self.moved()
        with mock.patch.object(blobs, "_free_bytes", lambda p: 10):
            with self.assertRaises(blobs.Refused) as ctx:
                blobs.undo_move(journal)
        self.assertEqual(ctx.exception.code, "undo_low_space")

    def test_damaged_or_escaping_record_is_no_record(self) -> None:
        journal = self.moved()
        for bad in ({**journal, "files": [{"from": "../x", "to": "x"}]}, {**journal, "files": []},
                    {**journal, "kind": "other"}, {"kind": "orphans"}, None, "text"):
            with self.assertRaises(blobs.Refused) as ctx:
                blobs.undo_move(bad)  # type: ignore[arg-type]
            self.assertEqual(ctx.exception.code, "undo_none")

    def test_partial_restore_keeps_the_rest_on_record(self) -> None:
        make_blob(self.store, ORPHAN2, 40)
        journal = self.moved()
        real = blobs._copy_verified

        def flaky(src: Path, target: Path, on_bytes) -> None:
            """Fail the larger file only, as a locked file would."""
            if src.name.endswith(ORPHAN):
                raise OSError("locked")
            real(src, target, on_bytes)

        with mock.patch.object(blobs, "_copy_verified", flaky):
            r = blobs.undo_move(journal)
        self.assertEqual((r["count"], len(r["failed"])), (1, 1))
        self.assertEqual([f["to"] for f in r["remaining"]], [f"sha256-{ORPHAN}"])
        self.assertTrue((self.dest / f"sha256-{ORPHAN}").exists())

    def test_whole_store_move_goes_back_with_its_layout(self) -> None:
        stray = self.root / "OllamaModels"
        make_manifest(stray, "old", [CONFIG, USED2])
        make_blob(stray, CONFIG, 10)
        make_blob(stray, USED2, 300)
        dest = self.root / "kept"
        journal = blobs.move_store(stray, self.store, dest)["journal"]
        self.assertEqual(journal["kind"], "store")
        self.assertFalse((stray / "blobs").exists())
        r = blobs.undo_move(journal)
        self.assertEqual(r["failed"], [])
        self.assertEqual((stray / "blobs" / f"sha256-{USED2}").stat().st_size, 300)
        self.assertTrue((stray / "manifests").is_dir())
        # The folders the move made in the destination are gone; nothing is left behind there.
        self.assertFalse(dest.exists())

    def test_whole_store_undo_refused_when_a_model_folder_is_refilled(self) -> None:
        stray = self.root / "OllamaModels"
        make_manifest(stray, "old", [CONFIG, USED2])
        make_blob(stray, CONFIG, 10)
        make_blob(stray, USED2, 300)
        journal = blobs.move_store(stray, self.store, self.root / "kept")["journal"]
        # A new pull put a different file into the emptied folder.
        make_blob(stray, ORPHAN2, 5)
        with self.assertRaises(blobs.Refused) as ctx:
            blobs.undo_move(journal)
        self.assertEqual(ctx.exception.code, "undo_source_taken")

    def test_file_gone_from_the_destination_is_dropped_from_the_record(self) -> None:
        # Fix check: a file the person removed from the destination used to stay on record and fail every later Undo.
        make_blob(self.store, ORPHAN2, 40)
        journal = self.moved()
        (self.dest / f"sha256-{ORPHAN2}").unlink()
        r = blobs.undo_move(journal)
        self.assertEqual((r["count"], len(r["failed"])), (1, 1))
        self.assertEqual(r["remaining"], [])

    def test_whole_store_retry_after_a_partial_undo_is_not_refused_for_its_own_files(self) -> None:
        # Fix check: the refilled-folder test used to see the files an earlier partial Undo restored and refuse forever.
        stray = self.root / "OllamaModels"
        make_manifest(stray, "old", [CONFIG, USED2])
        make_blob(stray, CONFIG, 10)
        make_blob(stray, USED2, 300)
        journal = blobs.move_store(stray, self.store, self.root / "kept")["journal"]
        real = blobs._copy_verified

        def flaky(src: Path, target: Path, on_bytes) -> None:
            """Fail the big blob once, as a locked file would."""
            if src.name.endswith(USED2):
                raise OSError("locked")
            real(src, target, on_bytes)

        with mock.patch.object(blobs, "_copy_verified", flaky):
            first = blobs.undo_move(journal)
        self.assertEqual(len(first["failed"]), 1)
        # What the CLI keeps after a partial Undo: the rest on record, the restored files known at the original place.
        again = {**journal, "files": first["remaining"], "known": [*journal.get("known", []), *first["restored"]]}
        second = blobs.undo_move(again)
        self.assertEqual((second["failed"], second["remaining"]), ([], []))
        self.assertEqual((stray / "blobs" / f"sha256-{USED2}").stat().st_size, 300)

    def test_files_left_behind_by_a_partly_failed_store_move_do_not_block_its_undo(self) -> None:
        stray = self.root / "OllamaModels"
        make_manifest(stray, "old", [CONFIG, USED2])
        make_blob(stray, CONFIG, 10)
        make_blob(stray, USED2, 300)
        real = blobs._copy_verified

        def flaky(src: Path, target: Path, on_bytes) -> None:
            """The big blob cannot be copied during the move, so it stays in the original store."""
            if src.name.endswith(USED2):
                raise OSError("locked")
            real(src, target, on_bytes)

        with mock.patch.object(blobs, "_copy_verified", flaky):
            result = blobs.move_store(stray, self.store, self.root / "kept")
        self.assertEqual(len(result["failed"]), 1)
        r = blobs.undo_move(result["journal"])
        self.assertEqual(r["failed"], [])

    def test_record_is_replaced_by_the_next_move_and_cleared_once_undone(self) -> None:
        blobs.save_last_move(self.root, self.moved())
        self.assertEqual(blobs.load_last_move(self.root)["dest"], str(self.dest))
        second = {"kind": "orphans", "source": str(self.store), "dest": str(self.root / "two"),
                  "files": [{"from": "blobs/x", "to": "x"}]}
        blobs.save_last_move(self.root, second)
        self.assertEqual(blobs.load_last_move(self.root)["dest"], str(self.root / "two"))
        blobs.clear_last_move(self.root)
        self.assertIsNone(blobs.load_last_move(self.root))
        # Clearing twice is harmless.
        blobs.clear_last_move(self.root)


    # ---- hardening: created folders, record validation, atomic save ----

    def test_undo_removes_only_folders_the_move_created(self) -> None:
        # The destination already exists and holds an empty folder of the person's own: neither may go.
        (self.dest / "mine").mkdir(parents=True)
        journal = self.moved()
        self.assertEqual(journal["created_dirs"], [])
        blobs.undo_move(journal)
        self.assertTrue((self.dest / "mine").is_dir())
        self.assertTrue(self.dest.is_dir())

    def test_undo_removes_a_destination_the_move_created_but_not_what_was_added_since(self) -> None:
        nested = self.root / "a" / "b"
        journal = blobs.move(self.store, nested)["journal"]
        self.assertEqual(journal["created_dirs"], [str(self.root / "a"), str(nested)])
        blobs.undo_move(journal)
        self.assertFalse((self.root / "a").exists())
        # A file added to a created folder afterwards keeps that folder (and its parents) in place.
        make_blob(self.store, ORPHAN, 5000)
        journal = blobs.move(self.store, nested)["journal"]
        (nested / "keep.txt").write_text("x", encoding="utf-8")
        blobs.undo_move(journal)
        self.assertTrue((nested / "keep.txt").is_file())

    def test_store_undo_keeps_a_preexisting_destination_folder(self) -> None:
        stray = self.root / "OllamaModels"
        make_manifest(stray, "old", [CONFIG, USED2])
        make_blob(stray, CONFIG, 10)
        make_blob(stray, USED2, 300)
        dest = self.root / "kept"
        dest.mkdir()
        journal = blobs.move_store(stray, self.store, dest)["journal"]
        # The destination itself existed; only the model folders the move made inside it are recorded.
        self.assertNotIn(str(dest), journal["created_dirs"])
        self.assertIn(str(dest / "manifests"), journal["created_dirs"])
        blobs.undo_move(journal)
        self.assertEqual(list(dest.iterdir()), [])

    def test_a_forged_created_folder_outside_the_destination_is_not_removed(self) -> None:
        journal = self.moved()
        victim = self.root / "unrelated"
        victim.mkdir()
        blobs.undo_move({**journal, "created_dirs": [str(victim)]})
        self.assertTrue(victim.is_dir())

    def test_older_record_without_version_or_sizes_still_undoes(self) -> None:
        journal = self.moved()
        old = {k: v for k, v in journal.items() if k not in ("version", "created_dirs")}
        old["files"] = [{"from": f["from"], "to": f["to"]} for f in journal["files"]]
        self.assertEqual(blobs.undo_move(old)["count"], 1)

    def test_unknown_or_newer_version_is_stale_and_changes_nothing(self) -> None:
        journal = self.moved()
        for bad in (0, "2", True, 1.5):
            with self.assertRaises(blobs.Refused) as ctx:
                blobs.undo_move({**journal, "version": bad})
            self.assertEqual(ctx.exception.code, "undo_record_stale")
        self.assertTrue((self.dest / f"sha256-{ORPHAN}").exists())

    def test_newer_version_is_refused_but_never_removed_by_the_cli(self) -> None:
        journal = self.moved()
        with self.assertRaises(blobs.Refused) as ctx:
            blobs.undo_move({**journal, "version": blobs.JOURNAL_VERSION + 1})
        self.assertEqual(ctx.exception.code, "undo_record_newer")
        # Only the stale code removes a record; a newer one waits for the build that wrote it.
        self.assertNotIn("undo_record_newer", blobs.UNDO_NEVER_APPLIES)
        self.assertIn("undo_record_stale", blobs.UNDO_NEVER_APPLIES)

    def test_a_folder_above_the_destination_counts_only_with_an_unbroken_created_chain(self) -> None:
        dest = self.root / "a" / "b" / "c"
        full = {str(self.root / "a"), str(self.root / "a" / "b"), str(dest)}
        self.assertTrue(blobs._chain_created(self.root / "a", dest, full))
        # "b" pre-existed (not recorded): "a" above it was not made by this move either.
        self.assertFalse(blobs._chain_created(self.root / "a", dest, full - {str(self.root / "a" / "b")}))
        # The destination itself must be recorded for any ancestor to count.
        self.assertFalse(blobs._chain_created(self.root / "a", dest, full - {str(dest)}))

    def test_a_failure_part_way_through_mkdir_still_records_the_folders_made(self) -> None:
        created: list[str] = []
        target = self.root / "x" / "y"
        real = Path.mkdir

        def flaky(self_path, *a, **k):
            """Fail on the inner folder, as a permission error would."""
            if self_path == target:
                raise OSError("denied")
            return real(self_path, *a, **k)

        with mock.patch.object(Path, "mkdir", flaky):
            with self.assertRaises(OSError):
                blobs._mkdir_tracked(target, created)
        self.assertEqual(created, [str(self.root / "x")])

    def test_nested_record_folders_are_stale(self) -> None:
        journal = self.moved()
        with self.assertRaises(blobs.Refused) as ctx:
            blobs.undo_move({**journal, "dest": str(self.store / "inside")})
        self.assertEqual(ctx.exception.code, "undo_record_stale")

    def test_changed_file_size_is_refused_and_the_copy_stays(self) -> None:
        journal = self.moved()
        (self.dest / f"sha256-{ORPHAN}").write_bytes(b"different")
        with self.assertRaises(blobs.Refused) as ctx:
            blobs.undo_move(journal)
        self.assertEqual(ctx.exception.code, "undo_size_changed")
        self.assertEqual((self.dest / f"sha256-{ORPHAN}").read_bytes(), b"different")
        self.assertFalse((self.store / "blobs" / f"sha256-{ORPHAN}").exists())

    def test_bad_size_or_folder_fields_make_the_record_unusable(self) -> None:
        journal = self.moved()
        file = journal["files"][0]
        for bad in ({**journal, "files": [{**file, "bytes": -1}]}, {**journal, "files": [{**file, "bytes": "5"}]},
                    {**journal, "created_dirs": ["relative"]}, {**journal, "created_dirs": "x"}):
            with self.assertRaises(blobs.Refused) as ctx:
                blobs.undo_move(bad)
            self.assertEqual(ctx.exception.code, "undo_none")

    def test_save_is_atomic_and_leaves_no_temp_file(self) -> None:
        blobs.save_last_move(self.root, self.moved())
        folder = self.root / "models"
        self.assertEqual(sorted(p.name for p in folder.iterdir()), [blobs.LAST_MOVE_NAME])
        # A failed swap keeps the earlier record whole and removes the temp file.
        before = (folder / blobs.LAST_MOVE_NAME).read_text(encoding="utf-8")
        with mock.patch.object(blobs.os, "replace", side_effect=OSError("denied")):
            with self.assertRaises(OSError):
                blobs.save_last_move(self.root, {"kind": "orphans", "source": "x", "dest": "y", "files": []})
        self.assertEqual((folder / blobs.LAST_MOVE_NAME).read_text(encoding="utf-8"), before)
        self.assertEqual(sorted(p.name for p in folder.iterdir()), [blobs.LAST_MOVE_NAME])

    def test_unknown_ollama_state_refuses_only_where_the_folder_may_be_in_use(self) -> None:
        journal = self.moved()
        with self.assertRaises(blobs.Refused) as ctx:
            blobs.undo_move(journal, ollama_state=blobs.OLLAMA_UNKNOWN, in_use=[self.store])
        self.assertEqual(ctx.exception.code, "undo_running_unknown")
        self.assertTrue((self.dest / f"sha256-{ORPHAN}").exists())
        self.assertEqual(blobs.undo_move(journal, ollama_state=blobs.OLLAMA_UNKNOWN, in_use=[self.root / "other"])["count"], 1)


class ProbeTests(unittest.TestCase):
    """The running check: only a refused connection counts as stopped; a timeout is unknown, never stopped."""

    def setUp(self) -> None:
        from hub.engines.ollama import OllamaUnavailable  # noqa: PLC0415

        self.Unavailable = OllamaUnavailable
        self.waits: list[float] = []
        patcher = mock.patch.object(blobs, "_sleep", self.waits.append)
        patcher.start()
        self.addCleanup(patcher.stop)

    def refused(self):
        """What the transport raises when nothing listens: OllamaUnavailable caused by a URLError of a refusal."""
        import urllib.error  # noqa: PLC0415

        err = self.Unavailable("did not answer")
        err.__cause__ = urllib.error.URLError(ConnectionRefusedError(10061, "refused"))
        return err

    def timeout(self):
        """What the transport raises on a timeout."""
        err = self.Unavailable("timed out", timeout=True)
        err.__cause__ = TimeoutError("timed out")
        return err

    def probe(self, *answers):
        """Run the probe against scripted answers (exceptions raise, anything else is a good reply)."""
        queue = list(answers)
        calls = []

        def read() -> dict:
            """One fake version request."""
            calls.append(1)
            item = queue.pop(0)
            if isinstance(item, BaseException):
                raise item
            return item

        return blobs.probe_ollama(read), len(calls)

    def test_running(self) -> None:
        self.assertEqual(self.probe({"version": "0.5"}), (blobs.OLLAMA_RUNNING, 1))

    def test_refused_is_stopped_at_once_without_a_retry(self) -> None:
        self.assertEqual(self.probe(self.refused()), (blobs.OLLAMA_STOPPED, 1))
        self.assertEqual(self.waits, [])

    def test_timeout_then_answer_is_running_after_one_wait(self) -> None:
        self.assertEqual(self.probe(self.timeout(), {"version": "0.5"}), (blobs.OLLAMA_RUNNING, 2))
        self.assertEqual(self.waits, [blobs.PROBE_RETRY_SECONDS])

    def test_timeout_twice_is_unknown_not_stopped(self) -> None:
        self.assertEqual(self.probe(self.timeout(), self.timeout()), (blobs.OLLAMA_UNKNOWN, 2))

    def test_timeout_then_refused_is_stopped(self) -> None:
        self.assertEqual(self.probe(self.timeout(), self.refused()), (blobs.OLLAMA_STOPPED, 2))

    def test_other_failures_are_unknown(self) -> None:
        from hub.engines.ollama import OllamaError  # noqa: PLC0415

        # A reset, an HTTP error, a garbled reply and an unwrapped transport error all leave the answer open.
        for bad in (ConnectionResetError("reset"), OllamaError(503, "busy"), ValueError("not json"), TypeError("odd shape"),
                    self.Unavailable("no cause")):
            self.assertEqual(self.probe(bad, bad)[0], blobs.OLLAMA_UNKNOWN)

    def test_a_timeout_raised_while_handling_a_refusal_is_not_a_refusal(self) -> None:
        # The refusal is only the error's context, not its cause: the answer stays open.
        try:
            try:
                raise ConnectionRefusedError("earlier")
            except ConnectionRefusedError:
                raise self.timeout() from None
        except self.Unavailable as exc:
            err = exc
        self.assertEqual(self.probe(err, err)[0], blobs.OLLAMA_UNKNOWN)

    def test_a_bare_refused_connection_is_stopped(self) -> None:
        self.assertEqual(self.probe(ConnectionRefusedError("refused"))[0], blobs.OLLAMA_STOPPED)


class UndoCliTests(StoreCase):
    """``engines blobs --undo-move`` end to end: the move is remembered, undone once, and refused safely."""

    protected: list = []
    run_cli = CliTests.run_cli
    parse = CliTests.parse
    # Ollama is stopped unless a test says so (the real probe would need a socket, which tests forbid).
    running = blobs.OLLAMA_STOPPED

    def setUp(self) -> None:
        super().setUp()
        self.standard()
        self.dest = self.root / "elsewhere"
        for target, value in ((blobs, ("_same_drive", lambda a, b: False)), (cli, ("_ollama_state", lambda: self.running))):
            patcher = mock.patch.object(target, value[0], value[1])
            patcher.start()
            self.addCleanup(patcher.stop)
        self.logs = []

    def move(self) -> dict:
        code, out, _ = self.run_cli("blobs", "--move", str(self.dest), "--format", "json")
        self.assertEqual(code, 0)
        return json.loads(out)

    def undo(self, source: str | None = None, dest: str | None = None) -> tuple[int, dict]:
        code, out, _ = self.run_cli("blobs", "--undo-move", source or str(self.store), dest or str(self.dest), "--format", "json")
        return code, json.loads(out)

    def test_move_reports_the_two_folders_and_undo_restores_once(self) -> None:
        doc = self.move()
        self.assertEqual(doc["undo"], {"source": str(self.store), "dest": str(self.dest)})
        # The record is a small file in the hub's own models folder; the result does not carry the file list.
        self.assertTrue((self.root / "models" / blobs.LAST_MOVE_NAME).is_file())
        self.assertNotIn("journal", doc)
        code, out = self.undo()
        self.assertEqual(code, 0)
        self.assertIn("Move undone", out["summary"])
        self.assertTrue((self.store / "blobs" / f"sha256-{ORPHAN}").exists())
        # Used once: the record is gone, so a second Undo has nothing to send back.
        code, out = self.undo()
        self.assertEqual(code, 2)
        self.assertIn("no recorded move", out["summary"])

    def test_dry_run_move_records_nothing(self) -> None:
        code, out, _ = self.run_cli("blobs", "--move", str(self.dest), "--dry-run", "--format", "json")
        self.assertEqual(code, 0)
        self.assertNotIn("undo", json.loads(out))
        self.assertFalse((self.root / "models" / blobs.LAST_MOVE_NAME).exists())

    def test_a_different_pair_of_folders_is_not_undone(self) -> None:
        self.move()
        code, out = self.undo(dest=str(self.root / "someplace"))
        self.assertEqual(code, 2)
        self.assertTrue((self.dest / f"sha256-{ORPHAN}").exists())
        self.assertIn("no recorded move", out["summary"])

    def test_every_refusal_names_its_fix(self) -> None:
        self.move()
        taken = make_blob(self.store, ORPHAN, 3)
        code, out = self.undo()
        self.assertEqual(code, 2)
        # The sentence says what is wrong and what to do (UI style guide 7.11), and the file stayed.
        self.assertIn("Move or remove what is there", out["summary"])
        taken.unlink()
        self.running = blobs.OLLAMA_RUNNING
        code, out = self.undo()
        self.assertEqual(code, 2)
        self.assertIn("Quit Ollama completely", out["summary"])
        self.running = blobs.OLLAMA_STOPPED
        shutil.rmtree(self.dest)
        code, out = self.undo()
        self.assertEqual(code, 2)
        self.assertIn("Reconnect that drive or put the files back", out["summary"])

    def test_refusal_carries_a_code_the_page_can_act_on(self) -> None:
        code, out = self.undo()
        self.assertEqual((code, out["code"]), (2, "undo_none"))

    def test_refusal_can_be_retried_after_the_fix(self) -> None:
        self.move()
        self.running = blobs.OLLAMA_RUNNING
        self.assertEqual(self.undo()[0], 2)
        self.running = blobs.OLLAMA_STOPPED
        # The record survives a refusal, so the same button works once Ollama is closed.
        code, out = self.undo()
        self.assertEqual((code, out["count"]), (0, 1))

    def test_unknown_ollama_state_refuses_with_its_fix_and_keeps_the_record(self) -> None:
        self.move()
        self.running = blobs.OLLAMA_UNKNOWN
        code, out = self.undo()
        self.assertEqual((code, out["code"]), (2, "undo_running_unknown"))
        self.assertIn("click Undo Move again", out["summary"])
        self.assertTrue((self.root / "models" / blobs.LAST_MOVE_NAME).is_file())
        # A clear answer later: the same record works.
        self.running = blobs.OLLAMA_STOPPED
        self.assertEqual(self.undo()[0], 0)

    def test_a_stale_record_is_removed_with_a_sentence_that_says_what_to_do(self) -> None:
        self.move()
        record = self.root / "models" / blobs.LAST_MOVE_NAME
        data = json.loads(record.read_text(encoding="utf-8"))
        data["version"] = 0
        record.write_text(json.dumps(data), encoding="utf-8")
        code, out = self.undo()
        self.assertEqual((code, out["code"]), (2, "undo_record_stale"))
        self.assertIn("Move the files again", out["summary"])
        self.assertFalse(record.exists())
        self.assertTrue((self.dest / f"sha256-{ORPHAN}").exists())

    def test_a_newer_record_is_refused_and_kept_for_the_build_that_wrote_it(self) -> None:
        self.move()
        record = self.root / "models" / blobs.LAST_MOVE_NAME
        data = json.loads(record.read_text(encoding="utf-8"))
        data["version"] = 99
        record.write_text(json.dumps(data), encoding="utf-8")
        code, out = self.undo()
        self.assertEqual((code, out["code"]), (2, "undo_record_newer"))
        self.assertIn("Update the hub", out["summary"])
        self.assertTrue(record.is_file())

    def test_a_changed_file_keeps_the_record_for_a_retry(self) -> None:
        self.move()
        (self.dest / f"sha256-{ORPHAN}").write_bytes(b"other")
        code, out = self.undo()
        self.assertEqual((code, out["code"]), (2, "undo_size_changed"))
        self.assertTrue((self.root / "models" / blobs.LAST_MOVE_NAME).is_file())

    def test_undo_without_both_folders_is_a_usage_error(self) -> None:
        with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit) as ctx:
            self.parse("blobs", "--undo-move", str(self.store))
        self.assertEqual(ctx.exception.code, 2)


if __name__ == "__main__":
    unittest.main()
