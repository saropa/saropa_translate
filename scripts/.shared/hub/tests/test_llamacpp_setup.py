"""Setup of the llama.cpp runner: status, llama.cpp install and model file downloads.

Every request goes to a fake opener and every program to a fake runner
(``_hub_env`` blocks sockets and subprocesses); nothing is downloaded or run.
The owner go-ahead variable is never set (contributor rule 1.2): the CLI's
go-ahead is replaced by a fake that passes or refuses.
"""
from __future__ import annotations

import hashlib
import io
import json
import sys
import tempfile
import unittest
import zipfile
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest import mock

# Cache isolation first (repo rule), then the hub test environment.
_SHARED = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(_SHARED / "i18n" / "tests"))
import _isolation  # noqa: E402,F401
import _hub_env  # noqa: E402,F401  (after _isolation)
from hub.cli import llamacpp as cli  # noqa: E402
from hub.engines.gate import NoGoAhead  # noqa: E402
from hub.engines import blobs  # noqa: E402
from hub.engines.llamacpp import build, catalog, download, files, places, relocate, sources, status  # noqa: E402
from hub.pc_profile.live import FakeResources  # noqa: E402

GIB = 1024 ** 3
MODEL = catalog.find("qwen4-35b-a3b@llama.cpp")
OWNER_PC = dict(vram={"Fake 8 GB": (int(7.5 * GIB), 8 * GIB)}, ram=(int(24e9), int(29e9)))


class FakeResponse:
    """One HTTP answer: status, body, final address."""

    def __init__(self, body: bytes, status: int = 200, url: str = "https://huggingface.co/x"):
        """Serve *body* in chunks."""
        self._body = io.BytesIO(body)
        self.status = status
        self.headers = {}
        self._url = url
        self.closed = False

    def read(self, n=-1):
        """Next bytes."""
        return self._body.read(n)

    def geturl(self):
        """The address after redirects."""
        return self._url

    def close(self):
        """Closed."""
        self.closed = True


class FakeOpener:
    """Answers by URL from a table of callables (url, headers) -> FakeResponse; every request kept."""

    def __init__(self, table):
        """*table* maps a URL to a response maker."""
        self.table = table
        self.requests: list[tuple[str, dict]] = []

    def __call__(self, url, headers):
        """One request."""
        self.requests.append((url, dict(headers)))
        return self.table[url](url, headers)


def serve(body: bytes, url: str = "https://huggingface.co/x"):
    """A maker that honors a Range header with 206 and the rest of *body*."""
    def make(_url, headers):
        rng = headers.get("Range")
        if rng:
            start = int(rng.split("=")[1].rstrip("-"))
            return FakeResponse(body[start:], 206, url)
        return FakeResponse(body, 200, url)
    return make


def sha(data: bytes) -> str:
    """Hex sha256."""
    return hashlib.sha256(data).hexdigest()


