# tool_actions.py DOX

## Purpose

- Own the finite action contracts for bundled tools used by permission enforcement, Agent Editor, and model discovery.

## Ownership

- `BUNDLED_ACTIONS` records canonical actions, selector arguments, defaults, and equivalent aliases. It contains no tool imports or model calls.
- `action_policy_id` appends `:<action>` to the canonical tool ID; memory retains its existing `memory_<action>` IDs.
- `requested_actions` resolves actual call arguments, including execution reset flags and parallel start/wait/collect behavior. Code execution selects actions by `action` (`terminal`, `python`, `nodejs`, `input`, `output`), and `reset=true` adds a checked `reset` action permission outside the selector list.
- `ToolActions.supports_reset` marks contracts whose `reset` flag requests a separate `reset` permission action. Only code execution sets it, so saved `:reset` denials apply to the active tool and its retired connector ID.
- `BUNDLED_ACTIONS` retains retired `plugin:_a0_connector:code_execution_remote` and `plugin:_a0_connector:text_editor_remote` IDs solely so `ensure_retired_host_tool_allowed` can enforce saved per-action denials for `destination=host` calls through `code_execution_tool` and `text_editor`.
- Those tool files no longer exist, so the retired IDs never create catalog entries, bundled native schemas, or direct tool instances. Removing them or simplifying their reset mapping drops saved `:reset` and per-action denials. `tests/test_remote_input_policy.py` and `tests/test_tool_action_policy.py` prove this.

## Local Contracts

- Apply a contract only to its resolved bundled implementation path. Profile/custom tools and MCP tools keep their own contracts and whole-tool policies.
- Scheduler uses whole-tool policy through its skill binding. The Scheduler plugin owns compatibility with saved action denials.
- Canonical actions and aliases must match the owning tool's dispatch. Update this registry and its tests when changing a bundled tool's actions.
- Check every operation in a compound call before execution. Parallel workers also enforce each nested tool's policy independently.
- These controls govern tool operations, not all effects reachable through other capabilities. Shell execution, browser JavaScript, and computer input retain their existing authority when allowed.

## Verification

- Run `tests/test_tool_action_policy.py`, `tests/test_tool_policy.py`, tool action contract tests, and the affected tool's tests.
