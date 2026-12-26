"""The live server's backend: pages, strings, status and actions from the real hub (WS11 task 8).

Each dashboard action is answered with the call the hub already has for it,
so the dashboard does nothing the CLI could not:

| Action | Hub call |
|---|---|
| ``settings.change`` | ``hub.settings.apply_change`` (C15), actor ``dashboard`` |
| ``keys.set``, ``keys.delete`` | the C13 key store; the value is never echoed or logged |
| ``setup.apply`` | ``hub.setup.fixes.apply`` (C16) with ``confirmed_by="click"`` |
| ``levels.preview`` | ``hub.report.levels.preview`` over the live ``levels.v1`` document |
| ``levels.apply`` | planned with ``hub.audit.levels.plan``, then one ``change`` job per approved project (D30) running ``translate.py levels``; ``queue`` also queues translation jobs behind it (task 10, ``levels_jobs``) |
| ``keyscan.preview_remove``, ``keyscan.remove`` | ``hub.keyscan`` preview (WS23); the removal is a ``change`` job running ``translate.py keyscan remove`` |
| ``jobs.*`` | the daemon queue (``queue.py``) |
| ``jobs.queue_idle`` | ``idle_jobs.plan``: one idle job per opted-in project with missing texts (UI plan 9.2) |
| ``jobs.cancel_idle`` | cancel the unfinished jobs the idle switch queued (switch turned off) |
| ``proposals.*`` | agent proposals (WS25 ``hub.mcp.requests``): list, approve (a job proposal becomes an owner job with this click's record; other acts run through ``hub.mcp.tools``), reject |

A request from the page is a click by the person at this PC (the token
proves the page came from the daemon). That is the C16 and R31 "click"
confirmation and, for ``jobs.queue``, the D1 owner record with surface
``dashboard``; a daemon started from an agent session records the agent
variables, so its jobs are refused (``schema.check_owner``).
"""
from __future__ import annotations

import json
import logging
import os
import threading
from collections.abc import Callable, Mapping
from pathlib import Path

from . import api, idle_jobs, job_inputs, levels_jobs, schema
from . import clock as _clock
from . import queue as q
from .server import ActionError

# Fields of the page's level filters (hub.report.levels.FILTER_FIELDS).
_FILTER_TO_AUDIT = {"resource": "resources", "key": "keys", "locale": "locales", "level": "levels"}

# The refusal of a ``jobs.queue_idle`` that arrives while a check runs. The extension knows it by these exact
# words (idleRuns.ts IDLE_BUSY) and shows no error; an older extension shows them, so they are a plain sentence.
IDLE_BUSY = ("The background helper is already checking the projects for idle runs. "
             "Nothing to do: that check queues the jobs.")


def _agent_env() -> list[str]:
    """Agent variables in the daemon's own environment (``target_paths``' one list, via the engine gate)."""
    from hub.engines.gate import agent_variables  # noqa: PLC0415 - loaded on use
    return agent_variables(os.environ)


