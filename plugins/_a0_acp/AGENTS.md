# Agent Client Protocol Plugin DOX

## Purpose

- Own Agent Zero's Agent Client Protocol (ACP) support in both directions: editors driving Agent Zero through `a0 acp`, and Agent Zero delegating to external ACP agents such as Claude Code or Codex.

## Ownership

- `api/session.py` owns ACP session metadata (cwd, mode, history) for editor sessions; the connector owns the ACP wire protocol for that direction.
- `skills/acp-agents/SKILL.md` owns delegation instructions and account rules; `skills/acp-agents/scripts/acp_agent.py` owns the ACP client, the agent table, permission policy and session continuation.
- `helpers/agent_steps.py` owns how a delegation appears in the chat: the step title and the agent's actions and messages as steps. The `tool_execute_before` and `tool_output_update` extensions only call it; `extensions/webui/` owns the `ACP` and `MSG` step rendering and styles.
- `default_config.yaml` owns editor-session defaults.
- `webui/config.html` owns the settings screen: the two ways to work with coding agents, then the editor-session settings.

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
- While that call's output arrives, each transcript item after the header becomes one flat process step, logged once and updated while it grows: `acp_action` for a `· <title>` line (title only) and `acp_message` for the agent's prose (full text as content). Parsing stops at the session line, so wrapper output is not logged. The transcript format and this parser change together.
- Run state lives in the chat context's unsaved `_acp_agent_runs` data, keyed by destination and session. `runtime=output` polls keep following when their output still starts with the header (connected-host polls do; container polls return only new output, so their later steps are not logged). Any other command in that session ends the run.
- The settings screen opens with two cards that switch what is shown below them. "Agent Zero leads" (delegation) is the built-in, normal way and the default view; it shows the editor-session settings. The page opens on "Direct chat" when the URL hash is `#direct-chat`, which every pointer to direct chat sets and the page clears. "Direct chat" belongs to the community plugin with the fixed key `acp_direct_chat`: read its state from `plugins_list`, and show a button that opens its Plugin Hub detail page by key when missing (with a forced Index refresh if a cached entry is missing), an enablement hint when installed but turned off, and where to pick an agent plus a button that opens the plugin's own settings when on.
- The "Agent Zero leads" view shows the editor-session settings under "Editor sessions" and ends, at the very bottom, with the section for using this instance as an agent inside an ACP-capable editor or another agent: the `a0 acp --host` command with the address the page was opened at, a Copy button, and a line that says where that address works: on this computer when it is a loopback address, otherwise on any computer that can open it. Never present a loopback address as reachable from elsewhere.
- Agent Zero's profile and model preset settings must never be visible in the "Direct chat" view, which says instead that they do not apply there. Default agent profile and Default model preset are dropdowns filled from `/agents` and `model_presets`, with an empty "Same as new chats" choice.
- `agent_profile` is applied by A0 CLI when it creates the session. `model_preset` is applied by `api/session.py` the first time a chat is configured as an ACP session, only while the preset exists, per-chat overrides are allowed and the chat has no override yet. Never install or enable it from this screen, never look it up by tag, and never claim Agent Zero's tools or memory work in a direct chat.
- The skill's account rules (no sign-in, credentials, vendor calls or account switching; whole tasks only) bind every delegation.

## Work Guidance

- Keep vendor-specific behavior in the `AGENTS` table, not in code paths.
- Pin exact npx adapter versions from the ACP registry, never `latest`, so a compromised release cannot reach users unreviewed; npx still resolves the adapter's own dependencies by semver. Before each release, compare the pins with the registry and bump them after reviewing the changelog for security fixes.
- Built-in agents are the widely used harnesses with maintained ACP support; others run through `command=` rather than growing the table. Cursor became Grok Build on 2026-11-30, so the table has `grok` only; the older Cursor CLI (`agent acp`) is reached through `command=`. Grok Build runs the user's own `grok` (`grok agent stdio`), the unified CLI of version 2 or newer; the npm package still ships the pre-merge 1.x CLI, so it is not started through npx.

## Verification

- `python -m pytest plugins/_a0_acp/tests -q` covers sessions, legacy migration and `acp_agent.py` against a fake ACP subprocess: transcript, policy, continuation, sign-in, missing agents, step titles and logged steps.
- Live: an editor `a0 acp` session asking Agent Zero to delegate to `claude` exercises the skill, host code execution and Claude Code end to end.

## Child DOX Index

No child DOX files.
