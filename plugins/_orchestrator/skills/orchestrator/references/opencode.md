# OpenCode

OpenCode has a non-interactive run mode suitable for this skill.

## Non-Interactive Rules

- `opencode run` has no `--dir` flag (verified through v2.4.2). `cd` into the target workdir instead; only `$WORKDIR` scoping is supported this way.
- In non-interactive shells, always close stdin with `</dev/null`; otherwise `run` can block forever before creating a session.
- Prefer `--archived` for scripted or CI runs so they stay out of session lists, and `--format json` when the caller needs machine-readable output.

## Install And Probe

```bash
command -v opencode >/dev/null || curl -fsSL https://opencode.ai/install | bash
opencode --version || opencode --help
```

## Smoke Prompt

```bash
cd "$WORKDIR"
opencode run --auto --archived "Respond exactly: TERMINAL_AGENT_SMOKE_OK" </dev/null
```

## Login

If OpenCode needs auth, run `opencode auth login`, relay the provider/browser/key prompt to the user, wait for confirmation, and retry the smoke prompt. If that command is unavailable, run `opencode`, use `/connect`, and keep the same human-in-the-loop boundary.

## Real Task

```bash
cd "$WORKDIR"
opencode run --auto --archived "$TASK" </dev/null
```

Add `--model` or `--agent` only when the user or settings provide them.
