"""The tool's own issue database per project (``hub.issues``; contract ``issues.v1``).

Why these tests: the owner's requirement is that the same issue is never
raised as new twice. They prove that a repeat sighting updates the one row
(same number, no duplicate); that only a complete run of the issue's own
source closes it; that a source that did not run leaves it alone; that a
closed issue comes back under its old number with a history row; that
numbers are never reused; that a damaged database is an error and never an
empty list; that manual issues close only on a changed value or an explicit
"mark fixed", and that an automatic one cannot be closed by hand; that only
project-relative paths are stored; and that the project check updates the
issues itself, while a broken database never fails the check. For ignore:
an ignored issue is still updated by checks but keeps its status and never
counts as open, closes by the normal rule with its reason in history, and
is restored by unignore; a layout-1 database is migrated with no row lost.

Synthetic data only; the tool data folder and every project are temp folders.
"""
from __future__ import annotations

import sys
from pathlib import Path

# Cache isolation first (repo rule), then the hub test environment.
_SHARED = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(_SHARED / "i18n" / "tests"))
import _isolation  # noqa: E402,F401
import _hub_env  # noqa: E402,F401  (after _isolation)

import contextlib  # noqa: E402
import hashlib  # noqa: E402
import io  # noqa: E402
import json  # noqa: E402
import os  # noqa: E402
import sqlite3  # noqa: E402
import tempfile  # noqa: E402
import unittest  # noqa: E402
from unittest import mock  # noqa: E402

from hub import cli  # noqa: E402
from hub.issues import signatures, store, sync  # noqa: E402

T1, T2, T3, T4 = ("2026-12-01T10:00:00Z", "2026-12-01T11:00:00Z", "2026-12-01T12:00:00Z",
                  "2026-12-01T13:00:00Z")


def problem(kind: str, locale: str, key: str, severity: str = "broken", known: bool = False,
            resource: str | None = None) -> dict:
    """One synthetic ``problems[]`` row (only the fields the sync reads)."""
    return {"kind": kind, "locale": locale, "resource": resource or f"lib/l10n/app_{locale}.arb", "key": key,
            "severity": severity, "known": known, "line": 2}


def check_doc(folder: Path, *, problems=(), truncated=False, notes=(), unused=(), extra=(), extra_count=None,
              saved_found=0, state="ok") -> dict:
    """A synthetic ``project-check.v1`` document with every source the sync reads."""
    extra = list(extra)
    return {"schema": "project-check.v1", "state": state, "project": {"folder": str(folder)},
            "problems": list(problems), "problems_truncated": truncated, "settings_notes": list(notes),
            "totals": {"unused": sum(1 for u in unused if not u.get("dynamic")), "unused_pending": False},
            "unused": list(unused),
            "extra_keys": {"count": len(extra) if extra_count is None else extra_count, "items": extra},
            "saved_translations": {"checked": 10, "found": saved_found}}


class _Base(unittest.TestCase):
    """A temp tool data folder (also the settings-dir variable) and a temp project folder."""

    def setUp(self):
        """Empty folders; the settings variable points at the temp tool folder for the whole test."""
        self._tmp = tempfile.TemporaryDirectory(prefix="saropa_issues_test_")
        base = Path(self._tmp.name)
        self.hub = base / "hub"
        self.hub.mkdir()
        self.project = base / "my_app"
        self.project.mkdir()
        patcher = mock.patch.dict(os.environ, {"SAROPA_TRANSLATE_SETTINGS_DIR": str(self.hub)})
        patcher.start()
        self.addCleanup(patcher.stop)

    def tearDown(self):
        """Remove the temp folders."""
        self._tmp.cleanup()

    def sync(self, doc: dict, at: str, **kw) -> sync.Result:
        """One sync of *doc* into this test's database."""
        return sync.sync(self.hub, self.project, doc, at=at, **kw)

    def rows(self) -> list[dict]:
        """Every issue of the test project."""
        return sync.list_issues(self.hub, self.project)

    def cli(self, *argv: str) -> tuple[int, str, str]:
        """``(exit code, stdout, stderr)`` of one ``issues`` command line, in English."""
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            try:
                code = cli.main(["--ui-locale", "en", "--settings-dir", str(self.hub), "issues", *argv])
            except SystemExit as exc:  # argparse exits on usage errors
                code = int(exc.code or 0)
        return code, out.getvalue(), err.getvalue()


class SignatureTests(unittest.TestCase):
    """The identity recipe of the contract."""

    def test_recipe(self):
        """16 hex of SHA-256 over the five parts joined with U+001F; empty parts stay empty."""
        expected = hashlib.sha256("texts\x1fgarbage\x1fde\x1f\x1f".encode()).hexdigest()[:16]
        self.assertEqual(signatures.signature("texts", "garbage", "de"), expected)
        self.assertNotEqual(signatures.signature("texts", "garbage", "de"),
                            signatures.signature("texts", "garbage", "fr"))


