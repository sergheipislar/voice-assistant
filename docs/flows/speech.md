# Speech: microphone, Whisper and beeps

How sound is recorded, recognized and announced by ear. These are the shared adapters in `assistant/adapters/shared/`:
`microphone.py`, `whisper.py` and `beeps.py`. Each runs on its own named thread and reaches the core only by
putting messages on the inbox (AD-2, AD-8). How the core uses these messages is in `recording.md`.

## A recording through the microphone

```mermaid
sequenceDiagram
    participant Core
    participant Microphone as Microphone thread
    participant PortAudio as PortAudio thread
    participant Silero as Silero detector
    Core->>Microphone: start(n)
    alt the stream opens (16 kHz mono, 0.1 s blocks)
        Microphone->>Core: MicOpened(n)
        loop every 0.1 s
            PortAudio->>Microphone: block of samples
            Microphone->>Core: LoudnessMeasured(n, root mean square of the block)
            opt the block completes a full second
                Microphone->>Silero: get_speech_timestamps(that second)
                opt Silero hears speech
                    Microphone->>Core: SpeechSecond(n)
                end
            end
        end
        Core->>Microphone: stop(n)
        Microphone->>PortAudio: close the stream
        Microphone->>Core: RecordingAudio(n, all the samples)
    else the stream won't open
        Microphone->>Core: MicFailed(n, reason)
        Note over Microphone: waits for the next start
    end
```

`start` and `stop` only put a request on the microphone's own queue, and the PortAudio callback only puts its
block there too, so the requests and the blocks are handled in order on the microphone thread. A silent second
posts nothing, but every block posts its loudness, for the pop-up's bars (`popup.md`). A recording that opened
never gets `MicFailed`: a stream that goes quiet (a headset unplugged) ends with the audio it got.
A block that arrives after the stop is dropped.

## Whisper: loading the model, then jobs

```mermaid
sequenceDiagram
    participant Core
    participant Whisper as Whisper thread
    participant Model as faster-whisper model
    Note over Whisper: started at wiring time
    Whisper->>Model: load the whisper_model setting (large-v3 or large-v3-turbo), int8, 8 threads, from the cache only
    Whisper->>Core: ModelLoaded
    loop each job, one at a time, in order
        Core->>Whisper: transcribe(n, audio, language)
        Whisper->>Model: transcribe(samples, vad_filter=True, language)
        alt recognition works
            Whisper->>Core: TextReady(n, trimmed text)
        else recognition raises
            Whisper->>Core: TranscriptionFailed(n, reason)
        end
    end
```

Jobs sent before the model has loaded wait in Whisper's queue. The core sends the next job only after the answer
to the previous one (AD-8). The model is never downloaded here: setup does that (story 8). `whisper_model` is
`large-v3` by default; `large-v3-turbo` is several times faster on a slow processor, with accuracy close to it
(story 11b).

## Beeps

```mermaid
sequenceDiagram
    participant Core
    participant Beeps as Beeps thread
    Core->>Beeps: RecordingStarted
    Beeps->>Beeps: play the start beep (880 Hz)
    Core->>Beeps: Working
    Note over Beeps: any other event: nothing
    Core->>Beeps: RecordingStopped
    Beeps->>Beeps: play the stop beep (440 Hz)
```

The beeps listener reads events from its own queue, subscribed at wiring time (AD-3). It plays through
`sounddevice.play`, which never touches the microphone's own input stream.
