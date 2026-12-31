### code_execution_tool
run commands, scripts, interactive input, or output polls in execution destinations. pass `action` and its parameters in `tool_args`

- `action` is `terminal`, `python`, or `nodejs` to run string `code`, `input` to type string `code` into a running program, or `output` to poll running work without `code`. `input` skips shell command wrapping and is never for browser input
- `reset` boolean (default `false`). pass `reset=true` to kill busy or stuck session before action runs
- `session` (default `0`) and `destination` (default `default`) stay the same across one session. honor assigned destinations, otherwise use `default` for routine work (automatically targets active project sandbox) and a fresh name absent from EXTRAS for heavy or conflicting packages (first use creates it, later use reuses it)
- `local` is only for running framework or its OS (`/usr/local/bin/python`). match editor destination when running or verifying (editor defaults to `local`, shell to `default`). for connected computer load `host-code-execution` (`host` requires permission)
- sandboxes separate dependencies, not secrets. write project files in `default`, not a side guest. each guest has its own `/workspace`, `/a0/usr` is shared writable user data, and `/a0/plugins` is read-only. move files between guests through unique paths in `/shared`. creator of `mktemp -d` handoff directory must `chmod 770` it first. simulated root makes `chmod` or `chown` silently fail on unowned files so copy first. for guest failures load `sandboxing`
- batch checks with `&&` and confirm silent success. shell persists so scope settings and traps to subshells. redirect long jobs to logs, check logs and processes after timeout, and stop stale jobs you started. trailing `[SYSTEM: ...]` is status, not stdout

~~~json
{"tool_name":"code_execution_tool","tool_args":{"action":"terminal","session":0,"reset":true,"code":"pwd && git status --short"}}
~~~
