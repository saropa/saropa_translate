"""``variety_preview``: regional varieties side by side, before anything is written (WS27 task 13, Design 8a).

Command (``scripts/translate.py variety_preview ...``)::

    variety_preview <project>                          # every region tag, text output
    variety_preview <project> --locale pt-PT           # one tag (repeatable)
    variety_preview <project> --json --limit 20        # variety-preview.v1, first 20 rows per tag
    variety_preview <project> --locale pt-PT --offset 20 --json   # the next page of one tag

Read only. It builds exactly the plan ``variants`` applies
(``generate.plan_varieties``, the same glossary merge), so the preview is
what a run writes, and it never calls ``commit_value``, ``apply_plan``,
``apply_varieties``, ``create_missing``, the adapt pass or any engine. It
writes no project file and nothing under ``.saropa-translate/``; it needs
no go-ahead and no Allow Changes. Each row's ``refusal`` comes from
``commit.blocking_findings``, which judges a text as ``commit_value``
would and writes nothing.

The model adapt pass is never previewed: a language with ``adapt`` on gets
the rule layer and ``adapt_not_previewed: true``.

Document: ``docs/contracts/variety-preview.v1.md``. Exit codes: 0 done; 2
usage or settings error (nothing on stdout).
"""
from __future__ import annotations

import difflib
import re
import sys

from hub.l10n import t
from hub.locale_tags import fold, language_of
from hub.memory._common import value_hash
from hub.memory.provenance import latest_by_key
from hub.project_config import ConfigError
from hub.settings import registry
from hub.variants import generate, varieties
from hub.variants.generate import plan_varieties
from hub.write.commit import ENGINE_BASE_COPY, ProjectRef, RefusedWrite, blocking_findings

from . import _common
from . import variants as variants_cli

NAME = "variety_preview"
HELP = "variants.preview.help"
SCHEMA = "variety-preview.v1"
# Rows per tag when --limit is not given (Design 8a: the cached check keeps only these).
DEFAULT_LIMIT = 20
# The most texts a fix list names per language; the screen's fix acts on them, and fix_list_totals
# says how many exist, so the screen can state what remains after one run.
FIX_MAX = 500
# Row order: text changes the reader must see first, then the full-file copies (Design 8a).
_ORDER = {generate.ACTION_WRITE: 0, generate.ACTION_REMOVE: 0, generate.ACTION_POST_EDIT: 0,
          generate.ACTION_COPY: 1}
# Plan actions that change no text: counted in the header, never rows.
_NOT_ROWS = (generate.ACTION_REVALIDATE, generate.ACTION_OUTDATE)
# Word segments: runs of non-space characters and the spaces between them, so a diff never splits a word.
_TOKENS = re.compile(r"\s+|\S+")


def configure(parser) -> None:
    """Arguments of ``variety_preview``."""
    parser.add_argument("project", help=t("variants.opt.project"))
    parser.add_argument("--locale", action="append", default=[], metavar="TAG", help=t("variants.opt.locale"))
    parser.add_argument("--limit", type=int, default=DEFAULT_LIMIT, metavar="N", help=t("variants.preview.opt.limit"))
    parser.add_argument("--offset", type=int, default=0, metavar="N", help=t("variants.preview.opt.offset"))
    parser.add_argument("--json", action="store_true", help=t("variants.opt.json"))


def word_diff(before: str | None, after: str | None) -> list[dict] | None:
    """*before* against *after* as word segments ``{text, change: same|removed|added}``; None without both.

    Computed here once so a screen only draws it (Design 8a). Equal runs are
    merged, so a sentence with one changed word is three segments.
    """
    # A removal has no result, and a text with no base (none today) has nothing to compare.
    if before is None or after is None:
        return None
    left, right = _TOKENS.findall(before), _TOKENS.findall(after)
    out: list[dict] = []

    def push(text: str, change: str) -> None:
        """Append *text*, joined to the previous segment when the change is the same."""
        if not text:
            return
        if out and out[-1]["change"] == change:
            out[-1]["text"] += text
        else:
            out.append({"text": text, "change": change})

    for op, i1, i2, j1, j2 in difflib.SequenceMatcher(a=left, b=right, autojunk=False).get_opcodes():
        if op == "equal":
            push("".join(left[i1:i2]), "same")
        else:
            # A replacement shows the old words struck and the new ones marked, in that order.
            push("".join(left[i1:i2]), "removed")
            push("".join(right[j1:j2]), "added")
    return out


