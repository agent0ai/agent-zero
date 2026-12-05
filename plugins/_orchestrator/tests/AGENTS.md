# Orchestrator Tests - AGENTS.md

## Purpose

- Provide lightweight regression checks for the plugin's source contracts.
- Catch accidental reintroduction of the old tool/runner architecture and important skill instruction drift.

## Ownership

- Owns direct test scripts under `tests/`: `test_status_adapters.py` and `test_a0_harness.py`.
- Does not own generated caches or live CLI credentials.

## Local Contracts

- Tests must run with Agent Zero's global Docker Python runtime, not an isolated sandbox image.
- Keep tests self-contained and deterministic. They may inspect files and adapter metadata but should not call network login endpoints or run real terminal agents.
- `test_a0_harness.py` runs the helper as a subprocess against a fake `claude` on `PATH` and a temporary home. It covers the clean child environment, billing-mode mismatch, logged-out instructions, the printed command, rejected-limit stop, JSON-lines output, optional rate-limit enrichment, the concurrency cap, and byte-identical status line install/uninstall. It also scans the Claude Code path for credential, vendor-host, and header references.
- When adding an adapter, assert registry order and status-only behavior as needed.
- When changing setup/login guidance, add or update assertions for the phrases that protect the workflow.

## Work Guidance

- Prefer simple assert-based checks that can run as a script inside Docker.
- Avoid broad snapshots of full docs; assert the contract phrases that matter.

## Verification

- Main check:
  ```bash
  docker exec 8dc967046cda bash -lc 'cd /a0 && python plugins/_orchestrator/tests/test_status_adapters.py'
  ```

## Child DOX Index

This folder has no child DOX files.
