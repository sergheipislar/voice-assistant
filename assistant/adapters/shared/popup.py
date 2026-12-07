"""The pop-up of the program's own (CAP-4): a small dark bar that shows each step and error, with bars that follow
the voice while recording. It reads the core's events on the Tkinter main thread (AD-3, AD-10)."""

import math
import queue
import tkinter
from collections import deque
from collections.abc import Callable, Iterable
from dataclasses import dataclass

from assistant.adapters.shared.supervisor import Supervisor
from assistant.core.command_phrases import Language
from assistant.core.events import (
    CopiedTypingFailed,
    CopiedWindowChanged,
    CutOff,
    Error,
    FinalEvent,
    LanguageChanged,
    ModelLoading,
    NothingHeard,
    OutgoingEvent,
    PopupHide,
    RecordingLoudness,
    RecordingStarted,
    RecordingStopped,
    SendRefused,
    Sent,
    TextTyped,
    UndoDone,
    UndoRefused,
    Working,
)
from assistant.core.settings import PopupPosition

TICK_MILLISECONDS = 100
REASON_MILLISECONDS = 3000
TEXT_LIMIT = 200
CUT_OFF_NOTE = "Cut off at the time limit."
BAR_COUNT = 9
BAR_WIDTH = 6
BAR_GAP = 6
LOWEST_BAR_HEIGHT = 2
HIGHEST_BAR_HEIGHT = 30
# Speech loudness heard as decibels: about −60 dB is a quiet room, −20 dB a loud voice close to the microphone.
QUIETEST_DECIBELS = -60.0
LOUDEST_DECIBELS = -20.0
RECORDING_WIDTH = 266
RECORDING_HEIGHT = 50
TEXT_WIDTH_LIMIT = 400
TEXT_PADDING = 16
EDGE_GAP = 40
BACKGROUND = "#1e1e1e"
FOREGROUND = "#f0f0f0"


FIXED_LINES: dict[type[OutgoingEvent], str] = {
    RecordingStopped: "Stopped",
    # Comes right after `RecordingStopped`; the cut-off note goes in front.
    CutOff: "Stopped",
    ModelLoading: "Model loading…",
    Working: "Working…",
    NothingHeard: "Nothing heard",
    CopiedWindowChanged: "Window changed, text copied",
    CopiedTypingFailed: "Typing failed, text copied",
    Sent: "Sent",
    UndoDone: "Undone",
}
LANGUAGE_NAMES: dict[Language, str] = {
    "en": "English",
    "ro": "Romanian",
    "es": "Spanish",
    "bg": "Bulgarian",
    "ru": "Russian",
    "uk": "Ukrainian",
}


@dataclass(frozen=True)
class MonitorArea:
    x: int
    y: int
    width: int
    height: int


def popup_text(event: OutgoingEvent) -> str | None:
    """The line the pop-up shows for the event, or None when it shows no line."""
    match event:
        case TextTyped(text):
            return cut_long_text(text)
        case Error(reason):
            return cut_long_text(f"Error: {reason}")
        case LanguageChanged(language):
            return f"Language: {LANGUAGE_NAMES[language]}"
        case UndoRefused(reason):
            return f"Can't undo: {reason}"
        case SendRefused(reason):
            return f"Not sent: {reason}"
    return FIXED_LINES.get(type(event))


def cut_long_text(text: str) -> str:
    if len(text) <= TEXT_LIMIT:
        return text
    return text[:TEXT_LIMIT] + "…"


def bar_heights(loudnesses: Iterable[float]) -> list[float]:
    """Each loudness as a bar height from 0 to 1, on the decibel scale, which follows a voice as the ear hears it."""
    return [bar_height(loudness) for loudness in loudnesses]


def bar_height(loudness: float) -> float:
    if loudness <= 0:
        return 0.0
    decibels = 20 * math.log10(loudness)
    share = (decibels - QUIETEST_DECIBELS) / (LOUDEST_DECIBELS - QUIETEST_DECIBELS)
    return min(1.0, max(0.0, share))


