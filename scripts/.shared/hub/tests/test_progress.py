"""Progress history, its data call and the Progress block sources.

Why these tests: history is only useful if every number in it was measured.
So: an audit records one point, ``--stdout`` records nothing, older audit
files are backfilled without review states or engines, a project is never
written into, a damaged history is an error rather than an empty chart, and
the block's strings and styles keep the page rules. The block's rendering is
checked in a real browser by hand, which this suite cannot start.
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
import re  # noqa: E402
import shutil  # noqa: E402
import tempfile  # noqa: E402
import unittest  # noqa: E402
from unittest import mock  # noqa: E402

from hub import cli, progress  # noqa: E402
from hub.cli import run as run_cmd  # noqa: E402
from hub.memory import provenance  # noqa: E402
from hub.memory._common import StringId  # noqa: E402
from hub.progress import history, view  # noqa: E402
from hub.validate.levels import LEVELS  # noqa: E402
from hub.write.commit import ProjectRef  # noqa: E402

SEEDED = _hub_env.fixture_dir("audit") / "seeded"
DASH = _hub_env.REPO / "dashboard"
OLD = "2026-01-01T09:00:00Z"
# The fixture project's own config name, which audit files and history use.
NAME = "seeded_app"


def run_cli(*argv: str) -> tuple[int, str, str]:
    """Run the CLI in English with captured output."""
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        try:
            code = cli.main(["--ui-locale", "en", *argv])
        except SystemExit as exc:
            code = int(exc.code or 0)
    return code, out.getvalue(), err.getvalue()


def tree(folder: Path) -> dict[str, bytes]:
    """Every file under *folder* with its bytes (to prove nothing was written)."""
    return {p.relative_to(folder).as_posix(): p.read_bytes() for p in folder.rglob("*") if p.is_file()}


class _Project(unittest.TestCase):
    """A temp hub folder with a copy of the seeded fixture project registered under its config name."""

    def setUp(self):
        """Copy the project and write the registry."""
        self._tmp = tempfile.TemporaryDirectory(prefix="saropa_progress_test_")
        base = Path(self._tmp.name)
        self.hub = base / "hub"
        self.hub.mkdir()
        self.project = base / "demo"
        shutil.copytree(SEEDED, self.project)
        (self.hub / "registry.json").write_text(
            json.dumps({"schema": "registry.v1", "projects": {NAME: {"path": str(self.project)}}}),
            encoding="utf-8")

    def tearDown(self):
        """Remove the temp folders."""
        self._tmp.cleanup()

    def cli(self, *argv: str) -> tuple[int, str, str]:
        """The CLI against this hub folder."""
        return run_cli("--settings-dir", str(self.hub), *argv)

    def data(self) -> dict:
        """``status progress <name> --json``."""
        code, out, err = self.cli("status", "progress", NAME, "--json")
        self.assertEqual(code, 0, err)
        return json.loads(out)

    def old_audit(self) -> None:
        """An audit file made before any history, as ``audit`` would have written it."""
        code, out, err = self.cli("audit", NAME, "--stdout")
        self.assertEqual(code, 0, err)
        doc = json.loads(out)
        doc["generated_at"] = OLD
        (self.hub / "audits").mkdir(exist_ok=True)
        (self.hub / "audits" / "audit-20260101T090000Z.json").write_text(json.dumps(doc), encoding="utf-8")


class RecordTests(_Project):
    """What each trigger records."""

    def test_audit_records_one_point_and_never_writes_the_project(self):
        """Coverage parts add up to the total; review states are measured; the project is unchanged."""
        before = tree(self.project)
        code, _, err = self.cli("audit", NAME)
        self.assertEqual(code, 0, err)
        self.assertEqual(tree(self.project), before)
        (point,) = history.read_history(self.hub, NAME)
        self.assertEqual(point["source"], progress.AUDIT)
        for counts in point["locales"].values():
            self.assertEqual(sum(counts[k] for k in view.COVERAGE), counts["total"])
            self.assertEqual(sorted(counts["review"]), sorted(LEVELS))
            # No hub write happened, so no engine is claimed.
            self.assertLessEqual(set(counts["engines"]), {history.NOT_RECORDED})

    def test_stdout_audit_records_nothing(self):
        """--stdout writes nothing at all."""
        self.assertEqual(self.cli("audit", NAME, "--stdout")[0], 0)
        self.assertFalse((self.hub / history.FOLDER).exists())

    def test_scan_of_one_language_records_that_language(self):
        """A filtered scan never writes zeros for the languages it left out."""
        # Named with --project: registered projects start excluded from unnamed scans (registry "active"
        # defaults to false), so a bare scan checked nothing and recorded no point.
        self.assertEqual(self.cli("scan", "--project", NAME, "--locale", "de")[0], 0)
        (point,) = history.read_history(self.hub, NAME)
        self.assertEqual(list(point["locales"]), ["de"])

    def test_first_record_backfills_older_audits_without_invented_parts(self):
        """The old audit keeps its date and has no review states or engine mix."""
        self.old_audit()
        self.assertEqual(self.cli("audit", NAME)[0], 0)
        old, new = history.read_history(self.hub, NAME)
        self.assertEqual(old["time"], OLD)
        self.assertGreater(new["time"], OLD)
        for counts in old["locales"].values():
            self.assertIsNone(counts["review"])
            self.assertIsNone(counts["engines"])

    def test_run_records_a_run_point(self):
        """A translation run leaves a point marked as a run (no model is involved in recording)."""
        run_cmd.record_run(self.hub, ProjectRef.load(self.project, NAME, None))
        (point,) = history.read_history(self.hub, NAME)
        self.assertEqual(point["source"], progress.RUN)

    def test_a_recording_failure_is_said_and_does_not_fail_the_audit(self):
        """The audit still exits 0 and names the problem."""
        with mock.patch.object(progress, "record", side_effect=OSError("disk full")):
            code, _, err = self.cli("audit", NAME)
        self.assertEqual(code, 0)
        self.assertIn("disk full", err)

    def test_settings_kept_in_the_tool_folder_are_read(self):
        """A project with settings only in the tool's folder records a run point with its review states."""
        own = next((self.project / ".saropa" / "translate").glob("config.*"))
        ref = ProjectRef.load(self.project, NAME, None)
        (self.hub / "project_configs").mkdir()
        # Moved, not copied: the project's own folder then holds no settings at all.
        shutil.move(own, self.hub / "project_configs" / f"{NAME}.json")
        self.assertIsNone(history.record_audit(self.hub, ref.root, NAME, progress.RUN))
        (point,) = history.read_history(self.hub, NAME)
        for counts in point["locales"].values():
            self.assertIsNotNone(counts["review"])
        # The same for a caller that passes no settings to the live measurement.
        again = {"locales": {loc: {} for loc in point["locales"]}}
        history.add_live_state(again, ref.root, NAME, hub=self.hub)
        self.assertTrue(all(c.get("review") is not None for c in again["locales"].values()))

    def test_engine_mix_counts_only_values_still_on_disk(self):
        """A provenance record whose value changed afterwards counts as not recorded."""
        entry = ProjectRef.load(self.project, NAME, None)
        from hub.audit import levels as lvl  # noqa: PLC0415 - rows of the fixture
        rows = [r for r in lvl.collect(self.project, entry.config) if r.value is not None]
        kept, changed = rows[0], rows[1]
        made = provenance.Provenance("local_model", "ollama", "model-a", None, None, "4", "engine")
        for row, value in ((kept, kept.value), (changed, "something else")):
            provenance.record(self.project, StringId(row.resource, row.key, row.locale), made, value, None, "r1")
        mix = history.engine_mix(self.project, [kept, changed])
        self.assertEqual(mix, {"model-a": 1, history.NOT_RECORDED: 1})


