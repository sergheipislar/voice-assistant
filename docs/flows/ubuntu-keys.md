# Ubuntu keys: from a recording key press to `KeyDown`

How the Ubuntu keys module (`assistant/adapters/ubuntu/keys.py`) turns the recording key into inbox messages, and
how it injects the keys the program types (AD-4). It holds one connection to the X server, read by the keys thread.
The recording key is the `record_key` setting, `ctrl+space` by default: modifiers, then one X key name, joined by
`+`, in any case. Ctrl, Shift, Alt and Super map to `ControlMask`, `ShiftMask`, `Mod1Mask` and `Mod4Mask`
(Ubuntu's default modifier map). The key is grabbed with exactly the named modifiers, alone and with the Caps Lock
and Num Lock variants, so the same key with any other modifiers passes through to the window untouched. The grab
is asynchronous: a synchronous (freezing) grab would hide the release. A key name X doesn't know, or one no key on
this keyboard types, raises `InvalidSettingsError` when `UbuntuKeys` is created, and the program exits with code 2.

## Press the recording key

```mermaid
sequenceDiagram
    participant User
    participant X as X server
    participant Keys as Keys thread
    participant Core
    participant Window as Focused window
    User->>X: Ctrl down
    X->>Window: KeyPress(ctrl)
    User->>X: Space down
    X->>Keys: KeyPress(space), grabbed
    Keys->>X: ungrab_keyboard()
    Keys->>Core: KeyDown()
    User->>X: Space up
    X->>Keys: raw key release(space)
    X->>Window: KeyRelease(space), alone
    Note over Keys: the key is no longer down
    User->>X: Ctrl up
    X->>Window: KeyRelease(ctrl)
```

The press is reported on the grabbed core press, which the window never sees. Its release is not reported: the
XInput 2 raw release, which arrives whatever is grabbed, only marks the key as no longer down. Only Space is
grabbed, so the window also receives the Ctrl press and release around it, and a lone Space release; programs
do nothing with these.

## Hold the recording key, with auto-repeat

```mermaid
sequenceDiagram
    participant User
    participant X as X server
    participant Keys as Keys thread
    participant Core
    User->>X: Ctrl+Space down
    X->>Keys: KeyPress(space), grabbed
    Keys->>X: ungrab_keyboard()
    Keys->>Core: KeyDown()
    loop auto-repeat while held
        X->>Keys: KeyPress(space), grabbed
        Keys->>X: ungrab_keyboard()
        Note over Keys: the key is already down: dropped
    end
    User->>X: Space up
    X->>Keys: raw key release(space)
    Note over Keys: the key is no longer down
```

Raw events have no repeats, so one physical press gives exactly one `KeyDown`.

## The grab stays after the ungrab

```mermaid
sequenceDiagram
    participant User
    participant X as X server
    participant Keys as Keys thread
    participant Core
    User->>X: Ctrl+Space down
    X->>Keys: KeyPress(space), grabbed
    Keys->>X: ungrab_keyboard(), ignored by the server
    Keys->>Core: KeyDown()
    loop auto-repeat while held
        X->>Keys: KeyRelease(space) and KeyPress(space), same timestamp
        Keys->>X: ungrab_keyboard() again
        Note over Keys: an auto-repeat pair: dropped
    end
    User->>X: Space up
    X->>Keys: KeyRelease(space), no press with its timestamp after it
    Keys->>X: ungrab_keyboard() again
    Note over Keys: the key is no longer down
```

The X server sometimes ignores the ungrab after a grabbed press (cause unknown). A plain release can reach the
keys thread only while its grab is still active, so it is the sign: the thread sends the ungrab again, and takes
the release as the end of the press. The raw release of that key press does not arrive then. A key typed while
the grab is stuck goes to the keys thread and is lost.

## A key pressed while the recording key is down

```mermaid
sequenceDiagram
    participant User
    participant X as X server
    participant Keys as Keys thread
    participant Core
    participant Window as Focused window
    User->>X: a
    X->>Window: a
    User->>X: Ctrl+Space down
    X->>Keys: KeyPress(space), grabbed
    Keys->>X: ungrab_keyboard()
    Keys->>Core: KeyDown()
    User->>X: b down
    X->>Window: Ctrl+b
    User->>X: Space up
    X->>Keys: raw key release(space)
```

Because the keyboard grab ends right after the press, `b` reaches the window. A key pressed in the instant
between the press and the ungrab goes to the keys thread and is lost. Nothing else is grabbed, so ordinary
typing, Space included, never passes through the program.

## The program's own keys

```mermaid
sequenceDiagram
    participant Delivery as Delivery worker
    participant Keys as UbuntuKeys
    participant X as X server
    participant Window as Focused window
    Delivery->>Keys: type_text(text) or press_paste()
    Note over Keys: one injection at a time (lock)
    Keys->>X: ungrab the recording key (all lock variants), sync
    alt type_text(text)
        Keys->>X: xdotool type -- text, on its own connection
    else press_paste()
        Keys->>X: xdotool key shift+Insert, on its own connection
    end
    X->>Window: the key presses and releases
    Keys->>X: grab the recording key again, sync
    Keys-->>Delivery: returns: the keys are in
```

With the grab removed, the injected keys are never grabbed, so a space typed while Serghei holds Ctrl is not taken
for Ctrl+Space. The ungrab is synced before xdotool starts, because xdotool sends its keys on another connection.
The grab comes back even when xdotool fails; the failure then goes on to the delivery worker as
`CalledProcessError`.
