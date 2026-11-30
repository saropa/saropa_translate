"""QA queue intake: parsing, check links, tool status from audit evidence, ``findings qa`` (WS07, R16).

Why these tests: the owner ruled that the reports in ``bugs/qa_queue/`` feed
the tool's QA engine and are resolved by the tool. The intake must (a) read
every report into project, category and status without guessing, (b) link a
report to the hub check that detects it through the shared config-audit
identifier, and not through a number that only looks like one (paths,
evidence, cross-project notes, another section's quoted finding), (c) never
call an item resolved while part of it has no check or a linked rule did not
run (silence of a rule that never ran is no evidence), and (d) never write
to a report. Fixture reports stand in for the real queue, so these tests do not
change when the queue does.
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
import csv  # noqa: E402
import io  # noqa: E402
import json  # noqa: E402
import shutil  # noqa: E402
import tempfile  # noqa: E402
import unittest  # noqa: E402

from hub import audit as _audit  # noqa: E402
from hub import cli  # noqa: E402
from hub.audit import qa_queue  # noqa: E402
from hub.configcheck import runner as _rules  # noqa: E402

QUEUE = _hub_env.fixture_dir("audit") / "qa_queue"
DRIFT = "saropa_drift_advisor_ollama_host_used_without_scheme"
WORKSPACE = "saropa_workspace_engine_quoted_lints_findings"
CONTACTS = "contacts_infra_no_check_for_this"
EXPLORER = "infra_claude_chat_explorer_translation_not_wired"
BROKEN = "broken_report"


def run_cli(*argv: str) -> tuple[int, str, str]:
    """Run the CLI in English with captured output; returns ``(code, stdout, stderr)``."""
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        try:
            code = cli.main(["--ui-locale", "en", *argv])
        except SystemExit as exc:  # argparse exits on usage errors
            code = int(exc.code or 0)
    return code, out.getvalue(), err.getvalue()


# Every WS06 rule id: an audit --doctor block lists the rules that ran.
ALL_RULES = [r.rule_id for r in _rules.all_rules()]


def project_block(name: str, config_findings: list[dict], checks: list[str] | None = ALL_RULES) -> dict:
    """A C5 project block with configuration findings and the rules that ran (None: no --doctor)."""
    block = {"name": name, "locales": [], "findings": [], "config_findings": config_findings}
    # None stands for an audit without --doctor, which lists no rules.
    if checks is not None:
        block["config_checks"] = list(checks)
    return block


def host_finding() -> dict:
    """A WS06 finding of the rule the drift fixture report is linked to."""
    return {"rule_id": "engine.ollama_host_no_scheme", "severity": "medium",
            "evidence": "scripts/modules/l10n/qwen_engine.py:12", "detail": "fixture"}


def snapshot(folder: Path) -> dict[str, bytes]:
    """Every file under *folder* with its bytes, to prove nothing was written."""
    return {p.relative_to(folder).as_posix(): p.read_bytes() for p in sorted(folder.rglob("*")) if p.is_file()}


class ParseTests(unittest.TestCase):
    """Each fixture report becomes the expected QA item."""

    @classmethod
    def setUpClass(cls):
        """Load the fixture queue once; parsing is pure, so tests can share it."""
        cls.items = {i.id: i for i in qa_queue.load(QUEUE)}

    def test_readme_is_not_a_report(self):
        """README.md is excluded; the five reports are listed, none dropped."""
        self.assertEqual(sorted(self.items), sorted([DRIFT, WORKSPACE, CONTACTS, EXPLORER, BROKEN]))

    def test_header_fields(self):
        """Project, kind, category (Area's first word), status and severity come from the report."""
        item = self.items[DRIFT]
        self.assertEqual((item.project, item.kind, item.category, item.report_status, item.severity),
                         ("saropa_drift_advisor", "", "engine", "open", "medium"))
        self.assertTrue(item.parsed)
        # Repo-relative, forward slashes, no drive letter.
        self.assertTrue(item.file.endswith(f"fixtures/audit/qa_queue/{DRIFT}.md"))
        self.assertNotIn(":", item.file)

    def test_source_finding_ref_only(self):
        """Only "#15" after "finding" counts: not the section number, date or evidence numbers."""
        self.assertEqual(self.items[DRIFT].refs, ("15",))

    def test_cross_project_note_and_paths_ignored(self):
        """"contacts #98, #99" carries the project; "top finding 10" and path digits are not refs."""
        item = self.items[CONTACTS]
        self.assertEqual((item.project, item.kind, item.category), ("contacts", "infra", "gate"))
        self.assertEqual(item.refs, ("98", "99"))

    def test_quoted_section_ref_is_qualified(self):
        """"lints 9 (applies to workspace)" is saropa_lints #9, never this project's #9."""
        self.assertEqual(self.items[WORKSPACE].refs, ("saropa_lints 9", "99"))

    def test_leading_kind_uses_title_project(self):
        """``infra_claude_chat_explorer_...``: project from the title prefix the name agrees with."""
        item = self.items[EXPLORER]
        self.assertEqual((item.project, item.kind), ("claude_chat_explorer", "infra"))
        self.assertEqual(item.refs, ("E1", "E2"))

    def test_missing_fields_are_listed_not_guessed(self):
        """A report without the template header stays listed, with each missing field named."""
        item = self.items[BROKEN]
        self.assertFalse(item.parsed)
        self.assertEqual(set(item.problems), {"status", "area", "severity", "project"})
        self.assertEqual(item.project, qa_queue.UNKNOWN_PROJECT)

    def test_missing_queue_raises(self):
        """A missing folder is an error, never an empty queue."""
        with self.assertRaises(FileNotFoundError):
            qa_queue.load(QUEUE / "absent")


class LinkTests(unittest.TestCase):
    """Links come from the WS06 rules' audit_refs."""

    @classmethod
    def setUpClass(cls):
        """Load the fixture queue once against the real rule registry."""
        cls.items = {i.id: i for i in qa_queue.load(QUEUE)}

    def test_linked_to_rule(self):
        """saropa_drift_advisor #15 is the rule engine.ollama_host_no_scheme's audit ref."""
        item = self.items[DRIFT]
        self.assertEqual(item.checks, ("engine.ollama_host_no_scheme",))
        self.assertEqual(item.unchecked_refs, ())

    def test_quoted_ref_links_to_other_section_rule(self):
        """saropa_lints #9 links to locales.pt_without_variant; workspace 99 has no rule."""
        item = self.items[WORKSPACE]
        self.assertEqual(item.checks, ("locales.pt_without_variant",))
        self.assertEqual(item.unchecked_refs, ("99",))

    def test_no_rule_means_no_check(self):
        """Identifiers no rule names leave the item unlinked."""
        self.assertEqual(self.items[CONTACTS].checks, ())

    def test_rule_index_skips_descriptive_refs(self):
        """A ref such as "saropa.com (cache and model)" carries no identifier and is not indexed."""
        index = qa_queue.rule_index()
        self.assertIn(("saropa_drift_advisor", "15"), index)
        self.assertFalse(any(token.startswith("(") for _p, token in index))


class AssessTests(unittest.TestCase):
    """Tool status from C5 evidence."""

    @classmethod
    def setUpClass(cls):
        """Load the fixture queue once."""
        cls.items = qa_queue.load(QUEUE)

    def status(self, doc) -> dict[str, str]:
        """Tool status per item id for *doc*."""
        return {r.item.id: r.tool_status for r in qa_queue.assess(self.items, doc)}

    def test_no_audit(self):
        """Without an audit, linked items are not audited and the rest have no check."""
        got = self.status(None)
        self.assertEqual(got[DRIFT], qa_queue.NOT_AUDITED)
        self.assertEqual(got[CONTACTS], qa_queue.NO_CHECK)

    def test_detected_with_evidence(self):
        """A linked rule's finding for the project marks the item detected, with its evidence."""
        doc = _audit.build([project_block("saropa_drift_advisor", [host_finding()])])
        rows = {r.item.id: r for r in qa_queue.assess(self.items, doc)}
        self.assertEqual(rows[DRIFT].tool_status, qa_queue.DETECTED)
        self.assertEqual(rows[DRIFT].evidence,
                         ["engine.ollama_host_no_scheme: scripts/modules/l10n/qwen_engine.py:12"])

    def test_resolved_and_checks_clear(self):
        """No firing rule and every linked rule ran: resolved when fully checked, checks_clear when part has no check.

        The audit spells the project with "-"; names compare normalized.
        """
        doc = _audit.build([project_block("saropa_drift_advisor", []), project_block("saropa-workspace", [])])
        got = self.status(doc)
        self.assertEqual(got[DRIFT], qa_queue.RESOLVED)
        self.assertEqual(got[WORKSPACE], qa_queue.CHECKS_CLEAR)

    def test_rule_not_run_is_unverified(self):
        """No --doctor (no config_checks), or the linked rule missing from it: unverified, never resolved."""
        doc = _audit.build([project_block("saropa_drift_advisor", [], checks=None)])
        rows = {r.item.id: r for r in qa_queue.assess(self.items, doc)}
        self.assertEqual(rows[DRIFT].tool_status, qa_queue.UNVERIFIED)
        self.assertEqual(rows[DRIFT].unrun, ["engine.ollama_host_no_scheme"])
        others = [r for r in ALL_RULES if r != "engine.ollama_host_no_scheme"]
        doc = _audit.build([project_block("saropa_drift_advisor", [], checks=others)])
        self.assertEqual(self.status(doc)[DRIFT], qa_queue.UNVERIFIED)

    def test_finding_counts_without_rule_list(self):
        """A firing rule is evidence even in an audit that lists no rules."""
        doc = _audit.build([project_block("saropa_drift_advisor", [host_finding()], checks=None)])
        self.assertEqual(self.status(doc)[DRIFT], qa_queue.DETECTED)

    def test_newest_block_per_project(self):
        """Each project's newest audit is its evidence, whatever order the files come in."""
        old = _audit.build([project_block("saropa_drift_advisor", [host_finding()])],
                           generated_at="2026-11-01T00:00:00Z")
        new = _audit.build([project_block("saropa_drift_advisor", [])], generated_at="2026-11-02T00:00:00Z")
        other = _audit.build([project_block("saropa_lints", [])], generated_at="2026-11-03T00:00:00Z")
        evidence = qa_queue.latest_evidence([("b.json", new), ("c.json", other), ("a.json", old)])
        self.assertEqual(evidence["saropa_drift_advisor"].audit, "b.json")
        rows = {r.item.id: r for r in qa_queue.assess(self.items, evidence=evidence)}
        self.assertEqual(rows[DRIFT].tool_status, qa_queue.RESOLVED)
        self.assertEqual((rows[DRIFT].audit, rows[DRIFT].generated_at), ("b.json", "2026-11-02T00:00:00Z"))

    def test_project_absent_from_audit(self):
        """An audit of other projects is no evidence for this one."""
        doc = _audit.build([project_block("saropa_lints", [])])
        self.assertEqual(self.status(doc)[DRIFT], qa_queue.NOT_AUDITED)

    def test_counts(self):
        """Totals: 5 items, 4 parsed, 3 linked (the explorer fixture links to the vscode rules), per status, per QA status and per project."""
        totals = qa_queue.counts(qa_queue.assess(self.items, None))
        self.assertEqual((totals["total"], totals["parsed"], totals["linked"]), (5, 4, 3))
        self.assertEqual(totals["by_qa_status"], {"open": 5, "reopened": 0, "closed": 0})
        self.assertEqual(totals["by_status"][qa_queue.NO_CHECK], 2)
        self.assertEqual(totals["by_status"][qa_queue.NOT_AUDITED], 3)
        self.assertEqual(totals["by_project"]["contacts"], 1)


class CliTests(unittest.TestCase):
    """``findings qa`` output, exit codes and read-only behavior."""

    def setUp(self):
        """A temporary hub folder, so no real audit file is read."""
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.base = ["--settings-dir", str(self.tmp), "findings", "qa", "--queue", str(QUEUE)]

    def write_audit(self, doc: dict) -> Path:
        """A C5 file in the temp folder."""
        path = self.tmp / "audit.json"
        _audit.c5.write(path, doc)
        return path

    def test_markdown_counts(self):
        """The table lists every item and the summary gives the totals."""
        code, out, _ = run_cli(*self.base)
        self.assertEqual(code, 0)
        self.assertIn("5 QA item(s), 4 parsed: 3 linked to a check, 2 with no check yet.", out)
        self.assertIn("| " + DRIFT + " |", out)
        self.assertIn("No check yet: 2", out)
        self.assertIn("QA status: 5 open, 0 reopened, 0 closed.", out)

    def test_json(self):
        """JSON carries the schema id, the counts and one item per report."""
        code, out, _ = run_cli(*self.base, "--format", "json")
        self.assertEqual(code, 0)
        doc = json.loads(out)
        self.assertEqual(doc["schema"], qa_queue.SCHEMA)
        self.assertIsNone(doc["audit"])
        self.assertEqual(len(doc["items"]), 5)
        self.assertEqual(doc["counts"]["linked"], 3)

    def test_csv(self):
        """CSV has the stable column ids and joins list values."""
        code, out, _ = run_cli(*self.base, "--format", "csv")
        self.assertEqual(code, 0)
        rows = {r["id"]: r for r in csv.DictReader(io.StringIO(out))}
        self.assertEqual(rows[WORKSPACE]["refs"], "saropa_lints 9; 99")
        self.assertEqual(rows[CONTACTS]["tool_status"], qa_queue.NO_CHECK)

    def test_audit_evidence_and_filter(self):
        """With an audit, --status detected lists only the detected item."""
        path = self.write_audit(_audit.build([project_block("saropa_drift_advisor", [host_finding()])]))
        code, out, _ = run_cli(*self.base, "--audit", str(path), "--status", "detected", "--format", "json")
        self.assertEqual(code, 0)
        doc = json.loads(out)
        self.assertEqual([i["id"] for i in doc["items"]], [DRIFT])
        self.assertEqual(doc["audit"], "audit.json")

    def test_project_filter_normalized(self):
        """--project accepts any spelling of the name."""
        code, out, _ = run_cli(*self.base, "--project", "saropa-drift-advisor", "--format", "json")
        self.assertEqual(code, 0)
        self.assertEqual([i["id"] for i in json.loads(out)["items"]], [DRIFT])

    def test_bad_audit_fails(self):
        """A damaged audit file exits 1 instead of reading as no evidence."""
        bad = self.tmp / "bad.json"
        bad.write_text("{}", encoding="utf-8")
        code, _, err = run_cli(*self.base, "--audit", str(bad))
        self.assertEqual(code, 1)
        self.assertIn("cannot be used", err)

    def test_missing_queue_exits_2(self):
        """A wrong --queue folder is a usage error."""
        code, _, err = run_cli("--settings-dir", str(self.tmp), "findings", "qa", "--queue", str(self.tmp / "x"))
        self.assertEqual(code, 2)
        self.assertIn("QA queue folder not found", err)

    def test_reports_never_written(self):
        """Every output format leaves the queue byte for byte unchanged."""
        before = snapshot(QUEUE)
        for fmt in ("md", "csv", "json"):
            run_cli(*self.base, "--format", fmt)
        self.assertEqual(snapshot(QUEUE), before)


if __name__ == "__main__":
    unittest.main()
