import asyncio

from agent import AgentContextType, LoopData
from helpers import parallel_tools
from helpers.extension import Extension


class WakeOnParallelJobs(Extension):
    """Start a new turn when background jobs finish after the agent has answered."""

    async def execute(self, loop_data: LoopData = LoopData(), **kwargs):
        if not self.agent or self.agent.number != 0:
            return
        if self.agent.context.type != AgentContextType.USER:
            return
        if parallel_tools.jobs_to_wake_for(self.agent):
            # The turn has to end first, so the wait runs beside it.
            asyncio.create_task(
                parallel_tools.wake_when_jobs_finish(
                    self.agent, self.agent.last_user_message
                )
            )
