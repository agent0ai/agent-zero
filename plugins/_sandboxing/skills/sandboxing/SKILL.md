---
name: sandboxing
description: "Agent Zero PRoot sandboxes: mounts, permissions, packages, persistence and execution failures."
tags: [sandbox, proot, mounts, permissions]
trigger_patterns:
  - sandbox permission denied
  - sandbox mount
  - sandbox image
  - PRoot error
  - sandbox networking
  - sandbox persistence
---

# Working in Agent Zero sandboxes

Use this for setup beyond ordinary project commands or for troubleshooting. Check the current destinations and tool permissions first. Respect assigned destinations. A sandbox separates dependencies, **not secrets or hostile code**. It shares the kernel and may see user files, sockets and the network. Never dump the environment or credentials.

## Pick the right filesystem

- Active project: `default` opens its own sandbox in the writable project folder. Use the same destination for execution and file edits. A named guest is not automatically bound to this project.
- Other tasks: reuse `default`. For heavy one-offs or dependency conflicts use a fresh name as `destination` throughout the task; no separate create call needed. `sandbox:<name>` disambiguates reserved names. Do not solve guest errors by switching to `local` or a connected host.
- `sandbox` actions `list` and `inspect` identify the guest, image, mounts and state. Use `doctor` for startup failures. Inspect before resetting, stopping or replacing anything. Session reset and stop/start do not clear installed packages. For a broken environment, back up needed guest files and record mounts and image before requesting approval to delete and recreate. Reapply only custom mounts, not the automatic `/workspace`, `/shared`, `/a0/usr` or project bindings. Verify the replacement with the failing command.
- `/workspace` is the guest's normal working directory outside projects. Its managed data survives stop, expiry and ordinary guest deletion; recreating the same name can reconnect old data. Use a fresh name for a clean test. Deleting a project can remove its sandbox data too.
- `/shared` exchanges files **across guests**. Use a unique subdirectory, not secrets. `/a0/plugins` is read-only. `/a0/usr` is Agent Zero's real user data, writable from every guest: edits there are real. A writable bind edits the real files.
- Guest-installed packages and private filesystem changes survive stop/start, not guest deletion or expiry. `/tmp` and `/run` are cleared on stop. Save deliverables to the requested durable location and verify them from the receiving side before cleanup.

## Diagnose the symptom

1. **Wrong path, missing file or command:** check `pwd`, `command -v` for the required program and `stat` on just the relevant paths. Confirm the editor, shell and polling calls use the same destination. Session numbers are local to each destination. Don't assume the framework's Python path or packages exist in a guest.
2. **Permission denied or unchanged mode:** PRoot reports simulated root. `chmod`/`chown` may succeed without changing unowned files. Check with `stat -c '%a %u:%g %n' -- FILE`. Run a readable script via its interpreter, or copy it to a new guest-owned file and verify permissions there. A file under `/a0/usr` that was created private, extracted or re-moded outside the guest after it started opens once the guest restarts: `sandbox` `stop`, then `start`. Private keys and `.ssh` folders there stay closed to guests: use them with `destination=local`. Don't overwrite a bind just to bypass permissions, recursively change ownership, or loosen access to secrets.
3. **Package not found after install:** check `python -c 'import sys; print(sys.executable)'` and `python -m pip --version` using the intended interpreter. For conflicts, run `python -m pip check` and reproduce the specific failed import. A clean dependency check alone cannot rule out runtime incompatibilities. Check version constraints and trusted package sources before recommending a fix. Prefer the project's lockfile and environment. Install only authorized dependencies in the guest, then verify the import or executable there. For a virtual environment use its absolute interpreter path across sessions.
4. **Install or service fails:** check the first relevant error, network mode and available disk space. `network=none` denies new non-Unix sockets; don't bypass it. PRoot is not a VM: avoid kernel mounts, privileged operations, Docker daemons and service-manager assumptions. Prefer a foreground process with a second session for testing. If a required capability is unavailable, state the blocker.
5. **Command seems stuck:** poll with `action=output` on the same destination and session; don't repeat a potentially mutating command. Check for input prompts, bounded logs or a running process. Use a subshell for temporary shell options and cleanup traps. A session reset can terminate work; stop only jobs you own.

## Custom images and mounts

Use a new guest for a different base image. Existing guests pin a digest even if the image tag changes. Images need `/bin/sh` and `/bin/bash`, and `python3` for file transfers. Image startup commands are ignored. For a missing bind, verify the original source still exists before restarting. Bind only the required existing absolute non-symlink directory, read-only by default. Use an absolute guest target outside `/proc`, `/dev`, `/sys`, `/etc` and `/shared`. Do not bind a host root or expose service sockets.
