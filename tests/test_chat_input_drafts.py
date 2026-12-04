import base64
from pathlib import Path
import re
import shutil
import subprocess

import pytest

from test_chat_loading_refresh import run_module


PROJECT_ROOT = Path(__file__).resolve().parents[1]
INPUT_STORE = PROJECT_ROOT / "webui/components/chat/input/input-store.js"
ATTACHMENTS_STORE = PROJECT_ROOT / "webui/components/chat/attachments/attachmentsStore.js"
INDEX_JS = PROJECT_ROOT / "webui/index.js"


@pytest.mark.skipif(not shutil.which("node"), reason="Node.js is required")
def test_welcome_placeholder_tracks_missing_credentials_without_affecting_chats() -> None:
    run_module("webui/components/chat/input/input-store.js", """
const createStore = (_name, model) => model;
let welcome;
const getStore = name => name === 'welcomeStore' ? welcome : undefined;
const shortcuts = {}, fileBrowserStore = {}, messageQueueStore = {hasQueue: false};
const attachmentsStore = {attachments: [], setDraftContext() {}, carryDraftAttachments() {}, stopCarryingDraftAttachments() {}};
const chatsStore = {selected: '', selectedContext: null};
""", """
assert.equal(store.inputPlaceholder, 'Ask anything to start a new chat');
welcome = {banners: [{id: 'system-resources'}]};
assert.equal(store.inputPlaceholder, 'Ask anything to start a new chat');
welcome.banners.push({id: 'missing-api-key', dismissible: false});
assert.equal(store.inputPlaceholder, 'Ask anything to set up your models, or click Settings');
chatsStore.selected = 'chat-a';
assert.equal(store.inputPlaceholder, 'Type your message here...');
messageQueueStore.hasQueue = true;
assert.equal(store.inputPlaceholder, 'Press Enter to send queued messages');
chatsStore.selected = '';
welcome.banners = [];
assert.equal(store.inputPlaceholder, 'Ask anything to start a new chat');
""")


@pytest.mark.skipif(not shutil.which("node"), reason="Node.js is required")
def test_chat_input_keeps_separate_session_drafts() -> None:
    index_source = INDEX_JS.read_text(encoding="utf-8")
    set_context = index_source[index_source.index("export const setContext"):]
    assert set_context.index("inputStore.setDraftContext(id);") < set_context.index("context = id;")

    source = INPUT_STORE.read_text(encoding="utf-8")
    source = re.sub(r"^import .*?;\n", "", source, flags=re.MULTILINE)
    source = source[: source.index('const store = createStore("chatInput", model);')]
    module_source = r"""
const shortcuts = {
  getCurrentContextId: () => globalThis.__context,
  callJsonApi: async () => ({}),
  frontendNotification: () => {},
  NotificationType: {},
  NotificationPriority: {},
};
const fileBrowserStore = {};
const messageQueueStore = { hasQueue: false };
const attachmentsStore = {
  attachments: [],
  setDraftContext() {},
  carryDraftAttachments() {},
  adoptCarriedAttachments() {},
  stopCarryingDraftAttachments() {},
  clearAttachments() { this.attachments = []; },
};
const chatsStore = { selected: "", selectedContext: null };
""" + source + "\nexport { model, chatsStore };\n"
    module_url = "data:text/javascript;base64," + base64.b64encode(
        module_source.encode("utf-8")
    ).decode("ascii")

    script = f"""
const makeStorage = () => ({{
  values: new Map(),
  getItem(key) {{ return this.values.get(key) ?? null; }},
  setItem(key, value) {{ this.values.set(key, String(value)); }},
  removeItem(key) {{ this.values.delete(key); }},
}});
globalThis.sessionStorage = makeStorage();
globalThis.localStorage = makeStorage();
globalThis.document = {{ activeElement: null, getElementById: () => null, querySelectorAll: () => [] }};
globalThis.__context = null;

const {{ model, chatsStore }} = await import({module_url!r});
const assert = (condition, message) => {{ if (!condition) throw new Error(message); }};

globalThis.__context = "chat-a";
model.setDraftContext("chat-a");
model.message = "alpha draft";
assert(sessionStorage.getItem("a0:chat-draft:chat-a") === "alpha draft", "chat A was not saved");

globalThis.__context = "chat-b";
model.setDraftContext("chat-b");
assert(model.message === "", "a new chat inherited another chat's draft");
model.message = "beta draft";

globalThis.__context = "chat-a";
model.setDraftContext("chat-a");
assert(model.message === "alpha draft", "chat A was not restored");
model.message = "";
assert(sessionStorage.getItem("a0:chat-draft:chat-a") === null, "cleared draft remained stored");

globalThis.__context = null;
model.setDraftContext("");
model.message = "welcome prompt";
chatsStore.newChat = async () => {{
  globalThis.__context = "chat-new";
  chatsStore.selected = "chat-new";
  model.setDraftContext("chat-new");
  return "chat-new";
}};
let sent = "";
globalThis.sendMessage = async () => {{ sent = model.message; }};
await model.sendMessage();
assert(sent === "welcome prompt", "creating a chat erased the Welcome prompt");
assert(sessionStorage.getItem("a0:chat-draft:chat-new") === "welcome prompt", "first prompt did not follow its new chat");

const editor = {{
  style: {{ height: "240px" }},
  scrollHeight: 96,
}};
model._editorEl = editor;
model.adjustTextareaHeight();
assert(editor.style.height === "96px", "composer must grow with its content");
model.unmountEditor(editor);
"""

    subprocess.run(["node", "--input-type=module", "-e", script], check=True, text=True)


