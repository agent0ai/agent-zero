import base64
from pathlib import Path
import shutil
import subprocess

import pytest


PROJECT_ROOT = Path(__file__).resolve().parents[1]
CHATS_STORE_JS = PROJECT_ROOT / "webui/components/sidebar/chats/chats-store.js"
TASK_ROW_HTML = PROJECT_ROOT / "plugins/_scheduler/webui/sidebar/task-row.html"
TASKS_LIST_HTML = PROJECT_ROOT / "plugins/_scheduler/webui/sidebar/tasks-list.html"


def test_task_subordinate_chats_follow_their_rendered_task_row() -> None:
    if not shutil.which("node"):
        pytest.skip("Node.js is required to execute the sidebar task-children regression.")

    source = CHATS_STORE_JS.read_text(encoding="utf-8")
    model_start = source.index("const model =")
    store_start = source.index('const store = createStore("chats", model);')
    model_source = source[model_start:store_start] + "\nexport { model };\n"
    stubs = """
const callJsonApi = async () => ({});
const sendJsonData = async () => ({});
const getContext = () => globalThis.__context;
const setContext = (id) => { globalThis.__context = id; };
const toastFetchError = () => {};
const toast = () => {};
const justToast = () => {};
const getConnectionStatus = () => true;
const notificationStore = {};
const toastFrontendNotice = async () => {};
const sidebarStore = {
  sortRows: (_kind, rows) => [...rows],
  isSectionOpen: (name) => Boolean(globalThis.__sectionOpen?.[name]),
  hasRowDividerBefore: () => false,
};
const tasksStore = {
  get tasks() { return globalThis.__tasks; },
  visibleTasks: () => globalThis.__renderedTasks,
};
const syncStore = { mode: "HEALTHY" };
const chatInputStore = {};
const modelGateStore = {};
"""
    module_url = "data:text/javascript;base64," + base64.b64encode(
        (stubs + model_source).encode("utf-8")
    ).decode("ascii")
    script = f"""
globalThis.sessionStorage = {{
  getItem() {{ return null; }},
  setItem() {{}},
  removeItem() {{}},
}};

const {{ model }} = await import({module_url!r});

function assert(condition, message) {{
  if (!condition) throw new Error(message);
}}

const task = {{ id: "task-1", task_name: "Review task" }};
const child = {{ id: "review", parent_context_id: "task-1", created_at: 10 }};
const root = {{ id: "root", created_at: 20 }};
const lost = {{ id: "lost", parent_context_id: "gone", created_at: 5 }};
const ids = () => model.topLevelContexts().map(row => row.id).join();

model.contexts = [root, child];
globalThis.__tasks = [task];
globalThis.__sectionOpen = {{ tasks: true }};

globalThis.__renderedTasks = [task];
assert(ids() === "root", "a rendered task row hosts its subordinate chats");

globalThis.__renderedTasks = [];
assert(ids() === "root,review", "a filtered-out task row releases its children to the top level");

globalThis.__renderedTasks = [task];
globalThis.__sectionOpen = {{ tasks: false }};
assert(ids() === "root,review", "a folded tasks section releases its children to the top level");

model.contexts = [root, child, lost];
globalThis.__sectionOpen = {{ tasks: true }};
assert(ids() === "root,lost", "a child without any rendered parent stays reachable");
"""
    subprocess.run(
        ["node", "--input-type=module", "-e", script],
        check=True,
        text=True,
        timeout=30,
    )


def test_task_rows_nest_subordinate_chats_like_chat_rows() -> None:
    row = TASK_ROW_HTML.read_text(encoding="utf-8")

    assert "'task-has-children': $store.chats.hasChildren(task.id)" in row
    assert 'x-show="$store.chats.hasChildren(task.id)"' in row
    assert "$store.chats.isExpanded(task.id) ? 'keyboard_arrow_down' : 'keyboard_arrow_right'" in row
    assert "Collapse task chats" in row
    assert "Expand task chats" in row
    assert '<ul class="chat-child-list task-child-list">' in row
    assert "$store.chats.childContexts(task.id)" in row
    assert '<x-component path="sidebar/chats/chat-tree.html"></x-component>' in row
    # the standard row actions stay after the nesting markup and keep their order
    assert row.index('title="Delete task"') < row.index('aria-label="More task actions"')


def test_task_child_lists_keep_the_chat_row_layout() -> None:
    css = TASKS_LIST_HTML.read_text(encoding="utf-8")

    assert ".tasks-config-list .task-list-item," in css
    assert ".tasks-config-list .chat-child-list > li" in css
    assert ".task-container.task-has-children .chat-list-button" in css
    assert "padding-left: calc(var(--spacing-md) + var(--spacing-xs));" in css
