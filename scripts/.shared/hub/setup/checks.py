"""Setup checks: a C14 profile plus the hub settings in, C16 setup items out (WS22 task 1).

Why: the configuration screens show one line per check, either green, a
fix the hub can make after a click (with its preview), or instructions.
Nothing here changes anything: ``check_all`` only reads the profile, the
settings and the folders it names. ``fixes.apply`` re-runs these checks
before it acts, so a fix always works on live state, never a stale screen.

Settings fields read (C15 is not merged yet; WS07 owns it, so these names
are this module's proposal, recorded in the plan's open items)::

    {"paths": {"root": ..., "settings": ..., "logs": ..., "backups": ..., "cache": ...},
     "model": {"tag": "qwen3.5:9b"},
     "engines_needing_keys": ["deepl"],
     "storage_recommendation": {"engines": {"folder": ...}, "cache": {"folder": ...}}}

``paths.<name>`` falls back to ``paths.root / <name>``. The recommendation
is WS18's storage report ``recommend()`` output (C10).
"""
from __future__ import annotations

import re
from pathlib import Path

from hub.l10n import get_localizer
from hub.pc_profile import legacy_settings, model_store
from hub.pc_profile.gaps import (
    authoritative_store,
    configured_stores,
    env_models,
    env_models_in_force,
    find_gaps,
    sysmem_overrides,
    sysmem_unchecked,
    HUB_CONTEXT,
    inside_git_repo,
    server_store,
    store_in_use,
)

from . import instructions as ins
from . import tools as prereq
from .restart import restart_argv, restart_item, restarted_after_env_write
from .items import (
    CREATE_FOLDER,
    DOWNLOAD_MODEL,
    FIXABLE,
    INSTRUCTIONS,
    MAKE_DEFAULT,
    OK,
    SET_USER_ENV,
    UNKNOWN,
    UPDATE_LEGACY_SETTINGS,
    WRITE_SETTING,
    SetupContext,
    SetupItem,
    Step,
)

# Hub folders every install needs (plan "Checks": settings, logs, backups, cache).
HUB_FOLDERS = ("settings", "logs", "backups", "cache")
# Gap ids that a dedicated item below replaces; the rest become generic items.
_HANDLED_GAPS = {
    "ollama.not_installed", "python.old", "tools.nvidia_smi_missing", "models.missing",
    "store.blob_missing", "store.active_missing", "env.ollama_models_machine_project",
    "ollama.network_exposed", "gpu.sysmem_fallback",
    # Both fold into the one "store_conflict" item (the app and the server disagree on the folder).
    "store.multiple", "ollama.app_store_mismatch",
}
# Hosts that accept connections from other machines (same list as WS18).
_EXPOSED = ("0.0.0.0", "[::]", "::")
# A registry size such as "6.6 GB" or "about 6 GB (estimate)".
_SIZE = re.compile(r"(\d+(?:\.\d+)?)\s*(KB|MB|GB|TB)", re.IGNORECASE)
# Ollama and the registry use decimal units.
_UNIT = {"KB": 10 ** 3, "MB": 10 ** 6, "GB": 10 ** 9, "TB": 10 ** 12}


def _ok(section) -> bool:
    """True when the profile section exists and its probe did not fail."""
    return isinstance(section, dict) and "error" not in section


def _same_folder(a: str | None, b: str | None) -> bool:
    """True when two folder values name the same folder (case and trailing slash ignored)."""
    # Windows paths ignore case; a trailing separator names the same folder.
    # One rule for every reader: model_store owns the folder comparison.
    return model_store.same_folder(a, b)


def _merge_restart(ctx: SetupContext, plat: str, lines: list[str]) -> list[str]:
    """*lines* from several instruction blocks as one list: repeats dropped, one restart at the end.

    Why: each block (remove a variable, move a store) ends with "restart
    Ollama"; joined as they come, the owner was told to restart between
    steps, and a shared line (keep the project folder) was printed twice.
    """
    restart = ins.restart_ollama(ctx, plat)
    # dict keeps first-seen order while dropping repeats.
    merged = [line for line in dict.fromkeys(lines) if line != restart]
    return [*merged, restart]


def gb_text(n: int) -> str:
    """Bytes as decimal gigabytes with one decimal, the unit Ollama shows."""
    return f"{n / 10 ** 9:.1f} GB"


def registry_size(registry: list[dict] | None, tag: str) -> tuple[int | None, bool]:
    """Download size of *tag* from the model registry, and whether it is an estimate.

    Returns ``(None, False)`` when the registry does not list the tag or its
    size has no number.
    """
    for model in registry or []:
        for version in model.get("versions") or []:
            # Only the exact tag; another quant of the same model differs in size.
            if version.get("tag") != tag:
                continue
            text = str(version.get("size") or "")
            match = _SIZE.search(text)
            # A size without a number ("unknown") gives no bytes.
            if not match:
                return None, False
            size = int(float(match.group(1)) * _UNIT[match.group(2).upper()])
            estimate = "estimate" in text.lower() or "about" in text.lower()
            return size, estimate
    return None, False


