---
name: a0-development
description: "Develop or operate Agent Zero: profiles, projects, chats, tasks, tools, APIs, A0 CLI and ACP."
version: 1.1.0
author: Agent Zero Team
tags: ["development", "framework", "agent-zero", "extending", "tools", "extensions", "skills", "api", "agents", "prompts", "dox"]
trigger_patterns:
  - "extend agent zero"
  - "agent zero development"
  - "build agent zero feature"
  - "create agent zero tool"
  - "add extension"
  - "framework development"
  - "agent zero architecture"
  - "how does agent zero work"
  - "create agent zero extension"
  - "add api endpoint"
  - "create agent profile"
  - "agent zero internals"
  - "how does the agent loop work"
  - "extension hook points"
  - "prompt system"
  - "agent profile"
  - "dox"
  - "manage Agent Zero projects"
  - "create Agent Zero chat"
  - "Agent Zero API"
  - "create project"
  - "activate project"
  - "project instructions"
  - "create chat"
  - "new chat"
  - "create agent"
  - "new agent profile"
  - "add agent profile"
  - "make agent profile"
  - "agent profile template"
  - "build agent profile"
  - "install A0"
  - "connect local files"
  - "enable host connector"
  - "A0 CLI setup"
  - "host vs container"
  - "a0-create-agent"
  - "setup-a0-cli"
  - "agent client protocol"
  - "acp"
  - "connect my editor"
  - "use agent zero in zed"
  - "use agent zero in jetbrains"
---

# Agent Zero Development

Use this skill to develop Agent Zero or operate an existing instance on the user's behalf. For projects, chats, tasks, and other application features, read `references/operate-agent-zero.md` and use the local socket client for supported administration operations. Load only the references needed for the task; verify current source before changing code.

## Reality Rules

1. Source and nearest DOX beat memory, examples, and this skill if they disagree.
2. Before editing, read the applicable `AGENTS.md` chain from the repo root to every file you expect to touch.
3. New capabilities should usually be plugins. Prefer existing sandboxes for plugin-owned dependencies; keep lightweight framework adapters and only dependencies required by functionality that must run there, with that need documented. Read `references/plugins-workflow.md` for placement and lifecycle guidance. For plugin-specific work, load `a0-create-plugin` for authoring/review/contribution or `a0-manage-plugin` for discovery and lifecycle operations.
4. Do not assume ports. Discover WebUI host/port from startup output, launcher or Docker mapping, or explicit `--host`, `--port`, `WEB_UI_HOST`, and `WEB_UI_PORT` configuration.
5. In Docker, framework checks and local agent/user Python execution use the official image's global Python environment; isolated sandbox images keep independent runtimes.
6. Treat `/a0/` as the runtime framework root inside Docker. In local development it means the repository root. If a live container matters, prove that `/a0` matches the checkout before trusting source-only conclusions.
7. Do not document or change ignored `usr/` or `tmp/` runtime state unless the user explicitly asks.

## Reference Map

Load references with:

```json
{"tool_name": "skills_tool", "tool_args": {"action": "read_file", "skill_name": "a0-development", "file_path": "references/<file>.md"}}
```

| Need | Read |
|---|---|
| Operate Agent Zero for the user: projects, chats, tasks, profiles, skills and settings | `references/operate-agent-zero.md` |
| Install, connect, or troubleshoot A0 CLI host access | `references/setup-a0-cli.md` |
| Connect an ACP editor, or find where coding-agent delegation lives | `references/agent-client-protocol.md` |
| Create an agent profile with a blueprint, prompt overrides, tools, or extensions | `references/a0-create-agent/guide.md` |
| Runtime split, root layout, discovery order, path and port boundaries | `references/architecture-runtime.md` |
| DOX edit workflow, when to update docs, file-level DOX checks | `references/dox-workflow.md` |
| Tool contracts, locations, prompts, and verification | `references/tools.md` |
| Python/WebUI extension discovery, hook points, ordering, implicit hooks | `references/extensions.md` |
| HTTP API, WebSocket handlers, WebUI extension surfaces | `references/api-webui.md` |
| Agent profiles, prompts, skills, projects | `references/agents-prompts-skills-projects.md` |
| Plugin-first workflow, sandbox dependency placement, handoffs to plugin skills | `references/plugins-workflow.md` |

## Working Flow

1. Distinguish operating existing features from developing new behavior. For application operations, follow `references/operate-agent-zero.md`; the remaining steps apply to source changes.
2. Read the root `AGENTS.md`, then the nearest child `AGENTS.md` files for the target paths.
3. Read the focused reference file from this skill.
4. Inspect the current source files named by the reference before making a claim or patch.
5. Keep changes narrow and in the repo-owned surface. Prefer `usr/` for user-created runtime content, but do not document ignored user state unless requested.
6. Update DOX when a durable contract, path, behavior, workflow, responsibility, or verification rule changes.
7. Run targeted checks from the relevant DOX file. For skill-only changes, at minimum verify frontmatter parsing, reference paths, and markdown sanity.

## Handoffs

- Plugin creation: load `a0-create-plugin`.
- Plugin management or installation: load `a0-manage-plugin`.
- Plugin review, debugging or publishing: load `a0-create-plugin` and read its relevant reference.
- Skill creation or skill format work: load `build-skill`.
- Delegating a task to Claude Code, Codex, Pi or another coding agent: load `acp-agents`.

## Closeout

Report the exact files changed, the grounding checks used, whether DOX was updated or intentionally left unchanged, and what verification ran. If a claim depends on a live Docker runtime, include the runtime proof, not only checkout evidence.
