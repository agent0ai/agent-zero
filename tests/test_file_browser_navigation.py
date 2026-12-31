from pathlib import Path
import re
import subprocess
import sys

import pytest


PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))


from helpers.file_browser import FileBrowser


def read(*parts: str) -> str:
    return PROJECT_ROOT.joinpath(*parts).read_text(encoding="utf-8")


def flat(text: str) -> str:
    """Collapse whitespace so CSS contract checks survive reformat-only edits."""
    return " ".join(text.split())


def run_store_check(checks: str) -> None:
    source = read("webui", "components", "modals", "file-browser", "file-browser-store.js")
    source = re.sub(r'^import\b[\s\S]*?;\n', '', source, flags=re.M)
    source = source.replace('export const store = createStore', 'const store = createStore').replace('export function createFileBrowserView', 'function createFileBrowserView')
    source = source.replace('await import("/components/canvas/right-canvas-store.js")', '({store: globalThis.canvas})')
    preamble = '''
import assert from 'node:assert/strict';
const window = globalThis;
const createStore = (_name, model) => model;
let chats = null;
const getStore = name => name === 'chats' ? chats : null;
const createFileTree = () => ({ shown: false, follow: async () => {} });
const localStorage = { getItem: () => null, setItem: () => {} };
let surface = null;
const document = Object.assign(new EventTarget(), { querySelector: () => surface, querySelectorAll: () => [], activeElement: null });
const requestAnimationFrame = callback => callback();
let jsonApi = async () => ({settings: {}});
const callJsonApi = (...args) => jsonApi(...args);
const formatDateTime = () => '';
const openSurface = async () => {};
const selectSurface = openSurface;
const setupFloatingSurfaceModalChrome = () => () => {};
const settle = () => new Promise(setImmediate);
const listing = (path, entries = []) => ({ok:true, json:async () => ({data:{current_path:path, entries}})});
let fetcher = async url => listing(new URL(url, 'http://local').searchParams.get('path'));
const fetchApi = (...args) => fetcher(...args);
let modalCalls = 0;
let activeModal = null;
const modals = new Map();
const modalGuards = new Map();
window.isModalOpen = path => modals.has(path);
window.openModal = (path, guard) => { modalCalls++; activeModal = path; modalGuards.set(path, guard); return new Promise(resolve => modals.set(path, resolve)); };
window.ensureModalOpen = async path => { if (!modals.has(path)) return window.openModal(path); activeModal = path; return null; };
window.closeModal = path => { modals.get(path)?.(); modals.delete(path); document.dispatchEvent(new CustomEvent('modal-closed', {detail:{modalPath:path}})); };
window.toastFrontendError = () => {};
let workspaceClosed;
globalThis.canvas = {
  isOpen:false, isDetached:false, activeSurfaceId:'',
  async openModalSurface(id, payload) {
    this.isOpen = false; this.isDetached = true;
    return this.open(id, payload);
  },
  async open(id, payload) {
    if (!this.isOpen && !this.isDetached) this.isDetached = true;
    this.activeSurfaceId = id;
    if (!workspaceClosed) workspaceClosed = window.openModal('canvas/canvas-modal.html');
    activeModal = 'canvas/canvas-modal.html';
    if (id === 'files' && payload) await store.openSurface(payload.path, payload.options);
    return true;
  },
  whenClosed: () => workspaceClosed,
  close() {
    if (store.isBulkBusy || store.isRenaming) return false;
    this.isOpen = this.isDetached = false;
    window.closeModal('canvas/canvas-modal.html');
    workspaceClosed = null;
    return true;
  },
};
'''
    subprocess.run(['node', '--input-type=module'], input=preamble + source + checks,
                   text=True, check=True, timeout=15)


def test_shared_picker_returns_to_editor_and_preserves_workspace_close_waiters():
    run_store_check('''
const modal = 'canvas/canvas-modal.html';
store.browser.currentPath = '/original';
let closed = false;
const request = store.open('/original').then(() => closed = true);
await settle();
const count = modalCalls;
await canvas.open('editor');
const picker = store.openTextPicker('/target');
await settle();
assert.equal(modals.has(modal), true);
assert.equal(modalCalls, count, 'picker reuses workspace');
assert.equal(canvas.activeSurfaceId, 'files');
assert.equal(store.pickerMode, 'text-open');
await store.cancelPicker();
await picker;
assert.equal(canvas.activeSurfaceId, 'editor');
assert.equal(store.browser.currentPath, '/original');
assert.equal(store.pickerMode, '');
assert.equal(closed, false, 'picker cancellation does not finish workspace waiters');
canvas.isOpen = true; canvas.isDetached = false;
const dockedPicker = store.openTextPicker('/target');
await settle();
assert.equal(canvas.isOpen, true, 'internal picker preserves sidebar mode');
store.isBulkBusy = true;
assert.equal(canvas.close(), false);
await store.cancelPicker();
assert.equal(store.pickerMode, 'text-open', 'pending writes block cancellation');
store.isBulkBusy = false;
await store.cancelPicker();
await dockedPicker;
assert.equal(closed, false, 'attaching does not finish workspace waiters');
await canvas.close();
await request;
assert.equal(closed, true);
assert.equal(store.browser.currentPath, '/original', 'closing retains files');

store.history = ['/'];
await store.openNewFile();
assert.equal(modalCalls, count, 'inline creation uses existing footer');
assert.equal(store.pickerMode, 'save-as');
assert.deepEqual(store.history, ['/']);
await store.cancelPicker();
assert.equal(store.pickerMode, '');
assert.equal(store.browser.currentPath, '/original');
''')


