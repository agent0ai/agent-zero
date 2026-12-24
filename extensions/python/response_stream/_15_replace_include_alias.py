from typing import Any

from helpers.extension import Extension
from helpers.strings import replace_file_includes
from helpers.tool_policy import resolve_tool

_TEXT_EDITOR_TOOL_ID = "plugin:_text_editor:text_editor"


class ReplaceIncludeAlias(Extension):
    async def execute(
        self,
        loop_data=None,
        text: str = "",
        parsed: dict[str, Any] | None = None,
        **kwargs,
    ):
        if not parsed or not isinstance(parsed, dict):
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
                new_val = value
                new_val = replace_file_includes(new_val, r"§§include\(([^)]+)\)")
                return new_val
            if isinstance(value, dict):
                return {k: replace_placeholders(v) for k, v in value.items()}
            if isinstance(value, list):
                return [replace_placeholders(v) for v in value]
            if isinstance(value, tuple):
                return tuple(replace_placeholders(v) for v in value)
            return value

        if "tool_args" in parsed and "tool_name" in parsed:
            parsed["tool_args"] = replace_placeholders(parsed["tool_args"])
