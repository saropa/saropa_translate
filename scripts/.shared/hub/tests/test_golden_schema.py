"""Schema tests for the golden placeholder corpus (contract C3, workstream WS04).

Why these tests: every validator (WS03), the write path (WS09) and the
verdict runner (WS04 task 3) trust ``tests/golden/placeholders/*.jsonl`` to
say which values must be rejected and with which finding. A record with a
typo in ``expected``, an unknown check id or a value re-encoded on save
would make those tests pass for the wrong reason, so every file and every
record is checked here, before any validator exists.

C3 record (one JSON object per line, keys in this order)::

    project   str   source project, or "synthetic"
    file      str | null   catalog path in that project; null when the
                    plan 3.12 table does not name it; "synthetic" for
                    synthetic rows
    key       str | null   catalog key; null when plan 3.12 does not name it
    locale    str   target locale tag
    english   str   English source, exact bytes
    value     str   translated value under test, exact bytes
    profile   str   WS02 span profile name
    expected  "reject" | "accept"
    finding   str | null   C2 check id, or a family prefix ending in "."
                    when several ids are acceptable; null for accept rows
    note      str   one line: what is wrong or why it is fine
    origin    "plan-3.12" | "synthetic" | "incident:<id>" | "export:<YYYY-MM-DD>"
    context   object, optional   ValidateContext fields the verdict needs:
                    parity_exception (bool), dnt_terms (list of str),
                    known_bad_values (list of str). Added by WS04 so rows
                    for dnt.count, known_bad and the parity exceptions can
                    state their context; absent means the C2 defaults.

Synthetic rows use ``project: "synthetic"`` and the key
``synthetic/<check id or form.name>/<accept|reject>``, which is how the
coverage tests below find the accept and reject row of each check.
"""
from __future__ import annotations

import json
import re
import sys
import unittest
from collections import Counter
from pathlib import Path

# Cache isolation first (repo rule), then the hub test environment.
_SHARED = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(_SHARED / "i18n" / "tests"))
import _isolation  # noqa: E402,F401
import _hub_env  # noqa: E402,F401  (after _isolation)

GOLDEN = _hub_env.REPO / "tests" / "golden" / "placeholders"

# C2 check ids exactly as WS03 lists them (plans/workstreams/ws03_validate.md).
# WS03 task 1 has not merged, so they are written out here; when
# hub.validate lands, the verdict runner (WS04 task 3) checks them against
# hub.validate instead and this list must match it.
HARD_IDS = (
    "empty", "parity.count", "parity.pair_order", "parity.whitespace_edge",
    "parity.newline_count", "brace.imbalance", "icu.parse", "icu.skeleton",
    "icu.categories", "icu.hash_count", "icu.keyword_translated",
    "residue.mask", "residue.qmark", "leak.prompt", "leak.think_token",
    "dnt.count", "known_bad",
)
SOFT_IDS = ("length.ratio", "script.wrong", "english.leftover", "loop.repeat", "label.infinitive")
ALL_IDS = HARD_IDS + SOFT_IDS
# A family prefix is the part of an id up to and including its first dot,
# for ids that have one (parity., icu., residue., leak., ...).
FAMILIES = tuple(sorted({i.split(".")[0] + "." for i in ALL_IDS if "." in i}))

# WS02 profile names (plans/workstreams/ws02_spans.md, profiles.py).
PROFILES = ("generic", "arb", "vscode_l10n", "vscode_json", "nls", "web_json", "html_tm", "static_json")

KEYS = ("project", "file", "key", "locale", "english", "value", "profile",
        "expected", "finding", "note", "origin")
OPTIONAL = ("context",)
CONTEXT_FIELDS = {"parity_exception": bool, "dnt_terms": list, "known_bad_values": list}
ORIGIN_RE = re.compile(r"^(plan-3\.12|synthetic|incident:[A-Za-z0-9.-]+|export:\d{4}-\d{2}-\d{2})$")
# BCP 47 shape used by the hub's target locales (de, fil, pt-BR, zh-Hant).
LOCALE_RE = re.compile(r"^[a-z]{2,3}(-[A-Za-z0-9]{2,8})*$")
SYNTH_KEY_RE = re.compile(r"^synthetic/([A-Za-z0-9_.]+)/(accept|reject)$")

# Forms plan 3.12 (last paragraph) names as never seen in real data; each
# needs an accept and a reject synthetic row (WS04 task 2).
UNSEEN_FORMS = ("printf_positional", "dotted_brace", "spaced_brace", "icu_hash", "nested_select")


