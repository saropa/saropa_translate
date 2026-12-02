"""Models inside one Ollama folder (``hub.engines.store_models``, ``engines blobs --model``) and the stale-variable fix.

Every folder is built under a temporary directory: nothing here reads, deletes or moves anything in the owner's
D:\\Ollama or F:\\Ollama. No process is asked about or closed (``holders_of`` and ``end_process`` are fakes), and the
Windows registry is never read (scopes are passed in).
"""
from __future__ import annotations

import argparse
import contextlib
import hashlib
import io
import json
import os
import stat
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

# Cache isolation first (repo rule), then the hub test environment.
_SHARED = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(_SHARED / "i18n" / "tests"))
import _isolation  # noqa: E402,F401
import _hub_env  # noqa: E402,F401  (after _isolation)

from hub.cli import engines as cli  # noqa: E402
from hub.engines import blobs, store_models, trash  # noqa: E402
from hub.pc_profile import active_store  # noqa: E402


def put_blob(store: Path, content: bytes, *, name: str | None = None) -> str:
    """A blob whose file name is the sha256 of *content* (as Ollama names them); returns the digest file name."""
    digest = name or f"sha256-{hashlib.sha256(content).hexdigest()}"
    folder = store / "blobs"
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / digest
    path.write_bytes(content)
    # Old enough that the "download may be running" guard does not fire.
    old = path.stat().st_mtime - 10 * 24 * 3600
    os.utime(path, (old, old))
    return digest


def put_manifest(store: Path, rel: str, digests: list[str], *, extra: str = "") -> Path:
    """A manifest at manifests/<rel> naming *digests* (first is the config); *extra* makes a different copy."""
    path = store / "manifests" / Path(*rel.split("/"))
    path.parent.mkdir(parents=True, exist_ok=True)
    body = {"config": {"digest": digests[0].replace("-", ":", 1), "size": 1},
            "layers": [{"digest": d.replace("-", ":", 1), "size": 2} for d in digests[1:]], "x": extra}
    path.write_text(json.dumps(body), encoding="utf-8")
    return path


class Case(unittest.TestCase):
    """A temp folder per test: an active store, a stray one with three models (two share a blob)."""

    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.active = self.root / "active"
        self.stray = self.root / "stray"
        self.active.mkdir()
        cfg = put_blob(self.active, b"active-config")
        put_manifest(self.active, "registry.ollama.ai/library/kept/1b", [cfg])
        self.shared = put_blob(self.stray, b"shared-weights")
        self.only_a = put_blob(self.stray, b"only-a")
        self.only_b = put_blob(self.stray, b"only-b")
        self.hf = put_blob(self.stray, b"hf-weights")
        put_manifest(self.stray, "registry.ollama.ai/library/a/8b", [self.only_a, self.shared])
        put_manifest(self.stray, "registry.ollama.ai/library/b/4b", [self.only_b, self.shared])
        put_manifest(self.stray, "hf.co/someone/Model-GGUF/Q4_K_M", [self.hf])
        # Plenty of room, a fake Recycle Bin, and no real process lookups.
        for target, name, value in ((blobs, "_free_bytes", lambda p: 10**13),
                                    (trash, "plan", lambda p, need: {"mode": "trash", "reason": "", "free_bytes": 10**12}),
                                    (trash, "send", lambda p: p.unlink()),
                                    (store_models, "holders_of", lambda paths: []),
                                    (store_models, "end_process", lambda pid, force: None),
                                    (store_models, "_sleep", lambda s: None)):
            patcher = mock.patch.object(target, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)

    def blob(self, store: Path, name: str) -> Path:
        """Path of blob *name* in *store*."""
        return store / "blobs" / name


class ListTests(Case):
    def test_names_from_manifests_include_hf_and_sizes(self) -> None:
        rows = store_models.model_rows(self.stray)
        self.assertEqual([r["tag"] for r in rows], ["a:8b", "b:4b", "hf.co/someone/Model-GGUF:Q4_K_M"])
        # Measured on disk: "only-a" (6 bytes) plus the shared "shared-weights" (14 bytes).
        self.assertEqual(rows[0]["bytes"], 20)
        self.assertFalse(any(r["error"] for r in rows))

    def test_manifest_list_and_both_hosts_are_one_model(self) -> None:
        # Newer Ollama: manifests-v2/ollama.com/... is a LIST naming a manifest kept as a blob, whose layers are the
        # weights; an entry for a variant never downloaded is not needed. Same model as manifests/registry.ollama.ai.
        weights = put_blob(self.stray, b"c-weights")
        child = json.dumps({"config": {"digest": weights.replace("-", ":", 1)}, "layers": []}).encode()
        child_name = put_blob(self.stray, child)
        lst = self.stray / "manifests-v2" / "ollama.com" / "library" / "c" / "1b"
        lst.parent.mkdir(parents=True)
        lst.write_text(json.dumps({"manifests": [{"digest": child_name.replace("-", ":", 1)},
                                                 {"digest": "sha256:" + "f" * 64}]}), encoding="utf-8")
        put_manifest(self.stray, "registry.ollama.ai/library/c/1b", [weights])
        row = next(m for m in store_models.list_models(self.stray) if m["tag"] == "c:1b")
        self.assertEqual((len(row["manifests"]), row["digests"]), (2, {weights, child_name}))
        # The unused-files scan no longer calls the listed manifest blob unused.
        self.assertNotIn(child_name, [o["name"] for o in blobs.scan(self.stray)["orphans"]])
        # A move takes both manifests, the listed manifest blob and the weights.
        r = store_models.move_models(self.stray, self.active, ["c:1b"], self.active)
        self.assertEqual(r["models"], ["c:1b"])
        self.assertTrue(self.blob(self.active, child_name).is_file())
        self.assertTrue((self.active / "manifests-v2" / "ollama.com" / "library" / "c" / "1b").is_file())
        self.assertFalse(lst.exists())

    def test_store_row_carries_the_models(self) -> None:
        row = blobs.store_row(self.stray, False)
        self.assertEqual(len(row["models"]), 3)


