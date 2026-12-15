import base64
import re
import shutil
import subprocess
from pathlib import Path

import pytest


PROJECT_ROOT = Path(__file__).resolve().parents[1]
STORE_PATH = Path("webui/components/plugins/list/pluginListStore.js")

PRELUDE = """
const control = { pending: [], errors: [] };
const api = {
  callJsonApi: (endpoint, body) =>
    new Promise((resolve, reject) => control.pending.push({ endpoint, body, resolve, reject })),
};
const createStore = (_name, value) => value;
const callJsExtensions = () => {};
const notificationStore = { frontendError: (...args) => control.errors.push(args) };
const defaultPriority = 0;
const renderSafeMarkdown = (text) => text;
const pluginSettingsStore = {};
const pluginExecuteStore = {};
const fileBrowserStore = {};
const markdownModalStore = {};
const window = {};
export { control, window };
"""


def store_url() -> str:
    source = re.sub(
        r"^import[\s\S]*?;\n", "", (PROJECT_ROOT / STORE_PATH).read_text(encoding="utf-8"), flags=re.M
    )
    return "data:text/javascript;base64," + base64.b64encode((PRELUDE + source).encode()).decode()


def run_store_check(checks: str) -> None:
    subprocess.run(
        ["node", "--input-type=module"],
        input=f"const STORE_URL = {store_url()!r};\n" + checks,
        text=True,
        check=True,
        timeout=15,
    )


# node ships in the Agent Zero image, so the skip only protects bare source checkouts
requires_node = pytest.mark.skipif(not shutil.which("node"), reason="node is required")


@requires_node
def test_failed_first_load_keeps_the_placeholder_truthful() -> None:
    run_store_check(
        """
import assert from 'node:assert/strict';
const { store, control } = await import(STORE_URL);
const placeholderVisible = () => store.loading && !store.hasLoaded;

const first = store.loadActiveTab();
assert.equal(placeholderVisible(), true);
control.pending[0].reject(new Error('backend down'));
await first;
assert.equal(store.hasLoaded, false, 'a failed first load must not latch hasLoaded');
assert.equal(store.plugins.length, 0);
assert.equal(placeholderVisible(), false, 'nothing is loading after the failure');

const second = store.loadActiveTab();
assert.equal(placeholderVisible(), true, 'the placeholder must return when there is no list');
control.pending[1].resolve({ plugins: [{ name: 'alpha' }] });
await second;
assert.equal(store.hasLoaded, true);
assert.deepEqual(Array.from(store.plugins, plugin => plugin.name), ['alpha']);

const third = store.refresh();
assert.equal(store.loading, true);
assert.equal(placeholderVisible(), false, 'the placeholder must not cover a visible list');
control.pending[2].resolve({ plugins: [{ name: 'alpha' }] });
await third;
assert.equal(store.hasLoaded, true);
"""
    )


@requires_node
def test_overlapping_refreshes_keep_the_spinner_until_the_last_settles() -> None:
    run_store_check(
        """
import assert from 'node:assert/strict';
const { store, control } = await import(STORE_URL);

const first = store.refresh();
const second = store.refresh();
assert.equal(control.pending.length, 2);
assert.equal(store.refreshing, true);
assert.equal(store.busy, true);

control.pending[0].resolve({ plugins: [] });
await first;
assert.equal(store.refreshing, true, 'one settled refresh must not stop the spinner');
assert.equal(store.busy, true);

control.pending[1].resolve({ plugins: [] });
await second;
assert.equal(store.refreshing, false, 'the spinner stops when the last refresh settles');
assert.equal(store.busy, false);
assert.equal(store.loading, false);
"""
    )


@requires_node
def test_slower_earlier_response_cannot_replace_the_active_tab_list() -> None:
    run_store_check(
        """
import assert from 'node:assert/strict';
const { store, control } = await import(STORE_URL);

const slow = store.setTab('custom');
const fast = store.setTab('builtin');
control.pending[1].resolve({ plugins: [{ name: 'builtin-one' }] });
await fast;
control.pending[0].resolve({ plugins: [{ name: 'custom-one' }] });
await slow;

assert.deepEqual(Array.from(store.plugins, plugin => plugin.name), ['builtin-one']);
assert.equal(store.loadCount, 0, 'every started request must be counted back out');
assert.equal(store.loading, false);
"""
    )


@requires_node
def test_failed_custom_load_does_not_fall_back_to_builtin() -> None:
    run_store_check(
        """
import assert from 'node:assert/strict';
const { store, control } = await import(STORE_URL);

const loading = store.loadActiveTab();
control.pending[0].reject(new Error('backend down'));
await loading;

assert.equal(control.pending.length, 1, 'a failed load must not trigger the builtin fallback');
assert.equal(store.activeTab, 'custom');
assert.equal(store.hasLoaded, false);
"""
    )


