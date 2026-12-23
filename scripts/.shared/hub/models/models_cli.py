"""Command line for model licenses, preference ranking and the user's model choice.

Commands (plan 5.11):

* ``table``: every candidate and version with its license, verification,
  preference tier and rank; ``--json`` for machine use.
* ``learn``: read installed Ollama models and their license layers from the
  model store on disk, or read one supplied license file (``--license-file``
  with ``--model``). Local files only. ``--json`` prints one document with
  how many models were recorded and how many need a person.
* ``fetch-license``: the only command that uses the network. It downloads one
  license URL the user names, on that explicit request; nothing else ever
  fetches.
* ``choose``: store the user's model and version choice in the per-machine
  settings folder (never in tracked files).
* ``selection``: print the stored choice (``--locale`` for the model one
  language uses).
* ``clear-locale``: send one language back to the global model.
* ``quality-import``: validate a ``quality.v1.json`` file and merge it into
  the tracked quality store (contract C11).
* ``quality``: print the expected quality of one model (measured, vendor or
  "not tested").

Nothing here starts, calls or pulls a model, and nothing talks to Ollama.
"""
from __future__ import annotations

import argparse
import datetime as _dt
import json
import sys
import urllib.parse
import urllib.request
from pathlib import Path

import model_license
import model_local
import model_quality
import model_rank
import model_registry
import model_settings

# The hub packages (``hub.l10n`` for UI text, ``hub.keystore`` for key status)
# live two folders up; the flat imports above do not put them on the path.
_SHARED = Path(__file__).resolve().parents[2]
# Add once; translate.py has usually added it already.
if str(_SHARED) not in sys.path:
    sys.path.insert(0, str(_SHARED))

from hub.l10n import t  # noqa: E402  (needs the path set just above)

# Cap on a downloaded license, matching the local-file cap.
MAX_FETCH_BYTES = model_local.MAX_LICENSE_BYTES
FETCH_TIMEOUT_S = 30
# Column width for license names in the narrow table.
LICENSE_COL = 30
# Table columns in print order; each title is the catalog key ``models.table.<name>``.
TABLE_COLUMNS = ("rank", "model", "version", "quant", "size", "license", "commercial", "territory",
                 "output_limits", "verification", "checked", "tier", "installed", "selected",
                 "quality", "key")


def _today() -> str:
    """Today's date as ISO text; one place so every record uses one format."""
    return _dt.date.today().isoformat()


def _human_size(size_bytes: int | None) -> str | None:
    """Format a byte count the way the plan tables do (GB, one decimal)."""
    # Unknown size stays unknown rather than showing 0.
    if size_bytes is None:
        return None
    return f"{size_bytes / 1_000_000_000:.1f} GB"


def _load_view(args: argparse.Namespace) -> tuple[list[dict], Path]:
    """Build the merged registry view and return it with the settings folder."""
    folder = model_settings.settings_dir(args.settings_dir)
    models = model_registry.load_registry(Path(args.registry) if args.registry else None)
    view = model_registry.build_view(models, model_settings.load_learned(folder),
                                     model_settings.load_installed(folder))
    return view, folder


def _territory_text(value: list | None) -> str:
    """Show territory exclusions: unknown, none, or the region codes."""
    # None means nobody knows; never print it as "none".
    if value is None:
        return t("models.value.unknown")
    return ", ".join(value) if value else t("models.value.none")


def _short(text: str | None, width: int, wide: bool) -> str:
    """Truncate a cell for the narrow table; ``--wide`` keeps full text."""
    text = "-" if text in (None, "") else str(text)
    # Full text was requested, or the text already fits.
    if wide or len(text) <= width:
        return text
    return text[: width - 3] + "..."


def _quality_store(args: argparse.Namespace) -> list[dict]:
    """The quality records the table reads (``--quality`` overrides the tracked store)."""
    return model_quality.load_store(Path(args.quality) if getattr(args, "quality", None) else None)


