"""One-click fix for literal user-facing text in a VS Code extension ``package.json``.

The audit rule ``manifest.literal_string`` (``hub.configcheck.rules_manifest``) names every contributed
string that VS Code cannot translate because it is not a ``%key%`` reference. This module builds the
edit that fixes them: each literal in ``package.json`` becomes ``%key%`` and the English text goes
into the ``package.nls.json`` beside it under that key.

Two steps, like ``projconf save``: :func:`plan` only reads and returns what would change (the diff a
screen shows inline), and :func:`apply` writes it. Writing is the caller's gate (the project's write
approval); nothing here decides who may write.

Key names are deterministic: the same manifest always gets the same keys, derived from the place the
text sits in ``contributes`` and styled like the keys the extension already has
(``command.openFinding``, ``config.toast.minSeverity``, ``view.setup``). A key that already holds the
same text is reused; a key that holds other text is never overwritten, the new key gets a numeric
suffix (``.2``, ``.3``) instead, so no existing text is lost or changed.

A text the edit cannot place exactly (its line is not found, or the line is ambiguous) is reported in
``skipped`` and left as it is: the fix never guesses at a formatting it cannot reproduce.
"""
from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path

from hub.configcheck import files, rules_manifest
from hub.l10n import t

NLS_NAME = "package.nls.json"
SCHEMA = "project-config-manifest-text.v1"

# A diff line longer than this is a minified or one-line manifest: the preview then carries only the changed
# fragments (the one place that decides it; screens draw ``before``/``after`` as given, never re-cut them).
LONG_LINE_LIMIT = 160
# Characters kept on each side of a changed text in a fragment, so the reader can find the place.
FRAGMENT_CONTEXT = 24
# Marks every cut of a fragment.
ELLIPSIS = "…"

# The key prefix of each contribution point, as the extension's own nls keys name them.
_PREFIX = {
    "commands": "command", "configuration": "config", "views": "view", "viewsContainers": "viewContainer",
    "menus": "menu", "submenus": "submenu", "walkthroughs": "walkthrough", "keybindings": "keybinding",
    "languageModelTools": "tool", "customEditors": "customEditor",
}
# The field that IS the item's name, so its key carries no field suffix ("command.refresh", "config.repoPath").
_PRIMARY = {"commands": "title", "configuration": "description", "views": "name"}
# Fields that identify a list item (the first one present names it in the key).
_ID_FIELDS = ("command", "id", "viewType", "name")
# List fields whose items are matched by position to the sibling ``enum`` values, with the suffix each gets.
_ENUM_LISTS = {"enumDescriptions": "", "markdownEnumDescriptions": ".markdown", "enumItemLabels": ".label"}
# Characters a key may hold; anything else (a slash in a menu id, a space) becomes an underscore.
_BAD_KEY_CHAR = re.compile(r"[^A-Za-z0-9_.\-]")


def _part(text: object) -> str:
    """One key segment from a name: unsafe characters replaced, never empty."""
    return _BAD_KEY_CHAR.sub("_", str(text)).strip(".") or "item"


def _node_at(data: object, trail: tuple) -> object:
    """The value at *trail* (dict keys and list indexes) inside *data*, or None when it is not there."""
    node = data
    for token in trail:
        try:
            node = node[token]
        except (KeyError, IndexError, TypeError):
            return None
    return node


def _item_id(item: object, index: int, section: str) -> str:
    """The name of one list item for a key: its command, id or name, else its position."""
    if isinstance(item, dict):
        for field in _ID_FIELDS:
            # A view's "name" is its displayed text, not an identifier, so it never names the view.
            if field == "name" and section == "views":
                continue
            value = item.get(field)
            if isinstance(value, str) and value:
                # "saropaTranslate.openFinding" -> "openFinding": the extension's own prefix is noise in a key.
                return _part(value.rsplit(".", 1)[-1] if field == "command" else value)
    return str(index)


