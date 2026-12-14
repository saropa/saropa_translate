"""Git conflict markers and other invalid JSON in a language file (owner bug report, contacts' app_bn.arb).

Why: a language file left half-merged by ``git stash pop`` stopped ``audit`` ("invalid JSON at line 26724"), the
project check and every other reader, and the card had no fix. These tests pin that (1) the readers name the file and
line and no longer stop the other languages; (2) Resolve Conflict keeps one side of each conflict by rule, lists every
tie and every text where neither side passes with both versions, touches no byte outside the conflict blocks and never
writes a file that is still invalid; (3) the write keeps one backup run that Undo restores; (4) any other invalid JSON is
a finding with line and column and no automatic fix. Temp folders only; no model, no real project.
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

sys.path.insert(0, str(_hub_env.fixture_dir("write")))
import write_project as wp  # noqa: E402

from hub import causes  # noqa: E402
from hub.adapters._jsontext import JsonDoc, conflict_marker_lines  # noqa: E402
from hub.adapters.base import AdapterReadError, ConflictMarkersError, InvalidJsonError  # noqa: E402
from hub.audit import run as audit  # noqa: E402
from hub.cli import resolve_conflict as cli  # noqa: E402
from hub.health import catalogs, document  # noqa: E402
from hub.write import conflict_markers as engine  # noqa: E402
from hub.write import file_undo  # noqa: E402

# English with a placeholder text, a plain text, a text kept in English by the project, and two more.
ENGLISH = {"greet": "Hello {name}", "save": "Save", "open": "Open", "close": "Close", "brand": "Saropa"}
DE = "l10n/bundle.l10n.de.json"


def conflicted(body: str, head: str = '{\n  "close": "Schließen",\n', tail: str = '  "brand": "Saropa"\n}\n') -> str:
    """A language file: *head*, then *body* (the lines of a conflict block), then *tail*."""
    return head + body + tail


# The contacts case: stash-pop labels, two blocks, a text with its "@" note, both sides present in each block.
CONTACTS = conflicted(
    '<<<<<<< Updated upstream\n'
    '  "greet": "Hallo {name}",\n'            # passes (placeholder kept)
    '  "save": "Speichern",\n'                # tie with the other side (both fine, different)
    '  "@save": {"description": "button"},\n'
    '  "open": "Open",\n'                     # copy of English: not a translation
    '=======\n'
    '  "greet": "Hallo {nom}",\n'             # placeholder lost: fails
    '  "save": "Sichern",\n'
    '  "open": "Öffnen",\n'                   # a real translation
    '  "extra": "Nur hier",\n'                # only this side has it
    '>>>>>>> Stashed changes\n')


class SideBySide(unittest.TestCase):
    """Builds a temp project whose German file is *text* and returns what the engine does with it."""

    def make(self, text: str, **kw) -> wp.ProjectRef:
        """A temp project (German written as *text* byte for byte, French clean)."""
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)
        project = wp.make_project(self.tmp, ENGLISH, {"de": {}, "fr": {"save": "Enregistrer"}}, **kw)
        self.german = Path(project.root) / DE
        self.german.write_bytes(text.encode("utf-8"))
        return project


class MarkerReadingTests(unittest.TestCase):
    """What the readers say about a file with markers."""

    def test_marker_lines_are_whole_lines_with_their_numbers(self):
        """Only a full marker line counts, and the line number is the editor's."""
        text = '{\n"a": "=======",\n<<<<<<< HEAD\n"b": "x",\n=======\n"b": "y",\n>>>>>>> other\n}\n'
        self.assertEqual(conflict_marker_lines(text), [(3, "<"), (5, "="), (7, ">")])
        self.assertEqual(conflict_marker_lines(text.replace("\n", "\r\n")), [(3, "<"), (5, "="), (7, ">")])

    def test_reader_raises_its_own_error_with_the_line(self):
        """A conflicted file is a ConflictMarkersError (still an AdapterReadError) naming the first marker's line."""
        with self.assertRaises(ConflictMarkersError) as caught:
            JsonDoc.parse(CONTACTS.encode("utf-8"), "arb: lib/l10n/app_bn.arb")
        self.assertIsInstance(caught.exception, AdapterReadError)
        self.assertEqual((caught.exception.line, caught.exception.blocks), (3, 1))
        found = causes.classify(caught.exception)
        self.assertEqual((found.code, found.facts["file"], found.facts["line"]), ("merge_conflict", "lib/l10n/app_bn.arb", 3))
        # A language the count leaves out for this file carries the same code, so the Run screen offers Resolve Conflict
        # (it read "file_unreadable" with only "cannot be read" before).
        from hub.adapters.base import UnreadableFile
        row = causes.skipped_rows([UnreadableFile(resource="app", path="lib/l10n/app_bn.arb", locale="bn", error=caught.exception)])[0]
        self.assertEqual((row["locale"], row["code"], row["file"]), ("bn", "merge_conflict", "lib/l10n/app_bn.arb"))

    def test_other_invalid_json_has_line_and_column(self):
        """A missing comma is an InvalidJsonError with the reader's line and column."""
        with self.assertRaises(InvalidJsonError) as caught:
            JsonDoc.parse(b'{\n  "a": "x"\n  "b": "y"\n}\n', "f.json")
        self.assertEqual((caught.exception.line, caught.exception.column), (3, 3))
        self.assertIn("invalid JSON", str(caught.exception))