def _quality_cell(summary: dict) -> str:
    """One table cell: measured headline with sample size and test, else vendor only or not tested.

    Vendor scores are never shown as a percentage here, so they cannot be
    read as our own measurement (owner ruling item 2).
    """
    headline = summary["headline"]
    # Nothing measured: say whether the vendor published anything.
    if headline is None:
        key = "models.quality.vendor_only" if summary["status"] == model_quality.STATUS_VENDOR_ONLY \
            else "models.quality.not_tested"
        return t(key)
    metric_key = "models.quality.metric." + headline["metric"]
    cell = t("models.quality.cell", percent=f"{headline['value'] * 100:.1f}", metric=t(metric_key),
             approx="~" if headline["approximate"] else "", n=str(headline["denominator"]),
             test=headline["test_label"])
    # Other tests are not merged into the figure; the cell only says they exist.
    if headline["other_tests"]:
        cell += t("models.quality.more_tests", count=str(headline["other_tests"]))
    return cell


def _key_engine(model: dict) -> str:
    """Key store engine id of a model: ``key_engine`` when the registry names one, else its engine."""
    return model.get("key_engine") or model["engine"]


def _key_store(args: argparse.Namespace):
    """The key store to ask for status: ``--keys-file`` when given, else the C13 default store."""
    from hub.keystore import store as keystore  # noqa: PLC0415  (only engines that need a key load it)

    # An explicit file is read with the default protector, as translate.py keys does.
    if getattr(args, "keys_file", None):
        return keystore.KeyStore(Path(args.keys_file))
    return keystore.default_store()


def key_view(model: dict, args: argparse.Namespace) -> dict | None:
    """Key status for one model (WS17 task 10, contract C13); None when its engine needs no key.

    Built from ``KeyStore.status_view`` only: status and allowed actions,
    never the value. A store that cannot be read (no protector on this
    platform, damaged file) gives status ``unknown`` instead of failing the table.
    """
    # Local engines (Ollama, NLLB) have nothing to look up.
    if not model.get("needs_key"):
        return None
    from hub.keystore import store as keystore  # noqa: PLC0415

    engine = _key_engine(model)
    try:
        return _key_store(args).status_view([engine])[0]
    except keystore.KeyStoreError:
        return {"engine": engine, "status": "unknown", "actions": []}


def _key_cell(view: dict | None) -> str:
    """Table text for a key: not needed, present, absent or unknown (never the key itself)."""
    # No key needed: a dash, like every other empty cell.
    if view is None:
        return "-"
    return t("models.key." + view["status"])


def cmd_table(args: argparse.Namespace) -> int:
    """Print the ranked table (or JSON) of every model and version."""
    view, folder = _load_view(args)
    ranked = model_rank.rank(view, args.use, args.territory)
    selection = model_settings.load_selection(folder)
    store = _quality_store(args)
    keys = {model["id"]: key_view(model, args) for model in ranked}
    # JSON output carries everything, including evidence, for other tools.
    if args.json:
        for model in ranked:
            model["key"] = keys[model["id"]]
            model["quality"] = model_quality.quality_summary(model["id"], store=store)
            for version in model["versions"]:
                # Untagged versions have no records of their own; the model-level summary covers them.
                if version.get("tag"):
                    version["quality"] = model_quality.quality_summary(model["id"], tag=version["tag"],
                                                                       store=store)
        print(json.dumps({"use": args.use, "territory": args.territory, "selection": selection,
                          "per_locale": model_settings.load_locale_selections(folder), "models": ranked},
                         indent=2, ensure_ascii=False))
        return 0
    # Column titles come from the catalog (WS21); the order matches the row cells below.
    header = [t("models.table." + column) for column in TABLE_COLUMNS]
    rows = []
    for model in ranked:
        lic = model["license"]
        for version in model["versions"]:
            chosen = bool(selection and selection.get("model") == model["id"]
                          and selection.get("version") == version.get("tag"))
            quality = model_quality.quality_summary(model["id"], tag=version.get("tag"), store=store)
            rows.append([
                str(model["rank"]) if model["rank"] is not None else "-",
                model["id"],
                _short(version.get("tag") or t("models.table.no_tag"), 48, args.wide),
                version.get("quant") or "-",
                _short(version.get("size"), 24, args.wide),
                _short(lic.get("name"), LICENSE_COL, args.wide),
                lic.get("commercial_use", "unknown"),
                _territory_text(lic.get("territory_excluded")),
                _short(lic.get("output_restrictions"), 24, args.wide),
                lic.get("verification", "unverified"),
                lic.get("date_checked") or "-",
                model["tier"],
                t("models.value.yes") if version.get("installed") else "",
                "*" if chosen else "",
                _short(_quality_cell(quality), 32, args.wide),
                _key_cell(keys[model["id"]]),
            ])
    widths = [max(len(h), *(len(r[i]) for r in rows)) if rows else len(h) for i, h in enumerate(header)]
    print(t("models.table.context", use=args.use,
            territory=args.territory or t("models.value.not_set"), folder=str(folder)))
    # rstrip: the last columns are often empty, and trailing spaces make snapshots brittle.
    print("  ".join(h.ljust(w) for h, w in zip(header, widths)).rstrip())
    print("  ".join("-" * w for w in widths))
    for row in rows:
        print("  ".join(c.ljust(w) for c, w in zip(row, widths)).rstrip())
    print(t("models.quality.legend"))
    print()
    print(t("models.table.why"))
    for model in ranked:
        print(f"  {model['id']}: {model['tier']} - {'; '.join(model['reasons'])}")
    # Show the stored choice so the user sees it is still valid.
    if selection:
        # The blank line is layout, so it stays out of the catalog value.
        print("\n" + t("models.table.selection", model=selection["model"], version=selection["version"],
                       date=selection["chosen_on"]))
    else:
        print("\n" + t("models.table.no_selection"))
    return 0