def test_explicit_navigation_replaces_picker_without_restoring_old_path():
    run_store_check('''
store.browser.currentPath = '/original';
const first = store.openTextPicker('/pick');
await settle();
const second = store.openTextPicker('/new');
await settle();
await first;
assert.equal(store.browser.currentPath, '/new');
assert.equal(store.pickerMode, 'text-open');
assert.equal(store.isPickerModal, true);
await store.openSurface('/external');
await second;
assert.equal(store.browser.currentPath, '/external');
assert.equal(store.pickerMode, '');
assert.equal(store.isPickerModal, false);
await canvas.close();
''')


def test_save_as_uses_its_own_guarded_modal_without_changing_workspace():
    run_store_check('''
await canvas.open('editor');
store.browser.currentPath = '/original';
const request = store.openSaveAsPicker('/target', {filename:'draft.txt'});
await settle();
const picker = createFileBrowserView('fileBrowserSaveAs');
const path = 'modals/file-browser/save-as-modal.html';
assert.equal(modals.has(path), true);
assert.equal(canvas.activeSurfaceId, 'editor');
assert.equal(store.browser.currentPath, '/original');
assert.equal(store.pickerMode, '');
assert.equal(picker.pickerFilename, 'draft.txt');
assert.equal(picker.browser.currentPath, '/target');
picker.isBulkBusy = true;
assert.equal(modalGuards.get(path)(), false);
await picker.cancelPicker();
assert.equal(modals.has(path), true);
picker.isBulkBusy = false;
await picker.cancelPicker();
await request;
assert.equal(modals.has(path), false);
assert.equal(canvas.activeSurfaceId, 'editor');
assert.equal(store.browser.currentPath, '/original');
await canvas.close();
''')


def test_surface_reopening_preserves_pending_writes():
    run_store_check('''
store.browser.currentPath = '/files';
let finishRename;
let renamed;
const target = {name:'note.md', path:'/files/note.md'};
store.beginRename(target, {
  performRename: () => new Promise(resolve => finishRename = resolve),
  onRenamed: result => { renamed = result; },
});
store.renameName = 'renamed.md';
const pendingRename = store.confirmRename();
assert.equal(await store.openSurface('/other'), false);
assert.equal(store.isRenaming, true);
assert.equal(store.renameTarget, target);
assert.equal(store.browser.currentPath, '/files');
assert.equal(store.beginNewFolder(), false, 'another write cannot start');
finishRename({refreshFiles:false});
await pendingRename;
assert.equal(renamed.path, '/files/renamed.md', 'completion callback survives reactivation');
assert.equal(store.isRenaming, false);

let finishSave;
store.configurePicker({
  pickerMode:'save-as', filename:'draft.md',
  onConfirm: () => new Promise(resolve => finishSave = resolve),
});
const pendingSave = store.confirmPicker();
assert.equal(await store.openSurface('/other'), false);
assert.equal(store.isBulkBusy, true);
assert.equal(store.pickerMode, 'save-as');
assert.equal(store.pickerFilename, 'draft.md');
assert.equal(store.browser.currentPath, '/files');
finishSave(false);
await pendingSave;
assert.equal(store.isBulkBusy, false);
assert.equal(await store.openSurface('/other'), true, 'normal opening resumes after the write');
assert.equal(store.browser.currentPath, '/other');
''')


