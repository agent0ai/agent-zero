# Agent Client Protocol Plugin DOX

## Purpose

- Own Agent Zero's Agent Client Protocol (ACP) support in both directions: editors driving Agent Zero through `a0 acp`, and Agent Zero delegating to external ACP agents such as Claude Code or Codex.

## Ownership

- `api/session.py` owns ACP session metadata (cwd, mode, history) for editor sessions; the connector owns the ACP wire protocol for that direction.
- `skills/acp-agents/SKILL.md` owns delegation instructions and account rules; `skills/acp-agents/scripts/acp_agent.py` owns the ACP client, the agent table, permission policy and session continuation.
- `extensions/python/tool_execute_before/_60_acp_agent_step.py` names delegation steps for the WebUI.
- `default_config.yaml` owns editor-session defaults.
- `webui/config.html` owns the settings screen.

## Local Contracts

- Delegation has no tool. The agent includes `acp_agent.py` with `§§include` in a `code_execution_tool` `runtime=python` call and calls `run(...)`, either on the connected host (`destination=host`, using A0 CLI's own interpreter) or in the container.
- `acp_agent.py` is self-contained and standard library only, because it runs on any A0 CLI host. It advertises no fs or terminal client capability, so agents use their own tools where they run.
- Claude Code runs through `claude-agent-acp` with `CLAUDE_CODE_EXECUTABLE=claude`, and Pi through `pi-acp`, so the user's own install and sign-in are used. Each built-in entry lists the programs its adapter launches; a missing one is reported, never installed.
- Permission policy: `all` (the default for every agent) approves everything, so agents behave as in their own terminal. `edits` approves only read/edit/search/think requests whose locations, from the request or the earlier tool call, are inside `cwd`.
- When a program is missing from PATH on POSIX hosts, the script retries with PATH from the user's login shell, because hosts started from a GUI (A0 Launcher) miss what shell rc files add.
- `auth_required` (-32000) prints a request for the user to sign in with the agent's own login. Agent stderr is shown only when a run fails.
- `session=` continues through `session/resume`, then `session/load` with replay suppressed, else a new session. Output ends with `[<title> session <id>, stop reason: <reason>]`.
- Output is a live transcript so the step shows progress while the agent works: a first `<title> · <cwd>` line before the agent starts, then the agent's messages as they stream and one `· <title>` line per tool call when it completes or fails, using its latest title folded to one line of at most 100 characters. A blank line separates prose from tool lines.
- A `code_execution_tool` call that includes `acp_agent.py` gets a `title` log value of `<agent title>: <brief>`, parsed from the logged code's first `run(...)` call; unparsable code keeps the default step title.
- The skill's account rules (no sign-in, credentials, vendor calls or account switching; whole tasks only) bind every delegation.

## Work Guidance

- Keep vendor-specific behavior in the `AGENTS` table, not in code paths.
- Pin exact npx adapter versions from the ACP registry, never `latest`, so a compromised release cannot reach users unreviewed; npx still resolves the adapter's own dependencies by semver. Before each release, compare the pins with the registry and bump them after reviewing the changelog for security fixes.
- Built-in agents are the widely used harnesses with maintained ACP support; others run through `command=` rather than growing the table.

## Verification

- `python -m pytest plugins/_a0_acp/tests -q` covers sessions, legacy migration and `acp_agent.py` against a fake ACP subprocess: transcript, policy, continuation, sign-in, missing agents and step titles.
- Live: an editor `a0 acp` session asking Agent Zero to delegate to `claude` exercises the skill, host code execution and Claude Code end to end.

## Child DOX Index

No child DOX files.
