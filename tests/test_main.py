import subprocess
import sys
from pathlib import Path

RUN_MAIN = "from assistant.main import main; main()"


def test_invalid_settings_stop_the_start_with_exit_code_2(tmp_path: Path) -> None:
    settings_folder = tmp_path / ".config" / "voice-assistant"
    settings_folder.mkdir(parents=True)
    (settings_folder / "settings.toml").write_text('log_levl = "DEBUG"\n')

    finished = subprocess.run(
        [sys.executable, "-c", RUN_MAIN], env={"HOME": str(tmp_path)}, capture_output=True, text=True, timeout=30
    )

    assert finished.returncode == 2
    assert "log_levl" in finished.stderr
    assert not (tmp_path / ".local" / "state" / "voice-assistant").exists()
