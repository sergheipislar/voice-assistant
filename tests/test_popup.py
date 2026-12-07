"""The pop-up's window on a private, invisible X server (Xvfb). Xvfb has no window
manager, so the window positions read back are exactly the ones the pop-up asked for."""

import os
import queue
from collections.abc import Iterator
from typing import NoReturn

import pytest
from fakes import ProcessEndedError
from x_server import needs_x_server, start_xvfb
from Xlib import X, display

from assistant.adapters.shared import popup
from assistant.adapters.shared.popup import MonitorArea, Popup
from assistant.adapters.shared.supervisor import Supervisor
from assistant.adapters.ubuntu.monitors import never_take_focus
from assistant.core.events import (
    CutOff,
    OutgoingEvent,
    PopupHide,
    RecordingLoudness,
    RecordingStarted,
    RecordingStopped,
    TextTyped,
    Working,
)
from assistant.core.settings import Settings

MONITOR = MonitorArea(100, 0, 800, 600)


@pytest.fixture(scope="module")
def xvfb_display() -> Iterator[None]:
    xvfb, display_name = start_xvfb()
    try:
        with pytest.MonkeyPatch.context() as monkeypatch:
            monkeypatch.setenv("DISPLAY", display_name)
            yield
    finally:
        xvfb.terminate()
        xvfb.wait()


class ShownPopup:
    """A pop-up fed events directly, and its window as another program on the X server sees it."""

    def __init__(self, settings: Settings) -> None:
        self.events_queue: queue.Queue[OutgoingEvent] = queue.Queue()
        self.supervisor = Supervisor()
        self.popup = Popup(self.supervisor, lambda: MONITOR, never_take_focus)
        self.popup.listen(self.events_queue, settings.popup_position)
        self._display = display.Display()

    def show(self, *events: OutgoingEvent) -> None:
        for event in events:
            self.events_queue.put(event)
        self.popup.show_waiting_events()

    def shown_line(self) -> str:
        return str(self.popup._label.cget("text"))

    def is_line_under_the_bars(self) -> bool:
        return self.popup._root.pack_slaves() == [self.popup._bars, self.popup._label]

    def bar_heights_in_pixels(self) -> list[float]:
        bars = self.popup._bars
        heights: list[float] = []
        for bar in bars.find_all():
            _, top, _, bottom = bars.coords(bar)
            heights.append(bottom - top)
        return heights

    def window_state(self) -> tuple[bool, int, tuple[int, int, int, int]]:
        """Override-redirect, map state, and x, y, width, height on the screen."""
        inner_window = self._display.create_resource_object("window", self.popup._root.winfo_id())
        # Tk wraps each top-level window in a window of its own, the one the X server places on the screen.
        window = inner_window.query_tree().parent
        attributes = window.get_attributes()
        geometry = window.get_geometry()
        return (
            bool(attributes.override_redirect),
            attributes.map_state,
            (geometry.x, geometry.y, geometry.width, geometry.height),
        )

    def close(self) -> None:
        self.popup._root.destroy()
        self._display.close()


@pytest.fixture
def shown_popup(xvfb_display: None, settings: Settings) -> Iterator[ShownPopup]:
    the_popup = ShownPopup(settings)
    yield the_popup
    the_popup.close()