class DownloadTests(unittest.TestCase):
    """Resumable, checked file downloads."""

    def setUp(self):
        """A temporary folder."""
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)

    def tearDown(self):
        """Remove it."""
        self.tmp.cleanup()

    def item(self, data: bytes, digest: str | None = "auto", url="https://huggingface.co/r/resolve/main/f.gguf"):
        """A RemoteFile for *data*."""
        return download.RemoteFile(url, self.dir / "f.gguf", len(data), sha(data) if digest == "auto" else digest)

    def test_whole_file_checked_and_renamed(self):
        """A full download lands under its name with no part left."""
        data = b"abc" * 1000
        item = self.item(data)
        download.fetch(item, FakeOpener({item.url: serve(data)}))
        self.assertEqual(item.dest.read_bytes(), data)
        self.assertFalse((self.dir / "f.gguf.part").exists())

    def test_resume_asks_for_the_rest(self):
        """A part on disk is continued with a Range request, and the hash covers both pieces."""
        data = bytes(range(256)) * 10
        item = self.item(data)
        (self.dir / "f.gguf.part").write_bytes(data[:1000])
        opener = FakeOpener({item.url: serve(data)})
        download.fetch(item, opener)
        self.assertEqual(opener.requests[0][1], {"Range": "bytes=1000-"})
        self.assertEqual(item.dest.read_bytes(), data)

    def test_server_ignoring_the_range_replaces_the_part(self):
        """A 200 answer to a resume is the whole file; the part is rewritten, not appended to."""
        data = b"xyz" * 500
        item = self.item(data)
        (self.dir / "f.gguf.part").write_bytes(b"junk")
        download.fetch(item, FakeOpener({item.url: lambda u, h: FakeResponse(data, 200, u)}))
        self.assertEqual(item.dest.read_bytes(), data)

    def test_hash_mismatch_deletes_and_short_body_keeps_the_part(self):
        """A wrong sha256 deletes the part; a dropped connection keeps it for the next resume."""
        data = b"q" * 100
        bad = self.item(data, digest="0" * 64)
        with self.assertRaises(download.DownloadError):
            download.fetch(bad, FakeOpener({bad.url: serve(data)}))
        self.assertFalse((self.dir / "f.gguf.part").exists())
        short = self.item(data)
        with self.assertRaises(download.DownloadError):
            download.fetch(short, FakeOpener({short.url: lambda u, h: FakeResponse(data[:40], 200, u)}))
        self.assertEqual((self.dir / "f.gguf.part").stat().st_size, 40)
        self.assertFalse(short.dest.exists())

    def test_unknown_hosts_refused(self):
        """Only GitHub and Hugging Face, over https; a redirect elsewhere keeps nothing."""
        self.assertTrue(download.allowed_url("https://cas-bridge.xethub.hf.co/abc"))
        self.assertTrue(download.allowed_url("https://objects.githubusercontent.com/x"))
        self.assertFalse(download.allowed_url("http://huggingface.co/x"))
        self.assertFalse(download.allowed_url("https://evil-huggingface.co.example.com/x"))
        data = b"z" * 10
        item = self.item(data)
        with self.assertRaises(download.DownloadError):
            download.fetch(item, FakeOpener({item.url: lambda u, h: FakeResponse(data, 200, "https://example.com/x")}))
        self.assertFalse(item.dest.exists())

    def test_finished_file_is_not_fetched_again(self):
        """A destination with the listed size is kept without a request."""
        data = b"done"
        item = self.item(data)
        item.dest.write_bytes(data)
        opener = FakeOpener({})
        download.fetch(item, opener)
        self.assertEqual(opener.requests, [])


def release_json(cudas=("12.4", "13.1"), number=12980, digest=True) -> dict:
    """A GitHub release answer with Windows CUDA builds and runtimes, plus other assets."""
    assets = [{"name": f"llama-b{number}-bin-win-cpu-x64.zip", "size": 1, "browser_download_url": "https://github.com/a"}]
    for v in cudas:
        for name in (f"llama-b{number}-bin-win-cuda-{v}-x64.zip", f"cudart-llama-bin-win-cuda-{v}-x64.zip"):
            asset = {"name": name, "size": 10, "browser_download_url": f"https://github.com/ggml-org/llama.cpp/{name}"}
            if digest:
                asset["digest"] = "sha256:" + "a" * 64
            assets.append(asset)
    return {"tag_name": f"b{number}", "assets": assets}


def zip_bytes(entries: dict[str, bytes]) -> bytes:
    """A zip archive of *entries*."""
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        for name, data in entries.items():
            z.writestr(name, data)
    return buf.getvalue()


