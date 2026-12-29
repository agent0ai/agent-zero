from git import Git, Repo
from git.exc import GitError
from giturlparse import parse
from datetime import datetime, timezone
from dataclasses import dataclass
import os
from pathlib import Path
import subprocess
import base64
from configparser import Error as ConfigError
import re
import shutil
import time
from tempfile import TemporaryDirectory
from urllib.parse import urlparse, urlsplit, urlunparse
from helpers import files
from helpers.file_transfers import rename_no_replace
from helpers.localization import Localization

BRANCH_LIST_LIMIT = 200


def strip_auth_from_url(url: str) -> str:
    """Remove any authentication info from URL."""
    if not url:
        return url
    parsed = urlparse(url)
    if not parsed.hostname:
        return url
    clean_netloc = f"[{parsed.hostname}]" if ":" in parsed.hostname else parsed.hostname
    if parsed.port:
        clean_netloc += f":{parsed.port}"
    return urlunparse((parsed.scheme, clean_netloc, parsed.path, '', '', ''))


def extract_author_repo(url: str) -> tuple[str, str]:
    parsed = parse(strip_auth_from_url(url.strip()))
    author = (parsed.owner or "").strip()
    repo = (parsed.repo or parsed.name or "").strip()
    if not parsed.valid or not author or not repo:
        raise ValueError("Could not derive plugin name from URL")
    if repo.endswith(".git"):
        repo = repo[:-4]
    if not author or not repo:
        raise ValueError("Could not derive plugin name from URL")
    return author, repo


@dataclass
class GitHeadInfo:
    hash: str
    short_hash: str
    message: str
    author: str
    committed_at: str
    authored_at: str


@dataclass
class GitReleaseInfo:
    tag: str
    short_tag: str
    version: str
    released_at: str


@dataclass
class GitRemoteReleaseInfo:
    tag: str
    commit_hash: str
    short_commit_hash: str
    released_at: str


@dataclass
class GitRemoteReleasesResult:
    is_git_repo: bool
    is_remote: bool
    author: str
    repo: str
    releases: list[GitRemoteReleaseInfo]
    error: str = ""


@dataclass
class GitRemoteCommitsInfo:
    is_git_repo: bool
    is_remote: bool
    path: str
    branch: str
    remote_branch: str
    commits_since_local: int
    last_remote_commit_at: str
    error: str = ""


@dataclass
class GitRepoReleaseInfo:
    is_git_repo: bool
    is_remote: bool
    path: str
    author: str
    repo: str
    branch: str
    head: GitHeadInfo | None
    release: GitReleaseInfo | None
    error: str = ""


def _format_git_timestamp(timestamp: int) -> str:
    return datetime.fromtimestamp(
        timestamp,
        tz=timezone.utc,
    ).strftime('%Y-%m-%d %H:%M:%S')


def _split_describe_version(describe: str) -> tuple[str, int]:
    normalized = describe.strip()
    match = re.fullmatch(r"(.+)-(\d+)-g[0-9a-f]+", normalized)
    if not match:
        return normalized, 0
    return match.group(1), int(match.group(2))


def _format_release_version(
    branch: str,
    short_tag: str,
    commits_since_tag: int,
    commit_hash: str,
) -> str:
    version_prefix = branch[0].upper() if branch else "D"
    version_core = short_tag or commit_hash[:7]

    if (
        short_tag
        and commits_since_tag > 0
        and branch.strip().lower() != "main"
    ):
        version_core = f"{short_tag}+{commits_since_tag}"

    return f"{version_prefix} {version_core}"


