#!/usr/bin/env python3
"""translate: entry point for the hub's translation tools (validators, engines, models, benchmark, keys, hub CLI).

Run (from the repo root):
    py -3 scripts/translate.py                     numbered menu (interactive console only)
    py -3 scripts/translate.py <command> [args...]  run one command
    py -3 scripts/translate.py <command> --help     that command's own flags
    py -3 scripts/translate.py --help               list the commands

Every command keeps its own flags, gates and exit code: the arguments after
the command name reach it unchanged, and its exit code is this script's exit
code. Without an interactive stdin and with no arguments, the usage text is
printed and the script exits 2 instead of waiting for a menu choice.

The repo's own checks and tests are not here: they are ``scripts/build.py``.

Layout: ``scripts/`` holds this file, ``build.py`` and ``README.md``;
everything else lives in ``scripts/.shared/`` (Saropa ``.shared`` convention).
Commands with real code are files in ``scripts/.shared/commands/`` named
``cmd_<name>.py``; the ``cmd_`` prefix keeps them from shadowing a library
module of the same name (``verify_locales``, the stdlib ``test`` package)
should that folder ever land on ``sys.path``. Commands that only forwarded to
a library module are rows of the ``COMMANDS`` table below.

This script sets no environment variable and relaxes no gate: model, network
and translation actions still need the owner's per-run go-ahead
(``SAROPA_TRANSLATE_OWNER_GO=run-it``, see ``scripts/.shared/i18n/target_paths.py``),
and the translation run (``run``, alias ``translate``) checks it itself.
"""
from __future__ import annotations

import runpy
import sys
from dataclasses import dataclass
from pathlib import Path

# scripts/.shared goes on sys.path because a dot-prefixed folder is not an
# importable package name; library modules import flat from it (launch, hub).
SCRIPTS = Path(__file__).resolve().parent
SHARED = SCRIPTS / ".shared"
COMMANDS_DIR = SHARED / "commands"
MODELS_DIR = SHARED / "hub" / "models"
# Guarded so a second import (tests load this file as a module) does not
# stack duplicate entries in front of the path.
if str(SHARED) not in sys.path:
    sys.path.insert(0, str(SHARED))

from entry_console import split_args, stdin_is_console  # noqa: E402

# The name commands see as their program (argparse prints it in usage lines).
ENTRY = "translate.py"


@dataclass(frozen=True)
class Command:
    """One subcommand: how it runs and what the menu and usage text say about it.

    ``kind`` picks the runner: ``file`` runs ``scripts/.shared/commands/<target>``
    as ``__main__``; ``i18n`` runs ``scripts/.shared/i18n/<target>.py`` through
    ``launch.run_i18n``; ``models`` and ``storage`` call that library's ``main``;
    ``hub`` runs the ``hub.cli`` subcommand named ``target`` through
    ``hub.cli.main``.
    """

    name: str
    kind: str
    target: str
    summary: str
    gate: str
    # Key of the GROUPS heading this command is listed under.
    group: str
    # Other names that dispatch to this row (not listed in the menu).
    aliases: tuple[str, ...] = ()


# Menu and --help headings, in display order: (group key, heading). Every
# command names exactly one of these keys, and the COMMANDS table keeps each
# group's rows together in this order, so a menu number is still the row's
# position in COMMANDS (both enforced by test_entry_dispatch).
GROUPS: tuple[tuple[str, str], ...] = (
    ("checks", "Checks"),
    ("engines", "Engines and models"),
    ("benchmarks", "Benchmarks"),
    ("keys_setup", "Keys and setup"),
    ("projects", "Projects and audits"),
    ("writes", "Translation and writes"),
    ("hub", "Hub settings and daemon"),
)

