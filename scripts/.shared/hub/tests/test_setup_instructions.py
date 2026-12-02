"""Tests for administrator-only setup items (WS22 task 4): instructions, never acts.

Why: R30 says anything needing administrator rights is shown with the
exact command or click path and never run. Each admin item (Machine-scope
``OLLAMA_MODELS``, D10 Sysmem Fallback, network exposure) must be
``instructions`` with ``needs_admin``, carry the exact command, and be
refused by ``apply`` even with a click and every writer available.
"""
from __future__ import annotations

import sys
from pathlib import Path

# Cache isolation first (repo rule), then the hub test environment (WS01).
_TESTS = Path(__file__).resolve().parent
sys.path.insert(0, str(_TESTS.parents[1] / "i18n" / "tests"))
import _isolation  # noqa: E402,F401
sys.path.insert(0, str(_TESTS))
import _hub_env  # noqa: E402,F401  (after _isolation)

import io  # noqa: E402
import json  # noqa: E402
import re  # noqa: E402
import tempfile  # noqa: E402
import unittest  # noqa: E402

from commands.cmd_pc_profile import human_summary  # noqa: E402
from hub.cli.setup import _print_item, main as setup_main  # noqa: E402
from hub.l10n import Localizer  # noqa: E402
from hub.pc_profile.gaps import find_gaps  # noqa: E402
from hub.setup import INSTRUCTIONS, SetupContext, apply, check_all, find_item, read_log  # noqa: E402

FIX = _hub_env.fixture_dir("setup")
ADMIN_ITEMS = ("env.ollama_models", "ollama.network_exposed")
# Every item the hub only explains: the admin ones plus the NVIDIA driver setting, which is
# not marked needs_admin but must be refused by apply all the same.
INSTRUCTION_ITEMS = ADMIN_ITEMS + ("gpu.sysmem_fallback",)
MACHINE_KEY = r"HKLM\SYSTEM\CurrentControlSet\Control\Session Manager\Environment"


def load(name: str) -> dict:
    """A fixture profile by stem."""
    return json.loads((FIX / f"{name}.json").read_text(encoding="utf-8"))


class Recorder:
    """Stands in for every writer and the download client; records any call."""

    def __init__(self):
        """No calls yet."""
        self.calls: list[tuple] = []

    def set_user(self, name, value):
        """Record a variable write."""
        self.calls.append(("env", name, value))

    def pull(self, tag):
        """Record a download."""
        self.calls.append(("pull", tag))

    def write(self, key, value):
        """Record a settings write."""
        self.calls.append(("setting", key, value))


