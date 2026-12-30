"""Encryption of local files for the current Windows user (DPAPI), without a key to manage.

It protects the files from other accounts and from being read on another machine, not from programs
running as the same user.
"""

from __future__ import annotations

import ctypes
import sys
from ctypes import wintypes


class _Blob(ctypes.Structure):
    _fields_ = [("size", wintypes.DWORD), ("data", ctypes.POINTER(ctypes.c_char))]


def available() -> bool:
    return sys.platform == "win32"


def _call(function_name: str, payload: bytes) -> bytes:
    if not available():
        raise OSError("DPAPI is only available on Windows")
    crypt32 = ctypes.WinDLL("crypt32", use_last_error=True)
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.LocalFree.argtypes = [ctypes.c_void_p]
    buffer = ctypes.create_string_buffer(payload, len(payload))
    source = _Blob(len(payload), ctypes.cast(buffer, ctypes.POINTER(ctypes.c_char)))
    result = _Blob()
    # CRYPTPROTECT_UI_FORBIDDEN = 1: never prompt.
    if not getattr(crypt32, function_name)(
        ctypes.byref(source), None, None, None, None, 1, ctypes.byref(result)
    ):
        raise OSError(ctypes.get_last_error(), f"{function_name} failed")
    try:
        return ctypes.string_at(result.data, result.size)
    finally:
        kernel32.LocalFree(result.data)


def protect(payload: bytes) -> bytes:
    return _call("CryptProtectData", payload)


def unprotect(payload: bytes) -> bytes:
    return _call("CryptUnprotectData", payload)