# Single source of truth for the command names, groups, order, help text and
# gates; the menu, the usage text and the dispatcher all read this table.
COMMANDS: tuple[Command, ...] = (
    # --- checks: read-only checks of a target's or project's catalogs and config.
    Command("verify_locales", "i18n", "verify_locales",
            "Catalog audit of a target (stdlib, no network)", "target", "checks"),
    Command("check_locale_garbage", "i18n", "check_locale_garbage",
            "Garbage-value scan of a target's catalogs", "target", "checks"),
    # Translation readiness (the Translate screen's status line): proves each link of the Translate path (agent-session
    # gate, project scope, GPU lock, versions) without translating anything.
    Command("readiness", "hub", "readiness",
            "Check each link of the Translate path without translating: the agent-session gate, the project's queue name, "
            "the graphics card lock and the tool and extension versions",
            "read only: starts no model, opens no connection, writes nothing", "checks"),
    Command("bad_translations", "i18n", "bad_translations",
            "Mechanically wrong translations; --check, --purge", "target", "checks"),
    Command("coverage_report", "i18n", "coverage_report",
            "Per-locale coverage; --readme writes the target's README", "target", "checks"),
    Command("semantic_check", "i18n", "semantic_check",
            "Embedding-based meaning drift (Ollama bge-m3)", "owner go-ahead + target", "checks"),
    # WS09: the catalog gate, through hub.write.
    # Named catalog_check because "check" is the build.py step (repo checks).
    Command("catalog_check", "hub", "catalog_check",
            "Catalog gate: hard findings not in the baseline; --staged for pre-commit", "none; no model, no daemon",
            "checks"),
    Command("doctor", "hub", "doctor",
            "Config check of a project (WS06 rules); exits 1 on any finding", "none (read only)", "checks"),
    # The screens' one project check and their preview helper (contracts in docs/contracts/).
    Command("health", "hub", "health",
            "One check of a project: broken, missing and unused text as one result",
            "none; no model; writes only the tool's data folder", "checks"),
    Command("render", "hub", "render",
            "A translation with sample values for every plural form", "none (read only)", "checks"),
    # --- engines: engine status, the model table and where engines are stored.
    Command("qwen_status", "i18n", "qwen_engine",
            "Read-only Qwen/Ollama status and orphan report; starts and pulls nothing", "none", "engines"),
    Command("nllb_status", "i18n", "nllb_engine",
            "NLLB status; --setup/--probe download or load the model", "owner go-ahead for setup/probe",
            "engines"),
    Command("models", "models", "models_cli",
            "Model license table, learn, fetch-license (explicit network), choose, selection",
            "none; runs no model", "engines"),
    Command("profile_storage", "storage", "hub.storage",
            "Profile candidate folders; recommend where engines and the cache go", "none; moves nothing",
            "engines"),
    # plans/history/2026.12/2026.12.13/engine_upgrade.md: notice an old default model and upgrade it. status,
    # online and old-strings only read (online asks ollama.com with public tag
    # names); make-default and go-back write the model table choice; pull,
    # trial and remove need the owner's go-ahead for that run.
    Command("engines", "hub", "engines",
            "Engine upgrade: status, online check, pull, trial, make-default, go-back, remove, old-strings",
            "pull, trial and remove: owner go-ahead; make-default/go-back write the model choice; the rest read only",
            "engines"),
    # PLAN_qwen4_llamacpp_8gb.md: the hub's own llama.cpp server for @llama.cpp models. status reads only;
    # install and download go online and need the owner's go-ahead for that run.
    Command("llamacpp", "hub", "llamacpp",
            "llama.cpp runner (Qwen4-35B-A3B on 8 GB): status, install llama.cpp, download model files",
            "install and download: owner go-ahead; status read only",
            "engines"),
    # --- benchmarks: the E1 benchmark and its offline tools.
    Command("bench_run", "file", "cmd_bench_run.py",
            "Benchmark E1; --dry-run prints every request and contacts nothing",
            "real run: no agent env vars + --i-said-run-it + owner go-ahead", "benchmarks"),
    Command("bench_speed", "file", "cmd_bench_speed.py",
            "Speed settings: requests at once and texts per request on one model; --dry-run contacts nothing",
            "real run: no agent env vars + --i-said-run-it + owner go-ahead", "benchmarks"),
    Command("bench_blind_export", "file", "cmd_bench_blind_export.py",
            "Blind judge and native-review CSVs from a run folder", "none (offline)", "benchmarks"),
    Command("bench_report", "file", "cmd_bench_report.py",
            "Report against the E1 pass criteria", "none (offline)", "benchmarks"),
    Command("bench_rescore", "file", "cmd_bench_rescore.py",
            "Re-score a run folder with the hub validators (no model runs)", "none (offline)", "benchmarks"),
    # --- keys_setup: API keys and this PC's setup.
    # The former scripts/keys.py. A "file" command so its own hand parser sees
    # the raw arguments (argparse would echo a mistyped key) and its
    # SystemExit(main()) keeps the exit codes 0/1/2 unchanged.
    Command("keys", "file", "cmd_keys.py",
            "Engine API keys: list, set ENGINE (hidden prompt), delete ENGINE",
            "none; never prints a key", "keys_setup"),
    # The former scripts/pc_profile.py (WS18, contract C14). A "file" command
    # for the same reason as keys: its own argparse sees the raw arguments and
    # its sys.exit(main()) keeps the exit codes 0/1/2 unchanged.
    Command("pc_profile", "file", "cmd_pc_profile.py",
            "Read-only PC setup check: hardware, Ollama, model stores, gaps; --write saves profile.json",
            "none; never runs or contacts Ollama", "keys_setup"),
    # WS22 setup check. Its module became a hub.cli subcommand so it is
    # reachable here; check and fix --preview only read.
    Command("setup", "hub", "setup",
            "Setup check from the stored PC profile; fix ITEM --preview shows a change",
            "fix applies only after a typed yes on a console", "keys_setup"),
    # --- projects: registered projects, audits and their findings.
    # About every row of kind "hub" (they sit in several groups: checks,
    # keys_setup, projects, writes and hub): the hub CLI (WS07), formerly the
    # separate scripts/saropa_translate.py entry point. Every hub row is one
    # hub.cli subcommand module, placed in the group that fits what it does;
    # the dispatch test fails when a workstream adds a module to hub/cli/
    # without a row here. Hub rows are read only except
    # settings set (hub settings files), set, run, restore --apply and redo run/restore (catalog
    # values through commit_value), keyscan remove (after a typed yes, WS23),
    # levels --apply, variants, projects add/approve/revoke (the registry) and
    # setup fix (changes the PC only
    # after a typed "yes" on a console, WS22).
    Command("status", "hub", "status",
            "Hub status: registered projects and the last audit; progress: the history; changes nothing",
            "none (read only)",
            "projects"),
    # Registers a project: writes the hub registry and keeps detected settings in the
    # hub data folder (never in the project, which is not approved yet). Catalogs are never touched.
    Command("projects", "hub", "projects",
            "Register projects: add PATH... writes the registry and a first hub config; list; approve, revoke",
            "add writes the registry and the hub data folder only; approve is the owner's (typed yes)",
            "projects"),
    Command("audit", "hub", "audit",
            "Read-only audit of a project; writes the C5 audit JSON", "none; no model, no daemon", "projects"),
    Command("scan", "hub", "scan",
            "On-demand scan of a project's values", "none; no model, no daemon", "projects"),
    Command("findings", "hub", "findings",
            "List audit findings and the QA queue; qa-close closes reports whose checks pass",
            "qa-close writes bugs/qa_queue/qa_status.json only; never a report or a project", "projects"),
    # The tool's own per-project issue database (docs/contracts/issues.v1.md).
    Command("issues", "hub", "issues",
            "The issues the tool keeps per project: list, sync, add, note, close",
            "writes only the tool's data folder (issues/issues.db); never a project", "projects"),
    # WS08: reports from an audit file; writes report files into --out only.
    Command("report", "hub", "report",
            "Report from an audit file: html, md, csv or json", "none; writes into --out only", "projects"),
    # The Problems screen's "Export for AI": every problem with its fix or why none (problems-export.v1).
    Command("problems_export", "hub", "problems_export",
            "Every translation problem of a project in one file for an AI, with fixes and instructions",
            "none; no model; writes only the export file, never a translation file", "projects"),
    # "Brief for AI Tool": per-language, per-group briefs for an AI coding tool, then a check of what it changed (handover.v1).
    Command("handover", "hub", "handover",
            "Briefs for an AI coding tool: plan, make (backs up the listed files first), check the result, list",
            "none; no model; writes only the tool's own data and backup folders, never a translation file", "projects"),
    # Failed translations as a report for an AI or a person, made after every check (failed-translations.v1).
    Command("failed_report", "hub", "failed_report",
            "The failed translations of a project as a report for an AI or a translator",
            "none; no model; writes only the report in the tool's data folder, never the project", "projects"),
    # A website's page texts and pages (saropa.com migration): extract catalogs, build localized pages, gate, sitemap,
    # generators, scope and the German test run (hands over its command; never starts a translation).
    Command("site", "hub", "site",
            "Website pages: extract page texts, build localized pages, publish gate, sitemap, generators, scope, test run",
            "none; no model; --apply writes the site's own pages and catalogs in an approved project", "projects"),
    Command("keyscan", "hub", "keyscan",
            "Two-way key scan of a project; remove unused keys after a preview",
            "remove writes through C6 after a typed yes", "projects"),
    # WS07 task 8: quality levels (C12). list and dry runs are read only;
    # --apply writes level history (and clear removes values through
    # commit_value) in registered projects whose migration is approved.
    Command("levels", "hub", "levels",
            "Quality level per string: list, queue, clear, approve, reject, block, unblock, detect, preview",
            "dry run unless --apply; --apply needs an approved project", "projects"),
    Command("projconf", "hub", "projconf",
            "Translation settings of a project: show, change, save",
            "change writes the tool's data folder; save --apply needs an approved project", "projects"),
    # UI plan 9.6 (work item 18): the project's own steps after a translation run. Steps run only
    # after the owner enables them on this PC; enable and run need a confirm click or a typed yes.
    Command("after_run", "hub", "after_run",
            "The project's own steps after a translation run: list, enable, run automatically, run now",
            "enable/run: owner's click or typed yes, never an agent; runs only steps enabled on this PC",
            "projects"),
    Command("lookup", "hub", "lookup",
            "One text in every language of a project, for hover in code", "none (read only)", "projects"),
    # Plan Phase 7, Decision 8: brand-word suggestions from the English texts; accept and reject write only the hub's
    # own decision file. Runs no model.
    Command("brands", "hub", "brands",
            "Brand and do-not-translate words: suggest from the English texts, accept, reject",
            "suggest is read only; accept and reject write the tool's data folder only", "projects"),
    # --- writes: commands that write translated values.
    # WS10: translate through the model (the plan's "run"); the disabled legacy
    # port that held the name is retired. "translate" stays as an alias. --dry-run
    # prints the estimate and every request and contacts nothing; a real run
    # needs the owner's go-ahead.
    # Owner plan: a few texts in every language, nothing saved, one verdict per language.
    Command("try", "hub", "try",
            "Try a few texts in every language of a project and report a verdict per language; nothing is saved",
            "a model run: owner go-ahead for this run (exit 7 without it); writes nothing", "writes"),
    Command("run", "hub", "run",
            "Translate a project's strings: estimate first, then the model; --dry-run contacts nothing",
            "real run: approved project + owner go-ahead, no agent env vars; writes through commit_value with a backup",
            "writes", ("translate",)),
    # Find translations made by older engines (hub records and the old caches,
    # read only), redo them in place through the run above, review old against
    # new. find, check, preview and review only read.
    Command("redo", "hub", "redo",
            "Old translations: find by engine, check the old generator, preview, redo, review, keep, restore",
            "run: owner go-ahead + approved project; restore and keep after a preview; the rest read only",
            "writes"),
    # Staged translation (docs/contracts/holding.v1.md): every engine answer is stored before it is
    # written; this shows what waits or is held, saves what a stopped run left, or sets a damaged file aside.
    Command("holding", "hub", "holding",
            "Translated texts waiting to be saved or held back: status, --write saves them, --set-aside",
            "no model; --write needs an approved project and keeps a backup; --set-aside only renames the "
            "tool's own file; the status is read only", "writes"),
    # WS09: the manual write, through hub.write.
    Command("set", "hub", "set",
            "Write one value by hand through commit_value; damaged values are refused",
            "writes one catalog value, with a backup, into an approved project", "writes"),
    # WS09 item 13 (plan 8.5): undo a run from its backup, through hub.write.
    Command("restore", "hub", "restore",
            "Undo a run: old values back from its backup; list, preview, then --apply",
            "--apply writes through commit_value, with a backup, into an approved project; the rest read only",
            "writes"),
    # Manual override files (plan 7.6) come in as "manual" values through C6.
    Command("import_overrides", "hub", "import_overrides",
            "Import a manual override file as manual values; --dry-run writes nothing",
            "writes catalog values through commit_value, with a backup, into an approved project", "writes", ("import",)),
    # Local rebuild of the ARB manifest; publishing stays with the project.
    Command("manifest", "hub", "manifest",
            "Rebuild the ARB translation manifest locally; --check reports a stale one",
            "writes manifest.json only, into an approved project; uploads nothing", "writes"),
    # WS24: en-GB, en-AU, en-NZ, en-IE and en-CA from US English by fixed
    # spelling rules (no model), written through commit_value.
    Command("variants", "hub", "variants",
            "Make English variants and regional varieties of other languages from their base by rules; --dry-run reports only",
            "writes variant values through commit_value, with a backup, into an approved project; no model", "writes"),
    # WS27 task 13 (Design 8a): the side-by-side preview of what variants would write. Read only: it
    # builds the same plan and never writes, runs no model and needs no go-ahead or approval.
    Command("variety_preview", "hub", "variety_preview",
            "Regional varieties side by side: base text, current text and result per text; writes nothing",
            "none (read only); no model", "writes"),
    Command("repair", "hub", "repair",
            "Safe repairs of broken translations: --preview, then --apply",
            "--apply writes through commit_value, with a backup, into an approved project; no model", "writes"),
    # Cuts only the removed plural form out of each language file, so nothing else in the file changes.
    Command("plural_forms", "hub", "plural_forms",
            "Remove Flutter plural forms that replace each other: --preview, then --apply",
            "--apply writes language files, with a backup, into an approved project; no model", "writes"),
    # Owner bug report (contacts): a language file that lists one text twice cannot be read, and the run skips that
    # language. This fixes the file: one copy kept where the copies agree, all removed (translated again) where not.
    # Owner ruling: keep the newest backups of each project (default 5) and remove older ones; the same pass also runs
    # by itself after each backup. This is the manual pass: without --apply it only lists what would go.
    Command("backups", "hub", "backups",
            "Keep the newest backups of each project and remove older ones; without --apply nothing is removed",
            "--apply removes whole older backup folders the tool made, never the newest; no model", "writes"),
    # Owner request: the check and format pass of the language files, started by hand from Setup > Languages (Format
    # Files). Formats even when the automatic setting is off; the same gates, backup and Undo as the post-run pass.
    Command("format_json", "hub", "format_json",
            "Check and format the JSON language files now; --check-only writes nothing",
            "writes the project's language files, with a backup, into an approved project; never the English file; no model",
            "writes"),
    Command("duplicate_keys", "hub", "duplicate_keys",
            "Remove duplicate texts from one language file; without --apply nothing is written",
            "--apply writes one language file, with a backup, into an approved project; never the English file; no model",
            "writes"),
    # Owner bug report (contacts): a language file left with git conflict markers cannot be read. This keeps one side
    # of each conflict by rule and lists what a person must still decide; the git merge itself stays the person's.
    Command("resolve_conflict", "hub", "resolve_conflict",
            "Resolve git conflict markers in one language file; without --apply nothing is written",
            "--apply writes one language file, with a backup, into an approved project; never the English file; no model",
            "writes"),
    Command("guard", "hub", "guard",
            "The check before every commit of a project: status, install, remove",
            "install and remove write a git hook in an approved project", "writes"),
    # Gap #6: the project's own checks (hardcoded text, download address) run together; accept saves today's counts.
    Command("gates", "hub", "gates",
            "The project's own checks run together: hardcoded text and download addresses",
            "run only reads; accept writes the accepted counts into the hub's folder of an approved project", "writes"),
    # Gap #10: one-time imports from an old project's data files (read only there) into the hub's data.
    Command("legacy_import", "hub", "legacy_import",
            "Bring an old project's known-bad list, corrections, glossary, brand names and allowed lists into the hub: list, preview, apply",
            "list and preview write nothing; apply writes the settings copy (backed up, undoable) and, in an approved project, its known-bad list; the old project is never changed; no model",
            "writes"),
    # --- hub: hub-wide settings and the background daemon.
    Command("settings", "hub", "settings",
            "Hub settings: show, set, history (C15)", "set writes hub settings files only", "hub"),
    # WS11: the background daemon and its live dashboard (loopback only, D27).
    Command("daemon", "file", "cmd_daemon.py",
            "Background daemon: serve (live dashboard on 127.0.0.1), open, status",
            "jobs run only from an owner record (D1); refuses in an agent session", "hub"),
    # WS25: the MCP server for LLM agents (stdio only, no port). What an agent may
    # do is the user's agents.access setting (D36); it never starts a model itself.
    Command("mcp", "hub", "mcp",
            "MCP server for LLM agents on stdio; --list-tools shows what the access setting allows",
            "agents.access setting (D36); runs no model, opens no port; act tools write through commit_value",
            "hub"),
)
BY_NAME = {cmd.name: cmd for cmd in COMMANDS}
# Aliases dispatch to their row; a name is never both a command and an alias.
BY_NAME.update({alias: cmd for cmd in COMMANDS for alias in cmd.aliases if alias not in BY_NAME})

