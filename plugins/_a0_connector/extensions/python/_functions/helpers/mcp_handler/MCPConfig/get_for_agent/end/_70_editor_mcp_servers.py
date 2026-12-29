from helpers.extension import Extension
from helpers.mcp_handler import MCPConfig
from plugins._a0_connector.helpers.mcp_relay import with_relayed_servers


class EditorMcpServers(Extension):
    def execute(self, data: dict, **kwargs):
        if self.agent and isinstance(data.get("result"), MCPConfig):
            data["result"] = with_relayed_servers(data["result"], self.agent.context.id)
