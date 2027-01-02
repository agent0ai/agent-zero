import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";

const source = await readFile(new URL("../webui/sidebar-folders-store.js", import.meta.url), "utf8");
const contexts = [
  { id: "a", name: "Zulu", project: { name: "alpha" }, created_at: "2026-01-01", last_message: "2026-02-01" },
  { id: "b", name: "Beta", project: { name: "alpha" }, created_at: "2026-01-03", last_message: "2026-01-03" },
  { id: "c", name: "Other", created_at: "2026-01-02" },
  { id: "child", parent_context_id: "a", running: true },
];
const pins = { chat: new Set(), task: new Set(), project: new Set() };
const apiCalls = [];
const sidebarSource = await readFile(new URL("../../../webui/components/sidebar/sidebar-store.js", import.meta.url), "utf8");
const sidebarModel = new Function(sidebarSource.slice(sidebarSource.indexOf("const model ="), sidebarSource.indexOf("export const store")) + "\nreturn model;")();
globalThis.__foldersTest = {
  sidebar: sidebarModel,
  chats: { contexts, displayName: (row) => row.name || row.id },
  tasks: { tasks: [{ id: "task", project: { name: "alpha" } }] },
  projects: { projectList: [{ name: "alpha", title: "Alpha" }, { name: "beta", title: "Beta" }] },
  pins: {
    isPinned: (kind, id) => pins[kind].has(id),
    isProjectPinned: (id) => pins.project.has(id),
    sortItems: (kind, rows) => {
      const order = [...pins[kind]];
      return [...rows].sort((a, b) => order.indexOf(a.id) - order.indexOf(b.id));
    },
  },
};
const header = `
const { chats, tasks, projects, pins, sidebar } = globalThis.__foldersTest;
const createStore = (_name, model) => model;
const callJsonApi = (...args) => globalThis.__folderApi(...args);
const toastFrontendNotice = (_type, message) => { throw new Error(message); };
`;
const { store } = await import(`data:text/javascript;base64,${Buffer.from(header + source.slice(source.indexOf("const PLUGIN"))).toString("base64")}`);
globalThis.__folderApi = async (url, data) => {
  apiCalls.push([url, data]);
  if (url.endsWith("/layout")) return { order: { ...store.order, [data.kind]: data.ids } };
  if (url.endsWith("/move_chat")) return { context_ids: data.context_id === "a" ? ["a", "child"] : [data.context_id], project: { name: data.project_name } };
  return { ok: true };
};
globalThis.document = { activeElement: null };
globalThis.localStorage = { setItem() {} };
const { chats, tasks } = globalThis.__foldersTest;
chats.topLevelContexts = () => store.sortRows("chat", chats.contexts.filter((row) => !row.parent_context_id));
tasks.visibleTasks = () => store.sortRows("task", tasks.tasks);

