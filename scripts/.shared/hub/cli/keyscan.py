"""``keyscan`` subcommand: two-way key scan and the explicit remove-unused action (WS23).

Commands::

    keyscan scan <project_root> [--config PATH] [--format md|csv|json]
    keyscan remove <project_root> --resource NAME KEY [KEY ...] [--config PATH] --preview
    keyscan remove <project_root> --resource NAME KEY [KEY ...] [--config PATH]

The plan names the command ``keys scan``; WS20 already ships ``keys`` for
API keys, so this module is ``keyscan`` until the WS07 dispatcher
(``hub/cli/__init__.py``, not merged yet) settles the name (recorded as a
WS23 open item). This module exposes ``main(argv)`` for it and runs
directly meanwhile: ``python scripts/.shared/hub/cli/keyscan.py scan <root>``.

Project config: ``<root>/.saropa-translate/config.json`` unless ``--config``
names another file. JSON with the YAML schema WS07 defines, because the
YAML reader is a WS07 open question (PyYAML is a new dependency)::

    {"name": "demo", "resources": [{"adapter": "arb", "source": "...", "pattern": "...",
      "locales": ["de"], "key_scan": {"dynamic_keys": ["voiceLex*"]}}]}

``scan`` and ``remove --preview`` only read. ``remove`` asks for a typed
"yes" at an interactive terminal and refuses piped input (same rule as WS22
``setup fix``). Only this repository can be written, through the C6 write
path, which is not merged yet, so today a removal here is refused and a
removal in another project prints a change set for its bug report. Nothing
is written either way.
"""
from __future__ import annotations

import argparse
import csv
import io
import json
import sys
from collections.abc import Mapping
from pathlib import Path

# Direct runs (before the WS07 dispatcher exists) need scripts/.shared on sys.path.
if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from hub.keyscan import (  # noqa: E402
    KINDS,
    MISSING,
    POSSIBLY_USED,
    TARGET_OTHER,
    TARGET_THIS_REPO,
    UNDETERMINED,
    UNUSED,
    ChangeSet,
    KeyScanError,
    KeyScanResult,
    RemovalRefused,
    apply_removal,
    preview_removal,
    scan_project,
)
from hub.keyscan.scan import load_catalog  # noqa: E402
from hub.l10n import get_localizer  # noqa: E402

# The hub repository root (this file is scripts/.shared/hub/cli/keyscan.py).
REPO = Path(__file__).resolve().parents[4]
# Project config location, relative to the project root.
CONFIG_PATH = Path(".saropa-translate") / "config.json"
FORMATS = ("md", "csv", "json")
CONFIRM_WORD = "yes"
# Exit codes: 0 done, 1 refused or failed, 2 usage error (argparse).
EXIT_OK, EXIT_FAIL = 0, 1
# Columns per kind, in output order; the CSV adds "kind" in front.
COLUMNS = {
    MISSING: ("key", "resource", "file", "line"),
    UNUSED: ("key", "resource"),
    POSSIBLY_USED: ("key", "resource", "pattern", "file", "line"),
    UNDETERMINED: ("resource", "file", "line", "expression"),
}
CSV_COLUMNS = ("kind", "key", "resource", "file", "line", "pattern", "expression")


