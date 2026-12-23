# Tool Access Plugin DOX

## Purpose

- Own the always-enabled project/profile tool-policy configuration and execution gate.

## Ownership

- `helpers/tool_policy.py` owns shared resolution and catalog behavior.
- `hooks.py` normalizes scoped configuration.
- `extensions/python/tool_execute_before/` rejects blocked execution.
- `extensions/python/text_editor_write_before/` and `text_editor_patch_before/`
  refuse text-editor mutations of any `plugins/_tool_access/` path.

## Local Contracts

- This plugin has no independent settings form; the generic plugin settings
  shell exposes its scoped configuration index, while Agent Editor writes
  sparse profile `config.json` files and the runtime remains authoritative.
- Custom configuration stores independent `default` and `mcp_default`
  fallbacks; explicit canonical IDs remain shared in `allowed` and `blocked`.
- Required final-response capability is never disabled.
- Tool Access plugin files are protected from the `text_editor` tool: any path
  resolving inside a `plugins/_tool_access/` directory, including user,
  agent-profile, and project scopes, is refused for writes and all patch modes.
  Agent Editor and plugin configuration APIs remain the only writers.
- Forward the complete execution arguments to shared policy resolution so action defaults, aliases, browser batches, reset flags, and parallel operations cannot bypass permissions. Unified memory retains the permissions of its former individual tools.

## Verification

- Run `tests/test_tool_policy.py`, `tests/test_tool_action_policy.py`, and `tests/test_tool_access_write_protection.py`.

## Child DOX Index

No child DOX files.
