from helpers import skill_tools, skills, tool_policy
from helpers.extension import Extension
from helpers.tool import Tool
from tools.unknown import Unknown


class ResolveSkillTool(Extension):
    def execute(self, data: dict, **kwargs):
        tool = data["result"]
        if not self.agent or not isinstance(tool, Unknown):
            return
        binding = skill_tools.registered(self.agent).get(tool.name)
        if not binding:
            return
        loaded = skills.get_loaded_skill_names(self.agent)
        # A call to a tool whose skill the agent may load, but has not, loads it.
        implicit = bool(
            binding.skill_name not in loaded
            and skills.find_skill(binding.skill_name, agent=self.agent)
            and tool_policy.resolve_tool(self.agent, "skills_tool", action="load").allowed
        )
        if implicit:
            skills.add_loaded_skill_name(self.agent, binding.skill_name)
        if not tool_policy.resolve_tool(
            self.agent, tool.name, skill_tool=binding, tool_args=tool.args
        ).allowed:
            if implicit:
                skills.set_loaded_skill_names(self.agent, loaded)
            return
        factory = SkillLoaded if implicit else binding.factory
        instance = factory(
            agent=self.agent, name=tool.name, method=tool.method, args=tool.args,
            message=tool.message, loop_data=tool.loop_data,
        )
        instance._skill_tool = binding
        data["result"] = instance


class SkillLoaded(Tool):
    """Answers a call to a tool whose skill was just loaded with that skill."""

    def _loader(self):
        from tools.skills_tool import SkillsTool

        args = {"action": "load", "skill_name": self._skill_tool.skill_name}
        return SkillsTool(self.agent, "skills_tool", None, args, self.message, self.loop_data)

    def get_log_object(self):
        return self._loader().get_log_object()

    async def execute(self, **kwargs):
        skill = self._skill_tool.skill_name
        response = self._loader()._load(skill)
        response.message = (
            f'Your call did not run: tool "{self.name}" comes from skill "{skill}", '
            f'which was not loaded. The skill is loaded now. Read it, then call "{self.name}" again.'
            f"\n\n{response.message}"
        )
        return response