@pytest.mark.skipif(not shutil.which("node"), reason="Node.js is required")
def test_chat_input_keeps_separate_attachments_per_chat() -> None:
    def strip(source: str, store_line: str) -> str:
        source = re.sub(r"^import .*?;\n", "", source, flags=re.MULTILINE)
        return source[: source.index(store_line)]

    attachments_source = strip(
        ATTACHMENTS_STORE.read_text(encoding="utf-8"),
        'const store = createStore("chatAttachments", model);',
    )
    input_source = strip(
        INPUT_STORE.read_text(encoding="utf-8"),
        'const store = createStore("chatInput", model);',
    )
    module_source = r"""
const createStore = (_name, model) => model;
const getStore = () => undefined;
const fetchApi = async () => ({ ok: true });
const fetchWorkDirFileLimits = async () => ({ max_file_bytes: 1024 });
const toastFrontendError = () => {};
const imageViewerStore = { open() {} };
const shortcuts = {
  getCurrentContextId: () => globalThis.__context,
  callJsonApi: async () => ({}),
  frontendNotification: () => {},
  NotificationType: {},
  NotificationPriority: {},
};
const fileBrowserStore = {};
const messageQueueStore = { hasQueue: false };
const chatsStore = { selected: "", selectedContext: null };
let attachmentsStore;
{
""" + attachments_source + r"""
attachmentsStore = createStore("chatAttachments", model);
}
let inputStore;
{
""" + input_source + r"""
inputStore = createStore("chatInput", model);
}
export { inputStore, attachmentsStore, chatsStore };
"""
    module_url = "data:text/javascript;base64," + base64.b64encode(
        module_source.encode("utf-8")
    ).decode("ascii")

    script = f"""
import assert from "node:assert/strict";

const makeStorage = () => ({{
  values: new Map(),
  getItem(key) {{ return this.values.get(key) ?? null; }},
  setItem(key, value) {{ this.values.set(key, String(value)); }},
  removeItem(key) {{ this.values.delete(key); }},
}});
globalThis.sessionStorage = makeStorage();
globalThis.localStorage = makeStorage();
globalThis.document = {{ activeElement: null, getElementById: () => null, querySelectorAll: () => [] }};
globalThis.__context = null;

const {{ inputStore, attachmentsStore, chatsStore }} = await import({module_url!r});
const names = () => attachmentsStore.attachments.map(item => item.name);

await attachmentsStore.handleFiles([new File(["early"], "early.txt")]);
globalThis.__context = "chat-a";
inputStore.setDraftContext("chat-a");
assert.deepEqual(names(), ["early.txt"], "the first mount dropped files attached before it");
attachmentsStore.removeAttachment(0);
await attachmentsStore.handleFiles([new File(["alpha"], "alpha.txt")]);
assert.deepEqual(names(), ["alpha.txt"]);

globalThis.__context = "chat-b";
inputStore.setDraftContext("chat-b");
assert.deepEqual(names(), [], "chat B inherited chat A's attachments");
await attachmentsStore.handleFiles([new File(["beta"], "beta.txt")]);

globalThis.__context = "chat-a";
inputStore.setDraftContext("chat-a");
assert.deepEqual(names(), ["alpha.txt"], "chat A lost its attachments");
inputStore.reset();
assert.deepEqual(names(), []);

globalThis.__context = "chat-b";
inputStore.setDraftContext("chat-b");
assert.deepEqual(names(), ["beta.txt"], "sending in chat A removed chat B's attachments");

globalThis.__context = null;
inputStore.setDraftContext("");
await attachmentsStore.handleFiles([new File(["welcome"], "welcome.txt")]);
await attachmentsStore.handleFiles([new File(["png"], "shot.png", {{ type: "image/png" }})]);
chatsStore.newChat = async () => {{
  await attachmentsStore.handleFiles([new File(["late"], "late.txt")]);
  globalThis.__context = "chat-new";
  chatsStore.selected = "chat-new";
  inputStore.setDraftContext("chat-new");
  return "chat-new";
}};
let sent = [];
let previewText;
globalThis.sendMessage = async () => {{
  sent = attachmentsStore.getAttachmentsForSending().map(item => item.name);
  const preview = attachmentsStore.attachments.find(item => item.name === "shot.png");
  previewText = await (await fetch(preview.url)).text();
  inputStore.reset();
}};
await inputStore.sendMessage();
assert.deepEqual(
  sent,
  ["welcome.txt", "shot.png", "late.txt"],
  "the first send lost Welcome files or files added while the chat was created",
);
assert.equal(previewText, "png", "the first send lost its image preview");

globalThis.__context = null;
inputStore.setDraftContext("");
await attachmentsStore.handleFiles([new File(["left"], "left.txt")]);
const leftBatch = attachmentsStore.handleFiles([new File(["left2"], "left2.txt")]);
const leftReady = attachmentsStore.pendingFiles.ready;
globalThis.__context = "chat-b";
inputStore.setDraftContext("chat-b");
assert.equal(await leftReady, false, "leaving Welcome must cancel its pending batch");
await leftBatch;
assert.deepEqual(names(), ["beta.txt"], "leaving Welcome leaked its files into a chat");
globalThis.__context = null;
inputStore.setDraftContext("");
assert.deepEqual(names(), [], "Welcome kept its files after leaving it");

globalThis.__context = "chat-b";
inputStore.setDraftContext("chat-b");
inputStore.message = "draft b";
assert.equal(sessionStorage.getItem("a0:chat-draft:chat-b"), "draft b");
inputStore.forgetDraftContext("chat-b");
assert.equal(sessionStorage.getItem("a0:chat-draft:chat-b"), null, "a deleted chat kept its text draft");
assert.deepEqual(names(), [], "a deleted chat kept its unsent attachments");

await attachmentsStore.handleFiles([new File(["gamma"], "gamma.txt")]);
inputStore.forgetDraftContext("chat-b");
assert.deepEqual(names(), [], "deleting the open chat kept its unsent attachments");

const previewBlob = new Blob(["png"], {{type: "image/png"}});
attachmentsStore.addAttachment({{file: previewBlob, type: "image", name: "shot.png"}});
const preview = attachmentsStore.attachments.at(-1).url;
inputStore.forgetDraftContext("chat-b");
await assert.rejects(fetch(preview), "deleting the chat kept its attachment preview alive");

globalThis.__context = "chat-a";
inputStore.setDraftContext("chat-a");
await attachmentsStore.handleFiles([new File(["parked"], "parked.png", {{ type: "image/png" }})]);
const parkedPreview = attachmentsStore.attachments.at(-1).url;
globalThis.__context = "chat-b";
inputStore.setDraftContext("chat-b");
inputStore.forgetDraftContext("chat-a");
await assert.rejects(fetch(parkedPreview), "deleting a background chat kept its preview alive");
globalThis.__context = "chat-a";
inputStore.setDraftContext("chat-a");
assert.deepEqual(names(), [], "a deleted background chat kept its unsent attachments");

globalThis.__context = null;
inputStore.setDraftContext("");
const inFlight = attachmentsStore.handleFiles([new File(["inflight"], "inflight.txt")]);
attachmentsStore.carryDraftAttachments();
globalThis.__context = "chat-new";
inputStore.setDraftContext("chat-new");
attachmentsStore.adoptCarriedAttachments("chat-new");
attachmentsStore.stopCarryingDraftAttachments();
await inFlight;
assert.deepEqual(names(), ["inflight.txt"], "a batch started on Welcome missed the chat it was sent to");

globalThis.__context = null;
inputStore.setDraftContext("");
await attachmentsStore.handleFiles([new File(["png"], "held.png", {{ type: "image/png" }})]);
const heldPreview = attachmentsStore.attachments.at(-1).url;
const late = attachmentsStore.handleFiles([new File(["late"], "late.txt")]);
attachmentsStore.carryDraftAttachments();
globalThis.__context = "chat-new";
inputStore.setDraftContext("chat-new");
attachmentsStore.stopCarryingDraftAttachments();
await assert.rejects(fetch(heldPreview), "held files no send claimed kept their preview alive");
await late;
assert.deepEqual(names(), ["inflight.txt"], "a late batch landed in a chat that had dropped it");
assert.equal(attachmentsStore.pendingFiles, null, "a late batch left the composer waiting");
"""

    subprocess.run(["node", "--input-type=module", "-e", script], check=True, text=True)