def _record(folder: Path, model_id: str, source: str, source_ref: str, text: str,
            tag: str | None = None) -> dict:
    """Classify a license text and store it as evidence for ``model_id``."""
    found = model_license.classify(text)
    evidence = {"source": source, "source_ref": source_ref, "tag": tag, "date": _today(),
                "sha256": model_license.sha256_text(text), "classification": found}
    return model_settings.add_evidence(folder, model_id, evidence, text)


def _print_evidence(model_id: str, evidence: dict) -> None:
    """One line per learned license: what it is and why it is (not) strong."""
    found = evidence["classification"]
    flags = f"; {'; '.join(found['flags'])}" if found["flags"] else ""
    strength = t("models.learn.strong") if found["strong"] else t("models.learn.needs_person")
    print(f"  {model_id}: {found['name']} ({strength}{flags}) <- {evidence['source_ref']}")


def _learned_row(model_id: str, tag: str | None, evidence: dict) -> dict:
    """One recorded license in the ``--json`` form: what it is and whether it can stand alone."""
    found = evidence["classification"]
    return {"model": model_id, "tag": tag, "license": found["name"], "strong": found["strong"],
            "flags": list(found["flags"])}


def _learn_document(rows: list[dict], unknown: list[str], path: Path) -> dict:
    """The ``learn --json`` document.

    Counts are per model, not per tag: two downloaded versions of one model are
    one model to the reader, and it needs a person when any of its texts does.
    """
    recorded = {row["model"] for row in rows}
    needs_person = {row["model"] for row in rows if not row["strong"]}
    return {"recorded": len(recorded), "needs_person": len(needs_person), "licenses": rows,
            "unknown": unknown, "path": str(path)}


