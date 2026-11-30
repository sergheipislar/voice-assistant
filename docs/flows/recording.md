# Recording: from a key press to typed text

How a recording starts and stops, and how its text reaches the window that was focused when it stopped.
Every arrow into the core is a message on the inbox; every arrow out of it returns at once (AD-2). The core is
`assistant/core/`: `gestures.py`, `recording.py` and `text_delivery.py`, routed by `loop.py`.

## Hold Space to start

```mermaid
sequenceDiagram
    participant Keys
    participant Core
    participant Clock
    participant Microphone
    participant Listeners
    participant Delivery
    Keys->>Core: KeyDown(space)
    Core->>Clock: schedule("hold", now + hold_seconds)
    alt released before hold_seconds
        Keys->>Core: KeyUp(space)
        Core->>Clock: cancel("hold")
        Core->>Delivery: type_space()
    else held for hold_seconds
        Clock->>Core: TimerFired("hold")
        Core->>Microphone: start(n)
        alt the microphone opens
            Microphone->>Core: MicOpened(n)
            Core->>Listeners: RecordingStarted
            Core->>Clock: schedule("cap", now + recording_cap_seconds)
            Core->>Clock: schedule("silence", now + silence_stop_seconds)
        else the microphone can't open
            Microphone->>Core: MicFailed(n, reason)
            Core->>Listeners: Error(reason)
            Note over Core: idle again
        end
        Keys->>Core: KeyUp(space)
        Note over Core: the release of the hold does nothing
    end
```

Pause starts at once, with no hold timer. Pause pressed during a Space hold cancels the hold, so that Space
types nothing.

## Tap Space (or press Pause) to stop

```mermaid
sequenceDiagram
    participant Keys
    participant Core
    participant Clock
    participant Microphone
    participant Delivery
    participant Listeners
    Keys->>Core: KeyDown(space)
    Core->>Clock: cancel("silence"), cancel("cap")
    Core->>Microphone: stop(n)
    Core->>Delivery: read_focused_window(n)
    Core->>Listeners: RecordingStopped
    Keys->>Core: KeyUp(space)
    Note over Core: the release of the stopping tap does nothing
    Microphone->>Core: RecordingAudio(n, audio)
    Delivery->>Core: FocusedWindow(n, window)
```

The gestures are idle right after the stop, so a new recording can start while this one waits for Whisper.
A recording stopped before `MicOpened` has no audio: the core stops the microphone and drops it.

## Silence or the cap stops it

```mermaid
sequenceDiagram
    participant Microphone
    participant Core
    participant Clock
    participant Listeners
    loop about once a second while speaking
        Microphone->>Core: SpeechSecond(n)
        Core->>Clock: schedule("silence", now + silence_stop_seconds)
    end
    alt no speech for silence_stop_seconds
        Clock->>Core: TimerFired("silence")
        Note over Core: stops as a tap would
    else recording_cap_seconds since MicOpened
        Clock->>Core: TimerFired("cap")
        Note over Core: stops as a tap would
        Core->>Listeners: CutOff
    end
```

A stop cancels both timers, so a firing already on the inbox is stale and ignored (AD-7): two stop causes
stop the recording once. Microphone messages for any recording but the current one are ignored.

## Transcribe and type

```mermaid
sequenceDiagram
    participant Whisper
    participant Core
    participant Delivery
    participant Listeners
    Note over Core: recording n has its audio and window
    opt the model is still loading
        Core->>Listeners: ModelLoading
        Whisper->>Core: ModelLoaded (once)
    end
    Note over Core: recording n-1's result is in
    Core->>Whisper: transcribe(n, audio, "en")
    Core->>Listeners: Working
    alt Whisper fails
        Whisper->>Core: TranscriptionFailed(n, reason)
        Core->>Listeners: Error(reason)
    else text is empty
        Whisper->>Core: TextReady(n, "")
        Core->>Listeners: NothingHeard
    else text
        Whisper->>Core: TextReady(n, text)
        Core->>Delivery: deliver(job, window, text)
        Delivery->>Core: Delivered(job)
        Core->>Listeners: TextTyped(text)
    end
    Note over Core: recording n+1 goes to Whisper next
```

Stopped recordings wait in a line and go to Whisper one at a time, in order (AD-8). Job numbers count from 1,
separately from recording numbers.

## Window changed or typing failed

```mermaid
sequenceDiagram
    participant Core
    participant Delivery
    participant Listeners
    Core->>Delivery: deliver(job, window, text)
    alt another window has focus
        Delivery->>Core: WindowChanged(job)
        Core->>Delivery: copy(text)
        Core->>Listeners: CopiedWindowChanged(text)
    else typing failed
        Delivery->>Core: DeliveryFailed(job, reason)
        Core->>Delivery: copy(text)
        Core->>Listeners: CopiedTypingFailed(text)
    end
```
