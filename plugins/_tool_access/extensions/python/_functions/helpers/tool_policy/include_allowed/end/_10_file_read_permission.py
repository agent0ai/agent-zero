import os

from helpers import persist_chat
from helpers.extension import Extension
from helpers.tool_policy import resolve_tool


class FileReadPermission(Extension):
    """`§§include` reads a file for the agent. Outside the chat's own saved
    results, that takes permission to read files with the text editor."""

    def execute(self, data: dict, **kwargs):
        agent, path = data["args"]
        saved_results = persist_chat.get_chat_msg_files_folder(agent.context.id)
        if os.path.dirname(os.path.realpath(path)) == os.path.realpath(saved_results):
            return
        data["result"] = resolve_tool(
            agent, "text_editor", canonical_id="plugin:_text_editor:text_editor", action="read",
        ).allowed
