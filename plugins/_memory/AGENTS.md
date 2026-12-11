# Memory Plugin DOX

## Purpose

- Own persistent memory, knowledge import, vector indexing, and memory management UI.

## Ownership

- `helpers/memory.py` owns the memory areas (`main`, `fragments`), FAISS store loading, embedding metadata, and knowledge preload.
- `helpers/knowledge_import.py` and `helpers/memory_consolidation.py` own import and consolidation behavior.
- `tools/memory.py` owns the single `memory` tool whose `action` arg selects load, save, delete or forget.
- Legacy `tools/memory_{load,save,delete,forget}.py` files re-export that implementation for saved prompts/calls. Their names fix the action regardless of supplied arguments; only `memory` is advertised to models.
- The memory tool logs messages as its own `memory` type with icon verb headlines; `extensions/webui/get_message_handler/` owns the shared `MEM` badge presentation in the behavior adjustment brain pink accent and `extensions/webui/get_process_step_types/` registers the types.
- `get_tool_message_handler` reuses the memory renderer for saved `type="tool"` logs with legacy memory names.
- Memory search steps show the recorded action, query, match count and a short excerpt when recall returns matches. Saved `memory_load` calls use this summary even when they have no action field. Full results stay in View details.
- `api/` and `webui/` own memory dashboard and knowledge reindex/import flows.
- `extensions/webui/` owns the welcome-screen Memory card and the quick-actions dropdown entries.
- `prompts/`, `default_config.yaml`, and `plugin.yaml` own memory prompts, defaults, and metadata.

## Local Contracts

- Keep memory scoped by configured subdirectory/context.
- Shared tool policy preserves saved per-action memory permissions in both unified and legacy calls; an allowed load must not grant save, delete or forget. Explicit tool-wide blocks cover every alias.
- `helpers/native_store.py` keeps IDs, text, JSON metadata, model identity and float32 vectors transactionally in `memory.sqlite3`. Search uses native FAISS in the framework; a filtered search ranks the whole index, so nearer records the filter rejects never hide a match. Migrate legacy document records using the restricted reader and existing embedding cache. Preserve legacy files and abort on unsupported records. Re-embed stored text when the model changes.
- Delayed recall results must survive `LoopData` replacement, stay scoped to the originating memory/profile/project, and be consumed once by the next prompt; do not persist live task objects into chat JSON.
- The `load` action accepts numeric `threshold` and `limit` values as native numbers or numeric strings and coerces them before vector search.
- The tool-prompt declaration must start with `args` so native Responses models receive the `memory` tool.
- Auto-recall embeds each prepared query once and reuses that vector for every filtered search; manual `load` keeps the ordinary text-query path.
- The `solutions` area is retired without compatibility code. Opening a store, legacy migration included, sets `area` from `solutions` to `main` in one idempotent statement that leaves IDs, text, vectors, the index revision and the schema version alone. Saved configs may still carry the removed `memory_recall_solutions_*` keys; nothing reads them.
- Knowledge preload imports root files and the `main/` and `fragments/` subfolders only, listed explicitly so a new area never gets an import folder. Files under a `solutions/` folder are no longer imported and their records leave the store on the next preload.
- Keep auto-recall context capability-neutral; memory-tool routing belongs in
  the policy-filtered memory tool prompt.
- Avoid storing transient action-history noise as durable memory.

- PDF and HTML knowledge import use the Document Query sandbox loader, preserving source/page metadata and host-side indexes. Text/CSV loaders remain local. Reusable parser code is available independently of the document tool toggle.

## Work Guidance

- Both dashboard selection toolbars use icon-only actions with accessible labels and the shared borderless close control before the selection count.
- Dashboard selection checkboxes reuse the shared native theme from `webui/index.css`; keep header and row controls 16px and centered in their table cells.
- Keep dashboard metadata JSON-safe without changing shared API serialization.
- Coordinate tool, prompt, and consolidation changes so saved memories remain useful and bounded.

## Verification

- Smoke-test save, recall, delete, dashboard search/update, and knowledge import/reindex after changes.
- Run `tests/test_memory_solutions_retired.py` for the solutions conversion, legacy stores, saved configs and preload folders.
- Run `tests/test_tool_policy.py` and `tests/test_tool_compatibility.py` for action permissions and legacy calls, and `tests/test_webui_tool_compatibility.py` for saved-log rendering.

## Child DOX Index

No child DOX files.
