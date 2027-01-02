"""Settings catalog: one table of every setting a person can change (plan ``settings_ui.md`` step 1).

Why this exists: the settings live in eight stores (VS Code, the tool's
shared and per-project files, the project's own file, the project list, the
key store, the PC environment and the extension's memory). Screens, the
allow-list and the inventory test need one list that names each setting,
where it is stored, its default, where it is shown and how it is changed.
This module is that list; nothing else may restate it.

Each row and each group carries a label and a narrative explanation as
string keys in the tool's ``settings`` string area
(``hub/l10n/locales/en/settings.json``). The (i) button on the Settings
screen shows that explanation, so screen and tool never disagree (owner
requirement, plan section 4.7).

Row ids follow plan section 2 (``A1`` .. ``H1``). Defaults are read from the
code that applies them (daemon, engine, memory, agent and key-store
modules), never copied, so a default shown on screen is the default in use
(plan gap G4: B10 shows 6 hours, B13 shows 3 failures). Only the VS Code
defaults are written here, because the extension's ``package.json`` is not
shipped with the tool; a test pins them to ``package.json``.

``effective()`` reports the value in use for every tool-side shared row and
where it came from (``saved``, ``default``, or ``environment`` when a PC
environment variable replaces the choice; plan step 2, gap G5).

Each row also names how ``settings set`` reaches it (``set_scope`` and
``set_path``, plan step 3), so the command's allow-list
(``hub.settings.allowlist``) and the extension's ``cleanValue`` read one
list and cannot drift apart.
"""
from __future__ import annotations

import copy
import functools
from collections.abc import Mapping, Sequence
from dataclasses import dataclass

# Stores, plan section 2 (A..H). One name per store, used by screens to route writes.
STORE_VSCODE = "vscode"              # A: VS Code settings (saropaTranslate.*)
STORE_SHARED_TOP = "shared_top"      # B1: top level of settings/shared.json
STORE_SHARED = "shared"              # B: the shared block of settings/shared.json
STORE_MODELS = "models"              # B3, B4: models/selection.json (written through hub.models)
STORE_PROJECT_TOOL = "project_tool"  # C: settings/projects/<name>.json
STORE_PROJECT_FILE = "project_file"  # D: <project>/.saropa/translate/config.yaml
STORE_PROJECTS = "projects"          # E: registry.json
STORE_KEYS = "keys"                  # F: the Windows-encrypted key store
STORE_ENVIRONMENT = "environment"    # G: the PC's environment variables (read only, ruling O-S4)
STORE_EXTENSION = "extension"        # H: the extension's own memory
STORES = (STORE_VSCODE, STORE_SHARED_TOP, STORE_SHARED, STORE_MODELS, STORE_PROJECT_TOOL,
          STORE_PROJECT_FILE, STORE_PROJECTS, STORE_KEYS, STORE_ENVIRONMENT, STORE_EXTENSION)

# The daily graphics card limit (B17 and its twin B28). 0 is "No limit": a saved null would bring the default back.
DAILY_CAP_CHOICES = (1, 2, 4, 6, 8, 12, 16, 20, 0)
# The same for one night (B10), with the 10 hours it always offered.
NIGHT_CAP_CHOICES = (1, 2, 4, 6, 8, 10, 12, 16, 20, 0)

# Control types of plan section 4.2. "readonly" is a display, not a control, and always needs a reason.
CONTROL_TOGGLE = "toggle"
CONTROL_READONLY = "readonly"
# "text" is a free text box saved by its own button (the product description and audience, D13 and D14).
CONTROLS = (CONTROL_TOGGLE, "pick", "segments", "checklist", "list", "time", "days", "folder", "button",
            "text", CONTROL_READONLY)

# Places a group is shown. "settings" is Setup > Settings for everyone; the others follow plan 4.3-4.5.
PLACE_SETTINGS = "settings"
PLACE_DEVELOPER = "settings_developer"
PLACES = (PLACE_SETTINGS, PLACE_DEVELOPER, "engines", "audit_overview", "audit_problems", "run_translate")

# Where an effective value came from (``effective()``). "environment": a PC variable replaces the choice.
SOURCE_SAVED = "saved"
SOURCE_DEFAULT = "default"
SOURCE_ENVIRONMENT = "environment"

# How ``settings set`` reaches a row (plan step 3): its scope kind and the head of its dotted path.
# store.py reads the heads from here, so the request path and the catalog are spelled in one place.
SET_SHARED = "shared"     # ``settings set shared <path>``
SET_PROJECT = "project"   # ``settings set project:<name> <path>``
SHARED_HEAD = "shared"    # shared rows are ``shared.<path>``; the top-level ui_locale has no head
PROJECT_HEAD = "settings"  # per-project rows are ``settings.<path>``
# The one models-store row written through ``settings set`` (store.py hands it to hub.models).
_MODEL_SELECTION = "model_selection"
# Per-project tool settings that copy project-file fields (rows C1-C4, ruling O-S2), in row order: written
# only while the project does not allow changes (store.py), since the project's own file is their home.
PROJECT_COPIES = ("locales", "glossary", "do_not_translate", "parity_exceptions")

# Status of an environment override row (plan 4.2 group 10), in the screens' status words:
# "attention" draws yellow (the variable replaces a screen choice or is risky), "ok" is a plain fact.
LEVEL_ATTENTION = "attention"
LEVEL_OK = "ok"

