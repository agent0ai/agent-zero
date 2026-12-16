# Agent Client Protocol Plugin DOX

## Purpose

- Own Agent Zero's Agent Client Protocol (ACP) support: editors driving Agent Zero through `a0 acp`, Agent Zero delegating to external ACP agents such as Claude Code or Codex, and direct chat, where such an agent answers a chat itself.

## Ownership

- `api/session.py` owns ACP session metadata (cwd, mode, history) for editor sessions; the connector owns the ACP wire protocol for that direction.
- `skills/acp-agents/SKILL.md` owns delegation instructions and account rules; `skills/acp-agents/scripts/acp_agent.py` owns the ACP client, the agent table, permission policy and session continuation.
- `helpers/agent_steps.py` owns how a delegation appears in the chat: the step title and the agent's actions and messages as steps. The `tool_execute_before` and `tool_output_update` extensions only call it; `extensions/webui/` owns the `ACP` and `MSG` step rendering and styles.
- `helpers/direct_chat.py` owns direct chat: which agent answers a chat, the turn, new-chat adoption, chat naming and the user's own agents. `helpers/direct_chat_client.py` is its standard-library ACP client, run where the agent lives. `api/direct_chat.py` is the per-chat API; the `monologue/start` and `user_message_ui` extensions only call the helper.
- `webui/direct-chat-store.js` and `extensions/webui/model-context-strip-end/acp-direct-chat.html` own the agent picker and its usage chip; `webui/assets/` holds the agents' logos with their attribution.
- `default_config.yaml` owns editor-session defaults and the direct chat settings (`direct_chat`, `new_chats`, `custom_agents`).
- `webui/config.html` owns the settings screen: the two ways to work with coding agents, each with its settings.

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
- The settings screen opens with two cards that are one saved choice, `direct_chat`. "Agent Zero leads" (delegation) is the default and normal way; choosing "Direct chat" and saving turns direct chat on. There is no other toggle. Each card shows its settings below: the editor-session settings for the first, new chats and the user's own agents for the second. The card says "Save to turn on" or "Save to turn off" until the choice is saved. The URL hash `#direct-chat`, set by every pointer to direct chat and cleared by the page, chooses "Direct chat" on opening.
- Direct chat is off by default, and while it is off nothing of it shows or acts: no agent picker, no adoption, no changed turn. `helpers/direct_chat.py` reads the choice through `enabled()`, and `state()` answers empty while it is off, so a chat's saved agent rests and comes back with the mode. The picker asks the API for the mode once and again on `plugin-config-saved`.
- A chat's choice lives in its `acp_chat` context data, and its steps are logged as `acp_chat_action` and `acp_chat_thought`.
- A new Web UI chat adopts the agent for new chats (`new_chats`: `last`, empty for Agent Zero, or an agent id). Only the API and the `user_message_ui` extension adopt, so scheduled tasks, channels and editor sessions keep Agent Zero. The last choice and each agent's model, effort and options live in `usr/plugins/_a0_acp/direct_chat.json`.
- A chat can change hands any number of times. Each agent's session stays in the chat's `sessions` data, so an agent that returns continues its own session, and `seen` records when it last finished a turn there. Before a turn, `_earlier` builds a transcript of the messages and replies the agent was not answering for, by speaker and capped in length, and the client puts it in front of the message inside `<earlier_in_this_chat>`. A session that could not be continued, for example because the agent now runs somewhere else, gets the whole chat instead. Only messages and replies are handed over, never tool output or steps.
- In a direct chat the coding agent names the chat: first the user's opening words, then the agent's ACP `session_info_update` title. The helper sets the built-in `chat_naming_manual` mark so Agent Zero's naming stands down, and clears it when the chat is handed back. A name the user gave is never replaced.
- The picker lists only the agents installed where they run, plus the one answering the chat, and stays short: no folder field and no sign-in notes. Its button and its Agent Zero entry carry the Agent Zero mark and name while Agent Zero answers, so the strip never shows a generic "Agents" label. Its one hint, shown while no computer is connected, says how to connect one; the "Direct chat" settings explain the same under "Agents on your computer". What keeps an agent from starting is explained by its warning chip.
- Usage is shown as one chip next to the agent's model and effort, with a popover for details, and only when a plan limit is known. A limit comes from the agent's own `_meta` key ending in `/rateLimit` on an ACP `usage_update`, as Claude Code sends, and from the usage windows of a bridged agent's account under OAuth Connections, shown whenever that account is connected. When the agent does not run on that account through the bridge, the popover line says "account connected in Agent Zero", because the agent may be signed in to another one where it runs. The chip is a horizontal pill meter of what is left, with the same meter on each popover line: neutral above 40% left, yellow down to 20%, orange down to 10%, red below. The agent's context use and cost are not shown: Agent Zero has its own context meter, and a second one would confuse.
- The user's own agents are a name and the stdio command that starts the agent in ACP mode. They get ids `custom-<slug>` and no logo. URL transports are not offered while ACP has none that is stable.
- Direct chat shares the delegation skill's agent table and account rules: no sign-in for the user, no reading of an agent's credentials, a plain environment in the container. The one bridge is Codex in the container using the account connected under OAuth Connections through ACP `gateway` auth, offered only while that connection needs no reconnect.
- Never claim Agent Zero's tools or memory recall work in a direct chat.
- The "Agent Zero leads" view shows the editor-session settings under "Editor sessions" and ends, at the very bottom, with the section for using this instance as an agent inside an ACP-capable editor or another agent: the `a0 acp --host` command with the address the page was opened at, a Copy button, and a line that says where that address works: on this computer when it is a loopback address, otherwise on any computer that can open it. Never present a loopback address as reachable from elsewhere.
- Agent Zero's profile and model preset settings must never be visible while "Direct chat" is chosen; that view says instead that they do not apply there. Default agent profile and Default model preset are dropdowns filled from `/agents` and `model_presets`, with an empty "Same as new chats" choice.
- `agent_profile` is applied by A0 CLI when it creates the session. `model_preset` is applied by `api/session.py` the first time a chat is configured as an ACP session, only while the preset exists, per-chat overrides are allowed and the chat has no override yet.
- The skill's account rules (no sign-in, credentials, vendor calls or account switching; whole tasks only) bind every delegation.

## Work Guidance

- Keep vendor-specific behavior in the `AGENTS` table, not in code paths.
- Pin exact npx adapter versions from the ACP registry, never `latest`, so a compromised release cannot reach users unreviewed; npx still resolves the adapter's own dependencies by semver. Before each release, compare the pins with the registry and bump them after reviewing the changelog for security fixes.
- Built-in agents are the widely used harnesses with maintained ACP support; others run through `command=` rather than growing the table. Cursor became Grok Build on 2026-11-30, so the table has `grok` only; the older Cursor CLI (`agent acp`) is reached through `command=`. Grok Build runs the user's own `grok` (`grok agent stdio`), the unified CLI of version 2 or newer; the npm package still ships the pre-merge 1.x CLI, so it is not started through npx.

## Verification

- `python -m pytest plugins/_a0_acp/tests -q` covers sessions, legacy migration and `acp_agent.py` against a fake ACP subprocess: transcript, policy, continuation, sign-in, missing agents, step titles and logged steps. `test_direct_chat.py` runs direct chat against a stand-in agent: a full turn, options, attachments, the gateway, adoption, naming, the user's own agents and the off state.
- Live: an editor `a0 acp` session asking Agent Zero to delegate to `claude` exercises the skill, host code execution and Claude Code end to end.

## Child DOX Index

No child DOX files.
