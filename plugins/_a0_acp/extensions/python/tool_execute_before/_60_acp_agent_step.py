from helpers.extension import Extension
from plugins._a0_acp.helpers import agent_steps


class AcpAgentStep(Extension):
    """Name a coding agent delegation and start following its transcript."""

    async def execute(self, tool_name: str = "", **kwargs):
        tool = self.agent and self.agent.loop_data.current_tool
        if tool and tool_name == "code_execution_tool":
            agent_steps.begin(tool)
