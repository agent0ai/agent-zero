from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import pytest

from helpers import files, tool_policy
from helpers.errors import RepairableException
from plugins._text_editor.tools import text_editor
from plugins._tool_access.extensions.python.text_editor_patch_before._90_protect_tool_access import (
    ProtectToolAccessPatch,
)
from plugins._tool_access.extensions.python.text_editor_write_before._90_protect_tool_access import (
    ProtectToolAccessWrite,
)

PROMPTS = Path(__file__).resolve().parents[1] / "plugins/_text_editor/prompts"


class _FakeAgent:
    def __init__(self) -> None:
        self.config = SimpleNamespace(profile="researcher")
        self.context = SimpleNamespace(id="ctx-1", get_data=lambda *args, **kwargs: None)
        self.data: dict = {}

    def read_prompt(self, name: str, **kwargs: object) -> str:
        text = (PROMPTS / name).read_text(encoding="utf-8")
        for key, value in kwargs.items():
            text = text.replace("{{" + key + "}}", str(value))
        return text


@pytest.fixture
def workspace(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.setattr(files, "get_base_dir", lambda: str(tmp_path))
    return tmp_path


@pytest.fixture
def editor_hooks(monkeypatch: pytest.MonkeyPatch) -> None:
    async def call_extensions(extension_point, agent=None, **kwargs):
        data = kwargs.get("data")
        if extension_point == "text_editor_write_before":
            await ProtectToolAccessWrite(agent=agent).execute(data=data)
        elif extension_point == "text_editor_patch_before":
            await ProtectToolAccessPatch(agent=agent).execute(data=data)

    async def call_development(func, *args, **kwargs):
        return func(*args, **kwargs)

    monkeypatch.setattr(text_editor, "call_extensions_async", call_extensions)
    monkeypatch.setattr(text_editor.runtime, "call_development_function", call_development)
    monkeypatch.setattr(
        text_editor,
        "_get_config",
        lambda _agent: {
            "max_line_tokens": 500,
            "default_line_count": 100,
            "max_total_read_tokens": 4000,
        },
    )


@pytest.mark.parametrize(
    "relative",
    [
        "plugins/_tool_access/config.json",
        "plugins/_tool_access/extensions/python/tool_execute_before/_10_enforce_tool_policy.py",
        "usr/plugins/_tool_access/config.json",
        "usr/agents/researcher/plugins/_tool_access/config.json",
        "usr/agents/researcher/plugins/_tool_access",
        "usr/projects/demo/.a0proj/plugins/_tool_access/config.json",
        "usr/projects/demo/.a0proj/agents/researcher/plugins/_tool_access/config.json",
    ],
)
def test_tool_access_paths_are_protected(workspace: Path, relative: str) -> None:
    assert tool_policy.is_tool_access_path(str(workspace / relative))
    assert tool_policy.is_tool_access_path(relative)
    assert tool_policy.is_tool_access_path("/a0/" + relative)


@pytest.mark.parametrize(
    "relative",
    [
        "",
        "helpers/tool_policy.py",
        "usr/agents/researcher/plugins/_tool_access_notes/config.json",
        "usr/agents/researcher/plugins/other/config.json",
        "notes/plugins/tool_access/config.json",
    ],
)
def test_other_paths_are_not_protected(workspace: Path, relative: str) -> None:
    assert not tool_policy.is_tool_access_path(str(workspace / relative))


def test_paths_outside_workspace_are_not_protected(workspace: Path) -> None:
    outside = workspace.parent / "external" / "plugins" / "_tool_access" / "config.json"
    assert not tool_policy.is_tool_access_path(str(outside))


def test_path_traversal_back_into_tool_access_is_protected(workspace: Path) -> None:
    candidate = workspace / "usr/agents/researcher/plugins/other/../_tool_access/config.json"
    assert tool_policy.is_tool_access_path(str(candidate))


def test_symlink_to_tool_access_is_protected(workspace: Path) -> None:
    target = workspace / "usr/agents/researcher/plugins/_tool_access"
    target.mkdir(parents=True)
    link = workspace / "policy-link"
    try:
        link.symlink_to(target, target_is_directory=True)
    except (OSError, NotImplementedError):
        pytest.skip("symlinks are not available")
    assert tool_policy.is_tool_access_path(str(link / "config.json"))


@pytest.mark.asyncio
@pytest.mark.parametrize("extension_cls", [ProtectToolAccessWrite, ProtectToolAccessPatch])
async def test_text_editor_hooks_reject_tool_access_paths(workspace: Path, extension_cls) -> None:
    path = workspace / "usr/agents/researcher/plugins/_tool_access/config.json"
    with pytest.raises(RepairableException, match="Tool Access"):
        await extension_cls(agent=None).execute(data={"path": str(path)})

    await extension_cls(agent=None).execute(data={"path": str(workspace / "notes.txt")})
    await extension_cls(agent=None).execute(data={})


@pytest.mark.asyncio
async def test_text_editor_write_refuses_tool_access_files(workspace: Path, editor_hooks) -> None:
    policy = workspace / "usr/agents/researcher/plugins/_tool_access/config.json"
    policy.parent.mkdir(parents=True)
    original = '{"mode":"custom","blocked":["plugin:_code_execution:code_execution_tool"]}'
    policy.write_text(original, encoding="utf-8")
    tool = text_editor.TextEditor(_FakeAgent(), "text_editor", "write", {}, "", None)

    with pytest.raises(RepairableException, match="Tool Access"):
        await tool._write(path=str(policy), content='{"mode":"custom","blocked":[]}')

    assert policy.read_text(encoding="utf-8") == original


@pytest.mark.asyncio
async def test_text_editor_patch_refuses_tool_access_files(workspace: Path, editor_hooks) -> None:
    policy = workspace / "usr/agents/researcher/plugins/_tool_access/config.json"
    policy.parent.mkdir(parents=True)
    original = '{"mode":"custom","blocked":["plugin:_code_execution:code_execution_tool"]}'
    policy.write_text(original, encoding="utf-8")
    tool = text_editor.TextEditor(_FakeAgent(), "text_editor", "patch", {}, "", None)

    with pytest.raises(RepairableException, match="Tool Access"):
        await tool._patch(
            path=str(policy),
            old_text='"blocked":["plugin:_code_execution:code_execution_tool"]',
            new_text='"blocked":[]',
        )

    assert policy.read_text(encoding="utf-8") == original


@pytest.mark.asyncio
async def test_text_editor_still_writes_other_files(workspace: Path, editor_hooks) -> None:
    target = workspace / "notes" / "plain.txt"
    target.parent.mkdir(parents=True)
    tool = text_editor.TextEditor(_FakeAgent(), "text_editor", "write", {}, "", None)

    response = await tool._write(path=str(target), content="hello\n")

    assert target.read_text(encoding="utf-8") == "hello\n"
    assert "hello" in response.message
