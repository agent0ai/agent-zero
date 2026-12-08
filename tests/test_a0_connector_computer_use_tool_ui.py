from types import SimpleNamespace

from plugins._a0_connector.helpers.host_computer_use import ComputerUseRemote


class _FakeLog:
    def log(self, **kwargs) -> dict:
        return kwargs


class _FakeAgent:
    def __init__(self) -> None:
        self.context = SimpleNamespace(log=_FakeLog())


def _make(args: dict) -> ComputerUseRemote:
    return ComputerUseRemote(
        agent=_FakeAgent(), name="computer_use_remote", method="execute", args=args, message="", loop_data=None
    )


def test_log_object_uses_dedicated_type_and_passthrough():
    entry = _make({"action": "capture"}).get_log_object()

    assert entry["type"] == "computer_use_remote"
    assert entry["heading"] == "icon://desktop_windows Computer use: Capturing screen"
    assert entry["kvps"] == {"action": "capture"}


def test_get_headings_follow_actions():
    assert _make({"action": "click"}).get_heading() == "icon://desktop_windows Computer use: Clicking"
    assert _make({"action": "get_window_state"}).get_heading() == "icon://desktop_windows Computer use: Reading window state"
    assert _make({}).get_heading() == "icon://desktop_windows Computer use"


def test_parallel_worker_uses_the_calling_chat_for_session_and_screenshots(monkeypatch):
    import asyncio
    from helpers import parallel_tools
    from plugins._a0_connector.helpers import host_computer_use

    data = {parallel_tools.PARALLEL_WORKER_PARENT_CONTEXT_KEY: "chat-1"}
    tool = _make({"action": "capture"})
    tool.agent.context = SimpleNamespace(id="worker-1", log=_FakeLog(), get_data=data.get)
    routed = []
    monkeypatch.setattr(
        host_computer_use, "select_computer_use_target_sid", lambda context_id: routed.append(context_id)
    )

    asyncio.run(tool.execute())

    assert routed == ["chat-1"]
    data.clear()
    assert tool._chat_id() == "worker-1"
