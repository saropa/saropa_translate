#!/usr/bin/env python3
"""Command ``screens``: screenshots of the extension's screens from a real VS Code window.

Run (from the repo root):
    py -3 scripts/build.py screens                      every tab, theme and width, one built-in state
    py -3 scripts/build.py screens --fixtures DIR       one state per subfolder of DIR
    py -3 scripts/build.py screens --tabs problems --themes dark --widths 1280

How it works (Windows only):
  * compile the extension, then start the installed VS Code (``code.cmd``) with
    ``--extensionDevelopmentPath``, a throwaway user-data folder and fixture mode
    (``SAROPA_SCREEN_FIXTURE``), so no project, model or real data is touched;
  * a small driver script, written into the throwaway folder, runs inside that
    window: it opens the tab asked for and switches the color theme;
  * the window is captured with Windows' PrintWindow (through ctypes), so it
    works while other windows cover it; nothing is downloaded;
  * images go to ``reports/screens/<datetime>/<tab>_<state>_<theme>_<width>.png``
    beside a score sheet copied from ``docs/SCREEN_SCORE_SHEET.md``.

Only the window this run started is ever resized, captured or closed: it is
found by a random marker in its title. Other VS Code windows are not touched.

Exit codes: 0 every screenshot taken; 1 something failed (the reason is printed).
"""
from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import struct
import subprocess
import sys
import tempfile
import time
import uuid
import zlib
from datetime import datetime, timezone
from pathlib import Path

# scripts/.shared/commands/cmd_screens.py: the repo root is parents[3].
REPO = Path(__file__).resolve().parents[3]
EXTENSION = REPO / "extension"
# The one list of tab ids; read from the extension source so a new or removed tab follows by itself.
PROTOCOL = EXTENSION / "src" / "screens" / "protocol.ts"
SCORE_SHEET = REPO / "docs" / "SCREEN_SCORE_SHEET.md"

# Short theme name (used in file names) -> VS Code's theme setting value.
THEMES = {"dark": "Dark Modern", "light": "Light Modern", "hc": "Default High Contrast"}
# Width (used in file names) -> window content size in pixels (style guide 1.2).
SIZES = {"1280": (1280, 800), "380": (380, 800)}
# The state captured when no fixture folder is given.
DEFAULT_STATE = "default"
# The folder name the screens show as the project.
SAMPLE_PROJECT = "sample_app"

# Never handed to the VS Code started here: the owner go-ahead and translation target.
DROPPED_ENV = ("SAROPA_TRANSLATE_OWNER_GO", "SAROPA_TRANSLATE_TARGET", "SAROPA_I18N_MACHINE_TRANSLATE", "NODE_OPTIONS")
# Set by a VS Code terminal. Left in place they would hand this launch to the owner's own window
# (VSCODE_IPC_HOOK_CLI) or start Code.exe as plain Node (ELECTRON_RUN_AS_NODE).
DROPPED_PREFIXES = ("VSCODE_", "ELECTRON_")

# Seconds. Waits are for a window on a busy machine; the driver's idle limit closes the
# window by itself if this script dies, so no orphan window is left behind.
START_LIMIT = 90
ACK_LIMIT = 60
CLOSE_LIMIT = 20
DRIVER_IDLE_LIMIT = 150
# Time for a newly opened webview to load before the first comparison of two frames.
SETTLE = 2.0
# A screen with a looping spinner never settles, so the comparisons are capped.
STABLE_TRIES = 8