class LifecycleTests(_Base):
    """Open, repeat, close, reopen, and the "did not run" rule."""

    def test_repeat_is_one_issue_with_one_number(self):
        """Seen twice: one row, number 1, count and samples refreshed, no new history row."""
        first = self.sync(check_doc(self.project, problems=[problem("garbage", "de", "a")]), T1)
        self.assertEqual(first.opened, [1])
        second = self.sync(check_doc(self.project, problems=[problem("garbage", "de", "a"),
                                                             problem("garbage", "de", "b")]), T2)
        self.assertEqual((second.opened, second.updated), ([], [1]))
        (row,) = self.rows()
        self.assertEqual((row["number"], row["count"], row["last_seen_at"], row["opened_at"]), (1, 2, T2, T1))
        self.assertEqual([s["key"] for s in row["samples"]], ["a", "b"])
        _issue, events = sync.issue_events(self.hub, self.project, 1)
        self.assertEqual([e["action"] for e in events], ["opened"])

    def test_one_issue_per_kind_and_language(self):
        """Texts group by (kind, language); known (accepted) rows raise nothing."""
        self.sync(check_doc(self.project, problems=[problem("garbage", "de", "a"), problem("garbage", "fr", "a"),
                                                    problem("missing", "de", "b", "missing"),
                                                    problem("english_left", "de", "c", known=True)]), T1)
        got = {(r["rule"], r["locale"], r["severity"]) for r in self.rows()}
        self.assertEqual(got, {("garbage", "de", "broken"), ("garbage", "fr", "broken"),
                               ("missing", "de", "warning")})

    def test_close_on_pass_then_reopen_with_same_number(self):
        """Absent from a complete run: closed (check_passed); back again: reopened as #1 with an event."""
        self.sync(check_doc(self.project, problems=[problem("garbage", "de", "a")]), T1)
        closed = self.sync(check_doc(self.project), T2)
        self.assertEqual(closed.closed, [1])
        row = self.rows()[0]
        self.assertEqual((row["status"], row["close_reason"], row["closed_by"], row["closed_at"]),
                         ("closed", "check_passed", "tool", T2))
        back = self.sync(check_doc(self.project, problems=[problem("garbage", "de", "a")]), T3)
        self.assertEqual((back.reopened, back.opened), ([1], []))
        row = self.rows()[0]
        self.assertEqual((row["number"], row["status"], row["closed_at"]), (1, "reopened", None))
        _issue, events = sync.issue_events(self.hub, self.project, 1)
        self.assertEqual([(e["action"], e["reason"]) for e in events],
                         [("opened", None), ("closed", "check_passed"), ("reopened", "check_fired")])
        # A reopened issue that passes again closes again.
        self.assertEqual(self.sync(check_doc(self.project), T4).closed, [1])

    def test_numbers_are_never_reused(self):
        """A closed #1 keeps its number; the next new issue is #2."""
        self.sync(check_doc(self.project, problems=[problem("garbage", "de", "a")]), T1)
        self.sync(check_doc(self.project), T2)
        later = self.sync(check_doc(self.project, problems=[problem("script_wrong", "de", "a")]), T3)
        self.assertEqual(later.opened, [2])

    def test_source_that_did_not_run_leaves_issues_alone(self):
        """A failed check runs no source: open issues stay open, last_checked_at stays old."""
        self.sync(check_doc(self.project, problems=[problem("garbage", "de", "a")]), T1)
        result = self.sync(check_doc(self.project, state="failed"), T2)
        self.assertEqual((result.closed, result.sources_ran), ([], []))
        row = self.rows()[0]
        self.assertEqual((row["status"], row["last_checked_at"]), ("open", T1))

    def test_cut_problem_list_closes_nothing(self):
        """problems_truncated: absence proves nothing, so the texts issue stays open."""
        self.sync(check_doc(self.project, problems=[problem("garbage", "de", "a")]), T1)
        result = self.sync(check_doc(self.project, truncated=True), T2)
        self.assertEqual(result.closed, [])
        self.assertEqual(self.rows()[0]["status"], "open")

    def test_uncut_rows_from_the_check_win_over_the_cut_list(self):
        """The check passes its full rows: a cut document still closes what is really gone."""
        self.sync(check_doc(self.project, problems=[problem("garbage", "de", "a")]), T1)
        result = self.sync(check_doc(self.project, truncated=True), T2, rows=[])
        self.assertEqual(result.closed, [1])

    def test_samples_are_capped(self):
        """At most 20 samples, but the count is exact."""
        rows = [problem("garbage", "de", f"k{i:02}") for i in range(30)]
        self.sync(check_doc(self.project, problems=rows), T1)
        row = self.rows()[0]
        self.assertEqual((row["count"], len(row["samples"])), (30, 20))


class ManifestSampleTests(_Base):
    """The left-out manifest files are the fix's work list, so none is cut from the issue."""

    def test_every_left_out_manifest_is_kept(self):
        """More files than the sample limit: the manifest rule keeps all, another rule is cut."""
        count = sync.SAMPLE_LIMIT + 5
        notes = [{"rule_id": rule, "severity": "high", "evidence": f"p{n}/package.nls.json"}
                 for rule in ("settings.manifest_not_listed", "engine.num_ctx_missing") for n in range(count)]
        sync.sync(self.hub, self.project, check_doc(self.project, notes=notes), at=T1)
        kept = {r["rule"]: len(r["samples"]) for r in sync.list_issues(self.hub, self.project)}
        self.assertEqual((kept["settings.manifest_not_listed"], kept["engine.num_ctx_missing"]),
                         (count, sync.SAMPLE_LIMIT))


class OtherSourceTests(_Base):
    """settings, unused, extra and saved."""

    def test_settings_only_close_when_the_settings_check_ran(self):
        """Without --doctor (empty notes) nothing closes; with it, an absent rule closes."""
        note = {"rule_id": "C8.1", "severity": "high", "detail": "x", "evidence": "pubspec.yaml"}
        self.sync(check_doc(self.project, notes=[note]), T1, doctor=True)
        self.assertEqual(self.sync(check_doc(self.project), T2, doctor=False).closed, [])
        # Read from a file (doctor unknown): an empty list proves nothing either.
        self.assertEqual(self.sync(check_doc(self.project), T2).closed, [])
        self.assertEqual(self.sync(check_doc(self.project), T3, doctor=True).closed, [1])

    def test_crashed_rule_is_kept(self):
        """settings.check_failed naming a rule keeps that rule's issue open."""
        note = {"rule_id": "C8.1", "severity": "high", "detail": "x", "evidence": "pubspec.yaml"}
        crash = {"rule_id": "settings.check_failed", "severity": "high", "detail": "boom", "evidence": "C8.1"}
        self.sync(check_doc(self.project, notes=[note]), T1, doctor=True)
        self.assertEqual(self.sync(check_doc(self.project, notes=[crash]), T2, doctor=True).closed, [])
        # The crash note is not an issue of its own.
        self.assertEqual(len(self.rows()), 1)

    def test_evidence_is_project_relative(self):
        """An absolute path inside the project becomes relative; one outside it is dropped."""
        inside = str(self.project / "lib" / "x.dart")
        outside = str(Path(self._tmp.name) / "elsewhere" / "y.dart")
        notes = [{"rule_id": "C8.2", "severity": "low", "detail": "d", "evidence": inside},
                 {"rule_id": "C8.2", "severity": "low", "detail": "d", "evidence": outside}]
        self.sync(check_doc(self.project, notes=notes), T1, doctor=True)
        row = self.rows()[0]
        self.assertEqual(row["samples"], [{"evidence": "lib/x.dart"}, {"evidence": ""}])
        self.assertEqual(row["severity"], "warning")
        self.assertNotIn(self._tmp.name, json.dumps(row))

    def test_unused_extra_and_saved(self):
        """One issue per English file, per language and per project; dynamic texts raise nothing."""
        unused = [{"key": "old", "resource": "lib/l10n/app_en.arb", "dynamic": False, "file": "lib/l10n/app_en.arb",
                   "line": 4},
                  {"key": "maybe", "resource": "lib/l10n/app_en.arb", "dynamic": True}]
        extra = [{"resource": "lib/l10n/app_de.arb", "locale": "de", "key": "stray", "file": "x", "line": 1}]
        self.sync(check_doc(self.project, unused=unused, extra=extra, saved_found=3), T1)
        got = {(r["source"], r["count"]) for r in self.rows()}
        self.assertEqual(got, {("unused", 1), ("extra", 1), ("saved", 3)})
        # A cut extra-key list proves nothing; the other two close.
        result = self.sync(check_doc(self.project, extra_count=5), T2)
        self.assertEqual(sorted(r["source"] for r in self.rows() if r["status"] == "closed"), ["saved", "unused"])
        self.assertEqual(len(result.closed), 2)