def _size_text(ctx: SetupContext, size: int | None, estimate: bool) -> str:
    """The size line shown before a download click."""
    # Unknown size is said plainly; the click still shows the download.
    if size is None:
        return ctx.t("setup.size.unknown")
    if estimate:
        return ctx.t("setup.size.estimate", size=gb_text(size))
    return gb_text(size)


def _store_free(profile: dict) -> int | None:
    """Free bytes on the model store drive, when the profile measured it (point in time)."""
    for vol in (profile.get("disk") or {}).get("volumes") or []:
        # The WS18 disk probe tags the store's volume with this role.
        if vol.get("role") == "model_store" and isinstance(vol.get("free_bytes"), int):
            return vol["free_bytes"]
    return None


def _active_store(profile: dict) -> tuple[str | None, set[str], list[dict]]:
    """Active store path, installed model names there, and every store record."""
    store = profile.get("model_store") or {}
    stores = store.get("stores") or []
    installed = {m.get("name") for s in stores if s.get("active") for m in s.get("models") or []}
    return store.get("active_path"), installed, stores


def _folder_paths(settings: dict) -> dict[str, str | None]:
    """Each hub folder's path from settings: explicit, else under ``paths.root``, else None."""
    paths = settings.get("paths") or {}
    root = paths.get("root")
    out: dict[str, str | None] = {}
    for name in HUB_FOLDERS:
        # An explicit path wins; the root default keeps one setting enough.
        if paths.get(name):
            out[name] = str(paths[name])
        elif root:
            out[name] = str(Path(root) / name)
        else:
            out[name] = None
    return out


def _folder_item(ctx: SetupContext, item_id: str, detail_ok: str, path: str) -> SetupItem:
    """A folder that must exist: ok, fixable (create), or instructions when inside a project."""
    p = Path(path)
    # Present: nothing to do.
    if p.is_dir():
        return SetupItem(item_id, OK, detail_ok, {"path": path})
    # A relative path would be created under whatever folder the hub runs in.
    if not p.is_absolute():
        return SetupItem(item_id, INSTRUCTIONS, "setup.folder.not_absolute", {"path": path},
                         instructions=[ctx.t("setup.instr.folder_absolute", path=path)])
    # A file in the way cannot be fixed by creating a folder.
    if p.exists():
        return SetupItem(item_id, INSTRUCTIONS, "setup.folder.not_a_folder", {"path": path},
                         instructions=[ctx.t("setup.instr.folder_blocked", path=path)])
    # Never create hub data inside a source project (rule 3.1: no writes into projects).
    if inside_git_repo(p):
        return SetupItem(item_id, INSTRUCTIONS, "setup.folder.in_project", {"path": path},
                         instructions=[ctx.t("setup.instr.folder_in_project", path=path)])
    return SetupItem(item_id, FIXABLE, "setup.folder.missing", {"path": path},
                     preview=[ctx.t("setup.preview.create_folder", path=path)],
                     fix_kind=CREATE_FOLDER, fix_args={"path": path})


def _download_item(ctx: SetupContext, profile: dict, item_id: str, detail: str,
                   tag: str, store: str | None) -> SetupItem:
    """A model to download: fixable through the hub's client, else instructions."""
    size, estimate = registry_size(ctx.registry, tag)
    size_text = _size_text(ctx, size, estimate)
    params = {"tag": tag, "size": size_text}
    free = _store_free(profile)
    ollama = profile.get("ollama") or {}
    # Not enough room on the store drive: a download would fail half way.
    if size is not None and free is not None and free < size:
        return SetupItem(item_id, INSTRUCTIONS, detail, params, download_bytes=size,
                         instructions=[ins.free_space(ctx, size_text, gb_text(free)),
                                       *ins.pull_command(ctx, tag, size_text)])
    # No client in this install, or no Ollama to pull with: show the command instead.
    if ctx.pull_client is None or not ollama.get("installed"):
        return SetupItem(item_id, INSTRUCTIONS, detail, params, download_bytes=size,
                         instructions=ins.pull_command(ctx, tag, size_text))
    preview = [ctx.t("setup.preview.download", tag=tag, size=size_text)]
    # The store folder is named when the profile knows it.
    if store:
        preview.append(ctx.t("setup.preview.download_store", store=store))
    # R30: the click is the go-ahead for this one download, and it is recorded.
    preview.append(ctx.t("setup.preview.download_goahead"))
    return SetupItem(item_id, FIXABLE, detail, params, preview=preview, download_bytes=size,
                     fix_kind=DOWNLOAD_MODEL, fix_args={"tag": tag, "download_bytes": size})


