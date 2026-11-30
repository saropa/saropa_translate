"""QA lifecycle: the tool closes a report only on passing checks, reopens it on a firing one (WS07, R16).

Why these tests: the owner ruled that the tool, not a person, resolves the
reports in ``bugs/qa_queue/``, that status lives only in this repository,
and that a report is never closed on absence of evidence. The ledger must
(a) close only a ``resolved`` item (every linked rule ran and none fired),
(b) leave every other status alone (no check, not audited, unverified,
checks clear), (c) reopen a closed report whose check fires again or whose
links changed, (d) ignore evidence older than its last change, (e) refuse a
damaged ledger instead of starting over, and (f) never write a report.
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
from dataclasses import replace  # noqa: E402

from hub import audit as _audit  # noqa: E402
from hub.audit import qa_ledger, qa_queue  # noqa: E402
from test_audit_qa_queue import (  # noqa: E402
    DRIFT, QUEUE, WORKSPACE, host_finding, project_block, run_cli, snapshot,
)

T1, T2, T3 = "2026-11-01T00:00:00Z", "2026-11-02T00:00:00Z", "2026-11-03T00:00:00Z"
RULE = "engine.ollama_host_no_scheme"


def rows_for(items, block: dict, stamp: str, name: str = "a.json"):
    """Assessed rows for *items* from one audit of one project."""
    doc = _audit.build([block], generated_at=stamp)
    return qa_queue.assess(items, evidence=qa_queue.latest_evidence([(name, doc)]))


class LifecycleTests(unittest.TestCase):
    """reconcile() over the fixture queue."""

    @classmethod
    def setUpClass(cls):
        """Load the fixture queue once; reconcile never changes items."""
        cls.items = qa_queue.load(QUEUE)

    def reconcile(self, block, stamp, ledger=None):
        """The ledger and changes after one audit; *ledger* defaults to empty."""
        return qa_ledger.reconcile(rows_for(self.items, block, stamp), ledger or qa_ledger.empty(), at=stamp)

    def test_resolved_item_closes(self):
        """Every linked rule ran and none fired: the drift report closes, nothing else moves."""
        ledger, changes = self.reconcile(project_block("saropa_drift_advisor", []), T1)
        self.assertEqual([(c.id, c.before, c.after, c.reason) for c in changes],
                         [(DRIFT, "open", "closed", qa_ledger.REASON_RESOLVED)])
        entry = ledger["items"][DRIFT]
        self.assertEqual((entry["status"], entry["audit"], entry["generated_at"]), ("closed", "a.json", T1))
        self.assertEqual(entry["checks"], [RULE])
        self.assertEqual(len(entry["history"]), 1)

    def test_no_evidence_never_closes(self):
        """Not run (no --doctor), detected, checks clear, or no audit: no close."""
        for block in (project_block("saropa_drift_advisor", [], checks=None),
                      project_block("saropa_drift_advisor", [host_finding()]),
                      project_block("saropa-workspace", [])):
            _ledger, changes = self.reconcile(block, T1)
            self.assertEqual(changes, [], block)
        _ledger, changes = qa_ledger.reconcile(qa_queue.assess(self.items, None), qa_ledger.empty(), at=T1)
        self.assertEqual(changes, [])

    def test_unparsed_report_never_closes(self):
        """A report whose header could not be read may cover more than the intake saw."""
        rows = rows_for(self.items, project_block("saropa_drift_advisor", []), T1)
        rows = [replace(r, item=replace(r.item, problems=("severity",))) if r.item.id == DRIFT else r for r in rows]
        _ledger, changes = qa_ledger.reconcile(rows, qa_ledger.empty(), at=T1)
        self.assertEqual(changes, [])

    def test_fired_check_reopens_then_recloses(self):
        """Closed, then detected: reopened with the evidence; resolved again: closed again."""
        ledger, _ = self.reconcile(project_block("saropa_drift_advisor", []), T1)
        ledger, changes = self.reconcile(project_block("saropa_drift_advisor", [host_finding()]), T2, ledger)
        self.assertEqual([(c.after, c.reason) for c in changes], [("reopened", qa_ledger.REASON_DETECTED)])
        self.assertEqual(changes[0].evidence, [f"{RULE}: scripts/modules/l10n/qwen_engine.py:12"])
        self.assertEqual(ledger["items"][DRIFT]["history"][-1]["evidence"], changes[0].evidence)
        ledger, changes = self.reconcile(project_block("saropa_drift_advisor", []), T3, ledger)
        self.assertEqual([c.after for c in changes], ["closed"])
        self.assertEqual([h["status"] for h in ledger["items"][DRIFT]["history"]], ["closed", "reopened", "closed"])

    def test_absence_of_evidence_keeps_closed(self):
        """A later audit without --doctor neither closes nor reopens."""
        ledger, _ = self.reconcile(project_block("saropa_drift_advisor", []), T1)
        ledger2, changes = self.reconcile(project_block("saropa_drift_advisor", [], checks=None), T2, ledger)
        self.assertEqual(changes, [])
        self.assertEqual(ledger2["items"][DRIFT]["status"], "closed")

    def test_changed_links_reopen(self):
        """The report now covers a finding with no rule: the closure no longer covers it."""
        ledger, _ = self.reconcile(project_block("saropa_drift_advisor", []), T1)
        items = [replace(i, refs=i.refs + ("99",), unchecked_refs=("99",)) if i.id == DRIFT else i for i in self.items]
        doc = _audit.build([project_block("saropa_drift_advisor", [])], generated_at=T2)
        rows = qa_queue.assess(items, evidence=qa_queue.latest_evidence([("b.json", doc)]))
        _ledger, changes = qa_ledger.reconcile(rows, ledger, at=T2)
        self.assertEqual([(c.after, c.reason) for c in changes], [("reopened", qa_ledger.REASON_CHANGED)])

    def test_older_evidence_ignored(self):
        """An old audit that still shows the finding cannot reopen a newer closure."""
        ledger, _ = self.reconcile(project_block("saropa_drift_advisor", []), T2)
        _ledger, changes = self.reconcile(project_block("saropa_drift_advisor", [host_finding()]), T1, ledger)
        self.assertEqual(changes, [])

    def test_input_ledger_not_mutated(self):
        """reconcile returns a new ledger; the one passed in is unchanged."""
        ledger, _ = self.reconcile(project_block("saropa_drift_advisor", []), T1)
        before = json.dumps(ledger, sort_keys=True)
        self.reconcile(project_block("saropa_drift_advisor", [host_finding()]), T2, ledger)
        self.assertEqual(json.dumps(ledger, sort_keys=True), before)


class FileTests(unittest.TestCase):
    """load() and save() of the ledger file."""

    def setUp(self):
        """A temp folder for ledger files."""
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, True)

    def test_absent_is_empty_and_round_trip(self):
        """No file is an empty ledger; a saved ledger loads back the same."""
        path = self.tmp / "qa_status.json"
        self.assertEqual(qa_ledger.load(path), qa_ledger.empty())
        doc = {"schema": qa_ledger.SCHEMA, "items": {"x": {"status": "closed", "history": []}}}
        qa_ledger.save(path, doc)
        self.assertEqual(qa_ledger.load(path), doc)

    def test_damaged_ledger_raises(self):
        """Bad JSON, a wrong schema or an unknown status fail; they never read as empty."""
        path = self.tmp / "qa_status.json"
        for text in ("{not json", '{"schema": "other", "items": {}}',
                     '{"schema": "qa-status.v1", "items": {"x": {"status": "open", "history": []}}}'):
            path.write_text(text, encoding="utf-8")
            with self.assertRaises(qa_ledger.LedgerError):
                qa_ledger.load(path)

    def test_orphans_listed(self):
        """A ledger id with no report is listed, not dropped."""
        doc = {"schema": qa_ledger.SCHEMA, "items": {"gone": {"status": "closed", "history": []}}}
        self.assertEqual(qa_ledger.orphans(doc, qa_queue.load(QUEUE)), ["gone"])


class CloseCliTests(unittest.TestCase):
    """``findings qa-close`` and the QA status column of ``findings qa``."""

    def setUp(self):
        """A temp hub folder with one audit; the ledger lives in the temp folder too."""
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.ledger = self.tmp / "qa_status.json"
        self.common = ["--settings-dir", str(self.tmp), "findings"]
        self.opts = ["--queue", str(QUEUE), "--ledger", str(self.ledger)]

    def write_audit(self, block: dict, stamp: str) -> None:
        """An audit file in the hub's audits folder, named as ``audit`` names it."""
        folder = self.tmp / "audits"
        folder.mkdir(exist_ok=True)
        _audit.c5.write(folder / _audit.audit_file_name(stamp), _audit.build([block], generated_at=stamp))

    def close(self, *extra: str):
        """Run qa-close with JSON output; returns (code, parsed JSON)."""
        code, out, err = run_cli(*self.common, "qa-close", *self.opts, "--format", "json", *extra)
        self.assertEqual(err, "")
        return code, json.loads(out)

    def test_dry_run_writes_nothing(self):
        """--dry-run reports the close and leaves no ledger file."""
        self.write_audit(project_block("saropa_drift_advisor", []), T1)
        code, doc = self.close("--dry-run")
        self.assertEqual(code, 0)
        self.assertEqual(doc["schema"], qa_ledger.CLOSE_SCHEMA)
        self.assertTrue(doc["dry_run"])
        self.assertEqual([c["id"] for c in doc["changes"]], [DRIFT])
        self.assertFalse(self.ledger.exists())

    def test_close_then_list_then_reopen(self):
        """Close writes the ledger, qa shows Closed, a newer firing audit reopens it."""
        self.write_audit(project_block("saropa_drift_advisor", []), T1)
        self.write_audit(project_block("saropa_lints", []), T2)  # newer file, other project
        code, doc = self.close()
        self.assertEqual(code, 0)
        self.assertEqual([(c["id"], c["to"]) for c in doc["changes"]], [(DRIFT, "closed")])
        self.assertEqual(doc["counts"], {"open": 4, "reopened": 0, "closed": 1})
        code, out, _ = run_cli(*self.common, "qa", *self.opts, "--qa-status", "closed", "--format", "json")
        listed = json.loads(out)
        self.assertEqual([i["id"] for i in listed["items"]], [DRIFT])
        self.assertEqual(listed["items"][0]["audit"], _audit.audit_file_name(T1))
        self.write_audit(project_block("saropa_drift_advisor", [host_finding()]), T3)
        code, doc = self.close()
        self.assertEqual([(c["id"], c["from"], c["to"]) for c in doc["changes"]], [(DRIFT, "closed", "reopened")])
        code, out, _ = run_cli(*self.common, "qa", *self.opts)
        self.assertIn("| Reopened |", out)

    def test_markdown_and_no_change(self):
        """Markdown names the close; a second run says nothing changed and writes nothing new."""
        self.write_audit(project_block("saropa_drift_advisor", []), T1)
        code, out, _ = run_cli(*self.common, "qa-close", *self.opts)
        self.assertEqual(code, 0)
        self.assertIn(f"Closed: {DRIFT} (every linked check ran and passed", out)
        self.assertIn("QA status file updated.", out)
        before = self.ledger.read_bytes()
        code, out, _ = run_cli(*self.common, "qa-close", *self.opts)
        self.assertIn("No QA status changes.", out)
        self.assertNotIn("updated", out)
        self.assertEqual(self.ledger.read_bytes(), before)

    def test_workspace_checks_clear_stays_open(self):
        """Linked rule clear but a covered finding has no rule: no close."""
        self.write_audit(project_block("saropa-workspace", []), T1)
        _code, doc = self.close()
        self.assertNotIn(WORKSPACE, [c["id"] for c in doc["changes"]])

    def test_damaged_ledger_exits_1(self):
        """A damaged ledger stops the run instead of being overwritten."""
        self.ledger.write_text("{not json", encoding="utf-8")
        code, _out, err = run_cli(*self.common, "qa-close", *self.opts)
        self.assertEqual(code, 1)
        self.assertIn("QA status file cannot be used", err)
        self.assertEqual(self.ledger.read_text(encoding="utf-8"), "{not json")

    def test_reports_never_written(self):
        """Closing and reopening leave the queue byte for byte unchanged."""
        before = snapshot(QUEUE)
        self.write_audit(project_block("saropa_drift_advisor", []), T1)
        self.close()
        self.write_audit(project_block("saropa_drift_advisor", [host_finding()]), T2)
        self.close()
        self.assertEqual(snapshot(QUEUE), before)


if __name__ == "__main__":
    unittest.main()
