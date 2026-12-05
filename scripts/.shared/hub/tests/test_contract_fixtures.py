"""The screen fixtures agree with the contracts in ``docs/contracts/``.

Why: the screens are built and screenshot-tested from these files before the
commands exist. A fixture whose counts do not add up, or that names a reason
the catalog does not have, would be copied into 21 packages.
"""
from __future__ import annotations

import sys
from pathlib import Path

# Cache isolation first (repo rule), then the hub test environment.
_SHARED = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(_SHARED / "i18n" / "tests"))
import _isolation  # noqa: E402,F401
import _hub_env  # noqa: E402,F401  (after _isolation)

import hashlib  # noqa: E402
import json  # noqa: E402
import re  # noqa: E402
import unittest  # noqa: E402

from hub.l10n.catalog import load_locale  # noqa: E402
from hub.report.numbers import floor_share  # noqa: E402
from hub.validate import CHECKS  # noqa: E402

FIXTURES = _hub_env.REPO / "extension" / "test" / "fixtures" / "screens"
CONTRACTS = _hub_env.REPO / "docs" / "contracts"
# The separator of the id recipe in project-check.v1.md and repair.v1.md.
SEP = "\x1f"
# Reason areas of the commands added with these contracts; their keys are in the hub catalog.
NEW_AREAS = ("health", "repair", "render", "lookup", "projconf", "guard", "issues")
KINDS = ("placeholder_changed", "plural_broken", "markup_broken", "english_left", "garbage", "brand_changed",
         "script_wrong", "missing", "unused")


def load(name: str):
    """One fixture."""
    return json.loads((FIXTURES / name).read_text(encoding="utf-8"))


def ident(prefix: str, *parts: str) -> str:
    """The documented problem and repair id."""
    return prefix + hashlib.sha256(SEP.join(parts).encode("utf-8")).hexdigest()[:16]


def walk(value):
    """Every object inside *value*."""
    if isinstance(value, dict):
        yield value
        for child in value.values():
            yield from walk(child)
    elif isinstance(value, list):
        for child in value:
            yield from walk(child)


class FixtureTests(unittest.TestCase):
    """Fixtures against the written rules."""

    def test_all_parse_and_are_named_in_a_contract(self):
        """Every fixture is JSON, and a contract names it (by full name or by its suffix)."""
        docs = "\n".join(p.read_text(encoding="utf-8") for p in CONTRACTS.glob("*.md"))
        for path in sorted(FIXTURES.glob("*.json")):
            with self.subTest(fixture=path.name):
                load(path.name)
                # Contracts list a family once in full, then ".case.json" for the rest.
                short = "`." + path.name.split(".", 1)[1] + "`"
                self.assertTrue(path.name in docs or short in docs)

    def test_every_fixture_a_contract_names_exists(self):
        """A full fixture name in a contract is a file."""
        for doc in sorted(CONTRACTS.glob("*.md")):
            text = doc.read_text(encoding="utf-8")
            for block in text.split("## Fixtures")[1:]:
                for name in re.findall(r"`([a-z][a-z0-9.-]*\.json)`", block):
                    with self.subTest(doc=doc.name, name=name):
                        self.assertTrue((FIXTURES / name).is_file())

    def test_reason_keys_are_in_the_catalog(self):
        """Every reason_key of the six new areas has English text, and the text matches."""
        english, problems = load_locale("en")
        self.assertEqual(problems, [])
        for path in sorted(FIXTURES.glob("*.json")):
            for obj in walk(load(path.name)):
                key = obj.get("reason_key")
                if key is None or key.split(".")[0] not in NEW_AREAS:
                    continue
                with self.subTest(fixture=path.name, key=key):
                    self.assertIn(key, english)
                    # "line" has two meanings. In a settings-file error (project-config.v1) it is the
                    # damaged file's line number and always travels with "column"; both count from 1.
                    # Comparing that number with catalog text was the bug, so check it as a position.
                    position = "column" in obj
                    if position:
                        for field in ("line", "column"):
                            self.assertIs(type(obj.get(field)), int, field)
                            self.assertGreaterEqual(obj[field], 1, field)
                    # "reason", and a "line" that is not a position, are that catalog text when present.
                    for field in ("reason",) if position else ("reason", "line"):
                        if field in obj:
                            self.assertEqual(obj[field], english[key])

    def test_project_check_counts_add_up(self):
        """Per language and in total, as project-check.v1.md states; ids follow the recipe."""
        for path in sorted(FIXTURES.glob("project-check.*.json")):
            doc = load(path.name)
            with self.subTest(fixture=path.name):
                self.assertEqual(doc["schema"], "project-check.v1")
                for lang in doc["languages"]:
                    parts = ("clean", "warnings", "broken", "missing", "english_fallback")
                    self.assertEqual(sum(lang[p] for p in parts), lang["total"])
                    self.assertGreaterEqual(lang["clean"], 0)
                    self.assertEqual(lang["clean_pct"], floor_share(lang["clean"], lang["total"]))
                for name in ("broken", "warnings", "missing"):
                    self.assertEqual(doc["totals"][name], sum(lang[name] for lang in doc["languages"]))
                for group in doc["groups"]:
                    self.assertIn(group["kind"], KINDS)
                    self.assertTrue(set(group["checks"]) <= set(CHECKS))
                per_severity: dict[str, int] = {}
                for row in doc["problems"]:
                    self.assertEqual(row["id"], ident("p-", row["resource"], row["key"], row["locale"], row["kind"]))
                    self.assertTrue(set(row["checks"]) <= set(CHECKS))
                    per_severity[row["severity"]] = per_severity.get(row["severity"], 0) + 1
                # The documented limit.
                self.assertTrue(all(count <= 500 for count in per_severity.values()))
                ids = [row["id"] for row in doc["problems"]]
                self.assertEqual(len(ids), len(set(ids)))

    def test_repair_ids_and_highlights(self):
        """Repair ids follow the recipe and highlights are ranges inside the text, in UTF-16 units."""
        for name in ("repair.ok.json", "repair.large.json"):
            for item in load(name)["repairs"]:
                with self.subTest(fixture=name, key=item["key"]):
                    self.assertEqual(item["id"], ident("r-", item["problem_id"], item["kind"], item["after"]))
                    for side in ("before", "after"):
                        units = len(item[side].encode("utf-16-le")) // 2
                        for start, end in item["highlight"][side]:
                            self.assertTrue(0 <= start < end <= units)

    def test_repairs_point_at_problems_of_the_check(self):
        """The ok repair and the ok check describe the same project: shared texts share problem ids."""
        problems = {row["id"] for row in load("project-check.ok.json")["problems"]}
        repaired = {item["problem_id"] for item in load("repair.ok.json")["repairs"]}
        self.assertTrue(repaired & problems)

    def test_progress_fixture_lines(self):
        """Progress lines parse; other lines are left as ordinary text."""
        lines = load("progress.health.json")
        records = [json.loads(x.split(": ", 1)[1]) for x in lines if x.startswith("saropa-progress: ")]
        self.assertLess(len(records), len(lines))
        self.assertTrue(all(r["v"] == 1 and "label" in r and "step" in r for r in records))


if __name__ == "__main__":
    unittest.main()
