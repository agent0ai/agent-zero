# Process Chain End Extensions DOX

## Purpose

- Own backend behavior after process-chain execution completes.

## Ownership

- Ordered Python files own queued-message processing and future process-chain completion behavior.
- `_60_wake_on_parallel_jobs.py` starts a wait for background `parallel` jobs left open by the main agent of a user chat; `helpers/parallel_tools.py` owns when that wait starts a new turn.

## Local Contracts

- Preserve queue ordering and avoid duplicate message processing.
- Keep queue side effects synchronized with chat persistence and WebUI state.

## Work Guidance

- Coordinate changes with message queue components and external integration plugins.

## Verification

- Smoke-test queued messages and final response handling after changes.

## Child DOX Index

No child DOX files.