# Text key prefix of the "settings" string area; every key of that area starts with it.
_AREA = "settings"


@dataclass(frozen=True)
class Group:
    """One group of settings on a screen, in screen order.

    Fields:
        id: stable name, also the text key part (``settings.group.<id>.label``).
        place: one of ``PLACES``.
        developer: shown only in the developer view (plan 4.3).
    """

    id: str
    place: str
    developer: bool = False

    @property
    def label_key(self) -> str:
        """Text key of the group name."""
        return f"{_AREA}.group.{self.id}.label"

    @property
    def about_key(self) -> str:
        """Text key of the group's narrative explanation."""
        return f"{_AREA}.group.{self.id}.about"


@dataclass(frozen=True)
class Row:
    """One setting (plan section 2 row).

    Fields:
        id: plan id (``A1``, ``B10``...).
        store: one of ``STORES``.
        path: where the value lives in its store (dotted for JSON, the setting
            name for VS Code, the variable name for the environment).
        group: id of the group that shows it.
        control: one of ``CONTROLS``.
        default: the value in use when nothing is saved (JSON-ready).
        default_from: the code or file that sets that default, so a reader can check it.
        choices: the fixed values a pick or segments control offers (empty: free or not a pick).
        joint: rows edited by one control share this name (the overnight window is three rows).
        developer: shown only in the developer view, even inside an everyone group.
        read_only: reason name (``settings.reason.<name>``) when the row is shown but not changed here.
        confirm: confirm text name (``settings.confirm.<name>``) when a change widens what the tool may do.
    """

    id: str
    store: str
    path: str
    group: str
    control: str
    default: object = None
    default_from: str = ""
    choices: tuple = ()
    joint: str | None = None
    developer: bool = False
    read_only: str | None = None
    confirm: str | None = None

    @property
    def label_key(self) -> str:
        """Text key of the row label."""
        return f"{_AREA}.row.{self.id.lower()}.label"

    @property
    def about_key(self) -> str:
        """Text key of the row's narrative explanation (the (i) text)."""
        return f"{_AREA}.row.{self.id.lower()}.about"

    @property
    def reason_key(self) -> str | None:
        """Text key of the read-only reason, or None for an editable row."""
        return None if self.read_only is None else f"{_AREA}.reason.{self.read_only}"

    @property
    def confirm_key(self) -> str | None:
        """Text key of the inline confirm sentence, or None when no confirm is needed."""
        return None if self.confirm is None else f"{_AREA}.confirm.{self.confirm}"

    @property
    def set_scope(self) -> str | None:
        """``SET_SHARED`` or ``SET_PROJECT`` when ``settings set`` writes this row; None for other stores.

        VS Code, the project's own file, the project list, keys, the
        environment and the extension's memory have their own writers (or
        none), so ``settings set`` never reaches them.
        """
        # Shared rows and the top-level ui_locale share one scope; only the selection of the models store
        # is routed through settings set (the per-language table belongs to hub.models' own command).
        if self.store in (STORE_SHARED, STORE_SHARED_TOP) or (
                self.store == STORE_MODELS and self.path == _MODEL_SELECTION):
            return SET_SHARED
        if self.store == STORE_PROJECT_TOOL:
            return SET_PROJECT
        return None

    @property
    def set_path(self) -> str | None:
        """The dotted path ``settings set`` takes for this row, or None when it does not write the row."""
        scope = self.set_scope
        # Not written by settings set: nothing to name.
        if scope is None:
            return None
        if scope == SET_PROJECT:
            return f"{PROJECT_HEAD}.{self.path}"
        # ui_locale sits at the top of the shared file, outside the shared block (store.py _TOP_FIELDS).
        if self.store == STORE_SHARED_TOP:
            return self.path
        return f"{SHARED_HEAD}.{self.path}"

    @property
    def changeable(self) -> bool:
        """True when a screen or ``settings set`` may change the row (not a read-only display)."""
        return self.read_only is None and self.control != CONTROL_READONLY


# Groups in screen order within each place (plan 4.2-4.5; "updates" also holds the developer switch so
# the "screens" group stays at 7 controls, plan principle 9).
GROUPS: tuple[Group, ...] = (
    Group("languages", PLACE_SETTINGS),
    Group("schedule", PLACE_SETTINGS),
    Group("limits", PLACE_SETTINGS),
    Group("notifications", PLACE_SETTINGS),
    Group("folders", PLACE_SETTINGS),
    # Owner ruling: how many backups per project stay (B63); its own group because Folders is full (7 controls).
    Group("backups", PLACE_SETTINGS),
    Group("ollama", PLACE_SETTINGS),
    Group("assistants", PLACE_SETTINGS),
    Group("screens", PLACE_SETTINGS),
    # VS Code's Problems panel (findings surfacing item 3): its own group, so "screens" stays within seven controls.
    Group("problems_panel", PLACE_SETTINGS),
    Group("updates", PLACE_SETTINGS),
    Group("automatic", PLACE_SETTINGS),
    # Contract C12 points 1-2: what happens to a translation that fails a hard check (B62).
    Group("broken_texts", PLACE_SETTINGS),
    Group("this_pc", PLACE_SETTINGS),
    # Every project the tool knows and whether it may change each: a read-only list that anyone can read, so it
    # is not a developer group (it was, which left `projects list` reachable only with the developer option).
    Group("checked_projects", PLACE_SETTINGS),
    Group("engine_tuning", PLACE_DEVELOPER, developer=True),
    Group("helper", PLACE_DEVELOPER, developer=True),
    Group("tool_location", PLACE_DEVELOPER, developer=True),
    Group("engine_address", PLACE_DEVELOPER, developer=True),
    Group("old_nllb", PLACE_DEVELOPER, developer=True),
    Group("reset_prompts", PLACE_DEVELOPER, developer=True),
    Group("engines", "engines"),
    Group("project_overview", "audit_overview"),
    Group("project_problems", "audit_problems"),
    Group("project_run", "run_translate"),
)