class AuditAndCheckTests(SideBySide):
    """The other languages still report; the broken file is one high finding."""

    def test_audit_reports_one_finding_and_counts_french(self):
        """audit_project no longer stops: German is a high finding naming the file and line, French is counted."""
        project = self.make(CONTACTS)
        block = audit.audit_project(Path(project.root), project.config)
        found = [f for f in block["config_findings"] if f["rule_id"] == audit.UNREADABLE_FILE_RULE]
        self.assertEqual(len(found), 1)
        self.assertEqual((found[0]["severity"], found[0]["evidence"]), ("high", f"{DE}:3"))
        self.assertIn("Resolve Conflict", found[0]["detail"])
        self.assertEqual([r["locale"] for r in block["locales"]], ["fr"])

    def test_audit_invalid_json_says_no_automatic_fix(self):
        """A grammar error is a finding with line and column and says there is no automatic fix."""
        project = self.make('{\n  "close": "x"\n  "brand": "y"\n}\n')
        block = audit.audit_project(Path(project.root), project.config)
        found = [f for f in block["config_findings"] if f["rule_id"] == audit.UNREADABLE_FILE_RULE]
        self.assertEqual(len(found), 1)
        self.assertIn("line 3, column 3", found[0]["detail"])
        self.assertIn("no automatic fix", found[0]["detail"])

    def test_health_read_keeps_the_other_languages(self):
        """The project check lists the file in ``broken`` and judges French; release is not ready."""
        project = self.make(CONTACTS)
        judged = catalogs.read(Path(project.root), project.config, previous={}, incremental=False)
        self.assertEqual([b["path"] for b in judged.broken], [DE])
        self.assertEqual((judged.broken[0]["kind"], judged.broken[0]["line"], judged.broken[0]["blocks"]), ("conflict", 3, 1))
        self.assertEqual({p.locale for p in judged.pairs}, {"fr"})
        doc = document.base_document(generated_at="2026-12-14T10:00:00Z", project={}, state=document.OK)
        document.fill(doc, judged, order=["de", "fr"], names={}, baseline=frozenset(), where={}, unused=[], incremental=False)
        self.assertEqual(doc["broken_files"][0]["path"], DE)
        self.assertFalse(doc["release"]["ready"])
        block = document.c5_block("synthetic", judged, ["de", "fr"])
        self.assertEqual(block["config_findings"][0]["evidence"], f"{DE}:3")

    def test_full_check_carries_the_preview_with_both_versions(self):
        """health.run adds ``resolve`` to a conflicted file: counts and the texts a person must choose, both versions."""
        from hub.health import check  # noqa: PLC0415
        project = self.make(CONTACTS)
        outcome = check.run(Path(project.root), self.tmp / "hub")
        item = outcome.doc["broken_files"][0]
        self.assertEqual((item["kind"], item["resolve"]["blocks"], item["resolve"]["needs_person_count"]), ("conflict", 1, 1))
        row = item["resolve"]["needs_person"][0]
        self.assertEqual((row["key"], row["ours"], row["theirs"], row["reason"]), ("save", "Speichern", "Sichern", "tie"))
        self.assertEqual(outcome.doc["state"], "ok")
        # A language whose only file is broken has no language row, so the item carries its own name.
        self.assertEqual(item["name"], "German")
        # The preview is read only: the file is exactly as it was.
        self.assertEqual(self.german.read_text(encoding="utf-8"), CONTACTS)

    def test_other_invalid_json_has_no_resolve(self):
        """No automatic fix for a grammar error: ``resolve`` is None."""
        from hub.health import check  # noqa: PLC0415
        project = self.make('{"close": "x" "brand": "y"}')
        outcome = check.run(Path(project.root), self.tmp / "hub")
        self.assertIsNone(outcome.doc["broken_files"][0]["resolve"])

    def test_health_read_names_invalid_json_kind(self):
        """A grammar error is kind invalid_json with its column; nothing else stops."""
        project = self.make('{"close": "x" "brand": "y"}')
        judged = catalogs.read(Path(project.root), project.config, previous={}, incremental=False)
        self.assertEqual((judged.broken[0]["kind"], judged.broken[0]["line"]), ("invalid_json", 1))
        self.assertIsNotNone(judged.broken[0]["column"])