@pytest.mark.skipif(not shutil.which("node"), reason="Node.js is required")
def test_attachments_attach_through_a_reactive_store_runtime() -> None:
    alpine_store_source = (PROJECT_ROOT / "webui/js/AlpineStore.js").read_text(encoding="utf-8")
    attachments_source = re.sub(
        r"^import .*?;\n", "", ATTACHMENTS_STORE.read_text(encoding="utf-8"), flags=re.MULTILINE
    )
    attachments_source = attachments_source[: attachments_source.index('const store = createStore("chatAttachments", model);')]
    module_source = r"""
// Alpine returns reactive proxies for store reads, so a list read through the store is never the raw one
const reactiveCache = new WeakMap();
const reactiveProxies = new WeakSet();
const toReactive = value => {
  if (!value || typeof value !== "object") return value;
  if (reactiveProxies.has(value)) return value;
  let proxy = reactiveCache.get(value);
  if (!proxy) {
    proxy = new Proxy(value, {
      get: (target, prop) => toReactive(Reflect.get(target, prop)),
      set: (target, prop, next) => { Reflect.set(target, prop, next); return true; },
    });
    reactiveCache.set(value, proxy);
    reactiveProxies.add(proxy);
  }
  return proxy;
};
const registered = new Map();
globalThis.Alpine = {
  store(name, value) {
    if (value === undefined) return registered.get(name);
    registered.set(name, toReactive(value));
    return registered.get(name);
  },
};
const fetchApi = async () => ({ ok: true });
const fetchWorkDirFileLimits = async () => ({ max_file_bytes: 1024 });
const toastFrontendError = () => {};
const imageViewerStore = { open() {} };
""" + alpine_store_source + r"""
{
""" + attachments_source + r"""
const store = createStore("chatAttachments", model);
globalThis.__store = store;
}
"""
    module_url = "data:text/javascript;base64," + base64.b64encode(
        module_source.encode("utf-8")
    ).decode("ascii")

    script = f"""
import assert from "node:assert/strict";

await import({module_url!r});
const store = globalThis.__store;
const names = () => store.attachments.map(item => item.name);

await store.handleFiles([new File(["a"], "alpha.txt")]);
if (store.pendingFiles) await store.pendingFiles.ready;
assert.deepEqual(names(), ["alpha.txt"], "a file added through a reactive store never attached");

store.setDraftContext("");
store.clearAttachments();
await store.handleFiles([new File(["w"], "welcome.txt")]);
const late = store.handleFiles([new File(["l"], "late.txt")]);
store.carryDraftAttachments();
store.setDraftContext("chat-new");
store.adoptCarriedAttachments("chat-new");
store.stopCarryingDraftAttachments();
await late;
if (store.pendingFiles) await store.pendingFiles.ready;
assert.deepEqual(
  names(),
  ["welcome.txt", "late.txt"],
  "a batch still in flight for a Welcome send was dropped",
);
"""

    subprocess.run(["node", "--input-type=module", "-e", script], check=True, text=True)