class SourcesTests(unittest.TestCase):
    """Release choice, install, and the model file list."""

    def setUp(self):
        """A temporary llama.cpp folder."""
        self.tmp = tempfile.TemporaryDirectory()
        self.folder = Path(self.tmp.name)

    def tearDown(self):
        """Remove it."""
        self.tmp.cleanup()

    def test_pick_follows_the_driver(self):
        """The highest CUDA build the driver runs, with its matching runtime; none fits names the driver."""
        newest = sources.pick(release_json(), self.folder, (13, 2))
        self.assertEqual((newest.build, newest.cuda), (12980, (13, 1)))
        self.assertIn("cudart-llama-bin-win-cuda-13.1", newest.cudart.dest.name)
        older = sources.pick(release_json(), self.folder, (12, 8))
        self.assertEqual(older.cuda, (12, 4))
        self.assertEqual(older.main.sha256, "a" * 64)
        with self.assertRaises(sources.NoBuild):
            sources.pick(release_json(), self.folder, (11, 8))
        with self.assertRaises(sources.NoBuild):
            sources.pick({"assets": []}, self.folder, None)

    def test_newest_skips_releases_without_windows_builds(self):
        """A versioned release with no Windows files (GitHub's "latest") and drafts are passed over."""
        versioned = {"tag_name": "v0.7.0", "assets": [{"name": "llama.cpp-v0.7.0.tar.gz"}]}
        draft = {**release_json(), "draft": True}
        older = release_json(number=12975)
        got = sources.newest([versioned, draft, older, release_json()], self.folder, None)
        self.assertEqual(got.build, 12980)
        with self.assertRaises(sources.NoBuild) as caught:
            sources.newest([versioned], self.folder, None)
        self.assertIn("recent releases", str(caught.exception))
        # A driver too old for every build says so instead of "no build".
        with self.assertRaises(sources.NoBuild) as caught:
            sources.newest([versioned, release_json()], self.folder, (11, 8))
        self.assertIn("driver", str(caught.exception))

    def test_driver_cuda_from_nvidia_smi(self):
        """The header's CUDA Version is read; no output is None."""
        text = "| NVIDIA-SMI 580.12   Driver Version: 580.12   CUDA Version: 13.0     |"
        self.assertEqual(sources.driver_cuda(lambda a, t: (0, text)), (13, 0))
        self.assertIsNone(sources.driver_cuda(lambda a, t: (1, "")))

    def release(self, main: bytes, cudart: bytes | None = None) -> sources.Release:
        """A Release whose archives are served by self.opener."""
        dl = self.folder / "downloads"
        m = download.RemoteFile("https://github.com/m.zip", dl / "llama-b12980-bin-win-cuda-12.4-x64.zip", len(main), sha(main))
        c = download.RemoteFile("https://github.com/c.zip", dl / "cudart.zip", len(cudart), sha(cudart)) if cudart else None
        table = {m.url: serve(main, m.url)}
        if c:
            table[c.url] = serve(cudart, c.url)
        self.opener = FakeOpener(table)
        return sources.Release(12980, (12, 4), m, c)

    def test_install_unpacks_and_replaces_the_old_build(self):
        """Both archives land in bin (a nested folder moves up); the old build is gone; archives removed."""
        old = files.server_exe(self.folder)
        old.parent.mkdir(parents=True)
        old.write_bytes(b"old")
        (old.parent / "stale.dll").write_bytes(b"x")
        exe_name = build.exe_name()
        rel = self.release(zip_bytes({f"build/{exe_name}": b"new", "build/ggml.dll": b"g"}),
                           zip_bytes({"cudart64_12.dll": b"c"}))
        exe = sources.install(self.folder, rel, self.opener)
        self.assertEqual(exe.read_bytes(), b"new")
        names = {p.name for p in exe.parent.iterdir()}
        self.assertEqual(names, {exe_name, "ggml.dll", "cudart64_12.dll"})
        self.assertFalse((self.folder / "bin.old").exists())
        self.assertEqual(list((self.folder / "downloads").iterdir()), [])

    def test_install_without_a_server_keeps_the_old_build(self):
        """An archive with no llama-server changes nothing in bin."""
        old = files.server_exe(self.folder)
        old.parent.mkdir(parents=True)
        old.write_bytes(b"old")
        rel = self.release(zip_bytes({"readme.txt": b"x"}))
        with self.assertRaises(download.DownloadError):
            sources.install(self.folder, rel, self.opener)
        self.assertEqual(old.read_bytes(), b"old")

    def test_zip_slip_refused(self):
        """An entry that climbs out of the folder stops the install."""
        rel = self.release(zip_bytes({"../evil.txt": b"x", build.exe_name(): b"new"}))
        with self.assertRaises(download.DownloadError):
            sources.install(self.folder, rel, self.opener)
        self.assertFalse((self.folder / "evil.txt").exists())

    def test_model_files_lists_only_the_quant(self):
        """The tree is filtered to the quant's parts with their sizes and sha256, in name order."""
        tree = [
            {"type": "file", "path": "UD-IQ4_XS/Qwen4-35B-A3B-UD-IQ4_XS-00002-of-00002.gguf", "size": 135,
             "lfs": {"oid": "b" * 64, "size": 11_520_000_000}},
            {"type": "file", "path": "UD-IQ4_XS/Qwen4-35B-A3B-UD-IQ4_XS-00001-of-00002.gguf", "size": 135,
             "lfs": {"oid": "c" * 64, "size": 20_520_000_000}},
            {"type": "file", "path": "Qwen4-35B-A3B-UD-IQ2_XXS-00001-of-00002.gguf", "size": 1},
            {"type": "directory", "path": "UD-IQ4_XS"},
            {"type": "file", "path": "README.md", "size": 10},
        ]
        url = sources.HF_TREE.format(repo=MODEL.hf_repo)
        opener = FakeOpener({url: lambda u, h: FakeResponse(json.dumps(tree).encode(), 200, u)})
        items = sources.model_files(MODEL.hf_repo, "UD-IQ4_XS", self.folder, opener)
        self.assertEqual([i.dest.name for i in items], ["Qwen4-35B-A3B-UD-IQ4_XS-00001-of-00002.gguf",
                                                         "Qwen4-35B-A3B-UD-IQ4_XS-00002-of-00002.gguf"])
        self.assertEqual(items[0].size, 20_520_000_000)
        self.assertEqual(items[0].sha256, "c" * 64)
        self.assertTrue(items[0].url.startswith("https://huggingface.co/unsloth/Qwen4-35B-A3B-GGUF/resolve/main/UD-IQ4_XS/"))
        # A part already on disk counts against what is left.
        items[0].dest.parent.mkdir(parents=True)
        (items[0].dest.parent / (items[0].dest.name + ".part")).write_bytes(b"x" * 20)
        self.assertEqual(sources.remaining_bytes(items), 20_520_000_000 - 20 + 11_520_000_000)