def _automatic_reason(tag: str, model: dict) -> tuple[str, dict]:
    """The automatic-pick note's sentence key and params: the card's size against the model's need.

    Why one sentence per case (the model name stays in it once): the pick is a plain function of the
    card, so the note says which. No card read: the registry's default for machines without one. A
    card smaller than the smallest model needs: the smallest model is used. Without the registry's
    size for the tag the note keeps the short form, never a guessed number.
    """
    card, need = model.get("card_gb"), model.get("need_gb")
    # Settings that carry no reason at all (a caller that did not read the card): the short form.
    if "card_gb" not in model:
        return "setup.models.automatic", {"tag": tag}
    # No card reading: the pick is the no-card default whatever the model needs.
    if card is None:
        return "setup.models.automatic_no_card", {"tag": tag}
    # A card was read but the registry has no size for this tag: nothing to compare.
    if need is None:
        return "setup.models.automatic", {"tag": tag}
    params = {"tag": tag, "card": f"{card:g}", "need": f"{need:g}"}
    # The card is smaller than every model: the smallest is used, as the Engines screen says.
    if card < need:
        return "setup.models.automatic_small", params
    return "setup.models.automatic_card", params


def _model_items(ctx: SetupContext, profile: dict, settings: dict) -> list[SetupItem]:
    """The selected model is installed; models with missing weights get downloaded again."""
    out: list[SetupItem] = []
    store_section = profile.get("model_store")
    tag = (settings.get("model") or {}).get("tag")
    active, installed, stores = _active_store(profile)
    # No selection yet: the user picks one (scripts/translate.py models choose; formerly scripts/models.py).
    if not tag:
        out.append(SetupItem("models.selected", INSTRUCTIONS, "setup.models.none_selected",
                             instructions=ins.choose_model(ctx)))
    # The store probe failed or is missing: installed models are unknown.
    elif not _ok(store_section):
        out.append(SetupItem("models.selected", UNKNOWN, "setup.models.unknown", {"tag": tag}))
    elif tag in installed:
        out.append(SetupItem("models.selected", OK, "setup.models.installed", {"tag": tag}))
    else:
        out.append(_download_item(ctx, profile, f"models.missing:{tag}", "setup.models.missing",
                                  tag, active))
    # The model comes from the tool's automatic pick (nothing stored): say so, with the one-click Make Default
    # that stores it. Neutral info, not a warning: the tool works as it is; the button only pins the choice.
    # A store-probe failure does not hide it (the pick does not depend on the store).
    if tag and (settings.get("model") or {}).get("automatic"):
        detail, params = _automatic_reason(tag, settings["model"])
        out.append(SetupItem("models.automatic", OK, detail, params, neutral=True, fix_kind=MAKE_DEFAULT))
    for s in stores:
        # Only the active store matters: Ollama loads from there.
        if not s.get("active"):
            continue
        for m in s.get("models") or []:
            # A manifest without its weight file fails at load; pulling again repairs it.
            if m.get("weight_blobs_present") is False and m.get("name"):
                out.append(_download_item(ctx, profile, f"store.blob_missing:{m['name']}",
                                          "setup.models.blob_missing", m["name"], active))
    return out


def _store_items(ctx: SetupContext, profile: dict) -> list[SetupItem]:
    """The active model store folder exists (WS18 gap store.active_missing)."""
    active, _installed, stores = _active_store(profile)
    for s in stores:
        # A configured store that does not exist makes Ollama download again.
        if s.get("active") and not s.get("exists") and active:
            item = _folder_item(ctx, "store.active_missing", "setup.store.present", active)
            return [item]
    return []


