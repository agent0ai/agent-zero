# Memory Plugin DOX

## Purpose

- Own persistent memory, knowledge import, vector indexing, and memory management UI.

## Ownership

- `helpers/memory.py` owns the memory areas (`main`, `fragments`, `episodes`), FAISS store loading, embedding metadata, and knowledge preload.
- `helpers/episodes.py` owns episodic memory: the per-chat marker, recording, and folding with its group size (5). The `monologue_start`, `message_loop_end` and `monologue_end` extensions only call it.
- `helpers/knowledge_import.py` and `helpers/memory_consolidation.py` own import and consolidation behavior.
- `tools/memory.py` owns the single `memory` tool whose `action` arg selects load, save or delete.
- Legacy `tools/memory_{load,save,delete}.py` files re-export that implementation for saved prompts/calls. Their names fix the action regardless of supplied arguments; only `memory` is advertised to models.
- The memory tool logs messages as its own `memory` type with icon verb headlines; `extensions/webui/get_message_handler/` owns the shared `MEM` badge presentation in the behavior adjustment brain pink accent and `extensions/webui/get_process_step_types/` registers the types.
- `get_tool_message_handler` reuses the memory renderer for saved `type="tool"` logs with legacy memory names.
- Memory search steps show the recorded action, query, match count and a short excerpt when recall returns matches. Saved `memory_load` calls use this summary even when they have no action field. Full results stay in View details.
- `api/` and `webui/` own memory dashboard and knowledge reindex/import flows.
- `extensions/webui/` owns the welcome-screen Memory card and the quick-actions dropdown entries.
- `prompts/`, `default_config.yaml`, and `plugin.yaml` own memory prompts, defaults, and metadata.

## Local Contracts

