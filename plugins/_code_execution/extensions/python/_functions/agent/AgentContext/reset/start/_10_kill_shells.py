from helpers.extension import Extension
from plugins._code_execution.tools.code_execution_tool import kill_context_shells


class KillShellsOnReset(Extension):
    def execute(self, data: dict = {}, **kwargs):
        args = data.get("args", ())
        context = args[0] if isinstance(args, tuple) and args else None
        if context:
            kill_context_shells(context)
