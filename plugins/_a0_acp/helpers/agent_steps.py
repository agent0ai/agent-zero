"""Show a delegated coding agent's actions and messages as steps of the chat."""
import ast
import importlib.util
import re
from functools import cache
from pathlib import Path

_SCRIPT = Path(__file__).parents[1] / "skills/acp-agents/scripts/acp_agent.py"
_HEADER = re.compile(r"^.+ · .+$", re.M)
_FOOTER = re.compile(r"^\[.+ session .+, stop reason: .+\]$", re.M)


def begin(tool) -> None:
    """Name a delegation step and follow its transcript; polls keep following, other commands stop."""
    args, log = tool.args or {}, getattr(tool, "log", None)
    runs = tool.agent.context.data.setdefault("_acp_agent_runs", {})
    key = _key(args)
    if args.get("runtime") == "output":
        if key in runs:
            runs[key][0] = tool
        return
    runs.pop(key, None)
    code = (getattr(log, "kvps", None) or {}).get("code")
    if isinstance(code, str) and _SCRIPT.name in code:
        runs[key] = [tool, []]
        if title := delegation_title(code):
            log.update(title=title)


def follow(tool, output: str) -> None:
    """Log each action and message of the transcript once, updating the one still being written."""
    owner, steps = tool.agent.context.data.get("_acp_agent_runs", {}).get(_key(tool.args or {}), (None, None))
    header = owner is tool and _HEADER.search(output)
    if not header:
        return
    for index, (kind, text) in enumerate(transcript(output[header.end():])):
        heading = " ".join(text.replace("**", "").replace("`", "").split())
        content = text if kind == "message" else ""
        if index == len(steps):
            steps.append([tool.agent.context.log.log(type=f"acp_{kind}", heading=heading, content=content), text])
        elif len(text) > len(steps[index][1]):
            steps[index][0].update(heading=heading, content=content)
            steps[index][1] = text


def transcript(body: str) -> list[tuple[str, str]]:
    """Split a transcript body into ("action" | "message", text) items, in order."""
    items: list[list[str]] = []
    for line in _FOOTER.split(body, maxsplit=1)[0].splitlines():
        if line.startswith("· "):
            items.append(["action", line[2:]])
        elif items and items[-1][0] == "message":
            items[-1][1] += "\n" + line
        elif line.strip():
            items.append(["message", line])
    return [(kind, text.strip()) for kind, text in items]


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


def _key(args: dict) -> tuple[str, str]:
    return str(args.get("destination") or "default"), str(args.get("session") or 0)


@cache
def _agent_titles() -> dict[str, str]:
    spec = importlib.util.spec_from_file_location("acp_agent", _SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return {agent: entry[0] for agent, entry in module.AGENTS.items()}
