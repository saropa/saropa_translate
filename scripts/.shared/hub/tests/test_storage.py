"""Tests for hub/storage.py (storage profiling) using temp folders and tiny sizes only.

Why these tests: the profiler writes files on the owner's drives, so the
guarantees that matter most are that its probe folder is always removed,
that refused folders (protected or other projects) are never written, that
--list and --dry-run write nothing, and that the recommendation never puts
the cache on a network share. No test measures a real drive: every probe
runs in a fresh temporary folder with 1 MiB and a handful of operations.
"""
from __future__ import annotations

import sys
from pathlib import Path

# Cache isolation first (repo rule), before anything imports target_paths;
# then the hub test environment (contributor rules 2.2: no sockets, no
# subprocesses). This file predated _hub_env and lacked the second import.
_SHARED = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(_SHARED / "i18n" / "tests"))
import _isolation  # noqa: E402,F401
sys.path.insert(0, str(Path(__file__).resolve().parent))
import _hub_env  # noqa: E402,F401  (after _isolation)

sys.path.insert(0, str(_SHARED))
import copy  # noqa: E402
import json  # noqa: E402
import os  # noqa: E402
import tempfile  # noqa: E402
import unittest  # noqa: E402
from unittest import mock  # noqa: E402

from hub import storage  # noqa: E402

# Tiny settings so a probe takes milliseconds and writes about 1 MiB.
TINY = {"size_mib": 1, "max_seconds": 10.0, "random_reads": 8, "fsync_writes": 3}


def _entry(folder, drive_type="fixed", media="ssd", fs="NTFS", free_gib=100.0,
           seq=500.0, fsync_ms=1.0, rand_ms=0.1, cached=False):
    """Synthetic measured candidate for the recommendation tests."""
    return {"folder": folder,
            "drive": {"drive_type": drive_type, "media": media, "filesystem": fs,
                      "free_bytes": int(free_gib * 1024 ** 3)},
            "measure": {"seq_read": {"mb_per_s": seq, "possibly_cached": cached},
                        "random_read": {"p50_ms": rand_ms, "possibly_cached": cached},
                        "fsync": {"p50_ms": fsync_ms}}}


class MeasureTests(unittest.TestCase):
    """measure(): real I/O, but only inside a temporary folder."""

    def setUp(self):
        """Fresh empty folder per test, removed afterwards."""
        self._tmp = tempfile.TemporaryDirectory(prefix="saropa_storage_test_")
        self.dir = Path(self._tmp.name)

    def tearDown(self):
        """Remove the temporary folder."""
        self._tmp.cleanup()

    def test_measures_all_phases_and_removes_probe(self):
        """All four phases report numbers and the probe folder is gone afterwards."""
        result = storage.measure(self.dir, **TINY)
        self.assertNotIn("error", result)
        self.assertEqual(result["seq_write"]["bytes"], 1024 * 1024)
        self.assertEqual(result["seq_read"]["bytes"], 1024 * 1024)
        self.assertEqual(result["random_read"]["count"], 8)
        self.assertEqual(result["fsync"]["count"], 3)
        self.assertTrue(result["cleanup_ok"])
        self.assertEqual(list(self.dir.iterdir()), [])

    @unittest.skipUnless(os.name == "nt", "unbuffered reads are implemented for Windows")
    def test_windows_reads_bypass_os_cache(self):
        """On a local NTFS temp folder the reads use FILE_FLAG_NO_BUFFERING."""
        result = storage.measure(self.dir, **TINY)
        self.assertEqual(result["seq_read"]["read_mode"], storage.READ_UNBUFFERED)
        self.assertFalse(result["random_read"]["possibly_cached"])

    def test_buffered_fallback_is_labeled_possibly_cached(self):
        """When the unbuffered reader is unavailable the number is flagged."""
        with mock.patch.object(storage, "_kernel32", return_value=None):
            result = storage.measure(self.dir, **TINY)
        self.assertTrue(result["seq_read"]["possibly_cached"])
        self.assertTrue(result["random_read"]["possibly_cached"])

    def test_os_error_is_recorded_and_probe_removed(self):
        """A failing phase is reported, and cleanup still happens."""
        with mock.patch.object(storage, "_seq_read", side_effect=OSError("disk gone")):
            result = storage.measure(self.dir, **TINY)
        self.assertIn("disk gone", result["error"])
        self.assertTrue(result["cleanup_ok"])
        self.assertEqual(list(self.dir.iterdir()), [])

    def test_unexpected_error_still_removes_probe(self):
        """Even a non-I/O exception leaves no probe folder behind."""
        with mock.patch.object(storage, "_fsync_latency", side_effect=RuntimeError("boom")):
            with self.assertRaises(RuntimeError):
                storage.measure(self.dir, **TINY)
        self.assertEqual(list(self.dir.iterdir()), [])

    def test_size_is_capped(self):
        """An oversized request is clamped to MAX_SIZE_MIB before writing."""
        with mock.patch.object(storage, "_seq_write",
                               return_value={"bytes": 0}) as write, \
                mock.patch.object(storage, "_seq_read", return_value={}), \
                mock.patch.object(storage, "_random_read", return_value={}), \
                mock.patch.object(storage, "_fsync_latency", return_value={}):
            storage.measure(self.dir, size_mib=10 ** 6, max_seconds=1)
        self.assertEqual(write.call_args.args[1], storage.MAX_SIZE_MIB)


