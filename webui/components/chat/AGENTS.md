# Chat Components DOX

## Purpose

- Own chat composer, attachments, message queue, navigation, and top-section component groups.

## Ownership

- `input/` owns composer input, progress, banners, and bottom action bars.
- `attachments/` owns drag/drop and attachment preview UI.
- `message-queue/` owns queued message display and store state.
- `navigation/` owns chat navigation state.
- `top-section/` owns chat header/top area.
- `model-gate-store.js` and `model-setup-gate.html` own the deferred in-thread model setup gate.
- Gate dispatch (`dispatchPendingIfConfigured`) captures `pending` before awaiting and uses that object for the payload; re-check its identity and the send latch after readiness resolves. Keep pending state and session recovery until the send is accepted. Busy sends defer retry until `sendMessage` settles; readiness and preset-editor reads use the pending chat's context. A retry for another context must never enter the selected chat's queue.
- Chat reset clears only that context's pending/connected setup gate and session recovery. In-flight readiness checks must observe the discarded pending identity and never resend its old prompt.

## Local Contracts

- Preserve Store Gating for all store-backed chat components.
- The Stop Speech control listens to TTS state and stays available during first-use preparation and playback.
- Use shared API, WebSocket, notification, and attachment helpers where available.
- Do not bypass CSRF or WebSocket state-sync expectations.
- The shared composer can be mounted on the Welcome screen with no selected chat; sending from that state must create and select a chat context before dispatch.
- The Welcome placeholder invites model setup or Settings while the existing `missing-api-key` banner is present; reuse Welcome's refreshed banner state without adding a readiness request or changing chat placeholders.
- Text-only and attachment sends must render the first user turn immediately with the request message ID so the backend log merges into the same row.
- Unsent composer text is kept as a separate browser-session draft for each selected chat, and unsent composer attachments are kept per chat in memory for the current page.
- Both are restored when switching contexts.
- Welcome has no selected chat to store anything under, so leaving it releases its unsent files and cancels their pending batch.
- A Welcome-screen prompt and its attachments, including files added while that chat is being created, must follow the chat created for its first send even when another chat is opened meanwhile.
- Unsent files are never uploaded before the send or queue insertion.
- Deleting a chat drops its unsent attachments and text draft.
- A send that starts in one chat and finishes after another chat was opened clears only the chat it started in, by id, so the newly opened chat keeps its own unsent text and files.
- Preset changes and setup-gate retries must preserve any new unsent composer draft.
- The composer is a native textarea: typing, paste, and undo are the browser's own, with no paste interception or DOM builders. Do not reintroduce contenteditable machinery (custom insert commands, caret walkers, code-block elements) — it detaches edits from the native undo stack and conflicts with the full-screen input editor.
- The composer "+" More actions menu ends with the `chat-input-more-menu` extension point; plugins contribute `.chat-bottom-menu-item` buttons declaratively instead of injecting menu DOM from scripts, and built-in Goal mode and Skills entries load through it.
- The textarea composer auto-grows through the reset-then-measure pattern in `adjustTextareaHeight`, capped by its CSS maximum height with internal scrolling; keep the reset-then-measure order so stale heights never stick. The placeholder stays on one line with an ellipsis: browsers count a wrapped placeholder in `scrollHeight`, which made the empty composer taller on narrow phones until the first keystroke.
- The backend rejects dispatches when no chat model is configured: a `user_message_ui` extension in `_model_config` flags the chat and `/message_async` returns a `model_not_configured` payload before logging or dispatching. The client opens the setup gate from that response and must not round-trip a per-send configuration pre-check.
- While the setup gate is open, the composer remains typeable but send is blocked until setup succeeds.
- The setup gate must delegate Cloud/Local setup, account connections, and advanced model configuration to the existing onboarding and model-preset editor modals; do not duplicate provider/model/key forms inline.
- Beneath the three setup choices, a neutral puzzle-icon text link with no underline opens Plugin Hub Browse with the exact `provider` tag filter and clears previous Hub searches. Opening the Hub must preserve the pending prompt and existing setup retry flow.
- Below its options, the gate offers the no-key path: one link that opens the Agent Client Protocol settings, where direct chat with a coding agent is explained. Name several coding agents there, not only one or two. Provider plugins are reached from onboarding, not from the gate. The link sets the `#direct-chat` hash so the settings open on that view.
- `canSendToModel` first calls the `model_gate_ready` JS extension point with `{ contextId, ready: false }`. A plugin that answers that chat without a model of Agent Zero's own sets `ready`, and notifies the gate with `model-setup-changed` when that becomes true, so the held message is sent.
- A connected OAuth account without Main/Utility model selection is its own gate state; route to model configuration and do not select models automatically.
- Model setup surfaces that change readiness must notify the gate with `model-setup-changed`, `model-configured`, or an existing modal/onboarding completion signal so the pending prompt can retry automatically.
- Rapid sends (clicks or Enter presses) cannot dispatch duplicate `/message_async` calls: the composer latch covers Welcome chat creation through dispatch and makes further sends or primary-button actions no-ops until it settles. The global send latch also protects direct and setup-gate dispatches before backend `running` state flips.
- Composer pause state is optimistic: a click in flight suppresses poll-snapshot writes to the pause flag until its request settles.
- The top-section project selector, clock, and connection indicator must respect the instance-level mobile/desktop visibility preferences.
- While the selected context is running, an empty composer makes the primary button stop the active run; typed text still adds to the queue, and Enter with an empty composer still sends queued messages.
- Pending queue items render image thumbnails from local blob URLs until the upload confirms; confirmed attachments use server `image_get` URLs, and a failed queue add drops its pending entry.
- Chat navigation controls must cross virtual message-window boundaries; top and bottom target the full cached history rather than only the mounted DOM slice.
- The page-wide attachment drop overlay must activate only for external file drags so internal WebUI drag interactions keep their own targets; elements marked `data-internal-dropzone` own external file drops in their subtree, so the overlay hides over them and the document drop handler leaves their files to the owning dropzone. While a modal or a visible legacy `.modal-overlay` surface is open the overlay yields entirely, so drops over modal targets never attach to the chat input.
- The sidebar Navigation Files entry resolves the active chat's home path through the file browser store and routes with the host-preserving surface select, so an open sidebar navigates its own Files panel instead of detaching into the fullscreen modal; a closed sidebar still uses the shared modal.
- Picker, folder, clipboard-image, and drag/drop attachments share the store's size gate against the Files transfer limit (`/get_work_dir_files?limits=1`); oversized files are rejected with an error toast while the rest of the batch attaches, and unavailable limits fail open.
- Sends wait for pending file batches, including folder enumeration; a draft switch or reset cancels late additions and pending sends, except while a Welcome send holds its files for the chat it is creating.
- Draft-list identity checks must read through the store owner, never the raw model object, because Alpine returns reactive proxies for store reads and a captured list would never compare equal to the raw one.

## Work Guidance

- Keep composer and attachment changes responsive across desktop and mobile.
- The selector strip injected into `input/progress.html` uses shared `x-overflow` behavior; controls that do not fit stay reachable through the ellipsis menu, including late plugin additions. Preserve the separate full-width goal strip and speech-stop action.
- Coordinate payload changes with backend chat, upload, and WebSocket handlers.

## Verification

- Smoke-test sending, queued messages, attachments, drag/drop, and navigation after visible changes.
- Smoke-test the unconfigured first-send gate and automatic dispatch after model setup when touching model setup or send interception.

## Child DOX Index

No child DOX files.
