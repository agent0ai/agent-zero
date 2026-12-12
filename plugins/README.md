# Agent Zero - Core Plugins

This directory contains the system-level plugins bundled with Agent Zero.

## Directory Structure

- `plugins/`: Core system plugins. Reserved for framework updates — do not place custom plugins here.
- `usr/plugins/`: The correct location for all user-developed and custom plugins. This directory is gitignored.

## Documentation

For detailed guides on how to create, extend, or configure plugins, refer to:

- [`plugins/AGENTS.md`](AGENTS.md): Bundled and custom plugin architecture, manifest format, extension points, banners, and Plugin Index submission rules.
- [`docs/developer/plugins.md`](../docs/developer/plugins.md): Human-facing developer guide covering the full plugin lifecycle.
- [`AGENTS.md`](../AGENTS.md): Main framework guide and backend context.
- [`skills/a0-create-plugin/SKILL.md`](../skills/a0-create-plugin/SKILL.md): Agent-facing authoring entrypoint with implementation, review, and contribution references.
- [`skills/a0-manage-plugin/SKILL.md`](../skills/a0-manage-plugin/SKILL.md): Find useful Index plugins and manage installation, configuration, and lifecycle.

## What a Plugin Can Provide

Plugins are automatically discovered based on the presence of a `plugin.yaml` file. Each plugin can contribute:

- **Backend**: API handlers, tools, helpers, named lifecycle extensions, and implicit `@extensible` hooks under `extensions/python/_functions/...`
- **Frontend**: HTML/JS UI contributions via core extension breakpoints
- **Settings**: Isolated configuration scoped per-project and per-agent profile
- **Activation**: Global and scoped ON/OFF rules via `.toggle-1` and `.toggle-0` files, including advanced per-scope switching in the WebUI
- **Agent profiles**: Plugin-distributed subagent definitions under `agents/<profile>/agent.yaml`

Backend extension layouts:
- `extensions/python/<point>/` for named lifecycle hooks
- `extensions/python/_functions/<module>/<qualname>/<start|end|wrap>/` for implicit `@extensible` hooks

Existing `start` and `end` extensions keep their mutable `data` dictionary. An optional `wrap` extension surrounds both hooks and the function. The first file in discovery order runs outermost. For an async target, a wrapper can hold a resource throughout the call and release it on cancellation.

```python
from helpers.extension import Call, Extension

class LimitConcurrency(Extension):
    async def execute(self, call: Call, proceed):
        async with self.agent.get_data("my_plugin_semaphore"):
            return await proceed()
```

This example assumes the plugin has initialized its semaphore. Use `def execute` and `return proceed()` for a synchronous target. Each invocation of `proceed()` repeats the enclosed hooks and function, so only retry operations that are safe to repeat. See [the function hook contract](../helpers/extension.py.dox.md).

Do not use the retired flattened `extensions/python/<module>_<qualname>_<start|end>/` form.

## Plugin Manifest

Every plugin requires a `plugin.yaml` at its root:

```yaml
name: my_plugin              # required for community plugins
title: My Plugin
description: What this plugin does.
version: 1.0.0
settings_sections:
  - agent
per_project_config: false
per_agent_config: false
always_enabled: false
```

## Plugin Script (`execute.py`)

Plugins can include an optional `execute.py` at the plugin root for separate, explicitly requested manual operations such as exporting a diagnostic report. Users trigger it from the Plugin List UI. Setup, dependency installation, required initialization, update migrations and uninstall cleanup belong to lifecycle hooks, never a mandatory Execute or post-install step.

Guidelines:
- Treat it as a manual plugin script, not as the primary way to use the plugin
- Prefer making it safe to rerun, or detect state and explain why a rerun is not appropriate
- Return `0` on success and print progress messages for user feedback
- Use `hooks.py` instead when the behavior is framework-internal or should happen automatically

## Runtime Hooks (`hooks.py`)