# The extension-host side. Written into the throwaway folder at run time: it is a
# part of this tool, not of the extension, and must never ship in the install file.
DRIVER_JS = r"""
// Driver for build.py screens: obeys one command file at a time and answers in ack.json.
"use strict";
const fs = require("fs");
const path = require("path");
const vscode = require("vscode");

const COMM = process.env.SAROPA_SHOT_COMM;
const IDLE_MS = Number(process.env.SAROPA_SHOT_IDLE_MS);
const sleep = (ms) => new Promise((resolve) => setTimeout(resolve, ms));

// Write through a rename so the Python side never reads half a file.
function answer(name, body) {
  const file = path.join(COMM, name);
  fs.writeFileSync(file + ".tmp", JSON.stringify(body));
  fs.renameSync(file + ".tmp", file);
}

// A layout command that this VS Code does not have must not stop the capture.
async function quietly(command) {
  try { await vscode.commands.executeCommand(command); } catch (err) { /* optional layout step */ }
}

async function show(step) {
  await vscode.workspace.getConfiguration("workbench").update("colorTheme", step.theme, true);
  // A fresh panel per shot, so no scroll position or earlier tab carries over.
  await quietly("workbench.action.closeAllEditors");
  await vscode.commands.executeCommand("saropaTranslate.openScreen", step.tab);
  // Only the screen belongs in the picture: no side bars, bottom panel or notifications.
  await quietly("workbench.action.closeSidebar");
  await quietly("workbench.action.closeAuxiliaryBar");
  await quietly("workbench.action.closePanel");
  await quietly("notifications.clearAll");
}

exports.run = async function run() {
  let last = 0;
  let heard = Date.now();
  answer("ready.json", { ready: true });
  // Returning from run() closes this window, so every exit path is a plain return.
  while (Date.now() - heard < IDLE_MS) {
    let step = null;
    try { step = JSON.parse(fs.readFileSync(path.join(COMM, "cmd.json"), "utf8")); } catch (err) { /* not written yet */ }
    if (step && step.n > last) {
      last = step.n;
      if (step.quit) { return; }
      try {
        await show(step);
        answer("ack.json", { n: step.n, ok: true });
      } catch (err) {
        answer("ack.json", { n: step.n, ok: false, error: String((err && err.message) || err) });
      }
      heard = Date.now();
    }
    await sleep(100);
    // The extension's own start-up notices arrive seconds late, after show() cleared the
    // first ones; keep clearing so none covers the screen when it is captured.
    await quietly("notifications.clearAll");
  }
};
"""


class ScreensError(Exception):
    """A failure with one plain line for the console."""


# ---- plain helpers (unit tested without VS Code) ---------------------------------

def tab_ids(source: str) -> list[str]:
    """The tab ids listed in protocol.ts ``TAB_IDS``, in its order."""
    found = re.search(r"export const TAB_IDS = \[([^\]]*)\]", source)
    # Fix: ids are camelCase since "projectSettings" joined the list; the old [a-z]+ pattern skipped it, so that
    # tab silently got no screenshot.
    ids = re.findall(r'"([A-Za-z]+)"', found.group(1)) if found else []
    # An empty list would "succeed" with no screenshot, so it is a failure.
    if not ids:
        raise ScreensError(f"no tab list found in {PROTOCOL}")
    return ids


def pick(asked: str | None, known: list[str], what: str) -> list[str]:
    """The comma-separated choices in *asked* (all of *known* when not given); unknown names fail."""
    if not asked:
        return list(known)
    names = [part.strip() for part in asked.split(",") if part.strip()]
    bad = [name for name in names if name not in known]
    if bad or not names:
        raise ScreensError(f"unknown {what} {bad or asked!r}; choose from {', '.join(known)}")
    return names


def is_fixture_folder(folder: Path) -> bool:
    """True when *folder* holds fixture files itself (the layout of screens/fixtures.ts)."""
    return (folder / "frame.json").is_file() or (folder / "tabs").is_dir() or (folder / "checks").is_dir()


def state_name(folder: str) -> str:
    """A fixture folder's name as a state name: the underscore separates the parts of a file name."""
    return re.sub(r"[^A-Za-z0-9,-]+", "-", folder)


def fixture_states(root: Path) -> dict[str, Path]:
    """State name -> fixture folder: *root* itself, or each of its subfolders that holds fixtures."""
    root = root.resolve()
    if not root.is_dir():
        raise ScreensError(f"no fixture folder {root}")
    folders = [root] if is_fixture_folder(root) else sorted(p for p in root.iterdir() if p.is_dir() and is_fixture_folder(p))
    if not folders:
        raise ScreensError(f"no fixture files under {root} (frame.json, tabs/ or checks/)")
    return {state_name(folder.name): folder for folder in folders}


def default_fixture(folder: Path, project: Path, now: datetime) -> Path:
    """Write the built-in fixture (a project checked just now, nothing running) and return its folder."""
    folder.mkdir(parents=True, exist_ok=True)
    frame = {"project": {"name": project.name, "folder": str(project)},
             "checkedAt": now.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
             "rechecking": None, "run": None}
    (folder / "frame.json").write_text(json.dumps(frame), encoding="utf-8")
    return folder


