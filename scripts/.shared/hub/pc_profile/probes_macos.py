"""macOS probes for the C14 profile (unverified on a real Mac; tested with fixtures).

Sources: ``sysctl`` (CPU, memory size, Apple Silicon flag), ``vm_stat``
(available memory), ``system_profiler SPDisplaysDataType -json`` (GPU),
``launchctl getenv`` (variables the Ollama app sees when started from the
Dock), ``Ollama.app/Contents/Info.plist`` (version), and the Ollama files
under ``~/.ollama`` and ``~/Library/Application Support/Ollama``. Ollama is
never run. On Apple Silicon the GPU shares system RAM (unified memory), so
the GPU's memory is reported as the RAM total.
"""
from __future__ import annotations

import json
import plistlib
import re

from hub.pc_profile.probes_common import Context, ENV_PREFIXES, filter_env, section
import safe_read  # noqa: E402 - scripts/.shared: reads that fail naming the file and purpose

SYSCTL_KEYS = ("machdep.cpu.brand_string", "hw.memsize", "hw.ncpu", "hw.optional.arm64",
               "hw.pagesize")
APP_LOCATIONS = ("/Applications/Ollama.app", "~/Applications/Ollama.app")
CLI_LOCATIONS = ("/usr/local/bin/ollama", "/opt/homebrew/bin/ollama")
# launchctl has no "list all" for getenv; these names are asked one by one.
LAUNCHCTL_NAMES = ("OLLAMA_MODELS", "OLLAMA_HOST", "OLLAMA_CONTEXT_LENGTH", "OLLAMA_ORIGINS",
                   "OLLAMA_NUM_PARALLEL", "OLLAMA_MAX_LOADED_MODELS", "OLLAMA_FLASH_ATTENTION",
                   "OLLAMA_KV_CACHE_TYPE", "OLLAMA_KEEP_ALIVE")


def sysctl(ctx: Context) -> dict:
    """Read the sysctl keys in one call; ``sysctl`` prints ``key: value`` lines."""
    code, out = ctx.run(["sysctl", *SYSCTL_KEYS])
    values = {}
    for line in out.splitlines():
        key, sep, value = line.partition(":")
        # Unknown keys (Intel Macs lack hw.optional.arm64) print an error line.
        if sep and key.strip() in SYSCTL_KEYS:
            values[key.strip()] = value.strip()
    # Nothing parsed and a failing exit: the tool itself failed.
    if code != 0 and not values:
        raise OSError(f"sysctl failed: {out.strip()[:200]}")
    return values


def parse_vm_stat(text: str, page_size: int) -> int | None:
    """Available bytes = free + inactive + speculative pages (what macOS can hand out)."""
    m = re.search(r"page size of (\d+) bytes", text)
    # vm_stat states its own page size; prefer it over sysctl.
    if m:
        page_size = int(m.group(1))
    pages = 0
    found = False
    for label in ("Pages free", "Pages inactive", "Pages speculative"):
        hit = re.search(rf"{label}:\s+(\d+)", text)
        if hit:
            pages += int(hit.group(1))
            found = True
    return pages * page_size if found else None


def parse_displays(text: str, unified_total: int | None) -> list:
    """GPU rows from ``system_profiler SPDisplaysDataType -json``."""
    data = safe_read.loads(text, "probes_macos.parse_displays")
    devices = []
    for item in data.get("SPDisplaysDataType", []):
        name = item.get("sppci_model") or item.get("_name")
        vram = item.get("spdisplays_vram") or item.get("spdisplays_vram_shared")
        total_mib = None
        m = re.match(r"(\d+)\s*(MB|GB)", str(vram or ""))
        # Discrete or Intel GPUs report VRAM as "8 GB" or "1536 MB".
        if m:
            total_mib = int(m.group(1)) * (1024 if m.group(2) == "GB" else 1)
        elif unified_total:
            # Apple Silicon reports no VRAM: the GPU uses the unified RAM.
            total_mib = unified_total // (1024 * 1024)
        # macOS has no separate GPU driver version; the Metal family is reported instead.
        devices.append({"name": name, "driver_version": None,
                        "metal_family": item.get("spdisplays_mtlgpufamilysupport"),
                        "cores": item.get("sppci_cores"), "vram_total_mib": total_mib,
                        "vram_free_mib": None, "unified_memory": not m and bool(unified_total)})
    return devices


