"""The Windows clipboard: puts Unicode text on it for `copy` (AD-5). Windows keeps the text itself, so no thread
answers paste requests."""

import ctypes
import sys
import time
from ctypes import wintypes

# mypy checks the rest of this module only with `--platform win32`.
assert sys.platform == "win32"

CF_UNICODETEXT = 13
GMEM_MOVEABLE = 0x0002
HWND_MESSAGE = -3
OPEN_ATTEMPTS = 10
SECONDS_BETWEEN_OPEN_ATTEMPTS = 0.05

user32 = ctypes.WinDLL("user32", use_last_error=True)
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
kernel32.GlobalAlloc.argtypes = (wintypes.UINT, ctypes.c_size_t)
kernel32.GlobalAlloc.restype = wintypes.HGLOBAL
kernel32.GlobalLock.argtypes = (wintypes.HGLOBAL,)
kernel32.GlobalLock.restype = wintypes.LPVOID
kernel32.GlobalUnlock.argtypes = (wintypes.HGLOBAL,)
user32.CreateWindowExW.argtypes = (
    wintypes.DWORD,
    wintypes.LPCWSTR,
    wintypes.LPCWSTR,
    wintypes.DWORD,
    ctypes.c_int,
    ctypes.c_int,
    ctypes.c_int,
    ctypes.c_int,
    wintypes.HWND,
    wintypes.HMENU,
    wintypes.HINSTANCE,
    wintypes.LPVOID,
)
user32.CreateWindowExW.restype = wintypes.HWND
user32.DestroyWindow.argtypes = (wintypes.HWND,)
user32.OpenClipboard.argtypes = (wintypes.HWND,)
user32.SetClipboardData.argtypes = (wintypes.UINT, wintypes.HANDLE)
user32.SetClipboardData.restype = wintypes.HANDLE


def put_on_clipboard(text: str) -> None:
    """Raises `OSError` when Windows refuses."""
    memory = text_in_global_memory(text)
    # SetClipboardData fails for a clipboard opened without a window, so a hidden one is made for each copy. It is
    # destroyed at once, so no program ever waits for it to answer a clipboard message.
    owner_window = user32.CreateWindowExW(0, "STATIC", None, 0, 0, 0, 0, 0, HWND_MESSAGE, None, None, None)
    try:
        open_clipboard(owner_window)
        try:
            user32.EmptyClipboard()
            if not user32.SetClipboardData(CF_UNICODETEXT, memory):
                raise ctypes.WinError(ctypes.get_last_error())
        finally:
            user32.CloseClipboard()
    finally:
        user32.DestroyWindow(owner_window)


def text_in_global_memory(text: str) -> int:
    """The text as the clipboard takes it: UTF-16 ending in a zero, in memory the clipboard then owns."""
    encoded_text = text.encode("utf-16-le") + b"\0\0"
    memory: int = kernel32.GlobalAlloc(GMEM_MOVEABLE, len(encoded_text))
    ctypes.memmove(kernel32.GlobalLock(memory), encoded_text, len(encoded_text))
    kernel32.GlobalUnlock(memory)
    return memory


def open_clipboard(owner_window: int) -> None:
    # Another program may hold the clipboard open for a moment, such as a clipboard manager reading it.
    for _attempt in range(OPEN_ATTEMPTS):
        if user32.OpenClipboard(owner_window):
            return
        time.sleep(SECONDS_BETWEEN_OPEN_ATTEMPTS)
    raise ctypes.WinError(ctypes.get_last_error())
