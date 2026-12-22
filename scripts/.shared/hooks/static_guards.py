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
write the repair, re-run the guard, then stage ONLY the repair by patching the index entry (never
``git add`` of a whole file), so the user's own unstaged edits to a repaired file stay unstaged.
``--undo`` restores the newest backup. A guard that still fails after repair, or has no repair, fails
with what failed, why, and the exact edit to make.

Which content is judged: the pre-commit hook (``--staged``) exports the INDEX to a temp folder and runs
every guard and repair against that copy, so an unrelated dirty file in the working tree can never
block or change a commit (the user's working tree is only read and, for a repaired file, patched with
the repair hunk). ``--all`` (build.py check) judges the working tree.

Usage:
    py -3 scripts/.shared/hooks/static_guards.py --staged <path> [<path> ...]   (pre-commit hook)
    py -3 scripts/.shared/hooks/static_guards.py --all                          (build.py check)
    py -3 scripts/.shared/hooks/static_guards.py --undo
Exit codes: 0 all pass (or repaired), 1 a guard failed.
"""
from __future__ import annotations

import ast
import datetime
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

# scripts/.shared/hooks/static_guards.py -> repo root is parents[3]. REPO is the real checkout: where
# the index, the working tree and the backups live. TREE is the folder of files the guards JUDGE: the
# real checkout for --all, a temp export of the index for --staged (see _bind).
HERE = Path(__file__).resolve()
REPO = HERE.parents[3]
BACKUP_ROOT = REPO / ".saropa" / "translate" / "hook_backups"
# This run's backup folder, named once so the parent and every repair child write to the same one.
BACKUP_RUN = BACKUP_ROOT / datetime.datetime.now().strftime("%Y%m%d-%H%M%S")
TREE = REPO
SHARED = HUB_TESTS = TOOL_TESTS = I18N_TESTS = REPO


def _bind(tree: Path) -> None:
    """Point every judged path at *tree* (the real repo, or the temp export of the index).

    Why a function: the guard tests build their paths from their own file location, so judging the
    staged content means running the copies inside the export; the folders this module hands to
    ``_import_test`` and to the test runner have to follow the same root. The environment variable
    carries the choice into the repair children, which import this module afresh.
    """
    global TREE, SHARED, HUB_TESTS, TOOL_TESTS, I18N_TESTS
    TREE = tree
    SHARED = tree / "scripts" / ".shared"
    HUB_TESTS = SHARED / "hub" / "tests"
    TOOL_TESTS = SHARED / "tests"
    I18N_TESTS = SHARED / "i18n" / "tests"
    os.environ["SAROPA_GUARD_TREE"] = str(tree)


# A repair child starts here with the parent's choice already made.
_bind(Path(os.environ["SAROPA_GUARD_TREE"]) if os.environ.get("SAROPA_GUARD_TREE") else REPO)


def rel(path: Path) -> str:
    """Judged-tree-relative path with forward slashes: the same text as the repo path, and what editors make clickable."""
    return path.resolve().relative_to(TREE.resolve()).as_posix()


# ── repairs ───────────────────────────────────────────────────────────────────────────────────────
# A repair returns the files it rewrote (empty when it had nothing to do). Each keeps the file's
# pre-repair bytes through _write(), because the publisher needs them as the base of its three-way
# merge into the index and the working tree, and --undo needs them in --all mode.
_before_dir: Path | None = None


def _write(path: Path, text: str) -> None:
    """Write *text* to *path* after saving the old file under the run's "before" folder (first save wins)."""
    global _before_dir
    # The parent names the folder in the environment so every repair child of one run shares it;
    # created lazily so a clean run leaves nothing behind.
    if _before_dir is None:
        named = os.environ.get("SAROPA_GUARD_BEFORE")
        _before_dir = Path(named) if named else BACKUP_RUN
    dest = _before_dir / rel(path)
    dest.parent.mkdir(parents=True, exist_ok=True)
    # Keep the file's own line endings: a repair that flipped CRLF to LF would show as a whole-file diff.
    newline = "\r\n" if path.exists() and b"\r\n" in path.read_bytes() else "\n"
    # Only the FIRST write of a run is saved: a second repair of the same file would otherwise replace
    # the true original with the first repair's output, and the merge base would be wrong.
    if path.exists() and not dest.exists():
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


