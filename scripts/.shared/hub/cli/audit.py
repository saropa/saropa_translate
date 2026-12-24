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
from hub import configcheck, envelope, progress, project_config
from hub.engines.gate import _target_paths
from hub.l10n import t
from hub.settings import paths, registry

from . import _common

NAME = "audit"
HELP = "audit.help"
# --fail-on values: "new" fails on hard findings not in the project's
# baseline (WS09 hub.write.baseline, shrink-only legacy damage).
FAIL_ON = ("new",)


def configure(parser) -> None:
    """``project`` plus output options."""
    parser.add_argument("project", help=t("audit.opt.project"))
    parser.add_argument("--out", metavar="FILE", help=t("audit.opt.out"))
    parser.add_argument("--stdout", action="store_true", help=t("audit.opt.stdout"))
    parser.add_argument("--doctor", action="store_true", help=t("audit.opt.doctor"))
    parser.add_argument("--fail-on", choices=FAIL_ON, default=None, help=t("audit.opt.fail_on"))


def project_block(target: _common.Target, *, locales=None, doctor: bool = False, hub=None) -> dict:
    """The C5 block of one project; raises ConfigError or AuditError."""
    config = project_config.load(target.root, target.name, fallback=target.hub_config)
    # *hub* is where a read-only project's accepted findings are kept.
    block = _audit.audit_project(target.root, config, locales=locales, hub=hub)
    # C17 joins C5 under key_scan (WS23 plan): the key scan page, and its
    # "remove unused" action on the live dashboard, read it from the audit.
    scan = key_scan_block(target.root, config)
    if scan is not None:
        block["key_scan"] = scan
    # Doctor findings join the audit under config_findings (WS06 plan).
    if doctor:
        # Fix: one raising rule used to end the whole audit; it is collected, and the rest still report.
        crashed: list[tuple[str, str]] = []
        block["config_findings"] += doctor_findings(target.root, config.name, failures=crashed)
        # Which rules actually ran, so the QA engine can tell a rule that ran
        # clean from one that was skipped or never run (no evidence is never
        # a pass). Only written with --doctor: without it no WS06 rule ran.
        # A rule that crashed (in its run or its predicate) never ran: it is left out so the QA
        # engine cannot close a report on it.
        block["config_checks"] = configcheck.checked_rules(target.root, failures=crashed)
        crashed_ids = {rule_id for rule_id, _error in crashed}
        block["config_checks"] = [r for r in block["config_checks"] if r not in crashed_ids]
    return block


def key_scan_block(root: Path, config) -> dict | None:
    """The C17 block for the project, or None when the scan cannot run.

    A scan that cannot read a file raises ``KeyScanError`` rather than return
    a partial result (WS23); the audit then has no ``key_scan`` and the page
    lists the project as not scanned, which ``translate.py keyscan scan``
    explains. The audit itself never fails because of the key scan.
    """
    from hub import keyscan  # noqa: PLC0415 - the scanners load only for an audit
    try:
        return keyscan.scan_config(root, config).as_dict()
    except keyscan.KeyScanError:
        return None


def doctor_findings(root: Path, name: str, failures: list[tuple[str, str]] | None = None) -> list[dict]:
    """WS06 findings in the C5 ``config_findings`` shape (project implied by the parent).

    *failures*, when given, collects ``(rule_id, error)`` for each rule that raised and the other
    rules still report (configcheck.run). Without it a raising rule raises, as before.
    """
    return [{"rule_id": f.rule_id, "severity": f.severity, "evidence": f.evidence, "detail": f.detail,
             "audit_ref": f.audit_ref} for f in configcheck.run(root, name, failures=failures)]


def new_hard_findings(root: Path, block: dict) -> list[dict]:
    """Hard findings of *block* that the project's baseline does not cover (WS09 baseline entries)."""
    from hub.memory._common import value_hash  # noqa: PLC0415 - only for --fail-on
    from hub.write import baseline  # noqa: PLC0415

    accepted = baseline.load(baseline.baseline_path(root))
    # Same entry shape as baseline.Item.entry: resource, key, locale, check id, value hash.
    return [f for f in block["findings"] if f["severity"] == "hard"
            and (f["resource"], f["key"], f["locale"], f["check_id"], value_hash(f["value"])) not in accepted]


