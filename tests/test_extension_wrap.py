import asyncio

import pytest

from helpers import extension


def hooks(monkeypatch, **points):
    def lookup(point, **kwargs):
        return points.get(point.rsplit("/", 1)[-1], [])

    monkeypatch.setattr(extension, "_get_extension_classes", lookup)


def test_wrap_preserves_legacy_data_order_and_replacement(monkeypatch):
    events = []

    class Outer(extension.Extension):
        def execute(self, call: extension.Call, proceed):
            assert not call.extras
            call.extras["label"] = call.func.__name__
            events.append("outer")
            return proceed() + 1

    class Inner(extension.Extension):
        def execute(self, call, proceed):
            events.append(call.extras["label"])
            return proceed() * 2

    class Start(extension.Extension):
        def execute(self, data):
            assert type(data) is dict
            assert set(data) == {"args", "kwargs", "result", "exception"}
            events.append("start")
            data["args"] = (data["args"][0] + 1,)

    class End(extension.Extension):
        def execute(self, data):
            events.append("end")
            data["result"] += 1

    @extension.extensible
    def target(x):
        events.append("original")
        return x

    hooks(monkeypatch, wrap=[Outer, Inner], start=[Start], end=[End])
    assert target(2) == target(2) == 9
    assert events == ["outer", "target", "start", "original", "end"] * 2


@pytest.mark.asyncio
async def test_async_wrap_can_retry_and_end_observes_cancellation(monkeypatch):
    outcomes = []

    class Retry(extension.Extension):
        async def execute(self, call, proceed):
            try:
                return await proceed()
            except ValueError:
                return await proceed()

    class End(extension.Extension):
        async def execute(self, data):
            outcomes.append(data["exception"])
            if isinstance(data["exception"], asyncio.CancelledError):
                data["exception"] = None

    @extension.extensible
    async def target(cancel=False):
        if cancel:
            raise asyncio.CancelledError("stop")
        if not outcomes:
            raise ValueError()
        return 42

    hooks(monkeypatch, wrap=[Retry], end=[End])
    assert await target() == 42
    with pytest.raises(asyncio.CancelledError, match="stop"):
        await target(True)
    assert isinstance(outcomes[0], ValueError)
    assert outcomes[1] is None
    assert isinstance(outcomes[2], asyncio.CancelledError)


def test_legacy_start_can_skip_and_end_can_recover(monkeypatch):
    class Start(extension.Extension):
        def execute(self, data):
            if data["kwargs"]["skip"]:
                data["result"] = None

    class End(extension.Extension):
        def execute(self, data):
            if isinstance(data["exception"], ValueError):
                data["exception"] = None
                data["result"] = "recovered"

    @extension.extensible
    def target(skip):
        raise ValueError()

    hooks(monkeypatch, start=[Start], end=[End])
    assert target(skip=True) is None
    assert target(skip=False) == "recovered"
