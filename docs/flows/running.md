# Running: start order, stopping, and setup

How the program starts, how every stop ends the process, and what `voice-assistant setup` does (AD-10, AD-12).
`assistant/main.py` holds the start order, and `assistant/adapters/shared/supervisor.py` the supervisor: the only
code that ends the process. Any thread, signal handler or exception hook only asks it to stop, with an exit code
and a reason. The supervisor keeps the requests on a queue, and the first one wins.

`main.py` picks the adapters by system when it is imported: the Windows ones (`assistant/adapters/windows/`) on
Windows, the Ubuntu ones otherwise. What differs comes together in `wire_system_adapters`: the keys module, the
delivery worker and their threads (Ubuntu also runs a clipboard thread). The settings file and the log folder are
`~/.config/voice-assistant/settings.toml` and `~/.local/state/voice-assistant/` on Ubuntu,
`%APPDATA%\voice-assistant\settings.toml` and `%LOCALAPPDATA%\voice-assistant\` on Windows.

Exit codes: `0` for Ctrl+C, the terminate signal (Ubuntu) and a lost display connection; `2`,
"don't restart", for a `CannotRunError` (invalid settings, an unknown recording key, a missing model, another copy
running, a recording key another program holds); `1` for any other exception in any thread, Tkinter callbacks
included.

## Start

```mermaid
sequenceDiagram
    participant Main as Main thread
    participant Supervisor
    participant Popup as Pop-up (Tkinter)
    participant Threads as Other threads
    participant Keys as Keys thread
    Main->>Supervisor: Supervisor(), install the thread exception hook
    Main->>Main: Ctrl+C and, on Ubuntu, the terminate signal ask for a stop with code 0
    Main->>Popup: Popup(supervisor), with default settings and the system's no-focus step
    Main->>Main: load_settings(), then logging
    Main->>Main: hold_single_copy_lock(): flock in $XDG_RUNTIME_DIR, or a named mutex on Windows
    Main->>Main: is_model_present(model_folder)
    Main->>Popup: listen(events, popup_position)
    Main->>Supervisor: release_keys_when_stopping(keys.release)
    Main->>Threads: start clock, core, delivery, clipboard (Ubuntu), microphone, Whisper (model loading), beeps
    Main->>Keys: start, last: grab the recording key, or install the keyboard hook on Windows
    Main->>Popup: run_forever()
```

A step that fails raises; `run()` catches the exception and asks the supervisor to stop with it, so the pop-up's
first tick ends the main loop and the stop below shows the reason. A failure after the threads start (the key grab
refused, the model failing to load) reaches the supervisor through the thread exception hook instead.

## Stop

```mermaid
sequenceDiagram
    participant Any as Any thread or signal
    participant Supervisor
    participant Popup as Pop-up (main thread)
    participant Keys
    Any->>Supervisor: request_stop(code, reason), or an exception through the hook
    Popup->>Supervisor: is_stop_requested(), every 100 ms tick
    Popup->>Popup: quit the main loop
    Popup->>Supervisor: stop(show_reason)
    Supervisor->>Keys: release(): ungrab or unhook, never again
    Supervisor->>Supervisor: log the reason and any traceback, print them to standard error
    alt exit code 1 or 2
        Supervisor->>Popup: show_reason(reason), for 3 s
    end
    Supervisor->>Supervisor: os._exit(code)
```

`os._exit` ends the process without waiting for any thread, dropping a recording in progress and text still
waiting to be typed. An injection running during `release` doesn't grab the key again when it ends. When the X
display connection closes, the keys thread asks for a stop with code 0; Tkinter may end the process first, with
code 1, which is harmless since the session is ending.

## Setup

Setup reads the settings for `model_folder`, gets the model, then writes the system's start-at-login entry. Each part
it finds already done is skipped. `--no-autostart` leaves out the entry.

```mermaid
sequenceDiagram
    participant User
    participant Setup as voice-assistant setup
    participant Hub as Hugging Face
    participant Entry as Start-at-login entry
    User->>Setup: voice-assistant setup
    Setup->>Setup: load_settings(), for model_folder
    alt model not in model_folder
        Setup->>Hub: snapshot_download(), with a progress bar
        alt the download fails
            Setup->>User: the reason, and where to copy the model by hand
            Setup->>Setup: exit code 1, no entry written
        end
    end
    alt not --no-autostart
        Setup->>Entry: install_autostart(), Ubuntu or Windows below
    end
```

A failed download (the work network refuses Hugging Face, story 9) prints the reason and says to copy the chosen
model's folder (such as `models--Systran--faster-whisper-large-v3`) by hand into `model_folder`; setup run again then
finds it.

### Ubuntu: a systemd user service

```mermaid
sequenceDiagram
    participant Setup as voice-assistant setup
    participant Systemd as systemctl --user
    alt the service is not already written, enabled and running
        Setup->>Setup: write ~/.config/systemd/user/voice-assistant.service, if it differs
        Setup->>Systemd: daemon-reload
        Setup->>Systemd: enable voice-assistant.service
        Setup->>Systemd: restart voice-assistant.service
    end
```

`voice-assistant setup --remove-autostart` only runs `systemctl --user disable --now`, deletes the service file
and runs `daemon-reload`. The service runs `bin/voice-assistant` of the Python environment that ran setup
(`sys.prefix`, normally the project's `.venv`), within the graphical session, and restarts it 3 s after a crash,
except after exit code 2 and after 3 starts in a minute.

### Windows: a Startup-folder shortcut and the restart wrapper

`assistant/adapters/windows/autostart.py` writes `voice-assistant.lnk` in
`%APPDATA%\Microsoft\Windows\Start Menu\Programs\Startup` through PowerShell's `WScript.Shell`. It runs the
`pythonw.exe` (Python without a console window) of the Python uv installed (`sys.base_prefix`), with the arguments

```text
"<assistant\adapters\windows\restart_wrapper.py>" "<Scripts\voice-assistant.exe>" "<%LOCALAPPDATA%\voice-assistant\output.log>"
```

Not the `pythonw.exe` in the project's `.venv`: uv makes it a copy of the `.venv`'s `python.exe`, which starts the
console `python.exe` and opens a console window. The installed Python doesn't see the project's environment, so the
wrapper is run as a file and uses only the standard library. `main.py` passes the last two paths, so the wrapper
knows no folders. A shortcut already there means "already set up", and
nothing is started; a new one is started at once with `os.startfile`. `--remove-autostart` deletes only the
shortcut and leaves a running program alone.

```mermaid
sequenceDiagram
    participant Login as Windows login (Startup folder)
    participant Wrapper as Restart wrapper (pythonw.exe)
    participant Job as Job object
    participant Program as voice-assistant.exe
    Login->>Wrapper: run the shortcut
    Wrapper->>Job: end_children_with_this_process(): a new job that ends all its processes when it closes
    loop until exit code 0 or 2, or the 3rd crash within 60 s
        Wrapper->>Program: run, with no console window, output appended to output.log
        Program-->>Wrapper: exit code
        Wrapper->>Wrapper: is_restart_wanted(exit code, earlier crash times, now)
        Wrapper->>Wrapper: a line in output.log for a restart, or for giving up
    end
```

The program starts again at once after a crash, with no delay. After the third crash within 60 s the wrapper ends;
the pop-up of that last crash is what shows. The programs the wrapper starts join its job by themselves, so ending
the wrapper (Task Manager) ends the program too, and ending only the program's `python.exe` is a crash the wrapper
restarts. At logoff Windows ends the wrapper and the program without asking them, and the supervisor never runs:
the keyboard hook ends with the process, and the next login starts both again.
