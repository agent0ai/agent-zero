from __future__ import annotations

from typing import Any

from helpers.extension import Extension
from plugins._time_travel.helpers.time_travel import snapshot_for_agent


class TimeTravelCodeExecutionSnapshot(Extension):
    async def execute(self, tool_name: str = "", response: Any = None, **kwargs: Any):
        if tool_name != "code_execution_tool" or not self.agent:
            return

        tool = getattr(getattr(self.agent, "loop_data", None), "current_tool", None)
        args = getattr(tool, "args", {}) if tool else {}
        action = str(args.get("action") or "") if isinstance(args, dict) else ""
        if action == "output":
            return

        snapshot_for_agent(self.agent, trigger="code_execution")