class DeleteTests(Case):
    def test_shared_blob_kept_unique_removed(self) -> None:
        r = store_models.delete_models(self.stray, self.active, ["a:8b"])
        self.assertEqual((r["models"], r["failed"]), (["a:8b"], []))
        self.assertFalse(self.blob(self.stray, self.only_a).exists())
        self.assertTrue(self.blob(self.stray, self.shared).exists())
        self.assertEqual([m["tag"] for m in store_models.list_models(self.stray)], ["b:4b", "hf.co/someone/Model-GGUF:Q4_K_M"])

    def test_all_models_is_the_whole_folder(self) -> None:
        tags = [m["tag"] for m in store_models.list_models(self.stray)]
        r = store_models.delete_models(self.stray, self.active, tags)
        self.assertEqual(r["failed"], [])
        self.assertFalse((self.stray / "blobs").exists())
        self.assertFalse((self.stray / "manifests").exists())

    def test_active_and_protected_folders_refused(self) -> None:
        for folder, protect in ((self.active, []), (self.stray, [str(self.stray)])):
            with self.assertRaises(blobs.Refused) as ctx:
                store_models.delete_models(folder, self.active, ["a:8b"], protect=protect)
            self.assertEqual(ctx.exception.code, "active_store")
        self.assertTrue(self.blob(self.stray, self.only_a).exists())

    def test_program_inside_a_model_folder_refused(self) -> None:
        (self.stray / "blobs" / "ollama.exe").write_bytes(b"x")
        with self.assertRaises(blobs.Refused) as ctx:
            store_models.delete_models(self.stray, self.active, ["a:8b"])
        self.assertEqual(ctx.exception.code, "program_inside")
        self.assertTrue(self.blob(self.stray, self.only_a).exists())

    def test_program_beside_the_model_folders_survives(self) -> None:
        # The owner's layout: ollama.exe in the folder that holds the model folders. Only model folders are touched.
        (self.stray / "ollama.exe").write_bytes(b"x")
        tags = [m["tag"] for m in store_models.list_models(self.stray)]
        store_models.delete_models(self.stray, self.active, tags, to_trash=False)
        self.assertTrue((self.stray / "ollama.exe").exists())
        self.assertFalse((self.stray / "blobs").exists())

    def test_folder_that_is_a_link_refused(self) -> None:
        with mock.patch.object(blobs, "_is_link", lambda p: Path(p) == self.stray):
            with self.assertRaises(blobs.Refused) as ctx:
                store_models.delete_models(self.stray, self.active, ["a:8b"])
        self.assertEqual(ctx.exception.code, "link_inside")

    def test_unknown_model_and_unreadable_manifest_refused(self) -> None:
        with self.assertRaises(blobs.Refused) as ctx:
            store_models.delete_models(self.stray, self.active, ["nope:1b"])
        self.assertEqual(ctx.exception.code, "model_not_listed")
        (self.stray / "manifests" / "registry.ollama.ai" / "library" / "b" / "4b").write_text("{bad", encoding="utf-8")
        with self.assertRaises(blobs.Refused) as ctx:
            store_models.delete_models(self.stray, self.active, ["a:8b"])
        self.assertEqual(ctx.exception.code, "unreadable")

    def test_locked_file_reported_with_holder_never_silent(self) -> None:
        locked = self.blob(self.stray, self.only_a)
        real = store_models._unlink

        def fake_unlink(path: Path) -> None:
            if path == locked:
                err = PermissionError(13, "in use")
                err.winerror = 32  # type: ignore[attr-defined]
                raise err
            real(path)

        holder = [{"pid": 4242, "name": "Some Viewer", "image": "viewer.exe"}]
        with mock.patch.object(store_models, "_unlink", fake_unlink), \
                mock.patch.object(store_models, "holders_of", lambda paths: holder):
            r = store_models.delete_models(self.stray, self.active, ["a:8b"])
        self.assertEqual(r["reason"], "locked")
        self.assertEqual(r["failed"][0]["name"], self.only_a)
        self.assertEqual(r["remaining_bytes"], len(b"only-a"))
        self.assertEqual(r["holders"][0]["pid"], 4242)
        self.assertTrue(r["holders"][0]["closable"])
        self.assertTrue(locked.exists())

    def test_leftovers_removes_only_unnamed_blobs(self) -> None:
        # What a failed run leaves: a blob no manifest names. Retry removes it and nothing a model still needs.
        stray_left = put_blob(self.stray, b"left-behind")
        older = put_blob(self.stray, b"unused-long-before")
        r = store_models.delete_models(self.stray, self.active, [], leftovers={stray_left: None})
        self.assertEqual((r["count"], r["failed"]), (1, []))
        self.assertFalse(self.blob(self.stray, stray_left).exists())
        # A file that was unused before the failed run is not part of it and stays.
        self.assertTrue(self.blob(self.stray, older).exists())
        self.assertTrue(self.blob(self.stray, self.shared).exists())
        self.assertTrue(self.blob(self.stray, self.only_a).exists())

    def test_read_only_file_is_removed(self) -> None:
        path = self.blob(self.stray, self.only_b)
        os.chmod(path, stat.S_IREAD)
        store_models.delete_models(self.stray, self.active, ["b:4b"])
        self.assertFalse(path.exists())


