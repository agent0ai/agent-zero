from helpers.extension import Extension
from plugins._a0_acp.helpers import direct_chat as chat


class AcpDirectChat(Extension):
    """Hand the chat's turn to the coding agent the user picked for it."""

    async def execute(self, data: dict = {}, **kwargs):
        if self.agent and self.agent.number == 0 and chat.state(self.agent.context):
            data["result"] = await chat.answer(self.agent)