class RefusalTests(unittest.TestCase):
    """Folders that must never be written are refused before any file exists."""

    def setUp(self):
        """Fresh temporary folder per test."""
        self._tmp = tempfile.TemporaryDirectory(prefix="saropa_storage_test_")
        self.dir = Path(self._tmp.name)

    def tearDown(self):
        """Remove the temporary folder."""
        self._tmp.cleanup()

    def test_protected_project_refused_and_untouched(self):
        """A saropa_lints folder is refused and measure() creates nothing there."""
        lints = self.dir / "saropa_lints"
        lints.mkdir()
        self.assertIn("protected", storage.refusal_reason(lints))
        with self.assertRaises(PermissionError):
            storage.measure(lints, **TINY)
        self.assertEqual(list(lints.iterdir()), [])

    def test_other_git_project_refused(self):
        """A folder inside another git repository is refused."""
        project = self.dir / "other_project"
        (project / ".git").mkdir(parents=True)
        (project / "sub").mkdir()
        self.assertIn("another project", storage.refusal_reason(project / "sub"))

    def test_missing_folder_refused(self):
        """The profiler never creates the candidate folder itself."""
        self.assertIsNotNone(storage.refusal_reason(self.dir / "missing"))

    def test_plain_folder_and_this_repo_allowed(self):
        """A plain folder and this repo itself pass (check only, nothing written)."""
        self.assertIsNone(storage.refusal_reason(self.dir))
        self.assertIsNone(storage.refusal_reason(storage.target_paths.REPO_ROOT))

    def test_free_space_reason(self):
        """Too little room for the test file plus headroom is a skip reason."""
        info = storage.DriveInfo(root="X:\\", free_bytes=100 * 1024 * 1024)
        self.assertIn("not enough free space", storage.free_space_reason(info, 64))
        info.free_bytes = 10 * 1024 ** 3
        self.assertIsNone(storage.free_space_reason(info, 64))
        info.free_bytes = None
        self.assertIsNone(storage.free_space_reason(info, 64))


class RecommendTests(unittest.TestCase):
    """recommend(): pure logic on synthetic entries."""

    def test_cache_never_on_network(self):
        """The fastest folder is a share: cache goes to the local one anyway."""
        rec = storage.recommend([
            _entry("N:\\share", drive_type="network", fsync_ms=0.01, seq=5000),
            _entry("D:\\local", fsync_ms=5.0, seq=100),
        ])
        self.assertEqual(rec["cache"]["folder"], "D:\\local")
        self.assertTrue(any("network" in x["reason"] for x in rec["excluded"]["cache"]))

    def test_engines_prefer_local_over_faster_network(self):
        """Local drives rank ahead of a network share for model files."""
        rec = storage.recommend([
            _entry("N:\\share", drive_type="network", seq=5000),
            _entry("D:\\local", seq=100),
        ])
        self.assertEqual(rec["engines"]["folder"], "D:\\local")

    def test_engines_pick_fastest_sequential_read(self):
        """Among local drives the highest sequential read wins."""
        rec = storage.recommend([
            _entry("D:\\hdd", media="hdd", seq=150),
            _entry("C:\\ssd", seq=2500),
        ])
        self.assertEqual(rec["engines"]["folder"], "C:\\ssd")
        self.assertIn("2500", rec["engines"]["reason"])

    def test_cache_prefers_fixed_and_journaled(self):
        """Removable and exFAT rank below a slower fixed NTFS folder."""
        rec = storage.recommend([
            _entry("E:\\usb", drive_type="removable", fsync_ms=0.1),
            _entry("F:\\exfat", fs="exFAT", fsync_ms=0.2),
            _entry("D:\\ntfs", fsync_ms=3.0),
        ])
        self.assertEqual(rec["cache"]["folder"], "D:\\ntfs")

    def test_free_space_and_skips_exclude(self):
        """Too little room or a skipped folder leaves no recommendation."""
        rec = storage.recommend([
            _entry("D:\\small", free_gib=1.0),
            {"folder": "X:\\", "drive": {}, "skipped": "refused"},
        ], model_gib=10, cache_gib=2)
        self.assertIsNone(rec["engines"]["folder"])
        self.assertIsNone(rec["cache"]["folder"])
        self.assertEqual(len(rec["excluded"]["engines"]), 2)

    def test_possibly_cached_is_stated_in_reason(self):
        """A buffered read number is labeled in the recommendation text."""
        rec = storage.recommend([_entry("D:\\x", cached=True)])
        self.assertIn("possibly cached", rec["engines"]["reason"])


