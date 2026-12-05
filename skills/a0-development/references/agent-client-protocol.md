# Agent Client Protocol

Agent Zero speaks ACP in both directions. The user guide is
[Coding Agents and Editors](../../../docs/guides/coding-agents.md); the plugin
contract is [`plugins/_a0_acp/AGENTS.md`](../../../plugins/_a0_acp/AGENTS.md).

## Delegate To Coding Agents

To run Claude Code, Codex, Pi, OpenCode, Copilot, Cursor, Grok Build,
Antigravity or another ACP agent, load the `acp-agents` skill and follow it.
It is the only delegation path; there is no tool and the old Orchestrator is
retired. Its account rules bind every delegation.

## Connect An Editor

Match the user's brevity and give only the next step.

1. A0 CLI must be installed on the editor's computer. If it is not, follow
   `references/setup-a0-cli.md` first.
2. The editor runs `a0` with argument `acp`. For example, Zed's
   `settings.json` entry is:

   ```json
   {"agent_servers": {"Agent Zero": {"type": "custom", "command": "a0", "args": ["acp"]}}}
   ```

3. `a0 acp` uses the host A0 CLI remembers, else a single local Docker
   instance. Otherwise, or on "Cannot reach Agent Zero at …", add `--host`
   with the exact URL the user opens Agent Zero with; never guess a port.
4. Protected instances: the editor runs `a0 acp --login`. Never ask for or
   handle the user's password yourself.

Defaults live in **Plugins → Builtin → Agent Client Protocol → Config**
(enable, default profile, workspace access, host code execution, session
history). `a0 acp --check` verifies ACP support.

## Source Anchors

- `plugins/_a0_acp/skills/acp-agents/` owns delegation: `SKILL.md` and the
  standard-library client `scripts/acp_agent.py`.
- `plugins/_a0_acp/api/session.py` owns editor-session metadata; the ACP wire
  protocol for editors lives in the a0-connector repository
  (`src/agent_zero_cli/acp.py`).
- `plugins/_a0_connector/helpers/mcp_relay.py` relays editor stdio MCP servers
  to the chat; see [`plugins/_a0_connector/AGENTS.md`](../../../plugins/_a0_connector/AGENTS.md).
