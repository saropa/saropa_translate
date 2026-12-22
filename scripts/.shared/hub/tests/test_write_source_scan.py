"""Source scan: no catalog write in ``hub/`` outside ``hub/write/`` (WS09 task 6, plan 3.9, invariant 11).

Every hub module is parsed (ast, not regex) and every file-writing call is
listed: ``open``/``Path.open``/``os.fdopen`` with a write mode,
``write_text``, ``write_bytes``, ``os.replace``, ``os.rename``,
``shutil.copy*``/``move``, ``json.dump`` and the hub's own write helpers
(``write_json_atomic``, ``append_jsonl``). A module outside ``hub/write/``
with such a call fails unless it is listed in ``NON_CATALOG_WRITERS`` with
the reason it writes and what it writes. A listed module that imports the
catalog adapters fails too: knowing catalog formats and writing files is
the T20 pattern.

Adding a new hub module that writes a file: route catalog bytes through
``hub.write.commit_value``; for any other file (settings, reports, logs),
add the module here with its reason in the same PR.
"""
from __future__ import annotations

import ast
import json
import sys
import unittest
from pathlib import Path

# Cache isolation first (repo rule), then the hub test environment.
_SHARED = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(_SHARED / "i18n" / "tests"))
import _isolation  # noqa: E402,F401
import _hub_env  # noqa: E402,F401  (after _isolation)

HUB = _hub_env.SHARED / "hub"
INCIDENT_T20 = _hub_env.REPO / "tests" / "incidents" / "T20_manual_edit_bypasses_write_path.json"

