# tool_policy.py DOX

## Purpose

- Own the single project/profile-aware tool policy used by catalogs, prompts, native
  schemas, local execution, MCP invocation, and delegated agents.

## Ownership

- `normalize_policy` owns the sparse allow/block configuration shape.
- `is_tool_access_path` owns protected-path detection for `_tool_access` plugin
  files, resolving relative, `/a0`, `~`, `..`, symlink, and case variants under
  the application base directory.
- `get_tool_catalog` owns canonical local, plugin, and MCP identities plus
  unavailable-policy retention; local entries come from executable `tools/*.py`
  files in the runtime path hierarchy. The catalog describes installed
  capabilities independently of transient transport availability; connector
  prompt/schema extensions remain responsible for live remote-tool exposure.
  The editor applies the current draft policy instead of receiving duplicated
  allowed/required flags from the backend.
- `tool_prompt_description` owns compact editor catalog summaries; Responses owns full native tool descriptions and schema projection.
- `resolve_tool` returns the effective decision and provenance.
- `get_tool_actions` and `allowed_tool_actions` expose the resolved bundled action contract and allowed actions; catalog entries carry an `actions` list for editor projection.
- `ensure_tool_allowed` raises the stable repairable runtime policy error and
  accepts an explicit canonical ID from transports that already resolved one.
- `filter_tool_prompt` removes denied local capabilities from the text protocol,
  including complete fenced JSON examples that reference them, without taking
  ownership of provider-native naming rules.
- `filter_tool_prompts` applies one fresh policy snapshot and one set of tool decisions to a complete prompt batch. Native schema construction may supply its current `_policy` snapshot; neither owner retains it across calls.

## Runtime Contracts

- Scoped asset precedence comes from `helpers.plugins`: active project profile,
  active project, user profile, bundled/plugin profile, then default.
  `get_policy` selects the first custom policy; unknown-only and
  explicit-inherit files remain on disk but defer to the next lower layer.
- Missing policy inherits standard access. A custom policy records independent
  defaults for local/plugin tools and canonical MCP tools; explicit allowed or
  blocked IDs take precedence over either default.
- Inherited prompt policy returns tool text unchanged without inventorying or
  resolving individual tools; only custom policy pays the filtering cost.
- The `response` capability is a framework-required invariant: profile policy
  cannot disable it, and the editor does not list it as a configurable tool.
- `vision_load` remains owned by the active chat model's vision configuration;
  it is not exposed as a profile-policy choice and legacy policy IDs cannot
  suppress the chat-configured capability.
- Policy IDs are namespaced as `local:`, `plugin:<id>:`, or `mcp:<server>:`.
  Generic execution resolves canonical IDs from executable paths; MCP
  invocation supplies its explicit namespaced ID.
- Moved bundled tools honor their saved core IDs; behavior adjustment honors its old plugin/spelling ID. Matching legacy IDs remain editable in the catalog while their replacement is available. Explicit blocks win across both IDs; unrelated profile overrides retain their own identity.
- Unified memory checks both its tool-wide ID and the corresponding legacy action ID. Without an action, discovery exposes memory if any action is allowed; execution checks the requested action through `ensure_tool_allowed`. Legacy memory names stay action-specific, and a tool-wide block also blocks those aliases.
- All registered bundled multi-action tools check whole-tool and action IDs with explicit-block precedence. Discovery exposes a tool when any action is allowed; execution supplies `tool_args` (including an empty dict) to resolve defaults and compound operations. Omitting both arguments and action is a discovery query, never an execution check.
- `allowed_tool_actions` supplies the allowed enum to native schemas and the permitted-action note to textual prompts. `allowed_memory_actions` remains a compatibility wrapper. Custom/profile implementations do not inherit bundled action contracts.
- Plugin IDs are derived relative to the canonical roots from `helpers.plugins`,
  not by independently parsing repository-relative path strings.
- Tool Access plugin files are protected from `text_editor`: every
  `plugins/_tool_access/` directory, including user, agent-profile, and project
  scopes, is refused by the before-write and before-patch hooks. Policy changes
  remain owned by Agent Editor and the plugin configuration surfaces.
- Each executable local tool has its own policy identity, including tools that
  share one Markdown prompt.
- Bundled `input_remote` additionally requires the bundled `code_execution_remote`
  terminal action, since its transport can execute commands. Resolve the
  dependency by canonical ID with the same policy snapshot so profile shadows,
  explicit grants, and default-deny policies cannot bypass it. Keep its own
  independent permission check; granting execution alone does not grant input.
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
- Run `tests/test_tool_access_write_protection.py` for protected `_tool_access` paths across text-editor writes, patches, traversal, and symlinks.

## Child DOX Index

No child DOX files.
