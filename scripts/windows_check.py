"""Step 5 of docs/windows-check.md (checks 1 to 4 of story 9): the machine, the installed packages, the speech model
and how long it takes, printed as one plain report. Runs on Ubuntu too, for the timing comparison.

Everything beyond the standard library is imported inside the checks, so a failed install still gives a report."""

import ctypes
import importlib
import os
import platform
import sys
import time
from collections.abc import Callable
from functools import partial
from pathlib import Path
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    import numpy as np
    from faster_whisper import WhisperModel

PACKAGES = ["faster_whisper", "ctranslate2", "onnxruntime", "av", "sounddevice", "tkinter"]
SENTENCES = {
    "en": "Today I wrote a short message and sent it to my colleagues before lunch.",
    "ro": "Astăzi am scris un mesaj scurt și l-am trimis colegilor mei înainte de prânz.",
}
# The spine's Stack: int8, 8 processor threads; the model is the `whisper_model` setting.
COMPUTE_TYPE = "int8"
CPU_THREADS = 8


class MemoryStatus(ctypes.Structure):
    # Windows' MEMORYSTATUSEX; only the total is read, the six sizes after it are kept as one array.
    _fields_ = [
        ("length", ctypes.c_ulong),
        ("memory_load", ctypes.c_ulong),
        ("total_physical", ctypes.c_ulonglong),
        ("other_sizes", ctypes.c_ulonglong * 6),
    ]


def memory_gigabytes() -> float:
    if sys.platform == "win32":
        status = MemoryStatus(length=ctypes.sizeof(MemoryStatus))
        ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(status))
        return float(status.total_physical) / 2**30
    return os.sysconf("SC_PAGE_SIZE") * os.sysconf("SC_PHYS_PAGES") / 2**30


def processor_name() -> str:
    # platform.processor() gives only the family and model numbers on Windows, and "x86_64" on Ubuntu.
    if sys.platform == "win32":
        import winreg

        processor_key_path = r"HARDWARE\DESCRIPTION\System\CentralProcessor\0"
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, processor_key_path) as processor_key:
            return str(winreg.QueryValueEx(processor_key, "ProcessorNameString")[0]).strip()
    cpu_lines = Path("/proc/cpuinfo").read_text().splitlines()
    model_lines = [line for line in cpu_lines if line.startswith("model name")]
    return model_lines[0].split(":", 1)[1].strip()


def describe_machine(report: list[str]) -> None:
    report.append(f"system: {platform.platform()} ({platform.machine()})")
    report.append(f"python: {sys.version.split()[0]}")
    report.append(f"logical processors: {os.cpu_count()}")
    report.append(f"memory: {memory_gigabytes():.1f} GB")
    report.append(f"processor: {processor_name()}")


def check_import(package: str, report: list[str]) -> None:
    importlib.import_module(package)
    report.append(f"import {package}: pass")


def check_tkinter_window(report: list[str]) -> None:
    import tkinter

    # The import alone does not show whether Tcl/Tk finds its library files.
    tkinter.Tk().destroy()
    report.append("tkinter window: pass")


def settings_path() -> Path:
    """The settings file `main.py` reads, built here so the check doesn't load every adapter."""
    if sys.platform == "win32":
        return Path(os.environ["APPDATA"]) / "voice-assistant" / "settings.toml"
    return Path.home() / ".config" / "voice-assistant" / "settings.toml"


def check_model(report: list[str]) -> None:
    from assistant.adapters.shared.settings_file import load_settings
    from assistant.adapters.shared.whisper import download_model, is_model_present

    settings = load_settings(settings_path())
    if is_model_present(settings.model_folder, settings.whisper_model):
        report.append(f"model {settings.whisper_model}: pass, already downloaded")
        return
    started = time.perf_counter()
    download_model(settings.model_folder, settings.whisper_model)
    report.append(f"model {settings.whisper_model}: pass, downloaded in {time.perf_counter() - started:.0f} s")