# Options of the hub CLI's own parser, which it accepts only before the
# subcommand name. translate.py takes the command name first, so these are
# moved in front of it (see hub_argv) to keep them usable.
HUB_GLOBAL_OPTIONS = ("--settings-dir", "--ui-locale")

# Exit code for a usage error (unknown command, no command without a console),
# the same code argparse uses for bad flags.
USAGE_ERROR = 2


def grouped() -> list[tuple[str, list[tuple[int, Command]]]]:
    """(heading, [(menu number, command), ...]) per group, in GROUPS order.

    The menu number is the row's position in COMMANDS counted from 1, so
    pick-by-number stays a plain index into the table; the test that keeps
    each group's rows together in GROUPS order makes the numbers run 1..N
    down the screen.
    """
    out: list[tuple[str, list[tuple[int, Command]]]] = []
    for key, heading in GROUPS:
        rows = [(number, cmd) for number, cmd in enumerate(COMMANDS, start=1) if cmd.group == key]
        # A group with no rows would print an empty heading; skip it.
        if rows:
            out.append((heading, rows))
    return out


def usage() -> str:
    """Usage text built from the COMMANDS table and GROUPS, so it never drifts from the dispatcher."""
    width = max(len(cmd.name) for cmd in COMMANDS)
    lines = [
        f"usage: {ENTRY} [<command> [args...]]",
        "",
        "With no command on an interactive console, a numbered menu opens.",
        f"'{ENTRY} <command> --help' shows that command's own flags.",
        "Repo checks and tests: scripts/build.py.",
    ]
    # One heading per group, the commands under it in table order.
    for heading, rows in grouped():
        lines += ["", f"{heading}:"]
        lines += [f"  {cmd.name.ljust(width)}  {cmd.summary} [gate: {cmd.gate}]"
                  + (f" (also: {', '.join(cmd.aliases)})" if cmd.aliases else "") for _number, cmd in rows]
    return "\n".join(lines)


