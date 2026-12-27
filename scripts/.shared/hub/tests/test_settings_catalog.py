"""Settings catalog (plan ``settings_ui.md`` step 1) and its place in ``settings show``.

Why these tests: the catalog is the one list every settings screen, the
allow-list and the inventory test read. The owner requires every setting to
have a control and an (i) explanation in plain narrative words, so a row
without a control (or a read-only display with its reason), without a label
or without an explanation fails here. The VS Code rows are written by hand
(package.json is not shipped with the tool), so they are pinned to
package.json. Effective defaults must be the values the code applies (plan
gap G4: 6 hours, 3 failures), never "no limit".
"""
from __future__ import annotations

import sys
from pathlib import Path

# Cache isolation first (repo rule), then the hub test environment.
_SHARED = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(_SHARED / "i18n" / "tests"))
import _isolation  # noqa: E402,F401
import _hub_env  # noqa: E402,F401  (after _isolation)

import contextlib  # noqa: E402
import datetime  # noqa: E402
import io  # noqa: E402
import json  # noqa: E402
import re  # noqa: E402
import tempfile  # noqa: E402
import unittest  # noqa: E402

from hub import cli, settings  # noqa: E402
from hub.l10n import load_locale  # noqa: E402
from hub.settings import catalog, overrides  # noqa: E402

NOW = datetime.datetime(2026, 12, 1, 10, 0, 0, tzinfo=datetime.timezone.utc)
PACKAGE = _hub_env.REPO / "extension" / "package.json"
# Rows per store, plan section 1: A 22, B 59, C 11, D 12, E 3, F 1, G 28, H 1 (137 in all).
# B60 (protected folders) was added by plan step 9 (ruling O-S5); B61 is the Ollama model folder; C12 the nearby
# texts switch (issue 4 of the prompt review). B62 is "Always remove broken translations" (C12 points 1-2); B63 is how many backups per project stay.
# C13 formats the JSON language files after a run and in Repair (owner request).
# D13 and D14 are the product description and audience every translation request carries.
EXPECTED = {"A": 25, "B": 63, "C": 13, "D": 14, "E": 3, "F": 1, "G": 28, "H": 1}
# Style guide 3.3 words banned on everyone's screens. "key" is left out: it names the service access
# codes the Engines screen already calls keys. Developer-only rows are allowed these words (guide 3.3).
BANNED = ("audit", "scan", "doctor", "hub", "registry", "register", "registered", "locale", "catalog",
          "resource", "resources", "bundle", "finding", "findings", "severity", "hard", "soft", "baseline",
          "provenance", "endpoint", "port", "daemon", "purge", "levels", "vram", "flags", "options",
          "arguments", "stdout", "quant")
# First-person words are banned in user-facing copy (global rule). Matched case-sensitively, so "US"
# (US English spelling) is not mistaken for "us".
FIRST_PERSON = ("I", "we", "We", "me", "my", "My", "our", "Our", "us", "Us")
# Style guide rule 6: 20 words or fewer per sentence.
MAX_WORDS = 20
_SENTENCE = re.compile(r"(?<=[.!?])\s+")
_WORD = re.compile(r"[A-Za-z][A-Za-z']*")


def _english() -> dict[str, str]:
    """The English strings of every area (the source language of the explanations)."""
    strings, _problems = load_locale("en")
    return strings