class PlanTests(SideBySide):
    """The rules, block by block."""

    def plan(self, text: str):
        """The plan of German written as *text*."""
        project = self.make(text)
        return engine.preview(project, DE).plan

    def test_contacts_case_rules_and_union(self):
        """A passing side beats a failing one, English copy loses, a tie keeps ours and is listed, one-sided texts stay."""
        plan = self.plan(CONTACTS)
        by_key = {c.key: c for c in plan.choices}
        self.assertEqual(plan.blocks, 1)
        # Placeholder lost on the second side: ours wins by rule, nothing for a person.
        self.assertEqual((by_key["greet"].chosen, by_key["greet"].reason), ("ours", ""))
        # Ours is a copy of English: theirs wins by rule.
        self.assertEqual((by_key["open"].chosen, by_key["open"].reason), ("theirs", ""))
        # Both fine and different: ours kept, listed with both versions.
        self.assertEqual((by_key["save"].chosen, by_key["save"].reason), ("ours", engine.REASON_TIE))
        self.assertEqual((by_key["save"].ours, by_key["save"].theirs), ("Speichern", "Sichern"))
        self.assertEqual([c.key for c in plan.needs_person], ["save"])
        self.assertEqual((plan.only_ours, plan.only_theirs), (0, 1))
        merged = json.loads(plan.updated)
        self.assertEqual(merged["greet"], "Hallo {name}")
        self.assertEqual(merged["open"], "Öffnen")
        self.assertEqual(merged["save"], "Speichern")
        self.assertEqual(merged["@save"], {"description": "button"})
        self.assertEqual(merged["extra"], "Nur hier")
        self.assertEqual(merged["close"], "Schließen")

    def test_neither_passes_keeps_ours_and_lists_both(self):
        """Both sides lose the placeholder: ours kept, listed as neither with both versions."""
        text = conflicted('<<<<<<< HEAD\n  "greet": "Hallo",\n=======\n  "greet": "Hi",\n>>>>>>> other\n')
        plan = self.plan(text)
        self.assertEqual([(c.key, c.chosen, c.reason, c.ours, c.theirs) for c in plan.needs_person],
                         [("greet", "ours", engine.REASON_NEITHER, "Hallo", "Hi")])
        self.assertEqual(json.loads(plan.updated)["greet"], "Hallo")

    def test_empty_value_does_not_pass(self):
        """An empty side loses to a filled one."""
        text = conflicted('<<<<<<< HEAD\n  "save": "",\n=======\n  "save": "Sichern",\n>>>>>>> other\n')
        plan = self.plan(text)
        self.assertEqual((plan.choices[0].chosen, plan.choices[0].reason), ("theirs", ""))

    def test_only_notes_differ_is_listed(self):
        """Same text, different "@" notes: ours kept, listed so nothing is hidden."""
        text = conflicted('<<<<<<< HEAD\n  "save": "Sichern",\n  "@save": {"d": 1},\n=======\n'
                          '  "save": "Sichern",\n  "@save": {"d": 2},\n>>>>>>> other\n')
        plan = self.plan(text)
        self.assertEqual([(c.key, c.reason) for c in plan.needs_person], [("save", engine.REASON_NOTES)])

    def test_bytes_outside_blocks_are_untouched_and_crlf_kept(self):
        """Everything before and after a block is byte-identical; the block uses the file's line ending."""
        text = CONTACTS.replace("\n", "\r\n")
        plan = self.plan(text)
        self.assertTrue(plan.updated.startswith('{\r\n  "close": "Schließen",\r\n'.encode("utf-8")))
        self.assertTrue(plan.updated.endswith('  "brand": "Saropa"\r\n}\r\n'.encode("utf-8")))
        self.assertNotIn(b"\r\r", plan.updated)
        self.assertNotIn(b"\n\n", plan.updated.replace(b"\r\n", b""))

    def test_block_as_last_members_gets_no_trailing_comma(self):
        """A block before the closing brace ends without a comma."""
        text = ('{\n  "close": "Schließen",\n<<<<<<< HEAD\n  "save": "Speichern"\n=======\n  "save": "Sichern"\n'
                '>>>>>>> other\n}\n')
        plan = self.plan(text)
        self.assertEqual(json.loads(plan.updated), {"close": "Schließen", "save": "Speichern"})

    def test_two_blocks_each_decided(self):
        """Several blocks are all resolved; the count is exact."""
        block = '<<<<<<< HEAD\n  "{k}": "{a}",\n=======\n  "{k}": "{b}",\n>>>>>>> other\n'
        text = '{\n' + block.format(k="save", a="Speichern", b="Sichern") + block.format(k="open", a="Öffnen", b="Open") + \
            '  "brand": "Saropa"\n}\n'
        plan = self.plan(text)
        self.assertEqual(plan.blocks, 2)
        self.assertEqual(json.loads(plan.updated)["open"], "Öffnen")

    def test_diff3_base_section_is_dropped(self):
        """The common-ancestor section of a diff3 conflict is not a side."""
        text = conflicted('<<<<<<< HEAD\n  "save": "Speichern",\n||||||| base\n  "save": "Old",\n=======\n'
                          '  "save": "Sichern",\n>>>>>>> other\n')
        plan = self.plan(text)
        self.assertEqual(json.loads(plan.updated)["save"], "Speichern")

    def test_no_marker_changes_nothing(self):
        """A clean file has nothing to write."""
        self.assertIsNone(self.plan('{\n  "close": "x"\n}\n').updated)


