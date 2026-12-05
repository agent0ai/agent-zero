# Agent Client Protocol

`_a0_acp` is the bundled Agent Client Protocol bridge. ACP-capable editors
start the local connector with:

```bash
a0 acp --host http://localhost:32081
```

The connector owns editor-hosted files and terminal access. The Agent Zero
runtime owns ACP session metadata, history and modes. Sessions expose `mode`
and `agent_profile` as ACP session config options; `_meta["a0.agent_profile"]`
on `session/new` picks the initial profile.

On startup, Agent Zero removes retired `usr/plugins/a0_acp` installations and
their project or agent overrides. The bundled `_a0_acp` configuration is kept.
