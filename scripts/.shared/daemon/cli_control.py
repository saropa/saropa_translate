"""Headless control of the running helper: ``daemon jobs``, ``daemon logs``, ``daemon proposals``.

Why: every job control and proposal decision the dashboard and the extension offer is an action of the helper's
loopback API (``api.ACTIONS``), and the helper's logs are files the dashboard lists. This module puts the same
functions on the command line, so the whole hub can be driven and tested without a window.

Talking to the helper goes through ``cli_queue.HelperClient`` (the session file's port and token, loopback only), which
tests replace by a fake with the same ``status`` / ``act`` / ``view`` methods. Nothing here starts a helper and nothing
here queues a translation: a command that finds no helper says so and exits ``EXIT_NOT_RUNNING``.

Exit codes (stable, shared by every command here):

* 0 ``EXIT_OK``: done.
* 1 ``EXIT_FAILED``: the helper answered and refused, or its answer was unreadable.
* 2 ``EXIT_USAGE``: the command line was wrong (argparse also exits 2).
* 4 ``EXIT_NOT_RUNNING``: no helper answers (not running, too slow, or replaced meanwhile).
* 5 ``EXIT_NOT_FOUND``: no such job, proposal or log.
* 6 ``EXIT_NEEDS_YES``: an irreversible action was asked without ``--yes``; nothing was changed.
* 7 ``EXIT_NO_GO_AHEAD``: ``proposals accept`` from a shell without the owner's go-ahead (or from an agent session).
"""
from __future__ import annotations

import json
import os
import sys
import time
from collections.abc import Callable, Mapping
from pathlib import Path

from . import api, cli_queue, logs as daemon_logs, logs_view, service

# One exit-code table for every command: defined in hub/envelope.py, re-exported here under the same names.
from hub.envelope import (  # noqa: E402 - after the module docstring's imports, grouped with the table's users
    EXIT_FAILED, EXIT_NEEDS_YES, EXIT_NO_GO_AHEAD, EXIT_NOT_FOUND, EXIT_NOT_RUNNING, EXIT_OK, EXIT_USAGE,
)
from hub import envelope  # noqa: E402

# The top-level words this module owns under ``translate.py daemon``.
GROUPS = ("jobs", "logs", "proposals")
# Job actions that end a job for good: they need --yes. Force stop and pause are resumable, so they run at once.
IRREVERSIBLE = frozenset({"cancel", "cancel-stuck", "cancel-idle", "reject"})
# Subcommand -> the daemon action kind it sends (one name per action in ``api.ACTIONS``).
JOB_KINDS = {
    "pause": "jobs.pause", "resume": "jobs.resume", "cancel": "jobs.cancel", "kill": "jobs.kill",
    "set-priority": "jobs.priority", "run-now": "jobs.run_now", "reorder": "jobs.reorder",
    "cancel-stuck": "jobs.cancel_stuck", "cancel-idle": "jobs.cancel_idle", "resume-line": "jobs.resume_line",
}
# Help text keys per leaf, written out so every catalog key appears literally in code (the key checkers read it).
JOB_HELP = {
    "pause": "daemonctl.jobs.pause.help", "resume": "daemonctl.jobs.resume.help",
    "cancel": "daemonctl.jobs.cancel.help", "kill": "daemonctl.jobs.kill.help",
    "set-priority": "daemonctl.jobs.set_priority.help", "run-now": "daemonctl.jobs.run_now.help",
    "reorder": "daemonctl.jobs.reorder.help", "cancel-stuck": "daemonctl.jobs.cancel_stuck.help",
    "cancel-idle": "daemonctl.jobs.cancel_idle.help", "resume-line": "daemonctl.jobs.resume_line.help",
}
LOG_HELP = {"show": "daemonctl.logs.show.help", "helper": "daemonctl.logs.helper.help"}
PROPOSAL_HELP = {"accept": "daemonctl.proposals.accept.help", "reject": "daemonctl.proposals.reject.help"}
# The daemon's error code -> this command's exit code.
CODE_TO_EXIT = {api.ERR_NOT_FOUND: EXIT_NOT_FOUND, api.ERR_INVALID: EXIT_USAGE}
# How many bytes from the end of a log a tail reads (a log of hundreds of MB is never loaded whole).
TAIL_BYTES = 1024 * 1024
DEFAULT_LINES = 200
FOLLOW_SECONDS = 1.0


