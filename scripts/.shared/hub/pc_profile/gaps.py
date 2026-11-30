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
from pathlib import Path

from hub.l10n import t
from hub.pc_profile.nvidia_drs import OLLAMA_PROGRAMS, PREFER_NO_FALLBACK

# Context the hub sends per request (plan 5.6): the default above it wastes VRAM.
HUB_CONTEXT = 4096
# "Far above": more than four times the hub's context.
CONTEXT_FACTOR = 4
# Below these the hub's local models do not fit or run slowly.
MIN_RAM_BYTES = 16 * 1024 ** 3
MIN_STORE_FREE_BYTES = 20 * 1024 ** 3
MIN_PYTHON = (3, 11)
# Where the NVIDIA driver puts nvidia-smi: a path, so it is not part of the translated text.
NVIDIA_SMI_FOLDER = "C:\\Windows\\System32"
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


def inside_git_repo(path: Path) -> bool:
    """True when *path* sits inside a git working tree (a source project)."""
    # Fix (WS22 item 6): a relative path, or a Windows path read on another
    # platform, has no real parents; walking it tested the current folder
    # instead and reported whatever repository the hub ran in.
    if not path.is_absolute():
        return False
    for folder in (path, *path.parents):
        # The first .git found going up marks a project folder.
        if (folder / ".git").exists():
            return True
    return False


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
    process_m = (env.get("process") or {}).get("OLLAMA_MODELS")
    user_m = (env.get("user") or {}).get("OLLAMA_MODELS")
    machine_m = (env.get("machine") or {}).get("OLLAMA_MODELS")
    values = {v for v in (process_m, user_m, machine_m) if v}
    if len(values) > 1:
        add("env.ollama_models_machine_project", "warning", "environment.*.OLLAMA_MODELS",
            "models_scopes", _fix_key(plat), values=sorted(values))
    # A store inside a source project mixes gigabytes of weights with code.
    for scope, value in (("machine", machine_m), ("user", user_m), ("process", process_m)):
        if value and inside_git_repo(Path(value)):
            add("env.ollama_models_machine_project", "warning",
                f"environment.{scope}.OLLAMA_MODELS", "models_in_project", scope=scope)
            break

    stores = store.get("stores") or []
    with_models = [s for s in stores if s.get("models")]
    # Inactive stores holding models waste disk and confuse tools.
    if len(with_models) > 1:
        inactive = [s["path"] for s in with_models if not s.get("active")]
        add("store.multiple", "warning", "model_store.stores", "store_multiple",
            count=len(with_models), inactive=inactive)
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
    active = store.get("active_path")
    if app_models and active and Path(app_models) != Path(active):
        add("ollama.app_store_mismatch", "warning", "ollama_settings.app.models", "app_store_mismatch",
            app=app_models, active=active)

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
    # D10: only reported when the policy could be read. What counts is what the
    # Ollama programs get: their own profile value, else the global one.
    policy = gpu.get("sysmem_fallback")
    overrides = gpu.get("sysmem_fallback_programs") or {}
    effective = {overrides.get(name, policy) for name in OLLAMA_PROGRAMS}
    if policy is not None and effective != {PREFER_NO_FALLBACK}:
        add("gpu.sysmem_fallback", "warning", "gpu.sysmem_fallback", "sysmem_fallback")

    ram = profile.get("ram") or {}
    total = ram.get("visible_total_bytes")
    # Too little RAM for a 7-9B model plus the hub.
    if isinstance(total, int) and total < MIN_RAM_BYTES:
        add("ram.low", "warning", "ram.visible_total_bytes", "ram_low", total=f"{total / 1024 ** 3:.1f}")

    for vol in (profile.get("disk") or {}).get("volumes") or []:
        free = vol.get("free_bytes")
        # The model store drive needs room for downloads.
        if vol.get("role") == "model_store" and isinstance(free, int) and free < MIN_STORE_FREE_BYTES:
            add("disk.store_low", "warning", "disk.volumes[model_store].free_bytes", "store_low",
                free=f"{free / 1024 ** 3:.1f}")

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