def derive_key(data: dict, trail: tuple) -> str:
    """The deterministic base key for the literal at *trail* (``("contributes", "commands", 2, "title")``).

    Not unique by itself: :func:`plan` resolves collisions against the existing keys.
    """
    section = str(trail[1]) if len(trail) > 1 else "contributes"
    parts = [_PREFIX.get(section, _part(section))]
    # A command category is one text shared by dozens of commands: one key named for the text, not one
    # per command (a real 120-command manifest got 120 identical nls lines from the per-command form).
    if section == "commands" and trail[-1] == "category":
        words = re.findall(r"[A-Za-z0-9]+", str(_node_at(data, trail)))
        slug = "".join(w.lower() if i == 0 else w[:1].upper() + w[1:] for i, w in enumerate(words))[:40]
        if slug:
            return f"category.{slug}"
    # Everything between the section and the field: container keys, list items, setting names.
    middle = trail[2:-1]
    leaf = trail[-1]
    enum_index = None
    # A list field ("enumDescriptions", 1): the field is the one before the index.
    if isinstance(leaf, int) and len(trail) >= 2:
        enum_index, leaf, middle = leaf, trail[-2], trail[2:-2]
    for pos, token in enumerate(middle, start=2):
        if isinstance(token, int):
            # The item itself sits at the trail up to and including its index.
            parts.append(_item_id(_node_at(data, trail[:pos + 1]), token, section))
        elif section in ("configuration", "languageModelTools") and token == "properties":
            # The wrapper object of settings or tool parameters; the next token (the name) identifies the entry.
            continue
        elif section == "languageModelTools" and token == "inputSchema":
            # The extension's own keys name a tool parameter "tool.<tool>.param.<name>".
            parts.append("param")
        elif section == "configuration" and trail[pos - 1] == "properties" and "." in str(token):
            # "saropaTranslate.toast.minSeverity" -> "toast.minSeverity": the extension's own prefix is noise.
            parts.append(_part(str(token).split(".", 1)[1]))
        else:
            parts.append(_part(token))
    parent = _node_at(data, trail[:-1] if enum_index is None else trail[:-2])
    if enum_index is not None and str(leaf) in _ENUM_LISTS:
        values = parent.get("enum") if isinstance(parent, dict) else None
        # Matched by position like VS Code does; no enum value at that place falls back to the position.
        value = values[enum_index] if isinstance(values, list) and enum_index < len(values) else None
        parts.append(_part(value if isinstance(value, str) else f"{leaf}.{enum_index}") + _ENUM_LISTS[str(leaf)])
    elif len(parts) == 1:
        # A text with no item around it ("configuration.title"): the field alone says what it is.
        parts.append(_part(leaf))
    else:
        primary = _PRIMARY.get(section)
        # markdownDescription is the primary text only when the setting has no plain description of its own.
        markdown_alone = leaf == "markdownDescription" and primary == "description" \
            and not (isinstance(parent, dict) and isinstance(parent.get("description"), str))
        # A tool parameter's description is the parameter's own text ("...param.file"), like a setting's.
        param_text = section == "languageModelTools" and "param" in parts and leaf == "description"
        if leaf != primary and not markdown_alone and not param_text:
            parts.append(_part(leaf))
    return ".".join(parts)


def _free_key(base: str, text: str, nls: dict, taken: dict[str, str]) -> tuple[str, bool]:
    """(key, reused): *base* when free or already holding *text*, else the first free ``base.N``."""
    candidate, number = base, 1
    while True:
        held = taken.get(candidate, nls.get(candidate))
        if held is None:
            return candidate, False
        # The same text under the same key is already what is wanted: reference it, add nothing.
        if held == text:
            return candidate, True
        number += 1
        candidate = f"{base}.{number}"


def _edit_line(line: str, text: str, leaf: object, key: str) -> str | None:
    """*line* with the JSON string of *text* replaced by ``"%key%"``; None when it cannot be done exactly."""
    new = json.dumps(f"%{key}%")
    tokens = list(rules_manifest.STRING_TOKEN.finditer(line))
    hits = []
    for index, token in enumerate(tokens):
        # Matched by the text the token decodes to, so any escaping (é, \/, raw) is found and kept apart.
        if rules_manifest.decode_token(token.group()) != text:
            continue
        # A string followed by a colon is a key, never the value to replace.
        if line[token.end():].lstrip().startswith(":"):
            continue
        if isinstance(leaf, str):
            # A field must be written as "field": "text" on this line, so a same text in another field is never hit.
            before = tokens[index - 1] if index else None
            if before is None or rules_manifest.decode_token(before.group()) != leaf \
                    or not re.fullmatch(r"\s*:\s*", line[before.end():token.start()]):
                continue
        hits.append(token)
    # A field's text may appear twice on one (minified) line: the edits run in document order, so the first
    # hit is the one this literal means and the second is found as the first once this one is replaced.
    # A list item has no field to tell two equal texts apart, so two hits stay ambiguous and are skipped.
    if not hits or (len(hits) > 1 and not isinstance(leaf, str)):
        return None
    return line[:hits[0].start()] + new + line[hits[0].end():]