# VS Code defaults, written here because package.json is not shipped with the tool.
# test_settings_catalog pins each one to extension/package.json.
_PACKAGE = "extension/package.json"
_VS = "saropaTranslate."


def _vscode_rows() -> list[Row]:
    """Rows A1-A25: the extension's VS Code settings (plan 2.1)."""
    def row(rid, name, group, control, default, **extra) -> Row:
        """One VS Code row; the path is the full setting name the extension reads."""
        return Row(rid, STORE_VSCODE, _VS + name, group, control, default, _PACKAGE, **extra)

    return [
        row("A1", "repoPath", "tool_location", "folder", "", developer=True),
        row("A2", "dataPath", "folders", "folder", "", confirm="data_folder"),
        row("A3", "pythonPath", "tool_location", "pick", "", developer=True),
        row("A4", "statusPollSeconds", "helper", "pick", 5, choices=(2, 5, 10, 30), developer=True),
        row("A5", "toast.minSeverity", "notifications", "segments", "hard", choices=("hard", "soft", "info")),
        row("A6", "toast.batchMinutes", "notifications", "pick", 10, choices=(5, 10, 30, 60)),
        row("A7", "toast.maxPerHour", "notifications", "pick", 3, choices=(1, 3, 5, 10), joint="per_hour"),
        row("A8", "toast.jobs", "notifications", CONTROL_TOGGLE, True, joint="job_alerts"),
        # Turned on by a notification button; the screen offers only the way back (plan gap G9).
        row("A9", "corruption.pauseAutomaticActions", "automatic", "button", False, confirm="resume_automatic"),
        row("A10", "flags", "screens", "list", {}),
        row("A11", "setup.checkUpdates", "updates", CONTROL_TOGGLE, True),
        row("A12", "setup.onlineModelCheck", "updates", CONTROL_TOGGLE, True),
        row("A13", "setup.developerFunctions", "updates", CONTROL_TOGGLE, False),
        row("A14", "setup.onlyAttention", "screens", CONTROL_TOGGLE, False),
        row("A15", "audit.includeSettingsCheck", "screens", CONTROL_TOGGLE, True),
        row("A16", "audit.problemBadge", "screens", CONTROL_TOGGLE, True),
        row("A17", "audit.warningsAsProblems", "screens", CONTROL_TOGGLE, False),
        row("A18", "run.notifyOnEnd", "notifications", CONTROL_TOGGLE, True),
        row("A19", "run.confirmWrites", "screens", CONTROL_TOGGLE, False),
        # Idle runs (UI plan 9.2, owner approved): writable, off by default. Turning it on is the owner's go-ahead for
        # the idle jobs the extension then asks the helper to queue (daemon/idle_jobs.py).
        row("A20", "run.backgroundWhenIdle", "schedule", CONTROL_TOGGLE, False),
        row("A21", "notifyNewProblems", "notifications", CONTROL_TOGGLE, True),
        row("A22", "writeEnvelope", "assistants", CONTROL_TOGGLE, True),
        # VS Code's Problems panel (findings surfacing item 3): which problems it lists, and two of its parts.
        row("A23", "problemsPanel.level", "problems_panel", "segments", "warnings", choices=("off", "broken", "warnings", "everything")),
        row("A24", "problemsPanel.unused", "problems_panel", CONTROL_TOGGLE, True),
        row("A25", "problemsPanel.settingsNotes", "problems_panel", CONTROL_TOGGLE, True),
    ]