class StoreTests(_Base):
    """The database file itself."""

    def test_damaged_file_is_an_error_not_an_empty_list(self):
        """A file that is not SQLite raises; the CLI says so and exits 1."""
        path = store.db_path(self.hub)
        path.parent.mkdir(parents=True)
        path.write_bytes(b"this is not a database at all, just text" * 4)
        with self.assertRaises(store.IssuesStoreError):
            sync.list_issues(self.hub, self.project)
        code, out, _err = self.cli("list", str(self.project), "--json")
        doc = json.loads(out)
        self.assertEqual((code, doc["error"]["reason_key"], doc["issues"]), (1, "issues.error.store", []))

    def test_foreign_and_newer_layouts_are_refused(self):
        """Tables without schema_version, or another version, are refused."""
        path = store.db_path(self.hub)
        path.parent.mkdir(parents=True)
        conn = sqlite3.connect(path)
        conn.execute("CREATE TABLE other (x)")
        conn.commit()
        conn.close()
        with self.assertRaises(store.IssuesStoreError):
            sync.list_issues(self.hub, self.project)
        path.unlink()
        self.sync(check_doc(self.project), T1)
        conn = sqlite3.connect(path)
        conn.execute("UPDATE schema_version SET version = 99")
        conn.commit()
        conn.close()
        with self.assertRaises(store.IssuesStoreError):
            sync.list_issues(self.hub, self.project)

    def test_reading_creates_nothing(self):
        """list on a fresh tool folder: empty, and no database file is made."""
        self.assertEqual(self.rows(), [])
        self.assertFalse(store.db_path(self.hub).parent.exists())

    def test_two_first_writers_do_not_fail(self):
        """A second writer that saw "no tables" but lost the race to lay them out is not an error.

        The proxy lays the tables out through another connection just before the connection under
        test takes its write lock, exactly what a check and a CLI action do when they open a brand
        new database together.
        """
        path = store.db_path(self.hub)
        path.parent.mkdir(parents=True)
        other = sqlite3.connect(path, isolation_level=None)
        mine = sqlite3.connect(path, isolation_level=None)

        class Racing:
            """Runs the other writer's setup once, right before the first BEGIN IMMEDIATE."""

            def __init__(self):
                self.raced = False

            def execute(self, sql, *args):
                if sql == "BEGIN IMMEDIATE" and not self.raced:
                    self.raced = True
                    other.execute("BEGIN IMMEDIATE")
                    for statement in store._SCHEMA:
                        other.execute(statement)
                    other.execute("INSERT INTO schema_version (version) VALUES (?)", (store.SCHEMA_VERSION,))
                    other.execute("COMMIT")
                return mine.execute(sql, *args)

        proxy = Racing()
        self.assertTrue(store._check_layout(proxy, create=True))
        self.assertTrue(proxy.raced)
        other.close()
        mine.close()

    def test_failed_sync_changes_nothing(self):
        """An error inside a sync rolls the whole transaction back: no half-applied change."""
        self.sync(check_doc(self.project, problems=[problem("garbage", "de", "a")]), T1)
        before = self.rows()
        with mock.patch.object(store.Store, "add_event", side_effect=store.IssuesStoreError("boom")):
            with self.assertRaises(store.IssuesStoreError):
                self.sync(check_doc(self.project, problems=[problem("garbage", "fr", "b")]), T2)
        self.assertEqual(self.rows(), before)

    def test_projects_are_apart(self):
        """Each project folder has its own numbers."""
        other = Path(self._tmp.name) / "other"
        other.mkdir()
        self.sync(check_doc(self.project, problems=[problem("garbage", "de", "a")]), T1)
        result = sync.sync(self.hub, other, check_doc(other, problems=[problem("garbage", "de", "a")]), at=T1)
        self.assertEqual(result.opened, [1])
        self.assertEqual(len(self.rows()), 1)


