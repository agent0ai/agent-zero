# Settings Components DOX

## Purpose

- Own WebUI settings shell and built-in settings subsections.

## Ownership

- `settings.html` and `settings-store.js` own the settings shell and state.
- Subdirectories own settings areas such as agent, external, developer, MCP, backup, plugins, secrets, skills, tunnel, and A2A.
- `mcp/client/` owns the global/project MCP server manager, server search, raw JSON editor surface, examples modal, server tool detail modal, MCP scanner modal, scan checks, and scan prompt assets.
- `skills/` owns skill listing, importing, standalone skill scanning, uploaded archive scan preparation UI, scanner modal, scan checks, and scan prompt assets.

## Local Contracts

- Agent Config shows the unusable response limit below the default agent profile; Advanced Settings contains the knowledge subdirectory and project inheritance controls.
- Working directory includes Host workspace tree limits. Use container settings defaults on and shows the current default-workdir values disabled; turning it off exposes independent saved overrides. Use normal Settings Save/Cancel semantics. This section controls prompt maps, never Launcher scopes, host selection, or permissions.
- `file-browser/` owns the Files settings page, with appearance, remote folders/plugin controls, file limits and archives in that order. Use standard stacked Settings field rows rather than a bespoke two-column grid. The Files gear and provider plugin shortcuts open this category. Appearance includes the browser-local tree starting folder shared by Files and Editor, defaulting to `/a0`. Remember-location is a normal Settings draft; existing immediate Files limit writes also update the open Settings draft to avoid stale overwrite. Appearance also owns the Files path bar style (`buttons` breadcrumbs default or `raw` plain text path with the Up button), shown in Settings as Breadcrumbs and Text.
- File Browser appearance includes browser-local **Separate browsing per chat**, enabled by default. It switches the primary browser between retained per-chat views and a shared session; Welcome Files always keeps its own view. Sorting/view/path-bar/tree defaults remain shared.
- The tunnel component paths are compatibility entries for `plugins/_tunnel/webui/`; feature UI and its store are owned by that plugin.
- Keep settings payloads synchronized with backend APIs and plugin settings contracts.
- Backup creation starts a background job, polls its status with short authenticated requests, and downloads the completed ZIP. Closing the modal stops polling/download consumption and retains the job ID in the store; Resume Backup continues it. Failed or expired jobs allow a fresh backup, and successful downloads clear the resume state.
- Closing detaches a pending status request immediately so Resume Backup can start a fresh attempt. Late responses from the closed attempt leave the resumed operation unchanged.
- Backup start requests normalize an omitted or null `include_hidden` to `true`, matching preview and dry-run; explicit `false` excludes hidden files.
- Self-update reconnect polling uses the backend health timeout, falling back to 600 seconds, plus the existing 30-second restart buffer. Successful health recovery reloads immediately.
- Settings tabs that expose plugin `settings_sections` must mount `settings/plugins/plugins-subsection.html` with matching `data-tab` and sidebar/nav section IDs.
- Do not store secrets in localStorage, URLs, or console output.
- Preserve Store Gating and modal footer conventions in settings components.
- Mobile navigation uses a native section picker grouped by category; desktop keeps the searchable tree. Both use the same section list and scroll state.
- Save's disabled binding must return a boolean even before the optional File Browser store loads; an undefined Alpine binding disables the button.
- Interface control visibility is edited as a Save/Cancel draft, persisted with instance settings, and applied through the shared frontend preference store after Settings saves successfully.
- Bundled controls contributed by plugins add their Interface row through
  `interface-controls-end` and register visibility defaults with the shared
  preference store.
- MCP manager tool toggles write `disabled_tools` into the draft JSON and require Apply before changing the running MCP tool set.
- Confirmed MCP server removals apply immediately and refresh server status; other MCP manager draft edits still require Apply.
- MCP manager local command forms accept shell-style command and argument lines; quote argument values that intentionally contain spaces.
- MCP server status rows show an **Instructions** marker for servers that sent initialize instructions (`has_instructions`), and the server tool detail modal shows them in a collapsed **Server instructions** block as plain text (`x-text`, never `x-html`). The tool-count button reads **Details** when every tool is disabled but the server sent instructions, so the detail view stays reachable.
- The MCP scan prompt's inspection summary carries the scanned server's instructions. Fill scan prompt placeholders in one pass (`fillScanTemplate`) so inserted server text is never searched for placeholders or `$&` patterns, and render the scan report with `renderSafeMarkdown`, since it can quote server-controlled text.
- Interface nests registered canvas surfaces under the right canvas rail control, using their plain titles, with independent mobile/desktop visibility in the same Save/Cancel draft. `open(tab, section)` supports direct section entry; initial scrolling waits for component markup and uses instant positioning so scroll anchoring follows later content growth.
- Long settings textareas that benefit from a grip carry the `resizable-textarea` class, which re-enables the vertical resize grip the shared stylesheet suppresses and drops the all-properties transition so dragging follows the pointer.
- The skills import upload area registers `data-internal-dropzone` and accepts dropped `.zip` packs through the import store instead of the chat attachment overlay.

## Work Guidance

- Prefer subsection-local stores for complex settings areas.
- Coordinate plugin settings UI changes with `webui/components/plugins/` and `plugins/AGENTS.md`.
- Keep MCP scanner checks and prompt assets close to the MCP client modal so scanner behavior remains reviewable with the UI that invokes it.
- Keep Skills scanner checks and prompt assets close to the Skills settings section so scanner behavior remains reviewable with import and standalone scan entry points.
- Keep MCP manager search and toggle affordances consistent between global and project scope because both are rendered by the same client modal.

## Verification

- Smoke-test changed settings tabs, Interface mobile/desktop selectors, and save/reload behavior after visible or API changes.

## Child DOX Index

No child DOX files.