def _shared_rows() -> list[Row]:
    """Rows B1-B63: the tool's shared settings (plan 2.2), defaults from the code that applies them."""
    # Imported here, as fields.py does: only building the catalog loads these modules.
    from daemon import admission  # noqa: PLC0415
    from daemon import scheduler  # noqa: PLC0415
    from daemon import settings as daemon_settings  # noqa: PLC0415
    from hub.engines import settings as engine_settings  # noqa: PLC0415
    from hub.keystore import store as keystore  # noqa: PLC0415
    from hub.mcp import access  # noqa: PLC0415
    from hub.memory import removals  # noqa: PLC0415
    from hub.memory import tm_settings  # noqa: PLC0415
    from hub.write import backup_retention  # noqa: PLC0415

    import data_paths  # noqa: PLC0415  (scripts/.shared on sys.path; names the protected folders setting)

    from . import fields  # noqa: PLC0415

    thresholds = admission.Thresholds()
    daemon = daemon_settings.DEFAULTS
    engine = engine_settings.DEFAULTS
    start, stop = scheduler.DEFAULT_WINDOW.split("-")
    s, top, mdl = STORE_SHARED, STORE_SHARED_TOP, STORE_MODELS

    def eng(rid, name, control, **extra) -> Row:
        """One engine-tuning row (developer view, ruling O-S3) with the engine module's default."""
        group = extra.pop("group", "engine_tuning")
        return Row(rid, s, f"engine.{name}", group, control, copy.deepcopy(engine[name]),
                   f"hub.engines.settings.DEFAULTS['{name}']", developer=True, **extra)

    def pause(rid, name) -> Row:
        """One auto-pause threshold: edited as one preset control for everyone, exact in developer view."""
        return Row(rid, s, f"daemon.auto_pause.{name}", "schedule", "segments", getattr(thresholds, name),
                   f"daemon.admission.Thresholds.{name}", choices=("sooner", "recommended", "later"),
                   joint="auto_pause")

    def alert(rid, name, control, **extra) -> Row:
        """One job alert setting, shown in Notifications."""
        return Row(rid, s, f"daemon.alerts.{name}", "notifications", control, daemon["alerts"][name],
                   f"daemon.settings.DEFAULTS['alerts']['{name}']", **extra)

    rows = [
        Row("B1", top, "ui_locale", "screens", "pick", fields.default(fields.TOP, "ui_locale"),
            "hub.settings.fields.TOP"),
        Row("B2", s, "languages", "languages", "checklist", fields.default(fields.SHARED, "languages"),
            "hub.settings.fields.SHARED"),
        # Null: the model is picked from the graphics card memory until one is chosen.
        Row("B3", mdl, "model_selection", "engines", "button", None, "hub.models.model_settings"),
        Row("B4", mdl, "per_locale", "engines", "button", None, "hub.models.model_settings"),
        Row("B5", s, "glossary", "languages", "list", fields.default(fields.SHARED, "glossary"),
            "hub.settings.fields.SHARED"),
        Row("B6", s, "do_not_translate", "languages", "list", fields.default(fields.SHARED, "do_not_translate"),
            "hub.settings.fields.SHARED"),
        Row("B7", s, "schedule.overnight.start", "schedule", "time", start,
            "daemon.scheduler.DEFAULT_WINDOW", joint="overnight"),
        Row("B8", s, "schedule.overnight.stop_by", "schedule", "time", stop,
            "daemon.scheduler.DEFAULT_WINDOW", joint="overnight"),
        Row("B9", s, "schedule.overnight.days", "schedule", "days", list(scheduler.DAYS),
            "daemon.scheduler.DAYS", joint="overnight"),
        # Plan gap G4: the default is the 6 hours the helper applies, not "no limit".
        Row("B10", s, "schedule.max_gpu_hours_per_night", "schedule", "pick", scheduler.DEFAULT_NIGHT_CAP_HOURS,
            "daemon.scheduler.DEFAULT_NIGHT_CAP_HOURS", choices=NIGHT_CAP_CHOICES),
        # Null choice is "No limit".
        Row("B11", s, "limits.max_strings", "limits", "pick", None, "daemon.settings.DaemonSettings.limits",
            choices=(100, 500, 1000, 5000, 20000, None)),
        Row("B12", s, "limits.max_hours", "limits", "pick", None, "daemon.settings.DaemonSettings.limits",
            choices=(1, 2, 4, 8, None)),
        # Plan gap G4: the default is the 3 failures the helper applies.
        Row("B13", s, "limits.max_validation_failures", "limits", "pick", daemon_settings.DEFAULT_MAX_FAILURES,
            "daemon.settings.DEFAULT_MAX_FAILURES", choices=(1, 3, 5, 10)),
        Row("B14", s, "storage.models", "folders", "folder", None, "hub.settings.fields.SHARED"),
        Row("B15", s, "storage.cache", "folders", "folder", None, "hub.settings.fields.SHARED"),
        Row("B16", s, "storage.tm", "folders", "folder", None, "hub.settings.fields.SHARED"),
        # B17 and B28 hold one choice in two places (plan 4.6 item 4); one control writes both.
        Row("B17", s, "daemon.daily_cap_hours", "schedule", "pick", daemon["daily_cap_hours"],
            "daemon.settings.DEFAULTS['daily_cap_hours']", choices=DAILY_CAP_CHOICES, joint="daily_cap"),
        Row("B18", s, "daemon.keep_awake", "schedule", CONTROL_TOGGLE, daemon["keep_awake"],
            "daemon.settings.DEFAULTS['keep_awake']", choices=daemon_settings.KEEP_AWAKE),
        pause("B19", "idle_seconds"),
        pause("B20", "vram_margin_bytes"),
        pause("B21", "gpu_util_pct"),
        pause("B22", "gpu_quiet_seconds"),
        pause("B23", "other_gpu_process_bytes"),
        pause("B24", "free_ram_bytes"),
        pause("B25", "offload_ram_extra_bytes"),
        pause("B26", "cpu_pct"),
        pause("B27", "cpu_window_seconds"),
        Row("B28", s, "daemon.auto_pause.daily_cap_hours", "schedule", "pick", thresholds.daily_cap_hours,
            "daemon.admission.Thresholds.daily_cap_hours", choices=DAILY_CAP_CHOICES, joint="daily_cap"),
        Row("B29", s, "daemon.auto_pause.require_ac", "schedule", CONTROL_TOGGLE, thresholds.require_ac,
            "daemon.admission.Thresholds.require_ac"),
        alert("B30", "start", CONTROL_TOGGLE, joint="job_alerts"),
        alert("B31", "finish", CONTROL_TOGGLE, joint="job_alerts"),
        alert("B32", "failure", CONTROL_TOGGLE, joint="job_alerts"),
        # "Never" is 0, the value the helper reads as "no progress notifications" (daemon/settings.py).
        # Fix: the list said None, but a saved null removes the value and the default (25) comes back, so
        # the screen had to save 0 while the catalog listed null; the two now agree.
        alert("B33", "progress_pct", "pick", choices=(10, 25, 50, 0)),
        alert("B34", "max_per_hour", "pick", choices=(1, 3, 5, 10), joint="per_hour"),
        Row("B35", s, "daemon.logs.level", "helper", "pick", daemon["logs"]["level"],
            "daemon.settings.DEFAULTS['logs']['level']", choices=daemon_settings.LOG_LEVELS, developer=True),
        Row("B36", s, "daemon.logs.keep_days", "helper", "pick", daemon["logs"]["keep_days"],
            "daemon.settings.DEFAULTS['logs']['keep_days']", choices=(7, 30, 90), developer=True),
        # One model for every language: shown on Engines only while set, with a way back to the table.
        Row("B37", s, "engine.model", "engines", "button", engine["model"], "hub.engines.settings.DEFAULTS['model']"),
        # B38, B39 and B41 are written by benchmark results, so they are shown, never edited.
        eng("B38", "adapters", CONTROL_READONLY, read_only="benchmark"),
        eng("B39", "modes", CONTROL_READONLY, read_only="benchmark"),
        eng("B40", "structured", CONTROL_TOGGLE),
        eng("B41", "per_model", CONTROL_READONLY, read_only="benchmark"),
        eng("B42", "temperature", "pick", choices=(0.0, 0.1, 0.2, 0.3)),
        eng("B43", "retry_temperature", "pick", choices=(0.2, 0.3, 0.5)),
        eng("B44", "seed", "pick", choices=(42,)),
        eng("B45", "num_ctx", "pick", choices=(2048, 4096, 8192)),
        eng("B46", "keep_alive", "pick", choices=("5m", "10m", "30m")),
        eng("B47", "split_chars", "pick", choices=(100, 200, 400)),
        eng("B48", "timeout_seconds", "pick", choices=(120, 300, 600)),
        # The host is always this PC; only the number is shown (plan 4.3).
        eng("B49", "port", CONTROL_READONLY, read_only="engine_address", group="engine_address"),
        eng("B50", "think_off", CONTROL_TOGGLE),
        eng("B51", "offload_models", CONTROL_TOGGLE, group="engines"),
        Row("B52", s, "engine.step_down", "engines", "pick", copy.deepcopy(engine["step_down"]),
            "hub.engines.settings.DEFAULTS['step_down']"),
        eng("B53", "batch_size", "pick", choices=tuple(range(1, engine_settings.MAX_BATCH + 1))),
        eng("B54", "stream", CONTROL_TOGGLE),
        eng("B55", "stall_seconds", "pick", choices=(15, 30, 60)),
        Row("B56", s, "tm.database", "folders", "folder", tm_settings.SHARED_DEFAULT["database"],
            "hub.memory.tm_settings.SHARED_DEFAULT"),
        Row("B57", s, "tm.export_repo", "folders", "folder", tm_settings.SHARED_DEFAULT["export_repo"],
            "hub.memory.tm_settings.SHARED_DEFAULT"),
        # Widens who can supply a key, so it confirms first (plan 4.4).
        Row("B58", s, keystore.ENV_SETTING, "engines", CONTROL_TOGGLE, keystore.ENV_DEFAULT,
            "hub.keystore.store.ENV_DEFAULT", confirm="keys_from_env"),
        Row("B59", s, "agents.access", "assistants", "pick", access.DEFAULT, "hub.mcp.access.DEFAULT",
            choices=access.LEVELS),
        # Ruling O-S5 (plan step 9): more folders the tool must never change, added with the folder picker.
        # saropa_lints is protected in code (target_paths) and is never part of this list, so it cannot be
        # removed here.
        Row("B60", s, data_paths.PROTECTED_SETTING, "folders", "list",
            fields.default(fields.SHARED, data_paths.PROTECTED_SETTING), "hub.settings.fields.SHARED"),
        # The model folder chosen for Ollama (stores the path only; Ollama reads it from OLLAMA_MODELS after a
        # restart the person does). One value: Setup > Engine "Use this folder for Ollama" writes the same row.
        Row("B61", s, "engine.ollama_models", "ollama", "folder", copy.deepcopy(engine["ollama_models"]),
            "hub.engines.settings.DEFAULTS['ollama_models']"),
        # Contract C12 points 1-2 (owner ruling 2026-12-13): remove broken values on detection, default off. It lets
        # the tool change project files without a click, so turning it on confirms first.
        Row("B62", s, removals.SETTING, "broken_texts", CONTROL_TOGGLE, removals.DEFAULT,
            "hub.memory.removals.DEFAULT", confirm="always_remove_broken"),
        # Owner ruling: how many backups of each project stay; older ones are removed after each new backup.
        Row("B63", s, f"{backup_retention.SETTING_SECTION}.{backup_retention.SETTING_KEY}", "backups", "pick",
            backup_retention.DEFAULT_KEEP, "hub.write.backup_retention.DEFAULT_KEEP",
            choices=backup_retention.KEEP_CHOICES),
    ]
    return rows


