import queue
import sys

import pytest
from fakes import FakeClock, FakeDelivery, FakeListener, FakeMicrophone, FakeRecognizer, Post

from assistant.core.loop import CoreLoop
from assistant.core.messages import InboxMessage
from assistant.core.ports import Ports
from assistant.core.settings import Settings

collect_ignore: list[str] = []
# python-xlib and fcntl are on Linux only, and the start tests drive Ubuntu's adapters.
if sys.platform != "linux":
    collect_ignore += [
        "test_ubuntu_keys.py",
        "test_ubuntu_delivery.py",
        "test_ubuntu_clipboard.py",
        "test_ubuntu_monitors.py",
        "test_popup.py",
        "test_main.py",
        "test_autostart.py",
    ]
if sys.platform != "win32":
    collect_ignore += [
        "test_windows_keys.py",
        "test_windows_delivery.py",
        "test_windows_clipboard.py",
        "test_windows_popup.py",
        "test_windows_single_copy.py",
        "test_windows_main.py",
        "test_windows_autostart.py",
        "test_windows_restart_wrapper.py",
    ]


@pytest.fixture
def inbox() -> queue.Queue[InboxMessage]:
    return queue.Queue()


@pytest.fixture
def fake_clock(inbox: queue.Queue[InboxMessage]) -> FakeClock:
    return FakeClock(inbox)


@pytest.fixture
def fake_microphone() -> FakeMicrophone:
    return FakeMicrophone()


@pytest.fixture
def fake_recognizer() -> FakeRecognizer:
    return FakeRecognizer()


@pytest.fixture
def fake_delivery() -> FakeDelivery:
    return FakeDelivery()


@pytest.fixture
def settings() -> Settings:
    return Settings()


@pytest.fixture
def core_loop(
    inbox: queue.Queue[InboxMessage],
    settings: Settings,
    fake_clock: FakeClock,
    fake_microphone: FakeMicrophone,
    fake_recognizer: FakeRecognizer,
    fake_delivery: FakeDelivery,
) -> CoreLoop:
    ports = Ports(clock=fake_clock, microphone=fake_microphone, recognizer=fake_recognizer, delivery=fake_delivery)
    return CoreLoop(inbox, ports, settings)


@pytest.fixture
def listener(core_loop: CoreLoop) -> FakeListener:
    return FakeListener(core_loop.events.subscribe())


@pytest.fixture
def post(inbox: queue.Queue[InboxMessage], core_loop: CoreLoop) -> Post:
    """Puts messages on the inbox, then lets the core handle everything waiting there."""

    def post_and_handle(*messages: InboxMessage) -> None:
        for message in messages:
            inbox.put(message)
        core_loop.handle_waiting_messages()

    return post_and_handle
