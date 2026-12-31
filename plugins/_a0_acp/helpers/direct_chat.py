"""Direct chat: a coding agent answers a chat itself over the Agent Client Protocol, with no Agent Zero model in between.

Off by default. It is the second way to work with coding agents in this plugin's settings; everything here stands down while it is off.
"""
import asyncio
import base64
import importlib.util
import json
import os
import re
import shlex
import signal
import sys
import time
from functools import cache
from pathlib import Path

from agent import Agent, AgentContextType, LoopData
from helpers import extension, files, plugins, projects, runtime, settings
from helpers.persist_chat import save_tmp_chat
from helpers.state_monitor_integration import mark_dirty_all
from plugins._a0_connector.helpers.host_execution import HostExecution
from plugins._a0_connector.helpers.ws_runtime import select_remote_exec_target_sid

PLUGIN = "_a0_acp"
CONTEXT_KEY = "acp_chat"
# Shells on the connected computer, apart from the ones Agent Zero uses: one for the turn, two for lookups that may overlap it.
TURN_SHELL, OPTIONS_SHELL, READY_SHELL = 970, 971, 972
_CLIENT = Path(__file__).with_name("direct_chat_client.py")
_LAST = Path(files.get_abs_path("usr/plugins", PLUGIN, "direct_chat.json"))  # who answered last, and each agent's model, effort and choices
_NAME_LENGTH = 60
_EARLIER = 40_000  # characters of earlier chat handed to an agent that joins or returns
_MANUAL = "chat_naming_manual"  # the built-in chat naming's mark on a name it must leave alone
_TABLE = files.get_abs_path("plugins/_a0_acp/skills/acp-agents/scripts/acp_agent.py")
_ENV = ("PATH", "HOME", "USER", "LOGNAME", "SHELL", "LANG", "LC_ALL", "TERM", "TMPDIR")
_CHUNK = 48_000  # attachment bytes per command, under the connected computer's command size limit
_MAX_UPLOAD = 4 * 2**20
_OPTIONS_TIMEOUT = 180  # seconds; the first start of an agent may download its adapter
_FIRST_TIMEOUT = 900  # the same inside Agent Zero, where that download may bring the agent along
_UPLOAD = """import base64, json, os, tempfile
path = os.path.join(tempfile.gettempdir(), "a0-acp-chat", {folder!r}, {name!r})
os.makedirs(os.path.dirname(path), exist_ok=True)
with open(path, {mode!r}) as file:
    file.write(base64.b64decode({data!r}))
print(json.dumps({{"a0acp": 1, "path": path}}))
"""
# In the container, which is the sandbox, Codex cannot build its own (no user namespaces) and so cannot run commands without this.
_CONTAINER_ENV = {"codex": {"INITIAL_AGENT_MODE": "agent-full-access"}}
_CONNECT = "Open this Agent Zero in A0 Launcher with Host access on, or run a0 in a terminal on your computer and connect it here,"
BRIDGED = {"codex": "codex_oauth"}  # agents that can run on an account connected under OAuth Connections, and that account's provider; see _gateway
# Programs an adapter brings along when they are not installed, and the variable that names the installed one.
_BUNDLED = {"claude": "CLAUDE_CODE_EXECUTABLE"}
# Agents whose own sign-in can be run for the user from the chat: how to ask whether someone is signed in, and the ways to sign in.
SIGN_IN = {"claude": {
    "status": ["--cli", "auth", "status"],
    "plan": ["--cli", "auth", "login", "--claudeai"],
    "console": ["--cli", "auth", "login", "--console"],
}}
_ready: dict[str, tuple[float, list[str]]] = {}  # where agents run -> (when asked, the agents ready there)


def _config() -> dict:
    return plugins.get_plugin_config(PLUGIN) or {}


def enabled() -> bool:
    """Whether the user chose direct chat in this plugin's settings."""
    return bool(_config().get("direct_chat"))


@cache
def _builtin() -> dict[str, tuple]:
    spec = importlib.util.spec_from_file_location("acp_agent", _TABLE)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return {name: entry for name, entry in module.AGENTS.items() if name != "a0"}


def _table() -> dict[str, tuple]:
    """The delegation skill's agents, then the user's own from this plugin's settings: id -> (title, command, environment, programs the command launches)."""
    table = dict(_builtin())
    for entry in _config().get("custom_agents") or []:
        title = " ".join(str(entry.get("name") or "").split())
        try:
            command = shlex.split(str(entry.get("command") or ""))
        except ValueError:  # an unfinished quote
            continue
        if title and command:
            table.setdefault("custom-" + re.sub(r"[^a-z0-9]+", "-", title.lower()).strip("-"), (title, command, {}, []))
    return table