def cmd_learn(args: argparse.Namespace) -> int:
    """Learn licenses from local files: the Ollama store, or one given file."""
    view, folder = _load_view(args)
    # Single supplied file: classify it for the named model and stop.
    if args.license_file:
        # A file without a model would have nowhere to attach.
        if not args.model:
            print(t("models.learn.needs_model"), file=sys.stderr)
            return 2
        model = model_registry.find_model(view, args.model)
        # Only known ids (registry or a previously learned local model).
        if model is None:
            print(t("models.unknown_model", model=repr(args.model)), file=sys.stderr)
            return 2
        path = Path(args.license_file)
        text = model_local.read_license_file(path)
        # Missing or oversized file: say so instead of recording nothing.
        if text is None:
            print(t("models.learn.cannot_read", path=str(path), limit=model_local.MAX_LICENSE_BYTES),
                  file=sys.stderr)
            return 1
        evidence = _record(folder, model["id"], "file", str(path.resolve()), text)
        # A screen reads one document; a person reads one line.
        if args.json:
            print(json.dumps(_learn_document([_learned_row(model["id"], None, evidence)], [],
                                             folder / model_settings.LEARNED_FILE)))
            return 0
        _print_evidence(model["id"], evidence)
        return 0

    store = Path(args.models_dir) if args.models_dir else model_local.default_store()
    installed = model_local.list_installed(store)
    # In JSON mode stdout holds only the document, so every text line is skipped.
    say = (lambda line: None) if args.json else print
    say(t("models.learn.store", store=str(store)))
    # An empty or missing store is reported, and the snapshot is cleared.
    if not installed:
        say("  " + t("models.learn.no_models"))
    snapshot = {}
    rows, unknown = [], []
    for item in installed:
        snapshot[item["tag"]] = {"size": _human_size(item["size_bytes"]), "manifest": item["manifest"]}
        # Damaged manifests are shown; their license stays unknown.
        if item.get("error"):
            say(f"  {item['tag']}: {item['error']}")
            unknown.append(item["tag"])
            continue
        model = model_registry.find_by_tag(view, item["tag"])
        model_id = model["id"] if model else model_registry.LOCAL_PREFIX + item["tag"]
        # No license layer: nothing to learn; it stays unknown, not permissive.
        if item["license_text"] is None:
            notes = "; ".join(item.get("warnings", [])) or t("models.learn.no_license_layer")
            say("  " + t("models.learn.license_unknown", model=model_id, tag=item["tag"], notes=notes))
            unknown.append(item["tag"])
            continue
        evidence = _record(folder, model_id, "ollama-manifest", item["license_blob"],
                           item["license_text"], tag=item["tag"])
        rows.append(_learned_row(model_id, item["tag"], evidence))
        # The text line needs the full evidence, which the JSON row does not carry.
        if not args.json:
            _print_evidence(f"{model_id} ({item['tag']})", evidence)
    model_settings.save_installed(folder, snapshot, str(store), _today())
    # The document replaces the closing line; it names the same file.
    if args.json:
        print(json.dumps(_learn_document(rows, unknown, folder / model_settings.LEARNED_FILE)))
        return 0
    print(t("models.learn.stored", path=str(folder / model_settings.LEARNED_FILE)))
    return 0


def cmd_fetch_license(args: argparse.Namespace) -> int:
    """Download one license text the user names, then learn it.

    Runs only when the user types this command; no other code path fetches.
    """
    view, folder = _load_view(args)
    model = model_registry.find_model(view, args.model)
    # Refuse before any network use when the target model is unknown.
    if model is None:
        print(t("models.unknown_model", model=repr(args.model)), file=sys.stderr)
        return 2
    parsed = urllib.parse.urlparse(args.url)
    # Plain http could be altered in transit; a license read must be trustworthy.
    if parsed.scheme != "https":
        print(t("models.fetch.https_only"), file=sys.stderr)
        return 2
    print(t("models.fetch.fetching", url=args.url))
    request = urllib.request.Request(args.url, headers={"User-Agent": "saropa-translate-models/1"})
    with urllib.request.urlopen(request, timeout=FETCH_TIMEOUT_S) as response:
        body = response.read(MAX_FETCH_BYTES + 1)
    # Oversized responses are refused: a cut-off license could hide terms.
    if len(body) > MAX_FETCH_BYTES:
        print(t("models.fetch.too_large", limit=MAX_FETCH_BYTES), file=sys.stderr)
        return 1
    text = body.decode("utf-8", errors="replace")
    head = text.lstrip()[:200].lower()
    # A web page wraps the license in markup the classifier would misread.
    if head.startswith("<!doctype html") or head.startswith("<html"):
        print(t("models.fetch.html"), file=sys.stderr)
        return 1
    _print_evidence(model["id"], _record(folder, model["id"], "url", args.url, text))
    return 0