def _add_keys(nls_text: str, added: list[tuple[str, str]]) -> str | None:
    """*nls_text* with *added* (key, text) pairs appended before the closing brace; None when it has no shape to edit."""
    stripped = nls_text.rstrip()
    if not stripped.endswith("}"):
        return None
    eol = "\r\n" if "\r\n" in nls_text else "\n"
    # The indent of the first key keeps the new lines in the file's own style (two spaces when it is empty).
    found = re.search(r"\n([ \t]+)\"", nls_text)
    indent = found.group(1) if found else "  "
    body = stripped[:-1].rstrip()
    lines = [f"{indent}{json.dumps(key)}: {json.dumps(text, ensure_ascii=False)}" for key, text in added]
    comma = "" if body.endswith("{") else ","
    return body + comma + eol + ("," + eol).join(lines) + eol + "}" + nls_text[len(stripped):]


def _read(path: Path) -> tuple[str, bool] | None:
    """(text, had_bom) of a UTF-8 file, or None when it cannot be read as UTF-8."""
    try:
        raw = path.read_bytes()
        return raw.decode("utf-8-sig"), raw.startswith(b"\xef\xbb\xbf")
    except (OSError, UnicodeDecodeError):
        return None


def _clip(text: str, clip: bool = True) -> str:
    """*text* cut to :data:`LONG_LINE_LIMIT` characters with an ellipsis; shorter text (or ``clip`` off) is returned as it is."""
    return text if not clip or len(text) <= LONG_LINE_LIMIT else text[:LONG_LINE_LIMIT - 1] + ELLIPSIS


def _window(line: str, start: int, end: int, clip: bool = True) -> str:
    """``line[start:end]`` widened by the context on both sides, an ellipsis where the line goes on, clipped."""
    low, high = max(0, start - FRAGMENT_CONTEXT), min(len(line), end + FRAGMENT_CONTEXT)
    body = _clip(line[low:high], clip)
    # A clipped body already ends in an ellipsis; a second one would read as two cuts where there is one.
    tail = ELLIPSIS if high < len(line) and not body.endswith(ELLIPSIS) else ""
    return (ELLIPSIS if low else "") + body + tail


def fragment_pair(before: str, after: str, clip: bool = True) -> tuple[str, str]:
    """The ``(before, after)`` to show for one changed line: whole lines, or the changed fragments of a long one.

    A line within :data:`LONG_LINE_LIMIT` is returned whole (a normal multi-line manifest keeps whole-line
    diffs). A longer line is a minified manifest where the whole line would bury the change, so only each
    changed text is kept, with :data:`FRAGMENT_CONTEXT` characters around it; changed texts closer together
    than the two contexts share one fragment, and separate fragments are joined by an ellipsis. Each fragment
    is clipped to the limit; ``clip=False`` returns the same cut with every changed text complete, which is
    what a person approving a write can ask to see.
    """
    if len(before) <= LONG_LINE_LIMIT and len(after) <= LONG_LINE_LIMIT:
        return before, after
    old = list(rules_manifest.STRING_TOKEN.finditer(before))
    new = list(rules_manifest.STRING_TOKEN.finditer(after))
    # The fix only swaps one string for another, so both lines hold the same strings in the same places and
    # everything between them is identical; the changed strings are the ones that differ by position.
    changed = [i for i in range(min(len(old), len(new))) if old[i].group() != new[i].group()]         if len(old) == len(new) else []
    if not changed:
        # No string-by-string match (a shape the fix did not produce): cut around the common start and end instead.
        head = next((i for i, (a, b) in enumerate(zip(before, after)) if a != b), min(len(before), len(after)))
        tail = 0
        while tail < min(len(before), len(after)) - head and before[-1 - tail] == after[-1 - tail]:
            tail += 1
        return _window(before, head, len(before) - tail, clip), _window(after, head, len(after) - tail, clip)
    # Neighbors whose gap fits inside the two contexts are one fragment.
    groups: list[list[int]] = [[changed[0]]]
    for index in changed[1:]:
        if old[index].start() - old[groups[-1][-1]].end() <= 2 * FRAGMENT_CONTEXT:
            groups[-1].append(index)
        else:
            groups.append([index])
    shown_before = f" {ELLIPSIS} ".join(_window(before, old[g[0]].start(), old[g[-1]].end(), clip) for g in groups)
    shown_after = f" {ELLIPSIS} ".join(_window(after, new[g[0]].start(), new[g[-1]].end(), clip) for g in groups)
    return shown_before, shown_after


