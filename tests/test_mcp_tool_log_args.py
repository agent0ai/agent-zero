import asyncio
from types import SimpleNamespace

from helpers.mcp_handler import MCPTool


class _FakeLog:
    def log(self, **kwargs) -> dict:
        return kwargs


def test_mcp_tool_log_shows_call_args_before_hooks_unmask() -> None:
    agent = SimpleNamespace(agent_name="A0", context=SimpleNamespace(log=_FakeLog()))
    tool = MCPTool(agent=agent, name="server.search", method=None, args={}, message="", loop_data=None)
    tool_args = {"query": "§§secret(API_TOKEN)", "limit": 3}

    asyncio.run(tool.before_execution(**tool_args))
    tool_args["query"] = "unmasked-value"  # what tool_execute_before hooks do next

    assert tool.log["kvps"] == {"tool_name": "server.search", "query": "§§secret(API_TOKEN)", "limit": 3}
    assert tool.args == {"query": "§§secret(API_TOKEN)", "limit": 3}
