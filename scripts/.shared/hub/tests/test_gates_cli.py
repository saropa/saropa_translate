"""``hub.gates.runner`` and ``translate.py gates``: the registry, the summary document, run and accept."""
from __future__ import annotations

import contextlib
import io
import json
import os
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from unittest import mock

# Cache isolation first (repo rule).
_SHARED = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(_SHARED / "i18n" / "tests"))
import _isolation  # noqa: E402,F401

sys.path.insert(0, str(_SHARED))

from hub import cli  # noqa: E402
from hub.engines.gate import _target_paths  # noqa: E402
from hub.gates import literals, runner  # noqa: E402
from hub.settings import paths, register  # noqa: E402

DART = "class A { build() => Column(children: [Text('Save'), Text(\"Open\"), AppBar(title: 'Home')]); }\n"
HOST_A, HOST_B = "pub-8660492f0a1b4c2d9e3f.r2.dev", "pub-1234abcd5678ef90aaaa.r2.dev"


class _Base(unittest.TestCase):
    """A temporary project, registered, with a data folder of its own."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(prefix="saropa gates cli ", ignore_cleanup_errors=True)
        self.addCleanup(self._tmp.cleanup)
        self.tmp = Path(self._tmp.name).resolve()
        self.data = self.tmp / "data"
        self.root = self.tmp / "app"
        (self.root / "lib").mkdir(parents=True)
        (self.root / "lib/a.dart").write_text(DART, encoding="utf-8")
        patch = mock.patch.dict(os.environ, {paths.SETTINGS_ENV: str(self.data)})
        patch.start()
        self.addCleanup(patch.stop)
        register.add(self.data, self.root, "app")

    def gates(self, *args: str, folder: Path | None = None) -> tuple[int, dict | None, str]:
        """``(exit code, document, stderr)`` of ``gates <folder> ... --json``."""
        out, err = io.StringIO(), io.StringIO()
        argv = ["--ui-locale", "en", "--settings-dir", str(self.data), "gates", str(folder or self.root), *args, "--json"]
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = cli.main(argv)
        text = out.getvalue()
        return code, json.loads(text) if text else None, err.getvalue()


class RunTests(_Base):
    """``gates run``: read only, one summary."""

    def test_document_shape_and_failed_gates_carry_their_fix(self):
        (self.root / "scripts").mkdir()
        (self.root / "scripts/p.py").write_text(f'X = "{HOST_A}"\n', encoding="utf-8")
        (self.root / "lib/c.dart").write_text(f"const u = '{HOST_B}';\n", encoding="utf-8")
        code, doc, _ = self.gates("run")
        self.assertEqual(code, 1)
        self.assertEqual((doc["schema"], doc["status"], doc["refused"], doc["accepted"]), ("gates.v1", "failed", [], None))
        self.assertEqual([g["id"] for g in doc["gates"]], ["literals", "cdn_drift"])
        self.assertEqual(doc["summary"], {"total": 2, "ok": 0, "failed": 2})
        for gate in doc["gates"]:
            self.assertEqual(set(gate), {"id", "title", "about", "status", "message", "items", "fix", "data", "can_accept"})
            # UI rule: no failure without its fix.
            self.assertTrue(gate["fix"]["text"])
            for item in gate["items"]:
                self.assertFalse(Path(item["path"]).is_absolute())
        literals_gate, cdn = doc["gates"]
        self.assertEqual((literals_gate["fix"]["action"], literals_gate["can_accept"]), ("accept_baseline", True))
        self.assertEqual((cdn["fix"]["action"], cdn["can_accept"]), (None, False))

    def test_run_writes_nothing(self):
        self.gates("run")
        self.assertFalse((self.root / ".saropa").exists())

    def test_gate_filter_and_all_passing(self):
        literals.accept(self.root)
        code, doc, _ = self.gates("run", "--gate", "literals")
        self.assertEqual((code, doc["status"], [g["id"] for g in doc["gates"]]), (0, "ok", ["literals"]))
        self.assertIsNone(doc["gates"][0]["fix"])
        code, doc, _ = self.gates("run")
        self.assertEqual((code, doc["summary"]), (0, {"total": 2, "ok": 2, "failed": 0}))
        # Two spellings of the option name the same two gates.
        self.assertEqual(self.gates("run", "--gate", "cdn_drift", "literals")[1]["summary"]["total"], 2)

    def test_unknown_gate_and_not_a_folder(self):
        code, doc, err = self.gates("run", "--gate", "nope")
        self.assertEqual((code, doc), (2, None))
        self.assertIn("nope", err)
        self.assertEqual(self.gates("run", folder=self.tmp / "missing")[0], 2)

    def test_text_output_names_the_fix(self):
        out, err = io.StringIO(), io.StringIO()
        argv = ["--ui-locale", "en", "--settings-dir", str(self.data), "gates", str(self.root), "run"]
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = cli.main(argv)
        self.assertEqual(code, 1)
        self.assertIn("Fix:", out.getvalue())
        self.assertIn("lib/a.dart", out.getvalue())


class AcceptTests(_Base):
    """``gates accept``: the fix action, behind the guard's two gates."""

    def baseline(self) -> Path:
        return self.root / ".saropa/translate/literal_baseline.json"

    def test_accept_writes_the_baseline_and_the_gate_then_passes(self):
        register.set_approval(self.data, "app", True)
        code, doc, _ = self.gates("accept", "--gate", "literals")
        self.assertEqual(code, 0)
        self.assertEqual(doc["accepted"], {"gate": "literals", "files": 1, "total": 3,
                                           "file": ".saropa/translate/literal_baseline.json"})
        self.assertEqual((doc["status"], doc["gates"][0]["status"]), ("ok", "ok"))
        self.assertTrue(self.baseline().is_file())
        self.assertEqual(self.gates("run", "--gate", "literals")[0], 0)

    def test_not_approved_writes_nothing(self):
        code, doc, _ = self.gates("accept", "--gate", "literals")
        self.assertEqual((code, [r["reason_key"] for r in doc["refused"]]), (1, ["gates.refused.not_approved"]))
        self.assertTrue(doc["refused"][0]["reason"])
        self.assertFalse((self.root / ".saropa").exists())

    def test_protected_folder_is_refused_even_when_approved(self):
        register.set_approval(self.data, "app", True)
        with mock.patch.dict(os.environ, {_target_paths().PROTECTED_ENV: str(self.root)}):
            code, doc, _ = self.gates("accept", "--gate", "literals")
        self.assertEqual((code, [r["reason_key"] for r in doc["refused"]]), (1, ["gates.refused.protected"]))
        self.assertFalse((self.root / ".saropa").exists())

    def test_usage_errors(self):
        register.set_approval(self.data, "app", True)
        self.assertEqual(self.gates("accept")[0], 2)
        self.assertEqual(self.gates("accept", "--gate", "literals", "cdn_drift")[0], 2)
        # A gate whose fix is a sentence has no accept action.
        code, doc, err = self.gates("accept", "--gate", "cdn_drift")
        self.assertEqual((code, doc), (2, None))
        self.assertIn("cdn_drift", err)
        self.assertEqual(self.gates("accept", "--gate", "nope")[0], 2)


