"""Translation memory user settings and their validation (WS12 task 8, owner guidance R32, D20, D21).

Three choices are user settings with stated defaults, edited on the
Configuration page or with ``translate.py settings set`` (contract C15):

| Setting | C15 path | Default |
|---|---|---|
| database file | ``shared.tm.database`` | ``tm.sqlite`` in ``shared.storage.tm`` when set, else in ``shared.storage.cache`` (the drive profile's folder, once the user applies it), else in the hub folder (``%LOCALAPPDATA%\\saropa-translate\\tm.sqlite``) |
| export repository | ``shared.tm.export_repo`` | a ``saropa_translate_data`` folder next to the hub repository |
| cross-project reuse | ``projects[].settings.tm`` (``share``, ``locales``) | ``exact``: share exact hits (D21 recommendation, plan 7.4) |

The one safety rule (plan 7.6, invariant 3): a changed location never
leads to an empty database being created where one is expected. The hub
folder holds ``tm.manifest.json``, written by the translation memory
service after each start and export, naming the database it last opened.
When that manifest exists, a new location must already hold a SQLite file;
otherwise the change is refused and the user is told to copy or move the
database first. Nothing here creates, opens or moves a database: these
functions only read file headers and the manifest.

Who writes the database is decision D19 (recommended: the Dart service
alone, readers open it read-only). These settings do not depend on that
answer: they name files, and any writer reads them through ``resolve``.
"""
from __future__ import annotations

import copy
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path, PureWindowsPath

import data_paths
from hub.project_config import schema as _config_schema
from hub.project_config._io import JsonFileError, read_object

LOCALE_TAG = _config_schema.LOCALE_TAG
# Section name in both the shared block and a project's settings.
SECTION = "tm"
DATABASE_FILE = "tm.sqlite"
MANIFEST_FILE = "tm.manifest.json"
MANIFEST_SCHEMA = "tm-manifest.v1"
EXPORT_FOLDER = "saropa_translate_data"
# The first 16 bytes of every SQLite 3 database file (sqlite.org file format, section 1.3.1).
SQLITE_HEADER = b"SQLite format 3\x00"
# Reuse modes (D21). "exact" shares exact hits of plan 7.4 rule 1 across
# projects; "off" keeps this project's lookups to its own rows. Fuzzy
# matches are never written, whatever the mode (plan 7.4 rule 4).
SHARE_EXACT = "exact"
SHARE_OFF = "off"
SHARE_MODES = (SHARE_EXACT, SHARE_OFF)
SHARED_KEYS = ("database", "export_repo")
PROJECT_KEYS = ("share", "locales")
SHARED_DEFAULT: dict = {"database": None, "export_repo": None}
PROJECT_DEFAULT: dict = {"share": SHARE_EXACT, "locales": {}}
# Where each resolved path came from, as the screen names it.
SOURCE_SETTING = "setting"
SOURCE_STORAGE_TM = "storage.tm"
SOURCE_STORAGE_CACHE = "storage.cache"
SOURCE_HUB_FOLDER = "hub folder"
SOURCE_NEXT_TO_HUB = "next to the hub repository"
# Location states.
READY = "ready"          # a SQLite file is there
NEW = "new"              # nothing there and no database expected: the service may create one
REFUSED = "refused"      # opening or creating here would break plan 7.6

# This file is scripts/.shared/hub/memory/tm_settings.py; the hub repository is four levels up.
HUB_REPO = Path(__file__).resolve().parents[4]


class TmSettingsError(RuntimeError):
    """The manifest exists but is damaged; nothing is guessed over it (invariant 3)."""


def _is_absolute(text: str) -> bool:
    """True for an absolute path on Windows (``D:\\x``, ``\\\\server\\share``) or on this machine."""
    # Windows is the target; the POSIX form keeps the cloud tests on temp folders honest.
    return PureWindowsPath(text).is_absolute() or Path(text).is_absolute()


