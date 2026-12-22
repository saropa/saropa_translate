"""Engines status: is the default model old, and what can replace it on this card (plans/history/2026.12/2026.12.13/engine_upgrade.md B3).

Read only and offline: this module reads Ollama on 127.0.0.1 (``/api/version``
and ``/api/tags`` only, with no go-ahead needed), the
model store on disk, the card's memory, free disk space, the model registry
and the stored model choice. It downloads, starts, loads and changes
nothing. The online check (newer builds on ollama.com) is ``online.py``.

How "old" is decided (plan section 5, step 1, no network): each registry
model has a ``family`` and a ``replaces`` list (qwen3.5 replaces qwen3, qwen3
replaces qwen2.5). The default model is **old** when a version of a family
that replaces its family, directly or through others, fits the card
(``vram_need_gb`` at most the card's memory). The replacement offered is the
newest such family; within it an installed version first, then the largest
one that fits.

``build_status`` is pure (every input is passed in), so tests cover each
state without Ollama, a card or a disk: the states of the default are
``current``, ``old``, ``not_installed``, ``too_big`` and ``unknown`` (no card
read), and Ollama is ``running``, ``not_running``, ``not_installed`` or
``unchecked`` (the gate refused, for example in an agent session).
"""
from __future__ import annotations

import json
import re
import shutil
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, field
from datetime import date, datetime
from pathlib import Path

from hub.l10n import t
from hub.models import model_choice, model_pick, model_registry
import safe_read  # noqa: E402 - scripts/.shared: reads that fail naming the file and purpose

SCHEMA = "engines-status.v1"
# Ollama states.
RUNNING, NOT_RUNNING, NOT_INSTALLED, UNCHECKED = "running", "not_running", "not_installed", "unchecked"
# States of the default model.
CURRENT, OLD, MISSING, TOO_BIG, UNKNOWN = "current", "old", "not_installed", "too_big", "unknown"
# How a listed model relates to the default.
REL_DEFAULT, REL_NEWER, REL_OLDER, REL_OTHER = "default", "newer", "older", "other"
# What the page may offer for a newer model.
OFFER_TRY, OFFER_DOWNLOAD, OFFER_NONE = "try", "download", "none"
# Page picker default (plan section 11): warn when the model list is older than this.
DEFAULT_WARN_DAYS = 60
GB = 1_000_000_000
MIB = 1024 * 1024
# Where the trials are recorded, under the hub folder (never in a project).
ENGINES_DIR = "engines"
TRIALS_FILE = "trials.jsonl"
# Windows installs Ollama per user here when it is not on PATH.
_WINDOWS_OLLAMA = Path("Programs") / "Ollama" / "ollama.exe"


@dataclass
class LocalOllama:
    """What this PC's Ollama said (or why it could not be asked).

    Fields:
        state: ``running``, ``not_running``, ``not_installed`` or ``unchecked``.
        version: the server version when running.
        models: ``/api/tags`` entries (name, digest, size) when running.
        reason: why it is unchecked or not running (plain detail, may be empty).
    """

    state: str
    version: str | None = None
    models: list[dict] = field(default_factory=list)
    reason: str = ""


@dataclass
class Card:
    """The graphics card's memory: total gigabytes (None when no card was read) and its name."""

    total_gb: float | None
    name: str | None = None
    detail: str = ""


def size_bytes(text: str | None) -> int | None:
    """Bytes from a registry size text such as ``6.6 GB``; None for prose or unknown sizes."""
    # Only "N GB" or "N.N GB" is a size; "about 6 GB (estimate)" is not a number to check disk against.
    match = re.fullmatch(r"\s*(\d+(?:\.\d+)?)\s*GB\s*", text or "")
    return int(float(match.group(1)) * GB) if match else None


def gb_text(n: int | None) -> str | None:
    """``6.6 GB`` for a byte count (one decimal), None when unknown."""
    return None if n is None else f"{n / GB:.1f} GB"


