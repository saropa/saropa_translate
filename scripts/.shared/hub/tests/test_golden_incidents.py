"""Schema tests for the incident fixtures in ``tests/incidents/`` (workstream WS04 task 4).

Why these tests: plan 11.1 lists twelve hard data invariants, and each must
get a test reproducing the incident behind it. The write path (WS09) and the
port hardening (WS14) build those tests from these fixtures, so a fixture
with a missing invariant, a wrong incident id or a dead source link would
leave an invariant untested without anyone noticing.

Fixture (one pretty-printed JSON object per file, keys in this order)::

    incident           str   incident id; the first id plan 11.1 lists for
                             the invariant, or the T-id plan 3.4 and 3.9 give
                             where 11.1 lists none (invariants 11 and 12)
    invariant          int   plan 11.1 invariant number, 1-12
    summary            str   what happened, in one or two sentences
    setup              dict  the state to build; "action" names the hub
                             operation under test
    expect             str   what the hub must do instead
    outcome            str   machine-checkable result, one of OUTCOMES
    sources            list  repository paths of the tracked reports the
                             setup reproduces
    related_incidents  list  other incident ids plan 11.1 gives for the
                             same invariant

``outcome``, ``sources`` and ``related_incidents`` are added by WS04 to the
fixture shape in the WS04 plan, so consumers can branch on a token and a
reader can open the report behind each fixture.

File name: ``<incident>_<snake_case_name>.json``.
"""
from __future__ import annotations

import json
import re
import sys
import unittest
from pathlib import Path

# Cache isolation first (repo rule), then the hub test environment.
_SHARED = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(_SHARED / "i18n" / "tests"))
import _isolation  # noqa: E402,F401
import _hub_env  # noqa: E402,F401  (after _isolation)

INCIDENTS = _hub_env.REPO / "tests" / "incidents"
# The hub plan and the QA queue are local-only (git-ignored: they describe
# private projects). A public clone has neither, so the checks that read them
# skip there instead of failing; on the owner's disk they still run.
PLAN = _hub_env.REPO / "plans" / "PLAN_translation_hub.md"
QA_QUEUE = "bugs/qa_queue/"
QUEUE_PRESENT = (_hub_env.REPO / QA_QUEUE).is_dir()

KEYS = ("incident", "invariant", "summary", "setup", "expect", "outcome", "sources", "related_incidents")
# What a consumer test asserts, one token per kind of guarantee.
OUTCOMES = (
    "refuse_write",               # the value or file is not written
    "abort_run",                  # the run stops loudly before saving
    "previous_file_intact",       # a failed write leaves the old bytes
    "keep_finished_work",         # finished values are saved before an abort
    "bytes_identical",            # only the owned bytes change
    "only_selected_locales_written",
    "refuse_migration",           # a key-format change is refused after a dry run
    "report_only",                # an unmeasured detector deletes nothing
    "dry_run_first",              # a repair lists changes before writing
    "no_direct_write",            # a catalog write outside commit_value is caught
)
NAME_RE = re.compile(r"^([A-Za-z0-9]+)_([a-z0-9_]+)\.json$")
ID_RE = re.compile(r"^[A-Z]?\d+$")
# Plan sections that give the T-ids for invariants without an 11.1 id.
T_ID_SECTIONS = ("### 3.4 What the history shows", "### 3.9 Retry, fallback")


def _load() -> list[tuple[Path, str, dict]]:
    """Every fixture as (path, text, object); a parse error names the file."""
    out = []
    for path in sorted(INCIDENTS.glob("*.json")):
        text = path.read_bytes().decode("utf-8")
        try:
            out.append((path, text, json.loads(text)))
        except json.JSONDecodeError as exc:
            raise AssertionError(f"{path.name}: not JSON: {exc}") from exc
    return out


FIXTURES = _load()


def _invariant_lines() -> dict[int, str]:
    """Plan 11.1 invariant number to its line, read from the tracked plan."""
    text = PLAN.read_text(encoding="utf-8")
    section = text.split("### 11.1 Hard data invariants", 1)[1].split("\n### ", 1)[0]
    lines = {}
    for line in section.splitlines():
        match = re.match(r"^(\d+)\. ", line)
        # Only numbered lines are invariants; the heading tail and blanks are not.
        if match:
            lines[int(match.group(1))] = line
    return lines


def _plan_ids(line: str) -> list[str]:
    """Incident ids in the parentheses of one invariant line, plan section numbers dropped."""
    ids = []
    for group in re.findall(r"\(([^)]*)\)", line):
        for part in group.split(","):
            # Invariant 1 writes "(incidents 5, 10, 12)": drop the leading word.
            part = re.sub(r"^incidents?\s+", "", part.strip())
            # Section references such as 3.9 are not incident ids.
            if ID_RE.match(part):
                ids.append(part)
    return ids


