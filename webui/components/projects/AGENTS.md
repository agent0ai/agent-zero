# Project Components DOX

## Purpose

- Own WebUI project creation, selection, editing, secrets, model, skill, MCP server, and file-structure components.

## Ownership

- `projects-store.js` owns project state and actions.
- `project-create.html`, `project-list.html`, and `project-selector.html` own project creation and navigation UI.
- `project-edit*.html` files own project editing subsections.
- `project-file-structure-test.html` owns file-structure test UI.

## Local Contracts

- Keep project API payloads synchronized with backend project handlers.
- The Git Repository section in Basic info clones a repository into projects that have no Git repository, with an optional access token that is not stored. The Clone button runs immediately and replaces only the editor's Git status and `git_url`, so other unsaved settings stay in the form and a later save keeps the URL. When worktree status is unavailable, the status row shows the error and the configured origin stays visible.
- The Branch row is a native select when other branches exist. Switching calls the `switch_git_branch` project action and replaces only the editor's Git status; branches open in another worktree stay listed but disabled, and Git errors show under the row. The Worktrees row renders only when the repository has more than one worktree. The repository and last-commit links use the browser addresses from Git status and are omitted when the remote has none.
- Plugins can contribute HTML under `extensions/webui/project-git-actions/` to render below the Git controls in Edit project, including for projects without an origin. Read the edited project name from `$store.projects.selectedProject.name`. Contributions share one wrapping row, so hide a contribution with `x-show` on its visible root to keep the gaps even.
- `loadProjectsList()` retains the current list when response values are unchanged, avoiding sidebar regrouping on window focus. Changed project values and ordering still replace the list.
- Do not expose project secrets in logs, URLs, or long-lived frontend state unnecessarily.
- Preserve scoped settings interactions with plugins, models, skills, and MCP servers.
- Basic info shows Model preset and its Presets button above Git Repository. Model preset selects a global `_model_config` preset; project settings do not own copied model dictionaries or project-local preset definitions.
- Basic info shows Agent profile below Model preset. It edits the project header's `agent_profile`, the agent new chats in the project start with (empty means Global default). Options come from the Agent Editor `list` action for the project's scope and live in the underscore-prefixed `_agents`, so saves never send them; a saved agent missing from that scope stays selected and is labeled unavailable. Its Profiles button opens Manage agents for the edited project through `globalThis.openAgentEditor` and reloads the options when that modal closes, keeping the unsaved choice.
- Agent Editor owns profile-scoped availability mutations. Project edit payloads
  do not include that state, so unrelated project saves cannot restore stale
  toggle values.
- Project form textareas keep their vertical resize grip; the shared settings stylesheet forces `resize: none` on every textarea, so the shared `.projects-form-textarea` rule re-enables it for description, instructions, file-structure, and secrets fields. The same rule disables the shared all-properties transition so dragging the grip stays instant.
- Project switches use the shared form-group spacing to stack the title, description, and switch. Each checkbox references its title and description.
- `project-selector.html` caps its dropdown with `--project-dropdown-available-height`, recomputed from the trigger's viewport position on open and on window resize, so the menu never extends past the window bottom and its rows stay scrollable in short windows. The cap floors at zero like the model switcher, so a trigger near the bottom edge yields a collapsed menu instead of a menu outside the viewport; the shared `.dropdown-menu` `overflow-y: auto` provides the scrolling.
- `#time-date-container` stacks above the composer `#input-section`, so the open project dropdown paints over the chat input; the mobile sidebar overlay stays one layer above the container. Do not lower the container below the composer again.

## Work Guidance

- Verify project edit flows when changing shared project store state.
- Resize the window short and tall with the project dropdown open to confirm the menu still fits and scrolls.

## Verification

- Smoke-test create, select, edit, secrets, LLM, skills, MCP servers, and file-structure flows after changes.

## Child DOX Index

No child DOX files.
