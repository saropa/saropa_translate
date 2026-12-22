#!/usr/bin/env python3
"""Fast static guards for the pre-commit hook and ``build.py check``.

Why: publish.py was the first place the static guard tests ran, so 20 of 25 releases failed there
(docs/analysis/publish_failure_causes.md, categories A, C and D). Each guard here runs an EXISTING
guard test (single source of truth: the test is the rule; nothing is re-implemented) and, where the
failure has a mechanical fix, repairs it and re-runs the guard instead of failing.

Guards (all static: no model, no network, no extension TypeScript suite, no full suite):
  write_source_scan   direct catalog write outside hub/write          fail-only
  drive_paths         a drive-letter folder in shipped code           fail-only
  language_list       a literal language list in hub code             fail-only
  report_pages        hard-coded text or raw colors in report pages   fail-only
  command_tables      translate.py command table, groups, README      README table self-heals
  l10n_config         every catalog area/fragment is a config resource   resource entry self-heals
  settings_fixture    extension settings fixture equals the catalog   self-heals (regenerated)
  contract_fixtures   every fixture is named in a contract            naming self-heals
  changelog_text      drive path / key / user name in CHANGELOG.md    fail-only (hook only)

Self-heal rules: back up each file first (``.saropa/translate/hook_backups/<time>/``, git-ignored),
write the repair, re-run the guard, then stage ONLY the repaired files by explicit path. ``--undo``
restores the newest backup. A guard that still fails after repair, or has no repair, fails with what
failed, why, and the exact edit to make.

Usage:
    py -3 scripts/.shared/hooks/static_guards.py --staged <path> [<path> ...]   (pre-commit hook)
    py -3 scripts/.shared/hooks/static_guards.py --all                          (build.py check)
    py -3 scripts/.shared/hooks/static_guards.py --undo
Exit codes: 0 all pass (or repaired), 1 a guard failed.
"""
from __future__ import annotations

import datetime
import json
import os
import re
import shutil
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

# scripts/.shared/hooks/static_guards.py -> repo root is parents[3].
HERE = Path(__file__).resolve()
SHARED = HERE.parents[1]
REPO = HERE.parents[3]
HUB_TESTS = SHARED / "hub" / "tests"
TOOL_TESTS = SHARED / "tests"
I18N_TESTS = SHARED / "i18n" / "tests"
BACKUP_ROOT = REPO / ".saropa" / "translate" / "hook_backups"
# This run's backup folder, named once so the parent and every repair child write to the same one.
BACKUP_RUN = BACKUP_ROOT / datetime.datetime.now().strftime("%Y%m%d-%H%M%S")


def rel(path: Path) -> str:
    """Repository-relative path with forward slashes: the form editors and terminals make clickable."""
    return path.resolve().relative_to(REPO).as_posix()


# ── repairs ───────────────────────────────────────────────────────────────────────────────────────
# A repair returns the files it rewrote (empty when it had nothing to do). Each backs a file up
# through _write() before changing it, so one --undo reverses every repair of the run.
_run_backup: Path | None = None


def _write(path: Path, text: str) -> None:
    """Write *text* to *path* after copying the old file into this run's backup folder."""
    global _run_backup
    # One folder per run keeps --undo a single step; the parent names it in the environment so every
    # repair subprocess of the run shares it. Created lazily so a clean run leaves nothing.
    if _run_backup is None:
        named = os.environ.get("SAROPA_GUARD_BACKUP")
        _run_backup = Path(named) if named else BACKUP_ROOT / datetime.datetime.now().strftime("%Y%m%d-%H%M%S")
    dest = _run_backup / rel(path)
    dest.parent.mkdir(parents=True, exist_ok=True)
    # Keep the file's own line endings: a repair that flipped CRLF to LF would show as a whole-file diff.
    newline = "\r\n" if path.exists() and b"\r\n" in path.read_bytes() else "\n"
    if path.exists():
        shutil.copy2(path, dest)
    path.write_text(text, encoding="utf-8", newline=newline)


