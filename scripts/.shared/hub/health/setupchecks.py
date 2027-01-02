"""Setup checks: a project's translation settings that point at the wrong place, or disagree with the disk.

Four checks, each a settings note of the project check (``--doctor``) so it reaches the Problems screen
through the existing issue list, and each with its fix in the same card (owner rule: no warning without
its fix):

* ``setup.resource_in_vendored_folder``: a settings resource whose English file sits inside a vendored,
  example, dependency, build or cache folder although the project holds a better set elsewhere (a real
  case: the resource ``app`` pointed at ``dependency_overrides/arb_translate/example_l10n`` instead of
  ``lib/l10n``). Fix button: Point Resource at the detected folder (``projconf change --op point-resource``).
* ``setup.languages_not_listed``: language files found on disk beside a configured resource whose
  language the project's list does not include (nb, bg, el, fi, sv in that case). Fix button: Add the
  languages to This Project (``projconf change --op add-locales``). Adding a language never starts a
  translation.
* ``setup.language_file_missing``: a configured language with no file on disk. No hub action creates a
  single language file (a translation run creates it), so the card says so in a plain sentence.
* ``setup.language_lists_unclear``: the project's own language lists (Python tables, Dart, Android, iOS, Gradle)
  cannot be told apart or read, so new languages are not added to them automatically (``hub.write.locale_detect``).
  The card names the file and says to add the language there by hand. When the lists are clear, no note is made:
  the check's ``language_lists`` field says plainly that new languages are added automatically.

This module only reads: it lists folders and file names through the shared detection and never runs a
model. The same functions give the ``projconf`` ops their plan, so what the button promises and what the
click changes are computed by one definition.
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from typing import Mapping, Sequence

from hub.locale_tags import fold
from hub.project_config import detect
from hub.project_config.vendored import VENDORED_PARTS, vendored_part  # noqa: F401 - re-exported for callers

RULE_VENDORED = "setup.resource_in_vendored_folder"
RULE_UNLISTED = "setup.languages_not_listed"
RULE_NO_FILE = "setup.language_file_missing"
RULE_LISTS_UNCLEAR = "setup.language_lists_unclear"
# The project's old ``.saropa-translate`` folder was moved to ``.saropa/translate`` (low: nothing to fix) or could
# not be moved completely (medium: the card says what to close or change).
RULE_FOLDER_MOVED = "setup.project_folder_moved"
RULE_FOLDER_LEFT = "setup.project_folder_left_behind"
# Every rule id this module can emit (the notefix test checks each has its own fix and title). The first two
# have a button and issue words of their own (hub.cli.issues._SETUP_WORDED); keep them first.
RULE_IDS = (RULE_VENDORED, RULE_UNLISTED, RULE_NO_FILE, RULE_LISTS_UNCLEAR, RULE_FOLDER_MOVED, RULE_FOLDER_LEFT)

# A resource in the wrong folder reads the wrong files for the whole project: broken. Languages left out of
# the list and a language file a run will create are warnings.
SEVERITY_VENDORED = "high"
SEVERITY_UNLISTED = "medium"
SEVERITY_NO_FILE = "medium"
# Languages the tool cannot add to the project's lists by itself: a run leaves them out, so a warning.
SEVERITY_LISTS_UNCLEAR = "medium"


@dataclass(frozen=True)
class Repoint:
    """One resource inside a vendored folder and the set it should point at."""

    name: str
    old_source: str
    # The vendored folder name that matched (``example``), for the sentence.
    part: str
    # The detected set to point at; None when the project holds no better set (no fix is offered then).
    candidate: detect.Detected | None


def resource_view(resource: object) -> dict:
    """A settings resource as a plain dict, whether it is a parsed ``Resource`` or a raw settings entry."""
    # A parsed resource keeps its settings in ``cfg``; its name and adapter are separate fields.
    if hasattr(resource, "cfg"):
        return {**resource.cfg, "name": resource.name, "adapter": resource.adapter}
    return dict(resource)  # type: ignore[arg-type]


def _depth(source: str) -> int:
    """Folder depth of a project-relative file, so the shallower of two equal sets wins."""
    return len(PurePosixPath(source).parts)


def best_candidate(resource: Mapping, found: Sequence[detect.Detected]) -> detect.Detected | None:
    """The set outside every vendored folder with the most language files, for the same format as *resource*.

    The English file is the project's template language, so a set's language count is the number of files
    that belong to it. A tie goes to the shallower folder, then to the path, so the answer never depends on
    the order the walk found them in.
    """
    # Detection finds only ``*_en`` / ``en`` templates; a resource with another template cannot be matched.
    if str(resource.get("source_tag") or detect.SOURCE_TAG).lower() != detect.SOURCE_TAG:
        return None
    options = [d for d in found if d.adapter == resource.get("adapter") and not d.catalogs
               and vendored_part(d.source) is None and d.source != resource.get("source")]
    if not options:
        return None
    return sorted(options, key=lambda d: (-len(d.locales), _depth(d.source), d.source))[0]


def vendored_resources(resources: Sequence[Mapping], found: Sequence[detect.Detected]) -> list[Repoint]:
    """Every resource whose English file is inside a vendored folder, with its best replacement (or None)."""
    out: list[Repoint] = []
    for res in resources:
        source = res.get("source")
        # Page texts (catalogs glob) and resources with no file are not judged here.
        if not isinstance(source, str) or not source:
            continue
        part = vendored_part(source)
        if part is not None:
            out.append(Repoint(str(res.get("name")), source, part, best_candidate(res, found)))
    return out


def fixable_vendored(resources: Sequence[Mapping], found: Sequence[detect.Detected]) -> list[Repoint]:
    """The vendored resources that have a better set: only these are reported, so every note has its button.

    A resource alone in an example folder may be the project's real set (a package whose app lives in
    ``example/``); with no better set on disk nothing is certain, so nothing is said.
    """
    return [r for r in vendored_resources(resources, found) if r.candidate is not None]


def _on_disk(resource: Mapping, found: Sequence[detect.Detected]) -> dict[str, str]:
    """Hub tag -> file tag of the language files beside *resource*'s English file, as detection sees them."""
    for item in found:
        if item.source == resource.get("source"):
            return dict(item.locales)
    return {}