def _is_network(path: Path) -> bool:
    """True for a Windows network path (``\\\\server\\share\\...``), judged from its text alone."""
    return str(path).startswith(("\\\\", "//"))


def _inside(child: Path, parent: Path) -> bool:
    """True when *child* is *parent* or below it, compared case-folded as on Windows."""
    # Fix: resolve() of a network path (\\server\share) asks the network for that server, which
    # took seconds per settings check and could hang offline. A network path can only reach a
    # folder on a drive letter through a loopback share, so the two count as apart, unresolved.
    if _is_network(child) != _is_network(parent):
        return False
    a = str(child.resolve()).casefold().rstrip("\\/")
    b = str(parent.resolve()).casefold().rstrip("\\/")
    return a == b or a.startswith((b + "\\", b + "/"))


# ----- shape validation (called by hub.settings.fields) -----------------


def _path_field(value: object, where: str) -> list[str]:
    """Null (use the default) or an absolute path."""
    # Null is the documented "use the default" value.
    if value is None:
        return []
    if not isinstance(value, str) or not value.strip():
        return [f"{where}: must be a path or null"]
    # A relative path would land under whatever folder the hub happens to run in.
    if not _is_absolute(value):
        return [f"{where}: must be an absolute path such as D:\\data\\tm.sqlite"]
    return []


def check_shared(value: object, where: str) -> list[str]:
    """Problems with the shared ``tm`` section (empty when valid)."""
    if not isinstance(value, dict):
        return [f"{where}: must be an object"]
    problems: list[str] = []
    for key in value:
        # A typo would silently leave the default in force.
        if key not in SHARED_KEYS:
            problems.append(f"{where}.{key}: unknown key; known: {', '.join(SHARED_KEYS)}")
    problems += _path_field(value.get("database"), f"{where}.database")
    repo = value.get("export_repo")
    found = _path_field(repo, f"{where}.export_repo")
    problems += found
    # Plan 7.6: the export (about 134 MB) goes to its own repository, never into the hub's.
    if not found and isinstance(repo, str) and Path(repo).is_absolute() and _inside(Path(repo), HUB_REPO):
        problems.append(f"{where}.export_repo: must be outside the hub repository (plan 7.6)")
    database = value.get("database")
    # A database inside a git repository could be committed by accident; its place is per machine.
    if isinstance(database, str) and Path(database).is_absolute() and _inside(Path(database), HUB_REPO):
        problems.append(f"{where}.database: must be outside the hub repository (plan 7.6)")
    return problems


def _mode(value: object, where: str) -> list[str]:
    """One of the reuse modes."""
    if value not in SHARE_MODES:
        return [f"{where}: must be one of {', '.join(SHARE_MODES)}"]
    return []


def check_project(value: object, where: str) -> list[str]:
    """Problems with a project's ``tm`` section: ``{"share": mode, "locales": {tag: mode}}``."""
    if not isinstance(value, dict):
        return [f"{where}: must be an object"]
    problems: list[str] = []
    for key in value:
        # A typo would silently leave sharing on.
        if key not in PROJECT_KEYS:
            problems.append(f"{where}.{key}: unknown key; known: {', '.join(PROJECT_KEYS)}")
    # A missing "share" means the default (a nested reset removes the key).
    if "share" in value:
        problems += _mode(value["share"], f"{where}.share")
    locales = value.get("locales", {})
    if not isinstance(locales, dict):
        return problems + [f"{where}.locales: must map locale tags to a mode"]
    seen: set[str] = set()
    for tag, mode in locales.items():
        at = f"{where}.locales.{tag}"
        if not LOCALE_TAG.match(tag):
            problems.append(f"{at}: {tag!r} is not a locale tag such as 'de' or 'pt-BR'")
        elif tag.lower() in seen:
            # "de" and "DE" name one locale; two entries would make the result depend on order.
            problems.append(f"{at}: listed twice (tags compare without case)")
        elif tag.lower() == "en":
            # US English is the source; it has no translations to share.
            problems.append(f"{at}: 'en' is the US English source, not a target")
        else:
            seen.add(tag.lower())
            problems += _mode(mode, at)
    return problems