assert.deepEqual(store.groups("chat").map((g) => g.id), ["alpha", "beta", ""]);
pins.project.add("");
pins.project.add("beta");
assert.deepEqual(store.groups("chat").map((g) => g.id), ["", "beta", "alpha"], "No project starts first in the default pinned order");
store.order.project = ["beta", "", "alpha"];
assert.deepEqual(store.groups("chat").map((g) => g.id), ["beta", "", "alpha"], "pinned folders still support explicit manual ordering");
store.order.project = [];
pins.project.delete("");
assert.deepEqual(store.groups("chat").map((g) => g.id), ["beta", "alpha", ""], "No project can be unpinned");
pins.project.clear();
assert.equal(store.config.sort_by, "created");
assert.deepEqual(store.groups("chat")[0].rows.map((row) => row.id), ["b", "a"]);
contexts[0].last_message = "2027-01-01";
assert.deepEqual(store.groups("chat")[0].rows.map((row) => row.id), ["b", "a"], "new activity does not move a chat in the default creation order");
store.config.sort_by = "recent";
assert.deepEqual(store.groups("chat")[0].rows.map((row) => row.id), ["a", "b"]);
await store.loadConfig();
assert.equal(store.config.sort_by, "created", "missing sort preferences fall back to creation order");
assert.equal(store.rootChat("child").id, "a");
assert.deepEqual(store.family(contexts[0], "chat").map((row) => row.id), ["a", "child"]);
store.config.status_filter = "running";
assert.deepEqual(chats.topLevelContexts().map((row) => row.id), ["a"], "working children keep their parent visible");
assert.deepEqual(store.groups("task"), [], "parallel children never become scheduler tasks");
store.config.status_filter = "idle";
assert.deepEqual(chats.topLevelContexts().map((row) => row.id), ["b", "c"], "a working descendant keeps its entire family out of Idle");
contexts[3].paused = true;
tasks.tasks[0].state = "disabled";
assert.deepEqual(chats.topLevelContexts().map((row) => row.id), ["b", "c", "a"], "paused and inactive chats are Idle");
assert.equal(store.groups("task")[0].rows[0].id, "task", "disabled tasks use the same Idle filter");
store.config.status_filter = "running";
assert.deepEqual(chats.topLevelContexts(), [], "a paused worker is not Working even while its execution task is alive");
assert.deepEqual(store.groups("task"), [], "disabled tasks are not Working");
tasks.tasks[0].state = "idle";
tasks.tasks[0].running = true;
assert.equal(store.groups("task")[0].rows[0].id, "task", "running tasks use the same Working filter");
store.config.status_filter = "idle";
assert.deepEqual(store.groups("task"), [], "working tasks do not also appear under Idle");
tasks.tasks[0].running = false;
assert.equal(store.groups("task")[0].rows[0].id, "task", "waiting tasks also count as Idle");
store.config.status_filter = "all";
store.config.sort_by = "name";
assert.deepEqual(store.groups("chat")[0].rows.map((row) => row.id), ["b", "a"]);
pins.chat.add("a");
pins.chat.add("c");
assert.deepEqual(store.pinnedRows("chat").map((row) => row.id), ["a", "c"], "project and No project chats share pin order");
assert.deepEqual(store.groups("chat")[0].rows.map((row) => row.id), ["b"], "pinned chats are not duplicated inside folders");
assert.equal(store.sections("chat")[0].pinned, true);
assert.equal(store.groups("chat").find((group) => group.id === "").hasPinned, true);
assert.equal(contexts[0].project.name, "alpha");
assert.equal(contexts[2].project, undefined);
pins.chat.clear();
pins.chat.add("child");
assert.deepEqual(store.pinnedRows("chat").map((row) => row.id), ["a"], "pinning a worker keeps its family together above folders");
pins.chat.clear();
pins.project.add("beta");
assert.equal(store.groups("chat")[0].id, "beta");
pins.project.clear();
store.config.sort_by = "created";
const beforeFolderMove = apiCalls.length;
await store.reorder("project", "beta", "alpha", false, store.groups("chat"));
assert.equal(store.config.sort_by, "created", "reordering folders preserves thread sorting");
assert.deepEqual(apiCalls.slice(beforeFolderMove).map(([url]) => url), ["/plugins/_sidebar_folders/layout"]);
assert.deepEqual(store.groups("chat").map((g) => g.id), ["beta", "alpha", ""]);
await store.reorder("chat", "b", "a", false, chats.topLevelContexts());
assert.equal(store.config.sort_by, "manual");
assert.deepEqual(store.groups("chat").find((g) => g.id === "alpha").rows.map((row) => row.id), ["b", "a"]);
store.toggleFolder("chat", "alpha");
store.revealSelection("chat", "child");
assert.equal(store.isOpen("chat", "alpha"), true);
store.toggleFolder("chat", "alpha");
store.revealSelection("chat", "child");
assert.equal(store.isOpen("chat", "alpha"), false, "explicit collapse survives repeated state updates");
await store.moveChat("a", "beta");
assert.equal(contexts[0].project.name, "beta");
assert.equal(contexts[3].project.name, "beta");
assert.equal(contexts[3].parent_context_id, "a");
let prevented = false;
const event = {
  preventDefault() { prevented = true; }, stopPropagation() {},
  target: { closest: () => null },
  dataTransfer: { setData() {} }, currentTarget: { getBoundingClientRect: () => ({ top: 0, height: 40 }) }, clientY: 35,
};
const groups = store.groups;
const renderedGroup = groups.call(store, "chat").find((group) => group.id === "beta");
store.groups = () => assert.fail("drag hover must reuse the rendered rows");
store.drag = { kind: "chat", id: "b", project: "alpha" };
store.dragOver(event, "chat", "beta", contexts[0], event.currentTarget, renderedGroup.rows);
const stableTarget = store.dropTarget;
for (let i = 0; i < 100; i++) store.dragOver(event, "chat", "beta", contexts[0], event.currentTarget, renderedGroup.rows);
assert.equal(store.dropTarget, stableTarget, "repeated hover does not republish the drop target");
store.groups = groups;
store.endDrag();
prevented = false;
store.drag = { kind: "task", id: "task", project: "alpha" };
store.dragOver(event, "task", "beta");
assert.equal(prevented, false, "task project moves stay disallowed");
store.drag = { kind: "chat", id: "b", project: "alpha" };
store.dragOver(event, "chat", "beta", contexts[0]);
assert.deepEqual(store.dropTarget, { kind: "chat", project: "beta", id: "a", side: "after" });
assert.equal(prevented, true);
store.dragOver(event, "chat", "beta");
await store.drop(event, "chat", "beta");
assert.equal(contexts[1].project.name, "beta");
assert.deepEqual(store.groups("chat").find((group) => group.id === "beta").rows.map((row) => row.id), ["b", "a"], "dropping on a folder inserts before its existing chats");
store.config.sort_by = "created";
const orderBeforeHeaderDrop = [...store.order.chat];
const callsBeforeHeaderDrop = apiCalls.length;
store.drag = { kind: "chat", id: "b", project: "beta" };
store.dragOver(event, "chat", "alpha");
await store.drop(event, "chat", "alpha");
assert.equal(contexts[1].project.name, "alpha");
assert.equal(store.config.sort_by, "created", "moving a chat to a folder keeps the chosen sorting");
assert.deepEqual(store.order.chat, orderBeforeHeaderDrop, "a folder move outside manual sorting saves no order");
assert.deepEqual(apiCalls.slice(callsBeforeHeaderDrop).map(([url]) => url.split("/").pop()), ["move_chat"]);
store.config.sort_by = "manual";
store.drag = { kind: "chat", id: "b", project: "alpha" };
store.dragOver(event, "chat", "beta");
await store.drop(event, "chat", "beta");
for (const [id, targetId, clientY, side, expected] of [
  ["b", "a", 10, "after", ["a", "b"]],
  ["a", "b", 20, "after", ["b", "a"]],
  ["a", "b", 35, "before", ["a", "b"]],
  ["b", "a", 20, "before", ["b", "a"]],
]) {
  const target = contexts.find((row) => row.id === targetId);
  const dropEvent = { ...event, clientY };
  store.drag = { kind: "chat", id, project: "beta" };
  store.dragOver(dropEvent, "chat", "beta", target);
  assert.equal(store.dropClass("chat", "beta", target), `folder-drop-${side}`, "neighboring rows show the edge that changes their order");
  await store.drop(dropEvent, "chat", "beta", target);
  assert.deepEqual(store.groups("chat").find((group) => group.id === "beta").rows.map((row) => row.id), expected, "one drop reorders neighboring threads in either direction");
}
contexts[2].project = { name: "beta" };
store.order.chat = ["b", "a", "c"];
for (const [id, targetId, clientY, anchorId, expected] of [
  ["b", "c", 10, "c", ["a", "b", "c"]],
  ["c", "a", 35, "b", ["a", "c", "b"]],
]) {
  const target = contexts.find((row) => row.id === targetId);
  const dropEvent = { ...event, clientY };
  store.drag = { kind: "chat", id, project: "beta" };
  store.dragOver(dropEvent, "chat", "beta", target);
  assert.deepEqual(store.dropTarget, { kind: "chat", project: "beta", id: anchorId, side: "before" }, "longer moves resolve to the following row at the same gap");
  await store.drop(dropEvent, "chat", "beta", target);
  assert.deepEqual(store.groups("chat").find((group) => group.id === "beta").rows.map((row) => row.id), expected);
}
tasks.tasks.push({ id: "task2", project: { name: "alpha" } }, { id: "task3", project: { name: "alpha" } });
for (const [dragKind, kind, project, ids] of [
  ["chat", "chat", "beta", ["b", "a", "c"]],
  ["task", "task", "alpha", ["task", "task2", "task3"]],
  ["project", "chat", "", ["beta", "alpha", ""]],
]) {
  const rows = () => dragKind === "project" ? store.groups(kind) : store.roots(kind);
  const hover = (index) => dragKind === "project"
    ? [kind, ids[index]] : [kind, project, rows().find((row) => row.id === ids[index])];
  for (const sort of ["created", "recent", "name", "manual"]) {
    for (const [from, to] of [[0, 1], [1, 0], [1, 2], [2, 1]]) {
      for (const clientY of [1, 39]) {
        store.order[dragKind] = [...ids];
        store.config.sort_by = sort;
        const before = rows().map((row) => row.id);
        const target = rows()[to];
        const args = dragKind === "project" ? [kind, target.id] : [kind, project, target];
        const dropEvent = { ...event, clientY };
        store.drag = { kind: dragKind, id: before[from], project };
        store.dragOver(dropEvent, ...args);
        await store.drop(dropEvent, ...args);
        const expected = [...before];
        expected.splice(to, 0, expected.splice(from, 1)[0]);
        assert.deepEqual(rows().map((row) => row.id), expected, `${dragKind}: either half of a neighbor swaps once from ${sort} sorting`);
        assert.equal(store.config.sort_by, dragKind === "project" ? sort : "manual");
      }
    }
  }
  if (dragKind !== "project") {
    store.order[dragKind] = [...ids];
    const elements = ids.map((id, index) => ({
      dataset: { folderThread: id },
      getBoundingClientRect: () => ({ top: index * 40, bottom: (index + 1) * 40, height: 40 }),
    }));
    const gapEvent = { ...event, clientY: 121, currentTarget: { querySelectorAll: () => elements } };
    store.drag = { kind: dragKind, id: ids[0], project };
    store.dropTarget = null;
    store.dragOverFolder(gapEvent, kind, { id: project, rows: rows() });
    assert.deepEqual(store.dropTarget, { kind, project, id: ids[2], side: "after" }, "padding below the last row is a drop target without a previous hover");
    await store.drop(gapEvent, kind, project);
    assert.deepEqual(rows().map((row) => row.id), [ids[1], ids[2], ids[0]], "dropping in the gap uses the last row's insertion edge");
  }
  for (const [index, clientY] of [[0, 35], [1, 10]]) {
    store.order[dragKind] = [...ids];
    store.drag = { kind: dragKind, id: ids[2], project };
    const dropEvent = { ...event, clientY };
    const args = hover(index);
    store.dragOver(dropEvent, ...args);
    assert.equal(store.dropClass(...hover(0)), "", "the previous row does not show a second insertion edge");
    assert.equal(store.dropClass(...hover(1)), "folder-drop-before", "both approaches show the same gap");
    await store.drop(dropEvent, ...args);
    assert.deepEqual(rows().map((row) => row.id), [ids[0], ids[2], ids[1]], "release uses the indicated gap regardless of the hovered row");
  }
  const callsBefore = apiCalls.length;
  store.drag = { kind: dragKind, id: ids[2], project };
  store.dragOver(event, ...hover(2));
  assert.equal(store.dropTarget, null, "the dragged row cannot target itself");
  await store.drop(event, ...hover(2));
  assert.equal(apiCalls.length, callsBefore, "dropping on the source does not save a false reorder");
}
const projects = globalThis.__foldersTest.projects;
const folderOrder = ["", "alpha", "beta", "gamma", "delta"];
const previousFolderOrder = store.order.project;
projects.projectList.push({ name: "gamma" }, { name: "delta" });
for (const id of folderOrder.slice(0, 3)) pins.project.add(id);
for (const [id, hovered, clientY, expected] of [
  ["", "alpha", 1, ["alpha", "", "beta", "gamma", "delta"]],
  ["", "alpha", 39, ["alpha", "", "beta", "gamma", "delta"]],
  ["alpha", "", 1, ["alpha", "", "beta", "gamma", "delta"]],
  ["alpha", "", 39, ["alpha", "", "beta", "gamma", "delta"]],
  ["", "beta", 39, ["alpha", "beta", "", "gamma", "delta"]],
  ["", "gamma", 1, ["alpha", "beta", "", "gamma", "delta"]],
  ["", "gamma", 39, null],
  ["beta", "gamma", 1, null],
  ["beta", "delta", 39, null],
  ["delta", "", 1, null],
  ["delta", "alpha", 39, null],
  ["delta", "beta", 1, null],
  ["delta", "beta", 39, ["", "alpha", "beta", "delta", "gamma"]],
  ["delta", "gamma", 1, ["", "alpha", "beta", "delta", "gamma"]],
  ["gamma", "delta", 1, ["", "alpha", "beta", "delta", "gamma"]],
]) {
  store.order.project = [...folderOrder];
  store.config.sort_by = "created";
  const callsBefore = apiCalls.length;
  const dropEvent = { ...event, clientY };
  prevented = false;
  store.startDrag(dropEvent, "project", id);
  store.dragOver(dropEvent, "chat", hovered);
  assert.equal(prevented, !!expected, `${id} over ${hovered}: only valid folder placements accept a drop`);
  assert.equal(dropEvent.dataTransfer.dropEffect, expected ? "move" : "none");
  if (!expected) assert.equal(store.dropTarget, null, "pinned-folder boundaries do not advertise invalid insertion lines");
  await store.drop(dropEvent, "chat", hovered);
  assert.deepEqual(store.groups("chat").map((group) => group.id), expected || folderOrder);
  assert.equal(store.config.sort_by, "created");
  if (!expected) assert.equal(apiCalls.length, callsBefore, "rejected folder drops never save an order or change sorting");
  assert.deepEqual([...pins.project], folderOrder.slice(0, 3), "folder reordering never changes pin state");
}
store.endDrag();
pins.project.clear();
projects.projectList.splice(-2);
store.order.project = previousFolderOrder;
contexts[0].project = contexts[3].project = { name: "alpha", color: "#ff0000" };
contexts[1].project = { name: "beta", color: "#0000ff" };
contexts[2].project = null;
for (const id of ["a", "b", "c"]) pins.chat.add(id);
pins.project.add("");
store.order.chat = ["a", "b", "c"];
const originalProjects = contexts.map((row) => row.project);
assert.equal(store.sections("chat")[0].pinned, true, "pinned chats precede even the pinned No project folder");
assert.equal(store.groups("chat").every((group) => group.rows.length === 0), true);
for (const [id, targetId, clientY, expected] of [
  ["a", "b", 35, ["b", "a", "c"]],
  ["c", "b", 10, ["c", "b", "a"]],
]) {
  const target = contexts.find((row) => row.id === targetId);
  const dropEvent = { ...event, clientY };
  const callsBefore = apiCalls.length;
  store.startDrag(event, "chat", id, contexts.find((row) => row.id === id).project?.name || "");
  store.dragOver(dropEvent, "chat", null, target);
  await store.drop(dropEvent, "chat", null, target);
  assert.deepEqual(store.pinnedRows("chat").map((row) => row.id), expected);
  assert.equal(apiCalls.slice(callsBefore).some(([url]) => url.endsWith("/move_chat")), false, "reordering global pins never switches projects");
  assert.deepEqual(contexts.map((row) => row.project), originalProjects, "project colors and worker assignments stay intact");
}
store.collapsed["chat:alpha"] = true;
store.revealSelection("chat", "child");
assert.equal(store.isOpen("chat", "alpha"), false, "selecting a pinned family does not open an unrelated folder");
pins.chat.delete("a");
store.revealSelection("chat", "child");
assert.equal(store.isOpen("chat", "alpha"), true, "unpinning the selected family reveals its folder");
assert.deepEqual(store.groups("chat").find((group) => group.id === "alpha").rows.map((row) => row.id), ["a"]);
store.startDrag(event, "chat", "b", "beta");
store.dragOver(event, "chat", "alpha", contexts[0]);
assert.equal(store.dropTarget, null, "pinned rows are reordered in their own section");
store.endDrag();
tasks.tasks[2].project = { name: "beta" };
pins.task.add("task");
pins.task.add("task3");
store.order.task = ["task", "task3", "task2"];
store.startDrag(event, "task", "task", "alpha");
store.dragOver(event, "task", null, tasks.tasks[2]);
await store.drop(event, "task", null, tasks.tasks[2]);
assert.deepEqual(store.pinnedRows("task").map((row) => row.id), ["task3", "task"]);
assert.equal(tasks.tasks[0].project.name, "alpha", "global task pin ordering retains configured projects");
assert.equal(store.groups("task").flatMap((group) => group.rows).some((row) => pins.task.has(row.id)), false);
store.config.project_filter = "beta";
assert.deepEqual(store.pinnedRows("chat").map((row) => row.id), ["b"], "global pins still respect project filters");
pins.chat.clear();
store.config.project_filter = "beta";
assert.deepEqual(store.groups("chat").map((g) => g.id), ["beta"]);
assert.ok(apiCalls.some(([url]) => url.endsWith("/layout")));
const sidebar = globalThis.__foldersTest.sidebar;
const outside = {};
const owner = { contains: (node) => node === owner, matches: () => false };
const menu = { contains: (node) => node === menu, matches: () => false };
const foreignMenu = { contains: () => false };
const trigger = { closest: () => owner };
document.querySelector = (selector) => {
  if (selector === ".sidebar-row-actions-menu") return foreignMenu;
  if (selector === '.sidebar-shell > [x-ref="rowActionsMenu"]') return menu;
  return selector.startsWith("#left-panel") ? trigger : menu;
};
const leave = { type: "pointerout", pointerType: "mouse", relatedTarget: outside };
const settleMenu = () => new Promise((resolve) => setTimeout(resolve, 220));
store.menu = "search";
store.menuTrigger = trigger;
store.menuPointer(leave);
await settleMenu();
assert.equal(store.menu, "search", "moving the pointer away must not close a search being typed");
store.menu = "options";
store.menuTrigger = trigger;
store.menuPointer(leave);
store.menuPointer({ type: "pointerover", pointerType: "mouse", target: menu });
await settleMenu();
assert.equal(store.menu, "options", "crossing the gap into a menu cancels dismissal");
store.menuPointer(leave);
await settleMenu();
assert.equal(store.menu, "", "leaving both the header and menu dismisses it");
store.menu = "project";
store.menuTrigger = trigger;
store.menuPointer({ ...leave, pointerType: "touch" });
await settleMenu();
assert.equal(store.menu, "project", "touch gestures do not dismiss menus through hover cleanup");
store.menuFocus({ target: menu });
store.menuScroll({ target: menu });
assert.equal(store.menu, "project", "focus and scrolling inside a menu remain usable");
store.menuFocus({ target: outside });
assert.equal(store.menu, "", "moving keyboard focus outside dismisses the menu");
sidebar.rowMenuOpenId = "chat:child";
store.menuFocus({ target: menu });
assert.equal(sidebar.rowMenuOpenId, "chat:child", "a community menu sharing core styles must not capture the chat menu's focus scope");
store.menuPointer(leave);
await settleMenu();
assert.equal(sidebar.rowMenuOpenId, "", "parallel-worker menus use the same dismissal scope");
sidebar.rowMenuOpenId = "chat:a";
store.menuPointer(leave);
sidebar.rowMenuOpenId = "chat:b";
await settleMenu();
assert.equal(sidebar.rowMenuOpenId, "chat:b", "a stale timer cannot close another row's menu");
store.menuScroll({ target: outside });
assert.equal(sidebar.rowMenuOpenId, "chat:b", "scrolling unrelated content does not close the menu");
store.menuScroll({ target: { contains: (node) => node === owner } });
assert.equal(sidebar.rowMenuOpenId, "", "scrolling the list closes an unanchored row menu");
store.menu = "options";
store.menuTrigger = trigger;
store.menuPointer(leave);
store.dismissMenus();
await settleMenu();
assert.equal(store.menu, "", "component cleanup cancels pending dismissal");
let savedConfig = {};
globalThis.__folderApi = async (_url, data) => {
  if (data.action === "save_config") savedConfig = JSON.parse(JSON.stringify(data.settings));
  return { ok: true, data: JSON.parse(JSON.stringify(savedConfig)) };
};
for (const filters of [
  { project_filter: "alpha", status_filter: "idle", activity_filter: "7" },
  { project_filter: "", status_filter: "running", activity_filter: "30" },
]) {
  store.menu = "options";
  await store.setConfig(filters);
  assert.equal(store.menu, "options", "saving a filter keeps the other filters accessible");
  await store.setConfig({ folder_view: false, sort_by: "recent" });
  assert.equal(store.menu, "", "view/sort changes retain their existing dismissal behavior");
  store.config = {};
  await store.loadConfig();
  for (const [key, value] of Object.entries(filters)) assert.equal(store.config[key], value, `${key} survives saving view/sort and reloading`);
  assert.equal(store.config.folder_view, false);
  assert.equal(store.config.sort_by, "recent");
}
savedConfig = { project_filter: null, status_filter: "invalid", activity_filter: "-1" };
await store.loadConfig();
assert.equal(store.config.project_filter, "*");
assert.equal(store.config.status_filter, "all");
assert.equal(store.config.activity_filter, "all");
savedConfig = {};
await store.loadConfig();
assert.equal(store.config.project_filter, "*");
assert.equal(store.config.status_filter, "all");
assert.equal(store.config.activity_filter, "all");