@needs_x_server
def test_recording_shows_bars_at_the_bottom_centre_of_the_monitor_without_window_manager(
    shown_popup: ShownPopup,
) -> None:
    shown_popup.show(RecordingStarted(), RecordingLoudness(0.05))

    assert shown_popup.window_state() == (True, X.IsViewable, (100 + (800 - 266) // 2, 600 - 40 - 50, 266, 50))


@needs_x_server
@pytest.mark.parametrize("settings", [pytest.param(Settings(popup_position="top"), id="top")])
def test_popup_position_top_shows_it_near_the_top_edge(shown_popup: ShownPopup) -> None:
    shown_popup.show(RecordingStarted())

    _, _, (_, y, _, _) = shown_popup.window_state()
    assert y == 40


@needs_x_server
def test_long_text_wraps_within_400_pixels_and_stays_centred(shown_popup: ShownPopup) -> None:
    shown_popup.show(TextTyped("word " * 120))

    _, _, (x, y, width, height) = shown_popup.window_state()
    assert width <= 400
    assert height > 50
    assert x == 100 + (800 - width) // 2
    assert y == 600 - 40 - height


@needs_x_server
def test_popup_hide_unmaps_the_window(shown_popup: ShownPopup) -> None:
    shown_popup.show(TextTyped("Hello."))

    shown_popup.show(PopupHide())

    _, map_state, _ = shown_popup.window_state()
    assert map_state == X.IsUnmapped


@needs_x_server
def test_each_line_after_a_cut_off_has_the_note_until_the_final_message(shown_popup: ShownPopup) -> None:
    shown_popup.show(RecordingStarted(), RecordingStopped(), CutOff())
    assert shown_popup.shown_line() == "Cut off at the time limit. Stopped"

    shown_popup.show(Working())
    assert shown_popup.shown_line() == "Cut off at the time limit. Working…"

    shown_popup.show(TextTyped("Hello."))
    assert shown_popup.shown_line() == "Cut off at the time limit. Hello."

    shown_popup.show(RecordingStarted(), RecordingStopped())
    assert shown_popup.shown_line() == "Stopped"


@needs_x_server
def test_showing_the_popup_leaves_the_input_focus_where_it_was(shown_popup: ShownPopup) -> None:
    connection = display.Display()
    terminal = connection.screen().root.create_window(0, 0, 200, 200, 0, X.CopyFromParent)
    terminal.map()
    terminal.set_input_focus(X.RevertToParent, X.CurrentTime)
    connection.sync()

    shown_popup.show(RecordingStarted(), RecordingLoudness(0.05), RecordingStopped(), TextTyped("Hello."))

    assert connection.get_input_focus().focus == terminal
    connection.close()


@needs_x_server
def test_bars_show_the_last_loudnesses_newest_on_the_right_and_start_flat(shown_popup: ShownPopup) -> None:
    shown_popup.show(RecordingStarted(), RecordingLoudness(0.1))
    assert shown_popup.bar_heights_in_pixels() == pytest.approx([2.0] * 8 + [30.0])

    shown_popup.show(RecordingStarted())
    assert shown_popup.bar_heights_in_pixels() == pytest.approx([2.0] * 9)


@needs_x_server
def test_line_of_an_earlier_recording_shows_under_the_moving_bars_until_the_stop(shown_popup: ShownPopup) -> None:
    shown_popup.show(RecordingStarted(), Working(), TextTyped("Hello."), RecordingLoudness(0.1))

    assert shown_popup.shown_line() == "Hello."
    assert shown_popup.is_line_under_the_bars()
    assert shown_popup.bar_heights_in_pixels() == pytest.approx([2.0] * 8 + [30.0])

    shown_popup.show(RecordingStopped())
    assert shown_popup.shown_line() == "Stopped"
    assert not shown_popup.is_line_under_the_bars()


@needs_x_server
def test_an_exception_in_a_tkinter_callback_stops_with_exit_code_1(
    shown_popup: ShownPopup, monkeypatch: pytest.MonkeyPatch
) -> None:
    def end_process(exit_code: int) -> NoReturn:
        raise ProcessEndedError(exit_code)

    def fail() -> None:
        raise RuntimeError("callback failed")

    monkeypatch.setattr(os, "_exit", end_process)
    shown_popup.popup._root.after(0, fail)
    shown_popup.popup._root.update()
    shown_reasons: list[str] = []

    with pytest.raises(ProcessEndedError) as ended:
        shown_popup.supervisor.stop(shown_reasons.append)

    assert ended.value.exit_code == 1
    assert shown_reasons == ["RuntimeError: callback failed"]


@needs_x_server
def test_the_stop_reason_shows_in_the_popup(shown_popup: ShownPopup, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(popup, "REASON_MILLISECONDS", 1)

    shown_popup.popup.show_reason("model not found, run setup")

    assert shown_popup.shown_line() == "model not found, run setup"
    _, map_state, _ = shown_popup.window_state()
    assert map_state == X.IsViewable


@needs_x_server
def test_logging_off_stops_with_exit_code_0(shown_popup: ShownPopup, monkeypatch: pytest.MonkeyPatch) -> None:
    def end_process(exit_code: int) -> NoReturn:
        raise ProcessEndedError(exit_code)

    monkeypatch.setattr(os, "_exit", end_process)
    root = shown_popup.popup._root
    root.tk.call(root.protocol("WM_SAVE_YOURSELF"))
    shown_reasons: list[str] = []

    with pytest.raises(ProcessEndedError) as ended:
        shown_popup.supervisor.stop(shown_reasons.append)

    assert ended.value.exit_code == 0
    assert shown_reasons == []
