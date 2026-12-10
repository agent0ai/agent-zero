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


def test_capture_step_records_its_screenshot_for_the_card(monkeypatch):
    import asyncio
    from helpers.tool import Response

    updates, history = [], []
    tool = _make({"action": "capture"})
    tool.log = SimpleNamespace(id="log-1", update=lambda **kwargs: updates.append(kwargs))
    tool.agent.agent_name = "A0"
    tool.agent.hist_add_tool_result = lambda *args, **kwargs: history.append(args)
    tool.agent.hist_add_message = lambda *args, **kwargs: history.append(args)
    monkeypatch.setattr(tool, "_prune_prior_capture_history", lambda: None)
    image = "/a0/usr/chats/chat-1/screenshots/computer-use/shot.png"
    response = Response(
        message="Current screen attached: capture.",
        break_loop=False,
        additional={"raw_content": [{"type": "text", "text": "x"}, {"type": "image_url", "image_url": {"url": image}}]},
    )

    asyncio.run(tool.after_execution(response))

    assert updates == [{"content": "Current screen attached: capture.", "screenshot": f"img://{image}"}]