const unchangedConfig = store.config;
await store.loadConfig();
assert.equal(store.config, unchangedConfig, "an unchanged focus refresh retains config identity");
const savedOrder = JSON.parse(JSON.stringify(store.order));
globalThis.__folderApi = async () => ({ order: JSON.parse(JSON.stringify(savedOrder)) });
const unchangedOrder = store.order;
await store.loadOrder();
assert.equal(store.order, unchangedOrder, "an unchanged focus refresh retains ordering identity");
savedOrder.chat.push("new-chat");
await store.loadOrder();
assert.notEqual(store.order, unchangedOrder, "changed ordering is still applied");

const loudError = console.error;
console.error = () => {};
globalThis.__folderApi = async () => { throw new TypeError("Failed to fetch"); };
await Promise.all([store.loadConfig(), store.loadOrder()]);
console.error = loudError;
assert.equal(store.config, unchangedConfig, "a failed background refresh keeps the config and shows no toast");

const originalContexts = chats.contexts;
let parentReads = 0;
chats.contexts = Array.from({ length: 600 }, (_, index) => ({
  id: `row-${index}`, created_at: "2026-01-01",
  get parent_context_id() {
    parentReads++;
    return index % 2 ? `row-${index - 1}` : null;
  },
}));
store.config = { ...store.config, sort_by: "created", status_filter: "all", activity_filter: "all", project_filter: "*" };
const largeSections = store.sections("chat");
assert.equal(largeSections.flatMap((group) => group.rows).length, 300);
assert.ok(parentReads <= chats.contexts.length * 6, "a grouping pass must index parents once, not scan every chat for each family");
chats.contexts[0].last_message = "2026-10-06";
assert.equal(store.sections("chat", largeSections), largeSections, "metadata updates retain unchanged rendered sections");
chats.contexts[2].last_message = "2026-10-07";
store.config.sort_by = "recent";
const reorderedSections = store.sections("chat", largeSections);
assert.notEqual(reorderedSections, largeSections, "changed row order must reach the rendered sections");
assert.equal(reorderedSections.find((group) => group.id === "").rows[0].id, "row-2");
store.config.sort_by = "created";
const originalTitle = projects.projectList[0].title;
projects.projectList[0].title = "Updated project";
const renamedSections = store.sections("chat", largeSections);
assert.notEqual(renamedSections, largeSections, "changed folder metadata must reach the rendered sections");
assert.equal(renamedSections.find((group) => group.id === "alpha").title, "Updated project");
projects.projectList[0].title = originalTitle;
const originalRow = chats.contexts[0];
chats.contexts[0] = { ...originalRow };
assert.notEqual(store.sections("chat", largeSections), largeSections, "equal row values cannot retain stale object references");
chats.contexts[0] = originalRow;
chats.contexts[0].project = { name: "new-project" };
assert.notEqual(store.sections("chat", largeSections), largeSections, "project moves rebuild the affected sections");
chats.contexts[0].project = null;
store.config.status_filter = "idle";
parentReads = 0;
assert.equal(store.roots("chat").length, 300);
assert.ok(parentReads <= chats.contexts.length * 6, "filters must share the parent index across families");
chats.contexts = originalContexts;
store.config.status_filter = "all";
const grandchild = { id: "grandchild", parent_context_id: "child" };
contexts.push(grandchild);
assert.deepEqual(store.family(contexts[0], "chat").map((row) => row.id), ["a", "child", "grandchild"]);
grandchild.parent_context_id = "c";
assert.deepEqual(store.family(contexts[0], "chat").map((row) => row.id), ["a", "child"], "reparenting cannot reuse a stale index");
contexts[3].parent_context_id = "grandchild";
grandchild.parent_context_id = "child";
assert.deepEqual(store.family(contexts[3], "chat").map((row) => row.id), ["child", "grandchild"], "malformed cycles remain bounded");
contexts[3].parent_context_id = "a";
contexts.pop();