def test_rename_forms_preserve_picker_and_target_directory():
    run_store_check('''
store.browser.currentPath = '/files';
store.browser.entries = [{name:'taken.md', path:'/files/taken.md'}];
store.beginRename({name:'note.md', path:'/files/note.md'});
assert.equal(store.renameInline, true);
assert.equal(modalCalls, 0);
store.renameName = 'taken.md';
await store.confirmRename();
assert.match(store.renameError, /already exists/);
store.closeRenameModal();
store.configurePicker({pickerMode:'save-as', filename:'draft.md', onConfirm:() => assert.fail('folder form must win')});
store.beginNewFolder();
await store.confirmPicker();
assert.equal(store.pickerFilename, 'draft.md');
let body;
fetcher = async (url, options) => {
  if (options) { body = JSON.parse(options.body); return listing('/files'); }
  return listing('/files');
};
store.renameName = 'new-folder';
await store.confirmRename();
assert.equal(body.parentPath, '/files');
assert.equal(store.renameInline, false);
assert.equal(store.pickerFilename, 'draft.md', 'return to Save As draft after creating folder');
store.resetPickerState();
let finishRename;
store.openRenameModal({name:'note.md',path:'/external/note.md'}, {currentPath:'/external', performRename: () => new Promise(resolve => finishRename = resolve)});
assert.equal(modalCalls, 1);
assert.equal(store.renameInline, false);
assert.equal(store.browser.currentPath, '/files', 'external rename must not retarget Files');
assert.deepEqual(store.renameEntries, [], 'unrelated listing cannot reject external name');
store.renameName = 'renamed.md';
const pendingRename = store.confirmRename();
assert.equal(modalGuards.get('modals/file-browser/rename-modal.html')(), false, 'pending rename blocks X/Escape');
store.closeRenameModal();
assert.equal(store.isRenaming, true, 'cancel cannot clear a pending operation');
finishRename({refreshFiles:false});
await pendingRename;
assert.equal(modalGuards.get('modals/file-browser/rename-modal.html')(), true);
store.resetRenameState();
store.openNewFolderModal();
assert.equal(modalCalls, 2);
assert.equal(store.renameMode, 'create-folder');
store.closeRenameModal();
''')
    html = read("webui", "components", "modals", "file-browser", "file-browser.html")
    assert 'x-if="fb.isSaveAsPicker() && !fb.renameInline"' in html
    assert 'container: file-browser-footer / inline-size;' in html
    assert '@container file-browser-footer (max-width: 620px)' in html


def test_autocomplete_root_paths_and_cancellation():
    run_store_check('''
let requested;
fetcher = async url => { requested = new URL(url, 'http://local').searchParams.get('path'); return listing(requested, [{name:'child', path:requested+'/child', is_dir:true}]); };
for (const [input, parent] of [['/','/'], ['a0/','/a0'], ['/a0/us','/a0'], ['/@connections/','/@connections']]) {
  store.pathInput = input;
  await store.updatePathSuggestions();
  assert.equal(requested, parent);
}
const originalTimer = globalThis.setTimeout;
globalThis.setTimeout = () => 123;
for (const cancel of [() => store.resetPathInput(), () => store.queuePathSuggestions(), () => store.hidePathSuggestions(), () => store.destroy()]) {
  let finish;
  fetcher = () => new Promise(resolve => finish = resolve);
  store.pathInput = '/a0/';
  const pending = store.updatePathSuggestions();
  cancel();
  finish(listing('/a0', [{name:'stale', path:'/a0/stale', is_dir:true}]));
  await pending;
  assert.deepEqual(store.pathSuggestions, [], 'cancelled request cannot resurrect results');
}
globalThis.setTimeout = originalTimer;
fetcher = async () => ({ok:false, json:async () => ({error:'denied'})});
store.pathInput = '/';
await store.updatePathSuggestions();
assert.deepEqual(store.pathSuggestions, []);
store.browser.currentPath = '/@connections/ssh/0123456789abcdef0123456789abcdef/docs';
assert.deepEqual(store.pathCrumbs().map(c => c.path), ['/', '/@connections', '/@connections/ssh/0123456789abcdef0123456789abcdef', '/@connections/ssh/0123456789abcdef0123456789abcdef/docs']);
store.pathSuggestions = [{name:'one',path:'a/one'}, {name:'two',path:'a/two'}];
store.pathSuggestionIndex = 0;
store.movePathSuggestion(-1);
assert.equal(store.activePathSuggestion.name, 'two');
fetcher = async url => listing(new URL(url, 'http://local').searchParams.get('path'));
assert.equal(store.selectPathSuggestion(), true);
assert.equal(store.pathInput, '/a/two/', 'Tab accepts active relative suggestion as an absolute child directory');
await settle();
store.pathInput = '/typed';
store.pathSuggestions = [{name:'other',path:'/other'}];
await store.submitPath();
assert.equal(store.browser.currentPath, '/typed', 'Enter submits typed input instead of selected suggestion');
store.browser.currentPath = '$WORK_DIR';
assert.deepEqual(store.pathCrumbs(), [{name:'/',path:'/'}], 'startup sentinel is not a directory crumb');
''')


def test_autocomplete_respects_connection_roots():
    run_store_check('''
let requested;
fetcher = async url => {
  requested = new URL(url, 'http://local').searchParams.get('path');
  return listing(requested, [{name:'child', path:requested+'/child', is_dir:true}]);
};
const id = '0123456789abcdef0123456789abcdef';
for (const root of [`/@connections/host/${id}`, `/@connections/ssh/${id}`, `/@ssh/${id}`]) {
  for (const input of [root, root+'/', root+'/ch']) {
    store.pathInput = input;
    await store.updatePathSuggestions();
    assert.equal(requested, root, 'suggestions stay inside the connection');
    assert.deepEqual(store.pathSuggestions, [{name:'child', path:root+'/child'}]);
  }
  store.pathInput = root+'/child/';
  await store.updatePathSuggestions();
  assert.equal(requested, root+'/child', 'nested folders remain browsable');
}
for (const input of ['/@connections/ssh', '/@connections/ssh/', '/@connections/ssh/0123', '/@connections/ssh/0123/', '/@ssh/0123/']) {
  requested = null;
  store.pathSuggestions = [{name:'stale',path:'/stale'}];
  store.pathInput = input;
  await store.updatePathSuggestions();
  assert.equal(requested, null, 'do not query namespaces or incomplete connection IDs');
  assert.deepEqual(store.pathSuggestions, []);
}
''')


