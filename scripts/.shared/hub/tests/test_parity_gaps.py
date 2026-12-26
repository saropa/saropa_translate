"""Key parity gaps: missing keys in the gate, English fallbacks, duplicate and orphan keys.

Why these tests: four reports showed counts and gates that passed over real
gaps. The gate skipped keys a locale lacks (jupiter-tablet: 408 values); the
audit counted saropa.com's recorded English fallbacks as present; a symbolic
key defined in two registry files was merged silently (saropa-log-capture);
and keys left in a locale file after the English removed them were invisible.
Every project here is synthetic and lives in a temporary folder.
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

from hub import audit, l10n, project_config, report  # noqa: E402
from hub.cli import catalog_check as check_cli  # noqa: E402
from hub.write import baseline as bl  # noqa: E402

ENGLISH = {"a": "Open", "b": "Save", "demo.exit": "Exit demo"}


def project_arg(hub: Path, root: Path, args) -> str:
    """What the gate is given: the folder, or the registered, approved name when it writes the baseline.

    ``--init-baseline`` and ``--shrink-baseline`` write the project's known-problems list, so they need
    a project named by its registered name whose changes are approved (``hub.write.approval``); the gate
    itself keeps reading the folder, as the commit hook calls it.
    """
    from hub.settings import register  # noqa: PLC0415 - test helper only

    # Only a baseline write needs the approval; a staged run refuses baseline flags on its own.
    if ("--init-baseline" in args or "--shrink-baseline" in args) and "--staged" not in args:
        Path(hub).mkdir(parents=True, exist_ok=True)
        name = register.add(Path(hub), Path(root), Path(root).name, hub_config=True).name
        register.set_approval(Path(hub), name, True)
        return name
    return str(root)


def backup_args(tmp: Path, args) -> list[str]:
    """``--backup-root`` in the temp folder when the first known-problems list is written.

    The first list is backed up for Undo. Without a root the backup goes under LOCALAPPDATA, which is
    unset off Windows (so the write is refused) and on Windows is the owner's real data folder.
    """
    if "--init-baseline" in args and "--staged" not in args:
        return ["--backup-root", str(Path(tmp) / "backups")]
    return []


def put(root: Path, rel: str, content: object) -> None:
    """Write one project file; text as it is, anything else as JSON."""
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    text = content if isinstance(content, str) else json.dumps(content, ensure_ascii=False)
    path.write_text(text, encoding="utf-8")


class _Temp(unittest.TestCase):
    """A temporary folder per test."""

    def setUp(self):
        """Create the folder."""
        tmp = tempfile.TemporaryDirectory(prefix="saropa_parity_test_")
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)

    def project(self, name: str, resources: list, files: dict, locales=("de",), **extra) -> Path:
        """A project folder with *files* and a config naming *resources*."""
        root = self.tmp / name
        for rel, content in files.items():
            put(root, rel, content)
        put(root, ".saropa/translate/config.json",
            {"schema": "project-config.v1", "name": name, "locales": list(locales), "resources": resources, **extra})
        return root

    def audit_block(self, root: Path) -> dict:
        """The audit block, checked against the report contract."""
        block = audit.audit_project(root, project_config.load(root))
        self.assertEqual(audit.c5.check(audit.build([block], generated_at="2026-11-29T10:00:00Z")), [])
        return block


class FailOnMissingTests(_Temp):
    """``catalog_check --fail-on-missing`` and the ``english_only`` list."""

    def setUp(self):
        """de lacks b and demo.exit; nothing else is wrong."""
        super().setUp()
        self.ref = wp.make_project(self.tmp, ENGLISH, {"de": {"a": "Öffnen"}})
        self.root = self.ref.root

    def run_check(self, *args) -> tuple[int, str]:
        """Run the check CLI; returns (exit code, all output)."""
        code, out, err = wp.run_cli(check_cli, ["--settings-dir", str(self.tmp / "hub"), project_arg(self.tmp / "hub", self.root, args), *args, *backup_args(self.tmp, args)])
        return code, out + err

    def allow(self, entries: list) -> None:
        """Set the config's english_only list."""
        path = self.root / ".saropa/translate" / "config.json"
        cfg = json.loads(path.read_text(encoding="utf-8"))
        cfg["english_only"] = entries
        path.write_text(json.dumps(cfg), encoding="utf-8")

    def test_default_ignores_missing_keys(self):
        """Without the option a missing key still passes."""
        self.assertEqual(self.run_check()[0], check_cli.EXIT_OK)

    def test_option_fails_and_names_each_key(self):
        """With the option every missing key is listed and the gate fails."""
        code, out = self.run_check("--fail-on-missing")
        self.assertEqual(code, check_cli.EXIT_FINDINGS)
        rel = wp.ref("de").path
        self.assertIn(f"{rel} b [de]", out)
        self.assertIn(f"{rel} demo.exit [de]", out)
        self.assertIn("2 missing", out)

    def test_baseline_does_not_cover_missing_keys(self):
        """A missing key has no value to baseline; the option still fails after init."""
        self.assertEqual(self.run_check("--init-baseline")[0], check_cli.EXIT_OK)
        self.assertEqual(self.run_check("--fail-on-missing")[0], check_cli.EXIT_FINDINGS)

    def test_init_writes_the_baseline_and_reports_missing_keys(self):
        """Init with the option writes the file, lists the gaps and exits with findings."""
        code, out = self.run_check("--init-baseline", "--fail-on-missing")
        self.assertEqual(code, check_cli.EXIT_FINDINGS)
        self.assertTrue(check_cli.bl.baseline_path(self.root).is_file())
        self.assertIn("Baseline created", out)
        self.assertIn("demo.exit [de]", out)
        self.assertIn("2 missing", out)

    def test_english_only_keys_are_not_missing(self):
        """Listed patterns are skipped, honoring the locale scope."""
        self.allow([{"key": "demo.*"}, {"key": "b", "locales": ["de"]}])
        self.assertEqual(self.run_check("--fail-on-missing")[0], check_cli.EXIT_OK)
        self.allow([{"key": "demo.*"}])
        code, out = self.run_check("--fail-on-missing")
        self.assertEqual(code, check_cli.EXIT_FINDINGS)
        self.assertIn("b [de]", out)
        self.assertNotIn("demo.exit", out)

    def test_english_only_is_validated(self):
        """A broken entry is a config error, not a silently ignored one."""
        self.allow([{"locales": ["de"]}])
        with self.assertRaises(project_config.ConfigError) as caught:
            project_config.load(self.root)
        self.assertIn("english_only[0].key", str(caught.exception))

    def test_scan_collects_only_when_asked(self):
        """The library default collects no missing keys."""
        self.assertEqual(bl.scan(self.ref), [])
        missing: list = []
        bl.scan(self.ref, missing=missing)
        self.assertEqual([m.key for m in missing], ["b", "demo.exit"])


