"""Which monitor holds the mouse pointer, so the pop-up shows on the screen in use (CAP-4), and how the pop-up keeps
focus away (AD-10)."""

import tkinter

from Xlib import display

from assistant.adapters.shared.popup import MonitorArea


def monitor_under_pointer() -> MonitorArea:
    # A connection of its own, opened per call: only the Tkinter thread calls this, a few times per recording.
    connection = display.Display()
    try:
        root = connection.screen().root
        pointer = root.query_pointer()
        randr_monitors = root.xrandr_get_monitors(is_active=True).monitors
    finally:
        connection.close()
    monitors = [
        MonitorArea(monitor.x, monitor.y, monitor.width_in_pixels, monitor.height_in_pixels)
        for monitor in randr_monitors
    ]
    return monitor_holding(pointer.root_x, pointer.root_y, monitors)


def monitor_holding(x: int, y: int, monitors: list[MonitorArea]) -> MonitorArea:
    for monitor in monitors:
        if monitor.x <= x < monitor.x + monitor.width and monitor.y <= y < monitor.y + monitor.height:
            return monitor
    # Monitors of different sizes leave gaps in the screen; a pointer there gets the first monitor.
    return monitors[0]


def never_take_focus(root: tkinter.Tk) -> None:
    # The window manager leaves an override-redirect window alone, so it never gives it focus.
    root.overrideredirect(True)
