"""Reversible native checkbox observation bound to a single owned process."""

import ctypes
import os
import sys
from ctypes import wintypes as w

from testos_contracts.ui_state import ToggleObservation

from .base import DriverError


def exercise_owned_checkbox(pid: int, parent: int, control_id: int) -> ToggleObservation:
    """Check only a direct child of the exact window the harness identified."""
    if (
        sys.platform != "win32"
        or type(pid) is not int
        or pid != os.getpid()
        or type(parent) is not int
        or parent <= 0
        or type(control_id) is not int
        or not 1 <= control_id < 65536
    ):
        raise DriverError("Explicit native checkbox identity required")
    user = ctypes.WinDLL("user32", use_last_error=True)
    user.GetDlgItem.argtypes = [w.HWND, ctypes.c_int]
    user.GetDlgItem.restype = w.HWND
    user.GetParent.argtypes = [w.HWND]
    user.GetParent.restype = w.HWND
    user.GetWindowThreadProcessId.argtypes = [w.HWND, ctypes.POINTER(w.DWORD)]
    user.GetClassNameW.argtypes = [w.HWND, w.LPWSTR, ctypes.c_int]
    user.GetWindowLongW.argtypes = [w.HWND, ctypes.c_int]
    user.IsWindowEnabled.argtypes = [w.HWND]
    user.SendMessageTimeoutW.argtypes = [
        w.HWND,
        w.UINT,
        w.WPARAM,
        w.LPARAM,
        w.UINT,
        w.UINT,
        ctypes.POINTER(ctypes.c_size_t),
    ]
    user.SendMessageTimeoutW.restype = ctypes.c_ssize_t
    handle = user.GetDlgItem(parent, control_id)

    def send(message: int) -> int:
        if (
            not handle
            or user.GetDlgItem(parent, control_id) != handle
            or user.GetParent(handle) != parent
        ):
            raise DriverError("Native target changed")
        for window in (parent, handle):
            owner = w.DWORD()
            if (
                not user.GetWindowThreadProcessId(window, ctypes.byref(owner))
                or owner.value != pid
                or not user.IsWindowEnabled(window)
            ):
                raise DriverError("Unavailable or unowned native control")
        label = ctypes.create_unicode_buffer(64)
        if (
            not user.GetClassNameW(handle, label, len(label))
            or label.value.lower() != "button"
            or user.GetWindowLongW(handle, -16) & 15 not in (2, 3)
        ):
            raise DriverError("Expected a two-state native checkbox")
        result = ctypes.c_size_t()
        if not user.SendMessageTimeoutW(handle, message, 0, 0, 0x22, 900, ctypes.byref(result)):
            raise DriverError("Native operation unconfirmed")
        return result.value

    def read() -> bool:
        state = send(0xF0)  # BM_GETCHECK
        if state not in (0, 1):
            raise DriverError("Ambiguous native state")
        return bool(state)

    before = read()
    observed = after = None
    try:
        send(0xF5)  # BM_CLICK, never synthesize global input
        observed = read()
    except DriverError:
        pass
    finally:
        try:
            if read() != before:
                send(0xF5)
            after = read()
        except DriverError:
            after = None
    return ToggleObservation(before=before, observed=observed, after=after)