def test_directory_requests_and_history_only_commit_success():
    run_store_check('''
store.browser.currentPath = '/a';
store.forwardHistory = ['/forward'];
fetcher = async () => ({ok:false,json:async () => ({error:'denied'})});
await store.navigateToFolder('/denied');
assert.equal(store.browser.currentPath, '/a');
assert.deepEqual(store.history, []);
assert.deepEqual(store.forwardHistory, ['/forward']);
let finish;
fetcher = () => new Promise(resolve => finish = resolve);
const pending = store.fetchFiles('/old');
fetcher = async () => listing('/new');
await store.fetchFiles('/new');
finish(listing('/old'));
await pending;
assert.equal(store.browser.currentPath, '/new', 'latest request wins');
fetcher = () => new Promise(resolve => finish = resolve);
const closing = store.fetchFiles('/late');
store.destroy();
finish(listing('/late'));
await closing;
assert.equal(store.browser.currentPath, '', 'late response cannot resurrect a closed browser');
const docking = store.fetchFiles('/docked');
store.beginSurfaceHandoff();
store.onUnmount();
finish(listing('/docked'));
await docking;
assert.equal(store.browser.currentPath, '/docked', 'docking does not cancel the shared directory load');
''')


def test_home_folder_opens_the_active_chat_project_folder():
    toolbar = read("webui", "components", "modals", "file-browser", "file-commandbar.html")
    assert '@click="fb.navigateHome()"' in toolbar

    run_store_check('''
const requested = [];
fetcher = async url => {
  const path = new URL(url, 'http://local').searchParams.get('path');
  requested.push(path);
  return listing(path);
};
jsonApi = async (endpoint, payload) => {
  requested.push(`${endpoint}:${payload.ctxid}`);
  return {ok: true, path: '/a0/usr/projects/demo'};
};
chats = {selected: 'chat-a'};
assert.equal(await store.navigateHome(), true);
assert.deepEqual(requested, ['/chat_files_path_get:chat-a', '/a0/usr/projects/demo']);
assert.equal(store.browser.currentPath, '/a0/usr/projects/demo');

chats = null;
await store.navigateHome();
assert.equal(requested.at(-1), '$WORK_DIR', 'no chat keeps the default Files root');

chats = {selected: 'chat-b'};
jsonApi = async () => { throw new Error('offline'); };
await store.navigateHome();
assert.equal(requested.at(-1), '$WORK_DIR', 'a failed lookup keeps the default Files root');
''')


def test_file_browser_remember_last_directory_defaults_enabled() -> None:
    settings_source = read("helpers", "settings.py")

    assert "file_browser_remember_last_directory: bool" in settings_source
    assert "file_browser_remember_last_directory=get_default_value(" in settings_source
    assert '"file_browser_remember_last_directory",\n            True,' in settings_source


def test_file_browser_editable_path_bar_and_remembered_directory_contract() -> None:
    html = read("webui", "components", "modals", "file-browser", "file-browser.html")
    store = read("webui", "components", "modals", "file-browser", "file-browser-store.js")
    workdir_settings = read("webui", "components", "settings", "file-browser", "file-browser-settings.html")

    assert 'class="path-navigator surface-toolbar"' in html
    assert 'x-model="fb.pathInput"' in html
    assert '@submit.prevent="fb.submitPath()"' in html
    assert 'fb.pathError' in html

    assert "FILE_BROWSER_LAST_DIRECTORY_STORAGE_KEY" in store
    assert 'callJsonApi("settings_get", null)' in store
    assert "file_browser_remember_last_directory" in store
    assert "getRememberedDirectory()" in store
    assert "rememberCurrentDirectory(this.browser.currentPath)" in store
    assert "clearRememberedDirectory()" in store
    assert "scheduleMountedDefaultLoad()" in store
    assert 'this.browser.currentPath = "";' in store
    assert 'this.browser.parentPath = "";' in store
    assert 'const requestedPath = this.normalizeOpeningPath(path) || "$WORK_DIR";' in store
    assert "`/get_work_dir_files?path=${encodeURIComponent(requestedPath)}`" in store
    assert 'result.current_path || (requestedPath === "$WORK_DIR" ? "/a0" : requestedPath)' in store

    explicit_path_index = store.index("const explicitPath = this.normalizeOpeningPath")
    remembered_path_index = store.index("const rememberedPath = !explicitPath")
    assert explicit_path_index < remembered_path_index

    assert "Remember last file browser location" in workdir_settings
    assert "$store.settings.settings.file_browser_remember_last_directory" in workdir_settings