def _import_test(folder: Path, name: str):
    """Import a guard test module so a repair reads the same constants the guard asserts on."""
    # Cache isolation first, as every i18n test does (repo rule): the import must never touch .cache/.
    for p in (I18N_TESTS, folder, SHARED):
        if str(p) not in sys.path:
            sys.path.insert(0, str(p))
    import importlib
    return importlib.import_module(name)


def repair_settings_fixture() -> list[Path]:
    """Regenerate catalog.rows and catalog.groups of the extension settings fixture from the catalog.

    The fixture is a copy of ``settings show`` for the fields the extension reads; any catalog row
    change makes it stale, and regenerating it is exactly what the test's own message asks for.
    """
    mod = _import_test(HUB_TESTS, "test_settings_allowlist")
    mod.l10n.configure(locale="en")
    data = mod.catalog.as_data(mod.l10n.t)
    want_rows = [{k: r[k] for k in mod.FIXTURE_FIELDS} for r in data["rows"]]
    doc = json.loads(mod.FIXTURE.read_text(encoding="utf-8"))
    # Nothing to do when the fixture already matches; no rewrite means no backup and no staging.
    if doc["catalog"].get("rows") == want_rows and doc["catalog"].get("groups") == data["groups"]:
        return []
    doc["catalog"]["rows"], doc["catalog"]["groups"] = want_rows, data["groups"]
    _write(mod.FIXTURE, json.dumps(doc, indent=2, ensure_ascii=False) + "\n")
    return [mod.FIXTURE]


def repair_readme_commands() -> list[Path]:
    """Bring the command rows of scripts/README.md's translate.py section in line with COMMANDS.

    Edits only the table rows: existing rows keep their hand-written text, a missing command gets a
    row built from its own summary and gate, a removed command loses its row, rows follow the table's
    order, and a missing group gets its heading and table. Prose between the tables is never touched.
    The README documents the table, so the table is the source of truth.
    """
    mod = _import_test(TOOL_TESTS, "test_entry_dispatch")
    readme = REPO / "scripts" / "README.md"
    text = readme.read_text(encoding="utf-8")
    head, sep, rest = text.partition("## translate.py")
    body, sep2, tail = rest.partition("\n## ")
    lines = body.split("\n")
    expected = mod.TRANSLATE_MODULE.grouped()
    # Existing row text by command name, so regenerated tables keep the owner's wording.
    old_rows = {ln.split("`", 2)[1]: ln for ln in lines if ln.startswith("| `")}

    def rows_for(rows) -> list[str]:
        """The table rows of one group: old text when there is one, else built from the command."""
        return [old_rows.get(c.name) or f"| `{c.name}` | {c.summary} | {c.gate} |" for _n, c in rows]

    def new_group(heading: str, rows) -> list[str]:
        """A whole group block for a heading the README lacks."""
        return [f"### {heading}", "", "| Command | Does | Gate |", "|---|---|---|", *rows_for(rows), ""]

    out: list[str] = []
    seen: list[str] = []
    i = 0
    while i < len(lines):
        ln = lines[i]
        if ln.startswith("### "):
            heading = ln[4:].strip()
            seen.append(heading)
            # A group the table no longer has: leave its heading and rows (the guard then names it).
            rows = next((r for h, r in expected if h == heading), None)
            out.append(ln)
            i += 1
            # Copy up to and through the first row block, replacing the block by the expected rows.
            while i < len(lines) and not lines[i].startswith("### "):
                if lines[i].startswith("| `") and rows is not None:
                    while i < len(lines) and lines[i].startswith("| `"):
                        i += 1
                    out.extend(rows_for(rows))
                    rows = None
                    continue
                out.append(lines[i])
                i += 1
            continue
        out.append(ln)
        i += 1
    # Missing groups: insert before the next expected group that exists, else at the end of the section.
    for idx, (heading, rows) in enumerate(expected):
        if heading in seen:
            continue
        block = new_group(heading, rows)
        later = next((h for h, _r in expected[idx + 1:] if h in seen or h in [e[0] for e in expected[:idx]]), None)
        at = next((k for k, ln in enumerate(out) if later and ln == f"### {later}"), len(out))
        out[at:at] = block
        seen.append(heading)
    new = head + sep + "\n".join(out) + sep2 + tail
    # Identical text means the README already matches the table: no rewrite, no backup, no staging.
    if new == text:
        return []
    _write(readme, new)
    return [readme]