def get_remote_releases(author: str, repo: str) -> GitRemoteReleasesResult:
    try:
        author = author.strip()
        repo = repo.strip()

        if not author or not repo:
            return GitRemoteReleasesResult(
                is_remote=False,
                is_git_repo=False,
                author=author,
                repo=repo,
                releases=[],
                error="Both author and repo are required.",
            )

        remote_url = f"https://github.com/{author}/{repo}.git"

        env = os.environ.copy()
        env['GIT_TERMINAL_PROMPT'] = '0'

        try:
            output = Git().ls_remote('--tags', '--refs', '--', remote_url, with_extended_output=False, env=env)
        except Exception as e:
            return GitRemoteReleasesResult(
                is_remote=True,
                is_git_repo=False,
                author=author,
                repo=repo,
                releases=[],
                error=f"Git remote query failed: {str(e)}",
            )

        releases: list[GitRemoteReleaseInfo] = []

        for line in output.splitlines():
            line = line.strip()
            if not line:
                continue

            parts = line.split()
            if len(parts) != 2:
                continue

            commit_hash, ref_name = parts
            prefix = 'refs/tags/'
            if not ref_name.startswith(prefix):
                continue

            tag_name = ref_name[len(prefix):]
            releases.append(GitRemoteReleaseInfo(
                tag=tag_name,
                commit_hash=commit_hash,
                short_commit_hash=commit_hash[:7],
                released_at="",
            ))

        releases.sort(key=lambda release: release.tag, reverse=True)

        return GitRemoteReleasesResult(
            is_git_repo=True,
            is_remote=True,
            author=author,
            repo=repo,
            releases=releases,
        )
    except Exception as e:
        return GitRemoteReleasesResult(
            is_git_repo=False,
            is_remote=False,
            author=author,
            repo=repo,
            releases=[],
            error=str(e),
        )


def get_remote_commits_since_local(repo_path: str) -> GitRemoteCommitsInfo:
    repo = None
    try:
        repo = Repo(repo_path)
        if repo.bare:
            return GitRemoteCommitsInfo(
                is_git_repo=False,
                is_remote=False,
                path=repo_path,
                branch="",
                remote_branch="",
                commits_since_local=0,
                last_remote_commit_at="",
                error=f"Repository at {repo_path} is bare and cannot be used.",
            )

        if repo.head.is_detached:
            return GitRemoteCommitsInfo(
                is_git_repo=True,
                is_remote=False,
                path=repo_path,
                branch="",
                remote_branch="",
                commits_since_local=0,
                last_remote_commit_at="",
                error="Repository HEAD is detached.",
            )

        branch = repo.active_branch.name

        tracking_branch = repo.active_branch.tracking_branch()
        if tracking_branch is None:
            return GitRemoteCommitsInfo(
                is_git_repo=True,
                is_remote=False,
                path=repo_path,
                branch=branch,
                remote_branch="",
                commits_since_local=0,
                last_remote_commit_at="",
                error="Current branch has no tracking remote branch.",
            )

        remote_name = tracking_branch.remote_name
        remote = repo.remotes[remote_name]
        env = os.environ.copy()
        env['GIT_TERMINAL_PROMPT'] = '0'
        with repo.git.custom_environment(**env):
            remote.fetch(repo.active_branch.name)

        remote_commit = tracking_branch.commit
        commits = list(repo.iter_commits(f"{repo.head.commit.hexsha}..{tracking_branch.path}"))

        return GitRemoteCommitsInfo(
            is_git_repo=True,
            is_remote=True,
            path=repo_path,
            branch=branch,
            remote_branch=tracking_branch.path,
            commits_since_local=len(commits),
            last_remote_commit_at=_format_git_timestamp(remote_commit.committed_date) if commits else "",
        )
    except Exception as e:
        return GitRemoteCommitsInfo(
            is_git_repo=False,
            is_remote=False,
            path=repo_path,
            branch="",
            remote_branch="",
            commits_since_local=0,
            last_remote_commit_at="",
            error=str(e),
        )
    finally:
        if repo is not None:
            repo.close()