class EnglishFallbackTests(_Temp):
    """Provenance ``english`` is its own count, not present."""

    def root(self) -> Path:
        """Five strings: translated, plain fallback, per-sentence fallback, record fallback, missing."""
        return self.project(
            "site", [{"name": "site", "adapter": "html_tm", "catalogs": "cat/*.json", "pattern": "tm/{file_tag}.json"}],
            {"cat/page.json": {"h1": "One", "h2": "Two", "h3": "Three. More.", "h4": "Four", "h5": "Five"},
             "tm/de.json": {"h1": "Eins", "h2": "Two", "h3": "Drei. More.", "h4": "Four"},
             "tm/de.prov.json": {"h1": "qwen", "h2": "english", "h3": ["qwen", "english"],
                                 "h4": {"engine": "english"}, "h5": "english"}})

    def test_counted_separately(self):
        """present + english_fallback + missing = total."""
        row = self.audit_block(self.root())["locales"][0]
        self.assertEqual((row["total"], row["present"], row["english_fallback"], row["missing"]), (5, 1, 3, 1))

    def test_row_without_fallbacks_keeps_the_old_shape(self):
        """The field appears only when there is something to count."""
        root = self.root()
        put(root, "tm/de.prov.json", {})
        self.assertNotIn("english_fallback", self.audit_block(root)["locales"][0])

    def test_contract_rejects_counts_that_do_not_add_up(self):
        """A wrong sum or a non-count is a contract problem."""
        doc = audit.build([self.audit_block(self.root())], generated_at="2026-11-29T10:00:00Z")
        row = doc["projects"][0]["locales"][0]
        row["english_fallback"] = 2
        self.assertTrue(audit.c5.check(doc))
        row["english_fallback"] = -1
        self.assertTrue(audit.c5.check(doc))

    def test_reports_show_the_count_and_never_clean(self):
        """CSV and Markdown carry the column; the row cannot read 100%."""
        l10n.configure(locale="en")
        doc = audit.build([self.audit_block(self.root())], generated_at="2026-11-29T10:00:00Z")
        row = report.c5_views.locale_rows(doc)[0]
        self.assertEqual(row["english_fallback"], 3)
        self.assertFalse(row["is_clean"])
        self.assertIn("english_fallback", report.text_out.locales_csv(doc).splitlines()[0])
        self.assertIn("English fallback", report.text_out.markdown(doc))


    def test_findings_on_fallback_keys_do_not_reduce_clean(self):
        """A flagged fallback key is not among present, so it is not subtracted from them."""
        root = self.root()
        # h3 stays a partial fallback and now carries a placeholder English lacks.
        put(root, "tm/de.json", {"h1": "Eins", "h2": "Two", "h3": "Drei {x}. More.", "h4": "Four"})
        doc = audit.build([self.audit_block(root)], generated_at="2026-11-29T10:00:00Z")
        self.assertEqual(audit.c5.check(doc), [])
        self.assertEqual(doc["projects"][0]["locales"][0]["english_fallback_flagged"], 1)
        row = report.c5_views.locale_rows(doc)[0]
        self.assertEqual((row["present"], row["flagged"], row["clean"]), (1, 1, 1))

    def test_contract_bounds_the_flagged_fallback_count(self):
        """More flagged fallback keys than fallback keys is a contract problem."""
        doc = audit.build([self.audit_block(self.root())], generated_at="2026-11-29T10:00:00Z")
        doc["projects"][0]["locales"][0]["english_fallback_flagged"] = 4
        self.assertTrue(audit.c5.check(doc))