class SafetyFixTests(Case):
    """Each test pins one defect found in review: before the fix the asserted file or report was wrong."""

    def locked(self, target: Path):
        """A fake ``_unlink`` that refuses *target* as held by another program and removes everything else."""
        real = store_models._unlink

        def fake(path: Path) -> None:
            if path == target:
                err = PermissionError(13, "in use")
                err.winerror = 32  # type: ignore[attr-defined]
                raise err
            real(path)

        return mock.patch.object(store_models, "_unlink", fake)

    def manifest(self, rel: str) -> Path:
        """Path of the manifests/ file *rel* in the stray folder."""
        return self.stray / "manifests" / Path(*rel.split("/"))

    def test_all_models_with_a_locked_manifest_keeps_its_files_and_says_so(self) -> None:
        tags = [m["tag"] for m in store_models.list_models(self.stray)]
        with self.locked(self.manifest("registry.ollama.ai/library/a/8b")):
            r = store_models.delete_models(self.stray, self.active, tags)
        self.assertEqual((r["remaining_models"], sorted(r["models"])), (["a:8b"], ["b:4b", "hf.co/someone/Model-GGUF:Q4_K_M"]))
        self.assertTrue(self.blob(self.stray, self.only_a).exists())
        self.assertTrue(self.blob(self.stray, self.shared).exists())
        self.assertFalse(self.blob(self.stray, self.only_b).exists())
        self.assertEqual(r["count"], 4)

    def test_trash_route_keeps_blobs_when_the_manifest_folder_stays(self) -> None:
        def send(path: Path) -> None:
            raise OSError("bin refused")

        tags = [m["tag"] for m in store_models.list_models(self.stray)]
        with mock.patch.object(trash, "send", send):
            r = store_models.delete_models(self.stray, self.active, tags, to_trash=True)
        self.assertEqual((r["models"], r["freed_bytes"]), ([], 0))
        # Only manifest files are reported; the blob folder was never sent.
        self.assertTrue(r["failed"] and all("manifests" in Path(f["path"]).parts for f in r["failed"]))
        self.assertTrue(self.blob(self.stray, self.only_a).exists())

    def test_unreadable_listed_manifest_blocks_instead_of_freeing_its_weights(self) -> None:
        weights = put_blob(self.stray, b"c-weights")
        damaged = put_blob(self.stray, b"{not json", name="sha256-" + "a" * 64)
        lst = self.stray / "manifests-v2" / "ollama.com" / "library" / "c" / "1b"
        lst.parent.mkdir(parents=True)
        lst.write_text(json.dumps({"manifests": [{"digest": damaged.replace("-", ":", 1)}]}), encoding="utf-8")
        self.assertEqual(blobs.scan(self.stray)["blocked"], "unreadable")
        with self.assertRaises(blobs.Refused) as ctx:
            store_models.delete_models(self.stray, self.active, ["a:8b"])
        self.assertEqual(ctx.exception.code, "unreadable")
        self.assertTrue(self.blob(self.stray, weights).exists())

    def test_blob_named_by_an_unlisted_manifest_file_is_kept(self) -> None:
        put_manifest(self.stray, "registry.ollama.ai/odd", [self.only_a])
        store_models.delete_models(self.stray, self.active, ["a:8b"])
        self.assertTrue(self.blob(self.stray, self.only_a).exists())

    def test_leftover_metadata_without_its_blob_is_removed(self) -> None:
        meta = self.stray / "metadata" / ("sha256-" + "b" * 64 + ".json")
        meta.parent.mkdir()
        meta.write_text("{}", encoding="utf-8")
        r = store_models.delete_models(self.stray, self.active, [], leftovers={meta.stem: None})
        self.assertEqual((r["count"], meta.exists()), (1, False))

    def test_move_with_a_locked_source_manifest_is_not_reported_moved(self) -> None:
        with self.locked(self.manifest("registry.ollama.ai/library/a/8b")):
            r = store_models.move_models(self.stray, self.active, ["a:8b"], self.active)
        self.assertEqual((r["models"], r["remaining_models"], len(r["left_in_source"])), ([], ["a:8b"], 1))
        self.assertTrue(self.blob(self.stray, self.only_a).exists())

    def test_copy_taken_from_the_destination_keeps_the_source(self) -> None:
        real = store_models._copy_hashed

        def copy_then_lose(src: Path, target: Path, on_bytes) -> None:
            real(src, target, on_bytes)
            # As if a starting Ollama pruned the not-yet-named blob.
            target.unlink()

        with mock.patch.object(store_models, "_copy_hashed", copy_then_lose):
            r = store_models.move_models(self.stray, self.active, ["b:4b"], self.active)
        self.assertEqual((r["models"], r["remaining_models"]), ([], ["b:4b"]))
        self.assertTrue(self.blob(self.stray, self.only_b).exists())

    def test_failed_copy_is_not_counted_as_copied(self) -> None:
        def refuse(src: Path, target: Path, on_bytes) -> None:
            raise OSError("disk error")

        with mock.patch.object(store_models, "_copy_hashed", refuse):
            r = store_models.move_models(self.stray, self.active, ["b:4b"], self.active)
        self.assertEqual(r["copied_bytes"], 0)


