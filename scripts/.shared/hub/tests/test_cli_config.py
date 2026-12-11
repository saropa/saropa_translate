"""Project config loader and schema (WS07 tasks 1 and 3) on fixture configs.

Why these tests: the config decides what the audit reads and which span
differences are allowed. A parity exception without an approval date must
be refused (hub plan 3.8: allowed differences come from approved config,
never heuristics); a typo in a key must not silently disable a setting;
every problem must be reported in one error; and YAML syntax must give a
clear message while the YAML reader waits for the owner (task 1).
"""
from __future__ import annotations

import sys
from pathlib import Path

# Cache isolation first (repo rule), then the hub test environment.
_SHARED = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(_SHARED / "i18n" / "tests"))
import _isolation  # noqa: E402,F401
import _hub_env  # noqa: E402,F401  (after _isolation)

import datetime  # noqa: E402
import json  # noqa: E402
import shutil  # noqa: E402
import tempfile  # noqa: E402
import unittest  # noqa: E402

from hub import project_config  # noqa: E402
from hub.project_config import ConfigError, parse  # noqa: E402

CONFIGS = _hub_env.fixture_dir("cli") / "configs"


def fixture(name: str) -> dict:
    """One fixture config as parsed JSON."""
    return json.loads((CONFIGS / name).read_text(encoding="utf-8"))


class ValidConfigTests(unittest.TestCase):
    """Valid fixtures load into the expected shape."""

    def test_full_config(self):
        """Every field of the full fixture reaches ProjectConfig."""
        cfg = parse(fixture("valid_full.json"), "fallback")
        self.assertEqual(cfg.name, "sample_ext")
        self.assertEqual(cfg.locales, ("de", "pt-BR", "zh-Hans"))
        self.assertEqual([r.name for r in cfg.resources], ["bundle", "manifest"])
        bundle, manifest = cfg.resources
        self.assertEqual(bundle.adapter, "vscode_l10n_bundle")
        self.assertEqual(bundle.cfg["locales"], ["de", "pt-BR", "zh-Hans"])
        self.assertEqual(bundle.cfg["file_tags"], {"pt-BR": "pt-br", "zh-Hans": "zh-cn"})
        self.assertNotIn("name", bundle.cfg)
        self.assertEqual(manifest.locales, ("de",))
        self.assertEqual(manifest.profile, "nls")
        self.assertEqual(cfg.dnt_terms, ("Saropa", "VS Code"))
        self.assertEqual(cfg.register, "informal")
        self.assertIn("corruption", cfg.extra)
        (exc,) = cfg.parity_exceptions
        self.assertEqual(exc.approved_on, datetime.date(2026, 10, 15))

    def test_parity_exception_scope(self):
        """Key pattern, resource and locale scope all narrow an exception."""
        cfg = parse(fixture("valid_full.json"), "fallback")
        self.assertTrue(cfg.parity_exception("bundle", "cmd.open", "de"))
        self.assertFalse(cfg.parity_exception("bundle", "cmd.open", "pt-BR"))
        self.assertFalse(cfg.parity_exception("manifest", "cmd.open", "de"))
        self.assertFalse(cfg.parity_exception("bundle", "title", "de"))
        self.assertTrue(cfg.identical_ok("manifest", "ext.name", "de"))

    def test_minimal_config_takes_default_name(self):
        """Without ``name`` the given default (registry or folder name) is used."""
        cfg = parse(fixture("valid_minimal.json"), "my_app")
        self.assertEqual(cfg.name, "my_app")
        self.assertEqual(cfg.parity_exceptions, ())

    def test_load_reads_config_yaml_holding_json(self):
        """``config.yaml`` with JSON content loads (JSON is YAML; task 1 interim)."""
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp) / "proj" / project_config.CONFIG_DIR
            folder.mkdir(parents=True)
            shutil.copy(CONFIGS / "valid_minimal.json", folder / "config.yaml")
            cfg = project_config.load(folder.parents[1])
        self.assertEqual(cfg.name, "proj")


