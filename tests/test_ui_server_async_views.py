import asyncio
import threading
import time
from concurrent.futures import ThreadPoolExecutor

from helpers.ui_server import _run_async_view


async def _current_loop():
    return asyncio.get_running_loop()


def test_async_views_reuse_the_worker_loop_without_new_threads():
    view = _run_async_view(_current_loop)
    with ThreadPoolExecutor(max_workers=1) as worker:
        first = worker.submit(view).result()
        threads = threading.active_count()
        second = worker.submit(view).result()
        assert threading.active_count() == threads

    assert second is first
    assert not first.is_closed()


def test_async_views_stay_parallel_across_workers():
    async def blocking_view():
        time.sleep(0.3)

    view = _run_async_view(blocking_view)
    started = time.perf_counter()
    with ThreadPoolExecutor(max_workers=4) as workers:
        list(workers.map(lambda _: view(), range(4)))

    assert time.perf_counter() - started < 0.9
