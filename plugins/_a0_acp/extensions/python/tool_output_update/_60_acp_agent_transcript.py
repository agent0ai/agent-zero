from helpers.extension import Extension
from plugins._a0_acp.helpers import agent_steps


class AcpAgentTranscript(Extension):
    """Turn a running delegation's transcript into steps as it arrives."""

    async def execute(self, ctx: dict | None = None, **kwargs):
        tool = self.agent and self.agent.loop_data.current_tool
        if tool and ctx and tool.name == "code_execution_tool":
            agent_steps.follow(tool, str(ctx.get("content") or ""))