def test_file_browser_path_controls_preserve_accessibility_and_cleanup():
    html = read("webui", "components", "modals", "file-browser", "file-browser.html")
    assert 'aria-label="Edit directory path"' in html
    assert 'class="path-edit-toggle"' in html
    assert '@keydown.escape.stop.prevent=' in html
    assert 'x-destroy="$el._pinResizeObserver?.disconnect()"' in html
    assert 'x-destroy="$el._crumbFitObserver.disconnect()"' in html
    assert ':inert="fb.isLoading || fb.isRenaming || fb.isBulkBusy"' in html


def test_file_browser_compact_controls_and_narrow_layout_contract() -> None:
    html = read("webui", "components", "modals", "file-browser", "file-browser.html")
    toolbar = read("webui", "components", "modals", "file-browser", "file-commandbar.html")

    assert 'path="modals/file-browser/file-commandbar.html"' in html
    assert 'role="toolbar" aria-label="File actions" x-overflow' in toolbar
    for action in ("Parent folder", "Home folder", "Refresh files", "New file", "New folder", "Upload files", "Toggle file tree"):
        assert f'title="{action}"' in toolbar
        assert f'aria-label="{action}"' in toolbar
    assert '@click="fb.navigateUp()"' in toolbar
    assert 'title="Download selected" aria-label="Download selected"' in toolbar
    assert 'aria-label="Filter by name"' in html
    tree = read("webui", "components", "modals", "file-browser", "file-tree.html")
    assert 'container: file-browser / inline-size;' not in html
    assert 'container: file-browser-workspace / inline-size;' in html
    assert '@media (max-width: 620px)' in html
    assert '@media (max-width: 400px)' in html
    assert '@container file-browser (max-width: 620px)' not in html
    assert '@container file-browser-workspace (max-width: 640px)' in tree
    assert 'container: file-browser-footer / inline-size;' in html
    assert '@container file-browser-footer (max-width: 620px)' in html
    assert '.file-cell-date, .file-date { display: none;' in flat(html)
    assert 'min-height: 44px;' in html



def test_file_browser_editor_picker_modes_have_primary_footer_actions() -> None:
    html = read("webui", "components", "modals", "file-browser", "file-browser.html")
    store = read("webui", "components", "modals", "file-browser", "file-browser-store.js")
    dox = read("webui", "components", "modals", "file-browser", "AGENTS.md")

    assert "PICKER_MODE_TEXT_OPEN" in store
    assert "PICKER_MODE_SAVE_AS" in store
    assert "openTextPicker" in store
    assert "openSaveAsPicker" in store
    assert "isEditableFile(file = {})" in store
    assert "pickerSelectedFiles()" in store
    assert "validatePickerFilename" in store
    assert "handleFileNameClick(file = {})" in store
    assert "fileSurfaceTarget(file) === \"editor\"" in store
    assert "isEditorSurface(file = {})" in store
    assert "canOpenInActionMenu(file = {})" in store

    assert "file-browser-picker-actions" in html
    assert "file-editor-open-action" not in html
    assert "picker-filename-input" in html
    assert "Open Selected" in store
    assert "Save Here" in store
    assert "fb.confirmPicker()" in html
    assert "picker-selection-label" not in html
    assert "fb.isPickerMode()" in html
    assert "fb.isSelectableEntry(file)" in html
    assert "picker-confirm-button" in html

    assert "picker modes for Editor Open and Save As" in dox
    assert "text or code files" in dox
    assert "Keep Edit inside the overflow menu" in dox

    dropdown_menu_index = html.index('class="dropdown-menu file-actions-menu"')
    menu = html[dropdown_menu_index:html.index('id="file-browser-actions-menu"')]
    assert "fb.bulkDownloadFiles()" in menu and "fb.trashSelected()" in menu
    assert '<x-extension id="file-browser-actions-menu"></x-extension>' in html[dropdown_menu_index:]
    assert 'file-browser-actions-menu/*.html' in dox
    edit_button = html[dropdown_menu_index:html.index('<span>Edit</span>')]
    assert 'class="dropdown-item"' in edit_button
    assert 'x-show="fb.selectedCount === 1 &amp;&amp; fb.isEditableFile(file)"' in edit_button
    assert '@click="fb.openFileEditor(file)"' in edit_button
    assert 'always_enabled: true' in read("plugins", "_editor", "plugin.yaml")
    assert 'x-show="fb.selectedCount === 1 &amp;&amp; fb.canOpenInActionMenu(file)"' in html


