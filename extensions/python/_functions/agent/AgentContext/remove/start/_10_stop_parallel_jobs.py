from agent import AgentContext
from helpers.extension import Extension
from helpers.parallel_tools import stop_parallel_jobs


class StopParallelJobsOnRemove(Extension):
    def execute(self, data: dict = {}, **kwargs):
        args = data.get("args", ())
        context = AgentContext.get(str(args[0])) if isinstance(args, tuple) and args else None
        if context:
            stop_parallel_jobs(context)
