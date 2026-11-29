"""Protectors: the one place a key's bytes are turned into a stored blob and back (contract C13).

The store (``store.py``) never encrypts anything itself; it hands plain
bytes to a ``Protector`` and writes whatever comes back. Two protectors
exist:

* ``DpapiProtector``: Windows DPAPI, current-user scope (proposal P1),
  called through ``ctypes`` so no dependency and no hand-written
  cryptography. Only the same Windows user on the same PC can unprotect
  a blob. Written in the cloud, verified on the owner's PC (LOCAL-VERIFY).
* ``FakeProtector``: tests only. Reversible and deliberately not
  encryption; it exists so tests can check the store's file format and
  that plain key bytes never reach the file, on any platform.
"""
from __future__ import annotations

import sys
from typing import Protocol, runtime_checkable


class ProtectorError(Exception):
    """A protect or unprotect call failed; the message never holds key bytes."""


class ProtectorUnavailable(ProtectorError):
    """The protector cannot run here (DPAPI off Windows)."""


@runtime_checkable
class Protector(Protocol):
    """Turns plain bytes into an opaque blob and back.

    ``name`` is written into the store file, so a file protected by one
    protector is never handed to another (a fake-protected test file is
    refused by DPAPI instead of producing garbage).
    """

    name: str

    def protect(self, plain: bytes) -> bytes:
        """Return an opaque blob for *plain*."""
        ...

    def unprotect(self, blob: bytes) -> bytes:
        """Return the plain bytes of a blob made by ``protect``; raise ``ProtectorError`` if it cannot."""
        ...


class FakeProtector:
    """Tests only: reversible, clearly not encryption.

    The blob is a marker followed by the plain bytes reversed and XORed
    with a constant. That is enough to prove the store never writes the
    plain bytes, and the marker makes the blob obviously fake to anyone
    reading a file. Never use it for a real key.
    """

    name = "fake"
    # Marker at the start of every fake blob; unprotect refuses blobs without it.
    MARKER = b"FAKE-NOT-ENCRYPTED:"
    # Any non-zero constant changes every byte, so no plain substring survives.
    _MASK = 0xA5

    def protect(self, plain: bytes) -> bytes:
        """Reverse and mask *plain*, behind the fake marker."""
        return self.MARKER + bytes(b ^ self._MASK for b in reversed(plain))

    def unprotect(self, blob: bytes) -> bytes:
        """Undo ``protect``; a blob without the marker was not made here."""
        # A blob from another protector (or a damaged file) must fail, not decode to junk.
        if not blob.startswith(self.MARKER):
            raise ProtectorError("blob was not made by the fake protector")
        body = blob[len(self.MARKER):]
        return bytes(b ^ self._MASK for b in reversed(body))


# DPAPI flag: never show a Windows prompt (the daemon has no desktop to show it on).
CRYPTPROTECT_UI_FORBIDDEN = 0x01
# Extra entropy mixed into every blob, so another program running as the same
# user cannot unprotect these blobs by calling DPAPI without knowing it. It is
# not a secret (it is in a public repository); it only separates this app's
# blobs from blobs other programs make.
DPAPI_ENTROPY = b"saropa-translate keystore v1"