def agents() -> dict[str, str]:
    """Coding agents a chat can be handed to, id to title."""
    return {name: entry[0] for name, entry in _table().items()}


def state(context) -> dict:
    """The chat's choice: agent, cwd, session, config (the model and effort the user set) and the agent's options."""
    data = context.get_data(CONTEXT_KEY) if enabled() else None
    return data if isinstance(data, dict) and data.get("agent") in agents() else {}


def _last() -> dict:
    try:
        return json.loads(_LAST.read_text())
    except (OSError, ValueError):
        return {}


def remembered(agent: str) -> dict:
    """The model, effort and choices last used with an agent."""
    return _last().get("agents", {}).get(agent) or {}


def note(context) -> None:
    """Remember who answers this chat and with which model and effort, for the next new chat."""
    chosen, last = state(context), _last()
    agent = chosen.get("agent", "")
    mine = {agent: {"config": chosen.get("config") or {}, "options": chosen.get("options") or []}} if agent else {}
    _LAST.parent.mkdir(parents=True, exist_ok=True)
    _LAST.write_text(json.dumps({"agent": agent, "agents": {**last.get("agents", {}), **mine}}))


def hand(context, agent: str, cwd: str) -> None:
    """Give the chat to ``agent``, or back to Agent Zero with an empty one.

    Each agent keeps its own session in the chat, so one that returns continues where it left and is told what it missed.
    Another agent starts with the model and effort last used with it.
    """
    chosen, sessions = state(context), _sessions(context)
    if agent == chosen.get("agent"):
        # A session belongs to one agent in one folder.
        kept = chosen if cwd == chosen.get("cwd", "") else {key: chosen[key] for key in ("config", "options") if key in chosen}
    else:
        slots = [{"where": where, **slot} for where in ("here", "host") if (slot := sessions.get(f"{agent}@{where}")) and slot.get("cwd", "") == cwd]
        back = max(slots, key=lambda slot: slot.get("seen") or 0, default={})
        kept = {**remembered(agent), **{key: back[key] for key in ("where", "session", "seen") if key in back}}
    context.set_data(CONTEXT_KEY, {**kept, **naming(context, chosen, agent), "agent": agent, "cwd": cwd, "sessions": sessions})


def _sessions(context) -> dict:
    """The sessions agents hold in this chat, one per agent and place, with the running one put away among them."""
    held, chosen = context.get_data(CONTEXT_KEY), state(context)
    sessions = dict(held.get("sessions") or {}) if isinstance(held, dict) else {}
    if chosen.get("session"):
        slot = f'{chosen["agent"]}@{"host" if place(context) else "here"}'
        sessions[slot] = {key: chosen[key] for key in ("session", "cwd", "seen") if key in chosen}
    return sessions


def place(context) -> bool:
    """Whether this chat's agent works on the connected computer rather than inside Agent Zero."""
    where = state(context).get("where")
    return where == "host" if where else on_host(context)


def away(context) -> bool:
    """Whether the chat belongs to a computer that is not connected now."""
    chosen = state(context)
    return chosen.get("where") == "host" and bool(chosen.get("seen")) and not on_host(context)


async def settle(context) -> None:
    """Choose where a chat works, until its agent has answered once. From then on it stays, because its files and its session are there.

    That is the connected computer when there is one. An agent the user can sign in to from the chat works inside Agent Zero when that computer cannot run it.
    """
    chosen = state(context)
    if chosen and not chosen.get("seen"):
        host = on_host(context) and (chosen["agent"] not in SIGN_IN or chosen["agent"] in await ready(context))
        move(context, host)


def move(context, host: bool) -> None:
    """Let the chat's agent work on the connected computer or inside Agent Zero, continuing the session it has there."""
    chosen, where = state(context), "host" if host else "here"
    if not chosen or chosen.get("where") == where:
        return
    sessions = _sessions(context)
    back = sessions.get(f'{chosen["agent"]}@{where}') or {}
    kept = {key: value for key, value in chosen.items() if key not in ("session", "seen", "via", "problem", "usage")}
    if back.get("cwd", "") == chosen.get("cwd", ""):
        kept.update({key: back[key] for key in ("session", "seen") if key in back})
    context.set_data(CONTEXT_KEY, {**kept, "where": where, "sessions": sessions})


