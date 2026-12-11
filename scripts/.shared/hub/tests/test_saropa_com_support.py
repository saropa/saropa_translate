"""saropa.com support (``docs/analysis/saropa_com_support.md``): detection, settings, made-by records, levels.

Why these tests: the tool now owns every translation of saropa.com's page
texts (``html_tm``). Pinned here, on a synthetic copy of the site's layout in
a temp folder (never the real site):

* detection finds the catalogs folder and its TM sibling, en-GB included, and
  the first settings carry the ``catalogs`` glob and the site's own
  do-not-translate names;
* the Setup view counts pages and distinct texts and names the set by its glob;
* every value the tool writes gets the site's made-by record as an object
  (by, version, engine, model, at, reviewed); the site's own string and list
  records stay byte-identical; a removal removes the record; Undo and the
  run-end restore take the record back with the value;
* Review's Approve sets ``reviewed`` on the tool's records and its Undo clears it;
* a text the site kept in English counts as missing, so a run picks it up.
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

from hub.adapters import html_tm  # noqa: E402
from hub.adapters.base import ResourceRef  # noqa: E402
from hub.audit import levels as audit_levels  # noqa: E402
from hub.cli import projconf  # noqa: E402
from hub.memory.provenance import Provenance  # noqa: E402
from hub.project_config import detect  # noqa: E402
from hub.validate import VALIDATOR_VERSION  # noqa: E402
from hub.write import commit  # noqa: E402
from hub.write.commit import ProjectRef, commit_value, end_run  # noqa: E402

DATA = "scripts/modules/i18n/i18n_data"
CATALOGS = f"{DATA}/catalogs/*.en.json"
PATTERN = f"{DATA}/tm/{{file_tag}}.json"
HOME, ABOUT, KEPT = "0123456789ab", "abcdef012345", "fedcba987654"


def _site_json(obj) -> bytes:
    """Bytes as the site's ``_save_json`` writes them: sorted, two spaces, raw UTF-8, CRLF, no final newline."""
    return json.dumps(dict(sorted(obj.items())), ensure_ascii=False, indent=2).replace("\n", "\r\n").encode("utf-8")


def make_site(tmp: Path, *, glossary: bool = True) -> Path:
    """A synthetic saropa.com tree: two catalogs, German and British English TM files, made-by files."""
    root = Path(tmp) / "site"
    cat = root / DATA / "catalogs"
    tm = root / DATA / "tm"
    cat.mkdir(parents=True)
    tm.mkdir(parents=True)
    (cat / "index.en.json").write_bytes(_site_json({HOME: "Welcome home", KEPT: "Contact details"}))
    (cat / "about.en.json").write_bytes(_site_json({ABOUT: "About the app", HOME: "Welcome home"}))
    (tm / "de.json").write_bytes(_site_json({HOME: "Willkommen", KEPT: "Contact details"}))
    (tm / "de.prov.json").write_bytes(_site_json({HOME: "qwen3_8b_local", KEPT: ["google", "english"]}))
    (tm / "en-GB.json").write_bytes(_site_json({HOME: "Welcome home"}))
    # Files beside the TM that are no language: never taken for one.
    (tm / "de.errors.json").write_bytes(b"{}")
    (tm / "integrity_baseline.json").write_bytes(b"{}")
    if glossary:
        (root / DATA / "glossary.json").write_text(json.dumps(
            {"never_translate": {"terms": ["Saropa", "Flutter", "Medium", "", 3]}}), encoding="utf-8")
    return root


def site_project(tmp: Path) -> ProjectRef:
    """The synthetic site with the settings detection proposes, saved as the project's own file."""
    root = make_site(tmp)
    cfg = detect.build_config("site", detect.detect(root), root)
    state = root / ".saropa/translate"
    state.mkdir(parents=True)
    (state / "config.json").write_text(json.dumps(cfg, indent=2), encoding="utf-8")
    return ProjectRef.load(root, "site", backup_root=Path(tmp) / "backups")


def de_ref() -> ResourceRef:
    """The German TM file of the synthetic site."""
    return ResourceRef("html_tm", PATTERN.replace("{file_tag}", "de"), "de", "de", False)


def engine() -> Provenance:
    """A machine value from a local model."""
    return Provenance("local_model", "ollama", "qwen3:8b", "sha256:0", "p1", VALIDATOR_VERSION, "engine")


