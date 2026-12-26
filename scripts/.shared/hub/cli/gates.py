"""``gates <folder>``: the project's own checks, run together (contract ``gates.v1``).

Command (``scripts/translate.py gates ...``)::

    gates <folder> run [--gate ID ...] [--json]              # read only
    gates <folder> accept --gate ID [--json]                 # the gate's fix action; writes

``run`` runs every gate (or the named ones) and prints one summary: per gate its verdict, the files that caused
a failure and the fix. The gates are the hardcoded-text ratchet (``literals``) and the public-host consistency
check (``cdn_drift``); ``catalog_check`` is its own command. ``accept --gate literals`` saves today's counts as
the accepted ones ("Accept Current Counts"); it writes only the hub's own folder of the project, and only for a
project the owner approved for changes, never into a protected folder (the same two gates as ``guard``).

Exit codes: 0 every gate passed (or the fix was done), 1 a gate failed or the fix was refused (the document is
still printed), 2 not a folder, an unknown gate or a gate without a fix action.
"""
from __future__ import annotations

from pathlib import Path

from hub.engines.gate import _target_paths
from hub.gates import runner
from hub.guard import service as guard_service
from hub.l10n import t
from hub.settings import registry

from . import _common

NAME = "gates"
HELP = "gates.help"
RUN, ACCEPT = "run", "accept"
ACTIONS = (RUN, ACCEPT)
# Stable refusal ids; their text is in l10n/locales/en/gates.json.
PROTECTED = "gates.refused.protected"
NOT_APPROVED = "gates.refused.not_approved"


def configure(parser) -> None:
    """The folder, the action and the options."""
    parser.add_argument("folder", help=t("gates.opt.folder"))
    parser.add_argument("action", choices=ACTIONS, help=t("gates.opt.action"))
    # extend + nargs: both "--gate a b" and "--gate a --gate b" name two gates.
    parser.add_argument("--gate", action="extend", nargs="+", default=None, metavar="ID", help=t("gates.opt.gate"))
    parser.add_argument("--json", action="store_true", help=t("gates.opt.json"))


def _refusals(folder: Path, data_root: Path) -> list[str]:
    """Why writing the project's gate files is refused (the guard's two gates)."""
    out: list[str] = []
    # saropa_lints and other protected folders are never written, approved or not.
    if _target_paths().is_protected(folder):
        out.append(PROTECTED)
    # D30: only a registered project the owner approved for changes.
    if not guard_service._approved(data_root, folder):  # noqa: SLF001 - the one approval rule, shared with guard
        out.append(NOT_APPROVED)
    return out


def _text(doc: dict) -> None:
    """The result for a person at a console."""
    for item in doc["refused"]:
        _common.err(item["reason"])
    accepted = doc["accepted"]
    if accepted:
        print(t("gates.accepted", total=accepted["total"], files=accepted["files"], file=accepted["file"]))
    for gate in doc["gates"]:
        print(f"{gate['title']}: {gate['message']}")
        for item in gate["items"]:
            print(f"  {item['path'] or ''}  {item['text']}".rstrip())
        if gate["fix"]:
            print("  " + t("gates.fix_line", fix=gate["fix"]["text"]))


def run(args) -> int:
    """Run one ``gates`` action; see the module text for the exit codes."""
    folder = Path(args.folder)
    if not folder.is_dir():
        _common.err(t("gates.error.not_folder", folder=args.folder))
        return _common.USAGE
    folder = folder.resolve()
    ids = list(args.gate) if args.gate else None
    try:
        if args.action == RUN:
            # The chosen data folder (--settings-dir) is where the project's settings copy is read from.
            doc = runner.run_gates(folder, ids, hub=_common.hub_root(args))
        else:
            if not ids or len(ids) != 1:
                _common.err(t("gates.error.accept_needs_one"))
                return _common.USAGE
            gate = runner.get(ids[0])
            if gate.accept is None:
                _common.err(t("gates.error.no_fix_action", gate=gate.id))
                return _common.USAGE
            reasons = _refusals(folder, _common.hub_root(args))
            if reasons:
                # Nothing is written; the document says why and the screen offers the way out.
                doc = runner.document([], None)
                doc["refused"] = [{"reason_key": key, "reason": t(key)} for key in reasons]
                _emit(args, doc)
                return _common.FAILED
            # Same data folder as the refusal check above and as ``run``.
            doc = runner.accept(folder, ids[0], hub=_common.hub_root(args))
    except runner.UnknownGate as exc:
        _common.err(t("gates.error.unknown_gate", gate=exc.gate, known=", ".join(runner.gate_ids())))
        return _common.USAGE
    except (registry.RegistryError, OSError) as exc:
        # No document: a half-done write must not be read as a verdict.
        _common.err(t("gates.error.failed", detail=str(exc)))
        return _common.USAGE
    _emit(args, doc)
    return _common.OK if doc["status"] == runner.OK else _common.FAILED


def _emit(args, doc: dict) -> None:
    """Print *doc* as JSON or as text."""
    if args.json:
        _common.print_json(doc)
    else:
        _text(doc)
