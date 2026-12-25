# Sandboxing Plugin DOX

## Purpose

- Own PRoot/UID/CoW sandbox lifecycle, execution, destination discovery, and management UI.

## Ownership

- `webui/thumbnail.jpg` owns the 256×256 plugin catalog artwork, kept below 20 KB.

- `helpers/images.py` owns daemonless Docker/OCI pull, local Docker archive import, unpacking, digest-pinned image cache metadata, image last-use tracking, and safe cache deletion.
- `helpers/builtin_image.py` owns OCI packaging and the lazy PRoot build of `agent-zero-sandbox:5` using `docker/sandbox/install.sh`.
- `helpers/manager.py` owns validation, launcher configuration, runtime state, bindings, sandbox/image references, expiry, and safe deletion.
- `helpers/runtime.py` owns resolved plugin configuration and the process-local manager.
- `helpers/shell.py` owns interactive PRoot terminal sessions.
- `skills/sandboxing/SKILL.md` owns on-demand setup and troubleshooting for PRoot, mounts, packages, persistence, sessions and images. The code execution tool prompt points to this skill for unfamiliar failures.
- `tools/`, `api/`, `prompts/`, `extensions/`, and `webui/` expose the manager without duplicating lifecycle logic. Describe types by idle expiry. Automatic creation makes the configured default sandbox and project sandboxes permanent and other sandboxes temporary. An explicit type takes precedence.

## Local Contracts

- The sandbox tool chat step uses `SBX` and renders only the action and supplied name.

- The Sandboxes panel opens persistent non-service roots in Files via the managed read-only Sandbox provider. Browse and download without starting a guest or following guest symlinks, including when names are concurrently replaced. The managed workspace is visible. Explicit bind mounts and transient runtime trees are outside this view. Pin connection IDs to the instance and sandbox creation time. The provider uses the same base, upper and whiteouts as the runtime.

- Agent file transfers run the bounded standard Python file helper inside the selected guest. Exclude plugin service sandboxes and preserve guest mount permissions. Custom images need `python3` for this feature.

