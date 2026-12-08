import ast
import importlib.util
from functools import cache
from pathlib import Path

from helpers.extension import Extension

_SCRIPT = Path(__file__).parents[3] / "skills/acp-agents/scripts/acp_agent.py"


class AcpAgentStep(Extension):
    """Title a delegation step after the coding agent and its task instead of the helper's source."""

    async def execute(self, tool_name: str = "", **kwargs):
        log = getattr(self.agent and self.agent.loop_data.current_tool, "log", None)
        code = (getattr(log, "kvps", None) or {}).get("code")
        if tool_name == "code_execution_tool" and isinstance(code, str) and _SCRIPT.name in code:
            if title := delegation_title(code):
                log.update(title=title)


def delegation_title(code: str) -> str:
    try:
        tree = ast.parse("\n".join(line for line in code.splitlines() if not line.startswith("§§include(")))
    except SyntaxError:
        return ""
    for node in ast.walk(tree):
        if isinstance(node, ast.Call) and getattr(node.func, "id", "") == "run":
            given = dict(zip(("agent", "message"), node.args)) | {kw.arg: kw.value for kw in node.keywords}
            agent, message = (getattr(given.get(key), "value", None) for key in ("agent", "message"))
            if isinstance(agent, str):
                brief = " ".join(message.split())[:200] if isinstance(message, str) else ""
                return f"{_agent_titles().get(agent, agent)}: {brief}" if brief else _agent_titles().get(agent, agent)
    return ""


@cache
def _agent_titles() -> dict[str, str]:
    spec = importlib.util.spec_from_file_location("acp_agent", _SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return {agent: entry[0] for agent, entry in module.AGENTS.items()}