def hub_argv(name: str, args: list[str]) -> list[str]:
    """The hub CLI command line for ``translate.py <name> args``.

    The hub parser takes ``--settings-dir`` and ``--ui-locale`` only before
    the subcommand, but on translate.py they can only come after the command
    name. Both spellings (``--opt VALUE`` and ``--opt=VALUE``) are moved in
    front of ``name``; every other argument keeps its order.
    """
    front: list[str] = []
    rest: list[str] = []
    i = 0
    while i < len(args):
        arg = args[i]
        # "--opt VALUE": move the pair. A trailing "--opt" without a value is
        # left after the subcommand, where argparse reports it as an
        # unrecognized argument. Moving it in front would be worse: the
        # subcommand name would then be read as its value.
        if arg in HUB_GLOBAL_OPTIONS and i + 1 < len(args):
            front += [arg, args[i + 1]]
            i += 2
            continue
        # "--opt=VALUE" is one argument.
        if arg.split("=", 1)[0] in HUB_GLOBAL_OPTIONS and "=" in arg:
            front.append(arg)
        else:
            rest.append(arg)
        i += 1
    return [*front, name, *rest]


def run_command(cmd: Command, args: list[str]) -> int:
    """Run one command with ``args`` as its command line; returns its exit code.

    ``sys.argv`` is rebuilt as if the command had been started on its own, so
    its argparse sees exactly ``args``. (``runpy`` points ``argv[0]`` at the
    command file while it runs, so the argparse commands set ``prog`` themselves
    to show ``translate.py <command>`` in their usage lines.)
    A ``SystemExit`` raised by a ``file`` command propagates unchanged, which
    keeps its exit code and any message it exits with exactly as before the move.
    """
    sys.argv = [f"{ENTRY} {cmd.name}", *args]
    # Commands with real code: run the file as __main__, the way the old
    # scripts/<name>.py ran when started directly.
    if cmd.kind == "file":
        runpy.run_path(str(COMMANDS_DIR / cmd.target), run_name="__main__")
        return 0
    # Thin forwarders to an i18n module: launch.run_i18n resets argv[0] to the
    # module's path and returns the module's exit code, as the old wrappers did.
    if cmd.kind == "i18n":
        # Imported here, not at the top, so a command loads only what it uses.
        from launch import run_i18n  # noqa: PLC0415

        return run_i18n(cmd.target)
    # The models CLI imports its siblings flat, so its own folder goes on sys.path.
    if cmd.kind == "models":
        if str(MODELS_DIR) not in sys.path:
            sys.path.insert(0, str(MODELS_DIR))
        from models_cli import main as models_main  # noqa: PLC0415

        return models_main(args)
    # The storage profiler is a hub library module with its own main(argv).
    if cmd.kind == "storage":
        from hub import storage  # noqa: PLC0415

        return storage.main(args)
    # Hub CLI subcommands: hub.cli.main parses, sets the UI language and runs
    # the module, as the former scripts/saropa_translate.py did. Its argparse
    # SystemExit (usage error 2, --help 0) propagates unchanged.
    if cmd.kind == "hub":
        from hub import cli as hub_cli  # noqa: PLC0415

        return hub_cli.main(hub_argv(cmd.target, args))
    # Only reachable when a table row names a kind with no runner: a bug here.
    raise ValueError(f"command {cmd.name!r} has unknown kind {cmd.kind!r}")


