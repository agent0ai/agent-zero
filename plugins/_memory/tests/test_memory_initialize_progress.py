from types import SimpleNamespace

import pytest

from plugins._memory.helpers import memory


class _LogItem:
    def __init__(self):
        self.progress = []

    def stream(self, progress):
        self.progress.append(progress)


def test_initialize_reports_the_first_progress_line_without_a_leading_blank(monkeypatch):
    log_item = _LogItem()
    config = SimpleNamespace(provider="fixture", name="fixture", build_kwargs=lambda: {})

    def stop(*args, **kwargs):
        raise RuntimeError("stop after progress")

    monkeypatch.setattr(memory.models, "get_embedding_model", stop)

    with pytest.raises(RuntimeError, match="stop after progress"):
        memory.Memory.initialize(log_item, config, "default")

    assert log_item.progress == ["Initializing VectorDB"]
