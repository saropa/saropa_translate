"""``site`` subcommand and the German test run (``hub/cli/site.py``, ``hub/site/test_run.py``).

Why these tests: the site commands write a website's pages and catalogs, so the rules are pinned on a synthetic
site in a temp folder (never the real saropa.com): reads write nothing, ``--apply`` is refused for a project the
owner did not approve, the scope choice goes through ``projconf`` and reaches the html_tm adapter, the test run
only HANDS OVER its command (it starts nothing and never carries the owner go-ahead), and its verdict judges the
memory afterward with a reason a person can act on.
"""
from __future__ import annotations

import contextlib
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path

# Cache isolation first (repo rule), then the hub test environment.
_SHARED = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(_SHARED / "i18n" / "tests"))
import _isolation  # noqa: E402,F401
import _hub_env  # noqa: E402,F401  (after _isolation)

from hub import cli  # noqa: E402
from hub.site import keys  # noqa: E402

ENGLISH = ["Welcome home", "Brand new text", "Second line"]
SITE_BLOCK = {
    "catalog_dir": "i18n/catalogs", "tm_dir": "i18n/tm", "site_base": "https://example.test",
    "pages": {"index": "", "about": "about"}, "generated_stems": ["articles-generated"],
    "scope": {"default_exclude": ["articles-generated"]}, "hard_excluded": ["terms"],
}


def _json(path: Path, data: object) -> None:
    """Write JSON, creating folders."""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")


class SiteCliTests(unittest.TestCase):
    """A registered, approved synthetic site; the CLI runs in English against a temp hub folder."""

    approved = True

    def setUp(self) -> None:
        """Make the project (pages, catalogs, one German memory) and its registry."""
        self._tmp = tempfile.TemporaryDirectory(prefix="saropa_site_cli_")
        base = Path(self._tmp.name)
        self.hub, self.root = base / "hub", base / "site"
        self.hub.mkdir()
        (self.root / "wwwroot").mkdir(parents=True)
        (self.root / "wwwroot" / "index.html").write_text("<html><body><h1>Welcome home</h1></body></html>", encoding="utf-8")
        (self.root / "wwwroot" / "about.html").write_text("<html><body><p>Brand new text</p></body></html>", encoding="utf-8")
        self.keys = [keys.make_key(e) for e in ENGLISH]
        _json(self.root / "i18n/catalogs/index.en.json", {self.keys[0]: ENGLISH[0], self.keys[2]: ENGLISH[2]})
        _json(self.root / "i18n/catalogs/about.en.json", {self.keys[1]: ENGLISH[1]})
        _json(self.root / "i18n/catalogs/articles-generated.en.json", {"aaaaaaaaaaaa": "Article text"})
        _json(self.root / "i18n/tm/de.json", {self.keys[0]: "Willkommen zu Hause"})
        _json(self.root / ".saropa/translate/config.yaml", {
            "schema": "project-config.v1", "name": "site", "locales": ["de"],
            "resources": [{"name": "site", "adapter": "html_tm", "catalogs": ["i18n/catalogs/*.en.json"],
                           "pattern": "i18n/tm/{file_tag}.json"}],
            "site": SITE_BLOCK})
        _json(self.hub / "registry.json", {"schema": "registry.v1", "projects": {
            "site": {"path": str(self.root), "migration_approved": self.approved}}})

    def tearDown(self) -> None:
        """Remove the temp folders."""
        self._tmp.cleanup()

    def site(self, *argv: str) -> tuple[int, dict, str]:
        """``site site ...`` with ``--json``; returns (exit code, document, stderr)."""
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            try:
                code = cli.main(["--ui-locale", "en", "--settings-dir", str(self.hub), "site", "site", *argv, "--json"])
            except SystemExit as exc:
                code = int(exc.code or 0)
        text = out.getvalue().strip()
        return code, (json.loads(text) if text.startswith("{") else {}), err.getvalue()

    def test_status_lists_every_catalog_and_the_default_scope(self) -> None:
        """Status is read only and shows the catalog the default scope leaves out."""
        code, doc, _ = self.site("status")
        self.assertEqual(code, 0)
        by = {row["stem"]: row for row in doc["catalogs"]}
        self.assertTrue(by["index"]["in_scope"])
        self.assertFalse(by["articles-generated"]["in_scope"])
        self.assertEqual(by["index"]["texts"], 2)

    def test_gate_names_the_bar_and_the_next_step(self) -> None:
        """German has 1 of 3 texts, so it is below the bar and its sentence says so."""
        code, doc, _ = self.site("gate", "--locale", "de")
        self.assertEqual(code, 0)
        row = doc["gate"][0]
        self.assertFalse(row["ships"])
        self.assertTrue(row["message"])

    def test_extract_without_apply_writes_nothing(self) -> None:
        """A plan reports the change and leaves the catalog file byte-identical."""
        path = self.root / "i18n/catalogs/index.en.json"
        before = path.read_bytes()
        code, doc, _ = self.site("extract", "--catalog", "index")
        self.assertEqual(code, 0)
        self.assertEqual(path.read_bytes(), before)
        self.assertEqual(doc["written"], [])

    def test_test_run_hands_over_the_command_and_starts_nothing(self) -> None:
        """The plan picks German's missing texts, names them, and the command is text only."""
        code, doc, _ = self.site("test_run", "--catalog", "index", "--count", "5")
        self.assertEqual(code, 0)
        self.assertTrue(doc["never_started"])
        self.assertEqual(doc["samples"], [{"key": self.keys[2], "english": ENGLISH[2]}])
        self.assertIn("run site --locale de --key " + self.keys[2], doc["command"])
        # The go-ahead appears only as the line the owner types; this process never carries it.
        import os
        self.assertNotIn("SAROPA_TRANSLATE_OWNER_GO", os.environ)

    def test_test_run_verify_says_what_to_do_for_each_failure(self) -> None:
        """Nothing written yet: the text fails with the missing reason; after a good value it passes."""
        key = self.keys[2]
        code, doc, _ = self.site("test_run", "--catalog", "index", "--verify", "--key", key)
        self.assertEqual(code, 0)
        self.assertFalse(doc["verdict"]["passed"])
        self.assertIn("no translation", doc["verdict"]["checks"][0]["reason"])
        _json(self.root / "i18n/tm/de.json", {self.keys[0]: "Willkommen", key: "Zweite Zeile"})
        _, doc, _ = self.site("test_run", "--catalog", "index", "--verify", "--key", key)
        self.assertTrue(doc["verdict"]["passed"])
        # The same text left unchanged is the English text again: it fails with its own reason.
        _json(self.root / "i18n/tm/de.json", {key: ENGLISH[2]})
        _, doc, _ = self.site("test_run", "--catalog", "index", "--verify", "--key", key)
        self.assertFalse(doc["verdict"]["passed"])
        self.assertIn("English text unchanged", doc["verdict"]["checks"][0]["reason"])

    def test_verify_without_keys_is_refused_in_plain_words(self) -> None:
        """Judging needs the plan's texts; the sentence says how to name them."""
        code, doc, _ = self.site("test_run", "--verify")
        self.assertEqual(code, 1)
        self.assertIn("--key", doc["refused"])

    def test_scope_set_writes_through_projconf_and_reaches_the_adapter(self) -> None:
        """The choice is stored as the resource's exclude list; the adapter then skips that catalog."""
        code, doc, _ = self.site("scope", "--set", "articles-generated")
        self.assertEqual(code, 0, doc)
        self.assertEqual(doc["skipped"], ["articles-generated"])
        config = json.loads((self.root / ".saropa/translate/config.yaml").read_text(encoding="utf-8"))
        self.assertEqual(config["resources"][0]["exclude_catalogs"], ["articles-generated"])
        # An empty value clears it again.
        code, doc, _ = self.site("scope", "--set", "")
        self.assertEqual(doc["skipped"], [])

    def test_hard_excluded_stem_is_refused_in_plain_words(self) -> None:
        """A catalog the site never translates is refused with a sentence, not a traceback."""
        code, doc, err = self.site("extract", "--catalog", "terms")
        self.assertEqual(code, 1)
        self.assertIn("refused", doc)


