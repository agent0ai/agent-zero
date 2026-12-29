# Search Engine Plugin DOX

## Purpose

- Own web-search provider selection, the agent tool, the shared CLI, and saved search-message presentation.

## Ownership

- `search.py` owns the shared CLI, hosted requests and output normalization.
- `default_config.yaml`, `hooks.py` and `webui/config.html` own global provider settings, provider-specific search options, write-only key entry and the shared query validation (`validate_query`).
- `skills/web-search/SKILL.md` owns the `search_engine` tool declaration (`metadata.tool`) and agent-facing tool guidance; its frontmatter description doubles as the tool description the model sees, so it stays the plain search summary and the body keeps the old tool prompt shape (`### search_engine`, arg, first-use notice).
- `extensions/python/skill_tools/` registers the `search_engine` callable and binds it to `helpers/search_handler.py`.
- `helpers/search_handler.py` owns the `search_engine` tool runtime: it runs the shared CLI, shows its notices as search progress and formats up to ten results.
- `extensions/webui/` owns live and saved `search_engine` log presentation.
- `plugin.yaml`, `README.md` and `webui/thumbnail.jpg` own catalog metadata and artwork.

## Local Contracts

- The `search_engine` tool runs the shared CLI, `python -m plugins._search_engine.search`, from the framework base dir as a subprocess from `plugins/_search_engine/helpers/search_handler.py`; the `web-search` skill exposes that tool and documents no separate CLI call. SearXNG is the key-free default and owns its sandbox lifecycle. Brave, Perplexity Fast, and DeepSeek use their standalone search APIs through the installed HTTPX client. Validate DeepSeek's 128-character query limit before calling it.
- The tool is declared only while the `web-search` skill is loaded: the skill declaration is the Responses schema and catalog description, Tool Access applies at `plugin:_search_engine:search_engine`, and saved `local:search_engine` permissions keep working through the legacy alias. Calling the tool before the skill is loaded loads the skill and answers with it instead of running the tool; a tool denied by Tool Access stays unknown and does not load the skill.
- The tool handler, the shared CLI and the SearXNG backend validate queries through one shared check, `hooks.validate_query`, so the nonempty-string and 8192-character limits and the error message stay identical.
- `helpers/search_handler.py` streams stderr notices into search progress as `Search status` key-values, clears the notice on failure and cancellation, raises on CLI error payloads and formats at most ten results.
- Keep provider selection explicit. Each query uses one backend and CLI stdout preserves `query`, `results` (`title`, `url`, `content`) and `unresponsive_engines`. Bound hosted snippets to 1,200 characters. Hosted errors must not echo response bodies, keys or queries. Status performs no hosted requests.
- Read `_searxng` plugin settings only for SearXNG queries. That backend owns filter validation and forwards supported options to its guest.
- Persist provider selection and validated search options in plugin configuration, including options for providers that are not currently selected. Settings and CLI apply the same defaults when older configs omit the options. Write entered keys to `usr/.env` through the framework helper and preserve existing keys on blank input. Keep first-use, status and error guidance aligned with the CLI.
- Preserve legacy `search_engine` log/process-type renderers for saved conversations.

## Work Guidance

- Keep skill metadata concise and searchable for plain web research; route rendered/interactive pages to Browser.
- Coordinate argument or behavior changes across the skill declaration, handler, shared CLI and tests.
- Maintain relative links to the CLI and use Linux command examples.

## Verification

- Run `tests/test_search_engine_tool.py`, `tests/test_search_cli.py`, `tests/test_searxng_plugin.py`, `tests/test_plugin_skills.py` and `tests/test_tool_policy.py`.
- `tests/test_plugin_skills.py` proves the `web-search` skill is discovered and that its `search_engine` declaration, dispatch and policy gate activate through the same loaded-skill mechanism as the browser skill.
- Verify neither the tool catalog nor Responses schemas expose `search_engine` when policy blocks it.

## Child DOX Index

No child DOX files.