@requires_node
def test_tab_switch_keeps_the_previous_list_visible_until_the_new_tab_loads() -> None:
    run_store_check(
        """
import assert from 'node:assert/strict';
const { store, control } = await import(STORE_URL);

const initial = store.setTab('custom');
control.pending[0].resolve({ plugins: [{ name: 'custom-one' }] });
await initial;
assert.deepEqual(Array.from(store.plugins, plugin => plugin.name), ['custom-one']);

const switched = store.setTab('builtin');
assert.equal(store.activeTab, 'builtin');
assert.deepEqual(Array.from(store.plugins, plugin => plugin.name), ['custom-one'], 'the previous list must stay visible during the switch');
assert.equal(store.hasLoaded, true);
assert.equal(store.selectedPlugin, null, 'the previous tab selection must not survive the switch');
assert.equal(store.loading, true);
assert.equal(store.loading && !store.hasLoaded, false, 'the placeholder must not cover the still-shown list');

control.pending[1].resolve({ plugins: [{ name: 'builtin-one' }] });
await switched;
assert.deepEqual(Array.from(store.plugins, plugin => plugin.name), ['builtin-one'], 'the new tab list must replace the old one');
assert.equal(store.loadedTab, 'builtin');
assert.equal(store.hasLoaded, true);
assert.equal(store.loading, false);
"""
    )


@requires_node
def test_failed_switch_load_clears_the_kept_list_and_restores_the_placeholder_eligibility() -> None:
    run_store_check(
        """
import assert from 'node:assert/strict';
const { store, control } = await import(STORE_URL);

const initial = store.setTab('custom');
control.pending[0].resolve({ plugins: [{ name: 'custom-one' }] });
await initial;

const switched = store.setTab('builtin');
assert.deepEqual(Array.from(store.plugins, plugin => plugin.name), ['custom-one'], 'the kept list must be visible while the switch loads');
control.pending[1].reject(new Error('backend down'));
await switched;

assert.deepEqual(store.plugins, [], 'a failed switch load must not leave the previous tab list visible');
assert.equal(store.hasLoaded, false);
assert.equal(store.loadedTab, '');
assert.equal(control.errors.length, 1, 'the active load failure must notify');
assert.equal(store.loading && !store.hasLoaded, false, 'nothing is loading after the failure, so the placeholder is off');
"""
    )


@requires_node
def test_open_during_a_pending_load_never_shows_another_tabs_list() -> None:
    run_store_check(
        """
import assert from 'node:assert/strict';
const { store, control } = await import(STORE_URL);

const mount = store.loadActiveTab();
assert.equal(control.pending.length, 1);

await store.open('builtin');
assert.equal(store.activeTab, 'builtin');
const remount = store.loadActiveTab();
assert.equal(control.pending.length, 2, 'the mount must load the selected tab');

control.pending[0].resolve({ plugins: [{ name: 'custom-one' }] });
await mount;
assert.equal(store.plugins.length, 0, 'a stale response must not fill the selected tab');
assert.equal(store.hasLoaded, false);

control.pending[1].resolve({ plugins: [{ name: 'builtin-one' }] });
await remount;
assert.deepEqual(Array.from(store.plugins, plugin => plugin.name), ['builtin-one']);
assert.equal(store.loadCount, 0);
"""
    )


@requires_node
def test_open_on_a_mounted_modal_loads_the_new_tab() -> None:
    run_store_check(
        """
import assert from 'node:assert/strict';
const { store, control, window } = await import(STORE_URL);
let opened = 0;
window.openModal = () => { opened++; };
window.isModalOpen = () => opened > 0;

await store.open('custom');
assert.equal(control.pending.length, 0, 'a closed modal leaves the load to its mount');
const mount = store.loadActiveTab();
assert.equal(control.pending.length, 1, 'the mount loads the first tab');

const second = store.open('builtin');
assert.equal(store.activeTab, 'builtin');
assert.equal(control.pending.length, 2, 'the second open must start a request for the new tab');
assert.equal(store.loading, true);

await store.loadActiveTab();
assert.equal(control.pending.length, 2, 'a mount during the in-flight load must not start a duplicate');

control.pending[0].resolve({ plugins: [{ name: 'custom-one' }] });
await mount;
assert.equal(store.plugins.length, 0, 'the first tab response must not fill the new tab');
assert.equal(store.hasLoaded, false);

control.pending[1].resolve({ plugins: [{ name: 'builtin-one' }] });
await second;
assert.deepEqual(Array.from(store.plugins, plugin => plugin.name), ['builtin-one']);
assert.equal(store.loadedTab, 'builtin');
assert.equal(store.hasLoaded, true);
assert.equal(store.loading, false);
assert.equal(store.loadCount, 0);
"""
    )


@requires_node
def test_hub_tab_hides_the_list_and_returning_does_not_show_stale_plugins() -> None:
    run_store_check(
        """
import assert from 'node:assert/strict';
const { store, control } = await import(STORE_URL);

const initial = store.setTab('custom');
control.pending[0].resolve({ plugins: [{ name: 'custom-one' }] });
await initial;
store.selectedPlugin = store.plugins[0];

await store.setTab('pluginHub');
assert.equal(store.plugins.length, 0, 'the hub tab must not keep a plugin list');
assert.equal(store.hasLoaded, false);
assert.equal(store.selectedPlugin, null, 'the previous tab selection must not survive');

const back = store.setTab('custom');
assert.equal(store.plugins.length, 0, 'returning must not show the list from before the hub tab');
assert.equal(store.hasLoaded, false);
control.pending[1].resolve({ plugins: [{ name: 'custom-two' }] });
await back;
assert.deepEqual(Array.from(store.plugins, plugin => plugin.name), ['custom-two']);
"""
    )


