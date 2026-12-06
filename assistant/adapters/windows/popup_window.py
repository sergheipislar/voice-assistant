"""Which monitor holds the mouse pointer, so the pop-up shows on the screen in use (CAP-4), and how the pop-up keeps
focus away (AD-10)."""

import ctypes
import sys
import tkinter
from ctypes import wintypes

from assistant.adapters.shared.popup import MonitorArea

# mypy checks the rest of this module only with `--platform win32`.
assert sys.platform == "win32"

GWL_EXSTYLE = -20
WS_EX_NOACTIVATE = 0x08000000
WS_EX_TOOLWINDOW = 0x00000080
MONITOR_DEFAULTTONEAREST = 2


class MonitorInfo(ctypes.Structure):
    # Windows' MONITORINFO.
    _fields_ = [
        ("size", wintypes.DWORD),
        ("monitor", wintypes.RECT),
        ("work_area", wintypes.RECT),
        ("flags", wintypes.DWORD),
    ]


user32 = ctypes.WinDLL("user32", use_last_error=True)
user32.GetWindowLongW.argtypes = (wintypes.HWND, ctypes.c_int)
user32.GetWindowLongW.restype = wintypes.LONG
user32.SetWindowLongW.argtypes = (wintypes.HWND, ctypes.c_int, wintypes.LONG)
user32.GetCursorPos.argtypes = (ctypes.POINTER(wintypes.POINT),)
user32.MonitorFromPoint.argtypes = (wintypes.POINT, wintypes.DWORD)
user32.MonitorFromPoint.restype = wintypes.HMONITOR
user32.GetMonitorInfoW.argtypes = (wintypes.HMONITOR, ctypes.POINTER(MonitorInfo))


def never_take_focus(root: tkinter.Tk) -> None:
    root.overrideredirect(True)
    # Tk makes the window's outer frame only when the window is first shown, so it is shown once, off every
    # screen, to mark the frame as one that is never activated, nor listed in the taskbar.
    root.geometry("1x1+-32000+-32000")
    root.deiconify()
    root.update()
    frame = int(root.wm_frame(), 16)
    extended_style = user32.GetWindowLongW(frame, GWL_EXSTYLE)
    user32.SetWindowLongW(frame, GWL_EXSTYLE, extended_style | WS_EX_NOACTIVATE | WS_EX_TOOLWINDOW)
    root.withdraw()


def monitor_under_pointer() -> MonitorArea:
    pointer = wintypes.POINT()
    user32.GetCursorPos(ctypes.byref(pointer))
    # A pointer in a gap between monitors of different sizes gets the nearest monitor.
    monitor = user32.MonitorFromPoint(pointer, MONITOR_DEFAULTTONEAREST)
    monitor_info = MonitorInfo(size=ctypes.sizeof(MonitorInfo))
    user32.GetMonitorInfoW(monitor, ctypes.byref(monitor_info))
    area = monitor_info.monitor
    return MonitorArea(area.left, area.top, area.right - area.left, area.bottom - area.top)
