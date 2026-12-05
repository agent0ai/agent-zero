# Plugin Discovery DOX

## Purpose

- Own contextual plugin discovery cards and welcome-screen promotions.

## Ownership

- `plugin.yaml` owns metadata and always-enabled status.
- `extensions/` owns backend or WebUI discovery contributions.
- `webui/discovery-store.js` owns discovery UI state and actions.
- `webui/assets/cli-connector-preview.png` is the connected-terminal capture shown at the end of onboarding. Show the current vanilla CLI controls from a neutral demo folder, with no personal paths and its full aspect ratio intact.
- Update the onboarding image URL version when replacing that capture so existing browsers fetch the new asset.

## Local Contracts

- Discovery cards must be accurate, dismissible where appropriate, and avoid advertising already-complete setup.
- CTA actions must match supported welcome-screen action contracts.
- Keep card IDs unique and plugin-prefixed.
- The Welcome screen `welcome-actions-end` surface renders feature channel cards plus the compact OAuth account-provider card; other hero discovery cards stay out of the welcome board. The extension retains the discovery scope and teleports channels and the account-card list into `#welcome-channels` and `#welcome-accounts`; these slots must exist before the extension loads. The slots declare block IDs, labels and half-width sizing. Empty `data-welcome-handle` buttons are configured by the welcome layout controller.
- The account card's usage list may end with Claude Code rows from `_orchestrator.helpers.usage` when that plugin is enabled. A row carrying `message` shows that text in place of its meter; `detail` adds the reading's source and age. These rows are a cached reading reported by Claude Code, not an account connection.
- Welcome uses its single bottom "Show all dismissed" control for discovery cards too; do not render a second restore button there. `undismissCards()` clears discovery storage and returns its refresh promise. Onboarding retains its own discovery restore control.
- Channel entries display only their channel name. The Connect Channels panel ends with a puzzle-icon "Find channels plugins" text button, using the welcome footer's styling and opening Plugin Hub Browse with the `channels` tag selected and any old search cleared.
- Discovery also adds installed custom plugins carrying the exact `channels` Plugin Index tag when they have a config screen and a local or index thumbnail. Use their thumbnail and `open-plugin-config:<name>` action; skip suspended listings and plugins already contributing a discovery CTA. Load the index in the background so bundled cards remain available when it cannot be fetched.
- Do not hide discovery cards solely because model setup is incomplete; model setup gating belongs to the chat thread.
- Welcome account and channel cards fill their row height together or beside other panels, with content aligned at the top. The account list passes that stretch through to its cards. Use the `welcome-discovery` container width for responsive account layouts; channel buttons wrap to fit their card rather than the viewport.

## Work Guidance

- Prefer backend status checks before surfacing setup or integration prompts.

## Verification

- Smoke-test welcome-screen discovery cards, ordering, dismissal, and CTA behavior after changes.

## Child DOX Index

No child DOX files.