# Hub modules (relative to hub/) that write files that are not catalogs.
NON_CATALOG_WRITERS: dict[str, str] = {
    "envelope.py": "the --json document on a private duplicate of the process's stdout, no file on disk; never a catalog",
    "storage.py": "storage profile report JSON (WS18)",
    "issues/ts_fix_list.py": "the generated TypeScript list of translation-writing fixes in the extension source; never a catalog",
    "models/model_settings.py": "model choice settings file (WS17)",
    "models/model_quality.py": "tracked quality store model_quality.json, C11 import (WS17)",
    "keystore/store.py": "encrypted API key store (WS20)",
    "pc_profile/loader.py": "PC setup profile JSON (WS18)",
    "setup/fixes.py": "setup fix log (WS22)",
    "engines/startguard.py": "the lock file of a server start, in the system temp folder; never a catalog",
    "engines/signin.py": "the sign-in launcher's copy and its configuration in the hub folder; never a catalog",
    "engines/signin_launch.py": "the record of the last sign-in start, beside the launcher's copy; never a catalog",
    "memory/_jsonl.py": "hub state stores under .saropa/translate/: protected, known_bad, provenance, levels (WS09)",
    "memory/tm_sync.py": "the translation memory outbox tm_outbox.jsonl in the hub folder; never a catalog",
    # Fix: these two modules arrived without their rows, so this scan failed on origin/main.
    "crash.py": "the hub's errors log (appended, rotated to <name>.1) in the hub logs folder; never a catalog",
    "spans/brand_list.py": "the brand-term list state file under the hub settings folder; never a catalog",
    "project_folder.py": "moves the hub's folder to .saropa/translate/ and keeps its .gitignore rule; never a catalog",
    "project_config/_io.py": "JSON helpers for hub settings, the project registry and audit output (WS07)",
    "audit/c5.py": "audit JSON (C5) under the hub folder (WS07)",
    "report/render.py": "report files (md, csv, json, html) into the --out folder only (WS08)",
    # Fix: the QA ledger arrived without its row, so this scan failed on the merged tree.
    "audit/qa_ledger.py": "QA queue status ledger bugs/qa_queue/qa_status.json (findings qa-close); never a catalog",
    "failed_report/store.py": "failed translation reports (JSON, Markdown, index) in the hub folder; never a catalog",
    "redo/journal.py": "redo journal in the hub folder (old and new values for review); never a catalog",
    "engines/blobs.py": "unused Ollama model files: verified copy to another folder and the ignore list in the hub folder; never a catalog",
    "engines/store_models.py": "Ollama model files moved between model folders (hash-checked copy of blobs and manifests); never a catalog",
    "engines/nllb.py": "the old NLLB engine's model-folder path file in the engine config folder (path only); never a catalog",
    "engines/eventlog.py": "engine event log under reports/ (plans/history/2026.12/2026.12.13/engine_upgrade.md B10); never a catalog",
    "engines/llamacpp/server.py": "the hub's llama-server log in the hub logs folder (its output, for a failed start); never a catalog",
    # The install log has its own module, so the llamacpp command itself stays held to the one-write-path rule.
    "engines/llamacpp/install_log.py": "one log per llama.cpp install attempt in the hub logs folder; never a catalog",
    "engines/llamacpp/relocate.py": "the llama.cpp program moved between llama.cpp folders (verified copy) and its location "
                                    "record in the hub folder; never a catalog",
    # The marker that tells the tool's own install/move staging folders from a person's folder of the same name.
    "engines/llamacpp/files.py": "the one-line marker file in the tool's llama.cpp staging folders (bin.new, bin.moving); "
                                 "never a catalog",
    "engines/online.py": "online check result cache in the hub folder (B4); never a catalog",
    "engines/upgrade.py": "engine trial summaries in the hub folder (B6); never a catalog",
    # The project's settings file is its one write into a project, behind the D30 approval.
    "cli/projconf.py": "project settings: the hub copy, and .saropa/translate/config.yaml when approved; never a catalog",
    "health/store.py": "project check cache and change-note record in the hub folder (W2-13); never a catalog",
    "health/outdated.py": "project check's outdated record (hashes per text) in the hub folder; never a catalog",
    "health/sample_csv.py": "sample list of suspect untracked translations (CSV) in the hub folder; never a catalog",
    # Fix: these modules arrived without their rows, so this scan failed on the merged tree.
    "cli/_engines_checks.py": "the log of one engine install check, in the hub reports folder; never a catalog",
    "imports/_settings.py": "the hub's settings copy (backed up, undoable) when an old project's data is imported; never a catalog",
    "translate/gpu_lock.py": "the GPU lock file naming the process that holds it, in the hub folder; never a catalog",
    "site/catalogs.py": "a website's page-text catalog (the site's own file, atomic replace), written only by site extract --apply; never a language catalog",
    "site/page_io.py": "a website's localized page files (atomic replace), written only by site build --apply; never a language catalog",
    "site/generators.py": "a website's generated pages and feed (atomic replace), written only by site generators --apply; never a language catalog",
    "mcp/server.py":"the MCP protocol stream on this process's own stdout (WS25); never a file",
    "mcp/requests.py": "agent requests, proposals, results and log under <hub>/agents (WS25); never a catalog",
    # Fix: the program-folder move and the old-settings-file repair arrived without their rows, so this scan failed.
    "engines/program_move.py": "Ollama program-folder move: its recovery journal, the downloaded installer and the "
                               "Startup shortcut (with backup); never a catalog",
    "engines/data_move.py": "Ollama's data folder moved behind a junction (verified copy, backup), its journal and the "
                            "list of old copies; never a catalog",
    "pc_profile/legacy_settings.py": "the old Ollama app's settings.json (model folder only, backup first), from the "
                                     "setup fix; never a catalog",
    # Fix: the after-run tools and the run preview arrived without their rows, so this scan failed the release.
    "after_run/python.py": "the per-script Python choice record under <data>/after_run; never a catalog",
    "after_run/steps.py": "the enabled-steps and last-results records under <data>/after_run; never a catalog",
    "after_run/runner.py": "the per-folder run lock under <data>/after_run/locks and step logs (the project's "
                           "reports/after_run only when approved); never a catalog",
    # The preview file is split from translate/preview.py, which imports the adapters and so must not write.
    "translate/preview_store.py": "kept preview answers under <data>/previews (accept writes through "
                                  "commit_value); never a catalog",
    "translate/holding_store.py": "holding database of engine answers in the tool's data folder (set_aside renames "
                                  "it); never a catalog",
    # The writes are split from after_run/app_files.py, which imports the adapters and so must not write.
    "after_run/app_files_store.py": "the app-copy record and comparison cache under <data>/after_run; never a catalog",
    # The file is the started server's own output log, opened for append; the module knows no catalog format.
    "engines/detach.py": "the started server's output appended to its dated log in the hub reports folder; "
                         "never a catalog",
}
# Folders whose modules write hub settings, not catalogs (C15, WS07; not merged yet).
NON_CATALOG_FOLDERS: dict[str, str] = {
    "settings/": "hub and per-project settings files with history (C15, WS07)",
}
# Calls that write a file whatever their arguments.
_ALWAYS = {("os", "replace"), ("os", "rename"), ("shutil", "copy"), ("shutil", "copy2"),
           ("shutil", "copyfile"), ("shutil", "move"), ("json", "dump")}
_METHODS = {"write_text", "write_bytes"}
# Hub helpers that write a file (WS07 project_config/_io.py); a call to one
# is a write like a direct primitive, so a wrapper cannot hide a catalog write.
_HELPERS = {"write_json_atomic", "append_jsonl"}
_WRITE_MODES = set("wax+")


def _mode(call: ast.Call, position: int) -> str | None:
    """The literal mode argument of an open-like call, if any."""
    if len(call.args) > position and isinstance(call.args[position], ast.Constant):
        return str(call.args[position].value)
    for kw in call.keywords:
        # mode= given by name.
        if kw.arg == "mode" and isinstance(kw.value, ast.Constant):
            return str(kw.value.value)
    return None