def adopt(context) -> None:
    """A chat nobody has written in starts with the agent for new chats: the one set in the plugin's settings, by default the last one used.

    Only chats started in the Web UI get here, so scheduled tasks, channels and editor sessions keep Agent Zero.
    """
    if not enabled() or context.get_data(CONTEXT_KEY) is not None or getattr(context, "type", None) != AgentContextType.USER or context.get_data("acp_session"):
        return
    logs = context.log.logs  # a new chat holds at most Agent Zero's greeting
    if len(logs) > 1 or any(item.type == "user" for item in logs):
        return
    wanted = _config().get("new_chats", "last")
    agent = _last().get("agent", "") if wanted == "last" else wanted
    if agent in agents():
        context.set_data(CONTEXT_KEY, {"agent": agent, "cwd": "", **remembered(agent)})


def usage(context) -> dict:
    """The plan limit the chat's agent last reported, with the plan windows of its account connected under OAuth Connections.

    Those windows show whenever that account is connected. ``lent`` says the agent really runs on it; otherwise it may be signed in to another account where it runs.
    """
    chosen = state(context)
    found = dict(chosen.get("usage") or {})
    if chosen.get("agent") in BRIDGED and (windows := _account_windows(chosen["agent"])):
        found.update(windows=windows, lent=chosen.get("via") == "gateway")
    return found


def _account_windows(name: str) -> list[dict]:
    """The plan windows of a bridged agent's account connected under OAuth Connections; none while it is not connected."""
    try:
        from plugins._oauth.helpers.providers import provider_registry
        from plugins._oauth.helpers.route_bootstrap import is_installed
        from plugins._oauth.helpers.summary import build_oauth_status_summary

        accounts = build_oauth_status_summary(provider_registry=provider_registry, routes_installed=is_installed)["oauth_accounts"]["connected"]
        return [
            {**window, "title": f'{account.get("short_name") or ""} {window.get("title") or "limit"}'.strip()}
            for account in accounts if account.get("provider_id") == BRIDGED.get(name)
            for window in account.get("usage_windows") or []
        ]
    except Exception:  # not connected, or an OAuth plugin this code does not know
        return []


def on_host(context) -> bool:
    return bool(select_remote_exec_target_sid(context.id, require_writes=True))


async def answer(agent: Agent) -> str:
    """Stand in for the agent's monologue: the coding agent answers the user's message."""
    context = agent.context
    agent.loop_data = LoopData(user_message=agent.last_user_message)
    _take_naming(context)
    # Memory around a turn uses Agent Zero's own models, so it runs only when it has one.
    own_models = _has_own_models(agent)
    if own_models:
        await extension.call_extensions_async("monologue_start", agent, loop_data=agent.loop_data)
    context.streaming_agent = agent
    try:
        while True:
            text = await _turn(agent)
            if not agent.intervention:
                return text
            # A message sent while the agent worked is its next turn.
            message, agent.intervention = agent.intervention, None
            agent.hist_add_user_message(message)
    finally:
        context.streaming_agent = None
        save_tmp_chat(context)
        if not own_models:
            context.log.set_initial_progress()
        elif context.task and context.task.is_alive():
            await extension.call_extensions_async("monologue_end", agent, loop_data=agent.loop_data)


def _has_own_models(agent: Agent) -> bool:
    try:
        from plugins._model_config.helpers import model_config

        return model_config.is_chat_model_configured(model_config.get_effective_config(agent))
    except Exception:
        return False


async def options(context) -> None:
    """Ask the chosen agent which models and efforts it offers, opening the chat's session to do so."""
    await settle(context)
    if away(context):
        return
    chosen, found, host = state(context), {}, place(context)
    limit = _OPTIONS_TIMEOUT if host else _FIRST_TIMEOUT
    request = {**_launch(context, chosen, host), "status": SIGN_IN.get(chosen["agent"], {}).get("status")}
    try:
        other = await asyncio.wait_for(_exchange(context.agent0, _client(request), found.update, OPTIONS_SHELL, host), limit)
    except asyncio.TimeoutError:
        other = [f"It did not start within {limit // 60} minutes."]
    problem = (found["error"], str(found.get("detail") or "")) if "error" in found else None
    if not problem and "options" not in found:
        problem = ("failed", "\n".join(other[-20:]))
    _remember(context, chosen, found.get("session"), found.get("options"), problem, found.get("via"), found.get("usage"))
    _name(context.agent0, found.get("title"), again=True)
    save_tmp_chat(context)