class UnapprovedProjectTests(SiteCliTests):
    """The same site, but its changes were not approved: every write is refused with the reason."""

    approved = False

    def test_apply_is_refused(self) -> None:
        """``--apply`` writes nothing and says how to allow changes."""
        code, doc, _ = self.site("extract", "--catalog", "index", "--apply")
        self.assertEqual(code, 1)
        self.assertIn("refused", doc)

    # The inherited tests that write are replaced by this class's own rule above.
    test_scope_set_writes_through_projconf_and_reaches_the_adapter = None


class NoSiteBlockTests(unittest.TestCase):
    """An app project: valid config, no ``site`` block. That is a normal state, not a failure."""

    approved = True
    # Borrow the fixture and the runner of the site tests without inheriting (and rerunning) their test methods.
    setUp = SiteCliTests.setUp
    tearDown = SiteCliTests.tearDown
    site = SiteCliTests.site

    def _drop_site_block(self) -> None:
        """Rewrite the project's config without its site block (what an app project has)."""
        path = self.root / ".saropa/translate/config.yaml"
        config = json.loads(path.read_text(encoding="utf-8"))
        del config["site"]
        _json(path, config)

    def test_status_reports_not_applicable_with_exit_zero(self) -> None:
        """Status answers "no website" as a result: exit 0, a distinct status and the fields to add, no error."""
        self._drop_site_block()
        code, doc, err = self.site("status")
        self.assertEqual(code, 0)
        self.assertEqual(doc["status"], "not_applicable")
        self.assertNotIn("refused", doc)
        self.assertEqual(err, "")
        for field in ("site.site_base", "site.catalog_dir", "site.tm_dir", "site.pages"):
            self.assertIn(field, doc["message"])

    def test_other_actions_name_the_fields_to_add(self) -> None:
        """Any other action cannot work without a site: refused, naming each field and where to add it."""
        self._drop_site_block()
        code, doc, _ = self.site("gate")
        # 2: the project's settings cannot serve this action (the same code as other bad settings).
        self.assertEqual(code, 2)
        for field in ("site.site_base", "site.catalog_dir", "site.tm_dir", "site.pages"):
            self.assertIn(field, doc["refused"])
        self.assertIn("config.yaml", doc["refused"])


if __name__ == "__main__":
    unittest.main()