def _env_items(ctx: SetupContext, plat: str, profile: dict) -> list[SetupItem]:
    """OLLAMA_MODELS agrees across scopes and points outside every project.

    The Machine scope needs administrator rights, so a Machine value is only
    ever instructions. A user value the hub can set itself, after the click.
    """
    env = profile.get("environment") or {}
    # Without the environment probe nothing can be said.
    if not _ok(env):
        return []
    # The same expanded per-scope values the profile gaps judge, so the two screens agree. Fix: the
    # stale process copy (inherited at start, unchangeable by the owner) counted as a second value and
    # raised "different values" with a restart fix that could never clear it; only the scopes a fix
    # can change count, plus the server's live store below.
    values = env_models_in_force(profile)
    # One folder spelled differently in two scopes (case, trailing slash) is not a conflict.
    # Fix: the store the running server uses counts as a value too when the user variable is set. Every
    # scope can agree on a folder the server does not use (all named one folder while the server
    # ran from another drive; no literal paths here, the package check refuses them); comparing the scopes only with each other called that "no conflict" and left
    # the variable pointing at the wrong store.
    distinct = model_store.distinct_folders(
        [*values.values(), server_store(profile) if values["user"] else None])
    # Fix: the target was the profile's active_path (a stale process copy, else the default folder),
    # which pushed the owner's chosen model folder back to a default one. The owner's configured store
    # is the target; the other scopes are aligned to it.
    target = authoritative_store(profile) or _active_store(profile)[0]
    in_project = [scope for scope, v in values.items() if v and inside_git_repo(Path(v))]
    # One value (or none) and outside projects: nothing to report.
    if len(distinct) <= 1 and not in_project:
        return []
    item_id = "env.ollama_models"
    if in_project:
        # Fix: this branch used to tell the owner to move the first in-project
        # value's folder. On the owner's PC that was a stale Machine value
        # naming a source project (User and process named the real store).
        # A value naming no store in use (overridden and not in the server
        # log or the app setting, or a folder with no store) is fixed by
        # removing the variable; the folder is never touched. The same rule
        # as the profile gap, so the two screens never disagree.
        stale = [s for s in in_project if not store_in_use(values[s], profile)]
        in_use = [s for s in in_project if s not in stale]
        # The store in use really sits inside a project: move only its store
        # subfolders, never the project folder itself (the user's job).
        move_lines: list[str] = []
        if in_use:
            moving = values[in_use[0]] or ""
            parts = [str(p) for p in model_store.parts_to_name(moving)]
            move_lines = ins.move_store_out_of_project(ctx, plat, moving, parts)
        if stale:
            # The screen sentence names the first stale scope; the
            # instructions cover every stale scope (the old item named only
            # the first, so a second stale variable surfaced one run later)
            # and, when a store in use also sits in a project, its move.
            scope = stale[0]
            current = values[scope] or ""
            return [SetupItem(item_id, INSTRUCTIONS, "setup.env.models_in_project_unused",
                              {"path": current, "scope": scope},
                              needs_admin=plat == "windows" and "machine" in stale,
                              instructions=_merge_restart(
                                  ctx, plat,
                                  [line for s in stale
                                   for line in ins.remove_project_variable(ctx, plat, s,
                                                                           values[s] or "")]
                                  + move_lines))]
        current = values[in_use[0]] or ""
        return [SetupItem(item_id, INSTRUCTIONS, "setup.env.models_in_project",
                          {"path": current}, instructions=move_lines)]
    # A Machine value that differs: administrator rights, instructions only.
    # Compared as folders, so a case or trailing-slash difference is not "differs".
    if values["machine"] and target and not _same_folder(values["machine"], target):
        return [SetupItem(item_id, INSTRUCTIONS, "setup.env.models_differ",
                          {"values": ", ".join(sorted(distinct))}, needs_admin=True,
                          instructions=ins.machine_env_set(ctx, plat, "OLLAMA_MODELS", target))]
    # Fix (re-check after write): the User variable already names the target, so the only scope still
    # different is the process one (programs started before the write keep their old copy until they
    # restart). Offering the button again would write the same value; the only open step is the restart.
    if target and values["user"] and _same_folder(values["user"], target):
        # Fix: the process scope of a stored profile is the probing program's own environment and never
        # changes with an Ollama restart. A restart already applied after the write settles the item.
        if restarted_after_env_write(ctx.log_path):
            return []
        # The restart is the only open step: a Restart Ollama button when this PC can do it safely.
        button = restart_item(ctx, plat, profile, item_id, "setup.env.models_differ",
                              {"values": ", ".join(sorted(distinct))})
        if button is not None:
            return [button]
        return [SetupItem(item_id, INSTRUCTIONS, "setup.env.models_differ",
                          {"values": ", ".join(sorted(distinct))},
                          instructions=[ins.restart_ollama(ctx, plat)])]
    # The hub writes user-scope variables on Windows only (HKCU\Environment).
    if target and ctx.env_writer is not None and plat == "windows":
        old = values["user"] or ctx.t("setup.value.unset")
        return [SetupItem(item_id, FIXABLE, "setup.env.models_differ",
                          {"values": ", ".join(sorted(distinct))},
                          # The tray-icon sentence is dropped when the Restart Ollama button follows
                          # the write: the restart is then offered in this card, not told.
                          preview=[ctx.t("setup.preview.user_env", name="OLLAMA_MODELS",
                                         value=target, old=old),
                                   *([] if restart_argv(ctx, plat, profile) else
                                     [ins.restart_ollama(ctx, plat)])],
                          fix_kind=SET_USER_ENV,
                          fix_args={"name": "OLLAMA_MODELS", "value": target})]
    # No writer here (or no target known): the same change by hand.
    lines = (ins.user_env_set(ctx, plat, "OLLAMA_MODELS", target) if target
             else [ctx.t("setup.instr.env_unknown_target")])
    return [SetupItem(item_id, INSTRUCTIONS, "setup.env.models_differ",
                      {"values": ", ".join(sorted(distinct))}, instructions=lines)]