def menu() -> int:
    """Numbered menu under group headings: pick a command, type its arguments, run it once, exit with its code."""
    print("translate.py commands:")
    width = len(str(len(COMMANDS)))
    # Headings group the rows; the numbers are the table positions (see grouped).
    for heading, rows in grouped():
        print(f"\n{heading}:")
        for number, cmd in rows:
            print(f"  {str(number).rjust(width)}. {cmd.name}  {cmd.summary} [gate: {cmd.gate}]")
    # Loop until a valid choice or a quit; a typo should not end the session.
    while True:
        try:
            choice = input(f"Choose 1-{len(COMMANDS)} or a name (blank or q to quit): ").strip()
        except (EOFError, KeyboardInterrupt):
            # Ctrl+Z / Ctrl+C at the prompt: say so rather than end silently.
            print("\nNo command run.")
            return 0
        if choice in ("", "q", "Q"):
            print("No command run.")
            return 0
        # Accept a command name (or alias) as well as its number.
        if choice in BY_NAME:
            cmd = BY_NAME[choice]
            break
        if choice.isdigit() and 1 <= int(choice) <= len(COMMANDS):
            cmd = COMMANDS[int(choice) - 1]
            break
        print(f"Not a choice: {choice!r}.")
    try:
        line = input(f"Arguments for {cmd.name} (blank for none, --help for its flags): ")
    except (EOFError, KeyboardInterrupt):
        print("\nNo command run.")
        return 0
    try:
        args = split_args(line)
    except ValueError as exc:
        # An unclosed quote: report it instead of guessing what was meant.
        # The typed line is not repeated: it may hold a key.
        print(f"Could not read the arguments: {exc}. No command run.", file=sys.stderr)
        return USAGE_ERROR
    print(echo_line(cmd, args), flush=True)
    return run_command(cmd, args)


