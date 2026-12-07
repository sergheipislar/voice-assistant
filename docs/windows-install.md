# Installing on the Windows work laptop

These steps install voice-assistant for the logged-in user only, with no administrator rights, so that it starts at
every login and comes back after a crash. The work network refuses Hugging Face (story 9), so the speech model is
copied by hand from the Ubuntu laptop instead of downloaded.

## 1. Install uv

uv installs Python 3.12 and every package of the project inside the user's own folders. If `uv --version` prints
`uv 0.11.28` or newer, go to step 2. Otherwise, in PowerShell:

```powershell
powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/0.11.28/install.ps1 | iex"
```

`-ExecutionPolicy ByPass` applies to that one command only. If the installer is blocked, `docs/windows-check.md`,
step 2, has the way by hand. Open a new PowerShell window afterwards, so the new `Path` applies.

## 2. Get the project and its packages

```powershell
git clone https://github.com/sergheipislar/voice-assistant.git
cd voice-assistant
uv sync --managed-python
```

A clone left from the machine check: `git switch master` and `git pull` in it, then `uv sync --managed-python`.

## 3. Choose the model and copy it by hand

The `whisper_model` setting picks the speech model: `large-v3` (the default, about 3 GB) or `large-v3-turbo` (about
1.6 GB). On this laptop `large-v3` takes about 10 to 11 s for a short sentence; `large-v3-turbo` is several times
faster, with accuracy close to it. For turbo, add this line to `%APPDATA%\voice-assistant\settings.toml`, creating
the file if it doesn't exist:

```toml
whisper_model = "large-v3-turbo"
```

On the Ubuntu laptop, in the project folder, download the chosen model if it isn't there yet (`large-v3` is), then
copy its folder without links and pack it. For turbo:

```bash
uv run hf download mobiuslabsgmbh/faster-whisper-large-v3-turbo
model=models--mobiuslabsgmbh--faster-whisper-large-v3-turbo
mkdir -p ~/model-copy/$model
cd ~/.cache/huggingface/hub/$model
cp -rL refs snapshots ~/model-copy/$model/
cd ~/model-copy && zip -r0 model-copy.zip $model
```

For `large-v3` the folder is `models--Systran--faster-whisper-large-v3`, and it needs no download.

Bring `model-copy.zip` to the work laptop and unpack it so that the model's folder sits inside
`%USERPROFILE%\.cache\huggingface\hub` (or inside the folder of the `model_folder` setting, if the settings file
sets one).

## 4. Set up start at login

In the project folder:

```powershell
uv run voice-assistant setup
```

It prints that the model is already downloaded, then writes `voice-assistant.lnk` in the Startup folder and starts
the program at once: after the model loads (a few seconds), Ctrl+Space starts and stops a recording. If it says the
download failed instead, the model is not where step 3 put it: it prints the folder it looked in.

Run it a second time: it says start at login is already set up, and starts nothing.

The program runs without a window. Its printed output and the restart wrapper's lines go to
`%LOCALAPPDATA%\voice-assistant\output.log`, beside the log `voice-assistant.log`.

## 5. Check it

1. **Login:** log off and on. Dictation works without opening anything.
2. **Crash:** in Task Manager, tab Details, end `python.exe` (the program; `pythonw.exe` is the wrapper). Within a
   few seconds dictation works again, and `output.log` has a line "starting it again".
3. **Stop by hand:** end `pythonw.exe` in Task Manager. The program ends with it, and Ctrl+Space no longer records.
   It starts again at the next login, or by running the shortcut in the Startup folder.
4. **Copilot:** open GitHub Copilot's command-line tool (`copilot`) in a terminal and click into its prompt. Record
   "explain this error", then record "`<name>`, send" (the name from the settings). The exact sentence appears in
   Copilot's prompt, and Copilot starts answering.

## Remove start at login

```powershell
uv run voice-assistant setup --remove-autostart
```

It deletes only the shortcut. A program still running keeps running until `pythonw.exe` is ended in Task Manager or
the user logs off.
