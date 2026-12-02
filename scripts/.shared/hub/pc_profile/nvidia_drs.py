"""Read the NVIDIA "CUDA - Sysmem Fallback Policy" without administrator rights (D10).

Why this module: with the driver's default policy a model that does not fit in
video memory spills into system RAM and runs several times slower with no
error (plan 5.6). The policy lives in the driver settings database, which
NVAPI (``nvapi64.dll``, installed with the driver) lets a normal user read.

Read-only: a session is created, loaded and destroyed. ``SetSetting``,
``SaveSettings`` and every profile-changing entry point are never looked up.

The setting id and its values are not in NVIDIA's public headers; they come
from the community tool nvidiaProfileInspector (issue 166). Confirmed on one PC
(driver 621.47): "Prefer no fallback" set in NVIDIA App is stored in the base
profile as 1. The other two values are community-documented only. On that driver
the older GetSetting entry point answers "setting not found" for this setting, so
the newer one (as used by nvidiaProfileInspector) is asked first.

"Could not read" and "not set" are different answers. Only the newer entry point
may say "not set" (reported as the driver default). A missing newer entry point
with an older one that finds nothing, a failed call, an unexpected status, a value
that is not a number or a number outside the three known ones is "unread": it
raises no warning, because no step could be known to clear it.

Remaining constraints: both entry points and the setting id are undocumented and
a driver update may change or remove them; the behavior is verified on driver
621.47 only; on a driver without the newer entry point an unset policy is never
reported, only a stored one.
"""
from __future__ import annotations

import ctypes
from typing import Protocol

# Community-documented setting id and values (see the module note).
SYSMEM_SETTING_ID = 0x10ECECC9
DRIVER_DEFAULT = "driver_default"
PREFER_NO_FALLBACK = "prefer_no_sysmem_fallback"
PREFER_FALLBACK = "prefer_sysmem_fallback"
POLICY_NAMES = {0: DRIVER_DEFAULT, 1: PREFER_NO_FALLBACK, 2: PREFER_FALLBACK}

# The processes that allocate model memory; D10 allows setting the policy per
# program, so a program profile can differ from the global one.
OLLAMA_PROGRAMS = ("ollama.exe", "llama-server.exe")

# NVAPI entry points are fetched by number from nvapi_QueryInterface.
_FN_INITIALIZE = 0x0150E828
_FN_UNLOAD = 0xD22BDD7E
_FN_CREATE_SESSION = 0x0694D52E
_FN_DESTROY_SESSION = 0xDAD9CFF8
_FN_LOAD_SETTINGS = 0x375DBD6B
_FN_GET_BASE_PROFILE = 0xDA8466A0
_FN_FIND_APPLICATION = 0xEEE566B2
# The newer entry point takes one more out-argument; the legacy one is for drivers without it.
_FN_GET_SETTING = 0xEA99498D
_FN_GET_SETTING_LEGACY = 0x73BF8338

# NVDRS_SETTING.setting_type of a number; the policy is stored as one.
_DWORD_TYPE = 0
# NVDRS_SETTING.location: stored in the asked profile itself, not inherited from global or base.
_OWN_PROFILE_LOCATION = 0

# Status codes that mean "nothing there", not "the read failed" (the first only from the newer
# GetSetting: the older one also answers it for settings it hides).
_SETTING_NOT_FOUND = -160
_EXECUTABLE_NOT_FOUND = -166

# NvAPI_UnicodeString: 2048 UTF-16 code units.
_UnicodeString = ctypes.c_uint16 * 2048


class _Value(ctypes.Union):
    """Setting value union; the binary member sets its size."""

    _fields_ = [("u32", ctypes.c_uint32), ("raw", ctypes.c_uint8 * 4100)]


class _Setting(ctypes.Structure):
    """NVDRS_SETTING version 1."""

    _fields_ = [("version", ctypes.c_uint32), ("name", _UnicodeString),
                ("setting_id", ctypes.c_uint32), ("setting_type", ctypes.c_uint32),
                ("location", ctypes.c_uint32), ("is_current_predefined", ctypes.c_uint32),
                ("is_predefined_valid", ctypes.c_uint32), ("predefined", _Value),
                ("current", _Value)]


