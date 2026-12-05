"""Every hold code is told with its own reason and fix on every screen that lists held texts.

Why (review): a text parked with hold code ``plural_singular_kept`` carries no
finding (``hub.validate`` has no check for it; the old text is the evidence),
so each reader words it from the hold code. Two readers fell back to the
fixed-number sentence for any other code (the run's held line and the
dashboard's ``heldWhy``), and a daemon job journaled the raw refusal code and
sent the same request again on every job. Pinned here: one sentence per code in
``parking.HOLD_CODES`` for the CLI and the dashboard, a neutral sentence for an
unknown code, and the daemon parking the refused answer with its hold code.
Temp folders only; no model runs.
"""
from __future__ import annotations

import json
import re
import sys
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path

# Cache isolation first (repo rule), then the hub test environment.
_SHARED = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(_SHARED / "i18n" / "tests"))
import _isolation  # noqa: E402,F401
import _hub_env  # noqa: E402,F401  (after _isolation)

sys.path.insert(0, str(_hub_env.fixture_dir("write")))
import write_project as wp  # noqa: E402
from daemon import schema  # noqa: E402
from hub.cli import run as run_cli  # noqa: E402
from hub.cli import set as set_cli  # noqa: E402
from hub.translate import parking  # noqa: E402
from hub.l10n import configure, t  # noqa: E402
from hub.settings import register  # noqa: E402
from hub.translate import jobs, runner  # noqa: E402
from hub.translate.parking import HOLD_CODES, HOLD_SINGULAR_KEPT, ParkingLot  # noqa: E402

REPO = _SHARED.parents[1]
ENGINE_STRINGS = _SHARED / "hub" / "l10n" / "locales" / "en" / "engine.json"
PROBLEMS_JS = REPO / "dashboard" / "js" / "screens" / "tabs" / "problems.js"
PROBLEMS_STRINGS = REPO / "dashboard" / "strings" / "problems.en.json"


def dashboard_table() -> tuple[dict[str, str], str]:
    """``(HELD_WHY_KEYS, HELD_WHY_OTHER)`` as problems.js writes them (read from the source, as the screen ships it)."""
    source = PROBLEMS_JS.read_text(encoding="utf-8")
    table = re.search(r"const HELD_WHY_KEYS = \{(.*?)\};", source, re.DOTALL)
    other = re.search(r'const HELD_WHY_OTHER = "([^"]+)";', source)
    # Without the table or the fallback the screen has no per-code sentence at all.
    assert table and other, "problems.js lost HELD_WHY_KEYS or HELD_WHY_OTHER"
    pairs = dict(re.findall(r'(\w+):\s*"([^"]+)"', table.group(1)))
    return pairs, other.group(1)


class CliHeldLineTests(unittest.TestCase):
    """The run's held line and end notice (``hub.cli.run``)."""

    def test_every_hold_code_has_its_line_and_notice(self):
        """A new hold code without its own sentence or notice fails here, not on the owner's screen."""
        strings = json.loads(ENGINE_STRINGS.read_text(encoding="utf-8"))
        for code in HOLD_CODES:
            with self.subTest(code=code):
                self.assertIn(code, run_cli.HELD_LINE_KEYS)
                self.assertIn(run_cli.HELD_LINE_KEYS[code], strings)
                self.assertIn(code, run_cli.HELD_CAUSES)
        self.assertIn(run_cli.HELD_LINE_OTHER, strings)

    def test_unknown_code_gets_the_neutral_line(self):
        """An unknown or missing code is not told as the fixed-number hold."""
        for why in ("some_new_code", None, ""):
            with self.subTest(why=why):
                self.assertEqual(run_cli.held_line_key(why), run_cli.HELD_LINE_OTHER)
        self.assertEqual(run_cli.held_line_key(HOLD_SINGULAR_KEPT), "engine.run.held_line_singular")

    def test_neutral_line_says_what_to_do(self):
        """The neutral line names the text and the fix (by hand, or --key once more)."""
        configure(locale="en")
        line = t(run_cli.HELD_LINE_OTHER, resource="a.arb", string="k", locale="fr", model="m:1")
        self.assertIn("a.arb k [fr]", line)
        self.assertIn("by hand", line)
        self.assertIn("--key", line)