def _made_by(latest: dict, item) -> str | None:
    """The tier word of the record that wrote the text on disk now, ``unknown`` without one, None for no text."""
    # Nothing in the file: nobody made it.
    if item.previous is None:
        return None
    rec = latest.get((item.ref.path, item.key))
    # Only a record of exactly this text speaks for it (a hand edit since has no record).
    if rec is None or rec.get("removed") or rec.get("value_hash") != value_hash(item.previous):
        return "unknown"
    return rec.get("tier") or "unknown"


def _refusal(project: ProjectRef, item) -> str | None:
    """The first check that would refuse this row's text, judged as ``commit_value`` would; None when it passes."""
    # A removal writes no text, so no check of a text can refuse it.
    if item.value is None:
        return None
    copy_of_base = item.base_text if item.engine == ENGINE_BASE_COPY else None
    try:
        blocking, _hard = blocking_findings(project, item.ref, item.key, item.locale, item.value,
                                            copy_of_base=copy_of_base)
    except RefusedWrite as exc:
        # The text or its file cannot be judged (the key left the English): the write would be refused too.
        return (exc.reasons or ["refused"])[0]
    return blocking[0] if blocking else None


def _row(project: ProjectRef, latest: dict, fallbacks: dict, item) -> dict:
    """One preview row (``variety-preview.v1`` ``rows[]``)."""
    refusal = _refusal(project, item)
    # Script varieties have no base text: the engine's text is what the rules change.
    left = item.base_text if item.base_text is not None else item.previous
    return {"path": item.ref.path, "resource": fallbacks.get((item.ref.path, item.locale), (None, None))[0],
            "fallback": fallbacks.get((item.ref.path, item.locale), (None, None))[1],
            "key": item.key, "english": item.english, "base_text": item.base_text, "current": item.previous,
            "result": item.value, "action": "refused" if refusal else item.action,
            "made_by_now": _made_by(latest, item), "refusal": refusal, "diff": word_diff(left, item.value)}


def _resource_of(project: ProjectRef, vplan) -> dict:
    """``(region file path, tag) -> (resource name, fallback)`` for every planned item."""
    names = {(name, tag): fallback for name, tag, fallback in vplan.resources}
    out: dict = {}
    for res in project.config.resources:
        # Each resource's files are discovered once (read only), then matched to the planned items.
        paths = {r.path for r in _refs(project, res)}
        for item in vplan.items:
            key = (item.ref.path, item.locale)
            # A file belongs to the resource that lists it and planned the item's tag.
            if key not in out and (res.name, item.locale) in names and item.ref.path in paths:
                out[key] = (res.name, names[(res.name, item.locale)])
    return out


def _refs(project: ProjectRef, res) -> list:
    """The files of resource *res* (adapter discovery, read only)."""
    from hub.adapters import get as get_adapter  # noqa: PLC0415

    return get_adapter(res.adapter).discover(project.root, res.cfg)


def _fix_lists(vplan) -> tuple[dict, dict, bool]:
    """The named texts behind each fix (Design 9): ``(lists, totals, cut)``.

    Each list keeps at most FIX_MAX texts *per language*; *totals* holds
    ``list -> language -> texts found`` so a screen can say how many remain
    after the texts one run takes, and *cut* says whether any language was cut.
    """
    lists = {name: rows for name, rows in vplan.fix_keys.items()}
    # Script varieties: texts made with a vocabulary row that has since changed (fix: Translate Again).
    if vplan.rules_changed:
        lists["rules_changed"] = list(vplan.rules_changed)
    out: dict = {}
    totals: dict = {}
    cut = False
    for name, rows in sorted(lists.items()):
        kept: list[dict] = []
        counts: dict[str, int] = {}
        for p, k, loc in rows:
            code = language_of(loc)
            counts[code] = counts.get(code, 0) + 1
            # Fix (WS27 follow-up): the cap was FIX_MAX per list over every language, so a language
            # listed late could get no named texts and its Translate Again had nothing to act on.
            # Capping per language gives every language its own share; the rest stay counted.
            if counts[code] <= FIX_MAX:
                kept.append({"resource": p, "key": k, "locale": loc})
        cut = cut or any(n > FIX_MAX for n in counts.values())
        out[name] = kept
        totals[name] = dict(sorted(counts.items()))
    return out, totals, cut


