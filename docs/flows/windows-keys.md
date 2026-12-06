# Windows keys: from a recording key press to `KeyDown`

How the Windows keys module (`assistant/adapters/windows/keys.py`) turns the recording key into inbox messages, how
it keeps its keyboard hook alive, and how it injects the keys the program types (AD-4). The hook is pynput's
low-level keyboard hook, on a thread pynput makes (`keys-hook`); the health check runs on the `keys` thread.

The recording key is the `record_key` setting, `ctrl+space` by default, read by
`assistant/adapters/windows/record_key.py` into one Windows virtual key and a set of modifiers. Key names are the X
names Ubuntu uses (`space`, `return`, `prior`, `scroll_lock`, letters, digits, `f1` to `f24`), so a `record_key`
using only these names works on both systems; other X names (punctuation, keypad, `f25` and up) are not known here. A name it doesn't know raises `InvalidSettingsError` when `WindowsKeys` is created, and the
program exits with code 2. Ctrl, Shift, Alt and Super (either Windows key) are read with `GetAsyncKeyState` at the
moment of the press; Num Lock and Caps Lock are never read, so they don't count.

## Press the recording key

```mermaid
sequenceDiagram
    participant User
    participant Windows
    participant Hook as Hook filter (keys-hook thread)
    participant Core
    participant Window as Focused window
    User->>Windows: Ctrl down
    Windows->>Hook: WM_KEYDOWN(ctrl)
    Hook-->>Windows: not taken
    Windows->>Window: Ctrl down
    User->>Windows: Space down
    Windows->>Hook: WM_KEYDOWN(space)
    Note over Hook: the recording key, exactly Ctrl held
    Hook->>Core: KeyDown()
    Hook-->>Windows: suppressed
    loop auto-repeat while held
        Windows->>Hook: WM_KEYDOWN(space)
        Note over Hook: already down: suppressed, no KeyDown
    end
    User->>Windows: Space up
    Windows->>Hook: WM_KEYUP(space)
    Note over Hook: the key is no longer down
    Hook-->>Windows: suppressed
    User->>Windows: Ctrl up
    Windows->>Window: Ctrl up
```

The filter runs inside the hook, which Windows calls for every key event of the session. It only reads the event,
may post `KeyDown`, and returns: Windows silently removes a hook that answers too slowly. pynput keeps an event from
every window when the filter raises its suppress exception (`suppress_event()`). The press, its repeats and its
release are all suppressed, so the window sees only the Ctrl press and release around them. With any other
modifiers (Ctrl+Shift+Space) or none, the key passes to the window untouched, and so does its release.

## The program's own keys

```mermaid
sequenceDiagram
    participant Delivery as Delivery worker
    participant Keys as keys.py functions
    participant Windows
    participant Hook as Hook filter
    participant Window as Focused window
    Delivery->>Keys: press_paste() or press_key(virtual key, count)
    Keys->>Windows: SendInput(all the key events), at once
    Windows->>Hook: each event, flagged LLKHF_INJECTED
    Note over Hook: injected: not taken
    Windows->>Window: the keys
    Keys-->>Delivery: returns, or raises OSError if Windows took fewer events
```

`press_paste` sends Shift+Insert, with Insert flagged as an extended key so it is not the number pad's 0; the text is
already on the clipboard (`windows-delivery.md`). `press_key` sends a virtual key (Backspace, Enter). One `SendInput`
call per job: Windows inserts the events together, never mixed with other input. Every event the program sends is
flagged as injected, so the hook never takes it, even an Insert pressed while Ctrl is held. When Windows takes fewer
events than sent, the function raises `OSError` with Windows' reason, or "Access is denied" when Windows set no error
code. Input into a window run as administrator is dropped without a word: `SendInput` still reports every event as
taken, with no error code, so nothing is reported. `press_key` also sends the key's scan code (`MapVirtualKeyW`), which
some console programs read instead of the virtual key.

## Health check: a hook Windows removed

```mermaid
sequenceDiagram
    participant User
    participant Windows
    participant Keys as Keys thread
    participant Hook as New hook (keys-hook thread)
    participant Core
    loop every 0.2 s until release
        Keys->>Windows: GetAsyncKeyState(recording key)
        alt up, and not pressed since the last poll, or held since the last poll
            Note over Keys: nothing new
        else a new press, and exactly its modifiers held
            Note over Keys: the hook would have taken it: the hook is gone
            Keys->>Keys: log a warning
            Keys->>Hook: stop the old listener, start a new one (key marked down if still held)
            Keys->>Core: KeyDown(), the one the hook missed
        end
    end
    User->>Windows: Space up
    Windows->>Hook: WM_KEYUP(space)
    Note over Hook: marked down: suppressed, and now up
```

Windows removes a hook that once answers too slowly, and says nothing. A key event the hook suppresses never
reaches Windows' key state, so while the hook works, `GetAsyncKeyState` never shows the recording key pressed with
exactly its modifiers. When it does (down now, or pressed and released between two polls), the hook is gone. The
check reads only; it sends no input, which would count as user activity and keep the screen from locking. The new
hook starts with the key marked down when it is still held, so the key's repeats and release go to no window and
give no second `KeyDown`. A press with other modifiers is passed on purpose and also reaches the key state, so it is
not counted; a fast tap whose modifiers are let go before the poll is missed. The poll keeps on the keys thread
whether the key was last seen down, so a held key counts once.

## Release

```mermaid
sequenceDiagram
    participant Supervisor
    participant Keys as WindowsKeys
    participant Hook as Hook thread
    Supervisor->>Keys: release()
    Note over Keys: under the listener lock: released, never installed again
    Keys->>Hook: stop(): the hook thread removes the hook and ends
```

`release` and the health check's new install share one lock, so an install can't come after a release. The lock
covers stopping the old listener, then the swap and start of the new one; waiting for the new hook to be ready
happens outside it, so a `release` from the main thread never waits for a new hook to be ready. It may wait while an install stops the old
hook thread and waits for it to end, which the install does before it resets the "key down" mark.
