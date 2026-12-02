"""``projconf manifest-text``: the one-click %key% fix of literal text in an extension manifest.

Why: the fix edits two files of a project (``package.json`` and ``package.nls.json``), so the rules are
pinned on temporary folders: the key names are the same on every run and never overwrite a key that holds
other text, a preview writes nothing, an unapproved project is refused, and after the write the audit
rule that raised the note finds nothing left.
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
import unittest  # noqa: E402

from hub import cli  # noqa: E402
from hub.configcheck import rules_manifest  # noqa: E402
from hub.project_config import manifest_text  # noqa: E402
from hub.settings import register  # noqa: E402

# A manifest with a command, a setting with enum texts, a view, and two texts that are equal.
MANIFEST = """{
  "name": "demo",
  "engines": { "vscode": "^1.90.0" },
  "contributes": {
    "commands": [
      { "command": "demo.open", "title": "Open the demo", "category": "Demo Tools" },
      { "command": "demo.close", "title": "%command.close%" },
      { "command": "demo.other", "title": "Open the demo" }
    ],
    "configuration": {
      "title": "Demo Settings",
      "properties": {
        "demo.toast.level": {
          "type": "string",
          "description": "Lowest level that shows.",
          "enum": ["hard", "soft"],
          "enumDescriptions": ["Broken only", "Broken and warnings"]
        }
      }
    },
    "views": { "explorer": [ { "id": "demo.view", "name": "Demo View" } ] }
  }
}
"""
NLS = '{\n  "command.close": "Close",\n  "command.open": "Something else"\n}\n'


class _Case(unittest.TestCase):
    """A temporary data folder and a project holding the manifest above."""

    def setUp(self):
        """Create both."""
        self._tmp = tempfile.TemporaryDirectory(prefix="saropa_manifest_text_test_")
        base = Path(self._tmp.name).resolve()
        self.hub = base / "hub"
        self.project = base / "ext"
        self.project.mkdir()
        self.manifest = self.project / "package.json"
        self.nls = self.project / "package.nls.json"
        self.manifest.write_text(MANIFEST, encoding="utf-8")
        self.nls.write_text(NLS, encoding="utf-8")

    def tearDown(self):
        """Remove them."""
        self._tmp.cleanup()

    def run_cli(self, mode: str) -> tuple[int, dict]:
        """``(exit code, document)`` of ``projconf manifest-text --preview|--apply``."""
        out, err = io.StringIO(), io.StringIO()
        line = ["--ui-locale", "en", "--settings-dir", str(self.hub), "projconf", str(self.project),
                "manifest-text", mode, "--json"]
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = cli.main(line)
        return code, json.loads(out.getvalue())

    def approve(self) -> None:
        """Register the folder and record the owner's approval in the temporary registry."""
        result = register.add(self.hub, self.project, "ext", hub_config=True)
        register.set_approval(self.hub, result.name, True)


class PlanTests(_Case):
    """The proposed keys and the diff."""

    def test_keys_follow_the_place_and_the_extension_style(self):
        """Command, setting, enum and view texts get keys like the extension's own."""
        doc = manifest_text.plan(self.project)
        keys = {k["where"]: k["key"] for k in doc["keys"]}
        self.assertEqual(keys["contributes.commands[0].category"], "command.open.category")
        self.assertEqual(keys["contributes.configuration.title"], "config.title")
        self.assertEqual(keys["contributes.configuration.properties.demo.toast.level.description"],
                         "config.toast.level")
        self.assertEqual(keys["contributes.configuration.properties.demo.toast.level.enumDescriptions[0]"],
                         "config.toast.level.hard")
        self.assertEqual(keys["contributes.views.explorer[0].name"], "view.explorer.demo.view")
        self.assertEqual(doc["skipped"], [])

    def test_same_names_on_every_run(self):
        """Deterministic: two plans of the same files hold the same keys in the same order."""
        first = [k["key"] for k in manifest_text.plan(self.project)["keys"]]
        second = [k["key"] for k in manifest_text.plan(self.project)["keys"]]
        self.assertEqual(first, second)

    def test_no_collision_and_no_overwrite(self):
        """A key holding other text is kept; the new text takes a numbered key, and equal texts do not clash."""
        doc = manifest_text.plan(self.project)
        keys = [k["key"] for k in doc["keys"]]
        # "command.open" holds other text in the nls file, so the title goes to .2; it is never overwritten.
        self.assertIn("command.open.2", keys)
        self.assertNotIn("command.open", keys)
        self.assertEqual(len(keys), len(set(keys)))

    def test_a_key_holding_the_same_text_is_reused(self):
        """No second key and no nls line when the key already says the same thing."""
        # "command.open" holds other text, so the title's key is command.open.2, which already holds its text.
        self.nls.write_text('{\n  "command.open": "Something else",\n  "command.open.2": "Open the demo"\n}\n',
                            encoding="utf-8")
        doc = manifest_text.plan(self.project)
        reused = [k for k in doc["keys"] if k["key"] == "command.open.2"]
        self.assertEqual([k["reused"] for k in reused], [True])
        added = [c["after"] for c in doc["changes"] if c["file"] == "package.nls.json"]
        self.assertFalse(any('"command.open.2"' in line for line in added))

    def test_two_texts_on_one_line_are_both_placed(self):
        """A one-line entry with two literals is edited twice, not skipped."""
        self.manifest.write_text(
            '{"engines":{"vscode":"^1"},\n"contributes":{\n"commands":[{"command":"a.b","title":"Hello there","category":"Greetings"}]}}\n',
            encoding="utf-8")
        doc = manifest_text.plan(self.project)
        self.assertEqual((len(doc["keys"]), doc["skipped"]), (2, []))

    def test_nls_file_missing_is_created(self):
        """No package.nls.json yet: the plan writes one holding the new keys."""
        self.nls.unlink()
        doc = manifest_text.plan(self.project)
        self.assertEqual({Path(p).name for p, _t in doc["_write"]}, {"package.json", "package.nls.json"})
        created = json.loads(next(text for p, text in doc["_write"] if p.name == "package.nls.json"))
        self.assertEqual(created["config.title"], "Demo Settings")

    def test_damaged_nls_is_left_alone(self):
        """An unreadable nls file: nothing is offered for writing, and each text says why."""
        self.nls.write_text("{ not json", encoding="utf-8")
        doc = manifest_text.plan(self.project)
        self.assertEqual((doc["changes"], doc["_write"]), ([], []))
        self.assertTrue(doc["skipped"])

    def test_line_endings_and_bom_survive(self):
        """CRLF files stay CRLF and a BOM stays, so the diff holds only the real change."""
        self.manifest.write_bytes(b"\xef\xbb\xbf" + MANIFEST.replace("\n", "\r\n").encode("utf-8"))
        self.nls.write_bytes(b"\xef\xbb\xbf" + NLS.replace("\n", "\r\n").encode("utf-8"))
        doc = manifest_text.plan(self.project)
        for path, text in doc["_write"]:
            with self.subTest(file=path.name):
                self.assertTrue(text.startswith("﻿"))
                self.assertNotIn("\n", text.replace("\r\n", ""))