@pytest.mark.skipif(not shutil.which("node"), reason="Node.js is required")
def test_send_hook_cannot_clear_a_chat_opened_during_the_send() -> None:
    index_source = INDEX_JS.read_text(encoding="utf-8")
    start = index_source.index("export async function sendMessage(")
    end = index_source.index("globalThis.sendMessage = sendMessage;", start)
    harness = '''
import assert from "node:assert/strict";
const resets = [];
const forgets = [];
const posted = [];
const rows = [];
let scrolls = 0;
let context = "chat-a";
const attachmentsStore = { pendingFiles: null, getAttachmentsForSending: () => [] };
const inputStore = {
  message: "prompt",
  waitForPendingFiles: async () => true,
  reset() { resets.push(context); },
  forgetDraftContext(id) { forgets.push(id); },
};
const chatsStore = { selectedContext: { running: false } };
const messageQueueStore = { hasQueue: false };
let releaseHook;
const callJsExtensions = async () => { await new Promise(resolve => { releaseHook = resolve; }); };
const msgs = { scrollOnNextProcessGroup() {} };
const forceScrollChatToBottom = () => { scrolls++; }, adjustTextareaHeight = () => {};
const generateGUID = () => "id-1", setContext = () => {};
const toastFetchError = (_text, error) => { throw error; };
const setMessages = async messages => { rows.push(messages); };
let gate = false;
const api = { fetchApi: async (_url, options) => {
  posted.push(JSON.parse(options.body).context);
  return { json: async () => gate ? { model_not_configured: true, context: "chat-a" } : { message: "ok", context: "chat-a" } };
} };
const gates = [];
const modelGateStore = {
  pending: null,
  start(entry) { gates.push(entry); },
  syntheticMessages: () => [],
  dispatchPendingIfConfigured: async () => {},
};
'''
    script = (
        harness
        + index_source[start:end]
        + """
const first = sendMessage();
await new Promise(setImmediate);
context = "chat-b";
releaseHook();
await first;
assert.deepEqual(posted, ["chat-a"], "the message went to the chat opened during the hook");
assert.deepEqual(rows, [], "the chat opened during the hook drew a row for another chat's message");
assert.equal(scrolls, 0, "the chat opened during the hook scrolled for another chat's message");
assert.deepEqual(resets, [], "a chat opened during the send hook lost its unsent text and files");
assert.deepEqual(forgets, ["chat-a"], "the chat the send started in kept its sent text and files");

context = "chat-a";
const second = sendMessage();
await new Promise(setImmediate);
releaseHook();
await second;
assert.deepEqual(resets, ["chat-a"], "the composer was not cleared after sending in the same chat");
assert.deepEqual(forgets, ["chat-a"], "sending in the same chat must not clear another chat's draft");
assert.deepEqual(posted, ["chat-a", "chat-a"]);
assert.equal(rows.length, 1, "the chat the send belongs to did not draw its own message");
assert.equal(scrolls, 1, "the chat the send belongs to did not scroll to its own message");

context = "chat-a";
gate = true;
const third = sendMessage();
await new Promise(setImmediate);
context = "chat-b";
releaseHook();
await third;
assert.equal(gates.length, 1, "a rejected send did not reach the setup gate");
assert.equal(gates[0].context, "chat-a", "the setup gate remembered the wrong chat");
assert.equal(rows.length, 1, "a rejected send drew a row in the chat opened during the hook");
assert.equal(scrolls, 1, "a rejected send scrolled the chat opened during the hook");
assert.deepEqual(forgets, ["chat-a", "chat-a"], "a rejected send left its sent text and files in the origin chat");
"""
    )
    subprocess.run(["node", "--input-type=module", "-e", script], check=True, text=True)