class _Application(ctypes.Structure):
    """NVDRS_APPLICATION version 1 (filled by the driver, not read here)."""

    _fields_ = [("version", ctypes.c_uint32), ("is_predefined", ctypes.c_uint32),
                ("app_name", _UnicodeString), ("friendly_name", _UnicodeString),
                ("launcher", _UnicodeString)]


class DrsSession(Protocol):
    """What the reader needs from the driver; tests supply a fake."""

    def global_value(self) -> int | None:
        """Stored global value of the policy; None when nothing is stored."""

    def program_value(self, program: str) -> tuple[int, bool] | None:
        """(value *program* gets, True when its own profile stores it); None without a profile or value."""

    # Both reads raise OSError when the value cannot be read: None always means "not set".

    def close(self) -> None:
        """Release the driver session."""


class NvapiSession:
    """A read-only driver settings session through ``nvapi64.dll`` (Windows)."""

    def __init__(self):
        """Load NVAPI and the settings; raises OSError when that is not possible."""
        # A PC without an NVIDIA driver has no such DLL: OSError reaches the caller.
        self._query = ctypes.CDLL("nvapi64.dll").nvapi_QueryInterface
        self._query.restype = ctypes.c_void_p
        self._query.argtypes = [ctypes.c_uint32]
        self._handle = ctypes.c_void_p()
        self._base = ctypes.c_void_p()
        self._check("Initialize", self._call(_FN_INITIALIZE, ())())
        try:
            pointer = ctypes.POINTER(ctypes.c_void_p)
            self._check("CreateSession",
                        self._call(_FN_CREATE_SESSION, (pointer,))(ctypes.byref(self._handle)))
            self._check("LoadSettings",
                        self._call(_FN_LOAD_SETTINGS, (ctypes.c_void_p,))(self._handle))
            # The base profile holds what NVIDIA's settings tools show as Global Settings.
            self._check("GetBaseProfile",
                        self._call(_FN_GET_BASE_PROFILE, (ctypes.c_void_p, pointer))(
                            self._handle, ctypes.byref(self._base)))
        except OSError:
            # A half-opened session must not stay loaded in the process.
            self.close()
            raise

    def _call(self, number: int, argtypes: tuple):
        """The NVAPI function with id *number*, typed with *argtypes*."""
        address = self._query(number)
        # An old driver may lack an entry point.
        if not address:
            raise OSError(f"NVAPI function {number:#010x} not available")
        return ctypes.CFUNCTYPE(ctypes.c_int, *argtypes)(address)

    @staticmethod
    def _check(step: str, status: int) -> None:
        """Turn a non-zero NVAPI status into OSError naming the step."""
        if status != 0:
            raise OSError(f"NVAPI {step} failed with status {status}")

    def _value(self, profile: ctypes.c_void_p) -> int | None:
        """The policy value seen by *profile*; None when it is not set; OSError when it cannot be read."""
        setting = self._setting(profile)
        return None if setting is None else setting.current.u32

    def _setting(self, profile: ctypes.c_void_p) -> _Setting | None:
        """The policy setting seen by *profile*, read as :meth:`_value` describes."""
        # An old driver lacks the newer entry point (the query returns nothing).
        if not self._query(_FN_GET_SETTING):
            status, setting = self._get_setting(_FN_GET_SETTING_LEGACY, profile)
            # The older entry point hides this setting on some drivers, so its "not found" proves nothing.
            if status == _SETTING_NOT_FOUND:
                raise OSError("NVAPI GetSetting: the newer entry point is missing and the older one "
                              "cannot tell an unset value from a hidden one")
        else:
            status, setting = self._get_setting(_FN_GET_SETTING, profile)
            # Only this entry point is trusted to say that nothing is stored.
            if status == _SETTING_NOT_FOUND:
                return None
            if status != 0 and self._query(_FN_GET_SETTING_LEGACY):
                old_status, old = self._get_setting(_FN_GET_SETTING_LEGACY, profile)
                # Only a value the older one really found counts; otherwise the newer failure stands.
                if old_status == 0:
                    status, setting = old_status, old
        self._check("GetSetting", status)
        # Anything but a number is not the policy as this module knows it.
        if setting.setting_type != _DWORD_TYPE:
            raise OSError(f"NVAPI GetSetting returned setting type {setting.setting_type}, not a number")
        return setting

    def _get_setting(self, number: int, profile: ctypes.c_void_p) -> tuple[int, _Setting]:
        """Ask entry point *number* for the policy of *profile*: (NVAPI status, filled structure).

        Bug fixed: only the older entry point was called. It does not return this setting on
        current drivers, so a value set in NVIDIA App read as "driver default" and the warning
        could never be cleared.
        """
        setting = _Setting()
        # NVAPI structure versions carry the size and the version number.
        setting.version = ctypes.sizeof(_Setting) | (1 << 16)
        types = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_uint32, ctypes.POINTER(_Setting)]
        args = [self._handle, profile, SYSMEM_SETTING_ID, ctypes.byref(setting)]
        # The newer entry point takes one more out-argument.
        if number == _FN_GET_SETTING:
            types.append(ctypes.POINTER(ctypes.c_uint32))
            args.append(ctypes.byref(ctypes.c_uint32(0)))
        return self._call(number, tuple(types))(*args), setting

    def global_value(self) -> int | None:
        """Stored global value of the policy."""
        return self._value(self._base)

    def program_value(self, program: str) -> tuple[int, bool] | None:
        """(value in the profile the driver applies to *program*, whether that profile stores it)."""
        name = _UnicodeString(*[ord(c) for c in program])
        profile = ctypes.c_void_p()
        application = _Application()
        application.version = ctypes.sizeof(_Application) | (1 << 16)
        status = self._call(_FN_FIND_APPLICATION, (
            ctypes.c_void_p, ctypes.POINTER(_UnicodeString), ctypes.POINTER(ctypes.c_void_p),
            ctypes.POINTER(_Application)))(
            self._handle, ctypes.byref(name), ctypes.byref(profile), ctypes.byref(application))
        # No profile for the program: it follows the global value.
        if status == _EXECUTABLE_NOT_FOUND:
            return None
        self._check("FindApplicationByName", status)
        setting = self._setting(profile)
        if setting is None:
            return None
        return setting.current.u32, setting.location == _OWN_PROFILE_LOCATION

    def close(self) -> None:
        """Destroy the session (nothing is saved) and unload NVAPI."""
        if self._handle:
            self._call(_FN_DESTROY_SESSION, (ctypes.c_void_p,))(self._handle)
            self._handle = ctypes.c_void_p()
        self._call(_FN_UNLOAD, ())()


