from __future__ import annotations

import asyncio
import re
import time
from typing import TYPE_CHECKING, Any

from helpers import history as history_helpers
from helpers import plugins
from helpers.errors import HandledException, InterventionException
from langchain_core.messages import HumanMessage, SystemMessage

if TYPE_CHECKING:
    from agent import Agent, LoopData


PLUGIN_NAME = "_goal"
VERIFIER_MODES = {"utility", "main", "agent"}
CHECK_SESSION = 99
CHECK_OUTPUT_TAIL = 4000
_EXIT_MARK = "A0_GOAL_CHECK_EXIT="
_EXIT_RE = re.compile(re.escape(_EXIT_MARK) + r"(\d+)")
_PASS_RE = re.compile(r"<pass\s*/>")
_FAIL_RE = re.compile(r"<fail>(.*?)</fail>", re.DOTALL)


def get_config(agent: "Agent") -> dict[str, Any]:
    return plugins.get_plugin_config(PLUGIN_NAME, agent=agent) or {}


def is_enabled(config: dict[str, Any]) -> bool:
    return _mode(config) in VERIFIER_MODES or bool(_command(config))


def parse_verdict(text: str) -> tuple[bool, str]:
    """Return the last verdict in text; a reply without one does not pass."""
    excerpt = " ".join(str(text or "").split())[:300]
    passed, reason, position = False, f"The verifier gave no verdict. Its reply began: {excerpt}", -1
    for match in _PASS_RE.finditer(text or ""):
        if match.start() > position:
            passed, reason, position = True, "", match.start()
    for match in _FAIL_RE.finditer(text or ""):
        if match.start() > position:
            passed, reason, position = False, match.group(1).strip(), match.start()
    return passed, "" if passed else reason or "The verifier rejected the work without a reason."


async def verify_completion(
    agent: "Agent",
    loop_data: "LoopData | None",
    goal: dict[str, Any],
    note: str,
    config: dict[str, Any],
) -> tuple[bool, str]:
    """Run the check command, then the configured verifier. Returns (passed, reason)."""
    command = _command(config)
    check = ""
    if command:
        exit_code, output = await run_check_command(
            agent, loop_data, command, as_int(config.get("check_timeout"), 600)
        )
        output = output[-CHECK_OUTPUT_TAIL:]
        if exit_code != 0:
            status = "did not finish" if exit_code is None else f"exited with {exit_code}"
            return False, f"Check command `{command}` {status}.\n{output}".strip()
        check = f"## Check command\n`{command}` passed.\n{output}"

    mode = _mode(config)
    if mode not in VERIFIER_MODES:
        return True, ""

    prompt = str(config.get("prompt") or "").strip() or str(
        (plugins.get_default_plugin_config(PLUGIN_NAME) or {}).get("prompt") or ""
    )
    evidence = _evidence(agent, goal, note, check, as_int(config.get("history_size"), 30))
    try:
        if mode == "agent":
            reply = await _ask_agent(agent, config, f"{prompt}\n\n{evidence}")
        else:
            model = agent.get_chat_model() if mode == "main" else agent.get_utility_model()
            reply, _ = await model.unified_call(
                messages=[SystemMessage(content=prompt), HumanMessage(content=evidence)]
            )
    except (HandledException, InterventionException):
        raise
    except Exception as error:
        return False, f"The verifier could not run: {error}"
    return parse_verdict(str(reply or ""))


async def run_check_command(
    agent: "Agent", loop_data: "LoopData | None", command: str, timeout: int
) -> tuple[int | None, str]:
    """Run command in the agent's own terminal destination; None means it did not finish."""
    deadline = time.monotonic() + max(1, timeout)
    script = f"( {command}\n); echo \"{_EXIT_MARK}$?\""
    outputs = [await _terminal(agent, loop_data, action="terminal", code=script, title=command)]
    while not _EXIT_RE.search(outputs[-1]) and time.monotonic() < deadline:
        outputs.append(await _terminal(agent, loop_data, action="output", title=command))
    match = None
    for match in _EXIT_RE.finditer("\n".join(outputs)):
        pass
    if match:
        return int(match.group(1)), _EXIT_RE.sub("", outputs[-1]).strip()
    await _terminal(agent, loop_data, action="terminal", code="true", reset=True, title=command)
    return None, outputs[-1].strip()


async def _terminal(agent: "Agent", loop_data: "LoopData | None", *, title: str, **args) -> str:
    args = {**args, "session": CHECK_SESSION}
    tool = agent.get_tool("code_execution_tool", None, args, "", loop_data)
    await tool.before_execution(**args)
    response = await tool.execute(**args)
    tool.log.update(
        heading=tool.get_heading(f"Goal check: {title}"),
        content=_EXIT_RE.sub("", response.message).strip(),
    )
    return response.message


async def _ask_agent(agent: "Agent", config: dict[str, Any], message: str) -> str:
    from tools.call_subordinate import get_or_create_subordinate, run_subordinate

    verifier = get_or_create_subordinate(
        agent,
        profile=str(config.get("verifier_profile") or "").strip() or agent.config.profile,
        reset=True,
        name="Goal verifier",
        slot="goal_verifier",
    )
    preset = str(config.get("verifier_preset") or "").strip()
    if preset:
        verifier.context.set_data("chat_model_override", {"preset_name": preset})
    task = verifier.context.run_task(run_subordinate, agent, verifier, message)
    try:
        return await task.result()
    except asyncio.CancelledError:
        task.kill()
        raise


def _evidence(agent: "Agent", goal: dict[str, Any], note: str, check: str, history_size: int) -> str:
    parts = [f"## Goal objective\n{goal.get('objective', '')}"]
    if note:
        parts.append(f"## Agent's completion note\n{note}")
    if check:
        parts.append(check)
    if history_size > 0:
        history = history_helpers.output_text(
            agent.history.output()[-history_size:], ai_label="agent", human_label="user"
        )
        parts.append(f"## Recent conversation\n{history}")
    return "\n\n".join(parts)


def _mode(config: dict[str, Any]) -> str:
    return str(config.get("verifier") or "off").strip().lower()


def _command(config: dict[str, Any]) -> str:
    return str(config.get("check_command") or "").strip()


def as_int(value: Any, default: int) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return default