class MainTests(unittest.TestCase):
    """CLI behavior: --list and --dry-run write nothing; a run saves one report."""

    def setUp(self):
        """Temporary candidate and output folders; real drive listing is stubbed."""
        self._tmp = tempfile.TemporaryDirectory(prefix="saropa_storage_test_")
        self.dir = Path(self._tmp.name) / "candidate"
        self.dir.mkdir()
        self.out = Path(self._tmp.name) / "out" / "report.json"
        # list_drives queries every drive letter; tests stay on the temp folder.
        patcher = mock.patch.object(storage, "list_drives",
                                    return_value=[storage.DriveInfo(root="T:\\")])
        patcher.start()
        self.addCleanup(patcher.stop)
        # Fix: platform.platform() asks Windows Management Instrumentation for the version and,
        # when that query is slow or busy (many test files at once), falls back to running
        # "ver", which _hub_env blocks; two tests then failed depending on machine load. The
        # report's platform text is not under test, so it is a fixed string here.
        platform_patch = mock.patch.object(storage, "_platform_text", return_value="TestOS-1.0")
        platform_patch.start()
        self.addCleanup(platform_patch.stop)

    def tearDown(self):
        """Remove the temporary folders."""
        self._tmp.cleanup()

    def _run(self, *args):
        """Run main() quietly; returns its exit code."""
        with mock.patch("sys.stdout"), mock.patch("sys.stderr"):
            return storage.main(list(args))

    def test_list_writes_nothing(self):
        """--list never measures or saves."""
        with mock.patch.object(storage, "measure") as m, \
                mock.patch.object(storage, "save_report") as s:
            self.assertEqual(self._run("--list", str(self.dir)), 0)
        m.assert_not_called()
        s.assert_not_called()
        self.assertEqual(list(self.dir.iterdir()), [])

    def test_dry_run_writes_nothing(self):
        """--dry-run checks the folder but creates no file and no report."""
        with mock.patch.object(storage, "save_report") as s:
            self.assertEqual(self._run("--dry-run", "--out", str(self.out), str(self.dir)), 0)
        s.assert_not_called()
        self.assertEqual(list(self.dir.iterdir()), [])
        self.assertFalse(self.out.parent.exists())

    def test_full_run_saves_report_and_leaves_folder_empty(self):
        """A tiny real run writes one JSON report and no leftovers in the candidate."""
        code = self._run("--size-mib", "1", "--random-reads", "4", "--fsync-writes", "2",
                         "--max-seconds", "10", "--model-gib", "0", "--cache-gib", "0",
                         "--out", str(self.out), str(self.dir))
        self.assertEqual(code, 0)
        self.assertEqual(list(self.dir.iterdir()), [])
        report = json.loads(self.out.read_text(encoding="utf-8"))
        self.assertEqual(report["recommendation"]["cache"]["folder"], str(self.dir.resolve()))
        self.assertEqual(report["recommendation"]["engines"]["folder"], str(self.dir.resolve()))
        self.assertTrue(report["candidates"][0]["measure"]["cleanup_ok"])
        # The real writer's output must match the documented schema (task 1).
        self.assertEqual(storage.validate_report(report), [])

    def test_refused_folder_skipped_in_run(self):
        """A protected candidate is listed as skipped and never written."""
        lints = Path(self._tmp.name) / "saropa_lints"
        lints.mkdir()
        self.assertEqual(self._run("--out", str(self.out), str(lints)), 0)
        self.assertEqual(list(lints.iterdir()), [])
        report = json.loads(self.out.read_text(encoding="utf-8"))
        self.assertIn("protected", report["candidates"][0]["skipped"])
        self.assertEqual(storage.validate_report(report), [])

    def test_no_folders_lists_and_exits_2(self):
        """No candidates: drive list plus a hint, nothing saved."""
        with mock.patch.object(storage, "save_report") as s:
            self.assertEqual(self._run(), 2)
        s.assert_not_called()


# Invented report (no owner values): one measured SSD folder, one HDD folder
# whose measurement failed after the write phase, one skipped share.
FIXTURE = _hub_env.fixture_dir("pcprofile") / "storage_report_v1.json"


