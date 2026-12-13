"""Setup gap rules over a C14 profile, with plain-language "what to do" per platform.

Each gap: ``gap_id``, ``severity`` (``error`` blocks translation, ``warning``
costs speed, disk or safety, ``info`` is advice), ``evidence`` (section and
field), ``detail`` and ``fix``. ``detail`` and ``fix`` are rendered from the
catalog area ``profile`` (WS21), keys ``profile.gap.<name>.detail`` and
``.fix`` (or ``.fix_windows`` / ``.fix_macos``). The hub never applies a fix
here: WS22 turns gaps into setup items with fix on click.
"""
from __future__ import annotations

from collections.abc import Callable

import machine_defaults
from pathlib import Path

from hub.l10n import t
from hub.pc_profile import model_store
from hub.pc_profile.nvidia_drs import (DRIVER_DEFAULT, OLLAMA_PROGRAMS, PREFER_FALLBACK,
                                       PREFER_NO_FALLBACK)

# Context the hub sends per request (plan 5.6): the default above it wastes VRAM.
HUB_CONTEXT = 4096
# "Far above": more than four times the hub's context.
CONTEXT_FACTOR = 4
# Below these the hub's local models do not fit or run slowly.
MIN_RAM_BYTES = 16 * 1024 ** 3
MIN_STORE_FREE_BYTES = 20 * 1024 ** 3
MIN_PYTHON = (3, 11)
# Where the NVIDIA driver puts nvidia-smi: a path, so it is not part of the translated text.
# Read from %SystemRoot% (machine_defaults), so a Windows folder on another drive is named right.
NVIDIA_SMI_FOLDER = str(machine_defaults.system32())
# Hosts that accept connections from other machines.
EXPOSED_HOSTS = ("0.0.0.0", "[::]", "::")


def _gap(gap_id: str, severity: str, evidence: str, detail: str, fix: str) -> dict:
    """One gap record."""
    return {"gap_id": gap_id, "severity": severity, "evidence": evidence,
            "detail": detail, "fix": fix}


def _fix_key(platform_name: str) -> str:
    """Catalog suffix of the platform's instruction; other platforms get the macOS (POSIX) text."""
    return "fix_windows" if platform_name == "windows" else "fix_macos"


def _ok(section: dict | None) -> bool:
    """True when the section exists and its probe did not fail."""
    return isinstance(section, dict) and "error" not in section


def sysmem_overrides(gpu: dict) -> list[str]:
    """The Ollama programs whose own profile value is not "prefer no fallback".

    Why: a program's value wins over Global Settings, so steps that change only the global value
    can never clear the warning for such a program; the fix texts have to name it.
    """
    overrides = gpu.get("sysmem_fallback_programs") or {}
    # A program without its own value follows Global Settings; a preferred one needs no change.
    return [name for name in OLLAMA_PROGRAMS
            if name in overrides and overrides[name] != PREFER_NO_FALLBACK]


def sysmem_effective(gpu: dict) -> set:
    """The policy names the Ollama programs get: each one's own value, else the global one.

    A program whose own value could not be read is left out: what it gets is not known.
    """
    overrides = gpu.get("sysmem_fallback_programs") or {}
    # Program name to the reason its read failed.
    unread = gpu.get("sysmem_fallback_unread") or {}
    return {overrides.get(name, gpu.get("sysmem_fallback")) for name in OLLAMA_PROGRAMS
            if name not in unread}


def sysmem_blocks(gpu: dict) -> bool:
    """True when a policy that was really read lets an Ollama program spill into system RAM."""
    # Only the two known spilling values warn: after an unknown number or a failed global read there
    # is no step known to clear the warning (UI style guide 7.11).
    spilling = {DRIVER_DEFAULT, PREFER_FALLBACK}
    effective = sysmem_effective(gpu)
    if effective & spilling:
        return True
    # Bug fixed: with every program lookup failed the effective set is empty, and a spilling global
    # value that was read raised nothing. It stands unless a program is read as "prefer no fallback";
    # setting the global value clears it.
    return gpu.get("sysmem_fallback") in spilling and PREFER_NO_FALLBACK not in effective


def sysmem_unchecked(gpu: dict) -> bool:
    """True when some part of the policy could not be read or understood (neutral information only)."""
    # No error and no value: not an NVIDIA GPU or not Windows, so there is nothing to report.
    if gpu.get("sysmem_fallback") is None:
        return bool(gpu.get("sysmem_fallback_error"))
    known = {DRIVER_DEFAULT, PREFER_FALLBACK, PREFER_NO_FALLBACK}
    return bool(gpu.get("sysmem_fallback_unread")) or not sysmem_effective(gpu) <= known


