# tool_policy.py DOX

## Purpose

- Own the single project/profile-aware tool policy used by catalogs, prompts, native
  schemas, local execution, MCP invocation, and delegated agents.

## Ownership

- `normalize_policy` owns the sparse allow/block configuration shape.
- `get_tool_catalog` owns canonical local, plugin, and MCP identities plus
  unavailable-policy retention; local entries come from executable `tools/*.py`
  files and registered plugin skill bindings. The catalog describes installed
  capabilities independently of transient transport availability.
  The editor applies the current draft policy instead of receiving duplicated
  allowed/required flags from the backend.
- `tool_prompt_description` owns compact editor catalog summaries; Responses owns full native tool descriptions and schema projection.
- `resolve_tool` returns the effective decision and provenance.
- `get_tool_actions` and `allowed_tool_actions` expose the resolved bundled action contract and allowed actions; catalog entries carry an `actions` list for editor projection.
- `include_allowed(agent, path)` is the extensible question both `§§include` hooks ask before reading a file for an agent. Core answers yes and names no tool; the Tool Access plugin narrows it.
- `ensure_tool_allowed` raises the stable repairable runtime policy error and
  accepts the source path of the loaded tool or an explicit canonical ID from
  transports that already resolved one.
- `filter_tool_prompt` removes denied local capabilities from the text protocol,
  including complete fenced JSON examples that reference them, without taking
  ownership of provider-native naming rules.
- `filter_tool_prompts` applies one fresh policy snapshot and one set of tool decisions to a complete prompt batch. Native schema construction may supply its current `_policy` snapshot and an `action_enums` mapping to receive the allowed lists computed during filtering. Both are scoped to the current build.

## Runtime Contracts

- Scoped asset precedence comes from `helpers.plugins`: active project profile,
  active project, user profile, bundled/plugin profile, then default.
  `get_policy` selects the first custom policy; unknown-only and
  explicit-inherit files remain on disk but defer to the next lower layer.
- Missing policy inherits standard access. A custom policy records independent
  defaults for local/plugin tools and canonical MCP tools; explicit allowed or
  blocked IDs take precedence over either default.
- Inherited prompt policy returns the supplied tool text without inventorying or resolving individual tools.
- The `response` capability is a framework-required invariant: profile policy
  cannot disable it, and the editor does not list it as a configurable tool.
- `vision_load` remains owned by the active chat model's vision configuration;
  it is not exposed as a profile-policy choice and legacy policy IDs cannot
  suppress the chat-configured capability.
- A plugin can own access to its tools via `hooks.py:tool_access(tool_name, agent=None)`. Return `None` for ordinary Tool Access policy, or a boolean for a decision owned by the plugin. Catalog discovery passes no agent and omits tools with a plugin decision. Runtime resolution passes the agent and checks the current decision.
- Policy IDs are namespaced as `local:`, `plugin:<id>:`, or `mcp:<server>:`.
  Generic execution resolves canonical IDs from executable paths; MCP
  invocation supplies its explicit namespaced ID.
- Registered skill handlers use their declared plugin identity. Refuse an inactive skill before applying ordinary Tool Access, return the declaration with allowed decisions, and recheck the selected binding during execution.
- Moved bundled tools honor their saved core IDs; behavior adjustment honors its old plugin/spelling ID. Matching legacy IDs remain editable in the catalog while their replacement is available. Explicit blocks win across both IDs; unrelated profile overrides retain their own identity.
- Unified memory checks both its tool-wide ID and the corresponding legacy action ID. Without an action, discovery exposes memory if any action is allowed; execution checks the requested action through `ensure_tool_allowed`. Legacy memory names stay action-specific, and a tool-wide block also blocks those aliases. The retired `memory_forget` ID is a legacy ID of `memory_delete`: runtime checks and the editor read a saved forget rule as the delete rule, and an explicit block on either blocks delete.
- Bundled multi-action tools, including registered skill handlers with a bundled action contract, check whole-tool and action IDs with explicit-block precedence. Discovery exposes a tool when any action is allowed. Execution supplies `tool_args` (including an empty dict) to resolve defaults and compound operations. Omitting both arguments and action is a discovery query.
- `allowed_tool_actions` supplies allowed action enums for registered multi-action tools. `allowed_memory_actions` remains a compatibility wrapper. Custom/profile implementations do not inherit bundled action contracts.
- Plugin IDs are derived relative to the canonical roots from `helpers.plugins`,
  not by independently parsing repository-relative path strings.
- Each executable local tool has its own policy identity, including tools that
  share one Markdown prompt.
- Terminal input runs through `code_execution_tool` `action=input` and checks action ID `plugin:_code_execution:code_execution_tool:input` along with legacy IDs `plugin:_code_execution:input` and `plugin:_a0_connector:input_remote` under explicit-block precedence.
- The catalog hides those legacy IDs from standalone entries via `legacy_action_ids` while honoring saved rules. Legacy whole-tool resolution of `plugin:_a0_connector:input_remote` still checks `code_execution_remote` terminal permission, and the connector enforces its active permissions.
- Retired `RETIRED_HOST_TOOL_IDS` (`code_execution_remote`, `text_editor_remote`, `input_remote` under `plugin:_a0_connector:`) and their action IDs are filtered out of `get_tool_catalog` even when present in saved allowed/blocked lists. They never dispatch as tool instances because their modules do not exist.
- `tool_policy` consults them only through explicit `ensure_retired_host_tool_allowed` calls from `code_execution_tool` on `destination=host` and `text_editor` on `destination=host` so explicit denials saved on pre-unification profiles still protect host execution.
- Catalog descriptions call the supplied agent's prompt loader instead of
  opening prompt files through a parallel path; the editor agent intentionally
  keeps its existing raw, no-processor implementation.
- MCP catalog labels include a human-readable server and tool name while
  canonical IDs retain the exact transport-qualified spelling.
- Unknown policy IDs remain in the catalog as unavailable entries.
- Resolution performs no model calls and logs no secrets.
- Prompt and native-schema batches reuse their freshly loaded policy while
  runtime execution gates continue to resolve current policy independently.

## Verification

- Run `tests/test_tool_policy.py`, `tests/test_tool_action_policy.py`, and the prompt/Responses/MCP focused tests.
- Run `tests/test_remote_input_policy.py` for the remote execution dependency across dispatch, text prompts, and native schemas.

## Child DOX Index

No child DOX files.
