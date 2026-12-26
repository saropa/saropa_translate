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
from unittest import mock

# Cache isolation first (repo rule), then the hub test environment.
_SHARED = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(_SHARED / "i18n" / "tests"))
import _isolation  # noqa: E402,F401
import _hub_env  # noqa: E402,F401  (after _isolation)

sys.path.insert(0, str(_hub_env.fixture_dir("write")))
import write_project as wp  # noqa: E402

from hub.cli import variants as variants_cli  # noqa: E402
from hub.l10n import configure  # noqa: E402
from hub.memory._common import StringId, value_hash  # noqa: E402
from hub.memory.levels import LevelStore, was_approved  # noqa: E402
from hub.memory.provenance import history, locale_file  # noqa: E402
from hub.project_config import ConfigError, parse  # noqa: E402
from hub.variants import generate  # noqa: E402
from hub.write.commit import ProjectRef, RefusedWrite, commit_value, end_run  # noqa: E402
from hub.write.create import create_locale_file, empty_catalog  # noqa: E402

PROJECT = json.loads((_hub_env.fixture_dir("variants") / "cases.json").read_text(encoding="utf-8"))["project"]
ENGLISH = PROJECT["english"]


def set_variants(project: ProjectRef, block: dict) -> ProjectRef:
    """The project reloaded with *block* as its ``english_variants`` config."""
    path = Path(project.root) / ".saropa/translate" / "config.json"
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

    def test_json_run_then_undo_removes_created_file(self):
        """Plan 9.8: --json names the backup run; restore of it takes the values back and removes the new file."""
        from hub.cli import restore as restore_cli  # noqa: PLC0415

        tmp = Path(self._tmp.name)
        name = wp.approve(tmp / "hub", self.project)
        common = ["--settings-dir", str(tmp / "hub"), name]
        code, out, err = wp.run_cli(variants_cli, [*common, "--json", "--backup-root", str(tmp / "b")])
        self.assertEqual(code, variants_cli.EXIT_OK, out + err)
        # Only the document is on stdout; the text lines went to stderr (the screen's log).
        doc = json.loads(out)
        path = Path(self.project.root) / wp.ref("en-GB").path
        self.assertEqual((doc["schema"], doc["created"]), ("variants-run.v1", [wp.ref("en-GB").path]))
        self.assertTrue(doc["written"] and doc["backup_run"] and path.is_file())
        self.assertIn("Created the empty file", err)
        undo = [*common, "--run", doc["backup_run"], "--apply", "--json", "--backup-root", str(tmp / "b")]
        code, out, err = wp.run_cli(restore_cli, undo)
        self.assertEqual(code, 0, out + err)
        result = json.loads(out)
        # The file did not exist before the run, so Undo leaves none behind.
        self.assertEqual(result["removed_files"], [wp.ref("en-GB").path])
        self.assertFalse(path.exists())
        # A second Undo finds the pre-run state already in place: nothing is changed or refused.
        code, out, err = wp.run_cli(restore_cli, undo)
        self.assertEqual(code, 0, out + err)
        self.assertNotIn("refused_reason", json.loads(out))
        self.assertFalse(path.exists())

    def test_undo_keeps_created_file_with_later_values(self):
        """A created file that holds a value written after the run is kept: Undo never destroys later work."""
        from hub.cli import restore as restore_cli  # noqa: PLC0415

        tmp = Path(self._tmp.name)
        name = wp.approve(tmp / "hub", self.project)
        common = ["--settings-dir", str(tmp / "hub"), name]
        code, out, err = wp.run_cli(variants_cli, [*common, "--json", "--backup-root", str(tmp / "b")])
        self.assertEqual(code, variants_cli.EXIT_OK, out + err)
        run = json.loads(out)["backup_run"]
        # A later write of another key, in its own run.
        # A key the rules left out (same as US English), so the later value is not one the Undo takes back.
        later = next((k for k in ENGLISH if k not in wp.locale_values(self.project, "en-GB")), None)
        if later is None:
            self.skipTest("the fixture has no key the rules leave out")
        project = ProjectRef.load(self.project.root, self.project.name, tmp / "b2")
        # The English text plus a word keeps every placeholder, so the write path takes it.
        text = f"{ENGLISH[later]} (later)"
        commit_value(project, wp.ref("en-GB"), later, "en-GB", text, wp.owner(), run_id="later-run")
        end_run("later-run")
        code, out, err = wp.run_cli(restore_cli, [*common, "--run", run, "--apply", "--json", "--backup-root", str(tmp / "b")])
        self.assertEqual(code, 0, out + err)
        result = json.loads(out)
        self.assertEqual(result["kept_files"], [wp.ref("en-GB").path])
        self.assertEqual(wp.locale_values(self.project, "en-GB"), {later: text})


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


