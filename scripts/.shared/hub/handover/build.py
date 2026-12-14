"""Build the plan, the briefs and the manifests of "Brief for AI Tool" (contract ``handover.v1``).

A brief tells an AI coding tool which texts of one language to fix, with the English source, the current
value, the rules it must obey and how the result is checked. It is built from one read of the project
(``problems_export.snapshot``), the repair engine's suggestions (to leave out what a rule can fix) and the
brand list. Nothing here writes a file; ``store`` saves, the command makes the backup first.

The manifest is what a later check compares against: per listed text its problem id, key, file, kind and
value as they were, and per listed file the file's hash and the hash of every text's value, so the check can
say which texts changed, which were removed and whether anything outside the brief changed.
"""
from __future__ import annotations

import hashlib
import secrets
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

from hub import problems_export as pe
from hub.adapters import base as adapter_base
from hub.health import catalogs
from hub.health import kinds as K
from hub.l10n import t
from hub.spans import brand_list
from hub.spans.parser import parse as parse_spans
from hub.spans.icu import SpanParseError
from hub.spans.render import iter_spans
from hub.tool_info import tool_version
from hub.validate import script as validate_script

from . import groups

SCHEMA_PLAN = "handover-plan.v1"
SCHEMA_BRIEF = "handover-brief.v1"
SCHEMA_MANIFEST = "handover-manifest.v1"
# Prefix of a brief id and of its backup run id: both are safe folder names and sort by time.
ID_PREFIX = "handover"
# Catalog keys per group, spelled out so the key scan sees every literal.
_TITLE = {groups.BRAND_NAMES: "handover.group.brand_names.title",
          groups.PLACEHOLDERS: "handover.group.placeholders.title",
          groups.UNTRANSLATED: "handover.group.untranslated.title",
          groups.WRONG_SCRIPT: "handover.group.wrong_script.title",
          groups.LABELS_LENGTHS: "handover.group.labels_lengths.title"}
_TASK = {groups.BRAND_NAMES: "handover.group.brand_names.task",
         groups.PLACEHOLDERS: "handover.group.placeholders.task",
         groups.UNTRANSLATED: "handover.group.untranslated.task",
         groups.WRONG_SCRIPT: "handover.group.wrong_script.task",
         groups.LABELS_LENGTHS: "handover.group.labels_lengths.task"}


@dataclass
class Plan:
    """What can be handed over: the briefs, the count a rule fixes first, and the read they came from."""

    snap: pe.Snapshot
    parts: list[groups.Part]
    fixable_by_rule: int

    @property
    def items(self) -> int:
        """Texts in all briefs."""
        return sum(len(p.rows) for p in self.parts)


def title_of(group: str) -> str:
    """The plain name of a group, for the screen and the brief."""
    return t(_TITLE[group])


def plan(snap: pe.Snapshot, hub: Path) -> Plan:
    """The briefs of *snap*; rows a rule can fix and known rows are left out (the first is counted)."""
    rows = [r for r in snap.rows if not r["known"]]
    # Broken rows, and warning rows a soft-check rule repairs (RULE_SOFT_CHECKS), are asked of the repair engine.
    repairs, _skipped = pe.suggestions(snap, rows, hub)
    grouped, fixable = groups.select(rows, set(repairs))
    return Plan(snap, groups.split(grouped), fixable)


def language_of(snap: pe.Snapshot, locale: str) -> str:
    """The language's name as the project calls it, else its tag."""
    return snap.names.get(locale, locale)


def plan_doc(p: Plan) -> dict:
    """The ``handover-plan.v1`` document."""
    return {"schema": SCHEMA_PLAN, "fixable_by_rule": p.fixable_by_rule, "items": p.items,
            "briefs": [{"group": x.group, "title": title_of(x.group), "locale": x.locale,
                        "language": language_of(p.snap, x.locale), "part": x.part, "parts": x.parts,
                        "items": len(x.rows), "items_in_group": x.items_in_group} for x in p.parts]}