def policy_name(value: int | None) -> str:
    """Name for a stored value; an unlisted number is kept visible."""
    # Nothing stored means the driver decides.
    if value is None:
        return DRIVER_DEFAULT
    return POLICY_NAMES.get(value, f"unknown_{value}")


def read_sysmem_fallback(open_session=NvapiSession) -> dict:
    """C14 ``gpu`` fields for the policy.

    Returns ``sysmem_fallback`` (global policy name or None),
    ``sysmem_fallback_programs`` (program to the policy it gets, listed for
    every program whose profile stores its own value, and for one that
    otherwise gets a value other than the global one),
    ``sysmem_fallback_unread`` (program whose own value could not be read, to
    the reason; only when there is one) and, when the global value could not be read,
    ``sysmem_fallback_error``.
    """
    try:
        session = open_session()
        try:
            overall = policy_name(session.global_value())
            programs = {}
            unread = {}
            for program in OLLAMA_PROGRAMS:
                try:
                    found = session.program_value(program)
                except Exception as exc:  # noqa: BLE001  one program's failure keeps the global answer
                    # The reason is kept: "unread" alone cannot be diagnosed.
                    unread[program] = f"{type(exc).__name__}: {exc}"
                    continue
                # No profile or no value: the program follows the global value.
                if found is None:
                    continue
                value, own = found
                # Bug fixed: an own value equal to the global one was dropped, so changing only
                # Global Settings left it behind and the first steps did not name the program.
                if own or policy_name(value) != overall:
                    programs[program] = policy_name(value)
        finally:
            session.close()
    except Exception as exc:  # noqa: BLE001  unknown policy must not cost the GPU list
        return {"sysmem_fallback": None, "sysmem_fallback_programs": {},
                "sysmem_fallback_error": f"{type(exc).__name__}: {exc}"}
    result = {"sysmem_fallback": overall, "sysmem_fallback_programs": programs}
    # The key appears only when something was unreadable, so a clean read stays as it was.
    if unread:
        result["sysmem_fallback_unread"] = unread
    return result
