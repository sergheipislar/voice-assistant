# Windows machine check

Before the Windows parts are built (stories 10 and 11), this check finds out whether this Windows machine lets
voice-assistant install and run: Python and Whisper installed per user, the speech model `large-v3` fast enough, a
program kept running in the background from the Startup folder, a keyboard hook that sees keys and blocks the
recording key, and typing any letter with Windows' Unicode key input.

These steps are written for an agent (such as Claude Code) on the Windows machine, working in a clone of this
repository on the branch `story-9-windows-check`. The agent runs what it can itself and asks Serghei only for what
needs him: reading sentences aloud, pressing keys, logging off and on. At the end it prints one report, which Serghei
pastes back on the Ubuntu laptop.

## Rules for the agent

- **No administrator rights.** Everything installs for this user only. If any step shows an administrator prompt
  (User Account Control) or says administrator rights are needed, cancel it, write down the exact message, mark the
  step as failed and go on with the next step that does not depend on it.
- **No change to the machine's security settings.** Never turn off or add exceptions to antivirus, Windows Defender,
  SmartScreen, AppLocker or firewall rules, and never change the PowerShell execution policy for the machine or the
  user. When security software blocks or warns about something, write down its exact text and carry on.
- **Keep every error word for word.** For each failed step, copy the exact error text into the results file. Only
  replace the user name in folder paths with `<user>`.
- **Results stay out of the repository.** Write them only to `%USERPROFILE%\voice-assistant-check\results.md`.
  Never commit, push or open a pull request in this repository, and never edit its files.
- **The logoff in step 4 ends your session.** Write each result to the results file as soon as you have it, so a new
  session can carry on from the file.
- **Interactive scripts run in Serghei's own window.** The scripts in steps 5 and 6 wait for Enter key presses,
  which your command tool can't give. Give Serghei the exact commands to run in a PowerShell window he opens himself,
  and ask him to paste the printed report back to you.

## Step 1: start the results file

In PowerShell:

```powershell
New-Item -ItemType Directory -Force "$env:USERPROFILE\voice-assistant-check"
```

Create `%USERPROFILE%\voice-assistant-check\results.md` with the date and one heading per step below. If the file
already exists, a session before you started the check: read it and carry on from the first step without a result.
If step 4 is marked as waiting for the logoff, carry on at step 4, item 3.

## Step 2: install uv

uv is the tool that installs Python 3.12 (with Tkinter) and every package of the project, all inside the user's own
folders. The project uses version 0.11.28.

1. Check whether uv is already there: `uv --version`. If it prints `uv 0.11.28` or newer, go to step 3.
2. Install it with the official installer, for this user only:

   ```powershell
   powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/0.11.28/install.ps1 | iex"
   ```

   `-ExecutionPolicy ByPass` applies only to that one command; it changes no setting.
3. If the installer is blocked, install by hand: download
   `https://github.com/astral-sh/uv/releases/download/0.11.28/uv-x86_64-pc-windows-msvc.zip` (for an ARM processor:
   `uv-aarch64-pc-windows-msvc.zip`), unpack `uv.exe` into `%USERPROFILE%\.local\bin`, and add that folder to the
   user's `Path` (Settings, "Edit environment variables for your account"; no administrator rights needed).
4. Open a new PowerShell window so the new `Path` applies, and run `uv --version`.

Record: pass or fail, the uv version, which way it was installed, and the exact error of any blocked way.

## Step 3: get the project and install its packages

1. If you are not already in a clone of this repository, get it:
   - with git: `git clone -b story-9-windows-check https://github.com/sergheipislar/voice-assistant.git`
   - without git: download
     `https://github.com/sergheipislar/voice-assistant/archive/refs/heads/story-9-windows-check.zip` and unpack it.
   If you already are in a clone, run `git fetch`, `git switch story-9-windows-check`, then `git pull`.
2. In the project folder, run:

   ```powershell
   uv sync --managed-python
   ```

   This downloads Python 3.12 and the packages (faster-whisper, ctranslate2, onnxruntime and others) into the user's
   folders and the project's `.venv` folder.
3. If it fails with a certificate or SSL error, the network probably inspects secure connections. Try once more with
   `$env:UV_NATIVE_TLS = "1"` set in the same window, which makes uv trust the certificates Windows already trusts.
   Record both errors.

Record: pass or fail, and the exact error text on fail. If `uv sync` fails, still run the script in step 5: it
reports the machine and which packages import even with a partial install.

## Step 4: background program from the Startup folder (Serghei logs off and on)

The real program will start at login from a shortcut in the user's Startup folder, running `pythonw.exe` (Python
without a console window). This step checks that such a program keeps running and is not stopped by security
software. It writes a line with the time into a file every minute.

Create the program and the shortcut. In PowerShell, in the project folder (the closing `'@` must stay at the start
of its line):

