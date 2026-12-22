"""Command lines and engine rows for the Engines page (owner rulings 2026-11-29; docs/CLI_REFERENCE.md).

Owner ruling: anything out of date (Ollama, a model) shows, on its own row,
(a) the exact command line that updates it, selectable with Copy, (b) a button
that runs that same command, and (c) Re-check. The command shown and the
command run must come from one source, per platform. This module is that
source: ``ollama_commands`` gives each step's ``line`` (shown) and ``argv``
(run by ``engines ollama STEP``), built by the same ``hub.setup.tools``
helpers the setup fix uses, so the page, the setup check and the run can never
disagree about what "update Ollama" means.

Model rows get ``commands``: the ``ollama pull``/``ollama rm`` line a person
would type, and the ``engines`` action the button runs (the same Ollama
request, with the disk check and progress the page needs).

``enrich`` adds to a built status (pure: every PC reading is passed in):

* ``ollama_commands`` and ``ollama_install``: the per-platform lines and where
  Ollama lives;
* per model row: ``commands``, ``license`` (name and source address, for Get
  License Text), and ``measured`` (the newest measured test's numbers, or None:
  the page then says "not tested" in gray, never 0);
* ``engines``: one row per translation engine, each with its own state, so the
  page keeps every engine on screen and one result never hides another.

Nothing here downloads, starts or runs anything; ``run_step`` (behind the
owner go-ahead in ``hub.cli.engines``) is the one function that starts a
process, and it takes its runner as an argument so tests use a fake.
"""
from __future__ import annotations

import os
import shutil
import sys
from collections.abc import Callable, Iterable, Mapping
from pathlib import Path

from hub.engines import nllb as nllb_disk
from hub.l10n import t
from hub.setup import tools

# Platform names, as hub.setup uses them.
WINDOWS, MACOS, LINUX = "windows", "macos", "linux"
# The steps the page can run for Ollama.
STEP_INSTALL, STEP_UPDATE, STEP_START = "install", "update", "start"
STEPS = (STEP_INSTALL, STEP_UPDATE, STEP_START)
# Ollama's own download page: the way out when no command can install it here.
DOWNLOAD_URL = "https://ollama.com/download"
# Ollama's documented Linux installer; it installs and also updates in place.
LINUX_INSTALL = "curl -fsSL https://ollama.com/install.sh | sh"
BREW = "brew"
# Windows installs Ollama per user here when it is not on PATH (same place upgrade.py checks).
_WINDOWS_OLLAMA = Path("Programs") / "Ollama" / "ollama.exe"
# Engine ids of the engine rows.
ENGINE_OLLAMA, ENGINE_NLLB = "ollama", "nllb"
# Metric names of the quality store (hub.models.model_quality) the table shows.
_ALL = "*"
_BROKEN = "hard_fail_after_retry_rate"
# The check rating metric (n/10) and the key of its fixed "what the score measures" sentence.
_RATING = "rating_out_of_10"
_SCOPE_KEY = "bench.rating.scope"


def platform_name(sys_platform: str | None = None) -> str:
    """``windows``, ``macos`` or ``linux`` for this Python (any other POSIX counts as Linux)."""
    value = sys_platform if sys_platform is not None else sys.platform
    # Windows reports win32 on 64-bit too.
    if value.startswith("win"):
        return WINDOWS
    if value == "darwin":
        return MACOS
    return LINUX


def ollama_paths(which: Callable[[str], str | None] = shutil.which,
                 environ: Mapping[str, str] | None = None) -> dict:
    """Where the ``ollama`` program is: ``{"executable", "install_dir"}`` (each None when not found)."""
    env = environ if environ is not None else os.environ
    exe = which("ollama")
    # The Windows installer puts it under the user's programs, not always on PATH.
    if not exe and env.get("LOCALAPPDATA"):
        candidate = Path(env["LOCALAPPDATA"]) / _WINDOWS_OLLAMA
        exe = str(candidate) if candidate.is_file() else None
    return {"executable": exe, "install_dir": str(Path(exe).parent) if exe else None}


