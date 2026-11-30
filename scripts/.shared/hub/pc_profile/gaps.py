"""Setup gap rules over a C14 profile, with plain-language "what to do" per platform.

Each gap: ``gap_id``, ``severity`` (``error`` blocks translation, ``warning``
costs speed, disk or safety, ``info`` is advice), ``evidence`` (section and
field), ``detail`` and ``fix``. The hub never applies a fix here: WS22
turns gaps into setup items with fix on click.
"""
from __future__ import annotations

from pathlib import Path

from hub.pc_profile import model_store
from hub.pc_profile.nvidia_drs import OLLAMA_PROGRAMS, PREFER_NO_FALLBACK

# Context the hub sends per request (plan 5.6): the default above it wastes VRAM.
HUB_CONTEXT = 4096
# "Far above": more than four times the hub's context.
CONTEXT_FACTOR = 4
# Below these the hub's local models do not fit or run slowly.
MIN_RAM_BYTES = 16 * 1024 ** 3
MIN_STORE_FREE_BYTES = 20 * 1024 ** 3
MIN_PYTHON = (3, 11)
# Hosts that accept connections from other machines.
EXPOSED_HOSTS = ("0.0.0.0", "[::]", "::")


def _gap(gap_id: str, severity: str, evidence: str, detail: str, fix: str) -> dict:
    """One gap record."""
    return {"gap_id": gap_id, "severity": severity, "evidence": evidence,
            "detail": detail, "fix": fix}


def _fix(platform_name: str, windows: str, macos: str) -> str:
    """Pick the platform's instruction; other platforms get the macOS (POSIX) text."""
    return windows if platform_name == "windows" else macos


def _ok(section: dict | None) -> bool:
    """True when the section exists and its probe did not fail."""
    return isinstance(section, dict) and "error" not in section


def _inside_git_repo(path: Path) -> bool:
    """True when *path* sits inside a git working tree (a source project)."""
    # One rule for every reader (relative paths count as outside).
    return model_store.inside_git_repo(path)


def _same(a, b) -> bool:
    """True when two folder values name the same folder (case and trailing slash ignored)."""
    return bool(a) and bool(b) and str(a).rstrip("\\/").lower() == str(b).rstrip("\\/").lower()


# Plain words for each whole_folder_risks reason, shown after "it ...".
_RISK_TEXT = {"program": "holds the Ollama program (or another program)",
              "project": "is inside a source project",
              "holds_store": "holds another model store"}


def _parts_text(folder: str) -> str:
    """The store subfolders of *folder* to name in advice: those on disk, else blobs and manifests."""
    parts = model_store.store_parts(folder)
    # A folder not on this disk (or not readable) still gets the two core names.
    if not parts:
        parts = [Path(folder) / "blobs", Path(folder) / "manifests"]
    return ", ".join(str(p) for p in parts)


def _store_cleanup_fix(inactive: list, server_store: str | None, all_stores: list) -> str:
    """What to do about inactive stores, never deleting or moving a folder whole.

    Why: on the owner's PC the "inactive" store D:\\Ollama is the Ollama
    install folder (ollama.exe, the uninstaller, and the active store
    D:\\Ollama\\models inside it), and the server log said the server used
    it. "Delete the folder" would have removed the program and both stores.
    """
    lines = ["Never delete or move a model store folder whole."]
    for path in inactive:
        # The store the server started with is in use, whatever the variables say.
        if _same(path, server_store):
            lines.append(f"{path} is the store the Ollama server last started with; keep it. "
                         "Make OLLAMA_MODELS and Ollama Settings > Model location name one "
                         "folder before freeing space anywhere.")
            continue
        risks = model_store.whole_folder_risks(path, all_stores)
        line = (f"To free space from {path}: quit Ollama, check it holds no model you still "
                f"need, then delete only {_parts_text(path)}.")
        # Say why the folder itself stays, so the advice cannot be read as "delete it".
        if risks:
            line += f" Keep {path} itself: it " + " and ".join(_RISK_TEXT[r] for r in risks) + "."
        lines.append(line)
    return " ".join(lines)