def test_file_browser_extract_and_editor_download_actions() -> None:
    browser_html = read("webui", "components", "modals", "file-browser", "file-browser.html")
    browser_store = read("webui", "components", "modals", "file-browser", "file-browser-store.js")
    toolbar = read("webui", "components", "modals", "file-browser", "file-commandbar.html")
    editor_store = read("plugins", "_editor", "webui", "editor-store.js")

    assert 'x-show="fb.selectedCount === 1 &amp;&amp; !file.is_dir &amp;&amp; !fb.isRemote(file.path) &amp;&amp; fb.isArchive(file.name)"' in browser_html
    assert 'fb.extractArchive(file)' in browser_html
    assert "ARCHIVE_SUFFIXES" in browser_store
    assert 'fetchApi("/extract_work_dir_archive"' in browser_store
    assert "async extractArchive(file = {})" in browser_store
    assert "<span>Extract</span>" in browser_html
    assert "downloadActiveFile()" in editor_store
    assert "fb.bulkDownloadFiles()" in toolbar
    assert "editor" not in toolbar


def test_file_browser_dropdown_escapes_scroll_container_and_header_is_opaque() -> None:
    html = read("webui", "components", "modals", "file-browser", "file-browser.html")
    store = read("webui", "components", "modals", "file-browser", "file-browser-store.js")

    assert '@scroll="fb.lastTap = null; fb.closeDropdown(); closeMenu()"' in html
    assert 'await this.openSurface(retainedPath);' in store
    assert 'overflow: auto;' in html
    assert 'x-teleport="body"' in html
    assert 'class="dropdown-menu file-actions-menu"' in html
    assert ':style="fb.dropdownStyle"' in html
    assert '@click.stop="fb.toggleDropdown(file.path, $event.currentTarget)"' in html
    assert "getDropdownStyle(triggerElement," in store
    assert 'position: "fixed"' in store
    assert 'zIndex: "6000"' in store

    assert "var(--secondary-bg)" not in html
    assert "var(--border-color)" not in html
    assert "var(--text-secondary)" not in html
    assert "background: color-mix(in srgb, var(--color-panel) 88%, var(--color-background) 12%);" in html


def test_file_browser_empty_api_path_uses_default_workdir_contract() -> None:
    api_source = read("api", "get_work_dir_files.py")
    api_dox = read("api", "get_work_dir_files.py.dox.md")

    assert 'current_path = request.args.get("path", "") or "$WORK_DIR"' in api_source
    assert 'workdir = settings.get_settings()["workdir_path"]' in api_source
    assert "Empty `path` requests and explicit `$WORK_DIR` requests resolve" in api_dox


def test_file_browser_is_registered_as_right_canvas_surface() -> None:
    html = read("webui", "components", "modals", "file-browser", "file-browser.html")
    store = read("webui", "components", "modals", "file-browser", "file-browser-store.js")
    surfaces = read("webui", "js", "surfaces.js")
    register = read("extensions", "webui", "right_canvas_register_surfaces", "register-files.js")
    panel = read("extensions", "webui", "right-canvas-panels", "files-panel.html")
    input_store = read("webui", "components", "chat", "input", "input-store.js")
    welcome_store = read("webui", "components", "welcome", "welcome-store.js")

    assert 'id: "files"' in surfaces
    assert 'title: "Files"' in surfaces
    assert 'modalPath: "modals/file-browser/file-browser.html"' in surfaces
    assert 'await store.openSurface(payload.path || payload.filePath || payload.directory || "", payload.options)' in surfaces
    assert 'data-surface-id="files"' in html
    assert 'data-surface-modal-path="modals/file-browser/file-browser.html"' in html
    assert 'class="surface-modal file-browser-modal modal-no-backdrop"' in html
    assert 'class="file-browser-modal-body"' in html
    assert 'next?.onMount(this.$el, xAttrs(this.$el) || {});' in html
    assert 'x-destroy="mounted?.onUnmount($el)"' in html
    assert ".modal-inner.file-browser-modal" in html
    assert "resize: both" in html
    assert "openSurface(path" in store
    assert "setupFloatingSurfaceModalChrome" in store
    assert 'focusButtonClass: "file-browser-modal-focus-button"' in store
    assert "beginSurfaceHandoff()" in store
    assert 'const targetPath = explicitPath || rememberedPath || (await this.chatHomePath());' in store
    assert "finishSurfaceHandoff()" in store
    assert 'id: "files"' in register
    assert "fileBrowserStore.openSurface" in register
    assert 'data-surface-id="files"' in panel
    assert 'path="modals/file-browser/file-browser.html" mode="canvas"' in panel
    assert 'selectSurface("files"' in input_store
    assert "fileBrowserStore.chatHomePath()" in input_store
    header_icons = read("webui", "components", "sidebar", "top-section", "header-icons.html")
    assert 'id="sidebar-files-dropdown"' in header_icons
    assert '$store.chatInput.browseFiles()' in header_icons
    assert 'import { store as fileBrowserStore } from "/components/modals/file-browser/file-browser-store.js";' in welcome_store
    assert "fileBrowserStore.open()" in welcome_store
    assert "chatInputStore.browseFiles" not in welcome_store