def _load() -> list[tuple[Path, int, str, dict]]:
    """Every record as (file, line number, raw line, parsed object).

    Parsing errors are raised with the file and line so a broken record is
    named in the failure rather than hidden behind a later assertion.
    """
    out = []
    for path in sorted(GOLDEN.glob("*.jsonl")):
        text = path.read_bytes().decode("utf-8")
        for number, line in enumerate(text.split("\n")[:-1], start=1):
            try:
                obj = json.loads(line)
            except json.JSONDecodeError as exc:
                raise AssertionError(f"{path.name}:{number}: not JSON: {exc}") from exc
            out.append((path, number, line, obj))
    return out


RECORDS = _load()


class FileFormatTests(unittest.TestCase):
    """Files are byte-stable: UTF-8, LF, no BOM, canonical JSON per line."""

    def test_corpus_exists(self):
        """The folder holds class files; an empty glob would pass every other test."""
        self.assertTrue(GOLDEN.is_dir(), GOLDEN)
        self.assertGreater(len(list(GOLDEN.glob("*.jsonl"))), 0)

    def test_bytes(self):
        """No BOM, no CR, ends with one newline, no blank lines.

        The WS04 plan asks for byte-exact values with LF line ends; a CR or
        BOM would change what a validator sees on Windows checkouts.
        """
        for path in sorted(GOLDEN.glob("*.jsonl")):
            data = path.read_bytes()
            with self.subTest(file=path.name):
                self.assertFalse(data.startswith(b"\xef\xbb\xbf"), "BOM")
                self.assertNotIn(b"\r", data, "CR in file")
                self.assertTrue(data.endswith(b"\n") and not data.endswith(b"\n\n"), "line end")
                self.assertNotIn(b"\n\n", data, "blank line")

    def test_canonical_lines(self):
        """Each line equals json.dumps(obj, ensure_ascii=False).

        Pins one serialization, so a tool that re-saves with escapes
        (\\u00e9) or other spacing shows up as a diff here, not as a
        silent byte change in a value.
        """
        for path, number, line, obj in RECORDS:
            with self.subTest(file=path.name, line=number):
                self.assertEqual(line, json.dumps(obj, ensure_ascii=False))


class RecordSchemaTests(unittest.TestCase):
    """Every record follows C3."""

    def test_keys_and_order(self):
        """Required keys in C3 order, then only the optional context."""
        for path, number, _, obj in RECORDS:
            with self.subTest(file=path.name, line=number):
                keys = tuple(obj)
                self.assertEqual(keys[: len(KEYS)], KEYS)
                self.assertTrue(set(keys[len(KEYS):]) <= set(OPTIONAL), keys)

    def test_types(self):
        """String fields are strings; file and key may be null only for plan rows."""
        for path, number, _, obj in RECORDS:
            with self.subTest(file=path.name, line=number):
                for name in ("project", "locale", "english", "value", "profile", "note", "origin"):
                    self.assertIsInstance(obj[name], str, name)
                # Plan 3.12 does not name files or keys; every other origin must.
                for name in ("file", "key"):
                    if obj["origin"] == "plan-3.12":
                        self.assertTrue(obj[name] is None or isinstance(obj[name], str), name)
                    else:
                        self.assertIsInstance(obj[name], str, name)
                        self.assertTrue(obj[name], name)
                self.assertTrue(obj["note"].strip(), "note")

    def test_enums(self):
        """expected, profile, locale and origin take known values."""
        for path, number, _, obj in RECORDS:
            with self.subTest(file=path.name, line=number):
                self.assertIn(obj["expected"], ("reject", "accept"))
                self.assertIn(obj["profile"], PROFILES)
                self.assertRegex(obj["locale"], LOCALE_RE)
                self.assertRegex(obj["origin"], ORIGIN_RE)

    def test_finding_matches_verdict(self):
        """Reject rows name a C2 id or family prefix; accept rows name none."""
        for path, number, _, obj in RECORDS:
            with self.subTest(file=path.name, line=number):
                finding = obj["finding"]
                if obj["expected"] == "accept":
                    self.assertIsNone(finding)
                else:
                    self.assertIsInstance(finding, str)
                    self.assertTrue(finding in ALL_IDS or finding in FAMILIES, finding)

    def test_reject_findings_are_hard(self):
        """A reject must come from a hard check: soft findings never block (plan 3.10)."""
        for path, number, _, obj in RECORDS:
            finding = obj["finding"]
            if obj["expected"] != "reject" or finding in FAMILIES:
                continue
            with self.subTest(file=path.name, line=number):
                self.assertIn(finding, HARD_IDS)

    def test_context(self):
        """context, when present, holds only ValidateContext fields with their types."""
        for path, number, _, obj in RECORDS:
            if "context" not in obj:
                continue
            with self.subTest(file=path.name, line=number):
                ctx = obj["context"]
                self.assertIsInstance(ctx, dict)
                self.assertTrue(ctx, "empty context: omit the key instead")
                for name, value in ctx.items():
                    self.assertIn(name, CONTEXT_FIELDS)
                    self.assertIsInstance(value, CONTEXT_FIELDS[name])
                    # List fields hold strings only (terms and values).
                    if isinstance(value, list):
                        self.assertTrue(value and all(isinstance(v, str) for v in value))

    def test_synthetic_rows(self):
        """Synthetic rows say so in project and file and use the key convention."""
        for path, number, _, obj in RECORDS:
            if obj["origin"] != "synthetic":
                continue
            with self.subTest(file=path.name, line=number):
                self.assertEqual(obj["project"], "synthetic")
                self.assertEqual(obj["file"], "synthetic")
                match = SYNTH_KEY_RE.match(obj["key"])
                self.assertIsNotNone(match, obj["key"])
                self.assertEqual(match.group(2), obj["expected"])

    def test_no_duplicates(self):
        """No record appears twice (same project, key, locale, English and value)."""
        seen = Counter((o["project"], o["key"], o["locale"], o["english"], o["value"]) for *_, o in RECORDS)
        self.assertEqual([k for k, n in seen.items() if n > 1], [])