class CatalogShapeTests(unittest.TestCase):
    """Every row and group is complete: control, group, text."""

    @classmethod
    def setUpClass(cls):
        """Build the catalog and load English once for the class."""
        cls.rows = catalog.rows()
        cls.text = _english()

    def test_row_count_per_store_matches_plan(self):
        """148 rows with ids A1-A25, B1-B63, C1-C13 ... H1, none twice, none missing."""
        ids = [r.id for r in self.rows]
        self.assertEqual(len(ids), len(set(ids)), "a row id is listed twice")
        expected = {f"{letter}{n}" for letter, count in EXPECTED.items() for n in range(1, count + 1)}
        self.assertEqual(set(ids), expected)

    def test_every_row_has_a_control(self):
        """A known control, a known store and group; read-only rows carry a reason."""
        group_ids = {g.id for g in catalog.GROUPS}
        for row in self.rows:
            with self.subTest(row=row.id):
                self.assertIn(row.control, catalog.CONTROLS)
                self.assertIn(row.store, catalog.STORES)
                self.assertIn(row.group, group_ids)
                # A read-only display is acceptable only with the reason shown beside it.
                if row.control == catalog.CONTROL_READONLY:
                    self.assertIsNotNone(row.read_only, "read-only display without a reason")

    def test_every_row_and_group_has_label_and_explanation(self):
        """The (i) text and label exist in English, and every reason and confirm key resolves."""
        for row in self.rows:
            for key in (row.label_key, row.about_key, row.reason_key, row.confirm_key):
                # Reason and confirm keys are optional; when named they must exist.
                if key is None:
                    continue
                with self.subTest(row=row.id, key=key):
                    self.assertTrue(self.text.get(key, "").strip(), f"missing text {key}")
        for group in catalog.GROUPS:
            for key in (group.label_key, group.about_key):
                with self.subTest(group=group.id, key=key):
                    self.assertTrue(self.text.get(key, "").strip(), f"missing text {key}")

    def test_no_unused_strings(self):
        """Every key of the settings area belongs to a row, group, reason, confirm or override fix (no stale text)."""
        # The override fixes (plan step 2) are the area's only keys outside the catalog rows and groups.
        used = {g.label_key for g in catalog.GROUPS} | {g.about_key for g in catalog.GROUPS} | set(overrides.FIX_KEYS)
        for row in self.rows:
            used |= {k for k in (row.label_key, row.about_key, row.reason_key, row.confirm_key) if k}
        area = {k for k in self.text if k.startswith("settings.")}
        self.assertEqual(area - used, set())

    def test_explanations_are_narrative_plain_sentences(self):
        """Two or more full sentences, each 20 words or fewer, no first person."""
        for row in self.rows:
            about = self.text[row.about_key]
            with self.subTest(row=row.id):
                sentences = [s for s in _SENTENCE.split(about.strip()) if s]
                self.assertGreaterEqual(len(sentences), 2, f"not a narrative paragraph: {about!r}")
                for sentence in sentences:
                    self.assertTrue(sentence.endswith((".", "!", "?")), f"unfinished sentence: {sentence!r}")
                    self.assertLessEqual(len(_WORD.findall(sentence)), MAX_WORDS, f"long sentence: {sentence!r}")
                words = set(_WORD.findall(about))
                self.assertFalse(words & set(FIRST_PERSON), f"first person in {about!r}")

    def test_no_banned_words_on_everyone_screens(self):
        """Labels, explanations, reasons and confirms of non-developer rows and groups avoid guide 3.3 words."""
        groups = {g.id: g for g in catalog.GROUPS}
        keys: list[str] = []
        for group in catalog.GROUPS:
            # Developer groups may use technical words (guide 3.3 allow-list).
            if not group.developer:
                keys += [group.label_key, group.about_key]
        for row in self.rows:
            if row.developer or groups[row.group].developer:
                continue
            keys += [k for k in (row.label_key, row.about_key, row.reason_key, row.confirm_key) if k]
        for key in keys:
            words = {w.lower() for w in _WORD.findall(self.text[key])}
            with self.subTest(key=key):
                self.assertFalse(words & set(BANNED), f"banned word in {key}: {words & set(BANNED)}")

    def test_everyone_groups_have_at_most_seven_controls(self):
        """Plan principle 9: one control per joint name; read-only rows are displays, not controls."""
        for group in catalog.GROUPS:
            # Developer groups are exempt: they list exact values for people who build the tool.
            if group.developer:
                continue
            controls = {r.joint or r.id for r in self.rows
                        if r.group == group.id and r.control != catalog.CONTROL_READONLY and not r.developer}
            with self.subTest(group=group.id):
                self.assertLessEqual(len(controls), 7, sorted(controls))

    def test_every_group_is_used_and_placed(self):
        """No empty group, and every group sits in a known place."""
        for group in catalog.GROUPS:
            with self.subTest(group=group.id):
                self.assertIn(group.place, catalog.PLACES)
                self.assertTrue(any(r.group == group.id for r in self.rows), "empty group")

    def test_choices_include_default_where_fixed(self):
        """A pick or segments row with fixed choices offers its own default (else the screen cannot show it)."""
        for row in self.rows:
            # Free choices, per-language maps and preset controls are not fixed lists of the default value.
            # Unattended caps default to null, shown as "not allowed until set", never as a choice.
            if (not row.choices or row.control not in ("pick", "segments")
                    or row.joint in ("auto_pause", "reuse", "unattended")):
                continue
            with self.subTest(row=row.id):
                self.assertIn(row.default, row.choices)