def test_file_browser_reports_missing_directory(tmp_path: Path) -> None:
    missing_directory = tmp_path / "missing"

    result = FileBrowser().get_files(str(missing_directory))

    assert result["entries"] == []
    assert result["current_path"] == str(missing_directory)
    assert result["error"] == "Directory not found"


def test_file_browser_moves_selected_items_without_overwriting_or_self_nesting(tmp_path: Path) -> None:
    browser = FileBrowser()
    browser.base_dir = tmp_path
    source_file = tmp_path / "note.md"
    source_folder = tmp_path / "skills"
    destination = tmp_path / "archive"
    source_file.write_text("hello", encoding="utf-8")
    source_folder.mkdir()
    destination.mkdir()

    moved = browser.move_items(["note.md", "skills"], "archive")

    assert moved == [str(destination / "note.md"), str(destination / "skills")]
    assert (destination / "note.md").read_text(encoding="utf-8") == "hello"
    assert (destination / "skills").is_dir()

    collision = tmp_path / "collision.md"
    collision.write_text("source", encoding="utf-8")
    (destination / "collision.md").write_text("keep", encoding="utf-8")
    with pytest.raises(FileExistsError, match="already exists"):
        browser.move_items(["collision.md"], "archive")
    assert collision.read_text(encoding="utf-8") == "source"
    assert (destination / "collision.md").read_text(encoding="utf-8") == "keep"

    nested = destination / "skills" / "nested"
    nested.mkdir()
    with pytest.raises(ValueError, match="cannot be moved into itself"):
        browser.move_items(["archive/skills"], "archive/skills/nested")


def test_file_browser_drag_and_drop_contract() -> None:
    html = read("webui", "components", "modals", "file-browser", "file-browser.html")
    toolbar = read("webui", "components", "modals", "file-browser", "file-commandbar.html")
    store = read("webui", "components", "modals", "file-browser", "file-browser-store.js")
    attachments = read("webui", "components", "chat", "attachments", "attachmentsStore.js")
    api = read("api", "rename_work_dir_file.py")

    assert ':data-file-drop="file.is_dir ? file.path : null"' in html
    assert ':data-file-drop="fb.browser.parentPath"' in toolbar
    assert 'fb.mountGestures($el' in html
    assert '"/rename_work_dir_file"' in store
    assert 'if action in {"move", "copy"}:' in api
    assert 'isExternalFileDrag(event)' in attachments
    assert 'includes("Files")' in attachments


def test_file_browser_preferences_validate_and_restore_defaults():
    source = read("webui", "components", "modals", "file-browser", "file-browser-store.js")
    source = re.sub(r'^import\b[\s\S]*?;\n', '', source, flags=re.M)
    source = source.replace('export const store = createStore', 'const store = createStore').replace('export function createFileBrowserView', 'function createFileBrowserView')
    script = '''
import assert from 'node:assert/strict';
const window = globalThis;
const createStore = (_name, model) => model;
const getStore = () => null;
const createFileTree = () => ({ shown: false, follow: async () => {} });
const notices = [];
const toastFrontendNotice = (type, message) => notices.push({type, message});
let saved = '{}';
const localStorage = { getItem: () => saved, setItem: (_key, value) => saved = value };
''' + source + '''
store.loadPreferences();
assert.deepEqual(store.preferences, {sortBy:'name', sortDirection:'asc', view:'list', treeShown:false, treeRoot:'/a0', pathBar:'buttons', independent:true});
store.preferences = {sortBy:'date', sortDirection:'desc', view:'icons', treeShown:true, treeRoot:'/a0/usr', pathBar:'raw'};
await store.savePreferences();
store.browser.sortBy = 'name';
store.loadPreferences();
assert.equal(store.browser.sortBy, 'date');
assert.equal(store.browser.sortDirection, 'desc');
assert.equal(store.fileTree.shown, true);
assert.equal(store.preferences.view, 'icons');
assert.equal(store.preferences.pathBar, 'raw');
assert.equal(store.preferences.treeRoot, '/a0/usr');
await store.saveTreeRoot(' /a0//usr/ ');
assert.equal(JSON.parse(saved).treeRoot, '/a0/usr');
await store.saveTreeRoot('/');
assert.equal(JSON.parse(saved).treeRoot, '/', 'filesystem root remains an explicit choice');
for (const path of ['', 'usr', '/a0/../usr', '/a0/./usr', null, 42]) {
  await store.saveTreeRoot(path);
  assert.equal(JSON.parse(saved).treeRoot, '/', 'invalid input does not replace the saved root');
  assert.equal(notices.pop()?.type, 'error');
  saved = JSON.stringify({treeRoot:path});
  store.loadPreferences();
  assert.equal(store.preferences.treeRoot, '/a0', 'invalid stored root falls back safely');
  await store.saveTreeRoot('/');
}

saved = '{"sortBy":"invalid","view":"invalid","treeShown":"true"}';
store.loadPreferences();
assert.deepEqual(store.preferences, {sortBy:'name', sortDirection:'asc', view:'list', treeShown:false, treeRoot:'/a0', pathBar:'buttons', independent:true});
const sorted = store.sortFiles([{name:'b',is_dir:false},{name:'a',is_dir:false},{name:'z',is_dir:true}]);
assert.deepEqual(sorted.map(x=>x.name), ['z','a','b']);
'''
    subprocess.run(['node', '--input-type=module'], input=script, text=True, check=True)