class RefusalTests(SideBySide):
    """A file that would still be invalid is never written."""

    def refuses(self, text: str) -> str:
        """The refusal sentence of German written as *text*."""
        project = self.make(text)
        with self.assertRaises(engine.ConflictFixError) as caught:
            engine.preview(project, DE)
        return str(caught.exception)

    def test_unterminated_conflict(self):
        """A conflict that never ends is refused with its line."""
        self.assertIn("line 2", self.refuses('{\n<<<<<<< HEAD\n  "save": "x"\n}\n'))

    def test_stray_marker(self):
        """A lone ======= is not a block."""
        self.assertIn("unexpected marker", self.refuses('{\n  "save": "x",\n=======\n  "open": "y"\n}\n'))

    def test_side_that_is_not_whole_texts(self):
        """A side cut in the middle of a text is refused."""
        self.assertIn("not made of whole texts",
                      self.refuses('{\n<<<<<<< HEAD\n  "save": "Spei\n=======\n  "save": "Sichern"\n>>>>>>> o\n}\n'))

    def test_result_still_invalid_is_refused_and_says_why(self):
        """Everything outside the block is invalid too (a missing comma): the merged file is refused whole."""
        text = '{\n  "close": "x"\n<<<<<<< HEAD\n  "save": "a"\n=======\n  "save": "b"\n>>>>>>> o\n}\n'
        message = self.refuses(text)
        self.assertIn("would still not be valid JSON", message)
        self.assertIn("nothing was changed", message)

    def test_text_also_outside_the_block_is_refused(self):
        """Keeping a side would list a text twice: refused with its own words."""
        text = '{\n  "save": "x",\n<<<<<<< HEAD\n  "save": "a",\n=======\n  "save": "b",\n>>>>>>> o\n  "open": "c"\n}\n'
        self.assertIn("listed twice", self.refuses(text))

    def test_english_and_unknown_files_are_refused(self):
        """The English file and an unlisted path are never fixed."""
        project = self.make(CONTACTS)
        for path in (wp.SOURCE, "l10n/other.json"):
            with self.assertRaises(engine.ConflictFixError):
                engine.preview(project, path)


