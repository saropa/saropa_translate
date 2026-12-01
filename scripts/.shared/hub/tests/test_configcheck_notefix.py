"""Every settings note carries its fix (owner rule: no warning without its fix).

Why these tests: the Audit screen listed 64 near-identical notes with no way out. Each rule the
generator can emit must have its own sentence (and a title for its group), so a rule added later
without one fails here instead of reaching the screen as a bare warning.
"""
from __future__ import annotations

import sys
from pathlib import Path

# Cache isolation first (repo rule), then the hub test environment.
_SHARED = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(_SHARED / "i18n" / "tests"))
import _isolation  # noqa: E402,F401
import _hub_env  # noqa: E402,F401  (after _isolation)

import unittest  # noqa: E402

from hub.configcheck import notefix, runner  # noqa: E402
from hub.l10n import t  # noqa: E402


class NoteFixTests(unittest.TestCase):
    """The fix lookup and the group titles."""

    def test_every_rule_has_its_own_sentence(self):
        """A rule without its own health.fix key would fall back to the generic sentence."""
        generic = t("health.fix._generic")
        for rule in runner.all_rules():
            fix = notefix.fix_for(rule.rule_id)
            self.assertNotEqual(fix, generic, rule.rule_id)
            self.assertNotEqual(fix, f"health.fix.{rule.rule_id}", rule.rule_id)

    def test_health_own_kinds_have_fix_and_title(self):
        """The two kinds the health check makes itself carry a fix and a title too."""
        for rule_id in ("settings.manifest_not_listed", "settings.check_failed"):
            self.assertNotEqual(notefix.fix_for(rule_id), t("health.fix._generic"))
            self.assertNotEqual(notefix.title_for(rule_id, {}), rule_id)

    def test_unknown_rule_gets_the_generic_sentence(self):
        """A rule with no sentence still shows a fix, never a bare warning."""
        self.assertEqual(notefix.fix_for("test.unknown_rule"), t("health.fix._generic"))

    def test_decorate_adds_fix_and_title(self):
        """decorate fills both fields from the registry summaries."""
        notes = [{"rule_id": "manifest.literal_string", "severity": "medium", "detail": "d", "evidence": "package.json:3"}]
        summaries = {r.rule_id: r.summary for r in runner.all_rules()}
        out = notefix.decorate(notes, summaries)
        self.assertEqual(out[0]["title"], summaries["manifest.literal_string"])
        self.assertIn("package.nls.json", out[0]["fix"])


if __name__ == "__main__":
    unittest.main()
