# Search Engine Plugin DOX

## Purpose

- Own web-search provider selection, the shared CLI and skill, and saved search-message presentation.

## Ownership

- `search.py` owns the shared CLI, hosted requests and output normalization.
- `default_config.yaml`, `hooks.py` and `webui/config.html` own global provider settings, provider-specific search options and write-only key entry.
- `skills/web-search/SKILL.md` owns agent-facing CLI usage and readiness guidance.
- `extensions/webui/` preserves presentation of historical `search_engine` tool logs.
- `plugin.yaml`, `README.md` and `webui/thumbnail.jpg` own catalog metadata and artwork.

## Local Contracts

- Search is a skill plus CLI, not a dedicated tool. Do not register `search_engine` Python tools or system tool prompts.
- The skill invokes `python -m plugins._search_engine.search` in the local outer environment. SearXNG is the key-free default and owns its sandbox lifecycle. Brave, Perplexity and DeepSeek use standalone search APIs through HTTPX. Brave defaults to Web, Perplexity to Fast, and DeepSeek to Snippet. DeepSeek Page excerpt requests page content and falls back to Summary and Snippet. Validate DeepSeek's 128-character query limit before calling it.
- Keep provider selection explicit. Each query uses one backend and stdout preserves `query`, `results` (`title`, `url`, `content`) and `unresponsive_engines`. Bound hosted snippets to 1,200 characters. Hosted errors must not echo response bodies, keys or queries. Status performs no hosted requests.
- Read `_searxng` plugin settings only for SearXNG queries. That backend owns filter validation and forwards supported options to its guest.
- Persist provider selection and validated search options in plugin configuration, including options for providers that are not currently selected. Settings and CLI apply the same defaults when older configs omit the options. Write entered keys to `usr/.env` through the framework helper and preserve existing keys on blank input. Keep first-use, status and error guidance aligned with the CLI.
- Preserve legacy `search_engine` log/process-type renderers for saved conversations.

## Work Guidance

- Keep skill metadata concise and searchable for plain web research; route rendered/interactive pages to Browser.
- Maintain relative links to the CLI and use Linux command examples.

## Verification

- Run `tests/test_search_cli.py`, `tests/test_searxng_plugin.py`, and skill discovery/runtime tests.
- Verify neither the tool catalog nor Responses schemas expose `search_engine`.

## Child DOX Index

No child DOX files.
