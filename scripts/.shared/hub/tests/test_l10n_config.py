"""Tests for this repository's own ``.saropa/translate/config.yaml`` (WS21 task 2, ruling R29).

Why: the hub is its own first consumer, so its config must name every one
of its catalog sets and an audit must run on it. The audit runs on a temp
copy of the config and the English catalogs (contributor rule 3: never on
the real catalog files), with a French fixture added to prove the counts
and findings flow through. The dashboard (WS08) and extension (WS13)
catalog sets are not written yet; once their English files exist they
must be listed too, so the test checks each set that exists.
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

from hub import project_config  # noqa: E402
from hub.audit import run as audit_run  # noqa: E402
from hub.l10n import DEFAULT_ROOT  # noqa: E402
from hub.settings import fields  # noqa: E402

# The repository root: tests/ -> hub -> .shared -> scripts -> root.
REPO = Path(__file__).resolve().parents[4]
CONFIG = REPO / ".saropa/translate" / "config.yaml"
# Catalog sets of the other two UIs (WS21 proposal table); English source files.
OTHER_SETS = {"dashboard/strings.en.json": "web_json",
              "extension/package.nls.json": "vscode_nls",
              "extension/l10n/bundle.l10n.json": "vscode_l10n_bundle"}
# Per-area dashboard catalogs (contract C-E): every one found must be listed too.
FRAGMENTS = sorted(p.relative_to(REPO).as_posix() for p in (REPO / "dashboard" / "strings").glob("*.en.json"))


def _english_areas() -> list[str]:
    """Area names of the hub's English catalogs (``locales/en/<area>.json``)."""
    return sorted(p.stem for p in (DEFAULT_ROOT / "en").glob("*.json"))


class ConfigShapeTests(unittest.TestCase):
    """The committed config parses and names every catalog set that exists."""

    def setUp(self):
        """Parse the committed file once per test (read only, no audit on it)."""
        self.config = project_config.parse(json.loads(CONFIG.read_text(encoding="utf-8")),
                                           "saropa_translate", label="config.yaml")

    def test_schema_and_name(self):
        """The schema WS07 reads, and the project name used in C5."""
        self.assertEqual(self.config.name, "saropa_translate")

    def test_locales_match_settings_default(self):
        """The default language list (C15, French first per WS21) leads the project's locales; Arabic follows."""
        default = fields.default(fields.SHARED, "languages")
        self.assertEqual(default, ["fr"])
        # The hub-wide default is where a new setup starts; this project's own list grows over time
        # (config.yaml is the single source of truth), so the test pins only the lead and uniqueness
        # instead of a hard-coded full list that goes stale on every added language.
        locales = list(self.config.locales)
        self.assertEqual(len(locales), len(set(locales)), "duplicate locale in config.yaml")
        self.assertEqual(list(self.config.locales[:len(default)]), default)

    def test_every_hub_area_is_a_resource(self):
        """A new area file (WS09 ``write``, WS10 ``engine``, ...) must get a resource entry."""
        listed = {Path(r.cfg["source"]).as_posix() for r in self.config.resources}
        base = DEFAULT_ROOT.relative_to(REPO).as_posix()
        for area in _english_areas():
            with self.subTest(area=area):
                self.assertIn(f"{base}/en/{area}.json", listed,
                              f"add a resource for {area}.json to .saropa/translate/config.yaml")

    def test_every_resource_source_exists(self):
        """A listed English file that is missing would stop the audit."""
        for resource in self.config.resources:
            with self.subTest(resource=resource.name):
                self.assertTrue((REPO / resource.cfg["source"]).is_file())

    def test_dashboard_and_extension_sets_once_they_exist(self):
        """WS08 and WS13 catalogs join the config when their English files land."""
        listed = {(r.cfg["source"], r.adapter) for r in self.config.resources}
        for source, adapter in OTHER_SETS.items():
            # Not written yet: nothing to list (the audit would stop on a missing source).
            if not (REPO / source).is_file():
                continue
            with self.subTest(source=source):
                self.assertIn((source, adapter), listed)


    def test_every_dashboard_fragment_is_a_resource(self):
        """A screen's own string file is translated only when the config names it."""
        listed = {r.cfg["source"]: (r.adapter, r.cfg["pattern"]) for r in self.config.resources}
        self.assertTrue(FRAGMENTS)
        for source in FRAGMENTS:
            with self.subTest(source=source):
                # The pattern must give <area>.<tag>.json, the name the loaders read.
                pattern = source.replace(".en.json", ".{file_tag}.json")
                self.assertEqual(listed.get(source), ("web_json", pattern))