class RunnerTests(unittest.TestCase):
    """The registry is extensible and one broken gate does not hide the others."""

    def setUp(self):
        # Work on a copy of the registry so a test gate never leaks into another test.
        patch = mock.patch.dict(runner._REGISTRY, clear=False)
        patch.start()
        self.addCleanup(patch.stop)
        self.root = Path(tempfile.mkdtemp(prefix="saropa gates run "))

    def register(self, gate_id: str, fn) -> None:
        runner.register(runner.Gate(gate_id, "gates.title.literals", "gates.about.literals", fn))

    def test_duplicate_id_is_refused(self):
        with self.assertRaises(ValueError):
            runner.register(runner.get("literals"))

    def test_a_crashing_gate_fails_with_a_fix_and_the_others_still_run(self):
        def boom(root, hub):
            raise RuntimeError("disk gone")

        self.register("boom", boom)
        doc = runner.run_gates(self.root)
        by_id = {g["id"]: g for g in doc["gates"]}
        self.assertEqual(by_id["boom"]["status"], "failed")
        self.assertIn("disk gone", by_id["boom"]["message"])
        self.assertTrue(by_id["boom"]["fix"]["text"])
        self.assertEqual(by_id["cdn_drift"]["status"], "ok")
        self.assertEqual(doc["status"], "failed")

    def test_a_failure_without_a_fix_gets_the_generic_one_and_absolute_paths_become_relative(self):
        inside = self.root / "lib" / "a.dart"
        outside = Path(tempfile.gettempdir()) / "elsewhere.dart"
        self.register("bare", lambda root, hub: {"status": "failed", "message": "m",
                                            "items": [{"path": str(inside), "text": "t"},
                                                      {"path": str(outside), "text": "t"},
                                                      {"path": "lib\\b.dart", "text": "t"}]})
        gate = runner.run_gates(self.root, ["bare"])["gates"][0]
        self.assertTrue(gate["fix"]["text"])
        self.assertEqual([i["path"] for i in gate["items"]], ["lib/a.dart", None, "lib/b.dart"])

    def test_runs_in_parallel_and_keeps_registry_order(self):
        barrier = threading.Barrier(2, timeout=10)

        def meet(root, hub):
            # Both gates must be running at the same time for the barrier to open.
            barrier.wait()
            return {"status": "ok", "message": "m", "items": []}

        self.register("one", meet)
        self.register("two", meet)
        doc = runner.run_gates(self.root, ["one", "two"], workers=2)
        self.assertEqual([g["id"] for g in doc["gates"]], ["one", "two"])
        self.assertEqual(doc["status"], "ok")

    def test_unknown_gate(self):
        with self.assertRaises(runner.UnknownGate):
            runner.run_gates(self.root, ["nope"])


if __name__ == "__main__":
    unittest.main()
