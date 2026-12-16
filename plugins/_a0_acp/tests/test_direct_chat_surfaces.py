"""Where the interface leads to direct chat, and how its one choice is made."""
import asyncio
import importlib.util
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
CARD = "discovery-acp-direct-chat"


def _cards(monkeypatch, chosen: bool) -> list[dict]:
    path = ROOT / "plugins/_discovery/extensions/python/banners/10_discovery_cards.py"
    spec = importlib.util.spec_from_file_location("discovery_cards", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    monkeypatch.setattr(module.plugins, "get_plugin_config", lambda name: {"direct_chat": chosen} if name == "_a0_acp" else {})
    monkeypatch.setattr(module.DiscoveryCardsExtension, "_oauth_summary", lambda self: {})
    banners: list[dict] = []
    asyncio.run(module.DiscoveryCardsExtension(agent=None).execute(banners=banners))
    return banners


@pytest.mark.parametrize("chosen", [False, True])
def test_welcome_card_shows_until_direct_chat_is_chosen(monkeypatch, chosen):
    cards = [card for card in _cards(monkeypatch, chosen) if card["id"] == CARD]
    assert bool(cards) is not chosen
    for card in cards:
        assert card["cta_action"] == "open-plugin-config:_a0_acp#direct-chat"
        assert not card.get("show_in_onboarding")


def test_the_two_cards_are_the_one_choice_and_the_picker_follows_it():
    page = (ROOT / "plugins/_a0_acp/webui/config.html").read_text(encoding="utf-8")
    assert '@click="config.direct_chat = true"' in page and '@click="config.direct_chat = false"' in page
    assert (ROOT / "plugins/_a0_acp/default_config.yaml").read_text(encoding="utf-8").count("direct_chat: false") == 1
    # Agent Zero's profile and preset live with the other choice, as dropdowns
    direct, lead = page.split("""<div x-show="config.direct_chat">""")[1].split("""<div x-show="!config.direct_chat">""")
    assert "config.agent_profile" not in direct and "config.model_preset" not in direct
    assert '<select x-model="config.new_chats">' in direct and "config.custom_agents" in direct
    assert "a0 acp --host ${window.location.origin}" in page and "copyCommand()" in lead
    assert '<select x-model="config.agent_profile">' in lead and '<select x-model="config.model_preset">' in lead
    for gone in ("acp_direct_chat", "openPluginHubDetailByKey", "plugins_list"):
        assert gone not in page

    picker = (ROOT / "plugins/_a0_acp/extensions/webui/model-context-strip-end/acp-direct-chat.html").read_text(encoding="utf-8")
    picker_store = (ROOT / "plugins/_a0_acp/webui/direct-chat-store.js").read_text(encoding="utf-8")
    assert 'x-if="$store.acpChat?.enabled && $store.chats?.selectedContext"' in picker
    assert "if (!this.enabled) return;" in picker_store and '"plugin-config-saved"' in picker_store

    assert f'card.id === "{CARD}"' in (ROOT / "plugins/_discovery/webui/discovery-store.js").read_text(encoding="utf-8")
    gate = (ROOT / "webui/components/chat/model-setup-gate.html").read_text(encoding="utf-8")
    store = (ROOT / "webui/components/chat/model-gate-store.js").read_text(encoding="utf-8")
    assert "$store.modelGate.openDirectChat()" in gate
    # every pointer asks for Direct chat, and a plugin can say it answers a chat held at the gate
    assert "if (location.hash === '#direct-chat') { config.direct_chat = true;" in page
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