- Invoke PRoot via the stdlib process supervisor with argument arrays and shell=False. Guest shell text is never evaluated by the host.
- Trusted callers of the Python manager can supply an open binary file as `exec` standard input. It stays outside argv and execution metadata. The caller owns the file and capture and timeout limits still apply.
- Never use a Docker socket, nested daemon, SSH server, KVM, or an unvalidated sandbox path.
- Pull images through `skopeo` and unpack them through `umoci` with argument arrays, bounded output, timeouts, and no shell. Use `umoci raw unpack` and `raw runtime-config --rootfs` on the same verified layout. Guests consume the filesystem and OCI environment. Registry credentials may only be referenced through a configured auth file.
- Local `docker save` archives enter the same cache through `helpers.sandbox import-image`; inspect and unpack a private archive copy, preserve validation/size limits, and never access a Docker socket. A cache-only reference must be reimported if evicted.
- Resolve the built-in default from the image cache, then `/opt/agent-zero/sandbox-image-v5`. If missing or invalid, build it on first use in a private temporary PRoot sandbox from official Python/Node images. Serialize this through the image-cache lock, use a separate temporary source cache, run no host package installers, and publish only validated results. Do not eagerly build on startup or config reads; restoring an existing standalone sandbox may recover its base in the background.
- A rebuilt image must match an explicitly requested digest; never silently replace an existing sandbox's pinned base. Preserve custom default-image settings.
- New sandboxes use Debian 13 with Git, ripgrep and the [default CLI tools](../../docker/sandbox/README.md). Earlier built-in defaults resolve to `agent-zero-sandbox:5` for new sandboxes. Existing guests use their pinned digest from the image cache.
- Pin every sandbox to an immutable image digest. Tag refreshes affect new sandboxes only; image deletion and cleanup must refuse every digest referenced by sandbox metadata.
- Runtime and image stores default to `/a0/sandboxes`. Honor explicit storage settings.
- New guests bind `/workspace` from `usr/sandbox_data/<name>/workspace` unless explicitly overridden. Seed once, preserve data across guest deletion/expiry, mask peer data in broad mounts, and browse the managed workspace through pinned directories. Store new guest roots at `instances/<name>/fs` and publish `instances/<name>/data` as a relative symlink to the durable data directory. Keep legacy `rootfs` directories usable. Use the canonical source for guest mounts and history. Existing guest workspaces stay intact.
- Treat image cache entries as private runtime state. Automatic cleanup removes only unreferenced images whose last-use time exceeds the configured lifetime (30 days by default).
- A guest stays inspectable, stoppable and deletable after a bind source disappears, so a deleted project never strands its sandboxes and stopped workers can replace an expired source. Inspection reports a non-service guest with a missing bound folder as `broken`, naming the folder in its runtime error. Binding sources must exist when configuring, launching or executing a guest. Keep the shared mount explicit at `/shared`; optional binds must have validated absolute sources and sandbox destinations.
- The manager imports public worker mount and error types from `helpers.sandbox_types` so existing workers survive plugin reloads.
- New guests use an empty `fs/` over a frozen, digest-pinned lower. Grant the leased UID traversal to the lower's parent on every launch. Store deletions as sticky directories under `cow/whiteouts`, with ordinary directories for their ancestors. The PRoot extension merges listings and copies on mutation, preserving read-only binds, hardlinked file aliases and access checks. Renaming an inherited directory materializes its visible subtree. Existing disk roots retain their original backend.
- `helpers/overlay.py` pins directory descriptors for stopped Files browsing, bounded service reads and the local image builder. Package the visible root without runtime binds.
- Scope the default instance directory to the installation and validate the persistent Agent Zero instance ID in guest metadata before lifecycle operations. Configured legacy stores retain their instance-ID directory.
- Child is the default lifetime: a passed pipe closes on parent exit and terminates all guest UID processes. Standalone processes survive parent exit and restore on startup only when desired_running is true; manual stop clears that flag. Docker/host restarts require relaunch, not live process survival.
- Internet and host loopback are available with network=host (default); network=none is offline. No claim of separate outbound-only isolation.
- A chat with an active project resolves `default` to that project's own sandbox, `project-<name>`, created permanent under the automatic type with the project folder bound writable at its framework path and used as the shell's working directory. `helpers/runtime.py` owns this through `project_sandbox`, `defaults`, `ensure_running` and `workdir`; shells, file tools and the sandbox tool create destinations through them. Names unsafe for a sandbox are sanitized and suffixed with a digest.
- Deleting a project deletes its own sandbox and that sandbox's `sandbox_data` through the `delete_project` end hook and `delete(purge_data=True)`; other guests keep their data on deletion.
- Guests trust every repository through `GIT_CONFIG_*` `safe.directory=*` unless the image sets its own, because bound repositories belong to other Linux users.
- Bind Agent Zero's `plugins/` read-only at `/a0/plugins` in every non-service guest on each launch, so skill scripts keep their announced paths and existing guests receive the binding.
- Share Agent Zero usr/ at /a0/usr by default, with share_usr=False to opt out. Mask manager state and image caches inside user-folder mounts. Host-root bindings are refused; explicit directories remain supported. Tunnel services opt out of shared user data.
- Service sandboxes are omitted from agent destinations and rejected by sandbox tools/interactive sessions.
- helpers.sandbox exposes the configured Python manager and CLI. Keep it as an adapter to this manager, not a second implementation. Every subcommand carries help text.
- Lifecycle mutations must use per-sandbox and image-cache thread/process locks and atomic metadata/snapshot replacement. `ensure_running` holds the per-sandbox lock from its existence check through creation or start, so simultaneous first uses share one sandbox.
- Lifecycle, list, inspect and liveness calls never scan files for storage reporting; sandbox `size_bytes` is null in those responses. `disk_usage(name)` returns a separate measurement on explicit request and holds no lifecycle locks. The authenticated API runs it in a worker thread, and the UI requests it only through Calculate, independently of polling/actions. Python async callers use `asyncio.to_thread`; the CLI provides `disk-usage NAME`.
- Image listings use the size recorded at import/pull; missing or broken size metadata is null, never an implicit scan. Keep import/pull size-limit validation.
- Disk accounting uses lstat metadata without following guest symlinks, whose absolute targets belong to the guest filesystem.