def inside_git_repo(path: Path) -> bool:
    """True when *path* sits inside a git working tree (a source project)."""
    # One rule for every reader (model_store: relative paths count as outside).
    return model_store.inside_git_repo(path)


def _same(a, b) -> bool:
    """True when two folder values name the same folder (case and trailing slash ignored)."""
    # One rule for every reader: model_store owns the folder comparison.
    return model_store.same_folder(a, b)


def env_models(profile: dict) -> dict[str, str | None]:
    """OLLAMA_MODELS per scope (process, user, machine), expanded; None where a scope does not set it.

    Why expanded: registry values keep %VAR% raw; the folder test (inside a
    project, holds a store) and every comparison must see the folder Ollama
    reads. The setup check reads the scopes through this too, so both
    screens judge the same values.
    """
    env = profile.get("environment") or {}
    return {scope: model_store.expand_folder((env.get(scope) or {}).get("OLLAMA_MODELS"))
            for scope in ("process", "user", "machine")}


def env_models_in_force(profile: dict) -> dict[str, str | None]:
    """OLLAMA_MODELS per scope as the owner can still change it: the process copy only when nothing saved sets it.

    Bug fixed: the process scope was counted as a value of its own. A process copy is a snapshot
    taken when the probing program started (processes inherit their environment at start and nobody
    can change another process's copy), so after the owner moved the saved variable to a new drive
    the old copy kept raising "the variable has different values" and naming the old folder as a
    store Ollama might use, with no fix that could clear it. User and Machine are the saved scopes
    a fix can change; the process copy matters only when neither is set (a launcher exported it).
    """
    scopes = env_models(profile)
    # A saved scope names the folder; the process copy of it is stale by design, never a conflict.
    if scopes["user"] or scopes["machine"]:
        scopes = {**scopes, "process": None}
    return scopes


def server_store(profile: dict) -> str | None:
    """The store the Ollama server last started with, from its log; None when the log has no record.

    Why only the log: the app setting and the variables say what Ollama
    should use next time; the log says what the server really used. A guess
    here (the old code fell back to the hub's active store) let the check
    claim a store was unused when it could not know.
    """
    server = (profile.get("ollama_settings") or {}).get("server") or {}
    return model_store.expand_folder(server.get("OLLAMA_MODELS"))


def authoritative_store(profile: dict) -> str | None:
    """The one model folder every check treats as the owner's active store; None when nothing names one.

    Order: the store the running server used (its log) > the user-scope
    OLLAMA_MODELS > the process variable (only when the user scope is unset,
    so it is no longer a stale override) > the Ollama app's Model location >
    the machine variable. Never a built-in default folder.

    Bug fixed: the active store was the PROCESS variable alone, else the
    default folder. A process copy is a stale snapshot taken when the parent
    program started (here it still held the old model folder after the owner
    moved to another drive), so the check nominated the old drive as the fix
    target, said the server used the new drive and the active store was the old
    one in one row, and kept undoing the
    owner's choice. The server's own store and the user's saved settings are
    what the owner configured, so they outrank the snapshot; one function
    now answers "which store is active" for every row.
    """
    # Bug fixed: this read the raw process value, so with the user variable unset and the machine
    # variable set, a stale process copy (the old folder) beat the machine value and the app's Model
    # location. env_models_in_force is the one rule for "the process copy counts only when neither
    # saved scope sets it", so the process entry here is None whenever user or machine is set.
    scopes = env_models_in_force(profile)
    app = model_store.expand_folder(
        ((profile.get("ollama_settings") or {}).get("app") or {}).get("models"))
    server = server_store(profile)
    # Fix: when the running server's store and the saved user variable disagree, the one the app's
    # Model location also names is the owner's choice. The server log alone made a server still on
    # the old store (the owner has saved the new one and not restarted) the target, so the fix
    # pushed the old folder back into the variable; now the fix is only the restart.
    if server and scopes["user"] and app and not _same(server, scopes["user"]) \
            and _same(app, scopes["user"]):
        return scopes["user"]
    for candidate in (server, scopes["user"], scopes["process"], app, scopes["machine"]):
        # First scope that names a folder wins; blanks (unset scopes) are skipped.
        if candidate:
            return candidate
    return None


