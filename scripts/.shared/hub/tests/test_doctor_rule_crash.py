"""One raising settings rule becomes one visible note; the other rules still report (doctor, audit --doctor).

Why these tests: ``doctor_findings`` used to call ``configcheck.run`` without ``failures``, so one
rule bug ended the command with its exception and hid every other finding.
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
import io  # noqa: E402
import json  # noqa: E402
import tempfile  # noqa: E402
import types  # noqa: E402
import unittest  # noqa: E402
from unittest import mock  # noqa: E402

from hub.cli import audit as audit_cmd  # noqa: E402
from hub.cli import doctor  # noqa: E402
from hub.configcheck import rules_locales  # noqa: E402
from hub.configcheck.runner import Rule  # noqa: E402


def _boom(_root):
    """A rule body that always fails, standing for a rule bug."""
    raise RuntimeError("rule bug")


def _bad_rule():
    """A Rule whose check raises, built from the real Rule fields."""
    template = rules_locales.LISTS_DISAGREE
    kwargs = {f: getattr(template, f) for f in Rule.__dataclass_fields__}
    kwargs.update(rule_id="test.bad", applies=lambda _r: True, check=_boom)
    return Rule(**kwargs)


class DoctorRuleCrashTests(unittest.TestCase):
    """A crashing rule is one note; the findings of the rules after it remain."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="doctor_crash_")
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        for name, text in {"a.py": 'LOCALES = ["de", "fr", "ja"]\n', "b.py": 'LOCALES = ["de", "fr", "ja"]\n',
                           "c.py": 'TARGET_LOCALES = ["de", "fr", "ja", "ko"]\n'}.items():
            (self.root / name).write_text(text, encoding="utf-8")
        patcher = mock.patch("hub.configcheck.runner.all_rules",
                             return_value=[_bad_rule(), rules_locales.LISTS_DISAGREE])
        patcher.start()
        self.addCleanup(patcher.stop)

    def _doctor_json(self):
        """Run ``doctor --json`` on the fixture; returns (exit code, parsed items)."""
        target = types.SimpleNamespace(root=self.root, name="fixture", hub_config=None)
        args = types.SimpleNamespace(config="fixture", json=True)
        out = io.StringIO()
        with mock.patch.object(doctor._common, "resolve_project", return_value=target), \
                mock.patch.object(doctor._common, "hub_root", return_value=self.root), \
                contextlib.redirect_stdout(out):
            code = doctor.run(args)
        return code, json.loads(out.getvalue())

    def test_findings_survive_one_crash(self):
        """doctor_findings with failures returns the later rule's finding and records the crash."""
        failures: list = []
        found = audit_cmd.doctor_findings(self.root, "fixture", failures=failures)
        self.assertEqual([f["rule_id"] for f in found], ["locales.lists_disagree"])
        self.assertEqual([rule_id for rule_id, _e in failures], ["test.bad"])
        self.assertIn("rule bug", failures[0][1])

    def test_without_failures_still_raises(self):
        """Callers that never asked for isolation keep the old behavior."""
        with self.assertRaises(RuntimeError):
            audit_cmd.doctor_findings(self.root, "fixture")

    def test_doctor_json_has_the_note_and_exits_1(self):
        """doctor --json lists the failed note beside the real finding and never reads as clean."""
        code, items = self._doctor_json()
        self.assertEqual(code, 1)
        self.assertEqual([i["rule_id"] for i in items], ["locales.lists_disagree", "settings.check_failed"])

    def test_doctor_crash_only_is_not_clean(self):
        """Only a crashed rule and no findings still exits 1."""
        (self.root / "c.py").unlink()
        code, items = self._doctor_json()
        self.assertEqual(code, 1)
        self.assertEqual([i["rule_id"] for i in items], ["settings.check_failed"])


if __name__ == "__main__":
    unittest.main()