def _pick_version(model: dict, wanted: str | None) -> dict | None:
    """Resolve ``--version`` against a model's tags or quantization names."""
    versions = model["versions"]
    # One version and none requested: that one is meant.
    if wanted is None:
        return versions[0] if len(versions) == 1 else None
    for version in versions:
        # Accept the full tag or the quantization label (Q4_K_M).
        if wanted.lower() in {(version.get("tag") or "").lower(), (version.get("quant") or "").lower()}:
            return version
    return None


def cmd_choose(args: argparse.Namespace) -> int:
    """Store the user's model and version choice after a license check."""
    view, folder = _load_view(args)
    model = model_registry.find_model(view, args.model)
    # Unknown id: list the valid ones instead of storing a typo.
    if model is None:
        ids = ", ".join(m["id"] for m in view)
        print(t("models.choose.unknown_model", model=repr(args.model), ids=ids), file=sys.stderr)
        return 2
    version = _pick_version(model, args.version)
    # Ambiguous or wrong version: show what exists.
    if version is None:
        options = ", ".join(v.get("tag") or t("models.choose.no_tag_option", quant=v.get("quant"))
                            for v in model["versions"])
        print(t("models.choose.pick_version", model=model["id"], options=options), file=sys.stderr)
        return 2
    # A version without a known tag cannot be loaded by any engine.
    if not version.get("tag"):
        print(t("models.choose.untagged", model=model["id"], quant=version.get("quant")), file=sys.stderr)
        return 2
    tier, reasons = model_rank.assess(model, args.use, args.territory)
    # Forbidden uses are refused outright; there is no override flag.
    if tier == "excluded":
        print(t("models.choose.excluded", model=model["id"], reasons="; ".join(reasons)), file=sys.stderr)
        return 2
    # Unclear licenses may be chosen, but the user sees why it is unclear.
    if tier == "unclear":
        print(t("models.choose.unclear", use=args.use, reasons="; ".join(reasons)), file=sys.stderr)
    # --locale routes one language; without it the global model changes.
    if args.locale:
        try:
            stored = model_settings.save_locale_selection(folder, args.locale, model["id"], version["tag"],
                                                          version.get("quant"), _today(), tier)
        except ValueError:
            print(t("models.locale.invalid"), file=sys.stderr)
            return 2
        # --json (UI plan 9.8): the screen needs the change's undo id, so it can offer Undo instead of asking first.
        if getattr(args, "json", False):
            print(json.dumps({"ok": True, "locale": args.locale.lower(), "model": stored["model"],
                              "version": stored["version"], "undo_id": model_settings.last_locale_undo(folder)}))
            return 0
        print(t("models.locale.saved", locale=args.locale.lower(), model=stored["model"],
                version=stored["version"], tier=tier, path=str(folder / model_settings.SELECTION_FILE)))
        return 0
    stored = model_settings.save_selection(folder, model["id"], version["tag"], version.get("quant"),
                                           _today(), tier)
    print(t("models.choose.saved", model=stored["model"], version=stored["version"], tier=tier,
            path=str(folder / model_settings.SELECTION_FILE)))
    return 0


def cmd_clear_locale(args: argparse.Namespace) -> int:
    """Send one language back to the global model."""
    folder = model_settings.settings_dir(args.settings_dir)
    try:
        removed = model_settings.clear_locale_selection(folder, args.locale)
    except ValueError:
        print(t("models.locale.invalid"), file=sys.stderr)
        return 2
    key = "models.locale.cleared" if removed else "models.locale.none_set"
    # --json (UI plan 9.8): the undo id of the change, or null when nothing was set (nothing to undo).
    if getattr(args, "json", False):
        print(json.dumps({"ok": True, "locale": args.locale.lower(), "removed": removed,
                          "undo_id": model_settings.last_locale_undo(folder) if removed else None}))
        return 0
    print(t(key, locale=args.locale.lower()))
    return 0


