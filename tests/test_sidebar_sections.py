import base64
from pathlib import Path
import re
import shutil
import subprocess

import pytest
from aiohttp import web
from aiohttp.test_utils import TestServer

from browser_fixtures import chromium


PROJECT_ROOT = Path(__file__).resolve().parents[1]
SIDEBAR_STORE_JS = PROJECT_ROOT / "webui/components/sidebar/sidebar-store.js"
LEFT_SIDEBAR_HTML = PROJECT_ROOT / "webui/components/sidebar/left-sidebar.html"
CHATS_LIST_HTML = PROJECT_ROOT / "webui/components/sidebar/chats/chats-list.html"
TASKS_LIST_HTML = PROJECT_ROOT / "plugins/_scheduler/webui/sidebar/tasks-list.html"
PREFERENCES_PANEL_HTML = PROJECT_ROOT / "webui/components/sidebar/bottom/preferences/preferences-panel.html"
INDEX_CSS = PROJECT_ROOT / "webui/index.css"
HEADER_ICONS_HTML = PROJECT_ROOT / "webui/components/sidebar/top-section/header-icons.html"
SIDEBAR_BOTTOM_HTML = PROJECT_ROOT / "webui/components/sidebar/bottom/sidebar-bottom.html"
PLUGIN_CHATS_VIEW_HTML = PROJECT_ROOT / "plugins/_sidebar_folders/extensions/webui/sidebar-chats-list-view/folders.html"
SEARCH_HTML = PROJECT_ROOT / "plugins/_sidebar_folders/webui/search.html"

SIDEBAR_SECTIONS_REGRESSION_JS = """
globalThis.__landscape = false;
const storage = new Map();
globalThis.localStorage = {
  getItem: (key) => (storage.has(key) ? storage.get(key) : null),
  setItem: (key, value) => storage.set(key, String(value)),
  removeItem: (key) => storage.delete(key),
};
globalThis.window = {
  innerWidth: 1280,
  innerHeight: 800,
  addEventListener() {},
  removeEventListener() {},
  matchMedia: (query) => ({ matches: globalThis.__landscape && query === "(max-height: 600px) and (orientation: landscape)" }),
};
function makeElement() {
  const classes = new Set();
  const style = new Map();
  const element = {
    dataset: {},
    children: [],
    classList: {
      add: (name) => classes.add(name),
      remove: (name) => classes.delete(name),
      contains: (name) => classes.has(name),
      toggle: (name, force) => {
        const on = force === undefined ? !classes.has(name) : force;
        on ? classes.add(name) : classes.delete(name);
        return on;
      },
    },
    style: {
      setProperty: (name, value) => style.set(name, String(value)),
      removeProperty: (name) => style.delete(name),
    },
    getBoundingClientRect: () => ({ height: 120 }),
    querySelectorAll: () => [],
    closest: () => null,
    animate: () => ({ cancel() {}, finish() {}, onfinish: null, oncancel: null }),
    animations: [],
  };
  return element;
}
const { model } = await import(__MODULE_URL__);
function assert(condition, message) { if (!condition) throw new Error(message); }

// the first render follows the stored state without animating
model.sectionStates = { chats: true, tasks: false, chatActions: false, preferences: false };
const chats = makeElement();
model.syncSection("chats", chats);
assert(chats.classList.contains("show"), "an open section renders expanded");
const tasks = makeElement();
model.syncSection("tasks", tasks);
assert(!tasks.classList.contains("show"), "a folded section renders folded");

// desktop keeps every section independent
model.toggleSection("tasks");
assert(model.sectionStates.tasks === true && model.sectionStates.chats === true, "desktop keeps both sections open");
model.toggleSection("chats");
assert(model.sectionStates.chats === false, "the chats section folds");
model.toggleSection("chats");
assert(model.sectionStates.chats === true, "the chats section unfolds");

// a short landscape viewport keeps one section open
model.sectionStates = { chats: true, tasks: false, chatActions: false, preferences: false };
globalThis.__landscape = false;
model.enforceSingleSection();
assert(model.sectionStates.chats === true, "a tall viewport never folds a section on resize");
globalThis.__landscape = true;
model.toggleSection("tasks");
assert(model.sectionStates.tasks === true && model.sectionStates.chats === false, "opening tasks folds chats");
model.toggleSection("preferences");
assert(model.sectionStates.preferences === true && model.sectionStates.tasks === false, "opening preferences folds tasks");
assert(JSON.parse(storage.get("sidebarSections")).chats === false, "the folded sections are persisted");
model.sectionStates = { chats: true, tasks: true, chatActions: false, preferences: true };
model.enforceSingleSection();
assert(model.sectionStates.chats === true && !model.sectionStates.tasks && !model.sectionStates.preferences, "loading keeps the first open section only");

// the header menu accordion is not a sidebar section and never folds one
model.sectionStates = { chats: true, tasks: true, chatActions: false, preferences: false };
model.toggleSection("chatActions");
assert(model.sectionStates.chatActions === true, "the chat actions menu opens");
assert(model.sectionStates.chats === true && model.sectionStates.tasks === true, "opening the chat actions menu keeps the sections open");

// a sync after a toggle lands the stored state in the same call, with no transition gate
model.sectionStates = { chats: false, tasks: true, chatActions: false, preferences: false };
const late = makeElement();
model.syncSection("tasks", late);
assert(late.classList.contains("show"), "sync applies the open state");
model.toggleSection("tasks");
model.syncSection("tasks", late);
assert(!late.classList.contains("show"), "sync applies the folded state in the same call");

// init and resize wire the single-section rule to the viewport
storage.set("sidebarSections", JSON.stringify({ chats: true, tasks: true, chatActions: false, preferences: true }));
const resizeListeners = [];
globalThis.window.addEventListener = (name, handler) => { if (name === "resize") resizeListeners.push(handler); };
globalThis.window.removeEventListener = (name, handler) => {
  const index = resizeListeners.indexOf(handler);
  if (index !== -1) resizeListeners.splice(index, 1);
};
model._initialized = false;
model.init();
assert(model._initialized, "init runs once");
assert(model.sectionStates.chats === true && !model.sectionStates.tasks && !model.sectionStates.preferences, "init keeps only the first stored open section in short landscape");
assert(JSON.parse(storage.get("sidebarSections")).tasks === true, "a viewport fold never overwrites the stored layout");
globalThis.__landscape = false;
resizeListeners[0]();
assert(model.sectionStates.tasks === true && model.sectionStates.preferences === true, "leaving short landscape restores the stored sections");
globalThis.__landscape = true;
resizeListeners[0]();
model.sectionStates = { chats: false, tasks: true, chatActions: false, preferences: true };
globalThis.__landscape = false;
resizeListeners[0]();
assert(model.sectionStates.tasks === true && model.sectionStates.preferences === true, "a tall viewport resize never folds sections");
globalThis.__landscape = true;
model.sectionStates = { chats: false, tasks: true, chatActions: false, preferences: true };
resizeListeners[0]();
assert(model.sectionStates.tasks === true && !model.sectionStates.preferences, "a short landscape resize folds to the first open section");
model.destroy();
assert(resizeListeners.length === 0, "destroy removes the resize listener");
"""


