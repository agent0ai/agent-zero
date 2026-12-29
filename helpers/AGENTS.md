# Backend Helpers DOX

## Purpose

- Own shared Python framework utilities used by agents, APIs, tools, plugins, WebSockets, persistence, and runtime services.
- Keep cross-cutting behavior stable and tested.

## Ownership

- `destination_files.py` owns bounded binary file access for agent tools across local, sandbox and connected-host filesystems. Resolve guest paths inside PRoot and honor the connected host folder and transfer grants. A new guest file receives the mode its umask allows; a replaced file keeps its mode.
- `projects.py` rejects new project names containing `:`, `!` or line breaks, which a sandbox binding cannot carry; existing projects stay loadable. `delete_project` is extensible so plugins can remove what they keep for a project.
- `git.py` opens project repositories through `_project_repo`, which adds that folder as a Git `safe.directory` for its own commands, so status, branch switching and cloning work when a sandbox or the host user owns the files. Other repositories keep Git's ownership check.

- Helper modules provide reusable services; feature-specific route handlers belong in `api/`, tool behavior in `tools/`, and plugin-local logic inside plugin directories.
- Security, auth, settings, file access, plugin discovery, extension dispatch, notifications, state snapshots, scheduler, sandbox access, tunnel-origin discovery, and WebSocket primitives live here.

## Local Contracts

- UI bundle inventory uses directory-entry metadata to avoid repeated host-mount path checks while preserving symlink containment; `ui_bundler.py.dox.md` owns the details.
- Preserve public helper APIs used by core code and plugins unless all callers, docs, and tests are updated.
- Use structured parsers and serializers for YAML, JSON, paths, and URLs instead of ad hoc string handling.
- Keep path handling constrained to intended roots for user files, uploads, downloads, projects, and workdirs.
- Project metadata defaults must remain backwards-compatible; missing `include_agents_md` is treated as enabled, project instruction file content is injected with an explicit source path, and active-project AGENTS.md path-chain guidance is assembled into prompt protocol without duplicating the project root AGENTS.md. Workspace targets inherit from `usr/`, not the framework root. The protocol also covers folders recorded per agent by `remember_agents_md_target`, listing each file once, parents first.
- Do not hardcode secrets, provider keys, local absolute paths, or environment-specific values.
- `helpers.ws_limits` owns the process-start WebSocket payload ceiling shared by
  transport configuration and connector capability negotiation. Protocol
  senders pass the negotiated peer ceiling to `WsManager.emit_to`, which owns
  exact serialized-envelope enforcement before buffering or dispatch. The
  namespace dispatcher also asks the manager to constrain the final merged
  acknowledgement against the limit stored on that live connection. That stored
  ceiling is authoritative for direct emits and broadcasts from every handler,
  not only connector-plugin call sites.
- Use `RepairableException` for errors an agent may be able to fix.
- This directory is a file-documented DOX profile: every direct `*.py` helper module must have a same-directory `*.py.dox.md` file named by appending `.dox.md` to the full Python filename.
- The `*.py.dox.md` file owns helper purpose, public classes/functions, cross-module contracts, persistence or side effects, path/security assumptions, important dependencies, and verification guidance.
- When a helper module is added, removed, renamed, or behaviorally changed, update its matching `*.py.dox.md` in the same change.
- Do not leave stale file-level DOX after helper deletion or rename.

- `local_embeddings.py` owns pinned offline MiniLM ONNX assets and inference; its file DOX records accepted model/configuration and parity verification boundaries.
- `sandbox_worker.py` owns lazy plugin worker handoff, cancellation and idle cleanup, mounting the loader-resolved custom or bundled plugin directory; `native_display.py` owns standard-library XRandR operations reusable inside guests.

- Worker binding creation uses the reserved service identity. Atomic no-replace publication is shared by the file browser and seeded sandbox directories through `helpers/file_transfers.py`.

## Work Guidance

- Prefer cohesive helper modules over adding unrelated utilities to large files.
- Keep imports acyclic where possible; defer imports inside functions only when needed to avoid startup cycles.
- For changes touching auth, CSRF, files, plugins, tunnels, WebSockets, or model calls, read the caller and tests before editing.
- During the DOX pass, verify that every direct `*.py` file has a matching `*.py.dox.md` and that changed helper behavior is described there.

## Verification

- Run targeted tests for changed helper modules.
- Run security regression tests for auth, CSRF, filesystem, WebSocket, tunnel, upload, or image-serving changes.
- Check file-level documentation coverage with a script or shell loop that verifies each `helpers/*.py` has a matching `helpers/*.py.dox.md`.

## Child DOX Index

No child DOX files.
