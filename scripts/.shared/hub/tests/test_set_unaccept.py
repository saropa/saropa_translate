"""``set --unaccept-finding``: the undo of "It's fine" (W2-15).

Why: "It's fine" records an accepted finding and, for a value the machine
wrote, protects it from later machine runs. The undo must report the finding
again and lift only the protection the acceptance added: a value a person
typed stays protected, and no catalog file ever changes. Temp projects only.
"""
from __future__ import annotations

import sys
from pathlib import Path

# Cache isolation first (repo rule), then the hub test environment.
_SHARED = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(_SHARED / "i18n" / "tests"))
import _isolation  # noqa: E402,F401
import _hub_env  # noqa: E402,F401  (after _isolation)

sys.path.insert(0, str(_hub_env.fixture_dir("write")))
import write_project as wp  # noqa: E402

import tempfile  # noqa: E402
import unittest  # noqa: E402

from hub.cli import set as set_cli  # noqa: E402
from hub.l10n import configure  # noqa: E402
from hub.memory._common import StringId  # noqa: E402
from hub.memory.protected import ProtectedStore  # noqa: E402

SID = StringId(wp.ref("de").path, "a", "de")
FINDING = "parity.count"
# The English has {0}; this value lacks it, so it carries the finding.
BROKEN = "Öffnen"


class UnacceptTests(unittest.TestCase):
    """Accept, then undo, on a value already in the file."""

    @classmethod
    def setUpClass(cls):
        """English messages regardless of the machine's locale."""
        configure(locale="en")

    def setUp(self):
        """German holds a broken value that the hub never recorded as a person's."""
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.tmp = Path(self._tmp.name)
        self.project = wp.make_project(self.tmp, {"a": "Open {0}", "b": "Save"}, {"de": {"a": BROKEN}})
        # "It's fine" and its undo write the project's own records: a registered, approved project by name.
        self.name = wp.approve(self.tmp / "hub", self.project)

    def run_set(self, *args) -> tuple[int, str]:
        """Run ``set`` for key a in German."""
        code, out, err = wp.run_cli(set_cli, ["--settings-dir", str(self.tmp / "hub"), self.name,
                                              "a", "de", *args, "--backup-root", str(self.tmp / "backups")])
        return code, out + err

    def accept(self, value: str = BROKEN):
        """It's fine."""
        code, out = self.run_set(value, "--accept-finding", FINDING, "--reason", "label only")
        self.assertEqual(code, 0, out)

    def store(self) -> ProtectedStore:
        """A fresh read of the project's history."""
        return ProtectedStore.for_project(self.project.root)

    def file_bytes(self) -> bytes:
        """The German catalog."""
        return (self.project.root / wp.ref("de").path).read_bytes()

    def test_undo_restores_the_state_before(self):
        """The finding is reported again, the protection is lifted, no catalog byte changes."""
        before = self.file_bytes()
        self.accept()
        self.assertIn(FINDING, self.store().accepted_findings(SID, BROKEN))
        self.assertIsNotNone(self.store().protection(SID))
        code, out = self.run_set("--unaccept-finding", FINDING)
        self.assertEqual(code, set_cli.EXIT_OK, out)
        self.assertEqual(self.store().accepted_findings(SID, BROKEN), frozenset())
        self.assertIsNone(self.store().protection(SID))
        self.assertEqual(self.file_bytes(), before)

    def test_accept_again_after_undo(self):
        """The undo is not permanent: It's fine works a second time, and can be undone again."""
        self.accept()
        self.run_set("--unaccept-finding", FINDING)
        self.accept()
        self.assertIn(FINDING, self.store().accepted_findings(SID, BROKEN))
        self.assertEqual(self.run_set("--unaccept-finding", FINDING)[0], 0)
        self.assertIsNone(self.store().protection(SID))

    def test_hand_written_value_stays_protected(self):
        """A value typed and accepted in one step keeps its protection after the undo."""
        self.accept("Aufmachen")
        self.assertEqual(self.run_set("--unaccept-finding", FINDING)[0], 0)
        self.assertEqual(self.store().protection(SID).value, "Aufmachen")
        self.assertEqual(self.store().accepted_findings(SID, "Aufmachen"), frozenset())

    def test_protection_from_before_stays(self):
        """Already a person's value when accepted: the undo leaves the protection."""
        self.store().protect(SID, BROKEN, "reviewed", "owner")
        self.accept()
        self.run_set("--unaccept-finding", FINDING)
        self.assertEqual(self.store().protection(SID).tier, "manual")

    def test_nothing_to_undo_is_refused(self):
        """Not accepted: exit 1 and no record is added."""
        code, out = self.run_set("--unaccept-finding", FINDING)
        self.assertEqual(code, set_cli.EXIT_REFUSED, out)
        self.assertIn("not accepted", out)
        self.assertEqual(self.store().records(), [])

    def test_takes_no_value_or_other_write(self):
        """A value, --remove or --accept-finding beside it is a usage error."""
        for extra in (["x"], ["--remove"], ["--accept-finding", FINDING, "--reason", "r"]):
            code, out = self.run_set(*extra, "--unaccept-finding", FINDING)
            self.assertEqual(code, set_cli.EXIT_USAGE, out)


if __name__ == "__main__":
    unittest.main()