class HubBackend:
    """The real backend. *root* is the per-machine hub folder (``hub.settings.paths.hub_root``)."""

    def __init__(self, root: Path, queue: q.JobQueue, status: Callable[[], Mapping], *,
                 clock: _clock.Clock, key_store=None, agent_env: Callable[[], list[str]] = _agent_env,
                 cancel_stuck: Callable[[str], q.JobEntry] | None = None,
                 on_refused: Callable[[str, list], None] | None = None,
                 on_accepted: Callable[[Mapping, q.JobEntry, int], None] | None = None):
        """Bind the hub folder, the job queue and the status builder.

        *on_refused(kind, problems)* records a refused job (the service logs it to the daemon log and stderr).
        *on_accepted(action, entry, position)* records a job added to the line, so a client that lost the answer
        can be told from the log that the job is in the line.
        """
        self.on_accepted = on_accepted
        self.root = Path(root)
        self.on_refused = on_refused
        self.queue = queue
        self._status = status
        self.clock = clock
        self.key_store = key_store
        self.agent_env = agent_env
        # The version of the tool files this helper loaded, read once at start: the extension's Translation readiness
        # check compares it with the files it would start now, so a helper left running from an older tool folder is
        # named and restarted instead of failing jobs in a way no screen explains. Read here, not per status, because
        # a per-status read would show the files on disk now (already updated), never what this process runs.
        from hub.tool_info import tool_version  # noqa: PLC0415 - loaded on use
        self.hub_version = tool_version()
        # The service's conditional cancel; it alone holds the readings the condition needs.
        self.cancel_stuck = cancel_stuck
        # Two windows may ask for idle jobs at once (the server is threaded); one check at a time, and an ask
        # that finds one running is refused at once (``_jobs``), never queued behind it.
        self._idle_lock = threading.Lock()
        # Whether a check runs and how the last one ended, for the status document.
        self.idle_check = idle_jobs.CheckState()

    # ---- pages ---------------------------------------------------------

    def bundle(self) -> Mapping:
        """A live ``report-data.v1`` bundle from the latest audit and the current hub state."""
        from hub import report  # noqa: PLC0415 - the report package is heavy; loaded per request
        from hub.audit.run import latest_audit  # noqa: PLC0415
        from hub.settings import paths  # noqa: PLC0415

        path = latest_audit(paths.audits_folder(self.root))
        doc, error = None, None
        if path is not None:
            try:
                doc = json.loads(path.read_text(encoding="utf-8"))
            except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
                # A damaged audit shows the error state on its pages (WS08), never a blank page.
                error = type(exc).__name__
        extras = report.Extras(jobs=self._status(), levels=self.levels_doc(), profile=self._profile(),
                               setup_items=self._setup_items())
        extras.config = self._config(doc)
        extras.models = self._models(extras.config)
        if doc is None and error is None:
            doc = {"generated_at": None, "hub_version": "", "validator_version": "", "projects": []}
        return report.bundle.build(doc, mode=report.bundle.LIVE, extras=extras, audit_error=error)

    def _config(self, doc: Mapping | None) -> Mapping:
        """The configuration page model (same as ``translate.py report``)."""
        from hub import l10n, report, settings  # noqa: PLC0415
        findings = {p["name"]: p.get("config_findings", []) for p in (doc or {}).get("projects", [])}
        try:
            view = settings.view(self.root, key_store=self.key_store)
        except settings.SettingsError as exc:
            return report.config_views.config_error(str(exc))
        return report.config_views.config_view(view, ui_locales=l10n.available_locales(),
                                               audit_config_findings=findings)

    def _models(self, config: Mapping) -> Mapping | None:
        """The model choice page; None when the WS17 table cannot be read."""
        from hub import report  # noqa: PLC0415
        try:
            from hub.models import model_registry  # noqa: PLC0415
            return report.quality.models_view(model_registry.load_registry(), report.quality.default_source(),
                                              config.get("model_selection"))
        except (OSError, ValueError, KeyError):
            return None

    def _profile(self) -> Mapping | None:
        """The stored C14 PC profile, or None before ``pc_profile --write``."""
        import sys  # noqa: PLC0415
        from hub.pc_profile.loader import default_profile_path, load_profile  # noqa: PLC0415
        name = "windows" if sys.platform == "win32" else "macos"
        return load_profile(default_profile_path(name, dict(os.environ), Path.home()))

    def _setup_items(self) -> list | None:
        """C16 items from the stored profile, or None without one."""
        profile = self._profile()
        if profile is None:
            return None
        from hub.cli.setup import default_context  # noqa: PLC0415
        from hub.setup.checks import check_all  # noqa: PLC0415
        settings = self._setup_settings()
        return [i.as_dict() for i in check_all(dict(profile), settings, default_context(settings))]

    def _setup_settings(self) -> dict:
        """Settings the setup checks read: the hub's shared settings view."""
        from hub import settings  # noqa: PLC0415
        try:
            return dict(settings.view(self.root, key_store=self.key_store).get("shared") or {})
        except settings.SettingsError:
            return {}

    def strings(self, locale: str) -> Mapping:
        """The page catalog for *locale*, English for missing keys (WS08 ``load_strings``)."""
        from hub.report.html_out import load_strings  # noqa: PLC0415
        return load_strings(locale or None)[1]

    def status(self) -> Mapping:
        """The daemon status document, plus ``idle_check`` (``idle_jobs.CheckState``)."""
        # Read without the idle lock: the status must answer while a check holds it.
        refused = idle_jobs.REFUSED_AGENT_SESSION if self.agent_env() else None
        return {**self._status(), "idle_check": self.idle_check.doc(refused), "hub_version": self.hub_version}

    # ---- logs (owner: "those logs should be surfaced in the web views") ----

    def logs(self) -> Mapping:
        """The ``logs`` view: every log of the hub, the legacy reports folder and each registered project."""
        from . import logs_view  # noqa: PLC0415 - loaded on use

        return logs_view.view(self.root)

    def log(self, log_id: str, offset: int) -> Mapping | None:
        """The ``log`` view: one log's text from *offset*; None for an id the current listing does not hold."""
        from . import logs_view  # noqa: PLC0415

        return logs_view.read(logs_view.folders(self.root), log_id, offset, logs_view.others(self.root))

    # ---- levels --------------------------------------------------------

    def _projects(self):
        """Registered projects (name, root, approved)."""
        from hub.settings import registry  # noqa: PLC0415
        return registry.load(self.root)

    def _project_config(self, entry):
        """The project's settings: its own file, else the copy kept in the tool's folder.

        Fix: without the fallback, a project not yet saved into its own folder failed to read in the helper only.
        """
        from hub import project_config  # noqa: PLC0415
        from hub.settings import paths  # noqa: PLC0415
        return project_config.load(entry.path, entry.name, fallback=paths.hub_config_file(self.root, entry.name))

    def _rows(self, entry):
        """C12 rows of one registered project."""
        from hub.audit import levels as lvl  # noqa: PLC0415
        config = self._project_config(entry)
        # The helper's hub folder, where a read-only project's accepted findings are kept. An unreadable language file
        # is left out (owner rule: a language without issues is never blocked), so the page and level actions still
        # cover the project's other languages; the Translate home names the skipped one with its fix.
        unreadable: list = []
        return config, lvl.collect(entry.path, config, hub=self.root, unreadable=unreadable)

    def levels_doc(self) -> Mapping | None:
        """The live ``levels.v1`` document over every registered project; None when none is readable."""
        strings, any_read = [], False
        for entry in self._projects():
            try:
                _, rows = self._rows(entry)
            except Exception as exc:  # noqa: BLE001 - one unreadable project must not blank the page for the rest
                # Logged with context (was silent): the page omits this project, and the record says why.
                from hub import crash  # noqa: PLC0415 - loaded on use; recording never raises

                crash.note(f"hub_backend.levels_doc project {entry.name}", exc)
                continue
            any_read = True
            strings += [{"project": entry.name, "resource": r.resource, "key": r.key, "locale": r.locale,
                         "level": r.level, "reason": ""} for r in rows]
        if not any_read:
            return None
        return {"schema": "levels.v1", "generated_at": _clock.stamp(self.clock.now().astimezone(_clock.UTC)),
                "strings": strings}

    def _levels_preview(self, action: Mapping) -> dict:
        """The count an action would affect (C12: shown before the click)."""
        from hub.report import levels as rl  # noqa: PLC0415
        doc = self.levels_doc()
        if doc is None:
            raise ActionError(api.ERR_UNAVAILABLE, ["no registered project has readable levels"])
        try:
            return rl.preview(doc, action["action"], _page_filters(action["filters"]))
        except ValueError as exc:
            raise ActionError(api.ERR_INVALID, [str(exc)]) from exc

    def _levels_apply(self, action: Mapping) -> dict:
        """Queue one ``change`` job per project for a level action; ``queue`` also queues translation jobs.

        Fix: the write ran here, inside the helper, so it never showed on Activity and ran beside whatever was
        in the line. It is planned here (same count as the preview, refusals said at the click) and carried out
        by ``translate.py levels ... --apply`` as a job in the line.
        """
        from hub.audit import levels as lvl  # noqa: PLC0415
        from hub.l10n import t  # noqa: PLC0415
        filters = _page_filters(action["filters"])
        # The reason travels as one argument, and a job's arguments carry no control characters.
        reason = "".join(" " if ord(c) < 32 else c for c in action.get("reason") or "").strip() or None
        affected, refused, jobs = 0, [], []
        for entry in self._projects():
            # A project filter or selection that names other projects skips this one.
            if not _project_in(filters, entry.name):
                continue
            _config, rows = self._rows(entry)
            chosen = lvl.select(rows, _audit_filter(filters, entry.name))
            the_plan = lvl.plan(action["action"], chosen, reason=reason)
            if not the_plan.changes:
                continue
            # D30 and contributor rule 3.1: write only into an approved migration.
            if not entry.migration_approved:
                refused.append(f"{entry.name}: migration not approved")
                continue
            # The job changes exactly the strings counted now: a filter read again later could cover more.
            picked = [{"resource": r.resource, "key": r.key, "locale": r.locale} for r in the_plan.changes]
            args = ["levels", action["action"], entry.name, "--select", job_inputs.write(self.root, picked),
                    "--apply", "--json", "--backup-root", str(self.root / "backups")]
            # "--reason=text", so a reason starting with "-" is not read as an option.
            if reason:
                args.append(f"--reason={reason}")
            label = t("cli.levels.queued_label", count=len(picked), project=entry.name)
            jobs.append(self._queue_change(entry.name, args, label))
            affected += len(picked)
            # Task 10: a queue action also puts the translation jobs in the line, behind the change itself.
            if action["action"] == "queue":
                for job in levels_jobs.jobs_for(entry.name, the_plan.changes, self._owner(), self.clock.now()):
                    jobs.append(self.queue.add(job).job_id)
        return {"queued": True, "affected": affected, "refused": refused, "jobs": jobs}

    def _queue_change(self, project: str, args: list, label: str) -> str:
        """Add one ``change`` job (a file write that runs no model) to the line; its id.

        The click that sent the action is the job's consent, which the child reads as the typed "yes" (owner
        ruling O1); a ``change`` job never gets the model go-ahead (runner.job_env).
        """
        # The child must read this helper's hub folder, not the default one.
        command = {"script": "translate", "args": [*args, "--settings-dir", str(self.root)]}
        job = api.job_from_queue_job_action(
            {"job_kind": schema.KIND_CHANGE, "command": command, "project": project, "label": label},
            self._owner(), self.clock.now())
        return self.queue.add(job).job_id

    # ---- other actions -------------------------------------------------

    def _owner(self) -> dict:
        """The D1 owner record for a click on this dashboard (token already checked by the server)."""
        return schema.owner_record("dashboard", self.clock.now(), agent_env=self.agent_env(),
                                   session_verified=True)

    def _store(self):
        """The C13 key store (the default per-machine one unless a test passed one)."""
        if self.key_store is not None:
            return self.key_store
        from hub.keystore import store  # noqa: PLC0415
        return store.default_store()

    def _setup_apply(self, action: Mapping) -> dict:
        """One C16 fix after the page's preview and click."""
        profile = self._profile()
        if profile is None:
            raise ActionError(api.ERR_UNAVAILABLE, ["no stored PC profile; run pc_profile --write"])
        from hub.cli.setup import default_context  # noqa: PLC0415
        from hub.l10n import t  # noqa: PLC0415
        from hub.setup.fixes import apply  # noqa: PLC0415
        settings = self._setup_settings()
        ctx = default_context(settings)
        result = apply(action["item_id"], "click", profile=dict(profile), settings=settings, context=ctx)
        # The restart's proof of the model folder replaces the plain "restarted" sentence (it says so too).
        if isinstance(result.follow_up, dict):
            from hub.setup.restart import follow_up_line  # noqa: PLC0415
            return {"applied": result.applied, "text": follow_up_line(ctx, result.follow_up)[1]}
        return {"applied": result.applied, "text": t(result.reason, **dict(result.params or {}))}

    def _keyscan(self, action: Mapping, remove: bool, *, confirmed_by: str | None = None, provenance=None,
                 label: str = "dashboard removal of unused keys") -> dict:
        """Preview or carry out the removal of unused keys of one project (WS23).

        The defaults are the dashboard click; the MCP server (WS25) passes the
        agent confirmation, the agent's provenance and its own history label.
        """
        from hub import keyscan as ks  # noqa: PLC0415
        from hub.l10n import t  # noqa: PLC0415
        entry, preview, _selections, notes = self._plan_keys(action)
        note = " ".join(notes)
        if not remove:
            lines = [line for change in preview.changes for line in change.diff().splitlines()]
            return {"lines": lines + notes}
        refused: list[str] = []
        outcome, run, report, folder = self._remove(entry, preview, ks, confirmed_by=confirmed_by,
                                                    provenance=provenance, label=label)
        refused += [f"{r.path} {r.key} [{r.locale}]: {r.reason}" for r in outcome.refused]
        text = t("keyscan.remove.done", count=outcome.writes)
        # Fix (keyscan_undo gap d): the dashboard claims only what happened. A value the run-end check put back is
        # said; and when values left a file, the line says how to take them back (the run id) or, when no Undo
        # could be recorded, where the files as they were are kept.
        for line in report.restored:
            text += " " + t("keyscan.remove.verify_failed", line=line)
        if outcome.writes:
            if run:
                text += " " + t("keyscan.remove.recorded", project=entry.name, run=run)
            else:
                text += " " + t("keyscan.remove.no_undo", count=outcome.writes, folder=folder)
        # source_edits: the US English files that still hold the keys (C6 never edits the source).
        return {"removed": outcome.writes, "refused": refused, "source_edits": list(outcome.source_edits),
                "backup_run": run, "verify": list(report.restored),
                "text": f"{text} {note}" if note else text}

    def _plan_keys(self, action: Mapping):
        """One removal plan for the picked keys: ``(entry, preview, selections, notes)``; only reads."""
        from hub import keyscan as ks  # noqa: PLC0415
        from hub.l10n import t  # noqa: PLC0415
        from hub.settings import registry  # noqa: PLC0415
        entry = registry.find(self._projects(), action["project"])
        if entry is None:
            raise ActionError(api.ERR_NOT_FOUND, [f"no registered project {action['project']}"])
        config = self._project_config(entry)
        # What clears a clash, said under its sentence: the page has no button that edits the settings file.
        try:
            result = ks.scan_config(entry.path, config)
        except ks.ResourceClash as exc:
            raise ActionError(api.ERR_REFUSED, [str(exc), t("keyscan.clash.fix")]) from exc
        wanted = set(action["keys"])
        by_resource: dict[str, list[str]] = {}
        for item in result.unused_in_source:
            if item.key in wanted:
                by_resource.setdefault(item.resource, []).append(item.key)
        if not by_resource:
            # Fix (hardening): the refusal said what was wrong and not what to do; the page's list comes from the audit.
            raise ActionError(api.ERR_REFUSED, [t("keyscan.remove.none_unused")])
        cfgs = ks.resource_cfgs(config)
        refused: list[str] = []
        selections = []
        for resource, keys in sorted(by_resource.items()):
            cfg = next((c for c in cfgs if c.get("name") == resource), None)
            if cfg is None:
                refused.append(f"{resource}: no resource config")
                continue
            selections.append((cfg, keys))
        if not selections:
            raise ActionError(api.ERR_REFUSED, refused)
        try:
            # Fix (hardening): each resource was previewed and removed on its own, so a shared file was listed
            # and handled once per resource and no check looked across resources. One plan, as the CLI makes.
            preview = ks.plan_removal(entry.path, cfgs, selections, result)
        except ks.ResourceClash as exc:
            raise ActionError(api.ERR_REFUSED, [str(exc), t("keyscan.clash.fix")]) from exc
        except ks.KeyScanError as exc:
            raise ActionError(api.ERR_REFUSED, [str(exc)]) from exc
        # A resource nobody scanned may still use the texts: said before the removal and after it.
        # Language entries other texts still read are left in place: said with the preview and with the count,
        # so neither reads as covering them.
        notes = preview.kept_lines(t)
        if preview.unchecked:
            notes.append(t("keyscan.remove.unchecked", names=", ".join(preview.unchecked)))
        return entry, preview, selections, notes

    def _keyscan_queue(self, action: Mapping) -> dict:
        """The dashboard's removal of unused keys: checked at the click, carried out as a job in the line.

        Fix: the removal ran inside the helper, so it never showed on Activity. The checks are unchanged (the
        session token, the unused-key and clash refusals, the project approval) and the click still reaches the
        command as its confirmation. ``translate.py keyscan remove`` records the Undo run.
        """
        from hub import keyscan as ks  # noqa: PLC0415
        from hub.cli._common import Target  # noqa: PLC0415
        from hub.cli.keyscan import target_of  # noqa: PLC0415
        from hub.l10n import t  # noqa: PLC0415
        entry, preview, selections, notes = self._plan_keys(action)
        # Refused at the click, as before: a job that could only print a change set would look like a removal.
        if target_of(Target(entry.name, entry.path, True), self.root) == ks.TARGET_OTHER:
            raise ActionError(api.ERR_REFUSED, [f"{entry.name}: migration not approved; use the CLI change set"])
        picked = [{"resource": str(cfg.get("name")), "key": key} for cfg, keys in selections for key in keys]
        args = ["keyscan", "remove", entry.name, "--items", job_inputs.write(self.root, picked), "--json",
                "--reason=dashboard removal of unused keys", "--backup-root", str(self.root / "backups")]
        count = len({item["key"] for item in picked})
        job_id = self._queue_change(entry.name, args, t("keyscan.remove.queued_label", count=count,
                                                        project=entry.name))
        # source_edits: the US English files that still hold the keys (C6 never edits the source).
        sources = [c.ref.path for c in preview.changes if c.ref.is_source] + list(preview.manual_edits)
        return {"queued": True, "jobs": [job_id], "source_edits": sources,
                "text": " ".join(notes)}

    def _remove(self, entry, preview, ks, *, confirmed_by=None, provenance=None,
                label: str = "dashboard removal of unused keys"):
        """Carry out one previewed removal through C6 in one run (WS23 ``_write``).

        Returns ``(AppliedRemoval, undo run id or None, run-end report, backup folder)``.
        """
        from hub.cli.keyscan import _record_file_run, _run_folder, new_run_id, target_of  # noqa: PLC0415
        from hub.cli._common import Target  # noqa: PLC0415
        from hub.keyscan.remove import CONFIRM_CLICK  # noqa: PLC0415 - not re-exported by hub.keyscan
        from hub.write import ProjectRef, end_run  # noqa: PLC0415
        where = target_of(Target(entry.name, entry.path, True), self.root)
        if where == ks.TARGET_OTHER:
            raise ActionError(api.ERR_REFUSED, [f"{entry.name}: migration not approved; use the CLI change set"])
        # Same backup folder as the level actions (hub_root/backups is %LOCALAPPDATA%'s on Windows);
        # None would need LOCALAPPDATA and fail anywhere else.
        project = ProjectRef.load(entry.path, entry.name, self.root / "backups")
        run_id = new_run_id()
        try:
            outcome = ks.apply_removal(preview, project=entry.name, target=where,
                                       confirmed_by=confirmed_by or CONFIRM_CLICK,
                                       writer=ks.c6_writer(project, run_id, label, provenance))
        except BaseException as exc:
            # Always close the run so its writes are re-verified (WS09). A failure of the close itself must not
            # replace the original error: values were already removed and the partial-removal answer with its
            # Undo hint below would be lost (review finding).
            try:
                end_run(run_id)
            except Exception as close_exc:  # noqa: BLE001 - the original error is the one to report
                # The close failure is logged (was silent) so the unverified run can be found; the original is raised.
                from hub import crash  # noqa: PLC0415 - loaded on use; recording never raises

                crash.note(f"hub_backend end_run {run_id} after a failed removal", close_exc)
            partial = getattr(exc, "partial_removal", None)
            # Fix (keyscan_undo gap d): an error after some values were written used to propagate with no answer
            # and no Undo. The run is recorded and the refusal names what went and how to take it back.
            if partial is not None and partial.writes and isinstance(exc, Exception):
                from hub.l10n import t  # noqa: PLC0415
                backup_run = _record_file_run(project, preview, partial, run_id)
                if backup_run:
                    how = t("keyscan.remove.interrupted", count=partial.writes, error=str(exc) or type(exc).__name__,
                            project=entry.name, run=backup_run)
                else:
                    how = t("keyscan.remove.interrupted_none_undo", count=partial.writes,
                            error=str(exc) or type(exc).__name__, folder=_run_folder(project, run_id))
                raise ActionError(api.ERR_REFUSED, [how]) from exc
            raise
        # The run-end re-verify report was discarded before; its restored lines are now said in the answer.
        report = end_run(run_id)
        run = _record_file_run(project, preview, outcome, run_id)
        return outcome, run, report, _run_folder(project, run_id)

    def act(self, action: Mapping) -> Mapping:
        """Dispatch one checked action (``api.check_action`` already passed)."""
        kind = action["kind"]
        try:
            if kind.startswith("jobs."):
                return self._jobs(kind, action)
            if kind == "settings.change":
                from hub import settings  # noqa: PLC0415
                from hub.settings import lock  # noqa: PLC0415
                try:
                    res = settings.apply_change(action["request"], self.root, actor="dashboard")
                except lock.HubBusy as exc:
                    # Another change is being saved: the page shows the sentence, which says to try again.
                    raise ActionError(api.ERR_REFUSED, [str(exc)]) from exc
                return {"status": res.status, "problems": list(res.problems)}
            if kind == "keys.set":
                self._store().set(action["engine"], action["value"])
                return {"engine": action["engine"], "status": "present"}
            if kind == "keys.delete":
                removed = self._store().delete(action["engine"])
                return {"engine": action["engine"], "status": "absent", "removed": bool(removed)}
            if kind == "setup.apply":
                return self._setup_apply(action)
            if kind == "levels.preview":
                return self._levels_preview(action)
            if kind == "levels.apply":
                return self._levels_apply(action)
            if kind == "keyscan.preview_remove":
                return self._keyscan(action, False)
            if kind == "keyscan.remove":
                return self._keyscan_queue(action)
            if kind.startswith("proposals."):
                return self._proposals(kind, action)
        except q.QueueError as exc:
            raise ActionError(exc.code if exc.code in api.ERRORS else api.ERR_REFUSED, [str(exc)]) from exc
        except schema.JobRefused as exc:
            # Fix: a refusal (an agent session above all) reached only the screen; it is logged too.
            if self.on_refused is not None:
                self.on_refused(kind, list(exc.problems))
            raise ActionError(api.ERR_REFUSED, exc.problems) from exc
        except (ValueError, LookupError) as exc:
            # Key store and settings refusals are ValueErrors whose text never holds the key (C13).
            raise ActionError(api.ERR_REFUSED, [str(exc)]) from exc
        raise ActionError(api.ERR_INVALID, [f"unhandled action {kind}"])

    def _proposals(self, kind: str, action: Mapping) -> dict:
        """Agent proposals (WS25, D36 level ``ask``): the click is the user's approval."""
        from hub.mcp import requests, tools  # noqa: PLC0415 - loaded only for these actions
        if kind == "proposals.list":
            return {"proposals": requests.pending(self.root)}

        def carry_out(record: dict) -> dict:
            # A job: the click makes it an owner job (D1), queued like jobs.queue.
            if record.get("tool") == requests.JOB_TOOL:
                args = dict(record.get("arguments") or {})
                fields = {"project": record.get("project"), "locales": args.get("locales") or [],
                          "levels": args.get("levels") or ["missing"], "window": args.get("window") or "now"}
                if args.get("keys"):
                    fields["keys"] = args["keys"]
                if args.get("max_strings"):
                    fields["limits"] = {"max_strings": args["max_strings"]}
                job = api.job_from_queue_action(fields, self._owner(), self.clock.now())
                return {"job_id": self.queue.add(job).job_id}
            # Fix: an approved write ran here, inside the helper, and never showed on Activity. It is now a job
            # in the line running the same function (``mcp --carry-out``), with this click as its confirmation.
            tool = str(record.get("tool"))
            if tool not in tools.CARRY_OUT:
                raise ValueError(f"unknown proposal tool {tool!r}")
            project = record.get("project")
            args = ["mcp", "--carry-out", job_inputs.write(self.root, dict(record))]
            return {"job_id": self._queue_change(project, args, tools.queued_label(tool, project))}

        try:
            return requests.decide(self.root, action["request_id"], kind == "proposals.approve", carry_out)
        except requests.RequestError as exc:
            raise ActionError(api.ERR_NOT_FOUND, [str(exc)]) from exc

    def _jobs(self, kind: str, action: Mapping) -> dict:
        """The plan 6.9 controls."""
        if kind == "jobs.queue":
            job = api.job_from_queue_action(action, self._owner(), self.clock.now())
            return {"job_id": self.queue.add(job).job_id}
        if kind == "jobs.queue_job":
            # Activity plan Step 3: a job of any kind joins the one line; the click is its go-ahead (plan 5.7).
            # Step 9: a terminal's job is the owner's at the terminal (cli surface), as its consent says.
            owner = (schema.owner_record("cli", self.clock.now(), agent_env=self.agent_env())
                     if action.get("consent") == schema.CONSENT_TERMINAL else self._owner())
            entry = self.queue.add(api.job_from_queue_job_action(action, owner, self.clock.now()))
            position = self.queue.order.index(entry.job_id) if entry.job_id in self.queue.order else 0
            if self.on_accepted is not None:
                # Fix: the job is already in the line here; a failing log write must not turn the accepted
                # request into an error answer, or the client re-sends and the job is queued twice.
                try:
                    self.on_accepted(action, entry, position)
                except Exception:  # noqa: BLE001 - recording is best effort, the job is queued either way
                    logging.getLogger(__name__).exception("on_accepted failed for job %s", entry.job_id)
            return {"job_id": entry.job_id, "state": entry.state, "position": position}
        if kind == "jobs.resume_line":
            return {"resumed": self.queue.resume_line()}
        if kind == "jobs.pause":
            entry = self.queue.pause(action["job_id"], after_language=bool(action.get("after_language")))
            return {"job_id": entry.job_id, "state": entry.state}
        if kind == "jobs.queue_idle":
            # Fix (memory leak): this waited for the lock, so every ask made while a check ran (each takes tens of
            # seconds) parked one more server thread, even after its client gave up; the helper reached hundreds of
            # threads and gigabytes of memory. A check already under way is answered at once instead: it queues
            # whatever this ask would have queued.
            if not self._idle_lock.acquire(blocking=False):
                raise ActionError(api.ERR_REFUSED, [IDLE_BUSY])
            result = None
            try:
                self.idle_check.begin()
                result = self._queue_idle()
                return result
            finally:
                # Ended before the lock is free, so the next check's "running" is not overwritten. A refusal
                # or a failure ends it with no result.
                self.idle_check.end(result)
                # Released on a refusal or a failure too, or every later ask would read busy for good.
                self._idle_lock.release()
        if kind == "jobs.cancel_idle":
            # Under the same lock, so an ask in flight cannot add a job right after the switch went off.
            with self._idle_lock:
                ids = [e.job_id for e in idle_jobs.switch_jobs(list(self.queue.entries.values()))]
                return {"canceled": idle_jobs.cancel(self.queue, ids)}
        controls = {"jobs.run_now": self.queue.run_now, "jobs.pause": self.queue.pause,
                    "jobs.resume": self.queue.resume, "jobs.cancel": self.queue.cancel,
                    "jobs.kill": self.queue.force_stop}
        if kind == "jobs.cancel_stuck":
            # Never falls back to a plain cancel: without the condition nothing is canceled.
            if self.cancel_stuck is None:
                raise ActionError(api.ERR_UNAVAILABLE, ["this helper cannot judge whether the job can start"])
            entry = self.cancel_stuck(action["job_id"])
        elif kind in controls:
            entry = controls[kind](action["job_id"])
        elif kind == "jobs.priority":
            entry = self.queue.set_priority(action["job_id"], action["priority"])
        else:
            entry = self.queue.reorder(action["job_id"], action["position"])
        return {"job_id": entry.job_id, "state": entry.state}


    def _queue_idle(self) -> dict:
        """Idle runs (UI plan 9.2): queue one idle job per opted-in project that has missing texts.

        The owner's "Translate when the PC is idle" switch is the go-ahead; each job carries this
        click's owner record like ``jobs.queue``, so a helper started from an agent session refuses it
        (``schema.check_owner``). The answer lists every project's outcome so the screen can name the fix.
        """
        owner = self._owner()
        # Fix: an agent-started helper read every project (tens of seconds, much memory) and only then refused,
        # when the first job was built. The same gate runs first, so the same record is refused before any work.
        problems = schema.check_owner(owner)
        if problems:
            raise schema.JobRefused(problems)
        projects = self._projects()
        # Jobs of projects the owner has since left out go first, so they do not count as already queued.
        idle_jobs.cancel(self.queue, idle_jobs.uncovered(list(self.queue.entries.values()), projects))
        # A copy of the entries: the poll thread may move a job while this request reads them.
        entries = list(self.queue.entries.values())
        # Waiting idle jobs follow the owner's current project order (it may have changed since they were queued).
        for job_id, priority in idle_jobs.reprioritize(entries, projects):
            try:
                self.queue.set_priority(job_id, priority)
            except q.QueueError:
                # The job ended since the snapshot was read: nothing left to place.
                continue
        decided = idle_jobs.plan(projects, self._idle_rows, idle_jobs.open_projects(entries),
                                 owner, self.clock.now(), hub_root=self.root,
                                 # What finished jobs could not write is not queued again (no endless requeue).
                                 set_aside=idle_jobs.set_aside_texts(entries))
        queued = [{"project": job["scope"]["project"], "locales": job["scope"]["locales"],
                   "job_id": self.queue.add(job).job_id} for job in decided.jobs]
        return {"queued": queued, "skipped": decided.skipped}

    def _idle_rows(self, entry) -> list:
        """One project's level rows for an idle job (replaceable in tests, like ``_rows``)."""
        return idle_jobs.project_rows(entry, self.root)