def explain(title: str, host: bool, kind: str, detail: str = "", bridged: bool = False, offered: bool = False) -> tuple[str, str, str]:
    """What keeps an agent from answering: (short label, heading, what the user can do). ``offered``: the user can sign in to it from the chat."""
    where = "on your connected computer" if host else "inside the Agent Zero container"
    if kind == "away":
        return "Not connected", "Your computer is not connected", (
            f"This chat works on your computer. Open Agent Zero in A0 Launcher, or run a0 in your terminal and connect, to go on where you left. "
            f"You can also continue inside Agent Zero, where {title} has Agent Zero's files instead of yours."
        )
    if kind == "signin" and offered:
        return "Sign in", f"Sign in to {title}", (
            "Use the Claude account and plan you already have. Claude Desktop does not share its sign-in, so this is needed once."
        )
    if kind == "missing":
        needed = "Node.js" if detail in ("npx", "node") else title
        fix = f"Install {needed} there." if host else f"{_CONNECT} to use the {title} installed on your computer, or install {needed} in the container."
        return "Not installed", f"{title} is not installed", f"Agent Zero could not find the {detail} command {where}. {fix}"
    if kind == "signin":
        own = (
            f"Connect or reconnect your account under OAuth Connections in Agent Zero's settings and {title} will use it here. Or" if bridged
            else "Accounts connected in Agent Zero's settings are for its own models and do not sign this agent in."
        )
        fix = f"Open a terminal there, start {title} once and sign in with your own account." if host else (
            f"{own} {_CONNECT} to use the {title} you are signed in to on your computer, "
            f"or sign in to {title} in a terminal inside the container."
        )
        return "Sign-in needed", f"{title} needs a sign-in", f"{title} is not signed in {where}. {fix}"
    if kind == "billing":
        return "No credit", f"{title} has no credit left", (
            f"{title} is signed in {where} with an account that is billed per use, and its balance is used up. "
            + (f"Add credit to that account, or sign in with your Claude plan instead." if offered
               else f"Add credit to that account, or open a terminal there and sign {title} in with your subscription instead.")
        )
    if kind == "limit":
        left = (float(detail) - time.time()) / 60 if detail.replace(".", "", 1).isdigit() else 0
        resets = f" It resets in about {round(left / 60)} hours." if left >= 90 else f" It resets in about {max(round(left), 1)} minutes." if left > 0 else ""
        return "Limit reached", f"{title} reached its plan limit", (
            f"The plan {title} is signed in with {where} has no usage left for now.{resets} Wait for it, or choose another model or agent."
        )
    if kind == "folder":
        return "Folder not found", "Folder not found", f"{detail} does not exist {where}."
    return "Not available", f"{title} could not start", detail or "It stopped without saying why."


async def ready(context) -> list[str]:
    """The agents installed where this chat's agents run; all of them when that cannot be told."""
    where = select_remote_exec_target_sid(context.id, require_writes=True) or ""
    asked, found = _ready.get(where, (0.0, None))
    if found is None or time.monotonic() - asked > 60:
        result: dict = {}
        programs = {name: [command[0], *(program for program in needs if program not in _BUNDLED)] for name, (_, command, _, needs) in _table().items()}
        await _exchange(context.agent0, _client({"list": programs}), result.update, READY_SHELL)
        if "available" not in result:
            return list(agents())
        _ready[where] = (time.monotonic(), found := result["available"])
    return found


async def _turn(agent: Agent) -> str:
    context = agent.context
    await settle(context)
    chosen, host = state(context), place(context)
    turn = Turn(context.log, agents()[chosen["agent"]], host, chosen["agent"] in BRIDGED, chosen["agent"] in SIGN_IN)
    if away(context):
        turn.error = ("away", "")
        return turn.finish()
    try:
        content = getattr(agent.last_user_message, "content", None)
        content = content if isinstance(content, dict) else {"user_message": content}
        message = str(content.get("user_message") or "Continue.")
        request = {
            **_launch(context, chosen, host),
            "message": message,
            "files": await _attachments(agent, content.get("attachments") or [], host),
            "earlier": {"missed": _earlier(context, message, chosen.get("seen") or 0), "all": _earlier(context, message, 0)},
        }
        _name(agent, message)
        text = turn.finish(await _exchange(agent, _client(request), turn.show, host=host))
        if turn.said:
            agent.hist_add_ai_response("\n\n".join(turn.said))
        return text
    finally:
        # Kept even when the turn was stopped, so the next message continues the session.
        _remember(context, chosen, turn.session, turn.options, turn.error, turn.via, turn.usage, seen=time.time() if turn.done or turn.said and not turn.error else None)
        _name(agent, turn.name, again=True)


