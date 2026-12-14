#!/usr/bin/env python3
"""Show per-locale translation coverage (terminal table + README block).

Reads ``extension/src/i18n/locale_coverage.json`` (written by generate_locales.py
from the same LocaleStats the audit/translate run measures), so the numbers here
cannot drift from the language-picker badges.

  python coverage_report.py            -> print the table (safe to run mid-translation)
  python coverage_report.py --readme   -> also rewrite the marked block in README.md

generate_locales.py calls update_readme() at the end of every coverage write, so the
README stays current without a manual step. Stdlib only; no MT engine, no network.

  python coverage_report.py --project <folder or name> [--json]
  python coverage_report.py --project <folder or name> --readme [--preview] [--json]

``--project`` counts a hub project's own files (the hub audit's counting
rules). With ``--json`` and no ``--readme`` it prints ``coverage.v1``:
``{schema, project, overall_pct, locales: [{locale, name, total, translated,
missing, pct}]}``. With ``--readme`` it prints ``coverage-readme.v1``
(docs/contracts/coverage-readme.v1.md). Writing the README needs the
project's approval; ``--preview`` writes nothing.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
# saropa_translate: target and cache locations come from target_paths.py.
# The saropa_lints original derived them from this file's location, which
# pointed at the lints extension folder; see docs/PROVENANCE.md.
sys.path.insert(0, str(Path(__file__).resolve().parent))
import target_paths  # noqa: E402
import sys as _sys  # noqa: E402 - the shared folder must be importable before safe_read
from pathlib import Path as _Path  # noqa: E402
if str(_Path(__file__).resolve().parent.parent) not in _sys.path:
    _sys.path.insert(0, str(_Path(__file__).resolve().parent.parent))
import safe_read  # noqa: E402 - scripts/.shared: reads that fail naming the file and purpose
EXT = target_paths.target_root()
REPO = EXT.parent
COVERAGE_PATH = EXT / "src" / "i18n" / "locale_coverage.json"
README_PATH = REPO / "README.md"

# Markers delimit the generated block; everything between them is overwritten.
START = "<!-- i18n-coverage:start -->"
END = "<!-- i18n-coverage:end -->"
BAR_WIDTH = 10


def bar(pct: int) -> str:
    """Fixed-width text bar. Text (not an image) so it renders on GitHub, the
    Marketplace, and the terminal alike."""
    filled = max(0, min(BAR_WIDTH, round(BAR_WIDTH * pct / 100)))
    return "█" * filled + "░" * (BAR_WIDTH - filled)


def load(path: Path = COVERAGE_PATH) -> dict:
    """Coverage JSON, or a clear error: an empty/missing file must not render as a
    table of zero locales that reads like 'nothing to translate'."""
    if not path.is_file():
        raise FileNotFoundError(f"{path} not found; run generate_locales.py first")
    data = safe_read.read_json(path, "coverage_report.load", encoding="utf-8")
    if not data.get("locales"):
        raise ValueError(f"{path} has no locales")
    return data


def overall_pct(locales: dict[str, dict]) -> int:
    """Mean coveragePct over translation targets (English is the source, excluded)."""
    vals = [v["coveragePct"] for k, v in locales.items() if k != "en"]
    return round(sum(vals) / len(vals)) if vals else 100


def render_markdown(data: dict) -> str:
    """README block: overall line + one row per locale, lowest coverage first."""
    locales = data["locales"]
    rows = sorted(
        ((k, v) for k, v in locales.items() if k != "en"),
        key=lambda kv: (kv[1]["coveragePct"], kv[0]),
    )
    date = str(data.get("generated", ""))[:10]
    lines = [
        f"**Overall: {overall_pct(locales)}% translated** across {len(rows)} languages "
        f"(English is the source). Updated {date}.",
        "",
        "| Locale | Coverage | Untranslated |",
        "|--------|----------|-------------:|",
    ]
    for code, v in rows:
        lines.append(f"| `{code}` | {bar(v['coveragePct'])} {v['coveragePct']}% | {v['missing']} |")
    return "\n".join(lines)


def render_text(data: dict) -> str:
    """Terminal table, lowest coverage first."""
    locales = data["locales"]
    out = [f"{'locale':8}{'coverage':>10}  {'':{BAR_WIDTH}}  missing"]
    for code, v in sorted(((k, v) for k, v in locales.items() if k != "en"),
                          key=lambda kv: (kv[1]["coveragePct"], kv[0])):
        out.append(f"{code:8}{v['coveragePct']:>9}%  {bar(v['coveragePct'])}  {v['missing']}")
    out.append(f"OVERALL {overall_pct(locales)}%  (generated {data.get('generated', '?')})")
    return "\n".join(out)


def update_readme(data: dict, readme: Path = README_PATH) -> bool:
    """Replace the marked block in *readme*. Returns False (and changes nothing)
    when the markers are absent, so a README without the block is never mangled."""
    if not readme.is_file():
        return False
    text = safe_read.read_text(readme, "coverage_report.update_readme", encoding="utf-8")
    pattern = re.compile(re.escape(START) + r".*?" + re.escape(END), re.DOTALL)
    if not pattern.search(text):
        return False
    block = f"{START}\n{render_markdown(data)}\n{END}"
    new = pattern.sub(lambda _m: block, text)
    if new != text:
        readme.write_text(new, encoding="utf-8", newline="")
    return True


def project_rows(project, hub: Path | None = None) -> list[dict]:
    """Per-language counts of a hub project, lowest share first.

    The counts are the hub audit's (one definition of "missing" and "English
    left in place"), so this table cannot disagree with the audit. *hub* is
    the tool's data folder the command was given (``--settings-dir``); None
    means the default one.
    """
    import project_mode  # lazy: the old target mode must not need the hub
    from hub import audit
    from hub.prompts import languages
    from hub.report.numbers import floor_share

    try:
        # Fix (review): the audit was called without the data folder, so it read the acceptances ("It's Fine") of a
        # read-only project from the default folder, not the one this command was given, and counted other texts.
        block = audit.audit_project(project.root, project.config, hub=hub)
    except (audit.AuditError, OSError) as exc:
        raise project_mode.ProjectError(str(exc)) from exc
    rows = []
    for row in block["locales"]:
        try:
            name = languages.name(row["locale"], override=project.config.language_name(row["locale"]))
        except languages.UnknownLanguage:
            # A table can still show the tag; only a model prompt must have a name.
            name = row["locale"]
        rows.append({"locale": row["locale"], "name": name, "total": row["total"], "translated": row["present"],
                     "missing": row["total"] - row["present"], "pct": floor_share(row["present"], row["total"])})
    # No texts at all (pct None) sorts first, like 0.
    return sorted(rows, key=lambda r: (float(r["pct"] or 0), r["name"]))


def overall_share(rows: list[dict]) -> str | None:
    """Translated texts of all texts over every language, floored; None when there are none."""
    from hub.report.numbers import floor_share

    return floor_share(sum(r["translated"] for r in rows), sum(r["total"] for r in rows))


def project_table(rows: list[dict]) -> str:
    """The README table. No date, so an unchanged project gives an unchanged block."""
    lines = ["| Language | Complete |", "|---|---|"]
    for r in rows:
        # A "|" in a project's own language name would add a column.
        name = r["name"].replace("|", "\\|")
        share = f"{r['pct']}%" if r["pct"] is not None else "-"
        lines.append(f"| {name} | {share} |")
    return "\n".join(lines)


def find_readme(root: Path) -> Path | None:
    """The README.md in the project folder, in any letter case."""
    return next((p for p in sorted(root.iterdir()) if p.is_file() and p.name.lower() == "readme.md"), None)


def plan_block(text: str, table: str) -> tuple[str | None, str]:
    """(table block now or None, whole new text) for a README holding *text*.

    Keeps the file's line endings. Without markers the block is appended.
    One marker without its partner is refused (ValueError): appending then
    would leave two start markers and a later update would eat real text.
    """
    newline = "\r\n" if "\r\n" in text else "\n"
    block = newline.join([START, *table.split("\n"), END])
    match = re.search(re.escape(START) + r"(.*?)" + re.escape(END), text, re.DOTALL)
    if match:
        before = match.group(1).replace("\r\n", "\n").strip("\n")
        return before, text[:match.start()] + block + text[match.end():]
    if START in text or END in text:
        raise ValueError(f"README has only one of the markers {START} and {END}")
    head = text.rstrip("\r\n")
    return None, (head + newline * 2 if head else "") + block + newline


def readme_result(project, *, preview: bool, backup_root: Path | None = None, hub: Path | None = None) -> dict:
    """The ``coverage-readme.v1`` document; writes the README unless *preview* or refused.

    A write keeps a whole-file backup first (plan 6b and 9.8): ``backup_run`` names the run that
    ``restore <project> --run ID --apply`` undoes. No backup means no write. *backup_root* is the
    ``%LOCALAPPDATA%`` default when None (tests pass a temporary folder). *hub* is the tool's data
    folder the table is counted with (``project_rows``).
    """
    from hub.l10n import t
    from hub.write import file_undo
    from hub.write.atomic import atomic_write_bytes
    from hub.write.backup import BackupError, default_root

    doc = {"schema": "coverage-readme.v1", "project": project.name, "file": None, "changed": False,
           "before": None, "after": None, "written": False, "refused": [], "backup_run": None}

    def refuse(key: str) -> dict:
        """Add one refusal and return the document."""
        doc["refused"].append({"reason_key": key, "reason": t(key)})
        return doc

    readme = find_readme(project.root)
    if readme is None:
        return refuse("coverage.refused.no_readme")
    # Bytes, so line endings and a byte-order mark survive; not UTF-8 raises and nothing is written.
    text = safe_read.read_bytes(readme, "coverage_report.readme_result").decode("utf-8")
    table = project_table(project_rows(project, hub))
    before, new = plan_block(text, table)
    doc.update(file=readme.name, before=before, after=table, changed=new != text)
    # Nothing to write needs no permission.
    if preview or not doc["changed"]:
        return doc
    if target_paths.is_protected(readme):
        return refuse("coverage.refused.protected")
    # D30: only a project whose writes the owner approved; an unregistered folder never is.
    if project.entry is None or not project.entry.migration_approved:
        return refuse("coverage.refused.not_approved")
    # Fix (plan 6b): the README was rewritten without a backup, so the write could not be taken back and the
    # screen had to ask first. The old file is copied first, under the registered name restore resolves.
    try:
        run = file_undo.start(backup_root if backup_root is not None else default_root(), project.entry.name,
                              Path(project.root), [readme.name], "readme")
    except BackupError:
        return refuse("coverage.refused.no_backup")
    atomic_write_bytes(readme, new.encode("utf-8"))
    doc["written"] = True
    try:
        # Without the record Undo cannot tell a later edit from this write, so no Undo is offered then.
        file_undo.finish(run)
        doc["backup_run"] = run.run_id
    except BackupError:
        doc["backup_run"] = None
    return doc


def run_project(args) -> int:
    """``--project``: show the table, or preview or write the README block."""
    import project_mode  # lazy, as above

    # The same data folder open_project read the registry from, so the counts use that folder's acceptances too.
    hub = project_mode.data_folder(args.settings_dir)
    try:
        project = project_mode.open_project(args.project, args.settings_dir)
        if args.readme:
            doc = readme_result(project, preview=args.preview,
                                backup_root=Path(args.backup_root) if args.backup_root else None, hub=hub)
        else:
            rows = project_rows(project, hub)
            doc = {"schema": "coverage.v1", "project": project.name, "overall_pct": overall_share(rows),
                   "locales": rows}
    except (project_mode.ProjectError, OSError, ValueError) as exc:
        return project_mode.fail(f"coverage_report: {exc}")
    if args.json:
        project_mode.print_json(doc)
    elif not args.readme:
        project_mode.say(project_table(doc["locales"]))
    else:
        for item in doc["refused"]:
            project_mode.say(item["reason"])
        if doc["after"] is not None:
            project_mode.say(doc["after"])
        project_mode.say("README updated" if doc["written"] else "nothing written")
    # A refusal is a failure with a document; everything else ran.
    return project_mode.FAILED if doc.get("refused") else project_mode.OK


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--readme", action="store_true", help="rewrite the README block")
    ap.add_argument("--project", help="report on a project: its folder or registered name")
    ap.add_argument("--settings-dir", help="the tool's data folder (for --project)")
    ap.add_argument("--preview", action="store_true", help="with --readme --project: write nothing")
    ap.add_argument("--json", action="store_true", help="print the result as JSON (with --project)")
    # Where the README's backup goes (with --readme --project); the default is under LOCALAPPDATA.
    ap.add_argument("--backup-root", help="folder for the README backup (default under LOCALAPPDATA)")
    args = ap.parse_args(argv)
    # --preview without --project would be ignored, and the old --readme would write.
    if args.preview and not (args.project and args.readme):
        ap.error("--preview needs --project and --readme")
    if args.project:
        return run_project(args)
    if args.json:
        ap.error("--json needs --project")
    # Refuse an unset or protected target; paths are derived from it here
    # rather than from the import-time defaults.
    ext = target_paths.require_target("coverage_report")
    data = load(ext / "src" / "i18n" / "locale_coverage.json")
    print(render_text(data))
    if args.readme:
        readme = target_paths.require_writable(ext.parent / "README.md", "coverage_report --readme")
        print("README block updated" if update_readme(data, readme) else
              f"README markers {START} / {END} not found; nothing changed")
    return 0


if __name__ == "__main__":
    sys.exit(main())
