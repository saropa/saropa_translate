"""Tests for the apps that can be closed to free graphics memory.

Synthetic command output only: no process is listed, closed or started.
"""
from __future__ import annotations

import json
import sys
import unittest
from pathlib import Path

# Cache isolation first (repo rule), then the hub test environment.
_SHARED = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(_SHARED / "i18n" / "tests"))
import _isolation  # noqa: E402,F401
import _hub_env  # noqa: E402,F401  (after _isolation)
from hub.pc_profile import gpu_apps, ram_apps  # noqa: E402

MIB = gpu_apps.MIB


def proc(pid, name, parent=0, session=1, path="C:\\Program Files\\X\\x.exe", description=""):
    """One process table row."""
    return {"pid": pid, "parent": parent, "name": name, "session": session, "path": path,
            "description": description}


def output(processes, memory):
    """The query's JSON for *processes* and {pid: MiB}."""
    return json.dumps({"session": 1, "processes": processes,
                       "memory": [{"name": f"pid_{p}_luid_0x0_phys_0", "bytes": m * MIB} for p, m in memory.items()]})


class ParseTests(unittest.TestCase):
    """What is offered for closing, and what never is."""

    def test_system_and_needed_processes_are_never_offered(self):
        """Windows, its shell, other sessions, unreadable paths, Ollama and the editor are left out."""
        rows = [proc(1, "dwm.exe", path=None), proc(2, "explorer.exe", path="C:\\WINDOWS\\explorer.exe"),
                proc(3, "SearchHost.exe", path="C:\\WINDOWS\\SystemApps\\a\\SearchHost.exe"),
                proc(4, "ollama.exe"), proc(5, "Code.exe"), proc(6, "svc.exe", session=0),
                proc(7, "locked.exe", path=None), proc(8, "tool.exe", path="C:\\Windows\\System32\\tool.exe"),
                proc(9, "firefox.exe", description="Firefox Developer Edition")]
        found = gpu_apps.parse(output(rows, {n: 100 for n in range(1, 10)}))
        self.assertEqual(found, [("Firefox Developer Edition", 100 * MIB)])

    def test_one_app_is_one_line_and_a_web_view_belongs_to_its_app(self):
        """Processes are grouped; a web view counts for the app that opened it, or not at all."""
        rows = [proc(10, "WhatsApp.Root.exe", description="WhatsApp.Root"),
                proc(11, "msedgewebview2.exe", parent=10), proc(12, "msedgewebview2.exe", parent=11),
                proc(13, "SearchHost.exe", path="C:\\Windows\\SystemApps\\s.exe"),
                proc(14, "msedgewebview2.exe", parent=13), proc(15, "msedgewebview2.exe", parent=999),
                proc(16, "firefox.exe", description="Firefox"), proc(17, "firefox.exe", parent=16, description="Firefox"),
                proc(18, "small.exe")]
        found = gpu_apps.parse(output(rows, {10: 34, 11: 100, 12: 40, 14: 90, 15: 90, 16: 500, 17: 81, 18: 2}))
        self.assertEqual(found, [("Firefox", 581 * MIB), ("WhatsApp", 174 * MIB)])

    def test_unusable_output_is_unknown(self):
        """No JSON, or no per-process rows, is unknown rather than "no apps"."""
        self.assertIsNone(gpu_apps.parse("Get-CimInstance : Invalid class"))
        self.assertIsNone(gpu_apps.parse(output([], {})))


class RamAppsTests(unittest.TestCase):
    """System-memory holders use the same filters as graphics memory, from each process's private bytes."""

    def ram_output(self, rows, mib):
        """The system-memory query's JSON: each row carries its private bytes."""
        return json.dumps({"session": 1, "processes": [{**r, "bytes": mib.get(r["pid"], 0) * MIB} for r in rows]})

    def test_apps_are_grouped_filtered_and_largest_first(self):
        """Windows and the editor are never named; small holders are left out; one app is one line."""
        rows = [proc(1, "dwm.exe", path=None), proc(2, "Code.exe"),
                proc(3, "chrome.exe", description="Google Chrome"),
                proc(4, "chrome.exe", parent=3, description="Google Chrome"),
                proc(5, "slack.exe", description="Slack"), proc(6, "tiny.exe", description="Tiny")]
        found = ram_apps.parse(self.ram_output(rows, {1: 900, 2: 900, 3: 1000, 4: 500, 5: 1200, 6: 20}))
        self.assertEqual(found, [("Google Chrome", 1500 * MIB), ("Slack", 1200 * MIB)])

    def test_unusable_output_is_unknown(self):
        """Garbage or an empty table is unknown, so the refusal keeps its general sentence."""
        self.assertIsNone(ram_apps.parse("Access denied"))
        self.assertIsNone(ram_apps.parse(json.dumps({"session": 1, "processes": []})))


class PlanTests(unittest.TestCase):
    """The fewest apps that cover the shortfall."""

    APPS = [("A", 600 * MIB), ("B", 200 * MIB), ("C", 100 * MIB)]

    def names(self, short):
        """The plan's app names and whether they are enough."""
        plan = gpu_apps.closing_plan(self.APPS, short * MIB)
        return [a["name"] for a in plan["apps"]], plan["apps_enough"]

    def test_largest_first_with_margin(self):
        """One app when it covers shortfall plus margin; more when it does not; none when nothing can."""
        self.assertEqual(self.names(56), (["A"], True))
        self.assertEqual(self.names(500), (["A", "B"], True))
        self.assertEqual(self.names(880), (["A", "B", "C"], True))
        self.assertEqual(self.names(901), ([], False))


if __name__ == "__main__":
    unittest.main()