# One definition of "older lines" lives in the models package (the ranking needs it too); re-exported
# here because the Engines commands and tests read it as ``upgrade.family_generations``.
family_generations = model_choice.family_generations


def relation(models: list[dict], default_family: str | None, family: str | None) -> str:
    """How *family* relates to the default's family: default, newer, older or other."""
    # No family on either side: nothing to compare.
    if not default_family or not family:
        return REL_OTHER
    if family == default_family:
        return REL_DEFAULT
    older = family_generations(models)
    if default_family in older.get(family, set()):
        return REL_NEWER
    if family in older.get(default_family, set()):
        return REL_OLDER
    return REL_OTHER


def installed_index(local: LocalOllama, disk: Iterable[dict] | None) -> dict[str, dict] | None:
    """Installed tags (lowercase) -> ``{"size": bytes, "digest": ..., "from": "ollama"|"disk"}``.

    Ollama's own list wins when it answered; otherwise the model store on
    disk is read (``model_local.list_installed``). None means unknown: no
    answer and no readable store.
    """
    # The running server is the authority: it lists exactly what it can load.
    if local.state == RUNNING:
        out = {}
        for entry in local.models:
            name = str(entry.get("name") or entry.get("model") or "")
            if name:
                out[name.lower()] = {"size": entry.get("size"), "digest": entry.get("digest"),
                                     "modified": entry.get("modified_at"), "from": "ollama"}
        return out
    # No server answer: the manifests on disk still say what is downloaded.
    if disk is None:
        return None
    out = {}
    for item in disk:
        # A damaged manifest is not a usable model.
        if item.get("tag") and not item.get("error"):
            out[item["tag"].lower()] = {"size": item.get("size_bytes"), "digest": None, "from": "disk"}
    return out


def _fit(need: float | None, card: Card) -> bool | None:
    """True when the need fits the card's memory, False when not, None when either is unknown."""
    if need is None or card.total_gb is None:
        return None
    return need <= card.total_gb


def version_text(name: str | None, tag: str) -> str:
    """The model's version as a person says it: "Qwen 3, 8B". Every screen shows it (owner ruling)."""
    base, _, size = tag.partition(":")
    words = re.sub(r"^([A-Za-z]{2,})(\d)", r"\1 \2", name or base)
    # Only a size tag (8b, 270m) is part of the version; a quantization tag or "latest" is not.
    if re.fullmatch(r"\d+(\.\d+)?[bm]", size) and size.lower() not in words.lower():
        return f"{words}, {size.upper()}"
    return words


def installed_build(digest: str | None) -> str | None:
    """The short id of the installed build (the first 12 characters of its digest, as Ollama lists it)."""
    return digest.split(":", 1)[-1][:12] if digest else None


# Below this much free space on the model drive the page warns, even when the next download fits.
LOW_DISK_BYTES = 10 * 1024 ** 3


def disk_is_low(free: int | None, need: int | None) -> bool:
    """True when the model drive is short: under the warning floor, or under the pending download.

    Unknown free space is not low (nothing to say); the floor catches a drive that fits one model but
    leaves no room for the next, which is what stalls a later download.
    """
    if free is None:
        return False
    return free < LOW_DISK_BYTES or (need is not None and free < need)