class AuditOnOwnCatalogsTests(unittest.TestCase):
    """``audit`` runs on a temp copy of this repository's config and catalogs."""

    def setUp(self):
        """Copy the config and the English catalogs into a temp project root."""
        self._tmp = tempfile.TemporaryDirectory(prefix="saropa_l10n_config_test_")
        self.root = Path(self._tmp.name)
        (self.root / ".saropa/translate").mkdir(parents=True)
        shutil.copy(CONFIG, self.root / ".saropa/translate" / "config.yaml")
        target = self.root / DEFAULT_ROOT.relative_to(REPO) / "en"
        shutil.copytree(DEFAULT_ROOT / "en", target)
        self.locales = target.parent
        # The other catalog sets the config lists (dashboard, extension), when they exist.
        self.others = [s for s in OTHER_SETS if (REPO / s).is_file()] + FRAGMENTS
        for source in self.others:
            (self.root / source).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy(REPO / source, self.root / source)

    def tearDown(self):
        """Remove the temp project."""
        self._tmp.cleanup()

    def _audit(self) -> dict:
        """Load the copied config and audit it, as ``audit saropa_translate`` does."""
        config = project_config.load(self.root, "saropa_translate")
        block = audit_run.audit_project(self.root, config)
        # The full C5 document must pass the contract check too.
        audit_run.build([block], generated_at="2026-11-29T00:00:00Z")
        return block

    def _english_count(self) -> int:
        """Keys over every English area file and every other English catalog copied in."""
        files = [*(self.locales / "en").glob("*.json"), *(self.root / s for s in self.others)]
        return sum(len(json.loads(p.read_text(encoding="utf-8"))) for p in files)

    def test_english_only_copy_every_key_missing(self):
        """With no translated file copied in, every key is missing in every locale, one config finding per file."""
        block = self._audit()
        rows = {r["locale"]: r for r in block["locales"]}
        locales = project_config.load(self.root, "saropa_translate").locales
        self.assertEqual(sorted(rows), sorted(locales))
        for locale in locales:
            with self.subTest(locale=locale):
                self.assertEqual(rows[locale]["total"], self._english_count())
                self.assertEqual(rows[locale]["missing"], rows[locale]["total"])
        missing = [f for f in block["config_findings"] if f["rule_id"] == audit_run.MISSING_FILE_RULE]
        # One finding per absent file: every English file, once per configured locale.
        self.assertEqual(len(missing), (len(_english_areas()) + len(self.others)) * len(locales))
        self.assertEqual(block["findings"], [])

    def test_french_fixture_counts_and_findings(self):
        """A French cli file with one good value and one dropped placeholder: one hard finding."""
        english = json.loads((self.locales / "en" / "cli.json").read_text(encoding="utf-8"))
        with_param = next(k for k, v in english.items() if "{" in v)
        # A plain value without placeholders or do-not-translate terms, so the
        # fixture text below is clean for every validator.
        plain = next(k for k, v in english.items() if "{" not in v and "Saropa" not in v and "Ollama" not in v)
        french = {plain: "Texte traduit pour le test.", with_param: "Valeur sans espace réservé."}
        (self.locales / "fr").mkdir()
        (self.locales / "fr" / "cli.json").write_text(json.dumps(french, ensure_ascii=False), encoding="utf-8")
        block = self._audit()
        row = {r["locale"]: r for r in block["locales"]}["fr"]
        self.assertEqual(row["missing"], row["total"] - 2)
        keys = {f["key"] for f in block["findings"] if f["severity"] == "hard"}
        self.assertEqual(keys, {with_param})


if __name__ == "__main__":
    unittest.main()