class ManualTests(_Base):
    """Hand-added issues."""

    def add(self, *extra: str) -> tuple[int, dict]:
        """``issues add`` for German ``bye`` through the CLI; returns (exit, document)."""
        code, out, err = self.cli("add", str(self.project), "--resource", "lib/l10n/app_de.arb", "--key", "bye",
                                  "--locale", "de", "--title", "Wrong tone", "--json", *extra)
        self.assertTrue(out, err)
        return code, json.loads(out)

    def test_add_twice_is_one_issue(self):
        """The same text added again returns the open issue; no second number."""
        code, doc = self.add()
        self.assertEqual((code, doc["schema"], doc["changes"]["opened"]), (0, "issues-change.v1", [1]))
        self.assertEqual((doc["issue"]["origin"], doc["issue"]["title"]), ("manual", "Wrong tone"))
        _code, again = self.add()
        self.assertEqual((again["changes"]["opened"], again["issue"]["number"]), ([], 1))

    def test_mark_fixed_records_who_and_auto_is_refused(self):
        """close works on a manual issue with --by; an automatic issue is refused with a reason_key."""
        self.add()
        code, out, _err = self.cli("close", str(self.project), "1", "--by", "reviewer", "--json")
        doc = json.loads(out)
        self.assertEqual((code, doc["issue"]["status"], doc["issue"]["closed_by"], doc["issue"]["close_reason"]),
                         (0, "closed", "reviewer", "marked_fixed"))
        code, out, _err = self.cli("close", str(self.project), "1", "--json")
        self.assertEqual((code, json.loads(out)["reason_key"]), (1, "issues.refuse.already_closed"))
        self.sync(check_doc(self.project, problems=[problem("garbage", "de", "a")]), T1)
        code, out, _err = self.cli("close", str(self.project), "2", "--json")
        doc = json.loads(out)
        self.assertEqual((code, doc["ok"], doc["reason_key"]), (1, False, "issues.refuse.auto_close"))
        self.assertEqual(doc["reason"], "This issue closes by itself when the check that found it passes.")
        code, out, _err = self.cli("close", str(self.project), "9", "--json")
        self.assertEqual(json.loads(out)["reason_key"], "issues.refuse.not_found")

    def test_value_change_closes_and_a_firing_check_reopens(self):
        """Changed value and no check on it: closed (value_changed); a check firing later reopens it."""
        sync.add_manual(self.hub, self.project, resource="lib/l10n/app_de.arb", key="bye", locale="de",
                        title="t", at=T1, actor="user", value="Tschuess")
        # A check fires on the text: stays open whatever the value.
        firing = [problem("garbage", "de", "bye")]
        self.sync(check_doc(self.project, problems=firing), T2, values_fn=lambda w: {t: "neu" for t in w})
        manual = [r for r in self.rows() if r["origin"] == "manual"][0]
        self.assertEqual(manual["status"], "open")
        # Same value, nothing fires: stays open.
        self.sync(check_doc(self.project), T2, values_fn=lambda w: {t: "Tschuess" for t in w})
        self.assertEqual(self.rows()[0]["status"], "open")
        # Value could not be read: unknown, stays open.
        self.sync(check_doc(self.project), T2, values_fn=lambda w: {})
        self.assertEqual(self.rows()[0]["status"], "open")
        result = self.sync(check_doc(self.project), T3, values_fn=lambda w: {t: "Auf Wiedersehen" for t in w})
        manual = self.rows()[0]
        self.assertEqual((result.closed, manual["close_reason"], manual["closed_by"]),
                         ([1], "value_changed", "tool"))
        result = self.sync(check_doc(self.project, problems=firing), T4)
        manual = [r for r in self.rows() if r["origin"] == "manual"][0]
        self.assertEqual((manual["number"], manual["status"]), (1, "reopened"))
        self.assertIn(1, result.reopened)

    def test_note_and_relative_paths_only(self):
        """note is kept with a history row; an absolute or escaping file is a usage error."""
        self.add()
        code, out, _err = self.cli("note", str(self.project), "1", "--text", "Asked a reviewer", "--json")
        self.assertEqual((code, json.loads(out)["issue"]["note"]), (0, "Asked a reviewer"))
        _row, events = sync.issue_events(self.hub, self.project, 1)
        self.assertEqual(events[-1]["detail"], {"note": "Asked a reviewer"})
        for bad in (str(self.project / "lib" / "app_de.arb"), "../other/app_de.arb"):
            code, out, err = self.cli("add", str(self.project), "--resource", bad, "--key", "k", "--locale", "de",
                                      "--title", "x", "--json")
            self.assertEqual((code, out), (2, ""))
            self.assertIn("inside the project folder", err)


class CliTests(_Base):
    """``list`` and ``sync --check`` documents."""

    def test_sync_from_file_then_list(self):
        """sync --check prints issues-change.v1; list prints issues.v1 with a summary and null for n/a."""
        path = Path(self._tmp.name) / "check.json"
        path.write_text(json.dumps(check_doc(self.project, problems=[problem("garbage", "de", "a")])),
                        encoding="utf-8")
        code, out, err = self.cli("sync", str(self.project), "--check", str(path), "--json")
        self.assertEqual(code, 0, err)
        doc = json.loads(out)
        self.assertEqual((doc["action"], doc["changes"]["opened"], doc["ok"]), ("sync", [1], True))
        self.assertIn("texts", doc["sources_ran"])
        code, out, _err = self.cli("list", str(self.project), "--json")
        doc = json.loads(out)
        self.assertEqual((code, doc["schema"], doc["error"]), (0, "issues.v1", None))
        self.assertEqual((doc["summary"]["open"], doc["summary"]["broken"]), (1, 1))
        item = doc["issues"][0]
        self.assertEqual((item["title"], item["resource"], item["events"]),
                         ("Translation problem (garbage) in de", None, None))
        code, out, _err = self.cli("list", str(self.project), "--number", "1", "--json")
        self.assertEqual([e["action"] for e in json.loads(out)["issues"][0]["events"]], ["opened"])
        code, out, _err = self.cli("list", str(self.project), "--status", "closed", "--json")
        self.assertEqual(json.loads(out)["issues"], [])

    def test_bad_check_file(self):
        """A file that is not a project check: exit 1 with the reason key."""
        path = Path(self._tmp.name) / "bad.json"
        path.write_text("{}", encoding="utf-8")
        code, out, _err = self.cli("sync", str(self.project), "--check", str(path), "--json")
        self.assertEqual((code, json.loads(out)["reason_key"]), (1, "issues.error.check_file"))

    def test_unknown_project(self):
        """Neither a folder nor a registered name: exit 2, nothing on stdout."""
        code, out, _err = self.cli("list", str(self.project / "nope"), "--json")
        self.assertEqual((code, out), (2, ""))


