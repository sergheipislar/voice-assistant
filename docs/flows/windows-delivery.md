# Windows delivery: the focused window, pasting and the clipboard

How the Windows delivery worker (`assistant/adapters/windows/delivery.py`) puts recognized text into the window that
was focused at stop, and how the clipboard (`assistant/adapters/windows/clipboard.py`) holds text after a copy
(AD-5). The jobs are the shared ones in `assistant/adapters/shared/delivery_jobs.py`: every text, Backspace, Enter or
copy job waits on the worker's queue and runs one at a time, in order, on the `delivery` thread. The keys go in
through the keys module's functions (`windows-keys.md`). How the core decides what to deliver is in `recording.md`.
Unlike Ubuntu, every text is pasted, English too: a window that lags reads typed letters late and gets the wrong
ones (seen in Notepad on Windows 11).

## Reading the focused window at stop

```mermaid
sequenceDiagram
    participant Core
    participant Delivery as WindowsDelivery (core thread)
    participant Windows
    Core->>Delivery: read_focused_window(n)
    Delivery->>Windows: GetForegroundWindow()
    Windows-->>Delivery: window handle, or none
    Delivery->>Core: FocusedWindow(n, handle or None)
```

This read runs on the calling thread, not on the worker, so it never waits behind typing. The same function reads
the window again right before each text, Backspace or Enter job.

## Typing

```mermaid
sequenceDiagram
    participant Core
    participant Worker as Delivery worker
    participant Windows
    participant Window as Focused window
    Core->>Worker: deliver(job, window, text)
    Worker->>Windows: GetForegroundWindow()
    alt another window, or the window at stop was None
        Worker->>Core: WindowChanged(job)
        Core->>Worker: copy(text)
    else still the same window
        Worker->>Worker: line breaks become spaces
        Worker->>Windows: put_on_clipboard(text)
        Worker->>Windows: press_paste(): SendInput, Shift+Insert
        Windows->>Window: Shift+Insert, and the window pastes the text
        alt Windows took the clipboard and every event
            Worker->>Core: Delivered(job)
        else the clipboard was refused, or Windows took fewer events
            Worker->>Core: DeliveryFailed(job, "Windows refused the key presses: reason")
            Core->>Worker: copy(text)
        end
    end
```

A window that was `None` at stop matches nothing, not even another `None`. Line breaks are pasted as spaces, because
only "send" presses Enter. Each paste replaces the clipboard, and the old contents are not restored. The failure reason
holds only Windows' error text, because recognized text is logged only at debug level. When Windows takes fewer events
but sets no error code, the reason is "Access is denied". Input into a window run as administrator (a non-goal) is
dropped without a word: `SendInput` still reports every event as taken, with no error code, so the worker answers
`Delivered` while nothing arrives.

## Backspace and Enter

```mermaid
sequenceDiagram
    participant Core
    participant Worker as Delivery worker
    participant Windows
    participant Window as Focused window
    Core->>Worker: erase(job, window, count) or press_enter(job, window)
    Worker->>Windows: GetForegroundWindow()
    alt another window, or the window at stop was None
        Worker->>Core: WindowChanged(job)
    else still the same window
        Worker->>Windows: press_key(VK_BACK, count) or press_key(VK_RETURN, 1)
        Windows->>Window: the key presses
        Worker->>Core: Delivered(job), or DeliveryFailed(job, reason)
    end
```

Text, Backspace and Enter jobs share one window check (`_act_in_window`), so all three refuse the same way when the
focus moved. Undo erases with Backspace only, never Ctrl+Z (AD-5).

## Copy

```mermaid
sequenceDiagram
    participant Core
    participant Worker as Delivery worker
    participant Windows
    Core->>Worker: copy(text)
    Worker->>Windows: GlobalAlloc: the text as UTF-16, ending in a zero
    Worker->>Windows: CreateWindowExW: a hidden window to own the clipboard
    Worker->>Windows: OpenClipboard (up to 10 tries, 50 ms apart)
    Worker->>Windows: EmptyClipboard, SetClipboardData(CF_UNICODETEXT)
    Worker->>Windows: CloseClipboard, DestroyWindow
```

Windows keeps the text itself, so no thread answers paste requests, and the text stays after the program exits.
`SetClipboardData` fails for a clipboard opened without a window, so a hidden one is made for each copy and
destroyed at once; no other program ever waits for it to answer a clipboard message. Another program may hold the
clipboard open for a moment, so opening it is tried again a few times. A clipboard Windows still refuses is logged
as a warning with Windows' reason (never the text), and the worker goes on with the next job.
