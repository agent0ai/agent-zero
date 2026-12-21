from agent import AgentContext, AgentContextType
from helpers.extension import Extension

CHAT_NO_KEY = "chat_no"


class NumberChats(Extension):
    """Number kept chats only, and let each keep its number across restarts."""

    def execute(self, data: dict | None = None, **kwargs) -> None:
        if not data or data.get("exception"):
            return
        context: AgentContext = data["args"][0]
        # A stored number belongs to its chat id; branches and imports get a new id and number.
        stored = context.data.get(CHAT_NO_KEY) if data["kwargs"].get("id") else None
        with AgentContext._contexts_lock:
            if context.type == AgentContextType.BACKGROUND or isinstance(stored, int):
                if AgentContext._counter == context.no:
                    AgentContext._counter -= 1  # give back the number __init__ just took
                context.no = 0
            if isinstance(stored, int):
                context.no = stored
                AgentContext._counter = max(AgentContext._counter, stored)
            elif context.no:
                context.data[CHAT_NO_KEY] = context.no
