"""Command line for model licenses, preference ranking and the user's model choice.

Commands (plan 5.11):

* ``table``: every candidate and version with its license, verification,
  preference tier and rank; ``--json`` for machine use.
* ``learn``: read installed Ollama models and their license layers from the
  model store on disk, or read one supplied license file (``--license-file``
  with ``--model``). Local files only.
* ``fetch-license``: the only command that uses the network. It downloads one
  license URL the user names, on that explicit request; nothing else ever
  fetches.
* ``choose``: store the user's model and version choice in the per-machine
  settings folder (never in tracked files).
* ``selection``: print the stored choice.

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
import model_rank
import model_registry
import model_settings

# Cap on a downloaded license, matching the local-file cap.
MAX_FETCH_BYTES = model_local.MAX_LICENSE_BYTES
FETCH_TIMEOUT_S = 30
# Column width for license names in the narrow table.
LICENSE_COL = 30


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
        return "unknown"
    return ", ".join(value) if value else "none"


def _short(text: str | None, width: int, wide: bool) -> str:
    """Truncate a cell for the narrow table; ``--wide`` keeps full text."""
    text = "-" if text in (None, "") else str(text)
    # Full text was requested, or the text already fits.
    if wide or len(text) <= width:
        return text
    return text[: width - 3] + "..."


def cmd_table(args: argparse.Namespace) -> int:
    """Print the ranked table (or JSON) of every model and version."""
    view, folder = _load_view(args)
    ranked = model_rank.rank(view, args.use, args.territory)
    selection = model_settings.load_selection(folder)
    # JSON output carries everything, including evidence, for other tools.
    if args.json:
        print(json.dumps({"use": args.use, "territory": args.territory,
                          "selection": selection, "models": ranked}, indent=2, ensure_ascii=False))
        return 0
    header = ["Rank", "Model", "Version", "Quant", "Size", "License", "Commercial",
              "Territory excl.", "Output limits", "Verification", "Checked", "Tier", "Inst", "Sel"]
    rows = []
    for model in ranked:
        lic = model["license"]
        for version in model["versions"]:
            chosen = bool(selection and selection.get("model") == model["id"]
                          and selection.get("version") == version.get("tag"))
            rows.append([
                str(model["rank"]) if model["rank"] is not None else "-",
                model["id"],
                _short(version.get("tag") or "(no tag known)", 48, args.wide),
                version.get("quant") or "-",
                _short(version.get("size"), 24, args.wide),
                _short(lic.get("name"), LICENSE_COL, args.wide),
                lic.get("commercial_use", "unknown"),
                _territory_text(lic.get("territory_excluded")),
                _short(lic.get("output_restrictions"), 24, args.wide),
                lic.get("verification", "unverified"),
                lic.get("date_checked") or "-",
                model["tier"],
                "yes" if version.get("installed") else "",
                "*" if chosen else "",
            ])
    widths = [max(len(h), *(len(r[i]) for r in rows)) if rows else len(h) for i, h in enumerate(header)]
    print(f"Intended use: {args.use}; territory: {args.territory or 'not set'}; "
          f"settings: {folder}")
    print("  ".join(h.ljust(w) for h, w in zip(header, widths)))
    print("  ".join("-" * w for w in widths))
    for row in rows:
        print("  ".join(c.ljust(w) for c, w in zip(row, widths)))
    print()
    print("Why each tier:")
    for model in ranked:
        print(f"  {model['id']}: {model['tier']} - {'; '.join(model['reasons'])}")
    # Show the stored choice so the user sees it is still valid.
    if selection:
        print(f"\nSelected: {selection['model']} {selection['version']} (chosen {selection['chosen_on']})")
    else:
        print("\nSelected: none (use: translate.py models choose <model> --version <tag>)")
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
    strength = "strong match" if found["strong"] else "needs a person to read it"
    print(f"  {model_id}: {found['name']} ({strength}{flags}) <- {evidence['source_ref']}")


def cmd_learn(args: argparse.Namespace) -> int:
    """Learn licenses from local files: the Ollama store, or one given file."""
    view, folder = _load_view(args)
    # Single supplied file: classify it for the named model and stop.
    if args.license_file:
        # A file without a model would have nowhere to attach.
        if not args.model:
            print("learn --license-file needs --model <id>", file=sys.stderr)
            return 2
        model = model_registry.find_model(view, args.model)
        # Only known ids (registry or a previously learned local model).
        if model is None:
            print(f"unknown model id {args.model!r}; see translate.py models table", file=sys.stderr)
            return 2
        path = Path(args.license_file)
        text = model_local.read_license_file(path)
        # Missing or oversized file: say so instead of recording nothing.
        if text is None:
            print(f"cannot read {path} (missing, or over {model_local.MAX_LICENSE_BYTES} bytes)",
                  file=sys.stderr)
            return 1
        _print_evidence(model["id"], _record(folder, model["id"], "file", str(path.resolve()), text))
        return 0

    store = Path(args.models_dir) if args.models_dir else model_local.default_store()
    installed = model_local.list_installed(store)
    print(f"Ollama store (files only, no server contacted): {store}")
    # An empty or missing store is reported, and the snapshot is cleared.
    if not installed:
        print("  no installed models found")
    snapshot = {}
    for item in installed:
        snapshot[item["tag"]] = {"size": _human_size(item["size_bytes"]), "manifest": item["manifest"]}
        # Damaged manifests are shown; their license stays unknown.
        if item.get("error"):
            print(f"  {item['tag']}: {item['error']}")
            continue
        model = model_registry.find_by_tag(view, item["tag"])
        model_id = model["id"] if model else model_registry.LOCAL_PREFIX + item["tag"]
        # No license layer: nothing to learn; it stays unknown, not permissive.
        if item["license_text"] is None:
            notes = "; ".join(item.get("warnings", [])) or "no license layer in manifest"
            print(f"  {model_id} ({item['tag']}): license unknown ({notes})")
            continue
        evidence = _record(folder, model_id, "ollama-manifest", item["license_blob"],
                           item["license_text"], tag=item["tag"])
        _print_evidence(f"{model_id} ({item['tag']})", evidence)
    model_settings.save_installed(folder, snapshot, str(store), _today())
    print(f"Learned evidence stored in {folder / model_settings.LEARNED_FILE}")
    return 0


def cmd_fetch_license(args: argparse.Namespace) -> int:
    """Download one license text the user names, then learn it.

    Runs only when the user types this command; no other code path fetches.
    """
    view, folder = _load_view(args)
    model = model_registry.find_model(view, args.model)
    # Refuse before any network use when the target model is unknown.
    if model is None:
        print(f"unknown model id {args.model!r}; see translate.py models table", file=sys.stderr)
        return 2
    parsed = urllib.parse.urlparse(args.url)
    # Plain http could be altered in transit; a license read must be trustworthy.
    if parsed.scheme != "https":
        print("fetch-license accepts https URLs only", file=sys.stderr)
        return 2
    print(f"Fetching (explicit request): {args.url}")
    request = urllib.request.Request(args.url, headers={"User-Agent": "saropa-translate-models/1"})
    with urllib.request.urlopen(request, timeout=FETCH_TIMEOUT_S) as response:
        body = response.read(MAX_FETCH_BYTES + 1)
    # Oversized responses are refused: a cut-off license could hide terms.
    if len(body) > MAX_FETCH_BYTES:
        print(f"response over {MAX_FETCH_BYTES} bytes; refused", file=sys.stderr)
        return 1
    text = body.decode("utf-8", errors="replace")
    head = text.lstrip()[:200].lower()
    # A web page wraps the license in markup the classifier would misread.
    if head.startswith("<!doctype html") or head.startswith("<html"):
        print("URL returned an HTML page, not license text. Use the raw file URL "
              "(Hugging Face: /resolve/main/ or /raw/main/ instead of /blob/main/).", file=sys.stderr)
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
        print(f"unknown model id {args.model!r}; choose from: {ids}", file=sys.stderr)
        return 2
    version = _pick_version(model, args.version)
    # Ambiguous or wrong version: show what exists.
    if version is None:
        options = ", ".join(v.get("tag") or f"({v.get('quant')}, no tag known)" for v in model["versions"])
        print(f"pick a version with --version; {model['id']} has: {options}", file=sys.stderr)
        return 2
    # A version without a known tag cannot be loaded by any engine.
    if not version.get("tag"):
        print(f"{model['id']} {version.get('quant')} has no known tag yet; it cannot be chosen",
              file=sys.stderr)
        return 2
    tier, reasons = model_rank.assess(model, args.use, args.territory)
    # Forbidden uses are refused outright; there is no override flag.
    if tier == "excluded":
        print(f"refused: {model['id']} is excluded ({'; '.join(reasons)})", file=sys.stderr)
        return 2
    # Unclear licenses may be chosen, but the user sees why it is unclear.
    if tier == "unclear":
        print(f"warning: license unclear for {args.use} use: {'; '.join(reasons)}", file=sys.stderr)
    stored = model_settings.save_selection(folder, model["id"], version["tag"], version.get("quant"),
                                           _today(), tier)
    print(f"Selected {stored['model']} {stored['version']} ({tier}); saved to "
          f"{folder / model_settings.SELECTION_FILE}")
    return 0


def cmd_selection(args: argparse.Namespace) -> int:
    """Print the stored choice, or say there is none."""
    folder = model_settings.settings_dir(args.settings_dir)
    selection = model_settings.load_selection(folder)
    # No choice yet is a normal state with a clear next step.
    if not selection:
        print("No model selected. Use: translate.py models choose <model> --version <tag>")
        return 0
    print(json.dumps(selection, indent=2))
    return 0


def build_parser() -> argparse.ArgumentParser:
    """Define the command line; shared options sit on every subcommand."""
    shared = argparse.ArgumentParser(add_help=False)
    shared.add_argument("--settings-dir", help="settings root (default: SAROPA_TRANSLATE_SETTINGS_DIR, "
                                               "else %%LOCALAPPDATA%%\\saropa-translate)")
    shared.add_argument("--registry", help="registry JSON (default: model_registry.json next to this module)")
    policy = argparse.ArgumentParser(add_help=False)
    policy.add_argument("--use", choices=model_rank.USES, default="commercial",
                        help="intended use the licenses are judged against (default: commercial)")
    policy.add_argument("--territory", help="region code the product ships in, for territory clauses (e.g. EU)")

    # prog names the command as typed through the translate.py entry point
    # (scripts/translate.py models), not the old scripts/models.py.
    parser = argparse.ArgumentParser(prog="translate.py models", description=__doc__.split("\n\n")[0])
    sub = parser.add_subparsers(dest="command", required=True)

    table = sub.add_parser("table", parents=[shared, policy], help="ranked license table")
    table.add_argument("--json", action="store_true", help="print JSON instead of a table")
    table.add_argument("--wide", action="store_true", help="do not truncate cells")
    table.set_defaults(func=cmd_table)

    learn = sub.add_parser("learn", parents=[shared], help="learn licenses from local files")
    learn.add_argument("--models-dir", help="Ollama model store (default: OLLAMA_MODELS, else ~/.ollama/models)")
    learn.add_argument("--license-file", help="classify this local license file instead of scanning the store")
    learn.add_argument("--model", help="model id the --license-file belongs to")
    learn.set_defaults(func=cmd_learn)

    fetch = sub.add_parser("fetch-license", parents=[shared],
                           help="download one license URL (explicit, network)")
    fetch.add_argument("--model", required=True, help="model id the license belongs to")
    fetch.add_argument("--url", required=True, help="https URL of the raw license text")
    fetch.set_defaults(func=cmd_fetch_license)

    choose = sub.add_parser("choose", parents=[shared, policy], help="store the model and version choice")
    choose.add_argument("model", help="model id from the table")
    choose.add_argument("--version", help="tag or quantization (required when the model has several)")
    choose.set_defaults(func=cmd_choose)

    selection = sub.add_parser("selection", parents=[shared], help="print the stored choice")
    selection.set_defaults(func=cmd_selection)
    return parser


def main(argv: list[str] | None = None) -> int:
    """Parse arguments and run one command; returns the exit code."""
    args = build_parser().parse_args(argv)
    return args.func(args)
