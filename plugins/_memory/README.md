# Memory

Provide persistent vector-based memory and knowledge retrieval for Agent Zero.

## What It Does

This plugin stores memories and knowledge embeddings in a FAISS-backed vector database, exposes tools for saving and recalling memories, and provides APIs and UI support for browsing, importing, updating, and deleting memory entries.

## Main Behavior

- **Persistent vector store**
  - Stores records and vectors in `memory.sqlite3` per memory subdirectory and builds a native FAISS search index on demand.
  - On first open, migrates legacy document records and reuses cached model embeddings. A cache miss calls the configured model. Keep the original files for rollback.
  - Stores embedding metadata so the index can be rebuilt if the embedding model changes.
- **Knowledge preloading**
  - Loads configured knowledge directories into memory when a database is initialized: files in the root and in `main/` go to the `main` area, files in `fragments/` to `fragments`.
  - CSV import keeps columns in file order, including columns with the same header. Unchanged files keep their previously indexed content until the source file changes.
- **Memory tools**
  - Uses one `memory` tool with `load`, `save`, and `delete` actions. `load` without a query lists what matches the filter, newest first. `delete` takes the IDs that `load` returned, so the agent only removes memories it has seen.
  - Old `memory_load`, `memory_save`, and `memory_delete` calls use the same implementation. A profile that blocked the retired `forget` action has `delete` blocked. Existing action permissions remain effective; permission to load memory does not grant permission to delete it.
- **Automatic conversation memory**
  - Stores durable preferences, project facts, and recurring constraints while filtering transient action-history fragments before insertion. Each turn is read once, when it ends, not the whole chat again.
- **Episodes**
  - Records what happened, and when, in the `episodes` area: one short dated note each time the agent responds, plus one every 12 messages during long work. A turn that only asked about earlier work leaves no note. Each project has its own timeline; chats outside projects share the default one. Subordinate agents record their own work the same way.
  - Episodes decay by folding: once episodes are older than `memory_episodes_detail_days` (10 by default), the five oldest are replaced by one summary, and old summaries by a summary of those after five times as long. Recent time stays detailed, old time gets coarse. The replaced records are deleted for good.
  - Auto-recall adds up to three related episodes, with their dates, next to the recalled memories.
  - The agent reads episodes with the ordinary `load` action: by meaning with a `query`, or for a period with a `filter` on `start` and `end` and no query.
- **Retired `solutions` area**
  - Solutions are no longer extracted or recalled as their own kind; reusable procedures belong to skills. Stored solution records become ordinary `main` memories when their store is opened, and nothing is deleted.
  - `knowledge/*/solutions/` folders are no longer imported. Move files you keep there to `main/`.
- **Dashboard APIs**
  - Exposes search, delete, bulk delete, update, and subdirectory listing endpoints for the memory dashboard.
- **Scoped storage**
  - Supports different memory subdirectories so memory can be separated by context or agent scope.

## Key Files

- **Core memory engine**
  - `helpers/memory.py` implements FAISS storage, index loading, embedding configuration, and knowledge preload.
- **Knowledge import**
  - `helpers/knowledge_import.py` imports external knowledge into memory storage.
- **Episodes**
  - `helpers/episodes.py` records and folds episodes; small extensions under `monologue_start`, `message_loop_end` and `monologue_end` call it.
- **Consolidation**
  - `helpers/memory_consolidation.py` contains memory consolidation logic.
- **Tools**
  - `tools/memory.py` (single tool, `action` selects load, save or delete)
- **API**
  - `api/memory_dashboard.py` powers the memory management dashboard.
  - `api/import_knowledge.py` and `api/knowledge_reindex.py` handle knowledge import and reindexing.

## Configuration Scope

- **Settings section**: `agent`
- **Per-project config**: `true`
- **Per-agent config**: `true`

## Plugin Metadata

- **Name**: `_memory`
- **Title**: `Memory`
- **Description**: Provides persistent memory capabilities to Agent Zero agents.
