# Error Retry Plugin DOX

## Purpose

- Own retry behavior for unexpected critical exceptions in agent loops.

## Ownership

- `extensions/` owns retry counter reset and critical-exception retry hooks.
- `default_config.yaml` owns retry count defaults.
- `webui/config.html` owns settings UI.
- `plugin.yaml` and `README.md` own metadata and behavior notes.

## Local Contracts

- Do not retry controlled flow exceptions such as `HandledException` and `RepairableException`.
- Do not retry LiteLLM `ContentPolicyViolationError`; leave it for the core critical-error handler to log and stop, without injecting repair instructions or clearing media.
- Keep retry counts scoped per monologue.
- For `MidStreamFallbackError` retries, keep the full diagnostic in the warning log but send only a short resume and side-effect check to model history. Other critical retries retain their diagnostics.

## Work Guidance

- Keep retry behavior conservative and observable through logs/UI.

## Verification

- Test or simulate critical, handled, and repairable exception paths after hook changes.

## Child DOX Index

No child DOX files.
