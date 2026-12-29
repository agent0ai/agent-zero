import gc
import os
import subprocess
import sys
import types
from pathlib import Path

import pytest


PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

sys.modules["giturlparse"] = types.SimpleNamespace(
    parse=lambda *args, **kwargs: types.SimpleNamespace(
        owner="",
        repo="",
        name="",
        valid=False,
    )
)

from helpers import git


def run_git(repo_dir: Path, *args: str) -> str:
    completed = subprocess.run(
        ["git", "-C", str(repo_dir), *args],
        check=True,
        text=True,
        capture_output=True,
    )
    return completed.stdout.strip()


def init_repo_with_tag(repo_dir: Path, branch: str) -> None:
    run_git(repo_dir, "init")
    run_git(repo_dir, "branch", "-m", branch)
    run_git(repo_dir, "config", "user.name", "Test User")
    run_git(repo_dir, "config", "user.email", "test@example.com")
    (repo_dir / "tracked.txt").write_text("one\n", encoding="utf-8")
    run_git(repo_dir, "add", "tracked.txt")
    run_git(repo_dir, "commit", "-m", "initial")
    run_git(repo_dir, "tag", "v1.9")


def add_commit(repo_dir: Path, content: str) -> None:
    (repo_dir / "tracked.txt").write_text(content, encoding="utf-8")
    run_git(repo_dir, "add", "tracked.txt")
    run_git(repo_dir, "commit", "-m", "update")


def test_git_timestamp_is_utc_without_a_timezone_suffix():
    assert git._format_git_timestamp(0) == "1970-01-01 00:00:00"


def test_sidebar_version_timestamp_stays_on_one_line():
    sidebar_bottom = (
        PROJECT_ROOT / "webui/components/sidebar/bottom/sidebar-bottom.html"
    ).read_text(encoding="utf-8")

    assert "white-space: nowrap;" in sidebar_bottom


def test_git_version_label_shows_commit_distance_on_development(tmp_path):
    init_repo_with_tag(tmp_path, "development")
    add_commit(tmp_path, "two\n")

    info = git.get_repo_release_info(str(tmp_path))

    assert info.release is not None
    assert info.release.short_tag == "v1.9"
    assert info.release.version == "D v1.9+1"


def test_git_version_label_hides_commit_distance_on_main(tmp_path):
    init_repo_with_tag(tmp_path, "main")
    add_commit(tmp_path, "two\n")

    info = git.get_repo_release_info(str(tmp_path))

    assert info.release is not None
    assert info.release.short_tag == "v1.9"
    assert info.release.version == "M v1.9"


def test_repo_readers_leave_no_git_helpers_running(tmp_path):
    import psutil

    origin, clone = tmp_path / "origin", tmp_path / "clone"
    origin.mkdir()
    init_repo_with_tag(origin, "main")
    run_git(tmp_path, "clone", "-q", str(origin), str(clone))
    add_commit(origin, "two\n")

    def cat_file_helpers():
        return [child for child in psutil.Process().children() if "cat-file" in child.cmdline()]

    # GitPython repos sit in reference cycles, so only closing them stops the helpers before a gc pass.
    gc.disable()
    try:
        assert git.get_remote_commits_since_local(str(clone)).commits_since_local == 1
        assert git.get_repo_release_info(str(clone)).head is not None
        assert git.get_repo_status(str(clone))["last_commit"] is not None
        assert cat_file_helpers() == []
    finally:
        gc.enable()


def test_version_is_cached_until_head_or_tags_change(tmp_path, monkeypatch):
    init_repo_with_tag(tmp_path, "main")
    monkeypatch.setattr(git.files, "get_base_dir", lambda: str(tmp_path))
    monkeypatch.setattr(git, "_version_cache", (None, ""))
    reads = []
    read_info = git.get_git_info
    monkeypatch.setattr(git, "get_git_info", lambda: reads.append(1) or read_info())

    assert git.get_version() == git.get_version() == "v1.9"
    assert len(reads) == 1

    add_commit(tmp_path, "two\n")
    run_git(tmp_path, "tag", "v2.0")
    assert git.get_version() == "v2.0"
    run_git(tmp_path, "tag", "-d", "v2.0")
    assert git.get_version() == "v1.9"
    assert len(reads) == 3


@pytest.mark.skipif(os.geteuid() != 0, reason="changing file owners needs root")
def test_project_repo_owned_by_another_user_stays_usable(tmp_path):
    repo = tmp_path / "project"
    repo.mkdir()
    init_repo_with_tag(repo, "main")
    run_git(repo, "branch", "feature")
    # A sandbox or the host user creates a project's repository under their own Linux user.
    for path in (repo, *repo.rglob("*")):
        os.chown(path, 20999, 20999, follow_symlinks=False)

    status = git.get_repo_status(str(repo))
    assert "error" not in status
    assert status["current_branch"] == "main" and status["is_dirty"] is False
    assert status["last_commit"] is not None
    assert "feature" in [branch["name"] for branch in status["branches"]]
    git.switch_branch(str(repo), "feature")
    assert git.get_repo_status(str(repo))["current_branch"] == "feature"