class Drive:
    """A storage.DriveInfo stand-in."""

    def __init__(self, bus="nvme", media="ssd", root="D:\\"):
        """The two fields status reads."""
        self.bus, self.media, self.root = bus, media, root


class StatusTests(unittest.TestCase):
    """The read-only status and its next step."""

    def setUp(self):
        """A temporary llama.cpp folder."""
        self.tmp = tempfile.TemporaryDirectory()
        self.folder = Path(self.tmp.name)

    def tearDown(self):
        """Remove it."""
        self.tmp.cleanup()

    def report(self, build_no=None, drive=None, resources=None):
        """The status with a fake --version runner and drive."""
        runner = (lambda a, t: (0, f"version: {build_no} (abc)")) if build_no else (lambda a, t: (1, ""))
        if build_no:
            exe = files.server_exe(self.folder)
            exe.parent.mkdir(parents=True, exist_ok=True)
            exe.write_bytes(b"")
        where = places.Places(self.folder, places.SOURCE_TOOL, self.folder)
        return status.report(MODEL, where, resources or FakeResources(**OWNER_PC), version_runner=runner,
                             drive_info=lambda p: drive or Drive())

    def test_next_steps_in_order(self):
        """install, upgrade, download, ready as each piece arrives."""
        self.assertEqual(self.report()["next"], "install")
        self.assertEqual(self.report(build_no=12969)["next"], "upgrade")
        doc = self.report(build_no=12980)
        self.assertEqual((doc["next"], doc["quant"]), ("download", "UD-IQ4_XS"))
        # The Engine screen joins this model with its Ollama row by this id.
        self.assertEqual(doc["registry_id"], "qwen4")
        root = files.repo_folder(self.folder, MODEL.hf_repo)
        root.mkdir(parents=True)
        for i in (1, 2):
            (root / f"Qwen4-35B-A3B-UD-IQ4_XS-0000{i}-of-00002.gguf").write_bytes(b"x")
        doc = self.report(build_no=12980)
        self.assertEqual(doc["next"], "ready")
        chosen = [q for q in doc["quants"] if q["chosen"]]
        self.assertEqual([q["quant"] for q in chosen], ["UD-IQ4_XS"])
        self.assertTrue(chosen[0]["downloaded"])

    def test_no_fit_and_disk_warnings(self):
        """A PC with too little memory gets no_fit; a hard disk and a SATA SSD are warned about."""
        small = FakeResources(vram={"Fake 8 GB": (6 * GIB, 8 * GIB)}, ram=(int(4e9), int(8e9)))
        self.assertEqual(self.report(resources=small)["next"], "no_fit")
        self.assertEqual(self.report(drive=Drive("sata", "hdd"))["disk"]["warning"], "hdd")
        self.assertEqual(self.report(drive=Drive("sata", "ssd"))["disk"]["warning"], "not_nvme")
        self.assertIsNone(self.report(drive=Drive("nvme", "ssd"))["disk"]["warning"])


