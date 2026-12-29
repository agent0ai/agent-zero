import asyncio
from types import SimpleNamespace


def test_explicit_new_chat_project_overrides_inheritance_and_validates_first(monkeypatch):
    from api import chat_create
    from helpers import state_monitor_integration

    current = SimpleNamespace(get_data=lambda key: "old" if key == "project" else None,
                              get_output_data=lambda key: {"name": "old"})
    new = SimpleNamespace(id="new", set_data=lambda *args: None, set_output_data=lambda *args: None)
    monkeypatch.setattr(chat_create.AgentContext, "get", lambda id: current)
    monkeypatch.setattr(chat_create.settings, "get_settings", lambda: {"chat_inherit_project": True})
    monkeypatch.setattr(chat_create.projects, "load_basic_project_data", lambda name: {})
    monkeypatch.setattr(chat_create.projects, "get_context_project_name", lambda context: None)
    monkeypatch.setattr(chat_create.projects, "reconcile_agent_profile", lambda *args: None)
    monkeypatch.setattr(state_monitor_integration, "mark_dirty_all", lambda **kwargs: None)
    created, assigned = [], []
    handler = chat_create.CreateChat(None, None)
    monkeypatch.setattr(handler, "use_context", lambda id: created.append(id) or new)
    monkeypatch.setattr(chat_create.projects, "activate_project", lambda id, name, **kwargs: assigned.append(name))
    monkeypatch.setattr(chat_create.projects, "deactivate_project", lambda id, **kwargs: assigned.append(""))

    for name in ("project-b", ""):
        result = asyncio.run(handler.process({"current_context": "old", "project_name": name}, None))
        assert result["ctxid"] == "new"
    assert assigned == ["project-b", ""]
    created.clear()
    for name in ("../escape", None, {}):
        result = asyncio.run(handler.process({"project_name": name}, None))
        assert result.status_code == 400
    assert created == []


def test_new_chat_starts_on_its_project_agent(monkeypatch):
    from api import chat_create
    from helpers import state_monitor_integration

    agent0 = SimpleNamespace(config=None)
    new = SimpleNamespace(id="new", config=None, agent0=agent0,
                          set_data=lambda *args: None, set_output_data=lambda *args: None)
    headers = {"crew": {"agent_profile": "captain"}, "plain": {"agent_profile": ""}}
    project = {"name": None}
    reconciled = []
    monkeypatch.setattr(chat_create.AgentContext, "get", lambda id: None)
    monkeypatch.setattr(chat_create.projects, "load_basic_project_data", lambda name: headers[name])
    monkeypatch.setattr(chat_create.projects, "get_context_project_name", lambda context: project["name"])
    monkeypatch.setattr(chat_create.projects, "activate_project", lambda id, name, **kwargs: project.update(name=name))
    monkeypatch.setattr(chat_create.projects, "reconcile_agent_profile", lambda context, name: reconciled.append(name))
    monkeypatch.setattr(chat_create, "initialize_agent",
                        lambda override_settings: SimpleNamespace(profile=override_settings["agent_profile"]))
    monkeypatch.setattr(state_monitor_integration, "mark_dirty_all", lambda **kwargs: None)
    handler = chat_create.CreateChat(None, None)
    monkeypatch.setattr(handler, "use_context", lambda id: new)

    for name, expected in (("crew", "captain"), ("plain", None)):
        new.config = agent0.config = None
        asyncio.run(handler.process({"project_name": name}, None))
        assert getattr(new.config, "profile", None) == expected
        assert agent0.config is new.config
    assert reconciled == ["crew", "plain"]
