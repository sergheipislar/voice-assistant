"""The Ubuntu clipboard: owns the CLIPBOARD and PRIMARY selections on its own X connection, and answers other
programs' paste requests from its own thread (AD-5)."""

import threading

# Two threads share the connection: the delivery worker takes the selections, the clipboard thread answers.
import Xlib.threaded  # noqa: F401
from Xlib import X, Xatom, display
from Xlib.protocol import event, rq
from Xlib.xobject.drawable import Window


class UbuntuClipboard:
    def __init__(self) -> None:
        self._display = display.Display()
        # Never shown: it only owns the selections and receives the requests for them.
        self._window = self._display.screen().root.create_window(0, 0, 1, 1, 0, X.CopyFromParent)
        # Both, so a program pastes the text whichever one it reads (Shift+Insert reads either, by program).
        self._selections = [self._display.intern_atom("CLIPBOARD"), Xatom.PRIMARY]
        self._targets_atom = self._display.intern_atom("TARGETS")
        utf8_string_atom = self._display.intern_atom("UTF8_STRING")
        # Each text target with the type and encoding of the answer; for TEXT the owner chooses (ICCCM).
        self._text_formats = {
            utf8_string_atom: (utf8_string_atom, "utf-8"),
            self._display.intern_atom("TEXT"): (utf8_string_atom, "utf-8"),
            Xatom.STRING: (Xatom.STRING, "latin-1"),
        }
        # Guards `_text`: the delivery worker sets it, the clipboard thread reads and forgets it.
        self._text_lock = threading.Lock()
        self._text: str | None = None

    def put(self, text: str) -> None:
        """Puts text on the clipboard and returns once the X server has made this program its owner."""
        with self._text_lock:
            self._text = text
            for selection in self._selections:
                self._window.set_selection_owner(selection, X.CurrentTime)
            self._display.sync()

    def run_forever(self) -> None:
        while True:
            selection_event = self._display.next_event()
            if selection_event.type == X.SelectionRequest:
                self._answer(selection_event)
            elif selection_event.type == X.SelectionClear:
                self._forget_text_if_owner_of_neither()

    def _answer(self, request: rq.Event) -> None:
        # Old clients name no property (ICCCM): the answer then goes in the property named after the target.
        answer_property = request.property or request.target
        is_answered = self._write_answer(request.requestor, answer_property, request.target)
        notify = event.SelectionNotify(
            time=request.time,
            requestor=request.requestor,
            selection=request.selection,
            target=request.target,
            property=answer_property if is_answered else X.NONE,
        )
        request.requestor.send_event(notify)
        self._display.flush()

    def _write_answer(self, requestor: Window, answer_property: int, target: int) -> bool:
        with self._text_lock:
            text = self._text
        if text is None:
            return False
        if target == self._targets_atom:
            requestor.change_property(answer_property, Xatom.ATOM, 32, [self._targets_atom, *self._text_formats])
            return True
        if target not in self._text_formats:
            return False
        answer_type, encoding = self._text_formats[target]
        requestor.change_property(answer_property, answer_type, 8, text.encode(encoding, errors="replace"))
        return True

    def _forget_text_if_owner_of_neither(self) -> None:
        # A newer `put` may have taken a selection back since this event was sent, so ask the X server.
        with self._text_lock:
            owners = [self._display.get_selection_owner(selection) for selection in self._selections]
            if self._window not in owners:
                self._text = None
