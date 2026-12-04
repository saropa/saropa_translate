"""``render``: one C5 audit to report files (WS08 interface; hub plan 10.2).

``render(audit, fmt, out) -> list[Path]`` writes into the folder *out* and
returns the files written, in a fixed order:

* ``md``: ``report.md``
* ``csv``: ``report_locales.csv`` (one row per project and locale),
  ``report_findings.csv`` (one row per finding) and
  ``report_other_problems.csv`` (what the Problems screen counts beyond the
  findings, R-P12)
* ``json``: ``report.json`` (the ``report-data.v1`` bundle)
* ``html``: ``report.html`` (the dashboard page with the bundle inlined)

Each file is written through a temp file and ``os.replace``, so a reader
never sees half a report.
"""
from __future__ import annotations

import json
import os
import tempfile
from collections.abc import Mapping
from pathlib import Path
from typing import Literal

from hub.audit import c5

from . import bundle as _bundle
from . import html_out, text_out

FORMATS = ("html", "md", "csv", "json")
Format = Literal["html", "md", "csv", "json"]
FILES = {"md": ("report.md",), "csv": ("report_locales.csv", "report_findings.csv", "report_other_problems.csv"),
         "json": ("report.json",), "html": ("report.html",)}


class RenderError(ValueError):
    """The input cannot be rendered in the asked format (for example CSV of an unreadable audit)."""


def _write_text(path: Path, text: str) -> None:
    """Write UTF-8 text with LF line ends atomically (LOCAL-VERIFY: os.replace over an open file on Windows)."""
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=path.name + ".", suffix=".tmp", dir=str(path.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(text)
        os.replace(tmp, path)
    except BaseException:
        # Never leave a stray temp file behind.
        Path(tmp).unlink(missing_ok=True)
        raise


def render(audit: Mapping | None, fmt: Format, out: Path, *, extras: _bundle.Extras | None = None,
           audit_error: str | None = None, locale: str | None = None, mode: str = _bundle.STATIC) -> list[Path]:
    """Write the report for *audit* in *fmt* into the folder *out*; return the paths written.

    *audit* must pass the C5 check; pass ``None`` with *audit_error* to
    render the error state (HTML, Markdown and JSON only: a CSV has no way
    to say "the audit could not be read" and is refused). *locale* picks the
    page catalog for HTML; Markdown follows the active ``hub.l10n`` locale.
    """
    if fmt not in FORMATS:
        raise RenderError(f"format must be one of {', '.join(FORMATS)}")
    # A document that breaks C5 would give numbers no audit produced.
    if audit is not None:
        problems = c5.check(audit)
        if problems:
            raise c5.C5Error(problems)
    elif fmt == "csv":
        raise RenderError("an unreadable audit has no CSV form")
    folder = Path(out)
    more = extras or _bundle.Extras()
    names = FILES[fmt]
    if fmt == "md":
        texts = [text_out.markdown(audit, levels_doc=more.levels, error=audit_error)]
    elif fmt == "csv":
        # The third file carries what the Problems screen counts beyond the findings (R-P12).
        texts = [text_out.locales_csv(audit), text_out.findings_csv(audit), text_out.other_csv(audit)]
    else:
        data = _bundle.build(audit, mode=mode, extras=more, audit_error=audit_error)
        if fmt == "json":
            texts = [json.dumps(data, indent=2, ensure_ascii=False) + "\n"]
        else:
            texts = [html_out.page(data, locale)]
    paths = [folder / name for name in names]
    for path, text in zip(paths, texts):
        _write_text(path, text)
    return paths