def _network_items(ctx: SetupContext, plat: str, gap_ids: set[str],
                   profile: dict) -> list[SetupItem]:
    """Ollama network exposure: always instructions; admin when a Machine variable sets it."""
    # Only when WS18 found the exposure.
    if "ollama.network_exposed" not in gap_ids:
        return []
    env = profile.get("environment") or {}
    app = ((profile.get("ollama_settings") or {}).get("app") or {})
    scopes = [scope for scope in ("machine", "user")
              if any(h in str((env.get(scope) or {}).get("OLLAMA_HOST") or "") for h in _EXPOSED)]
    return [SetupItem("ollama.network_exposed", INSTRUCTIONS, "setup.ollama.network_exposed",
                      needs_admin="machine" in scopes,
                      instructions=ins.network_exposure(ctx, plat, bool(app.get("expose")),
                                                        scopes))]


def _store_conflict_items(ctx: SetupContext, plat: str, gap_list: list[dict],
                          profile: dict, env_owns_write: bool = False) -> list[SetupItem]:
    """One item for "the Ollama app and server disagree on the model folder".

    Why one item: the gaps "several folders hold models" and "the app's Model location differs from
    the active store" are the same root issue, and two cards for it repeated the same advice with a
    lone Copy button on each. Their sentences stay (each states a distinct fact); the advice is the
    "several folders" one when it fired (it already says to name one folder in both places and never
    to delete or move a folder), else the mismatch one, and the folder to enter is a copyable step.

    *env_owns_write*: the ``env.ollama_models`` item exists, so it alone owns the OLLAMA_MODELS write.
    Why that item and not this one: it is the variable's own item, it judges every scope (Machine
    needs administrator rights, a value inside a project is refused) and it runs first; this item only
    sees the app/server disagreement and would otherwise show a second button writing the same
    variable, possibly with another value, in a second card.
    """
    by_id = {g["gap_id"]: g for g in gap_list}
    multiple = by_id.get("store.multiple")
    mismatch = by_id.get("ollama.app_store_mismatch")
    # Neither fired: nothing to report.
    if not multiple and not mismatch:
        return []
    # A leftover store that no setting names is neutral info: the server's store is known and nothing can
    # start with the other folder, so there is no fix to offer and a warning would have none (style guide
    # 7.11). Shown as an ok line with the size, never as a warning.
    if multiple and multiple["severity"] == "info" and not mismatch:
        used = server_store(profile)
        others = [s for s in (profile.get("model_store") or {}).get("stores") or []
                  if s.get("models") and not _same_folder(s.get("path"), used)]
        return [SetupItem("store.leftover", OK, "setup.store.leftover",
                          {"path": ", ".join(str(s["path"]) for s in others),
                           "size": gb_text(sum(int(s.get("blob_bytes") or 0) for s in others)),
                           "server": used or ""})]
    details = " ".join(g["detail"] for g in (multiple, mismatch) if g)
    # The advice of the gap that carries the safety text; the mismatch advice only when alone.
    fix = (multiple or mismatch)["fix"]
    # The folder to paste: the owner's configured store (server's live store, else user variable, else
    # app setting), never a built-in default; the stored active_path is only the last resort.
    folder = authoritative_store(profile) or _active_store(profile)[0]
    severity = "warning"
    params = {"detail": details, "severity": severity}
    user_value = env_models(profile)["user"]
    # The user variable already names that folder: writing it again changes nothing. The warning stays
    # until Ollama restarts, so the item is instructions that end with the restart step.
    already_set = bool(folder) and bool(user_value) and _same_folder(user_value, folder)
    # The hub writes user-scope variables on Windows only, and never a folder inside a project (the
    # env.ollama_models item owns that case). Without a writer, a folder or on another platform the
    # item is the sentence and the folder to paste, as before.
    can_write = (bool(folder) and not already_set and not env_owns_write and ctx.env_writer is not None
                 and plat == "windows" and not inside_git_repo(Path(folder)))
    if can_write:
        old = user_value or ctx.t("setup.value.unset")
        # Fixable: "Set Model Folder" writes OLLAMA_MODELS (HKCU\Environment) via the shared SET_USER_ENV
        # fixer, so the CLI and both screens run one code path. No model folder is moved, renamed or
        # deleted: only the variable changes. The preview ends with the restart step, which the Done line
        # repeats after the click. The advice and the pasteable folder stay as steps (the app's own
        # Model location is still entered by hand).
        return [SetupItem("ollama.store_conflict", FIXABLE, "setup.gap.other", params,
                          # Same as the env item: no tray-icon sentence when the button follows the write.
                          preview=[ctx.t("setup.preview.user_env", name="OLLAMA_MODELS", value=folder,
                                         old=old),
                                   *([] if restart_argv(ctx, plat, profile) else
                                     [ins.restart_ollama(ctx, plat)])],
                          instructions=ins.store_conflict(ctx, fix, folder),
                          fix_kind=SET_USER_ENV,
                          fix_args={"name": "OLLAMA_MODELS", "value": folder})]
    # The variable already names the store in use, but the old Ollama app's settings.json still names
    # another folder: that file is what keeps the warning up, so its update is this card's fix.
    legacy = _legacy_settings_item(ctx, plat, profile, folder, params, fix)
    if legacy is not None:
        return [legacy]
    lines = ins.store_conflict(ctx, fix, folder)
    # Variable already set: the only open step is restarting Ollama so the server reads it.
    # One owner for the restart too: when env.ollama_models exists its card carries the restart, so this
    # card would repeat the button. After an applied restart no restart step is left at all.
    if already_set and (env_owns_write or restarted_after_env_write(ctx.log_path)):
        return [SetupItem("ollama.store_conflict", INSTRUCTIONS, "setup.gap.other", params,
                          instructions=lines)]
    if already_set:
        # A button when this PC can restart Ollama safely; else the tray-icon sentence stays.
        button = restart_item(ctx, plat, profile, "ollama.store_conflict", "setup.gap.other", params, lines)
        if button is not None:
            return [button]
        lines.append(ins.restart_ollama(ctx, plat))
    return [SetupItem("ollama.store_conflict", INSTRUCTIONS, "setup.gap.other", params,
                      instructions=lines)]