def made_by(root: Path) -> dict:
    """The German made-by file, decoded."""
    return json.loads((Path(root) / DATA / "tm" / "de.prov.json").read_text(encoding="utf-8"))


class _Base(unittest.TestCase):
    """A temp folder per test; open runs are closed after each."""

    def setUp(self):
        """Temp folder."""
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name)

    def tearDown(self):
        """Close runs a failed test left open, then remove the folder."""
        for run_id in commit.open_runs():
            end_run(run_id)
        self._tmp.cleanup()


class DetectTests(_Base):
    """Detection and the first settings."""

    def test_detects_page_texts(self):
        """One html_tm set named by its glob; languages from the TM files, en-GB included, stray files not."""
        found = detect.detect(make_site(self.tmp))
        self.assertEqual(len(found), 1)
        item = found[0]
        self.assertEqual((item.adapter, item.source, item.pattern), ("html_tm", CATALOGS, PATTERN))
        self.assertEqual(list(item.locales), ["de", "en-GB"])
        self.assertTrue(item.catalogs)

    def test_not_page_texts_without_hash_keys(self):
        """A catalogs folder whose keys are not the site's hashes is not taken for page texts."""
        root = make_site(self.tmp)
        (root / DATA / "catalogs" / "about.en.json").write_text('{"title": "About"}', encoding="utf-8")
        (root / DATA / "catalogs" / "index.en.json").unlink()
        self.assertEqual(detect.detect(root), [])

    def test_first_settings(self):
        """The set is written with "catalogs" (no "source"); the site's names come along, blanks dropped."""
        root = make_site(self.tmp)
        cfg = detect.build_config("site", detect.detect(root), root)
        self.assertEqual(cfg["resources"], [{"name": "site", "adapter": "html_tm", "catalogs": [CATALOGS],
                                             "pattern": PATTERN}])
        self.assertEqual(cfg["locales"], ["de", "en-GB"])
        self.assertEqual(cfg["dnt_terms"], ["Saropa", "Flutter", "Medium"])
        # Without the folder (or without a glossary) no list is written.
        self.assertNotIn("dnt_terms", detect.build_config("site", detect.detect(root)))

    def test_projconf_view(self):
        """The Setup view counts pages and distinct texts and sends the glob for Commit's matching."""
        root = make_site(self.tmp)
        item = projconf._detected(root)[0]
        view = projconf._detected_view(root, item)
        self.assertEqual((view["catalogs"], view["pages"], view["texts"]), (CATALOGS, 2, 3))
        rows = projconf._resources_view({"resources": [projconf._resource_entry(item)]})
        self.assertEqual(rows, [{"name": "site", "adapter": "html_tm", "source": "", "pattern": PATTERN,
                                 "catalogs": CATALOGS}])
        # A page's catalog picked as "the English file" names the whole set.
        picked = projconf._derive_set(root, f"{DATA}/catalogs/about.en.json")
        self.assertEqual(picked.source, CATALOGS)