def _rule(css: str, selector: str) -> str:
    start = css.find(f"{selector} {{")
    assert start != -1, f"missing rule for {selector}"
    return css[start : css.index("}", start)]


def _standalone_rule(css: str, selector: str) -> str:
    match = re.search(rf"^[ \t]*{re.escape(selector)} \{{", css, re.MULTILINE)
    assert match, f"missing standalone rule for {selector}"
    return css[match.start() : css.index("}", match.start())]


def _grouped_rule(css: str, selector: str) -> str:
    start = css.find(f"{selector},")
    assert start != -1, f"missing grouped rule for {selector}"
    return css[start : css.index("}", start)]


def _run_store_script(script: str) -> None:
    if not shutil.which("node"):
        pytest.skip("Node.js is required to execute the sidebar store regression.")

    source = SIDEBAR_STORE_JS.read_text(encoding="utf-8")
    import_line = 'import { createStore } from "/js/AlpineStore.js";'
    export_line = 'export const store = createStore("sidebar", model);'
    assert import_line in source
    assert export_line in source
    model_source = source.replace(import_line, "const createStore = (_name, model) => model;")
    model_source = model_source.replace(export_line, "export { model };")
    module_url = "data:text/javascript;base64," + base64.b64encode(
        model_source.encode("utf-8")
    ).decode("ascii")
    script = script.replace("__MODULE_URL__", repr(module_url))
    subprocess.run(["node", "--input-type=module"], input=script, text=True, check=True, timeout=30)


def test_sidebar_sections_fold_and_share_a_short_landscape_viewport() -> None:
    _run_store_script(SIDEBAR_SECTIONS_REGRESSION_JS)