def _project_rows() -> list[Row]:
    """Rows C1-C13, D1-D14 and E1-E3: per-project choices (plan 2.3-2.5), shown where they are used."""
    from hub.keystore import optin  # noqa: PLC0415
    from hub.mcp import access  # noqa: PLC0415
    from hub.memory import tm_settings  # noqa: PLC0415
    from hub.translate import nearby  # noqa: PLC0415
    from hub.write import json_format  # noqa: PLC0415

    c, d, e = STORE_PROJECT_TOOL, STORE_PROJECT_FILE, STORE_PROJECTS
    fields_src = "hub.settings.fields.PROJECT"
    schema_src = "hub.project_config.schema"
    registry_src = "hub.settings.registry"
    return [
        # Ruling O-S2: the project's own file is the home; the tool keeps these copies only while changes to
        # the project are not allowed (store.py refuses them once they are). Plan step 8 allows them again.
        # Each copy shares one control with its home in the project file (joint), in the home's group: one choice,
        # two places, and the control writes whichever one applies.
        Row("C1", c, PROJECT_COPIES[0], "project_overview", "checklist", [], fields_src, joint="project_languages"),
        Row("C2", c, PROJECT_COPIES[1], "project_problems", "list", [], fields_src, joint="project_glossary"),
        Row("C3", c, PROJECT_COPIES[2], "project_problems", "list", [], fields_src, joint="english_words"),
        Row("C4", c, PROJECT_COPIES[3], "project_problems", "list", [], fields_src, joint="allow_difference"),
        # Lets online services receive the project's texts, so it confirms first.
        Row("C5", c, optin.SETTING, "project_run", CONTROL_TOGGLE, optin.DEFAULT, "hub.keystore.optin.DEFAULT",
            confirm="cloud_engines"),
        Row("C6", c, "tm.share", "project_run", "segments", tm_settings.PROJECT_DEFAULT["share"],
            "hub.memory.tm_settings.PROJECT_DEFAULT", choices=tm_settings.SHARE_MODES, joint="reuse"),
        Row("C7", c, "tm.locales", "project_run", "segments", {}, "hub.memory.tm_settings.PROJECT_DEFAULT",
            choices=tm_settings.SHARE_MODES, joint="reuse"),
        # Null choice is "Same as above" (the shared level, B59).
        Row("C8", c, "agents.access", "assistants", "pick", None, "hub.mcp.access.PROJECT_DEFAULT",
            choices=(None, *access.LEVELS)),
        # Unattended caps: null refuses unattended work, so setting them confirms first.
        Row("C9", c, "agents.unattended.max_strings", "assistants", "pick", None,
            "hub.mcp.access.PROJECT_DEFAULT", choices=(100, 500, 1000), joint="unattended", confirm="unattended"),
        Row("C10", c, "agents.unattended.max_gpu_hours", "assistants", "pick", None,
            "hub.mcp.access.PROJECT_DEFAULT", choices=(1, 2, 4), joint="unattended", confirm="unattended"),
        Row("C11", c, "agents.unattended.window", "assistants", "segments", None,
            "hub.mcp.access.PROJECT_DEFAULT", choices=access.CAP_WINDOWS, joint="unattended", confirm="unattended"),
        # Issue 4 of the prompt review: nearby texts as reference, default on. Narrows nothing the tool may do and
        # sends nothing to a new place (the texts go to the same engine), so it needs no confirm.
        Row("C12", c, nearby.SETTING, "project_run", CONTROL_TOGGLE, nearby.DEFAULT, "hub.translate.nearby.DEFAULT"),
        # Owner request: format the JSON language files after a run and in Repair (the check always runs), default on.
        # Every file changed keeps a whole-file backup with Undo, so the switch needs no confirm.
        Row("C13", c, json_format.SETTING, "project_run", CONTROL_TOGGLE, json_format.DEFAULT,
            "hub.write.json_format.DEFAULT"),
        Row("D1", d, "name", "project_overview", CONTROL_READONLY, None, schema_src, read_only="header"),
        # Null: detected from the project's files.
        Row("D2", d, "locales", "project_overview", "checklist", None, schema_src, joint="project_languages"),
        Row("D3", d, "resources", "project_overview", "folder", None, schema_src),
        Row("D4", d, "parity_exceptions", "project_problems", "button", [], schema_src, joint="allow_difference"),
        Row("D5", d, "identical_allowed", "project_problems", "button", [], schema_src, joint="allow_difference"),
        Row("D6", d, "dnt_terms", "project_problems", "list", [], schema_src, joint="english_words"),
        Row("D7", d, "english_only", "project_problems", "button", [], schema_src),
        Row("D8", d, "register", "project_run", "pick", None, schema_src, choices=("formal", "informal", None)),
        Row("D9", d, "language_names", "project_overview", "pick", {}, schema_src),
        Row("D10", d, "english_variants.keep_us_keys", "project_overview", "list", [], schema_src,
            joint="us_spelling"),
        Row("D11", d, "english_variants.protected_phrases", "project_overview", "list", [], schema_src,
            joint="us_spelling"),
        Row("D12", d, "english_variants.enabled", "project_overview", CONTROL_TOGGLE, True, schema_src),
        # What the product is and who uses it, sent in every translation request; empty keeps the generic wording.
        # One control (joint): the two boxes sit in one row of the Translate choices.
        Row("D13", d, "context.description", "project_run", "text", "", schema_src, joint="app_context"),
        Row("D14", d, "context.audience", "project_run", "text", "", schema_src, joint="app_context"),
        # E1 defaults off: projects join background and idle runs only when the owner includes them.
        Row("E1", e, "active", "project_run", CONTROL_TOGGLE, False, registry_src),
        Row("E2", e, "migration_approved", "checked_projects", "button", False, registry_src),
        Row("E3", e, "locales", "project_overview", "checklist", [], registry_src),
    ]


