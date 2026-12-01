"""Console helpers shared by the two root entry points, ``scripts/translate.py`` and ``scripts/build.py``.

Both open a numbered menu only when a person can answer it, and the
translation menu splits a typed argument line into flags. Kept here, in one
place, so the two entry points cannot drift apart on either rule.
"""
from __future__ import annotations

import os
import shlex
import sys

# Set by ``build.py`` for each step's child: a file where the step lists what it
# skipped, so the build summary never reports a step with a skipped part as plain PASS.
BUILD_NOTES_ENV = "SAROPA_BUILD_NOTES"


def add_build_note(text: str) -> None:
    """Append one line (``skipped: extension (no node_modules)``) to the build's notes file.

    Does nothing when the step runs on its own (no ``build.py`` parent set the
    variable): the step's console output already says the same thing.
    """
    path = os.environ.get(BUILD_NOTES_ENV, "")
    # No parent build is collecting notes; the printed line is the only record needed.
    if not path:
        return
    try:
        with open(path, "a", encoding="utf-8") as notes:
            notes.write(text.replace("\n", " ") + "\n")
    except OSError:
        # A lost note must not fail the step itself; the step's own line still reports the skip.
        pass


def stdin_is_console() -> bool:
    """Whether a person can answer a menu: stdin is a real interactive console.

    ``isatty()`` alone is not enough on Windows: the NUL device (``< NUL``, a
    scheduler, ``subprocess.DEVNULL``) is a character device and reports True,
    so a menu would open and read end-of-file. ``GetConsoleMode`` succeeds
    only on a real console input handle.
    """
    # No stdin at all (pythonw) or a pipe/file: never interactive.
    if sys.stdin is None or not sys.stdin.isatty():
        return False
    # Elsewhere a tty is a terminal a person types into.
    if os.name != "nt":
        return True
    import ctypes  # noqa: PLC0415 - Windows only
    import msvcrt  # noqa: PLC0415 - Windows only

    try:
        handle = msvcrt.get_osfhandle(sys.stdin.fileno())
    except (OSError, ValueError):
        # A stdin with no OS handle behind it cannot be a console.
        return False
    mode = ctypes.c_uint32()
    return bool(ctypes.windll.kernel32.GetConsoleMode(handle, ctypes.byref(mode)))


def split_args(line: str) -> list[str]:
    """Split a typed argument line like a shell would, keeping Windows backslashes.

    POSIX splitting treats a backslash as an escape and would mangle
    ``D:\\tmp\\run``, so on Windows the escape character is turned off and the
    rest of the POSIX quote rules stay. Raises ``ValueError`` on an unclosed
    quote.
    """
    # Non-Windows consoles get normal shell rules.
    if os.name != "nt":
        return shlex.split(line)
    # POSIX quote rules with the escape character turned off: quotes work
    # anywhere in a word and are removed, and a backslash is an ordinary
    # character, so Windows paths survive. Fix: non-POSIX shlex was used
    # before; it splits inside a quoted value that does not start the word,
    # so --out="D:\\my run" became two arguments with the quotes left in.
    lexer = shlex.shlex(line, posix=True)
    lexer.whitespace_split = True
    lexer.escape = ""
    # No comment character: a "#" in a value is data (shlex.split's default).
    lexer.commenters = ""
    return list(lexer)
