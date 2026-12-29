# Editor Plugin DOX

## Purpose

- Own the shared UTF-8 text and code editor surface for canvas and floating modal workflows.

## Ownership

- `api/` owns editor session and WebSocket handlers.
- `helpers/` owns editor text session and open-file context helpers.
- `prompts/` owns agent-visible open-file context.
- `webui/` owns editor panel, preview, store, and main surface.
- `extensions/` owns editor hook contributions.

## Local Contracts

- This always-enabled plugin is the sole file-editing UI; Files Edit and New file route here. The retired `modals/file-editor` UI is removed.
- Keep the ACE instance raw (`__v_skip`); Alpine walks data objects without cycle detection, so a reactive ACE graph in the editor store would overflow the stack at mount.
- Ctrl+F in source mode belongs to ACE; the preview search handles only preview mode and closes when returning to source.
- Source mode uses ACE line numbers and its bundled filename-to-language mapping; JSONL uses JSON highlighting. Preview and formatting controls remain available only for Markdown/plain text.
- Render Markdown preview only while a previewable document is in preview mode; hidden preview bindings must not parse source text.
- Inherit text size, binary detection, and UTF-8 validation from `helpers.file_browser.FileBrowser` (10 MiB by default, configurable in File Browser settings). Files supplies frontend limits through its directory API. Retain save-conflict protection and provider permissions. Authenticated Files opens, creation, Rename, and Save As retain File Browser filesystem access; agent artifact paths remain scoped.
- Tool-result refreshes update already-open code files as well as Markdown, preserving dirty tabs and the existing explicit Markdown handoff policy. Tool-result sync re-opens matches by their stored file id so refresh keeps the stored document when path re-registration fails for files outside artifact roots.
- Remote `/@connections/` documents use `file_browser_connections` process-local sessions and permission-checked provider saves through the shared Editor. Keep remote requests out of local document-store/WebSocket paths; preserve dirty text on failed or conflicting saves. Remote Save As retargets the returned session ID.
- Keep editor session state synchronized across API, WebSocket, and WebUI panel behavior.
- Full-text input and saves above 64 Ki characters use the authenticated HTTP session API to avoid the WebSocket message ceiling; backend text validation still applies.
- Do not expose unsaved content or local paths beyond intended chat/context surfaces.
- Keep the floating Editor modal on the shared surface modal chrome so the header remains draggable while existing Focus mode continues to work.
- Keep Editor Open wired through the File Browser text picker so users can open one or more text or code files with an obvious confirmation action.
- The Editor toolbar is the single file-action row, always visible in the panel: Open, New file, Download, the tree toggle and File Browser Settings live in the leading `editor-file-commands` group, and New file opens the independent Files destination picker and creates a file in the active Editor. Apply any preview edit and save dirty text before downloading the active file.
- The row uses the shared `x-overflow` directive with `data-overflow-section` groups: groups render through `display: contents`, controls that do not fit collapse behind `...`, and a divider shows only between visible groups.
- Keep Save As distinct from Rename: Save As writes the current editor text to a chosen text-file path, including extensionless names, and retargets the active session without removing the original file. Publish exclusively. Recreating a deleted destination reuses its registered document history and advances its version. A competing file or link wins without being overwritten.
- Keep Markdown and plain text on the same toolbar, with full-document source and preview modes plus shared Undo/Redo buttons and keyboard shortcuts. Undo and Redo share the `editor-history-tools` group at the row start, the file commands and the mode toggle follow, the source and preview tools sit after them, and Save, Save As, Rename, Close File and Close All share the `editor-file-tools` group at the row end, with overflow moved controls into the `...` menu while Save stays visible (`data-overflow-keep`); Undo/Redo stay hidden for non-text documents.
- Preserve source chat context ids when opening Markdown files from tool-result canvas handoffs.
- Keep the leading file-commands toolbar group available in the empty Editor state. Reuse the shared Files tree component with Editor-owned state, following the active document directory or Files fallback within the starting folder configured in File Browser settings (default `/a0`).
- Opening an already-open document from the tree selects its tab without reloading unsaved text. Code files open here too; binary previews retain the existing Browser/Desktop routing.
- The right-hand tree uses the same content in canvas/modal hosts and overlays the document at narrow panel widths.
- Mount cleanup is host-specific: canvas close passes its panel element so a late canvas close cannot tear down the active modal.
- Use shared `surface-workspace`, toolbar/control, and separator styles from `webui/css/surfaces.css`; match the lighter Files/Browser panel palette and preserve disabled, active, and keyboard focus states.

## Work Guidance

- Coordinate editor preview and session changes with canvas surface registration.

## Verification

- Smoke-test opening, editing, previewing, and reconnecting editor sessions after changes.
- Run `tests/test_file_tree.py` for tree navigation and host cleanup; verify desktop-to-mobile resizing after canvas/modal handoff.

## Child DOX Index

No child DOX files.
