from helpers.extension import Extension
from agent import LoopData

# Direct import - this extension lives inside the memory plugin
from plugins._memory.helpers import episodes


class MemorizeEpisode(Extension):

    def execute(self, loop_data: LoopData = LoopData(), **kwargs):
        if not self.agent:
            return

        # the response is delivered: record what is left of the turn
        episodes.memorize(self.agent, final=True)