def _t(key: str, **fields: object) -> str:
    """The catalog text (loaded on use so importing this module stays cheap)."""
    from hub.l10n import t  # noqa: PLC0415

    return t(key, **fields)


def configure(sub) -> None:
    """Add the ``jobs``, ``logs`` and ``proposals`` groups to the ``daemon`` parser's subparsers *sub*."""

    def flag_json(p) -> None:
        # One machine-output switch on every leaf command.
        p.add_argument("--json", action="store_true", help=_t("daemonctl.opt.json"))

    jobs = sub.add_parser("jobs", help=_t("daemonctl.jobs.help")).add_subparsers(dest="job_action", required=True)
    listing = jobs.add_parser("list", help=_t("daemonctl.jobs.list.help"))
    listing.add_argument("--state", help=_t("daemonctl.opt.state"))
    flag_json(listing)
    show = jobs.add_parser("show", help=_t("daemonctl.jobs.show.help"))
    show.add_argument("job_id")
    flag_json(show)
    for name, kind in JOB_KINDS.items():
        leaf = jobs.add_parser(name, help=_t(JOB_HELP[name]))
        if kind not in ("jobs.cancel_idle", "jobs.resume_line"):
            leaf.add_argument("job_id")
        if name == "pause":
            leaf.add_argument("--after-language", action="store_true", help=_t("daemonctl.opt.after_language"))
        if name == "set-priority":
            leaf.add_argument("priority", type=int, help=_t("daemonctl.opt.priority"))
        if name == "reorder":
            leaf.add_argument("position", type=int, help=_t("daemonctl.opt.position"))
        if name in IRREVERSIBLE:
            leaf.add_argument("--yes", action="store_true", help=_t("daemonctl.opt.yes"))
        flag_json(leaf)

    logs = sub.add_parser("logs", help=_t("daemonctl.logs.help")).add_subparsers(dest="log_action", required=True)
    flag_json(logs.add_parser("list", help=_t("daemonctl.logs.list.help")))
    for name in ("show", "helper"):
        leaf = logs.add_parser(name, help=_t(LOG_HELP[name]))
        if name == "show":
            leaf.add_argument("job_id")
        leaf.add_argument("--lines", type=int, default=DEFAULT_LINES, help=_t("daemonctl.opt.lines"))
        leaf.add_argument("--follow", action="store_true", help=_t("daemonctl.opt.follow"))
        flag_json(leaf)

    props = sub.add_parser("proposals", help=_t("daemonctl.proposals.help")).add_subparsers(
        dest="proposal_action", required=True)
    flag_json(props.add_parser("list", help=_t("daemonctl.proposals.list.help")))
    for name in ("accept", "reject"):
        leaf = props.add_parser(name, help=_t(PROPOSAL_HELP[name]))
        leaf.add_argument("request_id")
        if name in IRREVERSIBLE:
            leaf.add_argument("--yes", action="store_true", help=_t("daemonctl.opt.yes"))
        flag_json(leaf)


class Reporter:
    """Prints results and failures as text or as one JSON document, and remembers nothing else."""

    def __init__(self, as_json: bool, out: Callable[[str], None], err: Callable[[str], None], command: str = "daemon"):
        self.as_json = as_json
        self.out = out
        self.err = err
        # The name the envelope carries (``daemon jobs list``).
        self.command = command

    def done(self, document: Mapping, text: str) -> int:
        """A success: the JSON document, or the plain sentence."""
        # JSON mode prints the document alone, so a script can parse stdout whole. ``flat`` keeps the fields at
        # the top level where the extension and scripts already read them; ``data`` is the same content.
        self.out(envelope.dumps(envelope.success(self.command, document, flat=True)) if self.as_json else text)
        return EXIT_OK

    def fail(self, code: int, what: str, why: str, todo: str, paths: list[Path | str] | None = None) -> int:
        """A failure in plain words: what failed, why, what to do, and the absolute paths involved."""
        shown = [str(Path(p).resolve()) for p in paths or []]
        if self.as_json:
            # ``todo`` stays beside the common ``fix`` for consumers written before the shared envelope.
            self.out(envelope.dumps(envelope.failure(self.command, code, what, why, todo, shown, legacy_todo=True)))
        else:
            self.err(" ".join(part for part in (what, why, todo) if part))
            for path in shown:
                self.err(path)
        return code