def repair_contract_fixture_names() -> list[Path]:
    """Name every unlisted fixture in the contract that already lists its family.

    A fixture ``<family>.<case>.json`` is added as `` `.<case>.json` `` to the end of the Fixtures
    paragraph of the contract that names ``<family>.`` in full. A fixture of a brand-new family has
    no contract to join, so it stays unrepaired and the guard reports it.
    """
    mod = _import_test(HUB_TESTS, "test_contract_fixtures")
    docs = {p: p.read_text(encoding="utf-8") for p in sorted(mod.CONTRACTS.glob("*.md"))}
    alltext = "\n".join(docs.values())
    changed: dict[Path, str] = {}
    for fx in sorted(mod.FIXTURES.glob("*.json")):
        family, _dot, case = fx.name.partition(".")
        short = "`." + case + "`"
        if fx.name in alltext or short in alltext or not case:
            continue
        for path, text in docs.items():
            text = changed.get(path, text)
            idx = text.find("## Fixtures")
            if idx < 0 or f"`{family}." not in text[idx:]:
                continue
            end = text.find("\n\n", idx + len("## Fixtures") + 2)
            end = len(text) if end < 0 else end
            para = text[idx:end]
            # The paragraph's closing period moves after the new name; without one, append.
            para = (para[:-1] if para.endswith(".") else para) + f", {short}" + ("." if para.endswith(".") else "")
            changed[path] = text[:idx] + para + text[end:]
            alltext += short
            break
    for path, text in changed.items():
        _write(path, text)
    return list(changed)


def repair_config_resources() -> list[Path]:
    """Add the config.yaml resource of every catalog area or dashboard fragment that has none.

    The entry is a copy of a sibling of the same family (hub area, or dashboard fragment) with its
    name, source and pattern renamed, so key-scan settings follow the existing convention.
    """
    mod = _import_test(HUB_TESTS, "test_l10n_config")
    doc = json.loads(mod.CONFIG.read_text(encoding="utf-8"))
    resources = doc["resources"]
    listed = {r["source"] for r in resources}
    base = mod.DEFAULT_ROOT.relative_to(mod.REPO).as_posix()
    added = False

    def clone(template_source: str, new_source: str, old_stem: str, new_stem: str) -> None:
        """Insert a renamed copy of the resource whose source is *template_source* after it."""
        nonlocal added
        template = next(r for r in resources if r["source"] == template_source)
        # After the last resource of the same folder, so the family stays together in the file.
        folder = template_source.rsplit("/", 1)[0] + "/"
        pos = max(i for i, r in enumerate(resources) if r["source"].startswith(folder))
        entry = json.loads(json.dumps(template))
        entry["name"] = entry["name"].replace(old_stem, new_stem)
        entry["source"] = new_source
        entry["pattern"] = entry["pattern"].replace(old_stem, new_stem)
        resources.insert(pos + 1, entry)
        added = True

    # Hub areas: template is the first hub area resource.
    hub_tpl = next((r["source"] for r in resources if r["source"].startswith(base + "/en/")), None)
    for area in mod._english_areas():
        src = f"{base}/en/{area}.json"
        if hub_tpl and src not in listed:
            clone(hub_tpl, src, Path(hub_tpl).stem, area)
            listed.add(src)
    # Dashboard fragments: template is the first fragment resource.
    frag_tpl = next((r["source"] for r in resources if r["source"].startswith("dashboard/strings/")), None)
    for src in mod.FRAGMENTS:
        if frag_tpl and src not in listed:
            clone(frag_tpl, src, Path(frag_tpl).name.split(".")[0], Path(src).name.split(".")[0])
            listed.add(src)
    if not added:
        return []
    _write(mod.CONFIG, json.dumps(doc, indent=2, ensure_ascii=False) + "\n")
    return [mod.CONFIG]


