"""Synthetic project builder shared by the WS09 write tests (temp folders only, no real catalog).

``make_project(tmp, english, locales)`` writes a ``vscode_l10n_bundle``
project under *tmp*: ``l10n/bundle.l10n.json`` with *english* and one
``l10n/bundle.l10n.<tag>.json`` per locale, plus
``.saropa/translate/config.json``. Returns the ProjectRef with a backup root
inside *tmp*, so nothing touches ``%LOCALAPPDATA%``. ``run_cli`` runs a
hub subcommand module through its own parser, as the dispatcher does.
"""
from __future__ import annotations

import json
from pathlib import Path

from hub.adapters.base import ResourceRef
from hub.memory.provenance import Provenance
from hub.validate import VALIDATOR_VERSION
from hub.write.commit import ProjectRef

ADAPTER = "vscode_l10n_bundle"
SOURCE = "l10n/bundle.l10n.json"
PATTERN = "l10n/bundle.l10n.{file_tag}.json"
RESOURCE = "bundle"


def dump(obj: dict, crlf: bool = False) -> bytes:
    """The bundle bytes as an editor would save them (indent 2, UTF-8, trailing newline)."""
    text = json.dumps(obj, ensure_ascii=False, indent=2) + "\n"
    return (text.replace("\n", "\r\n") if crlf else text).encode("utf-8")


def make_project(tmp: Path, english: dict, locales: dict, *, name: str = "synthetic",
                 dnt_terms=(), parity_exceptions=(), identical_allowed=(), profile: str | None = None) -> ProjectRef:
    """Write the project files; *locales* maps a tag to its dict (None: no file).

    The config is WS07's ``project-config.v1`` (JSON); *profile* overrides
    the adapter's span profile for the resource.
    """
    root = Path(tmp) / name
    (root / "l10n").mkdir(parents=True, exist_ok=True)
    (root / SOURCE).write_bytes(dump(english))
    for tag, values in locales.items():
        # None stands for a configured locale whose file does not exist yet.
        if values is not None:
            (root / PATTERN.replace("{file_tag}", tag)).write_bytes(dump(values))
    resource = {"name": RESOURCE, "adapter": ADAPTER, "source": SOURCE, "pattern": PATTERN}
    # Only set when given, so the default resource reads exactly like a project's.
    if profile is not None:
        resource["profile"] = profile
    cfg = {"schema": "project-config.v1", "name": name, "locales": list(locales), "resources": [resource],
           "dnt_terms": list(dnt_terms),
           "parity_exceptions": [{"key": p, "approved_on": "2026-11-29"} for p in parity_exceptions],
           "identical_allowed": [{"key": k} for k in identical_allowed]}
    state = root / ".saropa/translate"
    state.mkdir(parents=True, exist_ok=True)
    (state / "config.json").write_text(json.dumps(cfg, indent=2), encoding="utf-8")
    return ProjectRef.load(root, name, backup_root=Path(tmp) / "backups")


def approve(hub: Path, project: ProjectRef, approved: bool = True) -> str:
    """Register *project* in the temp hub at *hub* and record the owner's approval; returns its name.

    Every command that writes into a project needs a registered, approved
    project named by its name (``hub.write.approval``), so write tests pass
    this name instead of the folder. *approved* False registers it only.
    """
    from hub.settings import register  # noqa: PLC0415 - test helper only

    Path(hub).mkdir(parents=True, exist_ok=True)
    register.add(Path(hub), Path(project.root), project.name, hub_config=True)
    # Only an approved project may be written; False leaves the registration as add made it.
    if approved:
        register.set_approval(Path(hub), project.name, True)
    return project.name


def ref(locale: str) -> ResourceRef:
    """The ResourceRef of one locale file of the synthetic project."""
    return ResourceRef(ADAPTER, PATTERN.replace("{file_tag}", locale), locale, locale, False)


def engine() -> Provenance:
    """Provenance of a machine value from a local model."""
    return Provenance("local_model", "ollama", "fake-model", "sha256:0", "p1", VALIDATOR_VERSION, "engine")


def owner() -> Provenance:
    """Provenance of a value the owner typed."""
    return Provenance("manual", None, None, None, None, VALIDATOR_VERSION, "owner")


def importer() -> Provenance:
    """Provenance of an imported legacy value."""
    return Provenance("legacy", None, None, None, None, VALIDATOR_VERSION, "import")


def locale_values(project: ProjectRef, locale: str) -> dict:
    """The locale file as a dict (read back for assertions)."""
    return json.loads((Path(project.root) / PATTERN.replace("{file_tag}", locale)).read_text(encoding="utf-8"))


def run_cli(module, argv: list[str]) -> tuple[int, str, str]:
    """Run a hub.cli subcommand *module* with *argv*; returns (exit code, stdout, stderr)."""
    import argparse  # noqa: PLC0415 - test helper only
    import contextlib  # noqa: PLC0415
    import io  # noqa: PLC0415

    parser = argparse.ArgumentParser(prog=module.NAME)
    # --settings-dir is the dispatcher's global option; subcommands read it from args.
    parser.add_argument("--settings-dir", default=None)
    module.configure(parser)
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = module.run(parser.parse_args(argv))
    return code, out.getvalue(), err.getvalue()
