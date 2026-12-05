# Claude Code

Delegate through the `a0_harness.py` helper. It runs the user's own installed `claude` binary in headless mode; Claude Code keeps its login, tools, permissions and billing. The Account Rules in `SKILL.md` apply to every step here.

Never install or update Claude Code, and never sign in for the user. If it is missing or signed out, relay the instruction the helper prints and wait.

## Install The Helper

The helper is one standard-library Python file, version `1`. It lives in `.a0-harness/` at the root of the workspace it runs in.

Container:

```bash
mkdir -p /a0/usr/.a0-harness && cp /a0/plugins/_orchestrator/skills/orchestrator/scripts/a0_harness.py /a0/usr/.a0-harness/
```

Host: write it with `text_editor`, `destination: host`, `action: write`, `path: <host workspace>/.a0-harness/a0_harness.py`, and this exact `content` (Agent Zero expands it; do not retype the file):

```text
§§include(/a0/plugins/_orchestrator/skills/orchestrator/scripts/a0_harness.py)
```

Check before each first use in a chat, and reinstall when the file is missing or prints another version:

```bash
python3 .a0-harness/a0_harness.py --version
```

On Windows hosts use `python` and PowerShell paths. Below, `H` stands for `python3 <workspace>/.a0-harness/a0_harness.py`.

## Settings

Read the `claude` block of `/a0/usr/plugins/_orchestrator/config.json` in the container. Missing file or key means the default.

| Setting | Flag | Default |
| --- | --- | --- |
| `auth_mode` | `--auth-mode` | `subscription` |
| `max_concurrency` | `--max-concurrency` | `1` |
| `permission_mode` | `--permission-mode` | `acceptEdits` |
| `allowed_tools` | `--allowed-tools` | none |
| `model` | `--model` | none |
| `binary` | `--binary` | `claude` |

Pass `--auth-mode` exactly as configured. Never choose `api_key` yourself, and never change it to get past an error or a usage limit; billing mode is the user's decision in Settings > External Services > Orchestrator.

- `subscription`: the helper removes every model-provider API key from Claude Code's environment so the user's plan is billed, not an API account.
- `api_key`: the helper passes only `ANTHROPIC_API_KEY`, when set; a Claude Code Console login also counts. In the container, load it without printing it: `set -a; . /a0/usr/.env; set +a`. On the host, the user sets it in their own environment.

Do not raise `--permission-mode` beyond the configured value. If the task needs more, tell the user which setting to change.

## Preflight

```bash
H preflight --auth-mode subscription
```

One JSON line. When `ok` is false, relay `message` to the user, and `user_command` when present, then stop and wait:

| `error` | Tell the user |
| --- | --- |
| `not_installed` | Install Claude Code themselves from the printed link. |
| `version_too_old` | Update Claude Code themselves. |
| `not_logged_in` | Run `claude auth login` in their own terminal on that machine (or, in `api_key` mode, set `ANTHROPIC_API_KEY`), then tell you when done. |
| `auth_mode_mismatch` | Claude Code is signed in for a different billing mode than the one selected. They choose which to change. |

## Run

Write a self-contained brief to a file: goal, repo path and target files, constraints, verification commands, expected output. Then:

```bash
H run --workdir "$WORKDIR" --task-file "$WORKDIR/.a0-harness/task.md" --auth-mode subscription --max-concurrency 1 --permission-mode acceptEdits
```

Start it in a shell session and poll that session; do not wrap it in a timeout. Add `--quiet` to print only the helper's own lines.

stdout is JSON lines only. Lines with `"type": "a0_harness"` are the helper's:

- `preflight`: the same check as above; the run stops here when it fails.
- `command`: the exact `claude` command line, working directory and task file.
- `result`: always last. `ok`, `final_message`, `session_id`, `exit_code`, `permission_denials`, `rate_limit`.

Every other line is a Claude Code event passed through unchanged. Filter with `jq 'select(.type == "a0_harness")'` or a short Python script.

After `result`:

- Verify important changes yourself (diff, tests) before reporting success.
- Follow up in the same conversation with `--session <session_id>` and a new task file.
- `permission_denials` lists tools Claude Code refused under its permission mode. Report them; the user decides whether to allow more.
- `error: rate_limited`: stop. Tell the user the reset time from `message`. Do not retry, do not switch accounts or billing mode, and do not hand the task to another harness to get around the limit unless the user asks.
- `error: busy`: the concurrency cap is reached. Wait for the running delegation or ask the user; plan limits assume ordinary individual use.

```bash
H status    # running delegations
H cancel    # stop them
```

## Usage Readings

The Welcome screen can show the user's remaining 5-hour and 7-day Claude plan windows. The reading comes from Claude Code's own status line, cached in `.a0-harness/usage/claude-code.json`; it is never a live query, and it refreshes only while the user has an interactive Claude Code session open (headless runs do not update it). It reaches the Welcome screen when the helper's workspace is the Agent Zero storage folder.

Installing the collector changes the user's `~/.claude/settings.json`, so it is opt-in:

1. Run `H statusline-install`. It writes nothing and prints the exact change (`settings`, `before`, `after`).
2. Show that change to the user and ask.
3. Only after a yes: `H statusline-install --yes`.

An existing status line keeps rendering unchanged. `H statusline-uninstall` restores the previous setting.

## Direct Calls

Call `claude` directly only for an option the helper does not expose. Then apply the same rules yourself: remove provider API keys from its environment in subscription mode, keep the configured permission mode, never start plain `claude` (it opens a full-screen TUI), and stop on a rejected usage limit.
