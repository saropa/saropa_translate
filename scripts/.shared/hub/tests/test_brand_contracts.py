"""The brand contract documents name the same schema ids the code prints and stores.

Why this test: the screen refuses a document whose ``schema`` it does not know, so a rename in code that the
contract (and the extension) did not follow breaks the Brand words page silently. The ids are constants in the code
(one source); the contract files and the extension's reader must carry exactly those strings.
"""
from __future__ import annotations

import re
import sys
import unittest
from pathlib import Path

# Cache isolation first (repo rule), then the hub test environment.
_SHARED = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(_SHARED / "i18n" / "tests"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import _isolation  # noqa: E402,F401
import _hub_env  # noqa: E402,F401  (after _isolation)

from hub.cli import brands  # noqa: E402
from hub.health import brand_suggest  # noqa: E402
from hub.spans import brand_list, brand_view  # noqa: E402

_REPO = _SHARED.parents[1]
_CONTRACTS = _REPO / "docs" / "contracts"

# (contract file, schema id constant in code). The constants are the single source.
_CASES = (
    ("brand-list.v1.md", brand_list.SCHEMA),
    ("brand-list-view.v1.md", brand_view.VIEW_SCHEMA),
    ("brand-change.v1.md", brands.CHANGE_SCHEMA),
    ("brand-suggestions.v1.md", brand_suggest.SCHEMA),
)


class BrandContractTests(unittest.TestCase):
    """Each contract exists, is titled by its id, and every brand id in its text is a real constant."""

    def test_each_contract_is_titled_by_the_schema_id_in_code(self) -> None:
        """The first line is the id in code, and the file name is that id."""
        for filename, schema in _CASES:
            with self.subTest(schema=schema):
                path = _CONTRACTS / filename
                self.assertTrue(path.is_file(), f"missing contract {filename}")
                self.assertEqual(filename, f"{schema}.md")
                self.assertEqual(path.read_text(encoding="utf-8").splitlines()[0], f"# `{schema}`")

    def test_every_brand_id_in_a_contract_is_a_code_constant(self) -> None:
        """No contract mentions a brand schema id the code does not define (a typo or a stale rename)."""
        known = {schema for _, schema in _CASES}
        for filename, _ in _CASES:
            text = (_CONTRACTS / filename).read_text(encoding="utf-8")
            for found in set(re.findall(r"`(brand-[a-z-]+\.v\d+)`", text)):
                with self.subTest(file=filename, found=found):
                    self.assertIn(found, known)

    def test_extension_reader_checks_the_same_ids(self) -> None:
        """The extension's reader tests for the ids of the code (view, suggestions, change)."""
        brands_ts = (_REPO / "extension" / "src" / "checks" / "kinds" / "brands.ts").read_text(encoding="utf-8")
        screen_ts = (_REPO / "extension" / "src" / "screens" / "tabs" / "brandWords.ts").read_text(encoding="utf-8")
        for schema, text in ((brand_view.VIEW_SCHEMA, brands_ts), (brand_suggest.SCHEMA, brands_ts),
                             (brands.CHANGE_SCHEMA, screen_ts)):
            with self.subTest(schema=schema):
                self.assertIn(f'"{schema}"', text)

    def test_contracts_are_listed_in_the_index_and_state_the_storage_facts(self) -> None:
        """The index names each contract; the storage contract names the file, its sections and the merge order."""
        index = (_CONTRACTS / "README.md").read_text(encoding="utf-8")
        for filename, _ in _CASES:
            self.assertIn(filename, index)
        stored = (_CONTRACTS / "brand-list.v1.md").read_text(encoding="utf-8")
        self.assertIn(brand_list.STATE_FILE, stored)
        for section in ("accepted", "rejected", "switched_off"):
            self.assertIn(f"`{section}`", stored)
        self.assertIn("Merge order", stored)


if __name__ == "__main__":
    unittest.main()