@pytest.mark.skipif(not shutil.which("node"), reason="Node.js is required")
def test_sidebar_files_entry_navigates_files_with_the_chat_home_path() -> None:
    run_module("webui/components/chat/input/input-store.js", """
const createStore = (_name, model) => model;
const calls = [];
let context = 'chat-a';
let selected = true;
const shortcuts = { getCurrentContextId: () => context };
const fileBrowserStore = {
  chatHomePath: async () => '/a0/usr/projects/demo',
  open: async path => calls.push(['open', path]),
};
const messageQueueStore = {hasQueue: false};
const attachmentsStore = {attachments: [], setDraftContext() {}, carryDraftAttachments() {}, stopCarryingDraftAttachments() {}};
const chatsStore = {selected: 'chat-a', selectedContext: null};
const selectSurface = async (id, payload) => {
  calls.push(['select', id, payload]);
  return selected;
};
""", """
await store.browseFiles();
assert.deepEqual(calls, [['select', 'files', {path: '/a0/usr/projects/demo', source: 'sidebar'}]]);

context = '';
await store.browseFiles();
assert.deepEqual(calls.at(-1), ['select', 'files', {path: undefined, source: 'sidebar'}]);

selected = false;
await store.browseFiles('/a0/other');
assert.deepEqual(calls.slice(-2), [
  ['select', 'files', {path: '/a0/other', source: 'sidebar'}],
  ['open', '/a0/other'],
]);
""")