Plugins can also include an optional `hooks.py` at the plugin root. The framework loads it on demand and can call exported hook functions by name through `helpers.plugins.call_plugin_hook(...)`.

- `hooks.py` runs inside the **Agent Zero framework runtime and Python environment**.
- Hooks own install/update/uninstall through framework APIs and may delegate guest provisioning to automatic worker setup at first use or enablement/startup when readiness is needed.
- Prefer existing sandboxes for plugin-owned dependencies; keep lightweight tools, hooks, configuration and authenticated API/UI adapters in the framework. Follow [Choosing dependency location](../docs/developer/plugin-sandboxes.md#choosing-dependency-location) for worker interfaces, guest installers and cleanup.
- `sys.executable -m pip install ...` in a hook installs into Agent Zero's environment. Use main-environment dependencies only for code that must run there, document the concrete need and keep them minimal. Hooks running there do not justify installing guest libraries there.

In Docker, `hooks.py` and local Python execution share the official image's global Python environment; sandbox destinations retain their own environments.

For scheduled maintenance, register a `ScheduledTask` with `plugin_name` set to the plugin's name and provide `run_scheduled_task(task, cancel_event)` in `hooks.py`. The scheduler calls the hook in a framework worker thread, without creating an agent chat or calling a model. Return a string for the task's result and check `cancel_event` during long operations. The plugin must be enabled; missing handlers fail rather than falling back to an agent.

Register tasks idempotently and preserve user edits, disabled schedules and deletion. [A0Cleaner](_a0_cleaner/README.md) is a working example with an editable weekly task, persistent results and an actionable notification.

### Configuration Hook Context

Configuration hooks can distinguish why settings are being read or saved. Pass
`caller="ui"` or `caller="agent"` to `get_plugin_config(...)` or
`save_plugin_config(...)`; calls without it keep the compatible default,
`"api"`.

The hook receives this as `hook_context={"caller": ...}`:

```python
def get_plugin_config(default=None, hook_context=None, **kwargs):
    caller = (hook_context or {}).get("caller", "api")
    if caller == "ui":
        return redact_for_display(default)
    return default
```

Existing hooks need no change: hooks that ignore `hook_context`, including
strict signatures without `**kwargs`, retain their previous behavior. Use the
context only for behavior selection in plugin-controlled flows; it is not an
authorization boundary. A `config.html` alone does not set the caller; the
backend code loading or saving that configuration must pass it explicitly.

## Plugin Index & Community Sharing

The **Plugin Index** at https://github.com/agent0ai/a0-plugins is the community-maintained registry of plugins available to all Agent Zero users.

To share a plugin with the community:

1. Create a standalone GitHub repository with the plugin contents at the repo root. The runtime `plugin.yaml` must include a `name` field matching the intended index folder name. Add a `LICENSE` file at the repo root (required for Plugin Index listings so users have explicit terms of use).
2. Fork `https://github.com/agent0ai/a0-plugins` and add a folder `plugins/<your_plugin_name>/` containing a separate index manifest named `index.yaml` (not `plugin.yaml`):

```yaml
title: My Plugin
description: What this plugin does.
github: https://github.com/yourname/your-plugin-repo
tags:
  - tools
```

Optional additional fields: `screenshots` (up to 5 image URLs).

3. Open a Pull Request. CI validates the submission; a maintainer reviews and merges.

Note: The index `index.yaml` is a **different file with a different schema** from the runtime `plugin.yaml`. Folder names use `^[a-z0-9_]+$` (underscores, no hyphens) and must match the `name` field in the remote `plugin.yaml` exactly.

## Plugin Hub

Agent Zero now includes a built-in Plugin Hub flow through the always-enabled **Plugin Installer** plugin. From the **Plugins** dialog, users can either open the **Browse** tab or click **Install**, which opens the installer modal on its own **Browse** tab.

The Plugin Hub surfaces Plugin Index entries directly in the UI and lets users search, filter, inspect, and install community plugins without leaving Agent Zero.
