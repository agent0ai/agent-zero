# Sidebar Components DOX

## Purpose

- Own left sidebar layout, chat/task lists, top actions, and bottom preferences components.

## Ownership

- `left-sidebar.html` and `sidebar-store.js` own sidebar shell and shared state.
- `top-section/` owns header and quick actions.
- `chats/` owns chat list UI and state; `chat-tree.html` is the shared parent/subagent row for direct and parallel delegation.
- Plugin sections render through the `sidebar-extensions` extension point; core owns the `#extensions-section` container and its layout styles in `left-sidebar.html`, and the `_scheduler` plugin contributes the tasks list there. Core flattens the contribution's thin `x-component` reference so the list's scroll container keeps a bounded height.
- `bottom/` owns lower sidebar controls and preferences panel.

## Local Contracts

- Preserve responsive sidebar behavior and collapsed/expanded state.
- Chats, Tasks, and Preferences fold through the shared sidebar store: `sectionStates` owns the open state and `syncSection(name, element)` applies it as a single `show` class change with no collapse transition, and all three headers carry no `data-bs-toggle`, which without a target only resolves to nothing and no-ops per click. `#chats-section` carries `section-folded` while folded so the sections below move up, and the released space collects below the sections so the folded stack hugs the top under the visor while the panel space-between keeps the bottom block pinned to the panel bottom. While Chats is folded, an open section in `#extensions-section` takes that released height instead (the 40% cap lifts only in that state), so its list fills the space between the top content and the bottom panel.
- Chats, Tasks, and Preferences no longer run Bootstrap's height transition, which resized the section through intermediate frames so the chat list arrived only after the transition; a direct toggle slides through the store's measured animation instead.
- A fold applies the wrapper's fold class as its slide starts so a sibling takes the freed space during the slide, and an unfold clears it only when the slide settles so a sibling never shrinks before the growing section reaches its height; both directions measure their start height in the settle layout, so reversing a section mid-slide never counts the animating space twice. The chats wrapper markup carries no class binding for this; the store is the only owner.
- A slide pins only the lists inside its own box, so a section sharing the flush flows into the freed space instead of leaving a gap, and the whole header row toggles its section while clicks on its inner controls keep their own actions.
- Off-screen chat and task rows skip layout through `content-visibility: auto` with an `auto` intrinsic size close to the measured row height, so folding or scrolling a list with hundreds of rows no longer lays out every row in one frame.
- The Chats chevron closes its header row after the header actions, in the same column as the Tasks and Preferences chevrons. All three are `chevron_right` icons with the colour, size and spacing of the header action icons (shared `.arrow-icon` rule in `index.css`), so they line up with the last action button of the rows below and brighten when their title is hovered. The row is the fold control, so the title and the free row space outside the action cluster fold the section, while the header action cluster with the gaps between its buttons, and every button, link, form field, plugin control and label inside the row never fold it; the action cluster keeps the default cursor, so the gaps between its buttons never look clickable.
- A short landscape viewport (`max-height: 600px` and `orientation: landscape`) keeps at most one foldable section open on toggle, load and resize; an open Chats or Tasks section takes the height the folded ones release, the folded headers stay fully visible while Chats is folded (the top area keeps its content and an open Preferences list scrolls inside the bottom panel), and with Chats open the top area scrolls to keep the list and the sections below reachable; very short viewports scroll the panel instead of clipping any section. The header Chat Actions menu is not a foldable section and never folds one. In this viewport the top area keeps its content height while every section is folded, the divider and version label stay at the panel bottom, and a chats or tasks section open bounds the top area to the leftover height so its list scrolls inside. On load or rotation the first open section in Chats, Tasks, Preferences order wins; that fold belongs to the viewport and is not stored, so leaving short landscape restores the stored sections, while a fold from an explicit toggle is stored.
- Any short viewport (`max-height: 600px`) scrolls the top area, and an open Chats section keeps the top area's height, so the chat list and the sections below it stay reachable in portrait and landscape.
- The panel spans the full app height with `100dvh` and the body height floor shrinks with the viewport, so a low-height viewport shows the whole sidebar.
- In a short landscape viewport the top area's top margin shrinks, so the single open section gains real height; the brand logo stays visible and the stacked section headers keep the desktop spacing rhythm.
- The shared chat row accepts passive subtitles at `chat-row-metadata` using the row's Alpine `context`. Keep the slot below `.chat-list-button` so plugins can continue decorating the title and pin together.
- Keep chat and task list updates compatible with WebSocket state sync.
- Contexts with `parent_context_id` render as indented children beneath their parent chat; they must remain selectable while hidden from the top-level chat list.
- A parent may also be a task row from the tasks store, so task rows nest subordinate chats the same way chat rows do, with the same chevron, expansion state and shared `chat-tree.html` rows. A child whose parent is neither a chat row nor a rendered task row stays in the top-level list instead of disappearing, so a task subordinate stays reachable while the tasks section is collapsed; selecting a task subordinate expands its task row.
- The orphan check reads the task rows the list actually renders (`visibleTasks()` through the row-list extensions), so a task hidden by a filter releases its subordinate chats to the top-level list instead of hiding them in both lists.
- An empty Tasks list keeps the `No tasks to list.` copy in the folder list's muted full-opacity style; `Searching…` and `No matching …` stay reserved for an active search.
- The shared chat tree recurses through every subordinate level, mounting children only while expanded. Selecting or restoring a descendant expands all ancestors in both list views.
- Child indentation uses `--spacing-md` + `--spacing-xs` for the first two child levels, tapers at the third, and stops increasing after it, preserving room for titles and actions in narrow sidebars.
- Chat tree expand/collapse controls use a parent-only leading slot, with right/down chevrons for collapsed/expanded state. Use spacing tokens for compact rows and the additional child indentation without consuming normal chat row text margin.
- A selected chat with children auto-expands once during context hydration at every depth, including a selected subagent that delegates again, unless the user has already toggled it.
- The Tasks list is reserved for task contexts provided by plugins and must not be used for chat-bound parallel children.
- Running parent and child chats share the chat-list working-bubble animation; keep it scoped away from task and connection-status indicators.
- Chat and task lists reclaim the same part of the sidebar's left content inset so their project bubbles align, while their section headers retain the standard sidebar inset.
- Chat-row action buttons consume layout width only while a pointer row is hovered or while that row is selected on a touch device.
- Row overflow menus choose the roomier side of their trigger and cap their height to the available viewport so plugin actions remain reachable.
- Built-in chat and task overflow menus follow the standard row actions; plugin controls may contribute to the row menu through `sidebar-row-actions-menu`, other plugin controls remain direct row actions.
- Task rows keep View details as a direct action and contribute Edit Task, Run Task, Clear Task Chat and Delete Task through `sidebar-row-actions-menu`.
- The extension loader wraps every `sidebar-extensions` contribution in nested component hosts; flatten the loader's inner host in `#extensions-section` so a plugin section's inner scroll container stays in the sidebar flex chain, while deeper wrappers stay the contributing component's responsibility.
- The shared row menu disarms its confirm buttons whenever the open row changes, so a closed or switched menu never acts on the next single click.
- Row overflow buttons retain accessible labels without tooltips; Chats header controls retain their tooltips.
- `chats.saveChat(ctxid)` exports an explicit context without changing selection; omitted IDs retain current-chat behavior.
- Cancelling the Load Chat file chooser resolves without calling `chat_load` or showing a success/error notification.
- `sidebar-row-actions-menu` owns plugin-contributed row-menu actions; list-order plugins register stable sort and divider callbacks through the sidebar store instead of patching chat/task stores or injecting row DOM.
- `sidebar-chats-list-view` and `sidebar-tasks-list-view` host plugin list presentations. A row-list extension may expose `hasView()` to hide the default list; both presentations reuse the core row components and their inherited `context`/`task` scopes. `#sidebar-chats-search-slot` sits between the Chats header row and `#chats-collapse`, so plugin controls teleported into it stay visible while the section is folded.
- The default chat and task lists evaluate their rows through one hoisted effect per list into a local `rows` array, and the divider bindings reuse that array; the chats orphan check walks a parent-id set built once per evaluation, so a section fold cannot re-run a per-row scan over every context.
- List-view callbacks belong to their mounted extensions, not store initialization. Use `unregisterRowListExtension(kind, name)` on unmount to restore the default list and remove only the departing extension's sorting and dividers.
- `chats.newChat(projectName)` passes an explicit project choice to `chat_create`; omitted project names retain inheritance behavior, and an empty name explicitly creates a chat without a project.
- `chats.resetChat(ctxid)` resets backend history and clears that context's model setup gate after success; log-GUID synchronization replaces the transcript and message cache in all observing tabs.
- Bottom version information shows its commit timestamp in UTC without a timezone suffix and remains on one line.
- Avoid text or controls overflowing fixed sidebar widths.
- The sidebar closes when the viewport crosses into the 768px mobile layout, not on every resize: mobile keyboards resize the viewport while the user opens it.
- Instance-level interface visibility preferences own independent mobile and desktop states for the chat-top controls and right canvas rail; mobile uses the shared 768px breakpoint.
- Process-detail preference changes must use the message renderer's async expansion hooks and honor an explicit chat-history render target so staged pages are ready before an atomic swap.
- The utility-message preference controls both individual utility steps and utility-only process-group chrome so hidden utility runs cannot leave empty headers in the transcript.
- Chat deletion removes the sidebar row optimistically in the same render batch as fallback selection. Keep successful local deletion tombstones for the page session so out-of-order poll or push snapshots cannot reinsert rows; restore the row and clear its tombstone if the delete request fails.
- A deletion covers the chat and every chat nested under it, because the server removes them together: rows, tombstones, draft cleanup and rollback apply to the whole family, and no member may become the fallback selection, since viewing a deleted context creates it again.
- After the server accepts the delete, drop that chat's unsent composer attachments and text draft; a cleanup failure must never roll the deletion back.
- Chat selection must synchronize the sidebar store even when the low-level context has already switched to the requested ID.
- Context snapshots preserve the Alpine contexts-array and row identities while their order is stable, updating changed row metadata in place so streaming log counters do not reconcile the whole chat list. Additions, removals, reordering, and deletion tombstones must still replace the visible list; selection and parent-expansion synchronization must not publish unchanged state.

- Preserve `canvas:<surface-id>` visibility entries even when a plugin is absent, so later registration restores its saved choice.

## Work Guidance

- Coordinate navigation and state changes with WebSocket sync and chat/project stores.

## Verification

- Smoke-test sidebar collapse, chat list, task list, quick actions, and preferences after changes.

## Child DOX Index

No child DOX files.
