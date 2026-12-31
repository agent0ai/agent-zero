# Tool Access Plugin DOX

## Purpose

- Own the always-enabled project/profile tool-policy configuration and execution gate.

## Ownership

- `helpers/tool_policy.py` owns shared resolution and catalog behavior.
- `hooks.py` normalizes scoped configuration.
- `extensions/python/tool_execute_before/` rejects blocked execution.
- `extensions/python/_functions/helpers/tool_policy/include_allowed/end/` decides which files `§§include` may read.

## Local Contracts

- This plugin has no independent settings form; the generic plugin settings
  shell exposes its scoped configuration index, while Agent Editor writes
  sparse profile `config.json` files and the runtime remains authoritative.
- Custom configuration stores independent `default` and `mcp_default`
  fallbacks; explicit canonical IDs remain shared in `allowed` and `blocked`.
- Required final-response capability is never disabled.
- `§§include` reads a file for the agent, in tool arguments and in streamed responses. Outside the chat's own saved results (`messages/` in its chat folder) it is expanded only where the policy allows `plugin:_text_editor:text_editor` `read`; a refused include keeps its placeholder.
- Enforce policy using the actual skill binding or source path recorded by the loader, including after import fallback.
- Forward the complete execution arguments to shared policy resolution so action defaults, aliases, reset flags, and parallel operations cannot bypass permissions. Unified memory retains the permissions of its former individual tools.

## Verification

- Run `tests/test_tool_policy.py` and `tests/test_tool_action_policy.py`, and `tests/test_tool_file_includes.py` for include permissions.

## Child DOX Index

No child DOX files.