def select_parts(p: Plan, locales: list[str], group_ids: list[str], part: int | None) -> list[groups.Part]:
    """The parts that match the filters (a locale tag compares as everywhere in the tool: case and - versus _)."""
    from hub.locale_tags import fold  # noqa: PLC0415

    wanted = {fold(x) for x in locales}
    return [x for x in p.parts
            if (not wanted or fold(x.locale) in wanted) and (not group_ids or x.group in group_ids)
            and (part is None or x.part == part)]


def new_id(now: datetime | None = None) -> str:
    """A brief id: prefix, UTC time, short random part. A safe folder name, and the backup run's name too."""
    stamp = (now or datetime.now(timezone.utc)).strftime("%Y%m%dT%H%M%SZ")
    return f"{ID_PREFIX}-{stamp}-{secrets.token_hex(4)}"


def sha(data: bytes | str) -> str:
    """sha256 hex of bytes or text."""
    return hashlib.sha256(data if isinstance(data, bytes) else data.encode("utf-8")).hexdigest()


@dataclass
class Values:
    """What the language files hold now, read from the files (not from the check)."""

    # (file, locale, key) -> (value or None, English, profile)
    texts: dict[tuple[str, str, str], tuple[str | None, str, str]]
    # file -> why it could not be read (invalid JSON, conflict markers); such a file has no entries here.
    unreadable: dict[str, str]


def file_values(snap: pe.Snapshot, files: set[str]) -> Values:
    """Every text of the language *files* (project-relative), read with the project's own adapters.

    The check lists only keys with a problem; a text that now has none has no row, yet a check must still say
    whether it changed. So the values are read from the files themselves, the way the check read them.
    """
    texts: dict[tuple[str, str, str], tuple[str | None, str, str]] = {}
    unreadable: dict[str, str] = {}
    config = snap.found.config
    if config is None or not files:
        return Values(texts, unreadable)
    try:
        resources = catalogs.discover(snap.found.folder, config)
    except catalogs.ReadError as exc:
        # No English file at all: nothing can be compared; every file is reported unreadable.
        return Values(texts, {f: str(exc) for f in files})
    for res in resources:
        for ref in res.targets:
            if ref.path not in files:
                continue
            for source in res.sources:
                try:
                    entries = res.adapter.read(snap.found.folder, ref, source)
                except adapter_base.MissingResourceError:
                    # A file that is gone has no entries; the check reports it by its path.
                    continue
                except adapter_base.AdapterError as exc:
                    unreadable[ref.path] = str(exc)
                    continue
                for e in entries:
                    texts.setdefault((ref.path, ref.locale, e.key), (e.value, e.english, e.profile))
    return Values(texts, unreadable)


def _placeholders(english: str, profile: str, project: str) -> list[str]:
    """The placeholders and tags of an English text, as written, once each (for the brief's rule list)."""
    try:
        parsed = parse_spans(english, profile, project=project)
    except (SpanParseError, ValueError):
        # A text the parser cannot read has no list; the English text itself is in the brief.
        return []
    seen: list[str] = []
    for _path, span in iter_spans(parsed):
        # Brand terms have their own rule; everything else the parser protects must come back unchanged.
        if span.kind != "dnt" and span.text not in seen:
            seen.append(span.text)
    return seen


def _terms_in(english: str, terms: tuple[str, ...]) -> list[str]:
    """The brand terms that occur in *english* (case-sensitive, as the brand check matches)."""
    return [x for x in terms if x in english]


def script_of(locale: str) -> dict:
    """``{"allowed": [...], "label": text|None}``: the script a value of *locale* is written in.

    ``allowed`` is empty for a Latin-script language and for one whose script the tool cannot tell; ``label``
    is None only in the second case, so the brief says "normal script" rather than guess.
    """
    allowed = validate_script._allowed_scripts(locale)  # noqa: SLF001 - the one table of scripts per language
    if allowed is None:
        return {"allowed": [], "label": None}
    return {"allowed": [x.title() for x in allowed], "label": ", ".join(x.title() for x in allowed) or "Latin"}