# ── guards ────────────────────────────────────────────────────────────────────────────────────────
@dataclass
class Guard:
    """One static guard: the existing test to run, when it matters, how it heals, how it reads on failure."""

    name: str
    cwd: Path
    specs: tuple[str, ...]
    # Staged-path prefixes that make the guard relevant; any other commit skips it.
    triggers: tuple[str, ...]
    why: str
    todo: str
    repairs: tuple[Callable[[], list[Path]], ...] = ()
    # A guard run in-process instead of through unittest (the changelog text check).
    func: Callable[[], tuple[bool, str]] | None = None
    hook_only: bool = False
    note: str = field(default="")


def _changelog_text() -> tuple[bool, str]:
    """Run build.py check's own CHANGELOG content check (drive path, key, user name) and capture it."""
    import contextlib
    import io
    # Lazy import: cmd_check imports this module for its guard step, so a top-level import would loop.
    sys.path.insert(0, str(SHARED / "commands"))
    import cmd_check
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        problems = cmd_check.check_changelog(REPO / "CHANGELOG.md", Path.home().name)
    return problems == 0, buf.getvalue()


_HUB = ("scripts/.shared/hub/",)
GUARDS: tuple[Guard, ...] = (
    Guard("write_source_scan", HUB_TESTS, ("test_write_source_scan",), _HUB,
          "A hub module writes a file outside hub/write, and the scan does not know it.",
          "Route catalog bytes through hub.write.commit_value, or, for a non-catalog file (settings, "
          "report, log), add the module and its reason to NON_CATALOG_WRITERS in "
          "scripts/.shared/hub/tests/test_write_source_scan.py. Which one is a decision about the code."),
    Guard("drive_paths", TOOL_TESTS,
          ("test_no_drive_paths.NoDrivePathTests.test_shipped_code_names_no_machine_folder",),
          ("scripts/", "extension/src/", "dashboard/"),
          "Shipped code names a drive-letter folder; it would ship in the install file and break on other machines.",
          "Replace the path with a setting or a machine_defaults.py lookup (the one file allowed to hold "
          "the owner's folders). Which setting is a decision about the code."),
    Guard("language_list", HUB_TESTS, ("test_l10n_picker.NoLanguageListInCodeTests",), _HUB,
          "Hub code holds a literal list of language codes; languages are a user setting, never code.",
          "Read the list from the settings view or the catalog folders; a rule table that only looks like "
          "a list goes in _ALLOWED in scripts/.shared/hub/tests/test_l10n_picker.py with its reason."),
    Guard("report_pages", HUB_TESTS, ("test_report_pages",),
          ("scripts/.shared/hub/report/", "scripts/.shared/hub/l10n/", "dashboard/"),
          "A report page holds hard-coded text, a raw color or an undefined token.",
          "Move the text into the page's string catalog and use a design token for the color."),
    Guard("command_tables", TOOL_TESTS,
          ("test_entry_dispatch.TranslateTableTests", "test_entry_dispatch.TranslateGroupTests",
           "test_entry_dispatch.ReadmeTableTests"),
          ("scripts/translate.py", "scripts/build.py", "scripts/README.md", "scripts/.shared/commands/"),
          "The translate.py command table, its groups and scripts/README.md disagree.",
          "A new command needs a table row, a known group, a reachable target file and (README is "
          "regenerated for you) a README row.", repairs=(repair_readme_commands,)),
    Guard("l10n_config", HUB_TESTS, ("test_l10n_config.ConfigShapeTests",),
          ("scripts/.shared/hub/l10n/locales/en/", "dashboard/strings/", "extension/package.nls.json",
           "extension/l10n/bundle.l10n.json", ".saropa/translate/config.yaml"),
          "A catalog file exists that .saropa/translate/config.yaml does not list, so it is never translated or audited.",
          "Add the resource to .saropa/translate/config.yaml (done for you for hub areas and dashboard "
          "fragments); a duplicate or missing locale there needs a manual edit.",
          repairs=(repair_config_resources,)),
    Guard("settings_fixture", HUB_TESTS, ("test_settings_allowlist.ExtensionFixtureTests",),
          ("scripts/.shared/hub/settings/", "extension/test/fixtures/screens/settings.ok.json"),
          "extension/test/fixtures/screens/settings.ok.json no longer equals the settings catalog.",
          "Regenerate catalog.rows and catalog.groups in that fixture from `settings show`.",
          repairs=(repair_settings_fixture,)),
    Guard("contract_fixtures", HUB_TESTS, ("test_contract_fixtures",),
          ("docs/contracts/", "extension/test/fixtures/", "scripts/.shared/hub/l10n/locales/en/"),
          "A fixture or reason key is not covered by a contract or the catalog.",
          "Name each new fixture in the Fixtures paragraph of its contract in docs/contracts/ (done for you "
          "when its family is already listed) and add reason keys to the hub catalog.",
          repairs=(repair_contract_fixture_names,)),
    Guard("changelog_text", REPO, (), ("CHANGELOG.md",),
          "CHANGELOG.md ships in the install file and holds a drive path, key or user name.",
          "Remove the path, key or user name from the line named above.", func=_changelog_text, hook_only=True),
)