def _page_filters(filters: object) -> dict:
    """The page's filters as a dict (a list means a selection of strings)."""
    if isinstance(filters, list):
        return {"selection": filters}
    if not isinstance(filters, Mapping):
        raise ActionError(api.ERR_INVALID, ["filters must be an object or a list"])
    return dict(filters)


def _project_in(filters: Mapping, name: str) -> bool:
    """True when the filters (or the selection) cover project *name*."""
    selection = filters.get("selection")
    if selection is not None:
        return any(s.get("project") == name for s in selection if isinstance(s, Mapping))
    wanted = filters.get("project")
    if wanted in (None, "", []):
        return True
    return name in (wanted if isinstance(wanted, list) else [wanted])


def _audit_filter(filters: Mapping, project: str):
    """The WS07 ``Filter`` for one project from the page's C12 scopes."""
    from hub.audit import levels as lvl  # noqa: PLC0415
    selection = filters.get("selection")
    if selection is not None:
        ids = frozenset((s["resource"], s["key"], s["locale"]) for s in selection
                        if isinstance(s, Mapping) and s.get("project") == project)
        return lvl.Filter(selection=ids)
    kw = {}
    for page_name, audit_name in _FILTER_TO_AUDIT.items():
        value = filters.get(page_name)
        if value in (None, "", []):
            continue
        values = value if isinstance(value, list) else [value]
        kw[audit_name] = tuple(values) if audit_name == "keys" else frozenset(values)
    return lvl.Filter(**kw)