class FormatTests(unittest.TestCase):
    """Files are byte-stable and named after their incident."""

    def test_folder_has_fixtures(self):
        """An empty folder would make every other test pass vacuously."""
        self.assertTrue(INCIDENTS.is_dir(), INCIDENTS)
        self.assertGreater(len(FIXTURES), 0)

    def test_bytes_and_canonical(self):
        """UTF-8 without BOM or CR, indent 2, ensure_ascii off, one trailing newline."""
        for path, text, obj in FIXTURES:
            with self.subTest(file=path.name):
                self.assertNotIn("\r", text)
                self.assertFalse(text.startswith("﻿"))
                self.assertEqual(text, json.dumps(obj, ensure_ascii=False, indent=2) + "\n")

    def test_file_name(self):
        """<incident>_<name>.json, and the prefix is the fixture's incident id."""
        for path, _, obj in FIXTURES:
            with self.subTest(file=path.name):
                match = NAME_RE.match(path.name)
                self.assertIsNotNone(match)
                self.assertEqual(match.group(1), obj["incident"])


class SchemaTests(unittest.TestCase):
    """Every fixture has the fields and types consumers rely on."""

    def test_keys_and_types(self):
        """Keys in order; ids match the plan's id shape; text fields are non-empty."""
        for path, _, obj in FIXTURES:
            with self.subTest(file=path.name):
                self.assertEqual(tuple(obj), KEYS)
                self.assertRegex(obj["incident"], ID_RE)
                self.assertIsInstance(obj["invariant"], int)
                for name in ("summary", "expect"):
                    self.assertIsInstance(obj[name], str)
                    self.assertTrue(obj[name].strip())
                self.assertIsInstance(obj["setup"], dict)
                self.assertIsInstance(obj["setup"].get("action"), str)
                self.assertIn(obj["outcome"], OUTCOMES)
                self.assertIsInstance(obj["related_incidents"], list)
                for other in obj["related_incidents"]:
                    self.assertRegex(other, ID_RE)

    def test_sources_are_tracked_reports(self):
        """Each source is a Markdown report under plans/history/ or bugs/ that exists."""
        for path, _, obj in FIXTURES:
            with self.subTest(file=path.name):
                self.assertTrue(obj["sources"])
                for source in obj["sources"]:
                    self.assertTrue(source.startswith(("plans/history/", "bugs/")), source)
                    self.assertTrue(source.endswith(".md"), source)
                    # A queue report can only be checked where the local-only queue exists.
                    if source.startswith(QA_QUEUE) and not QUEUE_PRESENT:
                        continue
                    self.assertTrue((_hub_env.REPO / source).is_file(), source)


class CoverageTests(unittest.TestCase):
    """Task 4 acceptance: one fixture per invariant, with the id it reproduces."""

    def test_one_fixture_per_invariant(self):
        """Invariants 1-12 each appear exactly once."""
        self.assertEqual(sorted(o["invariant"] for *_, o in FIXTURES), list(range(1, 13)))

    # The plan is local-only; without it there is nothing to compare against.
    @unittest.skipUnless(PLAN.is_file(), "local-only hub plan not present")
    def test_ids_match_plan(self):
        """The incident and related ids are the ones plan 11.1 gives for that invariant.

        Where 11.1 lists no id (invariants 11 and 12 cite plan sections only),
        the incident id must appear in plan 3.4 or 3.9, which name the T-ids.
        """
        lines = _invariant_lines()
        self.assertEqual(sorted(lines), list(range(1, 13)))
        text = PLAN.read_text(encoding="utf-8")
        t_text = "".join(text.split(heading, 1)[1].split("\n### ", 1)[0] for heading in T_ID_SECTIONS)
        for *_, obj in FIXTURES:
            with self.subTest(invariant=obj["invariant"]):
                ids = _plan_ids(lines[obj["invariant"]])
                if ids:
                    self.assertEqual([obj["incident"], *obj["related_incidents"]], ids)
                else:
                    self.assertRegex(t_text, rf"\b{re.escape(obj['incident'])}\b")
                    for other in obj["related_incidents"]:
                        self.assertRegex(t_text, rf"\b{re.escape(other)}\b")

    def test_incident_ids_unique(self):
        """No two fixtures claim the same incident id."""
        ids = [o["incident"] for *_, o in FIXTURES]
        self.assertEqual(len(ids), len(set(ids)))


if __name__ == "__main__":
    unittest.main()