- `helpers/sandbox_worker.py` is the shared lazy worker adapter; `sandbox/` owns the guest file protocol and Python bootstrap. All sandboxes bind the same exchange directory at `/shared`. Worker input mounts are read-only and under masked instance state. `set_mounts` requires a stopped guest; `process_command` exposes validated admin pipe execution.
- `sandbox/worker.py` serves one request at a time. The host replaces `request.json` by atomic rename only; the guest sleeps on an inotify watch of `/request` for that rename, rereads once a second in case the watch is lost, and polls every 50 ms where inotify is unavailable. Keep the boot-scoped `ready.json` handshake and the `ack.json` reply to a cleared request. `SandboxWorker.call` resolves the manager once per request and polls the response and acknowledgement from 2 ms, doubling to 50 ms.
- `sandbox/python.sh` defaults new environments to Python 3.12 for parser/model compatibility. Validated workers may set `WORKER_PYTHON` to their image interpreter; existing environments retain their interpreter and packages. Installer fingerprints automatically apply source updates without deleting worker state.
- `sandbox/progress.py` atomically publishes installer stages tagged with the current request boot ID. Worker installation fingerprints include read-only support files so native build recipe updates invalidate cached setup. Old boot progress is ignored; readiness still requires the matching `ready.json` handshake.