def shot_name(tab: str, state: str, theme: str, width: str, reduced: bool) -> str:
    """``<tab>_<state>_<theme>_<width>.png``; reduce-motion shots are marked on the state."""
    return f"{tab}_{state}{'-reducemotion' if reduced else ''}_{theme}_{width}.png"


def output_folder(base: Path, now: datetime) -> Path:
    """Create and return ``base/<YYYYMMDD_HHMMSS>[_n]``; an earlier run is never overwritten."""
    stamp = now.strftime("%Y%m%d_%H%M%S")
    folder, n = base / stamp, 1
    while folder.exists():
        n += 1
        folder = base / f"{stamp}_{n}"
    folder.mkdir(parents=True)
    return folder


def clean_env(env: dict[str, str]) -> dict[str, str]:
    """The environment for VS Code and npm: no owner go-ahead and nothing from a parent VS Code."""
    return {k: v for k, v in env.items()
            if k.upper() not in DROPPED_ENV and not k.upper().startswith(DROPPED_PREFIXES)}


def user_settings(marker: str, theme: str, reduced: bool) -> dict[str, object]:
    """Settings of the throwaway profile: quiet, offline, and a title this run can recognize."""
    return {
        # The marker is how this run finds its own window and no other.
        "window.title": marker,
        "window.restoreWindows": "none",
        "window.newWindowDimensions": "default",
        "window.zoomLevel": 0,
        "window.autoDetectColorScheme": False,
        "window.autoDetectHighContrast": False,
        "workbench.colorTheme": theme,
        # Without the activity bar the screen gets the full window width, also at 380 px.
        "workbench.activityBar.location": "hidden",
        "workbench.secondarySideBar.defaultVisibility": "hidden",
        "workbench.startupEditor": "none",
        "workbench.tips.enabled": False,
        "workbench.enableExperiments": False,
        "workbench.reduceMotion": "on" if reduced else "off",
        "chat.disableAIFeatures": True,
        "chat.commandCenter.enabled": False,
        # Nothing here may go online on its own.
        "update.mode": "none",
        "update.showReleaseNotes": False,
        "extensions.autoUpdate": False,
        "extensions.autoCheckUpdates": False,
        "telemetry.telemetryLevel": "off",
        "git.enabled": False,
        "security.workspace.trust.enabled": False,
    }


def launch_args(code_cmd: str, work: Path, project: Path) -> list[str]:
    """The command line of the throwaway VS Code: its own profile, no other extensions."""
    return [
        code_cmd, str(project), "--new-window",
        f"--extensionDevelopmentPath={EXTENSION}",
        f"--extensionTestsPath={work / 'driver.js'}",
        f"--user-data-dir={work / 'user-data'}",
        f"--extensions-dir={work / 'extensions'}",
        # No --disable-extensions: the extensions folder is empty anyway, and the flag adds a
        # notice about disabled extensions to the picture.
        "--disable-workspace-trust", "--skip-welcome", "--skip-release-notes",
        "--disable-telemetry", "--disable-updates",
        # One screen pixel per CSS pixel, so 1280 and 380 mean the same on any display scale.
        "--force-device-scale-factor=1",
        # A covered window must keep drawing, or the picture would be stale or black.
        "--disable-features=CalculateNativeWinOcclusion",
        "--disable-backgrounding-occluded-windows", "--disable-renderer-backgrounding",
    ]


def png_bytes(width: int, height: int, bgra: bytes) -> bytes:
    """Encode top-down 32-bit BGRA pixels (what Windows returns) as an RGB PNG, standard library only."""
    rgb = bytearray(width * height * 3)
    # Slice assignment reorders the channels without a Python loop per pixel.
    rgb[0::3], rgb[1::3], rgb[2::3] = bgra[2::4], bgra[1::4], bgra[0::4]
    stride = width * 3
    # Each row starts with filter type 0 (none).
    raw = b"".join(b"\x00" + bytes(rgb[y * stride:(y + 1) * stride]) for y in range(height))

    def chunk(kind: bytes, data: bytes) -> bytes:
        """One PNG chunk with its length and checksum."""
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))

    header = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", header) + chunk(b"IDAT", zlib.compress(raw, 6)) + chunk(b"IEND", b"")


def is_blank(bgra: bytes) -> bool:
    """True when every pixel has the same color: the window was not drawn."""
    return all(len(set(bgra[channel::4])) <= 1 for channel in range(3))