- Keep memory scoped by configured subdirectory/context.
- Shared tool policy preserves saved per-action memory permissions in both unified and legacy calls; an allowed load must not grant save or delete. Explicit tool-wide blocks cover every alias.
- Deleting needs IDs the agent has seen: `delete` takes `ids` as a list (or the comma-separated string of older calls) and removes those records plus the ones derived from them. There is no delete by query for the agent. The retired `forget` did that, and its exact-match pass removed every record whose text or metadata contained the query. `Memory.delete_documents_by_query` stays for fragment replacement only and matches by similarity alone.
- `helpers.tool_policy` reads a saved `memory_forget` permission as the `delete` permission, so a profile that blocked forget has delete blocked.
- `helpers/native_store.py` keeps IDs, text, JSON metadata, model identity and float32 vectors transactionally in `memory.sqlite3`. Search uses native FAISS in the framework; a filtered search ranks the whole index, so nearer records the filter rejects never hide a match, and stops at the caller's score floor. Migrate legacy document records using the restricted reader and existing embedding cache. Preserve legacy files and abort on unsupported records. Re-embed stored text when the model changes.
- Delayed recall results must survive `LoopData` replacement, stay scoped to the originating memory/profile/project, and be consumed once by the next prompt; do not persist live task objects into chat JSON.
- The `load` action accepts numeric `threshold` and `limit` values as native numbers or numeric strings and coerces them before vector search.
- The tool-prompt declaration must start with `args` so native Responses models receive the `memory` tool.
- Auto-recall embeds each prepared query once and reuses that vector for the memory and episode filters; manual `load` keeps the ordinary text-query path. Without `memory_recall_query_prep` the query is the plain text of the request (`user_message`, or `user_intervention`), never the history: the local encoder reads only the first 256 tokens, which the seeded greeting and the JSON wrapper would otherwise fill, bringing the same unrelated records back in every chat. A turn without request text recalls nothing. `memory_recall_history_len` feeds only the query-prep and post-filter prompts.
- Auto-recall keeps two buckets: memories (`main`, `fragments`) and up to `memory_recall_episodes_max_result` episodes, rendered with their `start` and `end` through `agent.system.episodes.md`. Episodes never take a slot from memories. `episodes.recall_filter` leaves out what the agent's history already holds: the chat's own unfolded episodes while their messages are still there (`seq` not older than the first message kept), and the unfolded episodes that its superiors and subordinates (`episodes.lineage`, read from the live chats' `parent_context_id`) wrote since the chat began, which tell the same work from the other side. What a superior wrote before the chat began, and what sibling subordinates wrote, stays recallable. `Memory.search_similarity_threshold` takes that filter as a callable over record metadata, next to the usual filter string.
- An episode is one `episodes` record per recorded stretch of an agent's chat: at every `monologue_end`, and at `message_loop_end` once `memory_episodes_interval` messages are unrecorded. A subordinate is the top agent of its own child chat and records there the same way, with that chat's ID in `chat`, its own marker and its own log block; the superior's episode covers the delegation and the result it got back. In a subordinate's stretch the asking side is labelled `superior agent`, so the entry never reports the superior's requests as the user's. Recording runs in a background `DeferredTask`; an interval check skips while one runs, the recording at the response waits for it on a per-chat `asyncio.Lock` (no parked thread) and records the rest. Its one `util` log block is created when the recording is scheduled and updated in place with the outcome and any fold, so it sits where recording began and never replaces the progress after the response.
- The marker lives in persisted agent data: `episode_seq` (last recorded message sequence) and `episode_start` (when the unrecorded stretch began). `monologue_start` sets them when missing, so chats from before the upgrade start recording at their next turn. A turn that starts with episodes off clears the marker, so work done meanwhile is not recorded once they are back on. A marker past the last message (history rebuilt by compaction or branching) is reset the same way as a missing one. Only a stored episode advances the marker, and the chat is saved right after so a restart cannot record a stretch twice.
- Episode metadata is `area`, `level` 0, `start`, `end`, `chat` (context ID) and `seq` (`[first, last]` message sequence), next to the standard `id` and `timestamp` (the save time). `start` and `end` are the user's local wall time without offset (`2026-12-02T09:10:00`), so string order is time order. AutoDream reads the area name, `chat` and `timestamp`; keep them as they are.
- The summary uses `memory.episode.sys.md`, `memory.episode.msg.md` and the utility model: what happened in the stretch in at most 120 words, no dating words, and none of the agent's housekeeping. For a stretch that only looked back at earlier work, with nothing new said, checked or done, the writer returns a single dash (when in doubt it writes the entry): nothing is stored, the marker moves on, and the log says so. A record of the question would otherwise be the nearest match the next time someone asks. The message template closes with the task after the stretch, so a weaker utility model writes the entry instead of continuing the conversation. Every stretch goes through the writer, short ones included: only the writer can tell a short question about the past from a short piece of work, and a stretch stored as is would keep the tool-call JSON. A failed or empty summary stores nothing and the stretch joins the next episode. Messages that history compression already replaced with a summary are not part of `messages_since` and are missing from the episode.
- Folding replaces five records of one level with one summary of level + 1. A record may fold once its `end` is older than `memory_episodes_detail_days × 5^level`. The five oldest such records of the lowest level fold together, so a fold covers one unbroken stretch of time and the spans of a level's folds never overlap. Grouping by vector similarity was measured and removed: it did not produce single-subject folds and made spans overlap. One utility call with `memory.episode_fold.sys.md` writes the summary, which keeps the date of each thing it retains, then, if the five are still stored with the text that was summarised, one `insert_documents(..., delete_ids=...)` transaction inserts the fold and deletes the five: no archive, no parent or child links. A fold has `start` and `end` spanning its records and no `chat` or `seq`.
- At most one fold runs after each stored episode and one at a time per memory scope (an in-process set of busy subdirs; a second attempt returns). No timer, `job_loop` pass or chat scan may trigger folds. Fewer than five foldable records, an empty summary or a failed call change nothing.
- Settings added after a user saved the plugin config are absent from it: read them with `.get(key, default)` and seed the settings field with `x-init`.
- `load` with an empty `query` lists the records matching `filter`, newest first by `end` or `timestamp`, without embedding anything. A filter naming a field a record lacks excludes that record quietly.
- The `solutions` area is retired without compatibility code. Opening a store, legacy migration included, sets `area` from `solutions` to `main` in one idempotent statement that leaves IDs, text, vectors, the index revision and the schema version alone. Saved configs may still carry the removed `memory_recall_solutions_*` keys; nothing reads them.
- Knowledge preload imports root files and the `main/` and `fragments/` subfolders only, listed explicitly so a new area never gets an import folder. Files under a `solutions/` folder are no longer imported and their records leave the store on the next preload.
- Keep auto-recall context capability-neutral; memory-tool routing belongs in
  the policy-filtered memory tool prompt.
- Keep recall hints short and capability-neutral. Teach durable updates, ID-based deletion and episode filters in the memory tool prompt; avoid storing transient actions.
- Consolidating one fragment (keyword call, searches, analysis call) has `processing_timeout_seconds` (60). When it runs out the fragment is stored as it came, unconsolidated: a slow utility model never costs a memory. The analysis reply has no `reasoning` field: nothing stores or shows it, so the model is not asked to write it.
- Fragment memorization never reads the memory tool's own results (`memory` and its legacy names): they are stored already, and a weaker utility model writes them again as new fragments, each paying a keyword and an analysis call and rewording the record it came from. The agent's calls and replies are still read.
- Fragment memorization reads each message once: at `monologue_end` it takes the messages after its marker (`_memorize_seq`, in unsaved agent data), not the whole chat. Without a marker reading starts at the current turn and never later, whatever a rebuilt history left in the marker; a marker before the turn brings in a turn that was stopped. The marker moves only after the utility call returned, so a failed call is read again with the next turn.
- The initial VectorDB progress line starts without a leading blank line; later knowledge-import lines carry their own separators.

- Knowledge import skips dotfiles and `AGENTS.md` DOX contracts at any depth; a previously imported one is removed from the index and vector store on the next preload.
- PDF and HTML knowledge import use the Document Query sandbox loader, preserving source/page metadata and host-side indexes. Text/CSV loaders remain local. Reusable parser code is available independently of the document tool toggle.
- CSV import matches cells to headers by position so repeated headers retain every value. Row metadata counts nonblank data records from zero.

## Work Guidance

- Both dashboard selection toolbars use icon-only actions with accessible labels and the shared borderless close control before the selection count.
- Dashboard selection checkboxes reuse the shared native theme from `webui/index.css`; keep header and row controls 16px and centered in their table cells.
- Keep dashboard metadata JSON-safe without changing shared API serialization.
- Coordinate tool, prompt, and consolidation changes so saved memories remain useful and bounded.

## Verification

- Smoke-test save, recall, delete, dashboard search/update, and knowledge import/reindex after changes.
- Run `tests/test_memory_episodes.py` for recording, the marker, interval and response recordings, `load` by filter, folding (levels, ages, the oldest five with spans that do not overlap, single transaction, failures), a look-back turn storing nothing, and recall of the same facts with episodes present.
- Run `plugins/_memory/tests/test_knowledge_import.py` for excluded files, repeated CSV headers and row metadata.
- Run `tests/test_memory_solutions_retired.py` for the solutions conversion, legacy stores, saved configs and preload folders.
- Run `tests/test_memory_fragments_scope.py` for what fragment memorization reads: each turn once, a stopped or failed turn with the next one, and the current turn after a restart or a rebuilt history.
- Run `tests/test_tool_policy.py` and `tests/test_tool_compatibility.py` for action permissions and legacy calls, and `tests/test_webui_tool_compatibility.py` for saved-log rendering.

## Child DOX Index

No child DOX files.
