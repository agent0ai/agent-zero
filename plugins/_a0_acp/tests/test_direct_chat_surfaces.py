"""Where core points to the community plugin ACP Direct Chat: by fixed key, through its Plugin Hub page."""
import asyncio
import importlib.util
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
CARD = "discovery-acp-direct-chat"


def _cards(monkeypatch, installed: bool) -> list[dict]:
    path = ROOT / "plugins/_discovery/extensions/python/banners/10_discovery_cards.py"
    spec = importlib.util.spec_from_file_location("discovery_cards", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    monkeypatch.setattr(module.plugins, "get_plugin_config", lambda name: {})
    monkeypatch.setattr(module.plugins, "find_plugin_dir", lambda name: "/a0/usr/plugins/" + name if installed else None)
    monkeypatch.setattr(module.DiscoveryCardsExtension, "_oauth_summary", lambda self: {})
    banners: list[dict] = []
    asyncio.run(module.DiscoveryCardsExtension(agent=None).execute(banners=banners))
    return banners


@pytest.mark.parametrize("installed", [False, True])
def test_welcome_card_shows_until_the_plugin_is_installed(monkeypatch, installed):
    cards = [card for card in _cards(monkeypatch, installed) if card["id"] == CARD]
    assert bool(cards) is not installed
    for card in cards:
        assert card["cta_action"] == "open-plugin-config:_a0_acp#direct-chat"
        assert not card.get("show_in_onboarding")


def test_core_reaches_the_plugin_by_key_and_never_installs_it():
    page = (ROOT / "plugins/_a0_acp/webui/config.html").read_text(encoding="utf-8")
    assert "openPluginHubDetailByKey('acp_direct_chat')" in page
    assert "plugin.name === 'acp_direct_chat'" in page
    assert "plugin.toggle_state" in page
    # Agent Zero's profile and preset live in the other view, as dropdowns
    direct, lead = page.split("""<div x-show="view === 'direct'">""")[1].split("""<div x-show="view === 'lead'">""")
    assert "config." not in direct and "<select" not in direct
    assert "a0 acp --host ${window.location.origin}" in page and "copyCommand()" in lead
    assert '<select x-model="config.agent_profile">' in lead and '<select x-model="config.model_preset">' in lead
    for forbidden in ("install_plugin", "toggle_plugin", "tag:"):
        assert forbidden not in page

    assert f'card.id === "{CARD}"' in (ROOT / "plugins/_discovery/webui/discovery-store.js").read_text(encoding="utf-8")
    gate = (ROOT / "webui/components/chat/model-setup-gate.html").read_text(encoding="utf-8")
    store = (ROOT / "webui/components/chat/model-gate-store.js").read_text(encoding="utf-8")
    assert "$store.modelGate.openDirectChat()" in gate
    # every pointer asks for the Direct chat view, and a plugin can say it answers a chat held at the gate
    assert "location.hash === '#direct-chat' ? 'direct' : 'lead'" in page
    assert 'history.replaceState(null, "", "#direct-chat")' in store
    assert 'callJsExtensions("model_gate_ready", check)' in store
    assert "provider plugins" not in gate and "openProviderPlugins" not in store
    assert 'openPluginConfig("_a0_acp")' in store

    wizard = (ROOT / "plugins/_onboarding/webui/onboarding.html").read_text(encoding="utf-8")
    wizard_store = (ROOT / "plugins/_onboarding/webui/onboarding-store.js").read_text(encoding="utf-8")
    assert "setProviderMode('agent')" in wizard and "$store.onboarding.openDirectChat()" in wizard
    assert '["local", "account", "agent"].includes(mode)' in wizard_store
    assert 'openPluginConfig("_a0_acp")' in wizard_store
    assert 'history.replaceState(null, "", "#direct-chat")' in wizard_store
