---
name: acp-agents
description: Delegate coding tasks to Claude Code, Codex, Pi, OpenCode, Copilot, Cursor or other ACP agents.
triggers:
  - "delegate to claude code"
  - "delegate to codex"
  - "delegate to pi"
  - "delegate to copilot"
  - "delegate to antigravity"
  - "delegate to cursor"
  - "delegate to grok build"
  - "delegate to opencode"
  - "delegate to grok"
  - "external coding agent"
  - "terminal agent"
  - "second opinion from claude code"
  - "ask codex"
allowed_tools:
  - code_execution_tool
---

# ACP agents

Run external coding agents over the Agent Client Protocol with `scripts/acp_agent.py`. Include it in a `code_execution_tool` Python call and call `run`; Agent Zero expands the include before the code runs, so never retype the script.

~~~json
{
  "tool_name": "code_execution_tool",
  "tool_args": {
    "runtime": "python",
    "destination": "host",
    "code": "§§include(/a0/plugins/_a0_acp/skills/acp-agents/scripts/acp_agent.py)\n\nrun(\"claude\", \"\"\"In this repository, make the parser accept trailing commas and run its tests. Report the files you changed.\"\"\", cwd=\"/home/me/project\")"
  }
}
~~~

- `destination: host` runs the agent on the user's computer through A0 CLI or A0 Launcher, with the user's own installation and sign-in. Prefer it. Omit it only when the user wants the agent installed in this container.
- `run(agent, message, cwd=None, session=None, permissions="all", command=None, env=None)`:
  - `agent` is `claude`, `codex`, `pi`, `opencode`, `copilot`, `cursor`, `antigravity`, `grok` or `a0`. For another ACP agent, pass its argv as `command=[...]` with any `env={...}`.
  - Cursor is now called Grok Build: `grok` runs the Grok Build terminal agent and `cursor` runs the Cursor CLI (`agent`), which keeps working. When the user says Grok Build or Cursor without naming one, use whichever is installed.
  - `message` is a self-contained brief: goal, constraints, where to work and what to report. The agent cannot see this chat.
  - `cwd` is the absolute project directory. It defaults to the shell's directory.
  - `session` continues a previous session: pass the id from the last line the script printed for that agent in this chat.
  - `permissions` defaults to `all`: the agent works like it does in its own terminal. Pass `edits` only when the user asks to limit it to reads and edits inside `cwd`.
- The script prints the agent's messages and each tool it uses as they happen, ending with `[<agent> session <id>, stop reason: <reason>]`. Long tasks keep running; poll with `runtime: output` on the same session and destination.
- Review the result before reporting it. The agent edits files directly.
- If the host destination is unavailable, ask the user to open A0 Launcher, or run `a0` in a terminal, and connect it to this Agent Zero.

## Account rules

These override everything else and protect the user's accounts.

- Never install or update Claude Code, and never sign in to any agent for the user. When the script reports a missing agent or a sign-in, relay it and wait.
- Never read, copy, print, move or delete an agent's credentials, and never call a model vendor's API yourself. All vendor traffic comes from the agent's own binary.
- Never switch, rotate or share accounts, and never retry on another account after a usage limit. Report the limit and stop.
- Delegate whole tasks. Do not use an agent as a completion endpoint or feed it tool results.
- Do not schedule or loop delegations unless the user explicitly asks.