- `helpers/storage.py` owns immutable image preparation, sparse upper directories, private runtime traversal and worker input ACLs and permanent UID leases, synced to disk when made because a guest without its lease can neither start nor be deleted. Preserve effective existing ACL permissions; atomic worker requests use mode 0640 so inherited read ACLs remain effective.
- `helpers/process.py` drops inherited groups and switches to the leased guest UID, applies no-new-privileges and seccomp, then runs PRoot fake-root. Supervisors use PID start-time tokens, child pipes and UID cleanup; an unparsable `state.json`, as a power cut leaves it, means no live runtime, so the guest stays startable and deletable; both supervisors and exec wrappers reap adopted orphans while running, and exec wrappers stop their detached descendants on exit. That takes over two seconds when a descendant ignores SIGTERM; a wrapper killed before then orphans it, and the orphan keeps the caller's pipes open. Callers that own a wrapper stop it with SIGTERM.
- Create `sandbox_data` and each managed workspace parent with mode 0710, using the exchange group and the guest group respectively. Honor the intended group even on setgid Linux bind mounts. Repair legacy traversal on the common `sandbox_data` directory only. Restrict recursive migration to the built-in `/shared` exchange, matching legacy grants and default ACLs and converting children before their parent for retry. Preserve custom bindings outside `usr/`, unrelated grants and multiply linked files.
- A recreated container or a restored backup keeps `usr/` while UID leases start over. On launch `storage.adopt_binding` hands a managed workspace, its parent, `sandbox_data` and the built-in exchange to the current lease when their group is another one and they carry no ACL: workspace entries go to the guest UID and exchange group, exchange entries to the exchange group. A directory already in its leased group is left alone without a walk, as are ACL-based legacy workspaces. `SandboxWorker.prepare_directory` adopts an existing worker folder only from another leased group, never from a user's own.
- The `/a0/usr` share and any writable binding whose source lies under `usr/` are granted to all guests on every launch, through `storage.grant_binding_apart`: the walk covers every file and runs in its own process, because inside the framework each system call waits for the interpreter lock and a busy startup stretches seconds into minutes. `storage.grant_binding` adds a read/write ACL for the exchange group, which is every guest's primary group, to each entry and a default ACL to each directory, so files created later by Agent Zero stay writable. Owners, groups and other users' access are unchanged. Entries already granted are skipped. The folder's owner, when not root, receives the same access so host edits keep working. A leased UID's own narrower entry is raised to the group's, because Linux consults a named user before any group. Hardlinked files are left alone, as are `sandbox_data`, the exchange and masked manager state, which keep their own ownership and must stay free of ACLs for `adopt_binding`. `usr/` is live during the walk: entries that vanish or refuse an ACL (read-only mount, filesystem without ACLs, full ACL) keep their host permissions without failing the launch, while other errors still fail it. An entry later created with a private mode, or re-moded, outside the guest is granted on the next launch; framework code that creates user files there with a mode of their own calls `helpers.file_transfers.keep_folder_access`, plugin installs are prepared inside `usr/`, and the `sandboxing` skill tells the agent to restart the guest for the rest.
- Interactive sandbox shells reuse the code execution PTY with an explicit launcher argument array and the managed Bash protocol. They attach their PTY as the guest session's controlling terminal. The PTY starts at 80x25, like local shells. Startup consumes the initial prompt before accepting commands; when the guest stopped under its shell, the failure carries the guest's stop reason. `kill()` releases a shell synchronously for chats discarded without an event loop: SIGTERM, never SIGKILL, so the launcher can stop the guest it started in its own session, then the PTY master.
- The agent sandbox tool emits compact JSON. `list` summarizes non-service guests; use `inspect` for full metadata and a reminder not to replay automatic mounts. Keep HTTP serialization independent. Parse guest and image deletion confirmations with `coerce_bool` defaulting to false, never Python string truthiness.
- Destination extras list only live destinations, grouping named sandboxes by status and description while preserving every ID and the default mapping. Routing, write limits and simulated-root semantics are static and belong in the code execution tool prompt. Keep creation, expiry and image options in the sandbox tool prompt.
- Agent prompts favor `default` for routine and project work and a fresh temporary guest for heavy one-offs or dependency conflicts, with needed results saved before deletion or expiry. They state that sandboxes separate dependencies rather than secrets and that guest root is simulated: `chmod` and `chown` on files the guest does not own report success without effect.
- `helpers/bootstrap.py` and `docker/sandbox/proot/` own the pinned build and source-update installer. Runtime capability marker `A0-COW-4` requires merged directory reads, sparse copy-up and the command's own exit status (128 plus the signal when killed), which PRoot returns once its background processes have ended; older binaries rebuild through this installer on source update. Never install build dependencies during normal ready-image startup.
- PRoot is dependency/filesystem separation, not a hostile-code security boundary. Do not claim PID/kernel isolation. Offline mode denies new non-Unix sockets; bindings can still expose Unix services.

- Transient `/tmp`, `/run` and PRoot scratch data live below short, private `/run/a0-proot/<uid>` directories to keep Unix socket paths within Linux limits. They are cleared on stop; persistent guest files remain in the CoW root.

## Work Guidance

- Keep framework adapters thin and manager behavior independently testable without a real PRoot installation.
- Treat changes to capabilities, namespaces, mounts, networking, paths, or PRoot flags as security-contract changes.

## Verification

- Run `pytest tests/test_sandboxing.py tests/test_code_execution_destinations.py` after manager or destination changes.
- Run `pytest tests/test_sandbox_workers.py` after worker adapter or guest loop changes.
- Run `pytest tests/test_code_execution_shell_cleanup.py` as root after launcher changes; it runs the real launcher without PRoot.
- Run `pytest tests/test_sandbox_builtin_image.py` for bundle selection, lazy recovery, pinning, and recipe consistency. Verify a real missing-bundle build and offline Docker-bundle creation before claiming both paths work.
- Run the documented Linux lifecycle smoke test in an image with PRoot before claiming runtime compatibility.

## Child DOX Index

No child DOX files.