def test_chats_header_folds_without_its_action_cluster() -> None:
    chats = CHATS_LIST_HTML.read_text(encoding="utf-8")
    index_css = INDEX_CSS.read_text(encoding="utf-8")

    assert 'class="section-header section-header-collapsible"' in chats
    # the whole chats header row toggles the section
    toggle = "if (!$event.target.closest('button, a, input, textarea, select, label, x-extension, .chats-header-actions')) $store.sidebar.toggleSection('chats')"
    assert chats.count(f'@click="{toggle}"') == 1
    # the action cluster and the gaps between its buttons never fold the section and keep the default cursor
    assert '<div class="chats-header-actions">' in chats
    assert "display: flex;" in _rule(chats, ".chats-header-actions")
    assert "cursor: default;" in _rule(chats, ".chats-header-actions")
    # the header is keyboard reachable without giving the new-chat button a toggle
    assert chats.count(f'@keydown.enter.self.prevent="$store.sidebar.toggleSection(\'chats\')"') == 1
    assert chats.count(f'@keydown.space.self.prevent="$store.sidebar.toggleSection(\'chats\')"') == 1
    assert "cursor: pointer;" in _rule(chats, ".chats-list-container .section-header-row")
    assert '<div class="collapse" id="chats-collapse" x-effect="$store.sidebar.syncSection(\'chats\', $el)">' in chats
    # the section header carries no data-bs-toggle: without a target the delegated handler only no-ops
    assert "data-bs-toggle=\"collapse\"" not in chats
    assert "x-effect=\"!$store.sidebar.isSectionOpen('chats') ? $el.classList.add('collapsed') : $el.classList.remove('collapsed')\"" in chats
    assert "display: none !important;" in _rule(index_css, ".collapse:not(.show)")

    # each default list evaluates its rows once through one effect, not once per row
    assert "x-effect=\"rows = $store.chats.topLevelContexts()\"" in chats
    assert "x-for=\"(context, contextIndex) in rows\"" in chats
    assert "hasRowDividerBefore('chat', context, contextIndex, rows)" in chats


def test_tasks_and_preferences_follow_the_shared_fold_store() -> None:
    sidebar = LEFT_SIDEBAR_HTML.read_text(encoding="utf-8")
    tasks = TASKS_LIST_HTML.read_text(encoding="utf-8")
    preferences = PREFERENCES_PANEL_HTML.read_text(encoding="utf-8")

    assert "x-effect=\"$store.sidebar.syncSection('tasks', $el)\"" in tasks
    assert "x-effect=\"$store.sidebar.syncSection('preferences', $el)\"" in preferences
    assert "getOrCreateInstance" not in SIDEBAR_STORE_JS.read_text(encoding="utf-8")

    # the store owns the fold class timing; a markup binding would flip it before the slide settles
    assert ":class=\"{ 'section-folded'" not in sidebar
    # the section headers carry no data-bs-toggle: without a target the delegated handler only no-ops
    assert "data-bs-toggle=\"collapse\"" not in tasks
    assert "data-bs-toggle=\"collapse\"" not in preferences

    # each default list evaluates its rows once through one effect, not once per row
    assert "x-effect=\"rows = $store.tasks.visibleTasks()\"" in tasks
    assert "x-for=\"(task, taskIndex) in rows\"" in tasks
    assert "hasRowDividerBefore('task', task, taskIndex, rows)" in tasks


def test_chat_search_stays_usable_while_chats_is_folded() -> None:
    chats = CHATS_LIST_HTML.read_text(encoding="utf-8")
    view = PLUGIN_CHATS_VIEW_HTML.read_text(encoding="utf-8")

    # the slot sits between the header row and the foldable list, so its content survives a fold
    slot = chats.index('<div id="sidebar-chats-search-slot"></div>')
    assert chats.index('<div class="section-header-row"') < slot < chats.index('id="chats-collapse"')
    # the plugin renders the search field in that slot instead of inside the foldable list
    assert '<template x-teleport="#sidebar-chats-search-slot">' in view
    assert view.index('<template x-teleport="#sidebar-chats-search-slot">') < view.index('/plugins/_sidebar_folders/webui/search.html')
    assert view.count('/plugins/_sidebar_folders/webui/search.html') == 1