```powershell
$checkFolder = "$env:USERPROFILE\voice-assistant-check"
Remove-Item "$checkFolder\heartbeat.log" -ErrorAction SilentlyContinue
Set-Content "$checkFolder\heartbeat.py" @'
import datetime
import pathlib
import time

heartbeat_file = pathlib.Path(__file__).with_name("heartbeat.log")
while True:
    with heartbeat_file.open("a") as log:
        log.write(f"{datetime.datetime.now():%Y-%m-%d %H:%M:%S}\n")
    time.sleep(60)
'@
$shell = New-Object -ComObject WScript.Shell
$shortcut = $shell.CreateShortcut("$([Environment]::GetFolderPath('Startup'))\voice-assistant-check.lnk")
$shortcut.TargetPath = "$PWD\.venv\Scripts\pythonw.exe"
$shortcut.Arguments = "`"$checkFolder\heartbeat.py`""
$shortcut.Save()
```

If `uv sync` failed and there is no `.venv` folder, use the `pythonw.exe` beside uv's own Python 3.12 instead: in
the block above, replace the `$shortcut.TargetPath` line with

```powershell
$shortcut.TargetPath = Join-Path (Split-Path (uv python find --managed-python 3.12)) "pythonw.exe"
```

If there is no Python at all, mark step 4 as not run.

Then:

1. Write in the results file that step 4 is waiting for the logoff, and that the shortcut is at
   `voice-assistant-check.lnk` in the Startup folder.
2. Ask Serghei to log off and log on again (not only lock the screen), then start a new agent session in this
   project folder and tell it to carry on with `docs/windows-check.md`. Ask him to keep the machine plugged in and
   awake for the next 30 minutes, since sleep pauses the program too. Steps 5 and 6 run while the background
   program keeps writing.
3. After login, check at once that it started: `Get-Content "$env:USERPROFILE\voice-assistant-check\heartbeat.log"`
   shows a line from the login time. If the file is missing, ask Serghei whether Windows showed a message (a blocked
   app, a security warning) and record its exact text.

The result is read in step 7, at least 30 minutes after login.

## Step 5: machine, packages, model and speed (Serghei reads two sentences)

The script `scripts/windows_check.py` reports:

1. the machine: Windows version, processor, logical processors, memory;
2. whether each package imports: faster-whisper, ctranslate2, onnxruntime, av, sounddevice and tkinter, and whether
   a Tkinter window opens;
3. the model: if `large-v3` is not in the model folder yet (`%USERPROFILE%\.cache\huggingface\hub` by default), it
   downloads it, about 3 GB, with a progress bar;
4. the speed: Serghei reads one English and one Romanian sentence into the microphone. It records the model load
   time, and for each sentence the audio length, the time to turn it into text (the first, cold run and the
   second, warm run, as in the running program), and the text it heard.

Ask Serghei to open his own PowerShell window in the project folder, run the command below, follow its prompts and
paste back everything after the line `== voice-assistant machine check ==`:

```powershell
uv run python scripts\windows_check.py
```

If `uv sync` failed in step 3, the command is `uv run --no-sync python scripts\windows_check.py` instead.

What the failures usually mean, to note beside them:

- **faster_whisper, ctranslate2 or onnxruntime fail to import** with a "DLL load failed" error: the Microsoft Visual
  C++ runtime is missing. Do not install it (it needs administrator rights); record the error.
- **The model download fails** (huggingface.co unreachable or blocked): the model can be copied from the Ubuntu
  laptop instead. On the laptop, copy the folder without its links:

  ```bash
  mkdir -p ~/model-copy/models--Systran--faster-whisper-large-v3
  cd ~/.cache/huggingface/hub/models--Systran--faster-whisper-large-v3
  cp -rL refs snapshots ~/model-copy/models--Systran--faster-whisper-large-v3/
  ```

  Then put the folder `models--Systran--faster-whisper-large-v3` into `%USERPROFILE%\.cache\huggingface\hub` on this
  machine, and run the script again. Record that the download was blocked and the model was copied.
- **The microphone fails**: record the error, and ask Serghei whether Windows' privacy settings allow desktop apps
  to use the microphone (Settings, Privacy and security, Microphone). He may turn that on for himself if he wants;
  you don't.

Record the pasted report in the results file.

## Step 6: keyboard hook, blocking the recording key, typing any letter (Serghei presses keys)

The real program sees the recording key (Ctrl+Space) through a keyboard hook, keeps it from the focused window, and
types text with Windows' Unicode key input. The script `scripts/windows_keys_check.py` checks the three parts:

- (a) the hook sees key presses: it counts them until Esc;
- (b) the hook blocks Ctrl+Space: while it runs, Ctrl+Space pressed in Notepad must not reach Notepad;
- (c) Unicode key input (`SendInput` with the Unicode flag) types `ș ț ă привет` exactly, whatever the keyboard
  layout, into Notepad and then into GitHub Copilot's command-line tool running in a terminal.

pynput is borrowed for the hook for this run only, not added to the project.

Each part starts from an empty Notepad document (Ctrl+N), so text from an earlier part doesn't mix in: ask Serghei
to start one before the try below, before (b) and before (c), and to clear Copilot's prompt line before (c).

Before the script, ask Serghei to open Notepad and, in a terminal, GitHub Copilot's command-line tool (`copilot`). Then
ask him to try in Notepad, with no script running: type `a`, press Ctrl+Space 3 times, type `b`. Record whether a
space or anything else appeared between `a` and `b`: if nothing appears even now, part (b) can only be judged by the
script's blocked count.

Then he runs, in his own PowerShell window in the project folder:

```powershell
uv run --with pynput==1.8.2 python scripts\windows_keys_check.py
```

If `uv sync` failed in step 3, `uv run` would try it again first and fail; the command is then
`uv run --no-project --python 3.12 --with pynput==1.8.2 python scripts\windows_keys_check.py`.

He follows the prompts and pastes back the lines after `== voice-assistant keys check ==`. Ask him also, for (b),
what Notepad shows between `a` and `b`, and for (c), exactly what text arrived in Notepad and in Copilot's
command-line tool. Each part passes when:

- (a) the count is 20 of 20;
- (b) 3 of 3 presses were blocked and Notepad shows `ab` with nothing between;
- (c) all key events were sent and `ș ț ă привет` arrived exactly in both.

If security software warned about the script (a keyboard hook can look like a key logger to it), record the exact
warning.

## Step 7: read the background result and clean up

1. At least 30 minutes after login, read the heartbeat file and record its first line, last line and number of
   lines:

   ```powershell
   $heartbeatLines = @(Get-Content "$env:USERPROFILE\voice-assistant-check\heartbeat.log")
   $heartbeatLines[0]; $heartbeatLines[-1]; $heartbeatLines.Count
   ```

   Pass means a line for every minute from the login until now, with no gap of more than 2 minutes. Look through
   the lines for gaps and record each one. A gap is not a fail if it matches a time the machine slept: ask Serghei.
2. Record whether the background program is still running, then remove the shortcut and stop it:

   ```powershell
   $heartbeatProcesses = Get-CimInstance Win32_Process -Filter "Name = 'pythonw.exe'" |
       Where-Object CommandLine -like "*heartbeat.py*"
   $heartbeatProcesses | Select-Object ProcessId, CreationDate, CommandLine | Format-List
   Remove-Item "$([Environment]::GetFolderPath('Startup'))\voice-assistant-check.lnk"
   $heartbeatProcesses | ForEach-Object { Stop-Process -Id $_.ProcessId }
   ```

   Pass needs at least one such process before stopping it. Record how many there were: a `pythonw.exe` from the
   project's `.venv` is a small launcher that starts uv's Python, so one running program shows as two processes.

The model, uv and the project folder stay: stories 10 and 11 need them.

## Step 8: print the report

Print the report below, filled in from the results file, as one block of text Serghei can copy. Write "pass" or
"FAIL" for each line, and the exact error text under every FAIL. Leave out names, user names and folder paths that
show who or where the machine belongs to.

```text
== voice-assistant Windows check, <date> ==
1 machine
  <the machine lines of the script report: system, processor, logical processors, memory, python>
