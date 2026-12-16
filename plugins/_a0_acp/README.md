# Agent Client Protocol

`_a0_acp` is the bundled Agent Client Protocol bridge. ACP-capable editors
start the local connector with:

```bash
a0 acp --host http://localhost:32081
```

The connector owns editor-hosted files and terminal access. The Agent Zero
runtime owns ACP session metadata, history and modes. Sessions expose `mode`,
`model` (global presets) and `agent_profile` as ACP session config options;
`_meta["a0.agent_profile"]` on `session/new` picks the initial profile. The
settings screen sets the default profile and model preset for new sessions.

With Host code execution enabled, stdio MCP servers that the editor sends run on
the editor's computer and their tools appear in that chat. Their commands and
environment stay with the connector; Agent Zero only learns their names.

## Delegating to coding agents

The `acp-agents` skill lets Agent Zero hand whole tasks to Claude Code (through
`claude-agent-acp` and your own `claude`), Codex, Pi (through `pi-acp` and your
own `pi`), OpenCode, GitHub Copilot, Antigravity, Grok Build or another
Agent Zero. The agent runs a small standard-library ACP
client through code execution, by default on the computer connected through
A0 CLI or A0 Launcher. Each coding agent uses its own installation and sign-in.
Agent Zero never signs in for it, reads its credentials or calls its vendor.
See the [Coding Agents and Editors guide](../../docs/guides/coding-agents.md).

## Direct chat

Choosing **Direct chat** in the settings adds an Agents picker below the
message box. The agent picked for a chat answers it itself: the plugin replaces
the chat's model turn (`Agent.monologue`) with one ACP turn, so no Agent Zero
model sits in between. `helpers/direct_chat_client.py` is a small
standard-library ACP client that runs where the agent lives, on the connected
computer through host code execution or as a subprocess in the container, and
reports the turn as JSON events that `helpers/direct_chat.py` turns into
replies and steps. Direct chat is off by default and adds nothing to the
interface until it is chosen.

On startup, Agent Zero removes retired `usr/plugins/a0_acp` installations and
their project or agent overrides. The bundled `_a0_acp` configuration is kept.