def emit(doc: dict, args, root: Path) -> Path | None:
    """Print or write *doc* as the options say; returns the file written, if any."""
    # --stdout: show, write nothing (useful in pipes and for a dry look).
    if getattr(args, "stdout", False):
        # Under --json the document is the envelope's data (stdout carries the envelope alone), not a second print.
        if envelope.active():
            envelope.add_data(audit=doc)
        else:
            _common.print_json(doc)
        return None
    out = Path(args.out) if args.out else paths.audits_folder(root) / _audit.audit_file_name(doc["generated_at"])
    # --out inside a protected project goes to the tool's reports folder instead.
    out = _target_paths().redirect_output(out)
    _audit.c5.write(out, doc)
    # Under --json the caller learns where the audit file is (an absolute path) without parsing the summary text.
    envelope.add_data(file=str(Path(out).resolve()), projects=[p["name"] for p in doc.get("projects", [])])
    return out


def record_progress(root: Path, project_root: Path, block: dict, doc: dict) -> None:
    """Keep one progress history point for a written audit; a failure is said, never raised."""
    try:
        progress.record(root, project_root, block, time=doc["generated_at"], source=progress.AUDIT,
                        validator_version=doc["validator_version"])
    except Exception as exc:  # noqa: BLE001 - the audit is done; history must not fail it
        _common.err(t("cli.progress.not_recorded", project=block["name"], detail=f"{type(exc).__name__}: {exc}"))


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
            # Said on its own line, and only when the audit counted any.
            if row.get("english_fallback"):
                print(t("audit.summary.fallback", locale=row["locale"], count=row["english_fallback"]))


def run(args) -> int:
    """Audit one project; 0 when written, 1 on unreadable files or config, 2 for an unknown project."""
    root = _common.hub_root(args)
    try:
        target = _common.resolve_project(args.project, root)
    except (LookupError, registry.RegistryError) as exc:
        _common.err(str(exc))
        return _common.USAGE
    # One indeterminate line: audit_project reads every language in one call and reports no steps.
    _common.progress(t("audit.progress.read"), step="read_locale")
    try:
        block = project_block(target, doctor=args.doctor, hub=root)
    except project_config.ConfigError as exc:
        _common.err(t("audit.error.config", project=target.name, detail="; ".join(exc.problems)))
        return _common.FAILED
    except (_audit.AuditError, FileNotFoundError) as exc:
        # Unreadable state stops the audit loudly (hub plan 11.1, invariant 3).
        _common.err(t("audit.error.unreadable", project=target.name, detail=str(exc)))
        return _common.FAILED
    fresh = None
    if args.fail_on == "new":
        from hub.write.baseline import BaselineError  # noqa: PLC0415

        try:
            fresh = new_hard_findings(target.root, block)
        except BaselineError as exc:
            # An unreadable baseline must not pass as empty (invariant 3).
            _common.err(t("audit.error.unreadable", project=target.name, detail=str(exc)))
            return _common.FAILED
    doc = _audit.build([block])
    written = emit(doc, args, root)
    # With --stdout the JSON is the whole output, so no summary is mixed in.
    if written is not None:
        summarize(doc)
        print(t("audit.written", file=str(written)))
        # Only a written audit is recorded: --stdout promises to write nothing.
        record_progress(root, target.root, block, doc)
    if fresh is not None:
        # The gate's verdict goes to stderr so --stdout JSON stays clean.
        for item in fresh:
            _common.err(t("audit.new_finding", resource=item["resource"], name=item["key"], locale=item["locale"],
                          check=item["check_id"], detail=item["detail"]))
        _common.err(t("audit.new_count", count=len(fresh)))
        return _common.FAILED if fresh else _common.OK
    return _common.OK