class DuplicateKeyTests(_Temp):
    """One symbolic key in two registry files."""

    RULE = "audit.duplicate_key"

    def findings(self, second: str) -> list[dict]:
        """Duplicate findings for two registries, the second holding *second*."""
        root = self.project(
            "ext", [{"name": "reg", "adapter": "ts_registry", "registries": "src/strings-*.ts",
                     "pattern": "l10n/bundle.l10n.{file_tag}.json"}],
            {"src/strings-a.ts": "export const A = { 'x.open': 'Open', 'x.only': 'Only' };\n",
             "src/strings-b.ts": second, "l10n/bundle.l10n.de.json": {"Open": "Öffnen", "Only": "Nur"}})
        return [f for f in self.audit_block(root)["config_findings"] if f["rule_id"] == self.RULE]

    def test_identical_repeat_is_reported(self):
        """Identical today is still one finding naming both files."""
        found = self.findings("export const B = { 'x.open': 'Open' };\n")
        self.assertEqual([(f["severity"], f["evidence"]) for f in found], [("medium", "src/strings-b.ts")])
        self.assertIn("x.open", found[0]["detail"])
        self.assertIn("src/strings-a.ts", found[0]["detail"])

    def test_different_text_is_high(self):
        """Two texts for one key: one of them is silently overridden."""
        found = self.findings("export const B = { 'x.open': 'Open file' };\n")
        self.assertEqual([f["severity"] for f in found], ["high"])

    def test_unique_keys_are_quiet(self):
        """No repeat, no finding."""
        self.assertEqual(self.findings("export const B = { 'y.close': 'Close' };\n"), [])


