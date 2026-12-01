"""A private, invisible X server (Xvfb) for the Ubuntu adapter tests, and the tools they drive it with."""

import contextlib
import os
import select
import shutil
import subprocess
from collections.abc import Callable

import pytest
from Xlib import X, Xatom, display
from Xlib.error import ConnectionClosedError
from Xlib.protocol import rq

SECONDS_TO_WAIT_FOR_X = 5.0

needs_x_server = pytest.mark.skipif(
    shutil.which("Xvfb") is None or shutil.which("xdotool") is None, reason="sudo apt install xvfb xdotool"
)


def start_xvfb() -> tuple[subprocess.Popen[bytes], str]:
    """Starts Xvfb on a free display number, which it writes to the pipe once it accepts connections."""
    read_end, write_end = os.pipe()
    xvfb = subprocess.Popen(
        ["Xvfb", "-displayfd", str(write_end), "-nolisten", "tcp"], pass_fds=[write_end], stderr=subprocess.DEVNULL
    )
    os.close(write_end)
    with os.fdopen(read_end) as display_number_pipe:
        display_number = display_number_pipe.readline().strip()
    return xvfb, f":{display_number}"


def run_until_the_x_server_ends(run_forever: Callable[[], None]) -> None:
    with contextlib.suppress(ConnectionClosedError):
        run_forever()


def xdotool(*arguments: str) -> None:
    subprocess.run(["xdotool", *arguments], check=True)


def read_selection(selection_name: str, target_name: str = "UTF8_STRING") -> str | list[str] | None:
    """Asks the selection's owner for the target as another program would, or None if the owner refuses. Text comes
    back decoded by its type (STRING is Latin-1), and a list of atoms as their names."""
    reader = display.Display()
    try:
        window = reader.screen().root.create_window(0, 0, 1, 1, 0, X.CopyFromParent)
        answer_property = reader.intern_atom("ANSWER")
        selection = reader.intern_atom(selection_name)
        window.convert_selection(selection, reader.intern_atom(target_name), answer_property, X.CurrentTime)
        reader.flush()
        if wait_for_selection_notify(reader).property == X.NONE:
            return None
        answer = window.get_full_property(answer_property, X.AnyPropertyType)
        if answer.property_type == Xatom.ATOM:
            return [reader.get_atom_name(atom) for atom in answer.value]
        encoding = "latin-1" if answer.property_type == Xatom.STRING else "utf-8"
        return bytes(answer.value).decode(encoding)
    finally:
        reader.close()


def wait_for_selection_notify(reader: display.Display) -> rq.Event:
    while True:
        if reader.pending_events() == 0:
            readable, _, _ = select.select([reader], [], [], SECONDS_TO_WAIT_FOR_X)
            if not readable:
                raise TimeoutError("the selection owner never answered")
        selection_event = reader.next_event()
        if selection_event.type == X.SelectionNotify:
            return selection_event