class PlacesTests(unittest.TestCase):
    """Where the server program and the model files go, and where earlier files are found."""

    NAME = "Qwen4-35B-A3B-UD-IQ4_XS.gguf"

    def setUp(self):
        """A hub folder and an Ollama model folder."""
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name) / "hub"
        self.store = Path(self.tmp.name) / "Ollama"
        (self.store / "blobs").mkdir(parents=True)
        (self.store / "manifests").mkdir()
        self.old = files.default_folder(self.root)

    def tearDown(self):
        """Remove them."""
        self.tmp.cleanup()

    def resolve(self, chosen=None, named=None):
        """The places with a fake list of Ollama folders."""
        return places.resolve(chosen, self.root, lambda: [self.store] if named is None else named)

    def put(self, folder, name):
        """A model file under *folder*."""
        root = files.repo_folder(folder, MODEL.hf_repo)
        root.mkdir(parents=True, exist_ok=True)
        (root / name).write_bytes(b"x" * 10)

    def holding(self, where, free=100 * GIB):
        """The folder the quant is used from with *free* bytes on every drive."""
        resources = FakeResources(**OWNER_PC)
        resources.disk_default = (free, 200 * GIB)
        return where.holding(MODEL.hf_repo, "UD-IQ4_XS", 30_000_000_000, resources)

    def test_default_is_a_subfolder_of_ollamas_folder(self):
        """Program and model files go with Ollama's; a program in the hub folder is used until moved."""
        shared = self.store / places.SUBFOLDER
        where = self.resolve()
        self.assertEqual((where.target, where.source, where.program, where.elsewhere), (shared, "ollama", shared, False))
        program_in(self.old)
        where = self.resolve()
        self.assertEqual((where.program, where.elsewhere), (self.old, True))
        program_in(shared)
        self.assertEqual(self.resolve().program, shared)

    def test_hub_folder_when_ollamas_cannot_be_shared(self):
        """No Ollama folder, a missing one or one holding a program: the old default."""
        self.assertEqual(self.resolve(named=[]).target, self.old)
        self.assertEqual(self.resolve(named=[self.store / "gone"]).target, self.old)
        (self.store / "ollama.exe").write_bytes(b"")
        self.assertEqual(self.resolve().source, "tool")

    def test_chosen_folder_wins_and_an_ollama_folder_gets_the_subfolder(self):
        """The setting is used alone; chosen on an Ollama folder, the files stay apart from Ollama's."""
        self.put(self.old, self.NAME)
        chosen = Path(self.tmp.name) / "mine"
        chosen.mkdir()
        where = self.resolve(str(chosen))
        self.assertEqual((where.target, self.holding(where)), (chosen, chosen))
        self.assertEqual(self.resolve(str(self.store)).target, self.store / places.SUBFOLDER)

    def test_files_in_the_old_default_are_found(self):
        """A finished copy is used there; a started one is continued there only while that drive has room."""
        self.put(self.old, self.NAME + ".part")
        self.assertEqual(self.holding(self.resolve()), self.old)
        self.assertEqual(self.holding(self.resolve(), free=GIB), self.store / places.SUBFOLDER)
        self.put(self.old, self.NAME)
        self.assertEqual(self.holding(self.resolve(), free=GIB), self.old)

    def test_whole_folder_delete_keeps_the_subfolder(self):
        """Deleting a folder Ollama no longer uses takes its model parts only."""
        self.put(self.store / places.SUBFOLDER, self.NAME)
        active = Path(self.tmp.name) / "active"
        (active / "blobs").mkdir(parents=True)
        blobs.delete_store(self.store, active)
        self.assertTrue((files.repo_folder(self.store / places.SUBFOLDER, MODEL.hf_repo) / self.NAME).is_file())

    def test_status_says_when_the_download_does_not_fit(self):
        """need_gb and enough describe the folder the download would go to."""
        resources = FakeResources(**OWNER_PC)
        resources.disk_default = (10 * GIB, 100 * GIB)
        doc = status.report(MODEL, self.resolve(), resources, version_runner=lambda a, t: (1, ""),
                            drive_info=lambda p: Drive())
        self.assertEqual((doc["disk"]["enough"], doc["disk"]["need_gb"]), (False, 34.0))
        self.assertEqual(doc["folder"], str(self.store / places.SUBFOLDER))


def program_in(folder: Path) -> None:
    """A small fake llama.cpp install under *folder*: the server and two other files, one in a subfolder."""
    root = files.server_exe(folder).parent
    (root / "sub").mkdir(parents=True, exist_ok=True)
    files.server_exe(folder).write_bytes(b"server")
    (root / "ggml.dll").write_bytes(b"d" * 100)
    (root / "sub" / "note.txt").write_bytes(b"n")


