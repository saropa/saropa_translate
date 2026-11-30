"""Rule-made English variants written through commit_value (WS24 tasks 2-4).

A synthetic ``vscode_l10n_bundle`` project in a temp folder (WS09's
``write_project`` builder) gets en-GB and en-CA in its ``locales``; the
tests check the plan is sparse, values go through the write path with
provenance tier ``rule``, human values are never overwritten, and the
``english_variants`` config block is validated. Expected regional text
comes from ``fixtures/variants/cases.json`` (US spelling gate).
"""
from __future__ import annotations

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

sys.path.insert(0, str(_hub_env.fixture_dir("write")))
import write_project as wp  # noqa: E402

from hub.cli import variants as variants_cli  # noqa: E402
from hub.l10n import configure  # noqa: E402
from hub.memory.provenance import locale_file  # noqa: E402
from hub.project_config import ConfigError, parse  # noqa: E402
from hub.variants import generate  # noqa: E402
from hub.write.commit import ProjectRef, RefusedWrite, end_run  # noqa: E402
from hub.write.create import create_locale_file, empty_catalog  # noqa: E402

PROJECT = json.loads((_hub_env.fixture_dir("variants") / "cases.json").read_text(encoding="utf-8"))["project"]
ENGLISH = PROJECT["english"]


def set_variants(project: ProjectRef, block: dict) -> ProjectRef:
    """The project reloaded with *block* as its ``english_variants`` config."""
    path = Path(project.root) / ".saropa-translate" / "config.json"
    cfg = json.loads(path.read_text(encoding="utf-8"))
    cfg["english_variants"] = block
    path.write_text(json.dumps(cfg, indent=2), encoding="utf-8")
    return ProjectRef.load(project.root, project.name, project.backup_root)


class PlanTests(unittest.TestCase):
    """What the rules want, before anything is written."""

    def setUp(self):
        """A project with US English, German and two empty variant files."""
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name)
        self.project = wp.make_project(self.tmp, ENGLISH, {"de": {}, "en-GB": {}, "en-CA": {}})

    def tearDown(self):
        """Remove the temp folder."""
        self._tmp.cleanup()

    def test_only_variant_locales_and_sparse(self):
        """German is not rule-made; only keys whose respelling differs are planned."""
        plan = generate.plan_variants(self.project)
        self.assertEqual(plan.locales, ("en-GB", "en-CA"))
        got = {(w.locale, w.key): w.value for w in plan.writes}
        self.assertEqual(got[("en-GB", "title")], PROJECT["en-GB"]["title"])
        self.assertEqual(got[("en-CA", "units")], PROJECT["en-CA"]["units"])
        # "{n} items" has nothing to respell; "Labor Day" is a protected phrase.
        self.assertNotIn(("en-GB", "count"), got)
        self.assertNotIn(("en-GB", "holiday"), got)
        self.assertGreater(plan.same_as_us, 0)

    def test_only_narrows(self):
        """--locale picks one variant, in any casing."""
        self.assertEqual(generate.plan_variants(self.project, ["en_gb"]).locales, ("en-GB",))

    def test_keep_us_keys_and_phrases(self):
        """Config keeps a key in US spelling and protects a phrase."""
        project = set_variants(self.project, {"keep_us_keys": ["bra*"], "protected_phrases": ["kilometers"]})
        plan = generate.plan_variants(project, ["en-GB"])
        keys = {w.key for w in plan.writes}
        self.assertNotIn("brand", keys)
        self.assertNotIn("units", keys)
        self.assertEqual(plan.kept_us, 1)

    def test_disabled(self):
        """enabled false: no locale is rule-made, so nothing is planned."""
        project = set_variants(self.project, {"enabled": False})
        self.assertEqual(generate.plan_variants(project).locales, ())

    def test_missing_file_reported(self):
        """A configured variant without a file is reported, not created."""
        project = wp.make_project(self.tmp / "b", ENGLISH, {"en-GB": None})
        plan = generate.plan_variants(project)
        self.assertEqual(plan.missing_files, [(wp.ref("en-GB").path, "en-GB")])
        self.assertEqual(plan.writes, [])


