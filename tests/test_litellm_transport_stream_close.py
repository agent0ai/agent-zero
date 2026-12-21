import asyncio

from helpers import litellm_transport


def test_close_async_stream_bounds_hung_aclose(monkeypatch) -> None:
    started = asyncio.Event()
    cancelled = asyncio.Event()

    class HungStream:
        async def aclose(self) -> None:
            started.set()
            try:
                await asyncio.Event().wait()
            finally:
                cancelled.set()

    async def run() -> None:
        monkeypatch.setattr(litellm_transport, "STREAM_CLOSE_TIMEOUT_SECONDS", 0.05)
        task = asyncio.create_task(litellm_transport._close_async_stream(HungStream()))
        await asyncio.wait_for(started.wait(), 1)
        await asyncio.wait_for(task, 1)
        assert cancelled.is_set()

    asyncio.run(run())


def test_close_async_stream_uses_aclose_then_close() -> None:
    closed: list[str] = []

    class AsyncStream:
        async def aclose(self) -> None:
            closed.append("aclose")

    class SyncStream:
        def close(self) -> None:
            closed.append("close")

    async def run() -> None:
        await litellm_transport._close_async_stream(AsyncStream())
        await litellm_transport._close_async_stream(SyncStream())

    asyncio.run(run())
    assert closed == ["aclose", "close"]
