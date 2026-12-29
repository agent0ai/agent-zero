### code_execution_tool
Run string `code` with `runtime` terminal, python or nodejs. Honor assigned destinations; otherwise:
- `destination` defaults to `default` for routine work (including reading `/a0/usr`) and automatically targets the active project's own sandbox. For heavy one-offs or conflicting packages, never reuse an existing guest: pick a `destination` name absent from EXTRAS; first use creates it. Reuse it for that task.
- For the running framework or its OS only, set `destination=local` (`/usr/local/bin/python`). Match the editor destination when executing or verifying: editor defaults to `local`, shell to `default`. Connected computer: load `host-code-execution`; `host` requires permission.
- Sandboxes separate dependencies, not secrets. Write project files in `default`, not a side guest. Each guest has its own `/workspace`; transfer via unique paths in `/shared`. `mktemp -d` creates a private directory: the creator must `chmod 770` it before handoff. `/a0/usr` is real user data, writable from every guest; `/a0/plugins` is read-only. Simulated root: `chmod`/`chown` silently fail on unowned files; copy first. For guest failures load `sandboxing`.
- Batch checks with `&&`; confirm silent success. Shell persists: scope settings/traps to subshells. Keep destination and `session` (default 0) for `input`, `runtime=output` polls and `reset=true` (kills stuck session). Redirect long jobs to logs; poll without resending code. Trailing `[SYSTEM: ...]` is status, not stdout. Check logs/processes after timeout. Stop stale jobs you started.
~~~json
{"tool_name": "code_execution_tool", "tool_args": {"runtime": "terminal", "code": "pwd; git status --short"}}
~~~
