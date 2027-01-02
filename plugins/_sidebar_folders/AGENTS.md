# Sidebar Folders DOX

## Purpose

- Own project folders, sorting, filters, and manual ordering for sidebar chats and scheduler tasks.

## Ownership

- `webui/sidebar-folders-store.js` owns presentation, preferences, drag and drop, and folder actions.
- `webui/folder-list.html` reuses the core `chat-tree.html` and the `_scheduler` plugin's shared `task-row.html` components.
- `webui/thumbnail.webp` supplies the plugin gallery thumbnail at 256×256 pixels and under 20 KB.
- `api/layout.py` persists independent project/chat/task order lists through `helpers.kvp`.
- `api/move_chat.py` changes project context for an entire chat family.
- `helpers/archive.py` and `api/archive.py` persist archived chat IDs (`plugin_sidebar_archive` in `helpers.kvp`), enforce family integrity and running/scheduler/background guards, auto-unpin via `_pin_to_top.helpers.pins._lock`, and serve `get`, `archive`, `unarchive`, `archive_bulk`, and `archive_idle` (`10` / `30` days).
- `extensions/webui/sidebar-row-actions-menu/archive-chat.html` contributes per-chat **Archive chat** / **Restore chat** menu actions (hidden for tasks).
- `api/search.py` and `helpers/search.py` search loaded non-background chat/task titles and message logs (excluding archived USER contexts unless `include_archived: true`); task titles use the scheduler's display name. `webui/search.html` owns the single sidebar input, inline or in a popover.

## Local Contracts