def cmd_locale_undo(args: argparse.Namespace) -> int:
    """Take back one per-language model change (UI plan 9.8), refused when the language changed since."""
    folder = model_settings.settings_dir(args.settings_dir)
    try:
        refused, locale = model_settings.undo_locale_change(folder, args.undo_id)
    except ValueError as exc:
        # Fix (review): a damaged choices or journal file ended in a traceback; nothing was written, say why.
        said = t("models.locale_undo.damaged", detail=str(exc))
        if args.json:
            print(json.dumps({"ok": False, "locale": None, "refused_reason": "damaged", "reason": said}))
        else:
            print(said, file=sys.stderr)
        return 2
    reason = t(f"models.locale_undo.{refused}") if refused else None
    if args.json:
        print(json.dumps({"ok": refused is None, "locale": locale, "refused_reason": refused, "reason": reason}))
    elif reason:
        print(reason, file=sys.stderr)
    else:
        print(t("models.locale_undo.done", locale=locale))
    return 0 if refused is None else 1


def cmd_selection(args: argparse.Namespace) -> int:
    """Print the stored choice, or say there is none."""
    folder = model_settings.settings_dir(args.settings_dir)
    # One language: its own choice, or the global one it falls back to.
    if args.locale:
        try:
            chosen = model_settings.selection_for_locale(folder, args.locale)
        except ValueError:
            print(t("models.locale.invalid"), file=sys.stderr)
            return 2
        # Neither a language choice nor a global one exists yet.
        if chosen is None:
            print(t("models.locale.unset", locale=args.locale.lower()))
            return 0
        print(json.dumps(chosen, indent=2))
        return 0
    selection = model_settings.load_selection(folder)
    per_locale = model_settings.load_locale_selections(folder)
    # Languages routed to another model are shown with the global choice.
    if per_locale:
        print(json.dumps({"selection": selection, "per_locale": per_locale}, indent=2))
        return 0
    # No choice yet is a normal state with a clear next step.
    if not selection:
        print(t("models.selection.none"))
        return 0
    print(json.dumps(selection, indent=2))
    return 0


def cmd_quality_import(args: argparse.Namespace) -> int:
    """Validate quality.v1 files and merge them into the quality store (all or nothing, across every file).

    With ``--json`` one document is printed for a screen: ``ok``, ``dry_run``, the counts, and on a refusal a
    plain ``summary`` sentence plus the ``problems`` (so the card can say what failed and why).
    """
    store_path = Path(args.quality) if args.quality else model_quality.STORE_PATH
    registry = model_registry.load_registry(Path(args.registry) if args.registry else None)
    try:
        # Every file is read before anything is stored, and they are one import: a bad second file stores nothing.
        records = [record for path in args.path for record in model_quality.read_records(Path(path))]
        result = model_quality.import_records(records, store_path, registry, dry_run=args.dry_run,
                                              added_path=Path(args.added) if args.added else None)
    except OSError as exc:
        # The list of added records or the store cannot be written.
        summary = t("models.quality.import_not_written", error=str(exc))
        if args.json:
            print(json.dumps({"ok": False, "dry_run": args.dry_run, "summary": summary, "problems": [str(exc)]},
                             ensure_ascii=False))
        else:
            print(summary, file=sys.stderr)
        return 1
    except model_quality.QualityError as exc:
        summary = t("models.quality.import_refused", count=str(len(exc.problems)))
        if args.json:
            # The sentence ends in a colon for the text form's problem list; a screen's sentence does not.
            print(json.dumps({"ok": False, "dry_run": args.dry_run, "summary": summary.rstrip(":"), "problems": exc.problems},
                             ensure_ascii=False))
        else:
            print(summary, file=sys.stderr)
            for problem in exc.problems:
                print(f"  {problem}", file=sys.stderr)
        return 1
    key = "models.quality.import_dry_run" if args.dry_run else "models.quality.import_done"
    text = t(key, added=str(result["added"]), unchanged=str(result["unchanged"]),
             total=str(result["total"]), path=str(store_path))
    if args.json:
        print(json.dumps({"ok": True, "dry_run": args.dry_run, **result, "summary": text}, ensure_ascii=False))
    else:
        print(text)
    return 0


