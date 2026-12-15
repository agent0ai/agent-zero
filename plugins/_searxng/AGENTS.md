# SearXNG Plugin DOX

## Purpose

- Own on-demand sandboxed SearXNG behind the web-search skill and `search_engine` tool CLI.

## Ownership

- `webui/thumbnail.jpg` owns the 256×256 plugin catalog artwork, kept below 20 KB.

- `search.py` owns SearXNG queries, status, process lock and sandbox lifecycle through the shared `helpers.sandbox` API. Its original command delegates to the shared Search Engine CLI.
- `sandbox/` owns pinned source installation, bootstrap requirements, settings and the guest query script.
- `default_config.yaml`, `hooks.py` and `webui/config.html` own global search filters and outbound proxy settings, and `hooks.py` also owns lazy installation metadata and locked shutdown/removal.
- `_search_engine` owns the shared CLI, the `search_engine` agent tool and the web-search skill.

## Local Contracts

- Install only in `service-searxng`, using the image's existing global Python. Never install SearXNG in the outer environment or download another Python.
- Serialize the entire create/start/install/query/stop sequence with the persistent process lock under the instance-scoped `.searxng-cli` directory. Hooks use the same lock. Never unlink the lock file while waiters may exist.
- `--status` is nonblocking and never starts a sandbox. Atomic status reports starting/installing/searching/idle/error and lock ownership; unfinished state without an owner is interrupted and retryable. Never persist queries in status.
- Installer success atomically publishes its fingerprint only after dependency validation. Failed/killed setup retries; changing installer/requirements/shared constraints invalidates it.
- Use the sandbox manager for create/start/exec/stop, child lifetime, private service storage and read-only plugin/support mounts; do not share usr. Stop on completion/failure, retain installed files. Existing worker sandboxes migrate their command/mounts under the CLI lock.
- `search.py` imports `plugins._search_engine.hooks.validate_query` inside the search call, so importing the SearXNG backend does not require the search engine plugin.
- Queries are nonempty strings up to 8192 characters, validated through `plugins._search_engine.hooks.validate_query` and passed as argv without shell interpolation; the guest repeats the same check because it mounts only `/plugin` and `/worker`. Guest calls WSGI `/search` in-process, without a listener, and returns up to ten title/URL/content results plus unavailable-engine details.
- The search CLI reads SearXNG settings for SearXNG queries. Validate category, time range and SafeSearch on save and before guest execution. Send only nondefault filters as form parameters so missing settings preserve the guest defaults.
- Validate the optional HTTP, HTTPS or SOCKS proxy URL on save and before guest execution. Reject embedded credentials. The guest sets `outgoing.proxies` before importing the SearXNG webapp. A blank URL keeps the default direct connection.
- Keep proxy credentials in separate settings fields with a masked password input. A blank URL discards the credentials on save and ignores them at runtime. Transfer credentials over anonymous, memory-backed stdin and apply them as curl_cffi `proxy_auth` only to the client for the exact configured proxy. The pinned SearXNG guest augments `_proxy_kwargs` before webapp initialization. Do not return raw guest diagnostics from an authenticated search failure.
- Stdout contains JSON; first-use/wait notices go to stderr. Disable stops; uninstall removes only this sandbox.

## Work Guidance

- Keep engine settings and dependencies plugin-owned. No outer service or additional runtime.
- Keep the skill command, status/error behavior and CLI tests synchronized.

## Verification

- Run `pytest tests/test_searxng_plugin.py tests/test_search_cli.py tests/test_plugin_skills.py tests/test_skills_runtime.py`.
- Verify simultaneous first-use calls, nonblocking status, retry after interrupted setup, warm reuse, and real search responses in a disposable container. Check existing image Python and no outer SearXNG import.

## Child DOX Index

No child DOX files.
