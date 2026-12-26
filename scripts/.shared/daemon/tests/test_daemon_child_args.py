"""Every queued job kind builds child arguments its real command parser accepts.

Why: ``runner.child_args`` appended ``--i-said-run-it`` to every bench kind, trial included, but the ``engines trial``
parser has no such option, so each trial job died with "unrecognized arguments" (exit 2). The old tests only compared
lists of strings. This test builds the child arguments of EVERY job kind the way the runner does (a click go-ahead,
the pause file) and parses them with the command's real argparse parser, so a flag the runner adds that a command
does not declare fails here. Parsing runs nothing: no model, no engine, no translation.
"""
from __future__ import annotations

import sys
from pathlib import Path

_SHARED = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(_SHARED / "i18n" / "tests"), str(_SHARED / "hub" / "tests")]
import _isolation  # noqa: E402,F401  (first: temp cache, owner go-ahead removed)
import _hub_env  # noqa: E402,F401  (after _isolation)

import argparse  # noqa: E402
import importlib.util  # noqa: E402
import unittest  # noqa: E402
from unittest import mock  # noqa: E402

from daemon import runner, schema  # noqa: E402

# One representative command per kind, shaped as the screens and the terminal queue it (runService.ts, cli_queue.py).
# ``commit`` is a git step of the extension, never a child command, so it has no row here and is named below.
SAMPLES: dict[str, list[str]] = {
    schema.KIND_TRANSLATE: ["run", "demo", "--locale", "de"],
    schema.KIND_REDO: ["redo", "run", "demo", "--engine", "qwen"],
    schema.KIND_COMPARE: ["bench_run", "--dry-run"],
    schema.KIND_SPEED_TEST: ["bench_speed", "--dry-run"],
    schema.KIND_TRIAL: ["engines", "trial", "--new", "qwen3.5:9b", "--format", "json"],
    schema.KIND_MEANING_CHECK: ["semantic_check", "--project", "demo", "--json"],
    schema.KIND_DOWNLOAD_MODEL: ["engines", "pull", "qwen3.5:9b"],
    schema.KIND_REMOVE_MODEL: ["engines", "remove", "qwen3.5:9b"],
    schema.KIND_INSTALL_ENGINE: ["llamacpp", "install"],
    schema.KIND_AFTER_RUN: ["after_run", "demo", "run-auto"],
    schema.KIND_CHANGE: ["levels", "approve", "demo", "--select", "rows.json"],
    schema.KIND_ADAPT: ["variants", "demo", "--adapt"],
}
# Further commands that share a kind with a sample above, so each command of a kind is parsed too.
MORE_SAMPLES: tuple[tuple[str, list[str]], ...] = (
    (schema.KIND_TRIAL, ["try", "demo", "--per-language", "20", "--json", "--partial"]),
)
# Kinds that never run a ``translate.py`` child.
NO_CHILD_COMMAND = frozenset({schema.KIND_COMMIT})
# Kinds the runner tells to stop at a pause file; only these may be given ``--pause-file``.
PAUSABLE = runner.PAUSABLE_KINDS


class Parsed(Exception):
    """Raised by the patched ``parse_args`` once the real parse succeeded, so ``main`` never runs the command."""


def load_command(file_name: str):
    """A ``commands/cmd_*.py`` module loaded by path (the folder is not a package)."""
    path = _SHARED / "commands" / file_name
    spec = importlib.util.spec_from_file_location(f"_child_args_{path.stem}", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def parse_with_real_parser(args: list[str]) -> None:
    """Parse ``args`` (command name first) with the command's own parser; argparse errors raise SystemExit."""
    name, rest = args[0], args[1:]
    if name in ("bench_run", "bench_speed"):
        # These two own a ``build_parser`` of their own.
        load_command(f"cmd_{name}.py").build_parser().parse_args(rest)
        return
    if name == "semantic_check":
        # Its parser lives inside ``main``: let the real parse run, then stop before the command does any work
        # (the owner-go check and the embedding come after parsing).
        import semantic_check  # noqa: PLC0415 - flat import from the i18n folder, as the command does

        real = argparse.ArgumentParser.parse_args

        def parse_then_stop(self, *a, **k):
            real(self, *a, **k)
            raise Parsed

        with mock.patch.object(argparse.ArgumentParser, "parse_args", parse_then_stop):
            try:
                semantic_check.main(rest)
            except Parsed:
                return
        raise AssertionError("semantic_check.main never parsed its arguments")
    # Everything else is a hub subcommand: the one parser ``translate.py`` builds for them.
    from hub import cli  # noqa: PLC0415

    cli.build_parser(cli.discover()).parse_args(args)


class ChildArgsParse(unittest.TestCase):
    """The arguments the runner gives a child are accepted by that child's parser, for every kind."""

    def test_every_child_kind_has_a_sample(self) -> None:
        """A new job kind without a sample fails here, so it cannot slip past the parse check."""
        self.assertEqual(set(SAMPLES) | NO_CHILD_COMMAND, set(schema.CHILD_KINDS))

    def test_every_kind_parses_with_the_runner_arguments(self) -> None:
        """Click consent is the case that adds the most to the line, so it is the one parsed."""
        for kind, command in (*SAMPLES.items(), *MORE_SAMPLES):
            with self.subTest(kind=kind):
                job = {"schema": schema.SCHEMA_V2, "kind": kind, "command": {"script": "translate", "args": command},
                       "consent": {"by": schema.CONSENT_CLICK}}
                pause = Path("pause.flag") if kind in PAUSABLE else None
                args = runner.child_args(job, pause)
                # Argparse exits with a usage error on an unknown option; that is the failure this guards.
                try:
                    parse_with_real_parser(args)
                except SystemExit as exc:
                    self.fail(f"{kind}: {args} refused by its parser (exit {exc.code})")

    def test_flag_only_where_the_command_declares_it(self) -> None:
        """The go-ahead flag reaches the two bench commands and nothing else (a trial must never carry it)."""
        for kind, command in (*SAMPLES.items(), *MORE_SAMPLES):
            with self.subTest(kind=kind):
                job = {"schema": schema.SCHEMA_V2, "kind": kind, "command": {"script": "translate", "args": command},
                       "consent": {"by": schema.CONSENT_CLICK}}
                has = runner.I_SAID_RUN_IT in runner.child_args(job, None)
                self.assertEqual(has, kind in (schema.KIND_COMPARE, schema.KIND_SPEED_TEST))

    def test_a_file_change_never_gets_the_model_go_ahead(self) -> None:
        """A clicked file change runs no model, so its child has no owner go-ahead; an adapt (a model job) does."""
        for kind, expected in ((schema.KIND_CHANGE, False), (schema.KIND_ADAPT, True)):
            job = {"schema": schema.SCHEMA_V2, "kind": kind, "consent": {"by": schema.CONSENT_CLICK},
                   "command": {"script": "translate", "args": SAMPLES[kind]}}
            self.assertEqual(runner.OWNER_GO_ENV in runner.job_env(job, {}), expected, kind)

    def test_no_go_no_flag(self) -> None:
        """A bench job without a click or terminal go-ahead never gets the flag (the gate stays intact)."""
        job = {"schema": schema.SCHEMA_V2, "kind": schema.KIND_COMPARE,
               "command": {"script": "translate", "args": ["bench_run", runner.I_SAID_RUN_IT]}, "consent": None}
        self.assertNotIn(runner.I_SAID_RUN_IT, runner.child_args(job, None))


if __name__ == "__main__":
    unittest.main()