- Folder view is enabled by default; config is instance-wide with a flat-view fallback. Register the optional view through the sidebar row-list extension contract, without replacing stores or moving row DOM.
- Default sorting is creation time, newest first, in both views; message activity must not reorder chats unless recent-activity sorting is explicitly selected.
- Reordering folders saves the project order and preserves the selected thread sort. Reordering chats or tasks by drag and drop selects and saves manual sorting.
- Neighboring folder/thread/task drops select the insertion edge that swaps their order; longer moves use the hovered row's midpoint for before/after placement.
- Drag hover reuses the rendered sections and rows; do not regroup chat families on each pointer event or republish an unchanged drop target.
- A grouping pass shares one root list and parent/child index across pins and folders. Filter passes share a child index across families; direct family lookups build a fresh index, preserving current nesting without a persistent cache.
- The folder list passes its existing sections to `sections()`. Retain them when group metadata, row identities and ordering are unchanged; reactive chat metadata continues updating in place without refreshing every row scope.
- Focus refreshes preserve config and order identities when their values are unchanged; the project store preserves unchanged project lists. Refreshes must not rebuild the sidebar solely because a response contains new object instances.
- Config and order loads run in the background (startup and window focus): a failure keeps the current state and logs to the console without a toast, so a restarting server stays quiet. Toasts are for failed user actions and carry no Copy button.
- Both sides of a gap share one insertion target at the following row's top edge, with a bottom edge only after the last row. Drop indicators and released drops use that same target; dragged rows do not target themselves.
- Folder containers receive drops across their padding and expanded contents. Thread-list gaps resolve to the nearest thread, including the last thread's bottom edge; folder headers remain project-move targets for chats. A header drop keeps the current sorting; only under manual sorting does it place the chat first in its new folder. Folder insertion markers surround the whole folder, including its workers, and clear when the drag leaves the list.
- Pin state and row indicators belong to `_pin_to_top`. Each list groups pins above all project folders, including pinned **No project**, with a separator and no subtitle. Pins retain their project/color, appear only once, and return to their own folder when unpinned; project filters also apply to pins.
- Pinned parents retain their nested workers; pinning a worker promotes its whole family without detaching or duplicating it. Only explicitly pinned rows display the Pin to Top indicator.
- Manual ordering stays within the pinned section or the unpinned folders. Reordering pins across projects never changes project assignments, including scheduler tasks. Dropping a pinned chat onto a folder header changes its project while retaining its pin.
- **No project** uses the empty project key and starts pinned first within the default pinned order; its pin action stays available, and explicit manual ordering still applies within the pinned group. Its **Projects** menu action opens the existing global projects list through `$store.projects.openProjectsModal()`.
- Pinned folders reorder among themselves; unpinned folders stay below them. Validate the insertion position, allowing the shared gap after the last pin from either side. Invalid positions show no insertion marker, accept no drop, and do not save order or sorting changes.
- Keep parallel children nested and selectable. Move visible descendants and background workers with their root; retain parent IDs, history, and selection. Reject running families and scheduler-owned contexts before any mutation.
- Use existing project activation/deactivation helpers, persistence, and state invalidation. Restore project/profile state if a family move fails.
- Scheduler tasks retain their configured project; dragging may reorder them within their folder or within the shared pinned section.
- Closed project folders mount their rows only when expanded. Expansion is browser-local, while view, sort, filters, and order survive server/browser reloads. The empty project-filter key means **No project** and must not be replaced with the all-projects default.
- Folder rows use compact spacing tokens; thread lists have no vertical guide border and reuse the smaller core thread dots. Dim empty-folder labels and give their rows the same height as a chat row, preserving space before the next folder.
- Extend list rows `--spacing-xs` beyond the header controls, with the same inset after their last action button. Keep header positions fixed so folder, chat, and worker action columns align in both views.
- Folder actions reuse the standard chat action buttons with a subtle border at rest. Show them on pointer hover, keyboard focus, or while the folder menu is open; touch devices also show them for expanded folders.
- Folder-row new-chat and overflow buttons use accessible labels without tooltips; Chats header controls retain their tooltips.
- Sidebar menus share their pointer scope with the opening row or header. Dismiss after leaving both, allowing a short gap-crossing delay; also dismiss when focus leaves, the surrounding list scrolls, the window resizes, or the header extension unmounts. The search popover stays open on pointer leave so typing is not interrupted; outside click, Escape, focus exit, scroll, a width change, and unmount still dismiss it, while a height-only resize keeps an open search popover because a phone keyboard shrinks the viewport height. Mouse cleanup must not interrupt touch interaction or scrolling inside a menu.
- Resolve the core row menu through its `rowActionsMenu` reference, not shared menu styling classes that community plugins may also use. Header integrations must preserve the core header and its `chats-header-controls` extension point.
- The two list-view extension points are display-only alternatives. Disabling the plugin restores the core lists and existing chat/task controls.
- Register view and sorting callbacks when each list-view extension mounts, and unregister them when it unmounts. Importing the store from another plugin must not hide or filter the core lists while this plugin is disabled.
- Search defaults to Standard below the Chats heading. The input teleports into the core slot between the Chats header row and the foldable list, so it stays usable while Chats is folded. Compact teleports an owned magnifier immediately before New Chat and opens the same input as a popover. No search clears the query and hides both controls. Mode saves in plugin config; query/results stay transient and clear when the chat-list extension unmounts.
- Empty-list copy comes from `emptyMessage(kind)`: `Searching…` while a query is pending, `No matching …` only for an active search, and the plain `No tasks to list.` / `No chats to list.` wording otherwise, styled like the folder list in both views.
- The search placeholder is **Search**; retain its descriptive accessible label. Inline and popover inputs match the composer background, border, and 160ms focus/shadow transition while retaining compact sidebar sizing.
- A search filters both sidebar lists within their existing project/status/activity filters and preserves families when a child matches. Show bounded plain-text excerpts linked to the actual matching chat or task. Temporarily reveal matching folders without saving expansion changes; flat mode uses the same rows without folder headings. Search must not alter `roots()`, shared sorting, or default `sections()` calls used by Welcome Chats; only sidebar rendering opts into search.
- Debounce input, reject stale results/errors, invalidate requests on clear/disable/unmount, and retain auth/CSRF plus the 200-character API query limit. Use literal Unicode case-insensitive matching, not regex or model calls.
- Search previews return server-split text parts with Unicode-safe match emphasis; render only through `x-text`. Keep short leading context, two visible lines aligned with the title, and no hover fill. Omit repeated root-title excerpts, but retain clickable child-title matches. Preview cleanup removes common Markdown formatting only when the literal match survives; never parse transcript HTML.
- Project-level chat archiving stores `{archived: {chat_id: unix_ts}}` under `plugin_sidebar_archive` in `helpers.kvp` behind a reentrant lock, pruning stale IDs only when `AgentContext.all()` is non-empty so cold boot does not wipe records. Archiving and restoring operate on the full chat family (`chat_family`), reject running families, scheduler tasks, and non-USER contexts with HTTP 409, and auto-unpin archived members under `_pin_to_top.helpers.pins._lock`.
- `loadArchived()` runs quietly in the background (preserving object identity when unchanged); `sections()` compares `archivedRows` identities alongside `rows` so unchanged focus refreshes do not rebuild sidebar DOM. Archived root chats render in a collapsed **Archived (N)** sub-row per folder or a single **Archived (N)** section in Flat mode (activating the custom chat view in Flat mode only when archived chats exist or search is active); expansion persists in `localStorage` (`sidebarFoldersArchiveExpanded`). Archiving the currently selected chat switches selection to an active alternate or clears selection.
- Dragging a chat onto an **Archived (N)** drop target archives its family. Folder `...` menus (including **No project**) expose two-step manual bulk selection (**Select chats to archive** with `Select all`, `Archive selected (N)`, `Cancel`) and `$confirmClick`-guarded **Archive idle (> 10d)** / **Archive idle (> 30d)** (`archive_idle` checks newest family activity).
- **Archived in search** (`search_include_archived: false` by default, `Exclude` / `Include`) appears immediately before **Search** in options. `api/search.py` excludes archived USER contexts unless `include_archived: true` (HTTP 400 on non-bool); toggling re-runs active search, and matching archived chats auto-reveal via `isArchiveVisible(...)` without persisting expansion.