# ---- WS27 task 8: region varieties derived from the base ------------------------------------------

# pt-BR -> pt-PT case of the rule tables' own fixture (regional text stays in JSON).
_CASES = json.loads((_hub_env.fixture_dir("variants") / "variety_cases.json").read_text(encoding="utf-8"))["cases"]
PT = next(c for c in _CASES if (c["base"], c["target"]) == ("pt-BR", "pt-PT") and c.get("profile") is None)
PT_ENGLISH = {"a": "Open the file of the user", "b": "Open", "c": "Saropa", "d": "Close"}


def _configure(project: ProjectRef, *, base: str | None = "pt-BR", fallback: str | None = None,
               extra: dict | None = None) -> ProjectRef:
    """*project* reloaded with ``varieties.pt`` (explicit *base* activates WS27) and the resource fallback."""
    path = Path(project.root) / ".saropa/translate" / "config.json"
    cfg = json.loads(path.read_text(encoding="utf-8"))
    cfg.pop("varieties", None)
    # No base: no block at all, which is today's (inactive) state.
    if base is not None:
        cfg["varieties"] = {"pt": {"base": base, **(extra or {})}}
    if fallback is not None:
        cfg["resources"][0]["variety_fallback"] = fallback
    path.write_text(json.dumps(cfg, indent=2), encoding="utf-8")
    return ProjectRef.load(project.root, project.name, project.backup_root)