@dataclass(frozen=True)
class EnvVar:
    """One environment variable a user would set (plan 2.7), read only (ruling O-S4).

    Fields:
        id: plan id (``G1`` .. ``G28``).
        name: the variable name; a name ending in ``<SERVICE>`` is a prefix (one variable per service).
        group: id of the group that shows it.
        settings: catalog rows the variable concerns (the choice it replaces or feeds), in that order.
        beats: True when, once set, the variable is used instead of those settings (plan gap G5).
        level: ``LEVEL_ATTENTION`` (yellow: replaces a screen choice or is risky) or ``LEVEL_OK``.
    """

    id: str
    name: str
    group: str
    settings: tuple[str, ...] = ()
    beats: bool = False
    level: str = LEVEL_OK

    @property
    def prefix(self) -> str | None:
        """The name prefix for a per-service variable (``SAROPA_TRANSLATE_KEY_``), else None."""
        # "<SERVICE>" marks a family of variables; anything before it is the shared prefix.
        return self.name[:self.name.index("<")] if "<" in self.name else None


_ATT = LEVEL_ATTENTION
# Environment variables a user would set (plan 2.7). Relations and levels follow plan 4.2 group 10:
# yellow for G6 (beats the model chosen on Engines), G18 and G19 (let the old pipeline stop processes)
# and G21 (moves or exposes the engine address). G1 feeds A2's folder (the extension passes A2 as G1),
# G2 ranks below B1 (hub/l10n/resolve.py), and Ollama's own options rank below the tool's per-request
# values (B45, B46), so none of those replaces a screen choice.
ENVIRONMENT: tuple[EnvVar, ...] = (
    EnvVar("G1", "SAROPA_TRANSLATE_SETTINGS_DIR", "this_pc", ("A2",)),
    EnvVar("G2", "SAROPA_TRANSLATE_LOCALE", "this_pc", ("B1",)),
    EnvVar("G3", "SAROPA_TRANSLATE_LOG_DIR", "this_pc"),
    EnvVar("G4", "SAROPA_TRANSLATE_PROTECTED", "folders"),
    # A stored key wins over the variable (hub.keystore.store), so it never replaces a choice.
    EnvVar("G5", "SAROPA_TRANSLATE_KEY_<SERVICE>", "this_pc", ("F1", "B58")),
    # hub/models/model_pick.py order 1: the pin wins over the default model and every per-language choice.
    EnvVar("G6", "SAROPA_QWEN_MODEL", "this_pc", ("B3", "B4"), beats=True, level=_ATT),
    EnvVar("G7", "SAROPA_QWEN_TIMEOUT", "this_pc"),
    EnvVar("G8", "SAROPA_QWEN_PARALLEL", "this_pc"),
    EnvVar("G9", "SAROPA_QWEN_KEEP_ALIVE", "this_pc"),
    EnvVar("G10", "SAROPA_SKIP_QWEN", "this_pc"),
    EnvVar("G11", "SAROPA_SKIP_NLLB", "this_pc"),
    EnvVar("G12", "SAROPA_NLLB_ENABLED", "old_nllb"),
    EnvVar("G13", "SAROPA_NLLB_DEVICE", "old_nllb"),
    EnvVar("G14", "SAROPA_NLLB_MODEL_DIR", "old_nllb"),
    EnvVar("G15", "SAROPA_NLLB_PACKAGES_DIR", "old_nllb"),
    EnvVar("G16", "SAROPA_NLLB_MAX_INPUT_TOKENS", "old_nllb"),
    EnvVar("G17", "SAROPA_NLLB_STRING_TIMEOUT", "old_nllb"),
    EnvVar("G18", "SAROPA_QWEN_ALLOW_GLOBAL_KILL", "this_pc", level=_ATT),
    EnvVar("G19", "SAROPA_QWEN_REAP_ORPHANS", "this_pc", level=_ATT),
    EnvVar("G20", "SAROPA_I18N_MACHINE_TRANSLATE", "this_pc"),
    EnvVar("G21", "OLLAMA_HOST", "this_pc", ("B49",), level=_ATT),
    EnvVar("G22", "OLLAMA_MODELS", "this_pc", ("B14",)),
    EnvVar("G23", "OLLAMA_KEEP_ALIVE", "this_pc", ("B46",)),
    EnvVar("G24", "OLLAMA_FLASH_ATTENTION", "this_pc"),
    EnvVar("G25", "OLLAMA_CONTEXT_LENGTH", "this_pc", ("B45",)),
    EnvVar("G26", "OLLAMA_KV_CACHE_TYPE", "this_pc"),
    EnvVar("G27", "OLLAMA_MAX_LOADED_MODELS", "this_pc"),
    EnvVar("G28", "OLLAMA_ORIGINS", "this_pc"),
)