## Work Guidance

- Reuse project creation/edit/file dialogs, notifications, native drag events, and Material `x-icon` elements.
- View, sort, and Project/Status/Last activity filters share the plugin configuration API and save automatically from the sidebar menu. Missing or invalid filters fall back to all projects/statuses/times. This plugin has no separate configuration page.
- Project moves and ordering use drag and drop, without move actions in thread menus. Folder-row creation uses the same `chat_add_on` icon as the New chat menu action.
- Header, folder, chat, worker, and task action buttons share hover/focus treatment. Chats header icons use `1.125rem` inside the existing button frames, preserving action-column alignment with the smaller row icons. Header borders appear only on hover; row buttons retain their resting borders. Use `--spacing-xs` between buttons and at row ends. Keep these sidebar-scoped overrides in the plugin's header extension and retain row visibility behavior and confirmation states.
- The options menu contains View (Folders / Flat mode), Sort by, Project, Status, Last activity, Archived in search (Exclude / Include), and Search as its final field (Standard / Compact / No search). Keep native dropdowns consistent with Settings: muted borders, the small radius token, and an opaque menu-colored surface so native option lists remain readable. Use `--spacing-xs` gaps between fields and `--spacing-sm` outer padding. Show focus outlines for keyboard navigation, without a lingering pointer-click ring. Folder expansion belongs to individual folder rows.
- Sort copy uses **Last active**. Chats and tasks share **All**, **Working**, and **Idle**. A family is Working if any member runs without being paused or disabled; otherwise it is Idle, including completed/waiting chats, paused chats, and disabled tasks.

## Verification

- `python -m pytest plugins/_sidebar_folders/tests/ plugins/_pin_to_top/tests/ tests/test_chat_create.py tests/test_sidebar_row_actions.py tests/test_chat_working_animation.py tests/test_webui_chat_deletion.py -q` (includes `test_folders.py`, `test_archive.py`, and `test_search.py`).
- `node plugins/_sidebar_folders/tests/test_frontend.mjs`
- `node --test plugins/_sidebar_folders/tests/test_search_frontend.mjs` and `python -m pytest plugins/_sidebar_folders/tests/test_search.py -q`; verify all search modes, Archived in search exclusion/inclusion and auto-reveal, reload persistence, result clearing, child/task matches, popover dismissal/focus, and independence from Welcome Chats.
- Check unchanged window-focus refreshes avoid sidebar DOM updates; activity metadata must still update clocks, status and names, with regrouping when ordering, filters or family membership change.
- Verify live creation in an explicit project, folder/flat switching, nesting, pins, drag ordering, cross-project chat moves, no-project moves, task actions, reload persistence, and desktop/mobile/light-mode layouts.

## Child DOX Index

No child DOX files.
