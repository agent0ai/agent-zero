### code_execution_tool
run terminal, Python, or Node.js commands. pass `action` and parameters in `tool_args`

- `action` is `terminal`, `python`, or `nodejs` to run string `code`, `input` to type string `code` into interactive program, or `output` to poll running work without `code`
- `reset` boolean (default `false`). pass `reset=true` to kill busy or stuck session before action runs
- `session` (default `0`) and `destination` (default `default`) stay same for commands, input, polling, and reset. honor assigned destination, otherwise use `default` for routine work (active project sandbox where project folder is writable), fresh name from EXTRAS for heavy or conflicting dependencies, or `local` only for running framework or its OS
- in sandbox `root` is simulated so `chmod` and `chown` on unowned files report success and change nothing. to change mode of such file copy it first with `cp f f.new && mv f.new f`
- save needed results outside sandbox before deleting it or letting it expire
- do not claim success from timeout output or a still-running command
- when counting files prefer `find` over `ls` so hidden files and type filters are handled

Examples:

`{"tool_name":"code_execution_tool","tool_args":{"action":"terminal","session":0,"reset":false,"code":"ls -1 /tmp | wc -l"}}`

`{"tool_name":"code_execution_tool","tool_args":{"action":"python","session":0,"reset":false,"code":"import os\nprint(os.getcwd())"}}`

`{"tool_name":"code_execution_tool","tool_args":{"action":"output","session":0}}`