def _row(models: list[dict], model: dict, version: dict, default_tag: str, default_family: str | None,
         installed: dict[str, dict] | None, card: Card, free_disk: int | None) -> dict:
    """One listed model: size, need, fit, installed, relation and what the page may offer."""
    tag = version["tag"]
    need, source = model_registry.vram_need(version)
    fits = _fit(need, card)
    have = None if installed is None else installed.get(tag.lower())
    is_installed = None if installed is None else have is not None
    download = size_bytes(version.get("size"))
    rel = REL_DEFAULT if tag.lower() == default_tag.lower() else relation(models, default_family, model.get("family"))
    # Only a newer model that fits is offered: try it when installed, else download it.
    offer = OFFER_NONE
    if rel == REL_NEWER and fits:
        offer = OFFER_TRY if is_installed else OFFER_DOWNLOAD if is_installed is False else OFFER_NONE
    return {
        "tag": tag, "model_id": model["id"], "name": model.get("name"), "family": model.get("family"),
        # The default is one tag. Other sizes of the default's family also relate as "default", and
        # deciding by relation flagged every one of them as the default model (qwen3:14b and qwen3:4b
        # beside qwen3:8b), so the page showed three models "in use".
        "relation": rel, "is_default": tag.lower() == default_tag.lower(), "installed": is_installed,
        "version": version_text(model.get("name"), tag),
        "installed_build": installed_build((have or {}).get("digest")), "installed_date": (have or {}).get("modified"),
        "installed_size_bytes": (have or {}).get("size"), "digest": (have or {}).get("digest"),
        "download_bytes": download, "download_text": gb_text(download),
        "vram_need_gb": need, "vram_source": source, "fits": fits,
        "spare_mb": None if not fits else int((card.total_gb - need) * 1024),
        "disk_ok": None if download is None or free_disk is None else free_disk >= download,
        "too_big": rel == REL_NEWER and fits is False, "offer": offer,
        "status": version.get("status"),
    }


def _best_replacement(models: list[dict], rows: list[dict], card: Card, default_tag: str) -> dict | None:
    """The newer model to offer: newest family, then installed, then the largest that fits.

    A model the automatic pick can choose (``model_choice.candidates``) is offered only when it IS the
    pick for this card (``model_choice.best``, the pick's own rule) and is not the default already, so
    the offer and the pick cannot disagree. Models the rule cannot hold (no cache stamp, such as
    qwen3.6) keep the old rule.
    """
    # Same usable memory as the pick (desktop share and load headroom), so offer and pick agree with the load gate.
    top = model_choice.best(models, model_choice.usable_gb(card.total_gb))
    rankable = {c.tag.lower() for c in model_choice.candidates(models)}
    fitting = [r for r in rows if r["relation"] == REL_NEWER and r["fits"]
               # Unrankable rows pass; rankable rows must be the pick itself.
               and (r["tag"].lower() not in rankable
                    or (top is not None and r["tag"].lower() == top.tag.lower() != default_tag.lower()))]
    if not fitting:
        return None
    return max(fitting, key=lambda r: (model_choice.generation(models, r["family"]), bool(r["installed"]),
                                       r["vram_need_gb"] or 0))


def default_state(row: dict, replacement: dict | None, card_read: bool = True) -> str:
    """The default's state: not installed, too big, old, unknown (no card read) or current.

    What each state means for the person:
    * ``not_installed``: the default is chosen but not downloaded, so a run cannot start.
    * ``too_big``: it needs more graphics memory than this card has.
    * ``old``: a newer model that fits this card is available.
    * ``unknown``: the card could not be read, so newer models cannot be checked for fit.
    * ``current``: usable, and nothing newer that fits replaces it.
    """
    # It cannot run at all: that comes first.
    if row["installed"] is False:
        return MISSING
    if row["fits"] is False:
        return TOO_BIG
    if replacement is not None:
        return OLD
    # Fix: "unknown" was chosen whenever the default's fit was unknown, and the fit is also unknown when the
    # registry has no memory figure for the model (Index-Translate-9B, Hy-MT3-7B: loaded fine, size never
    # recorded). That showed "the card was not read" for an installed, rated default on a card that was
    # read. A missing figure for this model does not stop the newer-model check, which reads the other
    # rows' figures, so only an unread card makes "current" a guess.
    if not card_read:
        return UNKNOWN
    return CURRENT


def _list_age(meta: dict, today: date, warn_days: int) -> dict:
    """The registry's list date, its age in days and whether the page should warn."""
    raw = meta.get("list_date")
    try:
        listed = date.fromisoformat(raw) if raw else None
    except ValueError:
        # A malformed date is reported as unknown, never as fresh.
        listed = None
    age = (today - listed).days if listed else None
    return {"date": raw, "age_days": age, "warn_after_days": warn_days,
            "stale": age is None or age > warn_days}


