"""Round-trip tests for hub/spans: render(parse(s)) == s byte for byte (WS02 task 4).

Why these tests: the parser contract (plan 3.5) is the first acceptance test
of Phase 1. Inputs: every English string of the tracked benchmark set
``bench/sets/round1.jsonl`` (real strings with expected spans), the English
column of the plan 3.12 seed table (fixture ``fixtures/spans``), and
synthetic CRLF cases built in code because ``.gitattributes`` normalizes
fixture line endings. The full 90,000-string run is LOCAL (task 6).

The round1 rows also carry the benchmark's expected top-level span list.
The hub parser differs from it in exactly the cases listed in
``KNOWN_DIFFERENCES`` (each one deliberate, and listed in the PR); any
other difference fails.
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
import unittest  # noqa: E402

from hub.spans import Span, iter_spans, parse, render  # noqa: E402

ROUND1 = _hub_env.REPO / "bench" / "sets" / "round1.jsonl"
PLAN_3_12 = _hub_env.fixture_dir("spans") / "plan_3_12_english.json"

# Benchmark span type -> hub kind (same meaning, contract C1 name).
BENCH_KIND = {
    "brand": "dnt", "md_link_open": "md_marker", "entity": "html_entity", "html_void": "html_self",
    "command": "command_uri", "escaped_newline": "newline",
    # WS15 task 5 closed the bold gap: the benchmark's two bold halves are the hub's md_bold.
    "md_bold_open": "md_bold", "md_bold_close": "md_bold",
}

# round1 rows where the hub's spans differ from the benchmark's on purpose:
# id -> (spans only the hub finds, spans only the benchmark found).
KNOWN_DIFFERENCES = {
    # The hub protects listed domains (plan 3.5); the benchmark had no domain kind.
    "markup.007": ([("domain", "github.com/saropa")], []),
    # "pub.dev" is both a listed domain and a brand; domain comes first in
    # plan 3.5 priority order, so it is a domain span. It stays protected.
    "brand.002": ([("domain", "pub.dev")], [("dnt", "pub.dev")]),
}


def profile_for(source: dict) -> str:
    """The profile of the catalog format a round1 row came from."""
    if source["file"].endswith(".arb"):
        return "arb"
    if source["project"] == "saropa.com":
        return "html_tm"
    if source["project"] == "synthetic":
        return "generic"
    # saropa_lints, log-capture, workspace and drift advisor bundles are VS
    # Code or web JSON; both profiles turn on the same kinds.
    return "vscode_l10n"


def load_round1() -> list[dict]:
    """Every row of the tracked benchmark set."""
    with ROUND1.open(encoding="utf-8") as handle:
        return [json.loads(line) for line in handle if line.strip()]


class Round1Tests(unittest.TestCase):
    """Real English strings from the benchmark set."""

    @classmethod
    def setUpClass(cls):
        """Load the set once."""
        cls.rows = load_round1()

    def test_set_size(self):
        """The plan states 167 rows; a smaller file would hide skipped strings."""
        self.assertEqual(len(self.rows), 167)

    def test_round_trip(self):
        """Every English string round-trips byte for byte."""
        for row in self.rows:
            with self.subTest(id=row["id"]):
                parsed = parse(row["english"], profile_for(row["source"]))
                self.assertEqual(render(parsed), row["english"])

    def test_items_cover_source(self):
        """Item offsets tile the source with no gap or overlap."""
        for row in self.rows:
            parsed = parse(row["english"], profile_for(row["source"]))
            cursor = 0
            for item in parsed.items:
                with self.subTest(id=row["id"], at=cursor):
                    self.assertEqual(item.start, cursor)
                    self.assertEqual(row["english"][item.start:item.end], item.text)
                cursor = item.end
            self.assertEqual(cursor, len(row["english"]))

    def test_expected_spans(self):
        """Top-level spans match the row's expected list, except the known differences."""
        for row in self.rows:
            parsed = parse(row["english"], profile_for(row["source"]))
            got = [(i.kind, i.text) for i in parsed.items if isinstance(i, Span)]
            expected = [(BENCH_KIND.get(s["type"], s["type"]), s["text"]) for s in row["spans"]]
            only_got = [g for g in got if g not in expected]
            only_expected = [e for e in expected if e not in got]
            with self.subTest(id=row["id"]):
                self.assertEqual((only_got, only_expected), KNOWN_DIFFERENCES.get(row["id"], ([], [])))
                # Where nothing differs, the order matches too.
                if row["id"] not in KNOWN_DIFFERENCES:
                    self.assertEqual(got, expected)

    def test_icu_rows_parse(self):
        """Every row the set marks as ICU gives at least one ICU block in the arb profile."""
        icu_rows = [r for r in self.rows if r["icu"]]
        self.assertGreater(len(icu_rows), 0)
        for row in icu_rows:
            with self.subTest(id=row["id"]):
                kinds = [s.kind for _, s in iter_spans(parse(row["english"], "arb"))]
                self.assertIn("icu", kinds)


class Plan312Tests(unittest.TestCase):
    """The English column of the plan 3.12 golden seed table."""

    def test_round_trip(self):
        """Every English seed string round-trips in the profile of its format."""
        rows = json.loads(PLAN_3_12.read_text(encoding="utf-8"))["rows"]
        self.assertEqual(len(rows), 20)
        for row in rows:
            with self.subTest(english=row["english"]):
                self.assertEqual(render(parse(row["english"], row["profile"])), row["english"])


class CrlfTests(unittest.TestCase):
    """CRLF built in code (WS02 Windows notes)."""

    def test_crlf_round_trip(self):
        """CRLF, mixed endings and CRLF inside ICU branches survive byte for byte."""
        for text, profile in (("a\r\nb", "generic"), ("a\r\n\nb\r", "generic"),
                              ("{n, plural, one{a\r\nb} other{c\r\n#}}", "arb"),
                              ("\r\n{0}\r\n", "vscode_l10n")):
            with self.subTest(text=text):
                self.assertEqual(render(parse(text, profile)), text)


class BoundaryTests(unittest.TestCase):
    """WS02 task 5: the package states its boundary and holds no residue pattern."""

    PACKAGE = _hub_env.SHARED / "hub" / "spans"

    def test_docstring_states_boundary(self):
        """The package docstring names residue detection as WS03's job."""
        import hub.spans
        doc = hub.spans.__doc__ or ""
        self.assertIn("residue", doc)
        self.assertIn("WS03", doc)

    def test_no_residue_patterns(self):
        """No mask-form fragment from plan 3.2 appears in the package source."""
        fragments = ("PH0", "__PH", "_PH", "ZZ0", "XBQ", "VKZ", "Bqavkz", "SRPH", "ПХ", "⟦", "⁇")
        for path in sorted(self.PACKAGE.glob("*.py")):
            text = path.read_text(encoding="utf-8")
            for fragment in fragments:
                with self.subTest(file=path.name, fragment=fragment):
                    self.assertNotIn(fragment, text)


if __name__ == "__main__":
    unittest.main()