class OrphanGateTests(_Temp):
    """``catalog_check --fail-on-orphans``: keys the English no longer has."""

    def setUp(self):
        """A German bundle with one key English does not have."""
        super().setUp()
        self.root = wp.make_project(self.tmp, {"a": "Open"}, {"de": {"a": "Auf", "gone": "Weg"}}).root

    def check(self, *args, staged=None) -> tuple[int, str]:
        """Run the gate; *staged* is the set of staged paths (git is faked)."""
        root = self.root

        class Index:
            """Stand-in for the git index."""

            def committed(self, rel):
                """No last commit: every text is judged."""
                return None

            def staged(self):
                """Staged paths."""
                return set(staged or ())

            def read(self, rel):
                """The working tree bytes."""
                return (root / rel).read_bytes()

        with mock.patch.object(check_cli, "GIT_FACTORY", lambda _root: Index()):
            code, out, err = wp.run_cli(check_cli, ["--settings-dir", str(self.tmp / "hub"), project_arg(self.tmp / "hub", root, args), *args, *backup_args(self.tmp, args)])
        return code, out + err

    def test_off_by_default(self):
        """Without the option an orphan still passes."""
        self.assertEqual(self.check()[0], check_cli.EXIT_OK)

    def test_option_fails_and_names_the_key(self):
        """The orphan is listed with its file and locale."""
        code, out = self.check("--fail-on-orphans")
        self.assertEqual(code, check_cli.EXIT_FINDINGS)
        self.assertIn(f"{wp.ref('de').path} gone [de] orphan", out)
        self.assertIn("1 orphan", out)

    def test_init_baseline_does_not_cover_orphans(self):
        """The baseline is written and the orphan still fails, then and later."""
        self.assertEqual(self.check("--init-baseline", "--fail-on-orphans")[0], check_cli.EXIT_FINDINGS)
        self.assertEqual(self.check("--fail-on-orphans")[0], check_cli.EXIT_FINDINGS)

    def test_staged_judges_only_selected_files(self):
        """A staged locale file is judged; an unrelated commit is not."""
        staged = {wp.ref("de").path}
        self.assertEqual(self.check("--staged", "--fail-on-orphans", staged=staged)[0], check_cli.EXIT_FINDINGS)
        self.assertEqual(self.check("--staged", "--fail-on-orphans", staged={"x.txt"})[0], check_cli.EXIT_OK)


class DuplicateGateTests(_Temp):
    """``catalog_check`` fails on a symbolic key two registry files define."""

    RESOURCE = {"name": "reg", "adapter": "ts_registry", "registries": "src/strings-*.ts",
                "pattern": "l10n/bundle.l10n.{file_tag}.json"}
    REPEAT = "export const B = { 'x.open': 'Open' };\n"
    UNIQUE = "export const B = { 'y.close': 'Close' };\n"

    def make(self, second: str, resources=None) -> Path:
        """Two registries and one complete German bundle."""
        return self.project(
            "ext", resources or [self.RESOURCE],
            {"src/strings-a.ts": "export const A = { 'x.open': 'Open' };\n", "src/strings-b.ts": second,
             "l10n/bundle.l10n.de.json": {"Open": "Öffnen", "Close": "Schließen",
                                          "Open file": "Datei öffnen"}})

    def run_check(self, root: Path, *args, staged: dict | None = None) -> tuple[int, str]:
        """Run the gate; *staged* maps paths to index bytes (git is faked)."""
        class Index:
            """Stand-in for the git index."""

            def committed(self, rel):
                """No last commit: every text is judged."""
                return None

            def staged(self):
                """Staged paths."""
                return set(staged)

            def read(self, rel):
                """Staged bytes, else the working tree."""
                return staged[rel] if rel in staged else (root / rel).read_bytes()

        with mock.patch.object(check_cli, "GIT_FACTORY", lambda _root: Index()):
            code, out, err = wp.run_cli(check_cli, ["--settings-dir", str(self.tmp / "hub"), project_arg(self.tmp / "hub", root, args), *args, *backup_args(self.tmp, args)])
        return code, out + err

    def test_same_and_different_texts_both_fail(self):
        """The report asks for any repeat to fail; both files are named."""
        for second in (self.REPEAT, "export const B = { 'x.open': 'Open file' };\n"):
            with self.subTest(second=second):
                code, out = self.run_check(self.make(second))
                self.assertEqual(code, check_cli.EXIT_FINDINGS)
                self.assertIn("x.open", out)
                self.assertIn("src/strings-a.ts, src/strings-b.ts", out)
                self.assertIn("1 repeated", out)

    def test_unique_keys_pass(self):
        """No repeat, the gate passes."""
        self.assertEqual(self.run_check(self.make(self.UNIQUE))[0], check_cli.EXIT_OK)

    def test_across_resources_of_one_bundle(self):
        """Two resources writing one bundle share its key space."""
        resources = [{**self.RESOURCE, "name": n, "registries": f"src/strings-{n}.ts"} for n in ("a", "b")]
        self.assertEqual(self.run_check(self.make(self.REPEAT, resources))[0], check_cli.EXIT_FINDINGS)

    def test_baseline_and_fail_on_do_not_hide_it(self):
        """A repeat has no value to baseline, so nothing turns it into a pass."""
        root = self.make(self.REPEAT)
        code, out = self.run_check(root, "--init-baseline")
        self.assertEqual(code, check_cli.EXIT_FINDINGS)
        self.assertIn("Baseline created", out)
        self.assertIn("1 repeated", out)
        self.assertTrue(check_cli.bl.baseline_path(root).is_file())
        self.assertEqual(self.run_check(root)[0], check_cli.EXIT_FINDINGS)

    def test_staged_registry_is_judged_as_staged(self):
        """The index bytes decide; a commit that stages only a locale file is not blocked."""
        root = self.make(self.UNIQUE)
        staged = {"src/strings-b.ts": self.REPEAT.encode("utf-8")}
        self.assertEqual(self.run_check(root, "--staged", staged=staged)[0], check_cli.EXIT_FINDINGS)
        put(root, "src/strings-b.ts", self.REPEAT)
        bundle = "l10n/bundle.l10n.de.json"
        only_locale = {bundle: (root / bundle).read_bytes()}
        self.assertEqual(self.run_check(root, "--staged", staged=only_locale)[0], check_cli.EXIT_OK)

    def test_untracked_registry_does_not_block_a_staged_run(self):
        """A registry only the working tree has is not part of the commit being judged."""
        root = self.make(self.REPEAT)

        class Index:
            """The second registry was never added to git."""

            def committed(self, rel):
                """No last commit: every text is judged."""
                return None

            def staged(self):
                """Nothing from the registry resource's sources is staged."""
                return {"l10n/other.json"}

            def read(self, rel):
                """No index bytes for the untracked file."""
                return None if rel == "src/strings-b.ts" else (root / rel).read_bytes()

        project = check_cli.ProjectRef.load(root, "ext")
        repeated: list = []
        index = Index()
        check_cli.bl.scan(project, reader=index.read, only=lambda ref, sources: False, duplicates=repeated)
        self.assertEqual(repeated, [])


