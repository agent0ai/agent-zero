import re
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parents[1]


def read(*parts: str) -> str:
    return PROJECT_ROOT.joinpath(*parts).read_text(encoding="utf-8")


def declared_font_size(html: str, selector: str) -> str:
    assert selector + " {" in html, f"missing style block for {selector}"
    block = html.split(selector + " {", 1)[1].split("}", 1)[0]
    match = re.search(r"font-size:\s*([^;]+);", block)
    assert match, f"missing font size for {selector}"
    return match.group(1).strip()


def test_toolbar_buttons_share_the_search_field_font_size() -> None:
    html = read("webui", "components", "plugins", "list", "plugin-list.html")

    variable = "var(--plugins-toolbar-font-size)"
    assert declared_font_size(
        html, ".plugins-toolbar-actions .button"
    ) == variable
    assert declared_font_size(html, ".plugins-search-input") == variable
    assert declared_font_size(html, ".plugins-toolbar-actions .button x-icon") == "1em"
    assert "--plugins-toolbar-font-size: 0.95rem;" in html


def test_refresh_button_exposes_busy_state_and_respects_reduced_motion() -> None:
    html = read("webui", "components", "plugins", "list", "plugin-list.html")

    assert (
        ':class="{ spin: $store.pluginListStore.busy }" name="refresh"' in html
    )
    assert ':aria-busy="$store.pluginListStore.busy.toString()"' in html
    assert "@media (prefers-reduced-motion: reduce)" in html
    assert "animation: none;" in html


def test_modal_mount_loads_the_active_tab_once() -> None:
    html = read("webui", "components", "plugins", "list", "plugin-list.html")

    assert 'x-create="$store.pluginListStore.loadActiveTab()"' in html
    assert "pluginListStore.init" not in html


def test_empty_search_state_renders_from_shared_list_area() -> None:
    html = read("webui", "components", "plugins", "list", "plugin-list.html")
    store = read("webui", "components", "plugins", "list", "pluginListStore.js")

    assert 'x-for="plugin in $store.pluginListStore.visiblePlugins"' in html
    assert (
        'x-if="$store.pluginListStore.hasLoaded && !$store.pluginListStore.loading && $store.pluginListStore.visiblePlugins.length === 0"'
        in html
    )
    assert "plugins-empty-state" in html
    assert 'x-text="$store.pluginListStore.emptyStateTitle"' in html
    assert 'x-text="$store.pluginListStore.emptyStateText"' in html
    assert 'name="search_off"' in html
    # the empty state lives in the shared list area, so both tabs render it
    assert html.index("plugins-empty-state") < html.index(
        '<template x-if="$store.pluginListStore.activeTab === \'pluginHub\'">'
    )

    assert "get visiblePlugins()" in store
    assert "get emptyStateTitle()" in store
    assert "get emptyStateText()" in store
