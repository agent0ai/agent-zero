import asyncio
import mimetypes
from pathlib import Path

import pytest
from aiohttp import web
from aiohttp.test_utils import TestServer

from browser_fixtures import chromium


PROJECT_ROOT = Path(__file__).resolve().parents[1]
WEBUI = PROJECT_ROOT / "webui"
SWITCHER_HTML = PROJECT_ROOT / "plugins/_model_config/extensions/webui/chat-input-progress-start/model-switcher.html"

# the component decides which menu is open, and a closing one stays visible through its fade
MEASURE = """async () => {
    for (let i = 0; i < 8; i++) await new Promise(done => requestAnimationFrame(done));
    const root = document.querySelector('.model-switcher-root');
    const data = Alpine.$data(root);
    const selector = data.showProfileDropdown ? '.agent-profile-dropdown' : '.model-switcher-dropdown';
    const menu = (data.showDropdown || data.showProfileDropdown) ? root.querySelector(selector) : null;
    if (!menu) return null;
    const box = menu.getBoundingClientRect();
    const controls = [...menu.querySelectorAll('.agent-profile-row-edit, .model-switcher-item')]
        .map(el => el.getBoundingClientRect());
    return {
        left: box.left,
        right: box.right,
        controlsOffLeft: controls.filter(r => r.left < 0).length,
        controlsOffRight: controls.filter(r => r.right > window.innerWidth).length,
        controlsTotal: controls.length,
        pageOverflowX: document.documentElement.scrollWidth - window.innerWidth,
    };
}"""

# each menu reads its own shift variable, so the one that is closing keeps it while the other is fitted
VARS = """() => {
    const style = getComputedStyle(document.querySelector('.model-switcher-root'));
    return {
        profile: style.getPropertyValue('--profile-shift-x').trim(),
        preset: style.getPropertyValue('--switcher-shift-x').trim(),
    };
}"""

REPEAT = """() => {
    const data = Alpine.$data(document.querySelector('.model-switcher-root'));
    for (let i = 0; i < 6; i++) data.fitMenu();
    return true;
}"""

# the chat nav buttons and the phone canvas rail share the menu's right edge, so both must sit under it
OVERLAP = """() => {
    const root = document.querySelector('.model-switcher-root');
    const data = Alpine.$data(root);
    const menu = root.querySelector(data.showProfileDropdown ? '.agent-profile-dropdown' : '.model-switcher-dropdown');
    if (!menu) return null;
    const box = menu.getBoundingClientRect();
    const over = (el) => {
      const r = el.getBoundingClientRect();
      return r.width > 0 && r.height > 0 && !(r.right <= box.left || r.left >= box.right || r.bottom <= box.top || r.top >= box.bottom);
    };
    return {
        nav: over(document.querySelector('#chat-nav-buttons')),
        rail: over(document.querySelector('nav.right-canvas-rail')),
    };
}"""

COVERED = """() => {
    const root = document.querySelector('.model-switcher-root');
    const data = Alpine.$data(root);
    const menu = root.querySelector(data.showProfileDropdown ? '.agent-profile-dropdown' : '.model-switcher-dropdown');
    if (!menu) return null;
    const box = menu.getBoundingClientRect();
    const covered = new Set();
    for (let y = box.top + 4; y <= box.bottom - 4; y += 12) {
      for (let x = box.left + 4; x <= box.right - 4; x += 12) {
        const el = document.elementFromPoint(x, y);
        if (el && !menu.contains(el)) covered.add(el.id || el.className || el.tagName);
      }
    }
    return [...covered];
}"""

# a closing menu stays displayed through its fade, so the lift must hold until it is gone
FADE = """async () => {
    const root = document.querySelector('.model-switcher-root');
    const data = Alpine.$data(root);
    const menu = root.querySelector(data.showProfileDropdown ? '.agent-profile-dropdown' : '.model-switcher-dropdown');
    const button = document.querySelector(data.showProfileDropdown ? '.agent-profile-btn' : '.model-switcher-btn');
    const container = document.querySelector('.model-switcher-container');
    if (!menu || !button || !container) return null;
    button.click();
    const lifted = new Set();
    let displayed = 0;
    const start = performance.now();
    while (performance.now() - start < 400) {
        if (getComputedStyle(menu).display === 'none') break;
        displayed++;
        lifted.add(getComputedStyle(container).zIndex);
        await new Promise(done => setTimeout(done, 5));
    }
    return {
        displayed,
        lifted: [...lifted].sort(),
        hidden: getComputedStyle(menu).display === 'none',
        closedZ: getComputedStyle(container).zIndex,
    };
}"""