def find_writes(text: str) -> list[tuple[int, str]]:
    """(line, call) for every file-writing call in module source *text*."""
    hits = []
    for node in ast.walk(ast.parse(text)):
        if not isinstance(node, ast.Call):
            continue
        func = node.func
        name = None
        if isinstance(func, ast.Name) and func.id in _HELPERS:
            name = func.id
        elif isinstance(func, ast.Name) and func.id == "open":
            # Builtin open(path, mode).
            mode = _mode(node, 1)
            name = "open" if mode and _WRITE_MODES & set(mode) else None
        elif isinstance(func, ast.Attribute):
            owner = func.value.id if isinstance(func.value, ast.Name) else None
            if (owner, func.attr) in _ALWAYS or func.attr in _METHODS | _HELPERS:
                name = f"{owner + '.' if owner else ''}{func.attr}"
            elif func.attr == "open":
                # Path.open(mode) takes the mode first.
                mode = _mode(node, 0)
                name = "open" if mode and _WRITE_MODES & set(mode) else None
            elif (owner, func.attr) == ("os", "fdopen"):
                mode = _mode(node, 1)
                name = "os.fdopen" if mode and _WRITE_MODES & set(mode) else None
        if name:
            hits.append((node.lineno, name))
    return hits


def imports_adapters(text: str) -> bool:
    """True when the module imports the catalog adapters."""
    for node in ast.walk(ast.parse(text)):
        if isinstance(node, ast.ImportFrom) and (node.module or "").startswith("hub.adapters"):
            return True
        if isinstance(node, ast.Import) and any(a.name.startswith("hub.adapters") for a in node.names):
            return True
    return False


def violations(rel: str, text: str) -> list[str]:
    """Why module *rel* (relative to hub/) breaks the one-write-path rule; empty when it does not."""
    # hub/write is the write path itself; adapters render bytes and never write.
    if rel.startswith("write/"):
        return []
    hits = find_writes(text)
    if not hits:
        return []
    allowed = rel in NON_CATALOG_WRITERS or any(rel.startswith(f) for f in NON_CATALOG_FOLDERS)
    if allowed and not imports_adapters(text):
        return []
    why = "imports hub.adapters and writes files" if allowed else "writes files outside hub/write"
    return [f"{rel}:{line}: {call} ({why})" for line, call in hits]


def hub_modules() -> list[tuple[str, str]]:
    """(path relative to hub/, source) of every hub module except tests and their fixtures."""
    out = []
    for path in sorted(HUB.rglob("*.py")):
        rel = path.relative_to(HUB).as_posix()
        # Tests write temp files on purpose; models/tests is the model suite.
        if rel.startswith("tests/") or "/tests/" in rel:
            continue
        out.append((rel, path.read_text(encoding="utf-8")))
    return out


class SourceScanTests(unittest.TestCase):
    """Plan 3.9: a test greps the hub source for direct catalog writes."""

    def test_hub_has_no_direct_catalog_write(self):
        """Every write outside hub/write is a listed non-catalog writer."""
        modules = hub_modules()
        self.assertGreater(len(modules), 50)
        found = [v for rel, text in modules for v in violations(rel, text)]
        self.assertEqual(found, [], "route catalog writes through hub.write.commit_value, or list a "
                                    "non-catalog writer in NON_CATALOG_WRITERS with its reason")

    def test_incident_t20_module_fails(self):
        """Incident T20: the throwaway fill script is caught at its path."""
        fixture = json.loads(INCIDENT_T20.read_text(encoding="utf-8"))["setup"]
        rel = fixture["module_path"].removeprefix("hub/")
        found = violations(rel, fixture["module_text"])
        self.assertEqual(len(found), 1)
        self.assertIn("fill.py:7: open", found[0])

    def test_detects_each_write_form(self):
        """Each write primitive is seen; reads are not."""
        text = "\n".join([
            "import os, json, shutil",
            "from pathlib import Path",
            "open(p, 'w')",
            "open(p, mode='ab')",
            "Path(p).write_text(t)",
            "Path(p).write_bytes(b)",
            "Path(p).open('a')",
            "os.replace(a, b)",
            "os.rename(a, b)",
            "shutil.copy2(a, b)",
            "json.dump(o, h)",
            "os.fdopen(fd, 'wb')",
            "write_json_atomic(p, d)",
            "_io.append_jsonl(p, r)",
            "open(p)",
            "open(p, 'rb')",
            "Path(p).read_text()",
            "json.dumps(o)",
        ])
        self.assertEqual([line for line, _ in find_writes(text)], list(range(3, 15)))

    def test_listed_writer_importing_adapters_fails(self):
        """A listed module that learns catalog formats loses its exemption."""
        text = "from hub.adapters import arb\nfrom pathlib import Path\nPath('x').write_bytes(b'')\n"
        self.assertEqual(len(violations("storage.py", text)), 1)
        self.assertEqual(violations("write/commit.py", text), [])


if __name__ == "__main__":
    unittest.main()