const projectSource = await readFile(new URL("../../../webui/components/projects/projects-store.js", import.meta.url), "utf8");
let projectResponse = [{ name: "example", title: "Example" }];
const projectStore = new Function("api", projectSource.slice(projectSource.indexOf("const model ="), projectSource.indexOf("// convert it to alpine store")) + "\nreturn model;")({
  callJsonApi: async () => ({ data: JSON.parse(JSON.stringify(projectResponse)) }),
});
await projectStore.loadProjectsList();
const unchangedProjects = projectStore.projectList;
await projectStore.loadProjectsList();
assert.equal(projectStore.projectList, unchangedProjects, "an unchanged focus refresh retains the project list");
projectResponse[0].title = "Renamed";
await projectStore.loadProjectsList();
assert.notEqual(projectStore.projectList, unchangedProjects);
assert.equal(projectStore.projectList[0].title, "Renamed", "project edits remain visible after refresh");

const refresh = store.refresh;
store.refresh = async () => {};
localStorage.getItem = () => null;
globalThis.window = { addEventListener() {} };
await store.init();
assert.equal(sidebar.hasListView("chat"), false, "another plugin importing the folders store cannot hide the core chats list");
assert.equal(sidebar.hasListView("task"), false, "another plugin importing the folders store cannot hide the core tasks list");
const roots = contexts.filter((row) => !row.parent_context_id);
store.config.project_filter = "missing-project";
for (const kind of ["chat", "task"]) {
  const rows = kind === "chat" ? roots : tasks.tasks;
  sidebar.registerRowListExtension(kind, "other-plugin", { sort: (items) => [...items].reverse() });
  const fallback = sidebar.sortRows(kind, rows);
  store.mountList(kind);
  assert.equal(sidebar.hasListView(kind), true, "a mounted folders component owns its list view");
  assert.deepEqual(sidebar.sortRows(kind, rows), [], "mounted folder filters still apply");
  store.unmountList(kind);
  assert.equal(sidebar.hasListView(kind), false, "unmounting folders restores the core list");
  assert.deepEqual(sidebar.sortRows(kind, rows), fallback, "unmounting removes folder filters while retaining other plugins' sorting");
  store.mountList(kind);
  assert.equal(sidebar.hasListView(kind), true, "remounting restores the saved folder view");
  assert.equal(store.config.project_filter, "missing-project", "unmounting preserves saved preferences");
  store.unmountList(kind);
  sidebar.unregisterRowListExtension(kind, "other-plugin");
  const extension = await readFile(new URL(`../extensions/webui/sidebar-${kind === "chat" ? "chats" : "tasks"}-list-view/folders.html`, import.meta.url), "utf8");
  assert.ok(extension.includes(`x-create="$store.sidebarFolders.mountList('${kind}')"`));
  assert.ok(extension.includes(`x-destroy="$store.sidebarFolders.unmountList('${kind}')"`));
}
store.refresh = refresh;
{
  // Task 3: Frontend archive state, filtering, Folders & Flat sections, mutations, and identity
  const storage = new Map();
  localStorage.getItem = (key) => storage.get(key) ?? null;
  localStorage.setItem = (key, value) => storage.set(key, String(value));

  const archiveErrors = [];
  const prevReport = store.report;
  store.report = (error) => archiveErrors.push(error.message);

  // Restore clean contexts and pins state
  contexts[0].project = contexts[3].project = { name: "alpha", color: "#ff0000" };
  contexts[1].project = { name: "alpha", color: "#ff0000" };
  contexts[2].project = null;
  contexts[3].running = false;
  contexts[3].paused = false;
  pins.chat.clear();
  pins.project.clear();
  const pinStoreObj = globalThis.__foldersTest.pins;
  pinStoreObj.pins = { chat: {}, task: {}, project: {} };

  const selectedLog = [];
  let deselectedCount = 0;
  chats.selected = "a";
  chats.selectChat = async (id) => { chats.selected = id; selectedLog.push(id); };
  chats.deselectChat = () => { chats.selected = ""; deselectedCount++; };
  const killedIds = [];
  chats.killChat = async (id) => {
    killedIds.push(id);
    const remove = new Set([id, ...chats.contexts.filter((c) => c.parent_context_id === id).map((c) => c.id)]);
    chats.contexts = chats.contexts.filter((c) => !remove.has(c.id));
  };

  store.config = {
    ...store.config,
    folder_view: true,
    sort_by: "created",
    project_filter: "*",
    status_filter: "all",
    activity_filter: "all",
    search_mode: "standard",
  };
  store.clearSearch();

  // 1. loadArchived(): loads map, preserves identity when unchanged, quiet on failure
  let serverArchived = { a: 1700000001, child: 1700000001 };
  const archiveCalls = [];
  globalThis.__folderApi = async (url, data) => {
    archiveCalls.push([url, data]);
    if (url.endsWith("/archive")) {
      if (data.action === "get") return { ok: true, archived: { ...serverArchived } };
      if (data.action === "archive") {
        if (data.context_id === "fail") throw new Error("cannot archive running chat");
        serverArchived[data.context_id] = 1700000010;
        const familyIds = data.context_id === "a" ? ["a", "child"] : [data.context_id];
        for (const id of familyIds) serverArchived[id] = 1700000010;
        const unpinned = familyIds.filter((id) => Object.prototype.hasOwnProperty.call(pinStoreObj.pins.chat, id));
        return { ok: true, archived_ids: familyIds, unpinned_ids: unpinned, archived: { ...serverArchived } };
      }
      if (data.action === "unarchive") {
        if (data.context_id === "fail") throw new Error("cannot restore chat");
        const familyIds = data.context_id === "a" ? ["a", "child"] : [data.context_id];
        for (const id of familyIds) delete serverArchived[id];
        return { ok: true, unarchived_ids: familyIds, archived: { ...serverArchived } };
      }
    }
    return { ok: true, order: store.order };
  };

  await store.loadArchived();
  assert.deepEqual(store.archived, { a: 1700000001, child: 1700000001 });
  assert.equal(store.isArchived("a"), true);
  assert.equal(store.isArchived("b"), false);
  assert.equal(store.hasArchivedChats(), true);

  const unchangedArchived = store.archived;
  await store.loadArchived();
  assert.equal(store.archived, unchangedArchived, "unchanged loadArchived preserves object identity");

  // Quiet background failure on loadArchived
  const prevConsoleError = console.error;
  let consoleErrors = 0;
  console.error = () => { consoleErrors++; };
  const prevApi = globalThis.__folderApi;
  globalThis.__folderApi = async () => { throw new TypeError("Failed to fetch"); };
  await store.loadArchived();
  console.error = prevConsoleError;
  globalThis.__folderApi = prevApi;
  assert.equal(store.archived, unchangedArchived, "failed loadArchived preserves existing state");
  assert.equal(consoleErrors, 1, "failed loadArchived logs to console.error");
  assert.equal(archiveErrors.length, 0, "failed loadArchived does not toast");

  // 2. Filtering: archived root chats excluded from active lists; children still pass sortRows
  assert.deepEqual(chats.topLevelContexts().map((row) => row.id), ["b", "c"], "archived root chats excluded from topLevelContexts");
  assert.deepEqual(store.sortRows("chat", [contexts[3]]).map((row) => row.id), ["child"], "nested children of archived chats still pass sortRows");
  assert.deepEqual(store.archivedRows().map((row) => row.id), ["a"]);
  assert.deepEqual(store.archivedRows("alpha").map((row) => row.id), ["a"]);
  assert.deepEqual(store.archivedRows("beta").map((row) => row.id), []);
  assert.deepEqual(store.archivedRows("").map((row) => row.id), []);

  // Folders view exposes archivedRows per group
  const alphaGroup = store.groups("chat").find((g) => g.id === "alpha");
  assert.deepEqual(alphaGroup.rows.map((row) => row.id), ["b"]);
  assert.deepEqual(alphaGroup.archivedRows.map((row) => row.id), ["a"]);
  const betaGroup = store.groups("chat").find((g) => g.id === "beta");
  assert.deepEqual(betaGroup.archivedRows, []);

  // Filters apply to archivedRows
  store.config.project_filter = "beta";
  assert.deepEqual(store.archivedRows(), []);
  assert.equal(store.hasArchivedChats(), false, "hasArchivedChats respects active filters");
  store.config.project_filter = "*";

  // 3. Flat mode: hasView activates when archived chats exist, falls back when none
  store.config.folder_view = false;
  store.mountList("chat");
  store.mountList("task");
  assert.equal(sidebar.hasListView("chat"), true, "Flat mode activates custom view when archived chats exist");
  assert.equal(sidebar.hasListView("task"), false, "Flat mode tasks stay on core list");

  const flatSections = store.sections("chat", null, true);
  assert.equal(flatSections.length, 2, "Flat mode returns active section + archived section");
  assert.equal(flatSections[0].flat, true);
  assert.equal(Boolean(flatSections[0].pinned), false);
  assert.deepEqual(flatSections[0].rows.map((row) => row.id), ["b", "c"]);
  assert.equal(flatSections[1].archivedSection, true);
  assert.deepEqual(flatSections[1].rows.map((row) => row.id), ["a"]);

  // Identity preservation in Flat mode and Folders view
  assert.equal(store.sections("chat", flatSections, true), flatSections, "Flat mode sections() preserves identity when unchanged");
  store.config.folder_view = true;
  const folderSections = store.sections("chat", null, true);
  assert.equal(store.sections("chat", folderSections, true), folderSections, "Folder sections() preserves identity when archivedRows unchanged");

  // 4. Expansion state defaults to collapsed and persists in localStorage
  assert.equal(store.isArchiveOpen("alpha"), false);
  assert.equal(store.isArchiveOpen(null), false);
  assert.equal(store.isArchiveOpen("flat"), false);
  store.toggleArchive("alpha");
  assert.equal(store.isArchiveOpen("alpha"), true);
  assert.equal(store.isArchiveOpen(null), false);
  store.toggleArchive(null);
  assert.equal(store.isArchiveOpen(null), true);
  assert.equal(store.isArchiveOpen("flat"), false, "flat key does not collide with a project named 'flat'");
  assert.ok(storage.has("sidebarFoldersArchiveExpanded"));
  store.toggleArchive("alpha");
  store.toggleArchive(null);

  // 5. unarchiveChat restores chat to active list and Flat mode falls back when 0 archived
  await store.unarchiveChat("a");
  assert.equal(store.isArchived("a"), false);
  assert.equal(store.hasArchivedChats(), false);
  assert.deepEqual(store.groups("chat").find((g) => g.id === "alpha").rows.map((row) => row.id), ["b", "a"]);
  store.config.folder_view = false;
  assert.equal(sidebar.hasListView("chat"), false, "Flat mode falls back to core list when 0 chats are archived");
  store.config.folder_view = true;

  // 6. archiveChat syncs unpinned_ids and switches selection away from archived family
  pinStoreObj.pins.chat = { a: 100, b: 200 };
  chats.selected = "child";
  selectedLog.length = 0;
  await store.archiveChat("a");
  assert.equal(store.isArchived("a"), true);
  assert.equal(store.isArchived("child"), true);
  assert.equal(Object.prototype.hasOwnProperty.call(pinStoreObj.pins.chat, "a"), false, "archived chat removed from pinToTop store");
  assert.equal(Object.prototype.hasOwnProperty.call(pinStoreObj.pins.chat, "b"), true, "other pinned chats stay pinned");
  assert.equal(selectedLog.length, 1, "archiving family of selected descendant switches selection");
  assert.equal(chats.selected, "b", "fallback selects an active non-archived chat");

  // Archiving all remaining active chats deselects
  chats.selected = "b";
  await store.archiveChat("b");
  assert.equal(chats.selected, "c");
  await store.archiveChat("c");
  assert.equal(deselectedCount, 1, "deselects when no active chats remain");
  assert.equal(chats.selected, "");

  // Failed user actions report toast
  await store.archiveChat("fail");
  await store.unarchiveChat("fail");
  assert.deepEqual(archiveErrors, ["cannot archive running chat", "cannot restore chat"]);

  // 7. deleteArchivedChat calls killChat and cleans local archived map
  const savedContextsRef = chats.contexts;
  chats.contexts = [...savedContextsRef];
  await store.deleteArchivedChat("a");
  assert.deepEqual(killedIds, ["a"]);
  assert.equal(store.isArchived("a"), false);
  assert.equal(store.isArchived("child"), false);
  assert.equal(store.isArchived("b"), true);
  chats.contexts = savedContextsRef;

  store.unmountList("chat");
  store.unmountList("task");
  store.archived = {};
  store.report = prevReport;
}