class ReportSchemaTests(unittest.TestCase):
    """validate_report(): the version-1 layout documented in the WS18 plan (task 1)."""

    def setUp(self):
        """Load a fresh copy of the fixture report for each test to mutate."""
        self.report = json.loads(FIXTURE.read_text(encoding="utf-8"))

    def test_fixture_report_is_valid(self):
        """The fixture covers measured, failed-measure and skipped candidates."""
        self.assertEqual(storage.validate_report(self.report), [])
        kinds = [("skipped" in c, "error" in c.get("measure", {})) for c in self.report["candidates"]]
        self.assertEqual(kinds, [(False, False), (False, True), (True, False)])

    def test_fixture_recommendation_matches_recommend(self):
        """recommend() on the fixture candidates picks the folders the fixture records."""
        rec = storage.recommend(self.report["candidates"], 10.0, 2.0)
        self.assertEqual(rec["engines"]["folder"], self.report["recommendation"]["engines"]["folder"])
        self.assertEqual(rec["cache"]["folder"], self.report["recommendation"]["cache"]["folder"])
        self.assertEqual(rec["excluded"], self.report["recommendation"]["excluded"])

    def test_unknown_version_stops(self):
        """Another version is reported once, without misreading its fields."""
        self.report["version"] = 2
        del self.report["settings"]["size_mib"]
        self.assertEqual(storage.validate_report(self.report),
                         ["report.version: expected 1, got 2"])

    def test_missing_top_level_field(self):
        """A missing required section is named."""
        del self.report["recommendation"]
        self.assertIn("report.recommendation: missing", storage.validate_report(self.report))

    def test_not_an_object(self):
        """A JSON list or string is not a report."""
        self.assertEqual(storage.validate_report([]), ["report: expected an object"])

    def test_bool_is_not_a_count(self):
        """JSON true never passes as an integer field."""
        self.report["settings"]["size_mib"] = True
        errors = storage.validate_report(self.report)
        self.assertEqual(errors, ["report.settings.size_mib: expected int, got bool"])

    def test_unknown_drive_label(self):
        """drive_type and media are closed sets."""
        self.report["drives"][0]["drive_type"] = "floppy"
        self.report["candidates"][0]["drive"]["media"] = "tape"
        errors = storage.validate_report(self.report)
        self.assertIn("report.drives[0].drive_type: unknown value 'floppy'", errors)
        self.assertIn("report.candidates[0].drive.media: unknown value 'tape'", errors)

    def test_candidate_needs_exactly_one_outcome(self):
        """Both skipped and measure, or neither, is invalid."""
        report = copy.deepcopy(self.report)
        report["candidates"][2]["measure"] = report["candidates"][0]["measure"]
        del self.report["candidates"][0]["measure"]
        for bad in (report, self.report):
            self.assertTrue(any("needs exactly one of skipped or measure" in e
                                for e in storage.validate_report(bad)))

    def test_phase_missing_without_error(self):
        """Without an error every phase must be present; with one, later phases may be absent."""
        del self.report["candidates"][0]["measure"]["fsync"]
        self.assertIn("report.candidates[0].measure.fsync: missing",
                      storage.validate_report(self.report))

    def test_unknown_read_mode(self):
        """read_mode is one of unbuffered, fadvise, buffered."""
        self.report["candidates"][0]["measure"]["seq_read"]["read_mode"] = "magic"
        self.assertIn("report.candidates[0].measure.seq_read.read_mode: unknown value 'magic'",
                      storage.validate_report(self.report))

    def test_extra_fields_allowed(self):
        """An added field does not invalidate a version-1 report (additions only)."""
        self.report["drives"][0]["serial_hint"] = "x"
        self.report["new_section"] = {}
        self.assertEqual(storage.validate_report(self.report), [])

    def test_null_pick_allowed_but_reason_required(self):
        """A role with no qualifying folder has folder null and still a reason."""
        self.report["recommendation"]["cache"] = {"folder": None}
        self.assertEqual(storage.validate_report(self.report),
                         ["report.recommendation.cache.reason: missing"])


class DetectionTests(unittest.TestCase):
    """drive_info(): read-only detection returns known labels for a temp folder."""

    def test_temp_folder_detection_labels(self):
        """Every field is a known value or 'unknown', and free space is read."""
        with tempfile.TemporaryDirectory(prefix="saropa_storage_test_") as tmp:
            info = storage.drive_info(tmp)
        self.assertIn(info.drive_type, {"fixed", "removable", "network", "cdrom",
                                        "ramdisk", "unknown"})
        self.assertIn(info.media, {"ssd", "hdd", "unknown"})
        self.assertIsNotNone(info.free_bytes)


if __name__ == "__main__":
    unittest.main()
