# Ubuntu delivery: the focused window, typing, paste and the clipboard

How the Ubuntu delivery worker (`assistant/adapters/ubuntu/delivery.py`) puts recognized text into the window
that was focused at stop, and how the clipboard (`assistant/adapters/ubuntu/clipboard.py`) holds text for other
programs (AD-5). Three X connections are involved: the delivery's own one for reading the focused window, the
keys module's one for injecting keys (`ubuntu-keys.md`), and the clipboard's own one. Every job (text, Backspace,
Enter or a copy) waits on the worker's queue and runs one at a time, in order, on the `delivery` thread. How the core
decides what to deliver is in `recording.md`.

## Reading the focused window at stop

```mermaid
sequenceDiagram
    participant Core
    participant Delivery as UbuntuDelivery (core thread)
    participant X as X server
    Core->>Delivery: read_focused_window(n)
    Delivery->>X: read _NET_ACTIVE_WINDOW on the root
    X-->>Delivery: window id, 0, or no property
    Delivery->>Core: FocusedWindow(n, window id or None)
```

This read runs on the calling thread, not on the worker, so it never waits behind typing: one property read on a
local connection takes well under a millisecond. 0 and a missing property both become `None`. The same function
reads the window again right before each text, Backspace or Enter job.

## Typing English

```mermaid
sequenceDiagram
    participant Core
    participant Worker as Delivery worker
    participant X as X server
    participant Keys as UbuntuKeys
    participant Window as Focused window
    Core->>Worker: deliver(job, window, text)
    Worker->>X: read _NET_ACTIVE_WINDOW
    Note over Worker: still the same window
    Worker->>Worker: line breaks become spaces
    Worker->>Keys: type_text(text), the text is all ASCII
    Note over Keys: injection lock, recording key ungrabbed and synced
    Keys->>X: xdotool type -- text
    X->>Window: the key presses
    Note over Keys: recording key grabbed again, synced
    Keys-->>Worker: returns: the text is in
    Worker->>Core: Delivered(job)
```

English text never touches the clipboard. With the recording key grab removed during typing, the keys thread
never sees the text, even while Serghei holds Ctrl (AD-4). Line breaks are typed as spaces, because only "send"
presses Enter.

## Pasting other letters

```mermaid
sequenceDiagram
    participant Core
    participant Worker as Delivery worker
    participant Clipboard as Clipboard thread
    participant X as X server
    participant Keys as UbuntuKeys
    participant Window as Focused window
    Core->>Worker: deliver(job, window, "Bună ziua")
    Worker->>X: read _NET_ACTIVE_WINDOW
    Note over Worker: still the same window, text is not all ASCII
    Worker->>X: put(text): own CLIPBOARD and PRIMARY, synced
    Worker->>Keys: press_paste()
    Keys->>X: xdotool key shift+Insert
    X->>Window: Shift+Insert
    Worker->>Core: Delivered(job)
    Window->>X: ask the owner of CLIPBOARD or PRIMARY for text
    X->>Clipboard: SelectionRequest
    Clipboard->>X: the text in the window's property, then SelectionNotify
    X->>Window: SelectionNotify: the text is pasted
```

`put` runs on the worker thread and returns once the X server has made the program the owner. The paste request
is answered on the clipboard thread, so the worker is free as soon as the shortcut is in. Shift+Insert pastes in
terminals and other programs alike; some read CLIPBOARD and some PRIMARY (the middle-click selection), so the
program owns both with the same text. The old clipboard is not restored.

## The focus moved

```mermaid
sequenceDiagram
    participant Core
    participant Worker as Delivery worker
    participant X as X server
    Core->>Worker: deliver(job, window, text)
    Worker->>X: read _NET_ACTIVE_WINDOW
    Note over Worker: another window, or the window at stop was None
    Worker->>Core: WindowChanged(job)
    Core->>Worker: copy(text)
```

Nothing is typed. A window that was `None` at stop matches nothing, not even another `None`. If xdotool fails
instead, the worker answers `DeliveryFailed(job, reason)` and the core asks for a copy the same way. The reason
holds only the exit code, because recognized text is logged only at debug level.

## Backspace and Enter

```mermaid
sequenceDiagram
    participant Core
    participant Worker as Delivery worker
    participant X as X server
    participant Keys as UbuntuKeys
    participant Window as Focused window
    Core->>Worker: erase(job, window, count) or press_enter(job, window)
    Worker->>X: read _NET_ACTIVE_WINDOW
    alt another window, or the window at stop was None
        Worker->>Core: WindowChanged(job)
    else still the same window
        Worker->>Keys: press_key("BackSpace", count) or press_key("Return", 1)
        Note over Keys: injection lock, recording key ungrabbed and synced
        Keys->>X: xdotool key --repeat count key
        X->>Window: the key presses
        Note over Keys: recording key grabbed again, synced
        Worker->>Core: Delivered(job), or DeliveryFailed(job, reason) if xdotool failed
    end
```

Text, Backspace and Enter jobs share one window check (`_act_in_window`), so all three refuse the same way when the
focus moved. Undo erases with Backspace only, never Ctrl+Z (AD-5). xdotool waits its default 12 ms between
presses, about the same pace as typing, so erasing 200 characters takes about 2.6 s.

## Copy

```mermaid
sequenceDiagram
    participant Core
    participant Worker as Delivery worker
    participant Clipboard as Clipboard thread
    participant X as X server
    participant Other as Another program
    Core->>Worker: copy(text)
    Worker->>X: put(text): own CLIPBOARD and PRIMARY, synced
    Other->>X: paste (Ctrl+V, Shift+Insert or middle-click)
    X->>Clipboard: SelectionRequest
    Clipboard->>X: TARGETS, UTF8_STRING, TEXT or STRING answer
    X->>Other: SelectionNotify: the text is pasted
    Other->>X: later, takes the clipboard itself
    X->>Clipboard: SelectionClear
    Note over Clipboard: owns neither selection now: forgets the text
```

The clipboard answers `TARGETS`, `UTF8_STRING`, `TEXT` (as UTF-8) and `STRING` (as Latin-1), and refuses
anything else. After the program exits, GNOME on X11 keeps the CLIPBOARD text, but not PRIMARY.
