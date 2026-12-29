import sys
from pathlib import Path


a0_root = str(Path(__file__).resolve().parents[3])
while a0_root in sys.path:
    sys.path.remove(a0_root)
sys.path.insert(0, a0_root)


import pytest


@pytest.fixture(autouse=True)
def no_time_travel_snapshots():
    from plugins._time_travel.helpers import time_travel

    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(time_travel, "snapshots_enabled", lambda: False)
        yield