def configured_stores(profile: dict) -> list[str]:
    """Every folder some Ollama setting names as its store: each OLLAMA_MODELS scope and the app.

    Why: on Windows the three scopes can differ, and which one Ollama reads
    depends on how it is started (tray app, service, a shell). Any folder
    named here can be the store of the next server start, so no advice may
    free it.
    """
    # One list of sources (store_sources) so the folders protected here and the sources the advice names
    # can never drift apart.
    return model_store.distinct_folders(folder for folder, _source in store_sources(profile))


# Source ids of store_sources, each worded by ``profile.gap.store_multiple.source_<id>``.
SOURCE_USER = "user"
SOURCE_MACHINE = "machine"
SOURCE_PROCESS = "process"
SOURCE_APP = "app"
SOURCE_LEGACY = "legacy"


def store_sources(profile: dict) -> list[tuple[str, str]]:
    """Every ``(folder, source id)`` pair an Ollama setting names, expanded; unset sources left out.

    Why the source and not only the folder: the advice said "named by an OLLAMA_MODELS variable or
    by Ollama Settings > Model location" when only the old app's settings.json named the folder, so
    the owner fixed both of those and the warning stayed. The advice now names the real source.
    In-force scopes only: a stale process copy does not name the folder Ollama starts with next time.
    """
    oset = profile.get("ollama_settings") or {}
    app = oset.get("app") or {}
    scopes = env_models_in_force(profile)
    pairs = [(scopes["user"], SOURCE_USER), (scopes["machine"], SOURCE_MACHINE),
             (scopes["process"], SOURCE_PROCESS), (app.get("models"), SOURCE_APP),
             (oset.get("legacy_model_location"), SOURCE_LEGACY)]
    out: list[tuple[str, str]] = []
    for value, source in pairs:
        folder = model_store.expand_folder(value)
        # An unset source names nothing.
        if folder:
            out.append((folder, source))
    return out


def sources_text(say: Callable[..., str], profile: dict, folder: str) -> str:
    """The sources that name *folder*, as one plain phrase ("the User variable OLLAMA_MODELS and ...").

    Joined through the catalog's ``source_pair`` so a translation can reorder the words. The old
    settings file is named with its full path, so the owner can find it.
    """
    legacy = (profile.get("ollama_settings") or {}).get("legacy_path") or ""
    names = [say(f"profile.gap.store_multiple.source_{source}", file=legacy)
             for named, source in store_sources(profile) if _same(named, folder)]
    # No source names it: the caller only asks for a folder it found among the named ones.
    if not names:
        return ""
    joined = names[0]
    for name in names[1:]:
        joined = say("profile.gap.store_multiple.source_pair", first=joined, second=name)
    return joined


def store_in_use(value: str | None, profile: dict) -> bool:
    """True when *value* holds a store that Ollama uses or may use next start.

    In use: the folder holds blobs or manifests and is the effective
    variable (process, else user, which overrides Machine on Windows, else
    Machine), the store in the server log, or the app's model location.
    Why: a project folder holding the store the server started with was
    called "not the model folder in use" when only the variables were read.
    """
    # Raw registry text (%VAR%) is judged as the folder it expands to.
    value = model_store.expand_folder(value)
    # A folder with no store in it is never a store in use.
    if not value or not model_store.holds_store(value):
        return False
    # In-force scopes: a stale process copy is not what Ollama reads at its next start.
    scopes = env_models_in_force(profile)
    effective = scopes["process"] or scopes["user"] or scopes["machine"]
    app = ((profile.get("ollama_settings") or {}).get("app") or {}).get("models")
    return any(_same(value, used) for used in (effective, server_store(profile), app))


def _parts_text(folder: str) -> str:
    """The store subfolders of *folder* to name in advice, as plain text (model_store.parts_to_name)."""
    # One list of store subfolders: a folder not on this disk gets every STORE_PARTS name.
    return ", ".join(str(p) for p in model_store.parts_to_name(folder))


