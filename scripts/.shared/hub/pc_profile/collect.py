"""Build the full C14 profile from the platform probes.

Why a separate collector: the model store, disk and Ollama settings parts
are the same on Windows and macOS once the platform probe has named the
folders, so they are built here once.
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

from hub.pc_profile import model_store, schema
from hub.pc_profile.gaps import authoritative_store
from hub.pc_profile.probes_common import (Context, disk_section, ollama_settings_section,
                                          filter_env, python_section, section, tools_section)


def platform_name() -> str:
    """``windows``, ``macos`` or ``other`` for the running interpreter."""
    # sys.platform is fixed per build and needs no process (platform.mac_ver may).
    if sys.platform.startswith("win"):
        return "windows"
    if sys.platform == "darwin":
        return "macos"
    return "other"


def default_context() -> Context:
    """Context for a real run on this machine."""
    return Context(platform_name=platform_name(), env=dict(os.environ),
                   home=Path(os.path.expanduser("~")))


def _active_store(ctx: Context, env_section: dict) -> Path:
    """The store Ollama uses: process OLLAMA_MODELS, else the per-user default."""
    value = (env_section.get("process") or {}).get("OLLAMA_MODELS", "").strip()
    # Ollama gives the variable priority over its default folder.
    if value:
        return Path(value)
    return ctx.home / ".ollama" / "models"


def build_profile(ctx: Context, reg=None) -> dict:
    """Run every probe for *ctx*; each section fails alone (C14)."""
    # Platform probes supply system, gpu, ram, ollama, environment and the app file paths.
    if ctx.platform_name == "windows":
        from hub.pc_profile import probes_windows
        parts = probes_windows.collect(ctx, reg)
    elif ctx.platform_name == "macos":
        from hub.pc_profile import probes_macos
        parts = probes_macos.collect(ctx)
    else:
        # Linux and others: only the portable sections; the rest say so.
        note = {"error": f"no probe for platform {ctx.platform_name!r}"}
        parts = {name: {"measured": ctx.now(), "source": "none", **note}
                 for name in ("system", "gpu", "ram", "ollama")}
        parts["environment"] = section(ctx, "os.environ", lambda: {
            "process": filter_env(ctx.env), "user": {}, "machine": {}})
        parts["ollama_settings_paths"] = {"db": ctx.home / ".ollama" / "db.sqlite",
                                          "log": ctx.home / ".ollama" / "logs" / "server.log",
                                          "legacy": None}
    paths = parts.pop("ollama_settings_paths")
    profile: dict = {"profile_version": schema.PROFILE_VERSION, "created": ctx.now(),
                     "platform_name": ctx.platform_name}
    profile.update(parts)
    profile["python"] = python_section(ctx)
    profile["tools"] = tools_section(ctx)
    profile["ollama_settings"] = ollama_settings_section(ctx, paths["db"], paths["log"],
                                                         paths.get("legacy"))
    env = profile["environment"]
    # Fix: the owner's configured store (server log, user variable, app setting) decides which store is
    # "active"; the process variable alone was a stale snapshot and the default folder was a guess.
    configured = authoritative_store(profile)
    active = Path(configured) if configured else _active_store(ctx, env)
    app =(profile["ollama_settings"].get("app") or {})
    # Other stores: the default folder, the app's model location, other scopes.
    extra = [ctx.home / ".ollama" / "models", app.get("models"),
             profile["ollama_settings"].get("legacy_model_location"),
             (env.get("user") or {}).get("OLLAMA_MODELS"),
             (env.get("machine") or {}).get("OLLAMA_MODELS")]

    def stores() -> dict:
        """Read the active store and every other known store."""
        found = model_store.candidate_stores(active, extra)
        return {"active_path": str(active),
                "stores": [model_store.read_store(p, i == 0) for i, p in enumerate(found)]}

    profile["model_store"] = section(ctx, "manifests/<host>/<namespace>/<model>/<tag> files", stores)
    profile["disk"] = disk_section(ctx, {"model_store": str(active), "home": str(ctx.home)})
    # Keep the C14 order for readers that print sections in sequence.
    ordered = {k: profile[k] for k in ("profile_version", "created", "platform_name")}
    ordered.update({name: profile[name] for name in schema.SECTIONS})
    return ordered
