from __future__ import annotations

from typing import Any

from helpers.errors import RepairableException
from helpers.extension import Extension
from helpers.tool_policy import is_tool_access_path


class ProtectToolAccessPatch(Extension):
    async def execute(self, data: dict[str, Any] | None = None, **kwargs: Any) -> None:
        path = str((data or {}).get("path") or "")
        if is_tool_access_path(path):
            raise RepairableException(
                "The Tool Access plugin directory is protected and cannot be modified with text_editor."
            )
