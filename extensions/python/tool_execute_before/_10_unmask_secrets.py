from typing import Any

from helpers.extension import Extension
from helpers.secrets import get_secrets_manager


class UnmaskToolSecrets(Extension):

    async def execute(self, **kwargs):
        if not self.agent:
            return

        # Get tool args from kwargs
        tool_args = kwargs.get("tool_args")
        if not tool_args:
            return

        secrets_mgr = get_secrets_manager(self.agent.context)

        # Unmask placeholders in args for actual tool execution
        def unmask(value: Any) -> Any:
            if isinstance(value, str):
                return secrets_mgr.replace_placeholders(value)
            if isinstance(value, dict):
                return {k: unmask(v) for k, v in value.items()}
            if isinstance(value, list):
                return [unmask(v) for v in value]
            if isinstance(value, tuple):
                return tuple(unmask(v) for v in value)
            return value

        for k, v in tool_args.items():
            tool_args[k] = unmask(v)