class ProgressNeverTests(unittest.TestCase):
    """B33's "Never" is one value in the catalog, the screen and the helper.

    Fix: the catalog listed null for "Never" while the screen saved 0 (a saved null removes the value
    and the default 25 comes back). The list now holds 0, and every listed value is one the helper
    accepts, so the list the screen offers can always be saved.
    """

    def test_never_is_zero_and_every_choice_is_accepted_by_the_helper(self):
        """No null in the list; each choice passes the helper's own check of daemon settings."""
        from daemon import settings as daemon_settings
        row = next(r for r in catalog.rows() if r.id == "B33")
        self.assertNotIn(None, row.choices)
        self.assertIn(0, row.choices)
        for choice in row.choices:
            with self.subTest(choice=choice):
                self.assertEqual(daemon_settings.check({"alerts": {"progress_pct": choice}}), [])
        # A null is refused by the helper, which is why it cannot stand for "Never".
        self.assertTrue(daemon_settings.check({"alerts": {"progress_pct": None}}))


class VsCodeRowsTests(unittest.TestCase):
    """Rows A1-A25 match the extension's package.json, both ways."""

    def test_package_settings_match_catalog(self):
        """Every saropaTranslate.* setting is a catalog row with the same default, and no extra rows exist."""
        package = json.loads(PACKAGE.read_text(encoding="utf-8"))
        config = package["contributes"]["configuration"]
        # package.json may hold one configuration object or a list of them.
        blocks = config if isinstance(config, list) else [config]
        declared = {name: spec.get("default") for block in blocks for name, spec in block["properties"].items()}
        rows = {r.path: r for r in catalog.rows() if r.store == catalog.STORE_VSCODE}
        # Saved UI state of one control on Setup > Engine (the hidden legacy NLLB row): a flag the extension
        # keeps, not an option of the tool, so the catalog has no row for it.
        state_only = {"saropaTranslate.nllbHidden"}
        self.assertEqual(set(declared) - state_only, set(rows))
        for name, default in declared.items():
            if name in state_only:
                continue
            with self.subTest(setting=name):
                # Include setting name and store in the assertion message to pinpoint mismatches immediately.
                self.assertEqual(
                    rows[name].default,
                    default,
                    f"catalog default for {name} ({rows[name].id}) != package.json default",
                )