class IgnoreTests(_Base):
    """Ignore and Stop Ignoring: a known, accepted issue stays known but stops counting as open."""

    def ignore(self, number: str, *extra: str) -> tuple[int, dict]:
        """``issues ignore`` through the CLI; returns (exit, document)."""
        code, out, err = self.cli("ignore", str(self.project), number, "--json", *extra)
        self.assertTrue(out, err)
        return code, json.loads(out)

    def test_ignore_records_reason_who_and_when_and_leaves_the_counts(self):
        """Ignored: status, reason, who and an ignored event; the summary no longer counts it as broken."""
        self.sync(check_doc(self.project, problems=[problem("garbage", "de", "a")]), T1)
        code, doc = self.ignore("1", "--reason", "Brand name, kept in English", "--by", "reviewer")
        issue = doc["issue"]
        self.assertEqual((code, doc["action"], doc["changes"]["updated"]), (0, "ignore", [1]))
        self.assertEqual((issue["status"], issue["ignore_reason"], issue["ignored_by"]),
                         ("ignored", "Brand name, kept in English", "reviewer"))
        self.assertTrue(issue["ignored_at"])
        _code, out, _err = self.cli("list", str(self.project), "--json")
        summary = json.loads(out)["summary"]
        self.assertEqual((summary["open"], summary["ignored"], summary["broken"], summary["warning"]), (0, 1, 0, 0))
        _code, out, _err = self.cli("list", str(self.project), "--status", "ignored", "--json")
        self.assertEqual([i["number"] for i in json.loads(out)["issues"]], [1])
        _row, events = sync.issue_events(self.hub, self.project, 1)
        self.assertEqual((events[-1]["action"], events[-1]["actor"], events[-1]["detail"]),
                         ("ignored", "reviewer", {"ignore_reason": "Brand name, kept in English"}))

    def test_redetected_while_ignored_updates_but_stays_ignored(self):
        """Seen again: count, samples and last-seen move on; status stays ignored; no new number or event."""
        self.sync(check_doc(self.project, problems=[problem("garbage", "de", "a")]), T1)
        sync.ignore_issue(self.hub, self.project, 1, reason="known", at=T2, actor="user")
        again = self.sync(check_doc(self.project, problems=[problem("garbage", "de", "a"),
                                                            problem("garbage", "de", "b")]), T3)
        self.assertEqual((again.opened, again.reopened, again.updated), ([], [], [1]))
        (row,) = self.rows()
        self.assertEqual((row["status"], row["count"], row["last_seen_at"], row["ignore_reason"]),
                         ("ignored", 2, T3, "known"))
        _row, events = sync.issue_events(self.hub, self.project, 1)
        self.assertEqual([e["action"] for e in events], ["opened", "ignored"])

    def test_gone_while_ignored_closes_with_the_reason_in_history(self):
        """Absent from a complete run: closed by the normal rule, ignore fields cleared, reason in the event."""
        self.sync(check_doc(self.project, problems=[problem("garbage", "de", "a")]), T1)
        sync.ignore_issue(self.hub, self.project, 1, reason="known", at=T2, actor="user")
        # A run that did not cover the source changes nothing.
        self.assertEqual(self.sync(check_doc(self.project, state="failed"), T3).closed, [])
        self.assertEqual(self.rows()[0]["status"], "ignored")
        self.assertEqual(self.sync(check_doc(self.project), T3).closed, [1])
        row = self.rows()[0]
        self.assertEqual((row["status"], row["close_reason"], row["ignore_reason"], row["ignored_at"]),
                         ("closed", "check_passed", None, None))
        _row, events = sync.issue_events(self.hub, self.project, 1)
        self.assertEqual((events[-1]["action"], events[-1]["detail"]),
                         ("closed", {"ignore_reason": "known", "ignored_by": "user"}))

    def test_unignore_restores_open_or_back_again(self):
        """Stop Ignoring: open again (reopened when it had come back), fields cleared, an unignored event."""
        self.sync(check_doc(self.project, problems=[problem("garbage", "de", "a")]), T1)
        sync.ignore_issue(self.hub, self.project, 1, reason="known", at=T2, actor="user")
        code, out, _err = self.cli("unignore", str(self.project), "1", "--json")
        doc = json.loads(out)
        self.assertEqual((code, doc["issue"]["status"], doc["issue"]["ignore_reason"]), (0, "open", None))
        # Closed, back again, ignored, restored: "reopened" is kept.
        self.sync(check_doc(self.project), T2)
        self.sync(check_doc(self.project, problems=[problem("garbage", "de", "a")]), T3)
        sync.ignore_issue(self.hub, self.project, 1, reason="known", at=T3, actor="user")
        outcome = sync.unignore_issue(self.hub, self.project, 1, at=T4, actor="user")
        self.assertEqual(outcome.issue["status"], "reopened")
        _row, events = sync.issue_events(self.hub, self.project, 1)
        self.assertEqual(events[-1]["action"], "unignored")

    def test_refusals_and_usage(self):
        """Unknown, closed or already ignored: refused with a reason_key; no reason: usage error, nothing written."""
        code, doc = self.ignore("9", "--reason", "x")
        self.assertEqual((code, doc["reason_key"]), (1, "issues.refuse.not_found"))
        self.sync(check_doc(self.project, problems=[problem("garbage", "de", "a")]), T1)
        code, out, err = self.cli("ignore", str(self.project), "1", "--reason", "   ", "--json")
        self.assertEqual((code, out), (2, ""))
        self.assertIn("reason", err)
        self.assertEqual(self.rows()[0]["status"], "open")
        code, out, _err = self.cli("unignore", str(self.project), "1", "--json")
        self.assertEqual((code, json.loads(out)["reason_key"]), (1, "issues.refuse.not_ignored"))
        self.ignore("1", "--reason", "known")
        code, doc = self.ignore("1", "--reason", "again")
        self.assertEqual((code, doc["reason_key"], doc["issue"]["ignore_reason"]),
                         (1, "issues.refuse.already_ignored", "known"))
        self.sync(check_doc(self.project), T2)
        code, doc = self.ignore("1", "--reason", "x")
        self.assertEqual((code, doc["reason_key"]), (1, "issues.refuse.already_closed"))

    def test_manual_issue_stays_ignored_when_added_again(self):
        """add of an ignored hand-made issue's text returns it unchanged; Mark Fixed still works and ends the ignore."""
        sync.add_manual(self.hub, self.project, resource="lib/l10n/app_de.arb", key="bye", locale="de",
                        title="t", at=T1, actor="user", value="Tschuess")
        sync.ignore_issue(self.hub, self.project, 1, reason="fine", at=T2, actor="user")
        again = sync.add_manual(self.hub, self.project, resource="lib/l10n/app_de.arb", key="bye", locale="de",
                                title="t", at=T3, actor="user", value="Tschuess")
        self.assertEqual((again.issue["status"], again.changes.reopened), ("ignored", []))
        closed = sync.close_manual(self.hub, self.project, 1, at=T4, actor="user")
        self.assertEqual((closed.issue["status"], closed.issue["ignore_reason"]), ("closed", None))


