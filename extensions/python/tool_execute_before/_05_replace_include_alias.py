from typing import Any

from helpers.extension import Extension
from helpers.strings import replace_file_includes
from helpers.tool_policy import resolve_tool

_TEXT_EDITOR_TOOL_ID = "plugin:_text_editor:text_editor"


class ReplaceIncludeAlias(Extension):
    async def execute(self, tool_args: dict[str, Any] | None = None, **kwargs):
        if not tool_args:
            return
        if self.agent is not None and not resolve_tool(
            self.agent,
            "text_editor",
            canonical_id=_TEXT_EDITOR_TOOL_ID,
            action="read",
        ).allowed:
            return

        def replace_placeholders(value: Any) -> Any:
            if isinstance(value, str):
                return replace_file_includes(value)
            if isinstance(value, dict):
                return {k: replace_placeholders(v) for k, v in value.items()}
            if isinstance(value, list):
                return [replace_placeholders(v) for v in value]
            if isinstance(value, tuple):
                return tuple(replace_placeholders(v) for v in value)
            return value

        for key, value in tool_args.items():
            tool_args[key] = replace_placeholders(value)