class VarietyTests(unittest.TestCase):
    """plan_varieties / apply_varieties over a pt + pt-PT project (Design 3, 6, 6a, 6b)."""

    def setUp(self):
        """Bare pt holds a rule-bearing text and a neutral one; pt-PT is empty; base pt-BR explicit."""
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name)
        raw = wp.make_project(self.tmp, PT_ENGLISH, {"pt": {"a": PT["text"], "b": "Abrir"}, "pt-PT": {}})
        self.project = _configure(raw)
        self.n = 0

    def tearDown(self):
        """Close open runs and remove the temp folder."""
        from hub.write import commit  # noqa: PLC0415
        for run_id in commit.open_runs():
            end_run(run_id)
        self._tmp.cleanup()

    def run_once(self, project=None, **kw):
        """Plan and apply once as a fresh run; returns (plan, result)."""
        project = project or self.project
        self.n += 1
        run_id = f"var-{self.n}"
        plan = generate.plan_varieties(project, **kw)
        result = generate.apply_varieties(project, plan, run_id)
        self.assertTrue(end_run(run_id).ok)
        return plan, result

    def sid(self, key, locale="pt-PT"):
        """String id of *key* in *locale*."""
        return StringId(wp.ref(locale).path, key, locale)

    def newest(self, key, locale="pt-PT"):
        """Newest provenance record of *key*."""
        return history(self.project.root, self.sid(key, locale))[-1]

    def test_inactive_without_explicit_base(self):
        """No varieties block: nothing planned, the region file untouched (activation gate)."""
        project = _configure(self.project, base=None)
        self.assertEqual(generate.plan_varieties(project).locales, ())
        project = _configure(self.project, base=None)
        before = (Path(project.root) / wp.ref("pt-PT").path).read_bytes()
        self.run_once(project)
        self.assertEqual((Path(project.root) / wp.ref("pt-PT").path).read_bytes(), before)

    def test_full_file_from_base_then_idempotent(self):
        """Rule value, base copy, waiting key; stamps recorded; the rerun plans nothing."""
        plan, result = self.run_once()
        self.assertEqual(plan.locales, ("pt-PT",))
        self.assertEqual(plan.written_in["pt"].result, "match")
        self.assertEqual(plan.waiting, {generate.WAIT_BASE_NOT_TRANSLATED: 2})
        self.assertEqual(wp.locale_values(self.project, "pt-PT"), {"a": PT["expected"], "b": "Abrir"})
        rec = self.newest("a")
        self.assertEqual((rec["tier"], rec["engine"]), ("rule", "variety_rules"))
        self.assertEqual(rec["base_hash"], value_hash(PT["text"]))
        self.assertTrue(rec["rule_rows"] and rec["rule_set_hash"])
        self.assertEqual(self.newest("b")["engine"], "variety_base_copy")
        self.assertEqual(result.written, 2)
        again = generate.plan_varieties(self.project)
        self.assertEqual((again.items, again.unchanged), ([], 2))

    def test_only_differences_prunes_and_skips(self):
        """variety_fallback base: no copy; a machine copy left from a full run is pruned."""
        self.run_once()
        project = _configure(self.project, fallback="base")
        plan, result = self.run_once(project)
        self.assertEqual([(i.key, i.action) for i in plan.items], [("b", "remove")])
        self.assertEqual(result.removed, 1)
        self.assertEqual(wp.locale_values(project, "pt-PT"), {"a": PT["expected"]})
        self.assertEqual(LevelStore.for_project(project.root).history(self.sid("b"))[-1]["action"], "variety_prune")
        self.assertEqual(generate.plan_varieties(project).items, [])

    def test_base_change_rewrites_machine_value(self):
        """The base text moved: the copy follows it, through the write path."""
        self.run_once()
        commit_value(self.project, wp.ref("pt"), "b", "pt", "Abrir agora", wp.engine(), run_id="base")
        end_run("base")
        plan, _ = self.run_once()
        self.assertEqual([(i.key, i.action) for i in plan.items], [("b", "copy")])
        self.assertEqual(wp.locale_values(self.project, "pt-PT")["b"], "Abrir agora")

    def test_revalidation_writes_no_bytes(self):
        """An unchanged text with an outdated level is rechecked: level back to translated, file untouched."""
        self.run_once()
        store = LevelStore.for_project(self.project.root)
        store.transition(self.sid("a"), "outdate", "scan", "audit", source_hash_before="sha256:o",
                         source_hash_after="sha256:n")
        before = (Path(self.project.root) / wp.ref("pt-PT").path).read_bytes()
        plan, result = self.run_once()
        self.assertEqual([(i.key, i.action) for i in plan.items], [("a", "revalidate")])
        self.assertEqual(result.revalidated, 1)
        self.assertEqual((Path(self.project.root) / wp.ref("pt-PT").path).read_bytes(), before)
        self.assertEqual(store.level(self.sid("a")), "translated")
        self.assertTrue(self.newest("a")["revalidated"])

    def test_human_value_kept_and_outdated_by_base(self):
        """An owner value is never rewritten; when its base moves it is outdated, text unchanged."""
        commit_value(self.project, wp.ref("pt-PT"), "b", "pt-PT", "Abrir isto", wp.owner(), run_id="own")
        end_run("own")
        plan, _ = self.run_once()
        self.assertNotIn("b", [i.key for i in plan.items])
        self.assertEqual(plan.human_kept, 1)
        commit_value(self.project, wp.ref("pt"), "b", "pt", "Abrir agora", wp.engine(), run_id="base")
        end_run("base")
        plan, result = self.run_once()
        self.assertEqual([(i.key, i.action) for i in plan.items], [("b", "outdate_base")])
        self.assertEqual(result.outdated, 1)
        self.assertEqual(wp.locale_values(self.project, "pt-PT")["b"], "Abrir isto")
        self.assertEqual(LevelStore.for_project(self.project.root).level(self.sid("b")), "outdated")

    def test_formerly_approved_never_rewritten_or_pruned(self):
        """Approved, then outdated by the base: kept in a full file and in an only-differences file."""
        self.run_once()
        store = LevelStore.for_project(self.project.root)
        store.transition(self.sid("b"), "approve_native", "owner", "o")
        commit_value(self.project, wp.ref("pt"), "b", "pt", "Abrir agora", wp.engine(), run_id="base")
        end_run("base")
        self.run_once()
        self.assertTrue(was_approved(store.history(self.sid("b"))))
        for project in (self.project, _configure(self.project, fallback="base")):
            plan, _ = self.run_once(project)
            self.assertNotIn("b", [i.key for i in plan.items])
            self.assertEqual(wp.locale_values(project, "pt-PT")["b"], "Abrir")

    def _fake_record(self, key: str, value: str, tier: str, engine: str | None, actor: str = "engine") -> None:
        """Put *value* in pt-PT with a provenance record of *tier* (a tier the code cannot make yet)."""
        from hub.memory import _jsonl  # noqa: PLC0415
        from hub.memory.provenance import SCHEMA, locale_file  # noqa: PLC0415
        path = Path(self.project.root) / wp.ref("pt-PT").path
        data = json.loads(path.read_text(encoding="utf-8"))
        data[key] = value
        path.write_bytes(wp.dump(data))
        _jsonl.append_record(locale_file(self.project.root, "pt-PT"), {
            "schema": SCHEMA, "id": f"x{key}", "time": "2026-12-03T00:00:00Z", "run_id": "x",
            **self.sid(key).fields(), "tier": tier, "engine": engine, "model": None, "model_digest": None,
            "prompt_version": None, "validator_version": "v", "actor": actor, "source_hash": None,
            "value_hash": value_hash(value), "previous_hash": None, "removed": False, "base_hash": "sha256:old"})

    def test_adapted_values_kept_by_rules_only_run(self):
        """A rules-only run leaves an adapted value (current or outdated); --remake-adapted replaces it."""
        self._fake_record("b", "Abra-o", "adapted", "ollama")
        plan, _ = self.run_once()
        self.assertNotIn("b", [i.key for i in plan.items if i.action != "outdate_base"])
        self.assertEqual(wp.locale_values(self.project, "pt-PT")["b"], "Abra-o")
        self.assertEqual(LevelStore.for_project(self.project.root).level(self.sid("b")), "outdated")
        plan, _ = self.run_once(remake_adapted=True)
        self.assertEqual(wp.locale_values(self.project, "pt-PT")["b"], "Abrir")

    def test_engine_values_adopted(self):
        """Task 9: engine translations in a region file are counted, then replaced by the base-made text."""
        commit_value(self.project, wp.ref("pt-PT"), "b", "pt-PT", "Abrir isto", wp.engine(), run_id="eng")
        end_run("eng")
        # The code switch off keeps them (the pre-task-9 behavior), still counted.
        with mock.patch.object(generate, "ADOPT_ENGINE_VALUES", False):
            plan, _ = self.run_once()
        self.assertEqual(plan.engine_values, 1)
        self.assertEqual(wp.locale_values(self.project, "pt-PT")["b"], "Abrir isto")
        plan = generate.plan_varieties(self.project)
        self.assertEqual((plan.engine_values, [(i.key, i.action) for i in plan.items]), (1, [("b", "copy")]))
        self.run_once()
        self.assertEqual(wp.locale_values(self.project, "pt-PT")["b"], "Abrir")
        self.assertEqual(self.newest("b")["engine"], "variety_base_copy")

    def test_engine_value_equal_to_base_pruned(self):
        """An engine copy of the base in an only-differences file is removed, so the app shows the base."""
        commit_value(self.project, wp.ref("pt-PT"), "b", "pt-PT", "Abrir", wp.engine(), run_id="eng")
        end_run("eng")
        project = _configure(self.project, fallback="base")
        _, result = self.run_once(project)
        self.assertEqual(result.removed, 1)
        self.assertNotIn("b", wp.locale_values(project, "pt-PT"))

    def test_keep_engine_translations(self):
        """enabled: false hands pt back to the engines: engine values kept, nothing planned or skipped."""
        commit_value(self.project, wp.ref("pt-PT"), "b", "pt-PT", "Abrir isto", wp.engine(), run_id="eng")
        end_run("eng")
        project = _configure(self.project, extra={"enabled": False})
        plan, _ = self.run_once(project)
        self.assertEqual((plan.locales, plan.engine_values), ((), 0))
        self.assertEqual(wp.locale_values(project, "pt-PT")["b"], "Abrir isto")
        self.assertEqual(generate.engine_skip(project), ())

    def test_unknown_origin_needs_adoption(self):
        """A value no record explains (or a hand edit) is kept unless the run adopts that tag."""
        path = Path(self.project.root) / wp.ref("pt-PT").path
        path.write_bytes(wp.dump({"b": "Abrir isto"}))
        plan, _ = self.run_once()
        self.assertEqual(plan.unknown_origin, 1)
        self.assertEqual(wp.locale_values(self.project, "pt-PT")["b"], "Abrir isto")
        self.run_once(adopt_unknown=["pt_pt"])
        self.assertEqual(wp.locale_values(self.project, "pt-PT")["b"], "Abrir")
        # A hand edit after the hub's own write is unknown origin again, not a machine value.
        path.write_bytes(wp.dump({**wp.locale_values(self.project, "pt-PT"), "b": "Abrir à mão"}))
        plan, _ = self.run_once()
        self.assertEqual((plan.unknown_origin, wp.locale_values(self.project, "pt-PT")["b"]), (1, "Abrir à mão"))

    def test_base_in_old_variety_waits(self):
        """Bare values stamped pt-BR, base switched to pt-PT with no Translate: nothing derived or touched."""
        self.run_once()
        for key, text in (("a", PT["text"]), ("b", "Abrir")):
            commit_value(self.project, wp.ref("pt"), key, "pt", text + ".", wp.engine(), run_id="stamp")
        end_run("stamp")
        before = (Path(self.project.root) / wp.ref("pt-PT").path).read_bytes()
        project = _configure(self.project, base="pt-PT")
        plan, _ = self.run_once(project)
        self.assertEqual(plan.items, [])
        self.assertEqual(plan.waiting.get(generate.WAIT_BASE_OLD_VARIETY), 2)
        self.assertEqual((Path(project.root) / wp.ref("pt-PT").path).read_bytes(), before)

    def test_person_base_outdated_by_switch_is_a_source(self):
        """Base switched: a person's outdated bare text is derived from without any review, and is kept."""
        commit_value(self.project, wp.ref("pt"), "b", "pt", "Abrir já", wp.owner(), run_id="own")
        commit_value(self.project, wp.ref("pt"), "a", "pt", PT["text"] + ".", wp.engine(), run_id="own")
        end_run("own")
        project = _configure(self.project, base="pt-PT")
        store = LevelStore.for_project(project.root)
        # The rows projconf writes on a base switch (outdate_variety), for both bare texts.
        for key, text in (("a", PT["text"] + "."), ("b", "Abrir já")):
            store.transition(self.sid(key, "pt"), "outdate_variety", "owner", "projconf", reason="switch",
                             value_before=text, value_after=text, initial="translated",
                             variety_before="pt-BR", variety_after="pt-PT")
        plan, _ = self.run_once(project)
        # The machine text still goes to Translate; the person's text waits for nothing.
        self.assertEqual(plan.waiting.get(generate.WAIT_BASE_NOT_TRANSLATED), 3)
        self.assertEqual(set(plan.waiting), {generate.WAIT_BASE_NOT_TRANSLATED})
        # Its regional versions are planned from it (every planned item is key b).
        self.assertEqual({item.key for item in plan.items}, {"b"})
        self.assertEqual(wp.locale_values(project, "pt")["b"], "Abrir já")

    def test_person_base_outdated_by_english_still_waits(self):
        """A person's text out of date against the English is no source: only a variety switch is let through."""
        commit_value(self.project, wp.ref("pt"), "b", "pt", "Abrir já", wp.owner(), run_id="own")
        end_run("own")
        store = LevelStore.for_project(self.project.root)
        # The row a scan writes when the English text changed.
        store.transition(self.sid("b", "pt"), "outdate", "scan", "scan", value_before="Abrir já",
                         value_after="Abrir já", source_hash_before=value_hash("old"),
                         source_hash_after=value_hash(PT_ENGLISH["b"]), initial="translated")
        plan, _ = self.run_once()
        self.assertNotIn("b", {item.key for item in plan.items})
        # b and the two texts that have no value at all.
        self.assertEqual(plan.waiting.get(generate.WAIT_BASE_NOT_TRANSLATED), 3)

    def test_person_base_in_old_variety_does_not_wait(self):
        """A person's current bare text in the old variety is derived from: no review, no Translate."""
        self.run_once()
        commit_value(self.project, wp.ref("pt"), "b", "pt", "Abrir já", wp.owner(), run_id="own")
        end_run("own")
        project = _configure(self.project, base="pt-PT")
        plan, _ = self.run_once(project)
        self.assertNotIn(generate.WAIT_BASE_OLD_VARIETY, plan.waiting)
        self.assertIn("b", {item.key for item in plan.items})
        self.assertEqual(wp.locale_values(project, "pt")["b"], "Abrir já")

    def test_written_in_other_waits(self):
        """Unstamped bare values that read as European Portuguese wait until the user says."""
        raw = wp.make_project(self.tmp / "o", PT_ENGLISH, {"pt": {"a": PT["expected"], "b": "Abrir"}, "pt-PT": {}})
        project = _configure(raw)
        plan = generate.plan_varieties(project)
        self.assertEqual(plan.written_in["pt"].result, "other:pt-PT")
        self.assertEqual(plan.waiting.get(generate.WAIT_WRITTEN_IN_UNSET), 2)
        self.assertEqual(plan.items, [])
        plan = generate.plan_varieties(_configure(raw, extra={"written_in": "pt-BR"}))
        self.assertEqual(len(plan.items), 2)

    def test_failed_machine_value_pruned(self):
        """A failed rule copy in an only-differences file still leaves (prune row from failed)."""
        self.run_once()
        LevelStore.for_project(self.project.root).transition(
            self.sid("b"), "fail", "validator", "hub", reason="x", finding_id="parity.count")
        project = _configure(self.project, fallback="base")
        _, result = self.run_once(project)
        self.assertEqual(result.removed, 1)
        self.assertNotIn("b", wp.locale_values(project, "pt-PT"))

    def test_brand_base_copied_in_full_file(self):
        """A base equal to the English (allowed for the bare tag) is copied, not left missing."""
        path = Path(self.project.root) / ".saropa/translate" / "config.json"
        cfg = json.loads(path.read_text(encoding="utf-8"))
        cfg["identical_allowed"] = [{"key": "c", "locales": ["pt"]}]
        path.write_text(json.dumps(cfg), encoding="utf-8")
        project = ProjectRef.load(self.project.root, self.project.name, self.project.backup_root)
        commit_value(project, wp.ref("pt"), "c", "pt", "Saropa", wp.engine(), run_id="brand")
        end_run("brand")
        _, result = self.run_once(project)
        self.assertEqual(result.refused, [])
        self.assertEqual(wp.locale_values(project, "pt-PT")["c"], "Saropa")

    def test_glossary_layer(self):
        """A glossary entry with a bare and a variety translation replaces the base term (only where the English has it)."""
        glossary = [{"term": "Open", "translations": {"pt": "Abrir", "pt-PT": "Abra"}},
                    {"term": "Close", "translations": {"pt": "Fechar"}}]
        plan = generate.plan_varieties(self.project, glossary=glossary)
        got = {i.key: i.value for i in plan.items}
        self.assertEqual(got["b"], "Abra")
        self.assertNotEqual(plan.items[0].prompt_version, generate.plan_varieties(self.project).items[0].prompt_version)

    def test_hand_edit_after_plan_is_kept(self):
        """A text edited between plan and apply is refused (changed_since_plan), never overwritten or pruned."""
        self.run_once()
        project = _configure(self.project, fallback="base")
        plan = generate.plan_varieties(project)
        path = Path(project.root) / wp.ref("pt-PT").path
        path.write_bytes(wp.dump({**wp.locale_values(project, "pt-PT"), "b": "Abrir à mão"}))
        result = generate.apply_varieties(project, plan, "edit")
        end_run("edit")
        self.assertEqual([r[3] for r in result.refused], ["changed_since_plan"])
        self.assertEqual(wp.locale_values(project, "pt-PT")["b"], "Abrir à mão")

    def test_base_for_old_english_waits(self):
        """A base written for an older English (no scan yet) is not a source."""
        commit_value(self.project, wp.ref("pt"), "b", "pt", "Abrir agora", wp.engine(), run_id="old")
        end_run("old")
        path = Path(self.project.root) / "l10n" / "bundle.l10n.json"
        path.write_bytes(wp.dump({**PT_ENGLISH, "b": "Open now"}))
        plan = generate.plan_varieties(self.project)
        self.assertNotIn("b", [i.key for i in plan.items])
        self.assertEqual(plan.waiting.get(generate.WAIT_BASE_NOT_TRANSLATED), 3)

    def test_region_without_bare_not_derived(self):
        """A resource with pt-PT and no pt keeps engine translation for it."""
        raw = wp.make_project(self.tmp / "r", PT_ENGLISH, {"pt-PT": {}})
        self.assertEqual(generate.plan_varieties(_configure(raw)).locales, ())

    def test_coverage_counts_only_differences_as_covered(self):
        """Task 11 (Design 11): a text missing from an only-differences region file is not missing there."""
        from hub.adapters import get as get_adapter  # noqa: PLC0415
        from hub.audit.run import audit_project  # noqa: PLC0415
        from hub.health.catalogs import evaluate  # noqa: PLC0415

        def counts(project):
            """(pt-PT missing per the audit, pt missing, base_covered per the project check)."""
            rows = {r["locale"]: r for r in audit_project(project.root, project.config)["locales"]}
            res = project.config.resources[0]
            adapter = get_adapter(res.adapter)
            refs = adapter.discover(project.root, res.cfg)
            source = next(r for r in refs if r.is_source)
            region = next(r for r in refs if r.locale == "pt-PT")
            judged = evaluate(project.config, res, region, adapter.read(project.root, region, source))
            return (rows["pt-PT"]["missing"], rows["pt"]["missing"], judged["base_covered"], len(judged["missing"]),
                    judged["rules_pending"])

        # Full file (default): the audit reports the file's gaps; the project check counts them as the rules'
        # work, never as texts to translate.
        self.assertEqual(counts(self.project), (4, 2, 0, 0, 4))
        # Only differences: none missing on pt-PT; the bare tag keeps its own two gaps.
        self.assertEqual(counts(_configure(self.project, fallback="base")), (0, 2, 4, 0, 0))
        # Inactive (no explicit base): today's counts, whatever the fallback says.
        self.assertEqual(counts(_configure(self.project, base=None, fallback="base")), (4, 2, 0, 4, 0))

    def test_cli_writes_varieties(self):
        """``variants`` on an approved project derives pt-PT and reports the variety counts."""
        configure(locale="en")
        hub = self.tmp / "hub"
        name = wp.approve(hub, self.project)
        code, out, err = wp.run_cli(variants_cli, ["--settings-dir", str(hub), name, "--backup-root",
                                                   str(self.tmp / "bk")])
        self.assertEqual(code, variants_cli.EXIT_OK, out + err)
        self.assertIn("Regional varieties pt-PT", out)
        self.assertEqual(wp.locale_values(self.project, "pt-PT")["a"], PT["expected"])
        code, out, err = wp.run_cli(variants_cli, ["--settings-dir", str(hub), name, "--locale", "fr-CA",
                                                   "--dry-run"])
        self.assertEqual(code, variants_cli.EXIT_OK, out + err)


if __name__ == "__main__":
    unittest.main()