class HardeningTests(Case):
    """Retry scope, verification, destination checks, unfamiliar layouts, canceled copies."""

    def setUp(self) -> None:
        super().setUp()
        self.hub = self.root / "hub"

    def test_copy_changed_after_the_copy_keeps_the_original_and_retry_repairs(self) -> None:
        real = store_models._copy_small

        def copy_then_damage(src: Path, target: Path) -> None:
            real(src, target)
            # Same size, different content, after the manifest is written: only a hash sees it.
            (self.active / "blobs" / self.only_b).write_bytes(b"ONLY-B")

        with mock.patch.object(store_models, "_copy_small", copy_then_damage):
            r = store_models.move_models(self.stray, self.active, ["b:4b"], self.active)
        self.assertEqual((r["models"], r["remaining_models"], r["unverified"]), ([], ["b:4b"], 1))
        self.assertEqual(self.blob(self.stray, self.only_b).read_bytes(), b"only-b")
        self.assertIn("b:4b", [m["tag"] for m in store_models.list_models(self.stray)])
        again = store_models.move_models(self.stray, self.active, ["b:4b"], self.active)
        self.assertEqual(again["models"], ["b:4b"])
        self.assertEqual(self.blob(self.active, self.only_b).read_bytes(), b"only-b")

    def test_move_leftover_stays_while_its_copy_does_not_match(self) -> None:
        extra = put_blob(self.stray, b"left-by-move")
        r = store_models.delete_models(self.stray, self.active, [], leftovers={extra: str(self.active)})
        self.assertEqual((r["failed"][0]["reason"], list(r["leftover_files"])), ("unverified", [extra]))
        self.assertTrue(self.blob(self.stray, extra).exists())
        put_blob(self.active, b"left-by-move")
        store_models.delete_models(self.stray, self.active, [], leftovers={extra: str(self.active)})
        self.assertFalse(self.blob(self.stray, extra).exists())

    def test_leftovers_without_a_record_refused(self) -> None:
        with self.assertRaises(blobs.Refused) as ctx:
            store_models.delete_models(self.stray, self.active, [], leftovers={})
        self.assertEqual(ctx.exception.code, "leftovers_unknown")

    def test_a_folder_with_only_metadata_left_can_be_retried(self) -> None:
        folder = self.root / "bare"
        meta = folder / "metadata" / ("sha256-" + "c" * 64 + ".json")
        meta.parent.mkdir(parents=True)
        meta.write_text("{}", encoding="utf-8")
        r = store_models.delete_models(folder, self.active, [], leftovers={meta.stem: None})
        self.assertEqual((r["count"], meta.exists()), (1, False))

    def test_record_round_trip_and_forgetting(self) -> None:
        store_models.save_leftovers(self.hub, self.stray, {self.only_a: None})
        self.assertEqual(store_models.load_leftovers(self.hub, self.stray), {self.only_a: None})
        store_models.save_leftovers(self.hub, self.stray, {})
        self.assertEqual(store_models.load_leftovers(self.hub, self.stray), {})

    def test_progress_while_hashing_present_and_before_removal(self) -> None:
        put_blob(self.active, b"shared-weights")
        seen: list = []
        store_models.move_models(self.stray, self.active, ["a:8b"], self.active,
                                 on_check=lambda done, total, name, stage: seen.append((stage, done, total)))
        self.assertIn(("present", 14, 14), seen)
        self.assertEqual([s for s in seen if s[0] == "verify"][-1], ("verify", 6, 6))

    def test_unwritable_destination_refused(self) -> None:
        # A file where the blobs folder would go: nothing can be created below it.
        dest = self.root / "dest"
        dest.mkdir()
        (dest / "blobs").write_bytes(b"x")
        with self.assertRaises(blobs.Refused) as ctx:
            store_models.check_move(self.stray, self.active, ["a:8b"], dest)
        self.assertEqual(ctx.exception.code, "dest_not_writable")

    def test_unfamiliar_layout_keeps_its_blobs_even_with_every_model_checked(self) -> None:
        odd = put_manifest(self.stray, "registry.ollama.ai/odd", [self.only_a])
        tags = [m["tag"] for m in store_models.list_models(self.stray)]
        r = store_models.delete_models(self.stray, self.active, tags)
        self.assertEqual(r["kept_unlisted"], 1)
        self.assertTrue(odd.exists() and self.blob(self.stray, self.only_a).exists())

    def test_unreadable_unfamiliar_file_blocks_models_and_desktop_ini_does_not(self) -> None:
        (self.stray / "manifests" / "desktop.ini").write_text("x", encoding="utf-8")
        self.assertFalse(any(r["error"] for r in store_models.model_rows(self.stray)))
        (self.stray / "manifests" / "strange").write_text("{bad", encoding="utf-8")
        self.assertTrue(all(r["error"] for r in store_models.model_rows(self.stray)))
        with self.assertRaises(blobs.Refused) as ctx:
            store_models.delete_models(self.stray, self.active, ["a:8b"])
        self.assertEqual(ctx.exception.code, "unreadable")

    def test_list_entry_that_is_not_a_manifest_blocks(self) -> None:
        other = put_blob(self.stray, b'{"something": 1}')
        lst = self.stray / "manifests-v2" / "ollama.com" / "library" / "c" / "1b"
        lst.parent.mkdir(parents=True)
        lst.write_text(json.dumps({"manifests": [{"digest": other.replace("-", ":", 1)}]}), encoding="utf-8")
        self.assertEqual(blobs.scan(self.stray)["blocked"], "unreadable")

    def test_partly_refused_recycle_bin_reports_only_what_stayed_and_why(self) -> None:
        keep = self.blob(self.stray, self.only_a)

        def send(path: Path) -> None:
            if path != keep:
                path.unlink()
            raise OSError("the Recycle Bin refused it")

        plans = iter([{"mode": "trash", "reason": "", "free_bytes": 1}])

        def plan(path: Path, need: int) -> dict:
            return next(plans, {"mode": "permanent", "reason": "too_big", "free_bytes": 0})

        with mock.patch.object(trash, "send", send), mock.patch.object(trash, "plan", plan):
            r = store_models.delete_models(self.stray, self.active, ["a:8b"], to_trash=True)
        self.assertEqual(([f["name"] for f in r["failed"]], r["trash_reason"]), ([self.only_a], "too_big"))

    def test_canceled_copy_is_found_and_removed(self) -> None:
        temp = self.active / "blobs" / ("sha256-" + "d" * 64 + blobs.MOVING_SUFFIX)
        temp.write_bytes(b"half")
        with blobs.tracking_copies(self.hub):
            blobs._note_copy(temp, True)
        # The writing run still lives: not a leftover. Once it ended, it is.
        with mock.patch.object(blobs, "pid_alive", lambda pid, stamp: True):
            self.assertEqual(blobs.unfinished_copies(self.hub), [])
        with mock.patch.object(blobs, "pid_alive", lambda pid, stamp: False):
            self.assertEqual(blobs.clean_copies(self.hub)["count"], 1)
        self.assertFalse(temp.exists())


    def test_a_copy_that_is_the_source_itself_never_frees_the_source(self) -> None:
        extra = put_blob(self.stray, b"self-copy")
        r = store_models.delete_models(self.stray, self.active, [], leftovers={extra: str(self.stray)})
        self.assertEqual(r["failed"][0]["reason"], "unverified")
        self.assertTrue(self.blob(self.stray, extra).exists())

    def test_no_program_is_closed_for_a_delete_that_would_be_refused(self) -> None:
        with self.assertRaises(blobs.Refused) as ctx:
            store_models.check_delete(self.stray, self.active, ["gone:1b"], closing={7})
        self.assertEqual(ctx.exception.code, "model_not_listed")
        (self.stray / "manifests" / "registry.ollama.ai" / "library" / "b" / "4b").write_text("{bad", encoding="utf-8")
        with self.assertRaises(blobs.Refused):
            store_models.check_delete(self.stray, self.active, ["a:8b"], closing={7})
        # Tolerated only while the program being closed holds that file.
        with mock.patch.object(store_models, "holders_of", lambda p: [{"pid": 7, "name": "V", "image": "v.exe"}]):
            store_models.check_delete(self.stray, self.active, ["a:8b"], closing={7})


