"""Which monitor holds the pointer: the real X read on a private, invisible X server (Xvfb), and the choice between
monitors without one, since Xvfb shows a single monitor."""

from collections.abc import Iterator

import pytest
from x_server import needs_x_server, start_xvfb, xdotool

from assistant.adapters.shared.popup import MonitorArea
from assistant.adapters.ubuntu.monitors import monitor_holding, monitor_under_pointer

LEFT = MonitorArea(0, 0, 1920, 1080)
RIGHT = MonitorArea(1920, 0, 2560, 1440)


@pytest.fixture
def xvfb_display(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    xvfb, display_name = start_xvfb()
    monkeypatch.setenv("DISPLAY", display_name)
    yield
    xvfb.terminate()
    xvfb.wait()


@needs_x_server
def test_the_xvfb_screen_is_the_monitor_under_the_pointer(xvfb_display: None) -> None:
    xdotool("mousemove", "300", "200")

    monitor = monitor_under_pointer()

    assert (monitor.x, monitor.y) == (0, 0)
    assert monitor.width > 300
    assert monitor.height > 200


@pytest.mark.parametrize(
    ("x", "y", "expected_monitor"),
    [
        pytest.param(100, 100, LEFT, id="left"),
        pytest.param(2000, 1300, RIGHT, id="right"),
        pytest.param(1919, 1079, LEFT, id="left-bottom-right-corner"),
        pytest.param(1920, 0, RIGHT, id="right-top-left-corner"),
        pytest.param(100, 1300, LEFT, id="gap-below-the-smaller-monitor"),
    ],
)
def test_monitor_holding_the_pointer(x: int, y: int, expected_monitor: MonitorArea) -> None:
    assert monitor_holding(x, y, [LEFT, RIGHT]) == expected_monitor