def own_windows(windows: list[tuple[int, str]], marker: str) -> list[int]:
    """The handles whose title holds this run's marker; every other window is left alone."""
    return [handle for handle, title in windows if marker in title]


def score_sheet(template: str, shots: list[str]) -> str:
    """The template followed by this run's screenshot files, grouped by tab."""
    by_tab: dict[str, list[str]] = {}
    for name in shots:
        by_tab.setdefault(name.split("_", 1)[0], []).append(name)
    lines = [template.rstrip(), "", "## Screenshots of this run"]
    for tab, names in by_tab.items():
        lines += ["", f"### {tab}", ""] + [f"- `{name}`" for name in names]
    return "\n".join(lines) + "\n"


# ---- Windows ---------------------------------------------------------------------

class Win32:
    """The few user32 and gdi32 calls this tool needs, with 64-bit safe argument types."""

    def __init__(self) -> None:
        import ctypes  # noqa: PLC0415 - Windows only
        from ctypes import wintypes as w  # noqa: PLC0415 - Windows only

        self.ctypes, self.w = ctypes, w
        self.user = ctypes.WinDLL("user32", use_last_error=True)
        self.gdi = ctypes.WinDLL("gdi32", use_last_error=True)
        self.enum_proc = ctypes.WINFUNCTYPE(w.BOOL, w.HWND, w.LPARAM)
        # Handles are pointer sized; without these types ctypes would cut them to 32 bits.
        signatures = {
            (self.user, "EnumWindows"): (w.BOOL, [self.enum_proc, w.LPARAM]),
            (self.user, "IsWindowVisible"): (w.BOOL, [w.HWND]),
            (self.user, "IsWindow"): (w.BOOL, [w.HWND]),
            (self.user, "GetWindowTextW"): (ctypes.c_int, [w.HWND, w.LPWSTR, ctypes.c_int]),
            (self.user, "GetWindowRect"): (w.BOOL, [w.HWND, ctypes.POINTER(w.RECT)]),
            (self.user, "GetClientRect"): (w.BOOL, [w.HWND, ctypes.POINTER(w.RECT)]),
            (self.user, "ShowWindow"): (w.BOOL, [w.HWND, ctypes.c_int]),
            (self.user, "SetWindowPos"): (w.BOOL, [w.HWND, w.HWND, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, w.UINT]),
            (self.user, "PostMessageW"): (w.BOOL, [w.HWND, w.UINT, w.WPARAM, w.LPARAM]),
            (self.user, "PrintWindow"): (w.BOOL, [w.HWND, w.HDC, w.UINT]),
            (self.user, "GetDC"): (w.HDC, [w.HWND]),
            (self.user, "ReleaseDC"): (ctypes.c_int, [w.HWND, w.HDC]),
            (self.gdi, "CreateCompatibleDC"): (w.HDC, [w.HDC]),
            (self.gdi, "CreateCompatibleBitmap"): (w.HBITMAP, [w.HDC, ctypes.c_int, ctypes.c_int]),
            (self.gdi, "SelectObject"): (w.HGDIOBJ, [w.HDC, w.HGDIOBJ]),
            (self.gdi, "DeleteObject"): (w.BOOL, [w.HGDIOBJ]),
            (self.gdi, "DeleteDC"): (w.BOOL, [w.HDC]),
            (self.gdi, "GetDIBits"): (ctypes.c_int, [w.HDC, w.HBITMAP, w.UINT, w.UINT, ctypes.c_void_p, ctypes.c_void_p, w.UINT]),
        }
        for (library, name), (result, arguments) in signatures.items():
            function = getattr(library, name)
            function.restype, function.argtypes = result, arguments
        # Real pixels, not the scaled ones Windows reports to unaware programs (per monitor v2).
        self.user.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))

    def windows(self) -> list[tuple[int, str]]:
        """Every visible top-level window as (handle, title)."""
        found: list[tuple[int, str]] = []

        def visit(handle, _param) -> bool:
            if self.user.IsWindowVisible(handle):
                title = self.ctypes.create_unicode_buffer(512)
                self.user.GetWindowTextW(handle, title, 512)
                found.append((handle, title.value))
            return True

        self.user.EnumWindows(self.enum_proc(visit), 0)
        return found

    def _sizes(self, handle: int) -> tuple[int, int, int, int]:
        """(client width, client height, outer width, outer height)."""
        client, outer = self.w.RECT(), self.w.RECT()
        self.user.GetClientRect(handle, self.ctypes.byref(client))
        self.user.GetWindowRect(handle, self.ctypes.byref(outer))
        return client.right, client.bottom, outer.right - outer.left, outer.bottom - outer.top

    def resize(self, handle: int, width: int, height: int) -> None:
        """Give the window's content this size without activating it."""
        # SW_SHOWNOACTIVATE: a maximized or minimized window cannot be sized or drawn.
        self.user.ShowWindow(handle, 4)
        client_w, client_h, outer_w, outer_h = self._sizes(handle)
        # SWP_NOZORDER | SWP_NOACTIVATE | SWP_NOSENDCHANGING. The last one skips VS Code's own
        # minimum size (400 px), which would otherwise refuse the 380 px width.
        self.user.SetWindowPos(handle, None, 0, 0, width + outer_w - client_w, height + outer_h - client_h,
                               0x0004 | 0x0010 | 0x0400)

    def capture(self, handle: int) -> tuple[int, int, bytes]:
        """The window's content as (width, height, top-down BGRA), also when it is covered."""
        ctypes, w = self.ctypes, self.w
        width, height, _outer_w, _outer_h = self._sizes(handle)
        if width <= 0 or height <= 0:
            raise ScreensError("the window has no size to capture")
        window_dc = self.user.GetDC(handle)
        memory_dc = self.gdi.CreateCompatibleDC(window_dc)
        bitmap = self.gdi.CreateCompatibleBitmap(window_dc, width, height)
        try:
            previous = self.gdi.SelectObject(memory_dc, bitmap)
            # PW_CLIENTONLY | PW_RENDERFULLCONTENT: the second one includes GPU-drawn content.
            printed = self.user.PrintWindow(handle, memory_dc, 0x1 | 0x2)
            # GetDIBits needs the bitmap deselected.
            self.gdi.SelectObject(memory_dc, previous)
            # BITMAPINFOHEADER: negative height asks for rows from the top.
            info = ctypes.create_string_buffer(struct.pack("<IiiHHIIiiII", 40, width, -height, 1, 32, 0, 0, 0, 0, 0, 0))
            pixels = ctypes.create_string_buffer(width * height * 4)
            rows = self.gdi.GetDIBits(memory_dc, bitmap, 0, height, pixels, info, 0)
            if not printed or rows != height:
                raise ScreensError("Windows could not capture the window")
            return width, height, pixels.raw
        finally:
            self.gdi.DeleteObject(bitmap)
            self.gdi.DeleteDC(memory_dc)
            self.user.ReleaseDC(handle, window_dc)

    def close(self, handle: int) -> None:
        """Ask one window to close (WM_CLOSE); no process is ever killed."""
        self.user.PostMessageW(handle, 0x0010, 0, 0)

    def exists(self, handle: int) -> bool:
        """True while the window is still there."""
        return bool(self.user.IsWindow(handle))


