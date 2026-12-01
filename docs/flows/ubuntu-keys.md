# Ubuntu keys: from a key press to `KeyDown` and `KeyUp`

How the Ubuntu keys module (`assistant/adapters/ubuntu/keys.py`) turns Space and Pause into inbox messages, and
how it injects the keys the program types (AD-4). It holds one connection to the X server, read by the keys thread.
Space and Pause are grabbed with no modifier and with the Caps Lock and Num Lock variants, so Ctrl, Alt, Super
or Shift with them passes through to the window untouched. The grab is asynchronous: a synchronous (freezing)
grab would hide the Space release.

## Tap Space

```mermaid
sequenceDiagram
    participant User
    participant X as X server
    participant Keys as Keys thread
    participant Core
    participant Window as Focused window
    User->>X: Space down
    X->>Keys: KeyPress(space), grabbed
    Keys->>X: ungrab_keyboard()
    Keys->>Core: KeyDown(space)
    User->>X: Space up
    X->>Keys: raw key release(space)
    X->>Window: KeyRelease(space), alone
    Keys->>Core: KeyUp(space)
```

The press is reported on the grabbed core press, which the window never sees. The release is reported on the
XInput 2 raw release, which arrives whatever is grabbed, and only after a reported press. The window gets a
lone Space release, which programs ignore. Pause goes the same way.

## Hold Space, with auto-repeat

```mermaid
sequenceDiagram
    participant User
    participant X as X server
    participant Keys as Keys thread
    participant Core
    User->>X: Space down
    X->>Keys: KeyPress(space), grabbed
    Keys->>X: ungrab_keyboard()
    Keys->>Core: KeyDown(space)
    loop auto-repeat while held
        X->>Keys: KeyPress(space), grabbed
        Keys->>X: ungrab_keyboard()
        Note over Keys: Space is already down: dropped
    end
    User->>X: Space up
    X->>Keys: raw key release(space)
    Keys->>Core: KeyUp(space)
```

Raw events have no repeats, so one physical press gives exactly one `KeyDown` and one `KeyUp`.

## The grab stays after the ungrab

```mermaid
sequenceDiagram
    participant User
    participant X as X server
    participant Keys as Keys thread
    participant Core
    User->>X: Space down
    X->>Keys: KeyPress(space), grabbed
    Keys->>X: ungrab_keyboard(), ignored by the server
    Keys->>Core: KeyDown(space)
    loop auto-repeat while held
        X->>Keys: KeyRelease(space) and KeyPress(space), same timestamp
        Keys->>X: ungrab_keyboard() again
        Note over Keys: an auto-repeat pair: dropped
    end
    User->>X: Space up
    X->>Keys: KeyRelease(space), no press with its timestamp after it
    Keys->>X: ungrab_keyboard() again
    Keys->>Core: KeyUp(space)
```

The X server sometimes ignores the ungrab after a grabbed press (cause unknown). A plain release can reach the
keys thread only while its grab is still active, so it is the sign: the thread sends the ungrab again, and
reports the release as the key's `KeyUp`. The raw release of that key press does not arrive then, and a release
is only ever reported for a key whose press was reported and not yet released, so there is never a second
`KeyUp`. A key typed while the grab is stuck goes to the keys thread and is lost.

## A key pressed while Space is down

```mermaid
sequenceDiagram
    participant User
    participant X as X server
    participant Keys as Keys thread
    participant Core
    participant Window as Focused window
    User->>X: a
    X->>Window: a
    User->>X: Space down
    X->>Keys: KeyPress(space), grabbed
    Keys->>X: ungrab_keyboard()
    Keys->>Core: KeyDown(space)
    User->>X: b down
    X->>Window: b
    User->>X: Space up
    X->>Keys: raw key release(space)
    Keys->>Core: KeyUp(space)
    Note over Core: a tap: type_space() goes to delivery
```

Because the keyboard grab ends right after the Space press, `b` reaches the window. The space that tap stands
for is typed only after Space is released, so on Ubuntu it lands after `b`: fast rollover can reorder a space
and the next letter. A key pressed in the instant between the Space press and the ungrab goes to the keys
thread and is lost.

## The program's own keys

```mermaid
sequenceDiagram
    participant Delivery as Delivery worker
    participant Keys as UbuntuKeys
    participant X as X server
    participant Window as Focused window
    Delivery->>Keys: type_space(), type_text(text) or press_paste()
    Note over Keys: one injection at a time (lock)
    Keys->>X: ungrab Space (all lock variants), sync
    alt type_space()
        Keys->>X: XTEST Space press and release
    else type_text(text)
        Keys->>X: xdotool type -- text, on its own connection
    else press_paste()
        Keys->>X: xdotool key shift+Insert, on its own connection
    end
    X->>Window: the key presses and releases
    Keys->>X: grab Space again, sync
    Keys-->>Delivery: returns: the keys are in
```

The injected presses are not grabbed, so the keys thread never sees them. Their raw releases do arrive, and are
ignored because no Space press was reported before them. The ungrab is synced before xdotool starts, because
xdotool sends its keys on another connection. The grab comes back even when xdotool fails; the failure then
goes on to the delivery worker as `CalledProcessError`.
