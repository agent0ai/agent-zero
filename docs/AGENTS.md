# Documentation DOX

## Purpose

- Own human-facing documentation, screenshots, setup guides, developer guides, and documentation assets.
- Keep docs accurate to current source behavior and practical user workflows.

## Ownership

- `README.md`, `quickstart.md`, `guides/`, and `setup/` cover user-facing setup and workflows.
- `guides/local-folders.md` owns Docker bind-mount examples and persistence guidance, including the named volume that keeps `/a0/sandboxes` across container replacement; `guides/launcher.md#workspace-storage` owns Launcher storage choices and folder mappings.
- `guides/opencode.md` owns the fresh-instance OpenCode Go provider-plugin journey, with real captures under `res/usage/opencode/`. Onboarding shares its model-gate image. Keep model IDs tied to the provider's current catalog and distinguish verified setup from untested model responses.
- `guides/codex.md` owns ChatGPT device-code permission, Codex account sign-in, Main/Utility selection and continuation in the original chat. Its real captures under `res/usage/codex/` must hide account identities and device codes; reuse the current onboarding-ready capture. Link it from the README, docs index and Onboarding.
- `developer/` covers compact developer references. `developer/plugin-sandboxes.md` owns plugin worker integration; runtime prerequisites and Linux smoke checks live in `plugins/_sandboxing/README.md`.
- `developer/plugins.md` owns the optional `plugin.yaml:a0_version` syntax and advisory Plugin Hub compatibility behavior; authoring guides and skills link to that specification.
- `developer/local-socket.md` owns local Unix-socket startup, handler authoring, CLI usage and protocol/access limits.
- `plans/` covers implementation plans, migration notes, and staged technical roadmaps.
- `res/` contains documentation images and other documentation assets.
- `guides/coding-agents.md` owns ACP delegation to coding agents (requirements, asking, account rules, troubleshooting) and editor setup with `a0 acp`. Keep its agent list, permissions and settings labels aligned with `plugins/_a0_acp/` and its skill. Captures under `res/usage/coding-agents/` come from the Instance tab in A0 Launcher and hide personal paths and private plugins.
- `guides/migrate-agents.md` owns the real Pi, Hermes and Claude Code CLI export, preview, import, file-copy and continuation journeys, with neutral captures under `res/usage/migration/`; source-format and parser contracts stay in the bundled Migrate Agents plugin. The migration and usage guides share the sidebar message-search capture and describe its loaded-conversation/filter limits.
- `quickstart.md` owns the install-to-first-result journey. `guides/usage.md` owns Welcome layout recovery, Files selection and transfers, chat controls, and goals; `guides/agent-profiles.md` owns whole-tool and individual-action permission guidance.
- `setup/installation.md` and the root README share the Launcher download release and first-message, model-setup, same-chat sequence with the website Installation page. Keep optional Host access after the first result, persistent storage distinct from backups, and local Docker commands paired with their browser URLs. Reuse the verified kickoff-plan example in installation and quickstart; preserve existing manual-install and upgrade anchors.
- The root README recommends Launcher for desktops and keeps A0 Install visible for servers and shell access, followed by shared first-message steps. Its Launcher installation screenshot is `res/usage/launcher/launcher-installation.png`; present Apple Silicon as the primary Mac download and label Intel for Intel Macs only. Keep direct Docker and troubleshooting in the "Other install options" accordion; link to the installation guide for scripted setup.
- `guides/onboarding.md` covers provider selection and completion: the final Continue action closes the wizard and keeps the existing chat. Keep its Codex Main/Utility suggestions aligned with OAuth provider metadata.
- `guides/projects.md` owns project creation, instructions, activation, the project agent and Git cloning at creation or from Edit project. Keep its Git section aligned with the website Projects page; captures under `res/usage/projects/` hide optional plugin controls.
- `guides/telegram.md` owns private-bot setup, access versus administrator lists, scoped bot ownership, groups, webhooks, and upgrade recovery. Keep it aligned with the website Telegram guide and the bundled plugin; captures under `res/usage/telegram/` show unsaved neutral drafts with complete dialog frames and breathing room, never credentials.
- `guides/cleaner.md` owns A0Cleaner's automatic defaults, notifications, scheduling, manual review, and custom folders. Keep it aligned with the website Cleaner guide and bundled plugin. Captures under `res/usage/cleaner/` retain complete panels; the toast uses a saved maintenance result and the custom-folder example is unsaved. Link the guide from the docs index and Usage.
- `guides/task-scheduler.md` owns end-to-end form and natural-chat task creation, cron fields, dedicated/shared conversations, task controls, and missed runs. Keep it aligned with the website Task Scheduler guide and current controls; do not imply Reset State starts/stops work or that scheduled chats expose the ordinary Stop button. Captures under `res/usage/tasks/` show neutral example tasks with complete forms and dialogs. Link it from the docs index, Usage, and A0Cleaner.
- Shared Web UI captures under `res/usage/webui/` must show real, optimized, neutral demo state without personal paths, account identities, or community controls presented as built-in features.

## Local Contracts

- Prefer local docs for practical workflows and direct users to DeepWiki for source-linked internals when appropriate.
- Do not document secrets, private deployment details, unreleased credentials, or user-specific runtime state.
- Screenshots and assets must be relevant to the documented UI state and should be updated when UI changes make them misleading.
- Frame screenshots with comfortable padding and enough of the window or dialog to orient the reader. Avoid crops that hug text or cut off controls; inspect them at their rendered documentation size.
- Keep links relative inside the docs tree unless they intentionally point to external community or reference resources.

## Work Guidance

- Update docs in the same change when user-visible behavior, setup steps, settings names, plugin workflows, or UI labels change.
- Keep user guides task-oriented and avoid duplicating architecture contracts already owned by source-adjacent DOX files.
- When editing screenshots or binary assets, avoid unrelated metadata churn.

## Verification

- Check changed internal links manually or with an available link checker.
- For setup or Docker docs, verify commands against current scripts and Docker files.

## Child DOX Index

No child DOX files.