class CloseTests(Case):
    def test_only_allowed_current_holders_are_closed(self) -> None:
        ended: list[int] = []
        state = {"held": [{"pid": 10, "name": "A", "image": "a.exe"}, {"pid": 11, "name": "Code", "image": "code.exe"},
                          {"pid": 12, "name": "B", "image": "b.exe"}]}

        def end(pid: int, force: bool) -> None:
            ended.append(pid)
            state["held"] = [h for h in state["held"] if h["pid"] != pid]

        with mock.patch.object(store_models, "holders_of", lambda paths: list(state["held"])), \
                mock.patch.object(store_models, "end_process", end):
            left = store_models.close_holders([self.blob(self.stray, self.only_a)], [10, 11, 99])
        # 12 was not clicked, 11 is the editor (never closed), 99 holds nothing now.
        self.assertEqual((ended, left), ([10], []))

    def test_a_program_that_stays_is_never_forced_without_its_own_click(self) -> None:
        calls: list = []
        held = [{"pid": 10, "name": "A", "image": "a.exe"}]

        def end(pid: int, force: bool) -> None:
            calls.append((pid, force))
            if force:
                held.clear()

        path = self.blob(self.stray, self.only_a)
        with mock.patch.object(store_models, "holders_of", lambda paths: list(held)), \
                mock.patch.object(store_models, "end_process", end):
            left = store_models.close_holders([path], [10])
            self.assertEqual((calls, [h["pid"] for h in left]), ([(10, False)], [10]))
            self.assertEqual(store_models.close_holders([path], [], [10]), [])
        self.assertEqual(calls[-1], (10, True))