class MoveTests(unittest.TestCase):
    """Moving an installed program: copy, verify, remove; never while a server runs."""

    def setUp(self):
        """A hub folder with an install in its default folder, and a destination."""
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name) / "hub"
        self.old = files.default_folder(self.root)
        self.new = Path(self.tmp.name) / "new"
        program_in(self.old)
        self.names = relocate.program_files(self.old)
        self.running: list[str] | None = []

    def tearDown(self):
        """Remove them."""
        self.tmp.cleanup()

    def move(self, source=None, target=None, free=10 * GIB):
        """One move with a fake process list, --version and drive."""
        return relocate.move(source or self.old, target or self.new, self.root, free_bytes=lambda p: free,
                             lister=lambda: self.running, runner=lambda a, t: (0, "version: 12980 (abc)"))

    def assert_untouched(self, result, code):
        """The failure is recorded, the old install is whole and nothing is at the destination."""
        self.assertEqual((result.code, result.recorded), (code, True))
        self.assertEqual(relocate.program_files(self.old), self.names)
        self.assertEqual(relocate.program_files(self.new), [])
        self.assertFalse((self.new / relocate.STAGING).exists())
        self.assertEqual(relocate.load(self.root).error["code"], code)

    def test_moves_every_file_and_removes_the_old_copy(self):
        """All files arrive, the emptied default folder goes, and the note names the new folder."""
        result = self.move()
        self.assertEqual(result.code, relocate.MOVED)
        self.assertEqual(relocate.program_files(self.new), self.names)
        self.assertFalse(self.old.exists())
        self.assertEqual(relocate.load(self.root), relocate.Record(str(self.new)))
        self.assertEqual(self.move(self.new, self.new).code, relocate.CURRENT)

    def test_never_while_a_server_runs_or_the_list_is_unknown(self):
        """Our server, one whose path is unreadable, or no list: refused. Another program's server is no block."""
        for running, code in (([str(files.server_exe(self.old))], relocate.RUNNING), ([""], relocate.RUNNING),
                              (None, relocate.UNKNOWN_PROCESSES)):
            self.running = running
            self.assert_untouched(self.move(), code)
        self.running = [str(Path(self.tmp.name) / "Ollama" / "lib" / "llama-server.exe")]
        self.assertEqual(self.move().code, relocate.MOVED)

    def test_failures_leave_the_old_install_working(self):
        """A damaged copy, no room, or other files at the destination change nothing."""
        with mock.patch.object(relocate, "copy_file", lambda s, d: d.write_bytes(b"damaged")):
            self.assert_untouched(self.move(), relocate.FAILED)
        self.assert_untouched(self.move(free=10), relocate.ROOM)
        (self.new / "bin").mkdir(parents=True)
        (self.new / "bin" / "theirs.txt").write_bytes(b"x")
        result = self.move()
        self.assertEqual(result.code, relocate.OCCUPIED)
        self.assertEqual(relocate.program_files(self.old), self.names)
        self.assertEqual(relocate.program_files(self.new), ["theirs.txt"])

    def test_files_that_cannot_be_removed_are_offered_again(self):
        """The new copy is used, the old rest is listed, and a later move removes it."""
        real = Path.unlink
        stuck = self.old / "bin" / "ggml.dll"

        def unlink(path, missing_ok=False):
            """Refuse the one held file."""
            if path == stuck:
                raise PermissionError("held")
            real(path, missing_ok=missing_ok)

        with mock.patch.object(Path, "unlink", unlink):
            self.assertEqual(self.move().code, relocate.LEFTOVER)
        record = relocate.load(self.root)
        self.assertEqual((record.folder, record.leftover["files"]), (str(self.new), ["ggml.dll"]))
        self.assertEqual(self.move(self.new, self.new).code, relocate.MOVED)
        self.assertFalse(stuck.exists())
        self.assertIsNone(relocate.load(self.root).leftover)