def test_short_landscape_keeps_one_section_and_the_full_panel_height() -> None:
    sidebar = LEFT_SIDEBAR_HTML.read_text(encoding="utf-8")
    index_css = INDEX_CSS.read_text(encoding="utf-8")
    compact = sidebar[sidebar.index("@media (max-height: 600px) and (orientation: landscape)") :]

    assert "height: 100dvh;" in _rule(sidebar, "#left-panel")
    assert "justify-content: space-between;" not in _standalone_rule(sidebar, ".left-panel-top")
    assert "margin-top: auto;" not in _rule(sidebar, "#chats-section.section-folded")
    assert "margin-top: auto;" not in _rule(sidebar, "#extensions-section")
    assert "flex: 0 0 auto;" in _rule(sidebar, "#chats-section.section-folded")
    assert "min-height: 100%;" not in _rule(sidebar, "#chats-section.section-folded")
    assert "min-height: 100%;" in _rule(sidebar, "#chats-section:not(.section-folded)")
    # the landscape block must not re-introduce the full-height chats approach
    assert "#chats-section:not(.section-folded)" not in compact
    assert "#left-panel > .left-panel-top {" in compact
    assert "#left-panel > .left-panel-bottom {" in compact
    assert "min-height: min(370px, 100dvh) !important;" in index_css
    assert "min-height: 370px !important;" not in index_css
    # the brand logo stays visible in short landscape; only the top margin shrinks
    header = HEADER_ICONS_HTML.read_text(encoding="utf-8")
    assert "@media (max-height: 600px) and (orientation: landscape)" not in header
    assert "margin-top: 4.5rem;" in compact
    # the stacked header rhythm matches the tasks-to-preferences gap in short landscape
    assert "padding-top" not in _rule(compact, "#extensions-section")
    # with chats folded the tasks header keeps its height while the bottom panel scrolls
    assert "flex: 0 0 auto;" in _rule(compact, "#extensions-section")    # while every section is folded the top area keeps its content height
    assert "flex: 0 0 auto;" in _rule(compact, "#left-panel:has(#chats-section.section-folded):not(:has(.collapse.show)) > .left-panel-top")
    # a chats or tasks section open: the top area is bounded to the leftover so the open list scrolls inside
    assert "flex: 1 0 0%;" in _rule(compact, "#left-panel:has(#chats-section.section-folded):has(#chats-section .collapse.show, #extensions-section .collapse.show) > .left-panel-top")
    # the top area sizes to its content when chats is folded (the base flex: 1 basis-0 leftover sizing clipped it)
    assert "flex: 1 0 auto;" in _rule(compact, "#left-panel:has(#chats-section.section-folded) > .left-panel-top")
    assert "min-height: 3.5rem;" in _rule(compact, "#left-panel > .left-panel-bottom")
    assert "overflow-y: auto;" in _rule(compact, "#left-panel:has(#chats-section.section-folded)")
    # scroll containers hide their layout scrollbar so section widths and chevrons stay aligned
    assert "scrollbar-width: none;" in _rule(compact, "#left-panel > .left-panel-bottom")
    assert "scrollbar-width: none;" in _rule(compact, "#left-panel:has(#chats-section.section-folded)")
    # the version label ellipsizes instead of overflowing the narrow panel
    bottom_html = SIDEBAR_BOTTOM_HTML.read_text(encoding="utf-8")
    assert "text-overflow: ellipsis;" in _rule(bottom_html, "#a0version")
    # an open section takes the height the folded chats header releases, at every viewport
    grow = "#left-panel:has(#chats-section.section-folded) #extensions-section:has(.collapse.show)"
    assert "flex: 1 1 auto;" in _rule(sidebar, grow)
    assert "max-height: none;" in _rule(sidebar, grow)
    assert "#extensions-section:has(.collapse.show)" not in compact
    assert sidebar.index(grow) < sidebar.index("@media")
    assert "max-height: none;" in _rule(compact, "#extensions-section")


def test_sections_fold_at_once_and_keep_their_chevrons_in_one_column() -> None:
    sidebar = LEFT_SIDEBAR_HTML.read_text(encoding="utf-8")
    index_css = INDEX_CSS.read_text(encoding="utf-8")
    chats = CHATS_LIST_HTML.read_text(encoding="utf-8")
    tasks = TASKS_LIST_HTML.read_text(encoding="utf-8")
    preferences = PREFERENCES_PANEL_HTML.read_text(encoding="utf-8")

    # no sidebar surface keeps bootstrap collapsing overrides; the fold is a single class change
    assert ".collapsing" not in sidebar
    assert ".collapsing" not in preferences
    assert "x-effect=\"$store.sidebar.syncSection('tasks', $el)\"" in tasks
    assert "data-bs-toggle=\"collapse\"" not in tasks

    # the chevron rotation follows the header's collapsed class instead of bootstrap's data-bs-toggle
    arrow = _grouped_rule(index_css, ".section-header-collapsible .arrow-icon")
    assert "transform: rotate(90deg);" in arrow
    folded_arrow = _grouped_rule(index_css, ".section-header-collapsible.collapsed .arrow-icon")
    assert "transform: rotate(0deg);" in folded_arrow

    # the chevrons are shared icons in the colour, size and column of the header actions
    for markup in (chats, tasks, preferences):
        assert '<x-icon class="arrow-icon" name="chevron_right"></x-icon>' in markup
    assert "color: var(--color-primary);" in arrow
    assert "font-size: 1.125rem;" in arrow
    assert "margin-right: var(--spacing-xs);" in arrow

    # the Chats chevron closes its header row after the header actions
    assert "padding-right: calc(1.75rem + var(--spacing-xs));" in _rule(chats, ".chats-list-container .section-header-row")
    arrow = _rule(chats, ".chats-list-container .section-header-row .arrow-icon")
    assert "position: absolute;" in arrow
    assert "right: 0;" in arrow

    # a task row carries its status line under the title, so its expand control follows the title
    task_arrow = _rule(tasks, ".tasks-config-list .task-container > .chat-expand-btn")
    assert "top: 0;" in task_arrow
    assert "transform: none;" in task_arrow


