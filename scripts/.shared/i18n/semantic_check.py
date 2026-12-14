#!/usr/bin/env python3
"""Rank shipped translations by cross-lingual meaning similarity (report only).

Complements bad_translations.py, which only sees mechanical defects. NLLB's measured
failure mode is subtle word-sense errors that look fine on the surface; a multilingual
embedding model places a faithful translation close to its English source and a
wrong-sense one farther away, so the lowest-similarity pairs are the review queue.

No translation is performed: this embeds both strings with a local Ollama embedding
model (default ``bge-m3``, multilingual) and compares cosine similarity. It is NOT an
MT pipeline and writes nothing to the translation cache. Output is advisory (soft):
precision is UNMEASURED, so nothing here auto-deletes or gates CI.

  python semantic_check.py --locales de,ja --limit 200 --out <folder>/semantic_check.json
  python semantic_check.py --project <folder or name> [--locales de] [--json]

``--project`` reads a hub project (see ``project_mode``) and writes a file
only when ``--out`` is given. ``--json`` prints ``semantic-check.v1``:
``{schema, project, model, checked, rows: [{locale, resource, key, english,
value, similarity}]}``, ``--limit`` lowest rows per language. Both forms run
a model, so both need the owner's go-ahead.
"""
from __future__ import annotations

import argparse
import errno
import http.client
import json
import math
import sys
import urllib.error
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))  # sibling imports work as script or module

from verify_locales import discover, flatten  # noqa: E402  (path tweak first)
import target_paths  # noqa: E402
import ollama_url  # noqa: E402
import machine_defaults  # noqa: E402  (scripts/.shared, put on sys.path by target_paths)
import sys as _sys  # noqa: E402 - the shared folder must be importable before safe_read
from pathlib import Path as _Path  # noqa: E402
if str(_Path(__file__).resolve().parent.parent) not in _sys.path:
    _sys.path.insert(0, str(_Path(__file__).resolve().parent.parent))
import safe_read  # noqa: E402 - scripts/.shared: reads that fail naming the file and purpose

# This PC's server, on the port OLLAMA_HOST names (see ollama_url).
OLLAMA_URL = ollama_url.local_base_url() + "/api/embed"
DEFAULT_MODEL = "bge-m3"
BATCH = 32  # strings per request; keeps each HTTP body small on an 8 GB GPU


def cosine(a: list[float], b: list[float]) -> float:
    """Cosine similarity; 0.0 for a zero vector so a degenerate embedding sorts
    as maximally suspicious instead of raising ZeroDivisionError."""
    na = math.sqrt(sum(x * x for x in a))
    nb = math.sqrt(sum(y * y for y in b))
    if na == 0.0 or nb == 0.0:
        return 0.0
    return sum(x * y for x, y in zip(a, b)) / (na * nb)