def _legacy_settings_item(ctx: SetupContext, plat: str, profile: dict, folder: str | None,
                          params: dict, fix: str) -> SetupItem | None:
    """The store-conflict card as "Update Old Ollama Settings", or None when that file is not the open cause.

    Bug fixed: the owner's User variable, the app's Model location and the server all used one folder,
    yet the card kept warning about another folder "named by an OLLAMA_MODELS variable or by Ollama
    Settings > Model location". Only the old app's settings.json (modelLocation) still named it, and
    no step on the card changed that file, so the warning had no fix. The fix points that one entry at
    the store in use, after a backup copy beside the file (owner approval: back up first, on click).

    None when: not Windows (only the Windows app wrote the file), no file or no entry, the entry already
    names *folder*, no folder is known, or *folder* is inside a source project (the variable's own item
    refuses that folder, so this card must not write it elsewhere).
    """
    oset = profile.get("ollama_settings") or {}
    path = oset.get("legacy_path")
    old = oset.get("legacy_model_location")
    # Nothing to change, or nowhere to point it: the card keeps its other steps.
    if plat != "windows" or not path or not old or not folder or _same_folder(old, folder):
        return None
    # Same refusal as the variable write: a store inside a source project is never made the target.
    if inside_git_repo(Path(folder)):
        return None
    try:
        # The name shown now is the one the fix uses; an existing backup is never overwritten.
        backup = str(legacy_settings.backup_path(path))
    except FileExistsError:
        # Every backup name is taken: no button whose backup promise cannot be kept.
        return None
    return SetupItem("ollama.store_conflict", FIXABLE, "setup.gap.other", params,
                     preview=[ctx.t("setup.preview.legacy_location", file=path, old=old, value=folder),
                              ctx.t("setup.preview.legacy_backup", backup=backup)],
                     # The gap's advice stays under the change (never delete or move a folder whole); the
                     # folder to paste is left out: the click writes it, so there is nothing to type.
                     instructions=[Step(fix)],
                     fix_kind=UPDATE_LEGACY_SETTINGS,
                     fix_args={"path": path, "value": folder, "backup": backup})


def _key_items(ctx: SetupContext, settings: dict) -> list[SetupItem]:
    """Each engine that needs an API key has one (C13 ``key_status``, presence only)."""
    out: list[SetupItem] = []
    for engine in settings.get("engines_needing_keys") or []:
        item_id = f"keys.present:{engine}"
        # WS20's key store is not available: presence cannot be checked.
        if ctx.key_status is None:
            out.append(SetupItem(item_id, UNKNOWN, "setup.keys.unknown", {"engine": engine}))
            continue
        try:
            status = ctx.key_status(engine)
        except Exception:  # noqa: BLE001 - a damaged or unreadable store must not stop the check
            # KeyStoreError (damaged file, no protector, bad engine id): say it could not be
            # read. The error text is not shown; C13 errors never hold a value, but the
            # screen needs none of it.
            out.append(SetupItem(item_id, UNKNOWN, "setup.keys.unreadable", {"engine": engine}))
            continue
        if status == "present":
            out.append(SetupItem(item_id, OK, "setup.keys.present", {"engine": engine}))
        else:
            # Keys go in only through the key store's hidden prompt, never through a fix.
            out.append(SetupItem(item_id, INSTRUCTIONS, "setup.keys.absent", {"engine": engine},
                                 instructions=ins.set_key(ctx, engine)))
    return out