def _earlier(context, message: str, since: float) -> str:
    """The chat as a transcript of what was said after ``since``, for an agent that was not answering then.

    Only messages and replies, by whoever gave them; the message being answered and Agent Zero's greeting are left out.
    """
    items = [item for item in context.log.logs if item.type in ("user", "response") and str(item.content or "").strip()]
    if items and items[-1].type == "user" and str(items[-1].content).strip() == message.strip():
        items.pop()
    first = next((index for index, item in enumerate(items) if item.type == "user"), len(items))
    said = []
    for item in items[first:]:
        if item.timestamp > since:
            who = "User" if item.type == "user" else str(item.heading or "").removeprefix("icon://chat ").partition(":")[0].strip() or "Agent Zero"
            said.append(f"{'Agent Zero' if who == 'A0' else who}: {str(item.content).strip()}")
    text = "\n\n".join(said)
    return text if len(text) <= _EARLIER else "(older messages left out)\n\n" + text[-_EARLIER:]


def _take_naming(context) -> None:
    """In a direct chat the coding agent names the chat, so Agent Zero's own naming stands down. A name the user gave stays."""
    chosen = state(context)
    if chosen and "named" not in chosen and not context.get_data(_MANUAL):
        context.set_data(CONTEXT_KEY, {**chosen, "named": str(context.name or "").strip()})
        context.set_data(_MANUAL, True)


def naming(context, chosen: dict, agent: str) -> dict:
    """What a chat keeps of its name when it changes hands: another coding agent goes on naming it, Agent Zero takes its own naming back."""
    if "named" not in chosen:
        return {}
    if agent:
        return {"named": chosen["named"]}
    if str(context.name or "").strip() == chosen["named"]:
        context.set_data(_MANUAL, False)
    return {}


def _name(agent: Agent, title, again: bool = False) -> None:
    """Name the chat after the user's opening words, then after the coding agent's own title for the session (``again``).

    Only once naming is this chat's (see ``_take_naming``) and while its name is still the one put here.
    """
    words = " ".join(str(title or "").split())
    title = words if len(words) <= _NAME_LENGTH else words[:_NAME_LENGTH - 1].rstrip() + "…"
    context, chosen = agent.context, state(agent.context)
    if not title or "named" not in chosen:
        return
    held = str(context.name or "").strip()
    if held != chosen["named"] or title == held or (held and not again):
        return
    context.name = title
    context.set_data(CONTEXT_KEY, {**chosen, "named": title})
    mark_dirty_all(reason="a0_acp.direct_chat.name")


def _launch(context, chosen: dict, host: bool) -> dict:
    title, command, env, needs = _table()[chosen["agent"]]
    cwd = chosen.get("cwd")
    if not cwd and not host:
        project = projects.get_context_project_name(context)
        cwd = projects.get_project_folder(project) if project else settings.get_settings()["workdir_path"]
    return {
        "command": command, "env": env if host else {**env, **_CONTAINER_ENV.get(chosen["agent"], {})}, "needs": needs, "bundled": _BUNDLED, "cwd": cwd or None, "session": chosen.get("session"), "config": chosen.get("config") or {},
        "gateway": None if host else _gateway(context, chosen["agent"]),
    }


def _gateway(context, name: str) -> dict | None:
    """Agent Zero's local proxy for the ChatGPT account connected under OAuth Connections: Codex in the container uses it when it is not signed in itself."""
    if name not in BRIDGED or "_oauth" not in plugins.get_enabled_plugins(context.agent0):
        return None
    try:
        from plugins._oauth.helpers import codex
        from plugins._oauth.helpers.config import codex_config
        from plugins._oauth.helpers.providers import DUMMY_API_KEY

        if codex.load_auth(ensure_fresh=False).reconnect_required:
            return None
        base = f"http://127.0.0.1:{runtime.get_web_ui_port()}{codex_config()['proxy_base_path']}/v1"
        return {"baseUrl": base, "providerName": "Agent Zero", "headers": {"Authorization": f"Bearer {DUMMY_API_KEY}"}}
    except Exception:  # not connected, or an OAuth plugin this code does not know
        return None