class DashboardHeldWhyTests(unittest.TestCase):
    """Audit > Problems' held sentence (``dashboard/js/screens/tabs/problems.js`` heldWhy)."""

    def test_every_hold_code_has_its_sentence(self):
        """Each code maps to a sentence with and without the model's name, in the English strings."""
        table, other = dashboard_table()
        strings = json.loads(PROBLEMS_STRINGS.read_text(encoding="utf-8"))
        self.assertTrue(HOLD_CODES <= set(table), sorted(HOLD_CODES - set(table)))
        for key in [*table.values(), other]:
            with self.subTest(key=key):
                self.assertIn(key, strings)
                self.assertIn(key + "_unnamed", strings)
                self.assertIn("{model}", strings[key])

    def test_codes_have_distinct_sentences(self):
        """No code borrows another's reason, and the fallback is none of them."""
        table, other = dashboard_table()
        self.assertEqual(len(set(table.values())), len(table))
        self.assertNotIn(other, table.values())

    def test_neutral_sentence_says_what_to_do(self):
        """The neutral sentence names the fix in the same row (Edit), per the style guide's 7.11."""
        _table, other = dashboard_table()
        strings = json.loads(PROBLEMS_STRINGS.read_text(encoding="utf-8"))
        for key in (other, other + "_unnamed"):
            self.assertIn("Edit", strings[key])


PARKING_PY = _SHARED / "hub" / "translate" / "parking.py"
SET_STRINGS = _SHARED / "hub" / "l10n" / "locales" / "en" / "write.json"


def dashboard_blocked_table() -> dict[str, str]:
    """``HELD_BLOCKED_KEYS`` as problems.js writes it (code -> the sentence shown when Accept as Is is not offered)."""
    source = PROBLEMS_JS.read_text(encoding="utf-8")
    table = re.search(r"const HELD_BLOCKED_KEYS = \{(.*?)\};", source, re.DOTALL)
    # Without the table a blocked held row would show no sentence at all.
    assert table, "problems.js lost HELD_BLOCKED_KEYS"
    return dict(re.findall(r'(\w+):\s*"([^"]+)"', table.group(1)))


class AcceptRefusalStringTests(unittest.TestCase):
    """Third review round: every reason Accept as Is is refused has its words, with its fix, on every reader.

    Rule 7.11 (docs/UI_STYLE_GUIDE.md): a held row without Accept as Is must
    say why and what to do. The codes come from ``parking.ACCEPT_REFUSAL_CODES``,
    and that tuple is checked against the source, so a new code cannot slip
    past by being left out of a hand-copied list.
    """

    def test_tuple_holds_every_code_the_check_returns(self):
        """Every ``return ACCEPT_*`` in parking.py names a code in the tuple, and each tuple entry is returned somewhere."""
        source = PARKING_PY.read_text(encoding="utf-8")
        returned = set(re.findall(r"return (ACCEPT_[A-Z_]+)\b", source))
        # A ternary return ("None if ... else ACCEPT_X") returns a code too.
        returned |= set(re.findall(r"else (ACCEPT_[A-Z_]+)\b", source))
        values = {getattr(parking, name) for name in returned}
        self.assertEqual(values, set(parking.ACCEPT_REFUSAL_CODES))

    def test_every_code_has_hub_lines_with_a_fix(self):
        """The dry run's held_why line and set's refusal line exist for every code and each names what to do."""
        configure(locale="en")
        engine = json.loads(ENGINE_STRINGS.read_text(encoding="utf-8"))
        write = json.loads(SET_STRINGS.read_text(encoding="utf-8"))
        for code in parking.ACCEPT_REFUSAL_CODES:
            with self.subTest(code=code):
                self.assertIn(code, run_cli.HELD_WHY_KEYS)
                self.assertIn(run_cli.HELD_WHY_KEYS[code], engine)
                self.assertIn(code, set_cli._HELD_REFUSAL_LINES)
                self.assertIn(set_cli._HELD_REFUSAL_LINES[code], write)
                # Each line names a way out: by hand, Edit, or a --key run.
                why = engine[run_cli.HELD_WHY_KEYS[code]]
                self.assertTrue(re.search(r"by hand|--key", why), why)
                refused = write[set_cli._HELD_REFUSAL_LINES[code]]
                self.assertTrue(re.search(r"Edit|Write by Hand|Translate Again", refused), refused)

    def test_every_code_has_a_dashboard_sentence_with_a_fix(self):
        """The card's blocked sentence exists for every code and names a button the held card shows."""
        table = dashboard_blocked_table()
        strings = json.loads(PROBLEMS_STRINGS.read_text(encoding="utf-8"))
        for code in parking.ACCEPT_REFUSAL_CODES:
            with self.subTest(code=code):
                self.assertIn(code, table)
                self.assertIn(table[code], strings)
                # Accept as Is is not on the card when this sentence shows, so the sentence never sends a person to it.
                self.assertRegex(strings[table[code]], r"Write by Hand|Edit")
                self.assertNotRegex(strings[table[code]].replace("Accept as Is is not offered", ""), r"Accept as Is")


