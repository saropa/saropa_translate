"""The ``--project PATH`` side of the old check scripts (one place for all five).

The scripts ported from saropa_lints only know that project's layout
(``src/i18n/locales`` plus ``package.nls``). With ``--project`` they instead
read whatever the hub knows about a project: its config (the project's own
``.saropa/translate/`` file, or the copy kept in the tool's data folder for a
registered project) and the format adapters, so ARB, VS Code and web
projects all work.

Nothing here writes. The one project write of these scripts (the README
table) lives in ``coverage_report``.

``hub`` is imported inside this module only, and the scripts import this
module lazily, so their old target mode keeps working without it.
"""
from __future__ import annotations

import json
import sys
from collections.abc import Iterable, Iterator
from dataclasses import dataclass
from pathlib import Path

HERE = Path(__file__).resolve().parent
SHARED = HERE.parent
# ``import hub...`` needs scripts/.shared; translate.py adds it, a direct run does not.
if str(SHARED) not in sys.path:
    sys.path.insert(0, str(SHARED))

from hub.project_folder import project_folder  # noqa: E402
from hub import adapters, project_config, settings  # noqa: E402
from hub.adapters import base  # noqa: E402
from hub.locale_tags import language_of  # noqa: E402
from hub.l10n import t  # noqa: E402
from hub.settings import paths, registry  # noqa: E402

# Exit codes of docs/contracts/README.md.
OK, FAILED, USAGE = 0, 1, 2
# Rows listed in one JSON document; the counts beside a cut list stay exact.
LIST_CAP = 200


class ProjectError(Exception):
    """The project is unknown or something in it cannot be read (exit 2, nothing on stdout)."""


@dataclass(frozen=True)
class Project:
    """One project to check: its name, folder, config and registry entry (None when unregistered)."""

    name: str
    root: Path
    config: project_config.ProjectConfig
    entry: registry.RegisteredProject | None


@dataclass(frozen=True)
class LocaleFile:
    """One language file read against one English file."""

    resource: str                 # resource name in the config
    ref: base.ResourceRef         # the language's file
    entries: list[base.Entry]     # one per English key; value None when absent
    extra: tuple[str, ...]        # keys the file holds that no English file of the resource has
    missing_file: bool            # the configured file does not exist


def _same(a: Path, b: Path) -> bool:
    """True when two paths name one folder (case-folded, as on Windows)."""
    return str(Path(a).resolve()).casefold() == str(Path(b).resolve()).casefold()


def data_folder(settings_dir: str | None = None) -> Path:
    """The tool's data folder for *settings_dir* (``--settings-dir``; None: the default), as ``open_project`` reads it.

    One reading for every script that passes the folder on to the hub (the
    coverage counts read acceptances from it), so a script never counts with
    another folder than the one its project came from.
    """
    return Path(settings.hub_root(settings_dir))


def open_project(arg: str, settings_dir: str | None = None) -> Project:
    """A registered name, a registered folder, or a folder holding ``.saropa/translate/``.

    A folder path is matched against the registry too: the screens pass the
    open folder, and a silently registered project keeps its config in the
    tool's data folder, which only the registry entry leads to.
    """
    hub = data_folder(settings_dir)
    try:
        projects = registry.load(hub)
    except registry.RegistryError as exc:
        raise ProjectError(str(exc)) from exc
    entry = registry.find(projects, arg)
    folder = Path(arg)
    if entry is None and folder.is_dir():
        entry = next((p for p in projects if _same(p.path, folder)), None)
    # Neither registered nor set up: there is nothing that says which files to read.
    if entry is None and not project_folder(folder).is_dir():
        raise ProjectError(t("cli.error.no_project", project=arg))
    root = entry.path if entry else folder.resolve()
    name = entry.name if entry else root.name
    fallback = paths.hub_config_file(hub, entry.name) if entry else None
    try:
        config = project_config.load(root, name, fallback=fallback)
    except project_config.ConfigError as exc:
        raise ProjectError("; ".join(exc.problems)) from exc
    return Project(config.name, root, config, entry)


def locale_files(project: Project, locales: Iterable[str] | None = None,
                 paths: Iterable[str] | None = None) -> Iterator[LocaleFile]:
    """Every configured language file, read through its format adapter.

    The language list comes from the config, never from a folder listing, so
    a missing file is reported (all keys missing) instead of skipped.
    *locales* narrows by tag, case-insensitively. *paths* narrows to files whose project-relative
    path is listed (forward slashes): the pre-commit hook passes only the staged catalogs so a
    problem in a file the commit does not touch never blocks it. An empty list selects nothing.
    """
    wanted = {x.lower() for x in locales} if locales else None
    # Normalize to the adapter's form: forward slashes, no leading "./".
    only = {p.replace("\\", "/").removeprefix("./") for p in paths} if paths is not None else None
    for resource in project.config.resources:
        try:
            yield from _resource_files(project.root, resource, wanted, only)
        except (base.AdapterError, KeyError, OSError) as exc:
            # Unreadable is never "nothing found".
            raise ProjectError(f"{resource.name}: {exc}") from exc


def _resource_files(root: Path, resource, wanted: set[str] | None,
                    only: set[str] | None = None) -> Iterator[LocaleFile]:
    """The language files of one resource (only those in *only* when it is given)."""
    adapter = adapters.get(resource.adapter)
    refs = adapter.discover(root, resource.cfg)
    sources = [r for r in refs if r.is_source]
    targets = [r for r in refs if not r.is_source and (wanted is None or r.locale.lower() in wanted)
              and (only is None or r.path in only)]
    for ref in targets:
        read: list[list[base.Entry]] = []
        missing = False
        for source in sources:
            try:
                read.append(adapter.read(root, ref, source))
            except base.MissingResourceError:
                missing = True
                # The English keys still have to be counted as missing; a missing
                # English file raises again here and stops the check.
                english = adapter.read(root, source, source)
                read.append([base.Entry(e.key, e.english, None, e.profile, e.meta) for e in english])
        # Extra keys are judged against all English files of the resource at once:
        # one language file may serve several of them.
        expected = {base.file_key(e) for entries in read for e in entries}
        held = [] if missing else adapter.ADAPTER.locale_keys(root, ref)
        extra = tuple(k for k in held if k not in expected)
        yield LocaleFile(resource.name, ref, [e for entries in read for e in entries], extra, missing)


def base_language(tag: str) -> str:
    """``zh`` for ``zh-TW``: the old detectors are keyed by language, not by region or script.

    Kept as a name for its callers; the reduction itself is ``locale_tags.language_of`` (WS27).
    """
    return language_of(tag)


def print_json(data: object) -> None:
    """The one JSON document on stdout, UTF-8."""
    # A Windows console or pipe may default to a code page that cannot hold the text.
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    sys.stdout.write(json.dumps(data, indent=2, ensure_ascii=False) + "\n")


def say(text: str) -> None:
    """One line of console text; a character the console cannot show must not stop the run."""
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stdout.write(text + "\n")


def fail(message: str) -> int:
    """Say why the check cannot run, on stderr, and return the usage exit code."""
    sys.stderr.write(f"{message}\n")
    return USAGE