def _remember(context, chosen: dict, session, found, problem=None, via=None, usage=None, seen=None) -> None:
    current = state(context)
    if (current.get("agent"), current.get("cwd")) != (chosen.get("agent"), chosen.get("cwd")):
        return
    config = dict(current.get("config") or {})
    for choice in found or []:
        # A choice the agent did not take is dropped, so the picker shows what is really in use.
        asked = (chosen.get("config") or {}).get(choice["id"])
        if asked is not None and asked != choice["value"] and config.get(choice["id"]) == asked:
            del config[choice["id"]]
    context.set_data(CONTEXT_KEY, {
        **current, "config": config, "session": session or current.get("session"),
        "options": found or current.get("options") or [], "problem": list(problem) if problem else None,
        "via": via if found or via else current.get("via"),
        "usage": {**(current.get("usage") or {}), **(usage or {})},
        **({"seen": seen} if seen else {}),  # when the agent last finished a turn here: what came later, it has not seen
    })


def _client(request: dict) -> tuple[str, dict]:
    """The program that runs ``request`` where the agent lives, and the secrets it gets through its environment."""
    gateway = request.get("gateway")
    secrets = {"A0_ACP_GATEWAY_HEADERS": json.dumps(gateway["headers"])} if gateway else {}
    if gateway:
        request = {**request, "gateway": {key: value for key, value in gateway.items() if key != "headers"}}
    return f"{_CLIENT.read_text()}\nmain(json.loads({json.dumps(request)!r}))", secrets


async def _exchange(agent: Agent, program, on_event, shell: int = TURN_SHELL, host: bool | None = None, typed=None) -> list[str]:
    """Run a program from ``_client`` where the agent lives; pass each event it prints on once and return its other output lines.

    ``host`` says where that is; by default the connected computer when there is one. Inside Agent Zero, ``typed`` gets the program's input.
    """
    code, secrets = program if isinstance(program, tuple) else (program, {})
    seen, other = 0, []

    def feed(output: str) -> None:
        # Output may repeat earlier lines or end mid-line, so events are numbered.
        nonlocal seen
        for line in output.splitlines():
            try:
                event = json.loads(line) if line.startswith('{"a0acp":') else None
            except ValueError:
                continue
            if event is None:
                if line.strip() and line not in other and "might be still running" not in line:
                    other.append(line)
            elif event["a0acp"] > seen:
                seen = event["a0acp"]
                on_event(event)

    host = on_host(agent.context) if host is None else host
    await (_run_on_host(agent, code, feed, shell) if host else _run_here(code, feed, secrets, *([typed] if typed else [])))
    return other


async def _run_here(code: str, feed, secrets: dict = {}, typed=None) -> None:
    # The agent gets a plain environment, never Agent Zero's own keys.
    env = {**{name: os.environ[name] for name in _ENV if name in os.environ}, **secrets}
    proc = await asyncio.create_subprocess_exec(
        sys.executable, "-u", "-c", code, env=env, limit=2**22,
        stdin=asyncio.subprocess.PIPE if typed else asyncio.subprocess.DEVNULL, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.STDOUT,
    )
    if typed:
        typed(proc.stdin)
    try:
        async for line in proc.stdout:
            feed(line.decode("utf-8", "replace"))
        await proc.wait()
    finally:
        if proc.returncode is None:
            proc.send_signal(signal.SIGINT)  # the client cancels the agent's turn on its way out


class _Host(HostExecution):
    running = False

    def _extract_result(self, result, runtime, session):
        data = result.get("result") if isinstance(result, dict) else None
        self.running = bool(isinstance(data, dict) and data.get("running"))
        return super()._extract_result(result, runtime, session)


async def _run_on_host(agent: Agent, code: str, feed, shell: int) -> None:
    async def show(output: str):
        feed(output)

    args = {"runtime": "python", "session": shell, "code": code, "reset": True}
    try:
        while True:
            host = _Host(agent, args, on_output=show)
            feed((await host.execute()).message)
            if not host.running:
                return
            args = {"runtime": "output", "session": shell}
    except asyncio.CancelledError:
        # The user stopped the chat: stop the agent too.
        asyncio.get_running_loop().create_task(HostExecution(agent, {"runtime": "reset", "session": shell}).execute())
        raise


