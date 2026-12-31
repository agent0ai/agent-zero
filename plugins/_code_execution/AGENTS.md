# Code Execution Plugin DOX

## Purpose

- Own terminal, Python, and Node.js code execution through destination-aware persistent sessions.

## Ownership

- `tools/` owns the code execution tool.
- `helpers/` owns local shell and TTY session management.
- `prompts/` owns session, routing, sandbox write-limit, simulated-root and execution instructions with one terminal example; destination extras carry only the live destination list.
- `default_config.yaml`, `plugin.yaml`, `extensions/`, and `webui/` own settings, metadata, hooks, and UI config.

## Local Contracts

- Connected-host commands and input use `code_execution_tool` with `destination=host`, the connector permissions, and the bundled action policy. The retired `input` tool is now `action=input` (`code` holds the keyboard text). Legacy `plugin:_code_execution:input` and `input_remote` permissions still govern it.
- Local workdir creation resolves development paths with `files.fix_dev_path`. Local and sandbox sessions share terminal output cleaning in `helpers.strings.clean_string`. Honor a saved or environment-configured legacy SSH selection by declining local execution until the old selection is cleared.
- `extensions/webui/get_process_step_types/code-exe-types.js` registers `code_exe` as a process-step type so raw-log grouping matches the plugin's message renderer.
- `extensions/python/tool_step_description/_10_code_execution_step.py` owns the streamed step label for this tool (`Writing Python code...`, `Writing terminal command...`, and so on), keyed on `tool_args.action`.
- The hook receives a mutable `ctx` with `tool_name`, `tool_args`, and the default `Using <humanized tool name>...` step. Ignore foreign tool names and leave incomplete arguments on the default. The compact tool_args length `(N)` is appended centrally to every refined step, so this extension must not add its own counter.
- Keep command previews compact in rendered execution output. `code-exe-handler.js` restores a matching command prefix from the already-masked `kvps.code` for Copy Output and step details, preserving command whitespace and the output body. Existing log size limits remain; copying cannot recover text already discarded by those limits.
- Normalize logged `code` to display text before title and copy operations. Rejected malformed arguments can remain in stored logs; streaming and replay must render them without changing the original arguments.
- Keep session concurrency, timeout, streaming, and reset behavior predictable.
- Record the resolved destination and session in code execution logs for step details, including omitted session defaults; every step heading and the default rendered command title share one `[destination/session]` prefix, while a backend `title` log value still replaces the rendered command text. Connected-host output is written to the step's log content and heading while the host streams it, then replaced by the final result; both also pass through `set_progress`, so `tool_output_update` extensions see host output as they see local output. A `title` log value, set by a backend extension that knows what the code does, replaces the raw code in the step title.
- Execution and input actions (`terminal`, `python`, `nodejs`, `input`) selected through the `action` argument require a string `code` argument. Reject missing or non-string code with `RepairableException` before configuring or resetting shells. `output` polling does not require `code`, and polling an unopened session probes `prepare_state()` without `session` so it never opens a shell. Verify with `tests/test_code_execution_arguments.py`.
- Tool prompts document `reset` as an optional boolean with default `false`, and the bundled schema requires `action` only. `reset=true` resets a session before a `terminal`, `python`, `nodejs`, or `input` action runs. An action outside the contract, `reset` included, raises `RepairableException` before any shell work. Enforced by `tests/test_responses_tools.py` and `tests/test_code_execution_arguments.py`.
- `action=input` sends raw `code` to the running session without shell command wrapping and without busy-session refusal. Only this action path sets `allow_running` internally. A model-supplied `allow_running` argument is ignored.
- A direct parallel code job retains its worker and loop-bound shell until the command ends or is cancelled. Output timeouts publish model-facing progress to the registered job and continue polling; callers use parallel job IDs. Close parallel shells explicitly on that worker loop on completion or cancellation, including partially connected shells. Top-level sessions retain their ordinary timeout/output/reset behavior.
- Tool-managed local and guest Bash sessions use a random prompt marker carrying the previous exit status. Parse it before cleaning, across reads and output polls. Only PowerShell, legacy sessions and a shell nested in the managed one, such as an `ssh` login or `bash`, use prompt patterns. A nested shell never prints the marker; it is recognized by the raw mode it puts the terminal in, and receives commands as typed text. Keep dialog detection and raw keyboard input separate.
- Run commands through one quoted Bash evaluation in the persistent destination shell. Encode long or multiline input in short continued lines. Preserve state, exit status, and strict-mode shell exit. Ctrl+C interrupts the running command without submitting a second line.
- Keep TTY imports usable after stdin reads. Disable IPython terminal titles so control sequences do not pollute tool results.
- Decode incrementally through EOF. Bound unread PTY backlog and retained output, preserving the head and tail. Use monotonic deadlines and wait on the first output chunk before draining bursts.
- Treat shell exit as command completion even when no final prompt appears. Managed Bash reports its exit through an `EXIT` trap, because background jobs keep a sandbox terminal open after it; a command that replaces the trap is noticed when those jobs end. Recreate a terminated session before its next command.
- An output poll for a destination and session this chat never opened answers at once, opens no shell, and names the sessions with a running command. A fresh managed shell records its startup status, so a poll right after a reset also returns at once. Existing idle sessions still return late output from background jobs. Verify with `tests/test_code_execution_arguments.py` and `tests/test_code_execution_bash.py`.
- Terminal reset/close must not hang on foreground commands or shells that ignore SIGTERM.
- Every PTY starts at a fixed 80x25, matching winpty; a 0x0 size makes spinner CLIs loop forever.
- POSIX PTY I/O is nonblocking. The existing write/drain interface buffers partial writes and yields while the terminal is full; cancellation discards the shell only while POSIX input bytes remain unsent. Fully drained sends retain the shell and its state.
- TTY destruction uses best-effort `kill()`, never nested event-loop execution; explicit close retains awaited cleanup. On POSIX both send TERM and hang up the terminal, because interactive Bash ignores TERM alone and only a Bash that leaves by itself ends its background jobs.
- Windows cleanup uses the native process methods without looking up POSIX-only signals; the pywinpty adapter passes SIGTERM for forced termination. POSIX close retains process-group TERM-then-KILL escalation, except that a sandbox launcher only receives TERM: it stops its guest itself, and killing it orphans the guest.
- Local sessions must synchronously release their owned process when discarded. `AgentContext` remove/reset start hooks kill every agent's persistent local and sandbox shells through the tool's `kill_context_shells`; verify with `tests/test_code_execution_shell_cleanup.py`.
- Resolve `destination=default` through registered destination extensions. Guide ordinary work to the default sandbox, project work to the active project's own sandbox, and reserve `local` for tasks requiring direct access to the running framework or its operating system. Use fresh names for dependency conflicts and unique `/shared` paths to return results to the project guest. The creating guest must grant group access to private `mktemp -d` handoff directories. Describe sandboxes as dependency separation, never as a security boundary. Connected-host routing reuses the authenticated connector transport.
- Key persistent sessions by destination and session id so output, input, and reset cannot cross execution boundaries.
- Do not hardcode secrets or local user paths.
- Direct local POSIX Python snippets run IPython with the framework's `sys.executable`; Windows and sandbox sessions use the target's `ipython` command.

## Work Guidance

- Preserve long-running command output retrieval and busy-session guards when changing execution flow.

## Verification

- In a disposable v3 image, run `A0_PROOT_INTEGRATION=1 /usr/local/bin/python -m pytest tests/test_code_execution_bash.py tests/test_tty_session_io.py` for managed local and PRoot sessions.
- Smoke-test terminal, Python, Node.js, output polling, and reset paths after tool changes.
- Run `pytest tests/test_webui_plugin_process_types.py -q` for compact execution previews, full stored command copying, and streamed action updates.

## Child DOX Index

No child DOX files.
