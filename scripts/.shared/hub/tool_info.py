"""The tool's own version, read from the extension manifest.

One place for it: the problems export stamps it on its document, and the
saropa.com made-by records (``hub.adapters.html_tm``) stamp it on every
value the tool writes. Kept apart from both so the write path does not
import the problems export (and through it the health checks).
"""
from __future__ import annotations

import json
from pathlib import Path

# Where the manifest sits: a checkout keeps it in extension/, the installed copy one folder above the tool.
_PACKAGE_JSON = ("extension/package.json", "../package.json")
# This file is scripts/.shared/hub/tool_info.py: the tool folder is three folders up.
_TOOL_ROOT = Path(__file__).resolve().parents[3]


def tool_version() -> str | None:
    """The tool's version from the extension manifest, or None when no manifest is found.

    In a checkout the manifest is ``extension/package.json``; in the installed
    copy the tool folder sits inside the extension, beside its manifest.
    """
    for relative in _PACKAGE_JSON:
        try:
            data = json.loads((_TOOL_ROOT / relative).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            # Not this layout: try the next one.
            continue
        # Only a manifest that names a text version answers; anything else is not this tool's manifest.
        if isinstance(data, dict) and isinstance(data.get("version"), str):
            return data["version"]
    return None
