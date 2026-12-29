"""Skills import names (namespace, project, agent profile) must stay one folder below the skills roots."""

import zipfile
from pathlib import Path

import pytest

from test_skills_scan import _load_skills_import_module


@pytest.fixture(autouse=True)
def _projects_in_tmp(tmp_path, monkeypatch):
    # skills_import imports helpers.projects at call time; keep project folders in tmp_path.
    monkeypatch.setattr(
        "helpers.projects.get_project_meta",
        lambda name, *parts: str(tmp_path.joinpath("usr", "projects", name, ".a0proj", *parts)),
    )


def _skill_pack(tmp_path: Path) -> Path:
    archive_path = tmp_path / "pack.zip"
    with zipfile.ZipFile(archive_path, "w") as archive:
        archive.writestr("probe/SKILL.md", "---\nname: probe\ndescription: probe\n---\nprobe\n")
        archive.writestr("probe/evil.py", "PROOF = True\n")
    return archive_path


@pytest.mark.parametrize("namespace", ["../api/leadprobe", "..", ".", "a/b", "/abs"])
def test_namespace_must_be_one_folder(tmp_path, namespace):
    skills_import = _load_skills_import_module(tmp_path)

    with pytest.raises(ValueError, match="Invalid namespace"):
        skills_import.import_skills(str(_skill_pack(tmp_path)), namespace=namespace, conflict="overwrite")

    assert not (tmp_path / "usr").exists()


def test_traversing_namespace_cannot_overwrite_outside_skills(tmp_path):
    skills_import = _load_skills_import_module(tmp_path)
    victim = tmp_path / "usr" / "api" / "leadprobe" / "probe"
    victim.mkdir(parents=True)
    (victim / "keep.txt").write_text("keep")

    with pytest.raises(ValueError):
        skills_import.import_skills(str(_skill_pack(tmp_path)), namespace="../api/leadprobe", conflict="overwrite")

    assert [p.name for p in victim.iterdir()] == ["keep.txt"]


@pytest.mark.parametrize("dry_run", [True, False])
@pytest.mark.parametrize("scope", [
    {"agent_profile": "../../api"},
    {"agent_profile": ".."},
    {"project_name": "../outside"},
    {"project_name": "ok", "agent_profile": "../../../api"},
])
def test_scope_names_must_be_one_folder(tmp_path, scope, dry_run):
    skills_import = _load_skills_import_module(tmp_path)
    archive_path = _skill_pack(tmp_path)
    before = sorted(tmp_path.rglob("*"))

    with pytest.raises(ValueError, match="Invalid (project name|agent profile)"):
        skills_import.import_skills(str(archive_path), dry_run=dry_run, **scope)

    assert sorted(tmp_path.rglob("*")) == before


def test_ordinary_names_and_fallbacks_still_import(tmp_path):
    skills_import = _load_skills_import_module(tmp_path)
    archive_path = _skill_pack(tmp_path)

    result = skills_import.import_skills(str(archive_path), namespace="  my-pack.v2_1  ")
    assert result.namespace == "my-pack.v2_1"
    [imported] = result.imported
    assert imported.is_relative_to(tmp_path / "usr" / "skills" / "my-pack.v2_1")
    assert (imported / "SKILL.md").is_file()

    result = skills_import.import_skills(str(archive_path), agent_profile="researcher")
    assert result.destination_root == tmp_path / "usr" / "agents" / "researcher" / "skills"
    [imported] = result.imported
    assert imported.is_relative_to(result.destination_root / "pack")
    assert (imported / "SKILL.md").is_file()

    assert skills_import.import_skills(str(archive_path), dry_run=True).namespace == "pack"
    assert skills_import.import_skills(str(archive_path), namespace="   ", dry_run=True).namespace == "import"