def _change(file: str, line: int, before: str, after: str, shown: tuple[str, str], full: tuple[str, str]) -> dict:
    """One ``changes`` entry: the cut ``shown`` pair, plus ``full_before``/``full_after`` only when the cut lost text.

    The full pair is carried by the hub (never re-derived by a screen) so a card can reveal it on request;
    an entry whose cut lost nothing carries no extra keys, so most previews stay as small as before.
    """
    entry = {"file": file, "line": line, "before": shown[0], "after": shown[1]}
    if full != shown:
        entry["full_before"], entry["full_after"] = full
    return entry


def _plan_one(root: Path, path: Path) -> dict:
    """The plan of one ``package.json``: keys, changes, skipped, and the two new texts (``None`` when no edit)."""
    rel = files.rel(root, path)
    nls_path = path.parent / NLS_NAME
    nls_rel = files.rel(root, nls_path)
    out: dict = {"keys": [], "changes": [], "skipped": [], "write": None}
    read = _read(path)
    try:
        data = json.loads(read[0]) if read else None
    except ValueError:
        data = None
    # A new nls file takes the manifest's own line ending (a CRLF manifest got an LF-only sibling before).
    new_eol = "\r\n" if read and "\r\n" in read[0] else "\n"
    nls_read = _read(nls_path) if nls_path.is_file() else ("{}" + new_eol, False)
    try:
        nls = json.loads(nls_read[0]) if nls_read else None
    except ValueError:
        nls = None
    literals = rules_manifest.literals(read[0], data) if read and isinstance(data, dict) else []
    if not isinstance(data, dict) or not isinstance(nls, dict):
        # A damaged pair is not edited; each literal is listed with the one reason, so the card still says what is wrong.
        out["skipped"] = [{"file": rel, "where": where, "text": value, "reason": t("projconf.skipped.unreadable")}
                          for where, value, _line, _trail in literals]
        return out
    text, had_bom = read
    # Cut at line feeds only (same cut as the audit's line numbers); splitlines would tear a text holding U+2028.
    lines = rules_manifest.split_lines(text)
    # Edits go onto this copy one after another: two texts on one line (a one-line view entry) are both
    # placed, the second on the line the first already changed.
    current = list(lines)
    touched: set[int] = set()
    taken: dict[str, str] = {}
    edited: list[tuple[str, str, str, tuple]] = []  # (key, where, value, trail)
    for where, value, number, trail in literals:
        base = derive_key(data, trail)
        key, reused = _free_key(base, value, nls, taken)
        leaf = trail[-1] if isinstance(trail[-1], str) else None
        # The line the audit cited first; when it was taken by another text (or not found) any line that
        # holds this exact field and text once is used, so a text is skipped only when truly ambiguous.
        order = ([number - 1] if number else []) + [n for n in range(len(current)) if n != (number or 0) - 1]
        placed = next(((n, new) for n in order if (new := _edit_line(current[n], value, leaf, key)) is not None), None)
        if placed is None:
            out["skipped"].append({"file": rel, "where": where, "text": value, "reason": t(
                "projconf.skipped.ambiguous" if number else "projconf.skipped.no_line")})
            continue
        current[placed[0]] = placed[1]
        touched.add(placed[0])
        if not reused:
            taken[key] = value
        edited.append((key, where, value, trail))
        out["keys"].append({"file": rel, "where": where, "key": key, "text": value, "line": placed[0] + 1, "reused": reused})
    if not edited:
        return out
    # Prove the result before offering it: both files parse, every place now holds its reference, every key its text.
    new_text = "".join(current)
    new_nls_text = _add_keys(nls_read[0], list(taken.items())) if taken else nls_read[0]
    try:
        new_data = json.loads(new_text)
        new_nls = json.loads(new_nls_text) if new_nls_text is not None else None
    except ValueError:
        new_data, new_nls = None, None
    proved = isinstance(new_data, dict) and isinstance(new_nls, dict) and all(
        _node_at(new_data, trail) == f"%{key}%" and new_nls.get(key) == value for key, _w, value, trail in edited)
    if not proved:
        # The edit could not be proven, so nothing of this manifest is offered for writing.
        out["skipped"] += [{"file": rel, "where": where, "text": value, "reason": t("projconf.skipped.ambiguous")}
                           for _k, where, value, _t in edited]
        out["keys"] = []
        return out
    for index in sorted(touched):
        # A long (minified) line is shown as its changed fragments, cut once here for every screen.
        old_line, new_line = lines[index].strip(), current[index].strip()
        out["changes"].append(_change(rel, index + 1, old_line, new_line, fragment_pair(old_line, new_line),
                                      fragment_pair(old_line, new_line, clip=False)))
    # The lines the nls file gains, numbered as in its new text (found by key, so a changed layout cannot skew them).
    new_nls_lines = (new_nls_text or "").split("\n")
    for key, value in taken.items():
        at = next((n for n, line in enumerate(new_nls_lines, start=1) if line.lstrip().startswith(json.dumps(key) + ":")), 0)
        added = f"{json.dumps(key)}: {json.dumps(value, ensure_ascii=False)}"
        out["changes"].append(_change(nls_rel, at, "", added, ("", _clip(added)), ("", added)))
    bom = "﻿" if had_bom else ""
    out["write"] = {"package": (path, bom + new_text),
                    "nls": (nls_path, (bom if nls_read[1] else "") + new_nls_text) if taken else None}
    return out