def load_config(root: Path, path: Path | None) -> dict:
    """The project config as a dict; problems raise KeyScanError with a translated reason."""
    t = get_localizer().t
    config_path = path or (root / CONFIG_PATH)
    # Absent config: say where it was looked for, relative when inside the project.
    if not config_path.is_file():
        shown = CONFIG_PATH.as_posix() if path is None else config_path.name
        raise KeyScanError(t("keyscan.config.missing", path=shown))
    try:
        data = json.loads(config_path.read_text(encoding="utf-8-sig"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise KeyScanError(t("keyscan.config.invalid", reason=str(exc))) from exc
    # A config without a resource list cannot name any catalog.
    if not isinstance(data, Mapping) or not isinstance(data.get("resources"), list):
        raise KeyScanError(t("keyscan.config.no_resources"))
    return dict(data)


def project_label(root: Path, config: Mapping) -> str:
    """Project name for output: config ``name`` or the folder name (never an absolute path)."""
    name = config.get("name")
    return name if isinstance(name, str) and name.strip() else root.resolve().name


def render_md(result: KeyScanResult, project: str) -> str:
    """Markdown: a summary line, then one table per kind."""
    t = get_localizer().t
    d = result.as_dict()
    lines = [t("keyscan.summary", project=project, files=result.scanned_files,
               missing=len(d[MISSING]), unused=len(d[UNUSED]), possibly=len(d[POSSIBLY_USED]),
               undetermined=len(d[UNDETERMINED]))]
    for skipped in d["skipped_resources"]:
        lines.append(t("keyscan.skipped", resource=skipped["resource"], adapter=skipped["adapter"],
                       reason=t(f"keyscan.skip_reason.{skipped['reason']}")))
    for kind in KINDS:
        cols = COLUMNS[kind]
        lines += ["", f"## {t('keyscan.kind.' + kind)}", ""]
        # An empty kind gets a word, not an empty table.
        if not d[kind]:
            lines.append(t("keyscan.none"))
            continue
        lines.append("| " + " | ".join(t(f"keyscan.col.{c}") for c in cols) + " |")
        lines.append("|" + "---|" * len(cols))
        for item in d[kind]:
            # Pipes inside a cell would split the row.
            cells = [str(item[c]).replace("|", "\\|") for c in cols]
            lines.append("| " + " | ".join(cells) + " |")
    return "\n".join(lines) + "\n"


def render_csv(result: KeyScanResult) -> str:
    """CSV: one row per item, the kind in the first column."""
    buf = io.StringIO()
    writer = csv.DictWriter(buf, fieldnames=CSV_COLUMNS, lineterminator="\n")
    writer.writeheader()
    d = result.as_dict()
    for kind in KINDS:
        for item in d[kind]:
            writer.writerow({"kind": kind, **{c: item.get(c, "") for c in CSV_COLUMNS if c != "kind"}})
    return buf.getvalue()


def render(result: KeyScanResult, project: str, fmt: str) -> str:
    """The scan in the requested format."""
    if fmt == "json":
        return json.dumps(result.as_c5_fragment(), indent=2, ensure_ascii=False) + "\n"
    if fmt == "csv":
        return render_csv(result)
    return render_md(result, project)


def _resource_cfg(config: Mapping, root: Path, name: str) -> Mapping:
    """The resource whose report name is *name*."""
    names = []
    for cfg in config["resources"]:
        # Unscannable entries are skipped by the scan too.
        if not isinstance(cfg, Mapping):
            continue
        resource = load_catalog(root, cfg).resource
        if resource == name:
            return cfg
        names.append(resource)
    t = get_localizer().t
    raise KeyScanError(t("keyscan.config.no_resource", resource=name, names=", ".join(names)))


def target_of(root: Path) -> str:
    """This repository, or another project (no migration registry exists yet, WS07)."""
    # Only the hub itself may be written from here until a project's migration
    # is approved and recorded; no registry records approvals yet.
    return TARGET_THIS_REPO if root.resolve() == REPO else TARGET_OTHER


def _refusal(exc: RemovalRefused) -> str:
    """Translated refusal message."""
    return get_localizer().t(f"keyscan.remove.refused.{exc.reason}", keys=", ".join(exc.keys))


def _confirmed(stdin, out) -> bool:
    """True only after a typed "yes" at an interactive terminal."""
    t = get_localizer().t
    out.write(t("keyscan.remove.confirm"))
    out.flush()
    return stdin.readline().strip().lower() == CONFIRM_WORD


def cmd_remove(args, out, stdin) -> int:
    """Preview, then (confirmed) carry out the removal or print its change set."""
    t = get_localizer().t
    root = args.project_root
    config = load_config(root, args.config)
    result = scan_project(root, config["resources"])
    cfg = _resource_cfg(config, root, args.resource)
    preview = preview_removal(root, cfg, args.keys, result)
    out.write(t("keyscan.remove.preview_title", count=len(preview.keys), resource=preview.resource) + "\n")
    # Nothing to change still shows the preview header, so the run has a visible outcome.
    if not preview.changes:
        out.write(t("keyscan.remove.no_changes") + "\n")
    for change in preview.changes:
        out.write(change.diff())
    for path in preview.missing_files:
        out.write(t("keyscan.remove.missing_file", path=path) + "\n")
    for path in preview.manual_edits:
        out.write(t("keyscan.remove.manual", path=path) + "\n")
    # The preview only reads; it ends here.
    if args.preview:
        return EXIT_OK
    # Piped input is a script or agent, which cannot confirm a removal.
    if not stdin.isatty():
        out.write(t("keyscan.remove.not_interactive") + "\n")
        return EXIT_FAIL
    if not _confirmed(stdin, out):
        out.write(t("keyscan.remove.canceled") + "\n")
        return EXIT_FAIL
    # No C6 writer exists yet (WS09); passing None makes this repository's removal refuse.
    outcome = apply_removal(preview, project=project_label(root, config), target=target_of(root),
                            confirmed_by="cli", writer=None)
    if isinstance(outcome, ChangeSet):
        out.write(t("keyscan.remove.changeset") + "\n\n")
        out.write(outcome.as_markdown(t))
        return EXIT_OK
    out.write(t("keyscan.remove.done", count=outcome.writes) + "\n")
    return EXIT_OK


def _parser() -> argparse.ArgumentParser:
    """Arguments for ``keyscan``."""
    p = argparse.ArgumentParser(prog="keyscan")
    sub = p.add_subparsers(dest="command", required=True)
    s = sub.add_parser("scan")
    s.add_argument("project_root", type=Path)
    s.add_argument("--config", type=Path, default=None)
    s.add_argument("--format", choices=FORMATS, default="md")
    r = sub.add_parser("remove")
    r.add_argument("project_root", type=Path)
    r.add_argument("keys", nargs="+")
    r.add_argument("--resource", required=True)
    r.add_argument("--config", type=Path, default=None)
    r.add_argument("--preview", action="store_true")
    return p


def main(argv: list[str] | None = None, out=None, stdin=None) -> int:
    """Entry point; *out* and *stdin* default to the process streams (tests pass their own)."""
    out = out or sys.stdout
    stdin = stdin or sys.stdin
    args = _parser().parse_args(argv)
    t = get_localizer().t
    try:
        if args.command == "scan":
            config = load_config(args.project_root, args.config)
            result = scan_project(args.project_root, config["resources"])
            out.write(render(result, project_label(args.project_root, config), args.format))
            return EXIT_OK
        return cmd_remove(args, out, stdin)
    except RemovalRefused as exc:
        out.write(_refusal(exc) + "\n")
        return EXIT_FAIL
    except KeyScanError as exc:
        out.write(t("keyscan.error", reason=str(exc)) + "\n")
        return EXIT_FAIL


if __name__ == "__main__":
    sys.exit(main())
