# Tests DOX

## Purpose

- Own pytest regression, security, integration, and contract tests.
- Keep tests focused on behavior that should remain stable across framework changes.

## Ownership

- Test files live directly under `tests/` and are named for the behavior or subsystem they cover.
- Shared fixtures should be added only when multiple tests need them.
- Runtime artifacts created during tests should use pytest temporary directories or existing isolated test helpers.

## Local Contracts

- UI bundle inventory regressions cover deterministic order, recursive and shallow traversal, contained and escaping symlinks, and avoidance of repeated resolution for ordinary files.
- Tests must not require real API keys, network-only services, private user data, or local `usr/` runtime state. Manual provider demos must guard model creation and requests behind their executable entry point so collection never runs them.
- Root `pytest.ini` selects `tests` and `plugins` with importlib import mode; root `conftest.py` keeps `tests/` importable and ignores plugin API handler modules whose names match `test_*.py`.
- Socket handler modules named `test_*.py` are also excluded from collection. `test_socket_api.py` covers real Unix-socket requests, temporary core/plugin/user handler discovery, permissions, lifecycle and CLI subprocess behavior; it also runs with stdlib unittest. `test_socket_handlers.py` exercises shared message/installer operations, explicit contexts, error normalization, worker concurrency and cancellation with isolated dependencies.
- Tests that reimport project modules under stubs, swap `files._base_dir`, or populate extension/plugin caches must restore them so later test files see pristine modules and caches.
- Keep tests deterministic and isolated from existing chats, uploads, downloads, plugin state, and settings.
- Prefer exercising public helper/API contracts over fragile implementation details when practical.
- Security regression tests should assert the protected behavior directly.
- Check secret masking and round trips against the installed dotenv parser. Supported versions differ on whether a spaced leading hash starts a comment.
- `test_telegram_config_scope.py` covers scoped bot ownership, token conflicts, current access rules, activation, connection revocation, outbound delivery, and session isolation using temporary plugin configuration.
- Launcher gateway tests must cover feature negotiation, authenticated and
  CSRF-protected control, acknowledgement timeout, identity lifecycle,
  context-bound CLI routing precedence, duplicate/multiple-host behavior,
  scope-driven availability, and emergency disconnect without a live host.
- Composer control tests use unrelated fake extensions and verify scoped dispatch, capability negotiation, authentication/CSRF requirements, invalid input rejection, and unchanged plugin error responses without depending on optional plugins.

## Work Guidance

- Add focused tests near the affected subsystem's existing tests.
- Use descriptive test names that state the regression or contract.
- Avoid broad sleeps or real-time dependencies; use monkeypatching or controlled clocks where possible.
- Multiprocess contention tests wait for child readiness before measuring lock behavior; cold imports must not consume the contention deadline. Always release and join children on assertion failure.

## Verification

- `test_docker_release_plan.py` covers branch promotions and the stable release trigger without a preview publisher.

- `test_extension_wrap.py` covers optional wrappers, cancellation and legacy function hooks. `test_code_execution_bash.py` exercises real local Bash and adds a temporary sandbox with `A0_PROOT_INTEGRATION=1` in disposable Docker. `test_remote_input_policy.py` covers connector permissions, streams and optional status.