def get_repo_release_info(repo_path: str) -> GitRepoReleaseInfo:
    repo = None
    try:
        repo = Repo(repo_path)
        if repo.bare:
            return GitRepoReleaseInfo(
                is_git_repo=False,
                is_remote=False,
                path=repo_path,
                author="",
                repo="",
                branch="",
                head=None,
                release=None,
                error=f"Repository at {repo_path} is bare and cannot be used.",
            )

        commit = repo.head.commit
        author = ""
        repo_name = ""
        is_remote = False

        try:
            if repo.remotes:
                author, repo_name = extract_author_repo(repo.remotes.origin.url)
                is_remote = bool(author and repo_name)
        except Exception:
            author = ""
            repo_name = ""
            is_remote = False

        branch = ""
        try:
            branch = repo.active_branch.name if repo.head.is_detached is False else ""
        except Exception:
            branch = ""

        tag = ""
        short_tag = ""
        release_time = ""
        commits_since_tag = 0
        try:
            tag = repo.git.describe(tags=True, always=True)
            short_tag, commits_since_tag = _split_describe_version(tag)

            tag_ref = next((t for t in repo.tags if t.name == short_tag), None)
            if tag_ref:
                release_commit = tag_ref.commit
                release_time = _format_git_timestamp(release_commit.committed_date)
        except Exception:
            tag = ""
            short_tag = ""
            release_time = ""
            commits_since_tag = 0

        version = _format_release_version(
            branch,
            short_tag,
            commits_since_tag,
            commit.hexsha,
        )

        return GitRepoReleaseInfo(
            is_git_repo=True,
            is_remote=is_remote,
            path=repo_path,
            author=author,
            repo=repo_name,
            branch=branch,
            head=GitHeadInfo(
                hash=commit.hexsha,
                short_hash=commit.hexsha[:7],
                message=str(commit.message).split("\n")[0][:200],
                author=str(commit.author),
                committed_at=_format_git_timestamp(commit.committed_date),
                authored_at=_format_git_timestamp(commit.authored_date),
            ),
            release=GitReleaseInfo(
                tag=tag,
                short_tag=short_tag,
                version=version,
                released_at=release_time,
            ),
        )
    except Exception as e:
        return GitRepoReleaseInfo(
            is_git_repo=False,
            is_remote=False,
            path=repo_path,
            author="",
            repo="",
            branch="",
            head=None,
            release=None,
            error=str(e),
        )
    finally:
        if repo is not None:
            repo.close()


def get_git_info():
    # Get the current working directory (assuming the repo is in the same folder as the script)
    repo_path = files.get_base_dir()

    state = get_repo_release_info(repo_path)
    if not state.is_git_repo:
        raise ValueError(state.error or f"Repository at {repo_path} is not usable.")

    return {
        "branch": state.branch,
        "commit_hash": state.head.hash if state.head else "",
        "commit_time": state.head.committed_at if state.head else "",
        "tag": state.release.tag if state.release else "",
        "short_tag": state.release.short_tag if state.release else "",
        "version": state.release.version if state.release else "",
    }

_version_cache: tuple[object, str] = (None, "")


def _mtime_ns(path: Path) -> int:
    try:
        return path.stat().st_mtime_ns
    except OSError:
        return 0


def _version_state(repo_path: str) -> object:
    """HEAD plus the refs a commit, checkout, pull or tag change rewrites."""
    try:
        git_dir = Path(repo_path, ".git")
        if git_dir.is_file():  # worktree or submodule: "gitdir: <path>"
            git_dir = Path(repo_path, git_dir.read_text().partition(":")[2].strip())
        common = git_dir / "commondir"
        common_dir = git_dir / common.read_text().strip() if common.is_file() else git_dir
        head = (git_dir / "HEAD").read_text().strip()
    except OSError:
        return None
    refs = [common_dir / "packed-refs", common_dir / "refs" / "tags"]
    if head.startswith("ref: "):
        refs.append(common_dir / head[5:])
    return head, tuple(_mtime_ns(ref) for ref in refs)


def get_version():
    global _version_cache
    state = _version_state(files.get_base_dir())
    if state is not None and _version_cache[0] == state:
        return _version_cache[1]
    try:
        git_info = get_git_info()
        version = str(git_info.get("short_tag", "")).strip() or "unknown"
    except Exception:
        version = "unknown"
    _version_cache = (state, version)
    return version


def is_official_agent_zero_repo() -> bool:
    """Return True when origin points to agent0ai/agent-zero."""
    try:
        repo = Repo(files.get_base_dir())
        if not repo.remotes:
            return False

        remote_url = strip_auth_from_url(repo.remotes.origin.url).lower().rstrip("/")

        if remote_url.endswith(".git"):
            remote_url = remote_url[:-4]

        allowed_repos = [
            "agent0ai/agent-zero",
            "frdel/agent-zero",
        ]
        return any(
            remote_url.endswith(f"github.com/{repo_name}")
            or remote_url.endswith(f"github.com:{repo_name}")
            for repo_name in allowed_repos
        )
    except Exception:
        return False