def _committed_command_targets() -> dict[str, tuple[str, str]]:
    """{command name: (kind, target)} of the COMMANDS table as last committed (HEAD's scripts/translate.py).

    Why HEAD: the README row of a renamed command is keyed by its OLD name, and only the previous
    table says which target that name pointed at. The file is parsed with ast, never imported, so
    nothing of the old code runs. Empty when there is no HEAD copy (a first commit) or it does not parse.
    """
    proc = subprocess.run(["git", "show", "HEAD:scripts/translate.py"], cwd=str(REPO), capture_output=True,
                          stdin=subprocess.DEVNULL, check=False)
    if proc.returncode != 0:
        return {}
    try:
        tree = ast.parse(proc.stdout.decode("utf-8", "replace"))
    except SyntaxError:
        return {}
    out: dict[str, tuple[str, str]] = {}
    for node in ast.walk(tree):
        # Command("name", "kind", "target", ...): the first three positional strings are the identity.
        if (isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == "Command"
                and len(node.args) >= 3 and all(isinstance(a, ast.Constant) and isinstance(a.value, str)
                                                for a in node.args[:3])):
            out[node.args[0].value] = (node.args[1].value, node.args[2].value)
    return out


def _renamed_commands(current: dict, old_rows: dict[str, str]) -> dict[str, str]:
    """{new name: old name} for each command that has no README row yet but inherits a row by target."""
    old_targets = _committed_command_targets()
    renamed: dict[str, str] = {}
    claimed: set[str] = set()
    for name, cmd in current.items():
        # A command that already has a row keeps it; only an unrowed command can be a rename.
        if name in old_rows:
            continue
        for old_name, ident in old_targets.items():
            # The old name must be gone from the table (else it is a different, still existing command),
            # have a row to carry over, and not be taken by another rename.
            if (ident == (cmd.kind, cmd.target) and old_name in old_rows and old_name not in current
                    and old_name not in claimed):
                renamed[name] = old_name
                claimed.add(old_name)
                break
    return renamed


def repair_readme_commands() -> list[Path]:
    """Bring the command rows of scripts/README.md's translate.py section in line with COMMANDS.

    Edits only the table rows: existing rows keep their hand-written text, a missing command gets a
    row built from its own summary and gate, a removed command loses its row, rows follow the table's
    order, and a missing group gets its heading and table. Prose between the tables is never touched.
    The README documents the table, so the table is the source of truth.
    """
    mod = _import_test(TOOL_TESTS, "test_entry_dispatch")
    readme = TREE / "scripts" / "README.md"
    text = readme.read_text(encoding="utf-8")
    head, sep, rest = text.partition("## translate.py")
    body, sep2, tail = rest.partition("\n## ")
    lines = body.split("\n")
    expected = mod.TRANSLATE_MODULE.grouped()
    # Existing row text by command name, so regenerated tables keep the owner's wording.
    old_rows = {ln.split("`", 2)[1]: ln for ln in lines if ln.startswith("| `")}
    current = {c.name: c for _h, rows in expected for _n, c in rows}
    # Fix: a renamed command used to get a brand-new row built from its summary, so the README lost the
    # hand-written wording of the old row. A command whose name has no row but whose target (kind and
    # file or handler) is the one an old, now-missing name had is the SAME command renamed: it takes
    # that row over, with only the name cell changed. A row is added only for a truly new command and
    # dropped only for a truly removed one.
    for new_name, old_name in _renamed_commands(current, old_rows).items():
        old_rows[new_name] = old_rows[old_name].replace(f"| `{old_name}` |", f"| `{new_name}` |", 1)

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


# The hub's English catalog folder, named once for the advice text.
CATALOG_EN = "scripts/.shared/hub/l10n/locales/en"


def _contract_for_family(docs: dict[Path, str], family: str) -> Path | None:
    """The contract file named after a fixture family, or None.

    Contract files are ``<name>.v1.md`` or ``<name>.md``, with ``_`` or ``-`` in the name; fixture
    families use ``-``. Comparing the normalized names finds ``legacy-import`` in ``legacy_import.v1.md``.
    """
    want = family.lower().replace("_", "-")
    for path in docs:
        stem = re.sub(r"\.v\d+$", "", path.name[:-3]).lower().replace("_", "-")
        if stem == want:
            return path
    return None


def _fixtures_paragraph(text: str) -> tuple[int, int] | None:
    """(start, end) of the first paragraph under ``## Fixtures`` (heading included), or None without one."""
    idx = text.find("## Fixtures")
    if idx < 0:
        return None
    end = text.find("\n\n", idx + len("## Fixtures") + 2)
    # The last paragraph of a file ends at its final character, not at the closing newline: otherwise a
    # name appended to it would land after the newline instead of before the closing period.
    return idx, (len(text.rstrip("\n")) if end < 0 else end)


def _with_name(para: str, name: str) -> str:
    """The Fixtures paragraph with *name* appended to its list; the closing period moves after it."""
    return (para[:-1] if para.endswith(".") else para) + f", {name}" + ("." if para.endswith(".") else "")


