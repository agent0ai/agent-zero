### code_execution_tool
Run terminal, Python, or Node.js commands.

Arguments in `tool_args`:
- `runtime`: `terminal`, `python`, `nodejs`, or `output`
- `destination`: target from EXTRAS; default `default`
- `code`: command or script code
- `session`: terminal session id; default `0`
- `reset`: kill a session before running; `true` or `false`

Rules:
- With an active project, work in `default`: the project's own sandbox, where the project folder is writable.
- Honor assigned destinations. Otherwise use `default` for routine work, a fresh name for heavy or conflicting dependencies, `local` only for the running framework or its OS.
- In a sandbox `root` is simulated: `chmod` and `chown` on files it does not own report success and change nothing. To change such a file's mode, first replace it with your own copy: `cp f f.new && mv f.new f`.
- Save needed results outside the sandbox before deleting it, or let it expire.
- Use the same destination and session for commands, input, polling, and reset.
- Put the command or script in `code`.
- Use `runtime=output` to poll running work.
- Use `input` for interactive terminal prompts.
- If a session is stuck, call this tool again with the same `session` and `reset=true`.
- Do not claim success from timeout output or a still-running command.
- When counting files, prefer `find` over `ls` so hidden files and type filters are handled.

Examples:

`{"tool_name":"code_execution_tool","tool_args":{"runtime":"terminal","session":0,"reset":false,"code":"ls -1 /tmp | wc -l"}}`

`{"tool_name":"code_execution_tool","tool_args":{"runtime":"python","session":0,"reset":false,"code":"import os\nprint(os.getcwd())"}}`

`{"tool_name":"code_execution_tool","tool_args":{"runtime":"output","session":0}}`