class UndoTests(_Base):
    """``issues undo``: Mark Fixed and Ignore run on one click, and Undo takes back exactly that action (plan 9.8).

    Why: the confirm bars were removed on the grounds that these can be taken back. The database is shared by
    every project, so the history is the backup; these pin that an Undo restores the status it had and never
    writes over a later change.
    """

    def manual(self) -> None:
        """One hand-made issue (#1) about a German text."""
        sync.add_manual(self.hub, self.project, resource="lib/l10n/app_de.arb", key="bye", locale="de",
                        title="Too formal", at=T1, actor="user", value="Tschuess")

    def undo(self, number: str, event: int) -> tuple[int, dict]:
        """``issues undo`` through the CLI; returns (exit, document)."""
        code, out, err = self.cli("undo", str(self.project), number, "--event", str(event), "--json")
        self.assertTrue(out, err)
        return code, json.loads(out)

    def test_close_and_ignore_name_their_event(self):
        """The change document of Mark Fixed and Ignore names the event Undo takes back; a refusal names none."""
        self.manual()
        code, out, _err = self.cli("ignore", str(self.project), "1", "--reason", "known", "--json")
        self.assertEqual(code, 0)
        self.assertIsInstance(json.loads(out)["event_id"], int)
        code, out, _err = self.cli("close", str(self.project), "1", "--json")
        self.assertIsInstance(json.loads(out)["event_id"], int)
        code, out, _err = self.cli("close", str(self.project), "1", "--json")
        self.assertEqual((code, json.loads(out)["event_id"]), (1, None))

    def test_undo_mark_fixed_restores_open(self):
        """Undo of Mark Fixed: open again, closed fields cleared, a reopened event with reason undone."""
        self.manual()
        closed = sync.close_manual(self.hub, self.project, 1, at=T2, actor="user")
        code, doc = self.undo("1", closed.event_id)
        issue = doc["issue"]
        self.assertEqual((code, doc["ok"], issue["status"], issue["closed_at"], issue["close_reason"]),
                         (0, True, "open", None, None))
        _row, events = sync.issue_events(self.hub, self.project, 1)
        self.assertEqual((events[-1]["action"], events[-1]["reason"]), ("reopened", "undone"))
        # The undo's reopen does not make a later Stop Ignoring call it "back again".
        sync.ignore_issue(self.hub, self.project, 1, reason="known", at=T3, actor="user")
        self.assertEqual(sync.unignore_issue(self.hub, self.project, 1, at=T4, actor="user").issue["status"], "open")

    def test_undo_mark_fixed_of_an_ignored_issue_restores_the_ignore(self):
        """Marked fixed while ignored: Undo puts back the ignore with its reason, who and when."""
        self.manual()
        sync.ignore_issue(self.hub, self.project, 1, reason="fine", at=T2, actor="reviewer")
        closed = sync.close_manual(self.hub, self.project, 1, at=T3, actor="user")
        code, doc = self.undo("1", closed.event_id)
        issue = doc["issue"]
        self.assertEqual((code, issue["status"], issue["ignore_reason"], issue["ignored_by"], issue["ignored_at"]),
                         (0, "ignored", "fine", "reviewer", T2))

    def test_undo_ignore_restores_back_again(self):
        """Undo of an Ignore: the status before it (here back again), ignore fields cleared."""
        self.sync(check_doc(self.project, problems=[problem("garbage", "de", "a")]), T1)
        self.sync(check_doc(self.project), T2)
        self.sync(check_doc(self.project, problems=[problem("garbage", "de", "a")]), T3)
        ignored = sync.ignore_issue(self.hub, self.project, 1, reason="known", at=T3, actor="user")
        code, doc = self.undo("1", ignored.event_id)
        self.assertEqual((code, doc["issue"]["status"], doc["issue"]["ignore_reason"]), (0, "reopened", None))
        _row, events = sync.issue_events(self.hub, self.project, 1)
        self.assertEqual((events[-1]["action"], events[-1]["reason"]), ("unignored", "undone"))

    def test_undo_refuses_after_a_later_change_and_twice(self):
        """A check closed it after the Ignore, or the Undo was done: refused, nothing written."""
        self.sync(check_doc(self.project, problems=[problem("garbage", "de", "a")]), T1)
        ignored = sync.ignore_issue(self.hub, self.project, 1, reason="known", at=T2, actor="user")
        self.sync(check_doc(self.project), T3)
        code, doc = self.undo("1", ignored.event_id)
        self.assertEqual((code, doc["reason_key"], self.rows()[0]["status"]), (1, "issues.refuse.changed_since", "closed"))
        # A second Undo of the same Mark Fixed refuses: the first Undo's own event is now the newest.
        self.manual()
        closed = sync.close_manual(self.hub, self.project, 2, at=T3, actor="user")
        self.assertEqual(self.undo("2", closed.event_id)[0], 0)
        code, doc = self.undo("2", closed.event_id)
        self.assertEqual((code, doc["reason_key"]), (1, "issues.refuse.changed_since"))

    def test_a_note_after_the_action_does_not_block_undo(self):
        """A note changes no status, so Undo still takes back the Ignore before it."""
        self.manual()
        ignored = sync.ignore_issue(self.hub, self.project, 1, reason="known", at=T2, actor="user")
        sync.set_note(self.hub, self.project, 1, text="later note", at=T3, actor="user")
        self.assertEqual(self.undo("1", ignored.event_id)[1]["issue"]["status"], "open")

    def test_undo_keeps_the_trend_right(self):
        """An undone ignore counts as open again; an undone Mark Fixed reopen is no check's point."""
        self.sync(check_doc(self.project, problems=[problem("garbage", "de", "a")]), T1)
        ignored = sync.ignore_issue(self.hub, self.project, 1, reason="known", at="2026-12-01T10:10:00Z", actor="user")
        sync.undo_action(self.hub, self.project, 1, ignored.event_id, at="2026-12-01T10:20:00Z", actor="user")
        self.sync(check_doc(self.project, problems=[problem("garbage", "de", "a"), problem("garbage", "fr", "a")]), T2)
        points = sync.trend(self.hub, self.project, now=TrendTests.NOW)
        self.assertEqual(points[-1], {"checked_at": T2, "opened": 1, "fixed": 0, "open_total": 2})