async def _attachments(agent: Agent, paths: list, host: bool) -> list[str]:
    """The user's attachments as paths where the agent runs, copied to the connected computer when it runs there."""
    local = [path for path in (files.fix_dev_path(str(path)) for path in paths) if os.path.isfile(path)]
    if not host:
        return local
    there = []
    for path in local:
        if os.path.getsize(path) > _MAX_UPLOAD:
            agent.context.log.log(type="warning", heading="Attachment not sent", content=f"{os.path.basename(path)} is larger than {_MAX_UPLOAD // 2**20} MB.")
            continue
        data, sent = Path(path).read_bytes(), {}
        for start in range(0, max(len(data), 1), _CHUNK):
            code = _UPLOAD.format(
                folder=agent.context.id, name=os.path.basename(path), mode="ab" if start else "wb",
                data=base64.b64encode(data[start:start + _CHUNK]).decode("ascii"),
            )
            await _exchange(agent, code, sent.update, host=True)
        if "path" in sent:
            there.append(sent["path"])
    return there


class Turn:
    """One turn of the coding agent as chat log items: messages as responses, thoughts and actions as steps."""

    def __init__(self, log, title: str, host: bool = False, bridged: bool = False, offered: bool = False):
        self.log, self.title, self.host, self.bridged, self.offered = log, title, host, bridged, offered
        self.session, self.options, self.done, self.error, self.via, self.name, self.usage = "", [], None, None, None, "", {}
        self.said: list[str] = []
        self.steps: dict = {}
        self.stream = ("", None, "")  # the message or thought being written: kind, log item, text so far

    def show(self, event: dict) -> None:
        if text := event.get("text"):
            self._write("text", text)
        elif thought := event.get("thought"):
            self._write("thought", thought)
        elif tool := event.get("tool"):
            self._close()
            heading = " ".join(str(tool.get("title") or tool.get("kind") or "Working").split())
            if step := self.steps.get(tool["id"]):
                step.update(heading=heading)
            else:
                self.steps[tool["id"]] = self.log.log(type="acp_chat_action", heading=heading, content="", kvps={"agent": self.title})
        elif "session" in event:
            self.session = event["session"]
        elif "options" in event:
            self.options = event["options"]
        elif "via" in event:
            self.via = event["via"]
        elif "title" in event:
            self.name = event["title"]
        elif "usage" in event:
            self.usage = {**self.usage, **event["usage"]}  # a plan limit comes rarely and stays until the next one
        elif "done" in event:
            self.done = event["done"]
        elif "error" in event:
            self.error = (event["error"], str(event.get("detail") or ""))

    def _write(self, kind: str, text: str) -> None:
        if self.stream[0] != kind:
            self._close()
            if kind == "text":
                self.said.append("")
                item = self.log.log(type="response", heading=f"icon://chat {self.title}: Responding", content="")
            else:
                item = self.log.log(type="acp_chat_thought", heading="Thinking", content="", kvps={"agent": self.title})
            self.stream = (kind, item, "")
        _, item, written = self.stream
        self.stream = (kind, item, written + text)
        if kind == "text":
            self.said[-1] = written + text
            item.update(content=written + text)
        else:
            item.update(kvps={"agent": self.title, "thoughts": written + text})

    def _close(self) -> None:
        if self.stream[0] == "text":
            self.stream[1].update(finished=True)
        self.stream = ("", None, "")

    def finish(self, other: list[str] = ()) -> str:
        """Close the turn and return its answer; a turn without one says what to do about it."""
        self._close()
        if self.done is not None and not self.error and self.said:
            return self.said[-1]
        kind, detail = self.error or ("", "")
        if kind in ("away", "missing", "signin", "billing", "limit", "folder"):
            _, heading, text = explain(self.title, self.host, kind, detail, self.bridged, self.offered)
            text += f" Choose {'Sign in' if kind == 'signin' else 'No credit'} below the message box to do it here." if self.offered and kind in ("signin", "billing") else ""
            text += " Then send your message again."
        elif self.done is not None:
            heading, text = f"{self.title} gave no answer", "Send your message again, or ask in another way."
        else:
            heading, text = f"{self.title} could not answer", detail or "\n".join(other[-20:]) or "It stopped without saying why."
        self.log.log(type="warning", heading=heading, content=text)
        return f"{heading}. {text}"