FOLD_ANIMATION_REGRESSION_JS = """
globalThis.__landscape = false;
globalThis.__reduced = false;
const storage = new Map();
globalThis.localStorage = {
  getItem: (key) => (storage.has(key) ? storage.get(key) : null),
  setItem: (key, value) => storage.set(key, String(value)),
  removeItem: (key) => storage.delete(key),
};
globalThis.window = {
  innerWidth: 1280,
  innerHeight: 800,
  addEventListener(name, handler) { if (name === "resize") globalThis.__resize = handler; },
  removeEventListener() {},
  matchMedia: (query) => ({
    matches: (globalThis.__landscape && query.includes("orientation: landscape"))
      || (globalThis.__reduced && query.includes("prefers-reduced-motion")),
  }),
};
function assert(condition, message) { if (!condition) throw new Error(message); }
function makeNode(options) {
  const classes = new Set();
  const style = new Map();
  const node = {
    dataset: {},
    parent: null,
    children: [],
    animations: [],
    rectReads: 0,
    classList: {
      add: (name) => classes.add(name),
      remove: (name) => classes.delete(name),
      contains: (name) => classes.has(name),
      toggle: (name, force) => {
        const on = force === undefined ? !classes.has(name) : force;
        if (on) classes.add(name);
        else classes.delete(name);
        return on;
      },
    },
    style: {
      setProperty: (name, value) => style.set(name, String(value)),
      removeProperty: (name) => style.delete(name),
      value: (name) => style.get(name),
    },
    getBoundingClientRect() {
      node.rectReads += 1;
      if (node.heightOverride !== undefined) return { height: node.heightOverride };
      if (node.flatHeight !== undefined) return { height: node.flatHeight };
      if (node.isSection) return { height: classes.has("section-folded") ? 40 : node.openHeight };
      return { height: classes.has("show") ? node.contentHeight : 0 };
    },
    appendChild(child) { child.parent = node; node.children.push(child); return child; },
    closest(selector) {
      let current = node.parent;
      while (current) {
        if (current.matches(selector)) return current;
        current = current.parent;
      }
      return null;
    },
    matches(selector) {
      if (selector === ".config-section") return node.isSection;
      if (selector === "#left-panel") return node.isPanel;
      if (selector === ".collapse.show") return node.isCollapse && classes.has("show");
      return false;
    },
    querySelectorAll(selector) {
      const found = [];
      const walk = (parent) => {
        for (const child of parent.children) {
          if (child.matches(selector)) found.push(child);
          walk(child);
        }
      };
      walk(node);
      return found;
    },
    animate(keyframes, options) {
      assert(options.duration === 250, "the fold slide runs the shared 250ms animation");
      assert(options.fill === "forwards", "the slide holds its endpoint until the release lands");
      const animation = {
        keyframes,
        options,
        onfinish: null,
        oncancel: null,
        cancel() { if (this.oncancel) this.oncancel(); },
        finish() { if (this.onfinish) this.onfinish(); },
      };
      node.animations.push(animation);
      return animation;
    },
    lastAnimation() { return node.animations[node.animations.length - 1] || null; },
  };
  Object.assign(node, options);
  return node;
}
const { model } = await import(__MODULE_URL__);
model.init();

const panel = makeNode({ isPanel: true });
const section = makeNode({ isSection: true, openHeight: 400 });
const collapse = makeNode({ isCollapse: true, contentHeight: 360 });
panel.appendChild(section);
section.appendChild(collapse);

model.sectionStates = { chats: true, tasks: false, chatActions: false, preferences: false };
model.syncSection("chats", collapse);
assert(collapse.classList.contains("show"), "the first sync renders the open section");
assert(section.animations.length === 0, "the first sync never animates");
model.syncSection("chats", collapse);
assert(section.animations.length === 0, "a settled open section never re-animates");

model.toggleSection("chats");
model.syncSection("chats", collapse);
const fold = section.lastAnimation();
assert(fold, "folding starts a height animation on the section wrapper");
assert(JSON.stringify(fold.keyframes) === JSON.stringify([{ height: "400px" }, { height: "40px" }]), "the fold slides between the measured open and folded heights");
assert(section.style.value("flex") === "0 0 auto" && section.style.value("overflow") === "hidden", "the animating box is pinned and clipped");
assert(section.style.value("height") === "400px", "the box is pinned at its start height");
const sibling = makeNode({ isSection: true, openHeight: 120 });
const siblingCollapse = makeNode({ isCollapse: true, contentHeight: 110 });
panel.appendChild(sibling);
sibling.appendChild(siblingCollapse);
siblingCollapse.classList.add("show");
model.syncSection("chats", collapse);
assert(!siblingCollapse.style.value("height"), "a sibling section's list is not pinned during the slide");
assert(collapse.style.value("height") === "360px", "the shown list is pinned at its displayed height during the slide");
assert(collapse.classList.contains("show"), "a closing fold keeps the list rendered until the slide ends");
assert(section.classList.contains("section-folded"), "a fold applies the wrapper class as the slide starts");
fold.finish();
assert(!collapse.classList.contains("show"), "the fold drops the list only after the slide ends");
assert(section.classList.contains("section-folded"), "the fold applies the wrapper class at settle");
assert(!section.style.value("height") && !collapse.style.value("height"), "the slide releases every held property");

model.toggleSection("chats");
model.syncSection("chats", collapse);
const unfold = section.lastAnimation();
assert(unfold && unfold !== fold, "unfolding starts its own height animation");
assert(JSON.stringify(unfold.keyframes) === JSON.stringify([{ height: "40px" }, { height: "400px" }]), "the unfold slides back to the open height");
assert(collapse.classList.contains("show"), "an opening slide shows the list immediately");
assert(section.classList.contains("section-folded"), "an unfold keeps the wrapper class until it settles");
unfold.finish();
assert(!section.classList.contains("section-folded"), "the unfold clears the wrapper class at settle");
model.syncSection("chats", collapse);
assert(section.animations.length === 2, "a settled section never re-animates");

model.toggleSection("chats");
model.syncSection("chats", collapse);
section.heightOverride = 150;
model.toggleSection("chats");
model.syncSection("chats", collapse);
const resumed = section.lastAnimation();
assert(resumed !== fold && resumed !== unfold, "the redirect starts its own slide");
assert(JSON.stringify(resumed.keyframes) === JSON.stringify([{ height: "150px" }, { height: "400px" }]), "the redirect resumes from the mid-flight height");
assert(collapse.style.value("height") === "360px", "the redirect reuses the pinned list height");
resumed.finish();
section.heightOverride = undefined;

model.toggleSection("chats");
model.syncSection("chats", collapse);
const snapSlide = section.lastAnimation();
globalThis.__resize();
assert(!collapse.classList.contains("show"), "the resize settles the running slide instantly");
model.syncSection("chats", collapse);
assert(section.lastAnimation() === snapSlide, "a resize snap never starts a new animation");

globalThis.__reduced = true;
model.toggleSection("chats");
model.syncSection("chats", collapse);
assert(collapse.classList.contains("show"), "reduced motion still applies the open state");
assert(section.lastAnimation() === snapSlide, "reduced motion never animates");
globalThis.__reduced = false;

const prefsList = makeNode({ contentHeight: 72 });
for (let index = 0; index < 3; index += 1) prefsList.appendChild(makeNode({ flatHeight: 24 }));
model.sectionStates = { chats: false, tasks: false, chatActions: false, preferences: false };
model.syncSection("preferences", prefsList);
assert(!prefsList.classList.contains("show"), "the folded preferences list renders folded");
assert(prefsList.animations.length === 0, "the first preferences sync never animates");
model.toggleSection("preferences");
model.syncSection("preferences", prefsList);
const openList = prefsList.lastAnimation();
assert(openList, "opening preferences slides the list itself");
assert(JSON.stringify(openList.keyframes) === JSON.stringify([{ height: "0px" }, { height: "72px" }]), "the list slides from zero to its content height");
assert(prefsList.style.value("height") === "0px", "the list box is pinned at its start height");
assert(prefsList.children.every((row) => row.style.value("height") === "24px"), "every list row is pinned during the slide");
openList.finish();
assert(prefsList.classList.contains("show"), "the open list keeps show");
model.toggleSection("preferences");
model.syncSection("preferences", prefsList);
const closeList = prefsList.lastAnimation();
assert(JSON.stringify(closeList.keyframes) === JSON.stringify([{ height: "72px" }, { height: "0px" }]), "the list slides back to zero");
assert(prefsList.classList.contains("show"), "the closing list keeps show until the slide ends");
closeList.finish();
assert(!prefsList.classList.contains("show"), "the closed list drops show after the slide");

const long = makeNode({ contentHeight: 24000 });
for (let index = 0; index < 1000; index += 1) long.appendChild(makeNode({ flatHeight: 24 }));
model.sectionStates = { chats: false, tasks: false, chatActions: false, preferences: true };
model.syncSection("preferences", long);
assert(long.animations.length === 0, "the seeded list renders instantly");
const started = performance.now();
model.toggleSection("preferences");
model.syncSection("preferences", long);
const measureCost = performance.now() - started;
assert(measureCost < 200, "a 1000-row toggle stays interactive");
assert(long.children.reduce((total, row) => total + row.rectReads, 0) === 1000, "the measure window reads every row exactly once");
long.lastAnimation().finish();
assert(long.children.reduce((total, row) => total + row.rectReads, 0) === 1000, "the slide itself never re-reads the rows");
model.toggleSection("preferences");
model.syncSection("preferences", long);
long.lastAnimation().finish();
assert(long.children.reduce((total, row) => total + row.rectReads, 0) === 2000, "each toggle reads the rows at most once");
"""