def repair_contract_fixture_names() -> list[Path]:
    """Name every unlisted fixture in its contract's Fixtures paragraph, creating the entry for a new family.

    A fixture ``<family>.<case>.json`` is added as `` `.<case>.json` `` to the Fixtures paragraph of the
    contract that already names ``<family>.`` in full. The first fixture of a NEW family has no such
    paragraph entry: if a contract file named after the family exists, the fixture is added there in
    full (`` `<family>.<case>.json` ``), in that contract's own Fixtures paragraph, or in a new
    ``## Fixtures`` paragraph at its end when it has none; later fixtures of the family then join as
    short names. With no contract file for the family nothing can be repaired, and the guard's advice
    names the file to create (``advise_contract_fixtures``).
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
        # 1. The contract that already lists the family in full: join it with the short name.
        for path, text in docs.items():
            text = changed.get(path, text)
            span = _fixtures_paragraph(text)
            if span is None or f"`{family}." not in text[span[0]:]:
                continue
            changed[path] = text[:span[0]] + _with_name(text[span[0]:span[1]], short) + text[span[1]:]
            alltext += short
            break
        else:
            # 2. A new family: its own contract file, if one exists, takes the full name.
            path = _contract_for_family(docs, family)
            if path is None:
                continue
            text = changed.get(path, docs[path])
            span = _fixtures_paragraph(text)
            full = f"`{fx.name}`"
            if span is None:
                # No Fixtures section yet: append the template's heading and paragraph at the end.
                text = text.rstrip("\n") + f"\n\n## Fixtures\n\n{full}.\n"
            else:
                text = text[:span[0]] + _with_name(text[span[0]:span[1]], full) + text[span[1]:]
            changed[path] = text
            alltext += full
    for path, text in changed.items():
        _write(path, text)
    return list(changed)


def _missing_reason_keys(mod) -> tuple[dict[str, dict[str, str]], list[tuple[str, str, str]]]:
    """Reason keys of the new areas the English catalog lacks, split by whether the text is derivable.

    Returns ({area: {key: text}} derivable from a fixture, [(fixture, key, why)] that is not). The text is
    the fixture's own ``reason`` (or ``line`` when that is not a file position, exactly the test's rule).
    A key that two fixtures spell differently has no single text, so it is not derivable.
    """
    english, _problems = mod.load_locale("en")
    texts: dict[str, set[str]] = {}
    where: dict[str, str] = {}
    for fx in sorted(mod.FIXTURES.glob("*.json")):
        for obj in mod.walk(mod.load(fx.name)):
            key = obj.get("reason_key")
            if key is None or key.split(".")[0] not in mod.NEW_AREAS or key in english:
                continue
            position = "column" in obj
            text = obj.get("reason") if obj.get("reason") is not None else (None if position else obj.get("line"))
            where.setdefault(key, fx.name)
            if isinstance(text, str):
                texts.setdefault(key, set()).add(text)
            else:
                texts.setdefault(key, set())
    derivable: dict[str, dict[str, str]] = {}
    manual: list[tuple[str, str, str]] = []
    for key, found in texts.items():
        if len(found) == 1:
            derivable.setdefault(key.split(".")[0], {})[key] = next(iter(found))
        else:
            manual.append((where[key], key, "its fixtures give no English text" if not found
                           else "its fixtures spell the text differently"))
    return derivable, manual


def repair_reason_keys() -> list[Path]:
    """Add each reason key a fixture uses to its area's English catalog file, with the text the fixture shows.

    Self-heals only when the text is derivable (the fixture carries it, and every fixture agrees) and the
    area file exists and is written in the exact form this repair writes, so the diff is one added line.
    Anything else is left to the guard's advice.
    """
    mod = _import_test(HUB_TESTS, "test_contract_fixtures")
    from hub.l10n import DEFAULT_ROOT
    derivable, _manual = _missing_reason_keys(mod)
    changed: list[Path] = []
    for area, keys in sorted(derivable.items()):
        path = DEFAULT_ROOT / "en" / f"{area}.json"
        if not path.is_file():
            continue
        raw = path.read_text(encoding="utf-8")
        doc = json.loads(raw)
        # A hand-formatted file would be reflowed by the rewrite; leave it for the advice instead.
        if json.dumps(doc, indent=2, ensure_ascii=False) + "\n" != raw:
            continue
        doc.update({k: v for k, v in sorted(keys.items()) if k not in doc})
        _write(path, json.dumps(doc, indent=2, ensure_ascii=False) + "\n")
        changed.append(path)
    return changed


def advise_contract_fixtures() -> list[str]:
    """The exact edit for each contract-fixture failure the repairs cannot make (read only)."""
    mod = _import_test(HUB_TESTS, "test_contract_fixtures")
    docs = {p: p.read_text(encoding="utf-8") for p in sorted(mod.CONTRACTS.glob("*.md"))}
    alltext = "\n".join(docs.values())
    lines: list[str] = []
    contracts = rel(mod.CONTRACTS)
    for fx in sorted(mod.FIXTURES.glob("*.json")):
        family, _dot, case = fx.name.partition(".")
        if not case or fx.name in alltext or "`." + case + "`" in alltext:
            continue
        if _contract_for_family(docs, family) is None:
            lines.append(f"Create {contracts}/{family}.v1.md (copy the layout of the nearest contract there) "
                         f"and name `{fx.name}` in its Fixtures paragraph; no contract file exists for the "
                         f"family \"{family}\".")
        else:
            lines.append(f"Name `{fx.name}` in the Fixtures paragraph of {contracts}/{family}.v1.md.")
    _derivable, manual = _missing_reason_keys(mod)
    for fixture, key, why in manual:
        area = key.split(".")[0]
        lines.append(f"Add \"{key}\": \"<English text>\" to {CATALOG_EN}/{area}.json "
                     f"(used by {rel(mod.FIXTURES)}/{fixture}; {why}).")
    # A key that exists but with other text: the test compares fixture and catalog word for word.
    english, _problems = mod.load_locale("en")
    for fx in sorted(mod.FIXTURES.glob("*.json")):
        for obj in mod.walk(mod.load(fx.name)):
            key = obj.get("reason_key")
            if key is None or key.split(".")[0] not in mod.NEW_AREAS or key not in english:
                continue
            position = "column" in obj
            for field_name in ("reason",) if position else ("reason", "line"):
                if field_name in obj and obj[field_name] != english[key]:
                    lines.append(f"Make \"{field_name}\" of {key} the same text in {rel(mod.FIXTURES)}/{fx.name} "
                                 f"and in {CATALOG_EN}/{key.split('.')[0]}.json.")
    # De-duplicate, keep order: one sentence per edit.
    return list(dict.fromkeys(lines))


def repair_config_resources() -> list[Path]:
    """Add the config.yaml resource of every catalog area or dashboard fragment that has none.

    The entry is a copy of a sibling of the same family (hub area, or dashboard fragment) with its
    name, source and pattern renamed, so key-scan settings follow the existing convention.

    Position follows the file's own convention, so the result is deterministic and the diff is one
    block: a family whose entries are already in alphabetical order of source gets the new entry at its
    sorted place; any other family (the file today) gets it after the family's last entry, and several
    new entries of one family land in alphabetical order of source.
    """
    mod = _import_test(HUB_TESTS, "test_l10n_config")
    doc = json.loads(mod.CONFIG.read_text(encoding="utf-8"))
    resources = doc["resources"]
    listed = {r["source"] for r in resources}
    base = mod.DEFAULT_ROOT.relative_to(mod.REPO).as_posix()
    added = False

    def clone(template_source: str, new_source: str, old_stem: str, new_stem: str) -> None:
        """Insert a renamed copy of the resource whose source is *template_source* where its family's order puts it."""
        nonlocal added
        template = next(r for r in resources if r["source"] == template_source)
        folder = template_source.rsplit("/", 1)[0] + "/"
        family = [i for i, r in enumerate(resources) if r["source"].startswith(folder)]
        sources = [resources[i]["source"] for i in family]
        # Sorted family: keep it sorted by inserting before the first larger source. Otherwise (the order
        # is chronological) append after the family's last entry, so the family stays together.
        at = family[-1] + 1
        if sources == sorted(sources):
            bigger = next((i for i in family if resources[i]["source"] > new_source), None)
            at = bigger if bigger is not None else at
        entry = json.loads(json.dumps(template))
        entry["name"] = entry["name"].replace(old_stem, new_stem)
        entry["source"] = new_source
        entry["pattern"] = entry["pattern"].replace(old_stem, new_stem)
        resources.insert(at, entry)
        added = True

    # Hub areas: template is the first hub area resource.
    hub_tpl = next((r["source"] for r in resources if r["source"].startswith(base + "/en/")), None)
    for area in sorted(mod._english_areas()):
        src = f"{base}/en/{area}.json"
        if hub_tpl and src not in listed:
            clone(hub_tpl, src, Path(hub_tpl).stem, area)
            listed.add(src)
    # Dashboard fragments: template is the first fragment resource.
    frag_tpl = next((r["source"] for r in resources if r["source"].startswith("dashboard/strings/")), None)
    for src in sorted(mod.FRAGMENTS):
        if frag_tpl and src not in listed:
            clone(frag_tpl, src, Path(frag_tpl).name.split(".")[0], Path(src).name.split(".")[0])
            listed.add(src)
    if not added:
        return []
    _write(mod.CONFIG, json.dumps(doc, indent=2, ensure_ascii=False) + "\n")
    return [mod.CONFIG]


