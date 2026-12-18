### code_execution_tool
Run `code` (string) with `runtime` terminal, python or nodejs. Use `/usr/local/bin/python` for local Python scripts. `session` defaults to 0; keep its `destination` and number for input, polls and reset.
- Follow EXTRAS destinations. Use `default` for active project work, a named temporary sandbox for ad hoc tasks, `local` only for the running framework or its OS. Sandboxes separate dependencies, not security, and are created or woken on first use. Writable: project, `/workspace`, `/shared`; other `/a0/usr` paths and `/a0/plugins` are read-only. Root is simulated: `chmod`/`chown` on unowned files silently do nothing, so copy them first. Save results before expiry; for setup or unfamiliar guest failures load `sandboxing`. For connected computers load `host-code-execution`; `destination=host` requires permission.
- Batch short checks; use `&&` and print a confirmation after silent tests. Shell state persists: scope temporary settings and cleanup traps to a subshell. For long jobs redirect logs, poll with `runtime=output` without resending code. Trailing `[SYSTEM: ...]` is status, not stdout. Inspect logs/processes after timeout. Use `input` for prompts; `reset=true` kills a stuck session. Stop stale jobs you started.
~~~json
{"tool_name": "code_execution_tool", "tool_args": {"runtime": "terminal", "code": "pwd; git status --short"}}
~~~