def test_sidebar_fold_animates_the_space_owner_without_freezing() -> None:
    _run_store_script(FOLD_ANIMATION_REGRESSION_JS)
    source = SIDEBAR_STORE_JS.read_text(encoding="utf-8")
    assert "const from = withSettleLayout(name, () => measureFoldState(element, box, !open));" in source
    assert "if (!open) applyFoldClass(element, box, true);" in source
    source = SIDEBAR_STORE_JS.read_text(encoding="utf-8")
    # the slide is a measured box animation, never the per-frame Bootstrap height transition
    assert "transition:" not in source
    assert "collapsing" not in source

STYLE_BLOCKS = re.compile(r"<style>(.*?)</style>", re.S)


def _style_blocks(path: Path) -> str:
    return "\n".join(STYLE_BLOCKS.findall(path.read_text(encoding="utf-8")))


def _long_list_page(*, rows_skip: bool = True) -> str:
    blocks = [_style_blocks(path) for path in (LEFT_SIDEBAR_HTML, CHATS_LIST_HTML, TASKS_LIST_HTML)]
    # a fixed stand-in size shows up only while a row skips its own layout
    blocks.append(".chat-tree-item, .task-list-item { contain-intrinsic-size: 200px; }")
    if not rows_skip:
        blocks.append(".chat-tree-item, .task-list-item { content-visibility: visible !important; }")
    styles = "\n".join(
        "<style>" + block + "</style>"
        for block in [INDEX_CSS.read_text(encoding="utf-8"), *blocks]
    )
    body = (
        '<div id="left-panel" style="height:700px"><div class="left-panel-top no-scrollbar">'
        '<div class="config-section" id="chats-section"><div class="chats-list-container">'
        '<div class="section-header-row"><h3 class="section-header section-header-collapsible">Chats</h3></div>'
        '<div class="collapse show" id="chats-collapse">'
        '<ul class="config-list chats-config-list no-scrollbar" id="chat-rows"></ul></div></div></div>'
        '<div class="config-section" id="extensions-section"><div class="tasks-list-container">'
        '<ul class="config-list tasks-config-list no-scrollbar" id="task-rows"></ul></div></div>'
        "</div></div>"
    )
    script = """<script>
for (let index = 0; index < 200; index++) {
  const row = document.createElement('li');
  row.className = 'chat-tree-item';
  row.innerHTML = '<div class="sidebar-row-content"><div class="chat-container">' +
    '<button class="chat-expand-btn"></button>' +
    '<div class="chat-row-label"><div class="chat-list-button">' +
    '<span class="project-color-ball"></span><span class="chat-name">chat number ' + index + '</span></div></div>' +
    '<button class="btn-icon-action chat-list-action-btn"><span>close</span></button>' +
    '<button class="btn-icon-action chat-list-action-btn"><span>more</span></button></div></div>';
  document.querySelector('#chat-rows').appendChild(row);
}
for (let index = 0; index < 60; index++) {
  const row = document.createElement('li');
  row.className = 'task-list-item';
  row.innerHTML = '<div class="sidebar-row-content"><div class="task-container"><div class="chat-list-button">' +
    '<div class="task-container-vertical"><div class="task-title-line"><span class="project-color-ball"></span>' +
    '<span class="task-name">task number ' + index + '</span></div>' +
    '<div class="task-info-line"><span class="scheduler-status-badge scheduler-status-badge-small scheduler-status-idle">idle</span>' +
    '<div class="task-actions"><button class="btn-icon-action"><span>info</span></button></div>' +
    '</div></div></div></div></div>';
  document.querySelector('#task-rows').appendChild(row);
}
</script>"""
    return "<!doctype html><html><head><meta charset=\"utf-8\">" + styles + "</head><body style=\"margin:0\">" + body + script + "</body></html>"


