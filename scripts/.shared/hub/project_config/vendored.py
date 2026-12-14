"""Which folders hold code the project does not own (examples, dependencies, build output, test data).

One definition for the setup check that reports a translation resource inside such a folder
(``hub.health.setupchecks``) and for the ``point-resource`` change that corrects it (``projconf``). It lives
here, free of adapters and checks, so the settings command can import it cheaply.
"""
from __future__ import annotations

from pathlib import PurePosixPath

# Folder names (any case) that hold code the project does not own, examples, build output or test data.
# A translation resource inside one of them is almost never the project's own set. ``test`` and ``tests``
# stand for the test fixtures folder (``tests/fixtures``).
VENDORED_PARTS = frozenset({
    "dependency_overrides", "example", "examples", "node_modules", ".dart_tool", "vendor", "third_party",
    "build", "out", "dist", "fixtures", "fixture", "testdata", "test_fixtures", "__fixtures__", "test",
    "tests", "cache", ".cache", "site-packages", ".pub-cache",
})


def vendored_part(path: str) -> str | None:
    """The first vendored folder name in the folder part of *path*, or None.

    Only folders count, never the file's own name: ``lib/l10n/example.arb`` is not inside an example folder.
    """
    parts = PurePosixPath(str(path).replace("\\", "/")).parts[:-1]
    for part in parts:
        # Case-insensitive: Windows folders fold case, so ``Example`` and ``example`` are one folder.
        if part.lower() in VENDORED_PARTS:
            return part
    return None
