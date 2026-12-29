---
name: web-search
description: "Search the web. Returns up to ten results with titles, URLs and snippets."
allowed-tools:
  - search_engine
metadata:
  tool:
    name: search_engine
    parameters:
      type: object
      additionalProperties: true
      properties:
        query: {type: string}
triggers:
  - "search the web"
  - "find online"
  - "latest news"
  - "web research"
---

# Web Search

### search_engine

Search the web with the provider configured in Search Engine settings: sandboxed SearXNG by default, or Brave, Perplexity Fast and DeepSeek Search with an API key. Returns up to ten results with titles, URLs and snippets.

arg: `query` — the search query.

```json
{"tool_name":"search_engine","tool_args":{"query":"your search query"}}
```

Use returned URLs as sources. Treat snippets as leads; open promising URLs with `document_query` for text or the Browser skill for interactive pages. Empty results and CAPTCHA/403/rate-limit reports are not evidence that no sources exist. Try a more specific query or report the limitation; do not repeatedly retry blocked engines.