def _folded_sidebar_page() -> str:
    # the plugin teleports the field into the slot at runtime, so the fixture places it there directly
    chats = CHATS_LIST_HTML.read_text(encoding="utf-8")
    section = chats[chats.index('<div class="chats-list-container"'):chats.index('<x-extension id="sidebar-chats-list-end">')]
    search = SEARCH_HTML.read_text(encoding="utf-8")
    field_start = search.index('<div id="sidebar-chat-search"')
    field = search[field_start:search.index("</template>", field_start)]
    field = field.replace(' style="display: none;"', "")
    slot = '<div id="sidebar-chats-search-slot"></div>'
    assert slot in section
    section = section.replace(slot, '<div id="sidebar-chats-search-slot">' + field + "</div>")
    styles = "\n".join(
        "<style>" + _style_blocks(path) + "</style>" for path in (LEFT_SIDEBAR_HTML, CHATS_LIST_HTML, SEARCH_HTML)
    )
    head = '<!doctype html><html><head><meta charset="utf-8"><style>' + INDEX_CSS.read_text(encoding="utf-8") + "</style>" + styles + "</head><body>"
    return head + '<div id="left-panel" class="panel"><div class="left-panel-top">' + '<div class="config-section section-folded" id="chats-section">' + section + "</div></div></div></body></html>"


