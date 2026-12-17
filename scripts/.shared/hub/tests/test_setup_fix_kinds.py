"""Every setup fix kind is handled in exactly one place.

``FIX_KINDS`` kinds are applied by ``setup fix`` through ``fixes.FIX_HANDLERS``; ``make_default`` (outside
``FIX_KINDS``) is run by the Setup screen as ``engines make-default`` and listed in
``fixes.SCREEN_RUN_KINDS``. A new kind added to a check without a handler, or listed in both tables,
fails here instead of failing on a user's click.
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

# Cache isolation first (repo rule), then the hub test environment.
_TESTS = Path(__file__).resolve().parent
sys.path.insert(0, str(_TESTS.parents[1] / "i18n" / "tests"))
import _isolation  # noqa: E402,F401
sys.path.insert(0, str(_TESTS))
import _hub_env  # noqa: E402,F401  (after _isolation)

import unittest  # noqa: E402

from hub.l10n import Localizer  # noqa: E402
from hub.setup import fixes, items  # noqa: E402

_SETUP = _TESTS.parent / "setup"


class FixKindRegistryTests(unittest.TestCase):
    """The handler tables cover every fix kind once."""

    def test_every_kind_has_exactly_one_handler(self):
        """FIX_KINDS plus make_default equals the union of the two tables, and the tables do not overlap."""
        every = set(items.FIX_KINDS) | {items.MAKE_DEFAULT}
        applied, screen = set(fixes.FIX_HANDLERS), set(fixes.SCREEN_RUN_KINDS)
        self.assertEqual(applied & screen, set(), "a kind is handled in two places")
        self.assertEqual(applied | screen, every)
        # The hub applies exactly FIX_KINDS; the screen runs exactly make_default.
        self.assertEqual(applied, set(items.FIX_KINDS))
        self.assertEqual(screen, {items.MAKE_DEFAULT})
        self.assertTrue(all(callable(h) for h in fixes.FIX_HANDLERS.values()))

    def test_every_kind_a_check_emits_is_registered(self):
        """Every ``fix_kind=NAME`` in the setup modules names a registered kind (no constant left out)."""
        names = set()
        for path in _SETUP.glob("*.py"):
            names |= set(re.findall(r"fix_kind=([A-Z_]+)\b", path.read_text(encoding="utf-8")))
        self.assertTrue(names, "the scan found no fix kinds")
        registered = set(fixes.FIX_HANDLERS) | set(fixes.SCREEN_RUN_KINDS)
        emitted = {getattr(items, n) for n in names}
        self.assertEqual(emitted - registered, set())

    def test_unhandled_kind_raises(self):
        """A kind with no handler (including the screen-run one) is an error in ``_run``, never a silent no-op."""
        for kind in (items.MAKE_DEFAULT, "no_such_kind", None):
            with self.assertRaises(ValueError):
                fixes._run(kind, {}, items.SetupContext(localizer=Localizer(locale="en", read_os=False)))


if __name__ == "__main__":
    unittest.main()