def _store_cleanup_fix(say: Callable[..., str], inactive: list, server: str | None,
                       named: list, protected: list, all_stores: list, profile: dict) -> str:
    """What to do about inactive stores, never deleting or moving a folder whole.

    Why: on the owner's PC the "inactive" store was the Ollama install
    folder (ollama.exe, the uninstaller, and the active store in its
    models subfolder), and the server log said the server used it.
    "Delete the folder" would have removed the program and both stores.

    *server* is the store from the server log (None: unknown), *named* the
    folders an Ollama setting names, *protected* every store that must keep
    all of its parts (server, active, named). *profile* says which setting
    names each folder (store_sources).
    """
    lines = [say("profile.gap.store_multiple.fix_never")]
    # Server store unknown: any store may be the one in use, so nothing is freed.
    if not server:
        lines.append(say("profile.gap.store_multiple.fix_server_unknown"))
        return " ".join(lines)
    for path in inactive:
        # The store the server started with is in use, whatever the variables say.
        if _same(path, server):
            lines.append(say("profile.gap.store_multiple.fix_in_use", path=path))
            continue
        # A store a variable scope, the app or the old settings file names can be the next start's store.
        # Fix: the sentence named "an OLLAMA_MODELS variable or Ollama Settings > Model location" whatever the
        # source was, so a folder named only by the old settings.json could not be cleared by following it.
        # It now names the actual source(s), the old file with its full path.
        if any(_same(path, n) for n in named):
            lines.append(say("profile.gap.store_multiple.fix_configured", path=path, server=server,
                             sources=sources_text(say, profile, path)))
            continue
        parts = model_store.parts_to_name(path)
        # A part that is, holds or sits in another store's parts would delete that store too.
        if any(model_store.overlaps_store(part, other) for part in parts for other in protected
               if not _same(other, path)):
            lines.append(say("profile.gap.store_multiple.fix_overlap", path=path))
            continue
        # The parts just checked for overlap are the ones named, so the two cannot drift.
        lines.append(say("profile.gap.store_multiple.fix_free", path=path,
                         parts=", ".join(str(p) for p in parts)))
        # Say why the folder itself stays, so the advice cannot be read as "delete it".
        reasons = [say(f"profile.gap.store_multiple.risk_{risk}")
                   for risk in model_store.whole_folder_risks(path, all_stores)]
        if reasons:
            joined = reasons[0]
            # Joined through the catalog so a translation can reorder the words.
            for reason in reasons[1:]:
                joined = say("profile.gap.store_multiple.risk_pair", first=joined, second=reason)
            lines.append(say("profile.gap.store_multiple.fix_keep", path=path, reasons=joined))
    return " ".join(lines)


