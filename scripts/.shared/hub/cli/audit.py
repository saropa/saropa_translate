"""``audit <project>``: read-only catalog audit to a C5 file (WS07 task 4).

Reads the project's config and catalogs, runs every validator and writes
``audit.v1`` JSON (C5). Default output: ``<hub root>/audits/audit-<time>.json``;
``--out`` names a file; ``--stdout`` prints the JSON and writes nothing.
``--doctor`` adds the WS06 configuration findings. Needs no daemon, model
or Ollama; never writes into the project.
"""
from __future__ import annotations

from pathlib import Path

from hub import audit as _audit
from hub import configcheck, project_config
from hub.l10n import t
from hub.settings import paths, registry

from . import _common

NAME = "audit"
HELP = "audit.help"


def configure(parser) -> None:
    """``project`` plus output options."""
    parser.add_argument("project", help=t("audit.opt.project"))
    parser.add_argument("--out", metavar="FILE", help=t("audit.opt.out"))
    parser.add_argument("--stdout", action="store_true", help=t("audit.opt.stdout"))
    parser.add_argument("--doctor", action="store_true", help=t("audit.opt.doctor"))


def project_block(target: _common.Target, *, locales=None, doctor: bool = False) -> dict:
    """The C5 block of one project; raises ConfigError or AuditError."""
    config = project_config.load(target.root, target.name)
    block = _audit.audit_project(target.root, config, locales=locales)
    # Doctor findings join the audit under config_findings (WS06 plan).
    if doctor:
        block["config_findings"] += doctor_findings(target.root, config.name)
    return block


def doctor_findings(root: Path, name: str) -> list[dict]:
    """WS06 findings in the C5 ``config_findings`` shape (project implied by the parent)."""
    return [{"rule_id": f.rule_id, "severity": f.severity, "evidence": f.evidence, "detail": f.detail,
             "audit_ref": f.audit_ref} for f in configcheck.run(root, name)]


def emit(doc: dict, args, root: Path) -> Path | None:
    """Print or write *doc* as the options say; returns the file written, if any."""
    # --stdout: show, write nothing (useful in pipes and for a dry look).
    if getattr(args, "stdout", False):
        _common.print_json(doc)
        return None
    out = Path(args.out) if args.out else paths.audits_folder(root) / _audit.audit_file_name(doc["generated_at"])
    _audit.c5.write(out, doc)
    return out


def summarize(doc: dict) -> None:
    """One line per project and locale: counts and finding totals."""
    for project in doc["projects"]:
        hard = sum(1 for f in project["findings"] if f["severity"] == "hard")
        soft = len(project["findings"]) - hard
        print(t("audit.summary.project", name=project["name"], hard=hard, soft=soft,
                config=len(project["config_findings"])))
        for row in project["locales"]:
            print(t("audit.summary.locale", locale=row["locale"], total=row["total"], present=row["present"],
                    missing=row["missing"], findings=sum(row["findings_by_check"].values())))


def run(args) -> int:
    """Audit one project; 0 when written, 1 on unreadable files or config, 2 for an unknown project."""
    root = _common.hub_root(args)
    try:
        target = _common.resolve_project(args.project, root)
    except (LookupError, registry.RegistryError) as exc:
        _common.err(str(exc))
        return _common.USAGE
    try:
        block = project_block(target, doctor=args.doctor)
    except project_config.ConfigError as exc:
        _common.err(t("audit.error.config", project=target.name, detail="; ".join(exc.problems)))
        return _common.FAILED
    except (_audit.AuditError, FileNotFoundError) as exc:
        # Unreadable state stops the audit loudly (hub plan 11.1, invariant 3).
        _common.err(t("audit.error.unreadable", project=target.name, detail=str(exc)))
        return _common.FAILED
    doc = _audit.build([block])
    written = emit(doc, args, root)
    # With --stdout the JSON is the whole output, so no summary is mixed in.
    if written is not None:
        summarize(doc)
        print(t("audit.written", file=str(written)))
    return _common.OK
