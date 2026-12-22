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

        # Unmask placeholders in args for actual tool execution.
        # Tolerant mode: unknown placeholder keys are left untouched so
        # documentation examples or quoted syntax never abort the tool call.
        self._unmask_value(tool_args, secrets_mgr)

    def _unmask_value(self, value, secrets_mgr):
        """Recursively substitute placeholders in nested tool args."""
        if isinstance(value, str):
            return secrets_mgr.replace_placeholders(value, strict=False)
        if isinstance(value, dict):
            for k, v in value.items():
                value[k] = self._unmask_value(v, secrets_mgr)
            return value
        if isinstance(value, list):
            for i, v in enumerate(value):
                value[i] = self._unmask_value(v, secrets_mgr)
            return value
        return value