def test_file_browser_history_back_forward_stack_behavior():
    source = read("webui", "components", "modals", "file-browser", "file-browser-store.js")
    source = re.sub(r'^import\b[\s\S]*?;\n', '', source, flags=re.M)
    source = source.replace('export const store = createStore', 'const store = createStore').replace('export function createFileBrowserView', 'function createFileBrowserView')
    script = '''
import assert from 'node:assert/strict';
const window = globalThis;
const createStore = (_name, model) => model;
const getStore = () => null;
const createFileTree = () => ({ shown: false, follow: async () => {} });
let saved = '{}';
const localStorage = { getItem: () => saved, setItem: (_key, value) => saved = value };
window.toastFrontendError = () => {};
const dirs = {
  '/a': { current_path: '/a', parent_path: '', entries: [{name:'b', path:'/a/b', is_dir:true}] },
  '/a/b': { current_path: '/a/b', parent_path: '/a', entries: [{name:'c', path:'/a/b/c', is_dir:true}] },
  '/a/b/c': { current_path: '/a/b/c', parent_path: '/a/b', entries: [] },
};
const failPaths = new Set();
const fetchApi = async (url) => {
  const path = decodeURIComponent(url.split('path=')[1]);
  return { ok: !failPaths.has(path), json: async () => ({ data: dirs[path] }) };
};
''' + source + '''
await store.fetchFiles('/a');
await store.navigateToFolder('/a/b');
await store.navigateToFolder('/a/b/c');
assert.equal(store.browser.currentPath, '/a/b/c');
assert.deepEqual(store.history, ['/a', '/a/b']);
assert.deepEqual(store.forwardHistory, []);

await store.navigateBack();
assert.equal(store.browser.currentPath, '/a/b');
assert.deepEqual(store.history, ['/a']);
assert.deepEqual(store.forwardHistory, ['/a/b/c']);

await store.navigateBack();
assert.equal(store.browser.currentPath, '/a');
assert.deepEqual(store.history, []);
assert.deepEqual(store.forwardHistory, ['/a/b/c', '/a/b']);

await store.navigateForward();
assert.equal(store.browser.currentPath, '/a/b');
assert.deepEqual(store.history, ['/a']);
assert.deepEqual(store.forwardHistory, ['/a/b/c']);

await store.navigateToFolder('/a/b/c');
assert.equal(store.browser.currentPath, '/a/b/c');
assert.deepEqual(store.history, ['/a', '/a/b']);
assert.deepEqual(store.forwardHistory, []);

await store.navigateBack();
assert.equal(store.browser.currentPath, '/a/b');
failPaths.add('/a');
await store.navigateBack();
assert.equal(store.browser.currentPath, '/a/b');
assert.deepEqual(store.history, ['/a']);
assert.deepEqual(store.forwardHistory, ['/a/b/c']);
failPaths.delete('/a');

assert.equal(store.history.length === 0, false);
store.history = [];
store.forwardHistory = [];
assert.equal(store.history.length, 0);
'''
    subprocess.run(['node', '--input-type=module'], input=script, text=True, check=True)


def test_copy_and_device_upload_preserve_directories_links_and_collisions(tmp_path: Path):
    from io import BytesIO
    from types import SimpleNamespace
    browser = FileBrowser()
    browser.base_dir = tmp_path
    source = tmp_path / "folder"
    source.mkdir()
    (source / "note.txt").write_text("original")
    (source / "link").symlink_to("note.txt")
    (tmp_path / "dest").mkdir()
    browser.transfer_items(["folder"], "dest", copy=True)
    assert (tmp_path / "dest/folder/link").is_symlink()
    browser.transfer_items(["folder/note.txt"], "folder", copy=True)
    assert (source / "note (copy).txt").read_text() == "original"
    with pytest.raises(FileExistsError):
        browser.transfer_items(["folder"], "dest", copy=True)
    with pytest.raises(ValueError, match="itself"):
        browser.transfer_items(["folder"], "folder", copy=True)

    def payload(content):
        return SimpleNamespace(stream=BytesIO(content))
    saved = browser.upload_tree([payload(b"new")], "dest", ["folder/note.txt"], ["folder/empty"])
    assert saved == (["folder (1)"], [])
    assert (tmp_path / "dest/folder (1)/empty").is_dir()
    assert (tmp_path / "dest/folder (1)/note.txt").read_bytes() == b"new"
    assert (tmp_path / "dest/folder/note.txt").read_text() == "original"
    with pytest.raises(ValueError):
        browser.upload_tree([payload(b"x")], "dest", ["../outside"], [])
    assert not (tmp_path / "outside").exists()
