from agent import AgentContext
from helpers.extension import Extension
from plugins._code_execution.tools.code_execution_tool import kill_context_shells


class KillShellsOnRemove(Extension):
    def execute(self, data: dict = {}, **kwargs):
        args = data.get("args", ())
        context = AgentContext.get(str(args[0])) if isinstance(args, tuple) and args else None
        if context:
            kill_context_shells(context)
