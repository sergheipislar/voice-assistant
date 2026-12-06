# Pop-up: from the core's events to the bar on the screen

How the pop-up (`assistant/adapters/shared/popup.py`) shows each step, and how it goes away. It runs on the main
thread, the only one that calls Tkinter (AD-10), and reads the core's events from its own queue (AD-3). The core
owns the fade timer (`PopupFade` in `assistant/core/popup_fade.py`, AD-7). Which monitor it shows on, and the step
that keeps the window from ever taking focus (`never_take_focus`, AD-10), come from the system's adapter:
`assistant/adapters/ubuntu/monitors.py` or `assistant/adapters/windows/popup_window.py`. On Ubuntu the window is
override-redirect, which the window manager never gives focus. On Windows it is borderless too, and its outer frame
is marked `WS_EX_NOACTIVATE` and `WS_EX_TOOLWINDOW` (never activated, not in the taskbar); Tk makes that frame only
when the window is first shown, so it is shown once at start, 1 pixel off every screen, and hidden again. The
monitor under the pointer comes from `MonitorFromPoint`, which gives the nearest monitor for a pointer in a gap.

## Loudness: from the microphone to the bars

```mermaid
sequenceDiagram
    participant PortAudio as PortAudio thread
    participant Microphone as Microphone thread
    participant Core
    participant Popup as Pop-up queue
    loop every 0.1 s block while recording
        PortAudio->>Microphone: block of samples
        Microphone->>Core: LoudnessMeasured(n, root mean square of the block)
        alt n is the current recording, still recording
            Core->>Popup: RecordingLoudness(loudness)
        else an old recording, or after the stop
            Note over Core: dropped (AD-8)
        end
    end
```

Loudness goes through the core, not straight to the pop-up, so every listener sees one stream of events and late
values of an old recording are dropped in one place. `RecordingLoudness` touches no timer.

## The tick: events onto the screen

```mermaid
sequenceDiagram
    participant Tk as Tkinter main loop
    participant Popup
    participant Queue as Pop-up queue
    participant Monitors as monitor_under_pointer
    loop every 100 ms
        Tk->>Popup: tick
        loop each event waiting on the queue
            Popup->>Queue: get
            alt RecordingStarted
                Note over Popup: 9 flat bars, cut-off note cleared
                Popup->>Monitors: which monitor holds the pointer?
                Popup->>Tk: place and show the bars
            else RecordingLoudness(loudness)
                Note over Popup: newest bar on the right, height from −60 to −20 dB
            else PopupHide
                Popup->>Tk: withdraw (unmap)
            else a line while a recording is on (from an earlier recording)
                Popup->>Monitors: which monitor holds the pointer?
                Popup->>Tk: place and show the line under the bars, which keep moving
            else any other event with a line
                Popup->>Monitors: which monitor holds the pointer?
                Popup->>Tk: place and show the line alone
            end
        end
    end
```

The window is override-redirect, so the window manager never gives it focus, and topmost. It sits at the
horizontal centre of the monitor that holds the pointer, 40 px from its bottom edge, or its top edge with
`popup_position = "top"`. Bars take 266 × 50 px; a line wraps within 400 px. A text over 200 characters is cut
with "…".

Lines: `RecordingStopped` "Stopped", `ModelLoading` "Model loading…", `Working` "Working…", `TextTyped` the text,
`NothingHeard` "Nothing heard", `CopiedWindowChanged` "Window changed, text copied", `CopiedTypingFailed` "Typing
failed, text copied", `Error(reason)` "Error: reason", `Sent` "Sent", `UndoDone` "Undone",
`LanguageChanged(language)` "Language: Romanian" (the English name of the language), `UndoRefused(reason)` "Can't
undo: reason", `SendRefused(reason)` "Not sent: reason". After `CutOff` (which comes right after
`RecordingStopped`), each line starts with "Cut off at the time limit." up to and including the next final message,
or until a recording starts.

Overlap: a recording can start while an earlier one is still with Whisper. From `RecordingStarted` until
`RecordingStopped`, that earlier recording's lines ("Working…", its text, a copy, an error) show under the bars
instead of replacing them. Events carry no recording number, so after a cut-off the note goes on whichever line
comes next, even one of an earlier recording.

Ctrl+C: the `SIGINT` handler in `main.py` calls `close()`, which ends the Tkinter main loop. Python runs signal
handlers only between Tkinter waits, so the tick is what lets Ctrl+C end the program within 100 ms.

## Fade: the core's `popup` timer

```mermaid
sequenceDiagram
    participant Part as Recording or TextDelivery
    participant Announcer as EventAnnouncer
    participant Fade as PopupFade
    participant Clock
    participant Popup as Pop-up queue
    Part->>Announcer: announce(event)
    Announcer->>Fade: see(event), on the core thread
    Note over Fade: RecordingStarted sets "a recording is on", RecordingStopped clears it
    alt a final event (TextTyped, NothingHeard, a copy, Error), no recording on
        Fade->>Clock: schedule("popup", now + popup_seconds)
    else any other event but RecordingLoudness and PopupHide, or a final event while a recording is on
        Fade->>Clock: cancel("popup")
    end
    Announcer->>Popup: the event
    opt popup_seconds pass with no event that cancels
        Clock->>Fade: TimerFired("popup"), through the core's timers
        Fade->>Announcer: announce(PopupHide)
        Announcer->>Popup: PopupHide
    end
```

`PopupFade` is not an ordinary listener: listeners run on their own threads and must not touch the core's timers
(AD-3), so the announcer calls it directly on the core thread, before it fills the listener queues.

Recording, "Stopped", "Model loading…" and "Working…" stay until replaced. No fade starts while a recording is on:
the first final event after its `RecordingStopped` starts it. A new recording during the fade cancels
it, and a firing already on the inbox is stale and ignored (AD-7). `popup_seconds` is 5 by default.