def clone_repo(url: str, dest: str, token: str | None = None, *options: str):
    """Clone a git repository. Uses http.extraHeader for token auth (never stored in URL/config)."""
    cmd = ['git']
    
    if token:
        # GitHub Git HTTP requires Basic Auth, not Bearer
        auth_string = f"x-access-token:{token}"
        auth_base64 = base64.b64encode(auth_string.encode()).decode()
        cmd.extend(['-c', f'http.extraHeader=Authorization: Basic {auth_base64}'])
    
    cmd.extend(['clone', '--progress', *options, '--', url, dest])
    
    env = os.environ.copy()
    env['GIT_TERMINAL_PROMPT'] = '0'
    
    result = subprocess.run(cmd, capture_output=True, text=True, env=env)
    
    if result.returncode != 0:
        details = [line for line in result.stderr.splitlines() if not line.startswith("Cloning into")]
        error_msg = "\n".join(details).strip() or result.stdout.strip() or 'Unknown error'
        raise Exception(f"Git clone failed: {error_msg}")
    
    return Repo(dest)


def _validate_remote_url(value: str) -> str:
    message = "Enter an HTTP(S) or SSH Git URL without embedded credentials."
    url = value.strip() if isinstance(value, str) else ""
    if not url or re.search(r"[\s\x00-\x1f\x7f\\?#]", url):
        raise ValueError(message)

    if re.fullmatch(r"[\w.-]+@(?:[\w.-]+|\[[0-9a-fA-F:]+\]):(?!:).+", url):
        return url

    try:
        parsed = urlsplit(url)
        if (
            parsed.scheme in {"http", "https", "ssh"}
            and parsed.hostname
            and parsed.path.strip("/")
            and parsed.password is None
            and (parsed.scheme == "ssh" or parsed.username is None)
            and parsed.port != 0
        ):
            return url
    except ValueError:
        pass
    raise ValueError(message)


def _project_repo(path: str | Path) -> Repo:
    """Open a project folder's repository even when another Linux user owns its files.

    A sandbox or the host user creates files under their own user; Git would otherwise refuse the folder.
    """
    repo = Repo(path, expand_vars=False)
    count = int(os.environ.get("GIT_CONFIG_COUNT") or 0)
    repo.git.update_environment(**{
        "GIT_CONFIG_COUNT": str(count + 1),
        f"GIT_CONFIG_KEY_{count}": "safe.directory",
        f"GIT_CONFIG_VALUE_{count}": str(repo.working_tree_dir or path),
    })
    return repo


def clone_into(path: Path, url: str, token: str = "", *, exclude: str) -> None:
    """Clone into an existing folder that has no repository, keeping its files."""
    url = _validate_remote_url(url)
    git_dir = path / ".git"
    if os.path.lexists(git_dir):
        raise ValueError("This project already has a Git repository.")
    with TemporaryDirectory(prefix=".git-clone-", dir=path) as staging:
        clone_repo(url, staging, token, "--no-checkout", "--template=")
        info = Path(staging, ".git", "info")
        info.mkdir(exist_ok=True)
        (info / "exclude").write_text(f"/{exclude}/\n", encoding="utf-8")
        try:
            rename_no_replace(Path(staging, ".git"), git_dir)
        except FileExistsError:
            raise ValueError("This project already has a Git repository.") from None

    with _project_repo(path) as repo:
        if not repo.head.is_valid():
            return  # Empty repository: the project files become its first changes.
        try:
            repo.git.read_tree("-mu", "HEAD")  # Refuses to overwrite files already in the folder.
        except GitError:
            shutil.rmtree(git_dir)
            raise ValueError("Some project files have the same names as files in the repository. "
                             "Move them, then clone again.") from None


class DirtyTreeConflictError(Exception):
    """Raised when a plugin update conflicts with local commits or edits."""

    def __init__(self, conflicting_files: list[str]):
        super().__init__(
            "Local changes conflict with the update. "
            "Your plugin was restored without applying the update."
        )
        self.conflicting_files = conflicting_files