# ---- one VS Code window ------------------------------------------------------------

def wait_for(probe, limit: float, what: str):
    """Poll *probe* until it returns something; fail with *what* after *limit* seconds."""
    deadline = time.monotonic() + limit
    while time.monotonic() < deadline:
        found = probe()
        if found:
            return found
        time.sleep(0.1)
    raise ScreensError(f"timed out waiting for {what}")


def read_json(file: Path) -> dict | None:
    """A JSON file's content, or None while it is missing or not yet readable."""
    try:
        return json.loads(file.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


class Session:
    """One throwaway VS Code window showing one fixture state."""

    def __init__(self, win: Win32, code_cmd: str, fixture: Path, work: Path, theme: str, reduced: bool) -> None:
        self.win = win
        self.marker = f"SaropaScreens-{uuid.uuid4().hex}"
        self.comm = work / "comm"
        self.handle: int | None = None
        self.step = 0
        project = work / SAMPLE_PROJECT
        for folder in (self.comm, project, work / "user-data" / "User", work / "extensions"):
            folder.mkdir(parents=True, exist_ok=True)
        (work / "user-data" / "User" / "settings.json").write_text(
            json.dumps(user_settings(self.marker, theme, reduced)), encoding="utf-8")
        (work / "driver.js").write_text(DRIVER_JS, encoding="utf-8")
        env = clean_env(dict(os.environ))
        env.update({
            "SAROPA_SCREEN_FIXTURE": str(fixture),
            "SAROPA_SHOT_COMM": str(self.comm),
            "SAROPA_SHOT_IDLE_MS": str(DRIVER_IDLE_LIMIT * 1000),
            # The tool's data and cache stay inside the throwaway folder.
            "SAROPA_TRANSLATE_SETTINGS_DIR": str(work / "data"),
            "SAROPA_TRANSLATE_CACHE_DIR": str(work / "cache"),
        })
        # Output goes to a file: a pipe nobody reads would stall VS Code.
        with (work / "code.log").open("wb") as log:
            subprocess.Popen(launch_args(code_cmd, work, project), env=env, stdout=log,
                             stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL)

    def start(self) -> None:
        """Wait for the driver and find this run's window."""
        wait_for(lambda: read_json(self.comm / "ready.json"), START_LIMIT, "VS Code to start")
        found = wait_for(lambda: own_windows(self.win.windows(), self.marker), START_LIMIT, "the new window")
        self.handle = found[0]

    def _send(self, body: dict) -> None:
        """Hand the driver its next command through a rename, so it never reads half a file."""
        self.step += 1
        temp = self.comm / "cmd.tmp"
        temp.write_text(json.dumps({"n": self.step, **body}), encoding="utf-8")
        os.replace(temp, self.comm / "cmd.json")

    def show(self, tab: str, theme: str, size: tuple[int, int]) -> None:
        """Open *tab* in *theme* at *size*."""
        self.win.resize(self.handle, *size)
        self._send({"tab": tab, "theme": theme})

        def acknowledged():
            reply = read_json(self.comm / "ack.json")
            return reply if reply and reply.get("n") == self.step else None

        reply = wait_for(acknowledged, ACK_LIMIT, f"the {tab} screen")
        if not reply.get("ok"):
            raise ScreensError(f"{tab}: {reply.get('error')}")

    def shoot(self, file: Path) -> bool:
        """Capture once the picture stops changing; False when it never did (a looping animation)."""
        time.sleep(SETTLE)
        width, height, pixels = self.win.capture(self.handle)
        stable = False
        for _ in range(STABLE_TRIES):
            time.sleep(0.5)
            latest = self.win.capture(self.handle)
            stable = latest == (width, height, pixels)
            width, height, pixels = latest
            if stable and not is_blank(pixels):
                break
        if is_blank(pixels):
            raise ScreensError(f"{file.name}: the captured window is blank")
        file.write_bytes(png_bytes(width, height, pixels))
        return stable

    def finish(self) -> None:
        """Close this run's window: first by ending the driver, then by WM_CLOSE to that one window."""
        self._send({"quit": True})
        # The window may have appeared after a failed start; look once more by the marker.
        handles = [self.handle] if self.handle else own_windows(self.win.windows(), self.marker)
        for handle in handles:
            try:
                wait_for(lambda: not self.win.exists(handle), CLOSE_LIMIT, "the window to close")
            except ScreensError:
                self.win.close(handle)
                wait_for(lambda: not self.win.exists(handle), CLOSE_LIMIT, f"the window titled {self.marker} to close")


def remove_work(work: Path) -> None:
    """Delete the throwaway folder; VS Code lets go of its files a moment after the window closes."""
    for _ in range(20):
        shutil.rmtree(work, ignore_errors=True)
        if not work.exists():
            return
        time.sleep(0.5)
    print(f"[screens] could not remove the temporary folder {work}", file=sys.stderr)


def open_session(win: Win32, code_cmd: str, fixture, theme: str, reduced: bool) -> tuple[Session, Path]:
    """Start one window and return it with its throwaway folder; a start that times out is tried once more.

    VS Code now and then takes longer than the limit to start on a busy machine, which used to lose
    the whole batch. *fixture* is called with each new folder and returns the fixture folder to show.
    """
    for attempt in (1, 2):
        work = Path(tempfile.mkdtemp(prefix="saropa-screens-"))
        session = None
        try:
            session = Session(win, code_cmd, fixture(work), work, theme, reduced)
            session.start()
            return session, work
        except BaseException as exc:
            # Whatever went wrong (Ctrl+C too), the window and folder of this attempt do not stay.
            try:
                if session:
                    session.finish()
            finally:
                remove_work(work)
            if attempt == 2 or not isinstance(exc, ScreensError):
                raise
            print(f"[screens] {exc}; trying this window once more", flush=True)
    raise AssertionError("unreachable")


# ---- the run -----------------------------------------------------------------------

def parser() -> argparse.ArgumentParser:
    """The command line of ``build.py screens``."""
    p = argparse.ArgumentParser(prog="build.py screens", description="Screenshots of the extension's screens (Windows).")
    p.add_argument("--tabs", help="comma-separated tab ids (default: every tab)")
    p.add_argument("--themes", help=f"comma-separated: {', '.join(THEMES)} (default: all)")
    p.add_argument("--widths", help=f"comma-separated: {', '.join(SIZES)} (default: all)")
    p.add_argument("--fixtures", help="a fixture folder, or a folder of them with one subfolder per state")
    p.add_argument("--states", help="comma-separated state names from --fixtures (default: all)")
    p.add_argument("--reduce-motion", action="store_true", help="turn VS Code's reduce motion setting on")
    p.add_argument("--out", help="folder that gets the dated run folder (default: reports/screens)")
    p.add_argument("--no-compile", action="store_true", help="use the compiled extension as it is")
    return p


def compile_extension() -> None:
    """Compile so the screenshots show the current source; installs nothing."""
    npm = shutil.which("npm")
    if not npm:
        raise ScreensError("npm is required on PATH to compile the extension")
    if subprocess.run([npm, "run", "compile"], cwd=str(EXTENSION), env=clean_env(dict(os.environ)), check=False).returncode:
        raise ScreensError(f"the extension did not compile (npm run compile in {EXTENSION})")


def run(args: argparse.Namespace) -> int:
    """Take every screenshot asked for; one VS Code window per state, one at a time."""
    if os.name != "nt":
        raise ScreensError("screenshots need Windows")
    code_cmd = shutil.which("code.cmd")
    if not code_cmd:
        raise ScreensError("VS Code (code.cmd) is not on PATH")
    tabs = pick(args.tabs, tab_ids(PROTOCOL.read_text(encoding="utf-8")), "tab")
    themes = pick(args.themes, list(THEMES), "theme")
    widths = pick(args.widths, list(SIZES), "width")
    # Names are checked before anything is compiled or opened.
    given = fixture_states(Path(args.fixtures)) if args.fixtures else None
    # --states takes the folder's own spelling too ("engine_missing" is the state "engine-missing").
    asked = ",".join(state_name(part.strip()) for part in args.states.split(",")) if args.states else None
    states = pick(asked, list(given) if given else [DEFAULT_STATE], "state")
    if not args.no_compile:
        compile_extension()
    out = output_folder(Path(args.out).resolve() if args.out else REPO / "reports" / "screens", datetime.now())
    win = Win32()
    total, shots, started = len(states) * len(tabs) * len(themes) * len(widths), [], time.monotonic()
    print(f"[screens] {total} screenshots into {out} (started {datetime.now():%I:%M %p})", flush=True)
    for state in states:
        session, work = None, None
        try:
            session, work = open_session(win, code_cmd, lambda folder: given[state] if given
                                         else default_fixture(folder / "fixture", folder / SAMPLE_PROJECT, datetime.now()),
                                         THEMES[themes[0]], args.reduce_motion)
            for tab in tabs:
                for theme in themes:
                    for width in widths:
                        session.show(tab, THEMES[theme], SIZES[width])
                        name = shot_name(tab, state, theme, width, args.reduce_motion)
                        stable = session.shoot(out / name)
                        shots.append(name)
                        print(f"[screens] {len(shots)} of {total} ({len(shots) * 100 // total}%), "
                              f"{int(time.monotonic() - started)} s elapsed: {name}"
                              f"{'' if stable else ' (still moving when taken)'}", flush=True)
        finally:
            # Also after a failure or Ctrl+C: the window opened here never stays behind.
            try:
                if session:
                    session.finish()
            finally:
                if work:
                    remove_work(work)
                # The sheet lists what was taken, even when a later shot failed.
                if shots:
                    template = SCORE_SHEET.read_text(encoding="utf-8")
                    (out / "score_sheet.md").write_text(score_sheet(template, shots), encoding="utf-8")
    print(f"[screens] done: {len(shots)} screenshots and score_sheet.md in {out}")
    return 0


def main(argv: list[str] | None = None) -> int:
    """Parse, run, and turn a known failure into one line and exit 1."""
    args = parser().parse_args(argv)
    try:
        return run(args)
    except (ScreensError, OSError) as exc:
        print(f"[screens] failed: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
