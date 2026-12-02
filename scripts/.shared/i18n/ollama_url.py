"""Where the local Ollama server listens, for the ported i18n tools.

Why: ``qwen_engine`` and ``semantic_check`` wrote ``localhost:11434`` as a
literal, so a person who moved Ollama to another port with ``OLLAMA_HOST`` got
"not running" (and the engine tried to start a second server).

Only the port is taken from ``OLLAMA_HOST``. The host stays this PC, the same
rule the hub engines follow (``hub.engines.ollama``): text to translate is
never sent to another machine because a variable says so.
"""
from __future__ import annotations

import os
from collections.abc import Mapping
from urllib.parse import urlsplit

# Ollama's own default port.
DEFAULT_PORT = 11434

# Host spellings that mean this PC: loopback, no host, and the wildcards a server binds.
_THIS_PC = frozenset({"", "localhost", "127.0.0.1", "::1", "0.0.0.0", "::"})


def local_base_url(environ: Mapping[str, str] | None = None) -> str:
    """``http://localhost:<port>``, with the port ``OLLAMA_HOST`` names for this PC.

    The variable is usually ``host:port`` or ``:port`` with no scheme. An unset
    or unreadable value, or one naming another machine, gives the default port.
    """
    if environ is None:
        value = os.environ.get("OLLAMA_HOST", "")
    else:
        value = environ.get("OLLAMA_HOST", "")
    value = value.strip().strip("\"'")
    port = DEFAULT_PORT
    if value:
        try:
            # urlsplit needs a scheme to see "host:port" as a network location.
            parts = urlsplit(value if "://" in value else f"http://{value}")
            # Another machine's port says nothing about the server on this PC.
            if (parts.hostname or "") in _THIS_PC:
                port = parts.port or DEFAULT_PORT
        except ValueError:
            # A port that is not a number: keep the default.
            pass
    return f"http://localhost:{port}"
