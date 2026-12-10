# Web Search

The `web-search` skill runs `python -m plugins._search_engine.search 'query'` from the Agent Zero repository root in the local terminal. Results are JSON with `query`, up to ten `results` (`title`, `url`, `content`), and `unresponsive_engines`.

Choose a provider under **Settings → External Services → Search Engine → Config**.

- **SearXNG** is the default and works without an API key. First use installs dependencies in a private sandbox. [SearXNG setup](../_searxng/README.md)
- **Brave Search** supports Web (default), News, Images, and Videos. News, Images, and Videos require access to those endpoints on your Brave plan. Images return links to the source pages. Set the key in settings or provide `BRAVE_SEARCH_API_KEY` in the environment.
- **Perplexity Search** supports Fast (default), Web, and People. Set the key in settings or provide `PERPLEXITY_SEARCH_API_KEY` or `PERPLEXITY_API_KEY` in the environment.
- **DeepSeek Search** accepts queries up to 128 characters. Choose Snippet (default), Summary, or Page excerpt for the result text. Page excerpt uses up to 1,200 characters of page text and falls back to the summary or snippet when page text is unavailable. Set the key in settings or provide `DEEPSEEK_SEARCH_API_KEY` or `DEEPSEEK_API_KEY` in the environment. [DeepSeek Search API](https://api-docs.deepseek.com/api/search/)

The settings form stores keys in `usr/.env`. Leave the password field blank when changing providers to retain existing keys. Each query uses the selected provider and its saved options. Hosted queries may be billed to your API account.

`--status` checks readiness without sending a query. For SearXNG it reports sandbox progress; for hosted providers it checks that a key is configured. The former `plugins._searxng.search` command delegates to the same CLI.

There is no `search_engine` agent tool. WebUI handlers remain for displaying saved search-tool messages.