class MoveTests(Case):
    def test_move_verifies_keeps_shared_and_skips_present(self) -> None:
        # The shared blob is already in the active folder as a valid copy: it is not copied again.
        put_blob(self.active, b"shared-weights")
        r = store_models.move_models(self.stray, self.active, ["a:8b"], self.active)
        self.assertEqual((r["models"], r["failed"], r["already_there"]), (["a:8b"], [], 1))
        self.assertTrue(self.blob(self.active, self.only_a).is_file())
        self.assertTrue((self.active / "manifests" / "registry.ollama.ai" / "library" / "a" / "8b").is_file())
        # Source: the moved model's own blob and manifest are gone; the blob b still needs stays.
        self.assertFalse(self.blob(self.stray, self.only_a).exists())
        self.assertTrue(self.blob(self.stray, self.shared).exists())
        self.assertIn("a:8b", [m["tag"] for m in store_models.list_models(self.active)])

    def test_blob_metadata_moves_and_goes_with_its_blob(self) -> None:
        meta = self.stray / "metadata" / f"{self.only_a}.json"
        meta.parent.mkdir()
        meta.write_text("{}", encoding="utf-8")
        shared_meta = self.stray / "metadata" / f"{self.shared}.json"
        shared_meta.write_text("{}", encoding="utf-8")
        store_models.move_models(self.stray, self.active, ["a:8b"], self.active)
        self.assertTrue((self.active / "metadata" / f"{self.only_a}.json").is_file())
        self.assertFalse(meta.exists())
        # The shared blob stays for b:4b, and so does its metadata.
        self.assertTrue(shared_meta.exists())

    def test_different_manifest_at_destination_needs_replace(self) -> None:
        put_manifest(self.active, "registry.ollama.ai/library/a/8b", [self.only_a], extra="other")
        with self.assertRaises(blobs.Refused) as ctx:
            store_models.move_models(self.stray, self.active, ["a:8b"], self.active)
        self.assertEqual(ctx.exception.code, "manifest_conflict")
        self.assertTrue(self.blob(self.stray, self.only_a).exists())
        r = store_models.move_models(self.stray, self.active, ["a:8b"], self.active, replace=True)
        self.assertEqual((r["models"], r["replaced"]), (["a:8b"], ["a:8b"]))

    def test_damaged_source_blob_leaves_the_model_in_place(self) -> None:
        # Content that does not match its sha256 name: the copy fails its check and nothing of the model moves.
        damaged = self.blob(self.stray, self.only_b)
        damaged.write_bytes(b"tampered")
        # Old again, so the "download may be running" guard does not refuse first.
        old = damaged.stat().st_mtime - 10 * 24 * 3600
        os.utime(damaged, (old, old))
        r = store_models.move_models(self.stray, self.active, ["b:4b"], self.active)
        self.assertEqual((r["models"], r["remaining_models"]), ([], ["b:4b"]))
        self.assertTrue(self.blob(self.stray, self.only_b).exists())
        self.assertFalse(self.blob(self.active, self.only_b).exists())
        self.assertFalse((self.active / "manifests" / "registry.ollama.ai" / "library" / "b").exists())

    def test_low_space_and_overlapping_destination_refused(self) -> None:
        with mock.patch.object(blobs, "_free_bytes", lambda p: 10):
            with self.assertRaises(blobs.Refused) as ctx:
                store_models.move_models(self.stray, self.active, ["a:8b"], self.active)
        self.assertEqual(ctx.exception.code, "dest_low_space")
        with self.assertRaises(blobs.Refused) as ctx:
            store_models.move_models(self.stray, self.active, ["a:8b"], self.stray / "sub")
        self.assertEqual(ctx.exception.code, "dest_inside_store")
        self.assertTrue(self.blob(self.stray, self.only_a).exists())


class StaleVariableTests(unittest.TestCase):
    """The cause of the refused deletes: a stale process OLLAMA_MODELS counted as a folder Ollama may use."""

    def test_saved_user_value_beats_a_stale_process_copy(self) -> None:
        env = {"OLLAMA_MODELS": r"D:\Ollama\models"}
        named = active_store.all_named(env=env, files=(Path("none.db"), Path("none.log")),
                                       scopes={"user": {"OLLAMA_MODELS": r"F:\Ollama"}, "machine": {}})
        self.assertEqual(named, [r"F:\Ollama"])

    def test_process_copy_counts_when_nothing_is_saved(self) -> None:
        env = {"OLLAMA_MODELS": r"D:\Ollama\models"}
        named = active_store.all_named(env=env, files=(Path("none.db"), Path("none.log")))
        self.assertEqual(named, [r"D:\Ollama\models"])

    def test_spawned_ollama_gets_the_saved_value(self) -> None:
        env = active_store.live_ollama_env({"OLLAMA_MODELS": r"D:\Ollama\models", "PATH": "x"},
                                           scopes={"user": {"OLLAMA_MODELS": r"F:\Ollama"}, "machine": {}})
        self.assertEqual((env["OLLAMA_MODELS"], env["PATH"]), (r"F:\Ollama", "x"))