def _list_dirty_tracked_files(repo: "Repo") -> list[str]:
    """Return tracked files with uncommitted modifications."""
    changed = {d.a_path for d in repo.index.diff(None)}
    changed.update(d.a_path for d in repo.index.diff("HEAD"))
    return sorted(p for p in changed if p)


def update_repo(repo_path: str, auto_stash: bool = True) -> Repo:
    """Update from the tracking branch, rebasing local commits onto upstream.

    When `auto_stash` is True (default) and the working tree has uncommitted
    changes to tracked files, those changes are stashed before the rebase and
    reapplied afterwards. If they conflict with the update, the repo and local
    edits are restored to their original state before `DirtyTreeConflictError`
    is raised.
    """
    repo = Repo(repo_path)
    if repo.bare:
        raise ValueError(f"Repository at {repo_path} is bare and cannot be updated.")

    if repo.head.is_detached:
        raise ValueError("Repository HEAD is detached.")

    if any(os.path.exists(os.path.join(repo.git_dir, name)) for name in (
        "rebase-merge", "rebase-apply", "MERGE_HEAD", "CHERRY_PICK_HEAD", "REVERT_HEAD",
    )):
        raise ValueError("A Git operation is already in progress. Finish or abort it before updating.")

    tracking_branch = repo.active_branch.tracking_branch()
    if tracking_branch is None:
        raise ValueError("Current branch has no tracking remote branch.")

    env = os.environ.copy()
    env['GIT_TERMINAL_PROMPT'] = '0'

    dirty_files = _list_dirty_tracked_files(repo) if auto_stash else []
    original_head = repo.head.commit.hexsha
    if dirty_files:
        stash_msg = f"a0-auto-stash-{int(time.time())}"
        repo.git.stash("push", "-m", stash_msg, "--", *dirty_files)

    def restore_original_state():
        repo.git.reset("--hard", original_head)
        if dirty_files:
            repo.git.stash("pop", "--index")

    try:
        with repo.git.custom_environment(**env):
            repo.remotes[tracking_branch.remote_name].fetch(tracking_branch.remote_head)
            repo.git.rebase("--no-autostash", "--no-update-refs", tracking_branch.path)
    except Exception as error:
        conflicting_files = sorted(repo.index.unmerged_blobs())
        if any(os.path.exists(os.path.join(repo.git_dir, name)) for name in (
            "rebase-merge", "rebase-apply",
        )):
            repo.git.rebase("--abort")
        if dirty_files:
            restore_original_state()
        if conflicting_files:
            raise DirtyTreeConflictError(conflicting_files) from error
        raise

    if dirty_files:
        try:
            repo.git.stash("pop")
        except Exception as error:
            conflicting_files = sorted(repo.index.unmerged_blobs()) or dirty_files
            restore_original_state()
            raise DirtyTreeConflictError(conflicting_files) from error

    return repo


def get_repo_status(repo_path: str) -> dict:
    """Get Git repository status, ignoring A0 project metadata files."""
    repo = None
    try:
        repo = _project_repo(repo_path)
        if repo.bare:
            return {"is_git_repo": False, "error": "Repository is bare"}

        # Remote URL (always strip auth info for security)
        remote_url = ""
        try:
            remote_url = strip_auth_from_url(repo.remotes.origin.url)
        except (AttributeError, ConfigError, ValueError):
            pass

        # Current branch
        try:
            current_branch = repo.active_branch.name if not repo.head.is_detached else f"HEAD@{repo.head.commit.hexsha[:7]}"
        except Exception:
            current_branch = "unknown"

        # Check dirty status, excluding A0 metadata
        try:
            # Without rename detection, each changed path occupies one NUL-delimited record.
            status = repo.git.status(
                "--porcelain=v1", "-z", "--untracked-files=all", "--no-renames",
                "--", ".", ":(exclude,top).a0proj",
                env={"GIT_OPTIONAL_LOCKS": "0"},
            )
            worktree_status = {
                "is_dirty": bool(status),
                "untracked_count": sum(record.startswith("?? ") for record in status.split("\0")),
            }
        except (GitError, OSError):
            worktree_status = {"error": "Git status unavailable."}

        web_url = repo_web_url(remote_url)
        last_commit = None
        try:
            commit = repo.head.commit
            last_commit = {
                "hash": commit.hexsha[:7],
                "url": web_url and f"{web_url}/commit/{commit.hexsha}",
                "message": str(commit.message).split("\n")[0][:80],
                "author": str(commit.author),
                "date": datetime.fromtimestamp(
                    commit.committed_date,
                    tz=Localization.get().get_tzinfo(),
                ).strftime('%Y-%m-%d %H:%M %Z')
            }
        except Exception:
            pass

        try:
            trees = _worktrees(repo)
            branches = _branch_targets(repo, trees)
        except (GitError, OSError):
            trees, branches = [], []

        return {
            "is_git_repo": True,
            "remote_url": remote_url,
            "web_url": web_url,
            "current_branch": current_branch,
            "branches": branches,
            "worktrees": trees if len(trees) > 1 else [],
            **worktree_status,
            "last_commit": last_commit
        }
    except Exception as e:
        return {"is_git_repo": False, "error": str(e)}
    finally:
        if repo is not None:
            repo.close()


