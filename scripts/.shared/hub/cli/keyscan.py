"""``keyscan`` subcommand: two-way key scan and the explicit remove-unused action (WS23).

Run through ``scripts/translate.py``::

    translate.py keyscan scan <project> [--format md|csv|json]
    translate.py keyscan remove <project> --resource NAME KEY [KEY ...] --preview
    translate.py keyscan remove <project> --resource NAME KEY [KEY ...]

``<project>`` is a registered project name or a folder holding
``.saropa-translate/`` (WS07 ``resolve_project``); the config comes from
``hub.project_config``. Each resource may carry a ``key_scan`` section
(see ``hub.keyscan._scanner``).

The plan names the command ``keys scan``; ``keys`` is already the WS20 API
key command, so this one is ``keyscan`` (recorded as a WS23 open item).

``scan`` and ``remove --preview`` only read. ``remove`` asks for a typed
"yes" at an interactive terminal and refuses piped input (same rule as WS22
``setup fix``). Where a confirmed removal goes:

* this repository, or a registered project with ``migration_approved``:
  the C6 write path. WS09 has not merged it, so the removal is refused for
  now and nothing is written;
* any other project: the change set for its bug report is printed and
  nothing is written.
"""
from __future__ import annotations

import csv
import io
import json
import sys
from collections.abc import Mapping
from pathlib import Path

from hub import project_config
from hub.keyscan import (
    KINDS,
    MISSING,
    POSSIBLY_USED,
    TARGET_APPROVED,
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
    resource_cfgs,
    scan_config,
)
from hub.l10n import t
from hub.settings import registry

from . import _common

NAME = "keyscan"
HELP = "keyscan.help"
# The hub repository root (this file is scripts/.shared/hub/cli/keyscan.py).
REPO = Path(__file__).resolve().parents[4]
FORMATS = ("md", "csv", "json")
CONFIRM_WORD = "yes"
# Columns per kind, in output order; the CSV adds "kind" in front.
COLUMNS = {
    MISSING: ("key", "resource", "file", "line"),
    UNUSED: ("key", "resource"),
    POSSIBLY_USED: ("key", "resource", "pattern", "file", "line"),
    UNDETERMINED: ("resource", "file", "line", "expression"),
}
CSV_COLUMNS = ("kind", "key", "resource", "file", "line", "pattern", "expression")


def _help(key: str) -> str:
    """Catalog text for argparse ``help=``, with ``%`` doubled (argparse %-expands help)."""
    return t(key).replace("%", "%%")


def configure(parser) -> None:
    """``scan`` and ``remove`` with their options."""
    sub = parser.add_subparsers(dest="keyscan_command", required=True, metavar="ACTION")
    s = sub.add_parser("scan", help=_help("keyscan.scan.help"))
    s.add_argument("project", help=_help("keyscan.opt.project"))
    s.add_argument("--format", choices=FORMATS, default="md", help=_help("keyscan.opt.format"))
    r = sub.add_parser("remove", help=_help("keyscan.remove.help"))
    r.add_argument("project", help=_help("keyscan.opt.project"))
    r.add_argument("keys", nargs="+", help=_help("keyscan.opt.keys"))
    r.add_argument("--resource", required=True, help=_help("keyscan.opt.resource"))
    r.add_argument("--preview", action="store_true", help=_help("keyscan.opt.preview"))


# ----- output -------------------------------------------------------------


def render_md(result: KeyScanResult, project: str) -> str:
    """Markdown: a summary line, skipped resources, then one table per kind."""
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


# ----- removal ------------------------------------------------------------


def target_of(target: _common.Target, hub_root: Path) -> str:
    """Where a removal may go: this repository, an approved migration, or neither."""
    # The hub itself is written through C6 like any approved project.
    if Path(target.root).resolve() == REPO:
        return TARGET_THIS_REPO
    entry = registry.find(registry.load(hub_root), target.name) if target.registered else None
    # Only the owner's recorded approval (D30) lets the hub write another project.
    if entry is not None and entry.migration_approved:
        return TARGET_APPROVED
    return TARGET_OTHER


def _resource(cfgs: list[Mapping], name: str) -> Mapping:
    """The resource config called *name*."""
    for cfg in cfgs:
        # Resource names are unique (WS07 schema), so the first match is the only one.
        if cfg["name"] == name:
            return cfg
    raise KeyScanError(t("keyscan.config.no_resource", resource=name, names=", ".join(c["name"] for c in cfgs)))


def _confirmed() -> bool:
    """True only after a typed "yes"."""
    sys.stdout.write(t("keyscan.remove.confirm"))
    sys.stdout.flush()
    return sys.stdin.readline().strip().lower() == CONFIRM_WORD


def _remove(args, target: _common.Target, config, hub_root: Path) -> int:
    """Preview, then (confirmed) carry out the removal or print its change set."""
    result = scan_config(target.root, config)
    cfg = _resource(resource_cfgs(config), args.resource)
    preview = preview_removal(target.root, cfg, args.keys, result)
    print(t("keyscan.remove.preview_title", count=len(preview.keys), resource=preview.resource))
    # Nothing to change still prints a line, so the run has a visible outcome.
    if not preview.changes:
        print(t("keyscan.remove.no_changes"))
    for change in preview.changes:
        sys.stdout.write(change.diff())
    for path in preview.missing_files:
        print(t("keyscan.remove.missing_file", path=path))
    for path in preview.manual_edits:
        print(t("keyscan.remove.manual", path=path))
    # The preview only reads; it ends here.
    if args.preview:
        return _common.OK
    # Piped input is a script or agent, which cannot confirm a removal.
    if not sys.stdin.isatty():
        _common.err(t("keyscan.remove.not_interactive"))
        return _common.FAILED
    # Anything but "yes" cancels.
    if not _confirmed():
        print(t("keyscan.remove.canceled"))
        return _common.FAILED
    # No C6 writer exists yet (WS09); None makes a write-path removal refuse.
    outcome = apply_removal(preview, project=target.name, target=target_of(target, hub_root),
                            confirmed_by="cli", writer=None)
    # Not approved: the change set is the whole outcome.
    if isinstance(outcome, ChangeSet):
        print(t("keyscan.remove.changeset"))
        print()
        sys.stdout.write(outcome.as_markdown(t))
        return _common.OK
    print(t("keyscan.remove.done", count=outcome.writes))
    return _common.OK


def run(args) -> int:
    """Scan or remove; 0 done, 1 refused or unreadable, 2 unknown project."""
    hub_root = _common.hub_root(args)
    try:
        target = _common.resolve_project(args.project, hub_root)
    except (LookupError, registry.RegistryError) as exc:
        _common.err(str(exc))
        return _common.USAGE
    try:
        config = project_config.load(target.root, target.name)
    except project_config.ConfigError as exc:
        _common.err(t("keyscan.config.invalid", reason="; ".join(exc.problems)))
        return _common.FAILED
    try:
        # scan: read-only report in the chosen format.
        if args.keyscan_command == "scan":
            sys.stdout.write(render(scan_config(target.root, config), config.name, args.format))
            return _common.OK
        return _remove(args, target, config, hub_root)
    except RemovalRefused as exc:
        _common.err(t(f"keyscan.remove.refused.{exc.reason}", keys=", ".join(exc.keys)))
        return _common.FAILED
    except KeyScanError as exc:
        _common.err(t("keyscan.error", reason=str(exc)))
        return _common.FAILED