# ----- resolution ---------------------------------------------------------


@dataclass(frozen=True)
class TmPaths:
    """The effective translation memory paths and where each came from."""

    database: Path
    database_source: str
    export_repo: Path
    export_source: str

    def as_dict(self) -> dict:
        """JSON-ready form for the Configuration page."""
        return {"database": str(self.database), "database_source": self.database_source,
                "export_repo": str(self.export_repo), "export_source": self.export_source}


def _section(shared: Mapping | None, name: str) -> dict:
    """One section of the shared block as a dict (absent or damaged shape: empty)."""
    value = (shared or {}).get(name)
    return value if isinstance(value, dict) else {}


def resolve(root: Path, shared: Mapping | None) -> TmPaths:
    """Effective paths for the hub folder *root* and the C15 shared block *shared*."""
    tm = _section(shared, SECTION)
    storage = _section(shared, "storage")
    if tm.get("database"):
        database, source = Path(tm["database"]), SOURCE_SETTING
    elif storage.get("tm"):
        # The storage role for the translation memory, set by the user or the drive profile.
        database, source = Path(storage["tm"]) / DATABASE_FILE, SOURCE_STORAGE_TM
    elif storage.get("cache"):
        # Plan task 8: the cache folder the drive profile recommends, once the user applies it.
        database, source = Path(storage["cache"]) / DATABASE_FILE, SOURCE_STORAGE_CACHE
    else:
        database, source = Path(root) / DATABASE_FILE, SOURCE_HUB_FOLDER
    if tm.get("export_repo"):
        export, export_source = Path(tm["export_repo"]), SOURCE_SETTING
    else:
        # data_paths keeps the export out of an installed extension, whose folder an update deletes.
        export, export_source = data_paths.beside_tool(EXPORT_FOLDER), SOURCE_NEXT_TO_HUB
    return TmPaths(database, source, export, export_source)


def reuse_mode(project_tm: Mapping | None, locale: str) -> str:
    """The reuse mode of one project for *locale*: the locale entry, else ``share``, else ``exact``."""
    tm = project_tm if isinstance(project_tm, Mapping) else {}
    locales = tm.get("locales") if isinstance(tm.get("locales"), Mapping) else {}
    for tag, mode in locales.items():
        # Tags compare without case, as the validator does.
        if tag.lower() == locale.lower() and mode in SHARE_MODES:
            return mode
    share = tm.get("share", SHARE_EXACT)
    return share if share in SHARE_MODES else SHARE_EXACT


def project_default() -> dict:
    """A fresh copy of the project default (sharing exact hits, no locale overrides)."""
    return copy.deepcopy(PROJECT_DEFAULT)


def shared_default() -> dict:
    """A fresh copy of the shared default (both paths null: use the defaults above)."""
    return copy.deepcopy(SHARED_DEFAULT)


# ----- the manifest and the location guard ------------------------------


@dataclass(frozen=True)
class Manifest:
    """What the service recorded after its last start or export (plan 7.6)."""

    database: Path
    rows: dict = field(default_factory=dict)
    user_version: int | None = None


def manifest_file(root: Path) -> Path:
    """``<hub folder>/tm.manifest.json``."""
    return Path(root) / MANIFEST_FILE


