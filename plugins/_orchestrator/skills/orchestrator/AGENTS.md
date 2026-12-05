# orchestrator Skill - AGENTS.md

## Purpose

- Teach Agent Zero how to delegate work to external terminal/headless coding agents only after the skill is loaded.
- Keep generic orchestration rules in `SKILL.md` and agent-specific command runbooks in `references/`.
- Provide copy-ready command patterns for A0 Headless, Codex CLI, Claude Code, Cursor CLI, Gemini CLI, Grok Build, Hermes Agent, and OpenCode through reference files.

## Ownership

- Owns `SKILL.md`.
- Owns per-agent references under `references/`.
- Does not own adapter status detection, UI state, or installation APIs.

## Local Contracts

- Front matter must allow `code_execution_tool`, `text_editor`, and `memory`.
- `SKILL.md` opens with `## Account Rules` before any other section: no sign-in by the agent, no credential access, no direct vendor requests, one account with no retry elsewhere after a limit, whole-task delegation, and the helper for every Claude Code run.
- `scripts/a0_harness.py` is a single standard-library file with JSON-lines stdout. Harness specifics live in its adapter class and the `HARNESSES` table; adding a harness must not change preflight, environment, slot, or stream handling. Bump its `VERSION` and the version stated in `references/claude.md` together.
- The helper removes model-provider API keys from the harness environment in subscription mode, refuses to run when the harness reports a billing mode other than the selected one, prints the exact command it runs, caps concurrent runs with lock files, and on a rejected usage limit stops without retrying.
- The body must explicitly state that no `terminal_agent` tool exists.
- The setup flow must ask or recall host-vs-container preference for each coding agent before running non-A0 adapters.
- The host flow must use A0 CLI `code_execution_tool` with `destination: host`; the container flow must check install, install only the requested CLI if missing, probe version/help, run a smoke prompt, handle auth/setup with the user, then retry before the real task.
- Agent-specific commands, auth quirks, install hints, and smoke prompts belong in the matching `references/<agent>.md` file.
- `SKILL.md` must tell agents to read only the relevant reference file before acting.
- Claude Code reference guidance must never have the agent install, update, or sign in to Claude Code, and must route preflight failures to the user as instructions.
- Claude Code API-key auth is used only when the plugin config selects it; container runs source Agent Zero secrets from `/a0/usr/.env`, not from the workdir.
- Gemini CLI container runs must use `§§secret(GEMINI_API_KEY)` when that key is in Agent Zero secrets; do not assume it is exported from `/a0/usr/.env`.
- Claude Code runs use the configured permission mode and never raise it on the agent's own judgment.
- Long-running commands should stay in a shell session and be polled there.
- Computer Use must not be used to drive coding-agent terminals or TUIs.

## Work Guidance

- Put exact commands in fenced bash blocks when the agent needs to execute them.
- State boundaries in imperative language so Agent Zero follows them during chat.
- Keep expected smoke responses deterministic.
- Keep `SKILL.md` short; put growing per-agent details in references.

## Verification

- Run:
  ```bash
  docker exec 8dc967046cda bash -lc 'cd /a0 && python plugins/_orchestrator/tests/test_status_adapters.py'
  ```

## Child DOX Index

| Child | Scope |
| --- | --- |
| [references/AGENTS.md](references/AGENTS.md) | Per-agent command, setup, auth, smoke, and real-task runbooks. |