def cmd_quality_undo(args: argparse.Namespace) -> int:
    """Take back an import: remove the records of the quality.v1 files that are still stored unchanged.

    The Undo of "Add Results to Models", given the file of added records that import wrote. A figure someone replaced since is left alone (it is
    counted as ``changed``) and the answer says so; with nothing left to remove the answer is the plain
    "already undone" sentence. ``--json`` prints one document with ``ok``, ``refused_reason`` and ``reason`` like
    ``locale-undo`` does, so the screen's shared Undo can word the outcome.
    """
    store_path = Path(args.quality) if args.quality else model_quality.STORE_PATH
    try:
        records = [record for path in args.path for record in model_quality.read_records(Path(path))]
        result = model_quality.remove_records(records, store_path)
    except model_quality.QualityError as exc:
        said = t("models.quality.undo_unreadable", count=str(len(exc.problems)))
        if args.json:
            print(json.dumps({"ok": False, "refused_reason": "bad_backup", "reason": said, "summary": said,
                              "problems": exc.problems}, ensure_ascii=False))
        else:
            print(said, file=sys.stderr)
        return 1
    # Nothing was removed: either the import was already taken back, or a later change replaced the figures.
    refused = None if result["removed"] else ("changed" if result["changed"] else "already")
    reason = t(f"models.quality.undo_{refused}") if refused else None
    if args.json:
        print(json.dumps({"ok": refused is None, "refused_reason": refused, "reason": reason,
                          "removed": result["removed"], "changed": result["changed"], "total": result["total"],
                          "summary": reason or t("models.quality.undo_done", removed=str(result["removed"]))},
                         ensure_ascii=False))
    elif reason:
        print(reason, file=sys.stderr)
    else:
        print(t("models.quality.undo_done", removed=str(result["removed"])))
    return 0 if refused is None else 1


def cmd_quality(args: argparse.Namespace) -> int:
    """Print the expected quality of one model: every test on its own, never merged."""
    view, _ = _load_view(args)
    model = model_registry.find_model(view, args.model)
    # Unknown id: nothing to report on.
    if model is None:
        print(t("models.unknown_model", model=repr(args.model)), file=sys.stderr)
        return 2
    store = _quality_store(args)
    # Machine output: the C11 API results as they are.
    if args.json:
        print(json.dumps({"summary": model_quality.quality_summary(model["id"], tag=args.version, store=store),
                          "records": model_quality.quality_for(model["id"], args.locale, tag=args.version,
                                                               store=store)},
                         indent=2, ensure_ascii=False))
        return 0
    records = model_quality.quality_for(model["id"], args.locale, tag=args.version, store=store)
    # No record: the ruling's wording, nothing guessed.
    if not records:
        print(t("models.quality.none", model=model["id"]))
        return 0
    for record in records:
        figure = f"{record['numerator']}/{record['denominator']}" if record.get("denominator") \
            else str(record.get("value"))
        print(t("models.quality.row", source=record["source"], test=record.get("test_label") or record["test_id"],
                date=record["test_date"], tag=record.get("model_tag") or "-", locale=record["locale"],
                metric=record["metric"], figure=figure, approx=" ~" if record.get("approximate") else "",
                domain=record["domain"], judge=record["judge"]))
    return 0


