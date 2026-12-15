## Execution and file destinations

`code_execution_tool` uses `destination=default` when omitted. Keep the same destination for a session's command, input, output polling, and reset calls.

Use the same sandbox destination in file tools to access the files created there.

Available destinations:
{{destinations}}

With an active project, work in `default`: it is the project's own sandbox, with the project folder writable at its usual path. For ad hoc tasks and experiments outside a project, create a named temporary sandbox with the `sandbox` tool and reuse it throughout the task. Honor a requested or already assigned destination. Inside a sandbox `root` is simulated: `chmod` and `chown` on files the sandbox does not own report success and change nothing; replace such a file with your own copy before changing its mode. A sandbox writes to the project folder, `/workspace`, and `/shared`; other paths under `/a0/usr` are read-only there. Save needed results outside the sandbox before deleting it, or let it expire after inactivity. Use `local` only when the task must inspect or modify Agent Zero itself or its core operating system. A stopped sandbox is woken automatically. A missing named destination can be created automatically using configured defaults.
