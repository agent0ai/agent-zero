# Memory Plugin DOX

## Purpose

- Own persistent memory, knowledge import, vector indexing, and memory management UI.

## Ownership

- `helpers/memory.py` owns FAISS store loading, embedding metadata, and knowledge preload.
- `helpers/knowledge_import.py` and `helpers/memory_consolidation.py` own import and consolidation behavior.
- `tools/memory.py` owns the single `memory` tool whose `action` arg selects load, save, delete or forget.
- Legacy `tools/memory_{load,save,delete,forget}.py` files re-export that implementation for saved prompts/calls. Their names fix the action regardless of supplied arguments; only `memory` is advertised to models.
- The memory tool logs messages as its own `memory` type with icon verb headlines; `extensions/webui/get_message_handler/` owns the shared `MEM` badge presentation in the behavior adjustment brain pink accent and `extensions/webui/get_process_step_types/` registers the types.
- `get_tool_message_handler` reuses the memory renderer for saved `type="tool"` logs with legacy memory names.
- Memory search steps show the recorded action, query, match count and a short excerpt when recall returns matches. Saved `memory_load` calls use this summary even when they have no action field. Full results stay in View details.
- `api/` and `webui/` own memory dashboard and knowledge reindex/import flows.
- `extensions/webui/` owns the welcome-screen Memory card and the quick-actions dropdown entries.
- `prompts/`, `default_config.yaml`, and `plugin.yaml` own memory prompts, defaults, and metadata.
- `extensions/python/monologue_end/_50_memorize_fragments.py` and `_51_memorize_solutions.py` own automatic fragment and solution extraction; they build native message history for the utility model via `call_utility_model(messages=...)`.

## Local Contracts

- Keep memory scoped by configured subdirectory/context.
- Shared tool policy preserves saved per-action memory permissions in both unified and legacy calls; an allowed load must not grant save, delete or forget. Explicit tool-wide blocks cover every alias.
- `helpers/native_store.py` keeps IDs, text, JSON metadata, model identity and float32 vectors transactionally in `memory.sqlite3`. Search uses native FAISS in the framework. Migrate legacy document records using the restricted reader and existing embedding cache. Preserve legacy files and abort on unsupported records. Re-embed stored text when the model changes.
- Delayed recall results must survive `LoopData` replacement, stay scoped to the originating memory/profile/project, and be consumed once by the next prompt; do not persist live task objects into chat JSON.
- The `load` action accepts numeric `threshold` and `limit` values as native numbers or numeric strings and coerces them before vector search.
- The tool-prompt declaration must start with `args` so native Responses models receive the `memory` tool.
- Auto-recall embeds each prepared query once and reuses that vector for the memory and solution filters; manual `load` keeps the ordinary text-query path.
- Keep auto-recall context capability-neutral; memory-tool routing belongs in
  the policy-filtered memory tool prompt.
- Avoid storing transient action-history noise as durable memory.
- The automatic extraction extensions always send native message history (`History.output_langchain()`) with the instruction as the final `HumanMessage`; they do not use a flattened text blob or the legacy system/message path. System prompt handling diverges by model identity: prepend the main system prompt (with JSON fences stripped via `files.remove_code_fences`) only when `chat_model.model_name == util_model.model_name`; otherwise omit it and protocol/extras. No fixed-length history clamp.

- PDF and HTML knowledge import use the Document Query sandbox loader, preserving source/page metadata and host-side indexes. Text/CSV loaders remain local. Reusable parser code is available independently of the document tool toggle.

## Work Guidance

- Both dashboard selection toolbars use icon-only actions with accessible labels and the shared borderless close control before the selection count.
- Dashboard selection checkboxes reuse the shared native theme from `webui/index.css`; keep header and row controls 16px and centered in their table cells.
- Keep dashboard metadata JSON-safe without changing shared API serialization.
- Coordinate tool, prompt, and consolidation changes so saved memories remain useful and bounded.

## Verification

- Smoke-test save, recall, delete, dashboard search/update, and knowledge import/reindex after changes.
- Run `tests/test_tool_policy.py` and `tests/test_tool_compatibility.py` for action permissions and legacy calls, and `tests/test_webui_tool_compatibility.py` for saved-log rendering.

## Child DOX Index

No child DOX files.
