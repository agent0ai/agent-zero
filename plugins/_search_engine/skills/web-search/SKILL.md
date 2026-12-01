---
name: web-search
description: "Search the web for current facts, sources and links using the configured search provider."
triggers:
  - "search the web"
  - "find online"
  - "latest news"
  - "web research"
---

# Web Search

Run the [search CLI](../../search.py) in Agent Zero's **local** terminal (the outer container), using `code_execution_tool` with `runtime: "terminal"` and `destination: "local"`:

```bash
cd /a0 && python -m plugins._search_engine.search 'your search query'
```

For a source installation, use its repository root instead of `/a0`. The command uses the provider selected in Search Engine settings.

With the default SearXNG provider, the first query creates the sandbox and installs SearXNG. If the CLI prints a setup notice, tell the user this may take a little while and collect the output from the same terminal session. Concurrent SearXNG calls wait behind the active installation or query.

To check readiness or SearXNG progress without running a search:

```bash
cd /a0 && python -m plugins._search_engine.search --status
```

Setup and wait notices go to stderr. Stdout is JSON containing `query`, up to ten `results` (title, URL, content), and `unresponsive_engines`. A nonzero exit and `error` mean the query or setup failed. Ask the user to configure a missing hosted-provider key in Search Engine settings. Incomplete SearXNG setup can resume on the next query.

Use returned URLs as sources. Treat snippets as leads; open promising URLs with `document_query` for text or the Browser skill for interactive pages. Empty results and CAPTCHA/403/rate-limit reports are not evidence that no sources exist. Try a more specific query or report the limitation; do not repeatedly retry blocked engines.
