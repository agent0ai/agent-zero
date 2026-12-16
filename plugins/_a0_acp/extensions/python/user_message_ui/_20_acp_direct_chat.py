from helpers.extension import Extension
from plugins._a0_acp.helpers import direct_chat as chat


class AcpDirectChatNeedsNoModel(Extension):
    """A chat answered by a coding agent passes the model setup gate."""

    async def execute(self, data=None, **kwargs):
        if not self.agent or not isinstance(data, dict):
            return
        chat.adopt(self.agent.context)
        if chat.state(self.agent.context):
            data.pop("model_not_configured", None)
