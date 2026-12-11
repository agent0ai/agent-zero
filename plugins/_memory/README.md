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
- **Memory tools**
  - Uses one `memory` tool with `load`, `save`, `delete`, and `forget` actions.
  - Old `memory_load`, `memory_save`, `memory_delete`, and `memory_forget` calls use the same implementation. Existing action permissions remain effective; permission to load memory does not grant permission to delete it.
- **Automatic conversation memory**
  - Stores durable preferences, project facts, and recurring constraints while filtering transient action-history fragments before insertion.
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
- **Consolidation**
  - `helpers/memory_consolidation.py` contains memory consolidation logic.
- **Tools**
  - `tools/memory.py` (single tool, `action` selects load, save, delete or forget)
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
