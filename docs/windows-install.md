# Installing on the Windows work laptop

These steps install voice-assistant for the logged-in user only, with no administrator rights, so that it starts at
every login and comes back after a crash. The work network refuses Hugging Face (story 9), so the speech model is
copied by hand from the Ubuntu laptop instead of downloaded.

They are written for an agent (such as GitHub Copilot's command-line tool) on the Windows machine, working in a
PowerShell window. The agent runs what it can itself and asks Serghei only for what needs him: bringing the model
file, logging off and on, speaking, and pressing keys.

## Rules for the agent

- **No administrator rights.** Everything installs for this user only. If any step shows an administrator prompt
  (User Account Control) or says administrator rights are needed, cancel it, tell Serghei the exact message, and stop.
- **No change to the machine's security settings.** Never turn off or add exceptions to antivirus, Windows Defender,
  SmartScreen, AppLocker or firewall rules, and never change the PowerShell execution policy for the machine or the
  user. When security software blocks or warns about something, tell Serghei its exact text and stop.
- **Keep every error word for word.** When a step fails, show Serghei the exact error text before trying anything
  else.
- **Never edit, commit or push in this repository.** The only files the agent writes are the settings file in step 4
  and the unpacked model in step 3.
- **The logoff in step 6 ends your session.** Before it, tell Serghei which step comes next, so a new session can
  carry on from there.

## 1. Install uv

uv installs Python 3.12 and every package of the project inside the user's own folders. If `uv --version` prints
`uv 0.11.28` or newer, go to step 2. Otherwise:

```powershell
powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/0.11.28/install.ps1 | iex"
```

`-ExecutionPolicy ByPass` applies to that one command only. If the installer is blocked, `docs/windows-check.md`,
step 2, has the way by hand. Open a new PowerShell window afterwards, so the new `Path` applies.

## 2. Get the project and its packages

The work is on the branch `story-11b-whisper-model-setting` until it is merged into `master`. If there is no clone
yet, in the user's home folder:

```powershell
git clone https://github.com/sergheipislar/voice-assistant.git
cd voice-assistant
git switch story-11b-whisper-model-setting
uv sync --managed-python
```

A clone left from the machine check (story 9) is updated instead, in its folder:

```powershell
git fetch
git switch story-11b-whisper-model-setting
git pull
uv sync --managed-python
```

`git status` must show no changes of its own before `git switch`; if it does, show them to Serghei and stop.

## 3. Put the model in place

Serghei brings the model as `model-copy.zip`, made on the Ubuntu laptop (see "Making the model file" below). Ask him
where he saved it, then unpack it into the Hugging Face cache folder:

```powershell
$hub = "$env:USERPROFILE\.cache\huggingface\hub"
New-Item -ItemType Directory -Force $hub
Expand-Archive -Path "<path to model-copy.zip>" -DestinationPath $hub -Force
Get-ChildItem -Recurse "$hub\models--mobiuslabsgmbh--faster-whisper-large-v3-turbo\snapshots" -File |
    Select-Object Name, Length
```

The list must show `model.bin` (about 1.6 GB), `config.json`, `preprocessor_config.json`, `tokenizer.json` and
`vocabulary.json`. A machine-check copy of `large-v3` (`models--Systran--faster-whisper-large-v3`) may sit beside it;
leave it there.

## 4. Choose the model in the settings

The `whisper_model` setting picks the speech model: `large-v3` (the default, about 3 GB) or `large-v3-turbo` (about
1.6 GB), whose text-writing half is much smaller. On this laptop `large-v3` took about 10 to 11 s for a short
sentence (story 9). Detailed logging records how long each recording takes, so the two can be compared.

Add these lines to `%APPDATA%\voice-assistant\settings.toml`, creating the folder and the file if they don't exist,
and keeping any line already there:

```toml
whisper_model = "large-v3-turbo"
log_level = "DEBUG"
```

If the file already sets either of them, change that line instead of adding a second one: a setting written twice
stops the program.

## 5. Set up start at login

In the project folder:

```powershell
uv run voice-assistant setup
```

It prints "The model large-v3-turbo is already downloaded in …", then writes `voice-assistant.lnk` in the Startup
folder and starts the program at once. If it says the download failed instead, the model is not where step 3 put it:
it prints the folder it looked in.

Run it a second time: it says start at login is already set up, and starts nothing.

The program runs without a window. Its printed output and the restart wrapper's lines go to
`%LOCALAPPDATA%\voice-assistant\output.log`, beside the log `voice-assistant.log`. Wait about 20 seconds for the model
to load, then check that `output.log` ends with "Press ctrl+space to start recording".

## 6. Check it with Serghei

1. **No window:** ask Serghei whether any console window opened. None should.
2. **Dictation:** ask him to click into Notepad, press Ctrl+Space, say a sentence, and press Ctrl+Space again. A
   short pop-up shows at the bottom of the screen, and the sentence appears in Notepad after Whisper finishes.
3. **Speed:** read the end of `%LOCALAPPDATA%\voice-assistant\voice-assistant.log`. For the recording, the line
   "Processing audio with duration …" gives the length of the speech, and the time from "Processing segment at" to
   "recording 1 heard as" gives the recognition time. Report both to Serghei.
4. **Crash:** in Task Manager, tab Details, Serghei ends one of the `python.exe` processes (the program). Within a
   few seconds `output.log` has a line "starting it again", and dictation works again. `pythonw.exe` is the restart
   wrapper.
5. **Login:** Serghei logs off and on. Dictation works without opening anything, and no console window opens. This
   ends the agent's session.
6. **Copilot (the success test):** Serghei opens a new Copilot session in a terminal and clicks into its prompt. He
   records "explain this error", then records "`<name>`, send" (the name from the settings, "assistant" by default).
   The exact sentence appears in Copilot's prompt, and Copilot starts answering.

## Making the model file (on the Ubuntu laptop)

In the voice-assistant project folder, download turbo, copy its folder without links, and pack it:

```bash
uv run hf download mobiuslabsgmbh/faster-whisper-large-v3-turbo
model=models--mobiuslabsgmbh--faster-whisper-large-v3-turbo
mkdir -p ~/model-copy/$model
cd ~/.cache/huggingface/hub/$model
cp -rL refs snapshots ~/model-copy/$model/
cd ~/model-copy && zip -r0 model-copy.zip $model
```

For `large-v3` the folder is `models--Systran--faster-whisper-large-v3`, and it needs no download.

## Remove start at login

```powershell
uv run voice-assistant setup --remove-autostart
```

It deletes only the shortcut. A program still running keeps running until `pythonw.exe` is ended in Task Manager or
the user logs off.