class TrendTests(_Base):
    """The trend per check (issues.v1 ``trend``): read from the events, only what checks did counts.

    Why: the summary card draws it as "opened" against "fixed" per check, so
    a person's own action (add, mark fixed, ignore) must never show up as a
    check's work, and the open total must follow ignores between checks.
    """

    NOW = sync._dt.datetime(2026, 12, 1, 18, 0, tzinfo=sync._dt.timezone.utc)

    def trend(self, now=None) -> list[dict]:
        """The trend of the test project at a fixed time (never the wall clock)."""
        return sync.trend(self.hub, self.project, now=now or self.NOW)

    def test_empty_history_is_no_points(self):
        """No database, then a database with no events of this project: no point, no file created."""
        self.assertEqual(self.trend(), [])
        self.assertFalse(store.db_path(self.hub).exists())
        # Another project's history is not this one's.
        sync.sync(self.hub, Path(self._tmp.name), check_doc(self.project, problems=[problem("garbage", "de", "a")]),
                  at=T1)
        self.assertEqual(self.trend(), [])

    def test_opened_fixed_and_open_total_per_check(self):
        """One point per check that changed something; a quiet check is no point; reopen counts as opened."""
        self.sync(check_doc(self.project, problems=[problem("garbage", "de", "a"), problem("garbage", "fr", "a")]), T1)
        self.sync(check_doc(self.project, problems=[problem("garbage", "de", "a")]), T2)
        # Nothing changed: the check writes no event, so it is not a point.
        self.sync(check_doc(self.project, problems=[problem("garbage", "de", "a")]), T3)
        self.sync(check_doc(self.project, problems=[problem("garbage", "de", "a"), problem("garbage", "fr", "a")]), T4)
        self.assertEqual(self.trend(), [
            {"checked_at": T1, "opened": 2, "fixed": 0, "open_total": 2},
            {"checked_at": T2, "opened": 0, "fixed": 1, "open_total": 1},
            {"checked_at": T4, "opened": 1, "fixed": 0, "open_total": 2},
        ])

    def test_person_actions_make_no_point_but_move_the_total(self):
        """add, ignore, unignore and mark fixed are no points; an ignore lowers the next check's open total."""
        self.sync(check_doc(self.project, problems=[problem("garbage", "de", "a"), problem("garbage", "fr", "a")]), T1)
        sync.add_manual(self.hub, self.project, resource="lib/l10n/app_de.arb", key="bye", locale="de",
                        title="Too formal", at="2026-12-01T10:10:00Z", actor="user", value="Tschuess")
        sync.ignore_issue(self.hub, self.project, 1, reason="known", at="2026-12-01T10:20:00Z", actor="user")
        sync.close_manual(self.hub, self.project, 3, at="2026-12-01T10:30:00Z", actor="tool")
        # The French issue goes away in this check; the ignored German one is still there.
        self.sync(check_doc(self.project, problems=[problem("garbage", "de", "a")]), T2)
        sync.unignore_issue(self.hub, self.project, 1, at="2026-12-01T11:10:00Z", actor="user")
        # The German issue goes away too: it was active again, so the total drops to 0.
        self.sync(check_doc(self.project), T3)
        self.assertEqual(self.trend(), [
            {"checked_at": T1, "opened": 2, "fixed": 0, "open_total": 2},
            {"checked_at": T2, "opened": 0, "fixed": 1, "open_total": 0},
            {"checked_at": T3, "opened": 0, "fixed": 1, "open_total": 0},
        ])

    def test_ignored_issue_closed_by_a_check_counts_as_fixed(self):
        """An ignored issue that a check closes is the tool's fix; its open total never counted it."""
        self.sync(check_doc(self.project, problems=[problem("garbage", "de", "a")]), T1)
        sync.ignore_issue(self.hub, self.project, 1, reason="known", at="2026-12-01T10:30:00Z", actor="user")
        self.sync(check_doc(self.project), T2)
        self.assertEqual(self.trend()[-1], {"checked_at": T2, "opened": 0, "fixed": 1, "open_total": 0})

    def test_window_is_fourteen_checks_and_thirty_days(self):
        """The newest 14 points at most, none older than 30 days, whichever leaves fewer."""
        start = sync._dt.datetime(2026, 10, 1, 9, 0, tzinfo=sync._dt.timezone.utc)
        for day in range(40):
            # Alternate: the issue appears on even days and is gone on odd ones, so every check changes something.
            problems = [problem("garbage", "de", "a")] if day % 2 == 0 else []
            stamp = (start + sync._dt.timedelta(days=day)).strftime("%Y-%m-%dT%H:%M:%SZ")
            self.sync(check_doc(self.project, problems=problems), stamp)
        # The day after the last check: 30 points are inside 30 days, so the 14-check limit is the one that cuts.
        points = self.trend(now=sync._dt.datetime(2026, 11, 10, 9, 0, tzinfo=sync._dt.timezone.utc))
        self.assertEqual(len(points), 14)
        self.assertEqual(points[-1]["checked_at"], "2026-11-09T09:00:00Z")
        # Six weeks later only 30 days count: no point is that recent.
        self.assertEqual(self.trend(now=self.NOW + sync._dt.timedelta(days=60)), [])
        # 30 days after the 7th of November: only the last three checks (7th, 8th, 9th) are inside.
        later = sync._dt.datetime(2026, 12, 7, 9, 0, tzinfo=sync._dt.timezone.utc)
        self.assertEqual([p["checked_at"][:10] for p in self.trend(now=later)],
                         ["2026-11-07", "2026-11-08", "2026-11-09"])

    def test_cli_list_carries_the_trend(self):
        """``list --json`` has ``trend`` (also with --status); the text form prints one trend line."""
        code, out, _err = self.cli("list", str(self.project), "--json")
        self.assertEqual((code, json.loads(out)["trend"]), (0, []))
        now = sync._dt.datetime.now(sync._dt.timezone.utc)
        for hours, problems in ((3, [problem("garbage", "de", "a")]), (2, [])):
            stamp = (now - sync._dt.timedelta(hours=hours)).strftime("%Y-%m-%dT%H:%M:%SZ")
            self.sync(check_doc(self.project, problems=problems), stamp)
        code, out, _err = self.cli("list", str(self.project), "--status", "open", "--json")
        self.assertEqual([(p["opened"], p["fixed"], p["open_total"]) for p in json.loads(out)["trend"]],
                         [(1, 0, 1), (0, 1, 0)])
        code, out, _err = self.cli("list", str(self.project))
        self.assertIn("Last 2 checks that changed the list: opened 1, fixed 1.", out)

    def test_damaged_database_has_no_trend(self):
        """A damaged database: error set and trend empty, never a trend read as "no change"."""
        path = store.db_path(self.hub)
        path.parent.mkdir(parents=True)
        path.write_bytes(b"not a database at all" * 10)
        code, out, _err = self.cli("list", str(self.project), "--json")
        doc = json.loads(out)
        self.assertEqual((code, doc["error"]["reason_key"], doc["trend"]), (1, "issues.error.store", []))