def _unreachable(rep: Reporter, root: Path, failure: str | None) -> int:
    """No helper answered: say which of the four causes it was, and what to do (never "not running" for a slow one)."""
    folder = service.daemon_folder(root)
    session = folder / service.SESSION
    journal = folder / service.JOURNAL
    why = {
        cli_queue.FAIL_NO_ANSWER: _t("daemonctl.err.no_answer", seconds=cli_queue.REQUEST_SECONDS),
        cli_queue.FAIL_REPLACED: _t("daemonctl.err.replaced"),
        cli_queue.FAIL_UNREADABLE: _t("daemonctl.err.unreadable"),
    }.get(failure or "", _t("daemonctl.err.not_running"))
    todo = (_t("daemonctl.todo.check_journal") if failure in (cli_queue.FAIL_NO_ANSWER, cli_queue.FAIL_REPLACED)
            else _t("daemonctl.todo.start_helper"))
    return rep.fail(EXIT_NOT_RUNNING, _t("daemonctl.err.what_unreachable"), why, todo,
                    [journal if failure in (cli_queue.FAIL_NO_ANSWER, cli_queue.FAIL_REPLACED) else session])


def _refused(rep: Reporter, answer: Mapping, what: str) -> int:
    """The helper answered with ``ok: false``: its own problems are the reason; its code picks the exit code."""
    error = answer.get("error") if isinstance(answer.get("error"), Mapping) else {}
    code = CODE_TO_EXIT.get(str(error.get("code")), EXIT_FAILED)
    problems = "; ".join(str(p) for p in (error.get("problems") or [])) or _t("daemonctl.err.no_reason")
    todo = (_t("daemonctl.todo.list_jobs") if code == EXIT_NOT_FOUND else
            _t("daemonctl.todo.restart_helper") if error.get("code") == api.ERR_TOKEN else
            _t("daemonctl.todo.read_reason"))
    return rep.fail(code, what, problems, todo)


def _failed(answer: Mapping) -> bool:
    """True when *answer* is a failure envelope.

    The helper answers a success with the bare result (``server._action``) and a failure with the envelope
    ``{"ok": false, "error": {...}}``; an ``ok: true`` envelope (the documented form) is accepted as a success too.
    """
    return answer.get("ok") is False or ("error" in answer and "ok" in answer and not answer.get("ok"))


def _result_of(answer: Mapping) -> dict:
    """The result of a successful answer, whichever of the two shapes it came in."""
    inner = answer.get("result") if answer.get("ok") is True and isinstance(answer.get("result"), Mapping) else answer
    return dict(inner)


def _jobs_of(status: Mapping | None) -> list[dict]:
    """The job rows of a status document, as plain dicts."""
    return [dict(j) for j in (status or {}).get("jobs") or [] if isinstance(j, Mapping)]


def _need_yes(rep: Reporter, args, name: str) -> int | None:
    """An irreversible action without --yes changes nothing and exits ``EXIT_NEEDS_YES``; None when it may go on."""
    if name in IRREVERSIBLE and not getattr(args, "yes", False):
        return rep.fail(EXIT_NEEDS_YES, _t("daemonctl.err.what_needs_yes", action=name),
                        _t("daemonctl.err.why_needs_yes"), _t("daemonctl.todo.add_yes", action=name))
    return None


def _job_text(job: Mapping) -> str:
    """One job as a line: id, state, project, languages, progress."""
    return _t("daemonctl.jobs.line", job=job.get("job_id", ""), state=job.get("state", ""),
              project=job.get("project") or "-", locales=",".join(job.get("locales") or []) or "-",
              done=job.get("done", 0), total=job.get("total", 0), priority=job.get("priority", 0))


def run_jobs(args, root: Path, client, rep: Reporter) -> int:
    """``daemon jobs ...``: list and show read the status; the rest send one action and report the answer."""
    action = args.job_action
    if action in ("list", "show"):
        status = client.status()
        if status is None:
            return _unreachable(rep, root, getattr(client, "failure", None))
        rows = _jobs_of(status)
        if action == "list":
            if args.state:
                rows = [j for j in rows if j.get("state") == args.state]
            return rep.done({"jobs": rows}, "\n".join(_job_text(j) for j in rows) or _t("daemonctl.jobs.none"))
        job = next((j for j in rows if j.get("job_id") == args.job_id), None)
        if job is None:
            return rep.fail(EXIT_NOT_FOUND, _t("daemonctl.err.what_no_job", job=args.job_id),
                            _t("daemonctl.err.why_no_job"), _t("daemonctl.todo.list_jobs"))
        return rep.done({"job": job}, json.dumps(job, indent=2, ensure_ascii=False, default=str))
    # An irreversible action is refused before anything is sent.
    refusal = _need_yes(rep, args, action)
    if refusal is not None:
        return refusal
    body: dict = {"kind": JOB_KINDS[action]}
    for field in ("job_id", "priority", "position"):
        if hasattr(args, field):
            body[field] = getattr(args, field)
    if action == "pause" and args.after_language:
        body["after_language"] = True
    answer = client.act(body)
    if answer is None:
        return _unreachable(rep, root, getattr(client, "failure", None))
    if _failed(answer):
        return _refused(rep, answer, _t("daemonctl.err.what_action", action=action))
    result = _result_of(answer)
    text = _t("daemonctl.jobs.done", action=action, job=result.get("job_id", ""), state=result.get("state", "")) \
        if "job_id" in result else _t("daemonctl.jobs.done_all", action=action, result=json.dumps(result, default=str))
    return rep.done({"kind": body["kind"], "result": result}, text)


