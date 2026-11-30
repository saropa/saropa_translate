"""The agent access setting ``agents.access`` (WS25 task 3, owner ruling D36).

Why: D36 makes agent access a user setting with five levels and
``user_directed`` as the default. These tests pin the default, the
validators the configuration screens go through (C15), the per-project
override and unattended caps, the fail-closed reading of a damaged file,
and which tools each level lists.
"""
from __future__ import annotations

import sys
from pathlib import Path

# Cache isolation first (repo rule), then the hub test environment.
_SHARED = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(_SHARED / "i18n" / "tests"))
import _isolation  # noqa: E402,F401
import _hub_env  # noqa: E402,F401  (after _isolation)

sys.path.insert(0, str(_hub_env.fixture_dir("ws25")))
import ws25_hub as wh  # noqa: E402

import tempfile  # noqa: E402
import unittest  # noqa: E402

from hub import settings  # noqa: E402
from hub.l10n import configure  # noqa: E402
from hub.mcp import access, tools  # noqa: E402

CAPS = {"max_strings": 200, "max_gpu_hours": 1.5, "window": "overnight"}


class _Hub(unittest.TestCase):
    """A temp hub with the synthetic project registered and approved."""

    @classmethod
    def setUpClass(cls):
        """English messages regardless of the machine's locale."""
        configure(locale="en")

    def setUp(self):
        """The temp hub."""
        self._tmp = tempfile.TemporaryDirectory(prefix="saropa_ws25_access_")
        self.root, _ = wh.make_hub(Path(self._tmp.name))

    def tearDown(self):
        """Remove the temp folder."""
        self._tmp.cleanup()


class DefaultTests(_Hub):
    """D36: user_directed unless the user picks another level."""

    def test_default_is_user_directed(self):
        """A new hub: user_directed for the hub and for the project; no caps, so no unattended."""
        self.assertEqual(access.for_project(self.root).level, access.USER_DIRECTED)
        got = access.for_project(self.root, wh.NAME)
        self.assertEqual(got.level, access.USER_DIRECTED)
        self.assertIsNone(got.caps)
        self.assertIsNone(got.act_refusal())

    def test_levels_in_order(self):
        """The menu lists the five levels, narrowest first."""
        self.assertEqual(access.LEVELS, ("off", "read", "ask", "user_directed", "unattended"))


class ValidatorTests(_Hub):
    """Changes go through C15 and its validators."""

    def test_shared_level_change(self):
        """Every level is accepted; anything else is refused with the allowed list."""
        for level in access.LEVELS:
            wh.set_access(self.root, level)
            self.assertEqual(access.for_project(self.root).level, level)
        bad = settings.apply_change({"scope": "shared", "path": "shared.agents.access", "value": "always",
                                     "reason": "t"}, self.root, actor="test", now=wh.NOW)
        self.assertEqual(bad.status, settings.INVALID)
        self.assertIn("user_directed", bad.problems[0])

    def test_project_override_wins(self):
        """A project's own level wins over the shared one; null uses the shared one."""
        wh.set_access(self.root, access.READ)
        wh.set_access(self.root, access.ASK, project=wh.NAME)
        self.assertEqual(access.for_project(self.root, wh.NAME).level, access.ASK)
        wh.set_access(self.root, None, project=wh.NAME)
        self.assertEqual(access.for_project(self.root, wh.NAME).level, access.READ)

    def test_caps_need_every_field(self):
        """Unattended caps need strings, GPU hours and an idle or overnight window."""
        problems = access.check_project({"access": "unattended", "unattended": {"max_strings": 0}}, "w")
        self.assertTrue(any("max_strings" in p for p in problems))
        self.assertTrue(any("max_gpu_hours" in p for p in problems))
        self.assertTrue(any("window" in p for p in problems))
        self.assertEqual(access.check_project({"access": None, "unattended": CAPS}, "w"), [])
        self.assertTrue(access.check_project({"access": "x", "extra": 1, "unattended": None}, "w"))


class UnattendedTests(_Hub):
    """D36: unattended only inside caps the user set for the project."""

    def test_unattended_without_caps_refused(self):
        """No caps: act tools refuse, and the level an agent job is checked against is read."""
        wh.set_access(self.root, access.UNATTENDED)
        got = access.for_project(self.root, wh.NAME)
        self.assertIn("caps", got.act_refusal())
        self.assertEqual(got.effective, access.READ)

    def test_unattended_with_caps(self):
        """Caps set: acting is allowed and the caps are read back."""
        wh.set_access(self.root, access.UNATTENDED, project=wh.NAME, caps=CAPS)
        got = access.for_project(self.root, wh.NAME)
        self.assertIsNone(got.act_refusal())
        self.assertEqual(got.caps, access.Caps(200, 1.5, "overnight"))
        self.assertEqual(got.effective, access.UNATTENDED)


class DamageTests(_Hub):
    """A damaged settings file never widens access."""

    def test_damaged_shared_file_reads_as_read(self):
        """Unreadable JSON: level read, flagged as damaged."""
        folder = self.root / "settings"
        folder.mkdir(exist_ok=True)
        (folder / "shared.json").write_text("{not json", encoding="utf-8")
        got = access.for_project(self.root, wh.NAME)
        self.assertEqual((got.level, got.damaged), (access.READ, True))

    def test_invalid_stored_value_reads_as_read(self):
        """A stored level that fails the validator is damage, not a wider level."""
        self.assertEqual(access.resolve({"access": "everything"}).level, access.READ)


class ListingTests(_Hub):
    """Which tools each level lists."""

    def names(self, level: str) -> set[str]:
        """Tool names listed at *level*."""
        return {tool.name for tool in tools.listed(access.Access(level, access.Caps(1, 1.0, "idle")))}

    def test_listing_per_level(self):
        """off: none; read: no act tools; ask and above: every tool."""
        acts = {t.name for t in tools.TOOLS if t.tier == tools.ACT}
        self.assertEqual(self.names(access.OFF), set())
        self.assertFalse(self.names(access.READ) & acts)
        self.assertIn("hub_status", self.names(access.READ))
        for level in (access.ASK, access.USER_DIRECTED, access.UNATTENDED):
            self.assertEqual(self.names(level), {t.name for t in tools.TOOLS})

    def test_listing_uses_the_widest_level(self):
        """A project allowed more than the hub still gets its tools listed; calls check per project."""
        wh.set_access(self.root, access.OFF)
        wh.set_access(self.root, access.READ, project=wh.NAME)
        self.assertEqual(tools.widest(self.root).level, access.READ)

    def test_every_act_tool_is_destructive(self):
        """Act tools carry destructiveHint, so clients ask the user before each call (D36)."""
        for tool in tools.TOOLS:
            hints = tool.describe()["annotations"]
            self.assertEqual(hints["destructiveHint"], tool.tier == tools.ACT, tool.name)
            self.assertEqual(hints["readOnlyHint"], tool.tier != tools.ACT, tool.name)
            self.assertFalse(hints["openWorldHint"])


if __name__ == "__main__":
    unittest.main()