@pytest.mark.skipif(not shutil.which("node"), reason="Node.js is required")
def test_welcome_send_serializes_chat_creation_and_dispatch() -> None:
    run_module("webui/components/chat/input/input-store.js", """
const createStore = (_name, model) => model;
const shortcuts = {}, fileBrowserStore = {}, messageQueueStore = {hasQueue: false};
const attachmentsStore = {
  attachments: [],
  setDraftContext() {},
  carryDraftAttachments() {},
  adoptCarriedAttachments() {},
  stopCarryingDraftAttachments() {},
};
const chatsStore = {selected: '', selectedContext: null};
const document = {activeElement: null, getElementById: () => null};
""", """
store._saveDraft = () => {};
const history = [];
store._pushHistory = text => history.push(text);
store.message = 'First Welcome prompt';
let finishCreate, finishSend, creates = 0, sends = 0, stops = 0;
chatsStore.newChat = () => {
  creates++;
  return new Promise(resolve => { finishCreate = resolve; });
};
globalThis.sendMessage = () => {
  sends++;
  assert.equal(store.message, 'First Welcome prompt');
  store.message = '';
  chatsStore.selectedContext = {running: true};
  return new Promise(resolve => { finishSend = resolve; });
};
store.stopAgent = async () => { stops++; };
let finishFiles;
attachmentsStore.pendingFiles = {ready: new Promise(resolve => { finishFiles = resolve; })};
const first = store.sendMessage();
assert.equal(creates, 0, 'Welcome must finish checking its files before creating the chat');
finishFiles(true);
attachmentsStore.pendingFiles = null;
await Promise.all([store.sendMessage(), store.activateSendButton(), store.sendMessage()]);
assert.equal(creates, 1, 'repeated sends created multiple Welcome chats');
assert.equal(sends, 0);
chatsStore.selected = 'new-chat';
store.message = '';
finishCreate('new-chat');
await Promise.resolve();
assert.equal(sends, 1);
await Promise.all([store.activateSendButton(), store.sendMessage()]);
assert.equal(stops, 0, 'a repeated send click stopped the new run before dispatch settled');
assert.equal(sends, 1);
assert.deepEqual(history, ['First Welcome prompt']);
finishSend();
await first;
await store.activateSendButton();
assert.equal(stops, 1, 'Stop was not available after sending settled');

chatsStore.selected = '';
chatsStore.selectedContext = null;
store.message = 'Retry prompt';
chatsStore.newChat = async () => { throw new Error('creation failed'); };
await assert.rejects(store.sendMessage(), /creation failed/);
assert.equal(store.message, 'Retry prompt');
chatsStore.newChat = async () => null;
await store.sendMessage();
assert.equal(sends, 1, 'a failed chat creation dispatched the prompt');
chatsStore.selected = 'retry-chat';
globalThis.sendMessage = async () => { sends++; throw new Error('dispatch failed'); };
await assert.rejects(store.sendMessage(), /dispatch failed/);
globalThis.sendMessage = async () => { sends++; };
await store.sendMessage();
assert.equal(sends, 3, 'a failed create or dispatch left sending locked');
""")
