from helpers.extension import Extension
from agent import LoopData

# Direct import - this extension lives inside the memory plugin
from plugins._memory.helpers import episodes


class MemorizeEpisodeInterval(Extension):

    def execute(self, loop_data: LoopData = LoopData(), **kwargs):
        if not self.agent:
            return

        # long work leaves an episode every few messages while it is still going
        episodes.memorize(self.agent, final=False)
