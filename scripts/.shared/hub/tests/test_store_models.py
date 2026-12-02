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
        r = store_models.delete_models(self.stray, self.active, [], leftovers=True)
        self.assertEqual((r["count"], r["failed"]), (1, []))
        self.assertFalse(self.blob(self.stray, stray_left).exists())
        self.assertTrue(self.blob(self.stray, self.shared).exists())
        self.assertTrue(self.blob(self.stray, self.only_a).exists())

    def test_read_only_file_is_removed(self) -> None:
        path = self.blob(self.stray, self.only_b)
        os.chmod(path, stat.S_IREAD)
        store_models.delete_models(self.stray, self.active, ["b:4b"])
        self.assertFalse(path.exists())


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
        with mock.patch.object(store_models, "close_holders", lambda paths, pids: calls.append(pids) or []):
            code, _doc = self.run_cli("blobs", "--delete", "--permanent", "--store", str(self.stray), "--model", "b:4b",
                                      "--close-pid", "7", "--format", "json")
        self.assertEqual((code, calls), (0, [[7]]))

    def test_move_models_cli(self) -> None:
        code, doc = self.run_cli("blobs", "--move", str(self.active), "--store", str(self.stray), "--model", "b:4b",
                                 "--format", "json")
        self.assertEqual((code, doc["models"]), (0, ["b:4b"]))
        self.assertIn("Models moved to", doc["summary"])

    def test_model_without_store_refused(self) -> None:
        code, doc = self.run_cli("blobs", "--delete", "--model", "a:8b", "--format", "json")
        self.assertEqual((code, doc["code"]), (2, "model_needs_store"))

    def test_scan_marks_only_a_selected_model_found_nowhere_else(self) -> None:
        _code, doc = self.run_cli("blobs", "--scan", "--format", "json", selected={"a:8b", "kept:1b"})
        stray = next(s for s in doc["stores"] if not s["active"])
        flags = {m["tag"]: m["only_here"] for m in stray["models"]}
        self.assertEqual(flags, {"a:8b": True, "b:4b": False, "hf.co/someone/Model-GGUF:Q4_K_M": False})


if __name__ == "__main__":
    unittest.main()