class ViewTests(_Project):
    """The data call."""

    def test_no_history_is_an_empty_view(self):
        """Nothing recorded: no points, and the text form says when history starts."""
        data = self.data()
        self.assertEqual(data["schema"], view.SCHEMA)
        self.assertEqual(data["projects"][0]["points"], [])
        code, out, _ = self.cli("status", "progress")
        self.assertEqual(code, 0)
        self.assertIn("History starts with the next audit", out)

    def test_audits_the_history_already_covers_are_not_opened(self):
        """An audit named no later than the newest stored point is skipped unread: reading them all never ended."""
        self.assertEqual(self.cli("audit", NAME)[0], 0)
        # Damaged on purpose: opening it would count one unreadable audit.
        (self.hub / "audits" / "audit-20200101T000000Z.json").write_text("{", encoding="utf-8")
        self.assertEqual(progress.build(self.hub, NAME)["unreadable_audits"], 0)

    def test_audit_files_show_without_writing(self):
        """Reading merges stored audits and creates no history file."""
        self.old_audit()
        before = tree(self.hub)
        project = self.data()["projects"][0]
        self.assertEqual([p["time"] for p in project["points"]], [OLD])
        self.assertEqual(tree(self.hub), before)
        self.assertNotIn("review", project["current"]["all"])

    def test_current_keeps_the_newest_measured_part_per_language(self):
        """A later audit of one language does not hide the other; slices add up."""
        self.assertEqual(self.cli("audit", NAME)[0], 0)
        current = self.data()["projects"][0]["current"]
        locales = [k for k in current if k != view.ALL]
        self.assertGreater(len(locales), 1)
        total = sum(s["count"] for s in current[view.ALL]["coverage"]["slices"])
        self.assertEqual(total, sum(s["count"] for loc in locales for s in current[loc]["coverage"]["slices"]))

    def test_many_engines_fold_into_other(self):
        """At most the named engines, then other, then not recorded; the counts are kept."""
        counts = {f"m{i}": 10 - i for i in range(10)} | {history.NOT_RECORDED: 5}
        slices = view._entry("engines", counts, None)["slices"]  # noqa: SLF001 - the folding rule
        self.assertEqual(len(slices), view.ENGINES_SHOWN + 1)
        self.assertEqual(slices[-1]["id"], history.NOT_RECORDED)
        self.assertEqual(sum(s["count"] for s in slices), sum(counts.values()))

    def test_damaged_history_is_an_error(self):
        """Never shown as an empty history."""
        (self.hub / history.FOLDER).mkdir()
        (self.hub / history.FOLDER / f"{NAME}.jsonl").write_text("not json\n", encoding="utf-8")
        code, _, err = self.cli("status", "progress", NAME)
        self.assertEqual(code, 1)
        self.assertIn("cannot be read", err)

    def test_a_name_with_a_path_is_refused(self):
        """A project name can never reach outside the history folder."""
        self.assertEqual(self.cli("status", "progress", "../x")[0], 1)