class CliTests(Case):
    """``engines blobs --store PATH --model TAG`` through the command's own handler."""

    def run_cli(self, *argv: str, selected: set | None = None) -> tuple[int, dict]:
        parser = argparse.ArgumentParser()
        cli.configure(parser)
        args = parser.parse_args(list(argv))
        out = io.StringIO()
        with mock.patch.object(cli, "_active_store", lambda: (self.active, "server")), \
                mock.patch.object(cli, "_known_stores", lambda root: []), \
                mock.patch.object(cli, "_protected_stores", lambda root: []), \
                mock.patch.object(cli, "_origin_logs", lambda: []), \
                mock.patch.object(cli, "_unused_models", lambda a, r: []), \
                mock.patch.object(cli, "_selected_tags", lambda a, r: set(selected or ())), \
                mock.patch.object(blobs, "fixed_roots", lambda: [self.root]), \
                contextlib.redirect_stdout(out), contextlib.redirect_stderr(io.StringIO()):
            code = cli._blobs(args, self.root)
        text = out.getvalue().strip()
        # A result is one indented document; a refusal is one line (the page reads either the same way).
        try:
            return code, json.loads(text)
        except ValueError:
            return code, json.loads(text.splitlines()[-1])

    def test_delete_one_model_says_what_went(self) -> None:
        code, doc = self.run_cli("blobs", "--delete", "--permanent", "--store", str(self.stray), "--model", "a:8b",
                                 "--format", "json")
        self.assertEqual((code, doc["models"]), (0, ["a:8b"]))
        self.assertIn("Models deleted for good: 1", doc["summary"])

    def test_failure_names_the_holder_and_what_remains(self) -> None:
        def fake_unlink(path: Path) -> None:
            err = PermissionError(13, "in use")
            err.winerror = 32  # type: ignore[attr-defined]
            raise err

        with mock.patch.object(store_models, "_unlink", fake_unlink), \
                mock.patch.object(store_models, "holders_of", lambda p: [{"pid": 7, "name": "Viewer", "image": "v.exe"}]):
            code, doc = self.run_cli("blobs", "--delete", "--permanent", "--store", str(self.stray), "--model", "a:8b",
                                     "--format", "json")
        self.assertEqual(code, 1)
        self.assertIn("Viewer", doc["summary"])
        self.assertIn("Models still there: a:8b", doc["summary"])

    def test_close_pid_closes_then_runs(self) -> None:
        calls: list = []
        with mock.patch.object(store_models, "close_holders", lambda paths, pids, forced: calls.append(pids) or []):
            code, _doc = self.run_cli("blobs", "--delete", "--permanent", "--store", str(self.stray), "--model", "b:4b",
                                      "--close-pid", "7", "--format", "json")
        self.assertEqual((code, calls), (0, [[7]]))

    def test_move_models_cli(self) -> None:
        code, doc = self.run_cli("blobs", "--move", str(self.active), "--store", str(self.stray), "--model", "b:4b",
                                 "--format", "json")
        self.assertEqual((code, doc["models"]), (0, ["b:4b"]))
        self.assertIn("Models moved to", doc["summary"])

    def test_files_left_in_the_source_after_a_move_fail_the_run(self) -> None:
        def fake_unlink(path: Path) -> None:
            raise PermissionError(13, "in use")

        with mock.patch.object(store_models, "_unlink", fake_unlink):
            code, doc = self.run_cli("blobs", "--move", str(self.active), "--store", str(self.stray), "--model", "b:4b",
                                     "--format", "json")
        self.assertEqual(code, 1)
        self.assertTrue(doc["left_in_source"])

    def test_retry_removes_only_the_recorded_files(self) -> None:
        older = put_blob(self.stray, b"unused-long-before")
        locked = self.blob(self.stray, self.only_a)
        real = store_models._unlink

        def fake(path: Path) -> None:
            if path == locked:
                raise PermissionError(13, "in use")
            real(path)

        base = ["blobs", "--delete", "--permanent", "--store", str(self.stray), "--format", "json"]
        with mock.patch.object(store_models, "_unlink", fake):
            code, _doc = self.run_cli(*base, "--model", "a:8b")
        self.assertEqual(code, 1)
        code, doc = self.run_cli(*base, "--leftovers")
        self.assertEqual((code, doc["count"]), (0, 1))
        self.assertFalse(locked.exists())
        self.assertTrue(self.blob(self.stray, older).exists())

    def test_a_move_never_deletes_what_a_failed_delete_left_and_the_record_survives(self) -> None:
        left = put_blob(self.stray, b"left-by-delete")
        store_models.save_leftovers(self.root, self.stray, {left: None})
        code, _doc = self.run_cli("blobs", "--move", str(self.active), "--store", str(self.stray), "--model", "b:4b",
                                  "--leftovers", "--format", "json")
        self.assertEqual(code, 0)
        self.assertTrue(self.blob(self.stray, left).exists())
        self.assertEqual(store_models.load_leftovers(self.root, self.stray), {left: None})
        _code, doc = self.run_cli("blobs", "--scan", "--format", "json")
        self.assertEqual(next(s for s in doc["stores"] if not s["active"])["leftovers"]["count"], 1)

    def test_a_refused_retry_changes_nothing(self) -> None:
        left = put_blob(self.stray, b"left-by-delete")
        store_models.save_leftovers(self.root, self.stray, {left: None})
        code, doc = self.run_cli("blobs", "--delete", "--permanent", "--store", str(self.stray), "--model", "gone:1b",
                                 "--leftovers", "--format", "json")
        self.assertEqual((code, doc["code"]), (2, "model_not_listed"))
        self.assertTrue(self.blob(self.stray, left).exists())

    def test_nothing_is_closed_when_the_destination_would_refuse(self) -> None:
        calls: list = []
        with mock.patch.object(blobs, "_free_bytes", lambda p: 10), \
                mock.patch.object(store_models, "close_holders", lambda *a: calls.append(a) or []):
            code, doc = self.run_cli("blobs", "--move", str(self.root / "elsewhere"), "--store", str(self.stray),
                                     "--model", "b:4b", "--close-pid", "7", "--format", "json")
        self.assertEqual((code, doc["code"], calls), (2, "dest_low_space", []))

    def test_model_without_store_refused(self) -> None:
        code, doc = self.run_cli("blobs", "--delete", "--model", "a:8b", "--format", "json")
        self.assertEqual((code, doc["code"]), (2, "model_needs_store"))

    def test_scan_marks_only_a_selected_model_found_nowhere_else(self) -> None:
        _code, doc = self.run_cli("blobs", "--scan", "--format", "json", selected={"a:8b", "kept:1b"})
        stray = next(s for s in doc["stores"] if not s["active"])
        flags = {m["tag"]: m["only_here"] for m in stray["models"]}
        self.assertEqual(flags, {"a:8b": True, "b:4b": False, "hf.co/someone/Model-GGUF:Q4_K_M": False})