class AdminTests(unittest.TestCase):
    """Each admin item: instructions with the exact command; apply refuses; no writer runs."""

    def setUp(self):
        """Temp root, a recorder for every writer, the admin fixture."""
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        for name in ("settings", "logs", "backups", "cache"):
            (self.root / name).mkdir()
        self.rec = Recorder()
        self.log = self.root / "logs" / "setup_fixes.jsonl"
        self.settings = {"paths": {"root": str(self.root)}, "model": {"tag": "fake-model:7b"}}

    def tearDown(self):
        """Remove the temp root."""
        self._tmp.cleanup()

    def ctx(self) -> SetupContext:
        """Every capability present, so only the admin rule can stop a fix."""
        return SetupContext(localizer=Localizer(locale="en", read_os=False),
                            env_writer=self.rec, pull_client=self.rec,
                            settings_writer=self.rec.write, log_path=self.log)

    def items(self, profile=None):
        """Items of the admin fixture (or *profile*)."""
        return check_all(profile or load("profile_admin"), self.settings, self.ctx())

    def test_each_admin_item_is_instructions(self):
        """State, flag and non-empty instructions; no preview."""
        items = self.items()
        for item_id in ADMIN_ITEMS:
            self.assertTrue(find_item(items, item_id).needs_admin, item_id)
        for item_id in INSTRUCTION_ITEMS:
            item = find_item(items, item_id)
            self.assertEqual(item.state, INSTRUCTIONS, item_id)
            self.assertTrue(item.instructions, item_id)
            self.assertEqual(item.preview, [], item_id)
            self.assertIsNone(item.fix_kind, item_id)

    def test_apply_refuses_and_nothing_runs(self):
        """A click on an instructions-only item changes nothing and logs nothing."""
        for item_id in INSTRUCTION_ITEMS:
            for who in ("click", "cli"):
                result = apply(item_id, who, profile=load("profile_admin"),
                               settings=self.settings, context=self.ctx())
                self.assertFalse(result.applied, item_id)
                self.assertEqual(result.reason, "setup.fix.not_fixable")
        self.assertEqual(self.rec.calls, [])
        self.assertEqual(read_log(self.log), [])

    def test_machine_ollama_models_commands(self):
        """Machine-scope OLLAMA_MODELS: elevated prompt, setx /M to the active store, restart."""
        lines = find_item(self.items(), "env.ollama_models").instructions
        self.assertIn("as administrator", lines[0])
        self.assertEqual(lines[1], 'Run: setx OLLAMA_MODELS "S:\\store" /M')
        self.assertIn(f'reg delete "{MACHINE_KEY}" /v OLLAMA_MODELS /f', lines[2])
        self.assertIn("tray icon", lines[-1])

    def test_sysmem_fallback_click_path(self):
        """D10: NVIDIA App steps lead, the Control Panel path follows, then the Ollama restart."""
        item = find_item(self.items(), "gpu.sysmem_fallback")
        lines = item.instructions
        self.assertIn("With NVIDIA App", lines[0])
        self.assertIn("Graphics > Global Settings > Driver Settings", lines[0])
        self.assertIn('CUDA Memory Fallback to "Prefer no fallback"', lines[1])
        self.assertIn("Without NVIDIA App", lines[2])
        self.assertIn("CUDA - Sysmem Fallback Policy: Prefer No Sysmem Fallback", lines[2])
        self.assertIn("tray icon", lines[3])
        # The last step says what to do when the warning survives the steps (rule 7.11).
        self.assertIn("still here after Re-check", lines[-1])
        self.assertIn("NVIDIA Control Panel", lines[-1])
        self.assertIn("press Re-check again", lines[-1])
        # No program has its own value in this profile, so no program step.
        self.assertNotIn("Program Settings", "\n".join(lines))
        # Instructions only, and no card-wide administrator claim (unverified for NVIDIA App).
        self.assertEqual(item.state, INSTRUCTIONS)
        self.assertFalse(item.needs_admin)

    def test_sysmem_fallback_names_overriding_programs(self):
        """A per-program value wins over Global Settings: a step and the gap's advice name the program."""
        profile = load("profile_ok")
        profile["gpu"]["sysmem_fallback_programs"] = {"llama-server.exe": "prefer_sysmem_fallback"}
        lines = find_item(self.items(profile), "gpu.sysmem_fallback").instructions
        step = next(line for line in lines if "Program Settings" in line)
        self.assertIn("choose llama-server.exe", step)
        self.assertNotIn("ollama.exe", step)
        fix = next(g["fix"] for g in find_gaps(profile, [], self.ctx().t) if g["gap_id"] == "gpu.sysmem_fallback")
        self.assertIn("llama-server.exe", fix)
        self.assertIn("Program Settings", fix)

    def test_sysmem_fallback_preferred_override_needs_no_program_step(self):
        """A program already set to "no fallback" is not named when only the global value is wrong."""
        profile = load("profile_admin")
        profile["gpu"]["sysmem_fallback_programs"] = {"ollama.exe": "prefer_no_sysmem_fallback"}
        lines = find_item(self.items(profile), "gpu.sysmem_fallback").instructions
        self.assertNotIn("Program Settings", "\n".join(lines))

    def test_sysmem_card_shows_what_was_read(self):
        """The warning lists the global value and each program's own value, in plain words, once."""
        profile = load("profile_admin")
        profile["gpu"]["sysmem_fallback_programs"] = {"llama-server.exe": "driver_default"}
        profile["gpu"]["sysmem_fallback_unread"] = {"ollama.exe": "OSError: boom"}
        item = find_item(self.items(profile), "gpu.sysmem_fallback")
        self.assertEqual(item.as_dict()["facts"], [
            "Read from the driver, Global Settings: Prefer system memory fallback.",
            "llama-server.exe has its own value, which overrides Global Settings: not set, so the driver decides.",
            "ollama.exe: its own value could not be read."])
        # The override is stated by the fact line only, not repeated by the step.
        self.assertNotIn("overrides", "\n".join(item.instructions))
        self.assertNotIn("neutral", item.as_dict())

    def test_sysmem_command_line_output(self):
        """The command line prints what was read, and never calls an unchecked item ok."""
        profile = load("profile_ok")
        profile["gpu"]["sysmem_fallback"] = "unknown_7"
        out = io.StringIO()
        _print_item(find_item(self.items(profile), "gpu.sysmem_fallback"), self.ctx(), out)
        self.assertTrue(out.getvalue().startswith("[Not checked] gpu.sysmem_fallback:"), out.getvalue())
        self.assertIn("a value this version does not know (7)", out.getvalue())

    def test_sysmem_unread_is_neutral(self):
        """A failed read, an unknown number or an unread program never makes a warning."""
        both = {"ollama.exe": "OSError: a", "llama-server.exe": "OSError: b"}
        cases = [({"sysmem_fallback": None, "sysmem_fallback_error": "OSError: x"}, 0),
                 ({"sysmem_fallback": "unknown_7"}, 1),
                 ({"sysmem_fallback": "prefer_no_sysmem_fallback", "sysmem_fallback_unread": both}, 3),
                 # One program confirmed as "no fallback": the unread other one does not warn.
                 ({"sysmem_fallback": "driver_default",
                   "sysmem_fallback_programs": {"llama-server.exe": "prefer_no_sysmem_fallback"},
                   "sysmem_fallback_unread": {"ollama.exe": "OSError: a"}}, 3)]
        for fields, facts in cases:
            profile = load("profile_ok")
            del profile["gpu"]["sysmem_fallback"]
            profile["gpu"].update(fields)
            item = find_item(self.items(profile), "gpu.sysmem_fallback")
            self.assertEqual((item.state, item.neutral, item.detail), ("ok", True, "setup.gpu.sysmem_unread"), fields)
            self.assertEqual(len(item.facts), facts, fields)
            self.assertEqual(item.instructions, [])
            self.assertNotIn("gpu.sysmem_fallback", [g["gap_id"] for g in find_gaps(profile, [], self.ctx().t)])

    def test_sysmem_spilling_global_warns_when_no_program_is_confirmed(self):
        """A spilling global value with every program lookup failed warns, with steps."""
        for value in ("driver_default", "prefer_sysmem_fallback"):
            profile = load("profile_ok")
            profile["gpu"].update(sysmem_fallback=value, sysmem_fallback_unread={
                "ollama.exe": "OSError: a", "llama-server.exe": "OSError: b"})
            item = find_item(self.items(profile), "gpu.sysmem_fallback")
            self.assertEqual((item.state, item.neutral), (INSTRUCTIONS, False), value)
            self.assertTrue(item.instructions)
            self.assertEqual(len(item.facts), 3)

    def test_sysmem_summary_and_profile_text(self):
        """The summary counts an unchecked item as not checked; the profile text gives each reason."""
        profile = load("profile_ok")
        out = io.StringIO()
        with tempfile.TemporaryDirectory() as folder:
            counts = []
            for value in ("prefer_no_sysmem_fallback", "unknown_7"):
                profile["gpu"]["sysmem_fallback"] = value
                path = Path(folder) / "profile.json"
                path.write_text(json.dumps(profile), encoding="utf-8")
                settings = Path(folder) / "settings.json"
                settings.write_text(json.dumps({"paths": {"root": folder}}), encoding="utf-8")
                out = io.StringIO()
                setup_main(["check", "--profile", str(path), "--settings", str(settings)], stdout=out,
                           context=self.ctx())
                summary = out.getvalue().strip().splitlines()[-1]
                counts.append([int(n) for n in re.findall(r"\d+", summary)])
        clean, unchecked = counts
        # One more item (the note), counted under "not checked" only.
        self.assertEqual(unchecked, [clean[0], clean[1], clean[2], clean[3] + 1], counts)
        profile["gpu"].update(sysmem_fallback="driver_default",
                              sysmem_fallback_unread={"ollama.exe": "OSError: status -3"})
        profile.setdefault("disk", {"volumes": []})
        self.assertIn("ollama.exe=unread (OSError: status -3)", human_summary(profile))

    def test_sysmem_absent_without_a_read(self):
        """No NVIDIA read at all, or a good value: no item."""
        for value in (None, "prefer_no_sysmem_fallback"):
            profile = load("profile_ok")
            profile["gpu"]["sysmem_fallback"] = value
            self.assertIsNone(find_item(self.items(profile), "gpu.sysmem_fallback"), value)

    def test_network_exposure_machine_host(self):
        """Exposure via the app switch and a Machine OLLAMA_HOST: both steps, admin for the second."""
        item = find_item(self.items(), "ollama.network_exposed")
        text = "\n".join(item.instructions)
        self.assertIn('turn off "Expose Ollama to the network"', text)
        self.assertIn(f'reg delete "{MACHINE_KEY}" /v OLLAMA_HOST /f', text)
        self.assertIn("127.0.0.1:11434", text)

    def test_network_exposure_user_host_not_admin(self):
        """A user-scope OLLAMA_HOST needs no elevation; still instructions only."""
        profile = load("profile_ok")
        profile["environment"]["user"]["OLLAMA_HOST"] = "0.0.0.0"
        profile["ollama_settings"]["server"]["OLLAMA_HOST"] = "0.0.0.0"
        item = find_item(self.items(profile), "ollama.network_exposed")
        self.assertEqual(item.state, INSTRUCTIONS)
        self.assertFalse(item.needs_admin)
        self.assertIn(r'reg delete "HKCU\Environment" /v OLLAMA_HOST /f',
                      "\n".join(item.instructions))

    def test_macos_texts(self):
        """macOS gets launchctl and menu bar texts, never Windows commands."""
        profile = load("profile_admin")
        profile["platform_name"] = "macos"
        items = self.items(profile)
        text = "\n".join(line for i in items for line in i.instructions)
        self.assertIn("launchctl", text)
        self.assertIn("menu bar", text)
        self.assertNotIn("setx", text)
        self.assertNotIn("reg delete", text)