class CommandTests(_Case):
    """The command: preview writes nothing, apply needs approval, the audit finds nothing after."""

    def test_preview_writes_nothing_and_reports_the_refusal(self):
        """A preview of an unapproved project lists the changes, the reason, and leaves both files as they were."""
        before = (self.manifest.read_bytes(), self.nls.read_bytes())
        code, doc = self.run_cli("--preview")
        self.assertEqual((code, doc["written"]), (0, []))
        self.assertTrue(doc["changes"])
        self.assertEqual([r["reason_key"] for r in doc["refused"]], ["projconf.refused.not_approved"])
        self.assertNotIn("_write", doc)
        self.assertEqual((self.manifest.read_bytes(), self.nls.read_bytes()), before)

    def test_apply_refused_without_approval(self):
        """Apply exits 1 and writes nothing."""
        before = (self.manifest.read_bytes(), self.nls.read_bytes())
        code, doc = self.run_cli("--apply")
        self.assertEqual((code, doc["written"]), (1, []))
        self.assertEqual((self.manifest.read_bytes(), self.nls.read_bytes()), before)

    def test_approved_apply_fixes_the_manifest(self):
        """Both files are written, the diff matches them, and the audit's literal check finds nothing left."""
        self.approve()
        _code, preview = self.run_cli("--preview")
        self.assertEqual(preview["refused"], [])
        code, doc = self.run_cli("--apply")
        self.assertEqual((code, doc["written"]), (0, ["package.nls.json", "package.json"]))
        text = self.manifest.read_text(encoding="utf-8")
        self.assertEqual(rules_manifest.literals(text, json.loads(text)), [])
        nls = json.loads(self.nls.read_text(encoding="utf-8"))
        # Every key of the plan holds its text, and the key that was already there is untouched.
        for entry in preview["keys"]:
            self.assertEqual(nls[entry["key"]], entry["text"])
        self.assertEqual(nls["command.open"], "Something else")
        # The diff shown before the click is what is on disk afterwards.
        for change in preview["changes"]:
            if change["file"] == "package.json":
                self.assertIn(change["after"], text)
        # A second run has nothing left to do.
        again_code, again = self.run_cli("--apply")
        self.assertEqual((again_code, again["changes"], again["written"]), (0, [], []))

    def test_a_write_of_another_plan_than_the_shown_one_is_refused(self):
        """--expect carries the preview's digest; files that changed since then are not written."""
        self.approve()
        _code, preview = self.run_cli("--preview")
        before = (self.manifest.read_bytes(), self.nls.read_bytes())
        # Another text becomes literal after the preview was shown.
        self.manifest.write_text(MANIFEST.replace('"%command.close%"', '"Close it"'), encoding="utf-8")
        edited = self.manifest.read_bytes()
        out, err = io.StringIO(), io.StringIO()
        line = ["--ui-locale", "en", "--settings-dir", str(self.hub), "projconf", str(self.project),
                "manifest-text", "--apply", "--expect", preview["digest"], "--json"]
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = cli.main(line)
        doc = json.loads(out.getvalue())
        self.assertEqual((code, doc["written"], [r["reason_key"] for r in doc["refused"]]),
                         (1, [], ["projconf.refused.changed"]))
        self.assertEqual((self.manifest.read_bytes(), self.nls.read_bytes()), (edited, before[1]))
        # The digest of an unchanged plan is accepted.
        self.manifest.write_bytes(before[0])
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(err):
            self.assertEqual(cli.main(["--ui-locale", "en", "--settings-dir", str(self.hub), "projconf",
                                       str(self.project), "manifest-text", "--apply", "--expect",
                                       preview["digest"], "--json"]), 0)

    def test_the_audit_note_and_the_fix_agree(self):
        """Every literal the audit rule names is either planned or skipped with a reason."""
        listed = rules_manifest.literals(MANIFEST, json.loads(MANIFEST))
        doc = manifest_text.plan(self.project)
        self.assertEqual(len(listed), len(doc["keys"]) + len(doc["skipped"]))


if __name__ == "__main__":
    unittest.main()