def read_trials(hub_root: Path) -> dict[str, dict]:
    """The newest recorded trial per new model tag (``engines/trials.jsonl`` in the hub folder)."""
    path = Path(hub_root) / ENGINES_DIR / TRIALS_FILE
    out: dict[str, dict] = {}
    # No trial run yet.
    if not path.is_file():
        return out
    for line in safe_read.read_text(path, "upgrade.read_trials", encoding="utf-8").splitlines():
        try:
            record = json.loads(line)
        except ValueError:
            # A cut-off last line (a crash mid-write) is skipped.
            continue
        tag = (record.get("new") or {}).get("tag")
        if tag:
            out[tag.lower()] = record
    return out


def append_trial(hub_root: Path, record: Mapping) -> Path:
    """Record one trial summary in the hub folder (never in a project); returns the file."""
    path = Path(hub_root) / ENGINES_DIR / TRIALS_FILE
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(dict(record), ensure_ascii=False) + "\n")
    return path


def catalog_rows(models: list[dict], installed: dict[str, dict] | None) -> list[dict]:
    """Every Ollama version of the model list with whether it is on this PC and its size.

    Fix: ``models`` lists only the default, newer lines and installed models, so a screen that offers a
    fixed set of models (Setup > Compare Models) could not tell "not downloaded" from "unknown" for the
    rest, showed them without a size and treated them as ready to run. This list covers every version.
    ``installed`` is None when the installed models could not be read at all.
    """
    out: list[dict] = []
    for model in models:
        for version in model.get("versions", []):
            tag = version.get("tag")
            # Entries without a tag cannot be downloaded; other engines' files are not Ollama models.
            if not tag or model.get("engine") != model_pick.OLLAMA:
                continue
            have = None if installed is None else installed.get(tag.lower())
            out.append({"tag": tag, "installed": None if installed is None else have is not None,
                        "installed_size_bytes": (have or {}).get("size"),
                        "download_bytes": size_bytes(version.get("size"))})
    return out


