import re
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parents[1]
BASIC_DATA = PROJECT_ROOT / "webui" / "components" / "projects" / "project-edit-basic-data.html"
EDITORS = [
    PROJECT_ROOT / "webui" / "components" / "projects" / "project-edit-instructions.html",
    PROJECT_ROOT / "webui" / "components" / "projects" / "project-edit-secrets.html",
    PROJECT_ROOT / "webui" / "components" / "projects" / "project-edit-file-structure.html",
]


def test_project_form_textareas_keep_a_vertical_resize_grip() -> None:
    markup = BASIC_DATA.read_text(encoding="utf-8")
    rule = re.search(r"\.projects-form-textarea \{([^}]*)\}", markup)
    assert rule, "the shared textarea rule is missing"
    assert "resize: vertical" in rule.group(1)
    assert "transition: none" in rule.group(1)
    for editor in EDITORS:
        assert 'class="projects-form-textarea"' in editor.read_text(encoding="utf-8"), editor.name


def test_project_agent_select_edits_the_header_field() -> None:
    markup = BASIC_DATA.read_text(encoding="utf-8")
    store = (PROJECT_ROOT / "webui" / "components" / "projects" / "projects-store.js").read_text(encoding="utf-8")
    assert 'x-model="$store.projects.selectedProject.agent_profile"' in markup
    assert '<option value=""' in markup and "Global default" in markup
    assert 'x-for="agent in $store.projects.selectedProject._agents"' in markup
    # options come from the project scope; "_" keeps them out of the saved payload
    assert '{ action: "list", project_name: name }' in store
    assert "_agents: this._projectAgentOptions(" in store
    assert "(unavailable)" in store
    assert "$store.projects.editSelectedProjectAgents()" in markup
    assert 'openAgentEditor?.({ view: "manage", projectName: project.name })' in store