- File destination changes need the tool, connector permission, and text freshness checks in `test_destination_files.py` and the real guest path and read-only mount check in `test_proot_runtime.py`.
- Install root `requirements.txt` for application dependencies and suite tooling; plugin sandboxes still install their own runtime requirements. `test_browser_cdp.py` and `test_browser_cdp_actions.py` exercise the guest transport and captured form controls in a disposable profile. Set `CHROMIUM_BINARY` to the installed full executable when it is outside PATH. `test_browser_dom_security.py` uses the same native pipe and a loopback fixture for both origins. Keep Chromium site isolation enabled when checking page and isolated worlds.
- `test_defer_lifecycle.py` checks interpreter exit in a subprocess with a parent still awaiting its child. Leave both tasks running to exercise shutdown.
- `test_default_prompt_budget.py` checks the default rendered Chat system and tool catalog against 5,000 cl100k tokens. Test project instruction scope separately in `test_projects.py` and skill-name hints in `test_tool_action_contracts.py`.
- `test_history.py` covers automatic handoff selection, the blank-summary retry and summary message layout, utility budgets and archive retention. `test_responses_history.py` checks exact growing prefixes and replay-only extras references across reload and compaction. `test_plugin_skills.py` checks sandbox troubleshooting discovery.
- Run `pytest` for broad changes.
- Run `node --test tests/test_canvas_modes.mjs tests/test_component_moves.mjs` for workspace routing, close guards and retained component and extension moves; verify shared modal and isolated Save As rendering in a real browser.
- Run `node --test tests/test_file_browser_views.mjs` for independent chat/embedded views, selection, and shared browser configuration. Run `pytest tests/test_file_browser_actions.py tests/test_file_browser_navigation.py` for local Trash, ZIP, exact names, concurrent uploads and picker contracts.
- Run `node --test tests/test_canvas_resize.mjs tests/test_canvas_rail_drag.mjs` for live canvas shell resizing, deferred surface reflow, drag pointer ownership and cancellation cleanup; iframe interception also needs a real-browser drag check.
- Run `node --test tests/test_surface_keyboard.mjs tests/test_canvas_modes.mjs tests/test_desktop_lifecycle.mjs` for mobile-UA detection, soft-keyboard input lifecycle, canvas surface routing and Desktop VNC-canvas keyboard targeting.
- Run `node --test tests/test_mcp_scan_prompt.mjs` for MCP scan prompt placeholder filling and safe scan report rendering.
- Run `pytest tests/test_name.py` for narrow changes and mention any broader test gaps at closeout.
- Plugin Hub compatibility: `python -m unittest discover -s tests -p test_plugin_compatibility.py` and `node --test tests/test_plugin_compatibility.mjs tests/test_plugin_hub_welcome.mjs` cover manifest/version parsing and advisory install filtering/confirmation without installing plugins.
- Run `python -m unittest discover -s tests -p test_upload_filenames.py` for the dependency-free shared upload-name checks; `pytest tests/test_telegram_media_delivery.py` also covers attachment destination confinement.
- Run `node --test tests/test_onboarding.mjs` for onboarding defaults and completion staying in the original chat.
- Run `pytest tests/test_litellm_sdk.py -q` for LiteLLM/OpenAI upgrades. Its loopback provider exercises the installed SDK's sync/async calls, streaming, tool/state preservation, literal `[DONE]` text in streams, fallback, embeddings, and Anthropic cache markers without real keys or external requests.
- Run `pytest tests/test_framework_dependencies.py -q` for dependency migration changes; verify stale self-update environments, process restart, and already-current image installs.
- Self-update hooks and critical updater handoff: `pytest tests/test_self_update_hooks.py tests/test_self_update_runtime_sync.py tests/test_self_update_tag_filter.py`. Hook tests use isolated Git releases and real script subprocesses; they also run with `python -m unittest discover -s tests -p test_self_update_hooks.py` when pytest is unavailable.
- Run `pytest tests/test_boot_imports.py tests/test_migration_dotenv.py -q` for lightweight preparation, checked password persistence, lazy protocol imports and first-request access checks.
- Run `pytest tests/test_docker_python_runtime.py -q` for global Python installation, production bytecode and Node stripping, direct service launchers, and entrypoints without import-time dependency activation.
- Tuxee release integration: `test_tuxee_install.py` covers download/checksum/version failures, standard layout/locking and preservation of newer binaries; `test_tuxee_gateway.py` covers update JSON, authentication/CSRF, stale-cookie recovery and logout/reopen session renewal; `node --test tests/test_desktop_lifecycle.mjs` covers tab/canvas/modal reloads, docking and startup races. Pair with upstream's real update/restart browser fixture through the A0 gateway before shipping a release pin.
- `test_native_memory_store.py` covers model-change rebuild, transactional replacement, stale writers, failure-safe legacy recovery and filtered search past nearer records of other areas.
- `test_memory_episodes.py` covers episode recording with a real `History` and stubbed utility model and store: sequence ranges and spans, interval and response recordings, the marker after failures and after a look-back turn that stores nothing, short stretches going through the writer, a subordinate recording its own chat with its requests named as the superior's, recall skipping what superiors and subordinates wrote since the chat began, recall searching for the request text alone, and `load` by date filter without embedding. Folding runs against a real `NativeStore` with fake vectors: level and span, one transaction, the oldest five with spans that do not overlap, age per level, one fold per recording and per scope, and failures that leave the records in place. Auto-recall is checked to return the same facts with nearer episodes present.
- `test_memory_consolidation.py` covers a consolidation that times out storing the fragment as it came.
- `test_memory_fragments_scope.py` covers what fragment memorization reads with a real `History`: each turn once, a stopped or failed turn with the next one, the current turn after a restart or a rebuilt history, and leaving out what the memory tool returned.
- `test_memory_solutions_retired.py` covers the conversion of stored solution records to `main` in SQLite and legacy stores, recall with a config saved before the upgrade, and knowledge preload folders.
- ONNX changes require `test_local_embeddings.py`, `test_onnx_migration.py`, preload/factory tests and `integration_onnx_compatibility.py`: create synthetic fixtures with the old runtime, compare migrated records, float32 vectors and retrieval scores, test new inserts, then restart in a separate process. Never use private live databases.
- Image slimming requires a fresh base/application build, dependency checks, offline embeddings, archive extraction, Tuxee binary loading and a real OCI pull/unpack/guest execution check. Inspect the image before installing test dependencies so fixtures cannot hide missing runtime libraries.
- `test_worker_python_bootstrap.py` covers default/pinned interpreter selection and preserving existing worker environments. Verify image-Python workers with real SDK imports and `integration_guest_smoke.py` in fresh Docker/PRoot guests.
- Run `pytest tests/test_sandboxing.py tests/test_sandbox_builtin_image.py -q` for image pulls/imports, bundled defaults, lazy builds, cache validation, digest pinning, and sandbox lifecycle contracts.
- `test_proot_runtime.py` exercises fresh workspace parent modes and verifies on a Linux bind mount that upgrades preserve private workspace permissions, repair common traversal and migrate the built-in exchange. It covers custom default ACL inheritance, interrupted exchange migration, cross-UID exchange, sparse creation, copy-up, merged directory cursors, whiteouts and stopped Files reads. `test_sandbox_builtin_image.py` checks the stopped merged root used for OCI packaging.
- Sandbox data coverage in `test_sandboxing.py` and `test_time_travel.py` includes the instance `fs/` and `data` paths, workspace binds, retained files, per-guest history and explicit storage overrides. `test_backup_large_archives.py` checks default backups omit the runtime tree during traversal.
- Storage reporting: `pytest tests/test_sandbox_storage.py` and `node --test tests/test_sandbox_storage.mjs` verify scan-free lifecycle/status, explicit asynchronous measurement, ownership validation and independent UI controls.
- Run `pytest tests/test_sandbox_services.py tests/test_tunnel_plugin.py tests/test_tunnel_remote_link.py tests/test_csrf_tunnel_origins.py tests/test_sandboxing.py tests/test_code_execution_destinations.py tests/test_ws_csrf.py` for service sandbox/tunnel changes. Real PRoot/Cloudflare checks are separate from deterministic tests.
- Web search: `test_search_cli.py` covers provider routing, normalized hosted responses, key handling, and SearXNG locking, status and retry. `test_searxng_plugin.py` covers guest responses. `test_search_engine_tool.py` covers the `search_engine` tool CLI plumbing, result formatting and progress logging. `test_plugin_skills.py` covers web-search skill discovery and its `search_engine` declaration. Verify concurrent first-use queries, warm reuse and image-Python reuse separately in a disposable container; external engines may return CAPTCHA or rate-limit errors.
- Plugin worker coverage: `test_sandbox_workers.py`, Document Query, Whisper PCM, Kokoro/Paradee, browser regression and native desktop tests. Live guest installers/model inference/browser rendering are checked separately in disposable containers.
- Run `node --test tests/test_tts_service.mjs` for backend-triggered cold speech feedback, quiet warm playback, cancellation, provider rediscovery and fallback. Verify both real voices and saved speeds in a fresh container through the response Speak button.
- Run `test_browser_guest_policy.py` with the provisioned Browser guest’s image Python and `PYTHONPATH=/app`. It checks the effective policy in Chromium. Inspect the Xvnc startup window to verify visible infobar changes.
- Browser startup progress requires worker boot/lock-isolation tests, `test_browser_pipe.py` for real guest stage messages, the launch-failure mark with its single Restart Chromium toast and restart event, and context-scoped pending requests, and `node --test tests/test_browser_cold_start.mjs` for numbered stages, first-run subtitles, idle checks, duplicate clicks, lost-acknowledgement recovery, confirmed failure/retry, launch failures left to the toast, Restart Chromium, cleanup and late replies. `test_browser_tool_output.py` covers internal startup hints and watcher cleanup on success, failure and cancellation, without adding hints to agent-facing results. `test_browser_cdp.py` uses stand-in executables for the failed-launch causes, and `test_browser_agent_regressions.py` covers requests sharing one failed launch and damaged Preferences. Live UI checks must observe the Start button throughout a launch and viewer handoff. Installer dependency changes also need a fresh guest and real Chromium/HTML5 viewer check.
- `integration_guest_smoke.py` runs inside provisioned Telegram/mail guests with their real SDK/parser and mocked network transports, and in the Local TTS guest to exercise Paradee WAV encoding with SoundFile. WhatsApp callback, authentication and media bounds are covered by the Node bridge suite; live pairing/account behavior requires separate authorization.
- `test_browser_vnc.py` checks signed-session/origin admission, private credentials, asset traversal, binary proxy teardown and authenticated Xvnc launch. Native changes also require real noVNC input/clipboard/resize/dialog and fresh/warm sandbox measurements.
- Browser window changes require a live user-created tab handoff to a second chat and a window switch through the header. Clipboard changes require repeated text transfers through the interactive iframe and coverage of macOS Command shortcuts. Exercise layout-mismatched clipboard gestures and held modifiers with the viewer keyboard tests.
- Browser audio: `test_browser_audio.py` checks private sink/capture subprocess lifetime with stdlib unittest; `node --test tests/test_browser_audio.mjs` checks stereo samples, gain, buffering, mute and autoplay cleanup. Live checks measure playback through the viewer and verify mute survives iframe replacement. `test_browser_vnc.py` covers authenticated audio admission, silent gaps and capture teardown. Real Chromium audio requires the built native runtime.
- Browser performance changes also verify the image Python, reuse of a provisioned Chromium, the Debian package path on first use, no-op display sizing, retained GTK/font behavior, and fresh plus existing guest installers. Directfs changes need real non-root lifecycle/read-only/masked-mount checks in addition to the manager tests.
- Raw CDP tests in `test_browser_cdp_actions.py` cover browser, tab and nested target commands, event buffering and chat-scoped cleanup on the private pipe. Capture tests cover authored and declarative closed roots, bounded discovery, rendered slots and selector order under Trusted Types. `test_browser_dom_security.py` checks same-origin frame routing. `test_browser_tool_output.py` and `test_webui_plugin_process_types.py` cover compact cards, failure notices after truncation, and tab targeting without inline IDs.
- `test_tool_action_policy.py` checks Browser skill access and verifies that execution follows the actual tool after import fallback. `test_host_browser_connector.py` covers Browser contract registration, routing, and cancellation.
- `test_tool_policy.py` checks that ordinary prompt assembly leaves Browser tabs and page content on demand.
- `test_a0_connector_prompt_gating.py` covers Host Computer Use skill loading, connector readiness, saved whole-tool and action rules, and native action enums.
- `test_a2a_chat_tool.py` covers A2A skill loading and saved Tool Access IDs, plus remote discovery, explicit credentials, and conversation reuse. It also runs the real server and client around stub chats for simultaneous tasks, failure isolation, cancellation, and failure messages, and around real chats with a stand-in model for follow-ups.
- `test_tool_action_policy.py` covers callable tools and host editor permission checks. `test_remote_input_policy.py` exercises saved connector permissions through unified host execution, including an output request with reset.

## Child DOX Index

No child DOX files.

Real PRoot checks: `A0_PROOT_INTEGRATION=1 pytest tests/test_proot_runtime.py` in a disposable built image. Run them with default seccomp and no added capabilities. Check restored exchange group ownership, hardlink preservation, writes, renames and unlinks against both the peer guest and the immutable base.
