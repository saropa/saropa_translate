"""PC setup check (contract C14): profile this machine and list setup gaps. Read-only.

Usage::

    python scripts/translate.py pc_profile              # human summary and gaps (nothing saved)
    python scripts/translate.py pc_profile --json       # profile plus gaps as JSON on stdout
    python scripts/translate.py pc_profile --write      # also save profile.json outside the repo
    python scripts/translate.py pc_profile --show       # print the stored profile
    python scripts/translate.py pc_profile --gaps       # gaps only
    python scripts/translate.py pc_profile --live       # free GPU memory and RAM right now
    python scripts/translate.py pc_profile --live --json

Formerly ``scripts/pc_profile.py``; moved here so ``scripts/`` keeps only the
``translate.py`` and ``build.py`` entry points. ``translate.py`` runs this file
as ``__main__`` with the arguments after ``pc_profile`` unchanged, and the
``SystemExit`` from ``sys.exit(main())`` carries the exit code (0, 1 for an
error-severity gap, 2 for no stored profile or a usage error) out unchanged.
``--live`` exits 0, or 1 when a reading failed.

Why: the web and VS Code configuration screens read this output to show
what is installed and what to do. It never runs or contacts Ollama, never
loads or downloads a model and changes no setting. ``--write`` writes only
``profile.json`` in the per-user app data folder.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

# Library modules live in scripts/.shared, imported flat (repo layout).
# This file is scripts/.shared/commands/cmd_pc_profile.py, so .shared is
# parents[1] (the old scripts/pc_profile.py used parent / ".shared"). Guarded
# so a run through translate.py, which already added it, or a test that loads
# this file as a module does not stack duplicate path entries.
_SHARED = Path(__file__).resolve().parents[1]
if str(_SHARED) not in sys.path:
    sys.path.insert(0, str(_SHARED))

from hub.engines.gate import _target_paths  # noqa: E402
from hub.pc_profile import collect, gaps, live, loader, schema  # noqa: E402

GIB = 1024 ** 3


def _expected_models() -> list:
    """The selected model tag from the hub's stored choice (WS17), if any."""
    try:
        from hub.models import model_settings
        selection = model_settings.load_selection(model_settings.settings_dir())
    except (OSError, ValueError, ImportError):
        # No settings yet or unreadable: no model expectation.
        return []
    # Only a stored tag is an expectation; an empty selection is none.
    tag = (selection or {}).get("tag")
    return [tag] if tag else []


def _gib(value) -> str:
    """Bytes as GiB text, or '-' when unknown."""
    return "-" if not isinstance(value, int) else f"{value / GIB:.1f} GiB"


def human_summary(profile: dict) -> str:
    """Short plain-text summary of the profile for a terminal."""
    sys_, ram, gpu = profile["system"], profile["ram"], profile["gpu"]
    oll, oset, store = profile["ollama"], profile["ollama_settings"], profile["model_store"]
    lines = [f"System:   {sys_.get('cpu') or '-'} ({sys_.get('logical_processors') or '-'} "
             f"threads, {sys_.get('arch') or '-'})",
             f"RAM:      {_gib(ram.get('visible_total_bytes'))} total, "
             f"{_gib(ram.get('available_bytes'))} free now"
             + (" (unified with GPU)" if ram.get("unified_memory") else "")]
    for d in gpu.get("devices") or []:
        lines.append(f"GPU:      {d.get('name')} {d.get('vram_total_mib') or '-'} MiB"
                     f" (free now {d.get('vram_free_mib') or '-'} MiB)")
    # The policy line appears only for a PC whose GPU probe looked for it.
    if "sysmem_fallback" in gpu:
        overrides = "".join(f"; {k}={v}" for k, v in (gpu.get("sysmem_fallback_programs") or {}).items())
        # Programs whose own value could not be read are named, so "no override" is not assumed.
        overrides += "".join(f"; {p}=unread ({why})"
                             for p, why in (gpu.get("sysmem_fallback_unread") or {}).items())
        lines.append(f"Fallback: {gpu.get('sysmem_fallback') or 'unknown'}{overrides}"
                     f" {gpu.get('sysmem_fallback_error') or ''}".rstrip())
    # Module list is Windows only; a failed read says why.
    if "modules" in ram:
        sticks = ", ".join(f"{_gib(m.get('bytes'))} at {m.get('configured_mhz') or '-'} MHz"
                           for m in ram["modules"])
        lines.append(f"Modules:  {sticks or ram.get('modules_error') or 'none reported'}")
    # No GPU line at all would hide the fact; say it.
    if not gpu.get("devices"):
        lines.append(f"GPU:      none found {gpu.get('note') or gpu.get('error') or ''}".rstrip())
    lines.append(f"Python:   {profile['python'].get('version')}")
    lines.append(f"Ollama:   {'installed ' + str(oll.get('version') or '') if oll.get('installed') else 'not installed'}")
    app, server = oset.get("app") or {}, oset.get("server") or {}
    lines.append(f"Settings: expose={app.get('expose')}, context={app.get('context_length')}, "
                 f"host={server.get('OLLAMA_HOST', '-')}")
    lines.append(f"Store:    {store.get('active_path')}")
    for s in store.get("stores") or []:
        names = ", ".join(m["name"] for m in s.get("models") or []) or "no models"
        lines.append(f"  {'*' if s.get('active') else ' '} {s['path']}: "
                     f"{_gib(s.get('blob_bytes'))}; {names}")
    return "\n".join(lines)