def tail_lines(path: Path, count: int) -> tuple[list[str], bool]:
    """The last *count* lines of *path* and whether earlier text was left out (only the last megabyte is read).

    Reads backwards in chunks and keeps the bytes of a line that straddles a chunk boundary until the next
    chunk is joined to it, so no line is dropped or split at a boundary. Only a line cut by the megabyte limit
    is discarded (its start is unknown).
    """
    if count <= 0:
        return [], path.stat().st_size > 0
    chunk = 64 * 1024
    with path.open("rb") as handle:
        size = handle.seek(0, 2)
        floor = max(0, size - TAIL_BYTES)
        pos = size
        buf = b""
        # Stop once more than *count* newlines are buffered (the extra one proves the first line is whole).
        while pos > floor and buf.count(b"\n") <= count:
            step = min(chunk, pos - floor)
            pos -= step
            handle.seek(pos)
            buf = handle.read(step) + buf
    lines = buf.decode("utf-8", errors="replace").splitlines()
    # A buffer that starts mid-file starts mid-line unless the byte before it is a newline; drop that partial line.
    partial_start = pos > 0
    if partial_start and lines:
        with path.open("rb") as handle:
            handle.seek(pos - 1)
            if handle.read(1) not in (b"\n", b"\r"):
                lines = lines[1:]
    kept = lines[-count:]
    return kept, pos > 0 or len(kept) < len(lines)


def _show_file(args, path: Path, rep: Reporter, sleep: Callable[[float], None], polls: int | None) -> int:
    """Print the tail of *path*; with ``--follow`` keep printing what is appended until interrupted."""
    if not path.is_file():
        return rep.fail(EXIT_NOT_FOUND, _t("daemonctl.err.what_no_log"), _t("daemonctl.err.why_no_log"),
                        _t("daemonctl.todo.list_logs"), [path])
    try:
        lines, truncated = tail_lines(path, max(0, args.lines))
    except OSError as exc:
        return rep.fail(EXIT_FAILED, _t("daemonctl.err.what_unreadable_log"), str(exc),
                        _t("daemonctl.todo.close_other_reader"), [path])
    if args.json:
        # --follow is text only: a JSON document is one answer, so it never streams.
        return rep.done({"path": str(path.resolve()), "lines": lines, "truncated": truncated}, "")
    for line in lines:
        rep.out(line)
    if not args.follow:
        return EXIT_OK
    offset = path.stat().st_size
    seen = 0
    try:
        # ``polls`` bounds the loop for tests; None follows until Ctrl-C.
        while polls is None or seen < polls:
            seen += 1
            sleep(FOLLOW_SECONDS)
            size = path.stat().st_size
            # A shorter file was replaced or rotated: read it from the start.
            offset = 0 if size < offset else offset
            if size > offset:
                with path.open("rb") as handle:
                    handle.seek(offset)
                    for line in handle.read().decode("utf-8", errors="replace").splitlines():
                        rep.out(line)
                offset = size
    except KeyboardInterrupt:
        # Ending a follow is the normal way out, not a failure.
        return EXIT_OK
    return EXIT_OK


