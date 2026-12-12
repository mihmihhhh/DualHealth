import os
from pathlib import Path

import pytest

os.environ.setdefault("DSH_SILENT", "1")  # tests never play sounds on the computer

FIXTURES = Path(__file__).parent / "fixtures"


@pytest.fixture
def usb_idle_reports() -> list[bytes]:
    data = (FIXTURES / "usb_idle.bin").read_bytes()
    return [data[i : i + 64] for i in range(0, len(data), 64)]


@pytest.fixture
def fixture_bytes():
    return lambda name: (FIXTURES / name).read_bytes()