def _other_rows() -> list[Row]:
    """Rows F1, G1-G28 and H1: service keys, the PC environment and the extension's memory."""
    rows = [Row("F1", STORE_KEYS, "keys.dpapi", "engines", "button", None, "hub.keystore.store")]
    for var in ENVIRONMENT:
        rid, name, group = var.id, var.name, var.group
        # Old NLLB rows are developer only (plan 4.3); the rest form the "Set on this PC" list.
        old = group == "old_nllb"
        rows.append(Row(rid, STORE_ENVIRONMENT, name, group, CONTROL_READONLY, None, "not set",
                        joint=None if old else "pc_environment", developer=old,
                        read_only="old_engine" if old else "environment"))
    rows.append(Row("H1", STORE_EXTENSION, "ratePrompt", "reset_prompts", "button", False,
                    "extension/src/ratePrompt.ts", developer=True))
    return rows


@functools.cache
def rows() -> tuple[Row, ...]:
    """Every catalog row, in plan order (A, B, C, D, E, F, G, H); built once per process."""
    built = _vscode_rows() + _shared_rows() + _project_rows() + _other_rows()
    order = "ABCDEFGH"
    # Sorted by store letter then number, so the output reads like plan section 2.
    return tuple(sorted(built, key=lambda r: (order.index(r.id[0]), int(r.id[1:]))))