def _entry(argv: list[str] | None) -> dict:
    """One step: the line a person can paste and the argv the button runs, or both None (no command here)."""
    # No command on this PC (no package manager): the page shows the download page instead.
    if not argv:
        return {"line": None, "argv": None}
    # The Linux installer is one shell pipeline: show it as typed, not as "sh -c ...".
    line = argv[2] if argv[:2] == ["sh", "-c"] else tools.command_text(argv)
    return {"line": line, "argv": list(argv)}


def ollama_commands(plat: str, which: Callable[[str], str | None] = shutil.which,
                    environ: Mapping[str, str] | None = None) -> dict:
    """The install, update and start commands for Ollama on *plat*, and the download page.

    Windows: winget (the same package id and flags as the setup fix) when winget
    is on PATH. macOS: Homebrew when ``brew`` is on PATH. Linux: Ollama's install
    script, which also updates. Start uses ``hub.setup.tools.start_command`` (the
    tray app on Windows, the app on macOS) or ``ollama serve``.
    """
    paths = ollama_paths(which, environ)
    install = update = None
    if plat == WINDOWS:
        # Without winget there is no unattended install: the download page is the way.
        if which(tools.WINGET):
            install = tools.winget_install(tools.OLLAMA_PACKAGE)
            update = tools.winget_upgrade(tools.OLLAMA_PACKAGE)
    elif plat == MACOS:
        # Homebrew is optional on macOS; without it the download page is the way.
        if which(BREW):
            install = [BREW, "install", "ollama"]
            update = [BREW, "upgrade", "ollama"]
    else:
        install = update = ["sh", "-c", LINUX_INSTALL]
    start = tools.start_command(plat, paths)
    # Linux (or a Windows install without the tray app) with no program found: the plain server command.
    if start is None and paths["executable"] is None and plat == LINUX:
        # This function only DESCRIBES the command (the page shows it); nothing starts here. The command
        # is built by the one shared builder (tools.start_command) instead of a second literal copy, and
        # it runs only in hub.cli.engines (_cmd_ollama_step), which calls GoAhead.owner_run() (the
        # SAROPA_TRANSLATE_OWNER_GO check) before any process starts, so no start happens without the owner.
        start = tools.start_command(plat, {**paths, "executable": "ollama"})
    return {"platform": plat, "download_url": DOWNLOAD_URL, STEP_INSTALL: _entry(install),
            STEP_UPDATE: _entry(update), STEP_START: _entry(start)}


def model_commands(tag: str) -> dict:
    """What a person would type to download or remove *tag*, and the action the page's button runs."""
    return {
        "pull": {"line": f"ollama pull {tag}", "run": ["engines", "pull", tag, "--format", "jsonl"]},
        "remove": {"line": f"ollama rm {tag}", "run": ["engines", "remove", tag, "--format", "json"]},
    }


def ollama_models_command(folder: str, windows: bool) -> str:
    """The line a person pastes to set OLLAMA_MODELS to *folder*, quoted so the folder name is never run as code.

    Mirrors ``ollamaCommand`` in extension/src/screens/tabs/settings.ts (change both together).

    * POSIX: single quotes are literal in every POSIX shell, so ``$``, a backtick and ``"`` stay text; a
      single quote inside the name is written ``'\\''`` (close, escaped quote, reopen).
    * Windows: a plain name keeps ``setx OLLAMA_MODELS "folder"`` (a double quote cannot occur in a Windows path
      and the line works in cmd and PowerShell). A name with ``$``, a backtick, ``%``, ``'`` or a trailing
      backslash would be expanded or mis-parsed by one of those shells, so the PowerShell form with a literal
      single-quoted string (``'`` doubled) is given instead; pasted into cmd it fails instead of running anything.
    """
    if not windows:
        return "export OLLAMA_MODELS='" + folder.replace("'", "'\\''") + "'"
    if any(c in folder for c in "$`%'") or folder.endswith("\\"):
        return "[Environment]::SetEnvironmentVariable('OLLAMA_MODELS', '" + folder.replace("'", "''") + "', 'User')"
    return f'setx OLLAMA_MODELS "{folder}"'