{
  // Task 4: Per-chat archive menu, Archived (N) UI contract, and drag-to-archive
  const archiveMenu = await readFile(new URL("../extensions/webui/sidebar-row-actions-menu/archive-chat.html", import.meta.url), "utf8");
  const folderList = await readFile(new URL("../webui/folder-list.html", import.meta.url), "utf8");

  assert.ok(archiveMenu.includes("rowMenuKind === 'chat'"), "archive menu item is hidden for tasks");
  assert.ok(archiveMenu.includes("'Restore chat' : 'Archive chat'"), "archive menu toggles between Archive chat and Restore chat");
  assert.ok(archiveMenu.includes("toggleArchiveFromMenu"), "archive menu delegates to store toggleArchiveFromMenu");
  assert.ok(archiveMenu.includes("rowMenuClose()"), "archive menu closes row menu after click");

  assert.ok(folderList.includes("hasArchivedChats()"), "folder-list activates in Flat mode when archived chats exist");
  assert.ok(folderList.includes("Archived (${"), "folder-list renders Archived (N) label");
  assert.ok(folderList.includes("unarchiveChat(item.id)"), "archived rows provide one-click Restore");
  assert.ok(folderList.includes("$confirmClick($event, () => $store.sidebarFolders.deleteArchivedChat(item.id))"), "archived rows guard Delete with $confirmClick");
  assert.ok(folderList.includes("dragOverArchive($event, group.id)"), "Folders view wires drag-to-archive on project sub-row");
  assert.ok(folderList.includes("dragOverArchive($event, null)"), "Flat mode wires drag-to-archive on flat archive section");

  // Menu helper behavior
  let serverArchived = {};
  globalThis.__folderApi = async (url, data) => {
    if (url.endsWith("/archive")) {
      if (data.action === "archive") {
        serverArchived[data.context_id] = 1700000020;
        return { ok: true, archived_ids: [data.context_id], unpinned_ids: [], archived: { ...serverArchived } };
      }
      if (data.action === "unarchive") {
        delete serverArchived[data.context_id];
        return { ok: true, unarchived_ids: [data.context_id], archived: { ...serverArchived } };
      }
    }
    return { ok: true, order: store.order };
  };

  store.archived = {};
  assert.equal(store.chatIdFromMenu("chat:b"), "b");
  assert.equal(store.chatIdFromMenu("task:task"), "");
  assert.equal(store.isMenuItemArchived("chat:b"), false);
  await store.toggleArchiveFromMenu("chat:b");
  assert.equal(store.isArchived("b"), true, "toggleArchiveFromMenu archives an active chat");
  assert.equal(store.isMenuItemArchived("chat:b"), true);
  await store.toggleArchiveFromMenu("chat:b");
  assert.equal(store.isArchived("b"), false, "toggleArchiveFromMenu restores an archived chat");
  await store.toggleArchiveFromMenu("task:task");
  assert.equal(store.isArchived("task"), false, "toggleArchiveFromMenu ignores tasks");

  // Drag-to-archive behavior
  contexts[0].project = { name: "alpha" };
  contexts[1].project = { name: "alpha" };
  let dropPrevented = false;
  let dropStopped = false;
  const makeDragEvent = () => {
    dropPrevented = false;
    dropStopped = false;
    return {
      preventDefault() { dropPrevented = true; },
      stopPropagation() { dropStopped = true; },
      target: { closest: () => null },
      dataTransfer: { dropEffect: "" },
    };
  };

  // Same-project drag onto Folders Archived (N) sub-row succeeds
  store.drag = { kind: "chat", id: "b", project: "alpha", pinned: false };
  const sameProjectEvent = makeDragEvent();
  store.dragOverArchive(sameProjectEvent, "alpha");
  assert.equal(dropPrevented, true, "same-project dragOverArchive accepts drop");
  assert.equal(sameProjectEvent.dataTransfer.dropEffect, "move");
  assert.equal(store.archiveDropClass("alpha"), "folder-drop-inside");
  assert.equal(store.archiveDropClass("beta"), "");
  await store.dropArchive(makeDragEvent(), "alpha");
  assert.equal(store.isArchived("b"), true, "dropArchive archives chat family");
  assert.equal(store.drag, null, "dropArchive clears drag state");
  assert.equal(store.dropTarget, null, "dropArchive clears dropTarget");

  // Cross-project drag onto another folder's Archived (N) sub-row is rejected
  store.drag = { kind: "chat", id: "a", project: "alpha", pinned: false };
  const crossProjectEvent = makeDragEvent();
  store.dragOverArchive(crossProjectEvent, "beta");
  assert.equal(dropPrevented, false, "cross-project dragOverArchive rejects drop");
  assert.equal(crossProjectEvent.dataTransfer.dropEffect, "none");
  assert.equal(store.dropTarget, null);
  await store.dropArchive(makeDragEvent(), "beta");
  assert.equal(store.isArchived("a"), false, "cross-project dropArchive does not archive");

  // Flat-mode Archived (N) section (project === null) accepts any active chat
  const flatEvent = makeDragEvent();
  store.dragOverArchive(flatEvent, null);
  assert.equal(dropPrevented, true, "Flat-mode dragOverArchive accepts any active chat");
  assert.equal(store.archiveDropClass(null), "folder-drop-inside");
  await store.dropArchive(makeDragEvent(), null);
  assert.equal(store.isArchived("a"), true, "Flat-mode dropArchive archives chat");

  // Already-archived chat, tasks, and projects are rejected
  for (const drag of [
    { kind: "chat", id: "a", project: "alpha", pinned: false },
    { kind: "task", id: "task", project: "alpha", pinned: false },
    { kind: "project", id: "alpha", project: "", pinned: false },
  ]) {
    store.drag = drag;
    const rejectedEvent = makeDragEvent();
    store.dragOverArchive(rejectedEvent, null);
    assert.equal(dropPrevented, false, `dragOverArchive rejects ${drag.kind} (${drag.id})`);
    assert.equal(store.dropTarget, null);
  }
  store.endDrag();
  store.archived = {};
}

