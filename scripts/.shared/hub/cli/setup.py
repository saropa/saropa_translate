"""``setup`` subcommand: check the setup, preview a fix, apply it after a typed confirmation (WS22).

Commands::

    setup check [--profile PATH] [--settings PATH] [--json]
    setup fix <item_id> --preview [--profile PATH] [--settings PATH]
    setup fix <item_id> [--profile PATH] [--settings PATH]

Why a typed confirmation: ``setup fix`` is the CLI form of the screen's
button, so it asks for "yes" on an interactive terminal and refuses when
stdin is not one. A script or agent piping input cannot confirm a fix (R30;
contributor rule 1). ``check`` and ``--preview`` only read.

WS07 owns the dispatcher (``hub/cli/__init__.py``, not merged yet); this
module exposes ``main(argv)`` for it. Until then it runs directly:
``python scripts/.shared/hub/cli/setup.py check``.

Key presence comes from the WS20 key store (C13 ``key_status``, presence
only; no key value is ever read here). The hub has no settings library
(C15, WS07) or Ollama download client (WS10) yet, so from the CLI a
setting change or a download is shown as instructions. User-scope
variables use ``WindowsEnvWriter`` on Windows.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

# Direct runs (before the WS07 dispatcher exists) need scripts/.shared on sys.path.
if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from hub.keystore import key_status  # noqa: E402
from hub.l10n import get_localizer  # noqa: E402
from hub.pc_profile.loader import default_profile_path, load_profile  # noqa: E402
from hub.setup import (  # noqa: E402
    FIXABLE,
    INSTRUCTIONS,
    LOG_FILE,
    OK,
    UNKNOWN,
    SetupContext,
    WindowsEnvWriter,
    apply,
    check_all,
    find_item,
)

# The model registry shipped with the hub (download sizes).
REGISTRY = Path(__file__).resolve().parents[1] / "models" / "model_registry.json"
# Exit codes: 0 done, 1 refused or failed, 2 usage error (argparse).
EXIT_OK, EXIT_FAIL = 0, 1


def _platform() -> str:
    """The C14 platform name of this machine."""
    # Only Windows and macOS have probes; other systems use the POSIX texts.
    if sys.platform == "win32":
        return "windows"
    return "macos"


def _load_json(path: Path) -> dict | None:
    """A JSON object from *path*, or None when it is not one."""
    try:
        data = json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError):
        return None
    # The profile and settings are objects; anything else is unusable.
    return data if isinstance(data, dict) else None


def _registry() -> list[dict]:
    """Model registry entries, or empty when the file cannot be read (sizes then unknown)."""
    data = _load_json(REGISTRY)
    return list((data or {}).get("models") or [])


def default_context(settings: dict) -> SetupContext:
    """The context for a real run: what this install can actually change."""
    logs = ((settings.get("paths") or {}).get("logs")
            or ((settings.get("paths") or {}).get("root")
                and str(Path(settings["paths"]["root"]) / "logs")))
    # key_status only: presence is all the setup screen shows (C13), never get_key.
    return SetupContext(localizer=get_localizer(), platform_name=_platform(),
                        key_status=key_status,
                        env_writer=WindowsEnvWriter() if sys.platform == "win32" else None,
                        log_path=Path(logs) / LOG_FILE if logs else None,
                        registry=_registry())


def _parser() -> argparse.ArgumentParser:
    """Arguments for ``setup``."""
    p = argparse.ArgumentParser(prog="setup")
    sub = p.add_subparsers(dest="command", required=True)
    for name in ("check", "fix"):
        s = sub.add_parser(name)
        s.add_argument("--profile", type=Path, default=None)
        s.add_argument("--settings", type=Path, default=None)
        # Only check has a JSON form; fix prints for a person at a terminal.
        if name == "check":
            s.add_argument("--json", action="store_true")
        else:
            s.add_argument("item_id")
            s.add_argument("--preview", action="store_true")
    return p


def _print_item(item, ctx: SetupContext, out) -> None:
    """One item as text: state, id and detail, then its preview or instructions indented."""
    flag = f" ({ctx.t('setup.cli.admin')})" if item.needs_admin else ""
    out.write(f"[{ctx.t('setup.state.' + item.state)}] {item.item_id}: "
              f"{ctx.t(item.detail, **item.params)}{flag}\n")
    for line in item.preview or item.instructions:
        out.write(f"    {line}\n")


def main(argv: list[str] | None = None, *, stdin=None, stdout=None,
         context: SetupContext | None = None) -> int:
    """Run ``setup``; *stdin*, *stdout* and *context* are for tests."""
    args = _parser().parse_args(argv)
    stdin = stdin or sys.stdin
    out = stdout or sys.stdout
    profile_path = args.profile or default_profile_path(_platform(), dict(os.environ), Path.home())
    profile = _load_json(profile_path) if args.profile else load_profile(profile_path)
    settings = _load_json(args.settings) if args.settings else {}
    loc = (context.localizer if context else get_localizer())
    # The check needs a stored profile (WS18 writes it).
    if profile is None:
        out.write(loc.t("setup.cli.no_profile") + "\n")
        return EXIT_FAIL
    # A settings file that is not an object would make every check unknown.
    if settings is None:
        out.write(loc.t("setup.cli.bad_json", name=str(args.settings)) + "\n")
        return EXIT_FAIL
    ctx = context or default_context(settings)
    items = check_all(profile, settings, ctx)

    if args.command == "check":
        # JSON for the screens; text for a person.
        if args.json:
            out.write(json.dumps([i.as_dict() for i in items], indent=2, ensure_ascii=False) + "\n")
            return EXIT_OK
        for item in items:
            _print_item(item, ctx, out)
        counts = {s: sum(1 for i in items if i.state == s) for s in (OK, FIXABLE, INSTRUCTIONS,
                                                                       UNKNOWN)}
        out.write(ctx.t("setup.cli.summary", **counts) + "\n")
        return EXIT_OK

    item = find_item(items, args.item_id)
    # Only a fixable item has changes to show or apply.
    if item is None or item.state != FIXABLE:
        out.write(ctx.t("setup.cli.no_preview", item_id=args.item_id) + "\n")
        return EXIT_FAIL
    out.write(ctx.t("setup.cli.preview_header", item_id=item.item_id) + "\n")
    for line in item.preview:
        out.write(f"    {line}\n")
    # A download shows its size before any confirmation (R30).
    if item.download_bytes is not None:
        out.write(ctx.t("setup.cli.download_size", size=item.params.get("size", "")) + "\n")
    # Preview only: nothing changes.
    if args.preview:
        return EXIT_OK
    # A typed "yes" on a real terminal is the CLI's click; piped input never counts.
    if not (hasattr(stdin, "isatty") and stdin.isatty()):
        out.write(ctx.t("setup.cli.needs_terminal") + "\n")
        return EXIT_FAIL
    out.write(ctx.t("setup.cli.confirm"))
    out.flush()
    answer = stdin.readline().strip().lower()
    # Anything but "yes" leaves the PC unchanged.
    if answer != "yes":
        out.write(ctx.t("setup.cli.not_confirmed") + "\n")
        return EXIT_FAIL
    result = apply(item.item_id, "cli", profile=profile, settings=settings, context=ctx)
    out.write(ctx.t(result.reason, **result.params) + "\n")
    return EXIT_OK if result.applied else EXIT_FAIL


if __name__ == "__main__":
    sys.exit(main())
