# responses_tools.py DOX

## Purpose

- Own conversion of Agent Zero tool prompt files and MCP tool metadata into OpenAI Responses API function tool definitions.
- Keep native Responses function availability synchronized with the text tool prompt surface.

## Ownership

- `responses_tools.py` owns runtime implementation.
- `responses_tools.py.dox.md` owns durable notes about responsibilities, prompt-derived contracts, and verification for this helper.

## Local Contracts

- Build local function tools from enabled `agent.system.tool.*.md` prompt files and include `vision_load` when either Main native vision or the effective preset's Vision Model enables the canonical vision prompt.
- Discover local prompt files through `helpers.subagents.get_paths`; this module
  owns the Responses-specific prompt-name compatibility rules.
- Local prompt-derived function names use existing bullet declarations that pair a backticked name with `arg` or `args` for multi-tool prompt files, otherwise prefer explicit `"tool_name"` examples, then the first prompt heading, and finally the prompt filename.
- Apply registered tool-prompt render kwargs before deriving native metadata so descriptions never expose unresolved prompt templates.
- Emit generated definitions with `strict: false` so Responses does not normalize optional or extensible arguments into required strict fields. Provider-specific strictness (such as Codex's final response) belongs at the provider request boundary.
- Explicitly embedded JSON schemas take precedence. Otherwise use canonical argument properties only for a matching resolved bundled implementation in `BUNDLED_TOOL_PARAMETERS`. Custom/profile overrides must not inherit a same-named bundled contract.
- Properties stay extensible for action-dependent inputs and runtime aliases. `BUNDLED_TOOL_REQUIRED` marks the bundled fields a schema requires. Runtime validation remains authoritative.
- For unlisted implementations, infer only an unambiguous single backticked argument on an otherwise empty `args:` line; otherwise retain a permissive object instead of prose-guessed types.
- Code execution (including `action=input`), the text editor, vision, document queries, and browser file actions expose a destination argument. The execution schema omits the framework-owned `allow_running` input flag.
- `code_execution_tool` uses an `action` selector enum (`terminal`, `python`, `nodejs`, `input`, `output`) plus optional boolean `reset` (default `false`), and its bundled schema requires `action` only rather than a separate `input` or `reset` tool schema. `text_editor` types `edits` items as objects with optional integer `from`, integer `to`, and string `content` properties.
- Native local descriptions preserve full policy-filtered operational guidance. Convert unfenced and JSON-fenced A0 envelope examples to argument-only examples using the shared tool-request parser; preserve unrelated JSON and non-JSON code fences. Catalog summaries remain separate.
- Emit registered skill tools from the declaration returned by Tool Access. Existing tool declarations take precedence over a duplicate name.
- Native Browser calls expose the CDP method, arbitrary parameter object, tab ID and attached session ID after the Browser skill is loaded.
- Preserve original Agent Zero tool names through the native Responses name map.
- Keep MCP tool schemas merged after local prompt-derived tools.
- Apply `helpers.tool_policy` before emitting local or MCP schemas; a blocked
  capability is absent from provider-native tool definitions. Vision routing
  is controlled by the effective model preset rather than Agent Editor.
- Resolve a fresh policy once per schema build and reuse it only within that
  build; runtime execution remains independently policy-gated.
- Bundled multi-action schemas list only policy-allowed actions in their `action` selector. Legacy memory action permissions never expand into permission for the whole tool. Selector metadata comes from `helpers.tool_actions` and applies only to the resolved bundled implementation.
- Reuse action lists computed by prompt filtering within the same schema build. Resolve the list directly when prompt filtering did not compute one.
- `project_system_prompt` applies build-local substitutions only to system/developer input on a copy. Match rendered JSON-fence normalization; preserve user/history content and unrelated blocks. Chat inputs remain untouched for fallback.

- `register_prompt` owns request-only alternatives for main, tools, and MCP sections. Section builders identify their section and retain the original text; only this helper selects Responses templates. MCP supplies policy-filtered server context, including any MCP server instructions section, without knowing the endpoint mode.

## Work Guidance

- Do not silently truncate local or MCP instructions; prompt owners control their guidance budget.

## Verification

- Run targeted Responses/tool prompt tests after changing function-tool construction.
- Run connector prompt gating tests when changing remote tool availability.