def find_gaps(profile: dict, expected_models: list | None = None) -> list:
    """Every gap found in *profile*; *expected_models* are tags the hub needs."""
    plat = profile.get("platform_name", "windows")
    gaps: list = []
    env = profile.get("environment") or {}
    store = profile.get("model_store") or {}
    oset = profile.get("ollama_settings") or {}
    app = oset.get("app") or {}
    server = oset.get("server") or {}

    # Every failed probe is a gap: the screens must not show a silent hole.
    for name in ("system", "gpu", "ram", "ollama", "ollama_settings", "model_store",
                 "environment", "disk", "tools", "python"):
        section = profile.get(name)
        if isinstance(section, dict) and "error" in section:
            gaps.append(_gap(f"probe.{name}_failed", "info", f"{name}.error", section["error"],
                             "Run the check again; if it repeats, file a hub bug with this text."))

    ollama = profile.get("ollama") or {}
    # Without Ollama no local model can run.
    if _ok(ollama) and not ollama.get("installed"):
        gaps.append(_gap("ollama.not_installed", "error", "ollama.installed",
                         "Ollama is not installed, so no local model can run.",
                         _fix(plat, "Install Ollama for Windows from ollama.com/download, then "
                                    "run this check again.",
                              "Install Ollama for macOS from ollama.com/download (drag "
                              "Ollama.app to Applications), then run this check again.")))

    # Machine and user scopes disagreeing means services and shells see different stores.
    process_m = (env.get("process") or {}).get("OLLAMA_MODELS")
    user_m = (env.get("user") or {}).get("OLLAMA_MODELS")
    machine_m = (env.get("machine") or {}).get("OLLAMA_MODELS")
    values = {v for v in (process_m, user_m, machine_m) if v}
    if len(values) > 1:
        gaps.append(_gap("env.ollama_models_machine_project", "warning",
                         "environment.*.OLLAMA_MODELS",
                         f"OLLAMA_MODELS differs between scopes: {sorted(values)}.",
                         _fix(plat, "Keep one value: Settings > System > About > Advanced "
                                    "system settings > Environment Variables; set OLLAMA_MODELS "
                                    "once (the System entry needs administrator rights), then "
                                    "quit and restart Ollama from the tray.",
                              "Make `launchctl getenv OLLAMA_MODELS` and the shell value match "
                              "(run `launchctl setenv OLLAMA_MODELS <folder>` and fix the "
                              "export in ~/.zshrc), then quit and reopen Ollama.app.")))
    # The value a newly started Ollama sees: the process value, else user
    # (which overrides Machine on Windows), else Machine.
    effective_m = process_m or user_m or machine_m
    # A store inside a source project mixes gigabytes of weights with code.
    for scope, value in (("machine", machine_m), ("user", user_m), ("process", process_m)):
        if value and _inside_git_repo(Path(value)):
            # Fix for the owner's PC: a stale Machine value named the contacts
            # project while User and process named D:\Ollama\models. The old
            # advice ("move the store there") pointed at the project folder.
            # A value that is overridden, or a folder with no store in it, is
            # fixed by removing the variable; the folder is never touched.
            if _same(value, effective_m) and model_store.holds_store(value):
                fix = ("Quit Ollama. Make a new folder outside every source project, move only "
                       f"{_parts_text(value)} into it, then point OLLAMA_MODELS at the new "
                       f"folder and restart Ollama. Never move or delete {value} itself: it is "
                       "a source project.")
            else:
                admin = " (the System entry needs administrator rights)" if scope == "machine" else ""
                fix = (f"Remove the {scope} OLLAMA_MODELS variable{admin}; it is not the model "
                       f"folder in use. Do not move or delete {value}: it is a source project.")
            gaps.append(_gap("env.ollama_models_machine_project", "warning",
                             f"environment.{scope}.OLLAMA_MODELS",
                             f"The {scope} OLLAMA_MODELS folder sits inside a source project.",
                             fix))
            break

    stores = store.get("stores") or []
    with_models = [s for s in stores if s.get("models")]
    # Inactive stores holding models waste disk and confuse tools.
    if len(with_models) > 1:
        inactive = [s["path"] for s in with_models if not s.get("active")]
        # Which store the server really uses: its log first (what it started
        # with), then the app's model location, then the hub's active store.
        server_store = (server.get("OLLAMA_MODELS") or app.get("models")
                        or store.get("active_path"))
        all_paths = [s.get("path") for s in stores] + [store.get("active_path")]
        gaps.append(_gap("store.multiple", "warning", "model_store.stores",
                         f"{len(with_models)} model stores hold models; inactive: {inactive}. "
                         f"The Ollama server uses {server_store}.",
                         _store_cleanup_fix(inactive, server_store, all_paths)))
    for s in stores:
        # A configured store folder that does not exist means Ollama re-downloads.
        if s.get("active") and not s.get("exists"):
            gaps.append(_gap("store.active_missing", "error", "model_store.active_path",
                             f"The active model folder {s['path']} does not exist.",
                             "Create the folder or point OLLAMA_MODELS at the folder that "
                             "holds the models, then restart Ollama."))
        for m in s.get("models") or []:
            # A missing weight blob makes the model fail at load.
            if m.get("weight_blobs_present") is False:
                gaps.append(_gap("store.blob_missing", "error",
                                 f"model_store.stores[{s['path']}].models[{m['name']}]",
                                 f"Model {m['name']} has a manifest but its weight file is missing.",
                                 f"Download it again from the setup screen (ollama pull "
                                 f"{m['name']}), or remove it with ollama rm {m['name']}."))

    # Network exposure: app switch or a host bound to all interfaces.
    host = server.get("OLLAMA_HOST") or (env.get("process") or {}).get("OLLAMA_HOST") or ""
    if app.get("expose") or any(h in host for h in EXPOSED_HOSTS):
        gaps.append(_gap("ollama.network_exposed", "warning",
                         "ollama_settings.app.expose / server.OLLAMA_HOST",
                         "Ollama accepts connections from other machines on the network.",
                         _fix(plat, "Ollama tray icon > Settings: turn off \"Expose Ollama to "
                                    "the network\"; remove OLLAMA_HOST=0.0.0.0 from the "
                                    "environment variables; restart Ollama.",
                              "Ollama menu bar icon > Settings: turn off \"Expose Ollama to "
                              "the network\"; run `launchctl unsetenv OLLAMA_HOST`; reopen "
                              "Ollama.app.")))

    # Context length far above what the hub sends wastes VRAM on every load.
    ctx_values = [v for v in (app.get("context_length"), server.get("OLLAMA_CONTEXT_LENGTH"))
                  if str(v or "").isdigit()]
    if ctx_values and max(int(v) for v in ctx_values) > HUB_CONTEXT * CONTEXT_FACTOR:
        gaps.append(_gap("ollama.context_length", "warning",
                         "ollama_settings.app.context_length / server.OLLAMA_CONTEXT_LENGTH",
                         f"Default context length {max(int(v) for v in ctx_values)} is far above "
                         f"the {HUB_CONTEXT} the hub sends, which costs VRAM and speed.",
                         _fix(plat, f"Ollama tray icon > Settings: set Context length to "
                                    f"{HUB_CONTEXT}; remove OLLAMA_CONTEXT_LENGTH from the "
                                    "environment variables; restart Ollama.",
                              f"Ollama menu bar icon > Settings: set Context length to "
                              f"{HUB_CONTEXT}; run `launchctl unsetenv OLLAMA_CONTEXT_LENGTH`; "
                              "reopen Ollama.app.")))

    # The app's model folder differing from the active store means two stores in use.
    app_models = app.get("models")
    active = store.get("active_path")
    if app_models and active and Path(app_models) != Path(active):
        gaps.append(_gap("ollama.app_store_mismatch", "warning", "ollama_settings.app.models",
                         f"The Ollama app's model location {app_models} differs from the "
                         f"active store {active}.",
                         "Set the same folder in Ollama Settings > Model location and in "
                         "OLLAMA_MODELS, then restart Ollama."))

    installed = {m.get("name") for s in stores if s.get("active") for m in s.get("models") or []}
    for tag in expected_models or []:
        # A model the selection expects must be in the active store.
        if tag not in installed:
            gaps.append(_gap("models.missing", "error", "model_store.stores[active].models",
                             f"Model {tag} is selected but not installed.",
                             f"Download it from the setup screen (ollama pull {tag}); the "
                             "download size is shown before it starts."))

    gpu = profile.get("gpu") or {}
    system = profile.get("system") or {}
    # No usable GPU: translation runs on the CPU, many times slower.
    if _ok(gpu) and not gpu.get("devices"):
        gaps.append(_gap("gpu.none", "warning", "gpu.devices",
                         "No supported GPU was found; models will run on the CPU.",
                         _fix(plat, "Install or update the NVIDIA driver (it provides "
                                    "nvidia-smi); without an NVIDIA GPU expect slow runs.",
                              "Intel Macs run Ollama on the CPU only; an Apple Silicon Mac "
                              "uses its GPU automatically.")))
    if plat == "macos" and _ok(system) and system.get("apple_silicon") is False:
        gaps.append(_gap("gpu.mac_intel", "warning", "system.apple_silicon",
                         "This is an Intel Mac: Ollama runs models on the CPU only.",
                         "Use small models, or run the hub on an Apple Silicon Mac or a PC "
                         "with an NVIDIA GPU."))
    # D10: only reported when the policy could be read. What counts is what the
    # Ollama programs get: their own profile value, else the global one.
    policy = gpu.get("sysmem_fallback")
    overrides = gpu.get("sysmem_fallback_programs") or {}
    effective = {overrides.get(name, policy) for name in OLLAMA_PROGRAMS}
    if policy is not None and effective != {PREFER_NO_FALLBACK}:
        gaps.append(_gap("gpu.sysmem_fallback", "warning", "gpu.sysmem_fallback",
                         "NVIDIA Sysmem Fallback lets models spill into system RAM, which is slow.",
                         "NVIDIA Control Panel > Manage 3D settings > CUDA - Sysmem Fallback "
                         "Policy: Prefer No Sysmem Fallback."))

    ram = profile.get("ram") or {}
    total = ram.get("visible_total_bytes")
    # Too little RAM for a 7-9B model plus the hub.
    if isinstance(total, int) and total < MIN_RAM_BYTES:
        gaps.append(_gap("ram.low", "warning", "ram.visible_total_bytes",
                         f"{total / 1024 ** 3:.1f} GiB of RAM; 16 GiB or more is recommended.",
                         "Use models of 4B parameters or less, or add memory."))

    for vol in (profile.get("disk") or {}).get("volumes") or []:
        free = vol.get("free_bytes")
        # The model store drive needs room for downloads.
        if vol.get("role") == "model_store" and isinstance(free, int) and free < MIN_STORE_FREE_BYTES:
            gaps.append(_gap("disk.store_low", "warning", "disk.volumes[model_store].free_bytes",
                             f"{free / 1024 ** 3:.1f} GiB free on the model store drive; "
                             "20 GiB or more is recommended.",
                             # The store folder can be the Ollama install folder, so the
                             # advice names its subfolders, never the folder itself.
                             "Free space on that drive, or with Ollama quit move only the "
                             "store's blobs and manifests subfolders to a larger drive (see "
                             "the storage profile recommendation)."))

    py = profile.get("python") or {}
    version = str(py.get("version") or "")
    parts = tuple(int(p) for p in version.split(".")[:2] if p.isdigit())
    # The hub code targets 3.11 or later (contributor rules 4.5).
    if len(parts) == 2 and parts < MIN_PYTHON:
        gaps.append(_gap("python.old", "error", "python.version",
                         f"Python {version} is older than 3.11.",
                         _fix(plat, "Install Python 3.14 from python.org and run the hub with it.",
                              "Install Python 3.14 from python.org or with Homebrew "
                              "(`brew install python@3.14`).")))

    tools = (profile.get("tools") or {}).get("found") or {}
    # On Windows nvidia-smi is how the hub reads free VRAM before a load.
    if plat == "windows" and _ok(profile.get("tools")) and not tools.get("nvidia-smi"):
        gaps.append(_gap("tools.nvidia_smi_missing", "info", "tools.found.nvidia-smi",
                         "nvidia-smi is not on PATH, so free VRAM cannot be read before a load.",
                         "Install the NVIDIA driver; it adds nvidia-smi to "
                         "C:\\Windows\\System32."))
    return gaps