def live_readings(resources) -> dict:
    """Free GPU memory and RAM measured now, as plain dicts (never the stored profile)."""
    return {"vram": [r.to_dict() for r in resources.free_vram()],
            "ram": resources.free_ram().to_dict()}


def live_text(readings: dict) -> str:
    """One line per reading; a failed read shows its reason."""
    lines = []
    for r in [*readings["vram"], readings["ram"]]:
        label = f"{r['kind'].upper()} {r['target']}"
        # A reading with an error has no trustworthy number to print.
        if r["error"]:
            lines.append(f"{label}: unknown ({r['error']})")
        else:
            lines.append(f"{label}: {_gib(r['free'])} free of {_gib(r['total'])}")
    return "\n".join(lines)


def gaps_text(found: list) -> str:
    """Gaps as plain text: id, severity, detail, what to do."""
    # A clean machine still gets a visible outcome.
    if not found:
        return "No setup gaps found."
    out = []
    for g in found:
        out.append(f"[{g['severity']}] {g['gap_id']}: {g['detail']}\n    What to do: {g['fix']}")
    return "\n".join(out)


def main(argv: list | None = None) -> int:
    """Entry point; returns 0, or 1 when an error-severity gap exists."""
    # prog names the translate.py command, as the other moved commands do:
    # runpy points argv[0] at this file, so argparse's default would print
    # "cmd_pc_profile.py" in usage lines. Flags and exit codes are unchanged.
    p = argparse.ArgumentParser(prog="translate.py pc_profile", description=__doc__.splitlines()[0])
    p.add_argument("--write", action="store_true", help="save profile.json outside the repository")
    p.add_argument("--show", action="store_true", help="print the stored profile and exit")
    p.add_argument("--gaps", action="store_true", help="print gaps only")
    p.add_argument("--json", action="store_true", help="JSON output for the configuration screens")
    p.add_argument("--live", action="store_true",
                   help="free GPU memory and RAM right now; no other probe, nothing saved")
    p.add_argument("--out", type=Path, default=None, help="profile path (default: per-user app data)")
    p.add_argument("--expect", action="append", default=None,
                   help="model tag the hub needs (repeatable; default: the stored selection)")
    args = p.parse_args(argv)
    # --live only measures free memory; silently ignoring these would mislead.
    if args.live and (args.write or args.show or args.gaps):
        p.error("--live cannot be combined with --write, --show or --gaps")
    # A cp1252 console must not crash on a non-ASCII path or GPU name (WS01 check.py fix).
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(errors="replace")
    ctx = collect.default_context()
    path = args.out or loader.default_profile_path(ctx.platform_name, ctx.env, ctx.home)

    # --live runs the two free-memory readers and nothing else.
    if args.live:
        readings = live_readings(live.SystemResources(ctx))
        print(json.dumps({"live": readings}, indent=2) if args.json else live_text(readings))
        failed = any(r["error"] for r in [*readings["vram"], readings["ram"]])
        return 1 if failed else 0

    # --show reads the stored file only; no probe runs.
    if args.show:
        stored = loader.load_profile(path)
        if stored is None:
            print(f"No stored profile at {path}. Run with --write first.")
            return 2
        print(json.dumps(stored, indent=2))
        return 0

    profile = collect.build_profile(ctx)
    found = gaps.find_gaps(profile, args.expect if args.expect is not None else _expected_models())
    problems = schema.validate(profile)
    # Saved only on request: a plain check leaves no file behind.
    if args.write:
        # A protected project is never written: the profile goes to the tool's reports folder.
        path = _target_paths().redirect_output(path)
        loader.save_profile(profile, path)
    if args.json:
        print(json.dumps({"profile": profile, "gaps": found, "schema_problems": problems,
                          "stale_fields": schema.stale_fields(profile),
                          "saved_to": str(path) if args.write else None}, indent=2))
    else:
        # --gaps skips the summary so a screen or script gets only the list.
        if not args.gaps:
            print(human_summary(profile))
            print()
        print(gaps_text(found))
        if problems:
            print("\nSchema problems: " + "; ".join(problems))
        if args.write:
            print(f"\nProfile saved: {path}")
    return 1 if any(g["severity"] == "error" for g in found) else 0


if __name__ == "__main__":
    sys.exit(main())