def build_status(*, models: list[dict], meta: dict, local: LocalOllama, disk: Iterable[dict] | None,
                 card: Card, free_disk: int | None, store: str | None, default: model_pick.Pick,
                 store_source: str | None = None,
                 previous: dict | None, engine_model: str | None, selection: dict | None,
                 trials: Mapping[str, dict], now: datetime, warn_days: int = DEFAULT_WARN_DAYS,
                 quality: Callable[[str, str], dict] | None = None) -> dict:
    """The Engines status as JSON-ready data (shape: ``docs/CLI_REFERENCE.md``); pure."""
    installed = installed_index(local, disk)
    def_model, def_version = model_registry.find_version(models, default.tag)
    default_family = (def_model or {}).get("family")
    rows: list[dict] = []
    seen: set[str] = set()
    for model in models:
        for version in model.get("versions", []):
            tag = version.get("tag")
            if not tag or model.get("engine") != model_pick.OLLAMA:
                continue
            row = _row(models, model, version, default.tag, default_family, installed, card, free_disk)
            # Listed: the default, newer lines, and anything installed on this PC.
            if row["is_default"] or row["relation"] == REL_NEWER or row["installed"]:
                rows.append(row)
                seen.add(tag.lower())
    # Installed models the registry does not list still show, with nothing known about them.
    for tag, info in sorted((installed or {}).items()):
        if tag not in seen:
            rows.append({"tag": tag, "model_id": model_registry.LOCAL_PREFIX + tag, "name": tag, "family": None,
                         "version": version_text(None, tag), "installed_build": installed_build(info.get("digest")),
                         "installed_date": info.get("modified"),
                         "relation": REL_OTHER, "is_default": tag == default.tag.lower(), "installed": True,
                         "installed_size_bytes": info.get("size"), "digest": info.get("digest"),
                         "download_bytes": None, "download_text": None, "vram_need_gb": None,
                         "vram_source": "unknown", "fits": None, "spare_mb": None, "disk_ok": None,
                         "too_big": False, "offer": OFFER_NONE, "status": None})
    default_row = next((r for r in rows if r["is_default"]), None)
    # A default the registry does not list (a pin or a local model) still gets a row.
    if default_row is None:
        default_row = _row(models, {"id": model_registry.LOCAL_PREFIX + default.tag, "name": default.tag},
                           def_version or {"tag": default.tag}, default.tag, default_family, installed, card, free_disk)
        rows.insert(0, default_row)
    replacement = _best_replacement(models, rows, card, default.tag)
    state = default_state(default_row, replacement, card_read=card.total_gb is not None)
    prev_tag = (previous or {}).get("version")
    prev_installed = None if installed is None or not prev_tag else prev_tag.lower() in installed
    rollback = {"available": bool(prev_tag) and prev_tag.lower() != default.tag.lower() and prev_installed is not False,
                "previous": previous, "previous_installed": prev_installed}
    removable = [{"tag": r["tag"], "frees_bytes": r["installed_size_bytes"], "frees_text": gb_text(r["installed_size_bytes"]),
                  "ends_rollback": bool(prev_tag) and r["tag"].lower() == prev_tag.lower()}
                 for r in rows if r["installed"] and r["relation"] == REL_OLDER]
    quality_of = quality or (lambda _model_id, _tag: None)
    status = {
        "schema": SCHEMA,
        "checked_at": now.isoformat(timespec="seconds"),
        "checked_at_text": _clock(now),
        "ollama": {"state": local.state, "version": local.version, "reason": local.reason or None},
        "card": {"total_gb": card.total_gb, "name": card.name, "detail": card.detail or None},
        # "low" drives the page's low-disk warning, which carries the change-folder fix inline.
        "disk": {"store": store, "store_source": store_source, "free_bytes": free_disk, "free_text": gb_text(free_disk),
                 "low": disk_is_low(free_disk, default_row.get("download_bytes") if default_row.get("installed") is False else None)},
        "model_list": _list_age(meta, now.date(), warn_days),
        "default": {"tag": default.tag, "source": default.source, "note": default.note, "state": state,
                    "family": default_family, "row": default_row,
                    "replacement": replacement, "quality": quality_of(default_row["model_id"], default.tag),
                    "replacement_quality": (quality_of(replacement["model_id"], replacement["tag"])
                                            if replacement else None)},
        "hub_runner": {"engine_setting": engine_model, "selection": (selection or {}).get("version"),
                       "model": engine_model or (selection or {}).get("version")},
        "models": rows,
        # Download state and size of every listed version, shown or not (catalog_rows).
        "catalog": catalog_rows(models, installed),
        "rollback": rollback,
        "removable": removable,
        "trials": {r["tag"]: trials[r["tag"].lower()] for r in rows if r["tag"].lower() in trials},
        "online_check": {"command": ["engines", "online", "--format", "json"]},
        "digest_check": meta.get("digest_check") or {},
    }
    status["lines"] = status_lines(status)
    return status


def _clock(now: datetime) -> str:
    """``2:14 PM``: the 12-hour clock the page shows (owner rule)."""
    return now.strftime("%I:%M %p").lstrip("0")


