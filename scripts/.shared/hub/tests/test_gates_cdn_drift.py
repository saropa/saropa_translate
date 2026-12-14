"""``hub.gates.cdn_drift``: the public-host consistency check, on small trees built in temporary folders."""
from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

# Cache isolation first (repo rule).
_SHARED = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(_SHARED / "i18n" / "tests"))
import _isolation  # noqa: E402,F401

sys.path.insert(0, str(_SHARED))

from hub.gates import cdn_drift  # noqa: E402

HOST_A = "pub-8660492f0a1b4c2d9e3f.r2.dev"
HOST_B = "pub-1234abcd5678ef90aaaa.r2.dev"
# Shapes taken from contacts: a Python constant and a Dart constant.
PY = f'R2_PUBLIC_BASE = "https://{HOST_A}"\n'
DART = f"static const String cdnBase = 'https://{{}}/arb';\n"
BASE = {"schema": "project-config.v1", "locales": ["de"],
        "resources": [{"name": "app", "adapter": "arb", "source": "lib/l10n/app_en.arb",
                       "pattern": "lib/l10n/app_{file_tag}.arb"}]}


class _Tree(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(prefix="saropa cdn ", ignore_cleanup_errors=True)
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name).resolve()

    def put(self, rel: str, text: str) -> None:
        path = self.root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")


class DefaultTests(_Tree):
    """The defaults reproduce contacts: scripts/*.py and lib/*.dart, the R2 public host."""

    def test_consistent_tree_passes(self):
        self.put("scripts/publish.py", PY)
        self.put("lib/cdn.dart", DART.format(HOST_A))
        result = cdn_drift.run(self.root)
        self.assertEqual((result["status"], result["fix"], result["items"]), ("ok", None, []))
        self.assertEqual(result["data"], {"scanned": 2, "hosts": [HOST_A]})

    def test_no_host_at_all_passes(self):
        self.put("scripts/a.py", "x = 1\n")
        result = cdn_drift.run(self.root)
        self.assertEqual((result["status"], result["data"]["hosts"]), ("ok", []))

    def test_drift_lists_every_file_with_its_host_and_a_plain_fix(self):
        self.put("scripts/publish.py", PY)
        self.put("scripts/verify.py", PY)
        self.put("lib/cdn.dart", DART.format(HOST_B))
        result = cdn_drift.run(self.root)
        self.assertEqual(result["status"], "failed")
        self.assertEqual({(i["path"], i["host"]) for i in result["items"]},
                         {("scripts/publish.py", HOST_A), ("scripts/verify.py", HOST_A), ("lib/cdn.dart", HOST_B)})
        # No button can pick the right host: the fix is a sentence.
        self.assertEqual((result["fix"]["kind"], result["fix"]["action"]), ("text", None))
        self.assertTrue(result["fix"]["text"])

    def test_caches_and_other_folders_are_ignored(self):
        self.put("scripts/publish.py", PY)
        self.put("scripts/__pycache__/x.py", f'X = "{HOST_B}"\n')
        self.put("lib/.dart_tool/x.dart", f"'{HOST_B}'\n")
        self.put("other/y.py", f'X = "{HOST_B}"\n')
        self.assertEqual(cdn_drift.run(self.root)["status"], "ok")


class ConfigTests(_Tree):
    """Files and patterns from the project's settings."""

    def settings(self, block: dict) -> None:
        self.put(".saropa/translate/config.json", json.dumps({**BASE, "gates": {"cdn_urls": block}}))

    def test_own_files_and_patterns(self):
        self.put("tools/a.js", "const U = 'https://cdn.example.com/v1';\n")
        self.put("web/b.ts", "const U = 'https://cdn.example.org/v1';\n")
        self.put("scripts/c.py", f'X = "{HOST_A}"\nY = "{HOST_B}"\n')
        self.settings({"files": ["tools/*.js", "web/*.ts"], "patterns": [r"cdn\.example\.[a-z]+"]})
        result = cdn_drift.run(self.root)
        self.assertEqual(result["status"], "failed")
        self.assertEqual({i["path"] for i in result["items"]}, {"tools/a.js", "web/b.ts"})

    def test_each_pattern_is_its_own_service(self):
        # Two different things matched by two patterns are not drift.
        self.put("scripts/a.py", f'A = "{HOST_A}"\nB = "https://cdn.example.com"\n')
        self.settings({"files": ["scripts/*.py"], "patterns": [r"pub-[0-9a-f]+\.r2\.dev", r"cdn\.example\.com"]})
        self.assertEqual(cdn_drift.run(self.root)["status"], "ok")


if __name__ == "__main__":
    unittest.main()