def _glossary_for(snap: pe.Snapshot, hub: Path, locale: str) -> list[dict]:
    """Glossary entries that have a translation for *locale*: ``{term, translation}``."""
    out = []
    for entry in pe.glossary_of(hub, snap.found.name):
        translation = (entry.get("translations") or {}).get(locale)
        if translation:
            out.append({"term": entry["term"], "translation": translation})
    return out


def _rules(part: groups.Part, terms: tuple[str, ...], script: dict) -> list[str]:
    """The rules the AI tool must obey, in words: the common ones, then those of the group."""
    rules = [t(f"handover.rules.common.{n}") for n in range(1, 5)]
    if part.group in (groups.BRAND_NAMES, groups.UNTRANSLATED) and terms:
        rules.append(t("handover.rules.brand", terms=", ".join(terms)))
    if part.group == groups.PLACEHOLDERS:
        rules.append(t("handover.rules.placeholders"))
    if part.group in (groups.WRONG_SCRIPT, groups.UNTRANSLATED):
        rules.append(t("handover.rules.script", script=script["label"]) if script["label"]
                     else t("handover.rules.script_none"))
    if part.group == groups.LABELS_LENGTHS:
        rules.append(t("handover.rules.labels"))
    if part.group == groups.UNTRANSLATED:
        rules.append(t("handover.rules.untranslated"))
    return rules


def brief_doc(p: Plan, part: groups.Part, brief_id: str, hub: Path, values: Values, generated_at: str) -> dict:
    """The ``handover-brief.v1`` document of one part."""
    snap = p.snap
    config = snap.found.config
    name = snap.found.name
    # The effective brand list (shipped + tool-wide + project + accepted), the one the brand check uses.
    terms = brand_list.effective(brand_list.SCOPE_PARSER, project=name,
                                 project_terms=config.dnt_terms if config is not None else (), root=hub)
    script = script_of(part.locale)
    items = []
    for row in part.rows:
        _value, english, profile = values.texts.get((row["file"], row["locale"], row["key"]), (None, row["english"], "generic"))
        item = {"id": row["id"], "key": row["key"], "file": row["file"], "line": row["line"], "kind": row["kind"],
                "checks": list(row["checks"]), "detail": row["detail"], "english": row["english"],
                "current": row["value"]}
        if part.group == groups.PLACEHOLDERS:
            item["placeholders"] = _placeholders(row["english"], profile, name)
        if part.group in (groups.BRAND_NAMES, groups.UNTRANSLATED):
            item["brand_terms"] = _terms_in(row["english"], terms)
        items.append(item)
    files: dict[str, int] = {}
    for row in part.rows:
        files[row["file"]] = files.get(row["file"], 0) + 1
    root = snap.found.folder
    return {"schema": SCHEMA_BRIEF, "id": brief_id, "generated_at": generated_at, "tool_version": tool_version(),
            "project": name, "group": part.group, "title": title_of(part.group), "locale": part.locale,
            "language": language_of(snap, part.locale), "part": part.part, "parts": part.parts,
            "items_in_group": part.items_in_group, "task": t(_TASK[part.group]),
            "register": pe.register_of(config), "glossary": _glossary_for(snap, hub, part.locale),
            "rules": _rules(part, terms, script), "brand_terms": list(terms), "script": script,
            "how_to_edit": [t("handover.how.1"), t("handover.how.2")],
            "verify": [t(f"handover.verify.{n}") for n in range(1, 4)],
            "files": [{"file": f, "path": str(root / f), "items": n} for f, n in files.items()],
            "items": items}