def _plain_notes(lines: object) -> list[str]:
    """The English texts of a record's note lines, without the fixed scope sentence (the (i) carries that one)."""
    return [str(line.get("text")) for line in (lines or [])
            if isinstance(line, Mapping) and line.get("text") and line.get("key") != _SCOPE_KEY]


def rating_view(test: Mapping | None) -> dict | None:
    """The check rating (n/10) of one measured test for the model table, or None when no test has one.

    ``value`` is None ("not tested", gray, never 0) when the overall record has no number: under the minimum of
    strings, or no overall record. ``languages`` lists each language's own rating with its note texts; ``notes`` are
    the overall note texts; ``scope`` is the fixed sentence about what the score does not measure. The figures come
    only from the measured store, never from a vendor score (vendor records are a separate list in the summary).
    """
    if not test:
        return None
    cells = {loc: figs[_RATING] for loc, figs in (test.get("metrics") or {}).items() if _RATING in figs}
    if not cells:
        return None
    overall = cells.get(_ALL) or {}
    languages = [{"locale": loc, "value": fig.get("value"), "tested": fig.get("denominator"),
                  "passed": fig.get("numerator"), "notes": _plain_notes(fig.get("note_lines"))}
                 for loc, fig in sorted(cells.items()) if loc != _ALL]
    return {"value": overall.get("value"), "tested": overall.get("denominator"), "passed": overall.get("numerator"),
            "date": test.get("test_date"), "label": test.get("test_label"), "languages": languages,
            "notes": _plain_notes(overall.get("note_lines")), "scope": t("bench.rating.scope")}


def measured(summary: Mapping | None) -> dict | None:
    """The newest measured test's all-languages numbers for the model table, or None (not tested).

    Rates are 0 to 1; a rate the test did not measure is None (the page says
    "not tested" for it, never 0). Vendor-only scores are not measurements.
    The check rating (``rating``) comes from the newest test that has one: a rating import is a test of its own,
    so it never replaces the rates of the newest quality test and the rates never hide it.
    """
    tests = list((summary or {}).get("measured") or [])
    # Nothing measured on this PC: "not tested".
    if not tests:
        return None

    def has_rates(test: Mapping) -> bool:
        """True when the test measured something other than the check rating."""
        return any(metric != _RATING for figs in (test.get("metrics") or {}).values() for metric in figs)

    rated = next((x for x in tests if any(_RATING in figs for figs in (x.get("metrics") or {}).values())), None)
    rate_tests = [x for x in tests if has_rates(x)]
    newest = rate_tests[0] if rate_tests else None
    overall = ((newest or {}).get("metrics") or {}).get(_ALL) or {}

    def rate(metric: str) -> float | None:
        """One all-languages rate, or None when this test did not measure it."""
        figure = overall.get(metric) or {}
        return figure.get("value")

    sample = max((int((f or {}).get("denominator") or 0) for f in overall.values()), default=0) or None
    shown = newest or rated or {}
    return {"good_rate": rate("good_rate"), "wrong_rate": rate("wrong_rate"), "broken_rate": rate(_BROKEN),
            "sample": sample, "date": shown.get("test_date"), "label": shown.get("test_label"),
            "judge": shown.get("judge"), "tests": len(tests), "rating": rating_view(rated)}


def _license(model: Mapping | None) -> dict | None:
    """The license name and where its text lives (None when the model list does not say)."""
    lic = (model or {}).get("license") or {}
    # A model outside the list (a local tag) has no known license.
    if not lic:
        return None
    return {"name": lic.get("name"), "source_url": lic.get("source_url"), "verification": lic.get("verification")}


def nllb_state(environ: Mapping[str, str] | None = None, **where) -> dict:
    """The old NLLB engine, read from disk only (no import of the engine, no load, no download).

    Owner rule: no new NLLB runs; the page shows its status only, to developers.
    The folder is the one ``i18n/nllb_engine.py`` uses (variable, saved choice, default) and the model
    is found in its Hugging Face cache layout; the work is in ``hub.engines.nllb``. *where* passes
    ``cache_dir`` and ``default`` so a test never reads this PC's real folders.
    """
    return nllb_disk.state(environ, **where)