class CliTests(unittest.TestCase):
    """``translate.py llamacpp`` over fakes."""

    def setUp(self):
        """A temporary hub folder and the CLI's live pieces replaced."""
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.folder = files.default_folder(self.root)
        self.resources = FakeResources(**OWNER_PC)
        self.opener = FakeOpener({})
        self.go_refused = False
        self.ollama: list[Path] = []
        for name, value in (("_root", lambda args: self.root), ("_resources", lambda: self.resources),
                            ("_opener", lambda: self.opener), ("_runner", lambda: (lambda a, t: (1, ""))),
                            ("_go", self.fake_go),
                            # Never this PC's process list.
                            ("_lister", lambda: (lambda: [])),
                            # Never this PC's Ollama: each test names its own model folders.
                            ("_ollama_folders", lambda: self.ollama)):
            patcher = mock.patch.object(cli, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)
        drive = mock.patch("hub.storage.drive_info", lambda p: Drive())
        drive.start()
        self.addCleanup(drive.stop)

    def tearDown(self):
        """Remove it."""
        self.tmp.cleanup()

    def fake_go(self):
        """Pass, or refuse like a run without the owner's go-ahead."""
        if self.go_refused:
            raise NoGoAhead("no owner go-ahead")
        return object()

    def cli(self, *argv) -> tuple[int, str, str]:
        """Run one action; (exit code, stdout, stderr)."""
        import argparse  # noqa: PLC0415
        parser = argparse.ArgumentParser()
        cli.configure(parser)
        args = parser.parse_args(list(argv))
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = cli.run(args)
        return code, out.getvalue(), err.getvalue()

    def test_status_json(self):
        """The document says what is next on a bare PC: install."""
        code, out, _err = self.cli("status", "--format", "json")
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(out)["next"], "install")

    def test_downloads_need_the_go_ahead(self):
        """Without it nothing is asked of any server."""
        self.go_refused = True
        for action in ("install", "download"):
            code, out, _err = self.cli(action, "--format", "jsonl")
            self.assertEqual(code, 2)
            self.assertEqual(json.loads(out.splitlines()[-1])["code"], "no_go_ahead")
        self.assertEqual(self.opener.requests, [])

    def test_download_refuses_without_room(self):
        """The drive's free space must cover what is left plus spare; nothing is fetched otherwise."""
        tree = [{"type": "file", "path": "Qwen4-35B-A3B-UD-IQ4_XS-00001-of-00001.gguf", "size": 1,
                 "lfs": {"oid": "c" * 64, "size": 30_000_000_000}}]
        url = sources.HF_TREE.format(repo=MODEL.hf_repo)
        self.opener.table[url] = lambda u, h: FakeResponse(json.dumps(tree).encode(), 200, u)
        self.resources.disk_default = (10 * GIB, 100 * GIB)
        code, out, _err = self.cli("download", "--format", "jsonl")
        self.assertEqual(code, 2)
        self.assertEqual(json.loads(out.splitlines()[-1])["code"], "disk")
        self.assertEqual([u for u, _h in self.opener.requests], [url])

    def test_download_goes_into_the_ollama_folder_and_folder_can_be_chosen(self):
        """Without a chosen folder the files land in Ollama's folder; ``folder`` changes and resets that."""
        store = self.root / "Ollama"
        (store / "blobs").mkdir(parents=True)
        self.ollama = [store]
        data = b"g" * 300
        name = "Qwen4-35B-A3B-UD-IQ4_XS.gguf"
        tree = [{"type": "file", "path": name, "size": 1, "lfs": {"oid": sha(data), "size": len(data)}}]
        url = sources.HF_TREE.format(repo=MODEL.hf_repo)
        file_url = sources.HF_FILE.format(repo=MODEL.hf_repo, path=name)
        self.opener.table[url] = lambda u, h: FakeResponse(json.dumps(tree).encode(), 200, u)
        self.opener.table[file_url] = serve(data, file_url)
        code, out, _err = self.cli("download", "--format", "jsonl")
        self.assertEqual(code, 0, out)
        shared = store / places.SUBFOLDER
        self.assertEqual((files.repo_folder(shared, MODEL.hf_repo) / name).read_bytes(), data)
        # Ollama's own tools never see the subfolder: nothing unused, nothing half-downloaded.
        found = blobs.scan(store)
        self.assertEqual((found["orphans"], found["partial"], found["blocked"]), ([], [], ""))
        chosen = self.root / "chosen"
        chosen.mkdir()
        code, out, _err = self.cli("folder", "--set", str(chosen), "--format", "json")
        self.assertEqual(code, 0, out)
        self.assertEqual((json.loads(out)["folder"], json.loads(out)["source"]), (str(chosen), "setting"))
        doc = json.loads(self.cli("status", "--format", "json")[1])
        self.assertEqual((doc["folder"], doc["folder_source"], doc["next"]), (str(chosen), "setting", "install"))
        code, out, _err = self.cli("folder", "--default", "--format", "json")
        self.assertEqual(json.loads(out)["folder"], str(shared))
        # Inside Ollama's own files, or not a folder: refused, and the setting stays unset.
        for bad in (store / "blobs", self.root / "nowhere", Path("relative")):
            self.assertEqual(self.cli("folder", "--set", str(bad))[0], 2, bad)
        self.assertEqual(json.loads(self.cli("folder", "--format", "json")[1])["source"], "ollama")

    def test_folder_change_takes_the_program_along_and_move_brings_an_old_install(self):
        """An old install is used, then moved by ``move``; choosing and resetting the folder keeps it findable."""
        store = self.root / "Ollama"
        (store / "blobs").mkdir(parents=True)
        self.ollama = [store]
        program_in(self.folder)
        shared = store / places.SUBFOLDER
        program = json.loads(self.cli("status", "--format", "json")[1])["program"]
        self.assertEqual((program["folder"], program["target"], program["elsewhere"]),
                         (str(self.folder), str(shared), True))
        # A running server refuses the move, and the status then carries the failure.
        with mock.patch.object(cli, "_lister", lambda: (lambda: [str(files.server_exe(self.folder))])):
            code, out, _err = self.cli("move", "--format", "json")
        self.assertEqual((code, json.loads(out)["code"], json.loads(out)["recorded"]), (2, "running", True))
        self.assertEqual(json.loads(self.cli("status", "--format", "json")[1])["program"]["error"]["code"], "running")
        code, out, _err = self.cli("move", "--format", "json")
        self.assertEqual((code, json.loads(out)["code"]), (0, "moved"), out)
        self.assertTrue(files.server_exe(shared).is_file())
        chosen = self.root / "chosen"
        chosen.mkdir()
        for argv, home in ((("--set", str(chosen)), chosen), (("--default",), shared)):
            code, out, _err = self.cli("folder", *argv, "--format", "json")
            self.assertEqual((code, json.loads(out)["program"], json.loads(out)["move"]), (0, str(home), "moved"), out)
        # A move that cannot run at the change leaves the program where it was, still found.
        with mock.patch.object(cli, "_lister", lambda: (lambda: None)):
            code, out, _err = self.cli("folder", "--set", str(chosen), "--format", "json")
        self.assertEqual((code, json.loads(out)["program"]), (0, str(shared)), out)
        self.assertTrue(json.loads(self.cli("status", "--format", "json")[1])["server"]["found"])

    def test_download_fetches_and_checks(self):
        """With room, the quant's file is downloaded and the result is complete."""
        data = b"g" * 300
        name = "Qwen4-35B-A3B-UD-IQ4_XS.gguf"
        tree = [{"type": "file", "path": name, "size": 1, "lfs": {"oid": sha(data), "size": len(data)}}]
        url = sources.HF_TREE.format(repo=MODEL.hf_repo)
        file_url = sources.HF_FILE.format(repo=MODEL.hf_repo, path=name)
        self.opener.table[url] = lambda u, h: FakeResponse(json.dumps(tree).encode(), 200, u)
        self.opener.table[file_url] = serve(data, file_url)
        code, out, _err = self.cli("download", "--format", "jsonl")
        self.assertEqual(code, 0, out)
        self.assertEqual(json.loads(out.splitlines()[-1]), {"event": "done", "quant": "UD-IQ4_XS", "complete": True})
        self.assertEqual((files.repo_folder(self.folder, MODEL.hf_repo) / name).read_bytes(), data)

    def test_install_reports_the_new_build(self):
        """The latest release is installed and its build is said."""
        exe_name = build.exe_name()
        archive = zip_bytes({exe_name: b"server"})
        rel = {"tag_name": "b12980", "assets": [
            {"name": "llama-b12980-bin-win-cuda-12.4-x64.zip", "size": len(archive),
             "browser_download_url": "https://github.com/ggml-org/llama.cpp/releases/download/b12980/main.zip"}]}
        # The answer is the release list; GitHub's "latest" (v0.7.0) has no Windows files.
        listing = [{"tag_name": "v0.7.0", "assets": []}, rel]
        self.opener.table[sources.RELEASE_URL] = lambda u, h: FakeResponse(json.dumps(listing).encode(), 200, u)
        self.opener.table[rel["assets"][0]["browser_download_url"]] = serve(archive, rel["assets"][0]["browser_download_url"])
        # The installed program answers --version in the newer releases' form.
        said = "version: 1.1.1-dev (build 12980, commit 7258196bf)\nbuilt with Clang for Windows x86_64"
        with mock.patch.object(cli, "_runner", lambda: (lambda a, t: (0, said))):
            code, out, err = self.cli("install", "--format", "jsonl")
        self.assertEqual(code, 0, out)
        done = json.loads(out.splitlines()[-1])
        self.assertTrue(done["changed"])
        self.assertEqual(done["build"], 12980)
        self.assertIn(done["log"], err)
        self.assertIn("build 12980", Path(done["log"]).read_text(encoding="utf-8"))
        self.assertEqual(files.server_exe(self.folder).read_bytes(), b"server")
        # A program that reports no build is a failure with its log, never "done".
        code, out, err = self.cli("install", "--format", "jsonl")
        self.assertEqual(code, 1, out)
        refused = json.loads(out.splitlines()[-1])
        self.assertEqual(refused["code"], "unreadable")
        self.assertIn("no output, exit code 1", Path(refused["log"]).read_text(encoding="utf-8"))

    def test_both_version_forms_are_read(self):
        """Older releases lead with the build number, newer ones name it inside the parentheses."""
        self.assertEqual(build.parse_version("version: 12973 (1a2b3c4)"), 12973)
        self.assertEqual(build.parse_version("version: 1.1.1-dev (build 13023, commit 7258196bf)"), 13023)
        self.assertIsNone(build.parse_version("version: 1.1.1-dev"))


if __name__ == "__main__":
    unittest.main()