class OrphanKeyTests(_Temp):
    """Keys a locale file holds and the English does not."""

    RULE = "audit.orphan_key"

    def orphans(self, block: dict) -> list[tuple[str, str]]:
        """``(file, detail)`` of every orphan finding."""
        return [(f["evidence"], f["detail"]) for f in block["config_findings"] if f["rule_id"] == self.RULE]

    def test_reported_once_per_locale_file(self):
        """One finding per file with the count and the keys."""
        ref = wp.make_project(self.tmp, {"a": "Open"}, {"de": {"a": "Öffnen", "old": "Alt", "older": "Älter"}})
        found = self.orphans(self.audit_block(ref.root))
        self.assertEqual([path for path, _ in found], [wp.ref("de").path])
        self.assertIn("2 key(s)", found[0][1])
        self.assertIn("old, older", found[0][1])

    def test_key_of_another_source_is_not_an_orphan(self):
        """Several English files share one locale file: the union counts."""
        root = self.project(
            "site", [{"name": "site", "adapter": "html_tm", "catalogs": "cat/*.json", "pattern": "tm/{file_tag}.json"}],
            {"cat/a.json": {"h1": "One"}, "cat/b.json": {"h2": "Two"},
             "tm/de.json": {"h1": "Eins", "h2": "Zwei", "gone": "Weg"}})
        found = self.orphans(self.audit_block(root))
        self.assertEqual(len(found), 1)
        self.assertIn("1 key(s)", found[0][1])
        self.assertIn("gone", found[0][1])

    def test_long_lists_are_cut(self):
        """The detail stays readable; the count stays exact."""
        values = {f"k{i:02d}": "x" for i in range(30)}
        ref = wp.make_project(self.tmp, {"a": "Open"}, {"de": values})
        detail = self.orphans(self.audit_block(ref.root))[0][1]
        self.assertIn("30 key(s)", detail)
        self.assertIn("10 more", detail)


if __name__ == "__main__":
    unittest.main()