2 installing
  uv: <pass or FAIL>, version <...>, installed by <installer or zip>
  uv sync: <pass or FAIL>
  <the import and tkinter lines of the script report>
3 model: <pass or FAIL>, <downloaded, or copied from the laptop because ...>
4 timing
  <the model load, timing and heard lines of the script report>
5 background: <pass or FAIL>, <first time> to <last time>, <number> lines, gaps: <none, or each gap and whether
  the machine slept>, still running: <number of processes>
6 keys
  (a) key presses seen: <number> of 20: <pass or FAIL>
  (b) Ctrl+Space blocked: <number> of 3, Notepad showed "<text>" (without the hook: "<text>"): <pass or FAIL>
  (c) Notepad: <sent ... of ... key events>, arrived "<text>": <pass or FAIL>
  (c) Copilot command-line tool: <sent ... of ... key events>, arrived "<text>": <pass or FAIL>
notes: <security warnings, blocked prompts, anything else Serghei mentioned>
```

## The timing comparison on Ubuntu

The same script runs on the Ubuntu laptop, so the Windows timing sits beside Ubuntu's. The running voice-assistant
service holds its own copy of the model and uses the processor, so stop it for the run. In the project folder:

```bash
systemctl --user stop voice-assistant
uv run python scripts/windows_check.py
systemctl --user start voice-assistant
```

Serghei reads the same two sentences as on Windows and keeps the printed report beside the Windows one.