def read_manifest(root: Path) -> Manifest | None:
    """The manifest, or None when the service has never recorded one; damage raises TmSettingsError."""
    try:
        data = read_object(manifest_file(root), label=MANIFEST_FILE)
    except JsonFileError as exc:
        raise TmSettingsError(str(exc)) from exc
    # No manifest: no database has ever been opened on this machine.
    if data is None:
        return None
    database = data.get("database")
    if data.get("schema") != MANIFEST_SCHEMA or not isinstance(database, str) or not database.strip():
        raise TmSettingsError(f"{MANIFEST_FILE}: schema must be {MANIFEST_SCHEMA!r} with a database path")
    rows = data.get("rows", {})
    version = data.get("user_version")
    if not isinstance(rows, dict) or (version is not None and (isinstance(version, bool)
                                                               or not isinstance(version, int))):
        raise TmSettingsError(f"{MANIFEST_FILE}: rows must be an object and user_version a whole number")
    return Manifest(Path(database), dict(rows), version)


def is_sqlite(path: Path) -> bool:
    """True when *path* is a file that starts with the SQLite 3 header (read 16 bytes, open nothing)."""
    try:
        with open(path, "rb") as handle:
            return handle.read(len(SQLITE_HEADER)) == SQLITE_HEADER
    except OSError:
        return False


@dataclass(frozen=True)
class LocationCheck:
    """The state of one database location: ``ready``, ``new`` or ``refused`` with the reasons."""

    path: Path
    state: str
    problems: list[str] = field(default_factory=list)

    def as_dict(self) -> dict:
        """JSON-ready form."""
        return {"path": str(self.path), "state": self.state, "problems": list(self.problems)}


def check_location(root: Path, database: Path) -> LocationCheck:
    """Whether *database* may be opened (``ready``) or created (``new``) under the hub folder *root*.

    Plan 7.6: an empty database is never created where one is expected. A
    manifest means a database exists somewhere on this machine, so a missing
    file at the chosen path is refused, never treated as a fresh start.
    """
    path = Path(database)
    if path.is_dir():
        return LocationCheck(path, REFUSED, [f"{path.name}: is a folder; the setting names the database file"])
    if path.exists():
        # Something is there: it must be a SQLite database, never overwritten.
        if is_sqlite(path):
            return LocationCheck(path, READY)
        return LocationCheck(path, REFUSED, [f"{path.name}: exists but is not a SQLite database; it is never replaced"])
    manifest = read_manifest(root)
    # Fresh machine: nothing expected, so the service may create the file here.
    if manifest is None:
        return LocationCheck(path, NEW)
    if manifest.database.exists():
        moved = ("no database at the new location, and the translation memory is still at the old one; "
                 f"copy or move {manifest.database.name} there first (an empty database is never created "
                 "where one is expected, plan 7.6)")
        return LocationCheck(path, REFUSED, [moved])
    lost = ("the database recorded in tm.manifest.json is missing and there is none at the chosen location; "
            "restore it from a backup or the export (plan 7.6)")
    return LocationCheck(path, REFUSED, [lost])


def change_problems(root: Path, old_shared: Mapping | None, new_shared: Mapping | None) -> list[str]:
    """Problems with a settings change that moves the database; empty when the location is unchanged.

    Called by ``hub.settings`` for every change to ``shared.tm`` or
    ``shared.storage`` (both can move the database), after the shape checks.
    """
    old = resolve(root, old_shared).database
    new = resolve(root, new_shared).database
    # Same file: an unrelated field changed, so the location rule has nothing to say.
    if str(old).casefold() == str(new).casefold():
        return []
    try:
        found = check_location(root, new)
    except TmSettingsError as exc:
        return [str(exc)]
    return [f"shared.tm.database: {p}" for p in found.problems]


def describe(root: Path, shared: Mapping | None) -> dict:
    """Effective paths and the database state, for the Configuration page and ``settings show``."""
    paths = resolve(root, shared)
    try:
        location = check_location(root, paths.database).as_dict()
    except TmSettingsError as exc:
        # A damaged manifest is shown as a refusal, never hidden.
        location = {"path": str(paths.database), "state": REFUSED, "problems": [str(exc)]}
    return {**paths.as_dict(), "location": location}
