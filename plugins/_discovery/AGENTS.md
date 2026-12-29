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
- CTA actions must match supported welcome-screen action contracts. `open-plugin-config:<plugin>#<section>` sets the URL hash to the section before opening, for settings screens that read it.
- Keep card IDs unique and plugin-prefixed.
- The Welcome screen `welcome-actions-end` surface renders feature channel cards plus the compact OAuth account-provider card; other hero discovery cards stay out of the welcome board. The extension retains the discovery scope and teleports channels and the account-card list into `#welcome-channels` and `#welcome-accounts`; these slots must exist before the extension loads. The slots declare block IDs, labels and half-width sizing. Empty `data-welcome-handle` buttons are configured by the welcome layout controller.
- The OAuth account card lists connected accounts only, one row each: the provider's logo tile with a status dot, its name and account label, and that account's usage meters beside them (below them in narrow cards). Providers that are not connected never appear on Welcome; with none connected the card shows its description with a primary "Connect accounts" button below it, which becomes a quiet outlined "Manage accounts" beside the title once an account is connected. Rows come from the card's `accounts` list, built from the OAuth status summary.
- The accounts slot also shows the "Chat with your coding agent" card (`discovery-acp-direct-chat`) until direct chat is chosen in the Agent Client Protocol settings (`_a0_acp` `direct_chat`). It opens those settings with Direct chat chosen, ready to save; it is not shown after onboarding. Account cards raise their move handle wherever Welcome enlarges it to 44px, using the same `(hover: none), (pointer: coarse)` query, so it stays centred on the close button. A card with `cta_position: "bottom"` puts its button below the text, at the right edge.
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