def _storage_items(ctx: SetupContext, plat: str, profile: dict,
                   settings: dict) -> list[SetupItem]:
    """The C10 drive recommendation is applied: model store and hub cache folders."""
    rec = settings.get("storage_recommendation")
    # No storage report yet: nothing to compare.
    if not isinstance(rec, dict):
        return []
    out: list[SetupItem] = []
    engines = (rec.get("engines") or {}).get("folder")
    active, _installed, _stores = _active_store(profile)
    env = profile.get("environment") or {}
    machine_scope = bool((env.get("machine") or {}).get("OLLAMA_MODELS"))
    # Engines: the model store should sit in the recommended folder.
    if engines and active:
        # Every store a move must not land in: the stores found, the active
        # one, the server's and every folder an Ollama setting names.
        known = [s.get("path") for s in (profile.get("model_store") or {}).get("stores") or []]
        known += [active, server_store(profile), *configured_stores(profile)]
        # Compared as folders (case, trailing slash, links), like every other store test.
        if _same_folder(engines, active):
            out.append(SetupItem("storage.engines", OK, "setup.storage.engines_applied",
                                 {"path": active}))
        elif inside_git_repo(Path(engines)):
            # Never advise moving weights into a source project, even when a
            # stale recommendation names one; choose another folder instead.
            out.append(SetupItem("storage.engines", INSTRUCTIONS,
                                 "setup.storage.engines_differ",
                                 {"path": active, "recommended": engines},
                                 instructions=[ctx.t("setup.instr.move_store.target_in_project",
                                                     target=engines)]))
        elif model_store.move_target_conflict(engines, known):
            # Fix: the move advice never looked at the target. A target that
            # already holds a store (or is, or sits in, a known store) would
            # merge two stores' blobs and manifests, or move a store into
            # itself; refuse and ask for another folder.
            out.append(SetupItem("storage.engines", INSTRUCTIONS,
                                 "setup.storage.engines_differ",
                                 {"path": active, "recommended": engines},
                                 instructions=[ctx.t("setup.instr.move_store.target_holds_store",
                                                     target=engines)]))
        else:
            # Only the store subfolders move: the active folder can be the
            # Ollama install folder (ollama.exe next to its store) or hold
            # another store, so moving the folder whole could take the program.
            # parts_to_name: an unreadable store still gets every STORE_PARTS name.
            parts = [str(p) for p in model_store.parts_to_name(active)]
            out.append(SetupItem("storage.engines", INSTRUCTIONS,
                                 "setup.storage.engines_differ",
                                 {"path": active, "recommended": engines},
                                 needs_admin=machine_scope and plat == "windows",
                                 instructions=ins.move_store(ctx, plat, active, engines,
                                                             machine_scope, parts)))
    cache = (rec.get("cache") or {}).get("folder")
    current = _folder_paths(settings)["cache"]
    # Cache: a hub setting, so the hub can change it after the click.
    if cache:
        if current and Path(cache) == Path(current):
            out.append(SetupItem("storage.cache", OK, "setup.storage.cache_applied",
                                 {"path": current}))
        elif ctx.settings_writer is not None:
            old = current or ctx.t("setup.value.unset")
            out.append(SetupItem("storage.cache", FIXABLE, "setup.storage.cache_differ",
                                 {"path": old, "recommended": cache},
                                 preview=[ctx.t("setup.preview.setting", setting="paths.cache",
                                                old=old, new=cache),
                                          ctx.t("setup.preview.cache_left")],
                                 fix_kind=WRITE_SETTING,
                                 fix_args={"key": "paths.cache", "value": cache}))
        else:
            old = current or ctx.t("setup.value.unset")
            out.append(SetupItem("storage.cache", INSTRUCTIONS, "setup.storage.cache_differ",
                                 {"path": old, "recommended": cache},
                                 instructions=[ctx.t("setup.instr.setting", setting="paths.cache",
                                                     new=cache)]))
    return out


