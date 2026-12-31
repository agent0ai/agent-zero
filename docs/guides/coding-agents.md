# Coding Agents and Editors

Agent Zero speaks the [Agent Client Protocol](https://agentclientprotocol.com)
(ACP) in both directions:

- **Delegate to coding agents.** Ask Agent Zero to hand a task to Claude Code,
  Codex, Pi, OpenCode, GitHub Copilot, Grok Build, Antigravity or
  another Agent Zero. The agent runs on your computer with your own
  installation, sign-in and plan.
- **Use Agent Zero from your editor.** Editors that support ACP agents can
  chat with Agent Zero through A0 CLI.

In both, Agent Zero's own model runs the chat. To let a coding agent answer a
chat itself, with no Agent Zero model in between and no API key, choose
**Direct chat** in the Agent Client Protocol settings and save. A picker
that reads **Agent Zero** then appears below the message box. In a direct chat the agent works
with its own tools, not Agent Zero's. See [Direct chat](#direct-chat).

## Delegate to a coding agent

### Before you start

You need two things on the same computer:

1. **A connection to Agent Zero.** Open the Instance in
   [A0 Launcher](launcher.md) with Host access on (new local Instances have
   it), or run [`a0`](a0-cli-connector.md) in a terminal and connect it.
2. **The coding agent, installed and signed in.** Use it once in your terminal
   first, so its sign-in and model choice are ready.

| Agent | What it needs on your computer |
| --- | --- |
| Claude Code | `claude`, signed in, and Node.js |
| Codex | A Codex sign-in and Node.js |
| Pi | `pi` with a default model (in `/model`, press `Ctrl+S`) and Node.js |
| OpenCode | `opencode` with a configured provider |
| GitHub Copilot | `copilot`, signed in |
| Grok Build | `grok` version 2 or newer, signed in with `grok login` |
| Antigravity | `agy`, signed in once in an interactive `agy` session |
| Agent Zero | `a0` connected to another Agent Zero |

Agent Zero starts Claude Code, Codex and Pi through small pinned adapters that
`npx` downloads on first use. Your own `claude` and `pi` do the work.

### Ask for it

Describe the task and name the agent:

> Ask Claude Code to make the parser in ~/projects/app accept trailing commas
> and run its tests.

Agent Zero writes a self-contained brief, runs the agent in that folder and
reports back when it finishes, often after checking the result itself.

![Agent Zero delegating a parser fix to Claude Code in A0 Launcher](../res/usage/coding-agents/delegate-claude-code.png)

The step is named after the agent and its task. While the agent works, its
messages and actions appear as steps right below, as they happen. Expand a
message to read it in full, or the first step for the whole run.

![Claude Code's steps and report inside the Agent Zero step](../res/usage/coding-agents/claude-code-steps.png)

- **Follow-ups** continue the same agent session: "Now ask Claude Code to add
  a test for empty input."
- **Several agents** can work at the same time, including two sessions of the
  same agent.
- **Cautious runs:** agents work as they would in your terminal. To limit one
  to reading and editing files in the project folder, say so: "Ask Claude Code
  to fix it, but only let it read and edit files."
- **Other ACP agents** work too. Give Agent Zero the agent's ACP command, for
  example: "Use Goose over ACP with `goose acp` to …".
- **In the container:** to use an agent installed inside Agent Zero instead
  of on your computer, say "in the Agent Zero container".

### Your accounts stay yours

Each agent uses its own installation, sign-in and billing. Agent Zero never
signs in for you, reads or copies an agent's credentials, calls a model
vendor directly, or switches accounts after a usage limit. When an agent
needs a sign-in or reaches a limit, Agent Zero tells you and waits.

### Troubleshooting

- **"… is not installed":** install the agent, or Node.js for the adapters
  above, and check that its command works in a new terminal.
- **"… needs a sign-in":** run the agent once in your terminal and sign in,
  then ask again.
- **No connected computer:** open the Instance in A0 Launcher, or run `a0` and
  connect it to this Agent Zero.
- **The agent returns no answer:** run it once in your terminal. An expired API
  key or a missing default model is the usual cause.
- **Pi prints its version and skills before every answer:** set
  `"quietStartup": true` in `~/.pi/agent/settings.json`.

## Direct chat

Direct chat hands a chat's turns to a coding agent. It answers on its own
plan, so the chat needs no API key.

1. Open Settings, then Agent Client Protocol. Choose **Direct chat** and save.
2. In a chat, open the picker that reads **Agent Zero** below the message box
   and choose an agent. It lists the agents installed where they run: on your connected
   computer, or inside Agent Zero when none is connected.

Claude Code is always on the list, even if you never installed it. If it needs
a sign-in, a small window opens next to the picker: choose **Sign in with
Claude** and use the Claude account and plan you already have. Being signed in
to Claude Desktop is not enough, because that app does not share its sign-in.
The first start inside Agent Zero downloads Claude Code, which takes a minute.

From then on that chat is answered by the agent you picked:

- Its messages stream in as replies, and its thoughts and actions appear as
  steps. **Stop** stops it, and follow-ups continue the same session.
- **Model** and **Effort** pickers appear next to the agent when it offers
  them, and a usage pill shows what is left of your plan limit when that is
  known. Agent Zero's own preset, effort and profile selectors are hidden.
- Choose **Agent Zero** in the picker to hand the chat back. You can switch
  as often as you like: whoever takes over is told what was said meanwhile,
  and an agent that returns continues its own session.
- A new chat starts with your last choice. The settings can set Agent Zero or
  one agent for new chats instead.
- A chat stays where it began: on your computer, with your files, or inside
  Agent Zero. If your computer disconnects, reconnect it to go on, or choose
  **Continue inside Agent Zero**.
- The agent names the chat: first your opening words, then its own title.
- Add an agent of your own in the settings: a name and the command that
  starts it in ACP mode, for example `gemini --acp`.

Agent Zero's tools and memory recall are not part of a direct chat. With a
model connected, memory still saves these sessions next to your other chats.
If Agent Zero holds your message at its model setup card, picking an agent
sends it.

## Use Agent Zero from your editor

In your editor's ACP agent settings, add an agent whose command is `a0` with
the argument `acp`. For example, in Zed's `settings.json`:

```json
{
  "agent_servers": {
    "Agent Zero": {
      "type": "custom",
      "command": "a0",
      "args": ["acp"]
    }
  }
}
```

`a0 acp` connects to the Agent Zero that A0 CLI remembers, or finds a local
one in Docker. For any other instance, or when the editor says it cannot reach
Agent Zero, add `"--host", "<your Agent Zero URL>"` to `args`. When the instance asks for a
login, the editor runs `a0 acp --login`, which signs in and reuses A0's saved
session.

Each editor thread is an Agent Zero chat. The editor shows the mode, model
preset and agent profile as session options. Agent Zero reads and edits files
in your editor's project, runs commands there, and can use the stdio MCP
servers you configured in the editor. Those servers run on your computer, and
their commands and keys never leave it.

To change these defaults, open **Plugins** (the puzzle piece in the sidebar),
choose **Builtin**, and click **Config** on **Agent Client Protocol**.

![Agent Client Protocol at the top of the Builtin plugins](../res/usage/coding-agents/acp-plugin.png)

![Agent Client Protocol settings](../res/usage/coding-agents/acp-settings.png)

| Setting | What it does |
| --- | --- |
| Enable ACP | Allows editor sessions for this instance. |
| Default agent profile | Profile for new editor sessions. |
| Editor workspace access | Read and write, or read only. |
| Host code execution | Lets editor sessions run commands and editor MCP servers on your computer. |
| Session history | Lets editors list and resume earlier sessions. |

## Related links

- [A0 CLI Connector](a0-cli-connector.md)
- [Agent Zero Launcher](launcher.md)
- [MCP Setup](mcp-setup.md)
- [Migrate Agents](migrate-agents.md)