def check_timing(report: list[str]) -> None:
    from faster_whisper import WhisperModel

    from assistant.adapters.shared.settings_file import load_settings

    settings = load_settings(settings_path())
    model_folder = settings.model_folder.expanduser()
    started = time.perf_counter()
    model = WhisperModel(
        settings.whisper_model,
        compute_type=COMPUTE_TYPE,
        cpu_threads=CPU_THREADS,
        download_root=str(model_folder),
        local_files_only=True,
    )
    load_seconds = time.perf_counter() - started
    report.append(f"model load: {load_seconds:.1f} s ({settings.whisper_model}, {COMPUTE_TYPE}, {CPU_THREADS} threads)")
    report.append(describe_microphone())
    for language, sentence in SENTENCES.items():
        report += time_one_sentence(model, language, sentence)


def describe_microphone() -> str:
    import sounddevice as sd

    microphone = sd.query_devices(kind="input")
    host_api = sd.query_hostapis(microphone["hostapi"])
    return f"microphone: {microphone['name']} ({host_api['name']})"


def time_one_sentence(model: "WhisperModel", language: str, sentence: str) -> list[str]:
    from assistant.adapters.shared.microphone import SAMPLE_RATE

    print(f"\nRead this sentence aloud ({language}):\n    {sentence}")
    input("Press Enter to start recording. ")
    samples = record_until_enter()
    audio_seconds = len(samples) / SAMPLE_RATE
    # The first run warms the model up; the second is the time a recording takes in the running program.
    cold_seconds, _ = timed_transcribe(model, samples, language)
    warm_seconds, heard_text = timed_transcribe(model, samples, language)
    return [
        f"timing {language}: audio {audio_seconds:.1f} s, cold transcribe {cold_seconds:.1f} s, "
        f"warm transcribe {warm_seconds:.1f} s",
        f"heard {language}: {heard_text}",
    ]


def record_until_enter() -> "np.ndarray[Any, Any]":
    import numpy as np
    import sounddevice as sd

    from assistant.adapters.shared.microphone import SAMPLE_RATE

    blocks: list[np.ndarray[Any, Any]] = []
    # Runs on PortAudio's own thread, and only appends.
    with sd.InputStream(
        samplerate=SAMPLE_RATE,
        channels=1,
        dtype="float32",
        callback=lambda block, *_: blocks.append(block[:, 0].copy()),
    ):
        input("Recording: read the sentence, then press Enter to stop. ")
    if not blocks:
        raise RuntimeError("the microphone gave no audio")
    return np.concatenate(blocks)


def timed_transcribe(model: "WhisperModel", samples: "np.ndarray[Any, Any]", language: str) -> tuple[float, str]:
    started = time.perf_counter()
    # The same options as the Whisper adapter's `_answer`.
    segments, _ = model.transcribe(samples, vad_filter=True, language=language)
    heard_text = "".join(segment.text for segment in segments).strip()
    return time.perf_counter() - started, heard_text


def run_check(name: str, check: Callable[[list[str]], None], report: list[str]) -> bool:
    """Runs `check`, which adds its lines to `report` as it measures them, so a failure keeps the lines before it."""
    try:
        check(report)
    except Exception as error:
        report.append(f"{name}: FAIL, {type(error).__name__}: {error}")
        return False
    return True


def main() -> None:
    report = ["== voice-assistant machine check =="]
    run_check("machine", describe_machine, report)
    imported_packages = set()
    for package in PACKAGES:
        if run_check(f"import {package}", partial(check_import, package), report):
            imported_packages.add(package)
    run_check("tkinter window", check_tkinter_window, report)
    # The model needs faster-whisper; the timing needs the model and the microphone.
    has_model = "faster_whisper" in imported_packages and run_check("model", check_model, report)
    if has_model and "sounddevice" in imported_packages:
        run_check("timing", check_timing, report)
    print("\n" + "\n".join(report))


if __name__ == "__main__":
    main()