def status_lines(status: Mapping) -> list[str]:
    """The plain status lines the page shows as they are (plan section 4), in the UI language."""
    lines: list[str] = []
    ollama = status["ollama"]
    lines.append(t(f"engines.ollama.{ollama['state']}", version=ollama.get("version") or "?"))
    card = status["card"]
    lines.append(t("engines.card.known", gb=f"{card['total_gb']:.0f}") if card["total_gb"] is not None
                 else t("engines.card.unknown"))
    d = status["default"]
    row = d["row"]
    rep = d["replacement"]
    if d["state"] == OLD and rep is not None:
        key = "engines.default.old_installed" if rep["installed"] else "engines.default.old_download"
        lines.append(t(key, tag=d["tag"], new=rep["tag"], spare=str(rep["spare_mb"] or "?"),
                       size=rep["download_text"] or "?", free=status["disk"]["free_text"] or "?"))
    elif d["state"] == MISSING:
        lines.append(t("engines.default.not_installed", tag=d["tag"], size=row["download_text"] or "?"))
    elif d["state"] == TOO_BIG:
        lines.append(t("engines.default.too_big", tag=d["tag"], need=f"{row['vram_need_gb']:.1f}",
                       gb=f"{status['card']['total_gb']:.0f}"))
    elif d["state"] == UNKNOWN:
        lines.append(t("engines.default.unknown", tag=d["tag"]))
    else:
        lines.append(t("engines.default.current", tag=d["tag"]))
    for r in status["models"]:
        # Newer but too big: one greyed-out line each (plan section 4).
        if r["too_big"]:
            lines.append(t("engines.model.too_big", tag=r["tag"], need=f"{r['vram_need_gb']:.0f}",
                           gb=f"{status['card']['total_gb']:.0f}"))
    listed = status["model_list"]
    if listed["date"] and listed["stale"] and listed["age_days"] is not None:
        lines.append(t("engines.list.stale", days=str(listed["age_days"])))
    elif listed["date"]:
        lines.append(t("engines.list.dated", date=listed["date"]))
    installed = [r for r in status["models"] if r["installed"]]
    if installed:
        lines.append(t("engines.installed", models=", ".join(
            f"{r['tag']} {gb_text(r['installed_size_bytes']) or ''}".strip() for r in installed)))
    hub = status["hub_runner"]
    # The hub's engine.model setting overrides the model table for hub runs: say so.
    if hub["engine_setting"] and hub["engine_setting"].lower() != d["tag"].lower():
        lines.append(t("engines.hub_override", tag=hub["engine_setting"]))
    return lines


# ---- reading this PC (I/O; each part injectable for tests) ------------------------------


def ollama_installed(which: Callable[[str], str | None] = shutil.which, environ: Mapping[str, str] | None = None) -> bool:
    """True when the ``ollama`` program is on PATH or in its usual Windows folder."""
    if which("ollama"):
        return True
    import os  # noqa: PLC0415 - only for the Windows fallback

    local = (environ if environ is not None else os.environ).get("LOCALAPPDATA", "")
    # The Windows installer puts it under the user's programs, not always on PATH.
    return bool(local) and (Path(local) / _WINDOWS_OLLAMA).is_file()


def read_ollama(client_factory: Callable[[], object], *, installed: bool) -> LocalOllama:
    """Ask Ollama for its version and models through *client_factory* (an ``OllamaClient`` maker).

    The factory builds the client with a go-ahead; ``NoGoAhead`` (an agent
    session) gives ``unchecked``. No answer gives ``not_running``, or
    ``not_installed`` when the program is not found either.
    """
    from hub.engines.gate import NoGoAhead  # noqa: PLC0415
    from hub.engines.ollama import OllamaError, OllamaUnavailable  # noqa: PLC0415

    try:
        client = client_factory()
    except NoGoAhead as exc:
        return LocalOllama(UNCHECKED, reason=str(exc))
    try:
        version = str((client.version() or {}).get("version") or "") or None
        models = client.models()
    except OllamaUnavailable as exc:
        return LocalOllama(NOT_RUNNING if installed else NOT_INSTALLED, reason=str(exc))
    except OllamaError as exc:
        # It answered, but not as Ollama does: treat it as not usable.
        return LocalOllama(NOT_RUNNING, reason=str(exc))
    return LocalOllama(RUNNING, version, models)


def read_card(resources) -> Card:
    """The largest card's total memory from the live readers (``hub.pc_profile.live``)."""
    every = resources.free_vram()
    readings = [r for r in every if r.total]
    # No readable card: the fit of every model is unknown; the readers' errors say why.
    if not readings:
        return Card(None, detail="; ".join(r.error for r in every if r.error))
    best = max(readings, key=lambda r: r.total)
    return Card(round(best.total / (1024 ** 3), 1), best.target)