class ApplyTests(unittest.TestCase):
    """Writes go through commit_value."""

    def setUp(self):
        """A project with an owner value already in en-GB."""
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name)
        self.project = wp.make_project(self.tmp, ENGLISH, {"en-GB": {}})

    def tearDown(self):
        """Remove the temp folder."""
        self._tmp.cleanup()

    def apply(self):
        """Plan and apply once; returns the ApplyResult."""
        result = generate.apply_plan(self.project, generate.plan_variants(self.project), "variants-test")
        self.assertTrue(end_run("variants-test").ok)
        return result

    def test_written_with_rule_provenance_then_idempotent(self):
        """Values land in the file with tier rule; a second run writes nothing."""
        result = self.apply()
        self.assertEqual(result.refused, [])
        values = wp.locale_values(self.project, "en-GB")
        self.assertEqual(values["title"], PROJECT["en-GB"]["title"])
        self.assertNotIn("count", values)
        records = [json.loads(line) for line in
                   locale_file(self.project.root, "en-GB").read_text(encoding="utf-8").splitlines() if line.strip()]
        self.assertTrue(records)
        self.assertTrue(all(r["tier"] == "rule" and r["engine"] == generate.ENGINE for r in records), records[0])
        again = generate.plan_variants(self.project)
        self.assertEqual(again.writes, [])
        self.assertEqual(again.unchanged, result.written)

    def test_source_never_written(self):
        """The US English file keeps its bytes."""
        before = (self.project.root / wp.SOURCE).read_bytes()
        self.apply()
        self.assertEqual((self.project.root / wp.SOURCE).read_bytes(), before)

    def test_owner_value_not_overwritten(self):
        """A value the owner set is protected: the rule write is refused and reported."""
        from hub.write.commit import commit_value  # noqa: PLC0415
        commit_value(self.project, wp.ref("en-GB"), "title", "en-GB", "My picks", wp.owner(), run_id="owner-1")
        end_run("owner-1")
        result = self.apply()
        self.assertEqual(wp.locale_values(self.project, "en-GB")["title"], "My picks")
        self.assertTrue(any(k == "title" and "protected" in r for _p, k, _l, r in result.refused), result.refused)

    def test_stale_value_reported(self):
        """A value the rules no longer make is reported and left in place."""
        self.apply()
        project = set_variants(self.project, {"keep_us_keys": ["title"]})
        plan = generate.plan_variants(project)
        self.assertIn((wp.ref("en-GB").path, "title", "en-GB"), plan.stale)


class CreateTests(unittest.TestCase):
    """The write path's explicit create step for a missing variant file."""

    def setUp(self):
        """A project whose en-GB file does not exist yet."""
        self._tmp = tempfile.TemporaryDirectory()
        self.project = wp.make_project(Path(self._tmp.name), ENGLISH, {"en-GB": None})

    def tearDown(self):
        """Remove the temp folder."""
        self._tmp.cleanup()

    def test_create_then_fill(self):
        """create_missing makes an empty catalog; a new plan then has values for it."""
        plan = generate.plan_variants(self.project)
        created, refused = generate.create_missing(self.project, plan)
        self.assertEqual((created, refused), ([wp.ref("en-GB").path], []))
        self.assertEqual(wp.locale_values(self.project, "en-GB"), {})
        self.assertTrue(generate.plan_variants(self.project).writes)

    def test_existing_file_and_source_untouched(self):
        """An existing file is never replaced, and the source is refused."""
        from hub.adapters.base import ResourceRef  # noqa: PLC0415
        path = Path(self.project.root) / wp.ref("en-GB").path
        path.write_bytes(wp.dump({"title": "Mine"}))
        self.assertIsNone(create_locale_file(self.project, wp.ref("en-GB")))
        self.assertEqual(wp.locale_values(self.project, "en-GB"), {"title": "Mine"})
        source = ResourceRef(wp.ADAPTER, wp.SOURCE, "en", "en", True)
        with self.assertRaises(RefusedWrite):
            create_locale_file(self.project, source)

    def test_unconfigured_ref_refused(self):
        """A locale the config does not name cannot be created."""
        with self.assertRaises(RefusedWrite):
            create_locale_file(self.project, wp.ref("en-AU"))

    def test_arb_names_its_locale(self):
        """An empty ARB catalog carries @@locale with the file tag, in the source's line endings."""
        from hub.adapters.base import ResourceRef  # noqa: PLC0415
        ref = ResourceRef("arb", "lib/l10n/app_en_GB.arb", "en-GB", "en_GB", False)
        self.assertEqual(json.loads(empty_catalog("arb", ref, "\n")), {"@@locale": "en_GB"})
        self.assertIn(b"\r\n", empty_catalog("arb", ref, "\r\n"))

    def test_cli_creates_missing_file(self):
        """The command creates the file and fills it in one run; --dry-run creates nothing."""
        tmp = Path(self._tmp.name)
        # A real run writes, so it names the registered, approved project (hub.write.approval).
        name = wp.approve(tmp / "hub", self.project)
        args = ["--settings-dir", str(tmp / "hub"), name, "--backup-root", str(tmp / "b")]
        code, out, _err = wp.run_cli(variants_cli, [*args, "--dry-run"])
        self.assertEqual(code, variants_cli.EXIT_OK, out)
        self.assertIn("Would create", out)
        self.assertFalse((Path(self.project.root) / wp.ref("en-GB").path).exists())
        code, out, err = wp.run_cli(variants_cli, args)
        self.assertEqual(code, variants_cli.EXIT_OK, out + err)
        self.assertIn("Created the empty file", out)
        self.assertEqual(wp.locale_values(self.project, "en-GB")["title"], PROJECT["en-GB"]["title"])