class MigrationTests(_Base):
    """A layout-1 database (the previous release) is brought to the current layout with nothing lost."""

    def make_v1(self) -> None:
        """A database exactly as layout 1 created it, with one issue, its counter and its event."""
        v1_issues = store._SCHEMA[2]
        for name in store._IGNORE_COLUMNS:
            # Layout 1 had none of the ignore columns.
            v1_issues = v1_issues.replace(f"        {name} TEXT,\n", "")
        self.assertNotIn("ignored_at", v1_issues)
        path = store.db_path(self.hub)
        path.parent.mkdir(parents=True)
        project = sync.folder_id(self.project)
        conn = sqlite3.connect(path)
        for statement in (store._SCHEMA[0], store._SCHEMA[1], v1_issues, *store._SCHEMA[3:]):
            conn.execute(statement)
        conn.execute("INSERT INTO schema_version (version) VALUES (1)")
        conn.execute("INSERT INTO counters (project, next_number) VALUES (?, 2)", (project,))
        conn.execute("""INSERT INTO issues (project, number, signature, source, rule, locale, title_key, title_params,
                        severity, status, origin, count, samples, opened_at, note)
                        VALUES (?, 1, ?, 'texts', 'garbage', 'de', 'issues.title.texts', '{}', 'broken', 'open',
                        'auto', 3, '[]', ?, 'kept note')""",
                     (project, signatures.signature("texts", "garbage", "de"), T1))
        conn.execute("INSERT INTO events (issue_id, at, action, actor) VALUES (1, ?, 'opened', 'tool')", (T1,))
        conn.commit()
        conn.close()

    def test_v1_is_migrated_without_losing_data(self):
        """Opening a layout-1 file adds the ignore columns, stamps the current version, and keeps every row."""
        self.make_v1()
        (row,) = self.rows()
        self.assertEqual((row["number"], row["count"], row["note"], row["status"], row["ignore_reason"]),
                         (1, 3, "kept note", "open", None))
        conn = sqlite3.connect(store.db_path(self.hub))
        self.assertEqual(conn.execute("SELECT version FROM schema_version").fetchall(), [(store.SCHEMA_VERSION,)])
        self.assertEqual(conn.execute("SELECT next_number FROM counters").fetchall(), [(2,)])
        conn.close()
        _row, events = sync.issue_events(self.hub, self.project, 1)
        self.assertEqual([e["action"] for e in events], ["opened"])
        # The migrated database works for the new action, the old signature still matches, numbering goes on.
        self.assertEqual(sync.ignore_issue(self.hub, self.project, 1, reason="r", at=T2, actor="u").issue["status"],
                         "ignored")
        result = self.sync(check_doc(self.project, problems=[problem("garbage", "de", "a"),
                                                             problem("garbage", "fr", "a")]), T3)
        self.assertEqual((result.opened, result.updated), ([2], [1]))

    def test_failed_migration_changes_nothing(self):
        """A migration error rolls back: the file stays at layout 1 with its rows, and the error is raised."""
        self.make_v1()

        def broken(conn):
            """A first step that works, then one that fails, to prove the first is undone too."""
            conn.execute("ALTER TABLE issues ADD COLUMN x TEXT")
            conn.execute("SELECT * FROM missing_table")

        with mock.patch.dict(store._MIGRATIONS, {1: broken}):
            with self.assertRaises(store.IssuesStoreError):
                self.rows()
        conn = sqlite3.connect(store.db_path(self.hub))
        self.assertEqual(conn.execute("SELECT version FROM schema_version").fetchall(), [(1,)])
        self.assertNotIn("x", {r[1] for r in conn.execute("PRAGMA table_info(issues)")})
        self.assertEqual(conn.execute("SELECT count(*) FROM issues").fetchone(), (1,))
        conn.close()


ENGLISH = {"@@locale": "en", "hello": "Hello {name}", "@hello": {"placeholders": {"name": {"type": "String"}}},
           "bye": "Goodbye"}
GERMAN = {"@@locale": "de", "hello": "Hallo", "bye": "Auf Wiedersehen"}


class HealthHookTests(_Base):
    """The project check updates the issues itself and never fails because of them."""

    def flutter(self, german: dict) -> None:
        """A Flutter project with English and German; code uses both texts."""
        (self.project / "pubspec.yaml").write_text("name: my_app\n", encoding="utf-8")
        folder = self.project / "lib" / "l10n"
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "app_en.arb").write_text(json.dumps(ENGLISH), encoding="utf-8")
        (folder / "app_de.arb").write_text(json.dumps(german, ensure_ascii=False), encoding="utf-8")
        (self.project / "lib" / "main.dart").write_text(
            "String a(l) => l.hello('x');\nString b(l) => l.bye;\n", encoding="utf-8")

    def health(self) -> dict:
        """The JSON document of one ``health`` run."""
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = cli.main(["--ui-locale", "en", "--settings-dir", str(self.hub), "health", str(self.project),
                             "--json"])
        self.assertEqual(code, 0, err.getvalue())
        return json.loads(out.getvalue())

    def test_check_opens_and_closes_issues(self):
        """A broken placeholder opens a texts issue; fixing the file closes it on the next check."""
        self.flutter(GERMAN)
        doc = self.health()
        self.assertNotIn("issues_error", doc)
        issues = [r for r in self.rows() if r["source"] == "texts"]
        self.assertEqual([(r["rule"], r["locale"], r["status"]) for r in issues],
                         [("placeholder_changed", "de", "open")])
        self.flutter({**GERMAN, "hello": "Hallo {name}"})
        self.health()
        issues = [r for r in self.rows() if r["source"] == "texts"]
        self.assertEqual([r["status"] for r in issues], ["closed"])

    def test_manual_issue_closes_when_its_value_changes(self):
        """The check reads the named text's value through the adapters; an edit closes the issue."""
        self.flutter({**GERMAN, "hello": "Hallo {name}"})
        code, out, err = self.cli("add", str(self.project), "--resource", "lib/l10n/app_de.arb", "--key", "bye",
                                  "--locale", "de", "--title", "Too formal", "--json")
        self.assertEqual(code, 0, err)
        self.health()
        self.assertEqual(self.rows()[0]["status"], "open")
        self.flutter({**GERMAN, "hello": "Hallo {name}", "bye": "Tschuess"})
        self.health()
        row = self.rows()[0]
        self.assertEqual((row["status"], row["close_reason"]), ("closed", "value_changed"))

    def test_broken_database_never_fails_the_check(self):
        """A damaged issue database: state stays ok, issues_error carries the reason and its line."""
        self.flutter(GERMAN)
        path = store.db_path(self.hub)
        path.parent.mkdir(parents=True)
        path.write_bytes(b"not a database " * 20)
        doc = self.health()
        self.assertEqual(doc["state"], "ok")
        self.assertEqual(doc["issues_error"], {"reason_key": "issues.error.sync_failed",
                                               "line": "The issue list was not updated after this check."})


if __name__ == "__main__":
    unittest.main()
