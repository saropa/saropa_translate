"""Current values of named texts, for the manual-issue rules.

A manual issue names one text (language file, key, language). The tool
closes it on its own only when that text's value has changed since the
issue was added and no check fires on it, so it needs the value now. The
same adapters as the project check read the files; only the language files
named by open manual issues are read.

Read only. A file that cannot be read gives no value for its texts (the
issue then stays as it is), never an empty value that would look changed.
"""
from __future__ import annotations

from pathlib import Path

from hub.adapters import base
from hub.health import catalogs

# A named text: (language file, key, language), all as the project writes them.
Text = tuple[str, str, str]


def read_values(folder: Path, config, wanted: set[Text]) -> dict[Text, str | None]:
    """Values of *wanted* texts that could be read: a string, or None when the file lacks the key.

    A text whose file is not one of the project's language files, or whose
    file could not be read, is left out of the result: unknown, not absent.
    """
    out: dict[Text, str | None] = {}
    # Nothing to look up (no open manual issue): read no file at all.
    if not wanted or config is None:
        return out
    by_file: dict[str, set[Text]] = {}
    for text in wanted:
        by_file.setdefault(text[0], set()).add(text)
    try:
        resources = catalogs.discover(Path(folder), config)
    except catalogs.ReadError:
        # The project's files cannot even be listed: every value stays unknown.
        return out
    for res in resources:
        for ref in res.targets:
            texts = by_file.get(ref.path)
            # Only the files a manual issue names are read.
            if not texts:
                continue
            found: dict[tuple[str, str], str | None] = {}
            readable = False
            for source in res.sources:
                try:
                    entries = res.adapter.read(Path(folder), ref, source)
                except (base.AdapterError, OSError, ValueError):
                    # One unreadable pair leaves its texts unknown; the others still count.
                    continue
                readable = True
                for entry in entries:
                    found[(entry.key, ref.locale)] = entry.value
            # Fix-by-design: an unreadable file must not make a text look emptied (and so "changed").
            if not readable:
                continue
            for text in texts:
                # The language must match too: one file path never holds two languages' values.
                if text[2] != ref.locale:
                    continue
                # A key English no longer has is gone from the file's entries: a change (None).
                out[text] = found.get((text[1], text[2]))
    return out