def repair_generated_ts_fixes() -> list[Path]:
    """Regenerate translationFileFixes.generated.ts from setting_fixes.TRANSLATION_FILE_FIXES when stale."""
    sys.path.insert(0, str(SHARED))
    from hub.issues import ts_fix_list
    # Already current: no rewrite means no backup and no staging.
    if not ts_fix_list.is_stale():
        return []
    # The repair saves the old bytes first, like every other repair here.
    _write(ts_fix_list.TARGET, ts_fix_list.render())
    return [ts_fix_list.TARGET]


# ── guards ────────────────────────────────────────────────────────────────────────────────────────
@dataclass
class Guard:
    """One static guard: the existing test to run, when it matters, how it heals, how it reads on failure."""

    name: str
    # Test folder relative to the judged tree (resolved with TREE at run time, so --staged judges the export).
    cwd: Path
    specs: tuple[str, ...]
    # Staged-path prefixes that make the guard relevant; any other commit skips it.
    triggers: tuple[str, ...]
    why: str
    todo: str
    repairs: tuple[Callable[[], list[Path]], ...] = ()
    # A guard run in-process instead of through unittest (the changelog text check).
    # Read-only helpers that name the exact edit when the guard still fails after its repairs.
    advisors: tuple[Callable[[], list[str]], ...] = ()
    func: Callable[[], tuple[bool, str]] | None = None
    hook_only: bool = False
    note: str = field(default="")