def build_parser() -> argparse.ArgumentParser:
    """Define the command line; shared options sit on every subcommand."""
    shared = argparse.ArgumentParser(add_help=False)
    # The %% survives argparse's own formatting; the path is a token, not text to translate.
    shared.add_argument("--settings-dir",
                        help=t("models.help.settings_dir", fallback="%%LOCALAPPDATA%%\\saropa-translate"))
    shared.add_argument("--registry", help=t("models.help.registry"))
    shared.add_argument("--quality", help=t("models.help.quality"))
    policy = argparse.ArgumentParser(add_help=False)
    policy.add_argument("--use", choices=model_rank.USES, default="commercial",
                        help=t("models.help.use"))
    policy.add_argument("--territory", help=t("models.help.territory"))

    # prog names the command as typed through the translate.py entry point
    # (scripts/translate.py models), not the old scripts/models.py.
    parser = argparse.ArgumentParser(prog="translate.py models", description=t("models.help.description"))
    sub = parser.add_subparsers(dest="command", required=True)

    table = sub.add_parser("table", parents=[shared, policy], help=t("models.help.table"))
    table.add_argument("--json", action="store_true", help=t("models.help.table_json"))
    table.add_argument("--wide", action="store_true", help=t("models.help.wide"))
    table.add_argument("--keys-file", help=t("models.help.keys_file"))
    table.set_defaults(func=cmd_table)

    learn = sub.add_parser("learn", parents=[shared], help=t("models.help.learn"))
    learn.add_argument("--models-dir", help=t("models.help.models_dir"))
    learn.add_argument("--license-file", help=t("models.help.license_file"))
    learn.add_argument("--model", help=t("models.help.license_model"))
    learn.add_argument("--json", action="store_true", help=t("models.help.learn_json"))
    learn.set_defaults(func=cmd_learn)

    fetch = sub.add_parser("fetch-license", parents=[shared],
                           help=t("models.help.fetch"))
    fetch.add_argument("--model", required=True, help=t("models.help.fetch_model"))
    fetch.add_argument("--url", required=True, help=t("models.help.url"))
    fetch.set_defaults(func=cmd_fetch_license)

    choose = sub.add_parser("choose", parents=[shared, policy], help=t("models.help.choose"))
    choose.add_argument("model", help=t("models.help.choose_model"))
    choose.add_argument("--version", help=t("models.help.choose_version"))
    choose.add_argument("--locale", help=t("models.help.choose_locale"))
    choose.add_argument("--json", action="store_true", help=t("models.help.locale_json"))
    choose.set_defaults(func=cmd_choose)

    selection = sub.add_parser("selection", parents=[shared], help=t("models.help.selection"))
    selection.add_argument("--locale", help=t("models.help.selection_locale"))
    selection.set_defaults(func=cmd_selection)

    clear = sub.add_parser("clear-locale", parents=[shared], help=t("models.help.clear_locale"))
    clear.add_argument("locale", help=t("models.help.locale"))
    clear.add_argument("--json", action="store_true", help=t("models.help.locale_json"))
    clear.set_defaults(func=cmd_clear_locale)

    # UI plan 9.8: the Undo of Use for One Language and Use the Default.
    undo = sub.add_parser("locale-undo", parents=[shared], help=t("models.help.locale_undo"))
    undo.add_argument("undo_id", help=t("models.help.undo_id"))
    undo.add_argument("--json", action="store_true", help=t("models.help.locale_json"))
    undo.set_defaults(func=cmd_locale_undo)

    qimport = sub.add_parser("quality-import", parents=[shared],
                             help=t("models.help.quality_import"))
    qimport.add_argument("path", nargs="+", help=t("models.help.quality_path"))
    qimport.add_argument("--added", metavar="FILE", default=None, help=t("models.help.quality_added"))
    qimport.add_argument("--dry-run", action="store_true", help=t("models.help.dry_run"))
    qimport.add_argument("--json", action="store_true", help=t("models.help.quality_import_json"))
    qimport.set_defaults(func=cmd_quality_import)

    # The Undo of an import ("Add Results to Models" offers it).
    qundo = sub.add_parser("quality-undo", parents=[shared], help=t("models.help.quality_undo"))
    qundo.add_argument("path", nargs="+", help=t("models.help.quality_path"))
    qundo.add_argument("--json", action="store_true", help=t("models.help.quality_import_json"))
    qundo.set_defaults(func=cmd_quality_undo)

    quality = sub.add_parser("quality", parents=[shared], help=t("models.help.quality_cmd"))
    quality.add_argument("model", help=t("models.help.quality_model"))
    quality.add_argument("--version", help=t("models.help.quality_version"))
    quality.add_argument("--locale", help=t("models.help.quality_locale"))
    quality.add_argument("--json", action="store_true", help=t("models.help.quality_json"))
    quality.set_defaults(func=cmd_quality)
    return parser


def main(argv: list[str] | None = None) -> int:
    """Parse arguments and run one command; returns the exit code."""
    args = build_parser().parse_args(argv)
    return args.func(args)