class CommandTests(SideBySide):
    """``resolve_conflict`` as the screen runs it, with its backup and Undo."""

    def setUp(self):
        """An approved temp project in a temp hub."""
        self.project = self.make(CONTACTS)
        self.hub = self.tmp / "hub"
        self.name = wp.approve(self.hub, self.project)

    def cli(self, *extra: str, file: str = DE) -> tuple[int, str, str]:
        """Run the command with the temp hub and backup folder."""
        return wp.run_cli(cli, ["--settings-dir", str(self.hub), self.name, "--file", file,
                                "--backup-root", str(self.project.backup_root), *extra])

    def test_preview_writes_nothing_and_shows_both_versions(self):
        """Without --apply the document lists the texts for a person with both versions; the file is untouched."""
        code, out, _err = self.cli("--json")
        doc = json.loads(out)
        self.assertEqual((code, doc["schema"], doc["applied"], doc["written"], doc["blocks"]), (0, "resolve-conflict.v1", False, False, 1))
        self.assertEqual([(r["key"], r["ours"], r["theirs"]) for r in doc["needs_person"]], [("save", "Speichern", "Sichern")])
        self.assertEqual(self.german.read_text(encoding="utf-8"), CONTACTS)

    def test_apply_writes_one_backup_and_undo_restores(self):
        """--apply writes a readable file with one backup run; Undo puts the conflicted file back."""
        code, out, err = self.cli("--apply", "--json")
        self.assertEqual(code, 0, err)
        doc = json.loads(out)
        self.assertTrue(doc["written"])
        self.assertTrue(doc["backup_run"])
        JsonDoc.parse(self.german.read_bytes(), DE)
        result = file_undo.undo(Path(self.project.backup_root), self.project.name, Path(self.project.root),
                                doc["backup_run"], apply=True)
        self.assertTrue(result.ok if hasattr(result, "ok") else result)
        self.assertEqual(self.german.read_text(encoding="utf-8"), CONTACTS)

    def test_refused_apply_leaves_file_and_backups_alone(self):
        """A result that would be invalid: exit 1, the sentence in ``refused``, the file untouched, no backup."""
        broken = '{\n  "close": "x"\n<<<<<<< HEAD\n  "save": "a"\n=======\n  "save": "b"\n>>>>>>> o\n}\n'
        self.german.write_text(broken, encoding="utf-8", newline="")
        code, out, _err = self.cli("--apply", "--json")
        self.assertEqual(code, 1)
        self.assertIn("nothing was changed", json.loads(out)["refused"])
        self.assertEqual(self.german.read_text(encoding="utf-8"), broken)
        self.assertFalse((Path(self.project.backup_root) / self.project.name).exists())

    def test_unapproved_project_is_not_written(self):
        """Changes not allowed: refused, the file unchanged."""
        name = wp.approve(self.tmp / "hub2", self.project, approved=False)
        code, _out, _err = wp.run_cli(cli, ["--settings-dir", str(self.tmp / "hub2"), name, "--file", DE, "--apply",
                                            "--backup-root", str(self.project.backup_root)])
        self.assertEqual(code, 1)
        self.assertEqual(self.german.read_text(encoding="utf-8"), CONTACTS)

    def test_english_file_is_refused(self):
        """The English file is never changed by this fix."""
        code, out, _err = self.cli("--apply", "--json", file=wp.SOURCE)
        self.assertEqual(code, 1)
        self.assertTrue(json.loads(out)["refused"])

    def test_clean_file_says_nothing_to_do(self):
        """No marker: exit 0 and no write."""
        self.german.write_text('{\n  "close": "x"\n}\n', encoding="utf-8", newline="")
        code, out, _err = self.cli("--apply", "--json")
        doc = json.loads(out)
        self.assertEqual((code, doc["blocks"], doc["written"]), (0, 0, False))


if __name__ == "__main__":
    unittest.main()