def manifest_doc(brief: dict, p: Plan, values: Values, backup_run: str, backup_root: str, *,
                 follow_up_of: str | None = None, root_run: str | None = None) -> dict:
    """The ``handover-manifest.v1`` document: the state the files had when the brief was made.

    *follow_up_of* is the id of the brief this one follows and *root_run* the backup run of the FIRST brief of the
    chain (the one Undo restores); both are absent for a first brief (``root_run`` alone is allowed: ``make --root-run``). Why recorded: the check of a follow-up
    must find the chain's single Undo record, and a manifest without them is a chain of one.
    """
    root = p.snap.found.folder
    files: dict[str, dict] = {}
    for entry in brief["files"]:
        path = root / entry["file"]
        keys = {key: sha(value if value is not None else "\x00missing")
                for (f, _loc, key), (value, _en, _pr) in values.texts.items() if f == entry["file"]}
        files[entry["file"]] = {"sha256": sha(path.read_bytes()) if path.is_file() else None, "keys": keys}
    # root_run alone is a valid chain (a re-make against an existing first run has no brief to follow);
    # follow_up_of without root_run never happens (the CLI always derives root_run), so it is not written.
    chain = {k: v for k, v in (("follow_up_of", follow_up_of), ("root_run", root_run)) if v and root_run}
    return {"schema": SCHEMA_MANIFEST, "id": brief["id"], **chain, "generated_at": brief["generated_at"],
            "project": brief["project"], "project_folder": str(root), "group": brief["group"],
            "title": brief["title"], "locale": brief["locale"], "language": brief["language"],
            "part": brief["part"], "parts": brief["parts"], "backup_run": backup_run, "backup_root": backup_root,
            "files": files,
            "items": [{"id": i["id"], "key": i["key"], "locale": brief["locale"], "file": i["file"],
                       "kind": i["kind"], "checks": i["checks"], "english": i["english"],
                       "from_value": i["current"]} for i in brief["items"]]}


def _code(text: str | None) -> str:
    """*text* as a fenced block that no backtick inside can close (a longer fence than any run inside)."""
    body = "" if text is None else text
    longest = run = 0
    for char in body:
        run = run + 1 if char == "`" else 0
        longest = max(longest, run)
    fence = "`" * max(3, longest + 1)
    return f"{fence}\n{body}\n{fence}"


def render_markdown(brief: dict) -> str:
    """The brief as one Markdown page to paste into an AI tool."""
    lines = [f"# {t('handover.md.title', title=brief['title'], language=brief['language'])}", "",
             t("handover.md.part", part=brief["part"], parts=brief["parts"], items=len(brief["items"]),
               id=brief["id"]), "",
             f"## {t('handover.md.task')}", "", brief["task"], ""]
    register = (brief.get("register") or {}).get("default")
    if register:
        lines += [t("handover.md.register", register=register), ""]
    lines += [f"## {t('handover.md.rules')}", ""] + [f"{n}. {text}" for n, text in enumerate(brief["rules"], 1)] + [""]
    if brief["glossary"]:
        lines += [f"## {t('handover.md.glossary')}", ""]
        lines += [f"- {g['term']} = {g['translation']}" for g in brief["glossary"]] + [""]
    lines += [f"## {t('handover.md.files')}", ""] + [f"- {f['path']} ({f['items']})" for f in brief["files"]] + [""]
    lines += [f"## {t('handover.md.how')}", ""] + [f"{n}. {text}" for n, text in enumerate(brief["how_to_edit"], 1)]
    lines += ["", f"## {t('handover.md.items')}", ""]
    for number, item in enumerate(brief["items"], 1):
        head = (t("handover.md.item_head", name=item["key"], file=item["file"], line=item["line"])
                if item["line"] else t("handover.md.item_head_noline", name=item["key"], file=item["file"]))
        lines += [f"### {number}. {head}", "", t("handover.md.problem", detail=item["detail"]), "",
                  f"{t('handover.md.english')}:", "", _code(item["english"]), "",
                  f"{t('handover.md.current')}:", "", _code(item["current"]), ""]
        if item.get("placeholders"):
            lines += [t("handover.md.placeholders", names=", ".join(item["placeholders"])), ""]
        if item.get("brand_terms"):
            lines += [t("handover.rules.brand_item", terms=", ".join(item["brand_terms"])), ""]
    lines += [f"## {t('handover.md.verify')}", ""] + [f"{n}. {text}" for n, text in enumerate(brief["verify"], 1)]
    return "\n".join(lines) + "\n"