def unlisted_languages(project_locales: Sequence[str], resources: Sequence[Mapping],
                       found: Sequence[detect.Detected]) -> list[str]:
    """Languages with a file beside a configured resource that the project's list leaves out, in disk order.

    A resource that sits in a vendored folder with a better set elsewhere is skipped: its first fix is to
    point it at the right folder, and offering the example folder's languages would add the wrong ones.
    """
    listed = {fold(tag) for tag in project_locales}
    skip = {r.name for r in fixable_vendored(resources, found)}
    out: list[str] = []
    for res in resources:
        if res.get("name") in skip:
            continue
        for tag in _on_disk(res, found):
            if fold(tag) not in listed and tag not in out:
                out.append(tag)
                listed.add(fold(tag))
    return out


def missing_files(folder: Path, project_locales: Sequence[str], resources: Sequence[Mapping],
                  found: Sequence[detect.Detected]) -> list[tuple[str, str, str]]:
    """``(resource, language, project-relative file)`` of every configured language with no file on disk.

    The path is the one the adapters read (pattern plus the file tag), so a language spelled ``pt_BR`` on
    disk is not reported as missing. A resource with a pattern the adapters refuse is left to the other
    checks, and one inside a vendored folder with a better set is skipped like in ``unlisted_languages``.
    """
    # Imported here, not at the top: ``projconf`` imports this module for its ops and must not import adapters.
    from hub.adapters import base  # noqa: PLC0415

    skip = {r.name for r in fixable_vendored(resources, found)}
    out: list[tuple[str, str, str]] = []
    for res in resources:
        if res.get("name") in skip or not res.get("pattern"):
            continue
        cfg = {**res, "locales": list(res.get("locales") or project_locales)}
        try:
            pairs = base.locale_list(cfg)
            for locale, file_tag in pairs:
                relative = base.locale_path(cfg, file_tag)
                # A file that exists in any letter case counts (Windows folds case, other systems may not).
                if not (folder / relative).is_file():
                    out.append((str(res.get("name")), locale, relative))
        except base.AdapterConfigError:
            # A malformed list or pattern is reported by the settings check itself.
            continue
    return out