class ConfigTests(unittest.TestCase):
    """The english_variants block is validated like the rest of the config."""

    def base(self) -> dict:
        """A minimal valid config with en-GB as its only target."""
        return {"schema": "project-config.v1", "locales": ["en-GB"],
                "resources": [{"name": "r", "adapter": wp.ADAPTER, "source": wp.SOURCE, "pattern": wp.PATTERN}]}

    def parse(self, block):
        """Parse the base config with *block* as english_variants."""
        return parse({**self.base(), "english_variants": block}, "p")

    def test_defaults(self):
        """No block: enabled, nothing kept."""
        cfg = parse(self.base(), "p")
        self.assertTrue(cfg.english_variants.enabled)
        self.assertFalse(cfg.english_variants.keeps_us("x"))

    def test_typo_and_types_refused(self):
        """An unknown key, a non-bool enabled and a non-list are each a problem."""
        with self.assertRaises(ConfigError) as ctx:
            self.parse({"keep_us_key": [], "enabled": "false", "protected_phrases": "x"})
        text = str(ctx.exception)
        self.assertIn("keep_us_key", text)
        self.assertIn("enabled", text)
        self.assertIn("protected_phrases", text)


class CliTests(unittest.TestCase):
    """``translate.py variants``."""

    @classmethod
    def setUpClass(cls):
        """English messages regardless of the machine's locale."""
        configure(locale="en")

    def setUp(self):
        """A temp project with en-GB."""
        self._tmp = tempfile.TemporaryDirectory()
        tmp = Path(self._tmp.name)
        self.project = wp.make_project(tmp, ENGLISH, {"en-GB": {}})
        self.backups = tmp / "backups"
        self.hub = tmp / "hub"
        # Writes need a registered, approved project named by its name (hub.write.approval).
        self.name = wp.approve(self.hub, self.project)

    def tearDown(self):
        """Remove the temp folder."""
        self._tmp.cleanup()

    def run_cli(self, *args, project: str | None = None):
        """Run ``variants`` on the project (by name unless *project* says otherwise); returns (exit code, output)."""
        code, out, err = wp.run_cli(variants_cli, ["--settings-dir", str(self.hub), project or self.name, *args,
                                                   "--backup-root", str(self.backups)])
        return code, out + err

    def test_unapproved_or_folder_never_written(self):
        """Fix: variants wrote into any registered project; unapproved or named by folder, nothing is written."""
        from hub.settings import register  # noqa: PLC0415

        before = (Path(self.project.root) / wp.ref("en-GB").path).read_bytes()
        # The dry run only reads, so a folder still previews.
        self.assertEqual(self.run_cli("--dry-run", project=str(self.project.root))[0], variants_cli.EXIT_OK)
        code, out = self.run_cli(project=str(self.project.root))
        self.assertEqual(code, variants_cli.EXIT_USAGE, out)
        self.assertIn("named by its folder", out)
        register.set_approval(self.hub, self.name, False)
        code, out = self.run_cli()
        self.assertEqual(code, variants_cli.EXIT_USAGE, out)
        self.assertIn("not approved yet", out)
        self.assertEqual((Path(self.project.root) / wp.ref("en-GB").path).read_bytes(), before)

    def test_dry_run_then_write(self):
        """--dry-run writes nothing; the real run writes and reports the count."""
        code, out = self.run_cli("--dry-run")
        self.assertEqual(code, variants_cli.EXIT_OK, out)
        self.assertIn("Dry run", out)
        self.assertEqual(wp.locale_values(self.project, "en-GB"), {})
        code, out = self.run_cli()
        self.assertEqual(code, variants_cli.EXIT_OK, out)
        self.assertIn("Wrote", out)
        self.assertIn("title", wp.locale_values(self.project, "en-GB"))

    def test_unknown_locale(self):
        """A tag the rules do not make is a usage error."""
        self.assertEqual(self.run_cli("--locale", "en-US")[0], variants_cli.EXIT_USAGE)

    def test_discovered(self):
        """The WS07 dispatcher finds the subcommand."""
        from hub import cli  # noqa: PLC0415
        self.assertIn("variants", cli.discover())


if __name__ == "__main__":
    unittest.main()