def _changelog_text() -> tuple[bool, str]:
    """Run build.py check's own CHANGELOG content check (drive path, key, user name) and capture it."""
    import contextlib
    import io
    # Lazy import: cmd_check imports this module for its guard step, so a top-level import would loop.
    # The runner's own copy (HERE), not the export: its code is the checker, TREE only supplies the text.
    sys.path.insert(0, str(HERE.parents[1] / "commands"))
    import cmd_check
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        problems = cmd_check.check_changelog(TREE / "CHANGELOG.md", Path.home().name)
    return problems == 0, buf.getvalue()


_HUB = ("scripts/.shared/hub/",)
_HUB_T = Path("scripts/.shared/hub/tests")
_TOOL_T = Path("scripts/.shared/tests")
GUARDS: tuple[Guard, ...] = (
    Guard("write_source_scan", _HUB_T, ("test_write_source_scan",), _HUB,
          "A hub module writes a file outside hub/write, and the scan does not know it.",
          "Route catalog bytes through hub.write.commit_value, or, for a non-catalog file (settings, "
          "report, log), add the module and its reason to NON_CATALOG_WRITERS in "
          "scripts/.shared/hub/tests/test_write_source_scan.py. Which one is a decision about the code."),
    Guard("drive_paths", _TOOL_T,
          ("test_no_drive_paths.NoDrivePathTests.test_shipped_code_names_no_machine_folder",),
          ("scripts/", "extension/src/", "dashboard/"),
          "Shipped code names a drive-letter folder; it would ship in the install file and break on other machines.",
          "Replace the path with a setting or a machine_defaults.py lookup (the one file allowed to hold "
          "the owner's folders). Which setting is a decision about the code."),
    Guard("language_list", _HUB_T, ("test_l10n_picker.NoLanguageListInCodeTests",), _HUB,
          "Hub code holds a literal list of language codes; languages are a user setting, never code.",
          "Read the list from the settings view or the catalog folders; a rule table that only looks like "
          "a list goes in _ALLOWED in scripts/.shared/hub/tests/test_l10n_picker.py with its reason."),
    Guard("report_pages", _HUB_T, ("test_report_pages",),
          ("scripts/.shared/hub/report/", "scripts/.shared/hub/l10n/", "dashboard/"),
          "A report page holds hard-coded text, a raw color or an undefined token.",
          "Move the text into the page's string catalog and use a design token for the color."),
    Guard("command_tables", _TOOL_T,
          ("test_entry_dispatch.TranslateTableTests", "test_entry_dispatch.TranslateGroupTests",
           "test_entry_dispatch.ReadmeTableTests"),
          ("scripts/translate.py", "scripts/build.py", "scripts/README.md", "scripts/.shared/commands/"),
          "The translate.py command table, its groups and scripts/README.md disagree.",
          "A new command needs a table row, a known group, a reachable target file and (README is "
          "regenerated for you) a README row.", repairs=(repair_readme_commands,)),
    Guard("l10n_config", _HUB_T, ("test_l10n_config.ConfigShapeTests",),
          ("scripts/.shared/hub/l10n/locales/en/", "dashboard/strings/", "extension/package.nls.json",
           "extension/l10n/bundle.l10n.json", ".saropa/translate/config.yaml"),
          "A catalog file exists that .saropa/translate/config.yaml does not list, so it is never translated or audited.",
          "Add the resource to .saropa/translate/config.yaml (done for you for hub areas and dashboard "
          "fragments); a duplicate or missing locale there needs a manual edit.",
          repairs=(repair_config_resources,)),
    Guard("settings_fixture", _HUB_T, ("test_settings_allowlist.ExtensionFixtureTests",),
          ("scripts/.shared/hub/settings/", "extension/test/fixtures/screens/settings.ok.json"),
          "extension/test/fixtures/screens/settings.ok.json no longer equals the settings catalog.",
          "Regenerate catalog.rows and catalog.groups in that fixture from `settings show`.",
          repairs=(repair_settings_fixture,)),
    Guard("generated_ts_fixes", _HUB_T, ("test_arb_crlf_fix.WritesLocalesPinTests.test_generated_ts_fix_list_is_not_stale",),
          ("scripts/.shared/hub/issues/", "extension/src/screens/tabs/translationFileFixes.generated.ts"),
          "extension/src/screens/tabs/translationFileFixes.generated.ts no longer equals setting_fixes.TRANSLATION_FILE_FIXES.",
          "Regenerate it with scripts/.shared/hub/issues/ts_fix_list.py (done for you).",
          repairs=(repair_generated_ts_fixes,)),
    Guard("contract_fixtures", _HUB_T, ("test_contract_fixtures",),
          ("docs/contracts/", "extension/test/fixtures/", "scripts/.shared/hub/l10n/locales/en/"),
          "A fixture or reason key is not covered by a contract or the catalog.",
          "Name each new fixture in the Fixtures paragraph of its contract in docs/contracts/ (done for you "
          "when a contract for its family exists) and add reason keys to the hub catalog (done for you "
          "when the fixture carries the text).",
          repairs=(repair_contract_fixture_names, repair_reason_keys),
          advisors=(advise_contract_fixtures,)),
    Guard("changelog_text", Path("."), (), ("CHANGELOG.md",),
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
    # Plain-words edits for what the repairs could not fix (see Guard.advisors).
    advice: list[str] = field(default_factory=list)


def _child(*args: str) -> subprocess.CompletedProcess:
    """Run this module as a child on the judged tree, sharing the run's "before" folder.

    A child, because importing a hub test module blocks process starts in the importer (its _hub_env
    guard), and the guard re-run must start one.
    """
    env = dict(_clean_env(), SAROPA_GUARD_TREE=str(TREE), SAROPA_GUARD_BEFORE=str(_before_root()))
    return subprocess.run([sys.executable, str(HERE), *args], env=env, capture_output=True, text=True,
                          encoding="utf-8", errors="replace", stdin=subprocess.DEVNULL, timeout=120, check=False)


def _before_root() -> Path:
    """Where repairs save pre-repair bytes: the undo folder for --all, a scratch folder beside the export for --staged."""
    named = os.environ.get("SAROPA_GUARD_BEFORE")
    return Path(named) if named else BACKUP_RUN


def _clean_env() -> dict[str, str]:
    """The environment for a guard run: UTF-8, and no GIT_* variable that would aim git at the real repo.

    The hook runs with GIT_INDEX_FILE (and sometimes GIT_DIR) set; a test running in the staged export
    must find the export's own repository, not the real one, or it would judge the working checkout.
    """
    return {k: v for k, v in dict(os.environ, PYTHONUTF8="1").items()
            if not (k.startswith("GIT_") and TREE.resolve() != REPO.resolve())}


def _run_once(g: Guard) -> tuple[bool, str]:
    """Run the guard's existing test (or function) once; return pass flag and its output."""
    if g.func is not None:
        return g.func()
    env = _clean_env()
    # unittest resolves test modules from the test folder, as the tests expect (they build paths from __file__).
    proc = subprocess.run([sys.executable, "-m", "unittest", *g.specs], cwd=str(TREE / g.cwd), env=env,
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
            proc = _child("--repair", repair.__name__)
            if proc.returncode != 0:
                out += f"\n[repair {repair.__name__} failed: {proc.stderr.strip()[-300:]}]"
                continue
            repaired += [TREE / name for name in json.loads(proc.stdout.strip().splitlines()[-1] or "[]")]
        if repaired:
            ok, out = _run_once(g)
    advice: list[str] = []
    # Still failing: ask each advisor for the exact edit the repairs could not make.
    if not ok:
        for advisor in g.advisors:
            proc = _child("--advise", advisor.__name__)
            if proc.returncode == 0 and proc.stdout.strip():
                advice += json.loads(proc.stdout.strip().splitlines()[-1])
    return Result(g, ok, out, time.monotonic() - started, repaired, advice)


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
        # Only judged-tree files make clickable paths; library frames are noise. The path is made
        # repo-relative, so a frame inside the staged export reads like the working-tree file.
        if m and str(TREE).lower() in m.group(1).lower() and "unittest" not in m.group(1):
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
    for line in res.advice:
        print(f"  Exact edit: {line}")
    print(f"  Guard test: {(g.cwd / g.specs[0].split('.')[0]).as_posix()}.py" if g.specs else "  Guard: CHANGELOG.md")


# ── publishing a repair ───────────────────────────────────────────────────────────────────────────
def _git(*args: str, data: bytes | None = None) -> subprocess.CompletedProcess:
    """Run git in the real repo (index and working tree), bytes in and out, never prompting."""
    return subprocess.run(["git", *args], cwd=str(REPO), input=data, capture_output=True,
                          stdin=None if data is not None else subprocess.DEVNULL, check=False)


def _merge3(base: bytes, ours: bytes, theirs: bytes) -> bytes | None:
    """Three-way merge of the repair into *ours*: base to *theirs* is the repair, *ours* is the user's content.

    Returns the merged bytes, or None when the user's edit and the repair touch the same lines (a
    conflict git cannot settle). Line endings are compared as LF and the result gets *ours*' style back,
    so a CRLF working file never conflicts with an LF index blob over every line.
    """
    crlf = b"\r\n" in ours
    norm = lambda b: b.replace(b"\r\n", b"\n")  # noqa: E731 - three uses, one line
    base, ours, theirs = norm(base), norm(ours), norm(theirs)
    # Fast paths that need no merge: the user's content is the base (take the repair) or already the repair.
    if ours == base:
        merged = theirs
    elif ours == theirs:
        merged = ours
    else:
        with tempfile.TemporaryDirectory(prefix="saropa_guard_merge_") as tmp:
            paths = []
            for name, data in (("ours", ours), ("base", base), ("theirs", theirs)):
                path = Path(tmp) / name
                path.write_bytes(data)
                paths.append(str(path))
            # merge-file -p prints the merge and exits with the number of conflicts (>0), or <0 on error.
            proc = subprocess.run(["git", "merge-file", "-p", *paths], capture_output=True, check=False,
                                  stdin=subprocess.DEVNULL)
        if proc.returncode != 0:
            return None
        merged = proc.stdout
    return merged.replace(b"\n", b"\r\n") if crlf else merged


def _publish(path: Path) -> str | None:
    """Put one repaired file into the index as ONLY the repair, and into the working tree when the repair was made in an export.

    Fix: ``git add <file>`` staged the user's unrelated unstaged edits along with the repair. Here the
    repair (before -> after) is merged into the INDEX blob and written back with ``update-index
    --cacheinfo``, so whatever the user has changed in the working copy stays unstaged. For --staged
    the repair was made in the export, so the working copy gets the same hunk by a three-way merge
    (its own edits kept). Returns a plain-words problem when the repair could not be staged, else None.
    """
    name = rel(path)
    after = path.read_bytes()
    saved = _before_root() / name
    before = saved.read_bytes() if saved.is_file() else None
    entry = _git("ls-files", "-s", "--", name).stdout.decode("utf-8", "replace").strip()
    # Not tracked (and so not part of any commit): nothing to stage, and the working copy already has it in --all.
    if not entry:
        return None
    mode = entry.split()[0]
    index_blob = _git("cat-file", "blob", f":{name}").stdout
    merged = _merge3(before if before is not None else index_blob, index_blob, after)
    if merged is None:
        return (f"{name}: the repair overlaps changes already staged in this file, so it was NOT staged and "
                f"the commit still holds the unrepaired text. Stage or commit your other edits to {name} first, "
                f"then commit again so the repair can be made.")
    sha = _git("hash-object", "-w", "--stdin", data=merged).stdout.decode().strip()
    if _git("update-index", "--cacheinfo", f"{mode},{sha},{name}").returncode != 0:
        return f"{name}: the repair could not be written into the index, so it was NOT staged. Stage {name} by hand."
    # The export is a copy: bring the same hunk to the real working file, keeping the user's own edits.
    if TREE.resolve() != REPO.resolve():
        work = REPO / name
        current = work.read_bytes() if work.is_file() else None
        if current is None:
            # The file is staged but absent on disk (deleted in the working tree): restore nothing, say nothing.
            pass
        elif current != after:
            # Keep the pre-merge working file so --undo can restore exactly what the user had.
            keep = BACKUP_RUN / name
            keep.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(work, keep)
            fused = _merge3(before if before is not None else index_blob, current, after)
            if fused is None:
                return (f"{name}: staged the repair, but your working copy has edits on the same lines, so the "
                        f"file on disk was left as it is. Open {name} and apply the same repair by hand; until you do, "
                        f"the working copy and the commit differ there.")
            work.write_bytes(fused)
    return None


def select(staged: list[str] | None, *, hook: bool) -> list[Guard]:
    """Guards relevant to the staged paths (None means every guard); hook-only guards run in the hook only."""
    out = []
    for g in GUARDS:
        if g.hook_only and not hook:
            continue
        if staged is None or any(p.replace("\\", "/").startswith(g.triggers) or p in g.triggers for p in staged):
            out.append(g)
    return out


def _export_index() -> Path | None:
    """Export the index (what the commit will record) to a fresh temp folder; None when git cannot."""
    tmp = Path(tempfile.mkdtemp(prefix="saropa_guard_index_"))
    # --prefix needs the trailing slash; -a exports every index entry, so the guard tests see a whole repo.
    proc = _git("checkout-index", "-a", f"--prefix={tmp.as_posix()}/")
    if proc.returncode != 0:
        shutil.rmtree(tmp, ignore_errors=True)
        return None
    # A guard test lists tracked files with `git ls-files` (test_no_drive_paths). The export therefore
    # becomes a repository whose index is the staged index, so that listing is the commit's file list.
    # Only the index file is copied: ls-files reads names from it, and nothing here needs objects.
    index = _git("rev-parse", "--git-path", "index").stdout.decode("utf-8", "replace").strip()
    index_path = Path(index) if Path(index).is_absolute() else REPO / index
    # Bug fixed: a commit made from a LINKED worktree runs the hook with GIT_DIR / GIT_INDEX_FILE (and the
    # like) set, so a plain `git init <tmp>` re-initialized the worktree's own git dir and never created
    # tmp/.git; the copy below then died with FileNotFoundError (WinError 3). The init therefore runs with
    # every GIT_* variable removed, so it always builds a fresh repository inside the temp folder.
    clean_env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    init = subprocess.run(["git", "init", "-q", str(tmp)], capture_output=True, stdin=subprocess.DEVNULL,
                          check=False, env=clean_env)
    # In a linked worktree `.git` is a file and the index lives under the common dir's worktrees/<name>/;
    # rev-parse --git-path (which also honors GIT_INDEX_FILE) already gave the right place, so only the
    # destination needed the guard: no fresh .git folder means the export cannot serve as a repository.
    dest = tmp / ".git"
    if init.returncode != 0 or not index_path.is_file() or not dest.is_dir():
        _rmtree(tmp)
        return None
    shutil.copy2(index_path, dest / "index")
    return tmp


def _rmtree(path: Path) -> None:
    """Remove a temp tree; read-only files (git objects copied out) are made writable first on Windows."""
    def _force(func, target, _exc):
        """Retry the failed removal after clearing the read-only bit."""
        os.chmod(target, 0o700)
        func(target)
    shutil.rmtree(path, onerror=_force)


def run(staged: list[str] | None, *, hook: bool) -> int:
    """Run the relevant guards in parallel, publish repairs, print results; 0 when every guard passes."""
    guards = select(staged, hook=hook)
    if not guards:
        return 0
    started = time.monotonic()
    export: Path | None = None
    if staged is not None and hook:
        export = _export_index()
        if export is None:
            # Judging the working tree is the lesser harm: the guards still run, and the note says what changed.
            print("[guards] note: the staged files could not be exported, so the working folder is judged instead.")
        else:
            _bind(export)
            # Pre-repair bytes live beside the export; the undo folder only receives the user's own working files.
            os.environ["SAROPA_GUARD_BEFORE"] = str(export.parent / (export.name + "_before"))
    try:
        # Repairs write files and tests read them, so guards that can repair run one after another AFTER the
        # read-only guards; the read-only ones run together because they cannot interfere.
        plain = [g for g in guards if not g.repairs]
        healing = [g for g in guards if g.repairs]
        with ThreadPoolExecutor(max_workers=max(1, min(8, len(plain)))) as pool:
            results = list(pool.map(run_guard, plain))
        results += [run_guard(g) for g in healing]
        problems: list[str] = []
        for res in results:
            report(res)
            for path in res.repaired:
                problem = _publish(path)
                if problem:
                    problems.append(problem)
        for problem in problems:
            print(f"[guards] {problem}")
    finally:
        if export is not None:
            _rmtree(export)
            shutil.rmtree(export.parent / (export.name + "_before"), ignore_errors=True)
    failed = [r.guard.name for r in results if not r.ok]
    total = f"{time.monotonic() - started:.1f}s"
    if failed or problems:
        names = failed or ["repair not staged"]
        print(f"[guards] FAILED: {', '.join(names)} ({total})")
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
            print(f"[guards] restored {rel_repo(dest)} (re-stage it if the commit already included the repair)")
    return 0


def rel_repo(path: Path) -> str:
    """Real-repo-relative path, for messages about the user's own checkout."""
    return path.resolve().relative_to(REPO.resolve()).as_posix()


def main(argv: list[str]) -> int:
    """Entry: --staged PATH... (hook), --all (build check), --undo."""
    # Child mode: run one repair and print the files it rewrote as a JSON list of repo-relative paths.
    if argv[:1] == ["--repair"]:
        fn = {f.__name__: f for g in GUARDS for f in g.repairs}[argv[1]]
        print(json.dumps([rel(p) for p in fn()]))
        return 0
    # Child mode: print the exact-edit advice of one advisor as a JSON list of sentences.
    if argv[:1] == ["--advise"]:
        fn = {f.__name__: f for g in GUARDS for f in g.advisors}[argv[1]]
        print(json.dumps(fn()))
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