def plan(root: Path) -> dict:
    """What the fix would change in every extension manifest under *root*; reads only, writes nothing.

    The document is the one :func:`apply` also returns: ``keys`` (the proposed names), ``changes``
    (each line before and after, in both files), ``skipped`` (texts left as they are, with the reason).
    The ``_write`` entry holds the new file texts and never leaves this module as JSON.
    """
    keys: list[dict] = []
    changes: list[dict] = []
    skipped: list[dict] = []
    writes: list[tuple[Path, str]] = []
    for path, _text, _data in rules_manifest.manifests(root):
        one = _plan_one(root, path)
        keys += one["keys"]
        changes += one["changes"]
        skipped += one["skipped"]
        if one["write"]:
            nls = one["write"]["nls"]
            # The nls file first: a manifest must never point at a key that is not in the file yet.
            if nls:
                writes.append(nls)
            writes.append(one["write"]["package"])
    # The digest names exactly what the keys and files are, so a write can insist on the plan that was shown.
    digest = hashlib.sha256(json.dumps([(k["file"], k["where"], k["key"], k["text"]) for k in keys],
                                       ensure_ascii=False).encode("utf-8")).hexdigest()[:16]
    return {"schema": SCHEMA, "digest": digest, "keys": keys, "changes": changes, "skipped": skipped, "written": [],
            "refused": [], "_write": writes}


def apply(root: Path, document: dict) -> list[str]:
    """Write the files of a :func:`plan` document; returns the project-relative paths written, in order."""
    # Imported on use: planning never needs the write layer.
    from hub.write.atomic import atomic_write_bytes  # noqa: PLC0415

    written: list[str] = []
    for path, text in document["_write"]:
        # Bytes written as UTF-8 exactly as built, so line endings and a BOM stay as the file had them.
        atomic_write_bytes(path, text.encode("utf-8"))
        written.append(files.rel(root, path))
    return written