class Popup:
    """Made first, before the settings are read, so that any failed start step can show its reason (AD-12)."""

    def __init__(
        self,
        supervisor: Supervisor,
        monitor_under_pointer: Callable[[], MonitorArea],
        never_take_focus: Callable[[tkinter.Tk], None],
    ) -> None:
        """`never_take_focus` is the system's step that keeps the window from ever taking focus (AD-10)."""
        self._supervisor = supervisor
        self._events_queue: queue.Queue[OutgoingEvent] = queue.Queue()
        self._is_at_top = False
        self._monitor_under_pointer = monitor_under_pointer
        self._loudnesses: deque[float] = deque(maxlen=BAR_COUNT)
        self._is_cut_off = False
        self._is_recording = False
        self._root = tkinter.Tk()
        self._root.report_callback_exception = lambda kind, error, trace: supervisor.request_stop_for(error)
        # Windows' logoff reaches Tk as this protocol (AD-12).
        self._root.protocol("WM_SAVE_YOURSELF", lambda: supervisor.request_stop(0, "logging off"))
        self._root.withdraw()
        self._root.attributes("-topmost", True)
        never_take_focus(self._root)
        self._root.configure(background=BACKGROUND)
        self._bars = tkinter.Canvas(
            self._root, width=RECORDING_WIDTH, height=RECORDING_HEIGHT, background=BACKGROUND, highlightthickness=0
        )
        self._label = tkinter.Label(
            self._root,
            background=BACKGROUND,
            foreground=FOREGROUND,
            padx=TEXT_PADDING,
            pady=TEXT_PADDING,
            wraplength=TEXT_WIDTH_LIMIT - 2 * TEXT_PADDING,
        )

    def listen(self, events_queue: queue.Queue[OutgoingEvent], popup_position: PopupPosition) -> None:
        self._events_queue = events_queue
        self._is_at_top = popup_position == "top"

    def run_forever(self) -> None:
        """Runs Tkinter until the supervisor is asked to stop. The tick lets Python run signal handlers between
        Tkinter waits: AD-10."""
        self._root.after(TICK_MILLISECONDS, self._tick)
        self._root.mainloop()

    def show_reason(self, reason: str) -> None:
        """Shows why the program stops, for the last few seconds before it ends (AD-12)."""
        self._is_recording = False
        self._is_cut_off = False
        self._show_line(cut_long_text(reason))
        self._root.after(REASON_MILLISECONDS, self._root.quit)
        self._root.mainloop()

    def show_waiting_events(self) -> None:
        """Show the events already on the queue, then return. Lets tests drive the pop-up without the main loop."""
        while not self._events_queue.empty():
            self._show(self._events_queue.get_nowait())
        self._root.update_idletasks()

    def _tick(self) -> None:
        if self._supervisor.is_stop_requested():
            self._root.quit()
            return
        # Booked before the work: an exception in it must not end the ticks that check for a stop.
        self._root.after(TICK_MILLISECONDS, self._tick)
        self.show_waiting_events()

    def _show(self, event: OutgoingEvent) -> None:
        if isinstance(event, RecordingStopped):
            self._is_recording = False
        if isinstance(event, CutOff):
            self._is_cut_off = True
        line = popup_text(event)
        if line is not None:
            self._show_line(line)
            if isinstance(event, FinalEvent):
                self._is_cut_off = False
            return
        match event:
            case RecordingStarted():
                self._show_bars()
            case RecordingLoudness(loudness):
                self._loudnesses.append(loudness)
                self._draw_bars()
            case PopupHide():
                self._root.withdraw()

    def _show_line(self, line: str) -> None:
        if self._is_cut_off:
            line = f"{CUT_OFF_NOTE} {line}"
        self._label.configure(text=line)
        # A line of an earlier recording goes under the bars, which keep moving: the spec's Overlap rule.
        if self._is_recording:
            self._label.pack()
        else:
            self._bars.pack_forget()
            self._label.pack(expand=True)
        self._place_and_show()

    def _show_bars(self) -> None:
        self._is_recording = True
        self._is_cut_off = False
        self._loudnesses.extend([0.0] * BAR_COUNT)
        self._label.pack_forget()
        self._bars.pack()
        self._draw_bars()
        self._place_and_show()

    def _draw_bars(self) -> None:
        self._bars.delete("all")
        heights = bar_heights(self._loudnesses)
        bars_width = BAR_COUNT * BAR_WIDTH + (BAR_COUNT - 1) * BAR_GAP
        left = (RECORDING_WIDTH - bars_width) // 2
        for bar_number, height in enumerate(heights):
            bar_pixels = LOWEST_BAR_HEIGHT + height * (HIGHEST_BAR_HEIGHT - LOWEST_BAR_HEIGHT)
            bar_left = left + bar_number * (BAR_WIDTH + BAR_GAP)
            top = (RECORDING_HEIGHT - bar_pixels) / 2
            self._bars.create_rectangle(
                bar_left, top, bar_left + BAR_WIDTH, top + bar_pixels, fill=FOREGROUND, outline=""
            )

    def _place_and_show(self) -> None:
        """At the horizontal centre of the monitor that holds the pointer, near its bottom or top edge."""
        self._root.update_idletasks()
        width = max(RECORDING_WIDTH, self._root.winfo_reqwidth())
        height = max(RECORDING_HEIGHT, self._root.winfo_reqheight())
        monitor = self._monitor_under_pointer()
        x = monitor.x + (monitor.width - width) // 2
        y = monitor.y + EDGE_GAP if self._is_at_top else monitor.y + monitor.height - EDGE_GAP - height
        self._root.geometry(f"{width}x{height}+{x}+{y}")
        self._root.deiconify()
        self._root.lift()