class CoverageTests(unittest.TestCase):
    """The corpus covers what WS04 tasks 1 and 2 require."""

    def test_plan_seed_rows(self):
        """All 20 plan 3.12 seed rows are present: 18 rejects and 2 accepts."""
        seeds = [o for *_, o in RECORDS if o["origin"] == "plan-3.12"]
        self.assertEqual(len(seeds), 20)
        self.assertEqual(Counter(o["expected"] for o in seeds), Counter(reject=18, accept=2))

    def test_seed_accepts_need_parity_exception(self):
        """Plan 3.12 accepts are count changes allowed only by a parity exception (plan 3.8)."""
        for o in (o for *_, o in RECORDS if o["origin"] == "plan-3.12" and o["expected"] == "accept"):
            with self.subTest(english=o["english"]):
                self.assertEqual(o.get("context"), {"parity_exception": True})

    def _synthetic(self) -> set[tuple[str, str]]:
        """(check or form, verdict) pairs present among synthetic keys."""
        pairs = set()
        for *_, o in RECORDS:
            if o["origin"] == "synthetic":
                match = SYNTH_KEY_RE.match(o["key"])
                pairs.add((match.group(1), match.group(2)))
        return pairs

    def test_every_hard_id_has_reject_and_accept(self):
        """Task 2: one reject and one accept per C2 hard check id."""
        pairs = self._synthetic()
        for check in HARD_IDS:
            for verdict in ("reject", "accept"):
                with self.subTest(check=check, verdict=verdict):
                    self.assertIn((check, verdict), pairs)

    def test_every_hard_id_rejected_by_name(self):
        """Task 2 acceptance: each hard id is the exact finding of at least one reject row."""
        named = {o["finding"] for *_, o in RECORDS if o["expected"] == "reject"}
        self.assertEqual([i for i in HARD_IDS if i not in named], [])

    def test_unseen_forms(self):
        """Task 2: every form plan 3.12 names as unseen has an accept and a reject row."""
        pairs = self._synthetic()
        for form in UNSEEN_FORMS:
            for verdict in ("reject", "accept"):
                with self.subTest(form=form, verdict=verdict):
                    self.assertIn((f"form.{form}", verdict), pairs)

    def test_synthetic_check_rows_name_their_check(self):
        """A synthetic reject keyed by a check id expects exactly that id."""
        for *_, o in RECORDS:
            if o["origin"] != "synthetic" or o["expected"] != "reject":
                continue
            check = SYNTH_KEY_RE.match(o["key"]).group(1)
            # Form rows (form.<name>) state their own finding; check rows must match.
            if not check.startswith("form."):
                with self.subTest(key=o["key"]):
                    self.assertEqual(o["finding"], check)


if __name__ == "__main__":
    unittest.main()