class MadeByTests(_Base):
    """The site's made-by file, written beside every value the tool writes."""

    def test_render_keeps_site_records(self):
        """Untouched string and list records stay byte-identical; a new key is inserted in sorted order."""
        original = _site_json({HOME: "qwen3_8b_local", KEPT: ["google", "english"]})
        self.assertEqual(html_tm.render_made_by(original, {}), original)
        record = html_tm.made_by_record(engine="ollama", model="qwen3:8b", reviewed=False, version="1.0.0",
                                        at="2026-12-10T09:00:00Z")
        out = html_tm.render_made_by(original, {ABOUT: record})
        data = json.loads(out.decode("utf-8"))
        self.assertEqual(list(data), sorted(data))
        self.assertEqual(data[KEPT], ["google", "english"])
        self.assertIn(b"\r\n", out)
        self.assertFalse(out.endswith(b"\n"))

    def test_write_records_object(self):
        """A run's value gets the object record; the run backup holds the made-by file before the write."""
        project = site_project(self.tmp)
        before = made_by(project.root)
        with mock.patch("hub.tool_info.tool_version", return_value="9.9.9"):
            commit_value(project, de_ref(), ABOUT, "de", "Über die App", engine(), run_id="r1")
        record = made_by(project.root)[ABOUT]
        self.assertEqual(list(record), list(html_tm.MADE_BY_FIELDS))
        self.assertEqual((record["by"], record["version"], record["engine"], record["model"], record["reviewed"]),
                         ("saropa_translate", "9.9.9", "ollama", "qwen3:8b", False))
        self.assertRegex(record["at"], r"^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ$")
        # The site's own records are untouched.
        self.assertEqual(made_by(project.root)[HOME], before[HOME])
        self.assertTrue(end_run("r1").ok)
        # The adapter still reads the file: the object is kept as compact JSON text and is no English fallback.
        entries = {e.key: e for e in html_tm.read(project.root, de_ref(), ResourceRef(
            "html_tm", f"{DATA}/catalogs/about.en.json", "en", "en", True))}
        self.assertIn('"by":"saropa_translate"', entries[ABOUT].meta["provenance"])

    def test_owner_value_is_reviewed(self):
        """A value a person typed is reviewed from the start."""
        project = site_project(self.tmp)
        owner = Provenance("manual", None, None, None, None, VALIDATOR_VERSION, "owner")
        commit_value(project, de_ref(), ABOUT, "de", "Über die App", owner, run_id="r2")
        end_run("r2")
        self.assertTrue(made_by(project.root)[ABOUT]["reviewed"])

    def test_removal_removes_record(self):
        """Removing a value removes its record, so the site shows no label for English."""
        project = site_project(self.tmp)
        owner = Provenance("manual", None, None, None, None, VALIDATOR_VERSION, "owner")
        commit_value(project, de_ref(), HOME, "de", None, owner, run_id="r3", reason="test")
        end_run("r3")
        self.assertNotIn(HOME, made_by(project.root))

    def test_history_failure_restores_both(self):
        """When history cannot be written, the TM file and the made-by file are both put back."""
        project = site_project(self.tmp)
        tm = Path(project.root) / de_ref().path
        prov = Path(project.root) / html_tm.provenance_path(de_ref().path)
        before = (tm.read_bytes(), prov.read_bytes())
        with mock.patch.object(commit, "_record", side_effect=OSError("disk full")):
            with self.assertRaises(OSError):
                commit_value(project, de_ref(), ABOUT, "de", "Über die App", engine(), run_id="r4")
        self.assertEqual((tm.read_bytes(), prov.read_bytes()), before)

    def test_run_end_restore_takes_record_back(self):
        """A value restored at run end gets its record from before the run back."""
        project = site_project(self.tmp)
        before = made_by(project.root)
        commit_value(project, de_ref(), HOME, "de", "Herzlich willkommen", engine(), run_id="r5")
        tm = Path(project.root) / de_ref().path
        # Someone changes the value after the write: the run end puts back the pre-run text and record.
        data = json.loads(tm.read_text(encoding="utf-8"))
        data[HOME] = "Hallo"
        tm.write_bytes(_site_json(data))
        report = end_run("r5")
        self.assertFalse(report.ok)
        self.assertEqual(json.loads(tm.read_text(encoding="utf-8"))[HOME], "Willkommen")
        self.assertEqual(made_by(project.root)[HOME], before[HOME])


class LevelTests(_Base):
    """Kept-in-English texts and Review's Approve."""

    def test_kept_in_english_is_missing(self):
        """The site's "english" label makes a present value count as missing (owner decision 2)."""
        project = site_project(self.tmp)
        rows = {(r.key, r.locale): r for r in audit_levels.collect(project.root, project.config)}
        self.assertEqual(rows[(KEPT, "de")].level, "missing")
        self.assertEqual(rows[(HOME, "de")].level, "translated")

    def test_approve_marks_reviewed_and_undo_clears(self):
        """Approve sets reviewed on the tool's record; its Undo clears it; the site's labels never change."""
        project = site_project(self.tmp)
        commit_value(project, de_ref(), ABOUT, "de", "Über die App", engine(), run_id="r6")
        end_run("r6")
        rows = [r for r in audit_levels.collect(project.root, project.config)
                if r.locale == "de" and r.key in (ABOUT, HOME)]
        plan = audit_levels.plan("approve", rows)
        out = audit_levels.apply(plan, project, reason=None)
        self.assertEqual(len(out.done), 2)
        self.assertTrue(made_by(project.root)[ABOUT]["reviewed"])
        self.assertEqual(made_by(project.root)[HOME], "qwen3_8b_local")
        audit_levels.undo_action(project.root, out.action_id, reason="undo", config=project.config)
        self.assertFalse(made_by(project.root)[ABOUT]["reviewed"])


if __name__ == "__main__":
    unittest.main()
