"""Code and data rules written for further QA queue reports (rules_qa_code, rules_qa_data).

Why these tests: each rule closes a filed report when it runs and finds
nothing, so each must (a) fire on the reported form, (b) still run and stay
silent on the fixed form, and (c) never pass on a file it could not read.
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

from hub.audit import qa_queue  # noqa: E402
from hub.configcheck import all_rules, checked_rules, run  # noqa: E402
from hub.configcheck import rules_qa_code as code  # noqa: E402
from hub.configcheck import rules_qa_data as data  # noqa: E402


class _Project(unittest.TestCase):
    """A temp project root with write, broken-state and fixed-state helpers."""

    def setUp(self):
        """A temp project root."""
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)

    def tearDown(self):
        """Remove the temp folder."""
        self._tmp.cleanup()

    def write(self, rel: str, text) -> None:
        """Write *text* (or a JSON value) at *rel* under the root, creating folders."""
        path = self.root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text if isinstance(text, str) else json.dumps(text, indent=2), encoding="utf-8")

    def found(self, rule) -> list:
        """Findings of one rule over the root."""
        return run(self.root, "p", rules=[rule])

    def fires(self, rule, fragment: str = "") -> None:
        """The rule runs, finds something, and says *fragment*."""
        found = self.found(rule)
        self.assertTrue(found, rule.rule_id)
        self.assertIn(fragment, " ".join(f.detail for f in found))

    def clean(self, rule) -> None:
        """The rule still applies (so it can close a report) and finds nothing."""
        self.assertEqual(checked_rules(self.root, [rule]), [rule.rule_id])
        self.assertEqual(self.found(rule), [], rule.rule_id)


class CodeRuleTests(_Project):
    """rules_qa_code."""

    def test_model_substring(self):
        """A substring test fires; a parsed comparison passes."""
        self.write("scripts/tools.py", 'if f"arb-translate-model: {model}" not in content:\n    pass\n')
        self.fires(code.MODEL_SUBSTRING, "substring")
        self.write("scripts/tools.py", 'if value_of(content, "arb-translate-model") != model:\n    pass\n')
        self.clean(code.MODEL_SUBSTRING)

    def test_model_family(self):
        """A family substring test fires; a full tag comparison passes."""
        self.write("q.py", '# ollama\nfamily = _MODEL.split(":")[0]\nif not any(family in m for m in models):\n    pass\n')
        self.fires(code.MODEL_FAMILY, "family")
        self.write("q.py", '# ollama\nif _MODEL not in models:\n    pass\n')
        self.clean(code.MODEL_FAMILY)

    def test_owner_gate(self):
        """The early return without agent variables fires; an unconditional gate passes."""
        self.write("scripts/owner_run_gate.py", "    if not signals or _override_set(source):\n        return None\n")
        self.fires(code.AGENT_ONLY_GATE)
        self.write("scripts/owner_run_gate.py", "    if _override_set(source):\n        return None\n")
        self.clean(code.AGENT_ONLY_GATE)

    def test_undeclared_package(self):
        """An import with no declaration fires; any requirements file declaring it passes."""
        self.write("requirements.txt", "rich>=1\n# deep-translator is not listed\n")
        self.write("scripts/t.py", "    from deep_translator import GoogleTranslator\n")
        self.fires(code.UNDECLARED, "deep-translator")
        self.write("requirements-translate.txt", "deep_translator>=1.0\n")
        self.clean(code.UNDECLARED)

    def test_round_up(self):
        """Rounding code and a 100% row with missing strings both fire."""
        self.write("i18n/generate_locales.py", "pct = round(100 * s.translated / needs)\n")
        self.write("i18n/locale_coverage.json", {"locales": {"he": {"coveragePct": 100, "missing": 3}}})
        self.assertEqual(len(self.found(code.ROUND_UP)), 2)
        self.write("i18n/generate_locales.py", "pct = math.floor(100 * s.translated / needs)\n")
        self.write("i18n/locale_coverage.json", {"locales": {"he": {"coveragePct": 99, "missing": 3}}})
        self.clean(code.ROUND_UP)

    def test_coverage_notice(self):
        """An empty table and the viewer claim fire; measured data without the claim passes."""
        self.write("src/l10n/nls-coverage-data.ts", "export const NLS_COVERAGE: Record<string, number> = {};\n")
        self.write("src/l10n/strings-host.ts", "'The database viewer itself is fully localized.'\n")
        self.assertEqual(len(self.found(code.COVERAGE_NOTICE)), 2)
        self.write("src/l10n/nls-coverage-data.ts", "export const NLS_COVERAGE = { de: 90 };\n")
        self.write("src/l10n/strings-host.ts", "'Menus are {0}% translated.'\n")
        self.clean(code.COVERAGE_NOTICE)

    def test_prefetch_isolation(self):
        """A prefetch test without a path redirect fires, even when a comment names the variable."""
        rel = "i18n/tests/test_parallel_prefetch.py"
        self.write(rel, "# writes _PROVENANCE_PATH\nm.prefetch_machine_translations('bn', t)\n")
        self.fires(code.PREFETCH_TEST, "_PROVENANCE_PATH")
        self.write(rel, 'patch(m, "_PROVENANCE_PATH", tmp)\nm.prefetch_machine_translations("bn", t)\n')
        self.clean(code.PREFETCH_TEST)

    def test_english_only_runtime(self):
        """A loader of en.json alone fires; one that reads the display language passes."""
        self.write("src/i18n/locales/en.json", {})
        self.write("src/i18n/l10n.ts", 'import en from "./locales/en.json";\n// reads env.language later\n')
        self.fires(code.ENGLISH_ONLY)
        self.write("src/i18n/l10n.ts", 'import en from "./locales/en.json";\nconst tag = vscode.env.language;\n')
        self.clean(code.ENGLISH_ONLY)

    def test_dotnet_set_steps(self):
        """Steps run for enAU only fire, naming each; the same steps for enGB pass."""
        body = "ResourcesEnAU.FillDictionary(us);\nResourcesEnAU.CheckDictionary();\nvar x = ResourcesEnGB;\n"
        self.write("Layer/B.cs", body)
        self.fires(code.SET_STEPS, "FillDictionary, CheckDictionary")
        self.write("Layer/B.cs", body + "ResourcesEnGB.FillDictionary(us);\nResourcesEnGB.CheckDictionary();\n")
        self.clean(code.SET_STEPS)


class DataRuleTests(_Project):
    """rules_qa_data."""

    def test_glossary(self):
        """No concepts and a damaged file fire; one concept passes."""
        rel = "scripts/translation_glossary.json"
        self.write(rel, {"concepts": []})
        self.fires(data.EMPTY_GLOSSARY, "no concepts")
        self.write(rel, "{broken")
        self.fires(data.EMPTY_GLOSSARY, "not valid JSON")
        self.write(rel, {"concepts": [{"id": "a"}]})
        self.clean(data.EMPTY_GLOSSARY)

    def test_baseline_bug_file(self):
        """A missing cited file fires; an existing one passes."""
        self.write("scripts/x_baseline.json", {"_meta": {"bug": "bugs/085.md"}})
        self.fires(data.BASELINE_BUG, "bugs/085.md")
        self.write("bugs/085.md", "x")
        self.clean(data.BASELINE_BUG)

    def test_concatenated_value(self):
        """A truncated bundle key fires; the joined key passes."""
        self.write("src/l10n/strings-a.ts", "  'a.b':\n    'one '\n    + 'two\\'s',\n")
        self.write("l10n/bundle.l10n.json", {"one ": "one "})
        self.fires(data.CONCATENATED, "a.b")
        self.write("l10n/bundle.l10n.json", {"one two's": "one two's"})
        self.clean(data.CONCATENATED)

    def test_duplicate_key(self):
        """The same key in two registry files fires; distinct keys pass."""
        self.write("src/l10n/strings-a.ts", "  'v.open': 'Open',\n")
        self.write("src/l10n/strings-b.ts", "  'v.open': 'Open',\n")
        self.fires(data.DUPLICATE_KEY, "v.open")
        self.write("src/l10n/strings-b.ts", "  // 'v.open': 'Open',\n  'v.close': 'Close',\n")
        self.clean(data.DUPLICATE_KEY)

    def test_orphan_provenance(self):
        """A record without a bundle key fires; symbolic-keyed provenance does not apply."""
        self.write("l10n/bundle.l10n.de.json", {"Open": "Offnen"})
        self.write("l10n/provenance/de.json", {"Open": "qwen", "Gone": "qwen"})
        self.fires(data.ORPHANS, "1 provenance record(s)")
        self.write("l10n/provenance/de.json", {"Open": "qwen"})
        self.clean(data.ORPHANS)
        self.write("l10n/provenance/de.json", {"panel.open": "qwen"})
        self.assertEqual(checked_rules(self.root, [data.ORPHANS]), [])

    def test_walkthrough_paths(self):
        """A literal markdown path fires in a translated extension; a %key% passes."""
        def manifest(page: str) -> dict:
            """A manifest with one walkthrough step."""
            return {"contributes": {"walkthroughs": [{"steps": [{"media": {"markdown": page}}]}]}}

        self.write("package.json", manifest("media/a.md"))
        self.write("package.nls.de.json", {})
        self.fires(data.WALKTHROUGH, "media/a.md")
        self.write("package.json", manifest("%walk.a%"))
        self.clean(data.WALKTHROUGH)

    def flutter(self, template: dict) -> None:
        """An app with l10n.yaml and a template ARB."""
        self.write("l10n.yaml", "arb-dir: lib/l10n\ntemplate-arb-file: app_en.arb\n")
        self.write("lib/l10n/app_en.arb", template)

    def test_override_keys(self):
        """An override for a removed key fires; pruned overrides pass; a damaged template never passes."""
        self.flutter({"a": "A"})
        rel = "scripts/manual_translation_overrides.json"
        self.write(rel, {"overrides": [{"key": "a"}, {"key": "gone"}]})
        self.fires(data.OVERRIDE_KEYS, "1 of 2")
        self.write(rel, {"overrides": [{"key": "a"}]})
        self.clean(data.OVERRIDE_KEYS)
        self.write("lib/l10n/app_en.arb", "{broken")
        self.fires(data.OVERRIDE_KEYS, "not checked")

    def test_second_english_and_manifest(self):
        """A stale copy, a listed en and an old count each fire; the fixed forms pass."""
        self.flutter({"a": "A", "b": "B"})
        self.write("assets/l10n/app_en.arb", {"a": "old"})
        self.write("assets/l10n/manifest.json", {"templateKeys": 1, "locales": [{"code": "en"}]})
        self.fires(data.SECOND_ENGLISH, "1 key(s) missing, 0 no longer in the template, 1 different")
        self.fires(data.SOURCE_PUBLISHED, "lists en")
        self.fires(data.MANIFEST_BEHIND, "templateKeys is 1, the template has 2")
        self.write("assets/l10n/app_en.arb", {"a": "A", "b": "B"})
        self.write("assets/l10n/manifest.json", {"templateKeys": 2, "locales": [{"code": "de"}]})
        for rule in (data.SECOND_ENGLISH, data.SOURCE_PUBLISHED, data.MANIFEST_BEHIND):
            self.clean(rule)
        # A publish script that only warns keeps the manifest report open.
        self.write("scripts/l10n_cloudflare_publish.py", 'print_yellow("WARN: manifest regeneration failed")\n')
        self.fires(data.MANIFEST_BEHIND, "only warns")

    def test_offered_cultures(self):
        """Cultures with a folder or a suffixed file pass; the others are named."""
        item = ('<data name="Language">\n<value>en-AU:A|en-US:B|zh-CHT:C</value>\n</data>\n')
        self.write("Site/App_GlobalResources/List.resx", item)
        self.write("Site/App_GlobalResources/enAU/Language_enAU.resx", "<root/>")
        self.fires(data.OFFERED_CULTURES, "offered with no resource files: zh-CHT")
        self.write("Site/App_GlobalResources/Language.zh-CHT.resx", "<root/>")
        self.clean(data.OFFERED_CULTURES)

    def test_duplicate_default_sets(self):
        """A second copy fires once; without it the rule runs clean."""
        self.write("Web/App_GlobalResources/_default/List__default.resx", "<root/>")
        self.write("Layer/My Project/List.resx", "<root/>")
        self.write("Layer/My Project/Resources.resx", "<root/>")
        self.fires(data.DUPLICATE_SETS, "1 file(s)")
        (self.root / "Layer/My Project/List.resx").unlink()
        self.clean(data.DUPLICATE_SETS)


class RegistryTests(unittest.TestCase):
    """The new rules are registered and each links a real report in the queue."""

    # The QA queue is local-only (git-ignored: its reports are about private
    # projects), so a public clone skips this link check; the owner's disk runs it.
    @unittest.skipUnless((_SHARED.parents[1] / "bugs" / "qa_queue").is_dir(), "local-only QA queue not present")
    def test_every_rule_links_a_report(self):
        """A misspelled project or identifier in audit_refs would silently link nothing."""
        ids = {r.rule_id for r in all_rules()}
        linked = {check for item in qa_queue.load(_SHARED.parents[1] / "bugs" / "qa_queue") for check in item.checks}
        for rule in code.RULES + data.RULES:
            self.assertIn(rule.rule_id, ids)
            self.assertIn(rule.rule_id, linked)


if __name__ == "__main__":
    unittest.main()