class OneRunAtATimeTests(Case):
    """The lock of model-folder changes, folders kept for their leftovers, and the stopped-move sentence."""

    # The command runner of the CLI tests, borrowed (not inherited, so their tests do not run twice).
    run_cli = CliTests.run_cli

    DELETE_A = ("blobs", "--delete", "--permanent", "--store", "", "--model", "a:8b", "--format", "json")

    def delete_a(self) -> tuple[int, dict]:
        """Delete model a:8b of the stray folder for good, through the command."""
        argv = list(self.DELETE_A)
        argv[4] = str(self.stray)
        return self.run_cli(*argv)

    def test_a_second_run_is_refused_while_another_changes_folders(self) -> None:
        with blobs.changing_folders(self.root):
            code, doc = self.delete_a()
        self.assertEqual((code, doc["code"]), (2, "folders_busy"))
        # Refused before anything was read for change, and the sentence says what to do.
        self.assertTrue(self.blob(self.stray, self.only_a).exists())
        self.assertIn("Wait until it ends", doc["summary"])
        code, doc = self.delete_a()
        self.assertEqual((code, doc["models"]), (0, ["a:8b"]))

    def test_a_lock_left_by_an_ended_run_never_blocks(self) -> None:
        # The lock file stays on disk after every run (and after a crash); only a live holder's system lock counts.
        lock = blobs._lock_file(self.root)
        lock.parent.mkdir(parents=True, exist_ok=True)
        lock.write_bytes(b"left by a crashed run")
        handle = open(lock, "a+b")  # noqa: SIM115
        self.assertTrue(blobs._try_lock(handle))
        # Closing without unlocking is what a process that ends abruptly does: the system releases the lock.
        handle.close()
        code, doc = self.delete_a()
        self.assertEqual((code, doc["models"]), (0, ["a:8b"]))

    def test_scan_is_not_blocked_by_a_running_change(self) -> None:
        with blobs.changing_folders(self.root):
            code, doc = self.run_cli("blobs", "--scan", "--format", "json")
        self.assertEqual(code, 0)
        self.assertTrue(doc["stores"])

    def test_a_folder_with_only_metadata_left_stays_listed_until_its_leftovers_go(self) -> None:
        bare = self.root / "bare"
        meta = bare / "metadata" / ("sha256-" + "c" * 64 + ".json")
        meta.parent.mkdir(parents=True)
        meta.write_text("{}", encoding="utf-8")
        store_models.save_leftovers(self.root, bare, {meta.stem: None})
        _code, doc = self.run_cli("blobs", "--scan", "--format", "json")
        row = next(s for s in doc["stores"] if Path(s["path"]) == bare)
        self.assertEqual((row["leftovers_only"], row["leftovers"]["count"]), (True, 1))
        # A stray folder with a store keeps its normal actions (not marked as listed for leftovers only).
        self.assertFalse(next(s for s in doc["stores"] if Path(s["path"]) == self.stray)["leftovers_only"])
        code, _doc = self.run_cli("blobs", "--delete", "--permanent", "--store", str(bare), "--leftovers",
                                  "--format", "json")
        self.assertEqual((code, meta.exists()), (0, False))
        _code, doc = self.run_cli("blobs", "--scan", "--format", "json")
        self.assertFalse(any(Path(s["path"]) == bare for s in doc["stores"]))

    def recorded_copy(self, store: Path) -> Path:
        """A half copy in *store*'s blobs folder, recorded as this tool's own (as a stopped move leaves it)."""
        temp = store / "blobs" / ("sha256-" + "e" * 64 + blobs.MOVING_SUFFIX)
        temp.write_bytes(b"half")
        with blobs.tracking_copies(self.root):
            blobs._note_copy(temp, True)
        return temp

    def test_blocked_scan_names_a_stopped_move_not_a_download(self) -> None:
        self.recorded_copy(self.active)
        with mock.patch.object(blobs, "pid_alive", lambda pid, stamp: False):
            _code, doc = self.run_cli("blobs", "--scan", "--format", "json")
        self.assertEqual((doc["blocked"], doc["unfinished"]["count"]), ("copies", 1))
        with mock.patch.object(blobs, "pid_alive", lambda pid, stamp: True):
            _code, doc = self.run_cli("blobs", "--scan", "--format", "json")
        self.assertEqual(doc["blocked"], "moving")
        # One file the tool did not write: a download may be running after all.
        (self.active / "blobs" / ("sha256-" + "f" * 64 + "-partial")).write_bytes(b"x")
        with mock.patch.object(blobs, "pid_alive", lambda pid, stamp: False):
            _code, doc = self.run_cli("blobs", "--scan", "--format", "json")
        self.assertEqual(doc["blocked"], "partial")

    def test_a_refusal_for_a_stopped_moves_copies_says_how_to_clear_it(self) -> None:
        self.recorded_copy(self.stray)
        with mock.patch.object(blobs, "pid_alive", lambda pid, stamp: False):
            code, doc = self.delete_a()
        self.assertEqual((code, doc["code"]), (2, "busy_copies"))
        self.assertIn("Remove Unfinished Copies", doc["summary"])

    def test_every_model_checked_asks_the_bin_for_the_whole_folder_before_a_close(self) -> None:
        asked: list = []

        def plan(path: Path, need: int) -> dict:
            asked.append(need)
            return {"mode": "trash", "reason": "", "free_bytes": 10**12}

        unused = put_blob(self.stray, b"unused-in-the-folder")
        tags = [m["tag"] for m in store_models.list_models(self.stray)]
        with mock.patch.object(trash, "plan", plan):
            store_models.check_delete(self.stray, self.active, tags, to_trash=True, closing={7})
        # The whole-folder delete sends every file, the unused blob included.
        whole = sum(p.stat().st_size for p in self.stray.rglob("*") if p.is_file())
        self.assertEqual(asked, [whole])
        self.assertTrue(self.blob(self.stray, unused).exists())


if __name__ == "__main__":
    unittest.main()
