from agent import LoopData
from helpers.extension import Extension
from helpers import skills as skills_helper, tool_policy


class RecallRelevantSkills(Extension):
    async def execute(self, loop_data: LoopData = LoopData(), **kwargs):
        if not self.agent or loop_data.iteration != 0:
            return
        if not all(
            tool_policy.resolve_tool(self.agent, "skills_tool", action=action).allowed
            for action in ("search", "load")
        ):
            return

        content = loop_data.user_message.content if loop_data.user_message else ""
        if isinstance(content, dict):
            user_instruction = str(content.get("user_message") or "").strip()
        else:
            user_instruction = (
                loop_data.user_message.output_text() if loop_data.user_message else ""
            ).strip()
        if len(user_instruction) < 8:
            return

        matches = skills_helper.search_skills(
            user_instruction,
            limit=6,
            agent=self.agent,
        )
        if not matches:
            return

        # The system catalog already describes each skill.
        names = [skill.name.strip().replace("\n", " ")[:100] for skill in matches]

        loop_data.extras_temporary["relevant_skills"] = self.agent.read_prompt(
            "agent.system.skills.relevant.md",
            skills=", ".join(names),
        )
