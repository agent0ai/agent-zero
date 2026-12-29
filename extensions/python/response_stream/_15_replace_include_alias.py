from functools import partial
from typing import Any
from helpers.extension import Extension
from helpers.strings import replace_file_includes
from helpers.tool_policy import include_allowed


class ReplaceIncludeAlias(Extension):
    async def execute(
        self,
        loop_data=None,
        text: str = "",
        parsed: dict[str, Any] | None = None,
        **kwargs
    ):
        if not parsed or not isinstance(parsed, dict):
            return
        allow = partial(include_allowed, self.agent)

        def replace_placeholders(value: Any) -> Any:
            if isinstance(value, str):
                new_val = value
                new_val = replace_file_includes(new_val, r"§§include\(([^)]+)\)", allow)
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
