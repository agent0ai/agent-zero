import re
from pathlib import Path
from types import SimpleNamespace

import pytest

from agent import Agent
from helpers import responses_tools, skills, tool_policy
from tools.skills_tool import SkillsTool
from tools.unknown import Unknown
from plugins._tool_access.extensions.python.tool_execute_before._10_enforce_tool_policy import EnforceToolPolicy


ROOT = Path(__file__).resolve().parents[1]


def test_plugin_entrypoints_load_references_and_replace_retired_skills(monkeypatch):
    candidates = [skills.skill_from_markdown(path) for path in ROOT.glob("skills/*/SKILL.md")]
    assert all(candidates)
    monkeypatch.setattr(skills, "list_skills", lambda *args, **kwargs: candidates)
    for query, expected in [
        ("create plugin", "a0-create-plugin"),
        ("publish plugin", "a0-create-plugin"),
        ("review plugin", "a0-create-plugin"),
        ("plugin not loading", "a0-create-plugin"),
        ("recommend plugins", "a0-manage-plugin"),
        ("scan plugin index", "a0-manage-plugin"),
        ("install plugin", "a0-manage-plugin"),
    ]:
        assert skills.search_skills(query, limit=1)[0].name == expected, query
    for retired in ("a0-plugin-router", "a0-contribute-plugin", "a0-review-plugin", "a0-debug-plugin"):
        assert retired not in {skill.name for skill in candidates}
    for name in ("a0-create-plugin", "a0-manage-plugin"):
        folder = ROOT / "skills" / name
        refs = set(re.findall(r"(?<!/)references/[a-z-]+\.md", (folder / "SKILL.md").read_text()))
        assert refs
        for ref in refs:
            assert (folder / ref).is_file(), ref


def test_index_discovery_example_handles_nulls_and_bounds_output(capsys):
    text = (ROOT / "skills/a0-manage-plugin/references/discovery.md").read_text()
    blocks = re.findall(r"```python\n(.*?)\n```", text, re.S)
    entries = {
        "source_search": {"title": "Source Search", "tags": None, "description": None},
        "web_notes": {"title": None, "description": "Web research", "tags": ["notes"]},
        "calendar": {"title": "Calendar", "tags": None},
        "invalid": None,
    }
    entries.update({f"search_{i}": {"tags": None} for i in range(25)})
    calls = []

    def local(path, payload):
        calls.append((path, payload))
        return {"success": True, "index": {"plugins": entries}, "installed_plugins": ["source_search"]}

    namespace = {"local": local}
    for block in blocks:
        exec(compile(block, "discovery.md", "exec"), namespace)
    assert calls == [("plugins/_plugin_installer/plugin_install", {"action": "fetch_index"})]
    matches = namespace["matches"]
    assert len(matches) == 27
    assert matches[0]["installed"] is True
    assert matches[1]["title"] == "web_notes"
    assert "calendar" not in {entry["id"] for entry in matches}
    assert "search_24" not in capsys.readouterr().out


def test_web_search_skill_is_discoverable_without_a_cli_section(monkeypatch):
    path = ROOT / 'plugins/_search_engine/skills/web-search/SKILL.md'
    skill = skills.skill_from_markdown(path)
    assert skill and skill.name == 'web-search'
    monkeypatch.setattr(skills, 'list_skills', lambda *args, **kwargs: [skill])
    assert skills.search_skills('search the web', limit=1)[0].name == 'web-search'
    text = path.read_text()
    assert '## Direct CLI' not in text
    assert text.rstrip().endswith('do not repeatedly retry blocked engines.')


@pytest.mark.asyncio
async def test_web_search_skill_declares_the_search_engine_tool(monkeypatch):
    state = {}
    agent = object.__new__(Agent)
    agent.config = SimpleNamespace(profile="web-search-binding")
    agent.context = SimpleNamespace(id="web-search-binding", get_data=state.get, set_data=state.__setitem__)
    agent.data = {}
    agent.loop_data = SimpleNamespace(current_tool=None)
    paths = {
        ("skills",): [str(ROOT / "plugins/_search_engine/skills")],
        ("extensions/python", "skill_tools"): [str(ROOT / "plugins/_search_engine/extensions/python/skill_tools")],
        ("extensions/python", "_functions/agent/Agent/get_tool/end"): [
            str(ROOT / "extensions/python/_functions/agent/Agent/get_tool/end")
        ],
    }
    monkeypatch.setattr(tool_policy.subagents, "get_paths", lambda _agent, *parts, **_: paths.get(parts, []))
    monkeypatch.setattr(responses_tools, "_mcp_tools", lambda _agent: [])
    monkeypatch.setattr(responses_tools, "_vision_tool_prompt", lambda _agent: "")
    monkeypatch.setattr(skills, "get_visibility_policy", lambda _agent: skills.normalize_visibility_policy(None))
    monkeypatch.setattr(tool_policy, "get_policy", lambda _agent: tool_policy.normalize_policy(None))

    # before the skill is loaded there is no declaration, and a call loads the skill instead of running the tool
    assert responses_tools.build_responses_function_tools(agent) == ([], {})
    early = agent.get_tool("search_engine", None, {}, "", agent.loop_data)
    assert type(early).__name__ == "SkillLoaded"
    assert skills.get_loaded_skill_names(agent) == ["web-search"]
    early_response = await early.execute()
    assert not early_response.message.startswith("Error")
    assert "search_engine" in early_response.message and "web-search" in early_response.message
    assert early_response.additional["skill_instructions"]["name"] == "web-search"

    # a denied tool neither loads the skill nor dispatches
    skills.set_loaded_skill_names(agent, [])
    blocked = tool_policy.normalize_policy(
        {"mode": "custom", "default": "allow", "blocked": ["plugin:_search_engine:search_engine"]}
    )
    monkeypatch.setattr(tool_policy, "get_policy", lambda _agent: blocked)
    assert isinstance(agent.get_tool("search_engine", None, {}, "", agent.loop_data), Unknown)
    assert skills.get_loaded_skill_names(agent) == []
    monkeypatch.setattr(tool_policy, "get_policy", lambda _agent: tool_policy.normalize_policy(None))

    loader = SkillsTool(agent, "skills_tool", None, {}, "", agent.loop_data)
    loaded = loader._load("web-search")
    assert not loaded.message.startswith("Error")

    schemas, names = responses_tools.build_responses_function_tools(agent)
    assert names == {"search_engine": "search_engine"}
    assert schemas[0]["parameters"]["properties"]["query"] == {"type": "string"}
    tool = agent.get_tool("search_engine", None, {"query": "agent zero docs"}, "", agent.loop_data)
    assert type(tool).__name__ == "SearchEngine"
    agent.loop_data.current_tool = tool
    await EnforceToolPolicy(agent).execute(tool_name="search_engine", tool_args={"query": "agent zero docs"})


def test_sandboxing_skill_is_discoverable_for_guest_failures(monkeypatch):
    plugin = ROOT / "plugins/_sandboxing"
    skill = skills.skill_from_markdown(plugin / "skills/sandboxing/SKILL.md")
    assert skill and skill.name == "sandboxing" and len(skill.description) <= 100
    monkeypatch.setattr(skills, "list_skills", lambda *args, **kwargs: [skill])
    assert skills.search_skills("sandbox permission denied", limit=1)[0].name == skill.name
    prompt = (ROOT / "plugins/_code_execution/prompts/agent.system.tool.code_exe.md").read_text()
    assert "load `sandboxing`" in prompt and "Root is simulated" in prompt