def document(project: ProjectRef, vplan, limit: int, offset: int) -> dict:
    """The ``variety-preview.v1`` document of *vplan* (rows paged per tag by *limit* and *offset*)."""
    config = project.config
    fallbacks = _resource_of(project, vplan)
    locales = []
    adapt_any = False
    for tag in (*vplan.locales, *vplan.script_locales):
        script = tag in vplan.script_locales
        code = language_of(tag)
        settings = config.varieties.get(code)
        # The model pass is never previewed: the rows are the rule layer only.
        adapt = bool(not script and settings is not None and settings.adapt)
        adapt_any = adapt_any or adapt
        items = [i for i in vplan.items if i.locale == tag and i.action not in _NOT_ROWS]
        # Writes and removals first, then copies; the plan's own order inside each group.
        items.sort(key=lambda i: _ORDER.get(i.action, 0))
        page = items[max(offset, 0):max(offset, 0) + max(limit, 0)]
        latest = latest_by_key(project.root, tag) if page else {}
        counts = variants_cli._script_row(vplan, tag) if script else variants_cli._locale_row(vplan, tag, config)
        locales.append({"locale": tag, "language": code, "base": vplan.bases.get(code), "kind":
                        "script" if script else "region", "counts": counts, "adapt_not_previewed": adapt,
                        "total_rows": len(items), "offset": max(offset, 0),
                        "rows": [_row(project, latest, fallbacks, item) for item in page]})
    lists, totals, cut = _fix_lists(vplan)
    return {"schema": SCHEMA, "project": project.name, "adapt_not_previewed": adapt_any, "locales": locales,
            "fix_lists": lists, "fix_list_totals": totals, "fix_lists_truncated": cut,
            "errors": [{"resource": p, "key": k, "locale": loc, "detail": d} for p, k, loc, d in vplan.errors]}


def _marked(segments: list[dict] | None, fallback: str | None) -> str:
    """A diff as one line, removed words as ``[-old-]`` and added ones as ``{+new+}`` (text output)."""
    if segments is None:
        return fallback or ""
    marks = {"same": "{}", "removed": "[-{}-]", "added": "{{+{}+}}"}
    return "".join(marks[s["change"]].format(s["text"]) for s in segments)


def _say(text: str) -> None:
    """One output line."""
    sys.stdout.write(text + "\n")


def _text(doc: dict) -> None:
    """The text form: per tag a header with the counts, then per row the English, the base and the result."""
    if not doc["locales"]:
        _say(t("variants.none_configured"))
        return
    for loc in doc["locales"]:
        _say(t("variants.preview.header", locale=loc["locale"], base=loc["base"] or "-", rows=loc["total_rows"]))
        if loc["adapt_not_previewed"]:
            _say(t("variants.preview.adapt_not_previewed"))
        for row in loc["rows"]:
            _say(t("variants.preview.row_english", string=row["key"], english=row["english"] or ""))
            _say(t("variants.preview.row_base", text=row["base_text"] if row["base_text"] is not None else
                   (row["current"] or "")))
            result = (t("variants.preview.uses_base") if row["result"] is None
                      else _marked(row["diff"], row["result"]))
            _say(t("variants.preview.row_result", action=row["action"], text=result))
            if row["refusal"]:
                _say(t("variants.preview.row_refused", check=row["refusal"]))
    for problem in doc["errors"]:
        _say(t("variants.error", path=problem["resource"], string=problem["key"], locale=problem["locale"],
               detail=problem["detail"]))


def run(args) -> int:
    """Run ``variety_preview``; returns the exit code. Nothing is written on any path."""
    # A negative page would silently show nothing; a tag no table knows would silently match nothing.
    if args.limit < 0 or args.offset < 0:
        _common.err(t("variants.preview.bad_page"))
        return _common.USAGE
    unknown = [tag for tag in args.locale if not variants_cli._known_tag(tag)]
    if unknown:
        _common.err(t("variants.unknown_locale", tags=", ".join(unknown), known=", ".join(
            varieties.all_variety_tags())))
        return _common.USAGE
    root = _common.hub_root(args)
    try:
        target = _common.resolve_project(args.project, root)
        project = ProjectRef.load(target.root, target.name, None, fallback=target.hub_config)
        glossary = variants_cli._glossary(args, project)
        # Exactly the plan a real variants run applies (same scope, same glossary).
        vplan = plan_varieties(project, args.locale, glossary=glossary)
    except (LookupError, registry.RegistryError, ConfigError, OSError, ValueError, RuntimeError) as exc:
        _common.err(t("write.config.error", error=str(exc)))
        return _common.USAGE
    doc = document(project, vplan, args.limit, args.offset)
    # --locale narrows the plan already; folding keeps any spelling of a tag working.
    if args.locale:
        wanted = {fold(tag) for tag in args.locale}
        doc["locales"] = [loc for loc in doc["locales"] if fold(loc["locale"]) in wanted]
    if args.json:
        _common.print_json(doc)
    else:
        _text(doc)
    return _common.OK