@dataclass
class Result:
    """Outcome of one guard run."""

    guard: Guard
    ok: bool
    output: str
    seconds: float
    repaired: list[Path] = field(default_factory=list)


def _run_once(g: Guard) -> tuple[bool, str]:
    """Run the guard's existing test (or function) once; return pass flag and its output."""
    if g.func is not None:
        return g.func()
    env = dict(os.environ, PYTHONUTF8="1")
    # unittest resolves test modules from the test folder, as the tests expect (they build paths from __file__).
    proc = subprocess.run([sys.executable, "-m", "unittest", *g.specs], cwd=str(g.cwd), env=env,
                          capture_output=True, text=True, encoding="utf-8", errors="replace",
                          stdin=subprocess.DEVNULL, timeout=120, check=False)
    return proc.returncode == 0, proc.stdout + proc.stderr


def run_guard(g: Guard) -> Result:
    """Run a guard; on failure apply its repairs, re-run once, and report what was repaired."""
    started = time.monotonic()
    ok, out = _run_once(g)
    repaired: list[Path] = []
    # A repair only helps a failing guard; each is idempotent and returns what it rewrote.
    if not ok and g.repairs:
        for repair in g.repairs:
            # A child process, because importing a hub test module blocks process starts in the importer
            # (its _hub_env guard), and the guard re-run below must start one.
            proc = subprocess.run([sys.executable, str(HERE), "--repair", repair.__name__],
                                  env=dict(os.environ, PYTHONUTF8="1", SAROPA_GUARD_BACKUP=str(BACKUP_RUN)),
                                  capture_output=True, text=True, encoding="utf-8", errors="replace",
                                  stdin=subprocess.DEVNULL, timeout=120, check=False)
            if proc.returncode != 0:
                out += f"\n[repair {repair.__name__} failed: {proc.stderr.strip()[-300:]}]"
                continue
            repaired += [REPO / name for name in json.loads(proc.stdout.strip().splitlines()[-1] or "[]")]
        if repaired:
            ok, out = _run_once(g)
    return Result(g, ok, out, time.monotonic() - started, repaired)


def _failure_lines(out: str) -> list[str]:
    """The failing test ids, their assertion text, and the repo file:line frames, read from unittest output."""
    lines: list[str] = []
    all_lines = out.splitlines()
    for at, raw in enumerate(all_lines):
        line = raw.strip()
        # The offending item (a file:line) is printed on the line after "First extra element".
        if line.startswith("First extra element") and at + 1 < len(all_lines):
            lines.append(all_lines[at + 1].strip())
        # unittest shortens a long "Lists differ" message; the lines after it name the offending items in full.
        if (line.startswith(("FAIL:", "ERROR:", "First extra element", "First list contains", "Second list contains"))
                or re.match(r"^\w*(Error|Exception)\b|^AssertionError", line)):
            lines.append(line)
        m = re.match(r'File "([^"]+)", line (\d+)', line)
        # Only repo files make clickable paths; library frames are noise.
        if m and str(REPO).lower() in m.group(1).lower() and "unittest" not in m.group(1):
            lines.append(f"{rel(Path(m.group(1)))}:{m.group(2)}")
    return lines[:14]