def run_logs(args, root: Path, client, rep: Reporter, sleep: Callable[[float], None], polls: int | None) -> int:
    """``daemon logs ...``: the listing, a job's log (its path comes from the helper), or the helper's own record."""
    action = args.log_action
    if action == "list":
        view = logs_view.view(root)
        rows = view["logs"]
        text = "\n".join(_t("daemonctl.logs.line", id=r.get("id", ""), name=r.get("name", ""),
                            path=r.get("path", "")) for r in rows) or _t("daemonctl.logs.none")
        return rep.done({"folders": view["folders"], "logs": rows}, text)
    if action == "helper":
        # The helper's own JSON-lines record needs no running helper: it is a file.
        folder = Path(root) / daemon_logs.FOLDER
        newest = sorted(folder.glob("daemon-*.jsonl")) if folder.is_dir() else []
        if not newest:
            return rep.fail(EXIT_NOT_FOUND, _t("daemonctl.err.what_no_log"), _t("daemonctl.err.why_no_helper_log"),
                            _t("daemonctl.todo.start_helper"), [folder])
        return _show_file(args, newest[-1], rep, sleep, polls)
    status = client.status()
    if status is None:
        return _unreachable(rep, root, getattr(client, "failure", None))
    job = next((j for j in _jobs_of(status) if j.get("job_id") == args.job_id), None)
    if job is None:
        return rep.fail(EXIT_NOT_FOUND, _t("daemonctl.err.what_no_job", job=args.job_id),
                        _t("daemonctl.err.why_no_job"), _t("daemonctl.todo.list_jobs"))
    if not job.get("log"):
        return rep.fail(EXIT_NOT_FOUND, _t("daemonctl.err.what_no_log"), _t("daemonctl.err.why_job_no_log",
                        job=args.job_id, state=job.get("state", "")), _t("daemonctl.todo.wait_for_start"))
    return _show_file(args, Path(str(job["log"])), rep, sleep, polls)


def run_proposals(args, root: Path, client, rep: Reporter, environ: Mapping[str, str]) -> int:
    """``daemon proposals ...``: list what agents proposed, accept (approve) one, or reject one."""
    action = args.proposal_action
    if action != "list":
        refusal = _need_yes(rep, args, action)
        if refusal is not None:
            return refusal
    # Accepting carries the proposal out (it may queue a job), so a terminal needs the same go-ahead a job typed
    # there needs (``cli_queue.go_ahead``): the owner's variable and no agent variable. Read only, never set here.
    if action == "accept" and not cli_queue.go_ahead(environ):
        return rep.fail(EXIT_NO_GO_AHEAD, _t("daemonctl.err.what_needs_yes", action="accept"),
                        _t("daemonctl.err.why_no_go_ahead"), _t("daemonctl.todo.owner_go_ahead"))
    kind = {"list": "proposals.list", "accept": "proposals.approve", "reject": "proposals.reject"}[action]
    body = {"kind": kind, **({"request_id": args.request_id} if action != "list" else {})}
    answer = client.act(body)
    if answer is None:
        return _unreachable(rep, root, getattr(client, "failure", None))
    if _failed(answer):
        return _refused(rep, answer, _t("daemonctl.err.what_action", action=f"proposals {action}"))
    result = _result_of(answer)
    if action == "list":
        rows = list(result.get("proposals") or [])
        text = "\n".join(_t("daemonctl.proposals.line", id=r.get("request_id", ""), tool=r.get("tool", ""),
                            project=r.get("project") or "-", client=r.get("client") or "-") for r in rows) \
            or _t("daemonctl.proposals.none")
        return rep.done({"proposals": rows}, text)
    return rep.done({"kind": kind, "result": result}, _t("daemonctl.proposals.done", action=action,
                                                         request=args.request_id))


def run(args, root: Path, client=None, out: Callable[[str], None] = print,
        err: Callable[[str], None] | None = None, sleep: Callable[[float], None] = time.sleep,
        polls: int | None = None, environ: Mapping[str, str] | None = None) -> int:
    """Run one ``jobs``, ``logs`` or ``proposals`` command; returns its exit code.

    *client*, *out*, *err*, *sleep*, *polls* and *environ* are replaceable so tests run against a fake helper with no socket.
    """
    # The envelope's command name: ``daemon jobs list`` (the leaf word lives under a per-group dest).
    leaf = getattr(args, "job_action", None) or getattr(args, "log_action", None) or getattr(args, "proposal_action", "")
    rep = Reporter(bool(getattr(args, "json", False)), out, err or (lambda line: print(line, file=sys.stderr)),
                   f"daemon {args.action} {leaf}".strip())
    helper = client or cli_queue.HelperClient(root)
    if args.action == "jobs":
        return run_jobs(args, root, helper, rep)
    if args.action == "logs":
        return run_logs(args, root, helper, rep, sleep, polls)
    return run_proposals(args, root, helper, rep, os.environ if environ is None else environ)
