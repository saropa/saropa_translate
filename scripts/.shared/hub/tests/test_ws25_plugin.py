"""The Claude Code plugin, its skills and the catalog-edit guard (WS25 task 4).

Why: the plugin is how Claude Code gets the hub's tools and skills, and its
PreToolUse hook stops the hand-edited catalog values the bug queue is full
of. ``claude plugin validate`` is not available in the cloud, so the
manifests are checked here against the fields Claude Code reads, and the
hook is run in process on a temp hub: it refuses an edit of a registered
translation file and allows the US English source and every other file.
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

import contextlib  # noqa: E402
import importlib.util  # noqa: E402
import io  # noqa: E402
import json  # noqa: E402
import re  # noqa: E402
import tempfile  # noqa: E402
import unittest  # noqa: E402

from hub.l10n import configure  # noqa: E402
from hub.mcp import guard, tools  # noqa: E402

PLUGIN = _hub_env.REPO / "integrations" / "claude"
MARKET = _hub_env.REPO / ".claude-plugin" / "marketplace.json"
_FRONT = re.compile(r"^---\n(.*?)\n---\n", re.S)


def front_matter(path: Path) -> dict:
    """The simple ``key: value`` front matter of a skill or command file."""
    match = _FRONT.match(path.read_text(encoding="utf-8"))
    if match is None:
        return {}
    return dict(line.split(": ", 1) for line in match.group(1).splitlines() if ": " in line)


def load_hook():
    """The hook script as a module (it is a standalone file inside the plugin)."""
    spec = importlib.util.spec_from_file_location("guard_catalog_edit", PLUGIN / "hooks" / "guard_catalog_edit.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class ManifestTests(unittest.TestCase):
    """Marketplace, plugin, MCP and hook files."""

    def test_marketplace_points_at_the_plugin(self):
        """One plugin, its source a folder with a plugin manifest of the same name."""
        market = json.loads(MARKET.read_text(encoding="utf-8"))
        self.assertTrue(market["name"] and market["owner"]["name"])
        [entry] = market["plugins"]
        source = (_hub_env.REPO / entry["source"]).resolve()
        self.assertEqual(source, PLUGIN.resolve())
        manifest = json.loads((PLUGIN / ".claude-plugin" / "plugin.json").read_text(encoding="utf-8"))
        self.assertEqual(manifest["name"], entry["name"])
        self.assertRegex(manifest["version"], r"^\d+\.\d+\.\d+$")

    def test_mcp_server_starts_the_hub_command(self):
        """The server is translate.py mcp, found through SAROPA_TRANSLATE_HOME (the plugin is copied)."""
        servers = json.loads((PLUGIN / ".mcp.json").read_text(encoding="utf-8"))["mcpServers"]
        args = servers["saropa-translate"]["args"]
        self.assertEqual(args[-2:], ["${SAROPA_TRANSLATE_HOME}/scripts/translate.py", "mcp"])

    def test_hook_covers_every_file_tool(self):
        """PreToolUse on Edit, Write, MultiEdit and NotebookEdit runs the guard script in the plugin."""
        hooks = json.loads((PLUGIN / "hooks" / "hooks.json").read_text(encoding="utf-8"))["hooks"]
        [entry] = hooks["PreToolUse"]
        self.assertEqual(set(entry["matcher"].split("|")), set(load_hook().FILE_TOOLS))
        self.assertIn("${CLAUDE_PLUGIN_ROOT}/hooks/guard_catalog_edit.py", entry["hooks"][0]["command"])

    def test_skills_and_commands(self):
        """Four skills, name equal to the folder, a description under 1024 characters; two commands."""
        skills = sorted(p for p in (PLUGIN / "skills").iterdir() if p.is_dir())
        self.assertEqual([p.name for p in skills], ["saropa-translate-add-locale", "saropa-translate-audit",
                                                    "saropa-translate-fix-findings", "saropa-translate-setup"])
        names = set(tools.BY_NAME)
        for folder in skills:
            meta = front_matter(folder / "SKILL.md")
            self.assertEqual(meta.get("name"), folder.name)
            self.assertTrue(0 < len(meta.get("description", "")) <= 1024, folder.name)
            # Every tool a skill names in backticks exists, so a rename cannot leave a skill stale.
            body = (folder / "SKILL.md").read_text(encoding="utf-8")
            for word in re.findall(r"`([a-z]+_[a-z_]+)`", body):
                if word not in ("user_directed", "check_id", "would_write"):
                    self.assertIn(word, names, f"{folder.name} names unknown tool {word}")
        for name in ("translate-status", "translate-audit"):
            self.assertTrue(front_matter(PLUGIN / "commands" / f"{name}.md").get("description"))


class GuardTests(unittest.TestCase):
    """The catalog-edit guard on a temp hub."""

    @classmethod
    def setUpClass(cls):
        """English messages regardless of the machine's locale."""
        configure(locale="en")

    def setUp(self):
        """A temp hub with the synthetic project registered."""
        self._tmp = tempfile.TemporaryDirectory(prefix="saropa_ws25_guard_")
        self.root, self.project = wh.make_hub(Path(self._tmp.name))
        self.hook = load_hook()

    def tearDown(self):
        """Remove the temp folder."""
        self._tmp.cleanup()

    def decide(self, tool: str, path: Path) -> dict | None:
        """The hook's answer for one call, the hub found through the repository."""
        field = self.hook.FILE_TOOLS[tool]
        with contextlib.redirect_stderr(io.StringIO()):
            return self.hook.decide({"tool_name": tool, "tool_input": {field: str(path)}}, str(_hub_env.REPO),
                                    str(self.root))

    def test_translation_file_refused(self):
        """Edit or Write of the German file: deny, naming set_value."""
        german = self.project.root / "l10n" / "bundle.l10n.de.json"
        for tool in ("Edit", "Write", "MultiEdit"):
            answer = self.decide(tool, german)
            out = answer["hookSpecificOutput"]
            self.assertEqual(out["permissionDecision"], "deny")
            self.assertIn("set_value", out["permissionDecisionReason"])
        self.assertEqual(guard.check(german, self.root).locale, "de")

    def test_source_and_other_files_allowed(self):
        """The US English source, the config and a file outside any project are allowed."""
        for path in (self.project.root / "l10n" / "bundle.l10n.json",
                     self.project.root / ".saropa-translate" / "config.json", Path(self._tmp.name) / "notes.md"):
            self.assertIsNone(self.decide("Write", path), path)

    def test_no_home_or_other_tool_allows(self):
        """Without SAROPA_TRANSLATE_HOME, or for a tool that edits no file, the edit is allowed."""
        german = self.project.root / "l10n" / "bundle.l10n.de.json"
        with contextlib.redirect_stderr(io.StringIO()):
            self.assertIsNone(self.hook.decide({"tool_name": "Edit", "tool_input": {"file_path": str(german)}},
                                               None))
        self.assertIsNone(self.hook.decide({"tool_name": "Bash", "tool_input": {"command": "ls"}}, "x"))


if __name__ == "__main__":
    unittest.main()