def find_gaps(profile: dict, expected_models: list | None = None,
              translate: Callable[..., str] | None = None) -> list:
    """Every gap found in *profile*; *expected_models* are tags the hub needs.

    *translate* renders the catalog texts (a caller with its own localizer
    passes its ``t``); None uses the process-wide one.
    """
    say = translate or t
    plat = profile.get("platform_name", "windows")
    gaps: list = []
    env = profile.get("environment") or {}
    store = profile.get("model_store") or {}
    oset = profile.get("ollama_settings") or {}
    app = oset.get("app") or {}
    server = oset.get("server") or {}

    def add(gap_id: str, severity: str, evidence: str, name: str, fix: str = "fix", **params) -> None:
        """One gap whose texts are ``profile.gap.<name>.detail`` and ``.<fix>``."""
        gaps.append(_gap(gap_id, severity, evidence, say(f"profile.gap.{name}.detail", **params),
                         say(f"profile.gap.{name}.{fix}", **params)))

    # Every failed probe is a gap: the screens must not show a silent hole.
    for name in ("system", "gpu", "ram", "ollama", "ollama_settings", "model_store",
                 "environment", "disk", "tools", "python"):
        section = profile.get(name)
        if isinstance(section, dict) and "error" in section:
            # The detail is the probe's own error text, passed through untranslated.
            gaps.append(_gap(f"probe.{name}_failed", "info", f"{name}.error", section["error"],
                             say("profile.gap.probe_failed.fix")))

    ollama = profile.get("ollama") or {}
    # Without Ollama no local model can run.
    if _ok(ollama) and not ollama.get("installed"):
        add("ollama.not_installed", "error", "ollama.installed", "not_installed", _fix_key(plat))

    # Machine and user scopes disagreeing means services and shells see different stores.
    # In-force scopes: a stale process copy differing from the saved value is not a conflict.
    scopes = env_models_in_force(profile)
    process_m, user_m, machine_m = scopes["process"], scopes["user"], scopes["machine"]
    # Same folder spelled differently (case, trailing slash) is not a conflict.
    values = model_store.distinct_folders((process_m, user_m, machine_m))
    if len(values) > 1:
        # Joined as plain text: a Python list printed brackets, quotes and doubled backslashes.
        add("env.ollama_models_machine_project", "warning", "environment.*.OLLAMA_MODELS",
            "models_scopes", _fix_key(plat), values=", ".join(sorted(values)))
    # A store inside a source project mixes gigabytes of weights with code.
    # Every scope is reported (the old loop stopped at the first, so a second
    # stale variable only showed up after the first was fixed); a folder in
    # use that two scopes name gets its move advice once.
    moved: list[str] = []
    for scope, value in (("machine", machine_m), ("user", user_m), ("process", process_m)):
        # Only values naming a folder inside a project.
        if not value or not inside_git_repo(Path(value)):
            continue
        # Fix for the owner's PC: a stale Machine value named a source
        # project while User and process named the real store. The old
        # advice ("move the store there") pointed at the project folder.
        # A value that names no store in use (not effective, not in the
        # server log, not the app's location, or no store in the folder)
        # is fixed by removing the variable; the folder is never touched.
        if store_in_use(value, profile):
            # The same folder named by another scope was already reported.
            if any(_same(value, seen) for seen in moved):
                continue
            moved.append(value)
            fix = say("profile.gap.models_in_project.fix_move", path=value, parts=_parts_text(value))
        else:
            # Only the Machine entry needs administrator rights.
            key = "fix_remove_admin" if scope == "machine" else "fix_remove"
            fix = say(f"profile.gap.models_in_project.{key}", path=value, scope=scope)
        gaps.append(_gap("env.ollama_models_machine_project", "warning",
                         f"environment.{scope}.OLLAMA_MODELS",
                         say("profile.gap.models_in_project.detail", scope=scope), fix))

    stores = store.get("stores") or []
    with_models = [s for s in stores if s.get("models")]
    # More than one store holding models wastes disk and confuses tools.
    if len(with_models) > 1:
        # The cleanup advice looks at every store the hub itself does not use.
        inactive = [s["path"] for s in with_models if not s.get("active")]
        # Which store the server really uses: only its log says. Unknown is
        # said as unknown, never guessed (the old fallback to the hub's
        # active store let a store in use be called inactive and freeable).
        used = server_store(profile)
        named = configured_stores(profile)
        protected = model_store.distinct_folders([used, store.get("active_path"), *named])
        all_paths = [s.get("path") for s in stores] + protected
        # Fix: the detail listed every store the hub does not use as
        # "inactive", which named the server's own folder inactive in the same
        # message that said the server uses it. No folder is labeled inactive
        # now: "not the hub's store" says nothing about what Ollama uses.
        paths = [s["path"] for s in with_models]
        # Paths joined as plain text: a Python list printed doubled backslashes.
        if used:
            # The server's folder (any spelling or link) is named once, never among the others.
            others = ", ".join(p for p in paths if not _same(p, used))
            detail = say("profile.gap.store_multiple.detail", count=len(paths),
                         server=used, others=others)
        else:
            # No log record: any folder can be the one in use, so all are listed alike.
            detail = say("profile.gap.store_multiple.detail_unknown", count=len(paths),
                         folders=", ".join(paths))
        # A leftover store is neutral info, not a warning: the server's own store is known and no
        # setting (variable, app Model location) names any other folder, so nothing can start with
        # it and no click changes anything. Warning without a fix is prohibited (style guide 7.11).
        leftover_only = bool(used) and not any(
            _same(p, n) for p in paths if not _same(p, used) for n in named if not _same(n, used))
        gaps.append(_gap("store.multiple", "info" if leftover_only else "warning",
                         "model_store.stores", detail,
                         _store_cleanup_fix(say, inactive, used, named, protected, all_paths, profile)))
    for s in stores:
        # A configured store folder that does not exist means Ollama re-downloads.
        if s.get("active") and not s.get("exists"):
            add("store.active_missing", "error", "model_store.active_path", "store_active_missing",
                path=s["path"])
        for m in s.get("models") or []:
            # A missing weight blob makes the model fail at load.
            if m.get("weight_blobs_present") is False:
                add("store.blob_missing", "error",
                    f"model_store.stores[{s['path']}].models[{m['name']}]", "blob_missing",
                    model=m["name"])

    # Network exposure: app switch or a host bound to all interfaces.
    host = server.get("OLLAMA_HOST") or (env.get("process") or {}).get("OLLAMA_HOST") or ""
    if app.get("expose") or any(h in host for h in EXPOSED_HOSTS):
        add("ollama.network_exposed", "warning", "ollama_settings.app.expose / server.OLLAMA_HOST",
            "network_exposed", _fix_key(plat))

    # Context length far above what the hub sends wastes VRAM on every load.
    ctx_values = [v for v in (app.get("context_length"), server.get("OLLAMA_CONTEXT_LENGTH"))
                  if str(v or "").isdigit()]
    if ctx_values and max(int(v) for v in ctx_values) > HUB_CONTEXT * CONTEXT_FACTOR:
        add("ollama.context_length", "warning",
            "ollama_settings.app.context_length / server.OLLAMA_CONTEXT_LENGTH", "context_length",
            _fix_key(plat), configured=max(int(v) for v in ctx_values), sent=HUB_CONTEXT)

    # The app's model folder differing from the active store means two stores in use.
    app_models = app.get("models")
    # The same single answer as every other row (a stored profile's active_path may predate it),
    # so this sentence can never contradict the one that names the server's store.
    active = authoritative_store(profile) or store.get("active_path")
    # Compared as folder values: case and a trailing slash name the same folder on Windows.
    if app_models and active and not _same(app_models, active):
        used = server_store(profile)
        # The fix names the server's store when the log has it, so the owner
        # knows which folder already holds the models in use; either way it
        # changes settings only and says to move or delete no folder.
        fix = "fix_server" if used else "fix"
        add("ollama.app_store_mismatch", "warning", "ollama_settings.app.models", "app_store_mismatch",
            fix, app=app_models, active=active, server=used or "")

    installed = {m.get("name") for s in stores if s.get("active") for m in s.get("models") or []}
    for tag in expected_models or []:
        # A model the selection expects must be in the active store.
        if tag not in installed:
            add("models.missing", "error", "model_store.stores[active].models", "model_missing", model=tag)

    gpu = profile.get("gpu") or {}
    system = profile.get("system") or {}
    # No usable GPU: translation runs on the CPU, many times slower.
    if _ok(gpu) and not gpu.get("devices"):
        add("gpu.none", "warning", "gpu.devices", "gpu_none", _fix_key(plat))
    if plat == "macos" and _ok(system) and system.get("apple_silicon") is False:
        add("gpu.mac_intel", "warning", "system.apple_silicon", "mac_intel")
    # D10: only a value that was read warns; what counts is what the Ollama programs get.
    if sysmem_blocks(gpu):
        # A blocking per-program value needs the advice that names it; Global Settings alone is not enough.
        own = sysmem_overrides(gpu)
        add("gpu.sysmem_fallback", "warning", "gpu.sysmem_fallback", "sysmem_fallback",
            "fix_program" if own else "fix", programs=", ".join(own))

    ram = profile.get("ram") or {}
    total = ram.get("visible_total_bytes")
    # Too little RAM for a 7-9B model plus the hub.
    if isinstance(total, int) and total < MIN_RAM_BYTES:
        add("ram.low", "warning", "ram.visible_total_bytes", "ram_low", total=f"{total / 1024 ** 3:.1f}")

    for vol in (profile.get("disk") or {}).get("volumes") or []:
        free = vol.get("free_bytes")
        # The model store drive needs room for downloads.
        if vol.get("role") == "model_store" and isinstance(free, int) and free < MIN_STORE_FREE_BYTES:
            # The subfolders to move come from STORE_PARTS, so newer store
            # folders (manifests-v2, metadata) are never left behind.
            add("disk.store_low", "warning", "disk.volumes[model_store].free_bytes", "store_low",
                free=f"{free / 1024 ** 3:.1f}", parts=", ".join(model_store.STORE_PARTS))

    py = profile.get("python") or {}
    version = str(py.get("version") or "")
    parts = tuple(int(p) for p in version.split(".")[:2] if p.isdigit())
    # The hub code targets 3.11 or later (contributor rules 4.5).
    if len(parts) == 2 and parts < MIN_PYTHON:
        add("python.old", "error", "python.version", "python_old", _fix_key(plat), version=version)

    tools = (profile.get("tools") or {}).get("found") or {}
    # On Windows nvidia-smi is how the hub reads free VRAM before a load.
    if plat == "windows" and _ok(profile.get("tools")) and not tools.get("nvidia-smi"):
        add("tools.nvidia_smi_missing", "info", "tools.found.nvidia-smi", "nvidia_smi",
            folder=NVIDIA_SMI_FOLDER)
    return gaps