class BlockSourceTests(unittest.TestCase):
    """Rules of dashboard/js/progress.js and css/progress.css that can be read from the source."""

    def setUp(self):
        """Read the catalog and the two files."""
        self.strings = json.loads((DASH / "strings.en.json").read_text(encoding="utf-8"))
        self.script = (DASH / "js" / "progress.js").read_text(encoding="utf-8")
        self.css = (DASH / "css" / "progress.css").read_text(encoding="utf-8")

    def test_every_dynamic_string_exists(self):
        """Keys built from ids, which the static key check cannot see."""
        families = {"progress.slice.": (*view.COVERAGE, *LEVELS, history.NOT_RECORDED, view.OTHER),
                    "progress.metric.": ("share", "problems", "missing"),
                    "progress.range.": ("all", "week", "month", "quarter"),
                    "progress.source.": (progress.AUDIT, progress.RUN),
                    "progress.donut.": ("coverage", "review", "engines"),
                    "progress.donut.none.": ("coverage", "review", "engines")}
        for prefix, members in families.items():
            for member in members:
                self.assertIn(prefix + member, self.strings)
        self.assertIn("Saropa", self.strings["progress.title"])

    def test_policy_and_color_rules(self):
        """No raw color, inline style or HTML parsing; every token used exists."""
        tokens = set(re.findall(r"(--[a-z-]+):", (DASH / "css" / "tokens.css").read_text(encoding="utf-8")))
        used = set(re.findall(r"var\((--color-[a-z-]+)", self.css))
        self.assertEqual(used - tokens, set())
        self.assertEqual(re.findall(r"#[0-9a-fA-F]{3,8}\b|\brgba?\(|\bhsla?\(", self.css), [])
        for banned in ("innerHTML", 'setAttribute("style"', "style:", "fetch(", "eval("):
            self.assertNotIn(banned, self.script)

    def test_motion_stops_for_reduced_motion(self):
        """Both the system setting and the VS Code one."""
        self.assertIn("@media (prefers-reduced-motion: reduce)", self.css)
        self.assertIn("body.vscode-reduce-motion", self.css)


if __name__ == "__main__":
    unittest.main()
