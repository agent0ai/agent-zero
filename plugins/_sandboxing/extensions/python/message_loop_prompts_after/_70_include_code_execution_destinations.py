from __future__ import annotations

from agent import LoopData
from helpers.extension import Extension
from plugins._code_execution.helpers.destinations import (
    get_code_execution_destinations,
)


class IncludeCodeExecutionDestinations(Extension):
    async def execute(self, loop_data: LoopData = LoopData(), **kwargs) -> None:
        if self.agent is None:
            return
        destinations = await get_code_execution_destinations(self.agent)
        lines = []
        sandboxes: dict[tuple[str, str], list[str]] = {}
        for item in destinations:
            if item.kind == "sandbox" and item.id != "default":
                sandboxes.setdefault((item.status, item.description), []).append(f"`{item.id}`")
            else:
                status = "" if item.status in {"available", "default"} else f" ({item.status})"
                lines.append(f"- `{item.id}` — {item.label}{status}: {item.description}")
        for (status, description), names in sandboxes.items():
            lines.append(f"- {', '.join(names)} ({status}): {description}")
        loop_data.extras_temporary["code_execution_destinations"] = self.agent.read_prompt(
            "agent.extras.code_execution_destinations.md",
            destinations="\n".join(lines),
        )
