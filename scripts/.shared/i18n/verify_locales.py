#!/usr/bin/env python3
"""Deterministic locale audit (stdlib only, no network).

Checks every non-English locale in both file families against English:
  * runtime: src/i18n/locales/<loc>.json (nested)   source en.json
  * manifest: package.nls.<loc>.json (flat)         source package.nls.json
Problem classes: missing, extra, empty, placeholder, identical, suspicious.
Exit code 1 if any problem is found (see --warn-identical).

``--project PATH`` checks a hub project instead (any catalog format, see
``project_mode``); with ``--json`` it prints one ``verify-locales.v1``
document: ``{schema, project, checked, totals: {class: n}, locales:
[{locale, counts}], problems: [{locale, resource, key, class, english, value,
detail}], problems_truncated}``. Exit 0 clean, 1 problems found, 2 cannot check.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parent
# saropa_translate: target and cache locations come from target_paths.py.
# The saropa_lints original derived them from this file's location, which
# pointed at the lints extension folder; see docs/PROVENANCE.md.
sys.path.insert(0, str(Path(__file__).resolve().parent))
import target_paths  # noqa: E402
from check_locale_garbage import expected_locales  # noqa: E402
import sys as _sys  # noqa: E402 - the shared folder must be importable before safe_read
from pathlib import Path as _Path  # noqa: E402
if str(_Path(__file__).resolve().parent.parent) not in _sys.path:
    _sys.path.insert(0, str(_Path(__file__).resolve().parent.parent))
import safe_read  # noqa: E402 - scripts/.shared: reads that fail naming the file and purpose
EXT = target_paths.target_root()
CLASSES = ["missing", "extra", "empty", "placeholder", "identical", "suspicious"]

# Short action labels: English values (lowercased) treated as button labels.
LABELS = {"dismiss", "cancel", "close", "ignore", "open", "apply", "ok", "save",
          "delete", "remove", "retry", "yes", "no", "skip", "done", "back",
          "next", "later", "refresh", "copy", "edit", "add", "show", "hide",
          "undo", "reset", "clear", "confirm", "continue", "install", "update"}
SENTENCE_PUNCT = re.compile(r"[.!?;。！？؟。।]|\.\.\.|…")
PH = re.compile(r"\{[A-Za-z_][\w.]*\}")
BACKTICK = re.compile(r"`[^`]*`")
MD_LINK = re.compile(r"\[[^\]]*\]\(([^)]*)\)")
URL = re.compile(r"(?:https?|command|file)://\S+|command:[\w.\-?=%&/,]+")
WORD = re.compile(r"[A-Za-z]{3,}")
# VS Code icon tokens such as "$(warning)"; a translated one renders as text.
CODICON = re.compile(r"\$\([^)]*\)")
# Product names kept in English by ruling, so they never count as untranslated.
# bad_translations.PRODUCT_NAMES is the same pair (it fails a translated name).
PRODUCT_NAMES = ("Package Vibrancy", "Code Health")


def flatten(obj, prefix=""):
    out = {}
    for k, v in obj.items():
        key = f"{prefix}{k}"
        if isinstance(v, dict):
            out.update(flatten(v, key + "."))
        else:
            out[key] = v
    return out


def load(path: Path):
    return flatten(safe_read.read_json(path, "verify_locales.load", encoding="utf-8"))


def tokens(s: str) -> dict:
    """Things that must match English exactly (as multisets)."""
    return {
        "placeholders": Counter(PH.findall(s)),
        "codicons": Counter(CODICON.findall(s)),
        "code": Counter(BACKTICK.findall(s)),
        "links": Counter(MD_LINK.findall(s)),
        "urls": Counter(URL.findall(s)),
    }


def placeholder_problems(en: str, loc: str) -> list[str]:
    a, b = tokens(en), tokens(loc)
    msgs = []
    for kind in a:
        if a[kind] != b[kind]:
            miss = list((a[kind] - b[kind]).elements())
            extra = list((b[kind] - a[kind]).elements())
            msgs.append(f"{kind}: missing={miss} extra={extra}")
    return msgs


def real_words(s: str, allowed_words: set) -> list[str]:
    s = BACKTICK.sub(" ", s)
    s = URL.sub(" ", s)
    s = PH.sub(" ", s)
    s = MD_LINK.sub(" ", s)
    for name in PRODUCT_NAMES:
        s = s.replace(name, " ")
    return [w for w in WORD.findall(s) if w.lower() not in allowed_words]


def is_short_label(en: str) -> bool:
    e = en.strip()
    if e.lower().rstrip(".…") in LABELS:
        return True
    return len(e) <= 16 and len(e.split()) <= 2 and not PH.search(e) and not SENTENCE_PUNCT.search(e)


def suspicious(en: str, loc: str):
    """Return (score, reason) or None for short labels that look wrong."""
    if not is_short_label(en):
        return None
    e, l = en.strip(), loc.strip()
    reasons, score = [], 0.0
    if len(l) > 3 * len(e) and len(l) >= 8:
        reasons.append(f"length {len(l)} > 3x English {len(e)}")
        score += len(l) / max(len(e), 1)
    if SENTENCE_PUNCT.search(l) and not SENTENCE_PUNCT.search(e):
        reasons.append("sentence punctuation")
        score += 5
    if len(l.split()) > 3 and len(e.split()) <= 2:
        reasons.append("more than 3 words")
        score += 2
    return (score, "; ".join(reasons)) if reasons else None


def load_allow(path: Path) -> dict:
    d = safe_read.read_json(path, "verify_locales.load_allow", encoding="utf-8") if path.exists() else {}
    return {
        "values": {v.lower() for v in d.get("values", [])},
        "words": {w.lower() for w in d.get("words", [])},
        "keys": list(d.get("keys", [])),
        "reviewed_ok": {l: set(v) for l, v in d.get("reviewed_ok", {}).items()},
    }


def key_allowed(key: str, patterns) -> bool:
    return any(key == p or (p.endswith("*") and key.startswith(p[:-1])) for p in patterns)


def audit_pair(en: dict, loc: dict, allow: dict, locale: str = "") -> dict:
    reviewed = allow.get("reviewed_ok", {}).get(locale, set())
    res = {c: [] for c in CLASSES}
    for k in sorted(en):
        if k not in loc:
            res["missing"].append({"key": k})
            continue
        ev, lv = en[k], loc[k]
        if not isinstance(lv, str):
            res["placeholder"].append({"key": k, "detail": "value is not a string"})
            continue
        if lv.strip() == "":
            if str(ev).strip() != "":
                res["empty"].append({"key": k})
            continue
        pm = placeholder_problems(str(ev), lv)
        if pm:
            res["placeholder"].append({"key": k, "detail": " | ".join(pm), "en": ev, "value": lv})
        if lv == ev and k not in reviewed and not key_allowed(k, allow["keys"]) and ev.strip().lower() not in allow["values"]:
            if real_words(ev, allow["words"]):
                res["identical"].append({"key": k, "en": ev})
        s = None if k in reviewed else suspicious(str(ev), lv)
        if s:
            res["suspicious"].append({"key": k, "en": ev, "value": lv, "score": round(s[0], 2), "reason": s[1]})
    for k in sorted(loc):
        if k not in en:
            res["extra"].append({"key": k})
    return res


def discover(ext: Path):
    fams = {
        "runtime": (ext / "src/i18n/locales/en.json",
                    lambda l: ext / f"src/i18n/locales/{l}.json"),
        "manifest": (ext / "package.nls.json",
                     lambda l: ext / f"package.nls.{l}.json"),
    }
    # Recorded locales stay in the list when their files are gone, so they report as missing.
    return fams, expected_locales(ext)


def run(ext: Path, allow_path: Path) -> dict:
    allow = load_allow(allow_path)
    fams, locales = discover(ext)
    report = {"locales": {}, "totals": {c: 0 for c in CLASSES}}
    for fam, (src, pathfn) in fams.items():
        en = load(src)
        for l in locales:
            p = pathfn(l)
            entry = report["locales"].setdefault(l, {})
            if not p.exists():
                entry[fam] = {"file_missing": True, **{c: [{"key": k} for k in sorted(en)] if c == "missing" else [] for c in CLASSES}}
                report["totals"]["missing"] += len(en)
                continue
            r = audit_pair(en, load(p), allow, l)
            entry[fam] = r
            for c in CLASSES:
                report["totals"][c] += len(r[c])
    return report


# ICU plural/select messages: the words inside their branches look like {names}
# to PH, so a correct translation of a branch would read as a lost placeholder.
# The hub's validators judge these; this simple comparison leaves them out.
ICU = re.compile(r"\{\s*\w+\s*,\s*(?:plural|select|selectordinal)\s*,")


def audit_project(project, allow: dict) -> dict:
    """The ``verify-locales.v1`` document of one hub project (read only)."""
    import project_mode  # lazy: the old target mode must not need the hub

    totals = {c: 0 for c in CLASSES}
    per_locale: dict[str, dict[str, int]] = {}
    problems: list[dict] = []
    checked = 0
    config = project.config
    for item in project_mode.locale_files(project):
        locale = item.ref.locale
        counts = per_locale.setdefault(locale, {c: 0 for c in CLASSES})
        english = {e.key: e.english for e in item.entries}
        values = {e.key: e.value for e in item.entries if e.value is not None}
        checked += len(values)
        # The project's do-not-translate terms stay English, so they are not "identical" findings.
        # Accepted terms (stored hub-side) stay English too; the hub list is imported on use, like project_mode.
        from hub.spans import brand_list  # noqa: PLC0415
        terms = (*config.dnt_terms, *brand_list.accepted(config.name))
        words = {w.lower() for term in terms for w in WORD.findall(term)}
        found = audit_pair(english, values, {**allow, "words": allow["words"] | words}, locale)
        # Extra keys come from the file itself; entries only ever carry English keys.
        found["extra"] = [{"key": k} for k in item.extra]
        # Keys the project keeps English on purpose are not gaps.
        found["missing"] = [x for x in found["missing"]
                            if not config.english_only_ok(item.resource, x["key"], locale)]
        found["identical"] = [x for x in found["identical"]
                              if not config.identical_ok(item.resource, x["key"], locale, english.get(x["key"]))]
        found["placeholder"] = [x for x in found["placeholder"] if not ICU.search(english.get(x["key"], ""))]
        for kind in CLASSES:
            counts[kind] += len(found[kind])
            totals[kind] += len(found[kind])
            for row in found[kind]:
                # Counts stay exact; only the listed rows are capped.
                if len(problems) < project_mode.LIST_CAP:
                    key = row["key"]
                    problems.append({"locale": locale, "resource": item.ref.path, "key": key, "class": kind,
                                     "english": english.get(key), "value": values.get(key),
                                     "detail": row.get("detail") or row.get("reason")})
    return {"schema": "verify-locales.v1", "project": project.name, "checked": checked, "totals": totals,
            "locales": [{"locale": k, "counts": v} for k, v in per_locale.items()],
            "problems": problems, "problems_truncated": sum(totals.values()) > len(problems)}


def run_project(args) -> int:
    """``--project``: check a hub project; writes nothing unless ``--json FILE`` names a file."""
    import project_mode  # lazy, as above

    try:
        allow = load_allow(Path(args.allow or HERE / "english_allowed.json"))
        # The shipped list's keys and reviewed entries name saropa_lints strings; they would
        # hide findings in another project, so they count only when --allow names a file.
        if not args.allow:
            allow = {**allow, "keys": [], "reviewed_ok": {}}
        doc = audit_project(project_mode.open_project(args.project, args.settings_dir), allow)
    except (project_mode.ProjectError, OSError, ValueError) as exc:
        return project_mode.fail(f"verify_locales: {exc}")
    failing = [c for c in CLASSES if not (c == "identical" and args.warn_identical)]
    bad = sum(doc["totals"][c] for c in failing)
    if args.json == "-":
        project_mode.print_json(doc)
    else:
        # A file after --json keeps its old meaning: write the report there.
        if args.json:
            out = target_paths.require_writable(args.json, "verify_locales --json")
            out.parent.mkdir(parents=True, exist_ok=True)
            out.write_text(json.dumps(doc, ensure_ascii=False, indent=1), encoding="utf-8")
        for row in doc["locales"]:
            counts = ", ".join(f"{c} {n}" for c, n in row["counts"].items() if n) or "clean"
            project_mode.say(f"{row['locale']}: {counts}")
        project_mode.say(f"{'FAIL' if bad else 'OK'}: {bad} problem(s)")
    return project_mode.FAILED if bad else project_mode.OK


def retired_hints(ext: Path, report: dict) -> list[str]:
    """One line per language that has no catalog file at all: the exact way out when it was retired.

    Why: a recorded language stays expected after its files are deleted (``expected_locales``), so
    removing a language on purpose would fail this check for good without saying how to end it.
    """
    record = ext / "src" / "i18n" / "locale_coverage.json"
    gone = sorted(code for code, families in report["locales"].items()
                  if families and all(f.get("file_missing") for f in families.values()))
    return [f'{code}: no catalog files, but {record} records this language. Retired on purpose: delete the '
            f'"{code}" entry under "locales" in that file. Deleted by mistake: restore its files.' for code in gone]


def summarize(report: dict) -> str:
    lines = [f"{'locale':<7}" + "".join(f"{c:>12}" for c in CLASSES)]
    for l, fams in sorted(report["locales"].items()):
        cnt = {c: sum(len(f[c]) for f in fams.values()) for c in CLASSES}
        lines.append(f"{l:<7}" + "".join(f"{cnt[c]:>12}" for c in CLASSES))
    lines.append(f"{'TOTAL':<7}" + "".join(f"{report['totals'][c]:>12}" for c in CLASSES))
    return "\n".join(lines)


def top_suspicious(report: dict, n=30):
    rows = []
    for l, fams in report["locales"].items():
        for fam, r in fams.items():
            for x in r["suspicious"]:
                rows.append({"locale": l, "family": fam, **x})
    rows.sort(key=lambda x: (-x["score"], x["locale"], x["key"]))
    return rows[:n]


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--json", nargs="?", const="-",
                    help="write the report to this path; with --project and no path, print it")
    # None, not the default folder, so an explicit --ext beside --project can be refused.
    ap.add_argument("--ext", help="extension root (default: the configured target)")
    ap.add_argument("--project", help="check a project: its folder or registered name")
    ap.add_argument("--settings-dir", help="the tool's data folder (for --project)")
    ap.add_argument("--allow", help="allow list (default: english_allowed.json)")
    ap.add_argument("--warn-identical", action="store_true",
                    help="do not fail on 'identical' (still reported)")
    args = ap.parse_args(argv)
    if args.project:
        # Two different things to check: refuse rather than silently pick one.
        if args.ext:
            ap.error("use --project or --ext, not both")
        return run_project(args)
    # Without a project there is no document for stdout.
    if args.json == "-":
        ap.error("--json needs a file path without --project")
    args.allow = args.allow or str(HERE / "english_allowed.json")
    # Refuse an unset or protected target before reading anything.
    ext = target_paths.require_target("verify_locales", args.ext or str(EXT))
    if args.json:
        target_paths.require_writable(args.json, "verify_locales --json")
    report = run(ext, Path(args.allow))
    report["top_suspicious"] = top_suspicious(report)
    if args.json:
        Path(args.json).parent.mkdir(parents=True, exist_ok=True)
        Path(args.json).write_text(json.dumps(report, ensure_ascii=False, indent=1), encoding="utf-8")
    print(summarize(report))
    for line in retired_hints(ext, report):
        print(line)
    failing = [c for c in CLASSES if not (c == "identical" and args.warn_identical)]
    bad = sum(report["totals"][c] for c in failing)
    print(f"\n{'FAIL' if bad else 'OK'}: {bad} problem(s)")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
