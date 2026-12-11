"""``setup`` subcommand: check the setup, preview a fix, apply it after a typed confirmation (WS22).

Commands::

    setup check [--profile PATH] [--settings PATH] [--json]
    setup fix <item_id> --preview [--profile PATH] [--settings PATH]
    setup fix <item_id> [--expect TEXT] [--profile PATH] [--settings PATH]
    setup verify [--folder PATH] [--since ID] [--json]   (read Ollama's log: which model folder it uses)

Why a typed confirmation: ``setup fix`` is the CLI form of the screen's
button, so it asks for "yes" on an interactive terminal and refuses when
stdin is not one. A script or agent piping input cannot confirm a fix (R30;
contributor rule 1). A run started by the extension's confirm button counts
as that "yes" (owner ruling O1, ``_common.click_confirmed``). ``check`` and ``--preview`` only read.

Run as ``translate.py setup check`` (and ``setup fix ...``): the module is a
``hub.cli`` subcommand (``NAME``, ``HELP``, ``configure``, ``run``), so the
WS07 dispatcher finds it and ``scripts/translate.py`` has a ``setup`` row.
``main(argv)`` stays for the tests and for a direct run
(``python scripts/.shared/hub/cli/setup.py check``); both paths share one
parser and one runner, so they behave the same.

Sources: the hub settings library (C15, ``hub.setup.c15``; ``--settings``
reads a JSON file instead), the WS20 key store (C13 ``key_status``,
presence only; no key value is ever read here) and, with ``--updates``,
winget for newer Ollama and Python versions. Fixes act through: C15 change
requests (settings), ``WindowsEnvWriter`` (user variables), winget
(installs and upgrades) and a detached start of the Ollama app (server).
Model downloads and the server probe go through the WS10 Ollama client
(``hub.engines.ollama``), whose go-ahead for a download is the person at
this console (R30); asking whether the server is up is a status read and
needs none. Every live piece is LOCAL-VERIFY.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

# Direct runs (not through translate.py) need scripts/.shared on sys.path.
if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from hub.cli import _common  # noqa: E402
from hub.engines.gate import agent_variables  # noqa: E402
from hub.keystore import key_status  # noqa: E402
from hub.l10n import get_localizer  # noqa: E402
from hub.settings import SettingsError  # noqa: E402
from hub.pc_profile.loader import default_profile_path, load_profile  # noqa: E402
from hub.pc_profile.probes_windows import overlay_live_user_env  # noqa: E402
from hub.pc_profile import active_store  # noqa: E402
from hub.setup import c15, live, restart as restart_fix  # noqa: E402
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
# hub.cli subcommand contract (see hub/cli/__init__.py): the dispatcher
# discovers this module by these names and lists it as "setup".
NAME = "setup"
HELP = "setup.cli.help"
# argparse dest of the check/fix choice. Not "command": the hub dispatcher's
# own subparser already stores the subcommand name ("setup") there, and a
# nested parser writing the same dest would overwrite it.
ACTION_DEST = "setup_action"
# --root names the hub root, so the dispatcher copies the global
# --settings-dir into it when --root is not given (hub.cli.fill_hub_root).
# Fix: without this, setup ignored --settings-dir and used the default
# per-user hub folder.
HUB_ROOT_DEST = "root"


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


def _live_user_env() -> dict:
    """HKCU Environment as it is now (read only); used by Restart Ollama."""
    from hub.pc_profile.probes_windows import HKCU, USER_ENV_KEY, WinRegistry  # noqa: PLC0415
    return dict(WinRegistry().values(HKCU, USER_ENV_KEY))


def default_context(settings: dict, *, root: Path | None = None, from_hub: bool = False,
                    updates: bool = False, surface: str = "cli") -> SetupContext:
    """The context for a real run: what this install can actually change.

    *from_hub*: the settings came from the hub settings library (C15), so a
    setting fix writes a C15 change request. *updates*: the user asked to
    look up newer versions (winget's online source is contacted only then).
    The Ollama server is always asked whether it is up (a read-only status
    check). Model downloads use the WS10 client, built at the moment of the
    confirmed pull; *surface* is where the person confirming it is: ``cli``
    (this console) or ``extension`` (a confirm click).
    """
    logs = ((settings.get("paths") or {}).get("logs")
            or ((settings.get("paths") or {}).get("root")
                and str(Path(settings["paths"]["root"]) / "logs")))
    # key_status only: presence is all the setup screen shows (C13), never get_key.
    return SetupContext(localizer=get_localizer(), platform_name=_platform(),
                        key_status=key_status,
                        env_writer=WindowsEnvWriter() if sys.platform == "win32" else None,
                        settings_writer=c15.settings_writer(root) if from_hub else None,
                        command_runner=live.SubprocessRunner(), which=live.which,
                        upgrade_available=live.winget_upgrade_available if updates else None,
                        pull_client=live.OllamaPull(surface),
                        ollama_up=live.ollama_probe(),
                        start_progress=_start_progress,
                        # Restart Ollama: real process control on Windows only (other platforms keep the
                        # instruction), and the helper's own files say whether a job is running.
                        process_controller=live.WindowsProcessController() if sys.platform == "win32" else None,
                        job_running=live.job_running_probe(root),
                        live_user_env=_live_user_env if sys.platform == "win32" else None,
                        # Ollama's own server log is the only place its model folder is printed.
                        server_start=active_store.server_start,
                        log_path=Path(logs) / LOG_FILE if logs else None,
                        registry=_registry())


def _start_progress(done: int, total: int) -> None:
    """One progress line per check of a started server, so the page's run bar moves."""
    _common.progress(get_localizer().t("setup.fix.start_waiting"), done=done, total=total)


def configure(p: argparse.ArgumentParser) -> None:
    """Add the ``check`` and ``fix`` arguments to *p* (the hub subparser or the direct-run parser)."""
    # metavar keeps the usage line as "{check,fix}" and makes a missing action
    # read "required: {check,fix}" instead of the internal dest name.
    sub = p.add_subparsers(dest=ACTION_DEST, required=True, metavar="{check,fix,verify}")
    # The Re-check of an unconfirmed restart: reads Ollama's log again (read only).
    v = sub.add_parser("verify")
    v.add_argument("--root", type=Path, default=None)
    # The folder the restart was meant to apply, and the id of the old start (both from the restart's result).
    v.add_argument("--folder", default=None)
    v.add_argument("--since", default=None)
    v.add_argument("--json", action="store_true")
    for name in ("check", "fix"):
        s = sub.add_parser(name)
        s.add_argument("--profile", type=Path, default=None)
        # Default: the hub settings (C15). --settings reads a JSON file instead (tests, screens).
        s.add_argument("--settings", type=Path, default=None)
        s.add_argument("--root", type=Path, default=None)
        s.add_argument("--storage-report", type=Path, default=None)
        # Looking up newer Ollama and Python versions contacts winget's source.
        s.add_argument("--updates", action="store_true")
        # Only check has a JSON form; fix prints for a person at a terminal.
        if name == "check":
            s.add_argument("--json", action="store_true")
        else:
            s.add_argument("item_id")
            s.add_argument("--preview", action="store_true")
            # The change a screen showed the person; a different one is refused.
            s.add_argument("--expect", default=None)


def _parser() -> argparse.ArgumentParser:
    """Arguments for a direct ``setup`` run (main); the same ones the hub dispatcher adds."""
    p = argparse.ArgumentParser(prog="setup")
    configure(p)
    return p


def _print_item(item, ctx: SetupContext, out) -> None:
    """One item as text: state, id and detail, then its preview or instructions indented."""
    flag = f" ({ctx.t('setup.cli.admin')})" if item.needs_admin else ""
    # A neutral item was not checked: "ok" would claim it passed.
    state = "not_checked" if item.neutral else item.state
    out.write(f"[{ctx.t('setup.state.' + state)}] {item.item_id}: "
              f"{ctx.t(item.detail, **item.params)}{flag}\n")
    # What was read comes before what to do about it.
    for line in item.facts + (item.preview or item.instructions):
        out.write(f"    {line}\n")


def main(argv: list[str] | None = None, *, stdin=None, stdout=None,
         context: SetupContext | None = None) -> int:
    """Run ``setup``; *stdin*, *stdout* and *context* are for tests."""
    return _execute(_parser().parse_args(argv), stdin=stdin, stdout=stdout, context=context)


def run(args: argparse.Namespace) -> int:
    """hub.cli entry: *args* were parsed by the dispatcher with :func:`configure`.

    ``--root`` already holds the global ``--settings-dir`` when it was not
    given: the dispatcher fills it through ``HUB_ROOT_DEST``.
    """
    return _execute(args)


def _execute(args: argparse.Namespace, *, stdin=None, stdout=None,
             context: SetupContext | None = None) -> int:
    """The check or fix for parsed *args*; shared by :func:`main` and :func:`run`."""
    stdin = stdin or sys.stdin
    out = stdout or sys.stdout
    # The log re-read needs no profile or settings: it answers before they are loaded.
    if getattr(args, ACTION_DEST) == "verify":
        return _verify(args, stdout=out, context=context)
    profile_path = args.profile or default_profile_path(_platform(), dict(os.environ), Path.home())
    profile = _load_json(profile_path) if args.profile else load_profile(profile_path)
    loc = (context.localizer if context else get_localizer())
    report = _load_json(args.storage_report) if args.storage_report else None
    from_hub = not args.settings
    applying = getattr(args, ACTION_DEST) == "fix" and not args.preview
    # Read before click_confirmed, which uses the signal up whether or not it accepts it.
    signalled = applying and bool(os.environ.get(_common.CLICK_ENV))

    def refuse(line: str) -> int:
        """Print why nothing was done; a clicked run also gets it on stderr, which the screen reads."""
        out.write(line + "\n")
        # Fix: the screen shows the last stderr line as the reason, and these went to stdout only.
        if signalled:
            sys.stderr.write(line + "\n")
        return EXIT_FAIL

    try:
        # The hub settings library is the source unless a settings file is named.
        settings = _load_json(args.settings) if args.settings else c15.settings_from_hub(args.root, report)
    except SettingsError as exc:
        return refuse(loc.t("setup.cli.settings_error", error=str(exc)))
    # Re-check after a write: refresh the User-scope variables from the live registry, so a value the
    # hub just wrote clears the item (or leaves only the restart step) instead of showing the stale
    # snapshot. Only for the default stored profile on Windows; a named --profile is taken as given.
    if profile is not None and not args.profile and sys.platform == "win32":
        profile = overlay_live_user_env(profile)
    # The check needs a stored profile (WS18 writes it).
    if profile is None:
        return refuse(loc.t("setup.cli.no_profile"))
    # A settings file that is not an object would make every check unknown.
    if settings is None:
        return refuse(loc.t("setup.cli.bad_json", name=str(args.settings)))
    # Only a real fix can use the click: check and --preview never confirm anything.
    clicked = applying and _common.click_confirmed()
    # Fix: a click refused for agent variables fell through to the typed prompt, which read the
    # closed stdin and printed only "Not applied.". Say why, on stderr, where the screen reads it.
    if signalled and not clicked:
        names = ", ".join(agent_variables(os.environ))
        # An unrecognized signal value has no variable to name; the typed prompt still guards it.
        if names:
            sys.stderr.write(loc.t("setup.cli.click_refused", names=names) + "\n")
    # A clicked download is recorded as clicked on the extension's surface.
    ctx = context or default_context(settings, root=args.root, from_hub=from_hub, updates=args.updates,
                                     surface="extension" if clicked else "cli")
    items = check_all(profile, settings, ctx)

    if getattr(args, ACTION_DEST) == "check":
        # JSON for the screens; text for a person.
        if args.json:
            out.write(json.dumps([i.as_dict() for i in items], indent=2, ensure_ascii=False) + "\n")
            return EXIT_OK
        for item in items:
            _print_item(item, ctx, out)
        # A neutral item was not checked, so the summary counts it there and never as OK.
        states = [UNKNOWN if i.neutral else i.state for i in items]
        counts = {s: states.count(s) for s in (OK, FIXABLE, INSTRUCTIONS, UNKNOWN)}
        out.write(ctx.t("setup.cli.summary", **counts) + "\n")
        return EXIT_OK

    item = find_item(items, args.item_id)
    # Fix: a Start Ollama button drawn from an older check was clicked after Ollama had started, and failed with
    # "ollama.running has no fix the hub can apply now". What the button was for is already true, so that is
    # the answer, and the run succeeds. A neutral item was never checked, so it does not count as done.
    if item is not None and item.state == OK and not item.neutral:
        text = ctx.t("setup.cli.already_ok", detail=ctx.t(item.detail, **item.params))
        out.write(text + "\n")
        # The screen reads the last stdout line as JSON and shows this sentence instead of "Start command sent".
        if clicked:
            out.write(json.dumps({"follow_up": {"state": "already", "level": "ok", "text": text}},
                                 ensure_ascii=False) + "\n")
        return EXIT_OK
    # Only a fixable item has changes to show or apply.
    if item is None or item.state != FIXABLE:
        return refuse(_why_not(ctx, item, args.item_id))
    # The settings may have moved since the screen listed the change: do only what was confirmed.
    expect = getattr(args, "expect", None)
    if expect is not None and expect != " ".join(item.preview):
        return refuse(ctx.t("setup.cli.changed", item_id=item.item_id))
    out.write(ctx.t("setup.cli.preview_header", item_id=item.item_id) + "\n")
    for line in item.preview:
        out.write(f"    {line}\n")
    # A download shows its size before any confirmation (R30).
    if item.download_bytes is not None:
        out.write(ctx.t("setup.cli.download_size", size=item.params.get("size", "")) + "\n")
    # Preview only: nothing changes.
    if args.preview:
        return EXIT_OK
    # The confirm click already is the "yes"; otherwise it must be typed.
    if not clicked:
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
    result = apply(item.item_id, "click" if clicked else "cli", profile=profile, settings=settings, context=ctx)
    # A fix that failed says why; a click refused above already put its own line on stderr.
    if not result.applied:
        return refuse(ctx.t(result.reason, **result.params))
    # The restart's proof of the model folder replaces the plain "restarted" line: it already says so,
    # and printing both would repeat the sentence.
    if isinstance(result.follow_up, dict):
        _print_follow_up(ctx, result.follow_up, out, as_json=clicked)
    else:
        out.write(ctx.t(result.reason, **result.params) + "\n")
    return EXIT_OK


def _why_not(ctx: SetupContext, item, item_id: str) -> str:
    """Why nothing can be applied, as one sentence that says what to do (the screen shows only this line)."""
    # The item has its own steps: they are the answer, not "run setup check for them".
    if item is not None and item.instructions:
        return ctx.t("setup.cli.by_hand", steps=" ".join(item.instructions))
    # The server neither answered nor refused (busy, or another program on its port): starting it could run a
    # second server, so the person restarts it.
    if item is not None and item.item_id == "ollama.running" and item.state == UNKNOWN:
        return ctx.t("setup.cli.ollama_no_answer")
    return ctx.t("setup.cli.no_preview", item_id=item_id)


def _print_follow_up(ctx: SetupContext, follow_up: dict, out, *, as_json: bool) -> None:
    """Print the proof sentence; with *as_json* a last JSON line carries it for the screens.

    Why a JSON last line: the screens read the run's last stdout line as JSON (``parseJson``), so the
    sentence, its level and the values the Re-check needs reach them without a second wording.
    """
    level, text = restart_fix.follow_up_line(ctx, follow_up)
    out.write(text + "\n")
    if as_json:
        out.write(json.dumps({"follow_up": {**follow_up, "level": level, "text": text}}, ensure_ascii=False) + "\n")


def _verify(args: argparse.Namespace, *, stdout=None, context: SetupContext | None = None) -> int:
    """``setup verify``: read Ollama's log once and say which model folder the restarted Ollama uses.

    Read only (it never starts or contacts Ollama); the Re-check button of an unconfirmed restart runs it.
    """
    out = stdout or sys.stdout
    ctx = context or default_context({}, root=args.root)
    follow_up = restart_fix.verify_now(ctx, args.folder, args.since)
    _print_follow_up(ctx, follow_up, out, as_json=args.json)
    return EXIT_OK


if __name__ == "__main__":
    sys.exit(main())