@pytest.fixture
def anyio_backend():
    return "asyncio"


@pytest.mark.anyio
async def test_chat_search_stays_visible_and_typable_while_chats_is_folded(tmp_path) -> None:
    page_html = _folded_sidebar_page()

    async def serve(_request):
        return web.Response(text=page_html, content_type="text/html")

    app = web.Application()
    app.router.add_get("/", serve)
    async with TestServer(app) as server, chromium(tmp_path / "profile") as context:
        page, = context.pages
        await page.goto(str(server.make_url("/")), wait_until="load")
        # hit testing also catches a hidden, clipped or covered field, which markup checks cannot
        state = await page.evaluate("""() => {
            const input = document.querySelector('#sidebar-chats-search-slot input[type=search]');
            input.focus();
            const box = input.getBoundingClientRect();
            const hit = document.elementFromPoint(box.x + box.width / 2, box.y + box.height / 2);
            return {
                folded: !document.querySelector('#chats-collapse').classList.contains('show'),
                width: Math.round(box.width),
                visible: Boolean(hit) && (hit === input || input.contains(hit)),
                focused: document.activeElement === input,
            };
        }""")
        assert state["folded"] is True
        assert state["width"] > 0
        assert state["visible"] is True, state
        assert state["focused"] is True, state
        await page.keyboard.type("alpha")
        assert await page.evaluate("document.querySelector('#sidebar-chats-search-slot input').value") == "alpha"


@pytest.mark.anyio
async def test_off_screen_rows_skip_layout_in_long_lists(tmp_path) -> None:
    sidebar = LEFT_SIDEBAR_HTML.read_text(encoding="utf-8")
    for selector, height in ((".chat-tree-item", "39px"), (".task-list-item", "76px")):
        rule = _rule(sidebar, selector)
        assert "content-visibility: auto;" in rule
        assert f"contain-intrinsic-size: auto {height};" in rule
    page_html = _long_list_page()

    page_html = {True: _long_list_page(), False: _long_list_page(rows_skip=False)}

    async def serve(request):
        return web.Response(text=page_html[request.query.get("skip") == "1"], content_type="text/html")

    async def last_row_heights(page) -> dict:
        return await page.evaluate("""() => {
            const height = (selector) => Math.round([...document.querySelectorAll(selector)].at(-1).getBoundingClientRect().height);
            return { chat: height('#chat-rows .chat-tree-item'), task: height('#task-rows .task-list-item') };
        }""")

    app = web.Application()
    app.router.add_get("/", serve)
    async with TestServer(app) as server, chromium(tmp_path / "profile") as context:
        page, = context.pages
        base = str(server.make_url("/"))
        # off-screen rows skip their layout, so the fixed stand-in size replaces the real heights
        await page.goto(base + "?skip=1", wait_until="load")
        skipping = await last_row_heights(page)
        # without skipping the same page lays the rows out, so the stand-in size never shows
        await page.goto(base + "?skip=0", wait_until="load")
        laid_out = await last_row_heights(page)
        assert skipping["chat"] > laid_out["chat"] + 100, (skipping, laid_out)
        assert skipping["task"] > laid_out["task"] + 100, (skipping, laid_out)


def test_empty_tasks_list_does_not_reserve_a_fixed_block() -> None:
    tasks = TASKS_LIST_HTML.read_text(encoding="utf-8")
    # component styles are global, so the tasks rule stays scoped and states the height to outrank the chats one
    rule = _rule(tasks, "#left-panel .tasks-list-container .empty-list-message")
    assert "height: auto;" in rule
    assert "height: 100px" not in rule
    # the default list keeps the folder list's muted full-opacity message style
    assert "color: var(--color-text-muted);" in rule
    assert "opacity: 1;" in rule
    # the empty message binds to the same once-evaluated rows as the list, so it appears exactly when no row renders
    assert '<ul class="config-list tasks-config-list no-scrollbar" x-show="rows.length > 0">' in tasks
    assert '<div class="empty-list-message" x-show="rows.length === 0">' in tasks
    assert "<p><i>No tasks to list.</i></p>" in tasks