def report(res: Result) -> None:
    """Print one result in plain words: what failed, why, what to do, with clickable paths."""
    g = res.guard
    if res.ok:
        fixed = f"; repaired {', '.join(rel(p) for p in res.repaired)}" if res.repaired else ""
        print(f"[guards] {g.name}: PASS ({res.seconds:.1f}s){fixed}")
        return
    print(f"[guards] {g.name}: FAIL ({res.seconds:.1f}s)")
    print(f"  What failed: {g.why}")
    for line in _failure_lines(res.output) or res.output.strip().splitlines()[-6:]:
        print(f"    {line}")
    print(f"  What to do: {g.todo}")
    print(f"  Guard test: {rel(g.cwd)}/{g.specs[0].split('.')[0]}.py" if g.specs else "  Guard: CHANGELOG.md")


def _stage(paths: list[Path]) -> None:
    """Stage exactly the repaired files by explicit path, so the commit carries its own repairs and nothing else."""
    if paths:
        subprocess.run(["git", "add", "--", *[rel(p) for p in paths]], cwd=str(REPO), check=False,
                       stdin=subprocess.DEVNULL)


def select(staged: list[str] | None, *, hook: bool) -> list[Guard]:
    """Guards relevant to the staged paths (None means every guard); hook-only guards run in the hook only."""
    out = []
    for g in GUARDS:
        if g.hook_only and not hook:
            continue
        if staged is None or any(p.replace("\\", "/").startswith(g.triggers) or p in g.triggers for p in staged):
            out.append(g)
    return out


def run(staged: list[str] | None, *, hook: bool) -> int:
    """Run the relevant guards in parallel, stage repairs, print results; 0 when every guard passes."""
    guards = select(staged, hook=hook)
    if not guards:
        return 0
    started = time.monotonic()
    # Repairs write files and tests read them, so guards that can repair run one after another AFTER the
    # read-only guards; the read-only ones run together because they cannot interfere.
    plain = [g for g in guards if not g.repairs]
    healing = [g for g in guards if g.repairs]
    with ThreadPoolExecutor(max_workers=max(1, min(8, len(plain)))) as pool:
        results = list(pool.map(run_guard, plain))
    results += [run_guard(g) for g in healing]
    for res in results:
        report(res)
        _stage(res.repaired)
    failed = [r.guard.name for r in results if not r.ok]
    total = f"{time.monotonic() - started:.1f}s"
    if failed:
        print(f"[guards] FAILED: {', '.join(failed)} ({total})")
        return 1
    print(f"[guards] {len(results)} guard(s) passed ({total})")
    return 0


def undo() -> int:
    """Restore every file of the newest backup folder over its repaired copy."""
    runs = sorted(BACKUP_ROOT.glob("*")) if BACKUP_ROOT.is_dir() else []
    if not runs:
        print("[guards] nothing to undo: no repair has been made")
        return 0
    newest = runs[-1]
    for src in newest.rglob("*"):
        if src.is_file():
            dest = REPO / src.relative_to(newest)
            shutil.copy2(src, dest)
            print(f"[guards] restored {rel(dest)} (re-stage it if the commit already included the repair)")
    return 0


def main(argv: list[str]) -> int:
    """Entry: --staged PATH... (hook), --all (build check), --undo."""
    # Child mode: run one repair and print the files it rewrote as a JSON list of repo-relative paths.
    if argv[:1] == ["--repair"]:
        fn = {f.__name__: f for g in GUARDS for f in g.repairs}[argv[1]]
        print(json.dumps([rel(p) for p in fn()]))
        return 0
    if argv[:1] == ["--undo"]:
        return undo()
    if argv[:1] == ["--all"]:
        return run(None, hook=False)
    if argv[:1] == ["--staged"]:
        return run(argv[1:], hook=True)
    print(__doc__)
    return 2


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