class AppContextTests(unittest.TestCase):
    """``context``: the product description and audience every translation request carries."""

    def test_absent_is_empty_and_set_values_are_read(self):
        """No block means "" for both (the generic wording); a block's values are trimmed and kept."""
        self.assertEqual((parse(fixture("valid_minimal.json"), "a").app_description,
                          parse(fixture("valid_minimal.json"), "a").app_audience), ("", ""))
        data = {**fixture("valid_minimal.json"), "context": {"description": " A notes app ", "audience": "Students"}}
        cfg = parse(data, "a")
        self.assertEqual((cfg.app_description, cfg.app_audience), ("A notes app", "Students"))
        # The block is read, so it is no longer an unchecked reserved key.
        self.assertNotIn("context", cfg.extra)

    def test_typos_breaks_and_long_text_refused(self):
        """An unknown key, a line break or text over the limit is refused with its place named."""
        data = {**fixture("valid_minimal.json"),
                "context": {"desciption": "x", "description": "two\nlines", "audience": "x" * 201}}
        with self.assertRaises(ConfigError) as caught:
            parse(data, "a")
        text = "\n".join(caught.exception.problems)
        for expected in ("context.desciption: unknown key", "context.description: must be text on one line",
                         "context.audience: must be text on one line, at most 200 characters"):
            self.assertIn(expected, text)


class InvalidConfigTests(unittest.TestCase):
    """Invalid fixtures raise ConfigError listing every problem."""

    def problems(self, name: str) -> list[str]:
        """The problems of one fixture (fails the test if it loads)."""
        with self.assertRaises(ConfigError) as caught:
            parse(fixture(name), "fallback")
        return caught.exception.problems

    def test_parity_exception_needs_approval_date(self):
        """Acceptance: an exception without approved_on is refused, naming the field."""
        problems = self.problems("invalid_parity_no_date.json")
        self.assertEqual(problems, [("parity_exceptions[0].approved_on: required (the date the owner approved "
                                     "the exception)")])

    def test_every_problem_is_reported_at_once(self):
        """One error lists schema, typo key, locale, adapter, name, scope and date problems."""
        text = "\n".join(self.problems("invalid_many.json"))
        for expected in ("schema: must be 'project-config.v1'", "parity_exception: unknown key",
                         "locales[1]: 'FR' is listed twice", "locales[2]: 'en' is the source",
                         "locales[3]: 'not a tag' is not a locale tag", "resources[0].adapter: 'po'",
                         "resources[1].name: 'app' is used twice", "resources[1].locales: ja not in the project",
                         "parity_exceptions[0].approved_on: '2026-02-30' is not a real date",
                         "parity_exceptions[0].resource: 'nope' is not a resource name",
                         "dnt_terms: must be a list"):
            self.assertIn(expected, text)

    def test_no_resources(self):
        """A config with nothing to audit is refused."""
        with self.assertRaises(ConfigError) as caught:
            parse({"schema": project_config.SCHEMA, "locales": ["fr"], "resources": []}, "x")
        self.assertIn("resources: must be a non-empty list", caught.exception.problems)

    def test_yaml_syntax_names_the_pending_decision(self):
        """YAML that is not JSON gives a message about the YAML reader, not a bare parse error."""
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp) / project_config.CONFIG_DIR
            folder.mkdir(parents=True)
            shutil.copy(CONFIGS / "invalid_yaml.yaml", folder / "config.yaml")
            with self.assertRaises(ConfigError) as caught:
                project_config.load(Path(tmp))
        self.assertIn("YAML reader", str(caught.exception))
        self.assertNotIn(tmp, str(caught.exception))

    def test_missing_config(self):
        """A folder without .saropa/translate/config.* is refused with the expected names."""
        with tempfile.TemporaryDirectory() as tmp, self.assertRaises(ConfigError) as caught:
            project_config.load(Path(tmp))
        self.assertIn("config.yaml", str(caught.exception))

    def test_list_and_non_object_parts(self):
        """Wrong container types are problems, not crashes."""
        bad = {"schema": project_config.SCHEMA, "locales": "fr", "resources": ["arb"],
               "parity_exceptions": {}, "identical_allowed": [{}], "register": ""}
        with self.assertRaises(ConfigError) as caught:
            parse(bad, "x")
        text = "\n".join(caught.exception.problems)
        for expected in ("locales: must be a list", "resources[0]: must be an object",
                         "parity_exceptions: must be a list", "identical_allowed[0].key", "register:"):
            self.assertIn(expected, text)


if __name__ == "__main__":
    unittest.main()