{
  // Task 5: Manual bulk selection & automatic idle bulk archiving
  const options = await readFile(new URL("../extensions/webui/chats-header-controls/options.html", import.meta.url), "utf8");
  const folderList = await readFile(new URL("../webui/folder-list.html", import.meta.url), "utf8");

  assert.ok(options.includes("Select chats to archive"), "folder menu includes Select chats to archive");
  assert.ok(options.includes("startBulkSelect($store.sidebarFolders.menuProject)"), "folder menu wires startBulkSelect");
  assert.ok(options.includes("Archive idle (&gt; 10d)") || options.includes("Archive idle (> 10d)"), "folder menu includes Archive idle (> 10d)");
  assert.ok(options.includes("Archive idle (&gt; 30d)") || options.includes("Archive idle (> 30d)"), "folder menu includes Archive idle (> 30d)");
  assert.ok(options.includes("$confirmClick($event, () => $store.sidebarFolders.archiveIdle($store.sidebarFolders.menuProject, 10))"), "10d idle archive is guarded by $confirmClick");
  assert.ok(options.includes("$confirmClick($event, () => $store.sidebarFolders.archiveIdle($store.sidebarFolders.menuProject, 30))"), "30d idle archive is guarded by $confirmClick");

  assert.ok(folderList.includes("isBulkProject(group.id)"), "folder-list checks isBulkProject for bulk UI");
  assert.ok(folderList.includes("selectAllBulk()"), "folder-list renders Select all action");
  assert.ok(folderList.includes("archiveSelected()"), "folder-list renders Archive selected action");
  assert.ok(folderList.includes("cancelBulkSelect()"), "folder-list renders Cancel action");
  assert.ok(folderList.includes("toggleBulkItem(item.id)"), "folder-list renders per-row checkboxes");

  const notices = [];
  const prevNotify = store.notify;
  const prevReport = store.report;
  store.notify = (type, message) => notices.push([type, message]);
  store.report = (error) => notices.push(["error", error?.message || String(error)]);

  const pinStoreObj = globalThis.__foldersTest.pins;
  pinStoreObj.pins = { chat: { a: 100, b: 200 } };
  let deselected = 0;
  chats.selected = "b";
  chats.selectChat = async (id) => { chats.selected = id; };
  chats.deselectChat = () => { deselected++; chats.selected = ""; };

  let serverArchived = {};
  const bulkCalls = [];
  globalThis.__folderApi = async (url, data) => {
    bulkCalls.push([url, data]);
    if (url.endsWith("/archive")) {
      if (data.action === "archive_bulk") {
        const archivedIds = [];
        const skippedIds = [];
        for (const id of data.context_ids) {
          if (id === "a") {
            skippedIds.push("a");
            continue;
          }
          serverArchived[id] = 1700000100;
          archivedIds.push(id);
        }
        const unpinned = archivedIds.filter((id) => Object.prototype.hasOwnProperty.call(pinStoreObj.pins.chat, id));
        return { ok: true, archived_ids: archivedIds, archived_root_count: archivedIds.length, skipped_ids: skippedIds, unpinned_ids: unpinned, archived: { ...serverArchived } };
      }
      if (data.action === "archive_idle") {
        if (data.project_name === "beta") {
          return { ok: true, archived_ids: [], archived_root_count: 0, skipped_ids: [], unpinned_ids: [], archived: { ...serverArchived } };
        }
        if (data.project_name === "") {
          serverArchived.c = 1700000200;
          return { ok: true, archived_ids: ["c"], archived_root_count: 1, skipped_ids: [], unpinned_ids: [], archived: { ...serverArchived } };
        }
        serverArchived.a = 1700000200;
        serverArchived.child = 1700000200;
        serverArchived.worker_hidden = 1700000200;
        return { ok: true, archived_ids: ["a", "child", "worker_hidden"], archived_root_count: 1, skipped_ids: [], unpinned_ids: ["a"], archived: { ...serverArchived } };
      }
    }
    return { ok: true, order: store.order };
  };

  store.archived = {};
  store.config = { ...store.config, folder_view: true, project_filter: "*", status_filter: "all", activity_filter: "all" };
  store.collapsed = { "chat:alpha": true };
  assert.equal(store.isOpen("chat", "alpha"), false);

  // Step 1: startBulkSelect expands collapsed folder and enters selection mode
  store.startBulkSelect("alpha");
  assert.equal(store.isOpen("chat", "alpha"), true, "startBulkSelect expands collapsed folder");
  assert.equal(store.isBulkProject("alpha"), true);
  assert.equal(store.isBulkProject(""), false);
  assert.equal(store.bulkSelectedCount, 0);

  // Toggle individual items and Select all
  store.toggleBulkItem("b");
  assert.equal(store.isBulkSelected("b"), true);
  assert.equal(store.bulkSelectedCount, 1);
  store.toggleBulkItem("b");
  assert.equal(store.isBulkSelected("b"), false);
  assert.equal(store.bulkSelectedCount, 0);

  store.selectAllBulk();
  assert.equal(store.isBulkSelected("a"), true);
  assert.equal(store.isBulkSelected("b"), true);
  assert.equal(store.isBulkSelected("c"), false, "selectAllBulk only selects active roots in the target folder");
  assert.equal(store.bulkSelectedCount, 2);

  // Step 2: archiveSelected archives eligible, reports skipped, unpins, switches selection, exits mode
  await store.archiveSelected();
  assert.equal(store.isBulkProject("alpha"), false, "archiveSelected exits bulk selection mode");
  assert.equal(store.bulkSelectedCount, 0);
  assert.equal(store.isArchived("b"), true);
  assert.equal(store.isArchived("a"), false);
  assert.equal(Object.prototype.hasOwnProperty.call(pinStoreObj.pins.chat, "b"), false, "bulk archive unpins archived chat");
  assert.equal(chats.selected, "c", "bulk archive switches selection away from archived chat");
  assert.equal(bulkCalls.at(-1)[1].action, "archive_bulk");
  assert.ok(notices.at(-1)[1].includes("Archived 1 chat") && notices.at(-1)[1].includes("1"), "bulk archive toast summarizes archived and skipped counts");

  // No project ("") supports bulk selection and cancelBulkSelect
  store.startBulkSelect("");
  assert.equal(store.isBulkProject(""), true, "No project supports bulk selection mode");
  store.selectAllBulk();
  assert.equal(store.isBulkSelected("c"), true);
  store.cancelBulkSelect();
  assert.equal(store.isBulkProject(""), false);
  assert.equal(store.bulkSelectedCount, 0);

  // Idle archive: 0 archived shows "No idle chats to archive"
  notices.length = 0;
  await store.archiveIdle("beta", 10);
  assert.deepEqual(bulkCalls.at(-1)[1], { action: "archive_idle", project_name: "beta", days: 10 });
  assert.equal(notices.at(-1)[1], "No idle chats to archive");

  // Idle archive on named project archives family, unpins, switches selection, counts root chats
  notices.length = 0;
  chats.selected = "a";
  await store.archiveIdle("alpha", 30);
  assert.deepEqual(bulkCalls.at(-1)[1], { action: "archive_idle", project_name: "alpha", days: 30 });
  assert.equal(store.isArchived("a"), true);
  assert.equal(store.isArchived("child"), true);
  assert.equal(Object.prototype.hasOwnProperty.call(pinStoreObj.pins.chat, "a"), false, "idle archive unpins archived chat");
  assert.equal(chats.selected, "c", "idle archive switches selection away from archived family");
  assert.equal(notices.at(-1)[1], "Archived 1 idle chat");

  // Idle archive on No project ("") deselects when last active chat is archived
  notices.length = 0;
  await store.archiveIdle("", 10);
  assert.deepEqual(bulkCalls.at(-1)[1], { action: "archive_idle", project_name: "", days: 10 });
  assert.equal(store.isArchived("c"), true);
  assert.equal(deselected, 1);
  assert.equal(notices.at(-1)[1], "Archived 1 idle chat");

  // Regression: stale loadArchived() response cannot undo a newer archiveChat()
  let resolveStaleGet;
  globalThis.__folderApi = (url, data) => {
    if (url.endsWith("/archive") && data.action === "get") {
      return new Promise((resolve) => { resolveStaleGet = resolve; });
    }
    if (url.endsWith("/archive") && data.action === "archive") {
      return Promise.resolve({ ok: true, archived_ids: ["a"], unpinned_ids: [], archived: { a: 1700000999 } });
    }
    return Promise.resolve({ ok: true });
  };
  store.archived = {};
  const staleLoad = store.loadArchived();
  await store.archiveChat("a");
  assert.equal(store.isArchived("a"), true);
  resolveStaleGet({ ok: true, archived: {} });
  await staleLoad;
  assert.equal(store.isArchived("a"), true, "stale loadArchived response must not overwrite newer archive mutation");

  // Regression: selectAllBulk respects active search and archiveSelected sends project_name
  store.archived = {};
  store.config = { ...store.config, folder_view: true, project_filter: "*", status_filter: "all", activity_filter: "all" };
  store.searchQuery = "beta";
  store.searchedQuery = "beta";
  store.searchResults = { b: { id: "b", title: true, parts: [{ text: "b", match: true }] } };
  store.startBulkSelect("alpha");
  store.selectAllBulk();
  assert.deepEqual(Object.keys(store.bulkSelected), ["b"], "selectAllBulk only selects rows visible under active search");
  store.bulkSelected = { a: true, b: true };
  let capturedBulk = null;
  globalThis.__folderApi = async (url, data) => {
    if (url.endsWith("/archive") && data.action === "archive_bulk") {
      capturedBulk = data;
      return { ok: true, archived_ids: data.context_ids, archived_root_count: data.context_ids.length, skipped_ids: [], unpinned_ids: [], archived: { b: 1700001000 } };
    }
    return { ok: true };
  };
  await store.archiveSelected();
  assert.deepEqual(capturedBulk, { action: "archive_bulk", context_ids: ["b"], project_name: "alpha" }, "archiveSelected filters hidden IDs and sends project_name");
  store.clearSearch();

  // Regression: archived orphan chat is excluded from active list and included in archivedRows
  const orphan = { id: "orphan_1", name: "Orphan", parent_context_id: "missing_parent", project: { name: "alpha" } };
  chats.contexts.push(orphan);
  store.archived = { orphan_1: 1700001001 };
  assert.equal(store.sortRows("chat", chats.contexts).some((row) => row.id === "orphan_1"), false, "archived orphan is excluded from active list");
  assert.equal(store.archivedRows("alpha").some((row) => row.id === "orphan_1"), true, "archived orphan appears in archivedRows");
  chats.contexts.pop();

  // Regression: Flat mode with archived chats blocks cross-pin drag-drop
  store.archived = { a: 1700001002 };
  store.config.folder_view = false;
  pinStoreObj.pins = { chat: { b: 100 } };
  const flatSec = store.sections("chat", null, true)[0];
  assert.equal(flatSec.flat, true);
  store.drag = { kind: "chat", id: "b", project: "alpha", pinned: true };
  const fakeEl = { getBoundingClientRect: () => ({ top: 0, height: 40 }) };
  const crossPinTarget = store.findDropTarget({ clientY: 10 }, "chat", null, chats.contexts.find((r) => r.id === "c"), fakeEl, flatSec.rows, true);
  assert.equal(crossPinTarget, null, "flat mode blocks dropping pinned chat onto unpinned chat");
  store.endDrag();
  store.config.folder_view = true;
  pinStoreObj.pins = { chat: {} };

  // Regression: dragOverArchive ignores project drags without clearing dropTarget
  store.drag = { kind: "project", id: "alpha", project: "alpha", pinned: false };
  store.dropTarget = { kind: "chat", project: "beta", side: "before" };
  store.dragOverArchive({ dataTransfer: {}, preventDefault() {}, stopPropagation() {} }, "beta");
  assert.deepEqual(store.dropTarget, { kind: "chat", project: "beta", side: "before" }, "dragOverArchive leaves dropTarget intact for project drags");
  store.endDrag();

  store.archived = {};
  store.notify = prevNotify;
  store.report = prevReport;
}

console.log("Folder view grouping, sorting, pins, movement, selection, drop, menu-scope, and preference checks passed.");