def echo_line(cmd: Command, args: list[str]) -> str:
    """The menu's "Running:" line: the command name and how many arguments, never their text.

    Fix: the menu echoed the typed arguments verbatim, so a key typed into
    them (for ``keys`` above all, whose own parser refuses such an argument
    without repeating it) was printed in the clear. Redacting key-shaped
    tokens still let a short or unusual key through, and quoting the echo
    for a paste depended on the shell (PowerShell expands ``$`` and
    backticks that ``cmd`` does not). No argument text is printed at all:
    nothing typed can leak, and nothing depends on shell quoting.
    """
    # Name only: the arguments were just typed and are still on the screen.
    if not args:
        return f"Running: {ENTRY} {cmd.name}"
    noun = "argument" if len(args) == 1 else "arguments"
    return f"Running: {ENTRY} {cmd.name} with {len(args)} {noun} (not repeated here)"


def main(argv: list[str] | None = None) -> int:
    """Dispatch ``argv`` (default: the real command line) to a command or the menu."""
    argv = sys.argv[1:] if argv is None else list(argv)
    if not argv:
        # No command: the menu needs a person at a console. A pipe, a scheduler
        # or a CI job would block forever on input(), so print usage and stop.
        if not stdin_is_console():
            print(usage(), file=sys.stderr)
            return USAGE_ERROR
        return menu()
    name, rest = argv[0], argv[1:]
    # Help for the entry point itself; "<command> --help" goes to the command.
    if name in ("-h", "--help", "help"):
        print(usage())
        return 0
    cmd = BY_NAME.get(name)
    if cmd is None:
        print(f"{ENTRY}: unknown command {name!r}\n\n{usage()}", file=sys.stderr)
        return USAGE_ERROR
    # Activity plan Step 9: a job-kind command (a translation, a download...) joins the background helper's line and
    # the terminal follows it; --no-queue and --detach are read there and never reach the command.
    queued, rest = queue_or_run(name, rest)
    if queued is not None:
        return queued
    # A command that lets an exception escape still tells the screens why: hub.crash writes the cause line, the
    # full traceback to errors.log, a JSON error document for --json commands, and exits 70 (EXIT_CRASH) instead of
    # leaving a bare traceback. Imported here so the usage text and menu stay free of the library.
    from hub import crash  # noqa: PLC0415

    # Every command typed here leaves a dated log of what it printed and ends with "Log: <path>" on stderr
    # (entry_log); the extension's and the helper's own runs keep their own logs and are left alone.
    import entry_log  # noqa: PLC0415

    return entry_log.run_logged(name, rest, lambda: crash.run_guarded(lambda: run_command(cmd, rest), rest, command=name))


def queue_or_run(name: str, rest: list[str]) -> tuple[int | None, list[str]]:
    """Put a job-kind command in the helper's line (daemon/cli_queue.py): its exit code, or None to run it here."""
    from daemon import cli_queue  # noqa: PLC0415 - loaded on use, so other commands stay free of the daemon
    from hub.settings import paths  # noqa: PLC0415

    return cli_queue.route(name, rest, hub_root=paths.hub_root(None), scripts=SCRIPTS)


if __name__ == "__main__":
    raise SystemExit(main())
