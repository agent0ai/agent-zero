# WhatsApp Integration Plugin DOX

## Purpose

- Own WhatsApp communication through a Baileys-based Node.js bridge.

## Ownership

- `helpers/bridge_manager.py` controls a persistent child sandbox; `sandbox/worker.py` owns the bridge and locked npm installation on first start. `helpers/wa_client.py` stages outgoing media into the existing shared media directory.
- `helpers/handler.py` and `helpers/wa_client.py` own message routing and bridge API interaction.
- `helpers/slash_commands.py` adapts the shared Commands resolver to WhatsApp text menus, settings, chat selection, transcript export, and compaction confirmation.
- `helpers/storage_paths.py`, attachment helpers, and number utilities own storage, attachment, and phone-number handling.
- `whatsapp-bridge/` owns the Node.js bridge package.
- `api/`, `prompts/`, `extensions/`, `default_config.yaml`, `plugin.yaml`, `README.md`, and `webui/` own QR/start/disconnect/test endpoints, prompt fragments, hooks, settings, metadata, docs, and UI.

## Local Contracts

- New worker environments reuse the sandbox image Python; existing worker environments remain intact.

- Incoming/outgoing attachment staging calls local readers/writers in every mode; outgoing reads resolve development `/a0` aliases. Preserve the bridge media directory and selected-byte transport into its sandbox; development RFC is not involved.
- Local attachment staging uses `helpers.security.safe_filename` before joining the media directory; retain the bridge's own filename containment and exclusive-write checks.

- Treat WhatsApp sessions, QR data, phone numbers, attachments, and bridge state as sensitive.
- Keep allowed-number and group-response controls enforced.
- Derive administration from each inbound message's normalized sender number and the separate `admin_numbers` list in the current poll configuration, never from stored chat identity. An omitted or empty list grants nobody administrative access; administrators still pass sender and group checks.
- Enforce sender and group authorization in the bridge before downloading media, and contain every media write beneath the configured cache directory.
- Keep Python dispatch checks and number normalization; propagate normalized authorization settings through all bridge startup paths and restart on policy changes.
- Resolve prefix/postfix commands before wrapping incoming text or captions; preserve attachments on rendered prompts. Unknown leading commands return help without invoking the model. Closing message markers keep rendered and queued text from resolving twice.
- Command discovery uses `_commands.helpers.commands.list_context_commands`; project/global overrides retain precedence, and Telegram-specific controls are not advertised.
- WhatsApp menus use explicit text commands, not Telegram buttons or dependencies. Plugin toggles protect required plugins and the WhatsApp/Commands connection; permission changes use Agent Editor's existing sparse writer and canonical tool catalog and require an idle editable profile.
- Plugin toggles and tool-policy writes require administration at the WhatsApp settings mutation boundary. Gate built-in profile creation and browser-runtime changes before shared command resolution; retain read-only menus, profile selection, and custom-command precedence, using the shared argument parser for profile creation checks.
- `wa_active` persists the selected context. `/new` preserves previous chats, and `/chat` and `/sessions` stay within the originating WhatsApp JID. Existing chats without a selection fall back to recency, never random context-ID order.
- `/compact` requires confirmation naming the current idle context and reuses the backup-producing compactor. `/copy` sends a temporary transcript document from the bridge media directory and removes it after delivery.
- Do not leave unmanaged bridge services outside plugin-owned runtime paths.
- Mount only existing session and media directories read/write into the guest; retain login state on stop, retry and restart. Disabled checks do not provision. The existing enabled job-loop path starts inbound reception; no incoming message is needed to start it. It checks bridge liveness once per iteration in a worker thread, never on the job-loop event loop. Keep the bridge on loopback with a per-process bearer token; npm and Baileys remain inside the guest.
- Use the shared project/profile scope selector and Advanced accordion. Configuration is the sole plugin UI; keep pairing and connection controls there.

- Create missing bridge directories with service group access and stage private outgoing media as the bridge UID. Existing mounted directories keep host permissions.

## Work Guidance

- Coordinate Node bridge changes with Python bridge client and settings UI.
- Pairing starts on one explicit Show QR code action, which enables the draft configuration. Keep QR polling sequential and ignore responses after cancellation or modal cleanup; saving remains owned by the settings wizard.

## Verification

- Run `node --test tests/test_whatsapp_bridge.mjs` and `pytest tests/test_whatsapp_bridge_manager.py tests/test_whatsapp_number_utils.py tests/test_whatsapp_storage_paths.py` from the repository root.
- Run `pytest tests/test_whatsapp_commands.py tests/test_telegram_commands.py plugins/_commands/tests` for command resolution, isolation, administrator-only writes and revocation, permissions, exports, and shared-catalog regressions.
- Run `node --test tests/test_whatsapp_config_store.mjs` for pairing lifecycle and independent sender/administrator list handling; verify the two-column pairing layout and its mobile stack in the WebUI.
- Smoke-test dependency install, bridge start, QR pairing, allowed-number filtering, message routing, and replies when practical.

## Child DOX Index

No child DOX files.