class EffectiveTests(unittest.TestCase):
    """``settings show`` reports the catalog and the value in use."""

    def setUp(self):
        """A temp tool data folder with an empty project list."""
        self._tmp = tempfile.TemporaryDirectory(prefix="saropa_catalog_test_")
        self.root = Path(self._tmp.name)
        (self.root / "registry.json").write_text(json.dumps({"schema": "registry.v1", "projects": {}}),
                                                 encoding="utf-8")

    def tearDown(self):
        """Remove the temp folder."""
        self._tmp.cleanup()

    def change(self, path: str, value) -> None:
        """Apply one shared change at the fixed test time and require it to apply."""
        result = settings.apply_change({"scope": "shared", "path": path, "value": value, "reason": "test"},
                                       self.root, actor="test", now=NOW)
        self.assertEqual(result.status, settings.APPLIED, result.problems)

    def test_defaults_are_the_values_applied(self):
        """Plan gap G4: nothing saved shows 6 hours and 3 failures, from the code that applies them."""
        effective = settings.view(self.root)["effective"]
        self.assertEqual(effective["B10"], {"value": 6.0, "source": "default"})
        self.assertEqual(effective["B13"], {"value": 3, "source": "default"})
        self.assertEqual(effective["B2"], {"value": ["fr"], "source": "default"})
        self.assertEqual(effective["B7"]["value"], "23:30")
        self.assertEqual(effective["B19"]["value"], 300.0)
        self.assertEqual(effective["B59"]["value"], "user_directed")
        self.assertEqual(effective["B3"], {"value": None, "source": "default"})

    def test_saved_values_are_marked_saved(self):
        """A saved value is reported as saved; a saved null falls back to the default the code applies."""
        self.change("shared.schedule.max_gpu_hours_per_night", 2)
        # Saved first, then cleared, so the null is really stored (null on nothing is "unchanged").
        self.change("shared.limits.max_validation_failures", 5)
        self.change("shared.limits.max_validation_failures", None)
        self.change("shared.engine.temperature", 0.2)
        effective = settings.view(self.root)["effective"]
        self.assertEqual(effective["B10"], {"value": 2, "source": "saved"})
        self.assertEqual(effective["B13"], {"value": 3, "source": "default"})
        self.assertEqual(effective["B42"], {"value": 0.2, "source": "saved"})

    def test_effective_covers_only_tool_shared_rows(self):
        """Exactly the B rows; VS Code, project, environment and extension rows are read elsewhere."""
        effective = settings.view(self.root)["effective"]
        self.assertEqual(set(effective), {f"B{n}" for n in range(1, 64)})

    def test_ollama_model_folder_row(self):
        """B61 is the Ollama model folder: a shared folder row in its own Ollama group that stores the path only and
        is cleared with null; its value is the same engine.ollama_models Engines > unused files writes."""
        row = next(r for r in catalog.rows() if r.id == "B61")
        self.assertEqual((row.control, row.group, row.path), ("folder", "ollama", "engine.ollama_models"))
        self.assertIsNone(row.default)
        self.assertFalse(row.read_only)
        text = _english()
        self.assertEqual(text["settings.row.b61.label"], "Ollama model folder")
        self.assertIn("OLLAMA_MODELS", text["settings.row.b61.about"])
        # No value saved: the effective value is null, i.e. Ollama's own choice.
        self.assertIsNone(settings.view(self.root)["effective"]["B61"]["value"])

    def test_ollama_model_folder_saves_path_and_clears(self):
        """Choosing a folder stores only its path under engine.ollama_models; Clear (null) returns to Ollama's own choice."""
        def change(value):
            return settings.apply_change({"scope": "shared", "path": "shared.engine.ollama_models", "value": value,
                                          "reason": "test"}, self.root, actor="test", now=NOW)
        self.assertEqual(change("D:/models").status, settings.APPLIED)
        self.assertEqual(settings.view(self.root)["effective"]["B61"]["value"], "D:/models")
        self.assertEqual(change(None).status, settings.APPLIED)
        self.assertIsNone(settings.view(self.root)["effective"]["B61"]["value"])
        # A blank string is refused: clearing is null, never an empty path.
        self.assertEqual(change("  ").status, settings.INVALID)

    def test_show_json_includes_catalog_with_text(self):
        """The CLI prints the catalog with resolved labels and explanations and the effective block."""
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = cli.main(["--ui-locale", "en", "--settings-dir", str(self.root), "settings", "show", "--json"])
        self.assertEqual(code, 0)
        data = json.loads(out.getvalue())
        self.assertIn("effective", data)
        rows = {r["id"]: r for r in data["catalog"]["rows"]}
        self.assertEqual(len(rows), 148)
        self.assertEqual(rows["B10"]["label"], "Graphics card hours per night")
        self.assertTrue(rows["B10"]["about"].startswith("The most hours"))
        # Developer status is inherited from the group, and read-only rows carry their reason text.
        self.assertTrue(rows["B49"]["developer"])
        self.assertTrue(rows["G6"]["read_only"])
        self.assertTrue(rows["G6"]["read_only_reason"])
        self.assertTrue(rows["C5"]["confirm"])
        self.assertEqual([g["id"] for g in data["catalog"]["groups"]][:2], ["languages", "schedule"])


if __name__ == "__main__":
    unittest.main()