def check_all(profile: dict, settings: dict, context: SetupContext | None = None) -> list[SetupItem]:
    """Every setup item for *profile* (C14) and *settings* (C15 fields above), in screen order.

    Read only: nothing is created, written, downloaded or started.
    """
    ctx = context or SetupContext(localizer=get_localizer())
    plat = ctx.platform_name or profile.get("platform_name") or "windows"
    tag = (settings.get("model") or {}).get("tag")
    # The gap texts use this context's localizer, like every other line of the screen.
    gap_list = find_gaps(profile, [tag] if tag else [], ctx.t)
    gap_ids = {g["gap_id"] for g in gap_list}
    items: list[SetupItem] = []

    # Probe failures first: the screen must say what could not be checked.
    for g in gap_list:
        if g["gap_id"].startswith("probe."):
            items.append(SetupItem(g["gap_id"], UNKNOWN, "setup.probe_failed",
                                   {"section": g["evidence"].split(".")[0], "error": g["detail"]}))

    folders = _folder_paths(settings)
    for name in HUB_FOLDERS:
        path = folders[name]
        # No root and no explicit path: where the folder belongs is unknown.
        if path is None:
            items.append(SetupItem(f"folders.{name}", UNKNOWN, "setup.folder.unset",
                                   {"name": name}))
        else:
            items.append(_folder_item(ctx, f"folders.{name}", "setup.folder.present", path))

    # Ollama: installed (install with winget after the click), up to date
    # (on request), and the server running (start it after the click).
    items.extend(prereq.ollama_items(ctx, plat, profile, _ok(profile.get("ollama"))))

    python = profile.get("python")
    version = str((python or {}).get("version") or "")
    # Python: the WS18 rule decides old; a missing version is unknown.
    if not _ok(python) or not version:
        items.append(SetupItem("python.version", UNKNOWN, "setup.python.unknown"))
    else:
        # Old: install Python 3.14 with winget after the click, else instructions.
        items.extend(prereq.python_items(ctx, plat, version, "python.old" in gap_ids))

    # nvidia-smi matters on Windows only (free VRAM before a load).
    if plat == "windows":
        tools = profile.get("tools")
        if not _ok(tools):
            items.append(SetupItem("tools.nvidia_smi", UNKNOWN, "setup.nvidia_smi.unknown"))
        elif "tools.nvidia_smi_missing" in gap_ids:
            items.append(SetupItem("tools.nvidia_smi", INSTRUCTIONS, "setup.nvidia_smi.missing",
                                   instructions=ins.install_nvidia_driver(ctx)))
        else:
            items.append(SetupItem("tools.nvidia_smi", OK, "setup.nvidia_smi.ok"))

    items.extend(_model_items(ctx, profile, settings))
    items.extend(_store_items(ctx, profile))
    env_items = _env_items(ctx, plat, profile)
    items.extend(env_items)
    items.extend(_network_items(ctx, plat, gap_ids, profile))
    # One owner for the OLLAMA_MODELS write: when the env item is present it owns it (see the function).
    items.extend(_store_conflict_items(ctx, plat, gap_list, profile, env_owns_write=bool(env_items)))
    # D10 Sysmem Fallback: changed by hand in NVIDIA App (or Control Panel), so instructions only.
    # Not marked needs_admin: the card would claim administrator rights for NVIDIA App, which is
    # unverified; the Control Panel step states its own need.
    gpu = profile.get("gpu") or {}
    if "gpu.sysmem_fallback" in gap_ids:
        items.append(SetupItem("gpu.sysmem_fallback", INSTRUCTIONS, "setup.gpu.sysmem_fallback",
                               # Programs with their own blocking value are named in an extra step.
                               instructions=ins.sysmem_fallback(ctx, plat, sysmem_overrides(gpu)),
                               facts=ins.sysmem_facts(ctx, gpu)))
    elif sysmem_unchecked(gpu):
        # Not read, or not understood: nothing the person does is known to change that, so it is
        # neutral information and never a warning (UI style guide 7.11).
        items.append(SetupItem("gpu.sysmem_fallback", OK, "setup.gpu.sysmem_unread",
                               facts=ins.sysmem_facts(ctx, gpu), neutral=True))
    items.extend(_key_items(ctx, settings))
    items.extend(_storage_items(ctx, plat, profile, settings))

    # Every other WS18 gap: shown with its own "what to do" text.
    for g in gap_list:
        gid = g["gap_id"]
        if gid in _HANDLED_GAPS or gid.startswith("probe."):
            continue
        # The context-length advice is steps (a click path, then the variable to remove), not one sentence.
        lines = (ins.context_length(ctx, plat, HUB_CONTEXT) if gid == "ollama.context_length"
                 else ins.from_profile(ctx, g["fix"]))
        items.append(SetupItem(gid, INSTRUCTIONS, "setup.gap.other",
                               {"detail": g["detail"], "severity": g["severity"]},
                               instructions=lines))
    return _dedupe(items)


def _dedupe(items: list[SetupItem]) -> list[SetupItem]:
    """Keep the first item per id: one gap rule can fire twice on the same evidence."""
    seen: set[str] = set()
    out: list[SetupItem] = []
    for item in items:
        # A repeated id would give the screen two buttons for one fix.
        if item.item_id in seen:
            continue
        seen.add(item.item_id)
        out.append(item)
    return out


def find_item(items: list[SetupItem], item_id: str) -> SetupItem | None:
    """The item with *item_id*, or None."""
    for item in items:
        # Ids are unique after _dedupe.
        if item.item_id == item_id:
            return item
    return None
