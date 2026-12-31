from __future__ import annotations

from helpers.extension import Extension
from helpers.print_style import PrintStyle
from plugins._sandboxing.helpers.manager import SandboxError
from plugins._sandboxing.helpers.runtime import get_manager, project_sandbox_name


class DeleteProjectSandbox(Extension):
    def execute(self, data: dict, **kwargs) -> None:
        project = data.get("result")
        if data.get("exception") is not None or not isinstance(project, str):
            return
        try:
            get_manager().delete(project_sandbox_name(project), missing_ok=True, purge_data=True)
        except SandboxError as exc:
            PrintStyle.warning(f"Could not delete the sandbox of project {project}: {exc}")
