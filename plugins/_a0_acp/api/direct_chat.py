from agent import AgentContext
from helpers.api import ApiHandler, Request, Response
from helpers.persist_chat import save_tmp_chat
from plugins._a0_acp.helpers import direct_chat as chat
from plugins._a0_acp.helpers import direct_chat_sign_in as sign_in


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
            chat.hand(context, agent, cwd)
        elif action == "config" and chosen:
            config = {**(chosen.get("config") or {}), str(input.get("id") or ""): input.get("value")}
            context.set_data(chat.CONTEXT_KEY, {**chosen, "config": config})
        elif action == "options" and chosen and not context.is_running():
            await chat.options(context)
        elif action == "move" and chosen and not context.is_running():
            chat.move(context, bool(input.get("host")) and chat.on_host(context))
        elif action == "sign_in" and chosen.get("agent") in chat.SIGN_IN and input.get("how") in ("plan", "console"):
            await chat.settle(context)
            sign_in.start(context, input["how"])
        elif action == "sign_in_code":
            sign_in.type(context, str(input.get("code") or ""))
        elif action == "sign_in_stop":
            sign_in.stop(context)
        if action in ("set", "config", "options", "move"):
            chat.note(context)
            save_tmp_chat(context)
        chosen = chat.state(context)
        offered = chosen.get("agent") in chat.SIGN_IN
        stuck = ["away"] if chat.away(context) else chosen.get("problem")
        problem = stuck and chat.explain(
            chat.agents()[chosen["agent"]], chat.place(context), *stuck, bridged=chosen["agent"] in chat.BRIDGED, offered=offered
        )
        return {
            "agents": listed,
            "agent": chosen.get("agent", ""),
            "cwd": (context.get_data(chat.CONTEXT_KEY) or {}).get("cwd", ""),
            "options": chosen.get("options") or [],
            "config": chosen.get("config") or {},
            "problem": {**dict(zip(("label", "heading", "text"), problem)), "kind": stuck[0], "sign_in": offered and stuck[0] in ("signin", "billing")} if problem else None,
            "sign_in": sign_in.report(context),
            "place": ("host" if chat.place(context) else "here") if chosen else "",
            "begun": bool(chosen.get("seen")),
            "via": chosen.get("via") or "",
            "usage": chat.usage(context),
            "host": chat.on_host(context),
            # An agent the user can sign in to from here is always on offer: its adapter brings it along where it is not installed.
            **({"ready": [*dict.fromkeys([*await chat.ready(context), *chat.SIGN_IN])]} if action == "ready" else {}),
        }
