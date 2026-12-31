# Plugin Components DOX

## Purpose

- Own core WebUI plugin settings, info, list, execution, and toggle components.

## Ownership

- Root plugin component files own shared plugin settings and info screens.
- `list/` owns plugin list and execute modal components.
- `toggle/` owns scoped plugin activation UI.
- Store files own plugin modal and settings state.

## Local Contracts

- Keep plugin settings modals bound through `$store.pluginSettingsPrototype` conventions.
- A successful settings save dispatches `plugin-config-saved` on the window with `detail.pluginName` before closing the modal.
- Preserve global and scoped toggle semantics using `.toggle-1` and `.toggle-0`.
- Use notification helpers for plugin UI feedback.
- The plugin list shows its loading placeholder only while a load runs and no list is shown, so a failed load keeps the placeholder eligible and a visible list never gets one; `hasLoaded` follows whether a list is actually shown.
- A loaded list area with zero visible plugins shows the empty-state card driven by the store's `visiblePlugins`/`emptyStateTitle`/`emptyStateText` getters; it stays hidden while loading, while any list is shown, and after failed loads, and `visiblePlugins` is the single filter source for cards and the empty state.
- The Refresh button spins from the store `busy` state, which counts every in-flight refresh, list load and toggle, so overlapping refreshes stop the spinner only when the last one settles.
- Only the latest list request may apply its response; the modal mount loads the active tab through `loadActiveTab()`, and `open()` loads the selected tab itself when the modal is already open, so the tab never waits for a mount load that may not happen.
- A shown list survives a custom/builtin tab switch, without the loading placeholder, until the selected tab's list arrives or its load fails; the hub tab keeps no list. Only the newest list request may apply a response, so a kept list is replaced exactly once and never by another tab's list. Selecting a tab drops ownership of a pending request for another tab so the mount loads the selected tab again.
- Label reset actions `Reset to default` and resolve notification globals when the action runs so late WebUI initialization cannot abort the reset lifecycle.
- Scoped plugins without a custom settings form still expose the standard scope
  selectors and existing-configuration list; do not show inert Save or Reset
  actions for them.

## Work Guidance

- Coordinate plugin API payload changes with `helpers/plugins.py` and plugin API handlers.

## Verification

- Smoke-test plugin list, settings, scoped toggles, plugin info, and execute modal after changes.

## Child DOX Index

No child DOX files.