# the real overflow row is what pushes the profile chip to the right edge, so the fixture must use it
PAGE = """<!doctype html><html><head><meta charset="utf-8">
<link rel="stylesheet" href="/index.css">
<link rel="stylesheet" href="/css/buttons.css">
<link rel="stylesheet" href="/css/overflow.css">
<link rel="stylesheet" href="/components/canvas/right-canvas.css">
<style>body{margin:0}#composer{position:relative;margin:760px 20px 0;display:flex}
#chat-nav-buttons{bottom:200px}#right-canvas .right-canvas-rail-button{width:32px;height:32px}</style>
<script type="module">
import { registerOverflow } from '/js/overflow.js';
document.addEventListener('alpine:init', () => {
  registerOverflow(Alpine);
  Alpine.store('chats', {
    selected: 'test',
    selectedContext: { agent_profile: 'agent0', agent_profile_label: 'Agent 0' },
  });
  Alpine.store('modelConfig', {
    switcherAllowed: true, switcherLoading: false, switcherOverride: null,
    switcherEffectivePreset: 'Mock mock-model', agentProfilesLoading: false,
    agentProfileSaving: false,
    switcherPresets: Array.from({ length: 5 }, (_, i) => ({
      name: `Preset ${i}`, chat: { provider: 'a-long-provider-identifier-here', name: 'a-long-model-identifier-for-width-testing' },
      utility: { provider: 'test', name: 'utility-model' },
      embedding: { provider: 'test', name: 'embedding-model' },
    })),
    async refreshSwitcher() {}, async loadAgentProfiles() {},
    getSwitcherLabel() { return this.switcherEffectivePreset; },
    getAgentProfileVisual() { return { color: 'gray', initials: 'A0', url: '' }; },
    getAgentProfileList() {
      return Array.from({ length: 5 }, (_, i) => ({ key: `agent${i}`, label: `Agent ${i}` }));
    },
    async selectAgentProfile() { return true; },
    openPresetEditor() {}, clearOverrideSwitch() {}, selectPresetSwitch() {},
  });
});
await import('/vendor/alpine/alpine.min.js');
</script></head><body class="right-canvas-mobile-mode"><div id="composer">__COMPONENT__</div>
<div id="chat-nav-buttons"><button class="btn-icon-action"></button></div>
<aside id="right-canvas" class="right-canvas is-closed is-overlay is-mobile">
<nav class="right-canvas-rail">__RAIL__</nav></aside>
</body></html>"""


def _page() -> str:
    markup = SWITCHER_HTML.read_text(encoding="utf-8")
    assert markup.count("</script>") == 1, "the fixture cuts at the first inline script"
    rail = '<button class="right-canvas-rail-button"></button>' * 8
    return PAGE.replace("__COMPONENT__", markup.split("</script>", 1)[1]).replace("__RAIL__", rail)


def _assert_inside(state, viewport_width: int) -> None:
    assert state is not None, "no menu was open"
    assert state["controlsTotal"] > 0, state
    assert state["left"] >= 0, state
    assert state["right"] <= viewport_width, state
    assert state["controlsOffLeft"] == 0, state
    assert state["controlsOffRight"] == 0, state
    assert state["pageOverflowX"] <= 0, state


@pytest.fixture
def anyio_backend():
    return "asyncio"


@pytest.mark.anyio
async def test_composer_menus_stay_inside_a_phone_viewport(tmp_path) -> None:
    page_html = _page()

    async def serve(request):
        if request.path == "/":
            return web.Response(text=page_html, content_type="text/html")
        asset = WEBUI / request.path.lstrip("/")
        if asset.is_file():
            content_type = mimetypes.guess_type(asset)[0] or "application/octet-stream"
            return web.FileResponse(asset, headers={"Content-Type": content_type})
        return web.Response(status=404)

    app = web.Application()
    app.router.add_get("/{tail:.*}", serve)
    async with TestServer(app) as server, chromium(tmp_path / "profile") as context:
        page, = context.pages
        await page.goto(str(server.make_url("/")), wait_until="load")
        await page.set_viewport_size({"width": 412, "height": 915})
        mounted = False
        for _ in range(50):
            if await page.evaluate("Boolean(document.querySelector('.agent-profile-btn'))"):
                mounted = True
                break
            await asyncio.sleep(0.1)
        assert mounted, "switcher never mounted"

        await page.evaluate("document.querySelector('.agent-profile-btn').click()")
        _assert_inside(await page.evaluate(MEASURE), 412)
        fitted = await page.evaluate(VARS)
        assert fitted["profile"] not in ("", "0px"), fitted

        # both overlays must really cross the menu, or the stacking check below proves nothing
        assert await page.evaluate(OVERLAP) == {"nav": True, "rail": True}
        assert await page.evaluate(COVERED) == []

        # switching straight from one open menu to the other must fit the one that is opening
        await page.evaluate("document.querySelector('.model-switcher-btn').click()")
        _assert_inside(await page.evaluate(MEASURE), 412)
        assert (await page.evaluate(VARS))["profile"] == fitted["profile"]

        # the preset menu is wider than its anchor, so it needs the same stacking proof
        assert await page.evaluate(OVERLAP) == {"nav": True, "rail": True}
        assert await page.evaluate(COVERED) == []
        await page.evaluate("document.querySelector('.agent-profile-btn').click()")
        _assert_inside(await page.evaluate(MEASURE), 412)
        assert await page.evaluate(COVERED) == []

        # fits measure from the anchor, so repeating them in one tick cannot stack
        fitted = await page.evaluate(VARS)
        await page.evaluate(REPEAT)
        assert await page.evaluate(VARS) == fitted
        _assert_inside(await page.evaluate(MEASURE), 412)

        for width in (360, 320, 288):
            await page.set_viewport_size({"width": width, "height": 780})
            await page.evaluate("window.dispatchEvent(new Event('resize'))")
            _assert_inside(await page.evaluate(MEASURE), width)

        # the lift must hold for the whole closing fade, then be released once the menu is hidden
        await page.set_viewport_size({"width": 412, "height": 915})
        await page.evaluate("window.dispatchEvent(new Event('resize'))")
        _assert_inside(await page.evaluate(MEASURE), 412)
        fade = await page.evaluate(FADE)
        assert fade is not None, "no menu was open"
        assert fade["displayed"] > 0, fade
        assert fade["hidden"], fade
        assert fade["lifted"] == ["3500"], fade
        assert fade["closedZ"] == "10", fade