# The singular case of test_singular_one_source (French, statusLinkedWithCount).
EN = "Linked with {count, plural, =1{1 other record} other{{count} other records}}"
BEFORE = ("Lié avec {count, plural, =1{1 autre enregistrement} one{{count} autres dossiers} "
          "other{{count} autres dossiers}}")
COLLAPSED = "Lié avec {count, plural, one{{count} autres dossiers} other{{count} autres dossiers}}"
NOW = datetime(2026, 12, 5, 12, 0, tzinfo=timezone.utc)


class DaemonSingularTests(unittest.TestCase):
    """A daemon job meets the write path's singular refusal the way a run does."""

    @classmethod
    def setUpClass(cls):
        """English messages regardless of the machine's locale."""
        configure(locale="en")

    def setUp(self):
        """A registered ARB project whose French value is the report's "before", and a model in the hub settings."""
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        tmp = Path(self._tmp.name)
        self.project = wp.make_project(tmp, {"k": EN}, {"fr": {"k": BEFORE}}, profile="arb")
        self.hub = tmp / "hub"
        self.hub.mkdir()
        register.add(self.hub, self.project.root, self.project.name)
        store = __import__("hub.settings.store", fromlist=["apply_change"])
        store.apply_change({"scope": "shared", "path": "shared.engine.model", "value": "fake-model:9b",
                            "reason": "test"}, self.hub)
        self.backups = tmp / "backups"

    def test_refused_answer_is_parked_with_its_hold_and_said_plainly(self):
        """Fix (review): the job journaled "singular_wording_lost" and sent the text again on every later job."""
        from hub.engines.fake import FakeBackend  # noqa: PLC0415 - the scripted backend; nothing is contacted
        owner = schema.owner_record("dashboard", NOW, session_verified=True)
        job = schema.new_job(owner, self.project.name, ["fr"], NOW, keys=("k",))
        parts, run = jobs.make_run_parts(self.hub, backend_factory=lambda j, s: FakeBackend(["ok"]),
                                         backup_root=self.backups)
        # A job cannot queue a translated text, so the redo's work item is put into the job's plan by hand: the
        # same item a run for that key plans (the write path, not the plan, is under test here).
        from hub.engines import settings as es  # noqa: PLC0415
        item = runner.plan_run(self.project, locales=["fr"], settings=es.resolve({}),
                               model_for=lambda _l: "fake-model:9b", keys=["k"],
                               levels=("missing", "failed", "outdated", "translated")).items[0]
        run._state(job).plan[("fr", "k")] = item
        refused = parts.commit(job, "fr", {"k": COLLAPSED})
        run.end(job["job_id"])
        self.assertEqual(refused, {"k": t("engine.run.singular_kept")})
        self.assertNotIn("singular_wording_lost", refused["k"])
        self.assertEqual(wp.locale_values(self.project, "fr")["k"], BEFORE)
        park = ParkingLot.for_project(self.project.root).records()[-1]
        self.assertEqual((park["hold"], park["answer"], park["findings"]), (HOLD_SINGULAR_KEPT, COLLAPSED, []))
        # The next plan holds it instead of sending the same request again.
        self.assertTrue(runner.held_reason(park, EN, "fake-model:9b"))


if __name__ == "__main__":
    unittest.main()