def launchctl_env(ctx: Context) -> dict:
    """Values set with ``launchctl setenv`` (seen by apps started from the Dock)."""
    out = {}
    for name in LAUNCHCTL_NAMES:
        code, value = ctx.run(["launchctl", "getenv", name])
        # Empty output or a failing exit means the variable is not set there.
        if code == 0 and value.strip():
            out[name] = value.strip()
    return filter_env(out)


def find_app(ctx: Context) -> dict:
    """Ollama.app version from its Info.plist, plus the CLI link; nothing is run."""
    app = None
    for raw in APP_LOCATIONS:
        path = ctx.home / raw[2:] if raw.startswith("~/") else ctx.abs_path(raw)
        # The first bundle found is the one Launch Services starts.
        if path.is_dir():
            app = path
            break
    version = None
    if app is not None:
        plist = app / "Contents" / "Info.plist"
        # A bundle without Info.plist is damaged; version stays unknown.
        if plist.is_file():
            with plist.open("rb") as handle:
                info = plistlib.load(handle)
            version = info.get("CFBundleShortVersionString") or info.get("CFBundleVersion")
    cli = next((str(ctx.abs_path(c)) for c in CLI_LOCATIONS if ctx.abs_path(c).exists()), None)
    # A Homebrew install has a CLI but no app bundle; still installed.
    return {"installed": bool(app or cli), "version": version,
            "install_dir": str(app) if app else None, "executable": cli,
            "executable_exists": bool(cli), "app": str(app) if app else None}


def collect(ctx: Context) -> dict:
    """Every macOS section except ``model_store`` and ``disk`` (built by the collector)."""
    facts: dict = {}

    def system() -> dict:
        """CPU and architecture; Apple Silicon is flagged for unified memory."""
        facts.update(sysctl(ctx))
        arm = facts.get("hw.optional.arm64") == "1"
        return {"os": "macos", "platform": "macOS", "cpu": facts.get("machdep.cpu.brand_string"),
                "logical_processors": int(facts["hw.ncpu"]) if facts.get("hw.ncpu", "").isdigit()
                else None, "arch": "arm64" if arm else "x86_64", "apple_silicon": arm}

    def ram() -> dict:
        """Total from hw.memsize; available from vm_stat (snapshot)."""
        total = facts.get("hw.memsize")
        page = int(facts.get("hw.pagesize") or 4096)
        code, out = ctx.run(["vm_stat"])
        avail = parse_vm_stat(out, page) if code == 0 else None
        return {"visible_total_bytes": int(total) if total and total.isdigit() else None,
                "available_bytes": avail, "installed_total_bytes": None,
                "unified_memory": facts.get("hw.optional.arm64") == "1"}

    def gpu() -> dict:
        """Displays and GPU cores; unified memory on Apple Silicon."""
        code, out = ctx.run(["system_profiler", "SPDisplaysDataType", "-json"])
        # A failing system_profiler leaves the GPU unknown, not absent.
        if code != 0:
            raise OSError(f"system_profiler failed: {out.strip()[:200]}")
        unified = (int(facts["hw.memsize"]) if facts.get("hw.optional.arm64") == "1"
                   and facts.get("hw.memsize", "").isdigit() else None)
        return {"devices": parse_displays(out, unified), "sysmem_fallback": None}

    def environment() -> dict:
        """Process values and launchctl values (the app's view) per scope."""
        return {"process": filter_env(ctx.env), "user": launchctl_env(ctx), "machine": {}}

    support = ctx.home / "Library" / "Application Support" / "Ollama"
    # Order matters: system fills the sysctl facts that ram and gpu read.
    out = {"system": section(ctx, "sysctl " + " ".join(SYSCTL_KEYS), system)}
    out["ram"] = section(ctx, "sysctl hw.memsize; vm_stat", ram)
    out["gpu"] = section(ctx, "system_profiler SPDisplaysDataType -json", gpu)
    out["ollama"] = section(ctx, "Ollama.app Info.plist; CLI link (not run)", lambda: find_app(ctx))
    out["ollama_settings_paths"] = {"db": support / "db.sqlite",
                                    "log": ctx.home / ".ollama" / "logs" / "server.log",
                                    "legacy": None}
    out["environment"] = section(ctx, "os.environ; launchctl getenv " + ",".join(ENV_PREFIXES),
                                 environment)
    return out
