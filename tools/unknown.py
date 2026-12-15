from helpers.tool import Tool, Response


class Unknown(Tool):

    async def execute(self, **kwargs):
        return Response(
            message=self.agent.read_prompt(
                "fw.tool_not_found.md", tool_name=self.name
            ),
            break_loop=False,
        )