@requires_node
def test_invalidated_pending_load_does_not_strand_the_selected_tab() -> None:
    run_store_check(
        """
import assert from 'node:assert/strict';
const { store, control } = await import(STORE_URL);

const pending = store.setTab('custom');
await store.setTab('pluginHub');
store.open('custom');
const remount = store.loadActiveTab();
assert.equal(control.pending.length, 2, 'the selected tab must get its own load');

control.pending[0].resolve({ plugins: [{ name: 'custom-one' }] });
await pending;
assert.equal(store.plugins.length, 0, 'the invalidated response must be dropped');
assert.equal(store.hasLoaded, false);

control.pending[1].resolve({ plugins: [{ name: 'custom-two' }] });
await remount;
assert.deepEqual(Array.from(store.plugins, plugin => plugin.name), ['custom-two']);
assert.equal(store.loadCount, 0);
assert.equal(store.loading, false);
"""
    )


@requires_node
def test_rejected_stale_request_leaves_the_current_list_untouched() -> None:
    run_store_check(
        """
import assert from 'node:assert/strict';
const { store, control } = await import(STORE_URL);

const slow = store.setTab('custom');
const fast = store.setTab('builtin');
control.pending[1].resolve({ plugins: [{ name: 'builtin-one' }] });
await fast;
control.pending[0].reject(new Error('backend down'));
await slow;

assert.equal(control.errors.length, 0, 'a superseded failure must not raise a notification');
assert.deepEqual(Array.from(store.plugins, plugin => plugin.name), ['builtin-one']);
assert.equal(store.hasLoaded, true);
assert.equal(store.loadCount, 0);
"""
    )


@requires_node
def test_search_filter_and_empty_state_follow_the_visible_list() -> None:
    run_store_check(
        """
import assert from 'node:assert/strict';
const { store, control } = await import(STORE_URL);
const emptyStateVisible = () => store.hasLoaded && !store.loading && store.visiblePlugins.length === 0;

const load = store.setTab('custom');
assert.equal(emptyStateVisible(), false, 'nothing is loaded yet, so the empty state must stay hidden');
control.pending[0].resolve({ plugins: [
  { name: 'alpha', display_name: 'Alpha', description: 'does things' },
  { name: 'beta', display_name: 'Beta', description: 'other things' },
] });
await load;

assert.equal(store.visiblePlugins.length, 2);
assert.equal(emptyStateVisible(), false, 'a non-empty list must not show the empty state');

store.searchQuery = '  ALPHA  ';
assert.deepEqual(Array.from(store.visiblePlugins, plugin => plugin.name), ['alpha'], 'the filter must trim and ignore case like the previous inline filter');
assert.equal(emptyStateVisible(), false, 'a matching result must not show the empty state');

store.searchQuery = 'nothing-matches';
assert.equal(store.visiblePlugins.length, 0);
assert.equal(emptyStateVisible(), true, 'a search with zero matches must show the empty state');
assert.equal(store.emptyStateTitle, 'No plugins match your search');

store.searchQuery = '';
assert.equal(store.visiblePlugins.length, 2, 'clearing the search must restore every plugin');
assert.equal(emptyStateVisible(), false);

store.plugins = [];
assert.equal(emptyStateVisible(), true, 'a tab that truly has no plugins must show the empty state');
assert.equal(store.emptyStateTitle, 'No plugins available');
"""
    )


@requires_node
def test_empty_state_never_replaces_the_placeholder_or_a_failed_load() -> None:
    run_store_check(
        """
import assert from 'node:assert/strict';
const { store, control } = await import(STORE_URL);
const emptyStateVisible = () => store.hasLoaded && !store.loading && store.visiblePlugins.length === 0;

const load = store.setTab('custom');
assert.equal(store.loading && !store.hasLoaded, true, 'the honest loading placeholder contract must hold');
assert.equal(emptyStateVisible(), false, 'the empty state must not show while loading');

control.pending[0].resolve({ plugins: [] });
await load;
assert.equal(store.hasLoaded, true);
assert.equal(emptyStateVisible(), true, 'a loaded empty tab shows the empty state');

const refresh = store.refresh();
assert.equal(store.loading, true);
assert.equal(emptyStateVisible(), false, 'the empty state must hide while a refresh reloads the tab');
control.pending[1].resolve({ plugins: [] });
await refresh;
assert.equal(emptyStateVisible(), true);

const failed = store.setTab('builtin');
control.pending[2].reject(new Error('backend down'));
await failed;
assert.equal(store.hasLoaded, false, 'a failed load must not latch hasLoaded');
assert.equal(emptyStateVisible(), false, 'a failed load must not render the empty state');
"""
    )
