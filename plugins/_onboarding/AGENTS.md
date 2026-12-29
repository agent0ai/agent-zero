# Onboarding Plugin DOX

## Purpose

- Own the built-in first-time onboarding wizard for model configuration.

## Ownership

- `plugin.yaml` owns metadata and always-enabled status.
- `webui/` owns onboarding providers, wizard store, modal/page markup, and thumbnail.

## Local Contracts

- Keep onboarding provider choices synchronized with model configuration and provider metadata.
- Do not ask for or expose API keys outside approved settings/API flows.
- Avoid blocking already-configured users with unnecessary onboarding prompts.
- Completion updates the selected global model preset (normally immutable-name `Default`); advanced setup opens that preset in the shared editor.
- Completing setup dispatches `onboarding-configured` so the model gate can resume its held message in the original chat. The Ready action is `Continue`: it closes the wizard without creating or selecting a chat, including when opened outside a chat.
- Account cards and the setup step's connect panel show the provider's brand logo from the OAuth status (`logo`, `logo_mono`) on a theme-tinted tile, with a status dot once connected: green, or the warning colour when reconnect is required. The setup hero uses the same logo. Mono marks are drawn in black and inverted on dark themes; a provider without a logo falls back to its Material Symbol.
- Cloud, Account, and Local share a left-aligned, neutral puzzle-icon text button below their provider grids. It replaces the Account/Local pane notes and closes onboarding without saving before opening Plugin Hub Browse with the exact `provider` tag filter and no previous search.
- A fourth "Coding agent (ACP)" mode offers the path without a model. Its pane explains direct chat and its one button closes onboarding without saving and opens the Agent Client Protocol settings with Direct chat chosen, ready to save. It hides the provider-plugins button. Its copy presents the idea as running another harness inside Agent Zero, next to Agent Zero's chats and surfaces such as the Desktop and the Browser. Memory may be offered only as something that needs a connected model: it then stores harness sessions with Agent Zero's chats, but the harness does not recall from it or use Agent Zero's tools.

## Work Guidance

- Coordinate provider changes with `_model_config` and `_oauth` when account-backed providers are involved.

## Verification

- Smoke-test first-run onboarding, provider selection, completion, and skip/close behavior after changes.
- Run `node --test tests/test_onboarding.mjs` for preferred model selection, held-message continuation and the Ready action; run `pytest tests/test_onboarding_static.py` for markup/provider contracts.

## Child DOX Index

No child DOX files.
