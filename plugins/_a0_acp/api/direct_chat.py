from agent import AgentContext
from helpers.api import ApiHandler, Request, Response
from helpers.persist_chat import save_tmp_chat
from plugins._a0_acp.helpers import direct_chat as chat


class DirectChat(ApiHandler):
    """Read or set which coding agent answers a chat, where, and with which model and effort."""

    async def process(self, input: dict, request: Request) -> dict | Response:
        action, listed = input.get("action"), [{"id": name, "title": title} for name, title in chat.agents().items()]
        if action == "agents":  # for the settings screen and the picker's on/off state, which have no chat
            return {"agents": listed, "enabled": chat.enabled()}
        context = AgentContext.get(str(input.get("context_id") or ""))
        if not context or not chat.enabled():
            return Response(status=404, response="Direct chat is not available for this chat.")
        chat.adopt(context)
        chosen = chat.state(context)
        if action == "set":
            agent, cwd = str(input.get("agent") or ""), str(input.get("cwd") or "").strip()[:1024]
            if agent and agent not in chat.agents():
                return Response(status=400, response=f"Unknown coding agent: {agent}")
            # A session and its name belong to one agent in one folder; another agent starts with the model and effort last used with it.
            same = agent == chosen.get("agent") and cwd == chosen.get("cwd", "")
            kept = chosen if same else chat.remembered(agent) if agent != chosen.get("agent") else {key: chosen[key] for key in ("config", "options") if key in chosen}
            context.set_data(chat.CONTEXT_KEY, {**kept, **chat.naming(context, chosen, agent), "agent": agent, "cwd": cwd})
        elif action == "config" and chosen:
            config = {**(chosen.get("config") or {}), str(input.get("id") or ""): input.get("value")}
            context.set_data(chat.CONTEXT_KEY, {**chosen, "config": config})
        elif action == "options" and chosen and not context.is_running():
            await chat.options(context)
        if action in ("set", "config", "options"):
            chat.note(context)
            save_tmp_chat(context)
        chosen = chat.state(context)
        problem = chosen.get("problem") and chat.explain(
            chat.agents()[chosen["agent"]], chat.on_host(context), *chosen["problem"], bridged=chosen["agent"] in chat.BRIDGED
        )
        return {
            "agents": listed,
            "agent": chosen.get("agent", ""),
            "cwd": (context.get_data(chat.CONTEXT_KEY) or {}).get("cwd", ""),
            "options": chosen.get("options") or [],
            "config": chosen.get("config") or {},
            "problem": dict(zip(("label", "heading", "text"), problem)) if problem else None,
            "via": chosen.get("via") or "",
            "usage": chat.usage(context),
            "host": chat.on_host(context),
            **({"ready": await chat.ready(context)} if action == "ready" else {}),
        }
