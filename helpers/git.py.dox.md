# git.py DOX

## Purpose

- Own the `git.py` helper module.
- This module reads local and remote Git release/commit metadata safely.
- Keep this file-level DOX profile synchronized with `git.py` because this directory is intentionally flat.

## Ownership

- `git.py` owns the runtime implementation.
- `git.py.dox.md` owns durable notes about responsibilities, contracts, side effects, and verification for that implementation.
- Classes:
- `GitHeadInfo` (no explicit base class)
- `GitReleaseInfo` (no explicit base class)
- `GitRemoteReleaseInfo` (no explicit base class)
- `GitRemoteReleasesResult` (no explicit base class)
- `GitRemoteCommitsInfo` (no explicit base class)
- `GitRepoReleaseInfo` (no explicit base class)
- Top-level functions:
- `strip_auth_from_url(url: str) -> str`: Remove any authentication info from URL.
- `extract_author_repo(url: str) -> tuple[str, str]`
- `_format_git_timestamp(timestamp: int) -> str`
- `_split_describe_version(describe: str) -> tuple[str, int]`
- `_format_release_version(branch: str, short_tag: str, commits_since_tag: int, commit_hash: str) -> str`
- `get_remote_releases(author: str, repo: str) -> GitRemoteReleasesResult`
- `get_remote_commits_since_local(repo_path: str) -> GitRemoteCommitsInfo`
- `get_repo_release_info(repo_path: str) -> GitRepoReleaseInfo`
- `get_git_info()`
- `get_version()`
- `is_official_agent_zero_repo() -> bool`: Return True when origin points to agent0ai/agent-zero.
- `clone_repo(url: str, dest: str, token: str | None=..., *options: str)`: Clone a git repository with extra `git clone` options. Uses http.extraHeader for token auth (never stored in URL/config).
- `clone_into(path: Path, url: str, token: str=..., *, exclude: str)`: Clone into an existing folder that has no repository, keeping its files.
- `DirtyTreeConflictError`: Reports the conflicting files when a plugin update is rolled back because local commits or edits conflict with upstream.
- `update_repo(repo_path: str, auto_stash: bool = True) -> Repo`: Fetches the configured tracking branch and rebases local commits, temporarily stashing tracked edits. Aborts its own failed rebase and restores original commits and edits before reporting conflicts; refuses pre-existing Git operations.
- `get_repo_status(repo_path: str) -> dict`: Get Git repository status, ignoring A0 project metadata files.
- `repo_web_url(url: str) -> str`: Browser address of an HTTP(S) or SSH remote, or an empty string.
- `switch_branch(repo_path: str, name: str) -> None`: Switch to a branch listed by status; remote-only branches get a local tracking branch.

## Runtime Contracts

- Helper modules own reusable framework APIs and must preserve public callers unless all callers, tests, and docs are updated together.
- Git commit and release timestamp strings produced by `_format_git_timestamp` use UTC and omit a timezone suffix.
- `clone_into` accepts credential-free HTTP(S) and SSH URLs and refuses folders that already have `.git`. It clones without checkout and with an empty template into a staging folder, adds the specified local exclude, and publishes `.git` with a no-replace rename, so concurrent requests cannot both win. It then checks out the default branch only when no existing file would be overwritten; otherwise it removes the new `.git` and leaves the folder unchanged. An empty remote leaves the folder's files as the first changes.
- Project status uses one read-only Git status query for worktree and index changes, excluding root `.a0proj` metadata. It reports the branch before the first commit and retains repository details when the worktree query fails.
- Project status adds `web_url`, a last-commit `url` when the remote maps to a browser address, `branches` (local first, then remote branches without a local copy, newest first, 200 each, with the folder of any other worktree holding a local branch), and `worktrees` only when more than one exists.
- `switch_branch` accepts only names from that list, refuses branches checked out in another worktree, never guesses remote names for local switches, and reports overwrite conflicts as a request to commit or stash. It does not fetch.
- `get_version()` caches the A0 checkout's short tag per repository state: HEAD's content plus the modification times of the current branch ref, `packed-refs` and `refs/tags` in the common Git directory (worktree and submodule `.git` files resolve through `gitdir`/`commondir`). Commits, checkouts, pulls and tag changes recompute it; an unreadable `.git` is never cached. Settings normalization calls it on every `get_settings()`, so keep the cache-hit path to a few `stat` calls.
- Helpers that open a `Repo` only to read from it close it before returning. GitPython repos sit in reference cycles, so an unclosed one keeps its `git cat-file` helper processes until a garbage-collection pass. `update_repo` and `clone_repo` return their `Repo` to the caller.
- Update rollback restores staged edits with the stash index and preserves existing stash entries. Tracked A0 metadata participates in stashing so rollback cannot discard it. Rebase disables Git autostash and updates to other branch refs.
- Update this file whenever public functions, classes, persistence behavior, path/security assumptions, side effects, or cross-module contracts change.
- Observed side-effect areas: filesystem writes, filesystem deletion, network calls, subprocess/runtime control, plugin state, settings/state persistence, secret handling.
- Imported dependency areas include: `base64`, `dataclasses`, `datetime`, `git`, `giturlparse`, `helpers`, `helpers.localization`, `os`, `re`, `subprocess`, `urllib.parse`.

## Key Concepts

- Important called helpers/classes observed in the source: `urlparse`, `urlunparse`, `parse`, `strip`, `repo.endswith`, `datetime.fromtimestamp.strftime`, `describe.strip`, `re.fullmatch`, `files.get_base_dir`, `get_repo_release_info`, `os.environ.copy`, `subprocess.run`, `Repo`, `repo.active_branch.tracking_branch`, `strip_auth_from_url`, `ValueError`, `match.group`, `branch.upper`, `author.strip`, `repo.strip`.
- Keep request/response, tool, or helper semantics documented here at the same time as source changes.

## Work Guidance

- Preserve public helper APIs used by core code and plugins unless every caller is updated.
- Keep path, auth, secret, persistence, network, and subprocess behavior explicit and bounded.
- Prefer adding cohesive helper functions here only when behavior is reused across modules.

## Verification

- Run targeted tests for changed helper behavior; run security regressions for auth, filesystem, WebSocket, tunnel, upload, or secret-handling helpers.
- Related tests observed by source search:
  - `tests/test_docker_release_plan.py`
  - `tests/test_git_version_label.py`
  - `tests/test_model_config_api_keys.py`
  - `tests/test_model_config_project_presets.py`
  - `tests/test_model_search.py`
  - `tests/test_oauth_github_copilot.py`
  - `tests/test_oauth_providers.py`
  - `tests/test_onboarding_static.py`

## Child DOX Index

No child DOX files.