class CopyMarkerTests(unittest.TestCase):
    """Only literal text (a command, a path, a variable name) is marked copyable; prose steps are not."""

    def items(self, profile):
        """Setup items of *profile* in an English context."""
        ctx = SetupContext(localizer=Localizer(locale="en", read_os=False))
        return check_all(profile, {"paths": {"root": tempfile.gettempdir()}}, ctx)

    def test_sysmem_steps_are_all_prose(self):
        """The NVIDIA steps (both click paths and the restart) have nothing to paste."""
        item = find_item(self.items(load("profile_admin")), "gpu.sysmem_fallback")
        self.assertTrue(item.instructions)
        for step in item.instructions:
            self.assertIsNone(step.copy_text, step)

    def test_network_commands_copy_only_the_command(self):
        """The reg command is copyable without its lead-in; click paths and the restart are prose."""
        item = find_item(self.items(load("profile_admin")), "ollama.network_exposed")
        copyable = [s.copy_text for s in item.instructions if s.copy_text]
        self.assertEqual(copyable, [f'reg delete "{MACHINE_KEY}" /v OLLAMA_HOST /f'])
        self.assertGreater(len(item.instructions), len(copyable))

    def test_wire_form_carries_the_marker(self):
        """as_dict sends steps with a copy field; the plain instructions stay strings."""
        item = find_item(self.items(load("profile_admin")), "ollama.network_exposed")
        data = item.as_dict()
        self.assertEqual([d["text"] for d in data["steps"]], data["instructions"])
        self.assertTrue(any(d["copy"] for d in data["steps"]))
        self.assertTrue(any(d["copy"] is None for d in data["steps"]))

    def test_context_length_names_the_variable_to_copy(self):
        """The 4096 warning: the click path is prose, the variable name is the one copyable step."""
        profile = load("profile_admin")
        profile["ollama_settings"]["app"]["context_length"] = 32768
        item = find_item(self.items(profile), "ollama.context_length")
        self.assertEqual(item.state, INSTRUCTIONS)
        copyable = [s.copy_text for s in item.instructions if s.copy_text]
        self.assertEqual(copyable, ["OLLAMA_CONTEXT_LENGTH"])

    def test_model_folder_warnings_are_one_item(self):
        """Several stores plus an app/active mismatch give one item, with the folder as the copyable step."""
        profile = load("profile_ok")
        profile["ollama_settings"]["app"]["models"] = r"F:\Ollama"
        items = self.items(profile)
        ids = [i.item_id for i in items]
        self.assertNotIn("store.multiple", ids)
        self.assertNotIn("ollama.app_store_mismatch", ids)
        item = find_item(items, "ollama.store_conflict")
        self.assertIsNotNone(item)
        copyable = [s.copy_text for s in item.instructions if s.copy_text]
        self.assertEqual(len(copyable), 1)
        # The advice step itself is prose: nothing in it is meant to be pasted.
        self.assertIsNone(item.instructions[0].copy_text)


if __name__ == "__main__":
    unittest.main()