def repo_web_url(url: str) -> str:
    """Browser address of an HTTP(S) or SSH remote, or an empty string."""
    if match := re.fullmatch(r"[\w.-]+@([\w.-]+):(?!/)(.+)", url):
        url = "ssh://{}/{}".format(*match.groups())
    parsed = urlsplit(url)
    if parsed.scheme not in {"http", "https", "ssh"} or not parsed.hostname:
        return ""
    if parsed.scheme == "ssh":
        url = f"https://{parsed.hostname}{parsed.path}"
    return strip_auth_from_url(url).removesuffix("/").removesuffix(".git")


def _worktrees(repo: Repo) -> list[dict]:
    current = Path(repo.working_tree_dir).resolve()
    trees = []
    for record in repo.git.worktree("list", "--porcelain", "-z").split("\0\0"):
        fields = dict(item.partition(" ")[::2] for item in record.split("\0") if item)
        if "worktree" in fields and "bare" not in fields:
            path = Path(fields["worktree"]).resolve()
            trees.append({"folder": path.name, "branch": fields.get("branch", "").removeprefix("refs/heads/"),
                          "current": path == current})
    return trees


def _branch_targets(repo: Repo, trees: list[dict]) -> list[dict]:
    """Local branches, then remote branches without a local copy, most recent first."""
    busy = {tree["branch"]: tree["folder"] for tree in trees if tree["branch"] and not tree["current"]}
    refs = repo.git.for_each_ref("--sort=-committerdate", "--format=%(refname)", "refs/heads", "refs/remotes")
    local, remote = [], []
    for ref in refs.splitlines():
        if ref.startswith("refs/heads/"):
            local.append(ref.removeprefix("refs/heads/"))
        elif ref.count("/") > 2 and not ref.endswith("/HEAD"):
            remote.append(ref.removeprefix("refs/remotes/"))

    targets = [{"name": name, "worktree": busy.get(name, "")} for name in local[:BRANCH_LIST_LIMIT]]
    known = set(local)
    untracked = [name for name in remote if name.split("/", 1)[1] not in known]
    targets += [{"name": name, "remote": True} for name in untracked[:BRANCH_LIST_LIMIT]]
    return targets


def switch_branch(repo_path: str, name: str) -> None:
    """Switch to a listed branch; remote branches get a local tracking branch."""
    with _project_repo(repo_path) as repo:
        target = next((b for b in _branch_targets(repo, _worktrees(repo)) if b["name"] == name), None)
        if not target:
            raise ValueError("Choose a branch from the list.")
        if target.get("worktree"):
            raise ValueError(f"{name} is checked out in {target['worktree']}. Open that project to work on it.")
        try:
            if target.get("remote"):
                repo.git.switch("--track", name)
            else:
                repo.git.switch("--no-guess", name)
        except GitError as e:
            detail = str(getattr(e, "stderr", "") or e)
            if "would be overwritten" in detail:
                raise ValueError(f"Commit or stash your changes before switching to {name}.") from None
            raise ValueError(f"Git could not switch to {name}.") from None