def point_label_args(plan: Repoint) -> dict:
    """The folder a Point Resource button names: the candidate's folder, project-relative with forward slashes."""
    assert plan.candidate is not None
    folder = PurePosixPath(plan.candidate.source).parent.as_posix()
    return {"folder": "." if folder in ("", ".") else folder}


def resources_of(config: object) -> list[dict]:
    """The resources of a parsed ``ProjectConfig`` as plain dicts (empty when there are no settings)."""
    if config is None:
        return []
    return [resource_view(r) for r in config.resources]


def _language_file(item: detect.Detected, file_tag: str) -> str:
    """The project-relative file of one language of a detected set (its pattern with the file tag filled in)."""
    return item.pattern.replace("{file_tag}", file_tag)


def folder_notes(folder: Path) -> list[dict]:
    """The notes about the project's old ``.saropa-translate`` folder: moved just now, or files left behind.

    Calling :func:`hub.project_folder.project_folder` is what moves the folder, so a project opened only by the
    health check still gets moved and the person is told. Nothing is said when there was nothing to move, and
    a move seen by an earlier check is not repeated (the report belongs to one process).
    """
    # Imported here: the move module loads git and path rules the pure functions above do not need.
    from hub import project_folder as pf  # noqa: PLC0415
    from hub.l10n import t  # noqa: PLC0415

    pf.project_folder(folder)
    report = pf.last_report(folder)
    if report is None:
        return []
    out: list[dict] = []
    old = f"{pf.OLD_PROJECT_FOLDER}"
    if report.left_behind:
        # A protected project is told apart: only the owner can allow changes there.
        key = "health.setup.folder_protected" if report.reason == "protected" else "health.setup.folder_left"
        out.append({"rule_id": RULE_FOLDER_LEFT, "severity": "medium",
                    "evidence": f"{old}/{report.left_behind[0]}",
                    "detail": t(key, count=len(report.left_behind), old=old, new=pf.PROJECT_FOLDER)})
    if report.moved or report.backed_up:
        # Evidence is the backup folder when files were set aside, so the path in the card opens it.
        evidence = f"{pf.PROJECT_FOLDER}/{pf.MERGE_BACKUP}" if report.backed_up else pf.PROJECT_FOLDER
        key = "health.setup.folder_moved_git" if report.tracked else "health.setup.folder_moved"
        out.append({"rule_id": RULE_FOLDER_MOVED, "severity": "low", "evidence": evidence,
                    "detail": t(key, count=len(report.moved), saved=len(report.backed_up), old=old,
                                new=pf.PROJECT_FOLDER)})
    return out


def notes(folder: Path, config: object, found: Sequence[detect.Detected]) -> list[dict]:
    """The setup notes of a project in the shape of every settings note (``fix`` and ``title`` are added later).

    *found* is the catalog sets detection finds in the folder (``configcheck.files.detected``). A project
    with no settings has nothing configured to be wrong, so it gets no notes.
    """
    # Imported here: the catalog loader is not needed by the pure functions above.
    from hub.l10n import t  # noqa: PLC0415

    resources = resources_of(config)
    if not resources:
        return []
    out: list[dict] = []
    # 1. A resource inside a vendored or example folder while a better set exists.
    for plan in fixable_vendored(resources, found):
        assert plan.candidate is not None
        out.append({"rule_id": RULE_VENDORED, "severity": SEVERITY_VENDORED, "evidence": plan.old_source,
                    "detail": t("health.setup.vendored", resource=plan.name, folder=plan.part,
                                better=str(PurePosixPath(plan.candidate.source).parent),
                                count=len(plan.candidate.locales))})
    # 2. Languages on disk that the project's list leaves out: one note per language, at its file.
    listed = list(config.locales)
    for tag in unlisted_languages(listed, resources, found):
        # The set that holds this language's file names the evidence file.
        for res in resources:
            item = next((d for d in found if d.source == res.get("source") and tag in d.locales), None)
            if item is not None:
                out.append({"rule_id": RULE_UNLISTED, "severity": SEVERITY_UNLISTED,
                            "evidence": _language_file(item, item.locales[tag]),
                            "detail": t("health.setup.unlisted", language=tag, resource=str(res.get("name")))})
                break
    # 3. A configured language with no file.
    for name, locale, relative in missing_files(folder, listed, resources, found):
        out.append({"rule_id": RULE_NO_FILE, "severity": SEVERITY_NO_FILE, "evidence": relative,
                    "detail": t("health.setup.no_file", language=locale, resource=name)})
    # 4. The project's own language lists cannot be found or read: new languages would not be added to them.
    unclear = language_lists(folder, config)
    if unclear["state"] == "unclear":
        out.append({"rule_id": RULE_LISTS_UNCLEAR, "severity": SEVERITY_LISTS_UNCLEAR, "evidence": unclear["file"],
                    "detail": unclear["text"]})
    return out