def group(group_id: str) -> Group | None:
    """The group named *group_id*, or None."""
    return next((g for g in GROUPS if g.id == group_id), None)


def as_data(text) -> dict:
    """The catalog as JSON for ``settings show``: groups and rows with resolved labels and explanations.

    *text* is the string lookup (``hub.l10n.t``), passed in so tests can
    check keys without a language being chosen.
    """
    groups = [{"id": g.id, "place": g.place, "developer": g.developer, "label": text(g.label_key),
               "about": text(g.about_key)} for g in GROUPS]
    out_rows = []
    for r in rows():
        # A row inside a developer group is developer only even when the row itself is not marked.
        owner = group(r.group)
        developer = r.developer or bool(owner and owner.developer)
        out_rows.append({
            "id": r.id, "store": r.store, "path": r.path, "group": r.group, "control": r.control,
            "choices": list(r.choices), "joint": r.joint, "developer": developer,
            "default": copy.deepcopy(r.default), "default_from": r.default_from,
            "label": text(r.label_key), "about": text(r.about_key),
            "read_only": r.read_only is not None,
            "read_only_reason": None if r.reason_key is None else text(r.reason_key),
            "confirm": None if r.confirm_key is None else text(r.confirm_key),
            # Plan step 3: how settings set reaches the row (null: another writer), read by the extension's
            # cleanValue so the screen and the command allow the same paths.
            "set_scope": r.set_scope, "set_path": r.set_path,
        })
    return {"groups": groups, "rows": out_rows}


_MISSING = object()


def _walk(container: object, path: str) -> object:
    """The value at dotted *path* inside nested dicts, or ``_MISSING``."""
    node = container
    for part in path.split("."):
        # Any non-object on the way means the path is not stored.
        if not isinstance(node, Mapping) or part not in node:
            return _MISSING
        node = node[part]
    return node


def effective(stored_shared: Mapping, stored_top: Mapping, selection: Mapping, per_language: Mapping,
              overrides: Sequence[Mapping] = ()) -> dict:
    """``{row id: {"value", "source"}}`` for every tool-side shared row (stores shared_top, shared, models).

    *stored_shared* is the ``shared`` block as saved (not with defaults),
    *stored_top* the top of the shared file (``ui_locale``), *selection* the
    saved default model (empty when none) and *per_language* the saved
    per-language models. A value not saved shows the row default with
    source ``default``, which is the value the code applies.

    *overrides* is ``hub.settings.overrides.scan()``: a variable that beats a
    row (plan gap G5) makes that row report the variable's value with source
    ``environment``, the variable's name, and the screen's own choice under
    ``screen`` (so the screen can say its choice is not used).
    """
    out: dict = {}
    for r in rows():
        # Only the tool's own shared stores are read here; VS Code values are read by the extension.
        if r.store == STORE_SHARED:
            found = _walk(stored_shared, r.path)
        elif r.store == STORE_SHARED_TOP:
            found = _walk(stored_top, r.path)
        elif r.store == STORE_MODELS:
            saved = selection if r.id == "B3" else per_language
            # An empty selection means nothing was chosen, so the automatic pick applies.
            found = copy.deepcopy(dict(saved)) if saved else _MISSING
        else:
            continue
        # A saved null means "use the default" to the code that reads it (daemon.settings.resolve applies 3
        # failures and 6 hours for null), so it is reported as the default, never as a saved "no limit".
        if found is _MISSING or found is None:
            out[r.id] = {"value": copy.deepcopy(r.default), "source": SOURCE_DEFAULT}
        else:
            out[r.id] = {"value": copy.deepcopy(found), "source": SOURCE_SAVED}
    for item in overrides:
        # Only a variable that is used instead of the choice changes the value in use. A hidden value (a
        # key) never reaches this output; no key variable beats a row, and this check keeps it that way.
        if not item.get("beats") or item.get("hidden"):
            continue
        for rid in item.get("settings", ()):
            # Rows outside the tool's shared stores (VS Code, keys) are not in effective.
            if rid in out:
                out[rid] = {"value": item.get("value"), "source": SOURCE_ENVIRONMENT,
                            "variable": item.get("name"), "screen": out[rid]}
    return out