class DpapiProtector:
    """Windows DPAPI, current-user scope, via ctypes (proposal P1). LOCAL-VERIFY.

    *crypt32* and *kernel32* default to the real Windows libraries; tests
    pass fakes to check the call wiring on any platform. Constructing it
    off Windows without fakes raises ``ProtectorUnavailable``, so importing
    this module never fails on Linux.
    """

    name = "dpapi"

    def __init__(self, crypt32=None, kernel32=None):
        """Bind the DPAPI entry points; refuse off Windows unless fakes are given."""
        import ctypes
        from ctypes import wintypes  # wintypes imports on every platform (3.x), it only names types

        self._ctypes = ctypes
        # Real libraries only exist on Windows; a fake pair lets tests run anywhere.
        if crypt32 is None or kernel32 is None:
            if sys.platform != "win32":
                raise ProtectorUnavailable("DPAPI is available on Windows only")
            crypt32 = ctypes.WinDLL("crypt32", use_last_error=True)
            kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)

        class DataBlob(ctypes.Structure):
            """DATA_BLOB: a byte count and a pointer, the DPAPI in and out type."""

            _fields_ = [("cbData", wintypes.DWORD), ("pbData", ctypes.POINTER(ctypes.c_char))]

        self._Blob = DataBlob
        self._protect = crypt32.CryptProtectData
        self._unprotect = crypt32.CryptUnprotectData
        self._free = kernel32.LocalFree
        # argtypes only on real functions: a fake is a plain Python callable.
        if hasattr(self._protect, "argtypes"):
            ptr = ctypes.POINTER(DataBlob)
            self._protect.argtypes = [ptr, wintypes.LPCWSTR, ptr, ctypes.c_void_p, ctypes.c_void_p,
                                      wintypes.DWORD, ptr]
            self._protect.restype = wintypes.BOOL
            self._unprotect.argtypes = [ptr, ctypes.c_void_p, ptr, ctypes.c_void_p, ctypes.c_void_p,
                                        wintypes.DWORD, ptr]
            self._unprotect.restype = wintypes.BOOL
            self._free.argtypes = [ctypes.c_void_p]
            self._free.restype = ctypes.c_void_p

    def _blob(self, data: bytes):
        """Build a DATA_BLOB over a private copy of *data*; return (blob, buffer)."""
        ctypes = self._ctypes
        buf = ctypes.create_string_buffer(data, len(data))
        blob = self._Blob(len(data), ctypes.cast(buf, ctypes.POINTER(ctypes.c_char)))
        return blob, buf

    def _call(self, func, data: bytes, describe: bool) -> bytes:
        """Run CryptProtectData or CryptUnprotectData on *data*; free and wipe what it used."""
        ctypes = self._ctypes
        data_in, buf_in = self._blob(data)
        # buf_in and buf_ent back the blobs' pointers; these locals keep them alive through the call.
        entropy, buf_ent = self._blob(DPAPI_ENTROPY)
        data_out = self._Blob()
        # The description argument exists only on CryptProtectData; unprotect takes an out pointer we skip.
        descr = "saropa-translate" if describe else None
        try:
            ok = func(ctypes.byref(data_in), descr, ctypes.byref(entropy), None, None,
                      CRYPTPROTECT_UI_FORBIDDEN, ctypes.byref(data_out))
            # A zero return is a DPAPI failure (wrong user, damaged blob, other PC).
            # The message names the step only; it never holds the blob or key bytes.
            if not ok:
                raise ProtectorError("DPAPI call failed (another Windows user or PC, or a damaged file)")
            return ctypes.string_at(data_out.pbData, data_out.cbData)
        finally:
            # Wipe our copy of the input (it may be the plain key) before it is garbage.
            ctypes.memset(buf_in, 0, len(data))
            # DPAPI allocates the output with LocalAlloc; only free a pointer it set.
            if data_out.pbData:
                ctypes.memset(data_out.pbData, 0, data_out.cbData)
                self._free(ctypes.cast(data_out.pbData, ctypes.c_void_p))

    def protect(self, plain: bytes) -> bytes:
        """DPAPI-protect *plain* for the current Windows user."""
        return self._call(self._protect, plain, describe=True)

    def unprotect(self, blob: bytes) -> bytes:
        """DPAPI-unprotect *blob*; fails for another user, another PC or a damaged blob."""
        return self._call(self._unprotect, blob, describe=False)


def default_protector() -> Protector:
    """The protector for real keys on this machine: DPAPI on Windows, else unavailable.

    Other platforms have no standard-library cipher (open item 1), so they
    get no store instead of a weak one.
    """
    return DpapiProtector()