def language_lists(folder: Path, config: object) -> dict:
    """What the check says about the project's own language lists: ``{state, text, file, files, choices}``.

    ``state`` is ``found`` (new languages are added to them automatically), ``none`` (the project names its
    languages in no list the tool knows, so there is nothing to add) or ``unclear`` (``file`` holds a list the tool
    cannot write).
    The text is the plain sentence the card shows; for ``unclear`` it names the file and why, and the fix
    sentence (``health.fix.setup.language_lists_unclear``) says what to do about it. Reads files only.
    """
    from hub.l10n import t  # noqa: PLC0415 - see notes()
    from hub.write import locale_detect  # noqa: PLC0415 - the write layer's reader, loaded on use

    found = locale_detect.lists_for(folder, config)
    files = sorted({entry.file for entry in found.entries})
    if found.state == locale_detect.FOUND:
        return {"state": found.state, "text": t("health.lists.found", files=", ".join(files)), "file": "", "files": files,
                "choices": [{"kind": c.kind, "files": list(c.files), "best": c.best} for c in found.choices]}
    if found.state == locale_detect.NONE:
        return {"state": found.state, "text": t("health.lists.none"), "file": "", "files": []}
    # ``choices``: the files that competed (Setup > Languages shows the picker with ``best``, the tool's own choice,
    # preselected), also in the found state, so a person can correct the choice.
    choices = [{"kind": c.kind, "files": list(c.files), "best": c.best} for c in found.choices]
    return {"state": found.state, "text": t("health.lists.unclear", file=found.file, why=found.detail),
            "file": found.file, "files": files, "choices": choices}


def _language_label(config: object, tags: Sequence[str]) -> str:
    """The button's words for the languages to add: their names when three or fewer, else the count."""
    from hub.l10n import t  # noqa: PLC0415 - see notes()
    from hub.prompts import languages as _languages  # noqa: PLC0415

    if len(tags) > 3:
        return t("issues.setup.add_many", count=len(tags))
    names = []
    for tag in tags:
        try:
            names.append(_languages.name(tag))
        except _languages.UnknownLanguage:
            # No name known: the tag itself is still an honest label.
            names.append(tag)
    return t("issues.setup.add", languages=", ".join(names))


def fix_for_rule(rule: str, folder: Path, config: object, found: Sequence[detect.Detected]) -> dict | None:
    """The one-click fix of a setup rule as ``{op, value, label}`` for ``projconf change``, or None.

    Computed from the settings and the disk as they are now, with the same functions the notes use, so the
    button always names what its click will change. None for the language-with-no-file rule (a translation run
    creates the file: its card says so in a sentence) and when nothing is left to fix (the next check closes
    the issue).
    """
    from hub.l10n import t  # noqa: PLC0415 - see notes()

    resources = resources_of(config)
    if not resources:
        return None
    if rule == RULE_VENDORED:
        plans = fixable_vendored(resources, found)
        if not plans:
            return None
        plan = plans[0]
        return {"op": "point-resource", "value": f"{plan.name}={plan.candidate.source}",
                "label": t("issues.setup.point", **point_label_args(plan))}
    if rule == RULE_UNLISTED:
        tags = unlisted_languages(list(config.locales), resources, found)
        if not tags:
            return None
        return {"op": "add-locales", "value": "\n".join(tags), "label": _language_label(config, tags)}
    if rule == RULE_LISTS_UNCLEAR:
        # The same automatic choice as the Fix button of a skipped language.
        if language_lists(folder, config)["state"] != "unclear":
            return None
        return {"op": "set-locale-lists", "value": "auto", "label": t("issues.setup.lists")}
    return None