def engine_rows(status: Mapping, nllb: Mapping) -> list[dict]:
    """One row per translation engine, each with its own state (cloud services come from the key list).

    ``state``: ``ready`` (usable now), ``attention`` (installed, needs a step), ``found`` (files on this PC,
    never run here), ``missing`` (not on this PC) or ``unknown``.
    """
    ollama = status.get("ollama") or {}
    o_state = ollama.get("state")
    # Running is ready; installed but stopped needs Start; not installed needs Install.
    state = {"running": "ready", "not_running": "attention", "not_installed": "missing"}.get(o_state, "unknown")
    # Found means the model files are on disk; nothing has run it here, so it is never "ready".
    nllb_map = {"found": "found", "not_found": "missing"}
    model = nllb.get("model") or {}
    return [
        {"id": ENGINE_OLLAMA, "name": "Ollama", "where": "local", "dev_only": False, "state": state,
         "detail": o_state, "version": ollama.get("version")},
        # version: the variant read from the folder ("NLLB-200 3.3B, CTranslate2 float16"); revision, folder and
        # where the folder came from let the card show each fact once. Null when no model is found.
        {"id": ENGINE_NLLB, "name": "NLLB", "where": "local", "dev_only": True,
         "state": nllb_map.get(nllb.get("state"), "unknown"), "detail": nllb.get("state"),
         "version": model.get("label"), "revision": model.get("revision_short"), "folder": nllb.get("folder"),
         "folder_source": nllb.get("source")},
    ]


def enrich(status: dict, models: Iterable[Mapping], *, quality: Callable[[str, str], dict | None],
           plat: str, which: Callable[[str], str | None] = shutil.which,
           environ: Mapping[str, str] | None = None, nllb: Mapping | None = None) -> dict:
    """Add the page's commands, licenses, measured numbers and engine rows to a built status; returns it."""
    by_id = {m.get("id"): m for m in models}
    # Top-level keys, so the documented ``ollama`` block keeps its shape for every other reader.
    status["ollama_commands"] = ollama_commands(plat, which, environ)
    status["ollama_install"] = ollama_paths(which, environ)
    for row in status.get("models") or []:
        row["commands"] = model_commands(row["tag"])
        row["license"] = _license(by_id.get(row.get("model_id")))
        try:
            row["measured"] = measured(quality(row.get("model_id") or "", row["tag"]))
        except (OSError, ValueError):
            # A damaged quality store must not stop the page: the row says "not tested".
            row["measured"] = None
    status["engines"] = engine_rows(status, nllb if nllb is not None else nllb_state(environ))
    return status


# ---- running one step (only behind the owner go-ahead; hub.cli.engines) -------------------

Runner = Callable[[list[str], Callable[[str], None]], int]


def subprocess_runner(argv: list[str], line: Callable[[str], None]) -> int:
    """Run *argv* to the end, passing each output line to *line*; returns the exit code."""
    import subprocess  # noqa: PLC0415 - only a clicked step starts a process

    # Output is read line by line so the page's run bar shows the program is alive.
    with subprocess.Popen(argv, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL,
                          text=True, encoding="utf-8", errors="replace") as proc:
        for text in proc.stdout or []:
            line(text.rstrip())
    return proc.returncode


def detached_starter(argv: list[str], _line: Callable[[str], None]) -> int:
    """Start *argv* in the background so it keeps running after this process ends (Ollama's server).

    ``hub.engines.detach`` also keeps it out of this run's process tree, so Stop never ends it.
    """
    from hub.engines import detach  # noqa: PLC0415 - only a clicked Start starts a process
    from hub.pc_profile import active_store  # noqa: PLC0415 - registry read only when a Start is clicked

    # Fix: the server inherited this process's environment, which comes from VS Code and can hold a stale
    # OLLAMA_MODELS (an old folder the owner moved away from). Started with it, Ollama reads and writes the old
    # folder again. The saved (registry) OLLAMA_* values are put in first, the same values a fresh login would give.
    # The server's own output goes to a dated hub log (it went nowhere), so a failed start can be read.
    detach.start(argv, active_store.live_ollama_env(), log=detach.server_log(argv))
    return 0