def embed(texts: list[str], model: str) -> list[list[float]]:
    """Embed *texts* via the local Ollama server, batched. Raises on any failure
    (server down, model missing) -- a silent empty result would read as 'no
    suspicious translations' (the parser-silent-empty trap)."""
    vectors: list[list[float]] = []
    for i in range(0, len(texts), BATCH):
        body = json.dumps({"model": model, "input": texts[i:i + BATCH]}).encode()
        req = urllib.request.Request(OLLAMA_URL, body, {"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=120) as resp:
            data = safe_read.loads(resp.read().decode("utf-8"), "semantic_check.embed")
        got = data.get("embeddings")
        if not got or len(got) != len(texts[i:i + BATCH]):
            raise RuntimeError(f"embed: unexpected response shape for batch at {i}")
        vectors.extend(got)
    return vectors


def collect_pairs(ext: Path, locales: set[str] | None) -> dict[str, list[tuple[str, str, str]]]:
    """{locale: [(key, english, translated)]} for prose strings that differ from
    English. Identical strings (brand, acronym) carry no signal and are skipped."""
    fams, all_locales = discover(ext)
    out: dict[str, list[tuple[str, str, str]]] = {}
    for fam, (src, pathfn) in fams.items():
        en = flatten(safe_read.read_json(src, "semantic_check.collect_pairs", encoding="utf-8"))
        for locale in all_locales:
            if locales and locale not in locales:
                continue
            p = pathfn(locale)
            if not p.is_file():
                continue
            loc = flatten(safe_read.read_json(p, "semantic_check.collect_pairs", encoding="utf-8"))
            for key, ev in en.items():
                lv = loc.get(key)
                if isinstance(ev, str) and isinstance(lv, str) and lv != ev and ev.strip():
                    out.setdefault(locale, []).append((f"{fam}:{key}", ev, lv))
    return out


def rank(pairs: list[tuple[str, str, str]], model: str, limit: int) -> list[dict]:
    """Lowest-similarity pairs first (most likely meaning drift)."""
    if not pairs:
        return []
    ev = embed([p[1] for p in pairs], model)
    lv = embed([p[2] for p in pairs], model)
    scored = [
        {"key": k, "en": e, "value": v, "similarity": round(cosine(a, b), 4)}
        for (k, e, v), a, b in zip(pairs, ev, lv)
    ]
    scored.sort(key=lambda r: r["similarity"])
    return scored[:limit]


def project_pairs(project, locales: set[str] | None) -> dict[str, list[tuple[tuple[str, str], str, str]]]:
    """{locale: [((file, key), english, translated)]} of a hub project, as collect_pairs does."""
    import project_mode  # lazy: the old target mode must not need the hub

    out: dict[str, list[tuple[tuple[str, str], str, str]]] = {}
    for item in project_mode.locale_files(project, locales):
        for e in item.entries:
            # Missing, empty and identical values carry no meaning to compare.
            if e.value and e.value != e.english and e.english.strip():
                out.setdefault(item.ref.locale, []).append(((item.ref.path, e.key), e.english, e.value))
    return out


# Network error numbers that mean nothing answers at the address (the Windows socket codes beside the usual ones).
_UNREACHABLE = frozenset(getattr(errno, name) for name in
                         ("ENETDOWN", "ENETUNREACH", "EHOSTDOWN", "EHOSTUNREACH", "EADDRNOTAVAIL", "ECONNREFUSED",
                          "ECONNRESET", "ECONNABORTED", "EPIPE") if hasattr(errno, name))
_UNREACHABLE_WIN = frozenset({10049, 10050, 10051, 10053, 10054, 10061, 10064, 10065})
# The follow-up question after an unclear failure; the version request is answered at once, even mid-run.
PING_TIMEOUT_S = 3.0


def _transport_reason(exc: Exception) -> Exception | None:
    """What went wrong on the way to the server, or None when *exc* is not such a failure.

    An HTTP error status is a server's answer, and a file error of the project is not the network's.
    """
    if isinstance(exc, urllib.error.HTTPError):
        return None
    if isinstance(exc, urllib.error.URLError):
        return exc.reason if isinstance(exc.reason, Exception) else None
    if isinstance(exc, (ConnectionError, TimeoutError, http.client.HTTPException)):
        return exc
    if isinstance(exc, OSError) and (exc.errno in _UNREACHABLE or getattr(exc, "winerror", None) in _UNREACHABLE_WIN):
        return exc
    return None


def _server_answers() -> bool | None:
    """Whether the server answers its version request now: True, False, or None when it is only too slow."""
    # Read only: it loads no model. No proxy: the address is this PC.
    ask = urllib.request.build_opener(urllib.request.ProxyHandler({})).open
    try:
        with ask(ollama_url.local_base_url() + "/api/version", timeout=PING_TIMEOUT_S):
            return True
    except (OSError, http.client.HTTPException) as exc:
        reason = _transport_reason(exc)
        # An error status, or an answer that is not HTTP: something holds the port, so nothing to start.
        if reason is None or (isinstance(reason, http.client.HTTPException) and not isinstance(reason, ConnectionError)):
            return True
        return None if isinstance(reason, TimeoutError) else False


def _report_server_down(exc: Exception) -> None:
    """Name a stopped Ollama for the screens, so the run offers Start Ollama and then Run Again.

    A refused connection settles it. Any other failure on the way (reset, closed without an answer, cut off,
    unreachable, timed out) counts only when the server then fails to answer a version request for a reason
    other than slowness: a busy or erroring server is never called stopped. Fix: only a refused connection
    was named, so a server that went away mid-request left a run with no Start Ollama.
    """
    reason = _transport_reason(exc)
    if reason is None:
        return
    if not isinstance(reason, ConnectionRefusedError) and _server_answers() is not False:
        return
    from hub import causes  # noqa: PLC0415 - the old target mode must not need the hub

    causes.report("ollama_not_running" if causes.ollama_installed() else "ollama_not_installed")


def run_project(args, wanted: set[str] | None) -> int:
    """``--project``: rank a hub project's translations. The caller has passed the go-ahead gate."""
    import project_mode
    from hub.cli import _common
    from hub.l10n import t

    rows: list[dict] = []
    checked = 0
    try:
        project = project_mode.open_project(args.project, args.settings_dir)
        by_locale = sorted(project_pairs(project, wanted).items())
        for done, (locale, pairs) in enumerate(by_locale):
            _common.progress(t("semantic_check.progress"), done=done, total=len(by_locale),
                             item=locale, step="compare")
            checked += len(pairs)
            for row in rank(pairs, args.model, args.limit):
                resource, key = row["key"]
                rows.append({"locale": locale, "resource": resource, "key": key, "english": row["en"],
                             "value": row["value"], "similarity": row["similarity"]})
    except (project_mode.ProjectError, OSError, RuntimeError, ValueError, http.client.HTTPException) as exc:
        # OSError covers a server that is not running (urllib's URLError); HTTPException an answer cut off mid-way.
        _report_server_down(exc)
        return project_mode.fail(f"semantic_check: {exc}")
    doc = {"schema": "semantic-check.v1", "project": project.name, "model": args.model,
           "checked": checked, "rows": rows}
    # A file only when asked for: a screen reads stdout.
    if args.out:
        out = Path(args.out)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(doc, ensure_ascii=False, indent=1), encoding="utf-8")
    if args.json:
        project_mode.print_json(doc)
    else:
        for row in rows:
            project_mode.say(f"{row['locale']} {row['similarity']}: {row['key']}: {row['value'][:80]!r}")
        project_mode.say(f"{checked} translations compared")
    return project_mode.OK


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--locales", default="", help="comma list; default all")
    ap.add_argument("--limit", type=int, default=100, help="lowest-similarity rows per locale")
    ap.add_argument("--model", default=DEFAULT_MODEL)
    # No parser default for --out: with --project a file is written only on request.
    ap.add_argument("--out")
    ap.add_argument("--ext")
    ap.add_argument("--project", help="check a project: its folder or registered name")
    ap.add_argument("--settings-dir", help="the tool's data folder (for --project)")
    ap.add_argument("--json", action="store_true", help="print the result as JSON (with --project)")
    args = ap.parse_args(argv)
    # Usage mistakes first; they start nothing.
    if args.project and args.ext:
        ap.error("use --project or --ext, not both")
    if args.json and not args.project:
        ap.error("--json needs --project")
    # Embedding runs a local model (Ollama bge-m3): owner go-ahead required.
    target_paths.require_owner_go("semantic_check")
    wanted = {x.strip() for x in args.locales.split(",") if x.strip()} or None
    if args.project:
        if args.out:
            target_paths.require_writable(args.out, "semantic_check --out")
        return run_project(args, wanted)
    # The scratch folder (SAROPA_TRANSLATE_SCRATCH_DIR, else the system temp folder), never a fixed drive.
    args.out = args.out or machine_defaults.scratch_file("semantic_check.json")
    ext = target_paths.require_target("semantic_check", args.ext or str(target_paths.target_root()))
    target_paths.require_writable(args.out, "semantic_check --out")

    result: dict[str, list[dict]] = {}
    for locale, pairs in sorted(collect_pairs(ext, wanted).items()):
        result[locale] = rank(pairs, args.model, args.limit)
        worst = result[locale][0]["similarity"] if result[locale] else None
        print(f"{locale}: {len(pairs)} pairs, lowest similarity {worst}")
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(result, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"review queue -> {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
