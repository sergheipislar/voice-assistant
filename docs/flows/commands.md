# Commands: undo, send and switch language

How a recognized text becomes a command instead of typed text, and how each command runs (AD-5, AD-6). The core
parts are `assistant/core/commands.py` (matching), `command_runner.py` (running, with the undo record, the sent flag
and the language) and `text_delivery.py` (the line of recordings and the delivery jobs). How a recording reaches
Whisper is in `recording.md`; how the Ubuntu worker presses Backspace and Enter is in `ubuntu-delivery.md`.

## Matching

```mermaid
sequenceDiagram
    participant Whisper
    participant Delivery as TextDelivery
    participant Runner as CommandRunner
    participant Match as match_command
    Whisper->>Delivery: TextReady(n, "Assistant, switch language to Romanian.")
    Delivery->>Runner: match(text)
    Runner->>Match: text, [English table, current language's table]
    Note over Match: "assistant switch language to romanian"
    Match-->>Runner: SwitchLanguage("ro"), or None
    alt None
        Note over Delivery: typed as Whisper wrote it
    else a command
        Delivery->>Runner: run(command, window at stop)
    end
```

Both sides are normalized the same way: NFC, lowercase, Romanian ş and ţ (cedilla) as ș and ț, punctuation as
spaces, one space between words. The text must start with a name, as a whole word, and the rest must be exactly one
command phrase, or a switch phrase followed by one language name. Names, phrases and language names may come from
either table: the English one is always checked, so "Assistant, send." still works in Romanian. Anything else is
typed unchanged, such as "Assistant, open the browser." or "Send it now.".

The tables are the `[commands.<code>]` settings for `en ro es bg ru uk`, with defaults in `command_phrases.py`. A
language written in the file replaces that language's whole table.

## Undo

```mermaid
sequenceDiagram
    participant Delivery as TextDelivery
    participant Runner as CommandRunner
    participant Worker as Delivery worker
    participant Listeners
    Note over Runner: undo record: job, window, 12 characters
    Delivery->>Runner: run(Undo)
    alt no undo record
        Runner->>Listeners: UndoRefused("nothing to undo" or "already sent")
    else
        Runner-->>Delivery: PendingErase(window, 12)
        Delivery->>Worker: erase(job, window, 12)
        alt erased
            Worker->>Delivery: Delivered(job)
            Delivery->>Runner: erase_answered
            Runner->>Listeners: UndoDone
        else another window has focus
            Worker->>Delivery: WindowChanged(job)
            Delivery->>Runner: erase_answered
            Runner->>Listeners: UndoRefused("window changed")
        else xdotool failed
            Worker->>Delivery: DeliveryFailed(job, reason)
            Delivery->>Runner: erase_answered
            Runner->>Listeners: UndoRefused("typing failed")
        end
    end
```

The undo record is set when a text is typed (`Delivered` for a text job): its job number, its window and its length
in NFC code points. Undo erases only into that window, then clears the record, so there is one level of undo. A copy
(window changed or typing failed), a failed Backspace or Enter, and a send clear it too. A refused undo because the
window changed keeps it, so undo can be tried again from the right window. "Already sent" is told apart from
"nothing to undo" by the sent flag, set by a send that had typed text before it and cleared by the next typed or
copied text. A send with nothing typed before it leaves the flag as it was.

## Send

```mermaid
sequenceDiagram
    participant Delivery as TextDelivery
    participant Runner as CommandRunner
    participant Worker as Delivery worker
    participant Listeners
    Delivery->>Runner: run(Send, window at stop of the "send" recording)
    Runner-->>Delivery: PendingEnter(window)
    Delivery->>Worker: press_enter(job, window)
    alt pressed
        Worker->>Delivery: Delivered(job)
        Delivery->>Runner: enter_answered
        Runner->>Listeners: Sent
        Note over Runner: undo record cleared, sent flag set if there was one
    else another window has focus
        Worker->>Delivery: WindowChanged(job)
        Delivery->>Runner: enter_answered
        Runner->>Listeners: SendRefused("window changed")
        Note over Runner: undo record and sent flag unchanged
    else xdotool failed
        Worker->>Delivery: DeliveryFailed(job, reason)
        Delivery->>Runner: enter_answered
        Runner->>Listeners: SendRefused("typing failed")
        Note over Runner: undo record cleared
    end
```

Enter goes to the window focused when the "send" recording stopped, whether or not text was typed before.

## Switch language

```mermaid
sequenceDiagram
    participant Delivery as TextDelivery
    participant Runner as CommandRunner
    participant Whisper
    participant Listeners
    Delivery->>Runner: run(SwitchLanguage("ro"))
    Note over Runner: language = "ro"
    Runner->>Listeners: LanguageChanged("ro")
    Note over Delivery: the next recording goes on at once
    Delivery->>Whisper: transcribe(n+1, audio, "ro")
```

The language starts as `en` at every run and is never saved. It is chosen when a recording is sent to Whisper, so
it applies from the very next one. After the switch, the current language's table is checked beside the English one.

## One recording at a time, up to its delivery

A recording goes to Whisper only after the previous one has fully finished: its text typed or copied, its Backspaces
or its Enter answered, or its command done at once (a switch, a refused undo). So an "undo that" said while a long
text is still being typed waits for that text's `Delivered`, and then erases all of it.
